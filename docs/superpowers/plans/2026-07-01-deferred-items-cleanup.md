# Deferred Items Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close every remaining gap between the platform and the skill-alignment spec: real SSE streaming (proxy + chat + generation), HR auto-trigger, editable strategy preview, builtin-seed migration with DB-driven quick-scan gates, and the small fixes (anti-fabrication, completeness, toggle semantics, UI pending guards).

**Architecture:** FastAPI backend (`jobhunt/`) + React 18/Vite/TanStack Query frontend (`frontend/`, builds into `jobhunt/static/`) + a local Claude proxy (`scripts/claude_proxy.py`) that wraps the `claude` CLI as a Claude Messages API server. Streaming flows proxy → anthropic SDK (`jobhunt/llm/claude.py`, unchanged) → new SSE branches in the chat/generate endpoints → new frontend SSE reader. Seeds migrate via stable keys (lessons) and additive config merge (scoring rules); the quick-scan gate path switches to DB rules.

**Tech Stack:** Python 3.14, FastAPI, pytest, sqlite3, anthropic SDK, React 18, TypeScript, Vite, TanStack Query v5.

**Spec:** `docs/superpowers/specs/2026-07-01-deferred-items-cleanup-design.md`

## Global Constraints

- Test runner: `.venv/bin/python -m pytest` from `/Users/lyon/projects/jobhunt` (never bare `pytest`).
- `tests/test_system_smoke.py` and `tests/test_e2e_proxy.py` need a live server/CLI — exclude from routine runs: `--ignore=tests/test_system_smoke.py --ignore=tests/test_e2e_proxy.py`.
- Seed migrations must NEVER modify a lesson's or rule's `enabled` flag, and config merges are additive only (never overwrite an existing key).
- The interview-phase whitelist `VALID_INTERVIEW_PHASES` in `jobhunt/api/profile.py` stays authoritative — LLM output never bypasses it.
- UI copy is English; domain terms follow `CONTEXT.md` (Lesson, Strategy Preview, HR Gate — not "feedback"/"plan"/"review").
- Frontend changes require `npm run build` in `frontend/` (outputs to `jobhunt/static/`, `emptyOutDir: true`). No frontend unit-test framework exists; `tsc` (part of `npm run build`) is the frontend check.
- The SSE wire format everywhere: `event: <name>\ndata: <json>\n\n` with event names `delta`, `done`, `error`.
- The delimiter literal is exactly `<<<PROFILE_UPDATES>>>` — single constant `PROFILE_UPDATES_DELIMITER` in `jobhunt/api/profile.py`.

---

### Task 1: Interview delimiter protocol (parser + prompt)

**Files:**
- Modify: `jobhunt/api/profile.py` (parse block at ~line 95, prompt at ~line 130)
- Test: `tests/test_narrative.py`

**Interfaces:**
- Consumes: existing `_clean_json` (imported from `jobhunt.core.apply`), `_apply_profile_updates`.
- Produces: `PROFILE_UPDATES_DELIMITER: str` and `_parse_interview_response(text: str) -> tuple[str, dict | None]` in `jobhunt/api/profile.py` — Task 2 streams through both.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_narrative.py`:

```python
from jobhunt.api.profile import _parse_interview_response, PROFILE_UPDATES_DELIMITER


def test_parse_delimiter_format():
    text = f"How long have you used Go?\n{PROFILE_UPDATES_DELIMITER}\n" + json.dumps(
        {"narrative": {"interview_phase": "macro"}}
    )
    reply, updates = _parse_interview_response(text)
    assert reply == "How long have you used Go?"
    assert updates == {"narrative": {"interview_phase": "macro"}}


def test_parse_delimiter_with_fenced_tail():
    text = (
        f"Tell me more.\n{PROFILE_UPDATES_DELIMITER}\n"
        "```json\n{\"basics\": {\"location\": \"Stockholm\"}}\n```"
    )
    reply, updates = _parse_interview_response(text)
    assert reply == "Tell me more."
    assert updates == {"basics": {"location": "Stockholm"}}


def test_parse_delimiter_none_tail():
    text = f"Anything else?\n{PROFILE_UPDATES_DELIMITER}\nNONE"
    reply, updates = _parse_interview_response(text)
    assert reply == "Anything else?"
    assert updates is None


def test_parse_legacy_json_fallback():
    text = "```json\n" + json.dumps(
        {"reply": "Hi there", "profile_updates": {"basics": {"name": "X"}}}
    ) + "\n```"
    reply, updates = _parse_interview_response(text)
    assert reply == "Hi there"
    assert updates == {"basics": {"name": "X"}}


def test_parse_garbage_is_reply_only():
    reply, updates = _parse_interview_response("just some plain text")
    assert reply == "just some plain text"
    assert updates is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_narrative.py -q`
Expected: FAIL with `ImportError: cannot import name '_parse_interview_response'`

- [ ] **Step 3: Implement parser and switch the endpoint to it**

In `jobhunt/api/profile.py`, below `VALID_INTERVIEW_PHASES` add:

```python
PROFILE_UPDATES_DELIMITER = "<<<PROFILE_UPDATES>>>"


def _parse_interview_response(text: str) -> tuple[str, dict | None]:
    """Split an interview LLM response into (reply, profile_updates).

    Primary format: reply text, a delimiter line, then a JSON object (or NONE).
    Fallback: the legacy single-JSON-object format, fence-tolerant.
    """
    if PROFILE_UPDATES_DELIMITER in text:
        head, tail = text.split(PROFILE_UPDATES_DELIMITER, 1)
        reply = head.strip()
        tail = _clean_json(tail.strip())
        if tail and tail.upper() != "NONE":
            try:
                updates = json.loads(tail)
                if isinstance(updates, dict):
                    return reply, updates
            except json.JSONDecodeError:
                pass
        return reply, None
    try:
        parsed = json.loads(_clean_json(text))
        if isinstance(parsed, dict) and "reply" in parsed:
            return parsed.get("reply", ""), parsed.get("profile_updates")
    except json.JSONDecodeError:
        pass
    return text, None
```

In `profile_chat`, replace the whole `try: parsed = json.loads(...)` block with:

```python
    response = await llm.complete(messages)
    reply, profile_updates = _parse_interview_response(response)
```

(the `if profile_updates and profile: _apply_profile_updates(...)` line and the return stay).

In `_build_interview_system_prompt`, replace everything from `RESPOND WITH VALID JSON:` to the end of the f-string with:

```python
RESPONSE FORMAT — follow exactly:
1. Write your reply to the user as plain text. This text is streamed to them live.
2. Then a line containing exactly: {PROFILE_UPDATES_DELIMITER}
3. Then a single JSON object with any new or changed profile data, or the word NONE if nothing changed.

Example:
How many people were on the team you led, and for how long?
{PROFILE_UPDATES_DELIMITER}
{{"basics": {{}}, "experiences": [], "skills": [], "narrative": {{"interview_phase": "macro"}}}}

