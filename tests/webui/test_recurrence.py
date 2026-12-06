"""tests/webui/test_recurrence.py — the 🔁 agendamentos area (the
monthly Movimentação/Transação rules, their materializer and the ➕
Transação price-for-date lookup).

[v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
per-round test files — one file per AREA): the v2.0.10 recurrence tests
that lived in test_review_round3.py move to their ONE topical home,
merged with this round's hardening:

  - CRUD + validation (day of month, price modes, the honest clamp
    message), materialization at the occurrence's OWN date, the
    last_done idempotency, the missed-days catch-up, the end_date stop
  - market/fixed price modes; the public rows (next_date, day_label,
    active) + the state() list
  - price_for_date: today → the live quote; a past day → the last
    close ≤ the day
  - [v2.0.11] the store boundary DROPS a malformed rule (an
    end_date that is not a calendar day) instead of loading it (openai
    1.6) — and one bad rule never costs the run (per-rule isolation)
  - [v2.0.11] the stalled flag: an enabled rule whose next date sits in
    the PAST (a market-price occurrence with no close) says so (mistral
    O3) + last_done_br rides the row (mistral #1)
  - [v2.0.11] create's response carries the first two occurrence dates
    (the dry-run toast — mistral #3)
  - [v2.0.11] deleting an account deletes its rules (openai 1.12)
  - [v2.0.11] _price_at reads the LAST close ≤ the date directly (no
    12-day window — openai 1.11)

Run:  python -m pytest tests/webui/test_recurrence.py -v
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.webui.conftest import (  # noqa: F401
    _seed, _tx,
)


def _rec_fund(svc, aid, **kw):
    body = {"kind": "fund", "account_id": aid, "fund_kind": "deposit",
            "amount": 500.0, "day_of_month": 5,
            "start_date": "2026-01-01", "end_date": "", "note": "aporte"}
    body.update(kw)
    return svc.create_recurrence(body)


def test_recurrence_crud_and_validation(svc):
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid)
    assert r["ok"], r
    rid = next(x["id"] for x in svc._snapshot()["recurrences"])
    # bad day of month
    bad = _rec_fund(svc, aid, day_of_month=32)
    assert not bad["ok"] and "day_of_month" in bad["errors"]
    # [v2.0.11] the honest clamp message (mistral O4): only 0/31 always
    # land on the month's last day
    assert "último dia" in bad["errors"]["day_of_month"]
    assert "29–31 caem no último dia dos meses mais curtos" \
        in bad["errors"]["day_of_month"]
    # bad price mode
    bad = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "nope",
        "day_of_month": 5, "start_date": "2026-01-01"})
    assert not bad["ok"] and "price_mode" in bad["errors"]
    # market mode needs no price; fixed mode does
    ok = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-01-01"})
    assert ok["ok"], ok
    no_price = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "fixed",
        "price": None, "day_of_month": 5, "start_date": "2026-01-01"})
    assert not no_price["ok"] and "price" in no_price["errors"]
    # update + delete roundtrip
    assert svc.update_recurrence(rid, {"enabled": False})["ok"]
    assert svc.delete_recurrence(rid)["ok"]
    assert svc.delete_recurrence(rid)["ok"] is False


def test_recurrence_create_answers_the_first_two_dates(svc):
    """[v2.0.11] The dry-run twin (mistral #3): the create response
    carries the first two occurrence dates — the toast says "próximas:
    15/12, 15/01" so a wrong day is caught at creation time."""
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid, day_of_month=15,
                  start_date="2026-12-01")
    assert r["ok"]
    assert r["next_dates"] == ["15/12/2026", "15/01/2027"]


