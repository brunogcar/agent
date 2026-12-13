"""webui/routes/api.py — JSON data routes + HTMX partials.

[WebUI v1.2] Returns JSON for Chart.js + HTML fragments for HTMX swaps.
[WebUI v1.4] Valuation tab: 5 lazy JSON endpoints (one per subtab) + the
  tab shell fragment no longer fetches ratios server-side.
[WebUI v1.5] HARDENING:
  - Ticker path params validated with a B3 regex (Annotated Path pattern)
    → 422 for garbage BEFORE it reaches engines/templates/JS strings. This
    kills the reflected-XSS class at the route boundary.
  - Unknown tab names → 404 PT-BR PLAIN TEXT (the old fallback
    interpolated the raw `tab` path param into an HTMLResponse —
    reflected XSS).
  - Handlers are plain `def` (NOT `async def`) so FastAPI runs the
    blocking SQLite/engine work in its threadpool — the old async
    handlers froze the event loop (and the SSE stream) during report
    builds.
  - Dead endpoints removed (/ratios, /price-chart — no client references
    since v1.2).
  - One shared Jinja env (webui/templating.py) resolved from __file__.
  - `range` validated against the map (unknown → _error, not silent 1A).
[v1.7] Service singletons come from webui.adapters.registry.service()
  (memoized — the adapters registry dispatches through the SAME
  instances, so PriceService's 60s-TTL OHLCV cache is shared). New
  generic endpoint /company/{ticker}/sections/{key} dispatches any
  registered adapter — the per-family endpoints below remain as
  stable aliases (existing client loaders keep working; new tabs use
  the generic path).
[v1.11] New ticker-less generic endpoint /macro/sections/{key} —
  dispatches the macro:* adapters (market-wide payloads, no company
  scope) through the same registry + contract validation. Unknown keys
  → 404 PT-BR plain text (same pattern as the company endpoint).
[v1.12] New ticker-less generic endpoint /mercado/sections/{key} —
  same dispatch for the mercado:* page families (focus:* now; the
  DDM dashboards dividends/índices/fluxo/inflação/juros as later
  families).
[v1.13] fluxo:* joins the mercado endpoint (4 subtabs — the B3
  investment flow family).
[v1.14] indices:* joins the mercado endpoint (6 subtabs — the B3 index
  composition family: overview + IBOV/SMLL/BDRX/IFIX/IDIV).
[v1.15] inflacao:* joins the mercado endpoint (4 subtabs — the DDM
  price-index family: overview + IGP-M/IPCA/INPC).
[v1.16] juros:* joins the mercado endpoint (4 subtabs — the DDM
  interest-rate family: overview + Selic/Meta Selic/CDI).
[v1.17] acoes:* joins the mercado endpoint (2 subtabs — the DDM
  listed-stocks family: overview + evolucao — the distribution over
  time fed by the stocks_history snapshots accumulated per sync).
[v1.18] dividendos:* joins the mercado endpoint (4 subtabs — the DDM
  Proventos family: overview (B3 natives) + bdrs (the *34 split) +
  empresas (per-ticker aggregation) + calendario (per-day payments,
  pago vs a pagar)). The family DISPLAY name is "Proventos"; the key
  names the data source (the company page owns proventos:*).
[v1.19] GET /api/webui/home — the Painel landing payload (BCB SGS KPI
  row + 5 ranked ticker cards over b3-index + cotahist; see
  webui/services/home.py). The dashboard's sync ribbon is GONE from
  the top — the page bottom now carries the compact /api/webui/sync/box
  (routes/sync.py) and the full table stays on the Sincronização page.

Routes:
  GET /api/webui/home                       → Painel landing payload (KPI row
        + 5 ticker cards) [v1.19]
  GET /api/webui/search?q=...               → ticker search (HTML fragment)
  GET /api/webui/company/{ticker}/header    → identity card (HTML fragment)
  GET /api/webui/company/{ticker}/sections/{key} → ANY registered subtab
        adapter (key = "<family>:<sub>", e.g. valuation:overview,
        financials:demonstracoes?period=quarterly) [v1.7]
  GET /api/webui/macro/sections/{key}       → macro subtabs (ticker-less,
        key = "macro:<sub>": overview/juros/inflacao/cambio/atividade/
        retorno_real/focus/curva) [v1.11]
  GET /api/webui/mercado/sections/{key}     → mercado page subtabs
        (ticker-less; focus: overview/inflacao/atividade/juros/cambio/
        externo/fiscal; fluxo: overview/mensal/anual/por_investidor;
        indices: overview/ibov/smll/bdrx/ifix/idiv; inflacao: overview/
        igpm/ipca/inpc; juros: overview/selic/meta_selic/cdi; acoes:
        overview/evolucao; dividendos: overview/bdrs/empresas/
        calendario)
        [v1.12, v1.13, v1.14, v1.15, v1.16, v1.17, v1.18]
  GET /api/webui/ticker/section/{category}     → 🏷️ Ticker category pane
        (acoes/bdr/etf/fii — the four ranking cards + the complete
        listing, EOD only) [v2.2.0.9]
  GET /api/webui/ticker/filters                → the 🔍 Busca dropdowns
        (instruments.db MktNm/SctyCtgyNm/SgmtNm distinct) [v2.2.0.9]
  GET /api/webui/ticker/search?q=&mkt=&ctgy=&sgmt=&limit= → the
        instruments catalog search [v2.2.0.9]
  GET /api/webui/company/{ticker}/candlestick?range=1A  → OHLCV + MAs (JSON)
  GET /api/webui/company/{ticker}/price-data → full price data (JSON)
  GET /api/webui/company/{ticker}/indicators → RSI/MACD/Stoch/OBV/ADX/CCI/W%R (JSON)
  GET /api/webui/company/{ticker}/volatility → Bollinger + rolling vol (JSON)
  GET /api/webui/company/{ticker}/volume     → volume/trades/contracts (JSON)
  GET /api/webui/company/{ticker}/fibonacci  → swings + setups (JSON)
  GET /api/webui/company/{ticker}/financials-overview   → Financeiro Visão Geral (JSON)
  GET /api/webui/company/{ticker}/financials-statements → Demonstrações (JSON)
  GET /api/webui/company/{ticker}/valuation-overview    → Valuation Visão Geral (JSON)
  GET /api/webui/company/{ticker}/valuation-multiples   → Valuation Múltiplos (JSON)
  GET /api/webui/company/{ticker}/valuation-intrinsic   → Valor Intrínseco (JSON)
  GET /api/webui/company/{ticker}/valuation-fundamentals→ Fundamentos (JSON)
  GET /api/webui/company/{ticker}/valuation-all         → Todas as métricas (JSON)
  GET /api/webui/company/{ticker}/proventos-overview    → Proventos Visão Geral (JSON)
  GET /api/webui/company/{ticker}/proventos-historico   → Proventos Histórico completo (JSON)
  GET /api/webui/company/{ticker}/proventos-anual       → Proventos Anual (JSON)
  GET /api/webui/company/{ticker}/backtest/meta         → Backtest form catalog (JSON) [v1.25; v1.28.1 — the Ferramentas tool's data]
  POST /api/webui/company/{ticker}/backtest/run         → run ONE parametrized scenario (JSON) [v1.25; v1.28.1 — the Ferramentas tool's data]
  GET /api/webui/company/{ticker}/governance/practices  → CGVN práticas + filtros (JSON) [v1.26]
  GET /api/webui/company/{ticker}/ipe/events           → IPE eventos facetados (JSON) [v1.26 fix 1 — its own tab]
  GET /api/webui/company/{ticker}/tab/{tab} → tab content (HTML fragment)
"""
from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse

