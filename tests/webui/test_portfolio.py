"""tests/webui/test_portfolio.py — the Carteira core (the money engine
behind every number the portfolio page shows).

The PortfolioService regression spine — one test per confirmed finding,
HAND-COMPUTED values throughout (a refactor that changes any number here
fails before the user's portfolio does). Absorbed from the three
per-release suites (engine / v1.22.3 / v1.22.4), grouped by area:

  1. THE MONEY ENGINE (the v1.22.1 adversarial wave) — shorts count in
     the totals (B109), flip-fee splits on both sides, same-second seq
     replay, NaN/±inf rejected at the boundary, corrupt-store quarantine
     + self-heal, the zero-sell rules, the cross-user move block (B125),
     mixed long+short → PM "—", parseBr, short warnings on edit/delete,
     and the never-traded ticker that no longer defeats the quote cache.
  2. MEMOIZATION + STORE RECONCILIATION (v1.22.3 roadmap 8) — the replay
     memo invalidates on mutation, the published quoteset is immutable,
     1e999 quantities / no-op factors quarantine as corruption, string
     numbers normalize.
  3. THE LEDGER (v1.22.3 roadmap 7 + the v1.22.4 keystroke fix) —
     newest-last paging, the filter set, page-1 + tx_total riding
     positions(), and the ticker filter as a case-insensitive PREFIX.
  4. UNDO / EXPORT / RESTORE (v1.22.3 roadmap 7) — tokens restore
     (same id/seq on delete-undo), one-shot, round-trips, garbage
     refused with the store untouched.
  5. ALERTS (v1.22.3 roadmap 6) — CRUD, one-per-(ticker, op)
     replacement, live trigger evaluation, 404 on missing.
  6. THE POSITIONS PAYLOAD (v1.22.3 roadmap 7) — gross long/short
     exposure cards only when a short exists, the stale-quote date flag.
  7. BOOT META + HEADER FALLBACK (v1.22.4) — the backfill targets
     incomplete metadata only (one staggered pass); the company header
     survives a total DB miss.
  8. THE HTTP SURFACE — delete-not-found 404 (was a TypeError → 500),
     the comprehensive CSRF guard (Origin 403 · Sec-Fetch-Site 403 ·
     text/plain 400 · same-origin 200 — the v1.22.3 re-verification on
     the new routes folded into ONE test), the logs that no longer
     capture themselves (B127), and the new endpoints.

Run:  python -m pytest tests/webui/test_portfolio.py -v
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import webui.services.portfolio as pfmod
from webui.services.portfolio import PortfolioService
from tests.webui.conftest import (  # noqa: F401
    _fake_quotes_factory, _seed, _tx,
)


# ── 1. The money engine (the v1.22.1 adversarial wave) ──────────────────────

def test_short_counts_in_totals(svc):
    """Short 100 PETR4 @ 38,00; quote 34,20 → cost −R$ 3.800,00,
    value −R$ 3.420,00, lucro +R$ 380,00 (+10,00%) — and the totals in
    positions() must equal directory()'s (the old >=0 filter dropped the
    negative value while keeping the cost: Patrimônio R$ 0,00 / +100%)."""
    _, aid = _seed(svc)
    svc._test_quotes["PETR4"] = 34.20
    r = _tx(svc, aid, type="sell", quantity=100, price=38.0)
    assert r["ok"], r

    p = svc.positions(f"account:{aid}")
    assert p["status"] == "ok"
    row = next(x for x in p["positions"] if x["ticker"] == "PETR4")
    assert row["short"] is True
    assert row["qty"] == "-100"
    assert row["cost"] == "-R$ 3.800,00"
    assert row["value"] == "-R$ 3.420,00"
    assert row["profit"] == "+R$ 380,00"
    assert row["profit_pct"] == "+10,00%"

    # The totals signed-sum: shorts ENTER the Patrimônio (hand: −3.420).
    assert p["totals"]["cost"] == "-R$ 3.800,00"
    assert p["totals"]["value"] == "-R$ 3.420,00"
    assert p["totals"]["profit"] == "+R$ 380,00"
    assert p["kpis"][0]["label"] == "Patrimônio"
    assert p["kpis"][0]["value"] == "-R$ 3.420,00"   # NOT "R$ 0,00"

    # Parity with directory() — the B109 repro was two Lucros on one page.
    d = svc.directory()
    du = next(u for u in d["users"])
    assert du["value"] == "-R$ 3.420,00"
    assert du["profit"] == "+R$ 380,00"


def test_flip_buy_fees_split(svc):
    """short 50@20 + buy 100@10 fees 10 → realizado 495 (cover realizes
    50·(20−10) − 5 fee share), PM 10,10 (the excess fee share enters the
    new long: (50·10 + 5)/50)."""
    _, aid = _seed(svc)
    assert _tx(svc, aid, type="sell", quantity=50, price=20.0)["ok"]
    assert _tx(svc, aid, quantity=100, price=10.0, fees=10.0)["ok"]

    p = svc.positions(f"account:{aid}")
    row = next(x for x in p["positions"] if x["ticker"] == "PETR4")
    assert row["short"] is False
    assert row["qty"] == "50"
    assert row["pm"] == "10,10"
    kpi_realizado = next(k for k in p["kpis"] if k["label"] == "Lucro realizado")
    assert kpi_realizado["value"] == "+R$ 495,00"


def test_flip_sell_fees_all_realized(svc):
    """long 50@10 + sell 100@20 fees 10 → realizado 490 (covered 50·(20−10)
    minus the WHOLE fee — sell fees never enter the short's entry price)
    and the short 50 opens at 20,00 (cost −R$ 1.000,00)."""
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=50, price=10.0)["ok"]
    assert _tx(svc, aid, type="sell", quantity=100, price=20.0, fees=10.0)["ok"]

    p = svc.positions(f"account:{aid}")
    row = next(x for x in p["positions"] if x["ticker"] == "PETR4")
    assert row["short"] is True
    assert row["qty"] == "-50"
    assert row["pm"] == "20,00"
    assert row["cost"] == "-R$ 1.000,00"
    kpi_realizado = next(k for k in p["kpis"] if k["label"] == "Lucro realizado")
    assert kpi_realizado["value"] == "+R$ 490,00"


def test_same_second_seq_order(svc):
    """buy 100@10 · sell 50@15 · buy 50@20, all the same date AND the same
    created_at second: the replay must follow INSERTION order (seq) — the
    sell realizes against PM 10 (50·5 = 250), then the PM blends to 15.
    The pre-v1.22 uuid tiebreak made this coin-flip."""
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=100, price=10.0)["ok"]
    assert _tx(svc, aid, type="sell", quantity=50, price=15.0)["ok"]
    assert _tx(svc, aid, quantity=50, price=20.0)["ok"]

    # Force the same second on every tx (created_at has 1s resolution).
    with svc._lock:
        for t in svc._store["txs"]:
            t["created_at"] = "2026-01-05T10:00:00"

    p = svc.positions(f"account:{aid}")
    row = next(x for x in p["positions"] if x["ticker"] == "PETR4")
    assert row["qty"] == "100"
    assert row["pm"] == "15,00"
    kpi_realizado = next(k for k in p["kpis"] if k["label"] == "Lucro realizado")
    assert kpi_realizado["value"] == "+R$ 250,00"   # 50 · (15 − 10)


@pytest.mark.parametrize("field,bad", [
    ("quantity", "nan"), ("quantity", "NaN"), ("quantity", float("nan")),
    ("quantity", "inf"), ("quantity", float("inf")),
    ("price", float("nan")), ("price", "-Infinity"),
    ("fees", float("nan")),
])
def test_nan_infinity_rejected(svc, field, bad):
    """NaN passed every range check (nan <= 0 is False), persisted as a
    bare NaN token and poisoned the whole account. Rejected at _num()."""
    _, aid = _seed(svc)
    body = {"account_id": aid, "ticker": "PETR4", "type": "buy",
            "quantity": 100, "price": 10.0, "fees": 0.0,
            "date": "2026-01-05"}
    body[field] = bad
    r = svc.create_tx(body)
    assert r["ok"] is False
    assert field in r["errors"]
    # All-or-nothing: nothing was persisted.
    assert svc._snapshot()["txs"] == []


def test_corrupt_store_quarantine_and_selfheal(svc, tmp_path):
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=100, price=10.0)["ok"]
    assert _tx(svc, aid, type="sell", quantity=10, price=11.0)["ok"]  # .bak exists
    path = tmp_path / "webui_portfolio.json"
    assert path.exists()
    assert (tmp_path / "webui_portfolio.json.bak").exists()

    # Corrupt the file on disk. (The explicit utime bumps matter: this
    # suite can write + read inside one filesystem-timestamp tick — the
    # reload is mtime-driven and on coarse-granularity filesystems the
    # ns can collide, including between the two bumps below. NTFS/real
    # disks are fine; tests must not be. Each bump is strictly bigger.)
    bumps = iter(range(1, 10))

    def _bump(p):
        os.utime(p, ns=(p.stat().st_atime_ns,
                        p.stat().st_mtime_ns + next(bumps) * 1_000_000))

    path.write_text("{ this is not json", encoding="utf-8")
    _bump(path)

    # Reads keep serving the LAST GOOD store + the degraded banner.
    st = svc.state()
    assert len(st["users"]) == 1
    assert len(svc._snapshot()["txs"]) == 2
    assert st["store_error"] and "corrompido" in st["store_error"]

    # Writes are refused with a PT-BR 503 — never a silent wipe.
    r = _tx(svc, aid, quantity=5, price=12.0)
    assert r["ok"] is False and r.get("status") == 503

    # The damaged file was quarantined, not overwritten.
    q = list(tmp_path.glob("webui_portfolio.json.corrupt-*"))
    assert len(q) == 1 and "{ this is not json" in q[0].read_text()

    # Self-heal: replace the file with valid JSON (the .bak serves) —
    # the next touch re-parses, clears the error and accepts writes.
    bak = json.loads((tmp_path / "webui_portfolio.json.bak").read_text())
    path.write_text(json.dumps(bak), encoding="utf-8")
    _bump(path)
    st = svc.state()
    assert st["store_error"] is None
    assert _tx(svc, aid, quantity=5, price=12.0)["ok"]


def test_sell_zero_rejected_buy_zero_ok(svc):
    _, aid = _seed(svc)
    r = _tx(svc, aid, quantity=500, price=0.0)
    assert r["ok"], r                                  # bonificação: a BUY at 0
    # [v1.28.5] A SELL at R$ 0,00 is now legal on a zero-cost position
    # (the worthless-rights expiry — PM 0, covered qty → zero realized,
    # the position just leaves). The pre-v1.28.5 hard refusal is gone
    # for THIS case only.
    r = _tx(svc, aid, type="sell", quantity=1, price=0.0)
    assert r["ok"], r
    # …but the guard lives on where it always mattered: a zero sell
    # beyond the position (would open a short at R$ 0,00)…
    r = _tx(svc, aid, type="sell", quantity=99999, price=0.0)
    assert r["ok"] is False and "price" in r["errors"]
    assert "posição" in r["errors"]["price"].lower()
    # …and a zero sell on a COSTFUL position (the whole cost would
    # book as a phantom realized loss — [v1.22] rule, unchanged).
    r = _tx(svc, aid, quantity=100, price=10.0, date="2026-02-01")
    assert r["ok"], r
    r = _tx(svc, aid, type="sell", quantity=1, price=0.0, date="2026-02-02")
    assert r["ok"] is False and "price" in r["errors"]
    # [v1.22.3] The explanation still points to the price rule.
    assert "r$ 0,00" in r["errors"]["price"].lower()


def test_cross_user_move_blocked(svc):
    u1, a1 = _seed(svc)
    u2 = svc.create_user({"name": "Bruno"})
    a2 = svc.create_account({"user_id": u2["user"]["id"], "name": "Outra"})
    assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
    tx_id = svc._snapshot()["txs"][0]["id"]

    r = svc.update_tx(tx_id, {"account_id": a2["account"]["id"]})
    assert r["ok"] is False
    assert "outro usuário" in r["errors"]["account_id"]

    # Same-user move is allowed.
    a3 = svc.create_account({"user_id": u1, "name": "Mesma pessoa"})
    r = svc.update_tx(tx_id, {"account_id": a3["account"]["id"]})
    assert r["ok"], r


def test_mixed_long_short_pm_null(svc):
    """100 long @10 in one account + 60 short @20 in another (same user):
    the blended Σ(qty·pm)/Σqty exists in no broker — PM and Lucro % go
    null (mixed flag); value − cost still sums the per-leg profit."""
    u, _ = _seed(svc)
    a1 = svc.create_account({"user_id": u, "name": "Long"})["account"]["id"]
    a2 = svc.create_account({"user_id": u, "name": "Short"})["account"]["id"]
    assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
    assert _tx(svc, a2, type="sell", quantity=60, price=20.0)["ok"]
    svc._test_quotes["PETR4"] = 34.20

    p = svc.positions("all")
    row = next(x for x in p["positions"] if x["ticker"] == "PETR4")
    assert row["mixed"] is True
    assert row["pm"] is None
    assert row["profit_pct"] is None
    assert row["qty"] == "40"
    assert row["cost"] == "-R$ 200,00"          # 100·10 − 60·20
    assert row["value"] == "R$ 1.368,00"        # 40 · 34,20
    assert row["profit"] == "+R$ 1.568,00"      # 1368 − (−200)


def test_parse_br_dot_decimal(svc):
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=100, price="3.65")["ok"]
    assert svc._snapshot()["txs"][0]["price"] == pytest.approx(3.65)
    assert _tx(svc, aid, type="sell", quantity=10, price="1.234")["ok"]
    assert svc._snapshot()["txs"][1]["price"] == pytest.approx(1234.0)
    assert _tx(svc, aid, type="sell", quantity=10, price="1.234,56")["ok"]
    assert svc._snapshot()["txs"][2]["price"] == pytest.approx(1234.56)


def test_short_warning_on_edit_and_delete(svc):
    """The warning fires when a mutation makes a NEW transaction cross
    zero — an edit that deepens a sell into a short, or a delete that
    removes the buy behind a partial sell."""
    # EDIT: sell 50 → 150 crosses zero → warning.
    _, aid = _seed(svc)
    assert _tx(svc, aid, quantity=100, price=10.0)["ok"]
    sell = _tx(svc, aid, type="sell", quantity=50, price=20.0)
    assert sell["ok"]
    r = svc.update_tx(sell["tx"]["id"], {"quantity": 150})
    assert r["ok"] is True
    assert r.get("warnings"), "deepening the sell into a short must warn"
    assert "descoberto" in r["warnings"][0]

    # DELETE: removing the buy behind a partial sell reopens the short.
    _, aid2 = _seed(svc, account="Outra")
    buy = _tx(svc, aid2, quantity=100, price=10.0)
    assert buy["ok"]
    assert _tx(svc, aid2, type="sell", quantity=50, price=20.0)["ok"]
    r = svc.delete_tx(buy["tx"]["id"])
    assert r["ok"] is True
    assert r.get("warnings"), "deleting the buy must warn about the short"
    assert "descoberto" in r["warnings"][0]


def test_missing_ticker_does_not_defeat_cache(svc):
    _, aid = _seed(svc)
    svc._test_quotes["PETR4"] = 34.20           # XYZZ4: no quote, ever
    assert _tx(svc, aid, ticker="PETR4", quantity=10, price=10.0)["ok"]
    assert _tx(svc, aid, ticker="XYZZ4", quantity=10, price=1.0)["ok"]

    svc.positions("all")                        # queries once (both tickers)
    svc.positions("all")                        # within TTL: NO re-query
    assert len(svc._test_calls) == 1, svc._test_calls
    assert set(svc._test_calls[0]) == {"PETR4", "XYZZ4"}


# ── 2. Replay memoization + store reconciliation (v1.22.3 roadmap 8) ────────

def test_memo_invalidates_on_mutation(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0)
    snap = svc._snapshot()
    txs = [t for t in snap["txs"] if t["account_id"] == aid]
    first = svc._replay_for(aid, txs)[0]["PETR4"]
    rev_before = svc._rev
    # second read: memo hit, same numbers, rev unchanged
    again = svc._replay_for(aid, txs)[0]["PETR4"]
    assert again["qty"] == first["qty"]
    assert svc._rev == rev_before
    # mutation → new rev → new answer
    _tx(svc, aid, quantity=50, price=12.0, date="2026-03-01")
    assert svc._rev == rev_before + 1
    snap = svc._snapshot()
    txs = [t for t in snap["txs"] if t["account_id"] == aid]
    after = svc._replay_for(aid, txs)[0]["PETR4"]
    assert after["qty"] == pytest.approx(150.0)


def test_quoteset_is_immutable(svc):
    svc._refresh_quotes({"PETR4"})
    published = svc._quotes
    assert published is not None
    with pytest.raises(TypeError):
        published["HACK"] = {"close": 1.0}      # MappingProxyType: no write


def test_store_with_inf_quantity_quarantines(svc, tmp_path):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=10, price=2.0)
    path = pfmod._portfolio_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["txs"][0]["quantity"] = 1e999            # json → inf
    path.write_text(json.dumps(data), encoding="utf-8")
    svc._loaded_mtime = None                      # force the reload
    res = svc.positions("all")
    # degraded: reads serve the last good store, writes refused
    assert svc._load_error is not None
    assert res["status"] == "ok"                  # last-good reads live on
    r = _tx(svc, aid, quantity=1, price=1.0)
    assert not r["ok"] and r.get("status") == 503


def test_store_string_numbers_normalize(svc, tmp_path):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=10, price=2.0)
    path = pfmod._portfolio_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["txs"][0]["quantity"] = "77.5"           # a hand edit left a string
    path.write_text(json.dumps(data), encoding="utf-8")
    svc._loaded_mtime = None
    snap = svc._snapshot()                          # triggers the reload
    assert snap["txs"][0]["quantity"] == 77.5     # canonical float now


def test_store_bad_factor_is_corruption(svc, tmp_path):
    _, aid = _seed(svc)
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-01-05"})
    path = pfmod._portfolio_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    corp = next(t for t in data["txs"] if t["type"] == "corp")
    corp["factor"] = 1.0                          # a no-op factor hand-planted
    path.write_text(json.dumps(data), encoding="utf-8")
    svc._loaded_mtime = None
    svc._snapshot()                                # triggers the reload
    assert svc._load_error is not None            # quarantined, not loaded


# ── 3. The ledger — pagination + filters + the prefix ticker filter ─────────

def test_txs_pagination(svc):
    _, aid = _seed(svc)
    for i in range(7):
        _tx(svc, aid, quantity=i + 1, price=10.0,
            date=f"2026-01-{i + 1:02d}")
    p1 = svc.txs_page("all", page=1, per_page=3)
    assert p1["total"] == 7 and p1["pages"] == 3
    # [v2.0.19] NEWEST-FIRST within the page (the user's ask): the
    # page-1 block is still the newest 3, but flipped — 7, 6, 5.
    assert [r["quantity"] for r in p1["rows"]] == [7.0, 6.0, 5.0]
    p2 = svc.txs_page("all", page=2, per_page=3)
    assert [r["quantity"] for r in p2["rows"]] == [4.0, 3.0, 2.0]
    p3 = svc.txs_page("all", page=3, per_page=3)
    assert [r["quantity"] for r in p3["rows"]] == [1.0]
    p9 = svc.txs_page("all", page=9, per_page=3)
    assert p9["rows"] == []                        # beyond the last page


def test_txs_filters(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=1, price=10.0,
        date="2026-01-05", note="NC 1 · XP")
    _tx(svc, aid, ticker="VALE3", type="sell", quantity=2, price=60.0,
        date="2026-02-10")
    svc.create_tx({"account_id": aid, "ticker": "VALE3", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-03-01"})
    assert svc.txs_page("all", 1, 50, ticker="VALE3")["total"] == 2
    assert svc.txs_page("all", 1, 50, ttype="corp")["total"] == 1
    assert svc.txs_page("all", 1, 50, ttype="sell")["total"] == 1
    assert svc.txs_page("all", 1, 50,
                        date_from="2026-01-10")["total"] == 2
    assert svc.txs_page("all", 1, 50, date_from="2026-01-10",
                        date_to="2026-02-15")["total"] == 1
    assert svc.txs_page("all", 1, 50, query="nc 1")["total"] == 1


def test_txs_price_column_wears_the_band_pill(svc):
    """[v2.0.12] the user's ask: "apply color scheme to table Preço on
    that page" — every priced row ships the shared price-band pill
    ({pill, text, range} — contract.price_pill); a R$ 0,00 bonificação
    and the corp rows carry NO pill (no band for a zero / no price)."""
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=1, price=38.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="MELI34", quantity=1, price=800.0,
        date="2026-01-06")
    svc.create_tx({"account_id": aid, "ticker":"PETR4", "type": "buy",
                   "quantity": 2, "price": 0.0, "fees": 0.0,
                   "date": "2026-01-07"})
    rows = {r["id"]: r for r in svc.txs_page("all", 1, 50)["rows"]}
    by_px = {r["price"]: r for r in rows.values()}
    # the R$ 38 band (30-40 Alta) and the BDR overflow violet (500-1000)
    assert by_px["38,00"]["price_pill"]["pill"] == "#c8e6c9"
    assert by_px["38,00"]["price_pill"]["range"] == "30 ≤ X < 40 — Alta"
    assert by_px["800,00"]["price_pill"]["pill"] == "#6d28d9"
    # the R$ 0,00 bonificação: no pill to color
    zero = next(r for r in rows.values() if r["zero"])
    assert zero["price_pill"] is None
    # corp rows ride the same None contract
    svc.create_tx({"account_id": aid, "ticker": "PETR4", "type": "corp",
                   "action": "split", "factor": 2.0, "date": "2026-03-01"})
    corp = next(r for r in svc.txs_page("all", 1, 50, ttype="corp")["rows"])
    assert corp["price_pill"] is None


def test_positions_ships_page1_and_total(svc):
    _, aid = _seed(svc)
    for i in range(60):
        _tx(svc, aid, quantity=i + 1, price=10.0,
            date=f"2026-01-{(i % 27) + 1:02d}")
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    p = svc.positions("all")
    assert p["tx_total"] == 60
    assert len(p["txs"]) == 50                    # page-1 seed


def test_txs_ticker_filter_prefix_service_side(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="KLBN4", date="2026-01-10")
    _tx(svc, aid, ticker="KLBN11", date="2026-01-11")
    _tx(svc, aid, ticker="VALE3", date="2026-01-12")
    page = svc.txs_page("all", 1, 50, ticker="kl")
    assert page["total"] == 2               # case-insensitive prefix
    page = svc.txs_page("all", 1, 50, ticker="KLBN4")
    assert page["total"] == 1


def test_txs_ticker_filter_is_prefix(client):
    r = client.post("/api/webui/portfolio/users", json={"name": "Ana"})
    uid = r.json()["user"]["id"]
    r = client.post("/api/webui/portfolio/accounts",
                    json={"user_id": uid, "name": "X"})
    aid = r.json()["account"]["id"]
    for tk in ("KLBN4", "KLBN11", "PETR4"):
        assert client.post("/api/webui/portfolio/txs", json={
            "account_id": aid, "ticker": tk, "type": "buy",
            "quantity": 10, "price": 10.0, "fees": 0.0,
            "date": "2026-02-02"}).json()["ok"]

    # the reported bug: "KL" mid-typing 400'd and wiped the view
    r = client.get("/api/webui/portfolio/txs?ticker=KL")
    assert r.status_code == 200
    j = r.json()
    assert j["total"] == 2
    assert {row["ticker"] for row in j["rows"]} == {"KLBN4", "KLBN11"}

    # one letter still works (prefix), full ticker narrows to one
    assert client.get("/api/webui/portfolio/txs?ticker=K").json()["total"] == 2
    assert client.get(
        "/api/webui/portfolio/txs?ticker=KLBN4").json()["total"] == 1
    assert client.get(
        "/api/webui/portfolio/txs?ticker=KLBN11").json()["total"] == 1

    # garbage is still refused — but as JSON
    r = client.get("/api/webui/portfolio/txs?ticker=K%21")
    assert r.status_code == 400
    assert r.json()["_error"] == "Ticker inválido."


# ── 4. Undo / export / restore (v1.22.3 roadmap 7) ───────────────────────────

def test_undo_create_update_delete(svc):
    _, aid = _seed(svc)
    # create → undo removes
    r = _tx(svc, aid, quantity=100, price=10.0)
    token = r["undo_token"]
    assert r["undo_label"]
    assert svc.undo_mutation(token)["ok"]
    assert svc._snapshot()["txs"] == []
    # update → undo restores the previous fields
    r = _tx(svc, aid, quantity=100, price=10.0)
    r2 = svc.update_tx(r["tx"]["id"], {"price": 99.0})
    assert r2["ok"], r2
    assert svc.undo_mutation(r2["undo_token"])["ok"]
    snap = svc._snapshot()
    assert snap["txs"][0]["price"] == 10.0
    # delete → undo re-inserts with the SAME id
    tx_id = snap["txs"][0]["id"]
    seq = snap["txs"][0]["seq"]
    r3 = svc.delete_tx(tx_id)
    assert svc.undo_mutation(r3["undo_token"])["ok"]
    snap = svc._snapshot()
    assert snap["txs"][0]["id"] == tx_id
    assert snap["txs"][0]["seq"] == seq
    # one-shot
    assert svc.undo_mutation(r3["undo_token"])["ok"] is False


def test_export_restore_roundtrip(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0)
    svc.add_alert({"ticker": "PETR4", "op": "above", "price": 12.0})
    exported = svc.export_store()
    assert exported["users"] and exported["txs"] and exported["alerts"]
    # wipe by hand (simulate a disaster) and restore
    svc._store = pfmod._empty_store()
    svc._save()
    assert svc._snapshot()["txs"] == []
    res = svc.restore_store(exported)
    assert res["ok"], res
    assert res["counts"]["txs"] == 1
    snap = svc._snapshot()
    assert snap["alerts"][0]["ticker"] == "PETR4"


def test_restore_garbage_refused(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=5, price=5.0)
    res = svc.restore_store({"users": "garbage", "txs": []})
    assert not res["ok"]
    assert len(svc._snapshot()["txs"]) == 1       # nothing changed


# ── 5. Alerts (v1.22.3 roadmap 6) ────────────────────────────────────────────

def test_alerts_crud_and_trigger(svc):
    _, aid = _seed(svc)
    r = svc.add_alert({"ticker": "PETR4", "op": "above", "price": 9.0})
    assert r["ok"], r
    # one alert per (ticker, op) — the second replaces the first
    r2 = svc.add_alert({"ticker": "PETR4", "op": "above", "price": 15.0})
    assert r2["ok"]
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None                 # drop the memo so the fake reloads
    svc._quotes_seen = set()
    st = svc.alerts_status()
    alerts = [a for a in st["alerts"] if a["ticker"] == "PETR4"]
    assert len(alerts) == 1
    assert alerts[0]["price"] == 15.0
    assert alerts[0]["triggered"] is False          # 10 < 15
    # a below alert triggers at 10
    svc.add_alert({"ticker": "PETR4", "op": "below", "price": 11.0})
    st = svc.alerts_status()
    below = [a for a in st["alerts"] if a["op"] == "below"]
    assert below[0]["triggered"] is True
    # delete + 404
    assert svc.delete_alert(below[0]["id"])["ok"]
    assert svc.delete_alert(below[0]["id"])["ok"] is False


# ── 6. The positions payload (v1.22.3 roadmap 7) ─────────────────────────────

def test_gross_exposure_and_stale_quote_flag(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VALE3", type="sell", quantity=50, price=60.0,
        date="2026-01-06")            # short VALE3
    svc._test_quotes.update({"PETR4": 10.0, "VALE3": 20.0})
    # VALE3's last session is OLDER than PETR4's → stale flag + own date
    svc._test_refdates.update({"PETR4": "2026-11-21",
                               "VALE3": "2026-11-14"})
    svc._quotes = None
    svc._quotes_seen = set()
    p = svc.positions("all")
    assert p["totals"]["gross_long"] == "R$ 1.000,00"
    assert p["totals"]["gross_short"] == "R$ 1.000,00"
    labels = {k["label"] for k in p["kpis"]}
    assert "Exposição long" in labels and "Exposição short" in labels
    vale = next(r for r in p["positions"] if r["ticker"] == "VALE3")
    assert vale["stale_quote"] is True
    assert vale["quote_date"] == "2026-11-14"
    petr = next(r for r in p["positions"] if r["ticker"] == "PETR4")
    assert petr["stale_quote"] is False


def test_exposure_cards_absent_when_long_only(svc):
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0)
    svc._test_quotes["PETR4"] = 10.0
    svc._test_refdates["PETR4"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    p = svc.positions("all")
    labels = {k["label"] for k in p["kpis"]}
    assert "Exposição long" not in labels


# ── 7. Boot meta backfill + the header fallback (v1.22.4) ────────────────────

def test_backfill_targets_incomplete_meta(tmp_path, monkeypatch):
    import time as _time
    from core.config import cfg
    # [v1.28.8] monkeypatch, never a bare assignment — the direct
    # `cfg.memory_root =` leaked past pytest's revert and broke every
    # LATER test that resolves a DB through cfg (the ddm/focus suite
    # run after tests/webui saw a deleted tmp_path and its dashboard
    # degraded to empty tabs — the order-dependence v1.28.7 killed in
    # tests/webui, same disease).
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    monkeypatch.setattr(pfmod, "_quotes_for", _fake_quotes_factory({}, {}))
    svc = PortfolioService()
    # Two incomplete tickers + one complete — record the spawn calls.
    calls: list[str] = []
    monkeypatch.setattr(svc, "_spawn_meta_refresh", calls.append)
    svc._store["tickers"] = {
        "KLBN4": {"name": "Klabin", "sector": "", "updated_at": ""},
        "MBRF3": {"name": "", "sector": "", "updated_at": ""},
        "PETR4": {"name": "Petro", "sector": "Petróleo", "updated_at": ""},
    }
    svc._save()                     # persist — a missing file wipes to empty
    svc._meta_backfill_done = False
    svc._snapshot()
    # The sequencer staggers its spawns (0,35s apart) — poll for both
    # instead of racing the daemon thread.
    deadline = _time.monotonic() + 5.0
    while _time.monotonic() < deadline:
        if len(calls) >= 2:
            break
        _time.sleep(0.05)
    assert sorted(calls) == ["KLBN4", "MBRF3"]   # complete one skipped
    svc._snapshot()                               # once per process
    assert len(calls) == 2


def test_header_survives_total_db_miss(monkeypatch):
    monkeypatch.setattr("data_sources.cvm._db.fca_db_path",
                        lambda: Path("/nonexistent/fca.db"))
    monkeypatch.setattr("data_sources.cvm._db.cad_db_path",
                        lambda: Path("/nonexistent/cad.db"))
    monkeypatch.setattr("data_sources.cvm._db.bridge_db_path",
                        lambda: Path("/nonexistent/bridge.db"))
    from skills.cvm._shared_report.company_header import build_company_header
    h = build_company_header("ZZZZ4")
    assert isinstance(h, dict)
    assert h.get("sector", "") == ""          # empty, not a crash


# ── 8. The HTTP surface — 404s, CSRF, logs, the new endpoints ────────────────

def test_http_delete_not_found_is_404(client):
    """The _bad(status=) TypeError made every delete-not-found a 500."""
    r = client.delete("/api/webui/portfolio/txs/deadbeef01")
    assert r.status_code == 404
    assert r.json() == {"ok": False, "_error": "Transação não encontrada."}


def test_http_csrf_guard(client):
    """ONE comprehensive CSRF audit (the engine's v1.22 test + the
    v1.22.3 re-verification on the NEW routes, folded together): every
    cross-site trigger is refused BEFORE any handler runs, and the
    same-origin JSON reaches the handler."""
    B = "/api/webui/portfolio"
    # Cross-site origin → 403, PT-BR, before any handler runs.
    r = client.post(B + "/users", json={"name": "evil"},
                    headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert "entre sites" in r.json()["_error"]
    # text/plain body (the CORS-simple content type that skips the
    # preflight) → rejected before parsing.
    r = client.post(B + "/users", content='{"name": "x"}',
                    headers={"Content-Type": "text/plain"})
    assert r.status_code == 400
    assert "JSON" in r.json()["_error"]
    # Same-origin JSON reaches the handler and succeeds.
    r = client.post(B + "/users", json={"name": "Legítimo"})
    assert r.status_code == 200 and r.json()["ok"] is True
    # Sec-Fetch-Site: cross-site (the v1.22.3 variants, on the new
    # mutation routes — alerts + undo) → 403, the store untouched.
    r = client.post(B + "/alerts",
                    headers={"Content-Type": "application/json",
                             "Sec-Fetch-Site": "cross-site"},
                    json={"ticker": "PETR4", "op": "above", "price": 1.0})
    assert r.status_code == 403
    r = client.post(B + "/undo",
                    headers={"Content-Type": "application/json",
                             "Sec-Fetch-Site": "cross-site"},
                    json={"token": "abc123"})
    assert r.status_code == 403


def test_http_logs_do_not_capture_themselves(client):
    """B127: every drawer poll used to append 'GET /api/webui/logs → 200'
    to the log it was reading — watching the log spammed the log."""
    client.get("/api/webui/logs")
    client.get("/api/webui/logs")
    r = client.get("/api/webui/logs")
    assert r.status_code == 200
    for e in r.json()["entries"]:
        assert "GET /api/webui/logs" not in e["message"], e


def test_http_new_endpoints(client):
    H = {"Content-Type": "application/json"}
    # seed via the API
    r = client.post("/api/webui/portfolio/users", headers=H,
                    json={"name": "Ana"})
    uid = r.json()["user"]["id"]
    r = client.post("/api/webui/portfolio/accounts", headers=H,
                    json={"user_id": uid, "name": "XP"})
    aid = r.json()["account"]["id"]
    r = client.post("/api/webui/portfolio/txs", headers=H, json={
        "account_id": aid, "ticker": "PETR4", "type": "buy",
        "quantity": 100, "price": 10.0, "date": "2026-01-05"})
    assert r.status_code == 200
    undo_tok = r.json()["undo_token"]

    # undo via HTTP
    r = client.post("/api/webui/portfolio/undo", headers=H,
                    json={"token": undo_tok})
    assert r.status_code == 200 and r.json()["ok"]
    r = client.post("/api/webui/portfolio/undo", headers=H,
                    json={"token": undo_tok})
    assert r.status_code == 404
    # the undo removed the tx — bring the book back for the rest
    r = client.post("/api/webui/portfolio/txs", headers=H, json={
        "account_id": aid, "ticker": "PETR4", "type": "buy",
        "quantity": 100, "price": 10.0, "date": "2026-01-05"})
    assert r.status_code == 200

    # txs endpoint + filters via HTTP
    r = client.get("/api/webui/portfolio/txs?scope=all&ticker=VALE3")
    assert r.status_code == 200 and r.json()["total"] == 0
    r = client.get("/api/webui/portfolio/txs?scope=all&page=0&per_page=99999")
    assert r.status_code == 200                    # clamped, never a 500
    r = client.get("/api/webui/portfolio/txs?scope=bogus")
    assert r.status_code == 400
    r = client.get("/api/webui/portfolio/txs?scope=all&type=weird")
    assert r.status_code == 400

    # alerts via HTTP
    r = client.post("/api/webui/portfolio/alerts", headers=H,
                    json={"ticker": "PETR4", "op": "above", "price": 5.0})
    assert r.status_code == 200
    r = client.get("/api/webui/portfolio/alerts")
    assert r.json()["ok"] and len(r.json()["alerts"]) == 1

    # export/restore via HTTP
    r = client.get("/api/webui/portfolio/export")
    store = r.json()
    assert store["users"]
    r = client.post("/api/webui/portfolio/restore", headers=H, json=store)
    assert r.status_code == 200 and r.json()["ok"]

    # simulate via HTTP (nothing written)
    r = client.post("/api/webui/portfolio/simulate", headers=H, json={
        "scope": "all",
        "trades": [{"ticker": "PETR4", "type": "sell",
                    "quantity": 10, "price": 11.0}]})
    assert r.status_code == 200 and r.json()["ok"]
    r = client.post("/api/webui/portfolio/simulate", headers=H,
                    json={"scope": "all", "trades": "nope"})
    assert r.status_code == 400

    # scope validation on every new GET
    for path in ("/proventos", "/performance", "/allocation",
                 "/position-detail"):
        r = client.get(f"/api/webui/portfolio{path}?scope=bad")
        assert r.status_code == 400, path


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the external-review suites' core-store
# tests move here: the v2.0.9 FUNDS CRUD roundtrip (the total-return
# round's movements engine).
# ═════════════════════════════════════════════════════════════════════════════


def test_funds_crud_roundtrip(svc):
    """[v2.0.9] the aporte/retirada CRUD: validation (bad kind / zero
    amount / future date / bad account), create → edit → delete, the
    undo tokens riding every mutation."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=10, price=5.0, date="2026-01-05")
    # validation: bad kind / zero amount / future date / bad account
    bad = svc.create_fund({"account_id": aid, "kind": "loan",
                           "date": "2026-01-02", "amount": 100.0})
    assert not bad["ok"] and "kind" in bad["errors"]
    bad = svc.create_fund({"account_id": aid, "kind": "deposit",
                          "date": "2026-01-02", "amount": 0})
    assert not bad["ok"] and "amount" in bad["errors"]
    bad = svc.create_fund({"account_id": aid, "kind": "deposit",
                          "date": "2099-01-02", "amount": 100.0})
    assert not bad["ok"] and "date" in bad["errors"]
    bad = svc.create_fund({"account_id": "nope", "kind": "deposit",
                          "date": "2026-01-02", "amount": 100.0})
    assert not bad["ok"] and "account_id" in bad["errors"]
    # create → edit → delete (the undo tokens ride every mutation)
    r = svc.create_fund({"account_id": aid, "kind": "deposit",
                         "date": "2026-01-02", "amount": 500.0,
                         "note": "teste"})
    assert r["ok"] and r["undo_token"]
    fid = r["fund"]["id"]
    e = svc.update_fund(fid, {"amount": 750.0, "kind": "withdraw"})
    assert e["ok"] and e["fund"]["amount"] == 750.0
    assert e["fund"]["kind"] == "withdraw"
    d = svc.delete_fund(fid)
    assert d["ok"]
    from webui.services.portfolio_perf import funds_report
    rep = funds_report("all")
    assert rep["ok"] and rep["movements"] == []


# ── [v2.0.18] the review-round additions ──────────────────────────────────

def test_overview_warms_inplit_destination_quotes(svc):
    """[v2.0.18] THE USER'S BUG REPORT: "i added funds and insplit from
    RAIZ4 into RAIZ55 to one of my ⭐ Exibir esta conta no Painel —
    eversince, data on painel for this account is blank". The replayed
    positions live on the NEW code (RAIZ55) but the overview warmer read
    only the tx ``ticker`` field (RAIZ4) — the new code's quote was
    never fetched, ``complete`` went False and the account's cells
    rendered blank. The destination codes join the warm set."""
    uid, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    assert svc.create_tx({"account_id": aid, "ticker": "RAIZ4",
                          "type": "corp", "action": "inplit",
                          "factor": 0.01, "new_ticker": "RAIZ55",
                          "date": "2026-02-01"})["ok"]
    # the account on the Painel (⭐ Exibir esta conta)
    a = svc.update_account(aid, {"watch": True})
    assert a["ok"], a
    # the quote the OLD warmer never fetched: RAIZ55 @ 3,00
    svc._test_quotes.update({"RAIZ55": 3.00})
    svc._test_refdates["RAIZ55"] = "2026-11-21"
    svc._quotes = None
    svc._quotes_seen = set()
    rep = svc.overview()
    assert rep["has_data"]
    acc = rep["groups"][0]["accounts"][0]
    # 10.000 RAIZ55 × 3,00 = R$ 30.000,00 — NO blank cells
    assert acc["value"] == "R$ 30.000,00"
    assert acc["profit"] is not None
    assert acc["profit_pct"] is not None


def test_overview_watch_columns_payload(svc, monkeypatch):
    """[v2.0.18] The ⭐ COLUMN manager: the payload carries the resolved
    home.watch_columns order + the catalog, every row carries the NEW
    Fech. Anterior / Abertura fields, and a stored subset reorders the
    table (the client renders from the list)."""
    import webui.services.portfolio as pfmod
    uid, aid = _seed(svc)
    assert svc.add_watch({"ticker": "PETR4"})["ok"]
    # the quotes_for fake with prev_close/open (the ⭐ columns' data)
    def _fake(tickers):
        return {"status": "ok", "session_date": "2026-11-21",
                "symbols": [
                    {"ticker": t, "close": 40.87, "prev_close": 40.38,
                     "open": 40.50, "variation_pct": 1.21,
                     "name": "PETROBRAS", "bdi_code": 2,
                     "day_high": 41.00, "day_low": 40.20}
                    for t in tickers if t == "PETR4"]}
    monkeypatch.setattr(pfmod, "_quotes_for", _fake)
    svc._quotes = None
    svc._quotes_seen = set()
    rep = svc.overview()
    # the default order — Fech. Anterior + Abertura ride right after Preço
    assert rep["watch_columns"] == [
        "ticker", "name", "sector", "price", "prev_close", "open",
        "low_day", "high_day", "variation", "low_52", "high_52", "var_52"]
    titles = [c["title"] for c in rep["watch_column_catalog"]]
    assert titles[4] == "Fech. Anterior" and titles[5] == "Abertura"
    row = next(r for r in rep["tickers"] if r["ticker"] == "PETR4")
    assert row["prev_close"] == "R$ 40,38"
    assert row["open"] == "R$ 40,50"
    # a stored subset reorders + drops columns (the ⚙️ box's flow)
    from webui.services.settings import settings_service
    assert settings_service().update({"home.watch_columns": [
        "ticker", "open", "price"]})["ok"]
    rep2 = svc.overview()
    assert rep2["watch_columns"] == ["ticker", "open", "price"]
    # an unknown key drops at read; the empty list falls back to the
    # catalog's own order (the table always renders)
    assert settings_service().update({"home.watch_columns": [
        "nope", "price"]})["ok"]
    assert svc.overview()["watch_columns"] == ["price"]
    assert settings_service().update({"home.watch_columns": []})["ok"]
    assert svc.overview()["watch_columns"][0] == "ticker"


# ── [v2.0.19] the YOC 12m column + the watch fundamentals map ─────────────────

def test_positions_yoc_12m_column(svc, monkeypatch):
    """The Posições YOC 12m: the last 12 months' proventos ÷ the
    position's cost, with the yield-ladder chip; the phantom-,00 qty
    fix rides the same row."""
    import webui.services.portfolio_provents as pp
    from datetime import date as _d, timedelta as _td
    import math
    _, aid = _seed(svc)
    # an inplit-ish factor residue: 3300 × 1.0000000000002
    _tx(svc, aid, quantity=3300.0000000002, price=10.0, date="2024-01-05")
    recent = (_d.today() - _td(days=10)).isoformat()
    old = (_d.today() - _td(days=400)).isoformat()
    from tests.webui.conftest import _fake_events
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": recent, "pay_date": recent, "rate": 1.0,
         "type": "Dividendo"},          # +3.300, inside the 12m window
        {"ex_date": old, "pay_date": old, "rate": 2.0,
         "type": "Dividendo"},          # +6.600, outside
    ]})
    svc._test_quotes["PETR4"] = 33.0
    pp._RECV12_CACHE.clear()
    rep = svc.positions("all")
    row = next(r for r in rep["positions"] if r["ticker"] == "PETR4")
    assert row["received_12m"] == pytest.approx(3300.0, abs=0.01)
    # YOC 12m = 3.300 ÷ (3.300 × 10) = 0,10 → +10%
    assert row["yoc_12m"] == pytest.approx(0.10, abs=0.001)
    assert row["yoc_12m_br"] == "+10,00%"
    assert row["received_12m_br"] == "R$ 3.300,00"
    assert row["yoc_12m_chip"]                # the yield ladder
    # the phantom ,00 is GONE (round-tolerance qty)
    assert row["qty"] == "3.300"


