"""tests/webui/test_empresa_valuation.py — [v2.2.1.16] the ONE canonical
valuation snapshot + the ratios-path unification (the company page's
Valuation-side pins of the roadmap round):

1. THE SNAPSHOT RESOLVER (skills/cvm/calculations/snapshot.py) — one
   {price, price_source, price_date, shares, shares_date, market_cap,
   enterprise_value} block: the two-tier price source label, the session
   stamp (dd/mm/aaaa), the class-aware market cap, each class's OWN
   last-trade date, the honest unit guard and the honest None gaps.
2. THE CONSUMERS — the company header (+ the identity card's session
   stamp "fechamento: dd/mm/aaaa") and the ratios MODE read the SAME
   block; CompanyService.ratios and ValuationService._ratios answer the
   SAME dpa/P-L basis (the roadmap's item 3 — one mode, one snapshot).
3. THE DPA UNIFICATION surface pin — the Proventos tab's 12M card and
   the dividends engine's dividends_at answer the SAME number (the
   documented TTM basis, both ways).

Run:  python -m pytest tests/webui/test_empresa_valuation.py -v
"""
from __future__ import annotations

import sqlite3

import pytest

from tests.webui.conftest import _seed_b3_events


# ══════════════════════════════════════════════════════════════════════════
# 1. THE SNAPSHOT RESOLVER — the ONE block (mocked dependency reads)
# ══════════════════════════════════════════════════════════════════════════

def _patch_snapshot_deps(monkeypatch, *, price=38.5, price_source="b3_trades",
                         price_date="2026-11-24", shares=13e9,
                         on_shares=5e9, pn_shares=8e9,
                         shares_date="2026-09-30",
                         debt=100e9, cash=30e9, is_unit=False,
                         on_close=None):
    """Patch the resolver's four dependency reads AT SOURCE (the resolver
    lazy-imports them inside the function — source patches bind at call
    time): fetchers._get_price (the two-tier chain), the shares engine
    (total + the on/pn class lanes + periods), debt/cash engines, and
    the cotahist classification + class-sibling close reads."""
    def _price(tk):
        if price is None:
            return {"status": "not_found",
                    "error": f"No trades for {tk}"}
        return {"status": "ok", "source": price_source,
                "last_price": price, "date": price_date}

    monkeypatch.setattr("skills.cvm.valuation.fetchers._get_price", _price)

    import skills.cvm.calculations.engines.shares as shares_mod

    def _shares_at(tk, d, share_class=None):
        if share_class == "on":
            return on_shares
        if share_class == "pn":
            return pn_shares
        return shares

    def _shares_periods(tk, share_class=None):
        return ([{"date": shares_date, "shares": shares}]
                if share_class is None else [])

    monkeypatch.setattr(shares_mod, "shares_at", _shares_at)
    monkeypatch.setattr(shares_mod, "shares_periods", _shares_periods)

    monkeypatch.setattr(
        "skills.cvm.calculations.engines.bpp.debt.debt_at",
        lambda c, d: debt)
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.bpa.cash.cash_at",
        lambda c, d: cash)
    monkeypatch.setattr(
        "data_sources.b3.cotahist.query_engine.instrument_class",
        lambda t: {"bdi": 2 if not is_unit else 2,
                   "kind": "Ação", "is_unit": is_unit})
    if on_close is not None:
        monkeypatch.setattr(
            "skills.cvm.calculations.snapshot._class_close",
            lambda tk: on_close)


