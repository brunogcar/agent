"""tests/webui/test_ddm_series.py — the DDM/BCC series-math area.

[v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
per-round test files — one file per AREA): every series-math test the
three external-review rounds shipped (the v2.0.8 annualization/
rolling-12m fixes, the v2.0.9 DDM fetcher YTD-continuity fixes, the
v2.0.10 ytd_months/full_12m_window rules) now lives in its ONE topical
home, merged with the same area's future tests:

  - juros/macro annualization compounds on base 252 (never d*252)
  - the rolling 12m acumulado compounds AND demands 12 CONSECUTIVE
    calendar months (a gap poisons the window, no silent bridging)
  - the skill helper and the webui service agree (no forked numerics)
  - the poupança/CDI 12m lines ride the same compounded basis
  - a missing month inside a year NULLS the fetchers' acumulados
    (média no ano / acumulado no ano / the site's own acumulado)
  - ytd_months starts in JANUARY; full_12m_window spans EXACTLY 12
  - [v2.0.11] a month whose own observation failed to parse poisons
    the window too (dates alone are not continuity — openai 1.5)

Run:  python -m pytest tests/webui/test_ddm_series.py -v
"""
from __future__ import annotations

import pytest


# ── 1. the annualization compounds (the v2.0.8 round, openai P1) ────────────

def test_annualize_compounds_base_252():
    """0.05% a.d. → ~13.42% a.a. compounded, NOT the 12.60% simple d*252."""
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


# ── 2. the rolling 12m: compounded + consecutive months ────────────────────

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


# ── 3. the poupança/CDI 12m compounded basis ────────────────────────────────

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


# ── 4. the fetchers' YTD continuity (a gap nulls the acumulado) ─────────────

def test_juros_gap_nulls_the_media_no_ano():
    """A missing month inside the year: the média no ano is None (a
    bridged average never reads as a complete year-to-date)."""
    from data_sources.ddm.juros.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 1.0, "Mar": 1.0, "Abr": 1.0}}}
    # Fev missing → the chain breaks at Mar
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["media_no_ano"] == pytest.approx(1.0)
    assert by_ref["2026-03"]["media_no_ano"] is None   # the gap
    assert by_ref["2026-04"]["media_no_ano"] is None


def test_poupanca_gap_nulls_the_acumulado_no_ano():
    from data_sources.ddm.poupanca.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 0.5, "Mar": 0.6, "Abr": 0.6}}}
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["acumulado_no_ano"] == pytest.approx(0.5)
    assert by_ref["2026-03"]["acumulado_no_ano"] is None
    assert by_ref["2026-03"]["acumulado_12m"] is None


def test_inflation_gap_nulls_the_site_acumulado():
    """The SITE's year_acumulado bridges its own gaps — the fetcher
    validates what it parsed: a broken year chain nulls it."""
    import data_sources.ddm.inflation.fetcher as f
    html = (
        "<table><tr><td>Ano</td><td>Jan</td></tr>"
        "<tr><td>2026</td><td>0,5</td></tr></table>"
        "<table>"
        "<tr><td>Mes/Ano</td><td>Indice</td><td>Acum ano</td><td>Acum12m</td></tr>"
        # DESC: Abr (no Mar before it → Jan-Fev gap at Fev)
        "<tr><td>Abr/2026</td><td>0,40</td><td>2,00</td><td>5,00</td></tr>"
        "<tr><td>Fev/2026</td><td>0,30</td><td>0,80</td><td>4,00</td></tr>"
        "<tr><td>Jan/2026</td><td>0,50</td><td>0,50</td><td>3,00</td></tr>"
        "</table>")
    rows = f.parse_historical_table(html)
    by_ref = {r["ref_date"]: r for r in rows}
    # Jan's chain is fine; Fev's too (Jan→Fev consecutive); Abr's is NOT
    # (Fev→Abr skips Mar) — the site's 2,00 was a bridged YTD
    assert by_ref["2026-01"]["year_acumulado"] == pytest.approx(0.5)
    assert by_ref["2026-02"]["year_acumulado"] == pytest.approx(0.8)
    assert by_ref["2026-04"]["year_acumulado"] is None


# ── 5. the month-chain helpers (ytd/12m window rules) ────────────────────────

def test_consecutive_months_helper():
    from data_sources.ddm._parsers import consecutive_months, months_apart
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-12", "2027-01"])
    assert months_apart("2026-01", "2026-03") == 2
    assert months_apart("bad", "2026-03") is None


def test_ytd_months_and_full_12m_window():
    from data_sources.ddm._parsers import (
        consecutive_months, full_12m_window, ytd_months,
    )
    # consecutive_months keeps its own contract
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-02"])          # one element: "consecutive"
    # ytd: a February start is NOT a year-to-date (openai 1.8)
    assert not ytd_months(["2026-02", "2026-03"])
    assert ytd_months(["2026-01", "2026-02", "2026-03"])
    assert not ytd_months([])
    # 12m: EXACTLY twelve consecutive (openai 1.9)
    assert full_12m_window([f"2025-{m:02d}" for m in range(1, 13)])
    assert not full_12m_window(["2026-01", "2026-02"])          # partial
    assert not full_12m_window(                                  # 13 months
        [f"2025-{m:02d}" for m in range(1, 13)] + ["2026-01"])
    assert not full_12m_window(                                  # 12 with a gap
        ["2025-01", "2025-02", "2025-04"] + [f"2025-{m:02d}"
                                             for m in range(5, 14)])


# ── 6. [v2.0.11] a blank month value poisons the window (openai 1.5) ────────

def test_inflation_blank_month_value_nulls_the_windows():
    """A row whose month cell failed to PARSE (month_value None) still
    counted as a calendar month in the continuity check — the site's
    acumulado cells kept their numbers while a month of data was
    missing. The window refs now require the observation itself; a
    None month nulls its own row's acumulados and poisons every
    window over it."""
    import data_sources.ddm.inflation.fetcher as f
    html = (
        "<table><tr><td>Ano</td><td>Jan</td></tr>"
        "<tr><td>2026</td><td>0,5</td></tr></table>"
        "<table>"
        "<tr><td>Mes/Ano</td><td>Indice</td><td>Acum ano</td><td>Acum12m</td></tr>"
        # Mar's own monthly cell is BLANK (parse fails) — continuity by
        # DATES alone would still pass Jan→Fev→Mar→Abr.
        "<tr><td>Abr/2026</td><td>0,40</td><td>2,00</td><td>5,00</td></tr>"
        "<tr><td>Mar/2026</td><td></td><td>1,70</td><td>4,50</td></tr>"
        "<tr><td>Fev/2026</td><td>0,30</td><td>0,80</td><td>4,00</td></tr>"
        "<tr><td>Jan/2026</td><td>0,50</td><td>0,50</td><td>3,00</td></tr>"
        "</table>")
    rows = f.parse_historical_table(html)
    by_ref = {r["ref_date"]: r for r in rows}
    # Jan/Fev: their own observations are fine and their chains are
    assert by_ref["2026-01"]["year_acumulado"] == pytest.approx(0.5)
    assert by_ref["2026-02"]["year_acumulado"] == pytest.approx(0.8)
    # Mar's own row: no month value → no honest acumulado of any kind
    assert by_ref["2026-03"]["month_value"] is None
    assert by_ref["2026-03"]["year_acumulado"] is None
    assert by_ref["2026-03"]["acumulado_12m"] is None
    # Abr: the YTD chain can no longer span the blank Mar (the window
    # refs exclude it — dates alone are not continuity)
    assert by_ref["2026-04"]["year_acumulado"] is None
