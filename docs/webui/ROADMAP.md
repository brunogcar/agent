<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> **Open work only.** Everything that already shipped lives in the
> [CHANGELOG](CHANGELOG.md); how the app is built lives in
> [ARCHITECTURE.md](ARCHITECTURE.md). This file is one entry per idea,
> never a release note.
>
> **[v2.2.1.8] THE REDO** (the user's asks: "there still lots of items
> without Where, What changes and Result, also make new line between
> each item, to make easier to read, provide better explanation to all
> items, some i dont understand what means and what impacts, redo
> roadmap.md, organize it better and keep consistency"): every item now
> carries the same three answers, in the same order, with a blank line
> between items; the grouping is by CATEGORY (one home per item), and
> the round-residual notes that used to live inside items were folded
> into them as `Shipped so far:` lines so nothing was lost. No item was
> dropped — only reorganized and re-explained.

## How to read every item

Every entry answers the same three questions, always in this order:

- **Status** — the ITEM-BY-ITEM read: every item opens with where it
  stands — ✅ shipped (with the rounds that built it), 🔕 open, 🔔
  partial (the shipped half named), 📖 documented/registered by
  design. [v2.2.1.16] the round read every claim at its named location
  and shipped SIXTEEN items whole (the DPA-cut + radar cards, the
  Diário dividend credit, the canonical valuation snapshot, the
  Proventos × DPA unification — THE P1 — with the ratios paths
  unified, the stock-future/rights/receipts/warrants reads, and the
  five [dados] pipeline items); those left THIS file for the CHANGELOG
  (the house contract), the [tickers] ranking-cards item stays 🔔
  (its reads shipped; the twin render is an app.js round).
- **Where** — the exact surface it lands on (page → view → section),
  so you know where to look when it ships;
- **What changes** — what gets built, backend and frontend, in one or
  two plain-language lines (what it does, not how it is coded);
- **Result** — what you will SEE or DO differently once it ships (the
  everyday impact, why it matters).

## The categories

| Tag | Home |
|-----|------|
| `[painel]` | Painel (dashboard) widgets, cards, alerts |
| `[renda]` | Income reads (proventos, yield, goals) |
| `[performance]` | Returns, benchmarks, attribution, curves |
| `[caixa]` | Cash, movements, transfers, projections |
| `[mercado]` | Market + company research surfaces |
| `[extra]` | The 🧩 Extra tab's instrument families |
| `[tickers]` | The 🏷️ Ticker page |
| `[sim]` | The 🧪 Simular what-if engine |
| `[export]` | Files out (.xlsx, CSV, IRPF, .ics) |
| `[dados]` | Data quality, sync, provenance, tests, CI |
| `[ux]` | Navigation, polish, accessibility, theming |

---

## [painel] — Painel widgets

- [ ] **Digest: event-ID tracking instead of day stamps** (openai's v2.1.13 review P2) `[painel]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration. v2.2.1.15 shipped the digest's honest DEGRADED note (the held-read failure paints “resumo parcial”, never a clean-looking empty book — openai 4 on v2.2.1.14); the per-event ID memory is unbuilt.

  - **Where**: the Painel's 🕰️ "O que mudou" digest (the box at the top that summarizes what changed since your last visit).
  - **What changes**: today the digest remembers the DAY you last visited, so anything that happened that same day shows again on your next visit — by design. Instead, it would remember the ID of each event it already showed you, so each event is announced exactly once.
  - **Result**: "since your last visit" is exactly that — nothing you already saw is re-announced later the same day.
## [renda] — income reads
## [performance] — returns, benchmarks, attribution

- [ ] **Reinvestment (DRIP) what-if** (registered v2.1.15.9) `[performance]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration.

  - **Where**: Carteira → 📈 Evolução (a "DRIP" toggle on the simulator).
  - **What changes**: replay the same book with every dividend reinvested at the pay-date closing price (the replay engine and the price-by-date lookup already exist — this is a new scenario over them).
  - **Result**: "how much more would I have if I had reinvested every dividend?" — one toggle.

- [ ] **Dividend payback** (mistral, ~85% reuse) `[performance]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration.

  - **Where**: Carteira → 📌 Posições (a "custo coberto" column).
  - **What changes**: accumulated dividends received ÷ cost basis per position, with a years-to-payback tooltip.
  - **Result**: "how many years until the dividends pay the whole position" per line.

- [ ] **Rank evolution: relative-move measure** (openai's v2.1.13.1 review) `[performance]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration.

  - **Where**: Mercado → Índices (the movers chart).
  - **What changes**: the movers chart ranks by ABSOLUTE rank change today — moving from rank 1 to 3 counts the same as 100 to 102, though the first is a huge move and the second is noise. The relative measure ("maiores mudanças relativas") weights the move by where it started.
  - **Result**: the movers read weight significance, not just steps.

## [caixa] — cash, movements, transfers

*(v2.2.1.5 closed this family's open items: the cash ledger's implicit-fill drill-down — data × conta × valor, one click deep — and the saldo sparkline beside the movements table. Both shipped.)*
## [mercado] — market + company research

- [ ] **% of capital by investor type** (deepseek F4 — CHECKED in v2.1.12 AND re-checked v2.2.0.1: the FRE does NOT carry it) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — source-verified twice (the FRE carries counts only); needs a different source or stays an honest “unknown”.

  - **Where**: company → 🏛️ Governança → Acionistas → Free Float (beside the counts chart).
  - **What changes**: the FRE's `distribuicao_capital` table carries only the NUMBER of holders by type (PF/PJ/Institucionais) — the CAPITAL share per type needs a quantity-by-type field the FRE does not have (verified twice against the synced schema). Building it needs a different source (a custody/agent-level dataset) or stays unbuilt — an honest "unknown", never a fabricated split.
  - **Result**: "who OWNS the float" (capital), not just "how many owners" (counts) — the question the tab's own subtitle asks.

- [ ] **Auditor changes and related-party transaction checks** (deferred with the v2.1.2 Financeiro review — re-checked v2.2.0.1: the cache still does not carry the data) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — cache re-verified to lack the data (v2.2.0.1); the sync-engine extension is the gate.

  - **Where**: company → Financeiro → Red Flags (two more checks).
  - **What changes**: two classic governance red flags — auditor rotation/changes and related-party transactions. The v2.2.0.1 re-check confirmed the synced FRE database carries only documentos / posicao_acionaria / distribuicao_capital / remuneracao_orgao / capital_social; the auditor's name and mandate live in the FRE `geral` sub-table (needs a sync-engine extension with the CVM CSV's exact column names verified against a real ZIP first — guessing them repeats the v1.1 all-NULL bug), and related-party transactions exist only as attachment TEXT, not structured rows.
  - **Result**: the full governance red-flag set — honest to add only when the source data is actually in the cache.
- [ ] **DCF — one model, not two** (REVIEW-6) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: company → Valuation → Valor Intrínseco (the headline DCF card vs the sensitivity table's Base scenario).
  - **What changes**: make the normalized 5Y-median FCF model the canonical headline AND the sensitivity table's Base (one number), with the TTM-FCF read as a labeled fallback; today the two can legitimately disagree on the same card.
  - **Result**: the headline DCF and the table's Base column agree by construction; the label names which model the number rides.
- [ ] **Bank/FII/BDR valuation policies** (REVIEW-6 + the v2.2.1.5 review's #5/#6) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: company → Valuation (every ratio surface), gated by an issuer-classification policy field on the payload.
  - **What changes**: a policy registry — banks read P/BV · ROE · NIM · cost-to-income (no corporate EV/EBITDA/net-debt); FIIs read P/VP · DY · NAV · vacancy (FNET when synced); BDRs link the underlying + sibling classes and never run BR DFP formulas on a foreign issuer.
  - **Result**: a bank's page stops showing an EV/EBITDA that is a category error; the FII's page answers its own question set.

- [ ] **Fluxo: per-investor coverage disclosure** (openai's v2.1.13.1 review) `[mercado]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the genuine-zero day + net-basis label shipped (v2.1.14); the per-investor coverage line is open.

  - **Where**: Mercado → Fluxo (monthly/annual cumulative charts).
  - **What changes**: missing observations accumulate as zero (a missing day compounds as nothing); v2.1.14 fixed the genuine-zero day + the net-basis label — the per-investor coverage disclosure ("dias sem dado por investidor") is open.
  - **Result**: a partially-synced investor series never reads as a quiet period.

- [ ] **Mercado: the Câmbio family + the Opções entry point** (deepseek's v2.1.13.1 review) `[mercado]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the DDM↔SGS twin notes + the Focus pointer shipped (v2.1.14); the Câmbio family wrapper and the Opções entry are open.

  - **Where**: the Mercado landing's family map.
  - **What changes**: v2.1.14 added the DDM↔SGS twin notes + the "Câmbio à vista → Macro" pointer inside Focus; a full Câmbio family (a thin wrapper over the Macro spot + Focus expectations) and an Opções entry (a link or chain browser over cotahist_derivatives) are open.
  - **Result**: FX and options are reachable from the market-level home.

## [extra] — the 🧩 Extra tab's instrument families
## [tickers] — the 🏷️ Ticker page

- [ ] **The Extra family's ranking cards** `[tickers]`
  - **Status (v2.2.1.16)**: 🔔 PARTIAL — the market reads it waited
    on shipped (the roll calendar / volume-OI / basis reads above,
    the same _trades_latest probe the twin rides); the twin's own
    render (the ranking cards in the 🏷️ Ticker Extra pane) needs an
    app.js round — its fixed-column renderer is a client change.

  - **Where**: 🏷️ Ticker → Extra (the market-wide families).
  - **What changes**: the other families' own shape — próximos vencimentos, maior volume, maior OI — once the market reads land.
  - **Result**: the family's headline answers in three cards, not a table pilgrimage.

- [ ] **The instrument-family registry** `[tickers]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the Termo/After-Hours subtabs shipped under the contract (v2.2.1.9); the registry itself (every SctyCtgyNm family, TERM/BDI-26 + RENDA FIXA) is open.

  - **Where**: a routing table for every SctyCtgyNm family (22 categories; TERM/BDI-26 and the RENDA FIXA family are the real gaps; OPTION ON INDEX belongs to Opções; FX/forward families belong to a market-wide derivatives area, never a company page).
  - **What changes**: one registry entry per family naming its home surface, its fence and its reader (the Termo/After-Hours subtabs shipped under this contract).
  - **Result**: a new family lands in one place with its data source and its honest empty state — no per-page improvisation.

## [sim] — the 🧪 Simular what-if engine

- [ ] **Transaction costs** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular (the Carteira's section + the Painel widget) — an optional execution-cost profile beside the fee-free default.
  - **What changes**: corretagem, emolumentos, ISS, spread/slippage, day-trade vs swing — an opt-in cost profile the replay engine applies; the fee-free read stays the default comparison.
  - **Result**: "what would this ACTUALLY cost me" beside the frictionless what-if.

- [ ] **Cash balance + the honest Patrimônio** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular's KPI strip.
  - **What changes**: either rename the wealth KPI (Valor das posições) or carry opening cash through the buys/sells (caixa antes → depois, alocação, capital comprometido).
  - **Result**: the KPI names exactly what it measures.

- [ ] **Short-covering breakdown** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular's per-trade table (a covering buy over a short).
  - **What changes**: the row splits qty_closed + realized-on-cover vs qty_opened (the legs exist in the engine; the row blends them today).
  - **Result**: a covering buy reads as the close it is.

- [ ] **Date-aware prices** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — v2.2.0.13 shipped the auto-price SILENT cadence; the provenance label per run is this item's open half.

  - **Where**: 🧪 Simular's price inputs.
  - **What changes**: a reference date/session per run + the provenance label (ao vivo · último fechamento · informado).
  - **Result**: a stale EOD price never presents as a current quote.

- [ ] **Per-row notes + the shareable link** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular's rows; the URL.
  - **What changes**: notes stay in the scenario; the URL encodes only the hypothetical trades (no account ids, no positions).
  - **Result**: a what-if you can send someone.

- [ ] **Scenario comparison + multi-day timelines** `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular — the big evolutions, kept separate from the lightweight what-if.
  - **What changes**: A/B scenarios against the same snapshot; a sequence engine with cash/dividends/splits.
  - **Result**: the what-if grows into a planner without losing the quick answer.

- [ ] **The simulator cadence's failure marker** (the v2.2.1.5 review's nicety) `[sim]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the single-timer arbitration shipped (v2.2.1.5); the FAILED-tick staleness marker is open.

  - **Where**: 🧪 Simular's auto-price cadence (the 30s refresh of auto-priced trades).
  - **What changes**: the single-timer arbitration shipped in v2.2.1.5 (one timer per store slot, both surfaces subscribe); the visible staleness state on a FAILED tick (the prices stopped refreshing — say so) is the remaining nicety.
  - **Result**: the what-if says when it couldn't — a failed price refresh never reads as current.

- [ ] **Separate before/after completeness** (REVIEW-6's simulator item) `[sim]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: 🧪 Simular's results.
  - **What changes**: a sold-out ticker's after-value computes even when the before book missed its price.
  - **Result**: the what-if answers everything it can, and says when it couldn't.

## [export] — files out

- [ ] **IRPF export** (qwen's v2.1.13 review) `[export]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: Carteira → 📄 Exportar para IRPF (beside the CSV export).
  - **What changes**: the Receita's importable Bens e Direitos / Rendimentos Isentos / Rendimentos Tributáveis rows built from the tx + proventos + position data (the asset-code mapping is the real work).
  - **Result**: hours of manual transcription into the IRPF program become one file.

## [dados] — data quality, sync, provenance, tests, CI

### The SGS OData family (BCB Comunicado Nº 46.468)

- [ ] **SGS OData cutover: retire the BCData fallback** `[dados]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the dual-transport hardening shipped (the Shipped so far line); the cutover waits on the 15/01/2027 sunset observation window.

  - **Where**: data_sources/bcb/sgs/fetcher.py (the transport policy).
  - **What changes**: once the OData service (live 15/12/2026) proves itself through the 15/01/2027 SOAP sunset, flip the auto default to OData-first permanently (drop the calendar gate) and eventually retire the legacy path the way brapi was retired.
  - **Shipped so far**: the v2.2.0.6 review hardening (openai F1–F7 + deepseek 1/3) — the calendar gate reads Brasília's date; the cache key carries the transport POLICY; an unknown OData shape is an ERROR; a chunk-level not-found is THIS CHUNK EMPTY; the splitter's off-by-one is fixed + pinned; search_remote shares the suspect classifier; the wrapper unwrap honors the alias vocabulary; the not-found phrase is BCB's own; the preflight verdicts are observations (both transports failing = FAIL) and the 15/01/2027 SOAP sunset no longer declares the BCData REST facade dead (it has NO announced sunset).
  - **Result**: one transport, one code path — with the dual-transport months as the safety net that got there.

- [ ] **OData catalog search in the UI** `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the fetcher's search_remote is agent-side only.

  - **Where**: the 🔄 Sincronização view (a "buscar série BCB" input) or the 🛠️ Global macros family.
  - **What changes**: the fetcher's `search_remote` (@nome over the FULL BCB catalog — thousands of series, live 15/12/2026) is agent-side only today; a UI door would let the user discover + register series (the SERIES_CATALOG is a curated 12).
  - **Result**: "which series is the exchange-rate expectation? — add it" without a Python call.

- [ ] **SGS OData: the LONGER WINDOWS and what they still enable** (the v2.2.0.10 ask) `[dados]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — see the item's own Shipped so far (the ~20y windows v2.2.0.10/0.11); full-history, more series, the Focus twin and meta-informação are open.

  - **Where**: webui/services/macro.py (the subtab windows) + the Macro page.
  - **What changes** — the honest inventory of what the API can still add: (a) FULL-history since each series' inception (the 20y window is the fetcher's own cap, not the BCB's — PIB nominal starts 1990, salário mínimo 1994, USD/BRL ptax 1984); (b) MORE SERIES per family (the curated catalog carries 12; IBC-Br mensal, PNAD desemprego, Conta Nacional, dívida líquida do setor público, reservas internacionais are one catalog entry + one service row each once the UI door above picks their codes); (c) the Expectativas Focus OData twin (same paging, same wrapper) for indicators the Focus tab doesn't carry yet; (d) META-INFORMAÇÃO — the endpoint ships each series' own unit/last-value/periodicity, so the Indicadores Atuais UNIDADE column could read from the source.
  - **Shipped so far**: v2.2.0.10 — the subtabs' row caps went 10y → ~20y; v2.2.0.11 — the monthly tables follow the window (24 → 60 rows), every series subtab names the window its DB carries ("Janela SGS: dez/2006 → nov/2026 (≈20 anos)"), and sync_all logs a depth probe before fetching. NOTE: the resync only deepens when the sgs fetch succeeds — BCB blocks some networks outright (a datacenter IP gets 403), and the legacy transport's own 10y-per-request cap is chunked.
  - **Result**: the Macro page documents today's 20y window; the roadmap names the next doors the API opens.

- [ ] **The Macro "20 years" is a row cap, not a date window** (openai 1 — the v2.2.0.11 review) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the label/data agreement fix is unbuilt.

  - **Where**: webui/services/macro.py (`_DAYS = 7305`) + the freshness line.
  - **What changes**: the SGS query engine's `days` reads most-recent OBSERVATIONS (business-day series ≈ 29 years at 7.305 rows), so the "≈20 anos" label overstates the window; the honest options are an explicit date boundary (a true 20-calendar-year read) or renaming/documenting `_DAYS` as an observation cap. The freshness line also reports the FETCHED SAMPLE's bounds, not `MIN(ref_date)` from the DB — a deeper DB reads as narrower than it is.
  - **Result**: the label and the data agree — the window named is the window served.

### The financials pipeline (the v2.2.1.4–1.8 perf line — the spinoff prep)
- [ ] **The cold-build PROGRESSIVE ANSWER beyond the building poll** (the next step of what v2.2.1.9 started) `[dados]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the building:true + poll shipped (v2.2.1.9); per-section streaming is open.

  - **Where**: webui/services/financials.py (the cold-miss kick answers `{building: true}` + the client polls) + webui/static/js/app.js (finFetchOverview/finBuildPoll).
  - **What changes**: v2.2.1.9 killed the dropped-connection failure (the first-ever financeiro visit answers building:true immediately and the pane polls every 3s — the user's "almost always fails on first try" pattern); the remaining step is PER-SECTION streaming (the KPI row first, the tables as they land — an SSE/poll per section over the same SWR registry).
  - **Result**: the user sees the KPI row in <1s even on a cold cache — the roadmap's progressive-render pick, step 2.

- [ ] **The residual wandering carteira flake** (the v2.2.0.5 forensics — narrowed again in v2.2.0.6/0.7) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — narrowed through v2.2.0.7; the forked-process bisect is the next step.

  - **Where**: tests/webui (full-suite runs under TZ=America/Sao_Paulo; ~6% of runs after v2.2.0.5).
  - **What changes**: v2.2.0.5 killed three real classes (the (path, mtime) reload identity; the per-test singleton resets; the orphaned meta-backfill threads). v2.2.0.6 added the ROOT GUARD (a worker refuses the write-back when the root moved underneath). v2.2.0.7 killed mistral's fourth theory (the fetcher's module-level `_cache` now clears with the probe book). What remains: a ~6% wandering failure no instrument reproduces (35+ spied runs stay clean — the observation perturbs the timing). Next step: a forked-process bisect (pytest-forked per test) to catch the last writer without perturbing it.
  - **Result**: the suite green on every TZ run — the v2.1.15.9 determinism contract, extended to the singletons.

### Tests & CI

- [ ] **Browser-level tests for the panel interactions** (openai — the v2.2.0.12 review's test-quality note) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the static pins' honest limit (named by the item).

  - **Where**: tests/webui (the static-asset pins' honest limit).
  - **What changes**: the panel assertions pin strings and ids (that is how a wrong message target and a clear-vs-in-flight race passed). The behavioral checks (an invalid alert answering INSIDE the alerts section; 🧹 Limpar during an in-flight simulation leaving the results empty; a scope switch never painting another account's answer) are selenium-class tests the suite's httpx client cannot express. v2.2.0.13 fenced the races in code (generation counter + section invalidation); the browser-level pin is the open work.
  - **Result**: the panel's interaction contracts stay pinned when they regress, not just when they ship.

- [ ] **The recorded CI test run** (openai — both reviews) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the repo's CI (the commit-message test counts).
  - **What changes**: the "N passing tests, -W error under UTC and America/Sao_Paulo" claims are unverifiable from GitHub (no workflow-run records). A recorded CI job that runs `pytest tests/webui -W error` under both TZs and publishes the count makes every round's test claim independently auditable.
  - **Result**: the test count is a build artifact, not a commit-message assertion.

- [ ] **The Focus split panes' behavioral browser tests** (the v2.2.0.11 ask) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — unit-level pinned; the E2E walk is open.

  - **Where**: tests/webui/test_macro.py.
  - **What changes**: the split's source pins + payload behaviorals are in the topical home; the remaining asks (a saved-layout E2E across the migration, a backup-restore → assets-reopen E2E) are selenium-class tests the suite's httpx client cannot express.
  - **Result**: the grid-key migration + the section-refresh contract stay pinned at the unit level; the browser-level walk is the open work.

## [ux] — navigation, polish, accessibility, theming

### PageGrids (the KPI grids manager)

- [ ] **PageGrids: the failed reset's parked saves + the pre-settings-load case** (openai P1 — the G4 item's extension) `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the G4 extension.

  - **Where**: PageGrids' resetLayouts (the 🛠️ Global ♻️ button).
  - **What changes**: the failure snapshot restores `_layouts` but NOT `_pending`/`_dirty` — the parked mutations stay queued and invisible (the comment that says they "stay queued" is misleading: `entriesFor()` prefers `_layouts`, so they never surface in the restored grid). And a reset whose settings GET had not completed (`_preReset` null) leaves `_layouts = {}` rather than an authoritative snapshot. The transactional restore must carry the parked saves into the restored map (or flush them after) and handle the cold-load case.
  - **Result**: a failed reset loses NOTHING — neither the saved arrangement nor the edits made during the window.

- [ ] **The G4 reset's ownership generations** (openai P1 — half-shipped) `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — half-shipped (the failure snapshot + re-arm).

  - **Where**: PageGrids' resetLayouts (the 🛠️ Global ♻️ button).
  - **What changes**: v2.2.0.11 shipped the failure snapshot (a failed reset RESTORES the pre-reset map) and the parked-save re-arm. Still open: two CONCURRENT resets need the latest to own `_resetting` (today the second waits on the first's chain — safe, but the flag is not generation-owned), and the refresh GET could carry its own token so a reset-A-refresh can never publish into a reset-B window.
  - **Result**: the reset is a transaction in every interleaving the review can name.

- [ ] **The account-level grids manager rides the ACTIVE view only** (the 🧩 door's scope) `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the lazy-view pilgrimage.

  - **Where**: PageGrids' manager (🧩 Gerenciar Grid) on the Carteira's 🏦 account level.
  - **What changes**: the manager lists the views whose grids exist in the DOM; the carteira's lazy views (🪙 Proventos → carteira:taxas, 🥧 Alocação → carteira:atribuicao) only register when their view opens. An eager registration (or a "load the pane hidden" boot) would list every view from any level.
  - **Result**: 🧩 lists the whole account level's grids without the view pilgrimage.

- [ ] **The L · 3 default vs the SAVED layouts** (the honest note) `[ux]`
  - **Status (v2.2.1.15)**: 📖 DOCUMENTED — the default is for new layouts; ♻️ Restaurar padrão owns the one-step path (no migration by design).

  - **Where**: PageGrids' defaults (ticker:{family}, carteira:usuarios, carteira:contas).
  - **What changes**: v2.2.0.12 changed the DEFAULT bucket to large (L · 3 cols); a user who already saved a layout keeps the saved widths by design — the ♻️ Restaurar padrão button (per view, in the manager) is the one-step path to the new default. No migration wipes a saved arrangement; the reset owns the default.
  - **Result**: documented behavior — the default is for new layouts; the reset is the door to it.

- [ ] **The drag's own pointer identity** (deepseek 6 — verified safe today) `[ux]`
  - **Status (v2.2.1.15)**: 📖 REGISTERED — verified safe today (the HTML5 DnD + gid fence); the note is for a future pointer-events migration.

  - **Where**: PageGrids' drag gesture (the ⠿ grip).
  - **What changes**: the drag rides HTML5 drag-and-drop (the BROWSER owns the gesture — a stray pointerup never commits it) and the gid fence already guards the preview/commit pair; the review's ask (a pointer identity like the resize's `pid`) would only matter if the drag moved to pointer events. Registered so a future pointer-events migration knows the fence it must carry.
  - **Result**: whichever engine the drag rides, only its OWN gesture commits.

- [ ] **The saved-grid migration's explicitly-empty destination** (openai 2 — the v2.2.0.11 review) `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the never-overwrite contract's last edge.

  - **Where**: webui/services/settings.py (the Focus-split migration).
  - **What changes**: the normalizer drops a stored `tab-macro-focus_ipca: []` before the migration checks key presence, so an explicitly EMPTY layout can be overwritten by the legacy pane's copy. Preserving valid empty lists (or tracking original key presence) closes the never-overwrite contract's last edge.
  - **Result**: a user who deliberately emptied a split pane keeps it empty across the migration.

### The 🧩 Extra / macro surfaces

- [ ] **Macro side-by-side tables: the mobile tabbed view** (qwen's v2.1.13.1 review) `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the side-by-side monthly table grids (Macro Juros/Inflação, Mercado twins).
  - **What changes**: below ~720px the pairs stack vertically (losing the comparison context); the tabbed mobile pattern (IPCA | IGP-M buttons) is open.
  - **Result**: the comparison survives the phone.

### Theming & polish

- [ ] **Color-scheme expansion** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the Carteira ledger's transaction types (+ FIIs when you share your conventions).
  - **What changes**: the remaining spreadsheet color rules wired to the existing palette system.
  - **Result**: every transaction type wears the color your sheets use.

- [ ] **Multiple themes** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the theme system already loads JSONs; the palettes are the work.

  - **Where**: ⚙️ → 🛠️ Global → Interface (the Tema dropdown).
  - **What changes**: solarized, midnight, high-contrast theme JSONs (the theme system already loads any JSON dropped in webui/themes/ — it lists itself).
  - **Result**: the look you like, switchable.

- [ ] **Keyboard shortcuts** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the whole app.
  - **What changes**: `/` to focus search, `g d` to go to dashboard.
  - **Result**: the app answers the keyboard the way a daily tool should.

- [ ] **i18n honesty pass** `[ux]`

  - **Where**: the whole WebUI (a one-time sweep).
  - **What changes**: externalize app.js strings via `window.I18N` OR document pt-BR as the content language.
  - **Result**: the language contract is explicit — no mixed-language surprises.

### The 🎯 Meta feature, retried another way (the user's own call)

- [ ] **The target-allocation metas, redesigned fresh** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN by design — retired at the user's call; a retry designs fresh.

  - **Where**: Carteira → 🥧 Alocação (the retired pane's home).
  - **What changes**: the v2.1.5→v2.1.15 target-allocation metas (% → R$ + side) were RETIRED at the user's call ("i actually didnt like this meta feature at all, we can retry to add in another way someother day") — the pane, the planner, the route and the write path are gone; the store still tolerates the dormant `alloc_targets` key so old books load unchanged. A future retry designs fresh (target prices per position drawer? a separate planner page?) — it does not resurrect the old model.
  - **Result**: whatever ships next carries its own design, not the removed one.

### Agent integration (the long-term ideas)

- [ ] **Agent chat tab** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the WebUI's own tab bar (a ninth tab).
  - **What changes**: embedded chat using the existing `/chat` + `/ws` endpoints.
  - **Result**: talk to the agent without leaving the app.

- [ ] **Task history** `[ux]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: the Agent tab's side panel.
  - **What changes**: recent agent tasks with status + result preview.
  - **Result**: what the agent did while you were away.

---

## 🚫 Deferred / Out of Scope

- **User authentication / multi-user** — the WebUI is a local single-user tool; the gateway's Bearer token is sufficient.
- **Real-time price streaming** — daily COTAHIST + the LIVE chain on load; no websocket feed.
- **Custom chart builder / plugin system** — Chart.js with predefined configs is enough.
- **Offline PWA** — the Python server must run.
- **Persistent log file** — the system log is an in-memory tail by design.
- **The lone-comma EN-thousands read** — pt-BR semantics are the parser's documented contract ("1,234" is 1,234 on this app's sheets); multi-comma inputs already fail closed.

---

## Review-round registers (what shipped, what stays open)

- **REVIEW-15 (v2.2.1.15)** — the openai+deepseek v2.2.1.14 review's seven confident findings shipped (the resumo's stale-quote gates + the no-cutoff baseline read + the Brasília year gate; the caixa ledger's settled/future seam with the TWR chain's today-stop; the digest's degraded_book note; recent_sessions' own error contract; the counts' ONE-SCAN form; the n<1 empty calendar — each with its regression test), plus the user's UI round (the 2× BraFin logo, the Trajetória do Saldo retirement, the resumo's three metric groups, the KPIs macro composite card, THE KPI GRID POSITION WRITEBACK — the packer's placements persist into the saved entries, the macro/mercado KPI labels' unified (mês)/(ano)/(12m) style, the hidden KPIs by category, the 💼 manage subtab merged into ⭐ Carteiras) and the roadmap's item-by-item Status sweep. Open: every item ABOVE that reads 🔕/🔔.
- **REVIEW-16 (v2.2.1.16)** — THE WHOLE-ROUND REGISTER. The openai+deepseek v2.2.1.15 review's findings shipped as one surgical fix round (every fix at its named location, each with its regression test): the baseline read's BDI universe + the deterministic same-day tie-break (openai 1 — HIGH); recent_sessions' quote-universe scope + the guarded close (deepseek 2 + openai 8); the performance window's settled-only dates (openai 2); the caixa ledger's settled-only audit trail + first_date (deepseek 1); the KPI grid writeback's initiating-grid + live-width commit (openai 3); the pre-load mutations' writeback + save (openai 4); ONE cleanPainelLayout() owning every layout PUT (openai 6); the Extra badge's injective composite key (openai 7). Openai 5 (the composite fit marker) retired WITH the composite itself — the user's revert. THE USER'S UI ROUND (the revert + the asks): the 📈 KPIs macro composite RETIRED (the individual cards restored, the _mc/fit machinery and vocabulary gone); the 💼 resumo's flat six-cell grid RESTORED; the ⚠️Avisos family gained the 📊 Indicadores macro widget (the curated twelve — TR · Meta Selic · Selic mercado 12m + the IPCA/IGP-M/INPC families — 3 per row, the smaller fonts, one _kpis pass); the /webui/carteira + /webui/carteira/usuario cards gained the five result/caixa reads (📈 dia · 🗓️ mês · 📅 ano · 🎯 total · 💰 caixa + the trio's 💼📊📐 icons, the directory's own scope-locked resumo walk); the caixa subtab dropped the ⭐ observados box. THE SIXTEEN ROADMAP ITEMS (each with its tests): the DPA-cut ⚠️ card; the 📡 Radar de resultados; the Diário walk's dividend credit (the walk steps once at fechamento); the canonical valuation snapshot (skills/cvm/calculations/snapshot.py — the header, the ratios and CompanyService.ratios one basis, the "fechamento" stamp, the class prices exposed); THE P1 — the Proventos × DPA unification (the canonical event model: data_com · data_ex resolved to the next B3 session · pagamento · rate vs rate_adj · jcp_gross · the UNIT ON+PN combine with the pluggable composition; the TTM basis documented once); the ratios paths unified; the stock-future roll calendar + volume/OI rankings + basis; the rights TERP/V_right + prazo countdown + arbitragem; the receipts/warrants ratio-gated reads; the batched engine-cache writes; the per-source fingerprint memo; the one-pass statements; the statements/red_flags single-flight + SWR; the DFP moeda guard. 1.660 webui tests green under both TZ=UTC and TZ=America/Sao_Paulo.
- **REVIEW-17 (v2.2.1.17)** — THE SURGICAL REVIEW ROUND (the openai+deepseek v2.2.1.16 review's six findings, each at its named location with its regression test): the split-adjusted rate's FUTURE bound (openai 1 — HIGH: as_of=None means TODAY, the docstring's own contract — an announced desdobramento never pre-adjusts the canonical rate_adj until it becomes effective); the DPA-cut's eligibility rule (openai 2 — an announced event whose data-com is still in the future is not a payment: it never becomes the latest, never fires a premature cut and never masks a real one); the radar's three honest states (openai 3 — the seam answers None = legit miss · status=error = the source failed for that ticker · the ok payload; a FULL DFP outage raises the dispatcher's error card, never the quiet "nenhuma surpresa"; the partial outage carries the degraded caveat); the unit composition's finite gate (openai 4 — NaN/±Infinity counts die at _num_or_none, an implausible ratio falls back to the honest 1 ON + 1 PN + the disclosure note); the batch cache writers' CNPJ-keyed memo invalidation (openai 5 — a ticker-aliased flush busts the (engine, resolved_cnpj) negative memo; the old loop destructured the company alias); THE DIRECTORY'S ONE-WALK BATCH (openai 6 + the user's ~5s /webui/carteira report — resumo_batch shares the snapshot, the quote refresh, the market-calendar scan and the closes pair across every account/user scope; the per-scope reports stay resumo_report's own, per-scope failure isolation kept). THE USER'S UI ROUND: the usuario/carteira cards' 3-column layout (💼📊📐 / 📈🗓️📅 / 🎯💰, the 3+3+2 the user specced); the 💼 resumo + 🔥 proventos scope selects offer EVERY 👤 user and every account (the ⭐ badge marks the starred) and PERSIST the pick (localStorage — one key per widget); the ✕ hide's lost-update race fixed (the in-memory layout moves at click time, the PUTs serialize, the card leaves the DOM instantly, ONE debounced refetch per burst — the "grid restores to previous point" retired); the macro widget's subtitle line retired + the column gap tightened; the NEW BraFin logo (the user's upload); the /ticker/fii listing header box + the FII/Busca search fields wearing the main search's chrome (the .settings-input/.settings-select rules finally exist — the browser-default white fields gone).
- **REVIEW-18 (v2.2.1.18)** — THE UNION-ISOLATION + FINANCIAL-PARSE + BRASILIA-BOUND + CACHE-DEDUPE + MACRO-EXTENSION ROUND (the openai+deepseek v2.2.1.17 review's five real findings + deepseek HIGH 1 pinned as a FALSE POSITIVE, each with its regression test): the split-chain cache's poison path (deepseek HIGH 2 — a read exception never caches for the process: a 60s negative TTL holds the miss, then retries; a SUCCESSFUL chain re-reads after 10min so a newly announced split reaches a long-running process — the .17 future-bound fix only worked for post-announcement reads); the split bound's Brasília date (deepseek LOW 6 / openai LOW 4 — _brazil_today_iso() owns the default path's "today"; a UTC host between 21:00-00:00 BRT never flips the rate before the effective date has begun in Brazil); the directory batch's per-account union isolation (openai MED 1 — one account's replay exception never erases the healthy accounts' shared baseline: the union keeps every healthy ticker; the failing account's own scoped report owns its error); the radar's per-ticker metric parse (openai MED 2 — "N/A" raises never escape into the card-wide handler, float("nan") never passes the finite gate: both are the ticker's own miss, the healthy tickers still row); the batch cache writers' deduped invalidation (openai LOW 3 — one pop per resolved (engine, CNPJ), two aliases of one CNPJ in a flush never double-pop); deepseek HIGH 1 (the DDM data_ex "loss") pinned FALSE POSITIVE — the DDM events carry their own ex_date verbatim; the pinning regression test keeps the contract. THE USER'S UI ROUND: 📈 KPIs macro gained TWELVE live keys — the five FX majors (EUR/USD · CAD/USD · GBP/USD · JPY/USD · CNY/USD) + Cardano + Solana + the five commodities (minério de ferro · soja · milho · café · celulose/madeira — the TVC spot for iron, the CBOT/ICE futures for the softs, TVC:WOOD as the honest pulp proxy), the ⚙️ manage families (🌎 Câmbio · 🪙 Cripto · 🛢️ Commodities) and the default's virtual migration; the 💼 resumo's scope select is ⭐-ONLY (no user scopes, no unstarred accounts — the persisted scope fences a lost ⭐ back to 'all'); the stock-future's three market tables (Calendário de rolagem · Volume e OI · Basis vs spot) ride layout='side-by-side'; the block-trading table + capability count filter to the CURRENT ticker's own lots (the PETR4 page never shows PETR3's); the identity card carries the icones-b3 company ICON (the derived raw.githubusercontent URL, onerror-hidden, no probe on the header build). THE UNITS SOURCE stays the company_info-derived composition (the B3 units page sync is the SPINOFF phase's own item — the user's heads-up). 577 touched-suite tests green in one TZ run (the user's process ask: minimal runs, no double-TZ).
- **REVIEW-6 (v2.2.1.0)** — the calculation-integrity backlog: the option strikes read the FILE's own column (B6-F1); the SGS empty+malformed-nextLink partial precedence; the sector seen-CNPJ isolation + the real 2× oversampling; the F1/F2 sim-cadence re-arms; v2.2.1.4 shipped the class-aware market cap and the B3 share fallback. The big calculation unifications stay open ABOVE (the canonical snapshot, the DCF model, the Proventos × DPA unification, the ratios unification, the issuer policies, the currency guard).
- **REVIEW-7 (v2.2.1.1)** — the instruments full-snapshot sync, the read-side dedup, the root-boundary fence, the fail-open Extra capability, the per-account sim store, the read-only Painel widget, the Op. icon + Preço palette, the subscriptions Classe column shipped; the Extra surfaces' next layer is open ABOVE.
- **REVIEW-8 (v2.2.1.2–1.5)** — the December Z month code, the futures fence's exact-root remainder, the atomic full-snapshot replace, the scan-memo freshness, the composite GROUP key, the trades read in SQL + the block-lot via fallback, the subscriptions issuer-root fence + the ISIN fallback, the sim-store integrity set, the D/E strip, the same-day tie-breaks, the own-quote predicate, the ISIN issuer-identity fence, the class-aware market cap, the B3 shares fallback, the WACC candidate-union date axis, the Termo T-shape fence + (symbol × session) dedup, the shared name/mains map builders, the bounded build-lock registry and the evolution-chart honest empty states shipped. Open: the REVIEW-6 calculation unifications above.
- **REVIEW-10 (v2.2.1.5)** — the WACC date-axis selection, the Termo T-shape fence + per-symbol dedup, the own-quote predicate, the single-suffix strip, the stable secondary tie-break, the ISIN issuer-identity fence, the bounded build-lock registry, the shared map builders, the chart empty states, the Termo composition disclosure and the Financeiro subtab split with scoped payloads shipped. Open: the canonical valuation snapshot, the Proventos × DPA unification, the currency guard + issuer policies, the recorded CI run, the sim cadence failure marker, the class-price provenance stamp (all ABOVE).
- **The v2.2.1.9 round** — the COLD-MISS KICK (a first-ever financeiro visit answers building:true + a background build; the client polls — the "fails on first try" pattern gone), the T/F global ticker rules + the Extra-family colors (the futures' month-shade ramp, the family hues with the F variant, after-hours' regular scheme), the per-sub Extra column sets (Categoria between Segmento/Mercado; the termo vocabulary columns), the triggered-only alerts card + the compact two-line rows, the market-rules SAVE CHAIN (the submitted-snapshot judgment + response.ok), the settings PUT's cookie overlay, the drawer's every-path focus restore, the SWR post-build fingerprint re-check + the negative-age guard, and the pipeline A6 default (both endpoints default `view=main`) shipped. Open: the cold-build PROGRESSIVE ANSWER beyond the building poll (per-section streaming — the `[dados]` block above), the batched engine-cache writes, the per-source fingerprint memo, the one-pass statements, the statements/red-flags single-flight.
- **The v2.2.1.8 pipeline review** — the SWR payload cache, the ends-only TTM walk, the statements-only fingerprints on statements()/red_flags_view(), the ROIC manifest fix, the fingerprint re-resolution under the SWR lock, the engine-cache synchronous=OFF, the alias-index reuse and the year-ago pairing guard shipped. Open: the batched engine-cache writes, the per-source fingerprint memo, the one-pass statements, the statements/red-flags single-flight and the full-view default (the `[dados]` financials pipeline block ABOVE); the spinoff-organization proposals live in [SPINOFF.md](SPINOFF.md) §4.8.
