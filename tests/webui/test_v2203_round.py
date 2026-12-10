"""tests/webui/test_v2203_round.py — THE SIDE-PANEL + LIGHT-RAMP +
DIAS-SCALE ROUND.

The user's v2.2.0.3 asks, one test family each:
  A①②  the residual-scrollbar kill (the CSS margins fix — static pin);
  A③   fluxo: the 1M default + the 1.5× canvas + the signed tables;
  A④   Últimas Observações: the Vol. Calls/Puts standard heat, the
       P/C Ratio traffic light, the collapsible;
  A⑤⑦  the LIGHT ramp (cadeia Volume financeiro + posições OI);
  A⑦   the Dias column on the uploaded dias.png 18-step scale (the
       hexes read rule-by-rule from the screenshot: OCR + pixel
       sampling of each rule's own swatch);
  A⑥   Volume por Strike — Detalhe collapsible;
  B    the right side panel (the shell pins: the ⚙️ door, the four
       sections, the dual manage body, the shared settings builders);
  C    the review fixes (mistral F1's /thesis route on the wire, the
       digest-kind order F3/F9, the alert value/unit read, the
       paragraph colon split F11/S6, the alert unknown-date state F4,
       the FCO double warning F6).

Run:  python -m pytest tests/webui/test_v2203_round.py -v"""

from __future__ import annotations

import pytest


# ══════════════════════════════════════════════════════════════════════════
# A⑦ — THE DIAS SCALE (the uploaded dias.png, read rule-by-rule)
# ══════════════════════════════════════════════════════════════════════════

class TestDiasScale:
    """The posições' Dias column — the Google-Sheets conditional format
    rules from the user's screenshot, read via OCR ("Value is between
    N and M…") + pixel sampling of each rule's own swatch. The exact
    18-band scale, pinned to the byte."""

    def test_the_18_exact_hexes_in_band_order(self):
        from webui.services.options import _DIAS_STEPS
        assert _DIAS_STEPS == (
            (1, "#CC0000"), (2, "#E06666"), (5, "#EA9999"),
            (10, "#F4CCCC"), (15, "#F1C232"), (20, "#FFE599"),
            (25, "#FFE599"), (30, "#FFF2CC"), (40, "#D9EAD3"),
            (50, "#B6D7A8"), (60, "#93C47D"), (70, "#6AA84F"),
            (80, "#38761D"), (100, "#274E13"), (200, "#9FC5E8"),
            (300, "#6FA8DC"), (400, "#3D85C6"), (10 ** 9, "#073763"),
        )

    def test_band_boundaries_pick_their_own_color(self):
        from webui.services.options import _dias_cell
        # one probe per band: the boundary itself, the middle, the
        # next band's start minus 1 (a 400 → navy not blue; a 401 is
        # STILL #3D85C6's band until... no — 401 > 400 → navy? no:
        # the sheet's LAST rule is >400; a 450 lands the navy).
        probes = [
            (0, "#CC0000"), (1, "#CC0000"), (1.5, "#E06666"), (2, "#E06666"),
            (3, "#EA9999"), (5, "#EA9999"), (7, "#F4CCCC"), (10, "#F4CCCC"),
            (12, "#F1C232"), (15, "#F1C232"), (17, "#FFE599"), (20, "#FFE599"),
            (22, "#FFE599"), (25, "#FFE599"), (28, "#FFF2CC"), (30, "#FFF2CC"),
            (35, "#D9EAD3"), (40, "#D9EAD3"), (45, "#B6D7A8"), (50, "#B6D7A8"),
            (55, "#93C47D"), (60, "#93C47D"), (65, "#6AA84F"), (70, "#6AA84F"),
            (75, "#38761D"), (80, "#38761D"), (90, "#274E13"), (100, "#274E13"),
            (150, "#9FC5E8"), (200, "#9FC5E8"), (250, "#6FA8DC"), (300, "#6FA8DC"),
            (350, "#3D85C6"), (400, "#3D85C6"), (450, "#073763"),
            (999999, "#073763"),
        ]
        for d, want in probes:
            cell = _dias_cell(d)
            assert cell["heat"]["bg"] == want, (d, cell["heat"]["bg"], want)

    def test_non_numeric_day_stays_the_plain_dash(self):
        from webui.services.options import _dias_cell
        assert _dias_cell(None) == "-"
        # the cell shape a renderer consumes: text + tooltip + heat
        cell = _dias_cell(12)
        assert cell["text"] == "12"
        assert "vencendo" in cell["tooltip"]
        assert cell["heat"]["color"]  # the WCAG flip answered

    def test_the_text_flip_on_the_dark_anchors(self):
        from webui.services.options import _heat_text
        # the sheet's own text colors: white on the saturated bands
        assert _heat_text("#CC0000") == "#ffffff"
        assert _heat_text("#073763") == "#ffffff"
        assert _heat_text("#274E13") == "#ffffff"
        assert _heat_text("#38761D") == "#ffffff"
        # dark on the pale bands
        assert _heat_text("#F4CCCC") == "#1f2937"
        assert _heat_text("#FFE599") == "#1f2937"
        assert _heat_text("#D9EAD3") == "#1f2937"


