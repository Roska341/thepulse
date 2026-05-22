# The Pulse — Scraper POC

A one-shot Python command that scrapes free startup-signal sources (launches,
funding, growth, closures, deals) and runs every item through an LLM-as-judge
validation cascade, persisting to SQLite. It is built so the same code lifts into
a server (Render Background Worker + FastAPI) with minimal change.

Full design: `docs/superpowers/specs/2026-05-14-thepulse-scraper-design.md`.

## What it does

```
                     adapter.fetch()  — raw items from each source
                              |
                              v
   +--------------------------------------------------------------+
   |  STAGE 0   deterministic checks, no LLM, free                 |
   |  url-hash + fuzzy-name dedup, date/name/funding sanity,       |
   |  freshness window, source allowlist                           |
   +--------------------------------------------------------------+
        |               |                         |
      reject        quarantine                   pass
                                                  |
                                                  v
   +--------------------------------------------------------------+
   |  STAGE 1   Haiku 4.5, batched (<=5 items/call)               |
   |  extract fields + judge: real startup? new company?          |
   +--------------------------------------------------------------+
        |          |              |                   |
      reject   quarantine      publish            escalate
                                              (confidence < 0.85
                                               OR funded / closed)
                                                  |
                                                  v
   +--------------------------------------------------------------+
   |  STAGE 2   Sonnet 4.6, one item at a time                    |
   |  re-judge the uncertain and high-stakes items                |
   +--------------------------------------------------------------+
        |               |                         |
      reject        quarantine                  publish

   ----------------------------------------------------------------
   published    real new-startup debut; saved to the `signals` store
   quarantined  broken/odd extraction; parked in `quarantine` for review
   rejected     not a new startup, or a duplicate/stale item; dropped
```

- **Adapters** turn each source into validated `RawSignal`s. Politeness
  (identifying User-Agent, robots.txt, backoff, throttle) lives in one
  `PoliteClient`.
- **Stage 0** drops duplicates and junk for free (URL hash dedup, trigram
  name dedup, date/name/funding sanity, freshness window).
- **Stage 1 / Stage 2** are the LLM judge: structured Pydantic output via
  `instructor` + `anthropic`, with a daily budget cap (`MAX_LLM_USD_PER_DAY`).
  Every call is recorded in `judge_verdicts` with tokens and cost.
- Everything lands in SQLite (`raw_signals`, `signals`, `entities`,
  `judge_verdicts`, `quarantine`, ...). Re-running never double-publishes.

## Quick start

```bash
uv sync
cp .env.example .env            # set ANTHROPIC_API_KEY for the full cascade

uv run pulse init-db            # create tables, seed the source registry
uv run pulse sources            # list sources; see which are enabled

# Zero-cost: scraping + deterministic checks only, no API key needed
uv run pulse scrape --no-llm --limit 5

# Full cascade with the real LLM judge (needs ANTHROPIC_API_KEY)
uv run pulse scrape --limit 5

uv run pulse report             # outcomes, today's LLM spend, quarantine reasons

# Save machine-readable + human-readable output, into folders
uv run pulse scrape --limit 5 --json runs/ --md runs/
uv run pulse digest runs/scrape-*.json -o digest.md   # JSON -> Markdown after the fact
```

### `pulse scrape` flags

| Flag | Effect |
|---|---|
| `--source ID` | Limit to one or more source ids (repeatable). |
| `--limit N` | Max items fetched per source. |
| `--no-llm` | Skip the judge; publish on Stage 0 alone (zero API cost). |
| `--dry-run` | Run the full pipeline but persist nothing. |
| `--window-hours N` | Stage 0 freshness window (default 168 = 7 days). |
| `--check-liveness` | HEAD each candidate and flag dead links (never drops). |
| `--max-llm-usd X` | Override the daily budget cap for this run. |
| `--json PATH` | Write results as JSON. A `.json` path is a file; anything else is a folder (timestamped file). |
| `--md PATH` | Write a Markdown digest. A `.md` path is a file; anything else is a folder. |
| `--db URL` | Override `DATABASE_URL` (e.g. a temp SQLite file). |

### Output: JSON and Markdown digest

`--json` writes the full machine-readable export (per-source summary, every
published signal with the judge verdict, and the quarantine list). `--md` (or the
standalone `pulse digest <export.json>`) renders a readable digest grouped by
signal type, with the judge-extracted **company name**, **date**, **one-line
description**, **region**, and a **source link** per item. Both accept a file path
or a folder.

> "Socials" are limited to the source/article (or product) URL we actually
> collect. The system does not scrape social profiles (Twitter/LinkedIn) — that
> is a deliberate privacy/scope choice in the spec.

## Sources

Enabled out of the box (no credentials): Hacker News, Bluesky, SEC EDGAR
(Form D), and the RSS feeds (TechCrunch, VentureBeat, The Verge, Tech.eu, Rest of
World, Sifted, Contxto), plus two polite HTML scrapers (BetaList, Indie Hackers).

Registered but disabled (need free keys / completion): Product Hunt (`PH_TOKEN`),
Reddit and Companies House (POC stubs — wire credentials and finish `fetch`).

> HTML adapter CSS selectors are best-effort and may need tuning when a site
> changes its markup; the judge's `extraction_ok` flag is the early warning.

## Tests

```bash
uv run pytest          # 101 tests; never touches the network or Anthropic
uv run pytest -m live  # opt-in: one real Haiku batch (needs ANTHROPIC_API_KEY)
```

## Path to a server

`pulse.orchestrator.run_scrape_pass()` is framework-agnostic — it is exactly what
an APScheduler job or FastAPI background task will call. To productionize:

1. Point `DATABASE_URL` at Postgres/Supabase (swap the Stage 0 Python trigram
   dedup for `pg_trgm`).
2. Add APScheduler driving `run_scrape_pass` per source `cadence`.
3. Activate the ETag/If-Modified-Since persistence and jitter hooks (already in
   `PoliteClient`) for polite polling.
4. Enable the keyed adapters and add the HN Firebase streaming listener.
