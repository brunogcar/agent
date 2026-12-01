"""skills/_colors/multiples.py -- Multiples + per-share color schemes.

[WebUI v2.0.3] The user's Google-Sheets conditional formatting for the
MULTIPLES family (the six uploads of the round — one ladder per sheet,
translated verbatim):

  - upload/pl-psr.png                -> P/L + PSR          (pl_psr)
  - upload/p_vp-p_ev-p_divida_bruta-  -> P/VP · P/EV · P/Dívida Bruta ·
    p_ativos-p_passivos.png             P/Ativos · P/Passivos (pvp)
  - upload/vpa-p_ebit-p_ebitda-      -> VPA · P/EBIT · P/EBITDA ·
    ev_ebit-ev_ebitda.png               EV/EBIT · EV/EBITDA   (ebit_ebitda)
  - upload/dl_ebit-dl_ebitda.png     -> DL/EBIT + DL/EBITDA (dl_ebitda)
  - upload/lpa.png                   -> LPA                 (lpa)

[WebUI v2.0.4] The completion round — four more ladders:

  - upload/p_capital_giro.png        -> P/Capital de Giro   (p_cg)
  - P/FCO + P/FCF (the user's "you know how i did lots of color
    schemes, so you have idea" — designed on the P/L hill shape, each
    with its own fair-value corridor: P/FCO tops at 6–10, P/FCF at
    10–20, both straight from each metric's own interpretation note)
  - RPA (Receita por Ação, the per-share R$ ladder the overview's
    Valores por Ação RPA row + the Per-share table's RPA row wear —
    the LPA.png shape scaled to receita-por-ação magnitudes)

The p_capital_giro sheet is the SAME 7-band hill as P/L (≤0 salmon ·
0–1 creme · 1–5 sage · 5–10 BLUE · 10–20 sage · 20–30 creme · ≥30
pink) — kept verbatim as drawn.

The user's reading of the first four (the "first it gets better, then
it gets worse" shape the message spelled out): these are HILL scales —
NOT monotonic. A P/L of 7 is not "cheaper is better all the way": very
low multiples read as suspicion (value trap, one-off earnings, tiny
equity), the mid band is the fair-value hill, the tail is expensive.
The blue band is the hill's top on every scheme:

  pl_psr      (P/L, PSR):    ≤0 salmon · 0–1 creme · 1–5 sage ·
                             5–10 BLUE · 10–20 sage · 20–30 creme ·
                             ≥30 pink
  pvp         (P/VP, P/EV,   ≤0 red · 0–1 creme · 1–2 sage · 2–3 BLUE ·
              P/DB,          3–4 sage · 4–6 creme · ≥6 pink
              P/Ativos,
              P/Passivos)
  ebit_ebitda (VPA, P/EBIT,  ≤0 salmon · 0–2 creme · 2–4 sage ·
              P/EBITDA,      4–6 BLUE · 6–8 sage · 8–10 creme · ≥10 pink
              EV/EBIT,
              EV/EBITDA)
  dl_ebitda   (DL/EBIT,      ≤0 salmon · 0–1,5 BLUE · 1,5–3,5 sage ·
              DL/EBITDA)     3,5–5,5 creme · ≥5,5 pink
  lpa         (LPA):         ≤0 red · 0–0,5 pink · 0,5–1 creme ·
                             1–2 sage · ≥2 blue

FAIRNESS CHECK (the user asked "check if those values are fair" —
assessed at delivery, kept as drawn):

  - P/L: FAIR — the 5–10 blue matches the B3 corridor (ibovespa's
    historical P/L hovers 8–12); ≤0 salmon = prejuízo; <1 creme reads
    the value-trap warning; ≥30 pink = the speculative tail. Textbook.
  - PSR on the P/L ladder: ACCEPTABLE with a caveat — B3 PSRs run
    1–3, so the 5–10 blue band rarely fires for PSR (a PSR of 6 is
    pricey, not prime). Kept as the user drew it (one sheet, one
    ladder); the tooltip carries the range so the reading stays
    honest. NOTE: banks/utilities with tiny PSRs land "green" —
    sector-relative reads still beat any absolute band.
  - P/VP family: FAIR — 2–3 as the fair-value hill is the classic
    Graham-descendant band; <1 flags distress-or-cheap (check ROE);
    ≥6 pink is the bubble tail. P/EV on the same ladder skews low
    (P/EV < 1 is normal for net-debt companies) — kept per sheet.
  - ebit_ebitda family: FAIR for the four multiples — 4–6 blue is the
    B3 operating-multiple corridor (EV/EBITDA ~6 for the index);
    8–10 creme + ≥10 pink is the expensive tail; 0–2 creme carries the
    same value-trap caution as P/L < 1. VPA on this ladder: kept as
    the user drew it, with the recorded caveat that VPA is an ABSOLUTE
    R$-per-share figure — a 58 VPA (PETR4) paints pink while a 4
    post-split VPA paints blue; the number reflects share count, not
    quality. P/VPA (the pvp ladder) carries the fair-value reading.
  - DL/EBIT · DL/EBITDA: FAIR — 0–1,5 blue · 1,5–3,5 sage is the
    standard "up to 3x net debt in EBITDA" credit band; ≥5,5 pink is
    the leverage red flag. The <0 salmon carries BOTH cases the ratio
    can be negative: net cash (caixa > dívida — arguably great) and
    EBIT negativo (definitely bad) — kept as drawn; the tooltip says
    which is which.
  - LPA: FAIR — monotonically better; ≤0 red = prejuízo; ≥2 blue =
    strong per-share earnings.

[WebUI v2.0.4] FAIRNESS CHECK on the four new ladders (assessed at
delivery, kept as drawn/designed):

  - P/CG (upload/p_capital_giro.png): FAIR — the sheet is the same
    7-band hill as P/L, and the reading holds: working capital is an
    annual-flow-sized stock, so 5–10 as the fair-value corridor is the
    P/L corridor's sibling; ≤0 salmon = giro negativo (passivo
    circulante acima do ativo); ≥30 pink = the speculative tail. Kept
    VERBATIM as drawn.
  - P/FCO (designed): FAIR — the hill tops at 6–10, exactly the
    metric's own interpretation note ("<6 cheap · 6–10 fair · 10–15
    expensive · >15 very expensive"). Operating cash flow is stickier
    than earnings, so the corridor sits BELOW P/L's 5–10–ish top
    shifted one band right — same shape, honest bands.
  - P/FCF (designed): FAIR — the hill tops at 10–20, again the
    metric's own note ("<10 cheap · 10–20 fair · 20–30 expensive ·
    >30 very expensive"). FCF carries capex, so the corridor sits
    ABOVE P/FCO's — the ladder encodes that capex drag.
  - RPA (designed): ACCEPTABLE with the LPA/VPA caveat recorded —
    RPA is an ABSOLUTE R$-per-share figure, so the bands reflect
    share count as much as revenue quality (PETR4's R$ 63,10 paints
    "Excelente" the same way its 58,40 VPA painted "Muito caro" —
    both are post-split magnitudes). Scaled off the LPA.png shape
    (≤0 red · 0–15 pink · 15–30 creme · 30–60 sage · ≥60 blue).
    The RBPA-style per-share relatives carry no ladder — only RPA
    (the true receita por ação the ratios mode restores) does.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. All values are the RAW ratios the services carry
(P/L 8.44, DL/EBITDA 0.64, LPA R$ 13.40 — no scaling).

The module also ships the KEY ROUTER the services ride —
multiples_range_color(key, value) maps every ratio key of the five
families to its ladder, and growth_range_color(key, value) routes the
CAGR keys to the margins ladder (upload/Margem-bruta-liquida-ebit-
ebitda.png "also can be applied to (crescimento > receita
líquida-resultado bruto-lucro líquido) and (cagr > ...)").

Functions (mirror margins.py):
  - *_range_color(value)    -> {"bg", "color", "range"}
  - *_range_label(value)     -> "X ≤ 0 — Negativo" / …
  - *_distribution(values)   -> [{"range", "count", "color", "text_color"}, …]
  - multiples_range_color(key, value) -> routed chip dict
  - multiples_chip(key, value)         -> chip dict | None (NaN-safe)
  - growth_range_color(key, value)     -> margins ladder for growth/CAGR keys
"""
from __future__ import annotations

