import pytest
from fastapi.testclient import TestClient

from jobhunt.app import create_app


@pytest.fixture
def client(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    return TestClient(app)


def test_get_settings(client):
    resp = client.get("/api/settings")
    assert resp.status_code == 200
    data = resp.json()
    assert data["llm"]["provider"] == "claude"


def test_update_settings(client):
    resp = client.put("/api/settings", json={
        "llm": {"provider": "openai", "api_key": "sk-test"}
    })
    assert resp.status_code == 200

    resp = client.get("/api/settings")
    assert resp.json()["llm"]["provider"] == "openai"
