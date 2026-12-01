"""skills/_colors/liquidity.py -- Liquidez color scheme.

[WebUI v2.0.4] The user's Google-Sheets conditional formatting for the
liquidity ratios (upload/liquidez corrente- liquide imediata.png — the
sheet's range D12:D13 covers liquidez corrente + liquidez imediata, and
the user's ask extends it to Liquidez Seca: "apply same color scheme to
Quick Ratio").

4 ranges (pink -> cream -> sage -> blue), verbatim as drawn:

    X <= 1        -> #F2C7C9 (light red/pink)    text: black
    1 < X <= 1.5  -> #FCEFC7 (light yellow/cream) text: black
    1.5 < X <= 2  -> #CDE5CB (light green/sage)   text: black
    X > 2         -> #C6DBF5 (light blue)         text: black

The reading (FAIR, as assessed at delivery — the ladder is the classic
current-ratio textbook: 1.0 is the solvency floor, 1.5–2.0 is the
comfortable corridor; one caveat recorded: Liquidez Imediata (caixa /
passivo circulante) runs structurally BELOW the corrente ratio — a
0.4–0.8 cash ratio is normal for healthy companies — so the pink band
fires often for it; kept as drawn because the sheet's D12:D13 covers
both, and the tooltip always says the range):

  - pink (<= 1): abaixo do piso de solvência — passivo circulante
    coberto por menos de R$ 1 de ativo circulante (ou caixa).
  - cream (1–1,5): apertada — cobre, sem folga.
  - sage (1,5–2): saudável — a faixa clássica da liquidez corrente.
  - blue (> 2): confortável — folga ampla (acima de 2 pode ser caixa
    parado, mas a cor lê só o lado favorável).

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are RAW RATIOS (1.0, 1.24, 2.3 — no scaling).

Functions (mirror margins.py):
  - liquidity_range_color(value)   -> {"bg", "color", "range"}
  - liquidity_range_label(value)   -> "X ≤ 1 — Crítica" / …
  - liquidity_distribution(values) -> [{"range", "count", "color",
                                       "text_color"}, ...]
  - liquidity_chip(value)          -> chip dict | None (NaN-safe)

The keys the router covers: current_ratio (Liquidez Corrente),
quick_ratio (Liquidez Seca), cash_ratio (Liquidez Imediata).
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGES: list[tuple[Optional[float], Optional[float], str, str, str]] = [
    (None,  1.0,   "#F2C7C9", "#000", "X \u2264 1 \u2014 Cr\u00edtica"),
    (1.0,   1.5,   "#FCEFC7", "#000", "1 < X \u2264 1,5 \u2014 Aten\u00e7\u00e3o"),
    (1.5,   2.0,   "#CDE5CB", "#000", "1,5 < X \u2264 2 \u2014 Saud\u00e1vel"),
    (2.0,   None,  "#C6DBF5", "#000", "X > 2 \u2014 Confort\u00e1vel"),
]

# The ratio keys this ladder covers (the service routers check these).
LIQUIDITY_KEYS = {"current_ratio", "quick_ratio", "cash_ratio"}


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def liquidity_range_color(value: float | None) -> dict:
    """Get the color + range label for a liquidity ratio.

    Returns:
        {"bg": "#CDE5CB", "color": "#000",
         "range": "1,5 < X ≤ 2 — Saudável"}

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


def liquidity_range_label(value: float | None) -> str:
    """Get the range label: 'X ≤ 1 — Crítica', '1,5 < X ≤ 2 — Saudável',
    … Returns "-" for None / unparseable values."""
    return liquidity_range_color(value)["range"]


def liquidity_distribution(values: list[float | None]) -> list[dict]:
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


def liquidity_chip(value: float | None) -> dict | None:
    """Chip dict for a liquidity ratio, NaN-safe: None when the value is
    None/garbage/NaN (the caller renders no chip)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:  # NaN guard
            return None
        c = liquidity_range_color(float(value))
    except (ValueError, TypeError):
        return None
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# Convenience: list of all 4 ranges as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RANGES
]
