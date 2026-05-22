"""Show HN via the free HN Algolia search API (no key).

Show HN is the highest-density free stream of first-time product debuts. We use
the Algolia ``search_by_date`` endpoint filtered to the ``show_hn`` tag rather
than the Firebase newstories feed so we only pull launches.
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

_SEARCH = "https://hn.algolia.com/api/v1/search_by_date?tags=show_hn&hitsPerPage={n}"


class ShowHNAdapter(SourceAdapter):
    source_id = "showhn"
    display_name = "Show HN"
    cadence = "30m"
    default_region = Region.GLOBAL
    requests_per_min = 60.0

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        data = await ctx.client.get_json(_SEARCH.format(n=limit or 50)) or {}
        hits = data.get("hits") or []

        out: list[RawSignal] = []
        for hit in hits:
            title = hit.get("title")
            if not title:
                continue
            object_id = str(hit.get("objectID") or "")
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}"
            ts = hit.get("created_at_i")
            published = (
                datetime.fromtimestamp(ts, tz=timezone.utc) if ts else ctx.now
            )
            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=object_id,
                        url=url,
                        title=title[:300],
                        body=hit.get("story_text"),
                        company_name_raw=None,
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=None,
                        extra={
                            "points": hit.get("points"),
                            "num_comments": hit.get("num_comments"),
                            "author": hit.get("author"),
                        },
                    )
                )
            except ValidationError:
                continue
            if limit and len(out) >= limit:
                break
        return out
