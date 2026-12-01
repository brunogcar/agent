"""report/overview.py — Overview tab builders.

Contains the top-level KPI cards + Overview tab sections + radar + heatmap
builders. Each builder returns a section dict shaped for the dashboard
template (see module docstring in ``__init__.py`` for the section schema).

Builders:
  - build_overview_kpis       — 6 KPI cards (top-level dashboard payload)
  - build_overview_sections   — 3 grouped tables (Mercado / Resultado / Balanço)
  - build_valuation_radar     — radar chart, 6 normalized dimensions
  - build_valuation_heatmap   — color-coded valuation metrics table
"""
from __future__ import annotations

from skills.cvm.valuation.report._helpers import _safe_get, _fmt
from skills.cvm._shared_report.tooltips import get_tooltip as _get_tooltip

# [v1.28.9] The ROIC/ROE/ROA chip helper (skills/_colors/profitability.py
# via the profitability report module) — the ROE KPI card and the
# Resultado (TTM) ROE/ROA/ROIC rows wear the same scheme the Comparação
# grid and the Retornos grid wear.
try:
    from skills.cvm.valuation.report.profitability import _prof_chip
except Exception:  # pragma: no cover
    _prof_chip = None

# [v1.28.9] The DPA range chip (skills/_colors/dpa.py) — the DPA (TTM)
# row of Métricas de Mercado, the Per-share DPA row and the all-metrics
# dpa row wear the same DPA.png ladder the proventos tables/charts wear.
try:
    from skills._colors.dpa import dpa_range_color as _dpa_range_color
except Exception:  # pragma: no cover
    _dpa_range_color = None

# [WebUI 2.0.1] The dividend-yield range chip (skills/_colors/divyield.py)
# — the user's ask: "Métricas de Mercado table — Dividend Yield and DPA
# (TTM) didnt get the color scheme for them". The Dividend Yield row
# wears the same 11-range yield ladder (salmon → gold → sage → green →
# blue) the proventos views wear; DPA (TTM) already wore its own
# (v1.28.9) — both rows now read chipped.
try:
    from skills._colors.divyield import divyield_range_color as _dy_range_color
except Exception:  # pragma: no cover
    _dy_range_color = None

# [WebUI 2.0.3] The MULTIPLES family ladders (skills/_colors/multiples.py
# — the five uploaded sheets of the round: pl-psr, the p_vp family, the
# vpa+EBIT/EBITDA family, dl_ebit-dl_ebitda, lpa) via the key router.
# The KPI cards' P/L / P/VPA / EV/EBITDA and the Mercado rows' P/L /
# P/VPA / EV/EBITDA / PSR + the Per-share LPA / VPA rows wear them — the
# HEATMAP stays chip-free (the user's 2.0.1 rule: "here isn't to apply
# color scheme as its heatmap").
try:
    from skills._colors.multiples import multiples_chip as _mult_chip
except Exception:  # pragma: no cover
    _mult_chip = None


def _chip_for(key: str, raw) -> dict | None:
    """Chip for a ROIC/ROE/ROA row value (None when N/A)."""
    if _prof_chip is None or key not in ("roe", "roa", "roic"):
        return None
    return _prof_chip(raw)


def _multiples_chip(key: str, raw) -> dict | None:
    """[WebUI 2.0.3] Chip for a multiples-family row value — the key
    router picks the ladder (None when the key has no family / N/A)."""
    if _mult_chip is None or raw is None:
        return None
    try:
        return _mult_chip(key, float(raw))
    except (TypeError, ValueError):
        return None


def _dpa_chip(raw) -> dict | None:
    """Chip for a DPA row value (None when N/A) — the DPA.png ladder."""
    if _dpa_range_color is None or raw is None:
        return None
    try:
        c = _dpa_range_color(float(raw))
    except (TypeError, ValueError):
        return None
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


def _dy_chip(raw) -> dict | None:
    """[WebUI 2.0.1] Chip for a Dividend Yield row value (a FRACTION —
    0.0264 = 2,64%): the yield ladder's 11 bands (None when N/A)."""
    if _dy_range_color is None or raw is None:
        return None
    try:
        c = _dy_range_color(float(raw))
    except (TypeError, ValueError):
        return None
    return {"bg": c["bg"], "color": c["color"], "range": c["range"]} \
        if c.get("bg") else None


