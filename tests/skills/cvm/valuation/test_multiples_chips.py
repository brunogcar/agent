"""tests/skills/cvm/valuation/test_multiples_chips.py — the Multiples
tab's family chips (pure builder tests — no DB, plain ratios dicts).

[WebUI v2.0.3] The five uploaded sheets (skills/_colors/multiples.py)
on the multiples tables: the Preço table's P/L · P/VPA · PSR values,
the EBIT table's P/EBIT · EV/EBIT · DL/EBIT values, the EBITDA table's
P/EBITDA · EV/EBITDA · DL/EBITDA values, the EV table's P/EV value,
and the Per-share table's LPA · VPA · DPA values + the Preço/Valor
column (LPA→P/L, VPA→P/VPA, RPA→PSR). Keys outside the families
(P/FCO, P/FCF, EV/Sales, EV/FCF, RBPA…) render plain strings — no chip.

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
    """P/L · P/VPA · PSR wear their hills; P/FCO · P/FCF stay plain."""
    ratios = {"p_l": 8.0, "p_vpa": 2.5, "psr": 3.0,
              "p_fco": 4.0, "p_fcf": 6.0}
    secs = build_multiples_sections(ratios)
    assert _row(secs, "Múltiplos de Preço", "P/L")[1]["chip"]["bg"] == "#B6CFF7"
    assert _row(secs, "Múltiplos de Preço", "P/VPA")[1]["chip"]["bg"] == "#B6CFF5"
    assert _row(secs, "Múltiplos de Preço", "PSR")[1]["chip"]["bg"] == "#C6E0B4"
    # outside the families — plain strings, no {text, chip} shape
    assert _row(secs, "Múltiplos de Preço", "P/FCO")[1] == "4,00"
    assert not isinstance(_row(secs, "Múltiplos de Preço", "P/FCF")[1], dict)


def test_ebit_ebitda_ev_tables_family_chips():
    """P/EBIT · EV/EBIT (the 4-6 hill) + DL/EBIT (the 0-1,5 blue) on the
    EBIT table; P/EBITDA · EV/EBITDA · DL/EBITDA on the EBITDA table;
    P/EV (the 2-3 hill) on the EV table — EV/Sales · EV/FCF stay plain."""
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
    assert not isinstance(_row(secs, "Múltiplos EV (Enterprise Value)",
                                "EV/Sales")[1], dict)


def test_per_share_table_family_chips():
    """The Valor (R$) cell: LPA the lpa.png ladder · VPA the vpa family
    · DPA the DPA ladder. The Preço/Valor column: LPA→P/L · VPA→P/VPA ·
    RPA→PSR (the ratio_key lookups carry exactly those keys)."""
    ratios = {"lpa": 13.4, "vpa": 3.5, "dpa": 2.5, "rps": 21.0,
              "p_l": 8.0, "p_vpa": 2.5, "psr": 1.8, "price": 38.0}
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
    # the Preço/Valor column (the family multiples)
    assert lpa[2]["chip"]["bg"] == "#B6CFF7"       # P/L 8.0 → 5-10 blue
    assert vpa[2]["chip"]["bg"] == "#B6CFF5"       # P/VPA 2.5 → 2-3 blue
    assert rpa[2]["chip"]["bg"] == "#C6E0B4"       # PSR 1.8 → 1-5 sage


def test_per_share_table_degrades_without_values():
    """Missing values render the plain "—" string (no chip, no dict)."""
    secs = build_per_share_sections({"price": 10.0})
    rbpa = _row(secs, "Per-share Values (R$)", "RBPA")
    assert rbpa[1] == "—"


def test_negative_pl_opens_the_salmon_band():
    """A negative P/L is a loss — the salmon opener, never a bargain."""
    secs = build_multiples_sections({"p_l": -3.0})
    cell = _row(secs, "Múltiplos de Preço", "P/L")[1]
    assert cell["chip"] == {"bg": "#E69999", "color": "#000",
                            "range": "X ≤ 0 — Prejuízo"}
