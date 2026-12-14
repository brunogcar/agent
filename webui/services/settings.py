"""webui/services/settings.py — schema-driven settings (SDNext-style).

[v2.2.1.13] The file's header dates its LAST round. The round's change
(the user's report on v2.2.1.12: "for some reason that widget i cant
save when i change sizes, it reverts to its default" — the 📅
Próximos proventos card): the painel.layout read-time HEIGHT MIGRATION
is RETIRED — the v2.1.1 rule rewrote every alert-section entry whose
height was EXACTLY 3 to 2 on every read, and since v2.1.10 several
alert cards SEED at 3 (prov · prov_last · div_heat — port at 4), so a
user's deliberate 3,0 resize silently reverted on every load. A
stored height rides verbatim now.

[v1.20] Settings as data: every setting is ONE dict entry in SCHEMA below
(key, section, label, type, default + type-specific extras). The Settings
page renders itself from ``as_schema()`` (GET /api/webui/settings) and
saves through ``update()`` (PUT /api/webui/settings) — adding a setting
means adding a dict entry, nothing else (no template edits, no route
edits, no form HTML).

Wiring (every setting below actually does something — no dead knobs):
  - sync.auto_on_startup  → webui/app.py lifespan (stale sources sync at boot)
  - sync.stale_hours      → SyncService.freshness() (the staleness threshold
                            everywhere: Painel box, Sincronização page,
                            "Sincronizar tudo", the startup check)
  - sync.schedule_hours   → SyncService.start_scheduler() (periodic stale
                            sync while the server runs; 0 = off)
  - home.card_rows        → HomeService (rows per ranking card)
  - home.cache_seconds    → HomeService (the v1.19 fix 1 memoization TTL)
  - home.kpis             → HomeService (the macro KPI cards — WHICH
                            catalog entries show and in what ORDER;
                            managed by the ⚙️ Gerenciar Painel box;
                            [v1.28.3])
  - home.ticker_kpis      → HomeService (the Painel's ticker KPI row —
                            ORDERED tickers, any share-like instrument:
                            ações, FIIs, ETFs, BDRs; managed by the ⚙️
                            Gerenciar Painel box; [v1.28.3])
  - home.cards            → HomeService (which ranking boxes show and in
                            what ORDER — the enabled subset of the card
                            catalog, managed by the same box; [v1.28.3])
  - ui.theme / ui.locale  → cookies (Set-Cookie on save + reload; the FOUC
                            script and negotiate_locale read them — the
                            cookie stays the single source of truth)
  - ui.tabs               → webui/routes/pages.py _ctx → base.html tab bar
                            (the order/visibility knob — [WebUI 2.0], the
                            SD.Next ui_tab_reorder port, default from
                            webui/nav.py's TABS)
  - logs.level            → SystemLog minimum captured level
  - logs.buffer           → SystemLog ring-buffer size (applies live)

Storage: ONE JSON file (``memory_db/webui_settings.json`` — the same
memory_root every data_source DB lives under, resolved through the ONE
catalog chain since v1.28.14: WEBUI_DATA_ROOT > MEMORY_ROOT > cwd),
written via core.atomic_write (temp file + os.replace — readers never
see a partial file). Reads are an in-memory dict refreshed on mtime
change; the file is tiny so a full re-read per change is free.

Labels/help are PT-BR by design (the WebUI's stated i18n position: the
shell is bilingual, content is pt-BR — these are content).
"""
from __future__ import annotations

import json
import re
import sys
import threading
import traceback
from pathlib import Path
from typing import Any

from webui.ports import atomic_write

# [WebUI 2.0] The main tab catalog — the ui.tabs default rides the SAME
# list the shell renders from (webui/nav.py): the setting and the bar
# can never drift apart (one home for the tab ids).
from webui.nav import default_tab_ids as _default_tab_ids

# [v2.0.8] ONE accent tuple for every consumer — the external review's
# finding: pages.py whitelisted the cookie (falling back to teal) while
# system.py passed the raw cookie through, so a stray
# webui_accent=chartreuse made the settings select render empty while
# the shell silently wore teal. Both routes read THIS tuple now.
# [v2.2.1.7] moved UP beside the imports — the SCHEMA's ui.accent
# options read it at module-eval time (it used to live at the bottom,
# fine while only pages.py imported it).
UI_ACCENTS: tuple[str, ...] = ("teal", "blue", "violet", "orange")


def _theme_options() -> list[dict[str, str]]:
    """[v2.2.1.7] The ui.theme select's options — the ACTUAL theme
    registry (webui/themes/*.json), so a dropped-in theme joins the
    settings list with no schema edit. Falls back to the dark/light
    pair when the registry can't be read (kept honest).
    """
    try:
        from webui.theme import available_themes
        out = [{"value": th["id"], "label": th.get("name") or th["id"]}
               for th in available_themes()]
        if out:
            return out
    except Exception:
        pass
    return [{"value": "dark", "label": "Escuro"},
            {"value": "light", "label": "Claro"}]

# ── storage path (the ONE catalog chain — v1.28.14) ──────────────────────────
def _settings_path() -> Path:
    """memory_db/webui_settings.json — via ``data_sources/_base.catalog``
    ([v1.28.14] the ONE chain: WEBUI_DATA_ROOT beats the agent config's
    MEMORY_ROOT, cwd fallback warns. The old local copy ignored
    WEBUI_DATA_ROOT — the wave-2 external review proved the §9 handoff
    would move the SQLite DBs and leave this file behind, silently
    forking every setting)."""
    from data_sources._base.catalog import data_file
    return data_file("webui_settings.json")


