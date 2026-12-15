<- Back to [WebUI Overview](../WEBUI.md)

# 🏗️ WebUI Architecture

> File map, design decisions, and data flow for the Brazilian Financial Data WebUI.

Last updated: 2026-11-30 (v1.28.12 — the review round: ports.py the seam, _fmt.py, the boundary guard v2, the security fixes; see [SPINOFF.md](SPINOFF.md))

---

## File Map

```text
agent/
├── webui.py                          # Single-command entry point (python webui.py)
├── core/
│   └── db_wal.py                     # SQLite WAL mode setup (concurrent read/write)
├── webui/                            # WebUI package
│   ├── __init__.py                   # Package marker
│   ├── app.py                        # FastAPI app factory (mounts routes + static + gateway)
│   ├── templating.py                 # ONE shared Jinja2Templates env (__file__-relative)
│   ├── adapters/                     # [v1.7] Section payload contract + subtab registry
│   │   ├── contract.py               # Payload/section shapes + builders + validation
│   │   └── registry.py               # "<family>:<sub>" registry + dispatch() + service singletons
│   ├── i18n.py                       # JSON-based i18n (t() function, locale negotiation)
│   ├── theme.py                      # CSS variable theme registry (JSON theme files)
│   ├── routes/                       # HTTP route modules
│   │   ├── pages.py                  # HTML page routes (/webui/*)
│   │   ├── api.py                    # JSON + HTMX partial routes (/api/webui/*)
│   │   ├── sync.py                   # SSE sync progress (/api/webui/sync/*)
│   │   ├── preflight.py              # [v1.7] Pre-flight checks (/api/webui/preflight/*)
│   │   └── system.py                 # [v1.20] System log + settings (/api/webui/logs|settings*)
│   ├── services/                     # Service layer (ONLY place that imports skills)
│   │   ├── company.py                # Company header + ratios + price series
│   │   ├── price.py                  # Preço tab (OHLCV, indicators, volatility, volume, Fibonacci)
│   │   ├── financials.py             # Financeiro tab (TTM overview + 5-statement single fetch; [v1.26.1] webui_payloads cache)
│   │   ├── valuation.py              # Valuation tab (ratios mode + report-builder sections)
│   │   ├── historical.py             # [v1.24] Histórico tab (17 metrics × 5A — heatmap/bands/trend)
│   │   ├── backtest.py               # [v1.25] Backtest — the interactive simulator ([v1.28.1] a Ferramentas tool: per-ticker meta/run endpoints, picker-driven)
│   │   ├── governance.py             # [v1.26] Governança tab (CGVN score/práticas — the self-assessment)
│   │   ├── ipe.py                     # [v1.26] Informações Periódicas tab (the IPE events explorer — its own tab)
│   │   ├── proventos.py              # Proventos tab (B3 ∪ DDM events + yield at ex-date; [v1.26.1] IPE announcements)
│   │   ├── options.py                # [v1.8] Opções tab (chain, activity, IV, positions)
│   │   ├── shareholders.py           # [v1.9] Acionistas tab (fre.db + dfp.db)
│   │   ├── insiders.py               # [v1.10] Insiders tab (vlmo.db)
│   │   ├── macro.py                  # [v1.11] Macro page (SGS numerics — shared by home.py)
│   │   ├── focus.py                  # [v1.12] Mercado Focus family
│   │   ├── fluxo.py                  # [v1.13] Mercado Fluxo family
│   │   ├── indexes.py                # [v1.14] Mercado Índices family
│   │   ├── inflation.py              # [v1.15] Mercado Inflação family
│   │   ├── juros.py                  # [v1.16] Mercado Juros family
│   │   ├── poupanca.py               # [v1.23] Mercado Poupança family (× IPCA × CDI)
│   │   ├── acoes.py                  # [v1.17] Mercado Ações family
│   │   ├── dividendos.py             # [v1.18] Mercado Proventos family (BDR split)
│   │   ├── home.py                   # [v1.19] Painel landing (THREE sets: managed macro KPIs + ticker KPI cards + ranked cards, TTL memo; v1.28.3 — the 23-key catalog, the banded ticker card, the standardized ranking row)
│   │   ├── sync.py                   # Freshness check + background sync + SSE pub/sub + scheduler
│   │   ├── preflight.py              # [v1.7] Pre-flight checklist (DBs, system, adapters, config)
│   │   ├── settings.py               # [v1.20] Schema-driven settings store (webui_settings.json)
│   │   └── syslog.py                 # [v1.20] System log ring buffer + request middleware + logging handler + [v1.28.1] the print() tee (the terminal tail)
│   ├── templates/                    # Jinja2 templates
│   │   ├── base.html                 # Shell: sidebar + topbar + content area + 📜 log drawer
│   │   ├── pages/                    # Full HTML pages (extend base.html)
│   │   │   ├── dashboard.html        # [v1.19] Painel (KPI row + [v1.28.1] ETF row + 7 cards + bottom sync box)
│   │   │   ├── company.html          # Company view (header + tabs)
│   │   │   ├── macro.html            # Macro indicators
│   │   │   ├── mercado.html          # Mercado page (family pills + subtabs)
│   │   │   ├── tools.html           # [v1.27] Ferramentas page (Comparação + Screener + [v1.28.1] Backtest: pickers + grid/charts/simulator)
│   │   │   ├── sync.html             # Sync status + pre-flight panel + SSE log
│   │   │   └── settings.html         # [v1.20] Schema-driven settings (JS-rendered form)
│   │   └── partials/                 # HTMX fragments (no <html> wrapper)
│   │       ├── search_results.html   # Ticker search dropdown
│   │       ├── identity_card.html    # Persistent identity header (all tabs)
│   │       ├── sync_status.html      # Freshness table (Sync page + Dashboard)
│   │       ├── sync_box.html         # [v1.19] Compact collapsed sync box (Painel bottom)
│   │       ├── preflight_panel.html  # [v1.7] Grouped checks card (Sync page)
│   │       ├── preflight_banner.html # [v1.7] One-line diagnosis (Dashboard)
│   │       ├── tab_visao_geral.html  # Visão Geral tab (reg tables + chart)
│   │       ├── tab_preco.html        # Preço tab shell (5 lazy subtabs)
│   │       ├── tab_financials.html   # Financeiro tab shell (2 lazy subtabs)
│   │       ├── tab_valuation.html    # Valuation tab shell (5 lazy subtabs)
│   │       ├── tab_proventos.html    # Proventos tab shell (3 lazy subtabs)
│   │       ├── tab_options.html      # [v1.8] Opções tab shell
│   │       ├── tab_shareholders.html # [v1.9] Acionistas tab shell
│   │       └── tab_insiders.html     # [v1.10] Insiders tab shell
│   ├── static/                       # Static assets (CSS, JS, vendor)
│   │   ├── favicon.svg               # Teal bar-chart icon
│   │   ├── css/app.css               # 3-layer token system + layout + components
│   │   ├── js/modules/            # [v2.2.2.2] the app.js split — NINE ordered plain
│   │   │                          # script modules (00-bootstrap → 80-settings-boot),
│   │   │                          # one shared global scope, no bundler
│   │   └── vendor/                   # Vendored JS (local, no CDN)
│   │       ├── htmx.min.js           # HTMX 2.0 (50 KB)
│   │       ├── alpine.min.js         # Alpine.js 3.x (44 KB)
│   │       ├── chart.umd.min.js      # Chart.js 4.4 (205 KB)
│   │       ├── hammer.min.js         # Hammer.js (touch gestures for chart zoom)
│   │       └── chartjs-plugin-zoom.min.js  # Zoom plugin (Ctrl+wheel, Shift+drag)
│   ├── themes/                       # Theme JSON files
│   │   ├── dark.json                 # Dark theme tokens
│   │   └── light.json                # Light theme tokens
│   └── locales/                      # i18n JSON files
│       ├── pt-BR.json                # Portuguese (default)
│       └── en-US.json                # English
└── docs/webui/                       # This documentation
```

