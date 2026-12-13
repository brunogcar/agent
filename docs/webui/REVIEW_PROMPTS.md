<- Back to [WebUI Overview](../WEBUI.md)

# 🗣️ Review Prompts — asking other LLMs to review the WebUI rounds

> **[v2.2.1.11]** The newest prompt sits at §0 — one ready-to-paste
> prompt per round, plus the reusable template every future round
> reuses.
>
> **How to use**: pick the prompt below, paste it into any capable LLM
> (ChatGPT, Claude, Gemini, DeepSeek, Qwen…), and attach the code —
> either the whole repo ZIP, or just the two commits' diffs
> (`git show 72827d53` + the new round's SHA). The prompt tells the
> reviewer exactly what shipped, where to look, and how to answer.
>
> **What comes back** feeds the next round: every finding that the
> repo accepts lands in that round's commit (the `review —` lines in
> the CHANGELOG rows are this loop closing); every proposal that
> doesn't fit the round lands in [ROADMAP.md](ROADMAP.md).

---

## 0 · The v2.2.1.11 review prompt (the round this page ships with)

Copy everything between the lines and paste it with the code attached.

---

Review the WebUI commit titled "WebUI v2.2.1.11 — THE OWN-CLASS FENCES + HONEST BADGES + GLOBAL ALERTS + REVIEW ROUND" (on top of 72827d53 — resolve it by title in brunogcar/agent; paste your SHA when you hand this over). Read the commit message first — it documents the round.

You are an independent senior code reviewer for a Brazilian financial-data WebUI (FastAPI + Jinja2 templates + one vanilla-JS frontend, app.js ~30k lines; Python 3.12; local SQLite data sources — CVM DFP/ITR statements, B3 COTAHIST quotes, B3 API instruments/derivatives/after-hours). The repo is github.com/brunogcar/agent.

WHAT THE ROUND SHIPPED (one user-feedback list + the two external-LLM reviews on v2.2.1.10 — deepseek + openai — closed or verified):

