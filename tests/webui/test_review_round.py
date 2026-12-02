"""tests/webui/test_review_round.py — the [v2.0.8] external-review round.

The four external LLM reviews (openai, deepseek, claude, minimax) of
commit 8acef8a (v2.0.7), answered in code. One test per fix, the
hand-computed numbers named inline. The JS-side fixes (the nav race,
the flight-gen guards, the sort parser, the setMonth/UTC chart range)
are pinned by test_static_assets/test_nav_polish string checks and
verified live in the browser; this file pins the PYTHON-side math and
payload contracts:

  - Selic/CDI annualization compounds (base 252), never d*252
  - the rolling 12m acumulado compounds AND requires 12 consecutive
    calendar months (a gap poisons the window, no silent bridging)
  - the poupança 12m line rides the same compounded basis as CDI
  - the dividend share-class rule reads the full suffix (3=ON,
    4-8=PN classes, 11=unit → highest-rate fallback)
  - future ex-dates stay OUT of the trailing 12M total
  - the annual YoY delta compares with the PREVIOUS calendar year
  - the portfolio price cache keys on the FULL (ticker, from, to)
  - the scaled ladder edges carry no float dust (0.1 at months=1)
  - a missing DDM series keeps its comparison-table column ("-")
"""

import pytest


# ── 1. the annualization compounding (openai P1) ────────────────────────────

def test_annualize_compounds_base_252():
    """]0.05% a.d. → ~13.42% a.a. compounded, NOT the 12.60% simple d*252."""
    from webui.services.macro import _annualize
    assert _annualize(None) is None
    assert _annualize(0.0) == pytest.approx(0.0)
    # ((1 + 0.0005)^252 - 1) * 100 ≈ 13.4255%
    assert _annualize(0.05) == pytest.approx(13.4255, abs=1e-3)
    assert _annualize(0.05) > 0.05 * 252.0   # strictly above the simple take


def test_skill_annualize_rate_matches_the_service():
    from skills.bcb.macro.helpers import annualize_rate
    from webui.services.macro import _annualize
    assert annualize_rate(0.04) == _annualize(0.04)


# ── 2. the rolling 12m: compounded + consecutive months (openai P1/P2) ────

def test_rolling_12m_compounds():
    """Twelve months of 0.5% → 6.17% compounded (a plain sum read 6.00)."""
    from webui.services.macro import _rolling_12m
    monthly = [{"ref_date": f"2025-{m:02d}", "value": 0.5}
               for m in range(1, 13)]
    out = _rolling_12m(monthly)
    assert out[10]["acum_12m"] is None            # 11 months only
    assert out[11]["acum_12m"] == pytest.approx(6.1678, abs=1e-3)


def test_rolling_12m_gap_poisons_the_window():
    """12 AVAILABLE observations spanning 13 calendar months (a missing
    month) are NOT a 12-month window — no silent bridging."""
    from webui.services.macro import _rolling_12m
    monthly = ([{"ref_date": f"2024-{m:02d}", "value": 0.5}
                for m in range(1, 13)]
               + [{"ref_date": f"2025-{m:02d}", "value": 0.5}
                  for m in (2, 3, 4, 5)])          # 2025-01 is missing
    out = _rolling_12m(monthly)
    assert out[-1]["acum_12m"] is None


def test_skill_accumulate_12m_compounds_and_guards_gaps():
    from skills.bcb.macro.helpers import accumulate_12m
    ok = [{"ref_date": f"2025-{m:02d}", "value": 0.5} for m in range(1, 13)]
    assert accumulate_12m(ok)[-1]["acum_12m"] == pytest.approx(6.1678, abs=1e-3)
    gapped = ([{"ref_date": f"2024-{m:02d}", "value": 0.5}
               for m in range(1, 13)]
              + [{"ref_date": "2025-03", "value": 0.5}])  # 2025-01/02 missing
    assert accumulate_12m(gapped)[-1]["acum_12m"] is None


# ── 3. the poupança one-basis fix (3 of the 4 reviews) ─────────────────────

def test_poup_12m_compounds_from_monthly_yields():
    """Flat 0.5%/month × 12 → 6.17% compounded — the same basis the CDI
    line uses (the source's summed field stays on the labeled KPI)."""
    from webui.services.poupanca import _poup_12m
    obs = [{"ref_date": f"2025-{m:02d}", "month_value": 0.5}
           for m in range(1, 13)]
    assert _poup_12m(obs) == {"2025-12": pytest.approx(6.1678, abs=1e-3)}
    # a None month (the fixture's jul gap) poisons every window over it
    obs[6]["month_value"] = None
    assert _poup_12m(obs) == {}


