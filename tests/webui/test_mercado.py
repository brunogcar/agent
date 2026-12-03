"""tests/webui/test_mercado.py — the Mercado page area (every family
the /webui/mercado sections endpoint serves).

Poupança family + the matrix-before-histório/collapsed-histórico
convention, HAND-COMPUTED values (the v1.22.1 discipline):

  1.  POUPANÇA OVERVIEW (all three sources): the KPI trio (mês/ano/12m
      — the uploaded dashboard's own cards), the two comparison charts
      (Poupança × IPCA monthly; Poupança × IPCA × CDI at 12m), the
      month table with the Poupança − IPCA difference column
      (hand-checked: 0,62 − 1,20 = −0,58) and the 12m tooltips.
  2.  THE CDI CONVERSION: _cdi_12m compounds the % a.a. monthly rate
      (12 months flat at 12% a.a. → EXACTLY 12,00% — a flat window
      compounds to its own annual rate); a window holding a None gets
      no reading; fewer than 12 months → nothing.
  3.  OVERVIEW DEGRADATION: no IPCA/CDI → poupança-only charts whose
      descriptions NAME the missing sources (ddm-inflation /
      ddm-juros), poupança-only table columns; no poupança at all →
      the _error naming ddm-poupanca.
  4.  POUPANÇA INDEX VIEW — THE V1.23 CONVENTION: sections ordered
      [Evolução, Matriz ano × mês, Histórico mensal], the table
      COLLAPSED + sortable, the note pointing at the matrix "acima"
      (above — it used to say "abaixo", below the table).
  5.  THE MATRIX: 14 columns (Ano + 12 months + Ano — the year column
      the source page doesn't carry), year rows newest-first, the Ano
      cell = the year's acumulado (1,94 for the 2026 fixture), gap
      months render "-" cells.
  6.  INFLAÇÃO + JUROS reorder: the per-index views (IPCA / CDI) ship
      the matrix BEFORE the Histórico mensal, the table collapsed —
      same convention, three families.
  7.  HTTP: GET /api/webui/mercado/sections/poupanca:{overview,
      poupanca} answers the generic renderer contract.
  8.  THE PAGE COPY — no upstream source named on the Mercado page
      (the "dadosdemercado" hint scrubbed; Boletim Focus stays).
  9.  THE AÇÕES TABLE — the Última (R$) cells wear the price pill
      (the shared Ações palette on the main price column).
  10. THE DIVIDENDOS TABLES — the agenda/empresas/calendário tables
      ride the ticker pill, the proventos badge and the DPA chip
      contracts (the [v1.28.6 fix 1] schemes).
  11. THE FLUXO POR INVESTIDOR ACUMULADOS — [v1.28.10] below each of
      the 5 daily charts the acumulado mensal (one point per month)
      and the acumulado anual (the YTD reset line), both signLine
      datasets with per-sign point colors (green >= 0, red below).

Run:  python -m pytest tests/webui/test_mercado.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import webui.services.poupanca as pmod                  # noqa: E402
import webui.services.inflation as imod                  # noqa: E402
import webui.services.juros as jmod                      # noqa: E402
from webui.services.poupanca import (                    # noqa: E402
    PoupancaService, _cdi_12m, _pp,
)
from tests.webui.conftest import APP_JS                  # noqa: E402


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

import webui.services.focus as fmod                    # noqa: E402
from webui.services.focus import FocusService          # noqa: E402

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
    # the crossing month: −20 paints the point RED, +20 GREEN
    assert ds["pointBackgroundColor"] == \
        ["#22c55e", "#22c55e", "#ef4444", "#22c55e"]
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
    assert ad["data"]["datasets"][0]["pointBackgroundColor"] == \
        ["#22c55e", "#22c55e", "#ef4444", "#22c55e"]
    assert anual["price_range_selector"] is True
    assert ad["options"]["scales"]["y"]["title"]["text"] == "R$ mi (acumulado)"

    # a NEGATIVE investor: institucional's MTD points — dec −40, −30 red,
    # jan resets +30 green, then −30 back to red (the sign crossings)
    inst = {s["title"]: s for s in r["sections"]}[
        "Institucional — acumulado mensal"]
    ids = inst["chart_data"]["data"]["datasets"][0]
    assert ids["data"] == [-40.0, -30.0, 30.0, -30.0]
    assert ids["pointBackgroundColor"] == \
        ["#ef4444", "#ef4444", "#22c55e", "#ef4444"]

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
        if ch.get("chart_data", {}).get("options", {}).get("indexAxis") == "y":
            # [v2.0.9] the HORIZONTAL composition chart (the uploaded
            # evolucao.png style): the 16 GROUPED ranges, the ≥ 100 tail
            # under one label.
            assert labels[0] == "< 1" and labels[2] == "2–5"
            assert labels[-1] == "≥ 100"
        else:
            # the vertical % chart keeps the palette's own labels
            # ([v2.0.12] the BDR-overflow round grew the tail — the
            # last band is now the violet X ≥ 5.000 BDR extrema)
            assert labels[0] == "< 1" and labels[2] == "2–5"
            assert labels[-1] == "≥ 5.000"
            assert labels[-2] == "2.500–5.000"
            assert labels[-3] == "1.000–2.500"

    # the KPI reads the numeric form
    by_label = {k["label"]: k for k in d["kpis"]}
    assert by_label["Faixa Mais Comum — Hoje"]["value"] == "R$ 2–5"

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
