"""Markdown digest built from a JSON export."""

from pulse.digest import build_markdown


def _data():
    return {
        "generated_at": "2026-05-21T01:12:18+00:00",
        "summary": {
            "published": 2,
            "spend_usd": "0.0341",
            "sources": [{"source_id": "hackernews"}, {"source_id": "techcrunch"}],
        },
        "signals": [
            {
                "company": "Acme Robotics",
                "title": "Acme Robotics launches warehouse bot",
                "summary": "An autonomous warehouse picking robot.",
                "url": "https://acme.example/launch",
                "signal_type": "launch",
                "region": "usa",
                "confidence": 0.92,
                "decided_by_stage": 1,
                "categories": ["robotics", "ai"],
                "published_at": "2026-05-19T10:00:00+00:00",
            },
            {
                "company": "Globex",
                "title": "Globex raises Series A",
                "summary": "Fintech raises $12M Series A.",
                "url": "https://tc.example/globex",
                "signal_type": "funded",
                "region": "europe",
                "confidence": 0.88,
                "decided_by_stage": 2,
                "categories": ["fintech"],
                "published_at": "2026-05-20T09:00:00+00:00",
            },
        ],
        "quarantine": [],
    }


def test_has_title_and_counts():
    md = build_markdown(_data())
    assert md.startswith("# The Pulse")
    assert "2 signals" in md
    assert "2026-05-21" in md


def test_groups_by_signal_type_with_section_headers():
    md = build_markdown(_data())
    assert "## 🚀 Launches" in md
    assert "## 💰 Funding" in md
    # launches section comes before funding section
    assert md.index("Launches") < md.index("Funding")


def test_renders_company_date_description_and_link():
    md = build_markdown(_data())
    assert "### Acme Robotics" in md
    assert "2026-05-19" in md  # launch date, not full timestamp
    assert "An autonomous warehouse picking robot." in md
    assert "(https://acme.example/launch)" in md
    assert "robotics" in md  # categories surfaced


def test_falls_back_to_title_when_company_missing():
    data = _data()
    data["signals"][0]["company"] = None
    md = build_markdown(data)
    assert "Acme Robotics launches warehouse bot" in md


def test_empty_signals_still_valid_markdown():
    md = build_markdown({"generated_at": "2026-05-21T00:00:00+00:00", "summary": {}, "signals": [], "quarantine": []})
    assert md.startswith("# The Pulse")
    assert "0 signals" in md


def test_title_reflects_debut_framing():
    md = build_markdown(_data())
    assert "New Company Debuts" in md


def test_renders_debut_reason_from_verdict():
    data = _data()
    data["signals"][0]["verdict"] = {
        "is_new_company_reason": "Brand-new company, first public post."
    }
    md = build_markdown(data)
    assert "debut: Brand-new company, first public post." in md
