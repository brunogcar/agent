<- Back to [WebUI Overview](../WEBUI.md) · See also [ARCHITECTURE.md](ARCHITECTURE.md) · [INSTRUCTIONS.md](INSTRUCTIONS.md)

# 🔀 The WebUI Spin-Off Plan

> How `webui/` becomes its own repository. The plan, the inventory of
> everything it consumes from the agent world, the port lists, the
> phases. Status: **Phase 0 done (v1.28.11) + the review round
> (v1.28.12)** — the seam, the one-home formatters, the enforced
> boundary, the hardened guard (dynamic-import surface + the inverse
> rule), the security fixes the external reviews proved (the nota-import
> injection, the theme-cookie path), the hermetic test kit, and the
> data-root contract. The WebUI keeps running inside the agent repo
> until the cut; every phase leaves `main` green.
>
> v1.28.12 was driven by five external LLM reviews of the plan + the
> architecture (openai, mimo, deepseek, mistral, minimax + an independent
> verifier that EXECUTED the shipped code against the brief). Every
> accepted finding landed in this document or in code this round; the
> disagreements are recorded in §10 (so the next reviewer can re-litigate
> with the reasoning on the table).

---

## 1 · The goal

The WebUI grows into a standalone product (its own repo, its own
releases, usable without the agent/MCP machinery), while the agent repo
keeps `server.py` (the MCP stdio gateway) and its own tooling. The WebUI
already owns its whole UX; what it borrows from the agent world is
exactly: **data** (the query/calculation engines), **formatting/color
conventions**, and **three small utilities**. The spin-off is an
extraction of a known surface — not a rewrite.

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
4. **The data moves with the code** — `memory_db/` (the SQLite DBs) is
   the WebUI's real state. The standalone repo points at the same data
   root via config (`WEBUI_DATA_ROOT` — see §9); the DBs are never
   forked, and the data-root resolution chain is fail-loud (the cwd
   fallback warns on stderr + shows on the preflight panel since
   v1.28.12).
5. **Every phase ships** — each phase below is independently
   committable, testable, and leaves the suite green on both sides.

## 3 · What already holds the line (Phase 0 + the review round)

