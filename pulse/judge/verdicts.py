"""Persist a judge verdict + its cost. Every call is recorded, including failures."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from pulse.db import repo
from pulse.judge.cost import Usage, cost_usd


def persist_verdict(
    session: Session,
    *,
    raw_signal_id: int,
    stage: int,
    model: str,
    usage: Usage,
    verdict: BaseModel | None,
) -> Decimal:
    """Record one judge call and return its USD cost."""
    cost = cost_usd(model, usage)
    repo.record_verdict(
        session,
        raw_signal_id=raw_signal_id,
        stage=stage,
        model=model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_tokens=usage.cache_read_tokens,
        cost_usd=cost,
        verdict=verdict.model_dump(mode="json") if verdict is not None else None,
    )
    return cost
