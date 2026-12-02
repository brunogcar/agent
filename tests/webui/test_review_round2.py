"""tests/webui/test_review_round2.py — the [v2.0.9] total-return round.

The user's asks (the Evolução delta cells + the uploaded-image chart,
the accent reload) + the roadmap's data-quality items the four
external LLM reviews ranked (openai's #1–#5: total-return accounting,
the dividend cashflow calendar, freshness indicators, provenance,
the vs-mês-anterior chips; the YTD continuity in the DDM fetchers)
+ this round's review fixes (the catch-gen guards and the dead retry
are JS-side — pinned by the static-asset string checks and verified
live in the browser; this file pins the PYTHON-side math):

  - the CASH LEDGER: implicit deposits fund uncovered buys (a legacy
    book reads saldo = proventos + vendas), payment-dated proventos
    credit NET JCP, retiradas leave
  - the TOTAL-RETURN pair beats the price pair when dividends exist
  - the FUNDS CRUD roundtrip + its validation
  - the AGENDA report (future ex = estimado, past ex = garantido,
    JCP net of the 15% IRRF)
  - the CDI coverage guard (a partial SGS daily series forces the
    monthly fallback + the honest provenance label)
  - the TTM excludes events without a real ex-date
  - the 5A average labels itself as event-bearing years
  - the last PAID event is chosen by payment date
  - the DDM fetchers' YTD continuity (a gap nulls the acumulado)
  - the freshness line builder (source · obs · sync + the warning)
  - the contract vocabularies (delta cells, heatmap cells, the
    color-box columns, two_column rows) + a DISPATCH-level guard test
    (the review's zero-coverage finding)

Run:  python -m pytest tests/webui/test_review_round2.py -v
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.webui.conftest import (  # noqa: F401
    _fake_prices, _seed, _tx,
)


# ── 1. THE CASH LEDGER (the total-return round's core) ──────────────────────

def test_cash_ledger_implicit_deposit(svc, monkeypatch):
    """A LEGACY book (no fund records): every buy is implicitly funded
    at its own date — saldo = proventos + vendas, nothing invented."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    from tests.webui.conftest import _fake_events
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    # the buy (1000) is fully implicit; the dividend (rate 1.00 × 100)
    # lands on the PAYMENT date
    assert led["implicit_total"] == pytest.approx(1000.0)
    assert led["totals"]["deposits"] == 0.0
    assert led["totals"]["dividends"] == pytest.approx(100.0)
    assert led["balance_today"] == pytest.approx(100.0)


def test_cash_ledger_aportes_jcp_net_and_retirada(svc, monkeypatch):
    """Aporte 2000 → buy 1000 → JCP 1,00/ação (NET 0,85 — the IRRF)
    → retirada 100: saldo = 985."""
    _, aid = _seed(svc)
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "date": "2026-01-02", "amount": 2000.0,
                            "note": "aporte inicial"})["ok"]
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    from tests.webui.conftest import _fake_events
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "JCP",
        "rate": 1.0, "future": False, "source": "b3"}]})
    assert svc.create_fund({"account_id": aid, "kind": "withdraw",
                            "date": "2026-11-20", "amount": 100.0})["ok"]
    import webui.services.portfolio_perf as pp
    led = pp.cash_ledger("all")
    # the aporte COVERS the buy — no implicit deposit anywhere
    assert led["implicit_total"] == 0.0
    assert led["totals"]["deposits"] == pytest.approx(2000.0)
    assert led["totals"]["withdraws"] == pytest.approx(100.0)
    # JCP credits NET of the 15% IRRF: 100 shares × 1,00 × 0,85 = 85
    assert led["totals"]["dividends"] == pytest.approx(85.0)
    assert led["balance_today"] == pytest.approx(985.0)