1. THE OWN-CLASS TERM FENCE (the user's rule: "on AXIA3 just display info for AXIA3T for the tables and charts, you added extra charts for non AXIA3 like AXIA7T data"): the company Extra 🧮 Termo page — snapshot table · Histórico · both charts · KPIs — reads ONLY the page's own class symbol (page_ticker + 'T'; AXIA3 → AXIA3T); a sibling class's forward (AXIA7T) is AXIA7's page's data. The capabilities probe matches the read (the tab lights only when the page's own class owns contracts — fail-open on a DB error stays).
2. THE OWN-TICKER AFTER-HOURS FENCE (the user's rule: "again only the same ticker as the company so no place for AXIA7 in link for AXIA3"): the company Extra 🌙 After Hours page reads ONLY the page's exact ticker — sibling classes (AXIA7), fractions (AXIA3F) and termos (AXIA3T) never ride; the (ticker × session) DEDUP collapses duplicate source rows (the largest NtlFinVol wins); the probe matches the read.
3. THE BLOCK-TRADING DOUBLE ENTRIES (the user's report: "double entries — AXIA3M twice… might be the same for other extra"): every company-Extra bucket deduplicates by the (TckrSymb, SgmtNm, MktNm) composite — the SAME honest-listing rule the Tickers twin's GROUP BY owns — keeping the NEWEST listing (latest TradgStartDt, XprtnDt tie-break); the table, the Instrumentos KPI and the capabilities count read the same set.
4. THE F-FREE CHARTS (the user's ask on the Rights/Warrants pages: "no need to add the fraction security F to the chart"): the catalog subtabs' evolution chart (_trades_history_chart) excludes digit+F tickers from the Σ Vol line, the top-3 Último lines AND the session window (the TABLE keeps every row — the fraction stays listed, just never charted).
5. THE HONEST BADGES (the user's report on /ticker/extra: "Stock Future 0 · Receipts 0 · Rights 0 … Termo 372" while viewing the Termo sub): the SOURCE-DB subs answer the FIVE catalog counts too now (ONE shared _extra_catalog_counts pass — the badge never paints 0 on a sub that owns rows, and the src-DB counts answer even when the catalog is missing); the market-wide 🧮 Termo TABLE rides the same (symbol × session) dedup the chart owns (one row per symbol — the duplicate never double-renders); the badge count == the table; the 🌙 After Hours market table dedupes by symbol (largest volume wins) — badge == table there too.
6. THE ONE TERM SHAPE (openai 5): _is_termo_symbol — issuer root + share-class digits + terminal T (PETR4T · AXIA3T · TIET11T) — is the ONE validator the company read, the company probe, the market table, the market chart AND the market badge ride (a malformed drift — PETRAT, letters straight to the T — never rides any surface); the market chart's tie-break now reads the SAME (OI, qtd, valor) tuple the company read and the market table own (openai 4 — the old (OI, valor) could pick a different source row on a same-OI tie).
7. THE GLOBAL ALERTS SIDEBAR (the user's ask: "painel > ⚙️ Configurações > ⚠️ Alertas de preço — add to the right side bar config, so we can set or edit from main config as well"): the ⚠️ Alertas de preço tab rides EVERY page's ⚙️ sidebar (the data-sp-page gate is gone) and its renderer is a TOP-LEVEL module (the form + live list + wiring with their own small helpers — the old trio lived inside the Carteira boot's closure, so the body rendered nowhere else); the Carteira lends its banner-refresh hook (window.__cartRefreshState) when it IS the page under the panel.
8. THE REVIEW FIXES: openai 2 — RptDt NORMALIZED to the 10-char date on build (the derivatives source can carry '2026-11-28T00:00:00' timestamps which broke the cotahist spot join and the renderer's ISO date axis — the same key now rides the dedup, the join, the KPI and the labels); openai 3 — the Ratio (KPI and chart B) requires STRICTLY POSITIVE sides (PM > 0 AND Cotação > 0 — two negative prices used to answer a positive premium; the Cotação LINE still paints the raw values); openai 6 — the STALE path inspects the kick's bool (a failed thread START keeps serving the stale payload but the note says the rebuild could NOT start — the old note claimed a worker was running); openai 7 — the load clock's abandoned pane clears its WHOLE state (t0 + poll count — the old cleanup kept them, so a revisit reported an inflated ⏱); openai 8 — futMonthShade reads Brasília's clock (Intl timeZone 'America/Sao_Paulo', the exact mirror of vocab.future_month_shade — the browser's zone never owns the shade); deepseek 7 — a pin test keeps TICKER_SUFFIX_COLORS == FAMILY_TICKER_COLORS for D/E/M/Q/T; deepseek 1/2/3/5/8/9 + openai's table verified NO change needed (the peek/TTL/lock/strip/retry contracts were already landed at 72827d53 — deepseek's raw read was stale).

The main surfaces: webui/services/extra.py, webui/services/tickers.py, webui/services/financials.py, webui/routes/api.py, webui/static/js/app.js, webui/templates/base.html, tests/webui/*.

REVIEW FOR (in priority order):

1. The own-class fences — the termo's page_t (tk+'T') vs the SQL's root-based discovery (can a ticker whose page form differs from the book's symbol form — a UNIT page, a BDR — light the tab but read empty?); the after-hours exact-ticker read vs the LIKE-root SQL (performance fine, correctness of the fence); the probes matching their reads (a tab that lights must own rows).
2. The dedups — the composite listing rule (does a SAME symbol in two genuinely different segments still keep both rows, as documented?); the (ticker × session) after-hours dedup's volume-first winner; the market termo's (oi, qty, valor) tuple vs the company read's — is ONE shared helper the right end state or should they be literally the same function?
3. The badge/table agreement — the five catalog counts on src subs (the shared _extra_catalog_counts pass runs on EVERY src-sub load now — cost?); the badge == len(rows) contract on all three market surfaces (termo table/chart/badge; after-hours table/badge).
4. The F-exclusion's edges — the odd-lot shape (digit+F): does any LEGITIMATE family instrument end digit+F and deserve its own chart line? The trades-history window now excludes F-only sessions — right call?
5. The global alerts module — the top-level trio's small helpers (_alertsApi/_alertsCents/_alertsParseBr) vs the Carteira closure's originals (drift risk: two masks/parsers to keep in sync — should the module own the ONE copy?); the state-refresh bridge (window.__cartRefreshState) when the Carteira is not the page.
6. Overall search, not just the commit — grep for stragglers (the old root+digit after-hours fence, the bare endswith("T") checks, the carteira-gated alerts button, the local-clock futMonthShade).

The webui suite runs with: .\venv\Scripts\python.exe -m pytest tests/webui -W error (expect 1.554 passed, zero failures — and under TZ=America/Sao_Paulo).

OUTPUT FORMAT — a numbered list; each finding: severity (BLOCKER/HIGH/MED/LOW/NIT), file:line, the problem in 1-3 lines, and the concrete fix. End with: (a) your top-3 picks by impact/effort, (b) a one-line verdict — safe to keep running in production?

Do not restate the code back; only report issues and proposals.

---

## 0b · The v2.2.1.10 review prompt (the previous round)

Copy everything between the lines and paste it with the code attached.

---

Review the WebUI commit titled "WebUI v2.2.1.10 — THE TERM-CHARTS + LOAD-CLOCK + SWR-HONESTY + REVIEW ROUND" (on top of 6f2afbe — resolve it by title in brunogcar/agent; paste your SHA when you hand this over). Read the commit message first — it documents the round.

You are an independent senior code reviewer for a Brazilian financial-data WebUI (FastAPI + Jinja2 templates + one vanilla-JS frontend, app.js ~30k lines; Python 3.12; local SQLite data sources — CVM DFP/ITR statements, B3 COTAHIST quotes, B3 API instruments/derivatives/after-hours). The repo is github.com/brunogcar/agent.

WHAT THE ROUND SHIPPED (one user-feedback list + two external-LLM review rounds closed — deepseek + openai on v2.2.1.9):

1. THE TERM CHARTS (the user's two uploaded images — termo.png: Ações × Cotação × PM; termo 2.png: Contratos × Ratio): the company Extra 🧮 Termo page renders TWO charts per class symbol straight off the deduplicated (symbol × session) history — (A) Ações (CurQty, gray, eixo esq.) × PM (FwdPric ÷ CurQty, red) × Cotação (cotahist.db's à-vista closes per class, market_type 10, blue; eixo dir.), and (B) Contratos (OpnIntrst, yellow AREA) × Ratio (PM ÷ Cotação × 10.000, green with triangle markers, dashed parity line at 10.000). The page's snapshot table gains the Segmento (the termo's own SgmtNm) / Categoria / Mercado columns (the CLASS's instruments row — the same trio the Tickers twin carries), a PM ÷ Cotação KPI joins, and the OLD Σ OI × Σ Valor evolution chart is retired.
2. THE MARKET-WIDE TERM CHART (the tickers 🏷️ Extra → 🧮 Termo page): Σ Contratos (yellow area) × Σ Valor (R$, right axis) per pregão, the (session × symbol) dedup applied (the same max-OI rule the company read owns), riding the generic renderValChart; the T-fence is ENFORCED now in the rows AND the badge count (openai 6 — the comment always promised it).
3. THE LOAD CLOCK (the user's "doesnt show time of loading anymore, not hard [now] to say how long it takes"): the building pane carries a LIVE elapsed line (⏱ calculando há X min Ys, updated every 3s poll) and the landed pane paints ⏱ carregado em X,Xs beside the ⚡ cache note (the client stamps t0 on the FIRST fetch of a (ticker, view) — the whole cold walk).
4. THE COMPANY-EXTRA COLUMN SET (the user's ask): CATEGORIA sits BETWEEN Segmento and Mercado on every company-Extra table and wears the SctyCtgyNm vocabulary pill (it was plain text before); Exercício/Tipo/Estilo are GONE from every company-Extra table (Vencimento stays — it was not in the removal list).
5. THE SWR HONESTY (openai 1 + deepseek 1/2 — the three HIGH/MED findings): a failed thread START answers the pane's own _error immediately (the kick records the failure in _SWR_FAILED AND answers False — the pane never polls ~12 min on a build that never existed); the failure marker PEEKS (never pops — a SECOND pane polling the same (namespace, ticker) reads the SAME _error inside a 30s grace window; the old consume-on-read left it spinning), the TTL now covers the client's whole budget (780s ≥ the ~12-min walk), and the RETRY rides ?retry=1 → force=True (re-kicks NOW — the grace window never dead-locks the button).
6. THE SUFFIX + FAMILY COMPLETIONS (deepseek 3 / openai 5): D (rights) · E (receipts) · M/Q (block lot) join the market-letter keys (PETR4D paints the rights family purple, never the PN green under it) in vocab.py AND the app.js mirror; the Busca pane resolves the row's own SctyCtgyNm and paints the family hue (tkFamilyColor/tkFamilyPillHtml — the JS mirror of family_ticker_color, the F variant surpassing the odd-lot rule, the month shade on the futures) so ONE symbol wears ONE color on every surface.
7. THE SAVE-CHAIN GENERATION (openai 4 — the rollback/repaint race): every market-rules submission bumps a generation; a failure's rollback repaint runs ONLY when no newer submission exists (a queued B still owns the screen while in flight — the server ends with B, and the old code repainted A's rollback over it).
8. THE HONEST ALERT CARD (deepseek 6 / openai 3): the triggered-only ⚠️ card never reads as an all-clear on unverifiable data — the quote-refresh failure ("Cotações indisponíveis agora"), the every-alert-sem-cotação case, and the mixed case each name their own empty state; the outer read failure says the card itself failed.
9. THE SMALLER FIXES: the _cached_at strip rides ONE pinned helper (_strip_cached_at — data_sources._cache returns a FRESH json.loads copy per read, and the regression test pins that contract); _PinnedLock.__enter__ acquires BEFORE flagging (a raising acquire can no longer leak the hand-out pin); the redundant __exit__ flag write is gone; deepseek 8 verified NO change (the cd_cvm XOR cnpj sibling-identity rule already lives in financials._company_sibling_tickers).

The main surfaces: webui/services/extra.py, webui/services/tickers.py, webui/services/financials.py, webui/services/home.py, webui/routes/api.py, webui/static/js/app.js, webui/static/css/app.css, skills/_colors/vocab.py, docs/webui/SPINOFF.md, tests/webui/*.

REVIEW FOR (in priority order):

1. The term charts' data pipeline — the derivatives read (the dedup, the T-fence, the per-(symbol, session) max-OI rule) feeding BOTH the tables and the charts; the cotahist à-vista join (market_type 10; the Cotação series only when cotahist owns the class's closes — a missing source never paints a dead legend entry); the Ratio math (PM ÷ Cotação × 10.000 — can a zero/negative close or per produce a lying point?); the chart payloads riding the generic renderer (ISO labels → the BR date axis, y/y1 axes, fill/borderDash/hideLegend honored).
2. The SWR grace window's edges — two pollers inside the grace (both stop with the SAME error — verified by tests, but check the route's ?retry=1 path); the grace expiry + the auto-re-kick (a cold miss past 30s clears the marker and kicks — can a FAILED-again build loop for a poller that never stops? the pollers stop on _error, but what about a browser tab that lands past the grace and keeps polling?); the force path's marker clear (a fresh failure can never dead-lock the retry for the TTL — confirm).
3. The load clock — the t0 stamps per (ticker:view) on the FIRST fetch (a pane that lands on the cached row paints the stamp too — is that the user's intent?); the poll-budget timeout clearing the stamp; a second visit within the same tab.
4. The company-Extra column set — the reorder's index consumers (the tests moved with it — any OTHER consumer of the columns by position?); the Categoria pill's vocabulary coverage (a category outside SCTY_CTGY_COLORS rides the hash fallback — is that still "a color scheme"?).
5. The suffix rules' false positives — D/E/M/Q after a digit: does any LEGITIMATE non-rights/non-receipt/non-block ticker end that way (the stock futures' month letters end in YY digits — safe; but check real BDR/CI codes)? Does any surface render a PETR4D expecting the class columns?
6. Overall search, not just the commit — grep for stragglers (the old Σ OI × Σ Valor chart's constants, the consume-on-read's `_SWR_FAILED.pop` in the reader path, the old column arrays, tkPillHtml callers on catalog rows that should ride the family pill).

The webui suite runs with: .\venv\Scripts\python.exe -m pytest tests/webui -W error (expect ~1.540 passed, zero failures — and under TZ=America/Sao_Paulo).

OUTPUT FORMAT — a numbered list; each finding: severity (BLOCKER/HIGH/MED/LOW/NIT), file:line, the problem in 1-3 lines, and the concrete fix. End with: (a) your top-3 picks by impact/effort, (b) a one-line verdict — safe to keep running in production?

Do not restate the code back; only report issues and proposals.

---

## 1 · The v2.2.1.9 review prompt (the previous round)

Copy everything between the lines and paste it with the code attached.

---

Review the WebUI commit titled "WebUI v2.2.1.9 — THE COLD-BUILD-ANSWER + FAMILY-COLORS + ALERTS-COMPACT + REVIEW ROUND" (on top of 34b7613d — resolve it by title in brunogcar/agent; paste your SHA when you hand this over). Read the commit message first — it documents the round.

You are an independent senior code reviewer for a Brazilian financial-data WebUI (FastAPI + Jinja2 templates + one vanilla-JS frontend, app.js ~29.5k lines; Python 3.12; local SQLite data sources — CVM DFP/ITR statements, B3 COTAHIST quotes, B3 API instruments/derivatives/after-hours). The repo is github.com/brunogcar/agent.

WHAT THE ROUND SHIPPED (one user-feedback list + three external-LLM review rounds closed):

1. THE COLD-MISS KICK (the user's "AXIA3 still taking long to load, almost always fails on first try"): a first-ever financeiro visit to a SCOPED view (main/trajetoria/risco) answers an immediate `{building: true}` and kicks the SAME background rebuild the SWR rides (`_swr_kick`); the client (finFetchOverview/finBuildPoll in app.js) paints an honest "calculando…" pane and polls every 3s (budget ~12 min); a background FAILURE is recorded in `_SWR_FAILED` and surfaces as `_error` CONSUME-ON-READ (the retry re-kicks). The `full` view keeps the synchronous contract; the route + the service now default unknown views to `main`.
2. THE SWR FENCES (openai 2/6): the fingerprint RE-RESOLVES AFTER the build — a sync that landed mid-build (fp moved) SKIPS the store on both the bg and the synchronous paths (a mixed-generation payload never shadows a clean rebuild); a NEGATIVE stale age (a computed_at in the future) no longer qualifies for SWR.
3. THE MARKET-RULES SAVE CHAIN (openai 1/4): bootMarketSection's saveRules rides ONE serialized promise queue; each response judges ONLY the snapshot IT submitted (`submitted`, not the live state); `response.ok` IS the gate (a 500 with a JSON body no longer reads as a success); the failure rolls back to the last SERVER-confirmed state.
4. THE T/F GLOBAL TICKER RULES (the user's "if it ends with T its termo, same for fractions if it ends with F its ODD LOT"): `ticker_suffix` gains the market-letter keys (PETR4T → TERMO amber-700; ABCB10F → ODDLOT amber-500) in skills/_colors/vocab.py + the app.js mirror (TK_SUFFIX_COLORS/tkSuffix — the anti-drift test pins both).
5. THE EXTRA-FAMILY COLORS: `family_ticker_color()` — stock futures paint the MONTH-SHADE orange ramp (d=0 darkest → d=3+ lightest, the month letter + YY on the ticker, Brasília's clock); receipts/rights/warrants/block_trading paint ONE family hue each, with an F-suffixed symbol painting the family's F VARIANT (surpassing the odd-lot rule); after_hours paints the REGULAR 3/4/11/31-39 suffix scheme (no more root-hash rainbow); the company Extra subtabs + the termo tables ride the same rules.
6. THE EXTRA COLUMN SETS (the user's per-sub asks): the Categoria (SctyCtgyNm) column between Segmento and Mercado on every catalog sub; the futures drop Exercício/Tipo/Estilo; receipts/warrants/block drop Exercício/Vencimento/Tipo/Estilo; rights keep the full read; the termo table gains Segmento (its own SgmtNm) + Categoria/Mercado (the CLASS's instruments row).
7. THE ALERTS CARDS (the user's "just display alerta that passed the set alert, not whats not triggered it yet" + "with 1 entrie fit a 2 column, 2 line"): the price-alerts card lists ONLY the crossed limits (waiting/no-quote stay with the manager); both alert cards carry `compact: true` and ride the new two-line `.home-alert-compact` rows (the due text wraps — no side/bottom scrollbars on a lone entry); the market tab's one-word-per-line help-text fix (the stacking rule now covers #sp-market-body).
8. THE SMALLER REVIEW FIXES: the settings PUT overlays the request's cookie-derived theme/locale/accent over the file's values (openai 1.6/1.7 #2); the drawer's EVERY close path restores focus to the Menu toggle (#5); the dead .main-tabs/.theme-switcher CSS left (#8).

The main surfaces: webui/services/financials.py, webui/static/js/app.js, webui/static/css/app.css, webui/services/home.py, webui/services/tickers.py, webui/services/extra.py, webui/routes/system.py, webui/routes/api.py, skills/_colors/vocab.py, webui/templates/base.html, tests/webui/*.

REVIEW FOR (in priority order):

1. The building contract's races — the cold-miss kick vs the SWR stale serve vs the in-lock re-check (can two requests both answer building:true while NEITHER builds? can a poller spin forever after a crash between the kick and the marker write?); the failure marker's consume-on-read (a second pane polling the same (ns,ticker) after the first consumed the error — does anything still spin?); the ~12-min client budget vs the server's TTL.
2. The T/F rules' false positives — grep the B3 vocabularies for a LEGITIMATE ticker ending in T or F right after a digit that is NOT a termo/odd-lot (rights' D? block M/Q? the receipt E? the futures' own month letters?). The suffix now wins over the 3/4/11 class under it — does any surface render a PETR4T with the CLASS columns expecting green (PN)?
3. The family colors' precedence — the F variant vs the global ODDLOT rule (a receipts-table F-suffix vs the same symbol on the Busca pane: two different colors for one symbol, right or wrong?); the month-shade ramp's timezone + year-rollover edges (a December current month vs a January future: d=1?).
4. The column renderers' alignment — the per-sub mids array builds BOTH the headers and the cells (two .maps over the same list): count the columns for each sub (headers vs cells — one drift breaks the whole table); the termo table's 11 columns vs the 11 <td>s; the sort's data-sort-value still matching its column.
5. The triggered-only card's honesty — the empty state says "nothing fired": is a no-quote alert genuinely never-triggered (the quotes source down for a day — a crossed limit invisible)? Is that the right trade-off for a widget?
6. The save chain's interleavings — a failure's rollback repaint while a QUEUED later save still lands (the UI shows the rollback, the server has the later state — self-heals on the next edit?); the chain's catch-swallow (a poisoned queue?).
7. Overall search, not just the commit — grep for the retired things (the old column arrays, root_color on the after-hours renderer, the "Todos os alertas" subtitle), and for any OTHER surface rendering T/F-suffixed tickers that now silently changed color.

The webui suite runs with: .\venv\Scripts\python.exe -m pytest tests/webui -W error (expect ~1.604 passed, zero failures — and under TZ=America/Sao_Paulo).

OUTPUT FORMAT — a numbered list; each finding: severity (BLOCKER/HIGH/MED/LOW/NIT), file:line, the problem in 1-3 lines, and the concrete fix. End with: (a) your top-3 picks by impact/effort, (b) a one-line verdict — safe to keep running in production?

Do not restate the code back; only report issues and proposals.

---

## 1c · The v2.2.1.6 + v2.2.1.7 review prompt (an earlier round)

Copy everything between the lines and paste it with the code attached.

---

You are an independent senior code reviewer for a Brazilian
financial-data WebUI (FastAPI + Jinja2 templates + one vanilla-JS
frontend, app.js ~29k lines; Python 3.12; local SQLite data sources —
CVM DFP/ITR statements, B3 COTAHIST quotes). The repo is
github.com/brunogcar/agent. Review TWO commits together — they are
one round of user-driven changes:

1. **f65a50d5 — "WebUI v2.2.1.6 — THE BRFIN-BRAND + LEFT-DRAWER +
   TRAJETÓRIA-LAYOUT + MOVERS-BOTH-ENDS + REVIEW-11 ROUND"**
   — the BrFin brand pass, the ☰ left drawer (now the primary
   navigation), the Trajetória charts' one-row layout, the Painel
   digest's biggest-gainers+losers (3+3), the Carteira bars' boxed
   chrome, and 11 external-LLM review fixes.

2. **fe8827d0 — "WebUI v2.2.1.7 — THE TAB-RETIRE + CART-PILL-UNIFY +
   SCOPED-RISCO + PERF ROUND"**
   — the header's main tab bar RETIRED (the drawer is the nav; the
   ui.tabs setting rides the drawer), the 🎨/🌐 theme/accent/locale
   switchers moved from the topbar into ⚙️ Configurações → 🛠️ Global →
   Interface (the options read the theme registry), the BrFin→BraFin
   rename, the Carteira pills unified on the app-wide tab look, the
   Margens order (Bruta→Líquida→EBIT→EBITDA) + the TTM tables'
   headers, the Trajetória trimestral 20 periods, the Risco & Retorno
   pane's 6-metric manifest (`only=` — the 79-metric walk scoped), the
   statements-only fingerprint for the main view (a quotes sync no
   longer rebuilds it), the quarterly TTM opt-out, the WACC 1-read
   COE, the build timing line, and the review fixes (the sibling
   identity exclusivity, the deterministic best-date, the discarded
   wrapper's `__del__` net, the generic `/sections/` `?view=`).

The main surfaces touched: `webui/templates/base.html`,
`webui/static/js/app.js`, `webui/static/css/app.css`, `webui/nav.py`,
`webui/routes/api.py`, `webui/routes/pages.py`,
`webui/services/settings.py`, `webui/services/financials.py`,
`skills/cvm/financials/fetchers.py`, `skills/cvm/financials/modes/*`,
`skills/cvm/calculations/_registry.py` + `metrics/wacc.py`,
`data_sources/_cache.py`, `tests/webui/*`.

REVIEW FOR (in priority order):

1. **Correctness regressions** — the drawer's keyboard/ARIA contract
   (Alt+1..9, aria-current, focus management on open/close); the
   theme-cookie → settings-form handoff (the cookie stays the source
   of truth; can the form and the cookie disagree?); the scoped
   Risco manifest (does anything the pane renders still read a number
   the manifest doesn't compute?); the statements-only fingerprint
   (is any main-view payload content ACTUALLY price-derived and now
   stale across quote syncs?); the sibling-identity exclusivity
   (cd_cvm XOR cnpj — any legit case both are needed?).
2. **The perf round's claims** — walk the overview() path: the
   payload cache, the single-flight locks (including the
   hand-out-pin sweep + `__del__` net), the ends of the TTM walk.
   Anything that still rebuilds more than a view renders? Any lock
   that can deadlock or leak?
3. **Overall search, not just the commit** — grep for stragglers the
   renames left behind (BrFin, 🔔 alerts references, main-tab ids,
   the retired theme switchers), dead settings, i18n keys pointing at
   retired UI.
4. **Test honesty** — the tests pin strings; name any behavioral
   contract the pins can't express (the suite has no browser).

OUTPUT FORMAT — a numbered list; each finding: severity
(BLOCKER/HIGH/MED/LOW/NIT), file:line, the problem in 1-3 lines, and
the concrete fix. End with: (a) your top-3 picks by impact/effort,
(b) a one-line verdict — safe to keep running in production?

Do not restate the code back; only report issues and proposals.

---

## 2 · The reusable template (every future round)

Replace the ALL-CAPS slots and paste with the round's diff attached.

---

You are an independent senior code reviewer for a Brazilian
financial-data WebUI (FastAPI + Jinja2 + vanilla JS, Python 3.12,
local SQLite sources). The repo is github.com/brunogcar/agent. Review
commit **COMMIT-SHA** ("COMMIT-TITLE") — one user-driven round that
shipped: PASTE-THE-COMMIT-BODY'S-BULLET-SUMMARY (the what and the
why, 5-15 lines).

The main surfaces touched: LIST-FILES.

REVIEW FOR (in priority order):

1. **Correctness regressions** — the round's own new paths first,
   then their neighbors: any contract the change breaks that its
   tests don't catch?
2. **The round's claims** — walk the main changed path end-to-end;
   anything that doesn't hold the way the commit message says?
3. **Overall search, not just the commit** — grep the wider tree for
   stragglers the change leaves behind (renames, retired UI, dead
   settings, stale i18n).
4. **Test honesty** — name any behavioral contract the string-pinning
   suite can't express.

OUTPUT FORMAT — a numbered list; each finding: severity
(BLOCKER/HIGH/MED/LOW/NIT), file:line, the problem in 1-3 lines, and
the concrete fix. End with: (a) your top-3 picks by impact/effort,
(b) a one-line verdict — safe to keep running in production?

Do not restate the code back; only report issues and proposals.

---

## 3 · The pipeline/perf review prompt (the Financeiro 180s line)

Use this one when the ask is the company Financeiro page's load time
or the fetch→engine→metric pipeline (it is what the v2.2.1.8 pipeline
review rode):

---

You are an independent senior performance reviewer for a Brazilian
financial-data WebUI (FastAPI + vanilla JS; local SQLite sources:
CVM DFP/ITR statements, B3 COTAHIST, SGS macro). The repo is
github.com/brunogcar/agent. The user reports the company Financeiro
page "still takes lots of time and fails to load most of times over
180 seconds, requires multiple tries" and "its not caching at all,
companies that i loaded on last run, trying to load again". The team
is preparing a SPINOFF of this financial-data layer, so the
fetch→engine→metric pipeline's organization matters.

Review: `webui/services/financials.py` (payload orchestration),
`skills/cvm/financials/` (fetchers + modes + metrics),
`skills/cvm/calculations/` (the engine/metric registry),
`skills/_base/engine_cache.py` (the 3-layer engine cache),
`data_sources/_cache.py` (engine_cache.db, webui_payloads,
fingerprints), `webui/routes/api.py` (the financials endpoints).

DELIVER — numbered findings with severity (HIGH/MED/LOW), file+line,
the problem, and the fix; focus on (1) remaining hot-path waste in a
first-time build, (2) cross-run cache misses (anything that changes
fingerprints/namespaces between runs), (3) the pipeline's spinoff
seams (module boundaries that would block an extraction), (4) places
the WebUI still computes things no view renders. End with your TOP 3
picks (impact/effort).

Do not restate the code back; only report issues and proposals.

---

## 4 · Where the findings go

- **Accepted fixes** land in the next round's commit (the CHANGELOG
  row names them);
- **Accepted proposals that don't fit the round** land in
  [ROADMAP.md](ROADMAP.md) under the right `[category]`;
- **Pipeline/architecture proposals** land in
  [SPINOFF.md](SPINOFF.md) §4.8 (the financials seam);
- **Disagreements** are recorded, not litigated (see SPINOFF.md §10
  for the precedent).
