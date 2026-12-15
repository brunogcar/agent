"""tests/webui/test_carteira_proventos.py — the portfolio proventos
area: which events the user's own ledger is entitled to + the honest
PM ajustado + the passive-income goal.

The portfolio-scope dividends entitlement join, the per-lot adjusted
cost walk (partial sales stop crediting the survivors with the whole
book's cash; the JCP leg nets the 15% IRRF — the v2.1.12 honest
basis) and the 🪙 income-goal payload.

[v2.1.12.1 manifest] absorbed: test_portfolio_proventos.py (whole
file) + test_v2110_round.py::TestAdjustedCost + TestIncomeGoal +
test_v2112_round.py::TestAdjustedCostPerLot.

Run:  python -m pytest tests/webui/test_carteira_proventos.py -v"""

from __future__ import annotations
from tests.webui.js_bundle import WEBUI_JS

from datetime import date, timedelta
import pytest

from tests.webui.conftest import REPO, _fake_events, _fake_prices, _seed, _tx


# ══════════════════════════════════════════════════════════════════════════
# FROM test_portfolio_proventos.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_portfolio_proventos.py — the Carteira's Proventos
# report (the portfolio-scope dividends entitlement).
#
# Not the company page's dividends tab (that area lives in
# test_proventos.py) — this is the PORTFOLIO join: which events the
# user's own ledger is entitled to, HAND-COMPUTED (the v1.22.1
# discipline). Absorbed from the per-release suites (v1.22.3 / v1.28.5):
#
# 1. ENTITLEMENT AT THE DATA COM (v1.22.3 roadmap 2) — buys ON the
# cum-date receive, sells that day don't.
# 2. THE SHORT-PAYS BUCKET + THE YOC MATH (v1.22.3) — a short on the
# cum-date is debited; the long receipt rides by_ticker.
# 3. CORP ACTIONS FEED THE ENTITLEMENT (v1.22.3) — a split before the
# ex-date scales the entitled quantity.
# 4. THE ENTITLEMENT AFTER INPLIT (v1.28.5) — an ex-date after the move
# sees the MIGRATED quantity on the new code (10.000 RAIZ55, not the
# old 1.000.000 RAIZ4).
#
# Run:  python -m pytest tests/webui/test_portfolio_proventos.py -v
# ══════════════════════════════════════════════════════════════════════════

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
    monkeypatch.setattr(pp, "_events", lambda tk, offline=False: (
        [{"ex_date": "2026-04-10", "pay_date": "2026-05-01", "rate": 1.0,
          "type": "Dividendo"}] if tk == "RAIZ55" else []))
    rep = pp.proventos_report("all")
    ev = [e for e in rep["events"] if e["qty"]]
    assert ev and ev[0]["qty"] == pytest.approx(10_000.0)


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the external-review suites' proventos/
# agenda tests (the v2.0.9 agenda, the v2.0.10 short/no-pay fixes) move
# here, into their ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_agenda_report_future_and_firm_events(svc, monkeypatch):
    """Future ex-date → ESTIMADO (the current position); past ex + future
    pay → GARANTIDO; JCP net of the IRRF."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    today = date.today().isoformat()
    future_ex = (date.today() + timedelta(days=10)).isoformat()
    future_pay = (date.today() + timedelta(days=40)).isoformat()
    past_ex = (date.today() - timedelta(days=10)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # future ex + future pay → estimado
        {"ex_date": future_ex, "pay_date": future_pay,
         "event_date": future_ex, "type": "Dividendo", "type_key": "div",
         "rate": 1.0, "future": True, "source": "b3"},
        # past ex + future pay → direito garantido, JCP NET of 15%
        {"ex_date": past_ex, "pay_date": future_pay,
         "event_date": past_ex, "type": "JCP", "type_key": "jcp",
         "rate": 1.0, "future": True, "source": "b3"},
        # already ex and already paid → NOT on the agenda
        {"ex_date": "2026-01-10", "pay_date": "2026-02-10",
         "event_date": "2026-01-10", "type": "Dividendo",
         "rate": 5.0, "future": False, "source": "b3"},
    ]})
    from webui.services.portfolio_provents import agenda_report
    rep = agenda_report("all")
    assert rep["ok"] and rep["rows_total"] == 2
    kinds = {r["firm"] for r in rep["rows"]}
    assert kinds == {True, False}
    jcp = next(r for r in rep["rows"] if r["type"] == "JCP")
    # 100 shares × 1,00 × 0,85 = 85,00 líquido
    assert jcp["net_br"] == "R$ 85,00"
    assert jcp["gross_br"] == "R$ 100,00"
    assert jcp["firm"] is True
    est = next(r for r in rep["rows"] if not r["firm"])
    assert est["net_br"] == "R$ 100,00"      # dividend: already net
    # [v2.0.11] the rows carry the Tipo badge key + the palette (the
    # user's ask: the Agenda's Tipo column wears the color scheme)
    assert jcp["type_key"] == "jcp"
    assert est["type_key"] == "div"
    assert rep["type_colors"]["jcp"]["bg"]
    assert rep["type_colors"]["div"]["bg"]


def test_agenda_books_short_obligations_as_a_pagar(svc, monkeypatch):
    """The agenda's row for a short is negative + "A pagar"; the KPIs
    split A receber from A pagar."""
    from tests.webui.conftest import _fake_events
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
    from tests.webui.conftest import _fake_events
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
    # [v2.2.0.10] the Média 12m card joined at index 2 — A receber is 3
    assert rep["kpis"][3]["value"] == "R$ 100,00"       # a receber
    # the 12m window ignores the no-pay event (payment date only)
    assert rep["kpis"][1]["value"] == "R$ 0,00"
    # the monthly bars are GROSS LONG (the v2.0.11 deepseek finding):
    # no month carries the pending event
    assert rep["monthly"] == []


def test_proventos_monthly_bars_match_the_received_card(svc, monkeypatch):
    """[v2.0.11] deepseek's finding: the monthly bars netted the shorts'
    debit while the "Recebido" card is gross long — the bars now sum the
    long leg only, matching the card (the shorts stay in the notes)."""
    from tests.webui.conftest import _fake_events
    _, aid = _seed(svc)
    # one long (100 shares) + one short (50 shares), both paid 2026-06
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, type="sell", quantity=100, price=10.0,
        date="2026-01-06", ticker="VALE3")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)],
                                "VALE3": [("2026-01-06", 10.0)]})
    _fake_events(monkeypatch, {
        "PETR4": [{"ex_date": "2026-06-01", "pay_date": "2026-06-30",
                   "event_date": "2026-06-01", "type": "Dividendo",
                   "rate": 1.0, "future": False, "source": "b3"}],
        "VALE3": [{"ex_date": "2026-06-01", "pay_date": "2026-06-30",
                   "event_date": "2026-06-01", "type": "Dividendo",
                   "rate": 0.60, "future": False, "source": "b3"}]})
    from webui.services.portfolio_provents import proventos_report
    rep = proventos_report("all")
    # the long leg: 100 × 1,00 = 100,00 — the card and the bar agree
    assert rep["kpis"][0]["value"] == "R$ 100,00"
    assert rep["monthly"] == [{"month": "2026-06",
                               "total_br": "R$ 100,00"}]


def test_proventos_12m_window_survives_feb_29():
    """The 12m window builder uses timedelta (the old .replace(year=-1)
    crashed the WHOLE Proventos view on Feb 29 — minimax's P1)."""
    with open("webui/services/portfolio_provents.py",
              encoding="utf-8") as _fh:
        src = _fh.read()
    assert "timedelta(days=365)).isoformat()" in src
    assert ".replace(year=date.today().year - 1)" not in src


def test_agenda_payload_carries_recurrences(svc, monkeypatch):
    """[v2.0.10] the Agenda's 🔁 block reads the recurrence rules through
    the state; the public row answers next_br (the Agenda's Próxima)."""
    _, aid = _seed(svc)
    body = {"kind": "fund", "account_id": aid, "fund_kind": "deposit",
            "amount": 500.0, "day_of_month": 15,
            "start_date": "2026-12-01", "end_date": "", "note": "aporte"}
    assert svc.create_recurrence(body)["ok"]
    rows = svc.recurrences_public()
    assert rows[0]["next_br"] == "15/12/2026"
    st = svc.state()
    assert len(st["recurrences"]) == 1


def test_agenda_keeps_announced_events_without_a_pay_date(svc, monkeypatch):
    """[v2.0.14] deepseek 6: an announced event with a FUTURE ex-date but
    no published payment date used to vanish from the Agenda entirely
    (``if not pay: continue``) — the one surface whose question is
    "what is coming?". The row now stays, sorted AFTER every dated row,
    its pay cell reading "—", and it does NOT enter the cash totals
    (no date to schedule money — the Proventos view counts it in A
    receber)."""
    from tests.webui.conftest import _fake_events, _fake_prices
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    today = date.today().isoformat()
    future_ex = (date.today() + timedelta(days=10)).isoformat()
    future_pay = (date.today() + timedelta(days=40)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # announced, no pay date yet — the coming event the agenda
        # used to drop
        {"ex_date": future_ex, "pay_date": "",
         "event_date": future_ex, "type": "Dividendo",
         "type_key": "div", "rate": 0.8, "future": True, "source": "b3"},
        # a dated one (the comparison row)
        {"ex_date": today, "pay_date": future_pay,
         "event_date": today, "type": "Dividendo",
         "type_key": "div", "rate": 1.0, "future": True, "source": "b3"},
    ]})
    rep = agenda_report("all")
    assert rep["ok"] and rep["rows_total"] == 2
    rows = rep["rows"]
    assert rows[0]["pay_br"] != "—"            # the dated row first
    nd = next(r for r in rows if r.get("no_pay_date"))
    assert nd["pay_br"] == "—"
    assert "9999" not in str(nd["pay_br"])    # the sort key never shows
    assert nd["no_pay_date"] is True
    assert "anunciado" in nd["status"]
    assert nd["net_br"] == "R$ 80,00"         # 100 × 0,80, dividend net
    # the no-date row does NOT enter the receivable total (the dated
    # row's R$ 100 is the whole schedule)
    recv = next(k for k in rep["kpis"] if k["label"] == "A receber (líquido)")
    assert recv["value"] == "R$ 100,00"
    # the note explains the "—" rows
    assert any("data de pagamento" in n for n in rep["notes"])