import re
from typing import Optional


# ── Shared machinery (the margins.py contract) ─────────────────────────────

# Each entry: (lo, hi, bg_color, text_color, label) — the dpa.py contract.
#   lo: strict lower bound (lo < X). None means no lower bound (-inf).
#   hi: inclusive upper bound (X <= hi). None means no upper bound (+inf).
_RANGE_T = list[tuple[Optional[float], Optional[float], str, str, str]]


def _matches(value: float, lo: Optional[float], hi: Optional[float]) -> bool:
    """Half-open interval check: (lo is None OR lo < value) AND
    (hi is None OR value <= hi)."""
    if lo is not None and not (lo < value):
        return False
    if hi is not None and not (value <= hi):
        return False
    return True


def _range_color(ranges: _RANGE_T, value: float | None) -> dict:
    """First matching band of ``ranges`` for ``value``
    ({"bg": "", "color": "", "range": "-"} on None/unparseable)."""
    if value is None:
        return {"bg": "", "color": "", "range": "-"}
    try:
        v = float(value)
    except (ValueError, TypeError):
        return {"bg": "", "color": "", "range": "-"}
    for lo, hi, bg, color, label in ranges:
        if _matches(v, lo, hi):
            return {"bg": bg, "color": color, "range": label}
    return {"bg": "", "color": "", "range": "-"}


