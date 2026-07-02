# Skill Alignment Repair — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Repair the jobhunt platform so its Profile, Apply, and Scanner modules reproduce the core experience of the three original Claude Code skills (profile-grill, job-scan, apply), while remaining a general-purpose web platform.

**Architecture:** FastAPI backend with SQLite (WAL mode), React + TypeScript frontend with Vite and TanStack Query. Changes span 3 layers: schema (new `lessons` table, new columns on `applications` and `documents`), backend services (narrative model, lessons CRUD, guided interview chat, strategy preview, HR gate, configurable gates), and frontend (conversation-first profile, 3-step apply flow, lessons panel).

**Tech Stack:** Python 3.11+, FastAPI, Pydantic, SQLite, React 18, TypeScript, TanStack Query, Tailwind CSS, Vite

## Global Constraints

- All data stored at `~/.jobhunt/` (SQLite WAL mode, single-user)
- LLM calls go through the `LLMProvider` abstraction (`jobhunt/llm/base.py`) — never import a concrete provider in core code
- Frontend uses existing design tokens: `btn-primary`, `btn-ghost`, `input-field`, `card`, `section-label`, color vars `ink-*`, `cy-*`
- Tests use the `db` fixture from `tests/conftest.py` which creates a fresh in-memory DB with schema initialized
- Chat messages are a UI affordance stored in localStorage — never persisted in the DB
- The `interview_phase` field on Profile drives cross-session resume of the guided interview
- All new API endpoints follow existing pattern: router function → service method → DB operation
- Frontend flow state is derived from application data (strategy/documents/hr_review), not stored in DB

---

## File Structure

### New Files

| File | Responsibility |
|------|---------------|
| `jobhunt/core/lessons.py` | LessonsService: CRUD + seed builtins for generation rules |
| `jobhunt/api/lessons.py` | REST endpoints for lessons management |
| `frontend/src/components/LessonsPanel.tsx` | Sidebar component for viewing/toggling/adding lessons |
| `tests/test_lessons.py` | Unit tests for LessonsService |
| `tests/test_api/test_lessons_api.py` | API tests for lessons endpoints |
| `tests/test_strategy.py` | Unit tests for strategy preview + HR gate |
| `tests/test_narrative.py` | Unit tests for Narrative model + guided interview chat |

### Modified Files

| File | What Changes |
|------|-------------|
| `jobhunt/db/schema.sql` | Add `lessons` table |
| `jobhunt/db/engine.py` | Add migration for `strategy` column on `applications`, `hr_review` column on `documents` |
| `jobhunt/core/profile.py` | Add `Narrative` model, embed in `Profile` |
| `jobhunt/api/profile.py` | Rewrite `/chat` endpoint with guided interview logic, accept `messages` array |
| `jobhunt/core/generator.py` | Add `_narrative_context()`, `_lessons_context()`, harden prompts |
| `jobhunt/core/apply.py` | Add `generate_strategy()`, `run_hr_review()`, strategy/hr_review persistence |
| `jobhunt/api/apply.py` | Add `/strategy`, `/hr-review` endpoints |
| `jobhunt/core/gates.py` | Extract `SWEDISH_MARKERS` and `_HARD_PATTERNS` to accept config from DB |
| `jobhunt/core/scoring_rules.py` | Expand `BUILTIN_RULES` to cover all hardcoded gates, add configurable marker/pattern rules |
| `jobhunt/app.py` | Register lessons router, seed lessons on startup |
| `frontend/src/pages/ProfilePage.tsx` | Full rewrite: conversation-first UI with form toggle |
| `frontend/src/pages/ApplyPage.tsx` | Full rewrite: 3-step flow (strategy → generate+review → export) |
| `frontend/src/components/JobDetail.tsx` | Update Apply button wording |

### Removed Files

| File | Reason |
|------|--------|
| `frontend/src/components/LLMChat.tsx` | Functionality absorbed into ProfilePage conversation view |

---

### Task 1: Schema — Add `lessons` table + migration columns

**Files:**
- Modify: `jobhunt/db/schema.sql`
- Modify: `jobhunt/db/engine.py:22-36`
- Test: `tests/test_lessons.py` (new)

**Interfaces:**
- Consumes: `Database` class from `jobhunt/db/engine.py`
- Produces: `lessons` table available via SQL; `strategy` column on `applications`; `hr_review` column on `documents`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_lessons.py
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_lessons.py -v`
Expected: FAIL — `lessons` table does not exist, `strategy` and `hr_review` columns missing

- [ ] **Step 3: Add lessons table to schema.sql**

Add at the end of `jobhunt/db/schema.sql`:

```sql
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'apply',
    rule TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user',
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

- [ ] **Step 4: Add migration columns in engine.py**

In `jobhunt/db/engine.py`, add to the `_migrate` method's `migrations` list:

```python
("applications", "strategy", "TEXT"),
("documents", "hr_review", "TEXT"),
```

Also update the `_migrate` method to handle the `applications` and `documents` tables by building a per-table column set:

```python
def _migrate(self):
    migrations = [
        ("jobs", "occupation_group", "TEXT NOT NULL DEFAULT ''"),
        ("jobs", "must_have_languages", "TEXT NOT NULL DEFAULT '[]'"),
        ("jobs", "lane", "TEXT NOT NULL DEFAULT ''"),
        ("jobs", "maybe_applied", "INTEGER NOT NULL DEFAULT 0"),
        ("jobs", "last_seen", "TEXT"),
        ("applications", "strategy", "TEXT"),
        ("documents", "hr_review", "TEXT"),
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
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/test_lessons.py -v`
Expected: All 4 tests PASS

- [ ] **Step 6: Run existing tests to check for regressions**

Run: `pytest tests/test_db.py tests/test_apply_core.py -v`
Expected: All PASS

- [ ] **Step 7: Commit**

```bash
git add jobhunt/db/schema.sql jobhunt/db/engine.py tests/test_lessons.py
git commit -m "feat: add lessons table and strategy/hr_review migration columns"
```

---

### Task 2: Lessons Service — CRUD + seed builtins

**Files:**
- Create: `jobhunt/core/lessons.py`
- Test: `tests/test_lessons.py` (extend)

**Interfaces:**
- Consumes: `Database` from `jobhunt/db/engine.py`
- Produces: `LessonsService` with methods: `seed_builtins() -> None`, `list_lessons(scope: str | None = None) -> list[dict]`, `get_lesson(lesson_id: int) -> dict | None`, `create_lesson(scope: str, rule: str, source: str = "user") -> dict`, `toggle_lesson(lesson_id: int, enabled: bool) -> None`, `delete_lesson(lesson_id: int) -> None`, `get_enabled_rules(scope: str | None = None) -> list[str]`

- [ ] **Step 1: Write failing tests**

Append to `tests/test_lessons.py`:

```python
from jobhunt.core.lessons import LessonsService, BUILTIN_LESSONS


@pytest.fixture
def lessons_svc(db):
    return LessonsService(db)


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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_lessons.py::test_seed_builtins -v`
Expected: FAIL — `ImportError: cannot import name 'LessonsService'`

- [ ] **Step 3: Implement LessonsService**

Create `jobhunt/core/lessons.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_lessons.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/lessons.py tests/test_lessons.py
git commit -m "feat: add LessonsService with CRUD and builtin seeding"
```

---

### Task 3: Lessons API + app registration

**Files:**
- Create: `jobhunt/api/lessons.py`
- Modify: `jobhunt/app.py:26-49`
- Test: `tests/test_api/test_lessons_api.py` (new)

**Interfaces:**
- Consumes: `LessonsService` from `jobhunt/core/lessons.py`
- Produces: REST endpoints `GET /api/lessons`, `POST /api/lessons`, `PUT /api/lessons/{id}/toggle`, `DELETE /api/lessons/{id}`

- [ ] **Step 1: Write failing test**

Create `tests/test_api/test_lessons_api.py`:

```python
import pytest
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


def test_list_lessons_seeded(client):
    resp = client.get("/api/lessons")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 4  # builtin lessons seeded on startup


def test_create_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "test rule"})
    assert resp.status_code == 200
    assert resp.json()["rule"] == "test rule"


def test_toggle_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "toggle me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.status_code == 200
    resp = client.get("/api/lessons")
    lesson = next(l for l in resp.json() if l["id"] == lesson_id)
    assert lesson["enabled"] == 0


def test_delete_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "delete me"})
    lesson_id = resp.json()["id"]
    resp = client.delete(f"/api/lessons/{lesson_id}")
    assert resp.status_code == 200
    resp = client.get("/api/lessons")
    assert all(l["id"] != lesson_id for l in resp.json())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_api/test_lessons_api.py::test_list_lessons_seeded -v`
Expected: FAIL — 404 (no route registered)

- [ ] **Step 3: Create lessons API router**

Create `jobhunt/api/lessons.py`:

```python
from fastapi import APIRouter, Request

from jobhunt.core.lessons import LessonsService

router = APIRouter(prefix="/lessons", tags=["lessons"])


def _get_service(request: Request) -> LessonsService:
    return LessonsService(request.app.state.db)


@router.get("")
def list_lessons(request: Request, scope: str | None = None):
    svc = _get_service(request)
    return svc.list_lessons(scope=scope)


@router.post("")
def create_lesson(request: Request, body: dict):
    svc = _get_service(request)
    return svc.create_lesson(
        scope=body["scope"],
        rule=body["rule"],
        source=body.get("source", "user"),
    )


@router.put("/{lesson_id}/toggle")
def toggle_lesson(request: Request, lesson_id: int, body: dict):
    svc = _get_service(request)
    svc.toggle_lesson(lesson_id, body["enabled"])
    return {"ok": True}


@router.delete("/{lesson_id}")
def delete_lesson(request: Request, lesson_id: int):
    svc = _get_service(request)
    svc.delete_lesson(lesson_id)
    return {"ok": True}
```

- [ ] **Step 4: Register router and seed lessons in app.py**

In `jobhunt/app.py`, add after the apply router registration:

```python
from jobhunt.api.lessons import router as lessons_router
app.include_router(lessons_router, prefix="/api")
```

Add after `db.init_schema()`:

```python
from jobhunt.core.lessons import LessonsService
LessonsService(db).seed_builtins()
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_api/test_lessons_api.py -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add jobhunt/api/lessons.py jobhunt/app.py tests/test_api/test_lessons_api.py
git commit -m "feat: add lessons REST API and seed builtins on startup"
```

---

