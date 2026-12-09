"""tests/webui/test_opcoes.py — the Opções area: the Evolução
workbook subtab (the composite strike médio, the razão Call/Put
rule-colored columns, the ±2σ banda) + the maturity pills fallback.

[v2.1.12.1 manifest] absorbed: test_options_evolucao.py (whole file,
renamed) + test_v2110_round.py::TestMaturityPills.

Run:  python -m pytest tests/webui/test_opcoes.py -v"""

from __future__ import annotations

import pytest


# ══════════════════════════════════════════════════════════════════════════
# FROM test_options_evolucao.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_options_evolucao.py — [v2.1.9] the Opções Evolução subtab.
#
# The user's "PETR4 - 17.0" workbook as a subtab: one row per retained
# RptDt — the strike médio COMPOSTO per side (Σ(strike × posições) /
# Σ(posições) — the sheet's PM C formula; the count-based simple PM is
# obsolete and deliberately NOT built), the diff composta, the
# nº-de-séries razão and the 20-pregões mean ± 2σ banda (the sheet's
# AV/SD/UB/LB) over the underlying's closes.
#
# The data layer (open_positions_history) has its own engine tests
# (tests/data_sources/b3/api/test_api_open_positions.py); this file pins
# the SERVICE payload — the KPIs, the 4 sections, the honest notes — with
# the query engine mocked at the module seam.
# ══════════════════════════════════════════════════════════════════════════

# ── the seam: the query-engine history + the cotahist closes ────────────────

def _hist(days, instruments_ok=True):
    return {"status": "ok", "underlying": "PETR", "days": days,
            "instruments_ok": instruments_ok}


def _closes(symbols, date_from):
    return {"status": "ok", "symbols": symbols, "date_from": date_from}


@pytest.fixture
def evolucao_mocks(monkeypatch):
    """Two snapshot days + a three-close PETR4 series (the band's window
    is 20 but the math is the same on 3 — mean + population σ)."""
    import webui.services.options as optmod
    import data_sources.b3.cotahist.query_engine as qe

    days = [
        {"date": "2026-12-02", "call_count": 2, "put_count": 1,
         "call_oi": 40_000, "put_oi": 9_000,
         "joined_call": 2, "joined_put": 1,
         "call_pmc": 47.5, "put_pmc": 40.5},
        {"date": "2026-12-03", "call_count": 3, "put_count": 2,
         "call_oi": 60_000, "put_oi": 20_000,
         "joined_call": 3, "joined_put": 2,
         "call_pmc": 48.0, "put_pmc": 41.0},
    ]
    monkeypatch.setattr(optmod, "_open_positions_history",
                        lambda underlying: _hist(days))
    monkeypatch.setattr(qe, "daily_closes", lambda symbols, date_from: _closes(
        {"PETR4": {"2026-12-01": 41.0, "2026-12-02": 41.2,
                   "2026-12-03": 41.4}}, date_from))
    return days


