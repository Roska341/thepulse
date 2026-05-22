"""Test doubles: a network-free adapter and a deterministic, zero-cost judge."""

from __future__ import annotations

from typing import Callable

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.db.schema import RawSignalRow
from pulse.judge.cost import HAIKU, SONNET, Usage
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region, SignalVerdict
from pulse.pipeline.outcomes import JudgeOutput


class FakeAdapter(SourceAdapter):
    """Returns a fixed list of RawSignals; never touches the network."""

    def __init__(
        self,
        source_id: str,
        signals: list[RawSignal],
        *,
        region: Region = Region.GLOBAL,
        cadence: str = "manual",
    ):
        self.source_id = source_id
        self.display_name = source_id
        self.default_region = region
        self.cadence = cadence
        self._signals = signals

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        return self._signals[:limit] if limit else list(self._signals)


class StubCascade:
    """Deterministic stand-in for the Anthropic cascade.

    ``batch_fn`` maps a row to its Stage 1 verdict; ``one_fn`` maps a row to its
    Stage 2 verdict. Usage is fabricated and free.
    """

    def __init__(
        self,
        batch_fn: Callable[[RawSignalRow], SignalVerdict],
        one_fn: Callable[[RawSignalRow], SignalVerdict] | None = None,
    ):
        self._batch_fn = batch_fn
        self._one_fn = one_fn or batch_fn

    def judge_batch(self, rows: list[RawSignalRow]) -> list[JudgeOutput]:
        return [
            JudgeOutput(
                verdict=self._batch_fn(r),
                model=HAIKU,
                usage=Usage(input_tokens=10, output_tokens=5),
            )
            for r in rows
        ]

    def judge_one(self, row: RawSignalRow) -> JudgeOutput:
        return JudgeOutput(
            verdict=self._one_fn(row),
            model=SONNET,
            usage=Usage(input_tokens=20, output_tokens=8),
        )
