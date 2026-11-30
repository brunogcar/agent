"""tests/webui/test_backtest.py — the Backtest tool area (the
Ferramentas page's third family + the per-ticker simulator endpoints).

Focused (the user's standing rule: "no need to worry too much about the
tests, just add important ones if really needed"). What actually matters
in a simulator — the NUMBERS and the GUARDS:

  1.  ENGINE MATH, hand-computed on a 25-bar synthetic series:
      buy & hold +60% (100 shares @ 10 → 16), the fee guard (99 shares
      when R$ 10 corretagem must fit inside R$ 1.000 → +57,4%), 50%
      position sizing (+30%), the ma_cross stop-loss path (enter 29,
      stop at 10 = −65,52%, re-enter 10, signal-exit 10 = 0% → −64,6%
      total — exactly the REPL verification), max drawdown measured
      from the PEAK (1.034 → 354 = 65,76%), profit factor 0 when every
      trade loses, entry/exit markers, and the underwater curve.
  2.  SIGNAL EVALUATION — the step-function lookup honours "most recent
      ≤ date", the scale conversion (ROE 20% in the form → 0,20 fraction
      the engines emit), composite entry is AND ('all') and its exit is
      OR ('any').
  3.  THE FUNDAMENTAL PATH — a patched _precompute_signals drives a
      value_pe run: entry only under the threshold, exit_on_signal at
      the reversal, max_holding when left on, and the honest warning
      when a metric series is MISSING (the "sync CVM" note).
  4.  VALIDATION — bad strategy, out-of-bounds engine params, malformed
      / inverted dates, sma fast ≥ slow, and the date clamping to the
      ticker's own price range.
  5.  CLEAN PRICE FETCH — bdi_code=2 preferred (DIR/REC rights rows at
      R$ 0,50 dropped), per-date dedupe (highest volume wins), fallback
      to the plain market filter when a ticker has no lote-padrão rows.
  6.  PURE HELPERS — _sma_series (None until the window fills),
      _drawdown_series, _downsample_indices (first/last always kept).
  7.  HTTP — meta (8 strategies, presets, range), run (buy_hold ok,
      validation error → 400 JSON, text/plain body → 400 — the v1.22
      CSRF rule).
  8.  [v1.28.5] THE EXIT-RULE CONTRACT — the exit thresholds the fixed
      UI toggles are in the strategy catalog, and the pairing the Trade
      Log's audit line advertises is true BY CONSTRUCTION (every
      entrada has its saída; a leftover position is force-closed at the
      last close, reason "fim do período").
  9.  [v1.28.1] THE TAB IS GONE — the Backtest TAB left the company
      page (the simulator moved to the Ferramentas page); the tab
      fragment 404s, the unknown-tab page redirects to the overview
      (the 302 folded in from the retired v1.25 page test), and the
      per-ticker endpoints the TOOL calls stay alive.

Run:  python -m pytest tests/webui/test_backtest.py -v
"""
from __future__ import annotations

import pytest

from tests.webui.conftest import sector_root  # noqa: F401
from webui.services.backtest import (
    BacktestService, STRATEGY_SPECS, _drawdown_series,
    _downsample_indices, _sma_series,
)


# ── the synthetic world ─────────────────────────────────────────────────────
# TWO series, each hand-computed:
#   PRICES (25 bars) — the ma_cross/stop study: prices rise 10→30 so
#   SMA(5) crosses above SMA(20) first at idx 19 (close 29); the crash
#   to 10 trips the 20% stop; recovery re-crosses; ends flat at 10.
#   BH_PRICES (10 bars) — the money math: buy 100 @10, end at 16 (+60%).
CLOSING = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
           25, 26, 27, 28, 29, 30, 10, 10, 10, 10]
PRICES = [("2026-01-%02d" % (i + 1), p) for i, p in enumerate(CLOSING)]
RANGE = ("2026-01-01", "2026-01-25")
DATES = {"start_date": "2026-01-01", "end_date": "2026-01-25"}

