from jobhunt.db.engine import Database


def test_init_schema(db):
    tables = db.fetch_all(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    names = [r["name"] for r in tables]
    assert "profiles" in names
    assert "jobs" in names
    assert "settings" in names
    assert "scoring_rules" in names


def test_settings_crud(db):
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?)", ("llm_provider", "claude"))
    row = db.fetch_one("SELECT value FROM settings WHERE key = ?", ("llm_provider",))
    assert row["value"] == "claude"

    db.execute("UPDATE settings SET value = ? WHERE key = ?", ("openai", "llm_provider"))
    row = db.fetch_one("SELECT value FROM settings WHERE key = ?", ("llm_provider",))
    assert row["value"] == "openai"
