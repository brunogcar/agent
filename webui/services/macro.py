"""webui/services/macro.py — Macro page data service (BCB SGS + Focus).

[v1.11] The macro-economic view for the ``/webui/macro`` page — a
reorganized take on the static ``macro_dashboard.html`` reference (built by
skills/bcb/macro/modes/dashboard.py, 8 flat tabs). Per the v1.11 design the
LANDING subtab carries only what is general — the static dashboard's
"Indicadores Atuais" table + its 4 header KPIs — and every specific view
becomes its own lazy subtab, exactly like the company tabs since v1.8:

  overview       → "where does the economy stand?"   (4 KPIs + the
                    Indicadores Atuais table — 10 current series)
  juros          → "what do rates do?"               (Selic/CDI/Meta Copom
                    combined chart + TR + Selic acumulada + monthly tables)
  inflacao       → "what does inflation do?"         (IPCA vs IGP-M mensal +
                    acumulado 12m charts + tables)
  cambio         → "where is the BRL?"               (USD/BRL ptax diária +
                    média mensal + stats)
  atividade      → "how is the activity?"            (PIB nominal trimestral
                    + salário mínimo)
  retorno_real   → "what does money yield?"          (Fisher equation —
                    Selic vs IPCA acumulado 12m)
  focus          → "what does the market expect?"    (Focus mediana ± faixa
                    min/max para IPCA/Selic/Câmbio)
  curva          → "which rate path is priced in?"   (Curva de juros
                    esperada — Selic Focus por ano de referência)

Every method returns the v1.7 FLAT contract payload
(``{"status": "ok", "kpis"?, "sections"}``) and takes NO ticker — macro is
market-wide. The adapters registry dispatches these through the ticker-less
path (``takes_ticker=False`` — see webui/adapters/registry.py) and the
generic endpoint ``GET /api/webui/macro/sections/{key}`` serves them; all
subtabs render through the generic renderer (loadMacroSubtab → valKpisHtml
+ valSectionsHtml + mountValCharts in app.js).

Data layer = the SAME query engines the skill's static dashboard runs
(read-only; no SQL duplication in the WebUI):
  - ``data_sources.bcb.sgs.query_engine``  (sgs.db  — Selic/CDI/TR/Meta/
    IPCA/IGP-M/USD-BRL/PIB/salário)
  - ``data_sources.bcb.focus.query_engine`` (focus.db — Olinda expectations)

Data conventions (v1.8 fix1 / v1.9 / v1.10 lineage):
  - Every date the user READS (table cells) is dd/mm/yyyy via ``_fmt_date``;
    months read "jun/2026" via ``_br_month`` (sortable — _valSortKey parses
    that form). Chart labels ship ISO on purpose — renderValChart detects
    all-ISO x labels and formats ticks + tooltips client-side.
  - Every number is a PRE-FORMATTED PT-BR string (comma decimals) — the
    client only colorizes (negative red, % green/red — Fisher real rates
    get the sign coloring for free).
  - History charts carry ``price_range_selector`` — the Tudo/10A/…/1M bar
    filters client-side from chart_data itself (v1.7.2). The Curva chart
    (years on x) deliberately does NOT — it is forward-looking, not a
    historical range.

Improvements over the static dashboard (same reorganization spirit as
v1.8–v1.10 — the static gaps get fixed, not copied):
  - Juros: the static shipped 5 near-duplicate single-series charts; here
    Selic + CDI + Meta Copom share ONE % a.a. chart (they only differ by
    ~10 bps), leaving TR and Selic-acumulada as their own charts. Monthly
    tables show the ANNUALIZED month-end rate (the static showed raw daily
    % a.d. — "0,050788%" reads as noise).
  - Inflação: one chart per QUESTION (variação mensal, acumulado 12m) with
    IPCA + IGP-M together, not 4 charts per series.
  - Retorno Real: the real-rate line is joined to a monthly IPCA step (the
    static chart shipped only the final Fisher number as KPI + a Selic-only
    daily chart duplicated from Juros).
  - Degradation is source-scoped with PT-BR ``_error`` payloads naming the
    sync source (``sgs`` / ``focus``) exactly as the Sincronização page
    lists it — a missing DB reads as an actionable message, not a stack
    trace.
"""
from __future__ import annotations

import sys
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
from data_sources.bcb.sgs.query_engine import (
    last_value as _sgs_last,
    series as _sgs_series,
)
from data_sources.bcb.focus.query_engine import (
    expectations as _focus_expectations,
)

from webui.ports import fmt_brl, fmt_int

# ── series codes (mirror skills/bcb/macro/modes/dashboard.py) ───────────────
SELIC_DAILY = 11     # % a.d. (base 252)
CDI_DAILY = 12       # % a.d. (base 252)
TR_DAILY = 226       # %
META_COPOM = 432     # % a.a.
SELIC_ACUM = 4389    # % a.a. (acumulada no mês, base 252)
IPCA_MENSAL = 433    # % mensal
IGPM_MENSAL = 189    # % mensal
USD_BRL = 1          # R$ (ptax venda)
EUR_BRL = 21620      # R$ (venda) — [v2.1.3] the euro twin (SGS Cambio)
PIB_NOMINAL = 4380   # R$ milhões (trimestral — IBGE/BCB; unit fix, see catalog)
SALARIO_MIN = 1619   # R$ (mensal)

# ── windows (static dashboard v1.6 defaults — full synced history ~5y) ──────
# [v2.2.0.10] THE 20-YEAR WINDOWS (the user's ask: since the SGS
# ODATA fetcher's backfill [v2.2.0.5] the local DBs carry ~20 years,
# so the subtabs' row caps follow — 3650 → 7305 daily rows, 60 → 240
# monthly rows; the range bar's own 20A chip slices it client-side).
# [v2.2.0.11] THE TABLE CAPS FOLLOW (the user's report: "I don't see
# any difference in the data" — the charts carried the 20y but the
# monthly tables still capped at 24 rows, so the read looked
# unchanged): the tables show 60 monthly rows now (5 years — a
# scannable table; the chart's Tudo/20A chips own the deep window).
# _MONTHS_TABLE also feeds the atividade (PIB/salário) tables.
# [v2.2.2.3] openai 1 (the v2.2.0.11 review) — THE HONEST NAME: these
# are OBSERVATION CAPS, not calendar windows. 7305 daily rows ≈ 20
# years only for a 7-days-a-week series; the SGS's daily families are
# business-day series (≈29 calendar years at 7305 rows — a cap that
# NEVER binds, because the sync's own backfill fetches ~20y since
# 2006 and the local DB never carries more). The label the subtab
# shows (_window_note) derives its span from the SAMPLE's own
# first→last dates — the window named is the window SERVED; the
# deeper-DB question the review raised cannot bite while the sync's
# backfill window and this cap stay in that relation.
_DAYS = 7305          # daily-series OBSERVATION cap (≥ the sync's own ~20y backfill)
_MONTHS = 240         # monthly-series row cap (~20 years)
_MONTHS_TABLE = 60    # monthly table rows shown
_FX_TABLE = 60        # câmbio monthly-average table rows

# ── palette (same accents as the skill's static report) ─────────────────────
_C_SELIC = "#0d9488"   # teal    — Selic / juros
_C_CDI = "#3b82f6"     # blue    — CDI
_C_META = "#f59e0b"    # amber   — Meta Copom / inflação
_C_IPCA = "#f59e0b"    # amber   — IPCA
_C_IGPM = "#8b5cf6"    # violet  — IGP-M
_C_FX = "#3b82f6"      # blue    — câmbio
_C_MAX = "#ef4444"     # red     — máximo
_C_MIN = "#22c55e"     # green   — mínimo
_C_TR = "#94a3b8"      # slate   — TR
_C_PIB = "#0d9488"     # teal    — atividade
_C_SAL = "#3b82f6"     # blue    — salário
_C_REAL = "#0d9488"    # teal    — retorno real

# [v2.0.13] The TR's own ladder (the user's ask: apply the TR color
# scheme "here and other places with TR") — the poupança family's
# monotonic-UP reading (TR is the poupança formula's own base).
from skills._colors.tr import tr_range_color as _tr_color
# [v2.0.14] THE MACRO PAGE'S OWN CHIPS (the user's ask: "most of the
# KPIs on that page and subtabs didnt get the color scheme applied
# that we created"): the same ladders the Painel cards + the Mercado
# pages wear — the juros stance ladder for every rate LEVEL (% a.a.),
# the inflation monthly/accumulated ladders for IPCA/IGP-M — now chip
# the macro page's own KPI cards (the overview, juros, inflação,
# retorno real, focus and curva subtabs). Câmbio/atividade stay plain
# (no family ladder reads an FX level, a PIB level or a salário).
from skills._colors.inflation import (
    inflation_mes_range_color as _imes_color,
    inflation_acum_range_color as _iacum_color,
)
from skills._colors.juros import juros_range_color as _juros_color
from skills._colors.juros import juros_daily_range_color \
    as _juros_daily_color

# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round; the aliases keep
# every call site below unchanged):
from webui.services._fmt import (
    br_month as _br_month,
    brl2 as _brl2,
    brl4 as _brl4,
    fmt_date as _fmt_date,
    pct as _pct,
)


def _tri_br(v_milhoes: Any) -> str:
    """PIB em R$ milhões → compacto ('R$ 1,17 tri')."""
    if v_milhoes is None:
        return "-"
    return fmt_brl(float(v_milhoes) * 1_000_000.0, suffix=True)


def _chip(color: dict | None) -> dict | None:
    """[v2.0.14] A ladder {bg,color,range} read → the KPI chip payload
    (the home.py _macro_chip twin — one contract on every surface)."""
    return ({"bg": color["bg"], "color": color["color"],
             "range": color["range"]}
            if color and color.get("bg") else None)


def _kpi_chip(label: str, value: Any, tooltip: str,
              color: dict | None) -> dict[str, Any]:
    """[v2.0.14] kpi() + the chip when the ladder reads the value.

    The macro-family twin of home.py's _card: the chip paints the
    LEVEL story (which regime the number sits in); None-valued reads
    stay plain (no ladder reads a missing number)."""
    card = kpi(label, value, tooltip)
    c = _chip(color)
    if c and value is not None:
        card["chip"] = c
    return card


