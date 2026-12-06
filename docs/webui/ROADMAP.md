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

## 🖥️ Painel (dashboard widgets)

- [ ] **Portfolio widget on the Painel** (mistral, ~70% reuse)
  - **Where**: the Painel (a new grid card family — add via ⚙️).
  - **What changes**: one card: total equity, day result, month result, available cash per scope (positions() and portfolio_perf already compute them; a fifth widget family + one catalog entry is the new part).
  - **Result**: your portfolio's headline numbers live on the Painel next to the macro cards — no click into the Carteira.

- [ ] **30-day cash agenda** (minimax F1's other half)
  - **Where**: the Painel's ⚠️ alerts family (a new card).
  - **What changes**: one card listing every dated cash event (recurrence occurrences, dividend pay dates, DARF due dates) with the projected balance after each.
  - **Result**: a 30-day cash calendar on the Painel — "what lands and what leaves, in order".

- [ ] **Target price on the watchlist** (mistral, ~85% reuse)
  - **Where**: Painel → ⭐ watched tickers (a new "Target" column).
  - **What changes**: an editable target price per watched ticker + a badge when the quote crosses it (one settings key + one column).
  - **Result**: the watchlist tells you when a ticker hits your own number — the badge flags the crossing.

- [ ] **Portfolio widget on the Painel** (mistral, ~70% reuse)
  - **Where**: the Painel's ⚠️ alerts family (a fifth alert kind) + the Settings (the rule form).
  - **What changes**: rule storage + evaluation over the SGS series and the live quotes chain ("IPCA 12m > 5%", "Selic changed", "BOVA11 fell > 3%").
  - **Result**: the Painel alarms on MARKET conditions, not just your own book.

- [ ] **Layouts per breakpoint / "Save as…"** (claude + minimax flags)
  - **Where**: the ⚙️ Manage Painel box (a layout switcher).
  - **What changes**: named layouts (Work, Home, Mobile) with a quick switcher; a second settings key's naming convention + a payload-version bump.
  - **Result**: one click flips the whole grid between your saved arrangements — the mobile layout stops being a compromise.

- [ ] **Widget-level force refresh 🔄** (qwen, ~90% reuse)
  - **Where**: every grid card (a small 🔄 icon on the card's header).
  - **What changes**: a per-widget refresh that bypasses the TTL for just that widget's data (?force=1 on HomeService's cache).
  - **Result**: after a sync you refresh ONLY the card you are looking at — no full page reload.

- [ ] **Recurrence backtest** (qwen, ~80% reuse)
  - **Where**: Carteira → 📅 Agenda → 🔁 schedules (a "📊 what if it had run?" button per rule).
  - **What changes**: "what if this rule had run for the last 12 months" — average price and return vs the historical closes (the recurrence dates + the cotahist series already exist).
  - **Result**: before committing a monthly buy you see what the rule would have done over the last year.

- [ ] **Daily Painel snapshot 📸** (minimax F5, ~50% reuse)
  - **Where**: the Painel (a 📸 button beside the grid) + a dated gallery.
  - **What changes**: a canvas capture of the grid as PNG + the gallery page/section.
  - **Result**: you can keep today's Painel — the same way you keep a broker's daily statement.

- [ ] **Intraday quotes for BR tickers**
  - **Where**: the ⭐ watched tickers and the 📊 ticker cards (the whole live chain).
  - **What changes**: the `data_sources/quotes` LIVE chain (Yahoo → TradingView → Binance → Stooq → brapi, with the cookie bootstrap, the parallel phases and the negative cache) currently covers indices, crypto and commodities; extending it to B3 tickers (PETR4 etc.).
  - **Result**: the watchlist prices move DURING the session — the cotahist close stays the audit source.

- [ ] **Watchlist alerts**
  - **Where**: Painel → ⭐ watched tickers + the ⚠️ alerts card.
  - **What changes**: a price/dividend threshold per watched ticker, surfaced on the Painel.
  - **Result**: the watchlist alarms you — "PETR4 crossed 38", "VALE3 ex-date tomorrow".

- [ ] **Company → Opções — the next round's focus** (the user's call)
  - **Where**: the company page (its own tab, beside Financeiro).
  - **What changes**: the options chain (B3 derivatives data the sync already carries) — strikes, vencimentos, prima/volume, the payoff read for covered positions.
  - **Result**: the derivative view of your companies in the same house the fundamentalist family lives.

## 💼 Carteira (portfolio)

- [ ] **Exempt-sale simulator** (mistral, ~95% reuse)
  - **Where**: Carteira → 🏦 account → Positions (the position drawer — the 🔍 detail panel).
  - **What changes**: "selling N shares today = R$ V — with this month's swing sales (R$ M) you stay exempt / cross the R$ 20k ceiling by R$ X, estimated tax R$ Y" (the app computes both halves today, never joins them at decision time).
  - **Result**: before selling, the drawer answers "does THIS sale cost me tax?" in one line.

