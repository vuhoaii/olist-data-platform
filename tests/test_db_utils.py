import pytest

from src.utils import db_utils


def test_missing_env_raises(monkeypatch):
    for var in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(RuntimeError):
        db_utils.get_db_url()


def test_special_characters_in_password_are_kept(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "u")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss:w/rd")
    monkeypatch.setenv("POSTGRES_DB", "d")
    url = db_utils.get_db_url()
    assert url.password == "p@ss:w/rd"
    # Khi dựng chuỗi, ký tự đặc biệt phải được mã hóa, không làm vỡ URL
    assert "p%40ss%3Aw%2Frd" in url.render_as_string(hide_password=False)
