"""LLM pricing, token->USD costing, and the daily budget guard.

Dependency-free of the Anthropic SDK so it stays trivially testable. Model id
constants live here too, since the price table is keyed by them.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from pulse.db import repo

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

HAIKU = "claude-haiku-4-5-20251001"
SONNET = "claude-sonnet-4-6"

_MTOK = Decimal(1_000_000)
_CACHE_READ_MULT = Decimal("0.1")  # cache reads bill at 10% of input
_CACHE_WRITE_MULT = Decimal("1.25")  # cache creation bills at 125% of input
_CENT = Decimal("0.000001")


@dataclass(frozen=True)
class Price:
    input: Decimal  # USD per million input tokens
    output: Decimal  # USD per million output tokens


PRICES: dict[str, Price] = {
    HAIKU: Price(input=Decimal("1"), output=Decimal("5")),
    SONNET: Price(input=Decimal("3"), output=Decimal("15")),
}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


def cost_usd(model: str, usage: Usage) -> Decimal:
    """USD cost of one call, rounded to the microdollar."""
    price = PRICES[model]
    billed_input = (
        Decimal(usage.input_tokens) * price.input
        + Decimal(usage.cache_read_tokens) * price.input * _CACHE_READ_MULT
        + Decimal(usage.cache_creation_tokens) * price.input * _CACHE_WRITE_MULT
    )
    billed_output = Decimal(usage.output_tokens) * price.output
    return ((billed_input + billed_output) / _MTOK).quantize(_CENT)


class BudgetGuard:
    """Enforces ``MAX_LLM_USD_PER_DAY``. Once today's spend hits the cap, Stage 2
    stops firing and items resolve on their Stage 1 verdict."""

    def __init__(self, session: "Session", cap: Decimal):
        self.session = session
        self.cap = Decimal(cap)

    def spend_today(self) -> Decimal:
        return repo.day_spend(self.session)

    def remaining(self) -> Decimal:
        return self.cap - self.spend_today()

    def can_run_stage2(self) -> bool:
        return self.spend_today() < self.cap