# ── KPI cards (top-level, not inside a section) ──────────────────────────────

def build_overview_kpis(ratios_dict: dict | None) -> list[dict]:
    """Build the 6 KPI cards for the dashboard top-level kpis list."""
    kpis = [
        {"label": "P/L",            "value": _fmt(_safe_get(ratios_dict, "p_l"),            "num")},
        {"label": "P/VPA",          "value": _fmt(_safe_get(ratios_dict, "p_vpa"),          "num")},
        {"label": "EV/EBITDA",      "value": _fmt(_safe_get(ratios_dict, "ev_ebitda"),      "num")},
        {"label": "Dividend Yield", "value": _fmt(_safe_get(ratios_dict, "dividend_yield"), "pct")},
        {"label": "Market Cap",     "value": _fmt(_safe_get(ratios_dict, "market_cap"),     "brl")},
    ]
    # [v1.28.9] The ROE KPI wears the ROIC/ROE/ROA scheme chip.
    roe_raw = _safe_get(ratios_dict, "roe")
    roe_card = {"label": "ROE", "value": _fmt(roe_raw, "pct")}
    chip = _chip_for("roe", roe_raw)
    if chip:
        roe_card["chip"] = chip
    kpis.append(roe_card)
    # [WebUI 2.0.3] The P/L · P/VPA · EV/EBITDA KPI cards wear their
    # multiples-family ladders (pl-psr · pvp · ebit_ebitda — the three
    # headline cards the ratios dict always carries).
    for i, key in enumerate(("p_l", "p_vpa", "ev_ebitda")):
        chip = _multiples_chip(key, _safe_get(ratios_dict, key))
        if chip:
            kpis[i]["chip"] = chip
    # [WebUI 2.0.4] The Dividend Yield KPI card wears the yield ladder
    # chip too — the user's report: "Dividend Yield KPI doesnt have its
    # color scheme applied" (the Mercado row already did, since 2.0.1;
    # the card now matches). The ladder reads the FRACTION (0.0264 =
    # 2,64%), the ratio's own unit.
    dy_chip = _dy_chip(_safe_get(ratios_dict, "dividend_yield"))
    if dy_chip:
        kpis[3]["chip"] = dy_chip
    return kpis


# ── Tab 1: Overview -- summary text + price details collapsible ──────────────