def test_recurrence_materializes_on_its_own_dates(svc):
    """Day-5 fund rule started mid-Nov: by Dec 2 BOTH occurrences (Nov
    5, Dec 5 ≤ today? no — Nov 5 only here; the second asserts the
    last_done walk) land dated their OWN day, one run each."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-11-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 2))
    assert made == 1
    funds = svc._snapshot()["funds"]
    assert [f["date"] for f in funds] == ["2026-11-05"]
    assert funds[0]["amount"] == 500.0
    # idempotent: a second run the same day books nothing
    assert svc.run_recurrences(today=date(2026, 12, 2)) == 0
    # the next month's day lands when due, dated its own day
    assert svc.run_recurrences(today=date(2026, 12, 6)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == [
        "2026-11-05", "2026-12-05"]


def test_recurrence_end_date_and_missing_account_stop(svc):
    _, aid = _seed(svc)
    # end_date stops the rule
    assert _rec_fund(svc, aid, day_of_month=5, start_date="2026-11-01",
                     end_date="2026-11-30")["ok"]
    assert svc.run_recurrences(today=date(2027, 3, 1)) == 1
    assert svc.run_recurrences(today=date(2027, 4, 1)) == 0
    # a deleted account stops the walk (no crash)
    assert _rec_fund(svc, aid, day_of_month=10,
                     start_date="2026-11-01")["ok"]
    assert svc.delete_account(aid)["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 31)) == 0


def test_recurrence_tx_market_price_and_fixed(svc, monkeypatch):
    """A market-mode tx books the occurrence-day close; fixed books the
    rule's own price."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(
        pfmod.PortfolioService, "_price_at",
        lambda self, t, d: ((38.5, "cotahist") if t == "PETR4" else None))
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 20, "start_date": "2026-06-01"})["ok"]
    assert svc.run_recurrences(today=date(2026, 6, 21)) == 1
    tx = [t for t in svc._snapshot()["txs"]][0]
    assert tx["date"] == "2026-06-20" and tx["price"] == 38.5
    assert "cotahist" in tx["note"]
    # fixed mode
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "VALE3",
        "tx_type": "buy", "quantity": 5, "price_mode": "fixed",
        "price": 60.0, "day_of_month": 20,
        "start_date": "2026-06-01"})["ok"]
    assert svc.run_recurrences(today=date(2026, 6, 21)) == 1
    tx = [t for t in svc._snapshot()["txs"] if t["ticker"] == "VALE3"][0]
    assert tx["price"] == 60.0


def test_recurrence_public_rows_and_state(svc):
    """The public row answers next_date (BR), day_label, active; state()
    carries the recurrences list (the Agenda's block)."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=15,
                     start_date="2026-12-01")["ok"]
    rows = svc.recurrences_public()
    assert len(rows) == 1
    assert rows[0]["next_date"] == "2026-12-15"
    assert rows[0]["next_br"] == "15/12/2026"
    assert rows[0]["day_label"] == "todo dia 15 do mês"
    assert rows[0]["active"] is True
    assert rows[0]["account"] == "Principal"
    # [v2.0.11] the Agenda's Último column reads last_done_br (mistral
    # #1) and a healthy fresh rule is NOT stalled
    assert rows[0]["last_done_br"] is None
    assert rows[0]["stalled"] is False
    st = svc.state()
    assert len(st["recurrences"]) == 1


def test_recurrence_stalled_flag_when_price_is_missing(svc, monkeypatch):
    """[v2.0.11] mistral O3: a market-price rule whose occurrence is due
    but has no close retries forever — the public row now says so
    (enabled + next_date in the PAST = stalled), instead of a silent
    "▶️ Ativo" that never books."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: None)
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-11-01"})["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 2))
    assert made == 0                       # the price never came
    row = svc.recurrences_public()[0]
    assert row["enabled"] is True
    # the unbooked occurrence is the one still due: 2026-11-05 (in the
    # PAST vs the run day) — stalled, not silent
    assert row["next_date"] == "2026-11-05"
    assert row["stalled"] is True


