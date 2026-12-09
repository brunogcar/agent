"""webui/services/inflation.py — Mercado page / Inflação family data service (DDM).

[v1.15] The Inflação family of the ``/webui/mercado`` page — a reorganized
take on the static ``inflation_dashboard.html`` reference (built by
skills/ddm/inflation/modes/dashboard.py: 4 flat tabs — IGP-M, IPCA and INPC
each with Histórico + Matriz subtabs, plus a Comparativo tab). Fourth
family of the Mercado page (focus v1.12, fluxo v1.13, índices v1.14) —
the Brazilian price indices scraped from the DDM source
(IGP-M/FGV, IPCA e INPC/IBGE).

Per the v1.8–v1.14 reorganization spirit the static's gaps get fixed,
not copied:

  overview → "onde está a inflação?"        (os 9 KPI cards do estático
              (3 por índice × mês/ano/12m) viram 6 — mês + 12m por
              índice, o acumulado no ano anda no tooltip do card do mês
              (padrão v1.10/v1.13); a variação mensal dos TRÊS índices
              num único chart + o acumulado 12m sobreposto — o gráfico
              que o estático escondia na ÚLTIMA aba (Comparativo) é a
              visão de chegada; + a tabela comparativa Mês × índice —
              "quem subiu mais em outubro?" sem alternar abas)
  igpm/ipca/inpc → "como cada índice se move?"  (por índice: a evolução
              mensal — variação no mês (cheia), acumulado no ano
              (tracejada, reseta em janeiro) e acumulado 12m (pontilhada)
              — + a matriz ano × mês em heatmap ANTES do histórico completo
              ([v1.23] — a leitura de um ano inteiro num relance primeiro;
              o Histórico mensal vem RECOLHIDO, abre sob demanda) — as
              DUAS sub-abas do estático (Histórico + Matriz) viram UMA —
              ler a evolução e a matriz do mesmo índice exigia alternar)

Improvements over the static dashboard:
  - The static's Comparativo (the 3-index 12m overlay) was the LAST tab
    — the comparison lands on the overview now, next to the monthly
    variation chart (the macro:inflação two-chart precedent).
  - The per-index Histórico + Matriz subtabs merge into ONE subtab per
    index (the static made you flip to see the matrix of the index you
    were reading).
  - The comparison table (Mês × índice) is NEW — the static's per-index
    tables answered "quanto subiu o IPCA em outubro?" only one tab flip
    at a time.
  - The matrix comes from the DB (month_value per year/month + the
    year's acumulado), not the static's live page fetch — the WebUI stays
    read-only against inflation.db (the fluxo/focus precedent).
  - Skill-side PT-BR fix shipped together (modes/dashboard.py): the
    default months=0 windows rendered "Últimos 0 meses" — now "todo o
    histórico disponível".

Every method returns the v1.7 FLAT contract payload
(``{"status": "ok", "kpis"?, "sections"}``) and takes NO ticker — price
indices are market-wide. The adapters registry dispatches these through
the v1.11 ticker-less path and the generic endpoint
``GET /api/webui/mercado/sections/{key}`` serves them; all subtabs
render through the generic renderer (loadInflacaoSubtab → valKpisHtml +
valSectionsHtml + mountValCharts in app.js).

Data layer = the SAME query engine the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.ddm.inflation.query_engine`` (memory_db/ddm/
    inflation.db — index_observations: 3 slugs × ~322 monthly rows,
    2000-01 to date)

Formatting = the skill's helpers (``skills/ddm/inflation/helpers.py`` —
``format_pct`` "4,63%", ``_heat_color`` the diverging red→white→green /
sequential white→blue matrix cells). No forked numerics.

Data conventions (v1.8 fix1 / v1.9–v1.14 lineage):
  - Table months "nov/2026" (sortable — _valSortKey parses that form).
    Chart labels ship ISO "YYYY-MM" on purpose — renderValChart formats
    month axes + tooltips client-side since v1.15 and the range bar
    slices the ISO strings lexicographically.
  - Every number is a PRE-FORMATTED PT-BR string — the client only
    colorizes (negative red, % green).
  - Degradation: missing/empty inflation.db → PT-BR ``_error`` naming
    the ``ddm-inflation`` source exactly as the Sincronização page
    lists it (DDM — índices de preços).
"""
from __future__ import annotations

from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    heatmap_section,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.ddm.inflation.query_engine import (
    index_history as _index_history,
)