def _tr_cell(v: Any) -> Any:
    """[v2.0.13] The TR table cell: 4-decimal text + the TR ladder chip
    (the {text, chip} generic chip-cell contract — the Painel card and
    the Juros tab read the same ladder)."""
    c = _tr_color(v if isinstance(v, (int, float)) else None)
    chip = ({"bg": c["bg"], "color": c["color"], "range": c["range"]}
            if c.get("bg") else None)
    out: dict[str, Any] = {"text": _pct(v, 4)}
    if chip:
        out["chip"] = chip
    return out


def _annualize(daily_pct: float | None) -> float | None:
    """% a.d. → % a.a. (base 252, COMPOUNDED).

    [v2.0.8] The old daily_pct * 252 was a simple nominal annualization —
    the BCB's base-252 methodology compounds the daily factor: a daily
    0.05% reads 12.60% simple but ~13.42% effective. Same fix as the
    skill helper (skills/bcb/macro/helpers.py), and now consistent with
    portfolio_perf.py's compounded daily CDI (the external review's P1
    finding)."""
    if daily_pct is None:
        return None
    return ((1.0 + daily_pct / 100.0) ** 252 - 1.0) * 100.0


def _observations(code: int, rows: int) -> list[dict[str, Any]]:
    """Query a series' observations; [] on any failure (degrades per-series)."""
    res = _sgs_series(code=code, days=rows)
    if res.get("status") != "ok":
        return []
    return res.get("observations", [])


def _last(code: int) -> dict[str, Any]:
    """last_value() dict (status/value/ref_date/unit) — never raises."""
    try:
        return _sgs_last(code=code)
    except Exception:
        return {"status": "error"}


def _err_note(label: str, error: str) -> dict[str, Any]:
    """Per-series degradation: an empty table whose note carries the error.

    The FLAT contract has no text section; an empty sortable table with the
    error in ``note`` renders inline exactly where the series would be.
    """
    return table_section(
        label, ["Data", "Valor"], [],
        description=f"Erro ao consultar: {error}",
    )


def _sgs_unavailable(res: dict[str, Any]) -> bool:
    return res.get("status") in ("not_synced", "error")


def _sgs_error_payload() -> dict[str, Any]:
    return error_payload(
        "", "Dados macroeconômicos indisponíveis — sincronize a fonte "
           "sgs (BCB — Sistema Gerenciador de Séries Temporais) na "
           "página Sincronização.")


def _focus_error_payload() -> dict[str, Any]:
    return error_payload(
        "", "Expectativas do mercado indisponíveis — sincronize a fonte "
           "focus (BCB Focus — Olinda OData) na página Sincronização.")


def _macro_freshness(parts: list[dict[str, Any]]) -> str | None:
    """[v2.1.13.1] mistral F4 + openai P2 — THE MACRO FRESHNESS LINE.

    The client branch has waited since v2.0.10 (``renderMacroSubtab``
    renders ``data.freshness``; the comment there even says "the
    per-slug payloads carry it since this round") but no macro payload
    ever shipped the field — a stale sgs.db presented itself as current
    data with no "última observação / último sync" cue. Every subtab
    now wires the same freshness_line() the Painel wears, built from
    the ref dates each payload already has in hand. A failure answers
    None (the line is a disclosure, never a blocker)."""
    try:
        from webui.services.freshness import freshness_line
        from skills._freshness import get_freshness
        return freshness_line(parts, get_freshness())
    except Exception:
        return None


def _window_note(observations: list[dict[str, Any]] | None) -> str:
    """[v2.2.0.11] THE WINDOW-DEPTH READ — "Janela SGS: dez/2006 →
    nov/2026 (≈20 anos)".

    The user's report ("I resynced and still don't see any difference
    in the data or charts") needed ONE honest read: the subtab now
    says exactly which window the DB carries, so a backfill that
    landed (or didn't) is visible at a glance. Reads the series' own
    first/last ref dates; an empty series answers the ask-to-sync
    hint (never raises — a disclosure, not a blocker).
    [v2.2.2.3] openai 1 (the v2.2.0.11 review) — THE LABEL'S OWN
    HONESTY CONTRACT: the span is computed from the SERVED SAMPLE's
    first→last dates (the exact rows the subtab's tables/charts show),
    so the window named is the window served — never a rounded claim
    about the DB at large (the "≈20 anos" is this arithmetic, not a
    constant)."""
    try:
        if not observations:
            return ("Janela SGS: — (sincronize a fonte sgs para o "
                    "backfill de ~20 anos)")
        dates = [str(o.get("ref_date") or "")[:10] for o in observations
                 if o.get("ref_date")]
        if not dates:
            return "Janela SGS: —"
        first, last = dates[0], dates[-1]
        span = ""
        try:
            from datetime import date as _date
            d0 = _date.fromisoformat(first)
            d1 = _date.fromisoformat(last)
            years = (d1 - d0).days / 365.25
            if years >= 1.5:
                span = f" (≈{years:.0f} anos)"
        except ValueError:
            pass
        return (f"Janela SGS: {_br_month(first[:7])} → "
                f"{_br_month(last[:7])}{span}")
    except Exception:
        return ""


# ── chart helpers ────────────────────────────────────────────────────────────
def _line_ds(label: str, data: list[Any], color: str, *,
             dash: bool = False, width: int = 2,
             point_radius: int = 0, stepped: bool = False,
             span_gaps: bool = False) -> dict[str, Any]:
    """One line dataset (server styling is honored by renderValChart).

    [v2.1.13.1] deepseek P1 + mistral F7 — ``stepped`` (policy-rate
    steps) and ``span_gaps`` (bridge isolated/forward-filled points)
    ride the dataset itself; renderValChart copies every dataset key
    through to Chart.js, so no contract change is needed."""
    ds: dict[str, Any] = {
        "label": label, "data": data,
        "borderColor": color, "backgroundColor": color,
        "borderWidth": width, "pointRadius": point_radius,
        "pointHoverRadius": 4, "tension": 0.25, "fill": False,
    }
    if stepped:
        ds["stepped"] = True
        ds["tension"] = 0.0
    if span_gaps:
        ds["spanGaps"] = True
    if dash:
        ds["borderDash"] = [4, 4]
        ds["borderWidth"] = 1
    return ds


def _history_chart(title: str, datasets: list[dict[str, Any]],
                   labels: list[str], y_title: str = "",
                   description: str = "") -> dict[str, Any]:
    """Line chart over ISO date labels + the client-side range bar."""
    options: dict[str, Any] = {}
    if y_title:
        options = {"scales": {"y": {"title": {"display": True,
                                              "text": y_title}}}}
    cd: dict[str, Any] = {
        "type": "line",
        "data": {"labels": labels, "datasets": datasets},
    }
    if options:
        cd["options"] = options
    sec = chart_section(title, cd, description=description)
    sec["price_range_selector"] = True   # v1.7.2 client-side range bar
    return sec