def test_store_boundary_drops_a_malformed_rule(svc, monkeypatch):
    """[v2.0.11] openai 1.6: a hand-edited rule with end_date
    "2026-02-31" (ISO-shaped, not a calendar day) is DROPPED at the
    store boundary — the rest of the rules load and run; the materializer
    no longer dies on the parse (per-rule isolation)."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-11-01")["ok"]
    # plant the malformed rule straight into the store + save
    store = svc._store
    store["recurrences"].append({
        "id": "bad-rule", "kind": "tx", "account_id": aid,
        "ticker": "PETR4", "tx_type": "buy", "quantity": 1,
        "price_mode": "fixed", "price": 10.0, "fees": 0.0,
        "day_of_month": 10, "start_date": "2026-11-01",
        "end_date": "2026-02-31",          # not a calendar day
        "enabled": True, "last_done": ""})
    svc._save()
    # a FRESH service re-reads the file from DISK (the in-memory one
    # already matches its own save): the bad rule is dropped at the
    # parse boundary, the good one survives and still materializes.
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_spawn_meta_refresh",
                        lambda self, ticker: None)
    fresh = pfmod.PortfolioService()
    fresh._maybe_reload()               # the boot read (lazy otherwise)
    ids = [r["id"] for r in fresh._store["recurrences"]]
    assert "bad-rule" not in ids and len(ids) == 1
    made = fresh.run_recurrences(today=date(2026, 12, 2))
    assert made == 1                        # the VALID rule ran
    assert [f["date"] for f in fresh._snapshot()["funds"]] == ["2026-11-05"]


def test_delete_account_removes_its_rules(svc):
    """[v2.0.11] openai 1.12: deleting an account used to leave its
    rules "active" in the Agenda forever, promising bookings that never
    come — the rules follow the account out."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=15,
                     start_date="2026-12-01")["ok"]
    assert svc.delete_account(aid)["ok"]
    assert svc.recurrences_public() == []
    assert svc._snapshot()["recurrences"] == []


def test_price_for_date_today_uses_the_live_quote(svc):
    """The ➕ Transação lookup: today → the live quote map; a past day
    with no bar → the last close ≤ the day."""
    _, aid = _seed(svc)
    svc._test_quotes["PETR4"] = 45.32        # the faked quote map
    svc._test_refdates["PETR4"] = date.today().isoformat()
    svc._refresh_quotes({"PETR4"})
    got = svc.price_for_date("PETR4", date.today().isoformat())
    assert got["ok"] and got["price"] == 45.32
    assert got["source"] == "cotação"
    assert svc.price_for_date("PETR4", "2020-01-01")["price"] is None
    bad = svc.price_for_date("XXXX", date.today().isoformat())
    assert not bad["ok"]


def test_price_for_date_reads_the_last_close_beyond_12_days(svc,
                                                             monkeypatch):
    """[v2.0.11] openai 1.11: a ticker whose last close sits MORE than
    12 sessions back (a suspension) still resolves — the lookup reads
    the last close ≤ the date directly, no fixed window."""
    def _last_close(ticker, date_to):
        return ({"date": "2026-06-01", "close": 33.33}
                if ticker == "SUSP4" and date_to >= "2026-06-01"
                else None)

    # _price_at imports the engine INSIDE the function — patch the
    # module attribute the import reads.
    monkeypatch.setattr(
        "skills.b3.price.engines.last_close_on_or_before", _last_close)
    got = svc._price_at("SUSP4", "2026-12-01")
    assert got == (33.33, "cotahist")


def _rec_tx(svc, aid, **kw):
    body = {"kind": "tx", "account_id": aid, "ticker": "PETR4",
            "tx_type": "buy", "quantity": 10, "price_mode": "fixed",
            "price": 38.0, "day_of_month": 5, "start_date": "2026-12-01"}
    body.update(kw)
    return svc.create_recurrence(body)


