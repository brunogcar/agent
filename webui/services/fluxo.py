"""webui/services/fluxo.py — Mercado page / Fluxo family data service (DDM).

[v1.13] The Fluxo family of the ``/webui/mercado`` page — a reorganized
take on the static ``fluxo_dashboard.html`` reference (built by
skills/ddm/fluxo/modes/dashboard.py, 5 flat tabs: 1 Fluxo overview + 4
per-investor tabs each with Diário/Mensal/Anual subtabs). Second family
of the Mercado page (focus was v1.12) — the B3 investment flow by
investor type.

Per the v1.8–v1.12 reorganization spirit the static's parallel
per-investor navigation collapses into comparison views (the static's
gap: monthly/annual cross-investor comparison required flipping 4 tabs
and memorizing) and its gaps get fixed, not copied:

  overview       → "onde o dinheiro está entrando?"   (6 KPIs + o fluxo
                    diário de TODOS os investidores num único chart de
                    colunas EMPILHADAS (v1.13 fix1 — o estático desenhava
                    colunas lado a lado; empilhado, a altura líquida de
                    cada coluna é o total do pregão) + a tabela diária
                    completa)
  mensal         → "como fechou cada mês?"            (acumulado mensal
                    COMPARADO — chart + tabela Mês × investidor + Total;
                    o estático tinha 4 tabelas separadas)
  anual          → "como está o ano?"                 (acumulado YTD
                    corrente por investidor — a serra dente-de-serra
                    que reseta em 1º de janeiro + totais por ano)
  por_investidor → "o que cada tipo fez?"             (o chart diário
                    verde/vermelho por sinal de CADA investidor — os 4
                    do estático consolidados + Outros, que o estático
                    só mostrava como coluna da tabela diária — e, desde
                    [v1.28.10], os dois ACUMULADOS por investidor; desde
                    [v1.28.11] em TRÊS BLOCOS de cinco: os 5 fluxos
                    diários primeiro, depois os 5 ACUMULADOS MENSAIS
                    (a soma corrida dentro do mês com DATAS DIÁRIAS no
                    eixo — reseta a cada virada de mês), depois os 5
                    ACUMULADOS ANUAIS (a linha YTD que reseta em 1º de
                    janeiro) — todos com a linha que fica VERDE acima
                    de zero e VERMELHA abaixo)

Every method returns the v1.7 FLAT contract payload
(``{"status": "ok", "kpis"?, "sections"}``) and takes NO ticker — the
B3 flow is market-wide. The adapters registry dispatches these through
the v1.11 ticker-less path and the generic endpoint
``GET /api/webui/mercado/sections/{key}`` serves them; all subtabs
render through the generic renderer (loadFluxoSubtab → valKpisHtml +
valSectionsHtml + mountValCharts in app.js).

Data layer = the SAME query engine the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.ddm.fluxo.query_engine`` (memory_db/ddm/fluxo.db —
    daily net flow per investor type, ~1 year window)

Formatting = the skill's helpers (``skills/ddm/fluxo/helpers.py`` —
``format_brl`` table cells full precision "R$ -1.582,35 mi",
``format_brl_from_millions`` KPI auto-scale "R$ 30,16 bi"). No forked
numerics.

Improvements over the static dashboard:
  - The 4 per-investor tabs' monthly/annual views become COMPARISON
    views (one chart + one Mês × investidor table) — the static could
    not answer "quem comprou mais em outubro?" without flipping tabs.
  - "Outros" joins every view (table columns, comparison charts, its own
    sign-colored daily chart) — the static kept it a bare daily-table
    column.
  - The static's 10 KPI cards (Líquido anual + Líquido 365d × 4) become
    6: the 365d number rides the YTD card's tooltip (v1.10 tooltip
    pattern).
  - The static's "Tabela acumulada" (244 daily running rows) becomes a
    year-totals table — the running line already carries the daily
    detail.
  - Degradation: missing fluxo.db → PT-BR ``_error`` naming the
    ``ddm-fluxo`` source exactly as the Sincronização page lists it.

Data conventions (v1.8 fix1 / v1.9–v1.12 lineage):
  - Table dates dd/mm/yyyy; months "nov/2026" (sortable — _valSortKey
    parses that form). Chart labels ship ISO on purpose — renderValChart
    formats ticks + tooltips client-side (daily + YTD charts).
  - Every number is a PRE-FORMATTED PT-BR string — the client only
    colorizes (negative red).
"""
from __future__ import annotations