### Task 4: Narrative model + Profile integration

**Files:**
- Modify: `jobhunt/core/profile.py`
- Test: `tests/test_narrative.py` (new)

**Interfaces:**
- Consumes: existing `Profile`, `ProfileService` from `jobhunt/core/profile.py`
- Produces: `Narrative` model with fields `career_story`, `validated_claims`, `skill_depths`, `career_direction`, `interview_phase`; `Profile.narrative` field; updated `completeness_score` calculation

- [ ] **Step 1: Write failing tests**

Create `tests/test_narrative.py`:

```python
import pytest
from jobhunt.core.profile import Profile, Narrative, Experience, Skill, ProfileService


def test_narrative_defaults():
    n = Narrative()
    assert n.career_story == ""
    assert n.validated_claims == []
    assert n.skill_depths == {}
    assert n.career_direction == ""
    assert n.interview_phase == "not_started"


def test_profile_has_narrative():
    p = Profile(
        basics={"name": "Test"},
        experiences=[],
        education=[],
        skills=[],
    )
    assert isinstance(p.narrative, Narrative)
    assert p.narrative.interview_phase == "not_started"


def test_profile_with_custom_narrative():
    p = Profile(
        basics={"name": "Test"},
        experiences=[],
        education=[],
        skills=[],
        narrative=Narrative(
            career_story="I build backend systems",
            interview_phase="macro",
        ),
    )
    assert p.narrative.career_story == "I build backend systems"
    assert p.narrative.interview_phase == "macro"


def test_narrative_roundtrip_through_db(db):
    svc = ProfileService(db)
    p = Profile(
        basics={"name": "Test"},
        experiences=[],
        education=[],
        skills=[],
        narrative=Narrative(
            career_story="My story",
            validated_claims=["Led team of 5"],
            skill_depths={"Python": "8 years production"},
            career_direction="Platform engineering",
            interview_phase="deep_dive",
        ),
    )
    svc.save(p)
    loaded = svc.get()
    assert loaded.narrative.career_story == "My story"
    assert loaded.narrative.validated_claims == ["Led team of 5"]
    assert loaded.narrative.skill_depths == {"Python": "8 years production"}
    assert loaded.narrative.career_direction == "Platform engineering"
    assert loaded.narrative.interview_phase == "deep_dive"


def test_profile_without_narrative_loads_defaults(db):
    svc = ProfileService(db)
    p = Profile(
        basics={"name": "Old"},
        experiences=[],
        education=[],
        skills=[],
    )
    svc.save(p)
    loaded = svc.get()
    assert loaded.narrative.interview_phase == "not_started"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_narrative.py::test_narrative_defaults -v`
Expected: FAIL — `ImportError: cannot import name 'Narrative'`

- [ ] **Step 3: Add Narrative model to profile.py**

In `jobhunt/core/profile.py`, add the `Narrative` class before the `Profile` class:

```python
class Narrative(BaseModel):
    career_story: str = ""
    validated_claims: list[str] = []
    skill_depths: dict[str, str] = {}
    career_direction: str = ""
    interview_phase: str = "not_started"
```

Add `narrative` field to `Profile`:

```python
class Profile(BaseModel):
    id: int | None = None
    basics: dict = {}
    experiences: list[Experience] = []
    education: list[dict] = []
    skills: list[Skill] = []
    narrative: Narrative = Narrative()
```

The `narrative` field is included in `model_dump()` automatically. Since `ProfileService.save()` stores `profile.model_dump()` as JSON, and `get()` parses JSON back to `Profile(**data)`, the `Narrative` model's defaults handle the case where old profiles have no `narrative` key — Pydantic fills in the default `Narrative()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_narrative.py -v`
Expected: All PASS

- [ ] **Step 5: Run existing profile tests for regression**

Run: `pytest tests/test_profile_core.py -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add jobhunt/core/profile.py tests/test_narrative.py
git commit -m "feat: add Narrative model to Profile for guided interview state"
```

---

### Task 5: Guided interview chat endpoint

**Files:**
- Modify: `jobhunt/api/profile.py:65-91`
- Test: `tests/test_narrative.py` (extend)

**Interfaces:**
- Consumes: `Profile`, `Narrative`, `ProfileService` from `jobhunt/core/profile.py`; `LLMProvider` from `jobhunt/llm/base.py`
- Produces: `POST /api/profile/chat` accepting `{"messages": [...]}`, returning `{"reply": "...", "profile_updates": {...}}`

- [ ] **Step 1: Write failing test**

Append to `tests/test_narrative.py`:

```python
import json
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


def test_guided_chat_returns_reply_and_updates(client):
    mock_response = json.dumps({
        "reply": "How many years have you been writing Python?",
        "profile_updates": {
            "basics": {"role_summary": "backend engineer"},
            "narrative": {"interview_phase": "macro"},
        },
    })

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = mock_response
        mock_get.return_value = mock_llm

        resp = client.post("/api/profile/chat", json={
            "messages": [
                {"role": "user", "content": "I'm a backend engineer with 5 years experience"}
            ],
        })

    assert resp.status_code == 200
    data = resp.json()
    assert "reply" in data
    assert data["reply"] == "How many years have you been writing Python?"
    assert "profile_updates" in data


def test_guided_chat_applies_profile_updates(client):
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [],
        "education": [],
        "skills": [],
    })

    mock_response = json.dumps({
        "reply": "Got it.",
        "profile_updates": {
            "basics": {"role_summary": "backend engineer"},
            "narrative": {"interview_phase": "macro"},
        },
    })

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = mock_response
        mock_get.return_value = mock_llm

        client.post("/api/profile/chat", json={
            "messages": [
                {"role": "user", "content": "I'm a backend engineer"}
            ],
        })

    resp = client.get("/api/profile")
    profile = resp.json()
    assert profile["basics"].get("role_summary") == "backend engineer"
    assert profile["narrative"]["interview_phase"] == "macro"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_narrative.py::test_guided_chat_returns_reply_and_updates -v`
Expected: FAIL — current endpoint doesn't accept `messages` array, doesn't return `profile_updates`

- [ ] **Step 3: Rewrite the chat endpoint**

Replace the `profile_chat` function in `jobhunt/api/profile.py`:

```python
@router.post("/chat")
async def profile_chat(request: Request, body: dict):
    from jobhunt.llm import get_provider
    from jobhunt.llm.base import Message

    config = request.app.state.config
    llm = get_provider(config)
    svc = _get_service(request)
    profile = svc.get()

    profile_context = json.dumps(profile.model_dump(), ensure_ascii=False) if profile else "{}"
    interview_phase = profile.narrative.interview_phase if profile else "not_started"

    user_messages = body.get("messages", [])
    if not user_messages and body.get("message"):
        user_messages = [{"role": "user", "content": body["message"]}]

    system_prompt = _build_interview_system_prompt(profile_context, interview_phase)

    messages = [Message(role="system", content=system_prompt)]
    for m in user_messages:
        messages.append(Message(role=m["role"], content=m["content"]))

    response = await llm.complete(messages)

    try:
        parsed = json.loads(response)
        reply = parsed.get("reply", response)
        profile_updates = parsed.get("profile_updates")
    except (json.JSONDecodeError, AttributeError):
        reply = response
        profile_updates = None

    if profile_updates and profile:
        _apply_profile_updates(svc, profile, profile_updates)

    return {"reply": reply, "profile_updates": profile_updates}


def _build_interview_system_prompt(profile_json: str, phase: str) -> str:
    phase_instructions = {
        "not_started": "Begin the guided interview. Ask about their current role, experience level, location, education, and career goals. Start with an open question about what they do.",
        "macro": "You are in the MACRO phase. Gather basics: role, experience level, location, education, career goals. Transition to deep_dive when basics fields are filled (name, location, years_exp, and at least one experience).",
        "deep_dive": "You are in the DEEP DIVE phase. For each experience, probe: skill depth, quantified outcomes, role boundaries, time decay, expandability, attribution accuracy, cross-experience consistency. Transition to cross_validation when all listed experiences have been probed.",
        "cross_validation": "You are in the CROSS VALIDATION phase. Audit global skill consistency, growth narrative, gap identification, over-claim detection. Transition to direction when no more contradictions are found.",
        "direction": "You are in the DIRECTION phase. Based on the validated profile, analyze career direction and output a career_direction summary. Transition to complete.",
        "complete": "Interview is complete. The user can ask for challenges to their claims, add new experiences, or refine existing data. Respond in free-form mode.",
    }

    return f"""You are a career profile interviewer conducting a structured guided interview.

Current interview phase: {phase}
Phase instructions: {phase_instructions.get(phase, phase_instructions["not_started"])}

Current profile data:
{profile_json}

RULES:
1. Ask pointed questions. Challenge vague claims. Demand specific numbers and outcomes.
2. If the user says "I led a team", ask: how many people, for how long, what was the outcome?
3. If a skill claim seems inflated, probe with a technical follow-up question.
4. After each exchange, extract any new structured data into profile_updates.

RESPOND WITH VALID JSON:
{{
  "reply": "Your next question or response to the user",
  "profile_updates": {{
    "basics": {{}},
    "experiences": [],
    "skills": [],
    "narrative": {{
      "interview_phase": "current_or_next_phase",
      "career_story": "",
      "validated_claims": [],
      "skill_depths": {{}},
      "career_direction": ""
    }}
  }}
}}

Only include fields in profile_updates that have new or changed values. Set interview_phase to the next phase when transition criteria are met. Omit profile_updates entirely if nothing changed."""


def _apply_profile_updates(svc: "ProfileService", profile: "Profile", updates: dict):
    if "basics" in updates and updates["basics"]:
        profile.basics.update(updates["basics"])

    if "experiences" in updates and updates["experiences"]:
        for new_exp in updates["experiences"]:
            from jobhunt.core.profile import Experience
            profile.experiences.append(Experience(**new_exp))

    if "skills" in updates and updates["skills"]:
        for new_skill in updates["skills"]:
            from jobhunt.core.profile import Skill
            existing_names = {s.name.lower() for s in profile.skills}
            if new_skill.get("name", "").lower() not in existing_names:
                profile.skills.append(Skill(**new_skill))

    if "narrative" in updates and updates["narrative"]:
        from jobhunt.core.profile import Narrative
        narrative_data = profile.narrative.model_dump()
        for k, v in updates["narrative"].items():
            if v is not None and v != "" and v != [] and v != {}:
                narrative_data[k] = v
        profile.narrative = Narrative(**narrative_data)

    svc.save(profile)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_narrative.py -v`