def build_overview_sections(ratios_dict: dict | None) -> list[dict]:
    """Build the Overview tab sections: two_column layout matching financials.

    [v2.1] Converted from 3 separate tables to 2 two_column blocks (like
    financials dashboard):
      Block 1: Métricas de Mercado (left) | Resultado TTM (right)
      Block 2: Balanço Patrimonial (left) | Per-share (right)
    """
    sections: list[dict] = []

    # ── Block 1 left: Métricas de Mercado ──
    _MERCADO_ITEMS = [
        ("Market Cap",         "market_cap",         "brl", "Market Cap = Preço × Total de Ações. Valor de mercado da empresa."),
        ("EV",                 "ev",                 "brl", "Enterprise Value = Market Cap + Dívida Líquida"),
        ("P/L",                "p_l",                "num", _get_tooltip("lpa")),
        ("P/VPA",              "p_vpa",              "num", _get_tooltip("vpa")),
        ("EV/EBITDA",          "ev_ebitda",          "num", _get_tooltip("ev_ebitda")),
        ("Dividend Yield",     "dividend_yield",     "pct", _get_tooltip("dpa")),
        ("PSR",                "psr",                "num", _get_tooltip("rps")),
        ("DPA (TTM)",          "dpa",                "brl_full", "Dividendos por Ação = Dividendos pagos / total de ações"),
    ]
    mercado_rows: list[dict] = []
    for label, key, spec, tooltip in _MERCADO_ITEMS:
        raw = _safe_get(ratios_dict, key)
        row = {"label": label, "value": _fmt(raw, spec), "tooltip": tooltip}
        # [v1.28.9] The DPA (TTM) row wears the DPA range chip.
        # [WebUI 2.0.1] The Dividend Yield row wears the yield ladder chip
        # (the user's ask — the same scheme every proventos yield view
        # wears; the ladder reads fractions, the raw ratio's own unit).
        # [WebUI 2.0.3] The P/L · P/VPA · EV/EBITDA · PSR rows wear the
        # multiples-family ladders (the user's five new sheets).
        if key == "dpa":
            chip = _dpa_chip(raw)
            if chip:
                row["chip"] = chip
        elif key == "dividend_yield":
            chip = _dy_chip(raw)
            if chip:
                row["chip"] = chip
        else:
            chip = _multiples_chip(key, raw)
            if chip:
                row["chip"] = chip
        mercado_rows.append(row)

    # ── Block 1 right: Resultado TTM ──
    _RESULTADO_ITEMS = [
        ("Receita Líquida",    "receita_liquida",    "brl", "Receita total após deduções (DRE 3.01)"),
        ("EBITDA",             "ebitda",             "brl", "EBIT + D&A (Depreciação e Amortização)"),
        ("Lucro Líquido",      "lucro_liquido",      "brl", "Lucro/Prejuízo Consolidado (DRE 3.11)"),
        ("ROE",                "roe",                "pct", _get_tooltip("roe")),
        ("ROA",                "roa",                "pct", _get_tooltip("roa")),
        ("ROIC",               "roic",               "pct", _get_tooltip("roic")),
    ]
    resultado_rows = []
    for label, key, spec, tooltip in _RESULTADO_ITEMS:
        raw = _safe_get(ratios_dict, key)
        row = {"label": label, "value": _fmt(raw, spec), "tooltip": tooltip}
        # [v1.28.9] ROE/ROA/ROIC rows wear the ROIC/ROE/ROA scheme chip.
        chip = _chip_for(key, raw)
        if chip:
            row["chip"] = chip
        resultado_rows.append(row)

    sections.append({
        "type": "two_column",
        "left_title": "Métricas de Mercado",
        "left_rows": mercado_rows,
        "right_title": "Resultado (TTM)",
        "right_rows": resultado_rows,
        "negative_red": True,
        "positive_green": True,
    })

    # ── Block 2 left: Balanço Patrimonial ──
    _BALANCO_ITEMS = [
        ("Patrimônio Líquido", "patrimonio_liquido", "brl", "Capital próprio dos acionistas (BPP 2.03)"),
        ("Dívida Bruta",       "divida_bruta",       "brl", "Empréstimos Circ + Não Circ (2.01.04 + 2.02.01)"),
        ("Caixa",              "caixa",              "brl", "Caixa e Equivalentes (BPA 1.01.01)"),
        ("Total de Ações",     "total_shares",       "int", "Total de ações outstanding (FRE)"),
    ]
    balanco_rows = [
        {"label": label, "value": _fmt(_safe_get(ratios_dict, key), spec), "tooltip": tooltip}
        for label, key, spec, tooltip in _BALANCO_ITEMS
    ]

    # ── Block 2 right: Per-share Values ──
    _PERSHARE_ITEMS = [
        ("LPA",  "lpa",  "brl_full", "Lucro por Ação = Lucro Líquido / total de ações"),
        ("VPA",  "vpa",  "brl_full", "Valor Patrimonial por Ação = PL / total de ações"),
        ("DPA",  "dpa",  "brl_full", "Dividendos por Ação = Dividendos pagos / total de ações"),
        ("RPA",  "rps",  "brl_full", "Receita por Ação = Receita Líquida / total de ações"),
    ]
    pershare_rows: list[dict] = []
    for label, key, spec, tooltip in _PERSHARE_ITEMS:
        raw = _safe_get(ratios_dict, key)
        row = {"label": label, "value": _fmt(raw, spec), "tooltip": tooltip}
        # [v1.28.9] The Per-share DPA row wears the same DPA chip as the
        # Métricas de Mercado DPA (TTM) row — same value, same page.
        # [WebUI 2.0.3] The LPA and VPA rows wear their ladders (lpa.png
        # and the vpa family sheet — the user's round).
        if key == "dpa":
            chip = _dpa_chip(raw)
            if chip:
                row["chip"] = chip
        else:
            chip = _multiples_chip(key, raw)
            if chip:
                row["chip"] = chip
        pershare_rows.append(row)

    sections.append({
        "type": "two_column",
        "left_title": "Balanço Patrimonial",
        "left_rows": balanco_rows,
        "right_title": "Valores por Ação",
        "right_rows": pershare_rows,
        "negative_red": True,
        "positive_green": True,
    })

    return sections


