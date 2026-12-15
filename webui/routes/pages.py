"""webui/routes/pages.py — HTML page routes (Jinja2 server-rendered).

[WebUI v1] Returns full HTML pages. HTMX swaps fragments via the /api/webui/*
endpoints in api.py.

[WebUI v1.5] HARDENING:
  - active_tab is now set for EVERY page (dashboard/macro/sync/settings) —
    the sidebar never highlighted the current page before. Company pages
    validate the tab path segment (unknown → redirect to visao_geral).
  - The dead eager header() calls are GONE: company_overview/company_tab
    used to compute the full company header (FCA/CAD/COTAHIST/B3 queries)
    and pass it into a context company.html never rendered — every page
    load paid the cost twice for nothing. The identity card fetches its
    own fragment via HTMX.
  - Handlers are plain `def` (threadpool) — see api.py.
  - One shared Jinja env from webui/templating.py (was CWD-relative ×2).

[WebUI 2.0.1] THE URL CONTRACT — every tab/subtab/family became a real
URL (the user's ask, their examples: /webui/company/PETR4/financeiro and
/webui/company/PETR4/valuation/fundamentos; slugs are label-folded ASCII
— no ç/é). The slug → internal-id resolution + the alias redirects
live in webui/nav.py (the ONE home); these routes render the SAME page
shells with the initial tab/subtab context (data attributes the JS
boots read — the fragment endpoints/JS loaders keep their stable
underscore ids):

  GET /webui/company/{ticker}                       → Visão Geral (the root)
  GET /webui/company/{ticker}/{tab}                  → tab (slug or legacy id)
  GET /webui/company/{ticker}/{tab}/{sub}           → tab + subtab
  GET /webui/mercado[/{family}[/{sub}]]             → family + subtab
  GET /webui/ticker[/{family}]                      → Ticker families [v2.2.0.9]
  GET /webui/macro[/{sub}]                           → macro subtab
  GET /webui/tools[/{tool}]                          → Ferramentas tool
  GET /webui/carteira[/usuario/{id}|/conta/{id}]    → carteira level

Unknown slugs redirect to the page root (never a 404 — a typo must land
somewhere usable); legacy pre-2.0.1 ids (financials, options, ipe, …)
302 to the canonical slug so old bookmarks keep working.

Routes:
  GET /webui                      → dashboard (home, no ticker)
  GET /webui/company/{ticker}     → company overview
  GET /webui/macro                → macro page
  GET /webui/mercado              → mercado page (DDM dashboards) [v1.12]
  GET /webui/carteira             → carteira (portfolio) page [v1.21]
  GET /webui/sync                 → sync status page
  GET /webui/settings             → settings page
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from webui.i18n import negotiate_locale, t
from webui.nav import (
    company_href,
    company_sub_from_slug,
    company_tab_from_slug,
    drawer_tabs,
    macro_sub_from_slug,
    mercado_family_from_slug,
    mercado_sub_from_slug,
    nav_tabs,
    ticker_family_from_slug,
    tool_from_slug,
)
from webui.services.settings import UI_ACCENTS, settings_service
from webui.theme import available_themes, render_all_themes_css
from webui.templating import templates

from typing import Any

router = APIRouter(prefix="/webui", tags=["webui-pages"])


def _ctx(request: Request, **extra) -> dict:
    """Build the Jinja2 context with i18n + theme + request.

    [WebUI 2.0] ``nav_tabs`` — the top tab bar's render-ready list
    (order + visibility from the ``ui.tabs`` setting, the SD.Next
    ``ui_tab_reorder`` port; the tab ids live in webui/nav.py, the ONE
    home — the setting's default rides the same list so the two can
    never drift). Every page passes its own ``active_tab`` through
    ``extra`` — same convention as before, the sidebar just became a
    tab bar.
    """
    locale = negotiate_locale(
        query_lang=request.query_params.get("lang"),
        cookie_lang=request.cookies.get("webui_locale"),
        accept_header=request.headers.get("accept-language", ""),
    )
    theme = request.cookies.get("webui_theme", "dark")
    # [v2.0.7] The accent (roadmap's "theme accent color") — cookie-backed
    # like ui.theme; base.html ships it as <html data-accent> and app.css's
    # [data-accent] blocks override the brand/accent primitives per theme.
    accent = request.cookies.get("webui_accent", "teal")
    if accent not in UI_ACCENTS:      # [v2.0.8] the shared tuple
        accent = "teal"
    ctx = {
        "request": request,
        "locale": locale,
        "theme": theme,
        "accent": accent,
        "themes": available_themes(),
        # [v2.0.9] The accent's own dropdown entries — the 🎨 switcher
        # carries them beside the themes (the user looked for the
        # accent exactly there: "when i change theme…"); base.html's
        # onclick sets the webui_accent cookie + reloads, the same
        # pattern the theme entries ride.
        "accents": [
            {"id": a, "name": n} for a, n in (
                ("teal", "Turquesa"),
                ("blue", "Azul"),
                ("violet", "Violeta"),
                ("orange", "Laranja"),
            ) if a in UI_ACCENTS
        ],
        "theme_css": render_all_themes_css(),
        "t": lambda key, **fmt: t(key, locale=locale, **fmt),
        "_": lambda key, **fmt: t(key, locale=locale, **fmt),
    }
    active = extra.get("active_tab", "")
    ctx["nav_tabs"] = nav_tabs(
        active, settings_service().get("ui.tabs"))
    # [v2.2.1.6] the ☰ drawer's own six; [v2.2.1.7] it rides the
    # ui.tabs setting now (the header's tab bar left — the drawer is
    # the primary navigation and carries the configured order/
    # visibility).
    ctx["drawer_tabs"] = drawer_tabs(
        active, settings_service().get("ui.tabs"))
    ctx.update(extra)
    return ctx


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    """Home dashboard — market overview, no ticker required.

    [v1.19] The landing redesign: the sync table that used to open the
    page and the hardcoded company suggestions are GONE — the page now
    summarizes Brazil in one screen (BCB SGS KPI row + 5 ranked ticker
    cards, every row a link into the company page; see
    webui/services/home.py). Diagnostics moved to the very bottom: the
    pre-flight banner + a compact collapsed sync box (the full panel
    stays on the Sync page).
    """
    return templates.TemplateResponse(
        request, "pages/dashboard.html", _ctx(request, active_tab="dashboard"),
    )


# [v2.2.1.0] The per-ticker capabilities memo — {ticker: (monotonic_ts,
# caps)}; a tiny instance-level TTL cache so the tab bar's probes never
# own the company-page request (5 minutes, cleared on every write).
# [v2.2.1.2] THE KEY GAINS THE DATA-ROOT SIGNATURE (openai — a
# WEBUI_DATA_ROOT switch could serve the previous root's visibility for
# up to five minutes; the sig rides the key AND the entry, so a root
# switch re-probes immediately).
_CAPS_MEMO: dict[str, tuple[float, str, dict[str, bool]]] = {}


def _caps_sig() -> str:
    """The memo's data-root signature (an unreadable root answers "")."""
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


