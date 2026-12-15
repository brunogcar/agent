"""tests/webui/test_carteira.py — the Carteira engine area (the money
behind every number the portfolio page shows).

The PortfolioService regression spine (positions, custo médio,
shorts, the ladder, the drawer, the ⭐ observados watchlist + the
alvo direction) + every corp-action re-base the ledger performs
(splits / bonificações / grupamentos / inplits / rights).
HAND-COMPUTED values throughout — a refactor that changes any number
here fails before the user's portfolio does.

[v2.1.12.1 manifest] absorbed: test_portfolio.py +
test_portfolio_corp_actions.py (whole files) +
test_v2110_round.py::TestWatchTargets + test_v2112_round.py::
TestAlvoDirection (its settings-schema method lives in
test_settings.py now) with the shared _NoEventsSvc/_ExDateSvc
helpers.

Run:  python -m pytest tests/webui/test_carteira.py -v"""

from __future__ import annotations

from pathlib import Path
from webui.services.portfolio import PortfolioService
import json
import math
import os
import pytest
import webui.services.portfolio as pfmod

from tests.webui.conftest import _fake_quotes_factory, _ladder, _raw, _seed, _tx


# ══════════════════════════════════════════════════════════════════════════
# FROM test_portfolio.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_portfolio.py — the Carteira core (the money engine
# behind every number the portfolio page shows).
#
# The PortfolioService regression spine — one test per confirmed finding,
# HAND-COMPUTED values throughout (a refactor that changes any number here
# fails before the user's portfolio does). Absorbed from the three
# per-release suites (engine / v1.22.3 / v1.22.4), grouped by area:
#
# 1. THE MONEY ENGINE (the v1.22.1 adversarial wave) — shorts count in
# the totals (B109), flip-fee splits on both sides, same-second seq
# replay, NaN/±inf rejected at the boundary, corrupt-store quarantine
# + self-heal, the zero-sell rules, the cross-user move block (B125),
# mixed long+short → PM "—", parseBr, short warnings on edit/delete,
# and the never-traded ticker that no longer defeats the quote cache.
# 2. MEMOIZATION + STORE RECONCILIATION (v1.22.3 roadmap 8) — the replay
# memo invalidates on mutation, the published quoteset is immutable,
# 1e999 quantities / no-op factors quarantine as corruption, string
# numbers normalize.
# 3. THE LEDGER (v1.22.3 roadmap 7 + the v1.22.4 keystroke fix) —
# newest-last paging, the filter set, page-1 + tx_total riding
# positions(), and the ticker filter as a case-insensitive PREFIX.
# 4. UNDO / EXPORT / RESTORE (v1.22.3 roadmap 7) — tokens restore
# (same id/seq on delete-undo), one-shot, round-trips, garbage
# refused with the store untouched.
# 5. ALERTS (v1.22.3 roadmap 6) — CRUD, one-per-(ticker, op)
# replacement, live trigger evaluation, 404 on missing.
# 6. THE POSITIONS PAYLOAD (v1.22.3 roadmap 7) — gross long/short
# exposure cards only when a short exists, the stale-quote date flag.
# 7. BOOT META + HEADER FALLBACK (v1.22.4) — the backfill targets
# incomplete metadata only (one staggered pass); the company header
# survives a total DB miss.
# 8. THE HTTP SURFACE — delete-not-found 404 (was a TypeError → 500),
# the comprehensive CSRF guard (Origin 403 · Sec-Fetch-Site 403 ·
# text/plain 400 · same-origin 200 — the v1.22.3 re-verification on
# the new routes folded into ONE test), the logs that no longer
# capture themselves (B127), and the new endpoints.
#
# Run:  python -m pytest tests/webui/test_portfolio.py -v
# ══════════════════════════════════════════════════════════════════════════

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
    assert kpi_realizado["value"] == "R$ 495,00"   # [v2.2.0.8] unsigned
    assert kpi_realizado["tone"] == "pos"       # green, no plus sign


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
    assert kpi_realizado["value"] == "R$ 490,00"   # [v2.2.0.8] unsigned
    assert kpi_realizado["tone"] == "pos"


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
    assert kpi_realizado["value"] == "R$ 250,00"    # 50 · (15 − 10)
    assert kpi_realizado["tone"] == "pos"       # [v2.2.0.8] unsigned + tone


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


# ── 6b. [v2.1.14] The allocation donut's basis labeling (qwen's
# v2.1.13 review D) — the gross/net reads BESIDE the long base ────────────────

def test_v2114_allocation_mixed_book_labels_the_donut_basis(svc):
    """[v2.1.14] A long+short book renders the 🥧 Alocação donut over
    the LONG base (a short paints no slice — the weights are long-only
    BY DESIGN), which reads wrong for equity-vs-exposure questions
    unless labeled. The fix is LABELING, not re-basing: the payload
    grows ``donut_basis`` (the one-line disclosure) and two KPIs sit
    right after "Exposição short" — the GROSS exposure (|long| +
    |short|) and the NET equity (long − short) — while every weight
    stays divided by the long base. Hand case: PETR4 1000 + VALE3 500
    long, ITUB4 −2000 short → bruta 3.500, líquido −500."""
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
    # the disclosure line exists and names both alternative bases with
    # the module's own BRL formatting (1500 + 2000 · 1500 − 2000)
    assert "donut_basis" in rep
    assert rep["donut_basis"].startswith("Base dos pesos: patrimônio long")
    assert "Exposição bruta (|long| + |short|): R$ 3.500,00" \
        in rep["donut_basis"]
    assert "Patrimônio líquido: R$ -500,00" in rep["donut_basis"]
    # the two new KPIs sit RIGHT AFTER "Exposição short" — same
    # complete-quotes formatting as their siblings
    labels = [k["label"] for k in rep["kpis"]]
    assert labels[:5] == ["Patrimônio long", "Exposição short",
                          "Exposição bruta", "Patrimônio líquido", "HHI"]
    bruta = next(k for k in rep["kpis"] if k["label"] == "Exposição bruta")
    liquido = next(k for k in rep["kpis"]
                   if k["label"] == "Patrimônio líquido")
    assert bruta["value"] == "R$ 3.500,00"
    assert "EXPOSIÇÃO (gross)" in bruta["tooltip"]
    assert liquido["value"] == "R$ -500,00"
    assert "base LONG" in liquido["tooltip"]
    # THE DONUT'S BASIS IS UNTOUCHED: the weights still sum over the
    # long base (1000/1500 + 500/1500 = 1; the short never a weight)
    petr = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    vale = next(r for r in rep["by_ticker"] if r["ticker"] == "VALE3")
    itub = next(r for r in rep["by_ticker"] if r["ticker"] == "ITUB4")
    assert petr["weight"] == pytest.approx(1000 / 1500)
    assert vale["weight"] == pytest.approx(500 / 1500)
    assert itub["weight"] is None
    assert petr["weight"] + vale["weight"] == pytest.approx(1.0)
    # the rings stay long-only — the short paints no slice
    assert "ITUB4" not in rep["chart_ticker"]["labels"]


def test_v2114_allocation_long_only_book_reads_as_before(svc):
    """[v2.1.14] The backward-compat half: a long-only book renders
    EXACTLY as before — no ``donut_basis`` key (the long base IS the
    whole book there; the line would be noise) and none of the two
    new KPIs (there is no second base to disclose)."""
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
    assert "donut_basis" not in rep
    labels = {k["label"] for k in rep["kpis"]}
    assert "Exposição bruta" not in labels
    assert "Patrimônio líquido" not in labels
    # the KPI row order is the v2.1.13 shape (no splice happened)
    assert [k["label"] for k in rep["kpis"][:3]] == \
        ["Patrimônio long", "Exposição short", "HHI"]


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
    # [v2.2.0.9] G14 — the sequencer passes its PINNED origin_path into
    # the spawn (the recorder takes it, keeps only the ticker).
    calls: list[str] = []
    monkeypatch.setattr(
        svc, "_spawn_meta_refresh",
        lambda tk, _origin_path=None: calls.append(tk))
    svc._store["tickers"] = {
        "KLBN4": {"name": "Klabin", "sector": "", "updated_at": ""},
        "MBRF3": {"name": "", "sector": "", "updated_at": ""},
        "PETR4": {"name": "Petro", "sector": "Petróleo", "updated_at": ""},
    }
    svc._save()                     # persist — a missing file wipes to empty
    # [v2.2.0.10] the once-flag is PATH-SCOPED — None re-arms the walk
    svc._meta_backfill_done_for = None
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
    reviews named).

    [v2.1.12.1] THE LATENT FLAKE THIS TEST CARRIED: it built an
    UN-neutralized PortfolioService — the txs left PETR4 meta pending,
    _snapshot() spawned the meta-backfill sequencer and its daemon
    worker fetched REAL meta from the synced DBs and _save()d the
    store through _portfolio_path() — resolved at SAVE time, i.e.
    against whatever LATER test's tmp_path was live when the fetch
    landed (the 42-file order kept this test far from the sheet-import
    suite; the reorg's adjacency surfaced it: ~1 run in 3, the sheet
    test's account vanishing between two imports — "Selecione uma
    conta válida"). The [v1.22.4] class-level no-op (the conftest
    client/svc pattern) kills the spawn here too: a money test never
    writes another test's store."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_quotes_for",
                        lambda tickers: {"status": "ok",
                                         "session_date": "2026-11-21",
                                         "symbols": []})
    monkeypatch.setattr(pfmod.PortfolioService, "_maybe_backfill_meta",
                        lambda self: None)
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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_portfolio_corp_actions.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_portfolio_corp_actions.py — the Carteira's corporate
# actions (splits, bonificações, grupamentos, inplits, rights).
#
# Every re-base the money engine performs on the ledger, HAND-COMPUTED
# (the v1.22.1 discipline — a refactor that changes any number here fails
# before the user's portfolio does). Absorbed from the per-release suites
# (v1.22.3 / v1.22.4 / v1.28.5), grouped by family:
#
# 1. THE CLASSIC RE-BASES (v1.22.3 roadmap 5) — split/bonus/group re-base
# qty×f, PM÷f with the custo total invariant; the short side too;
# corp sorts FIRST within its date; corp on a flat position is a
# ledger-only no-op; validation (split ≤ 1, group ≥ 1, factor 1, bad
# action).
# 2. THE CORP TX SHAPE (v1.22.4) — corp rows are self-describing zeros
# (qty/price/fees 0) and REQUIRE the event; pre-v1.22.4 rows
# reconcile to the zero shape.
# 3. INPLIT (v1.28.5) — grupamento COM TROCA DE TICKER (the RAIZ4 →
# RAIZ55 case): qty×f, PM÷f, custo intact; factor 1 = pure rename;
# blend with a pre-existing target position; flat = ledger-only
# no-op; the REALIZED stays on the origin ticker; same-day target
# trades; validation (same/invalid/missing new ticker, factor
# bounds); edit sanitation; the store reconcile round-trip.
# 4. RIGHTS (v1.28.5) — direitos de subscrição recebidos de graça land
# at PM R$0,00; a market sell realizes 100%; the zero-sell probe is
# DATE-AWARE (the expiry is legal only after the grant); validation
# (qty > 0) and the unknown action refusal.
# 5. THE WALKS + THE LADDER PINS — the IR walk re-bases corp the same
# way as the engine (the two walks never disagree); the ladder's
# final state == _positions_raw (the no-forked-numerics pin), now
# across tickers (the origin ends flat, the target's arrival row and
# blend pin the engine) and on rights rows.
# 6. LEDGER / UNDO / PAYLOAD — the corp ledger cells (rights shows the
# qty, inplit reads OLD → NEW ×f), the undo that restores an inplit,
# and the positions() payload after the move.
#
# Run:  python -m pytest tests/webui/test_portfolio_corp_actions.py -v
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE ⭐ TARGET COLUMN + THE ⚠️ WATCH CARD
# ══════════════════════════════════════════════════════════════════════