# ── V8: Radar chart — multidimensional valuation comparison ──────────────────

def build_valuation_radar(ratios_dict: dict | None) -> dict | None:
    """Build a radar chart comparing key valuation dimensions.

    Shows 6 axes: Valuation (inverse of P/L), Profitability (ROE), Growth
    (revenue_growth_1y), Liquidity (current_ratio), Leverage (inverse of
    D/E), and Margin (net_margin). All values are normalized to 0-100 scale
    so they fit on one radar.

    Returns a chart section dict, or None if fewer than 3 metrics are available.
    """
    if not isinstance(ratios_dict, dict):
        return None

    def _norm_pl(pl):
        """Normalize P/L to 0-100 (lower P/L = better = higher score)."""
        if pl is None or pl <= 0:
            return None
        # P/L of 5 = 100 (very cheap), P/L of 25 = 20 (expensive)
        return max(0, min(100, 100 - (pl - 5) * 4))

    def _norm_pct(val, max_val=0.5):
        """Normalize a percentage (fraction) to 0-100."""
        if val is None:
            return None
        return max(0, min(100, (val / max_val) * 100))

    def _norm_ratio(val, max_val=2.0):
        """Normalize a ratio to 0-100."""
        if val is None:
            return None
        return max(0, min(100, (val / max_val) * 100))

    def _norm_inverse(val, max_val=2.0):
        """Normalize inverse (lower = better): 100 - normalized."""
        if val is None:
            return None
        return max(0, 100 - min(100, (val / max_val) * 100))

    pl_score = _norm_pl(_safe_get(ratios_dict, "p_l"))
    roe_score = _norm_pct(_safe_get(ratios_dict, "roe"), 0.4)
    growth_score = _norm_pct(_safe_get(ratios_dict, "revenue_growth_1y"), 0.3)
    liq_score = _norm_ratio(_safe_get(ratios_dict, "current_ratio"), 3.0)
    lev_score = _norm_inverse(_safe_get(ratios_dict, "debt_equity"), 3.0)
    margin_score = _norm_pct(_safe_get(ratios_dict, "net_margin"), 0.3)

    scores = [pl_score, roe_score, growth_score, liq_score, lev_score, margin_score]
    if sum(1 for s in scores if s is not None) < 3:
        return None

    chart_data = {
        "type": "radar",
        "data": {
            "labels": ["Valoração", "Rentabilidade", "Crescimento", "Liquidez", "Alavancagem", "Margem"],
            "datasets": [{
                "label": "Score (0-100)",
                "data": scores,
                "borderColor": "#0d9488",
                "backgroundColor": "rgba(13,148,136,0.15)",
                "pointBackgroundColor": "#0d9488",
                "pointBorderColor": "#fff",
                "pointHoverBackgroundColor": "#fff",
                "pointHoverBorderColor": "#0d9488",
                "borderWidth": 2,
            }],
        },
        "options": {
            "responsive": True,
            "maintainAspectRatio": False,
            "scales": {
                "r": {
                    "beginAtZero": True,
                    "max": 100,
                    "ticks": {"stepSize": 20},
                    "pointLabels": {"font": {"size": 12}},
                },
            },
            "plugins": {
                "legend": {"display": True, "position": "top"},
                "tooltip": {"mode": "index", "intersect": False},
            },
        },
    }

    return {
        "type": "chart",
        "title": "Radar de Valoração — Visão Multidimensional",
        "description": (
            "Score 0-100 por dimensão. Valoração: P/L inverso (menor = melhor). "
            "Rentabilidade: ROE. Crescimento: receita 1Y. Liquidez: corrente. "
            "Alavancagem: D/E inverso (menor = melhor). Margem: líquida."
        ),
        "chart_data": chart_data,
    }