def _range_label(ranges: _RANGE_T, value: float | None) -> str:
    return _range_color(ranges, value)["range"]


def _distribution(ranges: _RANGE_T, values: list[float | None]) -> list[dict]:
    """Distribution across ``ranges`` (every band listed, count=0 kept)."""
    buckets: list[dict] = [
        {"range": label, "count": 0, "color": bg, "text_color": color}
        for (_, _, bg, color, label) in ranges
    ]
    for value in values:
        if value is None:
            continue
        try:
            v = float(value)
        except (ValueError, TypeError):
            continue
        for i, (lo, hi, _bg, _color, _label) in enumerate(ranges):
            if _matches(v, lo, hi):
                buckets[i]["count"] += 1
                break
    return buckets


# ── 1. P/L + PSR (upload/pl-psr.png) ───────────────────────────────────────
# The hill: 5–10 is the B3 fair-value corridor (blue = the top); very low
# is the value-trap warning; the tail is expensive.
_PL_PSR_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 Preju\u00edzo"),
    (0.0,   1.0,   "#FCE8B2", "#000", "0 < X \u2264 1 \u2014 Muito baixo, desconfie"),
    (1.0,   5.0,   "#C6E0B4", "#000", "1 < X \u2264 5 \u2014 Barato"),
    (5.0,   10.0,  "#B6CFF7", "#000", "5 < X \u2264 10 \u2014 Faixa de valor"),
    (10.0,  20.0,  "#C6E0B4", "#000", "10 < X \u2264 20 \u2014 Razo\u00e1vel"),
    (20.0,  30.0,  "#FCE8B2", "#000", "20 < X \u2264 30 \u2014 Caro"),
    (30.0,  None,  "#F4C7C3", "#000", "X > 30 \u2014 Muito caro"),
]


def pl_psr_range_color(value: float | None) -> dict:
    """P/L / PSR chip ({"bg", "color", "range"})."""
    return _range_color(_PL_PSR_RANGES, value)


def pl_psr_range_label(value: float | None) -> str:
    return _range_label(_PL_PSR_RANGES, value)


def pl_psr_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_PL_PSR_RANGES, values)


# ── 2. P/VP · P/EV · P/Dívida Bruta · P/Ativos · P/Passivos ─────────────────
# (upload/p_vp-p_ev-p_divida_bruta-p_ativos-p_passivos.png) — the hill tops
# at 2–3: the fair-value band for book-value multiples on the B3.
_PVP_RANGES: _RANGE_T = [
    (None,  0.0,   "#E06666", "#000", "X \u2264 0 \u2014 Negativo"),
    (0.0,   1.0,   "#FCE8B2", "#000", "0 < X \u2264 1 \u2014 Muito baixo"),
    (1.0,   2.0,   "#C6E3B5", "#000", "1 < X \u2264 2 \u2014 Barato"),
    (2.0,   3.0,   "#B6CFF5", "#000", "2 < X \u2264 3 \u2014 Faixa de valor"),
    (3.0,   4.0,   "#C6E3B5", "#000", "3 < X \u2264 4 \u2014 Razo\u00e1vel"),
    (4.0,   6.0,   "#FCE8B2", "#000", "4 < X \u2264 6 \u2014 Caro"),
    (6.0,   None,  "#E8B9BC", "#000", "X > 6 \u2014 Muito caro"),
]


