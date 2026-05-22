"""Name normalization and trigram Jaccard similarity.

This is the SQLite-friendly stand-in for Postgres ``pg_trgm``. Stage 0 fuzzy
name dedup uses the same 0.85 threshold the spec specifies; on Postgres the
``similarity()`` operator replaces these functions behind the same interface.
"""

from __future__ import annotations

import re

_PUNCT = re.compile(r"[^\w\s]+", flags=re.UNICODE)
_WS = re.compile(r"\s+")
_LEGAL_SUFFIXES = {
    "inc",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "co",
    "company",
    "gmbh",
    "sa",
    "ag",
    "plc",
    "srl",
    "bv",
}


def normalize_name(name: str) -> str:
    """Lowercase, strip punctuation/whitespace, and drop trailing legal suffixes."""
    cleaned = _PUNCT.sub(" ", name.lower())
    tokens = _WS.sub(" ", cleaned).strip().split(" ")
    while tokens and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def trigram_set(text: str) -> set[str]:
    """Character trigrams of *text*, padded with two spaces on each side."""
    padded = f"  {text}  "
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def jaccard_similarity(a: str, b: str) -> float:
    """Trigram Jaccard similarity in [0, 1]. Identical inputs return 1.0."""
    sa, sb = trigram_set(a), trigram_set(b)
    union = sa | sb
    if not union:
        return 1.0
    return len(sa & sb) / len(union)
