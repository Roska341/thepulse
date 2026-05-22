"""Stage 0: deterministic, free validation. Kills the obvious junk before any LLM call."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from pulse.db.schema import RawSignalRow
from pulse.models.raw_signal import RawSignal
from pulse.util.text import jaccard_similarity, normalize_name

MIN_PUBLISHED = datetime(2025, 1, 1, tzinfo=timezone.utc)
MAX_FUTURE = timedelta(hours=1)
FUNDING_MIN = 1_000
FUNDING_MAX = 100_000_000_000
NAME_DEDUP_THRESHOLD = 0.85


class Stage0Action(StrEnum):
    PASS = "pass"
    QUARANTINE = "quarantine"
    REJECT = "reject"


@dataclass
class Stage0Result:
    action: Stage0Action
    reason: str | None = None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def evaluate(
    row: RawSignalRow,
    raw: RawSignal,
    session: Session,
    *,
    now: datetime,
    enabled_source_ids: set[str],
    freshness_hours: int = 24,
    fuzzy_days: int = 7,
) -> Stage0Result:
    """Decide an item's fate using only local data. No network, no LLM."""
    if raw.source_id not in enabled_source_ids:
        return Stage0Result(Stage0Action.REJECT, "source not in allowlist")

    pub = _aware(raw.published_at)
    if pub < MIN_PUBLISHED or pub > now + MAX_FUTURE:
        return Stage0Result(Stage0Action.QUARANTINE, "published_at date out of range")

    name = (raw.company_name_raw or "").strip()
    if name:
        if not 2 <= len(name) <= 200:
            return Stage0Result(Stage0Action.QUARANTINE, "company name length")
        if name.isupper() and any(c.isalpha() for c in name):
            return Stage0Result(Stage0Action.QUARANTINE, "company name all caps")
        if name.replace(" ", "").isdigit():
            return Stage0Result(Stage0Action.QUARANTINE, "company name all numeric")

    amount = raw.extra.get("funding_amount_usd")
    if amount is not None:
        try:
            amt = float(amount)
        except (TypeError, ValueError):
            return Stage0Result(Stage0Action.QUARANTINE, "funding amount not numeric")
        if amt < FUNDING_MIN or amt > FUNDING_MAX:
            return Stage0Result(Stage0Action.QUARANTINE, "funding amount implausible")

    if pub < now - timedelta(hours=freshness_hours):
        return Stage0Result(Stage0Action.REJECT, "outside freshness window")

    if name:
        norm = normalize_name(name)
        since = (now - timedelta(days=fuzzy_days)).replace(tzinfo=None)
        others = session.scalars(
            select(RawSignalRow).where(
                RawSignalRow.id != row.id,
                RawSignalRow.created_at >= since,
            )
        ).all()
        for other in others:
            if not other.company_name_raw:
                continue
            sim = jaccard_similarity(norm, normalize_name(other.company_name_raw))
            if sim >= NAME_DEDUP_THRESHOLD:
                return Stage0Result(Stage0Action.REJECT, "fuzzy duplicate name")

    return Stage0Result(Stage0Action.PASS)