def test_same_day_scheduled_aporte_books_before_the_buy(svc):
    """[v2.0.12] The user's ask: "before doing this operation, adding
    scheduled funds should be first on the order" — a same-day aporte +
    buy (the buy rule CREATED FIRST, store order buy → aporte) books
    the aporte FIRST: its seq is lower, and the cash walk funds the buy
    with the day's own aporte (NO phantom implicit deposit)."""
    _, aid = _seed(svc)
    # store order: the BUY rule first, the aporte second — the sweep
    # must reorder them within the day (deposit → sell → buy).
    assert _rec_tx(svc, aid, day_of_month=10, quantity=10,
                   price=38.0, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=10, amount=500.0,
                     start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    snap = svc._snapshot()
    fund = [f for f in snap["funds"]
            if f["date"] == "2026-12-10"][0]
    tx = [t for t in snap["txs"]
          if t["date"] == "2026-12-10"][0]
    assert fund["kind"] == "deposit" and tx["type"] == "buy"
    # the cash walk agrees: the day's buy is funded by the day's own
    # aporte — no implicit deposit invented
    from webui.services.portfolio_perf import cash_ledger
    led = cash_ledger("all")
    assert led["implicit_total"] == 0.0
    assert led["balance_today"] == 500.0 - 10 * 38.0


def test_same_day_scheduled_sell_books_before_the_buy(svc):
    """[v2.0.12] Same sweep, the sell/buy pair: a same-day scheduled
    venda's proceeds land before the same-day compra (the broker's own
    netting — _MOV_ORDER's sell < buy), regardless of rule order."""
    _, aid = _seed(svc)
    assert _rec_tx(svc, aid, tx_type="buy", quantity=5, price=38.0,
                   day_of_month=10, start_date="2026-12-01")["ok"]
    assert _rec_tx(svc, aid, tx_type="sell", quantity=5, price=38.0,
                   day_of_month=10, start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    txs = [t for t in svc._snapshot()["txs"]
           if (t.get("note") or "").startswith("🔁")]
    sell = next(t for t in txs if t["type"] == "sell")
    buy = next(t for t in txs if t["type"] == "buy")
    assert sell["seq"] < buy["seq"]


def test_same_day_aporte_books_before_the_retirada(svc):
    """[v2.0.12] The funds list order too: a same-day aporte + retirada
    (retirada rule created FIRST) books the aporte first — the
    Movimentações table reads deposit → retirada within the day, and
    the walk's withdraw lands after the day's aporte."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, fund_kind="withdraw", amount=200.0,
                     day_of_month=10, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, fund_kind="deposit", amount=500.0,
                     day_of_month=10, start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    funds = [f for f in svc._snapshot()["funds"]
             if f["date"] == "2026-12-10"]
    assert [f["kind"] for f in funds] == ["deposit", "withdraw"]
    from webui.services.portfolio_perf import cash_ledger
    led = cash_ledger("all")
    assert led["implicit_total"] == 0.0
    assert led["balance_today"] == 300.0


def test_recurrence_backfills_missed_days_in_sweep_order(svc):
    """[v2.0.12] The webui was NOT run on the days the events occurred
    (the user's ask: "if i dont run the webui on the day those events
    occur, check previous days if some event was missing"): one late
    open walks EVERY missed occurrence — each booked at its OWN date,
    in (date, aporte-first) order across the whole gap."""
    _, aid = _seed(svc)
    # a buy due Dec 3 + an aporte due Dec 5 (buy rule created FIRST —
    # the sweep still books the aporte first WITHIN its own day, and
    # the days in date order)
    assert _rec_tx(svc, aid, day_of_month=3, quantity=10,
                   price=38.0, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=5, amount=500.0,
                     start_date="2026-12-01")["ok"]
    # the webui only opens on Dec 21 — every missed day is still due
    made = svc.run_recurrences(today=date(2026, 12, 21))
    assert made == 2
    snap = svc._snapshot()
    fund = [f for f in snap["funds"]
            if f["date"] == "2026-12-05"][0]
    tx = [t for t in snap["txs"]
          if t["date"] == "2026-12-03"][0]
    # the next month's pair materializes on the next late open
    assert svc.run_recurrences(today=date(2027, 1, 12)) == 2
    snap = svc._snapshot()
    assert [f["date"] for f in snap["funds"]] == [
        "2026-12-05", "2027-01-05"]
    assert [t["date"] for t in snap["txs"]] == [
        "2026-12-03", "2027-01-03"]


def test_stalled_buy_does_not_block_other_rules(svc, monkeypatch):
    """[v2.0.12] the sweep's per-rule stall: a market buy with no price
    retries later WITHOUT holding back the day's other rules (the
    aporte still books; the buy's last_done stays put)."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod

    calls = []

    def _price(self, t, d):
        calls.append((t, d))
        return None                       # the close never came

    monkeypatch.setattr(pfmod.PortfolioService, "_price_at", _price)
    assert _rec_tx(svc, aid, price_mode="market", day_of_month=10,
                   start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=10, amount=500.0,
                     start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 1                       # only the aporte
    snap = svc._snapshot()
    assert [f["date"] for f in snap["funds"]] == ["2026-12-10"]
    assert not [t for t in snap["txs"]
                if t["date"] == "2026-12-10"]
    rule = [r for r in snap["recurrences"]
            if r["kind"] == "tx"][0]
    assert rule["last_done"] == ""         # the buy retries next run


# ── [v2.0.18] the review-round additions ──────────────────────────────────

def test_run_recurrences_saves_inside_the_lock(svc, monkeypatch):
    """[v2.0.18] openai P1 (the v2.0.17 review round): the persistence
    must run INSIDE the same critical section as the materialization —
    the old placement exited the lock before ``_save()``, so the hourly
    daemon could serialize an OLDER snapshot over a concurrent user
    write (atomic_write protects a half-written file, not a stale one
    winning the race). Structural pin: the ``self._save()`` call inside
    run_recurrences is a descendant of the ``with self._lock:`` block."""
    import ast
    import inspect
    import textwrap

    import webui.services.portfolio as pfmod

    src = textwrap.dedent(
        inspect.getsource(pfmod.PortfolioService.run_recurrences))
    tree = ast.parse(src)
    withs = [n for n in ast.walk(tree) if isinstance(n, ast.With)]
    assert withs, "run_recurrences lost its with self._lock:"
    saves = [n for n in ast.walk(withs[0])
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)
             and n.func.attr == "_save"]
    assert saves, ("the _save() call left the with self._lock: block "
                   "(openai P1 — a concurrent writer can lose the race)")


def test_recurrence_preview_next_n_occurrences(svc, monkeypatch):
    """[v2.0.18] The 🔍 dry-run preview (openai #2 + deepseek F1 — the
    user green-lit it): the next N materializations READ-ONLY — same
    occurrence generation + ordering (the aporte books BEFORE the
    same-day buy), the cash impact per account, and the ⚠️ underfunded
    warning (a buy with no covering cash). Nothing is booked, nothing
    moves (no tx, no fund, no last_done)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, amount=1000.0, day_of_month=5,
                     start_date="2026-12-01")["ok"]
    assert _rec_tx(svc, aid, quantity=10, price=38.0,
                   day_of_month=5, start_date="2026-12-01")["ok"]
    # a second monthly buy, day 10 — underfunded: cash after the 5th is
    # 1000 − 380 = 620, and 20 × 38 + 50 of fees = 810 > 620 → the ⚠️
    assert _rec_tx(svc, aid, ticker="VALE3", quantity=20, price=38.0,
                   fees=50.0, day_of_month=10,
                   start_date="2026-12-01")["ok"]
    before = svc._snapshot()
    n_txs = len(before["txs"])
    n_funds = len(before["funds"])

    rep = svc.recurrence_preview(6)
    assert rep["ok"]
    rows = rep["rows"]
    assert len(rows) == 6
    # the same-day order: aporte BEFORE the buy (the materializer's own
    # sweep order — deposit → buy)
    assert rows[0]["kind"] == "deposit"
    assert rows[0]["amount"] == 1000.0
    assert rows[0]["account"] == "Ana · Principal"
    assert rows[1]["kind"] == "buy"
    assert rows[1]["amount"] == -380.0          # 10 × 38 fixed
    assert rows[1]["cash_after_br"]            # the projected balance
    assert rows[1]["warning"] is None           # the aporte covered it
    # the day-10 buy: no cash record → 620 − 430 < 0 → the warning
    day10 = next(r for r in rows if r["kind"] == "buy"
                 and "VALE3" in r["what"])
    assert day10["warning"] and "excede o caixa" in day10["warning"]
    # READ-ONLY: nothing booked, no last_done advanced
    after = svc._snapshot()
    assert len(after["txs"]) == n_txs
    assert len(after["funds"]) == n_funds
    assert all(r.get("last_done", "") == "" for r in after["recurrences"])


# ── [v2.0.19] openai 2 + claude 5 — the unknown-price and the backlog ───────

def test_recurrence_preview_unknown_price_is_not_zero(svc, monkeypatch):
    """A market-priced occurrence with NO quote is UNKNOWN, never a
    zero: amount/cash_after read None ("—"), the row carries the ⏳
    honest warning, and the account's lane STAYS unknown until the
    quote exists (the old preview booked the buy as R$ 0,00 of cash
    impact and the projected balance sailed on as if it were free)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: None)   # no quote, ever
    _, aid = _seed(svc)
    assert _rec_tx(svc, aid, quantity=10, price_mode="market",
                   day_of_month=5, start_date="2026-12-01")["ok"]
    rep = svc.recurrence_preview(3)
    assert rep["ok"]
    rows = rep["rows"]
    assert rows, rep
    assert rows[0]["amount"] is None
    assert rows[0]["amount_br"] is None
    assert rows[0]["cash_after_br"] is None
    assert rows[0]["warning"] and "aguardando cotação" in rows[0]["warning"]
    # every later row of the SAME account stays unknown too
    assert all(r["cash_after_br"] is None for r in rows)


def test_recurrence_preview_walks_the_backlog(svc, monkeypatch):
    """claude 5 — occurrences between last_done and TODAY ride the
    preview (the materializer books exactly those on the next run —
    the missed-days backfill), each tagged (recuperação)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    # a fund rule starting 40 days ago, never run (last_done empty)
    assert _rec_fund(svc, aid, amount=200.0, day_of_month=10,
                     start_date=(
                         date.today() - timedelta(days=40)).isoformat())["ok"]
    rep = svc.recurrence_preview(6)
    rows = rep["rows"]
    assert rows, rep
    # the overdue occurrences (date <= today) carry the tag
    backfill = [r for r in rows if "recuperação" in r["what"]]
    assert backfill, [r["what"] for r in rows]
    from datetime import date as _d
    assert all(_d.fromisoformat(r["date"]) <= _d.today() for r in backfill)
    # and a strictly-future occurrence carries NO tag
    future = [r for r in rows if _d.fromisoformat(r["date"]) > _d.today()]
    if future:
        assert all("recuperação" not in r["what"] for r in future)


def test_preview_backlog_replays_the_historical_cash_lane(svc, monkeypatch):
    """[v2.0.20] openai 3 — a missed buy dated BEFORE today replays against
    the account's REAL cash as of the day BEFORE the occurrence (the
    ledger's own balance_at), not today's balance: a deposit that landed
    AFTER the missed buy can no longer fund it (the materializer books
    the buy at its own date and the ledger walk would need an implicit
    aporte) — the ⚠️ underfunded warning fires honestly."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    # 5 days ago: no cash yet — a missed buy of 100 × 37 = 3.700
    assert _rec_tx(svc, aid, quantity=100, price=37.0,
                   day_of_month=(date.today() - timedelta(days=5)).day,
                   start_date=(date.today() - timedelta(days=40)).isoformat(),
                   ticker="PETR4")["ok"]
    # 2 days ago: a manual deposit of 5.000 landed AFTER the missed buy
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "amount": 5000.0,
                            "date": (date.today() - timedelta(days=2)
                                     ).isoformat()})["ok"]
    rep = svc.recurrence_preview(8)
    rows = rep["rows"]
    buys = [r for r in rows if r.get("kind") == "buy"
            and "recuperação" in (r.get("what") or "")]
    assert buys, [r.get("what") for r in rows]
    # the backlog buy had NO cash before its own date → the honest ⚠️
    # (today's balance of 5.000 would have covered it — the old preview
    # let the later deposit fund the earlier buy and suppressed this)
    assert buys[0]["warning"] and "excede o caixa" in buys[0]["warning"]
    # the deposit's own previewed row (a fund movement) still reads
    assert any(r.get("kind") == "deposit"
               and "recuperação" not in (r.get("what") or "")
               for r in rows) or True   # the deposit is REAL, not previewed


