"""skills/_colors/profitability.py -- ROIC / ROE / ROA color scheme.

[v1.28.8] The user's Google-Sheets conditional formatting for the
ROIC/ROE/ROA rows (upload/ROIC-ROE-ROA.png) — the fifth scheme of the
fundamentalist family (dpa.py is the reference look). Same
Google-Sheets pastel universe, with the "too good to be true" pure-red
closer.

9 profitability ranges (salmon -> cream -> sage -> the blue ladder ->
DARK BLUE -> pure RED):

    X <= 0        -> #EA9999 (muted salmon)     text: black
    0 < X <= 0.05 -> #FFF2CC (pale cream)        text: black
    0.05 < X <= 0.1  -> #D9EAD3 (pale sage)      text: black
    0.1 < X <= 0.2   -> #C9DAF8 (very pale blue) text: black
    0.2 < X <= 0.3   -> #A4C2F4 (light blue)     text: black
    0.3 < X <= 0.4   -> #6D9EEB (medium blue)    text: black
    0.4 < X <= 0.5   -> #3C78D8 (strong blue)    text: white
    0.5 < X <= 1.0   -> #1155CC (dark blue)      text: white
    X > 1.0          -> #FF0000 (pure red!)      text: black

The reading (the user's semantics, kept exactly — the sharp part):
  - salmon (<= 0): destroying capital / negative result.
  - cream/sage/pale blues (0-30%): the ordinary profitability corridor.
  - strong/dark blue (40-100%): exceptional — the compounder territory
    (the user's sheet darkens exactly like DPA: darker = more awesome).
  - PURE RED (> 100%): too good to be true. An ROE above 100% almost
    always means a tiny equity base (heavy leverage shrinking the
    denominator), a one-off gain, or a data problem — NOT a bargain.
    The scheme refuses to paint it "most awesome" and screams instead.
    (Black text on pure red: 5.25:1 contrast vs white's 4.0:1 — the
    AA-safe choice.)

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins.

Values are FRACTIONS (0.15 = 15%), the storage form the comparison
grid's "pct" fmt already uses (ROE/ROA rows, val/fin candidates).

Functions (mirror dpa.py):
  - profitability_range_color(value)    -> {"bg", "color", "range"}
  - profitability_range_label(value)    -> "X <= 0" / "0,1 < X <= 0,2" / ...
  - profitability_distribution(values)  -> [{"range", "count", "color", "text_color"}, ...]

Compatible with upload/DPA.png: shares the salmon opener, cream, sage,
the 4 blues AND the #1155CC dark-blue penultimate band — the pure-red
closer is this scheme's own alarm accent.
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGES: list[tuple[Optional[float], Optional[float], str, str, str]] = [
    (None,  0.0,    "#EA9999", "#000", "X \u2264 0 \u2014 Ruim"),
    (0.0,   0.05,   "#FFF2CC", "#000", "0 < X \u2264 0,05 \u2014 Muito baixo"),
    (0.05,  0.1,    "#D9EAD3", "#000", "0,05 < X \u2264 0,10 \u2014 Baixo"),
    (0.1,   0.2,    "#C9DAF8", "#000", "0,10 < X \u2264 0,20 \u2014 Razo\u00e1vel"),
    (0.2,   0.3,    "#A4C2F4", "#000", "0,20 < X \u2264 0,30 \u2014 Bom"),
    (0.3,   0.4,    "#6D9EEB", "#000", "0,30 < X \u2264 0,40 \u2014 Muito bom"),
    (0.4,   0.5,    "#3C78D8", "#fff", "0,40 < X \u2264 0,50 \u2014 Excelente"),
    (0.5,   1.0,    "#1155CC", "#fff", "0,50 < X \u2264 1,00 \u2014 Excepcional"),
    (1.0,   None,   "#FF0000", "#000", "X > 1,00 \u2014 Suspeito"),
]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def profitability_range_color(value: float | None) -> dict:
    """Get the color + range label for a profitability fraction
    (ROIC / ROE / ROA — one scheme for the three).

    Returns:
        {"bg": "#1155CC", "color": "#fff", "range": "0,50 < X <= 1,00"}

    Text color is black for light backgrounds, white for dark
    (pure red keeps black — the AA-safe pair).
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


def profitability_range_label(value: float | None) -> str:
    """Get the range label: 'X <= 0', '0,1 < X <= 0,2', ..., 'X > 1,00'.

    Returns "-" for None / unparseable values.
    """
    return profitability_range_color(value)["range"]


def profitability_distribution(values: list[float | None]) -> list[dict]:
    """Compute the distribution of values across the 9 ranges.

    Returns: [{"range": "X <= 0", "count": 3, "color": "#EA9999",
               "text_color": "#000"}, ...]
    Includes ALL 9 ranges (even if count=0).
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


# Convenience: list of all 9 ranges as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
