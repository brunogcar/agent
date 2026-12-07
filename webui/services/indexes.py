"""webui/services/indexes.py — Mercado page / Índices family data service (B3).

[v1.14] The Índices family of the ``/webui/mercado`` page — a reorganized
take on the static ``index_dashboard.html`` reference (built by
skills/b3/index/modes/dashboard.py: 6 flat tabs — Resumo + 5 per-index
tabs). Third family of the Mercado page (focus v1.12, fluxo v1.13) —
B3 index compositions from the indexProxy API (5 active indices:
IBOV/SMLL/BDRX/IFIX/IDIV, 26 catalogued).

Per the v1.8–v1.13 reorganization spirit the static's gaps get fixed,
not copied:

  overview → "quais índices acompanhar?"   (KPIs + a tabela de índices
              sincronizados com maior peso e concentração top-5 +
              PRESENÇA EM ÍNDICES — quais tickers estão em 2+ índices,
              cruzamento que o estático não tinha)
  ibov/smll/bdrx/ifix/idiv → "como é a carteira?"  (por índice:
              KPIs + o DOUGHNUT com TODOS os constituintes + o doughnut
              por tipo de ativo + a tabela COMPLETA)

Improvements over the static dashboard:
  - The chart was a BAR of the TOP 15 — every other constituent
    invisible. Now a DOUGHNUT with ALL constituents (one slice each,
    rank order): the ring IS the composition, the tooltip identifies
    each slice, and the full sortable table below is the legend (a
    78-136 entry Chart.js legend would be a wall of labels).
  - The table capped at 20 rows (limit=20) — now lists EVERY
    constituent (user request).
  - Skill-side PT-BR fixes shipped together (helpers v1.1):
    format_pct "10,886%" (was "10.886%"), format_qty "3.535.764.048"
    (was "3,535,764,048"), type "ON NM" (was "ON      NM").
  - NEW: composição por tipo de ativo (ON/PN/UNT/DRN/CI… grouped by
    spec prefix, participation summed) — a second small doughnut.
  - NEW: presença em 2+ índices (the cross-index view the static
    could not answer without flipping 5 tabs).

Every method returns the v1.7 FLAT contract payload
(``{"status": "ok", "kpis"?, "sections"}``) and takes NO ticker — index
composition is market-wide. The adapters registry dispatches these
through the v1.11 ticker-less path and the generic endpoint
``GET /api/webui/mercado/sections/{key}`` serves them; all subtabs
render through the generic renderer (loadIndicesSubtab → valKpisHtml +
valSectionsHtml + mountValCharts in app.js). The big doughnuts ship
``plugins.legend.display=false`` and ``tooltipUnit`` — both honored by
renderValChart since v1.14 (the legend toggle is the cutout/stacked
precedent applied to plugins; the unit formats tooltip values pt-BR).

Data layer = the SAME query engine the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.b3.index.query_engine`` (memory_db/b3/index.db —
    index()/summary(), latest composition per index + catalog)

Formatting = the skill's helpers (``skills/b3/index/helpers.py`` —
``format_pct`` table cells "10,886%", ``format_qty`` "3.535.764.048",
``pie_colors`` the deterministic doughnut palette). No forked numerics.

Data conventions (v1.8 fix1 / v1.9–v1.13 lineage):
  - Table dates dd/mm/yyyy. Every number is a PRE-FORMATTED PT-BR
    string — the client only colorizes.
  - Degradation: missing/empty index.db → PT-BR ``_error`` naming the
    ``b3-index`` source exactly as the Sincronização page lists it.
"""
from __future__ import annotations

from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.b3.index.query_engine import (
    index as _query_index,
    rank_history as _query_rank_history,
    summary as _summary,
)
from data_sources.b3.index.catalog import INDEX_CATALOG

# ── the skill's display helpers (no forked numerics) ────────────────────────
from skills.b3.index.helpers import (
    clean_type as _fmt_type,         # "ON      NM" → "ON NM"
    format_pct as _fmt_pct,         # "10,886%"
    format_qty as _fmt_qty,         # "3.535.764.048"
    pie_colors as _pie_colors,      # deterministic doughnut palette
)

# [v2.0.11] The user's color scheme on the Índices tables (the same vocab
# the Mercado → Proventos tables wear — one definition, no forked colors):
# the ticker pill (skills/_colors/vocab.py) on the Código column of every
# constituents table.
from skills._colors.vocab import (
    ticker_suffix_color as _tk_suffix_color,
    ticker_suffix_label as _tk_suffix_label,
)

_ERR = ("Composição de índices indisponível — sincronize a fonte "
        "b3-index (Índices B3) na página Sincronização.")


# ── helpers ─────────────────────────────────────────────────────────────────
# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import fmt_date as _fmt_date


def _snapshot() -> dict[str, Any]:
    """summary() + every active index in ONE call set; ``_error`` on failure.

    Overview and each index view share the same summary-driven error
    path (missing DB, empty sync state); the per-index views re-query
    their own composition lazily.
    """
    try:
        summ = _summary()
    except Exception:
        return {"_error": _ERR}
    if summ.get("status") != "ok":
        return {"_error": _ERR}
    indices = [i for i in summ.get("indices", [])
               if i["active"] and i["constituent_count"] > 0]
    if not indices:
        return {"_error": (
            "Nenhum índice sincronizado — a fonte b3-index sincronizou sem "
            "composições. Rode a sincronização novamente na página "
            "Sincronização.")}
    return {"indices": indices}


