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

from tests.webui.js_bundle import (
    JS_BUNDLE_VERSION, JS_MODULES, WEBUI_JS,
)
from pathlib import Path
import re

from tests.webui.conftest import REPO

APP_CSS = REPO / "webui" / "static" / "css" / "app.css"
TPL = REPO / "webui" / "templates"
_JS = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    # [v2.2.0.13] v=160 (JS) · v=163 (CSS) — the SIM-DEEPEN +
    # GOAL-TONES + SIM-WIDGET + REVIEW-5 round.
    # [v2.2.1.2] v=163 (JS) · v=166 (CSS) — the EXTRA-COMPACT +
    # (v2.2.1.1 was v=162/v=165 — the EXTRA-REAL-DATA +
    # EXTRA-TICKER-FAMILY + SIM-PER-ACCOUNT + REVIEW-6 round.
    # [v2.2.1.3] v=164 (JS) · v=167 (CSS) — the WATCH-ON-CARTEIRA +
    # SIM-FIX + TERMO/AFTER-HOURS + INDICATOR-GROUPS round.
    # [v2.2.1.8] v=169 (JS) · v=172 (CSS) — the TAB-BAR-RETIRE +
    # CART-PILL-UNIFY + SCOPED-RISCO round.
    # [v2.2.2.6] v=192 (JS) · v=190 (CSS) — the FIT/CENTER + BRASÍLIA-BOUND round.
    # COLUMN-SPLIT + NEWEST-FIRST + SPINOFF-CLOSURE round.
    assert "00-bootstrap.js?v=192" in _BASE
    assert "app.css?v=190" in _BASE
    assert "v1.28.4" in _BASE



# ── [v2.2.2.2] THE APP.JS SPLIT — Phase 1.5's first installment ──────────────
# (docs/webui/SPINOFF.md §13): the one 31,039-line file is NINE ordered
# plain <script> modules now. The browser's load order IS the semantics
# (top-level const/let/hoisted functions shared through the global
# lexical scope), and the tests read the SAME bundle (js_bundle.py —
# derived from base.html's own script order, never a hand-maintained
# list). The class pins the discipline, not just today's shape.