def test_snapshot_one_basis_block(monkeypatch):
    """The ONE block: price · price_source · price_date (+ the dd/mm/aaaa
    stamp) · shares + shares_date · market_cap (price x shares here) ·
    enterprise_value (cap + debt - cash) — the two-tier label riding the
    price the b3_trades tier answered."""
    from skills.cvm.calculations.snapshot import resolve_snapshot
    _patch_snapshot_deps(monkeypatch)
    snap = resolve_snapshot("PETR4")
    assert snap["price"] == 38.5
    assert snap["price_source"] == "b3_trades"
    assert snap["price_date"] == "2026-11-24"
    assert snap["price_date_br"] == "24/11/2026"
    assert snap["shares"] == 13e9
    assert snap["shares_date"] == "2026-09-30"
    # price x shares (no class-aware upgrade: on+pn sum back 13e9 is only
    # exact when both lanes read — 5e9 + 8e9 == 13e9, so the upgrade
    # DOES apply once the class prices exist; without them it's plain
    # price x shares — the fail-open read pinned here)
    assert snap["market_cap"] == pytest.approx(38.5 * 13e9)
    assert snap["market_cap_source"] == "computed"
    assert snap["enterprise_value"] == pytest.approx(
        38.5 * 13e9 + (100e9 - 30e9))
    assert snap["unit_ticker"] is False


def test_snapshot_class_aware_cap_and_own_class_dates(monkeypatch):
    """The class-aware upgrade: on_n x preço(ON) + pn_n x preço(PN) when
    the class counts sum back to the total — and each class carries its
    OWN last-trade date (PETR3's Tuesday close vs the page class's
    Friday session — never implying one shared session)."""
    from skills.cvm.calculations.snapshot import resolve_snapshot
    _patch_snapshot_deps(
        monkeypatch,
        on_close={"price": 29.0, "date": "2026-11-22"})
    snap = resolve_snapshot("PETR4")
    # on 5e9 x 29.0 + pn 8e9 x 38.5 = 145e9 + 308e9 = 453e9 (≠ the
    # 500.5e9 the page-price x total read would give — the class weights)
    assert snap["market_cap"] == pytest.approx(453e9)
    # the page class (…4 = pn) reuses the MAIN price/date; the ON sibling
    # reads its OWN last close + its OWN date
    assert snap["class_prices"]["pn"] == {"price": 38.5,
                                         "date": "2026-11-24"}
    assert snap["class_prices"]["on"] == {"price": 29.0,
                                         "date": "2026-11-22"}
    # the EV rides the class-aware cap
    assert snap["enterprise_value"] == pytest.approx(453e9 + 70e9)


def test_snapshot_unit_guard_and_honest_gaps(monkeypatch):
    """A TRUE unit (KLBN11's shape: bdi 2 + spec UNT) carries NO market
    cap (the issuer-wide count would overstate it 3-5x — None, source
    "none") and no EV; the class prices still expose both classes' own
    trades. A price-less ticker answers the honest Nones — never a
    fabricated number."""
    from skills.cvm.calculations.snapshot import resolve_snapshot
    _patch_snapshot_deps(monkeypatch, is_unit=True,
                         on_close={"price": 20.0, "date": "2026-11-22"})
    snap = resolve_snapshot("KLBN11")
    assert snap["unit_ticker"] is True
    assert snap["market_cap"] is None
    assert snap["market_cap_source"] == "none"
    assert snap["enterprise_value"] is None
    # the classes' own trades still ride the block
    assert snap["class_prices"]["on"]["price"] == 20.0
    assert snap["class_prices"]["pn"]["price"] == 38.5

    # a price-less name: everything downstream degrades to None/""
    _patch_snapshot_deps(monkeypatch, price=None)
    gap = resolve_snapshot("ZZZZ4")
    assert gap["price"] is None
    assert gap["price_date"] is None
    assert gap["price_date_br"] == ""
    assert gap["market_cap"] is None
    assert gap["enterprise_value"] is None


def test_snapshot_ev_only_with_both_net_debt_sides(monkeypatch):
    """EV only exists when BOTH sides of the net-debt identity do (a
    missing caixa answers None — never a silent market_cap fallback)."""
    from skills.cvm.calculations.snapshot import resolve_snapshot
    _patch_snapshot_deps(monkeypatch, cash=None)
    snap = resolve_snapshot("PETR4")
    assert snap["market_cap"] == pytest.approx(38.5 * 13e9)
    assert snap["enterprise_value"] is None


# ══════════════════════════════════════════════════════════════════════════
# 2. THE CONSUMERS — the header, the identity card, the ratios mode
# ══════════════════════════════════════════════════════════════════════════

