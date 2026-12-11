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
> whole), PLUS the registrations the later rounds added, MINUS only
> what actually shipped (the recurrence atomicity audit and the
> passive-income goal's settings entry — v2.2.0/v2.2.0.1; the thesis
> notes, the índices allocation read, the income mix donut, the YTD
> pace twin, the market-alerts stale marking, the user-Caixa lanes
> and the per-⭐-carteira 🔥 heatmap card — v2.2.0.2). The user's
> edit is the
> source of truth here, not a reorganization.

## 🖥️ Painel (dashboard widgets)

- [ ] **Digest: event-ID tracking instead of day stamps** (openai's v2.1.13 review P2)
  - **Where**: the Painel's 🕰️ "O que mudou" digest.
  - **What changes**: the v2.1.13.1 round made the three groups' same-day semantics CONSISTENT (day-granularity, inclusive); the full fix tracks the event IDENTIFIERS already shown, so a same-day revisit never repeats a row (day stamps repeat by design today).
  - **Result**: "since your last visit" is exactly that — no re-announced rows within the day.

## 💼 Carteira (portfolio)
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

## [renda] — income reads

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

### v2.2.0.5 round — the OData residuals (BCB Comunicado Nº 46.468)
- [ ] **SGS OData cutover: retire the BCData fallback** (`[dados]`)
  - **Where**: data_sources/bcb/sgs/fetcher.py (the transport policy).
  - **[v2.2.0.6] the review hardening landed** (openai F1–F7 + deepseek 1/3, the combined .4/.5 review): the calendar gate reads BRASÍLIA's date (brazil_today — a UTC host no longer opens it a day early); the cache key carries the transport POLICY (a pin can never be answered by another policy's cached result); an unknown OData shape is an ERROR in every mode (never a silent not_found); a chunk-level not-found is THIS CHUNK EMPTY (only every-chunk-not-found is a missing series); the splitter's off-by-one (a k×3600+1-day window dropped its final day) is fixed + pinned; search_remote shares the suspect classifier; the wrapper unwrap honors the alias vocabulary; the not-found phrase is BCB's own (a proxy's "Service not found" stays a service error); the preflight verdicts are observations (both transports failing = FAIL) and the 15/01/2027 SOAP sunset no longer declares the BCData REST facade dead (it has NO announced sunset — this project never spoke SOAP). The cutover itself stays gated on the real service proving itself live.
  - **What changes**: once the OData service (live 15/12/2026) proves itself through the 15/01/2027 SOAP sunset, flip the auto default to OData-first permanently (drop the calendar gate) and eventually retire the legacy path the way brapi was retired.
  - **Result**: one transport, one code path — with the dual-transport months as the safety net that got there.

- [ ] **OData catalog search in the UI** (`[dados]`)
  - **Where**: the 🔄 Sincronização view (a "buscar série BCB" input) or the 🛠️ Global macros family.
  - **What changes**: the fetcher's `search_remote` (@nome over the FULL BCB catalog — thousands of series, live 15/12/2026) is agent-side only today; a UI door would let the user discover + register series (the SERIES_CATALOG is a curated 12).
  - **Result**: "which series is the exchange-rate expectation? — add it" without a Python call.

- [ ] **SGS OData: the LONGER WINDOWS and what they still enable** (`[dados]`, the v2.2.0.10 ask)
  - **Where**: webui/services/macro.py (the subtab windows) + the Macro page.
  - **[v2.2.0.10] SHIPPED**: the subtabs' row caps went 10y → ~20y (7.305 daily / 240 monthly rows; the range bar's own 20A chip slices client-side) — the backfill the ODATA fetcher ships (v2.2.0.5's sync_engine backfills a fresh DB to 20y) finally READ on the page; the Macro landing's subtitle + the Indicadores Atuais note document the window.
  - **[v2.2.0.11] SHIPPED** (the user's report: "I resynced and still don't see any difference in the data or charts"): the monthly tables follow the window now (24 → 60 rows each; the charts always carried the full data with Tudo as the default slice); every series subtab (Juros/Inflação/Câmbio/Atividade/Retorno Real) names the window its DB carries in the freshness line ("Janela SGS: dez/2006 → nov/2026 (≈20 anos)") so a backfill that landed — or didn't — is visible at a glance; sync_all logs a depth probe BEFORE fetching ("N/12 series carry a window younger than 20y — this sync fetches the full ~20-year window"); the forced path (the WebUI sync button) carries the same probe. NOTE: the resync itself only deepens the DB when the sgs source's fetch succeeds — BCB blocks some networks outright (a datacenter IP gets 403 from api.bcb.gov.br), and the LEGACY transport's own 10y-per-request cap is split into ~9.86y chunks; from 15/12/2026 the OData transport (no documented window cap) becomes the primary.
  - **What the API can still add** (the honest inventory): (a) FULL-history since each series' inception — the 20y window is the fetcher's own cap, not the BCB's (PIB nominal starts 1990, salário mínimo 1994, USD/BRL ptax 1984 — a "Tudo desde o início" read needs the cap lifted + the charts' default windows picked honestly); (b) MORE SERIES per family — the curated SERIES_CATALOG carries 12; the catalog's obvious macro neighbors (IBC-Br mensal — the activity read the PIB's quarterly lag hides, PNAD desemprego, Conta Nacional, dívida líquida do setor público, reservas internacionais) are one catalog entry + one service row each once the OData @nome search (the UI door above) picks their codes; (c) the Expectativas Focus OData twin (the Focus API has its own OData endpoint — same paging, same wrapper) for indicators the Focus tab doesn't carry yet (PIB Focus, Desemprego Focus, IGP-M Focus); (d) META-INFORMAÇÃO — the OData endpoint ships each series' own metadata (unit, last value, periodicity) — the Indicadores Atuais table's UNIDADE column could read it from the source instead of the hand-maintained literals.
  - **Result**: the Macro page documents today's 20y window; the roadmap names the next doors the API opens.

