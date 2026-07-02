from __future__ import annotations

from jobhunt.db.engine import Database

BUILTIN_LESSONS = [
    {
        "key": "no-ai-buzzwords",
        "scope": "apply",
        "rule": "Never use: leveraged, spearheaded, synergy, cutting-edge, passionate, dynamic, results-driven",
    },
    {
        "key": "no-em-dash",
        "scope": "apply",
        "rule": "Never use em dashes (— or the LaTeX --- sequence)",
    },
    {
        "key": "lagom-tone",
        "scope": "apply",
        "rule": "Use plain, factual lagom tone - specific numbers and outcomes, not adjectives",
    },
    {
        "key": "no-skill-inflation",
        "scope": "apply",
        "rule": "Only list skills explicitly present in the candidate profile - never infer or add unlisted skills",
    },
    {
        "key": "one-page",
        "scope": "resume",
        "rule": "Resume must fit on exactly one page",
    },
]

# maps rule texts shipped by previous versions to their stable key (for backfill)
LEGACY_RULE_TO_KEY = {
    "Never use: leveraged, spearheaded, synergy, cutting-edge, passionate, dynamic, results-driven": "no-ai-buzzwords",
    "Never use em dashes (—)": "no-em-dash",
    "Use plain, factual lagom tone - specific numbers and outcomes, not adjectives": "lagom-tone",
    "Only list skills explicitly present in the candidate profile - never infer or add unlisted skills": "no-skill-inflation",
    "Resume must fit on exactly one page": "one-page",
}


class LessonsService:
    def __init__(self, db: Database):
        self._db = db

    def seed_builtins(self) -> None:
        legacy = self._db.fetch_all(
            "SELECT id, rule FROM lessons WHERE source = 'builtin' AND key IS NULL"
        )
        for row in legacy:
            key = LEGACY_RULE_TO_KEY.get(row["rule"])
            if key:
                self._db.execute(
                    "UPDATE lessons SET key = ? WHERE id = ?", (key, row["id"])
                )
        for lesson in BUILTIN_LESSONS:
            existing = self._db.fetch_one(
                "SELECT * FROM lessons WHERE key = ? AND source = 'builtin'",
                (lesson["key"],),
            )
            if not existing:
                self._db.execute(
                    "INSERT INTO lessons (scope, rule, source, key) VALUES (?, ?, 'builtin', ?)",
                    (lesson["scope"], lesson["rule"], lesson["key"]),
                )
            elif existing["rule"] != lesson["rule"] or existing["scope"] != lesson["scope"]:
                self._db.execute(
                    "UPDATE lessons SET rule = ?, scope = ? WHERE id = ?",
                    (lesson["rule"], lesson["scope"], existing["id"]),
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
