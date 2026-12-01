"""report/multiples.py — Multiples + Per-share tab builders.

Contains:
  - build_multiples_sections   — 3 grouped tables (Price / EV / Less Common)
                                 + per-group bar charts
  - build_per_share_sections   — per-share BRL values table + bar chart
"""
from __future__ import annotations

from typing import Any

from skills.cvm.valuation.report._helpers import (
    _safe_get, _fmt, _safe_div,
    _derive_multiples, _derive_per_share,
    _MULTIPLES_LESS_COMMON, _PER_SHARE_ITEMS,
)
from skills.cvm._shared_report.tooltips import get_tooltip as _get_tooltip

# [WebUI 2.0.3] The multiples-family chips (skills/_colors/multiples.py
# — the five uploaded sheets: pl-psr · p_vp family · vpa+EBIT/EBITDA
# family · dl_ebit-dl_ebitda · lpa). The key router picks the ladder:
# P/L+PSR the hill with the 5–10 blue top; P/VP · P/EV the 2–3 hill;
# P/EBIT · P/EBITDA · EV/EBIT · EV/EBITDA the 4–6 hill; DL/EBIT ·
# DL/EBITDA the 0–1,5 blue opener; LPA the monotonic red→blue ladder.
# [WebUI 2.0.4] The router grew the completion round's four: P/CG (the
# p_capital_giro.png hill), P/FCO · P/FCF (designed hills) and RPA
# (rps — the per-share R$ ladder).
try:
    from skills._colors.multiples import multiples_chip as _mult_chip
    from skills._colors.dpa import dpa_range_color as _dpa_range_color
    from skills._colors.divyield import divyield_range_color as _dy_range_color
    from skills._colors.pershare import pershare_chip as _pershare_chip
except Exception:  # pragma: no cover
    _mult_chip = None
    _dpa_range_color = None
    _dy_range_color = None
    _pershare_chip = None


def _val_cell(key: str, value, spec: str):
    """[WebUI 2.0.3] A table's value cell: {text, chip} when the key's
    family has a ladder, the plain formatted string otherwise (the
    generic renderer renders both — the {text, chip} branch since
    [v1.28.10])."""
    text = _fmt(value, spec)
    if _mult_chip is None or value is None:
        return text
    try:
        chip = _mult_chip(key, float(value))
    except (TypeError, ValueError):
        chip = None
    return {"text": text, "chip": chip} if chip else text


