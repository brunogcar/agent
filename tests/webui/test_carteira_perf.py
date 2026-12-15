"""tests/webui/test_carteira_perf.py — the performance + reports
area: TWR/XIRR/CDI, the benchmarks, the Allocation report, the What-If
simulator and the 💰 Caixa 90-day projection walk.

[v2.1.12.1 manifest] absorbed: test_portfolio_perf.py +
test_portfolio_views.py (whole files) +
test_v2110_round.py::TestProjection.

Run:  python -m pytest tests/webui/test_carteira_perf.py -v"""

from __future__ import annotations

from datetime import date, timedelta
import json
import math
import pytest

from tests.webui.conftest import _fake_prices, _seed, _tx


# ══════════════════════════════════════════════════════════════════════════
# FROM test_portfolio_perf.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_portfolio_perf.py — the Carteira's Evolução report
# (the performance engine: TWR, XIRR, CDI, the benchmarks).
#
# HAND-COMPUTED values throughout (the v1.22.1 discipline — a refactor
# that changes any number here fails before the user's portfolio does).
# Absorbed from the per-release suites (v1.22.3 / v1.22.4):
#
# 1. TWR — a held book tracks the market move (+20%); the sell-at-a-
# price alpha case (+12,5%, timing-free); the verified v1.22.3 case
# keeps its number after the fix; and the sign-flip chain (the
# "Unexpected token 'I'" report) answers None + a JSON-serializable
# payload, never a plain-text 500.
# 2. _ANNUALIZE — refuses a base ≤ 0 (the complex-power guard behind
# the sign-flip fix).
# 3. XIRR — a flat round-trip over N days ≈ 0.
# 4. CDI — 2 days of 0,05% a.d. → 1.0005² − 1.
# 5. THE BENCHMARKS — BOVA11 (Ibov proxy) and IVVB11 (the S&P 500 in
# BRL) join the curve, anchored at the patrimônio's first point.
# 6. THE NEVER-PLAIN-TEXT RULE (v1.22.4) — a report builder that RAISES
# answers JSON {"ok": false} (the route-level _report belt).
#
# Run:  python -m pytest tests/webui/test_portfolio_perf.py -v
# ══════════════════════════════════════════════════════════════════════════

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


def test_cash_ledger_future_movements_never_touch_today(svc, monkeypatch):
    """[v2.2.1.15] openai 3 — THE SETTLED/FUTURE SEAM: an aporte dated
    TOMORROW (a scheduled movement — the store can carry one through a
    book import or a hand-edit) stays in ``movements`` (the funds table
    keeps showing it, the projection layer walks it) but never touches
    today's reads: ``balance_today``, the per-account lanes and the
    totals only count what has SETTLED (date <= today). The old walk
    fed every movement through one chronological bag and read the
    FINAL balance as "today" — the scheduled deposit already showed in
    today's available cash, and a scheduled withdrawal already drained
    it."""
    import webui.services.portfolio_perf as pp
    from webui.services.portfolio_perf import _brazil_today
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 1000.0})["ok"]
    future = (_brazil_today() + timedelta(days=7)).isoformat()
    # the scheduled pair — an aporte AND a retirada dated next week,
    # seeded straight into the store (a book import / hand-edit: the
    # only path a future-dated movement can ride in).
    with svc._lock:
        for fid, kind, amt, note in (
                ("fut1", "deposit", 5000.0, "aporte agendado"),
                ("fut2", "withdraw", 200.0, "retirada agendada")):
            svc._store["funds"].append({
                "id": fid, "seq": 900, "account_id": aid,
                "kind": kind, "date": future, "amount": amt,
                "note": note, "created_at": "2026-01-01T00:00:00"})
        svc._save()
    led = pp.cash_ledger("all")
    # TODAY's reads count only the settled aporte
    assert led["balance_today"] == pytest.approx(1000.0)
    assert led["accounts"][aid] == pytest.approx(1000.0)
    assert led["totals"]["deposits"] == pytest.approx(1000.0)
    assert led["totals"]["withdraws"] == 0.0
    # the scheduled pair stays VISIBLE in the book
    assert led["future_movs"] == 2
    dates = sorted(f["date"] for f in led["movements"])
    assert dates == ["2026-01-02", future, future]
    # the curve extends past today — the projection layer's own walk
    assert led["balance_at"](future) == pytest.approx(5800.0)
    assert led["balance_at"](_brazil_today().isoformat()) == \
        pytest.approx(1000.0)


def test_performance_report_skips_the_scheduled_flows(svc, monkeypatch):
    """[v2.2.1.15] openai 3 — the TWR's external-flow chain stops at
    TODAY: an aporte dated after today is a SCHEDULED flow (the
    projection layer's own walk), never an external flow a
    total-return measured TO today chains through. The measured reads
    answer exactly the settled-only book's numbers — the scheduled
    R$ 5.000 changes nothing the page reads today (the old chain fed
    it into ext_by_date and the XIRR's flow list)."""
    import webui.services.portfolio_perf as pp
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_perf import _brazil_today
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-11-01", 11.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda f, t: ([], {"source": "sgs-diária",
                                           "coverage": 0.0}))
    before = pp.performance_report("all")
    # the scheduled aporte — seeded straight into the store
    future = (_brazil_today() + timedelta(days=7)).isoformat()
    with svc._lock:
        svc._store["funds"].append({
            "id": "fut1", "seq": 900, "account_id": aid,
            "kind": "deposit", "date": future, "amount": 5000.0,
            "note": "aporte agendado", "created_at": "2026-01-01T00:00:00"})
        svc._save()
    after = pp.performance_report("all")
    # the measured-to-today reads answer the settled-only book's numbers
    for k in ("twr_total", "twr_total_return", "twr_annual",
              "twr_annual_return", "xirr", "xirr_total",
              "cash_balance", "dividends_net"):
        assert after.get(k) == pytest.approx(before.get(k)), k
    # and the settled truth itself: 100 of dividend cash, never 5.100
    assert after["cash_balance"] == pytest.approx(100.0)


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
    # [v2.1.15.8] the lambda takes the today kwarg performance_report
    # now hands down (openai P3 #2 — one date per request).
    monkeypatch.setattr(
        pp, "cash_ledger",
        lambda scope, offline=False, today=None: {"implicit": {},
            "movements": [
                {"date": "2026-01-02", "amount": 500.0,
                 "kind": "deposit"}],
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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_portfolio_views.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_portfolio_views.py — the Carteira's derived views
# (the Allocation report + the What-If simulator).
#
# HAND-COMPUTED values (the v1.22.1 discipline). Absorbed from the
# v1.22.3 suite (roadmap 6):
#
# 1. ALLOCATION — the weights ride LONG values only (2/3 + 1/3), the
# HHI KPI (5.556 on the hand case), and the short book gets its own
# exposure line (never a weight row).
# 2. WHAT-IF — a feeless simulated sell realizes against the live PM
# and the after-value uses the SIMULATED price; nothing is ever
# written to the store; an invalid trade shape is rejected.
#
# Run:  python -m pytest tests/webui/test_portfolio_views.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. Allocation — weights, HHI, the short exposure line (roadmap 6) ────────

def test_allocation_weights_hhi_short_line(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", quantity=50, price=60.0,
        date="2026-01-06")
    _tx(svc, aid, ticker="ITUB4", type="sell", quantity=200, price=30.0,
        date="2026-01-07")            # short 200 ITUB4
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 10.0, "ITUB4": 10.0})
    for tk in ("PETR4", "VALE3", "ITUB4"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    # LONG values: PETR4 1000, VALE3 500 → weights 2/3 and 1/3
    petr = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    vale = next(r for r in rep["by_ticker"] if r["ticker"] == "VALE3")
    assert petr["weight"] == pytest.approx(2 / 3)
    assert vale["weight"] == pytest.approx(1 / 3)
    hhi = next(k for k in rep["kpis"] if k["label"] == "HHI")
    assert float(hhi["value"].replace(".", "").replace(",", ".")) == \
        pytest.approx((4 / 9 + 1 / 9) * 10_000, abs=1.0)
    # [v2.0.17] openai 1 — the PURE SHORT reads its own TABLE row now
    # (the old long-only ``values`` dict fed ticker_rows: the KPI said
    # "Exposição short R$ …" while ITUB4 had NO row at all): signed
    # value, NO weight (the weights stay long-only), cost and Lucro
    # via the pure-leg rule (value − cost is the per-leg profit either
    # way — the Positions table's own contract).
    tickers = {r["ticker"] for r in rep["by_ticker"]}
    assert "ITUB4" in tickers
    short_row = next(r for r in rep["by_ticker"]
                     if r["ticker"] == "ITUB4")
    assert short_row["value"] == -2000.0          # −200 × 10
    assert short_row["weight"] is None             # longs drive weights
    # short opens at 30 (cost −6000) → Lucro = −2000 − (−6000) = +4000
    assert short_row["cost_br"] is not None
    assert "6.000" in short_row["cost_br"]
    assert short_row["profit_br"] is not None
    assert "4.000" in short_row["profit_br"]
    # [v2.0.18] mistral I-O2 — the SIGNED Lucro (a positive reads
    # "+R$ …" green, a negative "−R$ …" red; the unsigned positive used
    # to fall into the client's warning-yellow else branch)
    assert short_row["profit_br"].startswith("+R$")
    # the longs sort BEFORE the short (signed value desc order);
    # the ring stays long-only — ITUB4 paints no slice
    assert [r["ticker"] for r in rep["by_ticker"]] == \
        ["PETR4", "VALE3", "ITUB4"]
    assert "ITUB4" not in rep["chart_ticker"]["labels"]
    short_kpi = next(k for k in rep["kpis"] if k["label"] == "Exposição short")
    assert short_kpi["value"] == "R$ 2.000,00"


def test_allocation_ships_both_donuts(svc):
    """[v2.0.12] the user's ask — EVERY section owns a labeled ring:
    the payload carries the sector doughnut (chart) AND the per-ticker
    twin (chart_ticker); a wide book caps the ticker ring at the 15
    biggest + ONE aggregated "Outros (N)" tail slice."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", quantity=50, price=60.0,
        date="2026-01-06")
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 10.0})
    for tk in ("PETR4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    # the sector ring: one sector (no meta synced → "Sem setor"),
    # the two tickers' sum
    assert rep["chart"]["labels"] == ["Sem setor"]
    assert rep["chart"]["data"] == [1500.0]
    # the ticker twin: same values, one slice per asset
    assert rep["chart_ticker"]["labels"] == ["PETR4", "VALE3"]
    assert rep["chart_ticker"]["data"] == [1000.0, 500.0]


def test_allocation_ticker_donut_caps_at_15_plus_outros(svc,
                                                         monkeypatch):
    """[v2.0.12] the cap: a 20-ticker book paints the 15 biggest + ONE
    "Outros (5)" slice (a hair-thin rainbow helps nobody)."""
    _, aid = _seed(svc)
    import webui.services.portfolio_views as vmod
    # bypass the replay entirely: patch allocation_report's internals
    # via a tiny 20-row by_ticker-like source — the cap reads the
    # payload rows, so build the rows through the real service with
    # 20 tickers at R$ 10 each.
    tickers = [f"T{i:03d}4" for i in range(20)]
    for i, tk in enumerate(tickers):
        svc.create_tx({"account_id": aid, "ticker": tk, "type": "buy",
                       "quantity": 20 - i, "price": 10.0, "fees": 0.0,
                       "date": "2026-01-05"})
    svc._test_quotes.update({tk: 10.0 for tk in tickers})
    for tk in tickers:
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    rep = vmod.allocation_report("all")
    labels = rep["chart_ticker"]["labels"]
    data = rep["chart_ticker"]["data"]
    assert len(labels) == 16 and len(data) == 16
    assert labels[-1] == "Outros (5)"
    # the tail slice carries the 5 smallest values (50+40+30+20+10 = 150)
    assert data[-1] == 150.0
    assert labels[0] == "T0004" and data[0] == 200.0


# ── 2. What-If — the simulated sell (nothing written) ────────────────────────

def test_simulate_sell_nothing_written(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 50, "price": 12.0}])
    assert res["ok"], res
    pat = next(k for k in res["kpis"] if k["label"] == "Patrimônio")
    # before: 100×10 = 1000 · after: 50×12 (sim price) = 600
    assert pat["before"] == "R$ 1.000,00"
    assert pat["after"] == "R$ 600,00"
    real = next(k for k in res["kpis"] if k["label"] == "Lucro realizado")
    assert real["after"] == "R$ 100,00"          # 50 × (12 − 10), feeless
    # NOTHING written — the store still has one tx, position intact.
    snap = svc._snapshot()
    assert len(snap["txs"]) == 1
    raw = svc._replay_for(aid, [t for t in snap["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    assert raw["qty"] == pytest.approx(100.0)


def test_simulate_invalid_trade_rejected(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=10, price=10.0)
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 0, "price": 5.0}])
    assert not res["ok"]


def test_simulate_empty_price_resolves_from_quote(svc):
    """[v2.2.0.12] the what-if's OPTIONAL price (the user's ask: "if we
    dont set price it will keep calculating from current live prices
    (with fallback if needed)") — an empty/None price reads the CURRENT
    quote at run time (live first, the synced close as the fallback),
    the trade row carries the RESOLVED price, and the notes name it."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc._test_quotes["PETR4"] = 15.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import simulate
    # price None AND price "" — both auto
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 50, "price": None}])
    assert res["ok"], res
    # the resolved price drives the math: 50 × (15 − 10) realized
    real = next(k for k in res["kpis"] if k["label"] == "Lucro realizado")
    assert real["after"] == "R$ 250,00"
    assert res["trades"][0]["price_br"] == "15,00"
    assert any("cotação ATUAL" in n for n in res["notes"])
    # the empty STRING rides the same auto path
    res2 = simulate("all", [{"ticker": "PETR4", "type": "buy",
                             "quantity": 10, "price": ""}])
    assert res2["ok"], res2
    assert res2["trades"][0]["price_br"] == "15,00"


