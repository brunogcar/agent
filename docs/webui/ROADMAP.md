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
- [ ] **Theme accent color** — user-selectable accent (teal, blue, violet, orange) via CSS variable override; pairs naturally with the v1.20 settings schema.
- [ ] **Color-scheme expansion (next waves)** — the v1.28.6 registry now holds cargo/tipo/ativo/ticker/ISIN (vocab.py), the proventos pastels (proventos.py), the eventos dark set (eventos.py) and the DPA value ranking (dpa.py), all live on the company page + Mercado. Next: the user's remaining spreadsheet rules — transaction types in the Carteira ledger, FIIs (when the user shares their sheet conventions) — each one a dict + helper in the registry, the client mirrors only what it must.
- [ ] **i18n honesty pass** — externalize app.js strings via a `window.I18N` dump OR document pt-BR as the content language and keep en-US for the shell.
- [ ] **Accessibility (the remaining half)** — the v2.0.6 round shipped the tab half (role=tablist/tab + aria-selected on every tab bar, the ←/→/Home/End roving listener). Still open: aria-labels on the charts (canvas has no text for screen readers) and keyboard nav on the search dropdown (the arrow keys only walk the picker's own suggestions today).
- [ ] **Mobile** — sidebar hamburger (the sidebar renders open and squeezes content on every page at 390px today), `overflow-x` on wide tables, touch pan on charts. (The drag-and-drag Gerenciar rows need a touch fallback — the ⠿ grip is mouse-only, the ▲▼ arrows carry touch.)

### Export
- [ ] **Download report** — "Download as HTML" on each company page (reuse `build_dashboard()`).
- [ ] **Export to Excel** — export ratios table to .xlsx.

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