from webui.adapters.registry import dispatch, has as adapter_has
from webui.i18n import negotiate_locale, t
from webui.services.company import CompanyService
from webui.services.home import HomeService
from webui.services.price import PriceService
from webui.services.financials import FinancialsService
from webui.services.valuation import ValuationService
from webui.services.proventos import ProventosService
from webui.services.backtest import BacktestService
from webui.services.governance import GovernanceService
from webui.services.ipe import IpeService
from webui.services.comparison import ComparisonService
from webui.services.screener import ScreenerService
from webui.services.tickers import TickersService
from webui.templating import templates
# [v1.22] ONE ticker definition (webui/validators.py).
from webui.validators import TICKER_PATTERN

router = APIRouter(prefix="/api/webui", tags=["webui-api"])

# [v1.7] Singletons via the adapters registry factory — the generic
# /sections/{key} dispatch path binds the SAME instances (one PriceService
# = one shared OHLCV cache, as intended since v1.5).
def _svc(cls):
    from webui.adapters.registry import service
    return service(cls)


_company_service = _svc(CompanyService)
_home_service = _svc(HomeService)
_price_service = _svc(PriceService)
_financials_service = _svc(FinancialsService)
_valuation_service = _svc(ValuationService)
_proventos_service = _svc(ProventosService)
_backtest_service = _svc(BacktestService)
_governance_service = _svc(GovernanceService)
_ipe_service = _svc(IpeService)
_comparison_service = _svc(ComparisonService)
_screener_service = _svc(ScreenerService)
# [v2.2.0.9] the 🏷️ Ticker page's data service (the registry singleton —
# its 30s section memo is shared by every request).
_tickers_service = _svc(TickersService)
# [v2.1.7] the Ferramentas → Correlação tool (ativos × macro).
from webui.services.correlacao import correlate as _correlate

# ── [WebUI v1.5] Ticker validation ──────────────────────────────────────────
# B3 symbols: letter + 3-5 alphanumerics + 1-2 digits + optional
# trailing letter (PETR4, BOVA11, UNIT11, AAPL34, B3SA3, A1MD34, …).
# [v1.22] The old letters-only stem rejected B3's own ticker (B3SA3)
# and BDRs — a digit in the stem is legal B3 symbology. Validated at
# the route boundary so garbage never reaches the engines, SQL LIKE
# patterns, Jinja contexts or client JS strings. FastAPI returns 422
# automatically on mismatch.
Ticker = Annotated[str, Path(pattern=TICKER_PATTERN)]

# [v1.7] Adapter key validation — "<family>:<sub>" (colon is a legal path
# character, RFC 3986). Checked BEFORE dispatch; unknown keys get a 404
# PT-BR plain-text message (same pattern as the tab route — never reflect
# the raw param into HTML).
_ADAPTER_KEY_RE = re.compile(r"^[a-z0-9_-]+:[a-z0-9_-]+$")

# Tabs with a rendered partial (historical is future work —
# company.html hides its button until it exists). [v1.6] proventos.
# [v1.8] options. [v1.9] shareholders. [v1.10] insiders.
# [v1.24] historical SHIPS (the 4-subtab Histórico tab).
# [v1.26] governance (Governança — CGVN only) + ipe (Informações
# Periódicas — the IPE event index, SPLIT into its own tab in
# v1.26 fix 1: "both provide info, but they are not supposed to be
# together, different purpose").
# [v1.28.1] backtest REMOVED — the simulator moved to the Ferramentas
# page (its own picker, ?b= deep link; "lets move backtest from
# companies to tools"). The /backtest/meta + /backtest/run endpoints
# stay — the tool calls them per selected ticker.
_ALLOWED_TABS = {"visao_geral", "valuation", "preco", "financials", "historical", "proventos", "options", "extra", "shareholders", "insiders", "governance", "ipe"}

# Shared range map (was duplicated ×2 and silently fell back to 1A on typos).
_RANGE_YEARS = {
    "1M": 1 / 12,   # ~30 days
    "3M": 0.25,     # ~91 days
    "6M": 0.5,      # ~183 days
    "1A": 1,        # 365 days
    "5A": 5,        # 1825 days
    "10A": 10,      # 3650 days
    "Tudo": 30,     # all available data
}


def _locale(request: Request) -> str:
    return negotiate_locale(
        query_lang=request.query_params.get("lang"),
        cookie_lang=request.cookies.get("webui_locale"),
        accept_header=request.headers.get("accept-language", ""),
    )


def _tr(request: Request):
    locale = _locale(request)
    return lambda key, **fmt: t(key, locale=locale, **fmt)