# ── THE schema — adding a setting = one dict entry here ──────────────────────
# type: "bool" (toggle) | "number" (int input, min/max/unit) | "select"
#       (options: [{value, label}]) | "string" (text input) | "list"
#       (ordered list of short strings — managed by a dedicated UI;
#       the settings page renders it as a comma-joined text input)
SCHEMA: list[dict[str, Any]] = [
    # ── Interface (WebUI 2.0 — the SD.Next shell settings) ──
    # [v2.0.0] The tab bar's order + visibility (the SD.Next
    # ui_tab_reorder port: their sortUIElements applies the option's
    # order to the tab-nav; ours renders from this list server-side).
    # Managed here like any list setting; the ids are the shell's own
    # (webui/nav.py TABS — Painel, Carteira, Mercado, Macro,
    # Ferramentas, Sincronização, Configurações). Unknown ids drop on
    # render (a typo never renders a dead tab); an empty/invalid list
    # falls back to the default order.
    {
        "key": "ui.tabs", "section": "Interface",
        "label": "Páginas do menu (☰)",
        "type": "list", "default": _default_tab_ids(),
        "help": "[v2.2.1.7] Quais páginas aparecem no menu ☰ (a barra "
                "superior saiu — o menu lateral é a navegação principal) e "
                "em que ordem (ids: dashboard, carteira, mercado, ticker, "
                "macro, tools, sync, settings). 🔄 Sincronização e 🛠️ "
                "Global seguem no painel lateral (⚙️ à direita); adicione "
                "os ids aqui se quiser as páginas no menu.",
    },
    # [v2.2.1.7] THE 🎨/🌐 SWITCHERS MOVED IN (the user's ask: the
    # theme/accent/locale dropdowns left the header — they live in the
    # ⚙️ Configurações → 🛠️ Global → Interface section now, cookie-
    # backed exactly as they always were; the theme options read the
    # ACTUAL theme registry (webui/themes/*.json — a dropped-in theme
    # joins the list, no schema edit needed).
    {
        "key": "ui.theme", "section": "Interface",
        "label": "🎨 Tema",
        "type": "select", "default": "dark",
        "options": _theme_options(),
        "help": "Aplica ao salvar (os gráficos amostram as cores no "
                "render). [v2.2.1.7] o seletor saiu do cabeçalho — "
                "morou em 🎨 até esta versão.",
    },
    {
        "key": "ui.accent", "section": "Interface",
        "label": "Cor de destaque",
        "type": "select", "default": "teal",
        "options": [{"value": a, "label": n} for a, n in (
            ("teal", "Turquesa (padrão)"),
            ("blue", "Azul"),
            ("violet", "Violeta"),
            ("orange", "Laranja"),
        ) if a in UI_ACCENTS],
        "help": "A cor de destaque da interface (links, botões, focos, "
                "charts). Aplica ao salvar.",
    },
    {
        "key": "ui.locale", "section": "Interface",
        "label": "🌐 Idioma",
        "type": "select", "default": "pt-BR",
        "options": [{"value": "pt-BR", "label": "Português (BR)"},
                    {"value": "en-US", "label": "English (US)"}],
        "help": "Traduz o shell da interface (o conteúdo de dados é "
                "pt-BR). Aplica ao salvar.",
    },
    {
        "key": "page.grids", "section": "Interface",
        "label": "Grids por página (KPIs)",
        "type": "pgrids", "default": {}, "hidden": True,
        "help": "[oculto] {chave-da-visão: [entradas]} — o grid de KPIs "
                "de cada página (o 🔧 Gerenciar Grid no cabeçalho de "
                "cada página escreve aqui — o mesmo vocabulário do "
                "painel.layout: id, linha, coluna, tamanho, altura).",
    },
    # ── Sincronização ──
    {
        "key": "sync.auto_on_startup", "section": "Sincronização",
        "label": "Sincronizar ao iniciar",
        "type": "bool", "default": True,
        "help": "Sincroniza automaticamente as fontes desatualizadas quando "
                "o WebUI inicia (mesmo efeito do botão \"Sincronizar tudo\"). "
                "[v1.28.6] Ligado por padrão — ITR/DFP/FRE/IPE ficam "
                "atualizados sem tocar no botão.",
    },
    {
        "key": "sync.stale_hours", "section": "Sincronização",
        "label": "Limite de desatualização",
        "type": "number", "default": 24, "min": 1, "max": 720, "unit": "h",
        "help": "Uma fonte é considerada desatualizada quando a última "
                "sincronização passou deste limite (Painel, página "
                "Sincronização e \"Sincronizar tudo\").",
    },
    {
        "key": "sync.schedule_hours", "section": "Sincronização",
        "label": "Agenda automática",
        "type": "number", "default": 0, "min": 0, "max": 168, "unit": "h",
        "help": "Sincroniza as fontes desatualizadas a cada N horas "
                "enquanto o WebUI estiver rodando (0 = desligado). "
                "Aplica sem reiniciar.",
    },
    # ── Painel ──
    # [v2.2.0.2] THE "Linhas por card" ROW LEFT the settings page
    # (the user's read: each card sizes by its own content now — the
    # grid height buckets own the rows). The entry stays HIDDEN so a
    # stored custom value keeps seeding _card_rows (home.py).
    {
        "key": "home.card_rows", "section": "Painel",
        "label": "Linhas por card (legado)",
        "type": "number", "default": 10, "min": 5, "max": 25,
        "unit": "linhas", "hidden": True,
        "help": "[oculto] O truncamento interno dos cards de índice "
                "(constituintes por card) — sem editor desde a grade.",
    },
    # [v2.2.0.2] THE DIGEST'S ASSET KINDS (the user's ask: "add a config
    # to select what kind of asset to show, if its BDR, regular B3
    # assets, UNITs, etc") — what the 🕰️ O que mudou / 📈 Os maiores do
    # dia movers may show. The editor is the ⚙️ Gerenciar Painel box's
    # own 🕰️ section (checkboxes); an empty/invalid list reads as ALL.
    {
        "key": "painel.digest_types", "section": "Painel",
        "label": "Tipos de ativo no 🕰️ O que mudou",
        "type": "list", "hidden": True,
        "default": [],
        "help": "[oculto] Quais tipos de ativo (acao/fii/etf/unit/bdr) "
                "aparecem nos maiores do dia — editado pelo ⚙️ Gerenciar "
                "Painel.",
    },
    {
        "key": "home.cache_seconds", "section": "Painel",
        "label": "Cache do Painel",
        "type": "number", "default": 60, "min": 5, "max": 600, "unit": "s",
        "help": "Por quanto tempo o payload do Painel fica memoizado no "
                "servidor (o conteúdo só muda quando uma sincronização roda).",
    },
    # [v1.28.3] The Painel's managed layout — the ⚙️ Gerenciar Painel box
    # (top-right icon on the landing page) is the primary editor; the
    # settings page renders a comma-joined text input as the fallback.
    # [v1.28.3] home.kpis — the macro KPI cards (the FIRST set,
    # the small boxes), organized/hidden/added like the ranking cards.
    # [v2.1.1] mistral L-O1 — the SEED-ONLY disclosure: once a grid
    # layout is saved these three lists stop driving the Painel (the
    # flat painel.layout is the widget truth); they keep working as
    # the SEED (delete painel.layout → the Painel re-seeds from them),
    # and the ⚙️ box re-saves the derived slices on every grid save so
    # the seed never goes stale.
    {
        "key": "home.kpis", "section": "Painel",
        "label": "KPIs macro (semente do grid)",
        "type": "list",
        "default": ["selic_aa", "tr", "ipca_mes", "ipca_12m",
                    "igpm_mes", "igpm_12m", "usd_brl", "eur_brl",
                    "ibov", "sp500", "nasdaq", "btc", "eth",
                    "gold", "silver", "brent", "dxy",
                    # [v2.2.1.18] the user's round — the five FX majors,
                    # ADA/SOL and the five commodities join the seed.
                    "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
                    "ada", "sol", "iron", "soy", "corn", "coffee", "pulp"],
        "help": "Os KPIs do topo do Painel, em ordem — as opções vêm das "
                "famílias do Mercado: Selic/CDI/Meta Selic mercado e "
                "CDI/Meta Selic (Juros), IPCA/IGP-M/INPC — ano (Inflação) "
                "e Poupança; os índices, criptos, comodities e FX "
                "(IBOV, S&P 500, NASDAQ, Nasdaq-100, Bitcoin, Ethereum, "
                "Cardano, Solana, Ouro, Prata, Brent, DXY, minério de "
                "ferro, soja, milho, café, celulose e os pares de câmbio "
                "USD/BRL, EUR/BRL, EUR/USD, CAD/USD, GBP/USD, JPY/USD, "
                "CNY/USD) são cotações AO VIVO "
                "(Yahoo com TradingView/Binance/Stooq/brapi como "
                "reserva). Gerencie pelo ⚙️ no canto superior direito "
                "do Painel. [v2.1.1] SEMENTE DO GRID: com um layout "
                "salvo, quem manda é o painel.layout — esta lista volta "
                "a valer se você apagar o layout (reset).",
    },
    {
        "key": "home.ticker_kpis", "section": "Painel",
        "label": "KPIs de tickers (semente do grid)",
        "type": "list", "default": ["BOVA11", "SMAL11", "IVVB11"],
        "help": "Os cards de cotação do Painel, em ordem — aceita ações, "
                "FIIs, ETFs e BDRs (ex.: PETR4, HGBS11, BOVA11, AAPL34). "
                "Gerencie pelo ⚙️ no canto superior direito do Painel. "
                "[v2.1.1] SEMENTE DO GRID: com um layout salvo, quem "
                "manda é o painel.layout — esta lista volta a valer se "
                "você apagar o layout (reset).",
    },
    {
        "key": "home.cards", "section": "Painel",
        "label": "Cards de ranking (semente do grid)",
        "type": "list",
        "default": ["ibov", "smll",
                    "negocios", "negocios_etf", "negocios_fii",
                    "negocios_bdr",
                    "volumes", "volumes_etf", "volumes_fii", "volumes_bdr",
                    "altas", "altas_etf", "altas_fii", "altas_bdr",
                    "baixas", "baixas_etf", "baixas_fii", "baixas_bdr"],
        "help": "Quais caixas de ranking aparecem no Painel e em que "
                "ordem (chaves do catálogo — cada ranking também existe "
                "nas versões ETF, FII e BDR). Gerencie pelo ⚙️ no canto "
                "superior direito do Painel. [v2.1.1] SEMENTE DO GRID: "
                "com um layout salvo, quem manda é o painel.layout — "
                "esta lista volta a valer se você apagar o layout "
                "(reset).",
    },
    # [v2.1.0] THE GRID PAINEL — the flat widget layout (the user's
    # stated next direction, now landed): one settings key holding a
    # flat list of {id, section, row, col, width} instead of the three
    # per-section ordered lists above. The `id` is the STABLE GLOBAL
    # identity (the data-painel-id every card already carries —
    # macro:ibov vs ranking:ibov never collide), `section` is
    # placement (macro/ticker/ranking/alert — an id survives moving
    # anywhere on the grid), `row`/`col` are the desktop grid
    # coordinates (mobile collapses to the saved order), and `width`
    # is the size bucket: small = 1 coluna · medium = 2 · large = 3 ·
    # full = a linha inteira. Until the first grid save this key reads
    # empty and the Painel seeds itself from the three legacy lists
    # (keeping the user's order); the first drag/⚙️ save persists it
    # and the legacy lists sunset.
    # [v2.1.1] THE HEIGHT JOINS — every entry also carries `height`
    # (the ROW UNITS it spans, 1–9 in 0,5 steps): the rows are a fixed
    # unit so a card's height never auto-resizes when neighbors move
    # (the user's ratio chain: 3 📈 macro = 1 📊 ticker; 1,5 📊 tickers
    # = 1 🃏 ranking). A 5-field line still reads (the height falls
    # back to the family default: macro 1 · ticker 3 · ranking 4,5 ·
    # alert 2).
    # [v2.1.2] mistral L-O2 — the help copy teaches the SHIPPED
    # contract (the four contradictions are gone): range 1,0–9,0 (a
    # coerce validates 1–9), the family defaults 4,5/2 (the shipped
    # ones), and the POSITIONS ARE SAVED — the keepPositions pass
    # honors them when they fit at the live column count (the drag's
    # hand-built arrangement survives reloads; what doesn't fit flows
    # by the reading order).
    {
        "key": "painel.layout", "section": "Painel",
        "label": "Layout do grid",
        "type": "layout",
        "default": [],
        "help": "O layout plano do Painel — uma linha por widget no "
                "formato id,seção,linha,coluna,tamanho[,altura] (ex.: "
                "macro:selic_aa,macro,1,1,small,1 · ticker:PETR4,"
                "ticker,2,1,medium,3 · ranking:ibov,ranking,4,1,"
                "medium,4,5 · alert:prov,alert,5,1,medium,3). Tamanhos: "
                "small (1 coluna) · medium (2) · large (3) · full "
                "(linha inteira); altura = linhas do grid (1,0–9,0 em "
                "passos de 0,5 — o padrão por família: macro 1 · "
                "ticker 3 · ranking 4,5 · alert 2). Vazio = o Painel "
                "migra as listas antigas na primeira carga. As "
                "POSIÇÕES salvas (linha/coluna) são respeitadas quando "
                "cabem na largura atual — o que não cabe reflui pela "
                "ordem de leitura; arraste os cards no próprio Painel "
                "(ou use o ⚙️) para organizar o grid.",
    },
    # [v2.0.18] The ⭐ Tickers Observados COLUMN manager (the user's
    # ask: "also make ⚙️ Gerenciar ⭐ management of only this box, to
    # add, remove and organize the columns") — which columns the
    # Painel's watchlist table shows and in what order. The ⚙️ box's ⭐
    # section owns the list; unknown keys drop at read.
    {
        "key": "home.watch_columns", "section": "Painel",
        "label": "Colunas dos ⭐ Observados",
        "type": "list",
        "default": ["ticker", "name", "sector", "price", "prev_close",
                    "open", "low_day", "high_day", "variation",
                    "low_52", "high_52", "var_52"],
        "help": "Quais colunas a tabela ⭐ Tickers Observados do Painel "
                "mostra e em que ordem (chaves do catálogo: ticker, "
                "nome, setor, preço, fech. anterior, abertura, mín/máx "
                "do dia, variação do dia, mín/máx/var de 52 semanas). "
                "Gerencie pelo ⚙️ no canto superior direito do Painel.",
    },
    # ── Carteira ── [v2.1.10] the roadmap's portfolio keys
    # [v2.2.0.2] THE CONFIG MOVES (the user's asks): both portfolio
    # keys LEFT Configurações —
    #   · the income goal is PER-SCOPE now (portfolio.income_goal_map,
    #     the ✏️ on the 🪙 Proventos meta bar writes it); this legacy
    #     GLOBAL key stays the fallback an old book keeps reading
    #     (hidden from the UI, still served by get()).
    #   · the ⭐ targets live in the ⭐ TABLE's own Alvo cell (click to
    #     edit) and in the ⚙️ Gerenciar Painel's per-ticker editor —
    #     the settings page's map row rendered "[object Object]"
    #     anyway.
    # Both stay in the SCHEMA (get()/values()/PUT answer them) with
    # "hidden": True — as_schema() skips hidden rows (see the render).
    {
        "key": "portfolio.income_goal", "section": "Carteira",
        "label": "Meta de renda passiva (legado global)",
        "type": "number", "default": 0, "min": 0, "max": 10000000,
        "unit": "R$/mês", "hidden": True,
        "help": "[oculto] O fallback global da meta de renda passiva — "
                "o ✏️ na barra da meta (aba 🪙 Proventos) escreve a "
                "meta POR ESCOPO.",
    },
    {
        "key": "portfolio.income_goal_map", "section": "Carteira",
        "label": "Metas de renda passiva por escopo",
        "type": "map", "default": {}, "hidden": True,
        "map_keys": "scope",
        "help": "[oculto] {escopo: R$/mês} — o ✏️ na barra da meta "
                "escreve a chave do escopo aberto.",
    },
    # [v2.2.0.8] THE ANNUAL GOAL — the Meta anual renda passiva bar
    # reads its OWN value (the user: "another goal value"), the same
    # per-scope map + legacy-global fallback pattern the mensal bar
    # owns; the ✏️ on the anual bar writes this scope's key.
    {
        "key": "portfolio.income_goal_year", "section": "Carteira",
        "label": "Meta anual de renda passiva (legado global)",
        "type": "number", "default": 0, "min": 0, "max": 100000000,
        "unit": "R$/ano", "hidden": True,
        "help": "[oculto] O fallback global da meta ANUAL — o ✏️ na "
                "barra azul escreve a meta por escopo.",
    },
    {
        "key": "portfolio.income_goal_year_map", "section": "Carteira",
        "label": "Metas anuais de renda passiva por escopo",
        "type": "map", "default": {}, "hidden": True,
        "map_keys": "scope",
        "help": "[oculto] {escopo: R$/ano} — o ✏️ na barra da meta "
                "anual escreve a chave do escopo aberto.",
    },
    {
        "key": "portfolio.watch_targets", "section": "Carteira",
        "label": "Preços-alvo dos ⭐",
        "type": "map", "default": {}, "hidden": True,
        "help": "[oculto] A coluna Alvo da tabela ⭐ (clique na célula) "
                "e o editor por ticker no ⚙️ Gerenciar Painel mandam "
                "aqui.",
    },
    # [v2.1.13] THE MARKET-THRESHOLD RULES (mistral's v2.1.10 review —
    # the Painel's 🌐 Alertas de mercado card family): conditions over
    # the SGS macro series and the live quotes chain, a SEPARATE family
    # from the ⚠️ Alertas de preço (market conditions, not your own
    # per-ticker limits).
    # [v2.2.1.8] THE OWN TAB (the user's ask: "take that config from
    # 🛠️ Global and make Alertas de mercado (regras) its own main tab
    # on ⚙️ Configurações right side bar"): the row is HIDDEN from the
    # Global form now (as_schema skips it) but stays in the SCHEMA —
    # values() still serves it, PUT still accepts it, and the 🌐 Alertas
    # de mercado panel section renders its own dedicated editor.
    {
        "key": "painel.market_alerts", "section": "Painel",
        "label": "Alertas de mercado (regras)",
        "type": "rules", "default": [], "hidden": True,
        "help": "[oculto do 🛠️ Global — a aba 🌐 Alertas de mercado do "
                "painel ⚙️ edita estas regras] Condições de mercado que "
                "acendem o cartão 🌐 Alertas de mercado no Painel: "
                "métrica + operação + valor (ex.: IPCA 12m acima de 5; "
                "Meta Selic mudou; BOVA11 caiu mais de 3).",
    },
    {
        "key": "painel.icons", "section": "Painel",
        "label": "Ícones das seções",
        "type": "smap", "default": {}, "hidden": True,
        "help": "[oculto] {família: emoji} — os ícones das seções do "
                "Painel e do 🔧 Gerenciar Painel (macro/ticker/ranking/"
                "star/alert/watch/digest). UMA edição muda nos dois "
                "lugares — o ✏️ na aba do 🔧 escreve aqui.",
    },
    # [v2.1.13] the digest's ONE new state — the last-visit stamp the
    # what-changed box diffs against (written by the Painel per request;
    # never edited by hand).
    {
        "key": "painel.last_visit", "section": "Painel",
        "label": "Última visita (carimbo do Painel)",
        "type": "string", "default": "",
        "help": "O carimbo da última visita ao Painel — o resumo de "
                "mudanças no topo da página lê esta data. Escrito "
                "automaticamente a cada visita; limpar força o resumo "
                "a tratar a próxima visita como a primeira.",
    },
    # ── Aparência — [v2.2.1.7] VACATED: the three cookie-backed
    # entries (Tema · Cor de destaque · Idioma) moved UP into the
    # Interface section (the 🎨/🌐 header switchers left the topbar —
    # the settings form is their only surface now).
    # ── Logs ──
    {
        "key": "logs.level", "section": "Logs",
        "label": "Nível mínimo",
        "type": "select", "default": "info",
        "options": [{"value": "info", "label": "Info (tudo)"},
                    {"value": "warning", "label": "Aviso e acima"},
                    {"value": "error", "label": "Somente erros"}],
        "help": "O que o log do sistema (ícone 📜 no topo) captura. "
                "Aplica imediatamente.",
    },
    {
        "key": "logs.buffer", "section": "Logs",
        "label": "Buffer do log",
        "type": "number", "default": 500, "min": 100, "max": 5000,
        "unit": "linhas",
        "help": "Quantas linhas ficam em memória por processo (o histórico "
                "antes do boot não existe — é um tail, não um arquivo).",
    },
]

