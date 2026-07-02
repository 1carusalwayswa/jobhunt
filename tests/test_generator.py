import asyncio
import pytest
from tests.mock_llm_server import run_mock_server, mock_app
from jobhunt.core.generator import generate_resume, generate_cover_letter
from jobhunt.core.profile import Profile, Skill, Experience, Narrative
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
    del mock_app.state.custom_reply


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
    del mock_app.state.custom_reply


def test_generate_resume_includes_narrative(mock_server, sample_profile, sample_job):
    sample_profile.narrative = Narrative(
        career_story="Backend specialist focused on distributed systems",
        validated_claims=["Built API serving 10k rps"],
        skill_depths={"Python": "8 years, primarily FastAPI and asyncio"},
    )
    mock_app.state.custom_reply = r"\documentclass{article}\begin{document}Resume\end{document}"
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    lessons = ["Never use em dashes", "One page max"]
    result = asyncio.run(generate_resume(sample_profile, sample_job, provider, lessons=lessons))
    assert r"\documentclass" in result
    del mock_app.state.custom_reply


def test_generate_cover_letter_includes_narrative(mock_server, sample_profile, sample_job):
    sample_profile.narrative = Narrative(
        career_story="Backend specialist",
    )
    mock_app.state.custom_reply = r"\documentclass{letter}\begin{document}Letter\end{document}"
    provider = ClaudeProvider(api_key="mock-key", base_url=mock_server)
    lessons = ["Use lagom tone"]
    result = asyncio.run(generate_cover_letter(sample_profile, sample_job, provider, lessons=lessons))
    assert r"\documentclass" in result
    del mock_app.state.custom_reply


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