def pvp_range_color(value: float | None) -> dict:
    """P/VP / P/EV / P/Dívida Bruta / P/Ativos / P/Passivos chip."""
    return _range_color(_PVP_RANGES, value)


def pvp_range_label(value: float | None) -> str:
    return _range_label(_PVP_RANGES, value)


def pvp_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_PVP_RANGES, values)


# ── 3. VPA · P/EBIT · P/EBITDA · EV/EBIT · EV/EBITDA ────────────────────────
# (upload/vpa-p_ebit-p_ebitda-ev_ebit-ev_ebitda.png) — the hill tops at 4–6:
# the operating-multiple corridor. VPA rides it too (kept as drawn; the
# fairness note above records the absolute-value caveat).
_EBIT_EBITDA_RANGES: _RANGE_T = [
    (None,  0.0,   "#E08B8B", "#000", "X \u2264 0 \u2014 Negativo"),
    (0.0,   2.0,   "#FCE8B2", "#000", "0 < X \u2264 2 \u2014 Muito baixo"),
    (2.0,   4.0,   "#C6E2B5", "#000", "2 < X \u2264 4 \u2014 Barato"),
    (4.0,   6.0,   "#C9D7F8", "#000", "4 < X \u2264 6 \u2014 Faixa de valor"),
    (6.0,   8.0,   "#C6E2B5", "#000", "6 < X \u2264 8 \u2014 Razo\u00e1vel"),
    (8.0,   10.0,  "#FCE8B2", "#000", "8 < X \u2264 10 \u2014 Caro"),
    (10.0,  None,  "#F4C7C3", "#000", "X > 10 \u2014 Muito caro"),
]


def ebit_ebitda_range_color(value: float | None) -> dict:
    """VPA / P/EBIT / P/EBITDA / EV/EBIT / EV/EBITDA chip."""
    return _range_color(_EBIT_EBITDA_RANGES, value)


def ebit_ebitda_range_label(value: float | None) -> str:
    return _range_label(_EBIT_EBITDA_RANGES, value)


def ebit_ebitda_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_EBIT_EBITDA_RANGES, values)


# ── 4. DL/EBIT · DL/EBITDA (upload/dl_ebit-dl_ebitda.png) ───────────────────
# Monotonic (lower = better): blue is the comfortable 0–1,5 leverage
# corridor; the salmon opener carries both negative cases (net cash or
# negative EBIT — the tooltip tells them apart).
_DL_EBITDA_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Negativo (caixa l\u00edq. ou preju\u00edzo)"),
    (0.0,   1.5,   "#C6DBF5", "#000", "0 < X \u2264 1,5 \u2014 Baixa alavancagem"),
    (1.5,   3.5,   "#CDE5CB", "#000", "1,5 < X \u2264 3,5 \u2014 Saud\u00e1vel"),
    (3.5,   5.5,   "#FCEFC7", "#000", "3,5 < X \u2264 5,5 \u2014 Aten\u00e7\u00e3o"),
    (5.5,   None,  "#F2C7C9", "#000", "X > 5,5 \u2014 Endividado"),
]


def dl_ebitda_range_color(value: float | None) -> dict:
    """DL/EBIT / DL/EBITDA chip."""
    return _range_color(_DL_EBITDA_RANGES, value)


def dl_ebitda_range_label(value: float | None) -> str:
    return _range_label(_DL_EBITDA_RANGES, value)


def dl_ebitda_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_DL_EBITDA_RANGES, values)


# ── 5. LPA (upload/lpa.png) ─────────────────────────────────────────────────
# Monotonic (higher = better): red prejuízo opener, blue ≥2 closer.
_LPA_RANGES: _RANGE_T = [
    (None,  0.0,   "#E57373", "#000", "X \u2264 0 \u2014 Preju\u00edzo"),
    (0.0,   0.5,   "#F4C7C3", "#000", "0 < X \u2264 0,50 \u2014 Muito baixo"),
    (0.5,   1.0,   "#FCEFC7", "#000", "0,50 < X \u2264 1,00 \u2014 Baixo"),
    (1.0,   2.0,   "#C6E0B4", "#000", "1,00 < X \u2264 2,00 \u2014 Bom"),
    (2.0,   None,  "#C9DAF8", "#000", "X > 2,00 \u2014 Excelente"),
]


def lpa_range_color(value: float | None) -> dict:
    """LPA (R$ per share) chip."""
    return _range_color(_LPA_RANGES, value)


