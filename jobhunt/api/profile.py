import json

from fastapi import APIRouter, Request, UploadFile, File

from jobhunt.core.apply import _clean_json
from jobhunt.core.profile import Profile, ProfileService
from jobhunt.llm import get_provider
from jobhunt.llm.base import Message

router = APIRouter(tags=["profile"])

VALID_INTERVIEW_PHASES = {
    "not_started", "macro", "deep_dive", "cross_validation", "direction", "complete",
}


def _get_service(request: Request) -> ProfileService:
    return ProfileService(request.app.state.db)


@router.get("")
def get_profile(request: Request):
    svc = _get_service(request)
    profile = svc.get()
    if profile is None:
        return None
    data = profile.model_dump()
    data["completeness_score"] = profile.completeness_score
    return data


@router.put("")
def save_profile(request: Request, body: dict):
    svc = _get_service(request)
    profile = Profile(**body)
    saved = svc.save(profile)
    data = saved.model_dump()
    data["completeness_score"] = saved.completeness_score
    return data


@router.get("/validate")
def validate_profile(request: Request):
    svc = _get_service(request)
    profile = svc.get()
    if profile is None:
        return {"errors": ["No profile found"]}
    errors = svc.validate(profile)
    return {"errors": errors, "completeness": profile.completeness_score}


@router.post("/import")
async def import_cv(request: Request, file: UploadFile = File(...)):
    svc = _get_service(request)
    config = request.app.state.config
    llm = get_provider(config)

    content = await file.read()
    text = content.decode("utf-8", errors="ignore")
    try:
        profile = await svc.import_cv(text, llm)
    except ValueError as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=422, content={"error": str(e)})
    saved = svc.save(profile)
    data = saved.model_dump()
    data["completeness_score"] = saved.completeness_score
    return data


@router.post("/chat")
async def profile_chat(request: Request, body: dict):
    config = request.app.state.config
    llm = get_provider(config)
    svc = _get_service(request)
    profile = svc.get()

    profile_context = json.dumps(profile.model_dump(), ensure_ascii=False) if profile else "{}"
    interview_phase = profile.narrative.interview_phase if profile else "not_started"

    user_messages = body.get("messages", [])
    if not user_messages and body.get("message"):
        user_messages = [{"role": "user", "content": body["message"]}]
    if not user_messages:
        user_messages = [{"role": "user", "content": "Please begin the interview with your first question."}]

    system_prompt = _build_interview_system_prompt(profile_context, interview_phase)

    messages = [Message(role="system", content=system_prompt)]
    for m in user_messages:
        messages.append(Message(role=m.get("role", "user"), content=m.get("content", "")))

    response = await llm.complete(messages)

    try:
        parsed = json.loads(_clean_json(response))
        reply = parsed.get("reply", response)
        profile_updates = parsed.get("profile_updates")
    except (json.JSONDecodeError, AttributeError):
        reply = response
        profile_updates = None

    if profile_updates and profile:
        _apply_profile_updates(svc, profile, profile_updates)

    return {"reply": reply, "profile_updates": profile_updates}


def _build_interview_system_prompt(profile_json: str, phase: str) -> str:
    phase_instructions = {
        "not_started": "Begin the guided interview. Ask about their current role, experience level, location, education, and career goals. Start with an open question about what they do.",
        "macro": "You are in the MACRO phase. Gather basics: role, experience level, location, education, career goals. Transition to deep_dive when basics fields are filled (name, location, years_exp, and at least one experience).",
        "deep_dive": "You are in the DEEP DIVE phase. For each experience, probe: skill depth, quantified outcomes, role boundaries, time decay, expandability, attribution accuracy, cross-experience consistency. Transition to cross_validation when all listed experiences have been probed.",
        "cross_validation": "You are in the CROSS VALIDATION phase. Audit global skill consistency, growth narrative, gap identification, over-claim detection. Transition to direction when no more contradictions are found.",
        "direction": "You are in the DIRECTION phase. Based on the validated profile, analyze career direction and output a career_direction summary. Transition to complete.",
        "complete": "Interview is complete. The user can ask for challenges to their claims, add new experiences, or refine existing data. Respond in free-form mode.",
    }

    return f"""You are a career profile interviewer conducting a structured guided interview.

Current interview phase: {phase}
Phase instructions: {phase_instructions.get(phase, phase_instructions["not_started"])}

Current profile data:
{profile_json}

RULES:
1. Ask pointed questions. Challenge vague claims. Demand specific numbers and outcomes.
2. If the user says "I led a team", ask: how many people, for how long, what was the outcome?
3. If a skill claim seems inflated, probe with a technical follow-up question.
4. After each exchange, extract any new structured data into profile_updates.

RESPOND WITH VALID JSON:
{{
  "reply": "Your next question or response to the user",
  "profile_updates": {{
    "basics": {{}},
    "experiences": [],
    "skills": [],
    "narrative": {{
      "interview_phase": "one of: not_started | macro | deep_dive | cross_validation | direction | complete",
      "career_story": "",
      "validated_claims": [],
      "skill_depths": {{}},
      "career_direction": ""
    }}
  }}
}}

Only include fields in profile_updates that have new or changed values. Set interview_phase to the next phase when transition criteria are met. Omit profile_updates entirely if nothing changed."""


def _apply_profile_updates(svc: "ProfileService", profile: "Profile", updates: dict):
    if "basics" in updates and updates["basics"]:
        profile.basics.update(updates["basics"])

    if "experiences" in updates and updates["experiences"]:
        from jobhunt.core.profile import Experience
        for new_exp in updates["experiences"]:
            profile.experiences.append(Experience(**new_exp))

    if "skills" in updates and updates["skills"]:
        from jobhunt.core.profile import Skill
        existing_names = {s.name.lower() for s in profile.skills}
        for new_skill in updates["skills"]:
            if new_skill.get("name", "").lower() not in existing_names:
                profile.skills.append(Skill(**new_skill))

    if "narrative" in updates and updates["narrative"]:
        from jobhunt.core.profile import Narrative
        narrative_data = profile.narrative.model_dump()
        for k, v in updates["narrative"].items():
            if k == "interview_phase" and v not in VALID_INTERVIEW_PHASES:
                continue
            if v is not None and v != "" and v != [] and v != {}:
                narrative_data[k] = v
        profile.narrative = Narrative(**narrative_data)

    svc.save(profile)