# ══════════════════════════════════════════════════════════════════════════
# A④ — the P/C Ratio traffic light
# ══════════════════════════════════════════════════════════════════════════

class TestPCRatioTrafficLight:
    """> 1 verde (puts), = 1 amarelo, < 1 vermelho (calls) — the user's
    discrete three-color ask on the Últimas Observações table."""

    def test_the_three_states(self):
        from webui.services.options import _pc_ratio_cell
        assert _pc_ratio_cell(1.35)["cls"] == "val-pos"
        assert _pc_ratio_cell(0.72)["cls"] == "val-neg"
        assert _pc_ratio_cell(1.0)["cls"] == "val-warn"
        # a hair off 1 is its own side (floats, not string equality)
        assert _pc_ratio_cell(1.0000001)["cls"] == "val-pos"
        assert _pc_ratio_cell(0.9999999)["cls"] == "val-neg"

    def test_missing_ratio_stays_the_dash(self):
        from webui.services.options import _pc_ratio_cell
        assert _pc_ratio_cell(None) == "-"


# ══════════════════════════════════════════════════════════════════════════
# A⑤⑦ — the LIGHT ramp (light red 1 / yellow / light green 1)
# ══════════════════════════════════════════════════════════════════════════

class TestLightRamp:
    """The user's SECOND Google-Sheets palette (the cadeia's Volume
    financeiro + the posições' OI): light red 1 #F4CCCC → yellow
    #FFD966 → light green 1 #D9EAD3 — the same machinery, its own
    anchors, its own tooltip names, its own cell formatter."""

    def test_the_light_anchors(self):
        from webui.services.options import (_HEAT_L_MIN, _HEAT_L_MED,
                                            _HEAT_L_MAX, _heat_bg)
        ramp = (_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX)
        assert _heat_bg(1, 1, 5, 10, ramp=ramp) == "#f4cccc"
        assert _heat_bg(10, 1, 5, 10, ramp=ramp) == "#d9ead3"
        # a flat column reads as its own median — the LIGHT yellow
        assert _heat_bg(7, 7, 7, 7, ramp=ramp) == "#ffd966"

    def test_the_light_interior(self):
        from webui.services.options import (_HEAT_L_MIN, _HEAT_L_MED,
                                            _HEAT_L_MAX, _heat_bg)
        ramp = (_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX)
        # red→yellow on the low half: 3 of the way up the 1→5 band
        mid = _heat_bg(3.4, 1, 5, 10, ramp=ramp)
        assert mid.startswith("#f") and mid != "#f4cccc" and mid != "#ffd966"

    def test_the_column_carries_its_own_names_and_fmt(self):
        """_heat_column(ramp=…, names=…, fmt=format_brl) — the cadeia's
        volume tooltip reads R$, not the integer vocabulary."""
        from webui.services.options import (_heat_column, _HEAT_L_MIN,
                                            _HEAT_L_MED, _HEAT_L_MAX,
                                            _heat_text)
        rows = [["x", "-"], ["y", "-"], ["z", "-"]]
        values = [100.0, 200.0, 300.0]
        _heat_column(rows, values, 1, "Volume financeiro",
                     ramp=(_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX),
                     names=("vermelho claro", "amarelo",
                            "verde claro"),
                     fmt=lambda v: "R$ " + str(int(v)))
        tt = rows[0][1]["tooltip"]
        assert "R$ 100" in tt and "R$ 300" in tt
        assert "vermelho claro = menor" in tt
        assert "verde claro = maior" in tt
        assert rows[0][1]["heat"]["bg"] == "#f4cccc"
        assert rows[2][1]["heat"]["bg"] == "#d9ead3"
        assert rows[1][1]["heat"]["color"] == _heat_text(
            rows[1][1]["heat"]["bg"])


