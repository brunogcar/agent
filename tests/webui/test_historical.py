"""tests/webui/test_historical.py — the Histórico tab area (the
per-company historical percentile dashboard).

Focused (the user's v1.24 ask: "no need to worry too much about the
tests, just add important ones if really needed"). HAND-COMPUTED values
(the v1.22.1 discipline):

  1.  METRIC DEFS integrity — 18 metrics, unique names, valid
      directions/categories, KPI + chart rosters ⊆ defs.
  2.  _verdict — the direction-aware coloring: P/L 93º = "Cara vs
      histórico" RED (low is favorable, high percentile = bad) vs
      ROE 90º = "Acima da faixa" GREEN (high is favorable) vs
      Dívida/PL 10º = "Abaixo da faixa" GREEN (low = good). This is
      the fix the static dashboard's language lacked (it said "cheap"
      for ANY low percentile — nonsense for ROE/DY).
  3.  _month_end — month-end downsampling keeps the LAST valid
      observation per month, skips None, sorts.
  4.  THE HEATMAP — P/L fixture (series 5,6,7,8,10 → quartiles
      5/6/7/8/10 via the REAL compute_quartiles): row = label+tooltip,
      Atual "10,00" colored by the 80º verdict, Percentil "80,0º",
      Leitura "Cara vs histórico"; the degraded metric (error summary)
      renders "—"/"—".
  5.  THE BAND CHART — datasets [Faixa (fill '+1', visible), Faixa máx
      (hideLegend), Mediana (dashed), the metric]; labels YYYY-MM; pct
      metrics ship ×100 + tooltipUnit "%" (no double-scaling — the
      2294,00% bug).
  6.  TREND MATH — Δ = (atual − média)/média: (10−8)/8 = +25,00%,
      (10−12)/12 = −16,67%, (10−15)/15 = −33,33%.
  7.  LEVERAGE ADVANCED — patched WACC/DuPont/Altman: "15,89%",
      "22,94%", "2.42 (Cinza)".
  8.  PAYLOAD CONTRACT — overview {kpis 6, heatmap, trend COLLAPSED},
      valuation 4 charts + trend, degradation → _error.
  9.  HTTP — the generic /sections/historical:{overview,valuation}
      endpoint + the tab shell fragment + the page route.

Run:  python -m pytest tests/webui/test_historical.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import webui.services.historical as hmod                  # noqa: E402
from webui.services.historical import (                   # noqa: E402
    HistoricalService, _METRIC_DEFS, _GOOD, _BAD, _NEUTRAL,
)


# ── the mocked seam ─────────────────────────────────────────────────────────
# The service imports summary/resolve_metric/compute_quartiles INSIDE its
# methods (the valuation-service pattern) — patching the source modules
# covers every call site. compute_quartiles stays REAL (hand-checkable).

class _Spec(SimpleNamespace):
    """The MetricSpec subset the service touches."""
    def __init__(self, ratio_key, history_fn, allow_negative=False):
        super().__init__(
            ratio_key=ratio_key, history_fn=history_fn,
            allow_negative=allow_negative, name=ratio_key,
            ratio_label=ratio_key, per_share_key=None,
            per_share_label=None,
        )


# P/L daily series across 3 months — month-ends 6.0 / 8.0 / 10.0.
# compute_quartiles([5,6,7,8,10]) = min 5, p25 6, mediana 7, p75 8, máx 10.
_PL_SERIES = [
    {"date": "2026-01-05", "pe": 5.0},
    {"date": "2026-01-28", "pe": 6.0},
    {"date": "2026-02-10", "pe": 7.0},
    {"date": "2026-02-25", "pe": 8.0},
    {"date": "2026-03-15", "pe": 10.0},
]
_PL_SUMMARY = {
    "status": "ok",
    "current": {"date": "2026-03-15", "pe": 10.0},
    "averages": {"1y": 8.0, "3y": 12.0, "5y": 15.0},
    "percentile": 80.0,
    "data_points": 60,
}

# Dividend Yield — a pct, high-is-favorable metric. Fractions, as the
# real engines emit them (0.05 = 5%). Series has a None (skipped).
_DY_SERIES = [
    {"date": "2026-01-20", "dy": 0.03},
    {"date": "2026-01-31", "dy": 0.04},
    {"date": "2026-02-15", "dy": None},
    {"date": "2026-02-27", "dy": 0.045},
    {"date": "2026-03-15", "dy": 0.05},
]
_DY_SUMMARY = {
    "status": "ok",
    "current": {"date": "2026-03-15", "dy": 0.05},
    "averages": {"1y": 0.04, "3y": 0.045, "5y": 0.05},
    "percentile": 90.0,
    "data_points": 61,
}

_ERROR_SUMMARY = {"status": "error", "error": "boom"}


def _fake_summary(company="", metric="lpa", months=60):
    """Dispatch table: lpa/dpa hand-fixtures; inventory_turnover fails
    (the degraded row); everything else a generic ok."""
    if metric == "lpa":
        return dict(_PL_SUMMARY)
    if metric == "dpa":
        return dict(_DY_SUMMARY)
    if metric == "inventory_turnover":
        return dict(_ERROR_SUMMARY)
    pct = hmod._METRICS_BY_NAME[metric][2] == "pct"
    cur = 0.10 if pct else 10.0
    return {
        "status": "ok",
        "current": {"date": "2026-03-15", "x": cur},
        "averages": {"1y": cur, "3y": cur, "5y": cur},
        "percentile": 50.0,
        "data_points": 60,
    }


def _fake_compute_summary(series, spec, date_from="", date_to="",
                         allow_negative=None):
    """[v2.1.6] the ONE-SERIES refactor's mocked seam: _build no longer
    calls summary() — it walks spec.history_fn once and feeds
    compute_summary() the same rows. The fixture patches
    compute_summary now (same dispatch, same hand values — the section
    builders still test against the fixtures; quartiles stay REAL).
    Dispatches on the METRIC name (the specs built by
    _fake_resolve_metric carry it — see the spec builder)."""
    return _fake_summary(metric=getattr(spec, "name", "x"))


def _fake_history(company, date_from, date_to):
    """One series per metric kind (ratio / pct), keyed by closure."""
    def fn(_company, _from, _to):
        return list(series)
    return fn


def _fake_resolve_metric(name):
    # [v2.1.6] the spec carries the METRIC name (compute_summary's
    # mocked seam dispatches on it — the ratio_key alone can't tell
    # lpa's "pe" from a generic "x" apart).
    if name == "lpa":
        s = _Spec("pe", lambda c, f, t: list(_PL_SERIES))
    elif name == "dpa":
        s = _Spec("dy", lambda c, f, t: list(_DY_SERIES))
    else:
        pct = hmod._METRICS_BY_NAME[name][2] == "pct" if name in \
            hmod._METRICS_BY_NAME else False
        base = 0.10 if pct else 10.0
        series = [
            {"date": "2026-01-10", "x": base},
            {"date": "2026-01-31", "x": base},
            {"date": "2026-02-12", "x": base * 1.1},
            {"date": "2026-02-27", "x": base * 1.1},
            {"date": "2026-03-15", "x": base * 1.2},
        ]
        s = _Spec("x", lambda c, f, t: list(series))
    s.name = name
    return s


@pytest.fixture()
def mocked(monkeypatch):
    """Patch the summary/resolve_metric seam + the advanced trio.
    [WebUI v2.0.3] The persistent payload cache is DISABLED here
    (fingerprint None): the mocked builds must never read — nor
    POISON — the real engine_cache.db rows, and the assertions target
    the mocked values, not a cached copy."""
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    # [v2.1.6] the seam moved with the one-series refactor: _build
    # imports compute_summary (not summary) — the fixture patches the
    # seam _build actually reads.
    monkeypatch.setattr(summod, "compute_summary", _fake_compute_summary)
    monkeypatch.setattr(regmod, "resolve_metric", _fake_resolve_metric)
    import skills.cvm.calculations.metrics.wacc as wmod
    import skills.cvm.calculations.metrics.dupont as dmod
    import skills.cvm.calculations.metrics.altman_z as amod
    monkeypatch.setattr(wmod, "wacc_at", lambda c, d: 0.1589)
    monkeypatch.setattr(dmod, "dupont_at", lambda c, d: 0.2294)
    monkeypatch.setattr(amod, "altman_z_at", lambda c, d: 2.42)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    return HistoricalService()


# ── 1. metric defs integrity ────────────────────────────────────────────────

def test_metric_defs_integrity():
    assert len(_METRIC_DEFS) == 18
    names = [m[0] for m in _METRIC_DEFS]
    assert len(names) == len(set(names))
    assert all(m[3] in hmod._CATEGORY_LABELS for m in _METRIC_DEFS)
    assert all(m[4] in ("low", "high") for m in _METRIC_DEFS)
    assert all(m[2] in ("ratio", "pct") for m in _METRIC_DEFS)
    # [v1.28.10] ROA sits right after ROIC (the heatmap order) and
    # rides the profitability roster (its own chart + trend row)
    assert names.index("roa") == names.index("roic") + 1
    assert "roa" in hmod._PROFIT_CHARTS
    assert hmod._PROFIT_CHARTS.index("roa") == \
        hmod._PROFIT_CHARTS.index("roic") + 1
    assert hmod._METRICS_BY_NAME["roa"] == \
        ("roa", "ROA", "pct", "profitability", "high")
    # every roster ⊆ defs
    for n, _l in hmod._KPI_METRICS:
        assert n in hmod._METRICS_BY_NAME
    for roster in (hmod._VALUATION_CHARTS, hmod._PROFIT_CHARTS,
                   hmod._LEVERAGE_CHARTS):
        assert all(n in hmod._METRICS_BY_NAME for n in roster)
    # the P/L family reads low; the returns family reads high
    assert hmod._METRICS_BY_NAME["lpa"][4] == "low"
    assert hmod._METRICS_BY_NAME["dpa"][4] == "high"
    assert hmod._METRICS_BY_NAME["debt_equity"][4] == "low"
    assert hmod._METRICS_BY_NAME["roe"][4] == "high"


# ── 2. _verdict — the direction-aware coloring ─────────────────────────────

def test_verdict_direction_aware():
    v = HistoricalService._verdict
    # P/L (low + valuation): the Barata/Cara language.
    assert v("low", 10.0, True) == ("Barata vs histórico", _GOOD)
    assert v("low", 90.0, True) == ("Cara vs histórico", _BAD)
    assert v("low", 50.0, True) == ("Na faixa", _NEUTRAL)
    # ROE (high): high percentile is the GOOD side.
    assert v("high", 90.0, False) == ("Acima da faixa", _GOOD)
    assert v("high", 10.0, False) == ("Abaixo da faixa", _BAD)
    # Dívida/PL (low, non-valuation): low percentile is good, but the
    # language is faixa-based, not price-based.
    assert v("low", 10.0, False) == ("Abaixo da faixa", _GOOD)
    assert v("low", 90.0, False) == ("Acima da faixa", _BAD)
    # boundaries: exactly 25 / 75 land in the extremes
    assert v("low", 25.0, True)[1] == _GOOD
    assert v("low", 75.0, True)[1] == _BAD
    assert v("high", 75.0, False)[1] == _GOOD
    # missing percentile
    assert v("low", None, True) == ("—", ("", ""))


# ── 3. month-end downsampling ───────────────────────────────────────────────

def test_month_end():
    out = HistoricalService._month_end(_PL_SERIES, "pe")
    assert out == [("2026-01-28", 6.0), ("2026-02-25", 8.0),
                   ("2026-03-15", 10.0)]
    # None values skip (the DY fixture's 2026-02-15)
    dy = HistoricalService._month_end(_DY_SERIES, "dy")
    assert dy == [("2026-01-31", 0.04), ("2026-02-27", 0.045),
                  ("2026-03-15", 0.05)]
    assert HistoricalService._month_end([], "pe") == []
    # [v2.1.6] deepseek 3 — a month whose LAST row is invalid KEEPS its
    # slot with a None (the chart axis preserves the calendar; the line
    # breaks instead of connecting through a loss quarter)
    assert HistoricalService._month_end([{"date": "2026-01-01",
                                          "pe": None}], "pe") == \
        [("2026-01-01", None)]


# ── 4+5+6. the payload builders ─────────────────────────────────────────────

def test_overview_payload(mocked):
    r = mocked.overview("PETR4")
    assert r["status"] == "ok"
    assert len(r["kpis"]) == 6
    kpi = {k["label"]: k["value"] for k in r["kpis"]}
    assert kpi["P/L"] == "10,00"          # ratio → num
    assert kpi["Dividend Yield"] == "5,00%"  # pct → ×100 ONCE
    assert all(k.get("tooltip") for k in r["kpis"])

    hm = r["sections"][0]
    assert hm["type"] == "heatmap"
    assert hm["title"] == "Heatmap de Valoração — Indicadores Coloridos"
    assert len(hm["rows"]) == 18
    rows = {row[0]["text"]: row for row in hm["rows"]}
    pl = rows["P/L"]
    # col 0 = {text, tooltip}; quartiles hand-checked (5/6/7/8/10)
    assert pl[0] == {"text": "P/L", "tooltip": pl[0]["tooltip"]}
    assert pl[0]["tooltip"]  # the formula tooltip is present
    # [v2.0.10] the numeric cells carry value_num + spec (the 5A xlsx
    # sheet writes numbers now — the export's numeric pair rides the
    # cell; the page keeps reading text/bg/color).
    # [v2.1.6] the Atual cell carries the reading-date tooltip now
    # ("P/L de 15/03/2026" — a stale ITR no longer reads as current)
    assert pl[1] == {"text": "10,00", "bg": _BAD[0], "color": _BAD[1],
                     "value_num": 10.0, "spec": "num",
                     "tooltip": pl[1]["tooltip"]}
    assert "15/03/2026" in pl[1]["tooltip"]
    # [v2.0.10] the quartile cells carry value_num + spec too (all
    # numeric cells do — the 5A export writes the numbers).
    assert [pl[i]["text"] for i in (2, 3, 4, 5, 6)] == \
        ["5,00", "6,00", "7,00", "8,00", "10,00"]
    assert [pl[i]["value_num"] for i in (2, 3, 4, 5, 6)] == \
        [5.0, 6.0, 7.0, 8.0, 10.0]
    assert pl[7]["text"] == "80,0º"
    assert pl[8] == {"text": "Cara vs histórico", "bg": _BAD[0],
                     "color": _BAD[1]}
    # DY — pct ×100 once, high direction → GREEN at 90º
    dy = rows["Dividend Yield"]
    # value_num carries the RAW fraction (0.05) — excel_format("pct")
    # renders ×100 in the cell (5,00%), the apply_fmt contract.
    assert dy[1] == {"text": "5,00%", "bg": _GOOD[0], "color": _GOOD[1],
                     "value_num": 0.05, "spec": "pct",
                     "tooltip": dy[1]["tooltip"]}
    assert "15/03/2026" in dy[1]["tooltip"]
    assert dy[8]["text"] == "Acima da faixa"
    # the degraded metric renders dashes, no crash
    inv = rows["Giro Estoque"]
    assert inv[1]["text"] == "—"
    assert inv[8]["text"] == "—"
    # [v1.28.10] ROA — right after ROIC on the heatmap, the generic
    # pct mock (current 0.10, percentil 50) → neutral "Na faixa"
    assert list(rows).index("ROA") == list(rows).index("ROIC") + 1
    assert rows["ROA"][1] == {"text": "10,00%", "bg": _NEUTRAL[0],
                              "color": _NEUTRAL[1],
                              "value_num": 0.1, "spec": "pct",
                              "tooltip": rows["ROA"][1]["tooltip"]}
    assert "15/03/2026" in rows["ROA"][1]["tooltip"]
    assert rows["ROA"][8]["text"] == "Na faixa"

    # the trend table — COLLAPSED (the v1.23 convention), Δ hand-checked
    tr = r["sections"][1]
    assert tr["collapsed"] is True
    assert len(tr["rows"]) == 18
    tpl = [row for row in tr["rows"]
           if (row[0]["text"] if isinstance(row[0], dict) else row[0])
           == "P/L"][0]
    # [WebUI v2.0.4] the Atual cell wears its ladder chip — the P/L
    # current 10.0 lands on the pl-psr hill's blue band (inclusive edge)
    assert tpl[1] == {"text": "10,00",
                      "chip": {"bg": "#B6CFF7", "color": "#000",
                               "range": "5 < X ≤ 10 — Faixa de valor"}}
    assert tpl[2] == "8,00"
    assert tpl[3] == "+25,00%"      # (10−8)/8
    assert tpl[4] == "12,00"
    assert tpl[5] == "-16,67%"      # (10−12)/12
    assert tpl[6] == "15,00"
    assert tpl[7] == "-33,33%"      # (10−15)/15
    assert "note" in tr


def test_trend_atual_column_wears_the_ladders(mocked):
    """[WebUI v2.0.4] The user's ask: "apply color schemes to tables
    on those pages Atual column" — every Tendência table's Atual cell
    chips through its metric's ladder. [WebUI v2.0.5] The leftover-family
    note retired: Dívida/PL · Cobertura Juros · Giro Ativo · COE · Beta
    gained the leverage/efficiency family chips (the fundamentos round)
    — no metric renders a plain cell anymore."""
    r = mocked.overview("PETR4")
    tr = next(s for s in r["sections"] if s.get("collapsed"))
    cells = {(row[0]["text"] if isinstance(row[0], dict) else row[0]): row[1]
             for row in tr["rows"]}
    # P/L 10.0 → the pl-psr hill's blue top (inclusive edge)
    assert cells["P/L"] == {"text": "10,00",
                             "chip": {"bg": "#B6CFF7", "color": "#000",
                                      "range": "5 < X ≤ 10 — Faixa de valor"}}
    # DY 0.05 → the yield ladder reads the fraction
    dy = cells["Dividend Yield"]
    assert dy["text"] == "5,00%"
    assert dy["chip"]["bg"]          # the yield band (whatever its hue)
    # the generic pct mock (0.10) → the profitability ladder's 0,05–0,10
    # "Baixo" band (0,10 is the band's inclusive edge) — [v1.28.9] note:
    # #D9EAD3 sage, not the 0,10–0,20 "Razoável" #C9DAF8
    assert cells["ROE"]["chip"]["bg"] == "#D9EAD3"
    assert cells["ROIC"]["chip"]["bg"] == "#D9EAD3"
    assert cells["ROA"]["chip"]["bg"] == "#D9EAD3"
    # the margins ladder (0.10 falls inside the (0, 0.10] creme band)
    assert cells["Marg. Bruta"]["chip"]["bg"] == "#FCE8B2"
    assert cells["Marg. Líquida"]["chip"]["bg"] == "#FCE8B2"
    # the growth keys (0.10 → the margins ladder via growth_chip)
    assert cells["Cresc. Receita"]["chip"]["bg"] == "#FCE8B2"
    assert cells["Cresc. Lucro"]["chip"]["bg"] == "#FCE8B2"
    # the generic ratio mock (10.0) on the multiples families
    assert cells["P/VPA"]["chip"]["bg"] == "#E8B9BC"   # pvp > 6 pink
    assert cells["EV/EBITDA"]["chip"]["bg"] == "#FCE8B2"  # 8–10 creme
    assert cells["Dív. Líq./EBITDA"]["chip"]["bg"] == "#F2C7C9"  # >5,5 pink
    # [WebUI v2.0.5] the formerly family-less rows — the leverage +
    # efficiency families (the generic ratio mock 10.0 / pct mock 0.10)
    assert cells["Dívida/PL"] == {"text": "10,00",
                                  "chip": {"bg": "#F2C7C9", "color": "#000",
                                           "range": "X > 2,5 — Excessiva"}}
    assert cells["Cobertura Juros"]["chip"] == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "5 < X ≤ 20 — Confortável"}
    assert cells["Giro Ativo"]["chip"] == {
        "bg": "#C6DBF5", "color": "#000", "range": "X > 1 — Eficiente"}
    assert cells["COE (CAPM)"]["chip"] == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "0,08 < X ≤ 0,12 — Típico"}
    assert cells["Beta (5A)"]["chip"] == {
        "bg": "#F2C7C9", "color": "#000",
        "range": "X > 1,5 — Muito agressivo"}
    # the degraded metric renders the plain dash
    assert cells["Giro Estoque"] == "—"


def test_valuation_band_charts(mocked):
    r = mocked.valuation("PETR4")
    assert r["status"] == "ok"
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    assert [c["title"] for c in charts] == \
        ["P/L — 5A", "P/VPA — 5A", "EV/EBITDA — 5A", "Dividend Yield — 5A"]
    pl = charts[0]["chart_data"]
    assert pl["type"] == "line"
    assert pl["data"]["labels"] == ["2026-01", "2026-02", "2026-03"]
    ds = pl["data"]["datasets"]
    assert len(ds) == 4
    assert ds[0]["label"] == "Faixa 5A (mín–máx)"
    assert ds[0]["data"] == [5.0, 5.0, 5.0]
    assert ds[0]["fill"] == "+1"
    assert not ds[0].get("hideLegend")
    assert ds[1]["label"] == "Faixa máx"
    assert ds[1]["data"] == [10.0, 10.0, 10.0]
    assert ds[1]["hideLegend"] is True      # the single-legend trick
    assert ds[2]["label"] == "Mediana 5A"
    assert ds[2]["data"] == [7.0, 7.0, 7.0]
    assert ds[2]["borderDash"] == [6, 4]
    assert ds[3]["label"] == "P/L"
    assert ds[3]["data"] == [6.0, 8.0, 10.0]  # month-ends
    assert ds[3]["borderColor"] == "#0d9488"
    # ratio chart: NO tooltipUnit, NO ×100
    assert "options" not in pl or "tooltipUnit" not in (pl.get("options")
                                                        or {})
    # the pct chart ships ×100 + tooltipUnit "%"
    dy = charts[3]["chart_data"]
    assert dy["options"]["tooltipUnit"] == "%"
    assert dy["data"]["datasets"][3]["data"] == [4.0, 4.5, 5.0]
    # trend subset follows the charts (4 metrics, not collapsed)
    tr = r["sections"][-1]
    assert len(tr["rows"]) == 4
    assert not tr.get("collapsed")


def test_profitability_carries_roa(mocked):
    """[v1.28.10] The Rentabilidade e Crescimento subtab carries ROA —
    its own band chart right after ROIC's + the trend table row after
    ROIC's (the generic pct mock: series month-ends 0.10/0.11/0.12 →
    ×100 once → 10.0/11.0/12.0)."""
    r = mocked.profitability("PETR4")
    assert r["status"] == "ok"
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    titles = [c["title"] for c in charts]
    assert titles.index("ROA — 5A") == titles.index("ROIC — 5A") + 1
    roa = next(c for c in charts if c["title"] == "ROA — 5A")
    assert roa["chart_data"]["options"]["tooltipUnit"] == "%"
    ds = roa["chart_data"]["data"]["datasets"]
    assert ds[3]["label"] == "ROA"
    assert ds[3]["data"] == [10.0, 11.0, 12.0]
    # the trend table carries the ROA row, right after ROIC's
    tr = r["sections"][-1]
    labels = [row[0]["text"] for row in tr["rows"]]
    assert labels.index("ROA") == labels.index("ROIC") + 1


def test_leverage_advanced(mocked):
    r = mocked.leverage("PETR4")
    assert r["status"] == "ok"
    adv = [s for s in r["sections"] if s.get("title") == "Avançado (hoje)"]
    assert len(adv) == 1
    rows = {row[0]: row for row in adv[0]["rows"]}
    assert rows["WACC"][1] == "15,89%"
    assert rows["DuPont ROE"][1] == "22,94%"
    assert rows["Altman Z-Score"][1] == "2.42 (Cinza)"
    # 5 charts + trend + advanced
    charts = [s for s in r["sections"] if s["type"] == "chart"]
    assert len(charts) == 5


def test_degradation_all_metrics_fail(monkeypatch):
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    monkeypatch.setattr(summod, "summary",
                        lambda **kw: dict(_ERROR_SUMMARY))
    monkeypatch.setattr(regmod, "resolve_metric",
                        lambda n: _Spec("x", lambda c, f, t: []))
    # [WebUI v2.0.4] The mocked fixture's own rule, applied here too: the
    # persistent payload cache is DISABLED (_fingerprint → None) — a
    # real fingerprint would READ a cached row (the degradation assertions
    # then see real data) and, worse, POISON the real cache with the
    # all-dashes overview build (status ok, so it stores). The latent
    # v2.0.3 gap surfaced when the sandbox DB carried a matching row.
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = HistoricalService()
    r = svc.overview("PETR4")
    # heatmap + trend still render (all-— rows); the chart subtabs error.
    assert r["status"] == "ok"
    v = svc.valuation("PETR4")
    assert "_error" in v and "valuation" in v["_error"]


def test_cache_shared_across_subtabs(mocked):
    mocked.overview("PETR4")
    assert "PETR4" in mocked._cache
    # the second subtab reuses the SAME build (fresh instance data, no
    # re-summary calls — prove via a call counter).
    import skills.cvm.historical.modes.summary as summod
    calls = {"n": 0}
    real = summod.summary
    def counting(**kw):
        calls["n"] += 1
        return _fake_summary(**kw)
    summod.summary = counting
    try:
        mocked.valuation("PETR4")
        assert calls["n"] == 0      # 100% cache hit
    finally:
        summod.summary = real


# ── 8b. [WebUI v2.0.3] the persistent payload cache ─────────────────────────

def test_persistent_payload_cache_roundtrip(tmp_path, monkeypatch):
    """[WebUI v2.0.3] The every-visit rebuild fix: the 4 subtab payloads
    ride webui_payloads (the valuation pattern). A second call with the
    SAME fingerprint = ONE SQLite row read (no rebuild); a changed
    fingerprint (new demonstração/cotação) = miss + rebuild; a None
    fingerprint skips the cache entirely."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "sections": [
            {"type": "table", "title": "x", "columns": ["a"],
             "rows": [["1"]]}]}

    monkeypatch.setattr(HistoricalService, "_build_overview", fake_build)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = HistoricalService()
    r1 = svc.overview("PETR4")
    assert calls["n"] == 1
    assert "cache_note" not in r1          # fresh build — no note
    r2 = svc.overview("PETR4")
    assert calls["n"] == 1                 # HIT — one row read, no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["sections"][0]["title"] == "x"   # the payload roundtrips
    # the changed fingerprint (new filing/quote synced) → miss → rebuild
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r3 = svc.overview("PETR4")
    assert calls["n"] == 2
    assert "cache_note" not in r3
    # each subtab rides its OWN namespace (overview ≠ valuation rows)
    monkeypatch.setattr(HistoricalService, "_build_valuation", fake_build)
    svc.valuation("PETR4")
    assert calls["n"] == 3                 # a separate namespace = a miss
    svc.valuation("PETR4")
    assert calls["n"] == 3                 # …which then hits


