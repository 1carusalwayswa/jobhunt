"""Regression tests for skill ↔ backend ↔ frontend alignment fixes.

Each test group covers one of the issues identified in the three-way audit.
These tests serve as the regression gate: if any fails, the corresponding
skill/backend/frontend alignment is broken again.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from jobhunt.app import create_app
from jobhunt.core.gates import (
    classify_profile_gap,
    run_deterministic_gates,
    DEFAULT_PROFILE_GAP_GROUPS,
    _eval_condition,
)
from jobhunt.core.scorer import build_scoring_prompt, score_job
from jobhunt.core.profile import Profile, Skill, Experience
from jobhunt.core.scoring_rules import BUILTIN_RULES


def _gate_rules(**overrides):
    """Builtin gate rules in DB row shape; overrides: name -> dict of row fields."""
    rows = []
    for r in BUILTIN_RULES:
        if r["type"] != "gate":
            continue
        row = {"name": r["name"], "type": "gate", "enabled": 1,
               "sort_order": r["sort_order"], "config": r["config"]}
        row.update(overrides.get(r["name"], {}))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def job_id(client):
    from jobhunt.core.scanner import JobService
    svc = JobService(client.app.state.db)
    job = svc.create_job({"title": "Engineer", "company": "ACME", "jd_text": "Build Python things"})
    return job["id"]


@pytest.fixture
def sample_profile():
    return Profile(
        basics={"name": "Test User", "years_exp": 5},
        skills=[
            Skill(name="Python", level="experienced"),
            Skill(name="React", level="familiar"),
        ],
        experiences=[
            Experience(company="Acme", role="Backend Dev", period="2020-2025",
                       bullets=["Built APIs"], skills_used=["Python"]),
        ],
    )


@pytest.fixture
def sample_job():
    return {
        "title": "Python Developer",
        "company": "TechCorp",
        "location": "Stockholm",
        "jd_text": "Looking for a Python developer with React experience.",
    }


# ---------------------------------------------------------------------------
# Issue #1: PDF export route must be GET (was POST, breaking <a href> links)
# ---------------------------------------------------------------------------

class TestPDFExportRoute:
    def test_export_route_is_get(self, client, job_id):
        app_resp = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = app_resp.json()["id"]
        client.post(f"/api/apply/applications/{app_id}/documents", json={
            "doc_type": "resume",
            "latex_source": r"\documentclass{article}\begin{document}Hello\end{document}",
        })
        docs_resp = client.get(f"/api/apply/applications/{app_id}")
        doc_id = docs_resp.json()["documents"][0]["id"]
        resp = client.get(f"/api/apply/applications/{app_id}/export/{doc_id}")
        assert resp.status_code != 405, "Export route must accept GET (not only POST)"

    def test_export_post_returns_405(self, client, job_id):
        app_resp = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = app_resp.json()["id"]
        resp = client.post(f"/api/apply/applications/{app_id}/export/1")
        assert resp.status_code == 405, "Export route should NOT accept POST"


# ---------------------------------------------------------------------------
# Issue #2: Apply chain — POST /apply/applications must work
# ---------------------------------------------------------------------------

class TestApplyChain:
    def test_create_application_from_job(self, client, job_id):
        resp = client.post("/api/apply/applications", json={"job_id": job_id})
        assert resp.status_code == 200
        data = resp.json()
        assert data["job_id"] == job_id
        assert data["status"] == "draft"

    def test_create_application_requires_job_id(self, client):
        resp = client.post("/api/apply/applications", json={})
        assert resp.status_code == 400

    def test_create_application_invalid_job(self, client):
        resp = client.post("/api/apply/applications", json={"job_id": 99999})
        assert resp.status_code == 404

    def test_update_application_status(self, client, job_id):
        app_resp = client.post("/api/apply/applications", json={"job_id": job_id})
        app_id = app_resp.json()["id"]
        for status in ["submitted", "interview", "offered", "rejected"]:
            resp = client.put(f"/api/apply/applications/{app_id}/status", json={"status": status})
            assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Issue #4: profile_gap_gate — must detect tool stack gaps
# ---------------------------------------------------------------------------

class TestProfileGapGate:
    def test_single_group_two_hits_triggers(self):
        jd = "We need a Java developer experienced with Spring Boot and JVM internals"
        hit, gate_key, cap = classify_profile_gap(jd)
        assert hit is True
        assert gate_key == "jvm_gate"
        assert cap == 55

    def test_single_group_one_hit_no_trigger(self):
        jd = "We use Java for some backend work"
        hit, _, _ = classify_profile_gap(jd)
        assert hit is False

    def test_two_groups_one_hit_each_triggers(self):
        jd = "We use Java for backend and C# for some legacy modules"
        hit, _, _ = classify_profile_gap(jd)
        assert hit is True

    def test_no_match_passes(self):
        jd = "Looking for a Python developer with React and Node.js experience"
        hit, _, _ = classify_profile_gap(jd)
        assert hit is False

    def test_control_systems_group(self):
        jd = "Experience with MATLAB and Simulink for HIL testing required"
        hit, gate_key, cap = classify_profile_gap(jd)
        assert hit is True
        assert gate_key == "control_stack_gate"
        assert cap == 50

    def test_sap_group(self):
        jd = "SAP ABAP developer needed for S/4HANA migration"
        hit, gate_key, cap = classify_profile_gap(jd)
        assert hit is True
        assert gate_key == "sap_gate"
        assert cap == 50

    def test_custom_groups(self):
        custom = [{
            "name": "rust_stack",
            "gate_key": "rust_gate",
            "cap": 60,
            "patterns": [r"\brust\b", r"\bcargo\b", r"\btokio\b"],
        }]
        jd = "Must know Rust with Tokio for async runtime work"
        hit, gate_key, cap = classify_profile_gap(jd, gap_groups=custom)
        assert hit is True
        assert gate_key == "rust_gate"

    def test_profile_gap_in_deterministic_gates(self):
        job = {"title": "Dev", "company": "TechCo", "location": "Stockholm",
               "jd_text": "We need expertise in MATLAB, Simulink, and TargetLink for automotive HIL/SIL testing"}
        result = run_deterministic_gates(job, _gate_rules())
        assert result is not None
        assert "control_stack_gate" in result["gated_by"]

    def test_profile_gap_in_eval_condition(self):
        job = {"jd_text": "Java Spring Boot Kotlin JVM microservices"}
        config = {"field": "jd_text", "op": "profile_gap_gate", "value": ""}
        assert _eval_condition(job, config) is True

    def test_profile_gap_eval_no_match(self):
        job = {"jd_text": "Python FastAPI React developer"}
        config = {"field": "jd_text", "op": "profile_gap_gate", "value": ""}
        assert _eval_condition(job, config) is False


# ---------------------------------------------------------------------------
# Issue #5: Scorer prompt — must include checklist, caps, tiers, lanes
# ---------------------------------------------------------------------------

class TestScorerPrompt:
    def test_prompt_has_pre_scoring_checklist(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert "Pre-Scoring Checklist" in prompt
        assert "staffing" in prompt.lower()
        assert "≤50" in prompt or "<=50" in prompt

    def test_prompt_has_gap_cap_table(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert "Gap" in prompt
        assert "Cap" in prompt or "cap" in prompt

    def test_prompt_has_tier_anchors(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert "80–90" in prompt or "80-90" in prompt
        assert "70–79" in prompt or "70-79" in prompt
        assert "60–69" in prompt or "60-69" in prompt

    def test_prompt_has_evidence_verification(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert "evidence" in prompt.lower() or "Evidence" in prompt

    def test_prompt_requests_lane_output(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [], lanes=["backend", "frontend", "data"])
        assert '"lane"' in prompt
        assert "backend" in prompt
        assert "frontend" in prompt

    def test_prompt_requests_reason_output(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert '"reason"' in prompt
        assert "hits AND" in prompt.lower() or "hits and" in prompt.lower()

    def test_prompt_includes_gate_flags(self, sample_profile):
        job_with_gate = {
            "title": "Dev", "company": "Randstad", "location": "Stockholm",
            "jd_text": "Develop stuff", "gated_by": "staffing_gate",
        }
        prompt = build_scoring_prompt(job_with_gate, sample_profile, [])
        assert "staffing_gate" in prompt

    def test_prompt_includes_maybe_applied(self, sample_profile):
        job = {
            "title": "Dev", "company": "TechCo", "location": "Stockholm",
            "jd_text": "Develop stuff", "maybe_applied": True,
        }
        prompt = build_scoring_prompt(job, sample_profile, [])
        assert "MAYBE_APPLIED" in prompt or "maybe_applied" in prompt.lower()

    def test_prompt_no_lanes(self, sample_job, sample_profile):
        prompt = build_scoring_prompt(sample_job, sample_profile, [])
        assert "empty string" in prompt.lower()


# ---------------------------------------------------------------------------
# Issue #5 (cont): score_job return value must include lane and reason
# ---------------------------------------------------------------------------

class TestScorerReturnFields:
    @pytest.mark.asyncio
    async def test_score_job_returns_lane_and_reason(self):
        from tests.mock_llm_server import run_mock_server, mock_app

        score_response = json.dumps({
            "score": 75,
            "lane": "backend",
            "reason": "Good Python match but lacks senior experience",
            "matched_skills": ["Python"],
        })
        with run_mock_server() as url:
            mock_app.state.custom_reply = score_response
            try:
                from jobhunt.llm.claude import ClaudeProvider
                provider = ClaudeProvider(api_key="mock-key", base_url=url)
                profile = Profile(
                    basics={"years_exp": 5},
                    skills=[Skill(name="Python", level="experienced")],
                    experiences=[],
                )
                job = {"title": "Dev", "company": "Co", "location": "Here", "jd_text": "Python dev"}
                result = await score_job(job, profile, [], provider)
                assert result["lane"] == "backend"
                assert "reason" in result
                assert result["rationale"] == result["reason"]
            finally:
                del mock_app.state.custom_reply

    @pytest.mark.asyncio
    async def test_score_job_error_has_lane_and_reason(self):
        from tests.mock_llm_server import run_mock_server, mock_app

        with run_mock_server() as url:
            mock_app.state.custom_reply = "not json"
            try:
                from jobhunt.llm.claude import ClaudeProvider
                provider = ClaudeProvider(api_key="mock-key", base_url=url)
                profile = Profile(
                    basics={"years_exp": 5},
                    skills=[],
                    experiences=[],
                )
                job = {"title": "Dev", "company": "Co", "location": "Here", "jd_text": "stuff"}
                result = await score_job(job, profile, [], provider)
                assert "lane" in result
                assert "reason" in result
                assert result["lane"] == ""
            finally:
                del mock_app.state.custom_reply
