"""tests/webui/test_empresa_fundamentos.py — the company page's
fundamentals family: the Fundamentos engine + its payload cache, the
bank/insurer filer fallbacks, the Múltiplos heatmap + the ratios
diagnosis, and the historical percentile dashboard.

[v2.1.12.1 manifest] absorbed: test_financials.py +
test_financial_filers.py + test_valuation.py + test_historical.py
(whole files).

Run:  python -m pytest tests/webui/test_empresa_fundamentos.py -v"""

from __future__ import annotations

from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA
from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA
from datetime import date as _date, timedelta as _timedelta
from datetime import datetime
from types import SimpleNamespace
from webui.services.historical import HistoricalService, _METRIC_DEFS, _GOOD, _BAD, _NEUTRAL
import pytest
import re
import sqlite3
import webui.services.historical as hmod

from tests.webui.conftest import REPO, TEST, _bridge


# ══════════════════════════════════════════════════════════════════════════
# FROM test_financials.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_financials.py — the financials payload-cache area
# (the company page's Fundamentos engine caching).
#
# The v1.26.1 cache foundation + its [v1.28.6/v1.28.7] generation stamps:
#
# 1. THE PAYLOAD CACHE — overview()/statements() store their payload in
# _cache.webui_payloads keyed by the composite fingerprint; a second
# call is a HIT (no rebuild, ⚡ cache_note added), a fingerprint
# change is a MISS (rebuild), no fingerprint → cache skipped
# entirely. The foundation for the future comparador.
# 2. webui_fingerprint — the DFP+ITR × COTAHIST composite (embeds
# MAX(data_fim_exerc), the trimester reference the user asked for)
# and the [v1.26.1 fix] dividends-side fingerprint (B3 cash_dividends
# + DDM dividends max dates — the latent proventos-table bug).
# 3. THE GENERATION STAMPS ([v1.28.6 fix 1] + [v1.28.7]) — the payload
# tag (gen2 → gen3) and the engine-cache tag (_ENGINE_GEN) that ride
# every fingerprint: code upgrades invalidate caches too (the stale
# all-'—' Visão Geral fix).
#
# Run:  python -m pytest tests/webui/test_financials.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. the payload cache ─────────────────────────────────────────────────────

def test_fin_overview_payload_cache_roundtrip(tmp_path, monkeypatch):
    """Build once → hit forever (same fingerprint); new fingerprint →
    [v2.2.1.8] STALE-WHILE-REVALIDATE: the stale row serves IMMEDIATELY
    (with the stale note) and the rebuild runs in the BACKGROUND (one
    per namespace+ticker — the reload-while-pending pattern can't
    double-build). The hit carries the ⚡ cache_note; the fresh build
    doesn't."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok",
                "ttm": {"metrics": {"receita_liquida": 42.0}}}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))

    svc = FinancialsService()
    r1 = svc.overview("PETR4")
    assert calls["n"] == 1
    assert "cache_note" not in r1          # fresh build — no note

    r2 = svc.overview("PETR4")
    assert calls["n"] == 1                 # HIT — no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["ttm"]["metrics"]["receita_liquida"] == 42.0  # payload intact

    # fingerprint changed (new filing/quote synced) → miss → the STALE
    # row serves NOW (the user's "loaded last run" load is instant) and
    # the rebuild lands in the background
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r3 = svc.overview("PETR4")
    assert r3["ttm"]["metrics"]["receita_liquida"] == 42.0  # stale payload
    assert "segundo plano" in r3["cache_note"]              # the SWR note
    _swr_wait_idle(FinancialsService)
    assert calls["n"] == 2                 # the background rebuild ran
    # the NEXT call hits the fresh row
    r4 = svc.overview("PETR4")
    assert calls["n"] == 2
    assert "Pré-calculado" in r4["cache_note"]

    # another ticker never collides with PETR4's row
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc.overview("VALE3")
    assert calls["n"] == 3


def _swr_wait_idle(svc_cls, timeout: float = 5.0) -> None:
    """Poll until every SWR background rebuild finished (the daemon
    threads are unjoinable from here — the inflight registry clearing
    is the deterministic signal)."""
    import time as _t
    _t0 = _t.time()
    while svc_cls._SWR_INFLIGHT:
        if _t.time() - _t0 > timeout:
            raise AssertionError("SWR background rebuild never finished")
        _t.sleep(0.02)


def test_fin_overview_swr_too_old_row_builds_synchronously(
        tmp_path, monkeypatch):
    """[v2.2.1.8] A stale row OLDER than _SWR_MAX_AGE_S never serves —
    the build runs synchronously (the pre-SWR behavior; a week-old
    payload quietly serving would read like a bug, not a cache). The
    max age is monkeypatched to 0: any real row age (>0µs) is past it."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    # max age 0 → every stale row is "too old" (age > 0 by the time it
    # is read)
    monkeypatch.setattr(FinancialsService, "_SWR_MAX_AGE_S", 0)
    svc = FinancialsService()
    svc.overview("PETR4")                    # the fp-A row lands
    assert calls["n"] == 1
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r = svc.overview("PETR4")
    assert calls["n"] == 2                   # synchronous — no SWR serve
    assert "cache_note" not in r             # fresh build, no stale note
    _swr_wait_idle(FinancialsService)


def test_fin_overview_swr_aged_row_builds_synchronously(
        tmp_path, monkeypatch):
    """The deterministic too-old twin: a row whose computed_at is aged
    past _SWR_MAX_AGE_S serves NOTHING — the call builds synchronously
    with no stale note."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from data_sources import _cache as _dc
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    svc.overview("PETR4")                    # the fp-A row lands (now)
    # age the row a day past the default 3-day max
    from datetime import datetime as _dt, timedelta as _td
    aged = (_dt.now() - _td(days=4)).isoformat()
    with _dc._lock:
        conn = _dc.connect(read_only=False)
        try:
            conn.execute(
                "UPDATE webui_payloads SET computed_at = ? "
                "WHERE namespace = ? AND key = ?",
                (aged, FinancialsService._NS_OVERVIEW, "PETR4"))
            conn.commit()
        finally:
            conn.close()
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r = svc.overview("PETR4")
    assert calls["n"] == 2                   # synchronous build
    assert "cache_note" not in r             # fresh — no stale note
    _swr_wait_idle(FinancialsService)


def test_fin_overview_swr_single_background_rebuild(
        tmp_path, monkeypatch):
    """[v2.2.1.8] The reload-while-pending pattern can't double-build:
    two misses on the same (namespace, ticker) share ONE background
    rebuild (the inflight registry — the single-flight fix, bg form)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    svc.overview("PETR4")
    assert calls["n"] == 1
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    svc.overview("PETR4")                    # miss → stale serve + kick
    svc.overview("PETR4")                    # miss → kick no-ops (inflight)
    svc.overview("PETR4")                    # …and again
    _swr_wait_idle(FinancialsService)
    assert calls["n"] == 2                   # ONE background rebuild


