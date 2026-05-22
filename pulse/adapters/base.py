"""The SourceAdapter contract every source implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, ClassVar

from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region

if TYPE_CHECKING:
    from pulse.adapters.http import PoliteClient
    from pulse.config import Settings


class AdapterError(Exception):
    """A hard adapter failure (network, robots disallow, malformed source)."""


@dataclass
class AdapterContext:
    """Per-run dependencies handed to every adapter."""

    client: "PoliteClient"
    settings: "Settings"
    now: datetime
    since: datetime | None = None


class SourceAdapter(ABC):
    """One source. ``fetch`` returns validated RawSignals; a ValidationError
    inside means an adapter bug, which the orchestrator records as an errored run."""

    source_id: ClassVar[str]
    display_name: ClassVar[str]
    cadence: ClassVar[str]
    default_region: ClassVar[Region]
    requires_credentials: ClassVar[bool] = False
    implemented: ClassVar[bool] = True
    base_url: ClassVar[str] = ""
    robots_check: ClassVar[bool] = False
    requests_per_min: ClassVar[float] = 30.0

    @abstractmethod
    async def fetch(
        self, ctx: AdapterContext, limit: int | None = None
    ) -> list[RawSignal]:
        """Fetch, parse, and return raw signals for this source."""

    def is_enabled(self, settings: "Settings") -> bool:
        """Enabled unless it is a stub or a keyed adapter missing credentials."""
        return self.implemented and not self.requires_credentials

    def disabled_reason(self, settings: "Settings") -> str | None:
        """Human-readable reason this adapter is off, or None if enabled."""
        if not self.implemented:
            return "POC stub (fetch not implemented)"
        if not self.is_enabled(settings):
            return "missing credentials" if self.requires_credentials else "disabled"
        return None
