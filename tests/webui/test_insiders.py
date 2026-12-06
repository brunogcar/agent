"""tests/webui/test_insiders.py — the Insiders tab area.

The Movimentações de Insiders surface, both aggregation axes:

  1. THE COLOR VOCABULARY — the cargo/tipo pills (the user's
      enumerated lists, stable colors, deterministic hash fallback) —
      now served from the ONE registry (skills/_colors/vocab.py).
  2. POR TIPO — the vlmo query engine's GROUP BY Tipo_Movimentacao
      and the service subtab (KPIs + the pill table + colored charts).
  3. POR ATIVO — the by_tipo twin on the asset-class axis: the engine
      aggregates by Tipo_Ativo, the subtab ships KPIs + the pill table
      + colored charts, the Movimentações tables render the ATIVO pill
      and insiders:by_ativo is registered in the adapter registry.

Run:  python -m pytest tests/webui/test_insiders.py -v
"""
from __future__ import annotations

import sqlite3

import pytest

from tests.webui.conftest import TEST, _bridge  # noqa: F401
from data_sources.cvm.vlmo.catalog import SCHEMA_SQL as VLMO_SCHEMA  # noqa: E402


# (date, cargo, tipo, ATIVO, qty, price, volume) — the vocabulary the
# user enumerated, AÇÕES the clear most-frequent winner (the superset
# shape: the v1.26.1 by_tipo rows + the v1.28.6 asset-class column).
_VLMO_ROWS = [
    ("2026-01-10", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 1000, 10.0, 10000.0),
    ("2026-01-20", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 200, 10.5, 2100.0),
    ("2026-01-15", "Diretor ou Vinculado", "Venda à vista", "OPÇÃO DE VENDA", 500, 11.0, 5500.0),
    ("2026-02-01", "Conselho de Administração ou Vinculado", "Posse", "AÇÕES", 2000, None, None),
    ("2026-02-10", "Controlador ou Vinculado", "Ações de plano de remuneração", "OPÇÃO DE COMPRA", 300, None, None),
    ("2026-03-01", "Diretor ou Vinculado", "Desligamento/saída", "OUTROS", 100, None, None),
]


@pytest.fixture()
def vlmo_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("TEST4", TEST)])
    v = sqlite3.connect(str(cvm / "vlmo.db"))
    v.executescript(VLMO_SCHEMA)
    for dt, cargo, tipo, ativo, qty, price, vol in _VLMO_ROWS:
        v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                     Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                     Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (TEST, dt, cargo, tipo, ativo, qty, price, vol))
    v.commit()
    v.close()
    return tmp_path


# ── 1. The cargo/tipo color vocabulary ───────────────────────────────────────

def test_insider_color_vocabulary():
    """The user's cargo/tipo lists each carry their own stable color;
    unknown values still get a deterministic one (hash fallback)."""
    from webui.services.insiders import (
        CARGO_COLORS, TIPO_COLORS, cargo_color, tipo_color)
    for c in ("Controlador ou Vinculado", "Diretor ou Vinculado",
              "Conselho de Administração ou Vinculado",
              "Órgão Estatutário ou Vinculado",
              "Conselho Fiscal ou Vinculado"):
        assert CARGO_COLORS[c] and cargo_color(c) == CARGO_COLORS[c]
    for t in ("Compra à vista", "Venda à vista",
              "Ações de plano de remuneração", "Outras Saídas",
              "Outras Entradas", "Desligamento/saída", "Posse",
              "Compra à termo"):
        assert TIPO_COLORS[t] and tipo_color(t) == TIPO_COLORS[t]
    # semantic prefixes (plain/variant forms the DB may carry)
    assert tipo_color("Compra") == "#16a34a"
    assert tipo_color("Venda a prazo") == "#dc2626"
    # stable fallback for unknown vocabulary
    assert tipo_color("Doação").startswith("#")
    assert tipo_color("Doação") == tipo_color("Doação")
    assert cargo_color("Auditor Externo").startswith("#")


# ── 2. Por Tipo — the engine aggregation + the subtab ────────────────────────