- [ ] **90-day cash-flow projection**
  - **Where**: Carteira → 🏦 account → 💰 Cash (a "Projection" subtab).
  - **What changes**: scheduled deposits/withdrawals, recurring buys/sells and dated dividend receipts projected per account (the balance walk, the recurrence sweep and the Agenda rows already exist).
  - **Result**: the projected account balance for the next 90 days — overdraft before it happens.

- [ ] **"Dividends that stopped" alert**
  - **Where**: the Painel's ⚠️ alerts family (a new card) — reading the 📅 Agenda's history.
  - **What changes**: for each held ticker with ≥2 years of history, flag "no dividends for X months (previous cadence: ~Y months)" when the gap exceeds ~1.5× its cadence.
  - **Result**: a payer that quietly stopped paying gets a card on the Painel — before you notice by accident.

- [ ] **Compare accounts table**
  - **Where**: Carteira → 🏦 account → 📈 Evolution (a read-only table at the bottom).
  - **What changes**: value, profit, cash, 12m TWR and XIRR per account on one table (the engines are already scope-parameterized).
  - **Result**: the "which broker is doing better" answer without clicking account to account.

- [ ] **Adjusted-cost column**
  - **Where**: Carteira → 🏦 account → Positions (a new column + the drawer).
  - **What changes**: average price − (dividends received ÷ qty) per position, with the resulting yield-on-cost.
  - **Result**: the positions table shows what your shares REALLY cost after the dividends paid you back.

- [ ] **Real return (IPCA-deflated) on Performance**
  - **Where**: Carteira → 🏦 account → 📈 Evolution (a "Real (IPCA)" toggle).
  - **What changes**: the TWR curve + the 12m KPI read IPCA-deflated (the IPCA series and the benchmark-pair math already exist).
  - **Result**: "did I beat INFLATION?" in one toggle — the real curve beside the nominal one.

- [ ] **Thesis notes per position**
  - **Where**: Carteira → Positions → the position drawer (a free-text note + target price field).
  - **What changes**: a note + target price per ticker in the drawer, with "distance to target %".
  - **Result**: your investment thesis lives next to the position — not in a separate file.

