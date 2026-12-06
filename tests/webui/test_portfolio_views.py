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

def test_v2015_meta_planner_reads_targets(svc, monkeypatch):
    # [v2.1.5] the deterministic-singleton pin (the ir_helper
    # suite's own pattern): the module singleton's mtime
    # reload can miss same-stamp writes on coarse-mtime
    # filesystems — the report reads OUR service.
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    """[v2.1.5] the target allocation + rebalance planner: set a target
    via the service, the allocation payload reads current vs target,
    the p.p. deviation and the R$ delta (+ the qty hint at the live
    price)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", quantity=50, price=60.0,
        date="2026-01-06")
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 12.0})
    for tk in ("PETR4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    from webui.services.portfolio_views import allocation_report
    rep = allocation_report("all")
    # [v2.1.11] THE FIRST-META PLACE (the user's report: "we need to set
    # meta at posições or some place"): with ZERO targets the pane now
    # still renders the holdings' rows + inputs (the chicken-and-egg
    # gone) — meta is None only for a book with no positions at all.
    zero = rep["meta"]
    assert zero is not None
    assert {r["ticker"] for r in zero["rows"]} == {"PETR4", "VALE3"}
    assert all(r["target"] is None for r in zero["rows"])
    assert zero["sum_target_br"] == "0,0%"
    # set PETR4's target at 60% (long book: PETR4 1000 + VALE3 600)
    svc.set_alloc_target("PETR4", 60.0)
    rep = allocation_report("all")
    meta = rep["meta"]
    assert meta is not None
    petr = next(r for r in meta["rows"] if r["ticker"] == "PETR4")
    vale = next(r for r in meta["rows"] if r["ticker"] == "VALE3")
    # PETR4: current 62,5% vs target 60% → −2,5 p.p. (vender ~R$ 30)
    assert petr["target"] == 60.0
    assert petr["dev_pp"] == pytest.approx(-2.5, abs=0.1)
    assert petr["delta"] == pytest.approx(-40.0, abs=1.0)
    assert petr["action"] == "vender"
    assert petr["qty_hint"] == pytest.approx(-4.0, abs=0.1)
    # VALE3 has no target — reads "—" but stays in the planner list
    assert vale["target"] is None
    assert vale["action"] == "—"
    # the >100% guard: 60 (PETR4) + 40 (VALE3) fills the book; going
    # past 100 must fail (and leave the store as it was)
    svc.set_alloc_target("VALE3", 40.0)
    with pytest.raises(ValueError):
        svc.set_alloc_target("PETR4", 70.0)
    # remove → the planner keeps the rows but reads "—" everywhere
    svc.set_alloc_target("PETR4", None)
    svc.set_alloc_target("VALE3", None)
    # [v2.1.11] every target gone → the rows stay (the pane is the
    # place to set the first meta — targets all read "—" again and the
    # leftover goes back to 100%)
    rep = allocation_report("all")
    assert rep["meta"]["rows"]
    assert all(r["target"] is None for r in rep["meta"]["rows"])
    assert rep["meta"]["sum_target_br"] == "0,0%"
    assert rep["meta"]["leftover_pct"] == pytest.approx(100.0)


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


def test_v2116_meta_rejected_edit_restores_the_old_target(svc, monkeypatch):
    """[v2.1.6] openai 10 + minimax 3 — a rejected target edit used to
    DELETE the previous valid target (PETR4 60% → try 70% → overshoot →
    PETR4 left with NO target); the service now restores the previous
    value, and the ROUTE answers 400 with the PT-BR message instead of
    an HTTP 500 with an English error body."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", quantity=50, price=60.0,
        date="2026-01-06")
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 12.0})
    for tk in ("PETR4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    svc.set_alloc_target("PETR4", 60.0)
    svc.set_alloc_target("VALE3", 40.0)
    # the overshoot: rejected — and PETR4 KEEPS its 60
    with pytest.raises(ValueError):
        svc.set_alloc_target("PETR4", 70.0)
    snap = svc._snapshot()
    assert snap["alloc_targets"]["PETR4"] == 60.0
    assert snap["alloc_targets"]["VALE3"] == 40.0
    # the route: 400 with the service's own words (not a 500). The
    # conftest client kit's guards (no startup sync, no metadata
    # threads) — a raw create_app() would run the freshness check.
    from tests.webui.conftest import _fake_quotes_factory
    monkeypatch.setattr(pfmod, "_quotes_for",
                        _fake_quotes_factory({}, {}))
    monkeypatch.setattr(pfmod.PortfolioService,
                        "_maybe_backfill_meta", lambda self: None)
    from webui.routes import portfolio as _pfroute
    monkeypatch.setattr(_pfroute._svc, "_spawn_meta_refresh",
                        lambda ticker: None)
    monkeypatch.setenv("WEBUI_NO_SYNC", "1")
    from fastapi.testclient import TestClient
    import webui.app as m
    # the conftest client's own base_url (TrustedHostMiddleware rejects
    # the bare testserver host)
    with TestClient(m.create_app(),
                     base_url="http://127.0.0.1:8000") as tc:
        r = tc.put("/api/webui/portfolio/allocation/target",
                   json={"ticker": "PETR4", "target": 150})
        assert r.status_code == 400
        assert "Meta inválida" in r.json()["_error"]


def test_v2116_sold_position_target_stays_visible(svc, monkeypatch):
    """[v2.1.6] openai 11 — a fully-sold ticker's target stayed in the
    TARGET SUM but had no row (the planner iterated only current
    holdings): the leftover % was wrong and the target was unremovable.
    The union keeps every target visible (current 0% + a proposed
    BUY), which also lets a target on an unheld ticker propose the
    buy."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_portfolio_service", svc)
    from webui.services.portfolio_views import allocation_report
    _, aid = _seed(svc)
    # PETR4 held (100 @ 10 → R$ 1.000 at 10.0); VALE3 fully sold
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", type="sell", quantity=50, price=24.0,
        date="2026-03-05")
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 30.0})
    for tk in ("PETR4", "VALE3"):
        svc._test_refdates[tk] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    svc.set_alloc_target("PETR4", 60.0)
    svc.set_alloc_target("VALE3", 30.0)
    rep = allocation_report("all")
    meta = rep["meta"]
    # VALE3: sold, but its 30% target has a ROW (current 0%, comprar)
    vale = next(r for r in meta["rows"] if r["ticker"] == "VALE3")
    assert vale["unheld"] is True
    assert vale["target"] == 30.0
    assert vale["current_br"] == "0,0%"
    assert vale["action"] == "comprar"
    assert vale["delta"] == pytest.approx(300.0)   # 30% × the R$ 1.000 book
    # the sum reads both targets (60 + 30 = 90%)
    assert meta["sum_target_br"] == "90,0%"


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
