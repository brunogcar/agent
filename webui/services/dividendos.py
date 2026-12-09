"""webui/services/dividendos.py — Mercado page / Proventos family data service (DDM).

[v1.18] The Proventos family of the ``/webui/mercado`` page — a reorganized
take on the static ``dividends_dashboard.html`` reference (built by
skills/ddm/dividends/modes/dashboard.py: 1 flat tab — 4 KPIs + the
8-bucket distribution chart + the sortable agenda table over the WHOLE
agenda). Seventh family of the Mercado page (focus v1.12, fluxo v1.13,
índices v1.14, inflação v1.15, juros v1.16, ações v1.17) — the agenda de
dividendos (~94 events:
Código | Tipo | Valor (R$) | Registro | Ex | Pagamento; Dividendo vs JCP).

The headline of v1.18 is the BDR SPLIT: the agenda mixes B3 natives with
BDRs (Brazilian Depositary Receipts — foreign companies' shares traded on
B3, tickers ending in "34": AAPL34, GDBR34...), and their payouts live in
a different value universe (R$ 1,70-6,32 vs natives topping at ~R$ 1,13)
— 39 of ~94 events. The single flat table hid that; every view now
splits on the predicate.

Per the v1.8–v1.17 reorganization spirit the static's gaps get fixed,
not copied:

  overview → "o que a agenda B3 paga?"        (os 4 KPIs do estático,
              escopados às ações B3 + Empresas Pagadoras e Valor
              Mediano; a distribuição nas 8 faixas + o doughnut
              Dividendo/JCP + a tabela completa — os BDRs ficam na
              subaba BDRs)
  bdrs     → "e os BDRs?"                     (inédita: o mesmo
              tratamento para os recibos *34 — os pagamentos por
              recibo esticam a distribuição para a direita)
  empresas → "quem paga?"                     (inédita: a agenda
              agregada por empresa — eventos, valor total/média/máximo,
              último pagamento; Top 10 por valor e por eventos, as
              barras coloridas por classe B3/BDR)
  calendario → "quando cai?"                  (inédita: os pagamentos
              por dia — pago vs a pagar — + a tabela por data com os
              principais pagadores do dia)

Data layer = the SAME query engine the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.ddm.dividends.query_engine`` (memory_db/ddm/
    dividends.db — dividends: ~94 rows, the rolling monthly agenda)

Numerics = the skill's shared helpers (``skills/ddm/dividends/
helpers.py``): ``is_bdr`` (the *34 predicate), ``summarize`` (the scoped
KPI numbers), ``bucketize`` (the 8 value-range buckets),
``aggregate_by_empresa`` + ``aggregate_by_day`` — the same functions the
static dashboard uses; ``format_brl`` / ``format_int`` / ``format_date``
for the PT-BR display strings. No forked numerics.

Naming: the FAMILY display name is "Proventos" (the PT-BR umbrella for
dividends + JCP + rendimentos — the term the company tab already uses);
the registry family key is "dividendos" (the data source's name — the
company page's proventos:* keys are taken, and the family key names the
DATA, the pill names the VIEW).

Data conventions (v1.8 fix1 / v1.9–v1.17 lineage):
  - Table dates dd/mm/yyyy (sortable — _valSortKey parses that form);
    the calendário chart labels ship ISO "YYYY-MM-DD" on purpose —
    renderValChart formats date axes + tooltips client-side.
  - Every number is a PRE-FORMATTED PT-BR string — the client only
    colorizes (negative red, % green).
  - Degradation: missing/empty dividends.db → PT-BR ``_error`` naming
    the ``ddm-dividends`` source exactly as the Sincronização page
    lists it (DDM — dividendos).
"""
from __future__ import annotations

from datetime import date as _date, datetime as _dt, timedelta as _td
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.ddm.dividends.query_engine import (
    dividends_list as _dividends_list,
)

# ── the skill's display + numerics helpers (no forked numerics) ─────────────
from skills.ddm.dividends.helpers import (
    aggregate_by_day as _by_day,
    aggregate_by_empresa as _by_empresa,
    bucketize as _bucketize,
    format_brl as _brl,             # "R$ 0,017250" / "-" for None
    format_date as _fmt_data,       # "2026-11-15" → "15/11/2026"
    format_int as _int,             # "1.234"
    is_bdr as _is_bdr,
    summarize as _summarize,
)

_ERR = ("Agenda de proventos indisponível — sincronize a fonte "
        "ddm-dividends (DDM — dividendos) na "
        "página Sincronização.")

# [v1.28.6 fix 1] The tipo palette + the BDR slate accent — deliberately
# different so "é BDR" is never a tipo.
# [v1.28.9] UNIFIED with the registry — these still carried the v1.28.6
# "medium tones" (#e8a878/#e07b74) while every table badge and the
# company-page charts had moved to the v1.28.8 darker cut, so the
# Mercado page's four charts read as a different color family from the
# tables right beside them. Now the same registry values
# (skills/_colors/proventos.py — Dividendo #F9CEA2 · JCP #ECA6A6), the
# ONE palette everywhere; BDR keeps its slate (it is not a tipo).
_C_DIV = "#F9CEA2"    # Dividendo — rich peach (registry darker cut)
_C_JCP = "#ECA6A6"    # JCP — deep pink (registry darker cut)
_C_BDR = "#94a3b8"