from datetime import timedelta as _td
from datetime import datetime as _dt
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.ddm.fluxo.query_engine import (
    fluxo_data as _fluxo_data,
    summary as _summary,
)

# ── the skill's display helpers (no forked numerics) ────────────────────────
from skills.ddm.fluxo.helpers import (
    format_brl as _fmt_mi,              # "R$ -1.582,35 mi" (table cells)
    format_brl_from_millions as _fmt_big,  # "R$ 30,16 bi" (KPIs/totals)
)

# ── investor columns: DB column, PT-BR label, chart color (static palette) ──
_INVESTORS = [
    ("estrangeiro",     "Estrangeiro",     "#3b82f6"),  # blue
    ("institucional",   "Institucional",   "#ef4444"),  # red
    ("pessoa_fisica",   "Pessoa física",   "#f59e0b"),  # amber
    ("inst_financeira", "Inst. Financeira", "#22c55e"),  # green
    ("outros",          "Outros",          "#8b5cf6"),  # violet
]

# The 4 the static elevates to KPI cards ("outros" stays a residual —
# table/chart only, same call the skill makes).
_KPI_INVESTORS = [i for i in _INVESTORS if i[0] != "outros"]

_C_POS = "#22c55e"   # green — positive day (buy)
_C_NEG = "#ef4444"   # red   — negative day (sell)
# [v2.2.0] the user's ask on the cumulative charts: "when going from
# positive to negative or from negative to positive use color yellow
# instead of green or red" — the CROSSING itself (segment and the
# endpoint that lands on the other side) wears amber; the JS twin is
# the signCross segment callback in app.js.
_C_CROSS = "#eab308"  # yellow — the zero-crossing segment/point


def _cross_points(data: list[float]) -> list[str]:
    """Per-point colors with the ZERO CROSSING in yellow: green on the
    positive side, red below, and the first point on the OTHER side of
    a flip yellow (the same walk the client's segment callback paints
    on the line itself)."""
    out: list[str] = []
    prev: float | None = None
    for v in data:
        if v is None:
            out.append(_C_POS)
            continue
        if prev is not None and (v < 0) != (prev < 0):
            out.append(_C_CROSS)           # the flip lands here
        else:
            out.append(_C_POS if v >= 0 else _C_NEG)
        prev = v
    return out

# ── helpers ─────────────────────────────────────────────────────────────────
# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import (
    br_month as _br_month,
    fmt_date as _fmt_date,
)


def _snapshot() -> dict[str, Any]:
    """fluxo_data() + summary() merged; ``_error`` payload on any failure.

    One snapshot serves every subtab (the flow is ~244 daily rows — the
    static dashboard itself slices a single fluxo_data() call in memory).
    """
    data = _fluxo_data()
    if data.get("status") != "ok":
        return {"_error": (
            "Fluxo de investimento indisponível — sincronize a fonte "
            "ddm-fluxo (DDM — fluxo de investidores) na página "
            "Sincronização.")}
    obs: list[dict[str, Any]] = data.get("observations", [])
    if not obs:
        return {"_error": (
            "Fluxo de investimento vazio — a fonte ddm-fluxo sincronizou "
            "sem observações. Rode a sincronização novamente na página "
            "Sincronização.")}
    summ = _summary()
    return {
        "observations": obs,
        "last_date": summ.get("last_date") or obs[-1].get("ref_date", ""),
        "first_date": summ.get("first_date") or obs[0].get("ref_date", ""),
        "row_count": summ.get("row_count") or len(obs),
    }


def _sum(obs: list[dict[str, Any]], field: str,
         predicate=None) -> float | None:
    """Sum one investor column over the rows matching predicate (None-safe)."""
    total, seen = 0.0, False
    for o in obs:
        v = o.get(field)
        if v is None:
            continue
        if predicate is not None and not predicate(o):
            continue
        total += v
        seen = True
    return total if seen else None


