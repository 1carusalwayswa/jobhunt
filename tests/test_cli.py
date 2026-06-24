from fastapi.testclient import TestClient

from jobhunt.app import create_app


def test_health(tmp_data_dir):
    client = TestClient(create_app(data_dir=tmp_data_dir))
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
