"""Companies House (UK) adapter — POC stub.

The spec calls for the REST API (advanced company search by incorporation date)
using an API key over HTTP basic auth (key as username, empty password). Left as
a registered stub; flip ``implemented = True`` and complete ``fetch`` once
CH_API_KEY is wired in.
"""

from __future__ import annotations

from pulse.adapters.base import AdapterContext, AdapterError, SourceAdapter
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region


class CompaniesHouseAdapter(SourceAdapter):
    source_id = "companies_house"
    display_name = "Companies House (UK)"
    cadence = "daily"
    default_region = Region.EUROPE
    requires_credentials = True
    implemented = False

    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        raise AdapterError("Companies House adapter is a POC stub; not implemented yet")
