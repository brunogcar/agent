"""tests/webui/test_static_assets.py — the shipped-frontend area
(app.js / app.css / the templates — every test that pins the frontend
files by reading them): the layout pins, the JS/CSS glue + the
per-round client contracts, the navigation lock + the pane watchdog
+ the dead-back fallback, the a11y pass (canvas aria, search
keyboard), the mobile overflow + touch pan, and the export pair.

[v2.1.12.1 manifest] absorbed: test_static_assets.py (the file this
area keeps) + test_nav_polish.py + the frontend tests of
test_half_ticker_round.py (the round file is gone).

Run:  python -m pytest tests/webui/test_static_assets.py -v"""

from __future__ import annotations

from pathlib import Path
import re

from tests.webui.conftest import REPO

APP_JS = REPO / "webui" / "static" / "js" / "app.js"
APP_CSS = REPO / "webui" / "static" / "css" / "app.css"
TPL = REPO / "webui" / "templates"
_JS = APP_JS.read_text(encoding="utf-8")
_CSS = APP_CSS.read_text(encoding="utf-8")
_BASE = (TPL / "base.html").read_text(encoding="utf-8")
TAB_PARTIALS = [
    "partials/tab_preco.html", "partials/tab_financials.html",
    "partials/tab_valuation.html", "partials/tab_historical.html",
    "partials/tab_proventos.html", "partials/tab_options.html",
    "partials/tab_shareholders.html", "partials/tab_insiders.html",
    "partials/tab_governance.html", "pages/macro.html",
    "pages/mercado.html",
]


# ══════════════════════════════════════════════════════════════════════════
# FROM test_static_assets.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_static_assets.py — the static-asset area (app.js /
# app.css / the templates / the docs — every test that pins the shipped
# frontend files by reading them).
#
# Three rounds of pins, one section each:
#
# 1. THE v1.28.3 LAYOUT PINS — the ticker KPI card reads in THREE
# HORIZONTAL BANDS (the user's mockup), the standardized ranking row
# keeps its BALANCED grid, and the extra tooltip reads EXACTLY
# "label — value" (no company name).
# 2. THE v1.28.4 JS/CSS GLUE — the cross-tool navigation
# (toolOpenScreener / toolOpenBacktest / toolCompare), the Posição
# column + 📋 copiar resumo, the range-filter bar, Cancelar on the
# Comparação and BOTH Backtest loads, the medians' progressive fill,
# the ?v= cache-bust bump — plus the ROADMAP pruned to future work
# only and the CHANGELOG condensed.
# 3. THE v1.28.6 PILL SURFACE — the pill-column alignment logic + the
# ticker pill builder (tkPillHtml / safeColor), the .v-pill shape
# class and the templates rendering the ISIN/ticker pills.
#
# Run:  python -m pytest tests/webui/test_static_assets.py -v
# ══════════════════════════════════════════════════════════════════════════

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
    the balanced 74px·1fr·84px·64px (the v2.1.15.3 widened ticker slot:
    the live dot rides in front of the pill) with the row padding back."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    m = re.search(r"\.ticker-row\s*\{[^}]*\}", css)
    assert m, ".ticker-row rule missing"
    block = m.group(0)
    assert "grid-template-columns: 74px minmax(0, 1fr) 84px 64px" in block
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
    # follow twice). [v2.2.0.9] v=155→156 — the RACE-FENCES +
    # GRID-SMOOTHNESS + TICKER round.
    assert "app.js?v=156" in _BASE
    # [v2.2.0.9] css rides v=159 — the CSS-only mid-round bumps
    # (v157 rail guard, v158 sticky twin, v159 ID-selector rewrite)
    assert "app.css?v=159" in _BASE
    assert "v1.28.4" in _BASE


# ── the v1.28.4 docs maintenance ─────────────────────────────────────────────

_ROADMAP = (REPO / "docs" / "webui" / "ROADMAP.md").read_text(encoding="utf-8")
_CHANGELOG = (REPO / "docs" / "webui" / "CHANGELOG.md").read_text(encoding="utf-8")