# ── helpers ─────────────────────────────────────────────────────────────────
def _agenda() -> list[dict[str, Any]] | None:
    """The full agenda (Valor DESC); None on any failure.

    [v2.1.9] THE BDR UNION — the DDM agenda page (checked live: 126
    rows, ZERO *34 — payments of the current month, natives only)
    does NOT carry BDR proventos, so the BDRs subtab read "Sem BDRs
    na agenda" while the B3 dividends source DOES carry them (the
    per-ticker b3-dividends sync answers for BDRs — MSFT34 et al).
    The family's agenda is now DDM (the natives' window — payments
    of the current month) ∪ the B3 cash_dividends BDR rows in a
    comparable window (upcoming + the last 12 months), deduped by the
    5-day/2% rule — every subtab (Visão Geral's counts, BDRs, Por
    Empresa, Calendário) reads ONE coherent agenda.
    [v2.1.10] THE FAILURE-MASK FIX (openai 1.5): a broken DDM result
    (exception OR any non-ok status) now answers None — the whole
    family reads its own error path instead of a BDR-only partial
    agenda masquerading as "the agenda" (the B3 union NEVER masks
    a broken source; the OTHER direction stays graceful — a failing
    optional B3 side never breaks a valid DDM agenda).
    """
    try:
        res = _dividends_list(order_by="value", direction="desc")
    except Exception:
        res = None
    divs = (res or {}).get("dividends") if isinstance(res, dict) else None
    if divs is None:
        # [v2.1.10] non-ok DDM = the family's own error path — None
        # (never an empty agenda the B3 union could silently fill)
        if (res is None or not isinstance(res, dict)
                or res.get("status") != "ok"):
            return None
        divs = []
    merged = list(divs) + _bdr_b3_union(
        [d for d in divs if _is_bdr(d.get("ticker", ""))])

    def _vkey(d: dict) -> float:
        try:
            return float(d.get("value") or 0.0)
        except (TypeError, ValueError):
            return 0.0

    merged.sort(key=_vkey, reverse=True)
    return merged or None


# [v2.1.9] the B3-side BDR window: upcoming + the last 365 days (the
# DDM agenda's own "current month" window has no BDR twin; this window
# shows the BDR payment stream — the recent credits and what's coming).
# [v2.1.10] WIDENED TO 365 DAYS (the user's report: "is only displaying
# AAPL34 which is odd as there are some BDRs specifically for
# dividends, on previous versions of that tool, there were tons of
# BDRs with proventos") — the per-receipt stream pays quarterly or
# semiannually, so a 30-day window holds a handful of payers at best;
# a year of upcoming + recent payments reads the BDR universe the
# subtab was split off to show.
_BDR_UNION_WINDOW_DAYS = 365