def test_proximo_pagamento_card_aggregates_the_accounts(svc, monkeypatch):
    """[v2.0.14] claude 6: the card used to show ONE account's slice —
    the same distribution held in two accounts read the first account's
    líquido and understated the headline. The card now sums every row
    sharing the first (pay, ticker) and the account count rides the
    tooltip. And mistral E-S2: a PAST-DUE pending payment reads its
    own "(pendente desde dd/mm)" suffix."""
    from tests.webui.conftest import _fake_events, _fake_prices
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    # a SECOND account under the same user holding the same ticker
    uid = next(u["id"] for u in svc._snapshot()["users"])
    r2 = svc.create_account({"user_id": uid, "name": "C2"})
    assert r2["ok"], r2
    a2 = r2["account"]["id"]
    _tx(svc, a2, quantity=50, price=10.0, date="2026-01-06")
    # a FUTURE ex-date whose announced payment date already PASSED (the
    # pay-before-ex shape some sources publish): the row rides the
    # agenda (the entitlement is still coming), and its payment reads
    # the honest past-due suffix — not a future event's read
    past_pay = (date.today() - timedelta(days=5)).isoformat()
    future_ex = (date.today() + timedelta(days=15)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": future_ex, "pay_date": past_pay,
         "event_date": future_ex, "type": "Dividendo", "type_key": "div",
         "rate": 1.0, "future": True, "source": "b3"},
    ]})
    rep = agenda_report("all")
    card = next(k for k in rep["kpis"]
                if k["label"] == "Próximo pagamento")
    # [v2.0.20] the card reads the DATE only (the user's ask: "make it
    # display just the date of next provento") — the VALUE and the
    # ticker ride the tooltip (the table carries the full line).
    # [v2.1.0] the expected date rides past_pay itself — the v2.0.20
    # hardcode ("29/11/2026") only held on the day the test was written
    # and failed everywhere else.
    past_pay_br = (date.today() - timedelta(days=5)).strftime("%d/%m/%Y")
    assert card["value"].startswith(past_pay_br)
    assert "(pendente)" in card["value"]
    # 100 + 50 shares × 1,00 = R$ 150 — BOTH accounts, not 100
    assert "R$ 150,00" in card["tooltip"]
    assert "PETR4" in card["tooltip"]
    assert "2 conta(s)" in card["tooltip"]


def test_v2015_agenda_keeps_past_ex_no_pay_events(svc, monkeypatch):
    """[v2.0.15] openai 4 — a PAST ex-date with no published payment
    date stays on the Agenda as a FIRM entitlement (the position at the
    ex-date is what counts; Proventos' own pending test reads this case
    as "A receber"). The old `not future_ex` drop made the row vanish
    while the money is still coming."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    # 100 shares bought BEFORE the ex-date → the position at the
    # ex-date is the full 100
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    past_ex = (date.today() - timedelta(days=10)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # past ex + NO pay date + rate → the kept row
        {"ex_date": past_ex, "pay_date": "",
         "event_date": past_ex, "type": "Dividendo", "type_key": "div",
         "rate": 1.0, "future": False, "source": "b3"},
    ]})
    rep = agenda_report("all")
    assert rep["ok"] and rep["rows_total"] == 1
    row = rep["rows"][0]
    assert row["no_pay_date"] is True
    assert row["firm"] is True                    # the entitlement is firm
    assert row["qty"] == 100                      # the position AT the ex-date
    assert row["net_br"] == "R$ 100,00"
    assert "garantido" in row["status"]
    # the cash totals still exclude it (no date to schedule money)
    # (the AGENDA's own kpis — untouched by the proventos Média card)
    assert rep["kpis"][2]["value"] == "R$ 0,00"   # A receber (líquido)
    # the próximo pagamento card names the ANNOUNCEMENT instead of the
    # empty "Nenhum…" (deepseek 3)
    next_kpi = next(k for k in rep["kpis"] if k["label"] == "Próximo pagamento")
    assert next_kpi["value"].startswith("a anunciar · PETR4 · com ")


def test_v2016_agenda_keeps_past_due_within_grace(svc, monkeypatch):
    """[v2.0.16→v2.1.4] deepseek 1's grace window, REWORKED by the
    user's own default ("make it by default as it was paid, funds went
    to my account, etc, if needed i mark option to reconciliate and
    correct the data"): a past-DUE receivable (ex and pay both passed)
    is RECEIVED by default — it leaves the upcoming table and lands in
    the 📥 RECEBIMENTOS block (presumed ✓, there to be conferido) for
    the 30-day grace window. Past the window it is out entirely (the
    old read). A row the user marks "não recebi" stays pending in rows
    until reconciled (its own test below)."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    recent_pay = (date.today() - timedelta(days=5)).isoformat()
    old_pay = (date.today() - timedelta(days=45)).isoformat()
    past_ex_recent = (date.today() - timedelta(days=25)).isoformat()
    past_ex_old = (date.today() - timedelta(days=70)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # ex passed, pay passed 5 days ago — within the grace: RECEIVED
        # (presumed) — the 📥 recebimentos block owns it now
        {"ex_date": past_ex_recent, "pay_date": recent_pay,
         "event_date": past_ex_recent, "type": "Dividendo",
         "type_key": "div", "rate": 1.0, "future": False, "source": "b3"},
        # ex passed, pay passed 45 days ago — beyond the grace: out of
        # the recebimentos block entirely
        {"ex_date": past_ex_old, "pay_date": old_pay,
         "event_date": past_ex_old, "type": "Dividendo",
         "type_key": "div", "rate": 2.0, "future": False, "source": "b3"},
    ]})
    rep = agenda_report("all")
    # the upcoming table is EMPTY — the user's default: paid is paid
    assert rep["ok"] and rep["rows_total"] == 0
    # the recebimentos block carries ONLY the within-grace row
    assert [r["pay"] for r in rep["received"]] == [recent_pay]
    row = rep["received"][0]
    assert row["firm"] is True and row["receipt"] is None
    # [v2.0.20] the card reads the DATE only — no upcoming payment, the
    # card reads the honest "—" (the tooltip names the empty agenda)
    next_kpi = next(k for k in rep["kpis"]
                    if k["label"] == "Próximo pagamento")
    assert next_kpi["value"] == "—"
    assert "Nenhum pagamento" in next_kpi["tooltip"]
    # [v2.0.17] the forward-looking card stays clean — a payment 5
    # days past is not "marcado para os próximos 30 dias"
    n30 = next(k for k in rep["kpis"]
               if k["label"] == "Próximos 30 dias")
    assert n30["value"] == "—"
    # [v2.1.4] the RECEBIDO (30d) KPI counts the presumed credit
    recv = next(k for k in rep["kpis"] if k["label"] == "Recebido (30d)")
    assert recv["value"] == "R$ 100,00"
    # [v2.1.4] the user's mark: "não recebi" puts the row BACK on the
    # pending agenda (receipts registry read)
    from webui.services.portfolio import portfolio_service
    portfolio_service().set_prov_receipt(row["key"], "missing")
    rep2 = agenda_report("all")
    assert rep2["rows_total"] == 1
    assert rep2["received"] == []
    assert "NÃO recebido" in rep2["rows"][0]["status"]
    # ...and "conferir" (the actual date + amount) reconciles it
    portfolio_service().set_prov_receipt(row["key"], "confirmed",
                                         date_=recent_pay, amount=99.0)
    rep3 = agenda_report("all")
    assert rep3["rows_total"] == 0
    rc = rep3["received"][0]["receipt"]
    assert rc["status"] == "confirmed" and rc["amount_br"] == "R$ 99,00"
    # the reset returns to the presumed default
    portfolio_service().set_prov_receipt(row["key"], "")
    rep4 = agenda_report("all")
    assert rep4["rows_total"] == 0
    assert rep4["received"][0]["receipt"] is None


