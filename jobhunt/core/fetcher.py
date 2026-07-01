from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from jobhunt.db.engine import Database

JOBTECH_API_URL = "https://jobsearch.api.jobtechdev.se/search"
MAX_OFFSET = 1900
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def _http_get_json(url, retries=3, backoff=2.0):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
                continue
            raise


def _http_get_html(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _http_post_json(url, payload, timeout=30):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _normalize_hit(hit):
    job_id = hit.get("id", "")
    link = hit.get("webpage_url") or f"https://arbetsformedlingen.se/ad/{job_id}"
    employer = hit.get("employer") or {}
    workplace = hit.get("workplace_address") or {}
    description = hit.get("description") or {}
    must_have = hit.get("must_have") or {}
    return {
        "source_url": link,
        "company": employer.get("name", ""),
        "title": hit.get("headline", ""),
        "location": workplace.get("municipality", ""),
        "jd_text": description.get("text", ""),
        "source": "jobtech",
        "occupation_group": (hit.get("occupation_group") or {}).get("label", ""),
        "must_have_languages": json.dumps([
            lang.get("label", "") for lang in (must_have.get("languages") or [])
        ]),
    }


def _build_queries(config: dict, lanes: list[dict]) -> list[dict]:
    queries = []
    municipalities = json.loads(config.get("municipality_ids", "[]")) if isinstance(config.get("municipality_ids"), str) else config.get("municipality_ids", [])
    limit = config.get("fetch_limit", 100)
    for lane in lanes:
        keywords = json.loads(lane["keywords"]) if isinstance(lane["keywords"], str) else lane["keywords"]
        for keyword in keywords:
            params = {
                "occupation-field": config.get("occupation_field", "apaJ_2ja_LuF"),
                "limit": limit,
                "q": keyword,
            }
            if municipalities:
                params["municipality"] = municipalities
            queries.append(params)
    return queries


def _detect_platform(url: str, note: str = "") -> str:
    u = url.lower()
    hint = note.lower()
    if "jobylon" in hint or "jobylon" in u:
        return "jobylon"
    if "teamtailor" in hint or "teamtailor" in u:
        return "teamtailor"
    if ".myworkdayjobs.com" in u:
        return "workday"
    if "successfactors" in hint:
        return "successfactors"
    return "generic"


def _make_career_job(link, company, title, location="", summary=""):
    return {
        "source_url": link,
        "company": company,
        "title": title,
        "location": location,
        "jd_text": summary,
        "source": "career",
    }


def _fetch_jobylon(company_name, url):
    html = _http_get_html(url)
    links = re.findall(r"https://emp\.jobylon\.com/jobs/(\d+-[^\"'<\s]+)", html)
    if not links:
        m = re.search(r"jbl_company_id\s*=\s*(\d+)", html)
        if not m:
            return []
        cid = m.group(1)
        embed_html = _http_get_html(f"https://cdn.jobylon.com/jobs/companies/{cid}/embed/v2/")
        titles = re.findall(r"title:\s*'([^']+)'", embed_html)
        urls = re.findall(r"url:\s*'([^']+)'", embed_html)
        results = []
        for t, u in zip(titles, urls):
            t = t.replace("\\u002D", "-").replace("\\u0026", "&")
            full = f"https://emp.jobylon.com{u}" if u.startswith("/") else u
            results.append(_make_career_job(full, company_name, t))
        return results
    seen = {}
    for slug in links:
        full = f"https://emp.jobylon.com/jobs/{slug}"
        if full not in seen:
            title = slug.split("-", 1)[1].replace("-", " ").rstrip("/") if "-" in slug else slug
            seen[full] = _make_career_job(full, company_name, title.title())
    return list(seen.values())


def _fetch_teamtailor(company_name, url):
    html = _http_get_html(url)
    base = re.match(r"(https?://[^/]+)", url).group(1)
    entries = re.findall(r"(/jobs/\d+-[^\"'<\s]+)", html)
    seen = {}
    for path in entries:
        full = base + path
        if full not in seen:
            slug = path.split("-", 1)[1] if "-" in path else path
            title = slug.replace("-", " ").title()
            seen[full] = _make_career_job(full, company_name, title)
    return list(seen.values())


def _fetch_workday(company_name, url):
    m = re.match(r"(https://([^.]+)\.wd\d+\.myworkdayjobs\.com)/([^/?]+)", url)
    if not m:
        return []
    base, tenant, site = m.group(1), m.group(2), m.group(3)
    api_url = f"{base}/wday/cxs/{tenant}/{site}/jobs"
    results = []
    offset = 0
    while True:
        data = _http_post_json(api_url, {
            "appliedFacets": {}, "limit": 20, "offset": offset, "searchText": "",
        })
        postings = data.get("jobPostings", [])
        for p in postings:
            path = p.get("externalPath", "")
            link = base + path if path else ""
            results.append(_make_career_job(
                link, company_name, p.get("title", ""),
                location=p.get("locationsText", ""),
            ))
        total = data.get("total", 0)
        offset += len(postings)
        if not postings or offset >= total:
            break
    return results


def _fetch_successfactors(company_name, url):
    html = _http_get_html(url)
    base = re.match(r"(https?://[^/]+)", url).group(1)
    entries = re.findall(r'href="(/job/[^"]+)"', html)
    seen = {}
    for path in entries:
        full = base + urllib.parse.unquote(path).replace("&amp;", "&")
        if full not in seen:
            parts = path.split("/")
            title = ""
            for p in parts:
                if p and p not in ("job",) and not p.isdigit() and len(p) > 5:
                    title = urllib.parse.unquote(p).replace("-", " ")
                    break
            seen[full] = _make_career_job(full, company_name, title)
    return list(seen.values())


def _fetch_generic(company_name, url):
    html = _http_get_html(url)
    base = re.match(r"(https?://[^/]+)", url).group(1)
    entries = re.findall(r'href="([^"]*(?:job|position|career|opening)[^"]*)"', html, re.I)
    seen = {}
    for href in entries:
        full = href if href.startswith("http") else base + href
        if full not in seen:
            seen[full] = _make_career_job(full, company_name, "")
    return list(seen.values())


_CAREER_FETCHERS = {
    "jobylon": _fetch_jobylon,
    "teamtailor": _fetch_teamtailor,
    "workday": _fetch_workday,
    "successfactors": _fetch_successfactors,
    "generic": _fetch_generic,
}


class FetcherService:
    def __init__(self, db: Database, http_get=None):
        self._db = db
        self._http_get = http_get or _http_get_json

    def get_search_config(self) -> dict:
        row = self._db.fetch_one("SELECT * FROM search_config ORDER BY id LIMIT 1")
        if row:
            return dict(row)
        return {"occupation_field": "apaJ_2ja_LuF", "municipality_ids": "[]", "fetch_limit": 100}

    def save_search_config(self, data: dict) -> dict:
        existing = self._db.fetch_one("SELECT id FROM search_config ORDER BY id LIMIT 1")
        if existing:
            self._db.execute(
                "UPDATE search_config SET occupation_field = ?, municipality_ids = ?, fetch_limit = ?, updated_at = datetime('now') WHERE id = ?",
                (data.get("occupation_field", "apaJ_2ja_LuF"),
                 json.dumps(data.get("municipality_ids", [])) if isinstance(data.get("municipality_ids"), list) else data.get("municipality_ids", "[]"),
                 data.get("fetch_limit", 100), existing["id"]),
            )
        else:
            self._db.execute(
                "INSERT INTO search_config (occupation_field, municipality_ids, fetch_limit) VALUES (?, ?, ?)",
                (data.get("occupation_field", "apaJ_2ja_LuF"),
                 json.dumps(data.get("municipality_ids", [])) if isinstance(data.get("municipality_ids"), list) else data.get("municipality_ids", "[]"),
                 data.get("fetch_limit", 100)),
            )
        return self.get_search_config()

    def get_lanes(self) -> list[dict]:
        return self._db.fetch_all("SELECT * FROM search_lanes WHERE enabled = 1 ORDER BY name")

    def get_all_lanes(self) -> list[dict]:
        return self._db.fetch_all("SELECT * FROM search_lanes ORDER BY name")

    def create_lane(self, data: dict) -> dict:
        keywords = json.dumps(data.get("keywords", [])) if isinstance(data.get("keywords"), list) else data.get("keywords", "[]")
        cur = self._db.execute(
            "INSERT INTO search_lanes (name, keywords, threshold) VALUES (?, ?, ?)",
            (data["name"], keywords, data.get("threshold", 65)),
        )
        return self._db.fetch_one("SELECT * FROM search_lanes WHERE id = ?", (cur.lastrowid,))

    def update_lane(self, lane_id: int, data: dict) -> dict | None:
        sets, params = [], []
        for key in ("name", "threshold", "enabled"):
            if key in data:
                sets.append(f"{key} = ?")
                params.append(data[key])
        if "keywords" in data:
            sets.append("keywords = ?")
            params.append(json.dumps(data["keywords"]) if isinstance(data["keywords"], list) else data["keywords"])
        if not sets:
            return self._db.fetch_one("SELECT * FROM search_lanes WHERE id = ?", (lane_id,))
        params.append(lane_id)
        self._db.execute(f"UPDATE search_lanes SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self._db.fetch_one("SELECT * FROM search_lanes WHERE id = ?", (lane_id,))

    def delete_lane(self, lane_id: int) -> None:
        self._db.execute("DELETE FROM search_lanes WHERE id = ?", (lane_id,))

    def get_target_companies(self) -> list[dict]:
        return self._db.fetch_all("SELECT * FROM target_companies WHERE enabled = 1 ORDER BY name")

    def get_all_target_companies(self) -> list[dict]:
        return self._db.fetch_all("SELECT * FROM target_companies ORDER BY name")

    def create_target_company(self, data: dict) -> dict:
        platform = data.get("platform") or _detect_platform(data["careers_url"], data.get("note", ""))
        cur = self._db.execute(
            "INSERT INTO target_companies (name, careers_url, note, platform) VALUES (?, ?, ?, ?)",
            (data["name"], data["careers_url"], data.get("note", ""), platform),
        )
        return self._db.fetch_one("SELECT * FROM target_companies WHERE id = ?", (cur.lastrowid,))

    def update_target_company(self, company_id: int, data: dict) -> dict | None:
        sets, params = [], []
        for key in ("name", "careers_url", "note", "platform", "enabled"):
            if key in data:
                sets.append(f"{key} = ?")
                params.append(data[key])
        if not sets:
            return self._db.fetch_one("SELECT * FROM target_companies WHERE id = ?", (company_id,))
        params.append(company_id)
        self._db.execute(f"UPDATE target_companies SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self._db.fetch_one("SELECT * FROM target_companies WHERE id = ?", (company_id,))

    def delete_target_company(self, company_id: int) -> None:
        self._db.execute("DELETE FROM target_companies WHERE id = ?", (company_id,))

    async def suggest_lanes(self, profile, llm) -> list[dict]:
        from jobhunt.llm.base import Message
        skills_text = ", ".join(f"{s.name} ({s.level})" for s in profile.skills) if profile.skills else ""
        exp_text = "; ".join(f"{e.role} at {e.company}" for e in profile.experiences) if profile.experiences else ""
        prompt = f"""Based on this candidate profile, suggest 2-5 job search lanes for the Swedish IT job market.

Skills: {skills_text}
Experience: {exp_text}

Each lane should have:
- name: short identifier (e.g. "backend", "data-engineering", "devops")
- keywords: array of 2-4 search keywords that would find relevant jobs on Swedish job boards (use English technical terms)
- threshold: minimum match score 0-100 (default 65)

Return a JSON array of lane objects. Example:
[{{"name": "backend", "keywords": ["python", "fastapi", "django"], "threshold": 65}}]

Return ONLY the JSON array, no markdown fences or extra text."""

        response = await llm.complete([
            Message(role="system", content="You are a job search advisor for the Swedish IT market. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])
        import json as _json
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()
        return _json.loads(cleaned)

    def fetch_jobtech(self) -> list[dict]:
        config = self.get_search_config()
        lanes = self.get_lanes()
        if not lanes:
            return []
        queries = _build_queries(config, lanes)
        seen = {}
        for params in queries:
            offset = 0
            while offset <= MAX_OFFSET:
                page_params = dict(params, offset=offset)
                url = JOBTECH_API_URL + "?" + urllib.parse.urlencode(page_params, doseq=True)
                try:
                    data = self._http_get(url)
                except Exception:
                    break
                hits = data.get("hits", [])
                for hit in hits:
                    job = _normalize_hit(hit)
                    if job["source_url"]:
                        seen[job["source_url"]] = job
                total = (data.get("total") or {}).get("value", 0)
                offset += len(hits)
                if not hits or offset >= total:
                    break
        return list(seen.values())

    def fetch_careers(self) -> list[dict]:
        companies = self.get_target_companies()
        all_jobs = []
        for c in companies:
            url = c.get("careers_url", "")
            if not url:
                continue
            platform = c.get("platform") or _detect_platform(url, c.get("note", ""))
            fetcher = _CAREER_FETCHERS.get(platform, _fetch_generic)
            try:
                jobs = fetcher(c["name"], url)
                all_jobs.extend(jobs)
            except Exception:
                continue
        return all_jobs

    def fetch_all(self) -> list[dict]:
        jobs = self.fetch_jobtech()
        jobs.extend(self.fetch_careers())
        seen = {}
        for job in jobs:
            key = job.get("source_url", "")
            if key and key not in seen:
                seen[key] = job
        return list(seen.values())
