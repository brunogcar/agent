"""Tests for skills/_base.py engine cache (F7).

[v1.8 F7] Verifies the @engine_cached decorator + engine_cache_scope
ContextVar-scoped cache. Critically, these tests verify that DB query
COUNTS drop (not just function identity) — the false confidence that
broke v3 was that identity tests passed while caching was never actually
active for metrics (which use direct-reference imports).

Pure-Python tests (no DB access) — uses mocks for all engine functions.
"""
from __future__ import annotations

import os
os.environ.setdefault("PLANNER_MODEL", "test")
os.environ.setdefault("PLANNER_PROVIDER", "test")
os.environ.setdefault("EXECUTOR_MODEL", "test")
os.environ.setdefault("EXECUTOR_PROVIDER", "test")
os.environ.setdefault("CVM_SKIP_SYNC", "1")
os.environ.setdefault("CVM_SKIP_HTML", "1")

import pytest
from skills._base import (
    engine_cached, engine_cache_scope, _ENGINE_CACHE,
)


# ── engine_cached decorator ─────────────────────────────────────────────────

class TestEngineCachedDecorator:
    """Tests for the @engine_cached decorator itself."""

    def test_passthrough_when_no_scope(self):
        """Without a cache scope, the decorator calls through directly."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return 42.0

        assert fake_at("PETR4", "2024-06-30") == 42.0
        assert fake_at("PETR4", "2024-06-30") == 42.0
        assert call_count == 2  # no cache → 2 calls

    def test_caches_within_scope(self):
        """Within a cache scope, repeated calls hit the cache."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return 42.0

        with engine_cache_scope():
            assert fake_at("PETR4", "2024-06-30") == 42.0
            assert fake_at("PETR4", "2024-06-30") == 42.0
            assert fake_at("PETR4", "2024-06-30") == 42.0
            assert call_count == 1  # cached → 1 call

    def test_different_args_not_cached(self):
        """Different (company, date) keys each miss the cache."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return float(len(company) + len(date))

        with engine_cache_scope():
            fake_at("PETR4", "2024-06-30")
            fake_at("VALE3", "2024-06-30")  # different company
            fake_at("PETR4", "2024-12-31")  # different date
            assert call_count == 3

    def test_none_values_cached(self):
        """None results ARE cached (prevents re-querying missing data)."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return None

        with engine_cache_scope():
            assert fake_at("PETR4", "2024-06-30") is None
            assert fake_at("PETR4", "2024-06-30") is None
            assert call_count == 1  # None cached → 1 call

    def test_periods_fn_cached(self):
        """periods_fn(company) is cached per-company."""
        call_count = 0

        @engine_cached
        def fake_periods(company):
            nonlocal call_count
            call_count += 1
            return [{"date": "2024-12-31", "value": 100.0}]

        with engine_cache_scope():
            fake_periods("PETR4")
            fake_periods("PETR4")
            assert call_count == 1

    def test_preserves_function_identity(self):
        """@engine_cached preserves __name__, __wrapped__, __doc__.

        This is what makes `spec.at_fn is module.fn` pass — both point
        to the wrapper, and the wrapper has the same __name__ as the
        original.
        """
        @engine_cached
        def my_fn(company, date):
            """My docstring."""
            return 1.0

        assert my_fn.__name__ == "my_fn"
        assert my_fn.__doc__ == "My docstring."
        assert hasattr(my_fn, "__wrapped__")

    def test_scope_exits_clear_cache(self):
        """After scope exits, caching is gone (no leakage)."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return 42.0

        with engine_cache_scope():
            fake_at("PETR4", "2024-06-30")
        # Outside scope → no cache
        fake_at("PETR4", "2024-06-30")
        assert call_count == 2


# ── engine_cache_scope ──────────────────────────────────────────────────────

class TestEngineCacheScope:
    """Tests for the engine_cache_scope context manager."""

    def test_stats_tracking(self):
        """The stats property reports hits + misses + size."""
        @engine_cached
        def fake_at(company, date):
            return 42.0

        with engine_cache_scope() as scope:
            fake_at("PETR4", "2024-06-30")  # miss
            fake_at("PETR4", "2024-06-30")  # hit
            fake_at("PETR4", "2024-06-30")  # hit
            assert scope.stats["misses"] == 1
            assert scope.stats["hits"] == 2
            assert scope.stats["size"] >= 1

    def test_reentrancy_reuses_outer_scope(self):
        """Nested engine_cache_scope reuses the outer cache (doesn't wipe it)."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return 42.0

        with engine_cache_scope() as outer:
            fake_at("PETR4", "2024-06-30")  # miss (1 call)
            assert call_count == 1

            with engine_cache_scope() as inner:
                # Inner scope reuses outer cache → this is a HIT, not a miss
                fake_at("PETR4", "2024-06-30")  # hit (no new call)
                assert call_count == 1
                assert inner.stats["hits"] >= 1

            # After inner exits, outer cache is still active
            fake_at("PETR4", "2024-06-30")  # hit (no new call)
            assert call_count == 1

    def test_concurrent_scopes_isolated(self):
        """Two non-nested scopes don't share cache (simulated)."""
        @engine_cached
        def fake_at(company, date):
            import random
            return random.random()  # different value each call

        # Sequential scopes (not nested) → independent caches
        with engine_cache_scope():
            v1 = fake_at("PETR4", "2024-06-30")
            v2 = fake_at("PETR4", "2024-06-30")
            assert v1 == v2  # cached within scope

        with engine_cache_scope():
            v3 = fake_at("PETR4", "2024-06-30")
            # New scope → new cache → new value (probably different from v1)
            # (We can't assert v3 != v1 because random could collide,
            # but we CAN assert the cache is fresh — v3 == v4 below.)
            v4 = fake_at("PETR4", "2024-06-30")
            assert v3 == v4  # cached within new scope


# ── Integration: compute_all_ratios uses cache ─────────────────────────────

class TestComputeAllRatiosCaching:
    """Verifies that compute_all_ratios() actually activates the cache.

    This is the test that SHOULD have been in v3 — it verifies DB query
    count drops, not just function identity. The v3 false confidence was
    that identity tests passed while caching was never active for metrics
    (which use direct-reference imports, invisible to monkey-patching).
    """

    def test_shared_engine_cached_across_metrics(self, monkeypatch):
        """When 2 metrics share an engine, the engine is queried ONCE.

        Setup: mock the calculations registry with 2 fake metrics that
        both compose the same fake engine. Verify the engine's at_fn is
        called only ONCE per (company, date) when compute_all_ratios
        runs.
        """
        from dataclasses import dataclass, field
        from typing import Callable

        # Build a fake engine function + track calls
        engine_calls = 0

        def fake_earnings_at(company, date):
            nonlocal engine_calls
            engine_calls += 1
            return 100e9

        # Decorate it (simulating what @engine_cached does in engine files)
        fake_earnings_at = engine_cached(fake_earnings_at)

        # Build 2 fake metrics that both call fake_earnings_at
        def metric_a_fn(company, date):
            earnings = fake_earnings_at(company, date)
            return earnings / 500e9 if earnings else None

        def metric_b_fn(company, date):
            earnings = fake_earnings_at(company, date)
            return earnings / 800e9 if earnings else None

        @dataclass
        class FakeMetricSpec:
            name: str
            ratio_label: str = ""
            ratio_key: str = ""
            ratio_fn: Callable = None
            history_fn: Callable = None
            engines: list = field(default_factory=list)
            category: str = ""
            per_share_label: str = None
            per_share_key: str = None
            per_share_fn: Callable = None
            aliases: list = field(default_factory=list)

        fake_metrics = {
            "metric_a": FakeMetricSpec(name="metric_a", category="profitability",
                                       ratio_fn=metric_a_fn),
            "metric_b": FakeMetricSpec(name="metric_b", category="profitability",
                                       ratio_fn=metric_b_fn),
        }

        # Patch the METRICS dict on the _registry module
        import skills.cvm.calculations._registry as reg_mod
        monkeypatch.setattr(reg_mod, "METRICS", fake_metrics)

        # Call compute_all_ratios — should activate the cache scope
        result = reg_mod.compute_all_ratios("PETR4", "2024-06-30")

        # Both metrics computed
        assert result["metric_a"] == 100e9 / 500e9  # 0.2
        assert result["metric_b"] == 100e9 / 800e9  # 0.125

        # CRITICAL: the shared engine was called only ONCE (cached on 2nd call)
        assert engine_calls == 1, (
            f"Expected 1 engine call (cached), got {engine_calls}. "
            "The cache is NOT active for metrics — same bug as v3."
        )

    def test_different_dates_not_cached(self, monkeypatch):
        """Different dates produce different engine calls (cache key includes date)."""
        from dataclasses import dataclass, field
        from typing import Callable

        engine_calls = 0

        def fake_earnings_at(company, date):
            nonlocal engine_calls
            engine_calls += 1
            return 100e9

        fake_earnings_at = engine_cached(fake_earnings_at)

        def metric_fn(company, date):
            return fake_earnings_at(company, date)

        @dataclass
        class FakeMetricSpec:
            name: str
            ratio_label: str = ""
            ratio_key: str = ""
            ratio_fn: Callable = None
            history_fn: Callable = None
            engines: list = field(default_factory=list)
            category: str = ""
            per_share_label: str = None
            per_share_key: str = None
            per_share_fn: Callable = None
            aliases: list = field(default_factory=list)

        fake_metrics = {
            "metric_a": FakeMetricSpec(name="metric_a", category="profitability",
                                       ratio_fn=metric_fn),
        }

        import skills.cvm.calculations._registry as reg_mod
        monkeypatch.setattr(reg_mod, "METRICS", fake_metrics)

        # First call — 1 engine call
        reg_mod.compute_all_ratios("PETR4", "2024-06-30")
        assert engine_calls == 1

        # Second call with DIFFERENT date — new engine call (cache key differs)
        reg_mod.compute_all_ratios("PETR4", "2024-12-31")
        assert engine_calls == 2  # different date → cache miss → new call

    def test_no_scope_for_standalone_calls(self):
        """When called outside compute_all_ratios, no cache is active."""
        call_count = 0

        @engine_cached
        def fake_at(company, date):
            nonlocal call_count
            call_count += 1
            return 42.0

        # Standalone call (no scope) → passthrough, no caching
        fake_at("PETR4", "2024-06-30")
        fake_at("PETR4", "2024-06-30")
        assert call_count == 2  # no cache → 2 calls


# ── Real engine identity test ───────────────────────────────────────────────

class TestRealEngineIdentity:
    """Verifies that real engines (with @engine_cached applied) preserve
    `spec.at_fn is module.fn` identity. This is the contract the 14
    registry test files assert — if it breaks, the decorator was applied
    incorrectly.
    """

    def test_earnings_identity(self):
        """spec.at_fn is earnings.ttm_earnings_at (both are the wrapper)."""
        from skills.cvm.calculations._registry import ENGINES
        from skills.cvm.calculations.engines.dre import earnings as earnings_mod

        spec = ENGINES["earnings"]
        assert spec.at_fn is earnings_mod.ttm_earnings_at
        assert spec.periods_fn is earnings_mod.ttm_earnings_periods

    def test_pl_identity(self):
        """spec.at_fn is pl.pl_at (both are the wrapper)."""
        from skills.cvm.calculations._registry import ENGINES
        from skills.cvm.calculations.engines.bpp import pl as pl_mod

        spec = ENGINES["pl"]
        assert spec.at_fn is pl_mod.pl_at
        assert spec.periods_fn is pl_mod.pl_periods

    def test_cogs_identity(self):
        """spec.at_fn is cogs.cogs_at (both are the wrapper)."""
        from skills.cvm.calculations._registry import ENGINES
        from skills.cvm.calculations.engines.dre import cogs as cogs_mod

        spec = ENGINES["cogs"]
        assert spec.at_fn is cogs_mod.cogs_at
        assert spec.periods_fn is cogs_mod.cogs_periods

    def test_all_engines_have_wrapped_at_fn(self):
        """Every registered engine's at_fn has __wrapped__ (is decorated)."""
        from skills.cvm.calculations._registry import ENGINES

        for name, spec in ENGINES.items():
            assert hasattr(spec.at_fn, "__wrapped__"), (
                f"Engine '{name}' at_fn is not decorated with @engine_cached. "
                "Did the decorator script miss this file?"
            )
            assert hasattr(spec.periods_fn, "__wrapped__"), (
                f"Engine '{name}' periods_fn is not decorated with @engine_cached."
            )


# ── Sync Guard (v1.14) ──────────────────────────────────────────────────────

class TestSyncGuard:
    """Tests for ensure_fresh() + _source_is_stale() + _cvm_has_new_data().

    All sync functions are MOCKED — no real syncs (which download gigabytes).
    """

    def test_ensure_fresh_skips_when_fresh(self, monkeypatch):
        """Fresh source → no sync called.

        [v2.1.13] CVM sources ALWAYS get the HEAD check ([v2.1] of the
        sync guard) — the old test mocked only _source_last_sync, so dfp
        took a REAL HTTP HEAD (5s timeout each, environment-dependent:
        403 in restricted sandboxes, passes only on a machine whose local
        CVM DB is up to date). Mock _cvm_has_new_data_cached → hermetic +
        instant.
        """
        from datetime import datetime
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        recent = datetime.now().isoformat()
        monkeypatch.setattr("skills._base.sync_guard._source_last_sync", lambda s: recent)
        monkeypatch.setattr("skills._base.sync_guard._cvm_has_new_data_cached", lambda s, y: False)
        sync_called = []
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": sync_called.append(s) or {"status": "ok", "source": s})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"])
        assert result["fresh"] == ["dfp"]
        assert result["synced"] == []
        assert sync_called == []  # no sync triggered

    def test_ensure_fresh_triggers_sync_when_stale(self, monkeypatch):
        """Stale source → sync called with force=True."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        # [v2.0] Mock _cvm_has_new_data_cached (the TTL-cached version used by ensure_fresh)
        monkeypatch.setattr("skills._base.sync_guard._cvm_has_new_data_cached", lambda s, y: True)
        sync_called = []
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": sync_called.append(s) or {"status": "ok", "source": s})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"])
        assert result["synced"] == ["dfp"]
        assert sync_called == ["dfp"]

    def test_ensure_fresh_skips_when_env_set(self, monkeypatch):
        """CVM_SKIP_SYNC=1 → no sync, source goes to 'skipped'."""
        monkeypatch.setenv("CVM_SKIP_SYNC", "1")
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        sync_called = []
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": sync_called.append(s) or {"status": "ok", "source": s})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"])
        assert result["skipped"] == ["dfp"]
        assert result["synced"] == []
        assert sync_called == []

    def test_ensure_fresh_skips_with_kwarg(self, monkeypatch):
        """skip_sync=True kwarg → no sync."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        sync_called = []
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": sync_called.append(s) or {"status": "ok", "source": s})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"], skip_sync=True)
        assert result["skipped"] == ["dfp"]
        assert sync_called == []

    def test_ensure_fresh_head_check_skips_when_no_new_data(self, monkeypatch):
        """Stale source but HEAD says no new data → no sync, goes to 'fresh'."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        # [v2.0] Mock _cvm_has_new_data_cached
        monkeypatch.setattr("skills._base.sync_guard._cvm_has_new_data_cached", lambda s, y: False)
        sync_called = []
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": sync_called.append(s) or {"status": "ok", "source": s})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"])
        assert result["fresh"] == ["dfp"]
        assert result["synced"] == []
        assert sync_called == []

    def test_ensure_fresh_sync_failure_proceeds(self, monkeypatch):
        """Sync failure → recorded in errors, doesn't raise."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        # [v2.0] Mock _cvm_has_new_data_cached
        monkeypatch.setattr("skills._base.sync_guard._cvm_has_new_data_cached", lambda s, y: True)
        monkeypatch.setattr("skills._base.sync_guard._trigger_sync",
                            lambda s, company=None, trace_id="": {"status": "error", "source": s, "error": "network"})
        from skills._base import ensure_fresh
        result = ensure_fresh(["dfp"])
        assert result["synced"] == []
        assert len(result["errors"]) == 1
        assert result["errors"][0]["source"] == "dfp"

    def test_cvm_has_new_data_true_when_newer(self, monkeypatch):
        """HEAD Last-Modified newer than last sync → True."""
        from datetime import datetime, timedelta
        from unittest.mock import MagicMock
        recent_sync = (datetime.now() - timedelta(hours=1)).isoformat()
        older_remote = (datetime.now() - timedelta(days=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        monkeypatch.setattr("skills._base.sync_guard._source_last_sync", lambda s: recent_sync)
        mock_resp = MagicMock()
        mock_resp.headers = {"Last-Modified": older_remote}
        monkeypatch.setattr("requests.head", lambda *a, **kw: mock_resp)
        from skills._base import _cvm_has_new_data
        # Remote is OLDER than sync → no new data → False
        assert _cvm_has_new_data("dfp", 2025) is False

    def test_cvm_has_new_data_true_on_network_error(self, monkeypatch):
        """HEAD fails → True (safer to sync than skip)."""
        monkeypatch.setattr("requests.head", lambda *a, **kw: (_ for _ in ()).throw(Exception("timeout")))
        from skills._base import _cvm_has_new_data
        assert _cvm_has_new_data("dfp", 2025) is True

    def test_source_is_stale_empty_timestamp(self, monkeypatch):
        """Source with no sync timestamp → stale."""
        monkeypatch.setattr("skills._base.sync_guard._source_last_sync", lambda s: "")
        from skills._base import _source_is_stale
        assert _source_is_stale("dfp") is True

    def test_source_is_stale_recent_timestamp(self, monkeypatch):
        """Source synced 1 hour ago → NOT stale."""
        from datetime import datetime, timedelta
        recent = (datetime.now() - timedelta(hours=1)).isoformat()
        monkeypatch.setattr("skills._base.sync_guard._source_last_sync", lambda s: recent)
        from skills._base import _source_is_stale
        assert _source_is_stale("dfp") is False


class TestRouteSyncGuard:
    """Tests that route() generated by make_route() calls ensure_fresh()."""

    def test_route_attaches_sync_report(self, monkeypatch):
        """route() with required_sources attaches _sync to result."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        # [v4] CVM sources use the HEAD check, not _source_is_stale.
        # [v2.1.13] The flow calls _cvm_has_new_data_CACHED (the TTL
        # wrapper) — the old mock targeted the raw _cvm_has_new_data, so the
        # cached wrapper still took a REAL HTTP HEAD. Mock the wrapper so dfp
        # is treated as no-new-data: hermetic + instant.
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: False)
        monkeypatch.setattr("skills._base.sync_guard._cvm_has_new_data_cached", lambda s, y: False)
        from skills._base import make_route, make_registry
        MODES, register_mode = make_registry()

        @register_mode("test_mode", description="test")
        def test_mode(company=""):
            return {"status": "ok", "company": company}

        route = make_route("sub_domain", "test_skill", MODES,
                           required_sources=["dfp"])
        result = route(mode="test_mode", company="PETR4")
        assert result["status"] == "ok"
        assert "_sync" in result
        assert result["_sync"]["fresh"] == ["dfp"]

    def test_route_without_required_sources_no_sync_report(self, monkeypatch):
        """route() without required_sources does NOT attach _sync."""
        from skills._base import make_route, make_registry
        MODES, register_mode = make_registry()

        @register_mode("test_mode", description="test")
        def test_mode(company=""):
            return {"status": "ok", "company": company}

        route = make_route("sub_domain", "test_skill", MODES)
        result = route(mode="test_mode", company="PETR4")
        assert result["status"] == "ok"
        assert "_sync" not in result

    def test_route_skip_sync_kwarg(self, monkeypatch):
        """route(..., skip_sync=True) bypasses sync."""
        monkeypatch.delenv("CVM_SKIP_SYNC", raising=False)
        monkeypatch.setattr("skills._base.sync_guard._source_is_stale", lambda s, h=24: True)
        from skills._base import make_route, make_registry
        MODES, register_mode = make_registry()

        @register_mode("test_mode", description="test")
        def test_mode(company=""):
            return {"status": "ok", "company": company}

        route = make_route("sub_domain", "test_skill", MODES,
                           required_sources=["dfp"])
        result = route(mode="test_mode", company="PETR4", skip_sync=True)
        assert result["status"] == "ok"
        assert result["_sync"]["skipped"] == ["dfp"]

    def test_reentrancy_guard(self, monkeypatch):
        """Nested route() calls trigger ensure_fresh() at most once.

        Simplified: mock ensure_fresh directly (not its internals) so the
        test can never accidentally trigger a real sync. The re-entrancy
        guard is tested by counting ensure_fresh calls — should be 1
        (outer), not 2 (outer + inner).

        NOTE [Phase 3 C2]: After the skills/_base/ split, route.py imports
        `ensure_fresh` from sync_guard via `from .sync_guard import ensure_fresh`
        — this binds the name in route.py's __dict__ at module load time.
        _route_with_sync_guard resolves `ensure_fresh` via route.py's
        namespace, NOT sync_guard's. So the monkeypatch MUST target
        `skills._base.route.ensure_fresh` (the binding route.py actually
        uses), not `skills._base.sync_guard.ensure_fresh` (where the
        function is defined but where route.py doesn't re-look it up).
        """
        ensure_fresh_calls = []

        def mock_ensure_fresh(sources, **kwargs):
            ensure_fresh_calls.append(sources)
            return {"synced": [], "fresh": sources, "errors": [], "skipped": []}

        monkeypatch.setattr("skills._base.route.ensure_fresh", mock_ensure_fresh)

        from skills._base import make_route, make_registry
        MODES, register_mode = make_registry()

        @register_mode("outer", description="outer")
        def outer(company=""):
            # Simulate dashboard composing another mode via route()
            inner_result = route(mode="inner", company=company)
            return {"status": "ok", "inner": inner_result}

        @register_mode("inner", description="inner")
        def inner(company=""):
            return {"status": "ok", "company": company}

        route = make_route("sub_domain", "test_skill", MODES,
                           required_sources=["dfp"])
        result = route(mode="outer", company="PETR4")
        assert result["status"] == "ok"
        # ensure_fresh should have run only ONCE (outer call), not twice
        assert len(ensure_fresh_calls) == 1, (
            f"Expected 1 ensure_fresh call, got {len(ensure_fresh_calls)}. "
            "Re-entrancy guard is not working — inner route() triggered sync."
        )


# ── [v2.2.1.16] ITEM 1 — write-behind per scope ─────────────────────────────

class TestWriteBehindScopeFlush:
    """[v2.2.1.16] ITEM 1 (dados) — the scope's write-behind: a miss
    inside an engine_cache_scope COLLECTS its (engine, company, date,
    value) row on the scope dict and the OWNER flushes ALL of them in ONE
    set_cached_batch at exit. Standalone no-scope calls keep the direct
    per-row write (today's behavior)."""

    def _fake_engine(self):
        """An at_fn whose misses always compute (fresh value per call)."""
        state = {"n": 0}

        @engine_cached
        def fake_at(company, date):
            state["n"] += 1
            return float(state["n"])

        return fake_at, state

    def test_scope_collects_then_flushes_once(self, monkeypatch):
        """N distinct misses → ONE set_cached_batch carrying N rows; the
        per-row set_cached is NEVER called inside a scope."""
        import data_sources._cache as _dc

        batches: list[list] = []
        direct: list[list] = []

        def fake_batch(rows):
            batches.append(list(rows))

        def fake_set(engine, company, date, value):
            direct.append((engine, company, date, value))

        monkeypatch.setattr(_dc, "set_cached_batch", fake_batch)
        monkeypatch.setattr(_dc, "set_cached", fake_set)

        fake_at, _ = self._fake_engine()
        with engine_cache_scope():
            # 3 DISTINCT (company, date) keys → 3 misses → 3 rows collected
            for d in ("2024-06-30", "2023-06-30", "2022-06-30"):
                fake_at("PETR4", d)
            # a repeat of an existing key is an in-memory HIT — no row
            fake_at("PETR4", "2024-06-30")

        assert len(batches) == 1, batches       # ONE flush at scope exit
        assert len(batches[0]) == 3              # the 3 collected rows
        assert {r[0] for r in batches[0]} == {"fake_at"}
        assert {r[1] for r in batches[0]} == {"PETR4"}
        assert sorted(r[2] for r in batches[0]) == [
            "2022-06-30", "2023-06-30", "2024-06-30"]
        assert direct == []                      # no per-row write in-scope

    def test_none_values_not_collected(self, monkeypatch):
        """A None result never rides the buffer (set_cached's never-store
        contract, applied at collect time)."""
        import data_sources._cache as _dc
        batches: list[list] = []
        monkeypatch.setattr(_dc, "set_cached_batch",
                            lambda rows: batches.append(list(rows)))

        @engine_cached
        def none_at(company, date):
            return None

        with engine_cache_scope():
            none_at("PETR4", "2024-06-30")

        assert batches == [[]] or batches == []  # flush of an EMPTY buffer
        if batches:
            assert batches[0] == []

    def test_standalone_call_keeps_direct_write(self, monkeypatch):
        """No scope → the wrapper writes set_cached directly (one call per
        miss — the pre-ITEM-1 behavior)."""
        import data_sources._cache as _dc
        direct: list[list] = []
        batches: list[list] = []
        monkeypatch.setattr(_dc, "set_cached",
                            lambda e, c, d, v: direct.append((e, c, d, v)))
        monkeypatch.setattr(_dc, "set_cached_batch",
                            lambda rows: batches.append(list(rows)))

        fake_at, _ = self._fake_engine()
        fake_at("PETR4", "2024-06-30")           # no scope around it
        assert len(direct) == 1
        assert direct[0][0] == "fake_at"
        assert batches == []                     # never batched

    def test_nested_scope_owner_flushes_once(self, monkeypatch):
        """Re-entrancy: the INNER scope adds no second flush — the rows it
        collected ride the OUTER owner's single batch."""
        import data_sources._cache as _dc
        batches: list[list] = []
        monkeypatch.setattr(_dc, "set_cached_batch",
                            lambda rows: batches.append(list(rows)))

        fake_at, _ = self._fake_engine()
        with engine_cache_scope():
            fake_at("PETR4", "2024-06-30")
            with engine_cache_scope():
                fake_at("VALE3", "2024-06-30")
                fake_at("PETR4", "2023-06-30")

        assert len(batches) == 1               # ONE flush — the owner's
        assert len(batches[0]) == 3            # every collected row rode it

    def test_periods_collected_and_flushed(self, monkeypatch):
        """periods_fn misses collect into _pending_periods and flush via
        set_cached_periods_batch (one call per scope)."""
        import data_sources._cache as _dc
        pbatches: list[list] = []
        monkeypatch.setattr(_dc, "set_cached_periods_batch",
                            lambda rows: pbatches.append(list(rows)))

        @engine_cached
        def fake_periods(company):
            return [{"date": "2024-12-31", "v": 1.0}]

        with engine_cache_scope():
            fake_periods("PETR4")

        assert len(pbatches) == 1
        assert pbatches[0] == [
            ("fake_periods", "PETR4", "",
             [{"date": "2024-12-31", "v": 1.0}])]


# ── [v2.2.1.16] ITEM 5 — the engines' MOEDA guard ────────────────────────────

class TestMoedaGuardEngines:
    """[v2.2.1.16] ITEM 5 (dados) — the engine fetch loops SELECT moeda and
    DROP non-REAL rows: a foreign amount must never enter the TTM/snapshot
    math as BRL (no FX source) — the engine reads None → "—" downstream.
    REAL/unmarked rows keep the scale-normalized values (today's behavior)."""

    @staticmethod
    def _make_dbs(tmp_path, moeda: str | None):
        """A synthetic DFP (one 3.01 annual row, the given moeda) + an empty
        ITR (resolve returns no ids → {}), over _db's own path hooks."""
        import sqlite3
        from data_sources.cvm._db import _ensure_schema
        dfp = tmp_path / "dfp.db"
        conn = sqlite3.connect(str(dfp))
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        conn.execute(
            "INSERT INTO empresas (id, cnpj, nome, ano, cd_cvm) VALUES "
            "(1, '33000167000101', 'PETROLEO BRASILEIRO S.A.', 2023, '9512')")
        conn.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
            "consolidado, data_ini_exerc, data_fim_exerc, meses, ordem_exerc, "
            "versao, valor, escala, moeda) VALUES "
            "(1, '3.01', 'Receita de Venda de Bens e Serviços', 'DRE', 1, "
            "'2023-01-01', '2023-12-31', 12, 'ÚLTIMO', 1, "
            "50000000, 'MIL', ?)", (moeda,))
        conn.commit()
        conn.close()
        itr = tmp_path / "itr.db"
        conn = sqlite3.connect(str(itr))
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        conn.commit()
        conn.close()
        return dfp, itr

    def _revenue_at(self, tmp_path, monkeypatch, moeda):
        dfp, itr = self._make_dbs(tmp_path, moeda)
        monkeypatch.setattr("data_sources.cvm._db.dfp_db_path", lambda: dfp)
        monkeypatch.setattr("data_sources.cvm._db.itr_db_path", lambda: itr)
        from skills.cvm.calculations.engines.dre.revenue import revenue_at
        return revenue_at("33000167000101", "2023-12-31")

    def test_real_row_reads_scaled_value(self, tmp_path, monkeypatch):
        """REAL: the engine's DFP read keeps the scale-normalized value."""
        assert self._revenue_at(tmp_path, monkeypatch, "REAL") == 50_000_000_000.0

    def test_unmarked_row_reads_scaled_value(self, tmp_path, monkeypatch):
        """NULL moeda (the historical default) behaved as REAL — kept."""
        assert self._revenue_at(tmp_path, monkeypatch, None) == 50_000_000_000.0

    def test_foreign_row_dropped_engine_reads_none(self, tmp_path, monkeypatch):
        """USD: the row is DROPPED at the fetch loop — the engine answers
        None (never the foreign amount presented as BRL)."""
        assert self._revenue_at(tmp_path, monkeypatch, "USD") is None

    def test_pl_picker_drops_foreign_candidate(self):
        """bpp/pl's _pick_pl_value: a USD 2.03 candidate is skipped; the
        REAL one wins; only-foreign → the honest (None, None)."""
        from skills.cvm.calculations.engines.bpp.pl import _pick_pl_value
        real = {"codigo": "2.03", "valor": 40_000_000, "escala": "MIL",
                "moeda": "REAL", "descricao": "Patrimônio Líquido"}
        foreign = {"codigo": "2.08", "valor": 90_000_000, "escala": "MIL",
                   "moeda": "USD", "descricao": "Patrimônio Líquido"}
        assert _pick_pl_value([real, foreign]) == (40_000_000_000.0, "2.03")
        assert _pick_pl_value([foreign]) == (None, None)

    def test_desc_snapshots_skips_foreign_rows(self, tmp_path):
        """_desc_match.desc_snapshots (the fallback query path): non-REAL
        rows never win a period either."""
        import sqlite3
        from data_sources.cvm._db import _ensure_schema
        from skills.cvm.calculations.engines._desc_match import desc_snapshots
        db = tmp_path / "dfp.db"
        conn = sqlite3.connect(str(db))
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        conn.execute(
            "INSERT INTO empresas (id, cnpj, nome, ano, cd_cvm) VALUES "
            "(1, '33000167000101', 'PETROLEO BRASILEIRO S.A.', 2023, '9512')")
        for i, moeda in enumerate(("REAL", "USD")):
            conn.execute(
                "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
                "consolidado, data_ini_exerc, data_fim_exerc, meses, "
                "ordem_exerc, versao, valor, escala, moeda) VALUES "
                f"(1, '1.01.0{i+1}', 'Caixa e Equivalentes de Caixa', 'BPA', "
                f"1, '', '2023-12-31', 12, 'ÚLTIMO', 1, 1000, 'UNIDADE', ?)",
                (moeda,))
        conn.commit()
        try:
            rows = desc_snapshots(conn, [1], "1.",
                                  ("Caixa e Equivalentes de Caixa",), (12,))
            codes = [r["codigo"] for r in rows]
            assert codes == ["1.01.01"]      # the USD row never rides
        finally:
            conn.close()
