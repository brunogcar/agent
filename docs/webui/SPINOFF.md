<- Back to [WebUI Overview](../WEBUI.md) · See also [ARCHITECTURE.md](ARCHITECTURE.md) · [INSTRUCTIONS.md](INSTRUCTIONS.md)

# 🔀 The WebUI Spin-Off Plan

> How `webui/` becomes its own repository. The plan, the inventory of
> everything it consumes from the agent world, the port lists, the
> phases. Status: **Phase 0 done (v1.28.11) + the review round
> (v1.28.12) + the DB-source groundwork (v1.28.14)** — the seam, the
> one-home formatters, the enforced boundary, the hardened guard
> (dynamic-import surface + the inverse rule), the security fixes the
> external reviews proved (the nota-import injection, the theme-cookie
> path), the hermetic test kit, the data-root contract, the ONE
> data-root resolver everywhere (the JSON stores + the launcher's WAL
> pass ride it — the wave-2 fork proofs), and the `WEBUI_DB_SOURCE` /
> `WEBUI_DB_URL` contract (§9b — file today, PostgreSQL later). The
> WebUI keeps running inside the agent repo until the cut; every phase
> leaves `main` green.
>
> v1.28.12 was driven by five external LLM reviews of the plan + the
> architecture (openai, mimo, deepseek, mistral, minimax + an independent
> verifier that EXECUTED the shipped code against the brief). Every
> accepted finding landed in this document or in code this round; the
> disagreements are recorded in §10 (so the next reviewer can re-litigate
> with the reasoning on the table).
>
> v1.28.14 answers the SECOND review wave (openai, deepseek, mistral,
> minimax — the four reviews of 4bc430e) with a scoped DB-groundwork
> round: the findings INSIDE the data-root/source contract are fixed in
> code (the JSON stores' private chains, the launcher's WAL root, the
> preflight's probe write + JSON blindness), the plan-level corrections
> are folded in here (§4.0's both-numbers closure, §4.7 the moving trees'
> own imports, §9's slice + rollback, §8's SDK amendment, the §10
> rejections), and the guard-hardening findings stay SCHEDULED — the
> round keeps its scope (the user's directive: ground work + docs + the
> source option now, migration later).
>
> v2.2.2.0 adds THE READINESS ROUND (§11 — the review-fix + organize
> pass): the .18 commit's openai+deepseek findings fixed with BEHAVIORAL
> tests (the node-executed JS harness openai's coverage note asked
> for), the KPI category consolidated into the backend payload (one
> source of truth), and the future-month vocabulary homed in pure
> Python — pure groundwork, nothing moves, `main` stays green.
>
> v2.2.2.1 adds THE SECOND READINESS ROUND (§12 — the honest-painel +
> perf-contract pass): the user's four reports fixed (the contract
> noise, the 🔥 selector joining the 💼 ⭐-only contract, the
> stock-future columns, the 45s insider hang + the abort banner), the
> .2.0 reviews adjudicated (deepseek's HIGH verified — the past-cap
> definitions exist; openai's identity-header + test gaps answered),
> and the VLMO engines gained the EXPRESSION-INDEX PERF CONTRACT the
> wholesale move now carries with it — still zero file moves, `main`
> green.

---

## 1 · The goal

The WebUI grows into a standalone product (its own repo, its own
releases, usable without the agent/MCP machinery), while the agent repo
keeps `server.py` (the MCP stdio gateway) and its own tooling. The WebUI
already owns its whole UX; what it borrows from the agent world is
exactly: **data** (the query/calculation engines), **formatting/color
conventions**, and **three small utilities**. The spin-off is an
extraction of a known surface — not a rewrite.

And the standalone is destined to become a PUBLISHED PACKAGE that the
agent itself consumes later — which sets the transition policy and the
reason for the machine surfaces (v1.28.14, the user's direction):

- the agent repo keeps working through the WHOLE transition — it keeps
  its own copies of `skills/` and `data_sources/` (the trees are
  duplicated at the cut, not moved away from under it), and the in-repo
  `webui/` stays functional until the package replaces it, then it is
  removed;
- the standalone ships first-class API (§8a) + MCP (§8b) surfaces
  BECAUSE the package must be usable WITHOUT the browser UI — the
  agent (and any other consumer) drives it programmatically.

## 2 · The principles

1. **One-way dependency, forever** — `webui → (data_sources, skills,
   parts of core/tools)`. Nothing in those trees may import `webui.*`.
   Held today; since v1.28.12 the boundary test ENFORCES it both ways
   (static imports + dynamic string paths, the four trees walked).
2. **The moving surface stays KNOWN** — every import of the four
   external trees from inside `webui/` is pinned in the inventory
   (section 4) and enforced by `tests/webui/test_boundary.py` —
   including the DYNAMIC surface (`importlib.import_module` string
   paths + f-string prefix loads, since v1.28.12). New coupling is a
   conscious decision: document it here, add it to the test's
   `INVENTORY` / `DYNAMIC_INVENTORY` / `DYNAMIC_PREFIX_INVENTORY` by
   hand (the one-shot generator retired in v1.28.13 — its walk is one
   `git show 4bc430e:scripts/regen_boundary_inventory.py` away), or
   (for `core.*`/`tools.*`) route it through `webui/ports.py`.
3. **The seam, not the rewrite** — `core.*`/`tools.*` imports flow
   through the ONE seam module `webui/ports.py`. At the cut, its import
   lines repoint to the ported copies and no service file changes.
   `data_sources.*`/`skills.*` are imported directly (they move
   wholesale — renaming ~50 import sites would be churn without value).
4. **The data moves with the code** — the data root (the SQLite DBs +
   the two JSON stores) is the WebUI's real state. The standalone repo
   points at the same data root via config (`WEBUI_DATA_ROOT` — see §9);
   the data is never forked, and the data-root resolution chain is
   fail-loud + ONE-HOME since v1.28.14
   (`data_sources/_base/catalog.resolve_data_root()`: the domain dirs,
   the JSON stores, the preflight panel and the launcher's WAL pass all
   ride the same call — the wave-2 reviews proved the private copies
   forked; the cwd fallback warns on stderr + shows on the preflight
   panel since v1.28.12). The DB SOURCE is a contract now too (§9b):
   `WEBUI_DB_SOURCE` / `WEBUI_DB_URL` — file today, external
   (PostgreSQL) later, fail-loud in between.
5. **Every phase ships** — each phase below is independently
   committable, testable, and leaves the suite green on both sides.

## 3 · What already holds the line (Phase 0 + the review round)

- **`webui/ports.py`** — the seam: `core.atomic_write`,
  `core.config.cfg`, `tools.report_ops.formats` (apply_fmt, fmt_brl,
  ([v2.2.0.1] `core.time_utils.now` LEFT the seam — brazil_now's
  tzdb-less fallback is now the fixed −3 offset, a pure stdlib
  read; the agent clock itself no longer answers the B3 dot).
  fmt_int, fmt_num, fmt_pct). The ONLY `core.*`/`tools.*` import site
  in the package.
- **`webui/services/_fmt.py`** — the ONE home of the shared PT-BR cell
  formatters (`fmt_date`, `br_month`, `pct`, `brl2`, `brl4` —
  previously 7× `_fmt_date` + 6× `_br_month` copy-pasted twins; the
  documented None/input-contract variants stay their own functions).
- **`webui/app.py`'s gateway mount** — the one place the WebUI touches
  the agent's own machinery (`core.gateway_backend.routes` → /chat,
  /task, /ws). Marked in-code as THE CUT LINE: the whole try-block
  drops at the spin-off (the standalone security posture changes with
  it — those unauthenticated routes simply stop existing; the docs
  must SAY so instead of leaving the old warnings, per the reviews).
- **`tests/webui/test_boundary.py`** — THE inventory guard (97 tests):
  every external import ∈ the frozen inventory below; `core.*`/`tools.*`
  only via the seam; no re-forked cell formatters; the DYNAMIC surface
  (string module paths + f-string prefixes) pinned since v1.28.12;
  the INVERSE rule (nothing in the four trees imports `webui.*`)
  enforced since v1.28.12. Failing messages tell the next editor
  exactly which file to update. The inventories are hand-maintained
  (the one-shot generator retired in v1.28.13 — `git show
  4bc430e:scripts/regen_boundary_inventory.py` brings the walk back;
  the paste is the human act — a self-regenerating inventory approves
  its own growth and guards nothing).
- **`webui/README.md`** — the package's own map (layers, service
  families, contracts) written to travel with the code.
- **[v1.28.12] The security + hermeticity round** — the nota-import
  preview escapes AT THE SINK (`importCell` in app.js) + the server
  sanitizes third-party-PDF text fields (`nota_import._clean_text`);
  theme ids validate against the registry (the cookie-controlled
  path/selector closed); `tests/webui/conftest.py` collects without
  `.env` (PLANNER_MODEL default) and the backtest HTTP fixture is
  synthetic (no live cotahist.db needed); the preflight DB mirror has
  a drift guard against `data_sources` renames.
- **[v1.28.14] The DB-source groundwork round** — the ONE root resolver
  everywhere (`resolve_data_root()`: the JSON stores' private chains
  and the launcher's WAL root joined the contract — the wave-2
  reviewers proved both forked); the `WEBUI_DB_SOURCE`/`WEBUI_DB_URL`
  contract (`catalog.db_source()` — fail-loud validation, the launcher
  refuses `external` until the migration phase, the preflight panel
  shows the row, the URL never echoes credentials); the preflight's
  `.preflight_probe` write is gone (os.access — the
  diagnostics-never-mutate contract) and the JSON stores join the
  panel; §9's runbook moves only the WebUI's SLICE + gains the
  rollback step; §9b records the file-today/PostgreSQL-later plan.

## 4 · The inventory (the frozen moving surface)

Consumer counts per module; the authoritative mirror is
`INVENTORY` / `DYNAMIC_INVENTORY` / `DYNAMIC_PREFIX_INVENTORY` in
`tests/webui/test_boundary.py` (regen: see §2, principle 2). Grouped by
what happens at the cut.

### 4.0 The real size of the move (the reviews' measured correction)

Module-precision transitive closure of `webui/` through the four trees
(AST walk, post-seam, measured at v1.28.12 — the reviewers' point
stood: "extract the webui package" understates the move by ~3×):

| tree | modules | LOC | at the cut |
|---|---|---|---|
| `webui/` | 53 | 26,920 | moves as-is |
| `skills/` | 124 | 29,339 | moves wholesale — the engines + colors + helpers |
| `data_sources/` | 58 | 13,287 | moves wholesale — the query + sync engines + catalogs |
| `core/` | 16 | 1,808 | ~3 parts port (atomic_write, a slim config) — the rest of the 16 is the gateway mount chain (the CUT LINE: it drops, it does not move) |
| `tools/` | 1 | 208 | one file: `report_ops/formats.py` (pure functions, stdlib-only) |
| **closure** | **252** | **71,562** | |

