"""tests/webui/test_static_assets.py — the static-asset area (app.js /
app.css / the templates / the docs — every test that pins the shipped
frontend files by reading them).

Three rounds of pins, one section each:

  1. THE v1.28.3 LAYOUT PINS — the ticker KPI card reads in THREE
     HORIZONTAL BANDS (the user's mockup), the standardized ranking row
     keeps its BALANCED grid, and the extra tooltip reads EXACTLY
     "label — value" (no company name).
  2. THE v1.28.4 JS/CSS GLUE — the cross-tool navigation
     (toolOpenScreener / toolOpenBacktest / toolCompare), the Posição
     column + 📋 copiar resumo, the range-filter bar, Cancelar on the
     Comparação and BOTH Backtest loads, the medians' progressive fill,
     the ?v= cache-bust bump — plus the ROADMAP pruned to future work
     only and the CHANGELOG condensed.
  3. THE v1.28.6 PILL SURFACE — the pill-column alignment logic + the
     ticker pill builder (tkPillHtml / safeColor), the .v-pill shape
     class and the templates rendering the ISIN/ticker pills.

Run:  python -m pytest tests/webui/test_static_assets.py -v
"""
from __future__ import annotations

import re
from pathlib import Path

from tests.webui.conftest import REPO  # noqa: F401


# ── 1. The v1.28.3 layout pins (the user's explicit asks) ────────────────────

def test_ticker_card_reads_in_three_bands():
    """The card reads in THREE HORIZONTAL BANDS (top → bottom), per the
    user's mockup: .home-tk-stack is a vertical flex column; the head
    is a space-between row (identity left, quote right); the chart
    spans the FULL width with the value's dashed reference line
    (.home-tk-spark-ref) and the position bar under it; the stats rows
    are label-left/value-right (space-between). The old side-by-side
    thirds and the price TAG on the chart are gone — "the chart has a
    line in the value instead of displaying the value over the
    chart"."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")

    m = re.search(r"\.home-tk-stack\s*\{[^}]*\}", css)
    assert m, ".home-tk-stack rule missing"
    assert "flex-direction: column" in m.group(0)

    head = re.search(r"\.home-tk-head\s*\{[^}]*\}", css)
    assert head, ".home-tk-head rule missing"
    assert "justify-content: space-between" in head.group(0)

    meta_row = re.search(r"\.home-tk-meta-row\s*\{[^}]*\}", css)
    assert meta_row, ".home-tk-meta-row rule missing"
    assert "justify-content: space-between" in meta_row.group(0)

    # the value's dashed reference line + the position bar stay
    assert re.search(r"\.home-tk-spark-ref\s*\{[^}]*\}", css)
    assert "stroke-dasharray" in re.search(
        r"\.home-tk-spark-ref\s*\{[^}]*\}", css).group(0)
    assert re.search(r"\.home-tk-bar\s*\{", css)

    # the side-by-side thirds and the price tag on the chart are GONE
    assert ".home-tk-3col" not in css
    assert ".home-tk-tag" not in css
    assert ".home-tk-col" not in css

    # the renderer builds the same bands, and NO price text rides the
    # chart (the line marks the value)
    js = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    assert "home-tk-stack" in js
    assert "home-tk-head" in js
    assert "home-tk-chart" in js
    assert "home-tk-spark-ref" in js
    assert "home-tk-tag" not in js


def test_ranking_row_grid_keeps_its_balance():
    """The standardized row's grid stays BALANCED — the earlier widened
    info slot (50px·1fr·92px·58px + 12px padding) read as an awkward
    gap between the info and the price column, so the proportions are
    the balanced 56px·1fr·84px·64px with the 16px row padding back."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    m = re.search(r"\.ticker-row\s*\{[^}]*\}", css)
    assert m, ".ticker-row rule missing"
    block = m.group(0)
    assert "grid-template-columns: 56px minmax(0, 1fr) 84px 64px" in block
    assert "padding: 7px var(--space-4)" in block
    assert "92px" not in block and "50px" not in block


def test_ranking_tooltip_carries_the_value():
    """"the tooltip should be Volume - Value" — EXACTLY label — value,
    no company name ("i didnt say Volume - value - Company"). Pinned
    against the renderer's source, the same way the layout pins read
    the stylesheet."""
    js = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    m = re.search(
        r"var infoTip = item\.extra\s*\n?\s*\?\s*\(valEsc\(item\.extra\.label"
        r" \|\| ''\) \+ ' — ' \+ valEsc\(item\.extra\.text \|\| ''\)\)\s*\n?\s*"
        r": valEsc\(item\.name\)", js)
    assert m, "the extra tooltip must read exactly: label — value"
    # and the name must NOT ride the extra's tooltip
    tip_block = m.group(0)
    assert "item.name" not in tip_block.replace(": valEsc(item.name)", "")