def test_fin_overview_no_fingerprint_skips_cache(tmp_path, monkeypatch):
    """Fingerprint unresolvable (no DFP/ITR/cotahist at all) → the cache
    is skipped entirely: every call builds, nothing crashes."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = FinancialsService()
    svc.overview("PETR4")
    svc.overview("PETR4")
    assert calls["n"] == 2                 # never cached


def test_fin_overview_cold_miss_answers_building(tmp_path, monkeypatch):
    """[v2.2.1.9] THE COLD-MISS KICK (the user's "AXIA3 almost always
    fails on first try"): a scoped view with a resolved fingerprint and
    NO row answers an immediate {building: true} and builds in the
    BACKGROUND — the next call reads the landed row. A background
    FAILURE surfaces as the pane's own _error. [v2.2.1.10] THE GRACE
    WINDOW (deepseek 1 / openai 2 — the consume-on-read fix): the
    marker SURVIVES reads, so a SECOND pane reads the SAME _error
    (the old pop left it spinning for its whole poll budget); the
    retry (force=True — the client's ?retry=1) re-kicks NOW."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0, "fail": False}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        if calls["fail"]:
            return {"ticker": tk, "_error": "boom"}
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    # the COLD first call — building:true, no synchronous build
    r = svc.overview("PETR4", view="main")
    assert r["building"] is True
    assert "ticker" in r
    _swr_wait_idle(FinancialsService)
    assert calls["n"] == 1                 # the bg build ran once
    # the NEXT call reads the landed row (a HIT, not another building)
    r2 = svc.overview("PETR4", view="main")
    assert "building" not in r2
    assert r2["status"] == "ok"
    assert "Pré-calculado" in r2["cache_note"]

    # the FAILURE path — a fresh marker surfaces as _error to EVERY
    # reader. A FRESH ticker (no row at all — the pure cold-miss path;
    # PETR4 above has its fp-A row, and a fresh-ticker miss must not
    # ride the SWR stale serve)
    svc2 = FinancialsService()
    calls["fail"] = True
    r3 = svc2.overview("VALE3", view="main")
    assert r3["building"] is True
    _swr_wait_idle(FinancialsService)
    # the marker surfaces as the pane's own error — pane #1
    r4 = svc2.overview("VALE3", view="main")
    assert "_error" in r4 and "boom" in r4["_error"]
    # [v2.2.1.10] …and a SECOND pane reads the SAME error inside the
    # grace window (the peek — the old consume-on-read pop left the
    # second poller with no marker and a full-budget spin)
    r5 = svc2.overview("VALE3", view="main")
    assert "_error" in r5 and "boom" in r5["_error"]
    # …and the RETRY (force=True — the client's ?retry=1) re-kicks a
    # build NOW (the grace window never dead-locks the retry button)
    calls["fail"] = False
    r6 = svc2.overview("VALE3", view="main", force=True)
    assert r6["building"] is True
    _swr_wait_idle(FinancialsService)
    r7 = svc2.overview("VALE3", view="main")
    assert r7.get("status") == "ok"


def test_fin_overview_sync_post_build_fp_check(tmp_path, monkeypatch):
    """[v2.2.1.9] openai 2 — THE POST-BUILD RE-CHECK: a fingerprint
    that MOVES during the build skips the store (the mixed-generation
    payload must not shadow a clean rebuild); the caller still gets
    the answer."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from data_sources import _cache as _dc
    from webui.services.financials import FinancialsService

    calls = {"n": 0}
    fps = {"now": "fp-A"}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        # the sync lands MID-BUILD — the fingerprint moves under us
        fps["now"] = "fp-B"
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: fps["now"]))
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: fps["now"]))
    svc = FinancialsService()
    r = svc.overview("PETR4", view="full")   # full — synchronous path
    assert calls["n"] == 1
    assert r["status"] == "ok"               # the caller still has it
    # …but nothing landed (the fp moved during the build)
    with _dc._lock:
        conn = _dc.connect(read_only=False)
        try:
            n = conn.execute(
                "SELECT COUNT(*) FROM webui_payloads WHERE key = 'PETR4'"
            ).fetchone()[0]
        finally:
            conn.close()
    assert n == 0


def test_fin_statements_payload_cache(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, period, n):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "period_type": period,
                "labels": ["2024", "2025"], "dates": ["2024-12-31",
                                                      "2025-12-31"],
                "statements": {"BPA": {"rows": []}}}

    monkeypatch.setattr(FinancialsService, "_build_statements", fake_build)
    # [v2.2.1.8] review A1 — statements caches on the STATEMENTS-ONLY
    # fingerprint now (a quotes sync no longer invalidates the tables)
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    r1 = svc.statements("PETR4", period="annual")
    r2 = svc.statements("PETR4", period="annual")
    assert calls["n"] == 1                 # second call = HIT
    assert r2["labels"] == r1["labels"]
    assert "cache_note" not in r2          # statements: fast, no note
    # different period → different key → separate build
    svc.statements("PETR4", period="quarterly")
    assert calls["n"] == 2


# ── 2. the composite fingerprints ────────────────────────────────────────────

def test_webui_fingerprint_composite(tmp_path, monkeypatch):
    """DFP side missing → COTAHIST side still identifies the data (and
    vice-versa); the string embeds the quote fingerprint so a new sync
    invalidates. TTL-cached in memory (second call same result).

    [v1.28.9] The fake DB now seeds the REAL cotahist schema (table
    ``cotahist``, columns ``symbol``/``refdate``) — this test used to
    create a ``daily_prices`` table that never existed in production
    (the sync engine's schema), which is exactly how the broken
    daily_prices fingerprint query in _cache.py looked green while the
    production quotes side of every composite fingerprint was dead."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    b3.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("CREATE TABLE cotahist (symbol TEXT, refdate TEXT)")
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-20')")
    c.commit()
    c.close()

    from data_sources import _cache as _dc
    _dc._fp_cache.clear()
    fp = _dc.webui_fingerprint("PETR4")
    # [v1.28.6 fix 1] the composite now embeds the payload CODE
    # GENERATION tag ("gen2|…") — code upgrades invalidate too.
    assert fp is not None and "cot:" in fp
    assert fp.startswith("gen")
    assert "2026-11-20" in fp
    # a new quote date changes the composite (cache invalidation)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-21')")
    c.commit()
    c.close()
    _dc._fp_cache.clear()                  # (TTL bypass — deterministic)
    assert _dc.webui_fingerprint("PETR4") != fp


def test_dividends_fingerprint_fixed(tmp_path, monkeypatch):
    """[the latent bug] _get_dividends_fingerprint used to query a
    `proventos` table on the B3 catalog (it only exists on DDM) — always
    None, the dividends engine cache was never valid. Now it combines
    B3 cash_dividends + DDM dividends max dates."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    c.execute("INSERT INTO cash_dividends (ticker, label, isin_code, "
              "approved_on, last_date_prior, rate) VALUES "
              "('PETR4', 'DIVIDENDO', 'BRPETRACNPR6', '2025-01-15', "
              "'2025-02-01', 1.0)")
    c.commit()
    c.close()
    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    d.execute("INSERT INTO dividends (ticker, tipo, value, record_date, "
              "ex_date, payment_date) VALUES "
              "('PETR4', 'Dividendo', 2.0, '2026-01-10', '2026-01-15', "
              "'2026-02-01')")
    d.commit()
    d.close()

    from data_sources import _cache as _dc
    fp = _dc._get_dividends_fingerprint("PETR4")
    assert fp is not None
    assert "b3:" in fp and "ddm:" in fp
    assert "2026-02-01" in fp             # DDM side must invalidate too


# ── 3. [v1.28.6 fix 1 + v1.28.7] the generation stamps ───────────────────────

def test_payload_cache_generation_stamp():
    """The webui fingerprint now embeds a CODE GENERATION tag — an old
    cached payload (pre-fix, fingerprint without the tag) can never
    match the new one, so every overview rebuilds once after the
    upgrade (the stale all-'—' Visão Geral fix).

    [v1.28.7] Both generations bumped: the payload tag (gen2 → gen3) and
    the NEW engine-cache tag (_ENGINE_GEN) that rides every per-engine
    fingerprint — the DFC-scope/DRE-stems/shares-fallback round changes
    what both caches compute.

    [v2.0.2] The payload tag moved again (gen3 → gen4): every range
    label gained the VERDICT suffix ("0,20 < X ≤ 0,30 — Bom") + the
    margins ladder joined the chips — every cached chip row is stale
    by shape. The engine tag stays g2 (the ENGINE computations did
    not change)."""
    from data_sources import _cache as dc
    assert dc._PAYLOAD_GEN == "gen7"  # [v2.2.0.2] F2 — the sign-carrying registry
    # [v2.2.1.16] g3 → g4 — the MOEDA guard (the engine fetch loops drop
    # non-REAL rows; BRL filers' values are bit-identical, a foreign
    # filer's rows miss once and recompute under the guard).
    assert dc._ENGINE_GEN == "g4"
    assert dc.webui_fingerprint.__doc__ is not None
    assert "GENERATION" in dc.webui_fingerprint.__doc__
    # the engine tag prefixes every fingerprint the cache writes/compares
    src = (REPO / "data_sources" / "_cache.py").read_text(encoding="utf-8")
    assert 'return f"{_ENGINE_GEN}|{fp}"' in src


# ── [v2.0.14] the two Red Flags subtabs (the user's asks) ───────────────────

def test_red_flags_subtabs_registered_and_routed():
    """[v2.0.14] The user's asks: "lets split Red Flags Contábeis into new
    sub tab" (financeiro) + "possibly create a valuation red flag subtab
    as well". Both subtabs registered in nav (the deep-link slug
    resolves), both adapters dispatchable, both templates carrying the
    pane."""
    from webui.nav import company_sub_from_slug

    # nav: the deep links resolve to the red_flags sub on both tabs
    fin = company_sub_from_slug("financials", "red-flags")
    assert fin and fin["id"] == "red_flags" and fin["label"] == "Red Flags"
    val = company_sub_from_slug("valuation", "red-flags")
    assert val and val["id"] == "red_flags"

    # the adapters: both keys dispatch (the registry's own gate)
    from webui.adapters import adapter_keys
    assert "financials:red_flags" in adapter_keys()
    assert "valuation:red_flags" in adapter_keys()

    # the templates carry the panes + the nav buttons
    fin_tpl = (REPO / "webui" / "templates" / "partials" /
               "tab_financials.html").read_text(encoding="utf-8")
    assert 'id="tab-fin-red-flags"' in fin_tpl
    assert "/financeiro/red-flags" in fin_tpl
    val_tpl = (REPO / "webui" / "templates" / "partials" /
               "tab_valuation.html").read_text(encoding="utf-8")
    assert 'id="tab-val-red-flags"' in val_tpl
    assert "/valuation/red-flags" in val_tpl

    # the client loads the financeiro pane through the generic endpoint
    app_js = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    assert "/sections/financials:red_flags" in app_js


def test_financials_red_flags_view_full_detail_and_explanations(memory_root,
                                                                 monkeypatch):
    """[v2.0.14] The financeiro Red Flags subtab: FULL untruncated detail
    (the Visão Geral's compact box clips at 220 chars), the per-check
    explanation column ("explain eventual warnings" — the user's ask),
    and the KPI trio counts the checks.

    [v2.2.1.8] review — the fixture: memory_root ISOLATED now. This
    test used to run against the REAL memory_root: red_flags_view
    computed a live fingerprint off the machine's own synced DBs and
    STORED this hand-built x*400 payload into the real engine_cache.db
    — the row then leaked into every later same-fp read (the v2.0.15
    detail-lines twin caught it the moment red_flags_view moved to
    the statements-only fingerprint)."""
    import webui.services.financials as fm
    # a hand-built check payload with a LONG divergence detail
    long_detail = "DRE 2025-12-31: " + ("x" * 400)
    rows = [
        ["BPA: 1 = 1.01 + 1.02", "✓ OK", "—"],
        ["DRE: 3.03 = 3.01 − 3.02", "⚠ Divergência", long_detail],
        ["FCO: tendência 3 anos (não-declínio)", "⚠ Divergência",
         "FCO caiu 3 anos consecutivos: 1 → 2 → 3."],
    ]
    monkeypatch.setattr(
        fm.FinancialsService, "_red_flags",
        staticmethod(lambda ticker, annual, full_detail=False, all_data=None: {
            "rows": rows, "has_warnings": True}))

    out = fm.FinancialsService().red_flags_view("PETR4")
    assert out["status"] == "ok"
    by_label = {k["label"]: k for k in out["kpis"]}
    assert by_label["Verificações"]["value"] == "3"
    assert by_label["Com atenção"]["value"] == "2"
    assert by_label["OK"]["value"] == "1"
    main = out["sections"][0]
    assert main["type"] == "table"
    # FULL detail — the 400-char divergence rides UNTRUNCATED
    dre = next(r for r in main["rows"] if "DRE" in str(r[0]))
    detail = dre[2]
    # [v2.2.0.2] the fallback detail folds into LINES — one wrapped
    # line per exercise; the FULL text still rides untruncated.
    detail_text = ("; ".join(detail["lines"])
                   if isinstance(detail, dict) and detail.get("lines")
                   else detail["text"] if isinstance(detail, dict) else detail)
    assert len(str(detail_text)) > 400
    # the per-check explanation rides the row tooltips + the collapsed
    # explanations table ("explain eventual warnings")
    assert isinstance(dre[0], dict) and dre[0]["tooltip"]
    expl = out["sections"][1]
    assert expl["collapsed"] is True
    assert any("FCO" in str(r[0]) for r in expl["rows"])
    assert all(len(r) == 3 for r in expl["rows"])


def test_valuation_red_flags_view_reads_the_ratios(tmp_path, monkeypatch):
    """[v2.0.14] The valuation Red Flags subtab (the user's ask): the
    valuation/risk reads over the ratios dict — each row carries the
    check, the chipped Leitura (the family ladder where one reads the
    value), the ✓/⚠/— status and the explanation. A healthy PETR4-style
    book reads all-OK; the chip contract rides the Leitura cell."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _fake_ratios(self, ticker):
        return {
            "lpa": 13.40, "p_l": 2.88, "p_vpa": 0.66, "ev_ebitda": 2.57,
            "divida_liquida_ebitda": 0.5, "interest_coverage": 22.7,
            "liquidez_corrente": 1.7, "altman_z": 3.5, "roe": 0.2294,
            "net_margin": 0.2123, "dpa": 3.0, "revenue_growth_1y": 0.05,
            "fcf": 50000.0, "dcf_margin_of_safety": 0.31,
        }

    monkeypatch.setattr(ValuationService, "_ratios", _fake_ratios)
    # the payload cache would serve the first build forever — skip it
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    assert out["status"] == "ok"
    rows = out["sections"][0]["rows"]
    by_check = {r[0]: r for r in rows}
    # a healthy book: no ⚠ anywhere, every read has a value
    assert not any(str(r[2]).startswith("⚠") for r in rows), \
        [r[0] for r in rows if str(r[2]).startswith("⚠")]
    pl = by_check["P/L"]
    assert pl[2] == "✓ OK"
    assert isinstance(pl[1], dict) and pl[1]["chip"]["range"]  # chipped
    mos = by_check["Preço vs valor intrínseco (DCF)"]
    assert mos[2] == "✓ OK"
    # the distressed book: flip the inputs, the ⚠s read
    def _bad_ratios(self, ticker):
        r = _fake_ratios(self, ticker)
        r.update({"lpa": -1.5, "p_vpa": -0.4, "ev_ebitda": -3.2,
                  "divida_liquida_ebitda": 4.1, "interest_coverage": 1.2,
                  "liquidez_corrente": 0.8, "altman_z": 1.2, "roe": -0.05,
                  "net_margin": -0.1, "dpa": 3.0,
                  "revenue_growth_1y": -0.02, "fcf": -1000.0,
                  "dcf_margin_of_safety": -0.2})
        return r
    monkeypatch.setattr(ValuationService, "_ratios", _bad_ratios)
    out2 = svc.red_flags("PETR4")
    rows2 = out2["sections"][0]["rows"]
    warned = [str(r[0]) for r in rows2 if str(r[2]).startswith("⚠")]
    assert len(warned) >= 8, warned
    # the P/L with a negative LPA reads the honest "sem sentido" (NM)
    pl2 = next(r for r in rows2 if r[0] == "P/L")
    assert pl2[2] == "— Sem sentido"
    assert pl2[1] == "—"
    by_label2 = {k["label"]: k for k in out2["kpis"]}
    assert int(by_label2["Com atenção"]["value"]) >= 8


def test_v2017_valuation_red_flags_cache_namespace_bumped(tmp_path,
                                                          monkeypatch):
    """[v2.0.17] openai 3 — the v2.0.16 round changed the payload's SHAPE
    (the fourth "Sem dado" KPI + the Altman Z score without "×") but
    kept the _v1 cache namespace: a daily user with an UNCHANGED
    CVM/quote fingerprint kept serving the old three-card payload
    after upgrading (the fingerprint tracks source data, not code).
    A pre-existing older entry must NOT satisfy the new namespace's
    request — the namespace bumps with the payload's shape, never with
    its readers. [v2.1.3] bumped v2 → v3 (the Red Flags tri-state round:
    ℹ statuses + the DFC row + the BPP relabel)."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()
    # a fixed fingerprint: v1 and v2 rows share it
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: "fp-v2017"))
    # the builder: a minimal fresh shape (the 4-KPI read)
    monkeypatch.setattr(
        ValuationService, "_build_red_flags",
        staticmethod(lambda tk: {"ticker": tk, "status": "ok",
                                 "kpis": [{"label": "Verificações",
                                           "value": "14"}],
                                 "sections": []}))
    # a fake webui_payloads store seeded with a STALE v1 row
    store: dict = {("valuation_red_flags_v2", "PETR4"): {
        "ticker": "PETR4", "status": "ok",
        "kpis": [{"label": "Verificações", "value": "3-cartas-antigas"}],
        "sections": []}}
    reads: list = []
    writes: list = []

    def _fake_get(namespace, key, fingerprint):
        reads.append(namespace)
        row = store.get((namespace, key))
        if row is None:
            return None
        return dict(row, _cached_at="2026-12-01T00:00:00")

    def _fake_set(namespace, key, fingerprint, payload):
        writes.append(namespace)
        store[(namespace, key)] = dict(payload)
        return "2026-12-02T00:00:00"

    import data_sources._cache as _dc
    monkeypatch.setattr(_dc, "get_webui_payload", _fake_get)
    monkeypatch.setattr(_dc, "set_webui_payload", _fake_set)

    out = svc.red_flags("PETR4")
    # the read probed the CURRENT namespace (NOT the stale v2 row)
    # [v2.1.5] bumped v3 → v4 (the negative-denominator round: the
    # Cotação row + the dead-branch fixes below changed the shape).
    assert reads == ["valuation_red_flags_v4"]
    assert out["kpis"][0]["value"] == "14"      # the fresh build served
    assert "3-cartas-antigas" not in str(out)
    # the write stored under the current namespace (never back into v2)
    assert writes == ["valuation_red_flags_v4"]
    assert ("valuation_red_flags_v2", "PETR4") in store  # the old ns untouched
    # a second call now READS the stored v2 payload (no second write)
    reads.clear(); writes.clear()
    out2 = svc.red_flags("PETR4")
    assert reads == ["valuation_red_flags_v4"]
    assert not writes
    assert out2["kpis"][0]["value"] == "14"


# ── [v2.0.15] the Red Flags PRESENTATION round: the structured detail
# cells (per-year lines + the computed analysis), the DRE both-sign-
# conventions check, the _RF_EXPLAIN coverage and the zero-ratio read ──

def test_v2015_dre_check_understands_both_sign_conventions():
    """[v2.0.15] The user's PETR4 case: filers that report the cost
    line (3.02) NEGATIVE close EXACTLY under 3.03 = 3.01 + 3.02 (the
    signed-deduction convention) — the old classic-only check flagged a
    stable 64-69% "divergence" on every year of a consistent statement.
    The check warns only when NEITHER convention closes."""
    from skills.cvm.financials.validation import validate_statement_consistency
    signed = [{"data_fim_exerc": f"{y}-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 497_549_000_000.0},
        "3.02": {"label": "c", "valor_brl": -260_551_000_000.0},
        "3.03": {"label": "g", "valor_brl": 236_998_000_000.0},
    }} for y in (2021, 2022, 2023, 2024, 2025)]
    assert validate_statement_consistency(signed, "dre") == []
    # a genuine divergence (neither convention closes) still warns
    bad = [{"data_fim_exerc": "2025-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 100.0},
        "3.02": {"label": "c", "valor_brl": 20.0},
        "3.03": {"label": "g", "valor_brl": 50.0},
    }}]
    w = validate_statement_consistency(bad, "dre")
    assert len(w) == 1 and "37,5% de divergência" in w[0]


def test_v2017_validation_warnings_are_pt_br(monkeypatch):
    """[v2.0.17] mistral H-S1 — the warning strings ride the Red Flags
    financeiro subtab's Detalhe column VERBATIM, and the app's
    non-negotiable is PT-BR on every user-facing surface: the old
    strings mixed EN copy ("diverges from … % off") with the PT-BR
    signed-convention suffix in ONE sentence. The numbers read PT-BR
    too (dot thousands, comma decimals — "497.549.000.000", not the
    EN "497,549,000,000")."""
    from skills.cvm.financials.validation import validate_statement_consistency
    # DRE with EN-formatted-scale numbers and NEITHER convention closing
    bad = [{"data_fim_exerc": "2024-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 497_549_000_000.0},
        "3.02": {"label": "c", "valor_brl": 260_551_000_000.0},
        "3.03": {"label": "g", "valor_brl": 50_000_000_000.0},
    }}]
    w = validate_statement_consistency(bad, "dre")
    assert len(w) == 1
    msg = w[0]
    assert "diverge de" in msg
    assert "diverges" not in msg and "% off" not in msg
    # the numbers read PT-BR (dot thousands), not EN commas
    assert "497.549.000.000" in msg
    assert "497,549,000,000" not in msg
    assert "% de divergência" in msg
    # the negative-cost suffix reads the same PT-BR format
    signed_bad = [{"data_fim_exerc": "2024-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 100.0},
        "3.02": {"label": "c", "valor_brl": -20.0},
        "3.03": {"label": "g", "valor_brl": 50.0},
    }}]
    w2 = validate_statement_consistency(signed_bad, "dre")
    assert len(w2) == 1
    assert "convenção com sinal" in w2[0]
    assert "% de divergência" in w2[0]
    assert "% off" not in w2[0]
    # the unknown-type refusal speaks PT-BR too
    w3 = validate_statement_consistency(bad, "xyz")
    assert len(w3) == 1
    assert "desconhecido" in w3[0] and "Suportados" in w3[0]
    assert "Unknown" not in w3[0]


def test_v2015_red_flags_view_detail_lines_and_analysis(tmp_path,
                                                         monkeypatch):
    """[v2.0.15] The Red Flags subtab's presentation rework (the
    user's asks: ✓/⚠ colored, no single-line horizontal scroll, the
    Divergência DETAIL expanded): every check's detail cell now carries
    per-year LINES + a computed ANALYSIS paragraph; the DRE builder
    diagnoses the sign convention; the fallback keeps the full text."""
    import webui.services.financials as fm
    from webui.services.financials import FinancialsService as FS

    dre = {"status": "ok", "periods": [
        {"data_fim_exerc": f"{y}-12-31", "accounts": {
            "3.01": {"label": "r", "valor_brl": 100.0},
            "3.02": {"label": "c", "valor_brl": -40.0},
            "3.03": {"label": "g", "valor_brl": 60.0},
        }} for y in (2023, 2024, 2025)]}
    rows = [
        ["BPA: 1 = 1.01 + 1.02", "✓ OK", "—"],
        ["DRE: 3.03 = 3.01 − 3.02", "✓ OK", "—"],
        ["FCO: tendência 3 anos (não-declínio)", "⚠ Divergência",
         "FCO caiu 3 anos consecutivos: 1 → 2 → 3."],
    ]
    monkeypatch.setattr(
        FS, "_red_flags",
        staticmethod(lambda ticker, annual, full_detail=False, all_data=None: {
            "rows": rows, "has_warnings": True,
            "keyed": {"DRE": dre}}))
    # [v2.2.1.8] review — BOTH fingerprint resolves patched to None
    # (red_flags_view reads the statements-only side now — the old
    # _fingerprint-only patch stopped covering it and a machine with
    # synced DBs read a stale cached row back instead of building).
    monkeypatch.setattr(FS, "_fingerprint", staticmethod(lambda tk: None))
    monkeypatch.setattr(FS, "_fingerprint_statements",
                        staticmethod(lambda tk: None))
    # [v2.1.0] determinism — the FCO/ROE analysis builders read the REAL
    # annual walk (skills.cvm...annual), so a machine with synced DFPs
    # (the user's) builds a real FCO analysis and the fallback below never
    # runs. The fallback contract needs a machine with NO annual periods:
    # patch the fetch (same shape the v2.0.16 twin below already pins).
    monkeypatch.setattr(
        "skills.cvm.financials.modes.annual.annual",
        lambda **kw: {"status": "ok", "periods": []})
    out = FS().red_flags_view("PETR4")
    main = out["sections"][0]
    assert main["columns"][2] == "Detalhe e análise"
    # the DRE row (signed COGS closing exactly): per-year LINES + the
    # convention analysis (not the 2.0.14 single-string column)
    dre_row = next(r for r in main["rows"] if "DRE" in str(r[0]))
    cell = dre_row[2]
    assert isinstance(cell, dict) and len(cell["lines"]) == 3
    assert all("3.01 =" in ln for ln in cell["lines"])
    assert "NEGATIVO" in cell["analysis"] and "3.01 + 3.02" in cell["analysis"]
    # a divergent row without a keyed statement falls back to the FULL
    # text as a wrapped detail cell
    fco_row = next(r for r in main["rows"] if "FCO" in str(r[0]))
    # [v2.2.0.2] the fallback detail folds into LINES (each exercise
    # its own wrapped line — the user's "one huge line" report)
    assert fco_row[2] == {"lines": ["FCO caiu 3 anos consecutivos: 1 → 2 → 3."],
                          "tooltip": fco_row[2]["tooltip"]}


def test_v2015_rf_explain_covers_every_emitted_check(tmp_path,
                                                      monkeypatch):
    """[v2.0.15] deepseek 5 — the explanations map can never lag the
    engine: every check label the real rows carry must have an
    _RF_EXPLAIN entry (a new check name without an explanation cell
    renders a blank row).

    [v2.0.16] mistral G-B1 — the v2.0.15 twin called the REAL fetcher:
    on any machine without memory_db/cvm/dfp.db (a clean clone, CI, or
    the app before its first CVM sync) the build hits the unavailable
    fallback whose placeholder row's label is "—" — the test then
    failed deterministically while its own docstring promised the
    fallback was tolerated. The unavailable placeholder is now skipped
    (its "—" is not a check label); every REAL check label — the
    engine's emitted names AND every label the analysis builders key
    on — is asserted covered, DB or no DB."""
    from webui.services.financials import FinancialsService as FS
    # The REAL rows from the local DFP (or the unavailable fallback —
    # tolerated). The labels the builders key on are asserted TOO, so
    # the guarantee holds even without the DB.
    # [v2.2.1.8] review — BOTH fingerprint resolves None (the view
    # reads the statements-only side now; a same-fp cached row from an
    # earlier test would shadow the live read).
    monkeypatch.setattr(FS, "_fingerprint", staticmethod(lambda tk: None))
    monkeypatch.setattr(FS, "_fingerprint_statements",
                        staticmethod(lambda tk: None))
    out = FS().red_flags_view("PETR4")
    explain_labels = {lbl for lbl, _w, _y in FS._RF_EXPLAIN}
    emitted = []
    for r in out["sections"][0]["rows"]:
        lbl = r[0]["text"] if isinstance(r[0], dict) else r[0]
        if lbl == "—":
            continue    # the unavailable placeholder — not a check
        emitted.append(lbl)
    # the analysis builders' keys are part of the emitted contract
    for lbl in ("DRE: 3.03 = 3.01 − 3.02", "BPA: 1 = 1.01 + 1.02",
                "BPP: 2 = 2.01 + 2.02 + PL (2.03|2.08)",
                "DVA: 7.08 = Σ(7.08.01-04)",
                "DFC: 6.05 = 6.01 + 6.02 + 6.03 (+ 6.04)",
                "ROE: PL positivo (3 últimos anos)",
                "FCO: tendência 3 anos (não-declínio)"):
        if lbl not in emitted:
            emitted.append(lbl)
    missing = [l for l in emitted if l not in explain_labels]
    assert not missing, f"checks without explanation: {missing}"


def test_v2015_valuation_zero_ratio_is_a_value_not_a_gap(tmp_path,
                                                         monkeypatch):
    """[v2.0.15] openai 5 — a ZERO current ratio (zero current assets —
    the worst liquidity) is a VALUE: the old `or` fallback twin read
    0.0 as missing and rendered "— Sem dado" instead of the ⚠ warning.
    Same for a genuine zero net margin."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _zero_ratios(self, ticker):
        return {"liquidez_corrente": 0.0, "net_margin": 0.0}

    monkeypatch.setattr(ValuationService, "_ratios", _zero_ratios)
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    by_check = {r[0]: r for r in out["sections"][0]["rows"]}
    liq = by_check["Liquidez corrente"]
    assert liq[2] == "⚠ Atenção"          # 0.0 < 1.0 — the warning fires
    nm = by_check["Margem líquida"]
    assert nm[2] == "✓ OK"               # 0.0 is NOT negative — OK reads


def test_v2016_valuation_red_flags_kpis_sum_and_altman_wears_no_times(
        tmp_path, monkeypatch):
    """[v2.0.16] mistral F-O2 + F-O3 (carried from Round F): the KPI
    trio did not sum (— Sem dado/— Sem sentido rows left Com atenção +
    OK short of Verificações); the fourth "Sem dado" card completes the
    read. And the Altman Z is a SCORE, not a multiple — it never wore
    the "×" suffix."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _mixed_ratios(self, ticker):
        return {"lpa": -1.5, "p_l": 2.0, "liquidez_corrente": 1.7,
                "altman_z": 1.5}

    monkeypatch.setattr(ValuationService, "_ratios", _mixed_ratios)
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    by_label = {k["label"]: k for k in out["kpis"]}
    n = int(by_label["Verificações"]["value"])
    warn = int(by_label["Com atenção"]["value"])
    ok = int(by_label["OK"]["value"])
    assert n == len(out["sections"][0]["rows"])
    nodata_card = by_label.get("Sem dado")
    assert nodata_card is not None
    assert warn + ok + int(nodata_card["value"]) == n
    # the Altman Z row reads "1,50" — the score, not "1,50×"
    z_row = next(r for r in out["sections"][0]["rows"]
                 if r[0] == "Altman Z-Score")
    assert z_row[1] == "1,50"
    assert "×" not in str(z_row[1])


# ── [v2.0.18] the review-round additions (openai 2 + deepseek 6/7) ───────

def test_bpp_warning_names_the_equity_code_used():
    """[v2.0.18] openai 2 (the v2.0.17 review): the BPP identity string
    always said "2.03" even when the VALUE came from 2.08 (the
    new-chart PL) — pointing an investigator at the wrong account. The
    selected code rides with the selected value."""
    from skills.cvm.financials.validation import (
        validate_statement_consistency,
    )
    period = {"accounts": {
        "2": {"valor_brl": 300.0},
        "2.01": {"valor_brl": 100.0},
        "2.02": {"valor_brl": 100.0},
        # the OLD chart's 2.03 is NOT equity here (amortized debt)…
        "2.03": {"valor_brl": 50.0},
        # …the NEW chart's 2.08 is the PL the check must prefer
        "2.08": {"valor_brl": 150.0},
    }}
    warnings = validate_statement_consistency(
        [{"data_fim_exerc": "2025-12-31", **period}], "bpp")
    bpp = [w for w in warnings if w.startswith("BPP")]
    assert bpp, "expected a BPP divergence warning"
    # the identity names 2.08 (the code the value came from)
    assert "2.01 + 2.02 + 2.08" in bpp[0]
    assert "2.01 + 2.02 + 2.03" not in bpp[0]


def test_fmt_int_keeps_decimals_below_one():
    """[v2.0.18] deepseek 7: ``_fmt_int(0.5)`` used to round to "0" — a
    0,5% divergence read "0% de divergência" (a real divergence that
    looked like none). Sub-1 values keep ONE decimal, comma separator."""
    from skills.cvm.financials.validation import _fmt_int
    assert _fmt_int(0.5) == "0,5"
    assert _fmt_int(-0.4) == "\u22120,4"
    assert _fmt_int(497549000000.0) == "497.549.000.000"
    # the duplicated block is gone (mistral I-O1): ONE def each
    import inspect
    import skills.cvm.financials.validation as val
    src = inspect.getsource(val)
    assert src.count("def _fmt_int(") == 1
    assert src.count("def _fmt_pct(") == 1


def test_negative_cogs_warning_has_no_double_sign(monkeypatch):
    """[v2.0.18] deepseek 6: a NEGATIVE cost double-signed the classic
    line ("497,5 bi − −260,5 bi"). The classic identity reads |COGS|;
    the signed line parenthesizes the negative addend."""
    from skills.cvm.financials.validation import (
        validate_statement_consistency,
    )
    period = {"accounts": {
        "3.01": {"valor_brl": 497_549_000_000.0},
        "3.02": {"valor_brl": -260_551_000_000.0},   # signed cost
        "3.03": {"valor_brl": 300_000_000_000.0},    # diverges from both
    }}
    warnings = validate_statement_consistency(
        [{"data_fim_exerc": "2025-12-31", **period}], "dre")
    dre = [w for w in warnings if w.startswith("DRE")]
    assert dre
    # the classic line: |COGS|, no "− −"
    assert "\u2212 \u2212" not in dre[0]
    assert "497.549.000.000 \u2212 260.551.000.000" in dre[0]
    # the signed line: the negative addend in parentheses
    assert "(260.551.000.000)" in dre[0] or "\u2212260.551.000.000" in dre[0]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_financial_filers.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_financial_filers.py — the v1.28.7 financial-template
# filer round (B3SA3 and, by extension, banks/insurers whose DFP statements
# don't use the commercial chart of accounts).
#
# The round's five fronts, one test per capability:
#
# 1. THE ENGINE FALLBACKS THAT WERE MISSING — financial_result (the
# Cobertura Juros wall: exact-3.06-only was never enough, and the
# desc fallback must NEVER read the EBIT line "Resultado ANTES DO
# Resultado Financeiro e dos Tributos", which CONTAINS the stem),
# D&A's 6.% scope (financial filers' DFC codes aren't 6.01.* — and
# the financing "Amortização de Empréstimos" decoy stays excluded),
# and tax's "antes do" exclusion (the EBT line "Resultado Antes do
# Imposto de Renda..." contains "Imposto de Renda").
# 2. THE SHARES FALLBACK — FRE stays the source, but when it has
# nothing the B3 dividends DB's company_info row (total_number_
# shares, Brazilian-formatted TEXT) feeds shares_at + a single
# synthetic shares_periods step point (the current count applied
# backwards — the documented last-resort approximation that
# unblocks every per-share metric).
# 3. desc_flows' PARENT PREFERENCE — when parent and child accounts
# share a description, the shortest codigo (the total line) wins.
# 4. THE FULL CHAIN — ratios() for a complete financial filer: status
# ok, P/L · P/VPA · EV/EBITDA · ROE all real (the Valuation tab's
# five subtabs and the Histórico walls unblocked at the source).
# 5. THE HONEST DIAGNOSIS — the "Financials unavailable" note now
# separates the three REAL causes: SEM contas (interrupted sync —
# the empresas-without-contas state the old per-empresa commit
# could leave), apenas individuais (consolidado=0 only), and
# contas-presentes-mas-sem-match (with a 4-line sample of the
# filer's actual DRE — so the next template to map is visible in
# the error itself). Plus the sync atomicity fix (DFP + ITR) and
# the engine cache's code-generation tag (g2| — code upgrades
# invalidate stale cached values).
#
# Run:  python -m pytest tests/webui/test_financial_filers.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── The B3SA3-shaped fixture (financial template, no standard codes) ─────────
#
# 2024 values mirror the live seeded fixture; 2023 = 2024 × 0.93 so the
# TTM engines see two years (the engines read most-recent <= date).

_FIN_2024: list[tuple[str, str, float]] = [
    ("1.1.9",       "Ativo Total", 48_901_200_000.0),
    ("1.1.1.1",     "Caixa e Equivalentes de Caixa", 10_872_000_000.0),
    ("2.9.9",       "Patrimônio Líquido", 20_471_000_000.0),
    ("2.5.1",       "Empréstimos e Financiamentos", 7_479_000_000.0),
    ("3.99.01",     "Receitas de Intermediação Financeira", 12_468_000_000.0),
    # the EBIT line — the DECOY for financial_result (its description
    # CONTAINS the stem "Resultado Financeiro")
    ("3.99.04",     "Resultado Antes do Resultado Financeiro e dos Tributos",
                    6_570_000_000.0),
    # EBT — two spellings; tax's decoy ("...Imposto de Renda...") rides along
    ("3.99.05",     "Resultado Antes dos Tributos sobre o Lucro",
                    7_050_000_000.0),
    ("3.99.05.01",  "Resultado Antes do Imposto de Renda e Contribuição Social",
                    7_050_000_000.0),
    ("3.99.06",     "Resultado Financeiro", 480_000_000.0),
    ("3.99.07",     "Resultado Líquido Consolidado", 5_426_000_000.0),
    ("3.99.08",     "Imposto de Renda e Contribuição Social sobre o Lucro",
                    1_624_000_000.0),
    ("6.99.01",     "Caixa Líquido Atividades Operacionais", 10_012_000_000.0),
    ("6.99.02",     "Caixa Líquido Atividades de Investimento", -5_248_000_000.0),
    ("6.99.03",     "Depreciação e Amortização", 1_540_000_000.0),
    # the D&A DECOY — a financing line that matches the 'amort' keyword
    ("6.99.10",     "Amortização de Empréstimos e Financiamentos",
                    2_000_000_000.0),
]

_SCHEMA = """
CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
    cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
    cd_cvm TEXT, UNIQUE (cnpj, ano));
CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
    descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
    data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
    ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
    valor REAL, escala TEXT, moeda TEXT);
"""

_COMPANY_INFO_SCHEMA = """
CREATE TABLE IF NOT EXISTS company_info (
    ticker TEXT PRIMARY KEY, issuing_company TEXT, code_cvm TEXT,
    trading_name TEXT, segment TEXT, stock_capital TEXT,
    number_common_shares TEXT, number_preferred_shares TEXT,
    total_number_shares TEXT, round_lot TEXT,
    quoted_per_share_since TEXT, has_common TEXT, has_preferred TEXT,
    common_shares_form TEXT, preferred_shares_form TEXT,
    _ingested_at TEXT);
"""


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _grupo_for(codigo: str) -> str:
    """The statement family a codigo belongs to (the DFC engines —
    da/capex — filter by grupo LIKE '%Fluxo de Caixa%')."""
    if codigo.startswith("1."):
        return "DF BALANÇO PATRIMONIAL ATIVO"
    if codigo.startswith("2."):
        return "DF BALANÇO PATRIMONIAL PASSIVO"
    if codigo.startswith("6."):
        return "DF DEMONSTRAÇÃO DE FLUXO DE CAIXA"
    return "DF DEMONSTRAÇÃO DO RESULTADO"


def _seed_dfp(path, rows_2024=_FIN_2024, consolidado=1, with_empresa=True):
    con = sqlite3.connect(str(path))
    con.executescript(_SCHEMA)
    if with_empresa:
        # id 1 = 2023, id 2 = 2024 (insertion order) — the contas below
        # join on exactly that (the engines read most-recent <= date).
        con.execute(
            "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
            "VALUES (?, 'B3 S.A. - BRASIL, BOLSA, BALCÃO', 2023, '1621')",
            (TEST,))
        con.execute(
            "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
            "VALUES (?, 'B3 S.A. - BRASIL, BOLSA, BALCÃO', 2024, '1621')",
            (TEST,))
        for ano, scale in ((2023, 0.93), (2024, 1.0)):
            for cod, desc, val in rows_2024:
                con.execute(
                    "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
                    "consolidado, data_ini_exerc, data_fim_exerc, meses, "
                    "ordem_exerc, versao, st_conta_fixa, valor, escala, moeda) "
                    "VALUES (?, ?, ?, ?, ?, '01-01', ?, 12, "
                    "'ÚLTIMO', '1', 1, ?, 'UNIDADE', 'REAL')",
                    (1 if ano == 2023 else 2, cod, desc, _grupo_for(cod),
                     consolidado, f"{ano}-12-31", val * scale))
    con.commit()
    con.close()


def _filer_env(tmp_path, monkeypatch, *, rows=None, consolidado=1,
               with_empresa=True, with_shares=True):
    """Build the full financial-filer environment under tmp_path:
    dfp.db + empty itr.db + bridge.db (B3SA3 → TEST) + b3/dividends.db
    (company_info share count). Returns the cvm root path."""
    root = tmp_path / "cvm"
    root.mkdir()
    _seed_dfp(root / "dfp.db", rows or _FIN_2024, consolidado, with_empresa)
    itr = sqlite3.connect(str(root / "itr.db"))
    itr.executescript(_SCHEMA)
    itr.commit()
    itr.close()
    _bridge(tmp_path, [("B3SA3", TEST)])

    if with_shares:
        b3 = tmp_path / "b3"
        b3.mkdir(exist_ok=True)
        d = sqlite3.connect(str(b3 / "dividends.db"))
        d.executescript(_COMPANY_INFO_SCHEMA)
        d.execute(
            "INSERT OR REPLACE INTO company_info (ticker, issuing_company, "
            "code_cvm, total_number_shares, quoted_per_share_since, "
            "_ingested_at) VALUES ('B3SA3', 'B3 S.A. - BRASIL, BOLSA, "
            "BALCÃO', '1621', '5.350.000.000', '2017-01-02', '2026-11-28')")
        d.commit()
        d.close()

    # cotahist: two daily closes (market_type 10) so the PRICE engine —
    # and the 79-metric registry loop that recomputes ev_ebitda/psr with
    # it — works too (price 10.00 at 2026-11-20, matching the _get_price
    # mocks in the ratios tests below).
    (tmp_path / "b3").mkdir(exist_ok=True)
    from data_sources.b3.cotahist.catalog import SCHEMA_SQL as _COT_SCHEMA
    cot = sqlite3.connect(str(tmp_path / "b3" / "cotahist.db"))
    cot.executescript(_COT_SCHEMA.replace("DROP TABLE IF EXISTS cotahist;\n", ""))
    for refdate, close in (("2026-11-19", 9.8), ("2026-11-20", 10.0)):
        cot.execute(
            "INSERT INTO cotahist (refdate, symbol, bdi_code, market_type, "
            "close) VALUES (?, 'B3SA3', 2, 10, ?)", (refdate, close))
    cot.commit()
    cot.close()
    import data_sources.b3.cotahist.catalog as cotcat
    _cot_path = tmp_path / "b3" / "cotahist.db"
    monkeypatch.setattr(cotcat, "db_path", lambda: _cot_path, raising=False)

    def _cot_connect(read_only=True):
        c = sqlite3.connect(
            f"file:{_cot_path}?mode=ro" if read_only else str(_cot_path),
            uri=read_only)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(cotcat, "connect", _cot_connect, raising=False)

    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import data_sources.cvm._db as cvmdb
    monkeypatch.setattr(cvmdb, "cvm_db_path", lambda: root, raising=False)
    import data_sources.cvm._bridge as cvmbr
    monkeypatch.setattr(cvmbr, "bridge_db_path", lambda: root / "bridge.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "dfp_db_path", lambda: root / "dfp.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "itr_db_path", lambda: root / "itr.db",
                        raising=False)
    return root


# ── 1. The engine fallbacks that were missing ────────────────────────────────

def test_financial_result_fallback_ignores_the_ebit_decoy(tmp_path, monkeypatch):
    """No exact 3.06 anywhere — the desc fallback reads "Resultado
    Financeiro" (480M) and NEVER the EBIT line whose description
    CONTAINS the stem ("Resultado Antes do Resultado Financeiro e dos
    Tributos", 6,570M)."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.financial_result import (
        financial_result_at,
    )
    v = financial_result_at("B3SA3", _today())
    assert v == pytest.approx(480_000_000.0)


def test_da_scope_covers_financial_dfc_and_excludes_financing_lines(
        tmp_path, monkeypatch):
    """[v1.28.7] The D&A search's old `codigo LIKE '6.01.%'` scope never
    saw a financial filer's DFC — now 6.%: "Depreciação e Amortização"
    at 6.99.03 is found, and the financing decoy "Amortização de
    Empréstimos e Financiamentos" (6.99.10) stays excluded (1,540M —
    never 3,540M)."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dfc.da import da_at
    v = da_at("B3SA3", _today())
    assert v == pytest.approx(1_540_000_000.0)


def test_tax_exclusion_never_reads_the_ebt_line(tmp_path, monkeypatch):
    """The tax fallback's stems ("Imposto de Renda"…) substring-match
    the EBT line "Resultado ANTES DO Imposto de Renda e Contribuição
    Social" — the "antes do" exclusion keeps tax at 1,624M, never the
    EBT's 7,050M."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.tax import tax_at
    v = tax_at("B3SA3", _today())
    assert v == pytest.approx(1_624_000_000.0)


def test_ebt_reads_financial_wording(tmp_path, monkeypatch):
    """"Resultado Antes dos Tributos sobre o Lucro" (and its Imposto
    de Renda twin — same value, longer codigo: the parent wins) →
    7,050M. The ROIC chain unblocks."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.ebt import ebt_at
    v = ebt_at("B3SA3", _today())
    assert v == pytest.approx(7_050_000_000.0)


# ── 2. The shares fallback (FRE miss → B3 dividends company_info) ───────────

def test_shares_fallback_from_b3_company_info(tmp_path, monkeypatch):
    """No FRE at all; the B3 dividends company_info row carries
    "5.350.000.000" (Brazilian-formatted TEXT). shares_at parses it and
    shares_periods synthesizes ONE step point at quoted_per_share_since
    (2017-01-02) — the approximation that unblocks LPA/VPA/EV/P/L."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.shares import (
        shares_at, shares_periods,
    )
    assert shares_at("B3SA3", _today()) == 5_350_000_000
    pts = shares_periods("B3SA3")
    assert len(pts) == 1
    assert pts[0]["date"] == "2017-01-02"
    assert pts[0]["shares"] == 5_350_000_000


def test_shares_fallback_sums_on_pn_when_total_empty(tmp_path, monkeypatch):
    """total_number_shares empty → number_common + number_preferred
    (both formatted) summed: 2.000.000.000 + 3.350.000.000."""
    _filer_env(tmp_path, monkeypatch, with_shares=False)
    b3 = tmp_path / "b3"
    b3.mkdir(exist_ok=True)
    d = sqlite3.connect(str(b3 / "dividends.db"))
    d.executescript(_COMPANY_INFO_SCHEMA)
    d.execute(
        "INSERT OR REPLACE INTO company_info (ticker, number_common_shares, "
        "number_preferred_shares, total_number_shares, quoted_per_share_since) "
        "VALUES ('B3SA3', '2.000.000.000', '3.350.000.000', '', '')")
    d.commit()
    d.close()
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("B3SA3", _today()) == 5_350_000_000


# ── 3. desc_flows prefers the parent (shortest codigo) account ───────────────

def test_desc_flows_prefers_the_parent_account(tmp_path, monkeypatch):
    """When parent and child share a description ("Receitas de
    Intermediação Financeira"), the TOTAL (shortest codigo) wins — the
    parent/child ambiguity that made first-row-by-ORDER fragile."""
    root = tmp_path / "cvm"
    root.mkdir()
    con = sqlite3.connect(str(root / "dfp.db"))
    con.executescript(_SCHEMA)
    con.execute(
        "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
        "VALUES (?, 'X', 2024, '1')", (TEST,))
    for cod, val in (("3.88.01", 12_468_000_000.0),      # the parent TOTAL
                     ("3.88.01.01", 8_000_000_000.0),    # a sub-line
                     ("3.88.01.01.02", 5_000_000_000.0)):
        con.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
            "consolidado, data_ini_exerc, data_fim_exerc, meses, ordem_exerc, "
            "versao, st_conta_fixa, valor, escala, moeda) "
            "VALUES (1, ?, 'Receitas de Intermediação Financeira', "
            "'DF DEMONSTRAÇÃO', 1, '2024-01-01', '2024-12-31', 12, 'ÚLTIMO', "
            "'1', 1, ?, 'UNIDADE', 'REAL')", (cod, val))
    con.commit()
    con.close()
    from skills.cvm.calculations.engines._desc_match import desc_flows
    dcon = sqlite3.connect(str(root / "dfp.db"))
    dcon.row_factory = sqlite3.Row
    out = desc_flows(dcon, [1], "3.",
                     ("Receitas de Intermediação Financeira",), (12,))
    assert out["2024"]["value"] == pytest.approx(12_468_000_000.0)


# ── 4. The full chain: ratios() for a complete financial filer ───────────────

def test_ratios_full_chain_for_a_financial_filer(tmp_path, monkeypatch):
    """The v1.28.6 wall was "Financials unavailable: no data from
    calculations engines" on every Valuation subtab. With the fallbacks
    + the shares chain complete, ratios() returns status ok with real
    P/L · P/VPA · EV/EBITDA · ROE (hand-checked: LPA 5426/5350 =
    1.01421 → P/L 10/1.01421 = 9.8601; VPA 20471/5350 = 3.82636 →
    P/VPA 2.61336; EV = 53.5 + 7.479 − 10.872 = 50.107 bn over EBITDA
    6.570 + 1.540 = 8.110 bn → 6.1787; ROE 5426/20471 = 26.51%)."""
    _filer_env(tmp_path, monkeypatch)

    # [v2.2.1.16] the price seam MOVED: the ratios mode reads the ONE
    # snapshot (skills/cvm/calculations/snapshot.py), whose two-tier
    # price chain (b3_trades -> cotahist) is fetchers._get_price — the
    # mode's own _get_price is retired. Patch the price AT SOURCE (the
    # resolver's lazy import binds at call time).
    monkeypatch.setattr(
        "skills.cvm.valuation.fetchers._get_price",
        lambda tk: {"status": "ok", "last_price": 10.0,
                    "date": "2026-11-20", "source": "test"})

    import skills.cvm.valuation.modes.ratios as rmod
    r = rmod.ratios("B3SA3")
    assert r["sources"]["financials"]["status"] == "ok", r["sources"]
    rt = r["ratios"]
    assert rt["market_cap"] == pytest.approx(53.5e9, rel=1e-6)
    assert rt["p_l"] == pytest.approx(9.8601, rel=1e-3)
    assert rt["p_vpa"] == pytest.approx(2.61336, rel=1e-3)
    assert rt["ev_ebitda"] == pytest.approx(6.1787, rel=1e-3)
    assert rt["lpa"] == pytest.approx(1.01421, rel=1e-3)
    # the fallback-register PT aliases ship too (divida_pl etc.)
    assert rt["divida_pl"] == pytest.approx(7_479 / 20_471, rel=1e-3)


# ── 5. The honest diagnosis + the sync/cache fixes behind it ─────────────────

def _diag_env(tmp_path, monkeypatch, *, mode):
    """One of the three failure states: 'sem_contas' (empresa row, zero
    contas), 'individuais' (consolidado=0 only), 'sem_match' (consolidated
    contas nothing matches)."""
    if mode == "sem_contas":
        _filer_env(tmp_path, monkeypatch, with_empresa=True)
        con = sqlite3.connect(str(tmp_path / "cvm" / "dfp.db"))
        con.execute("DELETE FROM contas")
        con.commit()
        con.close()
    elif mode == "individuais":
        _filer_env(tmp_path, monkeypatch, consolidado=0)
    else:  # sem_match — consolidated contas with nothing the stems know
        alien = [("9.9.9", "Whatever Total", 1.0)]
        _filer_env(tmp_path, monkeypatch, rows=alien, with_shares=False)

    # [v2.2.1.16] the price seam MOVED with the snapshot (see the full
    # chain test above) — the resolver's own two-tier chain is patched
    # AT SOURCE (skills.cvm.valuation.fetchers._get_price).
    import skills.cvm.valuation.modes.ratios as rmod
    monkeypatch.setattr(
        "skills.cvm.valuation.fetchers._get_price",
        lambda tk: {"status": "ok", "last_price": 10.0,
                    "date": "2026-11-20", "source": "test"})
    return rmod


def test_diagnosis_sem_contas(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="sem_contas")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert note.startswith("Financials unavailable: no data from "
                           "calculations engines")
    assert "SEM contas armazenadas" in note
    assert "sincronização incompleta/interrompida" in note


def test_diagnosis_apenas_individuais(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="individuais")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert "apenas demonstrações individuais" in note


def test_diagnosis_sem_match_lists_the_sample(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="sem_match")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert "nenhuma casou nos motores" in note
    assert "amostra:" in note
    assert "9.9.9 Whatever Total" in note      # the filer's real account


def test_dfp_and_itr_years_are_atomic(tmp_path, monkeypatch):
    """[v1.28.7] The old per-empresa conn.commit() could leave empresas
    WITHOUT contas when a year's parse died mid-flight (the state behind
    the misleading 'resolvida no DFP — sem contas nos motores'). Now
    nothing lands until the year-level commit: a second connection sees
    neither empresas nor contas before it."""
    row = {
        "CNPJ_CIA": "09.346.601/0001-25", "DENOM_CIA": "B3 S.A.",
        "CD_CVM": "1621", "GRUPO_DFP": "DF DEMONSTRAÇÃO DO RESULTADO",
        "CD_CONTA": "3.99.07", "DS_CONTA": "Resultado Líquido Consolidado",
        "VL_CONTA": "5426000000", "ORDEM_EXERC": "ÚLTIMO", "VERSAO": "1",
        "ESCALA_MOEDA": "UNIDADE", "ST_CONTA_FIXA": "S",
        "DT_INI_EXERC": "2024-01-01", "DT_FIM_EXERC": "2024-12-31",
    }
    from data_sources.cvm.dfp.sync_engine import _process_row as dfp_row
    from data_sources.cvm.itr.sync_engine import _process_row as itr_row

    def _run(fn, db):
        con = sqlite3.connect(str(db))
        con.row_factory = sqlite3.Row      # the sync reads row["id"]
        con.executescript(_SCHEMA)
        kwargs = ({"filing_period": {}} if fn is itr_row else {})
        return con, kwargs

    for mod_fn, name in ((dfp_row, "dfp"), (itr_row, "itr")):
        db = tmp_path / f"{name}.db"
        con, extra = _run(mod_fn, db)
        stored = mod_fn(con, dict(row), 2025, {}, {}, set(), **extra)
        con.commit()          # only the YEAR-level commit persists rows
        assert stored == 1
        witness = sqlite3.connect(str(db))
        assert witness.execute("SELECT COUNT(*) FROM empresas") \
            .fetchone()[0] == 1
        assert witness.execute("SELECT COUNT(*) FROM contas") \
            .fetchone()[0] == 1
        witness.close()

        # and WITHOUT the commit: a crash mid-year leaves NOTHING —
        # the atomicity guarantee the diagnosis now leans on.
        con2 = sqlite3.connect(str(db))
        con2.row_factory = sqlite3.Row
        con2.execute("DELETE FROM contas")
        con2.execute("DELETE FROM empresas")
        con2.commit()
        mod_fn(con2, dict(row), 2025, {}, {}, set(), **extra)
        witness2 = sqlite3.connect(str(db))
        assert witness2.execute("SELECT COUNT(*) FROM empresas") \
            .fetchone()[0] == 0, f"{name}: empresas must not persist pre-commit"
        assert witness2.execute("SELECT COUNT(*) FROM contas") \
            .fetchone()[0] == 0, f"{name}: contas must not persist pre-commit"
        witness2.close()
        con2.close()
        con.close()


def test_engine_fingerprint_carries_the_code_generation_tag(
        tmp_path, monkeypatch):
    """[v1.28.7] The engine cache's validity was data-only — a code
    upgrade that changes computed values (the D&A scope) left stale
    values served. Every engine fingerprint now carries the g2| code
    tag, so old untagged rows invalidate exactly once per upgrade."""
    _filer_env(tmp_path, monkeypatch)
    from data_sources import _cache
    assert _cache._ENGINE_GEN == "g4"  # [v2.2.1.16] the moeda-guard round
    assert _cache._PAYLOAD_GEN == "gen7"  # [v2.2.0.2] F2
    fp = _cache.get_current_fingerprint("revenue", "B3SA3")
    assert fp is not None and fp.startswith("g4|")



# ══════════════════════════════════════════════════════════════════════════
# FROM test_valuation.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_valuation.py — the valuation report area (the
# company page's Múltiplos surface + the ratios diagnosis).
#
# 1. MÚLTIPLOS MENOS COMUNS ([v1.26.1]) — the table became a colored
# heatmap (Métrica | Valor | Leitura; green/amber/red bands per
# direction, absence is not a verdict).
# 2. THE RATIOS DIAGNOSIS NOTE ([v1.28.6 fix 1] + [v1.28.7]) — when
# every engine misses, ratios() says WHY: the DFP probe separates
# the FOUR failure families.
#
# Run:  python -m pytest tests/webui/test_valuation.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. Múltiplos Menos Comuns — the colored heatmap ──────────────────────────

def test_less_common_is_heatmap_with_verdict_colors():
    from skills.cvm.valuation.report.multiples import build_multiples_sections
    ratios = {
        "price": 10.0,
        "apa": 0.80,             # ≤ 1      → green "Barata"
        "ppa": 4.00,             # > 3      → red "Muito alavancado"
        "rbpa": 2.00,            # 1..3     → amber "Na faixa"
        "a_p_inverse": 1.25,     # ≥ 1 (high) → green "Favorável"
        "financial_leverage": 2.00,  # 1.5..3 → amber "Alavancagem média"
        "p_vpa": 2.50,           # 1..3     → amber "Na faixa"
        # p_cg / p_db / price_to_tangible_book absent → "—"
    }
    secs = build_multiples_sections(ratios)
    mc = [s for s in secs if s.get("title") == "Múltiplos Menos Comuns"]
    assert len(mc) == 1
    mc = mc[0]
    assert mc["type"] == "heatmap"
    assert mc["columns"] == ["Métrica", "Valor", "Leitura"]
    rows = {r[0]["text"]: r for r in mc["rows"]}
    assert rows["P/Ativos"][1]["bg"] == "rgba(34,197,94,0.2)"
    assert rows["P/Ativos"][2]["text"] == "Barata"
    assert rows["P/Passivos"][1]["bg"] == "rgba(220,38,38,0.2)"
    assert rows["P/Passivos"][2]["text"] == "Muito alavancado"
    assert rows["P/RB"][1]["bg"] == "rgba(245,158,11,0.2)"
    assert rows["P/RB"][2]["text"] == "Na faixa"
    assert rows["A/P"][2]["text"] == "Favorável"
    assert rows["A/P"][1]["bg"] == "rgba(34,197,94,0.2)"
    assert rows["A/PL"][2]["text"] == "Alavancagem média"
    # missing metric → uncolored "—" (absence is not a verdict)
    assert rows["P/Tangible Book"][1]["text"] == "—"
    assert rows["P/Tangible Book"][1]["bg"] == ""
    # the metric label keeps the formula tooltip
    assert rows["P/Ativos"][0]["tooltip"]


# ── 2. The ratios diagnosis note ─────────────────────────────────────────────

def test_ratios_diagnosis_note():
    """When every engine misses, ratios() says WHY — the [v1.28.7] DFP
    probe separates the FOUR failure families: 'companhia não encontrada',
    'resolvida mas SEM contas armazenadas' (interrupted sync), 'apenas
    demonstrações individuais' (engines read consolidado=1) and 'contas
    presentes mas nenhuma casou' (with a DRE sample to report)."""
    src = (REPO / "skills" / "cvm" / "valuation" / "modes" / "ratios.py").read_text(encoding="utf-8")
    # The literals are line-wrapped — merge adjacent string literals
    # before matching, then check the stable prefix + each new suffix.
    flat = re.sub(r'"\s*\n\s*"', '', src)
    assert "Financials unavailable: no data from calculations engines" in flat
    assert "companhia não encontrada no DFP" in flat
    assert "resolvida no DFP — porém SEM contas armazenadas" in flat
    assert "sincronização incompleta/interrompida; sincronize DFP/ITR" in flat
    assert "apenas demonstrações individuais no DFP" in flat
    assert "os motores leem a versão consolidada" in flat
    assert "contas no DFP mas nenhuma casou nos motores" in flat
    assert "relate estas contas para mapearmos o template" in flat
    # the probe counts contas + consolidado and samples the DRE lines
    assert "COALESCE(SUM(c.consolidado), 0)" in src
    assert "ORDER BY length(c.codigo) ASC" in src


# ── 3. [v2.1.5] Red Flags — the dead-warning-branch round ────────────────────
#
# minimax VF-1 + mistral V3: the engines None-guard exactly the cases the
# Red Flags rows were written to flag (p_vpa with PL <= 0, roe with lucro
# <= 0, ev_ebitda/net_debt_ebitda/interest_coverage with EBITDA/EBIT <= 0),
# so the ⚠ branches were DEAD — the rows read "— Sem dado"/"✓ OK". The
# tests below pin the fixed rows over a hand-built distressed ratios dict
# (the ratios-mode seam mocked, the same philosophy as the valuation
# suite's engine fixtures).


_DISTRESSED = {
    "price": 2.0,
    "price_date": _date.today().isoformat(),
    "price_source": "cotahist",
    "total_shares": 1e9,
    "lpa": -2.5,                      # per-share loss present
    "lucro_liquido": -2.5e9,
    "patrimonio_liquido": -3e9,
    "ebit": -0.8e9,
    "ebitda": -0.5e9,
    "divida_bruta": 10e9,
    "caixa": 8e9,                     # net debt = +2e9
    "p_l": -5.0,                      # negative with lpa absent below
    "p_vpa": None,                    # ratios.py None-guards PL <= 0
    "roe": None,                      # registry None-guards lucro <= 0
    "ev_ebitda": None,                # registry None-guards EBITDA <= 0
    "net_debt_ebitda": None,          # registry None-guards EBITDA <= 0
    "divida_liquida_ebitda": -4.0,    # the TRAP: manual ratio, negative
    "interest_coverage": None,        # registry None-guards EBIT <= 0
    "current_ratio": 1.2,
    "altman_z": 0.5,
    "net_margin": -0.05,
    "fcf": -1e8,
    "dcf_margin_of_safety": 0.10,
}


def _red_flags(monkeypatch, ratios: dict) -> dict:
    """The Red Flags payload over a hand-built ratios dict (the
    ValuationService._ratios seam patched — deterministic, no DBs)."""
    from webui.services.valuation import ValuationService
    monkeypatch.setattr(ValuationService, "_ratios",
                        lambda self, tk: dict(ratios))
    payload = ValuationService()._build_red_flags("TEST4")
    assert payload.get("status") == "ok", payload.get("_error")
    return payload


def _rows(payload: dict) -> dict:
    """The Red Flags table rows keyed by the Verificação label."""
    sec = payload["sections"][0]
    return {row[0]: row for row in sec["rows"]}


def test_red_flags_negative_equity_warns(monkeypatch):
    """VF-1a — patrimonio_liquido <= 0 fires '⚠ Patrimônio negativo' (the
    old pvpa < 0 branch was dead: ratios.py None-guards p_vpa)."""
    rows = _rows(_red_flags(monkeypatch, _DISTRESSED))
    row = rows["P/VPA"]
    assert row[2] == "⚠ Patrimônio negativo"
    assert "R$" in str(row[1])          # the PL itself in the Leitura cell


def test_red_flags_negative_ebitda_with_net_debt(monkeypatch):
    """VF-1e — negative EBITDA with positive net debt reads '⚠ EBITDA ≤ 0
    com dívida líquida' — never the old '✓ OK' that the negative manual
    divida_liquida_ebitda (-4.0) produced against the > 3.0 threshold."""
    rows = _rows(_red_flags(monkeypatch, _DISTRESSED))
    assert rows["Dívida líquida / EBITDA"][2] == "⚠ EBITDA ≤ 0 com dívida líquida"


def test_red_flags_net_cash_negative_ebitda_not_leverage(monkeypatch):
    """VF-1e — negative EBITDA with NET CASH (net debt < 0) is 'sem
    sentido', not an over-leverage warning."""
    ratios = dict(_DISTRESSED, caixa=20e9)   # net debt = 10e9 - 20e9 < 0
    rows = _rows(_red_flags(monkeypatch, ratios))
    row = rows["Dívida líquida / EBITDA"]
    assert row[2] == "— Sem sentido (EBITDA não positivo)"
    assert not str(row[2]).startswith("⚠")


def test_red_flags_loss_rows_all_fire(monkeypatch):
    """VF-1b/1c/1d/1f — the prejuízo/EBITDA/EBIT warnings that the
    None-guarded ratios never delivered, in one pass."""
    ratios = dict(_DISTRESSED, lpa=None)     # the VF-1c "lpa absent" case
    rows = _rows(_red_flags(monkeypatch, ratios))
    assert rows["P/L"][2] == "— Sem sentido (prejuízo)"
    assert rows["ROE"][2] == "⚠ Prejuízo (ROE sem sentido)"
    assert rows["EV/EBITDA"][2] == "⚠ EBITDA negativo"
    assert rows["Cobertura de juros"][2] == "⚠ EBIT ≤ 0 (juros não cobertos)"


def test_red_flags_dcf_implausible_margin(monkeypatch):
    """VF-1g — a DCF margin of safety above 100% is its own warning
    ('modelo implausível'), not the blanket OK."""
    ratios = dict(_DISTRESSED, dcf_margin_of_safety=1.5)
    rows = _rows(_red_flags(monkeypatch, ratios))
    assert rows["Preço vs valor intrínseco (DCF)"][2] == \
        "⚠ Modelo implausível (margem > 100%)"


def test_red_flags_price_freshness_row(monkeypatch):
    """VF-2 — the Cotação row reads the price date: fresh (≤ 7 dias) =
    '✓ atualizada', stale = '⚠ Preço defasado (N dias)', absent = '— Sem
    cotação'; the payload carries price_date_br + price_source first-class."""
    fresh = _red_flags(monkeypatch, _DISTRESSED)
    rows = _rows(fresh)
    assert rows["Cotação"][2] == "✓ atualizada"
    assert rows["Cotação"][1].endswith("· COTAHIST")
    assert fresh["price_date_br"] == _date.today().strftime("%d/%m/%Y")
    assert fresh["price_source"] == "cotahist"

    stale_date = (_date.today() - _timedelta(days=30)).isoformat()
    stale = _red_flags(monkeypatch, dict(_DISTRESSED, price_date=stale_date))
    assert _rows(stale)["Cotação"][2] == "⚠ Preço defasado (30 dias)"

    absent = _red_flags(
        monkeypatch, dict(_DISTRESSED, price_date=None, price_source=None))
    assert _rows(absent)["Cotação"][2] == "— Sem cotação"
    assert absent["price_date_br"] is None


def test_red_flags_kpi_trio_sums(monkeypatch):
    """[v2.0.16/v2.0.17 contract, re-pinned for VF-2] Verificações =
    Com atenção + OK + Sem dado — the Cotação row's '✓ atualizada' counts
    as OK (startswith ✓), not as 'Sem dado'."""
    payload = _red_flags(monkeypatch, _DISTRESSED)
    rows = payload["sections"][0]["rows"]
    kpi = {k["label"]: int(k["value"]) for k in payload["kpis"]}
    assert kpi["Verificações"] == len(rows)
    assert kpi["Verificações"] == kpi["Com atenção"] + kpi["OK"] + kpi.get("Sem dado", 0)


# ── 4. [v2.1.5] Historical summary — percentile + current-block edges ───────
#
# mistral V6 + deepseek V3 (the historical half of the round; tested here
# because the historical test files stayed outside this round's edit set —
# the summary() seams are the registry MetricSpec history_fn mocks, the
# same pattern tests/skills/cvm/historical/test_historical.py uses).

def test_summary_percentile_above_all_history(monkeypatch):
    """A current ratio above every historical value reads the TOP of the
    range — percentile 100.0, not None ('—') nor (n-1)/n."""
    from skills.cvm.calculations._registry import METRICS
    from skills.cvm.historical.modes import summary as _summod
    from skills.cvm.historical.modes.summary import summary

    # keep the test hermetic/fast: no real sync-timestamp DB reads
    monkeypatch.setattr(_summod, "add_freshness", lambda r: r)
    series = [
        {"date": "2024-01-15", "price": 35.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 35.0 / (100e9 / 13e9)},
        {"date": "2024-02-15", "price": 36.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 36.0 / (100e9 / 13e9)},
        {"date": "2024-03-15", "price": 99.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 99.0 / (100e9 / 13e9)},
    ]
    monkeypatch.setattr(METRICS["lpa"], "history_fn",
                        lambda c, d_from, d_to: series)
    r = summary(company="PETR4")
    assert r["status"] == "ok"
    assert r["percentile"] == 100.0
    assert r["interpretation"] == "expensive (above 75th percentile of history)"


def test_summary_current_block_single_row(monkeypatch):
    """The current block (date + per-share + price + ratio) comes from the
    LAST row with a valid ratio — not from a later series[-1] row whose
    ratio is invalid (prejuízo quarter → pe None)."""
    from skills.cvm.calculations._registry import METRICS
    from skills.cvm.historical.modes import summary as _summod
    from skills.cvm.historical.modes.summary import summary

    # keep the test hermetic/fast: no real sync-timestamp DB reads
    monkeypatch.setattr(_summod, "add_freshness", lambda r: r)
    series = [
        {"date": "2024-01-15", "price": 35.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 35.0 / (100e9 / 13e9)},
        {"date": "2024-02-15", "price": 36.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 36.0 / (100e9 / 13e9)},
        # a LATER row whose ratio is invalid — the current block must not
        # take its date/price/lpa
        {"date": "2024-03-15", "price": 40.0, "ttm_earnings": -5e9,
         "shares": 13e9, "lpa": -5e9 / 13e9, "pe": None},
    ]
    monkeypatch.setattr(METRICS["lpa"], "history_fn",
                        lambda c, d_from, d_to: series)
    r = summary(company="PETR4")
    assert r["status"] == "ok"
    assert r["current"]["date"] == "2024-02-15"
    assert r["current"]["price"] == 36.0
    # the engine-key "lpa" overwrite (raw series value) is pre-existing
    # behavior — what matters is that it comes from the 02-15 row
    # (100e9/13e9 ≈ 7.69), NOT the invalid tail row (-5e9/13e9 < 0)
    assert r["current"]["lpa"] == 100e9 / 13e9
    assert r["current"]["pe"] == round(36.0 / (100e9 / 13e9), 4)



# ── [v2.1.6] THE SUSTAINABILITY PAYOUT + THE UNIT CLASSIFICATION ────────────

def test_v2116_sustainability_computes_payout_locally(monkeypatch):
    """[v2.1.6] mistral 1 — the dead `payout` key. The ratios dict NEVER
    carries "payout" (it is only an ALIAS of the dpa metric in the
    registry — compute_all_ratios emits canonical names only), so the
    old `r.get("payout")` was structurally always None and the 🌱
    Sustentabilidade screen read "Sem dados" forever. The payout is
    computed locally now — exactly like the Red Flags Payout row:
    payout = DPA ÷ LPA (None when LPA ≤ 0)."""
    from webui.services.valuation import ValuationService
    svc = ValuationService()
    monkeypatch.setattr(
        ValuationService, "_fingerprint", staticmethod(lambda tk: None))
    monkeypatch.setattr(
        svc, "_ratios",
        lambda tk: {"dpa": 1.20, "lpa": 4.00, "lucro_liquido": 40e9,
                    "fco": 50e9})
    out = svc._build_sustainability("PETR4")
    assert out["payout"] == pytest.approx(0.30)
    assert out["payout_br"]
    assert out["badge"] == "verde"
    assert out["distribuicao_est"] == pytest.approx(12e9)
    assert out["cobertura_fco"] == pytest.approx(0.24)
    # LPA missing/zero → payout None (meaningless), badge None
    monkeypatch.setattr(svc, "_ratios", lambda tk: {"dpa": 1.2,
                                                     "lpa": None})
    out2 = svc._build_sustainability("PETR4")
    assert out2["payout"] is None
    assert out2["badge"] is None


def test_v2116_unit_guard_reads_the_bdi_class(cotahist_db):
    """[v2.1.6] minimax 1 + openai 6 — the suffix heuristic ("ends with
    11" = UNIT) blanked the valuation of EVERY FII and ETF (the "11"
    ending is shared by Units, FIIs AND ETFs). The BDI classification
    decides: a FII (bdi 12) and an ETF (bdi 14) keep their legitimate
    price × shares market cap; a TRUE unit (bdi 2 + spec UNT — KLBN11)
    still refuses it (the FRE count is issuer-wide ON+PN, ~3–5× the
    basket)."""
    import sqlite3
    from data_sources.b3.cotahist import query_engine as qe
    conn = sqlite3.connect(str(cotahist_db))
    # a FII (bdi 12, CI) and a TRUE unit (bdi 2, UNT) and an ETF (bdi 14)
    for sym, bdi, spec in (("HGBS11", 12, "CI"), ("KLBN11", 2, "UNT"),
                           ("BOVA11", 14, "CI"), ("PETR4", 2, "PN")):
        conn.execute(
            "INSERT INTO cotahist (regtype, refdate, symbol, bdi_code,"
            " market_type, corp_name, spec_code, close, volume)"
            " VALUES (10, '2026-06-20', ?, ?, 10, 'X', ?, 10.0, 1000.0)",
            (sym, bdi, spec))
    conn.commit()
    conn.close()
    qe._INSTRUMENT_CACHE.clear()
    ic_fii = qe.instrument_class("HGBS11")
    ic_unit = qe.instrument_class("KLBN11")
    ic_etf = qe.instrument_class("BOVA11")
    ic_acao = qe.instrument_class("PETR4")
    assert ic_fii["kind"] == "FII" and ic_fii["is_unit"] is False
    assert ic_etf["kind"] == "ETF" and ic_etf["is_unit"] is False
    assert ic_acao["kind"] == "Ação" and ic_acao["is_unit"] is False
    assert ic_unit["kind"] == "Ação" and ic_unit["is_unit"] is True
    # the shares engine refuses TRUE units only (the one guard the whole
    # per-share/market-cap family rides — FIIs keep their count)
    from skills.cvm.calculations.engines.shares import _unit_refused
    assert _unit_refused("KLBN11") is True
    assert _unit_refused("HGBS11") is False
    assert _unit_refused("BOVA11") is False
    assert _unit_refused("PETR4") is False
    qe._INSTRUMENT_CACHE.clear()


def test_v2116_ratios_mode_unit_detection_source():
    """[v2.1.6] the UNIT guard consults the BDI classifier (with the
    suffix fallback only when cotahist has no rows). [v2.2.1.16] the
    ratios mode's verdict moved INTO the snapshot resolver — the mode
    reads snap["unit_ticker"] (the resolver's own instrument_class read)
    instead of classifying locally."""
    snap = (REPO / "skills" / "cvm" / "calculations" / "snapshot.py").read_text(
        encoding="utf-8")
    # the resolver consults the BDI classifier (suffix fallback first,
    # the classification replaces it when cotahist knows the ticker)
    assert ("from data_sources.b3.cotahist.query_engine import "
            "instrument_class") in snap
    assert "out[\"unit_ticker\"] = bool(ic.get(\"is_unit\"))" in snap
    # the ratios mode rides the SNAPSHOT's verdict (never its own
    # classifier call — ONE basis per response)
    src = (REPO / "skills" / "cvm" / "valuation" / "modes" /
           "ratios.py").read_text(encoding="utf-8")
    flat = re.sub(r'"\s*\n\s*"', '', src)
    assert "unit_ticker = snap.get(\"unit_ticker\")" in flat
    # the registry path guards too (the Red Flags EV/EBITDA row)
    ev = (REPO / "skills" / "cvm" / "calculations" / "metrics" /
          "ev_ebitda.py").read_text(encoding="utf-8")
    assert "instrument_class" in ev



# ══════════════════════════════════════════════════════════════════════════
# FROM test_historical.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_historical.py — the Histórico tab area (the
# per-company historical percentile dashboard).
#
# Focused (the user's v1.24 ask: "no need to worry too much about the
# tests, just add important ones if really needed"). HAND-COMPUTED values
# (the v1.22.1 discipline):
#
# 1.  METRIC DEFS integrity — 18 metrics, unique names, valid
# directions/categories, KPI + chart rosters ⊆ defs.
# 2.  _verdict — the direction-aware coloring: P/L 93º = "Cara vs
# histórico" RED (low is favorable, high percentile = bad) vs
# ROE 90º = "Acima da faixa" GREEN (high is favorable) vs
# Dívida/PL 10º = "Abaixo da faixa" GREEN (low = good). This is
# the fix the static dashboard's language lacked (it said "cheap"
# for ANY low percentile — nonsense for ROE/DY).
# 3.  _month_end — month-end downsampling keeps the LAST valid
# observation per month, skips None, sorts.
# 4.  THE HEATMAP — P/L fixture (series 5,6,7,8,10 → quartiles
# 5/6/7/8/10 via the REAL compute_quartiles): row = label+tooltip,
# Atual "10,00" colored by the 80º verdict, Percentil "80,0º",
# Leitura "Cara vs histórico"; the degraded metric (error summary)
# renders "—"/"—".
# 5.  THE BAND CHART — datasets [Faixa (fill '+1', visible), Faixa máx
# (hideLegend), Mediana (dashed), the metric]; labels YYYY-MM; pct
# metrics ship ×100 + tooltipUnit "%" (no double-scaling — the
# 2294,00% bug).
# 6.  TREND MATH — Δ = (atual − média)/média: (10−8)/8 = +25,00%,
# (10−12)/12 = −16,67%, (10−15)/15 = −33,33%.
# 7.  LEVERAGE ADVANCED — patched WACC/DuPont/Altman: "15,89%",
# "22,94%", "2.42 (Cinza)".
# 8.  PAYLOAD CONTRACT — overview {kpis 6, heatmap, trend COLLAPSED},
# valuation 4 charts + trend, degradation → _error.
# 9.  HTTP — the generic /sections/historical:{overview,valuation}
# endpoint + the tab shell fragment + the page route.
#
# Run:  python -m pytest tests/webui/test_historical.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── the mocked seam ─────────────────────────────────────────────────────────
# The service imports summary/resolve_metric/compute_quartiles INSIDE its
# methods (the valuation-service pattern) — patching the source modules
# covers every call site. compute_quartiles stays REAL (hand-checkable).

class _Spec(SimpleNamespace):
    """The MetricSpec subset the service touches."""
    def __init__(self, ratio_key, history_fn, allow_negative=False):
        super().__init__(
            ratio_key=ratio_key, history_fn=history_fn,
            allow_negative=allow_negative, name=ratio_key,
            ratio_label=ratio_key, per_share_key=None,
            per_share_label=None,
        )


# P/L daily series across 3 months — month-ends 6.0 / 8.0 / 10.0.
# compute_quartiles([5,6,7,8,10]) = min 5, p25 6, mediana 7, p75 8, máx 10.
_PL_SERIES = [
    {"date": "2026-01-05", "pe": 5.0},
    {"date": "2026-01-28", "pe": 6.0},
    {"date": "2026-02-10", "pe": 7.0},
    {"date": "2026-02-25", "pe": 8.0},
    {"date": "2026-03-15", "pe": 10.0},
]
_PL_SUMMARY = {
    "status": "ok",
    "current": {"date": "2026-03-15", "pe": 10.0},
    "averages": {"1y": 8.0, "3y": 12.0, "5y": 15.0},
    "percentile": 80.0,
    "data_points": 60,
}

# Dividend Yield — a pct, high-is-favorable metric. Fractions, as the
# real engines emit them (0.05 = 5%). Series has a None (skipped).
_DY_SERIES = [
    {"date": "2026-01-20", "dy": 0.03},
    {"date": "2026-01-31", "dy": 0.04},
    {"date": "2026-02-15", "dy": None},
    {"date": "2026-02-27", "dy": 0.045},
    {"date": "2026-03-15", "dy": 0.05},
]
_DY_SUMMARY = {
    "status": "ok",
    "current": {"date": "2026-03-15", "dy": 0.05},
    "averages": {"1y": 0.04, "3y": 0.045, "5y": 0.05},
    "percentile": 90.0,
    "data_points": 61,
}

_ERROR_SUMMARY = {"status": "error", "error": "boom"}


def _fake_summary(company="", metric="lpa", months=60):
    """Dispatch table: lpa/dpa hand-fixtures; inventory_turnover fails
    (the degraded row); everything else a generic ok."""
    if metric == "lpa":
        return dict(_PL_SUMMARY)
    if metric == "dpa":
        return dict(_DY_SUMMARY)
    if metric == "inventory_turnover":
        return dict(_ERROR_SUMMARY)
    pct = hmod._METRICS_BY_NAME[metric][2] == "pct"
    cur = 0.10 if pct else 10.0
    return {
        "status": "ok",
        "current": {"date": "2026-03-15", "x": cur},
        "averages": {"1y": cur, "3y": cur, "5y": cur},
        "percentile": 50.0,
        "data_points": 60,
    }


def _fake_compute_summary(series, spec, date_from="", date_to="",
                         allow_negative=None):
    """[v2.1.6] the ONE-SERIES refactor's mocked seam: _build no longer
    calls summary() — it walks spec.history_fn once and feeds
    compute_summary() the same rows. The fixture patches
    compute_summary now (same dispatch, same hand values — the section
    builders still test against the fixtures; quartiles stay REAL).
    Dispatches on the METRIC name (the specs built by
    _fake_resolve_metric carry it — see the spec builder)."""
    return _fake_summary(metric=getattr(spec, "name", "x"))


def _fake_history(company, date_from, date_to):
    """One series per metric kind (ratio / pct), keyed by closure."""
    def fn(_company, _from, _to):
        return list(series)
    return fn


def _fake_resolve_metric(name):
    # [v2.1.6] the spec carries the METRIC name (compute_summary's
    # mocked seam dispatches on it — the ratio_key alone can't tell
    # lpa's "pe" from a generic "x" apart).
    if name == "lpa":
        s = _Spec("pe", lambda c, f, t: list(_PL_SERIES))
    elif name == "dpa":
        s = _Spec("dy", lambda c, f, t: list(_DY_SERIES))
    else:
        pct = hmod._METRICS_BY_NAME[name][2] == "pct" if name in \
            hmod._METRICS_BY_NAME else False
        base = 0.10 if pct else 10.0
        series = [
            {"date": "2026-01-10", "x": base},
            {"date": "2026-01-31", "x": base},
            {"date": "2026-02-12", "x": base * 1.1},
            {"date": "2026-02-27", "x": base * 1.1},
            {"date": "2026-03-15", "x": base * 1.2},
        ]
        s = _Spec("x", lambda c, f, t: list(series))
    s.name = name
    return s


@pytest.fixture()
def mocked(monkeypatch):
    """Patch the summary/resolve_metric seam + the advanced trio.
    [WebUI v2.0.3] The persistent payload cache is DISABLED here
    (fingerprint None): the mocked builds must never read — nor
    POISON — the real engine_cache.db rows, and the assertions target
    the mocked values, not a cached copy."""
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    # [v2.1.6] the seam moved with the one-series refactor: _build
    # imports compute_summary (not summary) — the fixture patches the
    # seam _build actually reads.
    monkeypatch.setattr(summod, "compute_summary", _fake_compute_summary)
    monkeypatch.setattr(regmod, "resolve_metric", _fake_resolve_metric)
    import skills.cvm.calculations.metrics.wacc as wmod
    import skills.cvm.calculations.metrics.dupont as dmod
    import skills.cvm.calculations.metrics.altman_z as amod
    monkeypatch.setattr(wmod, "wacc_at", lambda c, d: 0.1589)
    monkeypatch.setattr(dmod, "dupont_at", lambda c, d: 0.2294)
    monkeypatch.setattr(amod, "altman_z_at", lambda c, d: 2.42)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    return HistoricalService()


# ── 1. metric defs integrity ────────────────────────────────────────────────

def test_metric_defs_integrity():
    assert len(_METRIC_DEFS) == 18
    names = [m[0] for m in _METRIC_DEFS]
    assert len(names) == len(set(names))
    assert all(m[3] in hmod._CATEGORY_LABELS for m in _METRIC_DEFS)
    assert all(m[4] in ("low", "high") for m in _METRIC_DEFS)
    assert all(m[2] in ("ratio", "pct") for m in _METRIC_DEFS)
    # [v1.28.10] ROA sits right after ROIC (the heatmap order) and
    # rides the profitability roster (its own chart + trend row)
    assert names.index("roa") == names.index("roic") + 1
    assert "roa" in hmod._PROFIT_CHARTS
    assert hmod._PROFIT_CHARTS.index("roa") == \
        hmod._PROFIT_CHARTS.index("roic") + 1
    assert hmod._METRICS_BY_NAME["roa"] == \
        ("roa", "ROA", "pct", "profitability", "high")
    # every roster ⊆ defs
    for n, _l in hmod._KPI_METRICS:
        assert n in hmod._METRICS_BY_NAME
    for roster in (hmod._VALUATION_CHARTS, hmod._PROFIT_CHARTS,
                   hmod._LEVERAGE_CHARTS):
        assert all(n in hmod._METRICS_BY_NAME for n in roster)
    # the P/L family reads low; the returns family reads high
    assert hmod._METRICS_BY_NAME["lpa"][4] == "low"
    assert hmod._METRICS_BY_NAME["dpa"][4] == "high"
    assert hmod._METRICS_BY_NAME["debt_equity"][4] == "low"
    assert hmod._METRICS_BY_NAME["roe"][4] == "high"


# ── 2. _verdict — the direction-aware coloring ─────────────────────────────

def test_verdict_direction_aware():
    v = HistoricalService._verdict
    # P/L (low + valuation): the Barata/Cara language.
    assert v("low", 10.0, True) == ("Barata vs histórico", _GOOD)
    assert v("low", 90.0, True) == ("Cara vs histórico", _BAD)
    assert v("low", 50.0, True) == ("Na faixa", _NEUTRAL)
    # ROE (high): high percentile is the GOOD side.
    assert v("high", 90.0, False) == ("Acima da faixa", _GOOD)
    assert v("high", 10.0, False) == ("Abaixo da faixa", _BAD)
    # Dívida/PL (low, non-valuation): low percentile is good, but the
    # language is faixa-based, not price-based.
    assert v("low", 10.0, False) == ("Abaixo da faixa", _GOOD)
    assert v("low", 90.0, False) == ("Acima da faixa", _BAD)
    # boundaries: exactly 25 / 75 land in the extremes
    assert v("low", 25.0, True)[1] == _GOOD
    assert v("low", 75.0, True)[1] == _BAD
    assert v("high", 75.0, False)[1] == _GOOD
    # missing percentile
    assert v("low", None, True) == ("—", ("", ""))


# ── 3. month-end downsampling ───────────────────────────────────────────────

def test_month_end():
    out = HistoricalService._month_end(_PL_SERIES, "pe")
    assert out == [("2026-01-28", 6.0), ("2026-02-25", 8.0),
                   ("2026-03-15", 10.0)]
    # None values skip (the DY fixture's 2026-02-15)
    dy = HistoricalService._month_end(_DY_SERIES, "dy")
    assert dy == [("2026-01-31", 0.04), ("2026-02-27", 0.045),
                  ("2026-03-15", 0.05)]
    assert HistoricalService._month_end([], "pe") == []
    # [v2.1.6] deepseek 3 — a month whose LAST row is invalid KEEPS its
    # slot with a None (the chart axis preserves the calendar; the line
    # breaks instead of connecting through a loss quarter)
    assert HistoricalService._month_end([{"date": "2026-01-01",
                                          "pe": None}], "pe") == \
        [("2026-01-01", None)]


# ── 4+5+6. the payload builders ─────────────────────────────────────────────

def test_overview_payload(mocked):
    r = mocked.overview("PETR4")
    assert r["status"] == "ok"
    assert len(r["kpis"]) == 6
    kpi = {k["label"]: k["value"] for k in r["kpis"]}
    assert kpi["P/L"] == "10,00"          # ratio → num
    assert kpi["Dividend Yield"] == "5,00%"  # pct → ×100 ONCE
    assert all(k.get("tooltip") for k in r["kpis"])

    hm = r["sections"][0]
    assert hm["type"] == "heatmap"
    assert hm["title"] == "Heatmap de Valoração — Indicadores Coloridos"
    assert len(hm["rows"]) == 18
    rows = {row[0]["text"]: row for row in hm["rows"]}
    pl = rows["P/L"]
    # col 0 = {text, tooltip}; quartiles hand-checked (5/6/7/8/10)
    assert pl[0] == {"text": "P/L", "tooltip": pl[0]["tooltip"]}
    assert pl[0]["tooltip"]  # the formula tooltip is present
    # [v2.0.10] the numeric cells carry value_num + spec (the 5A xlsx
    # sheet writes numbers now — the export's numeric pair rides the
    # cell; the page keeps reading text/bg/color).
    # [v2.1.6] the Atual cell carries the reading-date tooltip now
    # ("P/L de 15/03/2026" — a stale ITR no longer reads as current)
    assert pl[1] == {"text": "10,00", "bg": _BAD[0], "color": _BAD[1],
                     "value_num": 10.0, "spec": "num",
                     "tooltip": pl[1]["tooltip"]}
    assert "15/03/2026" in pl[1]["tooltip"]
    # [v2.0.10] the quartile cells carry value_num + spec too (all
    # numeric cells do — the 5A export writes the numbers).
    assert [pl[i]["text"] for i in (2, 3, 4, 5, 6)] == \
        ["5,00", "6,00", "7,00", "8,00", "10,00"]
    assert [pl[i]["value_num"] for i in (2, 3, 4, 5, 6)] == \
        [5.0, 6.0, 7.0, 8.0, 10.0]
    assert pl[7]["text"] == "80,0º"
    assert pl[8] == {"text": "Cara vs histórico", "bg": _BAD[0],
                     "color": _BAD[1]}
    # DY — pct ×100 once, high direction → GREEN at 90º
    dy = rows["Dividend Yield"]
    # value_num carries the RAW fraction (0.05) — excel_format("pct")
    # renders ×100 in the cell (5,00%), the apply_fmt contract.
    assert dy[1] == {"text": "5,00%", "bg": _GOOD[0], "color": _GOOD[1],
                     "value_num": 0.05, "spec": "pct",
                     "tooltip": dy[1]["tooltip"]}
    assert "15/03/2026" in dy[1]["tooltip"]
    assert dy[8]["text"] == "Acima da faixa"
    # the degraded metric renders dashes, no crash
    inv = rows["Giro Estoque"]
    assert inv[1]["text"] == "—"
    assert inv[8]["text"] == "—"
    # [v1.28.10] ROA — right after ROIC on the heatmap, the generic
    # pct mock (current 0.10, percentil 50) → neutral "Na faixa"
    assert list(rows).index("ROA") == list(rows).index("ROIC") + 1
    assert rows["ROA"][1] == {"text": "10,00%", "bg": _NEUTRAL[0],
                              "color": _NEUTRAL[1],
                              "value_num": 0.1, "spec": "pct",
                              "tooltip": rows["ROA"][1]["tooltip"]}
    assert "15/03/2026" in rows["ROA"][1]["tooltip"]
    assert rows["ROA"][8]["text"] == "Na faixa"

    # the trend table — COLLAPSED (the v1.23 convention), Δ hand-checked
    tr = r["sections"][1]
    assert tr["collapsed"] is True
    assert len(tr["rows"]) == 18
    tpl = [row for row in tr["rows"]
           if (row[0]["text"] if isinstance(row[0], dict) else row[0])
           == "P/L"][0]
    # [WebUI v2.0.4] the Atual cell wears its ladder chip — the P/L
    # current 10.0 lands on the pl-psr hill's blue band (inclusive edge)
    assert tpl[1] == {"text": "10,00",
                      "chip": {"bg": "#B6CFF7", "color": "#000",
                               "range": "5 < X ≤ 10 — Faixa de valor"}}
    assert tpl[2] == "8,00"
    assert tpl[3] == "+25,00%"      # (10−8)/8
    assert tpl[4] == "12,00"
    assert tpl[5] == "-16,67%"      # (10−12)/12
    assert tpl[6] == "15,00"
    assert tpl[7] == "-33,33%"      # (10−15)/15
    assert "note" in tr


def test_trend_atual_column_wears_the_ladders(mocked):
    """[WebUI v2.0.4] The user's ask: "apply color schemes to tables
    on those pages Atual column" — every Tendência table's Atual cell
    chips through its metric's ladder. [WebUI v2.0.5] The leftover-family
    note retired: Dívida/PL · Cobertura Juros · Giro Ativo · COE · Beta
    gained the leverage/efficiency family chips (the fundamentos round)
    — no metric renders a plain cell anymore."""
    r = mocked.overview("PETR4")
    tr = next(s for s in r["sections"] if s.get("collapsed"))
    cells = {(row[0]["text"] if isinstance(row[0], dict) else row[0]): row[1]
             for row in tr["rows"]}
    # P/L 10.0 → the pl-psr hill's blue top (inclusive edge)
    assert cells["P/L"] == {"text": "10,00",
                             "chip": {"bg": "#B6CFF7", "color": "#000",
                                      "range": "5 < X ≤ 10 — Faixa de valor"}}
    # DY 0.05 → the yield ladder reads the fraction
    dy = cells["Dividend Yield"]
    assert dy["text"] == "5,00%"
    assert dy["chip"]["bg"]          # the yield band (whatever its hue)
    # the generic pct mock (0.10) → the profitability ladder's 0,05–0,10
    # "Baixo" band (0,10 is the band's inclusive edge) — [v1.28.9] note:
    # #D9EAD3 sage, not the 0,10–0,20 "Razoável" #C9DAF8
    assert cells["ROE"]["chip"]["bg"] == "#D9EAD3"
    assert cells["ROIC"]["chip"]["bg"] == "#D9EAD3"
    assert cells["ROA"]["chip"]["bg"] == "#D9EAD3"
    # the margins ladder (0.10 falls inside the (0, 0.10] creme band)
    assert cells["Marg. Bruta"]["chip"]["bg"] == "#FCE8B2"
    assert cells["Marg. Líquida"]["chip"]["bg"] == "#FCE8B2"
    # the growth keys (0.10 → the margins ladder via growth_chip)
    assert cells["Cresc. Receita"]["chip"]["bg"] == "#FCE8B2"
    assert cells["Cresc. Lucro"]["chip"]["bg"] == "#FCE8B2"
    # the generic ratio mock (10.0) on the multiples families
    assert cells["P/VPA"]["chip"]["bg"] == "#E8B9BC"   # pvp > 6 pink
    assert cells["EV/EBITDA"]["chip"]["bg"] == "#FCE8B2"  # 8–10 creme
    assert cells["Dív. Líq./EBITDA"]["chip"]["bg"] == "#F2C7C9"  # >5,5 pink
    # [WebUI v2.0.5] the formerly family-less rows — the leverage +
    # efficiency families (the generic ratio mock 10.0 / pct mock 0.10)
    assert cells["Dívida/PL"] == {"text": "10,00",
                                  "chip": {"bg": "#F2C7C9", "color": "#000",
                                           "range": "X > 2,5 — Excessiva"}}
    assert cells["Cobertura Juros"]["chip"] == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "5 < X ≤ 20 — Confortável"}
    assert cells["Giro Ativo"]["chip"] == {
        "bg": "#C6DBF5", "color": "#000", "range": "X > 1 — Eficiente"}
    assert cells["COE (CAPM)"]["chip"] == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "0,08 < X ≤ 0,12 — Típico"}
    assert cells["Beta (5A)"]["chip"] == {
        "bg": "#F2C7C9", "color": "#000",
        "range": "X > 1,5 — Muito agressivo"}
    # the degraded metric renders the plain dash
    assert cells["Giro Estoque"] == "—"