def _bdr_b3_union(ddm_bdrs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The B3 cash_dividends BDR rows the DDM agenda misses.

    Reads the b3-dividends source (the per-ticker sync the company page
    fires) for *34/35/36 tickers, windows to upcoming + the last 30
    days, dedupes the share classes (ProventosService._pick_class_row's
    own rule) and the DDM rows themselves (the 5-day/2% merge rule the
    per-ticker walk rides). Any failure answers [] — the DDM story
    stays, never a broken page.
    """
    today = _date.today()
    window = (today - _td(days=_BDR_UNION_WINDOW_DAYS)).isoformat()
    try:
        from data_sources.b3.dividends.catalog import \
            connect as _b3_connect
        conn = _b3_connect(read_only=True)
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT ticker, label, isin_code, approved_on, "
                "       last_date_prior, payment_date, rate, related_to "
                "FROM cash_dividends "
                "WHERE (ticker LIKE '%34' OR ticker LIKE '%35' "
                "   OR ticker LIKE '%36')"
                "  AND ((payment_date IS NOT NULL AND payment_date >= ?)"
                "    OR (last_date_prior IS NOT NULL"
                "        AND last_date_prior >= ?))",
                (window, window)).fetchall()]
        finally:
            conn.close()
    except Exception:
        return []
    if not rows:
        return []
    from webui.services.proventos import _TYPES
    from webui.services.proventos import ProventosService

    groups: dict[tuple, list[dict]] = {}
    order: list[tuple] = []
    for r in rows:
        key = (r.get("ticker"), r.get("label"), r.get("approved_on"),
               r.get("last_date_prior"), r.get("payment_date"),
               r.get("related_to"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)
    out: list[dict[str, Any]] = []
    for key in order:
        grp = groups[key]
        tk = str(key[0] or "")
        keep = (ProventosService._pick_class_row(grp, tk)
                if len(grp) > 1 else grp[0])
        try:
            rate = float(keep.get("rate"))
        except (TypeError, ValueError):
            continue
        if not tk or rate is None:
            continue
        tipo = _TYPES.get((keep.get("label") or "").strip().upper(),
                          ("Dividendo", "div"))[0]
        ex = str(keep.get("last_date_prior") or "")[:10]
        pay = str(keep.get("payment_date") or "")[:10]
        # the DDM rows WIN on collision (the same 5-day/2% merge rule
        # the per-ticker events walk rides — no double counting)
        dup = False
        for d in ddm_bdrs:
            if str(d.get("ticker") or "").upper() != tk:
                continue
            d_ex = str(d.get("ex_date") or d.get("record_date") or "")[:10]
            d_pay = str(d.get("payment_date") or "")[:10]
            near = any(bool(a and b and abs((_date.fromisoformat(a)
                    - _date.fromisoformat(b)).days) <= 5)
                       for a, b in ((d_ex, ex), (d_pay, pay)) if a and b)
            try:
                dv = float(d.get("value"))
                close_rate = abs(dv - rate) <= max(0.0005, abs(dv) * 0.02)
            except (TypeError, ValueError):
                close_rate = False
            if near and (close_rate or d.get("value") is None):
                dup = True
                break
        if dup:
            continue
        out.append({
            "ticker": tk, "tipo": tipo, "value": rate,
            "record_date": str(keep.get("approved_on") or "")[:10],
            "ex_date": ex, "payment_date": pay,
            "source": "b3",
        })
    return out


def _plain_pct(v: float, decimals: int = 1) -> str:
    """41.49 → '41,5%' (unsigned, PT-BR comma).

    [v2.1.15] mistral F1 (the v2.1.14 review) — the replace was INVERTED
    ("," → "."), a no-op on a string that already carries a dot: every
    cell rendered "41.5%" in a PT-BR app, the exact opposite of the
    docstring (and of the acoes.py twin, which never regressed).
    """
    return f"{v:.{decimals}f}".replace(".", ",") + "%"


def _last_obs(agenda: list[dict[str, Any]]) -> str | None:
    """[v2.1.14] The agenda's freshest DDM record date — the freshness
    line's "obs" stamp.

    The DDM rows carry record_date (registro) — the observation the
    sync actually wrote; the B3-union rows ride a "source": "b3" tag
    and their approved_on dates are not DDM observations (the union
    window also stretches a year into the future — a payment date
    would lie as "last obs"). Fallback when no DDM row carries a
    date: the first UPCOMING payment date in the whole agenda.
    """
    recs = [str(d.get("record_date") or "")[:10]
            for d in agenda if d.get("source") != "b3"]
    recs = [r for r in recs if r]
    if recs:
        return max(recs)
    today = _dt.now().strftime("%Y-%m-%d")
    pays = sorted({str(d.get("payment_date") or "")[:10]
                   for d in agenda if d.get("payment_date")})
    for p in pays:
        if p >= today:
            return p
    return None


def _period_kpi(divs: list[dict[str, Any]],
                window_label: str) -> dict[str, Any] | None:
    """[v2.2.0] openai's v2.1.13.1 review — the PERIOD BADGE: the
    natives and the BDRs read DIFFERENT windows (the natives follow the
    agenda's current sync window, the BDRs a rolling 365-day read),
    but both KPI sets looked same-window — inviting a comparison the
    data does not make. The badge names the FIRST/LAST event dates the
    summary actually used, so the two reads stop pretending to be
    contemporaneous."""
    dates = sorted(
        str(d.get("payment_date") or d.get("ex_date") or "")[:10]
        for d in divs
        if (d.get("payment_date") or d.get("ex_date")))
    if not dates:
        return None
    return kpi(
        "Período da agenda",
        f"{_fmt_data(dates[0])} – {_fmt_data(dates[-1])}",
        f"Primeiro e último evento que ESTE resumo usa ({window_label}) "
        "— compare os períodos antes de comparar os números entre "
        "subabas (nativos e BDRs leem janelas diferentes).")


def _split(agenda: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    """(natives, bdrs) — the BDR predicate applied once."""
    natives = [d for d in agenda if not _is_bdr(d.get("ticker", ""))]
    bdrs = [d for d in agenda if _is_bdr(d.get("ticker", ""))]
    return natives, bdrs


def _distribution_chart(title: str, divs: list[dict[str, Any]],
                        description: str) -> dict[str, Any]:
    """The 8-bucket grouped bar (Dividendo vs JCP) — the static's chart."""
    b = _bucketize(divs)
    return chart_section(
        title,
        {
            "type": "bar",
            "data": {
                "labels": b["labels"],
                "datasets": [
                    {"label": "Dividendo", "data": b["dividendo"],
                     "backgroundColor": _C_DIV},
                    {"label": "JCP", "data": b["jcp"],
                     "backgroundColor": _C_JCP},
                ],
            },
            "options": {
                "interaction": {"mode": "index", "intersect": False},
                "scales": {
                    "x": {"title": {"display": True,
                                    "text": "Faixa de valor (R$)"}},
                    "y": {"title": {"display": True,
                                    "text": "Quantidade de proventos"},
                          "beginAtZero": True},
                },
                "tooltipUnit": " proventos",
            },
        },
        description=description,
    )


def _agenda_table(title: str, divs: list[dict[str, Any]],
                  description: str, note: str) -> dict[str, Any]:
    """The sortable agenda table (the static's, tooltip on the ticker)."""
    # [v1.28.6 fix 1] The user's color schemes on every row:
    #   Código — the ticker-ending pill (skills/_colors/vocab.py)
    #   Tipo   — the proventos pastel badge (skills/_colors/proventos.py)
    #   Valor  — the DPA range chip (skills/_colors/dpa.py)
    from skills._colors.vocab import ticker_suffix_color, ticker_suffix_label
    from skills._colors.proventos import provento_color
    from skills._colors.dpa import dpa_range_color

    def _tk_cell(tk: str) -> dict:
        c: dict[str, Any] = {"text": tk,
                             "pill": ticker_suffix_color(tk)}
        lab = ticker_suffix_label(tk)
        if _is_bdr(tk):
            c["tooltip"] = ("BDR — Brazilian Depositary Receipt "
                            "(empresa estrangeira negociada na B3).")
        elif lab:
            c["tooltip"] = lab
        return c

    def _tipo_cell(tipo: str) -> dict:
        key = "jcp" if (tipo or "").strip().upper() in ("JCP", "JRS",
                "JRS CAP PROPRIO") else "div"
        c = provento_color(key)
        return {"text": tipo or "—", "prov": c}

    def _valor_cell(value) -> dict | str:
        if value is None:
            return "—"
        try:
            c = dpa_range_color(float(value))
            return {"text": _brl(value), "dpa": c}
        except (TypeError, ValueError):
            return "—"

    rows: list[list[Any]] = []
    for d in divs:
        ticker = d.get("ticker", "") or ""
        rows.append([
            _tk_cell(ticker),
            _tipo_cell(d.get("tipo", "")),
            _valor_cell(d.get("value")),
            _fmt_data(d.get("record_date", "")) or "—",
            _fmt_data(d.get("ex_date", "")) or "—",
            _fmt_data(d.get("payment_date", "")) or "—",
        ])
    tbl = table_section(
        title,
        ["Código", "Tipo", "Valor (R$)", "Registro", "Ex", "Pagamento"],
        rows,
        description=description,
        note=note,
    )
    tbl["sortable"] = True
    return tbl


def _top_empresas_chart(title: str, empresas: list[dict[str, Any]],
                        metric: str, description: str) -> dict[str, Any]:
    """Top 10 empresas bar — B3 (peach) vs BDR (slate) datasets."""
    key = (lambda e: e.get("total_value") or 0.0) if metric == "value" \
        else (lambda e: e.get("events") or 0)
    top = sorted(empresas, key=key, reverse=True)[:10]
    labels = [e["ticker"] for e in top]
    b3 = [round(key(e), 6) if not e["is_bdr"] else None for e in top]
    bdr = [round(key(e), 6) if e["is_bdr"] else None for e in top]
    # [v2.1.12] mistral 3 — the y-axis says what it sums: POR AÇÃO
    # (the values are per-share rates summed across events, never cash).
    y_title = "Valor somado por ação (R$)" if metric == "value" \
        else "Nº de eventos"
    return chart_section(
        title,
        {
            "type": "bar",
            "data": {
                "labels": labels,
                "datasets": [
                    {"label": "B3", "data": b3,
                     "backgroundColor": _C_DIV},
                    {"label": "BDR", "data": bdr,
                     "backgroundColor": _C_BDR},
                ],
            },
            "options": {
                "interaction": {"mode": "index", "intersect": False},
                "scales": {
                    "y": {"title": {"display": True, "text": y_title},
                          "beginAtZero": True},
                },
                "tooltipUnit": " R$" if metric == "value" else " eventos",
            },
        },
        description=description,
    )


# ── service ─────────────────────────────────────────────────────────────────
class DividendosService:
    """Mercado page / Proventos family — 4 subtab payloads (FLAT, no ticker)."""

    # ── Visão Geral (B3 natives — the "main display") ──────────────────────
    def overview(self) -> dict[str, Any]:
        """O que a agenda B3 paga — os proventos das ações listadas.

        Landing subtab: the static's whole 1-tab content, scoped to the
        B3 natives (the BDRs have their own subtab) — the KPIs grow from
        4 to 6 (Empresas Pagadoras + Valor Mediano), the distribution
        keeps the 8 faixas, and the Dividendo/JCP doughnut is NEW.
        """
        agenda = _agenda()
        if agenda is None:
            return error_payload("", _ERR)
        natives, bdrs = _split(agenda)
        if not natives:
            return error_payload(
                "", "Sem proventos B3 na agenda atual — a janela pode "
                "estar vazia; sincronize a fonte ddm-dividends ou "
                "consulte a subaba BDRs.")
        summ = _summarize(natives)
        b = _bucketize(natives)

        # ── KPIs (6) ────────────────────────────────────────────────────────
        biggest = summ.get("biggest") or {}
        kpis: list[dict[str, Any]] = [
            kpi("Total de Proventos B3", _int(summ["total"]),
                f"Dividendo: {_int(summ['by_tipo']['Dividendo'])} | "
                f"JCP: {_int(summ['by_tipo']['JCP'])}. Os "
                f"{_int(len(bdrs))} proventos dos BDRs (tickers "
                "terminados em 34) estão na subaba BDRs."),
            kpi("Empresas Pagadoras", _int(summ["tickers"]),
                "Tickers B3 distintos com evento na agenda."),
            kpi("Soma de DPA (por evento)", _brl(summ["total_value"]),
                # [v2.1.14] openai P2 — the label says what it sums: DPA
                # per event summed across the agenda (per-share values,
                # never the cash paid — the tooltip's own warning).
                "SOMA dos dividendos por ação (DPA) de cada evento — "
                "empresas diferentes não se somam em caixa; é a leitura "
                "de escala da agenda, não o valor pago."),
        ]
        if biggest.get("ticker"):
            kpis.append(kpi(
                "Maior Provento", _brl(biggest["value"]),
                f"{biggest['ticker']} ({biggest['tipo']}) — pagamento em "
                f"{_fmt_data(biggest.get('payment_date', ''))}."))
        if summ["median_value"] is not None:
            kpis.append(kpi(
                "Valor Mediano", _brl(summ["median_value"]),
                "Metade dos eventos paga menos que isso — o centro que "
                "os outliers não puxam (média: "
                f"{_brl(summ['mean_value'])})."))
        if summ["next_payment_date"]:
            kpis.append(kpi(
                "Próximo Pagamento", _fmt_data(summ["next_payment_date"]),
                "A próxima data de pagamento da agenda B3."))
        # [v2.2.0] the period badge — see _period_kpi.
        _pb = _period_kpi(
            natives, "a janela da sincronização ddm-dividends")
        if _pb:
            kpis.append(_pb)

        # ── Sections ────────────────────────────────────────────────────────
        below_1 = sum(b["totals"][:5])
        sections: list[dict[str, Any]] = [
            _distribution_chart(
                "Distribuição por Faixa de Valor",
                natives,
                "A quantidade de proventos B3 por faixa de valor (R$), "
                "agrupada por tipo — Dividendo (pêssego) vs JCP (salmão). "
                "Faixas: <0,05 | 0,05-0,10 | 0,10-0,25 | 0,25-0,50 | "
                "0,50-1,00 | 1,00-2,00 | 2,00-5,00 | ≥5,00 — barras "
                "lado a lado (não empilhadas). Abaixo de R$ 1,00: "
                f"{_plain_pct(100.0 * below_1 / summ['total']) if summ['total'] else '-'} "
                "dos eventos."),
            chart_section(
                "Dividendo vs JCP",
                {
                    "type": "doughnut",
                    "data": {
                        "labels": ["Dividendo", "JCP"],
                        "datasets": [{
                            "label": "Proventos",
                            "data": [summ["by_tipo"]["Dividendo"],
                                     summ["by_tipo"]["JCP"]],
                            "backgroundColor": [_C_DIV, _C_JCP],
                        }],
                    },
                    "options": {
                        "cutout": "45%",
                        "plugins": {"legend": {"display": True,
                                               "position": "top"}},
                        "tooltipUnit": " eventos",
                    },
                },
                description=(
                    "A divisão dos eventos por tipo — o JCP (Juros sobre "
                    "Capital Próprio) tem crédito tributário de IR; o "
                    "dividendo é isento para a pessoa física."
                ),
            ),
            _agenda_table(
                "Agenda de Proventos B3",
                natives,
                f"Os {_int(len(natives))} proventos das ações B3 (sem "
                "BDRs). Clique no cabeçalho para ordenar (padrão: Valor "
                "DESC); datas em dd/mm/aaaa.",
                "A agenda é uma janela móvel: cada sincronização da "
                "fonte ddm-dividends traz o mês corrente. Os BDRs "
                "reciprocam na subaba BDRs; as agregações por empresa e "
                "por data estão em Por Empresa e Calendário.",
            ),
        ]

        # [v2.1.14] the freshness line (the mercado freshness round —
        # juros.py's own template): the source, the freshest DDM record
        # date + the last sync, above the KPIs. NOT monthly — the
        # agenda is a rolling window, no calendar cadence to check.
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        out = {"status": "ok", "kpis": kpis, "sections": sections}
        try:
            _fr = freshness_line([{"label": "DDM Dividendos",
                                   "sync": "ddm-dividends",
                                   "last_obs": _last_obs(agenda),
                                   "monthly": False}],
                                  get_freshness())
            if _fr:
                out["freshness"] = _fr
        except Exception:
            pass
        return out

    # ── BDRs ────────────────────────────────────────────────────────────────
    def bdrs(self) -> dict[str, Any]:
        """E os BDRs — os proventos dos recibos *34.

        The BDR twin of the Visão Geral: same KPI set, same distribution
        scale — the payout-per-receipt universe (R$ 1,70-6,32) that
        justified the split, visible in the right tail of the chart.
        """
        agenda = _agenda()
        if agenda is None:
            return error_payload("", _ERR)
        _natives, bdrs = _split(agenda)
        # [v2.1.14] THE BDRX SEED STATUS (roadmap): the BDR coverage
        # rides the BDRX constituents seed (sync_engine._bdrx_tickers —
        # an OFFLINE index.db read, the same list sync_all seeds from);
        # the page now SAYS which state it is in instead of reading as
        # a thin agenda with no why. try/except — a broken index db
        # must never break this page ("unavailable" is the honest
        # worst case).
        try:
            from data_sources.b3.dividends.sync_engine import _bdrx_tickers
            bdrx_tks = _bdrx_tickers()
        except Exception:
            bdrx_tks = []
        if not bdrs:
            msg = ("Sem BDRs na agenda atual — a janela (próximos 12 "
                   "meses) não tem eventos *34 gravados. Sincronize a "
                   "fonte dividends (B3) na página Sincronização — a "
                   "sincronização agora COBRE os constituintes do BDRX "
                   "(só os BDRs que você abriu na página da empresa "
                   "eram sincronizados antes).")
            if not bdrx_tks:
                # [v2.1.14] the seed itself is down — the next sync may
                # STILL miss the universe. Say so, or the re-sync will
                # read as broken when it was blind.
                msg += (" BDRX indisponível — sem os constituintes, a "
                        "cobertura BDR pode estar incompleta.")
            return error_payload("", msg)
        # The note the healthy paths carry: full-coverage seed or the
        # softer "already-synced only" when the index read is down.
        if bdrx_tks:
            bdrx_note = (f"Semente BDRX: {len(bdrx_tks)} tickers — a "
                         "agenda BDR cobre os constituintes do índice.")
        else:
            bdrx_note = ("BDRX indisponível neste momento — agenda BDR "
                         "limitada aos tickers já sincronizados.")
        summ = _summarize(bdrs)
        b = _bucketize(bdrs)

        # ── KPIs (6) ────────────────────────────────────────────────────────
        biggest = summ.get("biggest") or {}
        kpis: list[dict[str, Any]] = [
            kpi("Total de Proventos BDR", _int(summ["total"]),
                f"Dividendo: {_int(summ['by_tipo']['Dividendo'])} | "
                f"JCP: {_int(summ['by_tipo']['JCP'])}. BDRs = Brazilian "
                "Depositary Receipts — ações de empresas estrangeiras "
                "negociadas na B3 (tickers terminados em 34)."),
            kpi("Empresas Pagadoras (BDR)", _int(summ["tickers"]),
                "Recibos *34 distintos com evento na agenda — cada BDR "
                "é uma empresa estrangeira."),
            kpi("Soma de DPA (BDR)", _brl(summ["total_value"]),
                # [v2.1.14] openai P2 — the BDR twin of the Visão Geral's
                # relabel: per-receipt values summed per event, never
                # the cash paid.
                "SOMA dos dividendos por recibo de cada evento — "
                "pagamentos em R$ de empresas estrangeiras via B3; não é "
                "o caixa pago."),
        ]
        if biggest.get("ticker"):
            kpis.append(kpi(
                "Maior Provento (BDR)", _brl(biggest["value"]),
                f"{biggest['ticker']} ({biggest['tipo']}) — pagamento em "
                f"{_fmt_data(biggest.get('payment_date', ''))}."))
        if summ["median_value"] is not None:
            kpis.append(kpi(
                "Valor Mediano (BDR)", _brl(summ["median_value"]),
                "Metade dos eventos BDR paga menos que isso (média: "
                f"{_brl(summ['mean_value'])})."))
        if summ["next_payment_date"]:
            kpis.append(kpi(
                "Próximo Pagamento (BDR)",
                _fmt_data(summ["next_payment_date"]),
                "A próxima data de pagamento dos BDRs."))
        # [v2.2.0] the period badge — see _period_kpi (the BDR twin
        # names the rolling 365-day window the BDR agenda reads).
        _pb = _period_kpi(
            bdrs, "a janela móvel de 365 dias da agenda BDR")
        if _pb:
            kpis.append(_pb)

        # ── Sections ────────────────────────────────────────────────────────
        above_1 = sum(b["totals"][5:])
        sections: list[dict[str, Any]] = [
            _distribution_chart(
                "Distribuição por Faixa de Valor — BDRs",
                bdrs,
                "A mesma escala de 8 faixas, agora só com os BDRs — os "
                "pagamentos por recibo vivem num universo de valor "
                "próprio: a distribuição estica para a direita ("
                f"{_plain_pct(100.0 * above_1 / summ['total']) if summ['total'] else '-'} "
                "acima de R$ 1,00) enquanto a das ações B3 se concentra "
                "abaixo disso. É por isso que a Visão Geral os separa."),
            _agenda_table(
                "Agenda de Proventos — BDRs",
                bdrs,
                f"Os {_int(len(bdrs))} proventos dos BDRs; o ⓘ do código "
                "explica o recibo. Mesmo contrato da tabela B3: "
                "ordenável, padrão Valor DESC.",
                "BDRs pagam em R$ na B3, mas o valor por recibo reflete "
                "o dividendo da ação estrangeira — não comparável "
                "direto com o por ação das empresas brasileiras. "
                "[v2.1.10 → v2.1.11] A janela cobre os próximos 12 "
                "meses + os últimos 12 meses (a sincronização da fonte "
                "dividends agora cobre os constituintes do BDRX; a "
                "janela de leitura é a mesma da sincronização — 365 "
                "dias). " + bdrx_note,
            ),
        ]

        return {"status": "ok", "kpis": kpis, "sections": sections}

    # ── Por Empresa ─────────────────────────────────────────────────────────
    def empresas(self) -> dict[str, Any]:
        """Quem paga — a agenda agregada por empresa.

        The aggregation the flat table hid: per-ticker event count,
        summed/avg/max value, last payment — with the BDR class visible
        (the top of the value ranking is BDR-dominated; that's the
        insight the Top 10 chart shows in color).
        """
        agenda = _agenda()
        if agenda is None:
            return error_payload("", _ERR)
        empresas = _by_empresa(agenda)
        if not empresas:
            return error_payload("", _ERR)

        by_value = empresas                     # already total_value DESC
        by_events = sorted(empresas,
                           key=lambda e: -e["events"])
        n_events = sum(e["events"] for e in empresas)
        n_bdr_events = sum(e["events"] for e in empresas if e["is_bdr"])
        biggest_single = max(
            (e for e in empresas if e["max_event"]),
            key=lambda e: e["max_event"]["value"], default=None)

        # ── KPIs (5) ────────────────────────────────────────────────────────
        kpis: list[dict[str, Any]] = [
            kpi("Maior Pagadora", by_value[0]["ticker"],
                f"{_brl(by_value[0]['total_value'])} somados em "
                f"{by_value[0]['events']} "
                f"evento{'s' if by_value[0]['events'] != 1 else ''}."),
            kpi("Mais Eventos", by_events[0]["ticker"],
                f"{_int(by_events[0]['events'])} eventos na agenda — a "
                "atividade recorrente."),
        ]
        if biggest_single and biggest_single["max_event"]:
            me = biggest_single["max_event"]
            kpis.append(kpi(
                "Maior Provento Individual",
                _brl(me["value"]),
                f"{biggest_single['ticker']} ({me['tipo']}) — pagamento "
                f"em {_fmt_data(me.get('payment_date', ''))}."))
        kpis.append(kpi(
            "Média de Eventos",
            f"{(n_events / len(empresas)):.1f}".replace(".", ","),
            f"{_int(n_events)} eventos ÷ {_int(len(empresas))} "
            "pagadoras da agenda."))
        kpis.append(kpi(
            "Eventos BDR",
            _plain_pct(100.0 * n_bdr_events / n_events) if n_events else "-",
            f"{_int(n_bdr_events)} de {_int(n_events)} eventos vêm de "
            "BDRs — o detalhe está na subaba BDRs."))

        # ── Sections ────────────────────────────────────────────────────────
        sections: list[dict[str, Any]] = [
            _top_empresas_chart(
                "Top 10 Empresas — Valor Total",
                empresas, "value",
                "As 10 maiores pagadoras por VALOR SOMADO POR AÇÃO — "
                "cada barra na cor da sua classe (B3 pêssego, BDR "
                "cinza): o topo do ranking é dominado por BDRs, a "
                "leitura que a tabela única escondia."),
            _top_empresas_chart(
                "Top 10 Empresas — Nº de Eventos",
                empresas, "events",
                "As 10 empresas com mais eventos na agenda (quem paga "
                "várias vezes no mês), na mesma paleta B3/BDR."),
        ]

        # [v1.28.6 fix 1] ticker-ending pills on Empresa + DPA chips on
        # the value columns (the same schemes as the agenda table).
        from skills._colors.vocab import ticker_suffix_color, ticker_suffix_label
        from skills._colors.dpa import dpa_range_color

        def _dpa_cell(v) -> Any:
            if v is None:
                return "—"
            try:
                return {"text": _brl(v), "dpa": dpa_range_color(float(v))}
            except (TypeError, ValueError):
                return "—"

        rows: list[list[Any]] = []
        for e in empresas:
            me = e.get("max_event") or {}
            tcell: dict[str, Any] = {"text": e["ticker"],
                                     "pill": ticker_suffix_color(e["ticker"])}
            lab = ticker_suffix_label(e["ticker"])
            if e["is_bdr"]:
                tcell["tooltip"] = ("BDR — Brazilian Depositary Receipt "
                                    "(empresa estrangeira negociada na B3).")
            elif lab:
                tcell["tooltip"] = lab
            rows.append([
                tcell,
                "BDR" if e["is_bdr"] else "B3",
                _int(e["events"]),
                _dpa_cell(e["total_value"]),
                _dpa_cell(e["avg_value"]),
                _dpa_cell(me.get("value")),
                _fmt_data(e["last_payment"]) or "—",
            ])
        tbl = table_section(
            "Todas as Empresas",
            ["Empresa", "Classe", "Eventos", "Valor Total (R$/ação)",
             "Média (R$/ação)", "Máximo (R$/ação)", "Último Pagamento"],
            rows,
            description=(
                f"A agenda agregada por empresa: {_int(len(empresas))} "
                "pagadoras — eventos, valor total, média, máximo e o "
                "último pagamento (padrão: Valor Total DESC; o ⓘ da "
                "empresa explica a classe). Os valores são SOMAS DE "
                "VALORES POR AÇÃO (DPA somado entre eventos), não caixa."
            ),
            note=(
                "A coluna Tipo por evento (Dividendo/JCP) está na "
                "agenda completa — Visão Geral e BDRs."
            ),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        return {"status": "ok", "kpis": kpis, "sections": sections}

    # ── Calendário ──────────────────────────────────────────────────────────
    def calendario(self) -> dict[str, Any]:
        """Quando cai — os pagamentos por data.

        The time dimension: one row per payment date (pago vs a pagar
        against today), with the day's main payers. The agenda is a
        rolling window — each sync brings the current month.
        """
        agenda = _agenda()
        if agenda is None:
            return error_payload("", _ERR)
        days = _by_day(agenda)
        if not days:
            return error_payload(
                "", "Sem datas de pagamento na agenda — sincronize a "
                "fonte ddm-dividends.")

        today = _dt.now().strftime("%Y-%m-%d")
        upcoming = [d for d in days if d["date"] >= today]
        paid = [d for d in days if d["date"] < today]
        busiest = max(days, key=lambda d: d["events"])
        next_day = upcoming[0] if upcoming else days[-1]
        # [v2.1.14] openai P2 — with NO upcoming dates left in the
        # window, days[-1] is the LAST day with an event (a paid one):
        # the KPI used to show it under a "Próximo" label. The label
        # now says what it is ("Último Pagamento") and the tooltip
        # says why — the entirely-empty agenda keeps its own error
        # path above.
        next_label = "Próximo Pagamento"
        next_tip = (f"{_int(next_day['events'])} evento"
                    f"{'s' if next_day['events'] != 1 else ''} · "
                    f"{_brl(next_day['value'])} no dia.")
        if not upcoming:
            next_label = "Último Pagamento"
            next_tip += (" Sem pagamentos futuros na agenda — mostrando "
                         "o último dia com evento.")

        # ── KPIs (4) ────────────────────────────────────────────────────────
        kpis: list[dict[str, Any]] = [
            kpi(next_label, _fmt_data(next_day["date"]), next_tip),
            kpi("A Pagar",
                _int(sum(d["events"] for d in upcoming)),
                f"{_brl(sum(d['value'] for d in upcoming))} em "
                f"{_int(len(upcoming))} data"
                f"{'s' if len(upcoming) != 1 else ''} a partir de "
                f"{_fmt_data(today)}."),
            kpi("Já Pago",
                _int(sum(d["events"] for d in paid)),
                f"{_brl(sum(d['value'] for d in paid))} em "
                f"{_int(len(paid))} data"
                f"{'s' if len(paid) != 1 else ''} na janela."),
            kpi("Dia com Mais Pagamentos", _fmt_data(busiest["date"]),
                f"{_int(busiest['events'])} eventos · "
                f"{_brl(busiest['value'])} no dia."),
        ]

        # ── Sections ────────────────────────────────────────────────────────
        # ISO labels on purpose — renderValChart formats date axes
        # client-side (the fluxo daily-chart contract).
        labels = [d["date"] for d in days]
        ds_paid = [round(d["value"], 6) if d["date"] < today else None
                   for d in days]
        ds_topay = [round(d["value"], 6) if d["date"] >= today else None
                    for d in days]
        sections: list[dict[str, Any]] = [
            chart_section(
                "Pagamentos por Dia",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [
                            {"label": "Pago", "data": ds_paid,
                             "backgroundColor": _C_DIV},
                            {"label": "A pagar", "data": ds_topay,
                             "backgroundColor": _C_JCP},
                        ],
                    },
                    "options": {
                        "interaction": {"mode": "index",
                                        "intersect": False},
                        "scales": {
                            "y": {"title": {"display": True,
                                            # [v2.1.14] openai P2 — the
                                            # daily bars SUM per-share
                                            # amounts across securities
                                            # (DPA somado do dia), not
                                            # cash paid: the axis says
                                            # what it measures.
                                            "text": "Soma de DPA (R$/ação)"},
                                  "beginAtZero": True},
                        },
                        "tooltipUnit": " R$",
                    },
                },
                description=(
                    "O valor a pagar por data de pagamento — já pago "
                    "(pêssego) vs a pagar (salmão, a partir de hoje). A "
                    "agenda é uma janela móvel: cada sincronização da "
                    "fonte ddm-dividends traz o mês corrente."
                ),
            ),
        ]

        # [v1.28.6 fix 1] DPA chips on the value columns (same scheme as
        # the agenda table); [v2.1.11] the payers column joins the
        # schemes (the user's ask: "apply company name and DPA color
        # schemes to those") — each payer rides as {tk, val_br, dpa}
        # and the client paints the tkPill + the DPA chip (the same
        # pair the widgets/tables wear, one vocabulary).
        from skills._colors.dpa import dpa_range_color

        def _dpa_cell(v) -> Any:
            if v is None:
                return "—"
            try:
                return {"text": _brl(v), "dpa": dpa_range_color(float(v))}
            except (TypeError, ValueError):
                return "—"

        def _payers_cell(pairs: list[tuple[str, Any]]) -> Any:
            if not pairs:
                return "—"
            out = []
            for t, v in pairs:
                try:
                    fv = float(v)
                except (TypeError, ValueError):
                    continue
                out.append({"tk": str(t), "val_br": _brl(fv),
                            "dpa": dpa_range_color(fv)})
            return {"payers": out} if out else "—"

        rows: list[list[Any]] = []
        for d in reversed(days):                     # newest first
            payers_cell = _payers_cell(d["payers"])
            tip = " · ".join(f"{t}: {_brl(v)}" for t, v in d["payers"])
            rows.append([
                {"text": _fmt_data(d["date"]),
                 "tooltip": f"Maiores pagadores do dia: {tip}."},
                _int(d["events"]),
                _int(d["bdr_events"]),
                _dpa_cell(d["value"]),
                _dpa_cell(d["bdr_value"]),
                payers_cell,
            ])
        tbl = table_section(
            "Calendário de Pagamentos",
            ["Data", "Eventos", "BDRs", "Valor Total (R$/ação)",
             "Valor BDR (R$/ação)", "Principais Pagadores"],
            rows,
            description=(
                "Um dia por linha: eventos, quantos são BDRs, o valor "
                "total e os principais pagadores (o ⓘ da data carrega o "
                "top-3 do dia). Os valores são SOMAS DE VALORES POR AÇÃO "
                "(DPA somado entre eventos do dia), não caixa. Mais "
                "recentes primeiro; clique no cabeçalho para ordenar."
            ),
            note=(
                "A janela cobre o mês corrente da agenda — datas sem "
                "evento não aparecem (a soma dos dias é o total da "
                "janela, não do ano)."
            ),
        )
        tbl["sortable"] = True
        sections.append(tbl)

        return {"status": "ok", "kpis": kpis, "sections": sections}