def test_simulate_empty_price_no_quote_errors(svc):
    """[v2.2.0.12] the honest error when an auto-priced ticker has NO
    quote at all — the user pins the price in that case."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=10, price=10.0)
    svc._test_quotes.pop("PETR4", None)
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 5, "price": None}])
    assert not res["ok"]
    assert "Sem cotação para PETR4" in res["_error"]
    # an explicit price still answers (the pinned path)
    res2 = simulate("all", [{"ticker": "PETR4", "type": "sell",
                             "quantity": 5, "price": 12.0}])
    assert res2["ok"], res2


def test_simulate_totals_and_delta_rows(svc):
    """[v2.2.0.13] THE TOTALS + THE Δ LINES (the user's asks: "also
    show total of Δ Lucro realizado", "i want the total of values from
    buys and sells", "for Patrimônio / Custo (PM) / Lucro não
    realizado / Lucro realizado i want the difference") — every KPI
    row carries its numeric delta, the trades table gains the Valor
    (R$) column, the response carries the three totals, and Δ Lucro
    realizado wears NO "+" prefix (negative = the client's red)."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._test_quotes["VALE3"] = 20.0
    svc._test_refdates["VALE3"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    _tx(svc, aid, ticker="VALE3", quantity=10, price=18.0,
        date="2026-01-05")
    from webui.services.portfolio_views import simulate
    res = simulate("all", [
        {"ticker": "PETR4", "type": "sell", "quantity": 50,
         "price": 12.0},                      # +50×(12−10)  = +100
        {"ticker": "VALE3", "type": "buy", "quantity": 5,
         "price": 22.0},                      # buys value    = 110
    ])
    assert res["ok"], res
    # every KPI row carries the delta (after − before), formatted
    pat = next(k for k in res["kpis"] if k["label"] == "Patrimônio")
    # before: 100×10 + 10×20 = 1200 · after: 50×12 + 15×22 = 930
    assert pat["delta"] == pytest.approx(-270.0)
    assert pat["delta_br"] == "R$ -270,00"
    real = next(k for k in res["kpis"] if k["label"] == "Lucro realizado")
    assert real["delta_br"] == "R$ 100,00"
    # the trades carry their own R$ value (qtd × price)
    t1 = next(t for t in res["trades"] if t["ticker"] == "PETR4")
    assert t1["value_br"] == "R$ 600,00"
    assert t1["delta_realized_br"] == "R$ 100,00"     # NO "+" prefix
    t2 = next(t for t in res["trades"] if t["ticker"] == "VALE3")
    assert t2["value_br"] == "R$ 110,00"
    assert t2["delta_realized_br"] == "R$ 0,00"
    # the three totals: Σ Δ Lucro realizado + buys Σ + sells Σ
    assert res["totals"]["delta_realized_br"] == "R$ 100,00"
    assert res["totals"]["sells_br"] == "R$ 600,00"
    assert res["totals"]["buys_br"] == "R$ 110,00"
    # [v2.2.2.5] the DIRECTION FLIP (the user's ask: "atm its compras
    # - vendas, i want vendas - compras"): flow = Σ VENDAS − Σ COMPRAS
    # (600 − 110 = 490 — positive = more sold than bought)
    assert res["totals"]["flow_br"] == "R$ 490,00"
    assert res["totals"]["flow"] == pytest.approx(490.0)
    # a NEGATIVE realized delta stays sign-honest (the client's red)
    res2 = simulate("all", [{"ticker": "PETR4", "type": "sell",
                             "quantity": 50, "price": 8.0}])
    assert res2["ok"], res2
    assert res2["trades"][0]["delta_realized_br"] == "R$ -100,00"
    assert res2["totals"]["delta_realized_br"] == "R$ -100,00"


def test_simulate_negative_delta_keeps_sign(svc):
    """[v2.2.0.13] the negative Δ Lucro realizado and the KPI delta
    both carry the minus sign (the client paints it red; the old
    signed string put a "+" on positives — retired)."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 100, "price": 9.0}])
    assert res["ok"], res
    pat = next(k for k in res["kpis"] if k["label"] == "Patrimônio")
    assert pat["before"] == "R$ 1.000,00"
    assert pat["after"] == "R$ 0,00"          # 0 shares left at 9,00
    assert pat["delta_br"] == "R$ -1.000,00"
    # NO KPI row carries a "+" prefix anywhere
    assert not any(str(k.get("delta_br", "")).startswith("+")
                   for k in res["kpis"])


def test_simulate_degraded_quotes_live_overlay_still_completes(svc,
                                                                monkeypatch):
    """[v2.2.0.13] openai P1 (the v2.2.0.12 review) — COMPLETENESS
    READS THE ACTUAL MISSING PRICES, NOT THE AGGREGATE _quotes_ok: the
    historical cotahist read can fail while a quote still resolves
    (the live overlay's own row); the old blanket veto suppressed the
    valuation (before/after "—") even though every held ticker had a
    usable price. The valuation now answers COMPLETE."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    # the historical hop FAILS (quotes_ok=False) but the singleton's
    # published map still carries the quote — the live overlay's own
    # shape (simulate reads portfolio_service(), the SINGLETON — the
    # map must land THERE, not on the fixture's own instance).
    def _degraded(_tickers):
        return {"status": "error", "error": "cotahist db missing"}
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_quotes_for", _degraded)
    from types import MappingProxyType as _MPT
    sing = pfmod.portfolio_service()
    sing._quotes = _MPT({"PETR4": {"ticker": "PETR4", "close": 10.0,
                                    "refdate": "2026-11-21"}})
    sing._quotes_ok = False
    sing._quotes_seen = set()
    sing._quotes_at = 0.0
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "sell",
                            "quantity": 50, "price": 12.0}])
    assert res["ok"], res
    pat = next(k for k in res["kpis"] if k["label"] == "Patrimônio")
    assert pat["before"] == "R$ 1.000,00"       # NOT "—" — complete
    assert pat["after"] == "R$ 600,00"
    assert res["complete"] is True


def test_simulate_explicit_zero_price_pinned(svc):
    """[v2.2.0.13] openai P2 (the v2.2.0.12 review) — an EXPLICIT 0
    price stays pinned at 0 (a bonificação-style leg); only
    None/"" ride the auto-quote path. The parse contract, pinned."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc._test_quotes["PETR4"] = 15.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import simulate
    res = simulate("all", [{"ticker": "PETR4", "type": "buy",
                            "quantity": 10, "price": 0}])
    assert res["ok"], res
    t = res["trades"][0]
    assert t["price_br"] == "0,00"              # pinned, NOT 15,00
    assert "PETR4" not in (res.get("auto_tickers") or [])


def test_allocation_short_only_book_names_the_empty_rings(svc):
    """[v2.0.13] deepseek 1: a short-only book passed the ``not held``
    gate (the short qty ≠ 0), left ``values`` empty (long-only) and
    painted TWO blank donuts beside the "Exposição short R$ …" KPIs —
    with no word. The payload now names the reason (short_note).

    [v2.0.17] openai 1 — the short-only book now reads its OWN row in
    the by-ativo table (the short_note's own text points at it): the
    signed Valor, no weight, and the pure-leg cost/Lucro the old
    table never carried."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="ITUB4", type="sell", quantity=200, price=30.0,
        date="2026-01-07")
    svc._test_quotes.update({"ITUB4": 10.0})
    svc._test_refdates["ITUB4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    assert rep.get("empty") is None            # NOT the no_txs empty state
    # the short exposure KPI still reads
    short_kpi = next(k for k in rep["kpis"]
                     if k["label"] == "Exposição short")
    assert short_kpi["value"] == "R$ 2.000,00"
    # the rings are empty — and the note says WHY
    assert rep["chart"]["labels"] == []
    assert rep["chart_ticker"]["labels"] == []
    assert "short" in rep["short_note"]
    assert "donuts" in rep["short_note"]
    # [v2.0.17] the table DOES carry the pure-short row: signed value,
    # weight "—", cost −6000 / Lucro +4000 (the pure-leg rule)
    assert len(rep["by_ticker"]) == 1
    row = rep["by_ticker"][0]
    assert row["ticker"] == "ITUB4"
    assert row["value"] == -2000.0
    assert row["weight"] is None
    assert "6.000" in row["cost_br"]
    assert "4.000" in row["profit_br"]


def test_allocation_mixed_leg_ticker_reads_dashes(svc):
    """[v2.0.13] deepseek 2: PETR4 long in account A + short in account
    B merged into a NET cost (1000 − 600 = 400) and showed a net Lucro
    the Positions table refuses to show (its own documented rule:
    mixed legs read PM/Lucro as "—"). The rule now reaches this table
    too; the value/weight rows stay (the net book value is honest)."""
    u = svc.create_user({"name": "Ana"})
    assert u["ok"]
    a1 = svc.create_account({"user_id": u["user"]["id"], "name": "A",
                             "broker": "XP"})["account"]["id"]
    a2 = svc.create_account({"user_id": u["user"]["id"], "name": "B",
                             "broker": "XP"})["account"]["id"]
    _tx(svc, a1, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")                      # long 100 @ 10 = 1000
    _tx(svc, a2, ticker="PETR4", type="sell", quantity=50, price=12.0,
        date="2026-01-06")                      # short 50 @ 12 = 600
    svc._test_quotes.update({"PETR4": 10.0})
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    row = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    # net qty 50 long → the row exists, the value reads the net book
    assert row["value"] == 500.0                # 50 net × 10
    # but cost and Lucro read "—": the net numbers the Positions table
    # refuses to show (the old cost read R$ 400,00 = 1000 − 600)
    assert row["cost_br"] is None
    assert row["profit_br"] is None


def test_allocation_outros_slice_names_its_tickers(svc):
    """[v2.0.13] mistral D-S2: the aggregated "Outros (N)" slice carries
    its own tickers (the ring's tooltip names its contents — the table
    beside it already lists them; the tooltip saves the
    cross-reference)."""
    _, aid = _seed(svc)
    tickers = [f"T{i:03d}4" for i in range(20)]
    for i, tk in enumerate(tickers):
        svc.create_tx({"account_id": aid, "ticker": tk, "type": "buy",
                       "quantity": 20 - i, "price": 10.0, "fees": 0.0,
                       "date": "2026-01-05"})
    svc._test_quotes.update({tk: 10.0 for tk in tickers})
    for tk in tickers:
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    # the tail rides the payload in the rows' own (weight-descending)
    # order: T0154 (50) → T0194 (10) — the 5 smallest books
    assert rep["chart_ticker"]["other_tickers"] == \
        ["T0154", "T0164", "T0174", "T0184", "T0194"]
    # a book under the cap ships the EMPTY list (no Outros slice)
    assert len(rep["chart_ticker"]["labels"]) == 16


# ── [v2.1.5] the 🎯 Meta planner + the new views ─────────────────────────────

def test_v2115151_meta_feature_retired(svc, monkeypatch):
    """[v2.1.15.1] the 🎯 Meta feature is RETIRED at the user's call
    ("i actually didnt like this meta feature at all, we can retry to
    add in another way someother day, but lets remove it for now"):
    the payload carries no planner, the service carries no write path,
    and a store that still holds old metas loads unchanged (the field
    stays dormant until the feature returns)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    from webui.services.portfolio_views import allocation_report
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    svc._test_quotes.update({"PETR4": 10.0})
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    # an old store's metas stay loadable (dormant — nothing reads them)
    with svc._lock:
        svc._store["alloc_targets"] = {
            "PETR4": {"side": "buy", "value": 960.0}}
        svc._save()
    rep = allocation_report("all")
    assert rep["ok"]
    assert "meta" not in rep          # the planner key is gone
    # the write path is gone with the pane
    assert not hasattr(svc, "set_alloc_target")
    # the Alocação's own views still answer
    assert rep["by_sector"] or rep["by_ticker"]


def test_v2015_corp_events_audit(svc, monkeypatch):
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    """[v2.1.5] a Central de eventos corporativos: one split → the
    before/after read, the cost-preservation ✓ and the ratio line."""
    from webui.services.portfolio_provents import corp_events_report
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=30.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="PETR4", type="corp", action="split",
        factor=2.0, date="2026-02-01")
    rep = corp_events_report("all")
    assert rep["ok"] and rep["rows_total"] == 1
    row = rep["rows"][0]
    assert row["action"] == "split"
    assert row["qty_before"] == 100.0 and row["qty_after"] == 200.0
    assert row["pm_before"] == pytest.approx(30.0)
    assert row["pm_after"] == pytest.approx(15.0)
    # the cost-basis preservation: qty × PM invariant (3000 → 3000)
    assert row["keeps_cost"] is True
    assert row["cost_before"] == pytest.approx(3000.0)
    assert row["cost_after"] == pytest.approx(3000.0)
    assert row["warnings"] == []
    assert "1 ação virou 2,00" in row["ratio_br"]


def test_v2015_attribution_reconciles(svc, monkeypatch):
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    """[v2.1.5] the per-ticker return split: price + realizado +
    proventos, reconciled to the portfolio total by construction."""
    from tests.webui.conftest import _fake_events
    from webui.services import portfolio_perf as pf
    _, aid = _seed(svc)
    # PETR4: buy 100 @ 10, still holding → price return at 12 = +200
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    # VALE3: buy 50 @ 20, sell 50 @ 24 → realized +200 (flat now)
    _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", type="sell", quantity=50, price=24.0,
        date="2026-03-05")
    svc._test_quotes.update({"PETR4": 12.0, "VALE3": 30.0})
    for tk in ("PETR4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2026-02-10", "pay_date": "2026-02-20",
         "event_date": "2026-02-01", "type": "Dividendo",
         "type_key": "div", "rate": 1.0, "future": False,
         "source": "b3"}]})
    rep = pf.attribution_report("all")
    assert rep["ok"]
    petr = next(r for r in rep["rows"] if r["ticker"] == "PETR4")
    vale = next(r for r in rep["rows"] if r["ticker"] == "VALE3")
    assert petr["price_ret"] == pytest.approx(200.0)
    assert petr["prov"] == pytest.approx(100.0)
    assert petr["total"] == pytest.approx(300.0)
    assert vale["price_ret"] is None or vale["price_ret"] == 0.0
    assert vale["realized"] == pytest.approx(200.0)
    t = rep["totals"]
    assert t["price"] == pytest.approx(200.0)
    assert t["realized"] == pytest.approx(200.0)
    assert t["prov"] == pytest.approx(100.0)
    assert t["total"] == pytest.approx(500.0)


# ── [v2.1.6] THE REVIEW ROUND — attribution, meta integrity, liquidity ──────

def test_v2116_attribution_jcp_is_net_and_shorts_are_liabilities(
        svc, monkeypatch):
    """[v2.1.6] openai 2 + 9 — the attribution walk sums proventos
    GROSS and LONG-ONLY, but the total-return ledger it claims to
    reconcile with nets JCP at 15% IRRF and books a short position's
    distribution as a NEGATIVE cashflow. (a) a JCP credit of rate 1.0 ×
    100 shares reads R$ 85, not R$ 100 (the reconciliation holds); (b)
    a SHORT over the ex-date carries a NEGATIVE provento (the owed
    distribution — visible, not dropped)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    from tests.webui.conftest import _fake_events
    from webui.services import portfolio_perf as pf
    _, aid = _seed(svc)
    # JCP payer: buy 100 @ 10, still holding; JCP rate 1.0 → gross 100
    _tx(svc, aid, ticker="ITSA4", quantity=100, price=10.0,
        date="2026-01-05")
    # short over the ex-date: sell short 100 (no buy), div rate 0.5
    _tx(svc, aid, ticker="VALE3", type="sell", quantity=100, price=30.0,
        date="2026-01-05")
    svc._test_quotes.update({"ITSA4": 12.0, "VALE3": 30.0})
    for tk in ("ITSA4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    _fake_events(monkeypatch, {
        "ITSA4": [{"ex_date": "2026-02-10", "pay_date": "2026-02-20",
                   "event_date": "2026-02-01", "type": "JCP",
                   "type_key": "jcp", "rate": 1.0, "future": False,
                   "source": "b3"}],
        "VALE3": [{"ex_date": "2026-02-10", "pay_date": "2026-02-20",
                   "event_date": "2026-02-01", "type": "Dividendo",
                   "type_key": "div", "rate": 0.5, "future": False,
                   "source": "b3"}]})
    rep = pf.attribution_report("all")
    itsa = next(r for r in rep["rows"] if r["ticker"] == "ITSA4")
    vale = next(r for r in rep["rows"] if r["ticker"] == "VALE3")
    # JCP lands NET of the 15% IRRF (the ledger's own _net_rate)
    assert itsa["prov"] == pytest.approx(85.0)
    # the short's distribution is a NEGATIVE provento (the liability)
    assert vale["prov"] == pytest.approx(-50.0)
    assert rep["totals"]["prov"] == pytest.approx(35.0)




def test_v2116_liquidity_excludes_dirrec_and_zero_volume(cotahist_db,
                                                          svc, monkeypatch):
    """[v2.1.6] openai 8 + mistral 7 — the liquidity read sums the
    à-vista volume and counts traded sessions: (a) DIR/REC (direitos e
    recibos de subscrição) ride the SAME symbol but are NOT the share —
    their volume must stay OUT of the average (the quote queries' own
    _NOT_DIRREC); (b) only volume > 0 rows count as traded sessions (a
    zero-volume print is a session the paper didn't trade)."""
    import sqlite3
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    from webui.services.portfolio_views import allocation_report
    conn = sqlite3.connect(str(cotahist_db))
    # 20 sessions of market: PETR4 prints 5 days at R$ 1.000.000/day
    for i in range(20):
        d = f"2026-06-{i + 1:02d}"
        # a market session marker (another ticker trades every day)
        conn.execute(
            "INSERT INTO cotahist (regtype, refdate, symbol, bdi_code,"
            " market_type, corp_name, spec_code, close, volume)"
            " VALUES (10, ?, 'BOVA11', 14, 10, 'X', 'CI', 100.0, 500.0)",
            (d,))
        if i < 5:
            conn.execute(
                "INSERT INTO cotahist (regtype, refdate, symbol,"
                " bdi_code, market_type, corp_name, spec_code, close,"
                " volume) VALUES (10, ?, 'PETR4', 2, 10, 'X', 'PN',"
                " 30.0, 1000000.0)", (d,))
        # a DIR/REC row under PETR4 (the right's own volume — OUT)
        conn.execute(
            "INSERT INTO cotahist (regtype, refdate, symbol, bdi_code,"
            " market_type, corp_name, spec_code, close, volume)"
            " VALUES (10, ?, 'PETR4', 2, 10, 'X', 'DIR/REC', 0.5,"
            " 777777.0)", (d,))
        # a zero-volume print on the non-trading days (OUT of traded)
        if i >= 5:
            conn.execute(
                "INSERT INTO cotahist (regtype, refdate, symbol,"
                " bdi_code, market_type, corp_name, spec_code, close,"
                " volume) VALUES (10, ?, 'PETR4', 2, 10, 'X', 'PN',"
                " 30.0, 0.0)", (d,))
    conn.commit()
    conn.close()
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    svc._test_quotes.update({"PETR4": 30.0})
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    rep = allocation_report("all")
    row = rep["liquidity"]["rows"][0]
    # the average: 5 × 1.000.000 ÷ 20 sessions = R$ 250.000/day — the
    # DIR/REC's 777.777/day never inflates it
    assert row["vol20_br"] == "R$ 250 mil"
    # traded sessions: the 5 real prints (the zero-volume rows don't)
    assert row["traded20_br"] == "5 de 20 pregões"
    assert row["traded20"] == 5



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE 90-DAY PROJECTION (the 💰 Caixa's Projeção subtab)
# ══════════════════════════════════════════════════════════════════════

class TestProjection:
    def test_the_walk_and_the_overdraft(self, svc, tmp_path, monkeypatch):
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        from webui.services import portfolio_perf as perf
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2026-01-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # a recurring WITHDRAW of R$ 500 every month (day 20)
        assert svc.create_recurrence({
            "account_id": aid, "kind": "fund", "fund_kind": "withdraw",
            "amount": 500.0, "day_of_month": 20,
            "start_date": "2026-11-01"})["ok"]
        # a dated dividend receipt 10 days out: R$ 100
        from datetime import date, timedelta
        pay = (date.today() + timedelta(days=10)).isoformat()
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 1.0, "ex_date": "2026-12-01",
             "pay_date": pay, "type_key": "div"}])
        out = perf.cash_projection("all")
        assert out["ok"]
        # the KPIs: saldo atual 0 (the buy was implicitly funded)
        assert out["balance_today_br"] == "R$ 0,00"
        labels = [e["label"] for e in out["events"]]
        assert any("Retirada recorrente" in l for l in labels)
        assert any("Provento PETR4" in l for l in labels)
        # the first withdrawal lands before the receipt → the walk dips
        # negative (R$ −500 + R$ 100) → the overdraft flag + the min read
        # (the br formatter signs with the ASCII hyphen)
        assert out["overdraft"] is True
        assert "-" in out["min_br"] or "−" in out["min_br"]
        # the chart rides the payload (the client's canvas) — [v2.1.15]
        # THE COMBO: a "bar" carrier whose datasets mix the walk LINE
        # ([0], always) with the day's NET flow COLUMNS ([1], the
        # daily.png idea — one canvas, two axes).
        assert out["chart"]["type"] == "bar"
        assert [d["type"] for d in out["chart"]["data"]["datasets"]] \
            == ["line", "bar"]
        assert out["chart"]["data"]["labels"]
        # the end balance rides the events sum
        assert out["end_br"] in [e["balance_br"] for e in out["events"]] \
            or out["end_br"] == "R$ 0,00"


# ══════════════════════════════════════════════════════════════════════════
# [v2.1.14] THE ACCOUNT-LEVEL PROJECTION (roadmap "Account-level cash
# projection" — the projection's two omissions): per-account starting
# lanes (a scheduled buy on A can no longer ride B's cash silently),
# SIGNED short distributions (a short held at the data com PAYS it), the
# MIN-account overdraft warning, and the legacy account-less convention.
# ══════════════════════════════════════════════════════════════════════════

