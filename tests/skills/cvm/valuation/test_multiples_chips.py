"""tests/skills/cvm/valuation/test_multiples_chips.py — the Multiples
tab's family chips (pure builder tests — no DB, plain ratios dicts).

[WebUI v2.0.3] The five uploaded sheets (skills/_colors/multiples.py)
on the multiples tables: the Preço table's P/L · P/VPA · PSR values,
the EBIT table's P/EBIT · EV/EBIT · DL/EBIT values, the EBITDA table's
P/EBITDA · EV/EBITDA · DL/EBITDA values, the EV table's P/EV value,
and the Per-share table's LPA · VPA · DPA values + the Preço/Valor
column (LPA→P/L, VPA→P/VPA, RPA→PSR).
[WebUI v2.0.4] P/FCO · P/FCF · P/Capital de Giro · RPA gained their
ladders + the ratio-key rows read straight (Valor (R$) the TRUE
per-share, Preço/Valor the multiple).
[WebUI v2.0.5] The EV table's EV/Sales · EV/FCF gained their designed
hills (1–3 and 10–20 blue tops) + the Per-share table's Valor (R$)
cells gained the per-share ladders (RBPA · CGPA [the p_capital_giro.
png hill verbatim] · DBPA · APA · PPA — skills/_colors/pershare.py).

Run:  python -m pytest tests/skills/cvm/valuation/test_multiples_chips.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from skills.cvm.valuation.report.multiples import (  # noqa: E402
    build_multiples_sections,
    build_per_share_sections,
)


def _table(sections, title):
    return next(s for s in sections if s.get("title") == title)


def _row(sections, title, label):
    """(metric, value_cell, third_cell) of the row — the value cell may
    be a plain string (no chip) or a {text, chip} dict."""
    rows = _table(sections, title)["rows"]
    return next(r for r in rows if (r[0].get("text") if isinstance(r[0], dict)
                                    else r[0]) == label)


def test_price_table_family_chips():
    """P/L · P/VPA · PSR wear their hills; [v2.0.4] P/FCO · P/FCF wear
    their designed hills (the 6–10 and 10–20 blue tops)."""
    ratios = {"p_l": 8.0, "p_vpa": 2.5, "psr": 3.0,
              "p_fco": 4.0, "p_fcf": 6.0}
    secs = build_multiples_sections(ratios)
    assert _row(secs, "Múltiplos de Preço", "P/L")[1]["chip"]["bg"] == "#B6CFF7"
    assert _row(secs, "Múltiplos de Preço", "P/VPA")[1]["chip"]["bg"] == "#B6CFF5"
    assert _row(secs, "Múltiplos de Preço", "PSR")[1]["chip"]["bg"] == "#C6E0B4"
    # [WebUI 2.0.4] the designed hills — the metric's own corridors
    assert _row(secs, "Múltiplos de Preço", "P/FCO")[1] == {
        "text": "4,00", "chip": {"bg": "#C6E0B4", "color": "#000",
                                  "range": "1 < X ≤ 6 — Barato"}}
    assert _row(secs, "Múltiplos de Preço", "P/FCF")[1]["chip"]["bg"] == "#C6E0B4"
    # the corridors read at their own tops
    secs2 = build_multiples_sections({"p_fco": 8.0, "p_fcf": 15.0})
    assert _row(secs2, "Múltiplos de Preço", "P/FCO")[1]["chip"]["bg"] == "#B6CFF7"
    assert _row(secs2, "Múltiplos de Preço", "P/FCF")[1]["chip"]["bg"] == "#B6CFF7"


def test_ebit_ebitda_ev_tables_family_chips():
    """P/EBIT · EV/EBIT (the 4-6 hill) + DL/EBIT (the 0-1,5 blue) on the
    EBIT table; P/EBITDA · EV/EBITDA · DL/EBITDA on the EBITDA table;
    P/EV (the 2-3 hill) + [v2.0.5] EV/Sales (the 1-3 hill) + EV/FCF
    (the 10-20 hill) on the EV table."""
    ratios = {"p_ebit": 5.0, "ev_ebit": 6.0, "dl_ebit": 0.9,
              "p_ebitda": 5.5, "ev_ebitda": 4.5, "net_debt_ebitda": 0.6,
              "p_ev": 2.2, "ev_sales": 1.5, "ev_fcf": 12.0,
              "market_cap": 10_000.0, "ebit": 2_000.0, "ebitda": 2_200.0,
              "ev": 4_500.0}
    secs = build_multiples_sections(ratios)
    assert _row(secs, "Múltiplos EBIT", "P/EBIT")[1]["chip"]["bg"] == "#C9D7F8"
    assert _row(secs, "Múltiplos EBIT", "EV/EBIT")[1]["chip"]["bg"] == "#C9D7F8"
    assert _row(secs, "Múltiplos EBIT", "DL/EBIT")[1]["chip"]["bg"] == "#C6DBF5"
    assert _row(secs, "Múltiplos EBITDA", "P/EBITDA")[1]["chip"]["bg"] == "#C9D7F8"
    assert _row(secs, "Múltiplos EBITDA", "EV/EBITDA")[1]["chip"]["bg"] == "#C9D7F8"
    assert _row(secs, "Múltiplos EBITDA", "DL/EBITDA")[1]["chip"]["bg"] == "#C6DBF5"
    assert _row(secs, "Múltiplos EV (Enterprise Value)", "P/EV")[1]["chip"]["bg"] == "#B6CFF5"
    # [WebUI v2.0.5] the designed hills — EV/Sales tops at 1-3 (the
    # metric's own "cheap if < 1" note), EV/FCF at 10-20 (the P/FCF
    # shape with the note's > 25 tail)
    assert _row(secs, "Múltiplos EV (Enterprise Value)", "EV/Sales")[1] == {
        "text": "1,50", "chip": {"bg": "#B6CFF5", "color": "#000",
                                  "range": "1 < X ≤ 3 — Faixa de valor"}}
    assert _row(secs, "Múltiplos EV (Enterprise Value)", "EV/FCF")[1]["chip"]["bg"] == "#B6CFF7"
    # the tails read their own bands too (EV/Sales 6 → 5-8 creme Caro;
    # EV/FCF 28 → 25-35 creme Caro)
    secs2 = build_multiples_sections({"ev_sales": 6.0, "ev_fcf": 28.0})
    assert _row(secs2, "Múltiplos EV (Enterprise Value)", "EV/Sales")[1]["chip"]["bg"] == "#FCE8B2"
    assert _row(secs2, "Múltiplos EV (Enterprise Value)", "EV/FCF")[1]["chip"]["bg"] == "#FCE8B2"


def test_per_share_table_family_chips():
    """The Valor (R$) cell: LPA the lpa.png ladder · VPA the vpa family
    · DPA the DPA ladder · [v2.0.4] RPA the new RPA ladder. The
    Preço/Valor column: LPA→P/L · VPA→P/VPA · RPA→PSR · [v2.0.4] DPA→the
    Dividend Yield with the yield chip."""
    ratios = {"lpa": 13.4, "vpa": 3.5, "dpa": 2.5, "rps": 21.0,
              "p_l": 8.0, "p_vpa": 2.5, "psr": 1.8, "price": 38.0,
              "dividend_yield": 0.0658}  # 38.0 / 2.5 ≈ 6.58%
    secs = build_per_share_sections(ratios)
    lpa = _row(secs, "Per-share Values (R$)", "LPA")
    vpa = _row(secs, "Per-share Values (R$)", "VPA")
    dpa = _row(secs, "Per-share Values (R$)", "DPA")
    rpa = _row(secs, "Per-share Values (R$)", "RPA")
    # the Valor (R$) cells
    assert lpa[1]["chip"] == {"bg": "#C9DAF8", "color": "#000",
                              "range": "X > 2,00 — Excelente"}
    assert vpa[1]["chip"]["bg"] == "#C6E2B5"       # 2-4 sage (the vpa family)
    assert dpa[1]["chip"]["bg"] == "#4E86D8"      # the DPA ladder
    assert rpa[1]["chip"]["bg"] == "#FCEFC7"       # 15-30 creme (the RPA ladder)
    # the Preço/Valor column (the family multiples)
    assert lpa[2]["chip"]["bg"] == "#B6CFF7"       # P/L 8.0 → 5-10 blue
    assert vpa[2]["chip"]["bg"] == "#B6CFF5"       # P/VPA 2.5 → 2-3 blue
    assert rpa[2]["chip"]["bg"] == "#C6E0B4"       # PSR 1.8 → 1-5 sage
    # [WebUI 2.0.4] the DPA row's Preço/Valor = the DIVIDEND YIELD (%) —
    # not the 15,2-style cover multiple — wearing the yield ladder
    assert dpa[2]["text"] == "6,58%"
    assert dpa[2]["chip"]["bg"] == "#D9EAD3"       # the yield ladder's green


def test_per_share_table_ratio_key_rows_read_straight():
    """[WebUI 2.0.4] The rbpa · cgpa · dbpa · apa · ppa rows: the ratios
    mode fills those keys with the P/ MULTIPLE, so Valor (R$) shows the
    TRUE per-share (price / the multiple) and Preço/Valor shows the
    multiple with its chip — the old table showed the two swapped.
    [WebUI 2.0.5] The Valor (R$) cells wear the per-share ladders
    (skills/_colors/pershare.py — CGPA the p_capital_giro.png hill)."""
    ratios = {"price": 113.03,
              "rbpa": 4.62,   # P/RB — real RBPA = 113.03/4.62 ≈ 24,46
              "cgpa": 7.5,    # P/CG — real CGPA ≈ 15,07
              "dbpa": 4.03,   # P/DB — real DBPA ≈ 28,04
              "apa": 0.87,    # P/Ativo — real APA ≈ 129,92
              "ppa": 1.57}    # P/Passivo — real PPA ≈ 71,99
    secs = build_per_share_sections(ratios)
    t = _table(secs, "Per-share Values (R$)")
    cells = {(r[0]["text"] if isinstance(r[0], dict) else r[0]): r
             for r in t["rows"]}
    # the Valor (R$) column = the TRUE per-share values, chipped by the
    # per-share ladders (PETR4's own post-split magnitudes: RBPA 24,46
    # sage Bom · CGPA 15,07 sage Razoável · DBPA 28,04 creme Atenção ·
    # APA 129,92 blue Excelente · PPA 71,99 pink Alto)
    assert cells["RBPA"][1] == {"text": "R$ 24,47", "chip": {
        "bg": "#C6E0B4", "color": "#000",
        "range": "15 < X ≤ 30 — Bom"}}
    assert cells["CGPA"][1]["chip"] == {
        "bg": "#C6E0B4", "color": "#000",
        "range": "10 < X ≤ 20 — Razoável"}
    assert cells["DBPA"][1]["chip"]["bg"] == "#FCEFC7"  # 20-35 creme
    assert cells["APA"][1]["chip"]["bg"] == "#C9DAF8"   # >80 blue
    assert cells["PPA"][1]["chip"]["bg"] == "#F2C7C9"   # >45 pink
    # the Preço/Valor column = the P/ multiples, chipped per family
    assert cells["RBPA"][2] == {"text": "4,62", "chip": {
        "bg": "#C6E0B4", "color": "#000", "range": "1 < X ≤ 5 — Barato"}}
    assert cells["CGPA"][2]["chip"]["bg"] == "#B6CFF7"   # the p_cg 5-10 hill
    assert cells["DBPA"][2]["chip"]["bg"] == "#FCE8B2"   # 4-6 creme (pvp)
    assert cells["APA"][2]["chip"]["bg"] == "#FCE8B2"    # 0-1 creme (pvp)
    assert cells["PPA"][2]["chip"]["bg"] == "#C6E3B5"    # 1-2 sage (pvp)


def test_per_share_table_degrades_without_values():
    """Missing values render the plain "—" string (no chip, no dict)."""
    secs = build_per_share_sections({"price": 10.0})
    rbpa = _row(secs, "Per-share Values (R$)", "RBPA")
    assert rbpa[1] == "—"
    # [WebUI v2.0.5] a derivable RBPA chips; an underivable CGPA
    # stays the plain dash (None never reaches the pershare router)
    ratios = {"price": 113.03, "rbpa": 4.62}
    secs = build_per_share_sections(ratios)
    rbpa2 = _row(secs, "Per-share Values (R$)", "RBPA")
    assert rbpa2[1]["chip"]["bg"] == "#C6E0B4"   # 24,47 → sage Bom
    cgpa = _row(secs, "Per-share Values (R$)", "CGPA")
    assert cgpa[1] == "—"
    # [WebUI 2.0.4] the DPA row without a yield falls back to the old
    # cover multiple (price/DPA), plain — no yield, no chip
    ratios = {"price": 10.0, "dpa": 2.0}
    secs = build_per_share_sections(ratios)
    dpa = _row(secs, "Per-share Values (R$)", "DPA")
    assert dpa[2] == "5,00"


def test_negative_pl_opens_the_salmon_band():
    """A negative P/L is a loss — the salmon opener, never a bargain."""
    secs = build_multiples_sections({"p_l": -3.0})
    cell = _row(secs, "Múltiplos de Preço", "P/L")[1]
    assert cell["chip"] == {"bg": "#E69999", "color": "#000",
                            "range": "X ≤ 0 — Prejuízo"}
