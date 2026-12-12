"""webui/nav.py — the main tab catalog + the URL contract (the ONE home).

[WebUI 2.0] The sidebar died; the shell is a top TAB BAR now (the
SD.Next pattern — vladmandic/sdnext: the horizontal tab-nav is the
primary navigation, options open as tabs, and the tab ORDER is a user
setting; their ``ui.ts`` even ships a ``switchToTab`` for programmatic
switching and their ``sortUIElements`` reorders tabs from the
``ui_tab_reorder`` option — ours is the ``ui.tabs`` setting below).

Every main tab's id, href, icon and i18n key lives HERE, once. The
renderers can never drift apart:

  - ``base.html`` renders the tab bar from ``nav_tabs()``;
  - ``webui/services/settings.py`` SCHEMA's ``ui.tabs`` default rides
    ``default_tab_ids()`` (the setting and the bar share ONE source);
  - ``routes/pages.py``'s ``_ctx`` resolves the configured order and
    passes the render-ready list to the template.

The company pages carry no main tab (the search box navigates to them;
``syncMainTabs()`` in app.js simply highlights none — the pre-2.0
shell's convention, kept).

[WebUI 2.0.1] THE URL CONTRACT — every tab, subtab and family became a
real URL (the user's ask: "companies … to have link to its sub tabs …
and even its sub sub tabs … the same for Carteira/Mercado/Macro/
Ferramentas"; their examples ``/webui/company/PETR4/financeiro`` and
``/webui/company/PETR4/valuation/fundamentos``). The slugs are
label-based ASCII (the user's rule: "better to not use portuguese own
chars like ç or é" — label, unaccented, lowercased, spaces → dashes),
the catalogs live here once, and the page routes resolve slugs → the
INTERNAL ids (the fragment endpoints/JS loaders keep their stable
underscore ids — no data-layer churn):

  - COMPANY_TABS        — /webui/company/{ticker}[/{tab}[/{sub}]]
  - MERCADO_FAMILIES   — /webui/mercado[/{family}[/{sub}]]
  - MACRO_SUBS         — /webui/macro[/{sub}]
  - TOOLS              — /webui/tools[/{tool}]
  - carteira levels    — /webui/carteira[/usuario/{id}|/conta/{id}]

The pre-2.0.1 URLs (the internal ids — /webui/company/PETR4/financials,
/webui/mercado, …) are ALIASES: the page routes 302 them to the
canonical slug so old bookmarks keep working.
"""
from __future__ import annotations

TABS: list[dict[str, str]] = [
    {"id": "dashboard", "href": "/webui",
     "icon": "🏠", "key": "nav.dashboard"},
    {"id": "carteira", "href": "/webui/carteira",
     "icon": "💼", "key": "nav.carteira"},
    {"id": "mercado", "href": "/webui/mercado",
     "icon": "📈", "key": "nav.mercado"},
    # [v2.2.0.9] 🏷️ Ticker — the Painel's ranking cards + the complete
    # per-category listings (Ações / BDR / ETF / FII) + the B3
    # Instruments.db search (right after Mercado, the same market data
    # neighborhood; EOD only — the page never touches the live chain).
    {"id": "ticker", "href": "/webui/ticker",
     "icon": "🏷️", "key": "nav.ticker"},
    {"id": "macro", "href": "/webui/macro",
     "icon": "🌎", "key": "nav.macro"},
    {"id": "tools", "href": "/webui/tools",
     "icon": "🧰", "key": "nav.tools"},
    # [v2.2.0.6] sync + settings left the DEFAULT bar (the user's ask:
    # both surfaces now live in the right side panel — 🔄 Sincronização
    # and 🛠️ Global are panel sections; the PAGES stay reachable by
    # URL and re-addable via the ui.tabs setting). The ids stay in this
    # catalog so a stored ui.tabs that names them still renders them.
    {"id": "sync", "href": "/webui/sync",
     "icon": "🔄", "key": "nav.sync"},
    # [v2.2.0.6] the tab renamed itself after the panel section it
    # now mirrors: ⚙️ Configurações -> 🛠️ Global.
    {"id": "settings", "href": "/webui/settings",
     "icon": "🛠️", "key": "nav.settings"},
]

