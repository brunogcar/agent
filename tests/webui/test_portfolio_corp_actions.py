"""tests/webui/test_portfolio_corp_actions.py — the Carteira's corporate
actions (splits, bonificações, grupamentos, inplits, rights).

Every re-base the money engine performs on the ledger, HAND-COMPUTED
(the v1.22.1 discipline — a refactor that changes any number here fails
before the user's portfolio does). Absorbed from the per-release suites
(v1.22.3 / v1.22.4 / v1.28.5), grouped by family:

  1. THE CLASSIC RE-BASES (v1.22.3 roadmap 5) — split/bonus/group re-base
     qty×f, PM÷f with the custo total invariant; the short side too;
     corp sorts FIRST within its date; corp on a flat position is a
     ledger-only no-op; validation (split ≤ 1, group ≥ 1, factor 1, bad
     action).
  2. THE CORP TX SHAPE (v1.22.4) — corp rows are self-describing zeros
     (qty/price/fees 0) and REQUIRE the event; pre-v1.22.4 rows
     reconcile to the zero shape.
  3. INPLIT (v1.28.5) — grupamento COM TROCA DE TICKER (the RAIZ4 →
     RAIZ55 case): qty×f, PM÷f, custo intact; factor 1 = pure rename;
     blend with a pre-existing target position; flat = ledger-only
     no-op; the REALIZED stays on the origin ticker; same-day target
     trades; validation (same/invalid/missing new ticker, factor
     bounds); edit sanitation; the store reconcile round-trip.
  4. RIGHTS (v1.28.5) — direitos de subscrição recebidos de graça land
     at PM R$0,00; a market sell realizes 100%; the zero-sell probe is
     DATE-AWARE (the expiry is legal only after the grant); validation
     (qty > 0) and the unknown action refusal.
  5. THE WALKS + THE LADDER PINS — the IR walk re-bases corp the same
     way as the engine (the two walks never disagree); the ladder's
     final state == _positions_raw (the no-forked-numerics pin), now
     across tickers (the origin ends flat, the target's arrival row and
     blend pin the engine) and on rights rows.
  6. LEDGER / UNDO / PAYLOAD — the corp ledger cells (rights shows the
     qty, inplit reads OLD → NEW ×f), the undo that restores an inplit,
     and the positions() payload after the move.

Run:  python -m pytest tests/webui/test_portfolio_corp_actions.py -v
"""
from __future__ import annotations

import pytest

import webui.services.portfolio as pfmod
from tests.webui.conftest import (  # noqa: F401
    _ladder, _raw, _seed, _tx,
)


# ── 1. The classic re-bases — split / bonus / group (v1.22.3 roadmap 5) ──────