def test_v2017_next30_counts_only_from_today(svc, monkeypatch):
    """[v2.0.17] openai 2 + mistral H-O1 — the grace window's one
    unexamined ripple: past-due rows stay inside ``dated`` (A receber
    keeps them, the próximo-pagamento card names them "(pendente
    desde …)"), and the old upper-bound-only read leaked them into the
    "Próximos 30 dias" KPI — overdue money dressed as future money.
    The card counts ONLY payments from TODAY to the horizon."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    past_due = (date.today() - timedelta(days=5)).isoformat()
    in_10 = (date.today() + timedelta(days=10)).isoformat()
    past_ex = (date.today() - timedelta(days=25)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # the past-due receivable (rate 2.0 → R$ 200 líquido)
        {"ex_date": past_ex, "pay_date": past_due,
         "event_date": past_ex, "type": "Dividendo",
         "type_key": "div", "rate": 2.0, "future": False, "source": "b3"},
        # a genuinely future payment (rate 1.0 → R$ 100 líquido)
        {"ex_date": in_10, "pay_date": in_10,
         "event_date": in_10, "type": "Dividendo",
         "type_key": "div", "rate": 1.0, "future": False, "source": "b3"},
    ]})
    rep = agenda_report("all")
    # [v2.1.4] the user's default rework: the past-due row is RECEIVED
    # (presumed) — it left A receber for the 📥 recebimentos block, so
    # A receber counts ONLY the future one…
    assert rep["kpis"][2]["value"] == "R$ 100,00"
    # …Próximos 30 dias stays the future one alone…
    n30 = next(k for k in rep["kpis"]
               if k["label"] == "Próximos 30 dias")
    assert n30["value"] == "R$ 100,00"
    # …and the Recebido (30d) KPI owns the past-due credit (the
    # presumed R$ 200).
    recv = next(k for k in rep["kpis"] if k["label"] == "Recebido (30d)")
    assert recv["value"] == "R$ 200,00"
    assert [r["pay"] for r in rep["received"]] == [past_due]


def test_v2016_announcement_card_names_earliest_com_date(svc, monkeypatch):
    """[v2.0.16] mistral G-O1 — every no-pay row shares the "9999-12-31"
    sort key, so ann[0] was the alphabetically-first ticker, not the
    earliest com-date (a book holding ABCA4 com 05/12 and VIVA3 com
    15/10 named ABCA4 as "o próximo evento"). The card picks the
    EARLIEST com-date now."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, ticker="ABCA4", quantity=100, price=10.0,
        date="2026-01-05")
    _tx(svc, aid, ticker="VIVA3", quantity=100, price=10.0,
        date="2026-01-05")
    _fake_prices(monkeypatch, {"ABCA4": [("2026-01-05", 10.0)],
                               "VIVA3": [("2026-01-05", 10.0)]})
    # ABCA4: future ex 2027-03-05 (no pay) — alphabetically first, but
    # the LATER com-date; VIVA3: future ex 2026-12-15 (no pay) — sooner.
    _fake_events(monkeypatch, {
        "ABCA4": [{"ex_date": "2027-03-05", "pay_date": "",
                   "event_date": "2027-03-05", "type": "Dividendo",
                   "type_key": "div", "rate": 1.0, "future": True,
                   "source": "b3"}],
        "VIVA3": [{"ex_date": "2026-12-15", "pay_date": "",
                   "event_date": "2026-12-15", "type": "Dividendo",
                   "type_key": "div", "rate": 2.0, "future": True,
                   "source": "b3"}],
    })
    rep = agenda_report("all")
    assert rep["ok"] and rep["rows_total"] == 2
    next_kpi = next(k for k in rep["kpis"]
                    if k["label"] == "Próximo pagamento")
    assert next_kpi["value"].startswith("a anunciar · VIVA3 · com ")


# ── [v2.0.18] the review-round additions ──────────────────────────────────

def test_future_short_pending_is_gross_long_not_negative(svc, monkeypatch):
    """[v2.0.18] deepseek P1 (the v2.0.17 review): the old
    ``pending += valor - debit`` netted a short's obligation into the
    receivable — a future short event read a NEGATIVE "A receber" under
    a tooltip that says "Direito já garantido". The bucket SPLIT: the
    card reads the gross LONG; the shorts' payable rides its own
    disclosure."""
    import webui.services.portfolio_provents as pp
    from datetime import date as _date, timedelta as _td
    _, aid = _seed(svc)
    # short 100 PETR4 before the cum-date; the JCP pays in the FUTURE
    _tx(svc, aid, type="sell", quantity=100, price=10.0, date="2026-01-05")
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2026-05-10",
         "pay_date": (_date.today() + _td(days=30)).isoformat(),
         "rate": 0.50, "type": "JCP"},
    ]})
    rep = pp.proventos_report("all")
    kpi = next(k for k in rep["kpis"] if k["label"] == "A receber")
    # gross LONG only → zero, never −50
    assert kpi["value"] == "R$ 0,00"
    # the shorts' payable is its own disclosure
    assert any("A PAGAR por posições vendidas" in n for n in rep["notes"])
    row = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    assert row["pending_pay"] == pytest.approx(50.0)
    assert row["pending"] == pytest.approx(0.0)


def test_paid_shares_the_agenda_grace_window(svc, monkeypatch):
    """[v2.0.18] deepseek P2: a payment inside the last 30 days stays
    "pendente" in Proventos TOO (the Agenda's "(pendente desde dd/mm)"
    said pending while Proventos said Recebido about the same cash) —
    one window, one truth, both surfaces."""
    import webui.services.portfolio_provents as pp
    from datetime import date as _date, timedelta as _td
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    pay_10d_ago = (_date.today() - _td(days=10)).isoformat()
    ex = (_date.today() - _td(days=40)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": ex, "pay_date": pay_10d_ago, "rate": 1.0,
         "type": "Dividendo"},
    ]})
    rep = pp.proventos_report("all")
    # [v2.0.19] THE HOLLOW-TAIL FIX (deepseek P1 + mistral J-O1 + claude
    # #1, all three reviewers of the v2.0.18 round): a payment whose
    # date passed 10 days ago is RECEIVED cash — the record surfaces
    # (Recebido, the heatmap, the monthly bars, the 12m window) read the
    # cash truth (pay <= today). The 30-day pending WINDOW stays in the
    # 📅 Agenda's own wording; here it rides only as the recent-payments
    # disclosure note (never a number).
    received = next(k for k in rep["kpis"]
                    if k["label"] == "Recebido no período")
    assert received["value"] == "R$ 100,00"
    kpi = next(k for k in rep["kpis"] if k["label"] == "A receber")
    assert kpi["value"] == "R$ 0,00"
    # the heatmap's cell carries the month it landed in…
    cells = rep["heatmap"]["cells"]
    assert str(pay_10d_ago)[:4] in cells
    mi = int(pay_10d_ago[5:7]) - 1
    assert cells[str(pay_10d_ago)[:4]][mi] == 100.0
    # …and the recent-payments note discloses the unconfirmed window
    assert any("últimos 30 dias" in n for n in rep["notes"])


