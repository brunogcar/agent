"""tests/webui/test_portfolio_proventos.py — the Carteira's Proventos
report (the portfolio-scope dividends entitlement).

Not the company page's dividends tab (that area lives in
test_proventos.py) — this is the PORTFOLIO join: which events the
user's own ledger is entitled to, HAND-COMPUTED (the v1.22.1
discipline). Absorbed from the per-release suites (v1.22.3 / v1.28.5):

  1. ENTITLEMENT AT THE DATA COM (v1.22.3 roadmap 2) — buys ON the
     cum-date receive, sells that day don't.
  2. THE SHORT-PAYS BUCKET + THE YOC MATH (v1.22.3) — a short on the
     cum-date is debited; the long receipt rides by_ticker.
  3. CORP ACTIONS FEED THE ENTITLEMENT (v1.22.3) — a split before the
     ex-date scales the entitled quantity.
  4. THE ENTITLEMENT AFTER INPLIT (v1.28.5) — an ex-date after the move
     sees the MIGRATED quantity on the new code (10.000 RAIZ55, not the
     old 1.000.000 RAIZ4).

Run:  python -m pytest tests/webui/test_portfolio_proventos.py -v
"""
from __future__ import annotations

import pytest

from tests.webui.conftest import (  # noqa: F401
    _fake_events, _seed, _tx,
)


# ── 1. Entitlement at the data com (v1.22.3 roadmap 2) ───────────────────────

def test_proventos_entitlement_at_data_com(svc, monkeypatch):
    _, aid = _seed(svc)
    # 100 shares before the cum-date; 50 bought ON it (receive); 30
    # sold on the SECOND cum-date (don't receive).
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, quantity=50, price=11.0, date="2026-02-10")
    _tx(svc, aid, type="sell", quantity=30, price=11.0, date="2026-05-10")
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2026-02-10", "pay_date": "2026-03-01", "rate": 1.0,
         "type": "JCP"},
        {"ex_date": "2026-05-10", "pay_date": "2026-06-01", "rate": 2.0,
         "type": "Dividendo"},
    ]})
    from webui.services.portfolio_provents import proventos_report
    rep = proventos_report("all")
    row = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    # ex 2026-02-10: 100 (before) + 50 (bought that day) = 150 × 1.00
    # ex 2026-05-10: 150 − 30 (sold that day) = 120 × 2.00
    assert row["received"] == pytest.approx(150.0 + 240.0)
    events = {(e["ex_date"], e["qty"]) for e in rep["events"]}
    assert ("2026-02-10", 150.0) in events
    assert ("2026-05-10", 120.0) in events


# ── 2. The short-pays bucket + the YOC math ──────────────────────────────────

def test_proventos_short_pays_and_yoc(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, type="sell", quantity=200, price=10.0,
        date="2026-04-01")          # short 100 on the cum-date
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2026-02-10", "pay_date": "2026-03-01", "rate": 1.0,
         "type": "Dividendo"},      # long 100 → +100
        {"ex_date": "2026-05-10", "pay_date": "2026-06-01", "rate": 0.5,
         "type": "JCP"},            # short 100 → debited 50
    ]})
    from webui.services.portfolio_provents import proventos_report
    rep = proventos_report("all")
    row = rep["by_ticker"][0]
    assert row["received"] == pytest.approx(100.0)   # the long receipt only
    debit_event = next(e for e in rep["events"]
                       if e["ex_date"] == "2026-05-10")
    assert debit_event["short_qty"] == pytest.approx(100.0)
    assert debit_event["debit_br"] is not None
    assert any("debitados" in n for n in rep["notes"])


# ── 3. Corp actions feed the entitlement ─────────────────────────────────────

def test_proventos_corp_action_feeds_entitlement(svc, monkeypatch):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-03-01"})
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2026-04-10", "pay_date": "2026-05-01", "rate": 1.0,
         "type": "Dividendo"},
    ]})
    from webui.services.portfolio_provents import proventos_report
    rep = proventos_report("all")
    assert rep["events"][0]["qty"] == pytest.approx(200.0)  # post-split


# ── 4. The entitlement after inplit (v1.28.5) ────────────────────────────────

def test_proventos_entitlement_after_inplit(svc, monkeypatch):
    """An ex-date AFTER the inplit sees the MIGRATED quantity on the
    new code (10.000 RAIZ55, not the old 1.000.000 RAIZ4)."""
    import webui.services.portfolio_provents as pp
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    monkeypatch.setattr(pp, "_events", lambda tk: (
        [{"ex_date": "2026-04-10", "pay_date": "2026-05-01", "rate": 1.0,
          "type": "Dividendo"}] if tk == "RAIZ55" else []))
    rep = pp.proventos_report("all")
    ev = [e for e in rep["events"] if e["qty"]]
    assert ev and ev[0]["qty"] == pytest.approx(10_000.0)