def _line_ds(label: str, data: list[Any], color: str) -> dict[str, Any]:
    """One line dataset (server styling is honored by renderValChart)."""
    return {
        "label": label, "data": data,
        "borderColor": color, "backgroundColor": color,
        "borderWidth": 2, "pointRadius": 0,
        "pointHoverRadius": 4, "tension": 0.25, "fill": False,
    }


def _range_chart(title: str, datasets: list[dict[str, Any]],
                 labels: list[str], y_title: str = "R$ mi",
                 description: str = "", chart_type: str = "bar",
                 stacked: bool = False, range_default: str | None = None,
                 chart_height: int | None = None) -> dict:
    """Chart over ISO date labels + the client-side range bar (v1.7.2).

    [v1.13 fix1] ``stacked=True`` ships ``x/y.stacked`` — one column
    per day, one segment per investor (Chart.js stacks the positives
    above zero and the negatives below, so the column's net height is
    the day's total). renderValChart has honored server stacked flags
    since v1.6 fix1 — no client change needed.
    [v2.2.0.3] ``range_default`` names the range bar's INITIAL slice
    (the fluxo chart boots at 1M — the user's ask) and
    ``chart_height`` sets the canvas height in px (the 1.5× ask).
    """
    y_scale: dict[str, Any] = {"title": {"display": True, "text": y_title}}
    if stacked:
        y_scale["stacked"] = True
    scales: dict[str, Any] = {"y": y_scale}
    if stacked:
        scales["x"] = {"stacked": True}
    cd: dict[str, Any] = {
        "type": chart_type,
        "data": {"labels": labels, "datasets": datasets},
        "options": {"scales": scales},
    }
    sec = chart_section(title, cd, description=description)
    sec["price_range_selector"] = True   # client-side range bar
    if range_default:
        sec["range_default"] = range_default
    if chart_height:
        sec["chart_height"] = chart_height
    return sec


def _sign_cell(v: float | None) -> Any:
    """[v2.2.0.3] the user's ask ("make positive values green and
    negative values red" on the Visão Geral / Mensal / Anual tables):
    a cls cell — val-pos on a positive flow (compra líquida), val-neg
    on a negative one (venda líquida); a genuine zero and a missing
    day stay plain ("-" keeps its own meaning — no data)."""
    if v is None:
        return "-"
    if v > 0:
        return {"text": _fmt_mi(v), "cls": "val-pos"}
    if v < 0:
        return {"text": _fmt_mi(v), "cls": "val-neg"}
    return _fmt_mi(v)


