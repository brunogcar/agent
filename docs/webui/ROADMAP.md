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
> **The next review round's question** (the standing ask, one thing
> ONLY — updated for the v2.1.15.5 round): the other LLMs review the
> **💼 Carteira page's information architecture** — the four-group
> reorg proposal below (Visão geral · Operações · Renda · Análise) as
> it would land on the CURRENT page: the eight peer-level account
> tabs, the two nested pill levels Evolução now carries
> (Curva/Atribuição/LIVE → Anual/Mensal/Diário), the global action
> toolbar's placement, the deep-link contract (every existing URL
> must survive) and the KPI strip's visibility across groups — a
> dedicated IA round, not combined with a backend/data-contract
> redesign. (The previous standing question — the 📊 Mercado pages —
> was answered by the v2.1.14/v2.1.15 rounds' own reviews.)

## 🖥️ Painel (dashboard widgets)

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

- [ ] **Company → Opções — the next round's focus** (the user's call)
  - **Where**: the company page (its own tab, beside Financeiro).
  - **What changes**: the options chain (B3 derivatives data the sync already carries) — strikes, vencimentos, prima/volume, the payoff read for covered positions.
  - **Result**: the derivative view of your companies in the same house the fundamentalist family lives.

- [ ] **Digest: event-ID tracking instead of day stamps** (openai's v2.1.13 review P2)
  - **Where**: the Painel's 🕰️ "O que mudou" digest.
  - **What changes**: the v2.1.13.1 round made the three groups' same-day semantics CONSISTENT (day-granularity, inclusive); the full fix tracks the event IDENTIFIERS already shown, so a same-day revisit never repeats a row (day stamps repeat by design today).
  - **Result**: "since your last visit" is exactly that — no re-announced rows within the day.

- [ ] **Market alerts: stale-value marking** (openai's v2.1.13 review P2)
  - **Where**: the Painel's 🌐 Alertas de mercado card.
  - **What changes**: the v2.1.13.1 round carries each metric's ref-date on the fired row ("· ref 25/11"); the full version marks rules whose SOURCE is stale (sync older than X days) with their own ⚠️ state instead of a clean fire.
  - **Result**: a fired rule from a month-old sync never reads like today's market read.

- [ ] **Recurrence sweep atomicity audit** (qwen's v2.1.13 review A)
  - **Where**: webui/services/portfolio.py — the recurrence sweep.
  - **What changes**: a verification pass + regression test that `run_recurrences` marks every due occurrence processed ATOMICALLY within the lock (no double-materialization across boot/hourly/read triggers); the sweep was reworked in v2.1.13 without a dedicated idempotency test.
  - **Result**: a restart mid-sweep can never duplicate an aporte.

## 💼 Carteira (portfolio)

- [ ] **The IA reorg — four primary groups** (the v2.1.15.4 reviews'
  shared call — openai's design read + mistral's Carteira read; the
  user's own next-round plan)
  - **Where**: the Carteira page's account-level navigation (the
    eight peer tabs today: Posições · Transações · Caixa · Proventos ·
    Agenda · Eventos · Evolução · Alocação).
  - **What changes**: regroup by INTENT into four primary groups —
    **Visão geral** (Posições) · **Operações** (Transações · Caixa ·
    Eventos) · **Renda** (Proventos · Agenda — a natural merge:
    Agenda already hosts the renda-projetada read) · **Análise**
    (Evolução · Alocação — LIVE's family finds its home, the nested
    pills flatten); the account scope + KPI strip stay visible across
    groups; the toolbar goes CONTEXTUAL (cash movement in Caixa,
    transaction/import in Operações, simulation near Posições); a
    RANGE control (day/month/year) replaces Anual/Mensal/Diário as
    pills. The deep-link contract survives verbatim — including the
    compound slugs (evolucao-live-anual etc.).
  - **Result**: the page reads as four questions ("what do I hold ·
    what did I do · what does it pay · how is it doing") instead of
    eight same-weight tabs with a second pill level hiding inside
    Evolução — and every saved URL still lands where it always did.

- [ ] **Exempt-sale simulator** (mistral, ~95% reuse)
  - **Where**: Carteira → 🏦 account → Positions (the position drawer — the 🔍 detail panel).
  - **What changes**: "selling N shares today = R$ V — with this month's swing sales (R$ M) you stay exempt / cross the R$ 20k ceiling by R$ X, estimated tax R$ Y" (the app computes both halves today, never joins them at decision time).
  - **Result**: before selling, the drawer answers "does THIS sale cost me tax?" in one line.

- [ ] **Compare accounts table**
  - **Where**: Carteira → 🏦 account → 📈 Evolution (a read-only table at the bottom).
  - **What changes**: value, profit, cash, 12m TWR and XIRR per account on one table (the engines are already scope-parameterized).
  - **Result**: the "which broker is doing better" answer without clicking account to account.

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

- [ ] **Tax-loss harvesting helper** (qwen)
  - **Where**: Carteira → 🧾 Tax (beside the loss-pool strip).
  - **What changes**: the swing loss pool (one glance away on the tax strip) matched against the harvestable gains + the wash-sale window warning.
  - **Result**: "sell X today to harvest R$ Y of losses without a wash sale" — the December read.

- [ ] **Benchmark customizer** (qwen)
  - **Where**: Carteira → 📈 Evolution (the benchmark picker).
  - **What changes**: the benchmarks beyond CDI/IBOV (any ticker or a custom mix).
  - **Result**: compare your book against whatever you consider your real benchmark.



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





- [ ] **IRPF tax optimization advisor** (qwen's v2.1.13 review)
  - **Where**: Carteira → IR mês-a-mês (a "Sugestões" card) or its own 🎯 Otimização Fiscal tab.
  - **What changes**: tax-loss harvesting candidates respecting the 30-day wash-sale rule (positions, cost basis and tx history already exist), with the 15/17.5/20% bracket logic the IR walk already owns.
  - **Result**: before year-end the app names the sales that legally shrink the bill.

- [ ] **Dividend reinvestment planner (DRIP)** (qwen's v2.1.13 review)
  - **Where**: the 📅 Agenda rows (a "💡 Reinvestir?" affordance) + a Proventos summary card.
  - **What changes**: upcoming dividends ÷ current price = shares buyable, with the PM impact preview (announced proventos + live closes + positions all exist).
  - **Result**: "R$ 500 arriving → 12 PETR4 shares → PM moves to X" without a spreadsheet.



- [ ] **IRPF export** (qwen's v2.1.13 review)
  - **Where**: Carteira → 📄 Exportar para IRPF (beside the CSV export).
  - **What changes**: the Receita's importable Bens e Direitos / Rendimentos Isentos / Rendimentos Tributáveis rows from the tx + proventos + position data (the asset-code mapping is the real work).
  - **Result**: hours of manual transcription into the IRPF program become one file.

## 🔄 Restored backlog — the reorg's cuts, back by category

*[v2.1.15.6] The user's call: "while reorganizing you removed lots of
old itens from roadmap, re add them i might want to implement some of
them in the future, but categorize them better to make it easier to
identify and select." These are the items the v2.1.7 English-reorg and
the earlier sweeps removed that never shipped — verified against the
CHANGELOG (the ones that DID ship stayed out). Grouped by the category
tags above; nothing here duplicates the open items in the sections
above.*

### [renda] — income reads

- [ ] **"Proventos que pararam" alert** (removed at the v2.1.7 reorg)
  - **Where**: the Painel's ⚠️ Avisos family (a new card) — reading the 📅 Agenda's history.
  - **What changes**: for each held ticker with ≥2 years of history, flag "sem proventos há X meses (cadência anterior: ~Y meses)" when the gap exceeds ~1.5× its cadence.
  - **Result**: a payer that quietly stopped paying gets a card on the Painel — before you notice by accident.
- [ ] **Passive-income goal (Meta de renda passiva)** (removed at the v2.1.7 reorg)
  - **Where**: Carteira → 🪙 Proventos (a progress KPI) + one settings key.
  - **What changes**: the renda passiva progress read ("R$ 812 de R$ 1.000 · 81%").
  - **Result**: your passive-income goal with a progress bar — the number you are actually working toward.
- [ ] **Painel card: dividends year×month heatmap** (removed at the v2.1.7 reorg — the page-level 🔥 heatmap already exists)
  - **Where**: the Painel (a `ranking:`-family card).
  - **What changes**: the 🔥 heatmap as a grid-native card.
  - **Result**: the seasonality heatmap lives on the Painel, not only inside the Carteira.

### [caixa] — cash, movements, transfers

- [ ] **A dedicated transfer between accounts** (openai's v2.0.7 suggestion, removed at the v2.0.17 sweep)
  - **Where**: Carteira → the transaction modal (a "Transferência" type).
  - **What changes**: a linked transfer (retirada on A + aporte on B, one row) instead of two movements; consolidated performance treats it as internal while account-level performance records the movement.
  - **Result**: moving money between brokers stops reading as an external flow in the consolidated TWR.
- [ ] **Cash ledger audit-trail UI** (openai's v2.0.7 #3, removed at the v2.0.17 sweep)
  - **Where**: Carteira → 💰 Caixa (a drill-down on the implicit-cash lines).
  - **What changes**: the payload already carries `implicit_by_account` (per date × account); a drilldown surface makes the total-return math reconcilable against brokerage statements.
  - **Result**: the "where did this cash number come from" answer, one click deep.
- [ ] **Cash-balance sparkline beside the Caixa table** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 💰 Caixa (above the movements table).
  - **What changes**: the ledger walk already produces every balance point — a small inline sparkline renders it.
  - **Result**: the cash trajectory reads at a glance, no scroll needed.
- [ ] **"Dividends 12m" chip on the Caixa KPIs** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 💰 Caixa (the KPI strip).
  - **What changes**: the trailing-12-month proventos total beside the balance KPIs.
  - **Result**: the "what my cash earns me on the side" number.
- [ ] **Caixa movements sheet in the .xlsx export** (from the v2.0.10 review's open suggestions)
  - **Where**: the Carteira .xlsx export (one extra sheet).
  - **What changes**: the cash ledger's own sheet, month × account.
  - **Result**: the statement you hand the accountant includes the cash trail.
- [ ] **Fund-delete undo toast** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 💰 Caixa (the movement row's delete).
  - **What changes**: the same ↩ undo pattern the transaction delete already wears.
  - **Result**: a mis-clicked movement delete is one click from coming back.

### [performance] — returns & curves

- [ ] **Aporte markers on the Evolution curve** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 📈 Evolução → 📈 Curva (the patrimônio chart).
  - **What changes**: faint ticks at the external-flow dates — "my money grew" vs "I added money".
  - **Result**: the curve's jumps stop reading as returns.
- [ ] **Total-return period provenance card** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 📈 Evolução (beside the TWR/XIRR KPIs).
  - **What changes**: the actual start date each TWR/XIRR/benchmark used (price vs total windows can differ when an aporte predates the first trade).
  - **Result**: the "since when?" question the KPI strip never answered.
- [ ] **CDI coverage diagnostics** (from the v2.0.10 review's open suggestions — complements the internal-gap item in Tooling)
  - **Where**: the performance benchmark's CDI read (a footnote/diagnostic).
  - **What changes**: expected sessions × observed sessions × the missing dates (the coverage % + the fallback reason ship already).
  - **Result**: a partially-synced CDI window names itself, never silently understates.

### [painel] — widgets

- [ ] **Agenda "next payment" single-glance card** (from the v2.0.10 review's open suggestions)
  - **Where**: Carteira → 📅 Agenda (the pane's header) or a Painel card.
  - **What changes**: the first row's date + ticker + net — the single-glance read.
  - **Result**: "what lands next" without reading the table.

## 🏛️ Governança (Acionistas · Insiders)

*The v2.1.10 three-review round's deep look — the FRE/VLMO data the app
already syncs, read the ways an owner actually reads it. The v2.1.12
Governança batch shipped the entered/left diff, the disclosure-lag pair
("Declarado em" + the lag histogram), the inplit annotation on the Qtde
Circ. column, the free-float value KPI pair, and the float-drop cell
decoration (see CHANGELOG).*

- [ ] **% of capital by investor type** (deepseek F4 — data-dependent; CHECKED in v2.1.12: the FRE does NOT carry it)
  - **Where**: company → 🏛️ Governança → Acionistas → Free Float (beside the counts chart).
  - **What changes**: the FRE's `distribuicao_capital` carries COUNTS by PF/PJ/Institucionais only — the CAPITAL share per type needs a quantity-by-type field the FRE does not have (verified against the synced schema in v2.1.12). Building it needs a different source (a custody/agent-level data set) or stays unbuilt — an honest "unknown", not a fabricated split.
  - **Result**: "who OWNS the float" (capital), not just "how many owners" (counts) — the question the tab's own subtitle asks.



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











- [ ] **CDI benchmark: internal-gap detection** (qwen's v2.1.13 review C)
  - **Where**: the CDI daily series read the performance benchmark consumes.
  - **What changes**: the ≥90% coverage guard doesn't check for internal gaps (missing consecutive business days compound as if consecutive); add a gap scan that degrades to the monthly fallback or logs the warning.
  - **Result**: a silently-gapped CDI window never understates the benchmark.

- [ ] **Carteira Back/Forward: the first account entry** (openai's v2.1.13 review P2)
  - **Where**: the Carteira view's history handling.
  - **What changes**: the initial account entry can fall through to a full-page restore on Back/Forward (the global deep-nav handler doesn't own Carteira paths); preserve the Carteira-owned state for account routes.
  - **Result**: navigating back to the first account view is a local subtab switch — no reload flicker.

- [ ] **Sheet-import: both-separator forms** (qwen's v2.1.13 review B — verify then fix)
  - **Where**: the 📥 sheet import number parser.
  - **What changes**: verify "1.500,00" (both separators) parses as 1500.00 through the 3-digit-thousands rule (rightmost separator wins); add the explicit table case if it doesn't.
  - **Result**: pasted planilha numbers parse the way the sheet wrote them.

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

### v2.1.15.1 round — the honest residuals
- [ ] **The 🎯 Meta feature, retried another way** (the user's own call)
  - **Where**: Carteira → 🥧 Alocação (the retired pane's home).
  - **What changes**: the v2.1.5→v2.1.15 target-allocation metas (% → R$ + side) were RETIRED at the user's call ("i actually didnt like this meta feature at all, we can retry to add in another way someother day") — the pane, the planner, the route and the write path are gone; the store still tolerates the dormant `alloc_targets` key so old books load unchanged. A future retry designs fresh (target prices per position drawer? a separate planner page?) — it does not resurrect the old model.
  - **Result**: whatever ships next carries its own design, not the removed one.

### v2.1.15 round — the honest residuals
- [ ] **The company page's live price** (the overlay's coverage edge)
  - **Where**: Empresa → the header quote + the 📊 Preço tab.
  - **What changes**: the live overlay serves the Carteira (posições, cards de conta, KPIs, 🟢), the FX KPIs and the 📅 Diário walk; the company page's own quote still reads the synced cotahist close (`latest_quote`).
  - **Result**: a company's page reads the same "now" the carteira does.
- [ ] **The user-level Caixa view** (the multi-account combo's UI home)
  - **Where**: Carteira → 👤 user (a 💰 Caixa pill beside 🏦 Contas/🧾 IR).
  - **What changes**: the UI's Caixa view is account-scoped (one lane); the combo already renders every account's lane when a 2+ account scope asks (the payload + the client are ready — the surface isn't).
  - **Result**: "how does MY whole cash project" without clicking account to account.
- [ ] **The Diário walk's dividend credits** (the intraday patrimônio is price-only)
  - **Where**: Carteira → 📈 Evolução → 📅 Diário.
  - **What changes**: the walk marks qty × live price; a pay-date INSIDE the session doesn't land intraday (the day's credit rides the Caixa walk, not the patrimônio curve).
  - **Result**: honest by omission today — a session pay-date would make the walk step once, the design deserves its own round.

### v2.1.14 review round — the honest leftovers (implemented items left this round)
- [ ] **Rank evolution: relative-move measure** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Índices (the movers chart).
  - **What changes**: the movers chart ranks by ABSOLUTE rank change (1→3 and 100→102 read the same); v2.1.14 straightened the segments + named the snapshots — the relative measure ("maiores mudanças relativas") is still open.
  - **Result**: the movers read weights significance, not just steps.
- [ ] **Fluxo: per-investor coverage disclosure** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Fluxo (monthly/annual cumulative charts).
  - **What changes**: missing observations accumulate as zero (a missing day compounds as nothing); v2.1.14 fixed the genuine-zero day + net-basis label — the per-investor coverage disclosure ("dias sem dado por investidor") is open.
  - **Result**: a partially-synced investor series never reads as a quiet period.
- [ ] **Fluxo "Por Investidor": one selector, three charts** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Fluxo → Por Investidor (15 charts today).
  - **What changes**: a single investor selector showing daily/monthly/annual together, comparison overview preserved.
  - **Result**: 15 charts of vertical scroll become 3 + one click.
- [ ] **Ações: the band-color note on the Top 10 chart** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Ações (the "Top 10 Mais Negociadas" chart).
  - **What changes**: the bars carry the price-band colors (a useful cross-reference) but can read as a second price-distribution chart; an explicit note naming what the color encodes is open.
  - **Result**: activity chart reads as activity, color as classification.
- [ ] **BDR vs native agenda: period badges** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Proventos (both overviews).
  - **What changes**: native events follow the current-month agenda, BDRs a rolling 365-day window; v2.1.14 exposed the BDRX seed count — the PERIOD badges (first/last dates used per summary) are open.
  - **Result**: the two KPI sets stop inviting comparison as if same-window.
- [ ] **Juros/Inflação overview: rates vs accumulated distinction** (openai's v2.1.13.1 review)
  - **Where**: Mercado → Juros / Inflação (the overview comparison charts).
  - **What changes**: the comparison chart's legend/tooltip must name the unit and calculation (monthly rate vs compounded 12m vs arithmetic mean) wherever the source provides different fields.
  - **Result**: no false equivalence between incommensurable statistics.
- [ ] **Juros/Inflação heatmap: None vs 0.00 visual distinction** (openai's v2.1.13.1 review)
  - **Where**: the heatmaps' client rendering.
  - **What changes**: a blank source month must not look like zero inflation/interest; the color/legend treatment for null cells is open.
  - **Result**: "no data" never reads as "zero".
- [ ] **Mercado: the Câmbio family + the Opções entry point** (deepseek's v2.1.13.1 review)
  - **Where**: the Mercado landing's family map.
  - **What changes**: v2.1.14 added the DDM↔SGS twin notes + the "Câmbio à vista → Macro" pointer inside Focus; a full Câmbio family (a thin wrapper over the Macro spot + Focus expectations) and an Opções entry (link or chain browser over cotahist_derivatives) are open.
  - **Result**: FX and options are reachable from the market-level home.
- [ ] **Painel Caixa card: the sync stamp** (deepseek's v2.1.13.1 review)
  - **Where**: the 📅 Caixa — próximos 30 dias card's footer.
  - **What changes**: the card reads offline data (the v2.1.13.1 stall fix); a "última sincronização" line (or a ⚠ when the cache age exceeds a threshold) via the freshness helper is open.
  - **Result**: a stale forecast stops presenting as current.
- [ ] **Recurrence preview: the underfunded-buy visual cue** (qwen's v2.1.13.1 review)
  - **Where**: the 🔍 recurrence preview modal.
  - **What changes**: an occurrence whose impact exceeds the projected cash gets the ⚠️ deficit row (the server's per-account overdraft walk from v2.1.14 has the numbers — the preview UI wiring is open).
  - **Result**: the preview becomes a decision tool ("do I add caixa before this buy materializes?").
- [ ] **DARF "mark as paid" two-step confirmation** (qwen's v2.1.13.1 review)
  - **Where**: the DARF 💳 dialog + the ⚠️ card toggle.
  - **What changes**: tax-compliance actions get a confirm dialog naming valor + vencimento + código before the toggle (the toggle is its own undo, but the mis-click risk is real).
  - **Result**: no accidental "paid" on the tax registry.
- [ ] **Macro side-by-side tables: the mobile tabbed view** (qwen's v2.1.13.1 review)
  - **Where**: the side-by-side monthly table grids (Macro Juros/Inflação, Mercado twins).
  - **What changes**: below ~720px the pairs stack vertically (losing the comparison context); the tabbed mobile pattern (IPCA | IGP-M buttons) is open.
  - **Result**: the comparison survives the phone.
- [ ] **DPA-cut flag on held tickers — the unit-composition residual** (deepseek 2 residual, v2.1.14)
  - **Where**: the 📊 Projeção 12m + the proventos reads for unit tickers.
  - **What changes**: v2.1.14 combines ON+PN rates for units (…11) with the disclosed 1+1 assumption; TAEE11/KLBN11-style 1 ON + 2 PN units still read ~1 PN-rate short (the B3 composition table is not synced).
  - **Result**: the yield on units reads within one class-rate of truth — the composition source closes the rest.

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
