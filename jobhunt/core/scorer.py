from __future__ import annotations

import json

from jobhunt.core.profile import Profile
from jobhunt.llm.base import LLMProvider, Message


def build_scoring_prompt(job: dict, profile: Profile, rules: list[dict], calibrations: list[dict] | None = None) -> str:
    skills_text = ", ".join(
        f"{s.name} ({s.level})" for s in profile.skills
    ) if profile.skills else "No skills listed"

    exp_text = "\n".join(
        f"- {e.role} at {e.company} ({e.period}): {'; '.join(e.bullets)}"
        for e in profile.experiences
    ) if profile.experiences else "No experience listed"

    years = profile.basics.get("years_exp", "unknown")

    rules_text = ""
    for rule in rules:
        if not rule.get("enabled", 1):
            continue
        config = rule.get("config", "{}")
        if isinstance(config, str):
            config = json.loads(config)
        rtype = rule["type"]
        name = rule["name"]
        if rtype == "cap":
            condition = config.get("condition_prompt", "")
            max_score = config.get("max_score", 100)
            rules_text += f"\n- CAP RULE '{name}': If {condition}, cap score at {max_score}"
        elif rtype == "tier":
            condition = config.get("condition_prompt", "")
            boost = config.get("boost", 0)
            rules_text += f"\n- TIER RULE '{name}': If {condition}, add {boost} points"

    if not rules_text:
        rules_text = "\nNo special scoring rules."

    calibration_text = ""
    if calibrations:
        calibration_text = "\n\n## Calibration Reference (past scoring corrections)\n"
        for cal in calibrations[:5]:
            calibration_text += (
                f"- Job #{cal.get('job_id', '?')}: original score was corrected to {cal['user_score']}"
                f"{' — ' + cal['feedback'] if cal.get('feedback') else ''}\n"
            )

    return f"""Score how well this candidate matches this job posting.

## Candidate Profile
- Years of experience: {years}
- Skills: {skills_text}
- Experience:
{exp_text}

## Job Posting
- Title: {job.get('title', '')}
- Company: {job.get('company', '')}
- Location: {job.get('location', '')}
- Description: {job.get('jd_text', '')}

## Scoring Rules
Apply these rules when determining the score:{rules_text}
{calibration_text}
## Instructions
Return a JSON object with exactly these keys:
- "score": integer 0-100 (how well the candidate matches)
- "rationale": string (2-3 sentence explanation of the score)
- "matched_skills": array of strings (candidate skills that match the job)

Return ONLY the JSON object, no markdown fences or extra text."""


async def score_job(
    job: dict, profile: Profile, rules: list[dict], llm: LLMProvider,
    model: str | None = None, calibrations: list[dict] | None = None,
) -> dict:
    prompt = build_scoring_prompt(job, profile, rules, calibrations)
    try:
        response = await llm.complete(
            [
                Message(role="system", content="You are a job matching scorer. Output only valid JSON."),
                Message(role="user", content=prompt),
            ],
            model=model,
        )
        cleaned = response.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()
        data = json.loads(cleaned)
        return {
            "score": int(data.get("score", 0)),
            "rationale": str(data.get("rationale", "")),
            "matched_skills": list(data.get("matched_skills", [])),
        }
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        return {
            "score": 0,
            "rationale": f"Scoring failed: {e}",
            "matched_skills": [],
        }