# ══════════════════════════════════════════════════════════════════════════
# A④⑥ — the collapsible tables + the Últimas Observações heat
# ══════════════════════════════════════════════════════════════════════════

class TestCollapsibleTables:
    """Últimas Observações (④) + Volume por Strike — Detalhe (⑥) ride
    the server's ``collapsed`` flag — the val-collapse treatment the
    CSS ships (the same one the red-flags explain table wears)."""

    def test_the_static_collapse_css_pins(self):
        base = open("webui/static/css/app.css", encoding="utf-8").read()
        # the v2.2.0.3 residual-scrollbar kill (A①②): the collapsed
        # table's width subtracts its own two side margins
        assert "width: calc(100% - (2 * var(--space-3)));" in base
        # the panel's own styles (B)
        assert ".side-panel {" in base
        assert ".sp-nav-btn" in base
        assert ".sp-subsec" in base

    @staticmethod
    def _patch_engines(monkeypatch):
        """The module-attr seams the overview + activity paths read
        through _safe — 3 pc observations (the heat needs ≥2 numeric
        values), one maturity, a few strikes."""
        import webui.services.options as optmod
        obs = [
            {"ref_date": f"2026-12-0{d}", "call_volume": 1000 * d,
             "put_volume": 500 * d, "ratio": 0.5 + 0.3 * d}
            for d in (1, 2, 3)
        ]

        def _pc(underlying="", days=90):
            return {"status": "ok", "underlying": "PETR",
                    "count": len(obs), "observations": obs}

        def _op(underlying=""):
            return {"status": "ok", "refdate": "2026-12-03",
                    "summary": {
                        "CALL": {"oi": 2_000, "var_oi": 0, "covered": 1_000,
                                 "blocked": 0, "uncovered": 1_000,
                                 "total": 2_000, "holders": 1_200,
                                 "writers": 800, "covered_pct": 50.0,
                                 "uncovered_pct": 50.0},
                        "PUT": {"oi": 800, "var_oi": 0, "covered": 400,
                                 "blocked": 0, "uncovered": 400,
                                 "total": 800, "holders": 500,
                                 "writers": 300, "covered_pct": 50.0,
                                 "uncovered_pct": 50.0}},
                    "by_strike": [], "detail": [],
                    "underlying": "PETR", "underlying_class": "PETR4",
                    "class_filter": "exact", "instruments_ok": True}

        def _mats(underlying=""):
            return {"status": "ok", "underlying": "PETR",
                    "maturities": [{"maturity": "2099-01-15",
                                    "count": 5}]}

        def _vbs(underlying="", maturity=""):
            return {"status": "ok", "refdate": "2026-12-03",
                    "maturity": maturity or "2099-01-15",
                    "strikes": [
                        {"strike": 30.0, "call_volume": 1_000.0,
                         "call_count": 10, "put_volume": 400.0,
                         "put_count": 4},
                        {"strike": 35.0, "call_volume": 5_000.0,
                         "call_count": 50, "put_volume": 2_000.0,
                         "put_count": 20},
                        {"strike": 40.0, "call_volume": 9_000.0,
                         "call_count": 90, "put_volume": 8_000.0,
                         "put_count": 80},
                    ]}

        monkeypatch.setattr(optmod, "put_call_ratio", _pc)
        monkeypatch.setattr(optmod, "_open_positions", _op)
        monkeypatch.setattr(optmod, "available_maturities", _mats)
        monkeypatch.setattr(optmod, "volume_by_strike", _vbs)
        monkeypatch.setattr(optmod, "_fetch_spot_price",
                            lambda u: (41.0, "2026-12-03"))
        monkeypatch.setattr(optmod, "exercise_summary",
                            lambda **kw: {"status": "ok",
                                          "observations": []})

    def test_server_flags_the_two_tables_collapsed(self, monkeypatch):
        """The payload contract: the Últimas Observações section (④)
        and the Volume por Strike — Detalhe (⑥) carry ``collapsed:
        True`` — and the obs table wears its heat + the P/C light."""
        self._patch_engines(monkeypatch)
        from webui.services.options import OptionsService
        r = OptionsService().overview("PETR4")
        assert r["status"] == "ok"
        obs_secs = [s for s in r["sections"]
                   if "Últimas" in (s.get("title") or "")]
        assert obs_secs, "the Últimas Observações section must exist"
        assert obs_secs[0].get("collapsed") is True
        assert obs_secs[0].get("sortable") is True
        # the volume columns wear the STANDARD ramp heat cells (the
        # min day light red, the max day dark green) and the P/C
        # column its traffic light
        # newest first: row[0] is the d=3 day (the MAX volumes, the
        # ratio 1.4 > 1 → verde), row[-1] the d=1 day (the MIN, 0.8
        # < 1 → vermelho)
        rows = obs_secs[0]["rows"]
        assert isinstance(rows[0][1], dict) and "heat" in rows[0][1]
        assert rows[0][1]["heat"]["bg"] == "#38761d"    # the max volume
        assert rows[-1][1]["heat"]["bg"] == "#ea9999"   # the min volume
        assert rows[0][3]["cls"] == "val-pos"           # 1.4 > 1
        assert rows[-1][3]["cls"] == "val-neg"          # 0.8 < 1

        act = OptionsService().activity("PETR4")
        vps = [s for s in act["sections"]
               if "Detalhe" in (s.get("title") or "")]
        assert vps, "the Volume por Strike — Detalhe section must exist"
        assert vps[0].get("collapsed") is True


