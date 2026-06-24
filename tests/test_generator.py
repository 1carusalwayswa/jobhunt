import asyncio
import pytest
from tests.mock_llm_server import run_mock_server, mock_app
from jobhunt.core.generator import generate_resume, generate_cover_letter
from jobhunt.core.profile import Profile, Skill, Experience
from jobhunt.llm.claude import ClaudeProvider


@pytest.fixture(scope="module")
def mock_server():
    with run_mock_server() as url:
        yield url


@pytest.fixture
def sample_profile():
    return Profile(
        basics={"name": "Alice Chen", "email": "alice@example.com", "location": "Stockholm", "years_exp": 5},
        experiences=[Experience(company="TechCo", role="Developer", period="2020-2025", bullets=["Built APIs", "Led team"], skills_used=["Python", "FastAPI"])],
        skills=[Skill(name="Python", level="experienced"), Skill(name="React", level="working_knowledge")],
    )


@pytest.fixture
def sample_job():
    return {
        "title": "Senior Backend Engineer",
        "company": "DataCorp",
        "location": "Stockholm",
        "jd_text": "We need a Python developer with 5+ years experience in backend systems.",
    }


def test_generate_resume(mock_server, sample_profile, sample_job):
    mock_app.state.custom_reply = r"""\documentclass[11pt]{article}
\usepackage[margin=1in]{geometry}
\begin{document}
\textbf{Alice Chen} \\
alice@example.com | Stockholm
\section*{Experience}
\textbf{Developer} at TechCo (2020-2025) \\
Built APIs, Led team
\section*{Skills}
Python (experienced), React (working knowledge)
\end{document}"""
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    result = asyncio.run(generate_resume(sample_profile, sample_job, provider))
    assert r"\documentclass" in result
    assert "Alice Chen" in result
    mock_app.state.custom_reply = None


def test_generate_cover_letter(mock_server, sample_profile, sample_job):
    mock_app.state.custom_reply = r"""\documentclass[11pt]{letter}
\usepackage[margin=1in]{geometry}
\begin{document}
\begin{letter}{DataCorp}
\opening{Dear Hiring Manager,}
I am writing to apply for the Senior Backend Engineer position.
\closing{Sincerely,}
\end{letter}
\end{document}"""
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    result = asyncio.run(generate_cover_letter(sample_profile, sample_job, provider))
    assert r"\documentclass" in result
    assert "DataCorp" in result
    mock_app.state.custom_reply = None
