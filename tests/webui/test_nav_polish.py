"""tests/webui/test_nav_polish.py — the v2.0.6 navigation + painel round.

The user's four reports, one section each (plus the roadmap items the
round shipped):

  1. THE NAVIGATION LOCK — "click on another switching tabs doesn't
     change the tabs, just F5 fixes": two rapid htmx navigations raced
     (the late response swapped into the DETACHED old node but still
     pushed ITS url — page and url disagreed until F5). app.js now
     aborts the in-flight #content/#tab-content flight on every new
     one (last-click-wins) and shows a top .nav-progress strip while a
     flight is live.
  2. THE HOVER-PREFETCH STORM — "loads incomplete or try to at the end
     load extra pages from next subtab": the v1.5 data-lazy +
     prefetchSubtab fired EVERY pane's engine build on bare mouseovers.
     Retired: no data-lazy attribute ships in any template, no
     prefetchSubtab lives in app.js.
  3. THE PANE-LOADING PLACEHOLDER — every lazy pane wears the shared
     _pane_loading.html (spinner + label + the live .pane-loading-
     elapsed counter app.js's ticker keeps).
  4. THE KPI GRID ALIGNMENT — "make every KPIs macro KPI align with
     the size of the KPIs de tickers (14 + 7 take the full page
     length)": .home-kpis .kpi-grid wears the ticker grid's own
     minmax(300px, 1fr) columns + gap.
  5. THE DRAG-AND-DROP REORDER — the Gerenciar Painel's ordered rows
     (macro KPIs, ticker KPIs, ranking cards) gain the ⠿ handle: the
     same-list dragstart/dragover/drop commit reorders the settings
     array and saveLayout() runs (the ▲▼ arrows stay).
  6. THE A11Y TABLISTS (the roadmap's item) — role=tablist/tab +
     aria-selected on the main tab bar (server-side) and the company
     tab bar, the JS boot pass for the subtab pills, and the ←/→/Home/
     End roving listener.

Run:  python -m pytest tests/webui/test_nav_polish.py -v
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.webui.conftest import REPO  # noqa: E402

APP_JS = REPO / "webui" / "static" / "js" / "app.js"
APP_CSS = REPO / "webui" / "static" / "css" / "app.css"
TPL = REPO / "webui" / "templates"

TAB_PARTIALS = [
    "partials/tab_preco.html", "partials/tab_financials.html",
    "partials/tab_valuation.html", "partials/tab_historical.html",
    "partials/tab_proventos.html", "partials/tab_options.html",
    "partials/tab_shareholders.html", "partials/tab_insiders.html",
    "partials/tab_governance.html", "pages/macro.html",
    "pages/mercado.html",
]


# ── 1. The navigation lock + the progress bar ────────────────────────────────

def test_nav_lock_aborts_in_flight_navigation():
    """The beforeRequest handler owns LAST-CLICK-WINS: a new navigation
    on either surface (#content or #tab-content) aborts the previous
    flight before it can land a stale swap + url push."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "htmx:beforeRequest" in js
    # the guard scopes BOTH navigation surfaces (the htmx link + the
    # deep-nav htmx.ajax fetches ride the same lock)
    assert "tgt.id !== 'content' && tgt.id !== 'tab-content'" in js
    # the abort + the flight tracking + the loadend cleanup
    assert "_navFlightXhr.abort()" in js
    assert "_navFlightXhr = d.xhr" in js
    assert "loadend" in js
    # the progress strip exists (shown/hidden by the same handler)
    assert "nav-progress" in js
    css = APP_CSS.read_text(encoding="utf-8")
    assert re.search(r"\.nav-progress\s*\{[^}]*position: fixed", css)
    assert re.search(r"@keyframes nav-progress-slide", css)


def test_no_hover_prefetch_ships():
    """The v1.5 hover/focus prefetch is RETIRED: prefetchSubtab is gone
    from app.js, and NO template ships a data-lazy attribute (the
    storm's trigger). The doc comments may cite the name — no rendered
    attribute does."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "function prefetchSubtab" not in js
    assert "addEventListener('mouseover', prefetchSubtab)" not in js
    assert "addEventListener('focusin', prefetchSubtab)" not in js
    for p in sorted(TPL.rglob("*.html")):
        src = p.read_text(encoding="utf-8")
        # strip Jinja comments {# … #} — the retirement notes live there
        body = re.sub(r"\{#.*?#\}", "", src, flags=re.S)
        assert " data-lazy=" not in body, f"{p.name} still ships data-lazy"


# ── 2. The pane-loading placeholder ──────────────────────────────────────────

def test_pane_loading_include_everywhere():
    """Every lazy pane wears the shared spinner placeholder; the bare
    italic 'Carregando…' div is gone from the pane divs (the dashboard
    sections + the identity card + the carteira slots wear it too)."""
    inc = (TPL / "partials" / "_pane_loading.html").read_text(encoding="utf-8")
    assert 'class="pane-loading"' in inc
    assert "pane-loading-elapsed" in inc
    assert "pane-spinner" in inc
    assert 'role="status"' in inc
    for rel in TAB_PARTIALS:
        src = (TPL / rel).read_text(encoding="utf-8")
        assert 'class="loading"' not in src, f"{rel} kept a bare placeholder"
        assert 'include "partials/_pane_loading.html"' in src, rel
    # the app.js half: the 1s ticker + the spin keyframes in css
    js = APP_JS.read_text(encoding="utf-8")
    assert "function paneTickerTick" in js
    assert "function initPaneTicker" in js
    assert "setInterval(paneTickerTick, 1000)" in js
    css = APP_CSS.read_text(encoding="utf-8")
    assert re.search(r"\.pane-spinner\s*\{[^}]*animation", css)
    assert re.search(r"@keyframes pane-spin", css)


def test_pane_loading_http_fragment(client):
    """The served fragment carries the placeholder markup (spinner +
    elapsed span) — the include renders through the fragment pipeline."""
    r = client.get("/api/webui/company/PETR4/tab/valuation")
    assert r.status_code == 200
    assert 'class="pane-loading"' in r.text
    assert 'pane-loading-elapsed' in r.text
    assert "data-lazy" not in r.text


# ── 3. The KPI grid alignment ─────────────────────────────────────────────────

def test_macro_kpi_grid_wears_ticker_columns():
    """.home-kpis .kpi-grid == the ticker grid's columns + gap (the
    user's 14-macro + 7-ticker full-length alignment); the mobile rule
    single-columns BOTH; the card grows with the wider cell."""
    css = APP_CSS.read_text(encoding="utf-8")
    grids = re.findall(r"\.home-kpis \.kpi-grid\s*\{[^}]*\}", css)
    assert any("minmax(300px, 1fr)" in g and "gap: var(--space-4)" in g
               for g in grids), "the aligned macro-grid rule missing"
    # the ticker grid wears the same columns (the alignment anchor)
    tk = re.search(r"\.home-tk-grid\s*\{[^}]*\}", css)
    assert tk and "minmax(300px, 1fr)" in tk.group(0)
    # the card body: vertical centering + the bigger value
    card = re.search(r"\.home-kpis \.kpi-card\s*\{[^}]*\}", css)
    assert card and "justify-content: center" in card.group(0)
    val = re.search(r"\.home-kpis \.kpi-value\s*\{[^}]*\}", css)
    assert val and "font-size: 24px" in val.group(0)
    # the phone rule single-columns all three home grids together
    mob = re.search(r"@media \(max-width: 520px\)\s*\{[^@]*", css)
    assert mob, "520px media block missing"
    assert ".home-kpis .kpi-grid" in mob.group(0)


# ── 4. The drag-and-drop reorder ─────────────────────────────────────────────

def test_manage_modal_drag_and_drop():
    """The ⠿ handle ships on every ordered row, the lists carry their
    data-hm-list key + per-row data-hm-key, and the delegated
    dragstart/dragover/drop/dragend pair commits through the same
    saveLayout() flow as the ▲▼ arrows."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "function dragHandle()" in js
    assert 'draggable="true"' in js
    assert 'data-hm-list="macro"' in js
    assert 'data-hm-list="kpis"' in js
    assert 'data-hm-list="cards"' in js
    assert "data-hm-key" in js
    # the delegated drag handlers + the commit (same-list only)
    for ev in ("dragstart", "dragover", "drop", "dragend"):
        assert f"addEventListener('{ev}'" in js
    assert "function hmDragCommit" in js
    assert "hmDragCommit()" in js
    assert "ul !== hmDrag.ul" in js          # cross-list drags never commit
    # the commit writes the arrays + the arrows' save flow
    assert "arr.length = 0" in js
    assert "msg(''); render(); saveLayout();" in js
    # the arrows stay (the touch/precision fallback)
    assert "data-hm-up" in js and "data-hm-down" in js
    css = APP_CSS.read_text(encoding="utf-8")
    assert re.search(r"\.hm-drag-handle\s*\{[^}]*cursor: grab", css)
    assert "li.hm-dragging" in css


# ── 5. The a11y tablists ─────────────────────────────────────────────────────

def test_main_tabs_tablist_roles(client):
    """The main tab bar is a real tablist server-side: role=tablist on
    the nav, role=tab + aria-selected on every link."""
    r = client.get("/webui/")
    assert r.status_code == 200
    assert '<nav class="main-tabs" role="tablist"' in r.text
    assert 'role="tab"' in r.text
    assert 'aria-selected="true"' in r.text
    assert 'aria-selected="false"' in r.text


def test_company_tabs_tablist_roles(client):
    """The company tab bar carries the same contract (role=tablist +
    role=tab + aria-selected on the 11 tabs — counted INSIDE the
    company nav: the base shell's main tabs wear the same roles)."""
    r = client.get("/webui/company/PETR4/valuation")
    assert r.status_code == 200
    m = re.search(r'<nav class="company-tabs" role="tablist".*?</nav>',
                  r.text, re.S)
    assert m, "the company tab bar must be a role=tablist nav"
    assert m.group(0).count('role="tab"') == 11
    assert 'aria-selected="true"' in m.group(0)


def test_tablist_keyboard_and_sync(client):
    """The JS half: the roving ←/→/Home/End listener, the subtab-nav
    boot pass, and the aria-selected sync riding every ACTIVE toggle
    (syncMainTabs, syncCompanyTabs, _syncSubActive, applyMercadoState)."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "function initTabLists" in js
    assert "'ArrowLeft'" in js and "'ArrowRight'" in js
    assert "'Home'" in js and "'End'" in js
    assert "function ariaTabbars" in js
    assert js.count("setAttribute('aria-selected'") >= 5
    # the boot calls ride initApp + every afterSettle
    assert "ariaTabbars();" in js


def test_static_version_bumped():
    """The ?v= cache-bust follows the asset round (102 → 103)."""
    base = (TPL / "base.html").read_text(encoding="utf-8")
    assert "app.css?v=103" in base
    assert "app.js?v=103" in base
    assert "?v=102" not in base
