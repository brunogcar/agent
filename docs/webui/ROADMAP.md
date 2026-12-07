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
> **The next review round's question** (the standing ask, one thing
> ONLY — the v2.1.13.1 round's owner call): the other LLMs review the
> **📊 Mercado** pages in general — every family (Índices, Juros,
> Inflação, Câmbio, Proventos, Opções, BDRs, ações/market movers) as
> they render TODAY: the charts, the tables, the UX/UI, the loading
> and degradation states and everything the last rounds shipped — not
> the previous round's answers.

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

- [ ] **Proventos numerical-integrity pass** (the open-work family — deepseek · mistral · claude · openai; the v2.1.11 three-review round's SPECIAL ASK sharpened it)
  - **Where**: company → Proventos (the Anual/Consistência aggregations + the yield charts) + `skills/cvm/calculations/engines/shares.py`.
  - **What changes**: split-adjusted DPA (the v2.1.11 reviews' P0 — a ≥2× step is an event, not a −90% month; openai's design: a cumulative factor chain from `stock_dividends.factor`, `adjusted_rate = rate ÷ Π(factor for every stock-dividend with last_date_prior ≥ E)` — one helper, ~30 lines, the data is already synced and read by exactly ONE display-only surface today); the ON/PN share-count basis for the R$ totals (class rate × issuer-wide shares overstates ~3×); `shares_at()` reading FREE-FLOAT (`distribuicao_capital`) where it should read ISSUED shares (`capital_social` — openai P0 3.1: LPA/payout/every shares_at consumer) and resolving the FRE version (max versao per data_referencia — openai P1 3.2); unit tickers (`…11`) falling through to the highest class rate instead of the combined per-unit rate (deepseek 2 — TAEE11's yield understated ~3×); the consistência calendar-year coverage; the DDM rate enrichment when B3 carries no rate (B3 null + DDM valid must ENRICH, not discard — openai P1 1.4); and income vs capital-return separation (restituição ≠ renda — the KPI/payout read income only).
  - **Result**: the reliability numbers a daily income investor leans on are computed on one share basis, one event basis — plausible numbers stop lying.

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

- [ ] **Ciclo ex→pagamento on Próximos pagamentos** (mistral's proposal 4, ~15 lines)
  - **Where**: Carteira → 🪙 Proventos → 📅 Próximos pagamentos (a derived column/sort).
  - **What changes**: "dinheiro em N dias" — days from today to the pay date, "sem data" events sorted last and flagged.
  - **Result**: the planning read (when does cash land, which firm rights are slowest to pay) without mental arithmetic per row.

- [ ] **Account-level cash projection** (openai's v2.1.10 review, high confidence — the projection's two omissions)
  - **Where**: Carteira → 💰 Caixa → 🔮 Projeção 90d (the walk + the overdraft flag).
  - **What changes**: the cash ledger walks each account separately, but the projection consolidates one balance — account A's cash can silently fund account B's scheduled purchase. Per-account projected balances derive the warning from the MINIMUM account balance (the consolidated curve stays as a separate view), and signed quantities carry short distributions through the walk (a short's dividend debit currently never appears).
  - **Result**: "safe cash" never again means "one account deep in overdraft while the other has the money" — the 90d warning reads the real funding constraint.

- [ ] **IRPF tax optimization advisor** (qwen's v2.1.13 review)
  - **Where**: Carteira → IR mês-a-mês (a "Sugestões" card) or its own 🎯 Otimização Fiscal tab.
  - **What changes**: tax-loss harvesting candidates respecting the 30-day wash-sale rule (positions, cost basis and tx history already exist), with the 15/17.5/20% bracket logic the IR walk already owns.
  - **Result**: before year-end the app names the sales that legally shrink the bill.

- [ ] **Dividend reinvestment planner (DRIP)** (qwen's v2.1.13 review)
  - **Where**: the 📅 Agenda rows (a "💡 Reinvestir?" affordance) + a Proventos summary card.
  - **What changes**: upcoming dividends ÷ current price = shares buyable, with the PM impact preview (announced proventos + live closes + positions all exist).
  - **Result**: "R$ 500 arriving → 12 PETR4 shares → PM moves to X" without a spreadsheet.

- [ ] **Recurring income 12-month projection** (qwen's v2.1.13 review — extends the 🔮 Planned "Renda futura")
  - **Where**: the 📅 Agenda (a "📊 Projeção 12m" tab) + a Painel card.
  - **What changes**: per-position payment-pattern history → projected monthly income with low/high confidence bands (seasonality included).
  - **Result**: the dividend calendar answers "how much per month NEXT year".

- [ ] **IRPF export** (qwen's v2.1.13 review)
  - **Where**: Carteira → 📄 Exportar para IRPF (beside the CSV export).
  - **What changes**: the Receita's importable Bens e Direitos / Rendimentos Isentos / Rendimentos Tributáveis rows from the tx + proventos + position data (the asset-code mapping is the real work).
  - **Result**: hours of manual transcription into the IRPF program become one file.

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

- [ ] **Masked-doc reconciliation beyond the pair** (mistral's F8 residual)
  - **Where**: company → 🏛️ Governança → Acionistas (the changes block).
  - **What changes**: the v2.1.13.1 round links masked↔full documents by visible digits + name WITHIN the two-filing window; the fuller version pre-normalizes the key map across ALL filings (a masked holder that appears in three filings with evolving names), plus a %FF reference-date match between the holder row and the float period.
  - **Result**: the entered/left diff survives the messiest FRE document forms.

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

- [ ] **Focus charts: one question per chart** (openai's v2.1.13 review P1)
  - **Where**: Macro → Focus (the three expectation charts + the KPI selection).
  - **What changes**: the charts currently mix forecast HORIZONS into one time series (a single survey date appearing repeatedly, median/min/max connecting different target periods); decide per chart — historical forecast evolution needs ONE fixed horizon over survey dates, the latest forecast curve reads reference periods on the x-axis with ONE snapshot. The KPI's `latest = obs[0]` also needs a deterministic horizon pick.
  - **Result**: the Focus lines stop telling two stories at once — the page becomes safe to plan forward with.

- [ ] **Macro Visão Geral: the combined snapshot** (openai's #3 of the v2.1.13 round)
  - **Where**: Macro → Visão Geral (a chart under the KPI row).
  - **What changes**: a small-multiples / rebased-indexed visualization of the policy + inflation + FX families (never one axis mixing rates, inflation and currency); the table keeps the reference role.
  - **Result**: the landing tab is a macro SNAPSHOT, not only a table.

- [ ] **Macro ↔ Mercado source disclosure + cross-links** (deepseek's P2 — the twins problem)
  - **Where**: Macro's header + Mercado's Juros/Inflação/Focus headers.
  - **What changes**: the same labels (Selic, IPCA, Focus) render from DIFFERENT databases (SGS oficial vs DDM scrape) with no authority note and no link in either direction; one source line per page + a link to the twin tab.
  - **Result**: two pages can disagree without either lying — the user knows which base each reads.

- [ ] **Inflation charts: union of dates** (openai's v2.1.13 note — the date-map's next step)
  - **Where**: Macro → Inflação (both charts).
  - **What changes**: the v2.1.13.1 round date-mapped the IGP-M series onto IPCA's labels (the positional bug); the union version preserves IGP-M-ONLY observations too (a null on the IPCA side instead of dropping the row).
  - **Result**: a month one index missed still shows on the comparison.

- [ ] **Mixed long-short donut: gross-exposure labeling** (qwen's v2.1.13 review D)
  - **Where**: Carteira → 🥥/Alocação (the allocation donut).
  - **What changes**: a book with longs + shorts renders percentages over |long| + |short| (gross exposure), which reads wrong for equity-vs-exposure questions; either label the basis explicitly or compute the equity-base read beside it.
  - **Result**: a mixed book's donut stops reading "33% VALE3" on a −100% drag position.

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

- [ ] **Opções: the exact ON/PN share class** (openai's v2.1.10 review)
  - **Where**: company → Opções (the whole tab) + the Evolução subtab.
  - **What changes**: PETR3 and PETR4 both collapse to the root "PETR" today (`TckrSymb LIKE 'PETR%'`) — a PETR3 page can show the mixed PETR3/PETR4 option history. Preserve the exact underlying class using the B3 instrument metadata (UndrlygTckrSymb1), and the "Volume" column reads "Volume financeiro (R$)" (the COTAHIST volume is BRL, not contracts) with held contracts pinned independently of the top-30 liquidity cap.
  - **Result**: a dual-class issuer's option market reads its OWN class — the composite strike, the counts and the ratio all stop mixing two books.

- [ ] **BDRX seed status exposure** (openai's v2.1.10 review)
  - **Where**: Mercado → Proventos → BDRs (a note line) + the sync status page.
  - **What changes**: `_bdrx_tickers()` silently returns [] when the BDRX index is unavailable/unsynced — a successful sync can be mistaken for complete BDR coverage. Expose the seed count (or the honest "BDRX indisponível — sem os constituintes") on the BDRs subtab.
  - **Result**: "only AAPL34 again" reads as the seed failure it is, not as "the BDRs dried up".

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
