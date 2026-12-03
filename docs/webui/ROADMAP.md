<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Roadmap

> What's next for the Brazilian Financial Data WebUI — **open work
> only**.
>
> **[v1.28.4] Pruned** — everything shipped lives in the
> [CHANGELOG](CHANGELOG.md) (one topic summary per version); the
> per-feature essays and the struck-through shipped items are gone.
> The app today, in one breath: **Painel** (the landing) · **Carteira**
> (portfolio — notas PDF, IR, proventos, evolução, alocação) ·
> **company pages** (12 tabs, Histórico → Backtest) · **Macro** ·
> **Mercado** (8 families) · **Ferramentas** (Comparação · Screener ·
> Backtest, cross-linked) · **Sincronização** · **Configurações** ·
> the 📜 system-log drawer. The architecture lives in
> [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 🔄 Next Up

### Polish
- [x] **Theme accent color** — SHIPPED in v2.0.7 (`ui.accent` in Configurações → Aparência: Turquesa/Azul/Violeta/Laranja; cookie-backed like `ui.theme`, `<html data-accent>` + app.css's per-theme `--brand/--accent/--brand-dim` overrides; the charts sample the vars on render).
- [ ] **Color-scheme expansion (next waves)** — the v1.28.6 registry now holds cargo/tipo/ativo/ticker/ISIN (vocab.py), the proventos pastels (proventos.py), the eventos dark set (eventos.py) and the DPA value ranking (dpa.py), all live on the company page + Mercado. Next: the user's remaining spreadsheet rules — transaction types in the Carteira ledger, FIIs (when the user shares their sheet conventions) — each one a dict + helper in the registry, the client mirrors only what it must.
- [ ] **i18n honesty pass** — externalize app.js strings via a `window.I18N` dump OR document pt-BR as the content language and keep en-US for the shell.
- [x] **Accessibility (the remaining half)** — SHIPPED in v2.0.7: every chart canvas wears role="img" + an aria-label read from its section's title (ONE MutationObserver covers every render path), and the search dropdown answers ↓/↑/Enter/Esc (the walk wraps through the input itself). The v2.0.6 tab half (role=tablist/tab + aria-selected + the ←/→/Home/End roving listener) stays.
- [x] **Mobile** — SHIPPED in v2.0.7: wide tables scroll within their cards (`.reg-table` joins the `.val-section`/`prov-table-wrap` overflow-x precedent) and the candlestick chart pans on plain drag (the old shift-modifier doesn't exist on touch; pinch zoom + ctrl-wheel stay). The drag-rows' touch fallback was already covered (the ▲▼ arrows carry touch). The old sidebar-hamburger item died with the v2.0 sidebar itself.

### Export
- [x] **Download report** — SHIPPED in v2.0.7: a ⬇ button beside the ⭐ on every company tab bar serves a STANDALONE self-contained HTML (identity header + valuation KPIs + the full ratios table) from `/api/webui/company/{t}/report` — same payload builders the panes dispatch, so the report can never disagree with the page. (Built as a dedicated Jinja report template rather than `build_dashboard()` — the static-report pipeline writes files; the endpoint needed an in-memory render of the SAME payloads.)
- [x] **Export to Excel** — SHIPPED in v2.0.7, REWORKED in v2.0.8 (the external review round): the Valor column now carries NATIVE numeric cells (the raw value + the spec's Excel number format through the house `report_ops` seam — the old text cells sorted "12,34" before "8,00" and couldn't be summed), a "Visão Geral" sheet opens the workbook (the identity KPIs + the generation date), the rows carry the tooltip (the formula explanation) + the Chave (the machine name), the Faixa column keeps the chip's range, and the filename carries the date (`PETR4-metricas-2026-12-02.xlsx` — the monthly downloads become tellable apart). A valuation `_error` answers 503 instead of an empty-looking file.

### v2.0.10 — SHIPPED (the settings-save + recurrence round)
> The user's six asks (the settings save bug, the Caixa/Agenda views, the force sync, the monthly Movimentação/Transação recurrences, the ➕ Transação price lookup + the 📅 calendar twins, the side-by-side macro tables, the Evolução chart heights +50%) + the four external reviews (openai, deepseek, minimax, mistral) answered in code — see the CHANGELOG's v2.0.10 row for the full story. The open suggestions below stay.

### v2.0.11 — SHIPPED (the rank-evolution + flow-benchmark round)
> The user's asks (the index rank history + the tickers' color scheme, the flow-adjusted benchmarks, the Ações per-date deltas, the Agenda's ticker+Tipo colors, the Proventos Período alignment, the Patrimônio chart color, the test dissolution) + the three external reviews (openai, deepseek, mistral) answered in code — see the CHANGELOG's v2.0.11 row for the full story. The open suggestions below stay.

### v2.0.13 — SHIPPED (the TR-ladder + planilha-integrity round)
> The user's two Painel asks (the TR's own color scheme + 4 decimals — skills/_colors/tr.py, the monotonic-UP yield ladder worn on the Painel card, the Macro Indicadores Atuais row and the Juros tab; the sign-based p.p. chips — the inflation cards' good_when_down reverted, − red / + green everywhere) + the four external reviews (openai, deepseek, mistral, minimax) answered in code — the planilha integrity rules (invalid Operação/Taxas are row errors, the 5.000-row refusal, the corrected-file content-hash dedup, the commit error's sheet line, the real fees_total, the fractional-qty preview, the scroll-capped preview), the picker abort race, the Alocação chart-lifecycle leak + short-only note + mixed-leg "—" + Outros tooltip, the cash-only Evolução, the ETF benchmark gate, the CDI prefund backstop, the Δ-column survival, the Agenda's próximo-pagamento card. The open suggestions below stay.

### v2.0.14 — SHIPPED (the red-flags-subtabs + macro-chips round)
> The user's five asks (the proventos Anual tables oldest-first, the Red Flags Contábeis split into its own financeiro SUBTAB with the warnings explained, the valuation Red Flags SUBTAB, the de-duplicated carteira top buttons, the macro page's KPIs wearing the color schemes) + the five external reviews (openai, deepseek, claude, qwen, mistral) answered in code — the planilha per-row dedup (the corrected-file re-send books only NEW rows; the legacy no-hash notes never 409 again) + the Operação exact/rejection rules ("Estorno de compra" is a row error, not a buy) + the Valor Total column (price derived = total ÷ qty) + the price role-aware lone-dot + the 4-decimal Qtd render + the Taxas column, the REAL chart-leak fix (destroyChartsIn at the loader — three reviewers proved the v2.0.13 block dead code), the Outros slice gray, the Agenda's no-date rows + the aggregated próximo pagamento + the past-due suffix, the ext-dates curve grid (a fully-withdrawn cash-only book shows its round trip), the TR delta's 4-decimal gate + the 8-band ladder's distinct pairs, the CDI gate/fallback end-to-end tests. The open suggestions below stay.

### v2.0.17 external-review round (openai + deepseek + mistral) — triaged
> The three LLM reviews of v2.0.16 (commit d87f1e5). Every P1/P2 finding is ANSWERED IN CODE in v2.0.17 (the pure-short Alocação rows, the Agenda's 30-day lower bound, the valuation cache namespace bump, the 409's every-key message, the TR chip's rounded pair, the PT-BR validation strings — see the CHANGELOG). These are the FEATURE suggestions, triaged by the reviewers' own reach ranking + what the data already holds. Duplicate suggestions from two or three reviewers are marked.

- [ ] **Recurrence dry-run preview** (openai #2 + deepseek F1 — two reviewers, both ranking it first): a "Pré-visualizar próximas execuções" action on Gerenciar → Recorrências that reuses the occurrence-generation + ordering logic READ-ONLY — the next N materialization dates, amounts, accounts and cash impact, with warnings for underfunded same-day buys. The engine already computes and sorts due occurrences; nothing new to invent.
- [ ] **Proventos ano × mês heatmap** (mistral #3, openai #1-adjacent): one row per year, twelve columns, proventos RECEIVED per month (payment dates) — the "which months pay me" cash-flow question the Histórico table answers only by mental arithmetic. ~90% of the data is `_dividend_cashflows` (per-account cashflows dated by payment).
- [ ] **90-day cash-flow projection** (openai #3 + deepseek F3): the Caixa view's Projeção subtab — scheduled deposits/withdrawals, recurring buys/sells and dated dividend/JCP receipts projected per account, firm dates distinguished from estimated announcements. The balance walk, the recurrence sweep and the Agenda rows are already there.
- [ ] **IRPF / monthly capital-gains center** (openai #4 + deepseek F5): realized gains by month and asset class, the R$ 20k/month exempt-sale running total, a DARF-attention flag and a year-end export — built from the replay engine's realized ledger. Explicitly marked ESTIMATES until reconciled (the Brazilian tax classifications are the work, not the data).
- [ ] **YOC 12m column on Posições** (deepseek F2 + mistral #1 — two reviewers): proventos líquidos dos últimos 12 meses ÷ custo médio per position, chipped with the yield ladder — "which positions actually pay me relative to what I paid". ~100% data coverage (the average-cost book + `_dividend_cashflows`).
- [ ] **Backup / restauração da carteira** (mistral #2): "Baixar backup (.json)" + a restore-with-validation in Configurações — the whole ledger lives in one JSON on the user's desktop; the restore path reuses the store loader's validated-shape + atomic-write machinery.
- [ ] **Agenda .ics export** (mistral #4): VEVENTs for every dated Agenda row (pay date, ticker, líquido, conta), following the export pair's response plumbing.
- [ ] **Caixa ocioso × CDI** (mistral #5): a 💰 Caixa KPI — the idle balance, how long it has been sitting, and what it would have earned at CDI (the coverage-gated CDI series + the balance walk already exist).
- [ ] **📈 KPIs macro: the indices row** (the user's ask — IBOV + S&P 500 + NASDAQ): the b3.index engine holds CONSTITUENTS and rank history, NOT the levels; the indices need a new source. Candidates: Yahoo Finance's chart endpoint (^BVSP, ^GSPC, ^IXIC — free, no key, JSON, full history), Stooq's CSV (same symbols, no key), brapi.dev (B3-native free tier). One engine, three series, chipped with the vs-previous-close deltas.

**Considered and rejected this round** (documented so the next review does not re-propose them):
- deepseek F1/F4-style "lone comma as EN thousands" — REJECTED: pt-BR semantics are the parser's documented contract ("1,234" is 1,234 shares / R$ 1,234 on this app's pt-BR sheets; mistral verified the read as correct for this user's data); a multi-comma "1,234,567" already fails closed as a row error.
- deepseek F4's "Concentração por setor donut" — ALREADY SHIPPED (v2.0.12's 🏭 Por setor ring; the payload has carried `chart` + `chart_ticker` since).
- deepseek's zero-qty division on the derived price — already guarded (`qty is not None and qty > 0` precedes `total ÷ qty`).
- deepseek's 5th-status KPI undercount — the "Sem dado" bucket is the remainder by construction (any unknown status lands there); documented in valuation.py.

### Portfolio (the v2.0.11 external-review round's open suggestions)
- [ ] **A dedicated TRANSFER between accounts** — a linked transfer (retirada on A + aporte on B, one row) would avoid entering two movements; consolidated performance should treat it as internal while account-level performance records the movement (openai's #1 suggestion).
- [ ] **Recurrence execution history** — show the last attempted occurrence, its result, the price source and the failure reason per rule (openai's #2 — a market-price rule that cannot obtain a close is now visibly "Aguardando o preço" on the Agenda; a per-occurrence history log is the next step).
- [ ] **Cash ledger audit trail UI** — the payload carries `implicit_by_account` (per date × account); a drilldown surface for it would make the total-return math reconcilable against brokerage statements (openai's #3, the data is already there).

### Data Quality (the v2.0.8 external-review round's open suggestions)
> The four external LLM reviews (openai, deepseek, claude, minimax) of v2.0.7 — the P1/P2 bugs were answered in code in v2.0.8 (see the CHANGELOG); these are the improvement ideas they proposed that are worth doing next, ranked by the reviewers' own impact ordering.
- [x] **Portfolio total-return accounting** — SHIPPED in v2.0.9 (the cash ledger: proventos creditados na DATA DE PAGAMENTO, JCP líquido do IRRF de 15%, aportes/retiradas como fluxos externos, compras sem saldo = aporte implícito na própria data — a legacy book reads exactly like the price model; the 📈 Evolução cards read "— preço" vs "— total", the curve gains the Patrimônio total line; the 💰 Caixa view ships the movements CRUD; the CDI benchmark refuses a partial daily SGS series and names its source. The TWR/XIRR report measures PRICE performance only: buys/sells are the cashflows, held quantities × close price is the value. Dividends/JCP received into the brokerage cash balance (and reinvestment) should join the ledger, using PAYMENT dates for received cash (JCP net of withholding) while the ex-date stays the entitlement concept — a dividend-heavy portfolio currently reads as underperforming its actual investor return (openai's P1-impact finding; its #1 ranked suggestion).
- [x] **Portfolio dividend cashflow calendar** — SHIPPED in v2.0.9 (the 📅 Agenda view: one calendar of upcoming ex-dates and payment dates with estimated gross/net amounts per account and ticker (openai's #2; the Carteira's proventos + positions already hold the pieces).
- [x] **Inline data freshness + gap indicators** — SHIPPED in v2.0.9 (the 🛰️ line beside the actual KPI/chart: the source, the last observation date, the last successful sync and a missing-month warning (openai's #3; the sync services already know all of it).
- [x] **"Como foi calculado?" provenance drilldown** — SHIPPED in v2.0.9 (the 🧮 button per metric on Todas as métricas: a compact per-metric drilldown showing the source values, the date window, the formula and the missing-data treatment (openai's #4; the all-metrics tooltips already carry the formula half).
- [x] **"vs mês anterior" delta chips** — SHIPPED in v2.0.9 (the signed p.p. chip beside the value: next to the IPCA and Selic chips on the Painel (claude's suggestion; the signed `+`/`−` sort parser shipped in v2.0.8 makes the cells sortable).
- [ ] **The watchdog's "calculando há N min" wording** — the stuck card could say "calculando há 3 min — a primeira vez demora" with the retry link instead of the error tone (claude's suggestion; the 180s card + the retry shipped in v2.0.7).
- [ ] **Time axis for the Ações evolução chart** — the x axis is categorical (one point per sync, spacing not proportional — now honestly described, deepseek's finding); a Chart.js time axis would make the slope true. Needs the date adapter vendored as a static file.
- [x] **YTD continuity in the DDM fetchers** — SHIPPED in v2.0.9 (a missing month nulls the year_acumulado/media_no_ano and poisons the 12m windows — a missing month should not make an incomplete year_acumulado look complete (openai's P2; the webui's own rolling windows already validate consecutive months since v2.0.8 — the source fetchers don't).
- [ ] **A dark-text variant for the low-contrast ladder bands** — 8 of the 48 inflation/juros accumulated bands sit under 4.5:1 contrast (the worst: white on `#B89B0A`, 2.72:1 — claude's audit). The colors are the user's uploaded sheets VERBATIM, so they stay; a dark-text variant for those 8 bands is open if the user wants it.

### Data Quality (the v2.0.9 external-review round's open suggestions)
> The four external LLM reviews (openai, deepseek, qwen, minimax) of v2.0.8 (commit 1d7a839) — the P1/P2 bugs were answered in code in v2.0.9 (see the CHANGELOG); these are the ideas they proposed that are worth doing next, ranked by the reviewers' own impact ordering.
- [ ] **"Exportar CSV" for the Screener and the Proventos Histórico panes** (qwen, impact: high) — the data is already in JS memory (`panel._provData` / `cmpState.data`); a UTF-8 BOM CSV blob in the browser, no backend change.
- [ ] **"Adicionar à Carteira" from the Screener/Comparison rows** (qwen, impact: high) — a small `+` on each peer row that opens the Add Transaction modal pre-filled with the ticker.
- [x] **The BDR price-palette overflow bins** (qwen, overlooked) — SHIPPED in v2.0.12: the palette grew from 22 to 26 bands — the old X ≥ 300 pale-ice tail split into 300–500 + a VIOLET BDR gradient (500–1.000 `#6d28d9` / 1.000–2.500 `#8b5cf6` / 2.500–5.000 `#c4b5fd` / ≥ 5.000 `#ede9fe`), a different hue than the blue family so MELI34 (~R$ 800) reads dark violet, never the pale ice of a R$ 300 stock; every 22-band consumer moved with it (the evolução's grouped ≥ R$ 100 column, the dashboard histogram, the vertical % chart's tail labels).
- [x] **Proventos sort state across pane re-renders** (qwen, overlooked) — SHIPPED in v2.0.12: the Histórico sort key/direction rides `sessionStorage` keyed by ticker (`webui:provHistSort:PETR4`), validated against the column list on load — a re-opened pane restores the sort instead of resetting to the ex-date default (verified live); only the SORT persists (the type/year filters are one-off queries).
- [x] **Debounce the ticker search pickers** (qwen, impact: medium) — SHIPPED in v2.0.12: the comparison/screener/backtest pickers already rode a 250ms debounce; each `*DropSearch` now aborts the previous in-flight request (the AbortController lives on the drop node — a re-rendered pane gets a fresh one), and the AbortError rejection is swallowed so only real errors hide the dropdown — a slow earlier search can no longer paint stale results over a newer one.
- [ ] **"Como se lê" legend sheet in the .xlsx export** (minimax, suggestion #3) — one extra sheet mapping family → band semantics so the file explains itself months later.
- [ ] **The watchdog's "calculando há N min" wording** (claude's suggestion — still open): the stuck card could say "calculando há 3 min — a primeira vez demora" with the retry link instead of the error tone.
- [ ] **Time axis for the Ações evolução chart** (deepseek's finding — still open): a Chart.js time axis would make the slope true; needs the date adapter vendored as a static file.

---

## 🔮 Planned (v3)

### Agent Integration
- [ ] **Agent chat tab** — embedded chat using the existing `/chat` + `/ws` endpoints.
- [ ] **Task history** — recent agent tasks with status + result preview.

### Polish
- [ ] **Multiple themes** — solarized, midnight, high-contrast.
- [ ] **ES (Spanish) locale** — third language.
- [ ] **Keyboard shortcuts** — `/` to focus search, `g d` to go to dashboard.
- [ ] **Error toasts** — non-blocking error notifications.
  *(Loading indicators shipped in v2.0.6 — the pane spinners + the elapsed counters + the navigation progress bar.)*

---

## 🚫 Deferred / Out of Scope

- **User authentication / multi-user** — the WebUI is a local single-user tool. The gateway's Bearer token is sufficient.
- **Real-time price streaming** — prices are daily (COTAHIST). Poll on page load; don't build a real-time feed.
- **Custom chart builder** — Chart.js with predefined configs is enough.
- **Plugin system** — the page registry is a simple list of dicts. Don't build one until there are 5+ toolset pages.
- **Offline PWA** — the Python server must run; don't build a Progressive Web App.
- **Persistent log file** — the system log is an in-memory tail by design (what happened since boot). A rotating file is a `logging` config change, not a WebUI feature.
- [ ] **The v2.0.10 review round's open suggestions** (openai 3, minimax 7/8, mistral's ranked list): explicit TRANSFERÊNCIAS between accounts (a retirada + aporte pair registered as one movement — today the account-isolated walk treats them as two external flows, which is honest but verbose); the total-return period provenance card (the actual start date each TWR/XIRR/benchmark used — price vs total windows can differ when an aporte predates the first trade); the CDI coverage diagnostics (expected sessions × observed sessions × the missing dates — the coverage % + the fallback reason ship already); the cash-balance sparkline beside the 💰 Caixa movements table (the ledger walk already produces every balance point); the Agenda's "próximo pagamento" card (the first row's date + ticker + net — the single-glance read); aporte markers on the Evolução curve (faint ticks at the external-flow dates — "my money grew" vs "I added money"); the "Proventos 12m" chip on the Caixa KPIs; the Caixa movements sheet in the .xlsx; the fund-delete undo toast.