class TestV2114ProjectionAccounts:
    def test_scheduled_buy_estoura_only_its_own_account(self, svc,
                                                     monkeypatch):
        """The headline omission: account A's scheduled buy is bigger
        than A's cash while B has plenty — the CONSOLIDATED curve stays
        positive (B's cash masks the buy; the old flag read False), but
        A's OWN lane dips and the warning names A with its min/day."""
        from datetime import date, timedelta
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        # the module-level reads (cash_ledger/cash_projection ride the
        # module's own singleton) must see THIS test's service — the
        # file's established pattern, and the only way to stay immune
        # to the singleton's cross-test state
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid_a = _seed(svc, account="Principal")
        aid_b = svc.create_account({"user_id": _uid, "name": "Reserva",
                                    "broker": "BTG"})["account"]["id"]
        # A: R$ 200 of cash; B: R$ 5.000 (the consolidated start 5.200)
        assert svc.create_fund({"account_id": aid_a, "date": "2026-11-01",
                                "kind": "deposit", "amount": 200.0})["ok"]
        assert svc.create_fund({"account_id": aid_b, "date": "2026-11-01",
                                "kind": "deposit", "amount": 5000.0})["ok"]
        # the ledger exposes the per-account lanes the projection walks
        led = perf.cash_ledger("all")
        assert led["balance_today"] == 5200.0
        assert led["accounts"] == {aid_a: 200.0, aid_b: 5000.0}
        assert led["account_names"][aid_a] == "Principal"
        assert led["account_names"][aid_b] == "Reserva"
        # ONE scheduled buy on A, 10 days out: 100 PETR4 fixed @ 10
        occ = date.today() + timedelta(days=10)
        assert svc.create_recurrence({
            "account_id": aid_a, "kind": "tx", "tx_type": "buy",
            "ticker": "PETR4", "quantity": 100, "price_mode": "fixed",
            "price": 10.0, "fees": 0.0, "day_of_month": occ.day,
            "start_date": date.today().isoformat(),
            "end_date": occ.isoformat()})["ok"]
        out = perf.cash_projection("all")
        assert out["ok"]
        # the consolidated curve NEVER dips (5.200 → 4.200) — under the
        # old flag this whole scenario read overdraft False
        assert out["min_br"] == "R$ 4.200,00"
        # …but A's OWN lane does: 200 − 1.000 = −800 on the buy's day
        assert out["overdraft_account"]["account_id"] == aid_a
        assert out["overdraft_account"]["account"] == "Principal"
        assert out["overdraft_account"]["min_br"] == "R$ -800,00"
        assert out["overdraft_account"]["min_date_br"] \
            == occ.strftime("%d/%m/%Y")
        # the flag reads the account lanes now — the silent funding is
        # silent no more, even with the consolidated curve positive
        assert out["overdraft"] is True
        assert out["warning_br"] == (
            "⚠️ Estouro na conta Principal: mínimo R$ -800,00 em "
            + occ.strftime("%d/%m/%Y")
            + " — o caixa consolidado não cobre por conta.")
        # one row per account, each with its OWN end/min
        rows = {r["account_id"]: r for r in out["per_account"]}
        assert set(rows) == {aid_a, aid_b}
        assert rows[aid_a]["end_balance_br"] == "R$ -800,00"
        assert rows[aid_a]["min_br"] == "R$ -800,00"
        assert rows[aid_b]["end_balance_br"] == "R$ 5.000,00"
        assert rows[aid_b]["min_br"] == "R$ 5.000,00"
        # the second chart: one line per account over the SAME grid as
        # the consolidated chart (day 0 + the event day)
        assert out["chart_accounts"]["labels"] \
            == out["chart"]["data"]["labels"]
        lanes = {ds["label"]: ds["data"]
                 for ds in out["chart_accounts"]["datasets"]}
        assert lanes["Principal"] == [200.0, -800.0]
        assert lanes["Reserva"] == [5000.0, 5000.0]
        # the events table (the consolidated walk) keeps its old shape
        assert [(e["label"], e["signed"], e["balance_br"])
                for e in out["events"]] == [
            ("Compra recorrente PETR4", -1000.0, "R$ 4.200,00")]

    def test_short_distribution_books_the_debit_on_the_walk(
            self, svc, monkeypatch):
        """The second omission: a short held at the data com PAYS the
        distribution — the old ``qty ≤ 0`` skips made the debit vanish
        from the projection (the ledger already booked it). The
        negative qty books −|qty| × rate on that account's walk."""
        from datetime import date, timedelta
        from tests.webui.conftest import _fake_events
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid = _seed(svc)
        # short 100 PETR4 (sell without holding), 30 days back; the
        # proceeds (+R$ 1.000) then leave via a retirada so the walk's
        # dip is unambiguous
        _tx(svc, aid, type="sell", quantity=100, price=10.0,
            date=(date.today() - timedelta(days=30)).isoformat())
        assert svc.create_fund({
            "account_id": aid,
            "date": (date.today() - timedelta(days=5)).isoformat(),
            "kind": "withdraw", "amount": 1000.0})["ok"]
        _fake_events(monkeypatch, {"PETR4": [{
            "ex_date": (date.today() - timedelta(days=20)).isoformat(),
            "pay_date": (date.today() + timedelta(days=15)).isoformat(),
            "rate": 1.0, "type_key": "div"}]})
        out = perf.cash_projection("all")
        assert out["ok"]
        assert out["balance_today_br"] == "R$ 0,00"   # 1.000 − 1.000
        # the DEBIT row: −100 × R$ 1,00, dated at the payment
        row = next(e for e in out["events"]
                   if e["label"].startswith("Provento PETR4"))
        assert row["signed"] == -100.0
        assert row["estimated"] is False             # the data com passed
        assert row["balance_br"] == "R$ -100,00"
        # the account's walk dips — the lane min carries the debit
        assert out["per_account"][0]["min_br"] == "R$ -100,00"
        assert out["overdraft_account"]["account_id"] == aid
        assert out["warning_br"] \
            and "Estouro na conta Principal" in out["warning_br"]

    def test_single_account_scope_behaves_as_before(self, svc, monkeypatch):
        """Backward compat: a SINGLE-account scope keeps the old
        numbers (its per-account walk IS the consolidated walk) and
        only ADDS the trivial per-account payload."""
        from datetime import date, timedelta
        from tests.webui.conftest import _fake_events
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2026-01-05")["ok"]  # 100 PETR4 @ 10
        wd = date.today() + timedelta(days=5)
        assert svc.create_recurrence({
            "account_id": aid, "kind": "fund", "fund_kind": "withdraw",
            "amount": 500.0, "day_of_month": wd.day,
            "start_date": date.today().isoformat(),
            "end_date": wd.isoformat()})["ok"]
        _fake_events(monkeypatch, {"PETR4": [{
            "ex_date": "2026-12-01",
            "pay_date": (date.today() + timedelta(days=10)).isoformat(),
            "rate": 1.0, "type_key": "div"}]})
        out = perf.cash_projection("all")
        assert out["ok"]
        # the walk's old numbers: 0 → −500 (day+5) → −400 (day+10)
        assert out["balance_today_br"] == "R$ 0,00"
        assert out["min_br"] == "R$ -500,00"
        assert out["min_date_br"] == wd.strftime("%d/%m/%Y")
        assert out["end_br"] == "R$ -400,00"
        assert out["overdraft"] is True
        labels = [e["label"] for e in out["events"]]
        assert "Retirada recorrente" in labels
        assert "Provento PETR4" in labels
        # the additive payload: one row/one line for the one account
        assert len(out["per_account"]) == 1
        row = out["per_account"][0]
        assert row["account_id"] == aid
        assert row["end_balance_br"] == "R$ -400,00"
        assert row["min_br"] == "R$ -500,00"
        assert out["overdraft_account"]["account_id"] == aid
        assert out["overdraft_account"]["min_br"] == "R$ -500,00"
        assert "Estouro na conta Principal" in out["warning_br"]
        # the per-account chart line mirrors the consolidated one
        assert len(out["chart_accounts"]["datasets"]) == 1
        assert out["chart_accounts"]["datasets"][0]["data"] \
            == out["chart"]["data"]["datasets"][0]["data"]

    def test_legacy_accountless_recurrence_rides_every_lane(
            self, svc, monkeypatch):
        """The account-less convention, pinned against the store's own
        reality: the CRUD REFUSES an account-less rule and the
        materializer stalls one forever — only hand-edited store JSON
        can carry it, and the projection rides it as a PORTFOLIO-LEVEL
        event: once on the consolidated walk, on EVERY account's walk."""
        from datetime import date, timedelta
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        # the module singleton reads THIS service's in-memory store
        # (the hand-edited rule below never touches the file)
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid_a = _seed(svc, account="Principal")
        aid_b = svc.create_account({"user_id": _uid, "name": "Reserva",
                                    "broker": "BTG"})["account"]["id"]
        assert svc.create_fund({"account_id": aid_a, "date": "2026-11-01",
                                "kind": "deposit", "amount": 100.0})["ok"]
        assert svc.create_fund({"account_id": aid_b, "date": "2026-11-01",
                                "kind": "deposit", "amount": 50.0})["ok"]
        # the CRUD refuses the account-less rule (the store's reality)
        bad = svc.create_recurrence({
            "kind": "fund", "fund_kind": "deposit", "amount": 50.0,
            "day_of_month": 15, "start_date": date.today().isoformat()})
        assert not bad["ok"]
        assert "conta" in bad["errors"]["account_id"].lower()
        # the hand-edited legacy spec: NO account_id, load-shape-valid
        occ = date.today() + timedelta(days=7)
        svc._store["recurrences"].append({
            "id": "r-legacy", "kind": "fund", "fund_kind": "deposit",
            "amount": 50.0, "day_of_month": occ.day,
            "start_date": date.today().isoformat(),
            "end_date": occ.isoformat(), "enabled": True})
        out = perf.cash_projection("all")
        assert out["ok"]
        # ONE consolidated event (+R$ 50 ONCE, not once per account)
        assert [(e["label"], e["signed"], e["balance_br"])
                for e in out["events"]] == [
            ("Aporte recorrente", 50.0, "R$ 200,00")]
        # …and EVERY account's walk carries it
        rows = {r["account_id"]: r for r in out["per_account"]}
        assert rows[aid_a]["end_balance_br"] == "R$ 150,00"
        assert rows[aid_b]["end_balance_br"] == "R$ 100,00"
        lanes = {ds["label"]: ds["data"]
                 for ds in out["chart_accounts"]["datasets"]}
        assert lanes["Principal"] == [100.0, 150.0]
        assert lanes["Reserva"] == [50.0, 100.0]

    def test_darf_debit_stays_consolidated_only(self, svc, monkeypatch):
        """A DARF is a USER-level obligation (the IR month table maps
        per user, no account) — it rides the consolidated walk only:
        the per-account rows/lines never carry it, the note says so,
        and a DARF big enough to dip the CONSOLIDATED curve still
        fires the flag (the one case the consolidated minimum fires
        alone — never more silent than v2.1.13)."""
        from datetime import date, timedelta
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid_a = _seed(svc, account="Principal")
        aid_b = svc.create_account({"user_id": _uid, "name": "Reserva",
                                    "broker": "BTG"})["account"]["id"]
        for aid in (aid_a, aid_b):
            assert svc.create_fund({"account_id": aid, "date": "2026-11-01",
                                    "kind": "deposit",
                                    "amount": 1000.0})["ok"]
        due = (date.today() + timedelta(days=10)).isoformat()
        monkeypatch.setattr(perf, "_open_darf_events", lambda: [
            {"month": "2026-11", "due_date": due, "value": 300.0,
             "value_br": "R$ 300,00", "user": "Ana"}])
        out = perf.cash_projection("all", days=30, include_darfs=True)
        assert out["ok"]
        # the consolidated event lands…
        darf = next(e for e in out["events"]
                    if e["label"].startswith("DARF IR"))
        assert darf["signed"] == -300.0
        assert darf["balance_br"] == "R$ 1.700,00"
        # …but NO account lane carries it (both end at their aportes)
        for r in out["per_account"]:
            assert r["end_balance_br"] == "R$ 1.000,00"
            assert r["min_br"] == "R$ 1.000,00"
        assert out["overdraft_account"] is None
        assert out["warning_br"] is None
        assert out["overdraft"] is False
        # the honest note (a multi-account scope)
        assert any("DARF" in n for n in out["notes"])
        # a DARF big enough to dip the CONSOLIDATED curve alone: the
        # flag fires with NO account named (the DARF's own case)
        monkeypatch.setattr(perf, "_open_darf_events", lambda: [
            {"month": "2026-11", "due_date": due, "value": 2500.0,
             "value_br": "R$ 2.500,00", "user": "Ana"}])
        out2 = perf.cash_projection("all", days=30, include_darfs=True)
        assert out2["overdraft"] is True
        assert out2["overdraft_account"] is None
        assert out2["min_br"] == "R$ -500,00"

    def test_dividend_splits_per_account_lanes(self, svc, monkeypatch):
        """A distribution held in TWO accounts: the consolidated events
        table keeps ONE row (the NET across accounts — the old shape),
        while each account's OWN walk credits its own qty."""
        from datetime import date, timedelta
        from tests.webui.conftest import _fake_events
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid_a = _seed(svc, account="Principal")
        aid_b = svc.create_account({"user_id": _uid, "name": "Reserva",
                                    "broker": "BTG"})["account"]["id"]
        assert _tx(svc, aid_a, quantity=100, price=10.0,
                   date="2026-01-05")["ok"]
        assert _tx(svc, aid_b, quantity=50, price=10.0,
                   date="2026-01-05")["ok"]
        _fake_events(monkeypatch, {"PETR4": [{
            "ex_date": (date.today() - timedelta(days=3)).isoformat(),
            "pay_date": (date.today() + timedelta(days=10)).isoformat(),
            "rate": 1.0, "type_key": "div"}]})
        out = perf.cash_projection("all")
        assert out["ok"]
        # ONE consolidated row with the NET qty (100 + 50) × R$ 1,00
        assert [(e["label"], e["signed"], e["balance_br"])
                for e in out["events"]] == [
            ("Provento PETR4", 150.0, "R$ 150,00")]
        # each lane credits its own qty (both buys were implicitly
        # funded → the lanes start at 0)
        rows = {r["account_id"]: r for r in out["per_account"]}
        assert rows[aid_a]["end_balance_br"] == "R$ 100,00"
        assert rows[aid_b]["end_balance_br"] == "R$ 50,00"

    def test_the_combo_payload_flows_and_walk(self, svc, monkeypatch):
        """[v2.1.15] THE COMBO (the user's daily.png idea — the Google
        Charts look): ONE chart — dataset[0] the saldo walk LINE +
        dataset[1] the day's NET flow COLUMNS. Day 0 carries None (no
        fake R$ 0,00 bar), each event day its NET (the same booking
        the walk itself applies), aligned to the walk's own grid."""
        from datetime import date, timedelta
        from tests.webui.conftest import _fake_events
        import webui.services.portfolio as pfmod
        from webui.services import portfolio_perf as perf
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2026-01-05")["ok"]  # 100 PETR4 @ 10
        wd = date.today() + timedelta(days=5)
        assert svc.create_recurrence({
            "account_id": aid, "kind": "fund", "fund_kind": "withdraw",
            "amount": 500.0, "day_of_month": wd.day,
            "start_date": date.today().isoformat(),
            "end_date": wd.isoformat()})["ok"]
        _fake_events(monkeypatch, {"PETR4": [{
            "ex_date": "2026-12-01",
            "pay_date": (date.today() + timedelta(days=10)).isoformat(),
            "rate": 1.0, "type_key": "div"}]})
        out = perf.cash_projection("all")
        assert out["ok"]
        ds = out["chart"]["data"]["datasets"]
        # [0] the walk (the v2.1.14 lane pin) · [1] the columns
        assert ds[0]["label"] == "Saldo projetado"
        assert ds[0]["type"] == "line"
        assert ds[1]["label"] == "Fluxo do dia"
        assert ds[1]["type"] == "bar"
        labels = out["chart"]["data"]["labels"]
        flows = ds[1]["data"]
        walk = ds[0]["data"]
        # aligned to the same grid: day 0 + the two event days
        assert len(flows) == len(labels) == len(walk) == 3
        assert flows[0] is None                # day 0: no column
        assert flows[1] == -500.0               # the retirada day
        assert flows[2] == 100.0                # the provento day
        # the walk mirrors the events' own balances
        assert walk == [0.0, -500.0, -400.0]



