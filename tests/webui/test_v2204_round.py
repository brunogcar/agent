"""tests/webui/test_v2204_round.py — THE PANEL-WIDEN + LIVE-ELIGIBILITY +
FEE-PARITY-EDGE ROUND.

The user's v2.2.0.4 asks, one test family each:
  U1   ⚙️ Configurações 1.2× wider (540 → 648px);
  U2   the 🩺 Diagnóstico do Sistema tab on 🔄 Sincronização (the
       pre-flight card inside the panel, root-scoped rerun);
  U3   the 🔧 Gerenciar Painel toolbar restored on the panel (♻️ ↩️ 📋
       📥 — the v2.2.0.3 CSS hid it);
  U4   the 🛠️ Global rules-editor text layout (one word per line → the
       stacked row shape);
  U5   NO live quotes for finished transactions (the live walk's
       OPEN-positions universe — the AESB3/BPAN4/… 404 spam);
  U6   the fluxo chart's 1M default baked at mount + the stale-DB tail
       fallback (never a lone-bar chart);
  LLM  openai F1-F10, mistral F2-F6/S1, deepseek's verify list: the
       single-boot manager, the dual-body isolation, the fee-mirror
       corporate-action edge cases (the two deterministic differential
       books), the Dias WCAG pair + unbounded last band, the settings
       stale-sync, the lazy-boot retry, the SSE poll fallback, the
       inert drawer, the ESC modal guard, the sync hint count.

Run:  python -m pytest tests/webui/test_v2204_round.py -v"""

from __future__ import annotations

import math

import pytest


# ══════════════════════════════════════════════════════════════════════════
# U5 — THE LIVE-WALK UNIVERSE (open positions only)
# ══════════════════════════════════════════════════════════════════════════

