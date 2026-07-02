from __future__ import annotations

from fastapi import APIRouter, Request

from jobhunt.api.errors import llm_not_configured as _llm_not_configured
from jobhunt.core.fetcher import FetcherService
from jobhunt.core.scanner import JobService
from jobhunt.core.scanner_service import ScannerService
from jobhunt.core.scoring_rules import ScoringRulesService
from jobhunt.llm import get_provider

router = APIRouter(tags=["scanner"])


def _job_svc(request: Request) -> JobService:
    return JobService(request.app.state.db)


def _rules_svc(request: Request) -> ScoringRulesService:
    return ScoringRulesService(request.app.state.db)


def _scanner_svc(request: Request) -> ScannerService:
    return ScannerService(request.app.state.db)


def _fetcher_svc(request: Request) -> FetcherService:
    return FetcherService(request.app.state.db)


# --- Jobs ---

@router.get("/jobs")
def list_jobs(request: Request, status: str | None = None,
              sort_by: str = "fetched_at", limit: int = 100, offset: int = 0):
    svc = _job_svc(request)
    jobs = svc.list_jobs(status=status, sort_by=sort_by, limit=limit, offset=offset)
    for job in jobs:
        score = request.app.state.db.fetch_one(
            "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
            (job["id"],),
        )
        job["latest_score"] = score
    return {"jobs": jobs, "total": svc.count_jobs(status=status)}


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: int):
    svc = _job_svc(request)
    job = svc.get_job(job_id)
    if not job:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    score = request.app.state.db.fetch_one(
        "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
        (job_id,),
    )
    job["latest_score"] = score
    return job


@router.put("/jobs/{job_id}/status")
def update_job_status(request: Request, job_id: int, body: dict):
    svc = _job_svc(request)
    svc.update_status(job_id, body["status"])
    return svc.get_job(job_id)


# --- Scanner ---

@router.post("/scanner/scan")
async def manual_scan(request: Request, body: dict):
    title = (body.get("title") or "").strip()
    jd_text = (body.get("jd_text") or "").strip()
    if not title or not jd_text:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=400, content={"error": "title and jd_text are required"})
    svc = _scanner_svc(request)
    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        llm = None
    result = await svc.scan_manual(
        title=title, company=body.get("company", ""),
        location=body.get("location", ""),
        jd_text=jd_text, llm=llm,
    )
    return result


@router.post("/scanner/rescore/{job_id}")
async def rescore_job(request: Request, job_id: int):
    svc = _scanner_svc(request)
    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return _llm_not_configured()
    result = await svc.rescore_job(job_id, llm)
    if result is None:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    return result


@router.post("/scanner/rescore-unscored")
async def rescore_unscored(request: Request):
    db = request.app.state.db
    unscored = db.fetch_all(
        "SELECT j.id FROM jobs j LEFT JOIN scores s ON j.id = s.job_id "
        "WHERE s.id IS NULL AND j.status = 'new' ORDER BY j.id LIMIT 50"
    )
    if not unscored:
        return {"rescored": 0, "message": "No unscored jobs"}
    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return _llm_not_configured()
    svc = _scanner_svc(request)
    results = []
    for row in unscored:
        result = await svc.rescore_job(row["id"], llm)
        if result:
            results.append({"job_id": row["id"], "score": result["score"]})
    return {"rescored": len(results), "results": results}


@router.post("/scanner/cleanup")
def cleanup_jobs(request: Request, body: dict | None = None):
    """Bulk-ignore gated and low-score jobs."""
    body = body or {}
    threshold = body.get("threshold", 40)
    db = request.app.state.db

    gated = db.fetch_all(
        "SELECT DISTINCT s.job_id FROM scores s JOIN jobs j ON j.id = s.job_id "
        "WHERE s.gated_by IS NOT NULL AND j.status = 'new'"
    )
    low = db.fetch_all(
        "SELECT DISTINCT j.id as job_id FROM jobs j JOIN scores s ON j.id = s.job_id "
        "WHERE s.gated_by IS NULL AND s.score < ? AND j.status = 'new'",
        (threshold,),
    )

    ids = [r["job_id"] for r in gated] + [r["job_id"] for r in low]
    if ids:
        placeholders = ",".join("?" * len(ids))
        db.execute(
            f"UPDATE jobs SET status = 'ignored' WHERE id IN ({placeholders})",
            tuple(ids),
        )

    return {"ignored": len(ids), "gated": len(gated), "low_score": len(low), "threshold": threshold}


@router.get("/scanner/status")
def scanner_status(request: Request):
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        return scheduler.get_status()
    return {"enabled": False, "interval_hours": 24, "running": False, "next_run": None}


@router.put("/scanner/auto-scan")
def update_auto_scan(request: Request, body: dict):
    scheduler = getattr(request.app.state, "scheduler", None)
    if not scheduler:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"error": "Scheduler not available"})
    if "enabled" in body:
        scheduler.set_enabled(body["enabled"])
    if "interval_hours" in body:
        scheduler.set_interval(body["interval_hours"])
    return scheduler.get_status()


# --- Scoring Rules ---

@router.get("/scoring-rules")
def list_rules(request: Request, type: str | None = None):
    svc = _rules_svc(request)
    svc.seed_builtins()
    return svc.list_rules(rule_type=type)