def test_company_header_and_identity_card_consume_the_snapshot(
        tmp_path, monkeypatch):
    """build_company_header reads the snapshot for price/date/shares/cap
    (the file's own cotahist close + market-cap blocks are retired), and
    the identity card renders the SESSION STAMP — "fechamento:
    dd/mm/aaaa" next to the price — from the snapshot's price_date."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    _patch_snapshot_deps(monkeypatch)
    from skills.cvm._shared_report.company_header import build_company_header
    header = build_company_header("PETR4")
    assert header["last_close"] == 38.5
    assert header["price_date"] == "2026-11-24"
    assert header["price_date_br"] == "24/11/2026"
    assert header["price_source"] == "b3_trades"
    assert header["total_shares"] == 13e9
    assert header["market_cap"] == pytest.approx(38.5 * 13e9)
    assert header["last_close_str"] == "38,50"
    assert header["class_prices"]["pn"]["date"] == "2026-11-24"

    # the identity card: the stamp next to the price
    from webui.templating import templates
    html = templates.get_template("partials/identity_card.html").render(
        header=header, t=lambda s, *a, **k: s)
    assert "R$ 38,50" in html
    assert "fechamento: 24/11/2026" in html
    # no date on the price → no stamp (never an invented session)
    html_nostamp = templates.get_template(
        "partials/identity_card.html").render(
        header={**header, "price_date_br": ""}, t=lambda s: s)
    assert "fechamento:" not in html_nostamp


def test_ratios_mode_reads_the_one_snapshot(monkeypatch):
    """The ratios mode's price/market-cap/EV block consumes the snapshot
    (its own _get_price + market-cap/EV lane are retired): the mode's
    answers EQUAL the resolver's block."""
    _patch_snapshot_deps(monkeypatch)
    from skills.cvm.valuation.modes.ratios import ratios
    out = ratios(company="PETR4")
    assert out["status"] == "ok"
    snap = out["snapshot"]
    r = out["ratios"]
    assert r["price"] == snap["price"] == 38.5
    assert r["price_date"] == snap["price_date"] == "2026-11-24"
    assert r["price_source"] == snap["price_source"] == "b3_trades"
    assert r["market_cap"] == snap["market_cap"]
    assert r["ev"] == snap["enterprise_value"]
    assert r["unit_ticker"] is False
    # the sources block keeps the price-status shape summary() reads
    assert out["sources"]["price"]["status"] == "ok"


def test_company_ratios_and_valuation_share_one_mode(monkeypatch):
    """[the roadmap's item 3] CompanyService.ratios and ValuationService
    ._ratios route through the SAME ratios mode — both paths answer the
    SAME dpa / P-L / price-date basis (the old raw compute_all_ratios
    bypass in CompanyService answered a different one)."""
    fake_ratios = {
        "dpa": 1.85, "p_l": 4.17, "price": 38.5,
        "price_date": "2026-11-24", "price_source": "b3_trades",
        "market_cap": 500.5e9, "ev": 570.5e9, "unit_ticker": False,
        "total_shares": 13e9, "dividend_yield": 0.048,
    }

    def _fake_mode(company=""):
        return {"status": "ok", "ticker": company, "ratios": fake_ratios}

    monkeypatch.setattr(
        "skills.cvm.valuation.modes.ratios.ratios", _fake_mode)

    from webui.services.company import CompanyService
    from webui.services.valuation import ValuationService
    via_company = CompanyService().ratios("PETR4")
    via_valuation = ValuationService()._ratios("PETR4")
    assert via_company["dpa"] == via_valuation["dpa"] == 1.85
    assert via_company["p_l"] == via_valuation["p_l"] == 4.17
    assert via_company["price_date"] == via_valuation["price_date"]
    assert via_company["market_cap"] == via_valuation["market_cap"]
    # an error inside the mode surfaces the PT-BR shape, not a traceback
    monkeypatch.setattr(
        "skills.cvm.valuation.modes.ratios.ratios",
        lambda company="": {"status": "error", "error": "ticker inválido"})
    err = CompanyService().ratios("PETR4")
    assert err == {"_error": "ticker inválido"}