def test_proventos_heatmap_year_by_month(svc, monkeypatch):
    """[v2.0.18] The ano × mês heatmap (mistral #3 + openai
    #1-adjacent): one row per year, twelve columns, RECEIVED per month
    (payment dates) — the "which months pay me" question."""
    import webui.services.portfolio_provents as pp
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2024-01-05")
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": "2025-02-10", "pay_date": "2025-03-01", "rate": 1.0,
         "type": "Dividendo"},                     # +100 in mar/2025
        {"ex_date": "2025-08-10", "pay_date": "2025-09-01", "rate": 2.0,
         "type": "Dividendo"},                     # +200 in set/2025
        {"ex_date": "2026-08-10", "pay_date": "2026-09-01", "rate": 0.5,
         "type": "Dividendo"},                     # +50 in set/2026
        # a FUTURE payment never counts (and a no-pay event neither)
        {"ex_date": "2026-08-10", "pay_date": "", "rate": 3.0,
         "type": "Dividendo"},
    ]})
    rep = pp.proventos_report("all")
    hm = rep["heatmap"]
    assert hm["years"] == ["2026", "2025"]
    assert hm["cells"]["2025"][2] == pytest.approx(100.0)   # março
    assert hm["cells"]["2025"][8] == pytest.approx(200.0)   # setembro
    assert hm["cells"]["2026"][8] == pytest.approx(50.0)
    assert hm["cells"]["2025"][0] is None                   # janeiro
    assert hm["max"] == pytest.approx(200.0)


# ── [v2.0.19] DY 12m + the events-year filter + the phantom-,00 fix ─────────

def test_proventos_dy_12m_and_events_year_filter(svc, monkeypatch):
    """The Por ativo DY 12m column: the last 12 months' receipts ÷ the
    CURRENT price (only priced tickers carry it); the events table's
    year filter rides the payment year; the qty cells drop the
    phantom ,00 (the round-tolerance rule)."""
    import webui.services.portfolio_provents as pp
    from datetime import date as _d, timedelta as _td
    _, aid = _seed(svc)
    # 3.300 shares (a factor-math-friendly whole lot)
    _tx(svc, aid, quantity=3300, price=10.0, date="2024-01-05")
    recent = (_d.today() - _td(days=10)).isoformat()
    old = (_d.today() - _td(days=400)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": recent, "pay_date": recent, "rate": 1.0,
         "type": "Dividendo"},          # +3.300, inside the 12m window
        {"ex_date": old, "pay_date": old, "rate": 2.0,
         "type": "Dividendo"},          # +6.600, OUTSIDE the window
    ]})
    # the CURRENT price the DY divides by (the svc fixture's own
    # quotes map — the same map the positions view reads). The report
    # walks the MODULE SINGLETON (portfolio_service()) whose 30s quote
    # memo carries a previous test's stale map — reset it so the
    # refresh actually re-reads the fixture's factory.
    svc._test_quotes["PETR4"] = 33.0
    pp._RECV12_CACHE.clear()      # the scope memo is module-level
    import webui.services.portfolio as pfmod
    _sing = pfmod.portfolio_service()
    _sing._quotes = None
    _sing._quotes_seen = set()
    _sing._quotes_at = 0.0
    rep = pp.proventos_report("all")
    row = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    assert row["received_12m"] == pytest.approx(3300.0)
    # DY 12m = (receipts per share) ÷ price = (3300/3300) / 33 = 3,03%
    assert row["dy_12m"] == pytest.approx(3300.0 / (3300 * 33.0))
    assert row["dy_12m_br"] == "+3,03%"
    assert row["dy_12m_chip"]           # the yield ladder rides it
    # the whole-lot qty renders WITHOUT the phantom ,00
    assert row["qty_br"] == "3.300"
    # the events-year selector: every payment year rides the payload
    years = rep["events_years"]
    assert str(_d.today().year) in years
    assert str(_d.fromisoformat(old).year) in years
    # …and the year filter keeps only that year's events
    this_year = str(_d.today().year)
    rep_y = pp.proventos_report("all", year=this_year)
    assert rep_y["events_year"] == this_year
    assert all(str(e.get("pay_date") or "")[:4] == this_year
               for e in rep_y["events"])
    assert len(rep_y["events"]) < len(
        [e for e in rep["events"]]) or len(rep["events"]) == len(
        rep_y["events"])


def test_mixed_book_suppresses_yoc_and_dy(svc, monkeypatch):
    """[v2.0.20] openai 4 — a consolidated ticker that is LONG in one
    account and SHORT in another suppresses PM/YOC/DY (the receipts are
    GROSS-LONG while the consolidated cost/market-value denominators
    read the NETTED book — a doubled-YOC class of wrong). Same honest
    handling the Posições view already gives a mixed PM."""
    import webui.services.portfolio_provents as pp
    from datetime import date as _d, timedelta as _td
    uid, a1 = _seed(svc)
    a2 = svc.create_account({"user_id": uid, "name": "Outra",
                             "broker": "XP"})
    assert a2["ok"]
    a2 = a2["account"]["id"]
    # account 1: long 100 PETR4 @ 10 (cost 1.000)
    _tx(svc, a1, quantity=100, price=10.0, date="2024-01-05")
    # account 2: short 50 PETR4 @ 12
    _tx(svc, a2, type="sell", quantity=50, price=12.0, date="2024-06-05")
    recent = (_d.today() - _td(days=10)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": recent, "pay_date": recent, "rate": 1.0,
         "type": "Dividendo"},
    ]})
    svc._test_quotes["PETR4"] = 33.0
    pp._RECV12_CACHE.clear()
    import webui.services.portfolio as pfmod
    _sing = pfmod.portfolio_service()
    _sing._quotes = None
    _sing._quotes_seen = set()
    _sing._quotes_at = 0.0
    rep = pp.proventos_report("all")
    row = next(r for r in rep["by_ticker"] if r["ticker"] == "PETR4")
    # the netted book is 50 shares — but the receipts came from the
    # gross-long leg; the yields read None (honest), not a doubled YOC
    assert row["qty"] == 50
    assert row["pm_br"] is None
    assert row["yoc_br"] is None and row["yoc"] is None
    assert row["dy_12m"] is None and row["dy_12m_br"] is None
    assert row["dy_12m_chip"] is None
    # the receipts themselves still read (the cash truth is gross-long)
    assert row["received_12m"] == pytest.approx(100.0)


def test_v2015_missing_mark_beyond_grace_stays_alive(svc, monkeypatch):
    """[v2.1.5] openai 13 + mistral BUG#2 + minimax F3 — the key
    mismatch (proven by execution twice): the past-due drop check
    looked the receipt up under the EMPTY-account key, while every row
    and every UI mark writes the ACCOUNT-SCOPED key — a "não recebi"
    mark made through the UI vanished from the agenda (and from the
    recebimentos history) once the pay date passed the 30-day grace,
    while the registry still held the mark. The suffix match now keeps
    the user's own mark alive, and a confirmed record past grace keeps
    its recebimentos entry."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    from webui.services.portfolio import portfolio_service
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    old_pay = (date.today() - timedelta(days=45)).isoformat()
    old_ex = (date.today() - timedelta(days=70)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": old_ex, "pay_date": old_pay,
         "event_date": old_ex, "type": "Dividendo",
         "type_key": "div", "rate": 2.0, "future": False, "source": "b3"},
    ]})
    # the row starts gone (beyond grace, presumed received)
    rep = agenda_report("all")
    assert rep["rows_total"] == 0 and rep["received"] == []
    # the user's "não recebi" mark — the ACCOUNT-scoped key the UI
    # posts (the deterministic _row_key shape the rows carry: account
    # id | ticker | ex | pay | rate | type — the exact key the old
    # empty-account lookup could never match)
    key = f"{aid}|PETR4|{old_ex}|{old_pay}|2.000000|div"
    assert key.startswith("|") is False and "|" in key
    portfolio_service().set_prov_receipt(key, "missing")
    # the SAME event moved beyond grace: the mark (made through the
    # real key) must keep the row ALIVE now
    _fake_events(monkeypatch, {"PETR4": [
        {"ex_date": old_ex, "pay_date": old_pay,
         "event_date": old_ex, "type": "Dividendo",
         "type_key": "div", "rate": 2.0, "future": False, "source": "b3"},
    ]})
    rep2 = agenda_report("all")
    assert rep2["rows_total"] == 1
    assert "NÃO recebido" in rep2["rows"][0]["status"]
    # a CONFIRMED record past grace also survives (the recebimentos
    # history keeps the reconciliation)
    portfolio_service().set_prov_receipt(key, "confirmed",
                                         date_=old_pay, amount=200.0)
    rep3 = agenda_report("all")
    assert rep3["rows_total"] == 0
    assert any(r["key"] == key and r["receipt"]["status"] == "confirmed"
               for r in rep3["received"])


def test_v2015_forecast_windows_ride_the_agenda(svc, monkeypatch):
    """[v2.1.5] the Previsão de caixa block — the dated rows + the
    30/60/90 window KPIs (firm vs estimado, per account)."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    in20 = (date.today() + timedelta(days=20)).isoformat()
    in50 = (date.today() + timedelta(days=50)).isoformat()
    ex_past = (date.today() - timedelta(days=10)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # a FIRM payment (ex already passed) 20 days out
        {"ex_date": ex_past, "pay_date": in20, "event_date": ex_past,
         "type": "Dividendo", "type_key": "div", "rate": 1.0,
         "future": False, "source": "b3"},
        # an ESTIMATED payment (ex still ahead) 50 days out
        {"ex_date": (date.today() + timedelta(days=30)).isoformat(),
         "pay_date": in50,
         "event_date": (date.today() + timedelta(days=30)).isoformat(),
         "type": "JCP", "type_key": "jcp", "rate": 1.0,
         "future": True, "source": "b3"},
    ]})
    rep = agenda_report("all")
    fc = rep["forecast"]
    assert fc["rows_total"] == 2
    assert [r["pay"] for r in fc["rows"]] == [in20, in50]
    w = fc["windows"]
    # both rows inside 90; only the first inside 30; both inside 60
    assert w["30"]["count"] == 1 and w["30"]["net"] == 100.0
    assert w["60"]["count"] == 2
    assert w["90"]["count"] == 2
    # firm vs estimado flagged per row
    assert fc["rows"][0]["firm"] is True
    assert fc["rows"][1]["firm"] is False
    assert w["30"]["firm"] == 1
    # the JCP row rides the NET (15% IRRF off)
    assert fc["rows"][1]["net"] == 85.0


