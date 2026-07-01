import pytest
from fastapi.testclient import TestClient
from jobhunt.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(data_dir=tmp_path)
    with TestClient(app) as c:
        yield c


def test_list_lessons_seeded(client):
    resp = client.get("/api/lessons")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 4  # builtin lessons seeded on startup


def test_create_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "test rule"})
    assert resp.status_code == 200
    assert resp.json()["rule"] == "test rule"


def test_toggle_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "toggle me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.status_code == 200
    resp = client.get("/api/lessons")
    lesson = next(l for l in resp.json() if l["id"] == lesson_id)
    assert lesson["enabled"] == 0


def test_delete_lesson(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "delete me"})
    lesson_id = resp.json()["id"]
    resp = client.delete(f"/api/lessons/{lesson_id}")
    assert resp.status_code == 200
    resp = client.get("/api/lessons")
    assert all(l["id"] != lesson_id for l in resp.json())