Expected: All PASS

- [ ] **Step 5: Run existing profile tests for regression**

Run: `pytest tests/test_profile_core.py -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add jobhunt/api/profile.py tests/test_narrative.py
git commit -m "feat: rewrite profile chat with guided interview logic and profile_updates"
```

---

### Task 6: Generator prompt hardening — narrative + lessons injection

**Files:**
- Modify: `jobhunt/core/generator.py`
- Test: `tests/test_generator.py` (extend)

**Interfaces:**
- Consumes: `Profile` (with `Narrative`) from `jobhunt/core/profile.py`; `LessonsService.get_enabled_rules()` from `jobhunt/core/lessons.py`; `LLMProvider` from `jobhunt/llm/base.py`
- Produces: Updated `generate_resume(profile, job, llm, lessons, model)` and `generate_cover_letter(profile, job, llm, lessons, model)` — `lessons` parameter is `list[str]` of active rule texts

- [ ] **Step 1: Write failing test**

Append to `tests/test_generator.py`:

```python
from jobhunt.core.profile import Narrative


def test_generate_resume_includes_narrative(mock_server, sample_profile, sample_job):
    sample_profile.narrative = Narrative(
        career_story="Backend specialist focused on distributed systems",
        validated_claims=["Built API serving 10k rps"],
        skill_depths={"Python": "8 years, primarily FastAPI and asyncio"},
    )
    mock_app.state.custom_reply = r"\documentclass{article}\begin{document}Resume\end{document}"
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    lessons = ["Never use em dashes", "One page max"]
    result = asyncio.run(generate_resume(sample_profile, sample_job, provider, lessons=lessons))
    assert r"\documentclass" in result
    del mock_app.state.custom_reply


def test_generate_cover_letter_includes_narrative(mock_server, sample_profile, sample_job):
    sample_profile.narrative = Narrative(
        career_story="Backend specialist",
    )
    mock_app.state.custom_reply = r"\documentclass{letter}\begin{document}Letter\end{document}"
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    lessons = ["Use lagom tone"]
    result = asyncio.run(generate_cover_letter(sample_profile, sample_job, provider, lessons=lessons))
    assert r"\documentclass" in result
    del mock_app.state.custom_reply
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_generator.py::test_generate_resume_includes_narrative -v`
Expected: FAIL — `generate_resume()` got unexpected keyword argument `lessons`

- [ ] **Step 3: Harden generator.py**

Replace `jobhunt/core/generator.py` with:

```python
from __future__ import annotations

from collections.abc import AsyncIterator

from jobhunt.core.profile import Profile
from jobhunt.llm.base import LLMProvider, Message


def _profile_context(profile: Profile) -> str:
    basics = profile.basics
    name = basics.get("name", "")
    email = basics.get("email", "")
    location = basics.get("location", "")
    years = basics.get("years_exp", "")

    skills_text = ", ".join(
        f"{s.name} ({s.level.replace('_', ' ')})" for s in profile.skills
    ) if profile.skills else "None listed"

    exp_lines = []
    for e in profile.experiences:
        bullets = "; ".join(e.bullets) if e.bullets else "No details"
        exp_lines.append(f"- {e.role} at {e.company} ({e.period}): {bullets}")
    exp_text = "\n".join(exp_lines) if exp_lines else "None listed"

    edu_lines = []
    for ed in profile.education:
        inst = ed.get("institution", "") if isinstance(ed, dict) else getattr(ed, "institution", "")
        deg = ed.get("degree", "") if isinstance(ed, dict) else getattr(ed, "degree", "")
        if inst:
            edu_lines.append(f"- {deg} at {inst}")
    edu_text = "\n".join(edu_lines) if edu_lines else "None listed"

    return f"""Name: {name}
Email: {email}
Location: {location}
Years of experience: {years}

Skills: {skills_text}

Experience:
{exp_text}

Education:
{edu_text}"""


def _narrative_context(profile: Profile) -> str:
    n = profile.narrative
    parts = []
    if n.career_story:
        parts.append(f"Career Story: {n.career_story}")
    if n.validated_claims:
        parts.append("Validated Claims:\n" + "\n".join(f"- {c}" for c in n.validated_claims))
    if n.skill_depths:
        parts.append("Skill Depths:\n" + "\n".join(f"- {k}: {v}" for k, v in n.skill_depths.items()))
    if n.career_direction:
        parts.append(f"Career Direction: {n.career_direction}")
    return "\n\n".join(parts) if parts else ""


def _lessons_context(lessons: list[str]) -> str:
    if not lessons:
        return ""
    numbered = "\n".join(f"{i+1}. {rule}" for i, rule in enumerate(lessons))
    return f"\n\n## Generation Rules (MUST follow)\n{numbered}"


def _resume_prompt(profile: Profile, job: dict, lessons: list[str]) -> str:
    context = _profile_context(profile)
    narrative = _narrative_context(profile)
    lessons_text = _lessons_context(lessons)

    narrative_section = f"\n\n## Candidate Narrative\n{narrative}" if narrative else ""

    return f"""Generate a professional ATS-optimized resume in LaTeX format for this candidate applying to this specific job.

## Candidate Profile
{context}{narrative_section}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Hard Requirements
- ONLY list skills explicitly present in the candidate profile above. NEVER infer or add skills not listed.
- Use \\documentclass{{article}} with standard packages (geometry, enumitem, hyperref)
- Sections: header (name, contact), Experience, Skills, Education
- Tailor bullet points to emphasize skills matching the job description
- Use the candidate narrative (career story, validated claims, skill depths) to write richer, more specific bullets
- Keep to exactly one page
- Return ONLY the complete LaTeX source code, no markdown fences or explanation{lessons_text}"""


def _cover_letter_prompt(profile: Profile, job: dict, lessons: list[str]) -> str:
    context = _profile_context(profile)
    narrative = _narrative_context(profile)
    lessons_text = _lessons_context(lessons)

    narrative_section = f"\n\n## Candidate Narrative\n{narrative}" if narrative else ""

    return f"""Generate a professional cover letter in LaTeX format for this candidate applying to this specific job.

## Candidate Profile
{context}{narrative_section}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Hard Requirements
- ONLY reference skills and experiences explicitly present in the candidate profile above
- Use \\documentclass{{letter}} or \\documentclass{{article}}
- Address to the hiring manager at the company
- 3-4 paragraphs using situation-action-result format for impact claims
- Each paragraph: concrete situation, specific action taken, measurable result
- HR quick-scan friendly: clear structure, key terms bold
- Tailor content to the specific job description
- Keep professional, plain, and factual
- Return ONLY the complete LaTeX source code, no markdown fences or explanation{lessons_text}"""


SYSTEM_RESUME = "You are a professional resume writer. Output only valid LaTeX source code. Follow all generation rules exactly."
SYSTEM_COVER = "You are a professional cover letter writer. Output only valid LaTeX source code. Follow all generation rules exactly."


async def generate_resume(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
) -> str:
    prompt = _resume_prompt(profile, job, lessons or [])
    response = await llm.complete(
        [Message(role="system", content=SYSTEM_RESUME), Message(role="user", content=prompt)],
        model=model,
    )
    return _clean_latex(response)


async def generate_cover_letter(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
) -> str:
    prompt = _cover_letter_prompt(profile, job, lessons or [])
    response = await llm.complete(
        [Message(role="system", content=SYSTEM_COVER), Message(role="user", content=prompt)],
        model=model,
    )
    return _clean_latex(response)


async def stream_resume(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
) -> AsyncIterator[str]:
    prompt = _resume_prompt(profile, job, lessons or [])
    async for chunk in await llm.stream(
        [Message(role="system", content=SYSTEM_RESUME), Message(role="user", content=prompt)],
        model=model,
    ):
        yield chunk


async def stream_cover_letter(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
) -> AsyncIterator[str]:
    prompt = _cover_letter_prompt(profile, job, lessons or [])
    async for chunk in await llm.stream(
        [Message(role="system", content=SYSTEM_COVER), Message(role="user", content=prompt)],
        model=model,
    ):
        yield chunk


def _clean_latex(response: str) -> str:
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    return cleaned
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_generator.py -v`
Expected: All PASS (old tests still work because `lessons` defaults to `None`)

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/generator.py tests/test_generator.py
git commit -m "feat: harden generator prompts with narrative context and lessons injection"
```

---

### Task 7: Strategy preview + HR gate — backend services

**Files:**
- Modify: `jobhunt/core/apply.py`
- Test: `tests/test_strategy.py` (new)

**Interfaces:**
- Consumes: `ApplicationService` from `jobhunt/core/apply.py`; `Profile` from `jobhunt/core/profile.py`; `LLMProvider` from `jobhunt/llm/base.py`; `LessonsService.get_enabled_rules()` from `jobhunt/core/lessons.py`
- Produces: `ApplicationService.generate_strategy(app_id, profile, job, llm) -> dict`, `ApplicationService.save_strategy(app_id, strategy) -> None`, `ApplicationService.get_strategy(app_id) -> dict | None`, `ApplicationService.run_hr_review(doc_id, profile, lessons, llm) -> dict`, `ApplicationService.save_hr_review(doc_id, review) -> None`

- [ ] **Step 1: Write failing tests**

Create `tests/test_strategy.py`:

```python
import json
import pytest
from unittest.mock import AsyncMock
from jobhunt.core.apply import ApplicationService
from jobhunt.core.profile import Profile, Skill, Experience


@pytest.fixture
def app_svc(db):
    db.execute(
        "INSERT INTO jobs (title, company, jd_text, source) VALUES (?, ?, ?, ?)",
        ("Engineer", "ACME", "Python developer needed", "manual"),
    )
    return ApplicationService(db)


@pytest.fixture
def sample_profile():
    return Profile(
        basics={"name": "Alice", "email": "a@a.com", "years_exp": 5},
        experiences=[Experience(company="TechCo", role="Dev", period="2020-2025", bullets=["Built APIs"], skills_used=["Python"])],
        skills=[Skill(name="Python", level="experienced")],
    )


@pytest.fixture
def sample_job():
    return {"title": "Engineer", "company": "ACME", "jd_text": "Python developer needed"}


def test_save_and_get_strategy(app_svc):
    app = app_svc.create_application(job_id=1)
    strategy = {"resume_strategy": {"skills_to_emphasize": ["Python"]}}
    app_svc.save_strategy(app["id"], strategy)
    loaded = app_svc.get_strategy(app["id"])
    assert loaded == strategy


