import json

from fastapi import APIRouter, Request, UploadFile, File
from fastapi.responses import StreamingResponse

from jobhunt.api.sse import sse_event
from jobhunt.core.apply import _clean_json
from jobhunt.core.profile import Profile, ProfileService
from jobhunt.api.errors import llm_not_configured
from jobhunt.llm import get_provider
from jobhunt.llm.base import Message

router = APIRouter(tags=["profile"])

VALID_INTERVIEW_PHASES = {
    "not_started", "macro", "deep_dive", "cross_validation", "direction", "complete",
}

PROFILE_UPDATES_DELIMITER = "<<<PROFILE_UPDATES>>>"


def _parse_interview_response(text: str) -> tuple[str, dict | None]:
    """Split an interview LLM response into (reply, profile_updates).

    Primary format: reply text, a delimiter line, then a JSON object (or NONE).
    Fallback: the legacy single-JSON-object format, fence-tolerant.
    """
    if PROFILE_UPDATES_DELIMITER in text:
        head, tail = text.split(PROFILE_UPDATES_DELIMITER, 1)
        reply = head.strip()
        tail = _clean_json(tail.strip())
        if tail and tail.upper() != "NONE":
            try:
                updates = json.loads(tail)
                if isinstance(updates, dict):
                    return reply, updates
            except json.JSONDecodeError:
                pass
        return reply, None
    stripped = _strip_partial_delimiter(text)
    if stripped != text:
        text = stripped.rstrip()
    try:
        parsed = json.loads(_clean_json(text))
        if isinstance(parsed, dict) and "reply" in parsed:
            return parsed.get("reply", ""), parsed.get("profile_updates")
    except json.JSONDecodeError:
        pass
    return text, None


def _strip_partial_delimiter(text: str) -> str:
    """Drop a truncated PROFILE_UPDATES_DELIMITER prefix from the end of text."""
    max_len = min(len(text), len(PROFILE_UPDATES_DELIMITER) - 1)
    for i in range(max_len, 0, -1):
        if text.endswith(PROFILE_UPDATES_DELIMITER[:i]):
            return text[:-i]
    return text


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
    try:
        llm = get_provider(config)
    except ValueError:
        return llm_not_configured()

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
    try:
        llm = get_provider(config)
    except ValueError:
        return llm_not_configured()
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

    if body.get("stream"):
        return StreamingResponse(
            _stream_chat(llm, messages, svc, profile),
            media_type="text/event-stream",
        )

    response = await llm.complete(messages)
    reply, profile_updates = _parse_interview_response(response)

    if profile_updates and profile:
        _apply_profile_updates(svc, profile, profile_updates)

    return {"reply": reply, "profile_updates": profile_updates}


async def _stream_chat(llm, messages, svc, profile):
    tail_guard = len(PROFILE_UPDATES_DELIMITER) - 1
    buffer = ""
    full: list[str] = []
    delimiter_hit = False
    try:
        async for chunk in llm.stream(messages):
            full.append(chunk)
            if delimiter_hit:
                continue
            buffer += chunk
            idx = buffer.find(PROFILE_UPDATES_DELIMITER)
            if idx != -1:
                if buffer[:idx]:
                    yield sse_event("delta", {"text": buffer[:idx]})
                delimiter_hit = True
                buffer = ""
            elif len(buffer) > tail_guard:
                yield sse_event("delta", {"text": buffer[:-tail_guard]})
                buffer = buffer[-tail_guard:]
        if not delimiter_hit and buffer:
            residual = _strip_partial_delimiter(buffer)
            if residual:
                yield sse_event("delta", {"text": residual})
        reply, profile_updates = _parse_interview_response("".join(full))
        if profile_updates and profile:
            _apply_profile_updates(svc, profile, profile_updates)
        yield sse_event("done", {"reply": reply, "profile_updates": profile_updates})
    except Exception as exc:
        yield sse_event("error", {"error": str(exc)})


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

RESPONSE FORMAT — follow exactly:
1. Write your reply to the user as plain text. This text is streamed to them live.
2. Then a line containing exactly: {PROFILE_UPDATES_DELIMITER}
3. Then a single JSON object with any new or changed profile data, or the word NONE if nothing changed.

Example:
How many people were on the team you led, and for how long?
{PROFILE_UPDATES_DELIMITER}
{{"basics": {{}}, "experiences": [], "skills": [], "narrative": {{"interview_phase": "macro"}}}}

The JSON object may contain: basics (object), experiences (array), skills (array),
narrative (object with career_story, validated_claims, skill_depths, career_direction, interview_phase).
interview_phase must be one of: not_started | macro | deep_dive | cross_validation | direction | complete.
Set interview_phase to the next phase when transition criteria are met.
Only include fields that have new or changed values."""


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