def build_multiples_sections(ratios_dict: dict | None) -> list[dict]:
    """Build the Multiples tab sections — split by group.

    [v1.8] Split the single top-10 table into 3 grouped tables:
      1. Múltiplos de Preço (P/L, P/VPA, P/EBIT, P/EBITDA, PSR, P/FCO, P/FCF)
      2. Múltiplos EV (EV/EBIT, EV/EBITDA, EV/Sales, EV/FCF, P/EV)
      3. Menos Comuns (P/Ativos, P/Passivos, P/RB, P/CG, P/DB, P/Tangible Book)
    Each group has its own bar chart. Less Common is now a table (was collapsible).
    [WebUI v2.0.5] The EV table's EV/Sales + EV/FCF rows gained their designed
    hills (the key router grew the two keys — the chips ride _val_cell).
    """
    sections: list[dict] = []
    derived = _derive_multiples(ratios_dict)

    def _lookup(key: str) -> Any:
        v = _safe_get(ratios_dict, key)
        if v is None:
            v = derived.get(key)
        return v

    # ── Group 1: Múltiplos de Preço ──
    # [v2.1] P/EBIT and P/EBITDA moved to the EBIT/EBITDA subtab.
    _PRICE_MULTIPLES = [
        ("P/L",       "p_l",       "num", "Cheap if < 10; expensive if > 25",  _get_tooltip("lpa")),
        ("P/VPA",     "p_vpa",     "num", "Cheap if < 1; expensive if > 3",    _get_tooltip("vpa")),
        ("PSR",       "psr",       "num", "Cheap if < 1; expensive if > 3",    _get_tooltip("rps")),
        ("P/FCO",     "p_fco",     "num", "Cheap if < 10; expensive if > 25",  _get_tooltip("p_fco")),
        ("P/FCF",     "p_fcf",     "num", "Cheap if < 15; expensive if > 30",  _get_tooltip("p_fcf")),
    ]
    price_rows = []
    price_chart_labels = []
    price_chart_values = []
    for label, key, spec, interp, formula in _PRICE_MULTIPLES:
        value = _lookup(key)
        price_rows.append([{"text": label, "tooltip": formula},
                           _val_cell(key, value, spec),
                           interp if value is not None else "—"])
        if value is not None:
            price_chart_labels.append(label)
            price_chart_values.append(float(value))
    sections.append({
        "title": "Múltiplos de Preço",
        "type": "table",
        "columns": ["Métrica", "Valor", "Interpretação"],
        "rows": price_rows,
        "negative_red": True,
        "positive_green": True,
    })
    if len(price_chart_labels) >= 2:
        sections.append({
            "type": "chart",
            "title": "Múltiplos de Preço — Comparativo",
            "description": "P/L, P/VPA, PSR, P/FCO, P/FCF. Menor = mais barato.",
            "chart_data": {
                "type": "bar",
                "data": {
                    "labels": price_chart_labels,
                    "datasets": [{"label": "Preço", "data": price_chart_values,
                                  "backgroundColor": "#3b82f6"}],
                },
                "options": {"responsive": True, "maintainAspectRatio": False,
                            "scales": {"y": {"beginAtZero": True}}},
            },
        })

    # ── Group 2: Múltiplos EBIT ──
    # [v2.1] New EBIT table: P/EBIT, EV/EBIT, DL/EBIT side-by-side.
    _EBIT_MULTIPLES = [
        ("P/EBIT",    "p_ebit",    "num", "Cheap if < 8; expensive if > 20",   _get_tooltip("p_ebit")),
        ("EV/EBIT",   "ev_ebit",   "num", "Cheap if < 8; expensive if > 15",   _get_tooltip("ev_ebit")),
        ("DL/EBIT",   "dl_ebit",   "num", "Dívida Líquida / EBIT. <2 baixa, >4 alta", _get_tooltip("dl_ebit")),
    ]
    ebit_rows = []
    for label, key, spec, interp, formula in _EBIT_MULTIPLES:
        value = _lookup(key)
        ebit_rows.append([{"text": label, "tooltip": formula},
                          _val_cell(key, value, spec),
                          interp if value is not None else "—"])
    sections.append({
        "title": "Múltiplos EBIT",
        "type": "table",
        "columns": ["Métrica", "Valor", "Interpretação"],
        "rows": ebit_rows,
        "negative_red": True,
        "positive_green": True,
    })

    # ── Group 3: Múltiplos EBITDA ──
    # [v2.1] New EBITDA table: P/EBITDA, EV/EBITDA, DL/EBITDA side-by-side.
    _EBITDA_MULTIPLES = [
        ("P/EBITDA",  "p_ebitda",  "num", "Cheap if < 8; expensive if > 15",   _get_tooltip("p_ebitda")),
        ("EV/EBITDA", "ev_ebitda", "num", "Cheap if < 8; expensive if > 15",   _get_tooltip("ev_ebitda")),
        ("DL/EBITDA", "net_debt_ebitda", "num", "Dívida Líq / EBITDA. <1.5 baixa, >3.5 alta", _get_tooltip("net_debt_ebitda")),
    ]
    ebitda_rows = []
    for label, key, spec, interp, formula in _EBITDA_MULTIPLES:
        value = _lookup(key)
        ebitda_rows.append([{"text": label, "tooltip": formula},
                            _val_cell(key, value, spec),
                            interp if value is not None else "—"])
    sections.append({
        "title": "Múltiplos EBITDA",
        "type": "table",
        "columns": ["Métrica", "Valor", "Interpretação"],
        "rows": ebitda_rows,
        "negative_red": True,
        "positive_green": True,
    })

    # ── Group 4: Múltiplos EV ──
    # [v2.1] EV/EBIT + EV/EBITDA moved to EBIT/EBITDA tables above. EV
    # subtab keeps EV/Sales, EV/FCF, P/EV — the EV-specific multiples.
    _EV_MULTIPLES = [
        ("EV/Sales",  "ev_sales",  "num", "Cheap if < 1; expensive if > 3",   _get_tooltip("ev_sales")),
        ("EV/FCF",    "ev_fcf",    "num", "Cheap if < 10; expensive if > 25", _get_tooltip("ev_fcf")),
        ("P/EV",      "p_ev",      "num", "Cheap if < 1; expensive if > 3",   _get_tooltip("p_ev")),
    ]
    ev_rows = []
    ev_chart_labels = []
    ev_chart_values = []
    for label, key, spec, interp, formula in _EV_MULTIPLES:
        value = _lookup(key)
        ev_rows.append([{"text": label, "tooltip": formula},
                        _val_cell(key, value, spec),
                        interp if value is not None else "—"])
        if value is not None:
            ev_chart_labels.append(label)
            ev_chart_values.append(float(value))
    sections.append({
        "title": "Múltiplos EV (Enterprise Value)",
        "type": "table",
        "columns": ["Métrica", "Valor", "Interpretação"],
        "rows": ev_rows,
        "negative_red": True,
        "positive_green": True,
    })
    if len(ev_chart_labels) >= 2:
        sections.append({
            "type": "chart",
            "title": "Múltiplos EV — Comparativo",
            "description": "EV/Sales, EV/FCF, P/EV. Menor = mais barato.",
            "chart_data": {
                "type": "bar",
                "data": {
                    "labels": ev_chart_labels,
                    "datasets": [{"label": "EV", "data": ev_chart_values,
                                  "backgroundColor": "#f59e0b"}],
                },
                "options": {"responsive": True, "maintainAspectRatio": False,
                            "scales": {"y": {"beginAtZero": True}}},
            },
        })

    # ── Group 3: Menos Comuns (heatmap) ──
    # [v1.26.1] Was a plain table — now the same colored-indicator
    # presentation as the Histórico tab's "Heatmap de Valoração —
    # Indicadores Coloridos": each row's Valor + Leitura cells carry the
    # verdict color (green = lado favorável, âmbar = faixa média,
    # vermelho = lado desfavorável). Bands are indicative (the same
    # "cheap if / expensive if" reading the old Interpretação column
    # spelled out, now encoded in color + a one-word Leitura).
    sections.append(_build_less_common_heatmap(ratios_dict, derived))

    return sections


