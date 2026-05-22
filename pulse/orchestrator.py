"""The one-shot scrape pass: fetch -> stage0 -> judge cascade -> persist.

``run_scrape_pass`` is deliberately framework-agnostic. The CLI calls it today;
an APScheduler job or FastAPI background task calls the identical function when
this moves to a server.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from pulse.adapters.base import AdapterContext, SourceAdapter
from pulse.adapters.http import PoliteClient
from pulse.config import Settings
from pulse.db import repo
from pulse.db.schema import RawSignalRow
from pulse.judge.cost import BudgetGuard
from pulse.judge.verdicts import persist_verdict
from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import Region, SignalVerdict
from pulse.pipeline import stage0
from pulse.pipeline.cascade import Cascade
from pulse.pipeline.outcomes import Outcome, route_stage1, route_stage2
from pulse.pipeline.stage1 import MAX_BATCH

STAGE0_DECISION = 0


@dataclass
class SourceReport:
    source_id: str
    fetched: int = 0
    candidates: int = 0  # passed Stage 0
    published: int = 0
    quarantined: int = 0
    rejected: int = 0
    error: str | None = None


@dataclass
class RunReport:
    sources: list[SourceReport] = field(default_factory=list)
    stage1_calls: int = 0
    stage2_calls: int = 0
    spend: Decimal = Decimal("0")
    budget_cap: Decimal = Decimal("0")
    budget_capped: bool = False

    @property
    def total_published(self) -> int:
        return sum(s.published for s in self.sources)

    @property
    def total_quarantined(self) -> int:
        return sum(s.quarantined for s in self.sources)

    @property
    def total_rejected(self) -> int:
        return sum(s.rejected for s in self.sources)

    @property
    def errored_sources(self) -> list[str]:
        return [s.source_id for s in self.sources if s.error]


def _chunks(seq: Sequence, n: int) -> Iterable[Sequence]:
    for i in range(0, len(seq), n):
        yield seq[i : i + n]


def _stage0_verdict(raw: RawSignal) -> SignalVerdict:
    """Synthetic verdict for --no-llm: publish on deterministic checks alone."""
    region = raw.extra.get("region_default", "global")
    if region not in Region._value2member_map_:
        region = "global"
    return SignalVerdict(
        extraction_ok=True,
        extraction_confidence=1.0,
        is_real_startup=True,
        is_real_startup_reason="stage 0 passthrough (no LLM)",
        is_new_company=True,
        is_new_company_reason="stage 0 passthrough (no LLM)",
        company_name=(raw.company_name_raw or "").strip() or "Unknown",
        summary=raw.title,
        signal_type="other",
        region=region,
        categories=[],
        content_quality="mid",
    )


def _publish(session, row: RawSignalRow, raw: RawSignal, verdict: SignalVerdict, stage: int) -> None:
    company = (verdict.company_name or "").strip()
    if not company or company.lower() == "unknown":
        company = raw.company_name_raw
    repo.publish_signal(
        session,
        raw_signal_id=row.id,
        source_id=row.source_id,
        title=row.title,
        summary=verdict.summary or verdict.is_real_startup_reason or row.title,
        verdict=verdict,
        decided_by_stage=stage,
        published_at=raw.published_at,
        company_name=company,
    )


async def run_scrape_pass(
    session,
    *,
    adapters: list[SourceAdapter],
    settings: Settings,
    cascade: Cascade | None,
    budget_guard: BudgetGuard,
    limit: int | None = None,
    no_llm: bool = False,
    now: datetime | None = None,
    freshness_hours: int = 24,
    enabled_source_ids: set[str] | None = None,
    check_liveness: bool = False,
    commit: bool = True,
) -> RunReport:
    now = now or datetime.now(timezone.utc)
    allow = enabled_source_ids or {a.source_id for a in adapters}
    report = RunReport(budget_cap=budget_guard.cap)

    for adapter in adapters:
        sr = SourceReport(source_id=adapter.source_id)
        client = PoliteClient(
            user_agent=settings.user_agent,
            requests_per_min=adapter.requests_per_min,
            robots_check=adapter.robots_check,
        )
        run = repo.start_run(session, adapter.source_id)
        try:
            ctx = AdapterContext(client=client, settings=settings, now=now)
            raws = await adapter.fetch(ctx, limit)
            sr.fetched = len(raws)

            candidates: list[tuple[RawSignalRow, RawSignal]] = []
            for raw in raws:
                row, created = repo.upsert_raw_signal(session, raw)
                if not created:
                    sr.rejected += 1  # URL already seen
                    continue
                result = stage0.evaluate(
                    row,
                    raw,
                    session,
                    now=now,
                    enabled_source_ids=allow,
                    freshness_hours=freshness_hours,
                )
                if result.action is stage0.Stage0Action.REJECT:
                    sr.rejected += 1
                elif result.action is stage0.Stage0Action.QUARANTINE:
                    repo.quarantine_item(
                        session, raw_signal_id=row.id, reason=result.reason or "stage0", stage=0
                    )
                    sr.quarantined += 1
                else:
                    if check_liveness:
                        resp = await client.head(str(raw.url))
                        alive = resp is not None and resp.status_code < 400
                        row.extra = {**(row.extra or {}), "url_alive": alive}
                    candidates.append((row, raw))
            sr.candidates = len(candidates)

            if no_llm or cascade is None:
                for row, raw in candidates:
                    _publish(session, row, raw, _stage0_verdict(raw), STAGE0_DECISION)
                    sr.published += 1
            else:
                _judge(session, candidates, cascade, budget_guard, report, sr)

            repo.finish_run(
                session,
                run,
                status="ok",
                items_found=sr.fetched,
                items_published=sr.published,
                items_quarantined=sr.quarantined,
                items_rejected=sr.rejected,
            )
            if commit:
                session.commit()
        except Exception as exc:  # noqa: BLE001 - record and continue to next source
            session.rollback()
            sr.error = str(exc)
            failed = repo.start_run(session, adapter.source_id)
            repo.finish_run(session, failed, status="error", error=str(exc))
            if commit:
                session.commit()
        finally:
            await client.aclose()
        report.sources.append(sr)

    report.spend = repo.day_spend(session)
    if not commit:
        session.rollback()
    return report


def _judge(session, candidates, cascade: Cascade, budget_guard: BudgetGuard, report: RunReport, sr: SourceReport) -> None:
    for chunk in _chunks(candidates, MAX_BATCH):
        rows = [row for row, _ in chunk]
        outputs = cascade.judge_batch(rows)
        report.stage1_calls += 1
        for (row, raw), output in zip(chunk, outputs):
            persist_verdict(
                session,
                raw_signal_id=row.id,
                stage=1,
                model=output.model,
                usage=output.usage,
                verdict=output.verdict,
            )
            decision = route_stage1(output.verdict)
            if decision is Outcome.QUARANTINED:
                repo.quarantine_item(
                    session, raw_signal_id=row.id, reason="stage1 extraction_ok=false", stage=1
                )
                sr.quarantined += 1
            elif decision is Outcome.PUBLISHED:
                _publish(session, row, raw, output.verdict, stage=1)
                sr.published += 1
            elif decision is Outcome.REJECTED:
                sr.rejected += 1
            else:  # ESCALATED
                _escalate(session, row, raw, output.verdict, cascade, budget_guard, report, sr)


def _escalate(session, row, raw, stage1_verdict, cascade, budget_guard, report, sr) -> None:
    if not budget_guard.can_run_stage2():
        report.budget_capped = True
        # Budget exhausted: fall back to the Stage 1 verdict, but still apply the
        # debut gate so we never publish a non-debut we could not re-verify.
        if route_stage2(stage1_verdict) is Outcome.PUBLISHED:
            _publish(session, row, raw, stage1_verdict, stage=1)
            sr.published += 1
        else:
            repo.quarantine_item(
                session, raw_signal_id=row.id,
                reason="budget cap: stage2 skipped, failed debut gate", stage=1,
            )
            sr.quarantined += 1
        return
    try:
        output = cascade.judge_one(row)
        report.stage2_calls += 1
        persist_verdict(
            session,
            raw_signal_id=row.id,
            stage=2,
            model=output.model,
            usage=output.usage,
            verdict=output.verdict,
        )
        decision = route_stage2(output.verdict)
        if decision is Outcome.PUBLISHED:
            _publish(session, row, raw, output.verdict, stage=2)
            sr.published += 1
        elif decision is Outcome.REJECTED:
            sr.rejected += 1
        else:  # QUARANTINED (extraction failure)
            repo.quarantine_item(
                session, raw_signal_id=row.id, reason="stage2 extraction_ok=false", stage=2
            )
            sr.quarantined += 1
    except Exception as exc:  # noqa: BLE001 - a judge failure quarantines the item
        repo.quarantine_item(
            session, raw_signal_id=row.id, reason=f"stage2 failure: {exc}", stage=2
        )
        sr.quarantined += 1
