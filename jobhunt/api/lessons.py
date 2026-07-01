from fastapi import APIRouter, Request

from jobhunt.core.lessons import LessonsService

router = APIRouter(prefix="/lessons", tags=["lessons"])


def _get_service(request: Request) -> LessonsService:
    return LessonsService(request.app.state.db)


@router.get("")
def list_lessons(request: Request, scope: str | None = None):
    svc = _get_service(request)
    return svc.list_lessons(scope=scope)


@router.post("")
def create_lesson(request: Request, body: dict):
    svc = _get_service(request)
    return svc.create_lesson(
        scope=body["scope"],
        rule=body["rule"],
        source=body.get("source", "user"),
    )


@router.put("/{lesson_id}/toggle")
def toggle_lesson(request: Request, lesson_id: int, body: dict):
    svc = _get_service(request)
    svc.toggle_lesson(lesson_id, body["enabled"])
    return {"ok": True}


@router.delete("/{lesson_id}")
def delete_lesson(request: Request, lesson_id: int):
    svc = _get_service(request)
    svc.delete_lesson(lesson_id)
    return {"ok": True}
