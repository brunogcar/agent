"""tests/webui/test_v22010_round.py — [v2.2.0.10] THE REVIEW-FIXES
ROUND (backend): the root-isolation SWEEP + the SGS hardening + the
20-year window (part 1 of the macro round).

  ROOT      every process-wide cache whose payload derives from data
            under the resolved root now carries the root in its key
            (the v2.2.0.9 contract, extended): _SPLIT_FACTOR_CACHE
            (proventos), _INSTRUMENT_CACHE (b3/cotahist — a LOCAL
            _data_root_key twin, the data_sources layer), _HEADER_MEMO
            + _HEADER_INFLIGHT (company — the inflight identity is
            (root, ticker) too, so one root's build never satisfies
            another root's waiter), _px_cache/_cdi_cache/_darf_cache
            (perf), _class_memo (IR) and _events_memo (the skills
            dividends engine — helper LOCAL, never a webui import).
  PORTFOLIO the meta-backfill once-flag is PATH-SCOPED now
            (_meta_backfill_done_for): a root switch that swaps the
            loaded path re-arms the new root's own one-shot walk.
  SETTINGS  an explicit JSON null for page-grids row/col maps to the
            −1 never-placed sentinel (int(None) used to drop the whole
            entry).
  TICKERS   never-raise completed (corrupt DB → structured payloads,
            never a 500), the four category panes share ONE snapshot
            read per (root, TTL), a DEGRADED snapshot is never
            memoized, the root is pinned across the build (TOCTOU),
            and a NULL volume formats as "—".
  SGS       the cache-hit generation fence (a reset landing between
            the capture and the lock can't serve the stale hit),
            NaN/inf values read as missing, @odata.nextLink pages are
            followed (capped, degrading), the {"d":{"results": [...]}}
            legacy wrapper is a valid rows payload, a renamed-fields
            search answers formato inesperado (never a silent count 0),
            the default window is 20 YEARS and sync_all backfills a
            DB whose earliest observation is younger than that window.
  REV=      every lock-free _snapshot() walker passes snap["rev"] into
            _replay_for (a mutation between snapshot and replay can
            neither serve nor publish a stale walk under the new
            revision).

Run:  python3 -m pytest tests/webui/test_v22010_round.py -v
"""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


# ── the root-isolation sweep (behavioral: two roots, no cross hit) ─────────