_TABS_BY_ID: dict[str, dict[str, str]] = {t["id"]: t for t in TABS}

# [v2.2.1.6] THE LEFT DRAWER — the ☰ Menu button's own six (the
# primary pages). [v2.2.1.7] THE TAB BAR RETIRED (the user's ask: the
# drawer IS the primary navigation) — the ``ui.tabs`` setting now
# drives the DRAWER (order + visibility), so the Interface > Abas
# setting keeps its meaning one surface down.
DRAWER_TAB_IDS: list[str] = [
    "dashboard", "carteira", "mercado", "ticker", "macro", "tools",
]


def drawer_tabs(active_tab: str,
                configured: list[str] | None = None) -> list[dict[str, str]]:
    """Render-ready tabs for the ☰ left drawer.

    [v2.2.1.7] ``configured`` is the ``ui.tabs`` setting (ids, in
    order) — the tab bar that setting used to drive left the header
    this round, so the drawer carries it now: the order/visibility
    the user set keeps working, one surface down. Unknown ids drop
    (a typo must not render a dead link); a missing/emptied list
    falls back to the fixed six (DRAWER_TAB_IDS — hiding every page
    is not a state the shell supports). ``sync/settings`` stay
    reachable by URL/panel regardless (the drawer's own default
    never lists them, but a stored ui.tabs that names them renders
    them — the nav_tabs contract, kept).
    """
    ids = [i for i in (configured or []) if i in _TABS_BY_ID]
    if not ids:
        ids = DRAWER_TAB_IDS
    out: list[dict] = []
    for tid in ids:
        t = dict(_TABS_BY_ID[tid])
        t["active"] = tid == active_tab
        out.append(t)
    return out


def default_tab_ids() -> list[str]:
    """The schema default for ``ui.tabs`` — from the SAME list (no drift).

    [v2.2.0.6] sync + settings are HIDDEN BY DEFAULT (the side panel
    owns both surfaces now); the full catalog above still answers for
    stored lists that name them.
    """
    # [v2.2.0.9] ticker joins (right after mercado, its market-data
    # neighbor — the 🏷️ page's families mirror mercado's shell).
    return ["dashboard", "carteira", "mercado", "ticker", "macro",
            "tools"]


def nav_tabs(active_tab: str, configured: list[str] | None = None) -> list[dict]:
    """Render-ready tabs: configured order/visibility + the active flag.

    ``configured`` is the ``ui.tabs`` setting (ids, in order). Unknown
    ids are dropped (a typo must not render a dead tab); a missing or
    emptied list falls back to the default order (hiding every tab is
    not a state the shell supports — the Configurações tab itself would
    vanish with no way back but the URL).

    ``active`` is True only for the current page's tab (server-rendered
    full loads; the HTMX no-reload swaps re-sync it client-side in
    app.js's ``syncMainTabs()`` — the shell never re-renders).
    """
    ids = [i for i in (configured or []) if i in _TABS_BY_ID]
    if not ids:
        ids = default_tab_ids()
    out: list[dict] = []
    for tid in ids:
        t = dict(_TABS_BY_ID[tid])
        t["active"] = tid == active_tab
        out.append(t)
    return out


# ═══════════════════════════════════════════════════════════════════════════
# [WebUI 2.0.1] THE URL CONTRACT — sub-page catalogs (slugs ↔ internal ids)
# ═══════════════════════════════════════════════════════════════════════════
# Shape: {"id": <internal id>, "slug": <URL segment>, "label": <PT label>,
#         "subs": [{"id", "slug", "label"}, …]}. slugs are label-folded
# ASCII (no ç/é/ã — the user's rule); ids are the stable internal ids the
# fragment endpoints + JS loaders have always used.

