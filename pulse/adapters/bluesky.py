"""Bluesky via the public AT Protocol read API (no auth)."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

_SEARCH = "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts"


class BlueskyAdapter(SourceAdapter):
    source_id = "bluesky"
    display_name = "Bluesky"
    cadence = "30m"
    default_region = Region.GLOBAL
    requests_per_min = 30.0

    def __init__(self, query: str = '"just launched" startup'):
        self.query = query

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        count = limit or 25
        url = f"{_SEARCH}?q={self.query}&limit={min(count, 100)}"
        data = await ctx.client.get_json(url) or {}

        out: list[RawSignal] = []
        for post in data.get("posts", []):
            record = post.get("record") or {}
            text = (record.get("text") or "").strip()
            uri = post.get("uri") or ""
            handle = (post.get("author") or {}).get("handle")
            if not text or not uri or not handle:
                continue
            rkey = uri.rsplit("/", 1)[-1]
            web_url = f"https://bsky.app/profile/{handle}/post/{rkey}"
            published = self._created_at(record, ctx.now)

            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=uri,
                        url=web_url,
                        title=text[:300],
                        body=text[:10_000],
                        company_name_raw=None,
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=text[:500],
                        extra={"handle": handle},
                    )
                )
            except ValidationError:
                continue
            if limit and len(out) >= limit:
                break
        return out

    @staticmethod
    def _created_at(record: dict, fallback: datetime) -> datetime:
        raw = record.get("createdAt")
        if not raw:
            return fallback
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
        except ValueError:
            return fallback
