"""tests/webui/test_portfolio_perf.py — the Carteira's Evolução report
(the performance engine: TWR, XIRR, CDI, the benchmarks).

HAND-COMPUTED values throughout (the v1.22.1 discipline — a refactor
that changes any number here fails before the user's portfolio does).
Absorbed from the per-release suites (v1.22.3 / v1.22.4):

  1. TWR — a held book tracks the market move (+20%); the sell-at-a-
     price alpha case (+12,5%, timing-free); the verified v1.22.3 case
     keeps its number after the fix; and the sign-flip chain (the
     "Unexpected token 'I'" report) answers None + a JSON-serializable
     payload, never a plain-text 500.
  2. _ANNUALIZE — refuses a base ≤ 0 (the complex-power guard behind
     the sign-flip fix).
  3. XIRR — a flat round-trip over N days ≈ 0.
  4. CDI — 2 days of 0,05% a.d. → 1.0005² − 1.
  5. THE BENCHMARKS — BOVA11 (Ibov proxy) and IVVB11 (the S&P 500 in
     BRL) join the curve, anchored at the patrimônio's first point.
  6. THE NEVER-PLAIN-TEXT RULE (v1.22.4) — a report builder that RAISES
     answers JSON {"ok": false} (the route-level _report belt).

Run:  python -m pytest tests/webui/test_portfolio_perf.py -v
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from tests.webui.conftest import (  # noqa: F401
    _fake_prices, _seed, _tx,
)


# ── 1. TWR — the time-weighted return ────────────────────────────────────────

def test_twr_single_position_tracks_market(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-06-30", 11.0), ("2026-11-01", 12.0)]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    # V(01-05)=1000 → final V(today)=1200 (last close ≤ today): +20%
    assert rep["twr_total"] == pytest.approx(0.20, abs=1e-6)


def test_twr_sell_alpha_case(svc, monkeypatch):
    # The verified case: sell half the book ABOVE the market path —
    # TWR captures the sell-price alpha, timing-free.
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, type="sell", quantity=50, price=12.0, date="2026-03-10")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-03-10", 10.5), ("2026-12-30", 10.5)]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    # sub-period 1: V(03-10)=525, CF=−600 → (525+600)/1000 − 1 = +12.5%
    # final leg: V(today)=525 / 525 → 0. Total = +12.5%
    assert rep["twr_total"] == pytest.approx(0.125, abs=1e-6)


def test_twr_normal_case_unchanged(svc, monkeypatch):
    # The verified v1.22.3 case must keep its number: +20% market move.
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-06-30", 11.0), ("2026-11-01", 12.0)]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    assert rep["twr_total"] == pytest.approx(0.20, abs=1e-6)
    assert rep["twr_annual"] is not None


def test_twr_sign_flip_is_json_not_500(svc, monkeypatch):
    """The reproduction: buy 1000 @ 1,00 on a day that CLOSED at 0,50.

    V(d_i) = 550 < CF = 1000 with V(d_{i-1}) = 100 → the sub-period
    ratio (550−1000)/100 = −4,5 is NEGATIVE → the chain went below
    zero. v1.22.3 annualized (−4,5)**(365/dias) → complex →
    TypeError in json.dumps → plain-text 500 → "Erro: Unexpected
    token 'I'…". v1.22.4: TWR None + the honest note + JSON serializes.
    """
    _, aid = _seed(svc)
    today = date.today()
    d1 = (today - timedelta(days=120)).isoformat()
    d2 = (today - timedelta(days=60)).isoformat()
    _tx(svc, aid, quantity=100, price=1.0, date=d1)
    _tx(svc, aid, quantity=1000, price=1.0, date=d2)   # buy @ 1,00
    _fake_prices(monkeypatch, {"PETR4": [
        (d1, 1.0), (d2, 0.50), (today.isoformat(), 0.50)]})  # closed 0,50
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    assert rep["twr_total"] is None          # undefined, not a number
    assert rep["twr_annual"] is None
    assert any("trocou de sinal" in n for n in rep["notes"])
    json.dumps(rep)                          # THE regression: no TypeError


# ── 2. _annualize — the complex-power guard ──────────────────────────────────

def test_annualize_refuses_negative_base():
    from webui.services.portfolio_perf import _annualize
    assert _annualize(None, 100) is None
    assert _annualize(-2.0, 100) is None          # 1+total < 0 → complex
    assert _annualize(-1.0, 100) is None          # base exactly 0
    assert _annualize(0.0, 365) == pytest.approx(0.0)
    assert _annualize(0.10, 365) == pytest.approx(0.10)
    assert _annualize(0.21, 730) == pytest.approx(0.10, abs=1e-9)


# ── 3. XIRR ──────────────────────────────────────────────────────────────────

def test_xirr_hand_computed(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    # flows: −1000 (2026-01-05), +1000 (today, flat book). The annual
    # XIRR of a flat round-trip over N days ≈ 0 — the book returned
    # exactly its deposits.
    assert rep["xirr"] == pytest.approx(0.0, abs=0.02)


# ── 4. CDI — the daily compounding ───────────────────────────────────────────

def test_cdi_daily_compounds(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    import webui.services.portfolio_perf as pp
    # 2 days of 0.05% a.d. → 1.0005² − 1
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([("2026-01-05", 1.0005),
                                      ("2026-01-06", 1.0005)],
                                     {"source": "sgs-diária",
                                      "coverage": 1.0}))
    rep = pp.performance_report("all")
    assert rep["cdi_total"] == pytest.approx(1.0005 ** 2 - 1.0, abs=1e-12)


# ── 5. The benchmarks — BOVA11 (Ibov) + IVVB11 (S&P 500, BRL) ────────────────

def test_ibov_bova11_proxy(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {
        "PETR4": [("2026-01-05", 10.0), ("2026-11-01", 10.0)],
        "BOVA11": [("2026-01-05", 100.0), ("2026-11-01", 110.0)],
    })
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    assert rep["ibov_total"] == pytest.approx(0.10, abs=1e-6)
    assert rep["curve"]["ibov"][0] == rep["curve"]["patrimonio"][0]


def test_ivvb11_proxy_and_curve(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {
        "PETR4": [("2026-01-05", 10.0), ("2026-11-01", 10.0)],
        "IVVB11": [("2026-01-05", 400.0), ("2026-11-01", 440.0)],
    })
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                       lambda f, t: ([], {"source": "sgs-diária",
                                          "coverage": 0.0}))
    rep = pp.performance_report("all")
    assert rep["ivvb_total"] == pytest.approx(0.10, abs=1e-6)
    assert rep["curve"]["ivvb"][0] == rep["curve"]["patrimonio"][0]
    labels = [k["label"] for k in rep["kpis"]]
    assert any("IVVB11" in lab for lab in labels)


# ── 6. The never-plain-text rule (v1.22.4) ───────────────────────────────────

def test_report_endpoints_answer_json_even_when_broken(client, monkeypatch):
    """[v1.22.4] the never-plain-text rule: a raising report builder
    answers {"ok": false, "_error": …} — the client can always render
    a PT-BR error instead of dying on r.json()."""
    import webui.services.portfolio_perf as pp

    def _boom(scope):
        raise RuntimeError("data-shaped bug")

    monkeypatch.setattr(pp, "performance_report", _boom)
    r = client.get("/api/webui/portfolio/performance?scope=all")
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/json")
    body = r.json()
    assert body["ok"] is False
    assert "Falha ao calcular" in body["_error"]
    assert "RuntimeError" in body["_error"]


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the external-review suites' perf tests
# (the v2.0.9 total-return ledger, the v2.0.10 account-isolated walk, the
# v2.0.11 same-day ordering + flow-adjusted benchmarks) move here, into
# their ONE topical home. No per-round files: this area owns them.
# ═════════════════════════════════════════════════════════════════════════════


# ── 7. THE CASH LEDGER (the v2.0.9 total-return round) ───────────────────────

def test_cash_ledger_implicit_deposit(svc, monkeypatch):
    """A LEGACY book (no fund records): every buy is implicitly funded
    at its own date — saldo = proventos + vendas, nothing invented."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    # the buy (1000) is fully implicit; the dividend (rate 1.00 × 100)
    # lands on the PAYMENT date
    assert led["implicit_total"] == pytest.approx(1000.0)
    assert led["totals"]["deposits"] == 0.0
    assert led["totals"]["dividends"] == pytest.approx(100.0)
    assert led["balance_today"] == pytest.approx(100.0)


