"""Product Hunt via the GraphQL API. Free, but requires a developer token (PH_TOKEN)."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, AdapterError, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

_ENDPOINT = "https://api.producthunt.com/v2/api/graphql"
_QUERY = """
query LatestPosts($n: Int!) {
  posts(order: NEWEST, first: $n) {
    edges { node { id name tagline url createdAt } }
  }
}
"""


class ProductHuntAdapter(SourceAdapter):
    source_id = "producthunt"
    display_name = "Product Hunt"
    cadence = "5m"
    default_region = Region.GLOBAL
    requires_credentials = True
    requests_per_min = 30.0

    def is_enabled(self, settings) -> bool:
        return bool(settings.ph_token)

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        token = ctx.settings.ph_token
        if not token:
            raise AdapterError("Product Hunt requires PH_TOKEN")

        resp = await ctx.client.post(
            _ENDPOINT,
            json={"query": _QUERY, "variables": {"n": limit or 20}},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        edges = (
            resp.json().get("data", {}).get("posts", {}).get("edges", [])
        )

        out: list[RawSignal] = []
        for edge in edges:
            node = edge.get("node") or {}
            name = (node.get("name") or "").strip()
            url = node.get("url")
            if not name or not url:
                continue
            published = self._created_at(node.get("createdAt"), ctx.now)
            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=str(node.get("id")),
                        url=url,
                        title=name[:300],
                        body=node.get("tagline"),
                        company_name_raw=name[:200],
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=(node.get("tagline") or "")[:500] or None,
                        extra={"region_default": self.default_region.value},
                    )
                )
            except ValidationError:
                continue
        return out

    @staticmethod
    def _created_at(raw: str | None, fallback: datetime) -> datetime:
        if not raw:
            return fallback
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
        except ValueError:
            return fallback