# ── the skill's display helpers (no forked numerics) ────────────────────────
from skills.ddm.inflation.helpers import (
    format_pct as _pct,              # "4,63%" / "-" for None
    _heat_color as _heat_color,      # matrix cell {text, bg, color} (the static dashboard's own)
)

# [v2.0.7] the family's own ladders (skills/_colors/inflation.py — the
# two uploaded sheets: monthly variation + accumulated 12m, every 12m
# edge exactly 12x the monthly one) chip the KPI cards, the comparison
# table and the Histórico mensal cells ("apply this everywhere to
# inflation"). [v2.0.8] The ano×mês MATRIX keeps the generic
# _heat_color scale (the user's revert ask).
from skills._colors.inflation import (
    inflation_mes_range_color as _mes_color,
    inflation_acum_range_color as _acum_color,
)


def _chip(color: dict | None) -> dict | None:
    """A ladder {bg,color,range} read -> the generic chip payload
    (valChipHtml's contract: {bg, color, range} + the "Faixa:" tooltip)."""
    return {"bg": color["bg"], "color": color["color"],
            "range": color["range"]} if color and color.get("bg") else None


def _cell(v: float | None, color: dict | None) -> Any:
    """A table cell {text, chip} pair (the generic chip-cell contract);
    None values render the plain "-" (no chip, no range to read)."""
    if v is None:
        return "-"
    return {"text": _pct(v), "chip": _chip(color)}


def _mes_cell(v: float | None) -> Any:
    """Monthly-variation cell -> the mes ladder."""
    return _cell(v, _mes_color(v) if v is not None else None)


def _acum_cell(v: float | None, months: int = 12) -> Any:
    """Accumulated cell -> the ladder at the window depth (the 12m sheet
    at 12; the monthly edges x N on a year-to-date)."""
    return _cell(v, _acum_color(v, months) if v is not None else None)

_ERR = ("Índices de preços indisponíveis — sincronize a fonte "
        "ddm-inflation (DDM — índices de preços) "
        "na página Sincronização.")

# ── index columns: slug, display name, source, chart color (the skill's
#    INDEX_COLORS static palette — same colors the static dashboard uses) ────
_INDEXES = [
    ("igp-m", "IGP-M", "FGV",  "#3b82f6"),  # blue
    ("ipca",  "IPCA",  "IBGE", "#f59e0b"),  # amber
    ("inpc",  "INPC",  "IBGE", "#a855f7"),  # purple
]
_BY_SLUG = {s: (n, src, c) for s, n, src, c in _INDEXES}

# [v3 skill pattern] Lighter 300-shade for the dashed "Acumulado no ano"
# line (INDEX_COLORS_ACUM_ANO mirrors).
_ACUM_ANO_COLOR = {"igp-m": "#93c5fd", "ipca": "#fcd34d", "inpc": "#d8b4fe"}
_C_12M = "#94a3b8"   # slate — the dotted 12m line (skill pattern)

_BR_MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun",
              "jul", "ago", "set", "out", "nov", "dez")
_MONTH_LABELS = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
                 "Jul", "Ago", "Set", "Out", "Nov", "Dez")

_MONTHS_TABLE = 24   # overview comparison table window (macro precedent)


# ── helpers ─────────────────────────────────────────────────────────────────
# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import br_month as _br_month


def _series(slug: str) -> dict[str, Any] | None:
    """index_history(slug) normalized; None on any failure/no data."""
    try:
        res = _index_history(slug=slug, limit=0)
    except Exception:
        return None
    if res.get("status") != "ok":
        return None
    obs = [o for o in res.get("observations", []) if o.get("ref_date")]
    return {"slug": slug, "observations": obs} if obs else None


def _snapshot() -> dict[str, Any]:
    """Every index series in ONE pass; ``_error`` payload on total failure.

    One snapshot serves every subtab (each series is ~322 monthly rows —
    the static dashboard itself slices single index_history() calls in
    memory). Partial syncs degrade gracefully: the views show whatever
    synced, the per-index subtabs name their own index when missing.
    """
    series = [s for s in (_series(slug) for slug, *_ in _INDEXES) if s]
    if not series:
        return {"_error": _ERR}
    return {"series": series}


def _last(obs: list[dict[str, Any]]) -> dict[str, Any]:
    return obs[-1] if obs else {}