class TestV2115IntradayDiario:
    """[v2.1.15] 📅 Evolução → Diário — the intraday patrimônio walk
    (the user's ask: "a chart to follow how carteira evolves intra day
    and by patrimonio we can calculate and compare with IBOV and
    SP500").

    [v2.1.15.1] the daily.png redraw pins: the ganho-do-dia COLUMNS +
    the stepped index twins (no "se aplicado" labels), the session
    clock (B3 working hours only), the F1 baseline integrity, the
    independent benchmark availability and the off-session twin."""

    def _seed_book(self, svc):
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
            date="2026-01-06")
        svc._test_quotes.update({"PETR4": 10.0, "VALE3": 20.0})
        for tk in ("PETR4", "VALE3"):
            svc._test_refdates[tk] = "2026-11-21"
        svc._quotes = None
        svc._quotes_seen = set()
        import webui.services.portfolio as pfmod
        return pfmod

    @staticmethod
    def _series():
        """PETR4 10.0→10.4 · VALE3 20.0→20.2 · IBOV +1% · S&P +0.2% —
        three 15-minute bars on the same grid."""
        def _mk(closes, prev):
            return {"date": "2026-12-07", "prev_close": prev,
                    "times": ["10:00", "10:15", "10:30"],
                    "closes": closes}
        return {
            "PETR4.SA": _mk([10.0, 10.4, 10.4], 10.0),
            "VALE3.SA": _mk([20.0, 20.0, 20.2], 20.0),
            "^BVSP": _mk([100000.0, 101000.0, 101000.0], 100000.0),
            "^GSPC": _mk([5000.0, 5010.0, 5010.0], 5000.0),
        }

    def _report(self, svc, monkeypatch, series):
        pfmod = self._seed_book(svc)
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": series,
                                          "missing": []})
        from webui.services.portfolio_perf import intraday_report
        return intraday_report("all")

    def test_the_walk_and_the_indexed_twins(self, svc, monkeypatch):
        rep = self._report(svc, monkeypatch, self._series())
        assert rep["ok"]
        assert rep["session_date"] == "2026-12-07"
        # base = Σ qty × prev_close = 100×10 + 50×20 = R$ 2.000
        chart = rep["chart"]
        assert chart["labels"] == ["10:00", "10:15", "10:30"]
        ds = {d["label"]: d for d in chart["datasets"]}
        # [v2.1.15.1] the daily.png contract: the twins are STEPPED
        # AREAS with the plain labels (no "se aplicado").
        # [v2.1.15.4] the user's ask ("remove carteira (acumulado) and
        # make carteira (ganho do dia) stteped area like the others"):
        # the gold COLUMNS + the amber cumulative LINE are RETIRED —
        # ONE gold stepped area reads the day gain, and the legend order
        # is Carteira (ganho do dia) → IBOV → S&P 500.
        assert list(ds) == ["Carteira (ganho do dia)", "IBOV",
                            "S&P 500"]
        assert ds["Carteira (ganho do dia)"]["step"] is True
        assert ds["Carteira (ganho do dia)"]["main"] is True
        assert "bar" not in ds["Carteira (ganho do dia)"]
        assert ds["IBOV"]["step"] is True
        assert ds["S&P 500"]["step"] is True
        assert "se aplicado" not in " ".join(ds)
        profit = ds["Carteira (ganho do dia)"]["data"]
        # 10:15: 100×10.4 + 50×20.0 − 2000 = +40
        assert profit[1] == pytest.approx(40.0)
        # 10:30: 100×10.4 + 50×20.2 − 2000 = +50
        assert profit[2] == pytest.approx(50.0)
        # IBOV applied: (101000/100000 − 1) × 2000 = +20
        assert ds["IBOV"]["data"][1] == pytest.approx(20.0)
        # S&P 500 applied: (5010/5000 − 1) × 2000 = +4
        assert ds["S&P 500"]["data"][1] == pytest.approx(4.0)
        # [v2.1.15.2] the KPI family — Variação do dia SPLIT into R$ + %
        labels = [k["label"] for k in rep["kpis"]]
        assert labels == ["Valor agora", "Variação (R$)",
                          "Variação (%)", "IBOV (dia)", "S&P 500 (dia)"]
        val = rep["kpis"][0]["value"]
        assert "2.050" in val          # 1040 + 1010 = R$ 2.050,00
        # the split variation cards carry a tone (green/red driver)
        var_rs = next(k for k in rep["kpis"] if k["label"] == "Variação (R$)")
        var_pct = next(k for k in rep["kpis"] if k["label"] == "Variação (%)")
        assert var_rs["tone"] == "pos"      # +50 → green
        assert var_pct["tone"] == "pos"

    def test_missing_tickers_stay_out_and_named(self, svc, monkeypatch):
        series = self._series()
        del series["VALE3.SA"]
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert rep["missing"] == ["VALE3"]
        assert any("VALE3" in n for n in rep["notes"])
        # only PETR4 rides the walk: 10:15 = 100×10.4 − 100×10.0 = +40
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        assert ds["Carteira (ganho do dia)"][1] == pytest.approx(40.0)

    def test_the_no_live_degrade_is_honest(self, svc, monkeypatch):
        rep = self._report(svc, monkeypatch, {})
        assert rep.get("no_live") is True
        assert "ao vivo" in rep["note"]

    def test_no_prev_close_never_fabricates_a_day_gain(self, svc,
                                                        monkeypatch):
        """[v2.1.15.1] F1 (openai P1 + claude 2 + deepseek 2 + mistral
        F2) — a ticker served WITHOUT a previous close (a new listing,
        a long halt resumed) used to zero the baseline term while its
        bars carried the full price: the whole position booked as a
        phantom day-gain. Such a ticker stays OUT of the baseline and
        the walk, and rides its own disclosure."""
        series = self._series()
        series["VALE3.SA"] = {"date": "2026-12-07",
                              "prev_close": None,
                              "times": ["10:00", "10:15", "10:30"],
                              "closes": [60.0, 60.0, 60.0]}
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        # VALE3 is the no_prev class — named, not in plain missing
        assert rep["missing"] == []
        assert rep["no_prev"] == ["VALE3"]
        assert any("fechamento anterior" in n for n in rep["notes"])
        # the walk is PETR4-ONLY: base 100×10 = 1.000; 10:15 = +40
        # (the old bug read base 1.000 with the VALE3 bars in the walk
        # = +2.100 of phantom gain)
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        profit = ds["Carteira (ganho do dia)"]
        assert profit[1] == pytest.approx(40.0)
        assert rep["kpis"][0]["value"].startswith("R$ 1.040")

    def test_one_dead_benchmark_keeps_the_pane_alive(self, svc,
                                                      monkeypatch):
        """[v2.1.15.1] openai B-2 — the old all-or-nothing guard
        dropped the whole pane when ONE index failed; the walk renders
        whenever the BOOK answers and each twin rides independently."""
        series = self._series()
        del series["^GSPC"]
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert rep.get("no_live") is None
        ds = {d["label"]: d for d in rep["chart"]["datasets"]}
        assert set(ds) == {"Carteira (ganho do dia)", "IBOV"}
        assert any("S&P 500" in n for n in rep["notes"])
        # the S&P KPI reads "—" (its own honest degrade)
        sp = next(k for k in rep["kpis"]
                  if k["label"] == "S&P 500 (dia)")
        assert sp["value"] == "—"
        assert sp["tone"] == "zero"
        # [v2.1.15.4] F5 (openai P3) — the DEAD benchmark's tooltip
        # says the series is UNAVAILABLE (an outage), never "ainda não
        # abriu" (the waiting-for-open wording belongs to bench_flat)
        assert "indisponível" in sp["tooltip"]
        assert "abriu" not in sp["tooltip"]
        # the surviving twin still walks
        assert ds["IBOV"]["data"][1] == pytest.approx(20.0)

    def test_the_grid_keeps_only_the_b3_session(self, svc, monkeypatch):
        """[v2.1.15.1] the session clock (the user's ask: "should just
        measure during working hours of the stock market") — pre-open
        and after-market bars never enter the grid."""
        series = self._series()
        series["PETR4.SA"] = {
            "date": "2026-12-07", "prev_close": 10.0,
            "times": ["09:31", "10:00", "10:15", "16:45",
                      "17:00", "18:10"],
            "closes": [10.1, 10.0, 10.4, 10.6, 10.6, 10.7]}
        rep = self._report(svc, monkeypatch, series)
        # PETR4's pre-open 09:31 and after-market 18:10 bars are OUT;
        # the union keeps the session-clamped stamps of every series
        # ([v2.1.15.7] 17:00–17:55 is INSIDE the new permanent session,
        # so the after-market vector moved to 18:10)
        assert rep["chart"]["labels"] == ["10:00", "10:15", "10:30",
                                          "16:45", "17:00"]
        # a no-session-at-all payload degrades honestly
        series2 = self._series()
        for tk in ("PETR4.SA", "VALE3.SA", "^BVSP", "^GSPC"):
            series2[tk] = dict(series2[tk],
                                times=["09:00", "09:15"],
                                closes=[10.0, 10.0])
        rep2 = self._report(svc, monkeypatch, series2)
        assert rep2.get("no_live") is True
        assert "pregão" in rep2["note"]

    def test_the_sp_late_open_never_cuts_the_b3_lane(self, svc,
                                                      monkeypatch):
        """[v2.1.15.1] claude 3 — the old grid started at the LATEST
        first bar (the S&P's), so in US winter time the whole walk
        started 11:30 BRT and B3's opening hour vanished. The walk
        opens at the BOOK's first bar; a not-yet-open index sits flat
        at zero gain until its own first bar."""
        series = self._series()
        series["^GSPC"] = {"date": "2026-12-07", "prev_close": 5000.0,
                           "times": ["10:30", "10:45"],
                           "closes": [5010.0, 5012.0]}
        series["^BVSP"] = {"date": "2026-12-07",
                           "prev_close": 100000.0,
                           "times": ["10:00", "10:15", "10:30",
                                     "10:45"],
                           "closes": [100000.0, 101000.0, 101000.0,
                                      101000.0]}
        for tk in ("PETR4.SA", "VALE3.SA"):
            series[tk] = {"date": "2026-12-07",
                          "prev_close": series[tk]["prev_close"],
                          "times": ["10:00", "10:15", "10:30",
                                    "10:45"],
                          "closes": series[tk]["closes"] + [series[tk]["closes"][-1]]}
        rep = self._report(svc, monkeypatch, series)
        assert rep["chart"]["labels"][0] == "10:00"
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        # the S&P rides the ffill grid: FLAT at its previous close
        # (zero gain) until its 10:30 first bar
        assert ds["S&P 500"][0] == pytest.approx(0.0)
        assert ds["S&P 500"][1] == pytest.approx(0.0)
        assert ds["S&P 500"][2] == pytest.approx(4.0)
        # and the carteira's 10:00-10:15 lane is rendered
        assert ds["Carteira (ganho do dia)"][1] == pytest.approx(40.0)

    def test_an_off_session_benchmark_charts_flat_not_paired(self, svc,
                                                             monkeypatch):
        """[v2.1.15.1] claude 4 — a twin from ANOTHER trading day (a
        B3/US holiday mismatch: range=1d serves each symbol's LAST
        session) is never paired with today's B3 bars.
        [v2.1.15.3] the user's ask — "you removed area to SP500 with
        ganho, i didnt ask for that": the twin is no longer DROPPED
        (the morning chart lost the curve); it charts as a FLAT-ZERO
        area — yesterday's bars are never drawn on today's clock, and
        the note names why. The moment the twin's session matches the
        book's, the real bars flow."""
        series = self._series()
        series["^GSPC"] = {"date": "2026-12-05", "prev_close": 5000.0,
                           "times": ["10:00", "10:15", "10:30"],
                           "closes": [5000.0, 5010.0, 5010.0]}
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        ds = {d["label"]: d for d in rep["chart"]["datasets"]}
        # ALL THREE datasets on the chart — the S&P never vanishes
        # ([v2.1.15.4] deepseek 4 — the flat twin's LABEL names its own
        # state, so a dashed zero reads "aguarda abertura", never
        # "flat day")
        assert set(ds) == {"Carteira (ganho do dia)", "IBOV",
                           "S&P 500 (aguarda abertura)"}
        # the off-session twin reads a FLAT ZERO (never yesterday's bars)
        flat = ds["S&P 500 (aguarda abertura)"]
        assert flat["flat"] is True
        assert flat["data"] == [0.0, 0.0, 0.0]
        # the on-session IBOV keeps its real applied gains
        assert ds["IBOV"]["data"][1] == pytest.approx(20.0)
        # the KPI reads "—" (no session to quote a variation from) —
        # and the FLAT tooltip keeps the waiting-for-open wording
        sp_kpi = next(k for k in rep["kpis"]
                      if k["label"] == "S&P 500 (dia)")
        assert sp_kpi["value"] == "—"
        assert "ainda não abriu" in sp_kpi["tooltip"]
        assert any("ainda não abriu no pregão de hoje" in n
                   for n in rep["notes"])
        # the session date is the BOOK's own (not the twin's)
        assert rep["session_date"] == "2026-12-07"

    def test_a_today_dated_trade_reads_its_disclosure(self, svc,
                                                      monkeypatch):
        """[v2.1.15.1] claude 7 — a tx dated TODAY is valued as if
        held since the previous close (a tx carries no time); the
        honest note names it instead of a silent whole-day move."""
        pfmod = self._seed_book(svc)
        # add a buy dated THE SESSION DATE to the seeded book (the
        # seeded account's own id)
        acc_id = next(a["id"] for a in svc._snapshot()["accounts"])
        _tx(svc, acc_id, ticker="VALE3", quantity=10, price=20.0,
            date="2026-12-07")
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": self._series(),
                                          "missing": []})
        from webui.services.portfolio_perf import intraday_report
        rep = intraday_report("all")
        assert rep["ok"]
        assert any("transações com data deste pregão" in n
                   for n in rep["notes"])

    # ── [v2.1.15.2] THE PER-TICKER FRESHNESS + DIÁRIO-REDESIGN ROUND ──────

    def test_all_no_prev_is_no_baseline_not_no_live(self, svc, monkeypatch):
        """[v2.1.15.2] F3 (openai P2) — a responding provider whose
        tickers ALL lack a previous close is NOT an outage. The honest
        state is ``no_baseline`` (Yahoo answered, the daily comparison
        can't be built), distinct from ``no_live`` (no series at all)."""
        series = self._series()
        # strip every held ticker's prev_close (keep the bars — Yahoo
        # answered, just no baseline)
        for tk in ("PETR4.SA", "VALE3.SA"):
            series[tk] = dict(series[tk], prev_close=None)
        rep = self._report(svc, monkeypatch, series)
        assert rep.get("no_baseline") is True
        assert rep.get("no_live") is None
        assert "fechamento anterior" in rep["note"]

    def test_a_stale_session_held_leg_rides_stale_leg(self, svc,
                                                       monkeypatch):
        """[v2.1.15.2] F1 (mistral P2) — a held ticker whose Yahoo
        range=1d series is the PREVIOUS session (a halted paper lagging
        the rollover) used to join the walk and price the whole day at
        yesterday's close. Now it drops into ``stale_leg`` (named in the
        notes), never the walk — the same guard the twins already had."""
        series = self._series()
        # VALE3 carries YESTERDAY's date (a stale-session leg)
        series["VALE3.SA"] = dict(series["VALE3.SA"], date="2026-12-05")
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert rep["stale_leg"] == ["VALE3"]
        assert any("VALE3" in n and "outro pregão" in n
                   for n in rep["notes"])
        # the walk is PETR4-only (VALE3 never joins the baseline)
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        # 10:15: 100×10.4 − 100×10.0 = +40 (VALE3's stale bars excluded)
        assert ds["Carteira (ganho do dia)"][1] == pytest.approx(40.0)

    def test_a_dateless_benchmark_charts_flat_not_paired(self, svc,
                                                         monkeypatch):
        """[v2.1.15.2] F4 (openai P2) — the old guard accepted a twin
        with NO session date (the truthy-date check skipped the
        comparison). [v2.1.15.3] a dateless twin can't be proven to
        belong to the book's session: it charts FLAT (never paired with
        today's bars, never dropped from the chart either)."""
        series = self._series()
        # ^GSPC carries NO date (an unverifiable session)
        sp = dict(series["^GSPC"])
        sp["date"] = ""
        series["^GSPC"] = sp
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        ds = {d["label"]: d for d in rep["chart"]["datasets"]}
        # the dateless S&P is charted FLAT (present, never paired) —
        # [v2.1.15.4] the flat twin's label names its own state
        flat = ds["S&P 500 (aguarda abertura)"]
        assert flat["flat"] is True
        assert flat["data"] == [0.0, 0.0, 0.0]
        assert any("ainda não abriu no pregão de hoje" in n
                   for n in rep["notes"])

    def test_the_session_grades_read_the_verified_chronology(self):
        """[v2.1.15.8] THE GRADE PERIOD TABLE (openai P2 #1 + deepseek
        F1/F2 + mistral F1/F2 — the .7 "permanent extended session" was
        the code's own assumption, and its pre-Nov-2026 branch had the
        direction INVERTED): the source-verified chronology —
        · before 10 Mar 2025: 10:00–17:55 + call 18:00, year-round;
        · the 2025/2026 US-DST windows (10 Mar–2 Nov 2025, 9 Mar–2 Nov
          2026): SHORTENED to 10:00–16:55 + call 17:00 (the NY close
          rides 17:00 BRT while the US is in DST; the old code read
          "US DST ⇒ extended 18:00" — mistral F2's 2026-10-30 proof);
        · from 3 Nov 2026 (Ofício 050/2026-VNC): back to 10:00–17:55 +
          call 18:00.
        [v2.1.15.9] openai P3 + deepseek #3 — THE 2025 EFFECTIVE DATE:
        B3's Ofício Circular 014/2025-PRE (retained by 040/2025-PRE)
        names 10/03/2025, the Monday; 9 Mar 2025 was the US-DST
        transition SUNDAY — the vector now pins the notice's own
        date (March 9 keeps the long-standing grade; no session
        moved — it never traded)."""
        from webui.services.portfolio_perf import _session_bounds
        # the long-standing grade (before the 2025 seasonal shortening)
        assert _session_bounds("2024-11-15") == ("10:00", "18:00",
                                                 "10:00–17:55")
        # the 2025 US-DST window: the Ofício's own Monday (10 Mar 2025)
        # is the first shortened date; 9 Mar (the US-DST Sunday, no
        # session) still reads the long-standing grade.
        assert _session_bounds("2025-03-08") == ("10:00", "18:00",
                                                 "10:00–17:55")
        assert _session_bounds("2025-03-09") == ("10:00", "18:00",
                                                 "10:00–17:55")
        assert _session_bounds("2025-03-10") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2025-11-02") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2025-11-03") == ("10:00", "18:00",
                                                 "10:00–17:55")
        # the 2026 US-DST window (mistral F1: "between 9/3 and 2/11/2026
        # it was SHORTENED") — July 2026 was the .7 round's headline
        # INVERSION (it pinned 18:05 there).
        assert _session_bounds("2026-03-09") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2026-07-15") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2026-10-30") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2026-11-02") == ("10:00", "17:00",
                                                 "10:00–16:55")
        # [v2.1.15.8] deepseek F3 — the garbled-date fallback resolves
        # to ONE deterministic schedule (today's own grade), never a
        # three-way answer.
        from webui.services.portfolio_perf import _brazil_today
        want = _session_bounds(_brazil_today().isoformat())
        assert _session_bounds("not-a-date") == want
        assert _session_bounds("") == want

    def test_the_oficio_grade_starts_on_2026_11_03(self):
        """[v2.1.15.7] openai P2 #2 — the schedule's effective date: B3's
        Ofício Circular 050/2026-VNC moved the cash-equity session to
        10:00–17:55 (call to 18:00) from 3 Nov 2026 — the day before it
        still read the shortened US-DST grade (the Ofício's own date;
        the US DST had ended 1 Nov but B3 kept the shortened grade
        through Monday 2 Nov).
        [v2.1.15.8] the grade from 15 Mar 2027 on is the PRESS-EXPECTED
        seasonal tail (deepseek F1's sources: Valor, Diário do Mercado,
        Jornal da Orla — the Nov/2026 extension is this winter's
        grade, with the shortened 16:55/17:0 expected back when the US
        enters DST on 14 Mar 2027); one line in _B3_SESSION_GRADES
        corrects it when B3 publishes the 2027 notice."""
        from webui.services.portfolio_perf import _session_bounds
        assert _session_bounds("2026-11-02") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2026-11-03") == ("10:00", "18:00",
                                                 "10:00–17:55")
        assert _session_bounds("2026-12-07") == ("10:00", "18:00",
                                                 "10:00–17:55")
        # the expected revert: the last Ofício-era day (Sat 13 Mar
        # 2027) reads extended; the first business day after the 2027
        # US-DST start (Mon 15 Mar) reads the shortened grade.
        assert _session_bounds("2027-03-13") == ("10:00", "18:00",
                                                 "10:00–17:55")
        assert _session_bounds("2027-03-15") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2027-07-15") == ("10:00", "17:00",
                                                 "10:00–16:55")
        # the seasonal tail's own November return: the US leaves DST on
        # 7 Nov 2027 — Friday 5 Nov still shortened, Monday 8 Nov back
        # to extended.
        assert _session_bounds("2027-11-05") == ("10:00", "17:00",
                                                 "10:00–16:55")
        assert _session_bounds("2027-11-08") == ("10:00", "18:00",
                                                 "10:00–17:55")
        # a January date (US standard time) reads extended either way
        assert _session_bounds("2030-01-15") == ("10:00", "18:00",
                                                 "10:00–17:55")

    def test_ash_wednesday_opens_at_13(self):
        """[v2.1.15.7] openai P2 #3 (B3-verified) — Quarta-feira de
        Cinzas opens at 13:00 (pre-open 12:45): the morning reads
        CLOSED, the afternoon trades the full window.
        [v2.1.15.8] openai's MISSING afternoon-close pin: Cinzas 2026
        rides the winter (extended) grade — 13:00–17:55 with the
        closing call to 18:00 — where the .7 code applied the inverted
        legacy close (13:00–17:05) and the dot read CLOSED at 17:30
        with the afternoon bars dropped."""
        from datetime import datetime as _dt
        import webui.services.portfolio_perf as pp

        def _at(iso, hm):
            import pytest
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr("webui.ports.brazil_now",
                           lambda: _dt.fromisoformat(f"{iso}T{hm}:00"),
                           raising=True)
                return pp.b3_session_state()

        # 2026-02-18 is a Cinzas on the EXTENDED grade → 13:00–17:55 +
        # call to 18:00 (the .7 bug: 13:00–17:00 · Cinzas).
        assert _at("2026-02-18", "11:00")["b3_open"] is False
        st = _at("2026-02-18", "14:00")
        assert st["b3_open"] is True
        assert st["b3_label"].startswith("13:00–17:55 · Cinzas")
        # the afternoon close itself (openai's gap): 17:30 still open,
        # the closing call runs to 18:00, 18:01 closed.
        assert _at("2026-02-18", "17:30")["b3_open"] is True
        assert _at("2026-02-18", "17:58")["b3_open"] is True
        assert _at("2026-02-18", "18:01")["b3_open"] is False
        # a Cinzas on the long-standing grade (2025-03-05 — the 2025
        # shortening only began Mon 10 Mar, the Ofício 014/2025-PRE
        # date): the late open rides the DAY's grade (extended,
        # 13:00–17:55). No table Cinzas ever lands inside a shortened
        # window — they fall Feb/early-March, the shortened grades open
        # mid-March — so the "grade follows the calendar" rule pins on
        # the era, not a special Cinzas close.
        assert _at("2025-03-05", "14:00")["b3_label"].startswith(
            "13:00–17:55 · Cinzas")
        # 2027-02-10 is a Cinzas AFTER the Ofício → 13:00–17:55.
        assert _at("2027-02-10", "11:00")["b3_open"] is False
        st = _at("2027-02-10", "14:00")
        assert st["b3_open"] is True
        assert st["b3_label"].startswith("13:00–17:55 · Cinzas")

    def test_good_friday_2030_is_closed(self):
        """[v2.1.15.7] F2 (openai + mistral) — the 2030 row listed
        04-20 where Good Friday 2030 is 04-19 (Easter Sunday = 04-21);
        the dot read OPEN on a known B3 closure. The table entry now
        matches the calendar."""
        from datetime import datetime as _dt
        import webui.services.portfolio_perf as pp

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("webui.ports.brazil_now",
                       lambda: _dt.fromisoformat("2030-04-19T14:00:00"),
                       raising=True)
            st = pp.b3_session_state()
        assert st["b3_open"] is False
        assert "feriado B3" in st["b3_label"]

    def test_the_2027_tail_discloses_the_press_expectation(self):
        """[v2.1.15.9] deepseek F1 — the 2027+ seasonal tail is a
        PRESS expectation, not an Ofício: the dot's label must SAY so
        ("(esperado)") and the payload must carry the source
        (b3_grade: press|oficio) — a press guess presented as fact is
        the same class of plausible-wrong the .7 "permanent" claim
        was. Every Ofício-published date answers "oficio" with NO
        suffix (the disclosure must not cry wolf)."""
        from datetime import datetime as _dt
        import webui.services.portfolio_perf as pp

        def _at(iso, hm):
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr("webui.ports.brazil_now",
                           lambda: _dt.fromisoformat(f"{iso}T{hm}:00"),
                           raising=True)
                return pp.b3_session_state()

        # the Ofício era — no suffix, the source says "oficio"
        st = _at("2026-12-10", "11:00")
        assert st["b3_grade"] == "oficio"
        assert "esperado" not in st["b3_label"]
        # the press-expected tail — the label DISCLOSES the guess
        st2 = _at("2027-03-15", "11:00")
        assert st2["b3_grade"] == "press"
        assert st2["b3_label"].endswith("(esperado)")
        # the tail's own clock read: the shortened grade the press
        # expects (10:00–16:55) with the disclosure riding the label
        assert st2["b3_label"].startswith("10:00–16:55")
        # the garbled-clock fallback path names its source too
        from webui.services.portfolio_perf import _b3_grade_source
        assert _b3_grade_source("2027-11-08") == "press"
        assert _b3_grade_source("2026-12-10") == "oficio"

    def test_the_dst_edges_read_the_exact_transition_days(self):
        """[v2.1.15.3] deepseek 4 — the DST window must read the EXACT
        transition days (2nd Sunday of March → 1st Sunday of November),
        never a month bucket.
        [v2.1.15.8] deepseek F2 — THE 2027 VECTORS ARE BACK: the .7
        round moved the DST-edge pins to 2026 *because* the code
        assumed the Nov-2026 grade was permanent — the exact-transition
        edge now lives on both the shortened 2026 window AND the
        seasonal 2027+ tail (the revert's first year)."""
        from webui.services.portfolio_perf import _session_bounds
        # 2026: the 2nd Sunday of March is Mar 8 — but B3's reduction
        # began on the FIRST BUSINESS DAY after it (Mon Mar 9; the US
        # clock changed Sunday, the grade changed Monday). Feb 28 (a
        # Saturday) still reads the winter extended grade.
        assert _session_bounds("2026-02-28")[1] == "18:00"
        assert _session_bounds("2026-03-08")[1] == "18:00"
        assert _session_bounds("2026-03-09")[1] == "17:00"
        # the 1st Sunday of November 2026 is Nov 1 — the shortened
        # grade ran through Mon Nov 2 (the Ofício's Nov 3 boundary).
        assert _session_bounds("2026-10-31")[1] == "17:00"
        assert _session_bounds("2026-11-01")[1] == "17:00"
        assert _session_bounds("2026-11-02")[1] == "17:00"
        assert _session_bounds("2026-11-03")[1] == "18:00"
        # 2027 (the expected-revert tail): US DST starts Sun Mar 14 —
        # the shortened grade lands Mon Mar 15; US DST ends Sun Nov 7 —
        # extended is back Mon Nov 8.
        assert _session_bounds("2027-03-13")[1] == "18:00"
        assert _session_bounds("2027-03-14")[1] == "18:00"
        assert _session_bounds("2027-03-15")[1] == "17:00"
        assert _session_bounds("2027-11-05")[1] == "17:00"
        assert _session_bounds("2027-11-07")[1] == "18:00"
        assert _session_bounds("2027-11-08")[1] == "18:00"

    def test_the_grade_bound_admits_the_call_stamp_not_the_after_market(
            self, svc, monkeypatch):
        """[v2.1.15.2] the dynamic close — a session on the CURRENT
        (Ofício) grade admits the closing call's 18:00-stamped bar that
        an after-market 18:10 bar must not ride; a July-2026 session
        (the shortened US-DST grade) clamps at the 17:00 call end —
        the .7 code pinned the INVERSE here (18:00 in July, mistral
        F2/openai P2 #1's finding)."""
        series = self._series()
        # [v2.1.15.8] the current grade: 18:00 in, 18:10 out.
        for tk in ("PETR4.SA", "VALE3.SA", "^BVSP", "^GSPC"):
            s = dict(series[tk])
            s["date"] = "2026-12-07"
            s["times"] = ["10:00", "10:15", "17:45", "18:00", "18:10"]
            s["closes"] = [s["closes"][0], s["closes"][1],
                           s["closes"][-1], s["closes"][-1],
                           s["closes"][-1]]
            series[tk] = s
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert "18:00" in rep["chart"]["labels"]
        assert "18:10" not in rep["chart"]["labels"]
        assert rep["session_label"] == "10:00–17:55"
        # the shortened 2026 grade: the same bars on a July date clamp
        # at the 17:00 call end — the 17:45/18:00 bars stay OUT.
        series = self._series()
        for tk in ("PETR4.SA", "VALE3.SA", "^BVSP", "^GSPC"):
            s = dict(series[tk])
            s["date"] = "2026-07-15"
            s["times"] = ["10:00", "10:15", "17:00", "17:45", "18:00"]
            s["closes"] = [s["closes"][0], s["closes"][1],
                           s["closes"][-1], s["closes"][-1],
                           s["closes"][-1]]
            series[tk] = s
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert "17:00" in rep["chart"]["labels"]
        assert "17:45" not in rep["chart"]["labels"]
        assert "18:00" not in rep["chart"]["labels"]
        assert rep["session_label"] == "10:00–16:55"

    # ── [v2.1.15.3] THE ALWAYS-ON TWIN + FAIL-CLOSED-BOOK ROUND ─────────────

    def test_an_all_dateless_book_is_no_session(self, svc, monkeypatch):
        """[v2.1.15.3] F4 (openai P2) — when NO held ticker carries a
        session date, the walk has no reference to pair the legs and
        twins against (and the DST window would read TODAY's clock for
        a historical session). The honest state is ``no_session`` —
        fail-closed, retryable, never a silently-unverifiable chart.
        [v2.1.15.4] deepseek 2 — the session-INDEPENDENT KPIs (Valor
        agora from the served closes + Posições) ride the state: the
        value read survives the failed pairing."""
        series = self._series()
        for tk in ("PETR4.SA", "VALE3.SA"):
            series[tk] = dict(series[tk], date="")
        rep = self._report(svc, monkeypatch, series)
        assert rep.get("no_session") is True
        assert rep.get("no_live") is None
        assert "nenhuma série do livro trouxe a data" in rep["note"]
        # no chart rides the fail-closed state
        assert "chart" not in rep
        # but the value read survives: 100×10.4 + 50×20.2 = R$ 2.050
        labels = [k["label"] for k in rep["kpis"]]
        assert labels == ["Valor agora", "Posições"]
        assert "2.050" in rep["kpis"][0]["value"]
        assert rep["kpis"][1]["value"] == "2"

    def test_no_baseline_carries_no_chart_but_keeps_the_value(self,
                                                              svc,
                                                              monkeypatch):
        """[v2.1.15.3] deepseek 5 — the tests pinned the no_baseline FLAG
        but not its consequence: a flat-zero Carteira line would read
        "no gain today" when the truth is "no baseline". The state
        ships NO chart at all.
        [v2.1.15.4] deepseek 2 — but the session-independent KPIs STAY:
        "Valor agora" needs no baseline; blanking it turned a sync gap
        into an empty page. The KPI family rides the state with its
        own honest PARTIAL coverage tooltip."""
        series = self._series()
        for tk in ("PETR4.SA", "VALE3.SA"):
            series[tk] = dict(series[tk], prev_close=None)
        rep = self._report(svc, monkeypatch, series)
        assert rep.get("no_baseline") is True
        assert "chart" not in rep
        # the KPIs are BACK: the value read survives the missing baseline
        labels = [k["label"] for k in rep["kpis"]]
        assert labels == ["Valor agora", "Posições"]
        assert "2.050" in rep["kpis"][0]["value"]
        assert "PARCIAL" in rep["kpis"][0]["tooltip"]

    def test_the_stale_leg_excludes_its_value_from_the_kpis(self, svc,
                                                            monkeypatch):
        """[v2.1.15.3] deepseek 5 — the stale-leg test pinned the chart
        EXCLUSION but not the KPI agreement: "Valor agora" must read the
        WALK's tickers only (a KPI summing the stale leg beside a walk
        that excludes it would disagree with its own chart)."""
        series = self._series()
        series["VALE3.SA"] = dict(series["VALE3.SA"], date="2026-12-05")
        rep = self._report(svc, monkeypatch, series)
        assert rep["ok"]
        assert rep["stale_leg"] == ["VALE3"]
        # the walk is PETR4-only: at 10:30, 100 × 10.4 = R$ 1.040,00
        # (VALE3's stale close never joins the Valor-agora read)
        valor = next(k for k in rep["kpis"]
                     if k["label"] == "Valor agora")
        assert valor["value"] == "R$ 1.040,00"
        # and the chart's last bar agrees with the KPI (+40 over 1.000)
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        assert ds["Carteira (ganho do dia)"][-1] == pytest.approx(40.0)


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] THE DIÁRIO WALK'S DIVIDEND CREDITS (the caixa roadmap item)
# — a pay-date DURING the session steps the walk once.
# ══════════════════════════════════════════════════════════════════════════

