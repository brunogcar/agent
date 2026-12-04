<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only** (everything shipped lives in the
> [CHANGELOG](CHANGELOG.md); the architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md)).
>
> **[v2.1.2] — THE ACCOUNTING, UPDATED** (the user's rule: every
> round states what landed and what stays open). What LANDED with
> **v2.1.2**: the proventos trio UNIFIED on the Anual template (the
> third charts read the VALUE in R$ — rate × total de ações, stacked
> by type — and all three ride ONE grid side by side; the mensal yield
> line spans its gaps); the GRID MADE EASY (the evict-and-place drag —
> a drop lands AT the pointer and the covered widgets flow; the ⚙️
> add/hide/reorder preserves every placed position; the ▲▼ arrows
> retired from the widget rows); the DARF registry now SURVIVES the
> store reload (the string-id parse fix — openai 1.1 + mistral L-O1,
> both proven); the ⚠️ overflow copy, the settings help copy, the
> fresh-grid width init, the packer's no-mutation contract, the
> grid-drag legacy-slice refresh, the multi-dot fail-closed import
> and the A receber net tooltip. The openai/qwen/mistral feature
> proposals were triaged into the sections below; a Financeiro LLM
> review (the user's ask) found ZERO real defects (every candidate
> was already shipped or by-design) and its suggestions ride the
> company-pages block under Planned.
> **[v2.1.1] — THE ACCOUNTING THE LAST TWO ROUNDS OWED** (the user's
> report: "you didnt disclose all that was implemented… i dont know if
> you implemented them all, yet you didnt state clearly what you
> didnt"). What LANDED with **v2.1.0**: the whole grid checklist (the
> flat layout, the cross-section drag, the server payload slices, the
> responsive collapse, the ⚙️/settings editors) + mistral's two
> ~100%-reuse suggestions (the ⚠️ DARF card + the IR prejuízos strip)
> + the scoped 🔍 preview + the mensal 12-month pair + the Visão
> Geral charts back. What landed in **v2.1.1** (the previous round's
> gaps, closed): the ⚙️ box's ▲▼🗑️+ dead-mutation
> bug, the width AND height buckets (the row-unit grid — the user's
> ratio chain), the placement drag, the DARF-liquidado toggle, the
> proventos trio order, the openai/mistral/minimax/claude/qwen review
> sweep (13 findings fixed). What did NOT land from the v2.1.0-round
> suggestions and stays OPEN below: the proventos-futuros calendar,
> the rebalance planner, the IR memória de cálculo, the liquidez
> exit-days, the carteira/agenda Painel widgets, preço-alvo on ⭐, the
> B3-session recurrence dates, the touch drag, the resize handle ON
> the card, the per-widget options (opts), the layouts por breakpoint,
> the market-threshold alerts, the DARF in-progress forecast — each
> still listed below with its data-reuse estimate.
> The app today, in one breath: **Painel** (THE GRID, MADE EASY —
> every widget macro/ticker/ranking/alert placed freely on the
> row-unit grid, width + height buckets, the evict-and-place drag, ⭐
> observados with fundamentals columns, 💼 carteiras, the ⚠️ DARFs em
> aberto reading the paid registry) · **Carteira** (notas PDF/planilha,
> IR mês a mês + the prejuízos strip + the DARF-liquidado ✓ + export,
> proventos + heatmap + DY 12m, agenda + recorrências + the scoped
> preview, evolução com YOC 12m, alocação, caixa) · **company pages**
> (12 tabs, the proventos trio in one order + the R$ value charts) ·
> **Macro** · **Mercado** (8 families) · **Ferramentas** (Comparação ·
> Screener · Backtest) · **Sincronização** · **Configurações**.

## 🖥️ Painel

- [ ] **Grid Painel polish** — the follow-ups the grid rounds left:
  touch drag (the HTML5 drag events do not fire on touch — since
  v2.1.2 the ⚙️ box's ⠿ covers only the reading order and the grid
  drag itself stays mouse-only), a per-widget resize handle ON the
  card (beside the ⠿ grip — the ⚙️ box's width+height selects shipped
  in v2.1.1; the on-card handle is the same write one gesture away),
  a "restaurar padrão" button in the ⚙️ box (clears painel.layout back
  to the seed — the seed itself stays fresh since v2.1.1's derived
  slices), and the layout undo/clipboard (the drag-level
  cancel-restore shipped; the ⚙️-level "↩️ Desfazer a última
  alteração" + 📋 copiar / 📥 colar o layout remain — minimax F3,
  qwen's suggestion).
- [ ] **Proventos futuros — calendário de caixa** (openai + minimax
  F1, ~90% reuse) — the Carteira → Proventos "Previsão" subtab: every
  expected dividend/JCP/FII payment in the next 30/60/90 days with
  the entitled quantity and the paid/pending status; a natural second
  `alert:` card for the Painel (the agenda_report rows already carry
  pay dates, firm/estimado and net values).
- [ ] **Carteira widget on the Painel** (mistral, ~70% reuse) — one
  grid card: patrimônio total, resultado do dia, resultado do mês,
  caixa disponível per scope (positions() and portfolio_perf already
  compute them; a fifth widget family + one catalog entry is the new
  part).
- [ ] **Agenda de caixa — próximos 30 dias** (minimax F1's other
  half) — one `alert:`-family card listing every dated cash event
  (recurrence occurrences, proventos pay dates, DARF vencimentos)
  with the projected balance after each.
- [ ] **Preço-alvo no ⭐ observados** (mistral, ~85% reuse) — an
  editable "Alvo" column + a badge when the quote crosses it (one
  settings key + one column; could surface as an alert-family card
  later).
- [ ] **Dia útil nas recorrências** (mistral, ~60% reuse) — an
  optional "mover para o próximo dia útil" per rule (or a global
  default): an occurrence on a weekend/holiday books at the next B3
  session's close (the cotahist session calendar is already queried
  everywhere).
