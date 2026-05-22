"""Reddit adapter — POC stub.

The spec calls for OAuth (client-credentials) polling of r/startups, r/SaaS,
r/sideproject, r/Entrepreneur. Left as a registered stub so it shows up in
`pulse sources`; flip ``implemented = True`` and complete ``fetch`` (token
exchange against /api/v1/access_token, then /r/{sub}/new on oauth.reddit.com)
once REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET are wired in.
"""

from __future__ import annotations

from pulse.adapters.base import AdapterContext, AdapterError, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

SUBREDDITS = ("startups", "SaaS", "sideproject", "Entrepreneur")


class RedditAdapter(SourceAdapter):
    source_id = "reddit"
    display_name = "Reddit (r/startups, r/SaaS, r/sideproject, r/Entrepreneur)"
    cadence = "10m"
    default_region = Region.GLOBAL
    requires_credentials = True
    implemented = False

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        raise AdapterError("Reddit adapter is a POC stub; not implemented yet")