def _company_caps(ticker: str) -> dict[str, bool]:
    """[v2.2.1.0] The honest-visibility probes (the user's rule: the
    not-common tabs — Proventos, Opções, Extra — hide ONLY when there
    is no data AND no saved history; the deep links stay live either
    way, a bookmark never 404s).

    Cheap COUNT/EXISTS probes, memoized per ticker for 5 minutes (the
    tab bar renders on every company page; the probes must never own
    the request): Proventos reads the B3 dividends DB + the DDM agenda
    (the two sources the tab itself merges); Opções reads the
    cotahist derivatives chain (the underlying root); Extra reads the
    ExtraService capabilities (the five non-common buckets).
    """
    import time as _time
    tk = (ticker or "").strip().upper()
    now = _time.monotonic()
    sig = _caps_sig()
    hit = _CAPS_MEMO.get(tk)
    if hit and now - hit[0] < 300 and hit[1] == sig:
        return hit[2]
    caps = {"has_proventos": False, "has_options": False,
            "has_extra": False}
    try:
        from data_sources.b3.dividends.catalog import \
            connect as _b3div
        conn = _b3div(read_only=True)
        n = conn.execute(
            "SELECT (SELECT COUNT(*) FROM cash_dividends WHERE ticker=?)"
            " + (SELECT COUNT(*) FROM subscriptions WHERE ticker=?)"
            " + (SELECT COUNT(*) FROM stock_dividends WHERE ticker=?)",
            (tk, tk, tk)).fetchone()[0]
        conn.close()
        if not n:
            from data_sources.ddm.dividends.catalog import \
                connect as _ddm
            conn = _ddm(read_only=True)
            n = conn.execute(
                "SELECT COUNT(*) FROM dividends WHERE ticker=?",
                (tk,)).fetchone()[0]
            conn.close()
        caps["has_proventos"] = bool(n)
    except Exception:
        # A missing/locked DB is NOT a "no data" verdict — the tab
        # stays visible (the pane's own honest empty owns the story).
        caps["has_proventos"] = True
    try:
        from data_sources.b3.cotahist.catalog import connect as _cot
        root = tk
        while root and root[-1].isdigit():
            root = root[:-1]
        conn = _cot(read_only=True)
        row = conn.execute(
            "SELECT 1 FROM cotahist_derivatives WHERE underlying = ?"
            " LIMIT 1", (root,)).fetchone()
        conn.close()
        caps["has_options"] = row is not None
    except Exception:
        caps["has_options"] = True
    try:
        from webui.services.extra import ExtraService
        from webui.adapters.registry import service as _reg_service
        caps_res = _reg_service(ExtraService).capabilities(tk)
        # [v2.2.1.1] THE FAIL-OPEN READ (deepseek #1 / openai P1 — the
        # v2.2.1.0 path failed CLOSED: a missing/locked instruments DB
        # answered capabilities() as "no data" and the Extra tab —
        # whose own empty message names the source to sync — vanished,
        # inverting the honest-visibility rule). db_ok=False (an
        # unavailable catalog) keeps the tab VISIBLE; only a real
        # empty (any=False) hides it.
        if caps_res.get("db_ok"):
            caps["has_extra"] = bool(caps_res.get("any"))
        else:
            caps["has_extra"] = True
    except Exception:
        # a missing/locked DB is NOT a "no data" verdict — the tab
        # stays (the pane's own honest empty owns the story), the
        # same fail-open contract the Proventos/Opções probes own.
        caps["has_extra"] = True
    if len(_CAPS_MEMO) >= 64:
        _CAPS_MEMO.clear()
    _CAPS_MEMO[tk] = (now, sig, caps)
    return caps


