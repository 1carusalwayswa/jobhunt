from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from jobhunt.core.lessons import LessonsService

router = APIRouter(prefix="/lessons", tags=["lessons"])

VALID_SCOPES = {"apply", "resume", "cover_letter"}


def _get_service(request: Request) -> LessonsService:
    return LessonsService(request.app.state.db)


@router.get("")
def list_lessons(request: Request, scope: str | None = None):
    svc = _get_service(request)
    return svc.list_lessons(scope=scope)


@router.post("")
def create_lesson(request: Request, body: dict):
    rule = (body.get("rule") or "").strip()
    if not rule:
        return JSONResponse(status_code=400, content={"error": "rule is required"})
    scope = body.get("scope", "apply")
    if scope not in VALID_SCOPES:
        return JSONResponse(
            status_code=400,
            content={"error": f"scope must be one of: {', '.join(sorted(VALID_SCOPES))}"},
        )
    svc = _get_service(request)
    return svc.create_lesson(
        scope=scope,
        rule=rule,
        source=body.get("source", "user"),
    )


@router.put("/{lesson_id}/toggle")
def toggle_lesson(request: Request, lesson_id: int, body: dict | None = None):
    svc = _get_service(request)
    lesson = svc.get_lesson(lesson_id)
    if not lesson:
        return JSONResponse(status_code=404, content={"error": "Lesson not found"})
    if body and "enabled" in body:
        enabled = bool(body["enabled"])
    else:
        enabled = not lesson["enabled"]
    svc.toggle_lesson(lesson_id, enabled)
    return {"ok": True, "enabled": enabled}


@router.delete("/{lesson_id}")
def delete_lesson(request: Request, lesson_id: int):
    svc = _get_service(request)
    lesson = svc.get_lesson(lesson_id)
    if not lesson:
        return JSONResponse(status_code=404, content={"error": "Lesson not found"})
    if lesson["source"] == "builtin":
        return JSONResponse(
            status_code=400,
            content={"error": "Builtin lessons cannot be deleted; disable them instead"},
        )
    svc.delete_lesson(lesson_id)
    return {"ok": True}