@router.get("/adapters")
def adapters_manifest():
    """[v1.28.12] The adapter registry's own manifest — the server's
    contract, self-describing.

    External review's finding (deepseek): the registry keys are the
    SERVER contract, but the client half lives as string literals in
    data-lazy attributes and app.js — a key rename breaks the UI
    SILENTLY (dispatch returns an error payload nobody requested).
    This endpoint serves the registry's own key/family/label/generic
    snapshot so (a) any consumer can validate its keys against the
    live server, (b) the standalone spin-off ships a self-describing
    API (SPINOFF.md §8 — the API surface), and (c) a key-drift test
    has a first-class source of truth to pin.
    """
    from webui.adapters import adapters_info
    return JSONResponse({"status": "ok", "count": len(adapters_info()),
                         "adapters": adapters_info()})


@router.get("/home")
def home_overview():
    """[v1.19] Painel landing page — one payload, one screen.

    [v1.28.3] THREE separate sets: the macro KPI cards
    (``kpis`` — home.kpis selects which catalog entries show and in
    what order; the Mercado families' options ride the catalog: CDI
    + Meta Selic [sgs], INPC [ddm-inflation], Poupança
    [ddm-poupanca]; per-KPI degradation) + the ticker KPI cards
    (``ticker_cards`` — one per home.ticker_kpis entry, ANY
    share-like instrument: ações, FIIs, ETFs, BDRs; close + signed
    day % + the 52-week range + the 52-week position + the day
    volume; the price wears the Ações 26-range palette pill) + the
    managed ranking cards (``cards`` — home.cards selects which
    boxes show and in what order; every row price pill'd) + the two
    catalogs (``kpi_catalog`` + ``card_catalog`` — the ⚙️ manage
    box's checkbox lists). Section-scoped degradation: each part
    fails alone with a PT-BR message naming its sync source.
    Rendered by loadHomeData() in app.js.

    [v1.28.3] The review round: (a) the KPI catalog completes
    the Mercado families — Selic/CDI/Meta Selic mercado (mês/12m)
    [ddm-juros] + IPCA/IGP-M/INPC — ano [ddm-inflation's
    year_acumulado] + Poupança — ano [ddm-poupanca's
    acumulado_no_ano]; (b) each ticker card carries ``spark`` — the
    trailing-52-week close series (≤40 points, series_52w) feeding
    the middle-third green line with the band-colored price tag; (c)
    the ranking rows STANDARDIZED — "ticker - extra info (peso/
    negócios/volume/name) - price (pill) - %" (the volumes card's
    cotação is the main value now, the volume rides the extra).
    """
    return JSONResponse(_home_service.overview())


@router.get("/home/layout")
def home_layout_only():
    """[v2.1.13.1] The ⚙️ Gerenciar Painel box's lightweight payload —
    the three catalogs + the resolved layout, NOTHING else.

    The v2.1.13 stall report: the box borrowed the FULL /api/webui/home
    payload for its catalogs, so a stuck home build (the round's
    b3-dividends self-heal) hung the ⚙️ box itself at "Carregando
    configurações…" — the ONE screen that could disable the offending
    card. This endpoint reads settings only (no quotes, no card bodies,
    no proventos walks): the box ALWAYS opens, stall or no stall."""
    return JSONResponse(_home_service.layout_payload())


@router.get("/search", response_class=HTMLResponse)
def search(request: Request, q: str = Query("")):
    """Ticker search — returns HTML fragment for HTMX swap."""
    results = _company_service.search(q)
    return templates.TemplateResponse(
        request,
        "partials/search_results.html",
        {"results": results, "t": _tr(request)},
    )


@router.get("/company/{ticker}/header", response_class=HTMLResponse)
def company_header_fragment(request: Request, ticker: Ticker):
    """Identity card — HTML fragment for HTMX swap (persistent header)."""
    header = _company_service.header(ticker.upper())
    return templates.TemplateResponse(
        request,
        "partials/identity_card.html",
        {"header": header, "t": _tr(request)},
    )


@router.get("/company/{ticker}/sections/{key}")
def company_sections(ticker: Ticker, key: str,
                     period: str = Query("annual"),
                     periods: int = Query(10),
                     maturity: str = Query(""),
                     view: str = Query("full")):
    """[v1.7] Generic subtab endpoint — dispatches ANY registered adapter.

    Key format "<family>:<sub>" (e.g. valuation:overview,
    proventos:anual, financials:demonstracoes). Params are passed through
    to the adapter (period/periods matter only for financials:
    demonstracoes; maturity only for the [v1.8] options chain/activity/iv
    subtabs; every other adapter ignores them).

    [v2.2.1.7] ``view`` joins the passthrough (deepseek's carried #1
    from the v2.2.1.5/v2.2.1.6 reviews: the WebUI client rides the
    DEDICATED /financials-overview?view= route, but the generic
    /sections/financials:overview endpoint ignored the param — any
    other consumer got the full build whatever it asked for). The
    financials:overview adapter forwards it to
    FinancialsService.overview (main/trajetoria/risco/full; anything
    else reads full).

    Unknown/malformed keys → 404 PT-BR plain text (never reflected into
    HTML). Registered keys: webui.adapters.registry.adapter_keys().
    """
    if not _ADAPTER_KEY_RE.match(key or "") or not adapter_has(key):
        return PlainTextResponse(
            f"Subtab '{key}' não encontrada.", status_code=404
        )
    data = dispatch(key, ticker.upper(), period=period, periods=periods,
                    maturity=maturity, view=view)
    return JSONResponse(data)


# ── [v2.0.7] THE EXPORT PAIR (the roadmap's Export items) ──────────────────