The agent repo keeps ~118 of its 134 `core/` modules and 353 of its
354 `tools/` modules — the standalone needs almost none of them.

**[v1.28.14] Both numbers, honestly** (the wave-2 review's correction):
the 252 / 71,562 closure is the POST-CUT PROJECTION — it holds only
after the moving trees are pruned of their own `core.*`/`tools.*`
imports (§4.7). The CURRENT full closure — the trees as they stand,
their own imports included — is **366 modules / 85,288 LOC** (73
`core/` + 56 `tools/`). Publish both: the projection is the target,
the current number is the move you actually stage.

### 4.1 core — PARTS move, through the seam

| module | consumer(s) | at the cut |
|---|---|---|
| `core.atomic_write` | `webui.ports` | port as `webui/_vendor/atomic_write.py` (or a tiny util) — 2 call sites, zero agent deps |
| `core.config` (`cfg`) | `webui.ports` | port the config class MINUS the agent fields (memory_root stays — the DB root; agent paths drop); `_vendor/config.py` |

| `core.gateway_backend.routes` | `webui.app` (the cut line) | DROPS — the standalone WebUI has no MCP gateway mount |
| `core.db_wal` | `webui.py` (the launcher — OUTSIDE `webui/`, so the boundary test never saw it; the wave-2 review did) | [v1.28.14] the launcher resolves the root via the ONE chain and passes it in; the ~30-line stdlib pragma pass ports into `run.py` at the cut |

### 4.2 tools — the formatters move, through the seam

| module | consumer(s) | at the cut |
|---|---|---|
| `tools.report_ops.formats` (apply_fmt, fmt_brl, fmt_int, fmt_num, fmt_pct) | `webui.ports` (→ 13 services + `_fmt`) | port as `webui/_vendor/report_fmt.py` — pure functions, zero deps |

### 4.3 data_sources — moves WHOLESALE (the directories + their DBs)

Everything under `data_sources/` that the inventory names; the modules
below are the exact import surface (their internal deps come along).

| tree | modules consumed | by |
|---|---|---|
| `b3` | `api.query_engine`, `api.catalog` ([v2.2.0.9] the 🏷️ Ticker page's 🔍 Busca pane — instruments.db's own connect, read-only), `cotahist.query_engine`, `cotahist.derivatives_query`, `cotahist.catalog` (the [v2.1.4] 💧 liquidez read — the 20/60-session average à-vista volume; the [v2.1.6] 📅 TODOS B3-stocks fallback — the bdi-2 universe; [v2.2.1.10] the company Extra 🧮 Termo charts' Cotação series — the à-vista closes per class; [v2.2.1.11] the join keys on the NORMALIZED 10-char RptDt — the derivatives source can carry full timestamps), `dividends.catalog` (the [v2.1.9] BDR union + the Painel proventos cards' offline read), `dividends.sync_engine`, `index.catalog`, `index.query_engine` | options, home, portfolio, portfolio_views ([v2.2.0.2] the 🗺️ indices allocation read rides rank_history), proventos, screener, indexes, dividendos, tickers ([v2.2.0.9] the rankings/listing ride cotahist's market_snapshot — EOD only, no live overlay — and the Busca pane reads instruments.db; [v2.2.1.13] the Extra catalog COUNTS ride ONE COUNT(DISTINCT CASE) SQL pass whose bucket predicates import extra.py's own _EXTRA_BUCKETS vocabulary — badge/table drift is structurally gone, and the memo keys the instruments DB's (mtime, size) signature including the empty no-DB state), portfolio_perf ([v2.2.1.12] the 💼 Carteira (resumo) widget's shared walk — daily_closes for the mês/ano baselines; [v2.2.1.13] the walk's Resultado (total) reads the SIGNED cost basis — Σ close × qty − Σ qty × PM, the cross-account long/short hedge never cancels into a fabricated weighted PM) |
| `bcb` | `focus.query_engine`, `sgs.query_engine` | focus, macro, portfolio_perf |
| `cvm` | `_bridge`, `_db`, `cgvn`, `fre.query_engine`, `ipe`, `vlmo.query_engine` (the [v2.1.3] 📅 demonstrações alert card read the ITR/DFP DBs through `_db` + `_bridge` — last-filed-period lookup, read-only; the card left in [v2.1.9], the restored proventos pair reads through ProventosService) (+ the itr/dfp engines behind `_db`/sync, which the WebUI's sync page drives) | proventos, company, comparison, screener, governance, shareholders, ipe, insiders, home (the [v2.1.13] insider cluster-buy Painel card reads vlmo.query_engine directly) |
| `ddm` | `acoes.catalog/query_engine`, `dividends.catalog/query_engine`, `fluxo.query_engine`, `focus.query_engine`, `inflation.query_engine`, `juros.query_engine`, `poupanca.query_engine` (+ `home`'s inflation/juros/poupanca reads) | app, acoes, dividendos, fluxo, focus, home, inflation, juros, poupanca, proventos |
| root | `data_sources._cache` (the webui payload cache facade) | comparison, financials, screener, valuation |
| root | `data_sources._base.catalog` — the ONE data-root + DB-source contract (`resolve_data_root()` / `data_file()` / `db_source()`, [v1.28.14]) | preflight, settings, portfolio, portfolio_provents, proventos, home, company, ir_helper, portfolio_perf (the JSON stores + the module TTL caches' root keys ride it; [v2.2.0.9] the root-isolation sweep extended the root keys to proventos' events cache/self-heal flags and home's Painel payload memo signature; [v2.2.0.10] the sweep's continuation — company's header memo/inflight, ir_helper's asset-class memo, portfolio_perf's px/CDI/DARF caches and the Ticker page's section/snapshot memos all carry the resolved root) |
| root | `data_sources.quotes.live` ([v2.1.15] — the LIVE chain: `quotes()` for the FX pairs + index/crypto reads, `b3_quotes()` for the carteira's .SA overlay, `intraday_series()` for the 📅 Diário walk; NO local DB — Yahoo/TradingView HTTP with the TTL/memo state living in the webui services) | home, macro, portfolio, portfolio_perf |

DBs under the data root: `cotahist/`, `ddm/*` (ações, dividends, fluxo,
focus, inflation, juros, poupanca), `bcb/sgs`, `cvm/*` (itr, dfp, fre,
ipe, vlmo, cgvn, dividends), `webui_settings.json`,
`webui_portfolio.json`. The standalone keeps the same data root via
`WEBUI_DATA_ROOT` (the ONE chain travels WITH `data_sources/_base/`);
`MEMORY_ROOT` in .env stays the canonical default while the WebUI
lives inside the agent repo.

### 4.4 skills — moves WHOLESALE (the used subtrees)

The WebUI consumes skills in three roles — engines (the numerics),
colors (the schemes), and the shared report scaffolding:

| subtree | modules consumed | role |
|---|---|---|
| `skills/_base` (+ `.sync_guard`) | the sync guard, engine cache scope | the freshness/sync contract the Sincronização page rides |
| `skills/_colors` | `dpa`, `divyield`, `payout`, `profitability`, `price`, `proventos`, `vocab`, `eventos`, `margins`, `multiples`, `liquidity`, `pershare`, `leverage`, `efficiency`, `inflation`, `juros`, `poupanca` (the whole subtree — proventos loads scheme modules dynamically via `f"skills._colors.{module}"`, pinned in `DYNAMIC_PREFIX_INVENTORY`) | the color-scheme registry (ONE home per scheme — no new colors ever; `margins` = the Margens/crescimento ladder, `multiples` = the multiples-family ladders + the key router, `liquidity` = the Liquidez 4-band ladder [WebUI v2.0.4]; `pershare` = the per-share R$ ladders for the Per-share table's Valor column, `leverage` = the Alavancagem/risco family (Dívida/PL · FCO/Dívida · Multiplicador · Cobertura · COE · Beta), `efficiency` = the Giros + CapEx/Receita [WebUI v2.0.5]; `inflation` = the two uploaded inflation sheets (monthly + accumulated 12m, every 12m edge 12x the monthly one), `juros` = the rate-level stance ladder (the accumulated sheet's edges on Selic/CDI/Meta levels) + the ÷252 DAILY twin (same hues/verdicts, daily-named edges — the CDI diário read [v2.2.0.10]), `poupanca` = the yield's own monotonic-up scheme [WebUI v2.0.7]) |
| `skills/_freshness` | freshness formatting (consumed by macro + [v2.1.14] acoes/dividendos/focus/fluxo for the family 🛰️ lines) | sync freshness |
| `skills/cvm/*` | calculations registry + engines (price, shares, dre.earnings, altman_z, dupont, wacc), financials modes + fetchers + report analysis, historical, comparison, valuation reports, dividends modes, shareholders, `_shared_report` (company_header, tooltips), backtest helpers | the whole fundamentalist family's numerics + section builders ([v2.1.3] portfolio's ⭐ fundamentals read the financials TTM mode too — the RAPT4 fallback; [v2.1.7] financials reads the DVA mode for the per-exercise payout table; [v2.1.8] wacc_history carries the row's own effective tax — the WACC what-if pre-fills with it) |
| `skills/ddm/*` | helpers for acoes, dividends, fluxo, focus, inflation, juros (+ `juros.history`), poupanca | DDM display helpers (see §4.5 — the formatting-ownership decision) |
| `skills/b3/*` | `index.helpers`, `options.helpers` + `options.modes.dashboard`, `price.engines` | index/options/price engines |

### 4.5 Formatting ownership (the reviews' "22 edges" finding, adjudicated)

The verifier measured 22 formatter edges leaving `webui/`: 10 to
`tools.report_ops.formats` (now routed through the seam) and 12 to ten
`skills.*.helpers` modules. Verdict:

- The **repo-boundary half is moot**: `skills/` moves WITH the spin-off
  (§4.0), so a `webui → skills.*.helpers` import is an INTERNAL import
  at the cut — not a cross-repo dependency. Routing ~12 domain-display
  imports through `ports.py` indirection would be churn without value.
- The **consistency half was real, and is answered by DECISION, not
  dedup**: the per-domain display variants the reviewers' probe showed
  (`R$ 1234,50` in Ações, `R$ 0,017250` in Proventos, `R$ 1.234,50 mi`
  in Fluxo, 3-decimal `%` in Índices) are DELIBERATE per-domain display
  contracts — the 6-decimal DPA was a v1.28.6 user ask, the `mi`
  compact rides the chart axes. They are documented in
  `webui/services/_fmt.py`'s variant list + each domain's own helpers,
  and every edge stays pinned in `INVENTORY` (a new `format_*` edge is
  a conscious decision, visible in the plan).
- **The rule that holds**: generic PT-BR cell formatting has ONE home
  (`webui/services/_fmt.py` — the webui family's own cells); per-domain
  display conventions live with their domain (the DDM/B3 helpers), and
  the two never mix. At Phase 4 (post-cut governance) the standalone
  MAY point the skills-side helpers at a shared leaf — that is a
  standalone-repo decision, recorded here so "which formatter is
  canonical" never forks silently.

### 4.6 The dynamic surface (pinned since v1.28.12)

| module | reached by | shape |
|---|---|---|
| `data_sources.b3.dividends.sync_engine` | `webui.services.sync` (also statically by proventos; [v2.1.14] `webui.services.dividendos` reads `_bdrx_tickers` for the seed note) | `importlib.import_module` string in `_BULK_SYNC` |
| `data_sources.cvm.bridge.sync_engine` | `webui.services.sync` | `importlib.import_module` string in `_BULK_SYNC` |
| `skills._colors.*` (any scheme module) | `webui.services.proventos` | f-string prefix load |

The boundary test scans every string constant + f-string static part
for root-prefixed module paths; a new dynamic edge fails the suite
until it lands here (and in `DYNAMIC_INVENTORY` /
`DYNAMIC_PREFIX_INVENTORY`).

### 4.7 The moving trees' OWN imports (the wave-2 measured correction)

The inventory above is one-sided: it enumerates `webui → external`,
but the trees that move WHOLESALE carry their own agent-only imports,
which the boundary test cannot see (it walks `webui/` only). The
wave-2 reviews verified them at 4bc430e — the round's biggest finding:

| import | where | the Phase 0.5/1 decision |
|---|---|---|
| `core.br_validator` | 41 files in `skills/` + `data_sources/` (274 lines, stdlib + pydantic) | moves AS-IS (no agent deps) |
| `core.tracer` | 8 files (the sync engines — a facade over `core/observability/tracer_engine`) | a null-object tracer stub at the cut |
| `core.config` | 5 files — incl. `_base/catalog.py` (the data-root contract's own home) and `cvm/_db.py` | preserved import path (a small compatibility package) or repointed onto `_vendor/config` — decided at Phase 0.5, not discovered at the cut |
| `tools.*` | 19 files in `skills/` (incl. `tools.report_ops.formats` in the report builders) | preserved import path (`tools.report_ops.formats` compat package) |
| `core.db_wal` | `webui.py` (the launcher) | §4.1's row — the pragma pass ports into `run.py` |
| `core.gateway_backend.routes.*` | `webui/app.py:354` (ONE import site — the gateway mount) | **[v2.2.2.5] the 284→55 collapse, recorded:** cutting this single block drops 229 agent-repo modules from the closure (the LangGraph/MCP surface — langgraph, langchain-core, chromadb, chonkie, playwright, tree-sitter, prometheus-client, structlog… none of which a published finance WebUI needs). The standalone's `--standalone` mode already exercises the cut at runtime |
| `registry` (the root MCP registry) | `skills/dispatcher.py` + `data_sources/dispatcher.py` (2 sites) | a slim plugin-registry compat shim (the registry's own `workflows.*` fan-out is what makes it heavy) |
| `tools.browser_ops.*` | `skills/investsite/fetcher.py` (1 site) | **drop `skills/investsite` from the move** — nothing under `webui/` references it (12 modules the standalone never ships) |

The §3 claim "no service file changes" is corrected: the repoint
sites are `ports.py` PLUS the trees' compatibility decisions above —
which is exactly why Phase 0.5 exists (§6).

**[v2.2.2.5] The re-measured denominator (the v2.2.2.4 external
reviews' walk):** the agent-root dependency surface of the moving
trees is **24 modules, not 284** — the single `core.gateway_backend`
import is what drags the 94-module workflow family in (the table's
three new rows above are the actual cut decisions: gateway at the
root · the registry shim · investsite dropped). The genuinely open
port list: `core.atomic_write` · `br_validator` · `config` + the 12
`core.config_backend.*` modules (§4.7's compat package) · `contracts`
· `db_wal` · `path_guard` · `tracer` → `observability.tracer_engine`
· the six `tools.report_ops.*` formatters that move anyway — a
`spinoff-closure-standalone.json` computed with the gateway already
cut (Phase 2's re-walk) puts the REAL port list on one page.

### 4.8 The financials pipeline's own seam (the v2.2.1.4–1.8 perf line + the v2.2.1.8 pipeline review)

The Financeiro pipeline (the heaviest read path the standalone will
own) got four perf rounds inside the agent repo: scoped per-view
payloads + single-flight + the statements-only fingerprints
(v2.2.1.4–1.7), then the v2.2.1.8 stale-while-revalidate payload
serve, the ends-only TTM walk, the engine-cache `synchronous=OFF`
commit cut, and the review fixes (the ROIC manifest, the SWR
fingerprint re-resolution, the year-ago pairing guard, the alias-index
reuse). What that means for the cut — and what the v2.2.1.8 pipeline
review (an independent LLM pass over the whole fetch→engine→metric
chain) proposes beyond it:

**What already holds the line:**

- `webui/services/financials.py` is payload ORCHESTRATION only (view
  manifests, the payload cache + SWR, PT-BR notes) — the financial
  computation it still owns (`_dva_payout`, `_wacc_components`,
  `_year_end_prices`/`_company_sibling_tickers`, `_red_flags` + the
  `_rf_*` builders, ~600 lines) mirrors `skills/cvm/financials/report/`
  helpers and moves there at the cut;
- the engine→metric composition is genuinely registry-driven
  (`skills/cvm/calculations/_registry.py`), and the scoped manifest
  (`only=`) is the product policy the WebUI writes — a spinoff-ready
  seam;
- every payload the user hits now survives a quotes sync
  (statements-only fingerprints) and serves stale-while-revalidating
  when a sync does move it.

**The review's reorganization proposals (the cut's Phase 0.5 backlog):**

1. **Split `data_sources/_cache.py`'s three layers** (engine cache,
   webui payload cache, fingerprint computation) — the engine-cache
   store ships WITH `skills/cvm/calculations`; the payload store +
   `webui_fingerprint*` ship with the orchestrator (the webui
   namespace strings are webui policy living in a data module).
2. **Move the ~600 lines of financial computation** (above) out of
   `webui/services/financials.py` into `skills/cvm/financials/report/`.
3. **Extract the view manifest** (the `sec` map, `_RISCO_METRICS`,
   the period budgets — hardcoded webui policy today) into a
   declarative `skills/cvm/financials/views.py`; the spinoff gets its
   product definition in one file.
4. **Hygiene**: expose a 3-function public surface from
   `skills/cvm/financials/fetchers.py` (the webui imports private
   names today); the metrics.py account-code catalog joins the
   data-catalog side later.

**The review's remaining perf picks** (registered in
[ROADMAP.md](ROADMAP.md)'s `[dados]` financials-pipeline block): the
batched engine-cache writes per scope (one transaction instead of
~10² open/commit/close cycles), the per-SOURCE fingerprint memo (~120
queries → 4 per company per TTL), the one-pass statements (the
full/trajetória builds re-fetch the same DFP/ITR rows 4-5×), the
statements()/red_flags_view() single-flight + SWR, and the
`full`-view default retirement. All are incremental, all are
spinoff-neutral (they live inside the seam either side of the cut).

## 5 · The proposed standalone layout

```
agent-webui/                     (repo root)
  run.py                         (the old webui.py, minus gateway hints)
  webui/                         (the package as-is, plus _vendor/)
    ports.py                     (imports repointed: core/tools → webui._vendor)
    _vendor/                     (the ported parts — atomic_write, config,
                                  report_fmt; small, pure, pinned)
    services/  adapters/  routes/  templates/  static/  locales/
    themes/   _fmt.py  i18n.py  theme.py  templating.py  validators.py
  data_sources/                  (ported wholesale — the used trees)
  skills/                        (ported wholesale — the used subtrees)
  database/                      (the standalone's data root — RENAMED
                                  from the agent's memory_db/ at the
                                  handoff (§9): the WebUI's data is not
                                  the agent's "memory" (the agent's
                                  agent.db/chroma/… stay with the agent);
                                  WEBUI_DATA_ROOT points here after the
                                  move)
  tests/webui/                   (the per-area suite + test_boundary)
  pyproject.toml                 (its own deps: fastapi, uvicorn, jinja2,
                                  htmx vendored…; requirements subset)
  docs/                          (API, ARCHITECTURE, CHANGELOG, …)
```

`ports.py` after the cut (the ONLY changed import surface):

```python
from webui._vendor.atomic_write import atomic_write
from webui._vendor.config import cfg
from webui._vendor.report_fmt import apply_fmt, fmt_brl, fmt_int, fmt_num, fmt_pct
```

## 6 · The phases

- **Phase 0 — DONE (v1.28.11 + v1.28.12 + the v1.28.14 groundwork).**
  The seam (`ports.py`), the one-home formatters (`_fmt.py`, 14 files
  deduped), the enforced boundary (`test_boundary.py` — now 97 tests
  with the dynamic surface + the inverse rule), this plan + the
  inventory, `webui/README.md`, the in-code cut-line marker, the
  security + hermeticity round (the XSS sink closed at the source AND
  the sink, the theme-cookie whitelist, the hermetic test kit, the
  preflight drift guard, the data-root contract), the ONE root
  resolver + the DB-source contract (v1.28.14 — §9b).
- **Phase 0.5 — the closure audit (the wave-2 reviews' reorder: before
  ANY packaging).** Freeze the COMPLETE import closure of the moving
  trees — their own `core.*`/`tools.*` imports (§4.7's table), the
  launcher, the tests, optional imports, CLI entry points, logging and
  tracer hooks, agent-root-relative file reads, background threads and
  scheduler ownership — and DECIDE the compatibility packages
  (preserved import names vs repointed imports). The staged build
  (Phase 1) proves it with the agent's `core/` and `tools/` ABSENT: a
  clean venv inside the agent checkout proves nothing (sys.path keeps
  feeding it the imports the standalone won't have).
- **Phase 1 — the standalone bootstrap trial (in the agent repo).**
  `webui/pyproject.toml` + a `requirements-webui.txt` subset
  (fastapi, uvicorn, jinja2, requests, httpx, pandas, numpy,
  python-dotenv, pdfplumber/pypdf, beautifulsoup4, pyyaml — NO
  langgraph/chromadb/playwright/tiktoken); the launcher gets a
  `--standalone` smoke mode (gateway mount skipped by flag, proving
  the cut line drops cleanly; a missing data root REFUSES to start or
  takes an explicit `--allow-empty-data` — the fresh standalone has
  no agent repo to seed it, and an accidental empty root must not
  boot as "healthy"); CI (GitHub Actions, py3.11, the `tests/webui`
  subset + the moved trees' OWN engine test directories against a
  clean venv — the clean-venv run IS the proof the dependency set
  shrank, and `test_boundary` runs in it too). The acceptance gate
  (the wave-2 reviews' upgrade of "clean venv"): build the wheel,
  install it in a FRESH venv, run it from OUTSIDE the checkout with
  the original repo unimportable, exercise the HTML/HTMX/JSON and
  sync-status paths, verify templates/static/themes/locales ship IN
  the artifact, and verify `WEBUI_DATA_ROOT` points at the intended
  tree with no fallback dir created. Also: `_vendor/config.py` lands
  here (slim memory_root + webui settings, no agent fields, no
  PLANNER_MODEL — a pinned attribute contract, not "the config class
  minus some fields") — the conftest shim of v1.28.12 retires with
  it.
- **Phase 1.5 — app.js split (pre-cut, zero-Python, zero-contract).**
  10,990 lines / 207 top-level functions / 64 globals (the reviewers'
  measured numbers — the "~7k" in older docs was stale) — the 55
  existing section banners are the module map. Split along them into
  `webui/static/js/modules/*.js` as PLAIN ordered `<script>` tags
  (no bundler, no SPA — the standing constraint), starting with the
  chart lifecycle (the leak-prone part), then the page initializers
  (`initCarteiraPage` alone is 2,920 lines). The standalone repo must
  not be born with an 11k-line file.
- **Phase 2 — sync engine audit.** The Sincronização page drives
  `data_sources` sync engines; audit each sync path for agent-only
  imports (trace/log helpers) and pure-function-ize what needs it. The
  inventory already proves the WebUI's direct surface is clean — this
  phase walks the engines' own internals (the `_BULK_SYNC` dynamic
  entry points included).
- **Phase 3 — the cut.** New repo from the layout in section 5;
  `ports.py` repoints; `app.py`'s gateway try-block drops (the
  unauthenticated /chat //task //ws surface stops existing — the
  docs SAY the posture changed, they don't keep warning about routes
  that are gone); the data root points at the moved slice via
  `WEBUI_DATA_ROOT` (§9's handoff runbook — the standalone's
  `database/` root, the WebUI's SLICE only; the agent's own DBs stay
  in `memory_db/` with the agent); `tests/webui` moves
  with it (the boundary test keeps enforcing the now-internal rules:
  the INVENTORY rows for wholesale trees become no-ops that still
  guard the internal layering); agent repo keeps everything else,
  including its own `core/`, `tools/`, `skills/`, `data_sources/`,
  `server.py` — the trees are duplicated at the cut (the agent keeps
  working), and the two copies converge when the package replaces
  the in-repo webui (Phase 4).
- **Phase 4 — post-cut governance.** Decide the upstream relationship
  for `data_sources`/`skills` (fork-and-own vs. shared subtree vs.
  private package), split the CHANGELOG streams, version the
  standalone (it starts where the WebUI left: v1.28.x lineage
  continues), keep `test_boundary.py`'s inventory as the standalone's
  own import discipline, decide the shared-leaf formatter question
  (§4.5), and ship the API + MCP surface (§8). The upstream decision
  now has a DIRECTION (v1.28.14, the user's): the standalone becomes
  a PUBLISHED PACKAGE and the agent repo eventually consumes it,
  replacing its in-repo `webui/` — the trees stay duplicated until
  that swap, then converge.

## 7 · Risks & open questions

1. **`cfg` is agent-shaped today.** `core.config.Config` carries agent
   fields (paths, MCP, workflows) — and `core.config_backend/models.py`
   even REQUIRES `PLANNER_MODEL` at import (the hermeticity bug the
   verifier executed: 60 failed / 175 errors on a fresh clone; the
   conftest default of v1.28.12 is the stopgap, `_vendor/config.py` at
   Phase 1 is the fix).
2. **`.env` keys.** The WebUI reads sync/schedule keys via `cfg`; the
   standalone `.env` documents only the WebUI subset
   (`WEBUI_DATA_ROOT`, `WEBUI_ALLOW_LAN`, `WEBUI_NO_SYNC`, port) and
   ships a `.env.example`.
3. **The sync engines' CLI surface.** Some engines have `python -m`
   entry points that may assume the agent repo layout (`core.db_wal`
   keeps a preflight HINT string + the launcher import — §4.1/§7.4).
   Phase 2 audit covers it.
4. **WAL setup.** [v1.28.14 — corrected] The launcher runs the WAL pass
   over the ONE chain's resolved root (`resolve_data_root()` →
   `core.db_wal.enable_wal_on_all_dbs(memory_root=root)`); the
   `core.db_wal` import itself is launcher-owned and ports into
   `run.py` (§4.1). The wave-2 review caught the old claim being wrong
   in BOTH directions: the import was real (not a preflight hint), and
   the root it walked ignored `WEBUI_DATA_ROOT` (a moved-tree WAL
   setup would touch the agent's DBs, not the standalone's).
5. **Vendored JS + themes/locales** are already self-contained — no
   risk.
6. **Version lineage.** Keep the CHANGELOG contiguous across the cut
   (one line in the standalone's first release points back at the
   agent-repo history) so "what changed when" never forks silently.
7. **Where do `skills/_colors` schemes evolve?** If both repos need the
   schemes after the cut, the registry family (small, pure) is the
   likeliest candidate to become the FIRST shared package — decide at
   Phase 4, not now.
8. **DB schema versions.** The DBs carry `PRAGMA user_version` (the
   ITR re-key's marker, currently 2). The standalone's preflight
   already warns on it; the policy (a newer `user_version` than the
   app knows = refuse to run, not "empty pages") gets documented with
   §9's runbook.
9. **The WebUI's slice vs the agent's own state** ([v1.28.14] — the
   wave-2 review's §9 correction): `memory_db/` also holds the
   AGENT's own files (`agent.db`, `task.db`, `sleep_learn_db`,
   `memory_audit.db`, `gateway_tasks.db`, `chroma/`,
   `understand/chroma/`). They NEVER move — §9 moves the WebUI's
   slice only, and the agent's `MEMORY_ROOT` keeps pointing at what
   stays. A whole-root "RENAME" would break the agent's MCP server,
   memory engine and kgraph mid-flight — the runbook says so now.

## 8 · The standalone's API + MCP surface (the simple-machine rule)

The standalone WebUI ships its own machine interface — **way simpler
than the agent repo's MCP/LLM stack** (no langgraph, no chromadb, no
playwright, no tiktoken; the whole thing is one module + the existing
services):

**a) The JSON API (already live, keep + formalize).** The generic
endpoint family (`/api/webui/company/{ticker}/sections/{key}`, the
`/api/webui/mercado/*`, `/api/webui/tools/*`, `/api/webui/portfolio/*`
surfaces) is the standalone's public API. The payloads are
PRESENTATION-ONLY (pre-formatted PT-BR strings — documented in the
README; the `*_raw` companions used by comparison/screener sorting are
the sanctioned numeric exception). `/api/webui/adapters` (v1.28.12)
 serves the registry manifest so consumers validate their keys
 against the live server instead of drifting.

**b) The MCP server (Phase 4's first standalone feature — the design).**
A MINIMAL, READ-ONLY MCP server over the same services, one module
(`webui/mcp_server.py`), stdlib-only JSON-RPC over stdio (the MCP
framing is three message shapes — no SDK needed at this size):

| tool | over | notes |
|---|---|---|
| `listar_instrumentos` | screener/search | ticker + name, the ticker-pattern contract |
| `cotacao` | quotes engine | last close + day % + 52w position, one ticker |
| `historico_precos` | cotahist query engine | OHLCV series, range param |
| `indicadores` | ratios registry | the company's ratio snapshot |
| `carteira_resumo` | portfolio views | the user's positions + totals (READ-only) |
| `rankings` | home cards | the Painel's ranking boxes |
| `sync_status` | sync service | freshness per source (no trigger — read-only) |

Rules: read-only (no sync triggers, no writes); loopback by default;
auth posture mirrors the HTTP app's (LAN exposure is the explicit
opt-in). "Basic agent functions" — if they ever come — grow from this
same read-only surface (tools that ANSWER questions), never from
re-importing the agent repo's tool machinery.

**[v1.28.14] The SDK amendment (the wave-2 reviews' point — taken).**
The "three message shapes, no SDK" framing is WITHDRAWN: a compliant
MCP server still needs the initialization lifecycle, protocol-version
negotiation, capability declarations, notifications, error handling
and correct stdio transport — hand-rolling a spec you don't own is a
rewrite in disguise. The server uses the official minimal `mcp` SDK
(already an agent-repo dependency — `mcp.json`, FastMCP), stdio,
read-only. The per-tool contract gaps the reviews listed land in the
Phase 4 design notes: explicit quote dates/units/null semantics
(`cotacao`, `indicadores`), range + point limits (`historico_precos`),
pagination + ticker normalization (`listar_instrumentos`), account
scoping + local/stdio-only for `carteira_resumo` (read-only is not
harmless — it exposes personal portfolio data), stable ranking ids,
stale-vs-unavailable (`sync_status`). And the HTTP side: before the
first external consumer, `__version__` + an `API_VERSION` field in
the `/adapters` manifest + the `/api/webui/` no-prefix decision are
settled (versioning AFTER the cut is a breaking change; now it's a
constant), the per-family alias endpoints get deprecated in API.md at
the cut, and any machine-facing endpoint that would force parsing
PT-BR strings ships typed values instead (the `*_raw` companions stay
the sanctioned numeric exception).

## 9 · The DB handoff runbook (the cut's operational step)

The data root is gitignored state — the PRODUCT, not a cache. The cut
does not copy it; it MOVES it (one writer, ever). The wave-2 reviews
corrected the runbook's scope and gave it its rollback; both are in.

**THE SLICE (v1.28.14's correction):** the move is the WEBUI's SLICE
only — `b3/`, `bcb/`, `cvm/`, `ddm/`, `cache/` (the payload cache),
`webui_settings.json`, `webui_portfolio.json`. The agent's OWN state
never moves: `agent.db`, `task.db`, `sleep_learn_db`,
`memory_audit.db`, `gateway_tasks.db`, `chroma/`, `understand/chroma/`
stay in `memory_db/` with the agent (`MEMORY_ROOT` keeps pointing at
them — a whole-root rename would break the agent's MCP server, memory
engine and kgraph mid-flight).

1. **Freeze writes** — stop accepting new sync jobs, DRAIN the active
   workers (the scheduler's stop must JOIN, not just signal — Phase 2's
   lifecycle work), stop the WebUI, stop the agent, every background
   job touching the DBs. The git tag of the last green agent commit is
   cut BEFORE this step.
2. **Checkpoint WAL** — `PRAGMA wal_checkpoint(TRUNCATE)` on every DB
   (a WAL-mode DB can hold committed transactions in its `-wal` file;
   copying only the `.db` loses them).
3. **Checksum** — the frozen report: per DB, size + SHA-256 after the
   checkpoint, `journal_mode`, `PRAGMA user_version`, `PRAGMA
   integrity_check`, table list, real `COUNT(*)` on the critical tables
   (the preflight panel's `MAX(rowid)` is a cheap sanity probe, NOT a
   migration-integrity proof — the wave-2 review's point); the two JSON
   stores get the same report (size + SHA-256 + JSON validity — they
   are the single most irreplaceable files in the tree; [v1.28.14] the
   panel checks them now). The manifest is written OUTSIDE the moved
   tree.
4. **MOVE the slice, don't copy** — the slice's old paths must never be
   writable again (two writers = forked DBs). The standalone's root is
   `database/` (§5's rename). Cross-volume: a rename is not atomic
   across volumes — freeze + verified copy (compare the SHA-256
   manifest) + only then delete the source.
5. **Validate** — re-run the panel (the same checksum manifest) against
   the new root (`WEBUI_DATA_ROOT` set): every DB present, every
   expected table present, `user_version` known, checksums + counts
   match the freeze report.
6. **Switch + ROLLBACK PLAN** — the standalone's `WEBUI_DATA_ROOT`
   points at the moved root. Rollback = re-point `WEBUI_DATA_ROOT` at
   the untouched original root (no `.bak` trees, per INSTRUCTIONS #12)
   — the checksum manifest is the arbiter of what a partial move left
   behind.

The preflight panel (root source + DB inventory + the JSON stores + the
DB-source row + the drift guard) is the runbook's instrument panel —
that is why the v1.28.12 + v1.28.14 rounds hardened it.

## 9b · The DB source plan — file today, PostgreSQL later

The v1.28.14 direction: the memory stays readable from the SQLite
FILES as it is, and the SAME data must eventually be readable from an
EXTERNAL database (docker-hosted) — first by the WebUI, later by the
agent itself. NO migration happens yet; this section + the contract in
code are the ground it stands on.

**The contract (shipped in v1.28.14):**

- `MEMORY_ROOT` (the agent's own `.env` var — same way the agent does
  it) stays the canonical FILES root for both the agent and the WebUI;
  `WEBUI_DATA_ROOT` still overrides it for the WebUI/standalone (and
  `.env` beats the process env — the core.config Windows fix, so the
  documented precedence is .env-first).
- `WEBUI_DB_SOURCE` = `file` (default) | `external` — recognized,
  validated, fail-loud in `data_sources/_base.catalog.db_source()`:
  an unknown value, `external` without `WEBUI_DB_URL`, or a non-
  PostgreSQL URL raise ValueError (a typo must never silently read
  files while the operator believes an external DB answers).
- `external` REFUSES TO START (the launcher gate + a FAIL row on the
  preflight panel): the external read path arrives with the migration
  phase — starting anyway (silently reading the SQLite files) would be
  exactly the half-configured fork the data-root contract exists to
  kill. A `WEBUI_DB_URL` set while `source=file` only WARNS at startup
  (staged for the migration, ignored until then). The URL never echoes
  credentials (`catalog.db_url_masked()` — logs and the panel show
  `postgresql://…@host/db`).

**Why PostgreSQL** (the decision, from the current architecture — 26
SQLite DBs of relational tables + 2 JSON stores, read through
per-domain engines with hand-written SQL):

- the smallest honest step: same relational model, WAL-style
  concurrent readers (the semantics the launcher already sets up
  pragmatically in SQLite), first-class psycopg/SQLAlchemy support,
  JSONB for the two JSON stores, `pg_dump` for backups, one docker
  image + a volume + a healthcheck (the migration phase ships the
  compose file);
- rejected: MySQL/MariaDB (the weaker JSON story, the licensing
  split), MongoDB (document model ≠ the tables + SQL the engines
  speak), DuckDB (file-bound analytics, not a server), and
  SQLite-on-a-network-share (documented corruption risk — and
  "external" exists precisely because WebUI + agent must read the
  same data from two processes without forking it).

**The migration phase (NOT now) — the shape:**

1. DDL per domain (the catalogs' CREATE TABLEs translated; JSONB
   variants for the 2 stores);
2. a one-shot import from the frozen SQLite slice (§9's checksummed
   freeze — pgloader or a small Python importer);
3. the engines' READ paths grow the external branch (per-domain
   psycopg connections; the SQL is mostly shared, the placeholders
   and a few pragmas differ) — with a dual-read verification against
   the files before any switch;
4. flip `WEBUI_DB_SOURCE=external` (the gate already refuses until
   this is real — the flag can never lie);
5. the agent adopts the same contract later (it lives in
   `data_sources/_base/catalog.py`, the tree the agent keeps its own
   copy of; the agent-side wiring is a post-cut decision).

**The rename:** in the standalone the data folder is `database/` (§5)
— the WebUI's data is not the agent's "memory".

## 10 · The review disagreements (recorded, not litigated)

The v1.28.12 reviews' findings that were deliberately NOT taken (the
v1.28.14 wave-2 ones are items 6-9):

1. **"The seam must cover `skills.*`/`data_sources.*` too"** (openai,
   deepseek, mimo, mistral) — they assume the standalone takes only
   `webui/`. This plan moves the engines WITH it (§4.0), so those
   imports are internal at the cut. The seam exists for the trees
   that DON'T move wholesale.
2. **"Delete the gateway mount now — unauthenticated surface"**
   (deepseek, minimax) — in the agent repo the mount is the user's
   feature (drive the agent from the WebUI). It is marked as the cut
   line; the standalone simply won't have it.
3. **"Self-generating / two-tier inventory"** (mimo, verifier) — a
   generated inventory re-derives the current state and approves its
   own growth. The frozen blocks stay the only gate; the regen SCRIPT
   prints the proposal and the paste is the human act. The verifier's
   churn data (46% of releases touch the edge set) was measured
   PRE-seam — post-seam new features import from `_fmt`/`ports`, so
   additions to the external inventory are rare by construction.
4. **"`kpi()` must enforce `value: str` now"** (verifier P2.1) — right
   direction, mid-stream enforcement risk; it is a Phase 1 contract
   task (with the runtime validators), not a v1.28.12 code change.
5. **"Split app.js before anything else"** (verifier, minimax) —
   scheduled as Phase 1.5, but AFTER the packaging trial: the split is
   zero-Python churn and does not gate the cut's correctness.
6. **"Start the standalone at v2.0.0"** (mistral, wave 2) —
   contradicts §7.6's recorded decision: the CHANGELOG stays contiguous,
   the v1.28.x lineage continues, and the standalone's first release
   points back at the agent-repo history. Re-litigable with §7.6 on the
   table.
7. **"Route the gateway mount through ports.py"** (mistral, wave 2 —
   again) — §10.2 already adjudicated it: the mount IS the cut line, and
   the standalone simply won't have it. Third raise, same verdict.
8. **"A `webui/_vendor/catalog.py` wrapper for the DB path"** (mistral,
   wave 2) — the resolver lives in `data_sources/_base/catalog.py`,
   which moves WITH the wholesale trees; wrapping it in webui would
   fork the ONE contract one home exists to protect. The real gap the
   reviews found (the trees' own `core.config` import) is handled where
   it lives (§4.7).
9. **Known limit, accepted for now** (deepseek + minimax, wave 2 — the
   computed-path bypasses): the boundary guard pins literal strings and
   f-string static parts only; `".".join(...)`-built and variable-rooted
   dynamic imports are invisible to the static walk (the probes proved
   it — four ways around the guard, all executed). The candidate fix is
   a runtime meta-path guard test (a subprocess importing `webui.app`
   with a finder raising on the four roots) + the REPO-resolution and
   bare-root-regex fixes. Scheduled as the guard-hardening round — NOT
   snuck into v1.28.14 (the DB-source groundwork keeps its scope).

---

*The inventories are hand-maintained (v1.28.13 retired the one-shot
generator — `git show 4bc430e:scripts/regen_boundary_inventory.py`
brings the walk back; the paste is the human act, the frozen blocks
are the gate). Any change to the moving surface must update BOTH this
document and `tests/webui/test_boundary.py` — they mirror each other.*

## 11 · The v2.2.2.0 readiness round (the review-fix + organize pass)

The user's directive: "lets focus on getting ready to make the spin off,
we wont do it yet, we wont break agent repo — but we can organize the
files, functions to be more effective in order to make the spinoff
easier in the future." This round is pure groundwork: every change is
inside the moving surface or the pure template/CSS layer, `main` stays
green, nothing moves.

### 11.1 What landed in code (each one a cut-easer)

1. **The KPI category is ONE source of truth now** — `_KPI_CATEGORY`
   rides the backend's `kpi_catalog[].category` payload (home.py);
   the ⚙️ Gerenciar Painel hidden-KPIs block reads it from the payload
   with the old JS map as a legacy fallback only, and the 🧩 "Outros"
   catch-all bucket is GONE (an unmapped key renders unlabeled, never
   a phantom category). At the cut the standalone ships ONE category
   list instead of two that can drift — the exact drift a stale JS map
   showed the user this round.
2. **The split-chain cache's negative TTL is correct** — and pinned by
   a BEHAVIORAL test (see §11.2); the v2.2.1.18 fix shipped with an
   inverted comparison (`elapsed > NEG_TTL`), which deepseek's review
   of the .18 commit caught (openai's read of the same line passed it
   — see the lesson below).
3. **The future-month vocabulary has a Python home** — `_FUT_MONTHS`
   + `_fut_month_label()` live in extra.py beside the shape fences
   (`_FUT_SHAPE`), pure Python with zero seam imports; the chart
   legends and the Instrumentos Mês column read them. The JS twin
   (`FUT_MONTH_CODES`) stays a DOCUMENTED mirror — the vocab.py
   precedent — and is a Phase-1 consolidation candidate (one JSON
   vocab served to both sides, same as the color vocabularies already
   ride).
4. **The identity card / topbar chrome is pure template + CSS** — the
   icon|ticker|name stack, the two-tone BraFin wordmark (Bra #008d7c ·
   Fin #f13839), the idle-search-line removal (`:empty`), the tighter
   topbar padding: nothing here touches a service; they port verbatim
   with the templates.
5. **The evolution charts' volume datasets are stepped areas** — the
   shape lives in the server JSON (`stepped + fill + backgroundColor`),
   rendered by the generic mountValCharts path; no client code owns a
   per-chart quirk to port.

### 11.2 The other LLMs' opinions (openai + deepseek on the .18
commit) — what was adopted, what was already clean

- **deepseek BLOCKER (accepted, fixed)**: the negative-TTL gate's
  comparison was inverted — inside the 60s window the miss re-hit the
  DB on every call, and past the window the cached empty chain served
  forever (the process-lifetime poison, delayed). The gate now reads
  `elapsed < NEG_TTL`; a failed retry re-stamps so the window
  restarts.
- **openai M1 (accepted, fixed)**: the ⭐-only selector's validity
  check ran for EVERY sibling (`starOnly && !a.watch → ok = false`),
  so a valid starred selection reset to 'all' whenever any unrelated
  unstarred account followed it — the user's "it doesn't keep the
  carteira selected" report.
- **openai M2 (accepted, fixed)**: a successful TradingView fallback
  left the Yahoo-phase negative stamp beside the fresh positive row —
  when the positive TTL (60s) expired the still-fresh negative (120s)
  held the miss for the gap. `_done` now retires the negative on
  publication AND fences the late-straggler failure against a fresh
  row.
- **deepseek's confirmed-clean list (no action)**: the union
  isolation, the radar per-ticker parse, the CNPJ dedupe, the KPI
  migration, the seeded-entry immortality — the .18 round's five code
  fixes were the right list.
- **openai's test-gap note (adopted as policy)**: "the new
  scope-normalization coverage checks source strings, not actual
  JavaScript behavior — that allowed finding 1 to escape." The round
  answers with `_node()`: tests/webui/test_static_assets.py now
  EXTRACTS the shipped function from app.js and EXECUTES it under
  node with mock data (both sibling orderings, both star modes, the
  zero-star fallback). That harness is the standalone's own
  JS-behavior test kit in miniature — at the cut it becomes
  `tests/static/` with the same extraction pattern, no browser
  needed.
- **The recorded lesson** (deepseek caught it, openai passed it): a
  freshness predicate's comparison direction is only proven by
  calling the READER again — `fresh is False` on an aged stamp means
  nothing until the next `_split_factor_chain()` actually re-reads
  the DB (the .18 test checked the predicate, not the retry; the
  v2.2.2.0 test counts the reader's DB hits through the whole
  hold/retry/recover sequence).

### 11.3 What this round deliberately did NOT do (the no-break contract)

- No file moves, no renames, no new boundary inventory entries: every
  change is inside the already-frozen moving surface (webui/*,
  data_sources/quotes/live.py, skills/cvm/calculations/engines).
- No `webui/ports.py` repoint, no packaging trial, no app.js split —
  the phases own those (§6); the round is zero-risk groundwork.
- The two runtime-memo seams the reviews asked about (the
  `_SPLIT_CHAIN_AT` stamp map, the live quotes' `_neg` side) stay
  in-module dicts — module-level state is part of what the wholesale
  move carries; no registry abstraction was invented mid-stream.

## 12 · The v2.2.2.1 readiness round (the honest-painel + perf-contract pass)

The user's directive stands ("getting ready to make the spin off, we
wont do it yet, we wont break agent repo — but we can organize the
files, functions to be more effective"): the round answers the user's
four bug reports + the two reviews of the v2.2.2.0 commit (deepseek +
openai, pasted in full), and every change is still inside the moving
surface. Nothing moves; `main` stays green; §11.3's no-break contract
held.

### 12.1 The user's four reports, fixed

1. **THE CONTRACT NOISE** (`[webui-adapters] contract violations in
   proventos:overview … unknown type 'sustentabilidade'`) — the
   proventos head pair has rendered client-side since v2.1.5/v2.1.7,
   but the contract's `SECTION_TYPES` never named the two card
   shapes, so EVERY overview dispatch logged a false violation. The
   vocabulary names them now (`sustentabilidade` + `consistencia`,
   with their own key-vocabularies + validation) — and the tests pin
   the exact shapes the service emits, `pair_with_next` included.
   Cut-easer: the contract vocabulary is ONE place for the cut's
   §8a API docs.
2. **THE 🔥 SELECTOR JOINS THE 💼 CONTRACT** (the user's "make this
   widget carteira selection CONTA:, behave like 💼 Carteira
   (resumo)"): the heatmap's select rides the ⭐-only mode now (the ⭐
   accounts only — no "Todas as contas", no 👤 user scopes — and the
   select hides at zero ⭐), through the ONE new builder
   `_hsScopeSelect` (both carteira widgets, one home, node-tested).
   Cut-easer: another JS twin pair collapsed into one function.
3. **THE STOCK-FUTURE CHART** (the user's "remove from chart volume
   da familia" + "make the volumes just columns"): the page drops the
   family Σ dataset and rides per-contract volume COLUMNS (bar
   datasets, the same left R$ axis, the month-labeled price lines on
   the right); the generic family pages KEEP the v2.2.2.0 Σ stepped
   area. openai's review asked for exactly these behavioral pins —
   they ride now (the X26/Z26/F27 month table, the bar shape, the
   family's stepped Σ, the after-hours dashed médio + its honest
   gap).
4. **THE 45s INSIDER HANG** (the user's "tried to add widget ⚠️ Avisos
   / 🏢 Registros de compra (insiders) — it doesn't add to the grid
   and the painel doesn't finish loading at all") — the root cause
   is measured and fixed (see §12.3): the card read the FULL VLMO
   history per held ticker through a REPLACE-normalized CNPJ that
   defeated every index (the synthetic benchmark: >300s at 300k rows).
   The card now rides `purchases_window` — the dedicated windowed
   read (compras only, deduped, no delivery join) on TWO new
   expression indexes; the one-time index build lands on the first
   read after the upgrade (no re-sync needed). The 45s abort banner
   itself also stopped "breaking the css of the grid" — the error div
   spans the full row now (`#home-grid > .error`).

### 12.2 The v2.2.2.0 reviews, adjudicated

- **deepseek's HIGH (resolved, no action)**: `_brazil_today_iso` /
  `_today_iso` "absent" from `dividends.py` — they live at :824/:819,
  past the review's ~378-line fetch cap (the file is 1,083 lines).
  The default-path `_split_adjusted_rate` and `build_canonical_events`
  raise no NameError. Lesson recorded for the next review prompt: a
  fetch-capped read of a 1k-line file is a finding to VERIFY, not a
  finding to fix.
- **deepseek's LOW — the stale "17-row" comment** (accepted, fixed):
  the note now says the list owns the count (29).
- **deepseek's LOW — `kpi_catalog` category** (verified clean, no
  action): the payload emits `{key, title, category}` per row
  (home.py :5465) — the review could only read 393 of 5,475 lines.
- **openai's LOW — the identity header could grow with a trade name**
  (accepted, fixed): the trade name rides the NAME line's own tail
  ("Full name · nome de pregão", muted 13px) — the block stays two
  lines beside the 44px icon, the header keeps its height.
- **openai's test gaps** (accepted, closed): the late-straggler quote
  guard is BEHAVIORAL now (`_publish` extracted to module level — the
  exact completion order: positive first, straggler failure second,
  the row stays unpoisoned; the EXACT `elapsed == ttl` boundary is
  pinned as strict `<`); the chart/month table got its behavioral pins
  (§12.1.3).
- **openai's verdict** ("would not block v2.2.2.0") + the standing
  lesson (test the observable behavior, not the predicate) — both
  recorded; this round's tests follow it throughout.

### 12.3 The VLMO perf contract (the cut carries it now)

The insider engines' reads filtered the CNPJ through
`REPLACE(REPLACE(REPLACE(CNPJ_Companhia…)))` — an expression the
schema's plain `idx_vlmo_mov_cnpj` could never serve. On a real
full-history db every `query()` degenerated into a full-table
correlated anti-join plus a delivery join that re-scanned its
materialized subquery per outer row: >300s at 300k synthetic rows
(the benchmark that drove the fix), minutes at real scale. The fix,
all inside the moving surface:

- **Two expression indexes** (movements: `(cnpj_norm,
  Data_Referencia, Versao)`; documents: `(cnpj_norm,
  Data_Referencia, Versao, Data_Entrega)`) — created by the schema on
  every sync AND opportunistically by the first read after this
  round (one writable connection, once per process, never creating
  a missing db, never raising).
- **The delivery join rewrite** — a correlated `MIN(Data_Entrega)`
  subquery (an index seek per row) replaces the materialized-scan
  LEFT JOIN; the semantics are identical (earliest delivery wins,
  the >30-days-early clamp stays).
- **The ONE literal** — `_CNPJ_NORM` in the query engine, pinned
  against the catalog's index expressions by test (drift between the
  two silently costs the whole contract).
- **The dedicated `purchases_window`** — the Painel card's own shape
  (compras, window, dedupe, three columns), 2ms at the 300k-row
  benchmark vs >300s for the old full-history read.

Why it matters to the SPIN-OFF: `data_sources/cvm` moves WHOLESALE
(§4.3), so the engines' internal contracts move with it — this one is
now documented and test-pinned instead of tribal knowledge. The
generic rule for the standalone repo's own engines: a normalized JOIN
key needs its expression index, and the query engine's WHERE literal
and the catalog's index expression must stay the SAME STRING — the
test owns that invariant now.

### 12.4 What this round deliberately did NOT do (the §11.3 discipline held)

- No file moves, no renames, no new boundary inventory entries.
- No `extra.py` split (3,045 lines) — the phases own the service
  splits (§6); splitting a 3k-line service mid-round is exactly the
  churn the no-break contract forbids. Recorded here as the FIRST
  Phase-1 candidate with its measured size.
- No `webui/ports.py` repoint, no packaging trial — unchanged.


## 13 · The v2.2.2.2 spinoff-prep round (Phase 0.5 + Phase 1's seed + Phase 1.5's first installment)

The user's directive ("we can organize the files, functions to be more
effective" — still NOT cutting, still not breaking the agent repo)
gets its first PREP-phase round: Phase 0.5 (the closure audit),
Phase 1's packaging seed, and Phase 1.5's first JS installment all
ship EARLY, inside the moving surface, with `main` green throughout.
The round also carries the user's SHUL4 asks and the v2.2.2.1 review
fixes (§13.4). The rule from §11.3 holds: nothing moves, nothing
renames, nothing breaks.

### 13.1 Phase 0.5 — the closure audit (the measured freeze — the
instrument RETIRED)

[The instrument is retired as of the v2.2.2.4 round's user ask ("i
dont want those files if they are worthless, just part of tests"):
`scripts/spinoff_closure_audit.py`, the frozen manifest
(`docs/webui/spinoff-closure.json`, the versioned twins before it) and
the test gate that re-ran the walk on every suite pass were DELETED —
they were test-only artifacts the repo carried for the spin-off's own
re-verification. The historical walks' numbers stay recorded below for
the Phase-2 re-verification to re-measure against; the boundary tests
that survive (the inventory · the one-way seam · the dynamic-path rule)
read the source tree directly and never needed the manifest.]

The (retired) instrument walked the COMPLETE import closure of the
moving trees — `webui/` + `skills/` + `data_sources/` + the launcher
(`webui.py`, becomes `run.py` at the cut) + the §4.7 compat chain —
read-only, zero behavior change, and froze it into the manifest. THE
numbers (the .2.2.2.2 walk's own, kept for the record):

- **585 modules** walked, **1,798 internal edges** (inside the moving
  set — the standalone's own import graph).
- **95 agent-only edges over 23 distinct modules** (the compat
  question §4.7 must answer): the `core.config` + `core.config_backend.*`
  family (12 modules), `core.br_validator` (41 importers — the widest
  edge in the closure), `core.tracer` (8), `tools.report_ops.formats`
  (20), plus the audit's two NEW finds beyond §4.7's table — the root
  `registry.py` (2 importers) and the investsite fetcher's
  `tools.browser_ops.factory/loop/state` chain.
- **The third-party set** (top-level): dotenv, fastapi, httpx,
  markupsafe, openpyxl, pdfplumber, pydantic, pypdf, requests,
  starlette, uvicorn — eleven packages, and NOT ONE more
  (requirements-webui.txt's source of truth is THIS set, measured —
  not §6's older hand-waved list).
- **60 dynamic string imports flagged, not trusted** — the
  `sync_engine` / `query_engine` / `status_reporter` string-constant
  imports the static walk can still miss: flagged in the manifest, so
  the cut's Phase-2 checklist re-verifies them by import, not by AST.
- **0 parse errors.**

The gate: `tests/webui/test_boundary.py::TestTheV2222ClosureAudit`
re-runs the walk on every suite pass and pins the frozen summary —
modules, the exact agent-only edge set, the third-party set. The
numbers change → the surface moved → DECIDE, then re-freeze (this doc
and the manifest move together, same as §4's inventory discipline:
the manifest is the gate, the script only prints).

### 13.2 Phase 1's seed (shipped early, INERT by design)

- **`webui/pyproject.toml`** — the standalone packaging seed: pins the
  name (`agent-webui`), the entry (`run.py` at the cut), the Python
  floor (3.10 — the codebase's PEP 604 unions), the dependency subset
  == requirements-webui.txt, the `test` extra (pytest, pytest-mock,
  pytest-timeout), and `include-package-data` for templates/static —
  everything the app serves at runtime ships IN the artifact. The
  agent repo does NOT build or install from it (no tooling changed);
  it exists so the packaging contract is DESIGNED, reviewed, and
  pinned BEFORE the cut, not discovered during it. At Phase 3 it moves
  to the standalone repo root and gains the wheel build + CI.
- **`requirements-webui.txt`** — the MEASURED subset, every line maps
  to a manifest import. The DELIBERATE OMISSIONS (the plan's §6 list,
  corrected by the audit): the agent's LLM/MCP stack (langgraph,
  langchain-core, chromadb, tiktoken, mcp, fastmcp) — the WebUI talks
  to engines directly; pandas/numpy — the MEASURED moving trees import
  NEITHER (they ride the agent's sandbox allow-list, not webui code);
  the scraping/workflow stack (beautifulsoup4, pyyaml, playwright).
- **`webui.py --standalone`** — the smoke mode, Phase 1's
  bootstrap-trial proof shipped early: `WEBUI_STANDALONE=1` (the env
  channel, same pattern as `--no-sync` — factory mode + `--reload`
  run in a child process) makes `webui/app.py` skip the agent gateway
  mount — the §4.1 cut line, dropped exactly as the spin-off drops it,
  with loopback + no-sync defaults. Every `--standalone` boot in the
  agent repo is now a standing proof that the cut line is clean: no
  other code path depends on the gateway being present. The default
  mount is untouched.

### 13.3 Phase 1.5's first installment — THE APP.JS SPLIT

The one 31k-line `webui/static/js/app.js` is NINE ordered plain
`<script>` tags now (`webui/static/js/modules/00-bootstrap.js` …
`80-settings-boot.js` — bootstrap 734 · flight-charts 3,291 ·
company-charts 6,690 · ticker-tools 3,877 · sim-widgets 1,534 ·
grid-system 2,459 · alerts-global 283 · carteira-page 9,480 ·
settings-boot 2,793). NO bundler, no SPA, no import/export — the
standing constraint: plain ordered scripts share the global lexical
scope exactly as the single file did. [v2.2.2.5] THE HONEST WORDING
(the reviews proved the old "IS the old app.js byte-for-byte" claim
false — the split commit shipped the v2.2.2.2 Insiders feature in the
same breath, so the concatenation differs from the pre-split file by
exactly those documented feature hunks): the concatenation PRESERVES
the pre-split app.js byte-for-byte APART FROM the [v2.2.2.2] Insiders
feature hunks, and the split loses no global (verified by execution at
split time: 593 shared names, 0 lost — pinned since v2.2.2.5 by
js_bundle.py's no-duplicate-top-level-name guard).

The tests read the bundle the same way the browser loads it:
`tests/webui/js_bundle.py` derives the module list from base.html's
OWN script tags, in order — the old direct `app.js` reads were a
second copy of the truth the split would have silently broken.
Cache-bump v=186→187; preflight's vendor-asset gate now fails on any
missing module (a broken install means a blank page). The two
remaining giants are the NEXT installments: `20-company-charts.js`
(6,690) and `70-carteira-page.js` (9,480 — `initCarteiraPage` the
single biggest construct in the codebase).

Why the split matters to the SPIN-OFF: the standalone's JS must be
reviewable in modules before Phase 3's copy — one 31k-line file is
unreviewable; nine ordered files with names are a map.

### 13.4 The round's riders (the user asks + the v2.2.2.1 reviews)

- **SHUL4 — Clusters de venda**: the insiders page's compra clusters
  gain their venda twin, side-by-side, the hide-when-empty rule
  shared (`_side_clusters` — one builder, both sides, the window is
  the clusters' own).
- **SHUL4 — the Painel widget renamed** 🏢 **Registro de cluster
  (insiders)**: compra ∥ venda both sides, chronological, ticker
  theme, linked to the insiders page.
- **SHUL4 — 💼 Carteira's 🕵️ Insiders tab**: the portfolio-scoped
  cluster read (`portfolio_clusters` — the weekly clusters for the
  companies the carteira holds, "besides clusters for now lets do
  just clusters").
- **openai MEDIUM — the VLMO `_IDX_TRIED` latch**: the flag latched
  BEFORE the attempt, so a transient SQLITE_BUSY (a concurrent sync
  holding the write lock on the first read) suppressed the index
  build for the whole process life. Now a state machine: 0 = not
  attempted (retries the next read — no sleep, the natural backoff is
  the arrival of the next request), 1 = ENSURED (latched only AFTER
  both CREATE INDEX statements AND the commit), 2 = gave up (after 3
  attempts — read-only filesystem or a broken db stops paying the
  write attempt; the next PROCESS tries again).
- **openai LOWs**: the contract's `nums` list validates its ELEMENTS
  now (an object element used to sail through and render
  "[object Object]"); the identity card's empty-name case (an empty
  legal name with a trade name rendered a line beginning with the
  bare "·" separator — the trade name is the fallback now).
- **ROADMAP.md**: the review-round registers reorganized into
  per-version headers (the section is a readable index again).

### 13.5 What this round deliberately did NOT do (the §11.3 discipline held)

- No file moves, no renames, no new boundary-inventory entries — the
  audit script + the modules/ split are ADDITIONS inside the moving
  surface, not moves of it.
- No wheel build, no CI, no `ports.py` repoint — the pyproject seed
  is inert by design (§13.2).
- The remaining giant JS splits (20-company-charts, 70-carteira-page)
  stay for the next installments — mid-round churn is exactly what
  the no-break contract forbids.
- The §4.7 compat packages are DECIDED in §13.1's numbers but not
  WRITTEN yet — that's Phase 1 proper (the packages land with the
  cut, not before it).

### 13.6 The external consultation (the user's ask — recorded, adjudicated)

The user asked for a second opinion on the spinoff-prep approach from
another LLM (consulted with the frozen facts, not the repo). Its
verdict on the core: the "prep early inside the moving surface,
inert by design, gate-tested" principle is sound; the measured gates
(not hand-waved) are the strong part; the byte-for-byte JS split is
"good stepping stone, NOT a dead end" (compatible with a later ES
module migration precisely because equivalence is test-guaranteed).
Its cut-PR answer doubles as the Phase 3 acceptance gate, by value:
**the standalone's OWN closure walk must reproduce the frozen
manifest** — the 95 agent-only edges gone, the 11-package third-party
set exact, zero new dependencies, the 60 dynamic imports resolved.

Adjudication of its suggestions (§10's rule — recorded, not litigated):

- **ACCEPTED (future checklist, not this round's code)**: version
  PINNING for the extracted subset (requirements-webui.txt rides
  unpinned with the agent today — at the cut, pin what the wheel
  build tests against); the audit should carry the environment/
  config surface (env vars + config files the WebUI reads that the
  agent does not — Phase 0.5's next regeneration); the standalone
  needs a functional-equivalence run against the same test data as
  the agent repo (the gates pin the GRAPH, not the behavior — the
  suite itself is the equivalence instrument, so the standalone's CI
  runs it).
- **REJECTED (conflicts with the no-break discipline)**: the early
  port of `core.br_validator` (its 41 importers make it the widest
  compat edge, but an early port means a duplicate or a move —
  exactly what §11.3 forbids; the compat package lands with the cut,
  and the 41 importers' calls are already pinned by tests either
  way). Same for the abstract `DataStore` interface NOW: §9b's plan
  already keeps the per-family .db files behind the query engines'
  own boundaries — a new abstraction layer pre-cut is churn without
  a gate; the interface, if needed, is born in the standalone.
- **ALREADY OWNED**: the dynamic imports' handling (§13.1: flagged
  in the manifest for Phase 2's by-import re-verification — the
  consult's ask is the manifest's existing field); build-time tools
  (the moving trees carry their own assets — there IS no asset
  pipeline; preflight's vendor gate is the build check).


## 14 · The v2.2.2.3 round (the closure COMPLETED + the honest cluster contract)

§13's instrument passed its first review — openai's F1+F2 found the
walk incomplete, and the fix is the round's core:

**The recursive closure (F1).** The v2.2.2.2 audit enumerated the
moving trees ONCE and recorded their imports; it never FOLLOWED them.
The v2.2.2.3 walk resolves relative imports against the importing
module's package, enqueues `from X import y`'s submodule when y
resolves, and walks EVERY discovered agent-root module's own imports
(the visited set keeps it finite). The frozen manifest re-froze:

- 864 closure modules (580 moving · **284 agent-root, transitive** —
  the honest size of the compat chain's own continent: core.config's
  config_backend.* tree, the gateway backend, kgraph, llm_backend,
  memory_backend — §4.7's DECISION now sees what a shimmed core.config
  actually drags in);
- §4.7's DIRECT table (moving→agent) at 90 edges / **20 distinct
  modules** — the better ImportFrom handling surfaced the gateway
  routes' SEVEN SUBMODULES and tools.report_ops.html, which the old
  one-level walk collapsed into their parents (the "95 edges / 23
  modules" of v2.2.2.2 mixed direct edges with the compat chain's
  own imports — the new gate separates the views);
- the compat chain's OWN deps surface explicitly: 13 agent-root
  modules + dotenv + pydantic (the third-party set that
  requirements-webui.txt actually serves — the SPINOFF RUNTIME view
  = moving ∪ compat);
- seven BOM'd agent-root files parse (utf-8-sig — the files Python
  itself imports; the old walk simply never reached them).

**The dynamic-import call sites (F2).** Detection moved from
prefix-string flagging to the CALL SITE: `__import__` and
`importlib.import_module` (plus every alias/assignment form) are
recognized; a LITERAL argument resolves as a real edge, a COMPUTED
argument lands in `computed_dynamic_imports` — **21 sites, all the
data_sources/skills plugin loaders** — and is never trusted safe. The
prefix-string scan survives as ADVISORY only (flagged, not counted,
not closure). The gate pins the count: a new loader joins the list
loudly.

**The honest cluster contract (F4/F5).** The three insider cluster
surfaces (company twins · carteira 🕵️ · Painel 🏢) answer the same
status contract now: not_synced owns the sync hint (never a false
"Nenhum cluster" over a missing db — the carteira renderer's
empty-state early-return reordered so the disclosures render FIRST),
not_found is the engine's own honest no-data, every other status
joins the failed list. The company twins' window reads the Brasília
clock (F5). All three surfaces read NEWEST-FIRST (the user's ask),
and the Painel card's rows ride FIVE columns (Ticker · Lado ·
Registros · Semana · Volume — renamed from "Volume Total" at the
v2.2.2.4 round's user ask) with a header row.

**The audit as the spin-off's standing gate — RETIRED with the
instrument.** The v2.2.2.4 round's user ask retired the whole
instrument (script + manifest + the suite's re-run gate): the numbers
above stay the record. Phase 2's re-verification re-walks the closure
THEN, from the repo itself — the standing per-suite gate is gone with
it. The §10 consult's accepted future checklist stands (version
pinning at the wheel build; the environment/config surface; the
functional-equivalence run).

## 15 · The v2.2.2.4 round (the date-semantics model + the alignment/user-UI wave + the audit RETIRED)

The review of the .2.2.2.3 found the proventos DATE model wearing its
com as its ex on the painel cards — and the round then carried the
user's own UI wave (the alignment · the colors · the chart · the
alerts' interaction · the digest's additions) plus the audit
retirement:

**The closure audit RETIRED (the user's ask).** The .2.2.2.3 gate had
pinned the module counts AND (the .2.2.2.4 review's F3) the edge
quartet (1824 → 1825 internal edges — the ONE new edge the round's own
resolver import, home.py → the dividends engine; agent-only 90,
modules 864) on the ONE unversioned manifest. The user's verdict on
the whole apparatus ("i dont want those files if they are worthless,
just part of tests"): the script, the manifest and the per-suite gate
are DELETED — test-only artifacts. The surviving boundary tests (the
inventory · the one-way seam · the dynamic-path rule) read the source
tree directly.

**[v2.2.2.5] The retirement's two residues, closed by the reviews:**
(1) the unversioned `docs/webui/spinoff-closure.json` had ridden BACK
into the commit the retirement claimed to delete (the classic
self-regenerating-fixture footgun — `git add -A` picking up the
manifest the last test pass re-froze); the v2.2.2.5 round REMOVES it
for good, and §13.1/§14 remain the recorded truth; (2) Phase 2's
"re-walks the closure" needs an instrument — the walker lives in the
git history and Phase 2 restores it from there:
`git show 619d6d9:scripts/spinoff_closure_audit.py` (tag the last
commit that carried it — `git tag spinoff-audit-tools` — so the recipe
is one command, not an archaeology dig). The third-party count's own
wording is corrected too: the frozen set reads **12** top-level
packages, not 11 — the direct-import walk recorded `fastapi.templating`
and missed the `jinja2` behind it (requirements-webui.txt was always
right; the CLAIM was one short).

**The proventos date semantics (F1/F2 — the review's P1).** The
canonical model (§ the dividends engine's docstring) separates DATA COM
(the entitlement anchor — B3 `last_date_prior` · the DDM agenda's
`record_date`), DATA EX (the next B3 session after the com —
calendar-resolved) and PAGAMENTO. The painel cards read the model's
`ex_date` ALIAS — which is the com — into the .2.2.2.3 "Data ex"
column: the column labeled data-ex showed the data-com, and the 📅
"por data ex" ordering sorted by the com. The cards read `data_ex`
(the true ex-date) now — B3 rows resolve through the engine's ONE
`_resolve_data_ex` (the same root-keyed, 60s-cached resolver the
canonical model rides; the new home.py import is the round's +1 edge),
DDM rows read the agenda's own `ex_date`, unresolved reads "—". The
DDM `record_date`-as-ex SUBSTITUTE died on every path (the cards'
inline agenda twins + the engine's `_merge_ddm`): record_date is the
com anchor (the "com dd/mm" read + the future window), never a
data-ex — an agenda row without `ex_date` reads an honest None
(`"—"`), and the dedupe's 5-day window rides the com anchors on both
sides.

**The remaining honest-contract gap (F4).** The company page's cluster
twins are the LAST cluster surface: the windowed 400-row read is the
only feed they may count from (the v2.1.13.1 cap rule). The old
`or movements` fallback rebuilt them from the capped 20-row preview
whenever the windowed read answered anything but ok — the exact
understated-counts bug that round killed, reborn on the error path.
A failed/errored windowed read answers [] and the sections hide (the
hide rule: no info → no section — never a false cluster, never an
understated one).

**The tie-breaker sort (F5).** `sort(key=..., reverse=True)` flips the
WHOLE tuple — the same-week cluster rows read Z→A. The two-pass stable
sort owns the ordering contract now (tie-breakers asc, the week desc
riding on top) on both surfaces (the carteira tab · the Painel 🏢 card).

**The VLMO ladder's exponent (F6).** `60s·2ⁿ` with the attempts
counter unbounded overflows the float conversion at n ≈ 1025 (a busy
db held across a retry per cooldown for ~42 days) — the OverflowError
escaped the "never raises" contract into the read path. The exponent is
clamped at 7 (any rung ≥ 2⁷ already sits on the 1h ceiling — the clamp
changes no reachable delay).

**The UI round.** The 🏢/📅/💰 cards' column HEADERS wear the rows' own
tracks (one modifier class per shape, picked by the renderer from the
rows it labels — the old generic template matched neither shape and
the labels drifted off the cells); the carteira 🕵️ table rides ONE
column vocabulary with the 🏢 card (Ticker · Lado · Registros · Semana
· Volume); the proventos-mix 🍩 pair rides ONE doughnut builder + ONE
color vocabulary (the palette was born twice in the same file); the
fired ⚠️ alert rows click into the ticker's OWN company page.

## 16 · The v2.2.2.6 round (the fit/centering + the Brasília bound + the BraFin target)

**THE TARGET HAS A NAME (the user's heads-up).** The spin-off's
destination is **https://github.com/brunogcar/BraFin**, placed at
`D:\github\brafin` on the user's machine — Phase 1 starts the round
after this one, with further instructions to come. Everything below
this line was cut-aware by construction; from the next round on it is
BraFin-aware by name.

**The week vocabulary, ONE home (the cross-surface smell the review
named, fixed at the field level).** The painel 🏢 card's payload
shipped `week_br` holding the COMPACT dd/mm/aa while the carteira 🕵️
table's payload shipped `week_br` holding the FULL dd/mm/aaaa plus a
`week_c` twin — one field name, two meanings, the exact class of
drift a cut multiplies. Both surfaces speak the ONE vocabulary now:
`week_c` is the compact display read everywhere, `week_br` is the
full tooltip date everywhere, and the renderer reads
`week_c || week_br || '—'` (the old payloads still answer). The
Phase-2 walker's checklist gains the rule: a field name means ONE
thing on every surface it rides.

**The view-loader family travels WITH its view (the boot bug the
round found under the alignment ask).** `renderAccountPage()` listed
every deep-linked view's lazy loader — except insiders, the v2.2.2.2
view that never joined the list: a direct `/carteira/conta/{id}/
insiders` landing rendered an EMPTY pane until the user clicked the
pill by hand (live-verified: zero insiders API calls on the deep
link). The Phase-2 lesson is structural: when a view joins the
carteira, its loader joins BOTH paths (`switchView` AND the boot
render) — a moving tree that only wires one path ships a dead view.

**The two reviews' real findings, adjudicated in the code (the round
carried them all):** the VLMO future bound is the BRASÍLIA calendar
day now (`date('now','-3 hours')` — no DST since 2019 — fixing BOTH
directions the reviews found: the 00h00–02h59 BRT exclusion of
legitimate today rows AND the 21h00–23h59 admission of next-day rows,
with the anti-join riding the same date universe so a future-dated
superseding version suppresses nothing); the digest's partial-only
cluster group rides whenever clusters exist OR the walk missed
anything (a fully-unavailable walk discloses, never silently skips);
the DDM merge's com bridge never collapses two DISTINCT same-com
declarations (differing ex or differing pay survives — B3-vs-DDM keeps
its v2.2.2.5 convention bridge); the compact pill rides every alert
row (a 6-char ticker never clips its 52px track); the "Data pag."
tail owns a 44px minimum + the header labels carry their own titles;
js_bundle pins the 543-name count and recognizes `async function`.

**The BraFin CI acceptance criteria (recorded now, landed in the
first BraFin round).** The fresh-clone test contract: (1) the three
environment-dependent failures (valuation `price_source` · extra
`not_synced` · `data_ex`-resolve — all failing on missing local DBs,
pre-existing since v2.2.2.3) become explicit `skipif`s, so a clean
clone runs GREEN; (2) the VLMO fixed-date fixtures (2026-06…10,
green only on a clock past 2026-10 — this sandbox's convention,
documented in the test module's docstring) regenerate relative to
the clock. Both are Phase-2 cut steps; neither belongs in a fix round
that must stay diff-minimal.

**The local tree's parity deletions (not in the zip).** The working
tree still carried `docs/webui/spinoff-closure.json` and
`scripts/spinoff_closure_audit.py` — both long-gone from the user's
HEAD (the v2.2.2.4 retirement + the v2.2.2.5 orphan removal): the
zip mechanism can only ADD files, so their deletions never propagated
back to the working copy. Both are removed locally this round so the
next diff starts from the user's true HEAD.
