"""tests/skills/cvm/valuation/test_growth_chips.py — the Crescimento
tables' margins-ladder chips (pure builder tests — no DB).

[WebUI v2.0.3] upload/Margem-bruta-liquida-ebit-ebitda.png's "also can
be applied to (crescimento > receita líquida-resultado bruto-lucro
líquido)" note: the Crescimento 3M/1Y/5Y tables' values wear the SAME
4-band margins ladder the margin rows wear (≤0 salmon · 0-10% creme ·
10-20% verde · >20% azul — values are FRACTIONS).

Run:  python -m pytest tests/skills/cvm/valuation/test_growth_chips.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from skills.cvm.valuation.report.efficiency import (  # noqa: E402
    build_efficiency_growth_sections,
)


def _growth_table(sections, title):
    return next(s for s in sections if s.get("title") == title)


def _cells(sections, title):
    return {r[0]["text"]: r[1] for r in _growth_table(sections, title)["rows"]}


def test_growth_tables_wear_the_margins_ladder():
    """The three horizons' Receita/Resultado Bruto/Lucro values chip
    with the margins ladder (fractions — 0.055 = 5,5%)."""
    ratios = {
        "revenue_growth_3m": 0.015, "revenue_growth_1y": 0.12,
        "revenue_growth_5y": 0.25,
        "gross_profit_growth_3m": -0.03, "gross_profit_growth_1y": 0.05,
        "gross_profit_growth_5y": 0.08,
        "net_income_growth_3m": 0.0, "net_income_growth_1y": 0.055,
        "net_income_growth_5y": 0.033,
    }
    secs = build_efficiency_growth_sections(ratios, None)
    t3m = _cells(secs, "Crescimento 3M")
    t1y = _cells(secs, "Crescimento 1Y")
    t5y = _cells(secs, "Crescimento 5Y")
    # the four bands, one per reading
    assert t3m["Receita Líquida"]["chip"]["bg"] == "#FCE8B2"   # 1,5% — Fina
    assert t3m["Receita Bruta"]["chip"]["bg"] == "#F4A7A3"    # −3% — Prejuízo
    assert t3m["Lucro Líquido"]["chip"]["bg"] == "#F4A7A3"    # 0,0 — Prejuízo
    assert t1y["Receita Líquida"]["chip"]["bg"] == "#CDE7C9"  # 12% — Saudável
    assert t5y["Receita Líquida"]["chip"]["bg"] == "#BFD4F2"  # 25% — Forte
    # the verdict rides the tooltip text (the same range label the
    # margins rows wear)
    assert t1y["Lucro Líquido"]["chip"]["range"] == "0 < X ≤ 0,10 — Fina"
    assert t5y["Receita Líquida"]["chip"]["range"] == "X > 0,20 — Forte"


def test_growth_tables_plain_when_no_value():
    """A missing growth value renders the plain "—" string (no chip)."""
    secs = build_efficiency_growth_sections({}, None)
    t3m = _cells(secs, "Crescimento 3M")
    assert t3m["Receita Líquida"] == "—"
    assert not isinstance(t3m["Receita Líquida"], dict)


def test_efficiency_table_wears_the_ladder_chips():
    """[WebUI v2.0.5] The Índices de Eficiência rows wear their own
    ladders (skills/_colors/efficiency.py — the user's round: "all in
    Índices de Eficiência table"), each on its metric's registry note.
    The labels read Portuguese since 2.0.4 (Giro do Ativo, CapEx/
    Receita, …)."""
    ratios = {"asset_turnover": 0.75, "capex_revenue": 0.06}
    secs = build_efficiency_growth_sections(ratios, None)
    eff = {r[0]["text"]: r[1] for r in
           next(s for s in secs if s.get("title") == "Índices de Eficiência")["rows"]}
    # Giro do Ativo 0,75 → the note's 0,5–1 moderate band (sage); the
    # 0,50 edge itself stays in the creme band (the half-open (lo, hi])
    assert eff["Giro do Ativo"] == {
        "text": "0,75", "chip": {"bg": "#CDE5CB", "color": "#000",
                                 "range": "0,5 < X ≤ 1 — Moderado"}}
    secs2 = build_efficiency_growth_sections({"asset_turnover": 0.5}, None)
    giro = {r[0]["text"]: r[1] for r in
            next(s for s in secs2 if s.get("title") == "Índices de Eficiência")["rows"]}
    assert giro["Giro do Ativo"]["chip"]["range"] == "0,3 < X ≤ 0,5 — Baixo"
    # a POSITIVE capex_revenue (net investment inflow) reads the blue
    # Leve band — the metric's negative-sign convention (> -0,05)
    assert eff["CapEx/Receita"]["text"] == "6,00%"
    assert eff["CapEx/Receita"]["chip"]["range"] == "X > -0,05 — Leve"
