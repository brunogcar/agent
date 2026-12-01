"""skills/_colors/margins.py -- Margins (TTM) color scheme.

[v2.0.2] The user's Google-Sheets conditional formatting for the margin
rows (upload/Margem-bruta-liquida-ebit-ebitda.png) — the SAME Sheets
pastel universe as the profitability ladder, applied to Margem Bruta /
Margem Líquida / Margem EBIT / Margem EBITDA (and the other margin
displays — the Fundamentos' Margens items, the Comparação grid's Marg.
rows, the Screener's Meu Valor × Mediana cells).

4 margin ranges (light red -> light yellow -> light green -> light blue):

    X <= 0        -> #F4A7A3 (light red/salmon)    text: black
    0 < X <= 0.10 -> #FCE8B2 (light yellow/cream)   text: black
    0.10 < X <= 0.20 -> #CDE7C9 (light green)       text: black
    X > 0.20      -> #BFD4F2 (light blue/periwinkle) text: black

The reading (the user's semantics — FAIR, as assessed at delivery: the
ladder is directionally honest — higher margin = bluer = better — and
consistent with their own profitability universe (salmon -> cream ->
sage -> blue); one caveat recorded: a single ladder for ALL margins is
coarse (a 25% gross margin is ordinary for industrials but a 25% NET
margin is rare excellence) — the bands still read right directionally,
so it ships as drawn):

  - salmon (<= 0): negative margin — the line loses money.
  - cream (0-10%): thin margin.
  - sage (10-20%): healthy margin.
  - blue (> 20%): strong margin.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are FRACTIONS (0.15 = 15%).

Functions (mirror dpa.py / profitability.py):
  - margins_range_color(value)    -> {"bg", "color", "range"}
  - margins_range_label(value)     -> "X <= 0" / "0,10 < X <= 0,20" / ...
  - margins_distribution(values)   -> [{"range", "count", "color",
                                        "text_color"}, ...]

[v2.0.2] The range labels carry a VERDICT suffix (" — Saudável") — the
user's ask: besides the range, the tooltip says the simple word
("like heatmap, if its fair, cheap, low, etc").
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGES: list[tuple[Optional[float], Optional[float], str, str, str]] = [
    (None,  0.0,    "#F4A7A3", "#000", "X \u2264 0 \u2014 Preju\u00edzo"),
    (0.0,   0.10,   "#FCE8B2", "#000", "0 < X \u2264 0,10 \u2014 Fina"),
    (0.10,  0.20,   "#CDE7C9", "#000", "0,10 < X \u2264 0,20 \u2014 Saud\u00e1vel"),
    (0.20,  None,   "#BFD4F2", "#000", "X > 0,20 \u2014 Forte"),
]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def margins_range_color(value: float | None) -> dict:
    """Get the color + range label for a margin fraction.

    Returns:
        {"bg": "#CDE7C9", "color": "#000",
         "range": "0,10 < X ≤ 0,20 — Saudável"}

    None value returns {"bg": "", "color": "", "range": "-"}.
    """
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}

    for lo, hi, bg, color, label in _RANGES:
        if _matches(v, lo, hi):
            return {"bg": bg, "color": color, "range": label}

    return {"bg": "", "color": "", "range": "-"}


def margins_range_label(value: float | None) -> str:
    """Get the range label: 'X ≤ 0 — Prejuízo', '0,10 < X ≤ 0,20 —
    Saudável', … Returns "-" for None / unparseable values."""
    return margins_range_color(value)["range"]


def margins_distribution(values: list[float | None]) -> list[dict]:
    """Compute the distribution of values across the 4 ranges.

    Returns: [{"range": label, "count": n, "color": bg,
               "text_color": color}, ...] — ALL 4 ranges, even count=0.
    """
    buckets: list[dict] = [
        {"range": label, "count": 0, "color": bg, "text_color": color}
        for (_, _, bg, color, label) in _RANGES
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, (lo, hi, _bg, _color, _label) in enumerate(_RANGES):
            if _matches(v, lo, hi):
                buckets[i]["count"] += 1
                break
    return buckets


# Convenience: list of all 4 ranges as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