def test_overview_watch_rows_carry_raws_and_currency(svc, monkeypatch):
    """[v2.0.20] The ⭐ rows ship a RAW numeric per sortable column (the
    click-sort reads numbers — sorting the PT-BR strings was the
    transações bug's exact class) and the Preço carries the currency
    ("R$ 40,87", the user's ask — adaptive decimals kept)."""
    import webui.services.portfolio as pfmod
    uid, aid = _seed(svc)
    assert svc.add_watch({"ticker": "PETR4"})["ok"]
    def _fake(tickers):
        return {"status": "ok", "session_date": "2026-11-21",
                "symbols": [
                    {"ticker": t, "close": 40.87, "prev_close": 40.38,
                     "open": 40.50, "variation_pct": 1.21,
                     "name": "PETROBRAS", "bdi_code": 2,
                     "day_high": 41.00, "day_low": 40.20,
                     "trade_count": 88000}
                    for t in tickers if t == "PETR4"]}
    monkeypatch.setattr(pfmod, "_quotes_for", _fake)
    svc._quotes = None
    svc._quotes_seen = set()
    rep = svc.overview()
    row = next(r for r in rep["tickers"] if r["ticker"] == "PETR4")
    # the currency rides the Preço
    assert row["price"] == "R$ 40,87"
    # the raws the click-sort reads (numbers, not PT-BR strings)
    assert row["price_raw"] == 40.87
    assert row["prev_close_raw"] == 40.38
    assert row["open_raw"] == 40.50
    assert row["low_day_raw"] == 40.20
    assert row["high_day_raw"] == 41.00
    assert row["variation_raw"] == 1.21