# Heatmap cell colors — the valuation heatmap palette
# (skills/cvm/valuation/report/overview.py).
_HC_GOOD = ("rgba(34,197,94,0.2)", "#16a34a")
_HC_MID = ("rgba(245,158,11,0.2)", "#d97706")
_HC_BAD = ("rgba(220,38,38,0.2)", "#dc2626")

# key → (direction, good_bound, bad_bound, good_label, mid_label, bad_label)
#   direction "low":  value ≤ good_bound → good; ≤ bad_bound → mid; else bad
#   direction "high": value ≥ good_bound → good; ≥ bad_bound → mid; else bad
# Bands mirror the interpretation text each row used to carry.
_LESS_COMMON_BANDS = {
    "apa": ("low", 1.0, 2.0, "Barata", "Na faixa", "Cara"),
    "ppa": ("low", 1.0, 3.0, "Pouco alavancado", "Alavancagem média",
            "Muito alavancado"),
    "rbpa": ("low", 1.0, 3.0, "Barata", "Na faixa", "Cara"),
    # [WebUI 2.0.4] P/CG rebanded to the uploaded sheet (p_capital_giro.
    # png — the 5–10 blue hill): ≤5 Barata · 5–10 Na faixa · >10 Cara
    # (was 2.0/6.0, off-sheet).
    "p_cg": ("low", 5.0, 10.0, "Barata", "Na faixa", "Cara"),
    "p_db": ("low", 5.0, 15.0, "Barata", "Na faixa", "Cara"),
    "price_to_tangible_book": ("low", 1.0, 3.0, "Barata", "Na faixa", "Cara"),
    "a_p_inverse": ("high", 1.0, 0.5, "Favorável", "Faixa média",
                    "Desfavorável"),
    "financial_leverage": ("low", 1.5, 3.0, "Alavancagem baixa",
                           "Alavancagem média", "Alavancagem alta"),
    "p_vpa": ("low", 1.0, 3.0, "Barata", "Na faixa", "Cara"),
}


