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
  (its reads shipped; the twin render is a JS-modules round).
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
    JS-modules round — its fixed-column renderer is a client change.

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
  - **Status (v2.2.2.3)**: 🔔 PARTIAL — the dual-transport hardening shipped (the Shipped so far line); the OBSERVATION WINDOW opened 15/12/2026 (the service's own go-live day): the day-one startup log already read "odata unavailable — falling back to legacy" for series 11 (the policy's fallback doing exactly its job — the first observation of the window). The cutover waits on the 15/01/2027 SOAP-sunset observation through; flip only on a month of proven OData.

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
  - **Status (v2.2.2.3)**: 🔔 PARTIAL — the DOCUMENTED route shipped (v2.2.2.3): `_DAYS`/`_MONTHS` are named OBSERVATION CAPS in the code (7305 daily rows ≈ 20y only for 7-days-a-week series; the SGS daily families are business-day ≈ 29y — a cap that never binds because the sync's own backfill fetches ~20y since 2006), and `_window_note`'s label derives its span from the SERVED SAMPLE's own first→last dates — the window named is the window served, never a rounded constant. The explicit date-boundary read stays open below.

  - **Where**: webui/services/macro.py (`_DAYS = 7305`) + the window note.
  - **What changes**: the residual (unbuilt): an explicit date boundary (a true 20-calendar-year read) instead of the observation cap, and the sample-vs-DB bounds question stays moot while the sync's backfill window (~20y) is never deeper than the cap.
  - **Result**: the label and the data agree — the window named is the window served.

### The financials pipeline (the v2.2.1.4–1.8 perf line — the spinoff prep)
- [ ] **The cold-build PROGRESSIVE ANSWER beyond the building poll** (the next step of what v2.2.1.9 started) `[dados]`
  - **Status (v2.2.1.15)**: 🔔 PARTIAL — the building:true + poll shipped (v2.2.1.9); per-section streaming is open.

  - **Where**: webui/services/financials.py (the cold-miss kick answers `{building: true}` + the client polls) + webui/static/js/modules/20-company-charts.js (finFetchOverview/finBuildPoll).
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
  - **What changes**: externalize the JS modules' strings via `window.I18N` OR document pt-BR as the content language.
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

> [v2.2.2.2] The registers, RESTRUCTURED (the user's report: "is a
> mess, no space, i see a blob of letters and sentences, really hard
> to read, organize it better so i can see what shipped what still
> open, results, etc"). One entry per round — every entry answers the
> same three questions in the same shape: **Shipped** (bullets), the
> round's own **User asks**, and **Open** (the honest remainder). The
> full engineering detail lives in each round's commit; this is the
> reader's index, not the history book.

### REVIEW-22 (v2.2.2.6) — THE FIT/CENTERING + BRASÍLIA-BOUND ROUND (the user's four asks + deepseek/openai on v2.2.2.5)

**Result**: shipped; the alignment HOLD was re-verified live (the v2.2.2.5 fixed tracks sit at identical x on header and every row — the user's four asks were the cosmetic layer on top of it, plus one REAL boot bug found under the carteira ask).

**Shipped (the user's four asks):**
- 💰/📅 — the DPA header + chip read CENTERED (nth-child(3) + the chip's own text-align), the Data ex/Data pag data at 10.5px, the ex track 66→58px, and the tail owns a 44px MINIMUM (the review's P3: the last track could collapse to 0 at a 2-column width and "Data pag." vanished — now it never does, and every header label carries its own full-text title).
- 🏢 — the Reg. data + label CENTERED (the count sat flush-right under a left label), the Semana data at 10.5px (the fit ask — dd/mm/aa fits the 52px track), the compact pill on EVERY alert row (the review's P2: a 6-char ticker clipped the 52px track at the default 11px/8px pill).
- Mensal (one home, every surface) — a NEGATIVE volume INVERTS the side colors (vol comprado negativo → RED, vol vendido negativo → GREEN; the positive side colors and the plain zero stay — `_side_vol_cell` owns it).
- 🕵️ carteira — the Registros th rides th-pill (the label sat adrift in a 291px auto column — width:1%+nowrap shrinks the count column under its label) + THE BOOT BUG: the deep-linked /insiders view never ran its lazy loader (renderAccountPage's list lacked the v2.2.2.2 view — an empty pane on every direct landing).

**Shipped (the two reviews' real findings):**
- openai P2 + deepseek MEDIUM (both directions) — the VLMO future bound is the BRASÍLIA calendar day now (date('now','-3 hours'); no DST since 2019): the 00h00–02h59 BRT exclusion AND the 21h00–23h59 admission are both dead; the monthly window rides the same convention; the clock-independent pin (today-BRT rides, tomorrow-BRT never) holds at any wall time.
- openai P2 — the NOT EXISTS anti-join rides the same date universe: a future-dated higher-Versao row suppresses NOTHING (the pair used to vanish entirely — the valid row dropped by the anti-join, the future one by the outer bound).
- openai P2 — the digest's partial-only 🏢 group rides whenever clusters exist OR the walk missed anything ("nenhum cluster na janela — leitura parcial (VLMO indisponível para X)" — a fully-unavailable walk never reads as a silent nothing-happened).
- openai P2 — the DDM merge's com bridge never collapses two DISTINCT same-com DDM declarations (a DDM-vs-DDM pair that disagrees on ex dates or on pay dates survives; B3-vs-DDM keeps the v2.2.2.5 convention bridge — the v2.2.2.5 pin holds).
- openai P3 — js_bundle's guard recognizes `async function` and PINS the 543-name count (the "543 pinned" wording is true now).
- openai P2 (refuted as stated, fixed as a smell) — the painel's week_br was ALREADY dd/mm/aa (no year clipping on the painel); the real residue was the same-name/two-meanings vocabulary across surfaces → week_c is the ONE compact field everywhere (SPINOFF §16).

**Adjudicated, deliberately deferred to the BraFin CI round (the fresh-clone green contract, SPINOFF §16):**
- deepseek NIT (the 3 environment-dependent failures — valuation price_source · extra not_synced · data_ex-resolve, all failing on missing local DBs since v2.2.2.3) + openai P3 (the VLMO fixed-date fixtures need a clock past 2026-10) — both become explicit skipifs/relative fixtures when the standalone's CI exists; a fix round that must stay diff-minimal doesn't guess at which DB absences each test needs.
- deepseek LOW (SCHEMA_SQL's f-string) — verified safe (two `{` in the whole file, both the intended cnpj_norm_sql substitutions).

**The spinoff-prep steps of the round:** the week_c ONE vocabulary (the painel card renamed onto it — same name, same meaning, every surface) · the view-loader-travels-with-its-view rule recorded (the boot bug's Phase-2 lesson) · SPINOFF §16 records the BraFin target (github.com/brunogcar/BraFin at D:\github\brafin — the user's heads-up; Phase 1 starts next round) · pyproject v2.2.2.6 · cache v=192/190 · the local tree's parity deletions (the orphan manifest + the retired audit script, both already gone from the user's HEAD — the zip mechanism can only add, so their deletions had never propagated back).

### REVIEW-21 (v2.2.2.5) — THE TRUE-ALIGNMENT + FIVE-REVIEWS ROUND (the user's asks + deepseek/openai/claude/minimax/mistral on v2.2.2.4)

**Result**: shipped, every finding read in the code first; the misalignment's ROOT CAUSE was the per-row auto tracks (every row is its own grid and sizes its own columns — the "header not aligned with the data" the user kept seeing on 4 surfaces).

**Shipped (the user's five asks):**
- 📅/💰/🏢/🕵️ THE TRUE ALIGNMENT — the headers AND every row ride the SAME FIXED-px tracks (cluster 52·56·34·52 + 1fr · has-ex 52·44·72·66 + 1fr), every cell ellipsizes into its own track, the tabbed space-between splay is dead; the 🏢 Registros label reads the compact "Reg." (34px); the carteira 🕵️ table's Volume th rides th-num (a left th over a right td was the skew).
- 🏢 Semana carries the YEAR back — dd/mm/aa on the card + the carteira table (the tooltip keeps dd/mm/aaaa).
- Mensal/Por-Cargo/Movimentações/carteira tables — a ZERO volume wears NO font color (the numeric vol rides every payload; _side_vol_cell decides by the value).
- 🧪 Simular — Resultado = Σ VENDAS − Σ COMPRAS (the direction flip; positive = more sold than bought), HIDDEN when the simulation doesn't carry BOTH sides (the widget + the Carteira strip).

**Shipped (the five reviews' real findings):**
- openai P2 ×4 — a failed settings GET can never wipe painel.market_alerts (the read must be .ok + an Array, or the delete aborts); one 🚫 removes ONE occurrence (identical duplicates survive); the digest's upcoming group sorts the unresolved ex AFTER the resolved ones (the com fallback used to interleave ahead); the 🏢 digest group names the SIDE (n compras/vendas) + discloses the partial VLMO read.
- openai P2 (the 400-row cap residue) — the company page's cluster pair rides the date-bounded windowed twins (the SQL owns the 90-day window; a >400-movement ticker never drops in-window records again).
- claude P2 ×2 — the DDM merge keeps record_date-only rows (event_date falls back to the com — announced-but-unscheduled rows vanished from Próximos) + the dedupe compares the COM anchors.
- minimax — the VLMO reads gain the FUTURE bound (date('now') on the window · the history · the monthly buckets — a future-dated row is never the newest trade nor a future-week cluster); the callers wear the brazil_now belt.
- deepseek — the "Data pag." fallback reads muted + its own tooltip (due_fb — no invented prefix back, the disclosure on the marker).
- mistral F2 — the "byte-for-byte" split claim reworded honestly in SPINOFF §13.1 + js_bundle.py ("apart from the documented [v2.2.2.2] hunks, 593 names, 0 lost") + js_bundle gains the no-duplicate-top-level-name guard (the split's real pin).

**The spinoff-prep steps of the round:**
- `cnpj_norm_sql` — the CNPJ normalization rides ONE builder (data_sources/cvm/_db.py); the engine's WHERE terms + the catalog's expression indexes come from the same home (the textual parity that makes the index match is now structural, not maintained by discipline).
- `_provFilterState` moved next to its only consumer (60-alerts-global → 70-carteira-page); SPINOFF §4.7 records the 284→24 collapse (the gateway/registry/investsite rows — the actual cut decisions); §13.1 records the Phase-2 walker recipe (`git show 619d6d9:scripts/spinoff_closure_audit.py`) + the orphan-manifest residue + the jinja2 count fix; the stale pointers died (requirements-webui.txt · pyproject v2.2.2.5 + the build-in-place caveat · WEBUI.md's dead REVIEW_PROMPTS link · ARCHITECTURE/ROADMAP app.js refs → modules/).
- The orphan `docs/webui/spinoff-closure.json` (rode back into the v2.2.2.4 commit) is REMOVED for good — the recorded truth stays in SPINOFF §13.1/§14.

**Considered, deliberately not taken (recorded for the next round):**
- claude P2 (the projected data-ex): `_resolve_data_ex` reads "—" when the com sits beyond the synced sessions — the honest read + the 60s re-probe (a later cotahist sync resolves it) beat an invented projected date under a TRUE label; measured on the live db: zero B3 future-com rows in the current window (the agenda rows all ship their own ex_date).
- minimax P2 (pyproject at the repo root): moving webui/pyproject.toml to the root now would change the agent repo's own tooling resolution (an unintended install target) — the move stays a Phase-3 cut step, now documented with the build-in-place caveat in the file itself.

### REVIEW-20 (v2.2.2.4) — THE DATE-SEMANTICS + ALIGNMENT + USER-UI WAVE ROUND (the review of v2.2.2.3 + the user's fix1 asks)

**Result**: shipped, each finding pinned by a regression test (painel date-semantics · vlmo overflow · governanca company-cluster honesty · the static alignment pins); the closure audit RETIRED with the round's own user ask (the script · the manifest · the per-suite gate deleted — test-only artifacts; the surviving boundary tests read the source tree directly).

**Shipped (the review of v2.2.2.3, F1–F8):**
- F1 (P1) — the 📅/💰 "Data ex" column reads the TRUE data-ex (the model's data_ex — B3 session-resolved through the engine's ONE _resolve_data_ex · the DDM's own ex_date · "—" when unresolved), never the com anchor the ex_date alias carried; the 📅 ordering rides the data-ex (com as the unresolved fallback). The painel agenda twins were the last surfaces reading the alias.
- F2 (P2) — the DDM record_date substitute is gone on every path (the cards' inline agenda twins + the engine's _merge_ddm): record_date IS the data-com (the com anchor — the "com dd/mm" read + the future window), never a data-ex; a row without ex_date reads the honest "—"; the dedupe window rides the com anchors on both sides.
- F3 (P2) — the closure gate had pinned the EDGE quartet (internal_edges · agent_only_edges joined the module counts); the round's own user ask then RETIRED the whole apparatus ("i dont want those files if they are worthless, just part of tests"): the audit script · the unversioned manifest · the per-suite gate are DELETED — the numbers stay recorded in SPINOFF §13.1/§14 and Phase 2 re-walks the closure then.
- F4 (P2) — the company page's cluster pair is the last honest-contract surface: the windowed 400-row read is the ONLY feed the sections count from — the old preview fallback (the capped 20-row read rebuilding clusters on the windowed read's error path) is gone; a failed read hides the sections (never understated, never a false cluster).
- F5 (P2) — the reverse=True sorts flipped the whole tuple (the same-week cluster rows read Z→A); the two-pass stable sort owns the ordering (tie-breakers asc, the week desc on top) on the carteira tab + the Painel 🏢 card.
- F6 (P2) — the VLMO ladder's exponent is CLAMPED (2**min(n-1, 7)): the unbounded pow overflowed the float conversion at ~1025 busy attempts — the OverflowError escaped the "never raises" contract into the read path; any rung ≥ 2⁷ already sits on the 1h ceiling, so no reachable delay changed.
- F7 (P3) — the column headers wear the rows' OWN tracks: per-shape modifier classes (cols-cluster · cols-ex) whose templates mirror the rows' track-for-track + the same column-gap/padding (the old generic template matched neither shape — the labels drifted off the cells).
- F8 (P3) — the renderer PICKS the header's shape from the rows it labels (cluster rows → the cluster tracks · ex-carrying rows → the has-ex ones).

**The user's round (U1–U4):**
- U1 — ONE column vocabulary on the two cluster surfaces (the carteira 🕵️ table rides the 🏢 card's Ticker · Lado · Registros · Semana · Volume).
- U2/U3 — the proventos-mix 🍩 pair rides ONE doughnut builder + ONE color vocabulary (the palette was born twice in the same file, one round apart).
- U4 — the fired ⚠️ alert rows click into the ticker's OWN company page (PETR4 crossed → see PETR4 — the carteira fallback the rows inherited is gone).

**The user's fix1 wave (the same v2.2.2.4 commit):**
- The 🕰️ O que mudou digest + THREE groups: 🏢 Registro de cluster (new clusters on the carteiras' companies) · 💰 Últimos proventos (dia pagamento — the payments group renamed) · 📅 Próximos proventos (dia data ex).
- 🏢 cluster widget: FITS a 2-column placement (Volume Total → Volume · compact dd/mm week · 11px volume · tighter tracks) and the volume reads GREEN on compra / RED on venda.
- 💰/📅: DATA → DATA PAG. with the DATE ALONE (no pago/com/paga words); 💰 orders by DATA EX, newest first (the old sort rode the credit date).
- ⚠️/🌐: the widget's HEADER opens ⚙️ Configurações on the matching section, and every entry carries a 🚫 delete (the price alert's DELETE by id · the market rule filtered out of painel.market_alerts by identity).
- Insiders: the Volume Mensal chart's sold bars ride NEGATIVE + the line is the CUMULATIVE running net (title/legend/description renamed — "acumulado"); the Movimentações/Mensal/Por-Cargo tables' volume columns wear the same green/red fonts; the carteira 🕵️ table matches.

### REVIEW-19 (v2.2.2.3) — THE CLOSURE-COMPLETENESS + HONEST-CLUSTER ROUND (openai on v2.2.2.2)

**Result**: shipped, each finding pinned by a regression test (vlmo 20 · painel-carteira-governanca insiders · the re-frozen closure gate); the audit's own numbers moved — the manifest re-froze at 864 closure modules (580 moving · 284 agent-root transitive) with the §4.7 direct table at 90 edges / 20 distinct modules.

**Shipped (the openai review of v2.2.2.2, F1–F8):**
- F1 (P1) — the closure audit walks the RECURSIVE closure now: relative imports resolve against the importing module's package, `from X import y` enqueues y when it is a submodule, and every discovered agent-root module gets its own imports walked (core.config's config_backend.* tree was invisible to the one-level walk). The seven BOM'd agent-root files parse (utf-8-sig).
- F2 (P2) — dynamic imports are detected at the CALL SITE: `__import__`/`importlib.import_module` (and every alias/assignment form) recognized; a literal argument resolves as a real edge, a COMPUTED argument (21 call sites — the plugin loaders) lands in computed_dynamic_imports and is never trusted; the prefix-string scan survives as advisory only.
- F3 (P2) — the VLMO index retry's cooldown ladder: busy/locked retries 60s·2ⁿ capped at 1h (never a permanent latch — the old 3-strike gave up after exactly three busy reads); readonly filesystem and half-synced schema pay one attempt per 12h; a missing db defers to the sync lifecycle (ensure_schema indexes it on the sync).
- F4 (P2) — the cluster surfaces' honest status contract: not_synced owns the sync-hint card (the carteira renderer's empty early-return reordered so the disclosures render first; the Painel card carries vlmo_not_synced), not_found is the engine's honest no-data, every other status joins the failed list.
- F5 (P2) — `_side_clusters` reads the Brasília clock (the same webui.ports seam the portfolio twin and the Painel card own).
- F6 (P2) — js_bundle.py PINS the nine modules (names, order, presence, one shared cache version — asserted at import).
- F7 (P3) — the identity card's empty name still reserves its line (min-height 24px).
- F8 (P3) — `--standalone --sync` is the explicit override (the smoke boot defaults to no-sync; the flag the v2.2.2.2 comment implied now exists).

**Shipped (the user's round):**
- U1/U2/U3 — every insider cluster surface reads NEWEST-FIRST (company twins · carteira 🕵️ · Painel 🏢 — week desc).
- U3b — the 🏢 Registro de cluster rows read FIVE columns (Ticker · Lado · Registros · Semana · Volume Total) with a header row.
- U4/U5 — the 📅/💰 proventos cards carry the DATA EX column (the 📅 card ordered por data ex, subtitle updated).
- The Macro "_DAYS is an observation cap" honesty (openai 1 — the v2.2.0.11 review, the documented route).

**Open:**
- The wheel-build-and-inspect-from-a-clean-environment step the packaging seed still owes (SPINOFF §14).

### REVIEW-18 (v2.2.1.18) — UNION-ISOLATION + FINANCIAL-PARSE + BRASILIA-BOUND + CACHE-DEDUPE + MACRO-EXTENSION

**Result**: shipped, each finding pinned by a regression test; 577 touched-suite tests green in one TZ run.

**Shipped (the openai+deepseek review of v2.2.1.17):**
- The split-chain cache's poison path — a read exception never caches for the process (deepseek HIGH 2).
- The split bound's Brasília date — `_brazil_today_iso()` owns the default path's "today" (deepseek LOW 6 / openai LOW 4).
- The directory batch's per-account union isolation — one account's failure never erases the healthy accounts' baseline (openai MED 1).
- The radar's per-ticker metric parse — `float("nan")` and "N/A" are the ticker's own miss (openai MED 2).
- The batch cache writers' deduped invalidation — one pop per resolved (engine, CNPJ) (openai LOW 3).
- deepseek HIGH 1 (the DDM data_ex "loss") pinned FALSE POSITIVE with its regression test.

**Shipped (the user's UI round):**
- 📈 KPIs macro gained TWELVE live keys (the FX majors, Cardano + Solana, the five commodities) + the ⚙️ manage families + the default's virtual migration.
- The 💼 resumo's scope select is ⭐-ONLY (no user scopes, no unstarred accounts).
- The stock-future's three market tables (rolagem · volume e OI · basis) ride side-by-side.
- The block-trading table + capability count filter to the CURRENT ticker's own lots.
- The identity card carries the icones-b3 company icon.

**Open:**
- The B3 units source (the company_info-derived composition stays — SPINOFF's own item).

### REVIEW-17 (v2.2.1.17) — THE SURGICAL REVIEW ROUND

**Result**: shipped — the openai+deepseek v2.2.1.16 review's six findings, each at its named location with its regression test.

**Shipped (the review):**
- The split-adjusted rate's FUTURE bound — an announced desdobramento never pre-adjusts `rate_adj` (openai 1, HIGH).
- The DPA-cut's eligibility rule — an announced event with a future data-com never fires a premature cut (openai 2).
- The radar's three honest states — None = legit miss · error = source failed · ok (openai 3).
- The unit composition's finite gate — NaN/±Infinity die at `_num_or_none` (openai 4).
- The batch cache writers' CNPJ-keyed memo invalidation (openai 5).
- The directory's ONE-WALK batch — `resumo_batch` shares the snapshot/quote/calendar/closes across scopes (openai 6 + the user's ~5s report).

**Shipped (the user's UI round):**
- The usuario/carteira cards' 3-column layout; the scope selects offer every user/account with the ⭐ badge and persist the pick.
- The ✕ hide's lost-update race fixed (one debounced refetch per burst).
- The macro widget's subtitle retired; the NEW BraFin logo; the FII/Busca fields wearing the main search's chrome.

**Open:**
- Every item ABOVE that reads 🔕/🔔.

### REVIEW-16 (v2.2.1.16) — THE WHOLE-ROUND REGISTER

**Result**: shipped — every fix at its named location, each with its regression test.

**Shipped (the openai+deepseek review of v2.2.1.15):**
- The baseline read's BDI universe + the deterministic same-day tie-break (openai 1, HIGH).
- `recent_sessions'` quote-universe scope + the guarded close (deepseek 2 + openai 8).
- The performance window's settled-only dates (openai 2).
- The caixa ledger's settled-only audit trail + first_date (deepseek 1).
- The KPI grid writeback's initiating-grid + live-width commit (openai 3).
- The pre-load mutations' writeback + save (openai 4).
- ONE `cleanPainelLayout()` owning every layout PUT (openai 6).
- The Extra badge's injective composite key (openai 7).
- openai 5 (the composite fit marker) retired WITH the composite itself — the user's revert.

**Shipped (the user's UI round):**
- The 📈 KPIs macro composite RETIRED (the individual cards restored); the 💼 resumo's flat six-cell grid restored.
- The ⚠️ Avisos family gained the 📊 Indicadores macro widget (the curated twelve).
- The /webui/carteira cards gained the five result/caixa reads.
- The caixa subtab dropped the ⭐ observados box.

**Shipped (the sixteen roadmap items, each with tests):** the DPA-cut ⚠️ card · the 📡 Radar de resultados · the Diário walk's dividend credit · the canonical valuation snapshot · THE P1 — the Proventos × DPA unification (the canonical event model) · the ratios paths unified · the stock-future roll calendar + rankings + basis · the rights TERP/V_right + prazo · the receipts/warrants ratio-gated reads · the batched engine-cache writes · the per-source fingerprint memo · the one-pass statements · the statements/red_flags single-flight + SWR · the DFP moeda guard.

**Open:**
- 1.660 webui tests green under both TZ — the number recorded; the standing open items live ABOVE.

### REVIEW-15 (v2.2.1.15)

**Result**: shipped — the openai+deepseek v2.2.1.14 review's seven confident findings, each with its regression test.

**Shipped (the review):**
- The resumo's stale-quote gates + the no-cutoff baseline read + the Brasília year gate.
- The caixa ledger's settled/future seam with the TWR chain's today-stop.
- The digest's degraded_book note; `recent_sessions'` own error contract; the counts' ONE-SCAN form; the n<1 empty calendar.

**Shipped (the user's UI round):**
- The 2× BraFin logo; the Trajetória do Saldo retirement; the resumo's three metric groups; the KPIs macro composite card; THE KPI GRID POSITION WRITEBACK; the macro/mercado KPI labels' unified (mês)/(ano)/(12m) style; the hidden KPIs by category; the 💼 manage subtab merged into ⭐ Carteiras.

**Shipped (the roadmap):** the item-by-item Status sweep.

**Open:** every item ABOVE that reads 🔕/🔔.

### The v2.2.1.9 round

**Shipped:**
- The COLD-MISS KICK — a first-ever financeiro visit answers `building:true` + the client polls.
- The T/F global ticker rules + the Extra-family colors (the futures' month-shade ramp, the family hues, after-hours' regular scheme).
- The per-sub Extra column sets; the triggered-only alerts card + the compact two-line rows.
- The market-rules SAVE CHAIN; the settings PUT's cookie overlay; the drawer's every-path focus restore.
- The SWR post-build fingerprint re-check + the negative-age guard; the pipeline A6 default.

**Open:** the cold-build PROGRESSIVE ANSWER (per-section streaming — the `[dados]` block above) · the batched engine-cache writes · the per-source fingerprint memo · the one-pass statements · the statements/red-flags single-flight.

### The v2.2.1.8 pipeline review

**Shipped:** the SWR payload cache · the ends-only TTM walk · the statements-only fingerprints · the ROIC manifest fix · the fingerprint re-resolution under the SWR lock · the engine-cache synchronous=OFF · the alias-index reuse · the year-ago pairing guard.

**Open:** the batched engine-cache writes · the per-source fingerprint memo · the one-pass statements · the statements/red-flags single-flight · the full-view default — plus the spinoff-organization proposals in [SPINOFF.md](SPINOFF.md).

### REVIEW-10 (v2.2.1.5)

**Shipped:** the WACC date-axis selection · the Termo T-shape fence + per-symbol dedup · the own-quote predicate · the single-suffix strip · the stable secondary tie-break · the ISIN issuer-identity fence · the bounded build-lock registry · the shared map builders · the chart empty states · the Termo composition disclosure · the Financeiro subtab split with scoped payloads.

**Open:** the canonical valuation snapshot · the Proventos × DPA unification · the currency guard + issuer policies · the recorded CI run · the sim cadence failure marker · the class-price provenance stamp (all ABOVE — several since shipped by REVIEW-16's items).

### REVIEW-8 (v2.2.1.2–1.5)

**Shipped:** the December Z month code · the futures fence's exact-root remainder · the atomic full-snapshot replace · the scan-memo freshness · the composite GROUP key · the trades read in SQL + the block-lot via fallback · the subscriptions issuer-root fence + the ISIN fallback · the sim-store integrity set · the D/E strip · the same-day tie-breaks · the own-quote predicate · the ISIN issuer-identity fence · the class-aware market cap · the B3 shares fallback · the WACC candidate-union date axis · the Termo T-shape fence + (symbol × session) dedup · the shared name/mains map builders · the bounded build-lock registry · the evolution-chart honest empty states.

**Open:** the REVIEW-6 calculation unifications (several since shipped by REVIEW-16's items).

### REVIEW-7 (v2.2.1.1)

**Shipped:** the instruments full-snapshot sync · the read-side dedup · the root-boundary fence · the fail-open Extra capability · the per-account sim store · the read-only Painel widget · the Op. icon + Preço palette · the subscriptions Classe column.

**Open:** the Extra surfaces' next layer (ABOVE).

### REVIEW-6 (v2.2.1.0) — the calculation-integrity backlog

**Shipped:** the option strikes read the FILE's own column (B6-F1) · the SGS empty+malformed-nextLink partial precedence · the sector seen-CNPJ isolation + the real 2× oversampling · the F1/F2 sim-cadence re-arms · (v2.2.1.4) the class-aware market cap + the B3 share fallback.

**Open:** the big calculation unifications — the canonical snapshot, the DCF model, the Proventos × DPA unification, the ratios unification, the issuer policies, the currency guard (several since shipped by REVIEW-16's items).