# Company page tabs. Labels match the tab bar (company.html) exactly —
# the slug is the label folded (Visão Geral → visao-geral, Financeiro →
# financeiro, Informações Periódicas → informacoes-periodicas).
COMPANY_TABS: list[dict] = [
    {"id": "visao_geral", "slug": "visao-geral", "label": "Visão Geral",
     "subs": []},
    {"id": "preco", "slug": "preco", "label": "Preço",
     "subs": [
         {"id": "cotacao", "slug": "cotacao", "label": "Cotação"},
         {"id": "indicadores", "slug": "indicadores", "label": "Indicadores"},
         {"id": "volatilidade", "slug": "volatilidade", "label": "Volatilidade"},
         {"id": "volume", "slug": "volume", "label": "Volume"},
         {"id": "fibonacci", "slug": "fibonacci", "label": "Fibonacci"},
     ]},
    {"id": "financials", "slug": "financeiro", "label": "Financeiro",
     "subs": [
         {"id": "visao_geral", "slug": "visao-geral", "label": "Visão Geral"},
         # [v2.2.1.5] THE SUBTAB SPLIT (the user's ask — the Financeiro tab
         # took minutes to build everything at once): Visão Geral keeps
         # the TTM tables + the DRE waterfall; Trajetória owns the
         # 10y/8q series + DVA (its own Anual/Trimestral switch drives
         # every chart/table in it); Risco & Retorno owns the ratios
         # walk + WACC/DuPont/Altman. Each subtab asks its own scoped
         # payload (?view= — no more batch compute of engines a
         # subtab doesn't render).
         {"id": "trajetoria", "slug": "trajetoria", "label": "Trajetória"},
         {"id": "risco_retorno", "slug": "risco-retorno", "label": "Risco & Retorno"},
         {"id": "demonstracoes", "slug": "demonstracoes", "label": "Demonstrações"},
         # [v2.0.14] The user's ask: the Red Flags Contábeis table that
         # lived crammed at the bottom of the financeiro Visão Geral
         # becomes its own subtab (with full detail + explanations).
         {"id": "red_flags", "slug": "red-flags", "label": "Red Flags"},
     ]},
    {"id": "valuation", "slug": "valuation", "label": "Valuation",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "multiples", "slug": "multiplos", "label": "Múltiplos"},
         {"id": "intrinsic", "slug": "valor-intrinseco", "label": "Valor Intrínseco"},
         {"id": "fundamentals", "slug": "fundamentos", "label": "Fundamentos"},
         {"id": "all", "slug": "todas-as-metricas", "label": "Todas as métricas"},
         # [v2.0.14] The user's ask ("possibly create a valuation red
         # flag subtab as well") — the Financeiro's Red Flags read the
         # accounting identities; this one reads valuation/risk.
         {"id": "red_flags", "slug": "red-flags", "label": "Red Flags"},
     ]},
    {"id": "historical", "slug": "historico", "label": "Histórico",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "valuation", "slug": "valuation-5a", "label": "Valuation 5A"},
         {"id": "profitability", "slug": "rentabilidade-e-crescimento",
          "label": "Rentabilidade e Crescimento"},
         {"id": "leverage", "slug": "alavancagem-e-risco",
          "label": "Alavancagem e Risco"},
     ]},
    {"id": "proventos", "slug": "proventos", "label": "Proventos",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "historico", "slug": "historico", "label": "Histórico"},
         {"id": "anual", "slug": "anual", "label": "Anual"},
         # [v2.0.20] the per-month counterpart (the user's ask) — the
         # deep link /webui/company/{tk}/proventos/mensal is a real URL.
         {"id": "mensal", "slug": "mensal", "label": "Mensal"},
     ]},
    {"id": "options", "slug": "opcoes", "label": "Opções",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "chain", "slug": "cadeia", "label": "Cadeia"},
         {"id": "activity", "slug": "volume-e-exercicios", "label": "Volume & Exercícios"},
         {"id": "iv", "slug": "vol-implicita", "label": "Vol. Implícita"},
         {"id": "positions", "slug": "posicoes", "label": "Posições"},
         # [v2.1.9] the user's workbook as a subtab — the daily composite
         # strike médio + razão + 20-pregões banda (the "Opções" sheet
         # of "PETR4 - 17.0": one row per day, the PM C composite —
         # the count-based simple PM is obsolete).
         {"id": "evolucao", "slug": "evolucao", "label": "Evolução"},
     ]},
    # [v2.2.1.0] Extra — the NON-COMMON instruments tab (the user's
    # ask: "i want to add an Extra tab page, for non common situations
    # have subtabs, where we have from SctyCtgyNm STOCK FUTURE,
    # RECEIPTS, RIGHTS, WARRANT and Block Trading … also from SgmtNm
    # Equity Block Trading Lot"). The tab only RENDERS when the company
    # has instruments in any bucket (the capabilities probe — the
    # honest-visibility rule: not-common tabs hide when there is no
    # data, but the deep links stay live).
    {"id": "extra", "slug": "extra", "label": "Extra",
     "subs": [
         {"id": "stock_futures", "slug": "stock-future", "label": "Stock Future"},
         {"id": "receipts", "slug": "receipts", "label": "Receipts"},
         {"id": "rights", "slug": "rights", "label": "Rights"},
         {"id": "warrants", "slug": "warrants", "label": "Warrants"},
         {"id": "block_trading", "slug": "block-trading", "label": "Block Trading"},
         # [v2.2.1.3] the two non-catalog reads (the user's ask: "Termo
         # uses derivatives.db — the same source opções reads; After
         # Hours uses after_hours.db"): the termo book (EQUITY
         # FORWARD) and the after-market session's negócios.
         {"id": "termo", "slug": "termo", "label": "Termo"},
         {"id": "after_hours", "slug": "after-hours", "label": "After Hours"},
     ]},
    {"id": "shareholders", "slug": "acionistas", "label": "Acionistas",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "holders", "slug": "posicao-acionaria", "label": "Posição Acionária"},
         {"id": "free_float", "slug": "free-float", "label": "Free Float"},
         {"id": "equity", "slug": "estrutura-patrimonial", "label": "Estrutura Patrimonial"},
     ]},
    {"id": "insiders", "slug": "insiders", "label": "Insiders",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "transactions", "slug": "movimentacoes", "label": "Movimentações"},
         {"id": "by_role", "slug": "por-cargo", "label": "Por Cargo"},
         {"id": "by_tipo", "slug": "por-tipo", "label": "Por Tipo"},
         {"id": "by_ativo", "slug": "por-ativo", "label": "Por Ativo"},
         {"id": "monthly", "slug": "mensal", "label": "Mensal"},
     ]},
    {"id": "governance", "slug": "governanca", "label": "Governança",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "practices", "slug": "praticas", "label": "Práticas"},
     ]},
    {"id": "ipe", "slug": "informacoes-periodicas",
     "label": "Informações Periódicas", "subs": []},
]

