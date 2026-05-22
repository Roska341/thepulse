"""DB layer: idempotency, cost accounting, publish/quarantine."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select

from pulse.db import repo
from pulse.db.schema import Entity, Quarantine, RawSignalRow, Signal, SignalEntity
from pulse.models.verdict import SignalVerdict


def _count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def _verdict(**over):
    base = dict(
        extraction_ok=True,
        extraction_confidence=0.9,
        is_real_startup=True,
        is_real_startup_reason="Named company, clear launch.",
        is_new_company=True,
        is_new_company_reason="brand-new company, first public appearance",
        company_name="Acme",
        summary="Acme launched a tool.",
        signal_type="launch",
        region="usa",
        categories=["ai"],
        content_quality="high",
    )
    base.update(over)
    return SignalVerdict(**base)


class TestIdempotency:
    def test_same_url_inserts_once(self, session, make_raw):
        raw = make_raw()
        row1, created1 = repo.upsert_raw_signal(session, raw)
        session.flush()
        row2, created2 = repo.upsert_raw_signal(session, raw)
        session.flush()

        assert created1 is True
        assert created2 is False
        assert row1.id == row2.id
        assert _count(session, RawSignalRow) == 1

    def test_equivalent_urls_collapse(self, session, make_raw):
        repo.upsert_raw_signal(session, make_raw(url="https://example.com/launch"))
        session.flush()
        _, created = repo.upsert_raw_signal(
            session, make_raw(url="HTTPS://Example.com/launch/#top")
        )
        session.flush()
        assert created is False
        assert _count(session, RawSignalRow) == 1

    def test_different_source_same_url_kept_separate(self, session, make_raw):
        repo.upsert_raw_signal(session, make_raw(source_id="hackernews"))
        repo.upsert_raw_signal(session, make_raw(source_id="techcrunch"))
        session.flush()
        assert _count(session, RawSignalRow) == 2


class TestDaySpend:
    def test_sums_todays_costs(self, session, make_raw):
        row, _ = repo.upsert_raw_signal(session, make_raw())
        session.flush()
        repo.record_verdict(
            session,
            raw_signal_id=row.id,
            stage=1,
            model="haiku",
            input_tokens=100,
            output_tokens=50,
            cached_tokens=0,
            cost_usd=Decimal("0.01"),
            verdict={"extraction_ok": True},
        )
        repo.record_verdict(
            session,
            raw_signal_id=row.id,
            stage=2,
            model="sonnet",
            input_tokens=200,
            output_tokens=80,
            cached_tokens=0,
            cost_usd=Decimal("0.05"),
            verdict={"extraction_ok": True},
        )
        session.flush()
        assert repo.day_spend(session) == Decimal("0.06")

    def test_zero_when_no_verdicts(self, session):
        assert repo.day_spend(session) == Decimal("0")


class TestPublish:
    def test_publish_creates_signal_and_links_entity(self, session, make_raw):
        row, _ = repo.upsert_raw_signal(session, make_raw(company_name_raw="Acme"))
        session.flush()
        sig = repo.publish_signal(
            session,
            raw_signal_id=row.id,
            source_id=row.source_id,
            title=row.title,
            summary="Acme launched a robot.",
            verdict=_verdict(),
            decided_by_stage=1,
            published_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
            company_name="Acme",
        )
        session.flush()
        assert _count(session, Signal) == 1
        assert _count(session, Entity) == 1
        assert _count(session, SignalEntity) == 1
        assert sig.signal_type == "launch"
        assert sig.confidence == 0.9

    def test_second_signal_same_company_reuses_entity(self, session, make_raw):
        r1, _ = repo.upsert_raw_signal(session, make_raw(url="https://a.com/1"))
        r2, _ = repo.upsert_raw_signal(session, make_raw(url="https://a.com/2"))
        session.flush()
        for r in (r1, r2):
            repo.publish_signal(
                session,
                raw_signal_id=r.id,
                source_id=r.source_id,
                title=r.title,
                summary="x",
                verdict=_verdict(),
                decided_by_stage=1,
                published_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
                company_name="Acme Inc.",
            )
        session.flush()
        assert _count(session, Signal) == 2
        assert _count(session, Entity) == 1
        assert _count(session, SignalEntity) == 2


class TestQuarantine:
    def test_quarantine_item(self, session, make_raw):
        row, _ = repo.upsert_raw_signal(session, make_raw())
        session.flush()
        q = repo.quarantine_item(
            session, raw_signal_id=row.id, reason="bad date", stage=0
        )
        session.flush()
        assert _count(session, Quarantine) == 1
        assert q.reason == "bad date"
        assert q.resolved is False
