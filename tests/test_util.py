"""Tests for url and text utilities (idempotency key + SQLite fuzzy dedup)."""

import pytest

from pulse.util.text import jaccard_similarity, normalize_name, trigram_set
from pulse.util.urls import normalize_url, url_sha256


class TestNormalizeUrl:
    def test_lowercases_scheme_and_host_but_keeps_path_case(self):
        assert normalize_url("HTTP://Example.COM/Path/To") == "http://example.com/Path/To"

    def test_strips_fragment(self):
        assert normalize_url("http://x.com/a#section") == "http://x.com/a"

    def test_strips_default_ports(self):
        assert normalize_url("http://x.com:80/a") == "http://x.com/a"
        assert normalize_url("https://x.com:443/a") == "https://x.com/a"

    def test_drops_utm_tracking_params_keeps_others(self):
        assert (
            normalize_url("http://x.com/a?utm_source=t&id=5&utm_medium=x")
            == "http://x.com/a?id=5"
        )

    def test_strips_trailing_slash(self):
        assert normalize_url("http://x.com/a/") == "http://x.com/a"
        assert normalize_url("http://x.com/") == "http://x.com"

    def test_is_idempotent(self):
        u = "HTTPS://Example.com:443/Foo/?utm_source=z&b=2#frag"
        once = normalize_url(u)
        assert normalize_url(once) == once


class TestUrlSha256:
    def test_is_64_hex_chars(self):
        h = url_sha256("http://x.com/a")
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)

    def test_same_after_normalization_yields_same_hash(self):
        assert url_sha256("HTTP://X.com/a/#f") == url_sha256("http://x.com/a")

    def test_different_urls_differ(self):
        assert url_sha256("http://x.com/a") != url_sha256("http://x.com/b")


class TestNormalizeName:
    def test_lowercases_and_collapses_whitespace(self):
        assert normalize_name("  Acme   Robotics  ") == "acme robotics"

    def test_strips_trailing_punctuation_and_legal_suffix(self):
        assert normalize_name("Acme Inc.") == normalize_name("Acme")
        assert normalize_name("Acme, LLC") == normalize_name("Acme")


class TestJaccardSimilarity:
    def test_identical_is_one(self):
        assert jaccard_similarity("openai", "openai") == 1.0

    def test_disjoint_is_zero(self):
        assert jaccard_similarity("abc", "xyz") == 0.0

    def test_near_duplicate_names_exceed_dedup_threshold(self):
        a = normalize_name("Acme Robotics Inc.")
        b = normalize_name("Acme Robotics")
        assert jaccard_similarity(a, b) >= 0.85

    def test_distinct_companies_below_threshold(self):
        a = normalize_name("Acme Robotics")
        b = normalize_name("Globex Industries")
        assert jaccard_similarity(a, b) < 0.85

    def test_two_empty_strings_is_one(self):
        assert jaccard_similarity("", "") == 1.0


def test_trigram_set_pads_short_strings():
    # padded trigrams so single/two-char tokens still compare
    assert trigram_set("ab") == {"  a", " ab", "ab ", "b  "}
