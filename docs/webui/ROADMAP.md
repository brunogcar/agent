<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only** (everything shipped lives in the
> [CHANGELOG](CHANGELOG.md); the architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md)).
>
> **[v2.1.0]** — THE GRID PAINEL LANDED (the user's stated next
> direction): one flat `painel.layout` ({id, section, row, col, width})
> keyed on the global data-painel-id, the cross-section drag with live
> reflow + immediate save, the size buckets replacing the px-var height
> ratios, the responsive collapse, the ⚙️ box + settings-page editors —
> the whole grid section moved to the CHANGELOG. The mistral pair
> shipped with it (the ⚠️ DARF card on the Painel + the IR
> "Prejuízos a compensar" saldo-hoje strip), and the deepseek "grid
> adapter" suggestion is moot (the renderer owns the layout now).
> The app today, in one breath: **Painel** (THE GRID — every widget
> macro/ticker/ranking/alert on one flat layout, drag anywhere, size
> buckets, ⭐ observados with fundamentals columns, 💼 carteiras) ·
> **Carteira** (notas PDF/planilha, IR mês a mês + the prejuízos strip
> + export, proventos + heatmap + DY 12m, agenda + recorrências + the
> scoped preview, evolução com YOC 12m, alocação, caixa) · **company
> pages** (12 tabs) · **Macro** · **Mercado** (8 families) ·
> **Ferramentas** (Comparação · Screener · Backtest) ·
> **Sincronização** · **Configurações**.

## 🖥️ Painel

- [ ] **Grid Painel polish** — the follow-ups the first grid round left:
  touch drag (the HTML5 drag events do not fire on touch — the ⚙️
  box's ▲▼ covers it today), a per-widget resize handle ON the card
  (beside the ⠿ grip), and a "restaurar padrão" button in the ⚙️ box
  (clears painel.layout back to the seed).
- [ ] **Intraday quotes for BR tickers** — the `data_sources/quotes`
  LIVE chain (Yahoo → TradingView → Binance → Stooq → brapi, with the
  cookie bootstrap, the parallel phases and the negative cache)
  currently covers indices, crypto and commodities; extending it to B3
  tickers (PETR4 etc.) would make the ⭐ observados and the 📊 ticker
  cards intraday-fresh too (the cotahist close stays the audit
  source).
- [ ] **Watchlist alerts** — price/dividend alerts on the ⭐
  observados (a threshold per ticker, surfaced on the Painel).

## 📊 Carteira

- [ ] **IR memória de cálculo por venda** (openai's review pick,
  ~90–95% data reuse) — a drill-down from each IR month to EVERY
  sale (ticker, BDI class, day/swing, qty, avg cost, proceeds, fees,
  realized, IRRF, loss carry) + a CSV export — reconcile the
  estimate against the broker notes. The transaction ledger + the IR
  walk already hold nearly all the inputs.
- [ ] **IR → Controle de DARFs** (openai, ~70–80% reuse) — persist
  each generated DARF's code, amount, due date, payment status and
  receipt; the ⚠️ DARF card's flags would read the real payment
  instead of "confira se já pagou" (a register closes the loop).
- [ ] **Alocação → Liquidez / prazo de saída** (openai, ~85–90%
  reuse) — each position's value as a % of the 20/60-day average
  traded value, with estimated liquidation days at 5/10/20%
  participation — the thin-B3-name exit risk the weights never show
  (positions + COTAHIST daily volume).
- [ ] **Simulador de venda isenta** (mistral, ~95% reuse) — in the
  position drawer: "venda de N ações hoje = R$ V — com as vendas
  swing de ações deste mês (R$ M) você fica isento / passa o teto de
  R$ 20 mil em R$ X, IR estimado R$ Y" — the app computes both
  halves today, never joins them at decision time.
- [ ] **Target allocation + rebalance planner** — target % per ticker
  or sector, current vs target deviation in p.p., estimated R$ to
  rebalance, a proposed buy/sell list through the existing what-if
  simulator (~85–90% of the data already computed).
- [ ] **Dividend receipt reconciliation** — mark each Agenda event as
  received (actual credit date + amount), compare expected vs actual,
  reconcile against the cash ledger; the Agenda's 30-day grace window
  becomes a real workflow.
- [ ] **Return attribution by ticker** — total return split into
  price, realized gains, dividends/JCP and fees per ticker (R$ and
  p.p. contribution), reconciled to the portfolio total.
- [ ] **90-day cash-flow projection** — the Caixa view's Projeção
  subtab: scheduled aportes/retiradas, recurring buys/sells and dated
  dividend receipts projected per account (the balance walk, the
  recurrence sweep and the Agenda rows already exist).
- [ ] **"Proventos que pararam" alert** — for each held ticker with
  ≥2 years of history, flag "sem proventos há X meses (cadência
  anterior: ~Y meses)" when the gap exceeds ~1.5× its cadence.
- [ ] **Comparar contas table** — Valor, Lucro, caixa, TWR 12m and
  XIRR per account on one read-only table at the bottom of 📈
  Desempenho (the engines are already scope-parameterized).
- [ ] **Custo ajustado column** — PM − (proventos recebidos ÷ qty)
  per position, with the resulting yield-on-cost.
