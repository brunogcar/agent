"""skills/_colors/inflation.py -- Inflation (IGP-M/IPCA/INPC) color scheme.

[v2.0.7] The user's Google-Sheets conditional formatting for the price
indices, VERBATIM from the two uploaded sheets:

  - upload/mes-igpm_ipca_inpc.png            -- MONTHLY variation
  - upload/acumulado_12m-igpm_ipca_inpc.png   -- ACCUMULATED 12 MONTHS

Two separate rules (the user drew them separately on purpose -- the
ask: "notice there is difference between monthly and acumulated for 12
months"): the monthly ladder reads each MONTH's variation, the
accumulated ladder reads the 12-month window. The user asked to "check
for br realities if those are fair and the math from 1 to 12 months
match" -- both checked and recorded below.

MONTHLY -- 12 bands (upload/mes-igpm_ipca_inpc.png):

    X < 0          -> #E8B4B0 (pale salmon)      text: black
    0 <= X <= 0.1  -> #1F4EBE (strong blue)      text: white
    0.1 < X <= 0.2 -> #5B7FDB (medium blue)      text: white
    0.2 < X <= 0.3 -> #9FB6EC (light blue)       text: black
    0.3 < X <= 0.4 -> #3A7A2A (dark green)       text: white
    0.4 < X <= 0.5 -> #7CBB6A (medium green)     text: black
    0.5 < X <= 0.6 -> #C7DFC2 (pale green)      text: black
    0.6 < X <= 0.7 -> #FFEE00 (bright yellow)   text: black
    0.7 < X <= 0.8 -> #E3B733 (amber)            text: black
    0.8 < X <= 0.9 -> #E7DCA8 (tan)              text: black
    0.9 < X <= 1.0 -> #F2EBCD (pale cream)       text: black
    X > 1.0        -> #EE1111 (bright red)       text: white

ACCUMULATED 12M -- 12 bands (upload/acumulado_12m-igpm_ipca_inpc.png):

    X < 0           -> #D9A0A0 (dusty pink)      text: black
    0 <= X <= 1.2   -> #1148C8 (dark blue)       text: white
    1.2 < X <= 2.4  -> #5B8BE0 (medium blue)     text: white
    2.4 < X <= 3.6  -> #CDD2F0 (light blue)      text: black
    3.6 < X <= 4.8  -> #2E7D1E (dark green)       text: white
    4.8 < X <= 6.0  -> #7CB96A (medium green)    text: black
    6.0 < X <= 7.2  -> #D6E8D0 (pale green)      text: black
    7.2 < X <= 8.4  -> #F5F500 (bright yellow)   text: black
    8.4 < X <= 9.6  -> #B89B0A (olive gold)      text: white
    9.6 < X <= 10.8 -> #F7D354 (amber)           text: black
    10.8 < X <= 12.0 -> #FAF0C8 (pale cream)    text: black
    X > 12.0        -> #F70D0D (bright red)      text: white

THE MATH CHECK (asked: "the math from 1 to 12 months match" -- it
matches, EXACTLY): every accumulated-sheet edge is precisely 12x the
monthly-sheet edge -- 0.1*12=1.2, 0.2*12=2.4, ..., 1.0*12=12.0. The
sheets are the SAME ladder drawn twice, once per month, once per year,
so an N-month accumulation reads honestly against the monthly edges x N:
inflation_acum_range_color(value, months=N) scales the accumulated
edges by N/12 (== the monthly edges x N) and REBUILDS the band label
from the scaled edges, and months=12 reproduces the accumulated sheet
verbatim. A March YTD of 1.92% (0.64%/month pace) reads "Elevada" on
the 3-month bands exactly the way a 12m 7.7% would on the 12-month
bands -- one reading per pace, window depth never changes the verdict.
(The scale is LINEAR, like the sheets; the true compound YTD of a
0.33%/month pace differs from 3x0.33 by second-order dust the bands
don't resolve.)

THE FAIRNESS CHECK (asked: "check for br realities if those are fair"
-- assessed FAIR as drawn, with the reads recorded):

  - monthly dark green (0.3-0.4%) is the Copom target pace -- 3% a.a.
    compounds to ~0.25%/month, the sage/dark-green seam; IGP-M and INPC
    pace around it. month_value in the DB is the percent form (0.33).
  - the blues below are DISINFLATION pressure (not "good low"): a
    0.1% IPCA month was 2023-24's target-overshoot disinflation, and
    salmon < 0 is the deflation/IGP-M-trough read (-1.16 was out/2026).
  - the accumulated greens (3.6-7.2%) are "Brazil normal": every recent
    IPCA year (2022 5.79 / 2023 4.62 / 2024 4.83) lands there; the
    tolerance ceiling (4.5%) sits inside the dark green band. The
    blues read below-the-center (2.4-3.6 holds the 3% center), NOT
    unambiguously good -- for a saver low inflation is great, for the
    target symmetric misses matter; kept as drawn.
  - red > 12% (accumulated) carries the IGP-M extremes: 2021-22's
    12m peaked in the 20s; red > 1% (monthly) carries out/2026's 2.73
    IGP-M. The 37% historical IGP-M 12m max stays inside the open red
    band -- the sheet is wide enough for the whole DB range.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins (Google-Sheets top-down rule order). Values are
PERCENT numbers (0.42 == 0.42% -- the DB/storage form the DDM
inflation observations carry), NOT fractions.

Functions (mirror dpa.py):
  - inflation_mes_range_color(value)              -> {"bg","color","range"}
  - inflation_mes_range_label(value)              -> "0,3 < X ≤ 0,4 — Na meta"
  - inflation_mes_distribution(values)            -> [{"range","count",
                                                        "color","text_color"},…]
  - inflation_acum_range_color(value, months=12)  -> scaled-edge ladder
  - inflation_acum_range_label(value, months=12)
  - inflation_acum_distribution(values, months=12)

The range labels carry the VERDICT suffix (" — Na meta") -- the house
convention since v2.0.2 ("besides just saying on tooltip — Faixa … say
like heatmap, if its fair, cheap, low, etc just a simple thing").
"""
from __future__ import annotations

