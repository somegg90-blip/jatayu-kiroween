"""Application settings loaded from environment via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the JATAYU backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="JATAYU_",
        extra="ignore",
        case_sensitive=False,
    )

    environment: str = Field("development", description="Deployment environment name.")
    database_url: str = Field(
        "sqlite+aiosqlite:///./jatayu.db", description="SQLAlchemy async database URL."
    )
    github_token: str | None = Field(default=None, description="Optional GitHub personal access token.")
    github_api_base: str = Field("https://api.github.com", description="Base URL for the GitHub REST API.")
    repo_storage_path: Path = Field(Path("./data/repos"), description="Directory for cloned repositories.")
    sandbox_image: str | None = Field(
        default=None, description="Optional image override for every sandbox run (pin by digest)."
    )
    sandbox_timeout_seconds: int = Field(300, gt=0, description="Timeout for sandbox commands in seconds.")
    artifacts_path: Path = Field(
        Path("./data/artifacts"), description="Directory for Death Certificate and proof-of-life reports."
    )
    api_key: str | None = Field(
        default=None,
        description="Shared secret required in the X-API-Key header on mutating routes. "
        "Unset means open access, which is only allowed in development.",
    )
    rate_limit_per_minute: int = Field(60, ge=1, description="Mutating requests per client per minute.")
    max_concurrent_jobs: int = Field(4, ge=1, description="Pipeline and sandbox jobs allowed to run at once.")
    job_ttl_seconds: int = Field(3600, ge=60, description="How long finished jobs stay in memory.")
    max_repo_size_kb: int = Field(500_000, ge=1, description="Largest repository (GitHub-reported KB) to clone.")
    clone_timeout_seconds: int = Field(300, ge=5, description="Timeout for a git clone.")
    sandbox_enabled: bool = Field(True, description="Allow Docker sandbox runs. Disable where Docker is unavailable.")
    host_sandbox_enabled: bool = Field(
        False,
        description="Allow process-level validation when Docker is unavailable. No container isolation.",
    )
    sandbox_image_node: str = Field("node:20-slim", description="Image for Node.js validation runs.")
    sandbox_image_python: str = Field("python:3.11-slim", description="Image for Python validation runs.")
    sandbox_memory: str = Field("1g", description="Docker --memory limit for sandbox containers.")
    sandbox_cpus: str = Field("1.0", description="Docker --cpus limit for sandbox containers.")
    sandbox_pids_limit: int = Field(256, ge=16, description="Docker --pids-limit for sandbox containers.")
    sandbox_install_network: bool = Field(
        True,
        description="Allow network during the dependency install step only (scripts disabled). "
        "Tests always run with no network.",
    )
    inquest_min_events: int = Field(
        10, ge=1, description="Minimum timeline events required before the Crew may debate."
    )
    inquest_rounds: int = Field(6, gt=0, description="Number of agent deliberation rounds.")
    inquest_agents: list[str] = Field(
        default_factory=lambda: [
            "forensic-agent",
            "architect-agent",
            "product-agent",
            "skeptic-agent",
        ],
        description="Ordered names of agents participating in an inquest.",
    )
    log_level: str = Field("INFO", description="Application log level.")
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://jatayu-kiroween.vercel.app",
        ],
        description="Origins permitted by CORS middleware.",
    )

    # LLM settings use their own env names (no JATAYU_ prefix) so a standard
    # .env works. AliasChoices also accepts the prefixed form.
    llm_provider: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_PROVIDER", "JATAYU_LLM_PROVIDER"),
        description="openai | anthropic | openrouter | fireworks | local | deterministic",
    )
    llm_model: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_MODEL", "JATAYU_LLM_MODEL"),
        description="Model name override.",
    )
    llm_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_BASE_URL", "JATAYU_LLM_BASE_URL"),
        description="Endpoint override for OpenRouter, Fireworks, or local models.",
    )
    openai_api_key: str | None = Field(
        default=None, validation_alias="OPENAI_API_KEY", description="OpenAI API key."
    )
    anthropic_api_key: str | None = Field(
        default=None, validation_alias="ANTHROPIC_API_KEY", description="Anthropic API key."
    )
    openrouter_api_key: str | None = Field(
        default=None, validation_alias="OPENROUTER_API_KEY", description="OpenRouter API key."
    )
    fireworks_api_key: str | None = Field(
        default=None, validation_alias="FIREWORKS_API_KEY", description="Fireworks AI API key."
    )

    @property
    def is_sqlite(self) -> bool:
        """Return True when the configured database is SQLite."""
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


__all__ = ["Settings", "get_settings"]
