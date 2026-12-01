# webui — the Brazilian Financial Data WebUI

Server-rendered (Jinja2 + HTMX + Alpine.js + Chart.js) local web UI over
the agent's market databases — companies, portfolio, market pages.
The full HTTP/endpoint reference lives in [docs/webui/API.md](../docs/webui/API.md);
the design rationale in [docs/webui/ARCHITECTURE.md](../docs/webui/ARCHITECTURE.md);
the editing rules in [docs/webui/INSTRUCTIONS.md](../docs/webui/INSTRUCTIONS.md);
and the plan to extract this package into its own repository in
[docs/webui/SPINOFF.md](../docs/webui/SPINOFF.md). This file is the
package's own map — it travels WITH the code at the spin-off.

## The layers (one direction: routes → services → engines)

```
webui.py (repo root)      the launcher: sys.path, WAL setup, uvicorn
webui/app.py              the FastAPI factory + middleware + routers
webui/routes/             thin HTTP handlers (pages, api, portfolio,
                          sync, system, preflight) — no data logic
webui/adapters/
    contract.py           THE payload builders (kpi, chart_section,
                          table_section, ratio_grid, heatmap, …) + the
                          flat-payload validator every section passes
    registry.py           key → service-method dispatch (v1.7): ONE
                          generic endpoint serves every subtab
webui/services/           the data layer — one module per family,
                          importing the query/calculation engines
webui/ports.py            [v1.28.11] THE seam: the only module that
                          imports core.*/tools.* — at the spin-off cut
                          its import lines repoint and nothing else
                          changes (see SPINOFF.md)
webui/services/_fmt.py    [v1.28.11] ONE home for the shared PT-BR cell
                          formatters (fmt_date, br_month, pct, brl2,
                          brl4) — the dedup twin of ports.py: no
                          service re-forks them
webui/validators.py       ticker grammar (letters + stem digits + BDR
                          endings)
webui/i18n.py + locales/  JSON i18n (pt-BR default, en-US)
webui/theme.py + themes/  JSON themes over CSS variables (3 layers)
webui/templating.py       Jinja2 env (the t() i18n function, the
                          theme tokens)
webui/templates/          base + pages/ + partials/ (server-rendered)
webui/static/             app.css · app.js (the ONE client file) ·
                          vendored JS (no CDN, ever)
```

## The service families (one module per Mercado/Carteira page family)

| module | page family | data layer |
|---|---|---|
| `home.py` | Painel (the ranking-card catalog) | cotahist + ddm series |
| `company.py` | Empresa (identity card) | cvm._db + skills' header |
| `financials.py` `valuation.py` `historical.py` `comparison.py` `screener.py` | the fundamentalist family | skills.cvm.* engines + cvm._db |
| `proventos.py` `dividendos.py` | proventos (company + Mercado) | b3/ddm dividends + cvm earnings |
| `acoes.py` `indexes.py` `fluxo.py` `focus.py` `inflation.py` `juros.py` `poupanca.py` `macro.py` | Mercado pages | one ddm/bcb/b3 engine each |
| `insiders.py` `shareholders.py` `governance.py` `ipe.py` | corporate structure | cvm vlmo/fre/cgvn/ipe |
| `options.py` `price.py` `backtest.py` | derivatives + price + backtest | b3 cotahist/api/derivatives |
| `portfolio.py` (+ `_perf`, `_provents`, `_views`) | Carteira | portfolio json + engines |
| `sync.py` `preflight.py` `settings.py` `syslog.py` `nota_import.py` `ir_helper.py` | the system family | skills._base sync guard + settings store |

## The contracts that hold it together

- **The flat payload** — every service method returns
  `{"status": "ok", "kpis"?, "sections"}` (or `{"_error": …}`), built
  ONLY with `adapters/contract.py` helpers; the dispatcher validates.