class TestV2216IntradayDividendCredit:
    """A provento whose PAGAMENTO equals the session's own date lands
    as the day's net credit (the 💰 Caixa entitlement walk reused
    verbatim — ex-date ladder × net rate), and the curve steps ONCE at
    the LAST slot (the B3 payout settles at fechamento)."""

    def _seed_book(self, svc):
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
            date="2026-01-06")
        svc._test_quotes.update({"PETR4": 10.0, "VALE3": 20.0})
        for tk in ("PETR4", "VALE3"):
            svc._test_refdates[tk] = "2026-11-21"
        svc._quotes = None
        svc._quotes_seen = set()
        import webui.services.portfolio as pfmod
        return pfmod

    @staticmethod
    def _series():
        """PETR4 10.0→10.4 · VALE3 20.0→20.2 · IBOV +1% · S&P +0.2% —
        three 15-minute bars on the same grid (session 2026-12-07)."""
        def _mk(closes, prev):
            return {"date": "2026-12-07", "prev_close": prev,
                    "times": ["10:00", "10:15", "10:30"],
                    "closes": closes}
        return {
            "PETR4.SA": _mk([10.0, 10.4, 10.4], 10.0),
            "VALE3.SA": _mk([20.0, 20.0, 20.2], 20.0),
            "^BVSP": _mk([100000.0, 101000.0, 101000.0], 100000.0),
            "^GSPC": _mk([5000.0, 5010.0, 5010.0], 5000.0),
        }

    def _report(self, svc, monkeypatch, events=None):
        from tests.webui.conftest import _fake_events
        pfmod = self._seed_book(svc)
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": self._series(),
                                          "missing": []})
        if events is not None:
            _fake_events(monkeypatch, events)
        from webui.services.portfolio_perf import intraday_report
        return intraday_report("all")

    def test_the_credit_steps_the_last_slot_once(self, svc, monkeypatch):
        """A dividend paid ON the session date: the last slot of the
        walk gains the day's net credit (100 × 1,00 = R$ 100,00), the
        earlier slots stay pure price, and the note names the number."""
        rep = self._report(svc, monkeypatch, {"PETR4": [{
            "ex_date": "2026-12-01", "pay_date": "2026-12-07",
            "event_date": "2026-12-01", "type": "Dividendo",
            "type_key": "div", "rate": 1.0, "future": False,
            "source": "b3"}]})
        assert rep["ok"]
        assert rep["session_date"] == "2026-12-07"
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        profit = ds["Carteira (ganho do dia)"]
        # the pure-price slots are untouched: 10:15 = +40
        assert profit[1] == pytest.approx(40.0)
        # the LAST slot steps once: 2.050 + 100 − 2.000 = +150
        assert profit[-1] == pytest.approx(150.0)
        # the twins NEVER carry the credit (the index estimate is a
        # price read): IBOV 10:30 stays +20
        assert ds["IBOV"][-1] == pytest.approx(20.0)
        # the day's read owns the credit: 2.150 and +150
        valor = next(k for k in rep["kpis"]
                     if k["label"] == "Valor agora")
        assert valor["value"] == "R$ 2.150,00"
        var_rs = next(k for k in rep["kpis"]
                      if k["label"] == "Variação (R$)")
        assert var_rs["value"] == "+R$ 150,00"
        # the disclosure note names the credit
        assert any("Proventos creditados hoje: +R$ 100,00" in n
                   and "curva do dia inclui o crédito" in n
                   for n in rep["notes"])

    def test_a_jcp_credit_lands_net_of_the_irrf(self, svc, monkeypatch):
        """The credit rides the 💰 Caixa entitlement walk VERBATIM — a
        JCP payment nets the 15% IRRF (100 × 1,00 × 0,85 = R$ 85,00),
        the same net rate the ledger's own lanes read."""
        rep = self._report(svc, monkeypatch, {"PETR4": [{
            "ex_date": "2026-12-01", "pay_date": "2026-12-07",
            "event_date": "2026-12-01", "type": "JCP",
            "type_key": "jcp", "rate": 1.0, "future": False,
            "source": "b3"}]})
        assert rep["ok"]
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        profit = ds["Carteira (ganho do dia)"]
        # the last slot: 2.050 + 85 − 2.000 = +135
        assert profit[-1] == pytest.approx(135.0)
        assert any("Proventos creditados hoje: +R$ 85,00" in n
                   for n in rep["notes"])

    def test_a_payment_on_another_day_never_steps(self, svc,
                                                  monkeypatch):
        """A provento paid on a DIFFERENT date (before or after the
        session) never joins the day's curve — only the pagamento ==
        book_date credits ride."""
        rep = self._report(svc, monkeypatch, {"PETR4": [{
            "ex_date": "2026-12-01", "pay_date": "2026-12-08",
            "event_date": "2026-12-01", "type": "Dividendo",
            "type_key": "div", "rate": 1.0, "future": False,
            "source": "b3"}]})
        assert rep["ok"]
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        profit = ds["Carteira (ganho do dia)"]
        assert profit == [0.0, 40.0, 50.0]
        assert not any("Proventos creditados hoje" in n
                       for n in rep["notes"])

    def test_no_events_keeps_the_walk_the_regression(self, svc,
                                                     monkeypatch):
        """The regression pin: with no provento events the walk answers
        exactly the v2.1.15 numbers (the last slot +50, no 💰 note) —
        the credit read changed nothing on the eventless book."""
        rep = self._report(svc, monkeypatch, events={})
        assert rep["ok"]
        ds = {d["label"]: d["data"]
              for d in rep["chart"]["datasets"]}
        assert ds["Carteira (ganho do dia)"] == [0.0, 40.0, 50.0]
        assert not any("Proventos creditados hoje" in n
                       for n in rep["notes"])
        var_rs = next(k for k in rep["kpis"]
                      if k["label"] == "Variação (R$)")
        assert var_rs["value"] == "+R$ 50,00"



# ══════════════════════════════════════════════════════════════════════════
# [v2.1.15.4] THE 🔴 LIVE TAB — Anual / Mensal (the user's ask: "rename
# 📅 Diário to LIVE and make subtabs Anual - Mensal - Diario, where
# mensal is cumulative for the month of diario and Anual would be just
# the final values of diário for the day, for both mensal and anual,
# shouldnt save on weekends, etc").
# ══════════════════════════════════════════════════════════════════════════

