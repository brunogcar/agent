<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only**. Everything shipped lives in the
> [CHANGELOG](CHANGELOG.md); the architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md). This file never carries release
> notes — one entry per idea, in English.
>
> **How to read every item** — each one answers three questions:
>   - **Where** — the exact page → view → section it lands (and what
>     it modifies);
>   - **What changes** — what gets built (backend + frontend, one line);
>   - **Result** — what you will see/do when it ships.
>
> **[v2.1.15.6] THE CATEGORIES** (the user's ask: "re add them i might
> want to implement some of them in the future, but categorize them
> better to make it easier to identify and select") — every item now
> carries a category tag, and the restored backlog below is grouped by
> them:
>   - `[renda]` — income reads (proventos, yield, goals);
>   - `[performance]` — returns, benchmarks, attribution, curves;
>   - `[caixa]` — cash, movements, transfers, projections;
>   - `[painel]` — Painel widgets, cards, alerts;
>   - `[mercado]` — market/company research surfaces;
>   - `[ux]` — navigation, polish, accessibility, theming;
>   - `[export]` — files out (.xlsx, CSV, IRPF, .ics);
>   - `[dados]` — data quality, sync, provenance.
>
> **[v2.2.0.1] THE RESTORE** — the v2.2.0 round wrongly cut this file
> from 210 lines to 79 (a reorganization nobody asked for). This file
> is back to the user's own curated set (the v2.1.15.9-era list, kept
> whole), PLUS the registrations the later rounds added (the Diário
> dividend credit, the user-level Caixa lane count, the two honest
> data-blocked governance items), MINUS only what actually shipped
> (the recurrence atomicity audit — v2.2.0; the passive-income goal —
> v2.2.0.1). The user's edit is the source of truth here, not a
> reorganization.

## 🖥️ Painel (dashboard widgets)