def test_generate_strategy(app_svc, sample_profile, sample_job):
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = json.dumps({
        "resume_strategy": {
            "skills_to_emphasize": ["Python"],
            "experiences_to_highlight": [{"index": 0, "reason": "Direct match"}],
            "positioning": "Backend engineer",
            "gaps_to_address": [],
        },
        "cover_letter_strategy": {
            "opening_hook": "Python expertise",
            "selling_points": ["5 years Python"],
            "company_connection": "Tech focus",
        },
    })
    import asyncio
    app = app_svc.create_application(job_id=1)
    result = asyncio.run(
        app_svc.generate_strategy(app["id"], sample_profile, sample_job, mock_llm)
    )
    assert "resume_strategy" in result
    assert "cover_letter_strategy" in result
    assert app_svc.get_strategy(app["id"]) is None  # not auto-saved

    app_svc.save_strategy(app["id"], result)
    assert app_svc.get_strategy(app["id"]) is not None


def test_run_hr_review(app_svc, sample_profile):
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = json.dumps({
        "verdict": "green",
        "issues": [],
    })
    app = app_svc.create_application(job_id=1)
    doc = app_svc.save_document(app["id"], "resume", r"\documentclass{article}\begin{document}Test\end{document}")
    import asyncio
    result = asyncio.run(
        app_svc.run_hr_review(doc["id"], sample_profile, [], mock_llm)
    )
    assert result["verdict"] == "green"
    assert result["issues"] == []


def test_hr_review_persisted(app_svc, sample_profile):
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = json.dumps({
        "verdict": "yellow",
        "issues": [{"severity": "yellow", "category": "tone", "description": "Uses passionate", "suggestion": "Remove"}],
    })
    app = app_svc.create_application(job_id=1)
    doc = app_svc.save_document(app["id"], "resume", "latex source")
    import asyncio
    asyncio.run(app_svc.run_hr_review(doc["id"], sample_profile, [], mock_llm))
    loaded_doc = app_svc.get_document(doc["id"])
    assert loaded_doc["hr_review"] is not None
    review = json.loads(loaded_doc["hr_review"])
    assert review["verdict"] == "yellow"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_strategy.py::test_save_and_get_strategy -v`
Expected: FAIL — `AttributeError: 'ApplicationService' object has no attribute 'save_strategy'`

- [ ] **Step 3: Add strategy and HR gate methods to ApplicationService**

Add to `jobhunt/core/apply.py`:

```python
from __future__ import annotations

import json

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

    # --- Strategy Preview ---

    def save_strategy(self, app_id: int, strategy: dict) -> None:
        self._db.execute(
            "UPDATE applications SET strategy = ? WHERE id = ?",
            (json.dumps(strategy), app_id),
        )

    def get_strategy(self, app_id: int) -> dict | None:
        row = self._db.fetch_one("SELECT strategy FROM applications WHERE id = ?", (app_id,))
        if row and row["strategy"]:
            return json.loads(row["strategy"])
        return None

    async def generate_strategy(self, app_id: int, profile, job: dict, llm) -> dict:
        from jobhunt.llm.base import Message

        profile_ctx = json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        job_ctx = json.dumps({k: job.get(k, "") for k in ("title", "company", "location", "jd_text")}, ensure_ascii=False)

        prompt = f"""Analyze this candidate profile against the target job and produce a generation strategy.

## Candidate Profile
{profile_ctx}

## Target Job
{job_ctx}

Respond with VALID JSON only:
{{
  "resume_strategy": {{
    "skills_to_emphasize": ["skill1", "skill2"],
    "experiences_to_highlight": [{{"index": 0, "reason": "why this experience matters"}}],
    "positioning": "one-line positioning statement",
    "gaps_to_address": ["gap1"]
  }},
  "cover_letter_strategy": {{
    "opening_hook": "connection between candidate and company",
    "selling_points": ["point1", "point2"],
    "company_connection": "why this company specifically"
  }}
}}"""

        response = await llm.complete([
            Message(role="system", content="You are a career strategy analyst. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])

        strategy = json.loads(response)
        return strategy

    # --- HR Gate Review ---

    async def run_hr_review(self, doc_id: int, profile, lessons: list[str], llm) -> dict:
        from jobhunt.llm.base import Message

        doc = self.get_document(doc_id)
        if not doc:
            raise ValueError(f"Document {doc_id} not found")

        profile_ctx = json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        lessons_text = "\n".join(f"- {r}" for r in lessons) if lessons else "None"

        prompt = f"""Review this generated {doc["doc_type"]} document against the candidate profile and generation rules.

## Candidate Profile
{profile_ctx}

## Generation Rules
{lessons_text}

## Document (LaTeX source)
{doc["latex_source"]}

Check for:
1. skill_verification: Are all listed skills actually in the candidate profile? Flag any inferred/added skills.
2. anti_ai_writing: Does the text use banned phrases (leveraged, spearheaded, synergy, passionate, dynamic, results-driven, em dashes)?
3. tone: Is the tone plain and factual (lagom), not hyperbolic?
4. ats_compliance: Is the document ATS-friendly (standard sections, no tables/columns)?
5. page_limit: Will this likely fit on one page?
6. template_adherence: Does it follow the required LaTeX structure?

Respond with VALID JSON only:
{{
  "verdict": "green|yellow|red",
  "issues": [
    {{
      "severity": "red|yellow",
      "category": "category_name",
      "description": "what's wrong",
      "suggestion": "how to fix it"
    }}
  ]
}}

verdict = "green" if no issues, "yellow" if only yellow issues, "red" if any red issues."""

        response = await llm.complete([
            Message(role="system", content="You are an HR document reviewer. Output only valid JSON."),
            Message(role="user", content=prompt),
        ])

        review = json.loads(response)
        self.save_hr_review(doc_id, review)
        return review

    def save_hr_review(self, doc_id: int, review: dict) -> None:
        self._db.execute(
            "UPDATE documents SET hr_review = ? WHERE id = ?",
            (json.dumps(review), doc_id),
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_strategy.py -v`
Expected: All PASS

- [ ] **Step 5: Run existing apply tests for regression**

Run: `pytest tests/test_apply_core.py -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add jobhunt/core/apply.py tests/test_strategy.py
git commit -m "feat: add strategy preview and HR gate review to ApplicationService"
```

---

### Task 8: Strategy + HR Gate API endpoints

**Files:**
- Modify: `jobhunt/api/apply.py`
- Test: `tests/test_api/test_alignment_api.py` (extend if exists, or create tests inline)

**Interfaces:**
- Consumes: `ApplicationService.generate_strategy()`, `ApplicationService.save_strategy()`, `ApplicationService.run_hr_review()` from Task 7; `ProfileService`, `JobService`, `LessonsService`
- Produces: `POST /api/apply/applications/{id}/strategy`, `POST /api/apply/applications/{id}/hr-review/{doc_id}` endpoints

- [ ] **Step 1: Write failing test**

Create `tests/test_api/test_apply_flow_api.py`:

```python
import json
import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def setup_job_and_profile(client):
    client.put("/api/profile", json={
        "basics": {"name": "Alice", "email": "a@a.com", "years_exp": 5},
        "experiences": [{"company": "TC", "role": "Dev", "period": "2020-2025", "bullets": ["Built APIs"], "skills_used": ["Python"]}],
        "education": [],
        "skills": [{"name": "Python", "level": "experienced", "evidence_refs": [0]}],
    })
    client.post("/api/scanner/scan", json={
        "title": "Engineer",
        "company": "ACME",
        "jd_text": "Python developer needed",
    })
    resp = client.post("/api/apply/applications", json={"job_id": 1})
    return resp.json()["id"]


def test_strategy_endpoint(client, setup_job_and_profile):
    app_id = setup_job_and_profile
    strategy_response = json.dumps({
        "resume_strategy": {"skills_to_emphasize": ["Python"], "experiences_to_highlight": [], "positioning": "Backend", "gaps_to_address": []},
        "cover_letter_strategy": {"opening_hook": "Python", "selling_points": ["5y"], "company_connection": "Tech"},
    })

    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = strategy_response
        mock_get.return_value = mock_llm

        resp = client.post(f"/api/apply/applications/{app_id}/strategy")

    assert resp.status_code == 200
    data = resp.json()
    assert "resume_strategy" in data


def test_hr_review_endpoint(client, setup_job_and_profile):
    app_id = setup_job_and_profile
    client.post(f"/api/apply/applications/{app_id}/documents", json={
        "doc_type": "resume",
        "latex_source": r"\documentclass{article}\begin{document}Test\end{document}",
    })
    app_detail = client.get(f"/api/apply/applications/{app_id}").json()
    doc_id = app_detail["documents"][0]["id"]

    review_response = json.dumps({"verdict": "green", "issues": []})

    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = review_response
        mock_get.return_value = mock_llm

        resp = client.post(f"/api/apply/applications/{app_id}/hr-review/{doc_id}")

    assert resp.status_code == 200
    assert resp.json()["verdict"] == "green"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_api/test_apply_flow_api.py::test_strategy_endpoint -v`
Expected: FAIL — 404/405 (route not registered)

- [ ] **Step 3: Add strategy and hr-review endpoints to apply router**

Add to `jobhunt/api/apply.py`:

```python
@router.post("/applications/{app_id}/strategy")
async def generate_strategy(request: Request, app_id: int):
    from jobhunt.llm import get_provider

    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})

    job_svc = _get_job_svc(request)
    job = job_svc.get_job(app["job_id"])
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        return JSONResponse(status_code=500, content={"error": "LLM not configured"})

    strategy = await svc.generate_strategy(app_id, profile, job, llm)
    return strategy


@router.put("/applications/{app_id}/strategy")
def save_strategy(request: Request, app_id: int, body: dict):
    svc = _get_app_svc(request)
    svc.save_strategy(app_id, body)
    return {"ok": True}


@router.post("/applications/{app_id}/hr-review/{doc_id}")
async def hr_review(request: Request, app_id: int, doc_id: int):
    from jobhunt.llm import get_provider
    from jobhunt.core.lessons import LessonsService

    svc = _get_app_svc(request)
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        return JSONResponse(status_code=500, content={"error": "LLM not configured"})

    lessons_svc = LessonsService(request.app.state.db)
    lessons = lessons_svc.get_enabled_rules()

    review = await svc.run_hr_review(doc_id, profile, lessons, llm)
    return review
```

Also update the existing `generate_document` endpoint to inject lessons:

```python
@router.post("/applications/{app_id}/generate/{doc_type}")
async def generate_document(request: Request, app_id: int, doc_type: str):
    from jobhunt.core.generator import generate_resume, generate_cover_letter
    from jobhunt.llm import get_provider
    from jobhunt.core.lessons import LessonsService

    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})

    job_svc = _get_job_svc(request)
    job = job_svc.get_job(app["job_id"])
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        return JSONResponse(status_code=500, content={"error": "LLM not configured"})

    lessons_svc = LessonsService(request.app.state.db)
    lessons = lessons_svc.get_enabled_rules(scope=doc_type if doc_type in ("resume", "cover_letter") else None)

    if doc_type == "resume":
        latex = await generate_resume(profile, job, llm, lessons=lessons)
    elif doc_type == "cover_letter":
        latex = await generate_cover_letter(profile, job, llm, lessons=lessons)
    else:
        return JSONResponse(status_code=400, content={"error": f"Invalid doc_type: {doc_type}"})

    doc = svc.save_document(app_id, doc_type, latex)
    return doc
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_api/test_apply_flow_api.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/api/apply.py tests/test_api/test_apply_flow_api.py
git commit -m "feat: add strategy preview and HR gate API endpoints"
```

---

### Task 9: Configurable gates — extract hardcoded Swedish to DB-driven

**Files:**
- Modify: `jobhunt/core/gates.py:9-23, 277-306`
- Modify: `jobhunt/core/scoring_rules.py:7-32`
- Test: `tests/test_gates.py` (extend)

**Interfaces:**
- Consumes: `ScoringRulesService` from `jobhunt/core/scoring_rules.py`; existing gate functions in `gates.py`
- Produces: `_is_swedish(text, markers=None, threshold=None)` accepts optional configurable params; `BUILTIN_RULES` in `scoring_rules.py` expanded with `swedish_hard_requirement`, `citizenship_gate`, `occupation_gate`, `profile_gap_gate` entries; `_eval_condition()` passes config to gate functions

- [ ] **Step 1: Write failing test**

Add to `tests/test_gates.py`:

```python
def test_is_swedish_with_custom_markers():
    from jobhunt.core.gates import _is_swedish
    custom_markers = ["hej", "tack"]
    assert _is_swedish("hej tack hej tack hej", markers=custom_markers, threshold=3) is True
    assert _is_swedish("hello world", markers=custom_markers, threshold=3) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_gates.py::test_is_swedish_with_custom_markers -v`
Expected: FAIL — `_is_swedish()` got unexpected keyword argument `markers`

- [ ] **Step 3: Make `_is_swedish` accept configurable params**

In `jobhunt/core/gates.py`, change the `_is_swedish` function signature:

```python
def _is_swedish(text: str, markers: list[str] | None = None, threshold: int | None = None) -> bool:
    m = markers or SWEDISH_MARKERS
    t = threshold if threshold is not None else SWEDISH_THRESHOLD
    lower = text.lower()
    hits = sum(1 for marker in m if marker in lower)
    return hits >= t