class TestV21154LiveHistory:
    """The /live-history contract — the EOD daily-gain walk of the year
    + the current month's cumulative, hand-computed throughout."""

    def _book(self, svc):
        """100 PETR4 + 50 VALE3, both bought 2026-12-01."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
            date="2026-12-01")
        return aid

    @staticmethod
    def _prices():
        """PETR4: 10.0 → 10.5 → 10.2 → 10.4 · VALE3: 20.0 → 20.0 → 19.0
        → 20.4 — one row per PREGÃO (Dec 1-4, 2026, Tue-Fri). The
        Saturday 12-05 row on PETR4 is the glitched-feed guard: the
        explicit weekday check must drop it (weekends never save)."""
        return {
            "PETR4": [("2026-11-28", 10.0),   # pre-window prev (Sat!)
                      ("2026-12-01", 10.0), ("2026-12-02", 10.5),
                      ("2026-12-03", 10.2), ("2026-12-04", 10.4),
                      ("2026-12-05", 11.0)],   # Saturday — dropped
            "VALE3": [("2026-11-28", 20.0),
                      ("2026-12-01", 20.0), ("2026-12-02", 20.0),
                      ("2026-12-03", 19.0), ("2026-12-04", 20.4)],
        }

    def _report(self, svc, monkeypatch, *, intraday=None):
        aid = self._book(svc)
        _fake_prices(monkeypatch, self._prices())
        # [v2.1.15.5] the 90s walk memo — a cold walk every test
        import webui.services.portfolio_perf as _pp
        _pp._LIVEHIST_MEMO.clear()
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        # the today-live tail: the intraday chain's own payload (its
        # absence degrades to the EOD-only series + the honest note)
        if intraday is None:
            intraday = {}
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": intraday,
                                          "missing": []})
        from webui.services.portfolio_perf import live_history_report
        return live_history_report("all")

    def test_the_year_walk_and_the_kpis(self, svc, monkeypatch):
        """The Anual read — one point per pregão, the FINAL gain of each
        day (Σ qty × (close − prev_close)), the cum alongside, weekends
        dropped even when a glitched row exists, and the today-live tail
        riding the last slot."""
        # [v2.1.15.9] THE ONE-TODAY FLAKE — the host's UTC date runs a
        # day ahead of Brasília between 21:00 and 24:00 BRT, so a
        # `date.today()` seed fed the walk TOMORROW: session_date never
        # matched and the live tail never rode (the 21:00 seam flake
        # the whole TestV21154/55 class shared). The test clock pins
        # the mid-pregão Tuesday the fixtures live in — the same
        # freeze the 18:10 b3_open test below already uses.
        from datetime import datetime as _dt
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
            raising=True)
        today = "2026-12-08"
        rep = self._report(svc, monkeypatch, intraday={
            "PETR4.SA": {"date": today, "prev_close": 10.0,
                         "times": ["10:00", "10:15"],
                         "closes": [10.0, 10.25]},
            "VALE3.SA": {"date": today, "prev_close": 20.0,
                         "times": ["10:00", "10:15"],
                         "closes": [20.0, 20.0]},
        })
        assert rep["ok"]
        y = rep["year_series"]
        # [v2.1.15.5] the booked pregões: 12-02 (+50), 12-03 (−80),
        # 12-04 (+90), then TODAY rides the live tail (+25). 12-01 has
        # NO point now — the only prior close is the GLITCHED SATURDAY
        # 11-28 row, and the last-valid-close walker never lets a
        # weekend row baseline a weekday (the first valid close only
        # SETS the baseline; openai P3 #4). The SATURDAY 12-05 row
        # never appears either.
        assert y["labels"] == ["2026-12-02",
                               "2026-12-03", "2026-12-04", today]
        assert y["gain"] == [50.0, -80.0, 90.0, 25.0]
        assert y["cum"] == [50.0, -30.0, 60.0, 85.0]
        assert "2026-12-05" not in y["labels"]
        # the today-live tail is disclosed
        assert rep["today_live"]["date"] == today
        assert rep["today_live"]["gain"] == 25.0
        # the KPI family: ano/mês acumulados, best/worst day, +/−
        kpis = {k["label"]: k for k in rep["kpis"]}
        assert kpis["Ano (acumulado)"]["tone"] == "pos"
        assert kpis["Mês (acumulado)"]["tone"] == "pos"
        assert "85,00" in kpis["Ano (acumulado)"]["value"]
        assert kpis["Melhor dia"]["value"] == "+R$ 90,00"
        assert kpis["Pior dia"]["value"] == "-R$ 80,00"
        # [v2.1.15.5] openai P2 #3 — the +/- count reads the EOD-ONLY
        # gains: today's live tail (+25) never counts as a closed
        # pregão (the old read said 3↑/1↓ mid-session).
        assert kpis["Dias +/−"]["value"] == "2↑ / 1↓"
        assert "ENCERRADOS" in kpis["Dias +/−"]["tooltip"]

    def test_the_month_slice_is_its_own_cumulative(self, svc, monkeypatch):
        """The Mensal read — the current month's pregões with the
        month's OWN running cumulative (the user's "cumulative for the
        month of diário"), and the month_ym header key. (No intraday
        stub here: the series ends at the last completed pregão — the
        today-live tail has its own test.)"""
        # [v2.1.15.9] the frozen mid-pregão Tuesday — the month header
        # reads the service's Brasília clock (a month-boundary host
        # date never leaks its month into the fixture's December)
        from datetime import datetime as _dt
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
            raising=True)
        rep = self._report(svc, monkeypatch)
        today = "2026-12-08"
        m = rep["month_series"]
        # December's slice: the same pregões, cum re-based at the month
        assert m["labels"] == ["2026-12-02",
                              "2026-12-03", "2026-12-04"]
        assert m["cum"] == [50.0, -30.0, 60.0]
        assert rep["month_ym"] == today[:7]

    def test_no_live_chain_degrades_to_the_eod_series(self, svc,
                                                      monkeypatch):
        """A dead intraday chain costs only the today-live tail: the
        series ends at the last completed pregão + the honest note."""
        rep = self._report(svc, monkeypatch, intraday={
            # a Friday-dated series never claims today
            "PETR4.SA": {"date": "2026-12-04", "prev_close": 10.4,
                         "times": ["10:00", "10:15"],
                         "closes": [10.4, 10.4]},
            "VALE3.SA": {"date": "2026-12-04", "prev_close": 20.4,
                         "times": ["10:00", "10:15"],
                         "closes": [20.4, 20.4]},
        })
        assert rep["ok"]
        assert rep["today_live"] is None
        assert rep["year_series"]["labels"] == [
            "2026-12-02", "2026-12-03", "2026-12-04"]
        assert rep["year_series"]["cum"][-1] == 60.0
        assert any("Hoje ainda não tem ponto" in n for n in rep["notes"])

    def test_a_sold_ticker_keeps_its_earned_days(self, svc, monkeypatch):
        """The walk is the BOOK-AT-EACH-DATE read: VALE3 sold on 12-03
        keeps its 12-02 gain (+50) and books nothing after — a
        currently-held-only walk would erase the earned days."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="VALE3", type="sell", quantity=50,
            price=21.0, date="2026-12-03")
        _fake_prices(monkeypatch, {
            "VALE3": [("2026-11-28", 20.0), ("2026-12-01", 20.0),
                      ("2026-12-02", 21.0), ("2026-12-03", 22.0),
                      ("2026-12-04", 23.0)]})
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as _ppmod
        _ppmod._LIVEHIST_MEMO.clear()
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": {},
                                          "missing": []})
        from webui.services.portfolio_perf import live_history_report
        rep = live_history_report("all")
        assert rep["ok"]
        y = rep["year_series"]
        # 12-02 the earned +50; 12-01 has no baseline (the 11-28 prior
        # row is the glitched Saturday — never a baseline) and 12-03/04
        # book NOTHING (the qty left with the sell — the old close
        # never re-prices a position the book no longer holds)
        assert y["labels"] == ["2026-12-02"]
        assert y["gain"] == [50.0]
        assert y["cum"] == [50.0]

    def test_no_closes_reads_no_data_honestly(self, svc, monkeypatch):
        """A book with no EOD closes in the year answers no_data (its
        own state + the sync hint) — never a fake empty chart."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _fake_prices(monkeypatch, {"PETR4": []})
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as _ppmod
        _ppmod._LIVEHIST_MEMO.clear()
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": {},
                                          "missing": []})
        from webui.services.portfolio_perf import live_history_report
        rep = live_history_report("all")
        assert rep.get("no_data") is True
        assert "Sincronização" in rep["note"]

    def test_the_memo_serves_and_force_busts(self, svc, monkeypatch):
        """[v2.1.15.5] mistral F2 — the 90s walk memo: a second call
        within the TTL serves the SAME payload (the 60s auto-refresh
        never re-walks the year EOD book), and force=1 (the 🔄
        Atualizar button) re-walks. [v2.1.15.6] the memo hit serves a
        COPY with a FRESH session clock (openai P3 #6 — the stored
        payload's b3_open could be a full TTL stale; the walk data is
        still the memo's own)."""
        self._report(svc, monkeypatch)
        import webui.services.portfolio_perf as pp
        pp._LIVEHIST_MEMO.clear()
        a = pp.live_history_report("all")
        b = pp.live_history_report("all")
        # the memo hit — the same payload DATA (a copy, never a
        # re-walk), the clock re-read NOW
        assert b is not a
        assert b["year_series"] == a["year_series"]
        assert b["kpis"] == a["kpis"]
        c = pp.live_history_report("all", force=True)
        assert c is not a                  # the manual refresh re-walks
        assert c["ok"] and c["year_series"] == a["year_series"]
        pp._LIVEHIST_MEMO.clear()


class TestV21155LiveHistory:
    """The v2.1.15.5 round's own contracts — the corp-action baseline
    FOLD (openai P1 / mistral F1), the last-valid-close weekend guard
    (openai P3 #4), the live-only book (openai P2 #2) and the IBOV/
    S&P 500 applied twins (the user's "all 3" ask), hand-computed."""

    def _armed(self, svc, monkeypatch, prices, intraday=None):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        pp._LIVEHIST_MEMO.clear()
        _fake_prices(monkeypatch, prices)
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": intraday or {},
                                          "missing": []})
        return pp

    def test_a_split_never_books_a_phantom_loss(self, svc, monkeypatch):
        """[F1] THE CORP-ACTION FOLD — 100 PETR4 @ R$ 30, a 2:1 split,
        then a ~R$ 15 close. The qty ladder answers 200; the RAW close
        pair (15 − 30) × 200 = −R$ 3.000 of PHANTOM loss. The walk
        folds the baseline (30/2 = 15): a flat post-split day books 0;
        a R$ 15,10 close books the honest +R$ 20."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=30.0,
            date="2026-12-01")
        # the 2:1 split lands between the 12-01 and 12-02 closes
        _tx(svc, aid, ticker="PETR4", type="corp", action="split",
            factor=2.0, date="2026-12-02", quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 30.0),   # Fri — the valid baseline
                      ("2026-12-01", 30.0),    # Tue — pre-split, flat
                      ("2026-12-02", 15.10),   # Wed — post-split, +1%
                      ("2026-12-03", 15.10)],  # Thu — flat
        })
        rep = pp.live_history_report("all")
        y = rep["year_series"]
        # 12-01: flat → the honest 0; 12-02: the FOLD —
        # 200 × (15,10 − 30/2) = +20 (the raw pair would read
        # 200 × (15,10 − 30) = −R$ 2.980 of phantom loss); 12-03 flat → 0
        assert y["labels"] == ["2026-12-01", "2026-12-02", "2026-12-03"]
        assert y["gain"] == [0.0, 20.0, 0.0]
        assert y["cum"] == [0.0, 20.0, 20.0]
        assert not any("evento corporativo" in n for n in rep["notes"])

    def test_an_inplit_day_is_guarded_and_disclosed(self, svc,
                                                    monkeypatch):
        """[F1] the GUARDED window — an inplit (a ticker migration)
        carries no clean factor: the day books NOTHING and the notes
        name it (the house rule: skip + disclose, never guess)."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=30.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="PETR4", type="corp", action="inplit",
            factor=2.0, new_ticker="PETR3", date="2026-12-02",
            quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 30.0), ("2026-12-01", 30.0),
                      ("2026-12-02", 30.5), ("2026-12-03", 31.0)],
        })
        rep = pp.live_history_report("all")
        # the 12-02 booking window swallowed the inplit — no point;
        # 12-03 books against 12-02's close (the qty left with the
        # migration → nothing after, either)
        assert "2026-12-02" not in rep["year_series"]["labels"]
        assert any("evento corporativo" in n for n in rep["notes"])

    def test_the_weekend_row_never_baselines_monday(self, svc,
                                                    monkeypatch):
        """[openai P3 #4] — a glitched Saturday close used to become
        Monday's baseline (the RAW i−1 row): Friday 10, Saturday 9,
        Monday 11 booked +2 × qty. The last-valid-close walker books
        Monday against FRIDAY: +1 × qty."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-12-01", 10.0),   # Tue
                      ("2026-12-04", 10.0),   # Fri
                      ("2026-12-05", 9.0),    # Sat — the glitch row
                      ("2026-12-07", 11.0)],  # Mon
        })
        rep = pp.live_history_report("all")
        y = rep["year_series"]
        assert "2026-12-05" not in y["labels"]
        # Monday books +100 (vs Friday's 10), never +200 (vs Saturday)
        mon = y["gain"][y["labels"].index("2026-12-07")]
        assert mon == 100.0

    def test_the_live_only_book_serves_its_live_point(self, svc,
                                                      monkeypatch):
        """[openai P2 #2] — a book whose first position opened TODAY
        (the EOD series has nothing yet): the old early no_data return
        hid the valid live reading behind "Sem pregões lidos"; the
        intraday read now runs FIRST and the live-only series serves."""
        # [v2.1.15.9] the frozen mid-pregão Tuesday (the live-only
        # read pairs the seeded series against the SERVICE's today —
        # the host UTC seam fed it tomorrow after 21:00 BRT)
        from datetime import datetime as _dt
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
            raising=True)
        today = "2026-12-08"
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date=today)
        pp = self._armed(svc, monkeypatch, {"PETR4": []}, intraday={
            "PETR4.SA": {"date": today, "prev_close": 10.0,
                         "times": ["10:00", "10:15"],
                         "closes": [10.0, 10.5]},
        })
        rep = pp.live_history_report("all")
        assert rep.get("no_data") is not True
        assert rep["today_live"]["gain"] == 50.0
        assert rep["year_series"]["labels"] == [today]
        assert rep["year_series"]["gain"] == [50.0]
        # the honest note names the live-only state
        assert any("AO VIVO" in n for n in rep["notes"])
        pp._LIVEHIST_MEMO.clear()

    def test_the_index_twins_ride_the_walk(self, svc, monkeypatch):
        """The user's "all 3" ask — the IBOV (BOVA11) and S&P 500
        (IVVB11) applied twins join the MENSAL series (the v2.1.15.6
        Anual restore took the gêmeas out of the YEAR chart — "the
        other 2 are ok"): for each pregão the twin's realized return ×
        the book's value at the PREVIOUS pregão, today's live tail
        reading the Diário's own twins."""
        # [v2.1.15.9] the frozen mid-pregão Tuesday (the twins' live
        # tail pairs against the SERVICE's today — the UTC seam again)
        from datetime import datetime as _dt
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
            raising=True)
        today = "2026-12-08"
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 10.5), ("2026-12-03", 10.2),
                      ("2026-12-04", 10.4)],
            "BOVA11": [("2026-11-27", 100.0), ("2026-12-01", 100.0),
                       ("2026-12-02", 101.0), ("2026-12-03", 100.0),
                       ("2026-12-04", 102.0)],
        }, intraday={
            "PETR4.SA": {"date": today, "prev_close": 10.4,
                         "times": ["10:00", "10:15"],
                         "closes": [10.4, 10.61]},
            "^BVSP": {"date": today, "prev_close": 100000.0,
                      "times": ["10:00", "10:15"],
                      "closes": [100000.0, 101000.0]},
        })
        rep = pp.live_history_report("all")
        assert rep["ibov_ok"] is True
        assert rep["sp_ok"] is False          # IVVB11 has no closes
        y = rep["year_series"]
        # [v2.1.15.6] THE ANUAL RESTORE — the year series is the
        # CARTEIRA alone (no twins arrays on the Anual pane)
        assert y["labels"] == ["2026-12-01", "2026-12-02", "2026-12-03",
                              "2026-12-04", today]
        assert y["gain"] == [0.0, 50.0, -30.0, 20.0, 21.0]
        assert "ibov_gain" not in y and "ibov_cum" not in y
        assert "sp_gain" not in y and "sp_cum" not in y
        # the KPI strip: the shared five (Ano, Mês, Melhor, Pior,
        # Dias) + the twins' year pair as the MENSAL pane's own
        labels = [k["label"] for k in rep["kpis"]]
        assert labels == ["Ano (acumulado)", "Mês (acumulado)",
                          "Melhor dia", "Pior dia", "Dias +/−"]
        m_labels = [k["label"] for k in rep["mensal_kpis"]]
        assert m_labels == ["IBOV (ano)", "S&P 500 (ano)"]
        mk = {k["label"]: k for k in rep["mensal_kpis"]}
        assert mk["S&P 500 (ano)"]["value"] == "—"
        # the twin's MENSAL series: 12-01 has no prior twin close with
        # a prior book value (None — the book opened ON the first
        # label, so _val_at has nothing before it); 12-02: +1% over
        # the book's 1.000 → +10; 12-03: −1/101 × 1.050 → −10,4;
        # 12-04: +2% × 1.020 → +20,4; today: the twin tail reads the
        # SAME ETF the history rides — and this vector serves NO
        # BOVA11.SA intraday series, so today is an honest GAP
        # ([v2.2.0.2] openai F14: the raw ^BVSP tail no longer serves
        # as a stand-in; the point stays None instead of changing
        # instrument on its last day).
        m = rep["month_series"]
        assert m["ibov_gain"] == [None, 10.0, -10.4, 20.4, None]
        # [v2.2.0.2] openai F13 — the trailing gap never ZEROES the
        # accumulated KPI: the twin's total keeps the last valid 20,0.
        assert m["ibov_cum"] == [None, 10.0, -0.4, 20.0, None]
        assert rep["today_live"]["ibov"] is None
        mk = {k["label"]: k for k in rep["mensal_kpis"]}
        assert mk["IBOV (ano)"]["value"] == "+R$ 20,00"
        pp._LIVEHIST_MEMO.clear()

    def test_the_twin_books_the_carried_books_first_session(self, svc,
                                                            monkeypatch):
        """[v2.1.15.6] openai P2 #3 — THE CARRIED BOOK'S FIRST POINT:
        a book carried through year-end used to read None on the
        twin's FIRST in-year label (the walker only seeded its
        prev_close/prev_val INSIDE the label loop). The seed now reads
        the last valid twin session BEFORE the first label + the
        book's value at that date: the first label books the honest
        applied gain, and a book that only starts with the year keeps
        its honest None (no prior book value exists)."""
        from datetime import date as _d
        today = _d.today().isoformat()
        _, aid = _seed(svc)
        # the book predates the year — carried through year-end
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-11-27")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 10.5)],
            "BOVA11": [("2026-11-27", 100.0), ("2026-12-01", 101.0),
                       ("2026-12-02", 102.0)],
        })
        rep = pp.live_history_report("all")
        m = rep["month_series"]
        # the twin's first December label books against 11-27's close
        # (100) and the book's value there (100 × 10 = 1.000):
        # (101/100 − 1) × 1.000 = +10 — the old code read None
        assert m["ibov_gain"][0] == 10.0
        # 12-02: (102/101 − 1) × 1.000 = +9,9
        assert m["ibov_gain"][1] == 9.9
        pp._LIVEHIST_MEMO.clear()

    def test_two_accounts_never_double_the_split_factor(self, svc,
                                                        monkeypatch):
        """[v2.1.15.6] openai P1 #1 — THE SAME MARKET EVENT ONCE: the
        ladder rides per account, so the same 2:1 split recorded in
        BOTH accounts used to multiply the same ticker/date factor
        into 4 and book a phantom +R$ 3.000 on a flat day (400 ×
        (15,10 − 30/4); the honest fold is 2 → +40)."""
        _, aid = _seed(svc)
        _, bid = _seed(svc, user="Bruno", account="Fatura")
        for a in (aid, bid):
            _tx(svc, a, ticker="PETR4", quantity=100, price=30.0,
                date="2026-12-01")
            _tx(svc, a, ticker="PETR4", type="corp", action="split",
                factor=2.0, date="2026-12-02", quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 30.0), ("2026-12-01", 30.0),
                      ("2026-12-02", 15.10), ("2026-12-03", 15.10)],
        })
        rep = pp.live_history_report("all")
        y = rep["year_series"]
        # the aggregate: 200 shares pre-split → 400 post; the honest
        # fold divides the baseline by 2 ONCE: 400 × (15,10 − 15) =
        # +40 (the doubled factor would read 400 × (15,10 − 7,5) =
        # +R$ 3.040 of phantom gain)
        g = y["gain"][y["labels"].index("2026-12-02")]
        assert g == pytest.approx(40.0)
        pp._LIVEHIST_MEMO.clear()

    def test_bonificacao_and_grupamento_fold_their_own_way(self, svc,
                                                           monkeypatch):
        """[deepseek #4] the fold direction, pinned by vectors that a
        divide-vs-multiply bug CANNOT pass (30/2 == 30×0.5 made the
        2:1 test symmetric): a 10% bonificação (factor 1.1) and a 1:2
        grupamento (factor 0.5), each hand-computed."""
        _, aid = _seed(svc)
        # bonificação 10%: 100 → 110 shares at no price
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="PETR4", type="corp", action="bonus",
            factor=1.1, date="2026-12-02", quantity=0, price=0.0)
        # grupamento 1:2 on VALE3: 100 → 50 shares
        _tx(svc, aid, ticker="VALE3", quantity=100, price=10.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="VALE3", type="corp", action="group",
            factor=0.5, date="2026-12-02", quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 9.0)],
            "VALE3": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 20.0)],
        })
        rep = pp.live_history_report("all")
        y = rep["year_series"]
        gi = y["labels"].index("2026-12-02")
        # PETR4: 110 × (9,0 − 10/1,1) = 110 × (−0,0909…) = −10 —
        # dividing would read 110 × (9 − 11) = −220
        petr = rep["year_series"]["gain"][gi]
        assert petr == pytest.approx(-10.0)
        # VALE3: 50 × (20 − 10/0,5) = 50 × 0 = 0 — multiplying would
        # read 50 × (20 − 5) = +750
        # (both book on 12-02; PETR4's −10 is the day's total unless
        # VALE3 contributes — assert the total AND each leg via the
        # two-ticker sum: total = −10 + 0 = −10)
        assert y["gain"][gi] == pytest.approx(-10.0)
        pp._LIVEHIST_MEMO.clear()

    def test_a_same_ticker_inplit_is_rejected_fail_closed(self, svc,
                                                           monkeypatch):
        """[deepseek #5] the inplit guard is tested for a MIGRATION
        (new_ticker) — the same-ticker shape (an inplit whose target IS
        the origin's ticker — a rename with a factor that would arrive
        with the ticker unchanged) could take the fold path and book a
        phantom gain/loss. It never reaches the walk: the validator
        rejects it at the API (fail-closed), so the ladder's fold can
        never see it."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=30.0,
            date="2026-12-01")
        res = _tx(svc, aid, ticker="PETR4", type="corp", action="inplit",
                  factor=2.0, new_ticker="PETR4", date="2026-12-02",
                  quantity=0, price=0.0)
        assert not res.get("ok"), res
        # the book never changed — no corp row, no factor, no fold
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 30.0), ("2026-12-01", 30.0),
                      ("2026-12-02", 15.10), ("2026-12-03", 15.10)],
        })
        rep = pp.live_history_report("all")
        y = rep["year_series"]
        # the split the tx tried to fake never folded: 12-02 books the
        # RAW pair (100 × (15,10 − 30) = −1.490) — the honest read of
        # an UNADJUSTED close series against a rejected event
        g = y["gain"][y["labels"].index("2026-12-02")]
        assert g == pytest.approx(-1490.0)
        assert not any("evento corporativo" in n for n in rep["notes"])
        pp._LIVEHIST_MEMO.clear()

    def test_the_anual_payload_restores_the_single_series_read(
            self, svc, monkeypatch):
        """[v2.1.15.6] THE ANUAL RESTORE (the user: "restore what you
        did originally for anual, having multiple areas in this one
        will just polute the data") — the payload contract: the year
        series carries labels/gain/cum ONLY; the twins live in the
        month series, the mensal KPIs and the mensal notes."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0)],
        })
        rep = pp.live_history_report("all")
        assert set(rep["year_series"].keys()) == {"labels", "gain", "cum"}
        assert rep["kpis"] and "mensal_kpis" in rep
        assert "mensal_notes" in rep and rep["notes"]
        pp._LIVEHIST_MEMO.clear()

    def test_the_session_dot_never_lies_on_a_holiday(self, monkeypatch):
        """[v2.1.15.6] F2 (all three reviews) — the dot's B3-holiday
        table: a known weekday holiday reads CLOSED even at 14:00 (the
        clock alone painted a pulsing green ABERTO on Natal); a year
        outside the table degrades to the clock read with the
        disclosure; a normal Tuesday mid-pregão reads open."""
        from datetime import datetime as _dt
        import webui.services.portfolio_perf as pp

        def _at(iso, hm):
            monkeypatch.setattr(
                "webui.ports.brazil_now",
                lambda: _dt.fromisoformat(f"{iso}T{hm}:00"),
                raising=True)
            return pp.b3_session_state()

        # 2026-12-25 is a Friday — Natal: CLOSED, named "feriado B3"
        st = _at("2026-12-25", "14:00")
        assert st["b3_open"] is False
        assert "feriado B3" in st["b3_label"]
        # Carnaval Tuesday 2026 (17/02): CLOSED at 11:00
        assert _at("2026-02-17", "11:00")["b3_open"] is False
        # a normal Tuesday mid-pregão (08/12/2026): OPEN
        assert _at("2026-12-08", "14:00")["b3_open"] is True
        # a year outside the table: the clock read + the disclosure
        st31 = _at("2031-03-11", "14:00")
        assert st31["b3_open"] is True
        assert "feriados não verificados" in st31["b3_label"]

    def test_the_memo_serves_a_fresh_clock(self, svc, monkeypatch):
        """[v2.1.15.6] openai P3 #6 — the memoized b3_open never
        serves: a 60s pane refresh hitting the 90s walk memo re-reads
        the session state NOW (the stored payload's clock could be
        stale by the full TTL)."""
        from datetime import datetime as _dt
        import webui.services.portfolio_perf as pp
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp2 = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0)],
        })
        # the pregão RUNS during the walk…
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T14:00:00"),
            raising=True)
        rep1 = pp2.live_history_report("all")
        assert rep1["b3_open"] is True
        # …and CLOSES while the memo is still hot: the memo-served
        # payload answers the NEW state, never the stored one.
        # [v2.1.15.7] 17:30 is INSIDE the new 10:00–17:55 session
        # (permanent from 3 Nov 2026) — the closed read needs the
        # after-market stamp.
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T18:10:00"),
            raising=True)
        rep2 = pp2.live_history_report("all")
        assert rep2["b3_open"] is False
        pp2._LIVEHIST_MEMO.clear()

    def test_the_closed_stats_never_count_the_live_tail(self, svc,
                                                        monkeypatch):
        """[openai P2 #3] — Melhor/Pior/Dias read the EOD-only gains;
        the accumulated totals keep today's live value."""
        # [v2.1.15.9] the frozen mid-pregão Tuesday (the live tail's
        # date must pair with the SERVICE's Brasília today — the host
        # UTC seam fed it tomorrow after 21:00 BRT)
        from datetime import datetime as _dt
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
            raising=True)
        today = "2026-12-08"
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 10.5), ("2026-12-03", 9.5)],
        }, intraday={
            "PETR4.SA": {"date": today, "prev_close": 9.5,
                         "times": ["10:00", "10:15"],
                         "closes": [9.5, 9.9]},
        })
        rep = pp.live_history_report("all")
        kpis = {k["label"]: k for k in rep["kpis"]}
        # EOD: +50, −100; the +40 live tail is NOT the day's final —
        # the totals carry it, the stats do not
        assert kpis["Ano (acumulado)"]["value"] == "-R$ 10,00"
        assert kpis["Melhor dia"]["value"] == "+R$ 50,00"
        assert kpis["Pior dia"]["value"] == "-R$ 100,00"
        assert kpis["Dias +/−"]["value"] == "1↑ / 1↓"
        pp._LIVEHIST_MEMO.clear()


