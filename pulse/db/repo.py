"""Repository functions: the only module that touches ORM rows directly.

Swapping SQLite for Postgres changes the engine URL and (later) the fuzzy-dedup
query; these signatures stay put, which is what keeps the pipeline portable.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pulse.db.schema import (
    AdapterRun,
    Entity,
    JudgeVerdict,
    Quarantine,
    RawSignalRow,
    Signal,
    SignalEntity,
    Source,
)
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import SignalVerdict
from pulse.util.text import jaccard_similarity, normalize_name
from pulse.util.urls import url_sha256

ENTITY_MATCH_THRESHOLD = 0.92


def _naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def upsert_source(
    session: Session,
    *,
    id: str,
    name: str | None = None,
    cadence: str = "manual",
    status: str = "active",
    requires_credentials: bool = False,
    enabled: bool = True,
    region: str | None = None,
    contact: str | None = None,
) -> Source:
    """Insert or update a source registry row. Returns the row."""
    existing = session.get(Source, id)
    if existing is not None:
        existing.name = name or existing.name
        existing.cadence = cadence
        existing.status = status
        existing.requires_credentials = requires_credentials
        existing.enabled = enabled
        existing.region = region
        existing.contact = contact
        session.flush()
        return existing
    src = Source(
        id=id,
        name=name or id,
        cadence=cadence,
        status=status,
        requires_credentials=requires_credentials,
        enabled=enabled,
        region=region,
        contact=contact,
    )
    session.add(src)
    session.flush()
    return src


def upsert_raw_signal(
    session: Session, raw: RawSignal
) -> tuple[RawSignalRow, bool]:
    """Insert a raw signal idempotently. Returns (row, created)."""
    url_hash = url_sha256(str(raw.url))
    existing = session.scalar(
        select(RawSignalRow).where(
            RawSignalRow.source_id == raw.source_id,
            RawSignalRow.url_hash == url_hash,
        )
    )
    if existing is not None:
        return existing, False

    row = RawSignalRow(
        source_id=raw.source_id,
        source_item_id=raw.source_item_id,
        url=str(raw.url),
        url_hash=url_hash,
        title=raw.title,
        body=raw.body,
        company_name_raw=raw.company_name_raw,
        published_at=_naive_utc(raw.published_at),
        scraped_at=_naive_utc(raw.scraped_at),
        raw_html_snippet=raw.raw_html_snippet,
        extra=raw.extra,
    )
    session.add(row)
    session.flush()
    return row, True


def start_run(session: Session, source_id: str) -> AdapterRun:
    run = AdapterRun(source_id=source_id, status="running")
    session.add(run)
    session.flush()
    return run


def finish_run(
    session: Session,
    run: AdapterRun,
    *,
    status: str,
    items_found: int = 0,
    items_published: int = 0,
    items_quarantined: int = 0,
    items_rejected: int = 0,
    error: str | None = None,
) -> AdapterRun:
    run.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
    run.status = status
    run.items_found = items_found
    run.items_published = items_published
    run.items_quarantined = items_quarantined
    run.items_rejected = items_rejected
    run.error = error
    session.flush()
    return run


def record_verdict(
    session: Session,
    *,
    raw_signal_id: int,
    stage: int,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int,
    cost_usd: Decimal,
    verdict: dict[str, Any] | None,
) -> JudgeVerdict:
    row = JudgeVerdict(
        raw_signal_id=raw_signal_id,
        stage=stage,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        cost_usd=cost_usd,
        verdict=verdict,
    )
    session.add(row)
    session.flush()
    return row


def find_or_create_entity(
    session: Session, company_name: str, *, domain: str | None = None
) -> Entity:
    """Exact normalized match, then trigram match >= 0.92, else a new entity."""
    norm = normalize_name(company_name)
    exact = session.scalar(
        select(Entity).where(Entity.normalized_name == norm)
    )
    if exact is not None:
        return exact

    for candidate in session.scalars(select(Entity)).all():
        if jaccard_similarity(norm, candidate.normalized_name) >= ENTITY_MATCH_THRESHOLD:
            candidate.multi_source = True
            return candidate

    entity = Entity(
        canonical_name=company_name.strip(),
        normalized_name=norm,
        canonical_domain=domain,
    )
    session.add(entity)
    session.flush()
    return entity


def publish_signal(
    session: Session,
    *,
    raw_signal_id: int,
    source_id: str,
    title: str,
    summary: str | None,
    verdict: SignalVerdict,
    decided_by_stage: int,
    published_at: datetime,
    company_name: str | None,
) -> Signal:
    sig = Signal(
        raw_signal_id=raw_signal_id,
        source_id=source_id,
        title=title,
        summary=summary,
        signal_type=verdict.signal_type.value,
        region=verdict.region.value,
        categories=list(verdict.categories),
        content_quality=verdict.content_quality,
        confidence=verdict.extraction_confidence,
        decided_by_stage=decided_by_stage,
        published_at=_naive_utc(published_at),
    )
    session.add(sig)
    session.flush()

    if company_name and company_name.strip():
        entity = find_or_create_entity(session, company_name)
        session.add(SignalEntity(signal_id=sig.id, entity_id=entity.id))
        session.flush()

    return sig


def quarantine_item(
    session: Session, *, raw_signal_id: int, reason: str, stage: int
) -> Quarantine:
    q = Quarantine(raw_signal_id=raw_signal_id, reason=reason, stage=stage)
    session.add(q)
    session.flush()
    return q


def day_spend(session: Session, day: date | None = None) -> Decimal:
    """Total LLM cost recorded for the given UTC date (today by default)."""
    if day is None:
        day = datetime.now(timezone.utc).date()
    start = datetime(day.year, day.month, day.day)
    end = start + timedelta(days=1)
    total = session.scalar(
        select(func.coalesce(func.sum(JudgeVerdict.cost_usd), 0)).where(
            JudgeVerdict.created_at >= start,
            JudgeVerdict.created_at < end,
        )
    )
    return Decimal(str(total))
