"""The schema every adapter must produce (validation Layer 1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class RawSignal(BaseModel):
    """A single scraped item, pre-validation.

    Constructed inside each adapter, so a ``ValidationError`` here means an
    adapter bug (the orchestrator logs it loud and records an errored run).
    ``extra="forbid"`` surfaces stray fields instead of silently dropping them.
    """

    model_config = ConfigDict(extra="forbid")

    source_id: str
    source_item_id: str
    url: HttpUrl
    title: str = Field(min_length=3, max_length=300)
    body: str | None = Field(default=None, max_length=10_000)
    company_name_raw: str | None = None
    published_at: datetime
    scraped_at: datetime
    raw_html_snippet: str | None = None  # first ~500 chars for judge audit
    extra: dict[str, Any] = Field(default_factory=dict)