def test_cdi_12m_requires_consecutive_months():
    from webui.services.poupanca import _cdi_12m
    obs = ([{"ref_date": f"2024-{m:02d}", "month_value": 12.0}
            for m in range(1, 13)]
           + [{"ref_date": f"2025-{m:02d}", "month_value": 12.0}
              for m in (2, 3)])                     # 2025-01 missing
    out = _cdi_12m(obs)
    # the window ENDING at 2024-12 is intact and still reads
    assert out["2024-12"] == pytest.approx(12.0, abs=1e-9)
    # every window spanning the missing 2025-01 is poisoned (2025-02/03)
    assert "2025-02" not in out and "2025-03" not in out


# ── 4. the dividend share-class rule (openai P1) ───────────────────────────

def _cls_rows():
    """Two class rows with different rates + a highest-rate tail (the
    ISIN marker sits at slice [9:11] of the 12-char code)."""
    return [
        {"isin_code": "BRXXXXACNOR1", "rate": 1.00},    # [9:11] = OR
        {"isin_code": "BRXXXXACNPR1", "rate": 2.00},    # [9:11] = PR
        {"isin_code": "BRXXXXACNZZ1", "rate": 3.00},    # unmatched marker
    ]


def test_pick_class_row_reads_the_full_suffix():
    from webui.services.proventos import ProventosService
    rows = _cls_rows()
    # 3 = ON → the OR row
    assert ProventosService._pick_class_row(rows, "PETR3") is rows[0]
    # 4-8 = PN classes A-D → the PR row (7 included: PNC is preferred)
    for suffix in ("4", "5", "6", "7", "8"):
        assert ProventosService._pick_class_row(
            rows, f"TEST{suffix}") is rows[1], suffix
    # 11 = UNIT → the documented highest-rate fallback, never ON
    assert ProventosService._pick_class_row(rows, "BBSE11") is rows[2]
    # no digit → fallback
    assert ProventosService._pick_class_row(rows, "TEST") is rows[2]


def test_cvm_engine_pick_class_row_matches_the_proventos_rule():
    from skills.cvm.calculations.engines.dividends import _pick_class_row
    rows = _cls_rows()
    assert _pick_class_row(rows, "PETR3") is rows[0]
    assert _pick_class_row(rows, "KLBN7") is rows[1]      # PNC — was ON
    assert _pick_class_row(rows, "PETR11") is rows[2]      # unit — was ON


# ── 5. the TTM window is bounded BOTH ways (openai P1) ─────────────────────

def test_ttm_excludes_future_ex_dates():
    """A dividend announced with a FUTURE ex-date stays out of the
    trailing 12M total (the old filter had only a lower bound)."""
    from datetime import date, timedelta
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    today = date.today()

    def _ev(ex_date, rate):
        return {"ex_date": ex_date, "pay_date": ex_date,
                "approved_on": ex_date, "event_date": ex_date,
                "year": int(ex_date[:4]), "type": "Dividendo",
                "type_key": "div", "rate": rate, "rate_color": None,
                "yield_ex": None, "yield_color": None, "related_to": "",
                "remarks": "", "classes": [], "future": False}

    events = [
        _ev((today - timedelta(days=100)).isoformat(), 0.10),   # in window
        _ev((today - timedelta(days=400)).isoformat(), 9.99),   # out: too old
        _ev((today + timedelta(days=30)).isoformat(), 5.00),    # out: FUTURE
    ]
    import time as _t
    svc._events_cache["TEST4"] = (_t.monotonic(), events)
    res = svc.overview("TEST4")
    by_label = {k["label"]: k for k in res["kpis"]}
    # 0.10 only — the future 5.00 never enters the trailing total
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 0,10"
    # the renamed card's tooltip says the date convention it uses
    assert "data-ex" in by_label["Proventos 12M (data-ex)"]["tooltip"]


# ── 6. the annual YoY compares with the PREVIOUS calendar year (openai P1) ─

def test_anual_yoy_compares_with_the_previous_calendar_year():
    """2025 (2,00) vs 2024 (1,00) → +100% — the old code compared 2025
    with the NEWER 2026 and printed -33%."""
    from datetime import date
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    year = date.today().year + 1                      # a "future" 3rd year

    def _ev(ex_date, rate):
        return {"ex_date": ex_date, "pay_date": ex_date,
                "approved_on": ex_date, "event_date": ex_date,
                "year": int(ex_date[:4]), "type": "Dividendo",
                "type_key": "div", "rate": rate, "rate_color": None,
                "yield_ex": None, "yield_color": None, "related_to": "",
                "remarks": "", "classes": [], "future": False}

    events = [
        _ev(f"{year - 2}-06-01", 1.00),
        _ev(f"{year - 1}-06-01", 2.00),
        _ev(f"{year}-06-01", 3.00),
    ]
    import time as _t
    svc._events_cache["TEST4"] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    res = svc.anual("TEST4")
    tbl = res["sections"][0]
    by_year = {r[0]: r for r in tbl["rows"]}
    # newest first, delta vs the PREVIOUS calendar year (3.00 vs 2.00
    # → 50%; 2.00 vs 1.00 → 100% — the old code read −33%/+100% the
    # other way around, comparing with the NEWER year)
    assert by_year[str(year)][6] == "50,00%"
    assert by_year[str(year - 1)][6] == "100,00%"
    # the oldest year has no previous → "—"
    assert by_year[str(year - 2)][6] == "—"


