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

(v2.2.1.5 closed this family's open items: the cash ledger's implicit-
fill drill-down (data × conta × valor, one click deep) and the
saldo sparkline beside the movements table — both shipped.)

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
sim-cadence re-arms). v2.2.1.4 shipped the class-aware market cap and
the B3 share fallback. The big calculation unifications stay open —
they need shared-engine moves, not service-layer patches:

- `[mercado]` **One canonical valuation snapshot**
  - **Where**: company pages — the header card, the Valuation tab's
    manual ratios and the metric registry (three separate price paths
    today; a dual-class header already reads ON/PN closes while the
    multiples still ride their own price × total shares).
  - **What changes**: build ONE `{price, price_source, price_date,
    shares_date, market_cap, enterprise_value}` block per response
    (a snapshot resolver in `skills/cvm/calculations/`), and make the
    header, the manual ratios and the registry consume it; add the
    session stamp ("fechamento: 29/06/2026") on the company page's
    numbers.
  - **Result**: the market cap, P/L, P/VPA and EV/EBITDA on one page
    are mutually consistent — same price, same date, same share
    count, visibly stamped.
- `[mercado]` **DCF — one model, not two**
  - **Where**: company → Valuation → Valor Intrínseco (the headline
    DCF card vs the sensitivity table's Base scenario).
  - **What changes**: make the normalized 5Y-median FCF model the
    canonical headline AND the sensitivity Base (one number), with
    the TTM-FCF read as a labeled fallback; today the two can
    legitimately disagree on the same card.
  - **Result**: the headline DCF and the table's Base column agree by
    construction; the label names which model the number rides.
- `[mercado]` **Proventos × DPA engine unification** — THE P1
  - **Where**: the Proventos tab, the Valuation DPA/DY reads and the
    Carteira's proventos credit (three consumers of the same
    corporate-actions data, each with its own date semantics and
    class selection).
  - **What changes**: one normalized event model in the dividends
    engine — separate DATA COM (`last_date_prior`), DATA EX (the next
    B3 session, calendar-resolved) and PAGAMENTO fields;
    split-adjusted DPA on a current-share basis; UNIT aggregation by
    the real ON+PN composition (not max()); gross-vs-net JCP labeled
    on both surfaces; the TTM basis documented once.
  - **Result**: the company page, the Valuation yield and the
    Carteira credit read the SAME event the SAME way — a TAEE11 unit
    yield stops reading half, a split stops deflating history, the
    JCP tooltip says which of bruto/líquido it shows.
- `[mercado]` **CompanyService.ratios vs ValuationService._ratios**
  - **Where**: the company header card vs the Valuation tab (two
    `compute_all_ratios` call paths with different inputs).
  - **What changes**: route both through the registry's ratios mode
    (the same price/shares basis the canonical snapshot will carry).
  - **Result**: the header's P/L and the Valuation tab's P/L are one
    number for one company on one day.
- `[mercado]` **Bank/FII/BDR valuation policies**
  - **Where**: company → Valuation (every ratio surface), gated by an
    issuer-classification policy field on the payload.
  - **What changes**: a policy registry — banks read P/BV · ROE ·
    NIM · cost-to-income (no corporate EV/EBITDA/net-debt);
    FIIs read P/VP · DY · NAV · vacancy (FNET when synced); BDRs link
    the underlying + sibling classes and never run BR DFP formulas
    on a foreign issuer.
  - **Result**: a bank's page stops showing an EV/EBITDA that is a
    category error; the FII's page answers its own question set.
- `[dados]` **The DFP `moeda` currency guard**
  - **Where**: the financial calculation pipeline
    (`skills/cvm/financials/` fetchers + the shared normalization
    layer) — `ESCALA_MOEDA` is already applied, `MOEDA` is not
    interpreted.
  - **What changes**: a normalized financial amount carrying
    `{raw_value, currency, scale, normalized_value}` — REAL applies
    the scale; a foreign currency converts under a documented FX
    policy (closing rate for BPA/BPP, period-average for DRE/DFC);
    an unknown currency or missing FX reads "—", never a silent BRL
    assumption.
  - **Result**: a USD-denominated DFP never divides by a BRL close
    invisibly — the BDR fundamentals prerequisite.
