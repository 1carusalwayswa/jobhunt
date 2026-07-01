from __future__ import annotations

from difflib import SequenceMatcher

from jobhunt.db.engine import Database


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, (a or "").lower(), (b or "").lower()).ratio()


class DedupService:
    def __init__(self, db: Database):
        self._db = db

    def dedup_jobs(self, raw_jobs: list[dict]) -> list[dict]:
        new_jobs = []
        for job in raw_jobs:
            source_url = job.get("source_url", "")
            if not source_url:
                new_jobs.append(job)
                continue
            existing = self._db.fetch_one(
                "SELECT id FROM jobs WHERE source_url = ?", (source_url,)
            )
            if existing:
                self._db.execute(
                    "UPDATE jobs SET last_seen = datetime('now') WHERE id = ?",
                    (existing["id"],),
                )
            else:
                new_jobs.append(job)
        return new_jobs

    def flag_maybe_applied(self, jobs: list[dict], threshold: float = 0.8) -> list[dict]:
        applied = self._db.fetch_all(
            "SELECT j.title, j.company FROM jobs j "
            "JOIN applications a ON a.job_id = j.id"
        )
        if not applied:
            return jobs
        for job in jobs:
            job["maybe_applied"] = any(
                _similar(job.get("title", ""), row["title"]) >= threshold
                and _similar(job.get("company", ""), row["company"]) >= 0.5
                for row in applied
            )
        return jobs
