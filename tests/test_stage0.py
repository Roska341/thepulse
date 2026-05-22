"""Stage 0 deterministic validation."""

from datetime import datetime, timedelta, timezone

import pytest

from pulse.db import repo
from pulse.pipeline.stage0 import Stage0Action, evaluate

NOW = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
ENABLED = {"hackernews", "techcrunch"}


def _insert_and_eval(session, make_raw, *, freshness_hours=24, **over):
    raw = make_raw(**over)
    row, _ = repo.upsert_raw_signal(session, raw)
    session.flush()
    return evaluate(
        row,
        raw,
        session,
        now=NOW,
        enabled_source_ids=ENABLED,
        freshness_hours=freshness_hours,
    )


def test_clean_item_passes(session, make_raw):
    res = _insert_and_eval(
        session, make_raw, published_at=NOW - timedelta(hours=1)
    )
    assert res.action is Stage0Action.PASS


def test_source_not_in_allowlist_rejected(session, make_raw):
    res = evaluate(
        *_row(session, make_raw, source_id="techcrunch", published_at=NOW),
        session,
        now=NOW,
        enabled_source_ids={"hackernews"},
        freshness_hours=24,
    )
    assert res.action is Stage0Action.REJECT


def test_pre_2020_date_quarantined(session, make_raw):
    res = _insert_and_eval(
        session, make_raw, published_at=datetime(2019, 1, 1, tzinfo=timezone.utc)
    )
    assert res.action is Stage0Action.QUARANTINE
    assert "date" in res.reason


def test_far_future_date_quarantined(session, make_raw):
    res = _insert_and_eval(
        session, make_raw, published_at=NOW + timedelta(hours=2)
    )
    assert res.action is Stage0Action.QUARANTINE


def test_all_caps_name_quarantined(session, make_raw):
    res = _insert_and_eval(
        session,
        make_raw,
        company_name_raw="ACME CORP",
        published_at=NOW - timedelta(hours=1),
    )
    assert res.action is Stage0Action.QUARANTINE


def test_all_numeric_name_quarantined(session, make_raw):
    res = _insert_and_eval(
        session,
        make_raw,
        company_name_raw="12345",
        published_at=NOW - timedelta(hours=1),
    )
    assert res.action is Stage0Action.QUARANTINE


def test_one_char_name_quarantined(session, make_raw):
    res = _insert_and_eval(
        session, make_raw, company_name_raw="A", published_at=NOW - timedelta(hours=1)
    )
    assert res.action is Stage0Action.QUARANTINE


def test_implausible_funding_quarantined(session, make_raw):
    res = _insert_and_eval(
        session,
        make_raw,
        extra={"funding_amount_usd": 500},
        published_at=NOW - timedelta(hours=1),
    )
    assert res.action is Stage0Action.QUARANTINE
    assert "funding" in res.reason


def test_old_item_outside_freshness_rejected(session, make_raw):
    res = _insert_and_eval(
        session, make_raw, published_at=NOW - timedelta(hours=48), freshness_hours=24
    )
    assert res.action is Stage0Action.REJECT
    assert "freshness" in res.reason


def test_fuzzy_duplicate_within_window_rejected(session, make_raw):
    first = _insert_and_eval(
        session,
        make_raw,
        url="https://a.com/1",
        company_name_raw="Acme Robotics",
        published_at=NOW - timedelta(hours=1),
    )
    assert first.action is Stage0Action.PASS

    second = _insert_and_eval(
        session,
        make_raw,
        url="https://a.com/2",
        company_name_raw="Acme Robotics Inc.",
        published_at=NOW - timedelta(hours=1),
    )
    assert second.action is Stage0Action.REJECT
    assert "duplicate" in second.reason


def _row(session, make_raw, **over):
    raw = make_raw(**over)
    row, _ = repo.upsert_raw_signal(session, raw)
    session.flush()
    return row, raw