def test_split_rebases_qty_and_pm_cost_invariant(svc):
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=100, price=10.0)["ok"]
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                       "action": "split", "factor": 2.0,
                       "date": "2026-02-01"})
    assert r["ok"], r
    raw = svc._replay_for(aid, [t for t in svc._snapshot()["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    assert raw["qty"] == pytest.approx(200.0)
    assert raw["pm"] == pytest.approx(5.0)
    assert raw["qty"] * raw["pm"] == pytest.approx(1000.0)   # custo invariant


def test_bonus_and_group(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0)                     # PM 10
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "bonus", "factor": 1.1, "date": "2026-02-01"})
    raw = svc._replay_for(aid, [t for t in svc._snapshot()["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    # bonificação 10%: 110 shares, PM 10/1.1 — same cost 1000
    assert raw["qty"] == pytest.approx(110.0)
    assert raw["pm"] == pytest.approx(10.0 / 1.1)
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "group", "factor": 0.1, "date": "2026-03-01"})
    raw = svc._replay_for(aid, [t for t in svc._snapshot()["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    # grupamento 10:1: 11 shares, PM ×10 — same cost
    assert raw["qty"] == pytest.approx(11.0)
    assert raw["pm"] == pytest.approx(10.0 / 1.1 / 0.1)
    assert raw["qty"] * raw["pm"] == pytest.approx(1000.0)


def test_corp_rebases_short_side(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, type="sell", quantity=100, price=20.0)        # short 100@20
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-02-01"})
    raw = svc._replay_for(aid, [t for t in svc._snapshot()["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    assert raw["qty"] == pytest.approx(-200.0)
    assert raw["pm"] == pytest.approx(10.0)      # short entry 20 / 2


def test_corp_sorts_first_within_its_date(svc):
    # A split effective on D and a BUY on D: the buy already trades in
    # post-action quantities — the corp must re-base BEFORE the buy.
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")   # 100 @ 10
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-02-01"})
    # buy 200 on the split date at the post-split price 5.50
    _tx(svc, aid, quantity=200, price=5.5, date="2026-02-01")
    raw = svc._replay_for(aid, [t for t in svc._snapshot()["txs"]
                                if t["account_id"] == aid])[0]["PETR4"]
    # corp-first: 100→200 @5.00, then +200@5.50 → 400 @ 5.25
    assert raw["qty"] == pytest.approx(400.0)
    assert raw["pm"] == pytest.approx(5.25)


def test_corp_on_flat_position_is_noop(svc):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                       "action": "split", "factor": 2.0,
                       "date": "2026-01-01"})
    assert r["ok"], r                       # the ledger keeps the row…
    snap = svc._snapshot()
    raw = svc._replay_for(aid, [t for t in snap["txs"]
                                if t["account_id"] == aid])[0]
    assert raw["PETR4"]["qty"] == 0.0       # …but nothing to re-base


@pytest.mark.parametrize("action,factor", [
    ("split", 0.5), ("split", 1.0), ("group", 2.0), ("group", 1.0),
    ("bonus", 0.9), ("bonus", 1.0),
])
def test_corp_validation(svc, action, factor):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                       "action": action, "factor": factor,
                       "date": "2026-01-05"})
    assert not r["ok"] and "factor" in r["errors"], (action, factor, r)


def test_corp_bad_action_rejected(svc):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                       "action": "spin", "factor": 2.0,
                       "date": "2026-01-05"})
    assert not r["ok"] and "action" in r["errors"]


# ── 2. The corp tx shape — self-describing zeros (v1.22.4) ───────────────────

def test_corp_tx_stores_zero_qty_price_fees(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4",
                       "type": "corp", "action": "split", "factor": 2.0,
                       "date": "2026-02-01"})
    assert r["ok"], r
    corp = next(t for t in svc._snapshot()["txs"] if t["type"] == "corp")
    assert corp["quantity"] == 0.0
    assert corp["price"] == 0.0
    assert corp["fees"] == 0.0
    assert corp["action"] == "split" and corp["factor"] == 2.0


def test_corp_tx_requires_the_event(svc):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4",
                       "type": "corp", "factor": 2.0,
                       "date": "2026-02-01"})
    assert not r["ok"]
    assert "Selecione o tipo de evento" in r["errors"]["action"]


def test_reconcile_backfills_corp_zeros():
    # A pre-v1.22.4 corp row (no quantity/price keys) reconciles to 0s.
    t = {"type": "corp", "action": "bonus", "factor": 1.1}
    pfmod._reconcile_tx(t)
    assert t["quantity"] == 0.0 and t["price"] == 0.0 and t["fees"] == 0.0


# ── 3. INPLIT — grupamento com troca de ticker (RAIZ4 → RAIZ55, v1.28.5) ─────

def test_inplit_raiz4_to_raiz55(svc):
    """THE user case: 1.000.000 RAIZ4 @ R$0,30 (custo R$300.000) →
    inplit 1:100 (fator 0,01) → 10.000 RAIZ55 @ PM R$30,00 — same
    custo, same patrimônio, no phantom venda/compra."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                       "action": "inplit", "factor": 0.01,
                       "new_ticker": "RAIZ55", "date": "2026-02-01"})
    assert r["ok"], r
    raw = _raw(svc, aid)
    assert "RAIZ4" not in raw or raw["RAIZ4"]["qty"] == 0.0
    pos = raw["RAIZ55"]
    assert pos["qty"] == pytest.approx(10_000.0)     # 1.000.000 × 0,01
    assert pos["pm"] == pytest.approx(30.0)          # 0,30 ÷ 0,01
    assert pos["qty"] * pos["pm"] == pytest.approx(300_000.0)  # custo intacto
    assert pos["realized"] == pytest.approx(0.0)     # nothing realized


def test_inplit_rename_factor_one(svc):
    """Fator 1 = pure ticker rename (B3 suffix revert): qty and PM
    unchanged, the position just moves to the new code."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ55", quantity=500, price=28.0,
        date="2026-01-05")
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ55", "type": "corp",
                       "action": "inplit", "factor": 1.0,
                       "new_ticker": "RAIZ4", "date": "2026-02-01"})
    assert r["ok"], r
    pos = _raw(svc, aid)["RAIZ4"]
    assert pos["qty"] == pytest.approx(500.0)
    assert pos["pm"] == pytest.approx(28.0)
    assert pos["qty"] * pos["pm"] == pytest.approx(14_000.0)


