from __future__ import annotations

from jobhunt.db.engine import Database

BUILTIN_LESSONS = [
    {
        "scope": "apply",
        "rule": "Never use: leveraged, spearheaded, synergy, cutting-edge, passionate, dynamic, results-driven",
    },
    {
        "scope": "apply",
        "rule": "Never use em dashes (—)",
    },
    {
        "scope": "apply",
        "rule": "Use plain, factual lagom tone - specific numbers and outcomes, not adjectives",
    },
    {
        "scope": "apply",
        "rule": "Only list skills explicitly present in the candidate profile - never infer or add unlisted skills",
    },
    {
        "scope": "resume",
        "rule": "Resume must fit on exactly one page",
    },
]


class LessonsService:
    def __init__(self, db: Database):
        self._db = db

    def seed_builtins(self) -> None:
        for lesson in BUILTIN_LESSONS:
            existing = self._db.fetch_one(
                "SELECT id FROM lessons WHERE rule = ? AND source = 'builtin'",
                (lesson["rule"],),
            )
            if not existing:
                self._db.execute(
                    "INSERT INTO lessons (scope, rule, source) VALUES (?, ?, 'builtin')",
                    (lesson["scope"], lesson["rule"]),
                )

    def list_lessons(self, scope: str | None = None) -> list[dict]:
        if scope:
            return self._db.fetch_all(
                "SELECT * FROM lessons WHERE scope = ? ORDER BY id", (scope,)
            )
        return self._db.fetch_all("SELECT * FROM lessons ORDER BY id")

    def get_lesson(self, lesson_id: int) -> dict | None:
        return self._db.fetch_one("SELECT * FROM lessons WHERE id = ?", (lesson_id,))

    def create_lesson(self, scope: str, rule: str, source: str = "user") -> dict:
        cur = self._db.execute(
            "INSERT INTO lessons (scope, rule, source) VALUES (?, ?, ?)",
            (scope, rule, source),
        )
        return self.get_lesson(cur.lastrowid)

    def toggle_lesson(self, lesson_id: int, enabled: bool) -> None:
        self._db.execute(
            "UPDATE lessons SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, lesson_id),
        )

    def delete_lesson(self, lesson_id: int) -> None:
        self._db.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))

    def get_enabled_rules(self, scope: str | None = None) -> list[str]:
        if scope:
            rows = self._db.fetch_all(
                "SELECT rule FROM lessons WHERE enabled = 1 AND scope = ? ORDER BY id",
                (scope,),
            )
        else:
            rows = self._db.fetch_all(
                "SELECT rule FROM lessons WHERE enabled = 1 ORDER BY id"
            )
        return [r["rule"] for r in rows]