def _index_data(code: str) -> dict[str, Any]:
    """query_index(code) with the shared error path."""
    try:
        data = _query_index(code)
    except Exception:
        return {"_error": _ERR}
    if data.get("status") != "ok":
        return {"_error": _ERR}
    if not data.get("constituents"):
        return {"_error": (
            f"O índice {code} sincronizou sem constituintes — rode a "
            "sincronização da fonte b3-index novamente na página "
            "Sincronização.")}
    return data


def _type_groups(constituents: list[dict[str, Any]]) -> list[tuple[str, int, float]]:
    """Group constituents by spec prefix ("ON NM" → "ON"), summed weight.

    Returns [(prefix, count, summed_participation)] sorted by weight.
    """
    groups: dict[str, list[int | float]] = {}
    for c in constituents:
        prefix = _fmt_type(c.get("type")).split(" ")[0] if c.get("type") else "?"
        g = groups.setdefault(prefix, [0, 0.0])
        g[0] += 1
        v = c.get("participation")
        if v is not None:
            g[1] += v
    return sorted(((k, int(v[0]), round(v[1], 3)) for k, v in groups.items()),
                  key=lambda t: t[2], reverse=True)


def _doughnut(title: str, labels: list[str], data: list[float],
              description: str, legend: bool = False,
              cutout: str = "45%") -> dict:
    """Doughnut chart section; legend off for the full-composition ring."""
    cd: dict[str, Any] = {
        "type": "doughnut",
        "data": {"labels": labels, "datasets": [{
            "label": "Participação (%)",
            "data": data,
            "backgroundColor": _pie_colors(len(data)),
            "borderWidth": 1,
        }]},
        "options": {
            "cutout": cutout,
            "plugins": {"legend": {"display": legend}},
            "tooltipUnit": "%",
        },
    }
    return chart_section(title, cd, description=description)


