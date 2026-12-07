<- Back to [WebUI Overview](../WEBUI.md)

# 🛡️ WebUI AI Instructions

> Rules for AI assistants editing the WebUI code. No API details, no architecture — just rules.

---

### NEVER DO

1. **Never build a SPA (React/Vue/Svelte).** The WebUI is server-rendered Jinja2 + HTMX. A SPA would require Node.js, a build step, a bundler, CORS config, and duplicate the formatting logic in JS. The data is server-owned — rendering stays server-side.

2. **Never call the MCP `skill()` dispatcher from WebUI routes.** The MCP dispatcher is LLM-shaped (stringified JSON params, trace_ids, LLM error envelopes). Import calculation engines directly via `webui/services/`.

3. **Never import skill engines directly from route handlers.** All data access goes through `webui/services/`. Routes are thin HTTP handlers, not data access layers.

4. **Never use WebSocket for sync progress.** SSE (Server-Sent Events) is the right tool — one-way, auto-reconnects, no protocol library. WebSocket is for bidirectional communication only.

5. **Never use gettext/Babel for i18n.** JSON translation files + the `t()` function. gettext's `.po`/`.mo` compile step is overkill for ~200-300 strings.

6. **Never translate domain terms.** DRE, DFC, DVA, P/L, P/VPA, ROE, EBITDA, CNPJ, CD CVM — these are proper nouns in finance. An English-language Brazilian finance UI still says "DRE".

7. **Never hardcode colors in CSS.** Use CSS variables (`var(--color-brand)`, etc.). Themes are JSON files that define the variables.

8. **Never hardcode user-visible strings in templates.** Every string goes through `{{ t("key") }}` from day one. Retrofitting i18n is 10x harder than building it in.

9. **Never block the event loop on sync.** Sync takes minutes. Run it in a background thread, stream progress via SSE. The HTTP endpoint must return immediately.

10. **Never skip SQLite WAL mode.** Without WAL, concurrent reads (WebUI) + sync writes = `database is locked`. The startup WAL setup in `core/db_wal.py` is critical.

11. **Never use CDN for vendor JS.** HTMX, Alpine.js, Chart.js are vendored in `webui/static/vendor/`. Local-first project, works offline, no version drift.

12. **Never create a `.bak` file.** Forbidden by project rules.

13. **Never rewrite the report design system.** The WebUI reuses CSS variables, macros, and Chart.js patterns from `tools/report_ops/templates/`. Share the design system, don't duplicate it.

14. **Never add a per-subtab API route for a new tab (v1.7+).** New subtabs are registered in `webui/adapters/registry.py` and served by the ONE generic endpoint `GET /api/webui/company/{ticker}/sections/{key}`. Adding a route per subtab is the pattern v1.7 replaced.

15. **Never invent a new payload shape for the generic renderer.** Payloads rendered by the generic section renderer MUST satisfy `webui/adapters/contract.py` (flat `{kpis, sections}` / grouped `{groups}` / error `{_error}`; section types: chart, table, two_column, ratio_grid, heatmap). The dispatcher validates and logs violations — build sections with the `contract.py` helpers instead of hand-rolling dicts.