@router.get("/company/{ticker}", response_class=HTMLResponse)
def company_overview(request: Request, ticker: str):
    """Company overview page (default tab: visao_geral).

    [WebUI v1.5] No eager header() — the identity card fetches its own
    fragment via HTMX (hx-trigger="load"); computing it here doubled the
    FCA/CAD/COTAHIST/B3 query cost per page load for a context value
    company.html never rendered.

    [WebUI 2.0.1] The Visão Geral tab IS the company root URL — its tab
    link reads /webui/company/{ticker} (no slug segment), every other
    tab appends its slug (nav.py's company_href — the ONE home).
    """
    return templates.TemplateResponse(
        request, "pages/company.html",
        _ctx(request, ticker=ticker.upper(), active_tab="visao_geral",
             active_sub="", **_company_caps(ticker.upper())),
    )


@router.get("/company/{ticker}/{tab}", response_class=HTMLResponse)
def company_tab(request: Request, ticker: str, tab: str):
    """Company tab page — slug or legacy id, 302 to the canonical slug.

    [WebUI 2.0.1] The slug contract: ``/webui/company/PETR4/financeiro``
    (label-folded ASCII — the user's rule: no ç/é). Legacy pre-2.0.1 ids
    (``financials``, ``options``, ``ipe``, ``visao_geral``, …) resolve
    too and redirect to the canonical URL so old bookmarks keep working;
    unknown slugs land on the company root.
    """
    tk = ticker.upper()
    entry = company_tab_from_slug(tab)
    if not entry:
        return RedirectResponse(url=company_href(tk), status_code=302)
    canonical = company_href(tk, entry["id"])
    if tab != canonical.rsplit("/", 1)[-1] or canonical == f"/webui/company/{tk}":
        # A legacy id (financials…) or the visao-geral alias → canonical.
        return RedirectResponse(url=canonical, status_code=302)
    return templates.TemplateResponse(
        request, "pages/company.html",
        _ctx(request, ticker=tk, active_tab=entry["id"], active_sub="",
             **_company_caps(tk)),
    )