- [ ] **Portfolio backup / restore**
  - **Where**: Settings (a "💾 Backup" section).
  - **What changes**: "Download backup (.json)" + a restore-with-validation (the store loader's validated-shape + atomic-write machinery is the restore path).
  - **Result**: one click saves the whole book; a restore is validated, never a gamble.

- [ ] **Agenda .ics export**
  - **Where**: Carteira → 📅 Agenda (an "⬇ .ics" button).
  - **What changes**: VEVENTs for every dated Agenda row.
  - **Result**: the dividend/DARF dates land in your Google/Apple calendar.

- [ ] **Idle cash × CDI KPI**
  - **Where**: Carteira → 💰 Cash (a KPI card).
  - **What changes**: the idle balance, how long it has been sitting, and what it would have earned at CDI.
  - **Result**: the "my cash is doing nothing" number — in reais.

- [ ] **Brokerage-fee drag analyzer** (~90–95% reuse)
  - **Where**: Carteira → 📈 Evolution (a "Fees" section) or its own subtab.
  - **What changes**: fees per broker/account/month, fees ÷ traded volume, the fee impact on realized profit (the data is already in the store).
  - **Result**: what your brokers really cost you, per account, per month.

- [ ] **B3 index exposure**
  - **Where**: Carteira → 🥧 Allocation (an "Indices" read) or the Painel.
  - **What changes**: how much of the book rides each index (IBOV/SMLL), holdings shared across indices, membership changes between snapshots (rank_history carries them).
  - **Result**: "am I really diversified?" — the index-overlap view.

- [ ] **Reinvestment (DRIP) what-if**
  - **Where**: Carteira → 📈 Evolution (a "DRIP" toggle on the simulator).
  - **What changes**: the same book with every dividend reinvested at the pay-date close (the replay engine + the price-by-date lookup already exist).
  - **Result**: "how much more would I have if I had reinvested every dividend?" — one toggle.

- [ ] **Performance vs. model portfolio**
  - **Where**: Carteira → 📈 Evolution (a benchmark line).
  - **What changes**: the book's total return against its own target allocation held passively (pairs with the target-allocation item; the benchmark pair math exists).
  - **Result**: "am I beating my own plan?" — the passive-me line beside the real one.

- [ ] **52-week range bar on the LIVE cards**
  - **Where**: the Painel's ⭐ watched tickers + ticker cards (the live-quote variant).
  - **What changes**: the same bar the 📊 ticker cards wear (Yahoo's chart meta carries the 52w bounds in the same response the chain already parses).
  - **Result**: the live cards show where in the 52-week range the price sits — intraday.

- [ ] **What-changed digest box**
  - **Where**: the Painel (a top-of-page digest box).
  - **What changes**: dividends announced since the last visit, corporate events processed, payments inside the confirmation window, the day's biggest movers (one "last visit" stamp is the only new state).
  - **Result**: opening the app answers "what happened while I was away" in one glance.

- [ ] **Portfolio DY 12m ranking** (mistral, ~80% reuse)
  - **Where**: Carteira → 🪙 Dividends (a table) and/or a `ranking:` Painel card.
  - **What changes**: every held ticker's DY 12m ladder side by side.
  - **Result**: your own DY leaderboard — the income view of the book.

- [ ] **Dividend payback** (mistral, ~85% reuse)
  - **Where**: Carteira → Positions (a "covered cost" column).
  - **What changes**: accumulated dividends ÷ cost (the years-to-payback tooltip).
  - **Result**: "how many years until the dividends paid the whole position" per line.

- [ ] **Painel card: dividends year×month** (mistral, ~70% reuse)
  - **Where**: the Painel (a `ranking:`-family card).
  - **What changes**: the 🔥 heatmap as a grid-native card.
  - **Result**: the seasonality heatmap lives on the Painel, not only inside the Carteira.

- [ ] **Passive-income goal** (mistral, ~90% reuse)
  - **Where**: Carteira → 🪙 Dividends (a progress KPI) + one settings key.
  - **What changes**: the passive-income progress read ("R$ 812 of R$ 1,000 · 81%").
  - **Result**: your passive-income goal with a progress bar — the number you are actually working toward.

- [ ] **Tax-loss harvesting helper** (qwen)
  - **Where**: Carteira → 🧾 Tax (beside the loss-pool strip).
  - **What changes**: the swing loss pool (one glance away on the tax strip) matched against the harvestable gains + the wash-sale window warning.
  - **Result**: "sell X today to harvest R$ Y of losses without a wash sale" — the December read.

- [ ] **Benchmark customizer** (qwen)
  - **Where**: Carteira → 📈 Evolution (the benchmark picker).
  - **What changes**: the benchmarks beyond CDI/IBOV (any ticker or a custom mix).
  - **Result**: compare your book against whatever you consider your real benchmark.

- [ ] **Proventos numerical-integrity pass** (the v2.1.7 review's Priority-0 leftovers — deepseek · mistral · claude · openai all flagged the family)
  - **Where**: company → Proventos (the Anual/Consistência aggregations + the yield charts).
  - **What changes**: split-adjusted DPA (a ≥2× step is an event, not a −90% month), the ON/PN share-count basis for the R$ totals (class rate × issuer-wide shares overstates ~3×), the consistência calendar-year coverage (a skipped year is not "estável"), the DDM rate enrichment when B3 carries no rate, and income vs capital-return separation (restituição ≠ renda).
  - **Result**: the reliability numbers a daily income investor leans on are computed on one share basis, one event basis — plausible numbers stop lying.

## 🧰 Tooling / polish

- [ ] **Renda futura da carteira** (openai's v2.1.7 review, ~85–90% reuse)
  - **Where**: Carteira → 🪙 Proventos (a "Renda" read) + a Painel card.
  - **What changes**: the announced events × the positions = expected money per month (gross, net JCP, confirmed vs estimated, actual receipts vs announced).
  - **Result**: "what lands in my account next quarter" — the announcement-to-cash translation.

- [ ] **Radar de resultados e surpresas** (openai's v2.1.7 review, ~80–85% reuse)
  - **Where**: the Painel (an alert card) + the company Resultados section.
  - **What changes**: each new ITR/DFP filing auto-compared against the previous (revenue/margin/ROE deltas, Red Flags triggered or resolved, dividend announcements following results).
  - **Result**: a filing moves the numbers across your whole book the day it lands — not when you happen to open the page.

- [ ] **Source filter on the company Histórico** (mistral's v2.1.7 review, ~95% reuse)
  - **Where**: company → Proventos → Histórico (a Todas · B3 · Agenda pill).
  - **What changes**: the events already carry `source` — a client-side filter exposes what each source alone knows.
  - **Result**: the IPE cross-check workflow one click shorter.

- [ ] **Stress-test lab**
  - **Where**: Ferramentas (its own page section, beside the Screener).
  - **What changes**: hypothetical shocks (a 10% equity fall, a ticker-specific fall, a rate/currency shock) over the current book, with assumptions visible and results labeled as scenarios.
  - **Result**: "what a 2008 does to me" — per-ticker and total, in reais.

- [ ] **Color-scheme expansion**
  - **Where**: the Carteira ledger's transaction types (+ FIIs when you share your conventions).
  - **What changes**: the remaining spreadsheet color rules wired to the existing palette system.
  - **Result**: every transaction type wears the color your sheets use.

- [ ] **i18n honesty pass**
  - **Where**: the whole WebUI (a one-time sweep).
  - **What changes**: externalize app.js strings via `window.I18N` OR document pt-BR as the content language.
  - **Result**: the language contract is explicit — no mixed-language surprises.

- [ ] **Time axis for the Ações evolution chart**
  - **Where**: Mercado → Ações (the evolution chart).
  - **What changes**: the categorical x axis becomes a Chart.js time axis (the date adapter vendored).
  - **Result**: gaps (holidays) stop stretching — the axis reads real time.

- [ ] **Dark-text variant for the low-contrast ladder bands**
  - **Where**: the inflation/rates band tables (the 8 bands under 4.5:1).
  - **What changes**: a dark-text variant per band (the colors are your sheets verbatim, so they stay unless you ask).
  - **Result**: the pastel bands stay readable in both themes.

- [ ] **"How to read" legend sheet in the .xlsx export**
  - **Where**: the .xlsx exports (one extra sheet).
  - **What changes**: one extra sheet mapping family → band semantics.
  - **Result**: whoever opens the sheet reads the color legend without asking.

- [ ] **CSV export for the Screener and the Dividends history**
  - **Where**: Ferramentas → Screener + company → Dividends → History (⬇ buttons).
  - **What changes**: the data is already in JS memory; a UTF-8 BOM CSV blob.
  - **Result**: every table you look at can leave the app as a file.

- [ ] **"Add to portfolio" from the Screener/Comparison rows**
  - **Where**: Ferramentas → Screener / Comparison (a `+` on each row).
  - **What changes**: a small `+` that opens the Add Transaction modal pre-filled.
  - **Result**: from research to position in one click — no retyping the ticker.

- [ ] **Recurrence execution history**
  - **Where**: Carteira → 📅 Agenda → 🔁 (a per-rule log).
  - **What changes**: a per-rule log of attempted occurrences, the price source and the failure reason.
  - **Result**: "why didn't my monthly buy run?" answered by the rule's own log.

- [ ] **Portfolio templates** (qwen's declined round, riding the backlog)
  - **Where**: Settings → Carteira (a templates section).
  - **What changes**: per-account/portfolio templates (preset column sets, a "quality" preset, an income preset) one click away.
  - **Result**: switch the positions table between "quality" and "income" column sets per click.

- [ ] **Historical stress-test lab** (qwen)
  - **Where**: Ferramentas (the stress-test's historical variant).
  - **What changes**: the book vs. historical shocks (IPCA/Selic/IBOV drawdowns replayed on the current positions).
  - **Result**: "how would TODAY'S book have lived through 2008/2013/2020?" — in reais.

- [ ] **Per-ticker DRIP simulator** (qwen)
  - **Where**: Carteira → 📈 Evolution (the reinvestment what-if's little brother).
  - **What changes**: every dividend reinvested in the same ticker at the pay-date close (the replay engine + the price lookup already exist).
  - **Result**: the per-ticker "if I had always reinvested" number.

## 🔮 Planned (later)

### Agent integration
- [ ] **Agent chat tab**
  - **Where**: the WebUI's own tab bar (a ninth tab).
  - **What changes**: embedded chat using the existing `/chat` + `/ws` endpoints.
  - **Result**: talk to the agent without leaving the app.
- [ ] **Task history**
  - **Where**: the Agent tab's side panel.
  - **What changes**: recent agent tasks with status + result preview.
  - **Result**: what the agent did while you were away.
- [ ] **Multiple themes**
  - **Where**: Settings → Appearance.
  - **What changes**: solarized, midnight, high-contrast theme JSONs (the theme system already loads JSON).
  - **Result**: the look you like, switchable.
- [ ] **Keyboard shortcuts**
  - **Where**: the whole app.
  - **What changes**: `/` to focus search, `g d` to go to dashboard.
  - **Result**: the app answers the keyboard the way a daily tool should.

- [ ] **Auditor changes and related-party transaction checks** (deferred with the v2.1.2 Financeiro review — the earnings-quality checks shipped; these two need data the cache does not carry yet)
  - **Where**: company → Financeiro → ⚠️ Red Flags (two more checks).
  - **What changes**: auditor rotation/changes and related-party transactions from the FRE/DFP attachment tables.
  - **Result**: the full governance red-flag set the review proposed.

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