16. **Never import `core.*` or `tools.*` outside `webui/ports.py` (v1.28.11+).** The WebUI will spin off the agent repo (docs/webui/SPINOFF.md) and those two trees move only in PARTS — every such import flows through the one seam module, so at the cut only ports.py's import lines repoint. `webui/app.py`'s gateway mount (`core.gateway_backend.routes`) is the single documented exception (the cut line itself). `data_sources.*`/`skills.*` move wholesale — import them directly, but `tests/webui/test_boundary.py` pins the exact module list (new coupling = update the SPINOFF.md inventory + the test's INVENTORY, consciously).

17. **Never re-fork a shared cell formatter (v1.28.11+).** `fmt_date`/`br_month`/`pct`/`brl2`/`brl4` live ONLY in `webui/services/_fmt.py` — import the underscore alias (`from webui.services._fmt import fmt_date as _fmt_date`); do not copy-paste a def (they were 7x `_fmt_date` + 6x `_br_month` twins before v1.28.11). If the None/input contract genuinely differs, write a DISTINCTLY-NAMED function and document it in `_fmt.py`'s variant list (the way `proventos._fmt_date`'s None→"-" placeholder and the portfolio family's None-preserving `_pct_br` are). The one-home guard in `tests/webui/test_boundary.py` fails the suite on a re-fork.

18. **Never insert a payload value into HTML without `esc()` AT THE SINK (v1.28.12+).** External review proved it live: `importCell()` escaped the label but interpolated the value raw, and the value (broker/client name) comes from a THIRD-PARTY PDF — `<img onerror>` survived into `box.innerHTML`. The rule: the function that builds the HTML string is the one that escapes (one esc, at the sink — a pre-escaped caller means `esc(esc(x))` renders `&amp;lt;`); server-side, free-text fields from outside the repo go through a `_clean_text`-style sanitizer (control chars dropped, length capped) as the belt. `tests/webui/test_static_assets.py` pins `importCell`'s escape and the callers' plain-text contract.

19. **Never trust a cookie/URL value in a path or selector (v1.28.12+).** `theme.py` joins the cookie-controlled theme id into a filesystem path AND interpolates it into a CSS selector — the id validates against the registry (the `*.json` stems in `webui/themes/`) FIRST; an unknown id renders NO CSS, never a path read outside the themes dir. Same rule everywhere a request-controlled string reaches `Path()` or a template: whitelist against the known set, fail empty.

---

### 🧪 Tests (the v1.28.7 rules)

20. **Never create per-release test files.** `tests/webui/` is organized PER-AREA — one file per surface of the app (`test_painel.py`, `test_carteira.py`, `test_ferramentas.py`, `test_static_assets.py`, … — the full 19-file map lives in `tests/webui/conftest.py`'s docstring) with the shared fixtures in `tests/webui/conftest.py`: a new test for a surface JOINS its area file. A `test_v128_8.py` (or the v2.1.10/v2.1.12 `test_vNNNN_round.py` regressions) restarts the mess the v2.1.12.1 reorg cleaned up: 42 files → 19, every round file dissolved into its topical home, fixture/constant shadowing between merged sections caught and namespaced (the merge hazards are real: a later section's module-level `_seed`/`PETR_ENTRY`/local `client` fixture silently rebinds the name for the WHOLE module — when two sections share a name, namespace one of them).

21. **Never mutate `os.environ` at module/conftest import time for test scoping.** Env vars are process-global: a module-level `os.environ.setdefault("CVM_SKIP_DB_CACHE", "1")` leaks into every later test directory in the same session (the payload-cache tests saw the cache permanently disabled). Use function-scoped `monkeypatch.setenv` — see `tests/skills/cvm/conftest.py`. The ONE documented exception ([v1.28.12]): `tests/webui/conftest.py`'s `os.environ.setdefault("PLANNER_MODEL", "webui-test-local-model")` — not scoping, COLLECTION enablement (without it, `import core.config` raises on a fresh clone and the whole suite dies before one test runs, 60 failed / 175 errors — external review's executed finding). `setdefault` never overrides a real `.env`; it retires with the spin-off's `_vendor/config.py`.

22. **Import consumer modules BEFORE patching their source.** `query_engine` binds `connect_ipe` at import time (`from …_db import connect_ipe`); a fixture that patches `_db.connect_ipe` FIRST and then `query_engine.connect_ipe` makes monkeypatch's import bind THE MOCK as the "original" — teardown then restores the mock forever, and every later test in the session reads a stale tmp DB. Import first, patch second — see `tests/data_sources/cvm/ipe/test_ipe_query.py`.

23. **Never bypass the dependency guard silently.** `tests/conftest.py` exits with ONE actionable message when the interpreter lacks the `requirements.txt` set (the 202-traceback wall). `AGENT_TEST_NO_DEPGUARD=1` exists for partial runs — document it when you use it, and never make it the default.

---

### ALWAYS DO

1. **Always use `TemplateResponse(request, "template.html", context)`.** The Starlette 0.29+ signature requires `request` as the first positional arg. The old `TemplateResponse("template.html", context)` signature raises `unhashable type: 'dict'`.

2. **Always wrap engine calls in `engine_cache_scope()`.** The calculations engines use `@engine_cached` which checks a ContextVar cache. Without `engine_cache_scope()`, shared engines (earnings, pl, debt) get re-queried N times.

