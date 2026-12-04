<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only** (everything shipped lives in the
> [CHANGELOG](CHANGELOG.md); the architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md)).
>
> **[v2.0.20]** — the shipped items moved to the CHANGELOG (the ⭐
> table's sort/drag/chips, the IR colors + the Ação-only exemption, the
> Mensal subtab, the ratio chain, the DIR/REC universe fix); the grid
> section now also names the ⭐ table's column-drag precedent (the
> in-table drag + immediate-save flow the widget grid will reuse) and
> the exact ratio chain (ranking = 2×ticker+gap, macro = 1/3 ticker —
> --home-rank-h keeps it true today, the buckets retire it).
> The app today, in one breath: **Painel** (the landing — macro KPIs
> incl. LIVE indices/crypto/commodities, ticker KPI cards, ranking
> cards, ⭐ observados with fundamentals columns, 💼 carteiras) ·
> **Carteira** (notas PDF/planilha, IR mês a mês + export, proventos +
> heatmap + DY 12m, agenda + recorrências + preview, evolução com YOC
> 12m, alocação, caixa) · **company pages** (12 tabs) · **Macro** ·
> **Mercado** (8 families) · **Ferramentas** (Comparação · Screener ·
> Backtest) · **Sincronização** · **Configurações**.

---

## 🎛️ The Grid Painel (the user's stated next direction)

> The plan, as the user put it: "in the near future i want to be able
> to reorganize all the boxes in a grid, some of the changes we are
> doing now is to get ready for this, but you will probably have to
> change lots of the structure of how you save things, even on
> ⚙️Configurações."

The groundwork already shipped: every Painel card carries BOTH a
section-local `data-painel-key` (the current three-list editor's
identity) and a GLOBALLY UNIQUE `data-painel-id` (`macro:ibov`,
`ranking:ibov`, `ticker:PETR4` — the v2.0.19 stamp; a flat layout
cannot key on the section-local one, because the live macro `ibov`
and the ranking `ibov` collide), the direct drag-to-reorder persists
through the same three settings lists, and `--painel-gap` is defined
once. [v2.0.20] Two more precedents landed: the ⭐ table's headers
drag-reorder IN the table with one immediate PUT (the widget grid's
own interaction), and the height chain is now EXACT — the ranking
cards stretch via `--home-rank-h` so ranking = 2×ticker + gap and
macro = (ticker − 2 gaps) ÷ 3 hold at every size (the size buckets
that replace the px math inherit the same three ratios). What the full grid still needs (consulted with four external
reviews; adapted to this app's conventions — the settings file stays
the source of truth, no localStorage):

- [ ] **The flat widget layout** — one settings key
  (`painel.layout`) holding a flat list of
  `{id, section, row, col, width}` instead of the three per-section
  ordered lists. The `id` is the STABLE global identity
  (`data-painel-id`, already stamped), `section` is placement — an
  id must survive moving across sections. 3–4 normalized size buckets
  (small/medium/large/full) replace the px-var height ratios (the
  sibling-derived `--home-tk-h`/`--home-kpi-h` math retires with
  them); the migration reads the old per-section lists ONCE, keeps
  the user's order, and seeds default grid positions (the old format
  stays readable until the first grid save, then sunsets).
- [ ] **Cross-section dragging** — the drag commits `{section, row,
  col}` per widget instead of an in-section order; same immediate
  save, same ⚙️ box as the fallback editor.
- [ ] **The server payload follows** — one flat widget list per
  section key (the home payload already builds every widget type).
- [ ] **Responsive collapse** — the mobile breakpoint stacks the
  widgets in the saved order (CSS grid → single column), the grid
  coordinates stay desktop-only.
- [ ] **Configurações migration UI** — the settings page's fallback
  editors grow the grid layout key when the migration lands.

## 🖥️ Painel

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