def test_cash_ledger_aportes_jcp_net_and_retirada(svc, monkeypatch):
    """Aporte 2000 → buy 1000 → JCP 1,00/ação (NET 0,85 — the IRRF)
    → retirada 100: saldo = 985."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 2000.0,
                            "note": "aporte inicial"})["ok"]
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "JCP",
        "rate": 1.0, "future": False, "source": "b3"}]})
    assert svc.create_fund({"account_id": aid, "kind": "withdraw",
                            "date": "2026-11-20", "amount": 100.0})["ok"]
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    # the aporte COVERS the buy — no implicit deposit anywhere
    assert led["implicit_total"] == 0.0
    assert led["totals"]["deposits"] == pytest.approx(2000.0)
    assert led["totals"]["withdraws"] == pytest.approx(100.0)
    # JCP credits NET of the 15% IRRF: 100 shares × 1,00 × 0,85 = 85
    assert led["totals"]["dividends"] == pytest.approx(85.0)
    assert led["balance_today"] == pytest.approx(985.0)


def test_total_return_beats_price_return_with_dividends(svc, monkeypatch):
    """The v2.0.9 round's #1: a dividend-heavy book read as
    underperforming its actual investor return — the total pair now
    reads ABOVE the price pair by exactly the dividend effect."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-11-01", 11.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda f, t: ([], {"source": "sgs-diária",
                                           "coverage": 0.0}))
    rep = pp.performance_report("all")
    # price: 1000 → 1100 (+10%); total: 1100 + 100 cash = +20%
    assert rep["twr_total"] == pytest.approx(0.10, abs=1e-6)
    assert rep["twr_total_return"] == pytest.approx(0.20, abs=1e-6)
    assert rep["dividends_net"] == pytest.approx(100.0)
    assert rep["cash_balance"] == pytest.approx(100.0)
    assert rep["xirr_total"] >= rep["xirr"]
    assert rep["cdi_source"] == "sgs-diária"


