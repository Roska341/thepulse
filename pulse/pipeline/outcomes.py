"""Terminal outcomes and the cascade routing rules (pure, no I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from pulse.judge.cost import Usage
from pulse.models.verdict import FORCED_ESCALATION_TYPES, SignalVerdict

CONFIDENCE_THRESHOLD = 0.85


class Outcome(StrEnum):
    PUBLISHED = "published"
    QUARANTINED = "quarantined"
    REJECTED = "rejected"
    ESCALATED = "escalated"  # non-terminal: send to Stage 2


@dataclass
class JudgeOutput:
    """One stage's structured verdict plus the usage attributed to that item."""

    verdict: SignalVerdict
    model: str
    usage: Usage


def needs_stage2(verdict: SignalVerdict) -> bool:
    """Forced for funded/closed signals, or when Stage 1 confidence is below threshold."""
    return (
        verdict.signal_type in FORCED_ESCALATION_TYPES
        or verdict.extraction_confidence < CONFIDENCE_THRESHOLD
    )


def route_stage1(verdict: SignalVerdict) -> Outcome:
    """Quarantine broken extractions and reject non-startups; otherwise escalate
    when uncertain. Confident items publish only if they are a new-company debut,
    so confident established-company news is rejected here rather than published."""
    if not verdict.extraction_ok:
        return Outcome.QUARANTINED
    if not verdict.is_real_startup:
        return Outcome.REJECTED
    if needs_stage2(verdict):
        return Outcome.ESCALATED
    return Outcome.PUBLISHED if verdict.is_new_company else Outcome.REJECTED


def route_stage2(verdict: SignalVerdict) -> Outcome:
    """Final verdict: quarantine broken extractions, reject anything that is not a
    real-startup debut, and publish the rest. Only debuts reach the signals store."""
    if not verdict.extraction_ok:
        return Outcome.QUARANTINED
    if not verdict.is_real_startup or not verdict.is_new_company:
        return Outcome.REJECTED
    return Outcome.PUBLISHED
