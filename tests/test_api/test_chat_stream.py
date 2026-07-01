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


def test_chat_stream_truncated_delimiter_never_leaks(client):
    """Stream ends naturally mid-delimiter (e.g. max_tokens cutoff): the partial
    delimiter must not appear in any delta nor in done.reply."""
    _seed_profile(client)
    chunks = ["Hello th", "ere!\n<<<PROFILE_UPDA"]  # truncated delimiter at end

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = FakeStreamLLM(chunks)
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}], "stream": True,
        })

    events = _parse_sse(resp.text)
    deltas = "".join(d["text"] for ev, d in events if ev == "delta")
    assert "<<<" not in deltas
    assert deltas.strip() == "Hello there!"
    done = [d for ev, d in events if ev == "done"][0]
    assert "<<<" not in done["reply"]
    assert done["reply"].strip() == "Hello there!"


def test_chat_stream_error_after_flushed_deltas(client):
    """An exception after real deltas were flushed still emits a well-formed error event."""
    _seed_profile(client)
    long_chunk = "x" * 60  # longer than the tail guard, forces a flush

    class BoomAfterFlushLLM(FakeStreamLLM):
        async def stream(self, messages, model=None):
            yield long_chunk
            raise RuntimeError("boom late")

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_get.return_value = BoomAfterFlushLLM([])
        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}], "stream": True,
        })

    events = _parse_sse(resp.text)
    deltas = "".join(d["text"] for ev, d in events if ev == "delta")
    assert deltas.startswith("x" * 40)
    assert [d for ev, d in events if ev == "error"][0]["error"] == "boom late"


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