class TestTheV2222AppJsSplit:
    """The split's four contracts: the ordered family, the standalone
    syntax validity of every module (each boundary is statement-safe),
    the bundle-is-the-whole-client, and the helper-stays-derived."""

    def test_base_html_loads_the_nine_modules_in_order(self):
        base = _BASE
        tags = re.findall(
            r'<script src="(/static/js/modules/[^"]+)"></script>', base)
        names = [t.split("?")[0].rsplit("/", 1)[1] for t in tags]
        assert names == [
            "00-bootstrap.js", "10-flight-charts.js",
            "20-company-charts.js", "30-ticker-tools.js",
            "40-sim-widgets.js", "50-grid-system.js",
            "60-alerts-global.js", "70-carteira-page.js",
            "80-settings-boot.js"]
        # ONE shared cache-bust version across the family (bumped this
        # round — the old 186 was the monolith's)
        versions = {t.split("?v=")[1] for t in tags}
        assert versions == {JS_BUNDLE_VERSION}
        assert JS_BUNDLE_VERSION == "192"
        # the monolith is retired: no tag, no file
        assert 'src="/static/js/app.js' not in base
        assert not (REPO / "webui" / "static" / "js" / "app.js").exists()

    def test_every_module_is_standalone_syntax_valid(self):
        """node --check per module — each split boundary is
        statement-safe (a cut inside a function would fail exactly
        here). The bundle concatenation is checked too (the whole
        client is one valid program)."""
        import shutil, subprocess, tempfile, os
        node = shutil.which("node")
        if not node:
            pytest.skip("node not available")
        for mod in JS_MODULES:
            r = subprocess.run([node, "--check", str(mod)],
                               capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, (mod.name, r.stderr[:300])
        with tempfile.NamedTemporaryFile(
                "w", suffix=".js", delete=False,
                encoding="utf-8") as f:
            f.write(WEBUI_JS)
            path = f.name
        try:
            r = subprocess.run([node, "--check", path],
                               capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(path)
        assert r.returncode == 0, r.stderr[:300]

    def test_the_bundle_is_the_whole_client(self):
        """The concatenation (the browser's own order) carries the
        app's anchors — the boot call, the page initializers, the
        chart lifecycle — the single-file content rides whole, and it
        is EXACTLY what js_bundle serves (the read-side contract)."""
        js = WEBUI_JS
        for anchor in ("function initCarteiraPage()",
                       "function renderValChart(",
                       "function initSidePanel()",
                       "initApp();"):
            assert anchor in js, anchor
        assert js == "".join(
            p.read_text(encoding="utf-8") for p in JS_MODULES)

    def test_the_modules_dir_carries_only_the_family(self):
        """No stray files in the modules dir (the family is the whole
        client — no half-edited leftovers), and every module ends with
        a newline (the byte-exact concatenation contract)."""
        mods_dir = REPO / "webui" / "static" / "js" / "modules"
        on_disk = sorted(p.name for p in mods_dir.glob("*"))
        assert on_disk == sorted(p.name for p in JS_MODULES)
        for p in JS_MODULES:
            src = p.read_text(encoding="utf-8")
            assert src.strip(), p.name
            assert src.endswith("\n"), p.name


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
                 "DRIP"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
    # [v2.2.1.16] SIXTEEN items shipped whole (the DPA-cut + radar
    # cards, the Diário dividend credit, the canonical snapshot, the
    # Proventos × DPA unification, the ratios paths, the stock-future/
    # rights/receipts/warrants reads, the five [dados] pipeline
    # items) — they left for the CHANGELOG like the baseline before
    # them; the [tickers] ranking-cards item stays 🔔 (its reads
    # shipped; the twin render is an app.js round).
    for gone in ("The Diário walk",
                 "DPA-cut flag on held tickers",
                 "Radar de resultados e surpresas",
                 "One canonical valuation snapshot",
                 "Proventos × DPA engine unification",
                 "CompanyService.ratios vs ValuationService",
                 "Stock Future — the market read",
                 "Rights — the theoretical value",
                 "Batched engine-cache writes per scope",
                 "Fingerprint memo per SOURCE",
                 "The DFP `moeda` currency guard"):
        assert gone not in _ROADMAP, f"{gone} shipped at v2.2.1.16 — CHANGELOG"
    assert "The Extra family's ranking cards" in _ROADMAP
    # [v2.2.1.15] the TRUE 21-MARKET-SESSION BASELINE left the roadmap
    # (SHIPPED — v2.2.1.14 built the calendar; v2.2.1.15 closed the
    # no-cutoff/stale-quote/Brasília edges); it lives in the CHANGELOG.
    assert "True 21-market-session baseline" not in _ROADMAP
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
    # [v2.2.1.5] the Caixa audit pair shipped (the roadmap's [caixa]
    # section records the closure; the CHANGELOG owns the detail).
    for gone in ("Cash ledger audit-trail UI",
                 "Cash-balance sparkline"):
        assert gone not in _ROADMAP, f"{gone} shipped at v2.2.1.5 — CHANGELOG"
    # [v2.2.0.1] the RESTORE: the v2.2.0 cut dropped the user's
    # curated backlog (210 → 79 lines); the full set is back — the
    # receipts the .6 categories note named.
    # [v2.2.1.5] the two Caixa items SHIPPED (the implicit-fill
    # drill-down + the saldo sparkline — see the CHANGELOG): they left
    # the survive list and joined the shipped set.
    # [v2.2.1.15] the True 21-market-session baseline SHIPPED
    # (v2.2.1.14's calendar + v2.2.1.15's no-cutoff/stale-quote/
    # Brasília edges) — it left the roadmap for the CHANGELOG.
    for item in ("Digest: event-ID tracking",
                 "Dividend payback",
                 "IRPF export",
                 "Color-scheme expansion",
                 "i18n honesty pass",
                 "The 🎯 Meta feature, retried",
                 "Rank evolution: relative-move measure",
                 "Fluxo: per-investor coverage disclosure",
                 "Câmbio family",
                 "the mobile tabbed view",
                 "Multiple themes",
                 "Keyboard shortcuts",
                 "Agent chat tab",
                 "Task history"):
        assert item in _ROADMAP, f"{item} lost from the roadmap"
    # [v2.2.1.16] the DPA-cut flag, the Radar de resultados and the
    # unit-composition residual SHIPPED this round — they left for the
    # CHANGELOG (the shipped set above names them).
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
    src = WEBUI_JS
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
    # [v2.2.1.2] the pins ride the CURRENT bumps (js v=163; css v=166)
    assert "00-bootstrap.js?v=192" in base and "app.css?v=190" in base
    assert "v1.28.6" in base


def test_templates_render_pills():
    """The Identificação table ships the ISIN pill; the identity card
    ships the ticker pill; the Insiders nav gains Por Ativo."""
    visao = (REPO / "webui" / "templates" / "partials" / "tab_visao_geral.html").read_text(encoding="utf-8")
    assert "header.isin_color" in visao and "v-pill" in visao
    identity = (REPO / "webui" / "templates" / "partials" / "identity_card.html").read_text(encoding="utf-8")
    assert "header.ticker_color" in identity and "v-pill-lg" in identity
    # [v2.2.2.2] openai's LOW — the empty-legal-name edge: the trade
    # name is the FALLBACK (never a leading "· " separator line), and
    # the join rides ONLY when both exist and differ
    assert "elif header.trade_name" in identity
    assert "header.name and header.trade_name" in identity.replace(
        "{% if header.name %}\n          {% if", "header.name and header.trade_name")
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
    js = WEBUI_JS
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
    src = WEBUI_JS
    assert ("root.querySelectorAll('input[data-key], select[data-key], "
            "textarea[data-key]')") in src
    # the old selector must be gone from the wire() block
    assert "root.querySelectorAll('[data-key]')" not in src


def test_carteira_views_map_includes_caixa_and_agenda():
    """[v2.0.10] The user's "Carteira and Agenda dont display anything":
    the v2.0.9 views map never listed cart-caixa/cart-agenda, so the
    click handler left them hidden (openai's 1.1)."""
    src = WEBUI_JS
    assert "caixa: 'cart-caixa', agenda: 'cart-agenda'" in src


def test_lazy_loaders_carry_flight_tokens():
    """[v2.0.11] openai 1.7: loadTxs/loadProventos/loadNotas gain the
    generation + captured-context checks the Caixa/Agenda/Perf loaders
    already had — a stale response can no longer overwrite the current
    pane."""
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    src = WEBUI_JS
    assert "if (state.values[k] !== patch[k]) newer[k] = state.values[k];" in src
    assert "if (state.values[k] === patch[k]) delete state.dirty[k];" in src
    assert "Object.assign({}, res.j.values, newer)" in src


def test_price_autofetch_guards_stale_responses():
    """[v2.0.11] openai 1.4: the autofetch sequence invalidates on every
    call (even the early returns), the response re-checks the captured
    (ticker, date), and the auto-fill only writes over an EMPTY field."""
    src = WEBUI_JS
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
    src = WEBUI_JS
    assert "if (forcedAll && !window.confirm(" in src
    assert "Forçar sincronização: baixar TODAS as fontes agora" in src


def test_recurrence_edit_button_and_modal_wiring():
    """[v2.0.11] mistral O2: the ✏️ button opens the SAME modal
    pre-filled (editRecurrence) and the save branches PUT /recurrences
    when editing — the hint's "edite na aba 📅 Agenda" is honest."""
    src = WEBUI_JS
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
    src = WEBUI_JS
    assert "'<th class=\"th-num\">Período</th></tr></thead><tbody>'" in src


def test_agenda_tipo_badges_ride_the_palette():
    """[v2.0.11] the user's ask: the Agenda's ticker + Tipo columns wear
    the schemes — tkPillHtml on the ticker, the provTypeBadge pastel on
    the Tipo (the palette rides the payload)."""
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    # block is gone ([v2.2.0.12] the user/users import twin left the
    # header TOO — the button lives ONLY in the account level's view
    # bar now, "it will show only on each individual carteira")
    actions = src[src.index("function renderActions() {"):
                  src.index("function renderCrumbs() {")]
    assert "data-act=\"tx\"" not in actions
    assert "data-act=\"import\"" not in actions
    assert "data-act=\"import-sheet\"" not in actions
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
    # [v2.2.1.5] THE SPLIT — the pointer LEFT the Financeiro Visão
    # Geral pane (the user's ask: "we have a tab for that"); the
    # deep link lives on the subtab nav itself (the template's own
    # link — the pane no longer repeats it).
    tpl = (REPO / "webui" / "templates" / "partials" /
           "tab_financials.html").read_text(encoding="utf-8")
    assert "/financeiro/red-flags" in tpl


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
    src = WEBUI_JS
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
    src = WEBUI_JS
    base = (REPO / "webui" / "templates" / "base.html").read_text(
        encoding="utf-8")
    # (1) the link rides the interceptor's own selector
    # [v2.2.1.5] THE SPLIT — the Red Flags subtab link lives on the
    # template's subtab nav (data-nav-sub + the deep-link href); the
    # Visão Geral pane's own pointer is gone (the user's ask).
    tpl = (REPO / "webui" / "templates" / "partials" /
           "tab_financials.html").read_text(encoding="utf-8")
    assert 'data-nav-sub="red_flags"' in tpl
    assert "/financeiro/red-flags" in tpl   # the href stays a deep link
    # (2) the current asset-version pins ([v2.2.1.5] — js v=166;
    # css v=169)
    assert "00-bootstrap.js?v=192" in base and "app.css?v=190" in base

def test_v2020_client_contracts_present():
    """[v2.0.20] The round's client contracts: (1) the ⭐ table's
    sortable/draggable headers (data-wcol + the sort/drag wiring); (2)
    the ticker cards' 2×2 bottom grid (Mín 52 | Volume / Máx 52 |
    Negócios); (3) the ranking ratio floor (--home-rank-h); (4) the
    IR signed cells + the class_years block; (5) the DY chip's font
    reads the band color; (6) the 💾 download glyph."""
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    # [v2.2.1.12] the 💼 Carteira family — the per-family section
    # builder (_hmFamilySec) owns the TWO alert-family lists (ports +
    # alerts) off ONE flat st.alerts.
    assert "function syncLayoutFromLists()" in src
    assert "var _hmFamilySec = function(opts)" in src
    assert "data-hm-list=\"" in src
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
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    src = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    """[v2.2.1.7] THE TAB BAR RETIRED (the user's ask: the ☰ Menu
    drawer IS the primary navigation — the header's second bar said
    the same six pages twice). The shell now renders: NO .main-tabs
    nav, the drawer's own .left-drawer-nav with the six primary links
    (the active one server-flagged with .active + aria-current), and
    the drawer links carry data-title (syncMainTabs' <title> source —
    the attribute the retired .main-tab used to wear)."""
    r = client.get("/webui/")
    assert r.status_code == 200
    # the bar is GONE (no second row of the same six pages)
    assert '<nav class="main-tabs"' not in r.text
    assert 'class="main-tab' not in r.text
    # the drawer carries the navigation
    assert '<nav class="left-drawer-nav"' in r.text
    assert 'class="left-drawer-link active"' in r.text
    assert 'aria-current="page"' in r.text
    assert 'data-title="' in r.text


def test_company_tabs_tablist_roles(client):
    """The company tab bar carries the same contract (role=tablist +
    role=tab + aria-selected on the 12 tabs — counted INSIDE the
    company nav: the base shell's main tabs wear the same roles).
    [v2.2.1.1] 11 → 12: the Extra tab now renders under the FAIL-OPEN
    capability read too (the client fixture's EMPTY data root — a
    missing instruments DB is 'unavailable', never 'no data'; the
    v2.2.1.0 fail-closed read hid it, deepseek #1 / openai P1)."""
    r = client.get("/webui/company/PETR4/valuation")
    assert r.status_code == 200
    m = re.search(r'<nav class="company-tabs" role="tablist".*?</nav>',
                  r.text, re.S)
    assert m, "the company tab bar must be a role=tablist nav"
    assert m.group(0).count('role="tab"') == 12
    assert 'aria-selected="true"' in m.group(0)


def test_tablist_keyboard_and_sync(client):
    """The JS half: the roving ←/→/Home/End listener, the subtab-nav
    boot pass, and the aria-selected sync riding every ACTIVE toggle
    (syncMainTabs, syncCompanyTabs, _syncSubActive, applyMercadoState)."""
    js = WEBUI_JS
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
    [v2.2.1.4] the pin rides the CURRENT bump — v=165 (the
    FINANCEIRO-PERF + SIM-CONCURRENCY + EXTRA-ON-TICKERS +
    EXTRA-CHARTS round)."""
    base = (TPL / "base.html").read_text(encoding="utf-8")
    # [v2.2.1.13] js v=177 / css v=176 (the SIGNED-BASIS + HONEST
    # WIDGETS + COPY-BUTTON round)
    assert "app.css?v=190" in base
    assert "00-bootstrap.js?v=192" in base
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
    # 240→360px mobile). [v2.2.0.11] the box retired for the COMPANY
    # chart style (title inside the .chart-section card); the height
    # contract rides .live-chart-container now, the bare box class
    # staying for the Curva/planilha charts.
    assert ".live-chart-container { height: 450px; }" in _CSS
    assert ".live-chart-container { height: 360px; }" in _CSS
    assert "live-chart-section" in _JS
    assert 'reg-title\"' + "" in _JS or "reg-title" in _JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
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
    js = WEBUI_JS
    assert 'data-ir-sum=' in js
    assert "window.confirm(" in js
    assert "Marcar este mês como PAGO no registro do app?" in js


def test_v220_the_company_live_quote():
    """The company page's header quote polls the live overlay every
    60s (the same /price read the tx form uses) — the 🟢 "Agora" label
    only while the quote row says live, the synced close otherwise."""
    js = WEBUI_JS
    assert "function armCompanyLiveQuote(ticker)" in js
    assert "armCompanyLiveQuote(ticker);" in js
    assert "Último Fechamento" in js
    assert "if (j.live && j.price != null)" in js


def test_v220_the_yellow_zero_crossing_client_half():
    """The signLine segment callback reads BOTH endpoints — the
    crossing segment paints the signCross amber (the fluxo por
    investidor ask)."""
    js = WEBUI_JS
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
    """The pin rides the CURRENT bump — [v2.2.1.3] v=164 (the
    WATCH-ON-CARTEIRA + SIM-FIX + TERMO/AFTER-HOURS +
    INDICATOR-GROUPS round: the ⭐ table below the Carteira's grids,
    the 🧱 Colunas manager, the sim widget's double-prefix fix, the
    🧮 Termo + 🌙 After Hours subtabs, the indicator groups)."""
    base = _BASE
    # [v2.2.1.3] css rides v=167
    assert 'app.css?v=190' in base
    assert '00-bootstrap.js?v=192' in base



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the side-panel + light-ramp + dias-scale round's panel shell
# (was tests/webui/test_v2203_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# B — THE SIDE PANEL (the SD.Next-style right drawer)
# ══════════════════════════════════════════════════════════════════════════

class TestSidePanelShell:
    """The ⚙️ door in the topbar (the old 📜 position) + the four
    sections + the shared builders — the static contract the panel
    rides (the behavior is client-side; these pins keep the shell
    honest against accidental template/JS drift)."""

    def test_the_topbar_door_and_the_four_sections(self):
        with open("webui/templates/base.html", encoding="utf-8") as _fh:
            base = _fh.read()
        # the ⚙️ door replaced the 📜 button (the badge rides it)
        assert 'id="sidepanel-toggle"' in base
        assert "⚙️\n" in base
        # the four sections + the rail
        assert 'id="side-panel"' in base
        assert 'data-sp-sec="sync"' in base
        assert 'data-sp-sec="global"' in base
        assert 'data-sp-sec="manage"' in base
        assert 'data-sp-sec="log"' in base
        assert 'id="sp-sec-sync"' in base
        assert 'id="sp-sec-global"' in base
        assert 'id="sp-sec-manage"' in base
        assert 'id="sp-sec-log"' in base
        # the log drawer's ids MOVED IN (initSyslogDrawer keeps them)
        assert 'id="syslog-list"' in base
        assert 'id="syslog-filters"' in base
        # the OLD standalone drawer is gone
        assert 'id="syslog-drawer"' not in base
        assert 'id="syslog-toggle"' not in base

    def test_the_panel_owns_its_boot_in_the_js(self):
        js = WEBUI_JS
        assert "function initSidePanel()" in js
        assert "initSidePanel();" in js
        # the syslog feed degrades to poll (its activation hooks)
        assert "_syslogFeed" in js
        assert "window._sidePanel" in js
        # the manage dual-body: the delegated [data-hm-body] guard
        assert "_inHmBody" in js
        assert "[data-hm-body]" in js
        # the shared settings vocabulary — ONE copy, two chrome modes
        assert "_settingsControlHtml" in js
        assert "_settingsRowHtml" in js
        assert "_wireRulesEditor" in js

    def test_the_modal_body_joins_the_dual_render(self):
        """[v2.2.0.7] the manager's dual-body collapsed to ONE body —
        the side panel's #sp-manage-body (the modal is retired; the
        🔧 button + every data-hm-open door call
        window.__spOpen('manage'))."""
        with open("webui/templates/pages/dashboard.html",
                  encoding="utf-8") as _fh:
            dash = _fh.read()
        with open("webui/templates/base.html", encoding="utf-8") as _fh:
            base = _fh.read()
        # the panel body carries the dual-render contract alone now
        assert 'id="sp-manage-body"' in base
        assert 'data-hm-body' in base
        assert 'id="home-manage-modal"' not in dash



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the panel-widen round's panel pins + deepseek's verify list
# (was tests/webui/test_v2204_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestPanelShellPins:
    """U1 width · U3 toolbar · U4 stacked rows · the inert drawer
    (openai F5) · the ESC modal guard (mistral F4) · the sync hint
    count (mistral F3) · the settings stale-sync (openai F6) · the
    lazy-boot retry (openai F7) · the SSE poll fallback (openai F10)."""

    def test_u1_the_panel_is_1_2x_wider(self):
        with open("webui/static/css/app.css", encoding="utf-8") as _fh:
            css = _fh.read()
        # [v2.2.1.3] +20% de largura (the user's ask): 648 → 778px
        # (the v2.2.0.4 1,2× was 540 → 648 — the old pins stay gone)
        assert "width: min(778px, 100vw);" in css
        assert "width: min(648px, 100vw);" not in css
        assert "width: min(540px, 100vw);" not in css

    def test_u3_the_manage_toolbar_is_back_on_the_panel(self):
        with open("webui/static/css/app.css", encoding="utf-8") as _fh:
            css = _fh.read()
        # the v2.2.0.3 hide rule is GONE
        assert "#sp-manage-body .hm-toolbar { display: none; }" not in css
        js = WEBUI_JS
        # the four data-hm-tool actions still render (the shared body)
        assert 'data-hm-tool="reset"' in js
        assert 'data-hm-tool="undo"' in js
        assert 'data-hm-tool="copy"' in js
        assert 'data-hm-tool="paste"' in js

    def test_u4_the_panel_settings_rows_stack(self):
        with open("webui/static/css/app.css", encoding="utf-8") as _fh:
            css = _fh.read()
        # [v2.2.1.9] the stacking rule covers BOTH settings bodies
        # (🛠️ Global + the 🌐 market tab's own #sp-market-body — the
        # one-word-per-line report was the market tab missing it)
        assert "#sp-settings-root .setting-row," in css
        assert "#sp-market-body .setting-row {" in css
        assert "flex-direction: column" in css
        assert ("#sp-settings-root .rules-editor," in css
                and "#sp-market-body .rules-editor { max-width: none; }"
                in css)

    def test_u2_the_diagnostics_tab_on_sync(self):
        with open("webui/templates/base.html", encoding="utf-8") as _fh:
            base = _fh.read()
        assert 'id="sp-sync-subsecs"' in base
        assert 'data-sync-view="fontes"' in base
        assert 'data-sync-view="diag"' in base
        assert 'id="sp-preflight-holder"' in base
        assert 'data-preflight-root' in base
        js = WEBUI_JS
        assert "loadPreflight" in js
        assert "/api/webui/preflight/panel" in js
        # the sync page's own host is root-scoped too
        with open("webui/templates/pages/sync.html", encoding="utf-8") as _fh:
            sync = _fh.read()
        assert 'id="preflight-panel" data-preflight-root' in sync

    def test_the_rerun_is_root_scoped(self):
        js = WEBUI_JS
        assert "rerun.closest('[data-preflight-root]')" in js

    def test_openai_f1_one_manager_one_boot(self):
        js = WEBUI_JS
        assert "if (initHomeManage._booted) {" in js
        assert "initHomeManage._panelRender" in js
        # the old bypass guard is gone
        assert "initHomeManage._booted && !fromPanel" not in js

    def test_openai_f2_no_duplicate_ids_in_the_dual_body(self):
        js = WEBUI_JS
        assert 'id="hm-kpi-input"' not in js
        assert 'id="hm-kpi-add"' not in js
        assert 'id="hm-watch-input"' not in js
        assert 'id="hm-watch-add"' not in js
        # the data-attribute vocabulary + the body-scoped lookups
        assert 'data-hm-add="kpi"' in js
        assert 'data-hm-add="watch"' in js
        assert "_addBody.querySelector('.hm-kpi-input')" in js
        assert "_addBody.querySelector('.hm-watch-input')" in js

    def test_openai_f5_the_closed_panel_is_inert(self):
        js = WEBUI_JS
        assert "setPanelInert" in js
        assert "panel.inert = true" in js
        assert "panel.inert = false" in js
        assert 'panel.setAttribute(\'aria-hidden\', \'true\')' in js
        # the focus trap while open
        assert "e.key === 'Tab' && window._sidePanel.open" in js
        # the focus MOVES IN on open
        assert "closeBtn.focus()" in js

    def test_mistral_f4_the_esc_modal_guard(self):
        js = WEBUI_JS
        assert "document.querySelector('dialog[open]')" in js

    def test_mistral_f3_the_sync_hint_excludes_the_note_row(self):
        js = WEBUI_JS
        assert "'.sync-table tbody tr[data-source]:not(.sync-row-note)')" in js

    def test_openai_f6_the_settings_stale_sync(self):
        js = WEBUI_JS
        assert "window.__settingsRev" in js
        assert "webui:settings-saved" in js
        assert "bootGlobalSection._refresh" in js
        assert "bootGlobalSection._rev !== (window.__settingsRev || 0)" in js

    def test_mistral_f2_the_panel_save_applies_the_shell_keys(self):
        js = WEBUI_JS
        # the panel's savePatch carries the applied-reload block (the
        # page's own v2.0.9 block — searched INSIDE bootGlobalSection's
        # neighborhood: the panel's copy sits before the page's)
        assert "bootGlobalSection._rev = window.__settingsRev;" in js

    def test_openai_f7_the_lazy_boots_retry(self):
        js = WEBUI_JS
        assert 'data-sp-retry="sync"' in js
        assert 'data-sp-retry="diag"' in js
        assert 'data-sp-retry="global"' in js
        assert 'data-hm-retry-panel' in js

    def test_openai_f10_the_sse_fallback_keeps_polling(self):
        js = WEBUI_JS
        assert "typeof EventSource === 'undefined'" in js
        # the fallback STARTS the poll instead of returning
        assert "es = null;\n      startPolling();" in js

    def test_u6_the_default_range_bakes_at_mount(self):
        js = WEBUI_JS
        assert "_valRangeSlice" in js
        assert "data-range-default" in js
        # the stale-DB tail fallback (never a lone bar)
        assert "n - tail" in js

    def test_mistral_s1_the_home_clocks_read_brasilia(self):
        with open("webui/services/home.py", encoding="utf-8") as _fh:
            src = _fh.read()
        # the card-family clocks (agenda · pagamentos · cadência ·
        # digest — the ⭐ alvos seam RETIRED with the v2.2.1.8
        # unification: the card reads the alerts store, no clock)
        # migrated to the brazil_now seam — the count of imports
        # proves each spot carries its own seam.
        assert src.count("from webui.ports import brazil_now") >= 6
        # no BARE host-clock read remains OUTSIDE the except fallbacks:
        # every remaining date.today() sits inside an except block.
        import re
        bare = [m.start() for m in re.finditer(
            r"today = date\.today\(\)", src)]
        for pos in bare:
            window = src[max(0, pos - 90):pos]
            assert "except Exception:" in window, src[pos - 90:pos + 30]


# ══════════════════════════════════════════════════════════════════════════
# deepseek's verify list — the confirmed-clean pins
# ══════════════════════════════════════════════════════════════════════════

class TestDeepseekVerifyList:
    """deepseek 1 — val-warn IS whitelisted (the P/C traffic light's
    own cell); deepseek 4 — the light ramp rides its own anchors at
    the call sites."""

    def test_val_warn_is_whitelisted(self):
        from webui.adapters.contract import _CELL_CLS_VALUES
        assert "val-warn" in _CELL_CLS_VALUES

    def test_the_light_ramp_call_sites(self):
        from webui.services.options import (_HEAT_L_MIN, _HEAT_L_MAX,
                                            OptionsService)
        assert _HEAT_L_MIN == (0xF4, 0xCC, 0xCC)
        assert _HEAT_L_MAX == (0xD9, 0xEA, 0xD3)
        with open("webui/services/options.py", encoding="utf-8") as _fh:
            src = _fh.read()
        assert "ramp=(_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX)" in src



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the SGS-OData-ready round's doc/manifest pins
# (was tests/webui/test_v2205_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# T5 — the static pins (docs + manifest + changelog)
# ══════════════════════════════════════════════════════════════════════════

class TestStaticPins:

    def test_sgs_doc_carries_the_migration_and_the_21620_fix(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "data_sources" / "bcb" / "SGS.md").read_text(
                   encoding="utf-8")
        assert "46.468" in doc
        assert "sgspub/rest/odata" in doc
        assert "AGENT_SGS_TRANSPORT" in doc
        # the stale 24369 row never comes back (21620 replaced it in
        # v2.1.3; the doc table had missed the swap)
        assert "| 24369 |" not in doc
        assert "| 21620 |" in doc

    def test_architecture_doc_carries_the_transport_design(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "data_sources" / "bcb" / "sgs"
               / "ARCHITECTURE.md").read_text(encoding="utf-8")
        assert "dual-transport" in doc
        assert "suspect" in doc and "calendar-gated" in doc

    def test_roadmap_registers_the_odata_residuals(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "ROADMAP.md").read_text(encoding="utf-8")
        assert "OData cutover" in doc
        assert "OData catalog search in the UI" in doc

    def test_changelog_row_exists_and_stays_short(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "CHANGELOG.md").read_text(encoding="utf-8")
        row = next((ln for ln in doc.splitlines()
                    if ln.startswith("| **v2.2.0.5**")), "")
        assert row, "v2.2.0.5 row missing"
        assert len(row) < 500
        assert "SGS-ODATA-READY" in row

    def test_manifest_declares_both_transports(self):
        from data_sources.bcb.sgs import MANIFEST
        src = MANIFEST["source"]
        assert "OData" in src and "BCData" in src
        search = MANIFEST["modes"]["search"]
        assert "remote" in search["params"]
        assert any('"remote":true' in ex for ex in search["examples"])

    def test_preflight_doc_row_mentions_sys_sgs(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "ARCHITECTURE.md").read_text(
                   encoding="utf-8")
        assert "sys:sgs" in doc



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-hardening round's UI pins
# (was tests/webui/test_v2206_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the v2.2.0.6 UI pins (the static-asset contract) ─────────────────────

class TestV2206StaticPins:
    """The round's UI surfaces, pinned the way the other rounds pin
    theirs (source-text contracts — the regressions they prevent are
    the exact ones the rounds fixed)."""

    JS = WEBUI_JS
    CSS = (Path(__file__).resolve().parents[2] / "webui" / "static" /
           "css" / "app.css").read_text(encoding="utf-8")
    BASE = (Path(__file__).resolve().parents[2] / "webui" / "templates" /
            "base.html").read_text(encoding="utf-8")
    DASH = (Path(__file__).resolve().parents[2] / "webui" / "templates" /
            "pages" / "dashboard.html").read_text(encoding="utf-8")

    def test_the_page_grids_module(self):
        import re
        assert "var PageGrids = (function() {" in self.JS
        assert "PageGrids.init();" in self.JS
        # every carteira/macro/mercado/company/tools KPI row rides a
        # view key now (the renderers swap)
        # [v2.2.0.9] 'carteira:conta' is GONE — the user's ask: the five
        # summary KPIs display ONLY on the 👤 user page, the account
        # pages don't repeat them (renderAccountPage has no KPI row)
        for key in ("'carteira:usuario'",
                    "'carteira:caixa'", "'carteira:evolucao'",
                    "'carteira:taxas'", "'carteira:alocacao'",
                    "'carteira:atribuicao'", "'tools:backtest'",
                    "'tools:screener'", "'carteira:usuarios'",
                    "'carteira:contas'"):
            assert key in self.JS, f"view key {key} missing"
        assert "'carteira:conta'" not in self.JS
        # the subtab renderers key on the stable pane id
        assert "PageGrids.kpis(panel.id, data.kpis)" in self.JS
        # the grid CSS: same track feel as the Painel
        assert ".pg-grid" in self.CSS
        assert "grid-auto-rows: var(--pg-row, 38px)" in self.CSS
        # [v2.2.0.7] THE MANAGER IS A PANEL SECTION (the modal retired):
        # base.html ships #sp-sec-grids + the 🔧 opens window.__spOpen
        assert 'id="sp-sec-grids"' in self.BASE
        assert 'id="sp-grids-body"' in self.BASE
        assert 'data-sp-sec="grids"' in self.BASE
        assert "window.__spOpen" in self.JS
        assert "page-grid-modal" not in self.BASE
        # U1 — zero-based pack coords translate at the render boundary
        assert "(p.row + 1) + ' / span '" in self.JS
        assert "(p.col + 1) + ' / span '" in self.JS
        # U2 — the manager checkbox reads the hidden flag
        assert "!!e && !e.hidden" in self.JS
        # U5 — the ResizeObserver recalcs the columns
        assert "ResizeObserver" in self.JS
        # the live drag preview ([v2.2.0.8] the preview rides _live —
        # the direct _layouts write left with it; the snapshot stays
        # the dragstart capture. [v2.2.0.9] G3 — the preview carries
        # the gesture's gid: a commit/cancel answers only its own)
        assert "snapshot: snapshot" in self.JS
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        # [v2.2.0.8] THE 🔧 BUTTON INJECTION IS RETIRED — the 🧩 panel
        # tab is the only door (the old company/subtab/action hosts)
        assert "injectHeaderButton" not in self.JS
        assert "pg-manage-btn" not in self.JS
        assert "subtab-nav" in self.CSS

    def test_the_no_live_ring(self):
        assert ".live-dot.is-nolive" in self.CSS
        assert "Sem cotação ao vivo (Yahoo/TradingView)" in self.JS
        # the macro card wears the twin (SGS series are never live)
        assert "dado síncrono (BCB/fechamento)" in self.JS

    def test_the_global_rename_and_hidden_tabs(self):
        from webui.nav import TABS, default_tab_ids
        by_id = {t["id"]: t for t in TABS}
        assert by_id["settings"]["icon"] == "🛠️"
        assert "sync" not in default_tab_ids()
        assert "settings" not in default_tab_ids()
        # the ids stay in the catalog (stored ui.tabs may name them)
        assert "sync" in by_id and "settings" in by_id
        # the locale: the tab reads "Global", the panel keeps its own
        # name (⚙️ Configurações)
        import json
        for loc, tab, panel in (("pt-BR", "Global", "Configurações"),
                                ("en-US", "Global", "Settings")):
            d = json.loads((Path(__file__).resolve().parents[2] /
                            "webui" / "locales" / f"{loc}.json")
                           .read_text(encoding="utf-8"))
            assert d["nav"]["settings"] == tab
            assert d["nav"]["panel"] == panel
        # the old default upgrades away (a stored copy of the seven)
        import webui.services.settings as st
        assert "ui.tabs" in st._DEFAULT_UPGRADES
        # the panel title carries the ⚙️ emote
        assert "⚙️ {{ t('nav.panel') }}" in self.BASE

    def test_the_theme_and_language_selected_state(self):
        """[v2.2.1.7] THE 🎨/🌐 SWITCHERS LEFT THE TOPBAR
        (the user's ask: they live in ⚙️ Configurações → 🛠️ Global
        → Interface now). The header carries neither button; the
        settings SCHEMA owns the three cookie-backed entries
        (ui.theme · ui.accent · ui.locale — the theme options read
        the actual theme registry, so a dropped-in theme joins the
        list with no schema edit)."""
        # the header buttons are GONE
        assert '>🎨</button>' not in self.BASE
        assert '>🌐</button>' not in self.BASE
        assert 'class="theme-switcher"' not in self.BASE
        assert 'class="lang-switcher"' not in self.BASE
        # the settings schema carries the three (Interface section)
        from webui.services.settings import SCHEMA as _SCHEMA
        by_key = {s["key"]: s for s in _SCHEMA}
        for k in ("ui.theme", "ui.accent", "ui.locale"):
            assert k in by_key, f"{k} missing from the schema"
            assert by_key[k]["section"] == "Interface", (
                f"{k} must live in the Interface section")
        # no section named Aparência anymore (the entries moved up)
        assert "Aparência" not in {s["section"] for s in _SCHEMA}
        # the theme options read the real registry (dark + light ship)
        assert {o["value"] for o in by_key["ui.theme"]["options"]} == {
            "dark", "light"}
        # the ⚙️ panel door stays (the settings' only surface)
        assert 'id="sidepanel-toggle"' in self.BASE

    def test_the_gerenciar_tabs_and_icons(self):
        # the 🔧 icon: [v2.2.0.9] the header button is RETIRED (the
        # user's ask — 🔧 Gerenciar Painel lives in the ⚙️ panel's
        # rail; the modal left in v2.2.0.7 — the panel's manage
        # section carries the manager + its tab strip)
        assert ">🔧</button>" not in self.DASH
        assert 'id="home-manage-btn"' not in self.DASH
        assert 'id="home-manage-modal"' not in self.DASH
        # the shared tab builder paints BOTH rows + filters BOTH bodies
        assert "['home-manage-subsecs', 'sp-manage-subsecs']" in self.JS
        # [v2.2.0.7] the ✏️ icon editor is REMOVED (the user's ask) —
        # the tabs read the vocabulary read-only
        assert "data-hm-icon" not in self.JS
        assert "hm-icon-edit" not in self.JS
        assert "painel.icons" in self.JS
        assert "[data-hm-body][data-subsec]" in self.CSS
        # the icons flow: the manager's h4s + the page headers read the
        # same vocabulary (watch defaults to 🔎 — the user's example)
        assert "iconFor('watch')" in self.JS
        assert "window._pnlIcons" in self.JS
        assert "'🔎'" in self.JS
        # home.py ships the icons on BOTH payloads
        h = (Path(__file__).resolve().parents[2] / "webui" / "services" /
             "home.py").read_text(encoding="utf-8")
        assert '"icons": _icons_setting()' in h
        assert '"watch": "🔎"' in h

    def test_the_one_kpi_card_system(self):
        import re
        # the four typography variables — the one-edit contract
        assert "--kpi-label-size: 11.5px" in self.CSS
        assert "--kpi-value-size: 15.5px" in self.CSS
        assert "--kpi-value-weight: 600" in self.CSS
        # the home-grid override retired (the base IS the style)
        assert "#home-grid .kpi-card" not in self.CSS
        # every hand-painting renderer wraps the label text (the ones
        # left: valKpisHtml, homeMacroCard, screener — the rest ride
        # PageGrids' own cell builder)
        assert self.JS.count('<span class="kpi-label-txt">') >= 3



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the grids-rework round's UI pins
# (was tests/webui/test_v2207_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the v2.2.0.7 UI pins ───────────────────────────────────────────────────

class TestV2207UiPins:
    JS = WEBUI_JS
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
          ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")

    def test_the_grid_line_fix_and_the_live_preview(self):
        # U1 — the render boundary translates zero-based → CSS lines
        assert "(p.row + 1) + ' / span '" in self.JS
        assert "(p.col + 1) + ' / span '" in self.JS
        # [v2.2.0.8] deepseek 2 — the ABSENCE check that actually
        # answers the question: no raw zero-based p.row/p.col CSS write
        # survives anywhere (the old replace-then-literal was a
        # tautology — a differently-phrased raw write passed it).
        import re
        stripped = self.JS.replace("(p.row + 1) + ' / span '", "") \
                           .replace("(p.col + 1) + ' / span '", "")
        assert not re.search(
            r"grid(Row|Column)\s*=\s*p\.(row|col)\b", stripped)
        # ONE translated write (applyGrid) serves the apply AND the
        # _live preview path now — the dragover repaint goes through
        # applyGrid, never its own gridRow write.
        assert self.JS.count("(p.row + 1)") >= 1
        # the LIVE drag preview ([v2.2.0.8] via _live — a COPY, never a
        # direct _layouts write) + the drop commits through the gate.
        # [v2.2.0.9] G3 — the preview carries the gesture's gid and
        # the drop commits only its OWN preview + the dragged card's
        # dirty id (G2)
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        assert "_live = { key: _rs.key, entries: _rs.entries, gid: _rs.gid };" \
            in self.JS
        assert "_drag.dropped = true" in self.JS
        assert "setEntries(d.key, entries, [d.id], false, d.grid);" in self.JS
        # U4 — the pitch counts the gap
        assert "ROW_H + GAP" in self.JS
        # U3 — the load gate (pending until the settings GET lands)
        assert "_pending[key] = entries" in self.JS
        assert "_loadFailed" in self.JS

    def test_the_manager_is_a_panel_section(self):
        # base.html ships the section; the 🔧 opens window.__spOpen
        assert 'id="sp-sec-grids"' in self.BASE
        assert 'id="sp-grids-body"' in self.BASE
        assert 'data-sp-sec="grids"' in self.BASE
        assert "window.__spOpen" in self.JS
        assert "window.__spOpen('manage')" in self.JS
        # the manager lists only the VISIBLE views (per-tab scoping)
        assert "function visibleViews()" in self.JS
        assert "offsetParent !== null" in self.JS
        # the modals are retired
        assert "page-grid-modal" not in self.BASE
        dash = (REPO / "webui" / "templates" / "pages" / "dashboard.html"
                ).read_text(encoding="utf-8")
        assert "home-manage-modal" not in dash

    def test_the_pencil_editor_is_gone(self):
        assert "data-hm-icon" not in self.JS
        assert "hm-icon-edit" not in self.JS
        assert ".hm-icon-edit" not in self.CSS

    def test_the_rich_user_account_cards(self):
        # the users + accounts walls ride PageGrids ([v2.2.0.12] the
        # L · 3 cols bucket — the user's ask: "make the users and
        # carteiras cards default L · 3 cols currently M · 2 cols")
        assert "'carteira:usuarios'" in self.JS
        assert "'carteira:contas'" in self.JS
        assert "width: 'large', height: 3" in self.JS
        assert "width: 'medium', height: 3" not in self.JS
        # the Lucro coloring: green positive (no plus), red negative
        assert "function statCellSigned" in self.JS
        # [v2.2.1.16] the trio gains its icons (the user's ask:
        # 💼 patrimônio · 📊 lucro não realizado · 📐 lucro %)
        assert "statCellSigned('📊 Lucro não realizado'" in self.JS
        assert self.JS.count("statCellSigned('📊 Lucro não realizado'") == 2
        assert "statCell('💼 Patrimônio', u.value" in self.JS
        assert "statCell('📐 Lucro %'" in self.JS
        # [v2.2.1.16] THE FIVE NEW READS — the result/caixa cells ride
        # the resumo_items the directory payload carries (the same
        # scope-locked walk the 💼 resumo widget owns)
        assert "_stat('Resultado (dia)')" in self.JS
        assert "_stat('Caixa disponível')" in self.JS
        assert "resumo_items" in self.JS
        # the rich-card chrome (the grip strip)
        assert ".pg-item.pg-rich" in self.CSS

    def test_the_global_reset_action(self):
        # the ♻️ Restaurar grids row on 🛠️ Global (page.grids only —
        # the Painel's own layout is a different key and stays)
        assert "sp-grids-reset-row" in self.JS
        assert "'page.grids': {}" in self.JS
        assert "não afeta o Painel" in self.JS

    def test_provmensal_rides_the_grid(self):
        # openai U7 — the one missed surface
        assert "company:prov-mensal-" in self.JS

    def test_the_panel_aria_name_matches_its_title(self):
        # openai U10 — the aside reads nav.panel (Configurações), not
        # the renamed tab (Global)
        assert "aria-label=\"{{ t('nav.panel') }} — painel lateral\"" \
            in self.BASE



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-3 round's grid core + panel sections + carteira KPI pins
# (was tests/webui/test_v2208_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the PageGrids core: column math + the one-line label ────────────────

class TestV2208GridCore:
    JS = WEBUI_JS
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                ).read_text(encoding="utf-8")

    def test_the_shared_kpi_column_system(self):
        """The user's report: a configured col-1 card rendered as wide
        as the 📈 macro grid's col-2 — the 200px floor halved the
        column count. PageGrids now rides the Painel's OWN math
        (K 300px ticker cards fit → cols = 2K), so a span-1 cell is
        exactly one macro cell and a span-2 card exactly one 📊
        ticker card."""
        assert "var K = Math.max(1, Math.floor((width + gap) / (300 + gap)))" \
            in self.JS
        assert "Math.min(16, Math.max(2, 2 * K))" in self.JS
        # the old 200px floor is gone
        assert "(200 + gap)" not in self.JS

    def test_the_one_line_info_label(self):
        """The user's report: the ⓘ rendered BEFORE the name and the
        name wrapped to its own line — the one-line house style
        ("Ações Totais ⓘ") is restored: the tip rides INSIDE
        .kpi-label after the text, exactly like valKpisHtml."""
        # the tip rides inside the label, after the text
        assert "valEsc(k.label) + '</span>' +\n" \
               "        (tip ? ' <span class=\"val-info\"" in self.JS
        # the standalone before-the-label span is gone
        assert "pg-item-tip" not in self.JS
        assert "pg-item-tip" not in self.CSS

    def test_the_live_preview_load_gate(self):
        """U1/U2 — the gesture's preview lives in _live (a COPY),
        never a direct _layouts write; a drop before the settings GET
        lands commits through setEntries (queued into _pending), and
        entriesFor reads the PENDING map pre-load (the mutation shows
        on the grid AND survives the merge).
        [v2.2.0.9] G2/G3 — the preview carries the gesture's gid and
        the merge keys on the DIRTY SET (only the touched cards win)."""
        assert "var _live = null;" in self.JS
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        assert "_live = { key: _rs.key, entries: _rs.entries, gid: _rs.gid };" \
            in self.JS
        # no direct _layouts write from the drag path
        assert "_layouts[_drag.key] = preview" not in self.JS
        # the pre-load fallback + the per-card merge
        # [v2.2.0.10] G4 — the read parks on _pending while an
        # authoritative reset is in flight (the openai review's race).
        assert "((_resetting ? _pending : (_layouts || _pending))[key])" \
            in self.JS
        assert "U2 — the pre-load mutations merge PER-CARD into" in self.JS
        assert "_pending[k].forEach(function(e) {" in self.JS
        # [v2.2.0.10] the merge keys on the dirty set + the G2
        # no-orphans guard (a vanished card's zombie entry never rides)
        assert "if (dirty[e.id] && (!cards.length || reg[e.id])) " \
               "by[e.id] = e;" in self.JS
        assert "return dirty[e.id] && !savedIds[e.id]" in self.JS

    def test_the_drag_row_clamp_and_dom_dedup(self):
        """U3 — at most ONE row past the current bottom; U4 — the sweep
        dedupes by DOM NODE (two grids may share a view key)."""
        assert "maxRow: maxRow + 1," in self.JS
        assert "if (t.row > _drag.maxRow) t.row = _drag.maxRow;" in self.JS
        assert "var seenNodes = [];" in self.JS
        assert "seenNodes.indexOf(g) >= 0" in self.JS

    def test_the_manager_open_render_split(self):
        """U8 — openManager ONLY opens the panel; renderManager owns
        the body (the re-entrant ensureSection chain is gone)."""
        assert "function renderManager() {" in self.JS
        assert "renderManager: renderManager," in self.JS
        assert "PageGrids.renderManager) PageGrids.renderManager();" \
            in self.JS
        assert "PageGrids.openManager) PageGrids.openManager();" \
            not in self.JS
        # U5 — the refresh signature carries the CARD IDS
        assert "key + ':' + (((_views[key] || {}).cards) || [])" in self.JS
        # U7 — the width vocabulary the resize writes == the select's
        assert "function widthValOf(w) {" in self.JS
        assert "'full', 'Full · linha'" in self.JS
        # U9 — the reset cancels the pending save first.
        # [v2.2.0.9] G4 — the reset rides PageGrids' SERIALIZED chain
        # (resetLayouts bumps the save generation and chains its PUT
        # after any in-flight save — the old parallel fetch raced)
        assert "function cancelPendingSave() {" in self.JS
        assert "function resetLayouts(done, fail) {" in self.JS
        assert "PageGrids.resetLayouts) {" in self.JS
        assert "resetLayouts: resetLayouts" in self.JS

    def test_the_header_buttons_are_retired(self):
        """The user's ask: the 🧩 Gerenciar Grid tab in the ⚙️ panel's
        rail IS the door — every per-page 🔧 injection is gone."""
        assert "injectHeaderButton" not in self.JS
        assert "pg-manage-btn" not in self.JS
        assert "pg-manage-btn" not in self.CSS
        assert 'data-sp-sec="grids"' in self.BASE


# ── the panel: per-page sections + the Movimentação form ────────────────

class TestV2208PanelSections:
    JS = WEBUI_JS
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                ).read_text(encoding="utf-8")

    def test_gerenciar_painel_is_painel_only(self):
        """The user's ask: 🔧 Gerenciar Painel opens only from the
        Painel page — the rail button carries data-sp-page.
        [v2.2.0.9] the EXCLUSION twin: 🧩 Gerenciar Grid hides on the
        Painel (data-sp-not-page — the Painel has no page grids)."""
        assert 'data-sp-sec="manage"' in self.BASE
        assert 'data-sp-page="dashboard"' in self.BASE
        assert 'data-sp-not-page="dashboard"' in self.BASE
        assert "function syncSpNav() {" in self.JS
        assert "b.hidden = !!(not && not === page) || " \
               "!!(want && want !== page);" in self.JS

    def test_the_movimentacao_panel_section(self):
        """The user's ask: the ➕ Movimentação box opens in the right
        side bar of its page — the form moved from the carteira
        <dialog> into the panel's sp-sec-mov section (carteira-only
        rail button), the wrapper keeps the cart-fund-modal id, and
        the panel door replaces the dialog's showModal/close."""
        assert 'id="sp-sec-mov"' in self.BASE
        assert 'data-sp-sec="mov"' in self.BASE
        assert 'data-sp-page="carteira"' in self.BASE
        assert 'id="cart-fund-modal"' in self.BASE
        # the form's fields live in the panel now, NOT in a dialog
        assert "<dialog" not in self.BASE
        assert 'id="cart-fund-modal"' not in self.CARTEIRA
        assert "window.__spOpen('mov')" in self.JS
        assert "window.__spClose" in self.JS
        # the FUND form opens the panel, never a dialog (other dialogs
        # — the what-if sim — keep their own showModal)
        assert "window.__spOpen('mov');" in self.JS
        # the panel form's own wiring (submit never reloads)
        assert "_fundForm.addEventListener('submit'" in self.JS
        assert "document.querySelectorAll('.cart-date-btn')" in self.JS

    def test_the_segs_carry_mov(self):
        assert "'mov'" in self.JS.split("var SECS")[1].split("]")[0]