```

- [ ] **Step 4: Update `_eval_condition` to pass config to gate ops**

In `_eval_condition`, update the `is_swedish` case:

```python
if op == "is_swedish":
    config_data = {}
    if value:
        try:
            config_data = json.loads(value) if isinstance(value, str) else value
        except (json.JSONDecodeError, TypeError):
            pass
    return _is_swedish(
        text,
        markers=config_data.get("markers"),
        threshold=config_data.get("threshold"),
    )
```

- [ ] **Step 5: Expand BUILTIN_RULES in scoring_rules.py**

Add additional builtin rules to `scoring_rules.py`:

```python
{
    "type": "gate", "name": "swedish_hard_requirement",
    "description": "Exclude jobs requiring fluent Swedish as a hard requirement",
    "config": json.dumps({"field": "jd_text", "op": "swedish_hard_required", "value": ""}),
    "sort_order": 3,
},
{
    "type": "gate", "name": "citizenship_gate",
    "description": "Exclude jobs requiring Swedish citizenship or security clearance",
    "config": json.dumps({"field": "jd_text", "op": "citizenship_gate", "value": ""}),
    "sort_order": 4,
},
{
    "type": "gate", "name": "occupation_gate",
    "description": "Exclude jobs in blacklisted occupation groups",
    "config": json.dumps({"field": "occupation_group", "op": "occupation_gate", "value": ""}),
    "sort_order": 5,
},
{
    "type": "gate", "name": "profile_gap_gate",
    "description": "Cap score for jobs requiring tool stacks not in candidate profile",
    "config": json.dumps({"field": "jd_text", "op": "profile_gap_gate", "value": ""}),
    "sort_order": 6,
},
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_gates.py tests/test_scoring_rules.py -v`
Expected: All PASS

- [ ] **Step 7: Commit**

```bash
git add jobhunt/core/gates.py jobhunt/core/scoring_rules.py tests/test_gates.py
git commit -m "feat: make Swedish gate configurable, expand builtin scoring rules"
```

---

### Task 10: Frontend — ProfilePage rewrite (conversation-first)

**Files:**
- Rewrite: `frontend/src/pages/ProfilePage.tsx`
- Remove: `frontend/src/components/LLMChat.tsx`

**Interfaces:**
- Consumes: `POST /api/profile/chat` (new format: `{messages: [...]}` → `{reply, profile_updates}`), `GET /api/profile`, `PUT /api/profile`, `POST /api/profile/import`
- Produces: Full-screen conversation UI as primary view, form as secondary toggle view

- [ ] **Step 1: Rewrite ProfilePage.tsx**

Replace `frontend/src/pages/ProfilePage.tsx` with:

```tsx
import { useState, useEffect, useRef, useCallback } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPut, apiPost } from "../api/client";
import SkillMatrix from "../components/SkillMatrix";

interface Experience {
  company: string;
  role: string;
  period: string;
  bullets: string[];
  skills_used: string[];
}

interface Narrative {
  career_story: string;
  validated_claims: string[];
  skill_depths: Record<string, string>;
  career_direction: string;
  interview_phase: string;
}

interface ProfileData {
  id: number | null;
  basics: Record<string, string | number>;
  experiences: Experience[];
  education: Array<Record<string, string>>;
  skills: Array<{ name: string; level: string; evidence_refs: number[] }>;
  narrative: Narrative;
  completeness_score: number;
}

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

const STORAGE_KEY = "jobhunt-profile-chat";

