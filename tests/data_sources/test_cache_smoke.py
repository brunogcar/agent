"""Smoke test: verify _cache.py imports correctly + cache round-trip works.

Catches the "import json missing" bug class that has hit us TWICE (v1.10 and
v1.25). The _StrictJSONEncoder class references json.JSONEncoder, but if
import json is missing from the module top, the class definition fails with
NameError. The @engine_cached decorator catches this silently (except: pass),
disabling the entire engine cache — no DB created, no cross-run caching.
"""
import os
import tempfile
import pytest


def test_cache_module_imports():
    """Verify _cache.py loads without missing imports."""
    from data_sources import _cache
    assert hasattr(_cache, 'is_enabled')
    assert hasattr(_cache, 'get_cached')
    assert hasattr(_cache, 'set_cached')
    assert hasattr(_cache, '_StrictJSONEncoder')


def test_strict_json_encoder_roundtrip():
    """Verify _StrictJSONEncoder works for periods data."""
    import json
    from data_sources._cache import _StrictJSONEncoder

    test_data = [
        {"date": "2024-12-31", "value": 100.5},
        {"date": "2025-03-31", "value": None},
    ]
    encoded = json.dumps(test_data, cls=_StrictJSONEncoder)
    decoded = json.loads(encoded)
    assert decoded == test_data


def test_cache_roundtrip(tmp_path, monkeypatch):
    """Verify cache write + read round-trip works (creates DB file)."""
    # Point cache at a temp directory
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    # Mock the cache_data_dir to use tmp_path
    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path", lambda: tmp_path / "engine_cache.db")

    # Mock resolve_cnpj to return a fixed CNPJ
    monkeypatch.setattr(_cache, "resolve_cnpj", lambda c: "33000167000101")

    # Mock get_current_fingerprint to return a fixed value
    monkeypatch.setattr(_cache, "get_current_fingerprint", lambda e, c: "test_fp")

    # Write a value
    _cache.set_cached("test_engine", "PETR4", "2024-12-31", 42.5)

    # Read it back
    result = _cache.get_cached("test_engine", "PETR4", "2024-12-31")
    assert result is not None
    assert result["value"] == 42.5

    # Verify DB file was created
    db_file = tmp_path / "engine_cache.db"
    assert db_file.exists()


# ── [v2.2.1.16] ITEM 2 — fingerprint memo per SOURCE ─────────────────────────

def test_fingerprint_memo_per_source_not_per_engine(monkeypatch):
    """[v2.2.1.16] ITEM 2 (dados) — ~30 distinct DFP-sourced engine fns
    used to each trigger their own DFP+ITR fingerprint refresh per
    company per TTL window (~120 connections for 4 queries' worth of
    information). The memo keys on the RESOLVED SOURCE: two different
    engine names sharing a source → ONE uncached call."""
    from data_sources import _cache

    calls: list[tuple] = []

    def fake_uncached(engine_name, company, source=None, series=None):
        calls.append((engine_name, company, source, series))
        return f"g-test|{source}|{company}"

    monkeypatch.setattr(_cache, "get_current_fingerprint_uncached",
                        fake_uncached)
    _cache._fp_cache.clear()
    try:
        # three DIFFERENT engine names, same DFP source → ONE refresh
        a = _cache._get_cached_fingerprint("revenue", "PETR4")
        b = _cache._get_cached_fingerprint("earnings", "PETR4")
        c = _cache._get_cached_fingerprint("ebit", "PETR4")
        assert a == b == c == "g-test|dfp|PETR4"
        assert len(calls) == 1, calls

        # a DIFFERENT source refreshes separately (its own memo key)
        d = _cache._get_cached_fingerprint("price_at", "PETR4")
        assert d == "g-test|cotahist|PETR4"
        assert len(calls) == 2, calls

        # unknown engine → dfp default (memo hit — same key as the trio)
        e = _cache._get_cached_fingerprint("brand_new_engine", "PETR4")
        assert e == "g-test|dfp|PETR4"
        assert len(calls) == 2

        # SGS: the series code rides the key — same series memo-hits,
        # a different series is a different refresh
        _cache._get_cached_fingerprint("selic_at", "PETR4")       # 432
        assert len(calls) == 3
        _cache._get_cached_fingerprint("selic_periods", "PETR4")  # 432 → hit
        assert len(calls) == 3
        assert _cache._get_cached_fingerprint("selic", "PETR4") == (
            "g-test|sgs|PETR4")                                     # 432 → hit
        assert len(calls) == 3
        # the memo KEYS pin the contract: root|source|company (+series
        # for sgs) — [v2.2.0.9 G15] the resolved data root rides the key
        # (a root switch must never serve the previous root's memoized
        # fingerprint); root-agnostic tail checks keep the contract:
        assert any(k.endswith("|dfp|PETR4") for k in _cache._fp_cache)
        assert any(k.endswith("|cotahist|PETR4") for k in _cache._fp_cache)
        assert any(k.endswith("|sgs|PETR4|432") for k in _cache._fp_cache)
        assert not any(k.endswith("|revenue|PETR4")
                       or k.endswith("|revenue") for k in _cache._fp_cache)
    finally:
        _cache._fp_cache.clear()


