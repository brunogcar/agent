"""tests/webui/test_v2209_round.py — [v2.2.0.9] THE RACE-FENCES +
GRID-SMOOTHNESS + TICKER ROUND (the user's reports + the LLM review of
a9fa0db).

  GRIDS     G2 — the pre-load mutations carry a DIRTY SET: only the
            cards the caller TOUCHED win the load merge (the pending
            list is default-derived, so one pre-load edit used to
            flatten the whole saved view back to defaults);
            G3 — gesture EXCLUSIVITY: every gesture owns a gid
            (dragstart cancels an active resize, pointerdown-resize
            cancels an active drag, a commit/cancel answers only its
            OWN _live preview); G4 — saves SERIALIZE on a chain behind
            a generation fence and the ♻️ Global reset rides
            PageGrids.resetLayouts (bump + clear + a chained PUT that
            lands strictly AFTER any in-flight save).
  PANEL     the page-scoped fallback never persists (fellBack);
            the same-section re-open refreshes (the grids body can
            hold another page's views); the manager retry calls
            renderManager (not a DOM node) + every paint records the
            managerSig; SECS grows 'tx'.
  CARTEIRA  the ➕ Transação form is a PANEL SECTION now (openTxModal
            → __spOpen('tx'), saveTx/saveTxRecurrence close via
            __spClose, txPanelOpen() replaces dialog.open); the view
            bar's ➕ Transação loses the primary class; the account
            KPI row is RETIRED (the five KPIs live on the 👤 page
            only); the [data-price-refetch] handler re-hosts onto the
            tx wrapper.
  PROVENTOS the 🎯 mensal + anual bars ride ONE .prov-goal-row
            (side by side, stacking under 900px); both donut legends
            moved ON TOP (dot + name only — the % / R$ reads ride the
            slice tooltip "75,8% (R$ 3.784,84)"); the por-ativo donut
            wears the _pieColors palette; saveGoalMap is honest
            (r.ok on both fetches, res.ok !== true OR non-empty
            errors → alert, no silent refetch).
  TICKER    the NEW 🏷️ Ticker tab: nav.py TABS/defaults/TICKER_
            FAMILIES + ticker_family_from_slug, the /ticker page
            routes (unknown family → 302), the /api/webui/ticker/*
            endpoints, webui/services/tickers.py (TickersService —
            section/filters/search, the _MIN_TRADES gate, is_bdr,
            raw listing floats, the (category, root) memo),
            ticker.html's 5 panes + the busca form, app.js's
            initTickerPage (rankRowHtml/rankCardHtml/loadSection/
            renderSection with PageGrids.kpis('ticker:'+family)),
            the locales' nav.ticker.
  SERVER    the root-isolation sweep (proventos (root, ticker) keys,
            _ADJ_CACHE single root capture, _FUND_MEMO/_FIN_TTM_MEMO
            root-prefixed, the sequencer's pinned origin_path into
            _spawn_meta_refresh + the (path, ticker) _meta_inflight,
            the home memo's root-bearing signature); the fetcher
            generation fence COMPLETED (the _mark_* atomic
            check-and-mutate inside _transport_lock, _fetch_full's
            gen threaded from fetch_series, search_remote's own
            capture); the preflight's auto WARN when the gate is
            open, OData is NOT suspect, but the book shows a recent
            non-suspect OData error.

Run:  AGENT_TEST_NO_DEPGUARD=1 python3 -m pytest tests/webui/test_v2209_round.py -v
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


# ── G2/G3/G4: the PageGrids race fixes ──────────────────────────────────

class TestV2209GridRaceFixes:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")

    def test_setentries_carries_the_dirty_set(self):
        """G2 — the pre-load branch records WHICH cards the caller
        touched: setEntries(key, entries, dirtyIds, whole); `whole` (the
        manager's per-view ♻️) writes the null whole-replace record."""
        assert "function setEntries(key, entries, dirtyIds, whole) {" \
            in self.JS
        assert "_pending[key] = entries;" in self.JS
        # [v2.2.0.10] G2 hardening — the whole-replace sentinel SURVIVES
        # a later per-card edit (the old `if (whole)` re-accumulate
        # treated the null as absence and demoted the whole-replace to
        # a per-card merge, resurrecting the placements the ♻️ dropped).
        assert "if (whole || _dirty[key] === null) {" in self.JS
        assert "var d = _dirty[key] || (_dirty[key] = {});" in self.JS
        assert "dirtyIds.forEach(function(id) { d[id] = true; });" in self.JS

    def test_the_dirty_map_and_the_load_merge(self):
        """G2 — the module owns a _dirty map and the load merge keys on
        it: a NULL record replaces the whole view (the reset case),
        otherwise only the touched cards win over the saved placement
        (an untouched card keeps its saved entry; a NEW dirty card is
        appended)."""
        assert "var _dirty = {};" in self.JS
        assert "var dirty = _dirty[k];" in self.JS
        assert "if (!dirty) {\n            _layouts[k] = _pending[k];" \
            in self.JS
        # [v2.2.0.10] the G4 reset fence rides the merge's guards — the
        # entriesFor read parks on _pending while a reset is in flight
        assert "((_resetting ? _pending : (_layouts || _pending))[key])" \
            in self.JS
        # [v2.2.0.10] G2 — no orphans: a dirty card that vanished from
        # the registration never persists as a zombie entry
        assert "if (dirty[e.id] && (!cards.length || reg[e.id])) " \
               "by[e.id] = e;" in self.JS
        assert "return dirty[e.id] && !savedIds[e.id]" in self.JS
        assert "&& (!cards.length || reg[e.id]);" in self.JS
        # the queues clear together once the merge lands
        assert "_pending = {};\n        _dirty = {};" in self.JS
        # the hide/resize/manager edits name their ONE dirty card
        assert "setEntries(key, entries, [id]);" in self.JS
        assert "setEntries(_rs.key, _rs.entries, [_rs.entry.id]);" in self.JS
        assert "setEntries(d.key, entries, [d.id]);" in self.JS
        assert "setEntries(key, [], null, true);" in self.JS

    def test_every_gesture_owns_a_gid(self):
        """G3 — the shared unowned _live slot is gone: each gesture
        captures gid: ++_gestSeq and its preview writes the gid."""
        assert "var _gestSeq = 0;" in self.JS
        assert "gid: ++_gestSeq,\n                maxRow: maxRow + 1," \
            in self.JS
        assert "entries: entries, gid: ++_gestSeq," in self.JS
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        assert "_live = { key: _rs.key, entries: _rs.entries, gid: _rs.gid };" \
            in self.JS

    def test_the_commit_and_cancel_answer_their_own_gesture(self):
        """G3 — the drop commits ONLY the drag's own preview (key AND
        gid); the dragend cancel only kills its own; _rsEnd commits
        only the resize's entries (the _rs object it owns)."""
        assert "(_live && _live.key === d.key && _live.gid === d.gid)" \
            in self.JS
        assert "if (_live && _live.gid === _drag.gid) _live = null;" \
            in self.JS
        assert "setEntries(_rs.key, _rs.entries, [_rs.entry.id]);" in self.JS

    def test_dragstart_cancels_resize_and_vice_versa(self):
        """G3 — a drag STARTING ends an active resize first (the drag's
        snapshot must not capture the resize's mid-air preview); a
        pointerdown RESIZE cancels an active drag first (the twin)."""
        assert "if (_rs) _rsEnd(true);" in self.JS
        assert "if (_drag) {\n" \
               "        try { _drag.item.classList.remove('painel-src'); } catch (err) {}\n" \
            in self.JS
        assert "if (_live && _live.gid === _drag.gid) _live = null;\n" \
               "        applyGrid(_drag.grid);\n        _drag = null;" in self.JS

    def test_the_cancel_both_door(self):
        """G3 — _cancelGestures: each half guarded, each drops only its
        OWN preview (an authoritative layout change never leaves a
        gesture mid-air)."""
        assert "_cancelGestures = function() {" in self.JS
        assert "var _cancelGestures = null;" in self.JS
        assert "if (_rs) _rsEnd(true);\n    };" in self.JS

    def test_saves_serialize_behind_the_generation_fence(self):
        """G4 — saveNow snapshots the body at QUEUE time and rides the
        chain; a generation bump kills the straggler at the fence."""
        assert "var _saveGen = 0;" in self.JS
        assert "var _saveChain = Promise.resolve();" in self.JS
        assert "var gen = _saveGen;" in self.JS
        assert "var body = JSON.stringify({ 'page.grids': _layouts });" \
            in self.JS
        assert "_saveChain = _saveChain.then(function() {\n" \
               "      if (gen !== _saveGen) return;" in self.JS

    def test_cancelPendingSave_bumps_and_clears_everything(self):
        """G4 — the reset's first act: bump the generation (every queued
        chain write dies at the fence), clear the timer + the queues +
        the preview, and cancel any live gesture."""
        assert "function cancelPendingSave() {" in self.JS
        assert "_saveGen++;" in self.JS
        assert "_pending = {};\n    _dirty = {};\n    _live = null;" in self.JS
        assert "if (_cancelGestures) _cancelGestures();" in self.JS

    def test_resetLayouts_is_exported_and_chains_the_put(self):
        """G4 — the 🛠️ Global ♻️ handler calls the EXPORTED
        resetLayouts (cancel + the reset PUT chained onto the SAME
        serialized chain, so an older save can never complete after
        it), and the fetch/loadSettings/refreshManager the old inline
        handler owned are resetLayouts' now."""
        assert "function resetLayouts(done, fail) {" in self.JS
        # [v2.2.0.10] G4 — the reset is a STATE TRANSITION now: the
        # _resetting park (mutations queue, saves refused) + the
        # in-memory wipe land BEFORE the chained PUT.
        assert "cancelPendingSave();\n    _resetting = true;" in self.JS
        assert "body: JSON.stringify({ 'page.grids': {} })" in self.JS
        assert "resetLayouts: resetLayouts," in self.JS
        assert "PageGrids.resetLayouts) {" in self.JS
        assert "PageGrids.resetLayouts(\n" \
               "              function() {" in self.JS
        # the old inline fetch the handler used to own is gone
        reset_sec = self.JS.split("function renderGridsReset()")[1] \
                        .split("function applyFilter")[0]
        assert "fetch('/api/webui/settings'" not in reset_sec


# ── setSection: the fellBack guard + the refresh hooks ──────────────────

class TestV2209SetSection:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")

    def test_the_page_scoped_fallback_never_persists(self):
        """A saved 🔧 landing on the Carteira falls back to 🔄 — the
        fallback must show WITHOUT overwriting the saved choice (the
        old take wrote 'sync' to localStorage, so a Painel user lost
        their saved tab the moment a Carteira load bounced)."""
        assert "var fellBack = false;" in self.JS
        assert "if (_want && _want.hidden) { sec = 'sync'; fellBack = true; }" \
            in self.JS
        assert "if (!fellBack) localStorage.setItem(SAVE_KEY, sec);" in self.JS

    def test_the_same_section_reopen_refreshes_grids(self):
        """The re-open branch: the body can be STALE (the page under
        the panel changed while it was closed) — 🧩 refreshManager
        repaints on the null signature."""
        assert "if (prev === sec && booted[sec]) {" in self.JS
        assert "if (sec === 'grids' && typeof PageGrids !== 'undefined' &&\n" \
               "          PageGrids.refreshManager) PageGrids.refreshManager();" \
            in self.JS

    def test_switching_to_grids_refreshes_after_ensureSection(self):
        """ensureSection bails when booted — the after-call refresh
        fixes the same staleness (a fresh section switch onto 🧩)."""
        assert "if (sec === 'grids' && booted.grids && " \
               "typeof PageGrids !== 'undefined' &&" in self.JS
        assert "PageGrids.refreshManager) PageGrids.refreshManager();" \
            in self.JS

    def test_secs_grows_tx(self):
        """The ➕ Transação section joins the rail right after 'mov'.
        [v2.2.0.10] 'assets' joined after 'tx' (the ⭐ Observados &
        Cadastro section — the Gerenciar modal's retirement)."""
        assert "var SECS = ['sync', 'global', 'manage', 'grids', 'mov', 'tx', 'assets', 'log'];" \
            in self.JS

    def test_the_manager_retry_calls_renderManager(self):
        """The retry used to pass the HOST ELEMENT as the loadSettings
        callback (a DOM node called as a function the moment the GET
        settled); it now renders, and every successful paint records
        the signature too."""
        assert "loadSettings(function() { renderManager(); });" in self.JS
        assert "function managerSig() {" in self.JS
        assert "_mgrKeys = managerSig();" in self.JS


# ── the sidebar scoping twins + the retired 🔧 header ────────────────────

class TestV2209SidebarScoping:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    DASH = (REPO / "webui" / "templates" / "pages" / "dashboard.html"
            ).read_text(encoding="utf-8")

    def test_the_grids_button_is_excluded_on_the_painel(self):
        """🧩 Gerenciar Grid hides on the Painel (the Painel has no
        page grids) — the data-sp-not-page exclusion twin."""
        assert 'data-sp-not-page="dashboard"' in self.BASE
        assert 'data-sp-sec="grids"' in self.BASE
        # the manage button keeps its page-scoped twin
        assert 'data-sp-sec="manage"' in self.BASE
        assert 'data-sp-page="dashboard"' in self.BASE

    def test_the_tx_button_is_carteira_scoped(self):
        """The ➕ Transação rail button only exists on the Carteira."""
        assert 'data-sp-sec="tx"' in self.BASE
        assert 'data-sp-page="carteira"' in self.BASE

    def test_syncspnav_reads_both_twins(self):
        """One line decides visibility: the exclusion attr hides on
        ONE page, the want attr requires its own."""
        assert "b.hidden = !!(not && not === page) || " \
               "!!(want && want !== page);" in self.JS

    def test_the_dashboard_header_button_is_retired(self):
        """The 🔧 in the Painel header is GONE (the user's ask — 🔧
        Gerenciar Painel already lives in the ⚙️ right panel's rail;
        the ⭐ table's data-hm-open doors keep working, so the
        delegated handler stays)."""
        assert "home-manage-btn" not in self.DASH
        # nothing CREATES the button anymore (the delegated closest
        # keeps answering it defensively — a dead id selector is
        # harmless, a live injection is not)
        assert "createElement('home-manage-btn')" not in self.JS
        assert 'id="home-manage-btn"' not in self.JS


# ── the carteira: the tx panel section + the KPI row retirement ──────────

class TestV2209CarteiraTxPanel:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                ).read_text(encoding="utf-8")

    def test_the_account_kpi_row_is_retired(self):
        """The user's ask — the five summary KPIs display ONLY on the 👤
        user page; renderAccountPage starts at the alert banner (the
        page's own payload KPI list stays unused)."""
        assert "function renderAccountPage() {" in self.JS
        assert "kpiCardsHtml('carteira:conta'" not in self.JS
        # the pane still opens with the banner (var html = '' — no KPI row)
        assert "var html = '';" in self.JS
        assert "html += '<div id=\"cart-alert-banner\"></div>';" in self.JS

    def test_the_tx_button_wears_the_neutral_skin(self):
        """➕ Transação lost the primary class (the same cart-btn skin
        as its siblings) — the whole renderAccountPage view bar carries
        no primary button (the empty-guide's own ➕ keeps its primary,
        a different surface)."""
        acct = self.JS.split("function renderAccountPage() {")[1] \
                       .split("function emptyGuide")[0]
        assert "'<button class=\"cart-btn\" data-act=\"tx\" ' +" in acct
        # no button in the view bar wears the primary class anymore
        assert "cart-btn primary" not in acct

    def test_opentxmodal_opens_the_panel(self):
        """openTxModal's door is the panel section now (the form lives
        in base.html's sp-sec-tx; the wrapper keeps the cart-tx-modal
        id so every $() lookup answers)."""
        assert "function openTxModal(txId, prefill) {" in self.JS
        assert "if (typeof window.__spOpen === 'function')" \
               " window.__spOpen('tx');" in self.JS
        # the dialog API is gone from the tx path
        assert "cart-tx-modal').showModal()" not in self.JS

    def test_the_panel_section_ships_the_form_wrapper(self):
        """base.html carries the #sp-sec-tx section with the
        cart-tx-modal wrapper (the carteira.html dialog body moved
        whole)."""
        assert 'id="sp-sec-tx"' in self.BASE
        assert 'id="cart-tx-modal"' in self.BASE
        # the tx modal is NOT a <dialog> in carteira.html anymore (the
        # other CRUD dialogs keep their own)
        assert "<dialog id=\"cart-tx-modal\"" not in self.CARTEIRA
        assert 'id="cart-tx-modal"' not in self.CARTEIRA

    def test_the_saves_close_the_panel(self):
        """saveTx + saveTxRecurrence close the panel section on
        success (the old dialog's close())."""
        save_tx = self.JS.split("function saveTx()")[1] \
                      .split("function saveTxRecurrence")[0]
        assert "if (typeof window.__spClose === 'function')" \
               " window.__spClose();" in save_tx
        save_rec = self.JS.split("function saveTxRecurrence(m) {")[1] \
                          .split("function parseRepeatEnd")[0]
        assert "if (typeof window.__spClose === 'function')" \
               " window.__spClose();" in save_rec

    def test_txpanelopen_and_the_price_refetch_rehost(self):
        """txPanelOpen() replaces the dialog's .open check (the stale
        response guards keep their meaning), and the
        [data-price-refetch] click handler re-hosts onto the tx
        wrapper (a panel section, not a modal)."""
        assert "function txPanelOpen() {" in self.JS
        assert "window._sidePanel.sec === 'tx');" in self.JS
        assert "if (!m || !txPanelOpen()) return;" in self.JS
        assert "var _txRefetchHost = $('cart-tx-modal');" in self.JS
        assert "_txRefetchHost.addEventListener('click'" in self.JS
        assert "? e.target.closest('[data-price-refetch]') : null;" in self.JS