# ── 8. THE SAME-DAY ORDERING (the v2.0.11 round's unanimous P1) ──────────────

def test_same_day_order_deposit_dividend_sell_buy_withdraw(svc, monkeypatch):
    """THE reviews' P1 (deepseek/openai/mistral): the walk's sort key
    read the signed AMOUNT (m[1]) instead of the KIND (m[2]), so
    _MOV_ORDER never applied — a same-day dividend could no longer fund
    a same-day buy (a phantom implicit aporte was invented instead) and
    a same-day retirada drained cash BEFORE the buy. One date, the full
    menu, zero implicit deposits."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    # everything on 2026-03-10: dividend 100 → sell 550 → buy 550 →
    # withdraw 50. In the documented order: the dividend + the sell
    # cover the buy AND the retirada — implicit = 0 for the DAY (the
    # Feb seed lot has its own aporte, so nothing else is implicit).
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-02-05", "amount": 600.0})["ok"]
    _tx(svc, aid, quantity=50, price=10.0, date="2026-02-05")   # seed lot
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-02-05", 10.0), ("2026-03-10", 11.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-03-05", "pay_date": "2026-03-10",
        "event_date": "2026-03-05", "type": "Dividendo",
        "rate": 2.0, "future": False, "source": "b3"}]})    # 50 × 2 = 100
    _tx(svc, aid, type="sell", quantity=50, price=11.0, date="2026-03-10")
    _tx(svc, aid, quantity=100, price=5.5, date="2026-03-10")   # cost 550
    assert svc.create_fund({"account_id": aid, "kind": "withdraw",
                            "date": "2026-03-10", "amount": 50.0})["ok"]
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    # aporte 600 − feb buy 500 + dividend 100 + sell 550 − buy 550
    # − retirada 50 = 150 — and NO implicit deposit anywhere: the
    # same-day dividend + sell funded the buy and the retirada took
    # what was left (the broken sort birthed phantom fills here).
    assert led["implicit_total"] == 0.0
    assert led["implicit"] == {}
    assert led["implicit_by_account"] == {}
    assert led["balance_today"] == pytest.approx(150.0)


def test_same_day_retirada_after_the_buy(svc, monkeypatch):
    """The inverse order the broken sort produced: retirada sorts AFTER
    the buy (the old insertion order drained the cash first and birthed
    a phantom implicit aporte)."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-05", "amount": 300.0})["ok"]
    _tx(svc, aid, quantity=10, price=10.0, date="2026-01-05")   # 100 buy
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-02-02", "amount": 200.0})["ok"]
    # same day: a buy of 150 + a retirada of 200 — the aporte covers
    # the buy, the retirada takes what's left
    _tx(svc, aid, quantity=15, price=10.0, date="2026-02-02")   # 150 buy
    assert svc.create_fund({"account_id": aid, "kind": "withdraw",
                            "date": "2026-02-02", "amount": 200.0})["ok"]
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    assert led["implicit_total"] == 0.0
    # 300 + 200 aportes − 100 − 150 buys − 200 retirada = 50
    assert led["balance_today"] == pytest.approx(50.0)
    assert led["totals"]["withdraws"] == pytest.approx(200.0)


