from __future__ import annotations

from fastapi import APIRouter, Request

from jobhunt.core.scanner import JobService
from jobhunt.core.scanner_service import ScannerService
from jobhunt.core.scoring_rules import ScoringRulesService
from jobhunt.llm import get_provider

router = APIRouter(tags=["scanner"])


def _job_svc(request: Request) -> JobService:
    return JobService(request.app.state.db)


def _rules_svc(request: Request) -> ScoringRulesService:
    return ScoringRulesService(request.app.state.db)


def _scanner_svc(request: Request) -> ScannerService:
    return ScannerService(request.app.state.db)


# --- Jobs ---

@router.get("/jobs")
def list_jobs(request: Request, status: str | None = None,
              sort_by: str = "fetched_at", limit: int = 100, offset: int = 0):
    svc = _job_svc(request)
    jobs = svc.list_jobs(status=status, sort_by=sort_by, limit=limit, offset=offset)
    for job in jobs:
        score = request.app.state.db.fetch_one(
            "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
            (job["id"],),
        )
        job["latest_score"] = score
    return {"jobs": jobs, "total": svc.count_jobs(status=status)}


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: int):
    svc = _job_svc(request)
    job = svc.get_job(job_id)
    if not job:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    score = request.app.state.db.fetch_one(
        "SELECT * FROM scores WHERE job_id = ? ORDER BY id DESC LIMIT 1",
        (job_id,),
    )
    job["latest_score"] = score
    return job


@router.put("/jobs/{job_id}/status")
def update_job_status(request: Request, job_id: int, body: dict):
    svc = _job_svc(request)
    svc.update_status(job_id, body["status"])
    return svc.get_job(job_id)


# --- Scanner ---

@router.post("/scanner/scan")
async def manual_scan(request: Request, body: dict):
    svc = _scanner_svc(request)
    try:
        llm = get_provider(request.app.state.config)
    except Exception:
        llm = None
    result = await svc.scan_manual(
        title=body["title"], company=body["company"],
        location=body.get("location", ""),
        jd_text=body["jd_text"], llm=llm,
    )
    return result


@router.post("/scanner/rescore/{job_id}")
async def rescore_job(request: Request, job_id: int):
    svc = _scanner_svc(request)
    llm = get_provider(request.app.state.config)
    result = await svc.rescore_job(job_id, llm)
    if result is None:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    return result


@router.get("/scanner/status")
def scanner_status(request: Request):
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        return scheduler.get_status()
    return {"enabled": False, "interval_hours": 24, "running": False, "next_run": None}


@router.put("/scanner/auto-scan")
def update_auto_scan(request: Request, body: dict):
    scheduler = getattr(request.app.state, "scheduler", None)
    if not scheduler:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={"error": "Scheduler not available"})
    if "enabled" in body:
        scheduler.set_enabled(body["enabled"])
    if "interval_hours" in body:
        scheduler.set_interval(body["interval_hours"])
    return scheduler.get_status()


# --- Scoring Rules ---

@router.get("/scoring-rules")
def list_rules(request: Request, type: str | None = None):
    svc = _rules_svc(request)
    svc.seed_builtins()
    return svc.list_rules(rule_type=type)


@router.post("/scoring-rules")
def create_rule(request: Request, body: dict):
    svc = _rules_svc(request)
    return svc.create_rule(body)


@router.put("/scoring-rules/{rule_id}")
def update_rule(request: Request, rule_id: int, body: dict):
    svc = _rules_svc(request)
    return svc.update_rule(rule_id, body)


@router.put("/scoring-rules/{rule_id}/toggle")
def toggle_rule(request: Request, rule_id: int, body: dict):
    svc = _rules_svc(request)
    svc.toggle_rule(rule_id, body.get("enabled", True))
    return svc.get_rule(rule_id)


@router.delete("/scoring-rules/{rule_id}")
def delete_rule(request: Request, rule_id: int):
    svc = _rules_svc(request)
    try:
        svc.delete_rule(rule_id)
        return {"ok": True}
    except ValueError as e:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=400, content={"error": str(e)})