- **`webui/ports.py`** — the seam: `core.atomic_write`,
  `core.config.cfg`, `tools.report_ops.formats` (apply_fmt, fmt_brl,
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

### 4.1 core — PARTS move, through the seam

| module | consumer(s) | at the cut |
|---|---|---|
| `core.atomic_write` | `webui.ports` | port as `webui/_vendor/atomic_write.py` (or a tiny util) — 2 call sites, zero agent deps |
| `core.config` (`cfg`) | `webui.ports` | port the config class MINUS the agent fields (memory_root stays — the DB root; agent paths drop); `_vendor/config.py` |
| `core.gateway_backend.routes` | `webui.app` (the cut line) | DROPS — the standalone WebUI has no MCP gateway mount |

### 4.2 tools — the formatters move, through the seam

| module | consumer(s) | at the cut |
|---|---|---|
| `tools.report_ops.formats` (apply_fmt, fmt_brl, fmt_int, fmt_num, fmt_pct) | `webui.ports` (→ 13 services + `_fmt`) | port as `webui/_vendor/report_fmt.py` — pure functions, zero deps |

### 4.3 data_sources — moves WHOLESALE (the directories + their DBs)

Everything under `data_sources/` that the inventory names; the modules
below are the exact import surface (their internal deps come along).

| tree | modules consumed | by |
|---|---|---|
| `b3` | `api.query_engine`, `cotahist.query_engine`, `cotahist.derivatives_query`, `dividends.catalog`, `dividends.sync_engine`, `index.catalog`, `index.query_engine` | options, home, portfolio, proventos, screener, indexes |
| `bcb` | `focus.query_engine`, `sgs.query_engine` | focus, macro, portfolio_perf |
| `cvm` | `_bridge`, `_db`, `cgvn`, `fre.query_engine`, `ipe`, `vlmo.query_engine` (+ the itr/dfp engines behind `_db`/sync, which the WebUI's sync page drives) | proventos, company, comparison, screener, governance, shareholders, ipe, insiders |
| `ddm` | `acoes.catalog/query_engine`, `dividends.catalog/query_engine`, `fluxo.query_engine`, `focus.query_engine`, `inflation.query_engine`, `juros.query_engine`, `poupanca.query_engine` (+ `home`'s inflation/juros/poupanca reads) | app, acoes, dividendos, fluxo, focus, home, inflation, juros, poupanca, proventos |
| root | `data_sources._cache` (the webui payload cache facade) | comparison, financials, screener, valuation |

DBs under `memory_db/`: `cotahist/`, `ddm/*` (ações, dividends, fluxo,
focus, inflation, juros, poupanca), `bcb/sgs`, `cvm/*` (itr, dfp, fre,
ipe, vlmo, cgvn, dividends), `webui_settings.json`,
`webui_portfolio.json`. The standalone keeps the same `memory_db/`
root via the ported `cfg.memory_root`.

### 4.4 skills — moves WHOLESALE (the used subtrees)

The WebUI consumes skills in three roles — engines (the numerics),
colors (the schemes), and the shared report scaffolding:

| subtree | modules consumed | role |
|---|---|---|
| `skills/_base` (+ `.sync_guard`) | the sync guard, engine cache scope | the freshness/sync contract the Sincronização page rides |
| `skills/_colors` | `dpa`, `divyield`, `payout`, `profitability`, `price`, `proventos`, `vocab`, `eventos` (the whole subtree — proventos loads scheme modules dynamically via `f"skills._colors.{module}"`, pinned in `DYNAMIC_PREFIX_INVENTORY`) | the color-scheme registry (ONE home per scheme — no new colors ever) |
| `skills/_freshness` | freshness formatting | sync freshness |
| `skills/cvm/*` | calculations registry + engines (price, shares, dre.earnings, altman_z, dupont, wacc), financials modes + fetchers + report analysis, historical, comparison, valuation reports, dividends modes, shareholders, `_shared_report` (company_header, tooltips), backtest helpers | the whole fundamentalist family's numerics + section builders |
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
| `data_sources.b3.dividends.sync_engine` | `webui.services.sync` (also statically by proventos) | `importlib.import_module` string in `_BULK_SYNC` |
| `data_sources.cvm.bridge.sync_engine` | `webui.services.sync` | `importlib.import_module` string in `_BULK_SYNC` |
| `skills._colors.*` (any scheme module) | `webui.services.proventos` | f-string prefix load |

The boundary test scans every string constant + f-string static part
for root-prefixed module paths; a new dynamic edge fails the suite
until it lands here (and in `DYNAMIC_INVENTORY` /
`DYNAMIC_PREFIX_INVENTORY`).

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
  memory_db/                     (same root, same DBs — not forked)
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

- **Phase 0 — DONE (v1.28.11 + v1.28.12).** The seam (`ports.py`), the
  one-home formatters (`_fmt.py`, 14 files deduped), the enforced
  boundary (`test_boundary.py` — now 97 tests with the dynamic
  surface + the inverse rule), this plan + the inventory,
  `webui/README.md`, the in-code cut-line marker, the security +
  hermeticity round (the XSS sink closed at the source AND the sink,
  the theme-cookie whitelist, the hermetic test kit, the preflight
  drift guard, the data-root contract).
- **Phase 1 — the standalone bootstrap trial (in the agent repo).**
  `webui/pyproject.toml` + a `requirements-webui.txt` subset
  (fastapi, uvicorn, jinja2, requests, httpx, pandas, numpy,
  python-dotenv, pdfplumber/pypdf, beautifulsoup4, pyyaml — NO
  langgraph/chromadb/playwright/tiktoken); the launcher gets a
  `--standalone` smoke mode (gateway mount skipped by flag, proving
  the cut line drops cleanly); CI (GitHub Actions, py3.11, the
  `tests/webui` subset against a clean venv — the clean-venv run IS
  the proof the dependency set shrank). Also: `_vendor/config.py`
  lands here (slim memory_root + webui settings, no agent fields, no
  PLANNER_MODEL) — the conftest shim of v1.28.12 retires with it.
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
  that are gone); the DB root points at the existing `memory_db/`
  via `WEBUI_DATA_ROOT` (§9's handoff runbook); `tests/webui` moves
  with it (the boundary test keeps enforcing the now-internal rules:
  the INVENTORY rows for wholesale trees become no-ops that still
  guard the internal layering); agent repo keeps everything else,
  including its own `core/`, `tools/`, `server.py`.
- **Phase 4 — post-cut governance.** Decide the upstream relationship
  for `data_sources`/`skills` (fork-and-own vs. shared subtree vs.
  private package), split the CHANGELOG streams, version the
  standalone (it starts where the WebUI left: v1.28.x lineage
  continues), keep `test_boundary.py`'s inventory as the standalone's
  own import discipline, decide the shared-leaf formatter question
  (§4.5), and ship the API + MCP surface (§8).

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
   entry points that may assume the agent repo layout (e.g.
   `core.db_wal` — referenced only in a preflight HINT string today,
   not imported by webui). Phase 2 audit covers it.
4. **WAL setup.** The launcher (`webui.py`) runs the WAL setup; the
   ported `run.py` needs that same step (it's already in the WebUI's
   own launcher, not `core` — verify at Phase 1).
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

## 9 · The DB handoff runbook (the cut's operational step)

`memory_db/` is gitignored state — the PRODUCT, not a cache. The cut
does not copy it; it MOVES it (one writer, ever). The runbook:

1. **Freeze writes** — stop the WebUI, the sync scheduler, every
   background job touching the DBs.
2. **Checkpoint WAL** — `PRAGMA wal_checkpoint(TRUNCATE)` on every DB
   (a WAL-mode DB can hold committed transactions in its `-wal` file;
   copying only the `.db` loses them).
3. **Checksum** — record size + row counts per DB (the preflight
   panel IS this report — run it before and after).
4. **RENAME, don't copy** — the old tree must never be writable again
   (two writers = forked DBs; the rename makes the old path dead).
5. **Validate** — re-run the preflight panel against the new root
   (`WEBUI_DATA_ROOT` set): every DB present, every expected table
   present, `user_version` known, row counts match the freeze report.
6. **Switch** — the standalone's config points at the moved root; the
   old app can no longer reach it.

The preflight panel (root source + DB inventory + drift guard) is the
runbook's instrument panel — that is why the v1.28.12 round hardened
it.

## 10 · The review disagreements (recorded, not litigated)

The v1.28.12 reviews' findings that were deliberately NOT taken:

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

---

*The inventories are hand-maintained (v1.28.13 retired the one-shot
generator — `git show 4bc430e:scripts/regen_boundary_inventory.py`
brings the walk back; the paste is the human act, the frozen blocks
are the gate). Any change to the moving surface must update BOTH this
document and `tests/webui/test_boundary.py` — they mirror each other.*
