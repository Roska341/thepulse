"""Shared test fixtures: in-memory DB, no network, no Anthropic."""

from datetime import datetime, timezone

import pytest

from pulse.db import repo
from pulse.db.base import Base
from pulse.db.engine import get_sessionmaker, make_engine
from pulse.models.raw_signal import RawSignal

# Source ids referenced by tests; seeded so FK constraints hold.
_TEST_SOURCES = [
    ("hackernews", "Hacker News", "stream"),
    ("techcrunch", "TechCrunch", "15m"),
]


@pytest.fixture
def session():
    """A fresh in-memory SQLite session with all tables created and sources seeded."""
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = get_sessionmaker(engine)
    s = Session()
    for sid, name, cadence in _TEST_SOURCES:
        repo.upsert_source(s, id=sid, name=name, cadence=cadence)
    s.flush()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


@pytest.fixture
def make_raw():
    """Factory for valid RawSignal objects with override-able fields."""

    def _make(**over):
        base = dict(
            source_id="hackernews",
            source_item_id="item-1",
            url="https://example.com/launch",
            title="Acme launches new robot",
            body="A short body.",
            company_name_raw="Acme",
            published_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
            scraped_at=datetime(2026, 5, 2, tzinfo=timezone.utc),
            raw_html_snippet="<p>Acme launches</p>",
        )
        base.update(over)
        return RawSignal(**base)

    return _make
