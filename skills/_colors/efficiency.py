"""skills/_colors/efficiency.py -- Efficiency (Giros) color schemes.

[WebUI v2.0.5] The Fundamentos "Eficiência e Crescimento → Eficiência"
round — the user's ask: "all in Índices de Eficiência table" (the
Índices de Eficiência table of the Fundamentos page, the five rows the
builder carries).

Every ladder is DESIGNED on its metric's own registry interpretation
note (the same "each metric's own corridor" convention the designed
P/FCO · P/FCF · RPA ladders follow) — turnover is industry-dependent
(the notes say so, the docstrings keep saying so), so the bands read the
generic B3 corridor and the tooltip always says the range:

  asset_turnover (Giro do Ativo — Receita/Ativo, raw 0.48):
      note: >1 efficient · 0.5–1 moderate · <0.3 low (asset-heavy)
      -> X ≤ 0 salmon guard · 0–0,3 pink Muito baixo · 0,3–0,5 creme
         Baixo · 0,5–1 sage Moderado · >1 blue Eficiente

  inventory_turnover (Giro de Estoques — |CMV|/Estoques):
      note: higher = inventory sold/replaced quickly; low = slow-moving
      -> X ≤ 0 salmon guard · 0–4 pink Lento · 4–8 creme Moderado ·
         8–15 sage Rápido · >15 blue Muito rápido

  receivables_turnover (Giro de Contas a Receber — Receita/Contas):
      note: 12+/year fast collection · <4/year slow (DSO > 90 dias)
      -> X ≤ 0 salmon guard · 0–4 pink Lento · 4–8 creme Moderado ·
         8–12 sage Rápido · >12 blue Muito rápido

  fixed_asset_turnover (Giro do Ativo Fixo — Receita/Imobilizado):
      note: >5 efficient (manufacturing) · <1 capital-intensive
      -> X ≤ 0 salmon guard · 0–1 pink Intensivo · 1–3 creme Moderado ·
         3–5 sage Bom · >5 blue Eficiente

  capex_revenue (CapEx/Receita — NEGATIVE fraction, -0.15 = 15%):
      note: capex is a cash OUTFLOW, so the ratio is typically
      negative; > -5% low intensity · -5% a -20% moderate · < -20% very
      capital-intensive · near 0 minimal reinvestment
      -> X ≤ -0,40 pink Muito pesado · -0,40–0,20 creme Pesado ·
         -0,20–0,05 sage Moderado · > -0,05 blue Leve

NOTE the capex_revenue bands read NEGATIVE values (the metric's own
sign convention) and the ladder's band list runs ASCENDING by value
like every other ladder — for capex that means most-negative first.

PETR4 calibration (the sandbox's own synced data): Giro do Ativo 0,48 →
creme Baixo — honest for an asset-heavy oil major.

Boundaries follow the dpa.py convention: half-open (lo < X <= hi],
first match wins. Values are RAW ratios (0.48, 8.0 — no scaling).

Functions (mirror liquidity.py):
  - *_range_color(value)    -> {"bg", "color", "range"}
  - *_range_label(value)     -> "0,5 < X ≤ 1 — Moderado" / …
  - *_distribution(values)   -> [{"range", "count", "color", "text_color"}, …]
  - efficiency_chip(key, value) -> chip dict | None (NaN-safe router)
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


# ── 1. Giro do Ativo (asset_turnover — Receita/Ativo Total) ─────────────────
# The metric's own note: >1 efficient · 0.5–1 moderate · <0.3 low. The
# salmon opener guards the impossible (revenue ≤ 0) — the engine guards
# it too, the ladder just stays safe.
_ASSET_TURNOVER_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Sem giro"),
    (0.0,   0.3,   "#F2C7C9", "#000", "0 < X \u2264 0,3 \u2014 Muito baixo"),
    (0.3,   0.5,   "#FCEFC7", "#000", "0,3 < X \u2264 0,5 \u2014 Baixo"),
    (0.5,   1.0,   "#CDE5CB", "#000", "0,5 < X \u2264 1 \u2014 Moderado"),
    (1.0,   None,  "#C6DBF5", "#000", "X > 1 \u2014 Eficiente"),
]


def asset_turnover_range_color(value: float | None) -> dict:
    """Giro do Ativo chip (Receita ÷ Ativo Total)."""
    return _range_color(_ASSET_TURNOVER_RANGES, value)


def asset_turnover_range_label(value: float | None) -> str:
    return _range_label(_ASSET_TURNOVER_RANGES, value)


def asset_turnover_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_ASSET_TURNOVER_RANGES, values)


# ── 2. Giro de Estoques (inventory_turnover — |CMV|/Estoques) ────────────────
# Higher = inventory sold and replaced quickly (the note's reading).
_INVENTORY_TURNOVER_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Sem giro"),
    (0.0,   4.0,   "#F2C7C9", "#000", "0 < X \u2264 4 \u2014 Lento"),
    (4.0,   8.0,   "#FCEFC7", "#000", "4 < X \u2264 8 \u2014 Moderado"),
    (8.0,   15.0,  "#CDE5CB", "#000", "8 < X \u2264 15 \u2014 R\u00e1pido"),
    (15.0,  None,  "#C6DBF5", "#000", "X > 15 \u2014 Muito r\u00e1pido"),
]


def inventory_turnover_range_color(value: float | None) -> dict:
    """Giro de Estoques chip (|CMV| ÷ Estoques)."""
    return _range_color(_INVENTORY_TURNOVER_RANGES, value)


def inventory_turnover_range_label(value: float | None) -> str:
    return _range_label(_INVENTORY_TURNOVER_RANGES, value)


def inventory_turnover_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_INVENTORY_TURNOVER_RANGES, values)


# ── 3. Giro de Contas a Receber (receivables_turnover) ──────────────────────
# The metric's own note: 12+/year fast collection · <4/year slow — the
# DSO read (365/X): >12 = <30 dias · 8–12 = 30–46 · 4–8 = 46–91 · <4 = >91.
_RECEIVABLES_TURNOVER_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Sem giro"),
    (0.0,   4.0,   "#F2C7C9", "#000", "0 < X \u2264 4 \u2014 Lento"),
    (4.0,   8.0,   "#FCEFC7", "#000", "4 < X \u2264 8 \u2014 Moderado"),
    (8.0,   12.0,  "#CDE5CB", "#000", "8 < X \u2264 12 \u2014 R\u00e1pido"),
    (12.0,  None,  "#C6DBF5", "#000", "X > 12 \u2014 Muito r\u00e1pido"),
]


def receivables_turnover_range_color(value: float | None) -> dict:
    """Giro de Contas a Receber chip (Receita ÷ Contas a Receber)."""
    return _range_color(_RECEIVABLES_TURNOVER_RANGES, value)


def receivables_turnover_range_label(value: float | None) -> str:
    return _range_label(_RECEIVABLES_TURNOVER_RANGES, value)


def receivables_turnover_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_RECEIVABLES_TURNOVER_RANGES, values)


# ── 4. Giro do Ativo Fixo (fixed_asset_turnover — Receita/Imobilizado) ──────
# The metric's own note: >5 efficient (manufacturing) · <1
# capital-intensive (context-dependent, not always bad — the label says
# "Intensivo", the honest neutral word).
_FIXED_ASSET_TURNOVER_RANGES: _RANGE_T = [
    (None,  0.0,   "#E58B8B", "#000", "X \u2264 0 \u2014 Sem giro"),
    (0.0,   1.0,   "#F2C7C9", "#000", "0 < X \u2264 1 \u2014 Intensivo"),
    (1.0,   3.0,   "#FCEFC7", "#000", "1 < X \u2264 3 \u2014 Moderado"),
    (3.0,   5.0,   "#CDE5CB", "#000", "3 < X \u2264 5 \u2014 Bom"),
    (5.0,   None,  "#C6DBF5", "#000", "X > 5 \u2014 Eficiente"),
]


def fixed_asset_turnover_range_color(value: float | None) -> dict:
    """Giro do Ativo Fixo chip (Receita ÷ Imobilizado líquido)."""
    return _range_color(_FIXED_ASSET_TURNOVER_RANGES, value)


def fixed_asset_turnover_range_label(value: float | None) -> str:
    return _range_label(_FIXED_ASSET_TURNOVER_RANGES, value)


def fixed_asset_turnover_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_FIXED_ASSET_TURNOVER_RANGES, values)


# ── 5. CapEx/Receita (capex_revenue — NEGATIVE fraction) ─────────────────────
# The metric's own sign convention: capex is an OUTFLOW so the ratio
# runs negative (-0.15 = 15% of revenue reinvested). The bands read the
# note (> -5% low intensity · -5% a -20% moderate · < -20% very
# capital-intensive) and the list runs ascending by value (most-negative
# band first, like every ladder here).
_CAPEX_REVENUE_RANGES: _RANGE_T = [
    (None,  -0.40, "#F2C7C9", "#000", "X \u2264 -0,40 \u2014 Muito pesado"),
    (-0.40, -0.20, "#FCEFC7", "#000", "-0,40 < X \u2264 -0,20 \u2014 Pesado"),
    (-0.20, -0.05, "#CDE5CB", "#000", "-0,20 < X \u2264 -0,05 \u2014 Moderado"),
    (-0.05, None,  "#C6DBF5", "#000", "X > -0,05 \u2014 Leve"),
]


def capex_revenue_range_color(value: float | None) -> dict:
    """CapEx/Receita chip (reads the NEGATIVE fraction, the metric's
    own sign convention: -0.15 = 15% da receita reinvestida)."""
    return _range_color(_CAPEX_REVENUE_RANGES, value)


def capex_revenue_range_label(value: float | None) -> str:
    return _range_label(_CAPEX_REVENUE_RANGES, value)


def capex_revenue_distribution(values: list[float | None]) -> list[dict]:
    return _distribution(_CAPEX_REVENUE_RANGES, values)


# ── The key router (the services' single entry point) ──────────────────────

# Ratio key -> its ladder.
_SCHEME_BY_KEY = {
    "asset_turnover": asset_turnover_range_color,
    "inventory_turnover": inventory_turnover_range_color,
    "receivables_turnover": receivables_turnover_range_color,
    "fixed_asset_turnover": fixed_asset_turnover_range_color,
    "capex_revenue": capex_revenue_range_color,
}

# The keys this family covers (the callers may render plain otherwise).
EFFICIENCY_KEYS = set(_SCHEME_BY_KEY)


def efficiency_range_color(key: str, value: float | None) -> dict:
    """Routed chip for an efficiency key
    ({"bg": "", "color": "", "range": "-"} when no family covers it)."""
    fn = _SCHEME_BY_KEY.get((key or "").strip())
    if fn is None:
        return {"bg": "", "color": "", "range": "-"}
    return fn(value)


def efficiency_chip(key: str, value: float | None) -> dict | None:
    """Routed chip for an efficiency key, NaN-safe: None when the key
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
    c = efficiency_range_color(key, v)
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# Convenience: every ladder as (label, bg, text_color) tuples.
ASSET_TURNOVER_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _ASSET_TURNOVER_RANGES]
INVENTORY_TURNOVER_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _INVENTORY_TURNOVER_RANGES]
RECEIVABLES_TURNOVER_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _RECEIVABLES_TURNOVER_RANGES]
FIXED_ASSET_TURNOVER_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _FIXED_ASSET_TURNOVER_RANGES]
CAPEX_REVENUE_RANGES: list[tuple[str, str, str]] = [
    (label, bg, color) for (_, _, bg, color, label) in _CAPEX_REVENUE_RANGES]


__all__ = [
    "asset_turnover_range_color", "asset_turnover_range_label",
    "asset_turnover_distribution",
    "inventory_turnover_range_color", "inventory_turnover_range_label",
    "inventory_turnover_distribution",
    "receivables_turnover_range_color", "receivables_turnover_range_label",
    "receivables_turnover_distribution",
    "fixed_asset_turnover_range_color", "fixed_asset_turnover_range_label",
    "fixed_asset_turnover_distribution",
    "capex_revenue_range_color", "capex_revenue_range_label",
    "capex_revenue_distribution",
    # the router
    "efficiency_range_color", "efficiency_chip", "EFFICIENCY_KEYS",
    # the range tables
    "ASSET_TURNOVER_RANGES", "INVENTORY_TURNOVER_RANGES",
    "RECEIVABLES_TURNOVER_RANGES", "FIXED_ASSET_TURNOVER_RANGES",
    "CAPEX_REVENUE_RANGES",
]
