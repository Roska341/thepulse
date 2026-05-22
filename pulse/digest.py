"""Turn a JSON scrape export into a human-readable Markdown digest."""

from __future__ import annotations

# Ordered so the digest reads launches-first, with a heading per signal type.
_SECTIONS: list[tuple[str, str]] = [
    ("launch", "🚀 Launches"),
    ("funded", "💰 Funding"),
    ("grew", "📈 Growth"),
    ("closed", "🪦 Closures"),
    ("deal", "🤝 Deals"),
    ("other", "📌 Other"),
]


def _signal_block(sig: dict) -> list[str]:
    company = (sig.get("company") or "").strip() or sig.get("title") or "Unknown"
    date = (sig.get("published_at") or "")[:10]
    region = sig.get("region")
    description = (sig.get("summary") or "").strip()
    url = sig.get("url")
    categories = ", ".join(sig.get("categories") or [])
    debut_reason = ((sig.get("verdict") or {}).get("is_new_company_reason") or "").strip()
    confidence = sig.get("confidence")
    stage = sig.get("decided_by_stage")

    lines = [f"### {company}"]

    meta = []
    if date:
        meta.append(f"**When:** {date}")
    if region:
        meta.append(f"**Region:** {region}")
    if meta:
        lines.append(" · ".join(meta))

    if description:
        lines.append(description)

    if url:
        lines.append(f"**Links:** [source]({url})")

    footnotes = []
    if confidence is not None:
        footnotes.append(f"confidence {float(confidence):.2f}")
    if stage is not None:
        footnotes.append(f"judged at stage {stage}")
    if categories:
        footnotes.append(f"categories: {categories}")
    if debut_reason:
        footnotes.append(f"debut: {debut_reason}")
    if footnotes:
        lines.append("_" + " · ".join(footnotes) + "_")

    lines.append("")
    lines.append("---")
    lines.append("")
    return lines


def build_markdown(data: dict) -> str:
    """Render the export dict as a Markdown string."""
    summary = data.get("summary") or {}
    signals = data.get("signals") or []
    generated = (data.get("generated_at") or "")[:10]

    published = summary.get("published", len(signals))
    n_sources = len(summary.get("sources", []))
    spend = summary.get("spend_usd", "0")

    lines = ["# The Pulse — New Company Debuts", ""]
    if generated:
        lines.append(f"_Generated {generated}_")
        lines.append("")
    lines.append(f"**{published} signals** · {n_sources} sources · ${spend} LLM spend")
    lines.append("")

    by_type: dict[str, list[dict]] = {}
    for sig in signals:
        by_type.setdefault(sig.get("signal_type", "other"), []).append(sig)

    for stype, header in _SECTIONS:
        items = by_type.get(stype)
        if not items:
            continue
        lines.append(f"## {header}")
        lines.append("")
        for sig in items:
            lines.extend(_signal_block(sig))

    return "\n".join(lines).rstrip() + "\n"
