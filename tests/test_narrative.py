import json

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch

from jobhunt.app import create_app
from jobhunt.core.profile import Profile, Narrative, Experience, Skill, ProfileService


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