def test_valuation_band_charts(mocked):
    r = mocked.valuation("PETR4")
    assert r["status"] == "ok"
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    assert [c["title"] for c in charts] == \
        ["P/L — 5A", "P/VPA — 5A", "EV/EBITDA — 5A", "Dividend Yield — 5A"]
    pl = charts[0]["chart_data"]
    assert pl["type"] == "line"
    assert pl["data"]["labels"] == ["2026-01", "2026-02", "2026-03"]
    ds = pl["data"]["datasets"]
    assert len(ds) == 4
    assert ds[0]["label"] == "Faixa 5A (mín–máx)"
    assert ds[0]["data"] == [5.0, 5.0, 5.0]
    assert ds[0]["fill"] == "+1"
    assert not ds[0].get("hideLegend")
    assert ds[1]["label"] == "Faixa máx"
    assert ds[1]["data"] == [10.0, 10.0, 10.0]
    assert ds[1]["hideLegend"] is True      # the single-legend trick
    assert ds[2]["label"] == "Mediana 5A"
    assert ds[2]["data"] == [7.0, 7.0, 7.0]
    assert ds[2]["borderDash"] == [6, 4]
    assert ds[3]["label"] == "P/L"
    assert ds[3]["data"] == [6.0, 8.0, 10.0]  # month-ends
    assert ds[3]["borderColor"] == "#0d9488"
    # ratio chart: NO tooltipUnit, NO ×100
    assert "options" not in pl or "tooltipUnit" not in (pl.get("options")
                                                        or {})
    # the pct chart ships ×100 + tooltipUnit "%"
    dy = charts[3]["chart_data"]
    assert dy["options"]["tooltipUnit"] == "%"
    assert dy["data"]["datasets"][3]["data"] == [4.0, 4.5, 5.0]
    # trend subset follows the charts (4 metrics, not collapsed)
    tr = r["sections"][-1]
    assert len(tr["rows"]) == 4
    assert not tr.get("collapsed")


