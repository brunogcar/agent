"""skills/_colors/poupanca.py -- Savings-account (caderneta) color scheme.

[v2.0.7] The user's ask ("not sure if the same can be applied to
savings, check and if not create its own color scheme") -- CHECKED and
the answer is NO: the inflation/juros sheets read "higher = worse", but
the poupança monthly number is a YIELD -- income -- where higher is
BETTER for the saver. The same hues would read 2026's healthy 0,67%
caderneta as "Elevada" (yellow) and the 2021 trough 0,12% as
"Quase zero/Saudável" -- exactly backwards. So the caderneta gets its
OWN ladder, monotonic-UP, in the fundamentalist house hues the user's
monotonic sheets wear (salmon -> creme -> sage -> blue, the LPA/RPA
family -- darker/cooler = better).

MONTHLY YIELD -- 6 bands (own design, anchored on the poupança RULES
the numbers hang from: 0,5% a.m. + TR while Selic > 8,5% a.a., 70% da
Selic + TR below; the two regimes meet at ~0,5% -- 70% of 8,5/12):

    X <= 0.15        -> #F4A7A3 (salmon)  text: black  "Quase nada"
    0.15 < X <= 0.30 -> #FCE8B2 (creme)   text: black  "Muito baixo"
    0.30 < X <= 0.45 -> #FCE8B2 (creme)   text: black  "Baixo"
    0.45 < X <= 0.60 -> #CDE7C9 (sage)    text: black  "Normal"
    0.60 < X <= 0.70 -> #CDE7C9 (sage)    text: black  "Bom"
    X > 0.70         -> #BFD4F2 (blue)    text: black  "Cheia"

  (the whole synced history, 175 months, spans 0,12-0,76: the salmon
  floor is the 2020-21 Selic-2% era -- 70% x 2/12 = 0,12; the sage
  bands are the 0,5% + TR old-rule and the 70%-of-high-Selic yields;
  the blue tail is the TR-positive months of the old rule, 0,76 max.)

ACCUMULATED 12M -- 6 bands (own design; the synced history spans
0,51-8,10):

    X <= 1.0         -> #F4A7A3 (salmon)  text: black  "Quase nada"
    1.0 < X <= 3.0   -> #FCE8B2 (creme)   text: black  "Muito baixo"
    3.0 < X <= 5.0   -> #FCE8B2 (creme)   text: black  "Baixo"
    5.0 < X <= 6.5   -> #CDE7C9 (sage)    text: black  "Normal"
    6.5 < X <= 8.0   -> #CDE7C9 (sage)    text: black  "Bom"
    X > 8.0          -> #BFD4F2 (blue)    text: black  "Cheia"

  (the 2020-22 low-Selic years bottomed at ~0,5-3,5; the current
  high-Selic cycle pays ~8 -- the blue tail. Like the inflation
  module, a year-to-date at ANY month depth reads the 12-month edges
  scaled by N/12 -- one pace, every window.)

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are PERCENT numbers (0.67 == 0,67%, the DB
form the DDM poupança observations carry).

Functions (mirror dpa.py):
  - poupanca_mes_range_color(value)              -> {"bg","color","range"}
  - poupanca_mes_range_label(value)
  - poupanca_mes_distribution(values)
  - poupanca_acum_range_color(value, months=12)  -> scaled-edge ladder
  - poupanca_acum_range_label(value, months=12)
  - poupanca_acum_distribution(values, months=12)
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, verdict) -- lo strict
# (lo < X), hi inclusive (X <= hi); None = open (-inf / +inf). The
# LABEL is built from the edges + verdict (one builder, so a scaled
# N-month window reads ITS OWN edges, never the 12-month ones).
Band = tuple[Optional[float], Optional[float], str, str, str]

_MES: list[Band] = [
    (None,  0.15,  "#F4A7A3", "#000", "Quase nada"),
    (0.15,  0.30,  "#FCE8B2", "#000", "Muito baixo"),
    (0.30,  0.45,  "#FCE8B2", "#000", "Baixo"),
    (0.45,  0.60,  "#CDE7C9", "#000", "Normal"),
    (0.60,  0.70,  "#CDE7C9", "#000", "Bom"),
    (0.70,  None,  "#BFD4F2", "#000", "Cheia"),
]

_ACUM: list[Band] = [
    (None,  1.0,   "#F4A7A3", "#000", "Quase nada"),
    (1.0,   3.0,   "#FCE8B2", "#000", "Muito baixo"),
    (3.0,   5.0,   "#FCE8B2", "#000", "Baixo"),
    (5.0,   6.5,   "#CDE7C9", "#000", "Normal"),
    (6.5,   8.0,   "#CDE7C9", "#000", "Bom"),
    (8.0,   None,  "#BFD4F2", "#000", "Cheia"),
]


def _pt(v: float) -> str:
    """PT-BR one-to-three-decimal edge: 0.15\u2192'0,15' \u00b7 8.0\u2192'8,0'
    \u00b7 0.8125\u2192'0,813' \u00b7 0.0\u2192'0'."""
    if v == 0:
        return "0"
    s = f"{float(v):.3f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s.replace(".", ",")


def _label(band: Band) -> str:
    """The band's label from its OWN edges + verdict (the scaled windows
    read their own edges: a 3-month 'Bom' band says its 3-month edges,
    never the 12-month ones)."""
    lo, hi, _bg, _color, verdict = band
    if lo is None:
        return f"X \u2264 {_pt(hi)} \u2014 {verdict}"
    if hi is None:
        return f"X > {_pt(lo)} \u2014 {verdict}"
    return f"{_pt(lo)} < X \u2264 {_pt(hi)} \u2014 {verdict}"


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def _lookup(bands: list[Band], value: float | None) -> dict:
    """First-match-wins walk; the matched band's OWN label returns."""
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}
    for band in bands:
        if _matches(v, band[0], band[1]):
            return {"bg": band[2], "color": band[3], "range": _label(band)}
    return {"bg": "", "color": "", "range": "-"}