- [ ] **The residual wandering carteira flake** (`[dados]`, the v2.2.0.5 forensics — narrowed again in v2.2.0.6)
  - **Where**: tests/webui (full-suite runs under TZ=America/Sao_Paulo; ~6% of runs after v2.2.0.5 — the v2.2.0.4 baseline ran ~20%).
  - **What changes**: v2.2.0.5 killed three real classes (the reload identity is (path, mtime) on BOTH the portfolio and settings stores — 1ms-mtime filesystems share timestamps; the process-wide singletons — portfolio + settings + the proventos/perf TTL caches — now reset per test via an autouse conftest fixture; the singleton's orphaned meta-backfill threads — the forensic round caught one read-modify-writing the CURRENT test's portfolio file mid-seed, wiping just-seeded txs). [v2.2.0.6] openai F10 + mimo's theory added the ROOT GUARD: every meta worker captures its portfolio path AT SPAWN and refuses the write-back when the root moved underneath (the non-singleton orphaned-worker class is dead by construction now — a worker from a previous test can no longer write through a later test's path). What remains: a ~6% wandering failure (a carteira report answers an "empty" payload; the disk file itself carried (u1, a1, t0)) that NO instrument reproduces (35+ spied runs stay clean — the observation perturbs the timing). Next step: a forked-process bisect (pytest-forked per test) to catch the last writer without perturbing it.
  - **Result**: the suite green on every TZ run — the v2.1.15.9 determinism contract, extended to the singletons.
  - **[v2.2.0.7] mistral's fourth theory is dead too**: the fetcher's module-level `_cache` (keyed on nothing test-local — no root, no test identity) survived every determinism sweep, so a test that fetched against root A could serve root B's answer inside the 5-min TTL — order-dependent, timing-sensitive, exactly the wandering signature. `reset_transport_state()` (the door the suite's transport tests already use) now clears the cache with the probe book.

### v2.2.0.13 round — the review residuals (the openai/deepseek v2.2.0.11/.12 reviews)
- [ ] **PageGrids: the failed reset's parked saves + the pre-settings-load case** (`[ux]`, openai P1 — the G4 item's extension)
  - **Where**: PageGrids' resetLayouts (the 🛠️ Global ♻️ button) — see the v2.2.0.11 G4 item below for the ownership-generations half.
  - **What changes**: the failure snapshot restores `_layouts` but NOT `_pending`/`_dirty` — the parked mutations stay queued and invisible (the comment that says they "stay queued" is misleading: `entriesFor()` prefers `_layouts`, so they never surface in the restored grid). And a reset whose settings GET had not completed (`_preReset` null) leaves `_layouts = {}` rather than an authoritative snapshot. The transactional restore must carry the parked saves into the restored map (or flush them after) and handle the cold-load case.
  - **Result**: a failed reset loses NOTHING — neither the saved arrangement nor the edits made during the window.