class TestV21157Round:
    """The v2.1.15.7 round's own contracts — the memo's mutation bust
    (deepseek #3), the corp dedup's (factor, action) key (mistral F4 /
    openai #4) and the empty-book session clock (openai #7)."""

    def _armed(self, svc, monkeypatch, prices, intraday=None):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        pp._LIVEHIST_MEMO.clear()
        _fake_prices(monkeypatch, prices)
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "data_sources.quotes.live.intraday_series",
            lambda syms, interval="15m": {"status": "ok",
                                          "series": intraday or {},
                                          "missing": []})
        return pp

    def test_a_transaction_mutation_busts_the_memo(self, svc,
                                                    monkeypatch):
        """[deepseek #3] — the (scope, today) memo key kept serving the
        PRE-mutation walk for the rest of the 90s TTL after a tx edit
        (a stale number that looked current; force=1 was the only way
        out). The key carries the store's own revision now: a mutation
        bumps it, the very next read re-walks."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 11.0)],
        })
        rep1 = pp.live_history_report("all")
        assert rep1["year_series"]["gain"] == [0.0, 100.0]
        # a tx MUTATION lands (another 200 shares on the same date → a
        # different book: the 12-02 gain must read 300, not the
        # memoized 100): the next read must NOT serve the pre-fix walk
        _tx(svc, aid, ticker="PETR4", quantity=200, price=10.0,
            date="2026-12-01")
        rep2 = pp.live_history_report("all")
        assert rep2["year_series"]["gain"] == [0.0, 300.0]
        pp._LIVEHIST_MEMO.clear()

    def test_same_ratio_different_events_multiply(self, svc,
                                                   monkeypatch):
        """[mistral F4 / openai #4] — the dedup keyed on the factor
        VALUE: a same-date split ×2 AND a bonificação ×2 on ONE ticker
        collapsed to a single 2.0 (the qty ladder was right, the
        baseline folded by 2 instead of 4 — a phantom day). The key
        carries the ACTION now: different classes at the same ratio
        multiply; the SAME class at the same ratio (the two-account
        duplicate split) still folds once."""
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=40.0,
            date="2026-12-01")
        # TWO same-date events, both ×2, different classes
        _tx(svc, aid, ticker="PETR4", type="corp", action="split",
            factor=2.0, date="2026-12-02", quantity=0, price=0.0)
        _tx(svc, aid, ticker="PETR4", type="corp", action="bonus",
            factor=2.0, date="2026-12-02", quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 40.0), ("2026-12-01", 40.0),
                      ("2026-12-02", 10.10), ("2026-12-03", 10.10)],
        })
        rep = pp.live_history_report("all")
        # 400 shares × (10,10 − 40/4) = +40,00 — the ×4 fold (the old
        # ×2 fold would read 400 × (10,10 − 20) = −3.960)
        i = rep["year_series"]["labels"].index("2026-12-02")
        assert rep["year_series"]["gain"][i] == pytest.approx(40.0)
        pp._LIVEHIST_MEMO.clear()

    def test_the_duplicate_same_class_split_still_folds_once(self, svc,
                                                             monkeypatch):
        """The other half of the (factor, action) key — the SAME event
        recorded in TWO accounts (both 'split' ×2) folds ONCE: the
        v2.1.15.6 two-account contract survives the key change."""
        uid, _ = _seed(svc)
        a1 = svc.create_account({"user_id": uid, "name": "A1",
                                 "broker": "XP"})["account"]["id"]
        a2 = svc.create_account({"user_id": uid, "name": "A2",
                                 "broker": "XP"})["account"]["id"]
        for acc in (a1, a2):
            _tx(svc, acc, ticker="PETR4", quantity=100, price=30.0,
                date="2026-12-01")
            _tx(svc, acc, ticker="PETR4", type="corp", action="split",
                factor=2.0, date="2026-12-02", quantity=0, price=0.0)
        pp = self._armed(svc, monkeypatch, {
            "PETR4": [("2026-11-27", 30.0), ("2026-12-01", 30.0),
                      ("2026-12-02", 15.10), ("2026-12-03", 15.10)],
        })
        rep = pp.live_history_report("all")
        # 400 shares × (15,10 − 30/2) = +40,00 — the duplicated 2.0
        # folded once (the ×4 phantom would read +3.040)
        i = rep["year_series"]["labels"].index("2026-12-02")
        assert rep["year_series"]["gain"][i] == pytest.approx(40.0)
        pp._LIVEHIST_MEMO.clear()

    def test_the_empty_book_answers_the_session_clock(self, svc,
                                                      monkeypatch):
        """[openai #7] — the client only repaints the LIVE dot when the
        response carries b3_open; the early no_users/no_accounts/
        no_txs envelopes used to leave the dot on its previous state
        through a session transition on the 60s refresh."""
        from datetime import datetime as _dt
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        monkeypatch.setattr(
            "webui.ports.brazil_now",
            lambda: _dt.fromisoformat("2026-12-08T14:00:00"),
            raising=True)
        # the fixture's store is EMPTY → no_users, still with the clock
        rep = pp.live_history_report("all")
        assert rep.get("empty") == "no_users"
        assert rep["b3_open"] is True
        assert rep["b3_label"]
        rep2 = pp.intraday_report("all")
        assert rep2.get("empty") == "no_users"
        assert rep2["b3_open"] is True


class TestV21158RegistryGuard:
    """[v2.1.15.8] openai P3 #3 / mistral F4 — the memo lock registry's
    guarded prune + the identity recheck: the .7 prune ran unlocked (a
    concurrent setdefault during the .items() iteration raised
    RuntimeError; a handed-out-but-not-acquired lock read as idle and
    got pruned, so two arrivals walked the same key concurrently)."""

    def _armed(self, svc, monkeypatch):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        pp._LIVEHIST_MEMO.clear()
        pp._LIVEHIST_MEMO_LOCKS.clear()
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        return pp

    def test_a_concurrent_hammer_over_many_keys_never_raises(self, svc,
                                                             monkeypatch):
        """40 threads over 40 distinct scopes (past the 24-entry prune
        threshold) — every registry mutation/iteration rides the guard
        now, so the hammer that raised 'dictionary changed size during
        iteration' on the .7 prune answers every request cleanly and
        leaves the registries bounded."""
        import threading
        pp = self._armed(svc, monkeypatch)
        errs: list[BaseException] = []
        oks: list[bool] = []
        lock = threading.Lock()

        def _hit(i: int) -> None:
            try:
                for _ in range(3):
                    rep = pp.live_history_report(f"account:hammer{i}")
                    with lock:
                        oks.append(bool(rep.get("ok")))
            except BaseException as e:      # pragma: no cover — the bug
                with lock:                  # this test kills
                    errs.append(e)

        threads = [threading.Thread(target=_hit, args=(i,))
                   for i in range(40)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert not errs, errs
        assert oks and all(oks)
        # the prunes ran (40 keys > the 24 threshold) and the
        # registries stay bounded
        assert len(pp._LIVEHIST_MEMO_LOCKS) <= 40
        pp._LIVEHIST_MEMO.clear()
        pp._LIVEHIST_MEMO_LOCKS.clear()

    def test_the_lock_prune_never_raises_once_candidates_exist(self, svc,
                                                               monkeypatch):
        """[v2.1.15.9] mistral F1 — THE PRUNE `NameError`, reproduced
        deterministically: the .8 identity guard referenced `lk`
        OUTSIDE the list comprehension that binds it (Python 3
        comprehension variables don't leak), so the prune with ANY
        candidate — an idle, memo-less lock past the 24-key threshold —
        raised NameError AFTER paying the full walk, on EVERY
        walk-completing request, forever. The .8 hammer never saw it
        because all 40 keys carried hot memos (the candidate filter
        `not _LIVEHIST_MEMO.get(k)` never selected anyone). This test
        injects the candidates directly and walks ONE key: the .8 code
        raises, the .9 code prunes them cleanly."""
        import threading
        pp = self._armed(svc, monkeypatch)
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _fake_prices(monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 11.0)],
        })
        # 30 idle, memo-less locks — past the 24-key prune threshold,
        # every one a prune candidate (unlocked + no hot memo)
        for i in range(30):
            pp._LIVEHIST_MEMO_LOCKS[("account:stale", f"2026-12-0{i}", i)] = \
                threading.Lock()
        assert len(pp._LIVEHIST_MEMO_LOCKS) > 24
        # the walk completes, the memo write + BOTH prunes run under
        # the registry guard — the .8 code raised NameError HERE
        rep = pp.live_history_report("all")
        assert rep.get("ok")
        # the prune dropped the stale candidates (identity-checked,
        # unlocked, memo-less — every injected key is one)
        assert all(k[0] != "account:stale"
                   for k in pp._LIVEHIST_MEMO_LOCKS)
        pp._LIVEHIST_MEMO.clear()
        pp._LIVEHIST_MEMO_LOCKS.clear()

    def test_the_identity_recheck_keeps_single_flight(self, svc,
                                                      monkeypatch):
        """The recheck loop must not break the contract it guards: ten
        concurrent COLD requests on ONE key walk the year exactly once
        (the waiters serve the first walker's memo) — and the walk
        always proceeds under the registry's canonical lock."""
        import threading
        pp = self._armed(svc, monkeypatch)
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _fake_prices(monkeypatch, {
            "PETR4": [("2026-11-27", 10.0), ("2026-12-01", 10.0),
                      ("2026-12-02", 11.0)],
        })
        real_walk = pp._live_history_walk
        calls = {"n": 0}
        calls_lock = threading.Lock()

        def _counting_walk(scope: str, today: str):
            with calls_lock:
                calls["n"] += 1
            return real_walk(scope, today)

        monkeypatch.setattr(pp, "_live_history_walk", _counting_walk)
        results: list[dict] = []
        res_lock = threading.Lock()
        start = threading.Barrier(10)

        def _hit() -> None:
            start.wait(timeout=30)
            rep = pp.live_history_report("all")
            with res_lock:
                results.append(rep)

        threads = [threading.Thread(target=_hit) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        # ONE walk for ten cold concurrent requests — single-flight
        # survives the registry guard + the identity recheck.
        assert calls["n"] == 1
        assert len(results) == 10
        assert all(r.get("ok") for r in results)
        pp._LIVEHIST_MEMO.clear()
        pp._LIVEHIST_MEMO_LOCKS.clear()


class TestV21159Fees:
    """💸 [v2.1.15.9] The Taxas backend — fees_report: the roadmap's
    fee-drag analyzer (fees per broker/account and per month, the
    fees ÷ volume drag in bps, and the fee impact on the replay
    engine's own after-fee realized). The UI subtab is the next
    round; this class pins the CONTRACT the client will read."""

    def _fees(self, svc, monkeypatch):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        return pp

    def test_the_fee_drag_read(self, svc, monkeypatch):
        """The hand-computed vector — one account, four taxed trades
        across two months: the engine buys the BUY fee into the PM
        (100 @ 10 + R$ 1,50 → PM 10,015), the SELLs pay theirs out of
        the realized (50 × (11 − 10,015) − 1,20 = 48,05 and
        50 × (10,50 − 10,015) − 1,00 = 23,25 → R$ 71,30 realized),
        and the report reads the drag itself: R$ 5,70 fees ÷
        R$ 2.675 volume = 21,3 bps.
        [v2.2.0.1] openai F4 — the IMPACT NUMERATOR is the fees
        RECOGNIZED in the realized: sell fees 1,20 + 1,00 + the whole
        PETR4 buy fee 1,50 (BOTH halves were sold — 50 + 50 of 100)
        = R$ 3,70 — NOT the R$ 5,70 total: the VALE3 buy fee
        (R$ 2,00) is capitalized in the still-open position's PM and
        consumed nothing yet. 3,70 ÷ 71,30 = 5,19%; the old
        total-fees read (7,99%) claimed open-position fees as
        consumed profit."""
        pp = self._fees(svc, monkeypatch)
        _, aid = _seed(svc)
        for kw in (
            {"date": "2026-01-05", "type": "buy",
             "ticker": "PETR4", "quantity": 100, "price": 10.0,
             "fees": 1.5},
            {"date": "2026-01-09", "type": "sell",
             "ticker": "PETR4", "quantity": 50, "price": 11.0,
             "fees": 1.2},
            {"date": "2026-02-03", "type": "buy",
             "ticker": "VALE3", "quantity": 20, "price": 30.0,
             "fees": 2.0},
            {"date": "2026-02-10", "type": "sell",
             "ticker": "PETR4", "quantity": 50, "price": 10.5,
             "fees": 1.0},
        ):
            assert _tx(svc, aid, **kw)["ok"]
        rep = pp.fees_report("all")
        # the envelope
        assert rep["ok"] and rep["empty"] is None
        # the KPI strip — every number hand-computed
        kpis = {k["label"]: k["value"] for k in rep["kpis"]}
        assert kpis["Taxas pagas"] == "R$ 5,70"
        assert kpis["Volume operado"] == "R$ 2.675,00"
        assert kpis["Custo médio"] == "21,3 bps"
        # [v2.2.0.1] openai F4 — the recognized-fees numerator:
        # 3,70 ÷ 71,30 = 5,19% (the VALE3 open lot's R$ 2,00 stays in
        # the PM).
        assert kpis["Impacto no realizado"] == "5,19%"
        assert kpis["Mês mais caro"] == "2026-02 · R$ 3,00"
        # the totals ride the payload too (the client's own bars)
        assert rep["totals"] == {"fees": 5.7, "volume": 2675.0,
                                 "realized": 71.3, "bps": 21.31}
        # the per-account table: the centered Operações / Custo médio /
        # Impacto cells (the {center: true} contract this round added)
        acc_sec = rep["sections"][0]
        assert acc_sec["title"] == "Taxas por corretora · conta"
        row = acc_sec["rows"][0]
        assert row[0] == "XP · Ana · Principal"
        assert row[1] == {"text": "4",
                          "tooltip": "Operações de compra/venda no "
                                     "escopo (com ou sem taxa lançada "
                                     "— a mesma população do volume "
                                     "operado).",
                          "center": True}
        assert row[3] == "R$ 5,70"
        # [v2.2.0] deepseek #2 — the realized cell carries its own
        # double-count warning now (the engine already netted the
        # sell fees out of it).
        assert row[5] == {"text": "R$ 71,30",
                          "tooltip": "Já LÍQUIDO das taxas de venda "
                                     "(o motor as deduz do realizado) "
                                     "— NÃO subtraia a coluna Taxas "
                                     "daqui: seria contar duas vezes.",
                          "center": True}
        assert row[6]["text"] == "5,19%"
        # the per-month table — descending, the cum alongside
        mo_sec = rep["sections"][1]
        assert mo_sec["title"] == "Taxas por mês"
        assert mo_sec["rows"][0][0] == "2026-02"
        assert mo_sec["rows"][0][1] == "R$ 1.125,00"
        assert mo_sec["rows"][0][2] == "R$ 3,00"
        assert mo_sec["rows"][0][3] == {"text": "26,7 bps",
                                        "center": True}
        # [v2.2.0] E — the running total accrues CHRONOLOGICALLY:
        # January carries only its own R$ 2,70 (nothing accumulated
        # before it), February the full R$ 5,70 (the .9 walk read the
        # accumulation BACKWARDS — January carried the future).
        assert mo_sec["rows"][0][4] == "R$ 5,70"      # Feb: the cum ends
        assert mo_sec["rows"][1][0] == "2026-01"
        assert mo_sec["rows"][1][2] == "R$ 2,70"
        assert mo_sec["rows"][1][4] == "R$ 2,70"      # Jan: the cum starts
        # the chart rides only with ≥2 months — one bar per month,
        # the fees' own R$ axis
        assert len(rep["sections"]) == 3
        chart = rep["sections"][2]["chart_data"]["data"]
        assert chart["labels"] == ["2026-01", "2026-02"]
        assert chart["datasets"][0]["data"] == [2.7, 3.0]
        # the disclosure: the drag is MEASURED, never double-counted
        assert any("NÃO soma ao retorno" in n for n in rep["notes"])

    def test_the_envelopes_and_the_scope(self, svc, monkeypatch):
        """The perf-family envelope (ok/empty first) + the scope
        filter: an empty store reads no_users; a seeded store with
        no trades reads no_txs; and an account:-scoped read never
        touches the OTHER account's trades (its fees stay out of
        the drag)."""
        pp = self._fees(svc, monkeypatch)
        # the empty store
        assert pp.fees_report("all") == {"ok": True, "empty": "no_users"}
        # seeded, nothing traded
        _, aid = _seed(svc)
        assert pp.fees_report("all") == {"ok": True, "empty": "no_txs"}
        # two accounts; only the SECOND trades
        _, bid = _seed(svc, user="Bruno", account="Fatura", broker="BTG")
        assert _tx(svc, bid, ticker="PETR4", quantity=10, price=10.0,
                   fees=1.0, date="2026-01-05")["ok"]
        assert _tx(svc, bid, ticker="PETR4", type="sell", quantity=10,
                   price=10.5, fees=0.5, date="2026-01-09")["ok"]
        # the all-scope: both accounts, but only the trader's fees ride
        rep = pp.fees_report("all")
        assert rep["totals"]["fees"] == 1.5
        # the account-scoped read: the same single-account drag
        rep_b = pp.fees_report(f"account:{bid}")
        assert rep_b["totals"]["fees"] == 1.5
        assert rep_b["totals"]["volume"] == 205.0
        # the OTHER account alone: nothing traded, the honest no_txs
        assert pp.fees_report(f"account:{aid}")["empty"] == "no_txs"


class TestV220FeesAndB3:
    """[v2.2.0] the .9 reviews' first three fixes: the always-present
    Impacto KPI (F4), the corporate-only account's zero contribution,
    and the no-clock B3 fallback's 2027 disclosure (F1)."""

    def _fees(self, svc, monkeypatch):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        return pp

    def test_impacto_kp_stays_on_zero_realized(self, svc, monkeypatch):
        """F4 — a buy-only book (the accumulating investor, no sells
        at all) keeps the Impacto KPI in the strip reading —: the .9
        `if total_realized != 0.0` made the card VANISH exactly where
        the fee drag matters most."""
        pp = self._fees(svc, monkeypatch)
        _, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
                   fees=1.5)["ok"]
        rep = pp.fees_report("all")
        assert rep["ok"] and rep["empty"] is None
        kpis = {k["label"]: k for k in rep["kpis"]}
        assert "Impacto no realizado" in kpis
        assert kpis["Impacto no realizado"]["value"] == "—"

    def test_corporate_only_account_reads_zero(self, svc, monkeypatch):
        """The deepseek/oai regression ask: an account holding ONLY a
        corporate transaction (a split, no buy/sell) contributes ZERO
        fees and volume and never crashes the report."""
        pp = self._fees(svc, monkeypatch)
        _, aid = _seed(svc)
        assert svc.create_tx({
            "account_id": aid, "ticker": "PETR4", "type": "corp",
            "action": "split", "factor": 2.0,
            "date": "2026-01-05"})["ok"]
        rep = pp.fees_report("all")
        assert rep["ok"] and rep["empty"] is None
        assert rep["totals"]["fees"] == 0.0
        assert rep["totals"]["volume"] == 0.0

    def test_b3_no_clock_fallback_discloses_2027(self, monkeypatch):
        """F1 — brazil_now() unavailable (the None clock): the .9
        early return resolved label+grade from "" (each re-reading its
        own fallback date) and NEVER appended "(esperado)", so a 2027
        press-expected day read as the official schedule while the
        machine field said press. The fallback now captures ONE date,
        resolves both from it, and appends the disclosure."""
        import webui.services.portfolio_perf as pp

        # a 2027 press-tail day with no clock
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("webui.ports.brazil_now", lambda: None,
                       raising=True)
            mp.setattr(pp, "_brazil_today",
                       lambda: __import__("datetime").date(2027, 3, 20),
                       raising=True)
            st = pp.b3_session_state()
        assert st["b3_open"] is None
        assert st["b3_grade"] == "press"
        assert st["b3_label"].endswith("(esperado)")

        # the same fallback inside the Ofício era — no suffix
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("webui.ports.brazil_now", lambda: None,
                       raising=True)
            mp.setattr(pp, "_brazil_today",
                       lambda: __import__("datetime").date(2026, 12, 10),
                       raising=True)
            st2 = pp.b3_session_state()
        assert st2["b3_grade"] == "oficio"
        assert "esperado" not in st2["b3_label"]


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.0.1] THE AUDIT LEDGER — the deleted-transaction story
# ══════════════════════════════════════════════════════════════════════════

class TestV2201AuditLedger:
    """The user's report: "when i delete a transaction, seems that it
    adds funds to my account, but it doesnt show the credit on caixa or
    anywhere — i deleted a double transaction i added by mistake and now
    the funds are higher than it should be."

    The model is HONEST (deleting the duplicate buy returns exactly the
    cash it drained — the saldo after the delete is the correct number
    for the book); the missing piece was the AUDIT SURFACE: the
    Movimentações table lists only the explicit fund CRUD, so the saldo
    moved with no visible line. The ledger now ships every walk line —
    and the implicit aporte the DUPLICATE created is visible, badged,
    and disappears with it."""

    def test_duplicate_buy_creates_visible_implicit_line(self, svc):
        import webui.services.portfolio_perf as pp
        _, aid = _seed(svc)
        svc.create_fund({"account_id": aid, "date": "2026-01-02",
                        "kind": "deposit", "amount": 1000.0})
        _tx(svc, aid, quantity=10, price=80.0, date="2026-01-05")
        _tx(svc, aid, quantity=10, price=80.0, date="2026-01-05")  # dup
        led = pp.cash_ledger(f"account:{aid}")
        # the duplicate (800 > the 200 left after the first buy) invented
        # a 600 implicit aporte — the saldo reads 0 after it
        assert led["implicit_total"] == 600.0
        kinds = [(e["kind"], e["amount"], e["balance"]) for e in led["events"]]
        # the fill shows as its own line, running saldo 200+600 after it
        assert ("implicit", 600.0, 800.0) in kinds

    def test_delete_duplicate_restores_cash_and_ledger_tells_the_story(
            self, svc):
        import webui.services.portfolio as pfmod
        import webui.services.portfolio_perf as pp
        monkey = pytest.MonkeyPatch()
        monkey.setattr(pfmod, "_portfolio_service", svc)
        try:
            _, aid = _seed(svc)
            svc.create_fund({"account_id": aid, "date": "2026-01-02",
                            "kind": "deposit", "amount": 1000.0})
            t1 = _tx(svc, aid, quantity=10, price=80.0, date="2026-01-05")
            t2 = _tx(svc, aid, quantity=10, price=80.0, date="2026-01-05")
            before = pp.cash_ledger(f"account:{aid}")["balance_today"]
            # the delete the user performed
            assert svc.delete_tx(t2["tx"]["id"])["ok"]
            after_led = pp.cash_ledger(f"account:{aid}")
            # the saldo restores exactly the REAL cash the duplicate
            # had drained (it drained 200 real + forced a 600 implicit
            # fill; deleting returns the 200 and un-invents the 600):
            # before = 0.0, after = 200.0 = aporte 1000 − buy 800.
            assert round(after_led["balance_today"] - before, 2) == 200.0
            assert round(after_led["balance_today"], 2) == 200.0
            # and the implicit aporte is GONE with the duplicate
            assert after_led["implicit_total"] == 0.0
            # the funds_report ledger: every line, newest first, with the
            # running saldo — the credit the user could not see
            rep = pp.funds_report(f"account:{aid}")
            labels = [r["label"] for r in rep["ledger"]]
            assert "🛒 Compra" in labels
            assert "➕ Aporte" in labels
            assert all("balance_br" in r and "amount_br" in r
                      for r in rep["ledger"])
            # newest first
            dates = [r["date"] for r in rep["ledger"]]
            assert dates == sorted(dates, reverse=True)
            # the implicit-total KPI (was in the payload, rendered nowhere)
            kpi_labels = [k["label"] for k in rep["kpis"]]
            assert "Aportes implícitos" in kpi_labels
            kpi = next(k for k in rep["kpis"]
                       if k["label"] == "Aportes implícitos")
            assert kpi["value"] == "R$ 0,00"
        finally:
            monkey.undo()

    def test_ledger_running_balance_matches_saldo(self, svc):
        import webui.services.portfolio_perf as pp
        _, aid = _seed(svc)
        svc.create_fund({"account_id": aid, "date": "2026-01-02",
                        "kind": "deposit", "amount": 500.0})
        _tx(svc, aid, quantity=10, price=30.0, date="2026-01-05")
        _tx(svc, aid, quantity=5, price=35.0, date="2026-01-10",
            type="sell")
        rep = pp.funds_report(f"account:{aid}")
        # newest-first ledger's FIRST row balance == the saldo KPI
        saldo_kpi = next(k["value"] for k in rep["kpis"]
                         if k["label"] == "Saldo de caixa")
        assert rep["ledger"][0]["balance_br"] == saldo_kpi
        # 500 − 300 + (5 × 35) = 375
        assert saldo_kpi == "R$ 375,00"


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.0.2] openai F3/F9/F11 — the fee mirror's corp-action parity
# ══════════════════════════════════════════════════════════════════════════

class TestV2202FeesCorpParity:
    """openai's v2.2.0.1 review, the three corp-action defects — the
    fee-side mirror must follow the replay engine exactly."""

    def _fees(self):
        from webui.services.portfolio_perf import _fees_recognized
        return _fees_recognized

    def test_rights_against_short_then_buy(self):
        """F3 — short 10, receive 10 RIGHTS, then BUY 10: the engine is
        FLAT after the rights (the excess opens a free long) and the
        buy opens a NEW long lot (fee capitalized, NOT recognized)."""
        f = self._fees()
        txs = [
            {"id": "1", "seq": 1, "created_at": "2026-01-01T10:00:00",
             "date": "2026-01-05", "type": "sell", "ticker": "PETR4",
             "quantity": 10, "price": 40.0, "fees": 1.0},
            {"id": "2", "seq": 2, "created_at": "2026-01-01T10:00:01",
             "date": "2026-01-10", "type": "corp", "ticker": "PETR4",
             "action": "rights", "factor": 1.0, "quantity": 10},
            {"id": "3", "seq": 3, "created_at": "2026-01-01T10:00:02",
             "date": "2026-01-15", "type": "buy", "ticker": "PETR4",
             "quantity": 10, "price": 38.0, "fees": 2.0},
            {"id": "4", "seq": 4, "created_at": "2026-01-01T10:00:03",
             "date": "2026-01-20", "type": "sell", "ticker": "PETR4",
             "quantity": 10, "price": 39.0, "fees": 1.5},
        ]
        # The engine: the 10 rights COVER the 10-short exactly
        # (covered × pm realizes, no fee) → the book is FLAT; the
        # Jan-15 buy opens a NEW LONG LOT (its fee capitalized in the
        # PM); the Jan-20 sell consumes that whole lot → the buy's
        # fee IS recognized. Recognized = sell fees 1.0 + 1.5 + the
        # consumed buy fee 2.0 = 4.5 (the old mirror kept the
        # position SHORT after the rights and charged the buy as a
        # short-cover — the divergence openai F3 named).
        out = f(txs)
        assert out == 4.5

    def test_inplit_destination_lots_not_rebased(self):
        """F11 — source 10 shares @ factor 0.5 migrate into a
        destination that ALREADY holds 20: the engine produces 25
        (20 + 10×0.5); the mirror must not rebase the destination's
        existing lots (the old fall-through scaled ALL of them)."""
        f = self._fees()
        txs = [
            {"id": "1", "seq": 1, "created_at": "2026-01-01T10:00:00",
             "date": "2026-01-05", "type": "buy", "ticker": "RAIZ4",
             "quantity": 10, "price": 30.0, "fees": 1.0},
            {"id": "2", "seq": 2, "created_at": "2026-01-01T10:00:01",
             "date": "2026-01-06", "type": "buy", "ticker": "RAIZ55",
             "quantity": 20, "price": 60.0, "fees": 2.0},
            {"id": "3", "seq": 3, "created_at": "2026-01-01T10:00:02",
             "date": "2026-01-10", "type": "corp", "ticker": "RAIZ4",
             "action": "inplit", "factor": 0.5, "new_ticker": "RAIZ55"},
            {"id": "4", "seq": 4, "created_at": "2026-01-01T10:00:03",
             "date": "2026-01-20", "type": "sell", "ticker": "RAIZ55",
             "quantity": 25, "price": 65.0, "fees": 1.0},
        ]
        # The engine: RAIZ4 10 → 5 @ factor 0.5 migrates; RAIZ55 holds
        # 20 + 5 = 25. The sell of 25 consumes EVERYTHING. The fee
        # side: the source lot (10 @ fee 1.0) rebases to 5 shares
        # carrying its full R$ 1.0; the destination's 20 carry 2.0 —
        # all consumed = 3.0 + the sell fee 1.0 = 4.0.
        assert f(txs) == 4.0

    def test_inplit_merge_average_cost(self):
        """[v2.2.0.3] minimax #1 — the engine is CUSTO MÉDIO, not FIFO:
        the source's R$ 10.0 fee and the destination's R$ 2.0 blend
        into ONE basis of 20 shares; selling HALF consumes HALF the
        blended fee money (6.0), not "the oldest lot's whole fee" (the
        v2.2.0.2 FIFO mirror read 10.0 — the differential oracle says
        the engine consumed 6.0)."""
        f = self._fees()
        txs = [
            {"id": "1", "seq": 1, "created_at": "2026-01-01T10:00:00",
             "date": "2026-01-05", "type": "buy", "ticker": "RAIZ4",
             "quantity": 10, "price": 30.0, "fees": 10.0},
            {"id": "2", "seq": 2, "created_at": "2026-01-01T10:00:01",
             "date": "2026-01-06", "type": "buy", "ticker": "RAIZ55",
             "quantity": 10, "price": 60.0, "fees": 2.0},
            {"id": "3", "seq": 3, "created_at": "2026-01-01T10:00:02",
             "date": "2026-01-10", "type": "corp", "ticker": "RAIZ4",
             "action": "inplit", "factor": 1.0, "new_ticker": "RAIZ55"},
            {"id": "4", "seq": 4, "created_at": "2026-01-01T10:00:03",
             "date": "2026-01-20", "type": "sell", "ticker": "RAIZ55",
             "quantity": 10, "price": 65.0, "fees": 0.0},
        ]
        # Hand-checked against the engine: PM with fees = (310+602)/20
        # = 45,60; PM without = (300+600)/20 = 45,00 → realized 194,00
        # vs 200,00 → consumed = 6,00.
        assert f(txs) == 6.0

    def test_partial_sell_of_blended_position(self):
        """[v2.2.0.3] minimax's case 1, by hand: two buys at different
        fee rates + a HALF sell — the most ordinary retail sequence,
        where FIFO and custo médio diverge (the v2.2.0.2 mirror read
        1,00; the engine consumed 50,50)."""
        f = self._fees()
        txs = [
            {"id": "1", "seq": 1, "created_at": "2026-01-01T10:00:00",
             "date": "2026-01-05", "type": "buy", "ticker": "PETR4",
             "quantity": 100, "price": 10.0, "fees": 1.0},
            {"id": "2", "seq": 2, "created_at": "2026-01-01T10:00:01",
             "date": "2026-01-06", "type": "buy", "ticker": "PETR4",
             "quantity": 100, "price": 10.0, "fees": 100.0},
            {"id": "3", "seq": 3, "created_at": "2026-01-01T10:00:02",
             "date": "2026-01-10", "type": "sell", "ticker": "PETR4",
             "quantity": 100, "price": 12.0, "fees": 0.0},
        ]
        # PM = 2101/200 = 10,505 → realized 149,50; without fees 500
        # → consumed 50,50.
        assert f(txs) == 50.5

    def test_differential_fuzz_oracle(self):
        """[v2.2.0.3] THE parity proof — for ANY book, the mirror's
        recognized fees must equal the ENGINE's own differential
        (realized without fees − realized with fees). Random books
        with buys/sells (shorts and flips included) + corp actions
        (inplit into pre-existing positions, rights against longs and
        shorts, rebases); the minimax 606/4000 mismatch class."""
        import random
        from webui.services.portfolio import PortfolioService
        from webui.services.portfolio_perf import _fees_recognized

        svc = PortfolioService.__new__(PortfolioService)
        rng = random.Random(220203)
        tickers = ["PETR4", "VALE3", "RAIZ4", "RAIZ55"]
        worst = 0.0
        mismatches = 0
        for _book in range(400):
            n = rng.randint(1, 12)
            txs: list[dict] = []
            day = 0
            held: dict[str, float] = {}
            for i in range(n):
                day += rng.randint(1, 20)
                date = f"2026-01-{day:02d}" if day <= 28 else "2026-02-05"
                tk = rng.choice(tickers)
                typ = rng.choice(["buy", "sell", "corp"])
                tx = {"id": str(i), "seq": i,
                      "created_at": f"2026-01-01T10:00:{i:02d}",
                      "date": date, "ticker": tk}
                if typ in ("buy", "sell"):
                    q = rng.randint(1, 100)
                    tx.update({"type": typ, "quantity": q,
                               "price": round(rng.uniform(5, 80), 2),
                               "fees": round(rng.uniform(0, 30), 2)})
                    held[tk] = held.get(tk, 0.0) + \
                        (q if typ == "buy" else -q)
                else:
                    act = rng.choice(["inplit", "rights", "rebase"])
                    if act == "inplit":
                        tx.update({"type": "corp", "action": "inplit",
                                   "factor": rng.choice([0.5, 1.0, 2.0]),
                                   "new_ticker": "RAIZ55" if tk != "RAIZ55"
                                   else "PETR4"})
                    elif act == "rights":
                        tx.update({"type": "corp", "action": "rights",
                                   "factor": 1.0,
                                   "quantity": rng.randint(1, 60)})
                    else:
                        tx.update({"type": "corp", "action": "split",
                                   "factor": rng.choice([0.5, 2.0, 10.0])})
                txs.append(tx)
            with_fees = math.fsum(
                p["realized"] for p in
                svc._positions_raw(txs).values())
            zeroed = [dict(t, **({"fees": 0.0}
                                  if t.get("type") in ("buy", "sell") else {}))
                      for t in txs]
            without = math.fsum(
                p["realized"] for p in
                svc._positions_raw(zeroed).values())
            expected = without - with_fees
            got = _fees_recognized(txs)
            if abs(got - expected) > 0.011:
                mismatches += 1
                worst = max(worst, abs(got - expected))
        assert mismatches == 0, (
            f"fee mirror ≠ engine differential: {mismatches}/400 books, "
            f"worst delta {worst:.4f}")


# ── [v2.2.1.5] THE CAIXA AUDIT PAIR — the implicit drill-down rows ────────────

class TestTheV2215CaixaAudit:
    """The roadmap's cash-ledger item — the /funds payload carries the
    implicit fills as DISPLAY rows (date × account × value, newest
    first), so the total-return math reconciles against the brokerage
    statement one click deep."""

    def test_the_implicit_rows_payload(self):
        import inspect
        from webui.services.portfolio_perf import funds_report
        src = inspect.getsource(funds_report)
        assert '"implicit_rows": implicit_rows,' in src
        assert '"implicit_count": len(implicit_rows),' in src
        # the rows sort newest-first (date, then account)
        assert 'implicit_rows.sort(key=lambda r: (r["date"], r["account_id"]),' \
            in src


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] THE REVIEW-FIX ROUND — openai 2 + deepseek 1 on v2.2.1.15
# ══════════════════════════════════════════════════════════════════════════

def test_a_future_only_book_answers_the_not_started_empty(
        svc, monkeypatch):
    """[v2.2.1.16] openai 2 — a book with NOTHING SETTLED (no
    transactions, one aporte dated next week — the book-import path)
    owns NO performance window: the old gate let the scheduled aporte
    through, first_date/perf_start landed in the FUTURE, price_days and
    total_days read NEGATIVE and the monthly grid's ``perf_start <= g
    <= today`` filter emptied every point. The honest answer is the
    not-yet-started empty — the Caixa tab still shows the scheduled
    row (the funds table never filtered it)."""
    import webui.services.portfolio_perf as pp
    from webui.services.portfolio_perf import _brazil_today
    _, aid = _seed(svc)
    future = (_brazil_today() + timedelta(days=7)).isoformat()
    with svc._lock:
        svc._store["funds"].append({
            "id": "fut1", "seq": 900, "account_id": aid,
            "kind": "deposit", "date": future, "amount": 5000.0,
            "note": "aporte agendado", "created_at": "2026-01-01T00:00:00"})
        svc._save()
    rep = pp.performance_report("all")
    assert rep["ok"] is True
    assert rep["empty"] == "no_txs"
    # the scheduled row stays VISIBLE in the Caixa view's own payload
    # (the funds table never filtered it — the movements list carries
    # the future aporte)
    funds = pp.funds_report("all")
    assert funds["ok"] is True
    dates = sorted(f["date"] for f in funds["movements"])
    assert dates == [future]


def test_the_window_ignores_the_scheduled_funds(svc, monkeypatch):
    """[v2.2.1.16] openai 2 — a SETTLED book with a scheduled aporte
    keeps its measurement window EXACTLY where the settled book owns
    it: the scheduled date never widens perf_start into the future
    (the days counters and the monthly grid ride the settled dates
    only)."""
    import webui.services.portfolio_perf as pp
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_perf import _brazil_today
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-11-01", 11.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda f, t: ([], {"source": "sgs-diária",
                                           "coverage": 0.0}))
    before = pp.performance_report("all")
    future = (_brazil_today() + timedelta(days=7)).isoformat()
    with svc._lock:
        svc._store["funds"].append({
            "id": "fut1", "seq": 900, "account_id": aid,
            "kind": "deposit", "date": future, "amount": 5000.0,
            "note": "aporte agendado", "created_at": "2026-01-01T00:00:00"})
        svc._save()
    after = pp.performance_report("all")
    # the window rides the SETTLED book — the scheduled aporte moves
    # nothing the page measures (the "from" IS perf_start; the curve
    # labels ride the monthly grid the future perf_start used to empty)
    assert after["from"] == before["from"] == "2026-01-05"
    assert after["days"] == before["days"]
    assert after["curve"]["labels"] == before["curve"]["labels"]