- [ ] **Alerta de limiar de mercado** (claude, S–M) — a fifth alert
  family ("IPCA 12m > 5%", "Selic mudou", "BOVA11 cai > 3%") reading
  the SGS series + the live quotes chain (the rule storage is the new
  part).
- [ ] **Previsão de DARF do mês em curso** (claude, S) — the ⏳
  in-progress item shows the running estimate with a "se vender X
  até o fim do mês" note on the R$ 20k exemption margin (both halves
  are already computed by the IR walk).
- [ ] **Per-widget options inside the layout entry** (minimax F4 +
  claude 5 + qwen flags) — an `opts` passthrough per entry
  (row counts, range selectors — "this card 5 rows, that one 10");
  the v2.1.1 coerce round-trips {id, section, row, col, width,
  height} — adding `opts` means extending BOTH the join and the
  parser in settings.py + both packers, consciously (the round-trip
  is the contract).
- [ ] **Layouts por breakpoint / "Salvar como…"** (claude + minimax
  flags) — named layouts (Trabalho, Casa, Mobile) with a quick
  switcher in the ⚙️ box; needs the second key's naming convention
  + a payload-version bump (the memo keys on the layout JSON).
- [ ] **Widget-level force refresh 🔄** (qwen, ~90% reuse) — a
  refresh icon per grid card that bypasses the TTL for just that
  widget's endpoint (?force=1 on HomeService's cache).
- [ ] **Recurrence backtest** (qwen, ~80% reuse) — "what if this
  rule had run for the last 12 months": PM and return vs the
  historical closes (the recurrence dates + the cotahist series
  already exist).
- [ ] **Snapshot do Painel do dia 📸** (minimax F5, ~50% reuse) — a
  "📸" capture of the grid as PNG + a dated gallery.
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
- [ ] **IR → Controle de DARFs — the FULL lifecycle** (openai; the
  v2.1.1 half already SHIPPED: the "DARF liquidado" toggle on the IR
  month table + the ⚠️ Painel card reading the registry — a paid
  month never alarms again). What remains open: the payment STATUS
  ladder (aguardando · pago parcialmente · divergência · vencido),
  the ACTUAL paid amount + date + reference, the difference vs the
  estimate, and the receipt attachment.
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

- [ ] **Company > Financeiro — the Red Flags detections the LLM review
  picked** (the v2.1.2 Financeiro review — zero real defects found,
  these are the NEW detections it proposed): receivables growing
  faster than revenue (BPA 1.01.03 vs DRE 3.01, ~85% reuse),
  inventory build-up vs COGS (BPA 1.01.04 vs DRE 3.02, ~85%), and a
  sudden-margin-jump check (|Δ margem líquida| > 500bps YoY, ~90%).
  Auditor changes and related-party transactions need data the
  cache does not carry yet — deferred.
- [ ] **Company > Financeiro — the tab improvements the LLM review
  picked** (same review): a ratio trend chart under the Trajetória
  Anual (ROE/ROIC, D/E, giro — 100% reuse), a FCO − FCI = FCL
  capital-allocation card (100%), a competitor benchmark column on
  Margens/Ratios (~80%), and a WACC what-if calculator (~60%).
  (Also from the v2.1.1 reviews, still open: the FCO-vs-Lucro quality
  chart and the DVA per-exercício payout table — ~80–90% reuse each.)
- [ ] **Atribuição de rentabilidade por ativo** (openai's v2.1.1 pick,
  ~85% reuse) — Carteira → Performance: each ticker's contribution to
  the portfolio return (price ± , proventos, contribuição em R$/%).
- [ ] **Matriz de correlação ativos × macro** (openai, ~90% reuse) —
  Mercado: PETR4×IBOV, IVVB11×USD/BRL, FIIs×Selic over selectable
  windows (COTAHIST + the macro series).
- [ ] **Qualidade e consistência dos proventos** (openai, ~95% reuse)
  — Proventos → Consistência: CAGR 3/5A, anos consecutivos,
  volatilidade, mix Dividendo×JCP, a classification
  (crescimento consistente · estável · irregular · redução).
- [ ] **Ranking de DY 12m da carteira** (mistral, ~80% reuse) — one
  table (and/or a `ranking:` widget) with every held ticker's DY 12m
  ladder side by side.
- [ ] **Payback de proventos** (mistral, ~85% reuse) — a Posições
  "custo coberto" column: proventos acumulados ÷ custo (the
  years-to-payback tooltip).
- [ ] **Card do Painel: Proventos ano×mês** (mistral, ~70% reuse) —
  the 🔥 heatmap as a grid-native `ranking:` card.
- [ ] **Meta de renda passiva** (mistral, ~90% reuse) — one settings
  key + the renda passiva progress read ("R$ 812 de R$ 1.000 · 81%").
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
