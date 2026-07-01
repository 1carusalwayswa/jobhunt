import json
import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def setup_job_and_profile(client):
    client.put("/api/profile", json={
        "basics": {"name": "Alice", "email": "a@a.com", "years_exp": 5},
        "experiences": [{"company": "TC", "role": "Dev", "period": "2020-2025", "bullets": ["Built APIs"], "skills_used": ["Python"]}],
        "education": [],
        "skills": [{"name": "Python", "level": "experienced", "evidence_refs": [0]}],
    })
    client.post("/api/scanner/scan", json={
        "title": "Engineer",
        "company": "ACME",
        "jd_text": "Python developer needed",
    })
    resp = client.post("/api/apply/applications", json={"job_id": 1})
    return resp.json()["id"]


def test_strategy_endpoint(client, setup_job_and_profile):
    app_id = setup_job_and_profile
    strategy_response = json.dumps({
        "resume_strategy": {"skills_to_emphasize": ["Python"], "experiences_to_highlight": [], "positioning": "Backend", "gaps_to_address": []},
        "cover_letter_strategy": {"opening_hook": "Python", "selling_points": ["5y"], "company_connection": "Tech"},
    })

    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = strategy_response
        mock_get.return_value = mock_llm

        resp = client.post(f"/api/apply/applications/{app_id}/strategy")

    assert resp.status_code == 200
    data = resp.json()
    assert "resume_strategy" in data


def test_put_strategy_endpoint(client, setup_job_and_profile):
    app_id = setup_job_and_profile
    strategy = {
        "resume_strategy": {"skills_to_emphasize": ["Python"], "experiences_to_highlight": [], "positioning": "Backend", "gaps_to_address": []},
        "cover_letter_strategy": {"opening_hook": "Python", "selling_points": ["5y"], "company_connection": "Tech"},
    }
    resp = client.put(f"/api/apply/applications/{app_id}/strategy", json=strategy)
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_hr_review_endpoint(client, setup_job_and_profile):
    app_id = setup_job_and_profile
    client.post(f"/api/apply/applications/{app_id}/documents", json={
        "doc_type": "resume",
        "latex_source": r"\documentclass{article}\begin{document}Test\end{document}",
    })
    app_detail = client.get(f"/api/apply/applications/{app_id}").json()
    doc_id = app_detail["documents"][0]["id"]

    review_response = json.dumps({"verdict": "green", "issues": []})

    with patch("jobhunt.api.apply.get_provider") as mock_get:
        mock_llm = AsyncMock()
        mock_llm.complete.return_value = review_response
        mock_get.return_value = mock_llm

        resp = client.post(f"/api/apply/applications/{app_id}/hr-review/{doc_id}")

    assert resp.status_code == 200
    assert resp.json()["verdict"] == "green"


def test_generate_document_injects_lessons(client, setup_job_and_profile):
    """generate_document passes lessons from LessonsService to the generator."""
    app_id = setup_job_and_profile

    with patch("jobhunt.api.apply.get_provider") as mock_get, \
         patch("jobhunt.api.apply.generate_resume") as mock_gen:
        mock_llm = AsyncMock()
        mock_get.return_value = mock_llm
        mock_gen.return_value = r"\documentclass{article}\begin{document}CV\end{document}"

        resp = client.post(f"/api/apply/applications/{app_id}/generate/resume")

    assert resp.status_code == 200
    # lessons kwarg should have been passed (may be empty list if db has no seed)
    call_kwargs = mock_gen.call_args.kwargs
    assert "lessons" in call_kwargs
