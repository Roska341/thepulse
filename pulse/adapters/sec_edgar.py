"""SEC EDGAR recent Form D filings (new fundraising) via the public Atom feed.

No key required; SEC only asks for an identifying User-Agent, which PoliteClient
already sends. Form D is the "notice of exempt offering of securities" filing,
a useful early funding signal.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

import feedparser
from pydantic import ValidationError

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

_FEED = (
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=D"
    "&company=&dateb=&owner=include&count=100&output=atom"
)
_PARENS = re.compile(r"\s*\([^)]*\)")


class SecEdgarAdapter(SourceAdapter):
    source_id = "sec_edgar"
    display_name = "SEC EDGAR (Form D)"
    cadence = "daily"
    default_region = Region.USA
    requests_per_min = 10.0

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        resp = await ctx.client.get(_FEED)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)

        entries = parsed.entries[:limit] if limit else parsed.entries
        out: list[RawSignal] = []
        for entry in entries:
            title = (entry.get("title") or "").strip()
            link = entry.get("link")
            if not title or not link:
                continue
            company = self._company_from_title(title)
            published = self._entry_datetime(entry, ctx.now)

            try:
                out.append(
                    RawSignal(
                        source_id=self.source_id,
                        source_item_id=entry.get("id") or link,
                        url=link,
                        title=title[:300],
                        body=entry.get("summary"),
                        company_name_raw=company,
                        published_at=published,
                        scraped_at=ctx.now,
                        raw_html_snippet=(entry.get("summary") or "")[:500] or None,
                        extra={"filing": "form_d"},
                    )
                )
            except ValidationError:
                continue
        return out

    @staticmethod
    def _company_from_title(title: str) -> str | None:
        # Titles look like: "D - ACME ROBOTICS INC (0001234567) (Filer)"
        body = title.split(" - ", 1)[-1]
        name = _PARENS.sub("", body).strip()
        return name or None

    @staticmethod
    def _entry_datetime(entry, fallback: datetime) -> datetime:
        for key in ("updated_parsed", "published_parsed"):
            parsed = entry.get(key)
            if parsed:
                return datetime(*parsed[:6], tzinfo=timezone.utc)
        return fallback
