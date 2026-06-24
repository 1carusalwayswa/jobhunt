import json
import pytest
from tests.mock_llm_server import run_mock_server, mock_app
from jobhunt.core.scanner_service import ScannerService
from jobhunt.core.profile import Profile, Skill, ProfileService
from jobhunt.llm.claude import ClaudeProvider


@pytest.fixture(scope="module")
def mock_server():
    with run_mock_server() as url:
        yield url


@pytest.fixture
def scanner_svc(db):
    return ScannerService(db)


@pytest.fixture
def profile_with_data(db):
    svc = ProfileService(db)
    return svc.save(Profile(
        basics={"name": "Test", "email": "t@t.com", "years_exp": 5},
        skills=[Skill(name="Python", level="experienced")],
    ))


def test_scan_manual_creates_job(scanner_svc, profile_with_data, mock_server):
    mock_app.state.custom_reply = json.dumps({
        "score": 75, "rationale": "Good match", "matched_skills": ["Python"],
    })
    try:
        import asyncio
        provider = ClaudeProvider(api_key="mock", base_url=mock_server)
        result = asyncio.run(
            scanner_svc.scan_manual(
                title="Python Dev", company="Corp", location="Stockholm",
                jd_text="Python developer needed", llm=provider,
            )
        )
        assert result["job"]["title"] == "Python Dev"
        assert result["job"]["status"] == "new"
        assert result["score"]["score"] == 75
    finally:
        if hasattr(mock_app.state, "custom_reply"):
            del mock_app.state.custom_reply


def test_scan_manual_gated_job(scanner_svc, profile_with_data):
    import asyncio
    scanner_svc._rules_svc.seed_builtins()
    result = asyncio.run(
        scanner_svc.scan_manual(
            title="Utvecklare", company="AB",
            location="Stockholm",
            jd_text="Vi söker en erfaren utvecklare med kunskap inom Python. Du kommer att arbeta i ett agilt team med ansvar för utveckling av nya tjänster och förmåga att samarbeta.",
            llm=None,
        )
    )
    assert result["job"]["status"] == "new"
    assert result["score"]["gated_by"] == "lang_gate"
    assert result["score"]["score"] == 0


def test_scan_manual_no_profile(db, mock_server):
    svc = ScannerService(db)
    mock_app.state.custom_reply = json.dumps({
        "score": 50, "rationale": "No profile", "matched_skills": [],
    })
    try:
        import asyncio
        provider = ClaudeProvider(api_key="mock", base_url=mock_server)
        result = asyncio.run(
            svc.scan_manual(
                title="Dev", company="X", location="Y",
                jd_text="Need developer", llm=provider,
            )
        )
        assert result["score"]["score"] == 50
    finally:
        if hasattr(mock_app.state, "custom_reply"):
            del mock_app.state.custom_reply
