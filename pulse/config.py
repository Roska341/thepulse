"""Runtime configuration loaded from environment / .env."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Process-wide settings.

    Read once at startup. The same object is handed to adapters (for the
    polite User-Agent) and to the judge (for the API key and budget cap), so
    the future server wires this from its own environment with no code change.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    anthropic_api_key: str | None = Field(default=None)
    max_llm_usd_per_day: Decimal = Field(default=Decimal("2.00"))
    database_url: str = Field(default="sqlite:///pulse.db")

    contact_email: str = Field(default="unknown@example.com")
    user_agent: str = Field(
        default="ThePulseBot/0.1 (+mailto:unknown@example.com)"
    )

    # Free-but-keyed sources. Absent -> the adapter stays disabled.
    ph_token: str | None = Field(default=None)
    reddit_client_id: str | None = Field(default=None)
    reddit_client_secret: str | None = Field(default=None)
    reddit_user_agent: str | None = Field(default=None)
    ch_api_key: str | None = Field(default=None)


def get_settings(**overrides: object) -> Settings:
    """Build a Settings instance, allowing per-call overrides (used by the CLI)."""
    return Settings(**overrides)  # type: ignore[arg-type]
