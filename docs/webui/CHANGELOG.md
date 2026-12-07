<- Back to [WebUI Overview](../WEBUI.md)

# 🗺️ WebUI Changelog

> Version history for the Brazilian Financial Data WebUI — one short
> summary per version, the major points only.
>
> **[v1.20] Format:** topic summaries; the full engineering detail of
> every version lives in its commit (git log).
>
> **[v1.28.4] Condensed** — the per-version essays became one-liners
> (the old rows had grown to multi-paragraph essays; the CHANGELOG is
> an index, not a history book). The former forward-looking section is
> gone too — [ROADMAP.md](ROADMAP.md) owns the future.

---

## ✅ Completed

### 📝 Version History

| Version | Date | Summary |
|---------|------|---------|
| **v2.1.13** | 2026-12-07 | URL-SUBTABS + CAIXA-30D + ALERTAS-DE-MERCADO: Carteira — sub-abas da conta viram URL (reload na aba certa + link direto); 🗺️ drift — legenda SÓ os selecionados + checkbox na tabela; Fib — legenda curta; Painel — 📅 Caixa 30 dias, 🌐 Alertas de mercado (⚙️: IPCA > 5 · Selic mudou · BOVA11 −3%), 🏢 Registros de compra/semana, 🕰️ O que mudou; Governança — carimbos FRE/VLMO/IPE + % do Free Float + clusters; 12 fixes de review; testes 913; v=135. |
| **v2.1.12.1** | 2026-12-06 | TEST-SUITE REORG: tests/webui 42 → 19 arquivos, 1 por ÁREA (painel, carteira ×5, empresa ×3, mercado, ferramentas, opções, engines, static, colors, settings, core, boundary — mapa no conftest); arquivos-por-versão (v2110/v2112/half_ticker) dissolvidos nos tópicos; shadowing entre seções fundidas corrigido (_seed_nota, trio SCR_, ipe_client, os 3 clients); o no-op «365 == 365» agora fixa _BDR_UNION_WINDOW_DAYS; 880 testes, 2×, 0 flakes. |
| **v2.1.12** | 2026-12-06 | RULE-COLUMN + FIB-EVOLUTION + GOVERNANÇA: Evolução — razão C/P em UMA coluna com a regra na cor (verde > 1, amarela = 1, vermelha < 1); Fibonacci — 6 gráficos de evolução (COMPRA/VENDA × 4/12/52 sem.); 🗺️ drift 2× altura + padrão top 5 do rank + desmarcar consertado; widgets — colunas equilibradas; PM ajustado LOTE A LOTE + JCP líquido 15%; ⭐ Alvo com DIREÇÃO; Governança — entrou/saiu, "Declarado em" + lag + histograma, ⚠️ inplit, valor do float, ▼ p.p.; v=134. |
| **v2.1.11** | 2026-12-06 | CLEAN-CHARTS + META-PLACE + REVIEW-FIXES: Evolução — banda/média FORA do gr. 1, "Diff séries" FORA do gr. 2; widgets 📅/💰 — tkPill + chip DPA + colunas; 🗂️ escuro (pins v=133 + color-scheme) + drift de volta abaixo da tabela; Pagadores com tkPill + DPA; 🎯 Meta sempre editável; 📅 Próximos — Tipo em coluna + chip DPA + ordenável; insiders brutas + líquido; PF+PJ sem dupla-contagem; FRE versão; "~1 mês" 21 pregões; +9 ROADMAP. |
| **v2.1.10** | 2026-12-06 | WORKBOOK-CHARTS + BDR-COVERAGE + ROADMAP-BATCH: Opções — o gráfico 1 vira o da planilha (calls barras azuis + puts área amarela à esq.; cotação + PMCs + banda à dir.), o diff isolado sai e a razão C/P ganha colunas coloridas + as duas diffs; widgets de proventos com badge DIV/JCP; 🗂️ escuro + checkbox de drift por constituinte; BDRs (BDRX na sincronização + janela 12m); ⭐ Alvo, PM ajustado, meta de renda, 🔥/💼/⏸️ no Painel, Projeção 90d. |
| **v2.1.9** | 2026-12-06 | EVOLUÇÃO + DRIFT-SELECTOR + PROVENTOS-SWAP: Opções — sub-aba 📈 Evolução (a planilha como aba: 1 snapshot por RptDt — strike médio COMPOSTO (o PM C; o simples é obsoleto), diff composta, razão de séries, banda 20 pregões ±2σ + tabela por data); posições lêem SÓ o RptDt; 🗺️ 🗂️ seletor de empresas no drift (escolha por índice) + constituintes recolhidos + UMA base; Painel — proventos de volta (offline + compartilhados), demonstrações saem; união BDR. |
| **v2.1.8** | 2026-12-08 | GRID-SLIM + CORRELAÇÃO-V2: painel sem Avisos/Próximos/Últimos proventos (a grade fica rápida); Correlação — 1 a 4 tickers, fim de mês, degrau ≥2× fora, Selic/CDI Δ p.p., 5A = 5 anos, célula apagada = ruído; abas com o ativo real; 🗺️ evolução diária do rank (drift por preço); 🥧 drill-down por setor; 🔁 «próximo pregão»; sustentabilidade ∥ consistência no topo; IR guarda de resposta; WACC IR do motor; margem YoY real; DVA payout só JCP+div; recibos por pagamento. |
| **v2.1.7** | 2026-12-07 | REVIEW-PICKS: 🗺️ rank evolution from the constituents history (no re-sync); 📅 widgets scroll + release DATE first + the 💰/🧾 LAST twins; 👤 usuário sub-abas (Contas · IR); 🌱 payout chip + Distribuição 12m + tab memo; 📋 Ano beside the name; Financeiro — 3 Red Flags novas + trajetória de indicadores + FCO × Lucro + Alocação/DVA + mediana do setor + WACC what-if; 🧰 Correlação (ativos × macro); Proventos — Consistência; ROADMAP em inglês. |
| **v2.1.6** | 2026-12-07 | REVIEW-FIXES (5 LLMs): 🌱 Sustentabilidade viva (payout morto + stampede do bridge); 🥧 sub-abas (setor · ativo · Meta · Liquidez + Pregões 20d); 🔥 heatmap em R$ …,xx à direita; 📅 listam TUDO + TODOS só ações B3 (união, nunca fail-open); UNIT por BDI; Atribuição JCP líquido + short passivo; IR pools por categoria; Meta sem 500/apagar; layout posicional-seguro; Histórico com prejuízos, amostra mínima, guarda de evento, linha quebra, UM percentil. |
| **v2.1.5** | 2026-12-07 | REVIEW-FEATURES (5 LLMs): IR — Todos lê só o próprio CPF, FII 20% swing, crédito de IRRF carrega, DARF < R$ 10 acumula, margem da isenção do mês; Red Flags — negativos avisam, UNIT sem capitalização, linha de cotação; liquidez por pregão; "não recebi" não some; GRID — touch, ♻️ padrão, ↩️/📋/📥, ✕ esconder, opts; 📅 — todos os anunciados + só ações B3; Carteira: 🔮 Previsão · 🌱 Sustentabilidade · 🏢 Eventos · 🧮 Atribuição · 🎯 Meta · 🔥 filtro. |
| **v2.1.4** | 2026-12-06 | IR-MEMÓRIA + DARF-LIFECYCLE + LIQUIDEZ + RECEIPTS: 🧾 IR 🔍 por venda (CSV) + 💳 DARF completo (pago/data/ref./comprovante + escada parcial·divergência·vencido·pago); 🥧 💧 liquidez (vol. 20/60 pregões, dias @5/10/20%); 📅 Agenda 📥 recebimentos presumidos + conferir/não recebi; visão geral MENSAL (composição + yield por mês, textos curtos); mensal por ano (12 meses); 📅 abas Minha ↔ Todos (DPA + data com; só o que você MANTÉM); ROADMAP com Onde/O que muda/Resultado. |
| **v2.1.3** | 2026-12-05 | THE RESIZE GRIP: o ◢ no canto inferior direito redimensiona (colunas + linhas, Esc cancela, soltar salva) + drag path-independent; EUR/BRL (ptax) no 📈 e no Câmbio; 📅 Avisos: próximos proventos + demonstrações (prazos CVM); ⭐ fallback pelo TTM do Financeiro (RAPT4); o yield da visão geral cobre TODOS os anos; o canvas do mensal sobrevive ao ano vazio; evolução sem "Ações", Patrimônio verde, IBOV azul; PL por descrição + Red Flags tri-state (ℹ) + checagem do DFC. |
| **v2.1.2** | 2026-12-05 | THE TRIO UNIFIED + THE GRID MADE EASY: the proventos third charts read the VALUE in R$ (rate × ações, stacked by type) and all three ride ONE grid side by side (the Anual template) + the mensal yield line spans its gaps; the evict-and-place drag (the drop lands AT the pointer), the ⚙️ add/hide never resets the grid, the ▲▼ retired from the widget rows; the DARF registry survives the reload (the string-id parse) + 7 more review fixes (openai/qwen/mistral). |
| **v2.1.1** | 2026-12-04 | THE GRID MADE FREE: the height buckets (0,5-step row units — macro 1 · ticker 3 · ranking 4,5 · alert 2, the 38px half-unit track) + the occupancy packer + the placement drag (the seed UNPLACED — the grid fills the live width) + the ⚙️ dead-mutation fix + the DARF-liquidado registry (the ✓ on the IR table AND the ⚠️ card) + the proventos trio (the Anual as the template) + 13 review fixes. |
| **v2.1.0** | 2026-12-04 | THE GRID PAINEL: the flat `painel.layout` ({id, section, row, col, width}) + cross-section drag + size buckets (the px-var height math retired, the ranking card reads its own content) + mobile collapse + the ⚙️/settings editors; the ⚠️ DARF card + the IR prejuízos strip (mistral); the scoped 🔍 preview; the mensal 12-month charts + the Visão Geral charts back; the 🧮 drilldown out; test determinism + the cookie fix. |
| **v2.0.20** | 2026-12-04 | The 52-week bar restored + the 2×2 bottom grid + the exact ratio chain; the ⭐ table reborn (sortable headers on raws + drag-to-reorder columns + ladder chips on the 14 fundamentals + R$ on Preço); IR colors + the AÇÃO-only R$20k exemption + class_years; the Proventos Mensal subtab; the date-only Próximo pagamento; the DIR/REC universe fix; the LIVE chain's true 15s budget; four reviews answered. |
| **v2.0.19** | 2026-12-04 | LIVE-chain round: the 5-source chain + failure logs + Ouro/Prata/Brent/DXY/NDX + per-key decimals; the hollow-tail fix; 14 ⭐ fundamentals columns; the 📜 page-lock; transações true date sort + newest-first; the events/IR year selectors; the IR expansion (by class, exempt total, DARF flags, CSV); YOC 12m + DY 12m; the 🔍 preview everywhere + backlog + unknown-price honesty; the grid id groundwork. |
| **v2.0.18** | 2026-12-04 | Painel round: LIVE index/crypto KPIs (IBOV·S&P·NASDAQ·BTC·ETH — Yahoo→Stooq→brapi), direct drag-to-reorder on the Painel, the sizes.png height ratios + one constant gap, ⭐ Fech. Anterior/Abertura columns + a column manager, the blank-account fix (inplit destinations warmed), 🔁 dry-run preview, 🔥 proventos ano×mês heatmap + the review fixes (recurrence save inside the lock, the short "A receber" split, the BPP 2.08 label, the signed Lucro/YOC). |
| **v2.0.17** | 2026-12-03 | Triple-review fix round: pure-short Alocação rows, the Agenda 30-day lower bound, the valuation cache namespace, the 409 every key, the TR rounded pair, the PT-BR validation strings. |
| **v2.0.16** | 2026-12-03 | DVA newest-first + the parser contracts (lone-dot, both-separator, 409 every key) + the agenda grace window + three reviews answered. |
| **v2.0.15** | 2026-12-03 | Red Flags detail/diagnosis (the subtab that never loaded), structured per-exercise divergence rows, accounting corrections, de-duplicated carteira buttons. |
| **v2.0.14** | 2026-12-03 | Red Flags split into subtabs (financeiro + valuation, warnings explained) + macro KPI chips + the planilha hardening + the real chart-leak fix. |
| **v2.0.13** | 2026-12-03 | TR's own ladder + 4 decimals; sign-based p.p. chips; planilha integrity rules (per-row dedup, the 5.000-row refusal, the corrected-file hash); four reviews answered. |
| **v2.0.12** | 2026-12-03 | Recurrence global sweep (same-day aporte before the buy) + labeled donuts + qwen's roadmap items (BDR palette bands, sort persistence, picker aborts). |
| **v2.0.11** | 2026-12-02 | Rank history (b3-index snapshots per sync day) + flow-adjusted benchmarks + per-date deltas + agenda colors + the test dissolution (per-area files). |
| **v2.0.10** | 2026-12-02 | Settings-save bug + 💰 Caixa/📅 Agenda views + 🔁 recurrences (monthly aportes/txs, market/fixed price) + the price lookup + side-by-side macro tables + four reviews answered. |
| **v2.0.9** | 2026-12-02 | Total-return round: the cash ledger (proventos on payment dates, JCP líquido), the 📅 Agenda, the freshness lines, the 🧮 provenance, the delta chips. |
| **v2.0.8** | 2026-12-02 | Review round: the v2.0.7 reviews answered; the ano×mês scales kept generic; the picker abort race; the chart-leak fixes. |
| **v2.0.7** | 2026-12-02 | Half-a-ticker Painel grids (2 macro = 1 ticker), the stuck-carregando watchdog, the a11y/mobile/export items (accent color, download report, Excel export). |
| **v2.0.6** | 2026-12-02 | Navigation round: the tab-switch races + the hover-prefetch storm killed; aligned Painel grids; drag-to-reorder in Gerenciar. |
| **v2.0.5** | 2026-12-02 | Family completion: Valor per share, the EV subtab, the Alavancagem + Eficiência families. |
| **v2.0.4** | 2026-12-01 | Chip-completion: two uploaded sheets + P/FCO·P/FCF·RPA ladders + the Dividend Yield KPI + fundamentos PT-BR. |
| **v2.0.3** | 2026-12-01 | Multiples family round: five uploaded sheets + the historical speed fix + margins growth/CAGR. |
| **v2.0.2** | 2026-12-01 | Speed round: no-reload subtab navigation; the hang-at-Carregando root causes fixed. |
| **v2.0.1** | 2026-12-01 | The URL contract — every tab, subtab and family becomes a real URL (ascii slugs). |