def test_fingerprint_uncached_accepts_presolved_source(monkeypatch):
    """The uncached resolver takes the pre-resolved source/series (the
    memo path hands them in) and still resolves them from the engine
    name when omitted (the legacy callers' contract)."""
    from data_sources import _cache
    _cache._fp_cache.clear()

    def fake_dfp(cnpj):
        return "3|2025-12-31|1|1"

    monkeypatch.setattr(_cache, "_get_dfp_fingerprint", fake_dfp)
    monkeypatch.setattr(_cache, "resolve_cnpj",
                        lambda c: "33000167000101")
    try:
        # legacy call shape (no source) — resolves dfp from the engine name
        out = _cache.get_current_fingerprint_uncached("revenue", "PETR4")
        assert out == f"{_cache._ENGINE_GEN}|3|2025-12-31|1|1"
        # pre-resolved source — same answer for an unknown engine name
        out2 = _cache.get_current_fingerprint_uncached(
            "anything", "PETR4", source="dfp")
        assert out2 == out
    finally:
        _cache._fp_cache.clear()


# ── [v2.2.1.16] ITEM 1 — batched engine-cache writes ────────────────────────

def test_set_cached_batch_roundtrip(tmp_path, monkeypatch):
    """set_cached_batch writes N rows in ONE transaction and every row
    reads back via get_cached; None values and unresolvable companies
    are dropped (set_cached's own contract)."""
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path", lambda: tmp_path / "engine_cache.db")
    monkeypatch.setattr(_cache, "resolve_cnpj", lambda c: "33000167000101")
    monkeypatch.setattr(_cache, "get_current_fingerprint",
                        lambda e, c: "test_fp")

    _cache.set_cached_batch([
        ("eng_a", "PETR4", "2024-12-31", 1.5),
        ("eng_a", "PETR4", "2023-12-31", 2.5),
        ("eng_b", "PETR4", "2024-12-31", 3.5),
        ("eng_c", "PETR4", "2022-12-31", None),   # None → dropped
    ])

    assert _cache.get_cached("eng_a", "PETR4", "2024-12-31")["value"] == 1.5
    assert _cache.get_cached("eng_a", "PETR4", "2023-12-31")["value"] == 2.5
    assert _cache.get_cached("eng_b", "PETR4", "2024-12-31")["value"] == 3.5
    assert _cache.get_cached("eng_c", "PETR4", "2022-12-31") is None
    assert (tmp_path / "engine_cache.db").exists()


def test_set_cached_batch_drops_unresolvable_and_fp_none(tmp_path, monkeypatch):
    """A company whose cnpj or fingerprint resolves None is dropped —
    exactly what the per-row set_cached does today."""
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path", lambda: tmp_path / "engine_cache.db")
    # cnpj resolves for all; fingerprint None for eng_nofp only
    monkeypatch.setattr(_cache, "resolve_cnpj", lambda c: "33000167000101")
    monkeypatch.setattr(
        _cache, "get_current_fingerprint",
        lambda e, c: "test_fp" if e == "eng_fp" else None)

    _cache.set_cached_batch([
        ("eng_fp", "PETR4", "2024-12-31", 9.0),
        ("eng_nofp", "PETR4", "2024-12-31", 8.0),
    ])
    assert _cache.get_cached("eng_fp", "PETR4", "2024-12-31")["value"] == 9.0
    assert _cache.get_cached("eng_nofp", "PETR4", "2024-12-31") is None

    # cnpj unresolvable → dropped, never raising
    monkeypatch.setattr(_cache, "resolve_cnpj", lambda c: None)
    _cache.set_cached_batch([("eng_x", "PETR4", "2024-12-31", 7.0)])