- [ ] **The Macro "20 years" is a row cap, not a date window** (`[dados]`, openai 1 — the v2.2.0.11 review)
  - **Where**: webui/services/macro.py (`_DAYS = 7305`) + the freshness line.
  - **What changes**: the SGS query engine's `days` reads most-recent OBSERVATIONS (business-day series ≈ 29 years at 7.305 rows), so the "≈20 anos" label overstates the window; the honest options are an explicit date boundary (a true 20-calendar-year read) or renaming/documenting `_DAYS` as an observation cap. The freshness line (`_window_note`) also reports the FETCHED SAMPLE's bounds, not `MIN(ref_date)` from the DB — a deeper DB reads as narrower than it is.
  - **Result**: the label and the data agree — the window named is the window served.
- [ ] **The saved-grid migration's explicitly-empty destination** (`[ux]`, openai 2 — the v2.2.0.11 review)
  - **Where**: webui/services/settings.py (the Focus-split migration).
  - **What changes**: the normalizer drops a stored `tab-macro-focus_ipca: []` before the migration checks key presence, so an explicitly EMPTY layout can be overwritten by the legacy pane's copy. Preserving valid empty lists (or tracking original key presence) closes the never-overwrite contract's last edge.
  - **Result**: a user who deliberately emptied a split pane keeps it empty across the migration.
