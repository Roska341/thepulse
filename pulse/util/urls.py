"""URL normalization and hashing — the idempotency key for raw signals."""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_DEFAULT_PORTS = {"http": "80", "https": "443"}
_TRACKING_PREFIXES = ("utm_",)
_TRACKING_KEYS = {"gclid", "fbclid", "mc_cid", "mc_eid", "ref"}


def normalize_url(url: str) -> str:
    """Return a canonical form of *url* so equivalent links hash identically.

    Lowercases scheme and host (path case is preserved), drops the fragment and
    default ports, removes common tracking query params, and strips the trailing
    slash. Idempotent: ``normalize_url(normalize_url(u)) == normalize_url(u)``.
    """
    parts = urlsplit(url.strip())

    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    port = parts.port

    netloc = host
    if port is not None and str(port) != _DEFAULT_PORTS.get(scheme):
        netloc = f"{host}:{port}"

    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith(_TRACKING_PREFIXES)
        and k.lower() not in _TRACKING_KEYS
    ]
    query = urlencode(kept)

    path = parts.path.rstrip("/")

    return urlunsplit((scheme, netloc, path, query, ""))


def url_sha256(url: str) -> str:
    """SHA256 hex digest of the normalized URL."""
    return hashlib.sha256(normalize_url(url).encode("utf-8")).hexdigest()