BH_CLOSING = [10, 10, 11, 12, 13, 14, 15, 5, 15, 16]
BH_PRICES = [("2026-01-%02d" % (i + 1), p) for i, p in enumerate(BH_CLOSING)]
BH_RANGE = ("2026-01-01", "2026-01-10")
BH_DATES = {"start_date": "2026-01-01", "end_date": "2026-01-10"}


def _mk(monkeypatch, prices, rng):
    s = BacktestService()
    monkeypatch.setattr(s, "_clean_prices", lambda t, f, e: list(prices))
    monkeypatch.setattr(s, "_price_range", lambda t: rng)
    return s


@pytest.fixture()
def svc(monkeypatch):
    """A service pinned to the 25-bar synthetic price world."""
    return _mk(monkeypatch, PRICES, RANGE)


@pytest.fixture()
def svc10(monkeypatch):
    """The 10-bar world (buy & hold gains — the money-math checks)."""
    return _mk(monkeypatch, BH_PRICES, BH_RANGE)


# ── 1. engine math (hand-computed) ──────────────────────────────────────────

def test_buy_hold_math(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold", initial_capital=1000))
    assert r["status"] == "ok"
    t = r["trades"][0]
    assert (t["shares"], t["entry_price"], t["exit_price"]) == (100, 10, 16)
    assert t["exit_reason"] == "end_of_period"
    assert r["performance"]["total_return_pct"] == 60.0
    assert r["performance"]["buy_hold_return_pct"] == 60.0
    assert r["performance"]["alpha_vs_buy_hold"] == 0.0


def test_fee_fits_inside_cash(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold",
                             initial_capital=1000, fee_brl=10))
    # int(1000/10)=100 shares would cost 1010 — the guard walks to 99
    assert r["trades"][0]["shares"] == 99
    # 99×16 − 10 = 1574 → +57,4%
    assert r["performance"]["total_return_pct"] == 57.4


def test_position_sizing_half(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold",
                             initial_capital=1000, position_pct=50))
    # 50 shares @10 (cash 500) → 500 + 50×16 = 1300 → +30%
    assert r["performance"]["total_return_pct"] == 30.0


def test_ma_cross_stop_loss_path(svc):
    r = svc.run("T", dict(DATES, strategy="ma_cross", sma_fast=5, sma_slow=20,
                          initial_capital=1000, stop_loss_pct=20))
    trades = r["trades"]
    assert [(t["entry_price"], t["exit_price"], t["exit_reason"])
            for t in trades] == [(29, 10, "stop_loss"), (10, 10, "signal")]
    assert [t["return_pct"] for t in trades] == [-65.52, 0.0]
    assert r["performance"]["total_return_pct"] == -64.6
    # equity peaked at 1.034 (34 shares × 30) then fell to 354 → 65,76%
    assert r["performance"]["max_drawdown_pct"] == 65.76
    # every trade lost-or-zero → PF 0, win rate 0
    assert r["performance"]["profit_factor"] == 0.0
    assert r["performance"]["win_rate_pct"] == 0.0
    assert r["performance"]["avg_holding_days"] == 2.0
    # the trade markers ride the payload (the price chart reads them)
    assert r["curves"]["entries"] == [{"date": "2026-01-20", "price": 29},
                                      {"date": "2026-01-22", "price": 10}]
    assert [e["reason"] for e in r["curves"]["exits"]] == ["stop_loss", "signal"]
    # the underwater curve hangs BELOW zero (the static's convention)
    assert min(r["curves"]["drawdown"]) == -65.76


def test_max_holding_exit(svc):
    r = svc.run("T", dict(DATES, strategy="ma_cross", sma_fast=5, sma_slow=20,
                          initial_capital=1000, max_holding_days=1))
    assert all(t["exit_reason"] in ("max_holding", "signal",
                                    "end_of_period") for t in r["trades"])
    assert any(t["exit_reason"] == "max_holding" for t in r["trades"])


