"""tests/skills/cvm/valuation/test_liquidity_chips.py — the Fundamentos
Liquidez/Alavancagem builders' chips + labels (pure builder tests — no
DB, plain ratios dicts).

[WebUI v2.0.4] The round's two asks on the fundamentos page:
  - "also use portuguese in those" — Current/Quick/Cash Ratio →
    Liquidez Corrente/Seca/Imediata; the leverage grid + the detailed
    table + the working-capital row read Portuguese too;
  - "apply same color scheme to Quick Ratio" (upload/liquidez corrente-
    liquide imediata.png) — the 4-band liquidity ladder chips ALL THREE
    liquidity items; the leverage rows chip where a family exists
    (Dív. Líq./EBITDA — the DL/EBITDA sheet), the rest render plain.

Run:  python -m pytest tests/skills/cvm/valuation/test_liquidity_chips.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from skills.cvm.valuation.report.liquidity import (  # noqa: E402
    build_liquidity_leverage_sections,
)


def _grid_items(sections, title, cat_label):
    sec = next(s for s in sections if s.get("title") == title)
    cat = next(c for c in sec["categories"] if c["label"] == cat_label)
    return {i["label"]: i for i in cat["items"]}


def _table_rows(sections, title):
    return next(s for s in sections if s.get("title") == title)["rows"]


def test_liquidity_items_pt_labels_and_chips():
    """The Liquidez grid: PT-BR labels + the uploaded 4-band ladder on
    every item (Corrente 2.3 blue · Seca 1.6 sage · Imediata 0.4 pink)."""
    ratios = {"current_ratio": 2.3, "quick_ratio": 1.6, "cash_ratio": 0.4}
    secs = build_liquidity_leverage_sections(ratios)
    items = _grid_items(secs, "Liquidez", "Liquidez")
    assert set(items) == {"Liquidez Corrente", "Liquidez Seca",
                          "Liquidez Imediata"}   # the English labels are gone
    assert items["Liquidez Corrente"]["chip"] == {
        "bg": "#C6DBF5", "color": "#000", "range": "X > 2 — Confortável"}
    assert items["Liquidez Seca"]["chip"] == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "1,5 < X ≤ 2 — Saudável"}
    assert items["Liquidez Imediata"]["chip"] == {
        "bg": "#F2C7C9", "color": "#000", "range": "X ≤ 1 — Crítica"}


def test_liquidity_chips_degrade_without_value():
    items = _grid_items(build_liquidity_leverage_sections({}),
                        "Liquidez", "Liquidez")
    assert all("chip" not in i for i in items.values())


def test_leverage_items_pt_labels_and_family_chips():
    """The Alavancagem grid: PT-BR labels; the Dív. Líq./EBITDA row
    wears the DL/EBITDA ladder, the family-less rows stay plain."""
    ratios = {"debt_equity": 0.48, "net_debt_ebitda": 0.64,
              "financial_leverage": 2.23, "interest_coverage": 22.7,
              "cash_flow_to_debt": 0.602}
    secs = build_liquidity_leverage_sections(ratios)
    items = _grid_items(secs, "Alavancagem", "Alavancagem")
    assert set(items) == {"Dívida/PL", "Dív. Líq./EBITDA",
                          "Multiplicador de Alavancagem",
                          "Cobertura de Juros", "FCO/Dívida"}
    assert items["Dív. Líq./EBITDA"]["chip"] == {
        "bg": "#C6DBF5", "color": "#000",
        "range": "0 < X ≤ 1,5 — Baixa alavancagem"}
    for plain in ("Dívida/PL", "Multiplicador de Alavancagem",
                 "Cobertura de Juros", "FCO/Dívida"):
        assert "chip" not in items[plain], plain


def test_working_capital_and_detailed_tables_pt():
    """The Capital de Giro table + Alavancagem Detalhada read
    Portuguese; the detailed Dív. Líq. rows wear their chips."""
    ratios = {"working_capital": 1_000.0, "net_debt_ebit": 0.86,
              "net_debt_ebitda": 0.64, "gross_debt_equity": 0.48}
    secs = build_liquidity_leverage_sections(ratios)
    # the working-capital row + title
    wc = _table_rows(secs, "Capital de Giro (R$)")
    assert wc[0][0]["text"] == "Capital de Giro"
    assert wc[0][1] == "R$ 1.000,00"
    # the detailed table — PT labels + the DL/EBITDA family chips
    det = _table_rows(secs, "Alavancagem Detalhada")
    labels = [r[0]["text"] for r in det]
    assert labels == ["Dív. Líq./EBIT", "Dív. Líq./EBITDA",
                      "Dívida Bruta/PL"]
    assert det[0][1] == {"text": "0,86", "chip": {
        "bg": "#C6DBF5", "color": "#000",
        "range": "0 < X ≤ 1,5 — Baixa alavancagem"}}
    assert det[1][1]["chip"]["bg"] == "#C6DBF5"
    assert det[2][1] == "48,00%"    # no family — plain string
