<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only** (everything shipped lives in the
> [CHANGELOG](CHANGELOG.md); the architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md)).
>
> **How to read every item below** — each one now answers the three
> questions you asked ("most of the items there i dont know what will
> do, what it will implement, etc"):
>   - **Onde** — the exact page → view → section where it lands (and
>     what it modifies);
>   - **O que muda** — what gets built (backend + frontend, one line);
>   - **Resultado** — what YOU will see/do when it ships.
>
> **[v2.1.6] — THE ACCOUNTING** (the user's rule: every round
> states what landed and what stays open). What LANDED with
> **v2.1.6** (the second five-LLM review round — openai · deepseek ·
> mistral · minimax · qwen): the user's four reports first — the 🌱
> Sustentabilidade's dead `payout` key (the ratios dict NEVER carries
> one — mistral 1, proven by registry execution) + the LIVE-B3-fetch
> stampede that made it read "⏳ Calculando" forever (an FII's partial
> bridge row re-fetched on every parallel engine call — one attempt
> per ticker per process now, plus the parallel per-ticker walk); the
> 🥧 Alocação split into SUB-TABS (🏭 Por setor · 🎯 Por ativo · 🎯
> Meta · 💧 Liquidez / prazo de saída — the four sections that
> scrolled as one page, the Proventos pill pattern); the 🔥 heatmap
> reading the full "R$ …,xx" in every cell (the compact "682" was a
> mystery number), month + Total columns right-aligned; the 📅
> widgets listing EVERY announced provento / empresa (the "+N outros"
> cap retired — the card's own scroll owns the height) and the
> demonstrações TODOS scoped to B3 ações via the UNION of instruments
> + cotahist BDI (never fail-open — openai 12). Then the review
> fixes: the UNIT guard by BDI + spec instead of the "11" suffix
> (minimax 1 — FIIs/ETFs recover their legitimate market cap; the
> registry EV path guards too, via the one shares_at guard); 🧮
> Atribuição nets JCP at the ledger's own _net_rate and books a
> short's distribution as the NEGATIVE provento it is (openai 2+9);
> the IR loss pools split per CATEGORIA in swing AND day (mistral 3 —
> the note's own "pools separados" finally true; the saldo strip
> carries the split); the 🎯 Meta route answers 400 with the service's
> PT-BR words (was a 500 — minimax 3), a rejected edit RESTORES the
> old target (openai 10) and a sold ticker's target keeps its row
> (openai 11 — target ∪ holdings, so a meta can also propose the
> buy); the layout round-trip is positional-safe (an empty height
> never shifts the opts into its slot; separator-carrying opts values
> drop the PAIR, never the widget — minimax 2 + openai 13); an
> unsafe receipt filename never unlinks outside the receipts dir
> (openai 14, parse + delete); each account's own receipt mark owns
> its own 30-day grace (openai 1 — no more cross-account leak);
> DIR/REC volume and zero-volume pregões stay out of the liquidez
> read + the "negociou em N de M pregões" column RENDERS at last
> (openai 8 + mistral 7 + minimax 4); and the Histórico hardening —
> the ROE/ROIC/ROA/margens distributions count the LOSS YEARS (the
> engines null them; the rows' own components recompute the signed
> ratio — deepseek 1), a distribution under 8 observations reads "—
> amostra insuficiente" (deepseek 2), a persisted >2× step (a
> desdobramento the unadjusted series can't survive) refuses the
> verdict (minimax P1), a month without a valid reading KEEPS its
> slot (the chart line BREAKS instead of connecting through the loss
> quarter — deepseek 3), the Atual cell carries its reading date and
> the Percentil its N (mistral 5 + openai 17), ONE percentile
> convention with the quartiles (deepseek 5), the one-series build
> (every metric's history walked TWICE per build — deepseek 4), the
> build failures on stderr (mistral 5) and the fingerprint now covers
> FRE + B3/DDM dividends (gen6 — openai 4). **Test baseline:**
> 814 webui tests green (28 new this round) + the known env set
> unchanged.

> **[v2.1.5] — THE ACCOUNTING** (the user's rule: every round
> states what landed and what stays open). What LANDED with
> **v2.1.5** (the LLM-review round — openai · deepseek · mistral ·
> minimax · claude, all five read): the headline IR fix (scope
> `Todos` walked EVERY user's accounts into EVERY user's CPF rows —
> proven by execution twice; now each user reads only their own
> book) + FII swing gains at the REAL 20% rate + the IRRF credit
> carried month to month + DARFs under R$ 10 accumulating into the
> next month (December pays the rest) + the in-progress month's
> "se vender até R$ X" exemption margin; the Valuation Red Flags
> cluster (negative equity/EBITDA/EBIT/lucro now WARN instead of
> reading "Sem dado"/"✓ OK", the unit-ticker market cap guard, the
> EV never silently equal to market cap, the price-freshness row,
> engine failures on stderr, percentile edge cases); the liquidez
> average over the MARKET's sessions (a paper printing 1 day in 5
> read 5× too liquid) with the "negociou em N de M pregões"
> disclosure; the receipt-mark key fix (a "não recebi" no longer
> vanishes past the 30-day grace); the Painel grid polish (touch
> drag, ♻️ restaurar padrão, ↩️ desfazer, 📋/📥 copiar/colar layout,
> ✕ hide, the ⠿ grip on the LEFT, the packer overlap fix); the
> per-widget `opts` (🃏 ranking rows 5/10); the 📅 widgets reading
> every ANNOUNCED provento (ex OR pay still ahead — the old SQL
> dropped past-ex/future-pay rows) and the demonstrações TODOS
> scoped to real B3 ações (SHARES · EQUITY-CASH); and the Carteira
> features: 🔮 Previsão (the 30/60/90-day cash calendar), 🌱
> Sustentabilidade (payout badges per held payer — also on the
> company Proventos tab), 🏢 Eventos (the corporate-action audit
> timeline), 🧮 Atribuição (the per-ticker price/realizado/
> proventos split), 🎯 Meta (target weights + the rebalance list
> feeding the "e se" simulator) and the 🔥 heatmap drill-down +
> type pills. Nine ROADMAP items below SHIPPED and left this list.
> **[v2.1.4] — THE ACCOUNTING, UPDATED** (the user's rule: every round
> states what landed and what stays open). What LANDED with **v2.1.4**:
> the proventos visão geral in MONTHLY granularity (Composição Mensal
> por Tipo + Yield de cada mês over the whole recorded history — and
> the one-line chart texts); the mensal trio following the header
> pattern of every other page + the Histórico chart per-year with ALL
> 12 months; the 📅 widgets with TABS (Minha carteira ↔ Todos) reading
> DPA + data com (proventos) and the countdown (demonstrações), with
> My assets = only what you CURRENTLY own; the IR MEMÓRIA DE CÁLCULO
> POR VENDA (the 🔍 vendas drill-down per month + the CSV export); the
> DARF FULL LIFECYCLE (the 💳 payments registry — valor pago, data,
> referência, comprovante — and the derived status ladder: aguardando ·
> pago parcialmente · divergência · vencido · pago, on the IR row, the
> ⚠️ Painel card and the dialog); ALOCAÇÃO → 💧 LIQUIDEZ / PRAZO DE
> SAÍDA (each position vs the 20/60-day average traded volume + exit
> days at 5/10/20% participation); and the AGENDA RECEIPT
> RECONCILIATION (📥 Recebimentos — presumed received by default, with
> ✓ conferir / 🚨 não recebi / ↩ presumir). The four Carteira items
> below (IR memória · DARF lifecycle · liquidez · receipt
> reconciliation) SHIPPED and left this list.
> The app today, in one breath: **Painel** (THE GRID — every widget
> macro/ticker/ranking/alert placed freely, width + height buckets,
> move by ⠿, resize by ◢; the 📅 tabbed widgets; ⭐ observados with
> fundamentals columns; the ⚠️ DARF card reading the payments) ·
> **Carteira** (notas PDF/planilha, IR mês a mês + memória por venda +
> DARF lifecycle, proventos + heatmap + DY 12m, agenda + recebimentos
> + recorrências, evolução, alocação + liquidez, caixa) · **company
> pages** (12 tabs, the proventos trio monthly in visão geral) ·
> **Macro** · **Mercado** (8 families) · **Ferramentas** (Comparação ·
> Screener · Backtest) · **Sincronização** · **Configurações**.

## 🖥️ Painel

- [ ] **Carteira widget on the Painel** (mistral, ~70% reuse)
  - **Onde**: the Painel (a new grid card family — add via ⚙️).
  - **O que muda**: one card: patrimônio total, resultado do dia, resultado do mês, caixa disponível per scope (positions() and portfolio_perf already compute them; a fifth widget family + one catalog entry is the new part).
  - **Resultado**: your portfolio's headline numbers live on the Painel next to the macro cards — no click into the Carteira.

- [ ] **Agenda de caixa — próximos 30 dias** (minimax F1's other half)
  - **Onde**: the Painel's ⚠️ Avisos family (a new card).
  - **O que muda**: one card listing every dated cash event (recurrence occurrences, proventos pay dates, DARF vencimentos) with the projected balance after each.
  - **Resultado**: a 30-day cash calendar on the Painel — "what lands and what leaves, in order".

- [ ] **Preço-alvo no ⭐ observados** (mistral, ~85% reuse)
  - **Onde**: Painel → ⭐ Tickers Observados (a new "Alvo" column).
  - **O que muda**: an editable target price per watched ticker + a badge when the quote crosses it (one settings key + one column).
  - **Resultado**: the watchlist tells you when a ticker hits your own number — the badge flags the crossing.

- [ ] **Dia útil nas recorrências** (mistral, ~60% reuse)
  - **Onde**: Carteira → 🔁 Agendamentos (the rule form) — an optional "mover para o próximo dia útil" per rule.
  - **O que muda**: an occurrence landing on a weekend/holiday books at the next B3 session's close (the cotahist session calendar is already queried everywhere).
  - **Resultado**: your monthly buys never again book on a closed day — the occurrence rides the next real session.

- [ ] **Alerta de limiar de mercado** (claude, S–M)
  - **Onde**: the Painel's ⚠️ Avisos family (a fifth alert kind) + the Configurações (the rule form).
  - **O que muda**: rule storage + evaluation over the SGS series and the live quotes chain ("IPCA 12m > 5%", "Selic mudou", "BOVA11 cai > 3%").
  - **Resultado**: the Painel alarms on MARKET conditions, not just your own book.

- [ ] **Layouts por breakpoint / "Salvar como…"** (claude + minimax flags)
  - **Onde**: the ⚙️ Gerenciar Painel box (a layout switcher).
  - **O que muda**: named layouts (Trabalho, Casa, Mobile) with a quick switcher; a second settings key's naming convention + a payload-version bump.
  - **Resultado**: one click flips the whole grid between your saved arrangements — the mobile layout stops being a compromise.

- [ ] **Widget-level force refresh 🔄** (qwen, ~90% reuse)
  - **Onde**: every grid card (a small 🔄 icon on the card's header).
  - **O que muda**: a per-widget refresh that bypasses the TTL for just that widget's data (?force=1 on HomeService's cache).
  - **Resultado**: after a sync you refresh ONLY the card you are looking at — no full page reload.

- [ ] **Recurrence backtest** (qwen, ~80% reuse)
  - **Onde**: Carteira → 📅 Agenda → 🔁 Agendamentos (a "📊 e se tivesse rodado?" button per rule).
  - **O que muda**: "what if this rule had run for the last 12 months" — PM and return vs the historical closes (the recurrence dates + the cotahist series already exist).
  - **Resultado**: before committing a monthly buy you see what the rule would have done over the last year.

- [ ] **Snapshot do Painel do dia 📸** (minimax F5, ~50% reuse)
  - **Onde**: the Painel (a 📸 button beside the grid) + a dated gallery.
  - **O que muda**: a canvas capture of the grid as PNG + the gallery page/section.
  - **Resultado**: you can keep today's Painel — the same way you keep a broker's daily statement.

- [ ] **Intraday quotes for BR tickers**
  - **Onde**: the ⭐ observados and the 📊 ticker cards (the whole live chain).
  - **O que muda**: the `data_sources/quotes` LIVE chain (Yahoo → TradingView → Binance → Stooq → brapi, with the cookie bootstrap, the parallel phases and the negative cache) currently covers indices, crypto and commodities; extending it to B3 tickers (PETR4 etc.).
  - **Resultado**: the watchlist prices move DURING the session — the cotahist close stays the audit source.

- [ ] **Watchlist alerts**
  - **Onde**: Painel → ⭐ Tickers Observados + the ⚠️ Avisos card.
  - **O que muda**: a price/dividend threshold per watched ticker, surfaced on the Painel.
  - **Resultado**: the watchlist alarms you — "PETR4 crossed 38", "VALE3 ex-date tomorrow".

## 📊 Carteira

- [ ] **Simulador de venda isenta** (mistral, ~95% reuse)
  - **Onde**: Carteira → 🏦 conta → Posições (the position drawer — the 🔍 detail panel).
  - **O que muda**: "venda de N ações hoje = R$ V — com as vendas swing de ações deste mês (R$ M) você fica isento / passa o teto de R$ 20 mil em R$ X, IR estimado R$ Y" (the app computes both halves today, never joins them at decision time).
  - **Resultado**: before selling, the drawer answers "does THIS sale cost me tax?" in one line.

- [ ] **90-day cash-flow projection**
  - **Onde**: Carteira → 🏦 conta → 💰 Caixa (a "Projeção" subtab).
  - **O que muda**: scheduled aportes/retiradas, recurring buys/sells and dated dividend receipts projected per account (the balance walk, the recurrence sweep and the Agenda rows already exist).
  - **Resultado**: the projected account balance for the next 90 days — overdraft before it happens.

- [ ] **"Proventos que pararam" alert**
  - **Onde**: the Painel's ⚠️ Avisos family (a new card) — reading the 📅 Agenda's history.
  - **O que muda**: for each held ticker with ≥2 years of history, flag "sem proventos há X meses (cadência anterior: ~Y meses)" when the gap exceeds ~1.5× its cadence.
  - **Resultado**: a payer that quietly stopped paying gets a card on the Painel — before you notice by accident.

- [ ] **Comparar contas table**
  - **Onde**: Carteira → 🏦 conta → 📈 Evolução (a read-only table at the bottom).
  - **O que muda**: Valor, Lucro, caixa, TWR 12m and XIRR per account on one table (the engines are already scope-parameterized).
  - **Resultado**: the "which broker is doing better" answer without clicking account to account.

- [ ] **Custo ajustado column**
  - **Onde**: Carteira → 🏦 conta → Posições (a new column + the drawer).
  - **O que muda**: PM − (proventos recebidos ÷ qty) per position, with the resulting yield-on-cost.
  - **Resultado**: the positions table shows what your shares REALLY cost after the dividends paid you back.

- [ ] **Real return (IPCA-deflated) on Desempenho**
  - **Onde**: Carteira → 🏦 conta → 📈 Evolução (a "Real (IPCA)" toggle).
  - **O que muda**: the TWR curve + the 12m KPI read IPCA-deflated (the IPCA series and the benchmark-pair math already exist).
  - **Resultado**: "did I beat INFLATION?" in one toggle — the real curve beside the nominal one.

- [ ] **Notas de tese por posição**
  - **Onde**: Carteira → Posições → the position drawer (a free-text note + target price field).
  - **O que muda**: a note + target price per ticker in the drawer, with "distância do alvo %".
  - **Resultado**: your investment thesis lives next to the position — not in a separate file.

- [ ] **Sector concentration drill-down**
  - **Onde**: Carteira → 🥧 Alocação (the 🏭 Por setor ring + table).
  - **O que muda**: clicking a sector ring slice filters the 🎯 Por ativo table and the KPIs to that sector (client-side; `by_sector` already carries the tickers).
  - **Resultado**: the donut becomes a filter — click "Energia" and everything reads Energia-only.

- [ ] **Backup / restauração da carteira**
  - **Onde**: Configurações (a " 💾 Backup" section).
  - **O que muda**: "Baixar backup (.json)" + a restore-with-validation (the store loader's validated-shape + atomic-write machinery is the restore path).
  - **Resultado**: one click saves the whole book; a restore is validated, never a gamble.

- [ ] **Agenda .ics export**
  - **Onde**: Carteira → 📅 Agenda (an "⬇ .ics" button).
  - **O que muda**: VEVENTs for every dated Agenda row.
  - **Resultado**: the proventos/DARF dates land in your Google/Apple calendar.

- [ ] **Caixa ocioso × CDI KPI**
  - **Onde**: Carteira → 💰 Caixa (a KPI card).
  - **O que muda**: the idle balance, how long it has been sitting, and what it would have earned at CDI.
  - **Resultado**: the "my cash is doing nothing" number — in reais.

- [ ] **Custos de corretagem / fee-drag analyzer** (~90–95% reuse)
  - **Onde**: Carteira → 📈 Evolução (a "Taxas" section) or its own subtab.
  - **O que muda**: fees per broker/account/month, fees ÷ traded volume, the fee impact on realized profit (the data is already in the store).
  - **Resultado**: what your brokers really cost you, per account, per month.

- [ ] **Exposição a índices B3**
  - **Onde**: Carteira → 🥧 Alocação (a "Índices" read) or the Painel.
  - **O que muda**: how much of the book rides each index (IBOV/SMLL), holdings shared across indices, membership changes between snapshots (rank_history carries them).
  - **Resultado**: "am I really diversified?" — the index-overlap view.

- [ ] **Reinvestimento what-if**
  - **Onde**: Carteira → 📈 Evolução (a "DRIP" toggle on the simulator).
  - **O que muda**: the same book with every provento reinvested at the pay-date close (the replay engine + the price-by-date lookup already exist).
  - **Resultado**: "how much more would I have if I had reinvested every dividend?" — one toggle.

- [ ] **Desempenho vs. carteira-modelo**
  - **Onde**: Carteira → 📈 Evolução (a benchmark line).
  - **O que muda**: the book's total return against its own target allocation held passively (pairs with the target-allocation item; the benchmark pair math exists).
  - **Resultado**: "am I beating my own plan?" — the passive-me line beside the real one.

- [ ] **52-week range bar on the LIVE cards**
  - **Onde**: the Painel's ⭐ observados + ticker cards (the live-quote variant).
  - **O que muda**: the same bar the 📊 ticker cards wear (Yahoo's chart meta carries the 52w bounds in the same response the chain already parses).
  - **Resultado**: the live cards show where in the 52-week range the price sits — intraday.

- [ ] **"O que mudou" digest box**
  - **Onde**: the Painel (a top-of-page digest box).
  - **O que muda**: proventos announced since the last visit, corporate events processed, payments inside the confirmation window, the day's biggest movers (one "last visit" stamp is the only new state).
  - **Resultado**: opening the app answers "what happened while I was away" in one glance.

## 🧰 Tooling / polish

- [ ] **Stress-test lab**
  - **Onde**: Ferramentas (its own page section, beside the Screener).
  - **O que muda**: hypothetical shocks (a 10% equity fall, a ticker-specific fall, a rate/currency shock) over the current book, with assumptions visible and results labeled as scenarios.
  - **Resultado**: "what a 2008 does to me" — per-ticker and total, in reais.

- [ ] **Color-scheme expansion**
  - **Onde**: the Carteira ledger's transaction types (+ FIIs when you share your conventions).
  - **O que muda**: the remaining spreadsheet color rules wired to the existing palette system.
  - **Resultado**: every transaction type wears the color your sheets use.

- [ ] **i18n honesty pass**
  - **Onde**: the whole WebUI (a one-time sweep).
  - **O que muda**: externalize app.js strings via `window.I18N` OR document pt-BR as the content language.
  - **Resultado**: the language contract is explicit — no mixed-language surprises.

- [ ] **Time axis for the Ações evolução chart**
  - **Onde**: Mercado → Ações (the evolução chart).
  - **O que muda**: the categorical x axis becomes a Chart.js time axis (the date adapter vendored).
  - **Resultado**: gaps (holidays) stop stretching — the axis reads real time.

- [ ] **Dark-text variant for the low-contrast ladder bands**
  - **Onde**: the inflation/juros band tables (the 8 bands under 4.5:1).
  - **O que muda**: a dark-text variant per band (the colors are your sheets verbatim, so they stay unless you ask).
  - **Resultado**: the pastel bands stay readable in both themes.

- [ ] **"Como se lê" legend sheet in the .xlsx export**
  - **Onde**: the .xlsx exports (one extra sheet).
  - **O que muda**: one extra sheet mapping family → band semantics.
  - **Resultado**: whoever opens the sheet reads the color legend without asking.

- [ ] **CSV export for the Screener and the Proventos Histórico**
  - **Onde**: Ferramentas → Screener + company → Proventos → Histórico (⬇ buttons).
  - **O que muda**: the data is already in JS memory; a UTF-8 BOM CSV blob.
  - **Resultado**: every table you look at can leave the app as a file.

- [ ] **"Adicionar à Carteira" from the Screener/Comparison rows**
  - **Onde**: Ferramentas → Screener / Comparação (a `+` on each row).
  - **O que muda**: a small `+` that opens the Add Transaction modal pre-filled.
  - **Resultado**: from research to position in one click — no retyping the ticker.

- [ ] **Recurrence execution history**
  - **Onde**: Carteira → 📅 Agenda → 🔁 (a per-rule log).
  - **O que muda**: a per-rule log of attempted occurrences, the price source and the failure reason.
  - **Resultado**: "why didn't my monthly buy run?" answered by the rule's own log.

## 🔮 Planned (later)

- [ ] **Company > Financeiro — the Red Flags detections the LLM review picked** (the v2.1.2 Financeiro review — zero real defects found, these are the NEW detections it proposed)
  - **Onde**: company → Financeiro → ⚠️ Red Flags (new checks inside the existing subtab).
  - **O que muda**: receivables growing faster than revenue (BPA 1.01.03 vs DRE 3.01, ~85% reuse), inventory build-up vs COGS (BPA 1.01.04 vs DRE 3.02, ~85%), and a sudden-margin-jump check (|Δ margem líquida| > 500bps YoY, ~90%). Auditor changes and related-party transactions need data the cache does not carry yet — deferred.
  - **Resultado**: three new automatic checks on every company's Red Flags subtab — "contas a receber crescendo mais que a receita" flagged with the numbers.

- [ ] **Company > Financeiro — the tab improvements the LLM review picked** (same review)
  - **Onde**: company → Financeiro (new cards/charts inside the existing tab).
  - **O que muda**: a ratio trend chart under the Trajetória Anual (ROE/ROIC, D/E, giro — 100% reuse), a FCO − FCI = FCL capital-allocation card (100%), a competitor benchmark column on Margens/Ratios (~80%), and a WACC what-if calculator (~60%). (Also from the v2.1.1 reviews, still open: the FCO-vs-Lucro quality chart and the DVA per-exercício payout table — ~80–90% reuse each.)
  - **Resultado**: the Financeiro tab answers "is ROE improving?" (chart), "where did the cash go?" (card) and "is my company cheaper than its peers?" (column).

- [ ] **Atribuição de rentabilidade por ativo** (openai's v2.1.1 pick, ~85% reuse)
  - **Onde**: Carteira → 📈 Evolução (a per-ticker attribution table).
  - **O que muda**: each ticker's contribution to the portfolio return (price ±, proventos, contribuição em R$/%).
  - **Resultado**: the leaderboard of what actually drove your return.

- [ ] **Matriz de correlação ativos × macro** (openai, ~90% reuse)
  - **Onde**: Mercado (a "Correlações" section).
  - **O que muda**: PETR4×IBOV, IVVB11×USD/BRL, FIIs×Selic over selectable windows (COTAHIST + the macro series).
  - **Resultado**: a correlation matrix — "what actually moves with what" on selectable windows.

- [ ] **Qualidade e consistência dos proventos** (openai, ~95% reuse)
  - **Onde**: company → Proventos (a "Consistência" read on the visão geral).
  - **O que muda**: CAGR 3/5A, anos consecutivos, volatilidade, mix Dividendo×JCP, a classification (crescimento consistente · estável · irregular · redução).
  - **Resultado**: each payer wears a consistency label — the "é pagador confiável?" answer.

- [ ] **Ranking de DY 12m da carteira** (mistral, ~80% reuse)
  - **Onde**: Carteira → 🪙 Proventos (a table) and/or a `ranking:` Painel card.
  - **O que muda**: every held ticker's DY 12m ladder side by side.
  - **Resultado**: your own DY leaderboard — the income view of the book.

- [ ] **Payback de proventos** (mistral, ~85% reuse)
  - **Onde**: Carteira → Posições (a "custo coberto" column).
  - **O que muda**: proventos acumulados ÷ custo (the years-to-payback tooltip).
  - **Resultado**: "how many years until the dividends paid the whole position" per line.

- [ ] **Card do Painel: Proventos ano×mês** (mistral, ~70% reuse)
  - **Onde**: the Painel (a `ranking:`-family card).
  - **O que muda**: the 🔥 heatmap as a grid-native card.
  - **Resultado**: the seasonality heatmap lives on the Painel, not only inside the Carteira.

- [ ] **Meta de renda passiva** (mistral, ~90% reuse)
  - **Onde**: Carteira → 🪙 Proventos (a progress KPI) + one settings key.
  - **O que muda**: the renda passiva progress read ("R$ 812 de R$ 1.000 · 81%").
  - **Resultado**: your passive-income goal with a progress bar — the number you are actually working toward.

- [ ] **Carteira templates** (qwen's declined round, riding the backlog)
  - **Onde**: Configurações → Carteira (a templates section).
  - **O que muda**: per-account/portfolio templates (preset column sets, a "quality" preset, an income preset) one click away.
  - **Resultado**: switch the positions table between "quality" and "income" column sets per click.

- [ ] **Stress-test lab** (qwen)
  - **Onde**: Ferramentas (the stress-test's historical variant).
  - **O que muda**: the book vs. historical shocks (IPCA/Selic/IBOV drawdowns replayed on the current positions).
  - **Resultado**: "how would TODAY'S book have lived through 2008/2013/2020?" — in reais.

- [ ] **DRIP simulator** (qwen)
  - **Onde**: Carteira → 📈 Evolução (the reinvestment what-if's little brother).
  - **O que muda**: every provento reinvested in the same ticker at the pay-date close (the replay engine + the price lookup already exist).
  - **Resultado**: the per-ticker "if I had always reinvested" number.

- [ ] **Tax-loss harvesting helper** (qwen)
  - **Onde**: Carteira → 🧾 IR (beside the prejuízos strip).
  - **O que muda**: the swing loss pool (one glance away on the IR strip) matched against the harvestable gains + the wash-sale window warning.
  - **Resultado**: "sell X today to harvest R$ Y of losses without a wash sale" — the December read.

- [ ] **Benchmark customizer** (qwen)
  - **Onde**: Carteira → 📈 Evolução (the benchmark picker).
  - **O que muda**: the benchmarks beyond CDI/IBOV (any ticker or a custom mix).
  - **Resultado**: compare your book against whatever you consider your real benchmark.

### Agent integration
- [ ] **Agent chat tab**
  - **Onde**: the WebUI's own tab bar (a ninth tab).
  - **O que muda**: embedded chat using the existing `/chat` + `/ws` endpoints.
  - **Resultado**: talk to the agent without leaving the app.
- [ ] **Task history**
  - **Onde**: the Agent tab's side panel.
  - **O que muda**: recent agent tasks with status + result preview.
  - **Resultado**: what the agent did while you were away.
- [ ] **Multiple themes**
  - **Onde**: Configurações → Aparência.
  - **O que muda**: solarized, midnight, high-contrast theme JSONs (the theme system already loads JSON).
  - **Resultado**: the look you like, switchable.
- [ ] **Keyboard shortcuts**
  - **Onde**: the whole app.
  - **O que muda**: `/` to focus search, `g d` to go to dashboard.
  - **Resultado**: the app answers the keyboard the way a daily tool should.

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
