"""Full system smoke test — exercises every API endpoint and user workflow.

Goal: find ALL broken paths in one run, not discover them one at a time.
No mocking, no LLM calls. Tests only structural correctness.
"""
from __future__ import annotations

import io
import json

import pytest
from fastapi.testclient import TestClient

from jobhunt.app import create_app


@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _gate_rules():
    from jobhunt.core.scoring_rules import BUILTIN_RULES
    return [
        {"name": r["name"], "type": "gate", "enabled": 1,
         "sort_order": r["sort_order"], "config": r["config"]}
        for r in BUILTIN_RULES if r["type"] == "gate"
    ]


# ===================================================================
# 1. Health & Settings
# ===================================================================

class TestHealth:
    def test_health(self, client):
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


class TestSettings:
    def test_get_settings(self, client):
        r = client.get("/api/settings")
        assert r.status_code == 200
        data = r.json()
        assert "llm" in data
        assert "server" in data
        assert "scanner" in data

    def test_update_settings(self, client):
        r = client.put("/api/settings", json={"server": {"port": 9999}})
        assert r.status_code == 200
        r = client.get("/api/settings")
        assert r.json()["server"]["port"] == 9999

    def test_test_connection_no_llm(self, client):
        r = client.post("/api/settings/test-connection")
        # Expect error since no LLM is configured in test
        assert r.status_code in (200, 500)


# ===================================================================
# 2. Profile — full CRUD + validate
# ===================================================================

class TestProfile:
    PROFILE = {
        "basics": {"name": "Test User", "email": "test@test.com", "years_exp": 5},
        "skills": [{"name": "Python", "level": "expert"}, {"name": "React", "level": "intermediate"}],
        "experiences": [{"role": "Dev", "company": "Acme", "period": "2020-2024", "bullets": ["Built APIs"]}],
        "education": [],
        "languages": [],
    }

    def test_get_empty_profile(self, client):
        r = client.get("/api/profile")
        assert r.status_code == 200
        # Empty profile should return None or empty
        assert r.json() is None or isinstance(r.json(), dict)

    def test_save_and_get_profile(self, client):
        r = client.put("/api/profile", json=self.PROFILE)
        assert r.status_code == 200, f"Save failed: {r.text}"
        data = r.json()
        assert data["basics"]["name"] == "Test User"
        assert "completeness_score" in data

        r = client.get("/api/profile")
        assert r.status_code == 200
        assert r.json()["basics"]["name"] == "Test User"

    def test_validate_empty_profile(self, client):
        r = client.get("/api/profile/validate")
        assert r.status_code == 200
        data = r.json()
        assert "errors" in data

    def test_validate_filled_profile(self, client):
        client.put("/api/profile", json=self.PROFILE)
        r = client.get("/api/profile/validate")
        assert r.status_code == 200
        data = r.json()
        assert "errors" in data
        assert "completeness" in data

    def test_import_requires_file(self, client):
        r = client.post("/api/profile/import")
        assert r.status_code == 422

    def test_import_with_file(self, client):
        r = client.post(
            "/api/profile/import",
            files={"file": ("cv.txt", io.BytesIO(b"John Doe\nPython Dev"), "text/plain")},
        )
        # 500 is acceptable (no LLM), 200 or 422 also fine
        assert r.status_code != 404, "Route not found"
        assert r.status_code != 405, "Wrong method"

    def test_chat_no_llm(self, client):
        r = client.post("/api/profile/chat", json={"message": "help me"})
        assert r.status_code != 404, "Route not found"
        # 500 acceptable (no LLM)


# ===================================================================
# 3. Scanner — Jobs CRUD
# ===================================================================