class TestV22010RootIsolationSweep:
    """Every root-keyed cache this round touched: a different resolved
    root is a different KEY (the v2209 _events_cache convention — seed
    under root A, resolve root B, assert the miss)."""

    def _roots(self, monkeypatch, tmp_path):
        """Resolve roots A and B through the ONE catalog chain (the
        monkeypatched resolver also redirects every DB read under it,
        so the walks below stay hermetic)."""
        from data_sources._base import catalog
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (root_a, "t"))
        return str(root_a), str(root_b), catalog

    def test_split_factor_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.proventos as prov
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        # seed root A's chain directly (the v2209 seeding convention)
        prov._SPLIT_FACTOR_CACHE.clear()
        prov._SPLIT_FACTOR_CACHE[(root_a, "PETR4")] = [("2008-06-02", 2.0)]
        # root B resolves → its OWN key, never root A's chain
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        chain_b = prov._split_factor_chain("PETR4")
        assert chain_b == []                      # no cross-root hit
        assert prov._SPLIT_FACTOR_CACHE[(root_a, "PETR4")] == \
            [("2008-06-02", 2.0)]                 # A's entry survives
        assert (root_b, "PETR4") in prov._SPLIT_FACTOR_CACHE
        prov._SPLIT_FACTOR_CACHE.clear()

    def test_instrument_cache_is_root_keyed(self, tmp_path, monkeypatch):
        from data_sources.b3.cotahist import query_engine as qe
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        qe._INSTRUMENT_CACHE.clear()
        qe._INSTRUMENT_CACHE[(root_a, "HGBS11")] = \
            {"bdi": 12, "kind": "FII", "is_unit": False}
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        # root B has no cotahist (tmp) → the honest UNKNOWN class, never
        # root A's cached FII verdict
        assert qe.instrument_class("HGBS11") == \
            {"bdi": None, "kind": None, "is_unit": False}
        assert qe._INSTRUMENT_CACHE[(root_a, "HGBS11")]["kind"] == "FII"
        qe._INSTRUMENT_CACHE.clear()

    def test_header_memo_and_inflight_are_root_keyed(self, tmp_path,
                                                     monkeypatch):
        import webui.services.company as comp
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        comp._HEADER_MEMO.clear()
        comp._HEADER_INFLIGHT.clear()
        builds: list[str] = []
        monkeypatch.setattr(
            comp, "build_company_header",
            lambda tk: builds.append(tk) or {"ticker": tk})
        # root A builds once; the waiter under root A rides the memo
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert builds == ["PETR4"]
        assert (root_a, "PETR4") in comp._HEADER_MEMO
        # root B is a MISS — its own build, never root A's cached header
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert builds == ["PETR4", "PETR4"]
        assert (root_b, "PETR4") in comp._HEADER_MEMO
        comp._HEADER_MEMO.clear()
        comp._HEADER_INFLIGHT.clear()

    def test_px_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        import skills.cvm.calculations.engines.price as price_mod
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._px_cache.clear()
        closes = {"v": 10.0}

        def _fake_series(tk, d_from, d_to):
            return [{"date": "2026-01-05", "close": closes["v"]}]

        monkeypatch.setattr(price_mod, "price_series", _fake_series)
        _, got_a = pp._price_map("PETR4", "2026-01-01", "2026-01-31")
        assert got_a == [10.0]
        assert (root_a, "PETR4", "2026-01-01", "2026-01-31") in pp._px_cache
        # root B: a fresh read (the fake now answers 20.0) — never root
        # A's cached 10.0
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        closes["v"] = 20.0
        _, got_b = pp._price_map("PETR4", "2026-01-01", "2026-01-31")
        assert got_b == [20.0]
        assert (root_b, "PETR4", "2026-01-01", "2026-01-31") in pp._px_cache
        pp._px_cache.clear()

    def test_cdi_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        import data_sources.bcb.sgs.query_engine as sgs_qe
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._cdi_cache.clear()

        def _fake_series(code, start="", end=""):
            return {"status": "ok", "observations": [
                {"ref_date": "2026-01-05", "value": 0.05}]}

        monkeypatch.setattr(sgs_qe, "series", _fake_series)
        pp._cdi_daily("2026-01-01", "2026-01-31")
        assert (root_a, "2026-01-01", "2026-01-31") in pp._cdi_cache
        # root B is a different key — the A entry never serves it
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert (root_b, "2026-01-01", "2026-01-31") not in pp._cdi_cache
        pp._cdi_daily("2026-01-01", "2026-01-31")
        assert (root_b, "2026-01-01", "2026-01-31") in pp._cdi_cache
        assert len(pp._cdi_cache) == 2
        pp._cdi_cache.clear()

    def test_darf_cache_nests_by_root(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._darf_cache.clear()
        sentinel = [{"month": "2026-01", "value": 123.45}]
        pp._darf_cache[root_a] = {"when": time.monotonic(),
                                   "rows": sentinel}
        # root A's window answers the sentinel (the TTL hit)
        assert pp._open_darf_events() is sentinel
        # root B never reads root A's agenda
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        rows_b = pp._open_darf_events()
        assert rows_b is not sentinel
        assert pp._darf_cache[root_a]["rows"] is sentinel
        pp._darf_cache.clear()

    def test_class_memo_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.ir_helper as irh
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        irh._class_memo.clear()
        irh._class_memo[(root_a, "HGBS11")] = "FII"
        # root B's key is a MISS — root A's verdict stays scoped
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert (root_b, "HGBS11") not in irh._class_memo
        assert irh._class_memo[(root_a, "HGBS11")] == "FII"
        irh._class_memo.clear()

    def test_events_memo_is_root_keyed(self, tmp_path, monkeypatch):
        import skills.cvm.calculations.engines.dividends as diveng
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        diveng._events_memo.clear()
        seeded = [{"src": "b3", "type_key": "div", "rate": 1.0,
                   "date": "2026-01-05", "pay": "", "raw": {}}]
        diveng._events_memo[(root_a, "PETR4")] = (time.monotonic(), seeded)
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        # root B has no b3/ddm DBs (tmp) → the honest EMPTY merge, never
        # root A's seeded events
        assert diveng._merged_events("PETR4") == []
        assert (root_a, "PETR4") in diveng._events_memo
        assert (root_b, "PETR4") in diveng._events_memo
        diveng._events_memo.clear()

    def test_the_local_helpers_shape(self):
        """The data_sources + skills twins are LOCAL (never a webui
        import — the layer boundary) and follow the canonical
        try/except shape."""
        for rel in ("data_sources/b3/cotahist/query_engine.py",
                    "skills/cvm/calculations/engines/dividends.py"):
            src = (REPO / rel).read_text(encoding="utf-8")
            assert "def _data_root_key() -> str:" in src, rel
            body = src.split("def _data_root_key() -> str:")[1]
            assert "from data_sources._base.catalog import " \
                   "resolve_data_root" in body, rel
            assert "from webui" not in body, rel


# ── settings: an explicit JSON null row/col ─────────────────────────────────

class TestV22010SettingsPgridsNulls:
    def test_an_explicit_null_row_col_keeps_the_entry(self):
        """int(None) used to raise TypeError and drop the WHOLE entry —
        a client shipping nulls lost its card; both now map to −1."""
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"carteira": [{"id": "a", "row": None, "col": None}]})
        assert ok is True
        assert out["carteira"][0]["id"] == "a"
        assert out["carteira"][0]["row"] == -1
        assert out["carteira"][0]["col"] == -1

    def test_a_missing_row_col_still_maps_to_never_placed(self):
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"painel": [{"id": "b"}]})
        assert ok is True
        assert out["painel"][0]["row"] == -1
        assert out["painel"][0]["col"] == -1

    def test_junk_coordinates_still_drop_individually(self):
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"carteira": [{"id": "a", "row": "x"},
                          {"id": "b", "row": 3, "col": 4}]})
        assert ok is True
        assert [e["id"] for e in out["carteira"]] == ["b"]


# ── the tickers service (fixes a–e) ─────────────────────────────────────────

def _v22010_snap(null_volume: bool = False) -> dict:
    """A minimal ok market snapshot: two natives (one with a NULL
    volume when asked — the fix e axis)."""
    def sym(tk, name, close, prev, trades, volume=1e6, bdi=2):
        return {"ticker": tk, "name": name, "bdi_code": bdi,
                "close": close, "prev_close": prev,
                "variation_pct": (close / prev - 1) * 100 if prev else None,
                "volume": None if (null_volume and tk == "VALE3")
                else volume,
                "trade_count": trades}
    return {"status": "ok", "session_date": "2026-11-24", "count": 3,
            "symbols": [
                sym("PETR4", "PETROBRAS", 40.87, 40.38, 88000),
                sym("VALE3", "VALE", 75.68, 75.10, 44000),
                sym("BOVA11", "ISHARES BOVA", 129.35, 127.80, 9000,
                    bdi=14),
            ]}


