from __future__ import annotations

from collections.abc import AsyncIterator

from jobhunt.core.profile import Profile
from jobhunt.llm.base import LLMProvider, Message


def _profile_context(profile: Profile) -> str:
    basics = profile.basics
    name = basics.get("name", "")
    email = basics.get("email", "")
    location = basics.get("location", "")
    years = basics.get("years_exp", "")

    skills_text = ", ".join(
        f"{s.name} ({s.level.replace('_', ' ')})" for s in profile.skills
    ) if profile.skills else "None listed"

    exp_lines = []
    for e in profile.experiences:
        bullets = "; ".join(e.bullets) if e.bullets else "No details"
        exp_lines.append(f"- {e.role} at {e.company} ({e.period}): {bullets}")
    exp_text = "\n".join(exp_lines) if exp_lines else "None listed"

    edu_lines = []
    for ed in profile.education:
        inst = ed.get("institution", "") if isinstance(ed, dict) else getattr(ed, "institution", "")
        deg = ed.get("degree", "") if isinstance(ed, dict) else getattr(ed, "degree", "")
        if inst:
            edu_lines.append(f"- {deg} at {inst}")
    edu_text = "\n".join(edu_lines) if edu_lines else "None listed"

    return f"""Name: {name}
Email: {email}
Location: {location}
Years of experience: {years}

Skills: {skills_text}

Experience:
{exp_text}

Education:
{edu_text}"""


async def generate_resume(profile: Profile, job: dict, llm: LLMProvider, model: str | None = None) -> str:
    context = _profile_context(profile)
    prompt = f"""Generate a professional ATS-optimized resume in LaTeX format for this candidate applying to this specific job.

## Candidate
{context}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Requirements
- Use \\documentclass{{article}} with standard packages (geometry, enumitem)
- Include sections: header (name, contact), Experience, Skills, Education
- Tailor bullet points to emphasize skills matching the job description
- Keep to one page
- Return ONLY the complete LaTeX source code, no markdown fences or explanation"""

    response = await llm.complete(
        [
            Message(role="system", content="You are a professional resume writer. Output only valid LaTeX source code."),
            Message(role="user", content=prompt),
        ],
        model=model,
    )
    return _clean_latex(response)


async def generate_cover_letter(profile: Profile, job: dict, llm: LLMProvider, model: str | None = None) -> str:
    context = _profile_context(profile)
    prompt = f"""Generate a professional cover letter in LaTeX format for this candidate applying to this specific job.

## Candidate
{context}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Requirements
- Use \\documentclass{{letter}} or \\documentclass{{article}}
- Address to the hiring manager at the company
- 3-4 paragraphs: introduction, relevant experience, why this company, closing
- Tailor content to the specific job description
- Keep professional but personable
- Return ONLY the complete LaTeX source code, no markdown fences or explanation"""

    response = await llm.complete(
        [
            Message(role="system", content="You are a professional cover letter writer. Output only valid LaTeX source code."),
            Message(role="user", content=prompt),
        ],
        model=model,
    )
    return _clean_latex(response)


async def stream_resume(profile: Profile, job: dict, llm: LLMProvider, model: str | None = None) -> AsyncIterator[str]:
    context = _profile_context(profile)
    prompt = f"""Generate a professional ATS-optimized resume in LaTeX format for this candidate applying to this specific job.

## Candidate
{context}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Requirements
- Use \\documentclass{{article}} with standard packages (geometry, enumitem)
- Include sections: header (name, contact), Experience, Skills, Education
- Tailor bullet points to emphasize skills matching the job description
- Keep to one page
- Return ONLY the complete LaTeX source code, no markdown fences or explanation"""

    async for chunk in await llm.stream(
        [
            Message(role="system", content="You are a professional resume writer. Output only valid LaTeX source code."),
            Message(role="user", content=prompt),
        ],
        model=model,
    ):
        yield chunk


async def stream_cover_letter(profile: Profile, job: dict, llm: LLMProvider, model: str | None = None) -> AsyncIterator[str]:
    context = _profile_context(profile)
    prompt = f"""Generate a professional cover letter in LaTeX format for this candidate applying to this specific job.

## Candidate
{context}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Requirements
- Use \\documentclass{{letter}} or \\documentclass{{article}}
- Address to the hiring manager at the company
- 3-4 paragraphs: introduction, relevant experience, why this company, closing
- Tailor content to the specific job description
- Keep professional but personable
- Return ONLY the complete LaTeX source code, no markdown fences or explanation"""

    async for chunk in await llm.stream(
        [
            Message(role="system", content="You are a professional cover letter writer. Output only valid LaTeX source code."),
            Message(role="user", content=prompt),
        ],
        model=model,
    ):
        yield chunk


def _clean_latex(response: str) -> str:
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()
    return cleaned
