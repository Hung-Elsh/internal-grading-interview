from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, Settings

REQUIRED = {"DATABASE_URL": "postgresql+asyncpg://u:p@localhost/db",
            "REDIS_URL": "redis://localhost:6379/0", "JWT_SECRET": "x" * 32}


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key in ("DATABASE_URL", "REDIS_URL", "JWT_SECRET", "CORS_ORIGINS", "ALLOWED_HOSTS", "AUDIO_STORAGE_DIR"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)  # ignore backend/.env: test the environment contract only


@pytest.mark.parametrize("missing", sorted(REQUIRED))
def test_required_settings_have_no_default(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    env = {k: v for k, v in REQUIRED.items() if k != missing}

    with pytest.raises(ValidationError, match=missing.lower()):
        _settings(monkeypatch, **env)


def test_fallback_defaults_apply_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch, **REQUIRED)

    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.log_level == "INFO"
    assert settings.audio_storage_dir == BACKEND_DIR / "storage" / "audio"


def test_csv_lists_and_paths_parse_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    settings = _settings(monkeypatch, **REQUIRED, CORS_ORIGINS="https://a.example, https://b.example",
                         ALLOWED_HOSTS="api.example", AUDIO_STORAGE_DIR=str(tmp_path))

    assert settings.cors_origins == ["https://a.example", "https://b.example"]
    assert settings.allowed_hosts == ["api.example"]
    assert settings.audio_storage_dir == tmp_path


def test_test_runs_never_write_to_dev_storage() -> None:
    from app.core.config import get_settings

    assert get_settings().audio_storage_dir != BACKEND_DIR / "storage" / "audio"