def _line_ds(label: str, data: list[Any], color: str, *,
             dash: list[int] | None = None) -> dict[str, Any]:
    """One line dataset (server styling is honored by renderValChart).

    [v2.1.14] tension 0.25 → 0.0 (openai's v2.1.13.1 review P2 — the
    juros.py twin fix): these are MONTHLY observations — a spline
    between discrete monthly points overshoots and invents curvature
    the source never published. Straight segments.
    """
    ds: dict[str, Any] = {
        "label": label, "data": data,
        "borderColor": color, "backgroundColor": color,
        "borderWidth": 2, "pointRadius": 0,
        "pointHoverRadius": 4, "tension": 0.0, "fill": False,
    }
    if dash:
        ds["borderDash"] = dash
    return ds


def _month_chart(title: str, datasets: list[dict[str, Any]],
                 labels: list[str], y_title: str = "%",
                 description: str = "") -> dict[str, Any]:
    """Line chart over ISO YYYY-MM labels + the client-side range bar.

    Monthly labels ship ISO on purpose: renderValChart formats month axes
    + tooltips ("nov/2026") client-side since v1.15, and valChartRange
    slices the ISO strings lexicographically (same contract as the daily
    YYYY-MM-DD charts since v1.7.2).
    """
    cd: dict[str, Any] = {
        "type": "line",
        "data": {"labels": labels, "datasets": datasets},
        "options": {"scales": {"y": {"title": {"display": True,
                                               "text": y_title}}}},
    }
    sec = chart_section(title, cd, description=description)
    sec["price_range_selector"] = True   # client-side range bar
    return sec


def _matrix_rows(observations: list[dict[str, Any]]) -> list[list[Any]]:
    """Year × month matrix from the DB series (DESC by year, newest first).

    Jan–Dez cells = month_value; the final "Ano" cell = the year's
    acumulado (year_acumulado of the latest month with data — the same
    number the DDM page's matrix shows). Cells carry the skill's
    _heat_color dicts: diverging red→white→green for the months,
    sequential white→blue for the year column; min/max computed from the
    actual data (no hardcoded values).

    [v2.0.8] The matrix keeps this GENERIC scale — the user's ask:
    the ano×mês matrices stay as they were before the v2.0.7 color
    round ("those matrixes i wanted to remain without color schemes
    that were created, keep original from before 2.0.7"). The
    uploaded sheets live on the KPI chips, the comparison table and
    the Histórico mensal cells — not here.
    """
    years: dict[str, dict[str, float]] = {}
    year_acum: dict[str, float] = {}
    for o in observations:                      # obs are ASC
        ym = o.get("ref_date", "")
        if len(ym) != 7:
            continue
        y, m = ym[:4], ym[5:7]
        row = years.setdefault(y, {})
        if o.get("month_value") is not None:
            row[m] = o["month_value"]
        if o.get("year_acumulado") is not None:
            year_acum[y] = o["year_acumulado"]  # last one wins (ASC)

    if not years:
        return []

    monthly_vals = [v for row in years.values() for v in row.values()]
    annual_vals = list(year_acum.values())
    m_min, m_max = (min(monthly_vals), max(monthly_vals)) if monthly_vals \
        else (0.0, 0.0)
    a_min, a_max = (min(annual_vals), max(annual_vals)) if annual_vals \
        else (0.0, 0.0)

    rows: list[list[Any]] = []
    for y in sorted(years, reverse=True):       # newest year first
        row = years[y]
        out: list[Any] = [y]
        for i in range(1, 13):
            mm = f"{i:02d}"
            out.append(_heat_cell(row.get(mm), m_min, m_max, "diverging"))
        out.append(_heat_cell(year_acum.get(y), a_min, a_max,
                                 "sequential", what="acumulado"))
        rows.append(out)
    return rows


def _heat_cell(value, vmin: float, vmax: float,
               scheme: str = "diverging", what: str = "mês") -> dict:
    """[v2.2.0] openai's v2.1.13.1 review — NONE vs 0.00: a month the
    source did not publish must never read like a zero month (a real
    0,00 wears the diverging scale's near-white tint; the old null
    cell wore NO background at all — visually the same near-white).
    The null cell now carries the hatched .heat-null treatment + the
    "s.d." (sem dado) text + its own tooltip; a value passes through
    the skill's own _heat_color untouched (the generic scale the
    user kept, per the v2.0.8 revert)."""
    if value is None:
        return {"text": "s.d.", "cls": "heat-null",
                "tooltip": f"Sem observação neste {what} — a fonte "
                           "não publicou. NÃO é 0,00."}
    return _heat_color(value, vmin, vmax, scheme)