3. **Always set `data-theme` before CSS loads.** FOUC (Flash-Of-Unstyled-Content) prevention: the `<html data-theme>` is SERVER-rendered from the `webui_theme` COOKIE — the cookie is the single source of truth (v1.5: the FOUC script's old `localStorage.theme` read was never written anywhere, so a stale value could override the selected theme). The only localStorage uses are the sidebar-collapse flag and one-shot navigation keys — never theme/locale.

4. **Always init charts after HTMX swaps.** Inline `<script>` tags in HTMX-swapped content don't execute. `app.js` listens for `htmx:afterSwap` and calls `initChartsInElement()`. Any new chart must use the `data-chart-type` attribute pattern.

5. **Always check `request.is_disconnected()` in SSE generators.** Otherwise the generator leaks after the client closes the tab. Use `asyncio.wait_for(queue.get(), timeout=15)` with keepalive comments.

6. **Always use `X-Accel-Buffering: no` on SSE responses.** Nginx and other proxies buffer SSE streams by default, causing progress events to arrive in batches instead of real-time.

7. **Always add new themes as JSON files.** Drop a file in `webui/themes/`, done. `theme.py` auto-discovers. No code change needed.

8. **Always add new locales as JSON files.** Drop a file in `webui/locales/`, add the code to `SUPPORTED_LOCALES` in `i18n.py`. No other code change.

9. **Always use `PRAGMA journal_mode=WAL` on SQLite connections.** The startup `db_wal.py` sets this persistently, but if you open a new connection manually, set WAL + `busy_timeout=5000`.

10. **Always run `python webui.py` to test.** Not `uvicorn webui.app:create_app`. The entry point sets up sys.path, runs WAL setup, and configures uvicorn correctly.

11. **Always add a new tab through the adapter registry (v1.7+).** The recipe: (1) a service method returning a contract payload — use the `contract.py` builders (`chart_section`, `table_section`, `kpi`, …); (2) ONE `register("options:overview", _bind(OptionsService, "overview"), family="options", label="…")` call in `webui/adapters/registry.py`; (3) a tab shell partial + a client loader fetching `/api/webui/company/{ticker}/sections/options:overview`. Register with `generic=False` only when the subtab has its own client renderer (like Preço/Financeiro do).

12. **Always get service instances from `webui.adapters.registry.service(cls)`.** It's the memoized singleton factory — routes and adapters share ONE instance (PriceService carries the shared OHLCV cache). Constructing `PriceService()` directly duplicates the cache.

13. **Always check the pre-flight panel when data seems missing.** `/webui/sync` shows the Diagnóstico do Sistema card (DB existence, schema, WAL, row counts, adapter registry). `GET /api/webui/preflight/` returns the same report as JSON for scripting. A "re-key pendente" warn on itr.db means the DB predates v1.7.1 — sync the `itr` source (the per-source button force re-downloads current+previous year and the engine re-keys as it re-parses); for the full history run the engine once: `python -c "from data_sources.cvm.itr.sync_engine import sync; sync(full_history=True, force=True)"` (idempotent — only rows still at meses=12 are touched; close the WebUI first, the pass wipes the engine cache).

14. **Always re-key snapshot semantics from the filing's flow rows, never the calendar month.** A BPA/BPP row has no period of its own — its bucket comes from the DRE/DFC rows of the same filing (see `data_sources/cvm/_meses.py`'s snapshot corollary and Design Decision 12). Calendar-month mappings silently mis-bucket fiscal-year filers (May/Aug/Nov quarter ends).

