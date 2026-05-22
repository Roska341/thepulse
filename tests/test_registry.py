"""The source registry: what's enabled out of the box vs. needs keys."""

from pulse.adapters.registry import build_registry, default_adapters
from pulse.config import Settings


def test_no_key_sources_enabled():
    reg = build_registry(Settings())
    for sid in ("hackernews", "techcrunch", "sec_edgar", "bluesky"):
        assert reg[sid].enabled is True, sid


def test_keyed_stub_disabled_with_reason():
    reg = build_registry(Settings())
    assert reg["reddit"].enabled is False
    assert reg["reddit"].reason
    assert reg["companies_house"].enabled is False


def test_producthunt_toggles_on_token():
    assert build_registry(Settings(ph_token=None))["producthunt"].enabled is False
    assert build_registry(Settings(ph_token="x"))["producthunt"].enabled is True


def test_all_source_ids_unique():
    ids = [a.source_id for a in default_adapters()]
    assert len(ids) == len(set(ids))


def test_debut_sources_registered_and_enabled():
    reg = build_registry(Settings())
    assert "showhn" in reg and reg["showhn"].enabled
    assert "producthunt_rss" in reg and reg["producthunt_rss"].enabled
    # the keyed Product Hunt API adapter keeps its own id and stays disabled
    assert reg["producthunt"].enabled is False
