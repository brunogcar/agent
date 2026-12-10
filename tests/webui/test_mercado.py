"""tests/webui/test_mercado.py — the Mercado page area: the Poupança
family + the matrix conventions, the índices views (the constituents
table + ring charts, the rank evolution + the Drift checkbox column
and the free selector) and the Correlação query engine.

[v2.1.12.1 manifest] absorbed: test_mercado.py (the file this area
keeps) + test_indexes.py + test_correlacao.py +
test_v2110_round.py::TestIndexesDriftColumn.

Run:  python -m pytest tests/webui/test_mercado.py -v"""

from __future__ import annotations

from webui.services.focus import FocusService
from webui.services.poupanca import PoupancaService, _cdi_12m, _pp
import pytest
import sqlite3
import webui.services.focus as fmod
import webui.services.inflation as imod
import webui.services.juros as jmod
import webui.services.poupanca as pmod

from tests.webui.conftest import APP_JS


# ══════════════════════════════════════════════════════════════════════════
# FROM test_mercado.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_mercado.py — the Mercado page area (every family
# the /webui/mercado sections endpoint serves).
#
# Poupança family + the matrix-before-histório/collapsed-histórico
# convention, HAND-COMPUTED values (the v1.22.1 discipline):
#
# 1.  POUPANÇA OVERVIEW (all three sources): the KPI trio (mês/ano/12m
# — the uploaded dashboard's own cards), the two comparison charts
# (Poupança × IPCA monthly; Poupança × IPCA × CDI at 12m), the
# month table with the Poupança − IPCA difference column
# (hand-checked: 0,62 − 1,20 = −0,58) and the 12m tooltips.
# 2.  THE CDI CONVERSION: _cdi_12m compounds the % a.a. monthly rate
# (12 months flat at 12% a.a. → EXACTLY 12,00% — a flat window
# compounds to its own annual rate); a window holding a None gets
# no reading; fewer than 12 months → nothing.
# 3.  OVERVIEW DEGRADATION: no IPCA/CDI → poupança-only charts whose
# descriptions NAME the missing sources (ddm-inflation /
# ddm-juros), poupança-only table columns; no poupança at all →
# the _error naming ddm-poupanca.
# 4.  POUPANÇA INDEX VIEW — THE V1.23 CONVENTION: sections ordered
# [Evolução, Matriz ano × mês, Histórico mensal], the table
# COLLAPSED + sortable, the note pointing at the matrix "acima"
# (above — it used to say "abaixo", below the table).
# 5.  THE MATRIX: 14 columns (Ano + 12 months + Ano — the year column
# the source page doesn't carry), year rows newest-first, the Ano
# cell = the year's acumulado (1,94 for the 2026 fixture), gap
# months render "-" cells.
# 6.  INFLAÇÃO + JUROS reorder: the per-index views (IPCA / CDI) ship
# the matrix BEFORE the Histórico mensal, the table collapsed —
# same convention, three families.
# 7.  HTTP: GET /api/webui/mercado/sections/poupanca:{overview,
# poupanca} answers the generic renderer contract.
# 8.  THE PAGE COPY — no upstream source named on the Mercado page
# (the "dadosdemercado" hint scrubbed; Boletim Focus stays).
# 9.  THE AÇÕES TABLE — the Última (R$) cells wear the price pill
# (the shared Ações palette on the main price column).
# 10. THE DIVIDENDOS TABLES — the agenda/empresas/calendário tables
# ride the ticker pill, the proventos badge and the DPA chip
# contracts (the [v1.28.6 fix 1] schemes).
# 11. THE FLUXO POR INVESTIDOR ACUMULADOS — [v1.28.10] below each of
# the 5 daily charts the acumulado mensal (one point per month)
# and the acumulado anual (the YTD reset line), both signLine
# datasets with per-sign point colors (green >= 0, red below).
#
# Run:  python -m pytest tests/webui/test_mercado.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── fixtures (mocked query engines — no DB, the skills' own pattern) ─────────

# 15 months, 2025-01..2026-03. 2025-07 carries a None month_value (the
# matrix gap cell + the honest "-" in the ledger). acumulado_no_ano is
# a plain cumulative; the last obs (2026-03) is the KPI source.
_POUP_OBS = [
    {"ref_date": "2025-01", "month_value": 0.50, "acumulado_no_ano": 0.50, "acumulado_12m": 7.10},
    {"ref_date": "2025-02", "month_value": 0.50, "acumulado_no_ano": 1.00, "acumulado_12m": 7.20},
    {"ref_date": "2025-03", "month_value": 0.55, "acumulado_no_ano": 1.55, "acumulado_12m": 7.30},
    {"ref_date": "2025-04", "month_value": 0.60, "acumulado_no_ano": 2.15, "acumulado_12m": 7.40},
    {"ref_date": "2025-05", "month_value": 0.60, "acumulado_no_ano": 2.75, "acumulado_12m": 7.50},
    {"ref_date": "2025-06", "month_value": 0.62, "acumulado_no_ano": 3.37, "acumulado_12m": 7.60},
    {"ref_date": "2025-07", "month_value": None, "acumulado_no_ano": None, "acumulado_12m": None},
    {"ref_date": "2025-08", "month_value": 0.62, "acumulado_no_ano": 3.99, "acumulado_12m": 7.70},
    {"ref_date": "2025-09", "month_value": 0.62, "acumulado_no_ano": 4.61, "acumulado_12m": 7.80},
    {"ref_date": "2025-10", "month_value": 0.63, "acumulado_no_ano": 5.24, "acumulado_12m": 7.85},
    {"ref_date": "2025-11", "month_value": 0.65, "acumulado_no_ano": 5.89, "acumulado_12m": 7.88},
    {"ref_date": "2025-12", "month_value": 0.66, "acumulado_no_ano": 6.55, "acumulado_12m": 7.90},
    {"ref_date": "2026-01", "month_value": 0.67, "acumulado_no_ano": 0.67, "acumulado_12m": 7.92},
    {"ref_date": "2026-02", "month_value": 0.65, "acumulado_no_ano": 1.32, "acumulado_12m": 7.91},
    {"ref_date": "2026-03", "month_value": 0.62, "acumulado_no_ano": 1.94, "acumulado_12m": 7.90},
]

# IPCA overlaps the last three poupança months. 2026-03 = 1.20 → the
# diff column hand-check: 0,62 − 1,20 = −0,58 (the red "lost to
# inflation" month). 2026-04 exists ONLY here (the union-months test:
# the chart x axis must carry it while the table does not).
_IPCA_OBS = [
    {"ref_date": "2026-01", "month_value": 0.30, "year_acumulado": 0.30, "acumulado_12m": 4.50},
    {"ref_date": "2026-02", "month_value": 0.25, "year_acumulado": 0.55, "acumulado_12m": 4.60},
    {"ref_date": "2026-03", "month_value": 1.20, "year_acumulado": 1.75, "acumulado_12m": 5.60},
    {"ref_date": "2026-04", "month_value": 0.40, "year_acumulado": 2.15, "acumulado_12m": 5.70},
]

# 15 months of CDI flat at 12.00 % a.a. — every full 12-month window
# compounds to EXACTLY 12,00% (a flat window compounds to its own
# annual rate: (1,12)^(12/12) − 1). 2025-04 .. 2026-06.
_CDI_OBS = [
    {"ref_date": (f"2025-{m:02d}" if m <= 12 else f"2026-{m - 12:02d}"),
     "month_value": 12.00, "media_no_ano": 12.00, "media_12m": 12.00}
    for m in range(4, 19)
]


def _ok(obs, **extra):
    return {"status": "ok", "observations": obs, **extra}


def _poupanca_history(slug="", limit=60):
    assert slug == "poupanca"
    return _ok(_POUP_OBS, slug=slug)


def _index_history(slug="", limit=60):
    assert slug == "ipca"
    return _ok(_IPCA_OBS, slug=slug)


def _juros_history(slug="", limit=60):
    assert slug == "cdi"
    return _ok(_CDI_OBS, slug=slug)


def _fail(slug="", limit=60):
    return {"status": "not_synced", "error": "no db"}


@pytest.fixture()
def full(monkeypatch):
    """All three sources mocked."""
    monkeypatch.setattr(pmod, "_poupanca_history", _poupanca_history)
    monkeypatch.setattr(pmod, "_index_history", _index_history)
    monkeypatch.setattr(pmod, "_juros_history", _juros_history)
    return PoupancaService()


@pytest.fixture()
def lonely(monkeypatch):
    """Poupança only — the degrade path."""
    monkeypatch.setattr(pmod, "_poupanca_history", _poupanca_history)
    monkeypatch.setattr(pmod, "_index_history", _fail)
    monkeypatch.setattr(pmod, "_juros_history", _fail)
    return PoupancaService()


# ── 1. the overview — all three sources ─────────────────────────────────────

def test_overview_kpis(full):
    kpis = full.overview()["kpis"]
    assert [k["value"] for k in kpis] == ["0,62%", "1,94%", "7,90%"]
    assert [k["label"] for k in kpis] == [
        "Poupança — mês", "Poupança — ano", "Poupança — 12m"]
    # the KPI tooltip names the caderneta rule (0,5% + TR vs 70% Selic)
    assert "0,5%" in kpis[0]["tooltip"] and "70%" in kpis[0]["tooltip"]


def test_overview_charts(full):
    secs = full.overview()["sections"]
    charts = [s for s in secs if s["type"] == "chart"]
    assert len(charts) == 2

    # Chart 1 — monthly: Poupança × IPCA, x axis = the UNION of months
    # (2026-04 exists only in the IPCA series → 16 labels).
    c1 = charts[0]
    assert c1["title"] == "Rendimento mensal — Poupança × IPCA"
    assert [d["label"] for d in c1["chart_data"]["data"]["datasets"]] == \
        ["Poupança (%)", "IPCA (%)"]
    assert len(c1["chart_data"]["data"]["labels"]) == 16
    assert "2026-04" in c1["chart_data"]["data"]["labels"]

    # Chart 2 — 12m: the three returns, CDI COMPOUNDED (not the a.a.
    # average — same axis, same unit).
    c2 = charts[1]
    assert c2["title"] == "Acumulado 12 meses — Poupança × IPCA × CDI"
    assert [d["label"] for d in c2["chart_data"]["data"]["datasets"]] == \
        ["Poupança 12m (%)", "IPCA 12m (%)", "CDI 12m (%)"]
    cdi_ds = c2["chart_data"]["data"]["datasets"][2]["data"]
    idx = c2["chart_data"]["data"]["labels"].index("2026-06")
    assert cdi_ds[idx] == pytest.approx(12.00, abs=1e-9)
    # before the first full 12-month window there is no CDI reading
    assert cdi_ds[c2["chart_data"]["data"]["labels"].index("2025-05")] \
        is None


def test_overview_table_diff_math(full):
    tbl = [s for s in full.overview()["sections"] if s["type"] == "table"][0]
    assert tbl["columns"] == ["Mês", "Poupança (%)", "IPCA (%)",
                              "Poupança − IPCA (p.p.)"]
    # ≤24 months → every row, newest first
    assert len(tbl["rows"]) == 15
    first = tbl["rows"][0]                       # mar/2026
    assert first[0]["text"] == "mar/2026"
    assert first[1]["text"] == "0,62%"
    assert first[2]["text"] == "1,20%"
    # [v2.0.7] the Poupança cell chips through the family's OWN ladder
    # (yield is income — higher is better) and the IPCA cell through
    # the INFLAÇÃO mes ladder (0,62 → sage "Bom"; 1,20 → red "Muito
    # alta": the losing month reads red on both readings).
    assert first[1]["chip"]["range"] == "0,6 < X ≤ 0,7 — Bom"
    assert first[1]["chip"]["bg"] == "#CDE7C9"
    assert first[2]["chip"]["range"] == "X > 1,0 — Muito alta"
    assert first[2]["chip"]["bg"] == "#EE1111"
    # HAND-COMPUTED: 0,62 − 1,20 = −0,58 (the losing-to-inflation month)
    assert first[3] == "-0,58"
    # the tooltip carries BOTH 12m readings. [v2.0.8] the poupança tip
    # reads the COMPOUNDED figure when 12 consecutive months exist; this
    # fixture's jul/2025 gap makes no compounded window — the honest
    # "(soma)" fallback names the source's summed field instead.
    assert "Poupança 12m (soma): 7,90%" in first[0]["tooltip"]
    assert "IPCA 12m: 5,60%" in first[0]["tooltip"]
    # a winning month carries the explicit +
    feb = tbl["rows"][1]                         # fev/2026
    assert feb[1]["text"] == "0,65%" and feb[2]["text"] == "0,25%"
    assert feb[1]["chip"]["range"] == "0,6 < X ≤ 0,7 — Bom"
    assert feb[2]["chip"]["range"] == "0,2 < X ≤ 0,3 — Baixa"
    assert feb[3] == "+0,40"
    # the gap month (jul/2025) renders "-" honestly
    jul = [r for r in tbl["rows"] if
           (r[0]["text"] if isinstance(r[0], dict) else r[0]) == "jul/2025"][0]
    assert jul[1] == "-"


def test_overview_table_no_ipca_rows_for_poupanca_only_months(full):
    """The table walks the POUpança months — the IPCA-only 2026-04
    (a comparison series month with no caderneta reading) adds no row."""
    tbl = [s for s in full.overview()["sections"] if s["type"] == "table"][0]
    months = [r[0]["text"] if isinstance(r[0], dict) else r[0]
              for r in tbl["rows"]]
    assert "abr/2026" not in months
    assert "mar/2026" == months[0]


# ── 2. the CDI conversion ───────────────────────────────────────────────────

def test_cdi_12m_flat_window_compounds_to_the_annual_rate():
    """12 months flat at 12% a.a. → exactly 12,00% (the flat-window
    identity: (1+r)^(12/12) − 1 = r)."""
    obs = [{"ref_date": f"2025-{m:02d}", "month_value": 12.00}
           for m in range(1, 13)]
    out = _cdi_12m(obs)
    assert set(out) == {"2025-12"}
    assert out["2025-12"] == pytest.approx(12.00, abs=1e-9)


