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
    {bg, color, range} chip — the DPA.png ladder, not a new scheme."""
    ratios = {"dpa": 2.5, "p_l": 10.0}
    rows = _section_rows(build_overview_sections(ratios),
                         "Métricas de Mercado")
    dpa = next(r for r in rows if r["label"] == "DPA (TTM)")
    assert dpa["chip"] == {"bg": "#4E86D8", "color": "#000",
                           "range": "2.0 < X ≤ 3.0 — Bom, alto"}
    # Every other row stays plain (no chip key at all).
    pl = next(r for r in rows if r["label"] == "P/L")
    assert "chip" not in pl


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
