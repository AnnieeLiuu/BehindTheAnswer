import os

from tests._env import read_env


def test_read_env_prefers_process_env(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("BTA_X=from_file\n", encoding="utf-8")
    monkeypatch.setenv("BTA_X", "from_env")
    assert read_env("BTA_X", env_file=tmp_path / ".env") == "from_env"


def test_read_env_falls_back_to_dotenv_without_writing(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("BTA_Y=from_file\n", encoding="utf-8")
    monkeypatch.delenv("BTA_Y", raising=False)
    assert read_env("BTA_Y", env_file=tmp_path / ".env") == "from_file"
    assert "BTA_Y" not in os.environ


def test_read_env_missing_returns_none(tmp_path):
    assert read_env("BTA_NOPE", env_file=tmp_path / "missing.env") is None
