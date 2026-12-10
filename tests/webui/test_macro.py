"""tests/webui/test_macro.py — the macro page's service + the page's own
UI pins (was scattered across the v2.2.10 round file): the 20y
windows, the CDI daily read, the focus split into inner subtabs, the
atividade side-by-side pairs.

[v2.2.0.12] THE ROUND DISSOLUTION — the v2.2.0 per-round files are
gone (the standing rule of the conftest's ONE map): this file is the
topical home the v2.2.0.10 macro round's tests moved into. The macro
KPI/snapshot payloads that ride the Painel's 📈 cards keep their own
tests in test_painel.py — this file owns the macro PAGE's family.

Run:  python -m pytest tests/webui/test_macro.py -v"""

from __future__ import annotations

import pytest

from tests.webui.conftest import REPO



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the v2.2.0.10 USER ROUND's macro page pins
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV22010MacroPagePins:
    """The user's v2.2.0.10 batch's 📈 half: the 20y windows, the
    CDI daily ladder, the atividade side-by-side pairs and the
    focus split into inner subtabs (was the TestV22010UserRoundPins
    split)."""

    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    MACRO = (REPO / "webui" / "templates" / "pages" / "macro.html"
             ).read_text(encoding="utf-8")
    NAV = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")
    REGISTRY = (REPO / "webui" / "adapters" / "registry.py"
                ).read_text(encoding="utf-8")

    # ── u6: the CDI daily + the 20y windows ──────────────────────────
    def test_the_cdi_reads_daily_everywhere(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert '"CDI (diária)"' in src
        assert '"CDI (anualizada)"' not in src
        assert "_pct(cdi.get(\"value\"), 4)" in src
        assert "_dtip_cell" in src
        # the daily ladder (÷252 twin) lives in the ONE color home
        jsrc = (REPO / "skills" / "_colors" / "juros.py"
                ).read_text(encoding="utf-8")
        assert "_DAILY_RANGES" in jsrc
        assert "def juros_daily_range_color" in jsrc

    def test_the_20y_windows(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert "_DAYS = 7305" in src
        assert "_MONTHS = 240" in src
        assert "['20y', '20A']" in self.JS
        assert "'20y': 240" in self.JS
        # the page documents the window + the roadmap names the next
        # OData doors
        assert "20 anos" in self.MACRO
        rmap = (REPO / "docs" / "webui" / "ROADMAP.md"
                ).read_text(encoding="utf-8")
        assert "SGS OData: the LONGER WINDOWS" in rmap

    # ── u7: the atividade side-by-side pairs ─────────────────────────
    def test_atividade_pairs_charts_and_tables(self):
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert 'pib_table["layout"] = "side-by-side"' in src
        assert 'sal_table["layout"] = "side-by-side"' in src
        # the compose order: BOTH charts consecutive (one shared grid)
        # before the tables
        i_charts = src.index("if pib_chart:\n            "
                             "sections.append(pib_chart)")
        assert i_charts > 0

    # ── u8: the focus split ──────────────────────────────────────────
    def test_the_focus_subtabs(self):
        for sid in ("focus_ipca", "focus_selic", "focus_cambio"):
            assert f'"{sid}"' in self.NAV
            assert f'"macro:{sid}"' in self.REGISTRY
            assert f'id="tab-macro-{sid}"' in self.MACRO
        # the legacy trio keeps its pane + adapter (old bookmarks)
        assert '"macro:focus"' in self.REGISTRY
        assert 'id="tab-macro-focus"' in self.MACRO
        src = (REPO / "webui" / "services" / "macro.py"
               ).read_text(encoding="utf-8")
        assert "def focus_ipca(self)" in src
        assert "def focus_selic(self)" in src
        assert "def focus_cambio(self)" in src



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fixes round's macro payloads (behavioral)
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── part 2 (behavioral): the macro payloads ─────────────────────────────────

class TestV22010MacroBehavioral:
    """The atividade pairing order + the focus split, run against
    monkeypatched sources (the test_painel.py macro-fake pattern)."""

    def test_atividade_composes_charts_first_then_tables(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_series(code, days=7305):
            if code == 4380:   # PIB nominal trimestral (R$ mi)
                return {"status": "ok", "observations": [
                    {"ref_date": f"{y}-{m:02d}-01", "value": 2000.0 + i}
                    for i, (y, m) in enumerate(
                        [("2025", 9), ("2025", 12), ("2026", 3),
                         ("2026", 6)])]}
            if code == 1619:   # salário mínimo
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": 1518.0}
                    for m in range(1, 7)]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().atividade()
        assert rep["status"] == "ok"
        kinds = [s["type"] for s in rep["sections"]]
        # charts first (both — one shared grid), then the two
        # side-by-side tables
        assert kinds == ["chart", "chart", "table", "table"]
        assert rep["sections"][2]["layout"] == "side-by-side"
        assert rep["sections"][3]["layout"] == "side-by-side"
        assert "PIB" in rep["sections"][0]["title"]
        assert "Salário" in rep["sections"][1]["title"]

    def test_focus_ipca_renders_only_the_ipca_set(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_focus(indicador, frequency):
            assert indicador in ("IPCA", "Selic", "Câmbio")
            return {"status": "ok", "observations": [
                {"data": f"2026-12-{d:02d}", "data_referencia": "2027-12",
                 "media": 4.2, "mediana": 4.3, "minimo": 4.0,
                 "maximo": 4.6, "numero_respondentes": 80}
                for d in range(1, 5)]}

        monkeypatch.setattr(mm, "_safe_focus", _fake_focus)
        rep = mm.MacroService().focus_ipca()
        assert rep["status"] == "ok"
        assert rep["kpis"][0]["label"].startswith("IPCA")
        titles = " | ".join(s["title"] for s in rep["sections"])
        assert "IPCA" in titles
        assert "Selic" not in titles and "Câmbio" not in titles
        # one KPI only (the split pane carries its own indicator)
        assert len(rep["kpis"]) == 1

    def test_focus_selic_and_cambio_too(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_focus(indicador, frequency):
            return {"status": "ok", "observations": [
                {"data": "2026-12-04", "data_referencia": "2027",
                 "media": 11.0, "mediana": 11.2, "minimo": 10.5,
                 "maximo": 12.0, "numero_respondentes": 90}]}

        monkeypatch.setattr(mm, "_safe_focus", _fake_focus)
        svc = mm.MacroService()
        for method, name in (("focus_selic", "Selic"),
                             ("focus_cambio", "Câmbio")):
            rep = getattr(svc, method)()
            assert rep["status"] == "ok"
            assert rep["kpis"][0]["label"].startswith(name)
            assert len(rep["kpis"]) == 1

    def test_the_daily_cdi_kpi_and_table_row(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_last(code):
            val = {11: 0.05, 12: 0.05, 432: 13.75, 433: 0.14, 189: 1.47,
                   1: 5.8889, 226: 0.1715, 1619: 1621.0}.get(code)
            return ({"status": "ok", "value": val,
                     "ref_date": "2026-12-10"}
                    if val is not None else {"status": "not_synced"})

        def _fake_series(code, days=7305):
            if code in (433, 189):
                monthly = {433: 0.14, 189: 1.47}[code]
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": monthly}
                    for m in range(1, 13)]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_last", _fake_last)
        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().overview()
        by_label = {k["label"]: k for k in rep["kpis"]}
        # the KPI reads the DAILY value, wears the daily ladder's chip
        cdi_kpi = by_label["CDI (diária)"]
        assert cdi_kpi["value"] == "0,0500%"
        assert "Anualizada" in cdi_kpi["tooltip"]
        assert cdi_kpi["chip"]["bg"]  # the ÷252 twin's own band
        # the table row: daily cell + daily chip + annualized tooltip
        tbl = next(s for s in rep["sections"]
                   if s.get("title") == "Indicadores Atuais")
        row = next(r for r in tbl["rows"] if r[0] == "CDI (diária)")
        assert row[1]["text"] == "0,0500%"
        assert row[1]["chip"]["bg"]
        assert "Anualizada" in row[1]["tooltip"]
        assert row[2] == "% a.d."
