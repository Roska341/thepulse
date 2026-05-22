"""`pulse` command line: init-db, sources, scrape, report."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from pulse.adapters.registry import Registration, build_registry
from pulse.config import get_settings
from pulse.db import repo
from pulse.db.engine import get_sessionmaker, init_db, make_engine
from pulse.db.schema import AdapterRun, JudgeVerdict, Quarantine, Signal
from pulse.digest import build_markdown
from pulse.export import build_run_export, resolve_export_path
from pulse.judge.client import get_client
from pulse.judge.cost import BudgetGuard
from pulse.orchestrator import RunReport, run_scrape_pass
from pulse.pipeline.cascade import AnthropicCascade

app = typer.Typer(
    add_completion=False,
    help="The Pulse: scrape free startup-signal sources through an LLM-as-judge cascade.",
)
console = Console()


def _seed_registry(session: Session, registry: dict[str, Registration]) -> None:
    for reg in registry.values():
        a = reg.adapter
        repo.upsert_source(
            session,
            id=a.source_id,
            name=a.display_name,
            cadence=a.cadence,
            status="active",
            requires_credentials=a.requires_credentials,
            enabled=reg.enabled,
            region=a.default_region.value,
        )


def _open_db(db: Optional[str]):
    settings = get_settings(**({"database_url": db} if db else {}))
    engine = make_engine(settings.database_url)
    init_db(engine)
    return settings, engine, get_sessionmaker(engine)


@app.command("init-db")
def init_db_cmd(db: Optional[str] = typer.Option(None, help="Override DATABASE_URL")):
    """Create tables and seed the source registry."""
    settings, engine, Session = _open_db(db)
    with Session() as session:
        _seed_registry(session, build_registry(settings))
        session.commit()
    console.print(f"[green]Initialized[/] {settings.database_url}")


@app.command("sources")
def sources_cmd(db: Optional[str] = typer.Option(None, help="Override DATABASE_URL")):
    """List every registered source and whether it is enabled."""
    settings = get_settings(**({"database_url": db} if db else {}))
    registry = build_registry(settings)

    table = Table(title="Sources")
    table.add_column("source_id")
    table.add_column("name")
    table.add_column("cadence")
    table.add_column("region")
    table.add_column("enabled")
    table.add_column("note")
    for sid, reg in registry.items():
        a = reg.adapter
        table.add_row(
            sid,
            a.display_name,
            a.cadence,
            a.default_region.value,
            "[green]yes[/]" if reg.enabled else "[yellow]no[/]",
            reg.reason or "",
        )
    console.print(table)


@app.command("scrape")
def scrape_cmd(
    source: Optional[list[str]] = typer.Option(None, "--source", help="Limit to source id(s); repeatable"),
    limit: Optional[int] = typer.Option(None, help="Max items fetched per source"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Skip the judge; publish on Stage 0 only"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Run the pipeline but persist nothing"),
    window_hours: int = typer.Option(168, help="Freshness window for Stage 0 (hours)"),
    check_liveness: bool = typer.Option(False, "--check-liveness", help="HEAD each item; flag dead links"),
    max_llm_usd: Optional[float] = typer.Option(None, help="Override the daily LLM budget cap"),
    json_out: Optional[str] = typer.Option(
        None, "--json", help="Write results to JSON. A .json path is a file; anything else is a folder."
    ),
    md_out: Optional[str] = typer.Option(
        None, "--md", help="Write a Markdown digest. A .md path is a file; anything else is a folder."
    ),
    db: Optional[str] = typer.Option(None, help="Override DATABASE_URL"),
):
    """Run one full scrape pass: fetch -> Stage 0 -> judge cascade -> persist."""
    settings, engine, Session = _open_db(db)
    registry = build_registry(settings)

    requested = set(source or [])
    for sid in requested:
        if sid not in registry:
            console.print(f"[red]Unknown source:[/] {sid}")
            raise typer.Exit(2)
        if not registry[sid].enabled:
            console.print(
                f"[yellow]Skipping disabled source[/] {sid}: {registry[sid].reason}"
            )

    selected = [
        r.adapter
        for sid, r in registry.items()
        if r.enabled and (not requested or sid in requested)
    ]
    if not selected:
        console.print("[red]No enabled sources to run.[/]")
        raise typer.Exit(2)

    cascade = None
    if not no_llm:
        try:
            cascade = AnthropicCascade(get_client(settings))
        except RuntimeError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(1)

    cap = Decimal(str(max_llm_usd)) if max_llm_usd is not None else settings.max_llm_usd_per_day

    now = datetime.now(timezone.utc)
    export_path = resolve_export_path(json_out, now, suffix=".json")
    md_path = resolve_export_path(md_out, now, suffix=".md")

    with Session() as session:
        _seed_registry(session, registry)
        session.commit()
        guard = BudgetGuard(session, cap)
        since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=2)
        report = asyncio.run(
            run_scrape_pass(
                session,
                adapters=selected,
                settings=settings,
                cascade=cascade,
                budget_guard=guard,
                limit=limit,
                no_llm=no_llm,
                freshness_hours=window_hours,
                enabled_source_ids={a.source_id for a in selected},
                check_liveness=check_liveness,
                commit=not dry_run,
            )
        )
        _render_report(report, dry_run=dry_run)
        if export_path is not None or md_path is not None:
            data = build_run_export(session, report, since)
            if export_path is not None:
                export_path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                console.print(f"[green]Wrote[/] {export_path}")
            if md_path is not None:
                md_path.write_text(build_markdown(data), encoding="utf-8")
                console.print(f"[green]Wrote[/] {md_path}")

    if report.errored_sources:
        raise typer.Exit(1)


@app.command("report")
def report_cmd(db: Optional[str] = typer.Option(None, help="Override DATABASE_URL")):
    """Summarize what is in the database: runs, outcomes, spend, quarantine."""
    settings, engine, Session = _open_db(db)
    with Session() as session:
        table = Table(title="Latest run per source")
        table.add_column("source_id")
        table.add_column("status")
        table.add_column("found", justify="right")
        table.add_column("published", justify="right")
        table.add_column("quarantined", justify="right")
        table.add_column("rejected", justify="right")

        source_ids = session.scalars(select(AdapterRun.source_id).distinct()).all()
        for sid in source_ids:
            run = session.scalars(
                select(AdapterRun)
                .where(AdapterRun.source_id == sid)
                .order_by(desc(AdapterRun.started_at))
                .limit(1)
            ).first()
            if run:
                table.add_row(
                    sid, run.status, str(run.items_found), str(run.items_published),
                    str(run.items_quarantined), str(run.items_rejected),
                )
        console.print(table)

        published = session.scalar(select(func.count()).select_from(Signal))
        quarantined = session.scalar(select(func.count()).select_from(Quarantine))
        verdicts = session.scalar(select(func.count()).select_from(JudgeVerdict))
        console.print(
            f"Totals: [green]{published} published[/], "
            f"[yellow]{quarantined} quarantined[/], {verdicts} judge verdicts."
        )
        console.print(f"LLM spend today: [bold]${repo.day_spend(session)}[/]")

        reasons = session.execute(
            select(Quarantine.reason, func.count())
            .group_by(Quarantine.reason)
            .order_by(desc(func.count()))
            .limit(5)
        ).all()
        if reasons:
            console.print("Top quarantine reasons:")
            for reason, n in reasons:
                console.print(f"  {n:>4}  {reason}")


def _latest_json(folder: str = "runs") -> Optional[Path]:
    base = Path(folder)
    files = sorted(base.glob("*.json")) if base.exists() else []
    return files[-1] if files else None


@app.command("digest")
def digest_cmd(
    json_path: Optional[str] = typer.Argument(
        None, help="JSON export to read; defaults to the most recent file in runs/"
    ),
    out: Optional[str] = typer.Option(
        None, "--out", "-o", help="Markdown output path; defaults to the JSON path with .md"
    ),
):
    """Render a readable Markdown digest from a JSON scrape export."""
    path = Path(json_path) if json_path else _latest_json()
    if path is None or not path.exists():
        console.print(
            "[red]No JSON export found.[/] Pass a path, or run "
            "`pulse scrape --json runs/` first."
        )
        raise typer.Exit(2)

    data = json.loads(path.read_text(encoding="utf-8"))
    out_path = Path(out) if out else path.with_suffix(".md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_markdown(data), encoding="utf-8")
    console.print(f"[green]Wrote[/] {out_path}")


def _render_report(report: RunReport, *, dry_run: bool) -> None:
    table = Table(title="Scrape pass" + (" (dry run, nothing persisted)" if dry_run else ""))
    for col in ("source", "fetched", "candidates", "published", "quarantined", "rejected", "error"):
        table.add_column(col, justify="right" if col != "source" and col != "error" else "left")
    for s in report.sources:
        table.add_row(
            s.source_id, str(s.fetched), str(s.candidates), str(s.published),
            str(s.quarantined), str(s.rejected), (s.error or "")[:40],
        )
    console.print(table)
    console.print(
        f"Judge: {report.stage1_calls} Stage 1 calls, {report.stage2_calls} Stage 2 calls, "
        f"spend [bold]${report.spend}[/] / cap ${report.budget_cap}."
    )
    if report.budget_capped:
        console.print("[yellow]Budget cap reached: some items resolved on Stage 1 only.[/]")
    if report.errored_sources:
        console.print(f"[red]Errored sources:[/] {', '.join(report.errored_sources)}")


if __name__ == "__main__":
    app()
