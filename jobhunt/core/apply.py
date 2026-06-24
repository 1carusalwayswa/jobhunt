from __future__ import annotations

from jobhunt.db.engine import Database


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
                "SELECT * FROM applications WHERE job_id = ? ORDER BY created_at DESC",
                (job_id,),
            )
        return self._db.fetch_all(
            "SELECT * FROM applications ORDER BY created_at DESC"
        )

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
