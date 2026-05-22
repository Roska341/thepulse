"""The source registry: every adapter the system knows about, and whether it's on.

Adding a source later is a one-line append here. The orchestrator and
`pulse sources` both read this.
"""

from __future__ import annotations

from dataclasses import dataclass

from pulse.adapters.base import SourceAdapter
from pulse.adapters.bluesky import BlueskyAdapter
from pulse.adapters.hackernews import HackerNewsAdapter
from pulse.adapters.showhn import ShowHNAdapter
from pulse.adapters.html import HtmlListAdapter
from pulse.adapters.keyed.companies_house import CompaniesHouseAdapter
from pulse.adapters.keyed.producthunt import ProductHuntAdapter
from pulse.adapters.keyed.reddit import RedditAdapter
from pulse.adapters.rss import RSSAdapter
from pulse.adapters.sec_edgar import SecEdgarAdapter
from pulse.config import Settings
from pulse.models.verdict import Region

# (source_id, display_name, feed_url, region, cadence)
_RSS_FEEDS = [
    ("techcrunch", "TechCrunch", "https://techcrunch.com/feed/", Region.GLOBAL, "15m"),
    ("venturebeat", "VentureBeat", "https://venturebeat.com/feed/", Region.USA, "30m"),
    ("theverge", "The Verge", "https://www.theverge.com/rss/index.xml", Region.GLOBAL, "30m"),
    ("techeu", "Tech.eu", "https://tech.eu/feed/", Region.EUROPE, "30m"),
    ("restofworld", "Rest of World", "https://restofworld.org/feed/latest/", Region.GLOBAL, "30m"),
    ("sifted", "Sifted", "https://sifted.eu/feed", Region.EUROPE, "60m"),
    ("contxto", "Contxto", "https://contxto.com/en/feed/", Region.LATAM, "60m"),
    ("producthunt_rss", "Product Hunt", "https://www.producthunt.com/feed", Region.GLOBAL, "60m"),
]

# Best-effort CSS selectors; sites change markup, and the judge's extraction_ok
# flag is the early warning when one drifts. Tune as needed.
_HTML_SOURCES = [
    dict(
        source_id="betalist",
        display_name="BetaList",
        list_url="https://betalist.com/",
        base_url="https://betalist.com",
        # Confirmed 2026-05-20 against live fixture: named startup anchors
        # (excludes the class="absolute inset-0" cover links that have no text)
        item_selector="a[href*='/startups/']:not(.absolute)",
        default_region=Region.GLOBAL,
        cadence="60m",
    ),
    # Indie Hackers /products is a JS-only shell (22 KB, zero anchors, no SSR).
    # Disabled until JS rendering is available.
    # dict(
    #     source_id="indiehackers",
    #     display_name="Indie Hackers",
    #     list_url="https://www.indiehackers.com/products",
    #     base_url="https://www.indiehackers.com",
    #     item_selector="a[href*='/product/']",
    #     default_region=Region.GLOBAL,
    #     cadence="60m",
    # ),
]


def default_adapters() -> list[SourceAdapter]:
    rss = [
        RSSAdapter(
            source_id=sid,
            display_name=name,
            feed_url=url,
            default_region=region,
            cadence=cadence,
        )
        for sid, name, url, region, cadence in _RSS_FEEDS
    ]
    html = [HtmlListAdapter(**cfg) for cfg in _HTML_SOURCES]
    return [
        HackerNewsAdapter(),
        ShowHNAdapter(),
        BlueskyAdapter(),
        SecEdgarAdapter(),
        *rss,
        *html,
        ProductHuntAdapter(),
        RedditAdapter(),
        CompaniesHouseAdapter(),
    ]


@dataclass
class Registration:
    adapter: SourceAdapter
    enabled: bool
    reason: str | None


def build_registry(settings: Settings) -> dict[str, Registration]:
    registry: dict[str, Registration] = {}
    for adapter in default_adapters():
        reason = adapter.disabled_reason(settings)
        registry[adapter.source_id] = Registration(
            adapter=adapter, enabled=reason is None, reason=reason
        )
    return registry
