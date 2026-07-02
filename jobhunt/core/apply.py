from __future__ import annotations

import json
import re

from jobhunt.db.engine import Database


def _clean_json(text: str) -> str:
    text = text.strip()
    m = re.match(r'```(?:json)?\s*\n?(.*?)\n?\s*```', text, re.DOTALL)
    return m.group(1).strip() if m else text


class ApplicationService:
    def __init__(self, db: Database):
        self._db = db

    def create_application(self, job_id: int) -> dict:
        cur = self._db.execute(
            "INSERT INTO applications (job_id) VALUES (?)", (job_id,)
        )
        return self.get_application(cur.lastrowid)

    def get_application(self, app_id: int) -> dict | None:
        return self._db.fetch_one(
            "SELECT * FROM applications WHERE id = ?", (app_id,)
        )

    def list_applications(self, job_id: int | None = None) -> list[dict]:
        if job_id:
            return self._db.fetch_all(
                "SELECT a.*, j.title as job_title, j.company as job_company "
                "FROM applications a LEFT JOIN jobs j ON a.job_id = j.id "
                "WHERE a.job_id = ? ORDER BY a.created_at DESC",
                (job_id,),
            )
        return self._db.fetch_all(
            "SELECT a.*, j.title as job_title, j.company as job_company "
            "FROM applications a LEFT JOIN jobs j ON a.job_id = j.id "
            "ORDER BY a.created_at DESC"
        )

    def delete_application(self, app_id: int) -> None:
        self._db.execute("DELETE FROM documents WHERE application_id = ?", (app_id,))
        self._db.execute("DELETE FROM applications WHERE id = ?", (app_id,))

    def update_status(self, app_id: int, status: str) -> None:
        self._db.execute(
            "UPDATE applications SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (status, app_id),
        )

    def save_document(
        self, app_id: int, doc_type: str, latex_source: str,
        user_edits: str | None = None,
    ) -> dict:
        existing = self._db.fetch_one(
            "SELECT MAX(version) as max_v FROM documents WHERE application_id = ? AND doc_type = ?",
            (app_id, doc_type),
        )
        next_version = (existing["max_v"] or 0) + 1 if existing else 1
        cur = self._db.execute(
            "INSERT INTO documents (application_id, doc_type, latex_source, user_edits, version) VALUES (?, ?, ?, ?, ?)",
            (app_id, doc_type, latex_source, user_edits, next_version),
        )
        return self.get_document(cur.lastrowid)

    def get_document(self, doc_id: int) -> dict | None:
        return self._db.fetch_one(
            "SELECT * FROM documents WHERE id = ?", (doc_id,)
        )

    def list_documents(self, app_id: int) -> list[dict]:
        return self._db.fetch_all(
            "SELECT * FROM documents WHERE application_id = ? ORDER BY doc_type, version DESC",
            (app_id,),
        )

    # --- Strategy Preview ---

    def save_strategy(self, app_id: int, strategy: dict) -> None:
        self._db.execute(
            "UPDATE applications SET strategy = ? WHERE id = ?",
            (json.dumps(strategy), app_id),
        )

    def get_strategy(self, app_id: int) -> dict | None:
        row = self._db.fetch_one("SELECT strategy FROM applications WHERE id = ?", (app_id,))
        if row and row["strategy"]:
            return json.loads(row["strategy"])
        return None

    async def generate_strategy(self, app_id: int, profile, job: dict, llm,
                                lessons: list[str] | None = None) -> dict:
        from jobhunt.llm.base import Message

        profile_ctx = json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        job_ctx = json.dumps({k: job.get(k, "") for k in ("title", "company", "location", "jd_text")}, ensure_ascii=False)
        lessons_text = "\n".join(f"- {r}" for r in (lessons or [])) or "None"

        prompt = f"""Analyze this candidate profile against the target job and produce a generation strategy.

## Candidate Profile
{profile_ctx}

## Target Job
{job_ctx}

## Generation Rules (these also apply to strategy)
{lessons_text}

## Hard Constraints
- Never claim facts absent from the profile — citizenship, work permits, certifications,
  availability, or any other biographical detail. If the profile does not state it, do not assert it.
- Base every selling point on evidence present in the profile.
- Read the JD prose, not just headings: skills followed by softeners like "experience or
  interest in these areas is a good foundation" are nice-to-have, not must-have.
- Every profile_evidence must point to a concrete experience, project, or skill from the profile.

Respond with VALID JSON only:
{{
  "jd_analysis": {{
    "company": "company name",
    "role": "role title",
    "seniority": "junior|mid|senior|lead",
    "must_have_skills": ["skill1"],
    "nice_to_have_skills": ["skill2"],
    "key_themes": ["culture/mission keywords, team style"]
  }},
  "profile_hooks": [
    {{"jd_requirement": "what the JD asks for", "profile_evidence": "matching experience/skill from the profile", "strength": "strong|medium|weak"}}
  ],
  "resume_strategy": {{
    "skills_to_emphasize": ["skill1", "skill2"],
    "experiences_to_highlight": [{{"index": 0, "reason": "why this experience matters"}}],
    "positioning": "one-line positioning statement",
    "gaps_to_address": ["gap1"]
  }},
  "cover_letter_strategy": {{
    "opening_hook": "connection between candidate and company",
    "selling_points": ["point1", "point2"],
    "company_connection": "why this company specifically"
  }}
}}"""

        response = await llm.complete([
            Message(role="system", content="You are a career strategy analyst. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])

        strategy = json.loads(_clean_json(response))
        return strategy

    # --- HR Gate Review ---

    async def run_hr_review(self, doc_id: int, profile, lessons: list[str], llm) -> dict:
        from jobhunt.llm.base import Message

        doc = self.get_document(doc_id)
        if not doc:
            raise ValueError(f"Document {doc_id} not found")

        profile_ctx = json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        lessons_text = "\n".join(f"- {r}" for r in lessons) if lessons else "None"

        prompt = f"""Review this generated {doc["doc_type"]} document against the candidate profile and generation rules.

## Candidate Profile
{profile_ctx}

## Generation Rules
{lessons_text}

## Document (LaTeX source)
{doc["latex_source"]}

Check for:
1. skill_verification: Are all listed skills actually in the candidate profile? Flag any inferred/added skills.
2. anti_ai_writing: Does the text use banned phrases (leveraged, spearheaded, synergy, passionate, dynamic, results-driven, em dashes)?
3. tone: Is the tone plain and factual (lagom), not hyperbolic?
4. ats_compliance: Is the document ATS-friendly (standard sections, no tables/columns)?
5. page_limit: Will this likely fit on one page?
6. template_adherence: Does it follow the required LaTeX structure?

Respond with VALID JSON only:
{{
  "verdict": "green|yellow|red",
  "issues": [
    {{
      "severity": "red|yellow",
      "category": "category_name",
      "description": "what's wrong",
      "suggestion": "how to fix it"
    }}
  ]
}}

verdict = "green" if no issues, "yellow" if only yellow issues, "red" if any red issues."""

        response = await llm.complete([
            Message(role="system", content="You are an HR document reviewer. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])

        review = json.loads(_clean_json(response))
        self.save_hr_review(doc_id, review)
        return review

    def save_hr_review(self, doc_id: int, review: dict) -> None:
        self._db.execute(
            "UPDATE documents SET hr_review = ? WHERE id = ?",
            (json.dumps(review), doc_id),
        )