- **Pre-formatted PT-BR strings** — every number the user reads is
  formatted server-side (`_fmt.py` + the skills' helpers); the client
  only colorizes. Chart labels are the deliberate exception (ISO dates,
  formatted client-side).
- **The generic endpoint** — `GET /api/webui/{page}/sections/{key}` and
  `GET /api/webui/company/{ticker}/sections/{key}` serve every subtab
  through the registry; no per-subtab routes.
- **The URL contract** (v2.0.1) — every tab, subtab and family is a real
  URL, and every slug catalog lives in `webui/nav.py` (the ONE home):
  `/webui/company/{ticker}[/{tab}[/{sub}]]` (visao-geral · preco ·
  financeiro · valuation · historico · proventos · opcoes · acionistas ·
  insiders · governanca · informacoes-periodicas, each with its subtab
  slugs — e.g. `/webui/company/PETR4/valuation/fundamentos`),
  `/webui/mercado[/{family}[/{sub}]]` (focus · fluxo · indices ·
  inflacao · juros · poupanca · acoes · proventos),
  `/webui/macro[/{sub}]`, `/webui/tools[/{tool}]` and the carteira
  levels (`/webui/carteira[/usuario/{id}|/conta/{id}]`). Slugs are
  label-folded ASCII (no ç/é); the pre-2.0.1 ids (financials, options,
  ipe, …) are aliases the page routes 302 to the canonical slug; unknown
  slugs land on the page root. The tabs/subtabs themselves are HTMX
  links (plain href + `hx-get` + `hx-push-url` — the v2.0 shell pattern
  one level down), so the URLs work for bookmarks, middle/ctrl-click
  AND the no-reload navigation.
- **The boundary** (v1.28.11 + v1.28.12) — `tests/webui/test_boundary.py`
  pins the external surface (core/data_sources/skills/tools imports, the
  DYNAMIC `importlib` string paths included) to the SPINOFF.md inventory,
  enforces the ports.py seam, the `_fmt.py` one-home rule, and the
  INVERSE rule (nothing in the four trees imports `webui.*`). The
  inventories are hand-maintained (the one-shot generator retired in
  v1.28.13 — `git show 4bc430e:scripts/regen_boundary_inventory.py`
  brings the walk back).
- **The data root** (v1.28.12 + v1.28.14) — ONE chain, one home
  (`data_sources/_base/catalog.resolve_data_root()`): `WEBUI_DATA_ROOT`
  env var beats everything; `core.config`'s `MEMORY_ROOT` next; the cwd
  fallback warns on stderr + shows as ⚠ on the preflight panel. Every
  consumer rides it — the domain DB dirs, the two JSON stores
  (`webui_settings.json` / `webui_portfolio.json` via `data_file()`) and
  the launcher's WAL pass (the wave-2 reviews proved the private copies
  forked). Silent DB forks are the #1 spin-off risk — SPINOFF.md §9.
- **The DB source** (v1.28.14) — `WEBUI_DB_SOURCE` (`file`, the default
  | `external`) + `WEBUI_DB_URL`: the file-today/external-later contract
  (SPINOFF.md §9b) — validated fail-loud (`catalog.db_source()`), shown
  on the preflight panel, URL credentials never echoed; `external`
  (PostgreSQL, the decided engine) is the future migration phase and the
  launcher refuses to start on it until then.
- **The adapters manifest** (v1.28.12) — `GET /api/webui/adapters`
  serves the registry's own key/family/label/generic snapshot: the
  server's contract is self-describing, consumers validate their keys
  against the live server.

## Running

```bash
python webui.py            # http://127.0.0.1:8000/webui  (loopback-only
                           # by default; WEBUI_ALLOW_LAN=1 to bind out)
```

`--no-sync` skips the startup freshness check; `--reload` for dev.
Never `uvicorn webui.app:create_app` directly — the launcher sets up
sys.path, the DB-source gate (`WEBUI_DB_SOURCE`/`WEBUI_DB_URL`, v1.28.14)
and WAL first.
