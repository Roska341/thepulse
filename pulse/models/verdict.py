"""LLM judge output models (spec-exact) and the shared enums."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class SignalType(StrEnum):
    LAUNCH = "launch"
    FUNDED = "funded"
    GREW = "grew"
    CLOSED = "closed"
    DEAL = "deal"
    OTHER = "other"


class Region(StrEnum):
    LATAM = "latam"
    USA = "usa"
    EUROPE = "europe"
    GLOBAL = "global"


# Signal types that are always escalated to Stage 2 regardless of confidence.
FORCED_ESCALATION_TYPES: frozenset[SignalType] = frozenset(
    {SignalType.FUNDED, SignalType.CLOSED}
)


class SignalVerdict(BaseModel):
    """Per-item structured verdict returned by a judge stage."""

    extraction_ok: bool
    extraction_confidence: float = Field(ge=0, le=1)
    is_real_startup: bool
    is_real_startup_reason: str = Field(max_length=200)
    is_new_company: bool
    is_new_company_reason: str = Field(max_length=200)
    company_name: str = Field(
        max_length=200,
        description="The startup/product name; best effort, 'Unknown' if not derivable.",
    )
    summary: str = Field(
        max_length=280,
        description="One-line description of what the company does or the event.",
    )
    signal_type: SignalType
    region: Region
    categories: list[str] = Field(max_length=5)
    content_quality: Literal["low", "mid", "high"]


class BatchVerdict(BaseModel):
    """Stage 1 returns up to five verdicts in a single batched call."""

    items: list[SignalVerdict] = Field(min_length=1, max_length=5)
