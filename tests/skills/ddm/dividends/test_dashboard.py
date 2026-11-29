"""tests/skills/ddm/dividends/test_dashboard.py - v2 4-tab Proventos dashboard tests.

Mocks data_sources.ddm.dividends.query_engine.dividends_list so no DB /
HTTP access is needed ([v1.28.8] rewritten for the v2 Proventos
reorganization — the v1 file tested the retired 1-tab/4-KPI shape and
patched a query_engine.summary the module no longer imports; the v2
dashboard computes its KPIs from the AGENDA itself via
helpers.summarize, the same numerics the WebUI family uses).

Verifies:
  - 4 tabs with data: Proventos (group Proventos), BDRs (group BDRs),
    Por Empresa + Calendário (group Análise) — the BDR split on the
    is_bdr predicate (tickers ending 34/35/36)
  - 1 tab + error section + status ok when the agenda fetch fails
    (the graceful-degradation contract)
  - 6 KPIs at top level (never per-tab): Total de Proventos (with the
    B3/BDR + Dividendo/JCP split in the subtitle), Empresas Pagadoras,
    Valor Total, Maior Provento, Valor Mediano, Próximo Pagamento
  - Proventos tab: grouped-bar distribution (8 faixas, Dividendo vs
    JCP datasets) + Dividendo/JCP doughnut + the sortable agenda table
  - BDRs tab: same distribution chart + the BDR agenda table
  - Por Empresa tab: Top-10 valor + Top-10 eventos charts (B3/BDR
    datasets) + the empresas table
  - Calendário tab: per-day payments chart (Pago/A pagar) + table
  - Agenda table: sortable=True + sort_types + default_sort
    (Valor DESC) + column_align; Código plain for B3 natives; BDR
    tickers carry the slate accent; Tipo cells carry the
    Dividendo-teal / JCP-amber colors
  - Numeric Valor cells are dicts {"text", "data-value", "bg", "color"}
    with the DPA-range coloring (skills/_colors/dpa.py)
  - Date cells displayed as DD/MM/YYYY (PT-BR)
  - NO table-level negative_red / price_colors / cell_colors keys
"""
from __future__ import annotations


# The mock agenda: 5 B3 natives + 2 BDRs. Payment dates sit in 2030 so
# the Próximo Pagamento KPI is deterministic (every date is in the
# future vs any realistic test-run clock — summarize's future[0]).
_MOCK_DIVIDENDS = [
    # ── B3 natives ──
    {"ticker": "BBDC3", "tipo": "Dividendo", "value": 0.017250,
     "record_date": "2030-07-01", "ex_date": "2030-07-02",
     "payment_date": "2030-08-03"},
    {"ticker": "PETR4", "tipo": "JCP", "value": 7.96,
     "record_date": "2030-06-15", "ex_date": "2030-06-16",
     "payment_date": "2030-07-30"},
    {"ticker": "VALE3", "tipo": "Dividendo", "value": 0.006,
     "record_date": "2029-12-10", "ex_date": "2029-12-11",
     "payment_date": "2030-01-15"},
    {"ticker": "ITUB4", "tipo": "Dividendo", "value": 0.50,
     "record_date": "2030-03-05", "ex_date": "2030-03-06",
     "payment_date": "2030-04-10"},
    {"ticker": "ABEV3", "tipo": "JCP", "value": 0.12,
     "record_date": "2030-08-01", "ex_date": "2030-08-02",
     "payment_date": "2030-09-05"},
    # ── BDRs (tickers ending in 34) ──
    {"ticker": "AAPL34", "tipo": "Dividendo", "value": 1.70,
     "record_date": "2030-05-10", "ex_date": "2030-05-11",
     "payment_date": "2030-05-20"},
    {"ticker": "GDBR34", "tipo": "Dividendo", "value": 6.32,
     "record_date": "2030-05-12", "ex_date": "2030-05-13",
     "payment_date": "2030-06-01"},
]