def test_vlmo_by_tipo_engine(vlmo_root):
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", by_tipo=True, limit=30)
    assert r["status"] == "ok"
    agg = {row["Tipo_Movimentacao"]: row for row in r["by_tipo"]}
    assert agg["Compra à vista"]["transaction_count"] == 2
    assert agg["Compra à vista"]["total_volume"] == pytest.approx(12100.0)
    assert agg["Venda à vista"]["total_volume"] == pytest.approx(5500.0)
    assert agg["Posse"]["transaction_count"] == 1
    assert agg["Posse"]["total_volume"] in (None, 0)   # no price → no volume
    assert agg["Desligamento/saída"]["total_qty"] == pytest.approx(100.0)
    assert agg["Ações de plano de remuneração"]["transaction_count"] == 1


def test_insiders_by_tipo_payload(vlmo_root):
    """The Por Tipo subtab: KPIs, the pill table (each tipo its color),
    and the per-tipo colored count chart."""
    from webui.services.insiders import InsiderService, tipo_color
    svc = InsiderService()
    out = svc.by_tipo("TEST4")
    assert out["status"] == "ok"
    labels = [k["label"] for k in out["kpis"]]
    assert "Tipos" in labels and "Mais Frequente" in labels
    freq = [k for k in out["kpis"] if k["label"] == "Mais Frequente"][0]
    assert "Compra à vista" in freq["value"]      # 2× — the clear winner

    tbl = [s for s in out["sections"]
           if s.get("type") == "table" and "por Tipo" in s.get("title", "")][0]
    assert tbl["sortable"]
    by_first = {r[0]["text"]: r for r in tbl["rows"]}
    assert by_first["Compra à vista"][0]["pill"] == tipo_color("Compra à vista")
    assert by_first["Posse"][0]["pill"] == tipo_color("Posse")
    # volume only fills for priced movements
    assert by_first["Posse"][3] == "—"
    vol_txt = by_first["Compra à vista"][3]
    assert "12.100" in vol_txt

    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    assert any("Movimentações por Tipo" == c["title"] for c in charts)
    count_chart = [c for c in charts if c["title"] == "Movimentações por Tipo"][0]
    ds = count_chart["chart_data"]["data"]["datasets"][0]
    assert len(set(ds["backgroundColor"])) >= 4   # per-tipo colors
    vol_chart = [c for c in charts
                 if c["title"] == "Volume Declarado por Tipo (R$)"]
    assert vol_chart                             # 2+ priced tipos → drawn


def test_insiders_tx_rows_pills(vlmo_root):
    """The Movimentações table cargo/tipo cells are {text, pill} cells."""
    from webui.services.insiders import InsiderService, cargo_color
    svc = InsiderService()
    out = svc.transactions("TEST4")
    assert out["status"] == "ok"
    tbl = [s for s in out["sections"] if s.get("type") == "table"
           and s["title"].startswith("Movimentações de Insiders")][0]
    r0 = tbl["rows"][0]
    assert r0[1]["pill"] == cargo_color(r0[1]["text"])
    assert r0[2]["pill"]                      # tipo pill present


# ── 3. Por Ativo — the asset-class twin ──────────────────────────────────────

def test_vlmo_by_ativo_engine(vlmo_root):
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", by_ativo=True, limit=30)
    assert r["status"] == "ok"
    agg = {row["Tipo_Ativo"]: row for row in r["by_ativo"]}
    assert agg["AÇÕES"]["transaction_count"] == 3          # 2 compras + posse
    assert agg["AÇÕES"]["total_volume"] == pytest.approx(12100.0)
    assert agg["OPÇÃO DE VENDA"]["transaction_count"] == 1
    assert agg["OPÇÃO DE VENDA"]["total_volume"] == pytest.approx(5500.0)
    assert agg["OPÇÃO DE COMPRA"]["total_qty"] == pytest.approx(300.0)
    assert agg["OUTROS"]["total_volume"] in (None, 0)      # posse → no volume