_SCHEMA_BY_KEY: dict[str, dict[str, Any]] = {s["key"]: s for s in SCHEMA}


# [v1.28.10] The default EVOLUTION — a stored value that is EQUAL to a
# previous release's default upgrades to the CURRENT default on read (a
# virtual migration: no file rewrite — the next ⚙️ box save persists
# the new list). A user's CUSTOM list (anything that never was a
# default) is never touched. Needed the first time here: home.cards
# shipped its v1.28.3-1.28.9 default (the 8-key list) to every user
# who saved the Painel layout before v1.28.10 — without the upgrade
# the ten NEW instrument twins (ETF / FII / BDR × every ranking kind)
# would stay hidden behind the ⚙️ box instead of appearing the way the
# BDR cards always did.
_DEFAULT_UPGRADES: dict[str, list[list[str]]] = {
    "home.cards": [[
        "ibov", "smll", "negocios", "volumes", "altas", "baixas",
        "altas_bdr", "baixas_bdr"]],
    # [v2.0.18] The v1.21/v2.0.17 home.kpis default (the seven) grew
    # the LIVE indices/crypto block — a stored copy of the OLD default
    # upgrades to the CURRENT one (a custom list is served verbatim,
    # same rule as home.cards).
    # [v2.0.19] The v2.0.18 default (the twelve) grows the
    # commodities/FX block (Ouro, Prata, Brent, DXY) — and deepseek 2
    # (the P1 of this round's review): the upgrade now also catches a
    # PERMUTATION of an old default — the Painel's own
    # drag-to-reorder persists exactly that, and the old exact-match
    # rule left those users without the new keys, silently.
    # [v2.0.20] deepseek 2 — wording fixed: a permutation ONLY (the
    # set-equality below). A SUBSET (a deliberately trimmed list)
    # must NOT match — the house rule two lines down keeps trimmed
    # lists verbatim, and the old "PERMUTATION or SUBSET" comment
    # invited a future editor to "fix" that and silently re-add the
    # keys the user removed.
    # [v2.1.3] the euro twin (eur_brl) joins the default — a stored
    # copy of the v2.0.19 default upgrades to it (the virtual-migration
    # rule: what the user never decided about gets appended).
    # [v2.2.1.18] the user's own round: the FX majors (EUR/USD CAD/USD
    # GBP/USD JPY/USD CNY/USD), ADA/SOL and the five commodities join
    # the default — a stored copy of the v2.1.3 seventeen upgrades to
    # it (same rule: what the user never decided about gets appended;
    # a trimmed/custom list rides verbatim).
    "home.kpis": [[
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes",
        "igpm_12m", "usd_brl"], [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes",
        "igpm_12m", "usd_brl", "ibov", "sp500", "nasdaq",
        "btc", "eth"], [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes",
        "igpm_12m", "usd_brl", "ibov", "sp500", "nasdaq",
        "btc", "eth", "gold", "silver", "brent", "dxy"], [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes",
        "igpm_12m", "usd_brl", "eur_brl", "ibov", "sp500",
        "nasdaq", "btc", "eth", "gold", "silver", "brent", "dxy"]],
    # [v2.2.0.6] THE TAB DEFAULT SHRANK: sync + settings left the bar
    # (the side panel owns both surfaces now). A stored copy of the
    # OLD seven-tab default upgrades to the CURRENT one; a list the
    # user actually edited (any other order/content) is served
    # verbatim — a deliberate reorder is a choice, the default is not.
    # [v2.2.0.9] the five-tab default GREW "ticker" (the 🏷️ Ticker
    # page, right after mercado): a stored copy of the v2.2.0.6
    # five-tab default upgrades to it (the virtual-migration rule —
    # what the user never decided about gets appended).
    "ui.tabs": [[
        "dashboard", "carteira", "mercado", "macro", "tools",
        "sync", "settings"], [
        "dashboard", "carteira", "mercado", "macro", "tools"]],
}