@router.get("/company/{ticker}/report")
def company_report(request: Request, ticker: Ticker):
    """[v2.0.7] "Download as HTML" on each company page — the roadmap's
    export item.

    A STANDALONE, self-contained HTML report (templates/reports/
    company_report.html — no shell, no JS, no external assets): the
    identity header + the Valuation Visão Geral KPIs + the full ratios
    table. The payloads are the SAME builders the panes dispatch (no
    second formatting path — the report can never disagree with the
    page). Content-Disposition makes the browser download it; the
    values are pre-formatted PT-BR strings exactly as displayed.
    """
    import datetime as _dt

    tk = ticker.upper()
    header = _company_service.header(tk)
    overview = dispatch("valuation:overview", tk) or {}
    allm = dispatch("valuation:all", tk) or {}
    # [v2.0.8] No empty report on a valuation error — the external
    # review's finding: the route used to render the standalone HTML
    # with default/empty KPIs whenever a builder came back with a
    # structured _error, so the download looked fine but said nothing.
    # The XLSX export's discipline (a plain PT-BR error response) now
    # applies here too.
    for payload in (overview, allm):
        if payload.get("_error"):
            return PlainTextResponse(
                f"Relatório indisponível: {payload['_error']}",
                status_code=503,
            )
    response = templates.TemplateResponse(
        request,
        "reports/company_report.html",
        {
            "header": header,
            "kpis": overview.get("kpis") or [],
            "groups": allm.get("groups") or [],
            "generated_at": _dt.datetime.now().strftime("%d/%m/%Y %H:%M"),
            "t": _tr(request),
        },
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{tk}-relatorio.html"')
    return response


@router.get("/company/{ticker}/export")
def company_export_xlsx(ticker: Ticker):
    """[v2.0.7] "Export to Excel — export ratios table to .xlsx" — the
    roadmap's other export item.

    The "Todas as métricas" groups become the "Métricas" sheet: Grupo /
    Métrica / Valor / Faixa / Chave. [v2.0.8] The external review
    round's rework (minimax + deepseek): (a) the Valor column carries
    NATIVE numeric cells now — the raw value + the spec's Excel number
    format via the house report_ops seam (the old export wrote
    everything as TEXT, so the column sorted "12,34" before "8,00" and
    couldn't be summed; non-numeric displays fall back to the
    pre-formatted PT-BR string); (b) the tooltip column carries each
    metric's formula explanation (the only place it lives besides the
    page); (c) the Chave column carries the machine name (what you'd
    type into another tool); (d) a "Visão Geral" sheet opens the
    workbook with the identity KPIs + the generation date; (e) the
    filename carries the date (the monthly download files become
    tellable apart). Faixa keeps the chip's range when the metric wears
    one, "-" otherwise.
    """
    import io
    import datetime as _dt

    tk = ticker.upper()
    data = dispatch("valuation:all", tk) or {}
    if data.get("_error"):
        return PlainTextResponse(
            f"Export indisponível: {data['_error']}", status_code=503
        )
    overview = dispatch("valuation:overview", tk) or {}
    if overview.get("_error"):
        return PlainTextResponse(
            f"Export indisponível: {overview['_error']}", status_code=503
        )

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from webui.ports import excel_format, is_numeric_spec

    wb = Workbook()
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="0D9488")

    # ── Sheet 1: the overview KPIs + the generation stamp ──
    ws0 = wb.active
    ws0.title = "Visão Geral"
    ws0.append([f"{tk} — métricas de valuation", ""])
    ws0["A1"].font = Font(bold=True, size=13)
    ws0.append([])
    ws0.append(["KPI", "Valor"])
    for c in ws0[3]:
        c.font = head_font
        c.fill = head_fill
    # [v2.0.9] The review round's finding: the workbook's FIRST sheet
    # was all text (the pre-formatted PT-BR strings) while the
    # Métricas sheet had gone numeric in v2.0.8. The overview KPIs now
    # carry value_num + spec (valuation_overview_v5) and this sheet
    # writes NATIVE numeric cells with the spec's Excel format.
    for k in overview.get("kpis") or []:
        ws0.append([k.get("label", ""), k.get("value", "")])
        if is_numeric_spec(k.get("spec")) and isinstance(
                k.get("value_num"), (int, float)) \
                and not isinstance(k.get("value_num"), bool):
            cell = ws0.cell(row=ws0.max_row, column=2)
            cell.value = float(k["value_num"])
            cell.number_format = excel_format(k["spec"])
    ws0.append([])
    ws0.append(["Gerado em", _dt.datetime.now().strftime("%d/%m/%Y %H:%M")])
    for col, width in ((1, 34), (2, 22)):
        ws0.column_dimensions[get_column_letter(col)].width = width

    # ── Sheet 2: the ratios table, numeric where the spec allows ──
    # [v2.1.0] the 🧮-drilldown column is GONE (the user's call: the
    # Como-se-lê column already carries the same formula tooltip — the
    # drilldown was its duplicate; the export keeps one column).
    ws = wb.create_sheet("Métricas")
    ws.append(["Grupo", "Métrica", "Valor", "Faixa", "Chave",
               "Como se lê"])
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
    for g in data.get("groups") or []:
        for m in g.get("metrics") or []:
            chip = m.get("chip") or {}
            spec = m.get("spec")
            row = [
                g.get("name", ""),
                m.get("label", ""),
                m.get("value", ""),
                chip.get("range") or "-",
                m.get("key", ""),
                m.get("tooltip", ""),
            ]
            ws.append(row)
            # [v2.0.8] Native numeric cell: the RAW value with the
            # spec's Excel number format (a pt-BR Excel renders 5,79%
            # from a "pct" fraction, R$ 1.234,56 from a "num").
            if is_numeric_spec(spec) and isinstance(
                    m.get("value_num"), (int, float)) \
                    and not isinstance(m.get("value_num"), bool):
                cell = ws.cell(row=ws.max_row, column=3)
                cell.value = float(m["value_num"])
                cell.number_format = excel_format(spec)
    for col, width in ((1, 22), (2, 40), (3, 18), (4, 34), (5, 22), (6, 60)):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for row in ws.iter_rows(min_row=2):
        row[2].alignment = Alignment(horizontal="right")

    # ── Sheet 3: the Histórico 5A percentis (the review round's ranked
    # suggestion — "is it cheap vs its OWN history?", the one table
    # the workbook didn't carry) ──
    try:
        hist = dispatch("historical:overview", tk) or {}
        heat = next((s for s in (hist.get("sections") or [])
                     if s.get("type") == "heatmap" and s.get("rows")), None)
        if heat:
            wh = wb.create_sheet("Histórico 5A")
            wh.append(["Métrica", "Atual", "Mín 5A", "25º", "Mediana 5A",
                       "75º", "Máx 5A", "Percentil", "Leitura"])
            for c in wh[1]:
                c.font = head_font
                c.fill = head_fill
            for row in heat["rows"]:
                # [v2.0.10] Numeric cells write NUMBERS (minimax 2: the
                # whole sheet used to ship as TEXT — "8,10" sorted after
                # "22,94" and nothing could be summed or charted, the
                # exact defect the v2.0.8 round fixed in Visão Geral
                # and v2.0.9 reintroduced one sheet later). value_num +
                # spec ride the heatmap cells (historical.py); text-only
                # cells (labels, percentile, reading) stay strings.
                cells: list[Any] = []
                for c in row:
                    if isinstance(c, dict) and c.get("value_num") is not None:
                        cells.append(float(c["value_num"]))
                    elif isinstance(c, dict):
                        cells.append(c.get("text", ""))
                    else:
                        cells.append("" if c is None else str(c))
                wh.append(cells)
            # the numeric columns carry their number format (the metrics
            # sheet's own excel_format contract) — the spec rides each
            # heatmap cell; the Atual cell's spec covers its row.
            for r_i in range(2, wh.max_row + 1):
                hrow = heat["rows"][r_i - 2]
                row_spec = None
                for hc in hrow:
                    if isinstance(hc, dict) and hc.get("spec"):
                        row_spec = hc["spec"]
                        break
                for col in (2, 3, 4, 5, 6, 7):
                    cell = wh.cell(row=r_i, column=col)
                    if isinstance(cell.value, (int, float)):
                        hc = hrow[col - 1] if col - 1 < len(hrow) else None
                        spec = (hc.get("spec") if isinstance(hc, dict)
                                else None) or row_spec
                        fmt = excel_format(spec) if spec else None
                        if fmt:
                            cell.number_format = fmt
                        cell.alignment = Alignment(horizontal="right")
            for col, width in ((1, 28), (2, 12), (3, 10), (4, 10),
                               (5, 12), (6, 10), (7, 10), (8, 10), (9, 26)):
                wh.column_dimensions[get_column_letter(col)].width = width
            wh.freeze_panes = "A2"
    except Exception:
        pass    # the export never dies on the optional third sheet

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    from fastapi.responses import StreamingResponse
    stamp = _dt.date.today().isoformat()
    return StreamingResponse(
        buf,
        media_type=(
            "application/vnd.openxmlformats-officedocument"
            ".spreadsheetml.sheet"),
        headers={
            "Content-Disposition":
                f'attachment; filename="{tk}-metricas-{stamp}.xlsx"',
        },
    )


