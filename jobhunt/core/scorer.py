from __future__ import annotations

import json

from jobhunt.core.profile import Profile
from jobhunt.llm.base import LLMProvider, Message


def build_scoring_prompt(job: dict, profile: Profile, rules: list[dict], calibrations: list[dict] | None = None, lanes: list[str] | None = None) -> str:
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

    gates_text = ""
    gated_by = job.get("gated_by")
    maybe_applied = job.get("maybe_applied")
    if gated_by:
        gates_text += f"\n- GATE FLAGS from deterministic pre-screening: {gated_by}"
    if maybe_applied:
        gates_text += f"\n- MAYBE_APPLIED signal: candidate may have already applied to this job — treat as informational only, do not adjust score"
    if not gates_text:
        gates_text = "\nNo gate flags."

    lanes_text = ""
    if lanes:
        lanes_text = "\nValid lane names: " + ", ".join(lanes)
    else:
        lanes_text = "\nNo lanes configured — use empty string for lane."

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

## Gate Flags
{gates_text}

## Scoring Rules
Apply these rules when determining the score:{rules_text}
{calibration_text}
## Pre-Scoring Checklist
Work through each item before assigning a score:
1. Is the company a staffing/consulting intermediary or mass-posting recruiter? → cap ≤58
2. Does the JD require tool stacks or technologies the profile completely lacks? → check profile gap gate flags and cap ≤55 if core stack is missing
3. Does the JD require deep implementation expertise the profile only touches superficially? → cap ≤55
4. Is the JD title Senior/Staff/Lead/Principal, or does the JD expect lead-level ownership? → cap ≤50
5. Is the JD entirely or predominantly in Swedish with no English? → deduct ~10 points
6. Are there gate flags from deterministic pre-screening above? → respect their caps as hard ceilings

## Gap Cap Table (hit = hard ceiling; take the lowest applicable cap)
| Gap condition | Score cap |
|---|---|
| Senior / lead / principal / staff level requirement | ≤50 |
| Profile gap gate triggered (from gate flags) | ≤ cap from gate flag |
| Missing JD's must-have core stack | ≤55 |
| Staffing agency / mass-posted consulting intermediary | ≤58 |

## Evidence-Level Verification
Distinguish carefully: "used it / ran on it" is NOT the same as "built / debugged it". Application-layer usage is NOT implementation depth. Only count skills as matched when the profile demonstrates the depth the JD requires.

## Tier Anchors
- 80–90: Level fit + core stack coverage + direct lane match + differentiating signal. Missing any ONE of these → score <80.
- 70–79: In-lane, good core stack coverage, slight level mismatch OR average differentiation.
- 60–69: In-lane but with material gaps in stack or seniority.
- <60: Multiple gaps, staffing intermediary, or core stack fundamentally mismatched.

## Lane Assignment
{lanes_text}
Assign the single best-matching lane, or empty string if none fits.

## Instructions
Return a JSON object with exactly these keys:
- "score": integer 0-100
- "lane": string — one of the valid lane names above, or empty string
- "reason": string — one sentence that names both the main hits AND the main gaps
- "matched_skills": array of strings (candidate skills that match the job)

Return ONLY the JSON object, no markdown fences or extra text."""


async def score_job(
    job: dict, profile: Profile, rules: list[dict], llm: LLMProvider,
    model: str | None = None, calibrations: list[dict] | None = None,
    lanes: list[str] | None = None,
) -> dict:
    prompt = build_scoring_prompt(job, profile, rules, calibrations, lanes)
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
            "lane": str(data.get("lane", "")),
            "reason": str(data.get("reason", "")),
            "rationale": str(data.get("reason", data.get("rationale", ""))),
            "matched_skills": list(data.get("matched_skills", [])),
        }
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        return {
            "score": 0,
            "lane": "",
            "reason": f"Scoring failed: {e}",
            "rationale": f"Scoring failed: {e}",
            "matched_skills": [],
        }
