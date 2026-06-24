import json
import pytest
from tests.mock_llm_server import run_mock_server, MOCK_REPLY, mock_app
from jobhunt.core.scorer import score_job, build_scoring_prompt
from jobhunt.core.profile import Profile, Skill, Experience
from jobhunt.llm.claude import ClaudeProvider


@pytest.fixture(scope="module")
def mock_server():
    with run_mock_server() as url:
        yield url


@pytest.fixture
def sample_profile():
    return Profile(
        basics={"name": "Test User", "email": "test@test.com", "years_exp": 5},
        skills=[
            Skill(name="Python", level="experienced"),
            Skill(name="FastAPI", level="working_knowledge"),
            Skill(name="React", level="familiar"),
        ],
        experiences=[
            Experience(company="Acme", role="Backend Dev", period="2020-2025",
                       bullets=["Built REST APIs", "Managed databases"],
                       skills_used=["Python", "FastAPI"]),
        ],
    )


@pytest.fixture
def sample_job():
    return {
        "id": 1,
        "title": "Senior Python Developer",
        "company": "TechCorp AB",
        "location": "Stockholm",
        "jd_text": "We are looking for a senior Python developer with experience in FastAPI and React. "
                   "You will build backend services and collaborate with frontend teams.",
    }


def test_build_scoring_prompt(sample_job, sample_profile):
    rules = [
        {"type": "cap", "name": "senior_cap", "enabled": 1,
         "config": '{"condition_prompt": "Senior role with <5 years exp", "max_score": 50}'},
        {"type": "tier", "name": "stack_boost", "enabled": 1,
         "config": '{"condition_prompt": "Core stack match", "boost": 10}'},
    ]
    prompt = build_scoring_prompt(sample_job, sample_profile, rules)
    assert "Senior Python Developer" in prompt
    assert "Python" in prompt
    assert "senior_cap" in prompt or "Senior role" in prompt
    assert "stack_boost" in prompt or "Core stack" in prompt


@pytest.mark.asyncio
async def test_score_job_parses_response(mock_server, sample_job, sample_profile):
    # Override mock to return valid scoring JSON
    score_response = json.dumps({
        "score": 72,
        "rationale": "Good Python match but lacks senior experience",
        "matched_skills": ["Python", "FastAPI"],
    })
    original_reply = mock_app.state.__dict__.get("custom_reply")
    mock_app.state.custom_reply = score_response
    try:
        provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
        result = await score_job(sample_job, sample_profile, [], provider)
        assert result["score"] == 72
        assert "Python" in result["matched_skills"]
        assert len(result["rationale"]) > 0
    finally:
        if original_reply:
            mock_app.state.custom_reply = original_reply
        elif hasattr(mock_app.state, "custom_reply"):
            del mock_app.state.custom_reply


@pytest.mark.asyncio
async def test_score_job_handles_bad_json(mock_server, sample_job, sample_profile):
    mock_app.state.custom_reply = "not valid json {{"
    try:
        provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
        result = await score_job(sample_job, sample_profile, [], provider)
        assert result["score"] == 0
        assert "error" in result["rationale"].lower() or "failed" in result["rationale"].lower()
    finally:
        del mock_app.state.custom_reply