# ── V9: Heatmap — valuation metrics color-coded ──────────────────────────────

def build_valuation_heatmap(ratios_dict: dict | None) -> dict | None:
    """Build a heatmap table of valuation metrics with color coding.

    Each metric is color-coded: green (good), yellow (neutral), red (bad).
    Colors are based on standard valuation thresholds.

    [WebUI 2.0.1] The user's round: "add tool tips / ROA is missing / here
    isn't to aply color scheme as its heatmap":
      - The METRIC NAMES now carry the shared formula tooltip (the
        {text, tooltip} col-0 shape the Histórico heatmap has used since
        v1.24 — the formula registry, not the threshold line the VALUE
        cell already carries);
      - ROA joins right after ROE (the ROE/ROA/ROIC trio the Margens +
        Resultado tables read — >8% bom, <4% ruim);
      - NO chips here — the heat coloring IS the scheme (the user's
        "here isn't to apply color scheme as it's a heatmap"; the ROE
        KPI card + the Resultado TTM rows keep their chips).

    Returns a heatmap section dict, or None if no data available.
    """
    if not isinstance(ratios_dict, dict):
        return None

    _HEATMAP_TOOLTIPS = {
        "P/L": "Preço / Lucro por Ação. <10 barato, >25 caro.",
        "P/VPA": "Preço / Valor Patrimonial por Ação. <1 barato, >3 caro.",
        "EV/EBITDA": "Enterprise Value / EBITDA. <8 barato, >15 caro.",
        "ROE": "Lucro Líquido / PL. >20% bom, <10% ruim.",
        "ROA": "Lucro Líquido / Ativo Total. >8% bom, <4% ruim.",
        "ROIC": "NOPAT / Capital Investido. >12% bom, <7% ruim.",
        "Margem Líquida": "Lucro / Receita. >15% bom, <5% ruim.",
        "Margem EBITDA": "EBITDA / Receita. >25% bom, <10% ruim.",
        "D/E": "Dívida / PL. <0,5 bom, >2,0 ruim.",
        "Liquidez Corrente": "Ativo Circ / Passivo Circ. >1,5 bom, <1,0 ruim.",
        "Dividend Yield": "Dividendos / Preço. >5% bom, <2% ruim.",
    }
    # [WebUI 2.0.1] Metric label → the shared FORMULA tooltip registry key
    # (the same source every other tooltip reads — _get_tooltip).
    _METRIC_FORMULAS = {
        "P/L": "lpa", "P/VPA": "vpa", "EV/EBITDA": "ev_ebitda",
        "ROE": "roe", "ROA": "roa", "ROIC": "roic",
        "Margem Líquida": "net_margin", "Margem EBITDA": "ebitda_margin",
        "D/E": "debt_equity", "Liquidez Corrente": "current_ratio",
        "Dividend Yield": "dpa",
    }

    def _heat(val, good_max, bad_max, reverse=False, tooltip=""):
        """Return {text, bg, color} based on value vs thresholds.
        reverse=True means lower is better (e.g. P/L)."""
        if val is None:
            return {"text": "—", "bg": "", "color": "", "tooltip": tooltip}
        if reverse:
            if val <= good_max:
                return {"text": f"{val:.2f}", "bg": "rgba(34,197,94,0.2)", "color": "#16a34a", "tooltip": tooltip}
            elif val <= bad_max:
                return {"text": f"{val:.2f}", "bg": "rgba(245,158,11,0.2)", "color": "#d97706", "tooltip": tooltip}
            else:
                return {"text": f"{val:.2f}", "bg": "rgba(220,38,38,0.2)", "color": "#dc2626", "tooltip": tooltip}
        else:
            if val >= good_max:
                return {"text": f"{val*100:.1f}%", "bg": "rgba(34,197,94,0.2)", "color": "#16a34a", "tooltip": tooltip}
            elif val >= bad_max:
                return {"text": f"{val*100:.1f}%", "bg": "rgba(245,158,11,0.2)", "color": "#d97706", "tooltip": tooltip}
            else:
                return {"text": f"{val*100:.1f}%", "bg": "rgba(220,38,38,0.2)", "color": "#dc2626", "tooltip": tooltip}

    def _heat_ratio(val, good_min, bad_min, tooltip=""):
        """For ratios where higher = better (e.g. current_ratio)."""
        if val is None:
            return {"text": "—", "bg": "", "color": "", "tooltip": tooltip}
        if val >= good_min:
            return {"text": f"{val:.2f}", "bg": "rgba(34,197,94,0.2)", "color": "#16a34a", "tooltip": tooltip}
        elif val >= bad_min:
            return {"text": f"{val:.2f}", "bg": "rgba(245,158,11,0.2)", "color": "#d97706", "tooltip": tooltip}
        else:
            return {"text": f"{val:.2f}", "bg": "rgba(220,38,38,0.2)", "color": "#dc2626", "tooltip": tooltip}

    def _metric(label: str) -> dict:
        """[WebUI 2.0.1] Col-0 cell — the label + the shared formula
        tooltip (the Histórico heatmap's {text, tooltip} shape)."""
        tip = _get_tooltip(_METRIC_FORMULAS.get(label, ""))
        return {"text": label, "tooltip": tip} if tip else label

    rows = [
        [_metric("P/L"), _heat(_safe_get(ratios_dict, "p_l"), 10, 25, reverse=True, tooltip=_HEATMAP_TOOLTIPS["P/L"])],
        [_metric("P/VPA"), _heat(_safe_get(ratios_dict, "p_vpa"), 1.0, 3.0, reverse=True, tooltip=_HEATMAP_TOOLTIPS["P/VPA"])],
        [_metric("EV/EBITDA"), _heat(_safe_get(ratios_dict, "ev_ebitda"), 8, 15, reverse=True, tooltip=_HEATMAP_TOOLTIPS["EV/EBITDA"])],
        [_metric("ROE"), _heat(_safe_get(ratios_dict, "roe"), 0.20, 0.10, tooltip=_HEATMAP_TOOLTIPS["ROE"])],
        [_metric("ROA"), _heat(_safe_get(ratios_dict, "roa"), 0.08, 0.04, tooltip=_HEATMAP_TOOLTIPS["ROA"])],
        [_metric("ROIC"), _heat(_safe_get(ratios_dict, "roic"), 0.12, 0.07, tooltip=_HEATMAP_TOOLTIPS["ROIC"])],
        [_metric("Margem Líquida"), _heat(_safe_get(ratios_dict, "net_margin"), 0.15, 0.05, tooltip=_HEATMAP_TOOLTIPS["Margem Líquida"])],
        [_metric("Margem EBITDA"), _heat(_safe_get(ratios_dict, "ebitda_margin"), 0.25, 0.10, tooltip=_HEATMAP_TOOLTIPS["Margem EBITDA"])],
        [_metric("D/E"), _heat(_safe_get(ratios_dict, "debt_equity"), 0.5, 2.0, reverse=True, tooltip=_HEATMAP_TOOLTIPS["D/E"])],
        [_metric("Liquidez Corrente"), _heat_ratio(_safe_get(ratios_dict, "current_ratio"), 1.5, 1.0, tooltip=_HEATMAP_TOOLTIPS["Liquidez Corrente"])],
        [_metric("Dividend Yield"), _heat(_safe_get(ratios_dict, "dividend_yield"), 0.05, 0.02, tooltip=_HEATMAP_TOOLTIPS["Dividend Yield"])],
    ]

    return {
        "type": "heatmap",
        "title": "Heatmap de Valoração — Indicadores Coloridos",
        "description": (
            "Verde = bom, Amarelo = neutro, Vermelho = ruim. "
            "Thresholds baseados em práticas de valuation para B3."
        ),
        "columns": ["Métrica", "Valor"],
        "rows": rows,
    }