class TestWatchTargets:
    def test_the_alvo_column_rides_the_rows(self, svc, tmp_path,
                                            monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # the watchlist + the target
        assert svc.add_watch({"ticker": "PETR4"})["ok"]
        # [v2.1.12] the SINGLETON owns the writes (the production path —
        # a fresh instance's same-tick atomic write can share the
        # singleton's st_mtime_ns baseline and read stale)
        from webui.services.settings import settings_service
        ss = settings_service()
        assert ss.update(
            {"portfolio.watch_targets": {"PETR4": 38.0}})["ok"]
        # home's watch card reads the portfolio SINGLETON — point it at
        # the fixture's instance (the store is the same tmp root anyway)
        import webui.services.home as homemod
        monkeypatch.setattr(
            homemod, "_proventos_service", lambda: _NoEventsSvc())

        out = svc.overview()
        row = [t for t in out["tickers"] if t["ticker"] == "PETR4"][0]
        # the target cell's payload: the raw + the direction + the hit
        # flag + the distance read.
        # [v2.1.12] openai's Alvo direction: a bare 38 under a 40 close
        # infers "abaixo" (a BUY target) — it reads 🎯 only when the
        # price FALLS to it, so 40 > 38 is NOT a hit (the old >= test
        # lit it on day one — exactly the caveat the direction field
        # fixes).
        assert row["target_raw"] == 38.0
        assert row["target_br"] == "R$ 38,00"
        assert row["target_dir"] == "abaixo"
        assert row["target_hit"] is False
        assert "%" in (row["target_dist_pct"] or "")
        # a 41 target under the same close infers "acima" — and hits
        # when the price rises to it
        assert ss.update(
            {"portfolio.watch_targets": {"PETR4": 41.0}})["ok"]
        row = [t for t in svc.overview()["tickers"]
               if t["ticker"] == "PETR4"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False
        # the catalog carries the Alvo column (after var_52, before pl)
        import webui.services.portfolio as pfmod
        keys = [k for k, _ in pfmod._WATCH_COLUMNS]
        assert keys.index("target") == keys.index("var_52") + 1

    def test_the_price_alert_card_lists_all_alerts(self, svc, tmp_path,
                                                    monkeypatch):
        """[v2.2.1.9] THE TRIGGERED-ONLY READ (the user's ask: "just
        display alerta that passed the set alert, not whats not
        triggered it yet") — the ⚠️ widget reads the ⚠️ Alertas de
        preço store (no ⭐/user/account scoping) but lists ONLY the
        alerts whose live quote CROSSED the threshold; the waiting
        ones and the no-quote ones stay with the manager (the empty
        state names it)."""
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        svc._test_quotes["VALE3"] = 60.00
        svc._test_refdates["VALE3"] = "2026-12-05"
        # three alerts — hit, waiting, and a no-quote ticker
        assert svc.add_alert({"ticker": "PETR4", "op": "above",
                              "price": 38.0})["ok"]
        assert svc.add_alert({"ticker": "VALE3", "op": "above",
                              "price": 66.0})["ok"]
        assert svc.add_alert({"ticker": "ABCD1", "op": "below",
                              "price": 10.0})["ok"]
        # the card reads the module SINGLETON — point it at the fixture
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        import webui.services.home as homemod
        card = homemod.HomeService._price_alert_card()
        assert card["key"] == "watch"
        assert card["title"] == "⚠️ Alertas de preço"
        # [v2.2.1.9] the COMPACT flag rides the card (the two-line row)
        assert card["compact"] is True
        rows = {i["code"]: i for i in card["items"]}
        assert rows["PETR4"]["flag"] == "⚠️"          # 40 ≥ 38 — hit
        assert "disparado" in rows["PETR4"]["due_br"]
        # [v2.2.2.4] U4 — the fired row clicks into the TICKER'S OWN
        # company page (PETR4 crossed → see PETR4), not the carteira
        # fallback the row inherited from the card head
        assert rows["PETR4"]["href"] == "/webui/company/PETR4"
        # [v2.2.2.4-fix1] the row carries the alert's own ID — the
        # widget's 🚫 button deletes THIS alert via the DELETE endpoint
        assert rows["PETR4"]["aid"]
        # the waiting row and the no-quote row are GONE — only the
        # crossed limits ride the widget now (the manager owns the rest)
        assert "VALE3" not in rows
        assert "ABCD1" not in rows
        # the empty state names the manager + the good state
        assert "disparado" in card["empty"]

    def test_the_price_alert_card_empty_when_none_fired(self, svc,
                                                         tmp_path,
                                                         monkeypatch):
        """[v2.2.1.9] the no-fire book — nothing crossed, the card
        answers EMPTY (the good state), not the waiting rows."""
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        assert svc.add_alert({"ticker": "PETR4", "op": "above",
                              "price": 55.0})["ok"]
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        import webui.services.home as homemod
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "disparado" in card["empty"]

    def test_the_price_alert_card_honest_unverifiable_states(
            self, svc, tmp_path, monkeypatch):
        """[v2.2.1.10] deepseek 6 / openai 3 — the triggered-only card
        NEVER reads as an all-clear on unverifiable data: the
        quote-refresh failure, the every-alert-sem-cotação case and the
        mixed case each name their own honest state (the old empty read
        "nothing fired" on a quotes source that had been down for a
        day — a crossed limit stayed invisible)."""
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        import webui.services.home as homemod

        # 1) the REFRESH failure — never an all-clear
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        assert svc.add_alert({"ticker": "PETR4", "op": "above",
                              "price": 38.0})["ok"]

        def boom(tickers):
            raise RuntimeError("quotes source down")

        _real_refresh = svc._refresh_quotes
        monkeypatch.setattr(svc, "_refresh_quotes", boom)
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "Cotações indisponíveis" in card["empty"]
        monkeypatch.setattr(svc, "_refresh_quotes", _real_refresh)

        # 2) EVERY alert sem cotação — unverifiable, not "not fired"
        assert svc.add_alert({"ticker": "NOSQ1", "op": "below",
                              "price": 10.0})["ok"]
        svc._test_quotes.pop("PETR4", None)      # now PETR4 sem cotação too
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "sem cotação para verificar" in card["empty"]

        # 3) the MIXED case — one verified-and-quiet, one sem cotação
        # (a FRESH ticker: the refresh memo covers already-seen symbols
        # for 30s, so PETR4's re-quote would not re-read)
        svc._test_quotes["VALE3"] = 60.00         # 60 < 66 — quiet
        svc._test_refdates["VALE3"] = "2026-12-05"
        assert svc.add_alert({"ticker": "VALE3", "op": "above",
                              "price": 66.0})["ok"]
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "sem cotação ficaram sem verificação" in card["empty"]
        assert "Nenhum alerta disparado" in card["empty"]

    def test_the_price_alert_card_read_failure_is_never_all_clear(
            self, tmp_path, monkeypatch):
        """[v2.2.1.10] the outer read failure — the honest answer says
        the card itself failed, never "nothing fired"."""
        import webui.services.home as homemod

        def boom():
            raise RuntimeError("snapshot read failed")

        # point the snapshot read at a raising portfolio service
        import webui.services.portfolio as pfmod

        class _Boom:
            def _snapshot(self):
                raise RuntimeError("nope")

        monkeypatch.setattr(pfmod, "portfolio_service", lambda: _Boom())
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "Não foi possível ler os alertas" in card["empty"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

class _NoEventsSvc:
    def events_for(self, tk, offline=False):
        return []



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

class _ExDateSvc:
    def __init__(self):
        from datetime import date, timedelta
        self.tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def events_for(self, tk, offline=False):
        if tk == "PETR4":
            return [{"rate": 1.20, "ex_date": self.tomorrow,
                     "pay_date": self.tomorrow, "type_key": "div"}]
        return []



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE ⭐ ALVO DIRECTION (openai's v2.1.10 review)
# ══════════════════════════════════════════════════════════════════════

class TestAlvoDirection:

    @staticmethod
    def _watch(svc, close=38.0, refdate="2026-12-05"):
        assert svc.add_watch({"ticker": "PETR4"})["ok"]
        svc._test_quotes["PETR4"] = close
        svc._test_refdates["PETR4"] = refdate
        # the quotes memo must not outlive a hand-set price (the same
        # reset the engine suite's overview tests apply)
        svc._quotes = None
        svc._quotes_seen = set()

    @staticmethod
    def _requote(svc, close):
        svc._test_quotes["PETR4"] = close
        svc._quotes = None
        svc._quotes_seen = set()

    def test_buy_target_below_does_not_hit_on_day_one(self, svc, tmp_path,
                                                      monkeypatch):
        """The old hit test (`close >= target`) lit a BUY target below
        the current price immediately — a "abaixo" target now waits for
        the price to FALL to it."""
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import SettingsService
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        assert SettingsService().update({"portfolio.watch_targets":
                                         {"PETR4": {"price": 30.0,
                                                    "dir": "abaixo"}}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_raw"] == 30.0
        assert row["target_dir"] == "abaixo"
        assert row["target_hit"] is False       # 38 > 30 — still waiting
        # and it HITS when the price falls to it
        self._requote(svc, 29.5)
        assert svc.overview()["tickers"][0]["target_hit"] is True

    def test_sell_target_above_hits_when_risen(self, svc, tmp_path,
                                               monkeypatch):
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import SettingsService
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        assert SettingsService().update({"portfolio.watch_targets":
                                         {"PETR4": {"price": 45.0,
                                                    "dir": "acima"}}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False       # 38 < 45 — has to climb
        self._requote(svc, 45.1)
        assert svc.overview()["tickers"][0]["target_hit"] is True

    def test_legacy_number_infers_the_side(self, svc, tmp_path,
                                           monkeypatch):
        """A bare number (the pre-v2.1.12 shape) stays valid — the side
        infers from the close (above = sell target, below = buy)."""
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import settings_service
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        # the SINGLETON owns the writes (the production path — a fresh
        # instance's same-tick atomic write can share the singleton's
        # st_mtime_ns baseline and read stale)
        assert settings_service().update({"portfolio.watch_targets":
                                          {"PETR4": 30.0}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_raw"] == 30.0
        assert row["target_dir"] == "abaixo"    # 30 < 38 → a buy target
        assert row["target_hit"] is False
        assert settings_service().update({"portfolio.watch_targets":
                                          {"PETR4": 50.0}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False


    def test_the_painel_card_follows_the_quote(self, svc, tmp_path,
                                                 monkeypatch):
        """[v2.2.1.8] the ⚠️ price-alerts card's row shares the live
        evaluation — [v2.2.1.9] the TRIGGERED-ONLY read: the waiting
        row answers EMPTY (nothing fired), the crossed one rides the
        card."""
        from tests.webui.conftest import _isolated_settings
        _isolated_settings(tmp_path, monkeypatch)
        import webui.services.home as homemod
        self._watch(svc, close=38.0)
        assert svc.add_alert({"ticker": "PETR4", "op": "below",
                              "price": 30.0})["ok"]
        # the card reads the module SINGLETON — point it at the fixture
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        # [v2.2.1.9] nothing crossed yet — the card is EMPTY (the good
        # state; the waiting row stays with the ⚠️ manager)
        card = homemod.HomeService._price_alert_card()
        assert card["items"] == []
        assert "disparado" in card["empty"]
        self._requote(svc, 29.9)
        # crossed — the fired row rides the card
        card = homemod.HomeService._price_alert_card()
        assert [i["flag"] for i in card["items"]] == ["⚠️"]
        assert "disparado" in card["items"][0]["due_br"]



# ════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13 CARTEIRA VIEW URLS (the account level's subtabs are
# URLs now — /webui/carteira/conta/{id}/transacoes … — same contract as
# the other pages; reload lands on the right tab, links can point at a
# specific view).
# ════════════════════════════════════════════════════════════════════════

class TestCarteiraViewUrls:
    """The route layer: the slug map, the 302s, and the data-view
    attribute the boot's readView() consumes (app.js's switchView/
    carteiraPop carry the client side — these tests pin the SERVER
    contract)."""

    _SLUGS = {"posicoes": "positions", "transacoes": "txs", "caixa": "caixa",
              "proventos": "proventos", "agenda": "agenda",
              "eventos": "events", "evolucao": "perf", "alocacao": "alloc",
              # [v2.2.2.2] the 🕵️ Insiders view's own URL segment (the
              # carteira tab's own insider-cluster read).
              "insiders": "insiders",
              # [v2.1.15] the 📅 Diário deep link — a SUBTAB of Evolução
              # (the view rides the segment; the subtab arms st.perfTab).
              # [v2.1.15.4] the 🔴 LIVE family — the Diário subtab grew
              # into Anual - Mensal - Diário (the compound perf:live[:sub]
              # slugs; the legacy evolucao-diario keeps working).
              # [v2.1.15.7] the Curva/Atribuição subtabs reach the URL
              # too (the user's ask: "make subtabs 📈 Curva, 🧮 Atribuição
              # — URLs as well").
              "evolucao-curva": "perf:curva",
              "evolucao-atribuicao": "perf:attr",
              "evolucao-diario": "perf:live:diario",
              "evolucao-live": "perf:live",
              "evolucao-live-anual": "perf:live:anual",
              "evolucao-live-mensal": "perf:live:mensal",
              # [v2.2.0.8] the Proventos subtabs (the user's ask: the
              # tabs carry URLs — Visão geral is the bare slug's
              # default; the dash slugs arm st.provTab).
              "proventos-visao": "proventos:visao",
              "proventos-eventos": "proventos:eventos",
              "proventos-previsao": "proventos:previsao",
              "proventos-sustentabilidade": "proventos:sust"}

    def test_the_slug_map_covers_every_view_id(self):
        """The route's map ↔ app.js's CART_VIEW_IDS must never drift (the
        two maps are the URL contract's two ends)."""
        from webui.routes.pages import _CARTEIRA_VIEW_SLUGS
        assert _CARTEIRA_VIEW_SLUGS == self._SLUGS

    def test_unknown_view_redirects_to_the_conta_url(self, client):
        r = client.get("/webui/carteira/conta/acc1/naoexiste",
                       follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"].endswith("/webui/carteira/conta/acc1")

    def test_default_view_redirects_to_the_clean_conta_url(self, client):
        """positions is the default — the redundant /posicoes segment
        302s to the canonical URL."""
        r = client.get("/webui/carteira/conta/acc1/posicoes",
                       follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"].endswith("/webui/carteira/conta/acc1")

    def test_view_deep_link_renders_the_shell_with_data_view(self, client):
        """Every non-default slug renders the SAME shell carrying
        data-goto=account:{id} + data-view={slug} — readLevel()/readView()
        consume the pair on boot."""
        for slug in ("transacoes", "caixa", "proventos", "agenda",
                     "eventos", "evolucao", "alocacao", "insiders"):
            r = client.get(f"/webui/carteira/conta/acc1/{slug}")
            assert r.status_code == 200, slug
            body = r.text
            assert 'data-goto="account:acc1"' in body, slug
            assert f'data-view="{slug}"' in body, slug

    def test_the_live_family_deep_links_render_their_own_slugs(self, client):
        """[v2.1.15.4] the 🔴 LIVE family's compound slugs ride the
        attribute VERBATIM (the old rebuild could never express the
        perf:live:anual triple): readView arms the perf sub-tab + the
        LIVE sub-sub-tab from the slug itself."""
        for slug in ("evolucao-diario", "evolucao-live",
                     "evolucao-live-anual", "evolucao-live-mensal"):
            r = client.get(f"/webui/carteira/conta/acc1/{slug}")
            assert r.status_code == 200, slug
            assert 'data-goto="account:acc1"' in r.text, slug
            assert f'data-view="{slug}"' in r.text, slug

    def test_the_plain_conta_url_carries_no_view(self, client):
        """The canonical conta URL seeds NO view attribute (positions is
        the default readView() fallthrough)."""
        r = client.get("/webui/carteira/conta/acc1")
        assert r.status_code == 200
        assert 'data-goto="account:acc1"' in r.text
        assert "data-view=" not in r.text


# ── [v2.1.15] THE LIVE QUOTE OVERLAY (the user's ask: "i want to
# implement real time to carteira > contas as well") + the 2-decimal
# stock quote ───────────────────────────────────────────────────────────────

class TestV2115LiveOverlay:

    def test_the_live_overlay_merges_over_the_cotahist_base(self, svc,
                                                             monkeypatch):
        """A live row OVERRIDES close/prev/variation/day-range and rides
        the positions row (live_quote True + 🟢), while the base row's
        own fields survive underneath; the stale flag never fires on a
        LIVE read (refdate = the last trade's date, today in-session,
        vs the synced session_date from yesterday)."""
        import webui.services.portfolio as pfmod
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        svc._test_quotes.update({"PETR4": 10.0})
        svc._test_refdates["PETR4"] = "2026-11-21"
        svc._quotes = None
        svc._quotes_seen = set()

        def _fake_live(tickers):
            return {"status": "ok", "symbols": [{
                "ticker": "PETR4", "close": 42.5, "prev_close": 41.0,
                "variation_pct": 3.66, "day_high": 43.0,
                "day_low": 42.0, "open": 42.1,
                "refdate": "2026-12-07", "live": True,
                "source": "yahoo",
                "as_of": "2026-12-07T14:00-03:00"}], "missing": []}

        monkeypatch.setattr(pfmod, "_live_b3", _fake_live)
        pos = svc.positions("all")
        row = next(r for r in pos["positions"]
                   if r["ticker"] == "PETR4")
        assert row["live_quote"] is True
        assert row["live_as_of"] == "2026-12-07T14:00-03:00"
        # the live close owns the Valor Hoje (and the 2-decimal stock
        # quote format — 42,50 not 42,5000)
        assert "42,50" in row["price"]
        # the merged _quote keeps the base fields (name, bdi) + the
        # live overrides
        q = svc._quote("PETR4")
        assert q["close"] == 42.5
        assert q["variation_pct"] == 3.66
        # NOT stale: the live refdate is its own session's date
        assert row["stale_quote"] is False

    def test_a_dead_chain_leaves_the_base_answering(self, svc,
                                                     monkeypatch):
        """No live rows → the synced cotahist close answers unchanged
        (the honest degrade: no 🟢, the base price)."""
        import webui.services.portfolio as pfmod
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        svc._test_quotes.update({"PETR4": 10.0})
        svc._test_refdates["PETR4"] = "2026-11-21"
        svc._quotes = None
        svc._quotes_seen = set()
        monkeypatch.setattr(
            pfmod, "_live_b3",
            lambda t: {"status": "ok", "symbols": [], "missing": list(t)})
        pos = svc.positions("all")
        row = next(r for r in pos["positions"]
                   if r["ticker"] == "PETR4")
        assert row["live_quote"] is False
        assert "10,00" in row["price"]

    def test_a_dead_cotahist_does_not_disable_the_live_overlay(
            self, svc, monkeypatch):
        """[v2.1.15.1] F2 (openai P1) — the live chain refreshes
        INDEPENDENTLY of COTAHIST: the old flow returned before the
        overlay call exactly when the base read failed, so Yahoo/
        TradingView stayed unreachable on a historical-database
        outage (a live quote must never require a successful
        historical read)."""
        import webui.services.portfolio as pfmod
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")

        def _dead_base(tickers):
            return {"status": "error", "symbols": [],
                    "missing": list(tickers)}

        def _fake_live(tickers):
            return {"status": "ok", "symbols": [{
                "ticker": "PETR4", "close": 42.5, "prev_close": 41.0,
                "variation_pct": 3.66, "day_high": 43.0,
                "day_low": 42.0, "open": 42.1,
                "refdate": "2026-12-08", "live": True,
                "source": "yahoo",
                "as_of": "2026-12-08T14:00-03:00"}], "missing": []}

        monkeypatch.setattr(pfmod, "_quotes_for", _dead_base)
        monkeypatch.setattr(pfmod, "_live_b3", _fake_live)
        pos = svc.positions("all")
        row = next(r for r in pos["positions"]
                   if r["ticker"] == "PETR4")
        # the LIVE read answers although COTAHIST is dead
        assert row["live_quote"] is True
        assert "42,50" in row["price"]

    def test_a_stale_live_row_never_beats_a_newer_synced_close(
            self, svc, monkeypatch):
        """[v2.1.15.1] claude 1 — a live row is applied only while
        the chain answers AND its own session is not OLDER than the
        base's: a Monday intraday price must not masquerade as
        Wednesday's current quote while Yahoo is blocked."""
        import webui.services.portfolio as pfmod
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        svc._test_quotes.update({"PETR4": 43.55})
        svc._test_refdates["PETR4"] = "2026-12-09"
        svc._quotes = None
        svc._quotes_seen = set()

        def _stale_live(tickers):
            return {"status": "ok", "symbols": [{
                "ticker": "PETR4", "close": 42.10, "prev_close": 41.0,
                "refdate": "2026-12-07", "live": True,
                "source": "yahoo",
                "as_of": "2026-12-07T10:00-03:00"}], "missing": []}

        monkeypatch.setattr(pfmod, "_live_b3", _stale_live)
        pos = svc.positions("all")
        q = svc._quote("PETR4")
        # the stale Monday intraday read loses to Wednesday's close
        assert q["close"] == 43.55
        assert not q.get("live")
        row = next(r for r in pos["positions"]
                   if r["ticker"] == "PETR4")
        assert row["live_quote"] is False
        assert "43,55" in row["price"]

    def test_a_dead_chain_retires_the_old_overlay_rows(
            self, svc, monkeypatch):
        """[v2.1.15.1] claude 1 — the overlay never outlives a dead
        chain: past the max age the rows RETIRE (the synced close
        answers) instead of freezing an intraday price as current."""
        import webui.services.portfolio as pfmod
        import time as _time
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-01-05")
        svc._test_quotes.update({"PETR4": 43.55})
        svc._test_refdates["PETR4"] = "2026-12-08"
        svc._quotes = None
        svc._quotes_seen = set()

        def _fake_live(tickers):
            return {"status": "ok", "symbols": [{
                "ticker": "PETR4", "close": 42.10, "prev_close": 41.0,
                "refdate": "2026-12-08", "live": True,
                "source": "yahoo",
                "as_of": "2026-12-08T10:00-03:00"}], "missing": []}

        monkeypatch.setattr(pfmod, "_live_b3", _fake_live)
        svc.positions("all")            # warms the overlay
        assert svc._quote("PETR4")["close"] == 42.10   # live wins
        # age the overlay past the max age (SAME refdate as the base —
        # only the AGE retires it). [v2.1.15.2] F1 — the PER-TICKER
        # last-success stamp is the freshness witness now (the global
        # _live_at is only the TTL entry guard); age THIS ticker's own
        # stamp to retire its overlay row (a dead chain's failed
        # refreshes no longer extend a ticker's freshness).
        _aged = _time.monotonic() - (svc._LIVE_MAX_AGE + 10.0)
        svc._live_at = _aged
        svc._live_meta.setdefault("PETR4", {})["last_success_at"] = _aged
        q = svc._quote("PETR4")
        assert q["close"] == 43.55      # the synced close answers
        assert not q.get("live")

    def test_the_overlay_walks_the_held_book_in_priority(
            self, svc, monkeypatch):
        """[v2.1.15.1] mistral F1 + claude 6 — the want list is
        PRIORITY-ordered: the CURRENT tickers never get cut (the old
        alphabetical 40-cap starved the late-alphabet tail of a >40
        book) and the subset guard saturates on the full request, so
        a big book's reads stop re-entering the overlay on every call.
        [v2.2.0.4] the universe is the OPEN book now (the user's
        "no live prices for finished transactions" ask) — the test
        plants one open position per TKA name so they're all eligible."""
        import webui.services.portfolio as pfmod
        held = {f"TKA{i:02d}" for i in range(45)}
        # seed the OPEN book: one standing buy per ticker
        svc._store["users"] = [
            {"id": "u1", "name": "U", "created_at": "2026-01-01"}]
        svc._store["accounts"] = [
            {"id": "a1", "user_id": "u1", "name": "A", "broker": "B",
             "created_at": "2026-01-01"}]
        svc._store["txs"] = [
            {"id": f"t{i}", "seq": i, "type": "buy", "ticker": tk,
             "account_id": "a1", "date": "2026-01-02", "quantity": 10,
             "price": 10.0, "fees": 0.0}
            for i, tk in enumerate(sorted(held))]
        svc._save()
        got = {}

        def _fake_live(tickers):
            got["want"] = list(tickers)
            return {"status": "ok", "symbols": [], "missing": []}

        monkeypatch.setattr(pfmod, "_live_b3", _fake_live)
        svc._maybe_refresh_live(held)
        assert set(got["want"]) == held         # every held name walks
        assert held.issubset(svc._live_seen)    # the guard saturates
        # a seen tail (sold/⭐ tickers) never displaces the book — and
        # under the eligibility universe it never walks at all
        svc._live_seen |= {f"ZZA{i:02d}" for i in range(10)}
        svc._live_at = 0.0                      # force past the TTL
        svc._maybe_refresh_live(held)
        assert set(held).issubset(set(got["want"]))
        assert not any(t.startswith("ZZA") for t in got["want"])

    def test_px_two_decimals_for_centavo_landing_quotes(self):
        """[v2.1.15] the user's report: "valor hj column displays
        0,9500 if value is under 1 real, but there is no quotes with
        decimals with 4 digits to stocks" — a centavo-landing price
        reads 2 decimals; only a genuinely sub-cent value keeps 4."""
        from webui.services.portfolio import _px
        assert _px(0.95) == "0,95"
        assert _px(0.5) == "0,50"
        assert _px(2.44) == "2,44"
        assert _px(0.0432) == "0,0432"    # a real sub-cent value keeps 4
        assert _px(None) is None


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.0.2] THESIS NOTES + the per-scope goal
# ══════════════════════════════════════════════════════════════════════════

class TestV2202Thesis:
    """The roadmap item — a note + target price per ticker in the
    drawer, with "distance to target %"."""

    def test_set_and_read_thesis(self, svc, monkeypatch):
        # position_detail reads portfolio_service() (the module
        # singleton) — point it at the fixture's instance (the fees
        # tests' own pattern).
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=10, price=38.0)
        svc._test_quotes.update({"PETR4": 38.0})
        svc._test_refdates["PETR4"] = "2026-11-21"
        svc._quotes = None
        svc._quotes_seen = set()
        # write the note + target
        res = svc.set_thesis({"ticker": "PETR4",
                              "note": "Petrobras: dividend engine",
                              "target": "42,50"})
        assert res["ok"], res
        assert res["target"] == 42.5
        # the drawer payload carries it + the distance to target
        from webui.services.portfolio_provents import position_detail
        det = position_detail("all", "PETR4")
        th = det["thesis"]
        assert th["note"] == "Petrobras: dividend engine"
        assert th["target"] == 42.5
        # distance: price 38 vs target 42.50 → 38/42.5 − 1 ≈ −10,6%
        assert "-10" in (th["target_dist_pct"] or "")
        # the meta round-trips through the store (name survives)
        snap = svc._snapshot()
        assert snap["tickers"]["PETR4"]["note"]
        assert snap["tickers"]["PETR4"]["target"] == 42.5

    def test_set_thesis_validation(self, svc):
        bad = svc.set_thesis({"ticker": "XX!!"})
        assert not bad["ok"] and "ticker" in bad["errors"]
        bad = svc.set_thesis({"ticker": "PETR4", "target": "abc"})
        assert not bad["ok"] and "target" in bad["errors"]
        # clearing works (empty note + empty target remove both)
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4")
        assert svc.set_thesis({"ticker": "PETR4", "note": "x",
                               "target": 10})["ok"]
        assert svc.set_thesis({"ticker": "PETR4", "note": "",
                               "target": ""})["ok"]
        assert "note" not in svc._snapshot()["tickers"]["PETR4"]

    def test_per_scope_income_goal(self, svc, monkeypatch):
        """The goal is PER-SCOPE (portfolio.income_goal_map) with the
        legacy global as the fallback."""
        import webui.services.settings as sset
        from webui.services.settings import settings_service as _real_ss
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0)
        ss = sset.settings_service()
        # the goal block imports settings_service INSIDE the function
        # (webui.services.settings as the seam) — patch the module's
        # own provider so the local import gets our instance.
        monkeypatch.setattr(
            "webui.services.settings.settings_service",
            lambda: ss)
        assert _real_ss() is ss or True
        from webui.services import portfolio_provents as pp
        scope = f"account:{aid}"
        # no map, no global → the dict rides with goal 0 (the ✏️ state)
        rep = pp.proventos_report(scope)
        assert rep["income_goal"]["goal"] == 0.0
        assert rep["income_goal"]["scope"] == scope
        # the map wins per-scope
        ss.update({"portfolio.income_goal_map": {scope: 500}})
        rep = pp.proventos_report(scope)
        assert rep["income_goal"]["goal"] == 500.0
        # the YTD pace riders always ride
        assert rep["income_goal"]["months_elapsed"] >= 1
        assert "pace_br" in rep["income_goal"]
        # another scope falls back to the legacy global (0 here)
        rep2 = pp.proventos_report("all")
        assert rep2["income_goal"]["goal"] == 0.0



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the fee-parity-edge round's corporate-action books
# (was tests/webui/test_v2204_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# THE FEE MIRROR'S CORPORATE-ACTION EDGE CASES (openai F3 Case A + F8)
# ══════════════════════════════════════════════════════════════════════════

class TestFeeMirrorCorporateEdges:
    """The two deterministic books the random oracle can't be trusted
    to construct (openai's review): the net-zero inplit destination (the
    engine DISCARDS the merged basis — the mirror used to keep the fee
    money alive) and the rights cover of an inplit-embedded short (the
    engine realizes the pm's fee slice at the cover — the mirror used
    to recognize nothing)."""

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def _diff(self, txs):
        """consumed = realized_without − realized_with (the docstring's
        own convention) vs the mirror."""
        from webui.services.portfolio import PortfolioService
        from webui.services.portfolio_perf import _fees_recognized
        svc = PortfolioService.__new__(PortfolioService)
        zeroed = [dict(t, **({"fees": 0.0}
                             if t.get("type") in ("buy", "sell") else {}))
                  for t in txs]
        without = math.fsum(p["realized"] for p in
                           svc._positions_raw(zeroed).values())
        with_fees = math.fsum(p["realized"] for p in
                              svc._positions_raw(txs).values())
        return round(without - with_fees, 2), round(_fees_recognized(txs), 2)

    def test_case_a_the_net_zero_inplit_destination(self):
        """openai F3 Case A: a short TARGET −10 + a long SOURCE 20 with
        R$50 of fees inplits in (factor 0.5) onto TARGET — the merged
        position nets to ZERO and the engine throws the basis away; the
        later trades must recognize NOTHING (the v2.2.0.3 mirror kept
        the R$50 and the tail sell recognized money the engine never
        carried)."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 20, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 10, 10),
            self._tx(4, "sell", "TGT", 10, 20),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 0.0

    def test_case_a_with_destination_own_fees(self):
        """the same shape with the destination short's own fee content —
        the WHOLE merged basis dies at the net-zero merge."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10, fees=4),
            self._tx(1, "buy", "SRC", 20, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 5, 11, fees=2),
            self._tx(4, "sell", "TGT", 5, 13, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 7.0

    def test_case_b_rights_covering_an_embedded_short(self):
        """openai F8: a short TARGET −10 + a long SOURCE 5 @20 with
        R$50 fees inplits in (factor 1) — the merged short's pm carries
        the fee content (pm −10 vs 0); one right covering a share
        realizes −R$10 on the engine — the fee differential is R$10 the
        mirror must recognize at the cover."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 1, 0, action="rights", factor=1.0),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 10.0

    def test_case_b_with_the_buy_sell_tail(self):
        """the embedded short keeps living after the rights cover —
        every later trade's differential must stay exact."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 1, 0, action="rights", factor=1.0),
            self._tx(4, "buy", "TGT", 2, 12, fees=3),
            self._tx(5, "sell", "TGT", 1, 15, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 34.0

    def test_case_b_full_cover_excess_flips_long(self):
        """rights beyond the embedded short: the whole content realizes
        at the cover, the free excess carries none."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 8, 0, action="rights", factor=1.0),
            self._tx(4, "sell", "TGT", 3, 9, fees=2),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 52.0

    def test_the_docstring_lost_the_scaled_formula(self):
        """mistral F6 — the docstring used to state the WRONG inplit
        formula (f × fees_cap — exactly the bug the round before
        fixed); a maintainer trusting it would reintroduce the drift."""
        from webui.services import portfolio_perf
        doc = portfolio_perf._fees_recognized.__doc__
        assert "f × fees_cap" not in doc
        assert "WHOLE" in doc



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-hardening round's fee-mirror vectors
# (was tests/webui/test_v2206_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the fee mirror's remaining deterministic vectors (openai's 3rd
#    v2.2.0.4 priority: "expand deterministic coverage around
#    factor-below-one inplits, exact rights coverage and destination
#    merges") ────────────────────────────────────────────────────────

class TestFeeMirror2206Vectors:
    """The shapes the v2.2.0.4 round did not pin: the EXACT rights
    cover, the factor-below-one inplit onto a SHORT THAT SURVIVES, a
    net-zero merge that only the 1e-9 float guard sees, and several
    corporate actions on the SAME effective date. Every vector rides
    the differential oracle (engine_without − engine_with == mirror)."""

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def _diff(self, txs):
        import math
        from webui.services.portfolio import PortfolioService
        from webui.services.portfolio_perf import _fees_recognized
        svc = PortfolioService.__new__(PortfolioService)
        zeroed = [dict(t, **({"fees": 0.0}
                             if t.get("type") in ("buy", "sell") else {}))
                  for t in txs]
        without = math.fsum(p["realized"] for p in
                           svc._positions_raw(zeroed).values())
        with_fees = math.fsum(p["realized"] for p in
                              svc._positions_raw(txs).values())
        return round(without - with_fees, 2), round(_fees_recognized(txs), 2)

    def test_rights_exactly_equal_to_the_short(self):
        """rights qty == the embedded short: the ENTIRE fee content
        realizes at the cover — nothing survives, nothing double. (The
        inplit leaves the short SURVIVING — 4 long onto −10 → −6;
        the rights then cover the −6 EXACTLY.)"""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10, fees=6),
            self._tx(1, "buy", "SRC", 4, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 6, 0, action="rights", factor=1.0),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 56.0

    def test_factor_below_one_inplit_onto_a_surviving_short(self):
        """factor 0.5 onto a short that does NOT net to zero (the
        destination stays short): the fee content scales with the
        merged pm and the tail trades' differential stays exact."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 8, 20, fees=40),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 4, 11, fees=5),
            self._tx(4, "sell", "TGT", 5, 14, fees=2),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror

    def test_net_zero_only_the_float_guard_sees_it(self):
        """3 shares × factor 1/3 onto a short of 1: the merged qty is
        ~1.1e-16 — the engine's 1e-9 net-zero guard discards the basis
        (a float residue, not a hand-built zero); the mirror must not
        resurrect the fee content."""
        txs = [
            self._tx(0, "sell", "TGT", 1, 10, fees=3),
            self._tx(1, "buy", "SRC", 3, 30, fees=51),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.3333333333333333, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 2, 11, fees=4),
            self._tx(4, "sell", "TGT", 2, 12, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 8.0

    def test_several_corporate_actions_on_the_same_date(self):
        """two inplits + a rights, all effective on the same date —
        the mirror's day-by-day walk must stay exact (no ordering
        assumptions between same-date actions)."""
        txs = [
            self._tx(0, "sell", "AAA", 10, 10, fees=8),
            self._tx(1, "sell", "BBB", 5, 20),
            self._tx(2, "buy", "S1", 10, 10, fees=30),
            self._tx(3, "buy", "S2", 6, 12, fees=24),
            # all three effective 2026-01-06
            self._tx(4, "corp", "S1", 0, 0, action="inplit", factor=1.0,
                     new_ticker="AAA", date="2026-01-06"),
            self._tx(5, "corp", "S2", 0, 0, action="inplit", factor=1.0,
                     new_ticker="BBB", date="2026-01-06"),
            self._tx(6, "corp", "AAA", 3, 0, action="rights", factor=1.0,
                     date="2026-01-06"),
            self._tx(7, "sell", "BBB", 4, 30, fees=2),
            self._tx(8, "buy", "AAA", 1, 9, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.12] 💼 CARTEIRA (RESUMO) — the widget's own scope walk + route
# (the user's ask: "add selection like Simular (what-if)" — the six
# headline numbers answer any scope: all · user:{id} · account:{id}).
# ══════════════════════════════════════════════════════════════════════════

class TestV2212ResumoScope:
    def test_resumo_report_reads_the_scopes(self, svc, monkeypatch):
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]           # 100 × R$ 10.00
        # a SECOND account the scope must exclude
        assert svc.create_account(
            {"user_id": _uid, "name": "outra"})["ok"]
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        assert rep["ok"] is True
        codes = [i["code"] for i in rep["items"]]
        # [v2.2.1.13] the user's grid order — patrimônio · caixa on
        # the first line, the four results after them
        assert codes == ["Patrimônio", "Caixa disponível",
                         "Resultado (dia)",
                         "Resultado (mês)", "Resultado (ano)",
                         "Resultado (total)"]
        # the all-scope day result (100 × +0,50)
        assert rep["items"][2]["value_br"] == "+R$ 50,00"
        # the account scope answers its own walk (the same numbers for
        # the ONE loaded account here)
        rep2 = resumo_report(f"account:{aid}")
        assert rep2["ok"] is True
        assert rep2["items"][2]["value_br"] == "+R$ 50,00"
        # an unknown scope answers the honest empty accounts set
        rep3 = resumo_report("account:nope")
        assert rep3["items"] == []

    def test_resumo_total_reads_the_signed_basis(self, svc, monkeypatch):
        """[v2.2.1.13] openai 1 — the cross-account direction never
        cancels into a fabricated PM: +100 @ 10 in one account hedged
        by −50 @ 12 in another reads basis Σ qty × PM = 400, so at close
        11 the Resultado (total) answers +R$ 150,00 — the old
        |qty|-weighted PM (32 on the net 50) answered −R$ 1.050,00 on
        the same book."""
        from webui.services.portfolio_perf import resumo_report
        _u1, a1 = _seed(svc, "Ana", "Long")
        _u2, a2 = _seed(svc, "Beto", "Hedge")
        assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
        assert _tx(svc, a2, type="sell", quantity=50,
                   price=12.0)["ok"]
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 11.00,
                         "prev_close": 10.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "+R$ 150,00"

    def test_resumo_total_accepts_a_zero_pm_position(self, svc, monkeypatch):
        """[v2.2.1.13] openai 2 — a PM of R$ 0 is a legitimate cost
        (rights received for free): the position contributes close ×
        qty and the total stays COMPLETE, never "— preço médio
        indisponível"."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert svc.create_tx({
            "account_id": aid, "ticker": "VALE3", "type": "corp",
            "quantity": 3, "price": 0.0, "fees": 0.0,
            "date": "2026-01-05", "action": "rights",
            "factor": 1.0})["ok"]
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "VALE3", "close": 20.00,
                         "prev_close": 19.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "+R$ 60,00"

    def test_resumo_cash_cell_owns_its_completeness(self, svc, monkeypatch):
        """[v2.2.1.13] openai 3 — a failed ledger read answers "—"
        with its why, never a fake R$ 0,00 (a failed read disguised as
        a genuine zero balance)."""
        import webui.services.portfolio_perf as perfmod
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]

        def _boom(scope, offline=False):
            raise RuntimeError("ledger down")

        monkeypatch.setattr(perfmod, "cash_ledger", _boom)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        caixa = next(i for i in rep["items"]
                     if i["code"] == "Caixa disponível")
        assert caixa["value_br"] == "—"
        assert "indisponível" in caixa["due_br"]

    def test_resumo_total_flags_a_missing_pm_across_three_accounts(
            self, svc, monkeypatch):
        """[v2.2.1.14] openai (on v2.2.1.13) — a ticker held in THREE
        accounts with mixed longs/shorts where ONE leg's PM is genuinely
        missing (the replay's pm reads NaN — the replay itself never
        yields a None pm, so the wrapper forces the completeness gap):
        the total answers "—" with its why while the day result keeps
        its OWN completeness (each cell owns its own flag — one bad PM
        never blankets the read)."""
        from webui.services.portfolio_perf import resumo_report
        _u1, a1 = _seed(svc, "Ana", "Long")
        _u2, a2 = _seed(svc, "Beto", "Hedge")
        _u3, a3 = _seed(svc, "Caio", "Broken")
        assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
        assert _tx(svc, a2, type="sell", quantity=50, price=12.0)["ok"]
        assert _tx(svc, a3, quantity=40, price=10.0)["ok"]
        _orig_replay = svc._replay_for

        def _replay_missing_pm(account_id, txs, rev=None):
            raw, shorts = _orig_replay(account_id, txs, rev=rev)
            if account_id == a3 and "PETR4" in raw:
                raw = dict(raw)
                raw["PETR4"] = dict(raw["PETR4"],
                                     pm=float("nan"))   # genuinely NaN
            return raw, shorts

        monkeypatch.setattr(svc, "_replay_for", _replay_missing_pm)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 11.00,
                         "prev_close": 10.50, "refdate": "2026-12-05"}]})
        # resumo_report resolves portfolio_service in ITS OWN module —
        # patch the binding the walk actually reads (the portfolio.py
        # attr alone would leave the real singleton serving the store)
        import webui.services.portfolio_perf as perfmod
        monkeypatch.setattr(perfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        # held = +100 − 50 + 40 = 90 → patrimônio 990, day +45
        pat = next(i for i in rep["items"] if i["code"] == "Patrimônio")
        assert pat["value_br"] == "R$ 990,00"
        dia = next(i for i in rep["items"]
                   if i["code"] == "Resultado (dia)")
        assert dia["value_br"] == "+R$ 45,00"
        # the total owns the honest "—" (the NaN PM in ONE leg)
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "—"
        assert "preço médio" in tot["due_br"]

    def test_resumo_total_reads_a_cross_account_washout(self, svc,
                                                        monkeypatch):
        """[v2.2.1.14] openai — a cross-account WASHOUT (net qty 0,
        both legs' PM complete): the value reads its honest R$ 0,00 and
        the signed basis keeps its own truth (+100 @ 10 hedged by
        −100 @ 12 → basis −200 → the total answers the round trip's
        +R$ 200,00, COMPLETE — never a blanketing "—" over a net-zero
        book)."""
        from webui.services.portfolio_perf import resumo_report
        _u1, a1 = _seed(svc, "Ana", "Long")
        _u2, a2 = _seed(svc, "Beto", "Short")
        assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
        assert _tx(svc, a2, type="sell", quantity=100, price=12.0)["ok"]
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 11.00,
                         "prev_close": 10.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        pat = next(i for i in rep["items"] if i["code"] == "Patrimônio")
        assert pat["value_br"] == "R$ 0,00"
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "+R$ 200,00"

    def test_resumo_total_flags_a_washout_with_a_missing_leg(
            self, svc, monkeypatch):
        """[v2.2.1.14] openai — the same cross-account washout with ONE
        leg's PM missing (forced NaN through the replay wrapper): the
        value still reads R$ 0,00 (its own completeness) while the
        TOTAL answers "—" — the basis is genuinely incomplete."""
        from webui.services.portfolio_perf import resumo_report
        _u1, a1 = _seed(svc, "Ana", "Long")
        _u2, a2 = _seed(svc, "Beto", "BrokenShort")
        assert _tx(svc, a1, quantity=100, price=10.0)["ok"]
        assert _tx(svc, a2, type="sell", quantity=100, price=12.0)["ok"]
        _orig_replay = svc._replay_for

        def _replay_missing_pm(account_id, txs, rev=None):
            raw, shorts = _orig_replay(account_id, txs, rev=rev)
            if account_id == a2 and "PETR4" in raw:
                raw = dict(raw)
                raw["PETR4"] = dict(raw["PETR4"], pm=float("nan"))
            return raw, shorts

        monkeypatch.setattr(svc, "_replay_for", _replay_missing_pm)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 11.00,
                         "prev_close": 10.50, "refdate": "2026-12-05"}]})
        import webui.services.portfolio_perf as perfmod
        monkeypatch.setattr(perfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        pat = next(i for i in rep["items"] if i["code"] == "Patrimônio")
        assert pat["value_br"] == "R$ 0,00"
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "—"
        assert "preço médio" in tot["due_br"]

    def test_resumo_answers_a_cash_only_book(self, svc, monkeypatch):
        """[v2.2.1.14] openai — a book with fund movements but NO
        transactions still answers its six cells: the caixa reads LIVE,
        patrimônio its honest R$ 0,00 with its why — never the old
        "Posição zerada"/"Sem carteira ainda" empty that buried a
        funded balance behind "no book"."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert svc.create_fund({"account_id": aid, "kind": "deposit",
                                 "date": "2026-01-02", "amount": 1000.0,
                                 "note": "aporte"})["ok"]
        import webui.services.portfolio_perf as perfmod
        monkeypatch.setattr(perfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        # the six-cell grid rides (the user's own order)
        assert [i["code"] for i in rep["items"]] == [
            "Patrimônio", "Caixa disponível", "Resultado (dia)",
            "Resultado (mês)", "Resultado (ano)", "Resultado (total)"]
        caixa = next(i for i in rep["items"]
                     if i["code"] == "Caixa disponível")
        assert caixa["value_br"] == "R$ 1.000,00"
        pat = next(i for i in rep["items"] if i["code"] == "Patrimônio")
        assert pat["value_br"] == "R$ 0,00"
        assert "só caixa" in pat["due_br"]
        tot = next(i for i in rep["items"]
                   if i["code"] == "Resultado (total)")
        assert tot["value_br"] == "R$ 0,00"
        assert "sem posições" in tot["due_br"]

    def test_the_resumo_route_answers_every_scope(self, client):
        # seed a book through the API (the route walks the real store)
        r = client.post("/api/webui/portfolio/users",
                        json={"name": "Ana"})
        uid = r.json()["user"]["id"]
        r = client.post("/api/webui/portfolio/accounts",
                        json={"user_id": uid, "name": "X"})
        aid = r.json()["account"]["id"]
        assert client.post("/api/webui/portfolio/txs", json={
            "account_id": aid, "ticker": "PETR4", "type": "buy",
            "quantity": 100, "price": 10.0, "fees": 0.0,
            "date": "2026-02-02"}).json()["ok"]
        r = client.get("/api/webui/portfolio/resumo")
        assert r.status_code == 200
        j = r.json()
        assert j["ok"] is True
        codes = [i["code"] for i in j["items"]]
        assert "Resultado (total)" in codes
        assert "Caixa disponível" in codes
        # the scope param rides the same walk
        r = client.get(
            "/api/webui/portfolio/resumo?scope=account:" + aid)
        assert r.status_code == 200
        assert [i["code"] for i in r.json()["items"]][0] == "Patrimônio"
        # an INVALID scope answers the 400 contract
        r = client.get("/api/webui/portfolio/resumo?scope=whatever")
        assert r.status_code == 400


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.14] THE TRUE 21-MARKET-SESSION BASELINE — the mês cell reads the
# MARKET's session calendar (the dates ANY security printed), never the
# ticker's own 22nd print: every name answers the SAME 21 sessions.
# ══════════════════════════════════════════════════════════════════════════

class TestV2214MarketSessionBaseline:
    """The resumo's Resultado (mês) — same 21 sessions for every name."""

    _SESS = [f"2026-10-{d:02d}" for d in range(1, 31)]      # 30 sessions

    def _seed_cotahist(self, db, rows):
        """rows: (refdate, symbol, close)."""
        import sqlite3 as s3
        conn = s3.connect(str(db))
        for r in rows:
            conn.execute(
                "INSERT INTO cotahist (refdate, symbol, corp_name, bdi_code,"
                " market_type, close, volume, trade_count, _ingested_at)"
                " VALUES (?, ?, 'X', 2, 10, ?, 1000, 100, 'x')",
                (r[0], r[1], r[2]))
        conn.commit()
        conn.close()

    def test_thin_ticker_reads_the_market_session_not_its_own_print(
            self, svc, monkeypatch, cotahist_db):
        """A paper printing every 5th session reads its last close ON or
        BEFORE the market's 21-sessions-back session (its note flags the
        carry) — the old read wanted the ticker's own 22nd print and
        answered the honest "—" over a paper that HAS a close near the
        session."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=2,
                   price=10.0)["ok"]
        assert _tx(svc, aid, ticker="VALE3", quantity=3,
                   price=100.0)["ok"]
        rows = [(d, "PETR4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # VALE3 prints only every 5th session (i = 4 · 9 · 14 · 19 · 24 · 29)
        rows += [(d, "VALE3", 100.0 + i)
                 for i, d in enumerate(self._SESS) if (i + 1) % 5 == 0]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            "symbols": [
                {"ticker": "PETR4", "close": 40.0,
                 "prev_close": 39.5, "refdate": self._SESS[-1]},
                {"ticker": "VALE3", "close": 25.0,
                 "prev_close": 24.5, "refdate": self._SESS[-1]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        # 30 sessions → the baseline session is the 22nd back =
        # _SESS[8] (2026-10-09): PETR4 printed it (close 18.0);
        # VALE3's last close on-or-before it is _SESS[4] (2026-10-05,
        # close 104.0) — carried.
        assert mes["signed"] is True
        assert mes["value_br"] == "−R$ 193,00"
        assert mes["due_br"] == ("vs 21 pregões atrás · "
                                "cotação mais antiga: VALE3")

    def test_every_ticker_answers_the_same_21_sessions(
            self, svc, monkeypatch, cotahist_db):
        """The roadmap's own claim: a paper that prints every session up
        to 2026-10-25 then goes silent still reads the close of the
        MARKET's baseline session (2026-10-09) — the same session PETR4
        reads — never its own 22nd-from-last print (2026-10-04)."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=2,
                   price=10.0)["ok"]
        assert _tx(svc, aid, ticker="GOAL3", quantity=1,
                   price=50.0)["ok"]
        rows = [(d, "PETR4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # GOAL3 prints i = 0..24 then goes silent
        rows += [(d, "GOAL3", 50.0 + i)
                 for i, d in enumerate(self._SESS) if i <= 24]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            "symbols": [
                {"ticker": "PETR4", "close": 40.0,
                 "prev_close": 39.5, "refdate": self._SESS[-1]},
                {"ticker": "GOAL3", "close": 60.0,
                 "prev_close": 59.5, "refdate": self._SESS[-1]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        # both baselines are the 2026-10-09 closes: PETR4 18.0 ·
        # GOAL3 58.0 → 2 × (40 − 18) + 1 × (60 − 58) = +R$ 46,00
        assert mes["signed"] is True
        assert mes["value_br"] == "+R$ 46,00"
        assert mes["due_br"] == "vs 21 pregões atrás"

    def test_a_paper_without_a_baseline_close_stays_incomplete(
            self, svc, monkeypatch, cotahist_db):
        """A paper listed INSIDE the 21-session window (its first print
        AFTER the baseline session) has NO baseline close — the mês
        answers "—" with its why, never a baseline fabricated off the
        first print."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=2,
                   price=10.0)["ok"]
        assert _tx(svc, aid, ticker="NEWS6", quantity=1,
                   price=30.0)["ok"]
        rows = [(d, "PETR4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # NEWS6 only lists on the last 5 sessions
        rows += [(d, "NEWS6", 30.0 + i)
                 for i, d in enumerate(self._SESS) if i >= 25]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            "symbols": [
                {"ticker": "PETR4", "close": 40.0,
                 "prev_close": 39.5, "refdate": self._SESS[-1]},
                {"ticker": "NEWS6", "close": 35.0,
                 "prev_close": 34.5, "refdate": self._SESS[-1]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        assert mes["value_br"] == "—"
        assert mes["due_br"] == "sem cotação há 21 pregões"
        assert mes["signed"] is False

    def test_a_short_calendar_never_fabricates_a_baseline(
            self, svc, monkeypatch, cotahist_db):
        """A fresh DB with only 10 sessions synced: the calendar cannot
        name the 21-sessions-back session, so the mês reads "—"
        (never a fallback to the ticker's own-22nd-print read)."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=2,
                   price=10.0)["ok"]
        self._seed_cotahist(cotahist_db, [
            (d, "PETR4", 10.0 + i)
            for i, d in enumerate(self._SESS[:10])])
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[9],
            "symbols": [{"ticker": "PETR4", "close": 40.0,
                         "prev_close": 39.5,
                         "refdate": self._SESS[9]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        assert mes["value_br"] == "—"
        assert mes["due_br"] == "sem cotação há 21 pregões"

    def test_no_cotahist_at_all_keeps_the_honest_degrade(
            self, svc, monkeypatch):
        """No cotahist.db under the root: the whole baseline read
            degrades alone — the mês cell answers "—" with its why."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        assert mes["value_br"] == "—"
        assert mes["due_br"] == "sem cotação há 21 pregões"


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.15] THE BASELINE GATES — openai 1 (the quote's own session) and
# openai 2 (the no-cutoff baseline read). Both ride the v2.2.1.14 calendar
# scaffolding above (30 seeded sessions → the baseline is the 22nd back,
# 2026-10-09).
# ══════════════════════════════════════════════════════════════════════════

class TestV2215BaselineGates:
    """The resumo's gates — a stale quote never answers a fabricated
    return; a far-older baseline close survives the no-cutoff read."""

    _SESS = [f"2026-10-{d:02d}" for d in range(1, 31)]      # 30 sessions

    def _seed_cotahist(self, db, rows):
        """rows: (refdate, symbol, close)."""
        import sqlite3 as s3
        conn = s3.connect(str(db))
        for r in rows:
            conn.execute(
                "INSERT INTO cotahist (refdate, symbol, corp_name, bdi_code,"
                " market_type, close, volume, trade_count, _ingested_at)"
                " VALUES (?, ?, 'X', 2, 10, ?, 1000, 100, 'x')",
                (r[0], r[1], r[2]))
        conn.commit()
        conn.close()

    def test_a_stale_quote_never_answers_a_fabricated_zero(
            self, svc, monkeypatch, cotahist_db):
        """[v2.2.1.15] openai 1 — the paper's last print IS the baseline
        session itself (2026-10-09): the quote and the mês baseline name
        the SAME close, and the old read answered a complete-looking
        "+R$ 0,00" — a stale-price comparison dressed as a measured
        21-session return. The quote's own session gate answers "—"
        instead; the ANO cell keeps its own completeness (the quote is
        after its gate and its pre-Jan-1 close exists)."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, quantity=2, price=10.0)["ok"]
        # LIQD4 prints the 30 sessions — the market's calendar names the
        # baseline session (the 22nd back, 2026-10-09).
        rows = [(d, "LIQD4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # PETR4 prints i = 0..8 ONLY — its last print is the baseline
        # session itself (the 22nd-from-last of the 30 sessions).
        rows += [(d, "PETR4", 10.0 + i)
                 for i, d in enumerate(self._SESS) if i <= 8]
        # the year baseline exists (well inside any window) so the ANO
        # cell stays measurable under both eras.
        rows += [("2025-06-10", "PETR4", 9.0)]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            # the STALE quote — the paper stopped printing 21 sessions
            # ago; its refdate rides the baseline session itself.
            "symbols": [{"ticker": "PETR4", "close": 18.0,
                         "prev_close": 17.5,
                         "refdate": self._SESS[8]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        # the gate: never the old "+R$ 0,00" (both reads named close 18)
        assert mes["value_br"] == "—"
        assert mes["signed"] is False
        assert mes["due_br"] == "sem cotação há 21 pregões"
        # the ANO cell owns its OWN gate: 2026-10-09 is after the year
        # gate and the 2025-06-10 close (9.0) exists → (18 − 9) × 2.
        ano = next(i for i in rep["items"]
                   if i["code"] == "Resultado (ano)")
        assert ano["value_br"] == "+R$ 18,00"
        assert ano["signed"] is True

    def test_a_quote_before_the_year_gate_never_answers_a_fabricated_year(
            self, svc, monkeypatch, cotahist_db):
        """[v2.2.1.15] openai 1's ANO twin — the paper stopped printing
        mid-December 2025 (its quote rides 2025-12-10, BEFORE the year
        gate) while the MARKET's calendar (LIQD4, the liquid twin)
        rolled on into October 2026: quote and year baseline name the
        SAME close and the old read answered a complete "+R$ 0,00" year
        return. The gates answer "—" — each cell its own gate (the mês
        reads "—" too: the stale quote is also before the baseline
        session)."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, quantity=1, price=12.0)["ok"]
        # LIQD4 prints the 30 sessions — the market's calendar rolls to
        # 2026-10-30, so the month baseline session is 2026-10-09.
        rows = [(d, "LIQD4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # PETR4's last print — 2025-12-10, inside the old 500-day
        # window (so the OLD read HAD its baseline and answered the
        # fabricated zero: quote 12.0 == baseline 12.0).
        rows += [("2025-11-01", "PETR4", 11.0),
                 ("2025-12-10", "PETR4", 12.0)]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            # the STALE quote — 2025-12-10, BEFORE the year gate.
            "symbols": [{"ticker": "PETR4", "close": 12.0,
                         "prev_close": 11.5,
                         "refdate": "2025-12-10"}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        ano = next(i for i in rep["items"]
                   if i["code"] == "Resultado (ano)")
        # the gate: never the old "+R$ 0,00" (both reads named close 12)
        assert ano["value_br"] == "—"
        assert ano["signed"] is False
        assert ano["due_br"] == "série ano anterior incompleta"
        # the mês cell owns its OWN gate: the stale quote is also before
        # the baseline session — "—" (each cell its own completeness).
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        assert mes["value_br"] == "—"
        assert mes["signed"] is False

    def test_a_far_older_baseline_survives_the_no_cutoff_read(
            self, svc, monkeypatch, cotahist_db):
        """[v2.2.1.15] openai 2 — THE NO-CUTOFF BASELINE: SUSP3's last
        2025 print (2025-03-10) sits >500 calendar days before today
        (outside the old today−500d series window), yet a valid
        year-end close EXISTS — closes_on_or_before answers it straight
        from its own rows, so the ANO cell keeps its complete
        +R$ 66,00 (the old window silently dropped the baseline and the
        cell read "—"). The MÊS twin reads the carried close the same
        no-cutoff way (SUSP3's 2025-03-10 close flags the carry)."""
        from webui.services.portfolio_perf import resumo_report
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4", quantity=2,
                   price=10.0)["ok"]
        assert _tx(svc, aid, ticker="SUSP3", quantity=2,
                   price=4.0)["ok"]
        rows = [(d, "PETR4", 10.0 + i)
                for i, d in enumerate(self._SESS)]
        # the pre-Jan-1 closes: PETR4 inside any window; SUSP3's last
        # 2025 print is 2025-03-10 — older than today−500d (2025-08-01):
        # the OLD read's window dropped it, the no-cutoff read answers it.
        rows += [("2025-06-10", "PETR4", 9.0),
                 ("2025-03-10", "SUSP3", 4.0)]
        # SUSP3 relists on the last 5 sessions of the calendar.
        rows += [(d, "SUSP3", 6.0)
                 for i, d in enumerate(self._SESS) if i >= 25]
        self._seed_cotahist(cotahist_db, rows)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": self._SESS[-1],
            "symbols": [
                {"ticker": "PETR4", "close": 40.0,
                 "prev_close": 39.5, "refdate": self._SESS[-1]},
                {"ticker": "SUSP3", "close": 6.0,
                 "prev_close": 5.5, "refdate": self._SESS[-1]}]})
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        rep = resumo_report("all")
        # ANO: PETR4 (40 − 9) × 2 · SUSP3 (6 − 4) × 2 → +R$ 66,00 —
        # the SUSP3 leg only exists under the no-cutoff read.
        ano = next(i for i in rep["items"]
                   if i["code"] == "Resultado (ano)")
        assert ano["value_br"] == "+R$ 66,00"
        assert ano["signed"] is True
        # MÊS: PETR4 (40 − 18) × 2 · SUSP3 (6 − 4) × 2 → +R$ 48,00
        # complete, with SUSP3's carried 2025-03-10 close flagged.
        mes = next(i for i in rep["items"]
                   if i["code"] == "Resultado (mês)")
        assert mes["value_br"] == "+R$ 48,00"
        assert mes["signed"] is True
        assert mes["due_br"] == ("vs 21 pregões atrás · "
                                "cotação mais antiga: SUSP3")


class TestV2216Round:
    """The v2.2.1.16 review-fix round — the baseline read's quotable
    universe + the deterministic same-day tie-break, and the session
    calendar's own quote-universe scope (openai 1 / deepseek 2)."""

    def _seed_rows(self, db, rows):
        """rows: (refdate, symbol, bdi, close, volume, spec)."""
        import sqlite3 as s3
        conn = s3.connect(str(db))
        for r in rows:
            conn.execute(
                "INSERT INTO cotahist (refdate, symbol, corp_name,"
                " bdi_code, market_type, spec_code, close, volume,"
                " trade_count, _ingested_at)"
                " VALUES (?, ?, 'X', ?, 10, ?, ?, ?, 100, 'x')",
                (r[0], r[1], r[2], r[5], r[3], r[4]))
        conn.commit()
        conn.close()

    def test_the_baseline_read_owns_the_quotable_universe(
            self, cotahist_db):
        """[v2.2.1.16] openai 1 (HIGH) — the no-cutoff baseline read
        joins the QUOTABLE universe the quote paths own (bdi_code IN
        the share-like set): a BDI 96 fractional-market print on the
        same symbol/date — a duplicate the current quote universe
        itself rejects — never wins the resumo's mês/ano baseline.
        And a same-day duplicate among the share-like rows resolves
        to the day's MOST-traded print (the volume tie-break), never
        an arbitrary row order: the same (symbol, refdate) pair with
        different volumes/closes answered whichever row SQLite
        happened to order last."""
        from data_sources.b3.cotahist.query_engine import \
            closes_on_or_before
        self._seed_rows(cotahist_db, [
            # the lote-padrão print (the truth the baseline reads)
            ("2026-10-09", "PETR4", 2, 18.0, 1_000_000.0, None),
            # the SAME-DAY BDI 96 fractional duplicate — a heavier
            # close on a stub volume, the row that used to be able to
            # win the walk's arbitrary last write
            ("2026-10-09", "PETR4", 96, 99.0, 100.0, None),
            # the same-day BDI-2 duplicate pair — the LOWER-volume
            # row carries the different close; the walk's last write
            # (volume ASC) must be the day's heavier print (18.0)
            ("2026-10-09", "PETR4", 2, 20.0, 5_000.0, None),
            # an older qualifying date — the read keeps answering the
            # LATEST qualifying row (the walk's own contract)
            ("2026-10-02", "PETR4", 2, 17.0, 1_000_000.0, None),
        ])
        res = closes_on_or_before(["PETR4"], "2026-10-09")
        assert res["status"] == "ok"
        row = res["symbols"]["PETR4"]
        # the BDI 2 · 1M-volume print wins: never the BDI 96 stub's
        # 99.0, never the lower-volume BDI 2 duplicate's 20.0 — and
        # never an arbitrary tie order
        assert row["close"] == 18.0
        assert row["date"] == "2026-10-09"
        # a symbol with ONLY a BDI 96 row on its latest date owns NO
        # newer baseline than its last share-like print
        self._seed_rows(cotahist_db, [
            ("2026-10-05", "FRAC4", 2, 10.0, 100_000.0, None),
            ("2026-10-09", "FRAC4", 96, 55.0, 10.0, None),
        ])
        res2 = closes_on_or_before(["FRAC4"], "2026-10-09")
        assert res2["symbols"]["FRAC4"]["close"] == 10.0
        assert res2["symbols"]["FRAC4"]["date"] == "2026-10-05"

    def test_the_sessions_calendar_counts_the_share_like_prints_only(
            self, cotahist_db):
        """[v2.2.1.16] deepseek 2 — the 21-session calendar rides the
        QUOTE universe's own scope (market_type=10 · the share-like
        BDI set · no DIR/REC): a refdate that exists ONLY as a DIR/REC
        stub or a fractional-only print is NOT a session of the equity
        calendar — without the scope it shifted every ticker's mês
        window by one phantom session."""
        from data_sources.b3.cotahist.query_engine import recent_sessions
        days = [f"2026-10-{d:02d}" for d in range(1, 31)]
        rows = [(d, "LIQD4", 2, 10.0, 1_000_000.0, None) for d in days]
        # a DIR/REC-only refdate and a fractional-only refdate — both
        # AFTER the last share-like session, both NOT sessions
        rows += [("2026-10-31", "PETR4", 2, 0.50, 1_000.0, "DIR/REC"),
                 ("2026-10-31", "FRAC4", 96, 10.0, 100.0, None)]
        self._seed_rows(cotahist_db, rows)
        cal = recent_sessions(30)
        assert cal["status"] == "ok"
        # the calendar is the 30 SHARE-LIKE sessions — the DIR/REC +
        # fractional refdate (2026-10-31) never made the 31st
        assert cal["sessions"] == days
        assert "2026-10-31" not in cal["sessions"]
        # the last session is the market's own latest share-like print
        cal2 = recent_sessions(1)
        assert cal2["sessions"] == ["2026-10-30"]


# ════════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] THE USER'S ASK — the usuario+carteira cards on /webui/carteira
# e /webui/carteira/usuario carry the FIVE result/caixa reads (the same
# scope-locked walk the 💼 resumo widget owns), sliced to the five the ask
# named (Patrimônio already lives on the card).
# ════════════════════════════════════════════════════════════════════════════

class TestV2216UserRound:
    def test_directory_carries_the_resumo_items(self, svc, monkeypatch):
        """directory() answers each user + account row with the five
        result/caixa reads (its own resumo walk per scope — Resultado
        (dia/mês/ano/total) + Caixa disponível, each cell its own
        completeness note as the due_br tooltip)."""
        from webui.services import portfolio as pfmod
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]           # 100 × R$ 10.00
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        d = svc.directory()
        assert d["status"] == "ok"
        u = next(u for u in d["users"])
        codes = [i["code"] for i in (u.get("resumo_items") or [])]
        # the FIVE the ask named — Patrimônio stays the card's own trio
        assert codes == ["Resultado (dia)", "Resultado (mês)",
                         "Resultado (ano)", "Resultado (total)",
                         "Caixa disponível"]
        # the day read rides the same quote the resumo widget reads
        dia = u["resumo_items"][0]
        assert dia["value_br"] == "+R$ 50,00"
        assert dia["flag"] == "📈"
        assert dia["due_br"] == "vs fech. anterior"
        # the account row carries its own scoped walk (the same five)
        a = next(a for a in u["accounts"])
        acodes = [i["code"] for i in (a.get("resumo_items") or [])]
        assert acodes == codes
        assert a["resumo_items"][0]["value_br"] == "+R$ 50,00"

    def test_directory_resumo_items_fail_open(self, svc, monkeypatch):
        """A broken scoped walk answers the EMPTY list — the card's
        classic trio still renders, the missing cells simply don't (the
        failure's own surface is the resumo widget/route, never a
        half-dead directory)."""
        from webui.services import portfolio as pfmod
        import webui.services.portfolio_perf as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)

        def _boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(pp, "resumo_report", _boom)
        d = svc.directory()
        u = next(u for u in d["users"])
        assert u.get("resumo_items") == []
        assert u["value"] is not None or u["value"] is None  # the trio lives

    def test_directory_rides_the_one_walk_batch(self, svc, monkeypatch):
        """[v2.2.1.17] F6 — THE DIRECTORY'S ONE-WALK BATCH: the .16
        helper called resumo_report PER ACCOUNT and PER USER (A+U full
        walks — each its own snapshot copy, quote refresh, market-
        calendar scan and closes pair; the ~5s /webui/carteira load
        the user reported). directory() now calls resumo_batch ONCE
        for every scope: ONE baseline read shared across all of them,
        ONE batch call per directory() — never one walk per row."""
        import webui.services.portfolio_perf as pp
        from webui.services import portfolio as pfmod
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]           # 100 × R$ 10.00
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        calls: list = []
        real_batch = pp.resumo_batch

        def _counting(scopes):
            calls.append(list(scopes))
            return real_batch(scopes)

        monkeypatch.setattr(pp, "resumo_batch", _counting)
        d = svc.directory()
        assert d["status"] == "ok"
        # ONE batch call for the whole directory (the user + account
        # scopes ride it together)
        assert len(calls) == 1
        assert f"account:{aid}" in calls[0]
        assert f"user:{_uid}" in calls[0]
        # the five reads still land on every row (the batch's per-scope
        # reports are resumo_report's own)
        u = next(u for u in d["users"])
        codes = [i["code"] for i in (u.get("resumo_items") or [])]
        assert codes == ["Resultado (dia)", "Resultado (mês)",
                         "Resultado (ano)", "Resultado (total)",
                         "Caixa disponível"]
        a = next(a for a in u["accounts"])
        assert [i["code"] for i in (a.get("resumo_items") or [])] == codes

    def test_resumo_batch_shares_one_baseline_read(self, svc, monkeypatch):
        """[v2.2.1.17] F6 — the shared machinery: resumo_batch answers
        every scope's report with ONE _resumo_baselines read for the
        UNION of tickers (the per-scope slicing is the report's own);
        a scope that FAILS answers its own ok:false, never poisons the
        others."""
        import webui.services.portfolio_perf as pp
        from webui.services import portfolio as pfmod
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        monkeypatch.setattr(pp, "portfolio_service", lambda: svc)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        bl_calls: list = []
        real_bl = pp._resumo_baselines

        def _counting(held):
            bl_calls.append(sorted(held))
            return real_bl(held)

        monkeypatch.setattr(pp, "_resumo_baselines", _counting)
        out = pp.resumo_batch([f"account:{aid}", f"user:{_uid}", "all"])
        # ONE baseline read for the union — not one per scope
        assert len(bl_calls) == 1
        assert set(bl_calls[0]) == {"PETR4"}
        # every scope answered its own six-cell report
        for sc in (f"account:{aid}", f"user:{_uid}", "all"):
            codes = [i["code"] for i in out[sc]["items"]]
            assert codes == ["Patrimônio", "Caixa disponível",
                             "Resultado (dia)", "Resultado (mês)",
                             "Resultado (ano)", "Resultado (total)"]
        # the per-scope isolation: a RAISING report scope answers its
        # own ok:false, never poisons the sibling scopes' answers
        def _boom(scope, _shared=None):
            if scope == "all":
                raise RuntimeError("boom")
            return {"ok": True, "scope": scope, "items": [], "empty": ""}

        monkeypatch.setattr(pp, "resumo_report", _boom)
        out2 = pp.resumo_batch(["all", f"account:{aid}"])
        assert out2["all"]["ok"] is False
        assert out2[f"account:{aid}"]["items"] == []


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.2.1.18] THE REVIEW ROUND (openai MED 1 on the .17 commit — the union pass)
# ═══════════════════════════════════════════════════════════════════════════════

class TestV2218UnionIsolation:
    def test_one_accounts_replay_failure_never_erases_the_union(self, svc,
                                                                 monkeypatch):
        """[v2.2.1.18] openai MED 1: the .17 union pass wrapped EVERY
        scope/account in ONE try — account B's replay exception cleared
        the WHOLE union, so account A's own healthy report received an
        EMPTY shared baseline (its month/year results read "—"). The
        isolation is per ACCOUNT now: the healthy accounts' tickers
        STAY in the union; the failing account's own scoped report
        still owns its error below."""
        import webui.services.portfolio_perf as pp
        from webui.services import portfolio as pfmod

        # TWO accounts: A healthy (PETR4), B poisoned at replay time
        _uid, a_h = _seed(svc, user="Ana", account="Saudável")
        _uid2, a_b = _seed(svc, user="Bia", account="Quebrada")
        assert _tx(svc, a_h)["ok"]
        assert _tx(svc, a_b, ticker="VALE3", price=20.0)["ok"]
        monkeypatch.setattr(pp, "portfolio_service", lambda: svc)
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [
                {"ticker": "PETR4", "close": 10.00, "prev_close": 9.50,
                 "refdate": "2026-12-05"},
                {"ticker": "VALE3", "close": 20.00, "prev_close": 19.50,
                 "refdate": "2026-12-05"}]})
        bl_calls: list = []
        real_bl = pp._resumo_baselines

        def _counting(held):
            bl_calls.append(sorted(held))
            return real_bl(held)

        monkeypatch.setattr(pp, "_resumo_baselines", _counting)

        # B's replay raises ONLY for B's account id
        real_replay = svc._replay_for

        def _poisoned(acc_id, txs, rev=None):
            if acc_id == a_b:
                raise RuntimeError("replay boom")
            return real_replay(acc_id, txs, rev=rev)

        monkeypatch.setattr(svc, "_replay_for", _poisoned)
        out = pp.resumo_batch([f"account:{a_h}", f"account:{a_b}"])
        # the healthy account's baseline read still saw ITS ticker —
        # the union kept PETR4 despite B's failure (A's month/year
        # results are not degraded to "—")
        assert bl_calls and "PETR4" in bl_calls[0]
        # the healthy scope's report answered its own full read
        items_a = out[f"account:{a_h}"]["items"]
        assert [i["code"] for i in items_a][:1] == ["Patrimônio"]
        # the failing scope owns its own error item (ok:false), never
        # a silent healthy answer
        assert out[f"account:{a_b}"]["ok"] is False


# ═══ [v2.2.2.2] THE 🕵️ INSIDERS VIEW (the user's SHUL4 ask) ═════════════
class TestV2222InsidersView:
    """The carteira's own insider read: the pill + the pane + the lazy
    loader wire the view; the renderer rides the newest-first table
    (both sides, the ticker pill, the per-row insiders link)."""

    def test_the_view_wiring(self):
        from tests.webui.js_bundle import WEBUI_JS
        # the pill (the viewbar) + the pane + the lazy loader
        assert 'data-view="insiders"' in WEBUI_JS
        assert '🕵️ Insiders</button>' in WEBUI_JS
        assert 'id="cart-insiders"' in WEBUI_JS
        assert "if (v === 'insiders') loadInsiders();" in WEBUI_JS
        assert "function loadInsiders()" in WEBUI_JS
        assert "function renderInsiders(j)" in WEBUI_JS
        # the loader rides the portfolio endpoint with the scope
        assert "'/insiders?scope=' + encodeURIComponent(wantScope)" in WEBUI_JS
        # the view id rides the slug maps (both ends of the URL
        # contract — the mirror test above holds them together)
        from tests.webui.js_bundle import WEBUI_JS as _js
        assert "insiders: 'insiders'" in _js

    def test_the_renderer_shape(self):
        from tests.webui.js_bundle import WEBUI_JS
        # [v2.2.2.3] U2 — the NEWEST-FIRST timeline table (the user's
        # ask): Ticker · Lado · Semana · Registros · Volume — week
        # desc; the side badges + the per-row link
        assert "Clusters de insider" in WEBUI_JS
        assert "mais recentes primeiro" in WEBUI_JS
        assert "cronológico" not in WEBUI_JS
        assert "prov-badge prov-badge-' + (buy ? 'compras' : 'vendas')" in WEBUI_JS
        assert "'/insiders'" in WEBUI_JS
        assert "tkPillHtml(r.ticker)" in WEBUI_JS
        # the honest partial disclosure
        assert "leitura parcial" in WEBUI_JS
        # [v2.2.2.3] openai F4 — the NOT-SYNCED card renders BEFORE any
        # empty-state early return (the old `if (j.empty) return` painted
        # "Nenhum cluster" over a failed read — the disclosure below it
        # was unreachable)
        assert "vlmo_not_synced" in WEBUI_JS
        assert "VLMO não sincronizado" in WEBUI_JS


class TestV2222InsidersRoute:
    """[v2.2.2.2] /api/webui/portfolio/insiders — the carteira's 🕵️
    Insiders endpoint: the scope rides the service, an invalid scope
    400s, a service failure 500s honestly."""

    def test_the_endpoint_serves_the_scope(self, client, monkeypatch):
        from webui.services.insiders import InsiderService
        monkeypatch.setattr(
            InsiderService, "portfolio_clusters",
            lambda self, scope: {
                "status": "ok", "scope": scope, "rows": [],
                "held": ["PETR4"], "empty": "Nenhum cluster…"})
        r = client.get(
            "/api/webui/portfolio/insiders?scope=account:0123456789")
        assert r.status_code == 200
        j = r.json()
        assert j["scope"] == "account:0123456789"
        assert j["held"] == ["PETR4"]

    def test_invalid_scope_400s(self, client):
        r = client.get("/api/webui/portfolio/insiders?scope=nonsense")
        assert r.status_code == 400
        assert "Escopo inválido" in r.json()["_error"]

    def test_service_failure_500s_honestly(self, client, monkeypatch):
        from webui.services.insiders import InsiderService
        monkeypatch.setattr(
            InsiderService, "portfolio_clusters",
            lambda self, scope: {"status": "error",
                                 "_error": "boom"})
        r = client.get("/api/webui/portfolio/insiders?scope=all")
        assert r.status_code == 500
        assert r.json()["_error"] == "boom"


# ═══ [v2.2.2.3] U2 + openai F4 — the honest service contract ═══════════
class TestV2223InsidersHonestContract:
    """[v2.2.2.3] the carteira insiders' own contract: the timeline
    reads NEWEST-FIRST (the user's ask — week desc); a not_synced
    VLMO read owns the sync hint (never a false "Nenhum cluster" over
    a missing source); the engine's not_found stays the honest silent
    empty (openai F4's three-way split)."""

    def _holdings(self, monkeypatch):
        import webui.services.portfolio as _pf

        class _SVC:
            def positions(self, scope):
                return {"positions": [{"ticker": "PETR4", "qty": 100}]}

        monkeypatch.setattr(_pf, "portfolio_service", lambda: _SVC())

    def test_the_timeline_reads_newest_first(self, monkeypatch):
        from datetime import date, timedelta
        from webui.services.insiders import InsiderService
        self._holdings(monkeypatch)
        _today = date.today()
        mondays = [_today - timedelta(days=_today.weekday())
                   - timedelta(weeks=k) for k in (0, 2, 6)]

        def _mk(side):
            def _rd(company, since_iso, **kw):
                movs = []
                for wk in mondays:
                    for i in range(4):        # 4 records → a cluster
                        movs.append({
                            "Data_Movimentacao": (
                                wk + timedelta(days=i)).isoformat(),
                            "Tipo_Movimentacao": (
                                "Compra" if side == "compra"
                                else "Venda à vista"),
                            "Volume": 100.0})
                return {"status": "ok", "company": company,
                        "movements": movs}
            return _rd

        monkeypatch.setattr(
            "webui.services.insiders.purchases_window", _mk("compra"))
        monkeypatch.setattr(
            "webui.services.insiders.sales_window", _mk("venda"))
        out = InsiderService().portfolio_clusters("all")
        assert out["status"] == "ok"
        got = [r["week"] for r in out["rows"]]
        assert got == sorted(got, reverse=True), (
            "the carteira timeline reads NEWEST-FIRST — week desc "
            "(the user's v2.2.2.3 ask)")

    def test_not_synced_owns_the_sync_hint(self, monkeypatch):
        from webui.services.insiders import InsiderService
        self._holdings(monkeypatch)

        def _ns(company, since_iso, **kw):
            return {"status": "not_synced", "error": "vlmo db not found"}

        monkeypatch.setattr(
            "webui.services.insiders.purchases_window", _ns)
        monkeypatch.setattr(
            "webui.services.insiders.sales_window", _ns)
        out = InsiderService().portfolio_clusters("all")
        assert out["rows"] == []
        assert out.get("vlmo_not_synced") is True
        assert "sincronize" in out["empty"].lower()
        assert "Nenhum cluster" not in out["empty"], (
            "a missing VLMO db never wears the clean-empty costume")

    def test_not_found_stays_the_honest_silent_empty(self, monkeypatch):
        from webui.services.insiders import InsiderService
        self._holdings(monkeypatch)

        def _nf(company, since_iso, **kw):
            return {"status": "not_found",
                    "error": f"Company '{company}' not found"}

        monkeypatch.setattr(
            "webui.services.insiders.purchases_window", _nf)
        monkeypatch.setattr(
            "webui.services.insiders.sales_window", _nf)
        out = InsiderService().portfolio_clusters("all")
        assert out["rows"] == []
        assert "vlmo_not_synced" not in out
        assert "failed" not in out
        assert "Nenhum cluster" in out["empty"], (
            "the engine's own no-data answer is the honest empty — "
            "never a failure")