@router.get("/macro/sections/{key}")
def macro_sections(key: str):
    """[v1.11] Generic macro subtab endpoint — ticker-less dispatch.

    Same shape as the company /sections/{key} endpoint, minus the ticker:
    macro:* adapters build market-wide payloads (BCB SGS + Focus). Key
    format "macro:<sub>" (overview/juros/inflacao/cambio/atividade/
    retorno_real/focus/curva). Unknown/malformed keys → 404 PT-BR plain
    text (never reflected into HTML).
    """
    if not _ADAPTER_KEY_RE.match(key or "") or not adapter_has(key):
        return PlainTextResponse(
            f"Subtab '{key}' não encontrada.", status_code=404
        )
    data = dispatch(key)
    return JSONResponse(data)


@router.get("/mercado/sections/{key}")
def mercado_sections(key: str):
    """[v1.12] Generic mercado subtab endpoint — ticker-less dispatch.

    Same shape as the macro /sections/{key} endpoint: mercado page
    families build market-wide payloads (DDM — market data sources).
    Key format "<family>:<sub>" (v1.12: focus:overview/inflacao/
    atividade/juros/cambio/externo/fiscal; v1.13: fluxo:overview/mensal/
    anual/por_investidor; v1.15: inflacao:overview/igpm/ipca/inpc).
    Unknown/malformed keys → 404 PT-BR plain text (never reflected
    into HTML).
    """
    if not _ADAPTER_KEY_RE.match(key or "") or not adapter_has(key):
        return PlainTextResponse(
            f"Subtab '{key}' não encontrada.", status_code=404
        )
    data = dispatch(key)
    return JSONResponse(data)


@router.get("/tools/comparison")
def tools_comparison(tickers: str = Query("")):
    """[v1.27] Comparação — the first Ferramentas tool.

    The online-shop side-by-side: one column per company (2-4), metric
    rows grouped by theme (Mercado/Valuation/Rentabilidade/Crescimento/
    Dividendos/Endividamento/Demonstrativos), the BEST value per row
    ranked server-side, leader KPI cards, a normalized radar + grouped
    bars and the raw 5Y month-end closes for the client-side base-100
    performance chart. Payload-cached on the composite fingerprint of
    every compared ticker (the v1.26.1 webui_payloads foundation).
    Validation errors (fewer than 2, more than 4, bad ticker shape)
    return the canonical {"status": "error", "error": …} payload.
    """
    # [v2.0.8] A validation error answers HTTP 400 (a client error, not
    # a successful comparison — the external review's convention
    # finding; the rest of /api/webui already answers 404/422).
    data = _comparison_service.compare(tickers)
    status = 400 if data.get("status") == "error" else 200
    return JSONResponse(data, status_code=status)


@router.get("/tools/comparison/search")
def tools_comparison_search(q: str = Query("")):
    """[v1.27] JSON ticker search for the comparison picker.

    Same bridge-DB search as the top bar's HTMX /search, but JSON (the
    picker renders its own dropdown; the top bar keeps its HTML
    fragment).
    """
    return JSONResponse({"results": _company_service.search(q, limit=8)})


@router.get("/tools/screener")
def tools_screener(ticker: str = Query("")):
    """[v1.28] Screener — the Ferramentas tab's second tool.

    ONE ticker screened against its whole SECTOR: the peer table (one
    class per company, P/L cheapest-first, the subject highlighted) +
    the sector MEDIANS (KPI row and the Meu Valor × Mediana verdict
    table — cheap/expensive for multiples and leverage, above/below for
    quality) + the P/L and ROE position charts with the median line +
    the subject's two-resolution price history for the Cotação Histórica
    card. Payload-cached on the composite fingerprint of EVERY sector
    company plus the peer list (the v1.26.1 webui_payloads foundation).
    Validation errors (missing/bad ticker) return the canonical
    {"status": "error", "error": …} payload.

    [v1.28.4] The verdict rows also carry the subject's POSITION per
    metric inside the sector (pos_rank/pos_of/pos_fmt — "P/L: 12º de
    38").
    """
    # [v2.0.8] The same convention fix as the comparison endpoint.
    data = _screener_service.screen(ticker)
    status = 400 if data.get("status") == "error" else 200
    return JSONResponse(data, status_code=status)