class TestJobs:
    def test_list_jobs_empty(self, client):
        r = client.get("/api/jobs")
        assert r.status_code == 200
        data = r.json()
        assert "jobs" in data
        assert "total" in data
        assert data["total"] == 0

    def test_list_jobs_with_filter(self, client):
        r = client.get("/api/jobs?status=new")
        assert r.status_code == 200
        assert "jobs" in r.json()

    def test_get_job_not_found(self, client):
        r = client.get("/api/jobs/99999")
        assert r.status_code == 404

    def test_manual_scan_creates_job(self, client):
        r = client.post("/api/scanner/scan", json={
            "title": "Test Dev",
            "company": "TestCo",
            "location": "Stockholm",
            "jd_text": "Python developer needed. React experience is a plus.",
        })
        assert r.status_code == 200, f"Scan failed: {r.text}"
        data = r.json()
        assert "job" in data
        assert "score" in data
        job_id = data["job"]["id"]

        # Verify job exists
        r = client.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200
        assert r.json()["title"] == "Test Dev"
        assert "latest_score" in r.json()

    def test_update_job_status(self, client):
        r = client.post("/api/scanner/scan", json={
            "title": "Dev", "company": "Co", "jd_text": "stuff",
        })
        job_id = r.json()["job"]["id"]

        for status in ["shortlisted", "applied", "ignored"]:
            r = client.put(f"/api/jobs/{job_id}/status", json={"status": status})
            assert r.status_code == 200, f"Status update to {status} failed: {r.text}"

    def test_list_jobs_returns_scores(self, client):
        client.post("/api/scanner/scan", json={
            "title": "Dev", "company": "Co", "jd_text": "Python",
        })
        r = client.get("/api/jobs")
        jobs = r.json()["jobs"]
        assert len(jobs) > 0
        # Every job should have latest_score key
        for j in jobs:
            assert "latest_score" in j, f"Job {j['id']} missing latest_score"


# ===================================================================
# 4. Scanner — Status & Auto-scan
# ===================================================================

class TestScannerStatus:
    def test_get_status(self, client):
        r = client.get("/api/scanner/status")
        assert r.status_code == 200
        data = r.json()
        assert "enabled" in data
        assert "interval_hours" in data

    def test_toggle_auto_scan(self, client):
        r = client.put("/api/scanner/auto-scan", json={"enabled": True})
        assert r.status_code == 200
        assert r.json()["enabled"] is True

        r = client.put("/api/scanner/auto-scan", json={"enabled": False})
        assert r.status_code == 200
        assert r.json()["enabled"] is False

    def test_update_interval(self, client):
        r = client.put("/api/scanner/auto-scan", json={"interval_hours": 12})
        assert r.status_code == 200
        assert r.json()["interval_hours"] == 12


# ===================================================================
# 5. Scanner — Fetch (no external calls, just structural)
# ===================================================================

class TestFetch:
    def test_fetch_no_lanes(self, client):
        r = client.post("/api/scanner/fetch")
        assert r.status_code == 200, f"Fetch failed: {r.text}"
        data = r.json()
        assert "fetched" in data
        assert "new" in data
        assert data["fetched"] == 0  # no lanes = no fetch

    def test_fetch_with_lane(self, client):
        client.post("/api/search-lanes", json={
            "name": "test-lane",
            "keywords": ["python", "test"],
        })
        # Fetch will try JobTech API (may timeout in test, that's ok)
        r = client.post("/api/scanner/fetch")
        # Should not crash
        assert r.status_code in (200, 500), f"Unexpected status: {r.status_code}, body: {r.text}"


# ===================================================================
# 6. Rescore
# ===================================================================

class TestRescore:
    def test_rescore_not_found(self, client):
        r = client.post("/api/scanner/rescore/99999")
        # Should return 404 or 400 (no LLM configured), not crash
        assert r.status_code in (404, 400), f"Unexpected: {r.status_code}"

    def test_rescore_unscored_empty(self, client):
        r = client.post("/api/scanner/rescore-unscored")
        assert r.status_code in (200, 400), f"Unexpected: {r.status_code}"
        if r.status_code == 200:
            assert r.json()["rescored"] == 0


