from __future__ import annotations

import json

from jobhunt.core.gates import evaluate_gates
from jobhunt.core.profile import Profile, ProfileService
from jobhunt.core.scanner import JobService
from jobhunt.core.scorer import score_job
from jobhunt.core.scoring_rules import ScoringRulesService
from jobhunt.db.engine import Database
from jobhunt.llm.base import LLMProvider


class ScannerService:
    def __init__(self, db: Database):
        self._db = db
        self._job_svc = JobService(db)
        self._rules_svc = ScoringRulesService(db)
        self._profile_svc = ProfileService(db)

    def _get_calibrations(self) -> list[dict]:
        return self._db.fetch_all(
            "SELECT * FROM calibrations ORDER BY id DESC LIMIT 5"
        )

    async def scan_manual(
        self, title: str, company: str, location: str,
        jd_text: str, llm: LLMProvider | None,
    ) -> dict:
        job = self._job_svc.create_job({
            "title": title, "company": company, "location": location,
            "jd_text": jd_text, "source": "manual",
        })

        gate_rules = self._rules_svc.list_rules(rule_type="gate")
        gate_result = evaluate_gates(job, gate_rules)

        if not gate_result["passed"]:
            self._db.execute(
                "INSERT INTO scores (job_id, score, rationale, gated_by) VALUES (?, 0, ?, ?)",
                (job["id"], f"Gated by {gate_result['gated_by']}", gate_result["gated_by"]),
            )
            score_row = self._db.fetch_one(
                "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                (job["id"],),
            )
            return {"job": job, "score": score_row}

        profile = self._profile_svc.get() or Profile()
        cap_tier_rules = self._rules_svc.list_rules(rule_type="cap") + self._rules_svc.list_rules(rule_type="tier")
        calibrations = self._get_calibrations()

        if llm:
            score_result = await score_job(job, profile, cap_tier_rules, llm, calibrations=calibrations)
        else:
            score_result = {"score": 0, "rationale": "No LLM configured", "matched_skills": []}

        self._db.execute(
            "INSERT INTO scores (job_id, score, rationale, matched_skills) VALUES (?, ?, ?, ?)",
            (job["id"], score_result["score"], score_result["rationale"],
             json.dumps(score_result["matched_skills"])),
        )
        score_row = self._db.fetch_one(
            "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
            (job["id"],),
        )
        return {"job": job, "score": score_row}

    async def rescore_job(self, job_id: int, llm: LLMProvider) -> dict | None:
        job = self._job_svc.get_job(job_id)
        if not job:
            return None
        profile = self._profile_svc.get() or Profile()
        cap_tier_rules = self._rules_svc.list_rules(rule_type="cap") + self._rules_svc.list_rules(rule_type="tier")
        calibrations = self._get_calibrations()
        score_result = await score_job(job, profile, cap_tier_rules, llm, calibrations=calibrations)
        self._db.execute(
            "INSERT INTO scores (job_id, score, rationale, matched_skills) VALUES (?, ?, ?, ?)",
            (job_id, score_result["score"], score_result["rationale"],
             json.dumps(score_result["matched_skills"])),
        )
        return self._db.fetch_one(
            "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
            (job_id,),
        )
