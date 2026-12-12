<- Back to [WebUI Overview](../WEBUI.md)

# 🗣️ Review Prompts — asking other LLMs to review the WebUI rounds

> **[v2.2.1.8]** The page the user asked for ("as you didnt provide
> page with instructions with prompt to ask other llms" + "next run,
> provide prompt to ask other llms to review 2.2.1.6 and 7"): one
> ready-to-paste prompt per round, plus the reusable template every
> future round reuses.
>
> **How to use**: pick the prompt below, paste it into any capable LLM
> (ChatGPT, Claude, Gemini, DeepSeek, Qwen…), and attach the code —
> either the whole repo ZIP, or just the two commits' diffs
> (`git show f65a50d5` + `git show fe8827d0`). The prompt tells the
> reviewer exactly what shipped, where to look, and how to answer.
>
> **What comes back** feeds the next round: every finding that the
> repo accepts lands in that round's commit (the `review —` lines in
> the CHANGELOG rows are this loop closing); every proposal that
> doesn't fit the round lands in [ROADMAP.md](ROADMAP.md).

---

## 1 · The v2.2.1.6 + v2.2.1.7 review prompt (the round this page ships with)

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