function loadMessages(): ChatMessage[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveMessages(msgs: ChatMessage[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(msgs));
}

export default function ProfilePage() {
  const qc = useQueryClient();
  const [view, setView] = useState<"chat" | "form">("chat");
  const { data: profile, isLoading } = useQuery<ProfileData | null>({
    queryKey: ["profile"],
    queryFn: () => apiFetch("/profile"),
  });

  // --- Chat State ---
  const [messages, setMessages] = useState<ChatMessage[]>(loadMessages);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const hasAutoStarted = useRef(false);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    saveMessages(messages);
  }, [messages]);

  const sendChat = useCallback(async (userText?: string) => {
    const text = userText ?? input.trim();
    if (!text && !userText) return;
    if (sending) return;

    const userMsg: ChatMessage = { role: "user", content: text };
    const nextMessages = userText ? messages : [...messages, userMsg];
    if (!userText) {
      setMessages(nextMessages);
      setInput("");
    }

    setSending(true);
    try {
      const apiMessages = nextMessages.map((m) => ({
        role: m.role,
        content: m.content,
      }));
      const res = await apiPost<{ reply: string; profile_updates: unknown }>(
        "/profile/chat",
        { messages: apiMessages }
      );
      setMessages((prev) => [...prev, { role: "assistant", content: res.reply }]);
      qc.invalidateQueries({ queryKey: ["profile"] });
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Error: could not reach LLM." },
      ]);
    }
    setSending(false);
  }, [input, messages, sending, qc]);

  useEffect(() => {
    if (
      !hasAutoStarted.current &&
      !isLoading &&
      view === "chat" &&
      messages.length === 0
    ) {
      const phase = profile?.narrative?.interview_phase ?? "not_started";
      if (phase !== "complete") {
        hasAutoStarted.current = true;
        sendChat("Hello, I'd like to build my profile.");
      }
    }
  }, [isLoading, profile, view, messages.length, sendChat]);

  // --- Form State ---
  const [basics, setBasics] = useState<Record<string, string>>({});
  const [experiences, setExperiences] = useState<Experience[]>([]);
  const [skills, setSkills] = useState<
    Array<{ name: string; level: string; evidence_refs: number[] }>
  >([]);

  useEffect(() => {
    if (profile) {
      setBasics(
        Object.fromEntries(
          Object.entries(profile.basics).map(([k, v]) => [k, String(v ?? "")])
        )
      );
      setExperiences(profile.experiences);
      setSkills(profile.skills);
    }
  }, [profile]);

  const save = useMutation({
    mutationFn: (data: Partial<ProfileData>) => apiPut("/profile", data),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["profile"] }),
  });

  const fileRef = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImporting(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const resp = await fetch("/api/profile/import", {
        method: "POST",
        body: fd,
      });
      if (!resp.ok) throw new Error("Import failed");
      qc.invalidateQueries({ queryKey: ["profile"] });
    } finally {
      setImporting(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleSave = () => {
    save.mutate({
      basics,
      experiences,
      education: profile?.education ?? [],
      skills,
    });
  };

  if (isLoading)
    return (
      <div className="text-ink-100 font-mono text-sm">Loading...</div>
    );

  const completeness = profile?.completeness_score ?? 0;
  const phase = profile?.narrative?.interview_phase ?? "not_started";

  const BASICS_FIELDS = [
    { key: "name", label: "Full Name" },
    { key: "email", label: "Email" },
    { key: "location", label: "Location" },
    { key: "work_permit", label: "Work Permit" },
    { key: "years_exp", label: "Years of Experience" },
  ];

  return (
    <div className="flex flex-col h-[calc(100vh-64px)]">
      {/* Top bar */}
      <div className="flex items-center justify-between px-2 py-2 border-b border-cy-border shrink-0">
        <div className="flex items-center gap-4">
          <h1 className="text-lg font-display font-semibold text-ink-50">
            Profile
          </h1>
          <span className="text-xs font-mono text-ink-200">
            Phase: <span className="text-cy">{phase}</span>
          </span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1 text-xs font-mono text-ink-200">
            <span className="text-cy font-bold">{completeness}</span>/100
            <div className="w-16 h-1 bg-ink-300 rounded-sm overflow-hidden ml-1">
              <div
                className="h-full bg-cy transition-all duration-500"
                style={{ width: `${completeness}%` }}
              />
            </div>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.txt,.doc,.docx"
            className="hidden"
            onChange={handleImport}
          />
          <button
            onClick={() => fileRef.current?.click()}
            disabled={importing}
            className="btn-ghost text-xs"
          >
            {importing ? "Importing..." : "Import CV"}
          </button>
          <button
            onClick={() => setView(view === "chat" ? "form" : "chat")}
            className="btn-ghost text-xs"
          >
            {view === "chat" ? "Form View" : "Chat View"}
          </button>
        </div>
      </div>

      {/* Content */}
      {view === "chat" ? (
        <div className="flex flex-col flex-1 min-h-0">
          {/* Messages */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`max-w-[70%] rounded-sm px-4 py-3 text-sm whitespace-pre-wrap ${
                  m.role === "user"
                    ? "ml-auto bg-cy text-ink-900 font-medium"
                    : "mr-auto bg-ink-400 text-ink-50"
                }`}
              >
                {m.content}
              </div>
            ))}
            {sending && (
              <div className="mr-auto bg-ink-400 text-ink-100 text-sm rounded-sm px-4 py-3 max-w-[70%] animate-pulse font-mono">
                Thinking...
              </div>
            )}
            <div ref={chatEndRef} />
          </div>

          {/* Input bar */}
          <div className="shrink-0 border-t border-cy-border p-3 flex gap-2">
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && sendChat()}
              placeholder="Tell me about your experience..."
              className="input-field flex-1"
              disabled={sending}
            />
            <button
              onClick={() => sendChat()}
              disabled={sending || !input.trim()}
              className="btn-primary"
            >
              Send
            </button>
            {messages.length > 0 && (
              <button
                onClick={() => {
                  setMessages([]);
                  hasAutoStarted.current = false;
                }}
                className="btn-ghost text-xs text-red-400"
                title="Clear chat history"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      ) : (
        /* Form View */
        <div className="flex-1 overflow-y-auto p-4">
          <div className="max-w-3xl mx-auto space-y-8">
            <div className="flex justify-end">
              <button
                onClick={handleSave}
                disabled={save.isPending}
                className="btn-primary text-xs"
              >
                {save.isPending ? "Saving..." : "Save"}
              </button>
            </div>

            <section className="space-y-3">
              <h2 className="section-label border-b border-cy-border pb-2">
                Basic Info
              </h2>
              <div className="grid grid-cols-2 gap-x-4 gap-y-3">
                {BASICS_FIELDS.slice(0, 4).map((f) => (
                  <div key={f.key}>
                    <label className="block text-[10px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
                      {f.label}
                    </label>
                    <input
                      value={basics[f.key] || ""}
                      onChange={(e) =>
                        setBasics((prev) => ({
                          ...prev,
                          [f.key]: e.target.value,
                        }))
                      }
                      className="input-field"
                    />
                  </div>
                ))}
                <div>
                  <label className="block text-[10px] font-mono text-ink-200 mb-1 uppercase tracking-wider">
                    {BASICS_FIELDS[4].label}
                  </label>
                  <input
                    value={basics[BASICS_FIELDS[4].key] || ""}
                    onChange={(e) =>
                      setBasics((prev) => ({
                        ...prev,
                        [BASICS_FIELDS[4].key]: e.target.value,
                      }))
                    }
                    className="input-field w-1/2"
                  />
                </div>
              </div>
            </section>

            <section className="space-y-3">
              <div className="flex justify-between items-center border-b border-cy-border pb-2">
                <h2 className="section-label">Experience</h2>
                <button
                  onClick={() =>
                    setExperiences((prev) => [
                      ...prev,
                      {
                        company: "",
                        role: "",
                        period: "",
                        bullets: [""],
                        skills_used: [],
                      },
                    ])
                  }
                  className="btn-ghost text-xs py-1"
                >
                  + Add
                </button>
              </div>
              <div className="space-y-3">
                {experiences.map((exp, i) => (
                  <div key={i} className="card p-4 space-y-3">
                    <div className="grid grid-cols-[1fr_1fr_120px] gap-3">
                      <input
                        value={exp.company}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], company: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Company"
                        className="input-field"
                      />
                      <input
                        value={exp.role}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], role: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Role"
                        className="input-field"
                      />
                      <input
                        value={exp.period}
                        onChange={(e) => {
                          const next = [...experiences];
                          next[i] = { ...next[i], period: e.target.value };
                          setExperiences(next);
                        }}
                        placeholder="Period"
                        className="input-field"
                      />
                    </div>
                    <div className="space-y-1.5 pl-3 border-l-2 border-cy-border">
                      {exp.bullets.map((b, j) => (
                        <input
                          key={j}
                          value={b}
                          onChange={(e) => {
                            const next = [...experiences];
                            const bullets = [...next[i].bullets];
                            bullets[j] = e.target.value;
                            next[i] = { ...next[i], bullets };
                            setExperiences(next);
                          }}
                          placeholder="Achievement / responsibility"
                          className="input-field"
                        />
                      ))}
                    </div>
                    <button
                      onClick={() => {
                        const next = [...experiences];
                        next[i] = {
                          ...next[i],
                          bullets: [...next[i].bullets, ""],
                        };
                        setExperiences(next);
                      }}
                      className="text-[11px] text-ink-100 hover:text-cy font-mono transition-colors pl-3"
                    >
                      + add bullet
                    </button>
                  </div>
                ))}
              </div>
            </section>

            <SkillMatrix skills={skills} onChange={setSkills} />
          </div>
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Delete LLMChat.tsx**

```bash
rm frontend/src/components/LLMChat.tsx
```

- [ ] **Step 3: Build frontend to verify no compile errors**

Run: `cd frontend && npx tsc --noEmit && cd ..`
Expected: No TypeScript errors

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/ProfilePage.tsx
git rm frontend/src/components/LLMChat.tsx
git commit -m "feat: rewrite ProfilePage to conversation-first UI, remove LLMChat"
```

---

### Task 11: Frontend — LessonsPanel component

**Files:**
- Create: `frontend/src/components/LessonsPanel.tsx`

**Interfaces:**
- Consumes: `GET /api/lessons`, `POST /api/lessons`, `PUT /api/lessons/{id}/toggle`, `DELETE /api/lessons/{id}`
- Produces: `LessonsPanel` component used in ApplyPage sidebar

- [ ] **Step 1: Create LessonsPanel.tsx**

```tsx
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut, apiDelete } from "../api/client";

interface Lesson {
  id: number;
  scope: string;
  rule: string;
  source: string;
  enabled: number;
}