def test_inplit_blends_with_existing_target(svc):
    """A pre-existing RAIZ55 position blends with the migrated cost
    (weighted custo médio across the two origins)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")                                   # custo 300.000
    _tx(svc, aid, ticker="RAIZ55", quantity=100, price=36.0,
        date="2026-01-06")                                   # custo 3.600
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    pos = _raw(svc, aid)["RAIZ55"]
    # migrated 10.000 @30 + owned 100 @36 → 10.100 @ (303.600/10.100)
    assert pos["qty"] == pytest.approx(10_100.0)
    assert pos["pm"] == pytest.approx(303_600.0 / 10_100.0)
    assert pos["qty"] * pos["pm"] == pytest.approx(303_600.0)


def test_inplit_on_flat_is_ledger_noop(svc):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                       "action": "inplit", "factor": 0.01,
                       "new_ticker": "RAIZ55", "date": "2026-01-05"})
    assert r["ok"], r
    raw = _raw(svc, aid)
    assert "RAIZ55" not in raw          # nothing arrived (origin flat)


def test_inplit_realized_stays_on_origin(svc):
    """Sells of RAIZ4 BEFORE the inplit realized under the old code —
    the realized P&L stays with that history (account totals keep it;
    the new ticker starts at realized 0)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000, price=1.00,
        date="2026-01-05")
    _tx(svc, aid, ticker="RAIZ4", type="sell", quantity=500, price=1.40,
        date="2026-01-06")               # realized +200
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    raw = _raw(svc, aid)
    assert raw["RAIZ4"]["realized"] == pytest.approx(200.0)
    assert raw["RAIZ55"]["realized"] == pytest.approx(0.0)
    # the migrated remainder: 500 @ PM 1,00 → 5 @ PM 100,00
    assert raw["RAIZ55"]["qty"] == pytest.approx(5.0)
    assert raw["RAIZ55"]["pm"] == pytest.approx(100.0)


def test_inplit_same_day_target_trade(svc):
    """Corp-first across tickers: a RAIZ55 sell ON the inplit date
    already trades the migrated position."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    _tx(svc, aid, ticker="RAIZ55", type="sell", quantity=10, price=30.0,
        date="2026-02-01")
    raw = _raw(svc, aid)
    assert raw["RAIZ55"]["qty"] == pytest.approx(9_990.0)
    assert raw["RAIZ55"]["pm"] == pytest.approx(30.0)
    # 10 × (30 − 30) = 0 realized — price equals the migrated PM
    assert raw["RAIZ55"]["realized"] == pytest.approx(0.0)


@pytest.mark.parametrize("body,field", [
    ({"action": "inplit", "factor": 0.01, "new_ticker": "RAIZ4"},
     "new_ticker"),                       # same ticker
    ({"action": "inplit", "factor": 0.01, "new_ticker": "RAIZ"},
     "new_ticker"),                       # invalid B3 ticker
    ({"action": "inplit", "factor": 0.01}, "new_ticker"),   # missing
    ({"action": "inplit", "new_ticker": "RAIZ55"}, "factor"),  # missing
    ({"action": "inplit", "factor": 0.0001, "new_ticker": "RAIZ55"},
     "factor"),                           # below 0,001
    ({"action": "inplit", "factor": 2000.0, "new_ticker": "RAIZ55"},
     "factor"),                           # above 1.000
])
def test_inplit_validation(svc, body, field):
    _, aid = _seed(svc)
    payload = {"account_id": aid, "ticker": "RAIZ4", "type": "corp",
               "date": "2026-01-05"}
    payload.update(body)
    r = svc.create_tx(payload)
    assert not r["ok"] and field in r["errors"], (body, r)


def test_inplit_edit_sanitation(svc):
    """Editing one corp action into another drops the stale keys (an
    inplit turned into rights must not carry new_ticker/factor)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1000, price=0.30,
        date="2026-01-05")
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                       "action": "inplit", "factor": 0.01,
                       "new_ticker": "RAIZ55", "date": "2026-02-01"})
    tx_id = r["tx"]["id"]
    r2 = svc.update_tx(tx_id, {"ticker": "RAIZ1", "type": "corp",
                               "action": "rights", "quantity": 300,
                               "factor": "", "new_ticker": "",
                               "date": "2026-02-01"})
    assert r2["ok"], r2
    tx = r2["tx"]
    assert tx["action"] == "rights"
    assert "new_ticker" not in tx and "factor" not in tx
    assert tx["quantity"] == pytest.approx(300.0)
    # the store round-trips (reconcile accepts the sanitized shape)
    svc._maybe_reload()
    raw = _raw(svc, aid)
    assert raw["RAIZ1"]["qty"] == pytest.approx(300.0)
    assert raw["RAIZ1"]["pm"] == pytest.approx(0.0)