@router.get("/company/{ticker}/{tab}/{sub}", response_class=HTMLResponse)
def company_subtab(request: Request, ticker: str, tab: str, sub: str):
    """Company tab + SUBTAB page — the deep link (2.0.1's headline).

    ``/webui/company/PETR4/valuation/fundamentos`` — the user's example.
    The page renders the company shell with the tab AND the subtab
    context (data attributes); the fragment endpoint serves the partial
    with the right initial subtab (?sub=), the boot loader fills the
    pane. Unknown sub → the tab's canonical URL.
    """
    tk = ticker.upper()
    tab_entry = company_tab_from_slug(tab)
    if not tab_entry:
        return RedirectResponse(url=company_href(tk), status_code=302)
    sub_entry = company_sub_from_slug(tab_entry["id"], sub)
    if not sub_entry:
        return RedirectResponse(
            url=company_href(tk, tab_entry["id"]), status_code=302)
    canonical = company_href(tk, tab_entry["id"], sub_entry["id"])
    if tab != canonical.split("/")[4] or sub != canonical.rsplit("/", 1)[-1]:
        # A legacy id on either segment → the canonical deep link.
        return RedirectResponse(url=canonical, status_code=302)
    return templates.TemplateResponse(
        request, "pages/company.html",
        _ctx(request, ticker=tk, active_tab=tab_entry["id"],
             active_sub=sub_entry["id"], **_company_caps(tk)),
    )


@router.get("/macro", response_class=HTMLResponse)
def macro_page(request: Request):
    """Macro page — the landing (Visão Geral subtab).

    [WebUI 2.0.1] Every macro subtab is a URL now (nav.py's MACRO_SUBS):
    /webui/macro/juros, /webui/macro/curva-de-juros, … The subtab links
    are HTMX links (hx-select="#content" — the v2.0 main-tab pattern one
    level down); this route renders the page with the default subtab.
    """
    return templates.TemplateResponse(
        request, "pages/macro.html",
        _ctx(request, active_tab="macro", macro_sub="overview"),
    )


@router.get("/macro/{sub}", response_class=HTMLResponse)
def macro_sub_page(request: Request, sub: str):
    """Macro subtab deep link — /webui/macro/juros (slug or legacy id).

    Unknown sub → /webui/macro; legacy ids (retorno_real, …) 302 to the
    canonical slug.
    """
    entry = macro_sub_from_slug(sub)
    if not entry:
        return RedirectResponse(url="/webui/macro", status_code=302)
    if entry["slug"] != sub:
        return RedirectResponse(
            url=f"/webui/macro/{entry['slug']}", status_code=302)
    return templates.TemplateResponse(
        request, "pages/macro.html",
        _ctx(request, active_tab="macro", macro_sub=entry["id"]),
    )


@router.get("/mercado", response_class=HTMLResponse)
def mercado_page(request: Request):
    """[v1.12] Mercado page — the DDM dashboards' home.

    Market-level data (Boletim Focus now; dividends, índices, fluxo,
    inflação and juros as later families), next to Macro (realized BCB
    SGS indicators). Family + subtab shell (macro.html pattern, one
    level deeper — the company page's tab / subtab architecture on a
    standalone page).

    [WebUI 2.0.1] Every family AND subtab is a URL (nav.py's
    MERCADO_FAMILIES): /webui/mercado/fluxo, /webui/mercado/indices/ibov,
    /webui/mercado/proventos/calendario … The family pills + subtab
    buttons became HTMX links (full #content swaps, hx-push-url — the
    v2.0 pattern); this route renders the landing (Focus/overview).
    """
    return templates.TemplateResponse(
        request, "pages/mercado.html",
        _ctx(request, active_tab="mercado", mercado_family="focus",
             mercado_sub="overview"),
    )