from typing import Optional


# Each entry: (lo, hi, bg_color, text_color, verdict) -- lo strict
# (lo < X), hi inclusive (X <= hi); None = open (-inf / +inf). The
# LABEL is built from the edges + verdict (one builder, so a scaled
# N-month window reads ITS OWN edges, never the 12-month ones).
Band = tuple[Optional[float], Optional[float], str, str, str]

_MES: list[Band] = [
    (None,  0.0,   "#E8B4B0", "#000", "Defla\u00e7\u00e3o"),
    (0.0,   0.1,   "#1F4EBE", "#fff", "Quase zero"),
    (0.1,   0.2,   "#5B7FDB", "#fff", "Muito baixa"),
    (0.2,   0.3,   "#9FB6EC", "#000", "Baixa"),
    (0.3,   0.4,   "#3A7A2A", "#fff", "Na meta"),
    (0.4,   0.5,   "#7CBB6A", "#000", "Saud\u00e1vel"),
    (0.5,   0.6,   "#C7DFC2", "#000", "Normal"),
    (0.6,   0.7,   "#FFEE00", "#000", "Elevada"),
    (0.7,   0.8,   "#E3B733", "#000", "Acima do normal"),
    (0.8,   0.9,   "#E7DCA8", "#000", "Alta"),
    (0.9,   1.0,   "#F2EBCD", "#000", "No limite"),
    (1.0,   None,  "#EE1111", "#fff", "Muito alta"),
]

_ACUM: list[Band] = [
    (None,  0.0,   "#D9A0A0", "#000", "Defla\u00e7\u00e3o"),
    (0.0,   1.2,   "#1148C8", "#fff", "Quase zero"),
    (1.2,   2.4,   "#5B8BE0", "#fff", "Muito baixa"),
    (2.4,   3.6,   "#CDD2F0", "#000", "Baixa"),
    (3.6,   4.8,   "#2E7D1E", "#fff", "Na meta"),
    (4.8,   6.0,   "#7CB96A", "#000", "Saud\u00e1vel"),
    (6.0,   7.2,   "#D6E8D0", "#000", "Normal"),
    (7.2,   8.4,   "#F5F500", "#000", "Elevada"),
    (8.4,   9.6,   "#B89B0A", "#fff", "Acima do normal"),
    (9.6,   10.8,  "#F7D354", "#000", "Alta"),
    (10.8,  12.0,  "#FAF0C8", "#000", "No limite"),
    (12.0,  None,  "#F70D0D", "#fff", "Muito alta"),
]