def test_insiders_by_ativo_payload(vlmo_root):
    """The Por Ativo subtab: KPIs, the pill table (each class its color),
    and the per-class colored count chart — the by_tipo twin."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.by_ativo("TEST4")
    assert out["status"] == "ok"
    labels = [k["label"] for k in out["kpis"]]
    assert "Classes de Ativo" in labels and "Mais Frequente" in labels
    freq = [k for k in out["kpis"] if k["label"] == "Mais Frequente"][0]
    assert "AÇÕES" in freq["value"]            # 3× — the clear winner

    tbl = [s for s in out["sections"]
           if s.get("type") == "table" and "por Ativo" in s.get("title", "")][0]
    assert tbl["sortable"]
    by_first = {r[0]["text"]: r for r in tbl["rows"]}
    assert by_first["AÇÕES"][0]["pill"] == ativo_color("AÇÕES")
    assert by_first["OPÇÃO DE VENDA"][0]["pill"] == ativo_color("OPÇÃO DE VENDA")
    assert by_first["OPÇÃO DE COMPRA"][3] == "—"   # no price → no volume
    assert "12.100" in by_first["AÇÕES"][3]

    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    count_chart = [c for c in charts if c["title"] == "Movimentações por Ativo"]
    assert count_chart
    ds = count_chart[0]["chart_data"]["data"]["datasets"][0]
    assert len(set(ds["backgroundColor"])) >= 4      # per-class colors


def test_insiders_tx_rows_ativo_pill(vlmo_root):
    """The Movimentações tables render the ATIVO column as a pill too
    (the cargo/tipo twin — third pill of the row)."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.transactions("TEST4")
    assert out["status"] == "ok"
    tbl = [s for s in out["sections"] if s.get("type") == "table"
           and s["title"].startswith("Movimentações de Insiders")][0]
    r0 = tbl["rows"][0]
    assert r0[3]["pill"] == ativo_color(r0[3]["text"])
    # the overview preview shares the same builder
    ov = svc.overview("TEST4")
    prev = [s for s in ov["sections"] if s.get("type") == "table"
            and "Últimas Movimentações" in s.get("title", "")][0]
    assert prev["rows"][0][3]["pill"]


def test_registry_has_by_ativo():
    """insiders:by_ativo is registered — the /sections/ route + the
    lazy-load hook resolve it."""
    from webui.adapters.registry import has, adapters_info
    assert has("insiders:by_ativo")
    entry = [e for e in adapters_info() if e["key"] == "insiders:by_ativo"][0]
    assert entry["family"] == "insiders"
    assert entry["label"] == "Insiders — Por Ativo"


# ── the v1.28.12 /api/webui/adapters manifest (external review) ────────────

def test_adapters_manifest_endpoint(client):
    """[v1.28.12] The server's adapter contract is SELF-DESCRIBING: the
    registry keys are the contract but the client half lived only as
    string literals (data-lazy attributes + app.js) — a rename broke
    the UI silently (external review). The manifest serves key/family/
    label/generic so any consumer can validate against the live
    server."""
    r = client.get("/api/webui/adapters")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["count"] == len(body["adapters"]) > 0
    keys = [a["key"] for a in body["adapters"]]
    assert keys == sorted(keys)                 # stable, sorted by key
    assert len(keys) == len(set(keys))           # no dupes
    for a in body["adapters"]:
        assert set(a) == {"key", "family", "label", "generic"}
        assert isinstance(a["generic"], bool)
        assert a["family"] and a["label"]
    # the manifest mirrors the registry's own snapshot exactly
    from webui.adapters import adapter_keys
    assert keys == sorted(adapter_keys())


# ── [v2.1.11] THE MONTHLY GROSS/NET CHART + THE 24-CALENDAR-MONTH WINDOW ────