def _scaled(bands: list[Band], months: int) -> list[Band]:
    """The accumulated table scaled to an N-month window (edges x N/12).

    months=12 is the table UNCHANGED; a YTD at month N reads its own
    pace (the same math the inflation module carries -- the user's
    "1 to 12 months" check).
    """
    n = 12 if not isinstance(months, (int, float)) or months <= 0 else months
    if n == 12:
        return bands
    # [v2.0.8] round(lo * n / 12, 9) — the float-dust fix (the external
    # review round's finding): the raw product left binary dust
    # (0.1 * 1 / 12 == 0.09999999999999999), so a value sitting EXACTLY
    # on a scaled edge (0.1 at months=1) landed one band off — the
    # monthly ladder gave it a different color than the accumulated
    # ladder at its own depth. IPCA prints two decimals and hits these
    # round edges all the time.
    return [
        (None if lo is None else round(lo * n / 12.0, 9),
         None if hi is None else round(hi * n / 12.0, 9),
         bg, color, verdict)
        for (lo, hi, bg, color, verdict) in bands
    ]


# ── monthly (own design) ────────────────────────────────────────────────────
def poupanca_mes_range_color(value: float | None) -> dict:
    """Monthly yield -> {"bg", "color", "range"}.

    Values are PERCENT numbers (0.67 == 0.67%), the DB form.
    """
    return _lookup(_MES, value)


def poupanca_mes_range_label(value: float | None) -> str:
    """'0,45 < X ≤ 0,60 — Normal' / '-' for None / unparseable."""
    return poupanca_mes_range_color(value)["range"]


def poupanca_mes_distribution(values: list[float | None]) -> list[dict]:
    """Distribution across the 6 monthly bands (ALL bands, count=0 kept)."""
    buckets = [
        {"range": _label(b), "count": 0, "color": b[2], "text_color": b[3]}
        for b in _MES
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, b in enumerate(_MES):
            if _matches(v, b[0], b[1]):
                buckets[i]["count"] += 1
                break
    return buckets


# ── accumulated (own design; scaled to N months on demand) ──────────────────
def poupanca_acum_range_color(value: float | None, months: int = 12) -> dict:
    """N-month accumulated yield -> {"bg", "color", "range"}.

    months=12 is the 12-month table VERBATIM; months=N scales every
    edge by N/12 so a YTD at ANY month depth reads its own pace.
    Values are PERCENT numbers (7.94 == 7.94%).
    """
    return _lookup(_scaled(_ACUM, months), value)


def poupanca_acum_range_label(value: float | None, months: int = 12) -> str:
    """'6,5 < X ≤ 8,0 — Bom' at months=12 | the scaled form at N."""
    return poupanca_acum_range_color(value, months)["range"]


def poupanca_acum_distribution(values: list[float | None],
                               months: int = 12) -> list[dict]:
    """Distribution across the 6 accumulated bands at the given depth."""
    table = _scaled(_ACUM, months)
    buckets = [
        {"range": _label(b), "count": 0, "color": b[2], "text_color": b[3]}
        for b in table
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, b in enumerate(table):
            if _matches(v, b[0], b[1]):
                buckets[i]["count"] += 1
                break
    return buckets


# Convenience: the two tables as (label, bg, text_color) tuples.
MES_ALL_RANGES: list[tuple[str, str, str]] = [
    (_label(b), b[2], b[3]) for b in _MES
]
ACUM_ALL_RANGES: list[tuple[str, str, str]] = [
    (_label(b), b[2], b[3]) for b in _ACUM
]