def test_profitability_carries_roa(mocked):
    """[v1.28.10] The Rentabilidade e Crescimento subtab carries ROA —
    its own band chart right after ROIC's + the trend table row after
    ROIC's (the generic pct mock: series month-ends 0.10/0.11/0.12 →
    ×100 once → 10.0/11.0/12.0)."""
    r = mocked.profitability("PETR4")
    assert r["status"] == "ok"
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    titles = [c["title"] for c in charts]
    assert titles.index("ROA — 5A") == titles.index("ROIC — 5A") + 1
    roa = next(c for c in charts if c["title"] == "ROA — 5A")
    assert roa["chart_data"]["options"]["tooltipUnit"] == "%"
    ds = roa["chart_data"]["data"]["datasets"]
    assert ds[3]["label"] == "ROA"
    assert ds[3]["data"] == [10.0, 11.0, 12.0]
    # the trend table carries the ROA row, right after ROIC's
    tr = r["sections"][-1]
    labels = [row[0]["text"] for row in tr["rows"]]
    assert labels.index("ROA") == labels.index("ROIC") + 1


def test_leverage_advanced(mocked):
    r = mocked.leverage("PETR4")
    assert r["status"] == "ok"
    adv = [s for s in r["sections"] if s.get("title") == "Avançado (hoje)"]
    assert len(adv) == 1
    rows = {row[0]: row for row in adv[0]["rows"]}
    assert rows["WACC"][1] == "15,89%"
    assert rows["DuPont ROE"][1] == "22,94%"
    assert rows["Altman Z-Score"][1] == "2.42 (Cinza)"
    # 5 charts + trend + advanced
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    assert len(charts) == 5