- `[painel]` **Simulator niceties**
  - **Where**: 🧪 Simular — the Carteira's section and the Painel
    widget.
  - **What changes**: separate before/after completeness (a sold-out
    ticker's after-value computes even when the before book missed
    its price); a visible staleness marker when a cadence tick fails
    (v2.2.1.5's shared per-slot coordinator shipped the single-timer
    arbitration — the remaining ask is the failure marker).
  - **Result**: the what-if answers everything it can, and says when
    it couldn't.

## 🧮 [v2.2.1.1] REVIEW-7 — the v2.2.1.0 review backlog

The v2.2.1.0 review round confirmed the honest-visibility architecture
and named the next layer; the quick wins shipped in v2.2.1.1 (the
instruments full-snapshot sync, the read-side dedup, the root-boundary
fence, the fail-open Extra capability, the per-account sim store, the
read-only Painel widget, the Op. icon + Preço palette, the subscriptions
Classe column). Still open:

### The Extra surfaces' next layer (round 3 — the user's own words:
"i first want to see how you implement those, then i will give my
ideas" — the catalog read now works; these need new data joins)
- `[extra]` **Stock Future — the market read beyond the catalog**
  - **Where**: company → 🧩 Extra → 📈 Stock Futures (and the Ticker
    Extra twin) — today the catalog + trades.db daily read answer;
    the position book does not.
  - **What changes**: the roll calendar (maturity × Último), the
    volume/OI rankings (trades.db daily + the DerivativesOpenPosition
    open-position table — FinInstrmQty/TradQty are traded, not open),
    and basis vs spot (future − spot, annualized; honest "—" when
    the spot close is missing).
  - **Result**: the futures family answers trader questions — what
    rolls, what carries the book, what the basis is — not just what
    exists.
- `[extra]` **Rights — the theoretical value**
  - **Where**: company → 🧩 Extra → 🔖 Rights (the subscriptions read).
  - **What changes**: TERP = (P + r·S)/(1+r) and V_right = (P − S)/(1+r)
    off the subscriptions table's own ratio/price (a REFERENCE read,
    labeled as such — the r× factor distinction), the deadline
    countdown (prazo final − hoje), and the arbitrage vs the
    underlying.
  - **Result**: the rights family reads as a decision (subscribe,
    sell, ignore), not a listing.
- `[extra]` **Receipts — the conversion read · Warrants — moneyness**
  - **Where**: company → 🧩 Extra → the receipts and warrants subtabs.
  - **What changes**: receipts read premium/desconto vs the
    underlying ONLY when a conversion ratio is confirmed (a missing
    ratio reads "—", never an assumed 1:1); warrants read spot −
    strike, intrinsic vs market, and the premium over intrinsic
    (the conversion/multiplier resolution first).
  - **Result**: each instrument family's own economics, honestly
    gated on the data that exists.
- `[tickers]` **The Extra family's ranking cards**
  - **Where**: 🏷️ Ticker → Extra (the market-wide families).
  - **What changes**: the other families' own shape — próximos
    vencimentos, maior volume, maior OI — once the market reads land.
  - **Result**: the family's headline answers in three cards, not a
    table pilgrimage.
- `[tickers]` **The instrument-family registry**
  - **Where**: a routing table for every SctyCtgyNm family (22
    categories; TERM/BDI-26 and the RENDA FIXA family are the real
    gaps; OPTION ON INDEX belongs to Opções; FX/forward families
    belong to a market-wide derivatives area, never a company page).
  - **What changes**: one registry entry per family naming its home
    surface, its fence and its reader (the Termo/After-Hours subtabs
    shipped under this contract).
  - **Result**: a new family lands in one place with its data source
    and its honest empty state — no per-page improvisation.

### The simulator's evolution (the integrity set shipped in
### v2.2.1.2–v2.2.1.5; these remain)
- `[sim]` **Transaction costs**
  - **Where**: 🧪 Simular (the Carteira's section) — an optional
    execution-cost profile beside the fee-free default.
  - **What changes**: corretagem, emolumentos, ISS, spread/slippage,
    day-trade vs swing — an opt-in cost profile the replay engine
    applies; the fee-free read stays the default comparison.
  - **Result**: "what would this ACTUALLY cost me" beside the
    frictionless what-if.
- `[sim]` **Cash balance + the honest Patrimônio**
  - **Where**: 🧪 Simular's KPI strip.
  - **What changes**: either rename the wealth KPI (Valor das
    posições) or carry opening cash through the buys/sells (caixa
    antes → depois, alocação, capital comprometido).
  - **Result**: the KPI names exactly what it measures.
- `[sim]` **Short-covering breakdown**
  - **Where**: 🧪 Simular's per-trade table (a covering buy over a
    short).
  - **What changes**: the row splits qty_closed + realized-on-cover
    vs qty_opened (the legs exist in the engine; the row blends them
    today).
  - **Result**: a covering buy reads as the close it is.
