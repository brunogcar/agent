"""skills/_colors/juros.py -- Interest-rate (Selic/Meta Selic/CDI) color scheme.

[v2.0.7] The user's proposal ("i think same color scheme can be applied
to juros as selic and cdi as well, check viability and if its fair"),
checked and applied: the inflation ACCUMULATED-12M sheet
(upload/acumulado_12m-igpm_ipca_inpc.png) reads RATE LEVELS (% a.a.)
surprisingly well, because its band seams land exactly where Brazil's
Selic changed regimes:

    X < 0           -> #D9A0A0  "Negativa"    (defensive; never in practice)
    0 <= X <= 1.2   -> #1148C8  "Quase zero"
    1.2 < X <= 2.4  -> #5B8BE0  "Muito baixa"  (2020-21's 2% trough)
    2.4 < X <= 3.6  -> #CDD2F0  "Muito baixa"
    3.6 < X <= 4.8  -> #2E7D1E  "Baixa"       (2018-19's 4.25-4.5 trough)
    4.8 < X <= 6.0  -> #7CB96A  "Baixa"
    6.0 < X <= 7.2  -> #D6E8D0  "Neutra"      (the neutral-rate corridor)
    7.2 < X <= 8.4  -> #F5F500  "Moderada"
    8.4 < X <= 9.6  -> #B89B0A  "Moderada"
    9.6 < X <= 10.8 -> #F7D354  "Elevada"      (2013's 9.75-10.5 tightening)
    10.8 < X <= 12.0 -> #FAF0C8 "Elevada"
    X > 12.0        -> #F70D0D  "Muito elevada" (2015-16's 14.75 + the
                                                 2023-26 restrictive cycle)

THE VIABILITY VERDICT (asked: "check viability and if its fair"):
VIABLE AS A POLICY-STANCE READ, with the caveat recorded — the hues
read the Copom's STANCE (how loose/restrictive the rate level is), not
a saver's income: for a CDI holder a 14.9% red band is the golden era
of fixed income, for a debtor it is a squeeze. The ladder says
"extremely restrictive vs neutral", which is the honest macro read
(the 2020-21 blues are exactly the ultra-loose cycle; ~6-7% is where
every neutral-rate estimate for Brazil sits — the pale green band; the
reds are the two double-digit cycles the series carries, 2015-16 and
2023-26). The current 13.65-14.9% cycle reads red — consistent with a
stance well above neutral. The Juros section descriptions carry this
reading note so the chips never get misread as "bad year for savings".

Same band table, same hues and edges as the inflation accumulated
sheet VERBATIM (the user's same-scheme ask); only the verdict WORDS
are juros' own. Values are PERCENT numbers, % a.a. levels (13.65 ==
13.65% a.a. — the DDM juros observations' storage form). Rates are
LEVELS, not acumulados — the ladder applies to any of the three series
windows (month value, media no ano, media 12m) unchanged.

Boundaries follow the sheets' own semantics (inflation.py's matcher):
band 1 is the open negative side ("X < 0", strictly below zero), band
2 carries the zero itself ("0 <= X <= 1,2"), every band above is the
house (lo < X <= hi], first match wins. The label words repeat across
adjacent bands (the price palette's own pattern — "Média", "Premium")
— for a level ladder the pair reads as one zone in two steps.

Functions (mirror dpa.py):
  - juros_range_color(value)     -> {"bg", "color", "range"}
  - juros_range_label(value)     -> "6,0 < X ≤ 7,2 — Neutra"
  - juros_distribution(values)   -> [{"range", "count", "color",
                                      "text_color"}, ...]
"""
from __future__ import annotations

from typing import Optional

# Each entry: (lo, hi, bg_color, text_color, verdict) -- lo strict
# (lo < X), hi inclusive (X <= hi); None = open (-inf / +inf). The
# LABEL is built from the edges + verdict (the inflation module's
# builder — one convention across the macro family).
Band = tuple[Optional[float], Optional[float], str, str, str]

_RANGES: list[Band] = [
    (None,  0.0,   "#D9A0A0", "#000", "Negativa"),
    (0.0,   1.2,   "#1148C8", "#fff", "Quase zero"),
    (1.2,   2.4,   "#5B8BE0", "#fff", "Muito baixa"),
    (2.4,   3.6,   "#CDD2F0", "#000", "Muito baixa"),
    (3.6,   4.8,   "#2E7D1E", "#fff", "Baixa"),
    (4.8,   6.0,   "#7CB96A", "#000", "Baixa"),
    (6.0,   7.2,   "#D6E8D0", "#000", "Neutra"),
    (7.2,   8.4,   "#F5F500", "#000", "Moderada"),
    (8.4,   9.6,   "#B89B0A", "#fff", "Moderada"),
    (9.6,   10.8,  "#F7D354", "#000", "Elevada"),
    (10.8,  12.0,  "#FAF0C8", "#000", "Elevada"),
    (12.0,  None,  "#F70D0D", "#fff", "Muito elevada"),
]


def _pt(v: float) -> str:
    """PT-BR one-to-three-decimal edge: 1.2→'1,2' · 12.0→'12,0' ·
    6.75→'6,75' · 0.0→'0'."""
    if v == 0:
        return "0"
    s = f"{float(v):.3f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s.replace(".", ",")


