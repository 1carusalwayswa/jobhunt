import json

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from jobhunt.app import create_app
from jobhunt.core.profile import Profile, Narrative, Experience, Skill, ProfileService
from jobhunt.api.profile import _parse_interview_response, PROFILE_UPDATES_DELIMITER


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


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


def test_guided_chat_parses_fenced_json(client):
    """Real LLMs wrap JSON in ```json fences; the endpoint must still parse and apply updates."""
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [],
        "education": [],
        "skills": [],
    })

    inner = json.dumps({
        "reply": "How long have you used Go?",
        "profile_updates": {
            "basics": {"role_summary": "backend engineer"},
            "narrative": {"interview_phase": "macro"},
        },
    })
    mock_response = f"```json\n{inner}\n```"

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = mock_response
        mock_get.return_value = mock_llm

        resp = client.post("/api/profile/chat", json={
            "messages": [
                {"role": "user", "content": "I'm a backend engineer"}
            ],
        })

    assert resp.status_code == 200
    data = resp.json()
    assert data["reply"] == "How long have you used Go?"
    assert data["profile_updates"] is not None

    profile = client.get("/api/profile").json()
    assert profile["narrative"]["interview_phase"] == "macro"


def test_guided_chat_empty_messages_starts_interview(client):
    """First open sends an empty messages list; the endpoint must send the LLM a
    non-empty user message so the interview kicks off instead of erroring."""
    mock_response = json.dumps({
        "reply": "What do you do for work?",
        "profile_updates": None,
    })

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = mock_response
        mock_get.return_value = mock_llm

        resp = client.post("/api/profile/chat", json={"messages": []})

    assert resp.status_code == 200
    assert resp.json()["reply"] == "What do you do for work?"

    sent_messages = mock_llm.complete.call_args.args[0]
    assert any(m.role == "user" and m.content.strip() for m in sent_messages)


def test_guided_chat_rejects_invalid_interview_phase(client):
    """LLM sometimes invents phase names; only spec-defined phases may be stored."""
    client.put("/api/profile", json={
        "basics": {"name": "Test User"},
        "experiences": [],
        "education": [],
        "skills": [],
    })

    mock_response = json.dumps({
        "reply": "Let's begin.",
        "profile_updates": {
            "narrative": {"interview_phase": "guided_interview", "career_story": "A story"},
        },
    })

    with patch("jobhunt.api.profile.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = mock_response
        mock_get.return_value = mock_llm

        resp = client.post("/api/profile/chat", json={
            "messages": [{"role": "user", "content": "hi"}],
        })

    assert resp.status_code == 200
    profile = client.get("/api/profile").json()
    assert profile["narrative"]["interview_phase"] == "not_started"
    assert profile["narrative"]["career_story"] == "A story"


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


def test_parse_truncated_delimiter_stripped():
    reply, updates = _parse_interview_response("Hello there!\n<<<PROFILE_UPDA")
    assert reply == "Hello there!"
    assert updates is None
