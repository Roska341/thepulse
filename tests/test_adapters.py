"""Adapter parsing: RSS, Hacker News JSON, and polite HTML lists."""

import pathlib
from datetime import datetime, timezone

import httpx
import pytest
import respx

_FIXTURES = pathlib.Path(__file__).parent / "fixtures"

from pulse.adapters.base import AdapterContext
from pulse.adapters.hackernews import HackerNewsAdapter
from pulse.adapters.showhn import ShowHNAdapter
from pulse.adapters.html import HtmlListAdapter
from pulse.adapters.http import PoliteClient
from pulse.adapters.rss import RSSAdapter
from pulse.config import Settings
from pulse.models.verdict import Region

RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>TC</title>
<item>
  <title>Acme raises $5M Series A</title>
  <link>https://tc.example/acme</link>
  <pubDate>Mon, 19 May 2026 10:00:00 GMT</pubDate>
  <description>Acme funding news</description>
  <guid>tc-acme</guid>
</item>
<item>
  <title>Globex launches a new app</title>
  <link>https://tc.example/globex</link>
  <pubDate>Mon, 19 May 2026 11:00:00 GMT</pubDate>
  <description>Globex launch</description>
  <guid>tc-globex</guid>
</item>
</channel></rss>
"""

HTML_DOC = """<html><body>
<div class="startup"><a href="/s/acme">Acme</a></div>
<div class="startup"><a href="/s/globex">Globex</a></div>
</body></html>"""


async def _no_sleep(_seconds):
    return None


async def _ctx():
    client = PoliteClient(
        user_agent="ThePulseBot/test", requests_per_min=0, sleep=_no_sleep
    )
    return AdapterContext(
        client=client,
        settings=Settings(),
        now=datetime(2026, 5, 20, tzinfo=timezone.utc),
    )


@respx.mock
async def test_rss_adapter_parses_feed():
    respx.get("https://feeds.example/tc.xml").mock(
        return_value=httpx.Response(200, text=RSS_XML)
    )
    adapter = RSSAdapter(
        source_id="techcrunch",
        display_name="TechCrunch",
        feed_url="https://feeds.example/tc.xml",
        default_region=Region.GLOBAL,
        cadence="15m",
    )
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=None)
    await ctx.client.aclose()

    assert len(signals) == 2
    assert signals[0].title == "Acme raises $5M Series A"
    assert str(signals[0].url) == "https://tc.example/acme"
    assert signals[0].source_id == "techcrunch"


@respx.mock
async def test_rss_adapter_respects_limit():
    respx.get("https://feeds.example/tc.xml").mock(
        return_value=httpx.Response(200, text=RSS_XML)
    )
    adapter = RSSAdapter(
        source_id="techcrunch",
        display_name="TechCrunch",
        feed_url="https://feeds.example/tc.xml",
        default_region=Region.GLOBAL,
        cadence="15m",
    )
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=1)
    await ctx.client.aclose()
    assert len(signals) == 1


@respx.mock
async def test_hackernews_adapter_parses_items():
    respx.get("https://hacker-news.firebaseio.com/v0/newstories.json").mock(
        return_value=httpx.Response(200, json=[101, 102])
    )
    respx.get("https://hacker-news.firebaseio.com/v0/item/101.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": 101,
                "type": "story",
                "title": "Show HN: Acme, a robot for X",
                "url": "https://acme.example",
                "time": 1763548800,
                "by": "alice",
            },
        )
    )
    respx.get("https://hacker-news.firebaseio.com/v0/item/102.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": 102,
                "type": "story",
                "title": "Globex is hiring",
                "time": 1763549900,
                "by": "bob",
            },
        )
    )
    adapter = HackerNewsAdapter()
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=2)
    await ctx.client.aclose()

    assert len(signals) == 2
    assert signals[0].source_id == "hackernews"
    assert signals[0].title == "Show HN: Acme, a robot for X"
    # pydantic HttpUrl normalizes a bare domain with a trailing slash
    assert str(signals[0].url) == "https://acme.example/"
    # item without its own url falls back to the HN discussion link
    assert "news.ycombinator.com" in str(signals[1].url)


@respx.mock
async def test_showhn_adapter_parses_hits():
    respx.get(url__startswith="https://hn.algolia.com/api/v1/search_by_date").mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": [
                    {
                        "objectID": "111",
                        "title": "Show HN: Acme, a robot for X",
                        "url": "https://acme.example",
                        "author": "alice",
                        "points": 42,
                        "num_comments": 7,
                        "created_at_i": 1763548800,
                    },
                    {
                        "objectID": "222",
                        "title": "Show HN: Globex (text post)",
                        "url": None,
                        "author": "bob",
                        "points": 5,
                        "num_comments": 1,
                        "created_at_i": 1763549900,
                        "story_text": "We built Globex.",
                    },
                ]
            },
        )
    )
    adapter = ShowHNAdapter()
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=10)
    await ctx.client.aclose()

    assert len(signals) == 2
    assert signals[0].source_id == "showhn"
    assert str(signals[0].url) == "https://acme.example/"
    assert signals[0].extra["points"] == 42
    # text-only hit (url=None) falls back to the HN discussion link
    assert "news.ycombinator.com" in str(signals[1].url)
    assert signals[1].body == "We built Globex."


@respx.mock
async def test_showhn_adapter_skips_titleless_honors_limit_and_now_fallback():
    respx.get(url__startswith="https://hn.algolia.com/api/v1/search_by_date").mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": [
                    {"objectID": "1", "title": None, "url": "https://skip.example"},
                    {"objectID": "2", "title": "Show HN: Keepers"},
                    {"objectID": "3", "title": "Show HN: Also kept", "created_at_i": 1763548800},
                ]
            },
        )
    )
    adapter = ShowHNAdapter()
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=1)
    await ctx.client.aclose()

    # titleless hit is skipped, and the limit cuts off after the first kept hit
    assert len(signals) == 1
    assert signals[0].source_item_id == "2"
    # a hit with no created_at_i falls back to ctx.now
    assert signals[0].published_at == ctx.now


@respx.mock
async def test_html_list_adapter_parses_and_resolves_links():
    respx.get("https://betalist.example/").mock(
        return_value=httpx.Response(200, text=HTML_DOC)
    )
    adapter = HtmlListAdapter(
        source_id="betalist",
        display_name="BetaList",
        list_url="https://betalist.example/",
        base_url="https://betalist.example",
        item_selector="div.startup a",
        default_region=Region.GLOBAL,
        cadence="60m",
        robots_check=False,
    )
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=None)
    await ctx.client.aclose()

    assert len(signals) == 2
    assert signals[0].title == "Acme"
    assert str(signals[0].url) == "https://betalist.example/s/acme"
    assert signals[0].company_name_raw == "Acme"


@respx.mock
async def test_betalist_fixture_parses_named_items():
    html = (_FIXTURES / "betalist.html").read_text(encoding="utf-8")
    respx.get("https://betalist.com/").mock(return_value=httpx.Response(200, text=html))
    adapter = HtmlListAdapter(
        source_id="betalist",
        display_name="BetaList",
        list_url="https://betalist.com/",
        base_url="https://betalist.com",
        item_selector="a[href*='/startups/']:not(.absolute)",
        default_region=Region.GLOBAL,
        cadence="60m",
        robots_check=False,
    )
    ctx = await _ctx()
    signals = await adapter.fetch(ctx, limit=20)
    await ctx.client.aclose()
    # Fixture captured 2026-05-20: 3 named startup cards on the front page.
    # The rest are image-only cover anchors (no text) and are skipped by the adapter.
    assert len(signals) >= 3
    assert all(s.company_name_raw for s in signals)
    assert all("betalist.com/startups/" in str(s.url) for s in signals)
