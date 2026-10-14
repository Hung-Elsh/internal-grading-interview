"""Application settings, loaded from environment variables and backend/.env.

Connection strings and secrets are required (no defaults): the app refuses to start without
them. Only non-secret tuning values have fallback defaults.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

CsvList = Annotated[list[str], NoDecode]  # env value "a,b" -> ["a", "b"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- required: must be set in the environment or backend/.env ---
    database_url: str
    redis_url: str
    jwt_secret: SecretStr

    # --- optional ---
    test_database_url: str | None = None
    anthropic_api_key: SecretStr | None = None  # required by the scorer worker (phase A5)
    # Only for API keys not scoped to a workspace: sent as the anthropic-workspace-id header.
    anthropic_workspace_id: str | None = None

    # --- fallback defaults (non-secret) ---
    scorer_model: str = "claude-opus-5-5"
    audio_storage_dir: Path = Path("storage/audio")  # relative paths resolve from backend/
    portal_base_url: str = "http://localhost:5173"
    cors_origins: CsvList = ["http://localhost:5173"]
    allowed_hosts: CsvList = ["localhost", "127.0.0.1"]
    # Mailbox that inbox_export.csv was exported from (the CSV has no to_address column).
    hr_inbox_address: str = "hr@example.com"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    health_timeout_seconds: float = 3.0

    # --- sessions / auth ---
    hr_session_ttl_minutes: int = 480
    portal_session_ttl_minutes: int = 240
    # Secure cookies need HTTPS; keep False for local http://localhost, True on EC2.
    cookie_secure: bool = False
    login_max_failures: int = 5
    login_lockout_seconds: int = 900

    # --- candidate answers ---
    max_text_answer_chars: int = 10_000
    max_audio_bytes: int = 25 * 1024 * 1024

    # --- HR ---
    link_ttl_days: int = 14
    max_score_reason_chars: int = 2_000
    pass_mark: float = 3.0  # questions.md: advance when the average score is 3 or more

    # --- LLM scorer (worker) ---
    scorer_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    scorer_max_tokens: int = 16_000
    scorer_timeout_seconds: float = 300.0
    scorer_max_attempts: int = 3  # transient API errors (429, 5xx, network) per job, then failed
    scorer_retry_base_seconds: float = 10.0  # backoff: base * 2^(attempt-1), or the API's retry-after
    scorer_lease_seconds: int = 600  # a claimed job whose worker died is picked up again after this

    @field_validator("jwt_secret")
    @classmethod
    def _jwt_secret_strength(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters (HS256 key size)")
        return value

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_csv(cls, value: Any) -> Any:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("audio_storage_dir")
    @classmethod
    def _resolve_from_backend(cls, value: Path) -> Path:
        return value if value.is_absolute() else BACKEND_DIR / value


@lru_cache
def get_settings() -> Settings:
    return Settings()