# ── the carteira KPIs: the Lucro coloring + the stable wall ids ─────────

class TestV2208CarteiraKpis:
    JS = WEBUI_JS

    def test_the_lucro_kpi_coloring_client(self):
        """The user's ask on BOTH pages: Lucro não realizado/Lucro
        realizado wear the sign's color — green positive (NO plus
        sign), red negative. The usuario row's client-built KPIs ride
        signedKpi (the tone span).
        [v2.2.1.16] the trio's icons (💼 · 📊 · 📐) join the labels
        and the user row APPENDS the five result/caixa reads the
        directory's resumo_items carry."""
        assert "function signedKpi(label, val, tip) {" in self.JS
        assert "signedKpi('📊 Lucro não realizado'" in self.JS
        assert "signedKpi('Lucro realizado'" in self.JS
        assert "signedKpi((it.flag || '') + ' ' + it.code" in self.JS
        assert "{ label: '📐 Lucro %', value: u.profit_pct" in self.JS

    def test_the_lucro_kpi_coloring_server(self):
        """The conta row's server KPIs carry the tone + the UNSIGNED
        format (_brl_auto — positives carry no plus)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        contract = (REPO / "webui" / "adapters" / "contract.py"
                    ).read_text(encoding="utf-8")
        assert "tone: str | None = None" in contract
        assert 'tone=("pos" if (lucro or 0) > 1e-9 else' in src
        assert 'tone=("pos" if total_realized > 1e-9 else' in src
        # the value is the UNSIGNED format
        assert 'kpi("Lucro não realizado",\n                _brl_auto(lucro)' \
            in src

    def test_the_stable_wall_ids(self):
        """U6 — the wall ids ride the ENTITY ids (u.id/a.id), not the
        names (a rename or a same-name pair used to re-key a saved
        layout to a different person)."""
        assert "id: 'user-' + u.id, label: u.name," in self.JS
        assert "id: 'acc-' + a.id," in self.JS
        assert "PageGrids.slug(u.name)" not in self.JS
        assert "PageGrids.slug(a.name" not in self.JS



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the race-fences round's grid/panel/carteira pins
# (was tests/webui/test_v2209_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── G2/G3/G4: the PageGrids race fixes ──────────────────────────────────

class TestV2209GridRaceFixes:
    JS = WEBUI_JS

    def test_setentries_carries_the_dirty_set(self):
        """G2 — the pre-load branch records WHICH cards the caller
        touched: setEntries(key, entries, dirtyIds, whole); `whole` (the
        manager's per-view ♻️) writes the null whole-replace record."""
        assert "function setEntries(key, entries, dirtyIds, whole, grid) {" \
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
        # [v2.2.1.16] openai 3 — every caller now passes its OWN grid
        # (the manager/reset resolve the live pane; the drop/hide/
        # resize gestures own the grid they were born on)
        assert "setEntries(key, entries, [id], false, grid);" in self.JS
        assert ("setEntries(_rs.key, _rs.entries, [_rs.entry.id], false,"
                "\n                  _rs.grid);") in self.JS
        assert "setEntries(d.key, entries, [d.id], false, d.grid);" in self.JS
        assert "setEntries(key, [], null, true, null);" in self.JS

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
        # [v2.2.1.16] openai 3 — the resize commits its own entries
        # THROUGH its own grid (the writeback's initiating pane)
        assert ("setEntries(_rs.key, _rs.entries, [_rs.entry.id], false,"
                "\n                  _rs.grid);") in self.JS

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
    JS = WEBUI_JS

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
        Cadastro section — the Gerenciar modal's retirement).
        [v2.2.0.12] 'alerts' + 'sim' joined after 'assets' (the 🔔
        Alertas de preço section left the 🔎 config body; the 🧪
        Simular modal retired into the panel).
        [v2.2.1.8] 'market' joined after 'global' (the 🌐 Alertas de
        mercado rules' own main tab — they left 🛠️ Global).
        [v2.2.1.12] 'manage' moved right after 'global' (the user's
        ask: "on right side bar place 🔧 Gerenciar Painel after 🛠️
        Global") — 'market' follows it now."""
        assert ("var SECS = ['sync', 'global', 'manage', 'market', "
                "'grids', 'mov', 'tx',\n              'assets', 'alerts', "
                "'sim', 'log'];") in self.JS

    def test_the_manager_retry_calls_renderManager(self):
        """The retry used to pass the HOST ELEMENT as the loadSettings
        callback (a DOM node called as a function the moment the GET
        settled); it now renders, and every successful paint records
        the signature too."""
        assert "loadSettings(function() { renderManager(); });" in self.JS
        assert "function managerSig() {" in self.JS
        assert "_mgrKeys = managerSig();" in self.JS


# ── [v2.2.0.12] the alerts/sim panel sections + the badge door ────────────

class TestV22012PanelSections:
    JS = WEBUI_JS
    BASE = (REPO / "webui" / "templates" / "base.html").read_text(
        encoding="utf-8")
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                 ).read_text(encoding="utf-8")

    def test_the_two_new_rail_sections(self):
        """The 🔔 Alertas + 🧪 Simular sections ride the panel's rail
        (carteira-scoped, after 🔎 Observados & Cadastro) — the user's
        asks: "🔔 Alertas de preço remove from inside the config and
        add to carteira top right buttons, but clicking it will open
        on right side bar" + "make simular open on right side bar"."""
        assert 'id="sp-tab-alerts"' in self.BASE
        assert 'id="sp-sec-alerts"' in self.BASE
        assert 'data-sp-sec="alerts"' in self.BASE
        assert 'id="sp-tab-sim"' in self.BASE
        assert 'id="sp-sec-sim"' in self.BASE
        assert 'data-sp-sec="sim"' in self.BASE
        # [v2.2.1.11] alerts ride EVERY page's rail now (no data-sp-page
        # twin — the user's ask put the config on the main sidebar);
        # only 🧪 Simular stays carteira-scoped
        assert 'data-sp-sec="alerts"\n                data-sp-page="carteira"' \
            not in self.BASE
        assert 'data-sp-sec="sim"\n                data-sp-page="carteira"' \
            in self.BASE
        # the alerts body renders through the TOP-LEVEL module (the
        # carteira boot only lends its state-refresh hook)
        assert "window.__cartAlertsRender = renderAlertsSection;" \
            in self.JS
        assert "window.__cartSimRender = renderSimSection;" in self.JS
        # [v2.2.1.12] openai 4 — the bridge owns the CONNECTED guard
        # now (a stale Carteira closure never fires off its page) and
        # the afterSettle sweep clears it.
        assert "window.__cartRefreshState = function() {" in self.JS
        assert "if (!root || !root.isConnected) return;" in self.JS
        assert "window.__cartRefreshState = null;" in self.JS
        assert "if (sec === 'alerts' && typeof window.__cartAlertsRender === 'function')" \
            in self.JS
        assert "if (sec === 'sim' && typeof window.__cartSimRender === 'function')" \
            in self.JS

    def test_the_alerts_left_the_config_body(self):
        """The 🔔 form + list no longer render inside renderManage (the
        🔎 Observados & Cadastro body) — renderAlertsSection owns them
        (the #cart-alerts-body section element)."""
        manage = self.JS[self.JS.index("function renderManage() {"):
                         self.JS.index(
                             "window.__cartRefreshState = function() {")]
        assert "<h4>🔔 Alertas de preço</h4>" not in manage
        assert "loadAlertsManage();" not in manage
        alerts = self.JS[self.JS.index("function renderAlertsSection() {"):
                         self.JS.index(
                             "window.__cartAlertsRender = renderAlertsSection;")]
        assert 'id="cart-alert-ticker"' in alerts
        assert "loadAlertsManage();" in alerts
        assert "wireAlertsManage();" in alerts
        # the alert banner's tooltip points at the new home
        # ([v2.2.1.8] the emote is ⚠️ everywhere — the user's ask)
        assert "Gerencie em ⚠️ Alertas de preço (topo direito)." in self.JS

    def test_the_sim_modal_retired_into_the_panel(self):
        """The cart-sim <dialog> is gone from carteira.html — the
        form/results/msg ids ride the panel's sp-sec-sim; the rows
        PERSIST (st.simRows seeded ONCE at the boot state, no wipe on
        open), the per-row ❌ deletes one, and 🧹 Limpar clears all."""
        assert 'id="cart-sim-modal"' not in self.CARTEIRA
        assert 'id="cart-sim-form"' in self.BASE
        assert 'id="cart-sim-results"' in self.BASE
        assert 'id="cart-sim-msg"' in self.BASE
        assert "function openSimModal() {" not in self.JS
        # the boot state seeds the rows ONCE (they survive re-opens);
        # [v2.2.1.0] the seed is the cartSimRows localStorage restore
        # (the user's ask: "the simulation is supposed to keep saved
        # untill cleared, etc") — the normalize-on-restore caps at 20
        # rows and keeps only the four known fields, the default row
        # answers when the key is absent.
        # [v2.2.1.1] the seed moved into the SHARED PER-ACCOUNT STORE
        # (cartSimState): the v1 cartSimRows key migrates in (the
        # seed helper reads it), every scope owns its rows + its last
        # result, and the default row still answers when absent.
        assert "seed('cartSimRows')" in self.JS
        assert "var _CART_SIM_KEY = 'cartSimState';" in self.JS
        assert "rows: [{ ticker: '', type: 'sell', qty: '', price: '' }]," \
            in self.JS
        # the per-row delete (the 🚫 since v2.2.1.3 — the user's ask:
        # the prohibition sign reads as "cancel/remove this operation",
        # never as an error state) + the 🧹 clear + the optional price
        assert '" title="🚫 Remover esta operação">🚫</button>' in self.JS
        assert '" title="❌ Remover esta operação">❌</button>' not in self.JS
        assert 'id="cart-sim-clear" title="Remover todas as operações">🧹 Limpar</button>' \
            in self.JS
        assert 'placeholder="atual"' in self.JS
        assert "price: (p === null ? null : p)" in self.JS
        # the view bar's 🧪 button opens the panel
        assert "window.__spOpen('sim');" in self.JS

    def test_the_syslog_badge_opens_the_log(self):
        """The ⚙️ red badge's source is finally findable (the user's
        report: "when i click on ⚙️ it doesnt show from where") — the
        unseen count is exposed to the panel, the ⚙️ opens straight on
        📜 while the badge is lit, and the badge itself is clickable
        (straight to the log section)."""
        assert "window.__syslogUnseenErrors = function() " \
            "{ return unseenErrors; };" in self.JS
        assert "openPanel(unseen > 0 ? 'log' : undefined);" in self.JS
        assert "window.__spOpen('log');" in self.JS
        # the badge's own listener stops the propagation
        assert "ev.stopPropagation();" in self.JS

    def test_the_company_style_header_boxes(self):
        """Every main page's header wears the identity-card's chrome
        (the user's ask: "on company pages, header is a box with
        lighter background, but it doesnt apply to 🏠 Painel · 💼
        Carteira · 📈 Mercado · 🏷️ Tickers · 🌎 Macro · 🧰
        Ferramentas — also on individual headers")."""
        for sel in (".macro-header {", ".cart-head {", ".home-head-row {"):
            assert sel in self.CSS
        # the box chrome rides all three
        assert self.CSS.count("border-radius: var(--radius-lg);") >= 3
        # the ticker page's header carries the 🧩 grids door
        assert "ticker-grids-btn" in (REPO / "webui" / "templates" / "pages"
                                      / "ticker.html").read_text(
                                          encoding="utf-8")
        # the continuous intro texts (max-width: none)
        assert (".page-macro .macro-subtitle,\n"
                ".page-ticker .macro-subtitle { max-width: none; }") \
            in self.CSS
        # the Macro/Ferramentas subtab intro boxes
        assert "mercado-subtitle-grid--cols-4" in self.CSS
        macro_tpl = (REPO / "webui" / "templates" / "pages" / "macro.html"
                     ).read_text(encoding="utf-8")
        assert 'class="mercado-subtitle-grid macro-subtabs-grid"' in macro_tpl
        tools_tpl = (REPO / "webui" / "templates" / "pages" / "tools.html"
                     ).read_text(encoding="utf-8")
        assert 'class="mercado-subtitle-grid mercado-subtitle-grid--cols-4"' \
            in tools_tpl


# ── the sidebar scoping twins + the retired 🔧 header ────────────────────

class TestV2209SidebarScoping:
    JS = WEBUI_JS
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
    JS = WEBUI_JS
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



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the race-fences round's CSS pins
# (was tests/webui/test_v2209_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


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

    def test_the_rich_height_resize_break(self):
        """A squeezed rich card CLIPS and its ucard scrolls (the
        height-resize layout break)."""
        assert ".pg-item.pg-rich { display: block; padding-top: 26px; " \
               "position: relative;" in self.CSS
        assert "overflow: hidden; min-height: 0;" in self.CSS
        # [v2.2.0.11] the cell OWNS the card surface (the grips-inside
        # fix): bg + border + radius on the cell, the ucard chrome-less.
        assert "background: var(--color-bg-card);" in self.CSS
        assert ".pg-item.pg-rich .cart-ucard { height: 100%; " \
               "box-sizing: border-box;" in self.CSS
        assert "overflow: auto; min-height: 0; background: transparent;" \
            in self.CSS

    def test_the_proventos_and_ticker_shapes(self):
        assert ".prov-goal-row {" in self.CSS
        assert ".prov-mix-legend-top {" in self.CSS
        assert ".tk-rank-card {" in self.CSS
        assert ".ticker-list-head {" in self.CSS
        assert ".ticker-list-count {" in self.CSS
        assert ".ticker-list-pager {" in self.CSS
        assert ".ticker-search-grid {" in self.CSS



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the v2.2.0.10 USER ROUND's panel/proventos/chart pins
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV22010UserRoundPins:
    """The user's v2.2.0.10 batch: the Gerenciar retirement into the
    side panel, the corner grips, the proventos trio, and the two
    chart tweaks. Static pins over the shipped sources (the batch's
    ticker-listing/busca pins live in test_ticker.py; the macro
    20y/CDI-daily/focus pins live in test_macro.py)."""

    JS = WEBUI_JS
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")
    CARTEIRA = (REPO / "webui" / "templates" / "pages" / "carteira.html"
                ).read_text(encoding="utf-8")

    # ── u1: the ⭐ Observados & Cadastro retirement ──────────────────
    def test_the_gerenciar_modal_moved_to_the_side_panel(self):
        assert 'id="sp-sec-assets"' in self.BASE
        assert 'data-sp-sec="assets"' in self.BASE
        assert 'data-sp-page="carteira"' in self.BASE
        assert 'id="cart-manage-body"' in self.BASE
        assert 'id="cart-manage-msg"' in self.BASE
        # the modal box is GONE from the carteira page
        assert "cart-manage-modal" not in self.CARTEIRA
        # the header button: the new icon + the specific name, opening
        # the panel's section (never a dialog)
        assert "data-act=\"manage\"" in self.JS
        # [v2.2.0.11] the icon is 🔎 (the user's ask — ⭐ stays the
        # Painel's starred-accounts mark)
        assert "🔎 Observados &amp; Cadastro</button>" in self.JS
        assert "⭐ Observados &amp; Cadastro</button>" not in self.JS
        assert "window.__spOpen('assets');" in self.JS
        assert "window.__cartManageRender = renderManage;" in self.JS
        # the panel boot renders the section's body (bootManageSection
        # pattern) and the reload path re-renders it while on screen
        assert "window.__cartManageRender();" in self.JS
        assert "window._sidePanel.sec === 'assets') renderManage();" in self.JS

    def test_the_recarregar_twin(self):
        """[v2.2.0.12] The 🔄 Recarregar header button is RETIRED (the
        user's ask: "🔄 Recarregar remove that button, as it does
        nothing on those buttons on top right") — the header's own
        reload was a no-op on the users/user levels; the button and
        its data-act="reload" branch are both gone (the view bar's
        🔄 Atualizar — the positions' live read — stays where it
        was)."""
        actions = self.JS[self.JS.index("function renderActions() {"):
                         self.JS.index("function renderCrumbs() {")]
        assert ">🔄 Recarregar</button>" not in actions
        assert 'data-act="reload"' not in actions
        assert "else if (act === 'reload')" not in self.JS
        # the NEW header doors this round: ⚠️ Alertas + 🧩 Gerenciar
        # ([v2.2.1.8] the emote is ⚠️ everywhere — the user's ask)
        assert 'data-act="alerts"' in actions
        assert '⚠️ Alertas de preço</button>' in actions
        assert 'data-act="grids"' in actions
        assert '🧩 Gerenciar Grid</button>' in actions
        # [v2.2.0.12] the ➕ emote on the user level's Nova conta
        assert '>➕ Nova conta</button>' in actions
        assert '🏦 Nova conta</button>' not in actions

    # ── u2: the corner grips + the ticker card chrome ────────────────
    def test_the_three_grips_sit_at_the_corners(self):
        """move → top left · hide → top right · resize → bottom right
        (the user's ask; the v2.2.0.9 top-strip resize seat retired)."""
        assert ".pg-item.pg-rich .painel-drag { left: 4px; }" in self.CSS
        assert ".pg-item.pg-rich .painel-hide { right: 4px; }" in self.CSS
        assert ".pg-item.pg-rich .painel-resize { bottom: 3px; " \
               "right: 4px; top: auto; }" in self.CSS
        # the base seats: the same three corners on every grid card
        assert ".painel-drag {\n  position: absolute;\n  top: 6px; " \
               "left: 6px;" in self.CSS
        assert ".painel-hide {\n  position: absolute;\n  top: 6px; " \
               "right: 6px;" in self.CSS
        assert ".painel-resize {\n  position: absolute;\n  bottom: 6px; " \
               "right: 6px;" in self.CSS

    def test_the_ticker_rank_cards_wear_the_painel_chrome(self):
        """The rich ticker cards paint their OWN card surface (the
        transparent body let the black page background through)."""
        assert ".pg-item.pg-rich > .tk-rank-card {" in self.CSS
        assert "background: var(--color-bg-card);" in self.CSS

    # ── u3: the proventos trio ───────────────────────────────────────
    def test_the_media_12m_kpi_card(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"Média Proventos Últ. 12 Meses"' in src
        assert "_brl(received_12m / 12.0)" in src

    def test_the_meta_mensal_pace_line_is_gone(self):
        assert "prov-goal-pace" not in self.JS
        assert "No ritmo de" not in self.JS

    def test_the_donut_tooltips_index_with_dataindex(self):
        """Chart.js 4's tooltip item carries the slice under
        dataIndex (never `index` — the v2 leftover read produced the
        literal "0% ()")."""
        assert "keys2[item.dataIndex]" in self.JS
        assert "tkKeys[item.dataIndex]" in self.JS
        assert "keys2[item.index]" not in self.JS
        assert "tkKeys[item.index]" not in self.JS

    # ── u9: the two chart tweaks ─────────────────────────────────────
    def test_the_anual_legend_and_the_company_chart_height(self):
        assert "legend: { display: which !== 'anual'," in self.JS
        assert "#price-chart-wrap { height: 450px; }" in self.CSS


# ── [v2.2.0.13] the user round + the review fences ────────────────────────

class TestV22013UserRound:
    JS = WEBUI_JS
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")

    def test_the_sim_ativo_survives_the_rerender(self):
        """The user's report ("everytime i hit ➕ Operação, selection box
        desselect the ativo, after simulate, the ativos are not saved on
        selection boxes") — the ticker option now carries its own
        selected flag from st.simRows (opts became a function; the
        selection rides every re-render)."""
        assert "var opts = function(sel) {" in self.JS
        assert "return tk === r.ticker ? ' selected' : '';" in self.JS

    def test_the_sim_delta_and_totals(self):
        """The user's asks: no "+" on positive Δ Lucro realizado (red
        when negative), the Σ Δ Lucro realizado total, the buys/sells
        totals, and the per-KPI difference line."""
        # the Δ read without the "+" prefix, painted by sign
        assert "function simDeltaHtml(s) {" in self.JS
        assert 'neg ? \'val-neg\' : \'val-pos\'' in self.JS
        # the KPI delta line + the totals strip
        assert "cart-sim-delta-row" in self.JS
        assert "cart-sim-totals" in self.JS
        assert "Σ Δ Lucro realizado" in self.JS
        assert "❌ Vendas: <b>" in self.JS
        assert "✅ Compras: <b>" in self.JS
        # the trades table gained the Valor (R$) column
        assert '"<th class=\\"th-num\\">Valor (R$)</th>"' in self.JS \
            or '<th class="th-num">Valor (R$)</th>' in self.JS
        # the backend contract rides the response
        assert '"totals": {' in (REPO / "webui" / "services"
                                 / "portfolio_views.py").read_text(
                                     encoding="utf-8")

    def test_the_sim_live_cadence_and_the_generation_fence(self):
        """The user's ask ("as i didnt set price, i want it to continue
        updating prices for the ativos") + openai P2 (the race): the
        auto-priced result re-runs silently every 30s while the sim
        section is open; 🧹 Limpar / the per-row ❌ / a level switch /
        leaving the section all bump the generation (a late response is
        a no-op)."""
        assert "function armSimLive(j) {" in self.JS
        assert "function stopSimLive() {" in self.JS
        assert "function bumpSimGen() {" in self.JS
        assert "if (gen !== _simGen || scope !== _simScopeStr) return;" \
            in self.JS
        assert "window.__cartSimInvalidate = function() {" in self.JS
        # leaving the section invalidates
        assert ("prev === 'sim' && sec !== 'sim'" in self.JS)
        # a level switch clears the results + raises the fence
        assert "a LEVEL SWITCH invalidates the standing simulation" \
            in self.JS

    def test_the_sim_delete_button_sits_to_the_right(self):
        """The user's report ("the x to cancel the operation is below
        the operation that added, place it after, to the right of it")
        — the row is nowrap, the ❌ owns margin-left:auto."""
        assert ".cart-sim-row {" in self.CSS
        assert "flex-wrap: nowrap" in self.CSS.split(".cart-sim-row {")[1] \
            .split("}")[0]
        assert ".cart-sim-row .cart-sim-del { margin-left: auto;" in self.CSS

    def test_the_painel_gains_the_sim_widget(self):
        """The user's ask ("🏠 Painel > ⚙️ Configurações > 🔧 Gerenciar
        Painel > ⚠️ Avisos — add 🧪 Simular card (widget)") — the
        catalog entry, the payload's tickers, and the interactive
        renderer (the alert family's sim key)."""
        home = (REPO / "webui" / "services" / "home.py"
                ).read_text(encoding="utf-8")
        assert '("sim", "🧪 Simular (what-if)")' in home
        assert "sim_kind" in home
        assert 'homeSimCard(m.d, e.width)' in self.JS
        assert "function homeSimRenderBody(cardData) {" in self.JS
        assert "homeSimRows" in self.JS            # the v1 migration key
        # [v2.2.1.1] THE READ-ONLY WIDGET (the user's ask: "on the
        # widget we dont add/remove operations, we just display the
        # simulations from carteiras") — no add/remove controls live
        # here.
        # [v2.2.1.5] the 🔄 re-executar button + the "salva às HH:MM"
        # read LEFT the widget too (the user's ask: "remove button and
        # text"); the silent per-slot cadence owns the standing read.
        assert "data-hs-rerun" not in self.JS
        assert "data-hs-add" not in self.JS
        assert "_hsSavedAtHtml" not in self.JS
        assert "home-sim-scope-sub" not in self.JS

    def test_the_proventos_meta_thresholds(self):
        """[v2.2.1.0] The threshold palette retired into THE GRADIENT
        JOURNEY (the user's ask: "instead of the 1/3 hardcoded with set
        colors i want it now to be gradient — starting from 0 red,
        until 50% percentil yellow, then at 100 green") — the goalGrad
        helper interpolates red → yellow (0–50%) → green (50–100%) and
        the fill paints the journey as a horizontal gradient."""
        assert "var goalGrad = function(pct) {" in self.JS
        assert "linear-gradient(90deg," in self.JS
        assert "var _goalHue = function(t) {" in self.JS
        # the 0/50/100 anchors of the journey (red · yellow · green)
        assert "RED = [239, 68, 68], YEL = [234, 179, 8], GRN = [34, 197, 94]" \
            in self.JS
        # the retired thirds helper is gone
        assert "var goalTone = function(pct) {" not in self.JS

    def test_the_digest_header_breather(self):
        """The user's ask ("make space between header and 🕰️ O que
        mudou") — the digest carries the panel's own gap var as its TOP
        margin."""
        rule = self.CSS.split(".home-digest {")[1].split("}")[0]
        assert "margin: var(--painel-gap" in rule

    def test_the_alerts_message_targets_their_own_section(self):
        """openai P1 (the v2.2.0.12 review) — the alert validation
        feedback writes cart-alerts-msg (the alerts section's own
        element), never the assets section's cart-manage-msg."""
        wire = self.JS.split("function wireAlertsManage() {")[1] \
                    .split("addBtn.addEventListener")[0]
        # [v2.2.1.11] the trio lives at TOP LEVEL now — the ids read
        # _alertsById (the module's own $ twin)
        assert "var msgEl = _alertsById('cart-alerts-msg');" in wire
        # the old target is only NAMED in the explanatory comment —
        # no live lookup writes it anymore
        assert "$('cart-manage-msg')" not in wire

    def test_the_money_mask_hints_are_opt_in(self):
        """openai P3 — brCents/brQtyMask's updateHints callback is
        OPT-IN ({ hints: true }); the transaction fields pass it, the
        alerts price types silently."""
        assert "function brCents(el, opts) {" in self.JS
        assert "if (hints) updateHints();" in self.JS
        assert "brQtyMask($('cart-tx-qty'), { hints: true });" in self.JS
        assert "brCents($('cart-tx-price'), { hints: true });" in self.JS
        # [v2.2.1.11] the alerts price rides the module's own mask
        # (the top-level _alertsCents twin — always silent)
        alerts = self.JS.split("function wireAlertsManage() {")[1] \
                       .split("function doAddAlert() {")[0]
        assert "_alertsCents(priceEl);" in alerts


# ── [v2.2.1.5] THE FINANCEIRO-SPLIT + CAIXA-AUDIT + SIM-ARBITRATION ROUND ───

class TestTheV2215Round:
    """The round's contracts, pinned the way the other rounds pin them
    (the exact strings the round shipped — the Financeiro subtab
    split with scoped payloads, the 3-column Margens, the master
    Anual/Trimestral switch, the Preço + Fibonacci reads, the Caixa
    audit pair, and the sim cadence's single-timer arbitration)."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.FIN = (REPO / "webui" / "templates" / "partials" /
                    "tab_financials.html").read_text(encoding="utf-8")
        self.NAV = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")
        self.FINPY = (REPO / "webui" / "services" /
                      "financials.py").read_text(encoding="utf-8")

    def test_the_financeiro_subtab_split(self):
        """The user's ask ('still takes long to load and fails; lets
        split that tab into subtabs') — FIVE subtabs: Visão Geral ·
        Trajetória · Risco & Retorno · Demonstrações · Red Flags, each
        pane lazy with its own scoped payload."""
        assert 'href="/webui/company/{{ ticker }}/financeiro/trajetoria"' \
            in self.FIN
        assert ('href="/webui/company/{{ ticker }}/financeiro/'
                'risco-retorno"') in self.FIN
        assert 'id="tab-fin-trajetoria"' in self.FIN
        assert 'id="tab-fin-risco-retorno"' in self.FIN
        assert '{"id": "trajetoria", "slug": "trajetoria"' in self.NAV
        assert '"Risco & Retorno"' in self.NAV
        # the loader boots the new panes
        assert "if (sub === 'trajetoria') {" in self.JS
        assert "if (sub === 'risco_retorno') {" in self.JS
        assert "window.initFinTrajetoria = function(ticker)" in self.JS
        assert "window.initFinRiscoRetorno = function(ticker)" in self.JS

    def test_the_scoped_payload_views(self):
        """The batch-calc fix (the user's report: 'its calculated in
        batch even if its to call just one engine or metric') — each
        subtab asks ONLY its sections (?view=main/trajetoria/risco);
        the ratios walk + WACC live on the Risco pane alone.
        [v2.2.1.9] the three loaders ride finFetchOverview (the cold
        building pattern — the ?view= rides the helper's own URL)."""
        assert "function finFetchOverview(ticker, view, tab, onReady)" in self.JS
        assert "finFetchOverview(ticker, 'main', tab," in self.JS
        assert "finFetchOverview(ticker, 'trajetoria', tab," in self.JS
        assert "finFetchOverview(ticker, 'risco', tab," in self.JS
        assert "'/financials-overview?view='" in self.JS
        assert '_NS_OVERVIEW_MAIN = "financials_overview_main_v1"' \
            in self.FINPY
        assert 'if sec["ratios"]:' in self.FINPY
        assert 'if sec["red_flags"]:' in self.FINPY
        assert 'annual_periods = 1 if view == "main"' in self.FINPY

    def test_the_master_period_switch(self):
        """The user's ask ('when the switch changes from anual for
        trimestral, all the data from those charts and tables change
        in sync') — ONE pill group at the top drives every renderer on
        the Trajetória pane."""
        assert 'fin-traj-switch' in self.JS
        assert "function renderFinTrajMode(tab) {" in self.JS
        assert "tab._finPeriod.mode = m;" in self.JS
        assert "renderFinAllocTable(tab);" in self.JS
        assert "function renderFinAllocTable(tab) {" in self.JS
        # the charts side by side (the 2-col grid + the span row)
        assert "fin-traj-grid" in self.JS and "fin-traj-grid" in self.CSS
        assert "fin-traj-span" in self.CSS

    def test_the_margins_three_data_columns(self):
        """The user's ask (the '50,60% · 31,83% +18,8 p.p.' pile-up
        becomes one cell per column) — Valor · Setor · Δ."""
        assert "function finRowPct3(label, value, chip, med, medLabel, hasBench) {" \
            in self.JS
        assert "fin-marg-table" in self.JS and "fin-marg-table" in self.CSS
        assert "<th>Valor</th>" in self.JS
        # the old one-cell bench pile-up is gone
        assert "function finRowPctBench(" not in self.JS

    def test_the_red_flags_pointer_left_the_pane(self):
        """The user's ask ('we have a tab for that, it isnt needed to
        have that table') — the compact pointer block is gone from the
        Visão Geral pane."""
        assert "Red Flags Contábeis" not in self.JS.split(
            "function renderFinVisaoGeral")[1].split(
            "// ── [v2.2.1.5] THE TRAJETÓRIA SUBTAB")[0]

    def test_the_wacc_input_tooltips(self):
        """The user's ask ('add tooltip for Ke %, Kd %, IR %, % Dívida')
        — each label carries its own title; the server ships the
        tax_default provenance flag."""
        assert 'title="Ke — custo do capital próprio (CAPM)' in self.JS
        assert 'title="Kd — custo da dívida antes do imposto' in self.JS
        assert 'title="IR — alíquota efetiva de imposto' in self.JS
        assert 'title="% Dívida — o peso da dívida no capital total' in self.JS
        assert '"tax_default": row.get("tax") is None,' in self.FINPY

    def test_the_inicio_vs_fim_switch(self):
        """The user's ask ('Início vs Fim: make a switch from anual to
        trimestral as well') — the card's pills flip the chart
        client-side; the quarterly engine feeds it."""
        assert 'data-iniciofim="anual"' in self.JS
        assert 'data-iniciofim="trimestral"' in self.JS
        assert "function renderInicioFim(ar, mode) {" in self.JS
        eng = (REPO / "skills" / "b3" / "price" / "engines.py").read_text(
            encoding="utf-8")
        assert "def compute_quarterly_returns(" in eng
        svc = (REPO / "webui" / "services" / "price.py").read_text(
            encoding="utf-8")
        assert '"quarterly_returns": quarterly_returns,' in svc

    def test_the_fibonacci_line_colored_rows(self):
        """The user's ask ('use same colors as the lines in the charts
        below') — the COMPRA/VENDA rows carry their chart line's own
        color + dash swatch."""
        assert "function fibSwatch(color, style) {" in self.JS
        assert "fibSwatch('#f5c211', dot)" in self.JS
        assert "fibSwatch('#3b82f6', dot)" in self.JS
        assert "fibSwatch('#a855f7', dot)" in self.JS
        assert ".fib-swatch" in self.CSS

    def test_the_caixa_audit_pair(self):
        """The roadmap's two Caixa items — the saldo sparkline above
        the movements table + the implicit-fill drill-down (date ×
        account × value, one click deep).
        [v2.2.1.15] THE SPARKLINE RETIRED (the user's ask: the
        Trajetória do Saldo chart left the Caixa tab) — the pin now
        asserts the retirement; the implicit drill-down stays."""
        assert "function caixaSparklineHtml(ledger) {" not in self.JS
        assert "cart-spark-card" not in self.JS
        assert "cart-spark-card" not in self.CSS
        assert "Trajetória do Saldo" not in self.JS
        assert "cart-implicit-details" in self.JS
        assert "implicit_rows" in self.JS
        perf = (REPO / "webui" / "services" / "portfolio_perf.py"
                ).read_text(encoding="utf-8")
        assert '"implicit_rows": implicit_rows,' in perf
        assert ('implicit_rows.sort(key=lambda r: (r["date"],'
                 ' r["account_id"]),') in perf

    def test_the_cadence_single_timer_arbitration(self):
        """The review's P2 (one timer per store slot, not per surface)
        — the shared coordinator owns the tick; both surfaces
        subscribe and repaint only when visible."""
        assert "var _simCadence = { timers: {}, inflight: {}, subs: [] };" \
            in self.JS
        assert "function _simCadenceRun(scopeKey) {" in self.JS
        assert "window.__cartSimScopeNow = function() { return _simScopeStr; };" \
            in self.JS
        # the old per-surface timers are gone
        assert "var _simLiveTimer = null;" not in self.JS
        assert "_simCadenceArm(_simScopeStr || 'all');" in self.JS

    def test_the_widget_cleanup(self):
        """The user's ask — the helper text ('O que acontece se eu
        vender X a Y? …') and the 🔄 Re-executar/salva-às pair left
        the widget."""
        assert "O que acontece se eu vender X a Y?" not in self.JS
        assert "🔄 Re-executar</button>" not in self.JS
        assert "salva às ' + hh + ':' + mm" not in self.JS
        # the error-status span stays (hidden until an error lands)
        assert 'data-hs-savedat="1"' in self.JS


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.6] THE REVIEW-11 + LAYOUT ROUND — the deepseek/openai review
# fixes (the fingerprint snapshot, the stale-chart kill, the sparkline's
# real max, the sim visibility predicate) + the user's layout asks (the
# BrFin brand, the ☰ left drawer, the surfaced Carteira bars, the
# Trajetória 3-chart row, the movers' two ends).
# ══════════════════════════════════════════════════════════════════════════

class TestTheV2216Round:
    """The round's contracts, pinned the way the other rounds pin them
    (the exact strings the round shipped)."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.BASE = (REPO / "webui" / "templates" /
                     "base.html").read_text(encoding="utf-8")
        self.NAVPY = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")

    # ── the review fixes (app.js) ───────────────────────────────────────

    def test_the_cadence_fingerprint_rides_the_full_slot(self):
        """openai 5 — the fence compares the FULL normalized slot
        before/after the POST (the filtered rows' fingerprint made an
        unchanged slot WITH an incomplete row answer changed — the
        cadence's own result was discarded)."""
        assert "var snapFp = _cartSimFp(slot.rows || []);" in self.JS
        assert "if (_cartSimFp(cur.rows) !== snapFp) return;" in self.JS

    def test_the_stale_chart_kill(self):
        """openai 2 — an empty series for the mode clears the chart +
        answers its own sentence (the old early `return` left the
        ANNUAL chart painted under a TRIMESTRAL selection)."""
        for cid in ("fin-ratios-chart", "fin-fco-lucro-chart"):
            assert ("var canvas = document.getElementById('" + cid +
                    "');") in self.JS
        assert "'Sem indicadores para esta visão.'" in self.JS
        assert "'Sem dados de FCO × Lucro para esta visão.'" in self.JS

    def test_the_sparkline_reports_the_real_max(self):
        """openai 4 — the scale widens by +1 on a CONSTANT walk but
        the labels/aria read the walk's own max (a constant R$ 0
        balance answered 'máx R$ 1,00' before).
        [v2.2.1.15] the sparkline card RETIRED with the round (the
        user's ask — see test_the_caixa_audit_pair): the pin now
        asserts the retirement; the real-max rule lived and died with
        the card it corrected."""
        assert "var actualMax = mx;" not in self.JS
        assert "esc(fmtBRL(actualMax)) + ', atual ' +" not in self.JS
        assert "máx ' + esc(fmtBRL(actualMax)) + '" not in self.JS

    def test_the_sim_visibility_predicate(self):
        """openai 5 — existence ≠ visibility: the home widget requires
        a rendered ancestor chain (getClientRects) + a visible
        document; the visibilitychange listener re-arms every scope
        with a standing read when the tab comes back."""
        assert "if (document.hidden) return false;" in self.JS
        assert "body.getClientRects().length > 0" in self.JS
        assert "document.addEventListener('visibilitychange'" in self.JS
        assert "_simCadenceArm(k);" in self.JS

    # ── the user's layout asks ──────────────────────────────────────────

    def test_the_brfin_brand(self):
        """The user's ask — 'change 📊 WebUI to BrFin and create an
        icon with brazilian flag and finance; when click on this it
        goes to painel': the SVG mark (green field · yellow rhombus ·
        blue globe · the rising quote line) + the name + the HTMX
        link to /webui. [v2.2.1.7] the rename round: BrFin → BraFin
        (the user's ask) — every surface reads BraFin.
        [v2.2.1.13] THE IMAGE LOGO (the user's ask: "i want to use
        this image as BraFin logo"). [v2.2.1.14] THE USER'S OWN MARK
        (the user's report: "still see the one you created… not the
        logo i provided") — the file carries the user's uploaded
        image BIT FOR BIT, the slot reads object-fit: contain (the
        transparent-canvas mark is never cropped) and the flag-green
        ring left with the generated mark it framed."""
        assert 'class="brand-logo brand-logo-img"' in self.BASE
        assert 'src="/static/img/brafin-logo.png"' in self.BASE
        # the same 26px slot the SVG owned
        assert ".topbar-brand .brand-logo-img {" in self.CSS
        assert "object-fit: contain;" in self.CSS
        assert "#009c3b66" not in self.CSS
        # the file itself ships with the app
        assert (REPO / "webui" / "static" / "img" /
                "brafin-logo.png").exists()
        # [v2.2.2.0] U8 — THE TWO-TONE WORDMARK (the user's own pair):
        # Bra #008d7c · Fin #f13839, fixed colors on the two halves
        assert ('<span class="brand-title"><span class="brand-bra">Bra'
                '</span><span class="brand-fin">Fin</span></span>'
                ) in self.BASE
        assert ".brand-bra { color: #008d7c; }" in self.CSS
        assert ".brand-fin { color: #f13839; }" in self.CSS
        assert ">WebUI</span>" not in self.BASE
        assert "BrFin" not in self.BASE  # the rename is total
        # the brand link rides the shell's own HTMX contract → Painel
        assert ('<a class="topbar-brand" href="/webui"' in self.BASE)
        assert 'title="BraFin — 🏠 Painel"' in self.BASE

    def test_the_left_drawer(self):
        """The user's ask — 'before logo + Brfin add emote and text
        menu, that will open a left side bar' with the six primary
        pages; the drawer follows the tab bar's active state."""
        assert 'id="drawer-toggle"' in self.BASE
        assert '<span class="drawer-toggle-label">Menu</span>' in self.BASE
        assert 'id="left-drawer"' in self.BASE
        assert 'id="drawer-scrim"' in self.BASE
        assert "function initLeftDrawer() {" in self.JS
        assert "initLeftDrawer();" in self.JS
        # the six pages + the active sync
        assert 'DRAWER_TAB_IDS: list[str] = [' in self.NAVPY
        for tid in ('"dashboard"', '"carteira"', '"mercado"',
                    '"ticker"', '"macro"', '"tools"'):
            assert tid in self.NAVPY
        assert "document.querySelectorAll('.left-drawer-link')" in self.JS

    def test_the_surfaced_carteira_bars(self):
        """The v2.2.1.6 surfaced bars — [v2.2.1.8] THE CONTA BAR LEFT
        THE BOX (the user's follow-up: "doesnt need to have background
        like header" + the "Bruno · 307483-8 · XP · pregão…" scope
        line need not display): the usuario subtab bar KEEPS the
        header's own chrome; the conta view bar rides a plain bar with
        NO scope label; the two bare pills keep their emotes."""
        assert "cart-subtab-boxed" in self.JS and "cart-subtab-boxed" \
            in self.CSS
        # the conta bar: plain (no box) + the scope label retired
        # (scoped to the conta view bar's render — the ONLY other
        # cart-scope-label lives in the taxas view, which KEEPS it)
        assert 'cart-viewbar cart-viewbar-boxed' not in self.JS
        assert '.cart-viewbar-boxed' not in self.CSS
        assert 'cart-scope-label">' not in self.JS.split(
            'function emptyGuide')[0]
        assert "📌 Posições</button>" in self.JS
        assert "🔄 Transações</button>" in self.JS

    def test_the_trajetoria_layout_pass(self):
        """The user's ask — the THREE charts side by side on one row
        (Trajetória · Indicadores · Qualidade); [v2.2.1.8] the TWO
        tables below ALWAYS STACK with Tendência FIRST then Alocação
        de Capital (both Anual and Trimestral — the consistency ask)."""
        assert "fin-tables-grid" in self.JS and "fin-tables-grid" in self.CSS
        assert "grid-template-columns: 1fr 1fr 1fr;" in self.CSS
        # the Qualidade card no longer spans — it rides the 3-col row
        assert 'fin-traj-card fin-traj-span"' not in self.JS
        # the ALWAYS-STACK: one column, no wide-screen pair override
        css = self.CSS
        assert ".fin-tables-grid {\n  display: grid; grid-template-columns: 1fr;" \
            in css
        assert '[data-fp-mode="trimestral"] { grid-template-columns: 1fr; }' \
            not in css
        # Tendência rides FIRST in the DOM (before Alocação)
        js = self.JS
        tpos = js.index('id="fin-trend-table-wrap"')
        apos = js.index('id="fin-alloc-wrap"')
        assert tpos < apos

    def test_the_movers_two_ends(self):
        """The user's ask — 'show the 3 highest and 3 slowest changes':
        the digest ships TWO groups (alta/baixa), 3 items each, same
        note; the no-move never rides either end."""
        from webui.services.home import HomeService
        assert "Os maiores do dia — alta" in Path(
            REPO / "webui" / "services" / "home.py").read_text(
            encoding="utf-8")
        # the source shape: _ups/_downs, 3 each
        assert "_ups = sorted((m for m in movers if m[1] > 0)," in Path(
            REPO / "webui" / "services" / "home.py").read_text(
            encoding="utf-8")


class TestTheV2218Round:
    """[v2.2.1.8] THE ALERTS UNIFICATION + THE MARKET TAB ROUND."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.BASE = (REPO / "webui" / "templates" /
                     "base.html").read_text(encoding="utf-8")

    def test_the_price_alert_widget_unification(self):
        """The ⚠️ widget reads the ⚠️ Alertas de preço store (every
        alert, no ⭐/user scoping) and the entry points wear ⚠️ (the
        🔔 is retired — the user's emote-consistency ask)."""
        home = (REPO / "webui" / "services" / "home.py"
                ).read_text(encoding="utf-8")
        assert 'def _price_alert_card' in home
        assert '"title": "⚠️ Alertas de preço"' in home
        assert 'def _watch_alert_card' not in home
        # the card reads the alerts store (NOT the watchlist/targets)
        assert 'snap.get("alerts")' in home
        assert 'portfolio.watch_targets' not in home.split(
            "def _price_alert_card")[1].split("def _")[0]
        # every entry point wears ⚠️ — the 🔔 is gone from the surfaces
        assert ">⚠️ Alertas de preço</button>" in self.JS
        assert ">🔔 Alertas de preço</button>" not in self.JS
        assert "⚠️<span>Alertas de preço</span>" in self.BASE
        assert "🔔<span>Alertas" not in self.BASE
        assert "⚠️ disparado</span>" in self.JS

    def test_the_market_alerts_own_tab(self):
        """🌐 Alertas de mercado (regras) is its own main tab on the ⚙️
        panel's right sidebar (the user's ask) — the rules editor left
        🛠️ Global (the schema row is hidden) and renders through
        bootMarketSection with IMMEDIATE saves."""
        assert 'id="sp-tab-market"' in self.BASE
        assert 'id="sp-sec-market"' in self.BASE
        assert 'data-sp-sec="market"' in self.BASE
        assert '🌐<span>Alertas de mercado</span>' in self.BASE
        assert "function bootMarketSection()" in self.JS
        assert "if (sec === 'market') bootMarketSection();" in self.JS
        assert "'sync', 'global', 'manage', 'market'" in self.JS
        # the immediate save + the shared revision bump
        # [v2.2.1.9] openai 1/4 — the save rides ONE serialized chain
        # and judges the SUBMITTED snapshot (never the live state),
        # gated by response.ok (an HTTP error with a JSON body is NOT
        # a success)
        assert "'painel.market_alerts': submitted" in self.JS
        assert "var saveChain = Promise.resolve();" in self.JS
        assert "if (!r.ok) throw new Error('HTTP ' + r.status);" in self.JS
        assert "lastGood = submitted.slice();" in self.JS
        # the schema row left 🛠️ Global (hidden) but stays served
        from webui.services.settings import SCHEMA, _SCHEMA_BY_KEY
        spec = _SCHEMA_BY_KEY["painel.market_alerts"]
        assert spec["type"] == "rules"
        assert spec.get("hidden") is True
        assert spec in SCHEMA


class TestTheV2218DocsRound:
    """[v2.2.1.8] THE DOCS ROUND — the review-prompt page + the ROADMAP
    redo (the user's asks: the prompt page for other LLMs, and every
    roadmap item with Where/What changes/Result + blank lines).

    [v2.2.2.2] the REVIEW_PROMPTS.md pins retired: the file was removed
    by the v2.2.2.1 round (its content folded into the rounds' own
    commit messages) but these pins survived the deletion and failed
    collection-side on every run since — a stale-test fix, not a
    behavior change."""

    def test_the_review_prompts_page_is_retired_cleanly(self):
        """The file is GONE and nothing references it (docs or code) —
        the honest post-deletion state."""
        p = (REPO / "docs" / "webui" / "REVIEW_PROMPTS.md")
        assert not p.exists()
        for doc in (REPO / "docs" / "webui").glob("*.md"):
            assert "REVIEW_PROMPTS.md" not in doc.read_text(
                encoding="utf-8"), doc.name

    def test_the_roadmap_every_item_carries_the_triad(self):
        """The redo's contract: every open item answers Where · What
        changes · Result, with a blank line between items (the
        reading-again ask)."""
        p = (REPO / "docs" / "webui" / "ROADMAP.md")
        src = p.read_text(encoding="utf-8")
        items = [ln for ln in src.splitlines()
                 if ln.startswith("- [ ] **")]
        assert len(items) >= 30
        for ln in items:
            # every item is followed (in its block) by the three fields
            title = ln.strip()
            block_start = src.index(title)
            block_end = src.index("\n- [ ]", block_start + 1) \
                if "\n- [ ]" in src[block_start + 1:] else len(src)
            block = src[block_start:block_end]
            assert "**Where**" in block, title[:60]
            assert "**What changes**" in block, title[:60]
            assert "**Result**" in block, title[:60]
        # a blank line separates every item block from the next
        lines = src.splitlines()
        for i, ln in enumerate(lines[:-1]):
            if (ln.startswith("- [ ] **")
                    and lines[i + 1].startswith("- [ ]")):
                raise AssertionError(
                    f"missing blank line between items at: {ln[:60]}")
        # the categories every item carries
        assert "The categories" in src
        # the old broken tag (a stray backtick split "[mercado]") is
        # gone — the exact broken form was the backticked `ercado]`
        assert "`ercado]`" not in src


class TestTheV22110Round:
    """[v2.2.1.10] THE LOAD CLOCK + SAVE GENERATION + FAMILY MIRROR +
    THE TERM CHARTS' CLIENT HALF — the round's source pins."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.FINPY = (REPO / "webui" / "services" /
                      "financials.py").read_text(encoding="utf-8")
        self.HOMEPY = (REPO / "webui" / "services" /
                       "home.py").read_text(encoding="utf-8")
        self.APIPY = (REPO / "webui" / "routes" /
                      "api.py").read_text(encoding="utf-8")

    def test_the_load_clock(self):
        """The user's ask ("doesnt show time of loading anymore, not hard
        [now] to say how long it takes"): the building pane carries a
        LIVE elapsed line (data-fin-elapsed, updated every 3s poll) and
        the landed pane carries the ⏱ stamp (finLoadStamp over
        data._load_ms — the whole cold walk from the FIRST fetch)."""
        assert "function finLoadStamp(data)" in self.JS
        assert "function finElapsedTxt(key)" in self.JS
        assert 'data-fin-elapsed="1"' in self.JS
        assert "data._load_ms = Date.now() - _finBuildT0[key];" in self.JS
        assert "html += finLoadStamp(data);" in self.JS
        assert "var _finBuildT0 = {};" in self.JS
        assert ".fin-building-elapsed" in self.CSS
        assert ".fin-load-stamp" in self.CSS

    def test_the_retry_flag(self):
        """The RETRY button rides ?retry=1 (the [v2.2.1.10] grace-window
        force): a fresh bg failure answers _error to every poller for a
        short window (the consume-on-read fix), and the retry re-kicks
        NOW — the button never reads broken for the window's life."""
        assert "var _finForceRetry = {};" in self.JS
        assert "(retry ? '&retry=1' : '')" in self.JS
        assert "_finForceRetry[ticker + ':' + view] = true;" in self.JS
        assert "retry: int = Query(0)," in self.APIPY
        assert "force=bool(retry))" in self.APIPY
        assert 'def overview(self, ticker: str, view: str = "full",\n'                "                 force: bool = False)" in self.FINPY

    def test_the_save_generation_guard(self):
        """openai 4 — a FAILED save's rollback repaint only runs when
        no NEWER submission exists (a queued B still owns the screen;
        the old code repainted A's rollback while B was in flight and
        the server ended with B)."""
        assert "var saveGen = 0;" in self.JS
        assert "var gen = ++saveGen;" in self.JS
        assert "if (gen === saveGen) {" in self.JS
        assert "state.values[KEY] = lastGood.slice();\n" \
               "              render();" in self.JS

    def test_the_busca_family_pill(self):
        """openai 5 / deepseek 9 — the Busca pane resolves the family
        from the row's own SctyCtgyNm and paints the family hue (the F
        variant surpassing the odd-lot rule; the month shade on the
        futures): ONE symbol, ONE color, every surface."""
        assert "function tkFamilyPillHtml(ticker, ctgy, cls)" in self.JS
        assert "tkFamilyPillHtml(tk, r.SctyCtgyNm)" in self.JS
        assert "var TK_FAMILY_COLORS = {" in self.JS
        assert "function futMonthShade(ticker)" in self.JS
        assert "function tkFamilyColor(ticker, ctgy)" in self.JS

    def test_the_market_termo_chart_renderer(self):
        """The tickers 🧮 Termo page's own evolution card — Σ Contratos
        (yellow area, eixo esq.) × Σ Valor (R$, eixo dir.), mounted via
        the same generic renderValChart every chart section rides."""
        assert 'canvas id="tk-extra-termo-chart"' in self.JS
        assert "renderValChart(_tChart, data.chart);" in self.JS

    def test_the_alert_card_honest_empty_states(self):
        """deepseek 6 / openai 3 — the triggered-only card never reads
        as an all-clear on UNVERIFIABLE data: the quote-refresh failure,
        the every-alert-sem-cotação case and the mixed case each name
        their own honest state."""
        assert "Cotações indisponíveis agora" in self.HOMEPY
        assert "sem cotação para" in self.HOMEPY
        assert "alerta(s) sem cotação ficaram sem verificação" \
            in self.HOMEPY
        assert "Não foi possível ler os alertas agora" in self.HOMEPY
        assert "no_quote += 1" in self.HOMEPY

    def test_the_pinnedlock_enter_order(self):
        """deepseek 5/7 — __enter__ ACQUIRES FIRST and flags after (a
        raising acquire must not leak the hand-out pin); the redundant
        __exit__ flag write is gone."""
        assert "self._lk.acquire()\n            self._entered = True" \
            in self.FINPY
        # the old redundant line is gone
        enter_exit = self.FINPY.split("def __exit__")[1].split("def ")[0]
        # the ASSIGNMENT is gone from the exit path (the comment names
        # the retired line; the code must not)
        assert "self._entered = True" not in enter_exit

    def test_the_swr_failure_registry_contract(self):
        """deepseek 1/2 / openai 2 — the failure marker PEEKS (never
        pops on read; every poller sees the SAME error inside the grace
        window) and the TTL covers the client's whole ~12-min poll
        budget (the old 600s expired before the pane gave up)."""
        assert "_SWR_FAILED_GRACE_S = 30.0" in self.FINPY
        assert "_SWR_FAILED_TTL_S = 780.0" in self.FINPY
        assert 'cls._SWR_FAILED.get(f"{ns}|{tk}")' in self.FINPY
        # the consume-on-read pop is gone from the reader
        reader = self.FINPY.split("def _swr_failure")[1].split("def ")[0]
        assert "_SWR_FAILED.pop" not in reader
        assert "if not self._swr_kick(ns, tk, view, fp):" in self.FINPY

    def test_the_cached_at_strip_is_pinned(self):
        """deepseek 4 — the _cached_at strip rides ONE pinned helper
        (the cache layer returns a FRESH json.loads copy per read, so
        the strip never reaches another reader's dict)."""
        assert "def _strip_cached_at(payload" in self.FINPY
        assert "self._strip_cached_at(cached)" in self.FINPY
        assert 'self._strip_cached_at(payload)' in self.FINPY


class TestTheV22111Round:
    """[v2.2.1.11] THE GLOBAL ALERTS SIDEBAR + THE LOAD-CLOCK ABANDON
    CLEANUP + THE BRASÍLIA MONTH SHADE — the round's client-side
    pins."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.BASE = (REPO / "webui" / "templates" /
                     "base.html").read_text(encoding="utf-8")

    def test_the_load_clock_abandon_clears_its_whole_state(self):
        """openai 7 — the abandoned pane (a poll timeout whose tab left
        the document) clears the t0 stamp AND the poll count now (the
        old cleanup only stopped the timer, so a later visit to the
        same (ticker, view) reused the abandoned timestamp and
        reported an inflated ⏱)."""
        cb = self.JS.split("if (!document.body.contains(tab)) {")[1] \
                    .split("finFetchOverview(ticker, view, tab, onReady);")[0]
        assert "delete _finBuildT0[key];" in cb
        assert "delete _finBuildPolls[key];" in cb
        assert "delete _finBuildTimers[key];" in cb

    def test_the_month_shade_reads_brasilias_clock(self):
        """openai 8 — futMonthShade computes the current month in
        São Paulo's timezone (the EXACT mirror of vocab.py's
        future_month_shade), with the local-clock degrade when Intl
        is unavailable — the browser's zone never owns the shade."""
        assert "timeZone: 'America/Sao_Paulo'," in self.JS
        assert "function _spNowMonth() {" in self.JS
        assert "var now = _spNowMonth();" in self.JS
        # the old local-clock read is gone from the shade itself
        shade = self.JS.split("function futMonthShade(ticker) {")[1] \
                      .split("// The family a catalog row's")[0]
        assert "new Date()" not in shade

    def test_the_alerts_sidebar_is_global(self):
        """The user's ask — the ⚠️ Alertas de preço tab rides every
        page's ⚙️ sidebar: the base template carries NO carteira gate
        on it and the JS version bumped (the module's own cache-bust)."""
        assert '00-bootstrap.js?v=192' in self.BASE
        # the trio's top-level home + the panel bridge
        assert "function _alertsById(id) {" in self.JS
        assert "window.__cartAlertsRender = renderAlertsSection;" \
            in self.JS
        # the sidebar's own nav sync never hides it (no data-sp-page
        # twin on the alerts button — pinned in the rail-sections test)
        assert 'data-sp-sec="alerts"\n                data-sp-page="carteira"' \
            not in self.BASE


# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.12] THE ROUND — the 💼 Carteira manager subtab, the two
# scope-selectable widgets, the alerts' paste twin, the honest-aligned
# tables, and the 🔧-after-🛠️ rail order.
# ══════════════════════════════════════════════════════════════════════════

class TestTheV22112Round:
    """The round's client contracts (source pins)."""

    @classmethod
    def setup_class(cls):
        cls.JS = WEBUI_JS
        cls.BASE = (REPO / "webui" / "templates" / "base.html"
                    ).read_text(encoding="utf-8")
        cls.CSS = (REPO / "webui" / "static" / "css" / "app.css"
                   ).read_text(encoding="utf-8")

    def test_the_ports_family_subtab(self):
        """The user's ask: "create new subtab for ⭐Carteiras and change
        icon to 💼 Carteira" — the manager's family strip carried the
        💼 Carteira tab (right after ⭐ Carteiras), the section builder
        renders the two families off ONE flat st.alerts, and the CSS
        chip filter owns the ports family.
        [v2.2.1.15] U8 — THE SUBTAB MERGED INTO ⭐ CARTEIRAS (the
        user's ask): the 💼 chip retired (the strip reads stars →
        alerts directly); the ports SECTION stays (its 💼 header +
        builder + the flat st.alerts contract below), rendered INSIDE
        the ⭐ Carteiras tab (the CSS shows both sections under
        data-subsec="stars"). A stale 'ports' pick falls back to the
        first family — never a blank body."""
        assert "['ports', 'Carteira']" not in self.JS
        assert "f[0] === 'ports' ? iconFor('ports')" not in self.JS
        assert "ports: '💼'" in self.JS
        assert "var _hmFamilySec = function(opts)" in self.JS
        assert "fam: 'ports', icon: '💼', label: 'Carteira'" in self.JS
        assert "fam: 'alerts', icon: iconFor('alert')" in self.JS
        # the partial drag — dragging inside one family's list
        # reorders only that family's keys inside the flat st.alerts
        assert "var partial = (which === 'alerts' || " \
               "which === 'ports');" in self.JS
        assert "which === 'ports' ? st.cartCatalog : st.alertCatalog" \
            in self.JS
        assert "st.alerts.filter(function(k) {" in self.JS
        # the state wiring — the cart catalog rides both loaders
        assert "cartCatalog: []" in self.JS
        assert "st.cartCatalog = d.cart_catalog || [];" in self.JS
        assert "window._homeData.cart_catalog" in self.JS
        # the merged CSS chip filter — BOTH sections under "stars"
        assert '[data-hm-body][data-subsec="stars"] ' \
               '.cart-manage-sec[data-hm-sec="stars"]' in self.CSS
        assert '[data-hm-body][data-subsec="stars"] ' \
               '.cart-manage-sec[data-hm-sec="ports"]' in self.CSS
        assert 'if (_fams.indexOf(fam) < 0) fam = _panelSubsec = ' \
               '_fams[0];' in self.JS
        assert '#sp-manage-body[data-subsec="stars"] ' \
               '.cart-manage-sec[data-hm-sec="ports"]' in self.CSS

    def test_the_port_widget_renderer(self):
        """The 💼 resumo card renders its own shell (the sim widget's
        pattern): the account select + the 2-column KPI grid; the
        select re-scopes through /api/webui/portfolio/resumo; every
        cell carries its note as the TOOLTIP (the user's ask:
        "instead of text after value, just use it as tooltip").
        [v2.2.1.13] openai 4 + 6 — the ONE scoped read
        (_hsScopeRead) owns every flight: the select's change AND the
        boot path's persisted-scope re-read ride it, and a failed JSON
        answer paints the honest error state."""
        assert "function homePortCard(card, width)" in self.JS
        assert "function homePortRenderBody(cardData)" in self.JS
        assert "function _hsScopeRead(cardData, kind)" in self.JS
        assert "'/api/webui/portfolio/' + (isPort ? 'resumo'" \
            " : 'proventos')" in self.JS
        assert "j.ok === false || j._error" in self.JS
        assert "home-port-grid" in self.JS
        assert "home-port-cell" in self.JS
        # the 2-column grid CSS + the tooltip contract
        assert "grid-template-columns: repeat(2, minmax(0, 1fr))" \
            in self.CSS
        assert ".home-port-cell {" in self.CSS
        assert "title=\"" in self.JS
        # the grid dispatch + the boot after the grid lands
        assert "m.d.key === 'port')" in self.JS
        assert "homePortCard(m.d, e.width)" in self.JS
        assert "homePortRenderBody(_portCardData)" in self.JS
        # the persisted-scope re-read at boot (a fresh payload's "all"
        # seed never paints under another scope's selection)
        assert "_hsScopeRead(_portCardData, 'port');" in self.JS
        # the scope normalizes against the offered set
        assert "function _hsNormScope(cur, accounts, users, starOnly)" \
            in self.JS  # [v2.2.1.18] starOnly — the resumo's ⭐-only set

    def test_the_heat_widget_renderer(self):
        """The 🔥 Proventos ano × mês card owns its renderer too — the
        account select re-scopes the heatmap through
        /api/webui/portfolio/proventos (the ONE scoped read's heat
        flight — [v2.2.1.13] the error state rides it)."""
        assert "function homeHeatCard(card, width)" in self.JS
        assert "function homeHeatRenderBody(cardData)" in self.JS
        assert "_hsScopeRead(cardData, 'heat')" in self.JS
        assert "_hsScopeRead(_heatCardData, 'heat');" in self.JS
        assert "m.d.key === 'div_heat')" in self.JS
        assert "homeHeatCard(m.d, e.width)" in self.JS
        assert "homeHeatRenderBody(_heatCardData)" in self.JS
        # the shared scope-options builder (the sim vocabulary)
        assert "function _hsScopeOptions(cur, accounts, users, " \
            "starOnly)" in self.JS  # [v2.2.1.18] the shared builder's mode
        assert "'>👤 ' + esc(u.name || 'usuário')" in self.JS
        # [v2.2.1.17] U3 — THE FULL-CATALOG OFFERED SET (the user's
        # ask: "display users 👤 not only the ⭐ accounts"): every user
        # and every account ride the select (the ⭐ badge marks the
        # starred ones; the starred read first), and the pick PERSISTS
        # via localStorage (one key per widget — the "after i select an
        # ⭐ it doesnt save" report retired). The v2.2.1.13 ⭐-only
        # filter is GONE (its two guard lines must not come back).
        assert "if (!starUsers[u.id]) return;" not in self.JS
        assert "if (!a.watch) return;" not in self.JS
        assert "starFirst.forEach(function(a) {" in self.JS
        assert "_hsLoadScope('webui.scope.port', 'all')" in self.JS
        assert "_hsSaveScope('webui.scope.port', _homePortScope)" in self.JS
        assert "_hsSaveScope('webui.scope.heat', _homeHeatScope)" in self.JS

    def test_the_alerts_paste_twin(self):
        """openai 1 (on v2.2.1.11) — the alerts' money mask carries the
        Carteira's own PASTE contract (pasting '0,0432' used to ride
        the cents-fill path '00432' → 4,32 — a 100× error)."""
        assert "el.addEventListener('paste', function(e) {" in self.JS
        assert "setMoney(_alertsParseBr(txt));" in self.JS
        assert "var dec = (v > 0 && v < 1) ? 4 : 2;" in self.JS

    def test_the_rail_order_manage_after_global(self):
        """The user's ask: "on right side bar place 🔧 Gerenciar Painel
        after 🛠️ Global" — the base template's rail carries the 🔧
        button between 🛠️ Global and 🌐 Alertas de mercado."""
        gi = self.BASE.index('data-sp-sec="global"')
        mi = self.BASE.index('data-sp-sec="manage"')
        ki = self.BASE.index('data-sp-sec="market"')
        assert gi < mi < ki

    def test_the_refresh_bridge_guard(self):
        """openai 4 — the bridge only fires while the Carteira that
        armed it is still connected; a settle off the Carteira clears
        it (a stale closure never lingers past the swap)."""
        assert "if (!root || !root.isConnected) return;" in self.JS
        assert "window.__cartRefreshState = null;" in self.JS

    def test_the_versions_bumped(self):
        assert "00-bootstrap.js?v=192" in self.BASE
        assert "app.css?v=190" in self.BASE

    def test_the_boot_normalizes_the_persisted_scope_first(self):
        """[v2.2.1.14] openai 1 (on v2.2.1.13) — the boot path re-read a
        persisted scope BEFORE _hsNormScope checked it against the fresh
        payload's offered set, so a scope that lost its ⭐ fetched its
        own phantom numbers and only then relabeled the select "Todas as
        contas". Both widgets normalize the persisted scope against the
        BOOT payload's accounts/users BEFORE the fetch decision."""
        # the normalization rides _hsNormScope against the boot card's
        # own catalogs, BEFORE the fetch branch
        i_norm = self.JS.index("_homePortScope = _hsNormScope(_homePortScope,")
        i_fetch = self.JS.index("_hsScopeRead(_portCardData, 'port');")
        assert i_norm < i_fetch
        i_norm_h = self.JS.index(
            "_homeHeatScope = _hsNormScope(_homeHeatScope,")
        i_fetch_h = self.JS.index(
            "_hsScopeRead(_heatCardData, 'heat');")
        assert i_norm_h < i_fetch_h

    def test_the_alert_rows_speak_the_flagless_columns(self):
        """[v2.2.1.14] the user's report ("last updated messed a bit
        with its CSS after removing icons, its columns are messed, data
        displays in a odd way") — v2.2.1.13 dropped the per-entry icon
        span but the grids kept the 22px flag column it owned: the code
        fell in the dead gutter and every following span shifted one
        column. The base row and the compact family speak the flagless
        row's own columns now."""
        # the base row: code · value · due (+ bal) — no dead 22px gutter
        assert "grid-template-columns: minmax(44px, auto) " \
            "minmax(0, 1fr) auto auto;" in self.CSS
        assert "grid-template-columns: 22px" not in self.CSS
        # the compact two-line family: code · value on line one, the
        # due spanning the FULL second line
        assert ".home-alert-compact .home-alert-item {" in self.CSS
        assert "grid-template-columns: minmax(44px, auto) " \
            "minmax(0, 1fr);\n" in self.CSS
        i_due = self.CSS.index(".home-alert-compact .home-alert-item "
                               ".alert-due {")
        assert "grid-column: 1 / -1;" in self.CSS[i_due:i_due + 400]
        assert "grid-column: 2 / -1" not in self.CSS
        # the row markup carries no per-entry flag span
        i_row = self.JS.index("'<span class=\"alert-code\">'")
        assert "it.flag" not in self.JS[i_row - 400:i_row + 400]



# ══════════════════════════════════════════════════════════════════════════
# [v2.2.1.15] THE BASELINE-GATES + COMPOSITE + WRITEBACK ROUND — the seven
# review fixes ride their own behavioral suites (test_carteira /
# test_carteira_perf / test_extra_tab); these pins carry the round's
# static surfaces: the macro composite, the resumo's three groups, the
# placement writeback, the logo's 2× slot, the merged ⭐ tab, the hidden
# KPIs by category and the digest's degraded note.
# ══════════════════════════════════════════════════════════════════════════

class TestTheV22115Round:
    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.BASE = (REPO / "webui" / "templates" / "base.html").read_text(
            encoding="utf-8")
        self.HOME = (REPO / "webui" / "services" / "home.py").read_text(
            encoding="utf-8")

    def test_the_macro_widget_in_avisos(self):
        """[v2.2.1.16] THE USER'S ASK (the revert + the widget): the
        composite is GONE — the 📈 KPIs macro family renders its
        INDIVIDUAL cards again (homeMacroCard, the pre-v2.2.1.15
        contract; no _mc flags, no fit migration, no fit PUT) — and
        the curated twelve ride their own ⚠️Avisos widget instead
        (the macro key of _ALERT_CATALOG; the purpose-built 2-col
        shape with THREE indicators per row and the smaller
        fonts)."""
        # the composite's machinery is gone — no renderer, no flags,
        # no skip, no fit
        assert "function homeMacroCompositeCard" not in self.JS
        assert "data-painel-composite=\"macro\"" not in self.JS
        assert "e._mc = true;" not in self.JS
        assert "entries.filter(function(e) { return !e._mc; })" not in self.JS
        assert "_mcFit" not in self.JS
        assert "if (_mcFitSaved) {" not in self.JS
        assert "'home-macro-grid'" not in self.CSS
        assert ".home-macro-cell" not in self.CSS
        # the individual cards render again
        assert "if (m.w === 'macro') html += homeMacroCard(m.d, e.width);" \
            in self.JS
        # the ⚠️Avisos widget — the catalog entry + the renderer + the
        # 3-per-row smaller-font cells
        assert '"macro", "📊 Indicadores macro"' in self.HOME
        assert "homeMacroWidgetCard(m.d, e.width)" in self.JS
        assert 'data-painel-id="alert:macro"' in self.JS
        assert "home-macro-widget-row" in self.CSS
        assert "grid-template-columns: repeat(3, minmax(0, 1fr));" \
            in self.CSS
        assert ".home-macro-widget-lbl" in self.CSS
        assert ".home-macro-widget-val {" in self.CSS
        assert "font-size: 12.5px; font-weight: 600;" in self.CSS
        # the widget reads the SAME pass the individual cards do
        assert "_MACRO_WIDGET_ROWS" in self.HOME
        i = self.HOME.index("_MACRO_WIDGET_ROWS")
        block = self.HOME[i:i + 700]
        assert '("tr", "meta_selic", "selic_mercado_12m")' in block
        assert '("ipca_mes", "ipca_12m", "ipca_ano")' in block
        assert '("igpm_mes", "igpm_12m", "igpm_ano")' in block
        assert '("inpc_mes", "inpc_12m", "inpc_ano")' in block
        assert "macro_keys + _widget_extra" in self.HOME

    def test_the_resumo_flat_grid_restored(self):
        """[v2.2.1.16] THE USER'S REVERT — the 💼 Carteira (resumo)
        card renders its FLAT six-cell grid again (the pre-v2.2.1.15
        contract): one home-port-grid, every cell the same shape, the
        item's own due_br as the tooltip. The v2.2.1.15 three-metric-
        groups take (the hero pair + the titled Resultados section)
        left with the round that added them."""
        assert "home-port-hero-row" not in self.JS
        assert "home-port-hero" not in self.JS
        assert "<span>📈 Resultados</span></div>" not in self.JS
        assert ".home-port-hero {" not in self.CSS
        assert ".home-port-sec-title {" not in self.CSS
        # the flat grid is back — every item the same cell shape
        assert "h += '<div class=\"home-port-grid\">' + items.map(function(it) {" \
            in self.JS
        assert "home-port-cell" in self.JS

    def test_the_placement_writeback(self):
        """[v2.2.1.15] U5 — THE KPI GRID POSITION SAVE BUG (caught live
        on the macro overview): the packer's placements lived only in
        the DOM, so a commit saved the UNTOUCHED cards with no
        coordinates (the −1 "never placed" sentinel) and the next pack
        re-flowed them around the moved card — the neighbors slid and
        the arrangement never stuck. Every commit now writes the
        packer's own placement back into the entries."""
        assert "function packInto(entries, cols) {" in self.JS
        assert "var placed = pack(visible, cols);" in self.JS
        assert "if (p) { e.row = p.row; e.col = p.col; }" in self.JS
        # the writeback rides setEntries' loaded branch (drop · resize
        # · hide · the manager's edits — one door). [v2.2.1.16] openai 3
        # — the packer reads the INITIATING grid's LIVE width through
        # _pgGridFor/_pgColsFor (never the first DOM match, never a
        # stale cached count).
        i = self.JS.index(
            "function setEntries(key, entries, dirtyIds, whole, grid)")
        body = self.JS[i:i + 2600]
        assert "packInto(entries, _pgColsFor(g));" in body
        assert "var g = _pgGridFor(key, grid);" in body

    def test_the_logo_double_slot(self):
        """[v2.2.1.15] U1 — the BraFin logo rides 2× the v2.2.1.14 slot
        (26 → 52px, the CSS AND the template's own width/height)."""
        assert "width: 52px; height: 52px; flex-shrink: 0;" in self.CSS
        assert 'width="52" height="52"' in self.BASE
        assert 'width="26"' not in self.BASE

    def test_the_merged_carteiras_tab(self):
        """[v2.2.1.15] U8 — the 💼 Carteira manage subtab retired into
        ⭐ Carteiras: the chip left the family strip, the ports SECTION
        rides inside the stars filter, and a stale pick falls back."""
        assert "['ports', 'Carteira']" not in self.JS
        assert ('#sp-manage-body[data-subsec="stars"] '
                '.cart-manage-sec[data-hm-sec="ports"]') in self.CSS
        assert ('[data-hm-body][data-subsec="stars"] '
                '.cart-manage-sec[data-hm-sec="ports"]') in self.CSS
        assert ("if (_fams.indexOf(fam) < 0) fam = _panelSubsec = "
                "_fams[0];") in self.JS

    def test_the_hidden_kpis_by_category(self):
        """[v2.2.1.15] U7 — the ⚙️'s hidden macro KPIs ride organized by
        category (Juros · Inflação · Câmbio · Índices · Cripto ·
        Commodities), every family its own labeled row."""
        assert "var KPI_CATEGORY = {" in self.JS
        assert "var CAT_ICON = { 'Juros': '🏦'" in self.JS
        assert "'Commodities': '🛢️'" in self.JS
        assert "catOrder.map(function(c) {" in self.JS
        assert "hm-hidden-block" in self.JS

    def test_the_digest_degraded_note(self):
        """[v2.2.1.15] openai 4 — the degraded digest paints its
        partial note ("resumo parcial" + the why), never the
        clean-looking empty book it used to."""
        assert "var degraded = !!(d && d.degraded_book);" in self.JS
        assert "' · resumo parcial'" in self.JS
        assert "Resumo parcial</span>" in self.JS
        assert "a leitura da carteira falhou" in self.JS
        # the server carries the flag
        assert 'out["degraded_book"] = True' in self.HOME


class TestTheV22116Round:
    """The v2.2.1.16 REVIEW-FIX round's source pins — openai 3/4/5/6
    (the grid commit-race fixes, the persistent fit marker, the shared
    layout cleaner) and the query-engine round's universe contracts."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")
        self.BASE = (REPO / "webui" / "templates" / "base.html").read_text(
            encoding="utf-8")
        self.TK = (REPO / "webui" / "services" / "tickers.py").read_text(
            encoding="utf-8")
        self.QE = (REPO / "data_sources" / "b3" / "cotahist" /
                   "query_engine.py").read_text(encoding="utf-8")
        self.SET = (REPO / "webui" / "services" / "settings.py").read_text(
            encoding="utf-8")
        self.HOME = (REPO / "webui" / "services" / "home.py").read_text(
            encoding="utf-8")

    def test_the_baseline_read_owns_the_quotable_universe(self):
        """[v2.2.1.16] openai 1 (HIGH) — closes_on_or_before joins the
        quotable universe (bdi_code IN the share-like set) with a
        deterministic same-day tie-break (ORDER BY symbol, refdate,
        volume, trade_count, close — the walk's last write is the
        day's most-traded print); recent_sessions rides the same scope
        with a guarded close (deepseek 2 + openai 8)."""
        assert "AND bdi_code IN {_BDI_IN}\n                  AND close IS NOT NULL" \
            in self.QE
        assert "ORDER BY symbol, refdate, volume, trade_count, close" \
            in self.QE
        # recent_sessions' scope + the guarded cleanup
        i = self.QE.index("def recent_sessions")
        body = self.QE[i:i + 4000]
        assert "SELECT DISTINCT refdate FROM cotahist\"" in body
        assert "WHERE market_type = 10 AND bdi_code IN {_BDI_IN}" in body
        # the guarded cleanup — the close never raises through the caller
        assert "conn.close()\n        except Exception:" in body
        # the packer's tie-break comment
        assert "volume ASC puts" in self.QE

    def test_the_grid_commit_rides_the_initiating_grid(self):
        """[v2.2.1.16] openai 3 — every mutation passes its OWN grid to
        setEntries (drop · hide · resize · the manager resolves the
        visible pane), and the packer reads the LIVE width at commit
        time (colsOf), never the first DOM match and never a stale
        rAF-cached _pgCols."""
        # the callers pass the initiating grid
        assert "setEntries(d.key, entries, [d.id], false, d.grid);" in self.JS
        assert "setEntries(key, entries, [id], false, grid);" in self.JS
        assert ("setEntries(_rs.key, _rs.entries, [_rs.entry.id], false,"
                "\n                  _rs.grid);") in self.JS
        assert "setEntries(key, entries, [id], false, null);" in self.JS
        # the live-grid resolver + the commit-time column count
        assert "function _pgGridFor(key, grid) {" in self.JS
        assert "function _pgColsFor(grid) {" in self.JS
        assert "if (grid.clientWidth) return colsOf(grid);" in self.JS
        # the pre-load mutations ride the writeback too (openai 4)
        i = self.JS.index("var _mergedKeys = Object.keys(_pending);")
        tail = self.JS[i:i + 900]
        assert "packInto(_layouts[k], _pgColsFor(g));" in tail
        assert "if (_mergedKeys.length) scheduleSave();" in tail

    def test_the_fit_marker_retired_with_the_composite(self):
        """[v2.2.1.16] THE COMPOSITE'S FIT — RETIRED WITH THE MONSTER
        (the user's revert): no fit migration runs on the 📈 KPIs
        macro family anymore, so the openai 5 vocabulary (opts.fit at
        the PUT boundary, _layout_setting's read-back, renderHome's
        persisted marker check) LEFT with it — the settings
        vocabulary shrinks back to rows-only, the pre-v2.2.1.15
        contract."""
        assert "if (!e._mcFit && !(e.opts && e.opts.fit)) {" not in self.JS
        assert "_o.fit = 1;" not in self.JS
        assert "if (_mcFitSaved) {" not in self.JS
        assert ('elif ok == "fit" and ov.strip() == "1":' not in self.SET)
        assert ('opts["fit"] = 1' not in self.SET)
        assert ('if raw_opts.get("fit") == 1:' not in self.HOME)
        assert ('opts_out["fit"] = 1' not in self.HOME)

    def test_the_shared_layout_cleaner(self):
        """[v2.2.1.16] openai 6 — ONE cleanPainelLayout() owns every
        layout PUT: the drag commit, the ✕ hide path (the one that
        shipped window._homeData.layout's client-only flags straight)
        and putLayout all ride the same door."""
        assert "function cleanPainelLayout(layout) {" in self.JS
        # the hide path rides the cleaner
        assert ("var kept = cleanPainelLayout(\n"
                "      layout.filter(function(x) { return x && x.id !== id; }));") \
            in self.JS
        # the drag commit rides the cleaner
        assert "var body = cleanPainelLayout(layout);" in self.JS
        # putLayout rides the cleaner
        assert "var _cleanLayout = cleanPainelLayout(st.layout);" in self.JS

    def test_the_injective_composite_key(self):
        """[v2.2.1.16] openai 7 — the Extra badge's composite key is
        INJECTIVE: a tag ('N' NULL / 'S' value) + escaped '|' encoding,
        never the collision-prone COALESCE(char(1)) || '|' form."""
        assert ("f\"CASE WHEN {c} IS NULL THEN 'N' \"\n"
                "                f\"ELSE 'S' || REPLACE({c}, '|', '||') END\"") \
            in self.TK
        assert 'f"COALESCE({c}, char(1))" for c in grp_cols' not in self.TK

    def test_the_versions_bumped_216(self):
        assert "00-bootstrap.js?v=192" in self.BASE
        assert "app.css?v=190" in self.BASE


class TestTheV2216UserUiRound:
    """[v2.2.1.16] THE USER'S UI ROUND's remaining pins — the caixa
    subtab drops the ⭐ observados box; the usuario/carteira cards' own
    4-col stats grid (the eight reads); the icons on the trio."""

    def setup_method(self):
        self.JS = WEBUI_JS
        self.CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(
            encoding="utf-8")

    def test_the_caixa_subtab_drops_the_watch_box(self):
        """The 💰 Caixa subtab of the user page no longer renders the
        🔎 Tickers Observados box (the user: "no need to have it here")
        — the Contas/IR subtabs keep it (the watchlist is a page-level
        read where the POSITIONS live), and the users wall keeps its
        own box."""
        # the caixa subtab's conditional
        assert "if (tab !== 'caixa') {" in self.JS
        assert "if (tab !== 'caixa') loadCartWatch();" in self.JS
        # the other surfaces keep their own boxes (the v2.2.1.3 ask)
        assert self.JS.count('id="cart-watch-box"') == 3  # empty + wall + user

    def test_the_ucard_stats_grid_answers_four_columns(self):
        """The usuario/carteira cards carry EIGHT reads now — the stats
        grid answers 4 columns so the band reads as two clean rows on
        a wide card."""
        assert ".cart-ucard[data-user] .cart-ucard-stats," in self.CSS
        assert "grid-template-columns: repeat(4, 1fr);" in self.CSS


class TestTheV2220Round:
    """[v2.2.2.0] THE REVIEW-FIX + SPINOFF-PREP ROUND — openai's two
    MEDIUMs (the ⭐-only selector's sibling reset + the live-quote
    stale negative cache) pinned BEHAVIORALLY (node executes the
    extracted functions — openai's own coverage note: source-string
    checks let the sibling-reset bug escape), plus the U2 pin (no
    'Todas as contas' in the resumo's select at all)."""

    def setup_method(self):
        self.JS = WEBUI_JS

    # the extraction — brace-matched source of ONE top-level function
    def _fn(self, name):
        src = self.JS
        i = src.index("function " + name + "(")
        depth = 0
        k = src.index("{", i)
        while True:
            if src[k] == "{":
                depth += 1
            elif src[k] == "}":
                depth -= 1
                if depth == 0:
                    return src[i:k + 1]
            k += 1

    def _node(self, script):
        import shutil, subprocess, tempfile, os, json
        node = shutil.which("node")
        if not node:
            pytest.skip("node not available")
        with tempfile.NamedTemporaryFile("w", suffix=".js",
                                         delete=False,
                                         encoding="utf-8") as f:
            f.write(script)
            path = f.name
        try:
            r = subprocess.run([node, path], capture_output=True,
                               text=True, timeout=30)
        finally:
            os.unlink(path)
        assert r.returncode == 0, r.stderr[:500]
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_starred_selection_survives_unstarred_siblings(self):
        """openai M1 (on the .18 round) — BEHAVIORAL: a valid starred
        selection must survive ANY ordering of an unrelated unstarred
        sibling (the .18 bug reset ok to false for every sibling the
        loop walked past, so the pick flicked back to 'all' after
        every render on mixed portfolios)."""
        import json
        fn = self._fn("_hsNormScope")
        cases = [
            # starred selected + unstarred sibling AFTER (openai's own case)
            {"cur": "account:10",
             "accounts": [{"id": 10, "watch": True, "name": "A"},
                          {"id": 20, "watch": False, "name": "B"}],
             "users": [], "starOnly": True, "want": "account:10"},
            # the reverse ordering (openai's own ask: both orders)
            {"cur": "account:10",
             "accounts": [{"id": 20, "watch": False, "name": "B"},
                          {"id": 10, "watch": True, "name": "A"}],
             "users": [], "starOnly": True, "want": "account:10"},
            # a genuinely unstarred selection fences to the first ⭐
            {"cur": "account:20",
             "accounts": [{"id": 10, "watch": True, "name": "A"},
                          {"id": 20, "watch": False, "name": "B"}],
             "users": [], "starOnly": True, "want": "account:10"},
            # a lost id fences to the first ⭐ too (never 'all')
            {"cur": "account:99",
             "accounts": [{"id": 10, "watch": True, "name": "A"}],
             "users": [], "starOnly": True, "want": "account:10"},
        ]
        got = self._node(fn + """
            var C = %s;
            console.log(JSON.stringify(C.map(function(c) {
                return _hsNormScope(c.cur, c.accounts, c.users, c.starOnly);
            })));
        """ % json.dumps([dict((k, v) for k, v in c.items()
                               if k != "want") for c in cases]))
        want = [c["want"] for c in cases]
        assert got == want, (got, want)

    def test_star_only_mode_never_fences_to_all(self):
        """U2 (\"remove the option Todas as contas\") — BEHAVIORAL: with
        ⭐ accounts present, 'all' itself, a user-scope and garbage all
        land on the FIRST ⭐ account (name-sorted — the options' own
        order); with ZERO ⭐ accounts the 'all' consolidated read stays
        (the select hides, the card still answers honest numbers)."""
        import json
        fn = self._fn("_hsNormScope")
        accounts = [{"id": 7, "watch": True, "name": "Zé"},
                    {"id": 3, "watch": True, "name": "Ana"},
                    {"id": 5, "watch": False, "name": "Mid"}]
        cases = [
            {"cur": "all", "want": "account:3"},
            {"cur": "", "want": "account:3"},
            {"cur": "user:2", "want": "account:3"},
            {"cur": "garbage", "want": "account:3"},
            # zero starred: the consolidated read stays
            {"cur": "account:4",
             "accounts": [{"id": 4, "watch": False, "name": "X"}],
             "want": "all"},
        ]
        cases_js = json.dumps(
            [{"cur": c["cur"], "accounts": c.get("accounts")}
             for c in cases])
        out = self._node(fn + """
            var A = %s;
            var C = %s;
            console.log(JSON.stringify(C.map(function(c) {
                var acc = c.accounts || A;
                return _hsNormScope(c.cur, acc, [], true);
            })));
        """ % (json.dumps(accounts), cases_js))
        assert out == [c["want"] for c in cases], (out, cases)

    def test_resumo_select_has_no_todas_as_contas(self):
        """U2 — the starOnly options list carries NO 'Todas as contas'
        option (only the ⭐ accounts); the full-catalog branch (the
        builder's own documented vocabulary — the sim widget's ops-
        aware select rides its own builder) keeps its 'all' first slot.
        """
        import json
        fn = self._fn("_hsScopeOptions")
        accounts = [{"id": 7, "watch": True, "name": "Zé", "user_name": "U"},
                    {"id": 5, "watch": False, "name": "Mid", "user_name": "U"}]
        out = self._node(
            "function esc(s){return String(s);}\n" + fn + """
            var A = %s;
            console.log(JSON.stringify({
                star: _hsScopeOptions('account:7', A, [], true),
                full: _hsScopeOptions('all', A, [], false)
            }));
        """ % json.dumps(accounts))
        assert "Todas as contas" not in out["star"]
        assert "account:7" in out["star"] and "account:5" not in out["star"]
        assert "Todas as contas" in out["full"]
        assert "account:7" in out["full"] and "account:5" in out["full"]

    def test_the_scope_select_builder_is_star_only_and_hides_with_zero_stars(self):
        """[v2.2.2.1] U-B — BEHAVIORAL: the ONE CONTA: select builder
        (both carteira widgets ride it now — the 🔥 heatmap joins the 💼
        resumo's ⭐-only contract, the user's "behave like 💼 Carteira
        (resumo)" ask). Executed under node: with mixed accounts the
        markup offers ONLY the ⭐ accounts (no 'Todas as contas', no
        👤 user scopes, no unstarred accounts), and with ZERO ⭐ the
        builder answers '' (the select hides — the consolidated read
        stays the honest answer)."""
        import json
        fns = (self._fn("_hsScopeOptions") + "\n"
               + self._fn("_hsScopeSelect"))
        accounts = [{"id": 7, "watch": True, "name": "Zé", "user_name": "U"},
                    {"id": 5, "watch": False, "name": "Mid", "user_name": "U"}]
        out = self._node(
            "function esc(s){return String(s);}\n" + fns + """
            var A = %s;
            var U = [{id: 'u1', name: 'U'}];
            console.log(JSON.stringify({
                star: _hsScopeSelect('home-heat-acc', 'home-heat-acc',
                                      'Conta da heatmap', 'account:7',
                                      A, U, true),
                zero: _hsScopeSelect('home-heat-acc', 'home-heat-acc',
                                    'Conta da heatmap', 'all',
                                    [{id: 5, watch: false, name: 'Mid'}],
                                    U, true)
            }));
        """ % json.dumps(accounts))
        # the ⭐-only markup — the heatmap's own ids + aria label
        assert 'id="home-heat-acc"' in out["star"]
        assert 'aria-label="Conta da heatmap"' in out["star"]
        assert "Todas as contas" not in out["star"]
        assert "account:7" in out["star"] and "account:5" not in out["star"]
        assert "u1" not in out["star"]          # no 👤 user scopes
        # zero ⭐ — the select hides entirely
        assert out["zero"] == ""

    def test_the_heat_renders_years_even_with_an_empty_selector(self):
        """[v2.2.2.2] openai's .1 review — the ZERO-STAR/NON-EMPTY-YEARS
        case, pinned as a complete rendering path: the select HIDES at
        zero ⭐ but the renderer PROCEEDS — the years table always
        rides (the consolidated read answers; the selector never gates
        it)."""
        i = self.JS.index("function homeHeatRenderBody")
        seg = self.JS[i:i + 2000]
        # the selector is built FIRST…
        assert "var h = _hsScopeSelect('home-heat-acc'" in seg
        # …and the ONLY bail before the years table is the YEARS-payload
        # guard (its own empty-state) — there is no early return keyed
        # on the SELECTOR between the two (zero ⭐ → h === '', the
        # table still renders)
        sel_i = seg.index("var h = _hsScopeSelect")
        years_i = seg.index("h += '<div class=")
        between = seg[sel_i:years_i]
        self_or_none = [ln for ln in between.splitlines()
                        if ln.strip().startswith("if (") and
                        "return" in ln]
        assert not self_or_none, self_or_none
        assert "if (!hm.years || !hm.years.length) {" in between
        # the years path CONCATENATES onto h (selector or none) — the
        # table always rides
        assert "hm.years.forEach(function(y)" in seg

    def test_the_heat_widget_wires_the_star_only_select(self):
        """[v2.2.2.1] U-B — the WIRING pin: homeHeatRenderBody (and its
        boot twin) call the shared builders with the ⭐-only flag — the
        heatmap's own select is star-only exactly like the resumo's
        (the user's ask; the render body is DOM-bound so the behavioral
        test covers the builder, this pin covers the call)."""
        i = self.JS.index("function homeHeatRenderBody")
        seg = self.JS[i:i + 2500]
        assert "_hsNormScope(_homeHeatScope, accounts, users, true)" in seg
        assert "_hsScopeSelect('home-heat-acc'" in seg
        assert "'home-heat-acc',\n                         'Conta da heatmap', _homeHeatScope," in seg
        # the boot twin (renderHome's persisted-scope re-read) — star-only
        j = self.JS.index("_heatCardData.users || [], true)")
        assert "_hsNormScope(_homeHeatScope," in self.JS[j - 400:j + 60]


class TestTheV2224AlignmentRound:
    """[v2.2.2.4] F7/F8/U1 — the column headers wear the ROWS' own
    tracks (one modifier class per shape, picked by the renderer from
    the rows it labels); the carteira 🕵️ table rides the 🏢 card's
    column vocabulary; the proventos-mix 🍩 pair rides ONE builder +
    ONE palette."""

    def _js(self, name):
        return (REPO / "webui" / "static" / "js" / "modules" /
                name).read_text(encoding="utf-8")

    def test_the_cols_header_wears_the_rows_own_tracks(self):
        """F7 — the CSS: the header carries per-shape modifier classes
        whose templates MIRROR the rows' (the old generic
        44/auto/auto/auto/1fr matched neither the cluster shape nor
        the has-ex one — the labels drifted off the cells).
        [v2.2.2.4-fix1] the SPLAYOUT KILLED: the header reads START
        like every row under it (no justify-content: space-between on
        .home-alert-cols — that was the misalignment the user kept
        seeing: the header splayed its labels across the leftover
        width while the rows sat at start), the tails are 1fr on BOTH
        shapes, and the cluster tracks tightened for the 2-column fit
        (Volume Total → Volume · dd/mm week · 11px volume)."""
        import re as _re
        css = _CSS
        # [v2.2.2.5] THE FIXED-TRACK ALIGNMENT — the headers AND every
        # row ride the SAME fixed px tracks (the auto tracks were the
        # root cause: every row is its own grid and sized its columns
        # by its own content, so the columns sat at different x on
        # every row and the header matched neither). The exact shared
        # template is pinned on BOTH surfaces, shape by shape.
        # the cluster shape: Ticker(52) · Lado(56) · Reg.(34) ·
        # Semana(52, dd/mm/aa) · Volume(1fr) — header AND rows
        assert (".home-alert-cols.home-alert-cols-cluster {" in css
                and "grid-template-columns: 52px 56px 34px 52px "
                "minmax(0, 1fr);" in css)
        m3 = _re.search(
            r"\.home-alert-item\.home-alert-cluster \{[^}]*\}", css)
        assert m3 and ("grid-template-columns: 52px 56px 34px 52px"
                       in m3.group(0)), (
            "the cluster ROW must ride the SAME fixed tracks as the "
            "header — the alignment contract")
        # the has-ex shape: Ticker(52) · Tipo(44) · DPA(72) ·
        # Data ex(58, dd/mm/aaaa at 10.5px — the [v2.2.2.6] fit ask)
        # · Data pag.(the 44px-min tail) — header AND rows
        assert (".home-alert-cols.home-alert-cols-ex {" in css
                and "grid-template-columns: 52px 44px 72px 58px "
                "minmax(44px, 1fr);" in css)
        m2 = _re.search(
            r"\.home-alert-item\.home-alert-has-ex \{[^}]*\}", css)
        assert m2 and "52px 44px 72px 58px minmax(44px, 1fr)" \
            in m2.group(0)
        # the TABBED rows ride the same template (the old tabbed
        # space-between splay — the leftover spread BETWEEN the tracks
        # — is dead) and every cell ellipsizes into its fixed track
        m4 = _re.search(
            r"\.home-alert-tabbed \.home-alert-item"
            r"\.home-alert-has-ex \{[^}]*\}", css)
        assert m4 and "52px 44px 72px 58px minmax(44px, 1fr)" \
            in m4.group(0)
        assert "justify-content: space-between" not in m4.group(0)
        # the tabbed cards' rows wear the 6px gap + space-3 padding —
        # the header riding the same card mirrors BOTH
        assert ".home-alert-tabbed .home-alert-cols {" in css
        assert "padding: 5px var(--space-3) 3px;" in css
        # the base header no longer carries a one-size template that
        # matches no row
        assert ("grid-template-columns: minmax(44px, auto) auto auto "
                "auto minmax(0, 1fr);" not in css)
        # [v2.2.2.4-fix1] THE SPLAYOUT KILLED — the header sits at START
        # like the rows, never space-between (the misalignment driver)
        m = _re.search(r"\.home-alert-cols \{[^}]*\}", css)
        assert m, "the .home-alert-cols base block must exist"
        assert "justify-content: space-between" not in m.group(0)
        # every label ellipsizes into its own track (a long label can
        # never push a column again)
        assert ".home-alert-cols span {" in css
        # the cluster ROW rides the same 6px gap
        assert m3 and "gap: 6px" in m3.group(0)
        # the 2-COLUMN FIT: the volume cell's 11px font + the ellipsis
        # guard (the user's ask: "reduzing volume font size a littel bit")
        assert ".home-alert-item.home-alert-cluster .alert-vol {" in css
        assert "font-size: 11px;" in css
        # [v2.2.2.5] the payment-fallback marker (deepseek's ask):
        # a com/ex date under the "Data pag." header reads muted
        assert ".home-alert-item .alert-due.alert-due-fb {" in css

    def test_the_delete_button_and_the_manage_head(self):
        """[v2.2.2.4-fix1] the 🚫 per-entry delete + the ⚠/🌐 cards'
        header-as-⚙️-door (the user's asks): the row-level button rides
        OUTSIDE the anchor, the delegated wiring lives in the grid
        boot, and the manage head carries its own affordance."""
        js30 = self._js("30-ticker-tools.js")
        js50 = self._js("50-grid-system.js")
        css = _CSS
        assert 'class="home-alert-del"' in js30
        assert "data-del-watch=" in js30
        assert "data-del-rule=" in js30
        # the price-alert delete rides the endpoint by id; the market
        # rule is filtered out of painel.market_alerts on identity
        assert "'/api/webui/portfolio/alerts/' +" in js50
        assert "'painel.market_alerts'" in js50
        assert "data-del-rule" in js50
        # the manage head: the attr names the section; the wiring
        # calls window.__spOpen
        assert "data-manage-open=" in js30
        assert "window.__spOpen('" not in js30  # the wiring lives in 50
        assert "window.__spOpen(sec)" in js50
        # the CSS family
        assert ".home-alert-del {" in css
        assert ".home-alert-del:hover {" in css
        assert ".home-card-manage .home-card-head[data-manage-open] {" in css

    def test_the_v2225_delete_guards_and_markers(self):
        """[v2.2.2.5] the review-wave pins: the market-rule delete
        guards its GET (a failed read can never wipe the rules) + drops
        ONE occurrence (identical twins survive); the Data-pag fallback
        marker rides the payload flag; the carteira cluster table
        carries th-num headers + the week_c compact year + the zero-vol
        rule; the sim strip reads vendas − compras and hides without
        both sides; _provFilterState lives next to its consumer."""
        js30 = self._js("30-ticker-tools.js")
        js50 = self._js("50-grid-system.js")
        js70 = self._js("70-carteira-page.js")
        js40 = self._js("40-sim-widgets.js")
        js60 = self._js("60-alerts-global.js")
        # (a) the GET guard: .ok + Array before any PUT
        assert "if (!r.ok) { throw new Error('settings read failed'); }" \
            in js50
        assert "Array.isArray(cur)" in js50
        # (b) ONE occurrence: the dropped flag drops only the first
        # identical match
        assert "var dropped = false;" in js50
        assert "if (!dropped &&" in js50
        # the fallback marker (due_fb) rides the renderer
        assert "alert-due-fb" in js30
        assert "it.due_fb" in js30
        # the carteira cluster table: th-num on the numeric headers +
        # week_c (dd/mm/aa) + the zero-volume rule
        # [v2.2.2.6] Registros rides th-pill too (the label sat adrift
        # in a 291px auto column — the count column shrinks to its
        # content, the label over the data)
        assert ('<th>Ticker</th><th>Lado</th>'
                '<th class="th-num th-pill">Registros</th>' in js70)
        assert "r.week_c" in js70
        assert "typeof r.vol === 'number'" in js70
        # the sim strip: vendas − compras + the both-sides gate (the
        # widget + the panel read the same contract)
        for js in (js40, js70):
            assert "var hasBuy = (j.trades || []).some" in js
            assert "hasBuy && hasSell" in js
            assert "Σ vendas − Σ compras" in js
        # the cluster vol zero rule on the card renderer
        assert "typeof it.vol === 'number'" in js30
        # _provFilterState moved next to its consumer (60 owns nothing
        # carteira-proventos anymore; 70 declares it)
        assert "_provFilterState = { type: '', month: '' };" in js70
        assert "var _provFilterState" not in js60

    def test_the_v2226_fit_and_alignment_pins(self):
        """[v2.2.2.6] the user's four fit/alignment asks + the review's
        clip fixes, pinned on the shipped sources: the DPA header +
        chip CENTERED (the proventos pair) · the Data ex/Data pag
        data at 10.5px + the 58px ex track + the 44px-minimum tail (the
        "Data pag." never vanishes at a 2-column width) · the Reg.
        data + label CENTERED + the Semana 10.5px (the cluster) · the
        compact pill on every alert row (a 6-char ticker never clips)
        · the header labels' own titles (an ellipsized label discloses)
        · the deep-linked insiders view boots its loader."""
        js30 = self._js("30-ticker-tools.js")
        js70 = self._js("70-carteira-page.js")
        css = (REPO / "webui" / "static" / "css" /
               "app.css").read_text(encoding="utf-8")
        # (a) the DPA header centered + the chip under it
        assert (".home-alert-cols.home-alert-cols-ex "
                "span:nth-child(3) {\n  text-align: center;\n}") in css
        assert (".home-alert-item.home-alert-has-ex .alert-val {\n"
                "  text-align: center;\n}") in css
        # (b) the smaller date data + the tightened ex track + the
        # 44px-minimum tail (three template sites: base, header,
        # tabbed)
        assert css.count("52px 44px 72px 58px minmax(44px, 1fr)") == 3
        assert (".home-alert-item .alert-ex {\n"
                "  /* [v2.2.2.6] the smaller data font") in css
        assert (".home-alert-item.home-alert-has-ex .alert-due {\n"
                "  /* [v2.2.2.6] the \"Data pag.\" cell's own smaller read") in css
        assert "font-size: 10.5px; color: var(--color-text-sec); " \
            "text-align: right;" in css
        # (c) the cluster's centered Reg. + the smaller Semana
        assert (".home-alert-item.home-alert-cluster .alert-n {\n"
                "  font-family: var(--font-mono); font-size: 12.5px;") in css
        assert "text-align: center;\n}\n.home-alert-item.home-alert-cluster " \
            ".alert-wk {" in css
        assert (".home-alert-cols.home-alert-cols-cluster "
                "span:nth-child(3) {\n  text-align: center;\n}") in css
        # (d) the compact pill on every alert row (the 6-char ticker)
        assert (".home-alert-item .alert-tk .v-pill {\n"
                "  padding: 1px 5px;\n  font-size: 10.5px;\n}") in css
        # (e) the header labels carry their own full-text titles (the
        # renderer writes <span title="LABEL">LABEL</span> — the
        # ellipsized narrow-card label discloses on hover)
        assert (chr(39) + '<span title="' + chr(39) + " + valEsc(c) + "
                + chr(39) + '">' + chr(39) + " + valEsc(c) + "
                + chr(39) + "</span>" + chr(39)) in js30
        # (f) the painel cluster week rides week_c first
        assert "it.week_c || it.week_br || '—'" in js30
        # (g) the deep-linked insiders view runs its loader on boot
        assert "if (st.view === 'insiders') loadInsiders();" in js70

    def test_the_cluster_volume_wears_the_side_color(self):
        """[v2.2.2.4-fix1] the 🏢 cluster row's volume reads GREEN on
        compra / RED on venda (the user's ask) — the renderer wraps
        the vol span with the val-pos/val-neg class by the row's own
        side, and the carteira 🕵️ table matches."""
        js30 = self._js("30-ticker-tools.js")
        js70 = self._js("70-carteira-page.js")
        # [v2.2.2.5] the zero-guard: the side's color rides the VALUE
        # (a R$ 0,00 volume wears no green/red on any surface)
        assert "var volCls = '';" in js30
        assert "typeof it.vol === 'number'" in js30
        assert "val-pos' : ' val-neg" in js30
        assert "typeof r.vol === 'number'" in js70

    def test_the_renderer_picks_the_headers_shape(self):
        """F8 — the JS: the renderer reads the rows it labels and
        picks the modifier class (cluster rows → the cluster template ·
        ex-carrying rows → the has-ex one)."""
        js30 = self._js("30-ticker-tools.js")
        assert "items.some(function(x) { return x && x.cluster; })" in js30
        assert "' home-alert-cols-cluster'" in js30
        assert "' home-alert-cols-ex'" in js30
        # the header only renders when the rows' shape has one
        assert "var _sh = items.some(function(x)" in js30

    def test_the_carteira_cluster_table_rides_one_vocabulary(self):
        """U1 — the carteira 🕵️ table's columns match the 🏢 card's
        (Ticker · Lado · Registros · Semana · Volume — the old
        Semana↔Registros order was the card's alone)."""
        js70 = self._js("70-carteira-page.js")
        # [v2.2.2.5] the numeric headers ride th-num (the label sits
        # over its right-aligned cells — the alignment ask)
        assert ('<th>Ticker</th><th>Lado</th>'
                '<th class="th-num th-pill">Registros</th>'
                in js70)
        assert ('<th>Semana</th>'
                '<th class="th-num">Volume</th>'
                in js70)

    def test_the_one_doughnut_builder_css_shape(self):
        """U2/U3 — the proventos-mix pair rides ONE builder + ONE
        palette (the born-twice palette retired with its twin)."""
        js70 = self._js("70-carteira-page.js")
        assert "function buildMixDoughnut(" in js70
        assert "var MIX_COLORS = { div: '#F9CEA2'" in js70
        assert "var MIX_NAMES = { div: 'Dividendos'" in js70
        assert "st.mixChart = buildMixDoughnut(" in js70
        assert "st.tkChart = buildMixDoughnut(" in js70
        assert "var MIX_COLORS2" not in js70