def test_watch_fundamentals_lazy_map(svc, monkeypatch):
    """The ⭐ fundamentals map: 14 formatted ratios per watchlist
    ticker, memoized; a ticker the ratios walk can't serve rides its
    _error (the client renders "—" with the honest tooltip)."""
    assert svc.add_watch({"ticker": "PETR4"})["ok"]
    assert svc.add_watch({"ticker": "VALE3"})["ok"]

    class _VS:
        def _ratios(self, tk):
            if tk == "PETR4":
                return {"p_l": 8.5, "lpa": 2.31, "p_vpa": 1.9, "vpa": 10.3,
                        "roe": 0.21, "roa": 0.08, "roic": 0.13,
                        "net_margin": 0.17, "ebitda_margin": 0.32,
                        "dividend_yield": 0.075, "dpa": 1.23,
                        "current_ratio": 1.8, "cash_ratio": 0.9,
                        "net_debt_ebitda": 0.4, "price_date": "2026-11-20"}
            return {"_error": "Preço indisponível — sem cotação"}

    import webui.services.portfolio as pfmod
    import webui.services.valuation as valmod
    monkeypatch.setattr(valmod, "ValuationService", _VS)
    pfmod._FUND_MEMO.clear()
    out = svc.watch_fundamentals()
    assert out["ok"]
    petr = out["tickers"]["PETR4"]
    # [v2.0.20] the cells are {text, raw, chip} objects now — the raw
    # feeds the ⭐ table's click-sort, the chip is the user's own
    # Google-Sheets ladder (the same schemes the Comparação grid wears).
    assert petr["pl"]["text"] == "8,50" and petr["pl"]["raw"] == 8.5
    assert petr["pl"]["chip"]["bg"]
    assert petr["lpa"]["text"] == "R$ 2,31"
    assert petr["p_vp"]["text"] == "1,90"
    assert petr["roe"]["text"] == "21,00%" and petr["roe"]["raw"] == 0.21
    assert petr["m_liq"]["text"] == "17,00%"
    assert petr["dy"]["text"] == "7,50%" and petr["dy"]["chip"]["bg"]
    assert petr["liq_corr"]["text"] == "1,80" and petr["liq_corr"]["raw"] == 1.8
    assert petr["dl_ebitda"]["text"] == "0,40" and petr["dl_ebitda"]["raw"] == 0.4
    vale = out["tickers"]["VALE3"]
    assert "_error" in vale
    assert vale.get("pl") is None