# Mercado page families (mercado.html). The dividendos family DISPLAYS
# "Proventos" — the URL slug follows the label, the internal id keeps the
# data-family key.
MERCADO_FAMILIES: list[dict] = [
    {"id": "focus", "slug": "focus", "label": "Focus",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "inflacao", "slug": "inflacao", "label": "Inflação"},
         {"id": "atividade", "slug": "atividade", "label": "Atividade"},
         {"id": "juros", "slug": "juros", "label": "Juros"},
         {"id": "cambio", "slug": "cambio", "label": "Câmbio"},
         {"id": "externo", "slug": "setor-externo", "label": "Setor Externo"},
         {"id": "fiscal", "slug": "fiscal", "label": "Fiscal"},
     ]},
    {"id": "fluxo", "slug": "fluxo", "label": "Fluxo",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "mensal", "slug": "mensal", "label": "Mensal"},
         {"id": "anual", "slug": "anual", "label": "Anual"},
         {"id": "por_investidor", "slug": "por-investidor", "label": "Por Investidor"},
     ]},
    {"id": "indices", "slug": "indices", "label": "Índices",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "ibov", "slug": "ibov", "label": "IBOV"},
         {"id": "smll", "slug": "smll", "label": "SMLL"},
         {"id": "bdrx", "slug": "bdrx", "label": "BDRX"},
         {"id": "ifix", "slug": "ifix", "label": "IFIX"},
         {"id": "idiv", "slug": "idiv", "label": "IDIV"},
     ]},
    {"id": "inflacao", "slug": "inflacao", "label": "Inflação",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "igpm", "slug": "igp-m", "label": "IGP-M"},
         {"id": "ipca", "slug": "ipca", "label": "IPCA"},
         {"id": "inpc", "slug": "inpc", "label": "INPC"},
     ]},
    {"id": "juros", "slug": "juros", "label": "Juros",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "selic", "slug": "selic", "label": "Selic"},
         {"id": "meta_selic", "slug": "meta-selic", "label": "Meta Selic"},
         {"id": "cdi", "slug": "cdi", "label": "CDI"},
     ]},
    {"id": "poupanca", "slug": "poupanca", "label": "Poupança",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "poupanca", "slug": "poupanca", "label": "Poupança"},
     ]},
    {"id": "acoes", "slug": "acoes", "label": "Ações",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "evolucao", "slug": "evolucao", "label": "Evolução"},
     ]},
    {"id": "dividendos", "slug": "proventos", "label": "Proventos",
     "subs": [
         {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
         {"id": "bdrs", "slug": "bdrs", "label": "BDRs"},
         {"id": "empresas", "slug": "por-empresa", "label": "Por Empresa"},
         {"id": "calendario", "slug": "calendario", "label": "Calendário"},
     ]},
]

