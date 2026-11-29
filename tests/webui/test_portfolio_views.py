"""tests/webui/test_portfolio_views.py — the Carteira's derived views
(the Allocation report + the What-If simulator).

HAND-COMPUTED values (the v1.22.1 discipline). Absorbed from the
v1.22.3 suite (roadmap 6):

  1. ALLOCATION — the weights ride LONG values only (2/3 + 1/3), the
     HHI KPI (5.556 on the hand case), and the short book gets its own
     exposure line (never a weight row).
  2. WHAT-IF — a feeless simulated sell realizes against the live PM
     and the after-value uses the SIMULATED price; nothing is ever
     written to the store; an invalid trade shape is rejected.

Run:  python -m pytest tests/webui/test_portfolio_views.py -v
"""
from __future__ import annotations

import pytest

from tests.webui.conftest import (  # noqa: F401
    _seed, _tx,
)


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
    # the short book has its own exposure line (not in the weights)
    tickers = {r["ticker"] for r in rep["by_ticker"]}
    assert "ITUB4" not in tickers
    short_kpi = next(k for k in rep["kpis"] if k["label"] == "Exposição short")
    assert short_kpi["value"] == "R$ 2.000,00"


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
