"""tests/skills/cvm/valuation/test_efficiency_chips.py — the Fundamentos
Eficiência builder's chips (pure builder tests — no DB, plain ratios dicts).

[WebUI v2.0.5] The user's ask: "Eficiência — all in Índices de Eficiência
table" — every row of the Índices de Eficiência table wears its own
ladder (skills/_colors/efficiency.py — each on its metric's own registry
note): Giro do Ativo the >1 blue closer · Giro de Estoques + Giro de
Contas a Receber the DSO reads · Giro do Ativo Fixo the >5 closer ·
CapEx/Receita the NEGATIVE sign convention (the metric's own).

Run:  python -m pytest tests/skills/cvm/valuation/test_efficiency_chips.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from skills.cvm.valuation.report.efficiency import (  # noqa: E402
    build_efficiency_growth_sections,
)


def _table(sections, title):
    return next(s for s in sections if s.get("title") == title)


def _cells(sections, title):
    rows = _table(sections, title)["rows"]
    return {(r[0]["text"] if isinstance(r[0], dict) else r[0]): r[1]
            for r in rows}


def test_efficiency_table_every_row_chips():
    """[WebUI v2.0.5] Every Índices de Eficiência row wears its ladder —
    the PETR4-ish values hand-checked against each metric's own note."""
    ratios = {"asset_turnover": 0.48, "inventory_turnover": 6.0,
              "receivables_turnover": 9.0, "fixed_asset_turnover": 1.6,
              "capex_revenue": -0.15}
    secs = build_efficiency_growth_sections(ratios)
    cells = _cells(secs, "Índices de Eficiência")
    # Giro do Ativo 0,48 → 0,3–0,5 creme Baixo (the note: >1 efficient ·
    # 0,5–1 moderate · <0,3 low)
    assert cells["Giro do Ativo"] == {
        "text": "0,48", "chip": {"bg": "#FCEFC7", "color": "#000",
                                 "range": "0,3 < X ≤ 0,5 — Baixo"}}
    # the closers (the blue tops each note prescribes)
    assert cells["Giro de Estoques"]["text"] == "6,00"
    assert cells["Giro de Estoques"]["chip"]["range"] == "4 < X ≤ 8 — Moderado"
    assert cells["Giro de Contas a Receber"]["chip"]["range"] == \
        "8 < X ≤ 12 — Rápido"
    assert cells["Giro do Ativo Fixo"]["chip"]["range"] == \
        "1 < X ≤ 3 — Moderado"
    # CapEx/Receita reads the NEGATIVE fraction (the metric's own sign
    # convention): -0,15 = 15% da receita reinvestida → sage Moderado
    assert cells["CapEx/Receita"] == {
        "text": "-15,00%", "chip": {"bg": "#CDE5CB", "color": "#000",
                                    "range": "-0,20 < X ≤ -0,05 — Moderado"}}


def test_efficiency_ladder_tops():
    """The blue closers: Giro do Ativo >1 · Estoques >15 · Contas >12 ·
    Ativo Fixo >5; the CapEx bands run through the note's reads."""
    ratios = {"asset_turnover": 1.4, "inventory_turnover": 18.0,
              "receivables_turnover": 14.0, "fixed_asset_turnover": 6.0,
              "capex_revenue": -0.02}
    cells = _cells(build_efficiency_growth_sections(ratios),
                  "Índices de Eficiência")
    assert cells["Giro do Ativo"]["chip"]["bg"] == "#C6DBF5"      # >1 blue
    assert cells["Giro de Estoques"]["chip"]["bg"] == "#C6DBF5"   # >15 blue
    assert cells["Giro de Contas a Receber"]["chip"]["bg"] == "#C6DBF5"
    assert cells["Giro do Ativo Fixo"]["chip"]["bg"] == "#C6DBF5"
    # capex -0,02 = 2% da receita → the blue Leve band (> -0,05)
    assert cells["CapEx/Receita"]["chip"]["range"] == "X > -0,05 — Leve"
    # the heavy tail (-0,45 = 45% da receita → pink Muito pesado)
    secs = build_efficiency_growth_sections({"capex_revenue": -0.45})
    capex = _cells(secs, "Índices de Eficiência")["CapEx/Receita"]
    assert capex["chip"] == {"bg": "#F2C7C9", "color": "#000",
                              "range": "X ≤ -0,40 — Muito pesado"}


def test_efficiency_table_degrades_without_values():
    """Missing values render the plain "—" string (no chip, no dict)."""
    cells = _cells(build_efficiency_growth_sections({}),
                  "Índices de Eficiência")
    assert cells["Giro do Ativo"] == "—"
    assert cells["CapEx/Receita"] == "—"