def lpa_range_label(value: float | None) -> str:
    return _range_label(_LPA_RANGES, value)


def lpa_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_LPA_RANGES, values)


# ── 6. P/Capital de Giro (upload/p_capital_giro.png) ────────────────────────
# [WebUI v2.0.4] The user's sheet, verbatim — the SAME 7-band hill as P/L
# (rule 1's range in the sheet even covers the same family block). The
# blue top at 5–10; the ≤0 salmon = giro negativo (AC < PC).
_P_CG_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 Giro negativo"),
    (0.0,   1.0,   "#FCE8B2", "#000", "0 < X \u2264 1 \u2014 Muito baixo, desconfie"),
    (1.0,   5.0,   "#C6E0B4", "#000", "1 < X \u2264 5 \u2014 Barato"),
    (5.0,   10.0,  "#B6CFF7", "#000", "5 < X \u2264 10 \u2014 Faixa de valor"),
    (10.0,  20.0,  "#C6E0B4", "#000", "10 < X \u2264 20 \u2014 Razo\u00e1vel"),
    (20.0,  30.0,  "#FCE8B2", "#000", "20 < X \u2264 30 \u2014 Caro"),
    (30.0,  None,  "#F4C7C3", "#000", "X > 30 \u2014 Muito caro"),
]


def p_cg_range_color(value: float | None) -> dict:
    """P/Capital de Giro chip (upload/p_capital_giro.png, verbatim)."""
    return _range_color(_P_CG_RANGES, value)


def p_cg_range_label(value: float | None) -> str:
    return _range_label(_P_CG_RANGES, value)


def p_cg_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_P_CG_RANGES, values)


# ── 7. P/FCO (designed — the user's "you have idea" grant) ──────────────────
# The P/L hill shape with the corridor each metric's own interpretation
# note carries: P/FCO < 6 cheap · 6–10 fair · 10–15 expensive · >15 very
# expensive. Cash flow is harder to manipulate than earnings, so a very
# low band still reads as the value-trap warning.
_P_FCO_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 FCO negativo"),
    (0.0,   1.0,   "#FCE8B2", "#000", "0 < X \u2264 1 \u2014 Muito baixo, desconfie"),
    (1.0,   6.0,   "#C6E0B4", "#000", "1 < X \u2264 6 \u2014 Barato"),
    (6.0,   10.0,  "#B6CFF7", "#000", "6 < X \u2264 10 \u2014 Faixa de valor"),
    (10.0,  15.0,  "#C6E0B4", "#000", "10 < X \u2264 15 \u2014 Razo\u00e1vel"),
    (15.0,  25.0,  "#FCE8B2", "#000", "15 < X \u2264 25 \u2014 Caro"),
    (25.0,  None,  "#F4C7C3", "#000", "X > 25 \u2014 Muito caro"),
]


def p_fco_range_color(value: float | None) -> dict:
    """P/FCO chip (the hill tops at 6–10, the metric's own corridor)."""
    return _range_color(_P_FCO_RANGES, value)


def p_fco_range_label(value: float | None) -> str:
    return _range_label(_P_FCO_RANGES, value)


def p_fco_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_P_FCO_RANGES, values)


# ── 8. P/FCF (designed — the user's "you have idea" grant) ──────────────────
# The same hill shape, corridor one octave up: P/FCF < 10 cheap · 10–20
# fair · 20–30 expensive · >30 very expensive. FCF carries capex, so the
# corridor sits above P/FCO's — the ladder encodes that drag.
_P_FCF_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 FCF negativo"),
    (0.0,   2.0,   "#FCE8B2", "#000", "0 < X \u2264 2 \u2014 Muito baixo, desconfie"),
    (2.0,   10.0,  "#C6E0B4", "#000", "2 < X \u2264 10 \u2014 Barato"),
    (10.0,  20.0,  "#B6CFF7", "#000", "10 < X \u2264 20 \u2014 Faixa de valor"),
    (20.0,  30.0,  "#C6E0B4", "#000", "20 < X \u2264 30 \u2014 Razo\u00e1vel"),
    (30.0,  40.0,  "#FCE8B2", "#000", "30 < X \u2264 40 \u2014 Caro"),
    (40.0,  None,  "#F4C7C3", "#000", "X > 40 \u2014 Muito caro"),
]


def p_fcf_range_color(value: float | None) -> dict:
    """P/FCF chip (the hill tops at 10–20, the metric's own corridor)."""
    return _range_color(_P_FCF_RANGES, value)