# ══════════════════════════════════════════════════════════════════════════
# A③ — fluxo: the 1M default + the 1.5× canvas + the signed tables
# ══════════════════════════════════════════════════════════════════════════

_FLUXO_OBS = [
    {"ref_date": "2026-01-02", "estrangeiro": 100.0,
     "institucional": -60.0, "pessoa_fisica": 5.0,
     "inst_financeira": 4.0, "outros": 1.5},
    {"ref_date": "2026-01-05", "estrangeiro": -40.0,
     "institucional": 30.0, "pessoa_fisica": None,
     "inst_financeira": 0.0, "outros": None},
]


@pytest.fixture()
def fluxo_fx(monkeypatch):
    import webui.services.fluxo as flx
    monkeypatch.setattr(flx, "_fluxo_data",
                        lambda: {"status": "ok",
                                 "observations": _FLUXO_OBS})
    monkeypatch.setattr(flx, "_summary", lambda: {
        "status": "ok", "last_date": "2026-01-05",
        "first_date": "2026-01-02", "row_count": 2})


class TestFluxoAsks:
    """The user's three asks on /webui/mercado/fluxo: the chart boots at
    1M (not Tudo), the canvas is 1.5× taller (250 → 375px), and the
    Visão Geral / Mensal / Anual tables color their sign (positive
    green, negative red — a genuine zero stays plain)."""

    def test_chart_defaults_to_1m_and_the_taller_canvas(self, fluxo_fx):
        from webui.services.fluxo import FluxoService
        r = FluxoService().overview()
        charts = [s for s in r["sections"] if s.get("chart_data")]
        assert charts, "the overview chart must exist"
        first = charts[0]
        assert first["title"] == "Fluxo diário por investidor"
        assert first["range_default"] == "1m"
        assert first["chart_height"] == 375
        assert first.get("price_range_selector") is True

    def test_the_three_tables_color_their_sign(self, fluxo_fx):
        from webui.services.fluxo import FluxoService
        # Visão Geral — the complete daily table
        r = FluxoService().overview()
        tbl = [s for s in r["sections"] if s["type"] == "table"][0]
        row = tbl["rows"][0]  # newest first: the 01-05 day
        # estrangeiro −40 → val-neg; institucional +30 → val-pos;
        # pessoa_física None → the honest dash; inst_financeira 0.0
        # (a genuine zero) → plain text, no cls
        cells = {i: c for i, c in enumerate(row)}
        assert cells[1]["cls"] == "val-neg"      # −40 estrangeiro
        assert cells[2]["cls"] == "val-pos"      # +30 institucional
        assert cells[3] == "-"                   # missing
        assert not isinstance(cells[4], dict) or \
            "cls" not in cells[4]                # genuine zero stays plain
        # the total −9.5 → val-neg (the day's net flow)
        assert cells[6]["cls"] == "val-neg"

    def test_mensal_and_anual_tables_color_their_sign(self, fluxo_fx):
        from webui.services.fluxo import FluxoService
        mens = FluxoService().mensal()
        tbl = [s for s in mens["sections"] if s["type"] == "table"][0]
        # jan/2026: estrangeiro +60 → val-pos; institucional −30 → neg
        row = tbl["rows"][0]
        assert row[1]["cls"] == "val-pos"
        assert row[2]["cls"] == "val-neg"

        anul = FluxoService().anual()
        tbl = [s for s in anul["sections"] if s["type"] == "table"][0]
        row = tbl["rows"][0]
        assert row[1]["cls"] == "val-pos"
        assert row[2]["cls"] == "val-neg"