# ── service ─────────────────────────────────────────────────────────────────
class InflationService:
    """Mercado page / Inflação family — 4 subtab payloads (FLAT, no ticker)."""

    # ── Visão Geral ─────────────────────────────────────────────────────────
    def overview(self) -> dict[str, Any]:
        """Onde está a inflação — os 3 índices lado a lado.

        Landing subtab: the COMPARISON view (the static's gap: its 12m
        overlay was the LAST tab and the 9 KPI cards mixed 3 indices × 3
        windows). Monthly variation + 12m acumulado of all three indices
        in two charts, the per-index detail in its own subtabs.
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        series = snap["series"]
        kpis: list[dict[str, Any]] = []
        for s in series:
            name, _src, _c = _BY_SLUG[s["slug"]]
            last = _last(s["observations"])
            card = kpi(
                f"{name} — mês",
                _pct(last.get("month_value")),
                f"Variação de {_br_month(last.get('ref_date'))} · "
                f"acumulado no ano: {_pct(last.get('year_acumulado'))}. "
                f"Fonte: {_BY_SLUG[s['slug']][1]}.",
            )
            if last.get("month_value") is not None:
                card["chip"] = _chip(_mes_color(last.get("month_value")))
            kpis.append(card)
            card = kpi(
                f"{name} — 12m",
                _pct(last.get("acumulado_12m")),
                "O acumulado COMPOSTO dos últimos 12 meses (janela "
                "móvel — os % mensais capitalizam, não somam) — a "
                "leitura de inflação que o BCB acompanha para a meta.",
            )
            if last.get("acumulado_12m") is not None:
                card["chip"] = _chip(_acum_color(last.get("acumulado_12m")))
            kpis.append(card)

        # Union of all months (ASC) — one x axis shared by both charts.
        all_ym: list[str] = []
        seen: set[str] = set()
        for s in series:
            for o in s["observations"]:
                d = o["ref_date"]
                if d not in seen:
                    seen.add(d)
                    all_ym.append(d)
        all_ym.sort()

        def _by_date(s: dict[str, Any], field: str) -> list[Any]:
            m = {o["ref_date"]: o.get(field) for o in s["observations"]}
            return [m.get(d) for d in all_ym]

        sections: list[dict[str, Any]] = [
            _month_chart(
                "Variação mensal — IGP-M vs IPCA vs INPC",
                [
                    _line_ds(_BY_SLUG[s["slug"]][0],
                             _by_date(s, "month_value"),
                             _BY_SLUG[s["slug"]][2])
                    for s in series
                ],
                all_ym, y_title="% (a.m.)",
                description=(
                    "A variação percentual de cada mês, os três índices "
                    "lado a lado (uma linha por índice). O estático "
                    "exigia alternar entre as abas IGP-M, IPCA e INPC "
                    "para comparar o mesmo mês. Use a barra de período "
                    "para filtrar."
                ),
            ),
            _month_chart(
                "Acumulado 12 meses — IGP-M vs IPCA vs INPC",
                [
                    _line_ds(_BY_SLUG[s["slug"]][0],
                             _by_date(s, "acumulado_12m"),
                             _BY_SLUG[s["slug"]][2])
                    for s in series
                ],
                all_ym, y_title="% (acum. 12m)",
                description=(
                    "O acumulado COMPOSTO dos últimos 12 meses (janela "
                    "móvel — os % mensais capitalizam), uma linha por "
                    "índice — a leitura que o BCB acompanha para a "
                    "meta; distinto da variação mensal do gráfico "
                    "acima. No estático este gráfico era a última aba "
                    "(Comparativo); aqui é a visão de chegada."
                ),
            ),
        ]

        # Comparison table — newest first, last 24 months (macro
        # precedent). The month cell's ⓘ carries the 12m reading of
        # every index for that month (tooltips render on the first
        # column — the v1.8 renderer contract).
        by_slug = {s["slug"]: s for s in series}
        # [v2.0.8] The columns come from the FULL family list — the
        # external review's finding: the header was built from the
        # loaded series only, so a missing index silently dropped its
        # column while the rows (which walk _INDEXES) still carried its
        # cell — a column/cell mismatch and an unexplained hole in the
        # "quem subiu mais?" comparison. Missing sources now keep their
        # "-" column and get named.
        missing_idx = [name for slug, name, _s, _c in _INDEXES
                       if slug not in by_slug]
        rows = []
        for ym in reversed(all_ym[-_MONTHS_TABLE:]):
            row: list[Any] = [_br_month(ym)]
            tips = []
            for slug, name, _src, _c in _INDEXES:
                s = by_slug.get(slug)
                obs = {o["ref_date"]: o for o in s["observations"]} if s else {}
                o = obs.get(ym, {})
                row.append(_mes_cell(o.get("month_value")))
                a12 = o.get("acumulado_12m")
                if a12 is not None:
                    tips.append(f"{name} 12m: {_pct(a12)}")
            if tips:
                row[0] = {"text": _br_month(ym),
                          "tooltip": f"Acumulado 12m — {' · '.join(tips)}."}
            rows.append(row)

        tbl = table_section(
            "Comparativo mensal",
            ["Mês", *[ _BY_SLUG[slug][0] for slug, *_ in _INDEXES ]],
            rows,
            description=(
                "A variação de cada mês, os três índices lado a lado "
                f"(mais recentes primeiro — últimos {_MONTHS_TABLE} "
                "meses). O ⓘ de cada mês carrega o acumulado 12m de "
                "cada índice naquela leitura."
                + ("" if not missing_idx else
                   " Índices sem dados (fonte não "
                   "sincronizada): " + ", ".join(missing_idx) + ".")
            ),
            note=("O histórico completo de cada índice e a matriz "
                  "ano × mês estão nas subabas IGP-M, IPCA e INPC."),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        # [v2.0.9] The inline freshness line (openai's roadmap
        # #3): the source, the last observation, the last sync
        # + the missing-month warning — above the KPIs.
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        try:
            _fr = freshness_line([{"label": "DDM Inflação",
                                   "sync": "ddm-inflation",
                                   "last_obs": (series[0].get('observations') or [{}])[-1].get('ref_date') if series else None,
                                   "monthly": True}],
                                  get_freshness())
        except Exception:
            _fr = None
        out = {"status": "ok", "kpis": kpis, "sections": sections}
        if _fr:
            out["freshness"] = _fr
        return out

    # ── Per-index views (IGP-M / IPCA / INPC) ───────────────────────────────
    def _index_view(self, slug: str) -> dict[str, Any]:
        """Como cada índice se move — evolução + histórico + matriz.

        The static's per-index Histórico + Matriz subtabs merged into ONE
        subtab (its gap: reading one index's evolution and its matrix
        required a subtab flip). The evolução chart keeps the static's
        3-line design: variação no mês (cheia), acumulado no ano
        (tracejada, reseta em janeiro), acumulado 12m (pontilhada).
        """
        name, source, color = _BY_SLUG[slug]
        s = _series(slug)
        if s is None:
            return error_payload("", (
                f"O índice {name} está indisponível — sincronize a fonte "
                "ddm-inflation (DDM — índices de preços) na página "
                "Sincronização."))

        obs = s["observations"]
        last = _last(obs)
        labels = [o["ref_date"] for o in obs]
        first_year = labels[0][:4] if labels else ""
        last_year = labels[-1][:4] if labels else ""

        # The YTD's window depth = the last observation's month (the
        # year_acumulado runs jan→latest month) — the ladder reads it at
        # its own pace at that depth (the sheets' own math).
        _ym = last.get("ref_date") or ""
        depth = int(_ym[5:7]) if len(_ym) == 7 and _ym[5:7].isdigit() else 12

        k_mes = kpi(f"{name} — mês", _pct(last.get("month_value")),
                    f"Variação de {_br_month(last.get('ref_date'))} · "
                    f"acumulado no ano: {_pct(last.get('year_acumulado'))}.")
        if last.get("month_value") is not None:
            k_mes["chip"] = _chip(_mes_color(last.get("month_value")))
        k_ano = kpi(f"{name} — ano", _pct(last.get("year_acumulado")),
                    f"Acumulado no ano corrente (jan a "
                    f"{_br_month(last.get('ref_date'))}).")
        if last.get("year_acumulado") is not None:
            k_ano["chip"] = _chip(_acum_color(last.get("year_acumulado"), depth))
        k_12m = kpi(f"{name} — 12m", _pct(last.get("acumulado_12m")),
                    "Soma das variações dos últimos 12 meses (janela móvel). "
                    f"Fonte: {source}.")
        if last.get("acumulado_12m") is not None:
            k_12m["chip"] = _chip(_acum_color(last.get("acumulado_12m")))
        kpis = [k_mes, k_ano, k_12m]

        sections: list[dict[str, Any]] = [
            _month_chart(
                "Evolução mensal",
                [
                    _line_ds("Variação no mês (%)",
                             [o.get("month_value") for o in obs], color),
                    _line_ds("Acumulado no ano (%)",
                             [o.get("year_acumulado") for o in obs],
                             _ACUM_ANO_COLOR[slug], dash=[5, 5]),
                    _line_ds("Acumulado 12 meses (%)",
                             [o.get("acumulado_12m") for o in obs],
                             _C_12M, dash=[2, 4]),
                ],
                labels,
                description=(
                    f"Variação mensal (linha cheia), acumulado no ano "
                    f"(tracejada — reseta em 1º de janeiro) e acumulado "
                    f"12 meses (pontilhada) do {name}. Todo o histórico "
                    f"disponível ({first_year} a {last_year}); use a "
                    "barra de período para filtrar."
                ),
            ),
        ]

        # [v1.23] The matrix comes FIRST — the year-at-a-glance read
        # leads, and the full Histórico mensal follows COLLAPSED (the
        # same numbers, one row per month; the summary carries the row
        # count — opens on demand). The old order buried the matrix
        # under ~322 table rows.
        matrix = _matrix_rows(obs)
        if matrix:
            sections.append(heatmap_section(
                "Matriz ano × mês",
                ["Ano", *_MONTH_LABELS, "Ano"],
                matrix,
                description=(
                    "Matriz ano × mês. Coluna final 'Ano' é o acumulado "
                    "no ano. Cores: vermelho=negativo, branco=zero, "
                    "verde=positivo (mensal); branco→azul (anual). "
                    "Célula hachurada 's.d.' = mês SEM observação na "
                    "fonte — não é variação zero."
                ),
            ))

        # Full history table — newest first (static convention), sortable,
        # COLLAPSED (v1.23: the matrix above already answers the year
        # reads; the row-by-row ledger opens on demand).
        # [v2.0.7] the three value cells chip through the ladders
        # ("apply this everywhere") — each YTD row reads the ladder at
        # ITS OWN month depth (jan=1 … dez=12), never the flat
        # 12-month edges.
        rows = []
        for o in reversed(obs):
            ym = o.get("ref_date") or ""
            d = int(ym[5:7]) if len(ym) == 7 and ym[5:7].isdigit() else 12
            rows.append([
                _br_month(ym),
                _mes_cell(o.get("month_value")),
                _acum_cell(o.get("year_acumulado"), d),
                _acum_cell(o.get("acumulado_12m")),
            ])
        tbl = table_section(
            "Histórico mensal",
            ["Mês", "Índice do mês (%)", "Acumulado no ano (%)",
             "Acumulado 12m (%)"],
            rows,
            description=(
                "Todas as observações (mais recentes primeiro). Clique "
                "no cabeçalho para ordenar — a coluna Mês ordena "
                "cronologicamente."
            ),
            note=(f"{len(rows)} observações sincronizadas — a matriz "
                  "ano × mês acima resume este histórico em heatmap."),
        )
        tbl["sortable"] = True
        tbl["collapsed"] = True
        sections.append(tbl)

        # [v2.0.10] The per-index freshness line (the same line the
        # overview carries — minimax 3: the missing-month warning
        # belongs where the series lives).
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        out = {"status": "ok", "kpis": kpis, "sections": sections}
        try:
            _fr = freshness_line([{"label": "DDM Inflação",
                                   "sync": "ddm-inflation",
                                   "last_obs": (obs[-1].get("ref_date")
                                                if obs else None),
                                   "monthly": True}],
                                  get_freshness())
            if _fr:
                out["freshness"] = _fr
        except Exception:
            pass
        return out

    # ── IGP-M ───────────────────────────────────────────────────────────────
    def igpm(self) -> dict[str, Any]:
        """IGP-M — Índice Geral de Preços - Mercado (FGV)."""
        return self._index_view("igp-m")

    # ── IPCA ────────────────────────────────────────────────────────────────
    def ipca(self) -> dict[str, Any]:
        """IPCA — Índice Nacional de Preços ao Consumidor Amplo (IBGE)."""
        return self._index_view("ipca")

    # ── INPC ────────────────────────────────────────────────────────────────
    def inpc(self) -> dict[str, Any]:
        """INPC — Índice Nacional de Preços ao Consumidor (IBGE)."""
        return self._index_view("inpc")