def test_company_ratios_partial_path_shapes(monkeypatch):
    """[v2.2.1.16] the mode's inner partial/error paths surface the
    ValuationService._ratios shapes (a price-less ticker answers
    {"_error": Preço indisponível …} on BOTH paths)."""
    _patch_snapshot_deps(monkeypatch, price=None)
    from webui.services.company import CompanyService
    out = CompanyService().ratios("PETR4")
    assert "_error" in out
    assert "Preço indisponível" in out["_error"]


# ══════════════════════════════════════════════════════════════════════════
# 3. THE DPA UNIFICATION surface pin — the tab card × the engine
# ══════════════════════════════════════════════════════════════════════════

def _seed_b3_cash_and_stock(tmp_path, monkeypatch, cash_rows, stock_rows):
    """A tiny b3 dividends.db carrying BOTH cash_dividends and
    stock_dividends rows (the conftest kit seeds cash only; the split
    chain needs the stock table) — the catalog connect pointed at it."""
    p = tmp_path / "b3-dividends-full.db"
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE cash_dividends (
        ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
        last_date_prior TEXT, rate REAL, related_to TEXT,
        payment_date TEXT, remarks TEXT)""")
    conn.execute("""CREATE TABLE stock_dividends (
        ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
        last_date_prior TEXT, factor REAL, asset_issued TEXT,
        remarks TEXT)""")
    conn.executemany(
        "INSERT INTO cash_dividends (ticker, label, isin_code, approved_on, "
        "last_date_prior, rate, related_to, payment_date, remarks) "
        "VALUES (?,?,?,?,?,?,?,?,?)", cash_rows)
    conn.executemany(
        "INSERT INTO stock_dividends (ticker, label, isin_code, approved_on, "
        "last_date_prior, factor, asset_issued, remarks) "
        "VALUES (?,?,?,?,?,?,?,?)", stock_rows)
    conn.commit()
    conn.close()

    import data_sources.b3.dividends.catalog as b3cat

    def _connect(read_only=True):
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(b3cat, "connect", _connect)
    # the engine's own module-level caches must read the fresh rows
    from skills.cvm.calculations.engines import dividends as _div
    _div._events_memo.clear()
    _div._SPLIT_FACTOR_CACHE.clear()
    _div._NEXT_SESSION_CACHE.clear()
    return p


def test_tab_card_and_engine_answer_the_same_dpa(tmp_path, monkeypatch):
    """THE THREE-CONSUMER PIN (the roadmap's P1): the Proventos tab's 12M
    card and the dividends engine's dividends_at read the SAME events the
    SAME way — an income-only, data-com-anchored, split-adjusted 12M
    window. A split between the events and today deflates BOTH equally;
    the restituição stays out of both; the JCP counts at its gross rate in
    both."""
    from datetime import date as _d, timedelta
    today = _d.today()
    dc_e1 = (today - timedelta(days=200)).isoformat()
    dc_jcp = (today - timedelta(days=80)).isoformat()
    dc_rest = (today - timedelta(days=90)).isoformat()
    eff_split = (today - timedelta(days=100)).isoformat()
    _seed_b3_cash_and_stock(tmp_path, monkeypatch, [
        # E1: data com 200 days ago, rate 2.00 — the 2:1 split 100 days
        # ago deflates it to 1.00 (the split sits BETWEEN the event and
        # today, the current-share basis both reads wear)
        ("UNIF4", "DIVIDENDO", "BRUNIFACNPR6", dc_e1, dc_e1,
         2.00, "", dc_e1, ""),
        # the JCP (income, GROSS): post-split data com → no deflation
        ("UNIF4", "JRS CAP PROPRIO", "BRUNIFACNPR6", dc_jcp,
         dc_jcp, 0.40, "", dc_jcp, ""),
        # the restituição NEVER enters the income window (its own card
        # carries it)
        ("UNIF4", "REST CAP DIN", "BRUNIFACNPR6", dc_rest,
         dc_rest, 5.00, "", dc_rest, ""),
    ], [
        # the 2:1 desdobramento (percent form: factor 100) between the
        # dividend and today
        ("UNIF4", "DESDOBRAMENTO", "BRUNIFACNPR6", eff_split,
         eff_split, 100.0, "BRUNIFACNPR6", ""),
    ])

    from skills.cvm.calculations.engines.dividends import dividends_at
    engine_dpa = dividends_at("UNIF4", today.isoformat())
    assert engine_dpa == pytest.approx(1.00 + 0.40)   # 1.00 + 0.40 gross

    from webui.services.proventos import ProventosService
    svc = ProventosService()
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: ([], [])))
    res = svc.overview("UNIF4")
    by_label = {k["label"]: k for k in res["kpis"]}
    # the tab's own 12M card: the SAME number the engine answered (the
    # restituição rides its own card, out of the income read)
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 1,40"
    assert by_label["Restituição 12M (data-ex)"]["value"] == "R$ 5,00"


def test_tab_events_carry_the_model_fields(tmp_path, monkeypatch):
    """The Proventos tab's events ARE the canonical model: data_com /
    data_ex (the resolved next session) / pagamento separated, the JCP
    gross flag, the split-adjusted twin — the same field set the engine
    builds (the tab adds only its chips)."""
    # fresh session-resolution cache (the root is the default root here —
    # the (root, date) key would cross-serve across tests otherwise)
    from skills.cvm.calculations.engines import dividends as _div0
    _div0._NEXT_SESSION_CACHE.clear()
    _seed_b3_events(tmp_path, monkeypatch, [
        ("MDL11", "DIVIDENDO", "BRMDL11ACNPR6", "2026-01-05",
         "2026-01-10", 1.00, "", "2026-03-01", ""),
        ("MDL11", "JRS CAP PROPRIO", "BRMDL11ACNPR6", "2026-02-05",
         "2026-02-10", 0.30, "", "2026-03-05", ""),
    ])
    from data_sources.b3.cotahist.query_engine import next_session_on_or_after
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: ([], [])))
    events = svc._fetch_events("MDL11")
    by = {(e["type_key"], e["data_com"]): e for e in events}
    div = by[("div", "2026-01-10")]
    jcp = by[("jcp", "2026-02-10")]
    # the date trio on the surface payload
    assert div["data_com"] == "2026-01-10"
    assert div["pagamento"] == "2026-03-01"
    assert div["approved_on"] == "2026-01-05"
    assert div["jcp_gross"] is False
    assert jcp["jcp_gross"] is True
    assert jcp["rate"] == pytest.approx(0.30)
    assert jcp["rate_adj"] == pytest.approx(0.30)   # no split → no-op
    assert jcp["share_class"] == "pn"
    assert jcp["unit_composed"] is False
    assert jcp["source"] == "b3"
    # the data-ex IS the calendar's next session after the data com
    # (cotahist's own truth — the model resolves through it, never a
    # calendar guess)
    assert div["data_ex"] == next_session_on_or_after("2026-01-11")
    assert div["data_ex"] > div["data_com"]

    # the surface's own rows: the LAST PAID event (the JCP — pagamento
    # 2026-03-05, the latest cash that landed) rides the panel, and Data
    # com + the RESOLVED Data-ex read SEPARATE fields — the surface
    # renders the model's own values for THAT event.
    res = svc.overview("MDL11")
    resumo = next(s for s in res["sections"] if s["type"] == "two_column")
    last = resumo["left_rows"]
    labels = {row["label"]: row["value"] for row in last}
    assert labels["Data com"] == "10/02/2026"          # the JCP's data com
    assert labels["Data de pagamento"] == "05/03/2026"   # the JCP (last paid)
    assert labels["Data-ex"] == _fmt_br(jcp["data_ex"])
    # the JCP rate row labels its GROSS basis
    jcp_row = next(r for r in last
                   if r["label"] == "Valor por ação"
                   and r.get("tooltip"))
    assert "BRUTO" in jcp_row["tooltip"]


def _fmt_br(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"