def _month_end_series(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Daily obs → last value per YYYY-MM (skill helpers.group_by_month)."""
    by_month: dict[str, float] = {}
    for o in observations:
        ref = o.get("ref_date", "")
        if len(ref) >= 7 and o.get("value") is not None:
            by_month[ref[:7]] = o["value"]   # last wins (obs are ASC)
    return [{"ref_date": k, "value": v} for k, v in sorted(by_month.items())]


def _months_apart(a: str, b: str) -> int | None:
    """Calendar months between two YYYY-MM keys (1 = adjacent); None on
    malformed keys (callers treat that as a gap)."""
    try:
        ya, ma = int(a[:4]), int(a[5:7])
        yb, mb = int(b[:4]), int(b[5:7])
        return (yb * 12 + mb) - (ya * 12 + ma)
    except (ValueError, TypeError, IndexError):
        return None


def _rolling_12m(monthly: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Monthly obs → same-length list with rolling 12-month COMPOUNDED
    acumulado (first 11 rows are None).

    [v2.0.8] Two fixes from the external review round: (a) the plain SUM
    became the product of the monthly factors minus 1 (the BCB's VA12
    semantics — twelve months of 0.5% read 6.17% compounded, not the
    6.00% the sum used to give); (b) the window must be 12 CONSECUTIVE
    calendar months — a missing month makes the row's acumulado None
    (no silent bridging of gaps)."""
    out = []
    for i, row in enumerate(monthly):
        window = monthly[max(0, i - 11): i + 1]
        acum = None
        if (len(window) == 12
                and all(w.get("value") is not None for w in window)
                and all(_months_apart(window[j].get("ref_date", ""),
                                      window[j + 1].get("ref_date", "")) == 1
                        for j in range(11))):
            prod = 1.0
            for w in window:
                prod *= 1.0 + float(w["value"]) / 100.0
            acum = (prod - 1.0) * 100.0
        out.append({"ref_date": row.get("ref_date", ""),
                    "value": row.get("value"),
                    "acum_12m": acum})
    return out


def _monthly_avg(daily: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Daily obs → per-YYYY-MM average (skill modes/fx semantics)."""
    buckets: dict[str, list[float]] = {}
    for o in daily:
        ref = o.get("ref_date", "")
        v = o.get("value")
        if len(ref) >= 7 and v is not None:
            buckets.setdefault(ref[:7], []).append(v)
    return [{"ref_date": f"{k}-01", "value": sum(v) / len(v)}
            for k, v in sorted(buckets.items())]


def _dedupe_focus(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dedup by (data, data_referencia) keeping the most respondents
    (skill modes/expectations v1.7 logic — multiple survey rounds on the
    same day otherwise duplicate chart points and table rows)."""
    seen: dict[tuple, dict[str, Any]] = {}
    for o in observations:
        key = (o.get("data", ""), o.get("data_referencia", ""))
        cur = seen.get(key)
        if cur is None or (o.get("numero_respondentes") or 0) > \
                (cur.get("numero_respondentes") or 0):
            seen[key] = o
    return list(seen.values())


class MacroService:
    """Macro page data service — 8 subtab payloads (FLAT contract, no ticker)."""

    # ── [v2.1.14] combined snapshot (Visão Geral) ──────────────────────────
    def _snapshot_charts(self, months: int = 36) -> list[dict[str, Any]]:
        """The Visão Geral small-multiples: juros · inflação · câmbio.

        One chart per FAMILY, each with its own axis and unit — the
        roadmap's "never one axis mixing rates, inflation and currency".
        Monthly granularity (month-end rates / monthly-average FX), last
        ``months`` calendar months; empty data answers an empty list
        (the landing tab's table is the reference read, charts are the
        bonus — a family with no series simply doesn't chart)."""
        out: list[dict[str, Any]] = []
        # Window: ~3.2 years of calendar months → last-``months`` rows.
        _days = (months + 8) * 31

        # 1) Juros — Selic/CDI month-end annualized + Meta stepped.
        s = _sgs_series(code=SELIC_DAILY, days=_days)
        if s.get("status") == "ok" and s.get("observations"):
            s_m = _month_end_series(s["observations"])[-months:]
            labels = [o["ref_date"] for o in s_m]
            c_m = _month_end_series(
                _sgs_series(code=CDI_DAILY, days=_days)
                .get("observations", []))
            c_map = {o["ref_date"]: o.get("value") for o in c_m}
            meta_m = _sgs_series(code=META_COPOM, days=_days) \
                .get("observations", [])
            m_map = {o["ref_date"]: o.get("value") for o in meta_m}
            m_series: list[Any] = []
            _last_m: float | None = None
            for d in labels:
                v = m_map.get(d)
                if v is not None:
                    _last_m = float(v)
                m_series.append(_last_m)
            out.append(_history_chart(
                "Juros básicos — Selic vs CDI vs Meta (% a.a.)",
                [
                    _line_ds("Selic",
                             [_annualize(o.get("value")) for o in s_m],
                             _C_SELIC, span_gaps=True),
                    _line_ds("CDI",
                             [_annualize(c_map.get(d)) for d in labels],
                             _C_CDI, span_gaps=True),
                    _line_ds("Meta Copom", m_series, _C_META,
                             width=1, stepped=True, span_gaps=True),
                ],
                labels, y_title="% a.a.",
                description="Fim de mês anualizado (base 252); a Meta "
                            "Copom carrega o degrau vigente entre "
                            "reuniões.",
            ))

        # 2) Inflação — IPCA/IGP-M rolling 12m.
        i = _sgs_series(code=IPCA_MENSAL, days=_days)
        if i.get("status") == "ok" and i.get("observations"):
            i_enr = _rolling_12m(i["observations"])[-months:]
            g = _sgs_series(code=IGPM_MENSAL, days=_days)
            g_enr = _rolling_12m(g.get("observations", [])) \
                if g.get("status") == "ok" else []
            # [v2.1.15] mistral F4 (the v2.1.14 review) — THE DATE
            # UNION, not the IPCA label set: the old join took IPCA's
            # own months and dropped an IGP-M-only month (it publishes
            # ~a week earlier) silently; the union keeps both series'
            # own months with a gap on the missing side — the same
            # method inflacao()'s 12m chart wears.
            i12_map = {r["ref_date"]: r.get("acum_12m") for r in i_enr}
            g_map = {r["ref_date"]: r.get("acum_12m") for r in g_enr}
            labels = sorted(set(i12_map) | set(g_map))
            out.append(_history_chart(
                "Inflação — acumulado 12 meses (%)",
                [
                    _line_ds("IPCA 12m",
                             [i12_map.get(d) for d in labels],
                             _C_IPCA, span_gaps=True),
                    _line_ds("IGP-M 12m",
                             [g_map.get(d) for d in labels],
                             _C_IGPM, span_gaps=True),
                ],
                labels, y_title="%",
                description="Janela móvel composta de 12 meses — a "
                            "leitura que o BCB acompanha para a meta "
                            "(união dos meses: um mês que só um índice "
                            "publicou entra com lacuna na outra linha).",
            ))

        # 3) Câmbio — USD/BRL monthly average.
        f = _sgs_series(code=USD_BRL, days=_days)
        if f.get("status") == "ok" and f.get("observations"):
            f_m = _monthly_avg(f["observations"])[-months:]
            out.append(_history_chart(
                "Câmbio — USD/BRL (média mensal, R$)",
                [_line_ds("USD/BRL", [o.get("value") for o in f_m],
                          _C_FX, span_gaps=True)],
                [o["ref_date"] for o in f_m], y_title="R$",
                description="Média diária da ptax por mês.",
            ))
        return out

    # ── Visão Geral ─────────────────────────────────────────────────────────
    def overview(self) -> dict[str, Any]:
        """Onde a economia está — KPIs + a tabela Indicadores Atuais.

        Landing subtab: only what is GENERAL (the static dashboard's Resumo
        tab). Every specific view lives in its own subtab — the note under
        the table points there.
        """
        selic = _last(SELIC_DAILY)
        cdi = _last(CDI_DAILY)
        meta = _last(META_COPOM)
        ipca = _last(IPCA_MENSAL)
        fx = _last(USD_BRL)

        # Rolling 12m acumulado for the IPCA/IGP-M rows.
        ipca_m = _observations(IPCA_MENSAL, _MONTHS)
        igpm_m = _observations(IGPM_MENSAL, _MONTHS)
        ipca_12m = _rolling_12m(ipca_m)[-1].get("acum_12m") if ipca_m else None
        igpm_12m = _rolling_12m(igpm_m)[-1].get("acum_12m") if igpm_m else None

        if _sgs_unavailable(selic) and _sgs_unavailable(ipca):
            return _sgs_error_payload()

        # [v2.0.14] The chips ride the SAME ladders the Painel cards
        # wear (the user's ask: the macro page's KPIs never got the
        # schemes) — Selic/CDI anualizadas + the IPCA (mês) wear the
        # juros/inflation level reads. USD/BRL stays plain (no family
        # ladder reads an FX level).
        kpis: list[dict[str, Any]] = [
            _kpi_chip("Selic (anualizada)", _pct(_annualize(selic.get("value"))),
                "Taxa Selic diária anualizada (base 252). "
                f"Ref: {_fmt_date(selic.get('ref_date'))}.",
                _juros_color(_annualize(selic.get("value")))),
            # [v2.2.0.10] THE DAILY CDI (the user's ask: "make CDI
            # daily if data is available — CDI anualizado = Selic
            # anualizada"; the SGS série 12 carries the daily rate, so
            # the KPI reads THE DAILY VALUE with the daily ladder's own
            # chip — never the annualized twin again), the annualized
            # read riding the tooltip.
            _kpi_chip("CDI (diária)", _pct(cdi.get("value"), 4),
                "CDI diário (base 252) — taxa das operações "
                "interbancárias DI. Anualizada: "
                f"{_pct(_annualize(cdi.get('value')))}. "
                f"Ref: {_fmt_date(cdi.get('ref_date'))}.",
                _juros_daily_color(cdi.get("value"))),
            _kpi_chip("IPCA (mês)", _pct(ipca.get("value")),
                "Variação mensal do IPCA. "
                f"Acumulado 12m: {_pct(ipca_12m)}. "
                f"Ref: {_fmt_date(ipca.get('ref_date'))}.",
                _imes_color(ipca.get("value"))),
        ]

        # [v2.1.15] THE FX KPI READS LIVE FIRST (the user's ask: "USD/
        # BRL (ptax) real time like the other KPIs") — the same
        # live-first treatment the Painel's KPI row wears: Yahoo's
        # USDBRL=X answers, the SGS ptax degrades honestly.
        _fx_live = None
        try:
            from data_sources.quotes.live import quotes as _liveq
            _fxr = _liveq(["usd_brl"])
            if not _fxr.get("missing"):
                _fx_live = (_fxr.get("quotes") or [{}])[0]
        except Exception:
            _fx_live = None
        if _fx_live and _fx_live.get("value") is not None:
            kpis.append(kpi(
                "USD/BRL", _brl4(_fx_live.get("value")),
                f"Dólar comercial ao vivo ({_fx_live.get('source')})"
                + (f" — atualizado {_fx_live.get('as_of')}."
                   if _fx_live.get("as_of") else "")))
        else:
            kpis.append(kpi(
                "USD/BRL (ptax)", _brl4(fx.get("value")),
                "Dólar venda — taxa ptax. "
                f"Ref: {_fmt_date(fx.get('ref_date'))}."))

        # [v2.0.14] The Indicadores Atuais table rides the same chips
        # where a family ladder reads the row: the rate levels (% a.a.)
        # wear the juros stance ladder, the monthly/12m inflation reads
        # wear the inflation ladders, the TR keeps its own. A {text,
        # chip} cell (the generic chip-cell contract — the TR row's own
        # shape) paints it.
        # [v2.1.13.1] deepseek P2 — THE UNIDADE COLUMN + THE DAILY-ROW
        # FOLD: the old table mixed four units in one "Valor" column
        # ("0,05%" three rows above "13,42%") and repeated each rate
        # twice (anualizada + diária). Every row now carries its own
        # unit, and the daily read folds into the annualized row's
        # tooltip (the number the user READS names its kind, and the
        # duplicate rows stop padding the table).
        def _chip_cell(text: str, color: dict | None) -> Any:
            c = _chip(color)
            return {"text": text, "chip": c} if c else text

        def _jcell(v: Any) -> Any:
            """A % a.a. level read → the juros ladder cell."""
            return _chip_cell(_pct(v), _juros_color(v))

        def _jtip_cell(v: Any, tip: str) -> Any:
            """[v2.1.14] THE FLAT CHIP+TOOLTIP CELL (the user's bug:
            "Selic (anualizada) [object Object] ⓘ"). The v2.1.13.1
            unit-column fold composed _tip_cell(_jcell(...)) — a
            {text, chip} dict NESTED inside a {text, tooltip} cell —
            and the generic renderer String()'s the inner dict
            ("[object Object]", one level of unwrapping only). The
            flat {text, chip, tooltip} shape renders chip + tooltip
            in ONE cell (the chip branch carries the tooltip too
            since this round)."""
            inner = _jcell(v)
            if isinstance(inner, dict):
                cell = {"text": inner.get("text"),
                        "tooltip": tip}
                if inner.get("chip"):
                    cell["chip"] = inner["chip"]
                return cell
            return {"text": inner, "tooltip": tip}

        def _tip_cell(v: Any, tip: str) -> Any:
            """A {text, tooltip} cell — the value keeps its unit note."""
            return {"text": v, "tooltip": tip} if v != "-" else v

        def _dtip_cell(v: Any) -> Any:
            """[v2.2.0.10] THE DAILY CDI ROW — the flat chip+tooltip
            cell at the DAILY scale: the text the 4-decimal daily read
            ("0,0503%"), the chip the daily ladder's own band (same
            hues/verdicts as the annual ladder, edges ÷252 — a daily
            read can never wear the annual chip's % a.a. label), the
            tooltip carrying the annualized twin (the fold the Selic
            row runs in the opposite direction)."""
            if v is None:
                return "-"
            inner = _chip_cell(_pct(v, 4), _juros_daily_color(v))
            tip = (f"Anualizada: {_pct(_annualize(v))} a.a. "
                   "(base 252)")
            if isinstance(inner, dict):
                cell = {"text": inner.get("text"), "tooltip": tip}
                if inner.get("chip"):
                    cell["chip"] = inner["chip"]
                return cell
            return {"text": inner, "tooltip": tip}

        _s_daily = _pct(selic.get("value"), 6) \
            if selic.get("value") is not None else "-"
        # [v2.2.0.10] the _c_daily local retired with the CDI row's
        # own daily fold (the row reads the daily value in the cell;
        # the annualized rides its tooltip).

        rows: list[list[Any]] = []
        for label, res, fmt, unit in [
            ("Selic (anualizada)", selic,
             lambda v: _jtip_cell(
                 _annualize(v),
                 f"Diária: {_s_daily} % a.d. (base 252)"),
             "% a.a."),
            # [v2.2.0.10] the row's own DAILY twin — the CDI line IS
            # the daily read now (its chip the daily ladder's own, never
            # the annual chip), the annualized riding the tooltip.
            ("CDI (diária)", cdi,
             lambda v: _dtip_cell(v),
             "% a.d."),
            ("Meta Selic (Copom)", meta, _jcell, "% a.a."),
            ("IPCA (mês)", ipca,
             lambda v: _chip_cell(_pct(v), _imes_color(v)), "% a.m."),
            # Synthetic rows for the computed acumulado 12m values —
            # "status": "ok" is REQUIRED (the loop's ok-check is what
            # decides value vs "-"; the None check below still degrades
            # when the rolling window has no data).
            ("IPCA (acumulado 12m)", {"status": "ok",
                                      "value": ipca_12m,
                                      "ref_date": ipca.get("ref_date")},
             lambda v: _chip_cell(_pct(v), _iacum_color(v)), "% 12m"),
            ("IGP-M (mês)", _last(IGPM_MENSAL),
             lambda v: _chip_cell(_pct(v), _imes_color(v)), "% a.m."),
            ("IGP-M (acumulado 12m)", {"status": "ok",
                                       "value": igpm_12m,
                                       "ref_date": _last(IGPM_MENSAL).get("ref_date")},
             lambda v: _chip_cell(_pct(v), _iacum_color(v)), "% 12m"),
            ("USD/BRL (ptax)", fx, _brl4, "R$"),
            # [v2.0.13] The TR cell carries the TR's own ladder chip (the
            # user's ask — apply the TR scheme everywhere the TR shows):
            # a {text, chip} cell (the generic chip-cell contract), the
            # range riding the chip's own "Faixa" tooltip.
            ("TR (Taxa Referencial)", _last(TR_DAILY), _tr_cell, "%"),
            ("Salário mínimo", _last(SALARIO_MIN), _brl2, "R$/mês"),
        ]:
            if res.get("status") == "ok" and res.get("value") is not None:
                rows.append([label, fmt(res["value"]), unit,
                             _fmt_date(res.get("ref_date"))])
            else:
                rows.append([label, "-", unit, "-"])

        sections = [
            table_section(
                "Indicadores Atuais",
                ["Indicador", "Valor", "Unidade", "Data Ref."],
                rows,
                description="Última observação de cada série — BCB SGS "
                            "(a Selic lê anualizada com a diária no "
                            "tooltip; o CDI lê a diária com a "
                            "anualizada no tooltip).",
                note=("Detalhes e histórico por indicador nas abas: "
                      "Juros, Inflação, Câmbio, Atividade, Retorno Real, "
                      "Focus e Curva de Juros."),
            ),
        ]

        # [v2.1.14] openai #3 (v2.1.13 round) — THE COMBINED SNAPSHOT:
        # the landing tab was a TABLE (the reference read) with no visual
        # at all. Three small-multiples charts under the KPI row — one
        # per family, EACH with its own axis (a policy rate, an
        # inflation accumulation and an FX level never share one axis —
        # "rebased to one index" would fabricate comparability between
        # incommensurable units). Consecutive chart sections auto-grid
        # (valSectionsHtml's .fin-charts-grid); 36 months is the
        # snapshot window (the subtabs own the deep history).
        try:
            _SNAP = 36
            _snap_secs = self._snapshot_charts(_SNAP)
            sections.extend(_snap_secs)
        except Exception:
            # The table is the reference read — a chart failure never
            # degrades the landing tab.
            pass
        # [v2.1.13.1] mistral F4 — the freshness line the client branch
        # has rendered since v2.0.10 (see _macro_freshness).
        parts = [{"label": "BCB SGS", "sync": "sgs",
                  "last_obs": str(selic.get("ref_date") or ""),
                  "monthly": False},
                 {"label": "IPCA", "sync": "sgs",
                  "last_obs": str(ipca.get("ref_date") or ""),
                  "monthly": True},
                 {"label": "IGP-M", "sync": "sgs",
                  "last_obs": str(_last(IGPM_MENSAL).get("ref_date")
                                  or ""),
                  "monthly": True}]
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": _macro_freshness(parts)}

    # ── Juros ───────────────────────────────────────────────────────────────
    def juros(self) -> dict[str, Any]:
        """O que fazem as taxas — Selic/CDI/Meta juntas + TR + acumulada.

        The static dashboard shipped 5 near-duplicate single-series charts;
        Selic, CDI and Meta Copom differ by ~10 bps, so they share ONE
        % a.a. chart. Monthly tables show the ANNUALIZED month-end rate
        (raw daily "% a.d." reads as noise).
        """
        selic = _sgs_series(code=SELIC_DAILY, days=_DAYS)
        if _sgs_unavailable(selic):
            return _sgs_error_payload()

        cdi = _sgs_series(code=CDI_DAILY, days=_DAYS)
        meta = _sgs_series(code=META_COPOM, days=_DAYS)
        tr = _sgs_series(code=TR_DAILY, days=_DAYS)
        acum = _sgs_series(code=SELIC_ACUM, days=_DAYS)

        s_obs = selic.get("observations", [])

        # KPIs — latest values (annualized where % a.d.).
        s_last, c_last = s_obs[-1] if s_obs else {}, \
            (cdi.get("observations") or [{}])[-1]
        m_last = (meta.get("observations") or [{}])[-1]
        t_last = (tr.get("observations") or [{}])[-1]
        a_last = (acum.get("observations") or [{}])[-1]
        # [v2.0.13] the TR kpi carries the TR ladder chip (the user's
        # ask — apply the scheme "here and other places with TR"; the
        # Painel card and this tab read the same ladder).
        tr_kpi = kpi("TR", _pct(t_last.get("value"), 4),
                     "Taxa Referencial — base da poupança e de contratos. "
                     f"Ref: {_fmt_date(t_last.get('ref_date'))}.")
        if t_last.get("value") is not None:
            _c = _tr_color(t_last["value"])
            if _c.get("bg"):
                tr_kpi["chip"] = {"bg": _c["bg"], "color": _c["color"],
                                  "range": _c["range"]}
        kpis = [
            # [v2.0.14] The rate levels wear the juros stance ladder
            # (the same chips the Painel cards + the Mercado Juros pages
            # wear — the user's ask).
            _kpi_chip("Selic (a.a.)", _pct(_annualize(s_last.get("value"))),
                "Selic diária anualizada (base 252). "
                f"Diária: {_pct(s_last.get('value'), 6)} · "
                f"ref: {_fmt_date(s_last.get('ref_date'))}.",
                _juros_color(_annualize(s_last.get("value")))),
            _kpi_chip("CDI (a.a.)", _pct(_annualize(c_last.get("value"))),
                "CDI diário anualizado (base 252). "
                f"Ref: {_fmt_date(c_last.get('ref_date'))}.",
                _juros_color(_annualize(c_last.get("value")))),
            _kpi_chip("Meta Selic (Copom)", _pct(m_last.get("value")),
                "Meta definida pelo Copom. "
                f"Ref: {_fmt_date(m_last.get('ref_date'))}.",
                _juros_color(m_last.get("value"))),
            tr_kpi,
            _kpi_chip("Selic acumulada no mês (a.a., base 252)",
                _pct(a_last.get("value")),
                "Selic acumulada no mês, anualizada (base 252) — o valor "
                "é % a.a., não % no mês. "
                f"Ref: {_fmt_date(a_last.get('ref_date'))}.",
                _juros_color(a_last.get("value"))),
        ]

        sections: list[dict[str, Any]] = []

        # Chart 1 — the combined basic-rates chart (annualized).
        by_date_c = {o["ref_date"]: o.get("value")
                     for o in cdi.get("observations", [])}
        by_date_m = {o["ref_date"]: o.get("value")
                     for o in meta.get("observations", [])}
        labels = [o["ref_date"] for o in s_obs]
        # [v2.1.13.1] deepseek P1 + mistral F7 — THE META FORWARD-FILL +
        # THE STEP RENDER: the Meta series carries a row only on each
        # Copom DECISION date, so the exact-date join against Selic's
        # daily labels left >99% of the meta points None — the chart's
        # advertised third line was effectively INVISIBLE (and any gap
        # visually ended it: no spanGaps). A policy rate HOLDS between
        # meetings: the value carries forward to the next decision and
        # renders as the STEP it is.
        m_series: list[Any] = []
        _last_m: float | None = None
        for d in labels:
            v = by_date_m.get(d)
            if v is not None:
                _last_m = float(v)
            m_series.append(_last_m)
        sections.append(_history_chart(
            "Juros básicos — Selic vs CDI vs Meta Copom (% a.a.)",
            [
                _line_ds("Selic", [_annualize(o.get("value")) for o in s_obs],
                         _C_SELIC, span_gaps=True),
                _line_ds("CDI", [_annualize(by_date_c.get(d)) for d in labels],
                         _C_CDI, span_gaps=True),
                _line_ds("Meta Copom", m_series,
                         _C_META, width=1, stepped=True, span_gaps=True),
            ],
            labels, y_title="% a.a.",
            description="Taxas diárias anualizadas (base 252); a Meta Copom "
                        "é a taxa-alvo — degraus vigentes entre reuniões "
                        "do Copom.",
        ))

        # Chart 2 — TR.
        if tr.get("status") == "ok":
            t_obs = tr.get("observations", [])
            sections.append(_history_chart(
                "TR — Taxa Referencial (%)",
                [_line_ds("TR", [o.get("value") for o in t_obs], _C_TR)],
                [o["ref_date"] for o in t_obs], y_title="%",
                description="Base da poupança e de contratos indexados à TR.",
            ))
        else:
            sections.append(_err_note("TR", tr.get("error", "sem dados")))

        # Chart 3 — Selic acumulada no mês.
        if acum.get("status") == "ok":
            a_obs = acum.get("observations", [])
            sections.append(_history_chart(
                "Selic acumulada no mês (base 252) (% a.a.)",
                [_line_ds("Selic acumulada",
                          [o.get("value") for o in a_obs], _C_SELIC)],
                [o["ref_date"] for o in a_obs], y_title="% a.a.",
            ))
        else:
            sections.append(_err_note("Selic acumulada",
                                      acum.get("error", "sem dados")))

        # Monthly tables — annualized month-end for the % a.d. series.
        # [v2.1.13.1] deepseek P2 — the SELIC_ACUM table's own unit: the
        # series is ALREADY annualized (% a.a., base 252) — the old
        # "Valor (%)" header let "13,42" read as the month's own rate.
        for code, res, label, annualize, unit in [
            (SELIC_DAILY, selic, "Selic", True, "% a.a."),
            (CDI_DAILY, cdi, "CDI", True, "% a.a."),
            (META_COPOM, meta, "Meta Copom", False, "% a.a."),
            (TR_DAILY, tr, "TR", False, "%"),
            (SELIC_ACUM, acum, "Selic acumulada (a.a., base 252)",
             False, "% a.a."),
        ]:
            if res.get("status") != "ok":
                continue
            monthly = _month_end_series(res.get("observations", []))[
                -_MONTHS_TABLE:]
            monthly.reverse()   # newest first
            rows = [[_br_month(m["ref_date"]),
                     _pct(_annualize(m["value"]) if annualize else m["value"])]
                    for m in monthly]
            tbl = table_section(
                f"{label} — mensal (fim do mês)",
                ["Mês", f"Valor ({unit})"], rows,
                description="Última observação de cada mês"
                            + (" anualizada (base 252)." if annualize else "."),
            )
            # [v2.0.10] The five monthly tables render SIDE BY SIDE (the
            # user's ask) — consecutive layout=side-by-side sections share
            # one responsive grid row in valSectionsHtml.
            tbl["layout"] = "side-by-side"
            sections.append(tbl)
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness): the subtab's own five series, one line.
        _fr_parts = [
            {"label": "Selic", "sync": "sgs",
             "last_obs": str(s_last.get("ref_date") or ""),
             "monthly": False},
            {"label": "CDI", "sync": "sgs",
             "last_obs": str(c_last.get("ref_date") or ""),
             "monthly": False},
            {"label": "Meta Copom", "sync": "sgs",
             "last_obs": str(m_last.get("ref_date") or ""),
             "monthly": False},
        ]
        # [v2.2.0.11] the window-depth read (see _window_note) — the
        # honest "which window does my DB carry" line.
        _fr = _macro_freshness(_fr_parts)
        _win = _window_note(selic.get("observations"))
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": (_fr + " · " + _win) if (_fr and _win)
                else (_fr or _win or None)}

    # ── Inflação ────────────────────────────────────────────────────────────
    def inflacao(self) -> dict[str, Any]:
        """O que faz a inflação — IPCA e IGP-M, mensal e acumulado 12m."""
        ipca = _sgs_series(code=IPCA_MENSAL, days=_MONTHS)
        if _sgs_unavailable(ipca):
            return _sgs_error_payload()
        igpm = _sgs_series(code=IGPM_MENSAL, days=_MONTHS)

        i_obs = ipca.get("observations", [])
        g_obs = igpm.get("observations", []) if igpm.get("status") == "ok" else []
        i_enr = _rolling_12m(i_obs)
        g_enr = _rolling_12m(g_obs)
        i_last = i_enr[-1] if i_enr else {}
        g_last = g_enr[-1] if g_enr else {}

        # [v2.0.14] The inflation reads wear the inflation ladders —
        # the monthly ladder reads (mês), the accumulated ladder reads
        # (12m) — the same chips the Painel cards + the Mercado
        # Inflação pages wear (the user's ask).
        kpis = [
            _kpi_chip("IPCA (mês)", _pct(i_last.get("value")),
                f"Ref: {_fmt_month(i_last.get('ref_date'))}. "
                f"Acumulado 12m: {_pct(i_last.get('acum_12m'))}.",
                _imes_color(i_last.get("value"))),
            _kpi_chip("IPCA (acumulado 12m)", _pct(i_last.get("acum_12m")),
                "Acumulado composto das variações mensais dos últimos 12 meses.",
                _iacum_color(i_last.get("acum_12m"))),
            _kpi_chip("IGP-M (mês)", _pct(g_last.get("value")),
                f"Ref: {_fmt_month(g_last.get('ref_date'))}. "
                f"Acumulado 12m: {_pct(g_last.get('acum_12m'))}.",
                _imes_color(g_last.get("value"))),
            _kpi_chip("IGP-M (acumulado 12m)", _pct(g_last.get("acum_12m")),
                "Acumulado composto das variações mensais dos últimos 12 meses.",
                _iacum_color(g_last.get("acum_12m"))),
        ]

        sections: list[dict[str, Any]] = []

        # Chart 1 — monthly variation, both indices together.
        # [v2.1.14] openai (v2.1.13 round) — THE UNION OF DATES: the
        # v2.1.13.1 date-map join plotted IGP-M onto IPCA's label list,
        # which DROPS every IGP-M-only month (IGP-M publishes ~a week
        # earlier — its newest month vanished from the comparison).
        # The union keeps both series' own months: a month only one
        # index published renders with a gap on the other line
        # (spanGaps bridges the isolated point, a None mid-series
        # shows the gap honestly — inflation comparisons must never
        # fabricate a month one index missed).
        all_ym = sorted({o["ref_date"] for o in i_obs}
                        | {o["ref_date"] for o in g_obs})
        i_map = {o["ref_date"]: o.get("value") for o in i_obs}
        g_map = {o["ref_date"]: o.get("value") for o in g_obs}
        sections.append(_history_chart(
            "IPCA vs IGP-M — variação mensal (% ao mês)",
            [
                _line_ds("IPCA", [i_map.get(d) for d in all_ym], _C_IPCA,
                         span_gaps=True),
                _line_ds("IGP-M", [g_map.get(d) for d in all_ym], _C_IGPM,
                         span_gaps=True),
            ],
            all_ym, y_title="%",
            description="Variação percentual mensal de cada índice — a "
                        "UNIÃO dos meses cobertos (um mês que só um "
                        "índice publicou entra com lacuna na outra linha).",
        ))

        # Chart 2 — rolling 12-month acumulado.
        # [v2.1.13.1] mistral F2/openai — THE DATE-MAP JOIN: both series
        # are their OWN most-recent-60-observation windows, and IGP-M
        # publishes ~a week before IPCA each month — during that gap
        # (or after any ever-missed month) the two windows' ends
        # differ, and the old POSITIONAL plot shifted the whole IGP-M
        # 12m line one month left against IPCA's labels — fabricating a
        # lead/lag on the chart whose job IS the comparison. Chart 1's
        # own date-map method, applied here verbatim.
        # [v2.1.14] The union join, applied to the 12m window too — an
        # IGP-M-only month at either end keeps its row (with None on
        # the IPCA side) instead of being dropped.
        all_ym12 = sorted({r["ref_date"] for r in i_enr}
                         | {r["ref_date"] for r in g_enr})
        i12_map = {r["ref_date"]: r.get("acum_12m") for r in i_enr}
        g12_map = {r["ref_date"]: r.get("acum_12m") for r in g_enr}
        sections.append(_history_chart(
            "IPCA vs IGP-M — acumulado 12 meses (% em 12m)",
            [
                _line_ds("IPCA 12m", [i12_map.get(d) for d in all_ym12],
                         _C_IPCA, span_gaps=True),
                _line_ds("IGP-M 12m", [g12_map.get(d) for d in all_ym12],
                         _C_IGPM, span_gaps=True),
            ],
            all_ym12, y_title="%",
            description="Acumulado composto das variações dos últimos 12 meses (janela "
                        "móvel) — a leitura de inflação que o BCB acompanha "
                        "para a meta. União dos meses: IGP-M adianta ~1 semana "
                        "sobre o IPCA e o mês extra fica na comparação.",
        ))

        # Tables — monthly + acumulado side by side per index.
        for name, enr, color in [("IPCA", i_enr, _C_IPCA),
                                 ("IGP-M", g_enr, _C_IGPM)]:
            if not enr:
                sections.append(_err_note(
                    name, igpm.get("error", "sem dados") if name == "IGP-M"
                    else "sem dados"))
                continue
            last24 = enr[-_MONTHS_TABLE:]
            last24.reverse()
            rows = [[_br_month(r["ref_date"]), _pct(r.get("value")),
                     _pct(r.get("acum_12m"))] for r in last24]
            tbl = table_section(
                f"{name} — mensal", ["Mês", "Mês (%)", "Acum. 12m (%)"],
                rows, description="Últimos 24 meses.",
            )
            # [v2.0.10] Same side-by-side contract as the juros tables.
            tbl["layout"] = "side-by-side"
            sections.append(tbl)
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness); both series are monthly.
        _fr_parts = [
            {"label": "IPCA", "sync": "sgs",
             "last_obs": str(i_last.get("ref_date") or ""),
             "monthly": True},
            {"label": "IGP-M", "sync": "sgs",
             "last_obs": str(g_last.get("ref_date") or ""),
             "monthly": True},
        ]
        # [v2.2.0.11] the window-depth read (see _window_note) — the
        # honest "which window does my DB carry" line.
        _fr = _macro_freshness(_fr_parts)
        _win = _window_note(ipca.get("observations"))
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": (_fr + " · " + _win) if (_fr and _win)
                else (_fr or _win or None)}

    # ── Câmbio ──────────────────────────────────────────────────────────────
    def cambio(self) -> dict[str, Any]:
        """Onde está o câmbio — USD/BRL + EUR/BRL ptax diária + média mensal."""
        fx = _sgs_series(code=USD_BRL, days=_DAYS)
        if _sgs_unavailable(fx):
            return _sgs_error_payload()
        # [v2.1.3] the euro twin rides the same page (the user's ask:
        # "as there is USD/BRL (ptax) lets add EUR/BRL") — one more
        # KPI card + one more line on the daily chart; it degrades to
        # absent when the series is not synced yet (never blocks USD).
        eur = _sgs_series(code=EUR_BRL, days=_DAYS)
        eur_obs = [] if _sgs_unavailable(eur) else eur.get("observations", [])
        eur_last = eur_obs[-1] if eur_obs else {}

        obs = fx.get("observations", [])
        last = obs[-1] if obs else {}
        monthly = _monthly_avg(obs)
        m_last = monthly[-1] if monthly else {}

        # 12-month window stats over daily observations.
        # [v2.1.13.1] deepseek P2 — the window DISCLOSES its own bounds:
        # "últimos 12 meses" is a rolling month-anchored window (same
        # month-day last year → today), not a calendar-year stat.
        _win_start = f"{_dt.now().year - 1}-{'%02d' % _dt.now().month}-01"
        year_obs = [o for o in obs
                    if o.get("ref_date", "") >= _win_start]
        vals_12m = [o.get("value") for o in year_obs
                    if o.get("value") is not None]
        _win_note = (f"janela {_fmt_date(_win_start)} a hoje — móvel, "
                     "não ano-calendário")

        kpis = [
            kpi("USD/BRL (ptax)", _brl4(last.get("value")),
                "Dólar venda — taxa ptax. "
                f"Ref: {_fmt_date(last.get('ref_date'))}."),
            kpi("EUR/BRL (ptax)", _brl4(eur_last.get("value")),
                "Euro venda — taxa de câmbio (SGS série 21620). "
                f"Ref: {_fmt_date(eur_last.get('ref_date'))}."),
            kpi("Média do último mês", _brl4(m_last.get("value")),
                f"Média diária de {_fmt_month(m_last.get('ref_date'))}."),
            kpi("Máxima 12m", _brl4(max(vals_12m) if vals_12m else None),
                "Maior ptax dos últimos 12 meses (" + _win_note + ")."),
            kpi("Mínima 12m", _brl4(min(vals_12m) if vals_12m else None),
                "Menor ptax dos últimos 12 meses (" + _win_note + ")."),
        ]

        fx_datasets = [_line_ds("USD/BRL", [o.get("value") for o in obs],
                                _C_FX, span_gaps=True)]
        # [v2.1.13.1] mistral F3 — THE EUR DATE-MAP: the two series sync
        # independently and cap at their own last N rows; the old
        # POSITIONAL plot spread EUR's ~N values over USD's first N
        # labels whenever the counts differed — the whole euro line
        # displaced wholesale in time. The value joins by ref_date now
        # (a missing day reads None, spanGaps bridges).
        if eur_obs:
            _eur_map = {o["ref_date"]: o.get("value") for o in eur_obs}
            fx_datasets.append(_line_ds(
                "EUR/BRL", [_eur_map.get(d) for d in
                             [o["ref_date"] for o in obs]],
                "#a855f7", span_gaps=True))
        sections = [
            _history_chart(
                "Câmbio ptax — diária (R$)",
                fx_datasets,
                [o["ref_date"] for o in obs], y_title="R$",
                description="Taxa ptax de venda, cotação diária "
                            "(USD/BRL; EUR/BRL quando sincronizada).",
            ),
        ]
        if monthly:
            m_last24 = monthly[-_FX_TABLE:]
            sections.append(_history_chart(
                "USD/BRL — média mensal (R$)",
                [_line_ds("Média mensal",
                          [o.get("value") for o in monthly], _C_FX)],
                [o["ref_date"] for o in monthly], y_title="R$",
                description="Média das cotações diárias de cada mês.",
            ))
            show = list(reversed(m_last24))
            rows = [[_br_month(m["ref_date"][:7]), _brl4(m.get("value"))]
                    for m in show]
            sections.append(table_section(
                "USD/BRL — média mensal", ["Mês", "Média (R$)"], rows,
                description=f"Últimos {_FX_TABLE} meses (média das ptax "
                            "diárias).",
            ))
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness); both FX series are daily.
        _fr_parts = [
            {"label": "USD/BRL", "sync": "sgs",
             "last_obs": str(last.get("ref_date") or ""),
             "monthly": False},
            {"label": "EUR/BRL", "sync": "sgs",
             "last_obs": str(eur_last.get("ref_date") or ""),
             "monthly": False},
        ]
        # [v2.2.0.11] the window-depth read (see _window_note) — the
        # honest "which window does my DB carry" line.
        _fr = _macro_freshness(_fr_parts)
        _win = _window_note(fx.get("observations"))
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": (_fr + " · " + _win) if (_fr and _win)
                else (_fr or _win or None)}

    # ── Atividade ───────────────────────────────────────────────────────────
    def atividade(self) -> dict[str, Any]:
        """Como está a atividade — PIB nominal trimestral + salário mínimo."""
        pib = _sgs_series(code=PIB_NOMINAL, days=_DAYS)
        sal = _sgs_series(code=SALARIO_MIN, days=_DAYS)
        if _sgs_unavailable(pib) and _sgs_unavailable(sal):
            return _sgs_error_payload()

        p_obs = pib.get("observations", []) if pib.get("status") == "ok" else []
        s_obs = sal.get("observations", []) if sal.get("status") == "ok" else []

        p_last = p_obs[-1] if p_obs else {}
        p_prev = p_obs[-2] if len(p_obs) > 1 else {}
        var = None
        if p_last.get("value") and p_prev.get("value"):
            var = (p_last["value"] / p_prev["value"] - 1.0) * 100.0
        s_last = s_obs[-1] if s_obs else {}

        kpis = [
            kpi("PIB nominal (trim.)", _tri_br(p_last.get("value")),
                "Produto Interno Bruto nominal do último trimestre. "
                f"Ref: {_fmt_quarter(p_last.get('ref_date'))}."),
            kpi("Variação vs trim. anterior", _pct(var),
                "Variação nominal em relação ao trimestre anterior "
                "(não é a variação real do PIB)."),
            kpi("Salário mínimo", _brl2(s_last.get("value")),
                f"Vigente desde {_fmt_month(s_last.get('ref_date'))}."),
        ]

        # [v2.2.0.10] THE PAIRED READ (the user's ask: the PIB and the
        # Salário mínimo CHARTS side by side, their TABLES side by
        # side) — the old interleaved order (chart → table → chart →
        # table) flushed every chart ALONE in its own grid, so nothing
        # ever paired. The sections now collect PER FAMILY first, then
        # compose: both charts consecutive (one .fin-charts-grid — two
        # auto-fit tracks = side by side on wide screens), both tables
        # consecutive + layout=side-by-side (the Juros tables' own
        # contract).
        pib_chart: dict[str, Any] | None = None
        pib_table: dict[str, Any] | None = None
        pib_err: dict[str, Any] | None = None
        sal_chart: dict[str, Any] | None = None
        sal_table: dict[str, Any] | None = None
        sal_err: dict[str, Any] | None = None

        if p_obs:
            # PIB em R$ milhões → R$ bilhões para o eixo ler bem.
            pib_chart = _history_chart(
                "PIB nominal trimestral (R$ bi)",
                [_line_ds("PIB nominal",
                          [round(o.get("value") / 1_000.0, 2)
                           if o.get("value") is not None else None
                           for o in p_obs], _C_PIB)],
                [o["ref_date"] for o in p_obs], y_title="R$ bi",
                description="Soma do valor adicionado + impostos — nominal, "
                            "não descontada a inflação.",
            )
            last8 = list(reversed(p_obs[-8:]))   # newest first
            rows = []
            for j, o in enumerate(last8):
                # Chronological index of o is L-1-j; its previous quarter
                # is L-2-j (None when the window runs out of history).
                prev = p_obs[len(p_obs) - 2 - j] \
                    if len(p_obs) - 2 - j >= 0 else None
                rows.append([_fmt_quarter(o.get("ref_date")),
                             _tri_br(o.get("value")),
                             _pct(_q_var(o, prev))])
            pib_table = table_section(
                "PIB — últimos trimestres",
                ["Trimestre", "PIB nominal", "Var. trim. ant."], rows,
            )
            pib_table["layout"] = "side-by-side"
        else:
            pib_err = _err_note("PIB", pib.get("error", "sem dados"))

        if s_obs:
            sal_chart = _history_chart(
                "Salário mínimo (R$)",
                [_line_ds("Salário mínimo",
                          [o.get("value") for o in s_obs], _C_SAL)],
                [o["ref_date"] for o in s_obs], y_title="R$",
            )
            last24 = list(reversed(s_obs[-_MONTHS_TABLE:]))
            rows = [[_br_month(o["ref_date"][:7]), _brl2(o.get("value"))]
                    for o in last24]
            sal_table = table_section(
                "Salário mínimo — vigência", ["Mês", "Valor (R$)"], rows,
                description="Valor vigente em cada mês (ajustes anuais).",
            )
            sal_table["layout"] = "side-by-side"
        else:
            sal_err = _err_note("Salário mínimo",
                                sal.get("error", "sem dados"))

        sections: list[dict[str, Any]] = []
        if pib_chart:
            sections.append(pib_chart)
        if sal_chart:
            sections.append(sal_chart)
        if pib_err:
            sections.append(pib_err)
        if sal_err:
            sections.append(sal_err)
        if pib_table:
            sections.append(pib_table)
        if sal_table:
            sections.append(sal_table)
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness).
        _fr_parts = [
            {"label": "PIB", "sync": "sgs",
             "last_obs": str(p_last.get("ref_date") or ""),
             "monthly": False},
            {"label": "Salário mínimo", "sync": "sgs",
             "last_obs": str(s_last.get("ref_date") or ""),
             "monthly": False},
        ]
        # [v2.2.0.11] the window-depth read (see _window_note) — the
        # honest "which window does my DB carry" line.
        _fr = _macro_freshness(_fr_parts)
        _win = _window_note(pib.get("observations"))
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": (_fr + " · " + _win) if (_fr and _win)
                else (_fr or _win or None)}

    # ── Retorno Real (Fisher) ───────────────────────────────────────────────
    def retorno_real(self) -> dict[str, Any]:
        """Quanto rende o dinheiro — equação de Fisher (Selic vs IPCA 12m).

        real = (1 + nominal) / (1 + inflação) − 1, com nominal = Selic
        anualizada (série 11 × 252) e inflação = IPCA acumulado 12m. A
        Selic diária é casada com o IPCA acumulado do seu mês — o gráfico
        anda dia a dia com a Selic e degrada mês a mês com o IPCA.
        """
        selic = _sgs_series(code=SELIC_DAILY, days=_DAYS)
        if _sgs_unavailable(selic):
            return _sgs_error_payload()
        ipca = _sgs_series(code=IPCA_MENSAL, days=_MONTHS)
        if _sgs_unavailable(ipca):
            return _sgs_error_payload()

        s_obs = selic.get("observations", [])
        i_obs = ipca.get("observations", [])
        i_enr = _rolling_12m(i_obs)
        i_by_month = {r["ref_date"][:7]: r.get("acum_12m") for r in i_enr}

        s_last = s_obs[-1] if s_obs else {}
        i_last = i_enr[-1] if i_enr else {}
        nominal = _annualize(s_last.get("value"))
        infl = i_last.get("acum_12m")
        real = _fisher(nominal, infl)

        # [v2.0.14] The Selic nominal + the IPCA 12m wear their own
        # ladders (the same chips the Painel cards wear); the Fisher
        # REAL rate stays plain — the juros ladder reads a NOMINAL
        # stance, and painting a real rate with it would misread (a 5%
        # real rate is high, not "Baixa").
        kpis = [
            _kpi_chip("Selic nominal (a.a.)", _pct(nominal),
                f"Ref: {_fmt_date(s_last.get('ref_date'))}.",
                _juros_color(nominal)),
            _kpi_chip("IPCA acumulado 12m", _pct(infl),
                f"Ref: {_fmt_month(i_last.get('ref_date'))}.",
                _iacum_color(infl)),
            kpi("Retorno real (Fisher)", _pct(real),
                "(1 + Selic) / (1 + IPCA 12m) − 1. Positivo = o dinheiro "
                "rende acima da inflação; negativo = o poder de compra é "
                "corroído."),
        ]

        labels = [o["ref_date"] for o in s_obs]
        selic_aa = [_annualize(o.get("value")) for o in s_obs]
        ipca_joined = [i_by_month.get(d[:7]) for d in labels]
        real_series = [_fisher(n, i) for n, i in zip(selic_aa, ipca_joined)]

        sections = [
            _history_chart(
                "Taxa real — Selic vs IPCA acumulado 12m (% a.a.)",
                [
                    _line_ds("Retorno real", real_series, _C_REAL),
                    _line_ds("Selic nominal", selic_aa, _C_CDI, dash=True),
                    # [v2.1.13.1] openai — the monthly IPCA 12m reads
                    # as the STEP it is (a smooth curve suggests daily
                    # inflation updates that never happened).
                    _line_ds("IPCA 12m", ipca_joined, _C_IPCA, dash=True,
                             stepped=True, span_gaps=True),
                ],
                labels, y_title="% a.a.",
                description="Retorno real = (1 + Selic) / (1 + IPCA 12m) − 1 "
                            "(Fisher). A Selic é diária; o IPCA acumulado é "
                            "o do mês de cada ponto.",
            ),
        ]

        # Monthly table — month-end Selic (a.a.) + IPCA 12m + real.
        s_monthly = _month_end_series(s_obs)
        rows = []
        for m in reversed(s_monthly[-_MONTHS_TABLE:]):
            i12 = i_by_month.get(m["ref_date"][:7])
            n = _annualize(m.get("value"))
            rows.append([_br_month(m["ref_date"]), _pct(n), _pct(i12),
                         _pct(_fisher(n, i12))])
        sections.append(table_section(
            "Retorno real — mensal",
            ["Mês", "Selic (a.a.)", "IPCA 12m (%)", "Real (%)"], rows,
            description="Fim do mês: Selic anualizada, IPCA acumulado 12m e "
                        "o retorno real de Fisher.",
        ))
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness).
        _fr_parts = [
            {"label": "Selic", "sync": "sgs",
             "last_obs": str(s_last.get("ref_date") or ""),
             "monthly": False},
            {"label": "IPCA", "sync": "sgs",
             "last_obs": str(i_last.get("ref_date") or ""),
             "monthly": True},
        ]
        # [v2.2.0.11] the window-depth read (see _window_note) — the
        # honest "which window does my DB carry" line.
        _fr = _macro_freshness(_fr_parts)
        _win = _window_note(selic.get("observations"))
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": (_fr + " · " + _win) if (_fr and _win)
                else (_fr or _win or None)}

    # ── Expectativas Focus ──────────────────────────────────────────────────
    # [v2.2.0.10] THE SPLIT (the user's ask: "create subtabs IPCA, Selic,
    # Câmbio and move each set of charts and tables to its specific
    # subtab") — the per-indicator body lives in _focus_panel (ONE
    # indicator: its KPI + the two charts + its table), and the three
    # new subtabs (focus_ipca/focus_selic/focus_cambio) each render
    # their own set. The old combined focus() stays for the legacy
    # /webui/macro/expectativas-focus bookmark (no pill points at it
    # anymore).
    def _focus_panel(self, indicador: str, frequency: str, unit: str,
                     color: str, desc: str
                     ) -> tuple[list[dict[str, Any]],
                                list[dict[str, Any]], str]:
        """ONE indicator's whole pane — (kpis, sections, latest_survey).

        [v2.1.14] openai P1 (v2.1.13 round) — ONE QUESTION PER CHART
        (kept verbatim through the split): "Evolução do horizonte
        fixo" — ONE deterministic horizon over survey dates — and
        "Curva da última pesquisa" — ONE snapshot over reference
        periods; the KPI reads the SAME deterministic horizon (never
        "whichever row sorted first").
        """
        kpis: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []
        latest_survey = ""
        res = _safe_focus(indicador, frequency)
        if res.get("status") != "ok":
            sections.append(_err_note(
                f"Focus — {indicador}", res.get("error", "sem dados")))
            kpis.append(kpi(f"{indicador} (mediana)", "-",
                            "Sem expectativas registradas."))
            return kpis, sections, latest_survey
        obs = _dedupe_focus(res.get("observations", []))
        if not obs:
            sections.append(_err_note(f"Focus — {indicador}",
                                      "sem observações"))
            kpis.append(kpi(f"{indicador} (mediana)", "-", ""))
            return kpis, sections, latest_survey

        latest = obs[0]     # sorted DESC by survey date
        _fd = str(latest.get("data") or "")
        latest_survey = _fd

        # ── the DETERMINISTIC HORIZON (the KPI's and the evolution
        # chart's own): the nearest FUTURE reference period the newest
        # survey carries, falling back to the farthest past one when
        # everything is historical.
        # [v2.2.0.11] openai F18 — THE BRASÍLIA CLOCK owns the "now"
        # (the host date straddles the day between 21:00-00:00 BRT: a
        # UTC host rolled "today" a month/year early for three hours
        # every night, shifting the horizon pick; the same seam the
        # live-history walk's own memo fixed in v2.1.15.6). The host
        # date stays the fallback when the zone clock can't answer.
        from datetime import date as _date
        from webui.ports import brazil_now as _brazil_now
        _now = _brazil_now()
        _today = (_now.date() if _now is not None else _date.today())
        _now_key = (_today.strftime("%Y-%m") if frequency == "monthly"
                    else str(_today.year))
        _horizons = sorted({str(o.get("data_referencia") or "")
                            for o in obs if o.get("data_referencia")})
        _future = [h for h in _horizons if h >= _now_key]
        _hz = _future[0] if _future else (_horizons[-1]
                                          if _horizons else "")
        _hz_obs = [o for o in obs
                   if str(o.get("data_referencia") or "") == _hz]

        # The KPI reads the horizon's LATEST survey row.
        _hz_latest = _hz_obs[0] if _hz_obs else latest
        mediana = _hz_latest.get("mediana")
        _med_color = (
            _iacum_color(mediana) if indicador == "IPCA" else
            _juros_color(mediana) if indicador == "Selic" else None)
        kpis.append(_kpi_chip(
            f"{indicador} (mediana · {_fmt_month(_hz) if _hz else '-'})",
            _fmt_focus(_hz_latest.get("mediana"), unit),
            f"Horizonte de referência: {_fmt_month(_hz) if _hz else '-'} "
            "(o mais próximo do hoje). "
            f"{_hz_latest.get('numero_respondentes', '-')} respondentes · "
            f"pesquisa de {_fmt_date(_hz_latest.get('data'))}.",
            _med_color))

        # ── Chart A — EVOLUTION of the fixed horizon over survey dates.
        _hz_asc = sorted([o for o in _hz_obs if o.get("data")],
                         key=lambda o: o["data"])
        if len(_hz_asc) >= 2:
            sections.append(_history_chart(
                f"{indicador} — evolução · ref. "
                f"{_fmt_month(_hz) if _hz else '-'} ({unit})",
                [
                    _line_ds("Mediana",
                             [o.get("mediana") for o in _hz_asc], color),
                    _line_ds("Máximo",
                             [o.get("maximo") for o in _hz_asc],
                             _C_MAX, dash=True),
                    _line_ds("Mínimo",
                             [o.get("minimo") for o in _hz_asc],
                             _C_MIN, dash=True),
                ],
                [o["data"] for o in _hz_asc], y_title=unit,
                description="UM horizonte de referência fixo "
                            f"({_fmt_month(_hz)}) ao longo das datas "
                            "de pesquisa — como a visão do mercado "
                            "sobre ESTE período evoluiu. Mediana "
                            "sólida; máximo/mínimo tracejados (a "
                            "dispersão).",
            ))

        # ── Chart B — THE LATEST SNAPSHOT over reference periods.
        _snap_date = _fd
        _snap_obs = sorted(
            [o for o in obs if o.get("data") == _snap_date
             and o.get("data_referencia")],
            key=lambda o: str(o["data_referencia"]))
        if len(_snap_obs) >= 2:
            sections.append(_history_chart(
                f"{indicador} — curva da pesquisa de "
                f"{_fmt_date(_snap_date)} ({unit})",
                [
                    _line_ds("Mediana",
                             [o.get("mediana") for o in _snap_obs], color),
                    _line_ds("Máximo",
                             [o.get("maximo") for o in _snap_obs],
                             _C_MAX, dash=True),
                    _line_ds("Mínimo",
                             [o.get("minimo") for o in _snap_obs],
                             _C_MIN, dash=True),
                ],
                [_fmt_month(str(o["data_referencia"]))
                 for o in _snap_obs], y_title=unit,
                description=desc + " UMA pesquisa (a mais recente), "
                            "um ponto por período de referência — a "
                            "curva à frente que o mercado precifica "
                            "hoje (a referência não é uma data "
                            "observada).",
            ))

        show = obs[:15]
        rows = [[_fmt_date(o.get("data")),
                 _fmt_month(o.get("data_referencia")),
                 _fmt_focus(o.get("media"), unit),
                 _fmt_focus(o.get("mediana"), unit),
                 _fmt_focus(o.get("minimo"), unit),
                 _fmt_focus(o.get("maximo"), unit),
                 fmt_int(o.get("numero_respondentes"))]
                for o in show]
        sections.append(table_section(
            f"{indicador} — últimas expectativas",
            ["Data", "Data Ref.", "Média", "Mediana", "Mínimo",
             "Máximo", "Resp."],
            rows,
            description="Últimas pesquisas registradas (top 15, "
                        "deduplicado por data + referência).",
        ))
        return kpis, sections, latest_survey

    _FOCUS_PANELS = [
        ("IPCA", "monthly", "%", _C_IPCA,
         "Expectativas mensais para o IPCA (meses de referência à "
         "frente)."),
        ("Selic", "annual", "% a.a.", _C_SELIC,
         "Expectativas anuais para a Selic (ano-calendário de "
         "referência)."),
        ("Câmbio", "monthly", "R$", _C_FX,
         "Expectativas mensais para a taxa USD/BRL."),
    ]

    def _focus_sub(self, indicador: str, frequency: str, unit: str,
                   color: str, desc: str) -> dict[str, Any]:
        """One subtab's payload — its ONE panel's KPI/charts/table."""
        kpis, sections, latest = self._focus_panel(
            indicador, frequency, unit, color, desc)
        _fr = _macro_freshness([
            {"label": "BCB Focus", "sync": "focus",
             "last_obs": str(latest or ""), "monthly": False}])
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": _fr}

    def focus_ipca(self) -> dict[str, Any]:
        """[v2.2.0.10] the Focus IPCA subtab — its own charts + table."""
        return self._focus_sub(*self._FOCUS_PANELS[0])

    def focus_selic(self) -> dict[str, Any]:
        """[v2.2.0.10] the Focus Selic subtab — its own charts + table."""
        return self._focus_sub(*self._FOCUS_PANELS[1])

    def focus_cambio(self) -> dict[str, Any]:
        """[v2.2.0.10] the Focus Câmbio subtab — its own charts + table."""
        return self._focus_sub(*self._FOCUS_PANELS[2])

    def focus(self) -> dict[str, Any]:
        """O que o mercado espera — Focus: IPCA, Selic e Câmbio (o trio
        legado — /webui/macro/expectativas-focus ainda renderiza este
        painel combinado; os pills apontam para as três abas próprias
        desde o v2.2.0.10)."""

        panels = self._FOCUS_PANELS

        kpis: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []
        any_ok = False
        # [v2.1.13.1] mistral F4 — the newest survey date across the
        # panels (the freshness line's own last observation).
        _f_latest: str = ""

        for indicador, frequency, unit, color, desc in panels:
            _k, _s, _lat = self._focus_panel(indicador, frequency,
                                             unit, color, desc)
            if _lat:
                any_ok = True
                _f_latest = max(_f_latest, _lat)
            kpis.extend(_k)
            sections.extend(_s)

        if not any_ok:
            return _focus_error_payload()
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness); Focus rides its own sync key.
        _fr_parts = [{"label": "BCB Focus", "sync": "focus",
                      "last_obs": str(_f_latest or ""),
                      "monthly": False}]
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": _macro_freshness(_fr_parts)}

    # ── Curva de Juros ──────────────────────────────────────────────────────
    def curva(self) -> dict[str, Any]:
        """Qual caminho de taxas está precificado — Selic Focus por ano.

        Para cada ano de referência, a última mediana Focus + faixa
        mínimo/máximo. KPIs: Selic atual (Meta Copom), esperada no próximo
        ano e de longo prazo (+5 anos, ou o mais distante disponível).
        """
        # 1. Selic atual (SGS 432) — degrada com o Focus, não com o SGS.
        meta = _last(META_COPOM)
        current = None
        if meta.get("status") == "ok":
            current = meta.get("value")

        res = _safe_focus("Selic", "annual")
        if res.get("status") != "ok":
            if current is None:
                return _focus_error_payload()
            # Partial: SGS ok + Focus missing → KPI atual + nota.
            return {
                "status": "ok",
                # [v2.0.14] The Meta Copom level wears the juros ladder
                # (the same chip the juros subtab's card wears).
                "kpis": [_kpi_chip(
                    "Selic atual (Meta Copom)", _pct(current),
                    f"Ref: {_fmt_date(meta.get('ref_date'))}.",
                    _juros_color(current))],
                "sections": [_err_note(
                    "Curva de Juros",
                    "expectativas Focus indisponíveis — sincronize a fonte "
                    "focus na página Sincronização.")],
            }

        obs = _dedupe_focus(res.get("observations", []))
        # Primeira ocorrência de cada ano = expectativa mais recente
        # (observations vêm DESC por data de pesquisa).
        latest_by_year: dict[str, dict[str, Any]] = {}
        for o in obs:
            yr = o.get("data_referencia") or ""
            if yr and yr not in latest_by_year:
                latest_by_year[yr] = o
        years = sorted([y for y in latest_by_year if y.isdigit()],
                       key=int)
        if not years:
            return _focus_error_payload()

        points = [latest_by_year[y] for y in years]
        # [v2.0.14] The curve's rate levels (% a.a.) wear the juros
        # ladder — atual, esperada e longo prazo read the same stance
        # chips every other rate card wears (the user's ask: the color
        # schemes reach this page's KPIs).
        kpis = [
            _kpi_chip("Selic atual (Meta Copom)", _pct(current),
                f"Ref: {_fmt_date(meta.get('ref_date'))}.",
                _juros_color(current)),
        ]
        next_year = str(_dt.now().year + 1)
        p_next = next((p for p in points if p.get("data_referencia") ==
                       next_year), None)
        kpis.append(_kpi_chip(
            f"Selic esperada {next_year}",
            _pct(p_next.get("mediana")) if p_next else "-",
            f"Mediana Focus. Ref: {next_year}."
            + (f" Pesquisa de {_fmt_date(p_next.get('data'))}."
               if p_next else ""),
            _juros_color(p_next.get("mediana") if p_next else None)))
        long_year = str(_dt.now().year + 5)
        p_long = next((p for p in points if p.get("data_referencia") ==
                       long_year), None) or points[-1]
        kpis.append(_kpi_chip(
            f"Selic longo prazo ({_fmt_month(p_long.get('data_referencia'))})",
            _pct(p_long.get("mediana")),
            f"Mediana Focus. Ref: "
            f"{_fmt_month(p_long.get('data_referencia'))}. "
            f"Pesquisa de {_fmt_date(p_long.get('data'))}.",
            _juros_color(p_long.get("mediana"))))

        # Chart — years on x (NOT a date axis; no range selector: this is a
        # forward-looking curve, not a historical range).
        cd = {
            "type": "line",
            "data": {
                "labels": [p.get("data_referencia") for p in points],
                "datasets": [
                    _line_ds("Mediana", [p.get("mediana") for p in points],
                             _C_SELIC, point_radius=3),
                    _line_ds("Máximo", [p.get("maximo") for p in points],
                             _C_MAX, dash=True, point_radius=2),
                    _line_ds("Mínimo", [p.get("minimo") for p in points],
                             _C_MIN, dash=True, point_radius=2),
                ],
            },
            "options": {"scales": {
                "x": {"title": {"display": True, "text": "Ano de referência"}},
                "y": {"title": {"display": True, "text": "% a.a."}},
            }},
        }
        sections = [
            chart_section(
                "Curva de juros esperada — Selic (Focus)", cd,
                description="Mediana das expectativas da Pesquisa Focus "
                            "(BCB) para a Selic em cada ano de referência + "
                            "faixa mínimo/máximo. Faixa larga = alta "
                            "incerteza; faixa estreita = consenso.",
            ),
            table_section(
                "Expectativas Selic por ano",
                ["Ano", "Mediana", "Mínimo", "Máximo", "Resp.",
                 "Data Focus"],
                [[p.get("data_referencia"),
                  _pct(p.get("mediana")), _pct(p.get("minimo")),
                  _pct(p.get("maximo")),
                  fmt_int(p.get("numero_respondentes")),
                  _fmt_date(p.get("data"))] for p in points],
                description="Última expectativa registrada para cada ano.",
            ),
        ]
        # [v2.1.13.1] mistral F4 — the freshness line (see
        # _macro_freshness); the curve reads the same Focus source.
        _fr_parts = [{"label": "BCB Focus", "sync": "focus",
                      "last_obs": str((obs[0].get("data") or "")
                                      if obs else ""),
                      "monthly": False}]
        return {"status": "ok", "kpis": kpis, "sections": sections,
                "freshness": _macro_freshness(_fr_parts)}


