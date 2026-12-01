"""skills/_colors/payout.py -- Dividend payout ratio color scheme.

[v1.28.8] The user's Google-Sheets conditional formatting for the PAYOUT
column (upload/Dividend_payout.png) — the third scheme of the
fundamentalist family, joining dpa.py (the reference look) and the
divyield/profitability twins. All four share the Google-Sheets pastel
universe (salmon/pink/cream/sage/pale blues), so the webui reads as ONE
color language: bad -> good, blue = higher, special bands = red flags.

8 payout ranges (strong red -> pink -> cream -> sage -> blues, the
user's sheet):

    X <= 0          -> #CC0000 (strong red)        text: white
    0 < X <= 0.25   -> #F4CCCC (pink)              text: black
    0.25 < X <= 0.5 -> #FFF2CC (pale cream)        text: black
    0.5 < X <= 0.75 -> #D9EAD3 (pale sage)         text: black
    0.75 < X <= 1.0 -> #C9DAF8 (very pale blue)    text: black
    1.0 < X <= 2.0  -> #A4C2F4 (light blue)        text: black
    2.0 < X <= 5.0  -> #6D9EEB (medium blue)       text: black
    X > 5.0         -> #3C78D8 (strong blue)       text: white

The reading (the user's semantics, kept exactly):
  - X <= 0 is the DATA red flag: payout can't be negative (proventos /
    lucro with a sign flip somewhere) and a payout of exactly 0 means
    the company distributes NOTHING — both belong in the alarm band.
  - 0-1 is the healthy corridor: pink (distributes little) through
    sage (0.5-0.75, the balanced zone) to pale blue (0.75-1, generous
    but sustainable).
  - > 1 means paying MORE than the earnings (savings drawdown, one-off
    specials) — the blues darken as it gets more extreme, mirroring the
    DPA gradient logic (darker = more of whatever the column measures).

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins — dividend values cluster near zero and the boundaries
matter at small decimals.

Values are FRACTIONS (0.25 = 25%), the storage form the comparison
grid's "pct" fmt already uses.

Functions (mirror dpa.py):
  - payout_range_color(value)    -> {"bg", "color", "range"}
  - payout_range_label(value)    -> "X <= 0" / "0.25 < X <= 0.5" / ...
  - payout_distribution(values)  -> [{"range", "count", "color", "text_color"}, ...]

Compatible with upload/DPA.png: shares the cream/sage/blue bands;
the strong-red opener and the blue tail are this scheme's own accents.
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGES: list[tuple[Optional[float], Optional[float], str, str, str]] = [
    (None,  0.0,    "#CC0000", "#fff", "X \u2264 0 \u2014 Sem distribui\u00e7\u00e3o"),
    (0.0,   0.25,   "#F4CCCC", "#000", "0 < X \u2264 0,25 \u2014 Baixa"),
    (0.25,  0.5,    "#FFF2CC", "#000", "0,25 < X \u2264 0,50 \u2014 Equilibrado"),
    (0.5,   0.75,   "#D9EAD3", "#000", "0,50 < X \u2264 0,75 \u2014 Saud\u00e1vel"),
    (0.75,  1.0,    "#C9DAF8", "#000", "0,75 < X \u2264 1,00 \u2014 Generoso"),
    (1.0,   2.0,    "#A4C2F4", "#000", "1,00 < X \u2264 2,00 \u2014 Acima do lucro"),
    (2.0,   5.0,    "#6D9EEB", "#000", "2,00 < X \u2264 5,00 \u2014 Excepcional"),
    (5.0,   None,   "#3C78D8", "#fff", "X > 5,00 \u2014 Insustent\u00e1vel"),
]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def payout_range_color(value: float | None) -> dict:
    """Get the color + range label for a payout fraction.

    Returns:
        {"bg": "#CC0000", "color": "#fff", "range": "X <= 0"}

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


def payout_range_label(value: float | None) -> str:
    """Get the range label: 'X <= 0', '0 < X <= 0,25', ..., 'X > 5,00'.

    Returns "-" for None / unparseable values.
    """
    return payout_range_color(value)["range"]


def payout_distribution(values: list[float | None]) -> list[dict]:
    """Compute the distribution of payout values across the 8 ranges.

    Returns: [{"range": "X <= 0", "count": 3, "color": "#CC0000",
               "text_color": "#fff"}, ...]
    Includes ALL 8 ranges (even if count=0).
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


# Convenience: list of all 8 ranges as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