# ── service ─────────────────────────────────────────────────────────────────
class FluxoService:
    """Mercado page / Fluxo family — 4 subtab payloads (FLAT, no ticker)."""

    # ── Visão Geral ─────────────────────────────────────────────────────────
    def overview(self) -> dict[str, Any]:
        """Onde o dinheiro está entrando — KPIs + fluxo diário + tabela.

        Landing subtab (the static's Fluxo tab): the GENERAL view — every
        investor in ONE stacked-column chart (v1.13 fix1: one column per
        pregão, one segment per investor — the net column height is the
        day's total) + the complete daily table. The specific
        per-investor views live in their own subtabs.
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        obs = snap["observations"]
        last = snap["last_date"]
        year = last[:4] if last else ""

        # 365d cutoff (the static's rolling window — last_date − 365d).
        try:
            cutoff = (_dt.strptime(last, "%Y-%m-%d") - _td(days=365)
                      ).strftime("%Y-%m-%d") if last else ""
        except ValueError:
            cutoff = ""

        kpis: list[dict[str, Any]] = [
            kpi("Última data", _fmt_date(last) or "-",
                "Dia de negociação mais recente sincronizado na fonte "
                "ddm-fluxo."),
            kpi("Dias na base", str(snap["row_count"]),
                f"Janela sincronizada: {_fmt_date(snap['first_date'])} a "
                f"{_fmt_date(last)} (dias de negociação)."),
        ]
        for field, label, _c in _KPI_INVESTORS:
            ytd = _sum(obs, field, lambda o: o["ref_date"].startswith(year)) \
                if year else None
            d365 = _sum(obs, field, lambda o: o["ref_date"] >= cutoff) \
                if cutoff else None
            kpis.append(kpi(
                f"{label} — ano",
                _fmt_big(ytd),
                f"Saldo líquido no ano ({year}): entrada − saída. "
                f"Últimos 365 dias: {_fmt_big(d365)}. Valores em milhões "
                "de R$ (formato compacto).",
            ))

        labels = [o["ref_date"] for o in obs]
        datasets = [
            {"label": label, "data": [o.get(f) for o in obs],
             "backgroundColor": color}
            for f, label, color in _INVESTORS
        ]
        sections = [
            _range_chart(
                "Fluxo diário por investidor",
                datasets, labels,
                stacked=True,
                description=(
                    "Fluxo diário de investimento na B3 por tipo de "
                    "investidor (em milhões de R$), em colunas "
                    "EMPILHADAS: cada pregão é uma coluna e cada "
                    "segmento, um tipo — Estrangeiro (azul), "
                    "Institucional (vermelho), Pessoa física (amarelo), "
                    "Inst. Financeira (verde), Outros (violeta). "
                    "Segmentos positivos empilham acima do zero "
                    "(compra) e negativos abaixo (venda) — a altura "
                    "líquida da coluna é o fluxo total do dia. Use a "
                    "barra de período para filtrar."
                ),
                # [v2.2.0.3] the user's asks: default period 1M + a
                # 1.5× taller canvas (250 → 375px).
                range_default="1m",
                chart_height=375,
            ),
        ]

        # Complete daily table — newest first (static convention), sortable.
        rows = []
        for o in reversed(obs):
            # [v2.1.14] openai P2 — a GENUINE zero net-flow day is DATA
            # ("R$ 0,00" — a perfectly balanced pregão), not a missing
            # one: the old `total != 0 else None` folded it into the same
            # "-" an all-None day renders. None survives only when NO
            # investor value exists for the day.
            vals = [o[f] for f, _l, _c in _INVESTORS
                    if o.get(f) is not None]
            total = sum(vals) if vals else None
            rows.append([
                _fmt_date(o["ref_date"]),
                *[_sign_cell(o.get(f)) for f, _l, _c in _INVESTORS],
                _sign_cell(total),
            ])
        tbl = table_section(
            "Tabela diária completa",
            ["Data", "Estrangeiro", "Institucional", "Pessoa física",
             "Inst. Financeira", "Outros", "Total (líquido)"],
            rows,
            description=(
                "Todas as observações diárias (mais recentes primeiro). "
                "Valores em milhões de R$. Clique no cabeçalho para "
                "ordenar — a coluna Data ordena cronologicamente."
            ),
            # [v2.1.14] openai P2 — the header says "líquido" and the
            # note spells the arithmetic: Total = compras − vendas por
            # investidor, NOT the session's negotiated financial volume.
            note=(f"{snap['row_count']} dias sincronizados — o acumulado "
                  "por mês e por ano está nas subabas Mensal e Anual; o "
                  "recorte de cada tipo de investidor, em Por Investidor. "
                  "Total = compras − vendas por investidor (fluxo líquido, "
                  "não volume financeiro negociado)."),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        # [v2.1.14] the freshness line (deepseek/openai freshness round —
        # juros.py's own template): the source, the last observation +
        # the last sync, above the KPIs. NOT monthly — one point per
        # pregão, the latest ref_date in the observations.
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        out = {"status": "ok", "kpis": kpis, "sections": sections}
        try:
            _fr = freshness_line([{"label": "DDM Fluxo",
                                   "sync": "ddm-fluxo",
                                   "last_obs": (snap["last_date"] or None),
                                   "monthly": False}],
                                  get_freshness())
            if _fr:
                out["freshness"] = _fr
        except Exception:
            pass
        return out

    # ── Mensal ──────────────────────────────────────────────────────────────
    def mensal(self) -> dict[str, Any]:
        """Como fechou cada mês — acumulado mensal comparado.

        The static's 4 per-investor monthly tables become ONE Mês ×
        investidor comparison (its gap: "quem comprou mais em outubro?"
        required flipping tabs).
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        obs = snap["observations"]

        # Month buckets, ASC (one pass over the daily rows).
        months: dict[str, dict[str, float]] = {}
        for o in obs:
            ym = o["ref_date"][:7]
            bucket = months.setdefault(
                ym, {f: 0.0 for f, _l, _c in _INVESTORS})
            for f, _l, _c in _INVESTORS:
                v = o.get(f)
                if v is not None:
                    bucket[f] += v
        ym_list = sorted(months)

        labels = [_br_month(ym) for ym in ym_list]
        datasets = [
            _line_ds(label, [round(months[ym][f], 2) for ym in ym_list],
                     color)
            for f, label, color in _INVESTORS
        ]
        totals = [sum(months[ym].values()) for ym in ym_list]

        # Best/worst month KPIs (by the total net flow).
        kpis: list[dict[str, Any]] = []
        if ym_list:
            best_i = max(range(len(ym_list)), key=lambda i: totals[i])
            worst_i = min(range(len(ym_list)), key=lambda i: totals[i])
            kpis.append(kpi(
                "Mês mais comprador", _br_month(ym_list[best_i]),
                f"Fluxo líquido total de TODOS os investidores: "
                f"{_fmt_big(totals[best_i])}."))
            kpis.append(kpi(
                "Mês mais vendedor", _br_month(ym_list[worst_i]),
                f"Fluxo líquido total de TODOS os investidores: "
                f"{_fmt_big(totals[worst_i])}."))
            kpis.append(kpi(
                "Meses na base", str(len(ym_list)),
                f"{_br_month(ym_list[0])} a {_br_month(ym_list[-1])} "
                "(meses com pelo menos um pregão sincronizado)."))

        rows = []
        for ym in reversed(ym_list):   # newest first
            tot = sum(months[ym].values())
            rows.append([
                _br_month(ym),
                *[_sign_cell(round(months[ym][f], 2))
                  for f, _l, _c in _INVESTORS],
                _sign_cell(round(tot, 2)),
            ])

        tbl = table_section(
            "Acumulado mensal por investidor",
            ["Mês", "Estrangeiro", "Institucional", "Pessoa física",
             "Inst. Financeira", "Outros", "Total"],
            rows,
            description=(
                "Saldo líquido de cada mês (soma dos fluxos diários), "
                "todos os tipos de investidor lado a lado — mais recentes "
                "primeiro. Valores em milhões de R$."
            ),
            note=("A coluna Total é a soma líquida dos cinco tipos — "
                  "meses positivos são de compra líquida do mercado."),
        )
        tbl["sortable"] = True

        return {
            "status": "ok",
            "kpis": kpis,
            "sections": [
                chart_section(
                    "Acumulado mensal — todos os investidores",
                    {
                        "type": "line",
                        "data": {"labels": labels, "datasets": datasets},
                        "options": {"scales": {"y": {"title": {
                            "display": True, "text": "R$ mi"}}}},
                    },
                    description=(
                        "Saldo líquido mensal por tipo de investidor "
                        "(linha por tipo). O estático exigia alternar "
                        "entre 4 abas para comparar os mesmos meses."
                    ),
                ),
                tbl,
            ],
        }

    # ── Anual ───────────────────────────────────────────────────────────────
    def anual(self) -> dict[str, Any]:
        """Como está o ano — acumulado YTD corrente por investidor.

        The running cumulative resets on January 1st (sawtooth) — the
        query engine's annual_cumulative semantics ([v2 fix B9]: YTD, not
        since-inception). Chart = the running lines; table = the year
        TOTALS (the static's 244-row running table is redundant with the
        chart).
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        obs = snap["observations"]

        # Running YTD per investor (one pass; resets on year boundary).
        labels: list[str] = []
        running = {f: [] for f, _l, _c in _INVESTORS}
        state = {f: 0.0 for f, _l, _c in _INVESTORS}
        current_year = ""
        for o in obs:
            y = o["ref_date"][:4]
            if y != current_year:
                current_year = y
                state = {f: 0.0 for f, _l, _c in _INVESTORS}
            labels.append(o["ref_date"])
            for f, _l, _c in _INVESTORS:
                v = o.get(f)
                if v is not None:
                    state[f] += v
                running[f].append(round(state[f], 2))

        datasets = [
            _line_ds(label, running[f], color)
            for f, label, color in _INVESTORS
        ]

        # Year totals (the last running value of each year = the YTD sum).
        year_tot: dict[str, dict[str, float]] = {}
        for o in obs:
            y = o["ref_date"][:4]
            bucket = year_tot.setdefault(
                y, {f: 0.0 for f, _l, _c in _INVESTORS})
            for f, _l, _c in _INVESTORS:
                v = o.get(f)
                if v is not None:
                    bucket[f] += v

        rows = []
        for y in sorted(year_tot, reverse=True):
            tot = sum(year_tot[y].values())
            rows.append([
                y,
                *[_sign_cell(round(year_tot[y][f], 2))
                  for f, _l, _c in _INVESTORS],
                _sign_cell(round(tot, 2)),
            ])
        tbl = table_section(
            "Totais por ano",
            ["Ano", "Estrangeiro", "Institucional", "Pessoa física",
             "Inst. Financeira", "Outros", "Total"],
            rows,
            description=(
                "Saldo líquido por ano calendário (o ano corrente é "
                "year-to-date — acumula até a última data sincronizada). "
                "Valores em milhões de R$."
            ),
        )
        tbl["sortable"] = True

        return {
            "status": "ok",
            "sections": [
                _range_chart(
                    "Acumulado no ano (YTD) por investidor",
                    datasets, labels,
                    description=(
                        "Saldo líquido acumulado desde 1º de janeiro — a "
                        "linha reseta a cada ano (dente-de-serra). Cada "
                        "cor é um tipo de investidor; a inclinação de cada "
                        "trecho é o ritmo diário de compra/venda."
                    ),
                    chart_type="line",
                ),
                tbl,
            ],
        }

    # ── Por Investidor ──────────────────────────────────────────────────────
    def por_investidor(self) -> dict[str, Any]:
        """O que cada tipo fez — diário + acumulado mensal + acumulado anual.

        The static's 4 per-investor daily charts consolidated (+ Outros,
        new). Sign coloring (green buy / red sell) per bar — in the
        comparison chart the colors distinguish investors, here they
        distinguish direction.

        [v1.28.10] The two ACUMULADOS the user asked for joined the
        family — line charts whose SEGMENTS paint green while the line
        runs above 0 and red below (the ``signLine`` dataset flag —
        renderValChart installs Chart.js's per-segment borderColor a
        JSON payload can't carry).

        [v1.28.11] THE ORDER FIX (the user's verdict: "almost good"):
        the interleaved per-investor trios (diário + mensal + anual × 5)
        become three SETS of five — the 5 FLUXO DIÁRIO charts first, then
        the 5 ACUMULADO MENSAL, then the 5 ACUMULADO ANUAL — and the
        mensal switches from one point per month (the month bucket) to
        the running month-to-date line on DAILY dates ("with daily
        dates not monthly") — the monthly twin of the anual's own
        sawtooth: the line resets at each month's 1st, climbs pregão by
        pregão, and the next reset drops it back to zero:
          - acumulado MENSAL — the running MTD line, one point per
            session, resetting at each month turn (the Mensal subtab's
            sawtooth, per investor), best/worst month in the
            description;
          - acumulado ANUAL — the running YTD line that resets each
            January 1st (the Anual subtab's own sawtooth, per investor).
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        obs = snap["observations"]
        labels = [o["ref_date"] for o in obs]

        # SET 1 — the five FLUXO DIÁRIO charts (v1.13 shape, unchanged)
        sections = []
        for f, label, _color in _INVESTORS:
            data = [o.get(f) for o in obs]
            bar_colors = [_C_POS if (v is not None and v >= 0) else _C_NEG
                          for v in data]
            ytd = _sum(obs, f)
            sections.append(_range_chart(
                f"{label} — fluxo diário",
                [{"label": label, "data": data,
                  "backgroundColor": bar_colors}],
                labels,
                description=(
                    f"Fluxo diário de {label} (milhões de R$): verde = "
                    f"entrada (compra), vermelho = saída (venda). "
                    f"Saldo no período sincronizado: {_fmt_big(ytd)}."
                ),
            ))

        # SET 2 — the five ACUMULADO MENSAL (running MTD on daily dates)
        for f, label, _color in _INVESTORS:
            m_labels: list[str] = []
            m_data: list[float] = []
            state, current_month = 0.0, ""
            for o in obs:
                ym = o["ref_date"][:7]
                if ym != current_month:       # the month's 1st session
                    current_month = ym        # resets the MTD state
                    state = 0.0
                v = o.get(f)
                if v is not None:
                    state += v
                m_labels.append(o["ref_date"])
                m_data.append(round(state, 2))
            m_points = _cross_points(m_data)
            months: dict[str, float] = {}
            for o in obs:
                v = o.get(f)
                if v is not None:
                    ym = o["ref_date"][:7]
                    months[ym] = months.get(ym, 0.0) + v
            m_best = max(months.values()) if months else None
            m_worst = min(months.values()) if months else None
            sections.append(_range_chart(
                f"{label} — acumulado mensal",
                [{
                    "label": label, "data": m_data,
                    "borderColor": _C_POS,
                    "backgroundColor": _C_POS,
                    "pointBackgroundColor": m_points,
                    "pointBorderColor": m_points,
                    "signLine": True,
                    "borderWidth": 2, "pointRadius": 0,
                    "tension": 0.25, "fill": False,
                }],
                m_labels,
                y_title="R$ mi (acumulado no mês)",
                chart_type="line",
                description=(
                    f"Acumulado de {label} dentro de cada mês — a soma "
                    f"corrida dos fluxos diários desde o 1º pregão do "
                    f"mês, com um ponto por pregão (eixo com datas "
                    f"diárias; a linha reseta a cada virada de mês — o "
                    f"dente-de-serra mensal, o recorte da subaba Mensal "
                    f"um investidor por vez): VERDE com o acumulado do "
                    f"mês acima de zero, VERMELHO abaixo, e o trecho "
                    f"que CRUZA o zero (a virada) em AMARELO. Melhor "
                    f"mês: {_fmt_big(m_best)} · pior mês: "
                    f"{_fmt_big(m_worst)}."
                ),
            ))

        # SET 3 — the five ACUMULADO ANUAL (running YTD on daily dates)
        for f, label, _color in _INVESTORS:
            a_labels: list[str] = []
            a_data: list[float] = []
            state, current_year = 0.0, ""
            for o in obs:
                y = o["ref_date"][:4]
                if y != current_year:
                    current_year = y
                    state = 0.0
                v = o.get(f)
                if v is not None:
                    state += v
                a_labels.append(o["ref_date"])
                a_data.append(round(state, 2))
            a_points = _cross_points(a_data)
            sections.append(_range_chart(
                f"{label} — acumulado anual",
                [{
                    "label": label, "data": a_data,
                    "borderColor": _C_POS,
                    "backgroundColor": _C_POS,
                    "pointBackgroundColor": a_points,
                    "pointBorderColor": a_points,
                    "signLine": True,
                    "borderWidth": 2, "pointRadius": 0,
                    "tension": 0.25, "fill": False,
                }],
                a_labels,
                y_title="R$ mi (acumulado)",
                chart_type="line",
                description=(
                    f"Saldo líquido acumulado de {label} desde 1º de "
                    f"janeiro — a linha reseta a cada ano (o dente-de-"
                    f"serra da subaba Anual, um investidor por vez): "
                    f"VERDE com o acumulado acima de zero, VERMELHO "
                    f"abaixo, e o trecho que CRUZA o zero (a virada) "
                    f"em AMARELO."
                ),
            ))

        return {"status": "ok", "sections": sections}