@router.get("/tools/comparison/medians")
def tools_comparison_medians(ticker: str = Query("")):
    """[v1.28.4] The Comparação's Mediana do Setor column.

    One payload per REFERENCE ticker (the first compared company): the
    sector resolved from it, every company fetched with the same
    engines the comparison grid reads, and ONE median per comparison
    row metric (positive-only rows median positive values only). The
    column fills progressively — the grid renders immediately from the
    fast comparison payload, this endpoint's answer lands in the
    Mediana cells when it's ready (the first build of a big sector
    computes every company and can take minutes; the payload is cached
    on the sector's composite fingerprint, so it happens ONCE — every
    later comparison rides ⚡).
    Validation errors return the canonical
    {"status": "error", "error": …} payload.
    """
    return JSONResponse(_screener_service.sector_medians(ticker))


# [v2.1.7] Correlação — the ativos × macro correlation matrix (the
# Ferramentas tool's own endpoint; the payload rides its own
# webui_payloads cache on the tickers+window+sources fingerprint).
# [v2.1.8] ONE ticker is enough (the user's ask) — the macro columns
# are the point; 5A is truly 5 years.
@router.get("/tools/correlacao")
def tools_correlacao(tickers: str = Query(""), window: int = Query(2)):
    """Pearson over monthly returns: the picked tickers × each other
    × the macro series the SGS sync carries (Selic · CDI · IPCA ·
    IGP-M · USD/BRL · EUR/BRL), windows 1A/2A/3A/5A (1-4 tickers).
    Validation errors (zero tickers, bad shape) answer the canonical
    {"status": "error", …} payload.
    """
    data = _correlate([t for t in (tickers or "").split(",") if t],
                      window=window)
    status = 400 if data.get("status") == "error" else 200
    return JSONResponse(data, status_code=status)


# ── [v2.2.0.9] 🏷️ Ticker — the page's three dedicated endpoints (the
# service never raises; every miss is a PT-BR payload, so the routes are
# thin delegates — the dedicated-route pattern the tools endpoints use).
@router.get("/ticker/section/{category}")
def ticker_section(category: str, request: Request,
                   sub: str = Query("")):
    """One category pane: the four ranking cards + the complete listing.

    ``category`` ∈ {acoes, bdr, etf, fii} — the Painel's own universe
    slices (bdi 2/12/14; BDR by the shared suffix predicate), EOD
    cotahist only (every row ``live: False`` — the page's no-live
    contract: hundreds of listed rows must never stress the quote
    chain). Unknown categories → 404 PT-BR plain text (the mercado
    sections endpoint's own convention — never reflected into HTML).

    [v2.2.1.0] ``extra`` is the non-common family (the user's ask:
    "make an Extra subtab in 🏷️Tickers") — a ``?sub=`` subtab picks
    the bucket (stock futures / receipts / rights / warrants / block
    trading; the five-bucket contract the TickersService's
    extra_section owns).
    """
    if category == "extra":
        return JSONResponse(_tickers_service.extra_section(sub=sub))
    if category not in ("acoes", "bdr", "etf", "fii"):
        return PlainTextResponse(
            f"Categoria '{category}' não encontrada.", status_code=404
        )
    return JSONResponse(_tickers_service.section(category))


@router.get("/ticker/filters")
def ticker_filters():
    """The 🔍 Busca pane's dropdowns — the instruments table's own
    MktNm / SctyCtgyNm / SgmtNm distinct values (a missing DB answers
    the empty sets + the PT-BR note naming the b3-api-instruments
    source; the pane still renders its "(todos)" defaults)."""
    return JSONResponse(_tickers_service.filters())


@router.get("/ticker/search")
def ticker_search(q: str = Query(""), mkt: str = Query(""),
                  ctgy: str = Query(""), sgmt: str = Query(""),
                  limit: int = Query(200)):
    """The instruments catalog search — Instruments.db by ticker or
    company name (LIKE, wildcards escaped) + the exact dropdown filters
    (MktNm / SctyCtgyNm / SgmtNm), ORDER BY TckrSymb, ``limit`` clamped
    1..200 server-side. Results can be more than companies — options,
    forwards, every instrument the sync carried (the columns are
    dynamic; the payload names the ones it answered). An empty q with
    no filter answers the EMPTY rows (never a table dump)."""
    return JSONResponse(_tickers_service.search(q=q, mkt=mkt, ctgy=ctgy,
                                                 sgmt=sgmt, limit=limit))


def _range_years(range_: str) -> float:
    """Validated range → years. Raises ValueError on unknown range keys."""
    if range_ not in _RANGE_YEARS:
        raise ValueError(f"range inválido: {range_}")
    return _RANGE_YEARS[range_]


@router.get("/company/{ticker}/candlestick")
def company_candlestick(ticker: Ticker, range_: str = Query("1A", alias="range")):
    """OHLCV + moving averages — JSON for the candlestick chart."""
    try:
        years = _range_years(range_)
    except ValueError as e:
        return JSONResponse({"_error": str(e)})
    data = _price_service.ohlcv_with_mas(ticker.upper(), years=years)
    return JSONResponse(data)