@router.post("/scoring-rules")
def create_rule(request: Request, body: dict):
    svc = _rules_svc(request)
    return svc.create_rule(body)


@router.put("/scoring-rules/{rule_id}")
def update_rule(request: Request, rule_id: int, body: dict):
    svc = _rules_svc(request)
    return svc.update_rule(rule_id, body)


@router.put("/scoring-rules/{rule_id}/toggle")
def toggle_rule(request: Request, rule_id: int, body: dict):
    svc = _rules_svc(request)
    svc.toggle_rule(rule_id, body.get("enabled", True))
    return svc.get_rule(rule_id)


@router.delete("/scoring-rules/{rule_id}")
def delete_rule(request: Request, rule_id: int):
    svc = _rules_svc(request)
    try:
        svc.delete_rule(rule_id)
        return {"ok": True}
    except ValueError as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=400, content={"error": str(e)})


# --- Search Config ---

@router.post("/search-lanes/suggest")
async def suggest_lanes(request: Request):
    from jobhunt.core.profile import ProfileService
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()
    if not profile or not profile.skills:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=400, content={"error": "Profile with skills required"})
    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return _llm_not_configured()
    fetcher = _fetcher_svc(request)
    lanes = await fetcher.suggest_lanes(profile, llm)
    return lanes


@router.get("/search-config")
def get_search_config(request: Request):
    return _fetcher_svc(request).get_search_config()


@router.put("/search-config")
def update_search_config(request: Request, body: dict):
    return _fetcher_svc(request).save_search_config(body)


# --- Search Lanes ---

@router.get("/search-lanes")
def list_lanes(request: Request):
    return _fetcher_svc(request).get_all_lanes()


@router.post("/search-lanes")
def create_lane(request: Request, body: dict):
    return _fetcher_svc(request).create_lane(body)


@router.put("/search-lanes/{lane_id}")
def update_lane(request: Request, lane_id: int, body: dict):
    svc = _fetcher_svc(request)
    result = svc.update_lane(lane_id, body)
    if not result:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Lane not found"})
    return result


@router.delete("/search-lanes/{lane_id}")
def delete_lane(request: Request, lane_id: int):
    _fetcher_svc(request).delete_lane(lane_id)
    return {"ok": True}


# --- Target Companies ---

@router.get("/target-companies")
def list_target_companies(request: Request):
    return _fetcher_svc(request).get_all_target_companies()


@router.post("/target-companies")
def create_target_company(request: Request, body: dict):
    return _fetcher_svc(request).create_target_company(body)


@router.put("/target-companies/{company_id}")
def update_target_company(request: Request, company_id: int, body: dict):
    svc = _fetcher_svc(request)
    result = svc.update_target_company(company_id, body)
    if not result:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Company not found"})
    return result


@router.delete("/target-companies/{company_id}")
def delete_target_company(request: Request, company_id: int):
    _fetcher_svc(request).delete_target_company(company_id)
    return {"ok": True}


# --- Fetch (manual trigger) ---

@router.post("/scanner/fetch")
async def trigger_fetch(request: Request):
    import json as _json
    from jobhunt.core.dedup import DedupService
    from jobhunt.core.gates import run_deterministic_gates
    from jobhunt.core.profile import ProfileService
    from jobhunt.core.scorer import score_job

    fetcher = _fetcher_svc(request)
    raw_jobs = fetcher.fetch_all()

    dedup = DedupService(request.app.state.db)
    dedup.flag_maybe_applied(raw_jobs)
    new_jobs = dedup.dedup_jobs(raw_jobs)

    job_svc = _job_svc(request)
    db = request.app.state.db

    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        llm = None

    profile_svc = ProfileService(db)
    profile = profile_svc.get()
    rules_svc = _rules_svc(request)
    cap_tier_rules = rules_svc.list_rules(rule_type="cap") + rules_svc.list_rules(rule_type="tier")
    gate_rules = rules_svc.list_rules(rule_type="gate")
    calibrations = db.fetch_all("SELECT * FROM calibrations ORDER BY id DESC LIMIT 5")
    lanes = [l["name"] for l in fetcher.get_lanes()]

    created = []
    for job_data in new_jobs:
        job = job_svc.create_job(job_data)
        gate_result = run_deterministic_gates(job, gate_rules)
        if gate_result:
            db.execute(
                "INSERT INTO scores (job_id, score, rationale, gated_by) VALUES (?, ?, ?, ?)",
                (job["id"], gate_result["score"], gate_result["reason"], gate_result["gated_by"]),
            )
        elif llm and profile:
            score_result = await score_job(
                job, profile, cap_tier_rules, llm,
                calibrations=calibrations, lanes=lanes,
            )
            db.execute(
                "INSERT INTO scores (job_id, score, rationale, matched_skills, gated_by) VALUES (?, ?, ?, ?, ?)",
                (job["id"], score_result["score"],
                 score_result.get("reason") or score_result.get("rationale", ""),
                 _json.dumps(score_result.get("matched_skills", [])),
                 None),
            )
        created.append(job)

    return {"fetched": len(raw_jobs), "new": len(created), "jobs": created}