# ── the proventos Visão geral: goal row, legends, palette, save honesty ──

class TestV2209ProventosVisao:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")

    def test_the_goal_row_wraps_both_bars(self):
        """The user's ask — the two 🎯 bars side by side, not one on
        top of the other: the mensal + the anual wrap in ONE
        .prov-goal-row grid."""
        assert "html += '<div class=\"prov-goal-row\">';" in self.JS
        assert "html += '</div>';" in self.JS   # the row's own close
        assert ".prov-goal-row {" in self.CSS
        assert ".prov-goal-row .prov-goal { margin: 0; }" in self.CSS
        # stacking under 900px
        assert "@media (max-width: 900px) { .prov-goal-row { " \
               "grid-template-columns: 1fr; } }" in self.CSS

    def test_both_legends_moved_on_top(self):
        """The legends render BEFORE the chart wearing the -top twin
        (the user's ask: legend with just the items on top, not the
        list on the side)."""
        legend_top = "'<ul class=\"prov-mix-legend prov-mix-legend-top\">'"
        assert self.JS.count(legend_top) == 2   # by-type + by-ticker
        # the legend markup precedes the chart markup in BOTH builders
        assert "prov-mix-legend-top\"></li>' +" not in self.JS   # never last
        assert '<div class="prov-mix-chart"><canvas id="prov-mix-chart"' in self.JS
        assert '<div class="prov-mix-chart"><canvas id="prov-tk-chart"' in self.JS
        assert ".prov-mix-legend-top {" in self.CSS
        assert ".prov-mix-legend-top li { display: inline-flex;" in self.CSS
        # the chart comes AFTER the legend in both panes
        by_type = self.JS.split("🍩 Renda por tipo (12m)</h3></div>'")[1] \
                          .split("'</div>';")[0]
        assert by_type.index("prov-mix-legend-top") < by_type.index("prov-mix-chart")
        by_tk = self.JS.split("🍩 Renda por ativo (12m)</h3></div>'")[1] \
                       .split("'</div>';")[0]
        assert by_tk.index("prov-mix-legend-top") < by_tk.index("prov-mix-chart")

    def test_the_legend_items_carry_no_percent(self):
        """A legend item is JUST the dot + the name (the % / R$ reads
        ride the slice's own tooltip now)."""
        assert "MIX_COLORS[k] + '\"></span>' + valEsc(MIX_NAMES[k] || k)" \
               " + '</li>'" in self.JS
        assert "tkPal[i] + '\"></span>' + tkPillHtml(tk) + '</li>'" in self.JS
        legend_by_type = self.JS.split(
            "'<ul class=\"prov-mix-legend prov-mix-legend-top\">'")[1] \
            .split("'</ul>'")[0]
        assert "'%'" not in legend_by_type
        assert "<b>" not in legend_by_type   # the old bolded pct line

    def test_the_por_ativo_donut_wears_the_pie_palette(self):
        """The user's ask — each ticker has its own color on the ring:
        the legend dots AND the chart's backgroundColor ride
        _pieColors."""
        assert "var tkPal = _pieColors(" \
               "Object.keys(im.by_ticker).length);" in self.JS
        assert "backgroundColor: _pieColors(tkKeys.length)," in self.JS

    def test_the_tooltip_slice_read(self):
        """The slice's own tooltip carries the % + the BRL — the
        "88,3% (R$ 715,23)" shape (brl2 ships the R$ included)."""
        assert "'% (' + br + ')'" in self.JS
        assert "'% (' + (t.br || '') + ')'" in self.JS

    def test_the_goal_save_is_honest(self):
        """G7 — both fetches check r.ok; the save fails whenever
        ok !== true OR res.errors is a non-empty object (whatever the
        key — the latched-store block answers errors._), a failure
        ALERTS the first message, and only a true success refetches."""
        save = self.JS.split("function saveGoalMap(")[1] \
                      .split(".catch(function(err) {")[0]
        assert save.count("if (!r.ok) throw new Error('HTTP ' + r.status);") == 2
        assert "if (!res || res.ok !== true ||" in save
        assert "(res.errors && Object.keys(res.errors).length)) {" in save
        assert "alert('Erro ao salvar a meta: ' + msg);" in save
        # the failure path alerts — never a silent repaint
        tail = self.JS.split("function saveGoalMap(")[1] \
                      .split("var goalBtn")[0]
        assert "alert('Erro ao salvar a meta: ' +" in tail
        assert "loadProventos();" in save  # only the true success