def _upgraded(key: str, stored: Any, spec: dict[str, Any]) -> Any:
    """The stored value — or the CURRENT default when it equals a
    previous release's default ([v1.28.10] — see _DEFAULT_UPGRADES).

    [v2.0.19] deepseek 2 (the review round's P1): a PERMUTATION of an
    old default upgrades TOO — the ⚙️ box and the Painel's direct drag
    both save reordered lists, and the old exact-equality rule meant a
    user who dragged any macro card kept a stored permutation that
    never matched ``stored == old`` — the new keys silently never
    appeared (v2.0.18's own headline on a reordered v2.0.17 default).
    The upgrade preserves the user's order and APPENDS the keys the
    old default didn't know (what they never decided about). A TRIMMED
    list (same keys minus some — a deliberate ⚙️ removal) and a truly
    custom list (any key outside every old default) still ride
    verbatim — the house rule: what the user decided stays decided.

    [v2.1.1] painel.layout's OWN default evolution (the ratio rework):
    the heights a store carries from the rejected first cut of the
    row-unit grid were the family defaults the drag/⚙️ commits wrote —
    nobody chose 6 for a ranking card, the bucket was the seed's. An
    entry whose height still equals the PREVIOUS family default
    (ranking 6 · alert 3) upgrades to the CURRENT one (4,5 · 2) on
    read — the same virtual-migration rule as the list defaults (a
    CUSTOM height rides verbatim; macro 1 and ticker 3 never changed).

    [v2.2.1.13] THE ALERT-HEIGHT MIGRATION RETIRED (the user's
    report: "for some reason that widget i cant save when i change
    sizes, it reverts to its default" — the 📅 Próximos proventos
    card): the rule rewrote EVERY alert-section entry whose height was
    EXACTLY 3 to 2 on read. Since v2.1.10 several alert cards' own
    SEEDS ride 3 (prov · prov_last · div_heat · port at 4) — a user
    resize landing on 3,0 (the grip's own 0,5-step scale) was silently
    reverted on every read. The migration only ever needed to move the
    v2.1.1-era store once; every store has been through the walk by
    now, and the v2.1.1 height rule itself is long past (six years of
    releases later, the alert family's heights are per-KEY — a
    section-wide default rewrite has no meaning). The block is gone;
    a stored height rides verbatim, whatever it is.
    """
    if key == "painel.layout":
        # [v2.2.1.13] the alert-height rewrite left (see the
        # docstring) — a stored layout rides verbatim now.
        return stored
    if not isinstance(stored, list):
        return stored
    current = spec["default"]
    for old in _DEFAULT_UPGRADES.get(key) or ():
        if stored == old:
            return current
    for old in _DEFAULT_UPGRADES.get(key) or ():
        if stored and set(stored) == set(old):
            # keep the user's (dragged) order; append the keys only
            # the CURRENT default knows (never re-add a key they
            # deliberately removed — a permutation has all of them).
            out = [k for k in stored if k in old]
            out.extend(k for k in current if k not in old)
            return out
    return stored


