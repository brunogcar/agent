"""skills/_colors/price.py -- Shared price-range coloring for stock-price UIs.

A reusable module for price-range coloring. Used by DDM acoes + any future
skill that displays stock prices. Migrated from the legacy skills/_price_colors.py
module (now deleted) into the modular skills/_colors/ package.

26 price ranges (red -> pink -> yellow -> green -> teal -> blue -> violet
gradient):
    X < 1          -> #dc2626 (red)             text: white
    1 <= X < 2     -> #ef4444 (light red)       text: white
    2 <= X < 5     -> #f8bbd0 (light pink)      text: black
    5 <= X < 10    -> #fce4ec (very light pink) text: black
    10 <= X < 15   -> #fff9c4 (pale yellow)     text: black
    15 <= X < 20   -> #ffee58 (light yellow)    text: black
    20 <= X < 25   -> #ffeb3b (yellow)          text: black
    25 <= X < 30   -> #fdd835 (gold)            text: black
    30 <= X < 40   -> #c8e6c9 (cream/mint)      text: black
    40 <= X < 50   -> #a5d6a7 (pale green)      text: black
    50 <= X < 60   -> #66bb6a (light green)     text: white
    60 <= X < 70   -> #43a047 (medium green)    text: white
    70 <= X < 80   -> #2e7d32 (forest green)    text: white
    80 <= X < 90   -> #1b5e20 (dark green)      text: white
    90 <= X < 100  -> #0d9488 (teal)            text: white
    100 <= X < 125 -> #1e3a8a (dark blue)       text: white
    125 <= X < 150 -> #2563eb (royal blue)      text: white
    150 <= X < 175 -> #3b82f6 (medium blue)     text: white
    175 <= X < 200 -> #60a5fa (cornflower)      text: black
    200 <= X < 250 -> #93c5fd (light blue)      text: black
    250 <= X < 300 -> #bfdbfe (very light blue) text: black
    300 <= X < 500 -> #dbeafe (pale ice blue)   text: black
    500 <= X < 1000  -> #6d28d9 (dark violet)   text: white
    1000 <= X < 2500 -> #8b5cf6 (violet)        text: white
    2500 <= X < 5000 -> #c4b5fd (light violet)  text: black
    X >= 5000      -> #ede9fe (pale violet)     text: black

Functions:
  - price_range_color(price)      -> {"bg", "color", "range"}
  - price_range_label(price)      -> "X < 1" / "1 <= X < 2" / ... / "X >= 5.000"
  - price_distribution(prices)    -> [{"range", "count", "color", "text_color"}, ...]

The 26-range palette is stored in a single constant (ALL_RANGES source:
_RANGES) so adding / reordering ranges only edits one place. The "neon teal"
at 90-100 is a deliberate outlier (matches the reference chart's visual
signature). The 100-300 bands use a graduated blue gradient (dark -> pale
ice) and the [v2.0.12] 500+ tail a VIOLET gradient (the BDR overflow bins
-- a different hue than the blue family, so a BDR never reads as a native
high ticket; MELI34 at ~R$ 800 paints dark violet, not the pale ice a
R$ 300 stock wears).
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label)
#   lo: lower bound (inclusive)
#   hi: upper bound (exclusive; None = +inf)
#   bg_color: background hex
#   text_color: text hex ("#000" or "#fff")
#   label: human-readable range label
#
# Text-color heuristic: dark backgrounds get white text, light backgrounds
# get black text. The thresholds below were chosen by visual inspection of
# the reference chart (red/dark-green/teal/blue backgrounds use white text;
# pink/yellow/cream/light-green + light-blue backgrounds use black text).
_RANGES: list[tuple[float, Optional[float], str, str, str]] = [
    (0.0,    1.0,    "#dc2626", "#fff", "X < 1 \u2014 Penny"),
    (1.0,    2.0,    "#ef4444", "#fff", "1 \u2264 X < 2 \u2014 Muito baixa"),
    (2.0,    5.0,    "#f8bbd0", "#000", "2 \u2264 X < 5 \u2014 Baixa"),
    (5.0,    10.0,   "#fce4ec", "#000", "5 \u2264 X < 10 \u2014 Acess\u00edvel"),
    (10.0,   15.0,   "#fff9c4", "#000", "10 \u2264 X < 15 \u2014 Popular"),
    (15.0,   20.0,   "#ffee58", "#000", "15 \u2264 X < 20 \u2014 M\u00e9dia"),
    (20.0,   25.0,   "#ffeb3b", "#000", "20 \u2264 X < 25 \u2014 M\u00e9dia"),
    (25.0,   30.0,   "#fdd835", "#000", "25 \u2264 X < 30 \u2014 Acima da m\u00e9dia"),
    (30.0,   40.0,   "#c8e6c9", "#000", "30 \u2264 X < 40 \u2014 Alta"),
    (40.0,   50.0,   "#a5d6a7", "#000", "40 \u2264 X < 50 \u2014 Alta"),
    (50.0,   60.0,   "#66bb6a", "#fff", "50 \u2264 X < 60 \u2014 Premium"),
    (60.0,   70.0,   "#43a047", "#fff", "60 \u2264 X < 70 \u2014 Premium"),
    (70.0,   80.0,   "#2e7d32", "#fff", "70 \u2264 X < 80 \u2014 Premium"),
    (80.0,   90.0,   "#1b5e20", "#fff", "80 \u2264 X < 90 \u2014 Elite"),
    (90.0,   100.0,  "#0d9488", "#fff", "90 \u2264 X < 100 \u2014 Elite"),
    # [v2] 7 new bands for the 100-300+ tail (dark blue -> pale ice blue).
    # Dark blue (white text) for 100-175, lighter blue (black text) for
    # 175-300+ so the very-high-price tail still reads as a gradient.
    (100.0,  125.0,  "#1e3a8a", "#fff", "100 \u2264 X < 125 \u2014 High ticket"),
    (125.0,  150.0,  "#2563eb", "#fff", "125 \u2264 X < 150 \u2014 High ticket"),
    (150.0,  175.0,  "#3b82f6", "#fff", "150 \u2264 X < 175 \u2014 High ticket"),
    (175.0,  200.0,  "#60a5fa", "#000", "175 \u2264 X < 200 \u2014 Muito alta"),
    (200.0,  250.0,  "#93c5fd", "#000", "200 \u2264 X < 250 \u2014 Muito alta"),
    (250.0,  300.0,  "#bfdbfe", "#000", "250 \u2264 X < 300 \u2014 Muito alta"),
    # [v2.0.12] THE BDR OVERFLOW BINS (qwen's roadmap item — "BDRs
    # trade far above the native palette's top band: MELI34 reads the
    # same color as a R$ 100 stock"): the old X \u2265 300 tail was ONE
    # pale-ice bin, so every BDR read identically no matter how far
    # above R$ 300 it traded. The tail is now an explicit violet
    # gradient (a DIFFERENT hue than the blue family below it — a BDR
    # can never masquerade as a native high ticket): 300-500 keeps
    # the pale ice, then dark violet \u2192 pale violet as the price
    # climbs, same dark-\u2192-pale convention every family follows.
    (300.0,  500.0,  "#dbeafe", "#000", "300 \u2264 X < 500 \u2014 Extrema"),
    (500.0,  1000.0, "#6d28d9", "#fff", "500 \u2264 X < 1.000 \u2014 BDR"),
    (1000.0, 2500.0, "#8b5cf6", "#fff", "1.000 \u2264 X < 2.500 \u2014 BDR alta"),
    (2500.0, 5000.0, "#c4b5fd", "#000", "2.500 \u2264 X < 5.000 \u2014 BDR muito alta"),
    (5000.0, None,   "#ede9fe", "#000", "X \u2265 5.000 \u2014 BDR extrema"),
]


def price_range_color(price: float | None) -> dict:
    """Get the color + range label for a price.

    Returns:
        {"bg": "#dc2626", "color": "#000" or "#fff", "range": "X < 1"}

    Text color is black for light backgrounds, white for dark.
    None price returns {"bg": "", "color": "", "range": "-"}.
    """
    if price is None:
        return {"bg": "", "color": "", "range": "-"}

    try:
        p = float(price)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}

    # Negative prices (shouldn't happen for stocks, but defensive).
    if p < 0:
        p = 0.0

    for lo, hi, bg, color, label in _RANGES:
        if hi is None:
            if p >= lo:
                return {"bg": bg, "color": color, "range": label}
        elif lo <= p < hi:
            return {"bg": bg, "color": color, "range": label}

    # Fallback (should be unreachable -- the last range covers X >= 5.000).
    return {"bg": "", "color": "", "range": "-"}


def price_range_label(price: float | None) -> str:
    """Get the range label: 'X < 1', '1 <= X < 2', '2 <= X < 5', ...,
    'X >= 5.000'.

    Returns "-" for None / unparseable prices.
    """
    return price_range_color(price)["range"]


def price_distribution(prices: list[float | None]) -> list[dict]:
    """Compute the distribution of prices across the 26 ranges.

    Returns: [{"range": "X < 1", "count": 12, "color": "#dc2626",
               "text_color": "#fff"}, ...]
    Includes ALL 26 ranges (even if count=0). Order matches the palette
    (lowest price band first, highest last).
    """
    # Initialize all 26 ranges with count=0.
    buckets: list[dict] = [
        {"range": label, "count": 0, "color": bg, "text_color": color}
        for (_, _, bg, color, label) in _RANGES
    ]

    for price in prices:
        if price is None:
            continue
        try:
            p = float(price)
        except (ValueError, TypeError):
            continue
        if p < 0:
            p = 0.0
        # Find the matching bucket.
        for i, (lo, hi, _bg, _color, _label) in enumerate(_RANGES):
            if hi is None:
                if p >= lo:
                    buckets[i]["count"] += 1
                    break
            elif lo <= p < hi:
                buckets[i]["count"] += 1
                break

    return buckets


# Convenience: list of all 26 ranges as (label, bg, text_color) tuples.
# Useful for building legends / distribution tables without re-deriving.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