def test_inplit_reconcile_roundtrip(svc, tmp_path):
    """A store file with inplit/rights rows parses back (the boundary
    validation accepts the v1.28.5 shapes)."""
    import json
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1000, price=0.30,
        date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                   "action": "rights", "quantity": 50,
                   "date": "2026-02-02"})
    snap = svc._snapshot()
    store = {"version": 1, "users": snap["users"], "accounts":
             snap["accounts"], "txs": snap["txs"],
             "tickers": snap.get("tickers", {}), "watchlist":
             snap.get("watchlist", []), "alerts": snap.get("alerts", []),
             "notas": snap.get("notas", []), "undo": []}
    parsed = pfmod._parse_store(json.loads(json.dumps(store)))
    kinds = {(t.get("action")) for t in parsed["txs"]
             if t.get("type") == "corp"}
    assert kinds == {"inplit", "rights"}
    assert parsed["txs"][1]["new_ticker"] == "RAIZ55"


# ── 4. RIGHTS — the grant, the market sell, the date-aware expiry ────────────

def test_rights_grant_zero_cost(svc):
    """RAIZ1/RAIZ14/RAIZ16 received de graça alongside the RAIZ4 event:
    each lands on its own ticker at PM R$0,00 — the parent position
    untouched."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=10_000, price=0.30,
        date="2026-01-05")
    for tk, q in (("RAIZ1", 100), ("RAIZ14", 50), ("RAIZ16", 25)):
        r = svc.create_tx({"account_id": aid, "ticker": tk, "type": "corp",
                           "action": "rights", "quantity": q,
                           "date": "2026-02-01"})
        assert r["ok"], r
    raw = _raw(svc, aid)
    assert raw["RAIZ4"]["qty"] == pytest.approx(10_000.0)   # untouched
    assert raw["RAIZ4"]["pm"] == pytest.approx(0.30)
    for tk, q in (("RAIZ1", 100), ("RAIZ14", 50), ("RAIZ16", 25)):
        assert raw[tk]["qty"] == pytest.approx(q)
        assert raw[tk]["pm"] == pytest.approx(0.0)
        assert raw[tk]["qty"] * raw[tk]["pm"] == pytest.approx(0.0)


def test_rights_market_sell_and_expiry(svc):
    """The full lifecycle: receive 300 → sell 100 at R$1,50 (realized
    +150, the whole value — cost is zero) → the remaining 200 expire:
    venda a R$ 0,00 (accepted on the zero-cost position, books
    exactly zero, the position leaves)."""
    _, aid = _seed(svc)
    svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                   "action": "rights", "quantity": 300,
                   "date": "2026-02-01"})
    _tx(svc, aid, ticker="RAIZ1", type="sell", quantity=100, price=1.50,
        date="2026-02-10")
    _tx(svc, aid, ticker="RAIZ1", type="sell", quantity=200, price=0.0,
        date="2026-03-01")               # the expiry
    raw = _raw(svc, aid)
    assert raw["RAIZ1"]["qty"] == pytest.approx(0.0)
    assert raw["RAIZ1"]["realized"] == pytest.approx(150.0)


def test_zero_sell_date_aware_probe(svc):
    """The probe reads the position AT the tx's date: selling at R$0,00
    BEFORE the rights grant (nothing held yet) is refused; the same
    sell after the grant is the valid expiry."""
    _, aid = _seed(svc)
    svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                   "action": "rights", "quantity": 100,
                   "date": "2026-03-01"})
    r_bad = svc.create_tx({"account_id": aid, "ticker": "RAIZ1",
                           "type": "sell", "quantity": 100, "price": 0.0,
                           "fees": 0.0, "date": "2026-02-01"})
    assert not r_bad["ok"] and "price" in r_bad["errors"]
    r_ok = svc.create_tx({"account_id": aid, "ticker": "RAIZ1",
                          "type": "sell", "quantity": 100, "price": 0.0,
                          "fees": 0.0, "date": "2026-03-02"})
    assert r_ok["ok"], r_ok
    assert _raw(svc, aid)["RAIZ1"]["qty"] == pytest.approx(0.0)


@pytest.mark.parametrize("qty", [0, -5])
def test_rights_validation_qty(svc, qty):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                       "action": "rights", "quantity": qty,
                       "date": "2026-02-01"})
    assert not r["ok"] and "quantity" in r["errors"], r


def test_rights_bad_action_still_refused(svc):
    _, aid = _seed(svc)
    r = svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                       "action": "spinoff", "factor": 2.0,
                       "date": "2026-01-05"})
    assert not r["ok"] and "action" in r["errors"]


# ── 5. The walks + the ladder pins (no forked numerics) ──────────────────────

def test_ir_walk_rebases_corp_same_as_engine(svc):
    # The two walks must NEVER disagree (INSTRUCTIONS rule): a sell
    # after a split realizes against the POST-split PM.
    from webui.services.ir_helper import _walk_account
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-02-01"})
    _tx(svc, aid, type="sell", quantity=200, price=6.0,
        date="2026-03-01")      # closes the 200-share book at 6 vs PM 5
    snap = svc._snapshot()
    txs = [t for t in snap["txs"] if t["account_id"] == aid]
    buckets = _walk_account(txs)
    # swing result = 200 × (6 − 5) = +200 (the split's PM re-base:
    # without it the sell would realize against PM 10 → a phantom −800)
    assert buckets["2026-03"]["swing_res"] == pytest.approx(200.0)
    assert buckets["2026-03"]["swing_vol"] == pytest.approx(1200.0)


def test_ladder_final_equals_engine(svc):
    # The no-forked-numerics pin: the drawer's walk ends exactly where
    # the engine's walk ends (qty, pm, realized).
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, fees=1.0)
    _tx(svc, aid, type="sell", quantity=50, price=12.0, fees=1.0)
    _tx(svc, aid, type="sell", quantity=80, price=11.0)      # → short
    _tx(svc, aid, quantity=100, price=9.0, fees=2.0)         # cover + flip
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-02-15"})
    snap = svc._snapshot()
    txs = [t for t in snap["txs"] if t["account_id"] == aid]
    engine = svc._positions_raw(txs)["PETR4"]
    ladder = svc._ticker_ladder(txs, "PETR4")
    last = ladder[-1]
    assert last["run_qty"] == pytest.approx(engine["qty"])
    assert last["run_pm"] == pytest.approx(engine["pm"])
    assert sum(r["delta_realized"] for r in ladder) == pytest.approx(
        engine["realized"], abs=0.02)


def test_ladder_origin_and_target_pin_engine(svc):
    """The origin's ladder ends FLAT after the move; the target's
    ladder shows the ARRIVAL row and its final state equals the
    engine's (the pin, extended to inplit)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    _tx(svc, aid, ticker="RAIZ4", type="sell", quantity=100_000,
        price=0.36, date="2026-01-06")     # realized +6.000
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    _tx(svc, aid, ticker="RAIZ55", type="sell", quantity=100,
        price=33.0, date="2026-03-01")     # realized +300 vs PM 30

    raw = _raw(svc, aid)
    # engine: 900.000 RAIZ4 @0,30 → 9.000 RAIZ55 @30,00
    assert raw["RAIZ55"]["qty"] == pytest.approx(8_900.0)
    assert raw["RAIZ55"]["pm"] == pytest.approx(30.0)
    assert raw["RAIZ55"]["realized"] == pytest.approx(300.0)
    assert raw["RAIZ4"]["realized"] == pytest.approx(6_000.0)

    # the ORIGIN ladder: buy, sell, inplit → flat (realized kept)
    rows4 = _ladder(svc, aid, "RAIZ4")
    assert rows4[-1]["run_qty"] == pytest.approx(0.0)
    assert rows4[-1]["run_pm"] == pytest.approx(0.0)
    assert len([r for r in rows4 if r["type"] == "corp"]) == 1

    # the TARGET ladder: the arrival row + the sell; final == engine
    rows55 = _ladder(svc, aid, "RAIZ55")
    arrivals = [r for r in rows55
                if r["type"] == "corp" and r["action"] == "inplit"]
    assert len(arrivals) == 1
    assert arrivals[0]["run_qty"] == pytest.approx(9_000.0)
    assert arrivals[0]["run_pm"] == pytest.approx(30.0)
    assert rows55[-1]["run_qty"] == pytest.approx(raw["RAIZ55"]["qty"])
    assert rows55[-1]["run_pm"] == pytest.approx(raw["RAIZ55"]["pm"])