def test_no_pay_date_event_never_credits_the_ledger(svc, monkeypatch):
    """[v2.0.11] openai 1.2: a past-ex event with NO payment date used to
    credit the ledger on the ex-date while Proventos showed it pending —
    the ledger and the view now agree (no cashflow until the date
    exists and has passed)."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import proventos_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    assert led["totals"]["dividends"] == 0.0
    assert led["dividends_meta"]["no_pay_date"] == 1
    # …and the same event is PENDING in the Proventos view (the two
    # services agree)
    rep = proventos_report("all")
    assert rep["by_ticker"][0]["received"] == 0.0
    assert rep["by_ticker"][0]["pending"] == pytest.approx(100.0)


# ── 9. THE ACCOUNT-ISOLATED WALK (the v2.0.10 round) ─────────────────────────

def test_cash_walk_is_account_isolated(svc, monkeypatch):
    """Account A's aporte must NOT fund account B's buy: B's buy births
    its OWN implicit deposit; the consolidated saldo counts both."""
    _, a1 = _seed(svc, account="A", broker="XP")
    u2 = svc.create_user({"name": "Bruno"})
    a2 = svc.create_account({"user_id": u2["user"]["id"],
                              "name": "B", "broker": "BTG"})["account"]["id"]
    assert svc.create_fund({"account_id": a1, "kind": "deposit",
                            "date": "2026-01-02", "amount": 1000.0})["ok"]
    _tx(svc, a2, quantity=100, price=10.0, date="2026-01-05")   # 1000 buy
    from webui.services import portfolio_perf as pp
    led = pp.cash_ledger("all")
    # the OLD pooled walk let A's 1000 cover B's buy (no implicit, saldo
    # 0); the isolated walk books B's own implicit 1000 (saldo 1000).
    assert led["implicit_total"] == pytest.approx(1000.0)
    assert led["balance_today"] == pytest.approx(1000.0)
    # scope=account B alone: its implicit deposit is B's, not A's
    led_b = pp.cash_ledger(f"account:{a2}")
    assert led_b["implicit_total"] == pytest.approx(1000.0)
    led_a = pp.cash_ledger(f"account:{a1}")
    assert led_a["implicit_total"] == pytest.approx(0.0)
    assert led_a["balance_today"] == pytest.approx(1000.0)
    # [v2.0.11] the per-account drill-down names the funded lane
    assert any(k.endswith(f"|{a2}") for k in led["implicit_by_account"])


def test_short_position_dividend_debits_the_ledger(svc, monkeypatch):
    """A short position's dividend lands as a NEGATIVE cashflow on the
    payment date (the old max(0, …) clamp dropped it — total return was
    overstated for short books)."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    _tx(svc, aid, type="sell", quantity=100, price=10.0,
        date="2026-01-05")                     # sell without holding = short
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    from webui.services import portfolio_perf as pp
    led = pp.cash_ledger("all")
    assert led["totals"]["dividends"] == pytest.approx(-100.0)


