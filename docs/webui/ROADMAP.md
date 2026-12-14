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

- **Status (v2.2.1.15)** — [v2.2.1.15] the ITEM-BY-ITEM read: every
  item now opens with where it stands at this round — ✅ shipped (with
  the rounds that built it), 🔕 open, 🔔 partial (the shipped half
  named), 📖 documented/registered by design. The claims were read at
  their named locations before the sweep (the v2.2.1.14 pattern).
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

- [ ] **DPA-cut flag on held tickers** (mistral's proposal 3) `[painel]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — gated on the Proventos × DPA unification (the P1 below), by its own dependency line.

  - **Where**: the Painel's ⚠️ Alertas de preço family (a new rule alongside the price alerts).
  - **What changes**: an alert when a held ticker's latest dividend-per-share payment lands more than X% below its trailing 4-event average — "seu pagador cortou o dividendo". For an income investor a cut is THE event; today you only notice by seeing the value chip turn redder.
  - **Result**: a dividend cut by any payer in your book shows up as an alert — visible the day it is announced, not when a chart drifts down.
  - **Dependency**: build AFTER the split-adjusted DPA chain (the Proventos × DPA unification in `[mercado]`) — otherwise every stock split would fire a false "cut".

- [ ] **Radar de resultados e surpresas** (openai's v2.1.7 review, ~80–85% reuse) `[painel]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration.

  - **Where**: the Painel (an alert card) + the company page's Resultados section.
  - **What changes**: each new ITR/DFP filing (quarterly/annual statement) auto-compared against the previous one: revenue and margin deltas, red flags triggered or resolved, dividend announcements that follow results.
  - **Result**: a company publishing results moves the numbers across your whole book the day the filing lands — not when you happen to open that page.

## [renda] — income reads

- [ ] **DPA-cut unit-composition residual** (deepseek 2 residual, v2.1.14) `[renda]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — rides the same Proventos × DPA unification.

  - **Where**: the 📊 Renda projetada 12m card + proventos reads for UNIT tickers (…11).
  - **What changes**: unit tickers (like TAEE11/KLBN11) combine an ON + a PN share. The projection today combines the two class rates assuming a 1+1 composition — units made of 1 ON + 2 PN still read about one PN-rate short, because the B3 table that says each unit's real composition is not synced.
  - **Result**: the yield on unit tickers reads within one class-rate of the truth; syncing the composition source closes the rest.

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

- [ ] **The Diário walk's dividend credits** (the intraday patrimônio is price-only — registered v2.2.0) `[caixa]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched. (v2.2.1.15 shipped the caixa ledger's own settled/future seam — a movement dated after today no longer touches today's balance, lanes or TWR chain — openai 3; this intraday item is a different surface.)

  - **Where**: Carteira → 📈 Evolução → LIVE → 📅 Diário (the intraday wealth curve).
  - **What changes**: the intraday walk marks quantity × live price. A dividend whose pay-date falls inside the session doesn't land intraday (the day's credit rides the 💰 Caixa walk instead, not the patrimônio curve). Honest by omission today — a session pay-date would make the walk step once; the design deserves its own round.
  - **Result**: a pay-date during market hours shows on the intraday wealth curve the moment it settles.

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

- [ ] **One canonical valuation snapshot** (REVIEW-6 + the v2.2.1.5 reviewers' #1-3) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the REVIEW-6 unification queue's head item.

  - **Where**: company pages — the header card, the Valuation tab's manual ratios and the metric registry (three separate price paths today; a dual-class header already reads ON/PN closes while the multiples still ride their own price × total shares).
  - **What changes**: build ONE `{price, price_source, price_date, shares_date, market_cap, enterprise_value}` block per response (a snapshot resolver in `skills/cvm/calculations/`) and make the header, the manual ratios and the registry consume it; add the session stamp ("fechamento: 29/06/2026") on the company page's numbers. The sibling class prices fall back to the previous close (correct), but the two classes can carry different last-trade dates — the snapshot should expose that rather than implying one shared session.
  - **Result**: the market cap, P/L, P/VPA and EV/EBITDA on one page are mutually consistent — same price, same date, same share count, visibly stamped.

- [ ] **DCF — one model, not two** (REVIEW-6) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: company → Valuation → Valor Intrínseco (the headline DCF card vs the sensitivity table's Base scenario).
  - **What changes**: make the normalized 5Y-median FCF model the canonical headline AND the sensitivity table's Base (one number), with the TTM-FCF read as a labeled fallback; today the two can legitimately disagree on the same card.
  - **Result**: the headline DCF and the table's Base column agree by construction; the label names which model the number rides.

- [ ] **Proventos × DPA engine unification — THE P1** (REVIEW-6 + the v2.2.1.5 review's #4) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the round queue's P1 gate (the DPA-cut items above depend on it).

  - **Where**: the Proventos tab, the Valuation DPA/DY reads and the Carteira's proventos credit — three consumers of the same corporate-actions data, each with its own date semantics and class selection.
  - **What changes**: one normalized event model in the dividends engine — separate DATA COM (`last_date_prior`), DATA EX (the next B3 session, calendar-resolved) and PAGAMENTO fields; split-adjusted DPA on a current-share basis; UNIT aggregation by the real ON+PN composition (not max()); gross-vs-net JCP labeled on both surfaces; the TTM basis documented once.
  - **Result**: the company page, the Valuation yield and the Carteira credit read the SAME event the SAME way — a TAEE11 unit yield stops reading half, a split stops deflating history, the JCP tooltip says which of bruto/líquido it shows.

- [ ] **CompanyService.ratios vs ValuationService._ratios** (REVIEW-6) `[mercado]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — rides the canonical snapshot.

  - **Where**: the company header card vs the Valuation tab (two `compute_all_ratios` call paths with different inputs).
  - **What changes**: route both through the registry's ratios mode (the same price/shares basis the canonical snapshot will carry).
  - **Result**: the header's P/L and the Valuation tab's P/L are one number for one company on one day.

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

- [ ] **Stock Future — the market read beyond the catalog** (round 3) `[extra]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — untouched since registration.

  - **Where**: company → 🧩 Extra → 📈 Stock Futures (and the 🏷️ Ticker Extra twin) — today the catalog + trades.db daily read answer; the position book does not.
  - **What changes**: the roll calendar (maturity × Último), the volume/OI rankings (trades.db daily + the DerivativesOpenPosition table — FinInstrmQty/TradQty are traded, not open), and basis vs spot (future − spot, annualized; honest "—" when the spot close is missing).
  - **Result**: the futures family answers trader questions — what rolls, what carries the book, what the basis is — not just what exists.

- [ ] **Rights — the theoretical value** (round 3) `[extra]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: company → 🧩 Extra → 🔖 Rights (the subscriptions read).
  - **What changes**: TERP = (P + r·S)/(1+r) and V_right = (P − S)/(1+r) off the subscriptions table's own ratio/price (a REFERENCE read, labeled as such — the r× factor distinction), the deadline countdown (prazo final − hoje), and the arbitrage vs the underlying.
  - **Result**: the rights family reads as a decision (subscribe, sell, ignore), not a listing.

- [ ] **Receipts — the conversion read · Warrants — moneyness** (round 3) `[extra]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: company → 🧩 Extra → the receipts and warrants subtabs.
  - **What changes**: receipts read premium/desconto vs the underlying ONLY when a conversion ratio is confirmed (a missing ratio reads "—", never an assumed 1:1); warrants read spot − strike, intrinsic vs market, and the premium over intrinsic (the conversion/multiplier resolution first).
  - **Result**: each instrument family's own economics, honestly gated on the data that exists.

## [tickers] — the 🏷️ Ticker page

- [ ] **The Extra family's ranking cards** `[tickers]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — waits on the market reads above.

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

- [ ] **Batched engine-cache writes per scope** (the v2.2.1.8 pipeline review's A4) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — the fsync went at v2.2.1.8; the write-behind is open.

  - **Where**: skills/_base/engine_cache.py + data_sources/_cache.py (the set_cached write path).
  - **What changes**: a cold build issues O(10²) cache-DB ops (every engine miss writes once, each its own connect + journal + commit + close under one global lock). Give `engine_cache_scope()` a write-behind: collect the (engine, cnpj, date, value) rows in the scope and flush once at exit in a single transaction. v2.2.1.8 removed the fsync (PRAGMA synchronous=OFF) but not the open/commit/close churn.
  - **Result**: seconds off every cold build; background SWR rebuilds stop serializing with foreground cache reads.

- [ ] **Fingerprint memo per SOURCE, not per engine** (the pipeline review's A5) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: data_sources/_cache.py (`_get_cached_fingerprint` — keyed `(engine_name, company)`).
  - **What changes**: ~30 distinct DFP-sourced engine fns each trigger their own DFP+ITR fingerprint refresh per company per 60s TTL window — ~120 connections for 4 queries' worth of information. Memoize on `(source, company)` instead.
  - **Result**: 4 fingerprint queries per company per TTL instead of ~120 — a straight cut in per-build connection churn.

- [ ] **One-pass statements for the heavy builds** (the pipeline review's A8) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: webui/services/financials.py `_build_overview` (the full/trajetoria views).
  - **What changes**: the same DFP/ITR rows are fetched 4-5× per build today (annual summary, quarterly, TTM's own fetch, DVA payout, red-flags — each its own connection + resolve). Derive red-flags + DVA payout + annual metrics from ONE `_fetch_all_statements_annual` pass, and the main view's single quarter from the TTM fetch's window.
  - **Result**: connections and full-table passes per build cut ~in half — the next structural cut of the first-build time.

- [ ] **statements()/red_flags_view(): single-flight + SWR** (the pipeline review's A7) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN.

  - **Where**: webui/services/financials.py — the two payload builds `overview()` doesn't guard.
  - **What changes**: the reload-while-pending pattern fires 2+ concurrent full builds on these two (each a multi-connection SQL pass). Reuse the `_build_lock` + `_swr_serve` pattern overview() owns. (Their fingerprints already moved to the statements-only side — v2.2.1.8 review A1.)
  - **Result**: the same single-flight/SWR protection the overview owns, on the two remaining financials payloads.

- [ ] **The DFP `moeda` currency guard** (REVIEW-6) `[dados]`
  - **Status (v2.2.1.15)**: 🔕 OPEN — uninterpreted (verified v2.2.1.14).

  - **Where**: the financial calculation pipeline (`skills/cvm/financials/` fetchers + the shared normalization layer) — `ESCALA_MOEDA` is already applied, `MOEDA` is not interpreted.
  - **What changes**: a normalized financial amount carrying `{raw_value, currency, scale, normalized_value}` — REAL applies the scale; a foreign currency converts under a documented FX policy (closing rate for BPA/BPP, period-average for DRE/DFC); an unknown currency or missing FX reads "—", never a silent BRL assumption.
  - **Result**: a USD-denominated DFP never divides by a BRL close invisibly — the BDR fundamentals prerequisite.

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

- **REVIEW-6 (v2.2.1.0)** — the calculation-integrity backlog: the option strikes read the FILE's own column (B6-F1); the SGS empty+malformed-nextLink partial precedence; the sector seen-CNPJ isolation + the real 2× oversampling; the F1/F2 sim-cadence re-arms; v2.2.1.4 shipped the class-aware market cap and the B3 share fallback. The big calculation unifications stay open ABOVE (the canonical snapshot, the DCF model, the Proventos × DPA unification, the ratios unification, the issuer policies, the currency guard).
- **REVIEW-7 (v2.2.1.1)** — the instruments full-snapshot sync, the read-side dedup, the root-boundary fence, the fail-open Extra capability, the per-account sim store, the read-only Painel widget, the Op. icon + Preço palette, the subscriptions Classe column shipped; the Extra surfaces' next layer is open ABOVE.
- **REVIEW-8 (v2.2.1.2–1.5)** — the December Z month code, the futures fence's exact-root remainder, the atomic full-snapshot replace, the scan-memo freshness, the composite GROUP key, the trades read in SQL + the block-lot via fallback, the subscriptions issuer-root fence + the ISIN fallback, the sim-store integrity set, the D/E strip, the same-day tie-breaks, the own-quote predicate, the ISIN issuer-identity fence, the class-aware market cap, the B3 shares fallback, the WACC candidate-union date axis, the Termo T-shape fence + (symbol × session) dedup, the shared name/mains map builders, the bounded build-lock registry and the evolution-chart honest empty states shipped. Open: the REVIEW-6 calculation unifications above.
- **REVIEW-10 (v2.2.1.5)** — the WACC date-axis selection, the Termo T-shape fence + per-symbol dedup, the own-quote predicate, the single-suffix strip, the stable secondary tie-break, the ISIN issuer-identity fence, the bounded build-lock registry, the shared map builders, the chart empty states, the Termo composition disclosure and the Financeiro subtab split with scoped payloads shipped. Open: the canonical valuation snapshot, the Proventos × DPA unification, the currency guard + issuer policies, the recorded CI run, the sim cadence failure marker, the class-price provenance stamp (all ABOVE).
- **The v2.2.1.9 round** — the COLD-MISS KICK (a first-ever financeiro visit answers building:true + a background build; the client polls — the "fails on first try" pattern gone), the T/F global ticker rules + the Extra-family colors (the futures' month-shade ramp, the family hues with the F variant, after-hours' regular scheme), the per-sub Extra column sets (Categoria between Segmento/Mercado; the termo vocabulary columns), the triggered-only alerts card + the compact two-line rows, the market-rules SAVE CHAIN (the submitted-snapshot judgment + response.ok), the settings PUT's cookie overlay, the drawer's every-path focus restore, the SWR post-build fingerprint re-check + the negative-age guard, and the pipeline A6 default (both endpoints default `view=main`) shipped. Open: the cold-build PROGRESSIVE ANSWER beyond the building poll (per-section streaming — the `[dados]` block above), the batched engine-cache writes, the per-source fingerprint memo, the one-pass statements, the statements/red-flags single-flight.
- **The v2.2.1.8 pipeline review** — the SWR payload cache, the ends-only TTM walk, the statements-only fingerprints on statements()/red_flags_view(), the ROIC manifest fix, the fingerprint re-resolution under the SWR lock, the engine-cache synchronous=OFF, the alias-index reuse and the year-ago pairing guard shipped. Open: the batched engine-cache writes, the per-source fingerprint memo, the one-pass statements, the statements/red-flags single-flight and the full-view default (the `[dados]` financials pipeline block ABOVE); the spinoff-organization proposals live in [SPINOFF.md](SPINOFF.md) §4.8.
