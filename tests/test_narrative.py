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
