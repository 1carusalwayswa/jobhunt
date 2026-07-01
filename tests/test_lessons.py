import pytest
from jobhunt.db.engine import Database


def test_lessons_table_exists(db):
    """lessons table should exist after schema init."""
    result = db.fetch_all(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='lessons'"
    )
    assert len(result) == 1


def test_lessons_columns(db):
    cols = db.fetch_all("PRAGMA table_info(lessons)")
    col_names = {c["name"] for c in cols}
    assert col_names == {"id", "scope", "rule", "source", "enabled", "created_at"}


def test_applications_strategy_column(db):
    cols = db.fetch_all("PRAGMA table_info(applications)")
    col_names = {c["name"] for c in cols}
    assert "strategy" in col_names


def test_documents_hr_review_column(db):
    cols = db.fetch_all("PRAGMA table_info(documents)")
    col_names = {c["name"] for c in cols}
    assert "hr_review" in col_names