# ═══ [v2.1.1] THE "DARF LIQUIDADO" REGISTRY (the user's ask) ══════════════════


def test_v211_darf_paid_registry_roundtrip(client):
    """The user's ask ("have on carteira a way to set that those old
    ones were paid"): the per-user per-month toggle persists in the
    store, rides the /ir payload as darf_paid, and its own undo
    (paid=False) removes it. A month WITHOUT a DARF refuses the flag
    (the registry marks payments of actual obligations, not notes)."""
    r = client.post("/api/webui/portfolio/users", json={"name": "Ana"})
    uid = r.json()["user"]["id"]
    r = client.post("/api/webui/portfolio/accounts",
                    json={"user_id": uid, "name": "X"})
    aid = r.json()["account"]["id"]
    for body in (
        {"account_id": aid, "ticker": "PETR4", "type": "buy",
         "quantity": 1000, "price": 20.0, "fees": 0.0, "date": "2026-01-05"},
        {"account_id": aid, "ticker": "PETR4", "type": "sell",
         "quantity": 1000, "price": 25.0, "fees": 0.0, "date": "2026-02-10"},
    ):
        assert client.post("/api/webui/portfolio/txs", json=body).json()["ok"]

    ir = client.get("/api/webui/portfolio/ir").json()
    month = next(m for u in ir["users"] for m in u["months"]
                 if m["darfs"])
    assert month["darf_paid"] is False          # nothing marked yet

    # a month with NO DARF refuses (nothing to mark)
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": uid, "month": "2026-06",
                          "paid": True})
    assert r.status_code == 400

    # mark the taxed month paid — the /ir payload reads it
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": uid, "month": month["month"],
                          "paid": True})
    assert r.status_code == 200 and r.json()["ok"]
    ir2 = client.get("/api/webui/portfolio/ir").json()
    m2 = next(m for u in ir2["users"] for m in u["months"]
              if m["month"] == month["month"])
    assert m2["darf_paid"] is True

    # the toggle is its own undo
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": uid, "month": month["month"],
                          "paid": False})
    assert r.status_code == 200 and r.json()["ok"]
    ir3 = client.get("/api/webui/portfolio/ir").json()
    m3 = next(m for u in ir3["users"] for m in u["months"]
              if m["month"] == month["month"])
    assert m3["darf_paid"] is False