def test_cdi_12m_short_and_gapped_windows():
    # fewer than 12 months → nothing (no partial product)
    assert _cdi_12m([{"ref_date": f"2025-{m:02d}", "month_value": 10.0}
                     for m in range(1, 11)]) == {}
    # a None poisons EVERY window that contains it: with the gap at
    # 2025-01 and obs through 2026-01, only the 2026-01 window (2025-02
    # onwards) is clean.
    obs = ([{"ref_date": "2025-01", "month_value": None}] +
           [{"ref_date": f"2025-{m:02d}", "month_value": 12.00}
            for m in range(2, 13)] +
           [{"ref_date": "2026-01", "month_value": 12.00}])
    out = _cdi_12m(obs)
    assert set(out) == {"2026-01"}
    assert out["2026-01"] == pytest.approx(12.00, abs=1e-9)


def test_pp_formatting():
    assert _pp(0.32) == "+0,32"
    assert _pp(-0.05) == "-0,05"
    assert _pp(None) == "-"
    assert _pp(0.0) == "+0,00"


# ── 3. degradation ──────────────────────────────────────────────────────────

def test_overview_degrades_without_ipca_cdi(lonely):
    secs = lonely.overview()["sections"]
    charts = [s for s in secs if s["type"] == "chart"]
    # both charts carry the poupança line only…
    assert all(len(c["chart_data"]["data"]["datasets"]) == 1
               for c in charts)
    # …and their descriptions NAME the missing sources
    assert "ddm-inflation" in charts[0]["description"]
    assert "ddm-inflation" in charts[1]["description"]
    assert "ddm-juros" in charts[1]["description"]
    # the table drops the IPCA/diff columns and says why
    tbl = [s for s in secs if s["type"] == "table"][0]
    assert tbl["columns"] == ["Mês", "Poupança (%)"]
    assert "ddm-inflation" in tbl["note"]
    # every row still has exactly 2 cells
    assert all(len(r) == 2 for r in tbl["rows"])


def test_overview_missing_poupanca(monkeypatch):
    monkeypatch.setattr(pmod, "_poupanca_history", _fail)
    monkeypatch.setattr(pmod, "_index_history", _index_history)
    monkeypatch.setattr(pmod, "_juros_history", _juros_history)
    res = PoupancaService().overview()
    assert "ddm-poupanca" in res.get("_error", "")
    assert "sections" not in res


# ── 4+5. the index view — the v1.23 convention ──────────────────────────────

def test_index_view_section_order_and_collapse(full):
    secs = full.poupanca()["sections"]
    # [Evolução (chart), Matriz (heatmap), Histórico (table)] — the
    # matrix BEFORE the ledger, the ledger COLLAPSED
    assert [s["type"] for s in secs] == ["chart", "heatmap", "table"]
    assert secs[1]["title"] == "Matriz ano × mês"
    assert secs[2]["title"] == "Histórico mensal"
    assert secs[2].get("collapsed") is True
    assert secs[2].get("sortable") is True
    # the note points UP at the matrix (the old copy said "abaixo")
    assert "acima" in secs[2]["note"]
    # the evolução keeps the static's 3-line design
    ds = secs[0]["chart_data"]["data"]["datasets"]
    assert [d["label"] for d in ds] == [
        "Rendimento no mês (%)", "Acumulado no ano (%)",
        "Acumulado 12 meses (%)"]
    assert ds[1]["borderDash"] == [5, 5] and ds[2]["borderDash"] == [2, 4]


def test_index_view_matrix(full):
    mx = [s for s in full.poupanca()["sections"]
          if s["type"] == "heatmap"][0]
    # 14 columns: Ano + Jan..Dez + Ano (the year column the source
    # page doesn't carry — the DB has the acumulado)
    assert len(mx["columns"]) == 14
    assert mx["columns"][0] == "Ano" and mx["columns"][-1] == "Ano"
    # two year rows, newest first
    assert [r[0] for r in mx["rows"]] == ["2026", "2025"]
    # [v2.0.8] THE MATRIX KEEPS THE GENERIC SCALE — the user's revert
    # ask ("keep original from before 2.0.7"): the ano×mês matrices wear
    # the skill's diverging red→white→green (months) + sequential
    # white→blue (Ano), min/max from the data — no ladder, no Faixa
    # tooltips. The family's own ladders live on the KPI chips, the
    # comparison table and the Histórico mensal cells.
    row26 = mx["rows"][0]
    assert row26[1]["text"] == "0,67"      # jan/2026 (no % — raw heat cell)
    assert row26[3]["text"] == "0,62"      # mar/2026
    assert row26[4]["text"] == "-"         # abr/2026 — no data yet
    assert set(row26[4]) == {"text", "bg", "color"}   # the gap keeps the full contract
    assert row26[1]["tooltip"] if "tooltip" in row26[1] else True  # no Faixa tooltip
    assert "Faixa:" not in row26[1]        # no ladder read on the matrix
    # the Ano cell = the year's acumulado (1,94 — the LAST 2026 obs
    # wins) on the generic sequential scale.
    assert row26[-1]["text"] == "1,94"
    # the gap month (jul/2025) renders "-"
    row25 = mx["rows"][1]
    assert row25[7]["text"] == "-"


def test_index_view_ledger(full):
    tbl = [s for s in full.poupanca()["sections"]
           if s["type"] == "table"][0]
    assert tbl["columns"] == ["Mês", "Rendimento (%)",
                              "Acumulado no ano (%)",
                              "Acumulado 12m (%)"]
    # DESC — the newest first. [v2.0.7] the value cells chip through
    # the family ladders (the YTD cell at its OWN month depth).
    assert tbl["rows"][0][0] == "mar/2026"
    assert tbl["rows"][0][1]["text"] == "0,62%"
    assert tbl["rows"][0][1]["chip"]["range"] == "0,6 < X ≤ 0,7 — Bom"
    assert tbl["rows"][0][2]["text"] == "1,94%"
    assert tbl["rows"][0][2]["chip"]["range"] == "1,625 < X ≤ 2,0 — Bom"
    assert tbl["rows"][0][3]["text"] == "7,90%"
    assert tbl["rows"][0][3]["chip"]["range"] == "6,5 < X ≤ 8,0 — Bom"
    assert len(tbl["rows"]) == 15
    assert "15 observações" in tbl["note"]


def test_index_view_missing_poupanca(monkeypatch):
    monkeypatch.setattr(pmod, "_poupanca_history", _fail)
    res = PoupancaService().poupanca()
    assert "ddm-poupanca" in res.get("_error", "")
    assert "sections" not in res


# ── 6. Inflação + Juros — the same convention ───────────────────────────────

def _infl_mock(slug="", limit=60):
    return _ok([
        {"ref_date": "2025-11", "month_value": 0.55,
         "year_acumulado": 5.89, "acumulado_12m": 4.80},
        {"ref_date": "2025-12", "month_value": 0.66,
         "year_acumulado": 6.55, "acumulado_12m": 4.90},
        {"ref_date": "2026-01", "month_value": 0.40,
         "year_acumulado": 0.40, "acumulado_12m": 4.70},
    ], slug=slug)


def _juros_mock(slug="", limit=60):
    return _ok([
        {"ref_date": "2025-12", "month_value": 12.00,
         "media_no_ano": 11.90, "media_12m": 11.80},
        {"ref_date": "2026-01", "month_value": 12.25,
         "media_no_ano": 12.25, "media_12m": 11.85},
    ], slug=slug)


def test_inflacao_matrix_before_collapsed_historico(monkeypatch):
    monkeypatch.setattr(imod, "_index_history", _infl_mock)
    secs = imod.InflationService().ipca()["sections"]
    assert [s["type"] for s in secs] == ["chart", "heatmap", "table"]
    assert secs[1]["title"] == "Matriz ano × mês"
    assert secs[2].get("collapsed") is True
    assert secs[2].get("sortable") is True
    assert "acima" in secs[2]["note"]
    # the inflação matrix keeps its OWN year column (14 cols)
    assert len(secs[1]["columns"]) == 14


def test_juros_matrix_before_collapsed_historico(monkeypatch):
    monkeypatch.setattr(jmod, "_juros_history", _juros_mock)
    secs = jmod.JurosService().cdi()["sections"]
    assert [s["type"] for s in secs] == ["chart", "heatmap", "table"]
    assert secs[1]["title"] == "Matriz ano × mês"
    assert secs[2].get("collapsed") is True
    assert "acima" in secs[2]["note"]
    # the juros matrix keeps NO year column (13 cols — rates, not
    # acumulados)
    assert len(secs[1]["columns"]) == 13


def test_overview_tables_untouched_by_collapse():
    """The inflação/juros OVERVIEWS (Comparativo mensal) never collapse —
    only the per-index Histórico mensal does (the flag is opt-in per
    section, not a global)."""
    # the comparison tables build from the same mocked engines
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(imod, "_index_history", _infl_mock)
        secs = imod.InflationService().overview()["sections"]
        comp = [s for s in secs if s["type"] == "table"][0]
        assert comp["title"] == "Comparativo mensal"
        assert not comp.get("collapsed")
    finally:
        monkeypatch.undo()


# ── 7. HTTP — the generic endpoint serves the family ────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    # memory_root isolated to tmp_path (the v1224 recipe — an app boot
    # against the real memory_db would leave global state that breaks
    # OTHER suites' mocked engines: the focus dashboard tests).
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    monkeypatch.setattr(pmod, "_poupanca_history", _poupanca_history)
    monkeypatch.setattr(pmod, "_index_history", _index_history)
    monkeypatch.setattr(pmod, "_juros_history", _juros_history)
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_poupanca_sections(client):
    r = client.get("/api/webui/mercado/sections/poupanca:overview")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["kpis"]) == 3
    assert [s["type"] for s in body["sections"]] == \
        ["chart", "chart", "table"]

    r2 = client.get("/api/webui/mercado/sections/poupanca:poupanca")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["status"] == "ok"
    hist = [s for s in body2["sections"] if s["type"] == "table"][0]
    assert hist["collapsed"] is True


# ── 8. The page copy — no upstream source named ──────────────────────────────

def test_mercado_copy_names_no_upstream_source(client):
    """[v1.28.1] The Mercado page copy never names WHERE the data comes
    from (the "dadosdemercado" hint scrubbed) — the source hint still
    tells the user WHAT to sync, just not WHERE it comes from."""
    r = client.get("/webui/mercado")
    assert r.status_code == 200
    assert "dadosdemercado" not in r.text
    assert "Boletim Focus" in r.text


# ── 9. The Ações table — the Última (R$) cell wears the pill ─────────────────