## Source Code Reference

| File | Purpose |
|------|---------|
| `webui.py` | Entry point — parses CLI args, runs WAL setup, launches uvicorn |
| `webui/ports.py` | [v1.28.11] THE seam — the only `core.*`/`tools.*` import site (atomic_write, cfg, the report formatters); at the spin-off cut only this file's import lines repoint (see [SPINOFF.md](SPINOFF.md)) |
| `webui/services/_fmt.py` | [v1.28.11] The ONE home of the shared PT-BR cell formatters (fmt_date/br_month/pct/brl2/brl4) + the documented variant list (the domain display helpers stay with their domains — SPINOFF.md §4.5) |
| `core/db_wal.py` | Sets `PRAGMA journal_mode=WAL` on every SQLite DB at startup |
| `webui/app.py` | FastAPI app factory — mounts routes, static files, existing gateway; [v1.22] `CrossSiteGuardMiddleware` (pure ASGI, every router): cross-site mutations rejected (`Sec-Fetch-Site: cross-site` always; non-loopback `Origin` unless `WEBUI_ALLOW_LAN=1`) + JSON bodies must be `application/json` |
| `webui/adapters/contract.py` | [v1.7] Section payload contract — shapes, builders, validation |
| `webui/adapters/registry.py` | [v1.7] Subtab adapter registry + `dispatch()` + memoized service singletons |
| `webui/i18n.py` | JSON i18n — `t()` function, locale negotiation, `available_locales()` |
| `webui/theme.py` | Theme registry — `render_theme_css()`, `available_themes()` |
| `webui/services/company.py` | Company data — wraps `build_company_header()` + `compute_all_ratios()` |
| `webui/services/price.py` | Price data — wraps `ohlcv_series` + `compute_sma` + indicators + Bollinger + Fibonacci |
| `webui/services/financials.py` | Financeiro tab — TTM overview + all-5-statements single fetch; [v1.26.1] both payloads cached in `webui_payloads` (data_sources/_cache.py) keyed by the DFP+ITR × COTAHIST composite fingerprint — rebuilds automatically on new demonstrações/cotações, hits carry the ⚡ provenance note |
| `webui/services/valuation.py` | Valuation tab — ratios mode + report-builder sections |
| `webui/services/historical.py` | [v1.24] Histórico tab — 17 metrics vs their own 5A history (direction-aware heatmap + band charts + trend), ONE engine-cache-scoped build per ticker w/ TTL | 
| `webui/services/backtest.py` | [v1.25] Backtest — the interactive simulator: parametrized engine (8 strategies w/ editable thresholds, position sizing, stop/take on close, fee guard), the bdi=2 + per-date-dedupe clean price fetch, meta() form catalog + run() payload (KPIs, curves ≤1200 pts, trade log); the skill's static modes stay untouched (shared data layer). [v1.28.1] MOVED to the Ferramentas page — the company tab is gone, the per-ticker endpoints stay, the picker (?b= deep link) drives them; chart axes/tooltips in dd/mm/aaaa, aligned trade log/Cenários headers, +2 KPI cards (retorno médio, tempo médio) |
| `webui/services/governance.py` | [v1.26] Governança tab — CGVN only: overview (score KPIs, four-bucket donut, per-chapter bars, score evolution across filings — generic payload) + practices (the per-filing table + filters); degrades with a PT-BR hint naming the sync source |
| `webui/services/ipe.py` | [v1.26] Informações Periódicas tab — the IPE faceted events explorer over `ipe.browse()` (AGO/AGE, avisos, fatos relevantes…), split from Governança into its own tab: CGVN = self-assessment, IPE = what the company filed; anos facet chronological (newest first) |
| `webui/services/proventos.py` | Proventos tab — B3 ∪ DDM merged events (no duplicates) + yield at ex-date; [v1.26.1] the Anúncios de Proventos — CVM (IPE) cross-reference section (data → CVM PDF link) |
| `webui/services/home.py` | [v1.19] Painel landing — THREE separate sets (v1.28.3, the user's review): the MANAGED macro KPI cards (`home.kpis` selects + orders the 23-key catalog: the v1.21 seven + the Mercado families COMPLETE — CDI/Meta Selic [SGS], INPC [ddm-inflation], Poupança [ddm-poupanca], the Juros "mercado" twins Selic/CDI/Meta mercado mês/12m [ddm-juros] and the ano acumulados IPCA/IGP-M/INPC — ano + Poupança — ano; per-KPI degradation, lazy per-slug family reads — the IPCA/IGP-M (mês)/(12m) cards still ride SGS) + the TICKER KPI CARDS (one per `home.ticker_kpis` entry — ANY share-like instrument with the Ação/FII/ETF/BDR badge, `quotes_for()` fallback, `range_52w()` for Máx/Mín 52 sem + `pos_52`, `series_52w()` for the spark, the day volume, the price pill; rendered in THREE horizontal bands — header (identity left, pill + % right) · the full-width 52-week chart with the value's dashed reference line + the position bar · the Mín/Máx/Volume rows) + the MANAGED ranked cards over `market_snapshot()` (`home.cards` selects + orders the 8-key catalog; the rows STANDARDIZED "ticker · info · price · %" — the volumes card's cotação is the main value, the volume rides the info slot); the PRICE PILL is the SHARED contract.price_pill() (the Ações 22-range palette — one definition feeding the Painel, the Ações table, the observados, the carteira, the comparison and the screener); the payload memo keys on kpis + ticker_kpis + cards so a ⚙️ save busts it |
| `webui/services/sync.py` | Sync service — freshness check, background sync, SSE pub/sub |
| `webui/services/preflight.py` | [v1.7] Pre-flight checks — DB/schema/WAL/rows, sync coverage, system, adapters, config; [v1.7.1] itr.db re-key marker (`PRAGMA user_version`); [v2.2.0.5] sys:sgs — SGS transport + OData migration countdown (Comunicado Nº 46.468), read-only, no network |
| `webui/services/syslog.py` | [v1.20] System log — the in-memory ring buffer behind the 📜 drawer (request middleware + root-logger handler + explicit points). [v1.28.1] FOUR capture paths: + the stdout/stderr print() tee ([ratios]/[webui]/app/stderr sources — the terminal tail the user asked to see in-app) + uvicorn INFO banners + request lines carrying the query string (_t= stripped); the drawer gains HTTP/App filter pills |
| `webui/services/settings.py` | [v1.20] Schema-driven settings — SCHEMA dict + JSON store (`memory_db/webui_settings.json`) |
| `webui/services/portfolio.py` | [v1.21] Carteira — users/accounts/txs/watchlist JSON store, the PM (preço médio) position engine, `quotes_for()` enrichment, CVM ticker-metadata cache; [v1.22] hardening — shorts in the totals, corrupt-store quarantine/.bak/PT-BR-503, deterministic replay `(date, created_at, seq)`, flip fee split, mixed-leg PM "—", cross-user move block, short-open warnings; [v1.22.2] notas registry (dedup + undo), alerts, the ledger pager/filters, the undo-toast registry, export/restore, per-symbol quote dates, gross long/short exposure, replay memoization (store-revision keyed), fsum aggregates, MappingProxyType quote map, threadpool mutations, tx reconciliation at the store boundary, the `corp` tx type (eventos corporativos — replays first within its date), the `_ticker_ladder` PM walk; [v1.28.3] the Painel's overview watchlist rows carry the 52-week range (`range_52w()` — Máx/Mín 52 sem) |
| `webui/services/portfolio_provents.py` | [v1.22.3] Proventos per position / yield-on-cost — the txs × dividends.db join with the DATA COM entitlement rule (the engine's ladder gives the quantity at any date; corp actions re-base first) + the position-detail drawer payload (per-account PM ladder + proventos) |
| `webui/services/portfolio_perf.py` | [v1.22.3] TWR/XIRR vs CDI/IBOV + the patrimônio evolution curve — price maps (cotahist, TTL-cached), the CDI daily series (sgs 12, juros.db monthly fallback), the BOVA11 IBOV proxy, XIRR by bisection |
| `webui/services/portfolio_views.py` | [v1.22.3] Allocation & concentration (per-setor/per-ticker weights over the long book, HHI) + the what-if simulator (hypothetical trades against the live PM — nothing written) |
| `webui/validators.py` | [v1.22] ONE ticker definition for every layer (`TICKER_RE` — digits in the stem, so B3SA3 and BDRs pass; option-shaped strings pass too — the documented price of B3SA3/A1MD34; unknown symbols simply get no quote) — a strict superset: the four drifted copies it replaced each rejected a different slice of B3 |
| `webui/services/acoes.py` | [v1.17] Mercado page / Ações family — the stocks_history evolution store + overview (DDM) |
| `webui/services/dividendos.py` | [v1.18] Mercado page / Proventos family — overview, por empresa, calendário, BDR split (DDM) |
| `webui/services/fluxo.py` | [v1.13] Mercado page / Fluxo family — B3 investment flow: overview, mensal, anual, por investidor (DDM) |
| `webui/services/focus.py` | [v1.12] Mercado page / Focus family — Boletim Focus: juros, inflação, câmbio, atividade, fiscal, externo (DDM) |
| `webui/services/indexes.py` | [v1.14] Mercado page / Índices family — IBOV, SMLL, IDIV, IFIX, BDRX (b3-index) |
| `webui/services/inflation.py` | [v1.15] Mercado page / Inflação family — IPCA, IGP-M, INPC (DDM) |
| `webui/services/insiders.py` | [v1.10] Company Insiders tab — CVM insider trading: transações, mensal, por cargo; [v1.26.1] the cargo/tipo color vocabulary (CARGO_COLORS/TIPO_COLORS — pills across all subtabs) + the Por Tipo subtab |
| `webui/services/juros.py` | [v1.16] Mercado page / Juros family — Selic, CDI, meta Selic (DDM) |
| `webui/services/poupanca.py` | [v1.23] Mercado page / Poupança family — the caderneta vs IPCA/CDI (12m compounded) + the per-index view with matrix-before-collapsed-histórico (DDM) |
| `webui/services/ir_helper.py` | [v1.22.2] IR Helper — the annual position/PM/proventos/IRRF report generator over the carteira's ledger (per-year aggregation + the IRFF-withholding summary the nota imports tag) |
| `webui/services/nota_import.py` | [v1.22.2] Nota import — the PDF text parser (XP / modelo B3 / BTG layouts) + fee pro-rata allocation + dedup key + the all-or-nothing import; [v1.28.12] every free-text PDF field goes through `_clean_text` (control chars dropped, length capped) and the client escapes AT THE SINK (app.js `importCell`) — the third-party-PDF injection the external reviews proved is closed at both ends |
| `webui/services/macro.py` | [v1.11] Macro page — BCB SGS + Focus in 8 lazy subtabs; home.py imports its numerics (the no-forked-numerics rule) |
| `webui/services/options.py` | [v1.8] Company Opções tab — B3 options: chain, IV, activity, positions |
| `webui/services/shareholders.py` | [v1.9] Company Acionistas tab — CVM shareholders: holders, free float, evolução da posição; [v1.26.1] Visão Geral = the CURRENT snapshot (controle × FF doughnut + top-N concentração — no more subtab duplicates) |
| `webui/services/comparison.py` | [v1.27] Ferramentas / Comparação — 2-4 companies side by side (the online-shop grid): per-ticker fetch of ratios + annual + dividends + growth + sector + cotahist in a ThreadPool (one engine_cache_scope per worker), server-side best-in-row ranking ([v1.28.1] EVERY row ranks — Mercado sizes + the Dividendos set + Dívida Bruta joined; positive-only for multiples/debt), radar + bars + the two-resolution price_hist (whole-history month-ends + ~13 months of dailies) for the client-side Cotação Histórica cards and base-100 chart; payload-cached in webui_payloads ([v1.28.1] "tools_comparison_v3", ordered-tickers key, every ticker's composite fingerprint); the bdi=2/dedupe clean price fetch (the v1.25 backtest rule — DIR rights rows made Var. Dia read +22.506% before it) |
| `webui/services/screener.py` | [v1.28] Ferramentas / Screener — ONE ticker × its whole sector's MEDIANS: peer discovery via the bridge ticker_map.setor_ativ (accent-insensitive key, CAD fallback for the subject), CNPJ-root dedupe one-class-per-company (most liquid by 365-day cotahist volume, suffix preference fallback), 40-company liquidity cap, medians over the sector incl. the subject (available values only; positive-only for multiples — net debt the exception), per-metric verdicts (cheap/expensive for multiples+leverage, above/below for quality), the peers table + P/L/ROE position charts (subject amber + median dashed line) + vs-median bars; reuses the comparison service's engine readers (imported); payload-cached in webui_payloads ([v1.28.1] "tools_screener_v2" — the peers-table rows now carry the *_raw numeric companions the client's sortable headers and best-of-column ✓ read; fingerprint = every sector company + the peer list itself) |
| `webui/routes/pages.py` | HTML page routes — `/webui`, `/webui/company/{ticker}`, etc. |
| `webui/routes/api.py` | JSON + HTMX partials — search, header, `/sections/{key}` dispatch, charts, tabs |
| `webui/routes/sync.py` | SSE stream + sync status + sync trigger |
| `webui/routes/preflight.py` | [v1.7] Pre-flight endpoints — JSON report + panel/banner partials |
| `webui/routes/system.py` | [v1.20] System surface — logs (+SSE stream) + settings GET/PUT |
| `webui/routes/portfolio.py` | [v1.21] Carteira REST — state/positions/overview + users/accounts/txs/watchlist CRUD + ticker-metadata refresh |
| `webui/templates/base.html` | Shell — sidebar, topbar, FOUC prevention, vendor JS |
| `webui/static/css/app.css` | 3-layer CSS: primitives (from theme JSON) → semantic → component |
| `webui/static/js/modules/` | [v2.2.2.2] The app.js split — NINE page-level modules (00-bootstrap · 10-flight-charts · 20-company-charts · 30-ticker-tools · 40-sim-widgets · 50-grid-system · 60-alerts-global · 70-carteira-page · 80-settings-boot) loaded as plain ordered `<script>` tags from base.html (tests/webui/js_bundle.py pins the list, order, the ONE shared cache version and — [v2.2.2.5] — the no-duplicate top-level name guard) |

---

## Design Decisions

### 1. Server-rendered Jinja2 + HTMX (NOT SPA)

**Decision:** Jinja2 server-rendered HTML + HTMX for partial updates + Alpine.js for client state. No React, Vue, Svelte, or any JS framework requiring a build step.

**Rationale (9-LLM review consensus):**
- The data is server-owned (SQLite DBs), calculations are Python — rendering should be server-side
- HTMX gives SPA-like partial updates (swap a `<div>` without full reload) with zero JavaScript
- Alpine.js handles client-only state (theme toggle, dropdowns) with declarative `x-data` syntax
- No build step = `python webui.py` boots everything, no `npm run dev`, no bundler
- Total JS payload: ~300 KB (HTMX 50KB + Alpine 44KB + Chart.js 205KB), all vendored locally

### 2. Direct Engine Imports (NOT MCP Dispatcher)

**Decision:** The WebUI imports `skills/cvm/calculations/engines/*` and `skills/cvm/_shared_report/*` directly. It does NOT call `skill(domain="cvm", sub_domain="valuation", mode="ratios")` through the MCP dispatcher.

**Rationale:**
- The MCP dispatcher is LLM-shaped (stringified JSON params, trace_ids, LLM error envelopes)
- Direct imports are 10-100x faster (no JSON serialization, no dispatcher overhead)
- Type-safe, IDE-autocompletable
- The WebUI shapes its own response contracts independently of the `skill()` interface

**Pattern:**
```python
# webui/services/company.py (the ONLY layer that imports skills)
from skills.cvm._shared_report.company_header import build_company_header
from skills.cvm.calculations._registry import compute_all_ratios

class CompanyService:
    def ratios(self, ticker: str) -> dict:
        from skills._base import engine_cache_scope
        with engine_cache_scope():
            return compute_all_ratios(ticker, today)
```

### 3. Service Layer Between Routes and Engines

**Decision:** Routes never import skill engines directly. All data access goes through `webui/services/`.

**Rationale:**
- Routes stay thin (HTTP handling only)
- Services are independently testable without HTTP
- Services are where caching lives (TTL cache, engine_cache_scope)
- 30 route handlers don't each open their own SQLite connections

### 4. SSE for Sync Progress (NOT WebSocket)

**Decision:** Server-Sent Events for sync progress streaming. WebSocket only for the existing agent `/ws` route.

**Rationale:**
- SSE is one-way (server→client) — perfect for sync progress
- Auto-reconnects (browser's `EventSource` handles it)
- Works through proxies (with `X-Accel-Buffering: no` header)
- No protocol library needed — plain HTTP
- WebSocket is for bidirectional communication (not needed here)

### 5. CSS Variables 3-Layer Theme System

**Decision:** Themes are JSON files (`webui/themes/dark.json`). CSS uses a 3-layer token system: primitives (from theme JSON) → semantic (in `app.css`) → component (in `app.css`).

**Rationale:**
- Drop a new JSON = new theme, no code change
- `data-theme` attribute on `<html>` + CSS variable blocks = instant theme switch
- FOUC prevention: inline script in `<head>` sets `data-theme` before CSS loads
- localStorage (instant apply) + cookie (cross-device persistence)

### 6. JSON i18n (NOT gettext)

**Decision:** JSON translation files + a custom `t()` function. No gettext, no Babel, no `.po`/`.mo` compilation.

**Rationale:**
- ~200-300 strings — gettext's toolchain is overkill
- JSON is editable by anyone, no poEdit needed
- No compilation step (`pybabel compile` is easy to forget)
- Domain terms (DRE, P/L, ROE, EBITDA) are NOT translated — they're proper nouns in finance

### 7. SQLite WAL Mode

**Decision:** `core/db_wal.py` sets `PRAGMA journal_mode=WAL` + `synchronous=NORMAL` + `busy_timeout=5000` on every DB at startup.

**Rationale:**
- Concurrent reads (WebUI HTTP requests) + background sync writes on the same SQLite files
- Without WAL: sync writes block UI reads → `database is locked` errors
- With WAL: readers don't block writers (and vice versa)
- WAL is persistent (stored in DB header) — setting it once is enough; the module is idempotent

### 8. HTMX Chart Initialization

**Decision:** the JS modules listen for `htmx:afterSwap` and initialize any `<canvas data-chart-type="...">` found in the swapped content.

**Rationale:**
- Inline `<script>` tags in HTMX-swapped content don't execute by default
- This is the #1 gotcha when combining HTMX with Chart.js
- Solution: one `initChartsInElement()` function called after every swap

### 9. Vendored JS (No CDN)

**Decision:** HTMX, Alpine.js, Chart.js are downloaded to `webui/static/vendor/`. No CDN dependencies.

**Rationale:**
- Local-first project — works offline
- No version drift (pinned versions)
- No CDN availability dependency
- Faster page load (no external DNS lookup)

### 10. Adapter Contract + Registry (v1.7)

**Decision:** Every lazy subtab payload is produced by an adapter registered in `webui/adapters/registry.py` under a `"<family>:<sub>"` key, and served by ONE generic endpoint (`GET /api/webui/company/{ticker}/sections/{key}`). Generic-renderer payloads are validated against `webui/adapters/contract.py` at dispatch time.

**Rationale:**
- The pattern already existed ad hoc (Valuation v1.4, Proventos v1.6: report builders → section dicts → ONE client renderer). v1.7 makes it the explicit contract so the v1.8 wave (Options, Insider, Shareholders, Historical, Macro, dashboards) plugs in without new API routes or client renderer code
- Contract violations surface in the server log with `_contract_violations` attached to the payload — visible during development, non-breaking in production (the client ignores unknown keys)
- Service singletons are owned by `registry.service()` (memoized factory) — routes and dispatch share ONE PriceService, so the 60s-TTL OHLCV cache is never duplicated
- Custom-renderer payloads (Preço, Financeiro, Proventos Histórico) register with `generic=False`: same dispatch path, no contract validation (their shape belongs to their client renderer)

**Adding a v1.8 tab:**
1. Service method returning a contract payload (use `contract.py` builders)
2. ONE `register("options:overview", …)` call in `registry.py`
3. Tab shell partial + client loader → `/api/webui/company/{ticker}/sections/options:overview`

### 11. Pre-flight Checks Surfaced in the UI (v1.7)

**Decision:** `webui/services/preflight.py` runs a checklist on demand (DB existence + expected schema + WAL + `MAX(rowid)` row sanity per DB, sync coverage, vendor assets, Python version, disk space, write access, adapter registry integrity, launch config) and surfaces it as a Sync-page panel + Dashboard banner.

**Rationale:**
- Errors used to surface deep inside engines ("FileNotFoundError: dfp.db — Run sync first" mid-dashboard). The pre-flight panel shows the same diagnosis on ONE page, before things break at render time
- Checks are cheap (file stats, pragmas, `MAX(rowid)` — never `COUNT(*)`, which full-scans multi-GB tables) and side-effect free (the memory root is resolved WITHOUT mkdir, so a missing DB never leaves empty domain folders behind)
- The panel doubles as post-sync verification ("did the DB appear / fill?")

### 12. Data Re-key Over Query-Layer Patching (v1.7.1)

**Decision:** The quarterly-balanços bug (ITR BPA/BPP snapshots all stamped `meses=12`, quarter buckets 3/6/9 empty, every consumer carrying year-end values forward) was fixed by re-keying the DATA — the sync engine re-keys each filing's snapshots into the bucket its own flow rows report, and existing DBs are healed by a FORCE re-sync (the engine re-keys each year as it re-parses — the per-source `itr` button covers current+previous year; `sync(full_history=True, force=True)` covers the whole history; the re-key is idempotent, only rows still at `meses=12` are touched) — with ZERO changes to the query layer.

**Rationale:**
- Every consumer (`fetchers._snap`, `_get_snapshot_value`, the bpa/* + bpp/* engines' `meses IN (3,6,9)` lookups) was already written for the correct semantics — patching them to work around mis-keyed data would have doubled the code paths and left the DB wrong
- The filing's flow rows (DRE/DFC/DVA have DT_INI_EXERC) are the ground truth for its period — deriving the bucket from them handles fiscal-year filers (May/Aug/Nov quarter ends) for free, where a calendar-month mapping would mis-bucket
- `PRAGMA user_version=2` marks a re-keyed DB (sync sets it, migration sets it, pre-flight warns until it sees it); the migration also wipes the engine cache because fingerprints (MAX(versao)+MAX(data_fim_exerc)) don't change with a re-key — cached engine results would keep serving the collapsed balances

### 13. Client-Derived Visualizations When the Payload Already Has the Data (v1.7.1)

**Decision:** The Financeiro "Conversão da Receita em Lucro" waterfall (with its Anual/Trimestral toggle) is derived entirely client-side from the `financials:overview` payload (annual periods newest-first, quarterly standalone oldest-first) — no new endpoint, no adapter registration, instant toggle.

**Rationale:**
- The overview payload already carries every anchor (3.01/3.03/3.05/3.06/3.11 per period); a server round-trip per toggle would add latency + a route for zero new data
- Deltas are computed from the DRE subtotals (Custos = Receita − Lucro Bruto), so the chart needs no per-line code presence and degrades gracefully when a subtotal is missing
- The card lives inside a custom-rendered subtab (financials:overview, `generic=False`), so this doesn't bypass the adapter contract — new TABS still go through the registry

### 14. The System Log Is a Ring Buffer Fed by FOUR Capture Paths (v1.20; v1.28.1)

**Decision:** The 📜 drawer's data is ONE in-memory, per-process ring buffer (`webui/services/syslog.py`) with four feeders: a pure-ASGI request middleware (method/path + query string (`_t=` stripped)/status/duration for every non-static request — SSE-safe, no BaseHTTPMiddleware), a root-logger handler (WARNING+; unhandled ASGI exceptions land here; [v1.28.1] the same handler class hooks the uvicorn/uvicorn.error loggers at INFO so the startup/shutdown banners show too), explicit `syslog.log()` points (sync lifecycle, startup, scheduler, settings changes) and — [v1.28.1] — the PRINT TEE: sys.stdout + sys.stderr wrapped in a line-buffered, thread-safe, reentrancy-guarded `_StdoutTee` so every `print()` the process emits (the `[ratios]` progress lines, the `[webui] … partial:` notes, engine tracebacks) lands in the drawer with a parsed source badge (ratios/webui/app/stderr). The original stream keeps receiving every byte — PowerShell output is unchanged.

**Rationale:**
- In-memory ONLY, deliberately: the panel answers "what happened since I opened it" — a tail, not a log file. Persisting history is a `logging` config concern, not a UI feature (and the terminal already has everything)
- The pure-ASGI middleware (vs BaseHTTPMiddleware) wraps the send channel only — the two SSE streams pass through untouched, and a streaming request logs its OPEN, not a completion line that would only appear minutes later on disconnect
- No subscriber registry (unlike the sync SSE): the buffer is PULLED — the stream endpoint polls it every ~1s inside the generator, so worker threads never push and there is nothing to register/unregister
- While the drawer is closed the feed degrades to a 15s poll of `?after=<id>` — enough to keep the unseen-error badge counting without holding a stream on every page
- Request noise control: /static/, /docs, favicon and OPTIONS preflights are skipped; 4xx logs as warning, 5xx and exceptions as error

### 15. Settings as Data — One Dict Entry per Setting (v1.20)

**Decision:** Every setting is ONE entry in the `SCHEMA` list in `webui/services/settings.py` (key, section, label, type, default + type-specific extras). The Configurações page renders itself from `GET /api/webui/settings`; `PUT` validates + persists all-or-nothing to `memory_db/webui_settings.json` (atomic write, mtime-checked in-memory read cache).

**Rationale:**
- Adding a setting = one dict entry — no template edit, no route edit, no form HTML (the SDNext pattern the roadmap asked for)
- Storage is a JSON FILE, not a table: settings are a handful of scalars, the file is human-readable/diffable/atomic-replaceable, and there is no migration story to carry
- EVERY shipped setting is wired end-to-end (sync preferences → lifespan/scheduler/freshness; Painel knobs → HomeService with memo invalidation; theme/locale → Set-Cookie so the cookie stays the single source of truth; log level/buffer → live re-trim). No dead knobs — a setting that does nothing is documentation debt wearing a form
- Validation rejects the whole patch on any invalid key (no partial saves); errors are PT-BR per key
- The scheduler re-reads its interval every cycle, so changing `sync.schedule_hours` applies without a restart

---

## Data Flow

```
Browser
  │
  ├─ GET /webui/company/PETR4          (HTML page)
  │    │
  │    ▼
  │  routes/pages.py → company_overview()
  │    │
  │    ▼
  │  services/company.py → CompanyService.header("PETR4")
  │    │
  │    ▼
  │  skills/cvm/_shared_report/company_header.py → build_company_header()
  │    │
  │    ▼
  │  FCA + CAD + COTAHIST + B3 instruments DBs → SQLite (WAL mode)
  │    │
  │    ▼
  │  Jinja2 template → HTML response → browser
  │
  ├─ GET /api/webui/company/PETR4/tab/valuation  (HTMX partial)
  │    │
  │    ▼
  │  routes/api.py → company_tab_fragment()
  │    │
  │    ▼
  │  services/company.py → CompanyService.ratios("PETR4")
  │    │
  │    ▼
  │  skills/cvm/calculations/_registry → compute_all_ratios()
  │    │
  │    ▼
  │  26 calculation engines + 79 metrics → SQLite (WAL mode)
  │    │
  │    ▼
  │  Jinja2 partial → HTML fragment → HTMX swaps into #tab-content
  │
  ├─ GET /api/webui/company/PETR4/sections/valuation:overview  (lazy subtab JSON)
  │    │
  │    ▼
  │  routes/api.py → company_sections()
  │    │
  │    ▼
  │  adapters/registry.py → dispatch("valuation:overview", "PETR4")
  │    │      (contract validation, error containment)
  │    ▼
  │  services/valuation.py → ValuationService.overview()
  │    │
  │    ▼
  │  skills/cvm/valuation/report/* → section dicts
  │    │
  │    ▼
  │  JSON → the JS modules renderValSubtab (generic renderer)
  │
  └─ GET /api/webui/sync/stream  (SSE)
       │
       ▼
     routes/sync.py → sync_stream()
       │
       ▼
     services/sync.py → SyncService.subscribe()
       │
       ▼
     Background sync thread → _publish() events to SSE queue
       │
       ▼
     StreamingResponse → browser EventSource
```

---

## Theme System

### 3-Layer Tokens

1. **Primitives** (from theme JSON): `--bg`, `--text`, `--brand`, `--border`, etc.
2. **Semantic** (in `app.css`): `--color-bg: var(--bg)`, `--color-text: var(--text)`, etc.
3. **Component** (in `app.css`): `.btn-primary { background: var(--color-brand); }`

### Theme Switching

```html
<!-- FOUC prevention (inline in <head>, runs before CSS) -->
<script>
  var saved = localStorage.getItem('webui_theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
</script>

<!-- Theme CSS (generated by theme.py from JSON) -->
<style>
  :root[data-theme="dark"] { --bg: #0a0c10; --text: #e6edf3; ... }
  :root[data-theme="light"] { --bg: #ffffff; --text: #1f2328; ... }
</style>
```

### Adding a New Theme

1. Create `webui/themes/solarized.json` with CSS variable tokens
2. Done — `theme.py` auto-discovers it, the settings page shows it in the dropdown

---

## i18n System

### Structure

```json
// webui/locales/pt-BR.json
{
  "_name": "Português (Brasil)",
  "nav": { "dashboard": "Painel", "company": "Empresa", ... },
  "company": { "search_placeholder": "Buscar ticker (ex: PETR4)...", ... }
}
```

### Locale Negotiation

Priority: `?lang=` query param > cookie > `Accept-Language` header > default (pt-BR)

### Usage

```python
# In Python
from webui.i18n import t
label = t("nav.dashboard", locale="pt-BR")  # → "Painel"

# In Jinja2
{{ t("nav.dashboard") }}
{{ _("company.search_placeholder") }}
```

### Domain Terms NOT Translated

DRE, DFC, DVA, P/L, P/VPA, ROE, EBITDA, CNPJ, CD CVM — these are proper nouns in finance. An English-language Brazilian finance UI still says "DRE", the same way nobody translates "10-K" for an SEC tool.

---

## Relationship to Existing Systems

```
                    webui.py (NEW)
                       │
                       ▼
                  ┌─────────┐
                  │ FastAPI │  (extends core/gateway_backend/)
                  └────┬────┘
                       │
        ┌──────────────┼───────────────┐
        ▼              ▼               ▼
      WebUI           REST          MCP/Gateway
    Jinja/HTMX       /api/webui     existing (/chat, /task, /ws)
        │              │
        └──────┬───────┘
               ▼
        Application Services (webui/services/)
               │
       ┌───────┴────────┐
       ▼                ▼
  Calculations        SyncManager
  (skills/cvm/        (data_sources/
   calculations/)      dispatcher)
       │                │
       └────────┬───────┘
                ▼
          Data Sources (SQLite DBs)
```

**The MCP server (`server.py`) is unchanged.** LM Studio / Claude Desktop continue to use the MCP stdio protocol. The WebUI is a separate HTTP entry point that shares the same Python codebase (skills, data_sources, calculations) but serves browser clients.

### 16. The Roadmap Batch — Reuse-First Features Over New Engines (v2.1.10)

The roadmap's reuse-heavy items (portfolio resumo, target price, watchlist
alerts, adjusted-cost, the heatmap card, the passive-income goal, the
stopped-payers read, the 90-day projection) all shipped as **payload + card
contracts over the existing engines** — no new calculation engine, no new
data source:

- **Painel cards** ride the alert family (`_ALERT_CATALOG` + the generic
  `homeAlertCard` renderer): 💼 resumo (the positions/cash_ledger reads),
  ⚠️ watch (portfolio.watch_targets + the offline proventos walk), ⏸️
  stopped (the ≥2-year cadence read), 🔥 heatmap (the 🪙 Proventos walk,
  custom body kind `list.heatmap`).
- **Settings keys** follow the schema-driven store (§15):
  `portfolio.income_goal` (number) and `portfolio.watch_targets` (the new
  `map` type — {ticker: price}, edited from the ⭐ table's Alvo cell).
- **PM ajustado** is a column + drawer fields over the SAME entitlement
  join the 🪙 Proventos walk owns (`received_total_by_ticker` — the
  `_received_by_ticker(scope, cutoff)` core with no cutoff).
- **The 90-day projection** (`GET /projection`) walks the recurrence
  sweep (`_next_occurrence`) + the dated dividend receipts over the
  cash ledger's balance — the overdraft surfaces BEFORE it happens.

**The rule**: a roadmap item that can be answered by joining payloads the
engines already compute ships as a read; a new engine is a last resort.

### 17. The Side Panel — One Host, Four Sections, Reused Bodies (v2.2.0.3)

**Decision:** the topbar's ⚙️ opens ONE right drawer (`base.html`, every
page) hosting the four management surfaces — 🔄 Sincronização (the sync
status partial, fetched as HTML from `GET /api/webui/sync/status`), 🛠️
Global (the settings form), 🔧 Gerenciar Painel (the widget manager),
📜 Log do sistema (the old syslog drawer moved in whole). The shell owns
scrim/ESC/scroll-lock/focus-restore + the section persistence
(localStorage); each section owns its data lifecycle. The SD.Next patterns
(the vertical rail, the cross-section search, the dirty dots) were already
the settings page's own chrome ([WebUI 2.0]) — the panel reuses them.

**Rationale:**
- ONE copy of every body, not two: the settings controls are the shared
  module builders (`_settingsControlHtml`/`_settingsRowHtml`) the page
  and the panel both render; the widget manager renders the SAME html
  into every `[data-hm-body]` (the modal + the panel section), with the
  document-delegated listeners (the `[data-hm-body]` containment guard)
  serving bodies that arrive LATER over HTMX
- openai's rule — closing the panel never cancels a job: sync runs
  server-side; the log feed degrades to its 15s badge poll when its
  section is not on screen (the SSE only rides while it is)
- The pages all STAY (deep links, muscle memory, the full-screen editors);
  the panel is the quick-access surface — one interaction grammar over
  four doors, per the four reviews' consensus sketch
- **[v2.2.0.4] Hardening:** the manager boots ONCE (`initHomeManage`
  guards the whole init; the panel's lazy body load is the exposed
  `_panelRender` — the v2.2.0.3 `fromPanel` bypass re-ran the entire
  init, two live managers over one document); the add-row controls are
  data-attribute addressed with body-scoped lookups (the dual-body ids
  existed twice on the Painel and `getElementById` answered the
  modal's); the closed drawer is `inert` + `aria-hidden` with a Tab
  trap while open and the focus restored on close; ESC yields to an
  open `<dialog>`; a failed lazy boot paints its own retry; the 🔄
  section hosts TWO views (📋 Fontes + 🩺 Diagnóstico — the pre-flight
  card, root-scoped rerun); the settings surfaces share one revision
  counter (`webui:settings-saved`) so a save on either refreshes the
  other on next activation, preserving unsaved edits; the shell keys
  (ui.theme/locale/accent) reload from the panel's save too; and the
  live-quote overlay walks only the OPEN book + ⭐ watchlist + alerts
  (`_live_eligible`, memoized per store revision) — a finished
  position never fetches again (the dead-ticker 404 spam the user
  reported).
- **[v2.2.0.6] THE MANAGER TABS + THE PER-PAGE GRIDS:**
  - the 🔧 Gerenciar Painel carries the family TAB STRIP in BOTH
    surfaces (the modal's `#home-manage-subsecs` + the panel's
    `#sp-manage-subsecs` — one shared active family, both
    `[data-hm-body]` bodies filter on `data-subsec`); the section
    ICONS are one editable vocabulary (`painel.icons` + the ✏️ on each
    tab — one edit follows into the tabs, the section headers AND the
    page's own ⭐ Observados / 🕰️ digest headers; watch defaults 🔎).
  - **PageGrids** (30-ticker-tools.js, the `var PageGrids` module): every page's
    KPI rows ride their OWN grid — the renderers call
    `PageGrids.kpis('<viewKey>', kpis)` where they used to call
    `valKpisHtml`; the module registers the view's cards, applies the
    saved layout from `page.grids` ({view: entries} — the
    painel.layout vocabulary minus the section field), packs
    (keep-positions first-fit, the painel's own algorithm), and paints
    the cards with the ⠿/◢/✕ grips. A MutationObserver applies
    whatever `.pg-grid` lands in the DOM (JS renders + HTMX swaps, no
    per-call-site hooks); the 🔧 Gerenciar Grid button injects into
    each page's header (pages without KPIs yet get the empty state).
    The Painel keeps its own battle-tested engine (five widget
    families) — PageGrids serves every OTHER surface.
  - **THE ONE KPI CARD SYSTEM** (app.css): the base `.kpi-card` /
    `.kpi-label` / `.kpi-value` ARE the Painel's macro style (the
    `#home-grid` overrides retired) and read four `:root` variables
    (`--kpi-label-size` 11.5px · `--kpi-value-size` 15.5px ·
    `--kpi-value-weight` 600 · `--kpi-value-line` 1.2) — one edit
    re-skins every KPI card on every page.
  - 🔴 **the no-live ring**: a ticker the live chain never answered
    wears the hollow red `.live-dot.is-nolive` ring (green = live,
    gray = memo-stale, solid red = pregão shut) — the macro cards'
    SGS series wear the same ring with their own tooltip.
  - 🛠️ **Global**: the settings TAB renamed after the panel section it
    mirrors (nav.settings = "Global", icon 🛠️); sync + settings left
    the default bar (the panel owns both — a stored old default
    upgrades away via `_DEFAULT_UPGRADES`); the panel's own title is
    ⚙️ Configurações (nav.panel ≠ nav.settings now).
- **[v2.2.0.7] THE GRIDS REWORK (the user's reports + the round's own
  review):**
  - THE LINE BUG (openai U1): the packer's zero-based coordinates were
    written STRAIGHT as CSS Grid line numbers — line 0 is invalid, so
    every card fell back to auto-placement in one 38px track (the
    "all had height 0.5" report). The render boundary now adds +1.
  - THE MANAGER IS A PANEL SECTION (the user's ask: no more modal
    boxes): base.html ships `#sp-sec-grids` (🧩 Gerenciar Grid) +
    `window.__spOpen(sec)`; every 🔧 on every page opens the panel,
    scoped to the views whose grids are VISIBLE on the current page
    (per subtab — Mercado/Macro edit only the open tab's grid; the
    Carteira user level shows usuario + contas, never the other
    levels'). The Painel's own 🔧 opens the panel's manage section
    (its modal retired too).
  - THE LIVE GESTURES: dragover places the card at the pointer cell
    (evict-and-flow) and repaints live — drop commits, a cancel
    restores the pre-drag snapshot; resize is gap-aware (the row
    pitch counts the 16px gap) and previews live. The MutationObserver
    is rAF-batched and its queue never drops batches; a ResizeObserver
    per grid recalculates the column count when the container
    resizes.
  - THE LOAD GATE (openai U3): mutations before the settings GET
    resolves (or after it fails) queue in `_pending` — a partial map
    can never overwrite the saved layouts of other pages.
  - THE RICH CARDS (the user's ask that shipped wrong in v2.2.0.6):
    the Carteira users wall + the accounts wall ride PageGrids at the
    📊 ticker-card size (2 cols × 3 rows), with the grips in their own
    top strip; Lucro não realizado wears the sign's color (green, no
    plus / red).
  - THE GLOBAL RESET: 🛠️ Global carries the ♻️ Grids de KPIs row —
    one button restores every page's grid (page.grids only; the
    Painel's own layout is a different key and stays).
