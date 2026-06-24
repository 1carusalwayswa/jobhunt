import pytest
from fastapi.testclient import TestClient

from jobhunt.app import create_app


@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    return TestClient(app)


def test_get_profile_empty(client):
    resp = client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json() is None


def test_save_and_get_profile(client):
    profile = {
        "basics": {"name": "Test User", "email": "test@test.com"},
        "experiences": [],
        "education": [],
        "skills": [{"name": "Python", "level": "experienced", "evidence_refs": []}],
    }
    resp = client.put("/api/profile", json=profile)
    assert resp.status_code == 200
    assert resp.json()["id"] is not None

    resp = client.get("/api/profile")
    data = resp.json()
    assert data["basics"]["name"] == "Test User"
    assert data["skills"][0]["name"] == "Python"


def test_validate_profile(client):
    resp = client.put("/api/profile", json={
        "basics": {},
        "experiences": [],
        "education": [],
        "skills": [],
    })
    assert resp.status_code == 200

    resp = client.get("/api/profile/validate")
    data = resp.json()
    assert len(data["errors"]) > 0