class TestCleanup:
    def test_cleanup_empty(self, client):
        r = client.post("/api/scanner/cleanup", json={"threshold": 40})
        assert r.status_code == 200
        data = r.json()
        assert data["ignored"] == 0
        assert data["gated"] == 0
        assert data["low_score"] == 0

    def test_cleanup_ignores_gated(self, client):
        from jobhunt.core.scanner import JobService
        db = client.app.state.db
        svc = JobService(db)
        job = svc.create_job({"title": "Dev", "company": "Co", "source": "test", "jd_text": "x"})
        db.execute(
            "INSERT INTO scores (job_id, score, rationale, gated_by) VALUES (?, ?, ?, ?)",
            (job["id"], 8, "gated", "swedish_hard_requirement"),
        )

        r = client.post("/api/scanner/cleanup", json={"threshold": 40})
        assert r.status_code == 200
        assert r.json()["gated"] == 1
        assert r.json()["ignored"] >= 1

        updated = svc.get_job(job["id"])
        assert updated["status"] == "ignored"

    def test_cleanup_ignores_low_score(self, client):
        from jobhunt.core.scanner import JobService
        db = client.app.state.db
        svc = JobService(db)
        job = svc.create_job({"title": "Dev", "company": "Co", "source": "test", "jd_text": "x"})
        db.execute(
            "INSERT INTO scores (job_id, score, rationale) VALUES (?, ?, ?)",
            (job["id"], 25, "low match"),
        )

        r = client.post("/api/scanner/cleanup", json={"threshold": 40})
        assert r.status_code == 200
        assert r.json()["low_score"] >= 1

        updated = svc.get_job(job["id"])
        assert updated["status"] == "ignored"

    def test_cleanup_keeps_good_scores(self, client):
        from jobhunt.core.scanner import JobService
        db = client.app.state.db
        svc = JobService(db)
        job = svc.create_job({"title": "Dev", "company": "Co", "source": "test", "jd_text": "x"})
        db.execute(
            "INSERT INTO scores (job_id, score, rationale) VALUES (?, ?, ?)",
            (job["id"], 75, "good match"),
        )

        r = client.post("/api/scanner/cleanup", json={"threshold": 40})
        assert r.status_code == 200

        updated = svc.get_job(job["id"])
        assert updated["status"] == "new"

    def test_cleanup_custom_threshold(self, client):
        from jobhunt.core.scanner import JobService
        db = client.app.state.db
        svc = JobService(db)
        job = svc.create_job({"title": "Dev", "company": "Co", "source": "test", "jd_text": "x"})
        db.execute(
            "INSERT INTO scores (job_id, score, rationale) VALUES (?, ?, ?)",
            (job["id"], 55, "mid match"),
        )

        r = client.post("/api/scanner/cleanup", json={"threshold": 60})
        assert r.status_code == 200
        updated = svc.get_job(job["id"])
        assert updated["status"] == "ignored"


# ===================================================================
# 7. Search Config
# ===================================================================

class TestSearchConfig:
    def test_get_config(self, client):
        r = client.get("/api/search-config")
        assert r.status_code == 200
        data = r.json()
        assert "occupation_field" in data
        assert "fetch_limit" in data

    def test_update_config(self, client):
        r = client.put("/api/search-config", json={"fetch_limit": 50})
        assert r.status_code == 200
        r = client.get("/api/search-config")
        assert r.json()["fetch_limit"] == 50

    def test_update_config_municipality(self, client):
        r = client.put("/api/search-config", json={
            "municipality_ids": ["0180", "1480"],
        })
        assert r.status_code == 200, f"Failed: {r.text}"


# ===================================================================
# 8. Search Lanes CRUD
# ===================================================================