# ── 7. the portfolio price cache keys on the full range (openai P1) ────────

def test_price_map_cache_keys_on_the_full_range(monkeypatch):
    """A second report holding the same ticker with an OLDER first
    transaction must not reuse the first report's truncated history
    (the old cache key was the ticker alone)."""
    import webui.services.portfolio_perf as pp

    calls = []

    def _series(ticker, date_from, date_to):
        calls.append((ticker, date_from, date_to))
        start = int(date_from[:4])
        end = int(date_to[:4])
        return [{"date": f"{y}-01-01", "close": float(y)}
                for y in range(start, end + 1)]

    import skills.cvm.calculations.engines.price as pe
    monkeypatch.setattr(pe, "price_series", _series)
    pp._px_cache.clear()

    d1, c1 = pp._price_map("PETR4", "2020-01-01", "2026-01-01")
    d2, c2 = pp._price_map("PETR4", "2024-01-01", "2026-01-01")
    assert len(d1) == 7 and len(d2) == 3      # each range its own history
    # a repeat of the FIRST range still hits the cache (one call per key)
    pp._price_map("PETR4", "2020-01-01", "2026-01-01")
    assert calls == [("PETR4", "2020-01-01", "2026-01-01"),
                     ("PETR4", "2024-01-01", "2026-01-01")]


# ── 8. the scaled ladder edges carry no float dust (claude) ────────────────

def test_scaled_edges_match_the_monthly_ladder_at_one_month():
    """0.1 at months=1 sits EXACTLY on the monthly edge — the float dust
    (1.2 * 1/12 = 0.09999…) used to push it one band off (claude's
    finding). The two sheets' COLORS differ by design ("notice there is
    difference between monthly and acumulated") — what must align is
    the RANGE: the edge lands in the SAME band of each ladder, never
    one band up."""
    from skills._colors.inflation import (
        inflation_acum_range_color, inflation_mes_range_color)
    m = inflation_mes_range_color(0.1)
    a = inflation_acum_range_color(0.1, 1)
    assert m["range"] == "0 ≤ X ≤ 0,1 — Quase zero"      # the monthly read
    assert a["range"] == m["range"]                        # aligned, not #5B7FDB
    # the same edge-alignment fix on the poupança ladder (0.25/0.5/0.75
    # were the three values the float dust pushed one band up). The two
    # ladders' edges differ BY DESIGN (the accumulated sheet's own), so
    # what must hold is the VERDICT word at each edge — never the next
    # band up.
    from skills._colors.poupanca import (
        poupanca_acum_range_color, poupanca_mes_range_color)
    for edge, verdict in ((0.25, "Muito baixo"), (0.5, "Normal"),
                          (0.75, "Cheia")):
        m = poupanca_mes_range_color(edge)["range"]
        a = poupanca_acum_range_color(edge, 1)["range"]
        assert m.split(" — ")[-1] == verdict, (edge, m)
        assert a.split(" — ")[-1] == verdict, (edge, a)


# ── 9. a missing DDM series keeps its comparison column (deepseek) ─────────

def test_missing_series_keeps_its_column():
    """Two of three indices loaded → the table still has THREE index
    columns (the missing one "-") and the description names it."""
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


# ── 10. the accent rides the shared whitelist (minimax) ─────────────────────

def test_settings_route_rejects_stray_accent_cookies(memory_root):
    """A webui_accent=chartreuse cookie must not leak into the settings
    payload (the old raw pass-through rendered an empty <select>)."""
    import webui.app as m
    from fastapi.testclient import TestClient
    client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
    r = client.get("/api/webui/settings",
                   cookies={"webui_accent": "chartreuse"})
    assert r.status_code == 200
    assert r.json()["values"]["ui.accent"] == "teal"
    # and the valid accents pass through
    r = client.get("/api/webui/settings", cookies={"webui_accent": "violet"})
    assert r.json()["values"]["ui.accent"] == "violet"
