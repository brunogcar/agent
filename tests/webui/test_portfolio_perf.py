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
