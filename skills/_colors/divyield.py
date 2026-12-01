"""skills/_colors/divyield.py -- Dividend yield color scheme.

[v1.28.8] The user's Google-Sheets conditional formatting for the
DIVIDEND YIELD column (upload/Dividend_yield.png) — the fourth scheme
of the fundamentalist family (dpa.py is the reference look). Same
Google-Sheets pastel universe, one twist: the GREEN sweet-spot band.

11 yield ranges (salmon -> pinks/creams/golds -> sage -> GREEN ->
blues):

    X <= 0.01        -> #EA9999 (muted salmon)     text: black
    0.01 < X <= 0.02 -> #F4CCCC (pink)             text: black
    0.02 < X <= 0.03 -> #FFF2CC (pale cream)       text: black
    0.03 < X <= 0.04 -> #FFE599 (pale gold)        text: black
    0.04 < X <= 0.05 -> #FFD966 (gold)             text: black
    0.05 < X <= 0.075-> #D9EAD3 (pale sage)        text: black
    0.075 < X <= 0.1 -> #6AA84F (green!)           text: black
    0.1 < X <= 0.2   -> #C9DAF8 (very pale blue)   text: black
    0.2 < X <= 0.3   -> #A4C2F4 (light blue)       text: black
    0.3 < X <= 0.4   -> #6D9EEB (medium blue)      text: black
    X > 0.4          -> #3C78D8 (strong blue)      text: white

The reading (the user's semantics, kept exactly — the clever part):
  - salmon/pink (<= 2%): yields nothing worth the wait.
  - the gold ladder (3-5%): warming up — decent, not stellar.
  - sage (5-7.5%): good.
  - GREEN (7.5-10%): the sweet spot — the yield every income investor
    hunts for; the ONLY green in the whole fundamentalist family, so
    it can't be misread.
  - the blue ladder (> 10%): increasingly suspicious — ultra-high
    yields usually mean a crashing price (value trap) or a one-off
    special, NOT a free lunch. Darker blue = more extreme.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins.

Values are FRACTIONS (0.04 = 4%), the storage form the comparison
grid's "pct" fmt and the screener's dividend_yield already use.

Functions (mirror dpa.py):
  - divyield_range_color(value)    -> {"bg", "color", "range"}
  - divyield_range_label(value)    -> "X <= 0,01" / "0,075 < X <= 0,1" / ...
  - divyield_distribution(values)  -> [{"range", "count", "color", "text_color"}, ...]

Compatible with upload/DPA.png: shares the salmon opener, the cream/
sage and the 4 blue bands; the gold ladder + the green sweet spot are
this scheme's own accents.
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGES: list[tuple[Optional[float], Optional[float], str, str, str]] = [
    (None,  0.01,   "#EA9999", "#000", "X \u2264 0,01 \u2014 Nenhum"),
    (0.01,  0.02,   "#F4CCCC", "#000", "0,01 < X \u2264 0,02 \u2014 Muito baixo"),
    (0.02,  0.03,   "#FFF2CC", "#000", "0,02 < X \u2264 0,03 \u2014 Baixo"),
    (0.03,  0.04,   "#FFE599", "#000", "0,03 < X \u2264 0,04 \u2014 Baixo"),
    (0.04,  0.05,   "#FFD966", "#000", "0,04 < X \u2264 0,05 \u2014 Razo\u00e1vel"),
    (0.05,  0.075,  "#D9EAD3", "#000", "0,05 < X \u2264 0,075 \u2014 Bom"),
    (0.075, 0.1,    "#6AA84F", "#000", "0,075 < X \u2264 0,10 \u2014 Muito bom"),
    (0.1,   0.2,    "#C9DAF8", "#000", "0,10 < X \u2264 0,20 \u2014 Alto"),
    (0.2,   0.3,    "#A4C2F4", "#000", "0,20 < X \u2264 0,30 \u2014 Muito alto"),
    (0.3,   0.4,    "#6D9EEB", "#000", "0,30 < X \u2264 0,40 \u2014 Excepcional"),
    (0.4,   None,   "#3C78D8", "#fff", "X > 0,40 \u2014 Raro, cuidado"),
]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def divyield_range_color(value: float | None) -> dict:
    """Get the color + range label for a yield fraction.

    Returns:
        {"bg": "#6AA84F", "color": "#000", "range": "0,075 < X <= 0,10"}

    Text color is black for light backgrounds, white for dark.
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


def divyield_range_label(value: float | None) -> str:
    """Get the range label: 'X <= 0,01', ..., '0,075 < X <= 0,10',
    ..., 'X > 0,40'. Returns "-" for None / unparseable values."""
    return divyield_range_color(value)["range"]


def divyield_distribution(values: list[float | None]) -> list[dict]:
    """Compute the distribution of yield values across the 11 ranges.

    Returns: [{"range": "X <= 0,01", "count": 3, "color": "#EA9999",
               "text_color": "#000"}, ...]
    Includes ALL 11 ranges (even if count=0).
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


# Convenience: list of all 11 ranges as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
