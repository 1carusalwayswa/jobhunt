import pytest
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def job_id(client):
    # Create a job first via scanner API
    resp = client.get("/api/scanner/jobs")
    # Directly insert a job for testing
    from jobhunt.core.scanner import JobService
    svc = JobService(client.app.state.db)
    job = svc.create_job({"title": "Engineer", "company": "ACME", "jd_text": "Build things"})
    return job["id"]


def test_create_application(client, job_id):
    resp = client.post("/api/apply/applications", json={"job_id": job_id})
    assert resp.status_code == 200
    data = resp.json()
    assert data["job_id"] == job_id
    assert data["status"] == "draft"


def test_list_applications(client, job_id):
    client.post("/api/apply/applications", json={"job_id": job_id})
    resp = client.get("/api/apply/applications")
    assert resp.status_code == 200
    apps = resp.json()
    assert len(apps) >= 1


def test_save_document(client, job_id):
    app_resp = client.post("/api/apply/applications", json={"job_id": job_id})
    app_id = app_resp.json()["id"]
    resp = client.post(f"/api/apply/applications/{app_id}/documents", json={
        "doc_type": "resume",
        "latex_source": r"\documentclass{article}\begin{document}Test\end{document}",
    })
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["doc_type"] == "resume"
    assert doc["version"] == 1


def test_get_application_with_docs(client, job_id):
    app_resp = client.post("/api/apply/applications", json={"job_id": job_id})
    app_id = app_resp.json()["id"]
    client.post(f"/api/apply/applications/{app_id}/documents", json={
        "doc_type": "resume", "latex_source": "latex-src"
    })
    resp = client.get(f"/api/apply/applications/{app_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == app_id
    assert len(data["documents"]) == 1