def test_buy_hold_ignores_stops_and_never_reenters(svc):
    r = svc.run("T", dict(DATES, strategy="buy_hold", initial_capital=1000,
                          stop_loss_pct=50, take_profit_pct=5,
                          max_holding_days=1))
    assert len(r["trades"]) == 1
    assert r["trades"][0]["exit_reason"] == "end_of_period"


# ── 2. signal evaluation ────────────────────────────────────────────────────

def test_signal_ok_step_scale_and_modes():
    from webui.services.backtest import BacktestService as S
    signal = {"pe": {"2026-01-05": 4.0, "2026-01-15": 9.0},
              "roe": {"2026-01-05": 0.25, "2026-01-15": 0.08}}
    conds = [
        {"key": "pe_max", "metric": "pe", "op": "<", "scale": 1.0},
        {"key": "roe_min", "metric": "roe", "op": ">", "scale": 0.01},
    ]
    th = {"pe_max": 5.0, "roe_min": 20.0}  # 20% form → 0.20 fraction
    # 2026-01-10: pe step = 4.0 (< 5 ✓), roe step = 0.25 (> 0.20 ✓) → AND ok
    assert S._signal_ok(conds, "2026-01-10", signal, th, "all") is True
    # 2026-01-20: pe = 9.0 (✗), roe = 0.08 (✗) → AND fails, OR fails
    assert S._signal_ok(conds, "2026-01-20", signal, th, "all") is False
    # OR mode: one leg holding is enough (composite exit semantics)
    th2 = {"pe_max": 1.0, "roe_min": 20.0}
    assert S._signal_ok(conds, "2026-01-20", signal, th2, "any") is False
    th3 = {"pe_max": 10.0, "roe_min": 50.0}   # pe 9 < 10 ✓, roe 8% < 50% ✗
    assert S._signal_ok(conds, "2026-01-20", signal, th3, "any") is True
    # before the first observation → no signal
    assert S._signal_ok(conds, "2026-01-01", signal, th, "all") is False


# ── 3. the fundamental path (patched signal precompute) ─────────────────────

_PE_SERIES = {"pe": {"2026-01-0%d" % d: (4.0 if d <= 6 else 9.0)
                     for d in range(1, 10)}}


def test_value_pe_entry_exit_and_max_holding(svc, monkeypatch):
    import skills.cvm.backtest.helpers as helpers
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: dict(_PE_SERIES))
    # pe < 5 from day 1; exit_on_signal pe > 8 fires on day 7
    r = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000,
                          exit_on_signal=True, pe_exit=8))
    trades = r["trades"]
    assert trades and trades[0]["entry_date"] == "2026-01-01"
    assert trades[0]["exit_date"] == "2026-01-07"
    assert trades[0]["exit_reason"] == "signal"
    # without exit_on_signal: max_holding (defaults 252 — capped by the
    # period end) → end_of_period with exit reason fallback
    r2 = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000,
                           max_holding_days=3))
    assert r2["trades"][0]["exit_reason"] == "max_holding"
    assert r2["trades"][0]["holding_days"] == 3


def test_value_pe_missing_metric_warns(svc, monkeypatch):
    import skills.cvm.backtest.helpers as helpers
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: {"pe": {}})
    r = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000))
    assert r["status"] == "ok"
    assert r["performance"]["num_trades"] == 0
    assert any("P/L" in w and "sincronize" in w for w in r["warnings"])
    # the generic no-entry warning must NOT double up on the missing one
    assert len(r["warnings"]) == 1


# ── 4. validation ───────────────────────────────────────────────────────────

def test_validation_errors(svc):
    cases = [
        ({"strategy": "nope"}, "Estratégia inválida"),
        ({"strategy": "value_pe", "initial_capital": 10}, "initial_capital"),
        ({"strategy": "value_pe", "position_pct": 200}, "position_pct"),
        ({"strategy": "value_pe", "start_date": "13/01/2026"}, "Período inválido"),
        ({"strategy": "value_pe", "start_date": "2026-01-25",
          "end_date": "2026-01-01"}, "anterior à final"),
        ({"strategy": "ma_cross", "sma_fast": 300}, "Média rápida"),
        ({"strategy": "ma_cross", "sma_fast": 100, "sma_slow": 50},
         "menor que a lenta"),
        ({"strategy": "value_pe", "start_date": "2026-02-01",
          "end_date": "2026-03-01"}, "não cruza o histórico"),
    ]
    for body, frag in cases:
        r = svc.run("T", body)
        assert r.get("_error") and frag in r["_error"], (body, r)


