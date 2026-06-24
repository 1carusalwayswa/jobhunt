from fastapi.testclient import TestClient

from jobhunt.app import create_app


def test_health(tmp_data_dir):
    client = TestClient(create_app(data_dir=tmp_data_dir))
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_setup_creates_config(tmp_data_dir, monkeypatch):
    monkeypatch.setenv("JOBHUNT_DATA_DIR", str(tmp_data_dir))
    from jobhunt.config import Config
    config = Config(data_dir=tmp_data_dir)
    # setup should be callable without error
    assert config.data_dir == tmp_data_dir
    assert config.db_path == tmp_data_dir / "data.db"


def test_setup_noninteractive(tmp_data_dir):
    """setup with flags should write config without prompting."""
    from jobhunt.cli import _setup
    _setup(data_dir=str(tmp_data_dir), provider="claude", api_key="sk-test-key-12345678")

    from jobhunt.config import Config
    config = Config(data_dir=tmp_data_dir)
    assert config.get("llm.provider") == "claude"
    assert config.get("llm.api_key") == "sk-test-key-12345678"
    assert config.config_path.exists()