def _mock_dividends_list(order_by="value", direction="desc", limit=0):
    rows = list(_MOCK_DIVIDENDS)
    # Apply the requested sort (mirror what the DB would do) so the test
    # reflects real behavior.
    reverse = (direction == "desc")
    if order_by == "value":
        rows.sort(key=lambda r: r["value"], reverse=reverse)
    elif order_by == "ticker":
        rows.sort(key=lambda r: r["ticker"], reverse=reverse)
    return {
        "status": "ok", "count": len(rows),
        "order_by": order_by, "direction": direction,
        "dividends": rows,
    }


def _mock_dividends_error(order_by="value", direction="desc", limit=0):
    return {"status": "error", "error": "db not synced"}


def _patch_query(monkeypatch, mock=None):
    """Patch dividends_list at the source module + the dashboard
    namespace (local ref bound at import time)."""
    fn = mock or _mock_dividends_list
    import data_sources.ddm.dividends.query_engine as qe
    monkeypatch.setattr(qe, "dividends_list", fn)

    from skills.ddm.dividends.modes import dashboard
    monkeypatch.setattr(dashboard, "dividends_list", fn)


# ────────────────────────────────────────────────────────────────────────
# Dashboard structure tests
# ────────────────────────────────────────────────────────────────────────

def test_dashboard_has_4_tabs(monkeypatch):
    """With data: Proventos, BDRs, Por Empresa, Calendário (the v2
    reorganization — the BDR split + the two aggregations)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["status"] == "ok"
    tab_names = [t["name"] for t in res["tabs"]]
    assert tab_names == ["Proventos", "BDRs", "Por Empresa", "Calendário"]


def test_dashboard_tab_groups(monkeypatch):
    """Proventos/BDRs keep their own groups; the two analysis tabs
    share group Análise."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    groups = [(t["name"], t["group"]) for t in res["tabs"]]
    assert groups == [
        ("Proventos", "Proventos"),
        ("BDRs", "BDRs"),
        ("Por Empresa", "Análise"),
        ("Calendário", "Análise"),
    ]


def test_dashboard_kpis_at_top_level(monkeypatch):
    """6 KPIs are at top level (not per-tab) — the whole-agenda row."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert "kpis" in res
    assert len(res["kpis"]) == 6
    for t in res["tabs"]:
        assert "kpis" not in t
        assert "_kpis" not in t


def test_dashboard_kpi_labels(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    labels = [k["label"] for k in res["kpis"]]
    assert labels == [
        "Total de Proventos", "Empresas Pagadoras", "Valor Total",
        "Maior Provento", "Valor Mediano", "Próximo Pagamento",
    ]


def test_dashboard_kpi_total_with_b3_bdr_split(monkeypatch):
    """Total de Proventos carries the B3/BDR split + tipo mix in the
    subtitle — the one-glance BDR share."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    kpi = res["kpis"][0]
    assert kpi["value"] == "7"
    assert "B3: 5" in kpi["subtitle"]
    assert "BDR: 2" in kpi["subtitle"]
    assert "Dividendo: 5" in kpi["subtitle"]
    assert "JCP: 2" in kpi["subtitle"]


