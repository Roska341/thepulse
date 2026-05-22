"""System prompt (prompt-cached) and message formatters for the judge."""

from __future__ import annotations

import json
from typing import Any

from pulse.db.schema import RawSignalRow

SYSTEM_PROMPT = """\
You are the validation judge for The Pulse, a feed of startup signals (launches,
funding rounds, growth milestones, closures, deals) scraped from public sources.

You have two jobs per item:

1. EXTRACTION QA. Decide whether the scraped fields look correctly parsed and
   coherent given the raw snippet. If the title is boilerplate, navigation text,
   an unrelated article, or the parser clearly grabbed garbage, set
   extraction_ok=false and lower extraction_confidence. A sudden drop in
   extraction_ok across a source is how we detect a broken scraper, so be honest.

2. CLASSIFICATION. For coherent items, decide:
   - is_real_startup: is this about an actual company/product, not a generic
     listicle, opinion piece, or job post? Give a one-line reason (<=200 chars).
   - company_name: the startup or product name. Extract it from the title/body
     even when the source did not provide one. Use "Unknown" only if there is
     genuinely no identifiable company.
   - summary: a single, plain sentence (<=280 chars) describing what the company
     does or what happened (e.g. "Fintech raised a $12M Series A" or "Launched an
     open-source vector database"). Do not copy the title verbatim.
   - signal_type: one of launch | funded | grew | closed | deal | other.
   - region: one of latam | usa | europe | global.
   - categories: up to 5 short lowercase tags (e.g. "fintech", "devtools", "ai").
   - content_quality: low | mid | high.
   - is_new_company: is this a brand-new company/product making its FIRST
     public debut? See the DEBUT TEST below. Give a one-line reason (<=200 chars)
     in is_new_company_reason.

DEBUT TEST (is_new_company):
- TRUE when the item is a company or product making its first public appearance
  (Show HN, Product Hunt, a BetaList listing, a "we just launched" post), a
  startup emerging from stealth, or a PRE-SEED or SEED round of a brand-new
  company.
- FALSE for an established company shipping a product or feature, a Series A or
  later round, an IPO, earnings, growth milestones, exec moves, opinion pieces,
  listicles, or job posts.
- Well-known incumbents (e.g. Anthropic, OpenAI, Google, Cohere, SpaceX, Nvidia,
  Stripe) are NOT new companies, whatever they announce.
- When unsure, set is_new_company=false AND lower extraction_confidence so the
  item escalates for a second look rather than being dropped outright.

Rules:
- Be conservative. When unsure between two signal_types, prefer "other".
- extraction_confidence is your overall confidence in the whole verdict, 0..1.
- Never invent a company that is not supported by the title/body/snippet.
- Return exactly one verdict per input item, in the same order.
"""


def _item_payload(row: RawSignalRow) -> dict[str, Any]:
    return {
        "source_id": row.source_id,
        "title": row.title,
        "company_name_raw": row.company_name_raw,
        "body": (row.body or "")[:600],
        "url": row.url,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "raw_snippet": (row.raw_html_snippet or "")[:300],
    }


def format_batch(rows: list[RawSignalRow]) -> str:
    """User message for a Stage 1 batch (up to 5 items)."""
    items = [{"index": i, **_item_payload(r)} for i, r in enumerate(rows)]
    return (
        "Return one verdict per item, in order. Items:\n"
        + json.dumps(items, ensure_ascii=False, indent=2)
    )


def format_single(row: RawSignalRow) -> str:
    """User message for a Stage 2 single-item escalation (includes full body/snippet)."""
    payload = _item_payload(row)
    payload["body"] = row.body or ""
    payload["raw_snippet"] = row.raw_html_snippet or ""
    return (
        "Carefully validate this single high-stakes item:\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )
