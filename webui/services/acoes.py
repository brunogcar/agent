"""webui/services/acoes.py — Mercado page / Ações family data service (DDM).

[v1.17] The Ações family of the ``/webui/mercado`` page — a reorganized
take on the static ``acoes_dashboard.html`` reference (built by
skills/ddm/acoes/modes/dashboard.py: 1 flat tab — 4 KPIs + the 26-range
price-distribution bar chart + the sortable stocks table). Sixth family
of the Mercado page (focus v1.12, fluxo v1.13, índices v1.14, inflação
v1.15, juros v1.16) — the B3 listed stocks scraped from
the DDM source (~370 tickers: Ticker | Nome | Negócios |
Última (R$) | Variação).

The headline of v1.17 is the EVOLUTION: the /acoes page is a LIVE quote
table with no history, so the data source now ACCUMULATES one snapshot
per sync in ``stocks_history`` (v2 of the sync engine — the first sync
after the upgrade also preserves the previous ``stocks`` snapshot). The
Evolução subtab charts the price distribution OVER TIME from those
snapshots — the 100% stacked area (each band a price range in the
shared palette's color, bands summing to exactly 100% on every date) +
the absolute counts — the reference-chart style for distribution
monitoring.

Per the v1.8–v1.16 reorganization spirit the static's gaps get fixed,
not copied:

  overview → "onde estão os preços?"            (os 4 KPIs do estático
              + 2 novos que a distribuição pede — Faixa Mais Comum e
              Preço Mediano; a distribuição de preços em barras (as 26
              faixas da paleta) + o Top 10 Mais Negociadas — quem
              domina o pregão, inédito — + a tabela completa ordenável)
  evolucao → "como a distribuição se move?"     (inédita: o estático
              só conhecia o dia corrente. A área 100% empilhada — um
              ponto por snapshot diário — + a visão absoluta + a tabela
              por data com bandas agrupadas; <2 snapshots degradam em
              nota explicando o acúmulo — o caso vazio cai no snapshot
              atual, que é exatamente o que o próximo sync preserva)

Improvements over the static dashboard:
  - The evolution itself (the static had NO time dimension — the page
    carries no history; v1.17 stores it).
  - The Top 10 Mais Negociadas chart is NEW (the static answered "quem
    domina o volume?" only by scrolling its table).
  - The overview KPI set grows from 4 to 6 with Faixa Mais Comum and
    Preço Mediano (the two single-glance reads of the distribution).
  - The evolução table groups the 26 ranges into 5 readable bands
    (< R$ 5 / 5–15 / 15–50 / 50–100 / ≥ 100) — the 26-range detail
    lives in the charts; the ⓘ of each date carries its top-3 faixas.
  - Skill-side fixes shipped together (skill v2): PT-BR accents in
    every user-facing string ("Ações", "Negócios", "Distribuição de
    Preços"… — the juros/inflation statics always had them), the stale
    "16 colored bars" → 22 ranges (26 since the [v2.0.12] BDR-overflow
    round), and the evolution sections in the static dashboard itself.

Every method returns the v1.7 FLAT contract payload
(``{"status": "ok", "kpis"?, "sections"}``) and takes NO ticker — the
listed universe is market-wide. The adapters registry dispatches these
through the v1.11 ticker-less path and the generic endpoint
``GET /api/webui/mercado/sections/{key}`` serves them; all subtabs
render through the generic renderer (loadAcoesSubtab → valKpisHtml +
valSectionsHtml + mountValCharts in app.js).

Data layer = the SAME query engine the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.ddm.acoes.query_engine`` (memory_db/ddm/acoes.db —
    stocks: ~370 rows, the current snapshot; stocks_history: the
    evolution store, one snapshot per sync day since the v2 schema)

Numerics = the skill's shared helpers (``skills/ddm/acoes/helpers.py``):
  ``distribution_snapshots`` buckets every snapshot into the shared
  26-range palette (counts + shares that sum to EXACTLY 100 per date)
  — the same function the static dashboard uses; ``format_brl`` /
  ``format_int`` / ``format_pct`` / ``_format_data`` for the PT-BR
  display strings. No forked numerics.

Data conventions (v1.8 fix1 / v1.9–v1.16 lineage):
  - Table dates dd/mm/yyyy (sortable — _valSortKey parses that form);
    chart labels ship ISO "YYYY-MM-DD" on purpose — renderValChart
    formats date axes + tooltips client-side and valChartRange slices
    the ISO strings lexicographically (the fluxo daily-chart contract).
  - Every number is a PRE-FORMATTED PT-BR string — the client only
    colorizes (negative red, % green).
  - The 26-band charts ship ``interaction: {mode: 'nearest'}`` (honored
    client-side since v1.17) — an index tooltip would be a wall of 26
    rows; the table below carries the full per-date breakdown.
  - Degradation: missing/empty acoes.db → PT-BR ``_error`` naming the
    ``ddm-acoes`` source exactly as the Sincronização page lists it
    (DDM — ações B3).
"""
from __future__ import annotations

import math

from datetime import date as _date
from statistics import mean, median
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.ddm.acoes.query_engine import (
    stocks_list as _stocks_list,
    price_history as _price_history,
)

# ── the skill's display + numerics helpers (no forked numerics) ─────────────
from skills._colors.price import price_range_color, _RANGES as _PALETTE
from skills._colors.vocab import ticker_suffix_color, ticker_suffix_label
# [v1.28.3] The SHARED price-pill payload builder — the same
# {pill, text, range} shape every surface ships (contract.price_pill;
# no forked colors, one definition).
from webui.adapters.contract import price_pill as _pill
from skills.ddm.acoes.helpers import (
    format_brl as _brl,             # "R$ 44,30" / "-" for None
    format_int as _int,             # "52.792.400"
    format_pct as _pct,             # "+2,78%" / "-10,85%"
    distribution_snapshots as _snapshots,
    _format_data as _fmt_data,      # "2026-11-15" → "15/11/2026"
)

_ERR = ("Cotações das ações B3 indisponíveis — sincronize a fonte "
        "ddm-acoes (DDM — ações B3) na página "
        "Sincronização.")

# [v2.0.8] The 26 palette ranges on the evolução table, the user's
# clarified rule ("you can group just >= 100, create columns for the
# other ranges"): every palette range below R$ 100 gets its OWN
# column — < R$ 1 up to 90–100, the palette's own boundaries — and
# only the ≥ R$ 100 tail (the 7 high-ticket bands) rides ONE grouped
# column. Index ranges over the palette order (lowest first).
_GROUP_SPECS: list[tuple[str, range]] = [
    ("< R$ 1",    range(0, 1)),
    ("R$ 1–2",    range(1, 2)),
    ("R$ 2–5",    range(2, 3)),
    ("R$ 5–10",   range(3, 4)),
    ("R$ 10–15",  range(4, 5)),
    ("R$ 15–20",  range(5, 6)),
    ("R$ 20–25",  range(6, 7)),
    ("R$ 25–30",  range(7, 8)),
    ("R$ 30–40",  range(8, 9)),
    ("R$ 40–50",  range(9, 10)),
    ("R$ 50–60",  range(10, 11)),
    ("R$ 60–70",  range(11, 12)),
    ("R$ 70–80",  range(12, 13)),
    ("R$ 80–90",  range(13, 14)),
    ("R$ 90–100", range(14, 15)),
    # [v2.0.12] the grouped ≥ R$ 100 tail spans the 11 high-ticket +
    # BDR-overflow bands (100 up to ≥ 5.000 — the palette grew the
    # violet BDR bins).
    ("≥ R$ 100",  range(15, 26)),
]


# ── helpers ─────────────────────────────────────────────────────────────────
def _numeric(label: str) -> str:
    """'2 ≤ X < 5 — Baixa' → '2 ≤ X < 5' (strip the verdict suffix —
    the evolução legend carries the range only, per the user: "no need
    to add to the legend description like penny, baixa, etc")."""
    return label.split(" — ")[0].strip()


def _compact(label: str) -> str:
    """'2 ≤ X < 5 — Baixa' → '2–5' (the palette label, numeric-only,
    compact axis/legend form — color box + range is the whole legend)."""
    label = _numeric(label)
    return (label.replace(" ≤ X < ", "–")
                 .replace("X < ", "< ")
                 .replace("X ≥ ", "≥ "))


def _plain_pct(v: float, decimals: int = 1) -> str:
    """22.58 → '22,6%' (unsigned, PT-BR comma — table/KPI shares)."""
    return f"{v:.{decimals}f}".replace(".", ",") + "%"


def _pp(v: float) -> str:
    """3.21 → '+3,2 p.p.' (signed percentage-point delta)."""
    return f"{v:+.1f}".replace(".", ",") + " p.p."


def _stocks() -> list[dict[str, Any]] | None:
    """Current snapshot sorted Negócios DESC; None on any failure."""
    try:
        res = _stocks_list(order_by="negocios", direction="desc")
    except Exception:
        return None
    if res.get("status") != "ok":
        return None
    stocks = res.get("stocks") or []
    return stocks or None


def _grouped_area_datasets(snap: dict[str, Any],
                           dates: list[str]) -> list[dict[str, Any]]:
    """[v2.1.15.8] The % do Total area chart rides the TABLE's 16
    grouped faixas (max "≥ 100"), not the raw 26-range palette (whose
    BDR-overflow bins top at "≥ 5.000") — the user's corrected ask:
    "i asked to the legend and data for chart Evolução da Distribuição
    — % do Total ... to be like chart Evolução — % por Faixa where the
    max is >=100". The same _GROUP_SPECS buckets + the same grouped
    colors the horizontal twin rides, so the two charts answer one
    legend family (cheap at the bottom, the ≥ 100 tail one band); the
    shares still sum to exactly 100.00 per date (_grouped_shares).
    """
    by_group = [
        [_grouped_shares(snap["counts"][i], snap["totals"][i])[gi]
         for i in range(len(dates))]
        for gi in range(len(_GROUP_SPECS))
    ]
    return [
        {
            "label":           _GROUP_SPECS[gi][0].replace("R$ ", ""),
            "data":            row,
            "backgroundColor": color,
            "borderColor":     color,
            "borderWidth":     0,
            "fill":            True,
            "pointRadius":     0,
            "tension":         0.2,
        }
        for gi, (row, color) in enumerate(zip(by_group,
                                              _GROUP_CHART_COLORS))
    ]


def _evolution_chart(title: str, datasets: list[dict[str, Any]],
                     dates: list[str], y_title: str, tooltip_unit: str,
                     description: str, y_max: float | None = None,
                     ) -> dict[str, Any]:
    """One stacked-area evolution chart (the v1.17 webui shape)."""
    y_scale: dict[str, Any] = {
        "stacked": True,
        "title": {"display": True, "text": y_title},
    }
    # The 100% chart pins the axis at 100 — the shares sum to EXACTLY
    # 100.00 per date server-side, but the client's float addition
    # (8.87 + 9.14 + …) can dust past 100 and auto-nice the axis to 120.
    # [v2.1.15.7] MIN PINNED TOO (the user's ask: "display up to 100
    # like Evolução — % por Faixa"): the % por Faixa twin pins its value
    # axis 0–100 EXPLICITLY — the % do Total now carries the same
    # min:0 + beginAtZero contract, so the full 0–100 range always
    # displays no matter what the data does.
    if y_max is not None:
        y_scale["max"] = y_max
        y_scale["min"] = 0
        y_scale["beginAtZero"] = True
    cd: dict[str, Any] = {
        "type": "line",
        "data": {"labels": list(dates), "datasets": datasets},
        "options": {
            "interaction": {"mode": "nearest", "intersect": False},
            "scales": {
                "x": {"stacked": True},
                "y": y_scale,
            },
            "plugins": {
                "legend": {"display": True, "position": "bottom"},
            },
            "tooltipUnit": tooltip_unit,
        },
    }
    sec = chart_section(title, cd, description=description)
    sec["price_range_selector"] = True   # client-side range bar
    return sec


def _grouped_counts(counts_row: list[int]) -> list[int]:
    """The 26 range counts mapped onto the table's columns (the user's
    table reads AÇÕES — absolute counts, not % of the total; one value
    per palette range below R$ 100, the 7-band tail under one ≥ 100
    group)."""
    return [sum(counts_row[i] for i in idx) for _name, idx in _GROUP_SPECS]


# [v2.0.9] The 16 grouped columns' chart colors — one color per group
# for the HORIZONTAL composition chart (the user's uploaded evolucao.png
# style): every single-range group wears its own palette color; the
# ≥ R$ 100 tail wears ONE blue from the palette's own high-ticket
# family (the image's "100 < X" band).
_GROUP_CHART_COLORS: list[str] = [
    (_PALETTE[idx[0]][2] if len(idx) == 1 else "#3b82f6")
    for _name, idx in _GROUP_SPECS
]


def _grouped_shares(counts_row: list[int], total: int) -> list[float]:
    """The 16 grouped columns' % of the total for one date — the
    horizontal chart's data row. Computed from the GROUPED counts ÷
    the date's total (not by summing the per-range rounded shares), so
    the 16 values sum to exactly 100 per date — the axis pins there.
    [v2.0.10] Independent 2-decimal rounding never GUARANTEED the
    exact 100 (the external review's 2.1: three equal groups round to
    33.33 ×3 = 99.99, leaving a sliver on the pinned axis) — the
    rounding residual now lands on the LARGEST group (the least
    relative distortion), so the row sums to exactly 100.00."""
    if not total:
        return [0.0] * len(_GROUP_SPECS)
    grouped = _grouped_counts(counts_row)
    shares = [round(100.0 * g / total, 2) for g in grouped]
    residual = round(100.0 - math.fsum(shares), 2)
    if abs(residual) >= 0.01 and grouped:
        biggest = max(range(len(grouped)), key=lambda i: grouped[i])
        shares[biggest] = round(shares[biggest] + residual, 2)
    return shares