# ── module-level helpers ─────────────────────────────────────────────────────
def _fmt_month(ref: Any) -> Any:
    """'2026-10-01' / '2026-10' → 'out/2026'."""
    if isinstance(ref, str) and len(ref) >= 7:
        return _br_month(ref[:7])
    return ref


def _fmt_quarter(ref: Any) -> Any:
    """'2026-07-01' → 'T3 2026' (PIB trimestral reads as quarters)."""
    if isinstance(ref, str) and len(ref) >= 7:
        month = int(ref[5:7])
        q = (month - 1) // 3 + 1
        return f"T{q} {ref[:4]}"
    return ref


def _q_var(cur: dict[str, Any], prev: dict[str, Any] | None) -> Any:
    """Variação % do PIB vs trimestre anterior (nominal)."""
    if not prev:
        return None
    c, p = cur.get("value"), prev.get("value")
    if c is None or p in (None, 0):
        return None
    return (c / p - 1.0) * 100.0


def _fisher(nominal: float | None, inflacao: float | None) -> float | None:
    """Fisher real rate: (1 + n)/(1 + i) − 1 (values in %)."""
    if nominal is None or inflacao is None:
        return None
    n, i = nominal / 100.0, inflacao / 100.0
    if 1.0 + i == 0.0:
        return None
    return ((1.0 + n) / (1.0 + i) - 1.0) * 100.0


def _fmt_focus(v: Any, unit: str) -> str:
    """Focus values: 2 decimais para %, 4 para R$ (câmbio)."""
    if v is None:
        return "-"
    return _brl4(v) if unit == "R$" else _pct(v)


def _safe_focus(indicador: str, frequency: str) -> dict[str, Any]:
    """focus query that never raises (not_synced → clean degradation)."""
    try:
        return _focus_expectations(indicador=indicador,
                                   frequency=frequency, limit=2000)
    except Exception as e:  # noqa: BLE001 — degraded path, logged
        print(f"[webui-macro] focus({indicador}/{frequency}) failed: {e}",
              file=sys.stderr)
        return {"status": "error", "error": str(e)}