class TestV22010TickersService:
    def test_a_degraded_snapshot_is_never_memoized(self, monkeypatch):
        """Fix c — a missing/corrupt cotahist answers the error-cards
        pane but stores NOTHING: a sync that fixes the DB shows up on
        the very next request (never after a full 30s TTL)."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        calls = {"n": 0}

        def _degraded():
            calls["n"] += 1
            return {"status": "not_synced", "error": "no cotahist"}

        monkeypatch.setattr(tk, "_market_snapshot", _degraded)
        r1 = svc.section("acoes")
        r2 = svc.section("acoes")
        assert r1["status"] == "ok" and r2["status"] == "ok"
        assert all(c["error"] for c in r1["cards"])   # the error cards
        assert calls["n"] == 2            # EVERY call re-reads (no memo)
        assert svc._snap_memo == {}       # degraded → nothing stored
        assert svc._section_memo == {}

    def test_the_four_categories_share_one_snapshot_read(self, monkeypatch):
        """Fix b — the section memo is keyed (category, root), so 4
        categories used to mean 4 market_snapshot() walks per page
        load; the SHARED snapshot memo makes it ONE walk per (root,
        TTL window)."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        calls = {"n": 0}

        def _ok():
            calls["n"] += 1
            return _v22010_snap()

        monkeypatch.setattr(tk, "_market_snapshot", _ok)
        r_a = svc.section("acoes")
        r_b = svc.section("bdr")
        assert r_a["status"] == "ok" and r_b["status"] == "ok"
        assert calls["n"] == 1                 # ONE walk, two panes
        assert len(svc._snap_memo) == 1        # the shared entry
        # …and a repeat within the TTL rides the memos (no third walk)
        svc.section("etf")
        assert calls["n"] == 1

    def test_a_null_volume_formats_as_a_dash(self, monkeypatch):
        """Fix e — a NULL volume is a MISSING read, not R$ 0,00: the
        formatted string says "—", the RAW numeric stays 0.0 so the
        client's numeric sort still orders it last."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        monkeypatch.setattr(tk, "_market_snapshot",
                            lambda: _v22010_snap(null_volume=True))
        r = svc.section("acoes")
        rows = {row["ticker"]: row for row in r["listing"]["rows"]}
        assert rows["VALE3"]["volume_br"] == "—"
        assert rows["VALE3"]["volume"] == 0.0        # the sort stays numeric
        assert rows["PETR4"]["volume_br"].startswith("R$")
        # the volumes ranking card's extra text rides the same rule
        vol_card = next(c for c in r["cards"] if c["id"] == "volumes")
        extras = {row["ticker"]: row["extra"]["text"]
                  for row in vol_card["rows"]}
        if "VALE3" in extras:
            assert extras["VALE3"] == "—"

    def test_a_corrupt_db_degrades_search_and_filters(self, monkeypatch):
        """Fix a — an sqlite3.OperationalError (corrupt/partially
        replaced instruments.db) used to escape the FileNotFoundError
        guard and 500 the route; both surfaces now answer structured
        payloads. filters keeps "ok" (loadFilters throws on status !=
        ok); search answers the error shape runSearch renders."""
        import sqlite3
        import webui.services.tickers as tk

        def _corrupt(*a, **kw):
            raise sqlite3.OperationalError("database disk image is malformed")

        monkeypatch.setattr(tk, "_instruments_connect", _corrupt)
        svc = tk.TickersService()
        f = svc.filters()
        assert f["status"] == "ok"
        assert f["mkts"] == [] and f["ctgys"] == [] and f["sgmts"] == []
        assert "database disk image is malformed" in f["note"]
        s = svc.search(q="PETR")
        assert s["status"] == "error"
        assert "database disk image is malformed" in s["error"]
        assert s["rows"] == []

    def test_the_corrupt_db_never_500s_the_route(self, client, monkeypatch):
        """The route contract end-to-end: a corrupt instruments DB
        answers 200 JSON (the pane degrades), never an HTTP 500."""
        import sqlite3
        import webui.services.tickers as tk

        def _corrupt(*a, **kw):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(tk, "_instruments_connect", _corrupt)
        r1 = client.get("/api/webui/ticker/filters")
        r2 = client.get("/api/webui/ticker/search?q=PETR")
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"
        assert r2.status_code == 200
        assert r2.json()["status"] == "error"

    def test_a_root_switch_mid_build_never_memoizes(self, tmp_path,
                                                    monkeypatch):
        """Fix d — the TOCTOU pin: the root is captured once (the memo
        key) and re-verified after the build; a root that moved
        mid-walk is answered but never memoized (either memo)."""
        from data_sources._base import catalog
        import webui.services.tickers as tk
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (root_a, "t"))
        svc = tk.TickersService()

        def _walking_snapshot():
            # the walk itself switches the root mid-flight (the race
            # the pin exists for) and answers a healthy snapshot
            monkeypatch.setattr(
                catalog, "resolve_data_root", lambda: (root_b, "t"))
            return _v22010_snap()

        monkeypatch.setattr(tk, "_market_snapshot", _walking_snapshot)
        r = svc.section("acoes")
        assert r["status"] == "ok"           # answered anyway…
        assert svc._section_memo == {}       # …but never memoized
        assert svc._snap_memo == {}          # (either memo)

    def test_the_snapshot_memo_prunes_old_roots(self, monkeypatch):
        """Fix b's prune — past the root cap the OLDEST entries drop,
        so a long-lived process (or a test-heavy root churn) can never
        grow the memo unbounded."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        monkeypatch.setattr(tk, "_market_snapshot",
                            lambda: _v22010_snap())
        # each stored root is the CURRENT resolved root at its walk (the
        # fix d verify demands it — the pin is part of the contract)
        current = {"r": None}
        monkeypatch.setattr(tk, "_data_root_key", lambda: current["r"])
        for i in range(svc._SNAP_MEMO_MAX_ROOTS + 3):
            current["r"] = f"/roots/{i}"
            svc._shared_snapshot(f"/roots/{i}")
        assert len(svc._snap_memo) == svc._SNAP_MEMO_MAX_ROOTS
        assert "/roots/0" not in svc._snap_memo       # the oldest dropped
        assert f"/roots/{svc._SNAP_MEMO_MAX_ROOTS + 2}" in svc._snap_memo