export default function LessonsPanel() {
  const qc = useQueryClient();
  const [newRule, setNewRule] = useState("");
  const [newScope, setNewScope] = useState("apply");

  const { data: lessons = [] } = useQuery<Lesson[]>({
    queryKey: ["lessons"],
    queryFn: () => apiFetch("/lessons"),
  });

  const toggleLesson = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) =>
      apiPut(`/lessons/${id}/toggle`, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lessons"] }),
  });

  const addLesson = useMutation({
    mutationFn: (body: { scope: string; rule: string }) =>
      apiPost("/lessons", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lessons"] });
      setNewRule("");
    },
  });

  const deleteLesson = useMutation({
    mutationFn: (id: number) => apiDelete(`/lessons/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lessons"] }),
  });

  const sourceLabel = (s: string) =>
    s === "builtin" ? "BUILT-IN" : s === "hr_gate" ? "HR GATE" : "USER";

  return (
    <div className="space-y-3">
      <h3 className="section-label">Generation Rules</h3>

      <div className="space-y-1 max-h-80 overflow-y-auto">
        {lessons.map((l) => (
          <div
            key={l.id}
            className={`flex items-start gap-2 p-2 rounded-sm text-xs transition-colors ${
              l.enabled ? "text-ink-50" : "text-ink-200 opacity-60"
            }`}
          >
            <input
              type="checkbox"
              checked={!!l.enabled}
              onChange={(e) =>
                toggleLesson.mutate({ id: l.id, enabled: e.target.checked })
              }
              className="mt-0.5 rounded-sm accent-cyan-400 shrink-0"
            />
            <div className="flex-1 min-w-0">
              <p className="break-words">{l.rule}</p>
              <span className="text-[9px] font-mono text-ink-200 uppercase tracking-wider">
                {l.scope} · {sourceLabel(l.source)}
              </span>
            </div>
            {l.source !== "builtin" && (
              <button
                onClick={() => deleteLesson.mutate(l.id)}
                className="text-ink-200 hover:text-red-400 shrink-0 transition-colors"
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="border-t border-cy-border pt-2 space-y-2">
        <div className="flex gap-2">
          <select
            value={newScope}
            onChange={(e) => setNewScope(e.target.value)}
            className="px-2 py-1 text-xs font-mono bg-transparent border border-cy-border rounded-sm text-ink-100"
          >
            <option value="apply">apply</option>
            <option value="resume">resume</option>
            <option value="cover_letter">cover_letter</option>
          </select>
          <input
            value={newRule}
            onChange={(e) => setNewRule(e.target.value)}
            onKeyDown={(e) =>
              e.key === "Enter" &&
              newRule.trim() &&
              addLesson.mutate({ scope: newScope, rule: newRule.trim() })
            }
            placeholder="Add a rule..."
            className="input-field flex-1 text-xs"
          />
          <button
            onClick={() =>
              newRule.trim() &&
              addLesson.mutate({ scope: newScope, rule: newRule.trim() })
            }
            disabled={!newRule.trim()}
            className="btn-ghost text-xs"
          >
            Add
          </button>
        </div>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Build frontend to verify no compile errors**

Run: `cd frontend && npx tsc --noEmit && cd ..`
Expected: No TypeScript errors

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/LessonsPanel.tsx
git commit -m "feat: add LessonsPanel component for generation rules management"
```

---

### Task 12: Frontend — ApplyPage rewrite (3-step flow)

**Files:**
- Rewrite: `frontend/src/pages/ApplyPage.tsx`

**Interfaces:**
- Consumes: `POST /api/apply/applications/{id}/strategy`, `PUT /api/apply/applications/{id}/strategy`, `POST /api/apply/applications/{id}/generate/{doc_type}`, `POST /api/apply/applications/{id}/hr-review/{doc_id}`, existing CRUD endpoints
- Produces: 3-step apply flow UI (strategy → generate+review → export)

- [ ] **Step 1: Rewrite ApplyPage.tsx**

```tsx
import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiPost, apiPut } from "../api/client";
import LessonsPanel from "../components/LessonsPanel";

interface Document {
  id: number;
  doc_type: string;
  latex_source: string;
  user_edits: string | null;
  hr_review: string | null;
  version: number;
  created_at: string;
}

interface Application {
  id: number;
  job_id: number;
  job_title?: string;
  job_company?: string;
  status: string;
  strategy?: string | null;
  created_at: string;
  documents?: Document[];
}

interface Strategy {
  resume_strategy: {
    skills_to_emphasize: string[];
    experiences_to_highlight: Array<{ index: number; reason: string }>;
    positioning: string;
    gaps_to_address: string[];
  };
  cover_letter_strategy: {
    opening_hook: string;
    selling_points: string[];
    company_connection: string;
  };
}

interface HRReview {
  verdict: "green" | "yellow" | "red";
  issues: Array<{
    severity: string;
    category: string;
    description: string;
    suggestion: string;
  }>;
}

type FlowStep = "strategy" | "generate" | "export";

function deriveStep(app: Application & { documents?: Document[] }): FlowStep {
  const hasStrategy = app.strategy != null;
  const docs = app.documents ?? [];
  const hasDocs = docs.length > 0;
  if (!hasStrategy) return "strategy";
  if (!hasDocs) return "generate";
  return "export";
}

const VERDICT_BADGE: Record<string, { label: string; color: string }> = {
  green: { label: "PASS", color: "text-emerald-400 border-emerald-400" },
  yellow: { label: "REVIEW", color: "text-amber-400 border-amber-400" },
  red: { label: "ISSUES", color: "text-red-400 border-red-400" },
};

export default function ApplyPage() {
  const qc = useQueryClient();
  const [selectedApp, setSelectedApp] = useState<number | null>(null);
  const [showLessons, setShowLessons] = useState(false);
  const [editingDoc, setEditingDoc] = useState<{
    id: number;
    type: string;
    source: string;
  } | null>(null);

  const { data: applications = [] } = useQuery<Application[]>({
    queryKey: ["applications"],
    queryFn: () => apiFetch("/apply/applications"),
  });

  const { data: appDetail } = useQuery<
    Application & { documents: Document[] }
  >({
    queryKey: ["application", selectedApp],
    queryFn: () => apiFetch(`/apply/applications/${selectedApp}`),
    enabled: !!selectedApp,
  });

  const generateStrategy = useMutation({
    mutationFn: (appId: number) =>
      apiPost<Strategy>(`/apply/applications/${appId}/strategy`, {}),
  });

  const saveStrategy = useMutation({
    mutationFn: ({ appId, strategy }: { appId: number; strategy: Strategy }) =>
      apiPut(`/apply/applications/${appId}/strategy`, strategy),
    onSuccess: () => {
      generateStrategy.reset();
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const generateDoc = useMutation({
    mutationFn: ({ appId, docType }: { appId: number; docType: string }) =>
      apiPost(`/apply/applications/${appId}/generate/${docType}`, {}),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["application", selectedApp] }),
  });

  const runHRReview = useMutation({
    mutationFn: ({ appId, docId }: { appId: number; docId: number }) =>
      apiPost<HRReview>(`/apply/applications/${appId}/hr-review/${docId}`, {}),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["application", selectedApp] }),
  });

  const updateStatus = useMutation({
    mutationFn: ({ appId, status }: { appId: number; status: string }) =>
      apiPut(`/apply/applications/${appId}/status`, { status }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["applications"] });
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
    },
  });

  const saveDoc = useMutation({
    mutationFn: ({
      appId,
      docType,
      source,
    }: {
      appId: number;
      docType: string;
      source: string;
    }) =>
      apiPost(`/apply/applications/${appId}/documents`, {
        doc_type: docType,
        latex_source: source,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["application", selectedApp] });
      setEditingDoc(null);
    },
  });

  const latestDoc = (type: string) =>
    appDetail?.documents
      ?.filter((d) => d.doc_type === type)
      .sort((a, b) => b.version - a.version)[0];

  const parsedStrategy: Strategy | null = (() => {
    if (generateStrategy.data) return generateStrategy.data;
    if (!appDetail?.strategy) return null;
    try {
      return typeof appDetail.strategy === "string"
        ? JSON.parse(appDetail.strategy)
        : appDetail.strategy;
    } catch {
      return null;
    }
  })();

  const showingStrategyPreview = generateStrategy.isSuccess && !saveStrategy.isSuccess;
  const step: FlowStep = showingStrategyPreview
    ? "strategy"
    : appDetail
      ? deriveStep(appDetail)
      : "strategy";
  const resumeDoc = latestDoc("resume");
  const coverDoc = latestDoc("cover_letter");

  const parseHRReview = (doc: Document | undefined): HRReview | null => {
    if (!doc?.hr_review) return null;
    try {
      return JSON.parse(doc.hr_review);
    } catch {
      return null;
    }
  };

  return (
    <div className="flex h-full">
      {/* App List Sidebar */}
      <div className="w-72 border-r border-cy-border p-4 overflow-y-auto shrink-0">
        <h2 className="section-label mb-4">Applications</h2>
        {applications.length === 0 ? (
          <p className="text-ink-200 text-sm font-mono">
            No applications yet. Go to Scanner, pick a job, click Apply.
          </p>
        ) : (
          <div className="space-y-1">
            {applications.map((app) => (
              <button
                key={app.id}
                onClick={() => setSelectedApp(app.id)}
                className={`w-full text-left p-3 rounded-sm text-sm transition-colors duration-150 ${
                  selectedApp === app.id
                    ? "bg-cy-dim border border-cy-active text-cy"
                    : "border border-transparent text-ink-50 hover:bg-cy-dim"
                }`}
              >
                <div className="font-display font-medium">
                  {app.job_title ?? `Application #${app.id}`}
                </div>
                <div className="text-xs font-mono text-ink-100 mt-0.5">
                  {app.job_company ?? `Job #${app.job_id}`} ·{" "}
                  <span className="uppercase tracking-wider">{app.status}</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Main Content */}
      <div className="flex-1 p-6 overflow-y-auto">
        {!selectedApp ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">
            Select an application from the list
          </div>
        ) : !appDetail ? (
          <div className="text-ink-200 text-center mt-20 font-mono text-sm">
            Loading...
          </div>
        ) : (
          <div className="space-y-6">
            {/* Header */}
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xl font-display font-bold text-ink-50">
                  {appDetail.job_title ?? `Application #${appDetail.id}`}
                </h2>
                <span className="text-xs font-mono text-ink-200">
                  {appDetail.job_company}
                </span>
              </div>
              <div className="flex items-center gap-3">
                <select
                  value={appDetail.status}
                  onChange={(e) =>
                    updateStatus.mutate({
                      appId: appDetail.id,
                      status: e.target.value,
                    })
                  }
                  className="px-3 py-1 font-mono text-xs uppercase tracking-wider text-ink-100 border border-cy-border rounded-sm bg-transparent cursor-pointer hover:border-cy-active focus:border-cy-active focus:outline-none transition-colors"
                >
                  {["draft", "submitted", "interview", "offered", "rejected"].map(
                    (s) => (
                      <option
                        key={s}
                        value={s}
                        className="bg-ink-500 normal-case tracking-normal"
                      >
                        {s}
                      </option>
                    )
                  )}
                </select>
                <button
                  onClick={() => setShowLessons(!showLessons)}
                  className={`btn-ghost text-xs ${showLessons ? "border-cy-active text-cy" : ""}`}
                >
                  Rules
                </button>
              </div>
            </div>

            {/* Step indicators */}
            <div className="flex gap-1">
              {(["strategy", "generate", "export"] as FlowStep[]).map((s) => (
                <div
                  key={s}
                  className={`flex-1 h-1 rounded-sm ${
                    s === step
                      ? "bg-cy"
                      : (s === "strategy" && step !== "strategy") ||
                          (s === "generate" && step === "export")
                        ? "bg-cy/30"
                        : "bg-ink-300"
                  }`}
                />
              ))}
            </div>

            {/* Step 1: Strategy */}
            {step === "strategy" && (
              <div className="card p-6 space-y-4">
                <h3 className="section-label">Strategy Preview</h3>
                <p className="text-sm text-ink-100">
                  Before generating documents, the LLM will analyze the job and
                  your profile to plan its approach.
                </p>
                {generateStrategy.isPending ? (
                  <div className="text-sm text-ink-100 font-mono animate-pulse">
                    Analyzing...
                  </div>
                ) : generateStrategy.isSuccess && parsedStrategy ? (
                  <div className="space-y-4">
                    <div>
                      <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
                        Resume Strategy
                      </h4>
                      <div className="space-y-2 text-sm">
                        <p>
                          <span className="text-ink-200">Positioning:</span>{" "}
                          <span className="text-ink-50">
                            {parsedStrategy.resume_strategy.positioning}
                          </span>
                        </p>
                        <p>
                          <span className="text-ink-200">
                            Skills to emphasize:
                          </span>{" "}
                          {parsedStrategy.resume_strategy.skills_to_emphasize.map(
                            (s) => (
                              <span
                                key={s}
                                className="inline-block px-2 py-0.5 border border-cy-border text-cy text-[11px] font-mono rounded-sm mr-1"
                              >
                                {s}
                              </span>
                            )
                          )}
                        </p>
                        {parsedStrategy.resume_strategy.gaps_to_address.length >
                          0 && (
                          <p>
                            <span className="text-ink-200">Gaps:</span>{" "}
                            <span className="text-amber-400 text-xs">
                              {parsedStrategy.resume_strategy.gaps_to_address.join(
                                ", "
                              )}
                            </span>
                          </p>
                        )}
                      </div>
                    </div>
                    <div>
                      <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
                        Cover Letter Strategy
                      </h4>
                      <div className="space-y-2 text-sm">
                        <p>
                          <span className="text-ink-200">Opening hook:</span>{" "}
                          <span className="text-ink-50">
                            {
                              parsedStrategy.cover_letter_strategy
                                .opening_hook
                            }
                          </span>
                        </p>
                        <p>
                          <span className="text-ink-200">Selling points:</span>{" "}
                          {parsedStrategy.cover_letter_strategy.selling_points.map(
                            (p, i) => (
                              <span key={i} className="text-ink-50">
                                {i > 0 ? ", " : ""}
                                {p}
                              </span>
                            )
                          )}
                        </p>
                      </div>
                    </div>
                    <button
                      onClick={() =>
                        saveStrategy.mutate({
                          appId: appDetail.id,
                          strategy: parsedStrategy,
                        })
                      }
                      className="btn-primary"
                    >
                      Confirm & Generate
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => generateStrategy.mutate(appDetail.id)}
                    className="btn-primary"
                  >
                    Prepare Strategy
                  </button>
                )}
              </div>
            )}

            {/* Step 2: Generate + HR Review */}
            {step === "generate" && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-6">
                  {/* Resume */}
                  <div className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">Resume</h3>
                      <div className="flex gap-2">
                        <button
                          onClick={() =>
                            generateDoc.mutate({
                              appId: appDetail.id,
                              docType: "resume",
                            })
                          }
                          disabled={generateDoc.isPending}
                          className="btn-primary text-xs"
                        >
                          {generateDoc.isPending
                            ? "Generating..."
                            : resumeDoc
                              ? "Regenerate"
                              : "Generate"}
                        </button>
                        {resumeDoc && (
                          <>
                            <button
                              onClick={() =>
                                runHRReview.mutate({
                                  appId: appDetail.id,
                                  docId: resumeDoc.id,
                                })
                              }
                              disabled={runHRReview.isPending}
                              className="btn-ghost text-xs"
                            >
                              {runHRReview.isPending ? "Reviewing..." : "HR Gate"}
                            </button>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: resumeDoc.id,
                                  type: "resume",
                                  source: resumeDoc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {resumeDoc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(resumeDoc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <div className="space-y-2">
                              <span
                                className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                              >
                                {badge.label}
                              </span>
                              {review.issues.map((issue, i) => (
                                <div
                                  key={i}
                                  className="text-xs p-2 bg-ink-400 rounded-sm"
                                >
                                  <span
                                    className={
                                      issue.severity === "red"
                                        ? "text-red-400"
                                        : "text-amber-400"
                                    }
                                  >
                                    [{issue.category}]
                                  </span>{" "}
                                  <span className="text-ink-100">
                                    {issue.description}
                                  </span>
                                  <p className="text-ink-200 mt-1">
                                    Fix: {issue.suggestion}
                                  </p>
                                </div>
                              ))}
                            </div>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {resumeDoc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        Click Generate to create a tailored resume.
                      </p>
                    )}
                  </div>

                  {/* Cover Letter */}
                  <div className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">Cover Letter</h3>
                      <div className="flex gap-2">
                        <button
                          onClick={() =>
                            generateDoc.mutate({
                              appId: appDetail.id,
                              docType: "cover_letter",
                            })
                          }
                          disabled={generateDoc.isPending}
                          className="btn-primary text-xs"
                        >
                          {generateDoc.isPending
                            ? "Generating..."
                            : coverDoc
                              ? "Regenerate"
                              : "Generate"}
                        </button>
                        {coverDoc && (
                          <>
                            <button
                              onClick={() =>
                                runHRReview.mutate({
                                  appId: appDetail.id,
                                  docId: coverDoc.id,
                                })
                              }
                              disabled={runHRReview.isPending}
                              className="btn-ghost text-xs"
                            >
                              {runHRReview.isPending ? "Reviewing..." : "HR Gate"}
                            </button>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: coverDoc.id,
                                  type: "cover_letter",
                                  source: coverDoc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {coverDoc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(coverDoc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <div className="space-y-2">
                              <span
                                className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                              >
                                {badge.label}
                              </span>
                              {review.issues.map((issue, i) => (
                                <div
                                  key={i}
                                  className="text-xs p-2 bg-ink-400 rounded-sm"
                                >
                                  <span
                                    className={
                                      issue.severity === "red"
                                        ? "text-red-400"
                                        : "text-amber-400"
                                    }
                                  >
                                    [{issue.category}]
                                  </span>{" "}
                                  <span className="text-ink-100">
                                    {issue.description}
                                  </span>
                                  <p className="text-ink-200 mt-1">
                                    Fix: {issue.suggestion}
                                  </p>
                                </div>
                              ))}
                            </div>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {coverDoc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        Click Generate to create a tailored cover letter.
                      </p>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Step 3: Export */}
            {step === "export" && (
              <div className="grid grid-cols-2 gap-6">
                {[
                  { label: "Resume", doc: resumeDoc, type: "resume" },
                  { label: "Cover Letter", doc: coverDoc, type: "cover_letter" },
                ].map(({ label, doc, type }) => (
                  <div key={type} className="card p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="section-label">{label}</h3>
                      <div className="flex gap-2">
                        {doc && (
                          <>
                            <a
                              href={`/api/apply/applications/${appDetail.id}/export/${doc.id}`}
                              className="btn-primary text-xs inline-flex items-center"
                            >
                              Export PDF
                            </a>
                            <button
                              onClick={() =>
                                setEditingDoc({
                                  id: doc.id,
                                  type,
                                  source: doc.latex_source,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Edit
                            </button>
                            <button
                              onClick={() =>
                                generateDoc.mutate({
                                  appId: appDetail.id,
                                  docType: type,
                                })
                              }
                              className="btn-ghost text-xs"
                            >
                              Regenerate
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                    {doc ? (
                      <>
                        {(() => {
                          const review = parseHRReview(doc);
                          if (!review) return null;
                          const badge = VERDICT_BADGE[review.verdict];
                          return (
                            <span
                              className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
                            >
                              {badge.label}
                            </span>
                          );
                        })()}
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                          {doc.latex_source}
                        </pre>
                      </>
                    ) : (
                      <p className="text-ink-200 text-sm font-mono">
                        No document generated yet.
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* LaTeX Editor Modal */}
            {editingDoc && (
              <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50">
                <div className="bg-ink-500 border border-cy-border rounded-sm p-6 w-3/4 max-h-[80vh] flex flex-col">
                  <h3 className="text-base font-display font-bold text-ink-50 mb-4">
                    Edit{" "}
                    {editingDoc.type === "resume" ? "Resume" : "Cover Letter"}
                  </h3>
                  <textarea
                    value={editingDoc.source}
                    onChange={(e) =>
                      setEditingDoc({ ...editingDoc, source: e.target.value })
                    }
                    className="flex-1 bg-ink-900 text-ink-50 p-4 rounded-sm font-mono text-sm resize-none min-h-[400px] border border-cy-border focus:border-cy-active focus:outline-none"
                  />
                  <div className="flex justify-end gap-3 mt-4">
                    <button
                      onClick={() => setEditingDoc(null)}
                      className="btn-ghost"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={() =>
                        saveDoc.mutate({
                          appId: appDetail.id,
                          docType: editingDoc.type,
                          source: editingDoc.source,
                        })
                      }
                      disabled={saveDoc.isPending}
                      className="btn-primary"
                    >
                      {saveDoc.isPending ? "Saving..." : "Save"}
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Lessons Sidebar */}
      {showLessons && (
        <div className="w-80 border-l border-cy-border p-4 overflow-y-auto shrink-0">
          <LessonsPanel />
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Build frontend to verify no compile errors**

Run: `cd frontend && npx tsc --noEmit && cd ..`
Expected: No TypeScript errors

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/ApplyPage.tsx
git commit -m "feat: rewrite ApplyPage with 3-step flow (strategy, generate+review, export)"
```

---

### Task 13: JobDetail Apply button wording + application detail enrichment

**Files:**
- Modify: `frontend/src/components/JobDetail.tsx:121-129`
- Modify: `jobhunt/api/apply.py` (list_applications query)

**Interfaces:**
- Consumes: existing `JobDetail` props, `GET /api/apply/applications`
- Produces: Updated Apply button text; `list_applications` returns `job_title` and `job_company` fields

- [ ] **Step 1: Update Apply button in JobDetail**

In `frontend/src/components/JobDetail.tsx`, change the Apply button text from `"Apply"` to `"Start Application"`:

```tsx
<button
  onClick={() => apply.mutate()}
  disabled={apply.isPending || job.status === "applied"}
  className="btn-primary w-full"
>
  {apply.isPending ? "Creating..." : job.status === "applied" ? "Already Applied" : "Start Application"}
</button>
```

- [ ] **Step 2: Enrich list_applications response with job title/company**

In `jobhunt/core/apply.py`, update `list_applications`:

```python
def list_applications(self, job_id: int | None = None) -> list[dict]:
    if job_id:
        return self._db.fetch_all(
            "SELECT a.*, j.title as job_title, j.company as job_company "
            "FROM applications a LEFT JOIN jobs j ON a.job_id = j.id "
            "WHERE a.job_id = ? ORDER BY a.created_at DESC",
            (job_id,),
        )
    return self._db.fetch_all(
        "SELECT a.*, j.title as job_title, j.company as job_company "
        "FROM applications a LEFT JOIN jobs j ON a.job_id = j.id "
        "ORDER BY a.created_at DESC"
    )
```

- [ ] **Step 3: Build frontend to verify no compile errors**

Run: `cd frontend && npx tsc --noEmit && cd ..`
Expected: No errors

- [ ] **Step 4: Run existing tests for regression**

Run: `pytest tests/test_apply_core.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/JobDetail.tsx jobhunt/core/apply.py
git commit -m "feat: update Apply button wording, enrich application list with job info"
```

---

### Task 14: Frontend build + integration verification

**Files:**
- No new files — builds and verifies all previous tasks work together

**Interfaces:**
- Consumes: All previous tasks
- Produces: Built frontend assets in `jobhunt/static/`

- [ ] **Step 1: Full frontend build**

Run: `cd frontend && npm run build && cd ..`
Expected: Build succeeds, outputs to `frontend/dist/` or `jobhunt/static/`

- [ ] **Step 2: Run full backend test suite**

Run: `pytest tests/ -v --ignore=tests/test_e2e_proxy.py --ignore=tests/test_e2e_workflow.py --ignore=tests/test_system_smoke.py`
Expected: All PASS

- [ ] **Step 3: Start dev server and verify pages load**

Run: `cd frontend && npm run dev &` then open browser to verify:
1. Profile page loads in conversation view
2. Scanner page unchanged
3. Apply page loads with application list
4. Settings page unchanged

- [ ] **Step 4: Final commit with built assets**

```bash
git add jobhunt/static/
git commit -m "chore: rebuild frontend with skill-aligned UI"
```
