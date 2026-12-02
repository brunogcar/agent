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
- [x] **Export to Excel** — SHIPPED in v2.0.7: the Todas-as-métricas pane carries an "⬇ Exportar .xlsx" button → `/api/webui/company/{t}/export` streams an openpyxl workbook (Grupo/Métrica/Valor/Faixa, frozen header + autofilter). Values are the displayed PT-BR strings (parsing "R$ 1,87 bi" back to floats would be fragile).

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
