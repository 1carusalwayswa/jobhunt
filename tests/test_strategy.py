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
        "jd_analysis": {
            "company": "ACME", "role": "Engineer", "seniority": "mid",
            "must_have_skills": ["Python"], "nice_to_have_skills": ["Docker"],
            "key_themes": ["backend"],
        },
        "profile_hooks": [
            {"jd_requirement": "Python", "profile_evidence": "5 years at TechCo", "strength": "strong"},
        ],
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
    assert result["jd_analysis"]["must_have_skills"] == ["Python"]
    assert result["profile_hooks"][0]["strength"] == "strong"
    assert app_svc.get_strategy(app["id"]) is None  # not auto-saved

    app_svc.save_strategy(app["id"], result)
    assert app_svc.get_strategy(app["id"]) is not None


def test_strategy_prompt_requests_jd_analysis_and_hooks(app_svc, sample_profile, sample_job):
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = json.dumps({
        "resume_strategy": {}, "cover_letter_strategy": {},
    })
    import asyncio
    app = app_svc.create_application(job_id=1)
    asyncio.run(app_svc.generate_strategy(
        app["id"], sample_profile, sample_job, mock_llm,
    ))
    prompt = mock_llm.complete.call_args.args[0][1].content
    assert "jd_analysis" in prompt
    assert "must_have_skills" in prompt
    assert "profile_hooks" in prompt
    assert "profile_evidence" in prompt


def test_strategy_prompt_contains_anti_fabrication_and_lessons(app_svc, sample_profile, sample_job):
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = json.dumps({
        "resume_strategy": {}, "cover_letter_strategy": {},
    })
    import asyncio
    app = app_svc.create_application(job_id=1)
    asyncio.run(app_svc.generate_strategy(
        app["id"], sample_profile, sample_job, mock_llm,
        lessons=["Only list skills explicitly present in the candidate profile"],
    ))
    prompt = mock_llm.complete.call_args.args[0][1].content
    assert "Never claim facts absent from the profile" in prompt
    assert "Only list skills explicitly present" in prompt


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