# ── service ─────────────────────────────────────────────────────────────────
class IndexesService:
    """Mercado page / Índices family — 6 subtab payloads (FLAT, no ticker)."""

    # ── Visão Geral ─────────────────────────────────────────────────────────
    def overview(self) -> dict[str, Any]:
        """Quais índices acompanhar — KPIs + índices + presença cruzada.

        Landing subtab (the static's Resumo tab): the GENERAL view — the
        synced indices side by side + which tickers ride in more than one
        (the cross-index comparison the static could not answer without
        flipping 5 tabs). Each index's own composition lives in its subtab.
        """
        snap = _snapshot()
        if "_error" in snap:
            return error_payload("", snap["_error"])

        indices = snap["indices"]
        by_code: dict[str, dict[str, Any]] = {}
        for i in indices:
            by_code[i["code"]] = i

        # Pull each composition once for the cross view + weights.
        comps: dict[str, list[dict[str, Any]]] = {}
        for i in indices:
            data = _index_data(i["code"])
            if "_error" not in data:
                comps[i["code"]] = data["constituents"]
        # [v2.1.14] openai P2 — a PARTIAL intersection must never read
        # as the full comparison: when some compositions fail to load
        # while others succeed, the failed names ride the cross view's
        # note ("sem composição de: …") — silent absence would answer
        # "PETR4 está em 1 índice" for a book it might ride in 3.
        missing_comp = [i["code"] for i in indices if i["code"] not in comps]

        # Cross-index presence (ticker → indexes).
        presence: dict[str, dict[str, Any]] = {}
        for code, constituents in comps.items():
            for c in constituents:
                p = presence.setdefault(c["ticker"], {
                    "ticker": c["ticker"],
                    "company": c.get("company_name") or "",
                    "indexes": [],
                    "best": (c.get("participation") or 0.0, code),
                })
                p["indexes"].append(code)
                if (c.get("participation") or 0.0) > p["best"][0]:
                    p["best"] = (c.get("participation") or 0.0, code)
        multi = [p for p in presence.values() if len(p["indexes"]) >= 2]
        multi.sort(key=lambda p: (-len(p["indexes"]), -p["best"][0]))

        # KPIs
        total_rows = sum(i["constituent_count"] for i in indices)
        ref_dates = {i["last_date"] for i in indices if i["last_date"]}
        top_overall = max(
            ((c.get("participation") or 0.0, code, c["ticker"])
             for code, cs in comps.items() for c in cs),
            default=None)
        kpis: list[dict[str, Any]] = [
            kpi("Índices ativos", f"{len(indices)}",
                f"{len(INDEX_CATALOG)} índices no catálogo da B3; "
                f"{len(indices)} sincronizados: "
                f"{', '.join(i['code'] for i in indices)}. Ative outros "
                "no catálogo (data_sources/b3/index) para sincronizar."),
            kpi("Data de referência",
                _fmt_date(sorted(ref_dates)[-1]) if ref_dates else "-",
                "Composições vigentes na data — a B3 revisa a carteira dos "
                "índices trimestralmente (o sincronizador busca a vigente)."),
            kpi("Constituintes", f"{total_rows}",
                "Somatório das linhas de composição dos índices "
                "sincronizados (um papel pode figurar em mais de um)."),
            kpi("Em 2+ índices", f"{len(multi)}",
                "Papéis presentes em dois ou mais índices simultaneamente — "
                "a tabela 'Presença em índices' lista todos."),
        ]
        if top_overall:
            w, code, ticker = top_overall
            kpis.append(kpi(
                "Maior peso", f"{ticker}",
                f"{_fmt_pct(w)} no {code} — a maior participação individual "
                "entre todos os índices sincronizados."))

        # Table 1 — synced indices side by side (static's Resumo + weights).
        rows = []
        for i in indices:
            cs = comps.get(i["code"], [])
            top5 = round(sum((c.get("participation") or 0.0)
                             for c in cs[:5]), 3) if cs else None
            top = cs[0] if cs else None
            rows.append([
                i["code"], i["name"], str(i["constituent_count"]),
                f"{top['ticker']} · {_fmt_pct(top.get('participation'))}"
                if top else "-",
                _fmt_pct(top5) if top5 is not None else "-",
                _fmt_date(i["last_date"]) or "-",
            ])
        tbl = table_section(
            "Índices sincronizados",
            ["Código", "Nome", "Constituintes", "Maior peso", "Top 5",
             "Data Ref."],
            rows,
            description=(
                "Os índices ativos no catálogo da B3, lado a lado com o "
                "maior peso individual e a concentração do top 5 — clique "
                "no índice nas sub-abas abaixo para a composição completa."
            ),
            note=("Ativos por padrão: IBOV, SMLL, BDRX, IFIX e IDIV; o "
                  "catálogo da B3 lista 26 — os demais podem ser ativados "
                  "no sincronizador."),
        )
        tbl["sortable"] = True

        # Table 2 — cross-index presence (NEW vs the static).
        cross_rows = [
            [p["ticker"], p["company"], str(len(p["indexes"])),
             " + ".join(p["indexes"]),
             f"{_fmt_pct(p['best'][0])} ({p['best'][1]})"]
            for p in multi
        ]
        cross = table_section(
            "Presença em índices",
            ["Ticker", "Empresa", "Índices", "Quais", "Maior peso"],
            cross_rows,
            description=(
                "Papéis presentes em DOIS ou mais índices sincronizados — "
                "o cruzamento que o dashboard estático não respondia sem "
                "alternar entre as abas de cada índice."
            ),
            note=("Ordenado por nº de índices e maior peso; a composição "
                  "de cada índice individual está na sua sub-aba."
                  + ("" if not missing_comp else
                     " Comparação entre índices CARREGADOS — sem composição "
                     "de: " + ", ".join(missing_comp) + ".")),
        )
        cross["sortable"] = True

        # [v2.1.15] mistral F2 (the v2.1.14 review) — Índices was the
        # only Mercado family without the 🛰️ freshness line (7 of 8;
        # the commit said all 8). Its freshness story is the most
        # unusual of the family: compositions grow ONE SNAPSHOT per
        # sync, so a stale Índices tab can read weeks of lag with no
        # word. The same four-line pattern focus.py wears.
        out = {"status": "ok", "kpis": kpis, "sections": [tbl, cross]}
        try:
            from webui.services.freshness import freshness_line
            from skills._freshness import get_freshness
            _last = sorted(ref_dates)[-1] if ref_dates else None
            _fr = freshness_line([{"label": "b3-index",
                                   "sync": "b3-index",
                                   "last_obs": _last,
                                   "monthly": False}],
                                  get_freshness())
            if _fr:
                out["freshness"] = _fr
        except Exception:
            pass
        return out

    # ── Per-index views ─────────────────────────────────────────────────────
    def _view(self, code: str) -> dict[str, Any]:
        """One index: KPIs + full doughnut + type doughnut + full table."""
        data = _index_data(code)
        if "_error" in data:
            return error_payload("", data["_error"])

        constituents = data["constituents"]
        name = data.get("name", code)
        desc = data.get("description", "")
        ref = data.get("ref_date", "")

        # KPIs
        top = constituents[0]
        top5 = round(sum((c.get("participation") or 0.0)
                         for c in constituents[:5]), 3)
        groups = _type_groups(constituents)
        types_txt = " · ".join(f"{g[0]} {g[1]}" for g in groups[:3])
        kpis: list[dict[str, Any]] = [
            kpi("Constituintes", str(len(constituents)),
                f"Composição de {name} vigente em {_fmt_date(ref)}. "
                f"{desc}."),
            kpi("Data de referência", _fmt_date(ref) or "-",
                "Composição vigente — a B3 revisa a carteira "
                "trimestralmente; o sincronizador grava a vigente "
                "(fonte b3-index)."),
            kpi("Maior peso", top["ticker"],
                f"{top.get('company_name') or ''} — "
                f"{_fmt_pct(top.get('participation'))} de peso."),
            kpi("Top 5 — concentração", _fmt_pct(top5),
                "Soma dos pesos dos 5 maiores: "
                + ", ".join(f"{c['ticker']} {_fmt_pct(c.get('participation'))}"
                            for c in constituents[:5]) + "."),
            kpi("Tipos de ativo", types_txt or "-",
                "Pelo prefixo da especificação B3: "
                + ", ".join(f"{g[0]} {g[1]} ({_fmt_pct(g[2])})"
                            for g in groups) + "."),
        ]

        # Chart 1 — the composition doughnut: TOP 15 + one aggregate
        # "Outros (N)" slice. [v2.1.14] openai P2 — the ring was EVERY
        # constituent (78-136 slices in IBOV/SMLL): past the top weights
        # each slice is thinner than a pixel and the ring reads as noise,
        # so it now carries the 15 that are actually readable + the sum
        # of the rest — and the complete sortable table below stays the
        # full legend (the original top-15 bar complaint the every-ring
        # fixed is answered by the TABLE, not by sub-pixel slices).
        top_c = constituents[:15]
        rest_c = constituents[15:]
        labels = [c["ticker"] for c in top_c]
        weights = [c.get("participation") or 0.0 for c in top_c]
        if rest_c:
            labels.append(f"Outros ({len(rest_c)})")
            weights.append(round(sum(c.get("participation") or 0.0
                                     for c in rest_c), 3))
        full = _doughnut(
            f"{code} — composição (top 15 + Outros)",
            labels, weights,
            description=(
                f"Os 15 maiores pesos do {code}"
                + (f" + a fatia \"Outros\" somando os {len(rest_c)} "
                   "constituintes restantes" if rest_c else
                   f" — os {len(constituents)} constituintes cabem no "
                   "topo sem agregação")
                + "; o tooltip identifica cada fatia. A tabela completa "
                "e ordenável abaixo é a legenda de TODOS os "
                f"{len(constituents)} constituintes."
            ),
        )

        # Chart 2 — composition by asset type (NEW).
        t_labels = [f"{g[0]} ({g[1]})" for g in groups]
        t_data = [g[2] for g in groups]
        by_type = _doughnut(
            f"{code} — por tipo de ativo",
            t_labels, t_data,
            description=(
                "Peso somado por prefixo da especificação B3 "
                "(ON/PN/UNT para ações, DRN para BDRs, CI para fundos) — "
                "quantidade de papéis entre parênteses."
            ),
            legend=True,
            cutout="55%",
        )

        # ── [v2.0.11] THE RANK EVOLUTION — the per-sync rank history
        # (the user's ask: "create a way to save rank per ticker, so
        # show evolution as one company raises or lower on that rank").
        # Every sync now saves one rank snapshot per (ticker, day) in
        # rank_history (plus a one-time backfill of the historical
        # ref_dates already stored); this section reads it back: the Δ
        # column on the main table below + the movers chart + the
        # per-date rank matrix.
        # [v2.0.11 fix 1] ONE snapshot is no longer INVISIBLE: the user
        # ("no idea if you did this, i cant see anything, but yet, there
        # is just today and current indices rankings") was right — a
        # fresh install has a single day and the >= 2 gate hid every
        # piece of the feature. The matrix + its honest note render from
        # day one; the Δ column and the movers chart wait for the SECOND
        # distinct day (a same-day re-sync replaces the day's own
        # snapshot — it never counts as evolution).
        rank_secs: list[dict[str, Any]] = []
        delta_by_ticker: dict[str, dict[str, Any]] = {}
        moved_by: dict[str, int] = {}
        try:
            hist = _query_rank_history(code)
        except Exception:
            hist = {"status": "error"}
        prev_date = ""
        if hist.get("status") == "ok" and len(hist.get("dates") or []) >= 1:
            dates = hist["dates"]
            last_date = dates[-1]
            if len(dates) >= 2:
                prev_date = dates[-2]
            rank_by: dict[str, dict[str, int]] = {}
            name_by: dict[str, str] = {}
            for r in hist.get("rows") or []:
                rank_by.setdefault(r["ticker"], {})[r["snap_date"]] = \
                    int(r["rank"] or 0)
                name_by[r["ticker"]] = r.get("company_name") or ""
            # Δ vs the previous snapshot (rank DOWN = a RISE = green):
            if prev_date:
                for tk, by_date in rank_by.items():
                    now_r = by_date.get(last_date)
                    prev_r = by_date.get(prev_date)
                    if now_r is None or prev_r is None:
                        continue
                    d = prev_r - now_r        # positive = rank improved
                    if d:
                        moved_by[tk] = abs(d)
                        delta_by_ticker[tk] = {
                            "text": f"{prev_r}→{now_r}",
                            "delta": {"text": ("↑" if d > 0 else "↓")
                                      + str(abs(d)),
                                      "dir": 1 if d > 0 else -1},
                            "tooltip": (f"Rank {prev_r} → {now_r} vs o snapshot "
                                        f"de {_fmt_date(prev_date)} — "
                                        + ("subiu" if d > 0 else "caiu")
                                        + f" {abs(d)} posição(ões)."),
                        }
            # (a) The MOVERS CHART — the biggest |Δ| tickers' rank over
            # every snapshot, y-axis REVERSED (rank 1 on top): a line
            # going UP on screen = a company RISING in the index.
            movers = sorted(moved_by.items(), key=lambda kv: -kv[1])
            if len(movers) >= 1:
                chart_tks = [tk for tk, _ in movers[:8]]
                movers_labels = [_fmt_date(d) for d in dates]
                palette = ["#0d9488", "#dc2626", "#f59e0b", "#7c3aed",
                           "#0369a1", "#65a30d", "#be185d", "#475569"]
                ds = []
                for i, tk in enumerate(chart_tks):
                    ds.append({
                        "label": tk,
                        "data": [rank_by[tk].get(d) for d in dates],
                        "backgroundColor": palette[i % len(palette)],
                        "borderColor": palette[i % len(palette)],
                        "borderWidth": 2, "pointRadius": 2,
                        # [v2.1.14] openai P2 — straight segments between
                        # sync snapshots (rank is an INTEGER that jumps
                        # between fotos; a spline overshoots a rank the
                        # book never held between two snapshots).
                        "tension": 0.0, "fill": False,
                        "spanGaps": True,
                    })
                cd = {
                    "type": "line",
                    "data": {"labels": movers_labels, "datasets": ds},
                    "options": {
                        "scales": {
                            "y": {"reverse": True,
                                  "title": {"display": True,
                                            "text": "Rank (1 = topo)"}},
                        },
                        "plugins": {"legend": {"display": True,
                                               "position": "top"}},
                    },
                }
                rank_secs.append(chart_section(
                    f"Evolução do rank — {len(chart_tks)} maiores movimentos",
                    cd,
                    description=(
                        f"O RANK das {len(chart_tks)} empresas que mais "
                        f"moveram no {code} entre os snapshots "
                        f"{_fmt_date(dates[0])} e {_fmt_date(dates[-1])} — "
                        "o eixo y é INVERTIDO (rank 1 no topo): linha "
                        "subindo na tela = empresa SUBINDO no índice. Um "
                        "ponto por foto de sincronização da fonte "
                        "b3-index (re-sincronizar no mesmo dia substitui "
                        "a foto); linhas que começam no meio entraram no "
                        "índice, linhas que terminam antes do fim saíram."
                    ),
                ))
            # (b) The per-date rank MATRIX — one column per snapshot
            # (newest first), one row per ticker sorted by the current
            # rank; "—" when the paper was not in the index that day.
            matrix_dates = list(reversed(dates[-10:]))
            rows_m = []
            current = sorted(
                ((tk, by.get(last_date)) for tk, by in rank_by.items()
                 if by.get(last_date)),
                key=lambda t: (t[1] or 9999))
            gone = sorted(
                ((tk, max(by.values()))
                 for tk, by in rank_by.items()
                 if not by.get(last_date)),
                key=lambda t: t[1])
            for tk, _r in current + gone:
                by = rank_by[tk]
                cells = []
                for d in matrix_dates:
                    r = by.get(d)
                    if r is None:
                        cells.append("—")
                        continue
                    entry = {"text": str(r)}
                    if d == last_date and tk in delta_by_ticker:
                        entry["delta"] = delta_by_ticker[tk]["delta"]
                        entry["tooltip"] = delta_by_ticker[tk]["tooltip"]
                    cells.append(entry)
                rows_m.append([
                    {"text": tk, "pill": _tk_suffix_color(tk),
                     "tooltip": (_tk_suffix_label(tk)
                                 or f"{name_by.get(tk, '')}")},
                    name_by.get(tk, ""),
                    *cells,
                ])
            one_snap = len(dates) < 2
            matrix = table_section(
                "Rank por sincronização",
                ["Ticker", "Empresa",
                 *[{"text": _fmt_date(d),
                    "tooltip": "Snapshot da sincronização de "
                               + _fmt_date(d)} for d in matrix_dates]],
                rows_m,
                description=(
                    f"O rank de cada papel do {code} em cada snapshot "
                    "(um por sincronização — a mais recente primeiro); "
                    + ("a célula da data mais recente carrega o movimento "
                       "vs o snapshot anterior (↑ verde subiu / ↓ vermelho "
                       "caiu); "
                       if not one_snap else "")
                    + "\"—\" = fora do índice naquele dia. As "
                    "linhas do fim são papéis que SAÍRAM (ordenados pelo "
                    "último rank conhecido)."
                ),
                note=(
                    ("⏳ Só UM snapshot por enquanto (" + _fmt_date(last_date)
                     + ") — o rank de cada papel já está sendo SALVO por "
                     "sincronização; sincronize a fonte b3-index em outro "
                     "dia e a evolução (a coluna Δ, o gráfico de maiores "
                     "movimentos e as colunas por data) aparece aqui "
                     "automaticamente." if one_snap else
                     "O histórico cresce um snapshot por sincronização "
                     "da fonte b3-index (re-sincronizar no mesmo dia "
                     "substitui o do dia) — os ranks mudam conforme os "
                     "pesos/participações recalculam.")
                ),
            )
            matrix["sortable"] = True
            rank_secs.append(matrix)

        # ── [v2.1.8] THE DAILY-DRIFT RANK — the user's insight (“i know
        # officially the indexes are updated every 3 months, but daily
        # the weight of the companies change depending on their prices
        # rising or falling, and it does make the position on the rank
        # to change”): the official snapshot's theoretical quantities ×
        # each day's closes recompute the weights every pregão since the
        # snapshot, and the rank rides the recomputed weights — the
        # evolution chart renders from ONE snapshot + cotahist, no
        # second b3-index sync needed (the sync-based pair above still
        # owns the per-snapshot story).
        # [v2.1.10] computed BEFORE the table (the constituents table's
        # Drift checkbox column needs the drift's chartable members —
        # the user's standing ask: "a chart with selection boxes in
        # front of each company in the Todos os constituintes table").
        # [v2.1.11] RENDERED AFTER THE TABLE AGAIN (the user's call:
        # "you also moved the chart to be along side 2 ring charts, i
        # didnt ask for that, revert") — the section ORDER goes back to
        # the v2.1.9 story (rings → table → drift), while the PAYLOAD
        # computation stays above (the checkbox column still wires into
        # this chart below it).
        try:
            daily_secs = self._daily_drift_sections(code, constituents, ref)
        except Exception:
            daily_secs = []
        drift_rs = ((daily_secs[0].get("rank_selector") or {})
                    if daily_secs else {})
        drift_tks = {str(t) for t in drift_rs.get("tickers") or []}
        drift_movers = {str(t) for t in drift_rs.get("movers") or []}

        # Full table — EVERY constituent (user request: was top-20).
        # [v2.0.11] The Ticker column wears the suffix PILL (the user's
        # color-scheme ask) and a Δ column rides beside Rank when the
        # rank history has a previous snapshot to diff against.
        # [v2.0.13] ``has_delta`` keyed on prev_date, NOT on whether
        # anything moved (openai 2.3): two consecutive snapshots with
        # EXACTLY the same ranks left delta_by_ticker empty — the Δ
        # column vanished although the history was rich enough to say
        # "0". The column now rides whenever a previous snapshot
        # exists; every-unchanged books read a clean column of "—".
        has_delta = bool(prev_date)
        rows = []
        for c in constituents:
            tk = c["ticker"]
            tk_cell = {"text": tk, "pill": _tk_suffix_color(tk)}
            lab = _tk_suffix_label(tk)
            if lab:
                tk_cell["tooltip"] = lab
            # [v2.1.10] THE DRIFT CHECKBOX (the user's standing ask):
            # a first-column checkbox wired to the drift chart above
            # (the SAME data-rs-key/data-rs-tk contract the 🗂️ panel
            # carries — the two surfaces share one pick). Members the
            # drift chart can't draw (no closes / corp-action guard)
            # read a muted dash with the honest why.
            if drift_rs:
                cb: Any = (
                    {"rs": {"key": str(drift_rs.get("key") or ""),
                            "tk": tk, "on": tk in drift_movers}}
                    if tk in drift_tks else
                    {"text": "—", "tooltip": "Fora do gráfico de drift "
                     "(sem cotações no cotahist ou degrau ≥ 2× — "
                     "desdobramento provável)."})
            else:
                cb = ""
            row: list[Any] = [str(c.get("rank", ""))]
            if has_delta:
                d = delta_by_ticker.get(tk)
                row.append(d if d is not None else "—")
            row.extend([tk_cell, c.get("company_name") or "",
                        _fmt_type(c.get("type")),
                        _fmt_qty(c.get("theorical_qty")),
                        _fmt_pct(c.get("participation"))])
            # [v2.1.10] the checkbox rides RIGHT AFTER the ticker (the
            # columns' own order: Rank · Δ · Ticker · Drift · Empresa…).
            row.insert(3 if has_delta else 2, cb)
            rows.append(row)
        cols: list[Any] = ["Rank"]
        if has_delta:
            cols.append({"text": "Δ",
                         "tooltip": "Movimento do rank vs o snapshot de "
                                    + (prev_date and _fmt_date(prev_date)
                                       or "—")
                                    + " (↑ subiu / ↓ caiu)."})
        cols.extend(["Ticker", {"text": "Drift",
                                "tooltip": "Marca esta empresa no gráfico "
                                           "Evolução diária do rank abaixo "
                                           "(a mesma escolha da caixa 🗂️ "
                                           "— fica guardada por índice)."},
                     "Empresa", "Tipo", "Qtde", "Part. %"])
        tbl = table_section(
            f"Todos os constituintes ({len(constituents)})",
            cols,
            rows,
            description=(
                f"A composição INTEIRA de {name} em {_fmt_date(ref)} — o "
                "dashboard estático listava apenas o top 20. "
                + ("A coluna Δ mostra o movimento do rank vs o snapshot "
                   "anterior. " if has_delta else "")
                + "O ticker carrega a cor da sua classe (ON/PN/UNIT/BDR). "
                "A coluna Drift liga/desliga a linha da empresa no "
                "gráfico Evolução diária do rank abaixo (o mesmo 🗂️, "
                "em cada linha). "
                "Clique no cabeçalho para ordenar."
            ),
        )
        tbl["sortable"] = True
        # [v2.1.9] COLLAPSED BY DEFAULT (the user's ask: "for all the
        # indices make the table Todos os constituintes collapsed by
        # default") — the ~80-row table is a reference ledger, not a
        # first-fold read; the <details> summary carries the count so
        # the user knows what's inside before opening (the same
        # val-collapse convention the Histórico mensal table wears).
        tbl["collapsed"] = True

        return {"status": "ok", "kpis": kpis,
                # [v2.1.11] the drift chart rides AFTER the constituents
                # table again (the v2.1.9 story — the user's "revert"):
                # rings → table → drift → the sync-based pair.
                "sections": [full, by_type, tbl, *daily_secs, *rank_secs]}

    @staticmethod
    def _daily_drift_sections(code: str, constituents: list[dict[str, Any]],
                              ref: str) -> list[dict[str, Any]]:
        """The daily price-driven rank evolution (v2.1.8 — see _view).

        Method (honest and disclosed): the LATEST official snapshot is
        the anchor — each member's theoretical quantity q_i rides
        straight from B3 (theorical_qty) or, when the qty is missing,
        from participation ÷ the anchor-day close (the units cancel;
        only the RELATIVE drift matters). For every trading day since
        the snapshot, W_i(t) ∝ q_i × P_i(t) (the last close ≤ t — a day
        the paper didn't print keeps yesterday's price), the rank sorts
        the W's, and the chart draws the 8 biggest rank movers with the
        y axis REVERSED (rank 1 on top — a line rising on screen = a
        company rising in the index). A ≥2× price step inside the window
        is a corp-action artifact — that member drops from the chart
        (the note names it; the same bar the v2.1.8 Correlação guard
        rides). Renders only when the window spans ≥ 2 sessions.
        """
        if not constituents or not ref:
            return []
        from datetime import date as _d, timedelta as _td
        try:
            anchor_from = (_d.fromisoformat(ref)
                           - _td(days=10)).isoformat()
        except ValueError:
            return []
        from data_sources.b3.cotahist.query_engine import (
            daily_closes as _daily_closes,
        )
        res = _daily_closes([str(c.get("ticker") or "")
                             for c in constituents], anchor_from)
        if not isinstance(res, dict) or res.get("status") != "ok":
            return []
        closes: dict[str, dict[str, float]] = res.get("symbols") or {}
        # the anchor price P_i(t0): the member's last close ON/before the
        # snapshot day (a member with no anchor drops — honestly listed)
        anchor: dict[str, float] = {}
        for tk, series in closes.items():
            for d in sorted(series):
                if d <= ref:
                    anchor[tk] = series[d]
                else:
                    break
        q: dict[str, float] = {}
        # [v2.1.9] ONE BASIS FOR EVERY MEMBER (deepseek 2 / mistral 3): a
        # qty-based weight is ∝ SHARES; a participation ÷ anchor weight
        # is ∝ shares/Σ(qty·P) — MIXING the two (the old per-member
        # fallback) put the fallback members at ~1e-9 of the qty
        # members' weights, pinned at the bottom rank forever. The basis
        # is chosen ONCE by coverage: theorical_qty when EVERY anchored
        # member carries it, participation otherwise; a member without
        # the chosen basis falls into the missing disclosure (the
        # honest gap) instead of a foreign-scale weight.
        anchored = [c for c in constituents
                    if str(c.get("ticker") or "") in anchor
                    and anchor[str(c.get("ticker") or "")] > 0]
        _qty_ok = [c for c in anchored
                   if isinstance(c.get("theorical_qty") or 0, (int, float))
                   and (c.get("theorical_qty") or 0) > 0]
        use_qty = bool(anchored) and len(_qty_ok) == len(anchored)
        for c in anchored:
            tk = str(c.get("ticker") or "")
            qty = c.get("theorical_qty") or 0
            part = c.get("participation") or 0.0
            if use_qty:
                q[tk] = float(qty)
            elif isinstance(part, (int, float)) and part > 0:
                q[tk] = float(part) / anchor[tk]
        if len(q) < 2:
            return []
        # every trading day since the snapshot (any member's prints are
        # the session calendar), the anchor day first
        dates = sorted({ref} | {d for tk in q for d in closes.get(tk, {})
                                if d >= ref})
        if len(dates) < 2:
            return []
        # the weights + ranks per day (a member that stops printing
        # keeps its last close — its weight freezes; the ranks still
        # move around it)
        last_p = dict(anchor)
        rank_by: dict[str, dict[str, int]] = {tk: {} for tk in q}
        for d in dates:
            w: dict[str, float] = {}
            for tk in q:
                px = closes.get(tk, {}).get(d)
                if px is not None and px > 0:
                    last_p[tk] = px
                w[tk] = q[tk] * last_p[tk]
            order = sorted(w, key=lambda tk: -w[tk])
            for i, tk in enumerate(order):
                rank_by[tk][d] = i + 1
        r0 = {tk: rank_by[tk][dates[0]] for tk in q}
        r1 = {tk: rank_by[tk][dates[-1]] for tk in q}
        moved = sorted(((tk, r0[tk] - r1[tk]) for tk in q),
                       key=lambda kv: (-abs(kv[1]), kv[0]))
        # the corp-action guard: a ≥2× step is a desdobramento — that
        # member's line would be the EVENT, not the drift
        split_tks: list[str] = []
        for tk in q:
            prev = anchor[tk]
            for d in dates:
                px = closes.get(tk, {}).get(d)
                if px is None or not px > 0:
                    continue
                if px / prev >= 2.0 or px / prev <= 0.5:
                    split_tks.append(tk)
                    break
                prev = px
        chart_tks = [tk for tk, _ in moved if tk not in split_tks]
        if not chart_tks:
            return []
        # [v2.1.9] THE SELECTOR (the user's ask: "add a box to select
        # which companies i want from each index to show on the
        # Evolução diária do rank"): the chart ships EVERY chartable
        # member's line, the default view stays the movers-era idea of
        # a small starting set and every other member rides HIDDEN
        # (Chart.js dataset-level ``hidden``); the client's checkbox
        # box flips per-member visibility and keeps the pick in
        # localStorage (per index). The payload names the default set so
        # "padrão" restores it.
        # [v2.1.12] THE DEFAULT IS THE TOP 5 OF THE RANK (the user's
        # ask: "by default select top 5 from rank, but we should be
        # able to unselect it as well") — the 8-biggest-movers default
        # picked by MOVEMENT, which surprised the reader when the
        # wanted names (PETR4, VALE3…) weren't the ones lit; the
        # default now lights the 5 BEST-RANKED members (r1 = the rank
        # on the latest session; the palette covers every pick).
        movers = sorted(chart_tks, key=lambda t: (r1.get(t) or 10**9),
                        )[:5]
        palette = ["#0d9488", "#dc2626", "#f59e0b", "#7c3aed",
                   "#0369a1", "#65a30d", "#be185d", "#475569"]
        ds = []
        for i, tk in enumerate(chart_tks):
            ds.append({
                "label": tk,
                "data": [rank_by[tk].get(d) for d in dates],
                "backgroundColor": palette[i % len(palette)],
                "borderColor": palette[i % len(palette)],
                "borderWidth": 2, "pointRadius": 0,
                # [v2.1.14] openai P2 (the sync chart's twin) — straight
                # segments: the rank is an INTEGER per pregão; a spline
                # between daily closes bends through ranks the book
                # never printed.
                "tension": 0.0, "fill": False,
                "spanGaps": True,
                "hidden": tk not in movers,
            })
        cd = {
            "type": "line",
            "data": {"labels": dates, "datasets": ds},
            "options": {
                "scales": {
                    "y": {"reverse": True,
                          "title": {"display": True,
                                    "text": "Rank (1 = topo)"}},
                },
                "plugins": {"legend": {"display": True,
                                       "position": "top"}},
            },
        }
        # ISO labels (not pre-formatted) so the range selector's
        # lexicographic slicing works — renderValChart formats the
        # ticks dd/mm/yyyy itself. The honest disclosures (the anchor,
        # the corp-action drops, the members without closes) ride the
        # DESCRIPTION — chart sections render no separate note.
        notes: list[str] = [
            "⚖️ Ancorado na carteira oficial de " + _fmt_date(ref)
            + " — a quantidade teórica de cada papel é FIXA e o peso "
            "deriva só com o preço (a B3 recalcula a participação todo "
            "pregão); antes do rebalanceamento trimestral a composição "
            "era outra."
        ]
        if split_tks:
            notes.append(
                "⚠️ Fora do gráfico (degrau ≥ 2× no fechamento dentro da "
                "janela — desdobramento/grupamento provável): "
                + ", ".join(split_tks) + ".")
        missing = [str(c.get("ticker") or "") for c in constituents
                   if str(c.get("ticker") or "") not in q]
        if missing:
            notes.append(
                "Sem cotações no cotahist (ficam de fora do drift): "
                + ", ".join(missing) + ".")
        sec = chart_section(
            "Evolução diária do rank (drift por preço)",
            cd,
            description=(
                f"O rank de cada papel recalculado A CADA PREGÃO desde a "
                f"carteira oficial de {_fmt_date(ref)}: a quantidade "
                "teórica de cada constituinte × o fechamento do dia (o "
                "peso anda com o preço — a composição oficial muda a "
                "cada trimestre, o peso TODO DIA). O eixo y é INVERTIDO "
                "(rank 1 no topo): linha subindo na tela = papel "
                "SUBINDO no índice. "
                # [v2.1.12] the default reads the RANK now, not the
                # movement (the user's call: "by default select top 5
                # from rank") — and the ★ stops meaning "maior
                # movimento" (it means "um dos 5 primeiros do rank").
                + ("O PADRÃO mostra os 5 PRIMEIROS do rank — use a "
                   "caixa 🗂️ para escolher QUAIS empresas ver (a "
                   "escolha fica guardada por índice). "
                   if len(chart_tks) > len(movers)
                   else "Os 5 primeiros do rank. ")
                + "Um pregão por ponto. "
                + " ".join(notes)
            ),
        )
        sec["price_range_selector"] = True
        # [v2.1.12] THE 2× HEIGHT (the user's ask: "make the actual
        # chart 2x bigger height") — the section-level chart_height
        # rides the renderer (the v2.0.10 contract); 600px = 2× the
        # 300px default every other chart card wears.
        sec["chart_height"] = 600
        # [v2.1.9] the company-selector payload: key (the localStorage
        # slot), the default movers, and every chartable member IN
        # RANK-MOVE ORDER (the checkbox list's own order).
        sec["rank_selector"] = {
            "key": f"{code}-drift",
            "movers": movers,
            "tickers": chart_tks,
        }
        return [sec]

    def ibov(self) -> dict[str, Any]:
        """Ibovespa — a carteira das 78+ maiores da B3."""
        return self._view("IBOV")

    def smll(self) -> dict[str, Any]:
        """Small Cap — menor capitalização com liquidez."""
        return self._view("SMLL")

    def bdrx(self) -> dict[str, Any]:
        """BDRX — BDRs não patrocinados."""
        return self._view("BDRX")

    def ifix(self) -> dict[str, Any]:
        """IFIX — a carteira dos FIIs."""
        return self._view("IFIX")

    def idiv(self) -> dict[str, Any]:
        """IDIV — os maiores pagadores de dividendos."""
        return self._view("IDIV")