@router.get("/company/{ticker}/price-data")
def company_price_data(ticker: Ticker):
    """Full price data — JSON for the Preço tab (snapshot, returns, histogram)."""
    data = _price_service.price_data(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/indicators")
def company_indicators(ticker: Ticker):
    """Technical indicators — JSON for the Indicadores subtab."""
    data = _price_service.indicators(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/volatility")
def company_volatility(ticker: Ticker):
    """Volatility data — JSON for the Volatilidade subtab."""
    data = _price_service.volatility(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/volume")
def company_volume(ticker: Ticker):
    """Volume data — JSON for the Volume subtab."""
    data = _price_service.volume(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/fibonacci")
def company_fibonacci(ticker: Ticker):
    """Fibonacci data — JSON for the Fibonacci subtab."""
    data = _price_service.fibonacci(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/financials-overview")
def company_financials_overview(
    ticker: Ticker,
    view: str = Query("main"),
    retry: int = Query(0),
):
    """Financials overview data — annual + quarterly + ratios + risk metrics.

    [v2.2.1.5] ``?view=`` scopes the build to the subtab that asks
    (main · trajetoria · risco · full — anything else reads main): each
    view builds and payload-caches only its own sections.

    [v2.2.1.9] the DEFAULT reads main (the roadmap's "no URL answers
    with a minutes-long surprise build" item — the v2.2.1.8 pipeline
    review's A6): a bare bookmark used to pay the whole one-payload
    legacy walk; nothing in the client asks full anymore, and ``full``
    stays explicitly opt-in for any external consumer.

    [v2.2.1.10] ``?retry=1`` rides the pane's RETRY button: a fresh
    background-build failure answers _error to every poller for a
    short grace window (the consume-on-read fix — a second pane must
    see the SAME error, not spin), and the retry's force re-kicks the
    build immediately instead of waiting the window out.
    """
    data = _financials_service.overview(
        ticker.upper(),
        view=view if view in ("main", "trajetoria", "risco", "full")
        else "main",
        force=bool(retry))
    return JSONResponse(data)


@router.get("/company/{ticker}/financials-statements")
def company_financials_statements(
    ticker: Ticker,
    period: str = Query("annual"),
    periods: int = Query(10),
):
    """Financial statements — ALL 5 (BPA/BPP/DRE/DFC/DVA) in ONE payload."""
    data = _financials_service.statements(ticker.upper(), period=period, periods=periods)
    return JSONResponse(data)


@router.get("/company/{ticker}/valuation-overview")
def company_valuation_overview(ticker: Ticker):
    """[WebUI v1.4] Valuation Visão Geral — KPIs + heatmap + radar + blocks."""
    data = _valuation_service.overview(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/valuation-multiples")
def company_valuation_multiples(ticker: Ticker):
    """[WebUI v1.4] Valuation Múltiplos — grouped tables + comparativo + 5Y history."""
    data = _valuation_service.multiples(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/valuation-intrinsic")
def company_valuation_intrinsic(ticker: Ticker):
    """[WebUI v1.4] Valuation Valor Intrínseco — DCF + TIR + sensitivity."""
    data = _valuation_service.intrinsic(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/valuation-fundamentals")
def company_valuation_fundamentals(ticker: Ticker):
    """[WebUI v1.4] Valuation Fundamentos — rentabilidade, liquidez, alavancagem."""
    data = _valuation_service.fundamentals(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/valuation-all")
def company_valuation_all(ticker: Ticker):
    """[WebUI v1.4] Valuation Todas as métricas — every ratio grouped by category."""
    data = _valuation_service.all_metrics(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/proventos-overview")
def company_proventos_overview(ticker: Ticker):
    """[WebUI v1.6] Proventos Visão Geral — KPIs + resumo + charts."""
    data = _proventos_service.overview(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/proventos-historico")
def company_proventos_historico(ticker: Ticker):
    """[WebUI v1.6] Proventos Histórico — complete event list + corporate actions."""
    data = _proventos_service.historico(ticker.upper())
    return JSONResponse(data)


@router.get("/company/{ticker}/proventos-anual")
def company_proventos_anual(ticker: Ticker):
    """[WebUI v1.6] Proventos Anual — per-year aggregation + DVA declarado."""
    data = _proventos_service.anual(ticker.upper())
    return JSONResponse(data)


# ── [v1.25] Backtest — the interactive simulator ─────────────────────────────
# [v1.28.1] The company TAB is gone (the simulator lives in the
# Ferramentas page now — its own picker, ?b= deep link: "lets move
# backtest from companies to tools"); BOTH endpoints stay — they are
# per-ticker by design and the tool calls them for whichever ticker
# the user picks.

@router.get("/company/{ticker}/backtest/meta")
def company_backtest_meta(ticker: Ticker):
    """[v1.25] The Backtest form catalog — strategies (with their
    parametrizable entry/exit conditions), the ticker's price range and
    the engine defaults. One fetch primes the whole form."""
    data = _backtest_service.meta(ticker.upper())
    return JSONResponse(data)


@router.post("/company/{ticker}/backtest/run")
async def company_backtest_run(request: Request, ticker: Ticker):
    """[v1.25] Run ONE parametrized scenario → full interactive payload
    (KPIs, equity × buy&hold, drawdown, price-with-markers, trade log).

    The body MUST be application/json (the v1.22 CSRF rule — a
    cross-site text/plain POST must not parse). The handler stays async
    only to await the body; the engine (SQLite scans + the signal
    precompute) runs via run_in_threadpool so the event loop never
    blocks on a 10-year backtest.
    """
    from starlette.concurrency import run_in_threadpool
    if "application/json" not in (request.headers.get("content-type")
                                   or "").lower():
        return JSONResponse({"_error": "Corpo inválido — esperado um objeto JSON."},
                            status_code=400)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"_error": "Corpo inválido — esperado um objeto JSON."},
                            status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"_error": "Corpo inválido — esperado um objeto JSON."},
                            status_code=400)
    data = await run_in_threadpool(_backtest_service.run, ticker.upper(), body)
    status = 400 if (data.get("_error") and data.get("status") != "ok") else 200
    return JSONResponse(data, status_code=status)


# ── [v1.26] Governança (CGVN) + Informações Periódicas (IPE, its own tab since v1.26 fix 1) ───────────────────────

@router.get("/company/{ticker}/governance/practices")
def company_governance_practices(
    ticker: Ticker,
    data_ref: str = Query(""),
    capitulo: str = Query(""),
    adotada: str = Query(""),
    q: str = Query(""),
):
    """[v1.26] The Práticas subtab (Governança tab) — the CGVN
    54-practice table for ONE filing (data_ref; default = latest) with
    server-side Capítulo/Situação/busca filters, plus the filings list
    for the Exercício select. The Visão Geral subtab goes through the
    generic /sections/governance:overview endpoint (registry)."""
    data = _governance_service.practices(
        ticker.upper(), data_ref=data_ref, capitulo=capitulo,
        adotada=adotada, q=q)
    return JSONResponse(data)


@router.get("/company/{ticker}/ipe/events")
def company_ipe_events(
    ticker: Ticker,
    categoria: str = Query(""),
    tipo: str = Query(""),
    especie: str = Query(""),
    ano: str = Query(""),
    q: str = Query(""),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
):
    """[v1.26 fix 1] The Informações Periódicas tab — ONE faceted page
    of the ticker's IPE events (moved from /governance/events when the
    tab was SPLIT: CGVN = self-assessment, IPE = filed events —
    different purposes). Exact-match categoria/tipo/especie (the
    sentinel __none__ selects the empty value), ano, keyword,
    pagination; the response carries the four cascading facet lists
    (each respects every filter except its own field; anos
    CHRONOLOGICAL, newest first — the count-ordered select the user
    reported, fixed)."""
    data = _ipe_service.events(
        ticker.upper(), categoria=categoria, tipo=tipo, especie=especie,
        ano=ano, q=q, page=page, per_page=per_page)
    return JSONResponse(data)


@router.get("/company/{ticker}/tab/{tab}", response_class=HTMLResponse)
def company_tab_fragment(request: Request, ticker: Ticker, tab: str,
                         sub: str = ""):
    """Tab content — HTML fragment for HTMX swap.

    [WebUI v1.5] `tab` is validated against the allow-list; unknown tabs
    get a 404 PLAIN-TEXT PT-BR message. The old fallback interpolated the
    raw path param into HTMLResponse — reflected XSS
    (/tab/%3Cimg%20src%3Dx%20onerror%3D…%3E executed).

    [WebUI 2.0.1] `?sub=` — the subtab deep link's initial subtab (the
    URL contract: /webui/company/PETR4/valuation/fundamentos fetches
    this fragment with sub=fundamentals). Validated against nav.py's
    catalog (the tab's registered subtabs); an unknown/blank sub falls
    back to the partial's default — never a 404 (a stale link must still
    render the tab). The partials render their Alpine x-data + the
    data-subtab boot attribute from it; app.js's bootCompanyTabs() then
    loads the ACTIVE subtab's pane (not always the old hardcoded first).
    """
    if tab not in _ALLOWED_TABS:
        return PlainTextResponse(
            f"Aba '{tab}' não implementada.", status_code=404
        )
    tr = _tr(request)
    ticker = ticker.upper()
    # [WebUI 2.0.1] Resolve + validate the initial subtab (nav.py — the
    # ONE home; unknown/blank → "" → the partial's own default).
    from webui.nav import company_sub_from_slug
    sub_id = ""
    if sub:
        entry = company_sub_from_slug(tab, sub)
        sub_id = entry["id"] if entry else ""
    ctx = {"ticker": ticker, "t": tr, "subtab": sub_id}
    if tab == "visao_geral":
        header = _company_service.header(ticker)
        ctx["header"] = header
        return templates.TemplateResponse(
            request,
            "partials/tab_visao_geral.html",
            ctx,
        )
    elif tab == "valuation":
        # [WebUI v1.4] Shell only — subtabs fetch their own JSON endpoints
        # lazily (valuation-overview/-multiples/-intrinsic/-fundamentals/-all).
        return templates.TemplateResponse(
            request,
            "partials/tab_valuation.html",
            ctx,
        )
    elif tab == "preco":
        return templates.TemplateResponse(
            request,
            "partials/tab_preco.html",
            ctx,
        )
    elif tab == "historical":
        # [v1.24] Shell only — subtabs fetch through the generic
        # /sections/historical:<sub> endpoint (overview/valuation/
        # profitability/leverage — the 9 static-dashboard tabs
        # reshaped into 4, charts side by side).
        return templates.TemplateResponse(
            request,
            "partials/tab_historical.html",
            ctx,
        )
    elif tab == "proventos":
        # [WebUI v1.6] Shell only — subtabs fetch their own JSON endpoints
        # lazily (proventos-overview/-historico/-anual).
        return templates.TemplateResponse(
            request,
            "partials/tab_proventos.html",
            ctx,
        )
    elif tab == "governance":
        # [v1.26] Governança — CGVN only (Código de Melhores Práticas:
        # score/práticas/evolução). Visão Geral loads through the generic
        # /sections/governance:overview endpoint; Práticas has its
        # dedicated endpoint (filters are interactive state — the
        # proventos:historico precedent).
        return templates.TemplateResponse(
            request,
            "partials/tab_governance.html",
            ctx,
        )
    elif tab == "ipe":
        # [v1.26 fix 1] Informações Periódicas — the IPE event index in
        # its OWN tab (split from Governança: different purpose — what
        # the company FILED, not how it self-assesses). No subtabs: the
        # faceted explorer pane boots on afterSettle (initIpeTab).
        return templates.TemplateResponse(
            request,
            "partials/tab_ipe.html",
            ctx,
        )
    elif tab == "options":
        # [WebUI v1.8] Shell only — subtabs fetch through the generic
        # /sections/options:<sub> endpoint (overview/chain/activity/iv/
        # positions), chain/activity/iv with a maturity passthrough.
        return templates.TemplateResponse(
            request,
            "partials/tab_options.html",
            ctx,
        )
    elif tab == "extra":
        # [v2.2.1.0] Extra — the NON-COMMON instruments tab (stock
        # futures / receipts / rights / warrants / block trading — the
        # B3 instruments catalog's SctyCtgyNm + the 'Equity Block
        # Trading Lot' SgmtNm case). Shell only — the five panes fetch
        # through the generic /sections/extra:<sub> endpoint.
        return templates.TemplateResponse(
            request,
            "partials/tab_extra.html",
            ctx,
        )
    elif tab == "shareholders":
        # [WebUI v1.9] Shell only — subtabs fetch through the generic
        # /sections/shareholders:<sub> endpoint (overview/holders/
        # free_float/equity).
        return templates.TemplateResponse(
            request,
            "partials/tab_shareholders.html",
            ctx,
        )
    elif tab == "insiders":
        # [WebUI v1.10] Shell only — subtabs fetch through the generic
        # /sections/insiders:<sub> endpoint (overview/transactions/
        # by_role/monthly).
        return templates.TemplateResponse(
            request,
            "partials/tab_insiders.html",
            ctx,
        )
    else:  # financials
        return templates.TemplateResponse(
            request,
            "partials/tab_financials.html",
            ctx,
        )
