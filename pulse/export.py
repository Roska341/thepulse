"""Serialize a scrape pass (summary + published signals + quarantine) to JSON."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from pulse.db.schema import JudgeVerdict, Quarantine, RawSignalRow, Signal

if TYPE_CHECKING:
    from pulse.orchestrator import RunReport


def resolve_export_path(
    value: str | None, now: datetime, *, suffix: str = ".json"
) -> Path | None:
    """Turn a --json/--md value into a concrete file path.

    A value ending in *suffix* is used as-is; anything else is treated as a
    directory and gets a timestamped filename. Parent folders are created.
    """
    if not value:
        return None
    if value.endswith(suffix):
        path = Path(value)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    folder = Path(value)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"scrape-{now:%Y%m%dT%H%M%SZ}{suffix}"


def _latest_verdict(session: Session, raw_signal_id: int) -> dict | None:
    row = session.scalars(
        select(JudgeVerdict)
        .where(JudgeVerdict.raw_signal_id == raw_signal_id)
        .order_by(desc(JudgeVerdict.stage), desc(JudgeVerdict.id))
        .limit(1)
    ).first()
    return row.verdict if row else None


def build_run_export(session: Session, report: "RunReport", since: datetime) -> dict:
    """Build a JSON-serializable snapshot of everything this pass produced."""
    signals = session.scalars(
        select(Signal).where(Signal.created_at >= since).order_by(Signal.created_at)
    ).all()

    signal_dicts = []
    for s in signals:
        raw = session.get(RawSignalRow, s.raw_signal_id)
        company = s.entities[0].canonical_name if s.entities else (
            raw.company_name_raw if raw else None
        )
        signal_dicts.append(
            {
                "id": s.id,
                "source_id": s.source_id,
                "title": s.title,
                "summary": s.summary,
                "company": company,
                "url": raw.url if raw else None,
                "signal_type": s.signal_type,
                "region": s.region,
                "categories": s.categories,
                "content_quality": s.content_quality,
                "confidence": float(s.confidence) if s.confidence is not None else None,
                "decided_by_stage": s.decided_by_stage,
                "published_at": s.published_at.isoformat() if s.published_at else None,
                "verdict": _latest_verdict(session, s.raw_signal_id),
            }
        )

    quarantined = session.scalars(
        select(Quarantine).where(Quarantine.created_at >= since)
    ).all()
    quarantine_dicts = []
    for q in quarantined:
        raw = session.get(RawSignalRow, q.raw_signal_id)
        quarantine_dicts.append(
            {
                "raw_signal_id": q.raw_signal_id,
                "reason": q.reason,
                "stage": q.stage,
                "title": raw.title if raw else None,
                "url": raw.url if raw else None,
            }
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "published": report.total_published,
            "quarantined": report.total_quarantined,
            "rejected": report.total_rejected,
            "stage1_calls": report.stage1_calls,
            "stage2_calls": report.stage2_calls,
            "spend_usd": str(report.spend),
            "budget_cap_usd": str(report.budget_cap),
            "budget_capped": report.budget_capped,
            "sources": [
                {
                    "source_id": s.source_id,
                    "fetched": s.fetched,
                    "candidates": s.candidates,
                    "published": s.published,
                    "quarantined": s.quarantined,
                    "rejected": s.rejected,
                    "error": s.error,
                }
                for s in report.sources
            ],
        },
        "signals": signal_dicts,
        "quarantine": quarantine_dicts,
    }


def write_run_export(session: Session, report: "RunReport", since: datetime, path: Path) -> Path:
    """Build and write the export to *path*. Returns the path written."""
    data = build_run_export(session, report, since)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
