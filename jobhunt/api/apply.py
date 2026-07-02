from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from jobhunt.api.sse import sse_event
from jobhunt.core.apply import ApplicationService
from jobhunt.core.scanner import JobService
from jobhunt.core.profile import ProfileService
from jobhunt.core.generator import (
    generate_cover_letter, generate_resume,
    stream_cover_letter, stream_resume, _clean_latex,
)
from jobhunt.core.lessons import LessonsService
from jobhunt.api.errors import llm_not_configured
from jobhunt.llm import get_provider

router = APIRouter(prefix="/apply", tags=["apply"])


def _get_app_svc(request: Request) -> ApplicationService:
    return ApplicationService(request.app.state.db)


def _get_job_svc(request: Request) -> JobService:
    return JobService(request.app.state.db)


@router.get("/applications")
def list_applications(request: Request, job_id: int | None = None):
    svc = _get_app_svc(request)
    return svc.list_applications(job_id=job_id)


@router.post("/applications")
def create_application(request: Request, body: dict):
    svc = _get_app_svc(request)
    job_id = body.get("job_id")
    if not job_id:
        return JSONResponse(status_code=400, content={"error": "job_id required"})
    job_svc = _get_job_svc(request)
    job = job_svc.get_job(job_id)
    if not job:
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    app = svc.create_application(job_id)
    return app


@router.get("/applications/{app_id}")
def get_application(request: Request, app_id: int):
    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})
    docs = svc.list_documents(app_id)
    return {**app, "documents": docs}


@router.delete("/applications/{app_id}")
def delete_application(request: Request, app_id: int):
    svc = _get_app_svc(request)
    if not svc.get_application(app_id):
        return JSONResponse(status_code=404, content={"error": "Application not found"})
    svc.delete_application(app_id)
    return {"ok": True}


@router.put("/applications/{app_id}/status")
def update_app_status(request: Request, app_id: int, body: dict):
    svc = _get_app_svc(request)
    svc.update_status(app_id, body["status"])
    return {"ok": True}


@router.post("/applications/{app_id}/documents")
def save_document(request: Request, app_id: int, body: dict):
    svc = _get_app_svc(request)
    doc = svc.save_document(
        app_id,
        body["doc_type"],
        body["latex_source"],
        body.get("user_edits"),
    )
    return doc


@router.post("/applications/{app_id}/generate/{doc_type}")
async def generate_document(request: Request, app_id: int, doc_type: str, body: dict | None = None):
    if doc_type not in ("resume", "cover_letter"):
        return JSONResponse(status_code=400, content={"error": f"Invalid doc_type: {doc_type}"})

    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})

    job_svc = _get_job_svc(request)
    job = job_svc.get_job(app["job_id"])
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return llm_not_configured()

    lessons_svc = LessonsService(request.app.state.db)
    scope = doc_type if doc_type in ("resume", "cover_letter") else None
    lessons = lessons_svc.get_enabled_rules(scope=scope)

    strategy = svc.get_strategy(app_id)

    if body and body.get("stream"):
        streamer = stream_resume if doc_type == "resume" else stream_cover_letter

        async def _stream_generation():
            chunks: list[str] = []
            try:
                async for chunk in streamer(profile, job, llm, lessons=lessons, strategy=strategy):
                    chunks.append(chunk)
                    yield sse_event("delta", {"text": chunk})
                latex = _clean_latex("".join(chunks))
                doc = svc.save_document(app_id, doc_type, latex)
                yield sse_event("done", {"document": doc})
            except Exception as exc:
                yield sse_event("error", {"error": str(exc)})

        return StreamingResponse(_stream_generation(), media_type="text/event-stream")

    if doc_type == "resume":
        latex = await generate_resume(profile, job, llm, lessons=lessons, strategy=strategy)
    else:
        latex = await generate_cover_letter(profile, job, llm, lessons=lessons, strategy=strategy)

    doc = svc.save_document(app_id, doc_type, latex)
    return doc


@router.post("/applications/{app_id}/strategy")
async def generate_strategy(request: Request, app_id: int):
    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})

    job_svc = _get_job_svc(request)
    job = job_svc.get_job(app["job_id"])
    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return llm_not_configured()

    lessons = LessonsService(request.app.state.db).get_enabled_rules(scope="apply")
    strategy = await svc.generate_strategy(app_id, profile, job, llm, lessons=lessons)
    return strategy


@router.put("/applications/{app_id}/strategy")
def save_strategy(request: Request, app_id: int, body: dict):
    svc = _get_app_svc(request)
    svc.save_strategy(app_id, body)
    return {"ok": True}


@router.post("/applications/{app_id}/hr-review/{doc_id}")
async def hr_review(request: Request, app_id: int, doc_id: int):
    svc = _get_app_svc(request)
    app = svc.get_application(app_id)
    if not app:
        return JSONResponse(status_code=404, content={"error": "Application not found"})
    doc = svc.get_document(doc_id)
    if not doc or doc["application_id"] != app_id:
        return JSONResponse(status_code=404, content={"error": "Document not found for this application"})

    profile_svc = ProfileService(request.app.state.db)
    profile = profile_svc.get()

    if not profile:
        return JSONResponse(status_code=400, content={"error": "No profile found"})

    try:
        llm = get_provider(request.app.state.config)
    except ValueError:
        return llm_not_configured()

    lessons_svc = LessonsService(request.app.state.db)
    lessons = lessons_svc.get_enabled_rules()

    review = await svc.run_hr_review(doc_id, profile, lessons, llm)
    return review


@router.get("/applications/{app_id}/export/{doc_id}")
def export_pdf(request: Request, app_id: int, doc_id: int):
    from jobhunt.core.pdf_export import compile_latex, check_tex_installed

    if not check_tex_installed():
        return JSONResponse(status_code=400, content={
            "error": "TeX not installed. Install TeX Live or MiKTeX to export PDFs.",
            "tex_installed": False,
        })

    svc = _get_app_svc(request)
    doc = svc.get_document(doc_id)
    if not doc:
        return JSONResponse(status_code=404, content={"error": "Document not found"})

    config = request.app.state.config
    export_dir = config.data_dir / "exports" / str(app_id)
    pdf_path = compile_latex(doc["latex_source"], export_dir)

    if pdf_path:
        from fastapi.responses import FileResponse
        return FileResponse(pdf_path, media_type="application/pdf", filename=f"{doc['doc_type']}.pdf")
    return JSONResponse(status_code=500, content={"error": "PDF compilation failed"})