- `[sim]` **Date-aware prices**
  - **Where**: 🧪 Simular's price inputs.
  - **What changes**: a reference date/session per run + the
    provenance label (ao vivo · último fechamento · informado).
  - **Result**: a stale EOD price never presents as a current quote.
- `[sim]` **Per-row notes + the shareable link**
  - **Where**: 🧪 Simular's rows; the URL.
  - **What changes**: notes stay in the scenario; the URL encodes
    only the hypothetical trades (no account ids, no positions).
  - **Result**: a what-if you can send someone.
- `[sim]` **Scenario comparison + multi-day timelines**
  - **Where**: 🧪 Simular — the big evolutions, kept separate from
    the lightweight what-if.
  - **What changes**: A/B scenarios against the same snapshot; a
    sequence engine with cash/dividends/splits.
  - **Result**: the what-if grows into a planner without losing the
    quick answer.

## 🧮 [v2.2.1.2] REVIEW-8 — the v2.2.1.1 review round

The v2.2.1.1 review round confirmed the full-snapshot repair and the
per-account store. Shipped across v2.2.1.2–v2.2.1.5: the December Z
month code, the futures fence's exact-root remainder, the atomic
full-snapshot replace, the scan-memo freshness, the composite GROUP
key, the trades read in SQL + the block-lot via fallback, the
subscriptions issuer-root fence + the ISIN fallback, the sim-store
integrity set (rows fingerprint, stale badge, request-time snapshot,
20-cap, cross-tab reload, the v2.2.1.4 concurrency fences and the
v2.2.1.5 shared per-slot cadence coordinator), the D/E strip, the
same-day tie-breaks, the own-quote predicate, the ISIN issuer-identity
fence (catalog-based), the class-aware market cap, the B3 shares
fallback by ticker, the WACC candidate-union date axis, the Termo
T-shape fence + (symbol × session) dedup, the shared name/mains map
builders, the bounded build-lock registry, and the evolution-chart
honest empty states. Still open: the REVIEW-6 calculation unifications
above.

## 🧮 [v2.2.1.5] REVIEW-10 — the v2.2.1.4 review round (openai + deepseek)

The two LLM reviews on 5f98bd74 (the upload of this round) confirmed
the Financeiro perf architecture and named the residuals. The quick
fixes shipped in v2.2.1.5 (the WACC date-axis selection — the candidate
union replaces the 14-day calendar walk; the Termo T-shape fence + the
per-symbol dedup; the own-quote predicate requiring a real field; the
single-suffix strip; the stable secondary tie-break; the ISIN
issuer-identity fence via the catalog; the bounded build-lock
registry; the shared map builders; the chart empty states; the Termo
composition disclosure; the Financeiro subtab split with scoped
payloads). Still open, in the reviewers' own priority order:

- `[mercado]` **The canonical valuation snapshot** (reviewers'
  #1-3) — the header's class-aware market cap and the multiples'
  own paths still answer two price/shares bases on one page. See the
  REVIEW-6 item above.
- `[mercado]` **Proventos × DPA unification** — unchanged; the
  review's #4 (see REVIEW-6).
- `[mercado]` **The DFP currency guard + Bank/FII/BDR policies** —
  the review's #5/#6 (see REVIEW-6); ESCALA_MOEDA is read, MOEDA is
  not — the guard must respect the BPA/BPP closing-rate vs
  DRE/DFC period-average distinction.
- `[dados]` **The recorded CI test run** — the "N passing under both
  TZs" claims remain commit-message assertions (the v2.2.0.13 item
  stands; a workflow-run artifact makes the count auditable).
- `[painel]` **The simulator cadence's failure marker** — the
  single-timer arbitration shipped (one timer per store slot, both
  surfaces subscribe); the visible staleness state on a failed tick
  is the remaining nicety (see REVIEW-6's simulator item).
- `[mercado]` **The class-price provenance stamp** — the sibling
  class prices fall back to the previous close (correct), but the
  two classes can carry different last-trade dates; the future
  canonical snapshot should expose that rather than implying one
  shared session.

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