def test_set_cached_periods_batch_roundtrip(tmp_path, monkeypatch):
    """The engine_periods twin: one transaction, rows read back via
    get_cached_periods; a non-serializable payload drops its row only."""
    import threading as _th
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path", lambda: tmp_path / "engine_cache.db")
    monkeypatch.setattr(_cache, "resolve_cnpj", lambda c: "33000167000101")
    monkeypatch.setattr(_cache, "get_current_fingerprint",
                        lambda e, c: "test_fp")

    _cache.set_cached_periods_batch([
        ("eng_a", "PETR4", "", [{"date": "2024-12-31", "v": 1.0}]),
        ("eng_a", "PETR4", "2021-01-01_2026-01-01",
         [{"date": "2021-06-30", "v": 2.0}]),
        ("eng_bad", "PETR4", "", [{"nope": _th.Lock()}]),  # unserializable
    ])

    assert _cache.get_cached_periods("eng_a", "PETR4") == [
        {"date": "2024-12-31", "v": 1.0}]
    assert _cache.get_cached_periods(
        "eng_a", "PETR4", "2021-01-01_2026-01-01") == [
        {"date": "2021-06-30", "v": 2.0}]
    assert _cache.get_cached_periods("eng_bad", "PETR4") is None


# ── [v2.2.1.17] F5 — the batch writers' memo invalidation rides the CNPJ ────

def test_set_cached_batch_invalidates_the_cnpj_keyed_memo(tmp_path,
                                                           monkeypatch):
    """[v2.2.1.17] F5 (the .16 review): the batch's invalidation loop
    destructured the pair key as (engine_name, cnpj) — but the pair's
    second member is the COMPANY ALIAS, so a ticker-aliased flush
    invalidated (engine, "PETR4") while is_valid() keys (engine,
    RESOLVED_CNPJ): a primed negative memo under the CNPJ survived the
    flush and the next read kept missing the just-written cache. The
    CNPJ-keyed memo must be gone after both batch writers run."""
    import time
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path",
                        lambda: tmp_path / "engine_cache.db")
    monkeypatch.setattr(_cache, "resolve_cnpj",
                        lambda c: "33000167000101")
    monkeypatch.setattr(_cache, "get_current_fingerprint",
                        lambda e, c: "test_fp")

    # prime the memo NEGATIVE under the resolved CNPJ (the is_valid()
    # key — a read that found no cache row)
    _cache._isvalid_memo[("eng_m", "33000167000101")] = (
        "test_fp", False, time.monotonic() + 600.0)
    _cache.set_cached_batch([("eng_m", "PETR4", "2024-12-31", 1.5)])
    assert ("eng_m", "33000167000101") not in _cache._isvalid_memo, \
        "the CNPJ-keyed negative memo survived the ticker-aliased flush"
    assert _cache.get_cached("eng_m", "PETR4", "2024-12-31")["value"] == 1.5

    # the periods twin owns the same fix
    _cache._isvalid_memo[("eng_p", "33000167000101")] = (
        "test_fp", False, time.monotonic() + 600.0)
    _cache.set_cached_periods_batch(
        [("eng_p", "PETR4", "", [{"date": "2024-12-31", "v": 1.0}])])
    assert ("eng_p", "33000167000101") not in _cache._isvalid_memo
    assert _cache.get_cached_periods("eng_p", "PETR4") == [
        {"date": "2024-12-31", "v": 1.0}]


def test_set_cached_batch_dedupes_invalidation_by_resolved_cnpj(
        tmp_path, monkeypatch):
    """[v2.2.1.18] openai LOW 3 on .17: two aliases of the SAME CNPJ in
    one flush (PETR4 + PETR4F) invalidated the memo TWICE — the
    invalidation is idempotent so it wasn't a correctness bug, but the
    one-invalidation-per-(engine, resolved CNPJ) contract is now
    explicit: the loop DEDUPES the resolved pairs before popping."""
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "0")

    from data_sources import _cache

    monkeypatch.setattr(_cache, "cache_data_dir", lambda: tmp_path)
    monkeypatch.setattr(_cache, "db_path",
                        lambda: tmp_path / "engine_cache.db")
    monkeypatch.setattr(_cache, "resolve_cnpj",
                        lambda c: "33000167000101")
    monkeypatch.setattr(_cache, "get_current_fingerprint",
                        lambda e, c: "test_fp")
    pops: list = []
    real_inv = _cache._isvalid_memo_invalidate

    def _counting(engine_name, cnpj):
        pops.append((engine_name, cnpj))
        return real_inv(engine_name, cnpj)

    monkeypatch.setattr(_cache, "_isvalid_memo_invalidate", _counting)
    # TWO aliases of the same CNPJ in ONE flush
    _cache.set_cached_batch([
        ("eng_m", "PETR4", "2024-12-31", 1.5),
        ("eng_m", "PETR4F", "2024-12-31", 1.5)])
    # ONE invalidation per unique (engine, resolved CNPJ)
    assert pops == [("eng_m", "33000167000101")]

    # the periods twin owns the same dedupe
    pops.clear()
    _cache.set_cached_periods_batch([
        ("eng_p", "PETR4", "", [{"date": "2024-12-31", "v": 1.0}]),
        ("eng_p", "PETR4F", "", [{"date": "2024-12-31", "v": 1.0}])])
    assert pops == [("eng_p", "33000167000101")]
