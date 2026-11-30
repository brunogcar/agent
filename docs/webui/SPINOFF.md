<- Back to [WebUI Overview](../WEBUI.md) · See also [ARCHITECTURE.md](ARCHITECTURE.md) · [INSTRUCTIONS.md](INSTRUCTIONS.md)

# 🔀 The WebUI Spin-Off Plan

> How `webui/` becomes its own repository. The plan, the inventory of
> everything it consumes from the agent world, the port lists, the
> phases. Status: **Phase 0 done (v1.28.11)** — the seam, the one-home
> formatters, the enforced boundary. The WebUI keeps running inside the
> agent repo until the cut; every phase leaves `main` green.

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
   (Holds today; the boundary test keeps it true.)
2. **The moving surface stays KNOWN** — every import of the four
   external trees from inside `webui/` is pinned in the inventory
   (section 4) and enforced by `tests/webui/test_boundary.py`. New
   coupling is a conscious decision: document it here, add it to the
   test's `INVENTORY`, or (for `core.*`/`tools.*`) route it through
   `webui/ports.py`.
3. **The seam, not the rewrite** — `core.*`/`tools.*` imports flow
   through the ONE seam module `webui/ports.py`. At the cut, its import
   lines repoint to the ported copies and no service file changes.
   `data_sources.*`/`skills.*` are imported directly (they move
   wholesale — renaming ~50 import sites would be churn without value).
4. **The data moves with the code** — `memory_db/` (the SQLite DBs) is
   the WebUI's real state. The standalone repo points at the same data
   root via config; the DBs are never forked.
5. **Every phase ships** — each phase below is independently
   committable, testable, and leaves the suite green on both sides.

## 3 · What already holds the line (Phase 0, v1.28.11)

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
  drops at the spin-off.
- **`tests/webui/test_boundary.py`** — THE inventory guard (93 tests):
  every external import ∈ the frozen inventory below; `core.*`/`tools.*`
  only via the seam; no re-forked cell formatters. Failing messages tell
  the next editor exactly which file to update (this document + the
  test's `INVENTORY`).
- **`webui/README.md`** — the package's own map (layers, service
  families, contracts) written to travel with the code.

## 4 · The inventory (the frozen moving surface)

Consumer counts per module; the authoritative mirror is
`INVENTORY` in `tests/webui/test_boundary.py` (regeneration snippet in
that file's docstring). Grouped by what happens at the cut.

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
| `skills/_colors` | `dpa`, `divyield`, `payout`, `profitability`, `price`, `proventos`, `vocab`, `eventos` | the color-scheme registry (ONE home per scheme — no new colors ever) |
| `skills/_freshness` | freshness formatting | sync freshness |
| `skills/cvm/*` | calculations registry + engines (price, shares, dre.earnings, altman_z, dupont, wacc), financials modes + fetchers + report analysis, historical, comparison, valuation reports, dividends modes, shareholders, `_shared_report` (company_header, tooltips), backtest helpers | the whole fundamentalist family's numerics + section builders |
| `skills/ddm/*` | helpers for acoes, dividends, fluxo, focus, inflation, juros (+ `juros.history`), poupanca | DDM display helpers (no forked numerics) |
| `skills/b3/*` | `index.helpers`, `options.helpers` + `options.modes.dashboard`, `price.engines` | index/options/price engines |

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

- **Phase 0 — DONE (v1.28.11).** The seam (`ports.py`), the one-home
  formatters (`_fmt.py`, 14 files deduped), the enforced boundary
  (`test_boundary.py`), this plan + the inventory, `webui/README.md`,
  the in-code cut-line marker.
- **Phase 1 — sync engine audit.** The Sincronização page drives
  `data_sources` sync engines; audit each sync path for agent-only
  imports (trace/log helpers) and pure-function-ize what needs it. The
  inventory already proves the WebUI's direct surface is clean — this
  phase walks the engines' own internals.
- **Phase 2 — packaging trial.** `webui/pyproject.toml` + a
  `requirements-webui.txt` subset; CI runs `tests/webui` against the
  package standalone (PYTHONPATH-free import); the launcher gets a
  `--standalone` smoke mode (gateway mount skipped by flag, proving the
  cut line drops cleanly).
- **Phase 3 — the cut.** New repo from the layout in section 5;
  `ports.py` repoints; `app.py`'s gateway try-block drops; the DB root
  points at the existing `memory_db/`; `tests/webui` moves with it
  (boundary test keeps enforcing the now-internal rules); agent repo
  keeps everything else, including its own `core/`, `tools/`, `server.py`.
- **Phase 4 — post-cut governance.** Decide the upstream relationship
  for `data_sources`/`skills` (fork-and-own vs. shared subtree vs.
  private package), split the CHANGELOG streams, version the standalone
  (it starts where the WebUI left: v1.28.x lineage continues), and
  keep `test_boundary.py`'s inventory as the standalone's own import
  discipline.

## 7 · Risks & open questions

1. **`cfg` is agent-shaped today.** `core.config.Config` carries agent
   fields (paths, MCP, workflows). Port a slim config (memory_root +
   webui settings) in `_vendor/config.py` — do NOT port the agent
   config wholesale.
2. **`.env` keys.** The WebUI reads sync/schedule keys via `cfg`; the
   standalone `.env` documents only the WebUI subset.
3. **The sync engines' CLI surface.** Some engines have `python -m`
   entry points that may assume the agent repo layout (e.g.
   `core.db_wal` — currently referenced only in a preflight HINT
   string, not imported by webui). Phase 1 audit covers it.
4. **WAL setup.** The launcher (`webui.py`) runs the WAL setup; the
   ported `run.py` needs that same step (it's already in the WebUI's
   own launcher, not `core` — verify at Phase 2).
5. **Vendored JS + themes/locales** are already self-contained — no
   risk.
6. **Version lineage.** Keep the CHANGELOG contiguous across the cut
   (one line in the standalone's first release points back at the
   agent-repo history) so "what changed when" never forks silently.
7. **Where do `skills/_colors` schemes evolve?** If both repos need the
   schemes after the cut, the registry family (small, pure) is the
   likeliest candidate to become the FIRST shared package — decide at
   Phase 4, not now.

---

*Regenerate the inventory: see the docstring of
`tests/webui/test_boundary.py`. Any change to the moving surface must
update BOTH this document and that test — they mirror each other.*