def test_total_return_beats_price_return_with_dividends(svc, monkeypatch):
    """The review round's #1: a dividend-heavy book read as
    underperforming its actual investor return — the total pair now
    reads ABOVE the price pair by exactly the dividend effect."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [
        ("2026-01-05", 10.0), ("2026-11-01", 11.0)]})
    from tests.webui.conftest import _fake_events
    _fake_events(monkeypatch, {"PETR4": [{
        "ex_date": "2026-06-01", "pay_date": "2026-06-30",
        "event_date": "2026-06-01", "type": "Dividendo",
        "rate": 1.0, "future": False, "source": "b3"}]})
    import webui.services.portfolio_perf as pp
    monkeypatch.setattr(pp, "_cdi_daily",
                        lambda f, t: ([], {"source": "sgs-diária",
                                           "coverage": 0.0}))
    rep = pp.performance_report("all")
    # price: 1000 → 1100 (+10%); total: 1100 + 100 cash = +20%
    assert rep["twr_total"] == pytest.approx(0.10, abs=1e-6)
    assert rep["twr_total_return"] == pytest.approx(0.20, abs=1e-6)
    assert rep["dividends_net"] == pytest.approx(100.0)
    assert rep["cash_balance"] == pytest.approx(100.0)
    assert rep["xirr_total"] >= rep["xirr"]
    assert rep["cdi_source"] == "sgs-diária"


# ── 2. THE FUNDS CRUD ────────────────────────────────────────────────────────

def test_funds_crud_roundtrip(svc):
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


# ── 3. THE AGENDA (the dividend cashflow calendar) ───────────────────────────

def test_agenda_report_future_and_firm_events(svc, monkeypatch):
    """Future ex-date → ESTIMADO (the current position); past ex + future
    pay → GARANTIDO; JCP net of the IRRF."""
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _fake_prices(monkeypatch, {"PETR4": [("2026-01-05", 10.0)]})
    from tests.webui.conftest import _fake_events
    today = date.today().isoformat()
    future_ex = (date.today() + timedelta(days=10)).isoformat()
    future_pay = (date.today() + timedelta(days=40)).isoformat()
    past_ex = (date.today() - timedelta(days=10)).isoformat()
    _fake_events(monkeypatch, {"PETR4": [
        # future ex + future pay → estimado
        {"ex_date": future_ex, "pay_date": future_pay,
         "event_date": future_ex, "type": "Dividendo",
         "rate": 1.0, "future": True, "source": "b3"},
        # past ex + future pay → direito garantido, JCP NET of 15%
        {"ex_date": past_ex, "pay_date": future_pay,
         "event_date": past_ex, "type": "JCP",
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


# ── 4. THE CDI COVERAGE GUARD + PROVENANCE (openai's P1 + P2) ───────────────

def test_cdi_partial_daily_forces_the_monthly_fallback(monkeypatch):
    """A non-empty but INCOMPLETE daily SGS series must not compound as
    if complete — the monthly fallback takes over and the provenance
    names the estimate."""
    import webui.services.portfolio_perf as pp

    def _sgs(code, start="", end=""):
        # 1 business day over a 30-business-day window (~3% coverage)
        return {"status": "ok",
                "observations": [{"ref_date": "2026-01-05", "value": 0.05}]}

    import data_sources.bcb.sgs.query_engine as sgsmod
    monkeypatch.setattr(sgsmod, "series", _sgs)
    monkeypatch.setattr(pp, "_cdi_cache", {})

    def _juros(slug="", limit=0):
        return {"status": "ok", "observations": [
            {"ref_date": "2026-01", "month_value": 13.0}]}

    # the juros history module may import-fail in a bare test env (its
    # DB deps) — _cdi_daily swallows that; a FAKE module under the
    # exact import path proves the fallback actually RAN.
    import sys, types
    fake = types.ModuleType("skills.ddm.juros.history")
    fake.juros_history = _juros
    monkeypatch.setitem(sys.modules, "skills.ddm.juros.history", fake)
    factors, prov = pp._cdi_daily("2026-01-01", "2026-02-15")
    # the partial daily series was REFUSED — the monthly derivation ran
    assert prov["source"] == "ddm-mensal (estimada)"
    assert prov["degraded_daily"] is True
    assert factors, "the fallback produced factors"


# ── 5. THE PROVENTOS FIXES (openai's P2 round) ───────────────────────────────

def _prov_event(ex_date, pay_date, rate, ev_type="Dividendo"):
    return {"ex_date": ex_date, "pay_date": pay_date,
            "approved_on": ex_date,
            "event_date": ex_date or pay_date,
            "year": int((ex_date or pay_date)[:4]), "type": ev_type,
            "type_key": "jcp" if ev_type == "JCP" else "div",
            "rate": rate, "rate_color": None, "yield_ex": None,
            "yield_color": None, "related_to": "", "remarks": "",
            "classes": [], "future": False}


def test_ttm_demands_a_real_ex_date():
    """An event whose event_date FELL BACK to a payment date (no
    ex-date shipped) stays OUT of the ex-date TTM window."""
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [
        _prov_event((today - timedelta(days=100)).isoformat(), None, 0.10),
        # NO ex-date: the payment date carries it for display only —
        # the TTM must NOT count the 7.00
        _prov_event(None, (today - timedelta(days=50)).isoformat(), 7.00),
    ]
    for e in events:
        e["event_date"] = e["ex_date"] or e["pay_date"]
    svc._events_cache["TEST9"] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    by_label = {k["label"]: k for k in res["kpis"]}
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 0,10"


def test_5a_average_labels_the_event_bearing_years():
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    year = date.today().year + 1
    events = [_prov_event(f"{y}-06-01", f"{y}-06-30", 1.0)
              for y in (year - 3, year - 2, year - 1)]
    svc._events_cache["TEST9"] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    by_label = {k["label"]: k for k in res["kpis"]}
    card = by_label["Média dos Anos com Eventos (5A)"]
    assert card["value"] == "R$ 1,00"
    # the tooltip names the EVENT-BEARING COMPLETE years it rode
    # (the current year is never "complete")
    assert str(year - 2) in card["tooltip"] and "eventos" in card["tooltip"]


def test_last_paid_event_is_chosen_by_payment_date():
    """Two paid events whose payment dates do NOT follow their ex-date
    order: the card names the LATEST cash that landed."""
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [
        # ex LATER, paid EARLIER
        _prov_event((today - timedelta(days=80)).isoformat(),
                    (today - timedelta(days=70)).isoformat(), 9.99),
        # ex EARLIER, paid LATER ← the last pagamento realizado
        _prov_event((today - timedelta(days=100)).isoformat(),
                    (today - timedelta(days=40)).isoformat(), 0.10),
    ]
    for e in events:
        e["event_date"] = e["ex_date"]
    svc._events_cache["TEST9"] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    sec = next(s for s in res["sections"]
               if s.get("type") == "two_column"
               and "Último pagamento" in s.get("left_title", ""))
    pay_row = sec["left_rows"][0]            # "Data de pagamento"
    # the 0.10's payment (40 days ago) is the most recent cash — the
    # 9.99's (70 days ago) is NOT the last despite its later ex-date
    assert pay_row["value"] == _fmt_date_helper(
        (today - timedelta(days=40)).isoformat())


def _fmt_date_helper(iso: str) -> str:
    dd, mm, yy = iso[8:10], iso[5:7], iso[:4]
    return f"{dd}/{mm}/{yy}"


# ── 6. THE DDM FETCHERS' YTD CONTINUITY (openai's P2) ────────────────────────

def test_juros_gap_nulls_the_media_no_ano():
    """A missing month inside the year: the média no ano is None (a
    bridged average never reads as a complete year-to-date)."""
    from data_sources.ddm.juros.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 1.0, "Mar": 1.0, "Abr": 1.0}}}
    # Fev missing → the chain breaks at Mar
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["media_no_ano"] == pytest.approx(1.0)
    assert by_ref["2026-03"]["media_no_ano"] is None   # the gap
    assert by_ref["2026-04"]["media_no_ano"] is None


def test_poupanca_gap_nulls_the_acumulado_no_ano():
    from data_sources.ddm.poupanca.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 0.5, "Mar": 0.6, "Abr": 0.6}}}
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["acumulado_no_ano"] == pytest.approx(0.5)
    assert by_ref["2026-03"]["acumulado_no_ano"] is None
    assert by_ref["2026-03"]["acumulado_12m"] is None


def test_inflation_gap_nulls_the_site_acumulado():
    """The SITE's year_acumulado bridges its own gaps — the fetcher
    validates what it parsed: a broken year chain nulls it."""
    import data_sources.ddm.inflation.fetcher as f
    html = (
        "<table><tr><td>Ano</td><td>Jan</td></tr>"
        "<tr><td>2026</td><td>0,5</td></tr></table>"
        "<table>"
        "<tr><td>Mes/Ano</td><td>Indice</td><td>Acum ano</td><td>Acum12m</td></tr>"
        # DESC: Abr (no Mar before it → Jan-Fev gap at Fev)
        "<tr><td>Abr/2026</td><td>0,40</td><td>2,00</td><td>5,00</td></tr>"
        "<tr><td>Fev/2026</td><td>0,30</td><td>0,80</td><td>4,00</td></tr>"
        "<tr><td>Jan/2026</td><td>0,50</td><td>0,50</td><td>3,00</td></tr>"
        "</table>")
    rows = f.parse_historical_table(html)
    by_ref = {r["ref_date"]: r for r in rows}
    # Jan's chain is fine; Fev's too (Jan→Fev consecutive); Abr's is NOT
    # (Fev→Abr skips Mar) — the site's 2,00 was a bridged YTD
    assert by_ref["2026-01"]["year_acumulado"] == pytest.approx(0.5)
    assert by_ref["2026-02"]["year_acumulado"] == pytest.approx(0.8)
    assert by_ref["2026-04"]["year_acumulado"] is None


def test_consecutive_months_helper():
    from data_sources.ddm._parsers import consecutive_months, months_apart
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-12", "2027-01"])
    assert months_apart("2026-01", "2026-03") == 2
    assert months_apart("bad", "2026-03") is None


# ── 7. THE FRESHNESS LINE BUILDER (openai's #3) ─────────────────────────────

def test_freshness_line_and_missing_month_warning():
    from webui.services.freshness import freshness_line
    syncs = {"sgs": "2026-12-02T16:30:12",
             "ddm-juros": "2026-11-29T17:50:18"}
    line = freshness_line([
        {"label": "BCB SGS", "sync": "sgs", "last_obs": "2026-12-01"},
        {"label": "DDM Juros", "sync": "ddm-juros",
         "last_obs": "2026-10", "monthly": True},
    ], syncs)
    assert "BCB SGS" in line and "01/12/2026" in line
    assert "02/12 16:30" in line
    # October with December today → 2 months behind → the warning
    assert "⚠️" in line and "mês faltando" in line
    # one month behind is the publication lag — no warning
    line2 = freshness_line([
        {"label": "DDM Juros", "sync": "ddm-juros",
         "last_obs": "2026-11", "monthly": True}], syncs)
    assert "⚠️" not in line2


# ── 8. THE CONTRACT VOCABULARIES + A DISPATCH TEST (minimax's
#        zero-coverage finding) ────────────────────────────────────────────────

def test_contract_delta_cell_vocabulary():
    from webui.adapters.contract import validate_section
    sec = {"type": "table", "columns": ["Data", "Ações"],
           "rows": [[{"text": "29/11/2026"},
                     {"text": "374",
                      "delta": {"text": "+2", "dir": 1}}]]}
    assert validate_section(sec) == []
    # a typo'd delta / cell / column key is REPORTED (never fatal)
    bad = {"type": "table", "columns": ["Data"],
           "rows": [[{"text": "x", "delta": {"texts": "+2"}}]]}
    assert validate_section(bad)
    bad_col = {"type": "table",
               "columns": [{"box": "#fff", "boxes": []}],
               "rows": [["a"]]}
    assert validate_section(bad_col)


def test_contract_heatmap_and_two_column_and_ratio_grid():
    from webui.adapters.contract import validate_section
    # heatmap: dict cells need text + the {bg, color, tooltip} vocab
    ok = {"type": "heatmap", "columns": ["M", "2026"],
          "rows": [["jan", {"text": "0,5", "bg": "#fff",
                            "color": "#000", "tooltip": "x"}]]}
    assert validate_section(ok) == []
    bad = {"type": "heatmap", "columns": ["M"],
           "rows": [["jan", {"bg": "#fff", "color": "#000"}]]}   # no text
    assert validate_section(bad)
    bad2 = {"type": "heatmap", "columns": ["M"],
            "rows": [["jan", {"text": "x", "highlight": True}]]}
    assert validate_section(bad2)
    # two_column rows + ratio_grid items ride the KPI vocabulary
    bad3 = {"type": "two_column", "left_title": "L", "right_title": "R",
            "left_rows": [{"label": "a", "value": "1", "chips": []}],
            "right_rows": []}
    assert validate_section(bad3)
    bad4 = {"type": "ratio_grid", "categories": [
        {"items": [{"label": "x", "value": "1", "delta": {}}]}]}
    assert validate_section(bad4)


def test_dispatch_path_validates_a_typo():
    """The review's ZERO-COVERAGE finding: the suite never ran
    dispatch() — the guard itself was untested. A typo'd cell key
    surfaces through the registry's validation path."""
    from webui.adapters import registry as reg

    class _FakeService:
        def typo_probe(self):
            return {"status": "ok", "kpis": [], "sections": [
                {"type": "table", "columns": ["A"],
                 "rows": [[{"texts": "typo"}]]}]}

    reg.register("_test:typo", lambda: _FakeService().typo_probe,
                 family="test", label="typo probe")
    try:
        out = reg.dispatch("_test:typo", "PETR4")
        assert out.get("_contract_violations"), "the typo must surface"
    finally:
        reg._REGISTRY.pop("_test:typo", None)