def _delta_cell(value: int, delta: int, prev_date: str, label: str,
                ) -> dict[str, Any] | int:
    """[v2.0.9] One evolução-table cell: the count, prefixed by the
    day's movement vs the previous snapshot when it moved ("+3" green /
    "-1" red, a space, then the count — the user's ask: 'add before in
    each column like +3 (green) or -1 (red) and a space before the
    quantity'). A flat int rides when nothing moved — plain cell."""
    if not delta:
        return _int(value)
    return {
        "text": _int(value),
        "delta": {
            "text": ("+" if delta > 0 else "-") + _int(abs(delta)),
            "dir": 1 if delta > 0 else -1,
        },
        "tooltip": (f"{label}: {_int(value - delta)} → {_int(value)} ações "
                    f"vs o snapshot anterior ({_fmt_data(prev_date)}) — "
                    f"{_int(abs(delta))} a "
                    f"{'mais' if delta > 0 else 'menos'}."),
    }


def _top3_ranges(counts_row: list[int], ranges: list[dict[str, Any]],
                 total: int) -> str:
    """The 3 most populated ranges of one date — the Data cell tooltip.

    The range reads the NUMERIC form only ('2–5', never '2 ≤ X < 5 —
    Baixa') — the verdict words stay off this table, per the user.
    """
    top = sorted(range(len(counts_row)), key=lambda i: -counts_row[i])[:3]
    parts = [
        f"{_compact(ranges[i]['label'])}: {_int(counts_row[i])} ações "
        f"({_plain_pct(100.0 * counts_row[i] / total) if total else '0%'})"
        for i in top if counts_row[i]
    ]
    return " · ".join(parts)


# One column header cell: {box: the palette colors of its ranges (the
# client renders them as a gradient strip), tooltip: the range (the
# user's ask — a color box in the header, the range in the tooltip, no
# verdict words anywhere on this table)}. [v2.0.8] Every range below
# R$ 100 is its own single-color column; only ≥ R$ 100 ships a
# multi-color strip (the 7-band tail's gradient).
_GROUPS: list[dict[str, Any]] = [
    {
        "box": [_PALETTE[i][2] for i in idx],
        "range": name,
        "tooltip": (
            f"Faixa de preço: {name}"
            + (f" · faixas da paleta: "
               f"{', '.join(_compact(_PALETTE[i][4]) for i in idx)}"
               if len(idx) > 1 else "")
        ),
    }
    for name, idx in _GROUP_SPECS
]


