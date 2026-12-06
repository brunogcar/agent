"""tests/webui/test_correlacao.py — the Ferramentas → Correlação service.

[v2.1.8] openai's Priority-1 ask ("there is no dedicated
test_correlacao.py in the reviewed commit — I would create one before
considering Correlação production-ready") + the correctness pass the
round shipped (every reviewer's top finding rode this file):

  - THE MONTH-END CLOSE under the query engine's DESC rows (deepseek 2,
    mistral 1, openai 1.1, claude 4 — all four): the old last-wins
    overwrite kept the month's FIRST trading day; the rows now sort
    ASCENDING first, so the LAST row of each month wins.
  - THE CALENDAR GAP (claude 4): adjacent months in the list used to
    pair even when a paper skipped a month (a February without prints
    made March a two-month return) — a return now only pairs calendar-
    consecutive months.
  - THE ≥2× CORP-ACTION GUARD (mistral 2, claude 4): a desdobramento
    used to read as a −90% month and drag every Pearson cell of that
    asset's row; the transition month drops (and the payload discloses).
  - ONE TICKER IS ENOUGH (the user's ask: "we can start with just 1,
    up to 4") — the macro columns are the point.
  - THE ORDER-INVARIANT CACHE KEY (claude 6) and the truly-5-years 5A
    window (deepseek 3.1).
  - THE SIGNIFICANCE CUE (claude 5): a cell with |r| under 2/√n carries
    sig=False (the client mutes it — noise wearing a number).

Run:  python -m pytest tests/webui/test_correlacao.py -v
"""
from __future__ import annotations

import pytest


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