def test_dates_clamp_to_range(svc):
    r = svc.run("T", {"strategy": "buy_hold", "initial_capital": 1000,
                      "start_date": "2015-01-01", "end_date": "2030-01-01"})
    assert r["status"] == "ok"
    assert r["period"]["start"] == "2026-01-01"
    assert r["period"]["end"] == "2026-01-25"


def test_no_prices_error(svc):
    svc._clean_prices = lambda t, f, e: [("2026-01-01", 10.0)]
    r = svc.run("T", dict(DATES, strategy="buy_hold"))
    assert "Sem preços suficientes" in r["_error"]


# ── 5. the clean price fetch ────────────────────────────────────────────────

def test_clean_prices_bdi_and_dedupe(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    rows = [
        # day 1: the real share + a DIR/REC right + a low-volume dupe
        ("2026-01-01", "T", 2, 10, 10.0, 1_000_000),
        ("2026-01-01", "T", 14, 10, 0.5, 25_000),
        ("2026-01-01", "T", 2, 10, 10.5, 500),     # dupe — loses on volume
        # day 2: only a rights row (the 0.5 trap)
        ("2026-01-02", "T", 2, 10, 11.0, 800_000),
        ("2026-01-02", "T", 96, 10, 0.5, 25_000),
    ]
    conn.executemany("INSERT INTO cotahist VALUES (?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    s = BacktestService()
    monkeypatch.setattr(s, "_cotahist_path", lambda: db)
    series = s._clean_prices("T", "2026-01-01", "2026-01-31")
    # one row per date, the rights rows dropped, the max-volume dupe won
    assert series == [("2026-01-01", 10.0), ("2026-01-02", 11.0)]


def test_clean_prices_fallback_without_bdi2(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    # a paper with ONLY odd bdi codes (BDR-ish) — the fallback keeps it
    conn.execute("INSERT INTO cotahist VALUES ('2026-01-01','T',82,10,3.0,10)")
    conn.commit()
    conn.close()
    s = BacktestService()
    monkeypatch.setattr(s, "_cotahist_path", lambda: db)
    assert s._clean_prices("T", "2026-01-01", "2026-01-31") == [("2026-01-01", 3.0)]


# ── 6. pure helpers ─────────────────────────────────────────────────────────

def test_sma_series():
    out = _sma_series([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2:] == [2.0, 3.0, 4.0]


def test_drawdown_series():
    # negatives — the classic underwater form (0 = at the peak)
    assert _drawdown_series([100, 120, 60, 90]) == [0.0, 0.0, -50.0, -25.0]


def test_downsample_indices():
    assert _downsample_indices(10, 100) == list(range(10))
    idx = _downsample_indices(2500, 1000)
    assert len(idx) <= 1001 and idx[0] == 0 and idx[-1] == 2499
    assert idx == sorted(idx)


# ── 7. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    # [v1.28.12] HERMETIC — external review proved the old fixture's
    # hole: it pointed memory_root at REPO/"memory_db" (the REAL synced
    # DBs — read-only), so on a fresh clone with no cotahist.db the
    # meta endpoint degraded to the "_error" payload and test_http_meta
    # died at KeyError: 'status' (60 failed / 175 errors at collection
    # was the sibling disease). Now the fixture SYNTHESIZES its own
    # cotahist.db (the BH_PRICES world — same dates, market_type 10,
    # bdi 2) and _cotahist_path points at it: no real DB, no live sync,
    # runs green on any clone.
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    conn.executemany(
        "INSERT INTO cotahist VALUES (?, 'PETR4', 2, 10, ?, 1000)",
        [(d, p) for d, p in BH_PRICES])
    conn.commit()
    conn.close()
    monkeypatch.setattr(BacktestService, "_cotahist_path", lambda self: db)
    monkeypatch.setattr(BacktestService, "_clean_prices",
                        lambda self, t, f, e: list(BH_PRICES))
    monkeypatch.setattr(BacktestService, "_price_range",
                        lambda self, t: BH_RANGE)
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_meta(client):
    r = client.get("/api/webui/company/PETR4/backtest/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    names = [s["name"] for s in body["strategies"]]
    assert names == list(STRATEGY_SPECS)            # all 8, in order
    pe = body["strategies"][0]
    assert pe["entry"][0]["key"] == "pe_max" and pe["entry"][0]["default"] == 5.0
    assert [p["label"] for p in body["presets"]] == ["1A", "3A", "5A", "10A", "Máximo"]
    assert body["range"]["first"] <= body["defaults"]["start_date"]


def test_http_run_ok_and_errors(client):
    r = client.post("/api/webui/company/PETR4/backtest/run",
                    json=dict(BH_DATES, strategy="buy_hold", initial_capital=1000))
    assert r.status_code == 200
    assert r.json()["performance"]["total_return_pct"] == 60.0
    # validation error → 400 + JSON (never a plain-text 500)
    r2 = client.post("/api/webui/company/PETR4/backtest/run",
                     json={"strategy": "nope"})
    assert r2.status_code == 400
    assert "Estratégia inválida" in r2.json()["_error"]
    # the v1.22 CSRF rule: text/plain must not parse
    r3 = client.post("/api/webui/company/PETR4/backtest/run",
                     content='{"strategy":"buy_hold"}',
                     headers={"Content-Type": "text/plain"})
    assert r3.status_code == 400
    assert "JSON" in r3.json()["_error"]


# ── 8. [v1.28.5] the exit-rule contract + the pairing audit ─────────────────

# The flat world — 25 bars at R$ 10,00: any entry condition fires, no
# stop/max-holding interferes, and the last bar closes every position
# (the pairing audit's clean stage).
FLAT_PRICES = [(f"2026-01-{d:02d}", 10.0) for d in range(1, 26)]
FLAT_RANGE = ("2026-01-01", "2026-01-25")


def test_bt_meta_carries_exit_conditions():
    """The exit thresholds the fixed UI toggles below the checkbox are
    in the strategy catalog — labeled, bounded, defaulted (they were
    always in the payload; the form just drew them above the toggle).
    Asserted on STRATEGY_SPECS (the catalog meta() serves verbatim)
    so the test stays DB-free."""
    from webui.services.backtest import STRATEGY_SPECS
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["key"] == "pe_exit"
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["label"] == "Sair se P/L acima de"
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["default"] == 10.0
    assert STRATEGY_SPECS["composite"]["exit"][0]["key"] == "pe_exit"
    assert len(STRATEGY_SPECS["composite"]["exit"]) == 2
    # technical/buy_hold carry no exit conditions — the toggle itself
    # hides for those kinds (the UI's hasExitConds gate).
    assert STRATEGY_SPECS["ma_cross"]["exit"] == []
    assert STRATEGY_SPECS["buy_hold"]["exit"] == []


def test_bt_every_entry_has_its_exit(monkeypatch):
    """[v1.28.5] The pairing audit: the trade log's entradas/saídas
    counts match BY CONSTRUCTION — a trade is only booked when a
    position CLOSES, and a position still open at the last bar is
    force-closed there (reason end_of_period). A buy at bar 0 with no
    exit rule and no max-holding must end as exactly one paired trade.
    """
    from skills.cvm.backtest import helpers
    s = _mk(monkeypatch, FLAT_PRICES, FLAT_RANGE)
    # hermetic signals: pe 4.0 every bar → the entry condition (pe < 5)
    # fires on bar 0 regardless of any DB state
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: {"pe": {d: 4.0
                                                   for d, _ in FLAT_PRICES}})
    r = s.run("PETR4", {
        "strategy": "value_pe", "start_date": "2026-01-01",
        "end_date": "2026-01-25", "initial_capital": 10000.0,
        "position_pct": 100.0, "max_holding_days": 0,
        "stop_loss_pct": 0.0, "take_profit_pct": 0.0, "fee_brl": 0.0,
        "exit_on_signal": False, "thresholds": {"pe_max": 5.0},
    })
    assert r.get("status") == "ok", r
    trades = r["trades"]
    assert trades, "the entry must fire (pe < 5 every bar)"
    assert len(trades) == 1
    t = trades[0]
    # one entrada, one saída — same shares, exit at the LAST bar
    assert t["entry_date"] == "2026-01-01"
    assert t["exit_date"] == "2026-01-25"
    assert t["exit_reason"] == "end_of_period"
    assert t["shares"] > 0
    assert t["entry_price"] == pytest.approx(10.0)
    assert t["exit_price"] == pytest.approx(10.0)


def test_bt_exit_on_signal_paired_trades(monkeypatch):
    """With exit_on_signal + the exit thresholds, entries and exits
    alternate — every trade closed by the signal, none left open."""
    s = _mk(monkeypatch, FLAT_PRICES, FLAT_RANGE)
    from skills.cvm.backtest import helpers

    def _signals(ticker, start, end, metrics):
        # pe 4.0 (entry) on even days, 12.0 (exit) on odd days
        days = [f"2026-01-{d:02d}" for d in range(1, 26)]
        return {"pe": {d: (4.0 if i % 2 == 0 else 12.0)
                       for i, d in enumerate(days)}}

    monkeypatch.setattr(helpers, "_precompute_signals", _signals)
    r = s.run("PETR4", {
        "strategy": "value_pe", "start_date": "2026-01-01",
        "end_date": "2026-01-25", "initial_capital": 10000.0,
        "position_pct": 100.0, "max_holding_days": 0,
        "stop_loss_pct": 0.0, "take_profit_pct": 0.0, "fee_brl": 0.0,
        "exit_on_signal": True,
        "thresholds": {"pe_max": 5.0, "pe_exit": 10.0},
    })
    assert r.get("status") == "ok", r
    trades = r["trades"]
    assert len(trades) >= 2
    # every trade closed by the reversal signal — except a position
    # still open on the LAST bar, which the engine force-closes there
    # (end_of_period; entry and exit share the last session's date)
    reasons = {t["exit_reason"] for t in trades}
    assert reasons <= {"signal", "end_of_period"}
    assert reasons == {"signal", "end_of_period"}
    assert trades[-1]["exit_reason"] == "end_of_period"
    assert trades[-1]["exit_date"] == "2026-01-25"
    assert all(t["entry_date"] <= t["exit_date"] for t in trades)
    # entry(i+1) comes at/after exit(i) — a buy only exists flat
    for a, b in zip(trades, trades[1:]):
        assert a["exit_date"] <= b["entry_date"]


# ── 9. [v1.28.1] the tab is gone (the tool stays) ────────────────────────────

@pytest.fixture()
def page_client(sector_root):
    """The company-page client — the sector-seeded root (the v1.28.1
    recipe); no engine patches, the page degrades alone."""
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_company_page_lost_the_backtest_tab(page_client):
    r = page_client.get("/webui/company/PETR4")
    assert r.status_code == 200
    assert "tab/backtest" not in r.text
    frag = page_client.get("/api/webui/company/PETR4/tab/backtest")
    assert frag.status_code == 404
    # the unknown-tab PAGE redirects to the overview (folded in from the
    # retired v1.25 test_http_tab_and_page)
    r2 = page_client.get("/webui/company/PETR4/backtest",
                         follow_redirects=False)
    assert r2.status_code == 302
    # the per-ticker endpoints the TOOL calls stay alive
    meta = page_client.get("/api/webui/company/PETR4/backtest/meta")
    assert meta.status_code == 200