@router.get("/mercado/{family}", response_class=HTMLResponse)
def mercado_family_page(request: Request, family: str):
    """[WebUI 2.0.1] Mercado family deep link — /webui/mercado/fluxo.

    Unknown family → /webui/mercado; legacy ids (dividendos, …) 302 to
    the canonical slug (the dividendos family DISPLAYS "Proventos" —
    its slug follows the label).
    """
    entry = mercado_family_from_slug(family)
    if not entry:
        return RedirectResponse(url="/webui/mercado", status_code=302)
    if entry["slug"] != family:
        return RedirectResponse(
            url=f"/webui/mercado/{entry['slug']}", status_code=302)
    return templates.TemplateResponse(
        request, "pages/mercado.html",
        _ctx(request, active_tab="mercado", mercado_family=entry["id"],
             mercado_sub="overview"),
    )


@router.get("/mercado/{family}/{sub}", response_class=HTMLResponse)
def mercado_sub_page(request: Request, family: str, sub: str):
    """[WebUI 2.0.1] Mercado family + subtab deep link —
    /webui/mercado/indices/ibov, /webui/mercado/proventos/calendario …

    Unknown segments redirect to the nearest canonical parent.
    """
    fam = mercado_family_from_slug(family)
    if not fam:
        return RedirectResponse(url="/webui/mercado", status_code=302)
    sub_entry = mercado_sub_from_slug(fam["id"], sub)
    if not sub_entry:
        return RedirectResponse(
            url=f"/webui/mercado/{fam['slug']}", status_code=302)
    if fam["slug"] != family or sub_entry["slug"] != sub:
        return RedirectResponse(
            url=f"/webui/mercado/{fam['slug']}/{sub_entry['slug']}",
            status_code=302)
    return templates.TemplateResponse(
        request, "pages/mercado.html",
        _ctx(request, active_tab="mercado", mercado_family=fam["id"],
             mercado_sub=sub_entry["id"]),
    )


@router.get("/ticker", response_class=HTMLResponse)
def ticker_page(request: Request):
    """[v2.2.0.9] 🏷️ Ticker page — the market's instruments, by category.

    The user's ask (a new Main tab "Ticker" with sub-tabs Ações, BDR,
    ETF and FII, each with the intro box, the ranking-card grid and the
    complete company listing — plus a catalog search pane). The shell
    follows the mercado page's family-pill pattern; this route renders
    the landing (Ações — the biggest universe). Data: GET
    /api/webui/ticker/section/{category} (webui/services/tickers.py —
    EOD cotahist only, NO live quotes on this page by design; the
    busca pane rides /api/webui/ticker/filters + /search over the B3
    instruments.db). app.js boots the panes (initTickerPage).
    """
    return templates.TemplateResponse(
        request, "pages/ticker.html",
        _ctx(request, active_tab="ticker", ticker_family="acoes"),
    )


@router.get("/ticker/{family}", response_class=HTMLResponse)
def ticker_family_page(request: Request, family: str,
                       sub: str = ""):
    """[v2.2.0.9] Ticker family deep link — /webui/ticker/bdr, /webui/
    ticker/busca …

    Unknown family → /webui/ticker (a typo must land somewhere
    usable, never a 404 — the mercado route's own convention). The
    families' slugs ARE the ids (nav.py's TICKER_FAMILIES), so there
    are no legacy aliases to 302.

    [v2.2.1.0] ``?sub=`` — the Extra family's own sub-pill (stock
    futures / receipts / rights / warrants / block trading); the
    template marks the active sub-pill and the client boots it.
    """
    fam = ticker_family_from_slug(family)
    if not fam:
        return RedirectResponse(url="/webui/ticker", status_code=302)
    ctx: dict[str, Any] = {"active_tab": "ticker", "ticker_family": fam}
    if fam == "extra" and sub:
        ctx["ticker_extra_sub"] = sub
    return templates.TemplateResponse(
        request, "pages/ticker.html",
        _ctx(request, **ctx),
    )


