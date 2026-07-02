import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).parent / "schema.sql"


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")

    def init_schema(self):
        schema = SCHEMA_PATH.read_text()
        self._conn.executescript(schema)
        self._migrate()

    def _migrate(self):
        migrations = [
            ("jobs", "occupation_group", "TEXT NOT NULL DEFAULT ''"),
            ("jobs", "must_have_languages", "TEXT NOT NULL DEFAULT '[]'"),
            ("jobs", "lane", "TEXT NOT NULL DEFAULT ''"),
            ("jobs", "maybe_applied", "INTEGER NOT NULL DEFAULT 0"),
            ("jobs", "last_seen", "TEXT"),
            ("applications", "strategy", "TEXT"),
            ("documents", "hr_review", "TEXT"),
            ("lessons", "key", "TEXT"),
        ]
        tables_seen = {}
        for table, col, typedef in migrations:
            if table not in tables_seen:
                tables_seen[table] = {
                    row["name"]
                    for row in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
            if col not in tables_seen[table]:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typedef}")
        self._conn.commit()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur

    def fetch_one(self, sql: str, params: tuple = ()) -> dict | None:
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def fetch_all(self, sql: str, params: tuple = ()) -> list[dict]:
        rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self._conn.close()
