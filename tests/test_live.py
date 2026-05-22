"""Opt-in live test: one real Haiku batch. Deselected by default.

Run with: `uv run pytest -m live` (requires ANTHROPIC_API_KEY).
Costs a fraction of a cent.
"""

import os
from datetime import datetime, timezone

import pytest

from pulse.config import get_settings
from pulse.db import repo
from pulse.judge.client import get_client
from pulse.models.verdict import SignalVerdict
from pulse.pipeline.cascade import AnthropicCascade

pytestmark = pytest.mark.live


@pytest.mark.skipif(
    not os.getenv("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set"
)
def test_real_haiku_batch_returns_verdict(session, make_raw):
    row, _ = repo.upsert_raw_signal(
        session,
        make_raw(
            title="Show HN: Acme, an open-source vector database",
            company_name_raw="Acme",
            body="We just launched Acme, a fast open-source vector DB.",
            published_at=datetime.now(timezone.utc),
        ),
    )
    session.flush()

    cascade = AnthropicCascade(get_client(get_settings()))
    outputs = cascade.judge_batch([row])

    assert len(outputs) == 1
    assert isinstance(outputs[0].verdict, SignalVerdict)
    assert outputs[0].usage.input_tokens > 0