def test_degradation_all_metrics_fail(monkeypatch):
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    monkeypatch.setattr(summod, "summary",
                        lambda **kw: dict(_ERROR_SUMMARY))
    monkeypatch.setattr(regmod, "resolve_metric",
                        lambda n: _Spec("x", lambda c, f, t: []))
    # [WebUI v2.0.4] The mocked fixture's own rule, applied here too: the
    # persistent payload cache is DISABLED (_fingerprint → None) — a
    # real fingerprint would READ a cached row (the degradation assertions
    # then see real data) and, worse, POISON the real cache with the
    # all-dashes overview build (status ok, so it stores). The latent
    # v2.0.3 gap surfaced when the sandbox DB carried a matching row.
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = HistoricalService()
    r = svc.overview("PETR4")
    # heatmap + trend still render (all-— rows); the chart subtabs error.
    assert r["status"] == "ok"
    v = svc.valuation("PETR4")
    assert "_error" in v and "valuation" in v["_error"]


def test_cache_shared_across_subtabs(mocked):
    mocked.overview("PETR4")
    assert "PETR4" in mocked._cache
    # the second subtab reuses the SAME build (fresh instance data, no
    # re-summary calls — prove via a call counter).
    import skills.cvm.historical.modes.summary as summod
    calls = {"n": 0}
    real = summod.summary
    def counting(**kw):
        calls["n"] += 1
        return _fake_summary(**kw)
    summod.summary = counting
    try:
        mocked.valuation("PETR4")
        assert calls["n"] == 0      # 100% cache hit
    finally:
        summod.summary = real


