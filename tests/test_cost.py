"""Cost accounting and the daily budget guard."""

from decimal import Decimal

import pytest

from pulse.db import repo
from pulse.judge.cost import (
    HAIKU,
    SONNET,
    BudgetGuard,
    Usage,
    cost_usd,
)


class TestCostUsd:
    def test_haiku_input_one_mtok_is_one_dollar(self):
        assert cost_usd(HAIKU, Usage(input_tokens=1_000_000)) == Decimal("1.000000")

    def test_haiku_output_one_mtok_is_five_dollars(self):
        assert cost_usd(HAIKU, Usage(output_tokens=1_000_000)) == Decimal("5.000000")

    def test_sonnet_pricing(self):
        cost = cost_usd(
            SONNET, Usage(input_tokens=1_000_000, output_tokens=1_000_000)
        )
        assert cost == Decimal("18.000000")  # $3 in + $15 out

    def test_cache_read_is_one_tenth_input(self):
        assert cost_usd(
            HAIKU, Usage(cache_read_tokens=1_000_000)
        ) == Decimal("0.100000")

    def test_zero_usage_is_zero(self):
        assert cost_usd(HAIKU, Usage()) == Decimal("0.000000")


class TestBudgetGuard:
    def _spend(self, session, make_raw, amount: str):
        row, _ = repo.upsert_raw_signal(session, make_raw())
        session.flush()
        repo.record_verdict(
            session,
            raw_signal_id=row.id,
            stage=2,
            model=SONNET,
            input_tokens=0,
            output_tokens=0,
            cached_tokens=0,
            cost_usd=Decimal(amount),
            verdict=None,
        )
        session.flush()

    def test_under_cap_allows_stage2(self, session):
        guard = BudgetGuard(session, cap=Decimal("2.00"))
        assert guard.can_run_stage2() is True
        assert guard.remaining() == Decimal("2.00")

    def test_over_cap_blocks_stage2(self, session, make_raw):
        self._spend(session, make_raw, "2.50")
        guard = BudgetGuard(session, cap=Decimal("2.00"))
        assert guard.can_run_stage2() is False

    def test_exactly_at_cap_blocks_stage2(self, session, make_raw):
        self._spend(session, make_raw, "2.00")
        guard = BudgetGuard(session, cap=Decimal("2.00"))
        assert guard.can_run_stage2() is False