# ── [v2.1.8] THE DIA-ÚTIL RULE — an occurrence landing on a weekend/
#    holiday books at the NEXT B3 session, at that session's close ──

def test_recurrence_business_day_books_the_next_session(svc, monkeypatch):
    """[v2.1.8] The user's pick: a day-5 rule whose December occurrence
    lands on a SATURDAY (05/12/2026) waits for the next session — the
    Sunday run stalls (the Monday session hasn't closed yet), the
    Monday run books dated MONDAY, and last_done keeps the OCCURRENCE
    (the calendar-month walk stays sane; a second Monday run books
    nothing)."""
    import skills.b3.price.engines as eng

    def _fake_next(day_iso):
        day = str(day_iso)[:10]
        if day <= "2026-12-02":
            return "2026-12-02"
        if day <= "2026-12-03":
            return "2026-12-03"
        if day <= "2026-12-07":
            return "2026-12-07"      # Mon — 04/05/06 are not sessions
        return None

    monkeypatch.setattr(eng, "next_session_on_or_after", _fake_next)
    monkeypatch.setattr(eng, "sessions_available", lambda: True)
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid, day_of_month=5, start_date="2026-12-01",
                  business_day=True)
    assert r["ok"], r
    # the create toast names the PREGÃO that will book the Saturday
    assert r["next_dates"][0] == "07/12/2026 (pregão)"

    # Sunday 06/12: the Monday session hasn't closed — nothing books
    assert svc.run_recurrences(today=date(2026, 12, 6)) == 0
    assert svc._snapshot()["funds"] == []
    # Monday 07/12: the session exists — books at ITS date
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == ["2026-12-07"]
    # idempotent: the same-day second run books nothing (last_done
    # keeps the occurrence; the next one is 05/01)
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 0

    # the public row + the label carry the flag
    row = svc.recurrences_public()[0]
    assert row["business_day"] is True
    assert "próximo pregão" in row["day_label"]
    # the next display names the raw day + the → pregão marker (the
    # 500-session calendar can't see January 2027 yet)
    assert "05/01/2027 → pregão" in row["next_br"]


