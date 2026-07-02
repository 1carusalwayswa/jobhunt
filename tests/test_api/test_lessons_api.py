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


def test_delete_builtin_lesson_refused(client):
    builtin = next(l for l in client.get("/api/lessons").json() if l["source"] == "builtin")
    resp = client.delete(f"/api/lessons/{builtin['id']}")
    assert resp.status_code == 400
    remaining = client.get("/api/lessons").json()
    assert any(l["id"] == builtin["id"] for l in remaining)


def test_delete_nonexistent_lesson_404(client):
    resp = client.delete("/api/lessons/99999")
    assert resp.status_code == 404


def test_create_lesson_missing_rule_400(client):
    resp = client.post("/api/lessons", json={"scope": "apply"})
    assert resp.status_code == 400


def test_create_lesson_blank_rule_400(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "   "})
    assert resp.status_code == 400


def test_create_lesson_defaults_scope_to_apply(client):
    resp = client.post("/api/lessons", json={"rule": "no scope given"})
    assert resp.status_code == 200
    assert resp.json()["scope"] == "apply"


def test_create_lesson_invalid_scope_400(client):
    resp = client.post("/api/lessons", json={"scope": "bogus", "rule": "x"})
    assert resp.status_code == 400


def test_toggle_without_body_flips(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "flip me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle")
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False
    resp = client.put(f"/api/lessons/{lesson_id}/toggle")
    assert resp.json()["enabled"] is True


def test_toggle_with_body_sets_value(client):
    resp = client.post("/api/lessons", json={"scope": "apply", "rule": "set me"})
    lesson_id = resp.json()["id"]
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.json()["enabled"] is False
    resp = client.put(f"/api/lessons/{lesson_id}/toggle", json={"enabled": False})
    assert resp.json()["enabled"] is False  # set, not flip


def test_toggle_nonexistent_404(client):
    resp = client.put("/api/lessons/99999/toggle", json={"enabled": True})
    assert resp.status_code == 404