# [v2.2.0.9] Ticker page families (ticker.html) — a plain id list: the
# slug IS the id (no label-folding needed — acoes/bdr/etf/fii/busca
# are already accent-free lowercase ASCII). The four category families
# (Ações / BDR / ETF / FII — the Painel's ranking cards + the complete
# per-category listing, EOD only) + the 🔍 Busca pane (the B3
# Instruments.db catalog search by MktNm / SctyCtgyNm / SgmtNm).
TICKER_FAMILIES: list[str] = ["acoes", "bdr", "etf", "fii", "extra", "busca"]

# Macro page subtabs (macro.html).
MACRO_SUBS: list[dict] = [
    {"id": "overview", "slug": "visao-geral", "label": "Visão Geral"},
    {"id": "juros", "slug": "juros", "label": "Juros"},
    {"id": "inflacao", "slug": "inflacao", "label": "Inflação"},
    {"id": "cambio", "slug": "cambio", "label": "Câmbio"},
    {"id": "atividade", "slug": "atividade", "label": "Atividade"},
    {"id": "retorno_real", "slug": "retorno-real", "label": "Retorno Real"},
    # [v2.2.0.10] THE FOCUS SPLIT (the user's ask: "create subtabs
    # IPCA, Selic, Câmbio and move each set of charts and tables to
    # its specific subtab") — three pills where one rode; the legacy
    # 'focus' entry stays (no pill points at it) so the old
    # /webui/macro/expectativas-focus bookmark still renders.
    {"id": "focus_ipca", "slug": "focus-ipca", "label": "Focus IPCA"},
    {"id": "focus_selic", "slug": "focus-selic", "label": "Focus Selic"},
    {"id": "focus_cambio", "slug": "focus-cambio", "label": "Focus Câmbio"},
    {"id": "focus", "slug": "expectativas-focus", "label": "Expectativas Focus"},
    {"id": "curva", "slug": "curva-de-juros", "label": "Curva de Juros"},
]