class TestSearchLanes:
    def test_list_empty(self, client):
        r = client.get("/api/search-lanes")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_create_lane(self, client):
        r = client.post("/api/search-lanes", json={
            "name": "backend",
            "keywords": ["python", "fastapi"],
            "threshold": 65,
        })
        assert r.status_code == 200, f"Create failed: {r.text}"
        data = r.json()
        assert data["name"] == "backend"
        assert data["threshold"] == 65
        keywords = json.loads(data["keywords"]) if isinstance(data["keywords"], str) else data["keywords"]
        assert "python" in keywords

    def test_update_lane(self, client):
        r = client.post("/api/search-lanes", json={"name": "be", "keywords": ["py"]})
        lane_id = r.json()["id"]
        r = client.put(f"/api/search-lanes/{lane_id}", json={"name": "be-updated"})
        assert r.status_code == 200
        assert r.json()["name"] == "be-updated"

    def test_delete_lane(self, client):
        r = client.post("/api/search-lanes", json={"name": "del-me", "keywords": ["x"]})
        lane_id = r.json()["id"]
        r = client.delete(f"/api/search-lanes/{lane_id}")
        assert r.status_code == 200

    def test_toggle_lane(self, client):
        r = client.post("/api/search-lanes", json={"name": "toggle-me", "keywords": ["x"]})
        lane_id = r.json()["id"]
        r = client.put(f"/api/search-lanes/{lane_id}", json={"enabled": 0})
        assert r.status_code == 200
        assert r.json()["enabled"] == 0

    def test_suggest_no_profile(self, client):
        r = client.post("/api/search-lanes/suggest")
        assert r.status_code == 400

    def test_update_nonexistent(self, client):
        r = client.put("/api/search-lanes/99999", json={"name": "nope"})
        assert r.status_code == 404


# ===================================================================
# 9. Target Companies CRUD
# ===================================================================

class TestTargetCompanies:
    def test_list_empty(self, client):
        r = client.get("/api/target-companies")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_create_company(self, client):
        r = client.post("/api/target-companies", json={
            "name": "Spotify",
            "careers_url": "https://lifeatspotify.com/jobs",
        })
        assert r.status_code == 200, f"Create failed: {r.text}"
        data = r.json()
        assert data["name"] == "Spotify"
        assert "platform" in data

    def test_update_company(self, client):
        r = client.post("/api/target-companies", json={
            "name": "Co", "careers_url": "https://example.com/jobs",
        })
        co_id = r.json()["id"]
        r = client.put(f"/api/target-companies/{co_id}", json={"name": "Updated Co"})
        assert r.status_code == 200
        assert r.json()["name"] == "Updated Co"

    def test_delete_company(self, client):
        r = client.post("/api/target-companies", json={
            "name": "Del", "careers_url": "https://example.com",
        })
        co_id = r.json()["id"]
        r = client.delete(f"/api/target-companies/{co_id}")
        assert r.status_code == 200

    def test_toggle_company(self, client):
        r = client.post("/api/target-companies", json={
            "name": "Toggle", "careers_url": "https://example.com",
        })
        co_id = r.json()["id"]
        r = client.put(f"/api/target-companies/{co_id}", json={"enabled": 0})
        assert r.status_code == 200
        assert r.json()["enabled"] == 0

    def test_update_nonexistent(self, client):
        r = client.put("/api/target-companies/99999", json={"name": "nope"})
        assert r.status_code == 404


# ===================================================================
# 10. Scoring Rules CRUD
# ===================================================================