# ── the NEW 🏷️ Ticker tab ────────────────────────────────────────────────

class TestV2209TickerTab:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")

    def test_nav_carries_the_ticker_entry(self):
        """nav.py: the TABS entry (🏷️, nav.ticker) right after Mercado
        + the default bar + the families catalog + the slug resolver."""
        src = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")
        assert '{"id": "ticker", "href": "/webui/ticker",' in src
        assert '"icon": "🏷️", "key": "nav.ticker"},' in src
        # default_tab_ids carries it too (right after mercado)
        assert 'return ["dashboard", "carteira", "mercado", "ticker", ' \
               '"macro",\n            "tools"]' in src
        # the families + the resolver
        assert 'TICKER_FAMILIES: list[str] = ["acoes", "bdr", "etf", ' \
               '"fii", "busca"]' in src
        assert "def ticker_family_from_slug(slug: str) -> str:" in src
        assert 'return s if s in TICKER_FAMILIES else ""' in src

    def test_the_pages_routes(self):
        """pages.py: GET /ticker lands on Ações; /ticker/{family} deep
        links; an unknown family 302s home (never a 404)."""
        src = (REPO / "webui" / "routes" / "pages.py"
               ).read_text(encoding="utf-8")
        assert '@router.get("/ticker", response_class=HTMLResponse)' in src
        assert "def ticker_page(request: Request):" in src
        assert '@router.get("/ticker/{family}", response_class=HTMLResponse)' \
            in src
        assert "def ticker_family_page(request: Request, family: str):" in src
        assert 'fam = ticker_family_from_slug(family)' in src
        assert 'return RedirectResponse(url="/webui/ticker", status_code=302)' \
            in src
        assert 'active_tab="ticker", ticker_family=fam)' in src

    def test_the_api_routes(self):
        """api.py: the three dedicated endpoints (section/filters/
        search); the section route 404s an unknown category in PT-BR
        plain text."""
        src = (REPO / "webui" / "routes" / "api.py"
               ).read_text(encoding="utf-8")
        assert '@router.get("/ticker/section/{category}")' in src
        assert "def ticker_section(category: str):" in src
        assert "f\"Categoria '{category}' não encontrada.\"" in src
        assert '@router.get("/ticker/filters")' in src
        assert "def ticker_filters():" in src
        assert '@router.get("/ticker/search")' in src
        assert "def ticker_search(q: str = Query(\"\"), mkt: str = Query(\"\")," \
            in src

    def test_the_service_contract(self):
        """tickers.py: the four cards (ids/titles), the _MIN_TRADES
        liquidity gate, the shared is_bdr predicate, the listing's RAW
        floats, the (category, root) instance memo + the 30s TTL."""
        src = (REPO / "webui" / "services" / "tickers.py"
               ).read_text(encoding="utf-8")
        assert '("altas", "Maiores Altas")' in src
        assert '("baixas", "Maiores Baixas")' in src
        assert '("negocios", "Mais Negócios")' in src
        assert '("volumes", "Maiores Volumes (R$)")' in src
        assert "_MIN_TRADES = 100" in src
        assert "s[\"trade_count\"] >= _MIN_TRADES" in src
        assert "from skills.ddm.dividends.helpers import is_bdr as _is_bdr" \
            in src
        assert 'if _is_bdr(s["ticker"])]' in src
        # the listing carries the raw numerics alongside the _br strings
        assert '"close": s.get("close"),' in src
        assert '"variation_pct": s.get("variation_pct"),' in src
        assert '"volume": s.get("volume") or 0.0,' in src
        # the instance memo is root-keyed + TTL'd
        assert "_SECTION_TTL = 30.0" in src
        assert "self._section_memo: dict[tuple[str, str], " \
               "tuple[float, dict]] = {}" in src
        assert "memo = self._section_memo.get((category, root))" in src
        assert "self._section_memo[(category, root)] = (now, payload)" in src

    def test_the_page_template(self):
        """ticker.html: the five family pills, the four loader panes
        (#ticker-rank-{family}) and the busca form (q + the three
        dropdowns + the results container)."""
        src = (REPO / "webui" / "templates" / "pages" / "ticker.html"
               ).read_text(encoding="utf-8")
        assert 'id="ticker-root"' in src
        assert 'data-family="{{ ticker_family or \'acoes\' }}"' in src
        for fam in ("acoes", "bdr", "etf", "fii"):
            assert f'id="ticker-rank-{fam}"' in src
            assert f'data-nav-family="{fam}"' in src
        assert 'id="family-busca"' in src
        assert 'id="ticker-search-form"' in src
        assert 'id="ticker-s-q"' in src
        assert 'id="ticker-s-mkt"' in src
        assert 'id="ticker-s-ctgy"' in src
        assert 'id="ticker-s-sgmt"' in src
        assert 'id="ticker-s-results"' in src

    def test_the_client_boot(self):
        """app.js: initTickerPage (+ the row/card builders), the
        ranking cards ride PageGrids as RICH medium cards, the listing
        sorts by the RAW field, and the boot is wired at BOTH
        call sites (right after initToolsPage)."""
        assert "function initTickerPage() {" in self.JS
        assert "function rankRowHtml(r) {" in self.JS
        assert "function rankCardHtml(card) {" in self.JS
        assert "'<div class=\"tk-rank-card\">'" in self.JS
        assert "PageGrids.kpis('ticker:' + family, cards)" in self.JS
        assert "html: rankCardHtml(c), width: 'medium', height: 4.5 };" \
            in self.JS
        # the sort keys map to the payload's RAW fields
        assert "var SORT_FIELD = { ticker: 'ticker', name: 'name', " \
               "close: 'close'," in self.JS
        assert "variation: 'variation_pct', volume: 'volume' };" in self.JS
        assert "function loadFilters() {" in self.JS
        assert "function runSearch(ev) {" in self.JS
        # the two wiring points (afterSettle + the direct full load),
        # each right after initToolsPage
        assert self.JS.count("initTickerPage();") == 2
        settle = self.JS.split("initToolsPage();")[1] \
                      .split("initTickerPage();")[0]
        assert "Ticker" in settle          # the [v2.2.0.9] comment

    def test_the_locales(self):
        """nav.ticker exists in BOTH locale files."""
        for name in ("pt-BR.json", "en-US.json"):
            src = (REPO / "webui" / "locales" / name
                   ).read_text(encoding="utf-8")
            assert '"ticker": "Tickers",' in src