- [ ] **Real return (IPCA-deflated) on Desempenho** — a "Real (IPCA)"
  toggle on the TWR curve + the nominal-vs-real pair on the 12m KPI
  (the IPCA series and the benchmark-pair math already exist).
- [ ] **Notas de tese por posição** — free-text note + target price
  per ticker in the position drawer, with "distância do alvo %".
- [ ] **Sector concentration drill-down** — click a sector ring slice
  to filter the by-ativo table and the KPIs to that sector
  (client-side; `by_sector` already carries the tickers).
- [ ] **Backup / restauração da carteira** — "Baixar backup (.json)"
  + a restore-with-validation in Configurações (the store loader's
  validated-shape + atomic-write machinery is the restore path).
- [ ] **Agenda .ics export** — VEVENTs for every dated Agenda row.
- [ ] **Caixa ocioso × CDI KPI** — the idle balance, how long it has
  been sitting, and what it would have earned at CDI.
- [ ] **Custos de corretagem / fee-drag analyzer** — fees per
  broker/account/month, fees ÷ traded volume, the fee impact on
  realized profit, JCP IRRF apart from brokerage costs (~90–95% of the
  data is already in the store).
- [ ] **Exposição a índices B3** — how much of the book rides each
  index (IBOV/SMLL), holdings shared across indices, membership
  changes between snapshots (rank_history carries them).
- [ ] **Sustentabilidade de proventos** — payout vs. lucro/FCO, DPA
  history vs. earnings growth, a per-ticker coverage badge (the
  ratios, the DVA/DRE/DFC and the proventos history all exist).
- [ ] **Central de eventos corporativos** — one audit timeline of
  splits/groupings/bonuses/inplits/rights with before/after qty+PM,
  cost-basis preservation check and warnings for suspicious factors.
- [ ] **Reinvestimento what-if** — the same book with every provento
  reinvested at the pay-date close (the replay engine + the
  price-by-date lookup already exist).
- [ ] **Desempenho vs. carteira-modelo** — the book's total return
  against its own target allocation held passively (pairs with the
  target-allocation item; the benchmark pair math exists).
- [ ] **Heatmap drill-down + por tipo** — clicking a 🔥 cell filters
  the events table to that month; Dividendo·JCP·Rendimento·Restituição
  filter pills over the heatmap/bars (the events rows carry type_key).
- [ ] **52-week range bar on the LIVE cards** — the same bar the
  📊 ticker cards wear (Yahoo's chart meta carries the 52w bounds in
  the same response the chain already parses).
- [ ] **"O que mudou" digest box** — proventos announced since the
  last visit, corporate events processed, payments inside the
  confirmation window, the day's biggest movers (one "last visit"
  stamp is the only new state).

## 🧰 Tooling / polish

- [ ] **Stress-test lab** — hypothetical shocks (a 10% equity fall, a
  ticker-specific fall, a rate/currency shock) over the current book,
  with assumptions visible and results labeled as scenarios.
- [ ] **Color-scheme expansion** — the remaining spreadsheet rules
  (transaction types in the Carteira ledger, FIIs when the user
  shares their conventions).
- [ ] **i18n honesty pass** — externalize app.js strings via
  `window.I18N` OR document pt-BR as the content language.
- [ ] **Time axis for the Ações evolução chart** — the x axis is
  categorical; a Chart.js time axis needs the date adapter vendored.
- [ ] **Dark-text variant for the low-contrast ladder bands** — 8 of
  the 48 inflation/juros bands sit under 4.5:1 (the colors are the
  user's sheets verbatim, so they stay unless asked).
- [ ] **"Como se lê" legend sheet in the .xlsx export** — one extra
  sheet mapping family → band semantics.
- [ ] **CSV export for the Screener and the Proventos Histórico** —
  the data is already in JS memory; a UTF-8 BOM CSV blob.
- [ ] **"Adicionar à Carteira" from the Screener/Comparison rows** —
  a small `+` that opens the Add Transaction modal pre-filled.
- [ ] **Recurrence execution history** — a per-rule log of attempted
  occurrences, the price source and the failure reason.

## 🔮 Planned (later)

- [ ] **Carteira templates** (qwen's declined round, riding the
  backlog) — per-account/portfolio templates (preset column sets,
  a "quality" preset, an income preset) one click away.
- [ ] **Stress-test lab** (qwen) — the book vs. historical shocks
  (IPCA/Selic/IBOV drawdowns replayed on the current positions).
- [ ] **DRIP simulator** (qwen) — every provento reinvested in the
  same ticker at the pay-date close (the replay engine + the price
  lookup already exist — deepseek's reinvestment what-if's little
  brother).
- [ ] **Tax-loss harvesting helper** (qwen) — the swing loss pool
  (now one glance away on the IR strip) matched against the
  harvestable gains + the wash-sale window warning.
- [ ] **Benchmark customizer** (qwen) — the Desempenho benchmarks
  beyond CDI/IBOV (any ticker or a custom mix).

### Agent integration
- [ ] **Agent chat tab** — embedded chat using the existing `/chat` + `/ws` endpoints.
- [ ] **Task history** — recent agent tasks with status + result preview.
- [ ] **Multiple themes** — solarized, midnight, high-contrast.
- [ ] **Keyboard shortcuts** — `/` to focus search, `g d` to go to dashboard.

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