class TestScoringRules:
    def test_list_rules(self, client):
        r = client.get("/api/scoring-rules")
        assert r.status_code == 200
        rules = r.json()
        assert isinstance(rules, list)
        # Should have builtins after seeding
        assert len(rules) > 0, "No builtin rules seeded"

    def test_list_by_type(self, client):
        r = client.get("/api/scoring-rules?type=gate")
        assert r.status_code == 200

    def test_create_rule(self, client):
        r = client.post("/api/scoring-rules", json={
            "type": "cap",
            "name": "test_rule",
            "description": "test",
            "config": json.dumps({"condition_prompt": "if test", "max_score": 50}),
        })
        assert r.status_code == 200, f"Create failed: {r.text}"
        assert r.json()["name"] == "test_rule"

    def test_update_rule(self, client):
        r = client.post("/api/scoring-rules", json={
            "type": "cap", "name": "upd", "config": "{}",
        })
        rule_id = r.json()["id"]
        r = client.put(f"/api/scoring-rules/{rule_id}", json={"description": "updated"})
        assert r.status_code == 200

    def test_toggle_rule(self, client):
        r = client.post("/api/scoring-rules", json={
            "type": "cap", "name": "tog", "config": "{}",
        })
        rule_id = r.json()["id"]
        r = client.put(f"/api/scoring-rules/{rule_id}/toggle", json={"enabled": False})
        assert r.status_code == 200
        assert r.json()["enabled"] == 0

    def test_delete_rule(self, client):
        r = client.post("/api/scoring-rules", json={
            "type": "cap", "name": "del", "config": "{}",
        })
        rule_id = r.json()["id"]
        r = client.delete(f"/api/scoring-rules/{rule_id}")
        assert r.status_code == 200

    def test_cannot_delete_builtin(self, client):
        r = client.get("/api/scoring-rules")
        builtins = [rule for rule in r.json() if rule.get("is_builtin")]
        if builtins:
            r = client.delete(f"/api/scoring-rules/{builtins[0]['id']}")
            assert r.status_code == 400


# ===================================================================
# 11. Apply — full lifecycle
# ===================================================================