# ── 2. The v1.28.4 JS/CSS glue ───────────────────────────────────────────────

_JS = (REPO / "webui" / "static" / "js" / "app.js").read_text(encoding="utf-8")
_CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
_BASE = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")


def test_js_cross_tool_navigation():
    assert "window.toolOpenScreener" in _JS
    assert "window.toolOpenBacktest" in _JS
    assert "window.toolCompare" in _JS
    # the three destinations validate the B3 shape before switching
    assert "_toolTk" in _JS
    # the comparison column cards + the screener head carry the links
    assert "cmp-tool-link" in _JS
    assert "simular no Backtest" in _JS
    assert "scr-head-tools" in _JS


def test_js_posicao_column_and_copy_summary():
    # the verdict table's new column
    assert ">Posição</th>" in _JS
    assert "scr-pos" in _JS and "scr-pos-top" in _JS
    assert "pos_fmt" in _JS
    # 📋 copiar resumo — the markdown clipboard
    assert "scrCopySummary" in _JS
    assert "copiar resumo" in _JS
    assert "navigator.clipboard" in _JS
    # the markdown table carries the position column too
    assert "| Métrica | Meu Valor | Mediana do Setor | Posição |" in _JS


def test_js_range_filters():
    assert "SCR_FILTER_KEYS" in _JS
    assert "scrFilterInput" in _JS and "scrClearFilters" in _JS
    assert "scr-filterbar" in _JS and "scr-filter-input" in _JS
    # DY reads a fraction (×100), market cap reads R$ (÷1e9)
    assert "['dy_raw', 100, 'dyMin', 'dyMax']" in _JS
    assert "['mktcap_raw', 1 / 1e9, 'mcMin', 'mcMax']" in _JS
    # the subject stays visible when the filters exclude it
    assert "subjectOutside" in _JS


def test_js_cancelar_everywhere():
    assert "window.cmpCancel" in _JS          # Comparação
    assert "window.btToolCancel" in _JS       # Backtest meta
    assert "window.btCancelRun" in _JS        # Backtest run
    assert "cmpMedStop" in _JS                # the medians fetch dies too
    # every loader's cancel path aborts its fetch
    assert _JS.count(".abort()") >= 10


def test_js_mediana_do_setor_progressive_fill():
    assert "cmpLoadMedians" in _JS
    assert 'data-cmp-med' in _JS
    assert "cmp-med-cell" in _JS and "cmp-med-pending" in _JS
    assert "/api/webui/tools/comparison/medians" in _JS
    assert "cmp-med-sector" in _JS


def test_css_and_asset_versions():
    for cls in (".cmp-tool-link", ".cmp-med-cell", ".cmp-med-pending",
                ".scr-pos-top", ".scr-filterbar", ".scr-filter-input",
                ".scr-head-tools", ".scr-copy-btn"):
        assert cls in _CSS, f"{cls} missing from app.css"
    # the cache-busting bump ([v2.0.6] moved to v=103 — the navigation
    # round's assets: the nav lock + the drag-and-drop + the pane
    # spinners; v99→102 were the earlier bumps this pin failed to
    # follow twice)
    assert "app.js?v=106" in _BASE
    assert "app.css?v=106" in _BASE
    assert "v1.28.4" in _BASE


# ── the v1.28.4 docs maintenance ─────────────────────────────────────────────

_ROADMAP = (REPO / "docs" / "webui" / "ROADMAP.md").read_text(encoding="utf-8")
_CHANGELOG = (REPO / "docs" / "webui" / "CHANGELOG.md").read_text(encoding="utf-8")