def p_fcf_range_label(value: float | None) -> str:
    return _range_label(_P_FCF_RANGES, value)


def p_fcf_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_P_FCF_RANGES, values)


# ── 10. EV/Sales (designed — the user's "you have idea" grant) ──────────────
# [WebUI v2.0.5] The EV subtab's ask: "Múltiplos EV table — create color
# scheme to valor column to EV/Sales". PSR's enterprise sibling (the
# same receita denominator, but EV instead of price — lower for net-debt
# companies, higher for net-cash ones). The pl-psr hill shape with the
# corridor at each metric's own note: the table's own reading says
# "Cheap if < 1; expensive if > 3" — so the blue top sits at 1–3, the
# band the P/L ladder's 5–10 note could never give PSR (the 2.0.3
# caveat relaxes here: the hill was re-scaled to EV/Sales magnitudes,
# which is exactly what the "cheap if < 1" note prescribes).
_EV_SALES_RANGES: _RANGE_T = [
    (None,  0.0,   "#E06666", "#000", "X \u2264 0 \u2014 Negativo"),
    (0.0,   0.5,   "#FCE8B2", "#000", "0 < X \u2264 0,5 \u2014 Muito baixo"),
    (0.5,   1.0,   "#C6E3B5", "#000", "0,5 < X \u2264 1 \u2014 Barato"),
    (1.0,   3.0,   "#B6CFF5", "#000", "1 < X \u2264 3 \u2014 Faixa de valor"),
    (3.0,   5.0,   "#C6E3B5", "#000", "3 < X \u2264 5 \u2014 Razo\u00e1vel"),
    (5.0,   8.0,   "#FCE8B2", "#000", "5 < X \u2264 8 \u2014 Caro"),
    (8.0,   None,  "#E8B9BC", "#000", "X > 8 \u2014 Muito caro"),
]


def ev_sales_range_color(value: float | None) -> dict:
    """EV/Sales chip (the hill tops at 1-3, the metric's own corridor)."""
    return _range_color(_EV_SALES_RANGES, value)


def ev_sales_range_label(value: float | None) -> str:
    return _range_label(_EV_SALES_RANGES, value)


def ev_sales_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_EV_SALES_RANGES, values)


# ── 11. EV/FCF (designed — the user's "you have idea" grant) ─────────────────
# [WebUI v2.0.5] The EV subtab's ask. The P/FCF hill shape (the 10-20
# blue top) with the tail the metric's own note prescribes ("Cheap if
# < 10; expensive if > 25"): sage "Razo\u00e1vel" closes at 25, creme
# "Caro" 25-35. EV > market cap for net-debt companies, so the corridor
# sits honestly on the note, one notch above where P/FCF's tail starts.
_EV_FCF_RANGES: _RANGE_T = [
    (None,  0.0,   "#E69999", "#000", "X \u2264 0 \u2014 FCF negativo"),
    (0.0,   2.0,   "#FCE8B2", "#000", "0 < X \u2264 2 \u2014 Muito baixo, desconfie"),
    (2.0,   10.0,  "#C6E0B4", "#000", "2 < X \u2264 10 \u2014 Barato"),
    (10.0,  20.0,  "#B6CFF7", "#000", "10 < X \u2264 20 \u2014 Faixa de valor"),
    (20.0,  25.0,  "#C6E0B4", "#000", "20 < X \u2264 25 \u2014 Razo\u00e1vel"),
    (25.0,  35.0,  "#FCE8B2", "#000", "25 < X \u2264 35 \u2014 Caro"),
    (35.0,  None,  "#F4C7C3", "#000", "X > 35 \u2014 Muito caro"),
]


def ev_fcf_range_color(value: float | None) -> dict:
    """EV/FCF chip (the hill tops at 10-20, the note's own corridor)."""
    return _range_color(_EV_FCF_RANGES, value)


def ev_fcf_range_label(value: float | None) -> str:
    return _range_label(_EV_FCF_RANGES, value)


def ev_fcf_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_EV_FCF_RANGES, values)


# ── 9. RPA — Receita por Ação (designed, the LPA.png shape scaled) ──────────
# [WebUI v2.0.4] The per-share R$ ladder for RPA — the user's ask
# ("Resultado (TTM) table — create similar color scheme to RPA" — the
# RPA row of Valores por Ação, the only unchipped sibling). The LPA.png
# shape (red → pink → creme → sage → blue) scaled to receita-por-ação
# magnitudes; the same absolute-figure caveat the VPA ladder carries
# (share count drives the number as much as revenue quality).