class TestApply:
    def _create_job(self, client):
        r = client.post("/api/scanner/scan", json={
            "title": "Dev", "company": "Co", "jd_text": "Python dev",
        })
        return r.json()["job"]["id"]

    def test_list_empty(self, client):
        r = client.get("/api/apply/applications")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_create_application(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        assert r.status_code == 200, f"Create failed: {r.text}"
        data = r.json()
        assert data["status"] == "draft"
        assert data["job_id"] == job_id

    def test_create_no_job_id(self, client):
        r = client.post("/api/apply/applications", json={})
        assert r.status_code == 400

    def test_create_bad_job_id(self, client):
        r = client.post("/api/apply/applications", json={"job_id": 99999})
        assert r.status_code == 404

    def test_get_application(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = r.json()["id"]

        r = client.get(f"/api/apply/applications/{app_id}")
        assert r.status_code == 200
        data = r.json()
        assert "documents" in data

    def test_get_nonexistent(self, client):
        r = client.get("/api/apply/applications/99999")
        assert r.status_code == 404

    def test_update_status(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = r.json()["id"]

        for status in ["submitted", "interview", "offered", "rejected"]:
            r = client.put(f"/api/apply/applications/{app_id}/status", json={"status": status})
            assert r.status_code == 200, f"Status update to {status} failed: {r.text}"

    def test_save_document(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = r.json()["id"]

        r = client.post(f"/api/apply/applications/{app_id}/documents", json={
            "doc_type": "resume",
            "latex_source": r"\documentclass{article}\begin{document}Hello\end{document}",
        })
        assert r.status_code == 200, f"Save doc failed: {r.text}"
        assert r.json()["doc_type"] == "resume"

    def test_generate_no_profile(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = r.json()["id"]

        r = client.post(f"/api/apply/applications/{app_id}/generate/resume")
        assert r.status_code == 400  # no profile

    def test_export_pdf_get_not_post(self, client):
        job_id = self._create_job(client)
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = r.json()["id"]
        r = client.post(f"/api/apply/applications/{app_id}/documents", json={
            "doc_type": "resume",
            "latex_source": r"\documentclass{article}\begin{document}x\end{document}",
        })
        doc_id = r.json()["id"]

        # GET should work (not 405)
        r = client.get(f"/api/apply/applications/{app_id}/export/{doc_id}")
        assert r.status_code != 405, "Export should be GET, not POST"

        # POST should be 405
        r = client.post(f"/api/apply/applications/{app_id}/export/{doc_id}")
        assert r.status_code == 405

    def test_list_filter_by_job(self, client):
        job_id = self._create_job(client)
        client.post("/api/apply/applications", json={"job_id": job_id})
        r = client.get(f"/api/apply/applications?job_id={job_id}")
        assert r.status_code == 200
        assert len(r.json()) >= 1


# ===================================================================
# 12. End-to-end workflow: Profile → Scan → Score → Apply
# ===================================================================

class TestE2EWorkflow:
    def test_full_user_journey(self, client):
        # 1. Save profile
        r = client.put("/api/profile", json={
            "basics": {"name": "Test User", "email": "t@t.com", "years_exp": 5},
            "skills": [{"name": "Python", "level": "expert"}],
            "experiences": [{"role": "Dev", "company": "Co", "period": "2020-2024", "bullets": ["Built stuff"]}],
            "education": [],
            "languages": [],
        })
        assert r.status_code == 200, f"Profile save failed: {r.text}"

        # 2. Validate profile
        r = client.get("/api/profile/validate")
        assert r.status_code == 200

        # 3. Create search lane
        r = client.post("/api/search-lanes", json={
            "name": "python-jobs",
            "keywords": ["python", "backend"],
        })
        assert r.status_code == 200, f"Lane create failed: {r.text}"

        # 4. Manual scan (creates job + scores it)
        r = client.post("/api/scanner/scan", json={
            "title": "Python Developer",
            "company": "TechCo",
            "location": "Stockholm",
            "jd_text": "We need a Python developer with FastAPI experience.",
        })
        assert r.status_code == 200, f"Scan failed: {r.text}"
        job_id = r.json()["job"]["id"]
        score = r.json()["score"]
        assert score is not None, "Score should be set"

        # 5. List jobs, verify score is attached
        r = client.get("/api/jobs")
        jobs = r.json()["jobs"]
        found = [j for j in jobs if j["id"] == job_id]
        assert len(found) == 1
        assert found[0]["latest_score"] is not None, "Job should have latest_score"

        # 6. Shortlist job
        r = client.put(f"/api/jobs/{job_id}/status", json={"status": "shortlisted"})
        assert r.status_code == 200

        # 7. Create application
        r = client.post("/api/apply/applications", json={"job_id": job_id})
        assert r.status_code == 200, f"Application create failed: {r.text}"
        app_id = r.json()["id"]

        # 8. Save a document
        r = client.post(f"/api/apply/applications/{app_id}/documents", json={
            "doc_type": "resume",
            "latex_source": r"\documentclass{article}\begin{document}CV\end{document}",
        })
        assert r.status_code == 200, f"Document save failed: {r.text}"

        # 9. Update application status
        r = client.put(f"/api/apply/applications/{app_id}/status", json={"status": "submitted"})
        assert r.status_code == 200

        # 10. Verify final state
        r = client.get(f"/api/apply/applications/{app_id}")
        assert r.status_code == 200
        assert r.json()["status"] == "submitted"
        assert len(r.json()["documents"]) >= 1


# ===================================================================
# 13. Dedup & Gates integration
# ===================================================================

class TestDedupGates:
    def test_dedup_same_url(self, client):
        from jobhunt.core.dedup import DedupService
        from jobhunt.core.scanner import JobService

        db = client.app.state.db
        svc = JobService(db)
        dedup = DedupService(db)

        svc.create_job({"title": "Dev", "company": "Co", "source_url": "https://test.com/job1", "source": "test"})

        new = dedup.dedup_jobs([
            {"title": "Dev", "company": "Co", "source_url": "https://test.com/job1"},
            {"title": "Dev2", "company": "Co2", "source_url": "https://test.com/job2"},
        ])
        assert len(new) == 1
        assert new[0]["title"] == "Dev2"

    def test_gates_staffing(self, client):
        from jobhunt.core.gates import run_deterministic_gates
        result = run_deterministic_gates({
            "title": "Consultant", "company": "Randstad AB",
            "jd_text": "Looking for consultants", "location": "",
        }, _gate_rules())
        assert result is not None
        assert result["gated_by"] == "staffing_gate"

    def test_gates_swedish(self, client):
        from jobhunt.core.gates import run_deterministic_gates
        result = run_deterministic_gates({
            "title": "Developer", "company": "Acme",
            "jd_text": "Du måste kunna svenska, både i tal och skrift. Flytande svenska är ett krav.",
            "location": "",
        }, _gate_rules())
        assert result is not None
        assert "swedish" in result["gated_by"]

    def test_gates_clean_pass(self, client):
        from jobhunt.core.gates import run_deterministic_gates
        result = run_deterministic_gates({
            "title": "Python Developer", "company": "Spotify",
            "jd_text": "Looking for a Python developer with React experience.",
            "location": "",
        }, _gate_rules())
        assert result is None

    def test_gates_profile_gap(self, client):
        from jobhunt.core.gates import run_deterministic_gates
        result = run_deterministic_gates({
            "title": "SAP Consultant", "company": "Corp",
            "jd_text": "Experience with SAP ABAP and Fiori required for S/4HANA migration.",
            "location": "",
        }, _gate_rules())
        assert result is not None
        assert "sap" in result["gated_by"]

    def test_flag_maybe_applied(self, client):
        from jobhunt.core.dedup import DedupService
        from jobhunt.core.scanner import JobService

        db = client.app.state.db
        job_svc = JobService(db)
        dedup = DedupService(db)

        job = job_svc.create_job({"title": "Python Dev", "company": "Acme", "source": "test"})
        db.execute("INSERT INTO applications (job_id, status) VALUES (?, 'submitted')", (job["id"],))

        jobs = [{"title": "Python Dev", "company": "Acme"}]
        dedup.flag_maybe_applied(jobs)
        assert jobs[0]["maybe_applied"] is True


# ===================================================================
# 14. Scoring rules integration with scorer
# ===================================================================

class TestScorerIntegration:
    def test_build_prompt_includes_profile(self):
        from jobhunt.core.scorer import build_scoring_prompt
        from jobhunt.core.profile import Profile

        profile = Profile(
            basics={"name": "Test", "years_exp": 5},
            skills=[{"name": "Python", "level": "expert"}],
            experiences=[{"role": "Dev", "company": "Co", "period": "2020-2024", "bullets": ["Built APIs"]}],
        )
        prompt = build_scoring_prompt(
            {"title": "Dev", "company": "Co", "jd_text": "Python dev needed", "location": ""},
            profile, [], lanes=["backend"],
        )
        assert "Python" in prompt
        assert "backend" in prompt

    def test_build_prompt_no_profile(self):
        from jobhunt.core.scorer import build_scoring_prompt
        from jobhunt.core.profile import Profile

        profile = Profile()
        prompt = build_scoring_prompt(
            {"title": "Dev", "company": "Co", "jd_text": "Dev needed", "location": ""},
            profile, [],
        )
        assert "Dev needed" in prompt


# ===================================================================
# 15. DB Migration — old DB gets new columns
# ===================================================================

class TestDBMigration:
    def test_migrate_adds_missing_columns(self, tmp_data_dir):
        import sqlite3
        db_path = tmp_data_dir / "migrate_test.db"
        conn = sqlite3.connect(str(db_path))
        conn.execute("""CREATE TABLE jobs (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT,
            source_url TEXT UNIQUE,
            jd_text TEXT,
            source TEXT NOT NULL,
            fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
            status TEXT NOT NULL DEFAULT 'new'
        )""")
        conn.commit()
        conn.close()

        from jobhunt.db.engine import Database
        db = Database(db_path)
        db.init_schema()

        cols = {row["name"] for row in db._conn.execute("PRAGMA table_info(jobs)").fetchall()}
        for expected in ("occupation_group", "must_have_languages", "lane", "maybe_applied", "last_seen"):
            assert expected in cols, f"Migration missed column: {expected}"
        db.close()