The JSON object may contain: basics (object), experiences (array), skills (array),
narrative (object with career_story, validated_claims, skill_depths, career_direction, interview_phase).
interview_phase must be one of: not_started | macro | deep_dive | cross_validation | direction | complete.
Set interview_phase to the next phase when transition criteria are met.
Only include fields that have new or changed values."""
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_narrative.py tests/test_api/test_profile_api.py -q`
Expected: all PASS (the existing mocked-JSON chat tests pass via the legacy fallback)

- [ ] **Step 5: Commit**

```bash
git add jobhunt/api/profile.py tests/test_narrative.py
git commit -m "feat: delimiter protocol for interview responses with legacy JSON fallback"
```

---

### Task 2: SSE utility + chat streaming endpoint

**Files:**
- Create: `jobhunt/api/sse.py`
- Modify: `jobhunt/api/profile.py` (chat endpoint)
- Test: `tests/test_api/test_chat_stream.py` (new)

**Interfaces:**
- Consumes: `_parse_interview_response`, `PROFILE_UPDATES_DELIMITER`, `_apply_profile_updates` (Task 1); `llm.stream(messages)` async generator.
- Produces: `sse_event(event: str, data: dict) -> str` in `jobhunt/api/sse.py` — Task 4 reuses it. Chat SSE contract: `delta` events `{"text": str}`, final `done` event `{"reply": str, "profile_updates": dict | None}`, `error` event `{"error": str}` — Task 12 consumes.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_api/test_chat_stream.py`:

```python
import json

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from jobhunt.app import create_app
from jobhunt.api.profile import PROFILE_UPDATES_DELIMITER


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


class FakeStreamLLM:
    def __init__(self, chunks):
        self._chunks = chunks

    async def complete(self, messages, model=None):
        return "".join(self._chunks)

    async def stream(self, messages, model=None):
        for c in self._chunks:
            yield c


def _parse_sse(text):
    events = []
    for frame in text.strip().split("\n\n"):
        lines = frame.split("\n")
        ev = lines[0].removeprefix("event: ")
        data = json.loads(lines[1].removeprefix("data: "))
        events.append((ev, data))
    return events


def _seed_profile(client):
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [], "education": [], "skills": [],
    })


def test_chat_stream_delta_and_done(client):
    _seed_profile(client)
    updates = json.dumps({"narrative": {"interview_phase": "macro"}})
    # delimiter split across chunk boundary on purpose
    chunks = ["Hello", " there!\n<<<PROFILE_", "UPDATES>>>\n", updates]

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(chunks)
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}], "stream": True,
        })

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(resp.text)
    deltas = "".join(d["text"] for ev, d in events if ev == "delta")
    assert PROFILE_UPDATES_DELIMITER not in deltas
    assert deltas.strip() == "Hello there!"
    done = [d for ev, d in events if ev == "done"][0]
    assert done["reply"] == "Hello there!"
    assert done["profile_updates"] == {"narrative": {"interview_phase": "macro"}}
    # updates were applied
    profile = client.get("/api/profile").json()
    assert profile["narrative"]["interview_phase"] == "macro"


def test_chat_stream_no_delimiter_falls_back(client):
    _seed_profile(client)
    legacy = json.dumps({"reply": "Fallback reply", "profile_updates": None})

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM([legacy])
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}], "stream": True,
        })

    events = _parse_sse(resp.text)
    done = [d for ev, d in events if ev == "done"][0]
    assert done["reply"] == "Fallback reply"


def test_chat_stream_error_event(client):
    _seed_profile(client)

    class BoomLLM(FakeStreamLLM):
        async def stream(self, messages, model=None):
            yield "partial"
            raise RuntimeError("boom")

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = BoomLLM([])
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}], "stream": True,
        })

    events = _parse_sse(resp.text)
    assert any(ev == "error" for ev, _ in events)


def test_chat_non_stream_unchanged(client):
    _seed_profile(client)
    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(
            [f"Plain reply\n{PROFILE_UPDATES_DELIMITER}\nNONE"]
        )
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}],
        })
    assert resp.status_code == 200
    assert resp.json()["reply"] == "Plain reply"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_chat_stream.py -q`
Expected: first three FAIL (non-stream test may already pass) — streaming returns the plain JSON response today.

- [ ] **Step 3: Implement**

Create `jobhunt/api/sse.py`:

```python
import json


def sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
```

In `jobhunt/api/profile.py`: add imports

```python
from fastapi.responses import StreamingResponse

from jobhunt.api.sse import sse_event
```

In `profile_chat`, right before `response = await llm.complete(messages)` insert:

```python
    if body.get("stream"):
        return StreamingResponse(
            _stream_chat(llm, messages, svc, profile),
            media_type="text/event-stream",
        )
```

Add below `profile_chat`:

```python
async def _stream_chat(llm, messages, svc, profile):
    tail_guard = len(PROFILE_UPDATES_DELIMITER) - 1
    buffer = ""
    full: list[str] = []
    delimiter_hit = False
    try:
        async for chunk in llm.stream(messages):
            full.append(chunk)
            if delimiter_hit:
                continue
            buffer += chunk
            idx = buffer.find(PROFILE_UPDATES_DELIMITER)
            if idx != -1:
                if buffer[:idx]:
                    yield sse_event("delta", {"text": buffer[:idx]})
                delimiter_hit = True
                buffer = ""
            elif len(buffer) > tail_guard:
                yield sse_event("delta", {"text": buffer[:-tail_guard]})
                buffer = buffer[-tail_guard:]
        if not delimiter_hit and buffer:
            yield sse_event("delta", {"text": buffer})
        reply, profile_updates = _parse_interview_response("".join(full))
        if profile_updates and profile:
            _apply_profile_updates(svc, profile, profile_updates)
        yield sse_event("done", {"reply": reply, "profile_updates": profile_updates})
    except Exception as exc:
        yield sse_event("error", {"error": str(exc)})
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_api/test_chat_stream.py tests/test_narrative.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/api/sse.py jobhunt/api/profile.py tests/test_api/test_chat_stream.py
git commit -m "feat: SSE streaming for guided interview chat"
```

---

### Task 3: Generator stream parity (fix broken stream helpers)

**Files:**
- Modify: `jobhunt/core/generator.py:166-187`
- Test: `tests/test_generator.py`

**Interfaces:**
- Produces: `stream_resume(profile, job, llm, lessons=None, model=None, strategy=None) -> AsyncIterator[str]` and `stream_cover_letter(...)` with identical prompts to their non-streaming twins. Task 4 consumes.

**Known bug being fixed:** both helpers do `async for chunk in await llm.stream(...)` — `stream()` is an async generator, awaiting it raises `TypeError`. They also drop `strategy` and were never called.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_generator.py`:

```python
class RecordingStreamLLM:
    def __init__(self, chunks=("chunk1", "chunk2")):
        self.chunks = chunks
        self.messages = None

    async def complete(self, messages, model=None):
        self.messages = messages
        return "".join(self.chunks)

    async def stream(self, messages, model=None):
        self.messages = messages
        for c in self.chunks:
            yield c


def test_stream_resume_yields_and_matches_prompt(sample_profile, sample_job):
    from jobhunt.core.generator import stream_resume, _resume_prompt

    lessons = ["Never use em dashes (— or the LaTeX --- sequence)"]
    strategy = {"resume_strategy": {"positioning": "backend dev"}}
    llm = RecordingStreamLLM()

    async def collect():
        return [c async for c in stream_resume(
            sample_profile, sample_job, llm, lessons=lessons, strategy=strategy)]

    chunks = asyncio.run(collect())
    assert chunks == ["chunk1", "chunk2"]
    prompt = llm.messages[1].content
    assert prompt == _resume_prompt(sample_profile, sample_job, lessons, strategy=strategy)
    assert "Generation Strategy" in prompt


def test_stream_cover_letter_yields_and_matches_prompt(sample_profile, sample_job):
    from jobhunt.core.generator import stream_cover_letter, _cover_letter_prompt

    strategy = {"cover_letter_strategy": {"opening_hook": "hook"}}
    llm = RecordingStreamLLM()

    async def collect():
        return [c async for c in stream_cover_letter(
            sample_profile, sample_job, llm, lessons=[], strategy=strategy)]

    chunks = asyncio.run(collect())
    assert chunks == ["chunk1", "chunk2"]
    assert llm.messages[1].content == _cover_letter_prompt(sample_profile, sample_job, [], strategy=strategy)
```

(`sample_profile`/`sample_job` are existing fixtures in `tests/test_generator.py`; the file already imports `asyncio`. Match the surrounding sync + `asyncio.run` style — do NOT use `@pytest.mark.asyncio`.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_generator.py -q`
Expected: new tests FAIL with `TypeError: object async_generator can't be used in 'await' expression` (or signature error for `strategy`)

- [ ] **Step 3: Fix the stream helpers**

Replace both helpers in `jobhunt/core/generator.py`:

```python
async def stream_resume(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> AsyncIterator[str]:
    prompt = _resume_prompt(profile, job, lessons or [], strategy=strategy)
    async for chunk in llm.stream(
        [Message(role="system", content=SYSTEM_RESUME), Message(role="user", content=prompt)],
        model=model,
    ):
        yield chunk


async def stream_cover_letter(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> AsyncIterator[str]:
    prompt = _cover_letter_prompt(profile, job, lessons or [], strategy=strategy)
    async for chunk in llm.stream(
        [Message(role="system", content=SYSTEM_COVER), Message(role="user", content=prompt)],
        model=model,
    ):
        yield chunk
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_generator.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/generator.py tests/test_generator.py
git commit -m "fix: stream_resume/stream_cover_letter await bug + strategy/lessons parity"
```

---

### Task 4: Generation streaming endpoint

**Files:**
- Modify: `jobhunt/api/apply.py` (`generate_document`, ~line 73)
- Test: `tests/test_api/test_generate_stream.py` (new)

**Interfaces:**
- Consumes: `stream_resume`/`stream_cover_letter` (Task 3), `sse_event` (Task 2), `_clean_latex` from `jobhunt.core.generator`.
- Produces: `POST /api/apply/applications/{id}/generate/{doc_type}` with body `{"stream": true}` → SSE `delta` `{"text": str}` / `done` `{"document": <saved document row>}` / `error` `{"error": str}`. Task 13 consumes.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_api/test_generate_stream.py`:

```python
import json

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def app_id(client):
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [], "education": [], "skills": [],
    })
    from jobhunt.core.scanner import JobService
    job = JobService(client.app.state.db).create_job({
        "title": "Dev", "company": "Co", "jd_text": "Python dev", "source": "manual",
    })
    resp = client.post("/api/apply/applications", json={"job_id": job["id"]})
    return resp.json()["id"]


class FakeStreamLLM:
    def __init__(self, chunks):
        self._chunks = chunks

    async def complete(self, messages, model=None):
        return "".join(self._chunks)

    async def stream(self, messages, model=None):
        for c in self._chunks:
            yield c


def _parse_sse(text):
    events = []
    for frame in text.strip().split("\n\n"):
        lines = frame.split("\n")
        events.append((lines[0].removeprefix("event: "),
                       json.loads(lines[1].removeprefix("data: "))))
    return events


def test_generate_stream_resume(client, app_id):
    latex_chunks = ["\\documentclass{article}", "\\begin{document}Hi\\end{document}"]
    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(latex_chunks)
        resp = client.post(
            f"/api/apply/applications/{app_id}/generate/resume",
            json={"stream": True},
        )

    assert resp.status_code == 200
    events = _parse_sse(resp.text)
    deltas = "".join(d["text"] for ev, d in events if ev == "delta")
    assert deltas == "".join(latex_chunks)
    done = [d for ev, d in events if ev == "done"][0]
    assert done["document"]["doc_type"] == "resume"
    # document persisted
    detail = client.get(f"/api/apply/applications/{app_id}").json()
    assert len(detail["documents"]) == 1
    assert detail["documents"][0]["latex_source"] == "".join(latex_chunks)


def test_generate_non_stream_unchanged(client, app_id):
    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(["\\documentclass{article}X"])
        resp = client.post(
            f"/api/apply/applications/{app_id}/generate/cover_letter", json={},
        )
    assert resp.status_code == 200
    assert resp.json()["doc_type"] == "cover_letter"


def test_generate_stream_invalid_doc_type(client, app_id):
    resp = client.post(
        f"/api/apply/applications/{app_id}/generate/portfolio",
        json={"stream": True},
    )
    assert resp.status_code == 400
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_generate_stream.py -q`
Expected: `test_generate_stream_resume` FAIL (endpoint takes no body today and returns plain JSON)

- [ ] **Step 3: Implement the stream branch**

In `jobhunt/api/apply.py`, add imports:

```python
from jobhunt.api.sse import sse_event
from jobhunt.core.generator import (
    generate_cover_letter, generate_resume,
    stream_cover_letter, stream_resume, _clean_latex,
)
```

(keep existing generator imports if present — end state is one import block containing all five names.)

Change the signature and add the branch (the doc_type validation moves ABOVE the LLM call so invalid types 400 in both modes):

```python
@router.post("/applications/{app_id}/generate/{doc_type}")
async def generate_document(request: Request, app_id: int, doc_type: str, body: dict | None = None):
    if doc_type not in ("resume", "cover_letter"):
        return JSONResponse(status_code=400, content={"error": f"Invalid doc_type: {doc_type}"})
    ...  # existing app/job/profile/llm/lessons/strategy loading stays unchanged

    if body and body.get("stream"):
        streamer = stream_resume if doc_type == "resume" else stream_cover_letter

        async def _stream_generation():
            chunks: list[str] = []
            try:
                async for chunk in streamer(profile, job, llm, lessons=lessons, strategy=strategy):
                    chunks.append(chunk)
                    yield sse_event("delta", {"text": chunk})
                latex = _clean_latex("".join(chunks))
                doc = svc.save_document(app_id, doc_type, latex)
                yield sse_event("done", {"document": doc})
            except Exception as exc:
                yield sse_event("error", {"error": str(exc)})

        return StreamingResponse(_stream_generation(), media_type="text/event-stream")

    if doc_type == "resume":
        latex = await generate_resume(profile, job, llm, lessons=lessons, strategy=strategy)
    else:
        latex = await generate_cover_letter(profile, job, llm, lessons=lessons, strategy=strategy)

    doc = svc.save_document(app_id, doc_type, latex)
    return doc
```

(`StreamingResponse` is already imported in `jobhunt/api/apply.py:4` — the previously dead import goes live.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_api/test_generate_stream.py tests/test_api/test_apply_flow_api.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/api/apply.py tests/test_api/test_generate_stream.py
git commit -m "feat: SSE streaming for document generation"
```

---

### Task 5: Proxy real streaming

**Files:**
- Modify: `scripts/claude_proxy.py`
- Test: `tests/test_proxy_stream.py` (new)

**Interfaces:**
- Produces: proxy `/v1/messages` with `stream: true` emits real incremental Claude-API SSE. Internal helpers `_extract_delta(parsed: dict) -> str | None`, `_extract_result(parsed: dict) -> str | None`, `stream_events(prompt, system, model)` (generator of SSE strings). `jobhunt/llm/claude.py` needs NO change.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_proxy_stream.py`:

```python
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import claude_proxy  # noqa: E402


def test_extract_delta_from_stream_event():
    line = {
        "type": "stream_event",
        "event": {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Hello"},
        },
    }
    assert claude_proxy._extract_delta(line) == "Hello"


def test_extract_delta_ignores_other_events():
    assert claude_proxy._extract_delta({"type": "system", "subtype": "init"}) is None
    assert claude_proxy._extract_delta({
        "type": "stream_event",
        "event": {"type": "message_start"},
    }) is None


def test_extract_result():
    assert claude_proxy._extract_result(
        {"type": "result", "subtype": "success", "result": "full text"}
    ) == "full text"
    assert claude_proxy._extract_result({"type": "assistant"}) is None


def test_stream_events_fallback_on_popen_failure(monkeypatch):
    def boom(*args, **kwargs):
        raise FileNotFoundError("claude not found")

    monkeypatch.setattr(claude_proxy.subprocess, "Popen", boom)
    monkeypatch.setattr(claude_proxy, "run_claude_cli", lambda p, s=None: "fallback text")

    frames = list(claude_proxy.stream_events("hi", None, "m"))
    joined = "".join(frames)
    assert "message_start" in joined
    assert "fallback text" in joined
    assert "message_stop" in joined
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_proxy_stream.py -q`
Expected: FAIL with `AttributeError: module 'claude_proxy' has no attribute '_extract_delta'`

- [ ] **Step 3: Implement**

In `scripts/claude_proxy.py`, add `import itertools` to the imports, then add above the route:

```python
def _extract_delta(parsed: dict) -> str | None:
    if parsed.get("type") == "stream_event":
        event = parsed.get("event", {})
        if event.get("type") == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                return delta.get("text")
    return None


def _extract_result(parsed: dict) -> str | None:
    if parsed.get("type") == "result":
        return parsed.get("result") or ""
    return None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _open_events(msg_id: str, model: str):
    yield _sse("message_start", {"type": "message_start", "message": {
        "id": msg_id, "type": "message", "role": "assistant", "content": [],
        "model": model, "usage": {"input_tokens": 0, "output_tokens": 0}}})
    yield _sse("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "text", "text": ""}})


def _close_events(token_estimate: int):
    yield _sse("content_block_stop", {"type": "content_block_stop", "index": 0})
    yield _sse("message_delta", {"type": "message_delta",
                                 "delta": {"stop_reason": "end_turn"},
                                 "usage": {"output_tokens": token_estimate}})
    yield _sse("message_stop", {"type": "message_stop"})


def _delta_event(text: str) -> str:
    return _sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                        "delta": {"type": "text_delta", "text": text}})


def _fake_stream_events(text: str, model: str):
    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    yield from _open_events(msg_id, model)
    chunk_size = 20
    for i in range(0, len(text), chunk_size):
        yield _delta_event(text[i:i + chunk_size])
    yield from _close_events(len(text.split()))


def stream_events(prompt: str, system: str | None, model: str):
    """Real streaming via `claude -p --output-format stream-json`.

    Falls back to blocking + fake chunking if the CLI or format is unavailable.
    """
    cmd = ["claude", "-p", "--verbose",
           "--output-format", "stream-json", "--include-partial-messages"]
    if system:
        cmd.extend(["--system-prompt", system])
    cmd.append(prompt)
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        first_line = proc.stdout.readline()
        json.loads(first_line)
    except (OSError, ValueError):
        try:
            proc.kill()
        except Exception:
            pass
        yield from _fake_stream_events(run_claude_cli(prompt, system), model)
        return

    msg_id = f"msg_{uuid.uuid4().hex[:12]}"
    yield from _open_events(msg_id, model)
    total = 0
    saw_delta = False
    result_text = None
    for line in itertools.chain([first_line], proc.stdout):
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        delta = _extract_delta(parsed)
        if delta:
            saw_delta = True
            total += len(delta.split())
            yield _delta_event(delta)
            continue
        result = _extract_result(parsed)
        if result is not None:
            result_text = result
    proc.wait(timeout=180)
    if not saw_delta and result_text:
        total = len(result_text.split())
        yield _delta_event(result_text)
    yield from _close_events(total)
```

Then replace the `if stream:` branch of the route with:

```python
    if stream:
        return StreamingResponse(
            stream_events(prompt, system, body.get("model", "claude-proxy")),
            media_type="text/event-stream",
        )
```

(delete the old inline `generate()` fake-stream function — its behavior now lives in `_fake_stream_events` as the fallback).

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_proxy_stream.py -q`
Expected: all PASS

- [ ] **Step 5: Manual smoke against the real CLI**

```bash
.venv/bin/python scripts/claude_proxy.py --port 8901 &
sleep 2
curl -N -s -X POST http://localhost:8901/v1/messages -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"Count from 1 to 5 slowly"}],"stream":true}' | head -20
kill %1
```

Expected: `content_block_delta` events arriving incrementally (not one burst after the full wait).

- [ ] **Step 6: Commit**

```bash
git add scripts/claude_proxy.py tests/test_proxy_stream.py
git commit -m "feat: real streaming in claude proxy via stream-json with blocking fallback"
```

---

### Task 6: Lessons stable-key seed migration

**Files:**
- Modify: `jobhunt/db/schema.sql:105-112`, `jobhunt/db/engine.py:22-30`, `jobhunt/core/lessons.py`
- Test: `tests/test_lessons.py`

**Interfaces:**
- Produces: `lessons.key` column; `BUILTIN_LESSONS` entries gain `"key"`; `seed_builtins()` backfills keys and upserts text by key, never touching `enabled`. Em-dash rule text becomes `"Never use em dashes (— or the LaTeX --- sequence)"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_lessons.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_lessons.py -q`
Expected: FAIL — `no such column: key`

- [ ] **Step 3: Implement**

`jobhunt/db/schema.sql` — the lessons table becomes:

```sql
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'apply',
    rule TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'user',
    enabled INTEGER NOT NULL DEFAULT 1,
    key TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

`jobhunt/db/engine.py` — append to the `migrations` list:

```python
            ("lessons", "key", "TEXT"),
```

`jobhunt/core/lessons.py` — replace `BUILTIN_LESSONS` and `seed_builtins`:

```python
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
```

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_lessons.py tests/test_api/test_lessons_api.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/db/schema.sql jobhunt/db/engine.py jobhunt/core/lessons.py tests/test_lessons.py
git commit -m "feat: stable-key seed migration for builtin lessons, em-dash rule covers ---"
```

---

### Task 7: Scoring-rule config merge + canonical gate order

**Files:**
- Modify: `jobhunt/core/scoring_rules.py`
- Test: `tests/test_scoring_rules.py`

**Interfaces:**
- Consumes: `SWEDISH_MARKERS`, `SWEDISH_THRESHOLD`, `_HARD_PATTERNS` from `jobhunt.core.gates`.
- Produces: `lang_gate` config carries `markers`/`threshold`; `swedish_hard_requirement` carries `patterns`; `staffing_gate` op corrected to `staffing_gate` (only when still the untouched seed default); builtin gate `sort_order` canonicalized to `CANONICAL_GATE_ORDER`. Task 8 relies on these config keys.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_scoring_rules.py`:

```python
def test_seed_merges_marker_config(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService
    from jobhunt.core.gates import SWEDISH_MARKERS, SWEDISH_THRESHOLD

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    lang = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'lang_gate'")
    config = json.loads(lang["config"])
    assert config["markers"] == SWEDISH_MARKERS
    assert config["threshold"] == SWEDISH_THRESHOLD
    hard = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'swedish_hard_requirement'")
    assert json.loads(hard["config"])["patterns"]


def test_seed_merge_preserves_user_edits(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    lang = db.fetch_one("SELECT * FROM scoring_rules WHERE name = 'lang_gate'")
    config = json.loads(lang["config"])
    config["threshold"] = 99  # user edit
    svc.update_rule(lang["id"], {"config": json.dumps(config)})
    svc.seed_builtins()
    after = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'lang_gate'")["config"])
    assert after["threshold"] == 99


def test_seed_corrects_default_staffing_op(db):
    import json
    from jobhunt.core.scoring_rules import ScoringRulesService

    # simulate legacy seed row
    db.execute(
        "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) "
        "VALUES ('gate', 'staffing_gate', '', ?, 1, 2)",
        (json.dumps({"field": "company", "op": "contains", "value": "Randstad"}),),
    )
    ScoringRulesService(db).seed_builtins()
    config = json.loads(db.fetch_one(
        "SELECT config FROM scoring_rules WHERE name = 'staffing_gate'")["config"])
    assert config["op"] == "staffing_gate"


def test_seed_canonicalizes_gate_order(db):
    from jobhunt.core.scoring_rules import ScoringRulesService, CANONICAL_GATE_ORDER

    svc = ScoringRulesService(db)
    svc.seed_builtins()
    rules = svc.list_rules(rule_type="gate")
    names_in_order = [r["name"] for r in rules]
    assert names_in_order == CANONICAL_GATE_ORDER
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_scoring_rules.py -q`
Expected: new tests FAIL (no markers key, wrong order)

- [ ] **Step 3: Implement**

In `jobhunt/core/scoring_rules.py` add import and constants:

```python
from jobhunt.core.gates import SWEDISH_MARKERS, SWEDISH_THRESHOLD, _HARD_PATTERNS

CANONICAL_GATE_ORDER = [
    "swedish_hard_requirement", "citizenship_gate", "staffing_gate",
    "occupation_gate", "profile_gap_gate", "lang_gate",
]

DEFAULT_CONFIG_MERGE = {
    "lang_gate": {"markers": SWEDISH_MARKERS, "threshold": SWEDISH_THRESHOLD},
    "swedish_hard_requirement": {"patterns": _HARD_PATTERNS},
}
```

Update `BUILTIN_RULES` (fresh installs get final shapes directly):
- `lang_gate`: `config=json.dumps({"field": "jd_text", "op": "is_swedish", "value": "", "markers": SWEDISH_MARKERS, "threshold": SWEDISH_THRESHOLD})`, `sort_order: 6`
- `swedish_hard_requirement`: config gains `"patterns": _HARD_PATTERNS`, `sort_order: 1`
- `citizenship_gate`: `sort_order: 2`
- `staffing_gate`: `config=json.dumps({"field": "company", "op": "staffing_gate", "value": ""})`, `sort_order: 3`
- `occupation_gate`: `sort_order: 4`
- `profile_gap_gate`: `sort_order: 5`
- `senior_exp_cap` / `core_stack_boost`: unchanged.

Extend `seed_builtins`:

```python
    def seed_builtins(self) -> None:
        for rule in BUILTIN_RULES:
            existing = self._db.fetch_one(
                "SELECT id FROM scoring_rules WHERE name = ?", (rule["name"],)
            )
            if not existing:
                self._db.execute(
                    "INSERT INTO scoring_rules (type, name, description, config, is_builtin, sort_order) VALUES (?, ?, ?, ?, 1, ?)",
                    (rule["type"], rule["name"], rule.get("description", ""),
                     rule["config"], rule.get("sort_order", 0)),
                )
        self._merge_builtin_configs()
        self._canonicalize_gate_order()

    def _merge_builtin_configs(self) -> None:
        for name, defaults in DEFAULT_CONFIG_MERGE.items():
            row = self._db.fetch_one(
                "SELECT id, config FROM scoring_rules WHERE name = ? AND is_builtin = 1", (name,)
            )
            if not row:
                continue
            config = json.loads(row["config"] or "{}")
            changed = False
            for k, v in defaults.items():
                if k not in config:
                    config[k] = v
                    changed = True
            if changed:
                self._db.execute(
                    "UPDATE scoring_rules SET config = ? WHERE id = ?",
                    (json.dumps(config), row["id"]),
                )
        # legacy staffing seed used op=contains/Randstad, which never matched the
        # real staffing list; correct it only if it is still the untouched default
        row = self._db.fetch_one(
            "SELECT id, config FROM scoring_rules WHERE name = 'staffing_gate' AND is_builtin = 1"
        )
        if row:
            config = json.loads(row["config"] or "{}")
            if config.get("op") == "contains" and config.get("value") == "Randstad":
                config["op"] = "staffing_gate"
                config["value"] = ""
                self._db.execute(
                    "UPDATE scoring_rules SET config = ? WHERE id = ?",
                    (json.dumps(config), row["id"]),
                )

    def _canonicalize_gate_order(self) -> None:
        for i, name in enumerate(CANONICAL_GATE_ORDER, start=1):
            self._db.execute(
                "UPDATE scoring_rules SET sort_order = ? WHERE name = ? AND is_builtin = 1",
                (i, name),
            )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_scoring_rules.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/scoring_rules.py tests/test_scoring_rules.py
git commit -m "feat: additive config merge, staffing op fix, canonical gate order"
```

---

### Task 8: DB-driven quick-scan gates

**Files:**
- Modify: `jobhunt/core/gates.py`, `jobhunt/core/scheduler.py:56-81`, `jobhunt/api/scanner.py:291-340`
- Test: `tests/test_gates.py`

**Interfaces:**
- Consumes: rule rows shaped like `scoring_rules` (Task 7): `{name, type, enabled, sort_order, config}` with config keys `op/field/value/markers/threshold/patterns/score`.
- Produces: `run_deterministic_gates(job: dict, rules: list[dict]) -> dict | None` (rules now REQUIRED); `is_swedish_hard_required(summary, patterns=None)`; `_eval_condition(job: dict, config: dict) -> bool`. Both callers pass `ScoringRulesService(db).list_rules(rule_type="gate")` loaded once per batch.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_gates.py` (adjust the import block to match the file's existing style):

```python
import json as _json

from jobhunt.core.scoring_rules import BUILTIN_RULES


def _gate_rules(**overrides):
    """Builtin gate rules in DB row shape; overrides: name -> dict of row fields."""
    rows = []
    for r in BUILTIN_RULES:
        if r["type"] != "gate":
            continue
        row = {"name": r["name"], "type": "gate", "enabled": 1,
               "sort_order": r["sort_order"], "config": r["config"]}
        row.update(overrides.get(r["name"], {}))
        rows.append(row)
    return rows


def test_quick_path_respects_disabled_rule():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "vi söker erfaren utvecklare med kunskap om ansökan krav "
                      "erfarenhet förmåga samarbete uppdrag", "company": "X"}
    assert run_deterministic_gates(job, _gate_rules())["gated_by"] == "lang_gate"
    assert run_deterministic_gates(
        job, _gate_rules(lang_gate={"enabled": 0})
    ) is None


def test_quick_path_respects_custom_threshold():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "söker erfaren utvecklare", "company": "X"}
    rules = _gate_rules()
    # lower the threshold via config so 3 marker hits gate the job
    for r in rules:
        if r["name"] == "lang_gate":
            config = _json.loads(r["config"])
            config["threshold"] = 2
            r["config"] = _json.dumps(config)
    assert run_deterministic_gates(job, rules)["gated_by"] == "lang_gate"


def test_quick_path_staffing_uses_full_list():
    from jobhunt.core.gates import run_deterministic_gates

    job = {"jd_text": "great job", "company": "Academic Work Sweden AB"}
    result = run_deterministic_gates(job, _gate_rules())
    assert result["gated_by"] == "staffing_gate"


def test_quick_path_parity_with_evaluate_gates():
    from jobhunt.core.gates import evaluate_gates, run_deterministic_gates

    rules = _gate_rules()
    jobs = [
        {"jd_text": "requires fluent in swedish for daily work", "company": "Plain AB"},
        {"jd_text": "python developer wanted", "company": "Randstad"},
        {"jd_text": "säkerhetsprövning krävs", "company": "Plain AB"},
        {"jd_text": "python developer wanted", "company": "Nice Co"},
    ]
    for job in jobs:
        quick = run_deterministic_gates(job, rules)
        full = evaluate_gates(job, rules)
        if quick is None:
            assert full["passed"], f"parity broke for {job}"
        else:
            assert not full["passed"] and full["gated_by"] == quick["gated_by"], \
                f"parity broke for {job}: {quick} vs {full}"
```

Also update every EXISTING call of `run_deterministic_gates(job)` in `tests/test_gates.py` to `run_deterministic_gates(job, _gate_rules())` (grep the file; keep assertions unchanged — canonical order matches the old hardcoded order so verdicts are identical).

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_gates.py -q`
Expected: FAIL — `run_deterministic_gates() takes 1 positional argument` / parity assertions

- [ ] **Step 3: Implement**

In `jobhunt/core/gates.py`:

1. `is_swedish_hard_required` gains a param:

```python
def is_swedish_hard_required(summary: str, patterns: list[str] | None = None):
    if not summary:
        return False, ""
    low = summary.lower()
    for pat in (patterns or _HARD_PATTERNS):
        ...  # body unchanged
```

2. `_eval_condition` takes the config dict (only caller is `evaluate_gates`):

```python
def _eval_condition(job: dict, config: dict) -> bool:
    field = config.get("field", "")
    op = config.get("op", "")
    value = config.get("value", "")
    text = str(job.get(field, ""))
    if op == "is_swedish":
        return _is_swedish(
            text, markers=config.get("markers"), threshold=config.get("threshold"),
        )
    if op == "swedish_hard_required":
        hit, _ = is_swedish_hard_required(text, patterns=config.get("patterns"))
        return hit
    ...  # remaining ops unchanged, but delete the old value-embedded-JSON parsing
```

and in `evaluate_gates` replace the three `config.get` lines + call with:

```python
        if _eval_condition(job, config):
```

3. Replace `run_deterministic_gates` entirely:

```python
_GATE_SCORE_DEFAULTS = {
    "swedish_hard_requirement": 8,
    "citizenship_gate": 8,
    "staffing_gate": STAFFING_SCORE_CAP,
    "occupation_gate": 18,
    "lang_gate": 8,
}


def run_deterministic_gates(job: dict, rules: list[dict]) -> dict | None:
    """Run enabled DB gate rules against a job. Returns gate info or None.

    Used by the auto-scan and fetch pipelines; rules come from
    ScoringRulesService.list_rules(rule_type="gate"), loaded once per batch.
    """
    gate_rules = sorted(
        (r for r in rules if r.get("type", "gate") == "gate" and r.get("enabled", 1)),
        key=lambda r: r.get("sort_order", 0),
    )
    for rule in gate_rules:
        config = rule.get("config") or {}
        if isinstance(config, str):
            config = json.loads(config)
        result = _run_gate_op(job, rule["name"], config)
        if result:
            return result
    return None


def _run_gate_op(job: dict, name: str, config: dict) -> dict | None:
    op = config.get("op", "")
    jd = job.get("jd_text", "")
    company = job.get("company", "")
    score = config.get("score", _GATE_SCORE_DEFAULTS.get(name, 8))

    if op == "swedish_hard_required":
        hit, frag = is_swedish_hard_required(jd, patterns=config.get("patterns"))
        if not hit:
            must_have = job.get("must_have_languages")
            if isinstance(must_have, str):
                try:
                    must_have = json.loads(must_have)
                except (json.JSONDecodeError, TypeError):
                    must_have = []
            for lang in must_have or []:
                if "svensk" in lang.lower():
                    hit, frag = True, f"must_have.languages: {lang}"
                    break
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Swedish language gate: hard requirement detected (\"{frag}\")"}
    elif op == "citizenship_gate":
        hit, frag = classify_citizenship(company, jd)
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Citizenship/security gate: {frag}"}
    elif op == "staffing_gate":
        hit, matched = classify_staffing(company)
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Staffing agency gate: \"{matched}\" matched staffing list"}
    elif op == "occupation_gate":
        hit, matched = classify_occupation_group(job.get("occupation_group", ""))
        if hit:
            return {"gated_by": name, "score": score,
                    "reason": f"Occupation group gate: \"{matched}\" is in exclusion list"}
    elif op == "profile_gap_gate":
        hit, gate_key, cap = classify_profile_gap(jd)
        if hit:
            return {"gated_by": gate_key, "score": cap,
                    "reason": f"Profile gap gate: tool stack mismatch ({gate_key})"}
    elif op == "is_swedish":
        if _is_swedish(jd, markers=config.get("markers"), threshold=config.get("threshold")):
            return {"gated_by": name, "score": score,
                    "reason": "Swedish language gate: JD written entirely in Swedish"}
    elif op in ("contains", "not_contains", "equals", "regex"):
        if _eval_condition(job, config):
            return {"gated_by": name, "score": score,
                    "reason": f"Gate rule '{name}' matched"}
    return None
```

4. Callers. `jobhunt/core/scheduler.py` `_run_scan_pipeline` — add import + load rules once:

```python
        from jobhunt.core.scoring_rules import ScoringRulesService

        gate_rules = ScoringRulesService(self._db).list_rules(rule_type="gate")
        ...
        for job_data in new_jobs:
            job = job_svc.create_job(job_data)
            gate_result = run_deterministic_gates(job, gate_rules)
```

`jobhunt/api/scanner.py` `trigger_fetch` — after the existing `cap_tier_rules` line add:

```python
    gate_rules = rules_svc.list_rules(rule_type="gate")
```

and change the loop call to `run_deterministic_gates(job, gate_rules)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_gates.py tests/test_scanner_service.py tests/test_scheduler.py tests/test_api/test_scanner_api.py -q`
Expected: all PASS (fix any other `run_deterministic_gates(job)` call sites the run reveals, using the same pattern)

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/gates.py jobhunt/core/scheduler.py jobhunt/api/scanner.py tests/test_gates.py
git commit -m "feat: quick-scan gate path reads DB rules — disable/markers/threshold now effective everywhere"
```

---

### Task 9: Strategy anti-fabrication

**Files:**
- Modify: `jobhunt/core/apply.py` (`generate_strategy`, ~line 90), `jobhunt/api/apply.py` (strategy endpoint, ~line 110)
- Test: `tests/test_strategy.py`

**Interfaces:**
- Produces: `ApplicationService.generate_strategy(app_id, profile, job, llm, lessons: list[str] | None = None)`; the API endpoint passes enabled apply-scope lessons.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_strategy.py` (reuse its existing fixtures/fake-LLM style; if it has a recording fake LLM, use that):

```python
def test_strategy_prompt_contains_anti_fabrication_and_lessons(db):
    import asyncio
    import json
    from jobhunt.core.apply import ApplicationService
    from jobhunt.core.profile import Profile
    from jobhunt.core.scanner import JobService

    class RecordingLLM:
        def __init__(self):
            self.messages = None

        async def complete(self, messages, model=None):
            self.messages = messages
            return json.dumps({"resume_strategy": {}, "cover_letter_strategy": {}})

    job = JobService(db).create_job(
        {"title": "D", "company": "C", "jd_text": "x", "source": "manual"}
    )
    svc = ApplicationService(db)
    app = svc.create_application(job["id"])
    llm = RecordingLLM()
    asyncio.run(svc.generate_strategy(
        app["id"], Profile(basics={"name": "T"}), job,
        llm, lessons=["Only list skills explicitly present in the candidate profile"],
    ))
    prompt = llm.messages[1].content
    assert "Never claim facts absent from the profile" in prompt
    assert "Only list skills explicitly present" in prompt
```

(Match the file's existing sync + `asyncio.run` test style — do NOT use `@pytest.mark.asyncio`.)

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_strategy.py -q`
Expected: FAIL — unexpected keyword `lessons` or missing prompt text

- [ ] **Step 3: Implement**

`jobhunt/core/apply.py` — `generate_strategy` gains the param and prompt sections:

```python
    async def generate_strategy(self, app_id: int, profile, job: dict, llm,
                                lessons: list[str] | None = None) -> dict:
        from jobhunt.llm.base import Message

        profile_ctx = json.dumps(profile.model_dump(), ensure_ascii=False, default=str)
        job_ctx = json.dumps({k: job.get(k, "") for k in ("title", "company", "location", "jd_text")}, ensure_ascii=False)
        lessons_text = "\n".join(f"- {r}" for r in (lessons or [])) or "None"
```

and inside the prompt f-string, insert between the `## Target Job` block and `Respond with VALID JSON only:`:

```
## Generation Rules (these also apply to strategy)
{lessons_text}

## Hard Constraints
- Never claim facts absent from the profile — citizenship, work permits, certifications,
  availability, or any other biographical detail. If the profile does not state it, do not assert it.
- Base every selling point on evidence present in the profile.

```

`jobhunt/api/apply.py` strategy endpoint — before calling, load lessons and pass:

```python
    lessons = LessonsService(request.app.state.db).get_enabled_rules(scope="apply")
    strategy = await svc.generate_strategy(app_id, profile, job, llm, lessons=lessons)
```

(`LessonsService` is already imported in this module for the generate endpoint.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_strategy.py tests/test_api/test_apply_flow_api.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/apply.py jobhunt/api/apply.py tests/test_strategy.py
git commit -m "feat: inject lessons and anti-fabrication constraints into strategy prompt"
```

---

### Task 10: Completeness includes narrative

**Files:**
- Modify: `jobhunt/core/profile.py` (`completeness_score`), `tests/test_profile_core.py:62-72`, `tests/test_e2e_workflow.py:80`, `tests/test_e2e_proxy.py:119`
- Test: `tests/test_profile_core.py`

- [ ] **Step 1: Write the failing test**

In `tests/test_profile_core.py`, extend `test_completeness_score` (keep the existing `empty == 0` assertion) so the "full" profile asserts the new math, and add a narrative case:

```python
def test_completeness_requires_complete_interview():
    full = _full_profile()          # reuse however the existing test builds its full profile
    assert full.completeness_score == 83   # 5 of 6 parts without validated narrative
    full.narrative.interview_phase = "complete"
    assert full.completeness_score == 100
```

Adapt to the file's existing structure: if the full profile is built inline in `test_completeness_score`, change its final assertion from `== 100` to `== 83` and add the two lines above at the end of that test instead of a new function.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_profile_core.py -q`
Expected: FAIL — full profile still scores 100

- [ ] **Step 3: Implement**

In `jobhunt/core/profile.py`, `completeness_score`: change `total = 5` to `total = 6` and add before `return`:

```python
        if self.narrative.interview_phase == "complete":
            score += 1
```

Update the two e2e assertions (profiles there have no completed narrative): `tests/test_e2e_workflow.py:80` and `tests/test_e2e_proxy.py:119` both become `assert data["completeness_score"] == 83`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_profile_core.py tests/test_narrative.py tests/test_api/test_profile_api.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/core/profile.py tests/test_profile_core.py tests/test_e2e_workflow.py tests/test_e2e_proxy.py
git commit -m "feat: completeness score counts completed guided interview (6 parts)"
```

---

### Task 11: Lessons toggle semantics

**Files:**
- Modify: `jobhunt/api/lessons.py` (toggle endpoint)
- Test: `tests/test_api/test_lessons_api.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_api/test_lessons_api.py`:

```python
def test_toggle_without_body_flips(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "flip me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle")
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False
    resp = client.put(f"/api/lessons/{lesson_id}/toggle")
    assert resp.json()["enabled"] is True


def test_toggle_with_body_sets_value(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "set me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.json()["enabled"] is False
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.json()["enabled"] is False  # set, not flip


def test_toggle_nonexistent_404(client):
    resp = client.put("/api/lessons/99999/toggle", json={"enabled": True})
    assert resp.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_api/test_lessons_api.py -q`
Expected: no-body test FAIL with 422; 404 test FAIL with 200

- [ ] **Step 3: Implement**

Replace the toggle endpoint in `jobhunt/api/lessons.py`:

```python
@router.put("/{lesson_id}/toggle")
def toggle_lesson(request: Request, lesson_id: int, body: dict | None = None):
    svc = _get_service(request)
    lesson = svc.get_lesson(lesson_id)
    if not lesson:
        return JSONResponse(status_code=404, content={"error": "Lesson not found"})
    if body and "enabled" in body:
        enabled = bool(body["enabled"])
    else:
        enabled = not lesson["enabled"]
    svc.toggle_lesson(lesson_id, enabled)
    return {"ok": True, "enabled": enabled}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_api/test_lessons_api.py -q`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add jobhunt/api/lessons.py tests/test_api/test_lessons_api.py
git commit -m "feat: lessons toggle flips without body, 404s on unknown id"
```

---

### Task 12: Frontend SSE client + streaming ProfilePage

**Files:**
- Create: `frontend/src/api/sse.ts`
- Modify: `frontend/src/pages/ProfilePage.tsx`

**Interfaces:**
- Consumes: chat SSE contract from Task 2.
- Produces: `apiStream(path: string, body: unknown, handlers: SSEHandlers): Promise<void>` with `SSEHandlers = { onDelta?: (text: string) => void; onDone?: (data: unknown) => void; onError?: (message: string) => void }`. Task 13 consumes.

- [ ] **Step 1: Create the SSE reader**

Create `frontend/src/api/sse.ts`:

```typescript
export interface SSEHandlers {
  onDelta?: (text: string) => void;
  onDone?: (data: unknown) => void;
  onError?: (message: string) => void;
}

export async function apiStream(
  path: string,
  body: unknown,
  handlers: SSEHandlers
): Promise<void> {
  const resp = await fetch(`/api${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok || !resp.body) throw new Error(`API error: ${resp.status}`);

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buf.indexOf("\n\n")) !== -1) {
      const frame = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      const eventMatch = frame.match(/^event: (.+)$/m);
      const dataMatch = frame.match(/^data: (.+)$/m);
      if (!eventMatch || !dataMatch) continue;
      const data = JSON.parse(dataMatch[1]);
      if (eventMatch[1] === "delta") handlers.onDelta?.(data.text);
      else if (eventMatch[1] === "done") handlers.onDone?.(data);
      else if (eventMatch[1] === "error") handlers.onError?.(data.error);
    }
  }
}
```

- [ ] **Step 2: Rewrite the ProfilePage chat plumbing**

In `frontend/src/pages/ProfilePage.tsx`:

1. Change the react-query import line to drop `useMutation` only if it becomes unused (the form `save` mutation still uses it — keep it). Add:

```typescript
import { apiStream } from "../api/sse";
```

and remove `apiPost` from the client import if no longer used elsewhere in the file.

2. Delete the `inputRef` declaration (line 65) and the `ref={inputRef}` prop on the chat input (line ~268).

3. Replace the whole `sendChat` callback (lines 76-107) with:

```typescript
  const replaceLastAssistant = (
    msgs: ChatMessage[],
    content: string
  ): ChatMessage[] => {
    const next = [...msgs];
    next[next.length - 1] = { role: "assistant", content };
    return next;
  };

  const runChat = useCallback(
    async (history: ChatMessage[]) => {
      setSending(true);
      setMessages([...history, { role: "assistant", content: "" }]);
      let streamed = "";
      try {
        await apiStream(
          "/profile/chat",
          { messages: history, stream: true },
          {
            onDelta: (t) => {
              streamed += t;
              setMessages((prev) => replaceLastAssistant(prev, streamed));
            },
            onDone: (data) => {
              const d = data as { reply: string };
              setMessages((prev) => replaceLastAssistant(prev, d.reply));
              qc.invalidateQueries({ queryKey: ["profile"] });
            },
            onError: (msg) =>
              setMessages((prev) =>
                replaceLastAssistant(prev, `Error: ${msg}`)
              ),
          }
        );
      } catch {
        setMessages((prev) =>
          replaceLastAssistant(prev, "Error: could not reach LLM.")
        );
      }
      setSending(false);
    },
    [qc]
  );

  const sendChat = useCallback(() => {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    runChat([...messages, { role: "user", content: text }]);
  }, [input, messages, sending, runChat]);
```

4. The auto-start effect (lines 109-122): replace `sendChat("Hello, I'd like to build my profile.");` with `runChat(messages);` and update the dependency array to `[isLoading, profile, view, messages, runChat]`. (With an empty history the backend injects the kickoff message — the greeting no longer needs a synthetic user message.)

5. The input's `onKeyDown` and the Send button already call `sendChat()` with no args — no change needed there.

- [ ] **Step 3: Type-check and build**

Run: `cd frontend && npm run build`
Expected: tsc passes, bundle written to `jobhunt/static/`

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api/sse.ts frontend/src/pages/ProfilePage.tsx jobhunt/static
git commit -m "feat: streaming chat UI, backend-driven kickoff, drop unused inputRef"
```

---

### Task 13: StrategyEditor + HrReviewPanel + ApplyPage streaming flow with HR auto-trigger

**Files:**
- Create: `frontend/src/components/StrategyEditor.tsx`, `frontend/src/components/HrReviewPanel.tsx`
- Modify: `frontend/src/pages/ApplyPage.tsx`

**Interfaces:**
- Consumes: `apiStream` (Task 12); generation SSE contract (Task 4); existing endpoints `PUT .../strategy`, `POST .../hr-review/{docId}`.
- Produces: `<StrategyEditor strategy={Strategy} confirming={boolean} onConfirm={(edited: Strategy) => void} />`; `<HrReviewPanel review={HRReview} onSaveLesson={(rule: string) => void} />`.

- [ ] **Step 1: Create StrategyEditor**

Create `frontend/src/components/StrategyEditor.tsx`:

```typescript
import { useState } from "react";

export interface Strategy {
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

function ListEditor({
  label,
  items,
  onChange,
}: {
  label: string;
  items: string[];
  onChange: (next: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  return (
    <div>
      <span className="text-ink-200 text-sm">{label}:</span>
      <div className="space-y-1 mt-1">
        {items.map((item, i) => (
          <div key={i} className="flex gap-2 items-center">
            <input
              value={item}
              onChange={(e) => {
                const next = [...items];
                next[i] = e.target.value;
                onChange(next);
              }}
              className="input-field flex-1 text-sm"
            />
            <button
              onClick={() => onChange(items.filter((_, j) => j !== i))}
              className="text-ink-200 hover:text-red-400 text-xs shrink-0"
            >
              ✕
            </button>
          </div>
        ))}
        <div className="flex gap-2">
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && draft.trim()) {
                onChange([...items, draft.trim()]);
                setDraft("");
              }
            }}
            placeholder="Add item..."
            className="input-field flex-1 text-xs"
          />
        </div>
      </div>
    </div>
  );
}

export default function StrategyEditor({
  strategy,
  confirming,
  onConfirm,
}: {
  strategy: Strategy;
  confirming: boolean;
  onConfirm: (edited: Strategy) => void;
}) {
  const [edited, setEdited] = useState<Strategy>(strategy);
  const rs = edited.resume_strategy;
  const cl = edited.cover_letter_strategy;

  const setResume = (patch: Partial<Strategy["resume_strategy"]>) =>
    setEdited({ ...edited, resume_strategy: { ...rs, ...patch } });
  const setCover = (patch: Partial<Strategy["cover_letter_strategy"]>) =>
    setEdited({ ...edited, cover_letter_strategy: { ...cl, ...patch } });

  return (
    <div className="space-y-4">
      <div>
        <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
          Resume Strategy
        </h4>
        <div className="space-y-3 text-sm">
          <div>
            <span className="text-ink-200">Positioning:</span>
            <input
              value={rs.positioning}
              onChange={(e) => setResume({ positioning: e.target.value })}
              className="input-field w-full mt-1"
            />
          </div>
          <ListEditor
            label="Skills to emphasize"
            items={rs.skills_to_emphasize}
            onChange={(next) => setResume({ skills_to_emphasize: next })}
          />
          {rs.experiences_to_highlight.length > 0 && (
            <div>
              <span className="text-ink-200 text-sm">
                Experiences to highlight:
              </span>
              <div className="space-y-1 mt-1">
                {rs.experiences_to_highlight.map((exp, i) => (
                  <div key={i} className="flex gap-2 items-center">
                    <span className="text-xs font-mono text-cy shrink-0">
                      #{exp.index}
                    </span>
                    <input
                      value={exp.reason}
                      onChange={(e) => {
                        const next = [...rs.experiences_to_highlight];
                        next[i] = { ...next[i], reason: e.target.value };
                        setResume({ experiences_to_highlight: next });
                      }}
                      className="input-field flex-1 text-sm"
                    />
                  </div>
                ))}
              </div>
            </div>
          )}
          <ListEditor
            label="Gaps to address"
            items={rs.gaps_to_address}
            onChange={(next) => setResume({ gaps_to_address: next })}
          />
        </div>
      </div>
      <div>
        <h4 className="text-xs font-mono text-ink-200 uppercase tracking-wider mb-2">
          Cover Letter Strategy
        </h4>
        <div className="space-y-3 text-sm">
          <div>
            <span className="text-ink-200">Opening hook:</span>
            <textarea
              value={cl.opening_hook}
              onChange={(e) => setCover({ opening_hook: e.target.value })}
              className="input-field w-full mt-1 min-h-[60px]"
            />
          </div>
          <ListEditor
            label="Selling points"
            items={cl.selling_points}
            onChange={(next) => setCover({ selling_points: next })}
          />
          <div>
            <span className="text-ink-200">Company connection:</span>
            <textarea
              value={cl.company_connection}
              onChange={(e) => setCover({ company_connection: e.target.value })}
              className="input-field w-full mt-1 min-h-[60px]"
            />
          </div>
        </div>
      </div>
      <button
        onClick={() => onConfirm(edited)}
        disabled={confirming}
        className="btn-primary"
      >
        {confirming ? "Saving..." : "Confirm & Generate"}
      </button>
    </div>
  );
}
```

- [ ] **Step 2: Create HrReviewPanel**

Create `frontend/src/components/HrReviewPanel.tsx`:

```typescript
export interface HRReview {
  verdict: "green" | "yellow" | "red";
  issues: Array<{
    severity: string;
    category: string;
    description: string;
    suggestion: string;
  }>;
}

const VERDICT_BADGE: Record<string, { label: string; color: string }> = {
  green: { label: "PASS", color: "text-emerald-400 border-emerald-400" },
  yellow: { label: "REVIEW", color: "text-amber-400 border-amber-400" },
  red: { label: "ISSUES", color: "text-red-400 border-red-400" },
};

export default function HrReviewPanel({
  review,
  onSaveLesson,
}: {
  review: HRReview;
  onSaveLesson: (rule: string) => void;
}) {
  const badge = VERDICT_BADGE[review.verdict];
  return (
    <div className="space-y-2">
      <span
        className={`inline-block px-2 py-0.5 border rounded-sm text-[11px] font-mono font-bold ${badge.color}`}
      >
        {badge.label}
      </span>
      {review.issues.map((issue, i) => (
        <div key={i} className="text-xs p-2 bg-ink-400 rounded-sm">
          <span
            className={
              issue.severity === "red" ? "text-red-400" : "text-amber-400"
            }
          >
            [{issue.category}]
          </span>{" "}
          <span className="text-ink-100">{issue.description}</span>
          <p className="text-ink-200 mt-1">Fix: {issue.suggestion}</p>
          <button
            onClick={() => onSaveLesson(issue.description)}
            className="mt-1 text-[10px] font-mono text-ink-200 border border-ink-300 rounded-sm px-1.5 py-0.5 hover:border-cy-active hover:text-cy transition-colors"
          >
            Save as Lesson
          </button>
        </div>
      ))}
    </div>
  );
}
```

- [ ] **Step 3: Rewire ApplyPage**

In `frontend/src/pages/ApplyPage.tsx`:

1. Imports: add

```typescript
import { apiStream } from "../api/sse";
import StrategyEditor, { Strategy } from "../components/StrategyEditor";
import HrReviewPanel, { HRReview } from "../components/HrReviewPanel";
```

Delete the local `Strategy` and `HRReview` interface declarations (lines 27-49) and the `VERDICT_BADGE` constant (lines 62-66) — they now live in the components.

2. Replace the `generateDoc` mutation (lines 105-110) with streaming state + function (place after `saveStrategy`):

```typescript
  const [streaming, setStreaming] = useState<Record<string, string | null>>({});
  const [reviewing, setReviewing] = useState<Record<string, boolean>>({});
  const [genError, setGenError] = useState<Record<string, string | null>>({});

  const generateStreaming = async (docType: string) => {
    if (!appDetail) return;
    setGenError((p) => ({ ...p, [docType]: null }));
    setStreaming((p) => ({ ...p, [docType]: "" }));
    try {
      await apiStream(
        `/apply/applications/${appDetail.id}/generate/${docType}`,
        { stream: true },
        {
          onDelta: (t) =>
            setStreaming((p) => ({ ...p, [docType]: (p[docType] ?? "") + t })),
          onDone: async (data) => {
            const d = data as { document: Document };
            setStreaming((p) => ({ ...p, [docType]: null }));
            await qc.invalidateQueries({ queryKey: ["application", selectedApp] });
            // HR Gate auto-trigger
            setReviewing((p) => ({ ...p, [docType]: true }));
            try {
              await apiPost(
                `/apply/applications/${appDetail.id}/hr-review/${d.document.id}`,
                {}
              );
            } catch {
              setGenError((p) => ({
                ...p,
                [docType]: "HR review failed — click HR Gate to retry",
              }));
            }
            setReviewing((p) => ({ ...p, [docType]: false }));
            qc.invalidateQueries({ queryKey: ["application", selectedApp] });
          },
          onError: (msg) => {
            setStreaming((p) => ({ ...p, [docType]: null }));
            setGenError((p) => ({ ...p, [docType]: msg }));
          },
        }
      );
    } catch {
      setStreaming((p) => ({ ...p, [docType]: null }));
      setGenError((p) => ({ ...p, [docType]: "Generation failed" }));
    }
  };
```

3. Step 1 (strategy) block: replace the read-only strategy display + confirm button (the `generateStrategy.isSuccess && parsedStrategy` branch, lines 312-391) with:

```typescript
                ) : generateStrategy.isSuccess && parsedStrategy ? (
                  <StrategyEditor
                    strategy={parsedStrategy}
                    confirming={saveStrategy.isPending}
                    onConfirm={(edited) =>
                      saveStrategy.mutate({ appId: appDetail.id, strategy: edited })
                    }
                  />
                ) : (
```

4. Step 2 (generate) block: replace the two duplicated Resume / Cover Letter cards (lines 404-620) with one mapped block:

```typescript
            {step === "generate" && (
              <div className="grid grid-cols-2 gap-6">
                {[
                  { label: "Resume", doc: resumeDoc, type: "resume" },
                  { label: "Cover Letter", doc: coverDoc, type: "cover_letter" },
                ].map(({ label, doc, type }) => {
                  const review = parseHRReview(doc);
                  const live = streaming[type];
                  const isStreaming = live != null;
                  return (
                    <div key={type} className="card p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <h3 className="section-label">{label}</h3>
                        <div className="flex gap-2">
                          <button
                            onClick={() => generateStreaming(type)}
                            disabled={isStreaming || !!reviewing[type]}
                            className="btn-primary text-xs"
                          >
                            {isStreaming
                              ? "Generating..."
                              : reviewing[type]
                                ? "Reviewing..."
                                : doc
                                  ? "Regenerate"
                                  : "Generate"}
                          </button>
                          {doc && !isStreaming && (
                            <>
                              <button
                                onClick={() =>
                                  runHRReview.mutate({
                                    appId: appDetail.id,
                                    docId: doc.id,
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
                                    id: doc.id,
                                    type,
                                    source: doc.latex_source,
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
                      {genError[type] && (
                        <p className="text-xs text-red-400 font-mono">
                          {genError[type]}
                        </p>
                      )}
                      {isStreaming ? (
                        <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed animate-pulse">
                          {live}
                        </pre>
                      ) : doc ? (
                        <>
                          {review && (
                            <HrReviewPanel
                              review={review}
                              onSaveLesson={(rule) => saveLesson.mutate(rule)}
                            />
                          )}
                          <pre className="text-xs text-ink-100 bg-ink-900 p-3 rounded-sm max-h-72 overflow-auto whitespace-pre-wrap font-mono leading-relaxed">
                            {doc.latex_source}
                          </pre>
                        </>
                      ) : (
                        <p className="text-ink-200 text-sm font-mono">
                          Click Generate to create a tailored {label.toLowerCase()}.
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
```

5. Step 3 (export) block: change its `Regenerate` button `onClick` from `generateDoc.mutate(...)` to `generateStreaming(type)` (regeneration from export also streams and auto-reviews; the streamed text is visible after switching to the generate step). Replace the inline verdict-badge IIFE with:

```typescript
                        {(() => {
                          const review = parseHRReview(doc);
                          if (!review) return null;
                          return (
                            <HrReviewPanel
                              review={review}
                              onSaveLesson={(rule) => saveLesson.mutate(rule)}
                            />
                          );
                        })()}
```

6. `parseHRReview` return type annotation changes to the imported `HRReview` (same shape). Delete any now-unused code the compiler flags (e.g. the old `generateDoc` mutation).

- [ ] **Step 4: Type-check and build**

Run: `cd frontend && npm run build`
Expected: tsc passes, bundle written

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/StrategyEditor.tsx frontend/src/components/HrReviewPanel.tsx frontend/src/pages/ApplyPage.tsx jobhunt/static
git commit -m "feat: editable strategy preview, streamed generation, HR gate auto-trigger"
```

---

### Task 14: LessonsPanel pending guard

**Files:**
- Modify: `frontend/src/components/LessonsPanel.tsx:95-115`

- [ ] **Step 1: Guard the add flow**

In the input's `onKeyDown` (line 98) and the Add button's `onClick` (line 107), add `!addLesson.isPending &&` before `newRule.trim() &&`. Change the button (lines 106-115) to:

```typescript
          <button
            onClick={() =>
              !addLesson.isPending &&
              newRule.trim() &&
              addLesson.mutate({ scope: newScope, rule: newRule.trim() })
            }
            disabled={!newRule.trim() || addLesson.isPending}
            className="btn-ghost text-xs"
          >
            {addLesson.isPending ? "Adding..." : "Add"}
          </button>
```

- [ ] **Step 2: Build and commit**

Run: `cd frontend && npm run build`
Expected: tsc passes

```bash
git add frontend/src/components/LessonsPanel.tsx jobhunt/static
git commit -m "fix: debounce LessonsPanel add button while request is pending"
```

---

### Task 15: Full regression + runtime acceptance

**Files:**
- No source changes expected (fixes only if regressions surface).

- [ ] **Step 1: Full backend suite**

Run: `.venv/bin/python -m pytest tests/ -q --ignore=tests/test_system_smoke.py --ignore=tests/test_e2e_proxy.py`
Expected: all PASS (baseline before this plan: 214 tests; now more)

- [ ] **Step 2: Restart the stack**

Run: `scripts/start.sh` (background). Wait for `http://localhost:8580/api/scanner/status` → 200.

- [ ] **Step 3: Verify chat真流 (real streaming) at the socket**

```bash
curl -N -s -X POST http://localhost:8580/api/profile/chat \
  -H 'Content-Type: application/json' \
  -d '{"messages":[{"role":"user","content":"简单打个招呼"}],"stream":true}' | head -30
```

Expected: multiple `event: delta` frames arriving incrementally (watch them appear over seconds, not in one burst), then `event: done` with `reply` and no `<<<PROFILE_UPDATES>>>` text inside any delta.

- [ ] **Step 4: Verify generation streaming + persisted doc**

Use an existing application id (or create one against a job):

```bash
curl -N -s -X POST http://localhost:8580/api/apply/applications/1/generate/resume \
  -H 'Content-Type: application/json' -d '{"stream":true}' | tail -5
curl -s http://localhost:8580/api/apply/applications/1 | python3 -c "import json,sys; d=json.load(sys.stdin); print(len(d['documents']), 'docs')"
```

Expected: delta frames of LaTeX, `done` frame with the document row, document count incremented.

- [ ] **Step 5: Verify seed migration on the real DB**

```bash
sqlite3 ~/.jobhunt/data.db "SELECT key, enabled, substr(rule,1,40) FROM lessons WHERE source='builtin' ORDER BY id"
sqlite3 ~/.jobhunt/data.db "SELECT name, sort_order FROM scoring_rules WHERE type='gate' ORDER BY sort_order"
```

Expected: 5 builtin lessons all keyed, em-dash rule mentions `---`, enabled states unchanged from before; gate order = swedish_hard_requirement, citizenship_gate, staffing_gate, occupation_gate, profile_gap_gate, lang_gate; `lang_gate` config contains `markers`.

- [ ] **Step 6: UI walkthrough (headless Chrome screenshots)**

```bash
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$CHROME" --headless=new --disable-gpu --screenshot=/tmp/apply.png --window-size=1440,900 --virtual-time-budget=10000 "http://localhost:8580/apply"
"$CHROME" --headless=new --disable-gpu --screenshot=/tmp/profile.png --window-size=1440,900 --virtual-time-budget=10000 "http://localhost:8580/profile"
```

Read both screenshots. Expected: ProfilePage shows the streamed (or completed) first interview question with no error banner; ApplyPage renders. Then drive one full live pass manually via API: strategy → PUT edited strategy → streamed generate → confirm `hr_review` populated on the document row WITHOUT calling the hr-review endpoint manually is **not** possible from curl (auto-trigger is frontend-orchestrated) — instead confirm in the UI screenshot after clicking, or note for the user to click through once.

- [ ] **Step 7: Commit any fixes, then final commit if needed**

```bash
git status
```

Expected: clean tree (all work committed per task).

---

## Self-Review Results

- **Spec coverage:** §1 proxy → Task 5; §2 delimiter+chat SSE → Tasks 1-2; §3 generation SSE + HR auto-trigger → Tasks 3, 4, 13; §4.1 lessons keys → Task 6; §4.2 config merge → Task 7; §4.3 quick path → Task 8; §5.1 editing → Task 13; §5.2 anti-fabrication → Task 9; §6 completeness/toggle/panel/inputRef → Tasks 10, 11, 14, 12; §7 testing/acceptance → per-task tests + Task 15.
- **Order note:** Tasks 1→2 and 3→4 are sequential; Task 7 before 8 (config keys); Task 12 before 13 (`apiStream`). Tasks 5, 6, 9, 10, 11, 14 are independent.
- **Type consistency:** `sse_event` (Tasks 2/4), `apiStream`/`SSEHandlers` (Tasks 12/13), `run_deterministic_gates(job, rules)` (Task 8 callers), `stream_resume(..., strategy=None)` (Tasks 3/4), `Strategy`/`HRReview` exported from components (Task 13) — verified consistent.