# ══════════════════════════════════════════════════════════════════════════
# B — THE SIDE PANEL (the SD.Next-style right drawer)
# ══════════════════════════════════════════════════════════════════════════

class TestSidePanelShell:
    """The ⚙️ door in the topbar (the old 📜 position) + the four
    sections + the shared builders — the static contract the panel
    rides (the behavior is client-side; these pins keep the shell
    honest against accidental template/JS drift)."""

    def test_the_topbar_door_and_the_four_sections(self):
        base = open("webui/templates/base.html", encoding="utf-8").read()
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
        js = open("webui/static/js/app.js", encoding="utf-8").read()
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
        dash = open("webui/templates/pages/dashboard.html",
                    encoding="utf-8").read()
        base = open("webui/templates/base.html", encoding="utf-8").read()
        # the panel body carries the dual-render contract alone now
        assert 'id="sp-manage-body"' in base
        assert 'data-hm-body' in base
        assert 'id="home-manage-modal"' not in dash


# ══════════════════════════════════════════════════════════════════════════
# C — the review fixes (the four reviews' shipped items)
# ══════════════════════════════════════════════════════════════════════════

class TestReviewFixes:
    """mistral F1 (the /thesis route on the wire) + F3/openai F9 (the
    digest-kind order) + minimax (the alert unit read) + openai
    F11/mistral S6 (the colon split) + openai F4 (the unknown-date
    alert state) + openai F6 (the FCO double warning)."""

    def test_thesis_route_answers_on_the_wire(self, memory_root):
        """mistral F1 — the round v2.2.0.2 shipped the service + the
        client but NEVER the route (a proven 404); v2.2.0.3 registers
        it. POST + read-back via the REAL app."""
        import webui.app as m
        from fastapi.testclient import TestClient
        client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
        # the PROVEN v2.2.0.2 bug was the route itself: a 404 from
        # the real app while the sibling /watchlist answered 200. The
        # route answering 200 + ok IS the fix (the service-level
        # set/read round-trip has its own tests in test_carteira).
        r = client.post("/api/webui/portfolio/thesis",
                        json={"ticker": "PETR4",
                              "note": "teste", "target": 38.0})
        assert r.status_code == 200, r.text
        assert r.json().get("ok") is True

    def test_digest_kind_order_units_before_the_bdi2_default(
            self, tmp_path, monkeypatch):
        """mistral F3 + openai F9: the SPECIFIC BDI codes win (FII 12,
        ETF 14, BDR 34-36), then the SUFFIX (11/12 = unit — real B3
        units trade under BDI 02 lote padrão, so the bdi==2 default
        must NOT fire first), then BDR 32-39, then acao."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        k = homemod._digest_kind
        # a real unit: SANB11 under BDI 02 → UNIT (the v2.2.0.2 bug
        # read "acao" — the whole UNIT class was dead)
        assert k("SANB11", 2) == "unit"
        # a FII's bdi 12 still wins over its 11 suffix
        assert k("HGLG11", 12) == "fii"
        # an ETF's bdi 14 too
        assert k("BOVA11", 14) == "etf"
        # a bdi-less 11 suffix stays the documented unit fallback
        assert k("TAEE11", None) == "unit"
        # the plain share
        assert k("PETR4", 2) == "acao"
        # a BDR by bdi AND by suffix
        assert k("AAPB34", 34) == "bdr"
        assert k("MSFT34", None) == "bdr"

    def test_alert_value_unit_before_the_number(self):
        """minimax (low) — "R$ 12,00", never "12,00R$"."""
        from webui.services.home import _alert_val_br
        assert _alert_val_br(12.0, "R$") == "R$ 12,00"
        assert _alert_val_br(5.4, "%") == "5,40 %"
        assert _alert_val_br(6.1, None) == "6,10"

    def test_paragraph_splitter_now_splits_on_colons(self):
        """openai F11 + mistral S6 — the docstring always claimed
        ". ; :" but the code split only "." and ";": a colon boundary
        now folds too (and the abbreviation guard holds)."""
        from webui.services.financials import _rf_paragraph_lines
        text = "Cenário: A empresa consumiu caixa. Lucro alto; mas o FCO caiu."
        lines = _rf_paragraph_lines(text)
        assert len(lines) >= 3
        assert " ".join(lines) == text  # lossless, always
        assert any(ln.startswith("A empresa") for ln in lines)
        # the abbreviation guard: "S.A. Petrobras" stays one line
        guarded = _rf_paragraph_lines(
            "A Petrobras S.A. Divulgou o resultado.")
        assert " ".join(guarded) == "A Petrobras S.A. Divulgou o resultado."

    def test_market_alert_without_a_ref_date_reads_unknown(
            self, tmp_path, monkeypatch):
        """openai F4 — a source that fires a threshold with NO
        as_of must read 'SEM data de referência', never 'fresh'."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod.HomeService, "_market_metric_value",
            staticmethod(lambda metric: (5.4, 5.1, "%", "")))  # no date
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "ipca_12m", "op": ">", "value": 5}]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert card["items"]
        assert "SEM data de referência" in card["items"][0]["due_br"]
        assert card["items"][0]["flag"] == "⚠️"

    def test_fco_analysis_carries_both_warning_kinds(self):
        """openai F6 — a 3-year decline where one year ALSO has
        positive profit + negative FCO: the structured cell keeps the
        accrual line (the v2.2.0.2 one dropped it)."""
        from webui.services.financials import FinancialsService as RFS
        annual = []
        for y, fco, lucro in ((2023, -50.0, 100.0), (2022, 200.0, 50.0),
                              (2021, 300.0, -20.0)):
            annual.append({"period": str(y),
                           "metrics": {"fco": fco, "lucro_liquido": lucro}})
        cell = RFS._rf_fco_analysis(annual)
        assert cell is not None
        # the decline reads in the analysis + its year lines
        assert "3 anos" in cell["analysis"]
        assert any("FCO" in ln for ln in cell["lines"])
        # the accrual year rides too — the F6 regression (the v2.2.0.2
        # structured cell dropped it)
        assert any("lucro sem caixa" in ln for ln in cell["lines"])
        assert "accruals" in cell["analysis"]
