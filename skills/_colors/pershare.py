"""skills/_colors/pershare.py -- Per-share R$ color schemes.

[WebUI v2.0.5] The Per-share Values (R$) table's round — the user's ask:
"create color scheme to valor column to RBPA, CGPA, DBPA, APA, PPA"
(the Valor (R$) column of the Múltiplos → Preço subtab's Per-share table).

CRITICAL KEY NOTE (the v2.0.4 swap-fix backstory): in the ratios mode
the keys rbpa · cgpa · dbpa · apa · ppa carry the P/ MULTIPLE
(market_cap / the total), NOT the per-share R$ value — the multiples key
router (skills/_colors/multiples.py) chips those multiple readings. The
TRUE per-share R$ values (price / the multiple, or total / shares) live
only in the Per-share table's Valor (R$) cells — THESE ladders chip
those. This module's router (pershare_chip) is therefore called
EXPLICITLY by the table builder with the per-share value, never through
the key router that reads ratios_dict.

The ladders:

  - CGPA: upload/p_capital_giro.png VERBATIM — the user's reference for
    this row ("CGPA - upload/p_capital_giro.png"). The same 7-band hill
    the P/CG multiple wears (bands + colors kept as drawn); only the
    labels read the per-share stock-value form (the price-flavored
    "Barato/Caro" of the multiple ladder became "Baixo/Alto" — the
    sheet's ranges and colors are untouched).

  - RBPA, DBPA, APA, PPA: designed (the user's standing "you know how i
    did lots of color schemes, so you have idea" grant), each on the
    shape its metric's own note prescribes:
      - RBPA — the RPA/LPA monotonic-up shape (resultado bruto per
        share), scaled to resultado-bruto magnitudes (5/15/30).
      - DBPA — monotonic DOWN (more gross debt per share = worse), the
        DL/EBITDA ladder's blue-opener shape.
      - APA — monotonic up (RPA's shape one octave up — assets per
        share run higher than revenue per share for asset-heavy B3
        names).
      - PPA — monotonic down (DBPA's shape one octave up — total
        liabilities per share run higher than gross debt per share).

FAIRNESS CHECK (assessed at delivery, the standing VPA/RPA caveat): all
five are ABSOLUTE R$-per-share figures — share count drives the number
as much as quality (a 5-for-1 split doubles every value here without
changing the company). The bands read the post-split B3 magnitudes the
user's own sheets were drawn on (PETR4's RBPA 24,46 · DBPA 28,04 · APA
129,92 · PPA 71,99 all land sensible bands); sector relatives still beat
any absolute band — the chip says WHERE the value sits, not the whole
story.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are the TRUE per-share R$ (24.46, 28.04 — no
scaling).

Functions (mirror liquidity.py / margins.py):
  - *_range_color(value)    -> {"bg", "color", "range"}
  - *_range_label(value)     -> "X ≤ 0 — Giro negativo" / …
  - *_distribution(values)   -> [{"range", "count", "color", "text_color"}, …]
  - pershare_chip(key, value) -> chip dict | None (NaN-safe router for
    the rbpa/cgpa/dbpa/apa/ppa keys — called with the PER-SHARE value)
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGE_T = list[tuple[Optional[float], Optional[float], str, str, str]]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def _range_color(ranges: _RANGE_T, value: float | None) -> dict:
    """First matching band of ``ranges`` for ``value``
    ({"bg": "", "color": "", "range": "-"} on None/unparseable)."""
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}
    for lo, hi, bg, color, label in ranges:
        if _matches(v, lo, hi):
            return {"bg": bg, "color": color, "range": label}
    return {"bg": "", "color": "", "range": "-"}


def _range_label(ranges: _RANGE_T, value: float | None) -> str:
    return _range_color(ranges, value)["range"]


def _distribution(ranges: _RANGE_T, values: list[float | None]) -> list[dict]:
    """Distribution across ``ranges`` (every band listed, count=0 kept)."""
    buckets: list[dict] = [
        {"range": label, "count": 0, "color": bg, "text_color": color}
        for (_, _, bg, color, label) in ranges
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, (lo, hi, _bg, _color, _label) in enumerate(ranges):
            if _matches(v, lo, hi):
                buckets[i]["count"] += 1
                break
    return buckets


# ── RBPA — Resultado Bruto por Ação (designed: the RPA shape, bruto scale) ──
# The monotonic-up shape the RPA ladder wears (red → pink → creme → sage →
# blue), scaled to resultado-bruto-per-share magnitudes: PETR4's 24,46
# lands the sage "Bom" band the same way its 63,10 RPA landed it.
_RBPA_PS_RANGES: _RANGE_T = [
    (None,  0.0,   "#E57373", "#000", "X \u2264 0 \u2014 Sem resultado bruto"),
    (0.0,   5.0,   "#F4C7C3", "#000", "0 < X \u2264 5 \u2014 Muito baixo"),
    (5.0,   15.0,  "#FCEFC7", "#000", "5 < X \u2264 15 \u2014 Baixo"),
    (15.0,  30.0,  "#C6E0B4", "#000", "15 < X \u2264 30 \u2014 Bom"),
    (30.0,  None,  "#C9DAF8", "#000", "X > 30 \u2014 Excelente"),
]


def rbpa_ps_range_color(value: float | None) -> dict:
    """RBPA (Resultado Bruto por Ação, R$ per share) chip."""
    return _range_color(_RBPA_PS_RANGES, value)


def rbpa_ps_range_label(value: float | None) -> str:
    return _range_label(_RBPA_PS_RANGES, value)


def rbpa_ps_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_RBPA_PS_RANGES, values)


# ── CGPA — Capital de Giro por Ação (upload/p_capital_giro.png, verbatim) ──
# The user's sheet — the SAME 7-band hill the P/CG multiple wears (bands
# + colors verbatim as drawn), reading the per-share value: the ≤0
# salmon is giro NEGATIVO (PC > AC — the one label that fits a stock
# value perfectly); the blue 5–10 top keeps the sheet's "Faixa de
# valor"; the tail labels read the stock-value form. PETR4's working
# capital sits at zero in this sandbox — the 0 value paints creme
# "Muito baixo", honest for AC ≈ PC.
_CGPA_PS_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 Giro negativo"),
    (0.0,   1.0,   "#FCE8B2", "#000", "0 < X \u2264 1 \u2014 Muito baixo"),
    (1.0,   5.0,   "#C6E0B4", "#000", "1 < X \u2264 5 \u2014 Baixo"),
    (5.0,   10.0,  "#B6CFF7", "#000", "5 < X \u2264 10 \u2014 Faixa de valor"),
    (10.0,  20.0,  "#C6E0B4", "#000", "10 < X \u2264 20 \u2014 Razo\u00e1vel"),
    (20.0,  30.0,  "#FCE8B2", "#000", "20 < X \u2264 30 \u2014 Alto"),
    (30.0,  None,  "#F4C7C3", "#000", "X > 30 \u2014 Muito alto"),
]


def cgpa_ps_range_color(value: float | None) -> dict:
    """CGPA (Capital de Giro por Ação, R$ per share) chip — the user's
    uploaded p_capital_giro.png hill, verbatim bands + colors."""
    return _range_color(_CGPA_PS_RANGES, value)


def cgpa_ps_range_label(value: float | None) -> str:
    return _range_label(_CGPA_PS_RANGES, value)


def cgpa_ps_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_CGPA_PS_RANGES, values)


# ── DBPA — Dívida Bruta por Ação (designed: monotonic down) ─────────────────
# The DL/EBITDA ladder's blue-opener shape (blue → sage → creme → pink),
# lower = less debt per share = better. PETR4's 28,04 lands creme
# "Atenção" — honest for R$ 218 bi of gross debt on a R$ 113 share.
_DBPA_PS_RANGES: _RANGE_T = [
    (None,  10.0,  "#C6DBF5", "#000", "X \u2264 10 \u2014 D\u00edvida baixa"),
    (10.0,  20.0,  "#CDE5CB", "#000", "10 < X \u2264 20 \u2014 Saud\u00e1vel"),
    (20.0,  35.0,  "#FCEFC7", "#000", "20 < X \u2264 35 \u2014 Aten\u00e7\u00e3o"),
    (35.0,  None,  "#F2C7C9", "#000", "X > 35 \u2014 Endividada"),
]


def dbpa_ps_range_color(value: float | None) -> dict:
    """DBPA (Dívida Bruta por Ação, R$ per share) chip."""
    return _range_color(_DBPA_PS_RANGES, value)


def dbpa_ps_range_label(value: float | None) -> str:
    return _range_label(_DBPA_PS_RANGES, value)


def dbpa_ps_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_DBPA_PS_RANGES, values)


# ── APA — Ativo por Ação (designed: the RPA shape one octave up) ────────────
# Monotonic up — more assets backing each share. The RPA shape scaled to
# asset-per-share magnitudes (B3 heavy balance sheets run 40–130):
# PETR4's 129,92 paints blue the way its 63,10 RPA did.
_APA_PS_RANGES: _RANGE_T = [
    (None,  0.0,   "#E57373", "#000", "X \u2264 0 \u2014 Sem ativos"),
    (0.0,   20.0,  "#F4C7C3", "#000", "0 < X \u2264 20 \u2014 Muito baixo"),
    (20.0,  40.0,  "#FCEFC7", "#000", "20 < X \u2264 40 \u2014 Baixo"),
    (40.0,  80.0,  "#C6E0B4", "#000", "40 < X \u2264 80 \u2014 Bom"),
    (80.0,  None,  "#C9DAF8", "#000", "X > 80 \u2014 Excelente"),
]


def apa_ps_range_color(value: float | None) -> dict:
    """APA (Ativo por Ação, R$ per share) chip."""
    return _range_color(_APA_PS_RANGES, value)


def apa_ps_range_label(value: float | None) -> str:
    return _range_label(_APA_PS_RANGES, value)


def apa_ps_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_APA_PS_RANGES, values)


# ── PPA — Passivo por Ação (designed: monotonic down, DBPA one octave up) ──
# Lower = fewer liabilities per share. Total liabilities run above gross
# debt (suppliers + taxes + provisions), so the bands sit one octave up
# from DBPA's: PETR4's 71,99 paints pink "Alto" — honest: the passivo
# column of a leveraged oil major.
_PPA_PS_RANGES: _RANGE_T = [
    (None,  10.0,  "#C6DBF5", "#000", "X \u2264 10 \u2014 Baixo"),
    (10.0,  25.0,  "#CDE5CB", "#000", "10 < X \u2264 25 \u2014 Saud\u00e1vel"),
    (25.0,  45.0,  "#FCEFC7", "#000", "25 < X \u2264 45 \u2014 Aten\u00e7\u00e3o"),
    (45.0,  None,  "#F2C7C9", "#000", "X > 45 \u2014 Alto"),
]


def ppa_ps_range_color(value: float | None) -> dict:
    """PPA (Passivo por Ação, R$ per share) chip."""
    return _range_color(_PPA_PS_RANGES, value)


def ppa_ps_range_label(value: float | None) -> str:
    return _range_label(_PPA_PS_RANGES, value)


def ppa_ps_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_PPA_PS_RANGES, values)


# ── The key router (the Per-share table's single entry point) ──────────────

# Per-share key -> its ladder. NOTE: these keys mean the PER-SHARE R$
# VALUE here — NOT the P/ multiple the same names carry in the ratios
# dict (see the module docstring). The table builder calls this router
# with the per-share value it computed.
_SCHEME_BY_KEY = {
    "rbpa": rbpa_ps_range_color,
    "cgpa": cgpa_ps_range_color,
    "dbpa": dbpa_ps_range_color,
    "apa": apa_ps_range_color,
    "ppa": ppa_ps_range_color,
}

# The per-share keys this module covers (the caller may render a plain
# cell for anything else).
PERSHARE_KEYS = set(_SCHEME_BY_KEY)


def pershare_range_color(key: str, value: float | None) -> dict:
    """Routed chip for a per-share key ({"bg": "", …} when uncovered)."""
    fn = _SCHEME_BY_KEY.get((key or "").strip())
    if fn is None:
        return {"bg": "", "color": "", "range": "-"}
    return fn(value)


def pershare_chip(key: str, value: float | None) -> dict | None:
    """Routed chip for a per-share key, NaN-safe: None when the key is
    not a per-share key or the value is None/garbage/NaN (the caller
    renders no chip)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:  # NaN guard
            return None
        v = float(value)
    except (ValueError, TypeError):
        return None
    c = pershare_range_color(key, v)
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# Convenience: every ladder as (label, bg, text_color) tuples.
RBPA_PS_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RBPA_PS_RANGES]
CGPA_PS_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _CGPA_PS_RANGES]
DBPA_PS_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _DBPA_PS_RANGES]
APA_PS_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _APA_PS_RANGES]
PPA_PS_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _PPA_PS_RANGES]


__all__ = [
    "rbpa_ps_range_color", "rbpa_ps_range_label", "rbpa_ps_distribution",
    "cgpa_ps_range_color", "cgpa_ps_range_label", "cgpa_ps_distribution",
    "dbpa_ps_range_color", "dbpa_ps_range_label", "dbpa_ps_distribution",
    "apa_ps_range_color", "apa_ps_range_label", "apa_ps_distribution",
    "ppa_ps_range_color", "ppa_ps_range_label", "ppa_ps_distribution",
    # the router
    "pershare_range_color", "pershare_chip", "PERSHARE_KEYS",
    # the range tables
    "RBPA_PS_RANGES", "CGPA_PS_RANGES", "DBPA_PS_RANGES",
    "APA_PS_RANGES", "PPA_PS_RANGES",
]
