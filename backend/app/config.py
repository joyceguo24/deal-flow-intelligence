"""Application settings. Values come from the environment (see .env.example)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=True)

    # Database and storage
    database_url: str = "postgresql+psycopg://vci:vci@localhost:5436/vci"
    blob_dir: Path = Path("/data/blobs")
    max_upload_mb: int = 40
    max_deck_pages: int = 200

    # Sessions and sign-in
    session_idle_hours: int = 12
    session_max_days: int = 7
    cookie_secure: bool = True
    login_attempts_per_minute: int = 5
    login_attempts_per_ip_per_minute: int = 20
    api_docs_enabled: bool = False

    # Inbound email: the provider signs each webhook with this shared secret (HMAC-SHA256).
    inbound_email_secret: SecretStr | None = None
    inbound_email_domain: str = "deals.example.com"

    # LLM
    llm_provider: str = "anthropic"
    anthropic_api_key: SecretStr | None = None
    llm_mode: Literal["live", "record", "replay", "fake"] = "live"
    llm_model_fast: str = "claude-haiku-5-5"
    llm_model_main: str = "claude-sonnet-5-5"
    llm_model_judge: str = "claude-opus-5-5"
    llm_concurrency: int = 4
    llm_log_retention_days: int = 90
    llm_fixture_dir: Path = BACKEND_DIR / "tests" / "fixtures" / "llm"
    llm_script_dir: Path | None = None  # scripted responses for the fake client
    fixtures_dir: Path = REPO_DIR / "fixtures"  # golden eval cases
    models_config_path: Path = BACKEND_DIR / "config" / "models.yaml"
    llm_thinking_headroom_tokens: int = 6000
    llm_effort_fast: str = "low"
    llm_effort_main: str = "high"
    llm_effort_judge: str = "high"
    llm_refusal_fallback: bool = True
    llm_retry_base_seconds: float = 2.0

    # Research (deep tier)
    research_max_steps: int = Field(default=16, ge=1, le=60)
    research_web_enabled: bool = False
    research_max_searches: int = Field(default=8, ge=0, le=30)
    research_max_fetches: int = Field(default=8, ge=0, le=30)
    search_provider: str = "brave"
    search_api_key: SecretStr | None = None
    web_allowed_domains: str = ""
    public_fact_ttl_days: int = Field(default=30, ge=1)

    # Cost controls. A firm's monthly cap lives on the firm; this is the default for new firms.
    default_monthly_budget_usd: float = Field(default=500.0, ge=0)
    # Share of high-stakes claims checked by the reviewer model (0 turns the reviewer off).
    reviewer_enabled: bool = True

    # Worker
    worker_queues: str = "triage,deep,sync"
    job_lock_timeout_seconds: int = 300
    job_heartbeat_seconds: int = 30
    job_poll_seconds: float = 1.0
    budget_retry_seconds: int = 900

    # Chat
    chat_max_context_chunks: int = Field(default=12, ge=1, le=40)
    chat_messages_per_user_per_hour: int = Field(default=120, ge=0)

    # Seed (development only)
    seed_admin_email: str | None = None
    seed_admin_password: str | None = None
    seed_firm_name: str = "Example Ventures"

    def model_for_role(self, role: str) -> str:
        models = {
            "fast": self.llm_model_fast,
            "main": self.llm_model_main,
            "judge": self.llm_model_judge,
        }
        if role not in models:
            raise ValueError(f"Unknown model role: {role}")
        return models[role]

    def effort_for_role(self, role: str) -> str:
        efforts = {
            "fast": self.llm_effort_fast,
            "main": self.llm_effort_main,
            "judge": self.llm_effort_judge,
        }
        return efforts.get(role, "")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def queues(self) -> tuple[str, ...]:
        return tuple(q.strip() for q in self.worker_queues.split(",") if q.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
