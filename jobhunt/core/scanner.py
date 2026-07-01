from __future__ import annotations

from jobhunt.db.engine import Database


class JobService:
    def __init__(self, db: Database):
        self._db = db

    def create_job(self, data: dict) -> dict:
        cur = self._db.execute(
            "INSERT INTO jobs (title, company, location, source_url, jd_text, source, occupation_group, must_have_languages, lane, maybe_applied) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (data["title"], data["company"], data.get("location", ""),
             data.get("source_url") or None, data.get("jd_text", ""), data.get("source", "manual"),
             data.get("occupation_group", ""), data.get("must_have_languages", "[]"),
             data.get("lane", ""), data.get("maybe_applied", 0)),
        )
        return self.get_job(cur.lastrowid)

    def get_job(self, job_id: int) -> dict | None:
        return self._db.fetch_one("SELECT * FROM jobs WHERE id = ?", (job_id,))

    def list_jobs(
        self, status: str | None = None, sort_by: str = "fetched_at",
        limit: int = 100, offset: int = 0,
    ) -> list[dict]:
        allowed_sorts = {"fetched_at", "title", "company"}
        col = sort_by if sort_by in allowed_sorts else "fetched_at"
        if status:
            return self._db.fetch_all(
                f"SELECT * FROM jobs WHERE status = ? ORDER BY {col} DESC LIMIT ? OFFSET ?",
                (status, limit, offset),
            )
        return self._db.fetch_all(
            f"SELECT * FROM jobs ORDER BY {col} DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )

    def update_status(self, job_id: int, status: str) -> None:
        self._db.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))

    def count_jobs(self, status: str | None = None) -> int:
        if status:
            row = self._db.fetch_one("SELECT COUNT(*) as cnt FROM jobs WHERE status = ?", (status,))
        else:
            row = self._db.fetch_one("SELECT COUNT(*) as cnt FROM jobs")
        return row["cnt"] if row else 0