- [ ] **Digest: event-ID tracking instead of day stamps** (openai's v2.1.13 review P2)
  - **Where**: the Painel's 🕰️ "O que mudou" digest.
  - **What changes**: the v2.1.13.1 round made the three groups' same-day semantics CONSISTENT (day-granularity, inclusive); the full fix tracks the event IDENTIFIERS already shown, so a same-day revisit never repeats a row (day stamps repeat by design today).
  - **Result**: "since your last visit" is exactly that — no re-announced rows within the day.

- [ ] **Market alerts: stale-value marking** (openai's v2.1.13 review P2)
  - **Where**: the Painel's 🌐 Alertas de mercado card.
  - **What changes**: the v2.1.13.1 round carries each metric's ref-date on the fired row ("· ref 25/11"); the full version marks rules whose SOURCE is stale (sync older than X days) with their own ⚠️ state instead of a clean fire.
  - **Result**: a fired rule from a month-old sync never reads like today's market read.

## 💼 Carteira (portfolio)
- [ ] **Thesis notes per position**
  - **Where**: Carteira → Positions → the position drawer (a free-text note + target price field).
  - **What changes**: a note + target price per ticker in the drawer, with "distance to target %".
  - **Result**: your investment thesis lives next to the position — not in a separate file.

- [ ] **B3 index exposure** (registered v2.1.15.9)
  - **Where**: Carteira → 🥧 Allocation (an "Indices" read) or the Painel.
  - **What changes**: how much of the book rides each index (IBOV/SMLL), holdings shared across indices, membership changes between snapshots (rank_history carries them).
  - **Result**: "am I really diversified?" — the index-overlap view.

- [ ] **Reinvestment (DRIP) what-if** (registered v2.1.15.9)
  - **Where**: Carteira → 📈 Evolution (a "DRIP" toggle on the simulator).
  - **What changes**: the same book with every dividend reinvested at the pay-date close (the replay engine + the price-by-date lookup already exist).
  - **Result**: "how much more would I have if I had reinvested every dividend?" — one toggle.

- [ ] **Dividend payback** (mistral, ~85% reuse)
  - **Where**: Carteira → Positions (a "covered cost" column).
  - **What changes**: accumulated dividends ÷ cost (the years-to-payback tooltip).
  - **Result**: "how many years until the dividends paid the whole position" per line.

- [ ] **True 21-market-session baseline** (openai P1 3.3 — the v2.1.11 review)
  - **Where**: the Painel's 💼 positions card (the 21-pregões baseline).
  - **What changes**: `closes[-22]` reads the ticker's 22nd PRINT, not the 21st preceding B3 SESSION — a thinly traded security's "21 pregões" can span months. The fix walks a market-wide session calendar (any constituent's prints), takes each ticker's last close ON/before that session, and staleness-flags the ones that don't reach.
  - **Result**: the day/month variation baselines measure the same 21 sessions for every ticker — not "whenever this one happened to print".

- [ ] **Composição da renda recebida por tipo** (mistral's v2.1.11 proposal 1, ~40–60 lines)
  - **Where**: Carteira → 🪙 Proventos (beside the Meta bar / the KPI row).
  - **What changes**: a small donut + riders on the last 12 months' receipts — X% dividendos / Y% JCP bruto / Z% restituição / W% outros, and the "dos quais R$ X em restituição de capital" rider (the honest-labeling half of the income-vs-capital-return question, rendered once instead of per-tooltip).
  - **Result**: the user's own income MIX has a surface — cash that is return of capital stops reading as income.

- [ ] **"No ritmo de" — the YTD pace twin for the Meta** (mistral's proposal 2, ~20 lines)
  - **Where**: Carteira → 🪙 Proventos → the Meta de renda passiva tooltip/caption.
  - **What changes**: YTD received ÷ months elapsed × 12 vs the meta ("no ritmo de R$ X/mês — YTD R$ Y em Z meses") — the walk already produces per-payment-date rows, one more fsum gated on `pay >= Jan 1`.
  - **Result**: "am I on pace THIS year?" — the structural fix for the trailing-window-vs-calendar-year confusion (the v2.1.12 round reworded the tooltip; this closes it for real).

- [ ] **DPA-cut flag on held tickers** (mistral's proposal 3 — GATED on the split chain)
  - **Where**: the Painel's ⚠️ Alertas family (a ⭐-family rule).
  - **What changes**: an alert when a held ticker's latest DPA lands >X% below its trailing-4-events average ("seu pagador cortou o dividendo").
  - **Result**: for an income investor a cut is THE event — visible today only by noticing the chip got redder.
  - **Dependency**: build AFTER the split-adjusted DPA chain (the numerical-integrity item) — otherwise every inplit fires a false "cut".

- [ ] **IRPF export** (qwen's v2.1.13 review)
  - **Where**: Carteira → 📄 Exportar para IRPF (beside the CSV export).
  - **What changes**: the Receita's importable Bens e Direitos / Rendimentos Isentos / Rendimentos Tributáveis rows from the tx + proventos + position data (the asset-code mapping is the real work).
  - **Result**: hours of manual transcription into the IRPF program become one file.

- [ ] **The Diário walk's dividend credits** (the intraday patrimônio is price-only — registered v2.2.0)
  - **Where**: Carteira → 📈 Evolução → LIVE → 📅 Diário.
  - **What changes**: the walk marks qty × live price; a pay-date INSIDE the session doesn't land intraday (the day's credit rides the Caixa walk, not the patrimônio curve).
  - **Result**: honest by omission today — a session pay-date would make the walk step once, the design deserves its own round.

- [ ] **The user-level Caixa projection lane count** (the v2.2.0 surface shipped the tab; this is the polish follow-up)
  - **Where**: Carteira → 👤 user → 💰 Caixa.
  - **What changes**: the consolidated pane rides the same combo the account view wears; per-account lanes are next when a user scope wants its own KPI row (saldo por conta, não só o total).
  - **Result**: the whole-cash read keeps its account split one click deep.

## [renda] — income reads

- [ ] **Painel card: dividends year×month heatmap** (removed at the v2.1.7 reorg — the page-level 🔥 heatmap already exists)
  - **Where**: the Painel (a `ranking:`-family card).
  - **What changes**: the 🔥 heatmap as a grid-native card.
  - **Result**: the seasonality heatmap lives on the Painel, not only inside the Carteira.

## [caixa] — cash, movements, transfers

- [ ] **Cash ledger audit-trail UI** (openai's v2.0.7 #3, removed at the v2.0.17 sweep)
  - **Where**: Carteira → 💰 Caixa (a drill-down on the implicit-cash lines).
  - **What changes**: the payload already carries `implicit_by_account` (per date × account); a drilldown surface makes the total-return math reconcilable against brokerage statements.
  - **Result**: the "where did this cash number come from" answer, one click deep.

- [ ] **Cash-balance sparkline beside the Caixa table** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 💰 Caixa (above the movements table).
  - **What changes**: the ledger walk already produces every balance point — a small inline sparkline renders it.
  - **Result**: the cash trajectory reads at a glance, no scroll needed.

## [mercado] — company research surfaces

- [ ] **% of capital by investor type** (deepseek F4 — data-dependent; CHECKED in v2.1.12 AND re-checked v2.2.0.1: the FRE does NOT carry it)
  - **Where**: company → 🏛️ Governança → Acionistas → Free Float (beside the counts chart).
  - **What changes**: the FRE's `distribuicao_capital` carries COUNTS by PF/PJ/Institucionais only — the CAPITAL share per type needs a quantity-by-type field the FRE does not have (verified against the synced schema in v2.1.12 and again in v2.2.0.1). Building it needs a different source (a custody/agent-level data set) or stays unbuilt — an honest "unknown", not a fabricated split.
  - **Result**: "who OWNS the float" (capital), not just "how many owners" (counts) — the question the tab's own subtitle asks.

- [ ] **Auditor changes and related-party transaction checks** (deferred with the v2.1.2 Financeiro review — re-checked v2.2.0.1: the cache still does not carry the data)
  - **Where**: company → Financeiro → ⚠️ Red Flags (two more checks).
  - **What changes**: auditor rotation/changes and related-party transactions from the FRE/DFP attachment tables. The v2.2.0.1 re-check confirmed the synced FRE database carries only documentos / posicao_acionaria / distribuicao_capital / remuneracao_orgao / capital_social — the auditor's name and mandate live in the FRE `geral` sub-table (needs a sync-engine extension with the CVM CSV's exact column names verified against a real ZIP first — guessing them repeats the v1.1 all-NULL bug), and related-party transactions exist only as attachment TEXT, not structured rows.
  - **Result**: the full governance red-flag set the review proposed — honest to add only when the source data is actually in the cache.

## 🧰 Tooling / polish
- [ ] **Radar de resultados e surpresas** (openai's v2.1.7 review, ~80–85% reuse)
  - **Where**: the Painel (an alert card) + the company Resultados section.
  - **What changes**: each new ITR/DFP filing auto-compared against the previous (revenue/margin/ROE deltas, Red Flags triggered or resolved, dividend announcements following results).
  - **Result**: a filing moves the numbers across your whole book the day it lands — not when you happen to open the page.

- [ ] **Color-scheme expansion**
  - **Where**: the Carteira ledger's transaction types (+ FIIs when you share your conventions).
  - **What changes**: the remaining spreadsheet color rules wired to the existing palette system.
  - **Result**: every transaction type wears the color your sheets use.

- [ ] **i18n honesty pass**
  - **Where**: the whole WebUI (a one-time sweep).
  - **What changes**: externalize app.js strings via `window.I18N` OR document pt-BR as the content language.
  - **Result**: the language contract is explicit — no mixed-language surprises.


## 🔮 Planned (later)

### v2.1.15.1 round — the honest residuals
- [ ] **The 🎯 Meta feature, retried another way** (the user's own call)
  - **Where**: Carteira → 🥧 Alocação (the retired pane's home).
  - **What changes**: the v2.1.5→v2.1.15 target-allocation metas (% → R$ + side) were RETIRED at the user's call ("i actually didnt like this meta feature at all, we can retry to add in another way someother day") — the pane, the planner, the route and the write path are gone; the store still tolerates the dormant `alloc_targets` key so old books load unchanged. A future retry designs fresh (target prices per position drawer? a separate planner page?) — it does not resurrect the old model.
  - **Result**: whatever ships next carries its own design, not the removed one.


### v2.1.14 review round — the honest leftovers (implemented items left this round)
- [ ] **Rank evolution: relative-move measure** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Índices (the movers chart).
  - **What changes**: the movers chart ranks by ABSOLUTE rank change (1→3 and 100→102 read the same); v2.1.14 straightened the segments + named the snapshots — the relative measure ("maiores mudanças relativas") is still open.
  - **Result**: the movers read weights significance, not just steps.

- [ ] **Fluxo: per-investor coverage disclosure** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Fluxo (monthly/annual cumulative charts).
  - **What changes**: missing observations accumulate as zero (a missing day compounds as nothing); v2.1.14 fixed the genuine-zero day + net-basis label — the per-investor coverage disclosure ("dias sem dado por investidor") is open.
  - **Result**: a partially-synced investor series never reads as a quiet period.

- [ ] **Mercado: the Câmbio family + the Opções entry point** (deepseek's v2.1.13.1 review)
  - **Where**: the Mercado landing's family map.
  - **What changes**: v2.1.14 added the DDM↔SGS twin notes + the "Câmbio à vista → Macro" pointer inside Focus; a full Câmbio family (a thin wrapper over the Macro spot + Focus expectations) and an Opções entry (link or chain browser over cotahist_derivatives) are open.
  - **Result**: FX and options are reachable from the market-level home.

- [ ] **Macro side-by-side tables: the mobile tabbed view** (qwen's v2.1.13.1 review)
  - **Where**: the side-by-side monthly table grids (Macro Juros/Inflação, Mercado twins).
  - **What changes**: below ~720px the pairs stack vertically (losing the comparison context); the tabbed mobile pattern (IPCA | IGP-M buttons) is open.
  - **Result**: the comparison survives the phone.

- [ ] **DPA-cut flag on held tickers — the unit-composition residual** (deepseek 2 residual, v2.1.14)
  - **Where**: the 📊 Projeção 12m + the proventos reads for unit tickers.
  - **What changes**: v2.1.14 combines ON+PN rates for units (…11) with the disclosed 1+1 assumption; TAEE11/KLBN11-style 1 ON + 2 PN units still read ~1 PN-rate short (the B3 composition table is not synced).
  - **Result**: the yield on units reads within one class-rate of truth — the composition source closes the rest.


### OLD

- [ ] **Multiple themes**
  - **Where**: Settings → Appearance.
  - **What changes**: solarized, midnight, high-contrast theme JSONs (the theme system already loads JSON).
  - **Result**: the look you like, switchable.
- [ ] **Keyboard shortcuts**
  - **Where**: the whole app.
  - **What changes**: `/` to focus search, `g d` to go to dashboard.
  - **Result**: the app answers the keyboard the way a daily tool should.


### Agent integration
- [ ] **Agent chat tab**
  - **Where**: the WebUI's own tab bar (a ninth tab).
  - **What changes**: embedded chat using the existing `/chat` + `/ws` endpoints.
  - **Result**: talk to the agent without leaving the app.

- [ ] **Task history**
  - **Where**: the Agent tab's side panel.
  - **What changes**: recent agent tasks with status + result preview.
  - **Result**: what the agent did while you were away.


## 🚫 Deferred / Out of Scope

- **User authentication / multi-user** — the WebUI is a local
  single-user tool; the gateway's Bearer token is sufficient.
- **Real-time price streaming** — daily COTAHIST + the LIVE chain on
  load; no websocket feed.
- **Custom chart builder / plugin system** — Chart.js with
  predefined configs is enough.
- **Offline PWA** — the Python server must run.
- **Persistent log file** — the system log is an in-memory tail by
  design.
- **The lone-comma EN-thousands read** — pt-BR semantics are the
  parser's documented contract ("1,234" is 1,234 on this app's
  sheets); multi-comma inputs already fail closed.
