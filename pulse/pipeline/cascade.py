"""The judge cascade as an injectable object.

The orchestrator depends on this Protocol, so tests pass a deterministic stub
and never touch Anthropic. ``AnthropicCascade`` is the real implementation.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import instructor

from pulse.db.schema import RawSignalRow
from pulse.pipeline import stage1, stage2
from pulse.pipeline.outcomes import JudgeOutput


@runtime_checkable
class Cascade(Protocol):
    def judge_batch(self, rows: list[RawSignalRow]) -> list[JudgeOutput]: ...

    def judge_one(self, row: RawSignalRow) -> JudgeOutput: ...


class AnthropicCascade:
    """Real cascade: Haiku for batches, Sonnet for escalations."""

    def __init__(self, client: instructor.Instructor):
        self._client = client

    def judge_batch(self, rows: list[RawSignalRow]) -> list[JudgeOutput]:
        return stage1.judge_batch(self._client, rows)

    def judge_one(self, row: RawSignalRow) -> JudgeOutput:
        return stage2.judge_one(self._client, row)
