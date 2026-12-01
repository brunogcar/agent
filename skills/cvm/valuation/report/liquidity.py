"""report/liquidity.py — Liquidity & Leverage tab builder.

Contains:
  - build_liquidity_leverage_sections — split Liquidity + Leverage ratio_grids
    + Working Capital BRL table + Detailed Leverage table

[WebUI v2.0.4] The round's two asks on this page:
  - "also use portuguese in those" — every English label is gone
    (Current/Quick/Cash Ratio → Liquidez Corrente/Seca/Imediata; the
    leverage grid's Debt/Equity… → Portuguese; the Efficiency labels
    live in efficiency.py);
  - "apply same color scheme to Quick Ratio" (upload/liquidez corrente-
    liquide imediata.png) — the 4-band liquidity ladder
    (skills/_colors/liquidity.py) chips ALL THREE liquidity items
    (the sheet's D12:D13 covers Corrente + Imediata; the user's ask
    adds Seca). The leverage grid/table wear their ladders where one
    exists (Dív. Líq./EBITDA — the DL/EBITDA sheet; keys outside the
    families render plain, the multiples.py convention).
"""
from __future__ import annotations

from skills.cvm.valuation.report._helpers import (
    _safe_get, _fmt, _derive_detailed_leverage,
)
from skills.cvm._shared_report.tooltips import get_tooltip as _get_tooltip

# [WebUI v2.0.4] The liquidity ladder (upload/liquidez corrente- liquide
# imediata.png) — ≤1 pink Crítica · 1–1,5 creme Atenção · 1,5–2 sage
# Saudável · >2 blue Confortável — + the multiples key router for the
# leverage rows that have a family (net_debt_ebitda → the DL/EBITDA
# ladder; the rest render plain).
# [WebUI v2.0.5] The leverage family completed the Alavancagem grid:
# EVERY row wears its ladder now (Dívida/PL · FCO/Dívida ·
# Multiplicador · Cobertura de Juros via skills/_colors/leverage.py —
# each on its metric's own registry note; Dív. Líq./EBITDA keeps the
# uploaded DL/EBITDA sheet).
try:
    from skills._colors.liquidity import liquidity_chip as _liq_chip
except Exception:  # pragma: no cover
    _liq_chip = None

try:
    from skills._colors.multiples import multiples_chip as _mult_chip
except Exception:  # pragma: no cover
    _mult_chip = None

# [WebUI v2.0.5] The leverage family (skills/_colors/leverage.py — the
# user's ask: Dívida/PL + FCO/Dívida, plus the spotted siblings
# Multiplicador de Alavancagem · Cobertura de Juros · COE · Beta).
try:
    from skills._colors.leverage import leverage_chip as _lev_chip
except Exception:  # pragma: no cover
    _lev_chip = None


# ── Tab 5: Liquidity & Leverage -- ratio_grid + collapsible ──────────────────

# [WebUI v2.0.4] PT-BR labels (the user's "also use portuguese in those")
# — the same names the Todas as métricas view + the tooltips carry.
_LIQUIDITY_ITEMS: list[tuple[str, str, str]] = [
    ("Liquidez Corrente", "current_ratio", "num"),
    ("Liquidez Seca",     "quick_ratio",   "num"),
    ("Liquidez Imediata", "cash_ratio",    "num"),
    # [v1.9] Working Capital removed from this list — it's a BRL value, not a
    # ratio, so it gets its own BRL section below the Liquidity ratio_grid.
]

_LEVERAGE_ITEMS: list[tuple[str, str, str]] = [
    ("Dívida/PL",                "debt_equity",        "pct"),
    ("Dív. Líq./EBITDA",         "net_debt_ebitda",    "num"),
    ("Multiplicador de Alavancagem", "financial_leverage", "num"),
    ("Cobertura de Juros",       "interest_coverage",  "num"),
    ("FCO/Dívida",               "cash_flow_to_debt",  "pct"),
]

# Detailed leverage metrics (collapsible). DL = Dívida Líquida.
_DETAILED_LEVERAGE_ITEMS: list[tuple[str, str, str]] = [
    ("Dív. Líq./EBIT",    "net_debt_ebit",    "num"),
    ("Dív. Líq./EBITDA",  "net_debt_ebitda",  "num"),
    ("Dívida Bruta/PL",   "gross_debt_equity", "pct"),
]