def _label(band: Band) -> str:
    """The band's label from its own edges + verdict (the sheet's
    wording: band 1 'X < 0', band 2 '0 ≤ X ≤ …')."""
    lo, hi, _bg, _color, verdict = band
    if lo is None:
        return f"X < {_pt(hi)} \u2014 {verdict}"
    if hi is None:
        return f"X > {_pt(lo)} \u2014 {verdict}"
    if lo == 0:
        return f"0 \u2264 X \u2264 {_pt(hi)} \u2014 {verdict}"
    return f"{_pt(lo)} < X \u2264 {_pt(hi)} \u2014 {verdict}"


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """The sheets' boundary semantics (inflation.py's matcher): band 1
    is strictly below zero, band 2 carries the zero, the rest is the
    house (lo < X <= hi]."""
    if lo is None:
        return value < hi            # band 1 — strictly below zero
    if lo == 0:
        return value <= hi           # band 2 — the zero rides here
    if hi is None:
        return value > lo            # the last band — the open top
    return lo < value <= hi


def juros_range_color(value: float | None) -> dict:
    """Rate level (% a.a.) -> {"bg", "color", "range"}.

    Values are PERCENT numbers (13.65 == 13.65% a.a.), the DB form.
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


def juros_range_label(value: float | None) -> str:
    """'6,0 < X ≤ 7,2 — Neutra' / '-' for None / unparseable."""
    return juros_range_color(value)["range"]


def juros_distribution(values: list[float | None]) -> list[dict]:
    """Distribution across the 12 rate bands (ALL bands, count=0 kept)."""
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


# Convenience: all 12 bands as (label, bg, text_color) tuples.
ALL_RANGES: list[tuple[str, str, str]] = [
    (_label(b), b[2], b[3]) for b in _RANGES
]


# [v2.2.0.10] THE DAILY TWIN — the same 12 bands and hues at the DAILY
# rate scale (% a.d., the SGS série 12 storage form): every edge is the
# annual ladder's own edge ÷ 252 (the base the annualization rides), so
# a daily read lands in the SAME stance band its annualized value would
# — but the chip's own label names the DAILY edges ("0,0381 < X ≤
# 0,0429 — Elevada"), so a % a.d. read can never masquerade as % a.a.
# (the user's ask: the CDI diário KPI/table read wears a scheme of its
# own, distinct from the annual read's).
def _pt_daily(v: float) -> str:
    """PT-BR up-to-4-decimal edge: 0.0048→'0,0048' · 0.0333→'0,0333' ·
    0.0→'0'."""
    if v == 0:
        return "0"
    s = f"{float(v):.4f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return s.replace(".", ",")


_DAILY_RANGES: list[Band] = [
    # (annual edge) / 252 — the daily equivalents, 4 decimals.
    (None,   0.0,     "#D9A0A0", "#000", "Negativa"),
    (0.0,    0.0048,  "#1148C8", "#fff", "Quase zero"),
    (0.0048, 0.0095,  "#5B8BE0", "#fff", "Muito baixa"),
    (0.0095, 0.0143,  "#CDD2F0", "#000", "Muito baixa"),
    (0.0143, 0.0190,  "#2E7D1E", "#fff", "Baixa"),
    (0.0190, 0.0238,  "#7CB96A", "#000", "Baixa"),
    (0.0238, 0.0286,  "#D6E8D0", "#000", "Neutra"),
    (0.0286, 0.0333,  "#F5F500", "#000", "Moderada"),
    (0.0333, 0.0381,  "#B89B0A", "#fff", "Moderada"),
    (0.0381, 0.0429,  "#F7D354", "#000", "Elevada"),
    (0.0429, 0.0476,  "#FAF0C8", "#000", "Elevada"),
    (0.0476, None,    "#F70D0D", "#fff", "Muito elevada"),
]


def _label_daily(band: Band) -> str:
    lo, hi, _bg, _color, verdict = band
    if lo is None:
        return f"X < {_pt_daily(hi)} \u2014 {verdict}"
    if hi is None:
        return f"X > {_pt_daily(lo)} \u2014 {verdict}"
    if lo == 0:
        return f"0 \u2264 X \u2264 {_pt_daily(hi)} \u2014 {verdict}"
    return f"{_pt_daily(lo)} < X \u2264 {_pt_daily(hi)} \u2014 {verdict}"


def juros_daily_range_color(value: float | None) -> dict:
    """DAILY rate level (% a.d., e.g. 0.0503 == 0,0503% a.d.) →
    {"bg", "color", "range"} — the annual ladder's own stance bands at
    the ÷252 scale (same hues, same verdicts, daily-named edges).

    [v2.2.0.11] deepseek 2 — THE BOUNDARY STRADDLE IS DEAD: the chip no
    longer matches the RAW daily value against the daily edges (a daily
    value sitting exactly on an edge — BCB publishes 4-decimal dailies,
    the edges are annual÷252 rounded — could read ONE band while its
    compounded annual twin read the NEXT; the review's "same rate, two
    chips, on the same page"). The BAND is resolved on the value's
    compounded annualization (the same (1+d/100)^252-1 fold the macro
    service's tooltips carry) against the ANNUAL ladder, and the answer
    is the DAILY twin at the SAME INDEX — the two ladders are parallel
    by construction, so the daily read and the annual read can never
    disagree, at an edge or anywhere else."""
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}
    # the compounded annualized twin (base 252) — the macro service's
    # own _annualize fold, kept local so the module stays self-contained.
    annual = ((1.0 + v / 100.0) ** 252 - 1.0) * 100.0
    for i, band in enumerate(_RANGES):
        if _matches(annual, band[0], band[1]):
            daily = _DAILY_RANGES[i]
            return {"bg": daily[2], "color": daily[3],
                    "range": _label_daily(daily)}
    return {"bg": "", "color": "", "range": "-"}


ALL_DAILY_RANGES: list[tuple[str, str, str]] = [
    (_label_daily(b), b[2], b[3]) for b in _DAILY_RANGES
]