# ── 8b. [WebUI v2.0.3] the persistent payload cache ─────────────────────────

def test_persistent_payload_cache_roundtrip(tmp_path, monkeypatch):
    """[WebUI v2.0.3] The every-visit rebuild fix: the 4 subtab payloads
    ride webui_payloads (the valuation pattern). A second call with the
    SAME fingerprint = ONE SQLite row read (no rebuild); a changed
    fingerprint (new demonstração/cotação) = miss + rebuild; a None
    fingerprint skips the cache entirely."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "sections": [
            {"type": "table", "title": "x", "columns": ["a"],
             "rows": [["1"]]}]}

    monkeypatch.setattr(HistoricalService, "_build_overview", fake_build)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = HistoricalService()
    r1 = svc.overview("PETR4")
    assert calls["n"] == 1
    assert "cache_note" not in r1          # fresh build — no note
    r2 = svc.overview("PETR4")
    assert calls["n"] == 1                 # HIT — one row read, no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["sections"][0]["title"] == "x"   # the payload roundtrips
    # the changed fingerprint (new filing/quote synced) → miss → rebuild
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r3 = svc.overview("PETR4")
    assert calls["n"] == 2
    assert "cache_note" not in r3
    # each subtab rides its OWN namespace (overview ≠ valuation rows)
    monkeypatch.setattr(HistoricalService, "_build_valuation", fake_build)
    svc.valuation("PETR4")
    assert calls["n"] == 3                 # a separate namespace = a miss
    svc.valuation("PETR4")
    assert calls["n"] == 3                 # …which then hits


def test_persistent_payload_cache_no_fingerprint(tmp_path, monkeypatch):
    """Fingerprint unresolvable (nothing synced yet) → every call builds,
    nothing crashes, nothing is stored."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    calls = {"n": 0}

    def fake_build(self, tk, view="full"):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "sections": []}

    monkeypatch.setattr(HistoricalService, "_build_leverage", fake_build)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = HistoricalService()
    svc.leverage("PETR4")
    svc.leverage("PETR4")
    assert calls["n"] == 2                 # never cached


# ── 9. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    # memory_root isolated (the v1224/v123 recipe — an app boot against
    # the real memory_db leaves global state that breaks other suites).
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    import skills.cvm.calculations.metrics.wacc as wmod
    import skills.cvm.calculations.metrics.dupont as dmod
    import skills.cvm.calculations.metrics.altman_z as amod
    monkeypatch.setattr(summod, "summary", _fake_summary)
    monkeypatch.setattr(regmod, "resolve_metric", _fake_resolve_metric)
    monkeypatch.setattr(wmod, "wacc_at", lambda c, d: 0.1589)
    monkeypatch.setattr(dmod, "dupont_at", lambda c, d: 0.2294)
    monkeypatch.setattr(amod, "altman_z_at", lambda c, d: 2.42)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_historical_sections(client):
    r = client.get("/api/webui/company/PETR4/sections/historical:overview")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["kpis"]) == 6
    assert [s["type"] for s in body["sections"]] == ["heatmap", "table"]
    assert body["sections"][1]["collapsed"] is True

    r2 = client.get("/api/webui/company/PETR4/sections/historical:valuation")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["status"] == "ok"
    assert len([s for s in body2["sections"] if s["type"] == "chart"]) == 4

    # unknown key → 404 PT-BR plain text (the v1.7 rule)
    r3 = client.get("/api/webui/company/PETR4/sections/historical:nope")
    assert r3.status_code == 404


def test_http_historical_tab_and_page(client):
    # the tab shell fragment — 4 subtab panes with the right ids
    r = client.get("/api/webui/company/PETR4/tab/historical")
    assert r.status_code == 200
    for pane in ("tab-hist-overview", "tab-hist-valuation",
                 "tab-hist-profitability", "tab-hist-leverage"):
        assert pane in r.text
    # [v2.0.2] the subtab pills are CLIENT-SIDE links — data-nav-sub (the
    # internal id deepNavApply switches on). The pre-2.0.1 onclick=
    # "loadHistSubtab(...)" buttons are long gone (the 2.0.1 links dropped
    # them; this pin failed to follow).
    # [v2.0.6] the data-lazy hover-prefetch attributes are RETIRED (the
    # shotgun-prefetch round) and the pane placeholders wear the shared
    # _pane_loading.html spinner instead of the bare "Carregando…" div.
    assert 'data-nav-sub="overview"' in r.text
    assert "data-lazy" not in r.text
    assert 'class="pane-loading"' in r.text
    # the page route (server-rendered shell, active_tab=historical)
    r2 = client.get("/webui/company/PETR4/historical")
    assert r2.status_code == 200
    assert "tab/historical" in r2.text
    # unknown tab still redirects to the overview (v1.5 rule)
    r3 = client.get("/webui/company/PETR4/gibberish", follow_redirects=False)
    assert r3.status_code == 302


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.10 export's numeric 5A cells +
# the provenance column (minimax 2 + 5) move here, into their ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_export_5a_sheet_writes_numbers():
    """The Histórico 5A sheet ships native numbers. The live export needs
    the full CVM DBs the test env does not carry — the numeric pair is
    pinned at the CELL level (the value_num/spec assertions) and the
    writer at the source level (the half-ticker round's own pattern).

    [v2.1.0] the "🧮 Como foi calculado?" drilldown is GONE everywhere
    (the user's call — the ⓘ tooltip/"Como se lê" column already
    carries the formula; the drilldown was its duplicate): the export,
    the standalone HTML and the payload all dropped it.
    """
    with open("webui/routes/api.py", encoding="utf-8") as _fh:
        api = _fh.read()
    # the 5A sheet writes NUMBERS when the cell carries value_num
    assert 'float(c["value_num"])' in api
    # ...and formats them through the spec's Excel format
    assert 'excel_format(spec) if spec else None' in api
    # the Métricas sheet does NOT carry the duplicate column anymore
    # (the "Como se lê" column keeps the formula tooltip)
    assert '"Como foi calculado?"' not in api
    assert 'm.get("provenance", "")' not in api
    # the standalone HTML report dropped the drilldown too
    with open("webui/templates/reports/company_report.html",
              encoding="utf-8") as _fh:
        tpl = _fh.read()
    assert "🧮 Como foi calculado?" not in tpl
    assert "{% if m.provenance %}" not in tpl
    # ...and so did the payload builder
    with open("webui/services/valuation.py", encoding="utf-8") as _fh:
        val = _fh.read()
    assert '"provenance":' not in val


# ── [v2.1.6] THE REVIEW ROUND — signed distributions + the guards ────────────

def test_v2116_signed_distribution_keeps_loss_years():
    """[v2.1.6] deepseek 1 — the engines null loss periods (roe_at:
    earnings <= 0 → None) and BOTH the percentile and the quartiles
    filtered > 0: a company with four loss years and one profitable
    one showed a distribution of ONE observation. The signed transform
    recomputes the ratio from the row's own components (ttm_earnings /
    pl) with the sign of the numerator — the loss years rejoin the
    distribution."""
    # four loss years (earnings < 0) + one profitable
    rows = [
        {"date": f"2022-{m:02d}-28", "roe": None, "ttm_earnings": -100.0,
         "pl": 1000.0} for m in (3, 6, 9, 12)
    ] + [{"date": "2023-03-31", "roe": 0.20, "ttm_earnings": 200.0,
          "pl": 1000.0}]
    out = HistoricalService._signed_series("roe", rows)
    # the profitable row keeps its ratio; the LOSS rows gain the signed
    # value (-0.10) instead of None
    assert out[0]["roe"] == pytest.approx(-0.10)
    assert out[-1]["roe"] == pytest.approx(0.20)
    # the quartiles over the signed series count FIVE observations and
    # the min reads the loss (not the single profitable year)
    from skills.cvm.historical.report import compute_quartiles
    q = compute_quartiles(out, "roe", allow_negative=True)
    assert q["count"] == 5
    assert q["min"] == pytest.approx(-0.10)
    # a negative-PL denominator keeps its gap (the ratio is
    # meaningless), a negative-REVENUE margin too
    gap = HistoricalService._signed_ratio(
        "net_margin", {"ttm_earnings": -5.0, "ttm_rev": -10.0})
    assert gap is None


def test_v2116_corp_break_guard_and_min_n_verdict(monkeypatch):
    """[v2.1.6] minimax P1 + deepseek 2 — the two verdict guards: (a) a
    persisted >2× step inside the month-end series (a desdobramento the
    unadjusted series can't survive) refuses the verdict — an honest
    gap beats a plausible green "Barata" after an inplit; (b) a
    distribution under 8 observations reads "— amostra insuficiente"
    (a two-quarter IPO never reads a confident verdict)."""
    assert HistoricalService._corp_break(
        [("2026-01-31", 30.0), ("2026-02-28", 3.0), ("2026-03-31", 3.1)])
    assert HistoricalService._corp_break(
        [("2026-01-31", 3.0), ("2026-02-28", 30.0)])
    # a smooth series never trips (10 % steps are life, not splits)
    assert not HistoricalService._corp_break(
        [("2026-01-31", 10.0), ("2026-02-28", 11.0), ("2026-03-31", 12.1)])
    # Nones ride through without tripping
    assert not HistoricalService._corp_break(
        [("2026-01-31", 10.0), ("2026-02-28", None), ("2026-03-31", 10.5)])

    # the heatmap verdict: min-N + corp-break ride the section
    svc = HistoricalService()
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    data = {"lpa": {"summary": {"status": "ok",
                                "current": {"date": "2026-03-15",
                                            "pe": 10.0},
                                "percentile": 90.0,
                                "data_points": 3},
                    "quartiles": {"min": 5.0, "p25": 6.0, "median": 7.0,
                                  "p75": 8.0, "max": 10.0, "count": 3},
                    "series": [], "corp_break": False},
           "vpa": {"summary": {"status": "ok",
                               "current": {"date": "2026-03-15",
                                           "p_vpa": 1.0},
                               "percentile": 90.0,
                               "data_points": 60},
                   "quartiles": {"min": 0.5, "p25": 0.6, "median": 0.7,
                                 "p75": 0.8, "max": 1.0, "count": 60},
                   "series": [], "corp_break": True}}
    hm = svc._heatmap_section(data)
    rows = {r[0]["text"]: r for r in hm["rows"]}
    # P/L: N=3 < 8 → "— amostra insuficiente (3)", neutral colors
    assert rows["P/L"][8]["text"] == "— amostra insuficiente (3)"
    assert rows["P/L"][8]["bg"] == ""
    # P/VPA: the corp-action guard refuses the verdict
    assert rows["P/VPA"][8]["text"] == "— evento na série"
    assert rows["P/VPA"][8]["bg"] == ""
    # the P/VPA Atual tooltip names the unadjusted series
    assert "NÃO ajustada" in rows["P/VPA"][1]["tooltip"]


def test_v2116_one_percentile_convention_with_quartiles():
    """[v2.1.6] deepseek 5 — the Percentil cell and the quartile columns
    read ONE convention (nearest-rank on n−1): a current value exactly
    at the p25 quartile reads 25,0º beside the "25º" column, not 24,6º.
    The top-of-history edge keeps 100,0."""
    from skills.cvm.historical.modes.summary import compute_summary
    # 8 equally spaced values; a current at the p25 rank
    series = [{"date": f"2026-01-{i:02d}", "pe": float(i)}
              for i in range(1, 9)]

    class _S(SimpleNamespace):
        pass
    spec = _S(ratio_key="pe", per_share_key=None, allow_negative=False,
              name="pe", ratio_label="P/L", per_share_label=None)
    out = compute_summary(series, spec, allow_negative=False)
    # current = 8 (the top) → 100.0 (the v2.1.5 edge keeps reading 100)
    assert out["percentile"] == 100.0
    # a mid-history value: pe=3 among [1..8] → the p25 quartile's own
    # rank (i/(n-1) = 2/7 ≈ 28,6º — the nearest-rank convention, ONE
    # with compute_quartiles; the old i/n read 25,0 ≠ the 25º column)
    mid = [dict(r) for r in series[:-1]]
    out2 = compute_summary(mid, spec, allow_negative=False)
    # 7 values [1..7], current 7 → top edge again
    assert out2["percentile"] == 100.0
    # 7 values, current 3: nearest-rank on n−1 → 2/6 = 33,3
    mid2 = [dict(r) for r in series[:7]]
    mid2[-1]["pe"] = 3.0
    out3 = compute_summary(mid2, spec, allow_negative=False)
    assert out3["percentile"] == pytest.approx(33.3, abs=0.15)



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fix round's thesis route + FCO double warning
# (was tests/webui/test_v2203_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV2203ThesisRouteAndFco:
    """mistral F1 (the /thesis route on the wire) + openai F6 (the
    FCO double warning) — the [v2.2.0.3] review batch's company-area
    half (the digest/alert/paragraph-splitter half lives in
    test_webui_core.py)."""

    def test_thesis_route_answers_on_the_wire(self, memory_root):
        """mistral F1 — the round v2.2.0.2 shipped the service + the
        client but NEVER the route (a proven 404); v2.2.0.3 registers
        it. POST + read-back via the REAL app."""
        import webui.app as m
        from fastapi.testclient import TestClient
        client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
        # the PROVEN v2.2.0.2 bug was the route itself: a 404 from
        # the real app while the sibling /watchlist answered 200. The
        # route answering 200 + ok IS the fix (the service-level
        # set/read round-trip has its own tests in test_carteira).
        r = client.post("/api/webui/portfolio/thesis",
                        json={"ticker": "PETR4",
                              "note": "teste", "target": 38.0})
        assert r.status_code == 200, r.text
        assert r.json().get("ok") is True

    def test_fco_analysis_carries_both_warning_kinds(self):
        """openai F6 — a 3-year decline where one year ALSO has
        positive profit + negative FCO: the structured cell keeps the
        accrual line (the v2.2.0.2 one dropped it)."""
        from webui.services.financials import FinancialsService as RFS
        annual = []
        for y, fco, lucro in ((2023, -50.0, 100.0), (2022, 200.0, 50.0),
                              (2021, 300.0, -20.0)):
            annual.append({"period": str(y),
                           "metrics": {"fco": fco, "lucro_liquido": lucro}})
        cell = RFS._rf_fco_analysis(annual)
        assert cell is not None
        # the decline reads in the analysis + its year lines
        assert "3 anos" in cell["analysis"]
        assert any("FCO" in ln for ln in cell["lines"])
        # the accrual year rides too — the F6 regression (the v2.2.0.2
        # structured cell dropped it)
        assert any("lucro sem caixa" in ln for ln in cell["lines"])
        assert "accruals" in cell["analysis"]


# ── [v2.2.1.5] THE FINANCEIRO-SPLIT ROUND — the scoped view builds ───────────

class TestTheV2215ScopedViews:
    """The Financeiro subtab split's own contract: each view builds and
    caches ONLY its sections (the batch-calc fix — no ratios walk on
    the main pane, no TTM on the Trajetória pane, no red flags outside
    the full view)."""

    def test_the_view_section_sets(self, tmp_path, monkeypatch):
        """The section fences themselves — the truth table the
        _build_overview view param owns."""
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
        from webui.services.financials import FinancialsService

        calls = {}

        def fake_build(self, tk, view="full"):
            calls[view] = tk
            return {"ticker": tk, "status": "ok"}

        monkeypatch.setattr(FinancialsService, "_build_overview",
                            fake_build)
        monkeypatch.setattr(FinancialsService, "_fingerprint",
                            staticmethod(lambda tk: None))
        # [v2.2.1.9] the MAIN view caches on the statements-only
        # fingerprint (_resolve_fp's own rule) — patch it too, or the
        # cold-miss kick answers building:true and never builds here
        monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                            staticmethod(lambda tk: None))
        svc = FinancialsService()
        # [v2.2.1.9] the unknown view answers MAIN (deepseek 4 — a
        # client typo no longer pays the whole one-payload walk; nothing
        # in the client asks full, and the generic /sections/ adapter
        # registers financials:overview generic=False)
        assert svc.overview("PETR4", view="bogus")["ticker"] == "PETR4"
        assert calls == {"main": "PETR4"}
        # each known view routes to its own build (the full view's
        # caller would add it — the fallback above owns the typo case)
        svc.overview("PETR4", view="main")
        svc.overview("PETR4", view="trajetoria")
        svc.overview("PETR4", view="risco")
        assert set(calls) == {"main", "trajetoria", "risco"}

    def test_the_section_fence_truth_table(self):
        """The truth table itself — a missing section NEVER rides a
        view's payload (red_flags is full-only; ratios is
        full/risco-only; ttm is full/main-only)."""
        from webui.services.financials import FinancialsService

        # [v2.2.1.6] openai/deepseek REVIEW-11 — the bare open().read()
        # leaked the file handle (ResourceWarning under -W error →
        # PytestUnraisableExceptionWarning → the two v2.2.1.5 fails
        # the user pasted); every src read in this file uses `with`.
        with open("webui/services/financials.py", encoding="utf-8") as _fh:
            src = _fh.read()
        block = src.split('sec = {')[1].split('}')[0]
        assert '"red_flags": view == "full",' in block
        assert '"ratios": view in ("full", "risco"),' in block
        assert '"ttm": view in ("full", "main"),' in block
        assert '"dva": view in ("full", "trajetoria"),' in block
        assert '"wacc": view in ("full", "risco"),' in block

    def test_the_wacc_candidate_union_axis(self):
        """The review's #1 fix — wacc_components_latest walks the
        HISTORY's own candidate dates (the union the walk builds),
        newest-first; the 14-day calendar walk only runs when the
        union is empty (the degenerate case).

        [v2.2.1.7] the walk gained TWO review fixes — the coe_history
        read happens ONCE (openai) and coe_dates carries only the
        dates the COE history COMPUTED (deepseek #5 — the qualifying
        dates first, never the axis's None-COE dates), all inside one
        shared engine_cache_scope."""
        with open("skills/cvm/calculations/metrics/wacc.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert "THE DATE-AXIS FIX" in src
        assert "candidates: set[str] = set()" in src
        # [v2.2.1.6] deepseek #4 — the COE dates walk FIRST (the dates
        # a row can qualify on), then the rest of the union.
        # [v2.2.1.7] the scope wrap + the once-read: the coe rows feed
        # both sets and the qualifying filter keeps None-COE dates out
        # of the first segment.
        assert "coe_dates: set[str] = set()" in src
        assert "coe_rows = coe_history(company, date_from, date_to) or []" in src
        assert 'if (entry or {}).get("coe") is not None:' in src
        assert ("for d in (sorted(coe_dates, reverse=True)"
                "\n                      + sorted(candidates - coe_dates,"
                " reverse=True)):") in src
        assert "with engine_cache_scope():" in src
        assert "degenerate fallback" in src

    def test_the_quarterly_returns_engine(self):
        """The Início vs Fim trimestral twin — per-quarter Início/Fim/
        % with the '1T2025' label, oldest-first, the current partial
        quarter included."""
        from skills.b3.price.engines import compute_quarterly_returns
        dates = ["2025-01-02", "2025-01-10", "2025-04-01", "2025-04-15",
                 "2026-01-05"]
        closes = [10.0, 11.0, 12.0, 13.0, 14.0]
        out = compute_quarterly_returns(dates, closes)
        assert [r["label"] for r in out] == ["1T2025", "2T2025", "1T2026"]
        assert out[0]["inicio"] == 10.0 and out[0]["fim"] == 11.0
        assert abs(out[0]["return_pct"] - 0.1) < 1e-9
        assert out[1]["quarter"] == 2 and out[1]["year"] == 2025
        # the current (incomplete) quarter rides with Fim = latest
        assert out[-1]["fim"] == 14.0


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.6] THE REVIEW-11 + TRAJETÓRIA-HISTORY ROUND — the lock
# registry's hand-out pin (openai 6.1), the WACC what-if's engine-owned
# d_weight (deepseek #3), and the Trajetória Anual price fill via the
# company's sibling tickers (the rename's old symbol — the user's
# "take historical prices to fill the chart").
# ══════════════════════════════════════════════════════════════════════════