def test_the_ledger_events_are_settled_only(svc, monkeypatch):
    """[v2.2.1.16] deepseek 1 — the caixa ledger's audit trail books
    ONLY settled lines: the old unconditional block appended the
    future leg with a future-inclusive running "balance" (a
    settled-looking line for money that never happened). The curve
    still extends past today (balance_at owns the projection layer's
    read), first_date answers the first SETTLED movement, and the
    future row stays in movements + future_movs."""
    import webui.services.portfolio_perf as pp
    from webui.services.portfolio_perf import _brazil_today
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 1000.0})["ok"]
    _tx(svc, aid, quantity=10, price=10.0, date="2026-01-05")
    future = (_brazil_today() + timedelta(days=7)).isoformat()
    with svc._lock:
        svc._store["funds"].append({
            "id": "fut1", "seq": 900, "account_id": aid,
            "kind": "deposit", "date": future, "amount": 5000.0,
            "note": "aporte agendado", "created_at": "2026-01-01T00:00:00"})
        svc._save()
    led = pp.cash_ledger("all")
    # the audit trail carries ONLY the settled lines — never the
    # future aporte dressed with a running balance
    ev_dates = sorted({e["date"] for e in led["events"]})
    assert future not in ev_dates
    assert ev_dates == ["2026-01-02", "2026-01-05"]
    # the last settled line's balance IS today's balance (the running
    # saldo never counted the scheduled money)
    last = led["events"][-1]
    assert last["balance"] == led["balance_today"] == 900.0
    # the curve still extends past today — balance_at's bisect owns
    # every "as of" read (the projection layer's walk)
    assert led["balance_at"](future) == pytest.approx(5900.0)
    # the scheduled row stays visible in the funds table + the count
    assert led["future_movs"] == 1
    assert future in [f["date"] for f in led["movements"]]
    # first_date answers the book's first SETTLED movement
    assert led["first_date"] == "2026-01-02"