def test_v2116_receipt_mark_does_not_leak_across_accounts(svc, monkeypatch):
    """[v2.1.6] openai 1 — the v2.1.5 suffix match over-corrected: ANY
    account's "não recebi" mark kept the event alive in EVERY
    account's agenda past the 30-day carência (account B never marked
    anything; B's row should read as received and leave). The grace
    check consults each account's OWN key now."""
    from tests.webui.conftest import _fake_events
    from webui.services.portfolio_provents import agenda_report
    from webui.services.portfolio import portfolio_service
    _uid, aid_a = _seed(svc, user="Ana", account="A")
    _uid2, aid_b = _seed(svc, user="Bia", account="B")
    for aid in (aid_a, aid_b):
        _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    old_pay = (date.today() - timedelta(days=45)).isoformat()
    old_ex = (date.today() - timedelta(days=70)).isoformat()
    ev = [{"ex_date": old_ex, "pay_date": old_pay,
           "event_date": old_ex, "type": "Dividendo",
           "type_key": "div", "rate": 2.0, "future": False,
           "source": "b3"}]
    _fake_events(monkeypatch, {"PETR4": ev})
    # account A marks "não recebi" (its own scoped key)
    key_a = f"{aid_a}|PETR4|{old_ex}|{old_pay}|2.000000|div"
    portfolio_service().set_prov_receipt(key_a, "missing")
    # A's row stays ALIVE (its own mark owns its grace window)…
    rep_a = agenda_report(f"account:{aid_a}")
    assert rep_a["rows_total"] == 1
    assert "NÃO recebido" in rep_a["rows"][0]["status"]
    # …but account B's row does NOT (B never marked — its row reads as
    # received past the grace window; the old suffix check leaked A's
    # mark into B's agenda)
    rep_b = agenda_report(f"account:{aid_b}")
    assert rep_b["rows_total"] == 0
    assert rep_b["received"] == []



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE ADJUSTED-COST COLUMN (positions + the drawer)
# ══════════════════════════════════════════════════════════════════════

class TestAdjustedCost:
    def test_pm_ajustado_math(self, svc, tmp_path, monkeypatch):
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        # 100 shares @ R$ 10 (cost R$ 1.000)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # R$ 200 in paid proventos → PM ajustado 10 − 200/100 = 8.00
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-10", "type_key": "div"}])
        # [v2.1.12] the per-lot walk's cache is module-level — a prior
        # test's "all" entry must not outlive this fixture's store
        pp._ADJ_CACHE.clear()
        out = svc.positions("all")
        row = out["positions"][0]
        assert row["pm"] == "10,0000" or row["pm"] == "10,00"
        assert row["recv_total"] == pytest.approx(200.0)
        assert row["pm_adj_raw"] == pytest.approx(8.0)
        assert row["yoc_adj"] == pytest.approx(200.0 / 800.0)
        # the drawer carries the same pair
        det = pp.position_detail("all", "PETR4")
        assert det["pm_adj_br"] is not None
        assert det["yoc_adj_pct"] is not None



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE PASSIVE-INCOME GOAL (the 🪙 Proventos payload)
# ══════════════════════════════════════════════════════════════════════

class TestIncomeGoal:
    def test_goal_off_by_default_on_by_settings(self, svc, tmp_path,
                                                monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        from webui.services import portfolio_provents as pp
        from webui.services import portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # no events → the income_goal dict still rides (goal 0 — the
        # [v2.2.0.2] "define a meta" state the ✏️ fills), but NO goal
        # number and no KPI card
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [])
        rep = pp.proventos_report("all")
        assert rep["income_goal"] is not None
        assert rep["income_goal"]["goal"] == 0.0
        assert "Meta de renda passiva" not in [
            k["label"] for k in rep["kpis"]]
        from webui.services.settings import SettingsService
        # the goal set: the 5th KPI + the payload for the bar
        from webui.services.settings import SettingsService
        ss = SettingsService()
        assert ss.update(
            {"portfolio.income_goal": 100})["ok"]
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 1.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-10", "type_key": "div"}])
        rep = pp.proventos_report("all")
        assert rep["income_goal"] is not None
        assert rep["income_goal"]["goal"] == 100
        # 12 months × 1 event × 100 shares × R$ 1.00 = R$ 100/yr
        # → monthly avg R$ 8,33 → 8,33% of the R$ 100 goal
        assert rep["income_goal"]["monthly_avg"] == pytest.approx(
            100.0 / 12, abs=0.01)
        assert rep["income_goal"]["pct"] == pytest.approx(8.3, abs=0.1)
        # [v2.2.0.8] the Meta KPI card is RETIRED (the bars carry the
        # read) — the goal rides the payload, never the KPI row
        labels = [k["label"] for k in rep["kpis"]]
        assert "Meta de renda passiva" not in labels



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE HONEST PM AJUSTADO — the per-lot walk (portfolio_provents)
# ══════════════════════════════════════════════════════════════════════