# ── 9. THE AÇÕES DELTA CELLS + THE HORIZONTAL CHART (the user's asks) ────────

def test_evolucao_horizontal_chart_and_delta_payload(monkeypatch):
    import webui.services.acoes as acoesmod
    monkeypatch.setattr(acoesmod, "_price_history", lambda: {
        "status": "ok",
        "dates": ["2026-01-05", "2026-02-05"],
        "prices": [[0.99], [0.99, 3.00, 3.50, 60.0, 400.0]],
        "counts": [1, 5],
    })
    d = acoesmod.AcoesService().evolucao()
    charts = [s for s in d["sections"] if s["type"] == "chart"]
    h = [c for c in charts
         if c["chart_data"].get("options", {}).get("indexAxis") == "y"]
    assert len(h) == 1, "the horizontal composition chart exists"
    cd = h[0]["chart_data"]
    # the 16 GROUPED ranges; newest date FIRST (the image's top row)
    assert len(cd["data"]["datasets"]) == 16
    assert cd["data"]["labels"][0] == "2026-02-05"
    assert cd["data"]["labels"][-1] == "2026-01-05"
    assert cd["options"]["scales"]["x"]["max"] == 100
    assert cd["options"]["scales"]["x"]["stacked"] is True
    # the shares sum to exactly 100 per date (16 values)
    for i in range(len(cd["data"]["datasets"][0]["data"])):
        total = sum(ds["data"][i] for ds in cd["data"]["datasets"])
        assert total == pytest.approx(100.0, abs=0.05)
    # the delta cells: the TOP row (newest) carries them
    tbl = [s for s in d["sections"] if s["type"] == "table"][0]
    top = tbl["rows"][0]
    assert isinstance(top[1], dict) and top[1]["delta"]["dir"] == 1
    older = tbl["rows"][1]
    assert older[1] == "1"           # the older row: plain counts