# ═══ [v2.1.2] THE REGISTRY SURVIVES THE RELOAD (openai 1.1 + mistral L-O1) ══

def test_v212_darf_registry_survives_the_store_reload(tmp_path, monkeypatch):
    """[v2.1.2] Both v2.1.1 reviews PROVED this one: the registry's only
    writer stores the user id as the STRING uuid hex the whole app keys
    on (routes coerce str; set_darf_paid appends it verbatim), but
    _parse_store's guard demanded an INT — every real payment record
    was discarded at the next parse (app restart, any _maybe_reload
    re-read), the ✓ pago mark evaporated and the ⚠️ card re-alarmed on
    paid months. The persistence contract is pinned HERE: mark →
    serialize → re-parse → the payment is still there (the in-memory
    roundtrip test above never re-parses — that is exactly the gap the
    reviews named)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_quotes_for",
                        lambda tickers: {"status": "ok",
                                         "session_date": "2026-11-21",
                                         "symbols": []})
    pf = pfmod.PortfolioService()
    monkeypatch.setattr(pfmod, "_portfolio_service", pf)
    u = pf.create_user({"name": "Ana"})["user"]
    aid = pf.create_account({"user_id": u["id"], "name": "P"})["account"]["id"]
    for body in (
        {"account_id": aid, "ticker": "PETR4", "type": "buy",
         "quantity": 1000, "price": 20.0, "fees": 0.0, "date": "2026-01-05"},
        {"account_id": aid, "ticker": "PETR4", "type": "sell",
         "quantity": 1000, "price": 25.0, "fees": 0.0, "date": "2026-02-10"},
    ):
        assert pf.create_tx(body)["ok"]

    from webui.services.ir_helper import ir_report
    rep = ir_report("all")
    month = next(m["month"] for mu in rep["users"] if mu["user_id"] == u["id"]
                 for m in mu["months"] if m.get("darfs"))
    assert pf.set_darf_paid(u["id"], month, True)["ok"]

    # the stored entry carries the STRING id the writer actually writes
    snap = pf._snapshot()
    paid = [p for p in snap["ir_darfs_paid"] if p.get("month") == month]
    assert paid and paid[0]["user"] == u["id"]
    assert isinstance(paid[0]["user"], str)

    # THE RESTART CONTRACT — serialize → re-parse → still there
    reloaded = pfmod._parse_store(snap)
    assert (u["id"], month) in {
        (p["user"], p["month"]) for p in reloaded["ir_darfs_paid"]}

    # the guard's own edges: a bool is never an int id; the empty string
    # is never a str id; a bad month drops; a legacy int stays readable
    reloaded2 = pfmod._parse_store({
        **snap,
        "ir_darfs_paid": [
            {"user": True, "month": "2026-02"},
            {"user": "", "month": "2026-02"},
            {"user": u["id"], "month": "26-02"},      # not YYYY-MM
            {"user": 7, "month": "2026-02"},          # legacy int
        ]})
    assert reloaded2["ir_darfs_paid"] == [{"user": 7, "month": "2026-02"}]


def test_v2116_unsafe_receipt_filename_never_touches_the_disk(client,
                                                               tmp_path):
    """[v2.1.6] openai 14 — the receipt path containment protected the
    SERVING path only: a hand-edited registry entry ("../../x") was
    dropped from serving, but the DELETE path unlinked whatever the
    string said. The parser rejects unsafe filenames (the otherwise
    valid payment entry keeps, its unsafe attachment drops) and the
    removal path repeats the containment before unlinking."""
    r = client.post("/api/webui/portfolio/users", json={"name": "Ana"})
    uid = r.json()["user"]["id"]
    # a payment WITH a safe receipt + a hand-planted unsafe one — the
    # unsafe attachment must drop at the parse, the entries must keep
    import webui.services.portfolio as pfmod
    ps = pfmod._portfolio_service
    with ps._lock:
        ps._store.setdefault("ir_darf_payments", []).append({
            "id": "p-safe", "user": uid, "month": "2026-02",
            "amount": 100.0,
            "receipt": {"file": "ok.pdf", "label": "comprovante"}})
        ps._store["ir_darf_payments"].append({
            "id": "p-evil", "user": uid, "month": "2026-03",
            "amount": 100.0,
            "receipt": {"file": "../../outside.txt",
                        "label": "hand-edited"}})
        ps._save()
    # a FRESH service (the parse runs on every load from disk): the
    # safe entry keeps its receipt; the unsafe entry keeps the PAYMENT
    # but loses the attachment (never a path out of the receipts dir)
    ps2 = pfmod.PortfolioService()
    snap = ps2._snapshot()
    by_id = {e["id"]: e for e in snap.get("ir_darf_payments") or []}
    assert (by_id["p-safe"].get("receipt") or {}).get("file") == "ok.pdf"
    assert "receipt" not in by_id["p-evil"]
    assert by_id["p-evil"]["amount"] == 100.0
    # the removal path: an unsafe filename never unlinks (no file was
    # ever created outside; the registry row itself still removes)
    outside = tmp_path / "outside.txt"
    outside.write_text("do-not-delete")
    res = ps2.remove_darf_payment(uid, "p-evil")
    assert res["ok"]
    assert outside.exists()          # nothing outside was ever touched
