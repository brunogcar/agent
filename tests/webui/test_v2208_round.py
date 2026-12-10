"""tests/webui/test_v2208_round.py — [v2.2.0.8] the review-3 round (the
user's reports + the combined deepseek/openai review of b20c85d).

  GRIDS     the shared KPI column system (a PageGrids col-1 = one 📈
            macro cell — the 200px floor halved the columns and every
            span read double-wide); the ONE-LINE ⓘ label (the tip
            rides AFTER the name, the house style); the load-gate
            fixes (U1/U2 — the _live preview, the per-card merge, the
            _pending fallback); U3-U9 (the drag row clamp, the DOM
            dedup, the manager refresh signature, the stable ids, the
            width vocabulary, the open/render split, the reset fence).
  PANEL     the 🔧 header buttons retired (🧩 lives in the rail);
            🔧 Gerenciar Painel painel-only; the ➕ Movimentação
            section (the form retired from the <dialog>).
  CARTEIRA  the Lucro KPI coloring (green positive NO plus, red
            negative — client signedKpi + server tone); the stable
            wall ids (u.id/a.id, not names).
  PROVENTOS the Visão geral refactor: the Meta mensal/anual bars, the
            pace = YTD/12 correction, the por ativo donut, the subtab
            URLs, the Meta KPI retired.
  SERVER    the settings latch heals without the mtime workaround;
            the missing file clears the identity unconditionally; the
            preflight malformed-date WARN + the both-failed verdict
            needs BOTH legs; search_remote joins the health book; the
            not_found negative cache; the transport generation fence;
            the sequencer root pin; the module caches carry the data
            root.

Run:  AGENT_TEST_NO_DEPGUARD=1 python3 -m pytest tests/webui/test_v2208_round.py -v
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


# ── the PageGrids core: column math + the one-line label ────────────────

class TestV2208GridCore:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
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
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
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
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")

    def test_the_lucro_kpi_coloring_client(self):
        """The user's ask on BOTH pages: Lucro não realizado/Lucro
        realizado wear the sign's color — green positive (NO plus
        sign), red negative. The usuario row's client-built KPIs ride
        signedKpi (the tone span)."""
        assert "function signedKpi(label, val, tip) {" in self.JS
        assert "signedKpi('Lucro não realizado'" in self.JS
        assert "signedKpi('Lucro realizado'" in self.JS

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


# ── the proventos refactor: Visão geral + the URLs ───────────────────────

class TestV2208ProventosVisao:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    ROUTES = (REPO / "webui" / "routes" / "pages.py"
              ).read_text(encoding="utf-8")

    def test_the_visao_geral_first_tab(self):
        """The restructure: 📊 Visão geral (the KPIs, the two Meta
        bars, the two donuts, the por ativo table) is the FIRST tab;
        📋 Eventos recebidos keeps the heatmap + events table."""
        assert "pill('visao', '📊 Visão geral'," in self.JS
        assert "var tab = st.provTab || 'visao';" in self.JS
        assert "function renderProvVisao(j) {" in self.JS
        # the KPI row renders in the VISÃO pane
        assert "$('cart-prov-visao')" in self.JS

    def test_the_meta_mensal_and_anual_bars(self):
        """The bar pair: 🎯 Meta mensal renda passiva (renamed) + 🎯
        Meta anual renda passiva (its OWN goal — the user: "another
        goal value")."""
        assert "🎯 Meta mensal renda passiva" in self.JS
        assert "🎯 Meta anual renda passiva" in self.JS
        assert "data-goal-edit-year=" in self.JS
        assert "income_goal_year_map" in self.JS

    def test_the_pace_is_ytd_over_12(self):
        """The user's correction: "No ritmo de R$ 4.483,07/mês — YTD
        R$ 4.483,07 em 12 meses" printed the SAME number twice — the
        pace line's own number is the year's monthly AVERAGE
        (YTD ÷ 12), not the annualized YTD/months×12."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert "_pace = _ytd / 12.0" in src
        assert "_ytd / _months_elapsed * 12.0" not in src

    def test_the_por_ativo_donut(self):
        """The donut pair: 🍩 Renda por tipo + 🍩 Renda por ativo side
        by side, both named (the chart AND the table get names)."""
        assert "🍩 Renda por tipo (12m)" in self.JS
        assert "🍩 Renda por ativo (12m)" in self.JS
        assert 'id="prov-tk-chart"' in self.JS
        assert "prov-mix-row" in self.JS
        css = (REPO / "webui" / "static" / "css" / "app.css"
               ).read_text(encoding="utf-8")
        assert ".prov-mix-row" in css

    def test_the_proventos_subtab_urls(self):
        """The user's ask: assign URLs to the tabs — client slugs +
        server slugs + the pill's pushState + the deep-link arming."""
        assert "var PROV_SUB_SLUGS = { visao: 'proventos'" in self.JS
        assert "function pushProvUrl() {" in self.JS
        assert "'proventos-eventos': 'proventos'," in self.JS
        assert "'proventos-sustentabilidade': 'proventos' };" in self.JS
        assert "root.setAttribute('data-provsub', 'eventos');" in self.JS
        assert '"proventos-eventos": "proventos:eventos",' in self.ROUTES
        assert '"proventos-sustentabilidade": "proventos:sust",' \
            in self.ROUTES
        assert '"proventos-previsao": "proventos:previsao",' in self.ROUTES

    def test_the_meta_kpi_is_retired(self):
        """The KPI card that repeated the bar's own number is gone —
        the bars carry the read."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"Meta de renda passiva"' not in src

    def test_income_mix_carries_by_ticker(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"by_ticker": _by_ticker_payload(),' in src


# ── the server round: settings / preflight / fetcher / portfolio ─────────

class TestV2208SettingsLatchHeal:
    """deepseek 5 (the only P1) + openai F4 — the corrupt/unreadable
    latch never healed when the file's mtime didn't change (a
    transient AV lock); the missing-file path left the identity when
    the store was legitimately empty."""

    def test_a_transient_lock_heals_without_the_workaround(
            self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        assert svc.update({"home.cache_seconds": 120})["ok"]
        real_path = st._settings_path()
        mtime = real_path.stat().st_mtime_ns

        class _DeniedPath:
            def stat(self):
                raise PermissionError("AV scan lock")

            def read_text(self, *a, **k):
                raise PermissionError("AV scan lock")

        monkeypatch.setattr(st, "_settings_path", lambda: _DeniedPath())
        svc.get("home.cache_seconds")            # the read latches
        assert svc._load_failed is True
        assert svc.update({"home.cache_seconds": 60})["ok"] is False

        # THE LOCK LIFTS — the file was NEVER rewritten (mtime
        # unchanged): the old identity early-return kept the latch on
        # forever; the store must heal on its own (no workaround).
        monkeypatch.setattr(st, "_settings_path", lambda: real_path)
        assert real_path.stat().st_mtime_ns == mtime
        assert svc.update({"home.cache_seconds": 90})["ok"]
        assert svc._load_failed is False
        assert svc.get("home.cache_seconds") == 90

    def test_the_missing_file_clears_the_identity_unconditionally(
            self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        # a legitimately-empty store: a file with NO overrides loads
        # (values {}) and stamps the identity
        path = st._settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        svc._maybe_reload()
        assert svc._values == {}
        assert svc._loaded_mtime is not None
        assert svc._loaded_path is not None
        # deleted → the identity clears even with empty values (openai
        # F4 — a recreated same-mtime file must not be skipped)
        path.unlink()
        svc._maybe_reload()
        assert svc._loaded_mtime is None
        assert svc._loaded_path is None


class TestV2208Preflight:
    """openai F1 — the malformed migration date WARNs (the old bare
    strptime broke the whole diagnostic response); deepseek 6 — the
    both-failed verdict needs BOTH legs down."""

    def test_a_malformed_live_date_warns(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from data_sources.bcb.sgs import catalog
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        monkeypatch.setattr(catalog, "ODATA_LIVE_DATE", "2026-13-99")
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "ilegais" in c["detail"]

    def test_the_transport_status_reads_the_gate_without_spamming(
            self, monkeypatch, capsys):
        """deepseek 7 — the malformed-constant warning prints ONCE,
        not at panel frequency."""
        import data_sources.bcb.sgs.fetcher as f
        f._GATE_WARNED = False
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        for _ in range(3):
            f.transport_status()
        err = capsys.readouterr().err
        assert err.count("ODATA_LIVE_DATE ilegal") == 1
        f._GATE_WARNED = False


class TestV2208FetcherHealth:
    """openai F3 (the search joins the health book), deepseek 8 (the
    not_found negative cache), openai F2 (the generation fence)."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_failed_search_stamps_the_error(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)

        def _boom(url, params=None, headers=None, timeout=None,
                  follow_redirects=None):
            raise httpx.ConnectError("dead")

        monkeypatch.setattr(f.httpx, "get", _boom)
        r = f.search_remote("Selic")
        assert r["status"] == "unavailable"
        assert f.transport_status()["error_at"]["odata"] > 0.0

    def test_a_serving_search_stamps_the_success(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp

        monkeypatch.setattr(f.httpx, "get", lambda *a, **k: FakeResp(
            {"value": [{"codigo": "11", "nome": "Selic"}]}))
        r = f.search_remote("Selic")
        assert r["status"] == "ok"
        assert f.transport_status()["ok_at"]["odata"] > 0.0

    def test_a_not_found_is_negatively_cached(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        calls = []

        def _not_found(url, params=None, headers=None, timeout=None,
                        follow_redirects=None):
            calls.append(url)
            return FakeResp("Value(s) not found")

        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp
        monkeypatch.setattr(f.httpx, "get", _not_found)
        r1 = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r1["status"] == "not_found"
        r2 = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r2["status"] == "not_found"
        # the second call answered from the NEGATIVE cache (60s)
        assert len(calls) == 1

    def test_the_reset_fences_in_flight_publishes(self):
        """openai F2 — an in-flight fetch that raced the reset cannot
        repopulate the cleared cache."""
        import data_sources.bcb.sgs.fetcher as f
        # simulate a fetch that captured the generation, then the
        # reset lands, then the fetch tries to publish
        gen = f._generation_now()
        f.reset_transport_state()
        assert f._gen_fresh(gen) is False
        assert f._gen_fresh(f._generation_now()) is True


class TestV2208SequencerGuard:
    """openai F5 + deepseek's flake theory — the meta-backfill
    sequencer pins the root it was built under and stops when it
    moves (the worker's own guard cannot see the cross-generation
    case)."""

    def test_the_sequencer_pins_the_root(self):
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "origin_path = _portfolio_path()" in src
        assert ("if _portfolio_path() != origin_path:\n"
                "                    return") in src


def _data_key(pp):
    """The module's own key builder (stable across the tuple-vs-concat
    internals)."""
    return pp._data_root_key()


class TestV2208ModuleCaches:
    """The wandering-flake theory (deepseek) — the module TTL caches
    carry the resolved data root in their keys (a root switch is a
    cache miss, never a cross-root hit)."""

    def test_the_cache_keys_carry_the_root(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "cache_key = (_data_root_key(), scope, cutoff)" in src
        # [v2.2.0.9] G16 — the _ADJ_CACHE key is now CAPTURED ONCE
        # (the old pin was the bug: the publish re-resolved
        # _data_root_key() on its own, so a root switch mid-computation
        # stored root A's snapshot under root B's identity).
        assert 'cache_key = _data_root_key() + "|" + scope' in src
        assert "_ADJ_CACHE[cache_key] = " in src
        assert "def clear_provents_caches()" in src

    def test_a_root_switch_is_a_cache_miss(self, tmp_path, monkeypatch):
        import webui.services.portfolio_provents as pp
        from data_sources._base import catalog

        def _root(name):
            # resolve_data_root answers (root, source) — the tuple the
            # catalog's own data_file indexes
            monkeypatch.setattr(
                catalog, "resolve_data_root",
                lambda: (tmp_path / name, "test"))

        _root("rootA")
        pp._RECV12_CACHE.clear()
        key_a = (_data_key(pp), "scopeA", "2026-01-01")
        pp._RECV12_CACHE[key_a] = (0.0, {"PETR4": 1.0})
        assert key_a in pp._RECV12_CACHE
        # the same scope under a DIFFERENT root is a different key
        _root("rootB")
        assert (_data_key(pp), "scopeA", "2026-01-01") not in pp._RECV12_CACHE


class TestV2208IncomeGoalPayload:
    """The annual goal + the pace correction ride the payload."""

    def test_goal_year_and_pace_ride_the_payload(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert '"goal_year": _goal_year,' in src
        assert '"ytd_pct": (round(_ytd_pct, 1) if _ytd_pct is not None' \
            in src
        assert '_goal_for("portfolio.income_goal_year_map",' in src
        # the settings schema ships the annual keys
        settings = (REPO / "webui" / "services" / "settings.py"
                    ).read_text(encoding="utf-8")
        assert '"portfolio.income_goal_year_map"' in settings
        assert '"portfolio.income_goal_year"' in settings
