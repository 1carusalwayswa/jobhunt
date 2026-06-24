import json

from fastapi import APIRouter, Request, UploadFile, File

from jobhunt.core.profile import Profile, ProfileService

router = APIRouter(tags=["profile"])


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
    from jobhunt.llm import get_provider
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
    from jobhunt.llm import get_provider
    from jobhunt.llm.base import Message

    config = request.app.state.config
    llm = get_provider(config)
    svc = _get_service(request)
    profile = svc.get()

    profile_context = json.dumps(profile.model_dump(), ensure_ascii=False) if profile else "{}"
    user_message = body.get("message", "")

    messages = [
        Message(
            role="system",
            content=(
                "You are a career profile assistant. The user is building their job application profile. "
                "Ask pointed questions to clarify vague skills, challenge unsubstantiated claims, "
                "and help them be precise. Current profile:\n" + profile_context
            ),
        ),
        Message(role="user", content=user_message),
    ]
    response = await llm.complete(messages)
    return {"response": response}
