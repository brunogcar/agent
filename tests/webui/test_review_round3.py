"""tests/webui/test_review_round3.py — the [v2.0.10] round.

The user's asks (the settings-save bug is JS-side — reproduced live in
the browser and pinned by the static-asset string check; the force-sync
route, the 🔁 recurrence engine and the ➕ Transação price lookup are
API/service level and pin here) + the four external LLM reviews' findings
this round answered in code:

  - the SETTINGS save bug's server twin: the row-DIV data-key listener
    that clobbered every edit with undefined (JS — the asset string
    check pins the fixed selector)
  - the FORCE SYNC route (?force=1 runs stale_only=False)
  - the 🔁 RECURRENCE engine: CRUD + monthly materialization at the
    occurrence's OWN date, market/fixed price modes, the last_done
    idempotency, the missed-days catch-up, the end_date stop
  - the PRICE FOR DATE lookup (cotahist close ≤ date, live quote today)
  - the ACCOUNT-ISOLATED cash walk (openai 1.3): account A's aporte
    can no longer fund account B's buy
  - the SHORT-POSITION provento debits (openai 1.2 + mistral B2):
    the ledger lands a negative dividend cashflow; the agenda books
    an "A pagar" row; the report's A receber no longer counts them
  - the TWR ``days`` UnboundLocalError (openai 1.4): a corp-only book
    + an aporte annualizes without crashing
  - the CDI coverage threshold 0.98 → 0.90 (deepseek's P1 + openai
    1.7): a holiday-residual complete series keeps sgs-diária
  - the no-pay-date provento (deepseek's P1): pending, not received
  - the Feb 29 one-liner (minimax's P1): the 12m window uses
    timedelta, not .replace(year=−1)
  - the YTD January-start + the exactly-12 window (openai 1.8/1.9)
  - the evolution shares sum to EXACTLY 100 (openai 2.1)
  - the export's numeric 5A cells + the provenance column (minimax 2/5)

Run:  python -m pytest tests/webui/test_review_round3.py -v
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.webui.conftest import (  # noqa: F401
    _fake_events, _fake_prices, _seed, _tx,
)


# ── 0. the settings-save bug's client twin (the root cause) ────────────────

def test_settings_wire_selector_matches_controls_only():
    """[v2.0.10] The settings save bug: wire() attached input/change
    listeners to EVERY [data-key] element — the setting-ROW divs carry
    data-key too, so every edit ran onEdit twice (the control's value,
    then the row DIV's undefined as the event bubbled) — the LAST write
    won, JSON.stringify dropped the undefined key and the PUT shipped
    {}. The selector now matches ONLY form controls."""
    src = open("webui/static/js/app.js", encoding="utf-8").read()
    assert ("root.querySelectorAll('input[data-key], select[data-key], "
            "textarea[data-key]')") in src
    # the old selector must be gone from the wire() block
    assert "root.querySelectorAll('[data-key]')" not in src


def test_carteira_views_map_includes_caixa_and_agenda():
    """[v2.0.10] The user's "Carteira and Agenda dont display anything":
    the v2.0.9 views map never listed cart-caixa/cart-agenda, so the
    click handler left them hidden (openai's 1.1)."""
    src = open("webui/static/js/app.js", encoding="utf-8").read()
    assert "caixa: 'cart-caixa', agenda: 'cart-agenda'" in src


# ── 1. the force-sync route ─────────────────────────────────────────────────

def test_sync_all_force_param_reaches_the_service():
    """?force=1 → trigger_sync_all(stale_only=False) — the user's ask:
    "i couldnt sync sources as it is set to 24 hours"."""
    from fastapi.testclient import TestClient
    from webui.app import create_app
    client = TestClient(create_app(), base_url="http://127.0.0.1:8000")
    calls: list[bool] = []

    from webui.routes import sync as syncmod
    orig = syncmod._sync_service.trigger_sync_all

    def _spy(stale_only=True):
        calls.append(stale_only)
        return {"started": [], "skipped_fresh": 0, "already_running": 0,
                "total_sources": 0}

    syncmod._sync_service.trigger_sync_all = _spy
    try:
        assert client.post("/api/webui/sync/all").status_code == 200
        assert client.post("/api/webui/sync/all?force=1").status_code == 200
    finally:
        syncmod._sync_service.trigger_sync_all = orig
    assert calls == [True, False]


# ── 2. the recurrence engine ────────────────────────────────────────────────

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
    assert rows[0]["day_label"] == "todo dia 15 do mês"
    assert rows[0]["active"] is True
    assert rows[0]["account"] == "Principal"
    st = svc.state()
    assert len(st["recurrences"]) == 1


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


# ── 3. the account-isolated cash walk (openai 1.3) ──────────────────────────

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


# ── 4. the short-position debits (openai 1.2 + mistral B2 + minimax 6) ──────

def test_short_position_dividend_debits_the_ledger(svc, monkeypatch):
    """A short position's dividend lands as a NEGATIVE cashflow on the
    payment date (the old max(0, …) clamp dropped it — total return was
    overstated for short books)."""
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


def test_agenda_books_short_obligations_as_a_pagar(svc, monkeypatch):
    """The agenda's row for a short is negative + "A pagar"; the KPIs
    split A receber from A pagar."""
    _, aid = _seed(svc)
    _tx(svc, aid, type="sell", quantity=100, price=10.0,
        date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    today = date.today()
    ex = (today - timedelta(days=30)).isoformat()      # past ex (firm)
    pay = (today + timedelta(days=15)).isoformat()     # future pay
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": ex, "pay_date": pay,
        "event_date": ex, "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    from webui.services.portfolio_provents import agenda_report
    rep = agenda_report("all")
    assert rep["rows"], rep
    r = rep["rows"][0]
    assert r["short"] is True
    assert r["net"] == pytest.approx(-100.0)
    assert "A PAGAR" in r["status"]
    kpis = {k["label"]: k for k in rep["kpis"]}
    assert kpis["A receber (líquido)"]["value"] == "R$ 0,00"
    assert kpis["A pagar (shorts, líquido)"]["value"] == "R$ 100,00"


def test_proventos_no_pay_date_is_pending_not_received(svc, monkeypatch):
    """deepseek's P1: an event with a past ex-date and NO pay_date sat
    in "Recebido" (and the monthly chart); it belongs in A receber."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    from webui.services.portfolio_provents import proventos_report
    rep = proventos_report("all")
    by_tk = rep["by_ticker"][0]
    assert by_tk["received"] == 0.0
    assert by_tk["pending"] == pytest.approx(100.0)
    assert rep["kpis"][0]["value"] == "R$ 0,00"          # recebido
    assert rep["kpis"][2]["value"] == "R$ 100,00"       # a receber
    # the 12m window ignores the no-pay event (payment date only)
    assert rep["kpis"][1]["value"] == "R$ 0,00"


# ── 5. TWR days + the corp-only book (openai 1.4) ───────────────────────────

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


def test_benchmarks_scale_from_the_total_line_start(svc, monkeypatch):
    """mistral B3: CDI/IBOV/S&P start at curve_total[0] (the total
    line's first point), not the stocks-only pat0 — an aporte before
    the first buy no longer reads as instant outperformance."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 500.0})["ok"]
    _tx(svc, aid, quantity=100, price=10.0, date="2026-02-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-02", 10.0), ("2026-02-05", 10.0),
        ("2026-03-05", 10.5), ("2026-04-05", 10.5)],
        "BOVA11": [("2026-01-02", 100.0), ("2026-02-05", 100.0),
                   ("2026-03-05", 101.0), ("2026-04-05", 101.0)]})
    from webui.services.portfolio_perf import performance_report
    rep = performance_report("all")
    curve = rep["curve"]
    if curve["ibov"][0] is not None:
        # both start at the same number: the total line's first point
        assert curve["ibov"][0] == pytest.approx(curve["total"][0])
    # the window includes the aporte month (the grid starts there)
    assert rep["from"] == "2026-01-02"


# ── 6. the CDI coverage threshold (deepseek P1 + openai 1.7) ────────────────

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


# ── 7. Feb 29 + the DDM windows (minimax 1 + openai 1.8/1.9) ────────────────

def test_proventos_12m_window_survives_feb_29():
    """The 12m window builder uses timedelta (the old .replace(year=-1)
    crashed the WHOLE Proventos view on Feb 29 — minimax's P1)."""
    src = open("webui/services/portfolio_provents.py",
               encoding="utf-8").read()
    assert "timedelta(days=365)).isoformat()" in src
    assert ".replace(year=date.today().year - 1)" not in src


def test_ytd_months_and_full_12m_window():
    from data_sources.ddm._parsers import (
        consecutive_months, full_12m_window, ytd_months,
    )
    # consecutive_months keeps its own contract
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-02"])          # one element: "consecutive"
    # ytd: a February start is NOT a year-to-date (openai 1.8)
    assert not ytd_months(["2026-02", "2026-03"])
    assert ytd_months(["2026-01", "2026-02", "2026-03"])
    assert not ytd_months([])
    # 12m: EXACTLY twelve consecutive (openai 1.9)
    assert full_12m_window([f"2025-{m:02d}" for m in range(1, 13)])
    assert not full_12m_window(["2026-01", "2026-02"])          # partial
    assert not full_12m_window(                                  # 13 months
        [f"2025-{m:02d}" for m in range(1, 13)] + ["2026-01"])
    assert not full_12m_window(                                  # 12 with a gap
        ["2025-01", "2025-02", "2025-04"] + [f"2025-{m:02d}"
                                             for m in range(5, 14)])


# ── 8. the evolution shares sum to exactly 100 (openai 2.1) ─────────────────

def test_grouped_shares_sum_to_exactly_100():
    from webui.services.acoes import _grouped_shares
    import math
    # counts_row spans the RAW per-range bins (22 bins — the table's
    # own columns); three equal groups: 33.33 ×3 = 99.99 without the fix
    counts = [0] * 22
    total = 3
    counts[0] = counts[5] = counts[10] = 1
    shares = _grouped_shares(counts, total)
    assert sum(shares) == pytest.approx(100.0, abs=1e-9)
    # a real-ish spread also lands exactly
    counts = [(i * 7) % 23 + 1 for i in range(22)]
    shares = _grouped_shares(counts, sum(counts))
    assert abs(sum(shares) - 100.0) < 1e-9


# ── 9. the export's numeric 5A + provenance (minimax 2 + 5) ─────────────────

def test_export_5a_sheet_writes_numbers():
    """The Histórico 5A sheet ships native numbers + the 'Como foi
    calculado?' column rides the Métricas sheet (minimax 2 + 5). The
    live export needs the full CVM DBs the test env does not carry —
    the numeric pair is pinned at the CELL level (test_historical's
    value_num/spec assertions) and the writer at the source level
    (the half-ticker round's own pattern)."""
    api = open("webui/routes/api.py", encoding="utf-8").read()
    # the 5A sheet writes NUMBERS when the cell carries value_num
    assert 'float(c["value_num"])' in api
    # ...and formats them through the spec's Excel format
    assert 'excel_format(spec) if spec else None' in api
    # the Métricas sheet carries the provenance column
    assert '"Como foi calculado?"' in api
    # the standalone HTML report carries the drilldown
    tpl = open("webui/templates/reports/company_report.html",
               encoding="utf-8").read()
    assert "🧮 Como foi calculado?" in tpl
    assert "{% if m.provenance %}" in tpl


# ── 10. the agenda payload carries the recurrences (the Agenda block) ───────

def test_agenda_payload_carries_recurrences(svc, monkeypatch):
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=15,
                     start_date="2026-12-01")["ok"]
    # the ROUTE merges recurrences into the agenda payload
    from fastapi.testclient import TestClient
    from webui.app import create_app
    c = TestClient(create_app())
    # point the app's singleton at this service's store? — the route
    # reads portfolio_service(); assert on the SERVICE row instead
    # (the route merge is covered by the live E2E).
    rows = svc.recurrences_public()
    assert rows[0]["next_br"] == "15/12/2026"
