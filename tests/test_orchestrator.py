"""End-to-end pipeline pass with fakes: no network, no Anthropic."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from pulse.config import Settings
from pulse.db import repo
from pulse.db.schema import JudgeVerdict, Quarantine, Signal
from pulse.judge.cost import SONNET, BudgetGuard
from pulse.models.verdict import SignalVerdict
from pulse.orchestrator import run_scrape_pass
from tests.fakes import FakeAdapter, StubCascade

NOW = datetime.now(timezone.utc)


def _count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def _verdict(**over):
    base = dict(
        extraction_ok=True,
        extraction_confidence=0.95,
        is_real_startup=True,
        is_real_startup_reason="ok",
        is_new_company=True,
        is_new_company_reason="brand-new company, first public appearance",
        company_name="Acme",
        summary="Acme did a thing.",
        signal_type="launch",
        region="usa",
        categories=["ai"],
        content_quality="high",
    )
    base.update(over)
    return SignalVerdict(**base)


def _signals(make_raw):
    return [
        make_raw(url="https://x.com/a", company_name_raw="Acme",
                 title="Acme launches a tool", published_at=NOW - timedelta(hours=1)),
        make_raw(url="https://x.com/b", company_name_raw="Beta",
                 title="Beta raises a round", published_at=NOW - timedelta(hours=1)),
        make_raw(url="https://x.com/c", company_name_raw="Gamma",
                 title="Gamma garbage nav text", published_at=NOW - timedelta(hours=1)),
    ]


def _stub_batch(row):
    t = row.title.lower()
    if "garbage" in t:
        return _verdict(extraction_ok=False, extraction_confidence=0.9)
    if "raises" in t:
        return _verdict(signal_type="funded", extraction_confidence=0.99)
    return _verdict(signal_type="launch", extraction_confidence=0.95)


def test_full_cascade_routes_each_item(session, make_raw):
    adapter = FakeAdapter("hackernews", _signals(make_raw))
    cascade = StubCascade(_stub_batch, one_fn=lambda r: _verdict(signal_type="funded"))
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(
        run_scrape_pass(
            session,
            adapters=[adapter],
            settings=Settings(),
            cascade=cascade,
            budget_guard=guard,
            now=NOW,
        )
    )

    assert report.sources[0].fetched == 3
    assert report.sources[0].candidates == 3
    assert report.total_published == 2  # launch (s1) + funded->stage2 (s2)
    assert report.total_quarantined == 1  # garbage
    assert report.stage1_calls == 1
    assert report.stage2_calls == 1
    assert _count(session, Signal) == 2
    assert _count(session, Quarantine) == 1
    # s1: 1 verdict, s2: 2 verdicts (stage1+stage2), s3: 1 verdict
    assert _count(session, JudgeVerdict) == 4
    assert report.spend > Decimal("0")


def test_no_llm_publishes_on_stage0(session, make_raw):
    adapter = FakeAdapter("hackernews", _signals(make_raw))
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(
        run_scrape_pass(
            session,
            adapters=[adapter],
            settings=Settings(),
            cascade=None,
            budget_guard=guard,
            no_llm=True,
            now=NOW,
        )
    )

    assert report.total_published == 3
    assert _count(session, JudgeVerdict) == 0
    assert report.spend == Decimal("0")


def test_budget_cap_blocks_stage2_and_passes_through(session, make_raw):
    # Pre-seed today's spend above the cap.
    seed, _ = repo.upsert_raw_signal(session, make_raw(url="https://x.com/seed"))
    session.flush()
    repo.record_verdict(
        session, raw_signal_id=seed.id, stage=2, model=SONNET,
        input_tokens=0, output_tokens=0, cached_tokens=0,
        cost_usd=Decimal("2.50"), verdict=None,
    )
    session.flush()

    funded = [
        make_raw(url="https://x.com/funded", company_name_raw="Delta",
                 title="Delta raises a round", published_at=NOW - timedelta(hours=1))
    ]
    adapter = FakeAdapter("hackernews", funded)
    cascade = StubCascade(lambda r: _verdict(signal_type="funded", extraction_confidence=0.99))
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(
        run_scrape_pass(
            session, adapters=[adapter], settings=Settings(),
            cascade=cascade, budget_guard=guard, now=NOW,
        )
    )

    assert report.budget_capped is True
    assert report.stage2_calls == 0
    assert report.total_published == 1  # passed through on Stage 1 verdict


def test_confident_non_debut_is_rejected_not_escalated(session, make_raw):
    raw = [make_raw(url="https://x.com/bigco", company_name_raw="BigCo",
                    title="BigCo ships a feature", published_at=NOW - timedelta(hours=1))]
    adapter = FakeAdapter("hackernews", raw)
    # Confident, real startup, but NOT a new company -> route_stage1 REJECTED.
    cascade = StubCascade(lambda r: _verdict(is_new_company=False, extraction_confidence=0.99))
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(run_scrape_pass(
        session, adapters=[adapter], settings=Settings(),
        cascade=cascade, budget_guard=guard, now=NOW,
    ))

    assert report.total_published == 0
    assert report.total_rejected == 1
    assert report.stage2_calls == 0  # rejected at Stage 1, never escalated


def test_stage2_non_debut_is_rejected(session, make_raw):
    raw = [make_raw(url="https://x.com/seriesa", company_name_raw="Mature",
                    title="Mature raises Series B", published_at=NOW - timedelta(hours=1))]
    adapter = FakeAdapter("hackernews", raw)
    # funded -> forced escalation to Stage 2; Stage 2 says not a new company -> REJECTED.
    cascade = StubCascade(
        lambda r: _verdict(signal_type="funded", extraction_confidence=0.99),
        one_fn=lambda r: _verdict(signal_type="funded", is_new_company=False, extraction_confidence=0.99),
    )
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(run_scrape_pass(
        session, adapters=[adapter], settings=Settings(),
        cascade=cascade, budget_guard=guard, now=NOW,
    ))

    assert report.stage2_calls == 1
    assert report.total_published == 0
    assert report.total_rejected == 1


def test_budget_cap_does_not_publish_non_debut(session, make_raw):
    # Pre-seed today's spend above the cap so Stage 2 is blocked.
    seed, _ = repo.upsert_raw_signal(session, make_raw(url="https://x.com/seed2"))
    session.flush()
    repo.record_verdict(
        session, raw_signal_id=seed.id, stage=2, model=SONNET,
        input_tokens=0, output_tokens=0, cached_tokens=0,
        cost_usd=Decimal("2.50"), verdict=None,
    )
    session.flush()

    raw = [make_raw(url="https://x.com/funded2", company_name_raw="Late",
                    title="Late raises Series C", published_at=NOW - timedelta(hours=1))]
    adapter = FakeAdapter("hackernews", raw)
    # funded -> wants Stage 2, but budget-capped; Stage 1 says NOT a new company.
    cascade = StubCascade(lambda r: _verdict(signal_type="funded", is_new_company=False, extraction_confidence=0.99))
    guard = BudgetGuard(session, Decimal("2.00"))

    report = asyncio.run(run_scrape_pass(
        session, adapters=[adapter], settings=Settings(),
        cascade=cascade, budget_guard=guard, now=NOW,
    ))

    assert report.budget_capped is True
    assert report.stage2_calls == 0
    assert report.total_published == 0  # non-debut must NOT leak through under budget cap


def test_rerun_is_idempotent(session, make_raw):
    adapter = FakeAdapter("hackernews", _signals(make_raw))
    guard = BudgetGuard(session, Decimal("2.00"))
    kw = dict(adapters=[adapter], settings=Settings(), cascade=None,
              budget_guard=guard, no_llm=True, now=NOW)

    first = asyncio.run(run_scrape_pass(session, **kw))
    second = asyncio.run(run_scrape_pass(session, **kw))

    assert first.total_published == 3
    assert second.total_published == 0
    assert second.total_rejected == 3  # all URLs already seen
    assert _count(session, Signal) == 3
