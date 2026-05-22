"""Generic polite HTML list adapter (selectolax). Each HTML source is an instance."""

from __future__ import annotations

from urllib.parse import urljoin

from pydantic import ValidationError
from selectolax.parser import HTMLParser

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region


class HtmlListAdapter(SourceAdapter):
    """Scrapes a listing page where each item is an anchor (name + link)."""

    def __init__(
        self,
        *,
        source_id: str,
        display_name: str,
        list_url: str,
        base_url: str,
        item_selector: str,
        default_region: Region,
        cadence: str,
        robots_check: bool = True,
        requests_per_min: float = 1.0,
    ):
        self.source_id = source_id
        self.display_name = display_name
        self.list_url = list_url
        self.base_url = base_url
        self.item_selector = item_selector
        self.default_region = default_region
        self.cadence = cadence
        self.robots_check = robots_check
        self.requests_per_min = requests_per_min

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        resp = await ctx.client.get(self.list_url)
        resp.raise_for_status()
        tree = HTMLParser(resp.text)

        out: list[RawSignal] = []
        seen: set[str] = set()
        for node in tree.css(self.item_selector):
            title = node.text(strip=True)
            href = node.attributes.get("href")
            if not href or not title:
                continue
            url = urljoin(self.list_url, href)
            if url in seen:
                continue
            seen.add(url)

            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=href,
                        url=url,
                        title=title[:300],
                        body=None,
                        company_name_raw=title[:200],
                        published_at=ctx.now,
                        scraped_at=ctx.now,
                        raw_html_snippet=node.html[:500] if node.html else None,
                        extra={"region_default": self.default_region.value},
                    )
                )
            except ValidationError:
                continue
            if limit and len(out) >= limit:
                break
        return out