@router.get("/tools", response_class=HTMLResponse)
def tools_page(request: Request):
    """[v1.27] Ferramentas page — the tools home.

    A NEW main tab (the user's call: analysis utilities live here, not
    scattered across company pages). The family-pill shell follows the
    mercado page pattern; v1.27 ships ONE tool — Comparação (the
    online-shop side-by-side of 2-4 companies: picker + vertical grid +
    radar/bars/performance charts). Future tools join as new pills.
    Data: GET /api/webui/tools/comparison?tickers=… (payload-cached on
    the composite fingerprint of every compared ticker).

    [WebUI 2.0.1] Every tool is a URL (/webui/tools/comparacao, …), but
    the family switch stays CLIENT-side (unlike mercado) — the tools'
    deep-link query params (?t=/?s=/?b=) are picker state that must
    survive the switch, so the pills are plain links + toolsFamilyNav in
    app.js (pushState keeping the query, popstate switching back).
    """
    return templates.TemplateResponse(
        request, "pages/tools.html",
        _ctx(request, active_tab="tools", tools_family="comparacao"),
    )


@router.get("/tools/{tool}", response_class=HTMLResponse)
def tools_family_page(request: Request, tool: str):
    """[WebUI 2.0.1] Ferramentas tool deep link — /webui/tools/screener.

    Renders the same page shell with the tool's panel as the initial
    family (the query params ride along untouched — the picker state is
    the tool's own). Unknown tool → /webui/tools.
    """
    entry = tool_from_slug(tool)
    if not entry:
        return RedirectResponse(url="/webui/tools", status_code=302)
    if entry["slug"] != tool:
        return RedirectResponse(
            url=f"/webui/tools/{entry['slug']}", status_code=302)
    return templates.TemplateResponse(
        request, "pages/tools.html",
        _ctx(request, active_tab="tools", tools_family=entry["id"]),
    )


@router.get("/carteira", response_class=HTMLResponse)
def carteira_page(request: Request):
    """[v1.21] Carteira page — the user's own money.

    Multiple users → accounts → buy/sell transactions, consolidated
    into PM positions (webui/services/portfolio.py). The shell carries
    the toolbar (user/account scope selectors + the create buttons),
    the KPI/tables containers and the CRUD modals; initCarteiraPage()
    in app.js owns the data flow (GET state + positions, optimistic
    re-render after every mutation).

    [WebUI 2.0.1] The three LEVELS became URLs (the user's ask — the
    same as the other pages): /webui/carteira (👥 Usuários),
    /webui/carteira/usuario/{id} (👤 user), /webui/carteira/conta/{id}
    (🏦 conta). The levels are JS-driven (the drill-down renders from
    JSON) — the routes render the same shell with a data-goto the boot
    reads, and goto() in app.js pushState's the level URL (popstate
    switches back — see initCarteiraPage).
    """
    return templates.TemplateResponse(
        request, "pages/carteira.html",
        _ctx(request, active_tab="carteira", carteira_goto=""),
    )


@router.get("/carteira/usuario/{user_id}", response_class=HTMLResponse)
def carteira_user_page(request: Request, user_id: str):
    """[WebUI 2.0.1] Carteira 👤 user level — /webui/carteira/usuario/{id}.

    The boot deep-links to the user's accounts (an unknown id degrades
    gracefully — reconcileLevel() falls back to 👥 Usuários when the
    directory loads and the user doesn't exist).
    """
    return templates.TemplateResponse(
        request, "pages/carteira.html",
        _ctx(request, active_tab="carteira",
             carteira_goto=f"user:{user_id}"),
    )


@router.get("/carteira/conta/{account_id}", response_class=HTMLResponse)
def carteira_account_page(request: Request, account_id: str):
    """[WebUI 2.0.1] Carteira 🏦 conta level — /webui/carteira/conta/{id}.

    Same deep-link contract as the usuario route (the account's KPI row
    + posições/transações tables scoped to THIS account).
    """
    return templates.TemplateResponse(
        request, "pages/carteira.html",
        _ctx(request, active_tab="carteira",
             carteira_goto=f"account:{account_id}"),
    )