def test_roadmap_honest_state():
    # [v2.0.18] the prune round (the user's ask: "prune ROADMAP.md of
    # what was already implemented and organize better the items TODO,
    # no need to say from suggestions from x"): SHIPPED items are GONE
    # (they live in the CHANGELOG), the open work stays, the grid-painel
    # plan owns its own section.
    assert "~~" not in _ROADMAP
    # the SHIPPED items left with the prune — no "[x]" boxes either
    assert "[x]" not in _ROADMAP
    for gone in ("Theme accent color", "Download report",
                 "Export to Excel", "SHIPPED in"):
        assert gone not in _ROADMAP, f"{gone} should live in the CHANGELOG"
    # the still-open items survive — [v2.2.0] the file mirrors the
    # user's own post-v2.1.15.9 edit: the three data/design-gated
    # items + the three registered income/performance follow-ups are
    # the open work (the DARF confirm, the fees UI, the user-level
    # Caixa, the company live quote, the juros/BDR/juros-heat reads
    # and the recurrence atomicity test SHIPPED at v2.2.0 — CHANGELOG).
    for item in ("Deferred / Out of Scope",
                 "Auditor changes and related-party",
                 "% of capital by investor type",
                 "The Diário walk",
                 "DRIP"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
    # [v2.2.0.2] the seven registered items SHIPPED this round
    for gone in ("Thesis notes per position",
                 "B3 index exposure",
                 "Composição da renda recebida por tipo",
                 "No ritmo de",
                 "Market alerts: stale-value marking",
                 "The user-level Caixa projection lane count",
                 "dividends year×month heatmap"):
        assert gone not in _ROADMAP, f"{gone} shipped at v2.2.0.2 — CHANGELOG"
    # [v2.2.0.1] the passive-income goal SHIPPED (v2.1.10: settings key
    # + the 🪙 Proventos progress bar — live since then); the restored
    # roadmap is open work only, so it correctly leaves.
    assert "Passive-income goal" not in _ROADMAP, \
        "shipped at v2.1.10 — belongs in the CHANGELOG, not here"
    # [v2.2.0.1] the RESTORE: the v2.2.0 cut dropped the user's
    # curated backlog (210 → 79 lines); the full set is back — the
    # receipts the .6 categories note named.
    for item in ("Digest: event-ID tracking",
                 "Dividend payback",
                 "True 21-market-session baseline",
                 "DPA-cut flag",
                 "IRPF export",
                 "Cash ledger audit-trail UI",
                 "Cash-balance sparkline",
                 "Radar de resultados",
                 "Color-scheme expansion",
                 "i18n honesty pass",
                 "The 🎯 Meta feature, retried",
                 "Rank evolution: relative-move measure",
                 "Fluxo: per-investor coverage disclosure",
                 "Câmbio family",
                 "the mobile tabbed view",
                 "unit-composition residual",
                 "Multiple themes",
                 "Keyboard shortcuts",
                 "Agent chat tab",
                 "Task history"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
    # the v2.2.0-shipped items live in the CHANGELOG now, not here
    for gone in ("Brokerage-fee drag analyzer",
                 "DARF \"mark as paid\" two-step",
                 "Recurrence preview: the underfunded-buy",
                 "Juros/Inflação heatmap: None vs 0.00",
                 "BDR vs native agenda: period badges",
                 "The user-level Caixa view (the multi-account",
                 "The company page's live price",
                 "Recurrence sweep atomicity audit"):
        assert gone not in _ROADMAP, f"{gone} should live in the CHANGELOG"
    assert "roadmap candidates" not in _ROADMAP.lower()


def test_changelog_condensed():
    # the "In Progress / Next Up" section is gone (the ROADMAP owns it)
    assert "In Progress" not in _CHANGELOG
    # the v1.28.4 row exists and carries the round's headline
    assert "v1.28.4" in _CHANGELOG
    assert "Posição" in _CHANGELOG
    # [v2.0.18] THE CONDENSED CONTRACT (the user's ask: "CHANGELOG.md got
    # too big again with detailed descriptions since | **v1.28.3** taking
    # multiple lines to describe what changed, simplify and shorten to
    # what is important"): every row since v1.28.3 stays ONE SHORT line —
    # the per-version essays live in the commits.
    def _ver(row):
        import re as _re
        m = _re.match(r"\| \*\*(v[\d.]+)\*\*", row)
        return tuple(int(x) for x in m.group(1)[1:].split(".")) if m else (9,)
    long_rows = [ln.split("|")[1].strip() for ln in _CHANGELOG.splitlines()
                 if ln.startswith("| **v")
                 and _ver(ln) >= (1, 28, 3) and len(ln) > 500]
    assert not long_rows, f"rows over 500 chars (essays, not an index): {long_rows}"


# ── 3. The v1.28.6 pill surface ──────────────────────────────────────────────

def test_js_pill_alignment_and_pill_builder():
    """The renderer skips th-num on pill columns (cargo/tipo/ativo
    headers left-align with their pills) and the ticker pill builder
    exists with the safeColor + 8%-alpha background contract."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "var pillCols = {};" in src
    assert "ci > 0 && !pillCols[ci] && !ctrCols[ci]" in src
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
    (?v=113 — [v2.0.13] bumped it: the TR ladder chip + the sign-based
    p.p. chips, the planilha integrity rules + the corrected-file
    dedup + the preview scroll cap, the picker abort race fix, the
    Alocação chart-lifecycle + short-only note + mixed-leg "—" + the
    Outros tooltip, the cash-only Evolução, the Δ-column fix) shipped
    the round."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".v-pill {" in css
    assert ".v-pill-lg" in css
    base = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")
    # [v2.2.0.9] the pins ride the CURRENT bumps (js v=156; css v=159 —
    # the CSS-only mid-round bumps v157–v159)
    assert "app.js?v=156" in base and "app.css?v=159" in base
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


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the JS-side review fixes move here (the
# settings-save selector + the views map from the v2.0.10 round) + this
# round's client guards: the three flight tokens (openai 1.7), the valChartRange
# ``end`` leak (mistral B2), the settings in-flight edit preservation (openai
# 1.8), the price autofetch stale guards (openai 1.4), the force-sync confirm
# and the recurrence EDIT modal wiring.
# ═════════════════════════════════════════════════════════════════════════════


def test_settings_wire_selector_matches_controls_only():
    """[v2.0.10] The settings save bug: wire() attached input/change
    listeners to EVERY [data-key] element — the setting-ROW divs carry
    data-key too, so every edit ran onEdit twice (the control's value,
    then the row DIV's undefined as the event bubbled) — the LAST write
    won, JSON.stringify dropped the undefined key and the PUT shipped
    {}. The selector now matches ONLY form controls."""
    src = APP_JS.read_text(encoding="utf-8")
    assert ("root.querySelectorAll('input[data-key], select[data-key], "
            "textarea[data-key]')") in src
    # the old selector must be gone from the wire() block
    assert "root.querySelectorAll('[data-key]')" not in src


def test_carteira_views_map_includes_caixa_and_agenda():
    """[v2.0.10] The user's "Carteira and Agenda dont display anything":
    the v2.0.9 views map never listed cart-caixa/cart-agenda, so the
    click handler left them hidden (openai's 1.1)."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "caixa: 'cart-caixa', agenda: 'cart-agenda'" in src


def test_lazy_loaders_carry_flight_tokens():
    """[v2.0.11] openai 1.7: loadTxs/loadProventos/loadNotas gain the
    generation + captured-context checks the Caixa/Agenda/Perf loaders
    already had — a stale response can no longer overwrite the current
    pane."""
    src = APP_JS.read_text(encoding="utf-8")
    # the three tokens exist
    for gen in ("st.txsGen", "st.provGen", "st.notasGen"):
        assert gen in src, gen
    # each loader re-checks its generation before touching state/DOM
    assert "if (gen !== st.txsGen || scopeStr() !== wantScope) return;" in src
    assert "if (gen !== st.provGen || scopeStr() !== wantScope) return;" in src
    assert "if (gen !== st.notasGen || st.level.id !== wantAcc) return;" in src


def test_valchart_range_declares_end():
    """[v2.0.11] mistral B2: the descending branch assigned ``end``
    without declaring it — the implicit global leaked into the next
    ascending chart's slice (up to an empty chart).
    [v2.2.0.4] the whole computation lives in _valRangeSlice now (the
    click handler and the mount-time default both call it): the leak
    class is dead by CONSTRUCTION — start/end are locals of the
    helper, and the handler reads them off the returned {start, end}."""
    src = APP_JS.read_text(encoding="utf-8")
    i = src.index("function _valRangeSlice(full, range) {")
    j = src.index("return { start: start, end: end };")
    block = src[i:j + 40]   # the whole helper, through its return
    assert "var start = 0, end = n, matched = false;" in block
    # the handler applies the helper's answer (never a bare global)
    j = src.index("window.valChartRange = function(btn) {")
    handler = src[j:j + 900]
    assert "var se = _valRangeSlice(full, range);" in handler
    assert "var start = se ? se.start : 0;" in handler


def test_settings_save_preserves_inflight_edits():
    """[v2.0.11] openai 1.8: a control edited WHILE a save is in flight
    keeps its dirty flag — the success path clears only the keys that
    still hold the SUBMITTED value."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "if (state.values[k] !== patch[k]) newer[k] = state.values[k];" in src
    assert "if (state.values[k] === patch[k]) delete state.dirty[k];" in src
    assert "Object.assign({}, res.j.values, newer)" in src


def test_price_autofetch_guards_stale_responses():
    """[v2.0.11] openai 1.4: the autofetch sequence invalidates on every
    call (even the early returns), the response re-checks the captured
    (ticker, date), and the auto-fill only writes over an EMPTY field."""
    src = APP_JS.read_text(encoding="utf-8")
    # the seq bumps BEFORE the early returns
    assert "var seq = ++_priceFetchSeq;         // invalidate the in-flight one" in src
    # the response re-checks the captured context
    assert "if (tkNow !== tk || isoNow !== iso) return;" in src
    # the auto-fill only over an empty field
    assert "if (!String(priceEl.value || '').replace(/\\D/g, '')) {\n" \
           "            setMoney(priceEl, res.j.price);" in src
    # switching to corp invalidates too
    assert "_priceFetchSeq++;" in src


def test_force_sync_asks_before_the_full_redownload():
    """[v2.0.11] mistral #4: the FORCE twin confirms before re-syncing
    every source (the normal "Sincronizar tudo" stays unasked)."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "if (forcedAll && !window.confirm(" in src
    assert "Forçar sincronização: baixar TODAS as fontes agora" in src


def test_recurrence_edit_button_and_modal_wiring():
    """[v2.0.11] mistral O2: the ✏️ button opens the SAME modal
    pre-filled (editRecurrence) and the save branches PUT /recurrences
    when editing — the hint's "edite na aba 📅 Agenda" is honest."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "function editRecurrence(id) {" in src
    assert "'/recurrences/' + encodeURIComponent(st.editRec.id)" in src
    assert "data-re=\"" in src
    # the Último column + the stalled state ride the Agendamentos table
    assert "r.last_done_br" in src
    assert "r.stalled" in src
    assert "Aguardando o preço de" in src


def test_proventos_periodo_header_aligns():
    """[v2.0.11] the user's report: the Por ativo table's Período header
    was left-aligned over right-aligned (last-child) data — the th-num
    rides the header now."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "'<th class=\"th-num\">Período</th></tr></thead><tbody>'" in src


def test_agenda_tipo_badges_ride_the_palette():
    """[v2.0.11] the user's ask: the Agenda's ticker + Tipo columns wear
    the schemes — tkPillHtml on the ticker, the provTypeBadge pastel on
    the Tipo (the palette rides the payload)."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "function provTypeBadge(j, typeKey, typeLabel)" in src
    assert "provTypeBadge(j, r.type_key, r.type)" in src
    assert "tkPillHtml(r.ticker)" in src


def test_perf_chart_total_line_is_a_bright_blue():
    """[v2.0.11] the total line was a bright blue + the benchmark
    labels said "(aportes aplicados)". [v2.1.3] The user's ask retired
    BOTH: "no need to have both ações e patrimonio, we can remove
    ações, make patrimonio green and IBOV - BOVA11 blue… no need to
    have in the legends (aportes aplicados)" — the pin now guards the
    NEW contract: the Ações line is gone, Patrimônio is GREEN, IBOV
    wears the blue, and no legend carries the aportes suffix."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "'Ações (preço)'" not in src
    assert "(aportes aplicados)'" not in src
    assert "mk('Patrimônio total (com caixa)', j.curve.total, '#16a34a')" in src
    assert "mk('Patrimônio', j.curve.patrimonio, '#16a34a')" in src
    assert "mk('IBOV — BOVA11', j.curve.ibov, '#3b82f6', [2, 3])" in src
    assert "mk('CDI', j.curve.cdi, '#f59e0b', [5, 3])" in src


def test_v213_client_fixes_present():
    """[v2.0.13] The client-side round: (1) the three pickers abort the
    in-flight search ON INPUT (the v2.0.12 abort only fired inside
    *DropSearch — clearing the input let the stale response re-open
    the dropdown); (2) the commit error names the SHEET line (the
    preview rows carry their own .line — the old "index + 1" pointed
    at the wrong row); (3) the Outros slice tooltip names its tickers.
    The v2.0.13 renderAlloc destroy-by-id block was RETIRED at v2.0.14
    — three reviewers (openai 2, claude 3, mistral E-B1) proved it was
    dead code in the real flow (loadAlloc's own loading swap detached
    the canvases before renderAlloc ran) — its replacement is the
    v2.0.14 loader guard (see test_v214_client_fixes_present)."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    # (1) the input handlers abort before the empty-query check — one
    # per picker (bt/cmp/scr)
    n_abort_on_input = src.count(
        "if (drop._searchAbort) { try { drop._searchAbort.abort(); } "
        "catch (e) {} }\n    var q = input.value.trim();")
    assert n_abort_on_input == 3
    # (2) the commit error maps the OK-rows index back to the sheet line
    assert "var okRows = (p.rows || []).filter(function(r) { return !r.error; });" in src
    # [v2.0.15] _sheet_line wins (the openai P2: the commit's index
    # space is the FILTERED post-dedup payload — the server echoes the
    # offending row's own sheet line through it)
    assert "typeof fe._sheet_line === 'number'" in src
    # (3) the Outros slice tooltip names its tickers
    assert "otherTickers.join(', ')" in src
    # (5) the short-only note renders (the server's short_note payload)
    assert "if (j.short_note) html +=" in src
    # (6) the preview banner names the first error's line
    assert "(primeira na linha ' + firstErr + ') '" in src


def test_v214_client_fixes_present():
    """[v2.0.14] The client-side round: (1) the REAL chart-leak fix —
    destroyChartsIn as the FIRST statement of loadAlloc/loadPerf (the
    v2.0.13 destroy-by-id block lived in renderAlloc, but the loader's
    own loading swap had already detached the old canvases — openai 2 +
    claude 3 + mistral E-B1, all three right); (2) the Outros slice
    wears its own neutral gray (claude 4 — the wrapped palette reused
    the biggest slice's color on the ring's ADJACENT positions); (3)
    the planilha banner carries the per-row dedup's skipped count
    (claude 1 + openai 1); (4) the preview's Taxas column + the
    summary's "(com taxas)" label (deepseek 11) + the derived-price
    tooltip (deepseek 4); (5) the carteira top buttons de-duplicated
    (the user's ask — the account-scoped actions live ONLY in the view
    bar); (6) the compact Red Flags pointer on the financeiro Visão
    Geral links the new subtab."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    # (1) the loader guards — destroyChartsIn BEFORE each loading swap
    assert ("function loadAlloc() {\n"
            "    var box = $('cart-alloc');\n"
            "    if (!box) return;\n"
            "    // [v2.0.14] THE REAL LEAK FIX") in src
    alloc_body = src[src.index("function loadAlloc() {"):
                     src.index("function renderAlloc(")]
    di = alloc_body.index("destroyChartsIn(box);")
    swap = alloc_body.index("box.innerHTML =")
    assert di < swap, "the destroy must precede the loading swap"
    perf_body = src[src.index("function loadPerf() {"):
                    src.index("function renderPerf(")]
    di2 = perf_body.index("destroyChartsIn(box);")
    swap2 = perf_body.index("box.innerHTML =")
    assert di2 < swap2
    # the v2.0.13 dead block is retired
    assert "['cart-alloc-sector-chart', 'cart-alloc-ticker-chart']" not in src
    # (2) the Outros slice gray
    assert "sliceColors[sliceColors.length - 1] = '#94a3b8';" in src
    assert "/^Outros/.test(String(lastLabel))" in src
    # (3) the per-row dedup banner
    assert "j.skipped_already" in src
    assert "já estavam no livro" in src
    # (4) the Taxas column + the label + the derived tooltip
    assert "importCell('Total (com taxas)', s.total_br)" in src
    assert "importCell('Taxas', s.fees_br || 'R$ 0,00')" in src
    assert "<th class=\"th-num\">Taxas</th>" in src
    assert "Preço derivado: Valor Total ÷ Quantidade" in src
    # (5) the de-duplicated carteira buttons: the header's account-level
    # block is gone (only the user/users import twin stays)
    actions = src[src.index("function renderActions() {"):
                  src.index("function renderCrumbs() {")]
    assert "data-act=\"tx\"" not in actions
    assert "data-act=\"import\"" not in actions
    assert actions.count("data-act=\"import-sheet\"") == 1
    # the view bar keeps the account-scoped set + NO reload twin
    viewbar = src[src.index("function renderAccountPage() {"):
                  src.index("function renderPositionsTable(")]
    assert "data-act=\"tx\"" in viewbar
    assert "data-act=\"import\"" in viewbar
    assert "data-act=\"import-sheet\"" in viewbar
    assert "data-act=\"sim\"" in viewbar
    assert "data-act=\"fund\"" in viewbar
    assert "data-act=\"reload\"" not in viewbar
    # [v2.2.0.9] the user's asks — the five summary KPIs (Patrimônio/
    # Custo/Lucro…) display ONLY on the 👤 user page (no account-level
    # KPI row), and the view-bar ➕ Transação wears the same neutral
    # skin as its siblings (no primary class — the empty-state CTA in
    # emptyGuide keeps its own primary)
    assert "kpiCardsHtml('carteira:conta'" not in viewbar
    assert "d.kpis" not in viewbar
    assert "'<button class=\"cart-btn\" data-act=\"tx\" ' +" in viewbar
    assert "'<button class=\"cart-btn primary\" data-act=\"tx\" ' +" \
        not in viewbar
    # (6) the compact Red Flags pointer links the subtab
    assert "/financeiro/red-flags" in src
    assert "Ver Red Flags completas" in src


def test_v2015_client_fixes_present():
    """[v2.0.15] The Red Flags presentation round's client contracts:
    (1) the valuation loader resolves the hyphenated panel (the P1 —
    the subtab NEVER loaded: 'tab-val-' + 'red_flags' looked for
    tab-val-red_flags while the template renders tab-val-red-flags);
    (2) the ✓/⚠ status glyphs color green/red in valNumHtml; (3) the
    structured detail cells render one wrapped line per exercício + the
    analysis block (no single-line horizontal scroll); (4) the CSS
    override of the td:last-child nowrap rule (THE root cause of the
    single-line/right-aligned detail column); (5) the detail columns
    carry their tooltips (the old branch dropped them on ci > 0)."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    # (1) the valuation loader's panel-ID normalization
    assert ("sub === 'red_flags' ? 'tab-val-red-flags' : 'tab-val-' + sub"
            in src)
    # (2) the status-glyph coloring
    assert "if (t.indexOf('✓') === 0) return '<span class=\"val-pos\">'" in src
    assert "if (t.indexOf('⚠') === 0) return '<span class=\"val-neg\">'" in src
    # (3) the structured detail cells: one div per line + the analysis
    assert "rf-lines-cell" in src and "rf-line" in src and "rf-analysis" in src
    assert "'<div class=\"rf-line\">' + valEsc(String(ln)) + '</div>'" in src
    # (4) THE ROOT CAUSE — the .val-table td:last-child rule's
    # `white-space: nowrap` + right-align needed a same-specificity
    # LATER override for detail cells
    assert ".val-table td.rf-lines-cell" in css
    assert "overflow-wrap: anywhere" in css
    override = css[css.index(".val-table td.rf-lines-cell"):]
    assert "white-space: normal" in override[:200]
    assert "text-align: left" in override[:200]
    # (5) the detail columns' tooltips render (ci > 0) — [v2.2.0] G1:
    # the fold now requires the cell's OWN lines/analysis shape (a
    # bare tooltip on a numeric cell keeps its val-val/val-ctr
    # alignment — the Fees cells read centered under a centered header)
    assert "if (ci > 0 && tip && (cell.lines || cell.analysis)) {" in src


def test_v2016_client_fixes_present():
    """[v2.0.16] The round's client contracts: (1) the Visão Geral's
    "Ver Red Flags completas" link rides data-nav-sub (mistral F-B1 —
    the deep-nav interceptor only catches a.subtab-btn[data-nav-sub],
    so the link did a FULL page reload on every click); (2) the
    asset cache-bust pin (rides the CURRENT version — ?v=126 since
    v2.1.1)."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    base = (REPO / "webui" / "templates" / "base.html").read_text(
        encoding="utf-8")
    # (1) the link rides the interceptor's own selector
    assert "data-nav-sub=\"red_flags\"" in src
    assert "'/financeiro/red-flags\"" in src  # the href stays a deep link
    # (2) the current asset-version pins ([v2.2.0.9] — js v=156;
    # css v=159 — the CSS-only mid-round bumps v157–v159)
    assert "app.js?v=156" in base and "app.css?v=159" in base

def test_v2020_client_contracts_present():
    """[v2.0.20] The round's client contracts: (1) the ⭐ table's
    sortable/draggable headers (data-wcol + the sort/drag wiring); (2)
    the ticker cards' 2×2 bottom grid (Mín 52 | Volume / Máx 52 |
    Negócios); (3) the ranking ratio floor (--home-rank-h); (4) the
    IR signed cells + the class_years block; (5) the DY chip's font
    reads the band color; (6) the 💾 download glyph."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    company = (REPO / "webui" / "templates" / "pages" / "company.html"
               ).read_text(encoding="utf-8")
    # (1) the ⭐ headers: data-wcol + draggable + the sort + the drop save
    assert ' data-wcol="' in src and "draggable=" in src
    assert "th[data-wcol]" in src
    assert "WATCH_WIDGET.sortDir" in src
    assert "watchSortedRows" in src
    assert "'home.watch_columns': order" in src
    # (2) the 2×2 bottom grid + the Negócios cell
    assert "Negócios (dia)" in src
    assert "grid-template-columns: 1fr 1fr" in css
    assert ".home-tk-meta {" in css
    # (3) the ranking ratio floor RETIRED with the [v2.1.0] grid (the
    # buckets own the sizes; the ranking card reads its own content —
    # the "way too big" stretch is gone)
    assert "--home-rank-h" not in css and "--home-rank-h" not in src
    # (4) the signed IR cells + the server's class_years block
    assert "u.class_years[j.year]" in src
    assert "valSignedCellHtml" in src
    # (5) the DY chip font reads the band color (not chip.color)
    assert "';color:' + safeColor(chip.bg) + ';background:'" in src
    # (6) the 💾 glyph on Baixar relatório
    assert ">💾</a>" in company


def test_v210_client_contracts_present():
    """[v2.1.0] The round's client contracts: (1) THE GRID renderer (one
    #home-grid, the flat layout, the packer/apply pair, the cross-section
    drag committing painel.layout); (2) the ⚙️ box on the flat layout (the
    ⚠️ Avisos section + the size selects); (3) the settings page's
    layout-type textarea; (4) the scoped 🔍 preview; (5) the IR carry
    strip; (6) the mensal 12-month charts."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    # (1) THE GRID — one renderer, the packer, the live reflow, the save
    assert "function renderHome(grid, data)" in src
    assert "function packPainelLayout(entries, cols, keepPositions)" in src
    assert "function applyPainelLayout()" in src
    assert "function homeGridCols()" in src
    assert "function homeMacroCard(k, width)" in src
    assert "function homeAlertCard(card, width)" in src
    assert "data-painel-id" in src
    assert "packPainelLayout(work, cols, true)" in src
    assert "function painelFirstFreeFrom(others, cols, span, rspan, target)" in src
    # [v2.1.5] the signature grew the optional drag-start layout
    # (openai 21 — the stale-preview maxRow fix)
    assert "function painelCellFromPointer(e, layout)" in src
    assert "'painel.layout': layout" in src
    # the retired height math is GONE (the buckets own the sizes)
    assert "function syncPainelHeights" not in src
    # (2) the ⚙️ box: the flat-layout state + the ⚠️ Avisos + the sizes
    assert "function syncLayoutFromLists()" in src
    assert 'data-hm-list="alerts"' in src
    assert "data-hm-size=" in src
    assert "data-hm-showa=" in src
    # (3) the settings page's layout textarea
    assert "s.type === 'layout'" in src
    assert "set-layout-input" in src
    # (4) the scoped 🔍 preview (the Agenda fix)
    assert "recurrences/preview?n=10&scope=" in src
    # (5) the IR carry strip
    assert "cart-ir-carry" in src and "u.carry_now" in src
    # (6) the mensal 12-month chart pair
    assert "prov-mensal-yield" in src and "prov-mensal-canvas" in src
    assert "Yield de cada mês (%)" in src
    assert "yield_raw" in src
    # the CSS grid + buckets + the mobile collapse
    assert ".home-painel-grid" in css
    assert ".painel-w-small" in css and ".painel-w-medium" in css
    assert ".painel-w-large" in css and ".painel-w-full" in css
    assert ".hm-size-sel" in css
    assert ".home-alert-item" in css
    assert "grid-column: 1 / -1 !important" in css


def test_v211_client_contracts_present():
    """[v2.1.1] The round's client contracts: (1) THE HEIGHT BUCKETS
    (the row-unit grid + the ⚙️ height select beside the width select);
    (2) THE PLACEMENT DRAG (pointer → cell, the placement preview, the
    cancel-restores snapshot, the reading-order sort on commit); (3) the
    ⚙️ dead-mutation fix (deriveLists ONCE per load — never inside
    render); (4) the DARF-liquidado toggle on the IR month table; (5)
    the ⚠️ card's error/extra states; (6) the proventos trio (the
    side-by-side pair + the history chart + the null yields); (7) the
    notes OUT of the grid; (8) the carry strip's muted zeros; (9) the
    responsive container queries."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    # (1) the height buckets
    assert "function painelHeightFor(e)" in src
    assert "function painelTracks(e)" in src
    assert "data-hm-hsize=" in src
    assert "function heightSelect(id)" in src
    assert "function sizeControls(id)" in src
    # [v2.1.1 · the ratio rework] the 38px HALF-UNIT track (2 tracks +
    # 1 gap = exactly the old 92px row — the 4,5-unit ranking bucket
    # spans 9 tracks; the ✓ marcar pago button rides the ⚠️ card too)
    assert "grid-auto-rows: var(--painel-row, 38px)" in css
    assert ".home-card-scroll" in css
    assert "home-alert-row" in css
    # (2) the placement drag
    assert "_pnlDrag.dropped = true" in src
    assert "Arrasto cancelado — nada salvo" in src
    assert "function painelRestoreSnapshot()" in src
    assert "' / span ' + rspan" in src
    # (3) the dead-mutation fix — the derivation runs at LOAD
    assert "function deriveLists()" in src
    assert "deriveLists();" in src
    assert "NO DERIVATION HERE" in src
    # the seed-fresh legacy slices ride the ⚙️ save
    assert "'home.kpis': st.kpiKeys" in src
    # (4) the DARF-liquidado toggle
    assert "data-ir-paid=" in src
    assert "'/ir/darf_paid'" in src
    assert "✓ marcar pago" in src
    assert ".ir-paid-btn" in css
    # (5) the ⚠️ card's states ([v2.1.4] the overflow line rides the
    # tabbed body builder — list.extra_br, the same read per tab)
    assert "list.extra_br" in src
    assert "home-alert-extra" in css
    # (6) the proventos trio ([v2.1.4] the third chart is the per-year
    # value twin — its title follows the year selector)
    assert "Composição Mensal por Tipo (R$/ação)" in src
    assert "prov-mensal-hist" in src
    assert "data.history" in src
    # the null yields (a missing price is a GAP, not 0%)
    assert "? Number(r.yield_raw) * 100 : null" in src
    # (7) the notes OUT of the grid (the template carries the div; the
    # renderer fills the sibling)
    dash = (REPO / "webui" / "templates" / "pages" / "dashboard.html").read_text(
        encoding="utf-8")
    assert 'id="home-notes"' in dash
    assert "getElementById('home-notes')" in src
    assert ".home-notes:empty" in css
    # (8) the carry strip reads the raw pools (muted zeros)
    assert "carryCell(u.carry_now.swing_br, u.carry_now.swing)" in src
    # (9) the responsive container queries
    assert "container-type: inline-size" in css
    assert "@container (max-width: 269px)" in css
    assert "@container (max-width: 209px)" in css


def test_v212_client_contracts_present():
    """[v2.1.2] The round's client contracts: (1) THE TRIO UNIFIED —
    the mensal's third chart joins the pair's own grid (all three side
    by side, the Anual template) and reads the R$ VALUE twin; (2) the
    yield line SPANS its gaps ("even if its not continuos, show line")
    + the two-point minimum (openai 1.3 — the in-place PT-BR empty
    state); (3) THE GRID MADE EASY — the evict-and-place drag
    (painelPlaceAt: a drop lands AT the pointer, the covered widgets
    flow), the ⚙️ add/hide never resets the grid (positions preserved
    through the slot refill), the ▲▼ arrows retired from the four
    widget sections (the ⭐ table's columns keep theirs); (4) openai
    1.2/1.5 — the width select initializes a fresh grid, the packer
    clones its input; (5) mistral L-O5 — the grid drag's own commit
    PUTs the legacy seed slices."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    # (1) the trio — [v2.1.4] the third chart follows the YEAR selector
    # (the per-year history.years blocks with ALL 12 months) and reads
    # the R$ VALUE twin when it exists (the R$/ação fallback otherwise)
    assert "var histTitle = 'Composição Mensal por Tipo ('" in src
    assert "hist.has_value" in src
    assert "histYears[year]" in src
    assert "hy.value" in src
    # (2) the yield line spans its gaps + the two-point minimum
    assert "spanGaps: true" in src
    assert "validYieldPoints" in src
    assert "prov-chart-empty" in src and "prov-chart-empty" in css
    # (3) the evict-and-place drag
    assert "function painelPlaceAt(layout, me, target, cols)" in src
    assert "painelPlaceAt(layout, me, target, cols);" in src
    # the ⚙️ box preserves the saved positions through the rebuild
    assert "var posOf = {};" in src
    assert "packPainelLayout(entries, homeGridCols(), true)" in src
    # the arrows left the four widget sections (the ⭐ columns keep them)
    assert "moveBtns(st.kpiKeys, i, 'm')" not in src
    assert "moveBtns(st.kpis, i, 'k')" not in src
    assert "moveBtns(st.cards, i, 'c')" not in src
    assert "moveBtns(st.alerts, i, 'a')" not in src
    assert "moveBtns(st.watchCols, i, 'w')" in src
    # (4) openai 1.2 — BOTH size selects initialize a fresh grid first
    # (three sites now: the width + height handlers + the [v2.1.5] 🃏
    # rows-select opts mutation)
    assert src.count(
        "if (!(st.layout && st.layout.length)) syncLayoutFromLists();"
    ) == 3
    # openai 1.5 — the packer clones its input (no mutation contract)
    assert "entries = (entries || []).map(function(e) {" in src
    assert "return Object.assign({}, e);" in src
    # …and the RESOLVED layout is the RETURN VALUE (applyPainelLayout
    # must not read the unplaced `work` back — the E2E-caught regression)
    assert "window._pnlApplied = packPainelLayout(work, cols, true);" in src
    # (5) mistral L-O5 — the drag commit PUTs the legacy seed slices
    assert "'home.cards': layout.filter" in src
    assert "'home.ticker_kpis': layout.filter" in src


def test_v218_client_contracts_present():
    """[v2.1.8] The round's client contracts: (1) THE TAB-HIGHLIGHT SYNC
    (the Ferramentas family pills — Comparação used to stay highlighted
    forever); (2) the Correlação single-ticker gate + the muted
    significance cell; (3) the 🥧 sector drill-down (clickable rows +
    donut slices + the filter chip); (4) the 🔁 dia-útil rule's
    checkbox on both repeat blocks; (5) the IR stale-response guard;
    (6) the WACC what-if's tax pre-fill; (7) the retired alert widgets'
    cleanup (no pay button, the stale-id prune in the ⚙️ box)."""
    src = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(
        encoding="utf-8")
    carteira = (REPO / "webui" / "templates" / "pages"
                / "carteira.html").read_text(encoding="utf-8")
    base = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    # (1) the tools family pills sync their active class client-side
    assert "var _toolsRoot = document.getElementById('tools-root');" in src
    assert "_syncSubActive(_toolsRoot, 'data-family', fam)" in src
    # (2) one ticker is enough + the muted cell (the sig cue)
    assert "corrState.tickers.length >= 1" in src
    assert "corr-cell-muted" in src and "corr-cell-muted" in css
    # (3) the sector drill-down
    assert "function allocSectorFilter(sector)" in src
    assert "function allocSectorKpis(j, sector)" in src
    assert "data-allocsec-clear" in src
    assert "cart-sector-row" in src and "cart-sector-row" in css
    assert ".alloc-filter-chip" in css
    # (4) the dia-útil rule — both repeat blocks + the save bodies
    # ([v2.2.0.8] the fund block MOVED to the side panel's sp-sec-mov
    # section in base.html — the pin follows the markup; [v2.2.0.9] the
    # tx block joined it in the side panel's sp-sec-tx section)
    assert 'id="cart-tx-repeat-bday"' in base
    assert 'id="cart-fund-repeat-bday"' in base
    assert "business_day" in src
    # (5) the IR stale-response guard (the generation + scope check)
    assert "st.irGen" in src
    # (6) the WACC what-if's IR pre-fills from the engine's own tax
    assert "wc.tax != null" in src
    # (7) the retired alert widgets — the button, the handler and the
    # CSS left; the ⚙️ box prunes the stale ids a saved layout carries
    assert "home-alert-pay" not in src and "home-alert-pay" not in css
    assert "data-pay-month" not in src
    assert "_knownAlerts[k]" in src



# ══════════════════════════════════════════════════════════════════════════
# FROM test_nav_polish.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_nav_polish.py — the v2.0.6 navigation + painel round.
#
# The user's four reports, one section each (plus the roadmap items the
# round shipped):
#
# 1. THE NAVIGATION LOCK — "click on another switching tabs doesn't
# change the tabs, just F5 fixes": two rapid htmx navigations raced
# (the late response swapped into the DETACHED old node but still
# pushed ITS url — page and url disagreed until F5). app.js now
# aborts the in-flight #content/#tab-content flight on every new
# one (last-click-wins) and shows a top .nav-progress strip while a
# flight is live.
# 2. THE HOVER-PREFETCH STORM — "loads incomplete or try to at the end
# load extra pages from next subtab": the v1.5 data-lazy +
# prefetchSubtab fired EVERY pane's engine build on bare mouseovers.
# Retired: no data-lazy attribute ships in any template, no
# prefetchSubtab lives in app.js.
# 3. THE PANE-LOADING PLACEHOLDER — every lazy pane wears the shared
# _pane_loading.html (spinner + label + the live .pane-loading-
# elapsed counter app.js's ticker keeps).
# 4. THE KPI GRID ALIGNMENT — "make every KPIs macro KPI align with
# the size of the KPIs de tickers (14 + 7 take the full page
# length)": .home-kpis .kpi-grid wears the ticker grid's own
# minmax(300px, 1fr) columns + gap.
# 5. THE DRAG-AND-DROP REORDER — the Gerenciar Painel's ordered rows
# (macro KPIs, ticker KPIs, ranking cards) gain the ⠿ handle: the
# same-list dragstart/dragover/drop commit reorders the settings
# array and saveLayout() runs (the ▲▼ arrows stay).
# 6. THE A11Y TABLISTS (the roadmap's item) — role=tablist/tab +
# aria-selected on the main tab bar (server-side) and the company
# tab bar, the JS boot pass for the subtab pills, and the ←/→/Home/
# End roving listener.
#
# Run:  python -m pytest tests/webui/test_nav_polish.py -v
# ══════════════════════════════════════════════════════════════════════════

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

def test_macro_kpi_grid_half_a_ticker_card():
    """[v2.0.7] The user's CLARIFIED rule — "I didn't say to make them
    match — extend it so 2 📈 KPIs macro fit the same space as 1 📊 KPIs
    de tickers" (the v2.0.6 1:1 match was wrong): a SHARED column system —
    [v2.1.0] THE GRID PAINEL: the three grids are ONE grid
    (.home-painel-grid) on repeat(var(--home-cols), 1fr); the macro card
    spans 1 column (the small bucket), the ticker card 2 (medium) — 2
    macro + 1 gap = 1 ticker, the arithmetic kept; syncHomeGrids() in
    app.js sets --home-cols from the container width; the phone rule
    collapses to ONE column stacked in the saved order (the coordinates
    are desktop-only)."""
    css = APP_CSS.read_text(encoding="utf-8")
    # THE GRID rule: one grid, the shared column count
    grid = re.search(r"\.home-painel-grid\s*\{[^}]*\}", css)
    assert grid, "the home-painel-grid rule missing"
    assert "repeat(var(--home-cols, 8), 1fr)" in grid.group(0)
    # the size BUCKETS: small = 1 col, medium = 2 (2 macro + 1 gap = 1
    # ticker — the arithmetic's other half), large = 3, full = the row
    assert re.search(r"\.painel-w-small\s*\{[^}]*span 1[^}]*\}", css)
    assert re.search(r"\.painel-w-medium\s*\{[^}]*span 2[^}]*\}", css)
    assert re.search(r"\.painel-w-large\s*\{[^}]*span 3[^}]*\}", css)
    assert re.search(r"\.painel-w-full\s*\{[^}]*1 / -1[^}]*\}", css)
    # the sibling-derived height math RETIRED (the buckets own the sizes)
    assert "--home-tk-h" not in css
    assert "--home-kpi-h" not in css
    assert "--home-rank-h" not in css
    # the per-type heights: the macro card compact (vertical centering
    # kept from v2.0.6), the ticker card the fixed 300px floor (the
    # 52-week bar + the 2×2 meta), the ranking card auto (no stretch)
    # [v2.1.1] the row-unit grid: the rows are the fixed 92px unit
    # (grid-auto-rows), the macro card fills its 1-unit span (the v2.1.0
    # per-type height constants retired — the height buckets own it)
    # [v2.2.0.6] THE ONE KPI CARD SYSTEM — the #home-grid override is
    # GONE; the BASE .kpi-card carries the centering (every page's
    # KPI cards read the same system: one edit, all pages). The regex
    # anchors at line start so the MOBILE override rule (earlier in
    # the file) can't win the match.
    card = re.search(r"\n\.kpi-card\s*\{[^}]*\}", css)
    assert card and "justify-content: center" in card.group(0)
    assert "#home-grid .kpi-card" not in css   # centralized, not overridden
    # the four typography variables exist (the one-edit contract)
    assert "--kpi-label-size: 11.5px" in css
    assert "--kpi-value-size: 15.5px" in css
    assert "--kpi-value-weight: 600" in css
    grid_rule = re.search(r"\.home-painel-grid\s*\{[^}]*\}", css)
    # [v2.1.1 · the ratio rework] the rows are the 38px HALF-UNIT tracks
    # (2 tracks + 1 gap = exactly the old 92px row — the 4,5-unit
    # ranking bucket spans 9 tracks, the half step the user's example
    # asked for).
    assert grid_rule and "grid-auto-rows: var(--painel-row, 38px)" in \
        grid_rule.group(0)
    assert re.search(r"#home-grid > \[data-painel-id\]\s*\{[^}]*height: 100%[^}]*\}", css)
    # the fixed 300px ticker floor RETIRED (the 3-unit span owns it)
    assert ".home-tk-card { height: 300px; }" not in css
    # the JS side: syncHomeGrids derives 2K columns from the 300px floor
    js = APP_JS.read_text(encoding="utf-8")
    assert "function syncHomeGrids" in js
    assert "--home-cols" in js
    assert "ResizeObserver" in js
    assert "function packPainelLayout" in js
    assert "function applyPainelLayout" in js
    # the phone rule: the grid COLLAPSES to one column in the saved
    # order (the !important pair overrides the inline coordinates)
    mob = re.search(r"@media \(max-width: 520px\)\s*\{[^@]*", css)
    assert mob, "520px media block missing"
    assert "--home-cols: 2" in mob.group(0)
    assert "grid-column: 1 / -1 !important" in mob.group(0)
    assert "grid-row: auto !important" in mob.group(0)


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
    """The ?v= cache-bust follows the asset round (131 → 132 — the
    [v2.1.10] workbook-charts + BDR-coverage + roadmap-batch round:
    the Evolução's own charts, the proventos widgets' badge split, the
    índices Drift checkboxes + the dark-theme selector, the ⭐ Alvo
    column, PM ajustado, the goal bar, the Projeção 90d).
    [v2.2.0.9] the pin rides the CURRENT bump — v=156 (the RACE-FENCES
    + GRID-SMOOTHNESS + TICKER round)."""
    base = (TPL / "base.html").read_text(encoding="utf-8")
    # [v2.2.0.9] css rides v=159 — the CSS-only mid-round bumps
    # (v157 rail guard, v158 sticky twin, v159 ID-selector rewrite)
    assert "app.css?v=159" in base
    assert "app.js?v=156" in base
    assert "?v=102" not in base



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

def test_watchdog_only_visible_panes():
    """The tick skips hidden placeholders (offsetParent null) — the
    not-yet-visited panes must never be declared stuck."""
    assert "offsetParent === null" in _JS



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

# ── 4. The roadmap's a11y remaining half ─────────────────────────────────────

def test_chart_canvas_aria():
    """Every canvas gets role=img + an aria-label from its section's
    own title (ONE MutationObserver, the .chart-section lookup first)."""
    assert "function chartA11yTag" in _JS
    assert "function initChartA11y" in _JS
    assert "MutationObserver" in _JS
    assert "closest('.chart-section')" in _JS



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

def test_search_dropdown_keyboard():
    """↓/↑ walk the results (from the input AND the focused rows),
    Enter follows, Esc closes; the walk wraps through the input."""
    assert "function initSearchKeyboard" in _JS
    assert "ArrowDown" in _JS and "ArrowUp" in _JS
    assert "#search-results" in _JS
    # the walk runs from the focused rows too (the target check)
    assert "e.target.closest" in _JS.split("function initSearchKeyboard")[1][:800]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

# ── 5. The roadmap's mobile + export items ───────────────────────────────────

def test_mobile_table_overflow_and_touch_pan():
    """Wide tables scroll within their card (.reg-table overflow-x);
    the candlestick pan drops the shift modifier (touch can pan)."""
    reg = re.search(r"\.reg-table\s*\{[^}]*\}", _CSS)
    assert reg and "overflow-x: auto" in reg.group(0)
    assert "modifierKey: 'shift'" not in _JS, \
        "the shift-pan modifier must be gone (touch has no modifiers)"
    assert re.search(r"pan:\s*\{\s*enabled:\s*true,\s*mode:\s*'x'\s*\}", _JS)



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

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


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13 round — the legend filter, the digest box, the carteira
# view URLs' client side, the rules editor, the fresh CSS.
# ══════════════════════════════════════════════════════════════════════════

def test_the_v2113_legend_filter_installs_at_construction():
    """[v2.1.13] THE DRIFT CHART'S LEGEND LISTS ONLY THE SELECTED LINES
    (the user's ask): a post-construction options write silently fails on
    Chart.js 4's options proxy (verified in-browser — the proxy hands
    back a throwaway resolved object per access), so the filter installs
    AT CONSTRUCTION in renderValChart — the one working path. The broken
    post-construction set in valRankSelSet is GONE (the comment points
    at the construction block)."""
    # the construction-time block, with the lazy closure over the
    # canvas's own _chart (the first buildLabels pass runs inside
    # `new Chart`, BEFORE cv._chart exists — it must degrade to "show
    # all" there)
    assert "THE RANK-SELECTOR LEGEND FILTER" in _JS
    assert re.search(
        r"plugins\.legend\.labels\.filter = function\(item\) \{\s*"
        r"var c = canvas\._chart;\s*"
        r"return c \? c\.isDatasetVisible\(item\.datasetIndex\) : true;",
        _JS), "the construction-time filter closure is gone"
    # the silently-broken post-construction write is GONE
    assert "ch.options.plugins.legend.labels.filter = function" not in _JS
    # the hideLegend filter COMPOSES with it (one filter — the last
    # assignment would silently win)
    assert "_prevFilter && !_prevFilter(item)) return false" in _JS


def test_the_v2113_digest_box_pins():
    """The what-changed digest: the template's #home-digest div + the
    renderer (renderDigest inside renderHome) + the CSS class."""
    dashboard = (REPO / "webui" / "templates" / "pages"
                  / "dashboard.html").read_text(encoding="utf-8")
    assert 'id="home-digest"' in dashboard
    assert "renderDigest" in _JS
    assert "O que mudou" in _JS
    css = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    assert ".home-digest {" in css
    assert ".home-digest-group {" in css


def test_the_v2113_carteira_view_url_client_pins():
    """The carteira view URLs' client side: the two slug maps, readView,
    switchView (the ONE view-switch path), the pill's pushState and
    carteiraPop's view parse."""
    assert "var CART_VIEW_IDS = {" in _JS
    assert "var CART_VIEW_SLUGS = {" in _JS
    assert "function readView()" in _JS
    assert "function switchView(v)" in _JS
    assert "function viewUrl(v)" in _JS
    # the default (positions) carries NO segment
    assert "s !== 'posicoes'" in _JS


def test_the_v2113_rules_editor_pins():
    """The ⚙️ Configurações' market-rules editor: the chips, the add-row,
    the add/remove handlers writing the WHOLE array."""
    assert "data-rules-key" in _JS
    assert "rule-chip" in _JS
    assert "rule-add-btn" in _JS
    assert "rule-del" in _JS
    css = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    assert ".rules-editor {" in css
    assert ".rule-chip {" in css


def test_the_v2113_fib_short_legend_labels():
    """The Fibonacci evolution charts' legend: 'Mín (4 sem.)', not 'Mín
    (Swing 4 semanas)' (the user's ask — the TABLES keep the full
    names)."""
    assert "var swingShort = { 30: '4 sem.', 90: '12 sem.', 365: '52 sem.' }" in _JS
    assert "var period = shortLabels[lb] || labels[lb]" in _JS


def test_the_v2113_alert_bal_cell():
    """The cash agenda's projected-balance cell (alert-bal) + the IPE
    freshness line in the gov-ev-head."""
    assert "alert-bal" in _JS
    assert ".home-alert-item .alert-bal {" in (REPO / "webui" / "static"
       / "css" / "app.css").read_text(encoding="utf-8")
    assert "gov-ev-fresh" in _JS
    assert "última entrega:" in _JS


def test_the_v2115151_deep_link_boot_pin():
    """[v2.1.15.1] the /evolucao-diario deep-link crash fix (found in
    the E2E browser pass): readView() runs INSIDE the st literal — the
    v2.1.15 direct write ``st.perfTab = 'diario'`` hit an undefined st
    and threw "Cannot set properties of undefined (setting 'perfTab')",
    killing the WHOLE carteira boot on the deep link. The subtab now
    rides the root's data-perfsub attribute (stashed by readView,
    applied by the boot once st exists) — this pin holds the pattern.
    """
    import re
    # readView stashes; it never writes to st directly
    rv = re.search(r"function readView\(\) \{.*?\n  \}", _JS, re.S)
    assert rv, "readView() not found"
    assert "data-perfsub" in rv.group(0)
    assert "st.perfTab" not in rv.group(0)
    # the boot applies the stash right after the st literal
    assert "if (st._perfSub) { st.perfTab = st._perfSub;" in _JS
    assert "_perfSub: (root.getAttribute('data-perfsub') || '')," in _JS
    # and the Diário retry kit + the daily.png render ride the pane
    assert "diarioRetryKit" in _JS
    assert "stepped: true" in _JS
    # the Meta feature is gone from the client
    assert "metaSimWhatIf" not in _JS
    assert "data-metasim" not in _JS
    assert "cart-alloc-meta" not in _JS
    assert "'/allocation/target'" not in _JS


def test_the_v21154_live_tab_contract_pins():
    """[v2.1.15.4] THE 🔴 LIVE TAB — the client-side contract of the
    round: the Diário subtab grew into the LIVE family (Anual - Mensal
    - Diário, the user's ask), the carteira dataset is ONE gold STEPPED
    AREA (the columns + the acumulado line retired), the ticker-KPI dot
    rides IN FRONT of the pill (the consistency ask), and the STALE dot
    variant (deepseek 3) exists."""
    import re
    # the LIVE family's mount + its three panes
    assert "function mountLiveTab()" in _JS
    assert "data-livetab" in _JS
    assert "cart-live-anual" in _JS
    assert "cart-live-mensal" in _JS
    assert "cart-perf-diario" in _JS
    # the /live-history payload + the two chart reads
    assert "'/live-history?scope='" in _JS
    # [v2.1.15.5] the labels grew the family prefix (Carteira — …)
    assert "Carteira — acumulado (R$)" in _JS
    # [v2.1.15.6] the ANUAL RESTORE — the original v2.1.15.4 bar
    # label, no family prefix (the pane is the carteira alone)
    assert "'Ganho do dia (R$)'" in _JS
    assert "Carteira — ganho do dia (R$)" not in _JS
    # the carteira dataset: ONE gold stepped area, no bar/line twins
    dia = re.search(r"var ds = \(j\.chart\.datasets \|\| \[\]\)\.map"
                    r"\(function\(d\) \{.*?\n    \}\);", _JS, re.S)
    assert dia, "the Diário dataset mapper not found"
    assert "if (d.main)" in dia.group(0)
    assert "stepped: true, fill: true" in dia.group(0)
    assert "if (d.bar)" not in dia.group(0)
    assert "if (d.line)" not in dia.group(0)
    assert "'rgba(234,179,8,0.72)'" not in _JS
    # the deep links (the legacy evolucao-diario included)
    for slug in ("'evolucao-diario'", "'evolucao-live'",
                 "'evolucao-live-anual'", "'evolucao-live-mensal'"):
        assert slug in _JS
    # the dot's shared helper + the stale variant
    assert "function liveDotHtml(o" in _JS
    assert "is-stale" in _JS
    assert ".live-dot.is-stale" in _CSS
    # the ticker-KPI dot rides IN FRONT of the pill
    tk = re.search(r"<div class=\"home-tk-tkline\">' \+ liveDot \+ "
                   r"tkPillHtml\(tc\.ticker\)", _JS)
    assert tk, "the ticker-card dot must precede the pill"
    # the ranking row keeps dot-before-ticker
    assert ("'<span class=\"tk\">' + liveDot + "
            "tkPillHtml(item.ticker)") in _JS
    # the no_* states keep their session-independent KPIs (deepseek 2)
    # [v2.2.0.6] the KPI row rides the page grid now (the view key
    # joined kpiCardsHtml)
    assert ("((j.kpis || []).length ? " in _JS
            and "kpiCardsHtml('carteira:diario', j.kpis)" in _JS)


def test_the_v21155_live_dot_and_star_cards_pins():
    """[v2.1.15.5] the client-side contract of the round: the LIVE
    pill's own DOT (green while the B3 pregão runs, red while closed —
    the user's ask), the ⚡ Diário emote, the LIVE subtab URL push
    (mistral F3) and the ⭐ Carteiras painel family.
    [v2.1.15.6] the same block carries the round's own client pins: the
    F1 URL-writer fix (levelUrl + the compound slug — viewUrl() never
    knew it), the ANUAL bars restore (one green/red bar per pregão —
    the twins stay on Mensal), the mensal KPI/notes splits and the ⭐
    section's watch-only vocabulary."""
    import re
    # the dot helpers + the pill wears the dot (the 🔴 emote retired)
    assert "function liveTabDotHtml()" in _JS
    assert "function updateLiveDots()" in _JS
    assert "liveTabDotHtml() + ' LIVE'" in _JS
    assert "pill('live', '🔴 LIVE'," not in _JS
    assert "perf-live-dot" in _JS
    assert ".live-dot.is-closed" in _CSS
    # [v2.1.15.6] the dot's tooltip names the clock basis (the label
    # rides the payloads — st.b3Label)
    assert "st.b3Label = j.b3_label" in _JS
    assert "var basis = st.b3Label ? ' — ' + st.b3Label : '';" in _JS
    # the ⚡ Diário emote (the user's "emote on title can be better")
    assert "pill('diario', '⚡ Diário'," in _JS
    assert "⚡ Ganho do dia — carteira × IBOV × S&P 500" in _JS
    # [v2.1.15.6] THE ANUAL RESTORE — one green/red BAR per pregão
    # (the user: "restore what you did originally for anual"), the
    # twins' datasets gone from the anual branch (they ride Mensal)
    assert "label: 'Ganho do dia (R$)'" in _JS
    assert "maxBarThickness: 14" in _JS
    assert "'IBOV (aplicado)'" not in _JS
    assert "'S&P 500 (aplicado)'" not in _JS
    # the Mensal keeps the three-series cumulative family
    assert "'Carteira — acumulado (R$)'" in _JS
    assert "'IBOV (acumulado)'" in _JS
    assert "'S&P 500 (acumulado)'" in _JS
    assert "if (j.ibov_ok)" in _JS
    assert "if (j.sp_ok)" in _JS
    # the twin KPIs/notes ride the MENSAL pane only (the payload's
    # mensal_kpis/mensal_notes splits)
    assert "j.mensal_kpis" in _JS
    assert "j.mensal_notes" in _JS
    assert "which === 'mensal' ? (j.mensal_notes || []) : []" in _JS
    # the single-point render (openai P3 #5 — one point is one point)
    assert "(series.labels || []).length >= 1" in _JS
    # [v2.1.15.6] F1 (all three reviews) — THE COMPOUND URL WRITER: the
    # old push called viewUrl(slug), which resolves the eight BASE view
    # ids only (the compound slug fell through to the bare base URL — a
    # reload landed on Posições). The slug is its own path segment.
    assert ("var slug = key === 'anual' ? 'evolucao-live-anual'"
            in _JS)
    assert ("levelUrl(st.level) + '/' + slug + location.search" in _JS)
    assert "viewUrl(slug) + location.search" not in _JS
    # the ⭐ Carteiras family: the renderer + the manage section
    assert "function homeStarCard(card, width, entry)" in _JS
    assert "home-star-gain" in _JS
    assert ".home-star-gain" in _CSS
    assert "data-hm-star=" in _JS
    assert "data-hm-showstar=" in _JS
    assert "'star:' + (c.account_id || c.key)" in _JS
    assert "m.w === 'star'" in _JS
    # the ⚙️ box's star slice + the drag commit family
    assert "st.stars = cut('star:');" in _JS
    assert "'star': st.stars.map(function(a) { return 'star:' + a; })" in _JS
    assert "which === 'stars' ? st.stars" in _JS
    # [v2.1.15.6] the ⭐ section's watch-only vocabulary (the user's
    # rule: "i just want the carteiras with ⭐") — the candidates row
    # names the ⭐ flag, never the plain account list
    assert "Com ⭐, sem card:" in _JS
    assert "Sem ⭐:" not in _JS
    assert "Só as contas com ⭐ aparecem aqui" in _JS
    # the force=1 refresh (the manual 🔄 bypasses the walk memo)
    assert "(force ? '&force=1' : '')" in _JS
    # the dot state rides the payloads
    assert "j.b3_open === true || j.b3_open === false" in _JS


def test_the_v21157_subtab_url_and_round_pins():
    """[v2.1.15.7] the client-side contract of the round: the Evolução
    subtabs 📈 Curva / 🧮 Atribuição reach the URL (the user's ask:
    "make subtabs 📈 Curva, 🧮 Atribuição — URLs as well"), the popstate
    same-level repaint (F1 — Back across the LIVE subtab URLs left the
    DOM on the old pane), the ⭐ cards' position survival + session
    label, and the LIVE family's tall charts."""
    import re
    # the subtab slugs join the URL contract
    for slug in ("'evolucao-curva'", "'evolucao-atribuicao'"):
        assert slug in _JS
    # the perftab click pushes its slug (curva → the canonical bare
    # evolucao, the same convention the main pill bar uses)
    assert ("var slug = pt === 'attr' ? 'evolucao-atribuicao'" in _JS)
    # [v2.1.15.8] mistral F3 — the LIVE handoff keeps the CURRENT
    # subtab's slug (the bare evolucao-live push was lossy: a reload
    # from Anual landed on Diário)
    assert ("(st.liveTab === 'anual' ? 'evolucao-live-anual'" in _JS)
    assert ("st.liveTab === 'mensal' ? 'evolucao-live-mensal'" in _JS)
    # readView arms the perf sub for the new slugs
    assert "root.setAttribute('data-perfsub', 'attr')" in _JS
    assert "root.setAttribute('data-perfsub', 'curva')" in _JS
    # F1 — the same-level popstate repaint (prevPerf captured BEFORE
    # the state arms, loadPerf() when the popped selection differs)
    assert "var prevPerf = st.perfTab || 'curva';" in _JS
    assert ("else if (vid === 'perf' && wantPerf &&" in _JS)
    assert "(prevPerf !== wantPerf ||" in _JS
    # the LIVE family's tall chart box (+50%: 300→450px desktop,
    # 240→360px mobile)
    assert "cart-chart-box--live" in _JS
    assert ".cart-chart-box--live { height: 450px; }" in _CSS
    assert ".cart-chart-box--live { height: 360px; }" in _CSS
    # the ⭐ cards keep their grid POSITION through a settings rebuild
    # (the missing stars counter — openai #5) and name their session on
    # a fully-EOD book (deepseek #4)
    assert "{ macro: 0, ticker: 0, ranking: 0, alert: 0, star: 0 }" in _JS
    assert "valEsc(card.gain_lbl || 'hoje')" in _JS


def test_the_v21158_round_pins():
    """[v2.1.15.8] the client-side contract of the round: the Opções
    Histórico's corrected asks (the plain Data column — the .7 counts
    fold removed; the Nº Calls green / Nº Puts red {cls} value cells;
    the right-aligned Banda ±2σ band cell), the Proventos Histórico's
    source pills (mistral's v2.1.7 review — the roadmap's "Source
    filter on the company Histórico"), and the LIVE handoff's
    subtab-keeping push.
    [v2.1.15.9] the band reads ONE nowrap line now (the .8 two-div
    fold + overflow-wrap absorbed the whole 9-column squeeze) and
    the count cells read CENTERED ({center: true})."""
    # the BAND cell — op-band-cell renders the ONE right-aligned
    # nowrap line ("UB · LB", joined with " · ")
    assert "cell.band" in _JS
    assert "op-band-cell" in _JS
    assert ".val-table td.op-band-cell" in _CSS
    assert "white-space: nowrap" in _CSS.split(
        ".val-table td.op-band-cell")[1]
    assert "overflow-wrap: anywhere" not in _CSS.split(
        ".val-table td.op-band-cell")[1].split("}")[0]
    # [v2.1.15.9] the ONE-LINE join — the band list renders a single
    # span joined with " · " (no per-line divs)
    assert "join(' · ')" in _JS
    # [v2.1.15.9] the CENTERED count columns — the {center: true}
    # contract: td.val-ctr under th-ctr
    assert "var ctrCols = {};" in _JS
    assert "cell.center ? 'val-ctr' : 'val-val'" in _JS
    assert "td.val-ctr" in _CSS
    # the CLS value cells — the colored-span contract with the
    # safe-vocabulary guard (the .7 opcounts branch is GONE; the
    # delta branch keeps its own data-sort-value writer)
    assert "cell.opcounts" not in _JS
    assert "/^[a-zA-Z0-9 _-]+$/.test(String(cell.cls))" in _JS
    # the SOURCE pills — data-prov-source + the filter + the label
    assert "data-prov-source" in _JS
    assert "(e.source || 'b3') !== st.source" in _JS
    assert "data.source_counts" in _JS
    assert "prov-source-label" in _JS and ".prov-source-label" in _CSS
    # the source pills ride only when BOTH sources have rows
    assert "if (sc.b3 && sc.ddm)" in _JS
    # the state carries the source (both the saved-sort and default
    # paths)
    assert "source: 'all'" in _JS


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.0] THE EVOLUÇÃO-ALIGN + FEES-UI + CONTRACT-TYPE-SAFETY ROUND — the
# frontend pins (each new surface + the two cascade fixes the round
# shipped).
# ══════════════════════════════════════════════════════════════════════════


def test_v220_the_two_cascade_fixes():
    """(1) The collapsed-section scroll that never was: .val-cat's
    `overflow: hidden` (rounded corners) declared later at the same
    specificity silently beat .val-collapse's `overflow-x: auto` — the
    Banda column CLIPPED instead of scrolling (the .9 fix defeated by
    cascade order). (2) The phantom dialog scrollbar: the hidden 📅
    twin input inherited `width: 100%` from .cart-field's input rule
    and poked 59px out of the dialog."""
    css = APP_CSS.read_text(encoding="utf-8")
    # (1) the doubled-class override wins the cascade
    assert ".val-cat.val-collapse { overflow: auto hidden; }" in css
    # (2) the zero-sized date twin outranks the width:100% rule
    assert (".cart-field input[type=\"date\"].cart-date-pick," in css
            or ".cart-field input[type=\"date\"].cart-date-pick" in css)
    assert "min-width: 0;" in css


def test_v220_the_renderer_tooltip_keeps_alignment():
    """G1 — a tooltip alone must not fold a numeric cell into the
    left-aligned rf-lines-cell detail treatment: the fold test now
    requires the cell's own lines/analysis shape, and the plain
    tooltip branch renders the alignment class + the title on ANY
    column."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "cell.lines || cell.analysis" in js
    # the Array.isArray guards (F2-B/F2-C client halves)
    assert "Array.isArray(cell.lines)" in js
    assert "Array.isArray(cell.band)" in js
    # the relative-link anchor (F3): same-origin links stay SAME-TAB
    # (the _blank/noopener attrs ride only the http(s) branch)
    assert "_isExt ? ' target=\"_blank\" rel=\"noopener\"' : ''" in js


def test_v220_the_fees_subtab_surface():
    """The 💸 Taxas subtab: the pill, the pane, the loader/renderer
    pair (contract-first — valKpisHtml + valSectionsHtml + the empty
    envelopes), the URL slug and the lazy join."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "'evolucao-taxas': 'perf'" in js
    assert "pill('taxas', '💸 Taxas'" in js
    assert 'id="cart-perf-taxas"' in js
    assert "function loadPerfTaxas()" in js
    assert "function renderPerfTaxas(j)" in js
    assert "api('GET', '/fees?scope='" in js
    assert "if (tab === 'taxas') { loadPerfTaxas(); return; }" in js


def test_v220_the_user_level_caixa_surface():
    """The user-level 💰 Caixa: the tab, the pane, the target-box
    parameterization and the per-account Conta column."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "{ key: 'caixa', label: '💰 Caixa'" in js
    assert 'id="cart-user-caixa"' in js
    assert "loadCaixa('cart-user-caixa')" in js
    assert "st.caixaBox" in js
    # the mov table's account column at the user scope
    assert "_userScope ? '<th>Conta</th>' : ''" in js


def test_v220_the_darf_two_step_confirm():
    """The DARF toggle's marking direction asks first — the confirm
    names the codes + values + vencimento; unmarking stays one click
    (the toggle is its own undo, the mis-click risk is the false
    PAID)."""
    js = APP_JS.read_text(encoding="utf-8")
    assert 'data-ir-sum=' in js
    assert "window.confirm(" in js
    assert "Marcar este mês como PAGO no registro do app?" in js


def test_v220_the_company_live_quote():
    """The company page's header quote polls the live overlay every
    60s (the same /price read the tx form uses) — the 🟢 "Agora" label
    only while the quote row says live, the synced close otherwise."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "function armCompanyLiveQuote(ticker)" in js
    assert "armCompanyLiveQuote(ticker);" in js
    assert "Último Fechamento" in js
    assert "if (j.live && j.price != null)" in js


def test_v220_the_yellow_zero_crossing_client_half():
    """The signLine segment callback reads BOTH endpoints — the
    crossing segment paints the signCross amber (the fluxo por
    investidor ask)."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "_sc = d.signCross || '#eab308'" in js
    assert "ctx.p0.parsed" in js


def test_v220_heat_null_and_warn_tint():
    """The hatched s.d. heat cell (None vs 0,00) and the underfunded
    recurrence row's warning tint."""
    css = APP_CSS.read_text(encoding="utf-8")
    assert "td.val-heat.heat-null" in css
    assert "repeating-linear-gradient" in css
    assert ".cart-row-warn {" in css
    assert "color-mix(in srgb, var(--color-warning) 9%, transparent)" in css


def test_v220_the_cache_bust_bump():
    """The pin rides the CURRENT bump — [v2.2.0.9] v=156 (the
    RACE-FENCES + GRID-SMOOTHNESS + TICKER round: the PageGrids race
    fixes, the ➕ Transação panel section, the Ticker tab)."""
    base = _BASE
    # [v2.2.0.9] css rides v=159 — the CSS-only mid-round bumps
    # (v157 rail guard, v158 sticky twin, v159 ID-selector rewrite)
    assert 'app.css?v=159' in base
    assert 'app.js?v=156' in base
