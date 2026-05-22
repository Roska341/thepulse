"""Stage 2: Sonnet 4.6, single item, full body + snippet in context."""

from __future__ import annotations

import instructor

from pulse.db.schema import RawSignalRow
from pulse.judge.client import structured_call
from pulse.judge.cost import SONNET
from pulse.judge.prompts import SYSTEM_PROMPT, format_single
from pulse.models.verdict import SignalVerdict
from pulse.pipeline.outcomes import JudgeOutput

MAX_TOKENS = 700


def judge_one(client: instructor.Instructor, row: RawSignalRow) -> JudgeOutput:
    verdict, usage = structured_call(
        client,
        model=SONNET,
        response_model=SignalVerdict,
        system=SYSTEM_PROMPT,
        user=format_single(row),
        max_tokens=MAX_TOKENS,
    )
    return JudgeOutput(verdict=verdict, model=SONNET, usage=usage)