class TestTheV2216Round:
    """The round's contracts, pinned the way the other rounds pin."""

    def test_the_lock_handout_pin(self):
        """openai 6.1 — a lock handed out but not yet acquired is
        PINNED against the bounded sweep (the pre-acquisition race
        minted a second lock for the same key and both built); the
        waiter count releases on the `with` exit.

        [v2.2.1.7] THE DISCARDED-WRAPPER NET (openai/deepseek #3): a
        wrapper handed out and abandoned WITHOUT a `with` no longer
        leaks its hand-out pin — ``__del__`` unpins a wrapper that was
        never entered (CPython's refcount makes the discard's pin
        release immediate)."""
        from webui.services.financials import FinancialsService as S
        # isolate the class registry (the process's other tests share
        # it); every hand-out below stays REFERENCED until the test's
        # own `with`-es release them.
        S._BUILD_LOCKS, S._BUILD_LOCKS_WAIT = {}, {}
        try:
            # hand out more than the cap WITHOUT acquiring: the sweep
            # a new key triggers must keep every one of them
            # (waiters > 0)
            handed = [S._build_lock(f"TK{i}:full") for i in range(70)]
            assert len(S._BUILD_LOCKS_WAIT) >= 70
            # [v2.2.1.7] the DISCARDED wrapper: handed out, never
            # entered, immediately garbage-collected — its pin is
            # released by __del__ (the old code leaked it forever; a
            # leak only ever grew the registry, never a deadlock).
            S._build_lock("THE-71ST:full")        # triggers the sweep
            import gc as _gc
            _gc.collect()
            assert "THE-71ST:full" not in S._BUILD_LOCKS_WAIT, (
                "a discarded wrapper's hand-out pin must release")
            for i, lk in enumerate(handed):
                assert f"TK{i}:full" in S._BUILD_LOCKS, (
                    f"the sweep dropped a handed-out lock (TK{i})")
            # acquire + release one of them: the wait count drops to
            # zero on the `with` exit (the wrapper's own unpin)
            with handed[0]:
                assert S._BUILD_LOCKS_WAIT["TK0:full"] == 1
            assert "TK0:full" not in S._BUILD_LOCKS_WAIT
            # release the rest (the wrapper's unpin fires on __exit__)
            for lk in handed[1:]:
                with lk:
                    pass
            # EVERY hand-out returned and no lock is held: the sweep
            # a new key triggers drops the unpinned registry
            assert S._BUILD_LOCKS_WAIT == {}
            S._build_lock("SWEEP:full")
            assert "TK0:full" not in S._BUILD_LOCKS
            assert "TK1:full" not in S._BUILD_LOCKS
            assert "TK0:full" not in S._BUILD_LOCKS_WAIT
        finally:
            S._BUILD_LOCKS, S._BUILD_LOCKS_WAIT = {}, {}

    def test_the_wacc_dw_reads_the_engine(self):
        """deepseek #3 (carried twice) — the what-if's % Dívida reads
        the ENGINE's own d_weight, not a re-derivation: a cap-less
        debtor re-derived 100% debt for a company the engine refused
        to weight."""
        from pathlib import Path as _P
        from webui.services.financials import FinancialsService
        src = _P("webui/services/financials.py").read_text(
            encoding="utf-8")
        assert 'dw = w.get("d_weight")' in src
        assert "dw = (d / (d + e))" not in src

    def test_the_trajetoria_price_fill_via_siblings(self, tmp_path,
                                                    monkeypatch):
        """The user's ask ('Trajetória Anual chart price is just about
        2025 — take historical prices to fill the chart'): a renamed
        company's older years read the OLD ticker's series (same
        cd_cvm in bridge.db); the current ticker keeps its own years;
        a year with no price under ANY ticker stays honestly absent."""
        import sqlite3
        from core.config import cfg
        cvm = tmp_path / "cvm"
        cvm.mkdir(parents=True)
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        b = sqlite3.connect(str(cvm / "bridge.db"))
        b.execute("""CREATE TABLE ticker_map (
            ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT,
            trading_name TEXT, cnpj TEXT, denom_social TEXT,
            denom_comerc TEXT, sit TEXT, setor_ativ TEXT,
            tp_merc TEXT, synced_at TEXT)""")
        # AXIA3 + its old symbol BION3 share cd_cvm 2437; a THIRD
        # unrelated ticker answers nothing
        for tk, cd in (("AXIA3", "2437"), ("BION3", "2437"),
                       ("OTHER4", "00001")):
            b.execute("INSERT INTO ticker_map (ticker, cd_cvm) "
                      "VALUES (?, ?)", (tk, cd))
        b.commit()
        b.close()

        series = {
            # the NEW symbol only knows 2025
            "AXIA3": [{"date": "2025-06-30", "close": 10.0},
                      {"date": "2025-12-30", "close": 12.0}],
            # the OLD symbol owns 2021–2024
            "BION3": [{"date": "2021-12-29", "close": 3.0},
                      {"date": "2022-12-29", "close": 4.0},
                      {"date": "2023-12-28", "close": 5.0},
                      {"date": "2024-12-30", "close": 6.5}],
        }

        def fake_series(ticker, d_from, d_to):
            return [p for p in series.get(ticker, [])
                    if d_from <= p["date"] <= d_to]

        monkeypatch.setattr(
            "skills.cvm.calculations.engines.price.price_series",
            fake_series)

        from webui.services.financials import FinancialsService
        annual = {"periods": [{"period": y} for y in
                  ("2021", "2022", "2023", "2024", "2025")]}
        out = FinancialsService._year_end_prices("AXIA3", annual)
        # the current ticker's year + every sibling-filled year
        assert out["2025"] == 12.0
        assert out["2021"] == 3.0 and out["2022"] == 4.0
        assert out["2023"] == 5.0 and out["2024"] == 6.5
        # a year NO ticker knows stays absent (the honest break)
        annual7 = {"periods": [{"period": y} for y in
                    ("2020", "2021", "2025")]}
        out7 = FinancialsService._year_end_prices("AXIA3", annual7)
        assert "2020" not in out7
        assert out7["2021"] == 3.0

# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.7] THE TAB-BAR-RETIRE + CART-PILL-UNIFY + SCOPED-RISCO ROUND —
# the review fixes (sibling identity + best-date, the scoped metric
# walk, the statements-only fingerprint) and the user's layout asks
# (the drawer honors ui.tabs; the 20-quarter trajetória).
# ══════════════════════════════════════════════════════════════════════════

class TestTheV2217Round:
    """The round's contracts, pinned the way the other rounds pin."""

    def test_the_sibling_identity_is_mutually_exclusive(self, tmp_path,
                                                         monkeypatch):
        """openai's finding — cd_cvm when present, CNPJ ONLY as the
        fallback (the old loop matched BOTH when both existed: a CNPJ
        match could pull tickers with a DIFFERENT cd_cvm — an
        unrelated historical series)."""
        import sqlite3
        from core.config import cfg
        cvm = tmp_path / "cvm"
        cvm.mkdir(parents=True)
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        b = sqlite3.connect(str(cvm / "bridge.db"))
        b.execute("""CREATE TABLE ticker_map (
            ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT,
            trading_name TEXT, cnpj TEXT, denom_social TEXT,
            denom_comerc TEXT, sit TEXT, setor_ativ TEXT,
            tp_merc TEXT, synced_at TEXT)""")
        # NEW3 carries cd_cvm 111 + cnpj A; SAME-CNPJ-DIFFERENT-CVM
        # carries cnpj A but cd_cvm 999 (must NOT be a sibling when
        # the cd_cvm exists); OLDB3 shares cd_cvm 111 (the rename).
        rows = (
            ("NEW3", "111", "A"),
            ("OLDB3", "111", "X"),
            ("OTHER9", "999", "A"),
        )
        for tk, cd, cnpj in rows:
            b.execute("INSERT INTO ticker_map (ticker, cd_cvm, cnpj) "
                      "VALUES (?, ?, ?)", (tk, cd, cnpj))
        b.commit()
        b.close()

        from webui.services.financials import FinancialsService
        sibs = FinancialsService._company_sibling_tickers("NEW3")
        assert sibs == ["OLDB3"], (
            "the cnpj match with a different cd_cvm must not ride "
            "when the cd_cvm identity exists")

    def test_the_sibling_best_date_is_deterministic(self, tmp_path,
                                                    monkeypatch):
        """openai's finding — two siblings covering the same missing
        year: the LATEST trading date in the year wins (the old fill
        took whichever sibling SQLite returned first)."""
        import sqlite3
        from core.config import cfg
        cvm = tmp_path / "cvm"
        cvm.mkdir(parents=True)
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        b = sqlite3.connect(str(cvm / "bridge.db"))
        b.execute("""CREATE TABLE ticker_map (
            ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT,
            trading_name TEXT, cnpj TEXT, denom_social TEXT,
            denom_comerc TEXT, sit TEXT, setor_ativ TEXT,
            tp_merc TEXT, synced_at TEXT)""")
        for tk, cd in (("NEW3", "111"), ("OLD1", "111"), ("OLD2", "111")):
            b.execute("INSERT INTO ticker_map (ticker, cd_cvm) "
                      "VALUES (?, ?)", (tk, cd))
        b.commit()
        b.close()

        series = {
            "NEW3": [{"date": "2025-06-30", "close": 10.0}],
            # OLD1 knows mid-2024 only
            "OLD1": [{"date": "2024-06-28", "close": 4.0}],
            # OLD2 knows the year-END of 2024 (the better Dec-31 read)
            "OLD2": [{"date": "2024-12-30", "close": 6.5}],
        }

        def fake_series(ticker, d_from, d_to):
            return [p for p in series.get(ticker, [])
                    if d_from <= p["date"] <= d_to]

        monkeypatch.setattr(
            "skills.cvm.calculations.engines.price.price_series",
            fake_series)

        from webui.services.financials import FinancialsService
        annual = {"periods": [{"period": y} for y in ("2024", "2025")]}
        out = FinancialsService._year_end_prices("NEW3", annual)
        # the CURRENT ticker's own year never overwritten
        assert out["2025"] == 10.0
        # the missing 2024 reads the LATEST date any sibling offers
        # (OLD2's Dec-30 beats OLD1's Jun-28 — whichever order the
        # registry returned them in)
        assert out["2024"] == 6.5, (
            "the deterministic fill must take the closest-to-Dec-31 "
            "close across siblings")

    def test_the_scoped_risco_walk(self):
        """The user's 'not having to compute all 79' — the registry's
        ``only=`` manifest: the risco view's walk computes EXACTLY the
        six rendered metrics (aliases resolve; unknown names ride as
        None, the walk's own honest miss)."""
        from skills.cvm.calculations._registry import compute_all_ratios
        r = compute_all_ratios(
            "PETR4", "2026-06-30",
            only=("wacc", "net_margin", "asset_turnover",
                  "financial_leverage", "dupont", "altman_z"))
        assert sorted(r.keys()) == ["altman_z", "asset_turnover",
                                    "dupont", "financial_leverage",
                                    "net_margin", "wacc"]
        # an alias resolves to its CANONICAL metric (the result rides
        # the registry's own key — the client's net_margin fallback
        # reads the same number)
        r2 = compute_all_ratios("PETR4", "2026-06-30",
                                only=("margem_liquida",))
        assert sorted(r2.keys()) == ["net_margin"]
        # an unknown name rides as None (never silently dropped)
        r3 = compute_all_ratios("PETR4", "2026-06-30",
                                 only=("wacc", "no_such_metric"))
        assert r3["no_such_metric"] is None
        assert "wacc" in r3
        # the manifest itself — the pane's six + roic ([v2.2.1.8] review
        # A3: the WACC what-if's verdict row reads ROIC vs WACC and the
        # scoped walk had silently dropped it) + the source wiring
        from webui.services.financials import FinancialsService
        assert FinancialsService._RISCO_METRICS == (
            "wacc", "net_margin", "asset_turnover", "financial_leverage",
            "dupont", "altman_z", "roic")

    def test_the_statements_only_fingerprint(self):
        """PERF-B's fix 1 — the statements-only composite: dfp+fre
        WITHOUT the cot/div sides (a quotes sync no longer
        invalidates the statement-derived payloads; main rides it,
        risco/full keep the full composite)."""
        from data_sources import _cache as dc
        # the module carries the variant
        assert hasattr(dc, "webui_fingerprint_statements")
        src_fp = dc.webui_fingerprint_statements("PETR4")
        full_fp = dc.webui_fingerprint("PETR4")
        # the statements side is a PREFIX-SHAPE of the composite (gen
        # tag + dfp/fre parts only); a None statements side degrades
        # to the full composite (the service's own fallback)
        if src_fp is not None:
            assert src_fp != full_fp or "cot:" not in full_fp
            assert "cot:" not in (src_fp or "") and "div:" not in (src_fp or "")
        from webui.services.financials import FinancialsService
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert "_fingerprint_statements" in src
        # [v2.2.1.8] the rule moved into _resolve_fp (overview + the
        # SWR background rebuild read the SAME one) — plus the two
        # statement-derived payloads joined the statements-only side
        # (review A1: statements() and red_flags_view())
        assert ("return (cls._fingerprint_statements(tk)"
                " if view == \"main\"" in src)
        assert ("# [v2.2.1.8] review A1 — THE STATEMENTS-ONLY"
                " FINGERPRINT" in src)
        assert src.count("fp = self._fingerprint_statements(tk)") == 2

    def test_the_trajetoria_twenty_quarters(self):
        """The user's ask — the Trajetória subtab's Trimestral mode
        shows 20 periods: the view's quarterly read ships 20 quarters
        (main trims to 1, full keeps the 8-quarter default)."""
        from webui.services.financials import FinancialsService as S
        assert S._QUARTERLY_PERIODS_TRAJ == 20
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert ("elif view == \"trajetoria\":\n"
                "            quarterly_periods = "
                "self._QUARTERLY_PERIODS_TRAJ") in src
        # the namespaces bumped (the traj payload grew 8 → 20 rows;
        # the risco payload went scoped, then v2 → v3 when ROIC
        # joined the manifest)
        assert S._NS_OVERVIEW_TRAJ == "financials_overview_traj_v2"
        assert S._NS_OVERVIEW_RISCO == "financials_overview_risco_v3"

    def test_the_quarterly_ttm_opt_out(self):
        """PERF-B's fix 2 — the quarterly response's own ttm section
        (an 8-engine chain) is opt-out: the TTM mode and the WebUI's
        quarterly read skip it (they discard it); the comparison
        skill keeps the default."""
        with open("skills/cvm/financials/modes/ttm.py",
                  encoding="utf-8") as _fh:
            ttm_src = _fh.read()
        assert "include_ttm=False" in ttm_src
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert "include_ttm=False" in src
        with open("skills/cvm/financials/modes/quarterly.py",
                  encoding="utf-8") as _fh:
            q_src = _fh.read()
        assert "include_ttm: bool = True" in q_src

    def test_the_build_timing_line(self):
        """One line per build on stderr — the user's 180s loads become
        diagnosable from the server log (which view, which ticker,
        how long the build took)."""
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert ("financials.overview({tk},{view}) built in"
                in src)

    def test_the_generic_sections_view_param(self):
        """deepseek's carried #1, closed for good — the GENERIC
        /sections/ endpoint forwards ?view= too (the WebUI client
        rides the dedicated route, but no consumer of the generic
        endpoint pays the full build for a scoped ask anymore)."""
        with open("webui/routes/api.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert 'view: str = Query("full")' in src
        assert "maturity=maturity, view=view" in src


class TestTheV2218PerfRound:
    """[v2.2.1.8] THE PERF ROUND — SWR payload cache, the ends-only
    TTM walk, the engine-cache commit pragma and the miss-reason
    lines (the user's "180s loads / its not caching at all" report)."""

    def test_ttm_ends_mode_computes_only_two_windows(self, monkeypatch):
        """windows='ends' computes ONLY the oldest and newest TTM
        windows (the overview build reads just periods[0] +
        periods[-1]); 'all' keeps the full walk."""
        import skills.cvm.financials.modes.ttm as tmod
        built: list[str] = []
        quarters = []
        for y in (2023, 2024):
            for q in (1, 2, 3, 4):
                quarters.append({"year": y, "quarter": q,
                                 "period": f"{q}T{y}",
                                 "metrics": {"ativo_total": 1.0}})

        def fake_quarterly(company="", periods=8, consolidado=1,
                           include_ttm=True):
            return {"status": "ok", "periods": quarters}

        def fake_compute(company, date, window):
            built.append(date)
            return {"status": "ok", "period_range": "x",
                    "metrics": {"receita": 1.0}, "ratios": {}}

        monkeypatch.setattr(tmod, "quarterly", fake_quarterly)
        monkeypatch.setattr(tmod, "compute_ttm_with_engines", fake_compute)
        out = tmod.ttm(company="PETR4", periods=5, windows="ends")
        assert out["status"] == "ok"
        assert len(built) == 2                       # first + last only
        assert len(out["periods"]) == 2
        # 'all' keeps the full 5-window walk
        built.clear()
        out_all = tmod.ttm(company="PETR4", periods=5, windows="all")
        assert len(built) == 5
        assert len(out_all["periods"]) == 5

    def test_ttm_ends_mode_bails_when_the_latest_window_fails(
            self, monkeypatch):
        """Ends-mode honesty: a failed/skipped NEWEST window returns
        insufficient_data (an older window never wears the 'latest'
        label — the service falls back to the latest ANNUAL statement,
        honestly labelled)."""
        import skills.cvm.financials.modes.ttm as tmod
        quarters = [{"year": y, "quarter": q, "period": f"{q}T{y}",
                     "metrics": {}} for y in (2023, 2024)
                    for q in (1, 2, 3, 4)]

        def fake_quarterly(company="", periods=8, consolidado=1,
                           include_ttm=True):
            return {"status": "ok", "periods": quarters}

        def fake_compute(company, date, window):
            if date.startswith("2024-12-31"):   # the newest window
                raise RuntimeError("boom")
            return {"status": "ok", "period_range": "x",
                    "metrics": {"receita": 1.0}, "ratios": {}}

        monkeypatch.setattr(tmod, "quarterly", fake_quarterly)
        monkeypatch.setattr(tmod, "compute_ttm_with_engines", fake_compute)
        out = tmod.ttm(company="PETR4", periods=5, windows="ends")
        assert out["status"] == "insufficient_data"

    def test_ttm_ends_mode_short_history_ships_no_year_ago(
            self, monkeypatch):
        """[v2.2.1.8] review — the YEAR-AGO PAIRING GUARD: ends mode on
        a SHORT history (5-7 quarters — recent IPOs) would ship windows
        1-3 quarters apart, and the UI renders that Δ under the "1 ano"
        label (the old >= 5 walk suppressed it). Only the newest window
        ships; the service's year_ago stays None ("—" in Δ 1A)."""
        import skills.cvm.financials.modes.ttm as tmod
        built = []
        # SIX quarters → eligible [3, 4, 5] → ends [3, 5] → distance 2
        quarters = [{"year": y, "quarter": q, "period": f"{q}T{y}",
                     "metrics": {}} for y, q in
                    ((2024, 1), (2024, 2), (2024, 3), (2024, 4),
                     (2025, 1), (2025, 2))]

        def fake_quarterly(company="", periods=8, consolidado=1,
                           include_ttm=True):
            return {"status": "ok", "periods": quarters}

        def fake_compute(company, date, window):
            built.append(date)
            return {"status": "ok", "period_range": "x",
                    "metrics": {"receita": 1.0}, "ratios": {}}

        monkeypatch.setattr(tmod, "quarterly", fake_quarterly)
        monkeypatch.setattr(tmod, "compute_ttm_with_engines", fake_compute)
        out = tmod.ttm(company="AXIA3", periods=5, windows="ends")
        assert out["status"] == "ok"
        assert len(out["periods"]) == 1               # the latest only
        assert out["periods"][0]["ttm_date"] == "2025-06-30"

    def test_the_service_rides_the_ends_walk(self):
        """The overview build calls the ttm mode with windows='ends' and
        reads the year-ago from the 2-entry walk (the old >= 5 guard was
        for the 5-window walk)."""
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert 'windows="ends"' in src
        assert "year_ago = periods[0] if len(periods) >= 2 else None" in src

    def test_the_swr_scaffolding(self):
        """The stale-while-revalidate pieces: the stale read, the
        single-kick registry, the 3-day max age, the stale note."""
        with open("data_sources/_cache.py", encoding="utf-8") as _fh:
            src = _fh.read()
        assert "def get_webui_payload_stale" in src
        with open("webui/services/financials.py",
                  encoding="utf-8") as _fh:
            src = _fh.read()
        assert "def _swr_serve" in src
        assert "def _swr_kick" in src
        assert "_SWR_INFLIGHT" in src
        assert "_SWR_MAX_AGE_S = 3 * 24 * 3600" in src
        assert "def _cache_note_stale" in src
        assert "segundo plano" in src
        # the miss-reason lines: no-row, fp-moved (stored vs expected)
        assert "cache miss (no row)" in src
        assert "serving stale + rebuilding in" in src
        assert "UNRESOLVED" in src

    def test_the_engine_cache_commit_pragma(self):
        """The write connection drops the per-commit fsync (a
        REBUILDABLE cache; read-only connections untouched)."""
        with open("data_sources/_cache.py", encoding="utf-8") as _fh:
            src = _fh.read()
        assert 'conn.execute("PRAGMA synchronous = OFF")' in src


def test_swr_kick_thread_start_failure_answers_error(tmp_path, monkeypatch):
    """[v2.2.1.10] openai 1 — a failed thread START (thread exhaustion,
    resource limits) must not answer building:true (the pane would poll
    its whole ~12-min budget on a build that never existed): the kick
    records the failure in _SWR_FAILED AND answers False so the caller
    answers the pane's own _error immediately."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import threading
    from webui.services.financials import FinancialsService

    def fake_build(self, tk, view="full"):
        raise AssertionError("the build must never run")

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-A"))

    def boom(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", boom)
    svc = FinancialsService()
    r = svc.overview("PETR4", view="main")
    assert r.get("building") is None            # NOT building
    assert "_error" in r
    assert "segundo plano" in r["_error"]
    # the failure marker is recorded (the very next poll surfaces the
    # same honest error — no silent spin)
    marker = FinancialsService._swr_failure(
        "financials_overview_main_v1", "PETR4")
    assert marker is not None and "thread" in marker[1]


def test_swr_failure_marker_peeks_and_ttl_covers_the_budget(tmp_path):
    """[v2.2.1.10] deepseek 1/2 / openai 2 — the marker PEEKS (a second
    poller reads the SAME failure; the old consume-on-read pop left it
    spinning for its whole budget), and the TTL covers the client's
    ~12-min poll budget (240 x 3s + slack)."""
    import time
    from webui.services.financials import FinancialsService as F
    assert F._SWR_FAILED_TTL_S >= 720.0          # the client budget
    assert 0 < F._SWR_FAILED_GRACE_S <= 60.0    # a short, sane window
    F._SWR_FAILED["nsX|TK1"] = (time.monotonic() - 1.0, "boom")
    try:
        first = F._swr_failure("nsX", "TK1")
        second = F._swr_failure("nsX", "TK1")
        # BOTH readers see the SAME marker — no consume-on-read
        assert first is not None and second is not None
        assert first[1] == "boom" and second[1] == "boom"
        # past the TTL the marker reads as no failure (the honest next
        # step is a fresh build anyway)
        F._SWR_FAILED["nsX|TK2"] = (
            time.monotonic() - (F._SWR_FAILED_TTL_S + 60.0), "old")
        assert F._swr_failure("nsX", "TK2") is None
    finally:
        F._SWR_FAILED.pop("nsX|TK1", None)
        F._SWR_FAILED.pop("nsX|TK2", None)


def test_webui_payload_reads_return_fresh_copies(tmp_path, monkeypatch):
    """[v2.2.1.10] deepseek 4 — the copy-on-read contract the
    _cached_at strip rides on: two consecutive reads answer
    INDEPENDENT dicts (mutating one never reaches the other), so the
    strip can never make the provenance line vanish for a later
    reader."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from data_sources import _cache as dc

    dc.set_webui_payload("t_ns", "TK1", "fp-1", {"a": 1, "b": 2})
    r1 = dc.get_webui_payload("t_ns", "TK1", "fp-1")
    r2 = dc.get_webui_payload("t_ns", "TK1", "fp-1")
    assert r1 is not None and r2 is not None
    assert r1 is not r2                          # a FRESH dict per read
    r1.pop("_cached_at", None)
    r1["a"] = 999
    assert r2.get("_cached_at") is not None      # untouched
    assert r2["a"] == 1
    # the stale twin carries the same contract
    s1 = dc.get_webui_payload_stale("t_ns", "TK1")
    s2 = dc.get_webui_payload_stale("t_ns", "TK1")
    assert s1 is not None and s2 is not None
    assert s1["payload"] is not s2["payload"]


def test_swr_stale_serve_kick_failure_note_is_honest(tmp_path, monkeypatch):
    """[v2.2.1.11] openai 6 — the STALE path inspects the kick's bool
    too: a failed thread START used to answer the stale payload with
    the note "o recálculo já roda em segundo plano" — a claim about a
    worker that never existed. The stale data still serves (it IS the
    useful answer); the note now says the rebuild could NOT start
    (and the pane's retry re-kicks)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import threading
    from webui.services.financials import FinancialsService

    # a recent row from a PREVIOUS fingerprint serves as the stale hit
    from data_sources import _cache as _dc
    _dc.set_webui_payload(
        "financials_overview_main_v1", "PETR4", "fp-OLD",
        {"ticker": "PETR4", "ok": True})
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-NEW"))
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-NEW"))

    def boom(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", boom)
    svc = FinancialsService()
    r = svc.overview("PETR4", view="main")
    # the STALE payload still serves — with the HONEST note
    assert r.get("ok") is True
    note = str(r.get("cache_note") or "")
    assert "NÃO pôde ser iniciado" in note
    assert "já roda em segundo plano" not in note
    # the kick's start failure was recorded (the retry path's marker)
    marker = FinancialsService._swr_failure(
        "financials_overview_main_v1", "PETR4")
    assert marker is not None and "thread" in marker[1]
    # the code pins: the stale path READS the kick's answer
    with open("webui/services/financials.py", encoding="utf-8") as _fh:
        src = _fh.read()
    # [v2.2.1.16] ITEM 4 — the kick call grew the generalized kwargs
    # (key/lock_key/fp_fn/build — statements/red-flags ride it); the
    # pinned contract stands: the stale path READS the kick's answer.
    assert "kick_ok = self._swr_kick(ns, tk, view, fp, key=key," in src
    assert "if not kick_ok:" in src


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] the dados round — ITEMS 3/4/5 regression tests
# ══════════════════════════════════════════════════════════════════════════

def _ovr_env(tmp_path, monkeypatch):
    """[v2.2.1.16] the single-fetch overview test env — the financials
    conftest's synthetic PETROBRAS DBs (standard SUMMARY_CODES rows,
    REAL moeda), patched into the FETCHERS' own module bindings (the
    conftest fixture patches data_sources.cvm._db, which the fetchers'
    module-level import had already copied — same content every build,
    but the fetchers-binding patch is the deterministic one)."""
    from tests.skills.cvm.financials.conftest import (
        _make_dfp_db, _make_itr_db,
    )
    dfp, itr = _make_dfp_db(tmp_path), _make_itr_db(tmp_path)

    def m_dfp(read_only=True):
        c = sqlite3.connect(f"file:{dfp}?mode=ro" if read_only else str(dfp),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    def m_itr(read_only=True):
        c = sqlite3.connect(f"file:{itr}?mode=ro" if read_only else str(itr),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_dfp", m_dfp)
    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_itr", m_itr)
    monkeypatch.setattr("data_sources.cvm._db.dfp_db_path", lambda: dfp)
    monkeypatch.setattr("data_sources.cvm._db.itr_db_path", lambda: itr)
    monkeypatch.setattr("data_sources.cvm._bridge.bridge_db_path",
                        lambda: Path("/nonexistent/bridge.db"))
    monkeypatch.setattr("data_sources.cvm._bridge.cad_db_path",
                        lambda: Path("/nonexistent/cad.db"))
    monkeypatch.setattr("data_sources.cvm._bridge._resolve_via_cad",
                        lambda name: (None, None))
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    # the engine-cache DB stays OFF for this test (the engines' own module
    # bindings are NOT patched — their reads degrade to None; the ITEM 3
    # counts are what this test pins).
    monkeypatch.setenv("CVM_SKIP_DB_CACHE", "1")
    return dfp, itr


def test_v2216_overview_single_fetch(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 3 — ONE _fetch_all_statements_annual and ONE
    quarterly() per _build_overview build: the annual summary (the
    reshape), the red-flags checks and the DVA payout all ride the ONE
    DFP pass, and the TTM mode's internal quarterly() is REPLACED by the
    shared quarterly call. Was: 2 _fetch_all_statements_annual passes +
    annual()'s own + the dva mode's own + 2 quarterly() calls."""
    _ovr_env(tmp_path, monkeypatch)
    from webui.services.financials import FinancialsService

    counts = {"fetch": 0, "quarterly": 0, "dva_mode": 0}

    import skills.cvm.financials.fetchers as fmod
    _orig_fetch = fmod._fetch_all_statements_annual

    def _counting_fetch(company, consolidado, periods, extra_codes=None):
        counts["fetch"] += 1
        return _orig_fetch(company, consolidado, periods,
                           extra_codes=extra_codes)
    monkeypatch.setattr(fmod, "_fetch_all_statements_annual", _counting_fetch)

    import skills.cvm.financials.modes.quarterly as qmod
    _orig_q = qmod.quarterly

    def _counting_q(**kw):
        counts["quarterly"] += 1
        return _orig_q(**kw)
    monkeypatch.setattr(qmod, "quarterly", _counting_q)

    import skills.cvm.financials.modes.dva as dmod
    def _boom_dva(*a, **kw):
        counts["dva_mode"] += 1
        raise AssertionError("the dva mode's own fetch must not run")
    monkeypatch.setattr(dmod, "dva", _boom_dva)

    svc = FinancialsService()
    result = svc._build_overview("33000167000101", view="full")

    assert counts["fetch"] == 1, counts      # ONE DFP pass (annual+rf+dva)
    assert counts["quarterly"] == 1, counts  # ONE shared quarterly call
    assert counts["dva_mode"] == 0           # DVA rides the same pass
    # the sections still build (the payload shapes are untouched)
    assert result["annual"]["periods"][0]["period"] == "2023"
    assert result["annual"]["periods"][0]["metrics"]["receita_liquida"] == \
        50_000_000_000.0
    assert result["quarterly"] is not None
    assert "red_flags" in result
    assert "dva_payout" in result
    assert result["dva_payout"]["rows"], "DVA accounts ride the single pass"
    # the red-flags rows read the SAME pass (no second fetch — pinned
    # by counts["fetch"] == 1 above)


