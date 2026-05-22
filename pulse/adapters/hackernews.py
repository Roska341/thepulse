"""Hacker News via the public Firebase REST API (no key).

The spec's always-on Firebase stream becomes REST polling here, which fits the
one-shot POC. The streaming listener is added with the server worker.
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

_NEW_STORIES = "https://hacker-news.firebaseio.com/v0/newstories.json"
_ITEM = "https://hacker-news.firebaseio.com/v0/item/{id}.json"


class HackerNewsAdapter(SourceAdapter):
    source_id = "hackernews"
    display_name = "Hacker News"
    cadence = "stream"
    default_region = Region.GLOBAL
    requests_per_min = 60.0

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        ids = await ctx.client.get_json(_NEW_STORIES) or []
        if limit:
            ids = ids[:limit]

        out: list[RawSignal] = []
        for story_id in ids:
            item = await ctx.client.get_json(_ITEM.format(id=story_id))
            if not item or item.get("type") != "story" or not item.get("title"):
                continue

            url = item.get("url") or f"https://news.ycombinator.com/item?id={story_id}"
            ts = item.get("time")
            published = (
                datetime.fromtimestamp(ts, tz=timezone.utc) if ts else ctx.now
            )
            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=str(story_id),
                        url=url,
                        title=item["title"][:300],
                        body=item.get("text"),
                        company_name_raw=None,
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=None,
                        extra={"by": item.get("by"), "hn_id": story_id},
                    )
                )
            except ValidationError:
                continue
        return out