def build_liquidity_leverage_sections(ratios_dict: dict | None) -> list[dict]:
    """Build the Liquidity & Leverage tab — split ratio_grids + charts + detailed table.

    [v1.9] Split into separate Liquidity and Leverage ratio_grids so the
    dashboard can group them under "Liquidez" and "Endividamento" subtabs.
    Working Capital (BRL, not a ratio) is now its own BRL section below the
    Liquidity ratio_grid. Returns 6 sections in order:
      [0] Liquidity ratio_grid (3 items, no Working Capital)
      [1] Working Capital BRL table (1 row)
      [2] Liquidity chart
      [3] Leverage ratio_grid (5 items)
      [4] Leverage chart
      [5] Detailed Leverage table
    """

    def _ratio_chip(key: str, raw) -> dict | None:
        """[WebUI v2.0.4] Chip for a leverage row via the multiples key
        router (None when the key has no family / no value).
        [WebUI v2.0.5] The leverage router follows (Dívida/PL · FCO/
        Dívida · Multiplicador · Cobertura de Juros — the user's round):
        multiples family first (the DL/EBITDA sheet keeps its uploaded
        ladder), then the leverage family."""
        if raw is None:
            return None
        for router in (_mult_chip, _lev_chip):
            if router is None:
                continue
            try:
                chip = router(key, float(raw))
            except (TypeError, ValueError):
                chip = None
            if chip:
                return chip
        return None

    sections: list[dict] = []

    # ── Liquidity ratio_grid (no Working Capital) ──
    # [WebUI v2.0.4] Every item wears the liquidity ladder chip (the
    # uploaded sheet: Corrente + Imediata; the user's ask adds Seca).
    liquidity_items = []
    for label, key, spec in _LIQUIDITY_ITEMS:
        raw = _safe_get(ratios_dict, key)
        item = {
            "label": label,
            "value": _fmt(raw, spec),
            "value_raw": float(raw) if raw is not None else None,
            "tooltip": _get_tooltip(key),
        }
        if _liq_chip is not None and raw is not None:
            try:
                chip = _liq_chip(float(raw))
            except (TypeError, ValueError):
                chip = None
            if chip:
                item["chip"] = chip
        liquidity_items.append(item)
    sections.append({
        "title": "Liquidez",
        "description": "Passe o mouse sobre cada indicador para ver a fórmula (ⓘ).",
        "type": "ratio_grid",
        "categories": [
            {"label": "Liquidez", "items": liquidity_items},
        ],
    })

    # ── Working Capital BRL section (separate — it's a BRL value, not a ratio) ──
    wc_raw = _safe_get(ratios_dict, "working_capital")
    sections.append({
        "title": "Capital de Giro (R$)",
        "description": "Ativo Circulante - Passivo Circulante. Valor em R$.",
        "type": "table",
        "columns": ["Indicador", "Valor"],
        "rows": [[
            {"text": "Capital de Giro", "tooltip": _get_tooltip("working_capital")},
            _fmt(wc_raw, "brl"),
        ]],
        "negative_red": True,
        "positive_green": True,
    })

    # ── Leverage ratio_grid ──
    leverage_items = []
    for label, key, spec in _LEVERAGE_ITEMS:
        raw = _safe_get(ratios_dict, key)
        item = {
            "label": label,
            "value": _fmt(raw, spec),
            "value_raw": float(raw) if raw is not None else None,
            "tooltip": _get_tooltip(key),
        }
        # [WebUI v2.0.4] The ladder chips where a family exists (Dív.
        # Líq./EBITDA → the DL/EBITDA sheet); the rest render plain —
        # the multiples.py "no family, no chip" convention.
        # [WebUI v2.0.5] EVERY row has a family now: Dívida/PL · FCO/
        # Dívida · Multiplicador · Cobertura de Juros → the leverage
        # ladders (each on its metric's own registry note).
        chip = _ratio_chip(key, raw)
        if chip:
            item["chip"] = chip
        leverage_items.append(item)
    sections.append({
        "title": "Alavancagem",
        "description": "Passe o mouse sobre cada indicador para ver a fórmula (ⓘ).",
        "type": "ratio_grid",
        "categories": [
            {"label": "Alavancagem", "items": leverage_items},
        ],
    })

    # [v1.8] Chart 1: Liquidity ratios
    liq_labels = [i["label"] for i in liquidity_items if i.get("value_raw") is not None]
    liq_values = [i["value_raw"] for i in liquidity_items if i.get("value_raw") is not None]
    if len(liq_labels) >= 2:
        sections.insert(2, {
            "type": "chart",
            "title": "Liquidez — Comparativo",
            "description": "Liquidez Corrente, Seca, Imediata.",
            "chart_data": {
                "type": "bar",
                "data": {"labels": liq_labels,
                         "datasets": [{"label": "Liquidez", "data": liq_values,
                                       "backgroundColor": "#3b82f6"}]},
                "options": {"responsive": True, "maintainAspectRatio": False,
                            "scales": {"y": {"beginAtZero": True}}},
            },
        })

    # [v1.8] Chart 2: Leverage ratios
    lev_labels = [i["label"] for i in leverage_items if i.get("value_raw") is not None]
    lev_values = [i["value_raw"] for i in leverage_items if i.get("value_raw") is not None]
    if len(lev_labels) >= 2:
        lev_pct = [v * 100 if abs(v) < 1 else v for v in lev_values]
        sections.append({
            "type": "chart",
            "title": "Alavancagem — Comparativo",
            "description": "Dívida/PL, Dív.Líq/EBITDA, Alavancagem Financeira, Cobertura Juros, FCO/Dívida.",
            "chart_data": {
                "type": "bar",
                "data": {"labels": lev_labels,
                         "datasets": [{"label": "Alavancagem", "data": lev_pct,
                                       "backgroundColor": "#ef4444"}]},
                "options": {"responsive": True, "maintainAspectRatio": False,
                            "scales": {"y": {"beginAtZero": True}}},
            },
        })

    # [v1.8] Detailed Leverage — table (was collapsible).
    derived = _derive_detailed_leverage(ratios_dict)
    detail_rows = []
    for label, key, spec in _DETAILED_LEVERAGE_ITEMS:
        value = _safe_get(ratios_dict, key)
        if value is None:
            value = derived.get(key)
        # [WebUI v2.0.5] BUG SPOTTED + FIXED: the old hand-rolled interp
        # bands contradicted the ladders — a 0,48 Dívida/PL read "Alta"
        # here (the old <0,3/0,6 bands) while the chip read "Baixa —
        # X ≤ 0,5". The Interpretação column now reads the chip's own
        # verdict word (one source of truth per row); the hand-rolled
        # bands below are only the no-family fallback.
        interp = ""
        if key == "net_debt_ebit" and value is not None:
            interp = "Baixa alavancagem" if value < 2 else "Alta alavancagem" if value > 4 else "Alavancagem moderada"
        elif key == "net_debt_ebitda" and value is not None:
            interp = "Baixa" if value < 2 else "Alta" if value > 3 else "Moderada"
        elif key == "gross_debt_equity" and value is not None:
            interp = "Baixa" if value < 0.3 else "Alta" if value > 0.6 else "Moderada"
        formula = _get_tooltip(key) or _get_tooltip("dl_ebit" if key == "net_debt_ebit" else key)
        if not formula:
            formula = f"{label} = (Dívida Bruta - Caixa) / EBIT" if "ebit" in key and "ebitda" not in key else f"{label} = Dívida Bruta / PL"
        # [WebUI v2.0.4] The Valor cell wears the ladder chip where a
        # family exists (Dív. Líq./EBIT + Dív. Líq./EBITDA → the
        # DL/EBITDA sheet; Dívida Bruta/PL has no family — plain).
        # [WebUI v2.0.5] Dívida Bruta/PL joined the family too (the
        # debt_equity ladder — same dívida bruta / PL both engines
        # carry, same chip as the grid's Dívida/PL row) + the interp
        # column reads the chip's verdict.
        cell: object = _fmt(value, spec)
        if value is not None:
            chip = _ratio_chip(key, value)
            if chip:
                cell = {"text": _fmt(value, spec), "chip": chip}
                interp = (chip.get("range") or "").split("—")[-1].strip() or interp
        detail_rows.append([{"text": label, "tooltip": formula}, cell, interp if value is not None else "—"])
    sections.append({
        "title": "Alavancagem Detalhada",
        "type": "table",
        "columns": ["Métrica", "Valor", "Interpretação"],
        "rows": detail_rows,
        "negative_red": True,
        "positive_green": True,
    })

    return sections
