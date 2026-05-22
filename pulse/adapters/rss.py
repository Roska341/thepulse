"""Generic RSS/Atom adapter. Every RSS source is just an instance of this."""

from __future__ import annotations

from datetime import datetime, timezone

import feedparser
from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region


class RSSAdapter(SourceAdapter):
    def __init__(
        self,
        *,
        source_id: str,
        display_name: str,
        feed_url: str,
        default_region: Region,
        cadence: str,
        requests_per_min: float = 30.0,
    ):
        self.source_id = source_id
        self.display_name = display_name
        self.feed_url = feed_url
        self.default_region = default_region
        self.cadence = cadence
        self.requests_per_min = requests_per_min

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        resp = await ctx.client.get(self.feed_url)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)

        entries = parsed.entries[:limit] if limit else parsed.entries
        out: list[RawSignal] = []
        for entry in entries:
            link = entry.get("link")
            title = (entry.get("title") or "").strip()
            if not link or not title:
                continue

            summary = entry.get("summary") or entry.get("description")
            published = self._entry_datetime(entry, ctx.now)

            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=entry.get("id") or link,
                        url=link,
                        title=title[:300],
                        body=(summary[:10_000] if summary else None),
                        company_name_raw=None,
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=(summary[:500] if summary else None),
                        extra={"region_default": self.default_region.value},
                    )
                )
            except ValidationError:
                continue
        return out

    @staticmethod
    def _entry_datetime(entry, fallback: datetime) -> datetime:
        for key in ("published_parsed", "updated_parsed"):
            parsed = entry.get(key)
            if parsed:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
        return fallback
