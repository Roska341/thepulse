"""JSON export of a scrape pass."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from pulse.db import repo
from pulse.export import build_run_export, resolve_export_path
from pulse.models.verdict import SignalVerdict
from pulse.orchestrator import RunReport, SourceReport

EPOCH = datetime(2000, 1, 1)


def _v(**over):
    base = dict(
        extraction_ok=True,
        extraction_confidence=0.91,
        is_real_startup=True,
        is_real_startup_reason="Named launch.",
        is_new_company=True,
        is_new_company_reason="brand-new company, first public appearance",
        company_name="Acme",
        summary="Acme launched a developer tool.",
        signal_type="launch",
        region="usa",
        categories=["ai", "devtools"],
        content_quality="high",
    )
    base.update(over)
    return SignalVerdict(**base)


def test_build_run_export_includes_published_signals(session, make_raw):
    row, _ = repo.upsert_raw_signal(session, make_raw(company_name_raw="Acme"))
    session.flush()
    repo.record_verdict(
        session, raw_signal_id=row.id, stage=1, model="haiku",
        input_tokens=10, output_tokens=5, cached_tokens=0,
        cost_usd=Decimal("0.001"), verdict={"signal_type": "launch"},
    )
    repo.publish_signal(
        session, raw_signal_id=row.id, source_id="hackernews", title=row.title,
        summary="Acme launched.", verdict=_v(), decided_by_stage=1,
        published_at=datetime(2026, 5, 1, tzinfo=timezone.utc), company_name="Acme",
    )
    session.flush()

    report = RunReport(
        sources=[SourceReport(source_id="hackernews", fetched=1, candidates=1, published=1)],
        stage1_calls=1, spend=Decimal("0.001"), budget_cap=Decimal("2.00"),
    )
    data = build_run_export(session, report, since=EPOCH)

    assert data["summary"]["published"] == 1
    assert data["summary"]["stage1_calls"] == 1
    assert data["summary"]["spend_usd"] == "0.001"
    assert len(data["signals"]) == 1

    sig = data["signals"][0]
    assert sig["signal_type"] == "launch"
    assert sig["company"] == "Acme"
    assert sig["region"] == "usa"
    assert sig["categories"] == ["ai", "devtools"]
    assert sig["url"].startswith("https://")
    assert sig["decided_by_stage"] == 1

    # fully JSON-serializable
    json.dumps(data)


def test_build_run_export_includes_quarantine(session, make_raw):
    row, _ = repo.upsert_raw_signal(session, make_raw())
    session.flush()
    repo.quarantine_item(session, raw_signal_id=row.id, reason="bad date", stage=0)
    session.flush()

    report = RunReport(sources=[], budget_cap=Decimal("2.00"))
    data = build_run_export(session, report, since=EPOCH)
    assert len(data["quarantine"]) == 1
    assert data["quarantine"][0]["reason"] == "bad date"


def test_resolve_export_path_explicit_file(tmp_path):
    target = tmp_path / "nested" / "out.json"
    p = resolve_export_path(str(target), datetime(2026, 5, 20, 12, 0))
    assert p == target
    assert p.parent.exists()


def test_resolve_export_path_directory_gets_timestamped_file(tmp_path):
    p = resolve_export_path(str(tmp_path / "runs"), datetime(2026, 5, 20, 12, 0))
    assert p.parent.exists()
    assert p.name.startswith("scrape-")
    assert p.suffix == ".json"


def test_resolve_export_path_none_returns_none():
    assert resolve_export_path(None, datetime.now()) is None