def _build_less_common_heatmap(ratios_dict: dict | None,
                               derived: dict) -> dict:
    """'Múltiplos Menos Comuns' as a colored heatmap section.

    Columns: Métrica (formula tooltip) | Valor (colored) | Leitura
    (colored one-word verdict). Rows with no value keep the "—" cell
    (uncolored) — absence is not a verdict.
    """

    def _lookup(key: str) -> Any:
        v = _safe_get(ratios_dict, key)
        if v is None:
            v = derived.get(key)
        return v

    rows: list[list[Any]] = []
    for label, key, spec, interp in _MULTIPLES_LESS_COMMON:
        value = _lookup(key)
        formula = _get_tooltip(key) or _get_tooltip(key.replace("_", ""))
        metric_cell: Any = {"text": label, "tooltip": formula}
        if value is None:
            rows.append([metric_cell,
                         {"text": "—", "bg": "", "color": ""},
                         {"text": "—", "bg": "", "color": ""}])
            continue
        try:
            num = float(value)
        except (TypeError, ValueError):
            num = None
        band = _LESS_COMMON_BANDS.get(key)
        if num is not None and band:
            direction, good_b, bad_b, good_l, mid_l, bad_l = band
            if direction == "low":
                bg, fg, verdict = (( *_HC_GOOD, good_l) if num <= good_b
                                    else ((*_HC_MID, mid_l) if num <= bad_b
                                          else (*_HC_BAD, bad_l)))
            else:
                bg, fg, verdict = (( *_HC_GOOD, good_l) if num >= good_b
                                    else ((*_HC_MID, mid_l) if num >= bad_b
                                          else (*_HC_BAD, bad_l)))
            value_cell = {"text": _fmt(value, spec), "bg": bg, "color": fg}
            verdict_cell = {"text": verdict, "bg": bg, "color": fg,
                            "tooltip": interp}
        else:
            value_cell = {"text": _fmt(value, spec), "bg": "", "color": ""}
            verdict_cell = {"text": "—", "bg": "", "color": "",
                            "tooltip": interp}
        rows.append([metric_cell, value_cell, verdict_cell])

    return {
        "title": "Múltiplos Menos Comuns",
        "type": "heatmap",
        "description": (
            "Múltiplos de balanço menos observados, com leitura colorida: "
            "verde = lado favorável da faixa · âmbar = faixa média · "
            "vermelho = lado desfavorável. Faixas indicativas (setoriais "
            "divergem) — pare o mouse na métrica para a fórmula."
        ),
        "columns": ["Métrica", "Valor", "Leitura"],
        "rows": rows,
    }


