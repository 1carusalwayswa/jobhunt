from __future__ import annotations

import json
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


def _narrative_context(profile: Profile) -> str:
    n = profile.narrative
    parts = []
    if n.career_story:
        parts.append(f"Career Story: {n.career_story}")
    if n.validated_claims:
        parts.append("Validated Claims:\n" + "\n".join(f"- {c}" for c in n.validated_claims))
    if n.skill_depths:
        parts.append("Skill Depths:\n" + "\n".join(f"- {k}: {v}" for k, v in n.skill_depths.items()))
    if n.career_direction:
        parts.append(f"Career Direction: {n.career_direction}")
    return "\n\n".join(parts) if parts else ""


def _lessons_context(lessons: list[str]) -> str:
    if not lessons:
        return ""
    numbered = "\n".join(f"{i+1}. {rule}" for i, rule in enumerate(lessons))
    return f"\n\n## Generation Rules (MUST follow)\n{numbered}"


def _strategy_context(strategy: dict | None) -> str:
    if not strategy:
        return ""
    return f"\n\n## Generation Strategy (confirmed by user)\n{json.dumps(strategy, indent=2)}\n\nFollow this strategy when generating the document."


def _resume_prompt(profile: Profile, job: dict, lessons: list[str], strategy: dict | None = None) -> str:
    context = _profile_context(profile)
    narrative = _narrative_context(profile)
    lessons_text = _lessons_context(lessons)
    strategy_text = _strategy_context(strategy)

    narrative_section = f"\n\n## Candidate Narrative\n{narrative}" if narrative else ""

    return f"""Generate a professional ATS-optimized resume in LaTeX format for this candidate applying to this specific job.

## Candidate Profile
{context}{narrative_section}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Hard Requirements
- ONLY list skills explicitly present in the candidate profile above. NEVER infer or add skills not listed.
- Use \\documentclass{{article}} with standard packages (geometry, enumitem, hyperref)
- Sections: header (name, contact), Experience, Skills, Education
- Tailor bullet points to emphasize skills matching the job description
- Use the candidate narrative (career story, validated claims, skill depths) to write richer, more specific bullets
- Keep to exactly one page
- Return ONLY the complete LaTeX source code, no markdown fences or explanation{lessons_text}{strategy_text}"""


def _cover_letter_prompt(profile: Profile, job: dict, lessons: list[str], strategy: dict | None = None) -> str:
    context = _profile_context(profile)
    narrative = _narrative_context(profile)
    lessons_text = _lessons_context(lessons)
    strategy_text = _strategy_context(strategy)

    narrative_section = f"\n\n## Candidate Narrative\n{narrative}" if narrative else ""

    return f"""Generate a professional cover letter in LaTeX format for this candidate applying to this specific job.

## Candidate Profile
{context}{narrative_section}

## Target Job
Title: {job.get('title', '')}
Company: {job.get('company', '')}
Location: {job.get('location', '')}
Description: {job.get('jd_text', '')}

## Hard Requirements
- ONLY reference skills and experiences explicitly present in the candidate profile above
- Use \\documentclass{{letter}} or \\documentclass{{article}}
- Address to the hiring manager at the company
- 3-4 paragraphs using situation-action-result format for impact claims
- Each paragraph: concrete situation, specific action taken, measurable result
- HR quick-scan friendly: clear structure, key terms bold
- Tailor content to the specific job description
- Keep professional, plain, and factual
- Return ONLY the complete LaTeX source code, no markdown fences or explanation{lessons_text}{strategy_text}"""


SYSTEM_RESUME = "You are a professional resume writer. Output only valid LaTeX source code. Follow all generation rules exactly."
SYSTEM_COVER = "You are a professional cover letter writer. Output only valid LaTeX source code. Follow all generation rules exactly."


async def generate_resume(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> str:
    prompt = _resume_prompt(profile, job, lessons or [], strategy=strategy)
    response = await llm.complete(
        [Message(role="system", content=SYSTEM_RESUME), Message(role="user", content=prompt)],
        model=model,
    )
    return _clean_latex(response)


async def generate_cover_letter(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> str:
    prompt = _cover_letter_prompt(profile, job, lessons or [], strategy=strategy)
    response = await llm.complete(
        [Message(role="system", content=SYSTEM_COVER), Message(role="user", content=prompt)],
        model=model,
    )
    return _clean_latex(response)


async def stream_resume(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> AsyncIterator[str]:
    prompt = _resume_prompt(profile, job, lessons or [], strategy=strategy)
    async for chunk in llm.stream(
        [Message(role="system", content=SYSTEM_RESUME), Message(role="user", content=prompt)],
        model=model,
    ):
        yield chunk


async def stream_cover_letter(
    profile: Profile, job: dict, llm: LLMProvider,
    lessons: list[str] | None = None, model: str | None = None,
    strategy: dict | None = None,
) -> AsyncIterator[str]:
    prompt = _cover_letter_prompt(profile, job, lessons or [], strategy=strategy)
    async for chunk in llm.stream(
        [Message(role="system", content=SYSTEM_COVER), Message(role="user", content=prompt)],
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