# Ferramentas page tools (tools.html).
TOOLS: list[dict] = [
    {"id": "comparacao", "slug": "comparacao", "label": "Comparação"},
    {"id": "screener", "slug": "screener", "label": "Screener"},
    {"id": "backtest", "slug": "backtest", "label": "Backtest"},
    # [v2.1.7] the ativos × macro correlation matrix (openai's v2.1.1
    # pick — the user's call: "this one, i actually belive should go to
    # 🧰 Ferramentas").
    {"id": "correlacao", "slug": "correlacao", "label": "Correlação"},
]


def _by(entry_list: list[dict], key: str) -> dict:
    return {e[key]: e for e in entry_list}


_COMPANY_BY_ID = _by(COMPANY_TABS, "id")
_COMPANY_BY_SLUG = _by(COMPANY_TABS, "slug")
_MERCADO_BY_ID = _by(MERCADO_FAMILIES, "id")
_MERCADO_BY_SLUG = _by(MERCADO_FAMILIES, "slug")
_MACRO_BY_ID = _by(MACRO_SUBS, "id")
_MACRO_BY_SLUG = _by(MACRO_SUBS, "slug")
_TOOLS_BY_ID = _by(TOOLS, "id")
_TOOLS_BY_SLUG = _by(TOOLS, "slug")


def company_tab_from_slug(slug: str) -> dict | None:
    """URL slug (or legacy internal id) → the company tab entry (or None).

    Legacy ids (``financials``, ``options``, ``ipe``, the underscore
    forms, …) resolve too — the page route 302s them to the canonical
    slug so pre-2.0.1 bookmarks keep working.
    """
    if not slug:
        return None
    s = slug.strip().lower()
    return (_COMPANY_BY_SLUG.get(s) or _COMPANY_BY_ID.get(s)
            or _COMPANY_BY_ID.get(s.replace("-", "_")))


def company_sub_from_slug(tab_id: str, sub_slug: str) -> dict | None:
    """Subtab slug (or legacy id) → the sub entry within a tab (or None)."""
    tab = _COMPANY_BY_ID.get(tab_id)
    if not tab or not sub_slug:
        return None
    s = str(sub_slug).strip().lower()
    by_slug = _by(tab["subs"], "slug")
    by_id = _by(tab["subs"], "id")
    return by_slug.get(s) or by_id.get(s) or by_id.get(s.replace("-", "_"))


def company_href(ticker: str, tab_id: str | None = None,
                 sub_id: str | None = None) -> str:
    """The canonical company URL — /webui/company/T[/tab][/sub].

    The Visão Geral tab has NO slug segment (it IS the company root —
    ``/webui/company/PETR4``), every other tab adds its slug, a subtab
    adds its own (slug-based; unknown ids fall back to the tab/root).
    """
    base = f"/webui/company/{(ticker or '').upper()}"
    tab = _COMPANY_BY_ID.get(tab_id or "")
    if not tab:
        return base
    url = base if tab["id"] == "visao_geral" else f"{base}/{tab['slug']}"
    if sub_id and tab.get("subs"):
        sub = _by(tab["subs"], "id").get(sub_id)
        if sub:
            url = f"{base}/{tab['slug']}/{sub['slug']}"
    return url


def mercado_family_from_slug(slug: str) -> dict | None:
    """URL slug (or legacy id) → the mercado family entry (or None)."""
    if not slug:
        return None
    s = slug.strip().lower()
    return (_MERCADO_BY_SLUG.get(s) or _MERCADO_BY_ID.get(s)
            or _MERCADO_BY_ID.get(s.replace("-", "_")))