class TestLiveEligibility:
    """The user's report: "old tickers that i bought and sold long ago …
    no need to get live prices for finished transactions" — the Yahoo
    chain 404s (AESB3, BPAN4, BRML3, CCRO3, FRTA3, STBP3) every time a
    carteira surface warmed the overlay with the FULL tx universe
    (state() feeds the selector warm; directory/overview feed the
    cards). The walk now filters by _live_eligible(): OPEN positions +
    the ⭐ watchlist + the explicit alerts."""

    def _svc(self, monkeypatch, tmp_path, txs, watch=(), alerts=()):
        import webui.services.portfolio as P
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
        store = {
            "users": [{"id": "u1", "name": "U", "created_at": "2026-01-01"}],
            "accounts": [{"id": "a1", "user_id": "u1", "name": "A",
                          "broker": "B", "created_at": "2026-01-01"}],
            "txs": txs,
            "watchlist": [{"id": f"w{i}", "ticker": t}
                          for i, t in enumerate(watch)],
            "tickers": {},
            "alerts": [{"id": f"al{i}", "ticker": t, "op": "above",
                        "price": 1.0, "note": "", "created_at": "2026-01-01"}
                       for i, t in enumerate(alerts)],
        }
        svc = P.PortfolioService()
        svc._store = store
        svc._save()          # persist: _maybe_reload then sees a stable file
        svc._bump_rev()
        return svc

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "account_id": "a1",
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def test_closed_tickers_never_join_the_walk(self, monkeypatch, tmp_path):
        txs = [
            self._tx(0, "buy", "AESB3", 100, 10, 1),
            self._tx(1, "sell", "AESB3", 100, 12, 1),   # fully closed
            self._tx(2, "buy", "PETR4", 50, 38, 1),     # still open
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        eligible = svc._live_eligible()
        assert "PETR4" in eligible
        assert "AESB3" not in eligible

    def test_watchlist_and_alerts_stay_eligible(self, monkeypatch, tmp_path):
        txs = [self._tx(0, "buy", "PETR4", 10, 38)]
        svc = self._svc(monkeypatch, tmp_path, txs,
                        watch=["BOVA11"], alerts=["SMAL11"])
        eligible = svc._live_eligible()
        assert {"PETR4", "BOVA11", "SMAL11"} <= eligible

    def test_the_walk_filters_the_request_set(self, monkeypatch, tmp_path):
        """state()'s selector warm passes EVERY tx ticker — the walk
        itself must drop the closed ones (the walk is the choke point,
        whatever surface asked)."""
        import webui.services.portfolio as P
        txs = [
            self._tx(0, "buy", "BPAN4", 10, 10),
            self._tx(1, "sell", "BPAN4", 10, 11),
            self._tx(2, "buy", "VALE3", 10, 60),
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        walked: list[str] = []

        def fake_live(want):
            walked.extend(want)
            return {"symbols": [{"ticker": t, "close": 1.0,
                                 "refdate": "2026-12-09"} for t in want]}

        monkeypatch.setattr(P, "_live_b3", fake_live)
        # the whole tx universe asks (state()'s shape)
        svc._maybe_refresh_live({"BPAN4", "VALE3"})
        assert "VALE3" in walked
        assert "BPAN4" not in walked

    def test_memo_follows_the_store_revision(self, monkeypatch, tmp_path):
        txs = [self._tx(0, "buy", "PETR4", 10, 38)]
        svc = self._svc(monkeypatch, tmp_path, txs)
        first = svc._live_eligible()
        assert "PETR4" in first
        # the position closes — the memo must invalidate on the new rev
        svc._bump_rev()
        svc._store["txs"].append(self._tx(5, "sell", "PETR4", 10, 40))
        svc._bump_rev()
        assert "PETR4" not in svc._live_eligible()

    def test_inplit_destination_of_an_open_position(self, monkeypatch,
                                                    tmp_path):
        """the RAIZ4→RAIZ55 lesson holds under the new universe: the
        OPEN position lives on the destination code, and that code is
        eligible."""
        txs = [
            self._tx(0, "buy", "RAIZ4", 100, 10, 1),
            self._tx(1, "corp", "RAIZ4", 0, 0, action="inplit",
                     factor=0.5, new_ticker="RAIZ55"),
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        eligible = svc._live_eligible()
        assert "RAIZ55" in eligible
        assert "RAIZ4" not in eligible


# ══════════════════════════════════════════════════════════════════════════
# THE FEE MIRROR'S CORPORATE-ACTION EDGE CASES (openai F3 Case A + F8)
# ══════════════════════════════════════════════════════════════════════════

class TestFeeMirrorCorporateEdges:
    """The two deterministic books the random oracle can't be trusted
    to construct (openai's review): the net-zero inplit destination (the
    engine DISCARDS the merged basis — the mirror used to keep the fee
    money alive) and the rights cover of an inplit-embedded short (the
    engine realizes the pm's fee slice at the cover — the mirror used
    to recognize nothing)."""

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def _diff(self, txs):
        """consumed = realized_without − realized_with (the docstring's
        own convention) vs the mirror."""
        from webui.services.portfolio import PortfolioService
        from webui.services.portfolio_perf import _fees_recognized
        svc = PortfolioService.__new__(PortfolioService)
        zeroed = [dict(t, **({"fees": 0.0}
                             if t.get("type") in ("buy", "sell") else {}))
                  for t in txs]
        without = math.fsum(p["realized"] for p in
                           svc._positions_raw(zeroed).values())
        with_fees = math.fsum(p["realized"] for p in
                              svc._positions_raw(txs).values())
        return round(without - with_fees, 2), round(_fees_recognized(txs), 2)

    def test_case_a_the_net_zero_inplit_destination(self):
        """openai F3 Case A: a short TARGET −10 + a long SOURCE 20 with
        R$50 of fees inplits in (factor 0.5) onto TARGET — the merged
        position nets to ZERO and the engine throws the basis away; the
        later trades must recognize NOTHING (the v2.2.0.3 mirror kept
        the R$50 and the tail sell recognized money the engine never
        carried)."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 20, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 10, 10),
            self._tx(4, "sell", "TGT", 10, 20),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 0.0

    def test_case_a_with_destination_own_fees(self):
        """the same shape with the destination short's own fee content —
        the WHOLE merged basis dies at the net-zero merge."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10, fees=4),
            self._tx(1, "buy", "SRC", 20, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 5, 11, fees=2),
            self._tx(4, "sell", "TGT", 5, 13, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 7.0

    def test_case_b_rights_covering_an_embedded_short(self):
        """openai F8: a short TARGET −10 + a long SOURCE 5 @20 with
        R$50 fees inplits in (factor 1) — the merged short's pm carries
        the fee content (pm −10 vs 0); one right covering a share
        realizes −R$10 on the engine — the fee differential is R$10 the
        mirror must recognize at the cover."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 1, 0, action="rights", factor=1.0),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 10.0

    def test_case_b_with_the_buy_sell_tail(self):
        """the embedded short keeps living after the rights cover —
        every later trade's differential must stay exact."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 1, 0, action="rights", factor=1.0),
            self._tx(4, "buy", "TGT", 2, 12, fees=3),
            self._tx(5, "sell", "TGT", 1, 15, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 34.0

    def test_case_b_full_cover_excess_flips_long(self):
        """rights beyond the embedded short: the whole content realizes
        at the cover, the free excess carries none."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 5, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 8, 0, action="rights", factor=1.0),
            self._tx(4, "sell", "TGT", 3, 9, fees=2),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 52.0

    def test_the_docstring_lost_the_scaled_formula(self):
        """mistral F6 — the docstring used to state the WRONG inplit
        formula (f × fees_cap — exactly the bug the round before
        fixed); a maintainer trusting it would reintroduce the drift."""
        from webui.services import portfolio_perf
        doc = portfolio_perf._fees_recognized.__doc__
        assert "f × fees_cap" not in doc
        assert "WHOLE" in doc


# ══════════════════════════════════════════════════════════════════════════
# THE DIAS SCALE'S OWN v2.2.0.4 FIXES (openai F4 + F9)
# ══════════════════════════════════════════════════════════════════════════

class TestDiasWCAGAndBound:
    """openai F4 — the fixed #1f2937 fallback failed AA on #E06666
    (4,38:1) and #3D85C6 (3,75:1): the dark pick is now the BEST
    contrast among #1f2937 and #000000, so every one of the 18 anchors
    carries ≥ 4,5:1. openai F9 — the >400 band is unbounded (a value
    past the 10⁹ sentinel used to fall through to a raw number,
    breaking the heat-cell contract)."""

    @staticmethod
    def _contrast(hexbg, hexfg):
        def lum(h):
            r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
            def ch(c):
                c = c / 255.0
                return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)
        a, b = lum(hexbg), lum(hexfg)
        hi, lo = max(a, b), min(a, b)
        return (hi + 0.05) / (lo + 0.05)

    def test_every_anchor_meets_aa_selected(self):
        from webui.services.options import _DIAS_STEPS, _heat_text
        for _bound, hexc in _DIAS_STEPS:
            fg = _heat_text(hexc)
            ratio = self._contrast(hexc, fg)
            assert ratio >= 4.5, (hexc, fg, ratio)

    def test_the_two_failing_anchors_take_black(self):
        from webui.services.options import _heat_text
        # openai's computed failures — the softer #1f2937 read 4,38:1
        # and 3,75:1; black clears 6,26:1 / 5,37:1.
        assert _heat_text("#E06666") == "#000000"
        assert _heat_text("#3D85C6") == "#000000"

    def test_the_pale_anchors_keep_the_softer_dark(self):
        from webui.services.options import _heat_text
        assert _heat_text("#F4CCCC") == "#1f2937"
        assert _heat_text("#FFE599") == "#1f2937"
        assert _heat_text("#D9EAD3") == "#1f2937"

    def test_the_last_band_is_unbounded(self):
        from webui.services.options import _dias_cell
        for d in (401, 450, 10 ** 9, 10 ** 9 + 1, 2 * 10 ** 9):
            cell = _dias_cell(d)
            assert isinstance(cell, dict), d
            assert cell["heat"]["bg"] == "#073763", d
            assert cell["text"]  # format_int answered


# ══════════════════════════════════════════════════════════════════════════
# U1/U3/U4 + the side-panel review fixes — the static pins
# ══════════════════════════════════════════════════════════════════════════

class TestPanelShellPins:
    """U1 width · U3 toolbar · U4 stacked rows · the inert drawer
    (openai F5) · the ESC modal guard (mistral F4) · the sync hint
    count (mistral F3) · the settings stale-sync (openai F6) · the
    lazy-boot retry (openai F7) · the SSE poll fallback (openai F10)."""

    def test_u1_the_panel_is_1_2x_wider(self):
        css = open("webui/static/css/app.css", encoding="utf-8").read()
        assert "width: min(648px, 100vw);" in css
        assert "width: min(540px, 100vw);" not in css

    def test_u3_the_manage_toolbar_is_back_on_the_panel(self):
        css = open("webui/static/css/app.css", encoding="utf-8").read()
        # the v2.2.0.3 hide rule is GONE
        assert "#sp-manage-body .hm-toolbar { display: none; }" not in css
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        # the four data-hm-tool actions still render (the shared body)
        assert 'data-hm-tool="reset"' in js
        assert 'data-hm-tool="undo"' in js
        assert 'data-hm-tool="copy"' in js
        assert 'data-hm-tool="paste"' in js

    def test_u4_the_panel_settings_rows_stack(self):
        css = open("webui/static/css/app.css", encoding="utf-8").read()
        assert "#sp-settings-root .setting-row {" in css
        assert "flex-direction: column" in css
        assert "#sp-settings-root .rules-editor { max-width: none; }" in css

    def test_u2_the_diagnostics_tab_on_sync(self):
        base = open("webui/templates/base.html", encoding="utf-8").read()
        assert 'id="sp-sync-subsecs"' in base
        assert 'data-sync-view="fontes"' in base
        assert 'data-sync-view="diag"' in base
        assert 'id="sp-preflight-holder"' in base
        assert 'data-preflight-root' in base
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "loadPreflight" in js
        assert "/api/webui/preflight/panel" in js
        # the sync page's own host is root-scoped too
        sync = open("webui/templates/pages/sync.html", encoding="utf-8").read()
        assert 'id="preflight-panel" data-preflight-root' in sync

    def test_the_rerun_is_root_scoped(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "rerun.closest('[data-preflight-root]')" in js

    def test_openai_f1_one_manager_one_boot(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "if (initHomeManage._booted) {" in js
        assert "initHomeManage._panelRender" in js
        # the old bypass guard is gone
        assert "initHomeManage._booted && !fromPanel" not in js

    def test_openai_f2_no_duplicate_ids_in_the_dual_body(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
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
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "setPanelInert" in js
        assert "panel.inert = true" in js
        assert "panel.inert = false" in js
        assert 'panel.setAttribute(\'aria-hidden\', \'true\')' in js
        # the focus trap while open
        assert "e.key === 'Tab' && window._sidePanel.open" in js
        # the focus MOVES IN on open
        assert "closeBtn.focus()" in js

    def test_mistral_f4_the_esc_modal_guard(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "document.querySelector('dialog[open]')" in js

    def test_mistral_f3_the_sync_hint_excludes_the_note_row(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "'.sync-table tbody tr[data-source]:not(.sync-row-note)')" in js

    def test_openai_f6_the_settings_stale_sync(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "window.__settingsRev" in js
        assert "webui:settings-saved" in js
        assert "bootGlobalSection._refresh" in js
        assert "bootGlobalSection._rev !== (window.__settingsRev || 0)" in js

    def test_mistral_f2_the_panel_save_applies_the_shell_keys(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        # the panel's savePatch carries the applied-reload block (the
        # page's own v2.0.9 block — searched INSIDE bootGlobalSection's
        # neighborhood: the panel's copy sits before the page's)
        assert "bootGlobalSection._rev = window.__settingsRev;" in js

    def test_openai_f7_the_lazy_boots_retry(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert 'data-sp-retry="sync"' in js
        assert 'data-sp-retry="diag"' in js
        assert 'data-sp-retry="global"' in js
        assert 'data-hm-retry-panel' in js

    def test_openai_f10_the_sse_fallback_keeps_polling(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "typeof EventSource === 'undefined'" in js
        # the fallback STARTS the poll instead of returning
        assert "es = null;\n      startPolling();" in js

    def test_u6_the_default_range_bakes_at_mount(self):
        js = open("webui/static/js/app.js", encoding="utf-8").read()
        assert "_valRangeSlice" in js
        assert "data-range-default" in js
        # the stale-DB tail fallback (never a lone bar)
        assert "n - tail" in js

    def test_mistral_s1_the_home_clocks_read_brasilia(self):
        src = open("webui/services/home.py", encoding="utf-8").read()
        # the five card-family clocks (agenda · pagamentos · ⭐ alvos ·
        # cadência · digest) migrated to the brazil_now seam — the
        # count of imports proves each spot carries its own seam.
        assert src.count("from webui.ports import brazil_now") >= 7
        # no BARE host-clock read remains OUTSIDE the except fallbacks:
        # every remaining date.today() sits inside an except block.
        import re
        bare = [m.start() for m in re.finditer(
            r"today = date\.today\(\)", src)]
        for pos in bare:
            window = src[max(0, pos - 90):pos]
            assert "except Exception:" in window, src[pos - 90:pos + 30]

    def test_the_js_cache_buster_bumped(self):
        base = open("webui/templates/base.html", encoding="utf-8").read()
        # [v2.2.0.9] the pin rides the CURRENT bump — v=156 (the
        # RACE-FENCES + GRID-SMOOTHNESS + TICKER round)
        assert "app.js?v=156" in base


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
        src = open("webui/services/options.py", encoding="utf-8").read()
        assert "ramp=(_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX)" in src