class TestEvolucaoPayload:

    def test_the_contract_shape(self, evolucao_mocks):
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        assert out["status"] == "ok"
        assert out["ticker"] == "PETR4"
        assert "_error" not in out
        assert len(out["kpis"]) == 6
        # [v2.1.10] 2 charts + the histórico table (the standalone diff
        # chart LEFT — the user's call: "we dont need this chart")
        assert len(out["sections"]) == 3
        assert [s["type"] for s in out["sections"]] == [
            "chart", "chart", "table"]

    def test_the_composite_kpis(self, evolucao_mocks):
        """The last snapshot's composite strikes, the diff, the cotação,
        the series counts, the banda — the workbook's one daily row."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        by_label = {k["label"]: k for k in out["kpis"]}
        assert by_label["Strike médio Calls"]["value"] == "R$ 48,00"
        assert by_label["Strike médio Puts"]["value"] == "R$ 41,00"
        assert by_label["Diferença composta"]["value"] == "R$ 7,00"
        assert by_label["Cotação"]["value"] == "R$ 41,40"
        assert by_label["Nº de séries"]["value"] == "3 · 2"
        # the banda KPI: mean 41.2 ± 2·0.16330 = 41.5266 / 40.8734
        assert "41,53" in by_label["Banda ±2σ"]["value"]
        assert "40,87" in by_label["Banda ±2σ"]["value"]

    def test_chart1_the_workbook_main_combo(self, evolucao_mocks):
        """[v2.1.10] The user's opcoes.png: LEFT axis = the counts (calls
        = BLUE BARS, puts = the YELLOW STEPPED AREA — outline + light
        fill, so both readings coexist); RIGHT axis (R$) = Cotação + the
        PMC lines. [v2.1.11] THE BAND LINES LEFT (the user's call:
        "remove the legends banda +2σ, banda −2σ and media 20 pregoes
        and their lines") — the banda stays alive on the KPI + the
        Histórico table, OFF the chart."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        sec = out["sections"][0]
        assert sec["type"] == "chart"
        assert sec["title"] == "Strike médio composto × Cotação — PETR"
        assert sec["price_range_selector"] is True
        cd = sec["chart_data"]
        assert cd["type"] == "bar"
        assert cd["data"]["labels"] == ["2026-12-02", "2026-12-03"]
        ds = {d["label"]: d for d in cd["data"]["datasets"]}
        # the LEFT pair: calls bars + the puts stepped area (the workbook
        # hexes #6FA8DC / #F1C232 + the translucent fill)
        assert ds["Calls"]["type"] == "bar"
        assert ds["Calls"]["data"] == [2, 3]
        assert ds["Calls"]["backgroundColor"] == "#6FA8DC"
        assert ds["Calls"]["yAxisID"] == "y"
        assert ds["Puts"]["type"] == "line"
        assert ds["Puts"]["data"] == [1, 2]
        assert ds["Puts"]["stepped"] is True
        assert ds["Puts"]["fill"] is True
        assert ds["Puts"]["borderColor"] == "#F1C232"
        assert ds["Puts"]["yAxisID"] == "y"
        # the RIGHT pair rides y1 (R$): cotação + the composite strikes
        assert ds["Cotação"]["data"] == [41.2, 41.4]
        assert ds["Cotação"]["yAxisID"] == "y1"
        assert ds["PMC Calls"]["data"] == [47.5, 48.0]
        assert ds["PMC Calls"]["yAxisID"] == "y1"
        assert ds["PMC Puts"]["data"] == [40.5, 41.0]
        assert ds["PMC Puts"]["yAxisID"] == "y1"
        # [v2.1.11] the band/mean lines are GONE from the chart (the
        # user's call) — only the five workbook datasets remain
        assert set(ds) == {"Calls", "Puts", "PMC Puts",
                           "PMC Calls", "Cotação"}
        # the axes: LEFT = nº de séries (beginAtZero), RIGHT = R$
        assert cd["options"]["scales"]["y"]["position"] == "left"
        assert cd["options"]["scales"]["y"]["title"]["text"] == "Nº de séries"
        assert cd["options"]["scales"]["y"]["beginAtZero"] is True
        assert cd["options"]["scales"]["y1"]["position"] == "right"
        assert cd["options"]["scales"]["y1"]["title"]["text"] == "R$"
        # [v2.1.10] the chart text is SHORT (the user's ask)
        assert len(sec["description"]) < 220
        assert "barras azuis" in sec["description"]
        # [v2.1.11] the banda copy left the description with the lines
        assert "±2σ" not in sec["description"]

    def test_the_standalone_diff_chart_is_gone(self, evolucao_mocks):
        """[v2.1.10] the user's call: "-- Diferença composta (Calls −
        Puts) — we dont need this chart" — the count-based diff chart
        LEFT the subtab (the diff composto KPI stays; the diff composto
        LINE rides the ratio chart's right axis)."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        titles = [s["title"] for s in out["sections"]]
        assert "Diferença composta (Calls − Puts) — PETR" not in titles
        assert titles[1].startswith("Razão Call/Put — PETR")

    def test_chart2_the_ratio_columns_and_the_diff_lines(self, evolucao_mocks):
        """[v2.1.10] The user's ratio.png: LEFT = the razão as COLOR-
        CODED columns; RIGHT = the composto diff in R$ (solid).
        [v2.1.11] THE COUNT-DIFF LINE LEFT (the user's call: "remove
        diff series and its line").
        [v2.1.12] THE SHEET'S 3-COLUMN LIMIT GONE (the user's ask:
        "here we can set just one column with the rule, verde > 1,
        amarela = 1, vermelha < 1 — better than original"): ONE dataset
        carries the ratio, and the RULE paints each column via a
        per-point backgroundColor array."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        sec = out["sections"][1]
        cd = sec["chart_data"]
        assert cd["type"] == "bar"
        ds = {d["label"]: d for d in cd["data"]["datasets"]}
        assert set(ds) == {"Razão (C/P)", "Diff composto"}
        # day 1: 2 calls > 1 put → 2.0 green; day 2: 3 > 2 → 1.5 green
        assert ds["Razão (C/P)"]["data"] == [2.0, 1.5]
        assert ds["Razão (C/P)"]["backgroundColor"] == \
            ["#6AA84F", "#6AA84F"]
        assert ds["Razão (C/P)"]["yAxisID"] == "y"
        # the diff on the RIGHT axis: composto in R$ (solid) — the ONLY
        # diff line now (the séries count-diff left, the user's call)
        assert ds["Diff composto"]["data"] == [7.0, 7.0]
        assert ds["Diff composto"]["yAxisID"] == "y1"
        # the axes: LEFT = razão (C/P), RIGHT = diferença
        assert cd["options"]["scales"]["y"]["title"]["text"] == "Razão (C/P)"
        assert cd["options"]["scales"]["y1"]["title"]["text"] == "Diferença (R$)"
        assert len(sec["description"]) < 220
        # [v2.1.15.7] the user's asks land on the pair: the period bar
        # joins ("add perior selection like on Strike médio composto ×
        # Cotação — chart") and both charts grow +50% (250 → 375px).
        assert sec["price_range_selector"] is True
        assert sec["chart_height"] == 375
        assert out["sections"][0]["chart_height"] == 375

    def test_chart2_the_ratio_rule_colors_each_column(self, evolucao_mocks,
                                                       monkeypatch):
        """[v2.1.12] One column per day, the RULE in the color (the
        count split still drives it — a 1:1 day reads yellow, a
        put-heavy day red): green > 1, yellow = 1, red < 1."""
        import webui.services.options as optmod
        days = [
            {"date": "2026-12-02", "call_count": 2, "put_count": 2,
             "call_oi": 40, "put_oi": 40, "joined_call": 2,
             "joined_put": 2, "call_pmc": 47.5, "put_pmc": 40.5},
            {"date": "2026-12-03", "call_count": 1, "put_count": 3,
             "call_oi": 20, "put_oi": 30, "joined_call": 1,
             "joined_put": 3, "call_pmc": 47.0, "put_pmc": 41.0},
        ]
        monkeypatch.setattr(optmod, "_open_positions_history",
                            lambda underlying: _hist(days))
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        ds = {d["label"]: d for d in
              out["sections"][1]["chart_data"]["data"]["datasets"]}
        # day 1: 2 == 2 → yellow 1.0; day 2: 1 < 3 → red 1/3
        assert ds["Razão (C/P)"]["data"] == [1.0, 1 / 3]
        assert ds["Razão (C/P)"]["backgroundColor"] == \
            ["#F1C232", "#CC0000"]

    def test_the_historico_table_newest_first(self, evolucao_mocks):
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        # [v2.1.10] the table is the THIRD section (2 charts now)
        tbl = out["sections"][2]
        assert tbl["type"] == "table"
        assert tbl["sortable"] is True
        assert tbl["collapsed"] is True
        # [v2.2.0] the Banda header carries the R$ unit (the cell went
        # compact — "UB 41,53 · LB 40,87" — so the table fits a laptop
        # width; the unit lives on the header now).
        assert tbl["columns"] == [
            "Data", "Cotação", "Nº Calls", "Strike Calls (C)",
            "Nº Puts", "Strike Puts (C)", "Razão séries",
            "Diff composto", "Banda ±2σ (R$)"]
        # newest first: 03/12/2026 on top
        # [v2.1.15.8] the DATA column is the PLAIN date again (the .7
        # round folded the day's counts under it — NOT asked; the dd/mm
        # form sorts chronologically through _valSortKey's BR-date
        # parser, so no sort key is needed).
        assert tbl["rows"][0][0] == "03/12/2026"
        assert tbl["rows"][1][0] == "02/12/2026"
        assert tbl["rows"][0][3] == "R$ 48,00"   # the composite strike
        assert tbl["rows"][1][3] == "R$ 47,50"
        # [v2.1.15.8] the COLORS live on the COUNT columns — Nº Calls
        # green, Nº Puts red (the user's corrected ask) — via the {cls}
        # value cell the client renders as a colored span.
        # [v2.2.0] the user's next read: "align rigth nº calls and nº
        # puts column header and data" — the {center} mark is OFF; the
        # counts ride the DEFAULT numeric alignment (val-val right/mono
        # under th-num) like every other number in the table.
        top = tbl["rows"][0]
        assert top[2] == {"text": "3", "cls": "val-pos"}
        assert top[4] == {"text": "2", "cls": "val-neg"}
        # the BANDA ±2σ cell: the ONE-LINE "UB · LB" contract — the
        # client joins the band list with " · " into a single nowrap
        # right-aligned line (the .8 two-div fold + overflow-wrap:
        # anywhere made the only wrappable column in the 9-column
        # table absorb the whole squeeze — the user's "double line,
        # last chars i cant see").
        # [v2.2.0] COMPACT: the R$ moves to the header, the numbers
        # stay complete — "UB 41,53 · LB 40,87" fits without the
        # section scroll (which the .val-cat cascade fix makes work
        # anyway when a wider table still needs it).
        assert top[-1]["band"] == ["UB 41,53", "LB 40,87"]
        assert "UB = média + 2σ" in top[-1]["tooltip"]
        # [v2.1.10] the honest notes live HERE now (the charts' text went
        # short per the user's ask)
        assert "COMPOSTO" in tbl["description"]
        assert "Σ(strike × posições)" in tbl["description"]
        # [v2.1.15.8] the description names the colored count columns
        # [v2.1.15.9] …now centered, and the banda on its ONE line
        assert "Nº CALLS (verde)" in tbl["description"]
        # [v2.2.0] right-aligned like every number (the .9 centering
        # was the user's ask then; the .2.2.0 read supersedes it)
        assert "alinhadas à direita" in tbl["description"]
        assert "numa linha à direita" in tbl["description"]

    def test_the_simple_pm_is_not_built(self, evolucao_mocks):
        """The user's call: 'we just add composite medium, the other
        simpler one is obsolete' — no count-based strike average rides
        any section or KPI (the workbook's PM column is deliberately
        absent; the [v2.1.10] compact chart texts carry no formula and
        the TABLE's description + the KPI tooltips own the composite
        disclosure)."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        # no simple-PM dataset anywhere (every chart rides the composite)
        for sec in out["sections"]:
            if sec["type"] == "chart":
                for ds in sec["chart_data"]["data"]["datasets"]:
                    assert ds["label"] not in ("PM", "PM Calls", "PM Puts",
                                               "Diff", "PM Call", "PM Put")
        # the strike KPIs are the COMPOSITE ones (the tooltip names it)
        by_label = {k["label"]: k for k in out["kpis"]}
        assert "COMPOSTO" in by_label["Strike médio Calls"]["tooltip"]
        assert "COMPOSTO" in by_label["Strike médio Puts"]["tooltip"]
        # the table's description carries the composite formula
        tbl_desc = out["sections"][2]["description"]
        assert "strike médio COMPOSTO" in tbl_desc
        assert "Σ(strike × posições)" in tbl_desc

    def test_the_two_snapshot_note(self, evolucao_mocks):
        """The accrual disclosure: how many snapshots + which window
        ([v2.1.10] the notes ride the TABLE's description — the charts'
        text went short per the user's ask)."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        desc = out["sections"][2]["description"]
        assert "2 snapshots" in desc
        assert "02/12/2026 → 03/12/2026" in desc

    def test_single_snapshot_note(self, evolucao_mocks, monkeypatch):
        import webui.services.options as optmod
        monkeypatch.setattr(optmod, "_open_positions_history", lambda underlying: _hist([
            {"date": "2026-12-02", "call_count": 2, "put_count": 1,
             "call_oi": 40_000, "put_oi": 9_000,
             "joined_call": 2, "joined_put": 1,
             "call_pmc": 47.5, "put_pmc": 40.5},
        ]))
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        desc = out["sections"][2]["description"]
        assert "Só UM snapshot" in desc
        assert "sincronize a fonte b3_derivatives" in desc

    def test_missing_instruments_note(self, evolucao_mocks, monkeypatch):
        """instruments_ok False → the honest no-strike note."""
        import webui.services.options as optmod
        monkeypatch.setattr(optmod, "_open_positions_history", lambda underlying: _hist(
            evolucao_mocks, instruments_ok=False))
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        assert "Sem strike por série" in out["sections"][2]["description"]

    def test_partial_coverage_note(self, evolucao_mocks, monkeypatch):
        """joined < count → the strike-coverage disclosure."""
        import webui.services.options as optmod
        days = evolucao_mocks
        days[1] = dict(days[1], joined_call=2, joined_put=1)
        monkeypatch.setattr(optmod, "_open_positions_history",
                            lambda underlying: _hist(days))
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        assert "Cobertura de strikes" in out["sections"][2]["description"]

    def test_not_synced_is_the_error_payload(self, evolucao_mocks,
                                             monkeypatch):
        import webui.services.options as optmod
        monkeypatch.setattr(optmod, "_open_positions_history", lambda underlying: {
            "status": "not_synced",
            "error": "B3 derivatives database not found"})
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        assert out.get("_error")
        assert "b3_derivatives" in out["_error"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE MATURITY PILLS FALLBACK (deepseek 1)
# ══════════════════════════════════════════════════════════════════════

class TestMaturityPills:
    def test_all_expired_selects_the_latest(self, tmp_path, monkeypatch):
        import webui.services.options as optmod
        res = {"status": "ok", "maturities": [
            {"maturity": "2026-09-18"},
            {"maturity": "2026-06-19"},
        ]}
        monkeypatch.setattr(
            optmod, "available_maturities", lambda underlying: res)
        pills, active = optmod.OptionsService()._maturity_pills("PETR")
        # every maturity is in the past → the fallback picks the LATEST
        # for BOTH the bar and the active pill (deepseek 1: the old code
        # showed the latest pill but fetched the earliest chain)
        assert pills == ["2026-09-18"]
        assert active == "2026-09-18"



# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.14 round — THE EXACT ON/PN CLASS (service layer): the
# full ticker rides the engines (a PETR4 page reads the PETR4 book), the
# Put/Call OI label reads the ratio the right way round, the chain's 📌
# CART column + volume-financeiro header + the held-series pin beyond
# the top-30 cap.
# ══════════════════════════════════════════════════════════════════════════

class TestV2114ExactClassService:

    def _patch_engines(self, monkeypatch, captured=None):
        """[v2.1.14] the module-attr seam: the service calls
        put_call_ratio/_open_positions/available_maturities/options_chain
        through `_safe` with the ticker it resolved — a PETR4 page must
        hand the engines the FULL ticker (the class resolution lives in
        the engines, not in the service)."""
        import webui.services.options as optmod
        captured = {} if captured is None else captured
        _FUTURE = "2099-01-15"          # always future → the pill bar picks it

        def _pc(underlying="", days=90):
            captured["put_call_ratio"] = underlying
            return {"status": "ok", "underlying": "PETR",
                    "count": 1, "observations": [
                        {"ref_date": "2026-12-03", "call_volume": 1_000,
                         "put_volume": 500, "ratio": 0.5}]}

        def _op(underlying=""):
            captured["open_positions"] = underlying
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
            captured["available_maturities"] = underlying
            return {"status": "ok", "underlying": "PETR",
                    "maturities": [{"maturity": _FUTURE, "count": 5}]}

        monkeypatch.setattr(optmod, "put_call_ratio", _pc)
        monkeypatch.setattr(optmod, "_open_positions", _op)
        monkeypatch.setattr(optmod, "available_maturities", _mats)
        monkeypatch.setattr(optmod, "_fetch_spot_price",
                            lambda u: (41.0, "2026-12-03"))
        return captured

    def test_overview_passes_the_full_ticker_to_the_engines(self,
                                                            monkeypatch):
        """[v2.1.14] overview('PETR4') hands the engines 'PETR4' — the
        class resolution (PETR4's own book via instruments metadata)
        lives in the engines; a root-collapsed call would silently read
        the mixed PETR3+PETR4 book again."""
        from webui.services.options import OptionsService
        captured = self._patch_engines(monkeypatch)
        out = OptionsService().overview("PETR4")
        assert out["status"] == "ok"
        assert captured["put_call_ratio"] == "PETR4"
        assert captured["open_positions"] == "PETR4"
        assert captured["available_maturities"] == "PETR4"

    def test_overview_kpi_reads_put_call_oi(self, monkeypatch):
        """[v2.1.14] openai P1 — the value IS put/call (put OI ÷ call OI);
        the old 'Call/Put OI' label read the ratio backwards (a >1 read
        as call-heavy when it meant put-heavy)."""
        from webui.services.options import OptionsService
        self._patch_engines(monkeypatch)
        out = OptionsService().overview("PETR4")
        labels = [k["label"] for k in out["kpis"]]
        assert "Put/Call OI" in labels
        assert "Call/Put OI" not in labels
        by_label = {k["label"]: k for k in out["kpis"]}
        # 800 puts / 2.000 calls = 0,4000 — read the right way round
        assert by_label["Put/Call OI"]["value"] == "0,4000"

    def test_chain_columns_and_the_held_pin_beyond_the_cap(self,
                                                           monkeypatch):
        """[v2.1.14] the chain's own columns: the CART. marker first (a
        held series pins itself beyond the top-30 liquidity cap) + the
        volume column is FINANCIAL (R$ — the B3 layout's own field)."""
        import webui.services.options as optmod
        from webui.services.options import OptionsService

        # 30 liquid series + the held illiquid one (volume 100 — never
        # in a top-by-volume cap)
        options = [
            {"symbol": f"PETRG{30 + i}", "option_type": "CALL",
             "strike_parsed": float(30 + i), "maturity": "2099-01-15",
             "close": 5.0, "volume": 1_000_000.0,
             "best_bid": 4.9, "best_ask": 5.1}
            for i in range(30)
        ] + [
            {"symbol": "PETRZ15", "option_type": "CALL",
             "strike_parsed": 15.0, "maturity": "2099-01-15",
             "close": 1.0, "volume": 100.0,
             "best_bid": 0.9, "best_ask": 1.1},
        ]
        monkeypatch.setattr(
            optmod, "options_chain",
            lambda underlying="", maturity="", limit=200: {
                "status": "ok", "underlying": "PETR",
                "underlying_class": "PETR4", "class_filter": "exact",
                "maturity": maturity or "2099-01-15",
                "refdate": "2026-12-03", "count": len(options),
                "options": options})
        monkeypatch.setattr(
            optmod, "_open_positions",
            lambda underlying="": {"status": "not_found"})
        monkeypatch.setattr(optmod, "_held_option_tickers",
                            lambda u: {"PETRZ15"})

        out = OptionsService().chain("PETR4")
        assert out["status"] == "ok"
        sec = next(s for s in out["sections"]
                   if s["title"].startswith("Calls — PETR"))
        # the columns: the 📌 CART. marker first + the FINANCIAL volume
        assert sec["columns"][0] == "Cart."
        assert "Volume financeiro (R$)" in sec["columns"]
        # the held series is IN the ladder even beyond the top-30 cap
        syms = [r[1] for r in sec["rows"]]
        assert "PETRZ15" in syms
        assert len(sec["rows"]) == 31            # 30 capped + the 1 pinned
        pinned = next(r for r in sec["rows"] if r[1] == "PETRZ15")
        assert pinned[0] == {"text": "📌", "pill": "#0d9488",
                              "tooltip": "Série em carteira — pinada fora "
                                         "do top por volume."}
        # a regular (not held) row carries NO marker (the ladder is
        # strike-sorted — PETRZ15 is simply the lowest strike)
        regular = next(r for r in sec["rows"] if r[1] == "PETRG30")
        assert regular[0] == ""
        # the note discloses the cap + the pin
        assert "📌" in sec["note"] and "pinada" in sec["note"]
        assert "Mostrando 30 de 31" in sec["note"]