_RPA_RANGES: _RANGE_T = [
    (None,  0.0,   "#E57373", "#000", "X \u2264 0 \u2014 Sem receita"),
    (0.0,   15.0,  "#F4C7C3", "#000", "0 < X \u2264 15 \u2014 Muito baixo"),
    (15.0,  30.0,  "#FCEFC7", "#000", "15 < X \u2264 30 \u2014 Baixo"),
    (30.0,  60.0,  "#C6E0B4", "#000", "30 < X \u2264 60 \u2014 Bom"),
    (60.0,  None,  "#C9DAF8", "#000", "X > 60 \u2014 Excelente"),
]


def rpa_range_color(value: float | None) -> dict:
    """RPA (Receita por Ação, R$ per share) chip."""
    return _range_color(_RPA_RANGES, value)


def rpa_range_label(value: float | None) -> str:
    return _range_label(_RPA_RANGES, value)


def rpa_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_RPA_RANGES, values)


# ── The KEY ROUTER (the services' single entry point) ──────────────────────

# Ratio key -> its ladder's *_range_color. Every key of the five uploaded
# families, including the aliases (divida_liquida_ebitda is the manual
# ratios key; net_debt_ebitda the registry one — same value, same chip).
_SCHEME_BY_KEY: dict[str, object] = {
    # P/L + PSR (upload/pl-psr.png)
    "p_l": pl_psr_range_color,
    "psr": pl_psr_range_color,
    # P/VP · P/EV · P/Dívida Bruta · P/Ativos · P/Passivos
    # (apa/ppa/dbpa carry the P/Ativos/P/Passivos/P/DB ratios in the
    # ratios mode — the registry ratio forms ride the per-share keys)
    "p_vpa": pvp_range_color,
    "p_ev": pvp_range_color,
    "p_db": pvp_range_color,
    "apa": pvp_range_color,
    "ppa": pvp_range_color,
    "dbpa": pvp_range_color,
    # [WebUI v2.0.4] P/RB — PSR's gross sibling (resultado bruto < receita
    # líquida, so P/RB runs HIGHER than PSR): the pl-psr family's 5–10
    # hill, which fits P/RB's magnitudes even better than PSR's (the
    # 2.0.3 note's PSR caveat relaxes as the denominator shrinks).
    "rbpa": pl_psr_range_color,
    # VPA · P/EBIT · P/EBITDA · EV/EBIT · EV/EBITDA
    "vpa": ebit_ebitda_range_color,
    "p_ebit": ebit_ebitda_range_color,
    "p_ebitda": ebit_ebitda_range_color,
    "ev_ebit": ebit_ebitda_range_color,
    "ev_ebitda": ebit_ebitda_range_color,
    # DL/EBIT · DL/EBITDA
    "dl_ebit": dl_ebitda_range_color,
    "net_debt_ebit": dl_ebitda_range_color,
    "net_debt_ebitda": dl_ebitda_range_color,
    "divida_liquida_ebitda": dl_ebitda_range_color,
    # LPA
    "lpa": lpa_range_color,
    # [WebUI v2.0.4] the completion round: P/Capital de Giro (the
    # uploaded sheet — cgpa carries the P/CG multiple in the ratios
    # mode, the same way apa/ppa/dbpa/rbpa carry theirs), P/FCO +
    # P/FCF (designed hills), RPA (rps — the true receita por ação the
    # ratios mode restores).
    "p_cg": p_cg_range_color,
    "cgpa": p_cg_range_color,
    "p_fco": p_fco_range_color,
    "p_fcf": p_fcf_range_color,
    "rps": rpa_range_color,
    # [WebUI v2.0.5] the EV subtab's two: EV/Sales (the 1–3 hill the
    # metric's own "cheap if < 1" note prescribes) + EV/FCF (the
    # P/FCF shape with the note's > 25 tail).
    "ev_sales": ev_sales_range_color,
    "ev_fcf": ev_fcf_range_color,
}

# Growth/CAGR keys the margins ladder also covers (the user's "also can
# be applied to" note): receita líquida, resultado bruto, lucro líquido —
# growth AND CAGR, every horizon. EBITDA growth is NOT in the sheet's
# list (EBITDA rides the MARGENS rows, not the growth rows).
_GROWTH_KEY_RE = re.compile(
    r"^(revenue|gross_profit|net_income|earnings)_(growth|cagr)_(3m|1y|5y)$")


