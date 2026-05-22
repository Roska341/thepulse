"""Tests for the spec-exact Pydantic domain models."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from pulse.models.raw_signal import RawSignal
from pulse.models.verdict import (
    BatchVerdict,
    Region,
    SignalType,
    SignalVerdict,
)


def _raw(**over):
    base = dict(
        source_id="hackernews",
        source_item_id="123",
        url="https://example.com/launch",
        title="Acme launches new robot",
        body="A short body.",
        company_name_raw="Acme",
        published_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
        scraped_at=datetime(2026, 5, 2, tzinfo=timezone.utc),
        raw_html_snippet="<p>Acme launches</p>",
    )
    base.update(over)
    return base


class TestRawSignal:
    def test_accepts_valid(self):
        rs = RawSignal(**_raw())
        assert rs.source_id == "hackernews"
        assert str(rs.url).startswith("https://example.com/launch")
        assert rs.extra == {}

    def test_title_too_short_rejected(self):
        with pytest.raises(ValidationError):
            RawSignal(**_raw(title="ab"))

    def test_title_too_long_rejected(self):
        with pytest.raises(ValidationError):
            RawSignal(**_raw(title="x" * 301))

    def test_body_too_long_rejected(self):
        with pytest.raises(ValidationError):
            RawSignal(**_raw(body="x" * 10_001))

    def test_invalid_url_rejected(self):
        with pytest.raises(ValidationError):
            RawSignal(**_raw(url="not-a-url"))

    def test_unknown_field_forbidden(self):
        with pytest.raises(ValidationError):
            RawSignal(**_raw(surprise="boom"))

    def test_optional_fields_default(self):
        data = _raw()
        data.pop("body")
        data.pop("company_name_raw")
        data.pop("raw_html_snippet")
        rs = RawSignal(**data)
        assert rs.body is None
        assert rs.company_name_raw is None


def _verdict(**over):
    base = dict(
        extraction_ok=True,
        extraction_confidence=0.9,
        is_real_startup=True,
        is_real_startup_reason="Clear product launch with a named company.",
        is_new_company=True,
        is_new_company_reason="brand-new company, first public appearance",
        company_name="Acme",
        summary="Acme launched a developer tool.",
        signal_type="launch",
        region="usa",
        categories=["devtools", "ai"],
        content_quality="high",
    )
    base.update(over)
    return base


class TestSignalVerdict:
    def test_accepts_valid(self):
        v = SignalVerdict(**_verdict())
        assert v.signal_type is SignalType.LAUNCH
        assert v.region is Region.USA

    def test_confidence_above_one_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(extraction_confidence=1.5))

    def test_confidence_below_zero_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(extraction_confidence=-0.1))

    def test_reason_too_long_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(is_real_startup_reason="x" * 201))

    def test_too_many_categories_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(categories=["a", "b", "c", "d", "e", "f"]))

    def test_invalid_signal_type_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(signal_type="exploded"))

    def test_invalid_region_rejected(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(region="antarctica"))

    def test_requires_new_company_fields(self):
        data = _verdict()
        data.pop("is_new_company", None)
        with pytest.raises(ValidationError):
            SignalVerdict(**data)

    def test_requires_new_company_reason(self):
        data = _verdict()
        data.pop("is_new_company_reason", None)
        with pytest.raises(ValidationError):
            SignalVerdict(**data)

    def test_new_company_reason_max_length(self):
        with pytest.raises(ValidationError):
            SignalVerdict(**_verdict(is_new_company_reason="x" * 201))


class TestBatchVerdict:
    def test_accepts_up_to_five(self):
        bv = BatchVerdict(items=[SignalVerdict(**_verdict()) for _ in range(5)])
        assert len(bv.items) == 5

    def test_more_than_five_rejected(self):
        with pytest.raises(ValidationError):
            BatchVerdict(items=[SignalVerdict(**_verdict()) for _ in range(6)])

    def test_empty_rejected(self):
        with pytest.raises(ValidationError):
            BatchVerdict(items=[])


class TestEnums:
    def test_signal_type_members(self):
        assert {s.value for s in SignalType} == {
            "launch",
            "funded",
            "grew",
            "closed",
            "deal",
            "other",
        }

    def test_region_members(self):
        assert {r.value for r in Region} == {"latam", "usa", "europe", "global"}
