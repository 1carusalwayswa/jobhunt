from jobhunt.config import Config


def test_default_config(tmp_path):
    cfg = Config(data_dir=tmp_path)
    assert cfg.get("llm.provider") == "claude"
    assert cfg.get("llm.models.scoring") is None
    assert cfg.get("server.port") == 8580


def test_set_and_persist(tmp_path):
    cfg = Config(data_dir=tmp_path)
    cfg.set("llm.provider", "openai")
    cfg.set("llm.api_key", "sk-test-123")
    cfg.save()

    cfg2 = Config(data_dir=tmp_path)
    cfg2.load()
    assert cfg2.get("llm.provider") == "openai"
    assert cfg2.get("llm.api_key") == "sk-test-123"


def test_db_path(tmp_path):
    cfg = Config(data_dir=tmp_path)
    assert cfg.db_path == tmp_path / "data.db"
