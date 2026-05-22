"""Stage 1: Haiku 4.5, batched up to 5 items per call, prompt-cached system prompt."""

from __future__ import annotations

import instructor

from pulse.db.schema import RawSignalRow
from pulse.judge.client import structured_call
from pulse.judge.cost import HAIKU, Usage
from pulse.judge.prompts import SYSTEM_PROMPT, format_batch
from pulse.models.verdict import BatchVerdict
from pulse.pipeline.outcomes import JudgeOutput

MAX_BATCH = 5
MAX_TOKENS = 1500


def _split_usage(usage: Usage, n: int) -> Usage:
    n = max(n, 1)
    return Usage(
        input_tokens=usage.input_tokens // n,
        output_tokens=usage.output_tokens // n,
        cache_read_tokens=usage.cache_read_tokens // n,
        cache_creation_tokens=usage.cache_creation_tokens // n,
    )


def judge_batch(
    client: instructor.Instructor, rows: list[RawSignalRow]
) -> list[JudgeOutput]:
    """Judge up to MAX_BATCH rows in one call. Usage is split evenly across items."""
    if not rows:
        return []
    if len(rows) > MAX_BATCH:
        raise ValueError(f"batch of {len(rows)} exceeds MAX_BATCH={MAX_BATCH}")

    batch, usage = structured_call(
        client,
        model=HAIKU,
        response_model=BatchVerdict,
        system=SYSTEM_PROMPT,
        user=format_batch(rows),
        max_tokens=MAX_TOKENS,
    )
    if len(batch.items) != len(rows):
        raise ValueError(
            f"judge returned {len(batch.items)} verdicts for {len(rows)} items"
        )

    per_item = _split_usage(usage, len(rows))
    return [
        JudgeOutput(verdict=v, model=HAIKU, usage=per_item) for v in batch.items
    ]