def test_dashboard_kpi_empresas_pagadoras(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["kpis"][1]["value"] == "7"   # 7 distinct tickers


def test_dashboard_kpi_valor_total_formatted_as_brl(monkeypatch):
    """Valor Total is the summed per-share value, 6-decimal PT-BR BRL
    (0.017250 + 7.96 + 0.006 + 0.50 + 0.12 + 1.70 + 6.32 = 16.62325)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["kpis"][2]["value"] == "R$ 16,623250"


def test_dashboard_kpi_maior_provento(monkeypatch):
    """PETR4's R$ 7,96 JCP is the biggest single event."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    kpi = res["kpis"][3]
    assert kpi["value"] == "R$ 7,960000"
    assert kpi["subtitle"] == "PETR4 (JCP)"


def test_dashboard_kpi_valor_mediano(monkeypatch):
    """Median of [0.006, 0.017250, 0.12, 0.50, 1.70, 6.32, 7.96] = 0.50
    — the center the BDR outliers don't pull."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["kpis"][4]["value"] == "R$ 0,500000"


def test_dashboard_kpi_proximo_pagamento_formatted_as_ptbr_date(monkeypatch):
    """The earliest future payment_date, DD/MM/YYYY (all mock dates are
    2030 → VALE3's 2030-01-15)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["kpis"][5]["value"] == "15/01/2030"


def test_dashboard_handles_no_data_gracefully(monkeypatch):
    """A failed agenda fetch still returns status=ok — 1 Proventos tab
    carrying the error section + the 6 dash KPIs (the graceful-
    degradation contract)."""
    _patch_query(monkeypatch, mock=_mock_dividends_error)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["status"] == "ok"
    tab_names = [t["name"] for t in res["tabs"]]
    assert tab_names == ["Proventos"]
    secs = res["tabs"][0]["sections"]
    assert len(secs) == 1
    assert secs[0]["type"] == "text"
    assert "Erro ao consultar" in secs[0]["body"]
    # KPIs degrade to dashes
    assert all(k["value"] == "-" for k in res["kpis"])
    # the error is ALSO surfaced in the top-level errors list
    assert len(res["errors"]) == 1


def test_dashboard_errors_empty_when_all_ok(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    assert res["errors"] == []


# ────────────────────────────────────────────────────────────────────────
# Proventos tab (B3 natives)
# ────────────────────────────────────────────────────────────────────────

def _proventos_tab(res) -> dict:
    return next(t for t in res["tabs"] if t["name"] == "Proventos")


def test_proventos_tab_has_3_sections(monkeypatch):
    """Distribution chart + tipo doughnut + the agenda table."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    secs = _proventos_tab(res)["sections"]
    assert [s["type"] for s in secs] == ["chart", "chart", "table"]


def test_proventos_tab_excludes_bdrs(monkeypatch):
    """The natives agenda only: no *34 tickers in the table."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    tickers = [str(r[0]) if isinstance(r[0], str) else r[0]["text"]
               for r in ts["rows"]]
    assert tickers == ["PETR4", "ITUB4", "ABEV3", "BBDC3", "VALE3"]


def test_distribution_chart_is_grouped_bar(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cs = _proventos_tab(res)["sections"][0]
    assert cs["type"] == "chart"
    assert cs["chart_data"]["type"] == "bar"
    datasets = cs["chart_data"]["data"]["datasets"]
    assert [d["label"] for d in datasets] == ["Dividendo", "JCP"]


def test_distribution_chart_has_8_buckets(monkeypatch):
    """The 8 fixed faixas: <0,05 … ≥5,00 (PT-BR comma labels)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cs = _proventos_tab(res)["sections"][0]
    labels = cs["chart_data"]["data"]["labels"]
    assert labels == [
        "<0,05", "0,05-0,10", "0,10-0,25", "0,25-0,50",
        "0,50-1,00", "1,00-2,00", "2,00-5,00", "≥5,00",
    ]
    for ds in cs["chart_data"]["data"]["datasets"]:
        assert len(ds["data"]) == 8


def test_distribution_chart_bucket_counts(monkeypatch):
    """Natives by bucket:
      <0,05      -> Dividendo 2 (0.017250, 0.006)
      0,10-0,25  -> JCP 1 (0.12)
      0,50-1,00  -> Dividendo 1 (0.50)
      ≥5,00      -> JCP 1 (7.96)
    """
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cs = _proventos_tab(res)["sections"][0]
    by_label = {lbl: (div, jcp) for lbl, div, jcp in zip(
        cs["chart_data"]["data"]["labels"],
        cs["chart_data"]["data"]["datasets"][0]["data"],
        cs["chart_data"]["data"]["datasets"][1]["data"],
    )}
    assert by_label["<0,05"] == (2, 0)
    assert by_label["0,10-0,25"] == (0, 1)
    assert by_label["0,50-1,00"] == (1, 0)
    assert by_label["≥5,00"] == (0, 1)
    assert by_label["0,05-0,10"] == (0, 0)


def test_distribution_chart_colors_match_spec(monkeypatch):
    """Dividendo = teal #0d9488, JCP = amber #f59e0b (both datasets)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cs = _proventos_tab(res)["sections"][0]
    datasets = cs["chart_data"]["data"]["datasets"]
    assert datasets[0]["backgroundColor"] == "#0d9488"
    assert datasets[1]["backgroundColor"] == "#f59e0b"


def test_tipo_doughnut_counts(monkeypatch):
    """The at-a-glance tipo read: Dividendo 3 vs JCP 2 (natives only)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ds = _proventos_tab(res)["sections"][1]
    assert ds["chart_data"]["type"] == "doughnut"
    assert ds["chart_data"]["data"]["labels"] == ["Dividendo", "JCP"]
    assert ds["chart_data"]["data"]["datasets"][0]["data"] == [3, 2]


# ────────────────────────────────────────────────────────────────────────
# The sortable agenda table (shared B3/BDR contract)
# ────────────────────────────────────────────────────────────────────────

def test_dashboard_has_sortable_dividends_table(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    assert ts.get("sortable") is True
    assert ts.get("default_sort") == {"column": 2, "direction": "desc"}


def test_dividends_table_has_6_columns(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    assert ts["columns"] == [
        "Código", "Tipo", "Valor (R$)", "Registro", "Ex", "Pagamento",
    ]


def test_dividends_table_column_align(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    assert ts["column_align"] == [
        "left", "left", "right", "right", "right", "right",
    ]


def test_dividends_table_sort_types(monkeypatch):
    """Código/Tipo text; Valor number; the three date columns text."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    assert ts["sort_types"] == [
        "text", "text", "number", "text", "text", "text",
    ]


def test_dividends_table_default_sort_is_value_desc(monkeypatch):
    """Rows arrive from the query already sorted Valor DESC (the
    default_sort mirrors it)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    values = [r[2]["data-value"] for r in ts["rows"]]
    assert values == sorted(values, key=float, reverse=True)


def test_dividends_table_no_table_level_color_keys(monkeypatch):
    """Per-cell bg/color ONLY — no negative_red / price_colors /
    cell_colors at the table level (dividend amounts are always >= 0)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    for t in res["tabs"]:
        for s in t["sections"]:
            if s.get("type") != "table":
                continue
            assert "negative_red" not in s
            assert "price_colors" not in s
            assert "cell_colors" not in s


def test_dividends_table_dates_displayed_as_ptbr(monkeypatch):
    """Dates DD/MM/YYYY (stored YYYY-MM-DD in the DB)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    # PETR4 row (value DESC first): registro 15/06/2030, ex 16/06/2030,
    # pagamento 30/07/2030.
    petr4 = ts["rows"][0]
    assert petr4[3] == "15/06/2030"
    assert petr4[4] == "16/06/2030"
    assert petr4[5] == "30/07/2030"


def test_dividends_table_numeric_cell_is_dict_with_data_value(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    cell = ts["rows"][0][2]          # PETR4's R$ 7,96
    assert isinstance(cell, dict)
    assert cell["text"] == "R$ 7,960000"
    assert cell["data-value"] == "7.960000"


def test_dividends_table_dpa_colors_match_value_range(monkeypatch):
    """Valor cells carry the DPA-range bg/color (skills/_colors/dpa.py):
    7.96 > 7.0 → vivid blue bg + white text; 0.50 → very pale blue +
    black text."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    from skills._colors.dpa import dpa_range_color
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    by_ticker = {r[0]: r for r in ts["rows"]}
    petr4 = by_ticker["PETR4"][2]
    itub4 = by_ticker["ITUB4"][2]
    assert petr4["bg"] == dpa_range_color(7.96)["bg"]
    assert petr4["color"] == dpa_range_color(7.96)["color"]
    assert petr4["bg"] == "#0A1EE8"          # X > 7.0 band
    assert petr4["color"] == "#fff"
    assert itub4["bg"] == "#C8D6F5"          # 0.30 < X <= 1.0 band
    assert itub4["color"] == "#000"


def test_dividends_table_small_value_uses_6_decimals(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    by_ticker = {r[0]: r for r in ts["rows"]}
    assert by_ticker["BBDC3"][2]["text"] == "R$ 0,017250"
    assert by_ticker["VALE3"][2]["text"] == "R$ 0,006000"


def test_dividends_table_large_value_uses_6_decimals(monkeypatch):
    """[v1.28.6 fix 1] EVERY proventos value is 6-decimal — one fixed
    form makes the table comparable at a glance."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    assert ts["rows"][0][2]["text"] == "R$ 7,960000"


def test_dividends_table_ticker_is_plain_string_tipo_is_colored_dict(monkeypatch):
    """B3 native Código cells are plain strings; Tipo cells are dicts
    carrying the tipo palette (Dividendo teal / JCP amber)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    ts = next(s for s in _proventos_tab(res)["sections"]
              if s.get("type") == "table")
    petr4 = ts["rows"][0]
    assert petr4[0] == "PETR4"
    assert isinstance(petr4[1], dict)
    assert petr4[1] == {"text": "JCP", "color": "#f59e0b"}
    itub4 = next(r for r in ts["rows"] if r[0] == "ITUB4")
    assert itub4[1] == {"text": "Dividendo", "color": "#0d9488"}


# ────────────────────────────────────────────────────────────────────────
# BDRs tab
# ────────────────────────────────────────────────────────────────────────

def test_bdrs_tab_excludes_natives(monkeypatch):
    """The *34 agenda only — GDBR34 (6.32) then AAPL34 (1.70)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    bdrs = next(t for t in res["tabs"] if t["name"] == "BDRs")
    assert [s["type"] for s in bdrs["sections"]] == ["chart", "table"]
    ts = bdrs["sections"][1]
    tickers = [r[0]["text"] for r in ts["rows"]]
    assert tickers == ["GDBR34", "AAPL34"]


def test_bdrs_tab_ticker_cells_carry_slate_accent(monkeypatch):
    """BDR Código cells are dicts with the slate accent #94a3b8 —
    deliberately NEITHER teal nor amber so 'é BDR' can't be misread as
    'é Dividendo/JCP'."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    bdrs = next(t for t in res["tabs"] if t["name"] == "BDRs")
    ts = bdrs["sections"][1]
    for row in ts["rows"]:
        assert isinstance(row[0], dict)
        assert row[0]["color"] == "#94a3b8"


def test_bdrs_distribution_chart_stretches_right(monkeypatch):
    """The BDR value universe: 1.70 → 1,00-2,00 and 6.32 → ≥5,00."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    bdrs = next(t for t in res["tabs"] if t["name"] == "BDRs")
    cs = bdrs["sections"][0]
    by_label = {lbl: (div + jcp) for lbl, div, jcp in zip(
        cs["chart_data"]["data"]["labels"],
        cs["chart_data"]["data"]["datasets"][0]["data"],
        cs["chart_data"]["data"]["datasets"][1]["data"],
    )}
    assert by_label["1,00-2,00"] == 1
    assert by_label["≥5,00"] == 1
    assert by_label["<0,05"] == 0


# ────────────────────────────────────────────────────────────────────────
# Por Empresa tab
# ────────────────────────────────────────────────────────────────────────

def test_empresa_tab_structure(monkeypatch):
    """Top-10 valor chart + Top-10 eventos chart + the empresas table."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    emp = next(t for t in res["tabs"] if t["name"] == "Por Empresa")
    assert [s["type"] for s in emp["sections"]] == ["chart", "chart", "table"]


def test_empresa_tab_valor_chart_b3_bdr_datasets(monkeypatch):
    """The Top-10 valor chart splits B3 (teal) vs BDR (slate) — PETR4
    tops the natives, GDBR34 the BDRs."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    emp = next(t for t in res["tabs"] if t["name"] == "Por Empresa")
    cs = emp["sections"][0]
    assert [d["label"] for d in cs["chart_data"]["data"]["datasets"]] == ["B3", "BDR"]
    labels = cs["chart_data"]["data"]["labels"]
    assert labels[0] == "PETR4"           # 7.96 — the biggest payer
    b3 = cs["chart_data"]["data"]["datasets"][0]["data"]
    bdr = cs["chart_data"]["data"]["datasets"][1]["data"]
    assert b3[0] == 7.96                   # PETR4 in the B3 dataset
    assert bdr[0] is None
    gdbr_i = labels.index("GDBR34")
    assert bdr[gdbr_i] == 6.32             # GDBR34 in the BDR dataset
    assert b3[gdbr_i] is None


def test_empresa_table_sorted_by_total_value_desc(monkeypatch):
    """Empresas table: one row per ticker, Valor Total DESC."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    emp = next(t for t in res["tabs"] if t["name"] == "Por Empresa")
    ts = emp["sections"][2]
    assert ts["columns"] == [
        "Empresa", "Tipo", "Eventos", "Valor Total (R$)",
        "Média (R$)", "Máximo (R$)", "Último Pagamento",
    ]
    tickers = [r[0] if isinstance(r[0], str) else r[0]["text"]
               for r in ts["rows"]]
    assert tickers == ["PETR4", "GDBR34", "AAPL34", "ITUB4",
                       "ABEV3", "BBDC3", "VALE3"]
    assert ts["default_sort"] == {"column": 3, "direction": "desc"}


def test_empresa_table_tipo_mix(monkeypatch):
    """The Tipo cell carries the Div/JCP mix ('2 Div + 1 JCP' style)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    emp = next(t for t in res["tabs"] if t["name"] == "Por Empresa")
    ts = emp["sections"][2]
    by_ticker = {r[0] if isinstance(r[0], str) else r[0]["text"]: r
                 for r in ts["rows"]}
    assert by_ticker["PETR4"][1] == "1 JCP"
    assert by_ticker["AAPL34"][1] == "1 Div"


# ────────────────────────────────────────────────────────────────────────
# Calendário tab
# ────────────────────────────────────────────────────────────────────────

def test_calendario_tab_structure(monkeypatch):
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cal = next(t for t in res["tabs"] if t["name"] == "Calendário")
    assert [s["type"] for s in cal["sections"]] == ["chart", "table"]


def test_calendario_chart_all_days_are_a_pagar(monkeypatch):
    """Every mock payment is 2030 (future) → all bars in the A pagar
    dataset (amber), none in Pago (teal)."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cal = next(t for t in res["tabs"] if t["name"] == "Calendário")
    cs = cal["sections"][0]
    assert [d["label"] for d in cs["chart_data"]["data"]["datasets"]] == ["Pago", "A pagar"]
    pago = cs["chart_data"]["data"]["datasets"][0]["data"]
    topay = cs["chart_data"]["data"]["datasets"][1]["data"]
    assert all(v is None for v in pago)
    assert all(v is not None for v in topay)


def test_calendario_table_one_row_per_day(monkeypatch):
    """7 distinct payment dates → 7 rows, Data ASC (the builder) with
    the default_sort Data DESC for display."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cal = next(t for t in res["tabs"] if t["name"] == "Calendário")
    ts = cal["sections"][1]
    assert ts["columns"] == [
        "Data", "Eventos", "BDRs", "Valor Total (R$)",
        "Valor BDR (R$)", "Principais Pagadores",
    ]
    assert len(ts["rows"]) == 7
    assert ts["rows"][0][0]["text"] == "15/01/2030"    # VALE3's day
    assert ts["default_sort"] == {"column": 0, "direction": "desc"}


def test_calendario_table_bdr_columns(monkeypatch):
    """The 2030-06-01 day is GDBR34 only → 1 BDR event, its value in
    Valor BDR."""
    _patch_query(monkeypatch)
    from skills.ddm.dividends.modes import dashboard
    res = dashboard.dashboard()
    cal = next(t for t in res["tabs"] if t["name"] == "Calendário")
    ts = cal["sections"][1]
    day = next(r for r in ts["rows"] if r[0]["text"] == "01/06/2030")
    assert day[1] == "1"            # eventos
    assert day[2] == "1"            # BDRs
    assert day[3]["text"] == "R$ 6,320000"
    assert day[4]["text"] == "R$ 6,320000"
    assert "GDBR34" in day[5]