- [ ] **Browser-level tests for the panel interactions** (`[ux]`, openai — the v2.2.0.12 review's test-quality note)
  - **Where**: tests/webui (the static-asset pins' honest limit).
  - **What changes**: the new-panel assertions pin strings and ids (that is how the wrong Alerts message target and the clear-vs-in-flight race passed) — the behavioral checks (an invalid alert answering INSIDE the alerts section; 🧹 Limpar during an in-flight simulation leaving the results empty; a scope switch never painting another account's answer) are selenium-class tests the suite's httpx client cannot express. The v2.2.0.13 round fences the races in code (the generation counter + the section invalidation); the browser-level pin is the open work.
  - **Result**: the panel's interaction contracts stay pinned when they regress, not just when they ship.
- [ ] **The recorded CI test run** (`[dados]`, openai — both reviews)
  - **Where**: the repo's CI (the commit-message test counts).
  - **What changes**: both reviews note the "1.3xx passing tests, -W error under UTC and America/Sao_Paulo" claims are unverifiable from GitHub (no workflow-run records). A recorded CI job that runs `pytest tests/webui -W error` under both TZs and publishes the count makes every round's test claim independently auditable.
  - **Result**: the test count is a build artifact, not a commit-message assertion.

### v2.2.0.12 round — the honest residuals (the user's round)
- [ ] **The account-level grids manager rides the ACTIVE view only** (`[ux]`, the 🧩 door's scope)
  - **Where**: PageGrids' manager (🧩 Gerenciar Grid) on the Carteira's 🏦 account level.
  - **What changes**: the manager lists the views whose grids exist in the DOM (the page-scoped contract); the ticker page registers all four families eagerly (one shared snapshot walk), but the carteira's lazy views (🪙 Proventos → carteira:taxas, 🥧 Alocação → carteira:atribuicao) only register when their view opens. An eager registration (or a "load the pane hidden" boot) would list every view from any level.
  - **Result**: 🧩 lists the whole account level's grids without the view pilgrimage.
- [ ] **The L · 3 default vs the SAVED layouts** (`[ux]`, the honest note)
  - **Where**: PageGrids' defaults (ticker:{family}, carteira:usuarios, carteira:contas).
  - **What changes**: v2.2.0.12 changed the DEFAULT bucket to large (L · 3 cols); a user who already saved a layout (any drag/hide/resize persisted the whole view) keeps the saved widths by design — the ♻️ Restaurar padrão button (per view, in the manager) is the one-step path to the new default.
  - **Result**: no migration wipes a saved arrangement; the reset owns the default.

### v2.2.0.11 round — the review residuals (the openai/deepseek v2.2.0.10 review)
- [ ] **The G4 reset's ownership generations** (`[ux]`, openai P1 — half-shipped)
  - **Where**: PageGrids' resetLayouts (the 🛠️ Global ♻️ button).
  - **What changes**: v2.2.0.11 shipped the failure snapshot (a failed reset RESTORES the pre-reset map — the empty-map hole is dead) and the parked-save re-arm (a debounced save that fires during `_resetting` survives the window, bounded). Still open: two CONCURRENT resets need the latest to own `_resetting` (today the second wait on the first's chain — safe, but the flag is not generation-owned), and the refresh GET could carry its own token so a reset-A-refresh can never publish into a reset-B window.
  - **Result**: the reset is a transaction in every interleaving the review can name.
- [ ] **The drag's own pointer identity** (`[ux]`, deepseek 6 — verified safe today)
  - **Where**: PageGrids' drag gesture (the ⠿ grip).
  - **What changes**: the drag rides HTML5 drag-and-drop (the BROWSER owns the gesture — a stray pointerup never commits it) and the gid fence already guards the preview/commit pair; the review's ask (a pointer identity like the resize's `pid`) would only matter if the drag moved to pointer events (the touch path today rides the same dnd). Registered so a future pointer-events migration knows the fence it must carry.
  - **Result**: whichever engine the drag rides, only its OWN gesture commits.
- [ ] **The Focus split panes' behavioral browser tests** (`[dados]`, the v2.2.0.11 ask)
  - **Where**: tests/webui/test_macro.py.
  - **What changes**: the split's source pins + payload behaviorals are in the topical home; the review's remaining asks (a saved-layout E2E across the migration, a backup-restore → assets-reopen E2E) are selenium-class tests the suite's httpx client cannot express.
  - **Result**: the grid-key migration + the section-refresh contract stay pinned at the unit level; the browser-level walk is the open work.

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


## 🧮 [v2.2.1.0] REVIEW-6 — the calculation-integrity backlog

The v2.2.0.13 deep review (openai + deepseek ×2 + mistral) found a
family of numerical-integrity gaps on the COMPANY PAGES. The quick
wins shipped in v2.2.1.0 (the option strikes read the FILE's own
column — B6-F1; the SGS empty+malformed-nextLink partial precedence;
the sector seen-CNPJ isolation + the real 2× oversampling; the F1/F2
sim-cadence re-arms). The big calculation unifications stay open —
they need shared-engine moves, not service-layer patches:

- `[mercado]` **Class-aware market cap** (PETR4 understated ~4,4% — one
  class's close × the ON+PN issuer total; the `shares_at(company,
  date, "on"/"pn")` class lane exists and no valuation path asks for
  it) — `MarketCap = Preço_ON × Shares_ON + Preço_PN × Shares_PN`, an
  ENGINE (`market_cap_at`), consumed by every multiple (the identity
  card, P/L, P/VPA, EV/EBITDA).
- `[mercado]` **The B3 `company_info` share fallback is unreachable**
  (shares.py returns None on an empty CNPJ BEFORE the ticker-keyed
  fallback — a fresh install blanks every per-share read although the
  count sits in the B3 DB).
- `[mercado]` **One canonical valuation snapshot** — manual ratios use
  B3-trades-then-COTAHIST; the registry uses COTAHIST; the same
  response can mix two price timestamps. Build {price, price_source,
  price_date, shares_date, market_cap, enterprise_value} once; every
  multiple consumes it. Add the SESSION STAMP on the company page's
  numbers ("fechamento: 29/06/2026").
- `[mercado]` **DCF — one model, not two** — the headline TTM-FCF DCF
  and the sensitivity table's normalized 5Y-median Base scenario can
  legitimately disagree today; make the normalized model canonical (or
  label the two explicitly: "TTM DCF" vs "FCF Normalizado").
- `[mercado]` **Proventos × DPA engine unification** — THE P1: data com
  vs data ex semantics (B3's lastDatePriorEx is the DATA COM; the
  ex-date is the NEXT session; the yield-at-ex reference close reads
  the com's close), split-adjusted DPA (the engine sums raw rates; the
  service adjusts), UNIT ON+PN aggregation (the engine takes max(); the
  service combines — TAEE11 reads half), and the gross-vs-net JCP
  disclosure (company page gross; Carteira net of 15% IRRF — label
  both). One corporate-actions engine (splits + data-com/ex + class
  selection) consumed by Proventos, Valuation DPA/DY and the Carteira.
- `[mercado]` **CompanyService.ratios vs ValuationService._ratios** —
  the header and the Valuation tab can show different P/L for the same
  company (the direct `compute_all_ratios` call vs the ratios mode);
  route both through the mode.
- `[mercado]` **Bank/FII/BDR valuation policies** — suppress
  corporate EV/EBITDA for banks (P/B, ROE, NIM, cost-to-income instead);
  a dedicated FII model (FNET: FFO/AFFO, P/VP, vacancy, CRI exposure);
  BDR — link the underlying + the sibling BDR classes (Ativos
  relacionados) and never run BR DFP formulas on a foreign issuer.
- `[dados]` **The DFP `moeda` column** — persisted at sync, ignored by
  the earnings engine (every row is REAL today, but a USD filer would
  divide by a BRL close with no guard anywhere).
- `[painel]` **Simulator niceties** — separate before/after completeness
  (a sold-out ticker's after-value is computable even when the before
  book missed its price), a staleness marker on a silently-failed
  cadence tick, and the home-widget vs panel cadence arbitration (two
  concurrent 30s POSTs when both surfaces stand — cosmetic).

## 🧮 [v2.2.1.1] REVIEW-7 — the v2.2.1.0 review backlog (deepseek + openai)

The v2.2.1.0 review round (two full LLM reviews on f9cf5bb) confirmed
the honest-visibility architecture and named the next layer. The
quick wins shipped in v2.2.1.1: the instruments full-snapshot sync
(the doubled/tripled catalog rows — the root cause of every inflated
Extra table), the read-side dedup + the probed columns (ISIN · Asst ·
TradgStartDt · TradgEndDt), the root-boundary fence (PETRAB1 never
rides PETR4), the fail-open Extra capability (a missing/locked DB
keeps the tab), the 100× `_money_br` strike read, the strike
migration retry-after-commit, the yellow-at-50% goal-gradient
milestone, the per-account sim store (rows + the whole saved result),
the read-only Painel widget, the Op. icon column, the Preço color
scheme, and the subscriptions Classe column + dedup. Still open:

### The company-pages calculation backlog (carried, still P1)
- `ercado]` **Class-aware market cap** — the `market_cap_at` engine
  (ON×total understates PETR4 ~4,4%); ship FIRST (every multiple
  inherits the error; the canonical-snapshot fix would standardize
  the wrong number if it lands before this).
- `ercado]` **The unreachable B3 `company_info` share fallback** —
  `shares_at()` returns None on an empty CNPJ before the
  ticker-keyed fallback (a fresh install blanks LPA/VPA/P-L).
- `ercado]` **The canonical valuation snapshot** — one price basis per
  response ({price, price_source, price_date, shares_date,
  market_cap, enterprise_value}); the header, the manual ratios and
  the registry each own a price path today.
- `ercado]` **Proventos × DPA unification** — data com/ex, the
  split-adjusted DPA, UNIT ON+PN aggregation, the gross-vs-net JCP
  labels, and the TTM date-basis choice (last_date_prior vs payment
  — one documented canonical DPA).
- `ercado]` **DCF split** — normalized FCF as the headline + the
  sensitivity Base (one number), TTM as the labeled fallback.
- `ercado]` **Bank/FII/BDR policies** + **the DFP currency guard**
  (MOEDA/ESCALA_MOEDA persisted but never read — the prerequisite for
  any BDR fundamentals).

### The Extra surfaces' next layer (round 3 — the user's own words:
"i first want to see how you implement those, then i will give my
ideas" — the catalog read now works; these need new data joins)
- `[extra]` **Stock Future — the market read beyond the catalog**: the
  roll calendar (maturity × Último), volume/OI rankings (trades.db
  daily + the derivatives.db open-position table — the user named
  both), and basis vs spot (future − spot, annualized; honest "—" when
  the spot close is missing).
- `[extra]` **Rights — the theoretical value**: TERP = (P + r·S)/(1+r)
  and V_right = (P − S)/(1+r) off the subscriptions table's own
  ratio/price (a REFERENCE read, labeled as such), the deadline
  countdown (prazo final − hoje), and the arbitrage vs the underlying.
- `[extra]` **Receipts — the conversion read**: premium/desconto vs
  the underlying only when a conversion ratio is confirmed (a missing
  ratio reads "—", never an assumed 1:1).
- `[extra]` **Warrants — moneyness**: spot − strike, intrinsic vs
  market, the premium over intrinsic (the conversion/multiplier
  resolution first — never assume 1:1).
- `[tickers]` **The Extra family's ranking cards** — the other
  families' own shape (próximos vencimentos, maior volume, maior OI)
  once the market reads land; the counts already answer.
- `[tickers]` **The instrument-family registry** — the SctyCtgyNm
  taxonomy as ONE registry (22 categories; TERM/BDI-26 and the
  RENDA FIXA family are the real gaps; OPTION ON INDEX belongs to
  Opções; FX/forward families belong to a market-wide derivatives
  area, never a company page).

### The simulator's evolution (both reviews' proposals — the
user's own ask: "ask the other llms tips and suggestions to improve
the simulation")
- `[sim]` **Transaction costs** — an optional execution-cost profile
  (corretagem, emolumentos, ISS, spread/slippage, day-trade vs
  swing); keep the fee-free read as the default comparison. The
  replay engine's algebra is feeless by contract today.
- `[sim]` **Cash balance + the honest Patrimônio** — the KPI is the
  POSITIONS' market value, not total wealth; either rename (Valor das
  posições) or carry opening cash through buys/sells (caixa antes →
  depois, alocação, capital comprometido).
- `[sim]` **Short-covering breakdown** — a covering buy over a short
  shows qty_closed + realized-on-cover vs qty_opened (the legs
  exist in the engine; the row blends them today).
- `[sim]` **Date-aware prices** — a reference date/session per run
  (price-by-date lookup + the provenance label: ao vivo · último
  fechamento · informado); never present a stale EOD price as a
  current quote.
- `[sim]` **Per-row notes** + **the shareable link** — notes stay in
  the scenario; the URL encodes only the hypothetical trades (no
  account ids, no positions).
- `[sim]` **Scenario comparison + multi-day timelines** — the big
  evolutions (a sequence engine with cash/dividends/splits), kept
  separate from the lightweight what-if.
- `[sim]` **The honesty fences** — separate before/after completeness
  (the after-book is computable when only the before side missed a
  price), a visible staleness marker when a cadence tick fails, and
  the two-surface cadence arbitration.

## 🧮 [v2.2.1.2] REVIEW-8 — the v2.2.1.1 review round (deepseek + openai)

The v2.2.1.1 review round (on 495856fa) confirmed the full-snapshot
repair and the per-account store, and named the gaps. Shipped in
v2.2.1.2: the December **Z** month code (the user's own B3 table —
`ABEVOZ26` failed the fence), the futures fence's exact-root
**remainder** (a PETROOQ26 rode issuer PETR on the raw startswith),
the D/E suffixes in `_norm_root` (a rights ticker's own `D` —
`PETR4D` — never normalized), the currency thousands rule
(`"1.234"` → 1234 — the numeric-first parse read it 1.234), the
**atomic** full-snapshot replace (a Final non-empty file required
before any DELETE; DELETE+INSERT in ONE transaction with rollback),
the scan-memo freshness (TTL 300s + the instruments mtime — a sync
re-answers, never waits a restart), the `_CAPS_MEMO` data-root
signature, the strike-migration retry **cooldown** (a locked DB no
longer taxes every options query), the composite GROUP key
(TckrSymb+SgmtNm+MktNm — a ticker with two honest listings keeps
both), the trades read moved into SQL (MAX(RptDt) join) + the
block-lot **via** fallback (the ativo-objeto's price, tooltiped as
such) + the pregão date on every quote, the subscriptions issuer-root
fence + the **ISIN-family fallback** (the user's vanished BBDC
histórico — events keyed by their class ISINs answer when the ticker
path finds nothing), and the sim-store integrity set (the rows
fingerprint + the desatualizado badge, the result schema fence, the
request-time rows snapshot, the 20-cap at the ➕, the cross-tab
storage reload, the migration that preserves both v1 sets, and the
before/after completeness split). **[v2.2.1.4]** the review-9 round
closed the remaining fences: the D/E strip joined the via fallback
(`rstrip("FMQDE")`), the same-day trades tie-break is the biggest
NtlFinVol, the complete-row GROUP key (a row differing in ISIN/strike
never collapses), the own-quote predicate (a via/all-null quote
doesn't count as negotiated), the ISIN-family fallback's shape fence
(12-char well-formed ISINs only), the after-hours probe lost its
LIMIT-before-fence, the class-aware market cap (ON × preço(ON) +
PN × preço(PN), fail-open), the B3 shares fallback reads by TICKER
without a CNPJ, and the sim-store's concurrency set (the in-flight
commit fingerprint, the legacy-no-fp stale rule, the cross-tab
storage invalidation of both hosts' pending work). Still open:

### The company-pages calculation backlog (carried P1s — two shipped
### in v2.2.1.4)
- `[mercado]` ~~**Class-aware market cap**~~ — **[v2.2.1.4] SHIPPED**
  (the header's card now weights ON × preço(ON) + PN × preço(PN)
  through the FRE class lanes, fail-open to total × page price; the
  multiples still ride their own paths until the canonical snapshot
  lands).
- `[mercado]` ~~**The unreachable B3 `company_info` share fallback**~~
  — **[v2.2.1.4] SHIPPED** (an empty CNPJ degrades to the B3
  ticker-keyed read instead of None; a fresh install keeps LPA/VPA).
- `[mercado]` **The canonical valuation snapshot** — one price basis per
  response ({price, price_source, price_date, shares_date,
  market_cap, enterprise_value}); the header, the manual ratios and
  the registry each own a price path today.
- `[mercado]` **Proventos × DPA unification** — data com/ex, the
  split-adjusted DPA, UNIT ON+PN aggregation, the gross-vs-net JCP
  labels, and the TTM date-basis choice (last_date_prior vs payment
  — one documented canonical DPA).
- `[mercado]` **DCF split** — normalized FCF as the headline + the
  sensitivity Base (one number), TTM as the labeled fallback.
- `[mercado]` **Bank/FII/BDR policies** + **the DFP currency guard**
  (MOEDA/ESCALA_MOEDA persisted but never read — the prerequisite for
  any BDR fundamentals).

### The Extra surfaces' next layer (carried — the reads above are
still the next layer; the catalog + trades.db join now works)
- `[extra]` **Stock Future — the market read beyond the catalog**: the
  roll calendar (maturity × Último), volume/OI rankings (trades.db
  daily + the derivatives.db open-position table), and basis vs spot
  (future − spot, annualized; honest "—" when the spot close is
  missing). The open interest needs the DerivativesOpenPosition
  source (FinInstrmQty/TradQty are traded, not open).
- `[extra]` **Rights — the theoretical value**: TERP = (P + r·S)/(1+r)
  and V_right = (P − S)/(1+r) off the subscriptions table's own
  ratio/price (a REFERENCE read, labeled as such — the r× factor
  distinction the review named), the deadline countdown, and the
  arbitrage vs the underlying.
- `[extra]` **Receipts — the conversion read** (the ratio is
  mandatory; a missing ratio reads "—", never an assumed 1:1) ·
  **Warrants — moneyness** (spot − strike, intrinsic vs market, the
  premium over intrinsic; the conversion multiplier first).
- `[extra]` **The instrument-family registry** — the SctyCtgyNm
  taxonomy as ONE registry (22 categories; TERM/BDI-26 and the RENDA
  FIXA family are the real gaps; OPTION ON INDEX belongs to Opções;
  FX/forward families belong to a market-wide derivatives area).
  **[v2.2.1.3] partial**: the company Extra now owns a 🧮 **Termo**
  subtab (derivatives.db — EQUITY FORWARD: the term book per class,
  OI · quantidade · valor · preço/ação + the per-session history)
  and a 🌙 **After Hours** subtab (after_hours.db — the post-market
  session's negócios per class); the registry itself (one routing
  table for every family) stays open.
- `[tickers]` **The Extra family's ranking cards** — próximos
  vencimentos, maior volume, maior OI (once the OI read lands).

### The simulator's evolution (carried — the integrity set shipped;
these remain)
- `[sim]` **Transaction costs** — an optional execution-cost profile
  (corretagem, emolumentos, ISS, spread/slippage, day-trade vs
  swing); keep the fee-free read as the default comparison.
- `[sim]` **Cash balance + the honest Patrimônio** — rename (Valor das
  posições) or carry opening cash through buys/sells (caixa antes →
  depois, alocação, capital comprometido).
- `[sim]` **Short-covering breakdown** — a covering buy over a short
  shows qty_closed + realized-on-cover vs qty_opened.
- `[sim]` **Date-aware prices** — a reference date/session per run +
  the provenance label (ao vivo · último fechamento · informado).
- `[sim]` **Per-row notes** + **the shareable link** (the URL encodes
  only the hypothetical trades) · **Scenario comparison** (A/B
  against the same snapshot) · **multi-day timelines** (the separate
  sequence engine).
- `[sim]` **The two-surface cadence arbitration** — the cross-tab
  store reload shipped; the single-cadence arbitration (one timer per
  store slot, not per surface) remains.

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
