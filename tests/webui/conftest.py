"""tests/webui/conftest.py — the webui suite's shared scaffolding.

[v2.1.12.1] THE REORG + [v2.2.0.12] THE ROUND DISSOLUTION — the
suite's ONE map (the standing rule of INSTRUCTIONS.md §20: one file
per AREA, never per-round): the 42 scattered files folded into 18
topical homes, and the v2.2.0 per-round files (test_v2203_round …
test_v22010_round) are DISSOLVED into those same homes — every landed
block carries a "[v2.2.0 → dissolved]" lineage banner naming its
round. No test_v22*_round.py files remain:

  test_painel.py            — the home page (absorbed test_home.py)
  test_carteira.py          — the money engine (test_portfolio.py +
                              test_portfolio_corp_actions.py + the
                              watch/alvo sections of the round files +
                              the v2.2.0 fee-mirror books)
  test_carteira_proventos.py — the portfolio proventos entitlement +
                              the honest PM ajustado + the income goal
                              (the v2.2.0.8/9 Visão-geral + donut pins)
  test_carteira_perf.py     — perf/views + the 💰 projection
  test_carteira_ir.py       — the IR helper (was test_ir_helper.py)
  test_carteira_operacoes.py — nota import + recurrence
  test_empresa_fundamentos.py — financials/filers/valuation/historical
                              (+ the v2.2.0.3 thesis route + FCO fixes)
  test_empresa_proventos.py — the dividends family + BDR agenda
  test_empresa_governanca.py — governance/IPE + shareholders + insiders
  test_mercado.py           — mercado + índices + correlação + fluxo +
                              the opções heat/P-C/light-ramp pins
  test_macro.py             — the macro page's service + the page's own
                              UI pins (the 20y windows, the CDI daily,
                              the focus split, the atividade pairs —
                              was scattered across the v2.2.10 round
                              file)
  test_ticker.py            — the 🏷️ Ticker page (the TickersService
                              sections/snapshot/busca + the page's
                              listing/busca UI pins)
  test_ferramentas.py       — comparison + screener + backtest
  test_opcoes.py            — the opções evolução + maturity pills
  test_engines.py           — quotes/live/sync/db_source + BDRx seed +
                              the SGS transport/preflight health book +
                              the v2.2.0 root-isolation/rev sweeps
  test_static_assets.py     — every app.js/app.css/template pin
                              (absorbed test_nav_polish.py + the
                              half_ticker frontend tests + every
                              v2.2.0 round's static pins)
  test_colors_registry.py   — the vocabulary registry + its JS mirror
  test_settings.py          — the ⚙️ schema + the accent palettes
                              (+ the v2.2.0 store-latch hardening)
  test_webui_core.py        — contract + validators + syslog
  test_boundary.py          — the spinoff seam (unchanged)

The per-area kits below, section by section:

  ── repo bootstrap ──  REPO + the ONE sys.path insert (every old file
     opened with its own copy of it) + the shared REPO/APP_JS paths the
     JS/CSS-pinning tests read.
  ── the bridge kit ──  the CNPJ constants + the _bridge() builder the
     ticker_map-backed bridge.db fixtures seed through.
  ── the root kit ──  memory_root (a bare isolated root — every engine
     degrades against it) and sector_root (the root + the concept
     trio's WHOLE sector in bridge.db, from the v1.28 screener suite:
     PETR3/PETR4 one CNPJ root, PRIO3, UGPA3, ITUB4 alone in Bancos,
     TEST4 with no sector).
  ── the HTTP kit ──  client — a TestClient over webui.app.create_app()
     with the portfolio no-op guards ([v1.22.4] no background metadata
     threads inside HTTP tests — the documented flaky-race fix). Files
     that need a seeded root or mocked engines define their own local
     `client` on top of memory_root/sector_root.
  ── the portfolio kit ──  the money-engine scaffolding: the fake
     quotes factory (closes + per-ticker refdates + a call counter —
     the superset of the three shapes that had drifted between the
     engine/v1223/v1224 suites), the svc fixture, the seeding helpers
     (_seed/_tx/_raw/_ladder), the proventos/perf fakes and the
     ddm/b3 dividends fixtures.
  ── the tools kit ──  the comparison/screener fake-fetch entries: the
     _entry() builder + the concept-trio constants (PETR4/PRIO3/UGPA3)
     the tool suites hand-compute against, plus VALE3 (the v1.27
     comparison pair). The v1.28 screener suite keeps its OWN trio
     local to its section of test_ferramentas.py — its hand-computed
     medians depend on PRIO3 carrying NO dividend yield, the mirror
     image of the concept trio's "0%" — the two shapes are
     deliberately not merged (SCR_PETR_ENTRY & co. since v2.1.12.1).
  ── the painel kit ──  the home-page shapes: the market snapshot, the
     isolated-settings bootstrap and the quotes/52w fallback fakes.
  ── the cotahist kit ──  cotahist_db — the synthetic cotahist.db the
     quotes-engine tests patch data_sources.b3.cotahist.catalog onto.

Run:  python -m pytest tests/webui -q
(the parent conftest's dependency guard covers the FULL agent tree —
tests/webui needs only its own chain, so a webui-only run in a lean
environment can pass AGENT_TEST_NO_DEPGUARD=1 to skip it)
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import pytest

# ── repo bootstrap ───────────────────────────────────────────────────────────
# ONE insert for the whole suite (the repo root, so `import webui…` /
# `import skills…` / `import data_sources…` resolve). The old per-file
# copies of this line are gone.
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

# [v1.28.12] HERMETIC COLLECTION — external review proved it: on a fresh
# clone with no .env, importing core.config raises RuntimeError
# ("PLANNER_MODEL is required in .env") and the webui suite dies at
# COLLECTION (60 failed / 175 errors before a single test runs). The
# webui tests never use the LLM config — this default exists solely so
# `import core.config` succeeds; a real .env always wins (setdefault).
# It disappears at the spin-off cut (SPINOFF.md: _vendor/config.py has
# no agent fields).
os.environ.setdefault("PLANNER_MODEL", "webui-test-local-model")

# [v2.2.2.2] APP_JS retired with the app.js split — the test-side
# read contract is tests/webui/js_bundle.py (base.html's script order
# IS the bundle; test files import WEBUI_JS from it).

# ── the bridge kit ───────────────────────────────────────────────────────────
# The CNPJ constants the bridge-seeding fixtures share (the concept
# companies, hand-copied from the CVM cadastro).
PETR = "33000167000101"      # PETR3 + PETR4 (one company, two classes)
PRIO = "02187300000111"
UGPA = "33252800000100"
TEST = "11222333000181"

SECTOR = "Petróleo e Gás"


def _bridge(root: Path, pairs: list[tuple[str, str]]) -> None:
    """A minimal bridge.db (ticker_map) under <root>/cvm — the caller
    must have created the cvm/ directory first."""
    b = sqlite3.connect(str(root / "cvm" / "bridge.db"))
    b.execute("""CREATE TABLE IF NOT EXISTS ticker_map (
        ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT, trading_name TEXT,
        cnpj TEXT, denom_social TEXT, denom_comerc TEXT, sit TEXT,
        setor_ativ TEXT, tp_merc TEXT, synced_at TEXT)""")
    for ticker, cnpj in pairs:
        b.execute("INSERT INTO ticker_map (ticker, cnpj) VALUES (?, ?)",
                  (ticker, cnpj))
    b.commit()
    b.close()


# ── the root kit ─────────────────────────────────────────────────────────────

# ── the singleton determinism kit ────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _pristine_portfolio_singletons():
    """[v2.2.0.5] Every test starts from a PRISTINE process-wide singleton.

    The wandering full-suite flake (the v2.2.0.4-era carteira failures —
    stale store reads via ``portfolio_service()``) came from singleton
    state that survives the test that created it: the module-level
    PortfolioService carries its loaded-store identity (mtime [+ now
    path]), the replay/quotes/live caches and the undo stack ACROSS
    tests, and the proventos module rides 60s TTL caches keyed by
    scope alone (``_RECV12_CACHE``/``_ADJ_CACHE`` — a test 20ms later
    sharing the "all" scope could hit the previous test's cache).
    Resetting every one of those surfaces BEFORE each test makes the
    suite order- and timing-independent — the v2.1.15.9 determinism
    contract extended to the singletons.

    Pure local resets (no network, no I/O); the per-test monkeypatched
    ``cfg.memory_root`` makes the next read reload that test's own file.
    """
    import webui.services.portfolio as pfmod
    sing = pfmod._portfolio_service
    sing._store = pfmod._empty_store()
    sing._loaded_mtime = None
    sing._loaded_path = None
    sing._load_error = None
    # THE ORPHANED-THREAD KILL [v2.2.0.5]: the forensic round proved the
    # wandering flake — a report's own read spawned the SINGLETON's
    # meta-backfill sequencer (_maybe_backfill_meta on incomplete
    # tickers), whose staggered _work thread (0,35s+ later, AFTER its
    # CVM fetch resumed) read-modify-wrote the CURRENT test's portfolio
    # file with a mid-seed store — wiping the just-seeded txs (disk
    # carried (u1, a1, t0); the report answered "no_txs"; the victim
    # KeyErrored on a missing key). The singleton NEVER spawns meta
    # threads in this suite: the method is a no-op at instance level
    # AND the spawn point is a no-op too. Dedicated meta tests run the
    # real machinery on THEIR OWN instances (instance patches win over
    # these class/singleton guards).
    # [v2.2.0.10] the once-flag is PATH-SCOPED now
    # (_meta_backfill_done_for) — the disarm rides the instance no-op
    # below (a sentinel string could never match every path).
    sing._maybe_backfill_meta = lambda: None
    sing._meta_backfill_done_for = None
    sing._spawn_meta_refresh = lambda ticker: None
    sing._meta_inflight = set()
    sing._rev += 1                     # invalidates every replay memo
    sing._replay_cache.clear()
    sing._undo_stack.clear()
    sing._undo_order.clear()
    sing._quotes = None
    sing._quotes_at = 0.0
    sing._quotes_seen = set()
    sing._session_date = ""
    sing._quotes_ok = None
    sing._live_map = None
    sing._live_seen = set()
    sing._live_at = 0.0
    sing._live_inflight = 0.0
    sing._live_meta = {}
    sing._live_eligible_cache = None
    import webui.services.portfolio_provents as ppmod
    ppmod._RECV12_CACHE.clear()
    ppmod._ADJ_CACHE.clear()
    # The settings singleton — same class of state (the reload
    # identity heals per-test, but the reset makes it deterministic
    # from the first read, exactly like the portfolio one above).
    # [v2.2.0.6] _load_failed rides the reset (deepseek 2: a corrupt-
    # file latch from one test must not block the next test's saves).
    import webui.services.settings as stmod
    stmod._settings_service._values = {}
    stmod._settings_service._loaded_mtime = None
    stmod._settings_service._loaded_path = None
    stmod._settings_service._load_failed = False
    # The perf module's TTL caches — key-collision-prone across tests
    # that share (ticker, window) shapes (the [v2.0.14] docstring's own
    # warning, generalized to the suite: 120s TTL spans ~6 tests).
    # [v2.2.0.10] _darf_cache is {root: {when, rows}} now (the
    # root-isolation sweep) — the reset clears every root's entry.
    import webui.services.portfolio_perf as pfperf
    pfperf._px_cache.clear()
    pfperf._cdi_cache.clear()
    pfperf._darf_cache.clear()
    # [v2.2.0.10] THE ROOT-ISOLATION SWEEP'S RESET LIST — every
    # root-keyed cache this round touched (a module-level cache that
    # survives a test would serve the PREVIOUS root's payload inside
    # its TTL — the same determinism contract everything above keeps;
    # the keys carry the root, the reset kills the cross-TTL bleed).
    import webui.services.proventos as provmod
    provmod._SPLIT_FACTOR_CACHE.clear()
    from data_sources.b3.cotahist import query_engine as _cotqe
    _cotqe._INSTRUMENT_CACHE.clear()
    import webui.services.company as compmod
    compmod._HEADER_MEMO.clear()
    compmod._HEADER_INFLIGHT.clear()
    import webui.services.ir_helper as irmod
    irmod._class_memo.clear()
    import skills.cvm.calculations.engines.dividends as diveng
    diveng._events_memo.clear()
    # the routes' TickersService singleton — the instance memos
    # (section payload + the shared snapshot) ride the same contract.
    import webui.routes.api as _api
    _api._tickers_service._section_memo.clear()
    _api._tickers_service._snap_memo.clear()
    # [v2.2.0.11] openai F9/F10 — the live-history walk's OWN memos:
    # the memo + its lock registry are root-scoped keys now, but a
    # cross-TTL serve (same scope/day/rev under a NEW root inside the
    # 90s window) needs the reset the rest of the sweep owns.
    with pfperf._LIVEHIST_MEMO_REGISTRY_LOCK:
        pfperf._LIVEHIST_MEMO.clear()
        pfperf._LIVEHIST_MEMO_LOCKS.clear()
    yield


@pytest.fixture(autouse=True)
def _no_live_overlay_network(monkeypatch):
    """[v2.1.15] THE SUITE-WIDE NO-NETWORK GUARD for the live-quote
    overlay: the PortfolioService's Yahoo chain is stubbed to the
    honest empty answer for EVERY test — no suite run may depend on
    (or wait on) the network. The dedicated overlay tests monkeypatch
    their own fake in the test body (a later setattr wins over this
    one); the intraday tests patch data_sources.quotes.live directly.
    """
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(
        pfmod, "_live_b3",
        lambda t: {"status": "ok", "symbols": [], "missing": list(t)})


@pytest.fixture()
def memory_root(tmp_path, monkeypatch):
    """An isolated memory_root (no synced DBs — every section degrades
    alone against it).

    [v1.28.14] WEBUI_DATA_ROOT is cleared too: the JSON stores ride the
    ONE catalog chain now (env beats the patched cfg.memory_root), so an
    ambient env var would silently break this fixture's isolation
    contract."""
    from core.config import cfg
    monkeypatch.delenv("WEBUI_DATA_ROOT", raising=False)
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    return tmp_path


@pytest.fixture()
def sector_root(tmp_path, monkeypatch):
    """An isolated memory_root with a bridge.db carrying a WHOLE SECTOR —
    PETR3/PETR4 (one CNPJ root, two classes) + PRIO3 + UGPA3 in
    'Petróleo e Gás' (the concept dashboard's own trio); ITUB4 alone in
    'Bancos'; TEST4 with no sector. The other sources (DFP/ITR/
    cotahist) degrade to empty against an empty root — the no-data
    paths."""
    from core.config import cfg
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True)
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b = sqlite3.connect(str(cvm / "bridge.db"))
    b.execute("""CREATE TABLE IF NOT EXISTS ticker_map (
        ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT, trading_name TEXT,
        cnpj TEXT, denom_social TEXT, denom_comerc TEXT, sit TEXT,
        setor_ativ TEXT, tp_merc TEXT, synced_at TEXT)""")
    rows = [
        ("PETR4", "PETR", "9512", "PETROBRAS", PETR, SECTOR),
        ("PETR3", "PETR", "9512", "PETROBRAS", PETR, SECTOR),
        ("PRIO3", "PRIO", "22148", "PRIO", PRIO, SECTOR),
        ("UGPA3", "UGPA", "20646", "ULTRAPAR", UGPA, SECTOR),
        ("ITUB4", "ITUB", "54862", "ITAU UNIBANCO", "60872504000123", "Bancos"),
        ("TEST4", "TEST", "", "TEST COMPANY", TEST, None),
    ]
    for tk, iss, cd, name, cnpj, setor in rows:
        b.execute(
            "INSERT INTO ticker_map (ticker, issuing, cd_cvm, trading_name, "
            "cnpj, setor_ativ) VALUES (?, ?, ?, ?, ?, ?)",
            (tk, iss, cd, name, cnpj, setor))
    b.commit()
    b.close()
    return tmp_path


# ── the HTTP kit ─────────────────────────────────────────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A TestClient over the real app factory, memory_root isolated AND
    the portfolio background metadata threads neutralized ([v1.22.4]:
    the boot-time backfill + the per-ticker spawn hit the REAL cvm
    bridge DBs from daemon threads and save the store mid-test — a
    flaky reload race; both the service class AND the router's
    singleton get the no-op)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_quotes_for", _fake_quotes_factory({}, {}))
    monkeypatch.setattr(pfmod.PortfolioService,
                        "_maybe_backfill_meta", lambda self: None)
    from webui.routes import portfolio as _pfroute
    monkeypatch.setattr(_pfroute._svc, "_spawn_meta_refresh",
                        lambda ticker: None)
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


# ── the portfolio kit ────────────────────────────────────────────────────────

def _fake_quotes_factory(quotes: dict[str, float],
                         refdates: dict[str, str] | None = None,
                         calls: list | None = None):
    """A quotes_for() stand-in: hand-set closes + per-ticker refdates
    (the stale-quote fixture axis) + an optional call counter (the
    quote-cache audit). The superset of the three shapes that had
    drifted between the engine/v1223/v1224 suites."""
    refdates = refdates if refdates is not None else {}

    def _fake(tickers):
        if calls is not None:
            calls.append(list(tickers))
        return {
            "status": "ok",
            "session_date": max(refdates.values()) if refdates
                            else "2026-11-21",
            "symbols": [{"ticker": t, "close": quotes[t],
                         "refdate": refdates.get(t, "2026-11-21")}
                        for t in tickers if t in quotes],
        }
    return _fake


@pytest.fixture()
def svc(tmp_path, monkeypatch):
    """A fresh PortfolioService; store under tmp_path; quotes faked;
    the background CVM metadata threads neutralized (network + daemon
    threads have no place in a deterministic money suite)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod
    quotes: dict[str, float] = {}
    refdates: dict[str, str] = {}
    calls: list = []
    monkeypatch.setattr(pfmod, "_quotes_for",
                        _fake_quotes_factory(quotes, refdates, calls))
    monkeypatch.setattr(pfmod.PortfolioService,
                        "_maybe_backfill_meta", lambda self: None)
    s = pfmod.PortfolioService()
    monkeypatch.setattr(s, "_spawn_meta_refresh", lambda ticker: None)
    s._test_quotes = quotes          # type: ignore[attr-defined]
    s._test_refdates = refdates      # type: ignore[attr-defined]
    s._test_calls = calls            # type: ignore[attr-defined]
    return s


def _seed(svc, user="Ana", account="Principal", broker="XP"):
    """One user + one account; returns (user_id, account_id)."""
    u = svc.create_user({"name": user})
    assert u["ok"], u
    a = svc.create_account({"user_id": u["user"]["id"], "name": account,
                            "broker": broker})
    assert a["ok"], a
    return u["user"]["id"], a["account"]["id"]


def _tx(svc, aid, **kw):
    """One transaction (the engine suite's default PETR4 buy)."""
    body = {"account_id": aid, "ticker": "PETR4", "type": "buy",
            "quantity": 100, "price": 10.0, "fees": 0.0,
            "date": "2026-01-05"}
    body.update(kw)
    return svc.create_tx(body)


def _raw(svc, aid):
    """The account's replay positions {ticker: {qty, pm, realized}}."""
    snap = svc._snapshot()
    acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
    return svc._replay_for(aid, acc_txs)[0]


def _ladder(svc, aid, ticker):
    """The account's per-ticker ladder rows (the drawer's walk)."""
    snap = svc._snapshot()
    acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
    return svc._ticker_ladder(acc_txs, ticker)


def _fake_prices(monkeypatch, series):
    """portfolio_perf._price_map over hand-set {ticker: [(date, close)]}."""
    import webui.services.portfolio_perf as pp

    def _pm(ticker, date_from, date_to):
        rows = [(d, c) for d, c in series.get(ticker, [])
                if date_from <= d <= date_to]
        return ([d for d, _ in rows], [c for _, c in rows])

    monkeypatch.setattr(pp, "_price_map", _pm)


def _fake_events(monkeypatch, events):
    """portfolio_provents._events over hand-set {ticker: [event]}.
    [v2.1.13.1] the fake accepts the offline kwarg (the grid paths now
    read events_for(offline=True) — see the v2.1.13.1 stall fix)."""
    import webui.services.portfolio_provents as pp
    monkeypatch.setattr(
        pp, "_events",
        lambda tk, offline=False: events.get(tk, []))


@pytest.fixture()
def fake_ddm(tmp_path, monkeypatch):
    """A tiny ddm dividends.db + the catalog connect pointed at it."""
    p = tmp_path / "ddm-dividends.db"
    conn = sqlite3.connect(p)
    conn.execute("""CREATE TABLE dividends (
        ticker TEXT NOT NULL, tipo TEXT, value REAL,
        record_date TEXT, ex_date TEXT, payment_date TEXT,
        synced_at TEXT,
        PRIMARY KEY (ticker, record_date, tipo))""")
    rows = [
        # DDM-only event the B3 provents API missed
        ("PETR4", "Dividendo", 0.90, "2026-09-01", "2026-09-02",
         "2026-09-20"),
        # duplicate of the B3 row below (±1 day, same rate) → dropped
        ("PETR4", "JCP", 0.30, "2026-06-04", "2026-06-05",
         "2026-06-30"),
        # different type on the same date as the B3 JCP → kept
        ("PETR4", "Dividendo", 0.55, "2026-06-04", "2026-06-05",
         "2026-06-30"),
    ]
    conn.executemany(
        "INSERT INTO dividends VALUES (?,?,?,?,?,?,?)",
        [(*r, "2026-11-01") for r in rows])
    conn.commit()
    conn.close()

    import data_sources.ddm.dividends.catalog as catalog

    def _connect(read_only=True):
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(catalog, "connect", _connect)
    return p


def _seed_b3_events(tmp_path, monkeypatch, rows):
    """A tiny b3 dividends.db with cash_dividends rows for PETR4."""
    p = tmp_path / "b3-dividends.db"
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE cash_dividends (
        ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
        last_date_prior TEXT, rate REAL, related_to TEXT,
        payment_date TEXT, remarks TEXT)""")
    conn.executemany(
        "INSERT INTO cash_dividends "
        "(ticker,label,isin_code,approved_on,last_date_prior,"
        "rate,related_to,payment_date,remarks) "
        "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()

    import data_sources.b3.dividends.catalog as b3cat

    def _connect(read_only=True):
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(b3cat, "connect", _connect)
    return p


# ── the tools kit ────────────────────────────────────────────────────────────

def _entry(ticker: str, *, val=None, fin=None, div=None, grw=None, mkt=None,
           hist_monthly=None, hist_daily=None, error: str = "") -> dict:
    """One fake per-ticker fetch entry (the _fetch_one output shape) —
    the superset signature (the comparison pair carries div + hist, the
    concept trio rides val/fin/grw/mkt only)."""
    return {"ticker": ticker, "val": val or {}, "fin": fin or {},
            "div": div or {}, "grw": grw or {}, "mkt": mkt or {},
            "hist_monthly": hist_monthly or [], "hist_daily": hist_daily or [],
            "error": error}


# The concept trio (PETR4 / PRIO3 / UGPA3) from the concept dashboard —
# the superset of the v1.28.1/v1.28.4 shapes plus the v1.27 pair's
# extras (fractions as fractions — apply_fmt does the ×100). The v1.28
# screener suite keeps its OWN trio in test_screener.py (its medians
# hand-compute over a PRIO3 with NO dividend yield).
PETR_ENTRY = _entry(
    "PETR4",
    val={"price": 40.87, "market_cap": 338.85e9, "ev": 500.0e9,
         "total_shares": 8.29e9,
         "p_l": 2.60, "p_vpa": 0.81, "p_ebit": 1.85, "ev_ebitda": 2.56,
         "psr": 0.63, "ev_sales": 1.24,
         "roe": 0.3119, "roa": 0.1065, "margem_liquida": 0.2416,
         "ocf_margin": 0.3976, "dividend_yield": 0.1061, "dpa": 4.20,
         "divida_pl": 0.92, "divida_liquida_ebitda": 0.66,
         "liquidez_corrente": 0.71},
    fin={"receita_liquida": 497.55e9, "ebitda": 155.37e9,
         "lucro_liquido": 110.61e9, "marg_bruta": 0.4763, "payout": 0.55},
    grw={"receita_yoy": 0.0042, "lucro_yoy": 0.0096},
    mkt={"price": 40.87, "price_date": "2026-11-24", "var_day": 0.012},
    hist_monthly=[{"date": "2026-10", "close": 38.0},
                  {"date": "2026-11", "close": 40.87}],
    hist_daily=[{"date": "2026-10-31", "close": 38.0},
                {"date": "2026-11-28", "close": 40.87}],
)
PRIO_ENTRY = _entry(
    "PRIO3",
    val={"price": 60.54, "market_cap": 45.84e9, "p_l": 11.87,
         "p_vpa": 1.78, "ev_ebitda": 6.47, "roe": 0.1498,
         "marg_ebitda": 0.4919, "dividend_yield": 0.0, "dpa": 0.0,
         "total_shares": 0.76e9, "ev": 90.0e9},
    fin={"receita_liquida": 15.58e9, "ebitda": 7.67e9, "payout": 0.10},
    grw={"receita_yoy": 0.0852},
    mkt={"price": 60.54, "price_date": "2026-11-24", "var_day": -0.004},
)
UGPA_ENTRY = _entry(
    "UGPA3",
    val={"price": 33.39, "market_cap": 35.66e9, "p_l": 13.29,
         "p_vpa": 2.01, "ev_ebitda": 6.84, "roe": 0.1514,
         "marg_ebitda": 0.0361, "dividend_yield": 0.0389,
         "total_shares": 1.07e9, "ev": 60.0e9},
    fin={"receita_liquida": 142.37e9, "ebitda": 5.14e9},
    grw={"receita_yoy": 0.0664},
    mkt={"price": 33.39, "price_date": "2026-11-24", "var_day": 0.003},
)

# The whole deduped sector (PETR3 folded into PETR4) in fetch order.
SECTOR_ENTRIES = [PETR_ENTRY, PRIO_ENTRY, UGPA_ENTRY]

# The v1.27 comparison pair (PETR4/VALE3 from the real engines).
VALE_ENTRY = _entry(
    "VALE3",
    val={"price": 75.68, "market_cap": 322.66e9,
         "p_l": 77.17, "p_vpa": 1.71, "ev_ebitda": 8.49, "psr": 1.54,
         "roe": 0.0221, "roa": 0.0088, "margem_liquida": 0.0199,
         "marg_ebitda": 0.1551, "dividend_yield": 0.0724},
    fin={"receita_liquida": 213.59e9, "ebitda": 33.14e9,
         "lucro_liquido": 11.81e9, "marg_bruta": 0.3498, "payout": 1.0},
    div={"event_count": 4},
    grw={"receita_yoy": -0.0006},
    mkt={"price": 75.68, "price_date": "2026-11-24", "var_day": -0.008},
    hist_monthly=[{"date": "2026-11", "close": 75.68}],
    hist_daily=[{"date": "2026-11-28", "close": 75.68}],
)


def _screened(memory_root, monkeypatch, entries=None):
    """screen() with the engines faked — the bridge sector stays real."""
    from webui.services.screener import ScreenerService
    if entries is not None:
        monkeypatch.setattr(ScreenerService, "_fetch_all",
                            lambda self, peers: entries)
    monkeypatch.setattr(ScreenerService, "_fingerprint",
                        lambda self, tks: None)   # cache OFF for unit paths
    return ScreenerService().screen("PETR4")


# ── the painel kit ───────────────────────────────────────────────────────────

def _snap_fixture() -> dict:
    """The market snapshot: 3 ETFs, 2 BDRs (one up, one down), a native
    and a FII — every instrument kind a ticker KPI card can badge.

    [v1.28.2] rows carry bdi_code (2=equity, 12=FII, 14=ETF, 34/35/36=
    BDR): the snapshot's universe spans the share-like instruments and
    the ranking cards slice it in the service (natives stay bdi 2).
    """
    def sym(tk, name, close, prev, trades, bdi=2):
        return {"ticker": tk, "name": name, "bdi_code": bdi,
                "close": close, "prev_close": prev,
                "variation_pct": (close / prev - 1) * 100 if prev else None,
                "volume": 1e6, "trade_count": trades}
    return {"status": "ok", "session_date": "2026-11-24", "count": 7,
            "symbols": [
                sym("BOVA11", "ISHARES BOVA", 129.35, 127.80, 9000, bdi=14),
                sym("SMAL11", "ISHARES SMAL", 122.10, 124.00, 4500, bdi=14),
                sym("IVVB11", "ISHARES S&P 500", 345.60, 343.10, 3200, bdi=14),
                sym("AAPL34", "APPLE BDR", 25.40, 23.90, 400, bdi=34),   # +6,27%
                sym("MSBR34", "MSFT-WTF BDR", 8.10, 8.40, 400, bdi=34),  # -3,57%
                sym("PETR4", "PETROBRAS", 40.87, 40.38, 88000),          # a native
                sym("HGBS11", "CSHG BOX FII", 102.30, 101.80, 700, bdi=12),
            ]}


def _isolated_settings(tmp_path, monkeypatch):
    """A fresh settings store (no file → schema defaults) + the home
    engines stubbed so no real DB is ever touched.

    [v2.0.18] ``_live_quotes`` joins the stubs: the default home.kpis
    now carries the LIVE indices/crypto block, and a live-chain call
    inside a test would hit the network (rate-limited sandboxes make
    the suite slow/flaky). The deterministic fake returns every
    requested key as MISSING — the honest degraded shape — so the
    per-key degradation path is what the suite exercises; the one
    dedicated live-card test patches its own fake."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.home as homemod
    monkeypatch.setattr(homemod, "_quotes_for",
                        lambda s: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_range_52w",
                        lambda s: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_series_52w",
                        lambda s, max_points=40: {"status": "not_synced"})
    monkeypatch.setattr(
        homemod, "_live_quotes",
        lambda keys: {"status": "ok", "quotes": [],
                      "missing": list(keys)})
    return homemod


def _fake_quotes_for(syms):
    """The per-symbol fallback — POMO4 is the paper the snapshot window
    missed (illiquid, silent 10+ sessions)."""
    rows = {"POMO4": {"ticker": "POMO4", "name": "MARCOPOLO", "bdi_code": 2,
                      "close": 2.44, "prev_close": 2.40,
                      "variation_pct": 1.67, "volume": 1e5,
                      "trade_count": 340}}
    return {"status": "ok", "session_date": "2026-11-24",
            "symbols": [rows[s] for s in syms if s in rows]}


def _fake_range_52w(syms):
    rows = {"BOVA11": {"ticker": "BOVA11", "high_52": 140.10, "low_52": 118.30},
            "POMO4": {"ticker": "POMO4", "high_52": 3.10, "low_52": 2.20}}
    return {"status": "ok", "symbols": [rows[s] for s in syms if s in rows]}


# ── the cotahist kit ─────────────────────────────────────────────────────────

@pytest.fixture
def cotahist_db(tmp_path, monkeypatch):
    """A synthetic cotahist.db (the v1.28.3 suite's fixture pattern)."""
    from data_sources.b3.cotahist.catalog import SCHEMA_SQL
    db_path = tmp_path / "cotahist.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL.replace(
        "DROP TABLE IF EXISTS cotahist;\n", ""))
    conn.commit()
    conn.close()

    def mock_db_path():
        return db_path

    def mock_connect(read_only=True):
        c = sqlite3.connect(
            f"file:{db_path}?mode=ro" if read_only else str(db_path),
            uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(
        "data_sources.b3.cotahist.catalog.db_path", mock_db_path)
    monkeypatch.setattr(
        "data_sources.b3.cotahist.catalog.connect", mock_connect)
    return db_path
