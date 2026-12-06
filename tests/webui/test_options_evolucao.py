"""tests/webui/test_options_evolucao.py — [v2.1.9] the Opções Evolução subtab.

The user's "PETR4 - 17.0" workbook as a subtab: one row per retained
RptDt — the strike médio COMPOSTO per side (Σ(strike × posições) /
Σ(posições) — the sheet's PM C formula; the count-based simple PM is
obsolete and deliberately NOT built), the diff composta, the
nº-de-séries razão and the 20-pregões mean ± 2σ banda (the sheet's
AV/SD/UB/LB) over the underlying's closes.

The data layer (open_positions_history) has its own engine tests
(tests/data_sources/b3/api/test_api_open_positions.py); this file pins
the SERVICE payload — the KPIs, the 4 sections, the honest notes — with
the query engine mocked at the module seam.
"""
from __future__ import annotations

import pytest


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
        PMC lines + the banda ("as it is"). The band math stays the
        population σ of the closes ON/BEFORE each day."""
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
        assert ds["Séries Calls"]["type"] == "bar"
        assert ds["Séries Calls"]["data"] == [2, 3]
        assert ds["Séries Calls"]["backgroundColor"] == "#6FA8DC"
        assert ds["Séries Calls"]["yAxisID"] == "y"
        assert ds["Séries Puts"]["type"] == "line"
        assert ds["Séries Puts"]["data"] == [1, 2]
        assert ds["Séries Puts"]["stepped"] is True
        assert ds["Séries Puts"]["fill"] is True
        assert ds["Séries Puts"]["borderColor"] == "#F1C232"
        assert ds["Séries Puts"]["yAxisID"] == "y"
        # the RIGHT pair rides y1 (R$): cotação + the composite strikes
        assert ds["Cotação"]["data"] == [41.2, 41.4]
        assert ds["Cotação"]["yAxisID"] == "y1"
        assert ds["PMC Calls"]["data"] == [47.5, 48.0]
        assert ds["PMC Calls"]["yAxisID"] == "y1"
        assert ds["PMC Puts"]["data"] == [40.5, 41.0]
        assert ds["PMC Puts"]["yAxisID"] == "y1"
        # the axes: LEFT = nº de séries (beginAtZero), RIGHT = R$
        assert cd["options"]["scales"]["y"]["position"] == "left"
        assert cd["options"]["scales"]["y"]["title"]["text"] == "Nº de séries"
        assert cd["options"]["scales"]["y"]["beginAtZero"] is True
        assert cd["options"]["scales"]["y1"]["position"] == "right"
        assert cd["options"]["scales"]["y1"]["title"]["text"] == "R$"
        # the band math (the workbook's AVERAGE + STDEV.P on the closes
        # ON/BEFORE each day): day 1 mean(41.0, 41.2)=41.1, σ=0.1
        assert ds["Média 20 pregões"]["data"][0] == pytest.approx(41.1)
        assert ds["Banda +2σ"]["data"][0] == pytest.approx(41.3)
        assert ds["Banda −2σ"]["data"][0] == pytest.approx(40.9)
        # day 2: mean(41.0, 41.2, 41.4)=41.2, σ=sqrt(0.08/3)≈0.16330
        assert ds["Média 20 pregões"]["data"][1] == pytest.approx(41.2)
        assert ds["Banda +2σ"]["data"][1] == pytest.approx(41.2 + 2 * 0.1632993)
        assert ds["Banda −2σ"]["data"][1] == pytest.approx(41.2 - 2 * 0.1632993)
        # [v2.1.10] the chart text is SHORT (the user's ask)
        assert len(sec["description"]) < 220
        assert "barras azuis" in sec["description"]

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
        CODED columns (green > 1, yellow = 1, red < 1 — the workbook's
        H/I/J columns, one dataset per color, data only when the
        condition holds); RIGHT = the two diffs (composto in R$ solid,
        nº calls − nº puts dashed)."""
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        sec = out["sections"][1]
        cd = sec["chart_data"]
        assert cd["type"] == "bar"
        ds = {d["label"]: d for d in cd["data"]["datasets"]}
        # day 1: 2 calls > 1 put → green 2.0; day 2: 3 > 2 → green 1.5
        assert ds[">1"]["data"] == [2.0, 1.5]
        assert ds[">1"]["backgroundColor"] == "#6AA84F"
        # never > 1 in the fixture → the yellow/red columns read nulls
        assert ds["=1"]["data"] == [None, None]
        assert ds["=1"]["backgroundColor"] == "#F1C232"
        assert ds["<1"]["data"] == [None, None]
        assert ds["<1"]["backgroundColor"] == "#CC0000"
        # the diffs on the RIGHT axis: composto (solid) + séries (dashed)
        assert ds["Diff composto"]["data"] == [7.0, 7.0]
        assert ds["Diff composto"]["yAxisID"] == "y1"
        assert ds["Diff séries"]["data"] == [1, 1]   # calls − puts
        assert ds["Diff séries"]["yAxisID"] == "y1"
        assert ds["Diff séries"]["borderDash"] == [5, 4]
        # the axes: LEFT = razão (C/P), RIGHT = diferença
        assert cd["options"]["scales"]["y"]["title"]["text"] == "Razão (C/P)"
        assert cd["options"]["scales"]["y1"]["title"]["text"] == "Diferença"
        assert len(sec["description"]) < 220

    def test_chart2_the_ratio_colors_split_by_count(self, evolucao_mocks,
                                                    monkeypatch):
        """The color split follows the COUNTS (call_count vs put_count),
        not float comparisons on the razão — a 1:1 day reads the yellow
        column, a put-heavy day the red one."""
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
        assert ds[">1"]["data"] == [None, None]
        assert ds["=1"]["data"] == [1.0, None]     # 2 == 2 on day 1
        assert ds["<1"]["data"] == [None, 1 / 3]   # 1 < 3 on day 2

    def test_the_historico_table_newest_first(self, evolucao_mocks):
        from webui.services.options import OptionsService
        out = OptionsService().evolution("PETR4")
        # [v2.1.10] the table is the THIRD section (2 charts now)
        tbl = out["sections"][2]
        assert tbl["type"] == "table"
        assert tbl["sortable"] is True
        assert tbl["collapsed"] is True
        assert tbl["columns"] == [
            "Data", "Cotação", "Nº Calls", "Strike Calls (C)",
            "Nº Puts", "Strike Puts (C)", "Razão séries",
            "Diff composto", "Banda ±2σ"]
        # newest first: 03/12/2026 on top
        assert tbl["rows"][0][0] == "03/12/2026"
        assert tbl["rows"][1][0] == "02/12/2026"
        assert tbl["rows"][0][3] == "R$ 48,00"   # the composite strike
        assert tbl["rows"][1][3] == "R$ 47,50"
        # [v2.1.10] the honest notes live HERE now (the charts' text went
        # short per the user's ask)
        assert "COMPOSTO" in tbl["description"]
        assert "Σ(strike × posições)" in tbl["description"]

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