def test_corp_only_book_with_aporte_does_not_crash(svc, monkeypatch):
    """Only a corp tx + an aporte: the price branch has no tx_dates and
    the old ``days`` was unbound at the total-return annualization —
    HTTP 500. The windows are separate now (price_days/total_days)."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 1000.0})["ok"]
    assert svc.create_tx({"account_id": aid, "ticker": "PETR4",
                          "type": "corp", "action": "split", "factor": 2.0,
                          "date": "2026-01-05"})["ok"]
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    assert rep["ok"]
    assert rep["days"] >= 0


# ── 10. THE FLOW-ADJUSTED BENCHMARKS (the v2.0.11 round's ask) ───────────────

def test_benchmarks_apply_the_same_flows(svc, monkeypatch):
    """The user's ask: "CDI BOVA11 IVVB11 growth isnt following the
    evolution of patrimonio investido — as i bought more assets the
    bought value should be used to calculate those as well". The
    benchmark lines now apply the SAME external flows: a second aporte
    later in the window grows the benchmark from ITS own date (the old
    passive scaling from the first point read every later aporte as
    instant benchmark under-performance)."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 500.0})["ok"]
    _tx(svc, aid, quantity=50, price=10.0, date="2026-02-05")   # 500 buy
    # the SECOND aporte — 1000 on April 2
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-04-02", "amount": 1000.0})["ok"]
    _tx(svc, aid, quantity=90, price=11.0, date="2026-04-05")    # 990 buy
    _fake_prices(monkeypatch, {
        "PETR4": [("2026-01-02", 10.0), ("2026-02-05", 10.0),
                  ("2026-04-05", 11.0), ("2026-06-05", 11.0)],
        "BOVA11": [("2026-01-02", 100.0), ("2026-02-05", 100.0),
                   ("2026-04-02", 110.0), ("2026-04-05", 110.0),
                   ("2026-06-05", 121.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    curve = rep["curve"]
    assert curve["ibov"][0] is not None
    # at the curve's start (Jan/Feb grid): 500 aporte × 1.0 ≈ 500
    assert curve["ibov"][0] == pytest.approx(500.0, abs=1.0)
    # at the end: 500 grown Jan→Jun (100→121: ×1.21) + 1000 grown
    # Apr→Jun (110→121: ×1.1) = 605 + 1100 = 1705 — the benchmark
    # FOLLOWS the money invested (the old passive line read 500 × 1.21
    # = 605 forever, blind to the April aporte).
    assert curve["ibov"][-1] == pytest.approx(1705.0, abs=2.0)


def test_benchmark_price_window_starts_at_perf_start(svc, monkeypatch):
    """[v2.0.11] deepseek's overlooked finding: an aporte in January
    with the first buy in February left every January grid point
    without prices (px_from keyed on the first TRADE's month) — the
    benchmark line started a month late while the total line started
    in January."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 500.0})["ok"]
    _tx(svc, aid, quantity=50, price=10.0, date="2026-02-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-02", 10.0), ("2026-02-05", 10.0)],
        "BOVA11": [("2026-01-02", 100.0), ("2026-02-05", 100.0),
                   ("2026-03-05", 101.0), ("2026-04-05", 101.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    # the window includes the aporte month (the grid starts there)…
    assert rep["from"] == "2026-01-02"
    # …and the benchmark's FIRST point is a number (a January price
    # exists — the old px_from left it None and the line started late)
    assert rep["curve"]["ibov"][0] is not None


# ── 11. THE CDI COVERAGE GUARDS (the v2.0.9/v2.0.10 rounds) ──────────────────

def test_cdi_partial_daily_forces_the_monthly_fallback(monkeypatch):
    """A non-empty but INCOMPLETE daily SGS series must not compound as
    if complete — the monthly fallback takes over and the provenance
    names the estimate. [v2.0.11] The fake juros_history now rides the
    REAL module path (data_sources.ddm.juros.query_engine) — the old
    skills.ddm.juros.history path does not exist (mistral O1: the test
    was dead and red on main)."""
    import webui.services.portfolio_perf as pp

    def _sgs(code, start="", end=""):
        # 1 business day over a 30-business-day window (~3% coverage)
        return {"status": "ok",
                "observations": [{"ref_date": "2026-01-05", "value": 0.05}]}

    import data_sources.bcb.sgs.query_engine as sgsmod
    monkeypatch.setattr(sgsmod, "series", _sgs)
    monkeypatch.setattr(pp, "_cdi_cache", {})

    def _juros(slug="", limit=0):
        return {"status": "ok", "observations": [
            {"ref_date": "2026-01", "month_value": 13.0}]}

    import data_sources.ddm.juros.query_engine as jqe
    monkeypatch.setattr(jqe, "juros_history", _juros)
    factors, prov = pp._cdi_daily("2026-01-01", "2026-02-15")
    # the partial daily series was REFUSED — the monthly derivation ran
    assert prov["source"] == "ddm-mensal (estimada)"
    assert prov["degraded_daily"] is True
    assert factors, "the fallback produced factors"


def test_cdi_holiday_residual_series_keeps_sgs_daily(monkeypatch):
    """A COMPLETE real-world series scores ~0.95–0.97 of the weekday
    count (the ~9/year B3/BC holidays): the old 0.98 gate rejected it
    (every real window) — 0.90 keeps sgs-diária; a genuine 30% gap
    still falls back."""
    import webui.services.portfolio_perf as pp
    from data_sources.bcb.sgs import query_engine as sgsmod

    def _sgs(code, start=None, end=None, **kw):
        d0 = date.fromisoformat(start)
        d1 = date.fromisoformat(end)
        obs, d = [], d0
        while d <= d1:
            if d.weekday() < 5:
                # 9 holidays/year ≈ skip ~1 in 28 weekdays
                if (d - d0).days % 28 != 0:
                    obs.append({"ref_date": d.isoformat(),
                                "value": 0.03})
            d += timedelta(days=1)
        return {"status": "ok", "observations": obs}

    monkeypatch.setattr(sgsmod, "series", _sgs)
    pp._cdi_cache.clear()
    out, prov = pp._cdi_daily("2026-01-01", "2026-12-31")
    assert out, "a complete-minus-holidays series must compound"
    assert prov["source"] == "sgs-diária"
    assert not prov.get("degraded_daily")
    # a genuine 30% gap falls back (the monthly derivation faked —
    # the real one reads the DDM DB which the test env does not carry)
    def _sgs_gap(code, start=None, end=None, **kw):
        res = _sgs(code, start=start, end=end)
        keep = res["observations"][::10]     # ~10% coverage
        return {"status": "ok", "observations": keep}
    monkeypatch.setattr(sgsmod, "series", _sgs_gap)

    import data_sources.ddm.juros.query_engine as jqe
    monkeypatch.setattr(
        jqe, "juros_history",
        lambda slug="cdi", limit=0: {"status": "ok", "observations": [
            {"ref_date": f"2026-{m:02d}", "month_value": 0.5}
            for m in range(1, 13)]})
    pp._cdi_cache.clear()
    out2, prov2 = pp._cdi_daily("2026-01-01", "2026-12-31")
    assert prov2.get("degraded_daily") is True
    assert prov2["source"] == "ddm-mensal (estimada)"


# ── 12. THE PRICE CACHE (the v2.0.8 round) ───────────────────────────────────

def test_price_map_cache_keys_on_the_full_range(monkeypatch):
    """A second report holding the same ticker with an OLDER first
    transaction must not reuse the first report's truncated history
    (the old cache key was the ticker alone)."""
    import webui.services.portfolio_perf as pp

    calls = []

    def _series(ticker, date_from, date_to):
        calls.append((ticker, date_from, date_to))
        start = int(date_from[:4])
        end = int(date_to[:4])
        return [{"date": f"{y}-01-01", "close": float(y)}
                for y in range(start, end + 1)]

    import skills.cvm.calculations.engines.price as pe
    monkeypatch.setattr(pe, "price_series", _series)
    pp._px_cache.clear()

    d1, c1 = pp._price_map("PETR4", "2020-01-01", "2026-01-01")
    d2, c2 = pp._price_map("PETR4", "2024-01-01", "2026-01-01")
    assert len(d1) == 7 and len(d2) == 3      # each range its own history
    # a repeat of the FIRST range still hits the cache (one call per key)
    pp._price_map("PETR4", "2020-01-01", "2026-01-01")
    assert calls == [("PETR4", "2020-01-01", "2026-01-01"),
                     ("PETR4", "2024-01-01", "2026-01-01")]


def test_benchmark_line_rides_when_the_window_predates_the_etf(svc, monkeypatch):
    """[v2.0.13] openai 1.4: the old gate disabled the ETF benchmark
    LINE whenever the pure-window KPI (ibov_total) was None — a book
    whose perf_start PREDATES the ETF's first bar never got the line,
    even though _bench_px's own earliest-close fallback was built for
    exactly that case. The line now rides whenever prices exist (the
    KPI stays responsible for its own card)."""
    _, aid = _seed(svc)
    # the book starts in January… but BOVA11 only has prices from
    # February on (perf_start's own month is blind)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 500.0})["ok"]
    _tx(svc, aid, quantity=50, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {
        "PETR4": [("2026-01-05", 10.0)],
        "BOVA11": [("2026-02-02", 100.0), ("2026-02-27", 100.0),
                   ("2026-03-05", 110.0), ("2026-03-30", 110.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    curve = rep["curve"]
    # the pure-window KPI reads None (no close at/before perf_start)
    assert rep["ibov_total"] is None or curve["ibov"][-1] is not None
    # the LINE exists from the first grid point that has a close —
    # the January points honestly read None, February's a number (the
    # old gate left the WHOLE line None). [v2.0.14] the aporte's own
    # date (2026-01-02) is a grid point now (openai 3: the movement
    # dates join the month ends) — BOTH January points read None, the
    # first February point (index 2) carries the line.
    assert curve["ibov"][0] is None
    assert curve["ibov"][1] is None
    assert curve["ibov"][2] is not None
    # hand: 500 aporte × (110 / the earliest close we know — 100) = 550
    assert curve["ibov"][-1] == pytest.approx(550.0, abs=1.0)


def test_cash_only_book_reports_the_total_line(svc, monkeypatch):
    """[v2.0.13] openai 1.5: an aporte-only book (money in the caixa,
    no buys yet) used to answer ``no_txs`` — the Evolução view blanked
    while the Caixa view showed the money, and the flow-adjusted
    benchmarks were exactly the question the cash-only investor asks.
    The report now walks the aporte-first window: the price line reads
    an honest flat 0, the TOTAL line reads the cash."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 1000.0})["ok"]
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    assert rep.get("empty") is None            # the old no_txs exit is gone
    curve = rep["curve"]
    assert curve["labels"]                     # the grid rides
    assert all(p == 0.0 for p in curve["patrimonio"])   # honest 0
    assert curve["total"][0] == pytest.approx(1000.0, abs=0.01)
    assert curve["total"][-1] == pytest.approx(1000.0, abs=0.01)
    # the window starts at the aporte, not "today"
    assert rep["from"] == "2026-01-02"
    # a book with NEITHER txs NOR movements still reads no_txs
    _seed(svc, user="Bia", account="Vazia")
    from webui.services.portfolio import portfolio_service
    snap = portfolio_service()._snapshot()
    empty_acc = next(a for a in snap["accounts"] if a["name"] == "Vazia")
    rep2 = performance_report("account:" + empty_acc["id"])
    assert rep2.get("empty") == "no_txs"


def test_bench_cdi_grows_prefseries_flows_from_the_series_start(svc, monkeypatch):
    """[v2.0.13] mistral D-O4: a flow dated before the CDI series'
    first observation used to ``continue`` — its PRINCIPAL vanished
    from the CDI line forever (the benchmark understated by the full
    grown amount). The flow now grows from the series' own start
    (cdi_cums[0] — the mirror of _bench_px's px_closes[0] fallback)."""
    import webui.services.portfolio_perf as pp

    _, aid = _seed(svc)
    # the aporte (the book's window opener — the gates need it)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 500.0})["ok"]
    # a CDI series that starts AFTER the aporte's date
    fake_cdi = [("2026-03-02", 1.001), ("2026-03-03", 1.001),
                ("2026-03-04", 1.001)]
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda s, e: (fake_cdi, {"source": "sgs-diária"}))
    # the ledger the benchmark math reads: the SAME Jan 2 aporte —
    # BEFORE the CDI series' first day (Mar 2)
    monkeypatch.setattr(
        pp, "cash_ledger",
        lambda scope: {"implicit": {}, "movements": [
            {"date": "2026-01-02", "amount": 500.0, "kind": "deposit"}],
            "balance_at": lambda d: 500.0,
            "balance_today": 500.0,
            "totals": {"dividends": 0.0},
            "dividends_meta": {}})
    out = pp.performance_report("all")
    # the CDI curve point rides the aporte grown from the series' start
    # — hand: 500 × cum(3 days)/cum(first day) = 500 × 1.001³/1.001
    # (the flow "buys" the CDI at the series' first day, the exact
    # mirror of _bench_px's px_closes[0] fallback); the old code left
    # the line absent forever.
    cdi_vals = [v for v in out["curve"]["cdi"] if v is not None]
    assert cdi_vals, "the CDI line exists despite the prefund flow"
    assert cdi_vals[-1] == pytest.approx(
        500.0 * 1.001 ** 3 / 1.001, abs=0.5)


def test_cdi_gate_and_monthly_fallback_end_to_end(monkeypatch):
    """[v2.0.14] deepseek 1's ask: the CDI coverage gate (0.90) and the
    monthly-derived fallback were NEVER exercised end to end — every
    performance_report test mocked _cdi_daily outright, so the sgs
    coverage branch, the juros_history fallback and its month_value
    key had no guard (a future engine rename would read "CDI
    indisponível" with the suite green). Three scenarios, patched at
    the real modules' seams."""
    import data_sources.bcb.sgs.query_engine as sgs_engine
    import data_sources.ddm.juros.query_engine as juros_engine
    import webui.services.portfolio_perf as pp
    from datetime import date, timedelta

    def _fake_sgs(complete):
        def _series(code, start=None, end=None, **kw):
            assert code == 12, "the gate reads SGS série 12 (CDI diária)"
            if not complete:
                return {"status": "ok", "observations": []}
            # a full business-day ladder for the window
            d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
            obs, d = [], d0
            while d <= d1:
                if d.weekday() < 5:
                    obs.append({"ref_date": d.isoformat(), "value": 0.05})
                d += timedelta(days=1)
            return {"status": "ok", "observations": obs}
        return _series

    # (a) a COMPLETE series → the primary sgs-diária path
    pp._cdi_cache.clear()
    monkeypatch.setattr(sgs_engine, "series", _fake_sgs(True))
    out, prov = pp._cdi_daily("2026-01-05", "2026-02-06")
    assert out and prov["source"] == "sgs-diária"
    assert prov["coverage"] >= 0.90

    # (b) a PARTIAL/empty series (a sync gap) → the 0.90 gate trips and
    # the DDM monthly fallback takes over, reading month_value
    def _fake_juros(slug, limit=0):
        assert slug == "cdi"
        return {"status": "ok", "observations": [
            {"ref_date": "2026-01", "month_value": 13.0},
            {"ref_date": "2026-02", "month_value": 13.0},
        ]}

    pp._cdi_cache.clear()
    monkeypatch.setattr(sgs_engine, "series", _fake_sgs(False))
    monkeypatch.setattr(juros_engine, "juros_history", _fake_juros)
    out2, prov2 = pp._cdi_daily("2026-01-05", "2026-02-06")
    assert out2, "the fallback produced factors"
    assert prov2["source"].startswith("ddm-mensal")
    assert prov2.get("degraded_daily")
    # the monthly factor: (1 + 13/100)^(1/252) on business days only
    d0, d1 = date(2026, 1, 5), date(2026, 2, 6)
    n_weekdays = sum(1 for i in range((d1 - d0).days + 1)
                     if (d0 + timedelta(days=i)).weekday() < 5)
    assert len(out2) == n_weekdays
    assert all(abs(f - (1.13) ** (1.0 / 252.0)) < 1e-9 for _, f in out2)

    # (c) BOTH down → CDI indisponível (no fake factors)
    pp._cdi_cache.clear()
    monkeypatch.setattr(juros_engine, "juros_history",
                        lambda slug, limit=0: {"status": "not_synced"})
    out3, prov3 = pp._cdi_daily("2026-01-05", "2026-02-06")
    assert out3 == []
    assert prov3["source"] == "indisponível"


def test_cash_only_full_withdrawal_between_month_ends_still_curves(
        svc, monkeypatch):
    """[v2.0.14] openai 3: the curve grid carried only month ends +
    today, so a cash-only book whose deposit AND full withdrawal both
    fell between sampled dates rendered every point zero — the report
    was non-empty but curve_labels/curve_total stayed EMPTY (no TOTAL
    line showed the money was ever there). The movement dates join the
    grid now: the deposit's point and the withdrawal's point both ride
    the curve."""
    _, aid = _seed(svc)
    # deposit AND full withdrawal INSIDE February (between the Jan/Fev
    # month-end samples — the old grid never sampled these dates)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-02-03", "amount": 1000.0})["ok"]
    assert svc.create_fund({"account_id": aid, "kind": "withdraw",
                            "date": "2026-02-18", "amount": 1000.0})["ok"]
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda f, t: ([], {"source": "sgs-diária",
                                           "coverage": 0.0}))
    rep = pp.performance_report("all")
    assert "empty" not in rep or rep["empty"] is None
    curve = rep.get("curve") or {}
    # the money's round trip shows: a point with the 1000 in, a point
    # with 0 after the withdrawal (the old grid: EVERY point 0/empty)
    assert curve.get("labels") and len(curve["labels"]) >= 2
    totals = curve.get("total") or []
    assert any(abs(t - 1000.0) < 1e-6 for t in totals), totals
    assert totals[-1] == 0.0


def test_dividend_meta_counts_events_not_positions(svc, monkeypatch):
    """[v2.0.14] deepseek 8: meta["events"] counted one per ACCOUNT
    (one distribution held in two accounts = "2 events"). events counts
    EVENTS once; positions counts the per-account cashflows."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio import portfolio_service
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    # a SECOND account under the same user, holding the same ticker (on
    # the FIXTURE's own store — the singleton points elsewhere)
    snap = svc._snapshot()
    uid = next(u["id"] for u in snap["users"])
    r2 = svc.create_account({"user_id": uid, "name": "C2"})
    assert r2["ok"], r2
    a2 = r2["account"]["id"]
    _tx(svc, a2, quantity=50, price=10.0, date="2026-01-06")

    import webui.services.portfolio_perf as pp
    snap = svc._snapshot()
    accounts = [a for a in snap["accounts"] if a["id"] in (aid, a2)]
    txs = [t for t in snap["txs"]
           if t.get("account_id") in (aid, a2)]
    _out, meta = pp._dividend_cashflows(accounts, txs, today="2026-12-01")
    assert meta["events"] == 1          # ONE event (was 2 — per account)
    assert meta["positions"] == 2       # two accounts' cashflows
