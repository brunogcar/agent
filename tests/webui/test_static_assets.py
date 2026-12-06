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
APP_JS = REPO / "webui" / "static" / "js" / "app.js"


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
    assert "app.js?v=131" in _BASE
    assert "app.css?v=131" in _BASE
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
    # the still-open items survive
    for item in ("Agent chat tab", "Deferred / Out of Scope",
                 "i18n honesty pass"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
        # [v2.1.5] "Grid Painel polish" SHIPPED (touch drag +
        # restaurar padrão + undo/copy/paste + ✕ hide) — the pin
        # moves to a genuinely-open grid item. [v2.1.7] the title reads
        # ENGLISH like every other roadmap label.
        assert "Layouts per breakpoint" in _ROADMAP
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
    assert "app.js?v=131" in base and "app.css?v=131" in base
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
    ascending chart's slice (up to an empty chart). ``var end;`` rides
    the declaration block now."""
    src = APP_JS.read_text(encoding="utf-8")
    i = src.index("window.valChartRange = function(btn) {")
    block = src[i:i + 2000]
    assert "var start = 0;" in block
    assert "var end;" in block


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
    # (5) the detail columns' tooltips render (ci > 0)
    assert "if (ci > 0 && tip) {" in src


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
    # (2) the current asset-version pin
    assert "app.js?v=131" in base and "app.css?v=131" in base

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
    assert 'id="cart-tx-repeat-bday"' in carteira
    assert 'id="cart-fund-repeat-bday"' in carteira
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
