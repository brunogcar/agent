"""skills/_colors/leverage.py -- Leverage & market-risk color schemes.

[WebUI v2.0.5] The Fundamentos "Liquidez e Alavancagem → Endividamento"
round — the user's ask: "Alavancagem table — create color scheme to valor
column to Dívida/PL, FCO/Dívida" + "and if i missed something and you
spot, create a color scheme for it as well if needed": the spotted
siblings joined — Multiplicador de Alavancagem (A/PL) + Cobertura de
Juros from the same Alavancagem grid, and COE + Beta (the histórico
Alavancagem e Risco page's Risco de Mercado rows — the last chip-less
ratio rows the Tendência tables carry; the 2.0.4 note that left them
plain read "no family" — this module IS the family now).

Every ladder is DESIGNED on its metric's own registry interpretation
note (the same "each metric's own corridor" convention the designed
P/FCO · P/FCF · RPA ladders follow):

  debt_equity (Dívida/PL — raw ratio 0.48):
      note: <0.5 conservative · 0.5–1.5 moderate · >2 high · >5 distress
      -> X ≤ 0,5 blue Baixa · 0,5–1,5 sage Moderada · 1,5–2,5 creme
         Alta · >2,5 pink Excessiva

  cash_flow_to_debt (FCO/Dívida — FRACTION 0.60 = 60%):
      note: >0.30 strong · 0.10–0.30 moderate · 0.05–0.10 tight ·
            <0.05 high risk · <0 burning
      -> X ≤ 0 salmon FCO negativo · 0–0,05 pink Muito baixa ·
         0,05–0,10 creme Apertada · 0,10–0,30 sage Saudável ·
         >0,30 blue Forte

  financial_leverage (Multiplicador A/PL — raw 2.23):
      note: <1.5 conservative · 1.5–3 moderate · >3 high · >5 very high
      -> X ≤ 0 salmon PL negativo · 0–1,5 blue Baixa · 1,5–3 sage
         Moderada · 3–5 creme Alta · >5 pink Excessiva

  interest_coverage (Cobertura de Juros — raw 22.7):
      note: >5 comfortable · 2–5 adequate · 1–2 tight · <1 distress
      -> X ≤ 1 salmon Não cobre os juros · 1–2 pink Apertada · 2–5
         creme Adequada · 5–20 sage Confortável · >20 blue Forte

  coe (Custo do Capital Próprio, CAPM — FRACTION 0.10 = 10%):
      designed (no registry note): <8% cheap capital · 8–12% the B3
      typical band · 12–16% expensive · >16% very expensive
      -> X ≤ 0 salmon guard · 0–0,08 blue Baixo · 0,08–0,12 sage
         Típico · 0,12–0,16 creme Alto · >0,16 pink Muito alto

  beta (5A monthly — raw 1.53):
      designed (no registry note): the textbook <1 defensive · ≈1
      neutral · >1 aggressive reads
      -> X ≤ 0 salmon Inverso (raro) · 0–0,8 blue Defensivo · 0,8–1,2
         sage Neutro · 1,2–1,5 creme Agressivo · >1,5 pink Muito
         agressivo

PETR4 calibration (the sandbox's own synced data): Dívida/PL 0,48 →
blue Baixa · FCO/Dívida 0,60 → blue Forte · Multiplicador 2,23 → sage
Moderada · Cobertura 22,7 → blue Forte · Beta 1,53 → pink Muito
agressivo — every band lands where the fundamentalist reads it.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are RAW (0.48, 2.23, 22.7 — no scaling; the
pct-displayed rows carry FRACTIONS the way margins.py does).

Functions (mirror liquidity.py):
  - *_range_color(value)    -> {"bg", "color", "range"}
  - *_range_label(value)     -> "X ≤ 1 — Não cobre os juros" / …
  - *_distribution(values)   -> [{"range", "count", "color", "text_color"}, …]
  - leverage_chip(key, value) -> chip dict | None (NaN-safe router)
"""
from __future__ import annotations

from typing import Optional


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


# ── 1. Dívida/PL (debt_equity — gross debt / PL, raw ratio) ────────────────
# The metric's own note: <0.5 conservative · 0.5–1.5 moderate · >2 high.
# debt_equity_at guards debt < 0 and PL <= 0 (both → None, no chip), so
# the ladder needs no salmon opener — 0 debt simply paints blue.
_DEBT_EQUITY_RANGES: _RANGE_T = [
    (None,  0.5,   "#C6DBF5", "#000", "X \u2264 0,5 \u2014 Baixa"),
    (0.5,   1.5,   "#CDE5CB", "#000", "0,5 < X \u2264 1,5 \u2014 Moderada"),
    (1.5,   2.5,   "#FCEFC7", "#000", "1,5 < X \u2264 2,5 \u2014 Alta"),
    (2.5,   None,  "#F2C7C9", "#000", "X > 2,5 \u2014 Excessiva"),
]