# ── 9. THE POUPLANÇA FRESHNESS REGRESSION (found LIVE in the
#        v2.0.9 E2E: the overview's freshness block read ``series[0]``
#        — a NameError under the bare except — the inflation/juros
#        pattern pasted into the one-series method — silently
#        dropping the 🛰️ line exactly like the reviews hunt) ──────

def test_poupanca_overview_carries_the_freshness_line(monkeypatch):
    """The 🛰️ line must SURVIVE the payload — not vanish under a
    swallowed NameError (the live Poupança page shipped no line while
    Inflação/Juros did — the exact silent-failure shape)."""
    import webui.services.poupanca as pmod
    obs = [{"ref_date": "2026-10", "month_value": 0.50,
            "acumulado_no_ano": 5.00, "acumulado_12m": 6.00},
           {"ref_date": "2026-11", "month_value": 0.50,
            "acumulado_no_ano": 5.50, "acumulado_12m": 6.10}]
    monkeypatch.setattr(
        pmod, "_poupanca_history",
        lambda slug="", limit=60: {"status": "ok",
                                   "observations": obs})
    monkeypatch.setattr(pmod, "_index_history",
                        lambda *a, **k: {"status": "not_synced"})
    monkeypatch.setattr(pmod, "_juros_history",
                        lambda *a, **k: {"status": "not_synced"})
    import skills._freshness as fr
    monkeypatch.setattr(fr, "get_freshness",
                        lambda: {"ddm-poupanca": "2026-11-29T17:50:18"})
    # the module imports get_freshness INSIDE overview() — patch the
    # attribute the call site reads (skills._freshness.get_freshness).
    out = pmod.PoupancaService().overview()
    assert "freshness" in out, (
        "the 🛰️ line vanished — a swallowed exception dropped it")
    assert "DDM Poupança" in out["freshness"]
    assert "nov/2026" in out["freshness"]
    assert "29/11 17:50" in out["freshness"]