# [v2.1.13] The conta level's VIEW slugs (the URL's segment ↔ st.view's id
# in app.js's CART_VIEW_IDS — the two maps must never drift). The default
# (positions) carries NO segment: the canonical conta URL stays clean and
# /posicoes 302s to it.
_CARTEIRA_VIEW_SLUGS: dict[str, str] = {
    "posicoes": "positions",
    "transacoes": "txs",
    "caixa": "caixa",
    "proventos": "proventos",
    "agenda": "agenda",
    "eventos": "events",
    "evolucao": "perf",
    "alocacao": "alloc",
    # [v2.2.2.2] the 🕵️ Insiders view (the user's SHUL4 ask) — the
    # carteira's own insider-cluster read (URL segment ↔ the JS
    # CART_VIEW_IDS entry; the two maps never drift).
    "insiders": "insiders",
    # [v2.1.15] the 📅 Diário deep link — a SUBTAB of Evolução
    # (evolucao/diario opens the perf view with st.perfTab armed).
    # [v2.1.15.4] the 🔴 LIVE family — the Diário subtab grew into
    # Anual - Mensal - Diário (the user's ask); the legacy evolucao-
    # diario slug keeps working (it opens LIVE on the Diário pane).
    # [v2.1.15.7] the Curva/Atribuição subtabs reach the URL too (the
    # user's ask: "make subtabs 📈 Curva, 🧮 Atribuição — URLs as
    # well"): evolucao-atribuicao opens the perf view on 🧮 Atribuição;
    # evolucao-curva is an explicit alias of the Curva default.
    "evolucao-curva": "perf:curva",
    "evolucao-atribuicao": "perf:attr",
    "evolucao-diario": "perf:live:diario",
    "evolucao-live": "perf:live",
    "evolucao-live-anual": "perf:live:anual",
    "evolucao-live-mensal": "perf:live:mensal",
    # [v2.2.0.8] the Proventos subtabs (the user's ask: assign URLs
    # to the tabs — Visão geral is the new first tab, the bare
    # proventos slug's default).
    "proventos": "proventos",
    "proventos-visao": "proventos:visao",
    "proventos-eventos": "proventos:eventos",
    "proventos-previsao": "proventos:previsao",
    "proventos-sustentabilidade": "proventos:sust",
}


@router.get("/carteira/conta/{account_id}/{view}", response_class=HTMLResponse)
def carteira_account_view_page(request: Request, account_id: str, view: str):
    """[v2.1.13] Carteira 🏦 conta + VIEW deep link —
    /webui/carteira/conta/{id}/transacoes, …/proventos, …/evolucao …

    The user's ask: reload lands on the RIGHT tab and a link can point at
    a specific subtab (the same URL contract companies/macros/mercados
    already have). Unknown view → the canonical conta URL; the default
    (positions / posicoes) → the clean conta URL (no redundant segment).
    The route renders the same shell with data-goto + data-view; boot's
    readView() consumes the attribute and the pill pushes/pops the
    segment (see initCarteiraPage's switchView/carteiraPop).
    """
    vid = _CARTEIRA_VIEW_SLUGS.get(view)
    if not vid or vid == "positions":
        return RedirectResponse(
            url=f"/webui/carteira/conta/{account_id}", status_code=302)
    # [v2.1.15] a VIEW:SUBTAB slug (evolucao-diario) — the subtab rides
    # carteira_view's own dash (boot's readView arms st.perfTab before
    # the perf pane mounts).
    # [v2.1.15.4] the LIVE family's compound slugs (perf:live[:sub]) —
    # the URL's own slug rides the attribute straight through: every
    # key of _CARTEIRA_VIEW_SLUGS is already a CART_VIEW_IDS key the
    # boot resolves (evolucao-diario / evolucao-live / evolucao-live-
    # anual / evolucao-live-mensal), so no rebuild is needed (the old
    # single-split could never express the perf:live:anual triple).
    return templates.TemplateResponse(
        request, "pages/carteira.html",
        _ctx(request, active_tab="carteira",
             carteira_goto=f"account:{account_id}",
             carteira_view=view),
    )


@router.get("/sync", response_class=HTMLResponse)
def sync_page(request: Request):
    # [v2.0.10] settings_stale_hours — the "Sincronizar tudo" tooltip
    # reads the CURRENT threshold (the sync.stale_hours setting, not the
    # old hardcoded 24h), so the button never lies about the window it
    # enforces.
    from webui.services.settings import settings_service
    return templates.TemplateResponse(
        request, "pages/sync.html", _ctx(
            request, active_tab="sync",
            settings_stale_hours=settings_service().get(
                "sync.stale_hours", 24)),
    )


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return templates.TemplateResponse(
        request, "pages/settings.html", _ctx(request, active_tab="settings"),
    )