class SettingsService:
    """Schema-driven settings store — one JSON file, in-memory cache."""

    def __init__(self) -> None:
        # [v1.22.1] RLock (B118): get()/values()/update() all take the
        # lock and call _maybe_reload() inside it — a future nested call
        # (get inside update, a settings-read helper) would deadlock on a
        # plain Lock. Reentrant defuses the armed trap.
        self._lock = threading.RLock()
        self._values: dict[str, Any] = {}       # stored overrides only
        # [v1.22.1] st_mtime_ns (int nanoseconds): the float st_mtime
        # loses precision on fast successive saves — a same-second
        # atomic_write could read as "unchanged" and serve stale values.
        self._loaded_mtime: int | None = None
        # [v2.2.0.5] THE RELOAD IDENTITY IS (path, mtime) — the same
        # hardening the portfolio store got this round: on a 1ms-mtime
        # filesystem a DIFFERENT root's file can carry the very same
        # mtime and a mtime-only identity would serve the previous
        # store's settings (the wandering-flake class).
        self._loaded_path: Path | None = None
        # [v2.2.0.6] deepseek 2 — the corrupt-file latch: a transient
        # read/parse failure (backup tool locking the file, a hand-edit
        # mid-save) keeps the LAST GOOD values and REFUSES updates
        # until the file parses again (the v1.22 portfolio-store
        # discipline — the old code blanked the values, marked the
        # file loaded, and the next save persisted the defaults over
        # the user's settings).
        self._load_failed: bool = False

    # ── reads ────────────────────────────────────────────────────────────────

    def _maybe_reload(self) -> None:
        """Re-read the file when its mtime changed (external edit / reload)."""
        path = _settings_path()
        try:
            mtime = path.stat().st_mtime_ns    # [v1.22.1] int, not float
        except FileNotFoundError:
            # No file yet — defaults everywhere (a fresh install), and
            # [v2.2.0.7] openai F5 — a latch left over from a corrupt
            # file HEALS when the file is genuinely gone (the service
            # must not stay save-blocked forever on an absent file).
            # [v2.2.0.8] openai F4 — the identity clears UNCONDITIONALLY
            # (the old `if self._values:` guard left the stamps when a
            # legitimately-empty file with no overrides was deleted —
            # a recreated file with the same mtime could be skipped).
            self._values = {}
            self._loaded_mtime = None
            self._loaded_path = None
            self._load_failed = False
            return
        except OSError as e:
            # [v2.2.0.7] openai F5 + mistral 5 — a stat failure that is
            # NOT "file absent" (a PermissionError from an AV lock, a
            # sharing violation, a transient fs error) means the store
            # is UNREADABLE: keep the LAST GOOD values and latch the
            # failure (update() refuses while latched). The old branch
            # blanked the values for every OSError — a transient lock
            # could let the next save persist a near-empty map over
            # the user's settings.
            # [v2.2.0.8] openai F5-adjacent / deepseek 5 — THE LATCH
            # NEVER HEALED on an mtime-preserving lock: the identity
            # early-return below ran BEFORE the latch check, so a
            # transient PermissionError (the AV scan) kept the store
            # save-blocked FOREVER — the lock lifts, the file was never
            # rewritten (mtime unchanged), and every later read
            # early-returned with _load_failed still set. The identity
            # is now CLEARED in the branch itself, so the next call
            # retries the read and heals on the first success.
            self._load_failed = True
            self._loaded_mtime = None
            self._loaded_path = None
            print(f"[webui] configurações ilegíveis (stat: {e}) — "
                  f"mantendo os últimos valores bons", file=sys.stderr)
            return
        # [v2.2.0.8] deepseek 5 — the identity skip only answers when
        # the store is HEALTHY: a latched store always retries (the
        # latch heals on the first readable file).
        if (not self._load_failed and mtime == self._loaded_mtime
                and self._loaded_path == path):
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # [v2.1.5] openai 19 — COERCED, not just filtered: the old
            # reload kept any known-key value verbatim (a hand-edited
            # `"home.ticker_kpis": 42` sailed through and TypeError'd
            # the first .map/.iter that read it). Every known key now
            # rides the SAME _coerce the writes ride; an invalid value
            # drops to the default (the file is never failed on read).
            raw = (data.items() if isinstance(data, dict) else [])
            clean: dict[str, Any] = {}
            for k, v in raw:
                spec = _SCHEMA_BY_KEY.get(k)
                if spec is None:
                    continue
                ok, coerced = self._coerce(spec, v)
                if ok:
                    clean[k] = coerced
                else:
                    print(f"[webui] configuração {k!r} inválida no "
                          f"arquivo ({v!r}) — usando o padrão",
                          file=sys.stderr)
            self._values = clean
            self._loaded_mtime = mtime
            self._loaded_path = path
            self._load_failed = False   # [v2.2.0.6] the file parses again
        except Exception as e:
            # [v2.2.0.6] deepseek 2 — CORRUPT FILE: keep the last good
            # values, do NOT mark the file loaded (the next read retries)
            # and latch the failure so update() refuses to save (a save
            # from blanked values would overwrite the user's settings
            # with defaults). The old code cleared _values, stamped the
            # identity and called it a day — the exact data-loss class
            # the portfolio store fixed in v1.22.
            self._load_failed = True
            print(f"[webui] configurações ilegíveis em {path}: {e}\n"
                  f"{traceback.format_exc()}", file=sys.stderr)

    def get(self, key: str, default: Any = None) -> Any:
        """One setting, validated against the schema (defaults for absent).

        [v1.28.10] A stored value equal to a PREVIOUS release's default
        upgrades to the current one on read (the default evolution —
        `_upgraded`); a custom value is served verbatim.
        """
        spec = _SCHEMA_BY_KEY.get(key)
        if spec is None:
            return default
        with self._lock:
            self._maybe_reload()
            if key in self._values:
                return _upgraded(key, self._values[key], spec)
        return spec["default"]

    def values(self) -> dict[str, Any]:
        """Every setting merged over its default (a copy — safe to hold).

        [v1.28.10] The default evolution applies here too (get()'s).
        """
        out: dict[str, Any] = {}
        with self._lock:
            self._maybe_reload()
            stored = dict(self._values)
        for spec in SCHEMA:
            k = spec["key"]
            out[k] = (_upgraded(k, stored[k], spec) if k in stored
                      else spec["default"])
        return out

    # ── writes ───────────────────────────────────────────────────────────────

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Validate + persist a {key: value} patch.

        Returns {"ok": True, "applied": [keys], "values": {...}} or
        {"ok": False, "errors": {key: PT-BR message}} — ALL keys are
        validated BEFORE anything is written (no partial saves).
        """
        errors: dict[str, str] = {}
        coerced: dict[str, Any] = {}
        for key, value in (patch or {}).items():
            spec = _SCHEMA_BY_KEY.get(key)
            if spec is None:
                errors[key] = "Configuração desconhecida."
                continue
            ok, val_or_msg = self._coerce(spec, value)
            if ok:
                coerced[key] = val_or_msg
            else:
                errors[key] = val_or_msg
        if errors:
            return {"ok": False, "errors": errors}

        with self._lock:
            self._maybe_reload()
            if self._load_failed:
                # [v2.2.0.6] deepseek 2 — the file is unreadable: a save
                # from (possibly stale) memory is refused until the file
                # parses again — the values the file would contribute are
                # unknown, and "✅ Salvo" would lie about what persisted.
                return {"ok": False,
                        "errors": {"_": "O arquivo de configurações está "
                                        "ilegível — salvar está bloqueado "
                                        "até ele voltar a abrir (evita "
                                        "sobrescrever com padrões). Verifique "
                                        "webui_settings.json."}}
            merged = dict(self._values)
            merged.update(coerced)
            # [v2.2.0.6] openai F9 — ONE captured path for the whole
            # write transaction: the old code evaluated _settings_path()
            # three times (write, mtime stamp, identity stamp) — a
            # memory_root change mid-save could write to root A while
            # stamping root B as the loaded identity, then keep serving
            # A's values as if B were current.
            path = _settings_path()
            atomic_write(path, json.dumps(merged, indent=2, ensure_ascii=False))
            self._values = merged
            # The atomic write's mtime becomes the new baseline.
            try:
                self._loaded_mtime = path.stat().st_mtime_ns
                self._loaded_path = path   # [v2.2.0.5] paired
            except OSError:
                pass
        return {"ok": True, "applied": sorted(coerced.keys()),
                "values": self.values()}

    @staticmethod
    def _coerce(spec: dict[str, Any], value: Any) -> tuple[bool, Any | str]:
        """Validate one value against its spec. (ok, value | PT-BR error)."""
        t = spec["type"]
        if t == "bool":
            if isinstance(value, bool):
                return True, value
            if isinstance(value, str) and value.lower() in ("true", "false"):
                return True, value.lower() == "true"
            if isinstance(value, int) and value in (0, 1):
                return True, bool(value)
            return False, "Esperado verdadeiro/falso."
        if t == "number":
            try:
                n = int(value) if not isinstance(value, bool) else None
                if n is None:
                    raise ValueError
            except (TypeError, ValueError):
                return False, "Esperado um número inteiro."
            if spec.get("min") is not None and n < spec["min"]:
                return False, f"Mínimo {spec['min']}."
            if spec.get("max") is not None and n > spec["max"]:
                return False, f"Máximo {spec['max']}."
            return True, n
        if t == "select":
            opts = {o["value"] for o in spec.get("options", [])}
            if value in opts:
                return True, value
            return False, "Opção inválida."
        if t == "string":
            s = str(value)[:200]
            return True, s
        if t == "smap":
            # [v2.2.0.6] THE SECTION-ICON MAP ({family: emoji}) — a
            # SHORT-STRING map (the "map" type coerces numbers, the
            # painel.icons values are emoji). Junk drops individually;
            # the value cap is 16 chars (an emoji + a space), the key
            # cap 40.
            out_s: dict[str, str] = {}
            if isinstance(value, dict):
                for k, v in value.items():
                    ks = str(k).strip()[:40]
                    vs = str(v or "").strip()[:16]
                    if ks and vs:
                        out_s[ks] = vs
            elif isinstance(value, str) and value.strip():
                for part in re.split(r"[;\n]+", value):
                    if ":" not in part:
                        continue
                    k, _, v = part.partition(":")
                    ks, vs = k.strip()[:40], v.strip()[:16]
                    if ks and vs:
                        out_s[ks] = vs
            if len(out_s) > 40:
                out_s = dict(list(out_s.items())[:40])
            return True, out_s

        if t == "pgrids":
            # [v2.2.0.6] THE PER-PAGE GRID LAYOUTS — one {view:
            # [entries]} map (the 🔧 Gerenciar Grid owns the surface;
            # hidden from the settings page). Entries carry the
            # painel.layout vocabulary minus the section field (a
            # page grid has ONE family): {id, row, col, width,
            # height, hidden?}. Junk entries/views drop individually —
            # the card ids are re-validated client-side at render
            # time (unknown ids flow at the end, stale ids vanish).
            if not isinstance(value, dict):
                return False, "Esperado o mapa de grids por página."
            out_g: dict[str, list] = {}
            for k, entries in value.items():
                if not isinstance(k, str) or not k.strip() or len(k) > 80:
                    continue
                if not isinstance(entries, list):
                    continue
                clean = []
                for x in entries[:80]:
                    if not isinstance(x, dict):
                        continue
                    cid = str(x.get("id") or "").strip()
                    if not cid or len(cid) > 60 or any(
                            c in cid for c in ",|;+"):
                        continue
                    try:
                        # [v2.2.0.7] −1 = NEVER PLACED (the packer's own
                        # sentinel — a missing coordinate flows; the
                        # old `or 0` fabricated a real 0,0 position for
                        # every fresh card and pass-1 honored it)
                        # [v2.2.0.10] an explicit JSON null is the SAME
                        # as missing: int(None) raised TypeError and the
                        # try/except dropped the WHOLE entry (a client
                        # that ships row/col nulls lost its card) — both
                        # shapes map to the −1 sentinel now.
                        row = x.get("row")
                        row = -1 if row is None else int(row)
                        col = x.get("col")
                        col = -1 if col is None else int(col)
                        if row > 400:
                            row = 400
                        if col > 24:
                            col = 24
                        if row < -1 or col < -1:
                            continue
                    except (TypeError, ValueError):
                        continue
                    width = str(x.get("width") or "small").strip()
                    if width not in ("small", "medium", "large", "full"):
                        try:
                            width = str(max(1, min(16, int(width))))
                        except (TypeError, ValueError):
                            continue
                    try:
                        height = round(float(x.get("height") or 1), 1)
                    except (TypeError, ValueError):
                        height = 1.0
                    clean.append({"id": cid, "row": row, "col": col,
                                 "width": width,
                                 "height": max(1.0, min(9.0, height)),
                                 **({"hidden": True}
                                    if x.get("hidden") else {})})
                if clean:
                    out_g[k.strip()] = clean
            # [v2.2.0.11] deepseek 4 — THE FOCUS-SPLIT MIGRATION: the
            # macro Focus pane split into three (tab-macro-focus →
            # tab-macro-focus_ipca/_selic/_cambio), so a saved layout
            # for the OLD key no longer matched any registered view —
            # the user's arrangement was silently orphaned. The old
            # key's entries copy to each new pane; the per-card ids the
            # new panes don't know drop at the client's own resolve
            # (the v2.1.13.1 contract), so each pane keeps exactly the
            # cards it owns. The old key itself retires.
            legacy = out_g.pop("tab-macro-focus", None)
            if legacy:
                for new_key in ("tab-macro-focus_ipca",
                                "tab-macro-focus_selic",
                                "tab-macro-focus_cambio"):
                    if new_key not in out_g:
                        out_g[new_key] = [dict(e) for e in legacy]
            return True, out_g

        if t == "map":
            # [v2.1.10] A {key: number} map (portfolio.watch_targets — the
            # ⭐ watchlist's per-ticker target prices). Accepts a real
            # dict (the table's per-cell edit) or a compact string
            # ("PETR4: 38, VALE3: 62,50" — the settings page's fallback
            # text input; pt-BR comma decimals ride). Values must be
            # positive numbers; junk keys/values DROP individually
            # (never fail the whole save on one bad cell), the cap is
            # 200 entries.
            # [v2.1.12] openai's ⭐ Alvo direction: a value may be
            # {"price": n, "dir": "acima"|"abaixo"} (the target's own
            # SIDE — a BUY target below the current price reads 🎯 when
            # the price FALLS to it, a SELL target above when it RISES).
            # A bare number stays valid (the reader infers the side
            # from the current close).
            out: dict[str, Any] = {}
            if isinstance(value, dict):
                items: list[tuple[str, Any]] = list(value.items())
            elif isinstance(value, str):
                items = []
                # pairs split on ;/newline ONLY — the comma is the
                # pt-BR decimal inside the values ("129,90")
                for part in re.split(r"[;\n]+", value):
                    if not part.strip():
                        continue
                    if ":" not in part:
                        continue
                    k, v = part.split(":", 1)
                    items.append((k, v))
            else:
                return False, "Esperado um mapa ticker: valor."
            # [v2.2.0.2] THE KEY FLAVOR: "ticker" (default — upper +
            # alnum, the ⭐ targets) or "scope" (the carteira's
            # scope strings — "all" / "user:<id>" / "account:<id>",
            # lower-case with colons, the income-goal map's own keys).
            key_flavor = spec.get("map_keys", "ticker")
            for k, v in items:
                if key_flavor == "scope":
                    ks = str(k).strip()[:64]
                    if not (ks and all(c.isalnum() or c == ":"
                                       for c in ks)):
                        continue
                else:
                    ks = str(k).strip().upper()[:12]
                # [v2.1.12] the {price, dir} shape unwraps here — "dir"
                # reads acima/abaixo (junk falls back to the reader's
                # inference at read time)
                direction: str | None = None
                if isinstance(v, dict):
                    _d = str(v.get("dir") or "").strip().lower()
                    if _d in ("acima", "abaixo"):
                        direction = _d
                    v = v.get("price")
                vs = (str(v).strip().replace(",", ".")
                      if isinstance(v, str) else v)
                # junk cells drop individually, never fail the whole
                # save — each flavor's OWN key rule (ticker: A-Z0-9;
                # scope: alnum + the colon).
                if not ks:
                    continue
                if key_flavor == "scope":
                    if not all(c.isalnum() or c == ":" for c in ks):
                        continue
                elif not ks.isalnum():
                    continue
                try:
                    fv = float(vs)
                except (TypeError, ValueError):
                    continue
                if fv <= 0 or fv > 1e9:
                    continue
                if direction:
                    out[ks] = {"price": round(fv, 4), "dir": direction}
                else:
                    out[ks] = round(fv, 4)
            if len(out) > 200:
                return False, "Máximo de 200 entradas."
            return True, out
        if t == "rules":
            # [v2.1.13] THE MARKET-THRESHOLD RULES (the Painel's 🌐
            # card): a list of {metric, op, value?, label?} dicts.
            # Metrics: the SGS whitelist + quote:TICKER; ops: the
            # comparison + movement set. Invalid rules DROP individually
            # (never fail the whole save on one bad row); the cap is 40
            # rules. A comparison op REQUIRES a numeric value; the
            # movement ops (mudou/subiu/caiu) take the % threshold
            # (0 = any move).
            _METRICS = {"ipca_12m", "igpm_12m", "selic_aa", "meta_selic",
                        "cdi_aa", "usd_brl", "eur_brl"}
            _OPS = {">", ">=", "<", "<=", "changed", "rose", "fell"}
            if not isinstance(value, list):
                return False, "Esperado uma lista de regras."
            out_r: list[dict[str, Any]] = []
            for r in value:
                if not isinstance(r, dict):
                    continue
                metric = str(r.get("metric") or "").strip()
                if metric.startswith("quote:"):
                    tk = metric[6:].strip().upper()
                    # [v2.1.13.1] the editor's own placeholder option
                    # never survives a save (hand-edited settings file).
                    if tk == "__OTHER__":
                        continue
                    if not tk or not tk.isalnum() or len(tk) > 12:
                        continue
                    metric = "quote:" + tk
                elif metric not in _METRICS:
                    continue
                op = str(r.get("op") or "").strip()
                if op not in _OPS:
                    continue
                label = str(r.get("label") or "").strip()[:60]
                v = r.get("value")
                if isinstance(v, str):
                    v = v.strip().replace(",", ".")
                try:
                    fv = float(v) if v not in (None, "") else None
                except (TypeError, ValueError):
                    fv = None
                if op in (">", ">=", "<", "<="):
                    if fv is None:
                        continue          # comparison needs a value
                rule: dict[str, Any] = {"metric": metric, "op": op}
                if fv is not None:
                    rule["value"] = round(fv, 4)
                if label:
                    rule["label"] = label
                out_r.append(rule)
            if len(out_r) > 40:
                return False, "Máximo de 40 regras."
            return True, out_r
        if t == "list":
            # [v1.28.3] Ordered list of short strings. Accepts a real list
            # (the dedicated manage UI) or a comma/space-separated string
            # (the settings page's text input). Deduped, order preserved.
            if isinstance(value, list):
                raw = [str(x) for x in value]
            elif isinstance(value, str):
                raw = re.split(r"[,\s]+", value.strip()) if value.strip() else []
            else:
                return False, "Esperado uma lista de valores."
            seen: set[str] = set()
            out: list[str] = []
            for x in raw:
                x = x.strip()[:24]
                if x and x not in seen:
                    seen.add(x)
                    out.append(x)
            if len(out) > 40:
                return False, "Máximo de 40 itens."
            return True, out
        if t == "layout":
            # [v2.1.0] THE GRID PAINEL — the flat widget layout. Accepts
            # a real list of {id, section, row, col, width[, height]}
            # dicts (the Painel's own drag / the ⚙️ box) or the settings
            # page's multi-line fallback string (one "id,section,row,
            # col,width[,height]" per line — commas or pipes). Invalid
            # lines/fields are dropped (never fail the whole save on one
            # bad row); the ids are validated against the WIDGET UNIVERSE
            # at render time (home.py), not here.
            # [v2.1.1] (a) the HEIGHT field joins the line (row units
            # 1,0–9,0 in 0,5 steps — the ⚙️ select's own language; a
            # 5-field line still reads — the family default applies:
            # macro 1 · ticker 3 · ranking 4,5 · alert 2); (b)
            # minimax 5 — a NON-EMPTY input where NO line validated is
            # an ERROR, not a silent wipe: an all-malformed save used to
            # persist [] which reads "unset" server-side and the Painel
            # silently re-seeded (the user's saved arrangement wiped);
            # (c) the row clamp rises to 400 (mistral grid-flag #2 — the
            # 80-widget ceiling × row spans can legally pass 40; the
            # coordinates are advisory anyway).
            # [v2.1.1 · the ratio rework] (d) the height accepts the
            # pt-BR comma half ("4,5" splits into a 7th part — the
            # "N,5" tail is rejoined) and a row/col of 0 = NEVER PLACED
            # (the seed's sentinel — the client flows the entry at the
            # live column count).
            # [v2.1.1] mistral grid-flag #1 — the dict-form rebuild
            # joins EXACTLY these fields: adding a future per-widget
            # field means extending BOTH this join and the parser (the
            # round-trip is the contract; a forgotten half silently
            # drops the field on every save).
            # [v2.1.5] THE OPTS FIELD JOINS (the 7th field) — the
            # per-widget options (minimax F4 + claude 5 + qwen: row
            # counts, range selectors): encoded compactly as
            # "k:v+k:v" (the pair separator '+' and the inner ':' are
            # outside the line's own [,|;] split set — a JSON object
            # would break the round-trip on its commas).
            rows_raw: list[str] = []
            if isinstance(value, list):
                for x in value:
                    if isinstance(x, dict):
                        # [v2.1.1 · the ratio rework] the height joins in
                        # the DOT decimal form (4.5 — the pt-BR "4,5" would
                        # split on the line's own comma separator).
                        def _fld(k: str) -> str:
                            v = x.get(k)
                            if k == "height":
                                try:
                                    return f"{float(v):.1f}" \
                                        if v is not None else ""
                                except (TypeError, ValueError):
                                    return ""
                            if k == "opts":
                                if not isinstance(v, dict):
                                    return ""
                                pairs = []
                                for ok, ov in v.items():
                                    ok = str(ok).strip()
                                    ov = str(ov).strip()[:24]
                                    # [v2.1.6] minimax 2 + openai 13 —
                                    # the encoder REJECTS the line's own
                                    # separators ("," "|" ";") inside
                                    # opts keys AND values: the old
                                    # filter missed , and ;, so an opts
                                    # value carrying one produced a
                                    # >7-part line the parser dropped
                                    # WHOLE (the widget vanished from
                                    # the Painel with a 200 OK).
                                    if (not ok or not ov
                                            or any(c in ok
                                                   for c in ",|;+:")
                                            or any(c in ov
                                                   for c in ",|;+")):
                                        continue
                                    pairs.append(ok + ":" + ov)
                                return "+".join(pairs[:6])
                            # 0 is a REAL value (the seed's row/col 0 =
                            # never placed) — `v or ""` ate it and the
                            # entry dropped as malformed.
                            return "" if v is None else str(v)
                        rows_raw.append("|".join(
                            _fld(k) for k in ("id", "section", "row",
                                              "col", "width", "height",
                                              "opts")))
                    elif isinstance(x, str):
                        rows_raw.append(x)
            elif isinstance(value, str):
                rows_raw = re.split(r"[\r\n]+", value)
            else:
                return False, "Esperado o layout do grid (lista ou linhas)."
            out_l: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            n_input = 0            # the non-empty lines that tried
            for line in rows_raw:
                if not str(line or "").strip():
                    continue        # blank line — nothing to try
                # [v2.1.6] minimax 2 + openai 13 — POSITIONAL-SAFE
                # SPLIT. The old `if p.strip()` filter DELETED empty
                # fields, shifting every later field one slot left: an
                # entry with a blank height ("id|sec|r|c|w||rows:5")
                # landed its OPTS in the height slot and dropped the
                # options entirely. Empty fields keep their positions
                # now — the height's family default fills a blank slot
                # below, exactly like the dict-form always did.
                parts = [p.strip() for p in re.split(r"[,|;]", line)]
                # trailing empties beyond the opts slot (a line ending
                # "…|w|" or "…|w||") pop back to ≤ 7 fields without
                # shifting anything.
                while len(parts) > 7 and parts[-1] == "":
                    parts.pop()
                # the pt-BR comma half — "…,tamanho,4,5" splits into a
                # 7th part; rejoin the "N,5" tail ("4,0" too). The
                # [v2.1.5] opts field never collides: a bare "5"/"0"
                # 7th part is the height tail, an opts field always
                # reads "k:v[+k:v]".
                if (len(parts) == 7 and re.fullmatch(r"[1-9]", parts[5])
                        and parts[6] in ("5", "0")):
                    parts = parts[:5] + [parts[5] + "." + parts[6]]
                # …and the 8-part case: height tail AND an opts field.
                if (len(parts) == 8 and re.fullmatch(r"[1-9]", parts[5])
                        and parts[6] in ("5", "0")
                        and ":" in parts[7]):
                    parts = (parts[:5] + [parts[5] + "." + parts[6]]
                             + [parts[7]])
                if len(parts) == 5:
                    parts.append("")          # the height's family default
                if len(parts) < 5 or len(parts) > 7:
                    n_input += 1
                    continue          # a malformed line drops (named)
                n_input += 1
                wid, sec, row_s, col_s, width, height_s = parts[:6]
                opts_s = parts[6] if len(parts) == 7 else ""
                # [v2.1.3] the width speaks BUCKETS or a NUMERIC column
                # count 1..16 (the resize grip writes the number — the
                # home._valid_width contract, mirrored here without the
                # import cycle).
                width_v: Any = None
                if width in ("small", "medium", "large", "full"):
                    width_v = width
                elif width.isdigit() and 1 <= int(width) <= 16:
                    width_v = int(width)
                # [v2.1.15.5] "star" joins the families (the ⭐
                # Carteiras cards — one id per starred account).
                if (not wid or wid in seen_ids
                        or sec not in ("macro", "ticker", "ranking",
                                       "alert", "star")
                        or width_v is None):
                    continue
                # an invalid height falls back to the FAMILY DEFAULT (a
                # typo in the height column never costs the whole widget
                # — the minimax-5 class; the drag/⚙️ never write one).
                height = None
                if height_s:
                    try:
                        height = round(float(height_s.replace(",", ".")) * 2) / 2
                    except (TypeError, ValueError):
                        height = None
                if height is None or not (1 <= height <= 9):
                    height = {"macro": 1, "ticker": 3, "ranking": 4.5,
                              "alert": 2, "star": 4.5}[sec]
                try:
                    row = max(0, min(400, int(row_s)))
                    col = max(0, min(24, int(col_s)))
                except (TypeError, ValueError):
                    continue
                # [v2.1.5] the opts field — "k:v+k:v" back to a dict
                # (the known keys today: rows 1..20 for the ranking
                # cards; unknown keys drop, never fail the save).
                # [v2.2.1.16] the fit:1 vocabulary LEFT with the macro
                # composite it served (the user's revert — no fit
                # migration exists anymore; the key drops silently
                # again, the pre-v2.2.1.15 contract).
                opts: dict[str, Any] = {}
                for pair in (opts_s.split("+") if opts_s else []):
                    if ":" not in pair:
                        continue
                    ok, ov = pair.split(":", 1)
                    ok = ok.strip()
                    if ok == "rows":
                        try:
                            _rv = int(ov)
                            if 1 <= _rv <= 20:
                                opts["rows"] = _rv
                        except (TypeError, ValueError):
                            pass
                seen_ids.add(wid)
                out_l.append({"id": wid[:40], "section": sec,
                              "row": row, "col": col, "width": width_v,
                              "height": height,
                              **({"opts": opts} if opts else {})})
            if n_input and not out_l:
                return False, ("Nenhuma linha válida no layout — nada "
                               "foi alterado (formato: id,seção,linha,"
                               "coluna,tamanho[,altura]).")
            if len(out_l) > 80:
                return False, "Máximo de 80 widgets."
            return True, out_l
        return False, "Tipo não suportado."

    # ── rendering ────────────────────────────────────────────────────────────

    def as_schema(self, overrides: dict[str, Any] | None = None) -> list[dict]:
        """Render-ready schema: sections with settings + current values.

        ``overrides`` win over stored values (the settings page seeds
        ui.theme/ui.locale from the request cookies — the cookie is the
        truth for those, the file only mirrors the last save).
        """
        vals = self.values()
        if overrides:
            vals.update({k: v for k, v in overrides.items()
                         if k in _SCHEMA_BY_KEY})
        sections: list[dict] = []
        by_section: dict[str, list[dict]] = {}
        for spec in SCHEMA:
            # [v2.2.0.2] HIDDEN rows: in the SCHEMA (get()/values()/PUT
            # answer them — the moved editors write through this same
            # service) but NOT in the rendered sections — the settings
            # page only shows what has an editor THERE.
            if spec.get("hidden"):
                continue
            entry = dict(spec)
            entry.pop("hidden", None)
            entry["value"] = vals.get(spec["key"], spec["default"])
            by_section.setdefault(spec["section"], []).append(entry)
        for name, settings in by_section.items():
            sections.append({"name": name, "settings": settings})
        return sections


# ── module-level singleton (imported by syslog, sync, home, app, routes) ─────
_settings_service = SettingsService()


def settings_service() -> SettingsService:
    return _settings_service