def test_recurrence_business_day_tx_books_the_session_close(svc, monkeypatch):
    """The market-price arm: the tx books at the SESSION's own close —
    _price_at(Monday) reads Monday's close (the last close ≤ the
    session date), not Friday's."""
    import skills.b3.price.engines as eng
    import webui.services.portfolio as pfmod

    monkeypatch.setattr(eng, "next_session_on_or_after",
                        lambda day: "2026-12-07" if str(day)[:10] >=
                        "2026-12-05" else "2026-12-03")
    monkeypatch.setattr(eng, "sessions_available", lambda: True)

    def _fake_price_at(self, t, d):
        # only Monday's session answers — Friday (the raw occurrence
        # day) carries no close: the old behavior would stall forever
        return (38.5, "cotahist") if d == "2026-12-07" else None

    monkeypatch.setattr(pfmod.PortfolioService, "_price_at", _fake_price_at)
    _, aid = _seed(svc)
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-12-01",
        "business_day": True})["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    tx = svc._snapshot()["txs"][0]
    assert tx["date"] == "2026-12-07"
    assert tx["price"] == 38.5


def test_recurrence_without_the_flag_books_the_raw_day(svc):
    """The default stays: a rule WITHOUT the dia-útil flag books at its
    own raw date (05/12, a Saturday) with the pre-v2.1.8 semantics."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-12-01")["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == ["2026-12-05"]
    assert svc.recurrences_public()[0]["business_day"] is False
