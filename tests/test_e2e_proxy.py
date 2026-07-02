"""E2E test with Claude proxy (claude -p) as LLM backend.

Starts claude_proxy.py + jobhunt backend, runs the full API workflow
using real LLM calls through the local Claude CLI proxy.

Usage:
    pytest tests/test_e2e_proxy.py -v -s --timeout=120
"""
from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

PROJECT_ROOT = Path(__file__).parent.parent
PROXY_SCRIPT = PROJECT_ROOT / "scripts" / "claude_proxy.py"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for(url: str, timeout: float = 15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            httpx.get(url, timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


@pytest.fixture(scope="module")
def proxy_url():
    port = _free_port()
    proc = subprocess.Popen(
        [str(VENV_PYTHON), str(PROXY_SCRIPT), "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}"
    if not _wait_for(f"{url}/docs"):
        proc.kill()
        pytest.skip("Claude proxy failed to start (is 'claude' CLI installed?)")
    yield url
    proc.terminate()
    proc.wait(timeout=5)


@pytest.fixture(scope="module")
def backend(proxy_url, tmp_path_factory):
    from jobhunt.app import create_app
    from jobhunt.config import Config

    data_dir = tmp_path_factory.mktemp("jobhunt")
    config = Config(data_dir=data_dir)
    config.set("llm.provider", "claude")
    config.set("llm.api_key", "proxy")
    config.set("llm.claude_url", proxy_url)
    config.save()

    app = create_app(data_dir=data_dir)
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        yield client


class TestProxyWorkflow:
    """Full workflow using real Claude proxy."""

    def test_01_health(self, backend):
        r = backend.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_02_profile(self, backend):
        profile = {
            "basics": {
                "name": "Yang Li",
                "email": "yang.li@example.com",
                "location": "Stockholm",
                "work_permit": "EU citizen",
                "years_exp": 8,
            },
            "experiences": [{
                "company": "TechCorp",
                "role": "Senior Backend Engineer",
                "period": "2018-2025",
                "bullets": [
                    "Designed distributed microservices in Python/Go",
                    "Led migration from monolith to event-driven architecture",
                    "Reduced API latency by 40% through caching and query optimization",
                ],
                "skills_used": ["Python", "Go", "PostgreSQL", "Redis", "Kubernetes"],
            }],
            "skills": [
                {"name": "Python", "level": "experienced"},
                {"name": "Go", "level": "experienced"},
                {"name": "C++", "level": "working_knowledge"},
                {"name": "React", "level": "working_knowledge"},
                {"name": "Kubernetes", "level": "experienced"},
            ],
            "education": [
                {"institution": "KTH Royal Institute of Technology", "degree": "MSc Computer Science", "courses": ["Distributed Systems", "Machine Learning"]},
            ],
        }
        r = backend.put("/api/profile", json=profile)
        assert r.status_code == 200
        data = r.json()
        assert data["basics"]["name"] == "Yang Li"
        assert data["completeness_score"] == 83  # 5 of 6 parts; narrative interview not complete

    def test_03_scoring_rules(self, backend):
        r = backend.get("/api/scoring-rules")
        assert r.status_code == 200
        rules = r.json()
        assert len(rules) >= 4

    def test_04_scan_with_llm(self, backend):
        r = backend.post("/api/scanner/scan", json={
            "title": "Senior Python Backend Engineer",
            "company": "Spotify",
            "location": "Stockholm",
            "jd_text": (
                "We are looking for a Senior Backend Engineer to join our platform team. "
                "You will design and build scalable microservices using Python and Go. "
                "Requirements: 5+ years backend experience, strong Python skills, "
                "experience with distributed systems and Kubernetes. "
                "Nice to have: experience with event-driven architectures, Redis, PostgreSQL."
            ),
        })
        assert r.status_code == 200, f"Scan failed: {r.text}"
        result = r.json()
        job = result["job"]
        score = result["score"]
        assert job["title"] == "Senior Python Backend Engineer"
        assert score["score"] > 0, f"Expected positive score, got {score['score']}: {score['rationale']}"
        assert score["rationale"], "Expected non-empty rationale"
        print(f"\n  Score: {score['score']}/100")
        print(f"  Rationale: {score['rationale'][:200]}")
        self.__class__._job_id = job["id"]

    def test_05_job_detail(self, backend):
        job_id = getattr(self.__class__, "_job_id", None)
        if not job_id:
            pytest.skip("No job from scan")
        r = backend.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200
        assert r.json()["title"] == "Senior Python Backend Engineer"

    def test_06_create_application(self, backend):
        job_id = getattr(self.__class__, "_job_id", None)
        if not job_id:
            pytest.skip("No job from scan")
        r = backend.post("/api/apply/applications", json={"job_id": job_id})
        assert r.status_code == 200
        app_data = r.json()
        assert app_data["job_id"] == job_id
        self.__class__._app_id = app_data["id"]

    def test_07_generate_resume(self, backend):
        app_id = getattr(self.__class__, "_app_id", None)
        if not app_id:
            pytest.skip("No application")
        r = backend.post(f"/api/apply/applications/{app_id}/generate/resume")
        assert r.status_code == 200, f"Generate failed: {r.text}"
        doc = r.json()
        assert doc["doc_type"] == "resume"
        assert doc["latex_source"], "Expected non-empty LaTeX"
        assert "\\documentclass" in doc["latex_source"] or "documentclass" in doc["latex_source"].lower(), \
            f"Expected LaTeX content, got: {doc['latex_source'][:200]}"
        print(f"\n  Resume LaTeX: {len(doc['latex_source'])} chars")

    def test_08_generate_cover_letter(self, backend):
        app_id = getattr(self.__class__, "_app_id", None)
        if not app_id:
            pytest.skip("No application")
        r = backend.post(f"/api/apply/applications/{app_id}/generate/cover_letter")
        assert r.status_code == 200, f"Generate failed: {r.text}"
        doc = r.json()
        assert doc["doc_type"] == "cover_letter"
        assert doc["latex_source"], "Expected non-empty LaTeX"
        print(f"\n  Cover letter LaTeX: {len(doc['latex_source'])} chars")

    def test_09_application_detail(self, backend):
        app_id = getattr(self.__class__, "_app_id", None)
        if not app_id:
            pytest.skip("No application")
        r = backend.get(f"/api/apply/applications/{app_id}")
        assert r.status_code == 200
        data = r.json()
        assert len(data["documents"]) >= 2, f"Expected at least 2 documents, got {len(data['documents'])}"