def test_roadmap_honest_state():
    # no shipped strikethroughs (the v1.28.4 pruned style); the v2.0.7
    # round marks its shipped items with the one-line "[x] … SHIPPED in
    # v2.0.7" pattern (checked boxes stay one line — essays still live
    # in the CHANGELOG).
    assert "~~" not in _ROADMAP
    # the shipped v2.0.7 items
    for item in ("Theme accent color", "Download report", "Export to Excel"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
    # the still-open items survive
    for item in ("Agent chat tab", "Deferred / Out of Scope",
                 "i18n honesty pass"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"


def test_changelog_condensed():
    # the "In Progress / Next Up" section is gone (the ROADMAP owns it)
    assert "In Progress" not in _CHANGELOG
    # the v1.28.4 row exists and carries the round's headlines
    assert "v1.28.4" in _CHANGELOG
    for marker in ("Posição", "Mediana do Setor", "copiar resumo",
                   "range filters", "Cancelar"):
        assert marker in _CHANGELOG, f"{marker} missing from the v1.28.4 row"


# ── 3. The v1.28.6 pill surface ──────────────────────────────────────────────

def test_js_pill_alignment_and_pill_builder():
    """The renderer skips th-num on pill columns (cargo/tipo/ativo
    headers left-align with their pills) and the ticker pill builder
    exists with the safeColor + 8%-alpha background contract."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "var pillCols = {};" in src
    assert "ci > 0 && !pillCols[ci] ? 'th-num' : ''" in src
    assert "function tkPillHtml(ticker, cls)" in src
    assert "class=\"v-pill" in src
    # the Painel add-ticker regex accepts stem digits (B3SA3, A1MD34)
    assert re.search(r"_HM_TICKER_RE = /\^\[A-Z\]\[A-Z0-9\]\{3,5\}", src)
    # the pill wears the surfaces: rankings, cards, carteira, screener
    assert "tkPillHtml(item.ticker)" in src          # ticker-row
    assert "tkPillHtml(tc.ticker)" in src            # ticker KPI cards
    assert "tkPillHtml(r.ticker)" in src             # carteira positions
    assert "tkPillHtml(t.ticker)" in src             # ledger + observados


def test_css_vpill_shape_exists():
    """The .v-pill shape-only class (the .ins-pill twin) + the
    identity-card size variant exist in app.css; the cache-bust bump
    (?v=103 — [v2.0.6] bumped it) shipped the round."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".v-pill {" in css
    assert ".v-pill-lg" in css
    base = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")
    assert "app.js?v=106" in base and "app.css?v=106" in base
    assert "v1.28.6" in base


def test_templates_render_pills():
    """The Identificação table ships the ISIN pill; the identity card
    ships the ticker pill; the Insiders nav gains Por Ativo."""
    visao = (REPO / "webui" / "templates" / "partials" / "tab_visao_geral.html").read_text(encoding="utf-8")
    assert "header.isin_color" in visao and "v-pill" in visao
    identity = (REPO / "webui" / "templates" / "partials" / "identity_card.html").read_text(encoding="utf-8")
    assert "header.ticker_color" in identity and "v-pill-lg" in identity
    ins = (REPO / "webui" / "templates" / "partials" / "tab_insiders.html").read_text(encoding="utf-8")
    assert "by_ativo" in ins and "Por Ativo" in ins
    # [v2.0.6] the data-lazy lazy-load hook is RETIRED (the hover-prefetch
    # storm); the pane ids + the pane-loading include carry the contract
    assert 'id="tab-ins-by_ativo"' in ins
    assert "_pane_loading.html" in ins


# ── 4. The v1.28.12 import-preview XSS guard (esc AT THE SINK) ──────────────

def test_import_cell_escapes_the_value_at_the_sink():
    """[v1.28.12] The external review's proven injection, pinned shut:
    importCell() must escape BOTH the label and the value — the value
    fields (broker, client name, account code) come from a third-party
    PDF, so no caller may pass pre-built HTML and no version of the
    function may interpolate the value raw."""
    js = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    m = re.search(r"function importCell\((.*?)\}\n", js, re.S)
    assert m, "importCell() not found in app.js"
    body = m.group(0)
    # the value goes through esc() — the one esc() that counts
    assert "esc(valueText == null || valueText === '' ? '—' : valueText)" \
        in body
    # ...and there is no raw interpolation left (the pre-v1.28.12 body
    # interpolated (valueHtml || '—') straight into the <b>)
    assert "valueHtml" not in body
    # the callers pass plain text — no pre-escaping, no HTML building
    # (double-escaping is its own bug: esc(esc(x)) renders &amp;lt;)
    # region-slice the Destino call: the multi-line ternary defeats a
    # [^)] regex, so take the source window from the call to the grid's
    # closing '</div>' and pin the WHOLE window esc-free
    i = js.index("importCell('Destino',")
    window = js[i:js.index("'</div>'", i)]
    assert "esc(" not in window, (
        "the Destino importCell call pre-escapes its value — pass plain "
        "text; importCell's own esc() is the one esc() that counts")


def test_theme_ids_validate_against_the_registry():
    """[v1.28.12] theme.py resolves the cookie-controlled theme id into
    a filesystem path AND interpolates it into a CSS selector — the
    registry whitelist (the *.json stems in webui/themes/) is the one
    gate: an unknown/traversal id renders NO CSS, never a path read or
    a selector injection."""
    import webui.theme as theme
    # a real theme renders its CSS variables
    css = theme.render_theme_css(theme.available_themes()[0]["id"])
    assert css.startswith(':root[data-theme=')
    # traversal / injection ids render nothing — no path read, no CSS
    for bad in ("../evil", "x\"] {}", "..", "nope", "dark.json",
                "dark/../../etc/passwd"):
        assert theme.render_theme_css(bad) == ""
        assert theme._load(bad) == {}
    # and every available theme id is a bare stem (no separators)
    for t in theme.available_themes():
        assert t["id"] == Path(t["id"]).name