def _pt(v: float) -> str:
    """PT-BR one-to-three-decimal edge: 0.1→'0,1' · 12.0→'12,0' ·
    1.625→'1,625' · 0.0→'0' (the sheet's own forms)."""
    if v == 0:
        return "0"
    s = f"{float(v):.3f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s.replace(".", ",")


def _label(band: Band) -> str:
    """The band's label from its OWN edges + verdict (the scaled windows
    read their own edges: a 3-month 'Na meta' band says '1,2 < X ≤ 1,5',
    never the 12-month '3,6 < X ≤ 4,8')."""
    lo, hi, _bg, _color, verdict = band
    if lo is None:
        return f"X < {_pt(hi)} \u2014 {verdict}"
    if hi is None:
        return f"X > {_pt(lo)} \u2014 {verdict}"
    if lo == 0:
        return f"0 \u2264 X \u2264 {_pt(hi)} \u2014 {verdict}"
    return f"{_pt(lo)} < X \u2264 {_pt(hi)} \u2014 {verdict}"


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """The sheets' own boundary semantics (the Google-Sheets rule
    order): band 1 is the open negative side — "X < 0", deflation is
    STRICTLY below zero, the zero itself belongs to band 2 ("between 0
    and 0,1" — the sheet's inclusive form); every band above is the
    house (lo < X <= hi]."""
    if lo is None:
        return value < hi            # band 1 — strictly below zero
    if lo == 0:
        return value <= hi           # band 2 — the zero rides here
    if hi is None:
        return value > lo            # the last band — the open top
    return lo < value <= hi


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

    months=12 returns the table UNCHANGED (the sheet verbatim);
    months=1 equals the monthly edges. Non-positive / nonsense months
    clamp to 12 (the sheet's own window). The verdict words ride their
    bands -- a 3-month YTD at the "Na meta" pace reads "Na meta", on
    the 3-month edges.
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


# ── monthly (the mes sheet) ────────────────────────────────────────────────
def inflation_mes_range_color(value: float | None) -> dict:
    """Monthly variation -> {"bg", "color", "range"}.

    Values are PERCENT numbers (0.42 == 0.42%), the DB form.
    """
    return _lookup(_MES, value)


def inflation_mes_range_label(value: float | None) -> str:
    """'0,3 < X ≤ 0,4 — Na meta' / '-' for None / unparseable."""
    return inflation_mes_range_color(value)["range"]


def inflation_mes_distribution(values: list[float | None]) -> list[dict]:
    """Distribution across the 12 monthly bands (ALL bands, count=0 kept)."""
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


# ── accumulated (the 12m sheet; scaled to N months on demand) ──────────────
def inflation_acum_range_color(value: float | None, months: int = 12) -> dict:
    """N-month accumulated variation -> {"bg", "color", "range"}.

    months=12 is the accumulated sheet VERBATIM; months=N scales every
    edge by N/12 (== the monthly edges x N -- the sheets' own math) and
    the label reads the scaled edges, so a year-to-date at ANY month
    depth reads at its own pace. Values are PERCENT numbers (4.63 ==
    4.63%).
    """
    return _lookup(_scaled(_ACUM, months), value)


def inflation_acum_range_label(value: float | None, months: int = 12) -> str:
    """'3,6 < X ≤ 4,8 — Na meta' at months=12 / the scaled form at N."""
    return inflation_acum_range_color(value, months)["range"]


def inflation_acum_distribution(values: list[float | None],
                               months: int = 12) -> list[dict]:
    """Distribution across the 12 accumulated bands at the given depth."""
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