def test_v2216_overview_shared_quarterly_trims_to_section_depth(
        tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 3 (d) — the shared quarterly fetch is trimmed to
    each consumer's depth: view="main" ships ONE latest quarter in the
    quarterly section while the TTM ride still gets its 8-quarter window
    (the single call asked max(1, 5+3))."""
    _ovr_env(tmp_path, monkeypatch)
    from webui.services.financials import FinancialsService

    seen = {}
    import skills.cvm.financials.modes.quarterly as qmod
    _orig_q = qmod.quarterly

    def _spy_q(**kw):
        seen["periods"] = kw.get("periods")
        return _orig_q(**kw)
    monkeypatch.setattr(qmod, "quarterly", _spy_q)

    svc = FinancialsService()
    result = svc._build_overview("33000167000101", view="main")
    assert seen["periods"] == 8                 # max(1, _TTM_PERIODS + 3)
    assert len(result["quarterly"]["periods"]) == 1   # trimmed to main's 1


def test_v2216_statements_single_flight(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 4 — two concurrent statements() calls for the
    same (period, n) build ONCE: the second caller waits on the
    tk:stmt:{cache_key} lock, re-checks the payload cache inside it and
    rides the first caller's stored row."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}
    import threading as _th
    import time as _time

    def fake_build(self, tk, period, n):
        calls["n"] += 1
        # [v2.2.1.16] hold the single-flight lock a beat — time.sleep
        # (threading has no sleep; the earlier _th.sleep typo made the
        # first build RAISE, released the lock and double-built).
        _time.sleep(0.15)
        return {"ticker": tk, "status": "ok", "period_type": period,
                "labels": ["2023"], "dates": ["2023-12-31"],
                "statements": {"BPA": {"rows": []}}}

    monkeypatch.setattr(FinancialsService, "_build_statements", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()

    out = {}
    threads = [
        _th.Thread(target=lambda: out.setdefault(i, svc.statements(
            "PETR4", period="annual", periods=5)))
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls["n"] == 1, calls            # ONE build served both
    assert all(out[i].get("status") == "ok" for i in out)


def test_v2216_statements_swr_stale_serve(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 4 — statements() rides the SWR: a fingerprint
    change serves the STALE row immediately (no cache_note on fresh
    statements rows — the stale row gets the stale note) and the rebuild
    lands in the BACKGROUND (the next call reads the fresh row)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, period, n):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "period_type": period,
                "labels": ["2023"], "dates": ["2023-12-31"],
                "statements": {"BPA": {"rows": []}}}

    monkeypatch.setattr(FinancialsService, "_build_statements", fake_build)
    fps = {"now": "fp-A"}
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: fps["now"]))
    svc = FinancialsService()
    svc.statements("PETR4", period="annual", periods=5)   # the fp-A row lands
    assert calls["n"] == 1

    fps["now"] = "fp-B"                     # a statements sync landed
    r = svc.statements("PETR4", period="annual", periods=5)
    assert calls["n"] == 1                   # served STALE — no sync rebuild
    assert r["labels"] == ["2023"]           # the previous answer, now
    _swr_wait_idle(FinancialsService)
    assert calls["n"] == 2                    # the bg rebuild ran
    r2 = svc.statements("PETR4", period="annual", periods=5)
    assert calls["n"] == 2                   # the fresh row is a HIT


def test_v2216_red_flags_view_single_flight(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 4 — the red_flags_view() twin: two concurrent
    calls for one ticker build ONCE (the tk:``redflags`` lock + the
    in-lock cache re-check)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}
    import threading as _th
    import time as _time

    def fake_build(self, tk):
        calls["n"] += 1
        # [v2.2.1.16] time.sleep (threading has no sleep — the earlier
        # _th.sleep typo made the build RAISE and the lock double-fire).
        _time.sleep(0.15)
        return {"status": "ok", "kpis": [], "sections": []}

    monkeypatch.setattr(FinancialsService, "_build_red_flags_view",
                        fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()

    out = {}
    threads = [
        _th.Thread(target=lambda: out.setdefault(i, svc.red_flags_view(
            "PETR4")))
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls["n"] == 1, calls
    assert all(out[i].get("status") == "ok" for i in out)


def test_v2216_red_flags_view_swr_stale_serve(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 4 — red_flags_view() rides the SWR too: the
    stale row serves NOW with the stale note; the bg rebuild lands the
    fresh row; the next call is a hit."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"status": "ok", "kpis": [{"label": "Verificações",
                                          "value": "0"}], "sections": []}

    monkeypatch.setattr(FinancialsService, "_build_red_flags_view",
                        fake_build)
    fps = {"now": "fp-A"}
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: fps["now"]))
    svc = FinancialsService()
    svc.red_flags_view("PETR4")
    assert calls["n"] == 1

    fps["now"] = "fp-B"
    r = svc.red_flags_view("PETR4")
    assert calls["n"] == 1                   # stale served — no sync rebuild
    assert "segundo plano" in str(r.get("cache_note") or "")
    _swr_wait_idle(FinancialsService)
    assert calls["n"] == 2
    r2 = svc.red_flags_view("PETR4")
    assert calls["n"] == 2                  # fresh row hit
    assert "Pré-calculado" in str(r2.get("cache_note") or "")


def test_v2216_statements_moeda_note_and_dash(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 5 — the statements surface: a foreign-currency
    account renders "—" (valor_brl None) and the payload carries the
    disclosure note; an all-REAL pass carries NO note (byte-identical
    payload shape — the next test)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    # [v2.2.1.16] the seeded DFP/ITR pair (the skills-layer moeda tests'
    # own fixture pattern — tests/skills/cvm/financials/conftest.py:
    # PETROBRAS 2023+2022 annual + the 3.04 USD row + quarterly ITR):
    # the statements build reads the resolved root's own DBs, so the
    # connect paths + the db paths both point HERE.
    from tests.skills.cvm.financials.conftest import _make_dfp_db, _make_itr_db
    (tmp_path / "moeda").mkdir()
    dfp, itr = _make_dfp_db(tmp_path / "moeda"), _make_itr_db(tmp_path / "moeda")

    def m_dfp(read_only=True):
        c = sqlite3.connect(f"file:{dfp}?mode=ro" if read_only else str(dfp),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    def m_itr(read_only=True):
        c = sqlite3.connect(f"file:{itr}?mode=ro" if read_only else str(itr),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_dfp", m_dfp)
    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_itr", m_itr)
    monkeypatch.setattr("data_sources.cvm._db.dfp_db_path", lambda: dfp)
    monkeypatch.setattr("data_sources.cvm._db.itr_db_path", lambda: itr)

    # (the statements payload cache rides _fingerprint_statements — None
    #  skips it entirely: the honest always-build read for this pin)
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: None))
    svc = FinancialsService()
    # periods=1 — the 2023 annual column (the conftest's newest year;
    # the webui renders columns OLDEST-first, so a 2-period read would
    # put 2022's 45e9 at [0]).
    out = svc.statements("33000167000101", period="annual", periods=1)
    assert out["status"] == "ok"
    dre_rows = out["statements"]["DRE"]["rows"]
    by_code = {r["codigo"]: r for r in dre_rows}
    # the USD row (3.04) rides with valor_brl None → renders "—"
    assert by_code["3.04"]["values"][0] is None
    # REAL rows keep their scale-normalized values
    assert by_code["3.01"]["values"][0] == 50_000_000_000.0
    # the disclosure note names the foreign currency
    note = str(out.get("currency_note") or "")
    assert "USD" in note and "sem conversão disponível" in note


def test_v2216_statements_real_only_payload_has_no_note(tmp_path, monkeypatch):
    """[v2.2.1.16] ITEM 5 — an all-REAL pass carries NO currency_note key
    (the payload stays byte-identical for the 99.9% case — the ns bump
    only rebuilds; the shape never grows)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    # a REAL-only DB: the financials conftest DB minus the USD row
    # ([v2.2.1.16] the dir is created first — _make_dfp_db connects to
    # <dir>/dfp.db and sqlite won't create the parent directory).
    from tests.skills.cvm.financials.conftest import _make_dfp_db, _make_itr_db
    (tmp_path / "real").mkdir()
    dfp, itr = _make_dfp_db(tmp_path / "real"), _make_itr_db(tmp_path / "real")
    con = sqlite3.connect(str(dfp))
    con.execute("DELETE FROM contas WHERE moeda = 'USD'")
    con.commit()
    con.close()

    def m_dfp(read_only=True):
        c = sqlite3.connect(f"file:{dfp}?mode=ro" if read_only else str(dfp),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    def m_itr(read_only=True):
        c = sqlite3.connect(f"file:{itr}?mode=ro" if read_only else str(itr),
                            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_dfp", m_dfp)
    monkeypatch.setattr("skills.cvm.financials.fetchers.connect_itr", m_itr)
    monkeypatch.setattr("data_sources.cvm._db.dfp_db_path", lambda: dfp)
    monkeypatch.setattr("data_sources.cvm._db.itr_db_path", lambda: itr)
    monkeypatch.setattr(FinancialsService, "_fingerprint_statements",
                        staticmethod(lambda tk: None))
    svc = FinancialsService()
    out = svc.statements("33000167000101", period="annual", periods=2)
    assert out["status"] == "ok"
    assert "currency_note" not in out
    by_code = {r["codigo"]: r for r in out["statements"]["DRE"]["rows"]}
    assert "3.04" not in by_code            # the deleted row never rides