def scheme_for_key(key: str):
    """The ladder function for a ratio key (None when no family covers it)."""
    return _SCHEME_BY_KEY.get((key or "").strip())


def is_growth_key(key: str) -> bool:
    """True for the crescimento/CAGR keys the margins ladder covers."""
    return bool(_GROWTH_KEY_RE.match(key or ""))


def multiples_range_color(key: str, value: float | None) -> dict:
    """Routed chip for a ratio key: the five families' ladders
    ({"bg": "", "color": "", "range": "-"} when no family covers it)."""
    fn = scheme_for_key(key)
    if fn is None:
        return {"bg": "", "color": "", "range": "-"}
    return fn(value)


def multiples_chip(key: str, value: float | None) -> dict | None:
    """Routed chip for a ratio key, NaN-safe: None when the key has no
    family or the value is None/garbage/NaN (the caller renders no chip)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:  # NaN guard
            return None
        v = float(value)
    except (ValueError, TypeError):
        return None
    c = multiples_range_color(key, v)
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


def growth_range_color(key: str, value: float | None) -> dict:
    """Margins-ladder chip for the crescimento/CAGR keys
    ({"bg": "", …} when the key is not a growth key)."""
    if not is_growth_key(key):
        return {"bg": "", "color": "", "range": "-"}
    try:
        from skills._colors.margins import margins_range_color
        return margins_range_color(value)
    except ImportError:  # pragma: no cover — defensive
        return {"bg": "", "color": "", "range": "-"}


def growth_chip(key: str, value: float | None) -> dict | None:
    """Margins-ladder chip for a growth/CAGR key, NaN-safe (None when
    not a growth key / no value — the caller renders no chip)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:  # NaN guard
            return None
        v = float(value)
    except (ValueError, TypeError):
        return None
    c = growth_range_color(key, v)
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# Convenience: every ladder as (label, bg, text_color) tuples.
PL_PSR_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _PL_PSR_RANGES]
PVP_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _PVP_RANGES]
EBIT_EBITDA_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _EBIT_EBITDA_RANGES]
DL_EBITDA_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _DL_EBITDA_RANGES]
LPA_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _LPA_RANGES]
# [WebUI v2.0.4] the completion round's four
P_CG_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _P_CG_RANGES]
P_FCO_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _P_FCO_RANGES]
P_FCF_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _P_FCF_RANGES]
RPA_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RPA_RANGES]
# [WebUI v2.0.5] the EV subtab's two
EV_SALES_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _EV_SALES_RANGES]
EV_FCF_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _EV_FCF_RANGES]


__all__ = [
    # the five ladders
    "pl_psr_range_color", "pl_psr_range_label", "pl_psr_distribution",
    "pvp_range_color", "pvp_range_label", "pvp_distribution",
    "ebit_ebitda_range_color", "ebit_ebitda_range_label",
    "ebit_ebitda_distribution",
    "dl_ebitda_range_color", "dl_ebitda_range_label",
    "dl_ebitda_distribution",
    "lpa_range_color", "lpa_range_label", "lpa_distribution",
    # [WebUI v2.0.4] the four completion ladders
    "p_cg_range_color", "p_cg_range_label", "p_cg_distribution",
    "p_fco_range_color", "p_fco_range_label", "p_fco_distribution",
    "p_fcf_range_color", "p_fcf_range_label", "p_fcf_distribution",
    "rpa_range_color", "rpa_range_label", "rpa_distribution",
    # [WebUI v2.0.5] the EV subtab's two
    "ev_sales_range_color", "ev_sales_range_label", "ev_sales_distribution",
    "ev_fcf_range_color", "ev_fcf_range_label", "ev_fcf_distribution",
    # the router
    "scheme_for_key", "is_growth_key",
    "multiples_range_color", "multiples_chip",
    "growth_range_color", "growth_chip",
    # the range tables
    "PL_PSR_RANGES", "PVP_RANGES", "EBIT_EBITDA_RANGES",
    "DL_EBITDA_RANGES", "LPA_RANGES",
    "P_CG_RANGES", "P_FCO_RANGES", "P_FCF_RANGES", "RPA_RANGES",
    "EV_SALES_RANGES", "EV_FCF_RANGES",
]