# ── the SGS fetcher hardening ──────────────────────────────────────────────

class TestV22010Fetcher:
    """The fetcher's five review fixes (the OData test suite's own
    FakeHTTP harness — fully mocked HTTP, no network)."""

    @pytest.fixture(autouse=True)
    def _clean_transport(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_parse_value_nan_inf_are_missing(self):
        import data_sources.bcb.sgs.fetcher as f
        for bad in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            assert f._parse_value(bad) is None, bad
        # normal floats keep flowing (dot AND comma shapes)
        assert f._parse_value("14.00") == 14.0
        assert f._parse_value("14,00") == 14.0
        assert f._parse_value(0.06) == 0.06
        assert f._parse_value("") is None
        assert f._parse_value(None) is None

    def test_the_d_results_wrapper_is_a_rows_payload(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        # the pure shape probe first…
        payload = {"d": {"results": [
            {"data": "2026-01-01", "valor": 0.05},
            {"data": "2026-01-02", "valor": 0.06}]}}
        assert f._extract_rows(payload) == payload["d"]["results"]
        # …then the whole walk: legacy OData v2 serves fine in a fetch
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([payload]))
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok"
        assert [o["value"] for o in r["observations"]] == [0.05, 0.06]

    def test_nextlink_pages_are_followed(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        _gate_open(monkeypatch, True)
        page1 = {"value": [{"data": "2026-01-01", "valor": 0.05}],
                 "@odata.nextLink": "https://sgs/page2"}
        page2 = {"value": [{"data": "2026-01-02", "valor": 0.06}],
                 "@odata.nextLink": "https://sgs/page3"}
        page3 = {"value": [{"data": "2026-01-03", "valor": 0.07}]}
        fake = FakeHTTP([page1, page2, page3])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["count"] == 3
        assert [o["ref_date"] for o in r["observations"]] == [
            "2026-01-01", "2026-01-02", "2026-01-03"]
        # the pages rode the SAME transport/session (plain GETs on the
        # absolute links)
        assert [c[0] for c in fake.calls][1:] == \
            ["https://sgs/page2", "https://sgs/page3"]

    def test_a_nextlink_failure_degrades_to_what_was_collected(
            self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, FakeResp, _gate_open)
        _gate_open(monkeypatch, True)
        page1 = {"value": [{"data": "2026-01-01", "valor": 0.05}],
                 "@odata.nextLink": "https://sgs/page2"}

        def _broken_get(url, *a, **kw):
            if "page2" in url:
                return FakeResp(None, 500)   # the page-2 hop dies
            return FakeResp(page1)

        monkeypatch.setattr(f.httpx, "get", _broken_get)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["count"] == 1   # page 1 only
        assert r["observations"][0]["ref_date"] == "2026-01-01"

    def test_the_cache_hit_generation_fence(self, monkeypatch):
        """A reset landing between the generation capture and the
        _cache_lock can no longer serve the pre-reset cached answer —
        the hit re-checks the fence and refetches."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS, _gate_open)
        _gate_open(monkeypatch, False)             # legacy transport
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([LEGACY_ROWS]))
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")  # prime
        # emulate the race: the fetch captures gen G, THEN a reset bumps
        # the generation (its clear_cache half still waiting on the
        # lock — the cache entry is still there for the hit to find)
        cur = f._generation_now()

        def _racing_generation():
            with f._transport_lock:
                f._transport_state["generation"] += 1
            return cur

        monkeypatch.setattr(f, "_generation_now", _racing_generation)
        fake = FakeHTTP([LEGACY_ROWS])              # the refetch
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok"
        assert len(fake.calls) == 1       # the stale hit was NOT served

    def test_renamed_search_fields_answer_formato_inesperado(
            self, monkeypatch):
        """Rows that carry NONE of the code+name vocabulary are a
        RENAME, not an empty catalog — the silent {"count": 0} answer
        is the data-loss bug this fixes."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        _gate_open(monkeypatch, True)
        payload = {"value": [{"codigoSerie": 11, "nomeSerie": "Selic"}]}
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([payload]))
        r = f.search_remote("Selic")
        assert r["status"] == "error"
        assert "Formato OData inesperado" in r["error"]
        assert "codigoSerie" in r["error"] and "nomeSerie" in r["error"]

    def test_the_default_window_is_20_years(self, monkeypatch):
        """The macro round's window — an empty start now fetches from
        today−20y (was 5y)."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS, _gate_open)
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([LEGACY_ROWS] * 4)   # a wide window → chunks
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11)               # start="" end=""
        assert r["status"] == "ok"
        floor = (datetime.now() - timedelta(days=20 * 365)
                 ).strftime("%Y-%m-%d")
        # the legacy transport speaks DD/MM/YYYY window params — the
        # first chunk's window starts at the 20y floor
        url, params = fake.calls[0]
        assert "api.bcb.gov.br" in url
        assert params["dataInicial"] == \
            datetime.strptime(floor, "%Y-%m-%d").strftime("%d/%m/%Y")
        # a 20y window rides the ~9.86y chunk splitter (3 chunks)
        assert len(fake.calls) == 3


# ── the sync engine's 20-year backfill ─────────────────────────────────────

class TestV22010SyncBackfill:
    def test_a_recent_db_backfills_to_20y(self, tmp_path, monkeypatch,
                                          caplog):
        """A DB whose earliest observation is YOUNGER than the 20y
        window triggers the one-time backfill: the series' fetch start
        moves back to today−20y (incremental + backfill in ONE fetch,
        absorbed by the same idempotent write pass). An OLDER series
        keeps its plain incremental start."""
        import data_sources.bcb.sgs.sync_engine as se
        db = tmp_path / "sgs.db"

        def _connect(read_only=True):
            c = sqlite3.connect(str(db))
            c.row_factory = sqlite3.Row
            return c

        # build the DB with the REAL schema helper, then seed:
        # 11 → earliest 2024 (recent → backfill), 433 → earliest 2006
        c = _connect(read_only=False)
        se.ensure_schema(c)
        c.executemany(
            "INSERT INTO series_observations "
            "(series_code, ref_date, value, synced_at) VALUES (?,?,?,?)",
            [(11, "2024-06-01", 10.5, "t"),
             (11, "2026-06-01", 10.9, "t"),
             (433, "2006-01-15", 0.4, "t"),
             (433, "2026-06-01", 0.3, "t")])
        c.commit()
        c.close()
        monkeypatch.setattr(se, "connect", _connect)

        starts: dict[int, str] = {}

        def _fake_fetch(code, start="", end="", force=False):
            starts[code] = start
            return {"status": "ok", "code": code, "observations": [
                {"ref_date": "2026-06-02", "value": 1.0}]}

        monkeypatch.setattr(se, "fetch_series", _fake_fetch)
        with caplog.at_level(logging.INFO, logger="bcb.sgs"):
            res = se.sync_all(force=False)
        assert res["status"] == "ok"
        floor = (datetime.now(timezone.utc) - timedelta(days=20 * 365)
                 ).strftime("%Y-%m-%d")
        # the recent series fetched from the 20y floor…
        assert starts[11] == floor
        assert any("Series 11: backfilling to 20y" in rec.message
                   for rec in caplog.records)
        # …the older-than-20y series kept its plain incremental start
        assert starts[433] == "2026-06-01"
        # a series with NO rows at all still starts empty (full fetch)
        assert starts.get(12, "") == ""

    def test_the_backfill_never_fails_the_sync(self, tmp_path, monkeypatch):
        """A MIN-read blow-up on one series keeps that series' plain
        incremental start — the backfill is an enhancement, never a
        failure mode."""
        import data_sources.bcb.sgs.sync_engine as se
        db = tmp_path / "sgs.db"

        def _connect(read_only=True):
            c = sqlite3.connect(str(db))
            c.row_factory = sqlite3.Row
            return c

        c = _connect(read_only=False)
        se.ensure_schema(c)
        c.execute(
            "INSERT INTO series_observations "
            "(series_code, ref_date, value, synced_at) VALUES (?,?,?,?)",
            (11, "2024-06-01", 10.5, "t"))
        c.commit()
        c.close()
        monkeypatch.setattr(se, "connect", _connect)

        def _boom(conn, code):
            raise RuntimeError("MIN read blew up")

        monkeypatch.setattr(se, "_get_earliest_ref_date", _boom)
        starts: dict[int, str] = {}

        def _fake_fetch(code, start="", end="", force=False):
            starts[code] = start
            return {"status": "ok", "code": code, "observations": []}

        monkeypatch.setattr(se, "fetch_series", _fake_fetch)
        res = se.sync_all(force=False)
        assert res["status"] == "ok"
        assert starts[11] == "2024-06-01"   # the plain incremental start


# ── the portfolio meta-backfill re-arm ─────────────────────────────────────

class TestV22010MetaBackfillRearm:
    def test_a_path_switch_rearms_the_backfill(self, tmp_path, monkeypatch):
        """The once-flag is PATH-SCOPED: after the walk completed under
        root A, a _maybe_reload() that swaps the loaded path (the root
        switch) re-arms the one-shot for root B's own book."""
        from core.config import cfg
        import webui.services.portfolio as pfmod
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        root_a.mkdir(parents=True, exist_ok=True)
        root_b.mkdir(parents=True, exist_ok=True)
        monkeypatch.delenv("WEBUI_DATA_ROOT", raising=False)
        monkeypatch.setattr(cfg, "memory_root", str(root_a), raising=False)

        svc = pfmod.PortfolioService()
        calls: list[str] = []
        monkeypatch.setattr(
            svc, "_spawn_meta_refresh",
            lambda tk, origin_path=None: calls.append(tk))
        svc._store["tickers"] = {"ZZZZ4": {"name": "", "sector": "",
                                           "updated_at": ""}}
        svc._save()                       # webui_portfolio.json under A
        svc._snapshot()                   # the walk fires under root A
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not calls:
            time.sleep(0.02)
        assert calls == ["ZZZZ4"]
        assert svc._meta_backfill_done_for == str(pfmod._portfolio_path())

        # ── the root switch: root B's OWN file loads ──
        monkeypatch.setattr(cfg, "memory_root", str(root_b), raising=False)
        svc_b = pfmod.PortfolioService()
        svc_b._store["tickers"] = {"YYYY4": {"name": "", "sector": "",
                                             "updated_at": ""}}
        svc_b._save()                     # webui_portfolio.json under B
        calls.clear()
        svc._maybe_reload()               # the identity swap loads path B
        assert svc._meta_backfill_done_for is None     # RE-ARMED
        svc._snapshot()                   # root B's own walk fires
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not calls:
            time.sleep(0.02)
        assert calls == ["YYYY4"]

    def test_the_reload_reset_hooks_the_identity_swap(self):
        """The reset hooks live where _maybe_reload swaps the loaded
        identity (the successful re-parse + the missing-file wipe)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "self._meta_backfill_done_for: str | None = None" in src
        assert "if self._loaded_path != path:" in src
        assert "if self._meta_backfill_done_for == str(origin_path):" in src


# ── the rev= sweep (the source-pin convention — v2209's own style) ─────────

class TestV22010RevSweep:
    """Every lock-free _snapshot() walker passes snap["rev"] into
    _replay_for — a mutation between the snapshot and the replay can
    neither serve nor publish a stale walk under the new revision."""

    def test_every_snapshot_caller_pins_the_snapshot_rev(self):
        pins = {
            "webui/services/home.py": [
                'svc._replay_for(aid, acc_txs, rev=snap["rev"])',
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                                '
                'rev=snap["rev"])',
                '_psvc()._replay_for(\n'
                '                        aid, _atxs, rev=_psnap["rev"])',
            ],
            "webui/services/portfolio_views.py": [
                'svc._replay_for(acc["id"], acc_txs, rev=snap["rev"])[0]',
            ],
            "webui/services/shareholders.py": [
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                                '
                'rev=snap["rev"])',
            ],
            "webui/services/portfolio_provents.py": [
                'svc._replay_for(\n'
                '            acc["id"], acc_txs, rev=snap["rev"])[0]',
                'by_acc.get(acc["id"]) or [],\n'
                '                        rev=snap["rev"])',
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                       rev=snap["rev"])',
                'rev=snap["rev"])[0].get(tk)',
            ],
            "webui/services/options.py": [
                'portfolio_service._replay_for(\n'
                '                acc["id"], acc_txs, rev=snap["rev"])',
            ],
        }
        for rel, needles in pins.items():
            src = (REPO / rel).read_text(encoding="utf-8")
            for needle in needles:
                assert needle in src, f"{rel}: missing {needle!r}"

    def test_the_snapshot_caller_count_matches_the_sweep(self):
        """13 snapshot-based callers + the store-based one in portfolio
        (all of them carry a rev= now)."""
        for rel, expected in (
            ("webui/services/home.py", 4),
            ("webui/services/portfolio_views.py", 2),
            ("webui/services/shareholders.py", 1),
            ("webui/services/portfolio_provents.py", 5),
            ("webui/services/options.py", 1),
        ):
            src = (REPO / rel).read_text(encoding="utf-8")
            assert src.count('_replay_for(') == expected, rel
        # the store-based caller (under lock) pins the live rev too
        psrc = (REPO / "webui" / "services" / "portfolio.py"
                ).read_text(encoding="utf-8")
        assert 'self._replay_for(aid, txs, rev=self._rev)' in psrc


# ── the conftest reset list (the determinism contract) ─────────────────────

class TestV22010ConftestResets:
    def test_every_new_cache_rides_the_reset(self):
        src = (REPO / "tests" / "webui" / "conftest.py"
               ).read_text(encoding="utf-8")
        for pin in ("provmod._SPLIT_FACTOR_CACHE.clear()",
                    "_cotqe._INSTRUMENT_CACHE.clear()",
                    "compmod._HEADER_MEMO.clear()",
                    "compmod._HEADER_INFLIGHT.clear()",
                    "irmod._class_memo.clear()",
                    "diveng._events_memo.clear()",
                    "pfperf._darf_cache.clear()",
                    "_api._tickers_service._section_memo.clear()",
                    "_api._tickers_service._snap_memo.clear()"):
            assert pin in src, pin


# ── part 2: THE USER ROUND (the v2.2.0.10 asks — the UI pins) ───────────────

class TestV22010UserRoundPins:
    """The user's v2.2.0.10 batch: the Gerenciar retirement into the
    side panel, the corner grips, the proventos trio, the ticker listing
    + busca palette, the macro 20y/CDI-daily/side-by-side/focus-split,
    and the two chart tweaks. Static pins over the shipped sources."""

    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                ).read_text(encoding="utf-8")
    MACRO = (REPO / "webui" / "templates" / "pages" / "macro.html"
             ).read_text(encoding="utf-8")
    NAV = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")
    REGISTRY = (REPO / "webui" / "adapters" / "registry.py"
                ).read_text(encoding="utf-8")

    # ── u1: the ⭐ Observados & Cadastro retirement ──────────────────
    def test_the_gerenciar_modal_moved_to_the_side_panel(self):
        assert 'id="sp-sec-assets"' in self.BASE
        assert 'data-sp-sec="assets"' in self.BASE
        assert 'data-sp-page="carteira"' in self.BASE
        assert 'id="cart-manage-body"' in self.BASE
        assert 'id="cart-manage-msg"' in self.BASE
        # the modal box is GONE from the carteira page
        assert "cart-manage-modal" not in self.CARTEIRA
        # the header button: the new icon + the specific name, opening
        # the panel's section (never a dialog)
        assert "data-act=\"manage\"" in self.JS
        assert "⭐ Observados &amp; Cadastro</button>" in self.JS
        assert "window.__spOpen('assets');" in self.JS
        assert "window.__cartManageRender = renderManage;" in self.JS
        # the panel boot renders the section's body (bootManageSection
        # pattern) and the reload path re-renders it while on screen
        assert "window.__cartManageRender();" in self.JS
        assert "window._sidePanel.sec === 'assets') renderManage();" in self.JS

    def test_the_recarregar_twin(self):
        """The 🔄 header button carries its text and the SAME outline
        chrome the other header buttons ride (the ghost class is gone)."""
        assert ">🔄 Recarregar</button>" in self.JS
        btn = self.JS.split('data-act="reload"')[0]
        assert "cart-btn ghost" not in btn[-260:]
        assert 'class="cart-btn" data-act="reload"' in self.JS

    # ── u2: the corner grips + the ticker card chrome ────────────────
    def test_the_three_grips_sit_at_the_corners(self):
        """move → top left · hide → top right · resize → bottom right
        (the user's ask; the v2.2.0.9 top-strip resize seat retired)."""
        assert ".pg-item.pg-rich .painel-drag { left: 4px; }" in self.CSS
        assert ".pg-item.pg-rich .painel-hide { right: 4px; }" in self.CSS
        assert ".pg-item.pg-rich .painel-resize { bottom: 3px; " \
               "right: 4px; top: auto; }" in self.CSS
        # the base seats: the same three corners on every grid card
        assert ".painel-drag {\n  position: absolute;\n  top: 6px; " \
               "left: 6px;" in self.CSS
        assert ".painel-hide {\n  position: absolute;\n  top: 6px; " \
               "right: 6px;" in self.CSS
        assert ".painel-resize {\n  position: absolute;\n  bottom: 6px; " \
               "right: 6px;" in self.CSS

    def test_the_ticker_rank_cards_wear_the_painel_chrome(self):
        """The rich ticker cards paint their OWN card surface (the
        transparent body let the black page background through)."""
        assert ".pg-item.pg-rich > .tk-rank-card {" in self.CSS
        assert "background: var(--color-bg-card);" in self.CSS

    # ── u3: the proventos trio ───────────────────────────────────────
    def test_the_media_12m_kpi_card(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"Média Proventos Últ. 12 Meses"' in src
        assert "_brl(received_12m / 12.0)" in src

    def test_the_meta_mensal_pace_line_is_gone(self):
        assert "prov-goal-pace" not in self.JS
        assert "No ritmo de" not in self.JS

    def test_the_donut_tooltips_index_with_dataindex(self):
        """Chart.js 4's tooltip item carries the slice under
        dataIndex (never `index` — the v2 leftover read produced the
        literal "0% ()")."""
        assert "keys2[item.dataIndex]" in self.JS
        assert "tkKeys[item.dataIndex]" in self.JS
        assert "keys2[item.index]" not in self.JS
        assert "tkKeys[item.index]" not in self.JS

    # ── u4/u5: the ticker listing sets + the busca palette ───────────
    def test_the_multi_set_listing(self):
        assert "var SETS = 4;" in self.JS
        assert "ticker-list-sets" in self.JS
        assert "ticker-set-table" in self.JS
        assert ".ticker-list-sets {" in self.CSS
        # the Var % column reads right-aligned (the numeric column)
        assert '<th class="th-num" data-tk-sort="variation"' in self.JS

    def test_the_busca_vocab_palette_and_isin(self):
        src = (REPO / "webui" / "services" / "tickers.py"
               ).read_text(encoding="utf-8")
        assert '"mkt_colors"' in src
        assert '"ctgy_colors"' in src
        assert '"sgmt_colors"' in src
        assert "ISIN LIKE ? ESCAPE" in src
        assert "companyLinkable" in self.JS
        assert "vocabPill" in self.JS
        assert "ticker-isin-cell" in self.CSS

    # ── u6: the CDI daily + the 20y windows ──────────────────────────
    def test_the_cdi_reads_daily_everywhere(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert '"CDI (diária)"' in src
        assert '"CDI (anualizada)"' not in src
        assert "_pct(cdi.get(\"value\"), 4)" in src
        assert "_dtip_cell" in src
        # the daily ladder (÷252 twin) lives in the ONE color home
        jsrc = (REPO / "skills" / "_colors" / "juros.py"
                ).read_text(encoding="utf-8")
        assert "_DAILY_RANGES" in jsrc
        assert "def juros_daily_range_color" in jsrc

    def test_the_20y_windows(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert "_DAYS = 7305" in src
        assert "_MONTHS = 240" in src
        assert "['20y', '20A']" in self.JS
        assert "'20y': 240" in self.JS
        # the page documents the window + the roadmap names the next
        # OData doors
        assert "20 anos" in self.MACRO
        rmap = (REPO / "docs" / "webui" / "ROADMAP.md"
                ).read_text(encoding="utf-8")
        assert "SGS OData: the LONGER WINDOWS" in rmap

    # ── u7: the atividade side-by-side pairs ─────────────────────────
    def test_atividade_pairs_charts_and_tables(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert 'pib_table["layout"] = "side-by-side"' in src
        assert 'sal_table["layout"] = "side-by-side"' in src
        # the compose order: BOTH charts consecutive (one shared grid)
        # before the tables
        i_charts = src.index("if pib_chart:\n            "
                             "sections.append(pib_chart)")
        assert i_charts > 0

    # ── u8: the focus split ──────────────────────────────────────────
    def test_the_focus_subtabs(self):
        for sid in ("focus_ipca", "focus_selic", "focus_cambio"):
            assert f'"{sid}"' in self.NAV
            assert f'"macro:{sid}"' in self.REGISTRY
            assert f'id="tab-macro-{sid}"' in self.MACRO
        # the legacy trio keeps its pane + adapter (old bookmarks)
        assert '"macro:focus"' in self.REGISTRY
        assert 'id="tab-macro-focus"' in self.MACRO
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert "def focus_ipca(self)" in src
        assert "def focus_selic(self)" in src
        assert "def focus_cambio(self)" in src

    # ── u9: the two chart tweaks ─────────────────────────────────────
    def test_the_anual_legend_and_the_company_chart_height(self):
        assert "legend: { display: which !== 'anual'," in self.JS
        assert "#price-chart-wrap { height: 450px; }" in self.CSS


# ── part 2 (behavioral): the macro payloads ─────────────────────────────────

class TestV22010MacroBehavioral:
    """The atividade pairing order + the focus split, run against
    monkeypatched sources (the test_painel.py macro-fake pattern)."""

    def test_atividade_composes_charts_first_then_tables(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_series(code, days=7305):
            if code == 4380:   # PIB nominal trimestral (R$ mi)
                return {"status": "ok", "observations": [
                    {"ref_date": f"{y}-{m:02d}-01", "value": 2000.0 + i}
                    for i, (y, m) in enumerate(
                        [("2025", 9), ("2025", 12), ("2026", 3),
                         ("2026", 6)])]}
            if code == 1619:   # salário mínimo
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": 1518.0}
                    for m in range(1, 7)]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().atividade()
        assert rep["status"] == "ok"
        kinds = [s["type"] for s in rep["sections"]]
        # charts first (both — one shared grid), then the two
        # side-by-side tables
        assert kinds == ["chart", "chart", "table", "table"]
        assert rep["sections"][2]["layout"] == "side-by-side"
        assert rep["sections"][3]["layout"] == "side-by-side"
        assert "PIB" in rep["sections"][0]["title"]
        assert "Salário" in rep["sections"][1]["title"]

    def test_focus_ipca_renders_only_the_ipca_set(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_focus(indicador, frequency):
            assert indicador in ("IPCA", "Selic", "Câmbio")
            return {"status": "ok", "observations": [
                {"data": f"2026-12-{d:02d}", "data_referencia": "2027-12",
                 "media": 4.2, "mediana": 4.3, "minimo": 4.0,
                 "maximo": 4.6, "numero_respondentes": 80}
                for d in range(1, 5)]}

        monkeypatch.setattr(mm, "_safe_focus", _fake_focus)
        rep = mm.MacroService().focus_ipca()
        assert rep["status"] == "ok"
        assert rep["kpis"][0]["label"].startswith("IPCA")
        titles = " | ".join(s["title"] for s in rep["sections"])
        assert "IPCA" in titles
        assert "Selic" not in titles and "Câmbio" not in titles
        # one KPI only (the split pane carries its own indicator)
        assert len(rep["kpis"]) == 1

    def test_focus_selic_and_cambio_too(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_focus(indicador, frequency):
            return {"status": "ok", "observations": [
                {"data": "2026-12-04", "data_referencia": "2027",
                 "media": 11.0, "mediana": 11.2, "minimo": 10.5,
                 "maximo": 12.0, "numero_respondentes": 90}]}

        monkeypatch.setattr(mm, "_safe_focus", _fake_focus)
        svc = mm.MacroService()
        for method, name in (("focus_selic", "Selic"),
                             ("focus_cambio", "Câmbio")):
            rep = getattr(svc, method)()
            assert rep["status"] == "ok"
            assert rep["kpis"][0]["label"].startswith(name)
            assert len(rep["kpis"]) == 1

    def test_the_daily_cdi_kpi_and_table_row(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_last(code):
            val = {11: 0.05, 12: 0.05, 432: 13.75, 433: 0.14, 189: 1.47,
                   1: 5.8889, 226: 0.1715, 1619: 1621.0}.get(code)
            return ({"status": "ok", "value": val,
                     "ref_date": "2026-12-10"}
                    if val is not None else {"status": "not_synced"})

        def _fake_series(code, days=7305):
            if code in (433, 189):
                monthly = {433: 0.14, 189: 1.47}[code]
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": monthly}
                    for m in range(1, 13)]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_last", _fake_last)
        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().overview()
        by_label = {k["label"]: k for k in rep["kpis"]}
        # the KPI reads the DAILY value, wears the daily ladder's chip
        cdi_kpi = by_label["CDI (diária)"]
        assert cdi_kpi["value"] == "0,0500%"
        assert "Anualizada" in cdi_kpi["tooltip"]
        assert cdi_kpi["chip"]["bg"]  # the ÷252 twin's own band
        # the table row: daily cell + daily chip + annualized tooltip
        tbl = next(s for s in rep["sections"]
                   if s.get("title") == "Indicadores Atuais")
        row = next(r for r in tbl["rows"] if r[0] == "CDI (diária)")
        assert row[1]["text"] == "0,0500%"
        assert row[1]["chip"]["bg"]
        assert "Anualizada" in row[1]["tooltip"]
        assert row[2] == "% a.d."