def test_persistent_payload_cache_no_fingerprint(tmp_path, monkeypatch):
    """Fingerprint unresolvable (nothing synced yet) → every call builds,
    nothing crashes, nothing is stored."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "sections": []}

    monkeypatch.setattr(HistoricalService, "_build_leverage", fake_build)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = HistoricalService()
    svc.leverage("PETR4")
    svc.leverage("PETR4")
    assert calls["n"] == 2                 # never cached


# ── 9. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    # memory_root isolated (the v1224/v123 recipe — an app boot against
    # the real memory_db leaves global state that breaks other suites).
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import skills.cvm.historical.modes.summary as summod
    import skills.cvm.calculations._registry as regmod
    import skills.cvm.calculations.metrics.wacc as wmod
    import skills.cvm.calculations.metrics.dupont as dmod
    import skills.cvm.calculations.metrics.altman_z as amod
    monkeypatch.setattr(summod, "summary", _fake_summary)
    monkeypatch.setattr(regmod, "resolve_metric", _fake_resolve_metric)
    monkeypatch.setattr(wmod, "wacc_at", lambda c, d: 0.1589)
    monkeypatch.setattr(dmod, "dupont_at", lambda c, d: 0.2294)
    monkeypatch.setattr(amod, "altman_z_at", lambda c, d: 2.42)
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_historical_sections(client):
    r = client.get("/api/webui/company/PETR4/sections/historical:overview")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["kpis"]) == 6
    assert [s["type"] for s in body["sections"]] == ["heatmap", "table"]
    assert body["sections"][1]["collapsed"] is True

    r2 = client.get("/api/webui/company/PETR4/sections/historical:valuation")
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["status"] == "ok"
    assert len([s for s in body2["sections"] if s["type"] == "chart"]) == 4

    # unknown key → 404 PT-BR plain text (the v1.7 rule)
    r3 = client.get("/api/webui/company/PETR4/sections/historical:nope")
    assert r3.status_code == 404


def test_http_historical_tab_and_page(client):
    # the tab shell fragment — 4 subtab panes with the right ids
    r = client.get("/api/webui/company/PETR4/tab/historical")
    assert r.status_code == 200
    for pane in ("tab-hist-overview", "tab-hist-valuation",
                 "tab-hist-profitability", "tab-hist-leverage"):
        assert pane in r.text
    # [v2.0.2] the subtab pills are CLIENT-SIDE links — data-nav-sub (the
    # internal id deepNavApply switches on). The pre-2.0.1 onclick=
    # "loadHistSubtab(...)" buttons are long gone (the 2.0.1 links dropped
    # them; this pin failed to follow).
    # [v2.0.6] the data-lazy hover-prefetch attributes are RETIRED (the
    # shotgun-prefetch round) and the pane placeholders wear the shared
    # _pane_loading.html spinner instead of the bare "Carregando…" div.
    assert 'data-nav-sub="overview"' in r.text
    assert "data-lazy" not in r.text
    assert 'class="pane-loading"' in r.text
    # the page route (server-rendered shell, active_tab=historical)
    r2 = client.get("/webui/company/PETR4/historical")
    assert r2.status_code == 200
    assert "tab/historical" in r2.text
    # unknown tab still redirects to the overview (v1.5 rule)
    r3 = client.get("/webui/company/PETR4/gibberish", follow_redirects=False)
    assert r3.status_code == 302


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.10 export's numeric 5A cells +
# the provenance column (minimax 2 + 5) move here, into their ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_export_5a_sheet_writes_numbers():
    """The Histórico 5A sheet ships native numbers. The live export needs
    the full CVM DBs the test env does not carry — the numeric pair is
    pinned at the CELL level (the value_num/spec assertions) and the
    writer at the source level (the half-ticker round's own pattern).

    [v2.1.0] the "🧮 Como foi calculado?" drilldown is GONE everywhere
    (the user's call — the ⓘ tooltip/"Como se lê" column already
    carries the formula; the drilldown was its duplicate): the export,
    the standalone HTML and the payload all dropped it.
    """
    api = open("webui/routes/api.py", encoding="utf-8").read()
    # the 5A sheet writes NUMBERS when the cell carries value_num
    assert 'float(c["value_num"])' in api
    # ...and formats them through the spec's Excel format
    assert 'excel_format(spec) if spec else None' in api
    # the Métricas sheet does NOT carry the duplicate column anymore
    # (the "Como se lê" column keeps the formula tooltip)
    assert '"Como foi calculado?"' not in api
    assert 'm.get("provenance", "")' not in api
    # the standalone HTML report dropped the drilldown too
    tpl = open("webui/templates/reports/company_report.html",
               encoding="utf-8").read()
    assert "🧮 Como foi calculado?" not in tpl
    assert "{% if m.provenance %}" not in tpl
    # ...and so did the payload builder
    val = open("webui/services/valuation.py", encoding="utf-8").read()
    assert '"provenance":' not in val


# ── [v2.1.6] THE REVIEW ROUND — signed distributions + the guards ────────────

def test_v2116_signed_distribution_keeps_loss_years():
    """[v2.1.6] deepseek 1 — the engines null loss periods (roe_at:
    earnings <= 0 → None) and BOTH the percentile and the quartiles
    filtered > 0: a company with four loss years and one profitable
    one showed a distribution of ONE observation. The signed transform
    recomputes the ratio from the row's own components (ttm_earnings /
    pl) with the sign of the numerator — the loss years rejoin the
    distribution."""
    # four loss years (earnings < 0) + one profitable
    rows = [
        {"date": f"2022-{m:02d}-28", "roe": None, "ttm_earnings": -100.0,
         "pl": 1000.0} for m in (3, 6, 9, 12)
    ] + [{"date": "2023-03-31", "roe": 0.20, "ttm_earnings": 200.0,
          "pl": 1000.0}]
    out = HistoricalService._signed_series("roe", rows)
    # the profitable row keeps its ratio; the LOSS rows gain the signed
    # value (-0.10) instead of None
    assert out[0]["roe"] == pytest.approx(-0.10)
    assert out[-1]["roe"] == pytest.approx(0.20)
    # the quartiles over the signed series count FIVE observations and
    # the min reads the loss (not the single profitable year)
    from skills.cvm.historical.report import compute_quartiles
    q = compute_quartiles(out, "roe", allow_negative=True)
    assert q["count"] == 5
    assert q["min"] == pytest.approx(-0.10)
    # a negative-PL denominator keeps its gap (the ratio is
    # meaningless), a negative-REVENUE margin too
    gap = HistoricalService._signed_ratio(
        "net_margin", {"ttm_earnings": -5.0, "ttm_rev": -10.0})
    assert gap is None


def test_v2116_corp_break_guard_and_min_n_verdict(monkeypatch):
    """[v2.1.6] minimax P1 + deepseek 2 — the two verdict guards: (a) a
    persisted >2× step inside the month-end series (a desdobramento the
    unadjusted series can't survive) refuses the verdict — an honest
    gap beats a plausible green "Barata" after an inplit; (b) a
    distribution under 8 observations reads "— amostra insuficiente"
    (a two-quarter IPO never reads a confident verdict)."""
    assert HistoricalService._corp_break(
        [("2026-01-31", 30.0), ("2026-02-28", 3.0), ("2026-03-31", 3.1)])
    assert HistoricalService._corp_break(
        [("2026-01-31", 3.0), ("2026-02-28", 30.0)])
    # a smooth series never trips (10 % steps are life, not splits)
    assert not HistoricalService._corp_break(
        [("2026-01-31", 10.0), ("2026-02-28", 11.0), ("2026-03-31", 12.1)])
    # Nones ride through without tripping
    assert not HistoricalService._corp_break(
        [("2026-01-31", 10.0), ("2026-02-28", None), ("2026-03-31", 10.5)])

    # the heatmap verdict: min-N + corp-break ride the section
    svc = HistoricalService()
    monkeypatch.setattr(HistoricalService, "_fingerprint",
                        staticmethod(lambda tk: None))
    data = {"lpa": {"summary": {"status": "ok",
                                "current": {"date": "2026-03-15",
                                            "pe": 10.0},
                                "percentile": 90.0,
                                "data_points": 3},
                    "quartiles": {"min": 5.0, "p25": 6.0, "median": 7.0,
                                  "p75": 8.0, "max": 10.0, "count": 3},
                    "series": [], "corp_break": False},
           "vpa": {"summary": {"status": "ok",
                               "current": {"date": "2026-03-15",
                                           "p_vpa": 1.0},
                               "percentile": 90.0,
                               "data_points": 60},
                   "quartiles": {"min": 0.5, "p25": 0.6, "median": 0.7,
                                 "p75": 0.8, "max": 1.0, "count": 60},
                   "series": [], "corp_break": True}}
    hm = svc._heatmap_section(data)
    rows = {r[0]["text"]: r for r in hm["rows"]}
    # P/L: N=3 < 8 → "— amostra insuficiente (3)", neutral colors
    assert rows["P/L"][8]["text"] == "— amostra insuficiente (3)"
    assert rows["P/L"][8]["bg"] == ""
    # P/VPA: the corp-action guard refuses the verdict
    assert rows["P/VPA"][8]["text"] == "— evento na série"
    assert rows["P/VPA"][8]["bg"] == ""
    # the P/VPA Atual tooltip names the unadjusted series
    assert "NÃO ajustada" in rows["P/VPA"][1]["tooltip"]


def test_v2116_one_percentile_convention_with_quartiles():
    """[v2.1.6] deepseek 5 — the Percentil cell and the quartile columns
    read ONE convention (nearest-rank on n−1): a current value exactly
    at the p25 quartile reads 25,0º beside the "25º" column, not 24,6º.
    The top-of-history edge keeps 100,0."""
    from skills.cvm.historical.modes.summary import compute_summary
    # 8 equally spaced values; a current at the p25 rank
    series = [{"date": f"2026-01-{i:02d}", "pe": float(i)}
              for i in range(1, 9)]

    class _S(SimpleNamespace):
        pass
    spec = _S(ratio_key="pe", per_share_key=None, allow_negative=False,
              name="pe", ratio_label="P/L", per_share_label=None)
    out = compute_summary(series, spec, allow_negative=False)
    # current = 8 (the top) → 100.0 (the v2.1.5 edge keeps reading 100)
    assert out["percentile"] == 100.0
    # a mid-history value: pe=3 among [1..8] → the p25 quartile's own
    # rank (i/(n-1) = 2/7 ≈ 28,6º — the nearest-rank convention, ONE
    # with compute_quartiles; the old i/n read 25,0 ≠ the 25º column)
    mid = [dict(r) for r in series[:-1]]
    out2 = compute_summary(mid, spec, allow_negative=False)
    # 7 values [1..7], current 7 → top edge again
    assert out2["percentile"] == 100.0
    # 7 values, current 3: nearest-rank on n−1 → 2/6 = 33,3
    mid2 = [dict(r) for r in series[:7]]
    mid2[-1]["pe"] = 3.0
    out3 = compute_summary(mid2, spec, allow_negative=False)
    assert out3["percentile"] == pytest.approx(33.3, abs=0.15)
