"""CLI smoke tests: no network, no Anthropic."""

import json
from datetime import datetime, timedelta, timezone

from typer.testing import CliRunner

from pulse.cli import app
from pulse.models.raw_signal import RawSignal
from tests.fakes import FakeAdapter

runner = CliRunner()


def _fake_signal():
    now = datetime.now(timezone.utc)
    return RawSignal(
        source_id="hackernews",
        source_item_id="1",
        url="https://example.com/launch-x",
        title="Acme launches a developer tool",
        body="short",
        company_name_raw="Acme",
        published_at=now - timedelta(hours=1),
        scraped_at=now,
        raw_html_snippet="<p>x</p>",
    )


def test_sources_lists_hackernews():
    result = runner.invoke(app, ["sources"])
    assert result.exit_code == 0
    assert "hackernews" in result.output
    assert "reddit" in result.output  # disabled stub still listed


def test_init_db_creates_file(tmp_path):
    db = f"sqlite:///{tmp_path / 'pulse.db'}"
    result = runner.invoke(app, ["init-db", "--db", db])
    assert result.exit_code == 0
    assert (tmp_path / "pulse.db").exists()


def test_scrape_no_llm_publishes(tmp_path, monkeypatch):
    db = f"sqlite:///{tmp_path / 'pulse.db'}"
    fake = FakeAdapter("hackernews", [_fake_signal()])
    monkeypatch.setattr(
        "pulse.adapters.registry.default_adapters", lambda: [fake]
    )

    result = runner.invoke(
        app, ["scrape", "--no-llm", "--db", db, "--source", "hackernews"]
    )
    assert result.exit_code == 0, result.output
    assert "published" in result.output
    # second run is idempotent: nothing new published
    result2 = runner.invoke(
        app, ["scrape", "--no-llm", "--db", db, "--source", "hackernews"]
    )
    assert result2.exit_code == 0, result2.output


def test_digest_from_json_writes_md(tmp_path):
    export = {
        "generated_at": "2026-05-21T00:00:00+00:00",
        "summary": {"published": 1, "spend_usd": "0", "sources": [{"source_id": "x"}]},
        "signals": [
            {
                "company": "Acme",
                "title": "Acme launches",
                "summary": "A thing.",
                "url": "https://acme.example/",
                "signal_type": "launch",
                "region": "usa",
                "confidence": 0.9,
                "decided_by_stage": 1,
                "categories": ["ai"],
                "published_at": "2026-05-20T00:00:00+00:00",
            }
        ],
        "quarantine": [],
    }
    jpath = tmp_path / "r.json"
    jpath.write_text(json.dumps(export))
    out = tmp_path / "digest.md"

    result = runner.invoke(app, ["digest", str(jpath), "-o", str(out)])
    assert result.exit_code == 0, result.output
    text = out.read_text()
    assert "# The Pulse" in text
    assert "### Acme" in text