15. **Always parse a nota PDF server-side into a PREVIEW before any write (v1.22.2+).** `webui/services/nota_import.py` only parses; the ONLY write path is `PortfolioService.import_nota()` — all-or-nothing per-row validation (reuse `_validate_tx`), ONE `_save`, dedup key (CNPJ + nº nota + pregão) checked under the lock (the same nota in two layouts — XP own + modelo B3 — is a duplicate), and every imported tx carries the `NC nº · corretora · data` note tag so undo (`undo_import`, the `notas` registry) can find them. Never import trade rows from client-trusted numbers without re-validation; never put IRRF into `fees` (it's withheld tax, not a cost — show it, warn about it, keep it out of the PM).

16. **Never touch the ongoing PM inside the IR day-trade carve-out (v1.22.2+).** `webui/services/ir_helper.py` is a SEPARATE walk from `_positions_raw` — on each (conta, ticker, dia) with buys AND sells, the matched min(Σcompras, Σvendas) is day trade and NEVER blends into the custo médio (a round-trip that starts and ends flat changes nothing you hold); only the residual side follows the engine semantics. The swing/day loss carry pools are separate (Receita rule) and computed chronologically at the USER (CPF) level — never store them; the walk replays every month in order. If the two walks ever disagree on the swing realized numbers, the carve-out is leaking.

17. **Corporate actions replay FIRST within their date, in BOTH walks (v1.22.3+).** A `corp` tx (desdobramento/grupamento/bonificação, `{action, factor}`) re-bases qty ×= f and PM ÷= f with the custo total invariant — and `_tx_order_key` sorts it BEFORE any same-date buy/sell (B3 ex-date semantics: the session already trades post-action). The engine (`_positions_raw`), the IR walk (`_walk_account`) and the ladder (`_ticker_ladder`) must NEVER diverge on this — the corp-actions section of `test_carteira.py` pins all three (v2.1.12.1: was `test_portfolio_corp_actions.py`). Never model a split by editing earlier txs, and never book a bonificação as anything other than the corp event (or the legacy buy at R$ 0,00).

18. **Provento entitlement is the position at the DATA COM (v1.22.3+).** `last_date_prior` (dividends.db) is the LAST session a buyer still carries the right: the entitled quantity of an event is the position AFTER every tx dated ≤ data com (buys that day receive, sells that day don't — corp actions re-base first via the ladder walk). Shorts don't receive: they PAY the provento (B3 debits the lender's dividend to the short seller) — negative entitlements go to the debit bucket, never into "recebido". JCP rates are GROSS (the 15% IRRF shows on the nota).

19. **Provento events merge TWO sources — dedupe on (type, near ex-date, close rate) (v1.22.4+).** `ProventosService._fetch_events` unions the B3 provents table (cash_dividends) with the DDM agenda (`memory_db/ddm/dividends.db` — dadosdemercado.com.br, includes BDRs). B3 rows WIN collisions (they carry approved_on + remarks + share classes); a DDM row is a duplicate when the type matches AND the ex-dates are ≤5 days apart AND the per-share rates are within 2% (the sources follow different date conventions — data com vs ex-date — and rounding). Every event carries `source` ("b3"/"ddm"); a missing B3 dividends.db degrades to DDM-only. Never dedupe on ticker+date alone — two DIFFERENT events (a Dividendo and a JCP) can share a date.

20. **Report endpoints answer JSON on ANY failure — never a plain-text 500 (v1.22.4+).** The four Carteira report GETs (`/performance`, `/proventos`, `/position-detail`, `/allocation`) run through the route's `_report()` belt: an unexpected exception becomes `{"ok": false, "_error": "Falha ao calcular…"}` (exception class server-logged), because the client's `api()` parses EVERY answer as text-then-JSON and turns non-JSON into a friendly PT-BR error — the v1.22.3 evolução crash (a complex-number TWR reaching `json.dumps`) surfaced as "Erro: Unexpected token 'I'". Annualizing a cumulative return REQUIRES a positive base: `_annualize()` returns None (never a complex, never a crash) when `1 + total ≤ 0` — a sign-flipped TWR chain (shorts, or a buy far above the day's close) is undefined and must be reported as "—" with a note.

21. **Bump the static pins (`?v=`) EVERY time `app.css`/`app.js` change (v2.1.11+).** The browser caches `app.css?v=N` by the FULL URL: a mid-round state can poison a pin value before the final build ships it (proven live — v2.1.10's dark-theme panel fix was in the served `?v=132` CSS, but a tab that had loaded an earlier `?v=132` build kept rendering the white panel "still broken"; only `?v=133` forced the refetch). `tests/webui/test_static_assets.py` (v2.1.12.1: also home of the absorbed `test_nav_polish.py` sections) pins the version — bump THEM together with `base.html`, in the same commit as the asset change.
