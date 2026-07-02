import pytest
from jobhunt.db.engine import Database
from jobhunt.core.lessons import LessonsService, BUILTIN_LESSONS


@pytest.fixture
def lessons_svc(db):
    return LessonsService(db)


def test_lessons_table_exists(db):
    """lessons table should exist after schema init."""
    result = db.fetch_all(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='lessons'"
    )
    assert len(result) == 1


def test_lessons_columns(db):
    cols = db.fetch_all("PRAGMA table_info(lessons)")
    col_names = {c["name"] for c in cols}
    assert col_names == {"id", "scope", "rule", "source", "enabled", "key", "created_at"}


def test_applications_strategy_column(db):
    cols = db.fetch_all("PRAGMA table_info(applications)")
    col_names = {c["name"] for c in cols}
    assert "strategy" in col_names


def test_documents_hr_review_column(db):
    cols = db.fetch_all("PRAGMA table_info(documents)")
    col_names = {c["name"] for c in cols}
    assert "hr_review" in col_names


def test_seed_builtins(lessons_svc):
    lessons_svc.seed_builtins()
    lessons = lessons_svc.list_lessons()
    assert len(lessons) == len(BUILTIN_LESSONS)
    assert all(l["source"] == "builtin" for l in lessons)


def test_seed_builtins_idempotent(lessons_svc):
    lessons_svc.seed_builtins()
    lessons_svc.seed_builtins()
    lessons = lessons_svc.list_lessons()
    assert len(lessons) == len(BUILTIN_LESSONS)


def test_create_lesson(lessons_svc):
    lesson = lessons_svc.create_lesson("resume", "Always use Oxford comma")
    assert lesson["id"] is not None
    assert lesson["scope"] == "resume"
    assert lesson["rule"] == "Always use Oxford comma"
    assert lesson["source"] == "user"
    assert lesson["enabled"] == 1


def test_list_lessons_by_scope(lessons_svc):
    lessons_svc.seed_builtins()
    apply_lessons = lessons_svc.list_lessons(scope="apply")
    resume_lessons = lessons_svc.list_lessons(scope="resume")
    assert all(l["scope"] == "apply" for l in apply_lessons)
    assert all(l["scope"] == "resume" for l in resume_lessons)
    assert len(apply_lessons) + len(resume_lessons) <= len(BUILTIN_LESSONS)


def test_toggle_lesson(lessons_svc):
    lesson = lessons_svc.create_lesson("apply", "test rule")
    lessons_svc.toggle_lesson(lesson["id"], False)
    updated = lessons_svc.get_lesson(lesson["id"])
    assert updated["enabled"] == 0


def test_delete_lesson(lessons_svc):
    lesson = lessons_svc.create_lesson("apply", "temp rule")
    lessons_svc.delete_lesson(lesson["id"])
    assert lessons_svc.get_lesson(lesson["id"]) is None


def test_get_enabled_rules(lessons_svc):
    lessons_svc.seed_builtins()
    rules = lessons_svc.get_enabled_rules()
    assert len(rules) > 0
    assert all(isinstance(r, str) for r in rules)


def test_get_enabled_rules_by_scope(lessons_svc):
    lessons_svc.seed_builtins()
    rules = lessons_svc.get_enabled_rules(scope="resume")
    assert len(rules) >= 1
    lessons_svc.create_lesson("resume", "custom resume rule")
    rules_after = lessons_svc.get_enabled_rules(scope="resume")
    assert len(rules_after) == len(rules) + 1


def test_seed_backfills_keys_and_updates_text(db):
    from jobhunt.core.lessons import LessonsService

    # simulate a pre-migration DB state: legacy builtin rows without keys
    db.execute(
        "INSERT INTO lessons (scope, rule, source, enabled, key) VALUES (?, ?, 'builtin', 0, NULL)",
        ("apply", "Never use em dashes (—)"),
    )
    svc = LessonsService(db)
    svc.seed_builtins()

    row = db.fetch_one("SELECT * FROM lessons WHERE key = 'no-em-dash'")
    assert row is not None
    assert row["rule"] == "Never use em dashes (— or the LaTeX --- sequence)"
    assert row["enabled"] == 0  # user's disabled state preserved
    # no duplicate em-dash builtin
    rows = db.fetch_all("SELECT * FROM lessons WHERE source = 'builtin' AND rule LIKE '%em dash%'")
    assert len(rows) == 1


def test_seed_is_idempotent(db):
    from jobhunt.core.lessons import LessonsService

    svc = LessonsService(db)
    svc.seed_builtins()
    first = svc.list_lessons()
    svc.seed_builtins()
    assert svc.list_lessons() == first
    assert len(first) == 5
    assert all(l["key"] for l in first if l["source"] == "builtin")


def test_user_lessons_untouched_by_seed(db):
    from jobhunt.core.lessons import LessonsService

    svc = LessonsService(db)
    svc.seed_builtins()
    user = svc.create_lesson(scope="apply", rule="my custom rule")
    svc.seed_builtins()
    again = svc.get_lesson(user["id"])
    assert again["rule"] == "my custom rule"
    assert again["key"] is None