# ── service ─────────────────────────────────────────────────────────────────
class AcoesService:
    """Mercado page / Ações family — 2 subtab payloads (FLAT, no ticker)."""

    # ── Visão Geral ─────────────────────────────────────────────────────────
    def overview(self) -> dict[str, Any]:
        """Onde estão os preços — o snapshot do universo listado.

        Landing subtab: the static's whole 1-tab content reorganized —
        the KPIs grow from 4 to 6 (Faixa Mais Comum + Preço Mediano,
        the two single-glance reads of the distribution), the
        distribution chart keeps the 26-range palette, and the Top 10
        Mais Negociadas is NEW. The time dimension lives in Evolução.
        """
        stocks = _stocks()
        if stocks is None:
            return error_payload("", _ERR)

        ref_date = stocks[0].get("ref_date", "") or ""
        prices = [s.get("last_price") for s in stocks]
        valid = [p for p in prices if p is not None]
        snap = _snapshots([ref_date or "hoje"], [prices])
        counts_row = snap["counts"][0] if snap["counts"] else []
        total_priced = snap["totals"][0] if snap["totals"] else 0

        # ── KPIs (6) ────────────────────────────────────────────────────────
        kpis: list[dict[str, Any]] = [
            kpi("Total de Ações", _int(len(stocks)),
                "Ações B3 listadas na B3"
                + (f" · snapshot de {_fmt_data(ref_date)}." if ref_date
                   else ".")),
        ]

        # Mais negociada / maior alta / maior baixa (the static's trio).
        by_neg = [s for s in stocks if s.get("negocios") is not None]
        if by_neg:
            mt = max(by_neg, key=lambda s: s["negocios"])
            kpis.append(kpi(
                "Mais Negociada", mt.get("ticker", ""),
                f"{mt.get('name', '')} — {_int(mt.get('negocios'))} "
                "negócios no snapshot."))
        by_var = [s for s in stocks if s.get("variation") is not None]
        if by_var:
            bg = max(by_var, key=lambda s: s["variation"])
            kpis.append(kpi(
                "Maior Alta", _pct(bg.get("variation")),
                f"{bg.get('ticker', '')} — {bg.get('name', '')}."))
            bl = min(by_var, key=lambda s: s["variation"])
            kpis.append(kpi(
                "Maior Baixa", _pct(bl.get("variation")),
                f"{bl.get('ticker', '')} — {bl.get('name', '')}."))

        # Faixa mais comum + preço mediano (the two NEW reads).
        if counts_row and total_priced:
            top_i = max(range(len(counts_row)), key=lambda i: counts_row[i])
            kpis.append(kpi(
                "Faixa Mais Comum",
                f"R$ {_compact(snap['ranges'][top_i]['label'])}",
                f"{_int(counts_row[top_i])} ações "
                f"({_plain_pct(100.0 * counts_row[top_i] / total_priced)} "
                "do total) negociadas nesta faixa — a moda da distribuição "
                "de preços (só a faixa, sem os nomes)."))
        if valid:
            kpis.append(kpi(
                "Preço Mediano", _brl(median(valid)),
                f"Metade das {_int(len(valid))} ações custa menos que "
                f"isso · média: {_brl(mean(valid))}. A mediana é a leitura "
                "de centro que os outliers (as ações de R$ 300+) não "
                "puxam."))

        # ── Sections ────────────────────────────────────────────────────────
        below_50 = sum(counts_row[:10]) if counts_row else 0
        sections: list[dict[str, Any]] = [
            chart_section(
                "Distribuição de Preços",
                {
                    "type": "bar",
                    "data": {
                        "labels": [_compact(r["label"]) for r in snap["ranges"]],
                        "datasets": [{
                            "label": "Número de Ações",
                            "data": counts_row,
                            "backgroundColor": [r["color"] for r in snap["ranges"]],
                        }],
                    },
                    "options": {
                        "scales": {
                            "x": {"title": {"display": True,
                                            "text": "Faixa de preço (R$)"}},
                            "y": {"title": {"display": True,
                                            "text": "Número de ações"},
                                  "beginAtZero": True},
                        },
                        "tooltipUnit": " ações",
                    },
                },
                description=(
                    "A distribuição das ações B3 pelas 26 faixas de preço "
                    "da paleta (vermelho/rosa = preços baixos, amarelo/"
                    "verde = médios, azul = acima de R$ 100) — o mesmo "
                    "gráfico do estático"
                    + (f", snapshot de {_fmt_data(ref_date)}" if ref_date else "")
                    + f". Abaixo de R$ 50: {_plain_pct(100.0 * below_50 / total_priced) if total_priced else '-'}"
                    " das ações."
                ),
            ),
        ]

        # Top 10 mais negociadas — NEW (who dominates the session).
        top10 = [s for s in stocks if s.get("negocios") is not None][:10]
        if top10:
            sections.append(chart_section(
                "Top 10 Mais Negociadas",
                {
                    "type": "bar",
                    "data": {
                        "labels": [s["ticker"] for s in top10],
                        "datasets": [{
                            "label": "Negócios",
                            "data": [s["negocios"] for s in top10],
                            "backgroundColor": [
                                price_range_color(s.get("last_price"))["bg"]
                                for s in top10
                            ],
                        }],
                    },
                    "options": {
                        "scales": {
                            "y": {"title": {"display": True,
                                            "text": "Negócios"},
                                  "beginAtZero": True},
                        },
                        "tooltipUnit": " negócios",
                    },
                },
                description=(
                    "As 10 ações mais negociadas do snapshot, uma barra "
                    "por ticker — cada barra na cor da faixa de preço da "
                    "ação (a mesma paleta da distribuição). O estático "
                    "respondia 'quem domina o pregão?' só rolando a tabela."
                ),
            ))

        # Full sortable table (the static's, dates in PT-BR).
        # [v1.28.3] The Última (R$) cell wears the PRICE-BAND PILL
        # (the user's everywhere rule: the main price of the row — the
        # contract's {text, price} cell shape, one shared palette via
        # contract.price_pill). The faixa tooltip rides the price cell
        # now (the pill's own tooltip carries the range label).
        rows: list[list[Any]] = []
        for s in stocks:
            ticker = s.get("ticker", "")
            faixa = price_range_color(s.get("last_price"))["range"]
            price_cell: dict[str, Any] = {
                "text": _brl(s.get("last_price")),
                "tooltip": f"Faixa de preço (Ações): {faixa} — a paleta "
                           "de 26 faixas do Mercado → Ações (o mesmo "
                           "esquema do Painel).",
            }
            pill = _pill(s.get("last_price"))
            if pill:
                price_cell["price"] = pill
            rows.append([
                {"text": ticker,
                 "pill": ticker_suffix_color(ticker),
                 "tooltip": (f"{ticker_suffix_label(ticker)} — faixa de "
                             f"preço: {faixa}.") if ticker_suffix_label(ticker)
                            else f"Faixa de preço: {faixa}."},
                s.get("name", "") or "—",
                _int(s.get("negocios")),
                price_cell,
                _pct(s.get("variation")),
            ])
        tbl = table_section(
            "Ações B3",
            ["Ticker", "Nome", "Negócios", "Última (R$)", "Variação"],
            rows,
            description=(
                f"Todas as {len(rows)} ações listadas (ordem padrão: "
                "Negócios DESC — a pré-ordenação da página). Clique no "
                "cabeçalho para ordenar; o ⓘ do ticker carrega a faixa "
                "de preço da ação."
                + (f" Snapshot de {_fmt_data(ref_date)}." if ref_date else "")
            ),
            note=("A evolução da distribuição de preços ao longo do tempo "
                  "está na subaba Evolução — alimentada pelos snapshots "
                  "que cada sincronização acumula."),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        # [v2.1.14] the freshness line (the mercado freshness round —
        # juros.py's own template): the snapshot's own ref_date + the
        # last sync, above the KPIs. NOT monthly — the table is a live
        # snapshot; the history grows one foto per sync (Evolução).
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        out = {"status": "ok", "kpis": kpis, "sections": sections}
        try:
            _fr = freshness_line([{"label": "DDM Ações",
                                   "sync": "ddm-acoes",
                                   "last_obs": (ref_date or None),
                                   "monthly": False}],
                                  get_freshness())
            if _fr:
                out["freshness"] = _fr
        except Exception:
            pass
        return out

    # ── Evolução ───────────────────────────────────────────────────────────
    def evolucao(self) -> dict[str, Any]:
        """Como a distribuição se move — o histórico acumulado dos syncs.

        The v1.17 headline: the /acoes page carries NO history (a live
        quote table), so the data source accumulates one snapshot per
        sync in stocks_history. This subtab charts that evolution — the
        100% stacked area (bands summing to exactly 100% per date) +
        the absolute counts + a per-date table with the 26 ranges
        grouped into 5 bands. Fewer than 2 snapshots degrade to the
        table + a note (the empty case falls back to the CURRENT
        snapshot — exactly what the next sync preserves).
        """
        try:
            hist = _price_history()
        except Exception:
            hist = {"status": "error"}

        dates: list[str] = []
        prices_by_date: list[list] = []
        rows_n = 0
        if hist.get("status") == "ok":
            dates = list(hist.get("dates") or [])
            prices_by_date = list(hist.get("prices") or [])
            rows_n = sum(hist.get("counts") or [])

        # Empty history → fall back to the CURRENT snapshot as the first
        # point (that is exactly what the next sync preserves).
        if not dates:
            stocks = _stocks()
            if stocks is None:
                return error_payload("", _ERR)
            ref = stocks[0].get("ref_date", "") or ""
            if ref:
                dates = [ref]
                prices_by_date = [[s.get("last_price") for s in stocks]]
                rows_n = len(stocks)

        if not dates:
            return error_payload("", _ERR)

        snap = _snapshots(dates, prices_by_date)
        ranges = snap["ranges"]
        n = len(dates)
        last_counts = snap["counts"][-1]
        last_total = snap["totals"][-1]
        first_shares, last_shares = snap["shares"][0], snap["shares"][-1]

        def _share_below_50(shares_row: list[float]) -> float:
            return round(sum(shares_row[:10]), 1)

        first_b50 = _share_below_50(first_shares)
        last_b50 = _share_below_50(last_shares)

        # ── KPIs (4) ────────────────────────────────────────────────────────
        kpis: list[dict[str, Any]] = [
            kpi("Snapshots Armazenados", _int(n),
                "Um snapshot por dia de sincronização em stocks_history — "
                "re-sincronizar no mesmo dia substitui o do dia; um sync "
                "em dia novo adiciona um ponto."
                + (f" {_int(rows_n)} linhas no total." if rows_n else "")),
        ]
        if n > 1:
            span_days = (_date.fromisoformat(dates[-1]) -
                         _date.fromisoformat(dates[0])).days
            kpis.append(kpi(
                "Período Coberto", f"{_int(span_days)} dias",
                f"De {_fmt_data(dates[0])} a {_fmt_data(dates[-1])} — "
                "um ponto por dia de sync (dias sem sync ficam fora da "
                "série)."))
        top_i = max(range(len(last_counts)), key=lambda i: last_counts[i])
        kpis.append(kpi(
            "Abaixo de R$ 50 — Hoje", _plain_pct(last_b50),
            (f"A fatia das ações negociadas abaixo de R$ 50 no último "
              f"snapshot ({_fmt_data(dates[-1])})."
              + (f" No primeiro ({_fmt_data(dates[0])}): "
                 f"{_plain_pct(first_b50)} — variação de "
                 f"{_pp(last_b50 - first_b50)}." if n > 1 else ""))))
        # [v2.0.7] the value reads the numeric range ('R$ 2–5'), never
        # the raw palette expression with the verdict word.
        kpis.append(kpi(
            "Faixa Mais Comum — Hoje",
            f"R$ {_compact(ranges[top_i]['label'])}",
            f"{_int(last_counts[top_i])} ações "
            f"({_plain_pct(100.0 * last_counts[top_i] / last_total) if last_total else '0%'}) "
            "no último snapshot — a moda da distribuição (a legenda dos "
            "gráficos carrega só a faixa, sem os nomes)."))

        # ── Sections ────────────────────────────────────────────────────────
        sections: list[dict[str, Any]] = []

        if n >= 2:
            sections.append(_evolution_chart(
                "Evolução da Distribuição — % do Total",
                # [v2.1.15.8] the GROUPED 16-faixa family — the same
                # legend + data basis as the % por Faixa twin below
                # (max "≥ 100"), not the raw 26-range palette (the
                # user's corrected ask: the legend topped at "≥ 5.000").
                _grouped_area_datasets(snap, dates),
                dates, "% do total", "%",
                description=(
                    f"A fatia de cada faixa de preço no total de ações, "
                    f"um ponto por sincronização ({_int(n)} snapshots, "
                    f"{_fmt_data(dates[0])} a {_fmt_data(dates[-1])} — o "
                    "eixo é categórico: o espaçamento NÃO é proporcional "
                    "ao tempo entre sincronizações) — as faixas somam 100% "
                    "em cada data (área 100% empilhada, as faixas baixas "
                    "embaixo: vermelho/rosa → amarelo/verde → azul, a "
                    "paleta da Visão Geral). A MESMA família de faixas do "
                    "gráfico Evolução — % por Faixa e da tabela (16 "
                    "faixas, a cauda ≥ R$ 100 agrupada). Passe o mouse "
                    "para ler a faixa mais próxima; use a barra de "
                    "período para filtrar."
                ),
                y_max=100,
            ))
            # [v2.0.10] +50% height (250px → 375px — the user's ask): the
            # section's chart_height rides to the renderer as the
            # .chart-container inline height (px).
            sections[-1]["chart_height"] = 375
        else:
            # <2 snapshots: no one-column chart — the table + note carry it.
            pass

        # Per-date table — [v2.0.8] the user's clarified columns: every
        # palette range below R$ 100 in its OWN column (< R$ 1 up to
        # 90–100), only the ≥ R$ 100 tail grouped; the band headers
        # rendered as COLOR BOXES (the palette colors of the column, the
        # range in the tooltip) and the cells carrying the NUMBER OF
        # AÇÕES in each column (counts, not % — the % lives in the 100%
        # chart above).
        # [v2.0.9] The user's delta ask: the TOP row (the most recent
        # date — the table opens newest-first) carries, in each column,
        # the day's movement vs the PREVIOUS snapshot — "+3" (green) or
        # "-1" (red) BEFORE the count, a space between; just the last
        # date, just the top of the table.
        # [v2.0.11] The deltas now ride EVERY date (the user's ask:
        # "extend the increase or decrease of stocks per range from
        # just last date to all dates") — each row reads its own
        # movement vs the snapshot before it; only the OLDEST row (no
        # predecessor) stays plain.
        tbl_rows: list[list[Any]] = []
        for i in reversed(range(n)):
            d = dates[i]
            c_row, s_row = snap["counts"][i], snap["shares"][i]
            total = snap["totals"][i]
            day_prices = [p for p in (prices_by_date[i] or [])
                          if p is not None]
            tip = _top3_ranges(c_row, ranges, total)
            # [v2.0.11] every row with a predecessor carries its own
            # deltas (was: only the most recent one).
            if i >= 1:
                g_now = _grouped_counts(c_row)
                g_prev = _grouped_counts(snap["counts"][i - 1])
                cells = [_delta_cell(
                             v, v - p, dates[i - 1],
                             "Faixa " + _GROUP_SPECS[gi][0])
                         for gi, (v, p) in enumerate(zip(g_now, g_prev))]
                total_cell = _delta_cell(
                    total, total - snap["totals"][i - 1], dates[i - 1],
                    "Total de ações listadas")
            else:
                cells = [_int(v) for v in _grouped_counts(c_row)]
                total_cell = _int(total)
            tbl_rows.append([
                {"text": _fmt_data(d),
                 "tooltip": f"Faixas mais comuns: {tip}." if tip else ""},
                total_cell,
                *cells,
                _brl(mean(day_prices)) if day_prices else "—",
            ])
        tbl = table_section(
            "Distribuição por data",
            [
                "Data",
                "Ações",
                *[{"box": g["box"], "tooltip": g["tooltip"]} for g in _GROUPS],
                "Preço Médio (R$)",
            ],
            tbl_rows,
            description=(
                "A distribuição de cada snapshot, uma coluna por faixa "
                "da paleta abaixo de R$ 100 — só a cauda ≥ R$ 100 "
                "agrupada (as 26 faixas completas estão nos gráficos"
                + ("" if n < 2 else " acima")
                + "). O cabeçalho de cada coluna é a caixa de cores da "
                "faixa — passe o mouse para ler a faixa; as células "
                "carregam o NÚMERO de ações em cada faixa (o % está no "
                "gráfico 100% acima; o ⓘ da data carrega as 3 faixas "
                "mais comuns do dia). Mais recentes primeiro — clique "
                "no cabeçalho para ordenar."
                + ("" if n < 2 else " CADA linha com um snapshot anterior "
                   "abre com o movimento do próprio dia por coluna: "
                   "+N (verde) entraram na faixa / −N (vermelho) saíram, "
                   "o total depois do espaço — o tooltip do delta nomeia "
                   "a data comparada (só a primeira linha, sem "
                   "predecessor, fica simples).")
            ),
            note=(
                "O histórico cresce um ponto por sincronização da fonte "
                "ddm-acoes (cada sync guarda o snapshot do dia; "
                "re-sincronizar no mesmo dia substitui). "
                + (f"{_int(n)} snapshot{'s' if n != 1 else ''} "
                   f"armazenado{'s' if n != 1 else ''}"
                   + (f" — de {_fmt_data(dates[0])} a {_fmt_data(dates[-1])}."
                      if n > 1 else ".")
                   if n >= 1 else "")
                + (" A evolução em gráfico ganha forma a partir do 2º "
                   "snapshot." if n < 2 else "")
            ),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        if n >= 2:
            # [v2.0.9] The user's replacement ask: the old ABSOLUTE-counts
            # chart ("Evolução — Nº de Ações por Faixa") gives way to the
            # uploaded evolucao.png's style — the HORIZONTAL 100% stacked
            # composition: one row per date (the most recent ON TOP, like
            # the image), the 16 grouped faixas stacked left-to-right
            # (cheap on the left → expensive on the right), the % axis
            # pinned at 0–100 on the bottom. "With that one is easier to
            # see the % of each range."
            h_labels = list(reversed(dates))     # newest first (top)
            h_data: list[list[float]] = [
                _grouped_shares(snap["counts"][i], snap["totals"][i])
                for i in reversed(range(n))
            ]
            h_datasets: list[dict[str, Any]] = [
                {
                    # the dataset/legend label is the NUMERIC range only,
                    # compact like the image's legend ("X < 1" … "100 < X"
                    # → "< 1", "1–2", …, "≥ 100") — the table's own column
                    # names minus the "R$ " prefix.
                    "label":           _GROUP_SPECS[gi][0].replace("R$ ", ""),
                    "data":            [row[gi] for row in h_data],
                    "backgroundColor": color,
                    "borderColor":     color,
                    "borderWidth":     0,
                    "fill":            True,
                    "pointRadius":     0,
                    "tension":         0.2,
                }
                for gi, color in enumerate(_GROUP_CHART_COLORS)
            ]
            cd = {
                "type": "line",
                "data": {"labels": h_labels, "datasets": h_datasets},
                "options": {
                    "indexAxis": "y",
                    "interaction": {"mode": "nearest", "intersect": False},
                    "scales": {
                        "x": {"stacked": True, "min": 0, "max": 100,
                              "title": {"display": True,
                                        "text": "% do total"}},
                        "y": {"stacked": True},
                    },
                    "plugins": {
                        "legend": {"display": True, "position": "top"},
                    },
                    "tooltipUnit": "%",
                },
            }
            sec = chart_section(
                "Evolução — % por Faixa",
                cd,
                description=(
                    "A COMPOSIÇÃO de cada snapshot nas 16 faixas da tabela "
                    "(o estilo do gráfico que você enviou): uma linha por "
                    "data — a mais recente no TOPO —, as faixas empilhadas "
                    "da esquerda (baratas, vermelho/rosa) para a direita "
                    "(caras, verde/azul), o eixo de % fixado em 0–100 "
                    "abaixo (cada linha soma 100%). A espessura horizontal "
                    "de cada faixa é a FATIA dela no total — mais fácil "
                    "de ler o % de cada faixa que na contagem absoluta. "
                    "Passe o mouse para ler a faixa mais próxima; um "
                    "ponto por sincronização (o espaçamento entre datas "
                    "não é proporcional ao tempo entre syncs)."
                ),
            )
            sec["price_range_selector"] = True   # client-side range bar
            # [v2.0.10] +50% height (250px → 375px) — same ask as the
            # % do Total twin above.
            sec["chart_height"] = 375
            sections.append(sec)

        return {"status": "ok", "kpis": kpis, "sections": sections}