def debt_equity_range_color(value: float | None) -> dict:
    """Dívida/PL chip (gross debt ÷ PL — raw ratio, 0.48 = 48%)."""
    return _range_color(_DEBT_EQUITY_RANGES, value)


def debt_equity_range_label(value: float | None) -> str:
    return _range_label(_DEBT_EQUITY_RANGES, value)


def debt_equity_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_DEBT_EQUITY_RANGES, values)


# ── 2. FCO/Dívida (cash_flow_to_debt — FRACTION, 0.60 = 60%) ────────────────
# The metric's own note: >0.30 strong (pays all debt from <3.3 years of
# FCO) · 0.10–0.30 moderate · 0.05–0.10 tight · <0.05 high risk · <0
# burning. The salmon opener carries the negative-FCO case.
_CASH_FLOW_TO_DEBT_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 FCO negativo"),
    (0.0,   0.05,  "#F2C7C9", "#000", "0 < X \u2264 0,05 \u2014 Muito baixa"),
    (0.05,  0.10,  "#FCEFC7", "#000", "0,05 < X \u2264 0,10 \u2014 Apertada"),
    (0.10,  0.30,  "#CDE5CB", "#000", "0,10 < X \u2264 0,30 \u2014 Saud\u00e1vel"),
    (0.30,  None,  "#C6DBF5", "#000", "X > 0,30 \u2014 Forte"),
]


def cash_flow_to_debt_range_color(value: float | None) -> dict:
    """FCO/Dívida chip (operating cash flow ÷ total debt — fraction)."""
    return _range_color(_CASH_FLOW_TO_DEBT_RANGES, value)


def cash_flow_to_debt_range_label(value: float | None) -> str:
    return _range_label(_CASH_FLOW_TO_DEBT_RANGES, value)


def cash_flow_to_debt_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_CASH_FLOW_TO_DEBT_RANGES, values)


# ── 3. Multiplicador de Alavancagem (financial_leverage — A/PL) ────────────
# The metric's own note: <1.5 conservative · 1.5–3 moderate · >3 high ·
# >5 very high. The salmon opener carries negative equity (PL < 0 →
# A/PL < 0 — the DuPont reading breaks there, the color says why).
_FINANCIAL_LEVERAGE_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 PL negativo"),
    (0.0,   1.5,   "#C6DBF5", "#000", "0 < X \u2264 1,5 \u2014 Baixa"),
    (1.5,   3.0,   "#CDE5CB", "#000", "1,5 < X \u2264 3 \u2014 Moderada"),
    (3.0,   5.0,   "#FCEFC7", "#000", "3 < X \u2264 5 \u2014 Alta"),
    (5.0,   None,  "#F2C7C9", "#000", "X > 5 \u2014 Excessiva"),
]


def financial_leverage_range_color(value: float | None) -> dict:
    """Multiplicador de Alavancagem chip (Ativo ÷ PL)."""
    return _range_color(_FINANCIAL_LEVERAGE_RANGES, value)


def financial_leverage_range_label(value: float | None) -> str:
    return _range_label(_FINANCIAL_LEVERAGE_RANGES, value)


def financial_leverage_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_FINANCIAL_LEVERAGE_RANGES, values)


# ── 4. Cobertura de Juros (interest_coverage — EBIT / |result. fin.|) ──────
# The metric's own note: >5 comfortable · 2–5 adequate · 1–2 tight · <1
# EBIT does not cover the interest. The blue >20 closer is the
# exceptional-coverage extension (PETR4's 22.7).
_INTEREST_COVERAGE_RANGES: _RANGE_T = [
    (None,  1.0,   "#E58B8B", "#000", "X \u2264 1 \u2014 N\u00e3o cobre os juros"),
    (1.0,   2.0,   "#F2C7C9", "#000", "1 < X \u2264 2 \u2014 Apertada"),
    (2.0,   5.0,   "#FCEFC7", "#000", "2 < X \u2264 5 \u2014 Adequada"),
    (5.0,   20.0,  "#CDE5CB", "#000", "5 < X \u2264 20 \u2014 Confort\u00e1vel"),
    (20.0,  None,  "#C6DBF5", "#000", "X > 20 \u2014 Forte"),
]


def interest_coverage_range_color(value: float | None) -> dict:
    """Cobertura de Juros chip (EBIT ÷ |resultado financeiro|)."""
    return _range_color(_INTEREST_COVERAGE_RANGES, value)


def interest_coverage_range_label(value: float | None) -> str:
    return _range_label(_INTEREST_COVERAGE_RANGES, value)


def interest_coverage_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_INTEREST_COVERAGE_RANGES, values)


