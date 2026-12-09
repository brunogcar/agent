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
> **[v2.2.0] THE USER'S OWN EDIT** — this file now mirrors the user's
> post-v2.1.15.9 hand edit ("i manually edited ROADMAP, deleted what
> i didnt want"): the v2.1.15.9 batch's shipped items moved to the
> CHANGELOG, the retained backlog is below (the three registered
> income/performance items stay — B3 index exposure, DRIP, passive-
> income goal — say the word and they go too).

## 💼 Carteira (portfolio)

- [ ] **Thesis notes per position**
  - **Where**: Carteira → Positions → the position drawer (a free-text note + target price field).
  - **What changes**: a note + target price per ticker in the drawer, with "distance to target %".
  - **Result**: your investment thesis lives next to the position — not in a separate file.

- [ ] **B3 index exposure** (registered v2.1.15.9)
  - **Where**: Carteira → 🥧 Allocation (an "Indices" read) or the Painel.
  - **What changes**: how much of the book rides each index (IBOV/SMLL), holdings shared across indices, membership changes between snapshots (rank_history carries them).
  - **Result**: "am I really diversified?" — the index-overlap view.

- [ ] **Reinvestment (DRIP) what-if** (registered v2.1.15.9)
  - **Where**: Carteira → 📈 Evolution (a "DRIP" toggle on the simulator).
  - **What changes**: the same book with every dividend reinvested at the pay-date close (the replay engine + the price-by-date lookup already exist).
  - **Result**: "how much more would I have if I had reinvested every dividend?" — one toggle.

- [ ] **The Diário walk's dividend credits** (the intraday patrimônio is price-only)
  - **Where**: Carteira → 📈 Evolução → LIVE → 📅 Diário.
  - **What changes**: the walk marks qty × live price; a pay-date INSIDE the session doesn't land intraday (the day's credit rides the Caixa walk, not the patrimônio curve).
  - **Result**: honest by omission today — a session pay-date would make the walk step once, the design deserves its own round.

- [ ] **The user-level Caixa projection lane count** (the v2.2.0 surface shipped the tab; this is the polish follow-up)
  - **Where**: Carteira → 👤 user → 💰 Caixa.
  - **What changes**: the consolidated pane rides the same combo the account view wears; per-account lanes are next when a user scope wants its own KPI row (saldo por conta, não só o total).
  - **Result**: the whole-cash read keeps its account split one click deep.

- [ ] **Passive-income goal (Meta de renda passiva)** (registered v2.1.15.9; removed at the v2.1.7 reorg)
  - **Where**: Carteira → 🪙 Proventos (a progress KPI) + one settings key.
  - **What changes**: the renda passiva progress read ("R$ 812 de R$ 1.000 · 81%").
  - **Result**: your passive-income goal with a progress bar — the number you are actually working toward.

- [ ] **% of capital by investor type** (deepseek F4 — data-dependent; CHECKED in v2.1.12: the FRE does NOT carry it)
  - **Where**: company → 🏛️ Governança → Acionistas → Free Float (beside the counts chart).
  - **What changes**: the FRE's `distribuicao_capital` carries COUNTS by PF/PJ/Institucionais only — the CAPITAL share per type needs a quantity-by-type field the FRE does not have (verified against the synced schema in v2.1.12). Building it needs a different source (a custody/agent-level data set) or stays unbuilt — an honest "unknown", not a fabricated split.
  - **Result**: "who OWNS the float" (capital), not just "how many owners" (counts) — the question the tab's own subtitle asks.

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