| **v2.0.0** | 2026-12-01 | WebUI 2.0 — the SD.Next shell: the sidebar, the tab bar, the URL contract, the redesign. |

| **v1.28.14** | 2026-11-30 | DB-source groundwork: the ONE data-root chain (WEBUI_DATA_ROOT/WEBUI_DB_SOURCE/URL), the SPINOFF.md §9b contract. |
| **v1.28.13** | 2026-11-30 | Leftover sweep — the regen inventory script retires (no leftover files). |
| **v1.28.12** | 2026-11-30 | Five review rounds answered: the nota-import HTML injection closed (esc at the sink), the hermetic test bootstrap, the settings/theme hardening. |
| **v1.28.11** | 2026-11-30 | Fluxo Por Investidor ordering fix + the spin-off prep (the ports seam, the boundary inventory, one home for formatters). |
| **v1.28.10** | 2026-11-30 | Ranking cards become a family (ETF/FII/BDR twins of every kind) + ROA + proventos schemes + the Fluxo acumulados. |
| **v1.28.9** | 2026-11-29 | Windows save fix (atomic_write WinError 5) + valuation payload caching (the every-visit rebuild) + the missing color schemes applied. |
| **v1.28.8** | 2026-11-28 | The user's 42-failure run fixed (ddm/dividends dashboard rewritten for the 4-tab Proventos) + the fundamentalist color schemes. |
| **v1.28.7** | 2026-11-28 | Suite green end-to-end: the mcp pin + dependency guard; financial-filer engines re-anchored; tests reorganized per area. |
| **v1.28.6** | 2026-11-28 | Color-scheme registry (skills/_colors/vocab.py: cargo/tipo/ATIVO/ticker-endings/ISIN) + B3SA3-style tickers legal everywhere. |
| **v1.28.5** | 2026-11-28 | Backtest exit-fix (Saída por sinal thresholds obey the toggle, Trade Log) + carteira corp actions: inplit/direitos, RAIZ4→RAIZ55 migration, positions after inplit. |
| **v1.28.4** | 2026-11-27 | Cross-tool links (Comparar/Simular/Abrir no Screener between the Ferramentas) + the Screener's Posição column. |
| **v1.28.3** | 2026-11-27 | ⚙️ Gerenciar Painel: the ⚙️ box manages the three sets (macro KPIs catalog, ticker KPI cards — any share-like instrument, ranking cards); ⭐ observados gain Mín/Máx 52 sem. |
| **v1.28.2** | 2026-11-26 | **THE STABILITY ROUND** (the self-review of the Ferramentas trio): stale-response guards on the three loaders (ticker A's late answer can never overwrite B's), the Screener's Cancelar (kills the wait, not the work — the server keeps caching), the SIGNED median delta (the ratio formula's sign flipped on negative medians), the vs Setor heat, the missing-last Segmento sort, the log's thread-safe tee + date line, and the Painel's BDR/ETF data-layer fix (BDRs reach the DB + the quote universe). |
| **v1.28.1** | 2026-11-26 | **THE FERRAMENTAS POLISH ROUND + THE VISIBLE LOG.** The Backtest tool MOVES to Ferramentas; the Screener's table sorts (every header, missing last, best-per-column ✓); the Painel's ETF row + BDR risers; the 📜 drawer's HTTP/App filters + the terminal tail. |
| **v1.28** | 2026-11-26 | **FERRAMENTAS — SCREENER:** one ticker × its WHOLE sector (the PETR4_screener_dashboard concept expanded): the median KPI row, the sector table (one class per company, the subject highlighted), the position charts (P/L and ROE bars, the subject in amber, the median dashed) and the Meu Valor × Mediana verdict table — cheap/cara for multiples, acima/abaixo for quality, positive-only medians. |
| **v1.27** | 2026-11-26 | **FERRAMENTAS — THE NEW MAIN TAB + COMPARAÇÃO** (its first tool): analysis utilities get their own home; up to 4 tickers side by side, every grid row ranked (✓ best of the line), the Cotação Histórica cards, performance + normalized-price charts. |
| **v1.26.1** | 2026-11-25 | **COMPANY PAGE — the user's ten-item fixes & tweaks list:** single-series charts drop their legends, the price histogram highlights the current bar (theme-aware), Financeiro payloads cached (the webui_payloads fingerprint table — ~1ms ⚡ hits), Múltiplos Menos Comuns as a heatmap, share-class-correct DPA, the Proventos × IPE cross-reference, Insiders' cargo/tipo pills + Por Tipo. |
| **v1.26** | 2026-11-30 | **GOVERNANÇA + INFORMAÇÕES PERIÓDICAS — TWO CVM SOURCES, TWO TABS:** CGVN (the self-assessment scores, the 54-practice table) and IPE (the faceted event explorer — Categoria/Tipo/Espécie/Ano, chips, busca, CVM links). |
| **v1.25** | 2026-11-29 | **BACKTEST — THE INTERACTIVE SIMULATOR** (the company page's 10th tab, later moved to Ferramentas): 8 strategies with editable thresholds, engine params (capital, % posição, prazo, stop/take, corretagem), KPIs + equity × buy&hold + drawdown + trade log, and the Cenários manager (pin, compare, load-params-back). |
| **v1.24** | 2026-11-29 | **COMPANY HISTORICAL — THE HISTÓRICO TAB:** the company vs its OWN 5A history (the heatmap, the band charts, rentabilidade/crescimento, alavancagem + point-in-time WACC/DuPont/Altman) — "vs o setor" → "vs ela mesma". |
| **v1.23** | 2026-11-27 | **POUPANÇA + THE MATRIX-FIRST CONVENTION:** the last DDM indicator gets its Mercado family (the caderneta vs IPCA/CDI comparison the static never drew), and the per-index views get the ano×mês matrix ABOVE the histórico mensal. |
| **v1.22.4** | 2026-11-26 | **THE USER-REPORT WAVE:** the evolução 500 (a sign-flipped TWR chain annualizing into a complex number) killed, the ticker filter a prefix with suggestions, notas importadas into the Transações view, the company header's five-step setor fallback, BR month ticks + the IVVB11 benchmark on evolução, corp-event form flow, the 🔍 drawer's ✏️ edit, proventos × DDM agenda merge. |
| **v1.22.3** | 2026-11-25 | **THE WHOLE MONEY ROADMAP — six items:** 🔀 eventos corporativos (splits/grupamentos/bonificações replayed first-in-date, both walks), 🪙 proventos per position + yield-on-cost (the DATA COM entitlement rule), 📈 evolução (patrimônio curve, TWR/XIRR vs CDI/IBOV/IVVB11), 🥧 alocação (setor/ticker weights, HHI, alertas, the what-if simulator), transações as a paginated/filtered view + undo registry, engine perf/precision (threadpool mutations, revision-memoized replays, fsum aggregates). |
| **v1.22.2** | 2026-11-24 | **THE ONBOARDING KILLER FEATURE + THE TAX MAN:** nota de corretagem PDF import (XP ×2 layouts, modelo B3, BTG — dry-run preview, hand-map, atomic commit with dedup, ↩️ undo) and the 🧾 IR helper (swing × day-trade split, the R$ 20k exemption, loss carry pools, IRRF, DARF 6015/6120). |
| **v1.22.1** | 2026-11-24 | **WAVES 3–5 of the adversarial review:** the syslog↔settings lock ordering, the docs truth pass, and the regression suite (`tests/webui/` — the money engine never gets touched without it). |
| **v1.22** | 2026-11-24 | **HARDENING — the adversarial-review wave:** shorts count in the totals, CSRF guard on every router, NaN/±inf rejected at the boundary, the store's reconcile-then-write posture. |
| **v1.21** | 2026-11-23 | **CARTEIRA — THE PORTFOLIO:** múltiplos usuários → contas → transações, PM brasileiro (compras embutem taxas; vendas realizam e não alteram o PM), the ⭐ watchlist, quick ✅/❌ per position. |
| **v1.20** | 2026-11-23 | **SYSTEM LOG DRAWER + SETTINGS AS DATA:** the 📜 live request/sync/error tail on every page, and the schema-driven settings form (one dict entry = a new setting, no dead knobs). |
| **v1.19** | 2026-11-22 | **PAINEL — THE LANDING REDESIGN:** the Brazil one-screen home — SGS KPI row + ranked ticker cards, every row a company-page link. |
| **v1.18** | 2026-11-22 | **MERCADO — PROVENTOS FAMILY + the stocks_history startup self-heal** (the BDR split: the *34 twin on the same scale). |
| **v1.17** | 2026-11-22 | **MERCADO — AÇÕES FAMILY + the evolution store** (the 22-range distribution over time, 100% stacked). |
| **v1.16** | 2026-11-22 | **MERCADO — JUROS FAMILY** (Selic/Meta/CDI compared + per-rate history + the ano×mês heatmap). |
| **v1.15** | 2026-11-22 | **MERCADO — INFLAÇÃO FAMILY** (IGP-M/IPCA/INPC, the matrix-first convention's seed). |
| **v1.14** | 2026-11-22 | **MERCADO — ÍNDICES FAMILY** (compositions + the cross-index presença matrix; skill format fixes at source). |
| **v1.13** | 2026-11-22 | **MERCADO — FLUXO FAMILY** (the stacked daily + the accumulated compared; the `mercadoLoader(family)` factory). |
| **v1.12** | 2026-11-22 | **MERCADO PAGE + FOCUS FAMILY** (the DDM dashboards' new home; Focus regrouped into 6 question-driven subtabs). |
| **v1.11** | 2026-11-22 | **MACRO PAGE** (the static macro dashboard reorganized: lazy subtabs + the ticker-less generic endpoint). |
| **v1.10** | 2026-11-21 | **INSIDERS TAB** (sentiment KPIs, net volume, Por Cargo/Mensal; the prefix-matching role aggregation fix). |
| **v1.9** | 2026-11-21 | **ACIONISTAS TAB** (posição acionária, free float, estrutura patrimonial). |
| **v1.8** | 2026-11-21 | **OPÇÕES TAB** (P/C + OI walls, the chain, vol implícita, posições; BR date formatting fixed). |
| **v1.7.2** | 2026-11-21 | **VALUATION MÚLTIPLOS PARITY** (per-group 5Y charts + the range bar on every múltiplos subtab). |
| **v1.7.1** | 2026-11-21 | **QUARTERLY BALANÇOS FIX + DRE WATERFALL** (ITR point-in-time re-keyed — quarterly balanços stopped showing annual values). |
| **v1.7** | 2026-11-21 | **ADAPTER CONTRACT + PRE-FLIGHT CHECKS** (the `<family>:<sub>` registry behind one generic endpoint per scope — the plumbing the feature wave rode). |
| **v1.6** | 2026-11-20 | **PROVENTOS TAB** (histórico, visão geral, anual — dividends, JCP, rendimentos, bonificações, desdobramentos). |
| **v1.5** | 2026-11-19 | **HARDENING — the multi-LLM review round** (~50 findings triaged: pctVs sign, tz-aware freshness, reflected-XSS closed, loopback-only default). |
| **v1.4** | 2026-11-19 | **VALUATION TAB** (Visão Geral, Múltiplos, Valor Intrínseco — DCF + TIR + sensitivity, Fundamentos, todas as métricas). |
| **v1.3** | 2026-11-18 | **FINANCEIRO TAB** (REAL TTM resultado, the 10-year trajectory, all 5 demonstrações). |
| **v1.2** | 2026-09-16 | **PREÇO TAB** (OHLCV candlestick + MMs, zoom/pan; 5 lazy subtabs incl. RSI/MACD, Bollinger, Fibonacci). |
| **v1.1** | 2026-09-16 | **COMPANY PAGE RESTRUCTURE** (the persistent identity header + Visão Geral; search relevance fix). |
| **v1** | 2026-09-16 | **INITIAL VERTICAL SLICE** (`python webui.py` — one process, one port; service layer over the skill engines, vendored JS, SSE sync, the 3-layer theme system). |