def build_per_share_sections(ratios_dict: dict | None) -> list[dict]:
    """Build the Per-share tab sections: table + bar chart.

    Table columns: [Métrica, Valor (R$), Preço/Valor]
    The Preço/Valor column shows the price multiple (price / per-share value)
    where one is known (P/L for LPA, P/VPA for VPA, PSR for RPA); otherwise
    we compute it locally as price / per_share_value when both are present.

    [WebUI 2.0.4] Two fixes:
      - The ratio-key rows read straight now. In the ratios mode the keys
        rbpa · cgpa · dbpa · apa · ppa carry the P/ MULTIPLE (the
        compute_all_ratios overwrite the manual per-share restores never
        covered), so the old table showed the two columns SWAPPED — the
        P/RB multiple formatted as "R$ 4,62" in Valor (R$) and the true
        per-share 24,44 in Preço/Valor. Now: the Valor (R$) cell shows
        the TRUE per-share value (price / the multiple — the same
        number _derive_per_share carries for cgpa/dbpa) and the
        Preço/Valor cell shows the multiple itself, wearing its ladder
        chip via the key router (P/RB · P/CG · P/DB · P/Ativos ·
        P/Passivos — the pvp/p_cg hills).
      - The DPA row's Preço/Valor cell carries the DIVIDEND YIELD (the
        % read of the same relation — DPA/Preço) with the yield ladder
        chip; the price/DPA cover multiple (a 37,9-style number) reads
        useless and has no ladder.
      - The RPA row's Valor (R$) cell wears the new RPA ladder (the
        rps router key — the LPA.png shape scaled, the user's ask).
      - [WebUI v2.0.5] The rbpa · cgpa · dbpa · apa · ppa rows' Valor (R$)
        cells wear the per-share ladders (skills/_colors/pershare.py):
        CGPA the p_capital_giro.png hill verbatim (the user's reference
        for this row), the others the designed shapes — the router reads
        the TRUE per-share value (price / the multiple), NEVER the P/
        multiple the same keys carry in the ratios dict.
    """
    sections: list[dict] = []
    derived = _derive_per_share(ratios_dict)

    price = _safe_get(ratios_dict, "price")

    def _lookup(key: str) -> Any:
        v = _safe_get(ratios_dict, key)
        if v is None:
            v = derived.get(key)
        return v

    # [WebUI 2.0.4] The ratios-mode keys that carry the P/ MULTIPLE (see
    # docstring) — their true per-share value is price / the multiple
    # (== X_total / shares).
    _P_RATIO_KEYS = {"rbpa", "cgpa", "dbpa", "apa", "ppa"}

    rows: list[list[str]] = []
    chart_labels: list[str] = []
    chart_data: list[float | None] = []

    for label, value_key, ratio_key in _PER_SHARE_ITEMS:
        if value_key in _P_RATIO_KEYS:
            multiple = _safe_get(ratios_dict, value_key)  # the P/ ratio
            value = derived.get(value_key)
            if value is None:
                value = _safe_div(price, multiple)
            ratio_value = multiple
            ratio_cell_key = value_key  # the router knows the multiple
        else:
            value = _lookup(value_key)
            if ratio_key:
                ratio_value = _lookup(ratio_key)
            else:
                # Compute price / value locally.
                ratio_value = _safe_div(price, value)
            ratio_cell_key = ratio_key
        # [v1.8] Add tooltip/formula column.
        formula = _get_tooltip(value_key) or f"{label} = valor total / total de ações"
        # [WebUI 2.0.3] The Valor (R$) cell chips per the family: LPA the
        # lpa.png ladder, VPA the vpa-family sheet, DPA the DPA ladder,
        # RPA the new RPA ladder (the same scheme the overview's
        # Valores por Ação rows wear). The ratio-key rows (rbpa · cgpa ·
        # dbpa · apa · ppa) were plain BRL cells until 2.0.5.
        # [WebUI 2.0.4] The Preço/Valor column: LPA→P/L, VPA→P/VPA,
        # RPA→PSR (the ratio_key lookups) + the ratio-key rows' own
        # multiples (P/RB · P/CG · P/DB · P/Ativos · P/Passivos — the
        # key router chips every one) + the DPA row's Dividend Yield.
        # [WebUI 2.0.5] The ratio-key rows' Valor (R$) cells wear the new
        # per-share ladders (pershare.py — CGPA the uploaded hill).
        if value_key == "dpa" and _dpa_range_color is not None and value is not None:
            try:
                c = _dpa_range_color(float(value))
                val_cell = {"text": _fmt(value, "brl_full"),
                            "chip": {"bg": c["bg"], "color": c["color"],
                                     "range": c["range"]}} if c.get("bg") else _fmt(value, "brl_full")
            except (TypeError, ValueError):
                val_cell = _fmt(value, "brl_full")
        elif value_key in _P_RATIO_KEYS:
            # [WebUI 2.0.5] the TRUE per-share R$, chipped by its own
            # per-share ladder (NOT the multiple router — the same key
            # names carry the P/ multiple in the ratios dict).
            val_cell = _fmt(value, "brl_full")
            if value is not None and _pershare_chip is not None:
                try:
                    chip = _pershare_chip(value_key, float(value))
                except (TypeError, ValueError):
                    chip = None
                if chip:
                    val_cell = {"text": _fmt(value, "brl_full"), "chip": chip}
        else:
            val_cell = _val_cell(value_key, value, "brl_full")
        if value_key == "dpa":
            # [WebUI 2.0.4] DPA's price-relative in its useful form: the
            # DIVIDEND YIELD (DPA/Preço) with the yield ladder chip — the
            # % read (the 37,9-style cover multiple degrades to it as the
            # fallback when the yield is missing).
            dy = _safe_get(ratios_dict, "dividend_yield")
            dy_cell = None
            if dy is not None and _dy_range_color is not None:
                try:
                    c = _dy_range_color(float(dy))
                    if c.get("bg"):
                        dy_cell = {"text": _fmt(dy, "pct"),
                                   "chip": {"bg": c["bg"], "color": c["color"],
                                            "range": c["range"]}}
                except (TypeError, ValueError):
                    dy_cell = None
            ratio_cell = (dy_cell if dy_cell is not None
                          else _fmt(ratio_value, "num"))
        elif ratio_cell_key:
            ratio_cell = _val_cell(ratio_cell_key, ratio_value, "num")
        else:
            ratio_cell = _fmt(ratio_value, "num")
        rows.append([{"text": label, "tooltip": formula}, val_cell, ratio_cell])
        # Collect for chart (skip DPA — usually much smaller than LPA/VPA/RPA;
        # but include for completeness).
        chart_labels.append(label)
        chart_data.append(value)

    sections.append({
        "title": "Per-share Values (R$)",
        "type": "table",
        "columns": ["Métrica", "Valor (R$)", "Preço/Valor"],
        "rows": rows,
        "negative_red": True,
        "positive_green": True,
        "note": (
            "Valores por ação em R$ + o múltiplo de preço correspondente. "
            "A linha DPA mostra o Dividend Yield (DPA/Preço) na coluna "
            "Preço/Valor. RBPA/APA/PPA dependem dos componentes do "
            "balanço — '—' quando ausentes."
        ),
    })

    # ── Bar chart: per-share values side-by-side ──
    if any(v is not None for v in chart_data):
        sections.append({
            "type": "chart",
            "title": "Valores por Ação — Comparativo",
            "description": "LPA, VPA, DPA, RPS e derivados. Mostra o valor por ação de cada métrica.",
            "chart_data": {
                "type": "bar",
                "data": {
                    "labels": chart_labels,
                    "datasets": [{
                        "label": "Per-share (R$)",
                        "data": [v if v is not None else 0 for v in chart_data],
                        "backgroundColor": "#3b82f6",
                    }],
                },
                "options": {
                    "responsive": True,
                    "maintainAspectRatio": False,
                    "scales": {
                        "y": {"beginAtZero": True},
                    },
                    "plugins": {
                        "legend": {"display": False},
                    },
                },
            },
        })

    return sections
