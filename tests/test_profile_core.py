import json

import pytest

from jobhunt.core.profile import (
    Profile,
    ProfileService,
    Experience,
    Skill,
)


def test_profile_model():
    p = Profile(
        basics={"name": "Test User", "email": "test@example.com", "location": "Stockholm"},
        experiences=[
            Experience(company="Acme", role="Developer", period="2020-2023", bullets=["Built stuff"], skills_used=["Python"])
        ],
        education=[],
        skills=[Skill(name="Python", level="experienced", evidence_refs=[0])],
    )
    assert p.basics["name"] == "Test User"
    assert p.skills[0].level == "experienced"
    assert p.completeness_score > 0


def test_save_and_get(db):
    svc = ProfileService(db)
    p = Profile(
        basics={"name": "Test", "email": "t@t.com"},
        experiences=[],
        education=[],
        skills=[],
    )
    saved = svc.save(p)
    assert saved.id is not None

    loaded = svc.get()
    assert loaded is not None
    assert loaded.basics["name"] == "Test"


def test_update_profile(db):
    svc = ProfileService(db)
    p = Profile(basics={"name": "V1"}, experiences=[], education=[], skills=[])
    svc.save(p)

    p2 = Profile(basics={"name": "V2"}, experiences=[], education=[], skills=[])
    svc.save(p2)

    loaded = svc.get()
    assert loaded.basics["name"] == "V2"


def test_validate_missing_fields(db):
    svc = ProfileService(db)
    p = Profile(basics={}, experiences=[], education=[], skills=[])
    errors = svc.validate(p)
    assert any("name" in e for e in errors)


def test_completeness_score():
    empty = Profile(basics={}, experiences=[], education=[], skills=[])
    assert empty.completeness_score == 0

    full = Profile(
        basics={"name": "X", "email": "x@x.com", "location": "Y", "work_permit": "EU", "years_exp": 5},
        experiences=[Experience(company="A", role="B", period="C", bullets=["D"], skills_used=["E"])],
        education=[{"institution": "U", "degree": "MSc"}],
        skills=[Skill(name="Python", level="experienced", evidence_refs=[0])],
    )
    assert full.completeness_score == 83  # 5 of 6 parts without validated narrative

    full.narrative.interview_phase = "complete"
    assert full.completeness_score == 100
