import json
import pytest
from starlette.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    with TestClient(app) as c:
        yield c


def test_list_jobs_empty(client):
    resp = client.get("/api/jobs")
    assert resp.status_code == 200
    data = resp.json()
    assert data["jobs"] == []
    assert data["total"] == 0


def test_scoring_rules_seed_and_list(client):
    resp = client.get("/api/scoring-rules")
    assert resp.status_code == 200
    rules = resp.json()
    assert len(rules) >= 3


def test_create_custom_rule(client):
    resp = client.post("/api/scoring-rules", json={
        "type": "gate", "name": "test_rule",
        "description": "Test gate",
        "config": json.dumps({"field": "company", "op": "contains", "value": "Bad"}),
    })
    assert resp.status_code == 200
    assert resp.json()["name"] == "test_rule"
    assert resp.json()["is_builtin"] == 0


def test_toggle_rule(client):
    rules = client.get("/api/scoring-rules").json()
    rule_id = rules[0]["id"]
    resp = client.put(f"/api/scoring-rules/{rule_id}/toggle", json={"enabled": False})
    assert resp.status_code == 200
    updated = client.get("/api/scoring-rules").json()
    toggled = [r for r in updated if r["id"] == rule_id][0]
    assert toggled["enabled"] == 0


def test_scanner_status(client):
    resp = client.get("/api/scanner/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "enabled" in data
    assert "interval_hours" in data


def test_gate_rules_seeded_at_startup(client):
    """DB-driven gate paths must see rules without anyone visiting /scoring-rules first."""
    from jobhunt.core.scoring_rules import ScoringRulesService
    from jobhunt.core.gates import run_deterministic_gates

    rules = ScoringRulesService(client.app.state.db).list_rules(rule_type="gate")
    assert len(rules) >= 6  # seeded at startup, not lazily

    job = {"title": "Consultant", "company": "Randstad AB",
           "jd_text": "Looking for consultants", "occupation_group": ""}
    result = run_deterministic_gates(job, rules)
    assert result is not None
    assert result["gated_by"] == "staffing_gate"


def test_update_job_status(client):
    # Create a job directly via the DB for testing
    from jobhunt.core.scanner import JobService
    job_svc = JobService(client.app.state.db)
    job = job_svc.create_job({
        "title": "Test Job", "company": "Co", "jd_text": "desc", "source": "manual",
    })
    resp = client.put(f"/api/jobs/{job['id']}/status", json={"status": "shortlisted"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "shortlisted"


def test_rescore_without_llm_returns_400(client):
    from jobhunt.core.scanner import JobService
    job = JobService(client.app.state.db).create_job({
        "title": "Test Job", "company": "Co", "jd_text": "desc", "source": "manual",
    })
    resp = client.post(f"/api/scanner/rescore/{job['id']}")
    assert resp.status_code == 400
    assert "LLM not configured" in resp.json()["error"]


def test_rescore_unscored_without_llm_returns_400(client):
    from jobhunt.core.scanner import JobService
    JobService(client.app.state.db).create_job({
        "title": "Unscored", "company": "Co", "jd_text": "desc", "source": "manual",
    })
    resp = client.post("/api/scanner/rescore-unscored")
    assert resp.status_code == 400
    assert "LLM not configured" in resp.json()["error"]


def test_manual_scan_without_llm_degrades_to_zero_score(client):
    resp = client.post("/api/scanner/scan", json={
        "title": "Backend Dev", "company": "Co", "jd_text": "Python backend role",
    })
    assert resp.status_code == 200
    score = resp.json()["score"]
    assert score["score"] == 0
    assert "No LLM configured" in score["rationale"]


def test_manual_scan_missing_fields_returns_400(client):
    resp = client.post("/api/scanner/scan", json={"title": "X", "company": "Y"})
    assert resp.status_code == 400
    assert "jd_text" in resp.json()["error"]

    resp = client.post("/api/scanner/scan", json={"jd_text": "some JD"})
    assert resp.status_code == 400
