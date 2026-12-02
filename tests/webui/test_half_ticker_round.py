"""tests/webui/test_half_ticker_round.py — the v2.0.7 round.

The user's review of v2.0.6, one section each (plus the roadmap items
the round shipped):

  1. THE PAINEL GRIDS, CORRECTLY — "I didn't say to make them match —
     extend it so 2 📈 KPIs macro would fit the same space as 1 📊 KPIs
     de tickers": the v2.0.6 1:1 match replaced by the SHARED column
     system (repeat(var(--home-cols), 1fr) on both grids, the ticker
     card spanning 2, the SAME gap; syncHomeGrids derives the count).
  2. THE STUCK-CARREGANDO WATCHDOG — "some pages even after fully
     loaded still displaying carregando, it disappears only after f5":
     a visible placeholder alive past PANE_STUCK_S is replaced by the
     pane-stuck error card with a Tentar novamente button (one
     delegated retry clears the pane's guards + re-boots).
  3. THE LAST NAV RACES — the client-side deep-nav switches abort the
     in-flight fragment flight BEFORE applying (navAbortFlight, the
     shared helper), and the honest #tab-content attrs
     (syncTabContentAttrs) keep deepNavApply's cur check from lying
     (the needless fragment re-fetches).
  4. THE DEAD BACK BUTTON — popstate to an unmounted page family now
     falls to navRestorePage (full fetch + #content swap + the same
     afterSettle boot), never a stranded URL.
  5. THE ROADMAP'S POLISH/EXPORT PAIR — ui.accent (the theme accent
     color), the a11y remaining half (canvas aria-labels + the search
     dropdown keyboard nav), the mobile table overflow + touch pan,
     and the export pair (the standalone HTML report + the .xlsx of
     the ratios table).

Run:  python -m pytest tests/webui/test_half_ticker_round.py -v
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

APP_JS = REPO / "webui" / "static" / "js" / "app.js"
APP_CSS = REPO / "webui" / "static" / "css" / "app.css"
_BASE = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")
_JS = APP_JS.read_text(encoding="utf-8")
_CSS = APP_CSS.read_text(encoding="utf-8")


# ── 1. The stuck-carregando watchdog ─────────────────────────────────────────

def test_pane_watchdog_and_retry():
    """The 180s watchdog + the Tentar novamente retry (the round's
    headline fix): a hung pane fetch can no longer spin forever."""
    assert "PANE_STUCK_S = 180" in _JS, "the watchdog threshold missing"
    assert "function paneStuckCard" in _JS
    assert "data-pane-retry" in _JS, "the retry button's hook missing"
    # the watchdog replaces the PANE with the error card, then the
    # retry clears the loader guards and re-boots the family loaders
    assert "Tentar novamente" in _JS
    assert "bootCompanyTabs();" in _JS and "bootPageTabs();" in _JS
    # hidden panes don't count (their clock resets on hide)
    assert "removeAttribute('data-t0')" in _JS
    # the error card's CSS
    assert ".pane-stuck {" in _CSS
    assert ".pane-retry {" in _CSS


def test_watchdog_only_visible_panes():
    """The tick skips hidden placeholders (offsetParent null) — the
    not-yet-visited panes must never be declared stuck."""
    assert "offsetParent === null" in _JS


# ── 2. The last nav races ────────────────────────────────────────────────────

def test_nav_abort_flight_shared():
    """ONE abort helper every navigation surface shares: the
    beforeRequest lock AND deepNavApply (the client-side switches
    must kill an in-flight fragment before applying — the residual
    tab-switch race)."""
    assert "function navAbortFlight" in _JS
    assert "var _navFlightXhr = null;" in _JS
    # deepNavApply aborts before ANY apply
    deep = re.search(r"function deepNavApply\(path, push\)\s*\{", _JS)
    assert deep, "deepNavApply missing"
    body = _JS[deep.end():_JS.find("// ═══ [v2.0.7] THE DEAD-BACK FALLBACK")]
    assert "navAbortFlight();" in body
    # the lock reuses the same helper (no shadowed local)
    lock = re.search(
        r"htmx:beforeRequest[\s\S]*?if \(_navFlightXhr && _navFlightXhr !== d\.xhr\) navAbortFlight\(\);",
        _JS)
    assert lock, "the beforeRequest lock must call navAbortFlight()"


def test_honest_tab_content_attrs():
    """syncTabContentAttrs + the root→tab map keep data-active-tab /
    data-subtab honest after every fragment swap (the needless
    re-fetch class) + on every client-side switch."""
    assert "function syncTabContentAttrs" in _JS
    assert "_TAB_ROOT_TO_ID" in _JS
    assert "'tab-visao-geral': 'visao_geral'" in _JS
    assert "'tab-ipe': 'ipe'" in _JS
    # the settle runs it before initCompanyPage reads the attrs
    assert _JS.find("syncTabContentAttrs();") < _JS.find("initCompanyPage();")
    # the client-side switch syncs too
    assert re.search(r"applyCompanySub[^}]*syncTabContentAttrs\(\);", _JS)


def test_dead_back_fallback():
    """navRestorePage: the popstate deep-apply failure falls to a full
    fetch + #content swap + the synthetic afterSettle boot (never a
    stranded URL); the tools stop wiping the history state."""
    assert "function navRestorePage" in _JS
    assert "DOMParser" in _JS
    assert "htmx:afterSettle" in _JS
    assert "location.replace(path)" in _JS
    # the popstate handler wires the fallback
    assert "navRestorePage(location.pathname)" in _JS
    # the tools' three sync helpers keep the current history state
    assert "history.replaceState(history.state, '', url.pathname" in _JS
    assert "history.replaceState('', '', url.pathname" not in _JS


# ── 3. The roadmap's accent color ────────────────────────────────────────────

def test_accent_setting_schema_and_cookie():
    """ui.accent rides the ui.theme cookie contract: the SCHEMA select,
    the GET seed + the PUT Set-Cookie, the pages.py read + the
    base.html attr, the app.css per-theme palettes."""
    from webui.services.settings import SCHEMA, _SCHEMA_BY_KEY
    spec = _SCHEMA_BY_KEY.get("ui.accent")
    assert spec, "ui.accent missing from the settings schema"
    assert spec["type"] == "select"
    assert [o["value"] for o in spec["options"]] == [
        "teal", "blue", "violet", "orange"]
    routes = (REPO / "webui" / "routes" / "system.py").read_text(encoding="utf-8")
    assert 'request.cookies.get("webui_accent", "teal")' in routes
    assert 'set_cookie("webui_accent"' in routes
    pages = (REPO / "webui" / "routes" / "pages.py").read_text(encoding="utf-8")
    assert 'request.cookies.get("webui_accent", "teal")' in pages
    assert 'data-accent="{{ accent or \'teal\' }}"' in _BASE


def test_accent_css_palettes():
    """The per-theme accent overrides: --brand/--accent/--brand-dim for
    blue/violet/orange × light/dark (teal = the base themes, no
    override needed)."""
    for theme in ("light", "dark"):
        for accent in ("blue", "violet", "orange"):
            rule = f'[data-theme="{theme}"][data-accent="{accent}"]'
            block = re.search(re.escape(rule) + r"\s*\{[^}]*\}", _CSS)
            assert block, f"{rule} block missing from app.css"
            for var in ("--brand:", "--accent:", "--brand-dim:"):
                assert var in block.group(0)


# ── 4. The roadmap's a11y remaining half ─────────────────────────────────────

def test_chart_canvas_aria():
    """Every canvas gets role=img + an aria-label from its section's
    own title (ONE MutationObserver, the .chart-section lookup first)."""
    assert "function chartA11yTag" in _JS
    assert "function initChartA11y" in _JS
    assert "MutationObserver" in _JS
    assert "closest('.chart-section')" in _JS


def test_search_dropdown_keyboard():
    """↓/↑ walk the results (from the input AND the focused rows),
    Enter follows, Esc closes; the walk wraps through the input."""
    assert "function initSearchKeyboard" in _JS
    assert "ArrowDown" in _JS and "ArrowUp" in _JS
    assert "#search-results" in _JS
    # the walk runs from the focused rows too (the target check)
    assert "e.target.closest" in _JS.split("function initSearchKeyboard")[1][:800]


# ── 5. The roadmap's mobile + export items ───────────────────────────────────

def test_mobile_table_overflow_and_touch_pan():
    """Wide tables scroll within their card (.reg-table overflow-x);
    the candlestick pan drops the shift modifier (touch can pan)."""
    reg = re.search(r"\.reg-table\s*\{[^}]*\}", _CSS)
    assert reg and "overflow-x: auto" in reg.group(0)
    assert "modifierKey: 'shift'" not in _JS, \
        "the shift-pan modifier must be gone (touch has no modifiers)"
    assert re.search(r"pan:\s*\{\s*enabled:\s*true,\s*mode:\s*'x'\s*\}", _JS)


def test_export_pair_endpoints_and_template():
    """The roadmap's export pair: the standalone HTML report route +
    template, and the .xlsx route (openpyxl, Grupo/Métrica/Valor/
    Faixa); the buttons that call them."""
    api = (REPO / "webui" / "routes" / "api.py").read_text(encoding="utf-8")
    assert '@router.get("/company/{ticker}/report")' in api
    assert '@router.get("/company/{ticker}/export")' in api
    assert "Content-Disposition" in api
    assert "openpyxl" in api
    template = (REPO / "webui" / "templates" / "reports"
                / "company_report.html")
    assert template.exists(), "the standalone report template missing"
    tpl = template.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in tpl
    assert "{% for g in groups %}" in tpl
    # the buttons: the ⬇ on every company tab bar + the .xlsx on the
    # all-metrics pane
    company = (REPO / "webui" / "templates" / "pages"
               / "company.html").read_text(encoding="utf-8")
    assert 'href="/api/webui/company/{{ ticker }}/report"' in company
    assert "Exportar .xlsx" in _JS
    assert "/export" in _JS