# ── 5. COE — Custo do Capital Próprio (CAPM — FRACTION, 0.10 = 10%) ─────────
# Designed (the spotted sibling — no registry note): the B3's own
# typical required-return band 8–12% (long-run Ibovespa earnings yield
# territory); below 8% = cheap equity capital, above 16% = expensive
# (high-beta or high-rate eras).
_COE_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Inv\u00e1lido"),
    (0.0,   0.08,  "#C6DBF5", "#000", "0 < X \u2264 0,08 \u2014 Barato"),
    (0.08,  0.12,  "#CDE5CB", "#000", "0,08 < X \u2264 0,12 \u2014 T\u00edpico"),
    (0.12,  0.16,  "#FCEFC7", "#000", "0,12 < X \u2264 0,16 \u2014 Alto"),
    (0.16,  None,  "#F2C7C9", "#000", "X > 0,16 \u2014 Muito alto"),
]


def coe_range_color(value: float | None) -> dict:
    """COE (custo do capital próprio, CAPM) chip — reads the fraction."""
    return _range_color(_COE_RANGES, value)


def coe_range_label(value: float | None) -> str:
    return _range_label(_COE_RANGES, value)


def coe_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_COE_RANGES, values)


# ── 6. Beta (5A monthly — raw 1.53) ─────────────────────────────────────────
# Designed (the spotted sibling): the textbook market-risk reads — <0.8
# defensive · ≈1 neutral · >1.2 aggressive. The salmon opener carries
# the rare negative beta (inverse to the market).
_BETA_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Inverso (raro)"),
    (0.0,   0.8,   "#C6DBF5", "#000", "0 < X \u2264 0,8 \u2014 Defensivo"),
    (0.8,   1.2,   "#CDE5CB", "#000", "0,8 < X \u2264 1,2 \u2014 Neutro"),
    (1.2,   1.5,   "#FCEFC7", "#000", "1,2 < X \u2264 1,5 \u2014 Agressivo"),
    (1.5,   None,  "#F2C7C9", "#000", "X > 1,5 \u2014 Muito agressivo"),
]


def beta_range_color(value: float | None) -> dict:
    """Beta (5A) chip — the textbook defensive/neutral/aggressive reads."""
    return _range_color(_BETA_RANGES, value)


def beta_range_label(value: float | None) -> str:
    return _range_label(_BETA_RANGES, value)


def beta_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_BETA_RANGES, values)


# ── The key router (the services' single entry point) ──────────────────────

# Ratio key -> its ladder. gross_debt_equity is debt_equity's twin (the
# same dívida bruta / PL both engines carry — same value, same chip).
_SCHEME_BY_KEY = {
    "debt_equity": debt_equity_range_color,
    "gross_debt_equity": debt_equity_range_color,
    "cash_flow_to_debt": cash_flow_to_debt_range_color,
    "financial_leverage": financial_leverage_range_color,
    "interest_coverage": interest_coverage_range_color,
    "coe": coe_range_color,
    "beta": beta_range_color,
}

# The keys this family covers (the callers may render plain otherwise).
LEVERAGE_KEYS = set(_SCHEME_BY_KEY)


def leverage_range_color(key: str, value: float | None) -> dict:
    """Routed chip for a leverage/risk key
    ({"bg": "", "color": "", "range": "-"} when no family covers it)."""
    fn = _SCHEME_BY_KEY.get((key or "").strip())
    if fn is None:
        return {"bg": "", "color": "", "range": "-"}
    return fn(value)


def leverage_chip(key: str, value: float | None) -> dict | None:
    """Routed chip for a leverage/risk key, NaN-safe: None when the key
    has no family or the value is None/garbage/NaN (the caller renders
    no chip)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if value != value:  # NaN guard
            return None
        v = float(value)
    except (ValueError, TypeError):
        return None
    c = leverage_range_color(key, v)
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# Convenience: every ladder as (label, bg, text_color) tuples.
DEBT_EQUITY_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _DEBT_EQUITY_RANGES]
CASH_FLOW_TO_DEBT_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _CASH_FLOW_TO_DEBT_RANGES]
FINANCIAL_LEVERAGE_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _FINANCIAL_LEVERAGE_RANGES]
INTEREST_COVERAGE_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _INTEREST_COVERAGE_RANGES]
COE_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _COE_RANGES]
BETA_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _BETA_RANGES]


__all__ = [
    "debt_equity_range_color", "debt_equity_range_label",
    "debt_equity_distribution",
    "cash_flow_to_debt_range_color", "cash_flow_to_debt_range_label",
    "cash_flow_to_debt_distribution",
    "financial_leverage_range_color", "financial_leverage_range_label",
    "financial_leverage_distribution",
    "interest_coverage_range_color", "interest_coverage_range_label",
    "interest_coverage_distribution",
    "coe_range_color", "coe_range_label", "coe_distribution",
    "beta_range_color", "beta_range_label", "beta_distribution",
    # the router
    "leverage_range_color", "leverage_chip", "LEVERAGE_KEYS",
    # the range tables
    "DEBT_EQUITY_RANGES", "CASH_FLOW_TO_DEBT_RANGES",
    "FINANCIAL_LEVERAGE_RANGES", "INTEREST_COVERAGE_RANGES",
    "COE_RANGES", "BETA_RANGES",
]
