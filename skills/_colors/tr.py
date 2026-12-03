"""skills/_colors/tr.py -- TR (Taxa Referencial) color scheme.

[v2.0.13] The user's ask ("i dont remember if we created a color
scheme to TR, if not analise how it behaves, its daily if im
correct, and create color scheme to it and aply here and other places
with TR, also it should be with 4 decimal spaces, instead of the 2
now") -- CHECKED and the answer is NO: no ladder read the TR before
(the v2.0.7 Painel round deliberately left it plain -- "no ladder
reads a daily rate or an exchange rate"). But the TR is a YIELD, the
literal base of the poupança formula (0,5% a.m. + TR while Selic >
8,5% a.a.; 70% da Selic + TR below), so it earns the poupança
ladder's own reading direction: HIGHER = MORE GENEROUS, the
fundamentalist monotonic-UP hues (salmon -> creme -> sage -> blue).

HOW THE SERIES BEHAVES (the asked analysis -- SGS série 226, the TR
"dia": published EVERY BUSINESS DAY, but it is NOT a % a.d. daily
rate; it is the MONTHLY-equivalent percentage the BCB publishes with
FOUR decimal places -- 0,1715 like the ptax's four decimals -- which
is exactly why the Painel card now reads 4 decimals: at 2 the card
rounded everything the series does to "0,17"):

  - The formula floors at literal ZERO (max(0, ...)): in the
    ultra-loose 2020-21 Selic-2% era the TR parked at 0,0000 for
    months (the "TR zerada" news era) -- the floor band exists to
    name that regime.
  - The low-Selic 2018-21 years read ~0,02-0,09.
  - The 2022 climb and the 2023-24 high-Selic cycle read
    ~0,15-0,18 (the poupança's 0,5% + TR paying its classic 0,65-0,68).
  - The 2025 restrictive cycle reads ~0,18-0,20.
  - The 2011-12 tail of the synced history reached ~0,26 (the
    poupança ladder's own 0,76 max = 0,5 + TR).
  - The 90s (out of any synced window) were double-digit monthly.

MONTHLY-EQUIVALENT YIELD -- 8 bands (own design, anchored on those
regimes). [v2.0.14] Each pair of adjacent bands in the same HUE family
now reads two LIGHTNESS steps (deepseek 9 + claude 7, both right: the
v2.0.13 ladder painted "Zerada" and "Quase nada" the same salmon,
"Muito baixa" and "Baixa" the same creme, "Normal" and "Generosa" the
same sage, so only Alta/Muito alta were distinguishable and the zero
regime -- the literal 0,0000 floor era -- was invisible): the LOWER
band of each pair is one step DEEPER (the more meager read within the
family zone), the hue walk salmon -> creme -> sage -> blue keeps
telling the monotonic-UP story, and the zero floor's own band is now
the darkest salmon on the ladder:

    X <= 0.01         -> #E08E8A (deep salmon) text: black  "Zerada"
    0.01 < X <= 0.05  -> #F4A7A3 (salmon)     text: black  "Quase nada"
    0.05 < X <= 0.10  -> #FADC90 (deep creme) text: black  "Muito baixa"
    0.10 < X <= 0.15  -> #FCE8B2 (creme)      text: black  "Baixa"
    0.15 < X <= 0.18  -> #BDDDB6 (deep sage)  text: black  "Normal"
    0.18 < X <= 0.22  -> #CDE7C9 (sage)       text: black  "Generosa"
    0.22 < X <= 0.30  -> #BFD4F2 (blue)       text: black  "Alta"
    X > 0.30          -> #A9C6EA (deep blue)   text: black  "Muito alta"

Boundaries follow the poupanca.py convention: half-open
(lo < X <= hi], first match wins. Values are PERCENT numbers in the
MONTHLY-equivalent form (0.17 == 0,17%, the DB form SGS série 226
stores).

Functions (mirror poupanca.py):
  - tr_range_color(value)      -> {"bg", "color", "range"}
  - tr_range_label(value)      -> "0,15 < X ≤ 0,18 — Normal"
  - tr_distribution(values)    -> [{"range", "count", "color",
                                    "text_color"}, ...]
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, verdict) -- lo strict
# (lo < X), hi inclusive (X <= hi); None = open (-inf / +inf). The
# LABEL is built from the edges + verdict (the poupança module's
# builder -- one convention across the macro yield family).
Band = tuple[Optional[float], Optional[float], str, str, str]

_RANGES: list[Band] = [
    (None,  0.01,  "#E08E8A", "#000", "Zerada"),
    (0.01,  0.05,  "#F4A7A3", "#000", "Quase nada"),
    (0.05,  0.10,  "#FADC90", "#000", "Muito baixa"),
    (0.10,  0.15,  "#FCE8B2", "#000", "Baixa"),
    (0.15,  0.18,  "#BDDDB6", "#000", "Normal"),
    (0.18,  0.22,  "#CDE7C9", "#000", "Generosa"),
    (0.22,  0.30,  "#BFD4F2", "#000", "Alta"),
    (0.30,  None,  "#A9C6EA", "#000", "Muito alta"),
]


def _pt(v: float) -> str:
    """PT-BR two-decimal edge: 0.01→'0,01' · 0.18→'0,18' ·
    0.30→'0,30'."""
    return f"{float(v):.2f}".replace(".", ",")


def _label(band: Band) -> str:
    """The band's label from its own edges + verdict (the poupança
    module's wording: band 1 'X ≤ …', the open top 'X > …')."""
    lo, hi, _bg, _color, verdict = band
    if lo is None:
        return f"X \u2264 {_pt(hi)} \u2014 {verdict}"
    if hi is None:
        return f"X > {_pt(lo)} \u2014 {verdict}"
    return f"{_pt(lo)} < X \u2264 {_pt(hi)} \u2014 {verdict}"


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """The poupança convention: half-open (lo < X <= hi], the first
    band's lo is None (open floor), the last band's hi is None (open
    top). First match wins."""
    if lo is None:
        return value <= hi
    if hi is None:
        return value > lo
    return lo < value <= hi


def tr_range_color(value: float | None) -> dict:
    """TR monthly-equivalent rate (%) -> {"bg", "color", "range"}.

    Values are PERCENT numbers (0.17 == 0,17% -- the SGS série 226
    storage form).
    """
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}
    for band in _RANGES:
        if _matches(v, band[0], band[1]):
            return {"bg": band[2], "color": band[3], "range": _label(band)}
    return {"bg": "", "color": "", "range": "-"}


def tr_range_label(value: float | None) -> str:
    """'0,15 < X ≤ 0,18 — Normal' / '-' for None / unparseable."""
    return tr_range_color(value)["range"]


def tr_distribution(values: list[float | None]) -> list[dict]:
    """Distribution across the 8 TR bands (ALL bands, count=0 kept)."""
    buckets: list[dict] = [
        {"range": _label(b), "count": 0, "color": b[2], "text_color": b[3]}
        for b in _RANGES
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, b in enumerate(_RANGES):
            if _matches(v, b[0], b[1]):
                buckets[i]["count"] += 1
                break
    return buckets


# Convenience: all 8 bands as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (_label(b), b[2], b[3]) for b in _RANGES
]