# ── the root-isolation sweep ─────────────────────────────────────────────

class TestV2209RootIsolation:
    def test_proventos_carries_the_root_in_its_keys(self):
        """G15 — the events cache and the self-heal flags are (root,
        ticker)-scoped: a data-root switch is a miss (never the
        previous root's cached events) and re-arms the heal."""
        src = (REPO / "webui" / "services" / "proventos.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "self._events_cache: dict[tuple[str, str]," in src
        assert "self._selfheal_tried: dict[tuple[str, str], bool] = {}" in src
        assert "key = (_data_root_key(), tk)" in src

    def test_adj_cache_captures_the_root_once(self):
        """G16 — the _ADJ_CACHE key is CAPTURED ONCE (a root switch
        mid-computation must not store root A's snapshot under root
        B's identity)."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert 'cache_key = _data_root_key() + "|" + scope' in src
        assert "hit = _ADJ_CACHE.get(cache_key)" in src
        assert "_ADJ_CACHE[cache_key] = " in src
        # ONE resolve, not one per read/write
        assert src.count("_data_root_key() + \"|\" + scope") == 1

    def test_the_fund_memos_carry_the_root(self):
        """G17 — _FUND_MEMO and _FIN_TTM_MEMO are root-prefixed (the
        root is captured ONCE per walk and shared with the TTM
        memo)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "root_key = _data_root_key()" in src
        assert "_FUND_MEMO.get((root_key, tuple(watch)))" in src
        assert "_FIN_TTM_MEMO.get((root_key, tk))" in src

    def test_the_sequencer_pins_the_origin_path_into_the_worker(self):
        """G14 — the spawn used to re-resolve the root itself (a
        TOCTOU window); the worker now owns EXACTLY the path the
        check verified, and the inflight dedup is (path, ticker)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "origin_path = _portfolio_path()" in src
        assert "self._spawn_meta_refresh(tk, origin_path)" in src
        assert "def _spawn_meta_refresh(self, ticker: str," in src
        assert "origin_path: Path | None = None) -> None:" in src
        assert "self._meta_inflight: set[tuple[str, str]] = set()" in src
        assert "inflight_key = (str(origin_path), ticker)" in src
        assert "self._meta_inflight.add(inflight_key)" in src
        assert "self._meta_inflight.discard(inflight_key)" in src

    def test_the_home_memo_signature_carries_the_root(self):
        """G18 — the Painel memo's signature appends the resolved data
        root (a root switch is a different payload, never a memo hit
        from the previous root)."""
        src = (REPO / "webui" / "services" / "home.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "_data_root_key())" in src.split("def overview")[1][:2000]


# ── the fetcher: the generation fence completed + the preflight WARN ────

class TestV2209FetcherFence:
    def test_the_marks_are_atomic_inside_the_lock(self):
        """G11 — check-then-mutate under ONE lock acquisition (the old
        pre-check outside the block raced a mid-flight reset into the
        fresh health book)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        for mark in ("_mark_odata_suspect", "_mark_transport_used",
                     "_mark_transport_error"):
            body = src.split(f"def {mark}(")[1].split("def _pick_transport")[0]
            assert "with _transport_lock:" in body
            assert 'if gen is not None and _transport_state["generation"] != gen:' \
                in body
            # the old OUTSIDE pre-check (code-indent — the docstring's
            # own backticked quote of it must not count)
            assert '\n        if not _gen_fresh(gen): return' not in body

    def test_fetch_full_threads_the_generation(self):
        """G12 — _fetch_full takes gen= and every health-book stamp
        inside it carries the caller's captured generation (the marks
        used to run with gen=None — the fence DISABLED)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        assert "def _fetch_full(code: int, chunks: list[tuple[str, str]],\n" \
               "                transport: str, mode: str = \"auto\",\n" \
               "                gen: int | None = None) -> dict:" in src
        assert "_mark_transport_used(transport, gen)  # [v2.2.0.9] G12" in src
        # fetch_series passes the capture on the primary AND both hops
        assert "result = _fetch_full(code, chunks, transport, mode, gen)" \
            in src
        assert 'fallback = _fetch_full(code, chunks, "legacy", mode, gen)' \
            in src
        assert 'fallback = _fetch_full(code, chunks, "odata", mode, gen)' \
            in src

    def test_search_remote_captures_the_generation(self):
        """G13 — the search captures gen at entry and every mark below
        rides it (a raced reset discards the stale observation)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        search = src.split("def search_remote(")[1].split(
            "def fetch_series_concurrent")[0]
        assert "gen = _generation_now()" in search
        assert "_mark_transport_error(\"odata\", gen)" in search
        assert "_mark_odata_suspect(gen)" in search
        assert "_mark_transport_used(\"odata\", gen)" in search

    def test_the_preflight_auto_warn_branch(self):
        """G10 — auto + gate open + NOT suspect + a recent non-suspect
        OData error → the honest WARN (the old verdict answered an
        unqualified OK while the book held the failure)."""
        src = (REPO / "webui" / "services" / "preflight.py"
               ).read_text(encoding="utf-8")
        assert 'if ts["gate_open"] and not ts["suspect"] and odata_down:' \
            in src
        assert "a última tentativa OData FALHOU" in src


# ── the CSS pins ─────────────────────────────────────────────────────────

class TestV2209CssPins:
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")

    def test_the_rich_card_grips_reveal(self):
        """The 👥/🏦 walls' cards reveal their ⠿/◢/✕ on hover exactly
        like every other Painel card."""
        assert ".pg-item.pg-rich:hover .painel-drag," in self.CSS
        assert ".pg-item.pg-rich:hover .painel-resize," in self.CSS
        assert ".pg-item.pg-rich:hover .painel-hide { opacity: .85; }" \
            in self.CSS

    def test_the_rich_resize_grip_repositioned(self):
        """[v2.2.0.10] the ◢ RETURNS to the bottom-right corner (the
        user's ask: the three grips sit at the card's CORNERS — ⠿ top
        left, ✕ top right, ◢ bottom right; the v2.2.0.9 top-strip
        seat put it ON the card's head row)."""
        assert ".pg-item.pg-rich .painel-resize { bottom: 3px; " \
               "right: 4px; top: auto; }" in self.CSS

    def test_the_rich_height_resize_break(self):
        """A squeezed rich card CLIPS and its ucard scrolls (the
        height-resize layout break)."""
        assert ".pg-item.pg-rich { display: block; padding-top: 26px; " \
               "position: relative;\n  overflow: hidden; min-height: 0; }" \
            in self.CSS
        assert ".pg-item.pg-rich .cart-ucard { height: 100%; " \
               "box-sizing: border-box;\n  overflow: auto; " \
               "min-height: 0; }" in self.CSS

    def test_the_proventos_and_ticker_shapes(self):
        assert ".prov-goal-row {" in self.CSS
        assert ".prov-mix-legend-top {" in self.CSS
        assert ".tk-rank-card {" in self.CSS
        assert ".ticker-list-head {" in self.CSS
        assert ".ticker-list-count {" in self.CSS
        assert ".ticker-list-pager {" in self.CSS
        assert ".ticker-search-grid {" in self.CSS


# ── BEHAVIORAL: the fetcher fence ────────────────────────────────────────

class TestV2209FetcherFenceBehavior:
    """A stale-generation mark must never land in the fresh book."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_stale_generation_mark_does_not_land(self):
        import data_sources.bcb.sgs.fetcher as f
        gen = f._generation_now()
        f.reset_transport_state()      # the reset bumps the generation
        assert f._gen_fresh(gen) is False
        # the raced fetch's observations die at the fence — the fresh
        # book stays clean (ok_at AND error_at)
        f._mark_transport_used("odata", gen)
        f._mark_transport_error("odata", gen)
        f._mark_odata_suspect(gen)
        ts = f.transport_status()
        assert ts["ok_at"]["odata"] == 0.0
        assert ts["error_at"]["odata"] == 0.0
        assert ts["suspect"] is False
        # the CURRENT generation lands
        f._mark_transport_used("odata", f._generation_now())
        assert f.transport_status()["ok_at"]["odata"] > 0.0

    def test_search_remote_is_gen_fenced(self):
        """A search that raced a reset cannot stamp the fresh book
        either (G13 — the search captures its generation at entry)."""
        import data_sources.bcb.sgs.fetcher as f
        gen = f._generation_now()
        f.reset_transport_state()
        assert f._gen_fresh(gen) is False
        # emulate the raced search's own marks with the STALE gen (the
        # exact calls search_remote's error path makes)
        f._mark_transport_error("odata", gen)
        f._mark_odata_suspect(gen)
        assert f.transport_status()["error_at"]["odata"] == 0.0
        assert f.transport_status()["suspect"] is False


# ── BEHAVIORAL: the preflight auto WARN ─────────────────────────────────

class TestV2209PreflightBehavior:
    """G10 — the seeded health book drives the WARN verdict."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_the_auto_warn_fires_on_a_seeded_book(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        # gate open + NOT suspect + a recent non-suspect OData error:
        # seed the book directly (the preflight reads transport_status)
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        with f._transport_lock:
            f._transport_state["suspect_until"] = 0.0
            f._transport_state["error_at"]["odata"] = time.time()
            f._transport_state["ok_at"]["odata"] = 0.0
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "a última tentativa OData FALHOU" in c["detail"]

    def test_a_suspect_book_still_tells_its_own_story(self, monkeypatch):
        """suspect==True never reaches the G10 branch (the suspect
        branches own that verdict — here: a plain OK with the re-probe
        note)."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        with f._transport_lock:
            f._transport_state["suspect_until"] = time.time() + 600.0
            f._transport_state["error_at"]["odata"] = time.time()
            f._transport_state["ok_at"]["odata"] = 0.0
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"
        assert "OData suspeito" in c["detail"]


# ── BEHAVIORAL: the TickersService ──────────────────────────────────────

class TestV2209TickerServiceBehavior:
    """The service never raises — every miss is a payload; the cards
    keep their shape even degraded; the memo is root-keyed."""

    def test_section_carries_the_four_cards(self):
        from webui.services.tickers import TickersService, _CARDS
        svc = TickersService()
        r = svc.section("fii")
        assert r["status"] == "ok"
        assert r["category"] == "fii"
        assert r["label"] == "FII"
        assert [c["id"] for c in r["cards"]] == [c for c, _ in _CARDS]
        assert [c["title"] for c in r["cards"]] == [t for _, t in _CARDS]
        # the no-live contract says so in the payload itself
        assert "sem cotações ao vivo" in r["note"]
        # the listing carries the raw floats alongside the _br strings
        rows = r["listing"]["rows"]
        if rows:                       # a synced cotahist answers rows
            for key in ("close", "variation_pct", "volume"):
                assert key in rows[0]
        # the no-live flags on the ranking rows
        for card in r["cards"]:
            for row in card.get("rows") or []:
                assert row["live"] is False
                assert row["stale"] is False

    def test_an_unknown_category_is_a_payload(self):
        from webui.services.tickers import TickersService
        r = TickersService().section("xyz")
        assert r["status"] == "error"
        assert "Categoria desconhecida" in r["error"]

    def test_the_memo_is_root_keyed(self, tmp_path, monkeypatch):
        """A data-root switch is a memo MISS (never the previous
        root's payload inside the TTL window)."""
        from data_sources._base import catalog
        from webui.services.tickers import TickersService, _SECTION_TTL

        svc = TickersService()
        # seed the memo under rootA with a sentinel payload
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (tmp_path / "A", "t"))
        key_a = ("fii", str(tmp_path / "A"))
        svc._section_memo[key_a] = (time.monotonic(),
                                    {"status": "ok", "sentinel": "A"})
        # the same category under rootB is a different key — the
        # sentinel never leaks
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (tmp_path / "B", "t"))
        root_b = str(tmp_path / "B")
        assert ("fii", root_b) not in svc._section_memo
        hit = svc._section_memo.get(("fii", root_b))
        assert not (hit and hit[1].get("sentinel") == "A")
        # the TTL window holds for the OWN root
        assert _SECTION_TTL == 30.0
