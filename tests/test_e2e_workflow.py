"""End-to-end API workflow test: Profile → Scanner → Apply.

Uses the mock LLM server to verify the full pipeline works
without real API keys.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.mock_llm_server import run_mock_server


@pytest.fixture(scope="module")
def mock_server():
    with run_mock_server() as url:
        yield url


@pytest.fixture
def app_client(tmp_path, mock_server):
    from jobhunt.app import create_app
    from jobhunt.config import Config

    config = Config(data_dir=tmp_path)
    config.set("llm.provider", "claude")
    config.set("llm.api_key", "test-key")
    config.set("llm.claude_url", mock_server)
    config.save()

    app = create_app(data_dir=tmp_path)
    with TestClient(app) as client:
        yield client


class TestFullWorkflow:
    def test_health(self, app_client):
        r = app_client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_profile_crud(self, app_client):
        r = app_client.get("/api/profile")
        assert r.status_code == 200

        profile = {
            "basics": {
                "name": "Test User",
                "email": "test@example.com",
                "location": "Stockholm",
                "work_permit": "EU citizen",
                "years_exp": 5,
            },
            "experiences": [
                {
                    "company": "TechCo",
                    "role": "Backend Developer",
                    "period": "2020-2024",
                    "bullets": ["Built REST APIs", "Managed databases"],
                    "skills_used": ["Python", "FastAPI", "PostgreSQL"],
                }
            ],
            "skills": [
                {"name": "Python", "level": "experienced"},
                {"name": "FastAPI", "level": "experienced"},
                {"name": "React", "level": "working_knowledge"},
            ],
            "education": [
                {"institution": "KTH", "degree": "MSc CS", "courses": ["Algorithms"]}
            ],
        }
        r = app_client.put("/api/profile", json=profile)
        assert r.status_code == 200
        data = r.json()
        assert data["id"] is not None
        assert data["basics"]["name"] == "Test User"
        assert data["completeness_score"] == 83  # 5 of 6 parts; narrative interview not complete

    def test_settings_crud(self, app_client):
        r = app_client.get("/api/settings")
        assert r.status_code == 200
        settings = r.json()
        assert "llm" in settings

        r = app_client.put("/api/settings", json={"llm": {"provider": "claude"}})
        assert r.status_code == 200

    def test_scoring_rules(self, app_client):
        r = app_client.get("/api/scoring-rules")
        assert r.status_code == 200
        rules = r.json()
        assert len(rules) > 0
        gate_rules = [r for r in rules if r["type"] == "gate"]
        assert len(gate_rules) > 0

    def test_scanner_manual_scan(self, app_client):
        app_client.put("/api/profile", json={
            "basics": {"name": "Test", "email": "t@t.com", "location": "Stockholm", "work_permit": "EU", "years_exp": 5},
            "experiences": [{"company": "X", "role": "Dev", "period": "2020-2024", "bullets": ["Did stuff"], "skills_used": ["Python"]}],
            "skills": [{"name": "Python", "level": "experienced"}],
            "education": [],
        })

        r = app_client.post("/api/scanner/scan", json={
            "title": "Python Developer",
            "company": "TestCorp",
            "location": "Stockholm",
            "jd_text": "We are looking for a Python developer with experience in FastAPI and REST APIs. Must have 3+ years of experience.",
            "source": "manual",
            "source_url": "https://example.com/job/1",
        })
        assert r.status_code == 200
        result = r.json()
        assert result["job"]["id"] is not None
        assert result["job"]["title"] == "Python Developer"

        r = app_client.get("/api/jobs")
        assert r.status_code == 200
        jobs = r.json()
        assert len(jobs) >= 1

    def test_job_status_update(self, app_client):
        app_client.put("/api/profile", json={
            "basics": {"name": "Test", "email": "t@t.com"},
            "experiences": [], "skills": [], "education": [],
        })
        r = app_client.post("/api/scanner/scan", json={
            "title": "Test Job", "company": "Co", "jd_text": "A test job.",
            "source": "manual",
        })
        job_id = r.json()["job"]["id"]

        r = app_client.put(f"/api/jobs/{job_id}/status", json={"status": "shortlisted"})
        assert r.status_code == 200

        r = app_client.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200
        assert r.json()["status"] == "shortlisted"

    def test_apply_workflow(self, app_client):
        app_client.put("/api/profile", json={
            "basics": {"name": "Test User", "email": "t@t.com", "location": "Stockholm", "work_permit": "EU", "years_exp": 5},
            "experiences": [{"company": "X", "role": "Dev", "period": "2020-2024", "bullets": ["Built APIs"], "skills_used": ["Python"]}],
            "skills": [{"name": "Python", "level": "experienced"}],
            "education": [],
        })
        r = app_client.post("/api/scanner/scan", json={
            "title": "Senior Python Dev", "company": "BigCo",
            "jd_text": "Senior Python developer needed.", "source": "manual",
        })
        job_id = r.json()["job"]["id"]

        r = app_client.post("/api/apply/applications", json={"job_id": job_id})
        assert r.status_code == 200
        app_data = r.json()
        app_id = app_data["id"]
        assert app_data["job_id"] == job_id

        r = app_client.get(f"/api/apply/applications/{app_id}")
        assert r.status_code == 200
        assert r.json()["id"] == app_id

        r = app_client.get("/api/apply/applications")
        assert r.status_code == 200
        assert len(r.json()) >= 1

    def test_auto_scan_status(self, app_client):
        r = app_client.get("/api/scanner/status")
        assert r.status_code == 200
        status = r.json()
        assert "enabled" in status
