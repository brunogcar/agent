"""tests/skills/cvm/valuation/test_overview.py — the Overview tab's
row chips (pure builder tests — no DB, plain ratios dicts).

[v1.28.9] The ROIC/ROE/ROA scheme chips (the ROE KPI card + the
Resultado (TTM) roe/roa/roic rows) and the DPA scheme chips — the
user's follow-up ask: the DPA (TTM) row of Métricas de Mercado, the
Per-share DPA row (same value, same page) and (in the webui service)
the Todas as métricas dpa row all wear the DPA.png ladder
(skills/_colors/dpa.py — the same hexes the proventos tables/charts
wear; nothing new invented).

Run:  python -m pytest tests/skills/cvm/valuation/test_overview.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from skills.cvm.valuation.report.overview import (  # noqa: E402
    build_overview_kpis,
    build_overview_sections,
)


_RATIO_CHIP_CASES = [
    # (key, value, expected chip bg — the DPA.png ladder)
    ("dpa", -0.5, "#E19696"),   # X <= 0 — the salmon red flag
    ("dpa", 0.10, "#FCEFC7"),   # 0 < X <= 0.15 — pale cream
    ("dpa", 2.50, "#4E86D8"),   # 2.0 < X <= 3.0 — medium blue
    ("dpa", 7.50, "#0A1EE8"),   # X > 7.0 — the vivid pure blue tail
]


def _section_rows(sections, title):
    sec = next(s for s in sections if s.get("left_title") == title
              or s.get("right_title") == title)
    if sec.get("left_title") == title:
        return sec["left_rows"]
    return sec["right_rows"]


def test_mercado_dpa_row_wears_the_dpa_chip():
    """The DPA (TTM) row of Métricas de Mercado carries the
    {bg, color, range} chip — the DPA.png ladder, not a new scheme.
    [WebUI 2.0.3] The P/L row now wears its pl-psr ladder chip too (the
    user's five new sheets) — the assertion moved from "no chip" to
    "the right chip"."""
    ratios = {"dpa": 2.5, "p_l": 10.0}
    rows = _section_rows(build_overview_sections(ratios),
                         "Métricas de Mercado")
    dpa = next(r for r in rows if r["label"] == "DPA (TTM)")
    assert dpa["chip"] == {"bg": "#4E86D8", "color": "#000",
                           "range": "2.0 < X ≤ 3.0 — Bom, alto"}
    # [WebUI 2.0.3] The P/L row wears the pl-psr hill (5-10 = the blue
    # top; p_l=10 lands exactly on the blue band's inclusive edge).
    pl = next(r for r in rows if r["label"] == "P/L")
    assert pl["chip"] == {"bg": "#B6CFF7", "color": "#000",
                          "range": "5 < X ≤ 10 — Faixa de valor"}
    # Rows outside every family stay plain (no chip key at all).
    mcap = next(r for r in rows if r["label"] == "Market Cap")
    assert "chip" not in mcap


def test_mercado_multiples_rows_wear_the_family_ladders():
    """[WebUI 2.0.3] The P/L · P/VPA · EV/EBITDA · PSR rows wear their
    multiples-family ladders (pl-psr · pvp · ebit_ebitda · pl-psr)."""
    ratios = {"p_l": 8.0, "p_vpa": 2.5, "ev_ebitda": 5.0, "psr": 3.0}
    rows = _section_rows(build_overview_sections(ratios),
                         "Métricas de Mercado")
    by_label = {r["label"]: r for r in rows}
    assert by_label["P/L"]["chip"]["bg"] == "#B6CFF7"        # 5-10 blue
    assert by_label["P/VPA"]["chip"]["bg"] == "#B6CFF5"       # 2-3 blue
    assert by_label["EV/EBITDA"]["chip"]["bg"] == "#C9D7F8"   # 4-6 blue
    assert by_label["PSR"]["chip"]["bg"] == "#C6E0B4"         # 1-5 sage


def test_overview_kpi_cards_wear_the_family_ladders():
    """[WebUI 2.0.3] The P/L · P/VPA · EV/EBITDA KPI cards chip like
    their rows (the ROE card keeps the profitability ladder).
    [WebUI 2.0.4] The Dividend Yield KPI card wears the yield ladder
    chip too — the user's report: "Dividend Yield KPI doesnt have its
    color scheme applied" (the Mercado row already did)."""
    ratios = {"p_l": 8.0, "p_vpa": 2.5, "ev_ebitda": 5.0, "roe": 0.18,
              "dividend_yield": 0.0264}
    kpis = {k["label"]: k for k in build_overview_kpis(ratios)}
    assert kpis["P/L"]["chip"]["bg"] == "#B6CFF7"
    assert kpis["P/VPA"]["chip"]["bg"] == "#B6CFF5"
    assert kpis["EV/EBITDA"]["chip"]["bg"] == "#C9D7F8"
    assert kpis["ROE"]["chip"]["bg"]  # the v1.28.9 profitability chip
    # [WebUI 2.0.4] the DY card — the yield ladder (reads the fraction)
    assert kpis["Dividend Yield"]["chip"] == {
        "bg": "#FFF2CC", "color": "#000",
        "range": "0,02 < X ≤ 0,03 — Baixo"}
    assert "chip" not in kpis["Market Cap"]


def test_overview_kpi_dy_card_degrades_without_value():
    """[WebUI 2.0.4] No yield — no chip on the Dividend Yield card."""
    kpis = {k["label"]: k for k in build_overview_kpis({})}
    assert "chip" not in kpis["Dividend Yield"]


def test_pershare_lpa_vpa_rows_wear_their_ladders():
    """[WebUI 2.0.3] The Per-share LPA row (lpa.png ladder) and the VPA
    row (the vpa family sheet — kept as the user drew it).
    [WebUI 2.0.4] The RPA row wears the new RPA ladder — the user's
    ask ("create similar color scheme to RPA" — the LPA.png shape
    scaled to receita-por-ação magnitudes)."""
    ratios = {"lpa": 13.4, "vpa": 3.5, "rps": 63.10}
    rows = _section_rows(build_overview_sections(ratios),
                         "Valores por Ação")
    by_label = {r["label"]: r for r in rows}
    assert by_label["LPA"]["chip"] == {
        "bg": "#C9DAF8", "color": "#000",
        "range": "X > 2,00 — Excelente"}
    assert by_label["VPA"]["chip"]["bg"] == "#C6E2B5"  # 2-4 sage
    assert by_label["RPA"]["chip"] == {
        "bg": "#C9DAF8", "color": "#000",
        "range": "X > 60 — Excelente"}   # the RPA ladder's blue closer


def test_mercado_dpa_row_degrades_without_value():
    ratios = {"dpa": None}
    rows = _section_rows(build_overview_sections(ratios),
                         "Métricas de Mercado")
    dpa = next(r for r in rows if r["label"] == "DPA (TTM)")
    assert "chip" not in dpa


def test_pershare_dpa_row_wears_the_same_chip():
    """The Per-share DPA row — the same value on the same page — wears
    the same chip (consistency with the Métricas de Mercado row)."""
    ratios = {"dpa": 2.5}
    rows = _section_rows(build_overview_sections(ratios),
                         "Valores por Ação")
    dpa = next(r for r in rows if r["label"] == "DPA")
    assert dpa["chip"]["bg"] == "#4E86D8"


def test_dpa_chip_ladder_ends():
    for key, value, bg in _RATIO_CHIP_CASES:
        ratios = {key: value}
        rows = _section_rows(build_overview_sections(ratios),
                             "Métricas de Mercado")
        dpa = next(r for r in rows if r["label"] == "DPA (TTM)")
        assert dpa["chip"]["bg"] == bg, (key, value)


def test_resultado_roe_rows_still_chip():
    """The v1.28.9 ROIC/ROE/ROA chips stay (the profitability scheme)
    beside the new DPA chip — both schemes, one page, no regressions."""
    ratios = {"roe": 0.18, "roa": 0.08, "roic": 0.11, "dpa": 2.5}
    rows = _section_rows(build_overview_sections(ratios),
                         "Resultado (TTM)")
    roe = next(r for r in rows if r["label"] == "ROE")
    assert roe["chip"]["bg"]  # the profitability ladder
    roe_kpis = [k for k in build_overview_kpis(ratios)
                if k["label"] == "ROE"]
    assert roe_kpis and roe_kpis[0]["chip"]["bg"]


def test_all_metrics_dpa_row_wears_the_dpa_chip():
    """The webui service's Todas as métricas dpa row chips via the
    same ladder (the _dpa_chip_for classmethod — testable without the
    engine stack)."""
    from webui.services.valuation import ValuationService
    chip = ValuationService._dpa_chip_for("dpa", 2.5)
    assert chip == {"bg": "#4E86D8", "color": "#000",
                    "range": "2.0 < X ≤ 3.0 — Bom, alto"}
    # Only the dpa key chips; a None value never does.
    assert ValuationService._dpa_chip_for("lpa", 2.5) is None
    assert ValuationService._dpa_chip_for("dpa", None) is None
    # The ROIC/ROE/ROA chips still resolve through their own helper.
    assert ValuationService._prof_chip_for("roe", 0.18)["bg"]


def test_all_metrics_multiples_chip_router():
    """[WebUI 2.0.3] The Todas as métricas rows chip through the
    multiples-family + growth/CAGR router (ValuationService.
    _multiples_chip_for — testable without the engine stack).
    [WebUI 2.0.4] The router grew p_fco · p_fcf · p_cg · cgpa · rps ·
    rbpa · net_debt_ebit; the Liquidez keys route through the service's
    own liquidity branch instead."""
    from webui.services.valuation import ValuationService as V
    # the five families route
    assert V._multiples_chip_for("p_l", 8.0)["bg"] == "#B6CFF7"
    assert V._multiples_chip_for("psr", 3.0)["bg"] == "#C6E0B4"
    assert V._multiples_chip_for("p_vpa", 2.5)["bg"] == "#B6CFF5"
    assert V._multiples_chip_for("p_ev", 0.9)["bg"] == "#FCE8B2"
    assert V._multiples_chip_for("p_ebit", 5.0)["bg"] == "#C9D7F8"
    assert V._multiples_chip_for("ev_ebitda", 6.3)["bg"] == "#C6E2B5"
    assert V._multiples_chip_for("dl_ebit", 0.86)["bg"] == "#C6DBF5"
    assert V._multiples_chip_for("divida_liquida_ebitda", 0.64)["bg"] == "#C6DBF5"
    assert V._multiples_chip_for("lpa", 13.4)["bg"] == "#C9DAF8"
    assert V._multiples_chip_for("vpa", 3.5)["bg"] == "#C6E2B5"
    # apa/ppa/dbpa carry the P/Ativos / P/Passivos / P/DB multiples
    assert V._multiples_chip_for("apa", 0.87)["bg"] == "#FCE8B2"
    assert V._multiples_chip_for("ppa", 1.57)["bg"] == "#C6E3B5"
    assert V._multiples_chip_for("dbpa", 4.03)["bg"] == "#FCE8B2"
    # the growth/CAGR keys route to the margins ladder
    assert V._multiples_chip_for("revenue_cagr_5y", 0.0557)["bg"] == "#FCE8B2"
    assert V._multiples_chip_for("net_income_growth_1y", 0.25)["bg"] == "#BFD4F2"
    # [WebUI 2.0.4] the completion round's router keys
    assert V._multiples_chip_for("p_fco", 6.7)["bg"] == "#B6CFF7"
    assert V._multiples_chip_for("p_fcf", 12.4)["bg"] == "#B6CFF7"
    assert V._multiples_chip_for("p_cg", 7.0)["bg"] == "#B6CFF7"
    assert V._multiples_chip_for("cgpa", 7.0)["bg"] == "#B6CFF7"
    assert V._multiples_chip_for("rps", 63.1)["bg"] == "#C9DAF8"
    assert V._multiples_chip_for("rbpa", 4.62)["bg"] == "#C6E0B4"
    assert V._multiples_chip_for("net_debt_ebit", 0.86)["bg"] == "#C6DBF5"
    # [WebUI 2.0.4] the Liquidez keys route through the liquidity branch
    assert V._liq_chip_for("current_ratio", 1.0)["bg"] == "#F2C7C9"
    assert V._liq_chip_for("quick_ratio", 1.8)["bg"] == "#CDE5CB"
    assert V._liq_chip_for("cash_ratio", 0.12)["bg"] == "#F2C7C9"
    # [WebUI v2.0.5] the EV subtab's two joined the router + the new
    # leverage/efficiency families ride their own chain method
    assert V._multiples_chip_for("ev_sales", 2.0)["bg"] == "#B6CFF5"
    assert V._multiples_chip_for("ev_fcf", 12.0)["bg"] == "#B6CFF7"
    assert V._family_chip_for("debt_equity", 0.48)["bg"] == "#C6DBF5"
    assert V._family_chip_for("cash_flow_to_debt", 0.602)["bg"] == "#C6DBF5"
    assert V._family_chip_for("interest_coverage", 22.7)["bg"] == "#C6DBF5"
    assert V._family_chip_for("asset_turnover", 0.48)["bg"] == "#FCEFC7"
    assert V._family_chip_for("capex_revenue", -0.15)["bg"] == "#CDE5CB"
    # outside every family — None (no chip)
    for key in ("debt_equity", "roe", "dpa",
                "price", "market_cap"):
        assert V._multiples_chip_for(key, 5.0) is None, key
    assert V._multiples_chip_for("p_l", None) is None