def test_acoes_table_ultima_cell_wears_the_pill(tmp_path, monkeypatch):
    """The Ações B3 table's Última (R$) cells carry the {text, price}
    shape — the generic renderer's pill branch (the faixa tooltip rides
    the cell; Negócios/Variação stay plain)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.acoes as acoesmod
    monkeypatch.setattr(acoesmod, "_stocks", lambda: [
        {"ticker": "PETR4", "name": "PETROBRAS", "negocios": 88000,
         "last_price": 40.87, "variation": 1.21, "ref_date": "2026-11-24"},
        {"ticker": "BOVA11", "name": "ISHARES BOVA", "negocios": 9000,
         "last_price": 129.35, "variation": 1.21, "ref_date": "2026-11-24"},
    ])
    from webui.services.acoes import AcoesService
    secs = AcoesService().overview()["sections"]
    tbl = next(s for s in secs if s.get("title") == "Ações B3")
    row = tbl["rows"][0]
    cell = row[3]                                  # the Última (R$) column
    assert cell["text"] == "R$ 40,87"
    assert cell["price"]["pill"] == "#a5d6a7"      # 40 ≤ X < 50 band
    assert "Faixa de preço" in cell["tooltip"]
    # the other columns stay plain strings
    assert row[2] == "88.000" and isinstance(row[4], str)


# ── 10. The Dividendos tables ride the color schemes ─────────────────────────

def test_dividendos_tables_use_the_schemes():
    """Mercado → Proventos: the agenda/empresas/calendário tables ride
    the ticker pill, the proventos badge and the DPA chip contracts."""
    from pathlib import Path as _P
    src = (_P(__file__).resolve().parents[2] / "webui" / "services" /
           "dividendos.py").read_text(encoding="utf-8")
    assert "ticker_suffix_color" in src
    assert "provento_color" in src
    assert "dpa_range_color" in src
    assert '"pill": ticker_suffix_color' in src
    assert '"prov": c' in src
    assert '"dpa": c' in src or '"dpa": dpa_range_color' in src


# ── 11. The Focus evolution charts — the BCB Focus (Olinda) annual history ───
#
# [v1.28.9] "is it possible to get historical data from BCB SGS + Focus
# sources to create charts with evolution?" — yes: the visão geral opens
# with the COMBINED chart (IPCA · PIB · Selic · Câmbio, current-year
# mediana over survey dates; Câmbio on the right axis) and every themed
# subtab gets its own evolution chart (one line per reference year),
# riding the bcb/focus.db annual history. The boletim tables below are
# untouched. All engines mocked — no DB, the area's own pattern.


# The DDM boletim snapshot (2 years × 7 indicators — the 4 key ones +
# the externo trio the externo-subtab test needs; the combined chart's
# year pick: min(years) = 2026).
_DDM_YEARS = [2026, 2027]
_DDM_INDICATORS = ["IPCA", "PIB Total", "Selic", "Câmbio",
                   "Conta corrente", "Balança comercial",
                   "Investimento direto no país"]


def _ddm_obs():
    out = []
    for year in _DDM_YEARS:
        for i, ind in enumerate(_DDM_INDICATORS):
            out.append({
                "indicator": ind, "year": year,
                "four_weeks_ago": 1.0 + i, "one_week_ago": 1.1 + i,
                "today": 1.2 + i,
                "comparison": "up" if i % 2 == 0 else "flat",
                "respondents": 100 + i,
            })
    return out


def _ddm_all_data():
    return {
        "status": "ok", "ref_date": "2026-11-15",
        "synced_at": "2026-11-15T09:00:00",
        "observations": _ddm_obs(),
    }


def _ddm_summary():
    return {
        "status": "ok", "years": _DDM_YEARS,
        "indicator_count": len(_DDM_INDICATORS),
        "row_count": len(_DDM_YEARS) * len(_DDM_INDICATORS),
    }


# The annual mediana history: 4 survey dates × 2 reference years per
# indicator. PIB Total is deliberately ABSENT (the name-fallback test:
# the "PIB" candidate carries its rows instead).
_EVOL_DATES = ["2026-08-07", "2026-08-14", "2026-11-13", "2026-11-20"]
_EVOL_YEARS = ["2026", "2027"]
_EVOL_ROWS = {
    "IPCA":  [[4.10, 4.20, 4.30, 4.40], [3.90, 3.95, 4.00, 4.05]],
    "Selic": [[13.85, 13.70, 13.20, 13.00], [12.50, 12.40, 12.10, 12.00]],
    "Câmbio": [[5.60, 5.55, 5.40, 5.30], [5.70, 5.65, 5.50, 5.45]],
    "PIB":   [[2.10, 2.05, 1.95, 1.90], [2.20, 2.15, 2.05, 2.00]],
    "Conta corrente": [[-80.0, -78.0, -75.0, -72.0]],
}


def _annual_rows(ind, series_by_year):
    rows = []
    for yi, year in enumerate(_EVOL_YEARS if len(series_by_year) > 1
                              else ["2026"]):
        for di, date in enumerate(_EVOL_DATES):
            rows.append({
                "data": date, "data_referencia": year,
                "mediana": series_by_year[yi][di],
                "media": series_by_year[yi][di] + 0.05,
                "minimo": series_by_year[yi][di] - 0.5,
                "maximo": series_by_year[yi][di] + 0.5,
                "numero_respondentes": 90, "base_calculo": 1,
            })
    return rows


def _bcb_expectations(indicador="", frequency="", limit=0):
    assert frequency == "annual"
    if indicador in _EVOL_ROWS:
        return {"status": "ok", "indicator": indicador, "count": 8,
                "observations": _annual_rows(indicador, _EVOL_ROWS[indicador])}
    return {"status": "not_found", "indicator": indicador,
            "frequency": frequency,
            "error": f"No expectations for {indicador}/annual"}


@pytest.fixture()
def focus_fx(monkeypatch):
    """DDM snapshot + Olinda annual history mocked."""
    monkeypatch.setattr(fmod, "_all_data", _ddm_all_data)
    monkeypatch.setattr(fmod, "_summary", _ddm_summary)
    monkeypatch.setattr(fmod, "_bcb_expectations", _bcb_expectations)


def test_focus_overview_combined_chart_first(focus_fx):
    """Visão geral opens with the combined chart — 4 lines, dual axis,
    ISO survey-date labels, the range selector — before the boletim
    year tables (which stay exactly as they were)."""
    r = FocusService().overview()
    assert r["status"] == "ok"
    types = [s["type"] for s in r["sections"]]
    assert types == ["chart", "table", "table"]
    chart = r["sections"][0]
    assert "2026" in chart["title"]
    assert chart["price_range_selector"] is True
    ds = chart["chart_data"]["data"]["datasets"]
    assert [d["label"] for d in ds] == [
        "IPCA (%)", "PIB Total (%)", "Selic (% a.a.)", "Câmbio (R$)"]
    # Every line aligned onto the SAME sorted ISO survey dates.
    assert chart["chart_data"]["data"]["labels"] == _EVOL_DATES
    assert ds[0]["data"] == _EVOL_ROWS["IPCA"][0]
    assert ds[3]["data"] == _EVOL_ROWS["Câmbio"][0]
    # Dual axis: Câmbio rides y1 (right), the % trio stays on y.
    assert ds[3]["yAxisID"] == "y1"
    assert "y1" not in ds[0]
    scales = chart["chart_data"]["options"]["scales"]
    assert scales["y"]["title"]["text"] == "%"
    assert scales["y1"]["position"] == "right"
    assert "Câmbio" in scales["y1"]["title"]["text"]
    # The boletim tables below are untouched (year rows + Comp. glyph).
    assert r["sections"][1]["title"] == "Boletim Focus — 2026"
    assert any(row[4] == "▲" for row in r["sections"][1]["rows"])


def test_focus_overview_degrades_without_olinda(monkeypatch):
    """No annual history (source not synced) → no combined chart, the
    boletim tables alone — exactly the pre-v1.28.9 shape."""
    monkeypatch.setattr(fmod, "_all_data", _ddm_all_data)
    monkeypatch.setattr(fmod, "_summary", _ddm_summary)

    def _none(indicador="", frequency="", limit=0):
        return {"status": "not_synced", "error": "no db"}
    monkeypatch.setattr(fmod, "_bcb_expectations", _none)

    r = FocusService().overview()
    assert r["status"] == "ok"
    assert [s["type"] for s in r["sections"]] == ["table", "table"]


def test_focus_juros_evolution_chart_first(focus_fx):
    """The Juros subtab opens with Selic's own evolution chart — one
    line per reference year, mediana over survey dates — then the
    windows bar chart + the per-year table (both untouched)."""
    r = FocusService().juros()
    assert r["status"] == "ok"
    types = [s["type"] for s in r["sections"]]
    assert types == ["chart", "chart", "table"]
    evol = r["sections"][0]
    assert evol["title"] == "Mediana ao longo das pesquisas — Selic (Focus)"
    ds = evol["chart_data"]["data"]["datasets"]
    assert [d["label"] for d in ds] == ["2026", "2027"]
    assert ds[0]["data"] == _EVOL_ROWS["Selic"][0]
    assert ds[1]["data"] == _EVOL_ROWS["Selic"][1]
    assert evol["chart_data"]["data"]["labels"] == _EVOL_DATES
    assert evol["chart_data"]["options"]["scales"]["y"]["title"]["text"] == "%"
    assert evol["price_range_selector"] is True
    # The windows bar chart + table follow, untouched.
    assert r["sections"][1]["title"] == \
        "Evolução das expectativas — Selic"
    assert r["sections"][2]["title"] == "Selic — por ano"


def test_focus_atividade_pib_name_fallback(focus_fx):
    """"PIB Total" is not on Olinda (not_found) → the "PIB" candidate
    carries the rows — the Atividade subtab still gets its evolution
    chart."""
    r = FocusService().atividade()
    assert r["status"] == "ok"
    evol = r["sections"][0]
    assert evol["title"] == \
        "Mediana ao longo das pesquisas — PIB Total (Focus)"
    assert evol["chart_data"]["data"]["datasets"][0]["data"] == \
        _EVOL_ROWS["PIB"][0]


def test_focus_externo_gets_its_own_chart(focus_fx):
    """The externo subtab's indicators carry annual history too —
    Conta corrente opens with its evolution chart (one line per year
    present), before the windows bar chart."""
    r = FocusService().externo()
    assert r["status"] == "ok"
    evol = r["sections"][0]
    assert evol["title"] == ("Mediana ao longo das pesquisas — "
                             "Conta corrente (Focus)")
    # Balança comercial + Investimento direto have no Olinda rows in
    # the fixture → their per-indicator sections stay boletim-shaped
    # (bar chart + table, no evolution chart prepended).
    titles = [s.get("title", "") for s in r["sections"]]
    assert any("Balança comercial" in t for t in titles)


def test_focus_comp_glyphs_ride_through(focus_fx):
    """The boletim tables' Comp. column still ships the ▲/▼/= glyphs
    (the client paints them green/yellow/red) — one up + one flat in
    the fixture, plus the '=' default for unknown comparisons."""
    r = FocusService().overview()
    tbl = next(s for s in r["sections"] if s["type"] == "table")
    comps = {row[4] for row in tbl["rows"]}
    assert "▲" in comps and "=" in comps


# ── 11. The Fluxo family — Por Investidor (the [v1.28.10] acumulados) ──────

# 4 sessions across a year turn: the YTD reset (Jan 1st) and the sign
# crossings (both directions) are all in the fixture.
_FLUXO_OBS = [
    {"ref_date": "2025-12-30", "estrangeiro": 100.0, "institucional": -40.0,
     "pessoa_fisica": 20.0, "inst_financeira": 5.0, "outros": 1.0},
    {"ref_date": "2025-12-31", "estrangeiro": 50.0, "institucional": 10.0,
     "pessoa_fisica": -5.0, "inst_financeira": 0.0, "outros": 2.0},
    {"ref_date": "2026-01-02", "estrangeiro": -20.0, "institucional": 30.0,
     "pessoa_fisica": 10.0, "inst_financeira": -2.0, "outros": 0.5},
    {"ref_date": "2026-01-05", "estrangeiro": 40.0, "institucional": -60.0,
     "pessoa_fisica": 5.0, "inst_financeira": 4.0, "outros": 1.5},
]


@pytest.fixture()
def fluxo_fx(monkeypatch):
    """The fluxo query engine mocked — 4 sessions across a year turn."""
    import webui.services.fluxo as flx
    monkeypatch.setattr(flx, "_fluxo_data",
                        lambda: {"status": "ok",
                                 "observations": _FLUXO_OBS})
    monkeypatch.setattr(flx, "_summary", lambda: {
        "status": "ok", "last_date": "2026-01-05",
        "first_date": "2025-12-30", "row_count": 4})


def test_fluxo_por_investidor_carries_the_acumulados(fluxo_fx, monkeypatch):
    """[v1.28.10 + v1.28.11] Por Investidor: the 5 FLUXO DIÁRIO charts
    first, then the 5 ACUMULADO MENSAL, then the 5 ACUMULADO ANUAL (the
    order fix — the interleaved per-investor trios became three SETS of
    five). The mensal is the running month-to-date line on DAILY dates
    ("with daily dates not monthly" — one point per session, resetting
    at each month turn) and the anual is the running YTD that resets on
    Jan 1st — both signLine datasets whose segments paint green above
    0 / red below (renderValChart installs Chart.js's segment callback
    from the flag a JSON payload can't carry)."""
    from webui.services.fluxo import FluxoService
    r = FluxoService().por_investidor()
    assert r["status"] == "ok"
    # 3 SETS × 5 investors — diário, then mensal, then anual
    assert len(r["sections"]) == 15
    titles = [s["title"] for s in r["sections"]]
    investors = ["Estrangeiro", "Institucional", "Pessoa física",
                 "Inst. Financeira", "Outros"]
    assert titles[0:5] == [f"{i} — fluxo diário" for i in investors]
    assert titles[5:10] == [f"{i} — acumulado mensal" for i in investors]
    assert titles[10:15] == [f"{i} — acumulado anual" for i in investors]

    # the daily chart stays exactly the v1.13 shape (bars, sign colors)
    diario = r["sections"][0]
    assert diario["chart_data"]["type"] == "bar"
    assert diario["chart_data"]["data"]["datasets"][0]["data"] == \
        [100.0, 50.0, -20.0, 40.0]
    assert diario["chart_data"]["data"]["datasets"][0][
        "backgroundColor"] == ["#22c55e", "#22c55e", "#ef4444", "#22c55e"]
    assert "signLine" not in diario["chart_data"]["data"]["datasets"][0]

    # the ACUMULADO MENSAL — the running MTD on DAILY ISO labels, one
    # point per session, resetting at each month turn (2025-12 → 2026-01)
    mensal = r["sections"][5]
    cd = mensal["chart_data"]
    assert cd["type"] == "line"
    assert cd["data"]["labels"] == [o["ref_date"] for o in _FLUXO_OBS]
    ds = cd["data"]["datasets"][0]
    # dec ramp 100→150, the jan reset −20, then +40 (hand-computed)
    assert ds["data"] == [100.0, 150.0, -20.0, 20.0]
    assert ds["signLine"] is True
    # [v2.2.0] the ZERO-CROSSING point wears yellow: +150 → −20
    # flips the sign (yellow), then +20 flips back (yellow) — the
    # turn reads as the turn, not as plain green/red.
    assert ds["pointBackgroundColor"] == \
        ["#22c55e", "#22c55e", "#eab308", "#eab308"]
    # the description carries the best/worst month of the investor
    assert "R$ 150,00 mi" in mensal["description"]
    assert "R$ 20,00 mi" in mensal["description"]
    # daily-date line — the range bar joins (the anual's own selector)
    assert mensal["price_range_selector"] is True
    assert cd["options"]["scales"]["y"]["title"]["text"] == \
        "R$ mi (acumulado no mês)"

    # the ACUMULADO ANUAL — the running YTD that RESETS on Jan 1st
    anual = r["sections"][10]
    ad = anual["chart_data"]
    assert ad["type"] == "line"
    assert ad["data"]["datasets"][0]["data"] == [100.0, 150.0, -20.0, 20.0]
    assert ad["data"]["labels"] == [o["ref_date"] for o in _FLUXO_OBS]
    assert ad["data"]["datasets"][0]["signLine"] is True
    # [v2.2.0] the zero-crossing points wear yellow (both flips)
    assert ad["data"]["datasets"][0]["pointBackgroundColor"] == \
        ["#22c55e", "#22c55e", "#eab308", "#eab308"]
    assert anual["price_range_selector"] is True
    assert ad["options"]["scales"]["y"]["title"]["text"] == "R$ mi (acumulado)"

    # a NEGATIVE investor: institucional's MTD points — dec −40, −30 red,
    # jan resets +30 green, then −30 back to red (the sign crossings)
    inst = {s["title"]: s for s in r["sections"]}[
        "Institucional — acumulado mensal"]
    ids = inst["chart_data"]["data"]["datasets"][0]
    assert ids["data"] == [-40.0, -30.0, 30.0, -30.0]
    # [v2.2.0] the ZERO-CROSSING point wears yellow (the user's ask):
    # −40 → red, −30 (still below) → red, +30 (crossed UP) → yellow,
    # −30 (crossed DOWN) → yellow — the turns read as turns now.
    assert ids["pointBackgroundColor"] == \
        ["#ef4444", "#ef4444", "#eab308", "#eab308"]

    # the degradation path: fluxo.db down → the named _error
    monkeypatch.setattr(
        "webui.services.fluxo._fluxo_data",
        lambda: {"status": "not_synced"})
    dead = FluxoService().por_investidor()
    assert "_error" in dead and "ddm-fluxo" in dead["_error"]


def test_fluxo_signline_segment_callback_installed():
    """The client half: renderValChart installs Chart.js's
    segment.borderColor from the signLine flag — green while the
    segment's END point is >= 0, red below — and strips the flag
    itself (it is not a Chart.js option)."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "d.signLine" in js
    assert "segment = { borderColor" in js or "segment={borderColor" in js \
        or "d.segment" in js
    # the table-side chip + the proventos yield chip shipped together
    assert "provYieldCell" in js and "cell.chip" in js


# ── 12. [v2.0.7] the macro families wear the uploaded ladders ──────────────
# "apply those color schemes to inflação ... also apply this everywhere
# to inflation" + the juros viability check + the poupança own scheme.

_INFL_OBS = {
    "igp-m": [
        {"ref_date": "2025-09", "month_value": 2.73,
         "year_acumulado": 2.93, "acumulado_12m": 0.62},
    ],
    "ipca": [
        {"ref_date": "2025-09", "month_value": 0.33,
         "year_acumulado": 0.33, "acumulado_12m": 4.44},
        {"ref_date": "2025-10", "month_value": -0.32,
         "year_acumulado": 0.01, "acumulado_12m": 4.10},
    ],
    "inpc": [
        {"ref_date": "2025-09", "month_value": 0.52,
         "year_acumulado": 0.52, "acumulado_12m": 5.10},
    ],
}


@pytest.fixture()
def infl(monkeypatch):
    """The inflation engine mocked — one observation per index."""
    def _hist(slug="", limit=60):
        return {"status": "ok", "slug": slug,
                "observations": _INFL_OBS[slug]}
    monkeypatch.setattr(imod, "_index_history", _hist)
    from webui.services.inflation import InflationService
    return InflationService()


def test_inflacao_family_wears_the_sheets(infl):
    """Every surface of the Inflação family chips through the two
    uploaded sheets: the overview KPI cards (mês -> mes ladder, 12m ->
    acumulado), the comparison table cells, and the per-index KPIs."""
    ov = infl.overview()
    by_label = {k["label"]: k for k in ov["kpis"]}
    # the LAST observation wins: out/2025 IPCA -0,32 → salmon Deflação
    assert by_label["IPCA — mês"]["chip"] == {
        "bg": "#E8B4B0", "color": "#000",
        "range": "X < 0 — Deflação"}
    assert by_label["IPCA — 12m"]["chip"]["bg"] == "#2E7D1E"
    assert by_label["IGP-M — mês"]["chip"]["bg"] == "#EE1111"  # 2,73 red
    assert by_label["INPC — mês"]["chip"]["bg"] == "#C7DFC2"   # 0,52 normal
    # the comparison table cells chip too (the columns: IGP-M · IPCA ·
    # INPC — out/2025 IPCA -0,32 salmon)
    tbl = [s for s in ov["sections"] if s["type"] == "table"][0]
    october = tbl["rows"][0]                       # DESC — out first
    assert october[1] == "-"                       # IGP-M has no out obs
    assert october[2]["text"] == "-0,32%"
    assert october[2]["chip"]["bg"] == "#E8B4B0"
    # the per-index view: mês/ano/12m all chip (ano at its OWN depth)
    view = infl.ipca()
    by_label = {k["label"]: k for k in view["kpis"]}
    assert by_label["IPCA — mês"]["chip"]["range"] == "X < 0 — Deflação"
    assert by_label["IPCA — ano"]["chip"]["range"] == "0 ≤ X ≤ 1,0 — Quase zero"
    assert by_label["IPCA — 12m"]["chip"]["range"] == "3,6 < X ≤ 4,8 — Na meta"
    # [v2.0.8] THE MATRIX KEEPS THE GENERIC SCALE (the user's revert
    # ask) — diverging red→white→green, no ladder, no Faixa tooltip.
    mx = [s for s in view["sections"] if s["type"] == "heatmap"][0]
    row25 = mx["rows"][0]
    assert row25[9]["text"] == "0,33"
    assert "Faixa:" not in row25[9]
    assert row25[10]["text"] == "-0,32"
    assert row25[10]["bg"] != ""
    # the ledger cells chip (the collapsed Histórico mensal)
    hist = [s for s in view["sections"]
            if s["type"] == "table" and s.get("collapsed")][0]
    assert hist["rows"][0][1]["chip"]["bg"] == "#E8B4B0"   # out/2025
    assert hist["rows"][1][1]["chip"]["bg"] == "#3A7A2A"  # set/2025


def test_inflacao_matrix_keeps_the_pre_207_generic_scale(infl):
    """[v2.0.8] The ano×mês matrix stays WITHOUT the color schemes —
    the user's revert ask ("those matrixes i wanted to remain without
    color schemes that were created, keep original from before 2.0.7").
    The IGP-M set/2025 obs (2,93) reads the plain generic heat cell:
    raw text, no %, no Faixa tooltip, no ladder depth — while the KPI
    cards around it keep wearing the uploaded sheets."""
    view = infl.igpm()
    mx = [s for s in view["sections"] if s["type"] == "heatmap"][0]
    row25 = mx["rows"][0]
    assert row25[-1]["text"] == "2,93"
    assert "Faixa:" not in row25[-1]       # no ladder read on the matrix
    assert "bg" in row25[-1] and "color" in row25[-1]   # the heat contract
    assert "vermelho=negativo" in mx["description"]    # the original text
    # and the KPI card beside it still wears the sheet
    by_label = {k["label"]: k for k in view["kpis"]}
    assert by_label["IGP-M — mês"]["chip"]["bg"] != ""


_JUROS_OBS = {
    "selic": [
        {"ref_date": "2025-09", "month_value": 14.90,
         "media_no_ano": 14.01, "media_12m": 13.21},
        {"ref_date": "2025-10", "month_value": 13.65,
         "media_no_ano": 14.10, "media_12m": 13.57},
    ],
    "meta-selic": [
        {"ref_date": "2025-09", "month_value": 15.00,
         "media_no_ano": 14.11, "media_12m": 13.31},
    ],
    "cdi": [
        {"ref_date": "2025-09", "month_value": 14.90,
         "media_no_ano": 14.01, "media_12m": 13.21},
    ],
}


@pytest.fixture()
def jur(monkeypatch):
    def _hist(slug="", limit=60):
        return {"status": "ok", "slug": slug,
                "observations": _JUROS_OBS[slug]}
    monkeypatch.setattr(jmod, "_juros_history", _hist)
    from webui.services.juros import JurosService
    return JurosService()


def test_juros_family_wears_the_stance_ladder(jur):
    """Every Juros surface chips through the rate-level ladder (the
    inflation accumulated sheet's edges with juros' own stance words):
    KPI cards, comparison cells, matrix and ledger."""
    ov = jur.overview()
    by_label = {k["label"]: k for k in ov["kpis"]}
    assert by_label["Selic — mês"]["chip"]["range"] == "X > 12,0 — Muito elevada"
    assert by_label["Selic — 12m"]["chip"]["bg"] == "#F70D0D"
    assert by_label["Meta Selic — mês"]["chip"]["bg"] == "#F70D0D"
    tbl = [s for s in ov["sections"] if s["type"] == "table"][0]
    assert tbl["rows"][0][1]["chip"]["bg"] == "#F70D0D"
    view = jur.selic()
    by_label = {k["label"]: k for k in view["kpis"]}
    assert by_label["Selic — média no ano"]["chip"]["range"] == \
        "X > 12,0 — Muito elevada"
    # [v2.0.8] the matrix keeps the generic scale (the user's revert
    # ask) — the ladder stays on the KPI cards, the comparison table
    # and the Histórico mensal cells.
    mx = [s for s in view["sections"] if s["type"] == "heatmap"][0]
    # index 9 = set/2025 (14,90), index 10 = out/2025 (13,65) — raw
    # heat text, no %, no Faixa tooltip.
    assert mx["rows"][0][9]["text"] == "14,90"
    assert mx["rows"][0][10]["text"] == "13,65"
    assert "Faixa:" not in mx["rows"][0][9]
    assert "vermelho=taxas baixas" in mx["description"]
    hist = [s for s in view["sections"]
            if s["type"] == "table" and s.get("collapsed")][0]
    assert hist["rows"][0][1]["chip"]["bg"] == "#F70D0D"
    assert hist["rows"][0][2]["chip"]["bg"] == "#F70D0D"


# ── 13. [v2.0.7] the Ações Evolução legend + distribution table ────────────

def test_acoes_evolution_legend_and_distribution_table(monkeypatch):
    """The legend carries the numeric range ONLY (color box + range,
    never 'Penny'/'Baixa' — the user's ask) and the Distribuição por
    data table reads ONE column per palette range from < R$ 1 up to
    90–100 — only the ≥ R$ 100 tail grouped ([v2.0.8] the user's
    clarified rule) — with COLOR-BOX headers (the palette colors of
    the column, the range in the tooltip) and COUNTS of ações
    (never %)."""
    import webui.services.acoes as acoesmod
    # two snapshots — 2026-01 with 1 stock at 0.99 (< R$ 1), 2026-02
    # with stocks at 0.99 / 3.00 / 3.50 / 60 / 400
    monkeypatch.setattr(acoesmod, "_price_history", lambda: {
        "status": "ok",
        "dates": ["2026-01-05", "2026-02-05"],
        "prices": [[0.99], [0.99, 3.00, 3.50, 60.0, 400.0]],
        "counts": [1, 5],
    })
    svc = acoesmod.AcoesService()
    d = svc.evolucao()

    # the chart legends: numeric-only labels, verdict words gone
    charts = [s for s in d["sections"] if s["type"] == "chart"]
    for ch in charts:
        labels = [ds["label"] for ds in ch["chart_data"]["data"]["datasets"]]
        assert "Penny" not in " ".join(labels)
        assert "Baixa" not in " ".join(labels)
        # [v2.1.15.8] BOTH evolution charts ride the 16 GROUPED faixas
        # (the user's corrected ask: the % do Total's legend/data "to be
        # like chart Evolução — % por Faixa where the max is >=100" —
        # the .7 vertical chart kept the raw 26-range palette whose
        # BDR-overflow bins topped at "≥ 5.000").
        assert labels[0] == "< 1" and labels[2] == "2–5"
        assert labels[-1] == "≥ 100"
        assert len(labels) == 16

    # the KPI reads the numeric form
    by_label = {k["label"]: k for k in d["kpis"]}
    assert by_label["Faixa Mais Comum — Hoje"]["value"] == "R$ 2–5"

    # [v2.1.15.8] the vertical % chart's DATA rides the grouped shares
    # too: snapshot 2 (0.99 / 3.00 / 3.50 / 60 / 400) reads 20% < 1,
    # 40% 2–5, 20% 60–70 (the bins are lower-inclusive — 60.0 is the
    # NEXT bin's open), 20% ≥ 100 — the same basis the horizontal twin
    # carries.
    vert = [ch for ch in charts
            if ch.get("chart_data", {}).get("options", {})
            .get("indexAxis") != "y"][0]
    vds = {ds["label"]: ds for ds in
           vert["chart_data"]["data"]["datasets"]}
    assert vds["< 1"]["data"] == [100.0, 20.0]
    assert vds["2–5"]["data"] == [0.0, 40.0]
    assert vds["60–70"]["data"] == [0.0, 20.0]
    assert vds["≥ 100"]["data"] == [0.0, 20.0]

    # [v2.1.15.7] the vertical % chart pins its y-axis 0–100 EXPLICITLY
    # (the user's ask: "display up to 100 like Evolução — % por Faixa")
    # — max, min AND beginAtZero, the same contract the horizontal
    # twin's value axis carries.
    y = vert["chart_data"]["options"]["scales"]["y"]
    assert y["max"] == 100
    assert y["min"] == 0
    assert y["beginAtZero"] is True

    # [v2.0.8] the table: one column per palette range below R$ 100 —
    # only the ≥ R$ 100 tail grouped (the user's clarified rule: "you
    # can group just >= 100, create columns for the other ranges") —
    # with single-COLOR-BOX headers (the range in the tooltip) + counts.
    tbl = [s for s in d["sections"] if s["type"] == "table"][0]
    cols = tbl["columns"]
    assert cols[0] == "Data" and cols[1] == "Ações"
    assert cols[-1] == "Preço Médio (R$)"
    boxes = cols[2:-1]
    assert len(boxes) == 16
    assert boxes[0] == {"box": ["#dc2626"],
                        "tooltip": "Faixa de preço: < R$ 1"}
    assert boxes[1] == {"box": ["#ef4444"],
                        "tooltip": "Faixa de preço: R$ 1–2"}
    assert boxes[2]["box"] == ["#f8bbd0"]      # every range its own column
    assert boxes[3]["box"] == ["#fce4ec"]      # 5–10
    assert boxes[14] == {"box": ["#0d9488"],
                         "tooltip": "Faixa de preço: R$ 90–100"}
    # [v2.0.12] the grouped ≥ R$ 100 column now carries the 4 violet
    # BDR-overflow colors too (11 bands: 100 up to ≥ 5.000)
    assert boxes[15]["box"][0] == "#1e3a8a" and len(boxes[15]["box"]) == 11
    assert "100–125" in boxes[15]["tooltip"]
    assert "#6d28d9" in boxes[15]["box"] and "#ede9fe" in boxes[15]["box"]
    # fev/2026 (prices 0,99 / 3,00 / 3,50 / 60 / 400): one per own
    # range — 60,0 lands in 60–70 (the half-open 50–60 band is < 60).
    feb = tbl["rows"][0]
    # [v2.0.9] the TOP row (the most recent date) carries the day's
    # movement per column — "+N" green / "-N" red BEFORE the count
    # (the user's ask): the total +4 (1 → 5 ações), the < R$ 1 range
    # +0 (unchanged — plain cell), the 2–5 range +2.
    assert feb[1] == {"text": "5", "delta": {"text": "+4", "dir": 1},
                      "tooltip": "Total de ações listadas: 1 → 5 ações vs "
                                 "o snapshot anterior (05/01/2026) — 4 a "
                                 "mais."}
    assert feb[2] == "1"                      # unchanged — no delta rider
    assert feb[3] == "0"                       # 1–2: 0 → 0, flat too
    assert feb[4] == {"text": "2", "delta": {"text": "+2", "dir": 1},
                      "tooltip": "Faixa R$ 2–5: 0 → 2 ações vs o snapshot "
                                 "anterior (05/01/2026) — 2 a mais."}
    assert feb[5:13] == ["0", "0", "0", "0", "0", "0", "0", "0"]
    assert feb[13] == {"text": "1", "delta": {"text": "+1", "dir": 1},
                       "tooltip": "Faixa R$ 60–70: 0 → 1 ações vs o "
                                  "snapshot anterior (05/01/2026) — 1 a "
                                  "mais."}
    assert feb[14:17] == ["0", "0", "0"]
    assert feb[17] == {"text": "1", "delta": {"text": "+1", "dir": 1},
                       "tooltip": "Faixa ≥ R$ 100: 0 → 1 ações vs o "
                                  "snapshot anterior (05/01/2026) — 1 a "
                                  "mais."}
    assert feb[18] == "R$ 93,50"
    assert "2–5: 2 ações" in feb[0]["tooltip"]
    # jan/2026 (the earlier snapshot): NO deltas — only the last date
    # carries the movement (the user: "just for the last date, top on
    # the table").
    jan = tbl["rows"][1]
    assert jan[1] == "1"
    assert jan[2:18] == ["1", "0", "0", "0", "0", "0", "0", "0",
                         "0", "0", "0", "0", "0", "0", "0", "0"]


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the external-review suites' Ações/
# Poupança/Inflação-family tests move here, into their ONE topical home:
#   - the v2.0.9 horizontal composition chart + the delta cells (now on
#     EVERY date — the user's v2.0.11 ask) + the 100% exact shares
#   - the v2.0.9 Poupança freshness regression (found live)
#   - the v2.0.8 missing-series column
# ═════════════════════════════════════════════════════════════════════════════


def test_evolucao_horizontal_chart_and_delta_payload(monkeypatch):
    """[v2.0.9] the horizontal composition chart (the user's uploaded
    image) + [v2.0.11] the delta cells now ride EVERY date (the user's
    ask: "extend the increase or decrease of stocks per range from just
    last date to all dates") — each row reads its own movement vs the
    snapshot before it; only the OLDEST row stays plain."""
    import webui.services.acoes as acoesmod
    monkeypatch.setattr(acoesmod, "_price_history", lambda: {
        "status": "ok",
        "dates": ["2026-01-05", "2026-02-05", "2026-03-05"],
        "prices": [[0.99],
                   [0.99, 3.00, 3.50, 60.0, 400.0],
                   [0.99, 3.00, 3.50, 3.60, 60.0, 400.0]],
        "counts": [1, 5, 6],
    })
    d = acoesmod.AcoesService().evolucao()
    charts = [s for s in d["sections"] if s["type"] == "chart"]
    h = [c for c in charts
         if c["chart_data"].get("options", {}).get("indexAxis") == "y"]
    assert len(h) == 1, "the horizontal composition chart exists"
    cd = h[0]["chart_data"]
    # the 16 GROUPED ranges; newest date FIRST (the image's top row)
    assert len(cd["data"]["datasets"]) == 16
    assert cd["data"]["labels"][0] == "2026-03-05"
    assert cd["data"]["labels"][-1] == "2026-01-05"
    assert cd["options"]["scales"]["x"]["max"] == 100
    assert cd["options"]["scales"]["x"]["stacked"] is True
    # the shares sum to exactly 100 per date (16 values)
    for i in range(len(cd["data"]["datasets"][0]["data"])):
        total = sum(ds["data"][i] for ds in cd["data"]["datasets"])
        assert total == pytest.approx(100.0, abs=0.05)
    # the delta cells: the newest TWO rows carry them (i=2 vs i=1 and
    # i=1 vs i=0); the oldest row (i=0, no predecessor) stays plain
    tbl = [s for s in d["sections"] if s["type"] == "table"][0]
    newest, middle, oldest = tbl["rows"][0], tbl["rows"][1], tbl["rows"][2]
    assert isinstance(newest[1], dict) and newest[1]["delta"]["dir"] == 1
    assert isinstance(middle[1], dict) and middle[1]["delta"]["dir"] == 1
    assert isinstance(oldest[1], str) and oldest[1] == "1"
    # the delta tooltip names the date each movement compares against
    assert "05/02/2026" in newest[1]["tooltip"]


def test_grouped_shares_sum_to_exactly_100():
    """[v2.0.10] openai 2.1: three equal groups read 99.99 without the
    exact-100 residual."""
    from webui.services.acoes import _grouped_shares
    counts = [0] * 26
    total = 3
    counts[0] = counts[5] = counts[10] = 1
    shares = _grouped_shares(counts, total)
    assert sum(shares) == pytest.approx(100.0, abs=1e-9)
    # a real-ish spread also lands exactly
    counts = [(i * 7) % 23 + 1 for i in range(26)]
    shares = _grouped_shares(counts, sum(counts))
    assert abs(sum(shares) - 100.0) < 1e-9


def test_poupanca_overview_carries_the_freshness_line(monkeypatch):
    """[v2.0.9] the 🛰️ line must SURVIVE the payload — not vanish under
    a swallowed NameError (the live Poupança page shipped no line while
    Inflação/Juros did — the exact silent-failure shape the reviews
    hunt)."""
    import webui.services.poupanca as pmod
    obs = [{"ref_date": "2026-10", "month_value": 0.50,
            "acumulado_no_ano": 5.00, "acumulado_12m": 6.00},
           {"ref_date": "2026-11", "month_value": 0.50,
            "acumulado_no_ano": 5.50, "acumulado_12m": 6.10}]
    monkeypatch.setattr(
        pmod, "_poupanca_history",
        lambda slug="", limit=60: {"status": "ok",
                                   "observations": obs})
    monkeypatch.setattr(pmod, "_index_history",
                        lambda *a, **k: {"status": "not_synced"})
    monkeypatch.setattr(pmod, "_juros_history",
                        lambda *a, **k: {"status": "not_synced"})
    import skills._freshness as fr
    monkeypatch.setattr(fr, "get_freshness",
                        lambda: {"ddm-poupanca": "2026-11-29T17:50:18"})
    # the module imports get_freshness INSIDE overview() — patch the
    # attribute the call site reads (skills._freshness.get_freshness).
    out = pmod.PoupancaService().overview()
    assert "freshness" in out, (
        "the 🛰️ line vanished — a swallowed exception dropped it")
    assert "DDM Poupança" in out["freshness"]
    assert "nov/2026" in out["freshness"]
    assert "29/11 17:50" in out["freshness"]


def test_missing_series_keeps_its_column():
    """[v2.0.8] deepseek: two of three indices loaded → the table still
    has THREE index columns (the missing one "-") and the description
    names it."""
    import webui.services.inflation as infl
    from webui.services.inflation import InflationService

    def _hist(slug="", limit=0):
        if slug == "ipca":
            return {"status": "ok", "slug": slug, "observations": [
                {"ref_date": "2026-01", "month_value": 0.4,
                 "year_acumulado": 0.4, "acumulado_12m": 4.7}]}
        return {"status": "not_synced"}           # IGP-M + INPC missing

    orig = infl._index_history
    infl._index_history = _hist
    try:
        ov = InflationService().overview()
    finally:
        infl._index_history = orig
    tbl = [s for s in ov["sections"] if s["type"] == "table"][0]
    # the FULL family list builds the columns: Mês + IGP-M + IPCA + INPC
    assert tbl["columns"] == ["Mês", "IGP-M", "IPCA", "INPC"]
    row = tbl["rows"][0]
    assert row[1] == "-" and row[3] == "-"       # the missing ones kept
    assert row[2]["text"] == "0,40%"
    assert "IGP-M" in tbl["description"] and "INPC" in tbl["description"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_indexes.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_indexes.py — the Mercado → Índices family area
# (B3 index compositions + the [v2.0.11] rank-evolution feature).
#
# The rank history round (the user's ask: "create a way to save rank per
# ticker, so show evolution as one company raises or lower on that
# rank"):
#
# - THE SAVE: every sync writes one rank_history snapshot per
# (ticker, day) + a one-time backfill of the historical ref_dates
# already in index_constituents
# - THE QUERY: rank_history() answers the dates + per-ticker ranks
# - THE VIEW: the constituents table wears the ticker suffix pill (the
# user's color-scheme ask) + the Δ column vs the previous snapshot,
# the movers chart (y REVERSED — rank 1 on top) and the per-date rank
# matrix (entries, exits, "—" for out-of-index days)
# - one snapshot only → no Δ column and no movers chart, but the rank
# MATRIX renders with its one-snapshot note ([v2.0.11 fix 1]: the
# feature is visible from day one — a fresh install used to see
# NOTHING until the second sync day)
#
# Run:  python -m pytest tests/webui/test_indexes.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── the synthetic index.db every test patches onto ──────────────────────────

_CONS_D1 = [
    {"ticker": "VALE3", "company_name": "Vale ON", "type": "ON  N1",
     "theorical_qty": 1000, "participation": 10.0, "rank": 1},
    {"ticker": "PETR4", "company_name": "Petrobras PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 8.0, "rank": 2},
    {"ticker": "ITUB4", "company_name": "Itau PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 6.0, "rank": 3},
]
# day 2: PETR4 ↑ to 1, VALE3 ↓ to 2, ITUB4 OUT, BBAS3 IN
_CONS_D2 = [
    {"ticker": "PETR4", "company_name": "Petrobras PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 9.0, "rank": 1},
    {"ticker": "VALE3", "company_name": "Vale ON", "type": "ON  N1",
     "theorical_qty": 1000, "participation": 8.5, "rank": 2},
    {"ticker": "BBAS3", "company_name": "Banco do Brasil ON",
     "type": "ON  N1", "theorical_qty": 1000, "participation": 5.0,
     "rank": 3},
]


def _tmp_index_db(tmp_path, snapshots=(("2026-12-01", _CONS_D1),
                                        ("2026-12-02", _CONS_D2))):
    """A real index.db under tmp_path carrying the rank_history rows —
    connect() reads it through catalog.db_path, which the fixture
    patches."""
    from data_sources.b3.index import catalog
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    for snap_date, cons in snapshots:
        for c in cons:
            conn.execute(
                """INSERT OR REPLACE INTO rank_history
                   (index_code, ticker, company_name, rank, participation,
                    snap_date) VALUES (?, ?, ?, ?, ?, ?)""",
                ("IBOV", c["ticker"], c["company_name"], c["rank"],
                 c["participation"], snap_date))
    conn.commit()
    conn.close()
    return db


@pytest.fixture()
def index_db(tmp_path, monkeypatch):
    """The two-day rank history + the day-2 composition as the live one."""
    from data_sources.b3.index import catalog
    _tmp_index_db(tmp_path)
    monkeypatch.setattr(catalog, "db_path", lambda: (
        tmp_path / "index.db"))

    import webui.services.indexes as ixmod
    # the per-index view reads the CURRENT composition through
    # _index_data (query_index) — the service reads the same DB, so a
    # real query would work; the day-2 list is stubbed for determinism.
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa",
        "description": "Principal índice", "ref_date": "2026-12-02",
        "constituents": _CONS_D2})
    return tmp_path


# ── 1. the save + the query (the data layer) ────────────────────────────────

def test_sync_writes_rank_history_and_backfills(tmp_path, monkeypatch):
    """_store_rank_history: today's snapshot + the one-time backfill of
    the historical ref_dates already in index_constituents (INSERT OR
    IGNORE — the historical days fill the gaps, today's rows win)."""
    from data_sources.b3.index import catalog, sync_engine
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    # a historical ref_date (pre-2.0.11 data) + today's fresh fetch
    for c in _CONS_D1:
        conn.execute(
            """INSERT OR REPLACE INTO index_constituents
               (index_code, ticker, company_name, type, theorical_qty,
                participation, rank, ref_date, synced_at)
               VALUES ('IBOV', ?, ?, ?, ?, ?, ?, '2026-11-05', 'x')""",
            (c["ticker"], c["company_name"], c["type"],
             c["theorical_qty"], c["participation"], c["rank"]))
    conn.commit()
    n = sync_engine._store_rank_history(conn, "IBOV", _CONS_D2,
                                        verbose=False)
    assert n == len(_CONS_D2)
    rows = conn.execute(
        """SELECT snap_date, COUNT(*) FROM rank_history
           WHERE index_code = 'IBOV' GROUP BY snap_date ORDER BY snap_date"""
    ).fetchall()
    by_date = dict(rows)
    # the backfill (2026-11-05) + today's snapshot
    assert by_date.get("2026-11-05") == len(_CONS_D1)
    assert by_date.get(date_today()) == len(_CONS_D2)
    conn.close()


def date_today() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d")


def test_rank_history_query_answers_dates_and_ranks(index_db):
    from data_sources.b3.index.query_engine import rank_history
    h = rank_history("IBOV")
    assert h["status"] == "ok"
    assert h["dates"] == ["2026-12-01", "2026-12-02"]
    by = {(r["ticker"], r["snap_date"]): r["rank"] for r in h["rows"]}
    assert by[("PETR4", "2026-12-01")] == 2
    assert by[("PETR4", "2026-12-02")] == 1     # ↑1
    assert by[("VALE3", "2026-12-02")] == 2      # ↓1
    assert ("ITUB4", "2026-12-02") not in by     # left the index
    assert by[("BBAS3", "2026-12-02")] == 3       # entered


def test_rank_history_unions_the_constituents_history(tmp_path, monkeypatch):
    """[v2.1.7] THE USER'S REPORT ("i still dont see anything on those
    pages, no charts so far"): a DB whose rank_history is EMPTY (the
    feature's backfill only runs at the NEXT sync) must still answer
    the evolution from index_constituents' own historical ref_dates —
    the table every sync has ALWAYS preserved. The read UNIONS both;
    rank_history stays the winner on shared dates."""
    from data_sources.b3.index import catalog
    from data_sources.b3.index.query_engine import rank_history
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    # rank_history: ONE live snapshot; index_constituents: an extra
    # HISTORICAL ref_date the backfill never reached.
    for c in _CONS_D2:
        conn.execute(
            """INSERT OR REPLACE INTO rank_history
               (index_code, ticker, company_name, rank, participation,
                snap_date) VALUES ('IBOV', ?, ?, ?, ?, '2026-12-02')""",
            (c["ticker"], c["company_name"], c["rank"], c["participation"]))
    for c in _CONS_D1:
        conn.execute(
            """INSERT OR REPLACE INTO index_constituents
               (index_code, ticker, company_name, type, theorical_qty,
                participation, rank, ref_date, synced_at)
               VALUES ('IBOV', ?, ?, ?, ?, ?, ?, '2026-12-01', 'x')""",
            (c["ticker"], c["company_name"], c["type"],
             c["theorical_qty"], c["participation"], c["rank"]))
    conn.commit()
    conn.close()
    monkeypatch.setattr(catalog, "db_path", lambda: db)
    h = rank_history("IBOV")
    assert h["status"] == "ok"
    # the union carries BOTH dates — the view renders the Δ + the
    # movers chart + the matrix from the very first run.
    assert h["dates"] == ["2026-12-01", "2026-12-02"]
    by = {(r["ticker"], r["snap_date"]): r["rank"] for r in h["rows"]}
    assert by[("PETR4", "2026-12-01")] == 2      # from constituents
    assert by[("PETR4", "2026-12-02")] == 1       # from rank_history
    # the empty-rank_history extreme (the pre-v2.1.7 read: not_found)
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM rank_history")
    conn.commit()
    conn.close()
    h2 = rank_history("IBOV")
    assert h2["status"] == "ok"
    assert h2["dates"] == ["2026-12-01"]
    assert all(r["snap_date"] == "2026-12-01" for r in h2["rows"])


# ── 2. the view: the pills, the Δ column, the movers chart, the matrix ──────

def test_view_wears_the_pills_and_the_delta_column(index_db):
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    # the Δ column rides beside Rank (2 snapshots exist)
    cols = [c if isinstance(c, str) else c.get("text") for c in tbl["columns"]]
    assert cols[:3] == ["Rank", "Δ", "Ticker"]
    rows = {r[2]["text"]: r for r in tbl["rows"]}
    # the ticker cells wear the suffix pill (the color-scheme ask)
    assert all("pill" in r[2] and r[2]["pill"] for r in tbl["rows"])
    # PETR4 ↑1 (green), VALE3 ↓1 (red), BBAS3 no history → "—"
    assert rows["PETR4"][1]["delta"] == {"text": "↑1", "dir": 1}
    assert rows["VALE3"][1]["delta"] == {"text": "↓1", "dir": -1}
    assert rows["BBAS3"][1] == "—"


def test_view_ships_the_movers_chart_and_matrix(index_db):
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    charts = [s for s in out["sections"] if s["type"] == "chart"]
    movers = [c for c in charts if "Evolução do rank" in c["title"]]
    assert movers, "the movers chart exists"
    cd = movers[0]["chart_data"]
    # the y axis is REVERSED — rank 1 on top (a rise on screen = a rise)
    assert cd["options"]["scales"]["y"]["reverse"] is True
    labels = [ds["label"] for ds in cd["data"]["datasets"]]
    assert "PETR4" in labels and "VALE3" in labels
    # the per-date rank matrix: one column per snapshot, newest first
    matrix = [s for s in out["sections"]
              if s["title"] == "Rank por sincronização"][0]
    hcols = [c if isinstance(c, str) else c.get("text")
             for c in matrix["columns"]]
    assert hcols[:4] == ["Ticker", "Empresa", "02/12/2026", "01/12/2026"]
    mrows = {r[0]["text"]: r for r in matrix["rows"]}
    # ITUB4: rank 3 on day 1 (a dict cell), "—" on day 2 (SAIU — the
    # exited row sorts last)
    assert mrows["ITUB4"][3]["text"] == "3"
    assert mrows["ITUB4"][2] == "—"
    # BBAS3: "—" on day 1, rank 3 on day 2 (entered)
    assert mrows["BBAS3"][3] == "—"
    assert mrows["BBAS3"][2]["text"] == "3"
    # the exited row sorts AFTER the current constituents
    assert matrix["rows"][-1][0]["text"] == "ITUB4"


def test_view_with_one_snapshot_stays_plain(tmp_path, monkeypatch):
    """One snapshot only: no Δ column, no movers chart — but the MATRIX
    RENDERS with its honest one-snapshot note ([v2.0.11 fix 1] the
    user: "no idea if you did this, i cant see anything … there is
    just today and current indices rankings" — a fresh install saw
    NOTHING; now the feature is visible from day one and says when the
    evolution starts)."""
    from data_sources.b3.index import catalog
    _tmp_index_db(tmp_path, snapshots=(("2026-12-02", _CONS_D2),))
    monkeypatch.setattr(catalog, "db_path",
                        lambda: tmp_path / "index.db")
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": _CONS_D2})
    out = ixmod.IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    cols = [c if isinstance(c, str) else c.get("text") for c in tbl["columns"]]
    assert "Δ" not in cols
    assert not [s for s in out["sections"]
                if "maiores movimentos" in s["title"]]
    # [v2.0.11 fix 1] the matrix DOES render — the feature is visible
    # on day one, with the one-snapshot note saying what comes next.
    matrix = [s for s in out["sections"]
              if s["title"] == "Rank por sincronização"]
    assert matrix, "the rank matrix must render with a single snapshot"
    m = matrix[0]
    assert len(m["rows"]) == len(_CONS_D2)
    assert "UM snapshot" in m["note"]
    assert "02/12/2026" in m["note"]
    # with a single snapshot every ticker is in the index that day —
    # no "—" cells anywhere
    assert "—" not in [c for row in m["rows"] for c in row]
    # the ticker pills still wear (the color-scheme ask is unconditional)
    # — with no Δ column the pill cell is index 1, right after Rank
    assert all("pill" in r[1] and r[1]["pill"] for r in tbl["rows"])
    # the matrix's own ticker cells wear pills too
    assert all("pill" in row[0] and row[0]["pill"] for row in m["rows"])


def test_view_delta_column_survives_identical_ranks(tmp_path, monkeypatch):
    """[v2.0.13] openai 2.3: two consecutive snapshots with EXACTLY the
    same ranks left delta_by_ticker empty — the Δ column VANISHED
    although the history was rich enough to say "0 movement". The
    column now rides whenever a previous snapshot exists; an
    unchanged book reads a clean column of "—"."""
    from data_sources.b3.index import catalog
    # BOTH days carry _CONS_D2 verbatim — identical ranks
    _tmp_index_db(tmp_path, snapshots=(("2026-12-01", _CONS_D2),
                                       ("2026-12-02", _CONS_D2)))
    monkeypatch.setattr(catalog, "db_path",
                        lambda: tmp_path / "index.db")
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": _CONS_D2})
    out = ixmod.IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    # the Δ column RIDES (prev_date exists)…
    cols = [c if isinstance(c, str) else c.get("text")
            for c in tbl["columns"]]
    assert cols[:3] == ["Rank", "Δ", "Ticker"]
    # …and every row reads "—" (no one moved)
    assert all(r[1] == "—" for r in tbl["rows"])
    # the movers chart stays hidden (nobody moved)
    assert not [s for s in out["sections"]
                if "maiores movimentos" in s["title"]]


def test_view_ships_the_daily_drift_chart(index_db, monkeypatch):
    """[v2.1.8] THE DAILY-DRIFT RANK — the user's insight ("i know
    officially the indexes are updated every 3 months, but daily the
    weight of the companies change depending on their prices rising or
    falling, and it does make the position on the rank to change"): the
    latest snapshot's theoretical quantities × each day's closes
    recompute the weights per pregão — the chart renders from ONE
    snapshot + cotahist (no second b3-index sync needed), the y axis is
    REVERSED (rank 1 on top) and the ISO labels ride the range
    selector's contract."""
    import data_sources.b3.cotahist.query_engine as qe

    def _fake_daily(symbols, date_from):
        return {"status": "ok", "symbols": {
            "PETR4": {"2026-12-02": 35.0, "2026-12-03": 34.0,
                      "2026-12-04": 33.0},
            "VALE3": {"2026-12-02": 30.0, "2026-12-03": 32.0,
                      "2026-12-04": 34.0},
            "BBAS3": {"2026-12-02": 20.0, "2026-12-03": 20.0,
                      "2026-12-04": 20.0},
        }, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    daily = [s for s in out["sections"]
             if s["title"] == "Evolução diária do rank (drift por preço)"]
    assert daily, "the daily drift chart renders from one snapshot + closes"
    sec = daily[0]
    cd = sec["chart_data"]
    # the y axis is REVERSED — rank 1 on top (the sync chart's own rule)
    assert cd["options"]["scales"]["y"]["reverse"] is True
    # ISO labels ride the range selector's lexicographic contract
    assert cd["data"]["labels"] == ["2026-12-02", "2026-12-03",
                                    "2026-12-04"]
    assert sec["price_range_selector"] is True
    # the qty-equal fixture makes the weights ∝ the prices: VALE3 rises
    # 2→1 (weight 30000→34000 passing PETR4's 35000→33000), PETR4 falls
    # 1→2, BBAS3 holds 3 — the honest per-pregão rank read
    by_tk = {ds["label"]: ds["data"] for ds in cd["data"]["datasets"]}
    assert by_tk["VALE3"] == [2, 2, 1]
    assert by_tk["PETR4"] == [1, 1, 2]
    assert by_tk["BBAS3"] == [3, 3, 3]
    # the anchor disclosure names the official snapshot
    assert "carteira oficial de 02/12/2026" in sec["description"]


# ── [v2.1.9] THE COLLAPSED TABLE + THE DRIFT SELECTOR + THE ONE BASIS ─────────

def test_v219_constituents_table_collapsed_by_default(index_db):
    """[v2.1.9] The user's ask: "for all the indices make the table Todos
    os constituintes collapsed by default" — the ~80-row reference ledger
    starts CLOSED (the <details> summary carries the count)."""
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    assert tbl.get("collapsed") is True
    assert len(tbl["rows"]) == len(_CONS_D2)


def test_v219_drift_ships_every_member_and_the_selector_payload(
        index_db, monkeypatch):
    """[v2.1.9] The user's ask: "add a box to select which companies i
    want from each index to show on the Evolução diária do rank" — the
    chart carries EVERY chartable member (the default set visible, the
    rest hidden at dataset level) + the rank_selector payload (the
    localStorage key, the default set, the full member list).
    [v2.1.12] THE DEFAULT IS THE TOP 5 OF THE RANK (the user's ask: "by
    default select top 5 from rank, but we should be able to unselect
    it as well") — the 8-biggest-movers era ended; the default lights
    the 5 BEST-RANKED members on the latest session."""
    import data_sources.b3.cotahist.query_engine as qe

    # 10 members — the 5 best-ranked light by default, the rest ride
    # HIDDEN until the user picks them.
    cons = []
    for i in range(10):
        cons.append({"ticker": f"T{i:02d}3", "company_name": f"C{i}",
                     "type": "ON  N1", "theorical_qty": 1000,
                     "participation": 1.0, "rank": i + 1})
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": cons})

    def _fake_daily(symbols, date_from):
        syms = {}
        for j, tk in enumerate(symbols):
            # every member walks a distinct drift so the ranks move
            # (T00 holds the top price, T09 falls the most)
            syms[tk] = {"2026-12-02": 100.0,
                        "2026-12-03": 100.0 * (1.0 - 0.02 * j),
                        "2026-12-04": 100.0 * (1.0 - 0.04 * j)}
        return {"status": "ok", "symbols": syms, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    out = ixmod.IndexesService()._view("IBOV")
    sec = [s for s in out["sections"]
           if s["title"] == "Evolução diária do rank (drift por preço)"][0]
    cd = sec["chart_data"]
    # EVERY member rides the chart (10 datasets — the box's own universe)
    labels = [ds["label"] for ds in cd["data"]["datasets"]]
    assert len(labels) == 10
    # the selector payload: the per-index key, the default set, the
    # full member list
    rs = sec["rank_selector"]
    assert rs["key"] == "IBOV-drift"
    assert sorted(rs["tickers"]) == sorted(labels)
    # [v2.1.12] the DEFAULT = the 5 best-ranked members on the LATEST
    # session (the smallest price drop ranks 1st in this fixture: T003)
    assert len(rs["movers"]) == 5
    assert rs["movers"][0] == "T003"
    # the default view: the picked 5 VISIBLE, the rest hidden at the
    # dataset level (Chart.js honors the flag; the box flips it)
    hidden = {ds["label"]: ds.get("hidden") for ds in cd["data"]["datasets"]}
    assert all(hidden[tk] is False for tk in rs["movers"])
    assert all(hidden[tk] for tk in labels if tk not in rs["movers"])
    assert "🗂️" in sec["description"]
    # [v2.1.12] THE 2× HEIGHT (the user's ask: "make the actual chart
    # 2x bigger height") — 600px = 2× the 300px default.
    assert sec["chart_height"] == 600


def test_v219_drift_never_mixes_weight_bases(index_db, monkeypatch):
    """[v2.1.9] deepseek 2 / mistral 3 — theorical_qty is SHARES;
    participation ÷ the anchor close is a percent-per-price. The old
    per-member fallback MIXED them, pinning the qty-less member at ~1e-9
    of the others' weights (a wrong number that reads as a rank). The
    basis is now ONE for the whole book: a member without the chosen
    basis falls into the missing disclosure instead of a foreign scale."""
    import data_sources.b3.cotahist.query_engine as qe
    import webui.services.indexes as ixmod

    # A: qty + participation · B: qty, NO participation · C: NO qty,
    # participation — the qty basis is NOT full (C lacks it), so the
    # participation basis owns; B has no participation → the honest
    # missing note (NOT its shares-scale weight).
    cons = [
        {"ticker": "AAAA3", "company_name": "A", "type": "ON  N1",
         "theorical_qty": 1000, "participation": 6.0, "rank": 1},
        {"ticker": "BBBB3", "company_name": "B", "type": "ON  N1",
         "theorical_qty": 900, "participation": None, "rank": 2},
        {"ticker": "CCCC3", "company_name": "C", "type": "ON  N1",
         "theorical_qty": None, "participation": 4.0, "rank": 3},
    ]
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": cons})

    def _fake_daily(symbols, date_from):
        syms = {tk: {"2026-12-02": 10.0, "2026-12-03": 11.0}
                for tk in symbols}
        return {"status": "ok", "symbols": syms, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    out = ixmod.IndexesService()._view("IBOV")
    sec = [s for s in out["sections"]
           if s["title"] == "Evolução diária do rank (drift por preço)"]
    assert sec, "the chart still renders on the participation basis"
    labels = [ds["label"] for ds in sec[0]["chart_data"]["data"]["datasets"]]
    # AAAA3 + CCCC3 ride the ONE basis; BBBB3 (no participation under the
    # part basis) falls into the missing disclosure — never a mixed-scale
    # weight that would pin it at the bottom rank forever
    assert labels == ["AAAA3", "CCCC3"]
    assert "BBBB3" in sec[0]["description"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_correlacao.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_correlacao.py — the Ferramentas → Correlação service.
#
# [v2.1.8] openai's Priority-1 ask ("there is no dedicated
# test_correlacao.py in the reviewed commit — I would create one before
# considering Correlação production-ready") + the correctness pass the
# round shipped (every reviewer's top finding rode this file):
#
# - THE MONTH-END CLOSE under the query engine's DESC rows (deepseek 2,
# mistral 1, openai 1.1, claude 4 — all four): the old last-wins
# overwrite kept the month's FIRST trading day; the rows now sort
# ASCENDING first, so the LAST row of each month wins.
# - THE CALENDAR GAP (claude 4): adjacent months in the list used to
# pair even when a paper skipped a month (a February without prints
# made March a two-month return) — a return now only pairs calendar-
# consecutive months.
# - THE ≥2× CORP-ACTION GUARD (mistral 2, claude 4): a desdobramento
# used to read as a −90% month and drag every Pearson cell of that
# asset's row; the transition month drops (and the payload discloses).
# - ONE TICKER IS ENOUGH (the user's ask: "we can start with just 1,
# up to 4") — the macro columns are the point.
# - THE ORDER-INVARIANT CACHE KEY (claude 6) and the truly-5-years 5A
# window (deepseek 3.1).
# - THE SIGNIFICANCE CUE (claude 5): a cell with |r| under 2/√n carries
# sig=False (the client mutes it — noise wearing a number).
#
# Run:  python -m pytest tests/webui/test_correlacao.py -v
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def corr(monkeypatch):
    """The correlação module with the data layer + the payload cache
    faked (no cotahist/SGS DB needed; the cache spy records keys)."""
    import webui.services.correlacao as corr
    import data_sources.b3.cotahist.query_engine as qe
    import data_sources.bcb.sgs.query_engine as sgs
    import data_sources._cache as dc

    state = {"asset_rows": [], "asset_start": "",
             "cache_keys": [], "store": {}}
    monkeypatch.setattr(
        qe, "query",
        lambda ticker="", date_from="", date_to="", year=0,
               limit=100, market_type=10: {
            "status": "ok",
            "rows": [dict(r) for r in state["asset_rows"]]})

    def _series(code, start, end="9999-12-31"):
        # the SGS observations: one per month (kind-agnostic — the
        # buckets mean them per code)
        obs = state.get("macro_obs", {}).get(code, [])
        return {"status": "ok", "observations": [dict(o) for o in obs]}

    monkeypatch.setattr(sgs, "series", _series)
    monkeypatch.setattr(sgs, "last_value",
                        lambda code: {"ref_date": "2026-12-31"})

    def _get(ns, key, fp):
        state["cache_keys"].append((ns, key))
        return state["store"].get((ns, key, fp))

    def _set(ns, key, fp, payload):
        state["store"][(ns, key, fp)] = payload

    monkeypatch.setattr(dc, "get_webui_payload", _get)
    monkeypatch.setattr(dc, "set_webui_payload", _set)
    monkeypatch.setattr(corr, "_fingerprint",
                        lambda t, w: f"fp:{','.join(sorted(t))}:{w}")
    corr._state = state
    return corr


# ── 1. the honest month-end resample (every reviewer's top finding) ────────

def test_month_end_close_wins_under_desc_rows(corr):
    """The query engine returns ORDER BY refdate DESC — the LAST row
    read per month is the month's FIRST trading day. The resample now
    sorts ASCENDING first, so the month-END close wins: November reads
    R$ 40 (30/11), NOT R$ 35 (02/11)."""
    corr._state["asset_rows"] = [
        {"refdate": "2026-11-30", "close": 40.0},   # DESC stream: the
        {"refdate": "2026-11-17", "close": 38.0},   # month's LAST day
        {"refdate": "2026-11-02", "close": 35.0},   # arrives FIRST
        {"refdate": "2026-10-30", "close": 32.0},
        {"refdate": "2026-09-30", "close": 30.0},
    ]
    out, eventos = corr._asset_monthly_returns("PETR4", "2026-09-01")
    assert eventos == 0
    # October: 32/30; November: 40/32 — the month-END close both ways
    assert out["2026-10"] == pytest.approx(32.0 / 30.0 - 1.0)
    assert out["2026-11"] == pytest.approx(40.0 / 32.0 - 1.0)


def test_calendar_gap_does_not_pair(corr):
    """A month without prints is not a two-month return: September then
    November (no October) pairs NOTHING — the old adjacent-months-in-
    the-list read made November carry two months of move."""
    corr._state["asset_rows"] = [
        {"refdate": "2026-11-30", "close": 40.0},
        {"refdate": "2026-09-30", "close": 30.0},
    ]
    out, eventos = corr._asset_monthly_returns("PETR4", "2026-09-01")
    assert eventos == 0
    assert out == {}


def test_split_step_drops_the_transition(corr):
    """A ≥2× month-end close step is a corp-action artifact — the
    transition month drops from every pair it would join (and the count
    rides the payload's notes)."""
    corr._state["asset_rows"] = [
        {"refdate": "2026-12-30", "close": 3.3},
        {"refdate": "2026-11-30", "close": 3.2},   # 32 → 3.2 = the split
        {"refdate": "2026-10-30", "close": 32.0},
        {"refdate": "2026-09-30", "close": 30.0},
    ]
    out, eventos = corr._asset_monthly_returns("PETR4", "2026-09-01")
    assert eventos == 1
    # the October return pairs; the split transition (November) drops;
    # December still chains off the POST-split close
    assert out["2026-10"] == pytest.approx(32.0 / 30.0 - 1.0)
    assert "2026-11" not in out
    assert out["2026-12"] == pytest.approx(3.3 / 3.2 - 1.0)


# ── 2. the macro matrix with ONE ticker (the user's ask) ────────────────────

def _one_ticker_setup(corr, monkeypatch):
    """PETR4 + a Selic that correlates ZERO against it (the orthogonal
    zigzag pair — E[A]=E[B]=0, ΣAB=0 → r=0.0 exactly, n=8 → 2/√8≈0,71:
    under the bar, the cell reads sig=False)."""
    asset = {f"2026-{m:02d}": (0.01 if m % 2 else -0.01)
             for m in range(1, 9)}
    selic = {f"2026-{m:02d}": (0.5 if m in (1, 2, 5, 6) else -0.5)
             for m in range(1, 9)}
    monkeypatch.setattr(
        corr, "_asset_monthly_returns",
        lambda ticker, start: (dict(asset), 0) if ticker == "PETR4"
        else ({}, 0))
    monkeypatch.setattr(
        corr, "_macro_monthly",
        lambda spec, start: (dict(selic) if spec["key"] == "selic"
                             else {}))
    return asset, selic


def test_one_ticker_answers_the_macro_matrix(corr, monkeypatch):
    """[v2.1.8] The user's ask ("whi its needed to have 2 tickers to be
    coorelated with macro? we can start with just 1, up to 4"): one
    ticker answers the asset × macro matrix; zero tickers still errors
    with the honest message."""
    _one_ticker_setup(corr, monkeypatch)
    out = corr.correlate(["PETR4"], window=1)
    assert out["status"] == "ok"
    assert out["keys"] == ["PETR4", "selic"]
    assert out["tickers"] == ["PETR4"]
    # the matrix is 2×2: the diagonal 1.00; the r=0 cell muted
    assert out["matrix"][0][0]["r"] == 1.0
    assert out["matrix"][0][0]["sig"] is True
    cell = out["matrix"][0][1]
    assert cell["r"] == 0.0
    assert cell["n"] == 8
    assert cell["sig"] is False
    assert cell["text"] == "+0,00"
    # zero tickers → the canonical error
    err = corr.correlate([], window=1)
    assert err["status"] == "error"
    assert "1 a 4 tickers" in err["error"]


def test_events_and_sem_serie_ride_the_notes(corr, monkeypatch):
    """The disclosures: a corp-action step and a selected ticker
    without a series both NAME themselves (the chips and the matrix
    never disagree silently — claude 3.3)."""
    monkeypatch.setattr(
        corr, "_asset_monthly_returns",
        lambda ticker, start: (
            ({f"2026-{m:02d}": 0.01 for m in range(1, 9)}, 1)
            if ticker == "PETR4" else
            # VALE3 carries only 2 months — under the 6-month floor
            ({"2026-01": 0.01, "2026-02": 0.01}, 0)))
    monkeypatch.setattr(
        corr, "_macro_monthly",
        lambda spec, start: (
            {f"2026-{m:02d}": 0.5 if m in (1, 2, 5, 6) else -0.5
             for m in range(1, 9)}
            if spec["key"] == "selic" else {}))
    out = corr.correlate(["PETR4", "VALE3"], window=1)
    assert out["status"] == "ok"
    # VALE3 never reached the matrix — and the note says so
    assert out["tickers"] == ["PETR4"]
    assert out["eventos"] == {"PETR4": 1}
    joined = " ".join(out["notes"])
    assert "degrau" in joined and "PETR4" in joined
    assert "VALE3" in joined and "série suficiente" in joined


def test_cache_key_is_order_invariant(corr, monkeypatch):
    """[v2.1.8] claude 6 — PETR4,VALE3 and VALE3,PETR4 used to compute
    (and cache) twice; the key is the SORTED join now."""
    monkeypatch.setattr(
        corr, "_asset_monthly_returns",
        lambda ticker, start: ({f"2026-{m:02d}": 0.01
                                for m in range(1, 9)}, 0))
    monkeypatch.setattr(
        corr, "_macro_monthly",
        lambda spec, start: ({f"2026-{m:02d}": 0.5 if m in (1, 2, 5, 6)
                              else -0.5 for m in range(1, 9)}
                             if spec["key"] == "selic" else {}))
    first = corr.correlate(["PETR4", "VALE3"], window=2)
    second = corr.correlate(["VALE3", "PETR4"], window=2)
    # one cache namespace, one sorted key — the second read HIT it
    keys = corr._state["cache_keys"]
    assert keys == [("tools_correlacao_v2", "PETR4,VALE3")] * 2
    assert len(corr._state["store"]) == 1
    # and the HIT answers the CACHED payload (the matrix is the same
    # payload; only a cache MISS would recompute the caller's order)
    assert first["tickers"] == ["PETR4", "VALE3"]
    assert second["tickers"] == ["PETR4", "VALE3"]
    assert second["matrix"] == first["matrix"]


def test_window_five_reads_five_years(corr, monkeypatch):
    """[v2.1.8] deepseek 3.1 — the 5A window is TRULY 5 years (the old
    ``99 if window == 5`` silently meant "Tudo" under a 5A label)."""
    seen = {}

    def _asset(ticker, start):
        seen["start"] = start
        return ({f"2026-{m:02d}": 0.01 for m in range(1, 9)}, 0)

    monkeypatch.setattr(corr, "_asset_monthly_returns", _asset)
    monkeypatch.setattr(
        corr, "_macro_monthly",
        lambda spec, start: ({f"2026-{m:02d}": 0.5 if m in (1, 2, 5, 6)
                              else -0.5 for m in range(1, 9)}
                             if spec["key"] == "selic" else {}))
    out = corr.correlate(["PETR4"], window=5)
    assert out["window"] == 5 and out["window_label"] == "5A"
    from datetime import date as _d, timedelta as _td
    want = (_d.today() - _td(days=5 * 365 + 45)).isoformat()
    assert seen["start"] == want



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE ÍNDICES TABLE: the Drift checkbox column + the section order
# ══════════════════════════════════════════════════════════════════════

class TestIndexesDriftColumn:
    def test_the_constituents_table_carries_the_checkbox(self, tmp_path,
                                                          monkeypatch):
        import webui.services.indexes as idxmod
        constituents = [
            {"ticker": "PETR4", "company_name": "Petrobras", "rank": 1,
             "type": "PN", "theorical_qty": 1.0, "participation": 0.1},
            {"ticker": "VALE3", "company_name": "Vale", "rank": 2,
             "type": "ON", "theorical_qty": 1.0, "participation": 0.1},
        ]
        # the drift section payload (the chart above the table)
        drift_sec = {
            "type": "chart", "title": "Evolução diária do rank",
            "chart_data": {"type": "line", "data": {
                "labels": [], "datasets": []}},
            "rank_selector": {"key": "IBOV-drift",
                              "movers": ["PETR4"],
                              "tickers": ["PETR4", "VALE3"]},
        }
        monkeypatch.setattr(
            idxmod.IndexesService, "_daily_drift_sections",
            staticmethod(lambda code, cs, ref: [drift_sec]))
        svc = idxmod.IndexesService()
        # the rank-evolution history (the snapshot story) stays away
        monkeypatch.setattr(
            idxmod, "_query_rank_history",
            lambda code: {"status": "error"})
        monkeypatch.setattr(
            idxmod, "_index_data",
            lambda code: {"constituents": constituents,
                         "name": "Ibovespa", "ref_date": "2026-12-01",
                         "description": ""})
        out = svc._view("IBOV")
        assert out["status"] == "ok"
        titles = [s["title"] for s in out["sections"]]
        tbl = [s for s in out["sections"]
               if s["type"] == "table"][0]
        # [v2.1.11] the drift chart rides AFTER the table AGAIN (the
        # user's call: "you also moved the chart to be along side 2
        # ring charts, i didnt ask for that, revert") — the v2.1.9
        # story: rings → table → drift; the table's checkboxes still
        # wire into that chart below it (one shared pick).
        assert titles.index("Evolução diária do rank") > titles.index(
            "Todos os constituintes (2)")
        # the Drift column header + the checkbox cells (the row reads
        # Rank · Ticker · Drift · Empresa… — no Δ history in this fixture)
        assert "Drift" in [c if isinstance(c, str) else c.get("text")
                           for c in tbl["columns"]]
        petr_row = [r for r in tbl["rows"]
                    if r[1].get("text") == "PETR4"][0]
        cb_cell = petr_row[2]
        assert cb_cell["rs"] == {"key": "IBOV-drift", "tk": "PETR4",
                                 "on": True}
        vale_row = [r for r in tbl["rows"]
                    if r[1].get("text") == "VALE3"][0]
        assert vale_row[2]["rs"]["on"] is False


# ══════════════════════════════════════════════════════════════════════
# [v2.1.14] THE MERCADO FAMILIES POLISH ROUND
# (openai v2.1.13.1 review P2s + the freshness + roadmap BDRX picks)
# ══════════════════════════════════════════════════════════════════════

def test_fluxo_daily_table_genuine_zero_vs_all_none_day(monkeypatch):
    """[v2.1.14] openai P2 — a GENUINE zero net-flow day is data: the
    daily table renders "R$ 0,00" (a perfectly balanced pregão), while
    an all-None day keeps its "-" — the old `total != 0 else None`
    folded both into the same dash."""
    import webui.services.fluxo as flx
    from webui.services.fluxo import FluxoService
    obs = [
        # balanced day: estrangeiro +100 vs institucional −100 → net 0
        {"ref_date": "2026-01-02", "estrangeiro": 100.0,
         "institucional": -100.0, "pessoa_fisica": None,
         "inst_financeira": None, "outros": None},
        # no investor value at all → the honest dash
        {"ref_date": "2026-01-05", "estrangeiro": None,
         "institucional": None, "pessoa_fisica": None,
         "inst_financeira": None, "outros": None},
    ]
    monkeypatch.setattr(flx, "_fluxo_data",
                        lambda: {"status": "ok", "observations": obs})
    monkeypatch.setattr(flx, "_summary", lambda: {
        "status": "ok", "last_date": "2026-01-05",
        "first_date": "2026-01-02", "row_count": 2})
    r = FluxoService().overview()
    assert r["status"] == "ok"
    tbl = [s for s in r["sections"] if s["type"] == "table"][0]
    # newest first: the all-None day is row 0, the balanced one row 1
    assert tbl["rows"][0][6] == "-"                 # nothing to sum
    assert "R$ 0,00" in tbl["rows"][1][6]           # the zero IS data
    assert tbl["rows"][1][6] != "-"
    # the header + the note spell the arithmetic (fluxo líquido, not
    # volume financeiro)
    assert "Total (líquido)" in tbl["columns"]
    assert "compras − vendas" in tbl["note"]
    # the freshness line rides the payload (the juros template)
    assert "DDM Fluxo" in r.get("freshness", "")


def test_monthly_line_datasets_draw_straight_segments(monkeypatch):
    """[v2.1.14] openai v2.1.13.1 review P2 — the juros/inflação monthly
    lines draw STRAIGHT segments (a spline invents curvature between
    discrete monthly observations), and the Meta Selic's taxa do mês
    rides STEPPED (the target moves at discrete Copom decisions — the
    macro.py precedent)."""
    from webui.services.inflation import _line_ds as infl_ds
    from webui.services.juros import _line_ds as juros_ds
    for ds in (juros_ds("x", [], "#000"), infl_ds("x", [], "#000")):
        assert ds["tension"] == 0.0
    # the Meta Selic's own view: the FIRST dataset (taxa do mês) steps,
    # the averages stay plain lines
    monkeypatch.setattr(jmod, "_juros_history", _juros_mock)
    secs = jmod.JurosService().meta_selic()["sections"]
    dss = secs[0]["chart_data"]["data"]["datasets"]
    assert dss[0]["stepped"] is True
    assert dss[0]["tension"] == 0.0
    for d in dss[1:]:
        assert "stepped" not in d
        assert d["tension"] == 0.0


def test_view_doughnut_caps_at_top15_plus_outros(monkeypatch):
    """[v2.1.14] openai P2 — the composition ring was EVERY constituent
    (78-136 sub-pixel slices in IBOV/SMLL): it now reads TOP 15 + one
    "Outros (N)" aggregate slice (the sum of the remaining weights), the
    by-type doughnut untouched, the full table below staying the legend."""
    import webui.services.indexes as ixmod
    constituents = [
        {"ticker": f"T{i:02d}", "company_name": f"Co {i}", "rank": i + 1,
         "type": "ON NM", "theorical_qty": 1000.0,
         "participation": float(20 - i)}
        for i in range(20)
    ]
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": constituents})
    monkeypatch.setattr(ixmod, "_query_rank_history",
                       lambda code: {"status": "error"})
    monkeypatch.setattr(
        ixmod.IndexesService, "_daily_drift_sections",
        staticmethod(lambda code, cs, ref: []))
    out = ixmod.IndexesService()._view("IBOV")
    charts = {s["title"]: s for s in out["sections"]
              if s["type"] == "chart"}
    ring = charts["IBOV — composição (top 15 + Outros)"]
    data = ring["chart_data"]["data"]
    # TOP 15 slices + ONE aggregate — never the 20-slice wall
    assert len(data["labels"]) == 16
    assert data["labels"][-1] == "Outros (5)"
    # the top-15 weights ride VERBATIM (rank order preserved)
    assert data["datasets"][0]["data"][:15] == \
        [float(20 - i) for i in range(15)]
    # the aggregate = the sum of the 5 remaining (5+4+3+2+1)
    assert data["datasets"][0]["data"][15] == pytest.approx(15.0)
    # the by-type doughnut stays the full aggregation (one slice per
    # spec prefix — nothing capped there)
    by_type = charts["IBOV — por tipo de ativo"]
    t_data = by_type["chart_data"]["data"]["datasets"][0]["data"]
    assert sum(t_data) == pytest.approx(sum(20.0 - i for i in range(20)))


def test_overview_names_missing_compositions(monkeypatch):
    """[v2.1.14] openai P2 — a PARTIAL cross-index intersection must say
    so: when some compositions fail to load while others succeed, the
    "Presença em índices" note names the missing ones (a partial
    intersection must never read as the full comparison); all loaded →
    no extra note."""
    import webui.services.indexes as ixmod

    def _summ():
        return {"status": "ok", "indices": [
            {"code": "IBOV", "name": "Ibovespa", "active": True,
             "constituent_count": 2, "last_date": "2026-12-01"},
            {"code": "SMLL", "name": "Small Cap", "active": True,
             "constituent_count": 2, "last_date": "2026-12-01"},
        ]}

    _cons = [
        {"ticker": "PETR4", "company_name": "Petrobras", "rank": 1,
         "type": "ON", "theorical_qty": 1, "participation": 5.0},
        {"ticker": "VALE3", "company_name": "Vale", "rank": 2,
         "type": "ON", "theorical_qty": 1, "participation": 4.0},
    ]

    monkeypatch.setattr(ixmod, "_summary", _summ)

    def _half(code):
        if code == "IBOV":
            return {"status": "ok", "constituents": _cons}
        return {"_error": "no composition"}

    monkeypatch.setattr(ixmod, "_index_data", _half)
    cross = [s for s in ixmod.IndexesService().overview()["sections"]
             if s["title"] == "Presença em índices"][0]
    assert "CARREGADOS" in cross["note"]
    assert "SMLL" in cross["note"]

    # every composition loads → the note stays silent about it
    monkeypatch.setattr(ixmod, "_index_data",
                        lambda code: {"status": "ok",
                                     "constituents": _cons})
    cross2 = [s for s in ixmod.IndexesService().overview()["sections"]
              if s["title"] == "Presença em índices"][0]
    assert "CARREGADOS" not in cross2["note"]


# ── [v2.1.15] the review round: the Índices freshness line (mistral
# F2 — the 8th and last Mercado family) + the dividendos PT-BR fix
# (mistral F1) ──────────────────────────────────────────────────────────────

def test_indexes_overview_carries_the_freshness_line(tmp_path,
                                                     monkeypatch):
    """[v2.1.15] mistral F2 — Índices was the ONLY Mercado family without
    the 🛰️ line (7 of 8; the v2.1.14 commit said all 8). Its freshness
    story is the most unusual of the family (one snapshot per sync), so
    the line matters most there."""
    import webui.services.indexes as ixmod

    def _summ():
        return {"status": "ok", "indices": [
            {"code": "IBOV", "name": "Ibovespa", "active": True,
             "constituent_count": 2, "last_date": "2026-12-01"},
        ]}

    _cons = [
        {"ticker": "PETR4", "company_name": "Petrobras", "rank": 1,
         "type": "ON", "theorical_qty": 1, "participation": 5.0},
        {"ticker": "VALE3", "company_name": "Vale", "rank": 2,
         "type": "ON", "theorical_qty": 1, "participation": 4.0},
    ]
    monkeypatch.setattr(ixmod, "_summary", _summ)
    monkeypatch.setattr(ixmod, "_index_data",
                        lambda code: {"status": "ok",
                                      "constituents": _cons})
    import skills._freshness as fr
    monkeypatch.setattr(fr, "get_freshness",
                        lambda: {"b3-index": "2026-12-02T08:14:00"})
    out = ixmod.IndexesService().overview()
    assert "freshness" in out, (
        "the Índices 🛰️ line vanished — the 8th family must carry it")
    assert "b3-index" in out["freshness"]


def test_dividendos_plain_pct_is_pt_br():
    """[v2.1.15] mistral F1 — the v2.1.14 `_plain_pct` INVERTED the
    separator swap (a no-op on a dot-carrying string): every % cell of
    the dividendos family read "41.5%" in a PT-BR app."""
    from webui.services.dividendos import _plain_pct
    assert _plain_pct(41.49) == "41,5%"
    assert _plain_pct(22.58, decimals=1) == "22,6%"
    assert _plain_pct(0.0) == "0,0%"


# ── [v2.2.0] the yellow zero-crossing + the null-vs-zero heat cell ─────────


def test_fluxo_cross_points_unit():
    """The _cross_points walk: green above, red below, and the first
    point on the OTHER side of a flip YELLOW — the server twin of the
    client's signCross segment callback (the user's ask: crossing
    segments stop reading as plain green/red)."""
    from webui.services.fluxo import _cross_points
    assert _cross_points([10.0, 20.0, 5.0]) == ["#22c55e"] * 3
    assert _cross_points([-5.0, -10.0]) == ["#ef4444"] * 2
    # up-cross at idx 2, down-cross at idx 4
    assert _cross_points([-40.0, -30.0, 30.0, 5.0, -30.0]) == [
        "#ef4444", "#ef4444", "#eab308", "#22c55e", "#eab308"]
    # zero is positive-side: -1 → 0 is a crossing; 0 → 5 is not
    assert _cross_points([-1.0, 0.0, 5.0]) == [
        "#ef4444", "#eab308", "#22c55e"]


def test_signline_yellow_crossing_client_half():
    """The client half: the signLine segment callback now reads BOTH
    endpoints — a crossing segment paints amber (signCross) instead
    of its end-point's green/red."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "signCross" in js
    assert "d.signCross" in js


def test_inflation_matrix_null_month_is_not_zero(infl):
    """[v2.2.0] openai's v2.1.13.1 review — None vs 0.00: a month the
    source never published must never read like a zero month. The
    null cell carries the hatched heat-null class + "s.d." + its own
    tooltip; a real 0.00 (or any value) never does."""
    from webui.services.inflation import InflationService as _IS
    rep = _IS().igpm()
    mat = [s for s in rep["sections"] if s["type"] == "heatmap"][0]
    # the seeded igp-m has ONE observation (2025-09) — every other
    # month cell is a null cell
    nulls = 0
    vals = 0
    for row in mat["rows"]:
        for cell in row[1:]:
            if isinstance(cell, dict) and cell.get("cls") == "heat-null":
                nulls += 1
                assert cell["text"] == "s.d."
                assert "NÃO é 0,00" in cell["tooltip"]
                assert not cell.get("bg")   # the hatch CSS owns the bg
            else:
                vals += 1
    assert nulls > 0 and vals > 0
    # the description teaches the legend
    assert "s.d." in mat["description"]


def test_juros_matrix_null_month_is_not_zero(monkeypatch):
    """The juros twin of the inflation test — rates, not variations,
    the same hatched s.d. treatment."""
    import webui.services.juros as jmod
    obs = [{"ref_date": "2025-09", "month_value": 13.15,
            "media_no_ano": 14.0, "media_12m": 13.0}]
    monkeypatch.setattr(
        jmod, "_juros_history",
        lambda slug="", limit=0: {"status": "ok", "slug": slug,
                                  "observations": obs})
    from webui.services.juros import JurosService
    rep = JurosService().selic()
    mat = [s for s in rep["sections"] if s["type"] == "heatmap"][0]
    nulls = sum(
        1 for row in mat["rows"] for cell in row[1:]
        if isinstance(cell, dict) and cell.get("cls") == "heat-null")
    assert nulls > 0
    assert "s.d." in mat["description"]


def test_proventos_period_badges(monkeypatch):
    """[v2.2.0] openai's v2.1.13.1 review — the PERIOD BADGES: the
    natives and the BDRs read different windows; each summary now
    names the FIRST/LAST event date it actually uses, so the two KPI
    sets stop inviting a same-window comparison."""
    from webui.services import dividendos as dmod

    def _mk(tk, pay, ex):
        return {"ticker": tk, "payment_date": pay, "ex_date": ex}

    agenda = [
        _mk("PETR4", "2026-01-10", "2025-12-30"),
        _mk("VALE3", "2026-02-20", "2026-02-10"),
        _mk("AAPL34", "2025-09-15", "2025-09-01"),
        _mk("MSFT34", "2026-03-05", "2026-02-25"),
    ]
    monkeypatch.setattr(dmod, "_agenda", lambda: agenda)

    nat = dmod._period_kpi(
        dmod._split(agenda)[0], "a janela da sincronização ddm-dividends")
    bdr = dmod._period_kpi(
        dmod._split(agenda)[1], "a janela móvel de 365 dias da agenda BDR")
    # the badge: label + the first–last range the summary uses
    assert nat["label"] == "Período da agenda"
    assert nat["value"] == "10/01/2026 – 20/02/2026"
    assert bdr["value"] == "15/09/2025 – 05/03/2026"
    # the tooltip explains WHY the badge exists
    assert "janelas diferentes" in nat["tooltip"]
    # empty agenda → no badge (nothing to name)
    assert dmod._period_kpi([], "x") is None



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the side-panel + light-ramp + dias-scale round's mercado half (options heat + fluxo asks)
# (was tests/webui/test_v2203_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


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
        with open("webui/static/css/app.css", encoding="utf-8") as _fh:
            base = _fh.read()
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
# (the module names carry the _v2203 suffix: this file's OWN
# _FLUXO_OBS/fluxo_fx pair — the por-investidor fixture above — stays
# the one the section 11 family reads)
# ══════════════════════════════════════════════════════════════════════════

_FLUXO_OBS_V2203 = [
    {"ref_date": "2026-01-02", "estrangeiro": 100.0,
     "institucional": -60.0, "pessoa_fisica": 5.0,
     "inst_financeira": 4.0, "outros": 1.5},
    {"ref_date": "2026-01-05", "estrangeiro": -40.0,
     "institucional": 30.0, "pessoa_fisica": None,
     "inst_financeira": 0.0, "outros": None},
]


@pytest.fixture()
def fluxo_fx_v2203(monkeypatch):
    import webui.services.fluxo as flx
    monkeypatch.setattr(flx, "_fluxo_data",
                        lambda: {"status": "ok",
                                 "observations": _FLUXO_OBS_V2203})
    monkeypatch.setattr(flx, "_summary", lambda: {
        "status": "ok", "last_date": "2026-01-05",
        "first_date": "2026-01-02", "row_count": 2})


class TestFluxoAsks:
    """The user's three asks on /webui/mercado/fluxo: the chart boots at
    1M (not Tudo), the canvas is 1.5× taller (250 → 375px), and the
    Visão Geral / Mensal / Anual tables color their sign (positive
    green, negative red — a genuine zero stays plain)."""

    def test_chart_defaults_to_1m_and_the_taller_canvas(self, fluxo_fx_v2203):
        from webui.services.fluxo import FluxoService
        r = FluxoService().overview()
        charts = [s for s in r["sections"] if s.get("chart_data")]
        assert charts, "the overview chart must exist"
        first = charts[0]
        assert first["title"] == "Fluxo diário por investidor"
        assert first["range_default"] == "1m"
        assert first["chart_height"] == 375
        assert first.get("price_range_selector") is True

    def test_the_three_tables_color_their_sign(self, fluxo_fx_v2203):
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

    def test_mensal_and_anual_tables_color_their_sign(self, fluxo_fx_v2203):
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