def _recent_vlmo_root(tmp_path, monkeypatch, months_back):
    """A VLMO db whose rows sit INSIDE the last 24 calendar months
    (dynamic dates — the window test would rot with hardcoded ones):
    two months with two-sided activity — month1 buys R$ 10.000 + sells
    R$ 9.500 (the NETTING case the chart used to hide), month2 a clean
    buy."""
    import sqlite3
    from datetime import date
    from tests.webui.test_insiders import _bridge
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("TEST4", TEST)])
    v = sqlite3.connect(str(cvm / "vlmo.db"))
    v.executescript(VLMO_SCHEMA)
    m0 = (date.today().replace(day=1))
    from datetime import timedelta
    m1 = (m0 - timedelta(days=1)).replace(day=10)   # the previous month
    m2 = (m0 - timedelta(days=40)).replace(day=5)   # two months back
    rows = [
        # month1: bought 10.000 AND sold 9.500 — net reads a quiet
        # 500; the gross bars must tell the real activity
        (m1.isoformat(), "Diretor ou Vinculado", "Compra à vista",
         "AÇÕES", 1000, 10.0, 10000.0),
        (m1.isoformat(), "Diretor ou Vinculado", "Venda à vista",
         "AÇÕES", 500, 19.0, 9500.0),
        (m2.isoformat(), "Diretor ou Vinculado", "Compra à vista",
         "AÇÕES", 200, 10.5, 2100.0),
    ]
    for dt, cargo, tipo, ativo, qty, price, vol in rows:
        v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                     Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                     Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (TEST, dt, cargo, tipo, ativo, qty, price, vol))
    v.commit()
    v.close()
    return tmp_path


def test_monthly_chart_gross_bars_plus_net_line(tmp_path, monkeypatch):
    """[v2.1.11] openai 1.2 + mistral 8 + deepseek 2 (all three right):
    the chart used to plot ONLY net_volume — a R$ 10.000-bought /
    R$ 9.500-sold month read as a quiet R$ 500. The honest chart is
    Vol Comprado (teal bars) + Vol Vendido (red bars) + the NET line;
    the data was already in the monthly rows."""
    _recent_vlmo_root(tmp_path, monkeypatch, 2)
    from webui.services.insiders import InsiderService
    out = InsiderService().monthly("TEST4")
    assert out["status"] == "ok"
    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    mc = [c for c in charts
          if "comprado" in c.get("title", "").lower()
          and "líquido" in c.get("title", "").lower()][0]
    ds = {d["label"]: d for d in mc["chart_data"]["data"]["datasets"]}
    # the three series: gross bought + gross sold (bars, LEFT axis)
    # + the net LINE (the same axis, a dark line)
    assert set(ds) == {"Vol Comprado (R$)", "Vol Vendido (R$)",
                       "Líquido (R$)"}
    assert ds["Vol Comprado (R$)"]["type"] == "bar"
    assert ds["Vol Vendido (R$)"]["type"] == "bar"
    assert ds["Líquido (R$)"]["type"] == "line"
    # the netting month: bought 10.000 / sold 9.500 / net 500 — ALL
    # three numbers visible (the old chart showed only the 500)
    bought = ds["Vol Comprado (R$)"]["data"]
    sold = ds["Vol Vendido (R$)"]["data"]
    net = ds["Líquido (R$)"]["data"]
    assert 10000.0 in bought and 9500.0 in sold
    assert 500.0 in net and 2100.0 in net
    # the two-sided month never reads as silence
    i = bought.index(10000.0)
    assert sold[i] == 9500.0 and net[i] == 500.0
    # the description tells the gross story
    assert "COMPRADO" in mc["description"]
    assert "esconde" in mc["description"]


def test_monthly_window_is_24_calendar_months(tmp_path, monkeypatch):
    """[v2.1.11] openai 1.4 — the 24 rows used to be the 24 months
    WITH events (several YEARS for an infrequent issuer, all labeled
    "últimos 24 meses"). The engine now cuts at 24 calendar months:
    a 30-month-old movement never enters the window."""
    import sqlite3
    from datetime import date, timedelta
    root = _recent_vlmo_root(tmp_path, monkeypatch, 2)
    old = (date.today() - timedelta(days=30 * 31)).isoformat()
    v = sqlite3.connect(str(root / "cvm" / "vlmo.db"))
    v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                 Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                 Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                 VALUES (?,?,?,?,?,?,?,?)""",
              (TEST, old, "Diretor ou Vinculado", "Compra à vista",
               "AÇÕES", 100, 100.0, 10000.0))
    v.commit()
    v.close()
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", summary=True)
    assert r["status"] == "ok"
    months = {m["month"] for m in r["monthly"]}
    assert old[:7] not in months          # outside the 24m window
    assert len(months) == 2               # the two recent months stay