def test_ladder_target_blend_pin(svc):
    """The target ladder's arrival blends with a pre-existing target
    position exactly like the engine does (prefix-replay arrival)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    _tx(svc, aid, ticker="RAIZ55", quantity=100, price=36.0,
        date="2026-01-06")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    raw = _raw(svc, aid)["RAIZ55"]
    rows = _ladder(svc, aid, "RAIZ55")
    assert rows[-1]["run_qty"] == pytest.approx(raw["qty"])
    assert rows[-1]["run_pm"] == pytest.approx(raw["pm"])
    assert rows[-1]["run_qty"] == pytest.approx(10_100.0)
    assert rows[-1]["run_pm"] == pytest.approx(303_600.0 / 10_100.0)


def test_ladder_rights_rows(svc):
    """A rights grant shows as a corp row with the qty (no factor
    cell) and the zero-PM running state."""
    _, aid = _seed(svc)
    svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                   "action": "rights", "quantity": 300,
                   "date": "2026-02-01"})
    rows = _ladder(svc, aid, "RAIZ1")
    assert len(rows) == 1
    assert rows[0]["action"] == "rights"
    assert rows[0]["factor_br"] is None
    assert rows[0]["qty"] == pytest.approx(300.0)
    assert rows[0]["run_qty"] == pytest.approx(300.0)
    assert rows[0]["run_pm"] == pytest.approx(0.0)


# ── 6. The ledger cells, the undo, the positions payload ─────────────────────

def test_ledger_corp_cells(svc):
    """The corp ledger cells: rights shows the QTY; inplit reads
    OLD → NEW ×fator; the undo labels name the new events."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1000, price=0.30,
        date="2026-01-05")
    r_in = svc.create_tx({"account_id": aid, "ticker": "RAIZ4",
                          "type": "corp", "action": "inplit",
                          "factor": 0.01, "new_ticker": "RAIZ55",
                          "date": "2026-02-01"})
    r_ri = svc.create_tx({"account_id": aid, "ticker": "RAIZ1",
                          "type": "corp", "action": "rights",
                          "quantity": 300, "date": "2026-02-02"})
    assert "inplit" in r_in["undo_label"] and "RAIZ55" in r_in["undo_label"]
    assert "direitos" in r_ri["undo_label"] and "300" in r_ri["undo_label"]

    rows = svc._tx_rows(svc._snapshot(), {aid}, limit=50)[0]
    by_action = {r["action"]: r for r in rows if r["type"] == "corp"}
    assert by_action["inplit"]["factor_br"] == "RAIZ4 → RAIZ55 ×0,01"
    assert by_action["inplit"]["new_ticker"] == "RAIZ55"
    assert by_action["rights"]["qty"] == "300"
    assert by_action["rights"]["factor_br"] == "300"
    assert by_action["rights"]["new_ticker"] is None


def test_undo_restores_inplit(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1000, price=0.30,
        date="2026-01-05")
    r = svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                       "action": "inplit", "factor": 0.01,
                       "new_ticker": "RAIZ55", "date": "2026-02-01"})
    token = r["undo_token"]
    out = svc.undo_mutation(token)
    assert out["ok"], out
    raw = _raw(svc, aid)
    assert raw["RAIZ4"]["qty"] == pytest.approx(1000.0)   # the move undone
    assert "RAIZ55" not in raw


def test_positions_payload_after_inplit(svc):
    """The positions() row for the new ticker: qty/PM/custo formatted,
    the origin gone (flat tickers don't ship)."""
    _, aid = _seed(svc)
    svc._test_quotes["RAIZ55"] = 30.0
    svc._test_refdates["RAIZ55"] = "2026-11-21"
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    rep = svc.positions("all")
    tickers = {r["ticker"] for r in rep["positions"]}
    assert tickers == {"RAIZ55"}
    row = rep["positions"][0]
    assert row["raw_qty"] == pytest.approx(10_000.0)
    assert row["pm"] == "30,00"
    assert row["cost"] == "R$ 300.000,00"