def mercado_sub_from_slug(family_id: str, sub_slug: str) -> dict | None:
    """Subtab slug (or legacy id) → the sub entry within a family."""
    fam = _MERCADO_BY_ID.get(family_id)
    if not fam or not sub_slug:
        return None
    s = str(sub_slug).strip().lower()
    by_slug = _by(fam["subs"], "slug")
    by_id = _by(fam["subs"], "id")
    return by_slug.get(s) or by_id.get(s) or by_id.get(s.replace("-", "_"))


def macro_sub_from_slug(slug: str) -> dict | None:
    """URL slug (or legacy id) → the macro subtab entry (or None)."""
    if not slug:
        return None
    s = slug.strip().lower()
    return (_MACRO_BY_SLUG.get(s) or _MACRO_BY_ID.get(s)
            or _MACRO_BY_ID.get(s.replace("-", "_")))


def tool_from_slug(slug: str) -> dict | None:
    """URL slug (or legacy id) → the Ferramentas tool entry (or None)."""
    if not slug:
        return None
    s = slug.strip().lower()
    return (_TOOLS_BY_SLUG.get(s) or _TOOLS_BY_ID.get(s)
            or _TOOLS_BY_ID.get(s.replace("-", "_")))


def ticker_family_from_slug(slug: str) -> str:
    """[v2.2.0.9] URL slug → the Ticker page family (or "" when unknown).

    The ticker families' slugs ARE the ids (TICKER_FAMILIES — no
    label-folding needed), so the resolver is a membership check on the
    lowercased/trimmed slug; "" lets the page route 302 to /webui/ticker
    (a typo must land somewhere usable, never a 404).
    """
    if not slug:
        return ""
    s = slug.strip().lower()
    return s if s in TICKER_FAMILIES else ""


# [WebUI v2.0.2] nav_catalog — the slug catalogs as ONE JSON island for
# app.js's client-side navigation (deepNavApply/navResolve in app.js). The
# subtab/family pills are CLIENT-SIDE switches now (the toolsFamilyNav
# pattern — the 2.0.1 fragment/full-page re-fetch per click was the
# "calculating everything everytime" regression), so the client must
# resolve URL → internal ids WITHOUT duplicating the slug tables: this
# dict renders into base.html (#nav-catalog) and both sides read the ONE
# home. Every key form resolves (slug, legacy internal id, and the
# underscore form — the same triple company_tab_from_slug accepts).
# STILL IMPORTS NOTHING (the frozen boundary row set unchanged).
def nav_catalog() -> dict:
    """{company, mercado, macro} → the id-resolving island payload."""
    def _keys(entry: dict) -> list[str]:
        ks = [entry["slug"], entry["id"]]
        underscore = entry["slug"].replace("-", "_")
        if underscore not in ks:
            ks.append(underscore)
        return ks

    company: dict[str, dict] = {}
    for tab in COMPANY_TABS:
        if tab["id"] == "visao_geral":
            continue  # the company root — no slug segment
        subs: dict[str, str] = {}
        for sub in tab["subs"]:
            for key in _keys(sub):
                subs[key] = sub["id"]
        entry = {
            "id": tab["id"],
            "default": tab["subs"][0]["id"] if tab["subs"] else "",
            "subs": subs,
        }
        for key in _keys(tab):
            company[key] = entry

    mercado: dict[str, dict] = {}
    for fam in MERCADO_FAMILIES:
        subs = {}
        for sub in fam["subs"]:
            for key in _keys(sub):
                subs[key] = sub["id"]
        entry = {"id": fam["id"], "default": "overview", "subs": subs}
        for key in _keys(fam):
            mercado[key] = entry

    macro: dict[str, str] = {}
    for sub in MACRO_SUBS:
        for key in _keys(sub):
            macro[key] = sub["id"]

    return {"company": company, "mercado": mercado, "macro": macro}