class TestAdjustedCostPerLot:

    def test_partial_sale_stops_crediting_the_survivors(self, svc, tmp_path,
                                                        monkeypatch):
        """openai's caveat (a): the old book-total division credited the
        remaining 10 shares with the ENTIRE proventos of the 100 bought
        (100 bought, 90 sold, one R$ 1,00/share event → the old PM
        ajustado read the survivors as having received R$ 100). The
        per-lot walk: the 10 survivors carry THEIR OWN R$ 10."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-01-05")["ok"]          # 100 @ 10
        assert _tx(svc, aid, type="sell", quantity=90, price=11.0,
                   date="2026-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            # ex BEFORE the sell: the 100 held earn 1.0/share = R$ 100
            {"rate": 1.0, "ex_date": "2026-01-10",
             "pay_date": "2026-01-30", "type_key": "div"}])
        pp._ADJ_CACHE.clear()
        out = pp.adjusted_cost_by_ticker("all")
        lot = out["PETR4"]
        assert lot["ok"] is True
        assert lot["qty"] == pytest.approx(10.0)
        # THE HONEST READ: the survivors earned 1.0 × 10 shares = R$ 10
        # (the old book-total math read R$ 100 — the whole book's cash)
        assert lot["recv_net"] == pytest.approx(10.0)
        # PM ajustado = (10×10 − 10) ÷ 10 = 9.00
        assert lot["pm_adj"] == pytest.approx(9.0)

    def test_jcp_pays_net_of_the_15_irff(self, svc, tmp_path, monkeypatch):
        """openai's caveat (b): the JCP leg read the GROSS rate while
        the cash ledger books NET-of-IRFF — a net-cash PM uses the
        15%-net rate (a R$ 2,00 JCP pays R$ 1,70/share)."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]          # 100 @ 10
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-30", "type_key": "jcp"}])
        pp._ADJ_CACHE.clear()
        lot = pp.adjusted_cost_by_ticker("all")["PETR4"]
        # 100 shares × R$ 2,00 × 0,85 = R$ 170 (never the gross 200)
        assert lot["recv_net"] == pytest.approx(170.0)
        assert lot["pm_adj"] == pytest.approx((1000.0 - 170.0) / 100.0)

    def test_two_lots_fifo_partial_crossing(self, svc, tmp_path,
                                            monkeypatch):
        """The FIFO walk: a sell that eats ALL of lot 1 + HALF of lot 2
        carries out lot 1's whole cash + half of lot 2's — the survivors
        (50 shares of lot 2) carry only their own half."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-01-05")["ok"]           # 100 @ 10
        assert _tx(svc, aid, date="2025-03-05",
                   price=20.0)["ok"]                            # 100 @ 20
        assert _tx(svc, aid, type="sell", quantity=150, price=15.0,
                   date="2026-06-05")["ok"]
        svc._test_quotes["PETR4"] = 25.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 1.0, "ex_date": "2026-01-10",
             "pay_date": "2026-01-30", "type_key": "div"}])
        pp._ADJ_CACHE.clear()
        lot = pp.adjusted_cost_by_ticker("all")["PETR4"]
        assert lot["qty"] == pytest.approx(50.0)                # lot 2 half
        assert lot["recv_net"] == pytest.approx(50.0)           # 1.0 × 50
        # [v2.1.13] claude 2 — THE ENGINE BASIS: the book's PM is
        # AVERAGE cost (100@10 + 100@20, sell 100 → PM 15,00), so the
        # honest PM ajustado = (15 × 50 − 50) ÷ 50 = 14.00 (the FIFO
        # lot basis read 19,00 — HIGHER than the book PM right after a
        # dividend, the exact bug the round retired).
        assert lot["pm_adj"] == pytest.approx(14.0)
        assert lot["cost"] == pytest.approx(750.0)   # 50 × the book PM 15

    def test_short_walk_reads_infeasible(self, svc, tmp_path, monkeypatch):
        """A walk that ever goes SHORT has no honest per-lot basis —
        ok=False and the positions column suppresses ("—")."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, type="sell", quantity=100, price=10.0,
                   date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [])
        pp._ADJ_CACHE.clear()
        out = pp.adjusted_cost_by_ticker("all")
        assert out["PETR4"]["ok"] is False
        assert out["PETR4"]["pm_adj"] is None
        row = svc.positions("all")["positions"][0]
        assert row["pm_adj"] is None
        assert row["pm_adj_raw"] is None

    def test_positions_column_reads_the_lot_walk(self, svc, tmp_path,
                                                 monkeypatch):
        """The positions() row wires the walk (the qty guard suppresses
        any drift between the walk and the engine's own replay)."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk, offline=False: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-30", "type_key": "jcp"}])
        pp._ADJ_CACHE.clear()
        row = svc.positions("all")["positions"][0]
        # JCP líquido: 100 × 2 × 0,85 = 170 → PM ajustado 8,30
        assert row["recv_total"] == pytest.approx(170.0)
        assert row["pm_adj_raw"] == pytest.approx(8.30)
        assert row["yoc_adj"] == pytest.approx(170.0 / 830.0)



# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.14 round — the 📅 Agenda's "dinheiro em N dias" column
# (mistral proposal 4) + THE RECURRING-INCOME 12-MONTH PROJECTION (qwen's
# v2.1.13 review: per-position payment-pattern history → projected
# monthly income, known-beats-pattern firm events, the Painel card's own
# read).
# ══════════════════════════════════════════════════════════════════════════

class TestV2114ForecastDaysToPay:
    """[v2.1.14] the forecast rows carry the server-computed countdown
    (days from TODAY to the pay date) + the "sem data" shape."""

    def test_days_to_pay_column(self, svc, monkeypatch):
        """A dated future row carries days_to_pay as an INT (pay −
        today); the announced-without-a-date row (the 9999 sentinel)
        stays on the Agenda's own rows with no_pay_date True, sorted
        after every dated row."""
        from webui.services.portfolio_provents import agenda_report
        _, aid = _seed(svc)
        _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
        today = date.today()
        future_pay = (today + timedelta(days=40)).isoformat()
        past_ex = (today - timedelta(days=10)).isoformat()
        future_ex = (today + timedelta(days=10)).isoformat()
        _fake_events(monkeypatch, {"PETR4": [
            # past ex + FUTURE pay → the dated forecast row
            {"ex_date": past_ex, "pay_date": future_pay,
             "event_date": past_ex, "type": "Dividendo",
             "type_key": "div", "rate": 1.0, "future": True,
             "source": "b3"},
            # future ex + NO pay date → the 9999 row (an announcement)
            {"ex_date": future_ex, "pay_date": "",
             "event_date": future_ex, "type": "Dividendo",
             "type_key": "div", "rate": 0.8, "future": True,
             "source": "b3"},
        ]})
        rep = agenda_report("all")
        assert rep["ok"]

        # the DATED row on the forecast: an int days_to_pay, no date flag
        fc = rep["forecast"]["rows"]
        # [v2.1.14] the forecast carries the "sem data" row too (sorted
        # last, flagged) — the DATED row is the one that schedules money.
        assert len(fc) == 2, "dated row + the flagged sem-data row"
        assert fc[0]["no_pay_date"] is False and isinstance(fc[0]["days_to_pay"], int)
        assert fc[-1]["no_pay_date"] is True and fc[-1]["days_to_pay"] is None
        assert fc[-1]["pay"].startswith("9999")
        row = fc[0]
        assert row["ticker"] == "PETR4"
        assert row["pay"] == future_pay
        assert isinstance(row["days_to_pay"], int)
        assert row["days_to_pay"] == 40
        assert row["no_pay_date"] is False

        # the no-date row (the 9999 sentinel): no_pay_date True, sorted
        # AFTER every dated row on the Agenda's own table
        nd = next(r for r in rep["rows"] if r.get("no_pay_date"))
        assert nd["pay"] == "9999-12-31"
        assert nd["pay_br"] == "—"
        assert rep["rows"][-1]["pay"] == "9999-12-31"
        # the 30/60/90 windows count only DATED money (the 9999 row
        # has no date to schedule — it never lands in a window)
        assert rep["forecast"]["windows"]["30"]["count"] == 0
        assert rep["forecast"]["windows"]["60"]["count"] == 1
        assert rep["forecast"]["windows"]["90"]["count"] == 1


class TestV2114Projection12m:
    """[v2.1.14] projection_12m — the payment-pattern read (monthly
    seasonality × today's quantity, firm-announced beats pattern)."""

    def _patch_prov_events(self, monkeypatch, events):
        """The seam: ProventosService.events_for at the class level (the
        _FixedEventsSvc shape the Painel suite established) — the
        function-local `ProventosService()` reads it."""
        from webui.services.proventos import ProventosService
        monkeypatch.setattr(
            ProventosService, "events_for",
            lambda self, tk, offline=False: events.get(tk, []))

    def test_the_pattern_projection_with_a_firm_event(self, svc,
                                                      monkeypatch):
        """A held ticker with monthly historical rates + ONE firm future
        event: the 4 KPIs, the 12-month chart (base/piso/teto), the
        by_ticker rows — and the firm month's base reads the ANNOUNCED
        rate, not the pattern."""
        from webui.services.portfolio_provents import projection_12m
        _, aid = _seed(svc)
        _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
        # a second held ticker with NO payment history — its months
        # project 0 (and it never rides the by_ticker table)
        _tx(svc, aid, ticker="VALE3", quantity=100, price=10.0,
            date="2026-01-05")

        # PETR4's pattern: 0,50 every January, 1,00 every February and
        # a 0,30 March pattern the FIRM event below must override
        self._patch_prov_events(monkeypatch, {"PETR4": [
            {"type_key": "div", "rate": 0.50, "type": "Dividendo",
             "ex_date": "2026-01-05", "pay_date": "2026-01-15"},
            {"type_key": "div", "rate": 1.00, "type": "Dividendo",
             "ex_date": "2026-02-05", "pay_date": "2026-02-15"},
            {"type_key": "div", "rate": 0.30, "type": "Dividendo",
             "ex_date": "2026-03-05", "pay_date": "2026-03-15"},
            # the FIRM future event: an announced 2,00 with a pay date
            # inside the projection window's March
            {"type_key": "div", "rate": 2.00, "type": "Dividendo",
             "ex_date": (date.today()
                         + timedelta(days=20)).isoformat(),
             "pay_date": self._march_pay_date()},
        ], "VALE3": []})

        rep = projection_12m("all")
        assert rep["ok"] and not rep.get("empty")

        # ── the KPI family ──────────────────────────────────────────
        labels = [k["label"] for k in rep["kpis"]]
        assert labels == ["Renda projetada 12m", "Média mensal",
                          "Melhor mês", "Pior mês"]
        by_label = {k["label"]: k for k in rep["kpis"]}
        # jan 50 + fev 100 + firm mar 200 = 350,00 (VALE3 adds nothing)
        assert by_label["Renda projetada 12m"]["value"] == "R$ 350,00"
        assert by_label["Média mensal"]["value"] == "R$ 29,17"
        assert by_label["Melhor mês"]["value"].endswith("R$ 200,00")
        assert "R$ 0,00" in by_label["Pior mês"]["value"]

        # ── the chart: 12 labels, the base/piso/teto datasets ───────
        chart = rep["chart"]
        assert len(chart["labels"]) == 12
        ds = {d["label"]: d["data"] for d in chart["datasets"]}
        assert set(ds) == {"Base (padrão)", "Piso (mín. histórico)",
                           "Teto (máx. histórico)"}
        base = ds["Base (padrão)"]
        i_jan = self._month_index(chart["labels"], 1)
        i_fev = self._month_index(chart["labels"], 2)
        i_mar = self._month_index(chart["labels"], 3)
        assert base[i_jan] == 50.0            # 100 × 0,50 (the pattern)
        assert base[i_fev] == 100.0           # 100 × 1,00
        assert base[i_mar] == 200.0            # the ANNOUNCED 2,00 —
        #   NOT the pattern's 0,30 → 30,00 (known beats pattern)
        # every pattern-less month projects 0 (VALE3's months too)
        assert sum(base) == pytest.approx(350.0)
        assert base.count(0.0) == 9
        # the band: single-rate months carry piso == teto == base
        assert ds["Piso (mín. histórico)"][i_jan] == 50.0
        assert ds["Teto (máx. histórico)"][i_jan] == 50.0
        # the firm money enters the band at its exact value
        assert ds["Piso (mín. histórico)"][i_mar] == 200.0
        assert ds["Teto (máx. histórico)"][i_mar] == 200.0

        # ── the by_ticker table: PETR4 only (VALE3 has no history →
        # its months project 0 and it never rides the table) ─────────
        assert rep["by_ticker"]["columns"] == \
            ["Ticker", "Quantidade", "Renda 12m (est.)", "Parte"]
        rows = rep["by_ticker"]["rows"]
        assert len(rows) == 1
        assert rows[0][0] == "PETR4"
        assert rows[0][1] == "100"
        assert rows[0][2] == "R$ 350,00"
        assert rows[0][3] == "100,0%"

        # the monthly detail: the firm month is flagged
        monthly = {m["label"]: m for m in rep["monthly"]}
        firm_label = chart["labels"][i_mar]
        assert monthly[firm_label]["firm"] is True
        assert monthly[firm_label]["base_br"] == "R$ 200,00"

    def test_a_no_positions_scope_answers_the_empty_note(self, svc,
                                                          monkeypatch):
        from webui.services.portfolio_provents import projection_12m
        _, aid = _seed(svc)          # account with NO transactions
        rep = projection_12m("all")
        assert rep["empty"] == "no_positions"
        assert "Sem posições" in rep["note"]

    # ── helpers ─────────────────────────────────────────────────────
    @staticmethod
    def _march_pay_date() -> str:
        """The pay date of the March INSIDE the projection window (the
        current month + 11 forward always carries exactly one)."""
        t = date.today()
        delta = (3 - t.month) % 12
        y = t.year + (t.month - 1 + delta) // 12
        return f"{y:04d}-03-10"

    @staticmethod
    def _month_index(labels: list[str], month: int) -> int:
        for i, lb in enumerate(labels):
            if lb.startswith(f"{month:02d}/"):
                return i
        raise AssertionError(f"month {month} not in {labels}")


class TestV2115Projection12mStatus:
    """[v2.1.15] openai P2 — the month STATUS semantics: pay-date
    months only, the three-state anunciado/padrão/misto, the undated
    pool and the evidence count."""

    def _patch(self, monkeypatch, events):
        from webui.services.proventos import ProventosService
        monkeypatch.setattr(
            ProventosService, "events_for",
            lambda self, tk, offline=False: events.get(tk, []))

    def test_mixed_month_and_the_undated_pool(self, svc, monkeypatch):
        """PETR4 pays a FIRM march + VALE3 carries the march PATTERN:
        the month reads 🔶 misto (not the binary "anunciado" that
        painted one ticker's announcement over the whole month); an
        announced event WITHOUT a pay date rides the undated pool,
        never a fabricated month."""
        from webui.services.portfolio_provents import projection_12m
        _, aid = _seed(svc)
        _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
        _tx(svc, aid, ticker="VALE3", quantity=100, price=10.0,
            date="2026-01-05")
        t = date.today()
        # the march INSIDE the projection window
        delta = (3 - t.month) % 12
        y = t.year + (t.month - 1 + delta) // 12
        pay = f"{y:04d}-03-10"
        self._patch(monkeypatch, {
            "PETR4": [
                # the march PATTERN for PETR4 (the past years)
                {"type_key": "div", "rate": 0.50, "type": "Dividendo",
                 "ex_date": "2024-03-05", "pay_date": "2024-03-15"},
                # the FIRM march (announced, pay-dated) — replaces
                # PETR4's pattern with 2,00
                {"type_key": "div", "rate": 2.00, "type": "Dividendo",
                 "ex_date": (t + timedelta(days=15)).isoformat(),
                 "pay_date": pay},
            ],
            "VALE3": [
                # VALE3's march pattern (0,30) — the month stays mixed
                {"type_key": "div", "rate": 0.30, "type": "Dividendo",
                 "ex_date": "2025-03-05", "pay_date": "2025-03-15"},
                # an announced-but-UNDATED future event (ex-date only):
                # the undated pool, never a fabricated month
                {"type_key": "div", "rate": 1.00, "type": "Dividendo",
                 "ex_date": (t + timedelta(days=40)).isoformat(),
                 "pay_date": ""},
            ]})
        rep = projection_12m("all")
        assert rep["ok"]
        monthly = {m["label"]: m for m in rep["monthly"]}
        march = monthly.get(f"03/{y:04d}")
        assert march is not None
        # PETR4 firm 200 + VALE3 pattern 30 → MIXED with both totals
        assert march["status"] == "mixed"
        assert march["firm"] is False          # the v2.1.14 bool is
        # all-announced-only now
        assert march["firm_br"] == "R$ 200,00"
        assert march["pattern_br"] == "R$ 30,00"
        assert march["base_br"] == "R$ 230,00"
        # the pattern carries its evidence count
        assert march["n_obs"] == 1
        # the undated pool: VALE3's 100 × 1,00 announced with NO pay
        # date → R$ 100 in the note, in NO month
        assert rep["undated_br"] == 100.0
        assert "SEM data de pagamento" in rep["undated_note"]

    def test_the_pay_date_owns_the_month_not_the_ex_date(self, svc,
                                                         monkeypatch):
        """A firm event whose EX-date sits in February but whose PAY
        date sits in March counts in MARCH (the cash-receipt month) —
        the old ex-date fallback painted it February."""
        from webui.services.portfolio_provents import projection_12m
        _, aid = _seed(svc)
        _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
        t = date.today()
        delta = (3 - t.month) % 12
        y = t.year + (t.month - 1 + delta) // 12
        self._patch(monkeypatch, {"PETR4": [
            {"type_key": "div", "rate": 2.00, "type": "Dividendo",
             "ex_date": f"{y:04d}-02-25",          # February ex
             "pay_date": f"{y:04d}-03-10"},        # MARCH pay
        ]})
        rep = projection_12m("all")
        monthly = {m["label"]: m for m in rep["monthly"]}
        assert monthly[f"03/{y:04d}"]["status"] == "firm"
        assert monthly[f"03/{y:04d}"]["base_br"] == "R$ 200,00"
        # February stays pattern (nothing lands there)
        assert monthly[f"02/{y:04d}"]["status"] == "pattern"
        assert monthly[f"02/{y:04d}"]["base_br"] == "R$ 0,00"



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-3 round's proventos Visão geral refactor + income-goal payload
# (was tests/webui/test_v2208_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the proventos refactor: Visão geral + the URLs ───────────────────────

class TestV2208ProventosVisao:
    JS = WEBUI_JS
    ROUTES = (REPO / "webui" / "routes" / "pages.py"
              ).read_text(encoding="utf-8")

    def test_the_visao_geral_first_tab(self):
        """The restructure: 📊 Visão geral (the KPIs, the two Meta
        bars, the two donuts, the por ativo table) is the FIRST tab;
        📋 Eventos recebidos keeps the heatmap + events table."""
        assert "pill('visao', '📊 Visão geral'," in self.JS
        assert "var tab = st.provTab || 'visao';" in self.JS
        assert "function renderProvVisao(j) {" in self.JS
        # the KPI row renders in the VISÃO pane
        assert "$('cart-prov-visao')" in self.JS

    def test_the_meta_mensal_and_anual_bars(self):
        """The bar pair: 🎯 Meta mensal renda passiva (renamed) + 🎯
        Meta anual renda passiva (its OWN goal — the user: "another
        goal value")."""
        assert "🎯 Meta mensal renda passiva" in self.JS
        assert "🎯 Meta anual renda passiva" in self.JS
        assert "data-goal-edit-year=" in self.JS
        assert "income_goal_year_map" in self.JS

    def test_the_pace_is_ytd_over_12(self):
        """The user's correction: "No ritmo de R$ 4.483,07/mês — YTD
        R$ 4.483,07 em 12 meses" printed the SAME number twice — the
        pace line's own number is the year's monthly AVERAGE
        (YTD ÷ 12), not the annualized YTD/months×12."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert "_pace = _ytd / 12.0" in src
        assert "_ytd / _months_elapsed * 12.0" not in src

    def test_the_por_ativo_donut(self):
        """The donut pair: 🍩 Renda por tipo + 🍩 Renda por ativo side
        by side, both named (the chart AND the table get names)."""
        assert "🍩 Renda por tipo (12m)" in self.JS
        assert "🍩 Renda por ativo (12m)" in self.JS
        assert 'id="prov-tk-chart"' in self.JS
        assert "prov-mix-row" in self.JS
        css = (REPO / "webui" / "static" / "css" / "app.css"
               ).read_text(encoding="utf-8")
        assert ".prov-mix-row" in css

    def test_the_proventos_subtab_urls(self):
        """The user's ask: assign URLs to the tabs — client slugs +
        server slugs + the pill's pushState + the deep-link arming."""
        assert "var PROV_SUB_SLUGS = { visao: 'proventos'" in self.JS
        assert "function pushProvUrl() {" in self.JS
        assert "'proventos-eventos': 'proventos'," in self.JS
        assert "'proventos-sustentabilidade': 'proventos' };" in self.JS
        assert "root.setAttribute('data-provsub', 'eventos');" in self.JS
        assert '"proventos-eventos": "proventos:eventos",' in self.ROUTES
        assert '"proventos-sustentabilidade": "proventos:sust",' \
            in self.ROUTES
        assert '"proventos-previsao": "proventos:previsao",' in self.ROUTES

    def test_the_meta_kpi_is_retired(self):
        """The KPI card that repeated the bar's own number is gone —
        the bars carry the read."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"Meta de renda passiva"' not in src

    def test_income_mix_carries_by_ticker(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"by_ticker": _by_ticker_payload(),' in src


class TestV2208IncomeGoalPayload:
    """The annual goal + the pace correction ride the payload."""

    def test_goal_year_and_pace_ride_the_payload(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"goal_year": _goal_year,' in src
        assert '"ytd_pct": (round(_ytd_pct, 1) if _ytd_pct is not None' \
            in src
        assert '_goal_for("portfolio.income_goal_year_map",' in src
        # the settings schema ships the annual keys
        settings = (REPO / "webui" / "services" / "settings.py"
                    ).read_text(encoding="utf-8")
        assert '"portfolio.income_goal_year_map"' in settings
        assert '"portfolio.income_goal_year"' in settings



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the race-fences round's proventos Visão geral (goal row, legends, palette, save honesty)
# (was tests/webui/test_v2209_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the proventos Visão geral: goal row, legends, palette, save honesty ──

class TestV2209ProventosVisao:
    JS = WEBUI_JS
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")

    def test_the_goal_row_wraps_both_bars(self):
        """The user's ask — the two 🎯 bars side by side, not one on
        top of the other: the mensal + the anual wrap in ONE
        .prov-goal-row grid."""
        assert "html += '<div class=\"prov-goal-row\">';" in self.JS
        assert "html += '</div>';" in self.JS   # the row's own close
        assert ".prov-goal-row {" in self.CSS
        assert ".prov-goal-row .prov-goal { margin: 0; }" in self.CSS
        # stacking under 900px
        assert "@media (max-width: 900px) { .prov-goal-row { " \
               "grid-template-columns: 1fr; } }" in self.CSS

    def test_both_legends_moved_on_top(self):
        """The legends render BEFORE the chart wearing the -top twin
        (the user's ask: legend with just the items on top, not the
        list on the side)."""
        legend_top = "'<ul class=\"prov-mix-legend prov-mix-legend-top\">'"
        assert self.JS.count(legend_top) == 2   # by-type + by-ticker
        # the legend markup precedes the chart markup in BOTH builders
        assert "prov-mix-legend-top\"></li>' +" not in self.JS   # never last
        assert '<div class="prov-mix-chart"><canvas id="prov-mix-chart"' in self.JS
        assert '<div class="prov-mix-chart"><canvas id="prov-tk-chart"' in self.JS
        assert ".prov-mix-legend-top {" in self.CSS
        assert ".prov-mix-legend-top li { display: inline-flex;" in self.CSS
        # the chart comes AFTER the legend in both panes
        by_type = self.JS.split("🍩 Renda por tipo (12m)</h3></div>'")[1] \
                          .split("'</div>';")[0]
        assert by_type.index("prov-mix-legend-top") < by_type.index("prov-mix-chart")
        by_tk = self.JS.split("🍩 Renda por ativo (12m)</h3></div>'")[1] \
                       .split("'</div>';")[0]
        assert by_tk.index("prov-mix-legend-top") < by_tk.index("prov-mix-chart")

    def test_the_legend_items_carry_the_read(self):
        """[v2.2.0.11] the values joined the legend; [v2.2.1.0] THE
        VALUES LEFT THE LEGEND AGAIN (the user's ask: "no need to put
        the values like 10% (R$ 6.724,14) on the legent, just on the
        ring, as it already has") — the legend is the dot + name only;
        the % + R$ read rides the ring's own slice tooltip (the
        Chart.js callback), which it always carried."""
        assert "class=\"prov-mix-read\">" not in self.JS
        assert "kp + '% (' + valEsc(kb)" not in self.JS
        assert "tp + '% (' +" not in self.JS
        # the ring's slice tooltip still carries the read (both donuts)
        assert "return String(p).replace('.', ',') +" in self.JS
        assert "'% (' + br + ')'" in self.JS

    def test_the_por_ativo_donut_wears_the_pie_palette(self):
        """The user's ask — each ticker has its own color on the ring:
        the legend dots AND the chart's colors ride _pieColors.
        [v2.2.2.4] U3 — the chart-refactor round: the doughnuts ride
        the ONE buildMixDoughnut builder (the palette rides its
        argument, not the retired inline property form)."""
        assert "var tkPal = _pieColors(" \
               "Object.keys(im.by_ticker).length);" in self.JS
        assert "_pieColors(tkKeys.length)," in self.JS

    def test_the_one_doughnut_builder(self):
        """[v2.2.2.4] U2/U3 — THE CHART REFACTOR: both 🍩 ride ONE
        builder + ONE color vocabulary (the palette was born twice in
        the same file — MIX_COLORS the legend's, MIX_COLORS2 the
        chart's — one round apart; the refactor retired the twin)."""
        assert "function buildMixDoughnut(" in self.JS
        assert "st.mixChart = buildMixDoughnut(" in self.JS
        assert "st.tkChart = buildMixDoughnut(" in self.JS
        assert "new Chart(canvas.getContext('2d'), {" in self.JS
        # ONE palette — the declared twin copy is retired
        assert "var MIX_COLORS2" not in self.JS
        assert "var MIX_COLORS = { div: '#F9CEA2'" in self.JS

    def test_the_tooltip_slice_read(self):
        """The slice's own tooltip carries the % + the BRL — the
        "88,3% (R$ 715,23)" shape (brl2 ships the R$ included)."""
        assert "'% (' + br + ')'" in self.JS
        assert "'% (' + (t.br || '') + ')'" in self.JS

    def test_the_goal_save_is_honest(self):
        """G7 — both fetches check r.ok; the save fails whenever
        ok !== true OR res.errors is a non-empty object (whatever the
        key — the latched-store block answers errors._), a failure
        ALERTS the first message, and only a true success refetches."""
        save = self.JS.split("function saveGoalMap(")[1] \
                      .split(".catch(function(err) {")[0]
        assert save.count("if (!r.ok) throw new Error('HTTP ' + r.status);") == 2
        assert "if (!res || res.ok !== true ||" in save
        assert "(res.errors && Object.keys(res.errors).length)) {" in save
        assert "alert('Erro ao salvar a meta: ' + msg);" in save
        # the failure path alerts — never a silent repaint
        tail = self.JS.split("function saveGoalMap(")[1] \
                      .split("var goalBtn")[0]
        assert "alert('Erro ao salvar a meta: ' +" in tail
        assert "loadProventos();" in save  # only the true success
