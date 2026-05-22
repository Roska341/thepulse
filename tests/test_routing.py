"""Cascade routing: who publishes, who escalates, who gets quarantined."""

import pytest

from pulse.models.verdict import SignalVerdict
from pulse.pipeline.outcomes import (
    CONFIDENCE_THRESHOLD,
    Outcome,
    needs_stage2,
    route_stage1,
    route_stage2,
)


def _v(**over):
    base = dict(
        extraction_ok=True,
        extraction_confidence=0.95,
        is_real_startup=True,
        is_real_startup_reason="ok",
        is_new_company=True,
        is_new_company_reason="brand-new company, first public appearance",
        company_name="Acme",
        summary="Acme did a thing.",
        signal_type="launch",
        region="usa",
        categories=["ai"],
        content_quality="high",
    )
    base.update(over)
    return SignalVerdict(**base)


def test_high_confidence_launch_publishes():
    assert route_stage1(_v(signal_type="launch", extraction_confidence=0.9)) is Outcome.PUBLISHED


def test_low_confidence_escalates():
    assert route_stage1(_v(extraction_confidence=0.6)) is Outcome.ESCALATED


def test_funded_always_escalates_even_at_high_confidence():
    assert route_stage1(_v(signal_type="funded", extraction_confidence=0.99)) is Outcome.ESCALATED


def test_closed_always_escalates():
    assert route_stage1(_v(signal_type="closed", extraction_confidence=0.99)) is Outcome.ESCALATED


def test_failed_extraction_quarantines():
    assert route_stage1(_v(extraction_ok=False, extraction_confidence=0.9)) is Outcome.QUARANTINED


def test_threshold_boundary_publishes_at_exactly_threshold():
    assert route_stage1(_v(extraction_confidence=CONFIDENCE_THRESHOLD)) is Outcome.PUBLISHED


def test_needs_stage2_logic():
    assert needs_stage2(_v(signal_type="closed", extraction_confidence=0.99)) is True
    assert needs_stage2(_v(signal_type="launch", extraction_confidence=0.9)) is False
    assert needs_stage2(_v(signal_type="launch", extraction_confidence=0.84)) is True


def test_stage2_publishes_on_ok_quarantines_on_fail():
    assert route_stage2(_v(extraction_ok=True)) is Outcome.PUBLISHED
    assert route_stage2(_v(extraction_ok=False)) is Outcome.QUARANTINED


def test_not_real_startup_rejects_at_stage1():
    assert route_stage1(_v(is_real_startup=False)) is Outcome.REJECTED


def test_confident_non_debut_rejects_at_stage1():
    assert route_stage1(_v(is_new_company=False, extraction_confidence=0.95)) is Outcome.REJECTED


def test_low_confidence_non_debut_escalates():
    assert route_stage1(_v(is_new_company=False, extraction_confidence=0.6)) is Outcome.ESCALATED


def test_stage2_rejects_non_debut():
    assert route_stage2(_v(is_new_company=False)) is Outcome.REJECTED


def test_stage2_rejects_non_startup():
    assert route_stage2(_v(is_real_startup=False)) is Outcome.REJECTED


def test_stage2_publishes_debut():
    assert route_stage2(_v(is_new_company=True, is_real_startup=True)) is Outcome.PUBLISHED
