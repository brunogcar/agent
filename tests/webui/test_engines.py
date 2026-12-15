"""tests/webui/test_engines.py — the data engines under the webui:
the cotahist query engine (quotes_for + the 52w window), the
five-source live-quotes chain (parallel fetches, the negative cache
— no network), the sync-honesty registry + the BDRx seed universe,
and the db_source contract (WEBUI_DB_SOURCE / WEBUI_DB_URL).

[v2.1.12.1 manifest] absorbed: test_quotes_engine.py +
test_live_quotes.py + test_sync.py + test_db_source.py (whole files)
+ test_v2110_round.py::TestBdrxSeed.

Run:  python -m pytest tests/webui/test_engines.py -v"""

from __future__ import annotations

from data_sources._base.catalog import DB_SOURCE_EXTERNAL, DB_SOURCE_FILE, data_file, db_source, db_url_masked, resolve_data_root
from data_sources.b3.cotahist.query_engine import quotes_for, recent_sessions
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
import data_sources.quotes.live as live
import httpx
import logging
import os
import pytest
import re
import sqlite3
import time

from tests.webui.conftest import REPO, TEST, _bridge, cotahist_db


# ══════════════════════════════════════════════════════════════════════════
# FROM test_quotes_engine.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_quotes_engine.py — the COTAHIST quotes query-engine
# area (data_sources.b3.cotahist.query_engine).
#
# The v1.28.3 engine reads the two surfaces the Painel's ticker cards
# and the ⭐ observados table consume:
#
# 1. QUOTES_FOR — the day range: the quote's OWN last-session high/low
# rides the row (the observados' Mín/Máx (dia) columns), the
# prev-close join stays anchored, NULL high/low degrade to None
# (never a fake 0.0), and the share-like universe (ETF/FII/BDR
# included, fractional market out) is unchanged.
# 2. SERIES_52W — the ticker cards' chart series: the window anchors on
# the DB's OWN latest refdate, the series is date-ASC, resampled to
# ≤40 points with the LAST close always kept (the price tag's
# anchor), absent symbols simply missing.
#
# Run:  python -m pytest tests/webui/test_quotes_engine.py -v
# ══════════════════════════════════════════════════════════════════════════

# Import query_engine AT COLLECTION TIME, before any fixture patches
# catalog.connect: query_engine binds `connect` at ITS import, so a
# first import inside a fixture-patched test would freeze that test's
# mock_connect (a closure over ONE tmp db) into the module forever —
# every later test would silently read the first test's database. (The
# former test_v128_3_scheme.py dodged this by accident — home.py
# imported query_engine long before its TestSeries52w ran; now both
# classes share this ONE collection-time import.)


def _seed(db, rows):
    """rows: (refdate, symbol, bdi, close, high, low[, market_type])."""
    import sqlite3 as s3
    conn = s3.connect(str(db))
    for r in rows:
        mt = r[6] if len(r) > 6 else 10
        conn.execute(
            "INSERT INTO cotahist (refdate, symbol, corp_name, bdi_code,"
            " market_type, close, high, low, volume, trade_count,"
            " _ingested_at) VALUES (?, ?, 'X', ?, ?, ?, ?, ?, 1000, 100,"
            " 'x')", (r[0], r[1], r[2], mt, r[3], r[4], r[5]))
    conn.commit()
    conn.close()


# ── 1. quotes_for() ships the session high/low ───────────────────────────────

class TestQuotesDayRange:
    """The ⭐ observados' Mín/Máx (dia) columns — the quote's OWN
    last-session high/low, riding the same quotes_for() row the
    valuation has always read."""

    def test_day_high_low_ride_the_quote(self, cotahist_db):
        _seed(cotahist_db, [
            ("2026-11-19", "PETR4", 2, 40.38, 40.50, 40.10),
            ("2026-11-20", "PETR4", 2, 39.00, 40.20, 38.10),
        ])
        res = quotes_for(["PETR4"])
        assert res["status"] == "ok"
        row = res["symbols"][0]
        assert row["close"] == 39.00
        assert row["day_high"] == 40.20          # the OWN session's high
        assert row["day_low"] == 38.10           # the OWN session's low
        # the prev-close join still anchors the variation (regression:
        # the SELECT grew two columns, the join must not have moved)
        assert row["prev_close"] == 40.38
        assert round(row["variation_pct"], 2) == round(
            (39.00 / 40.38 - 1) * 100, 2)

    def test_null_high_low_degrades_to_none(self, cotahist_db):
        """The fixture shape (no high/low columns filled) — None, and
        the client renders "—" (never a fake 0.0)."""
        _seed(cotahist_db, [
            ("2026-11-19", "PETR4", 2, 40.38, None, None),
            ("2026-11-20", "PETR4", 2, 39.00, None, None),
        ])
        row = quotes_for(["PETR4"])["symbols"][0]
        assert row["day_high"] is None
        assert row["day_low"] is None

    def test_share_like_universe_unchanged(self, cotahist_db):
        """The day range rides every share-like quote (ETF/FII/BDR
        included) and the fractional market stays out — the day-range
        columns must not have rescoped the universe."""
        _seed(cotahist_db, [
            ("2026-11-20", "PETR4", 2, 39.00, 40.20, 38.10),
            ("2026-11-20", "BOVA11", 14, 129.00, 130.00, 128.00),
            ("2026-11-20", "AAPL34", 34, 25.40, 25.60, 25.30),
            ("2026-11-20", "PETR4", 96, 90.00, 91.00, 89.00, 70),
        ])
        by_tk = {s["ticker"]: s for s in
                 quotes_for(["PETR4", "BOVA11", "AAPL34"])["symbols"]}
        assert by_tk["PETR4"]["day_high"] == 40.20     # not the 91.00 print
        assert by_tk["BOVA11"]["day_high"] == 130.00
        assert by_tk["AAPL34"]["day_low"] == 25.30


# ── 2. series_52w — the ticker cards' spark ──────────────────────────────────

class TestSeries52w:
    """series_52w() — the ticker cards' chart series (and Var. (52)'s
    source in the observados table)."""

    def _seed(self, db, rows):
        """rows: (refdate, symbol, bdi, close[, market_type])"""
        import sqlite3 as s3
        conn = s3.connect(str(db))
        for r in rows:
            mt = r[4] if len(r) > 4 else 10
            conn.execute(
                "INSERT INTO cotahist (refdate, symbol, corp_name, bdi_code,"
                " market_type, close, volume, trade_count,"
                " _ingested_at) VALUES (?, ?, 'X', ?, ?, ?, 1000, 100,"
                " 'x')", (r[0], r[1], r[2], mt, r[3]))
        conn.commit()
        conn.close()

    def test_window_anchor_and_order(self, cotahist_db):
        """The window anchors on the DB's OWN latest refdate; the series
        is date-ASC and ends on the last in-window close."""
        self._seed(cotahist_db, [
            ("2025-06-10", "PETR4", 2, 99.0),     # ~17 months old — OUT
            ("2025-11-19", "PETR4", 2, 98.0),     # 1d before cutoff — OUT
            ("2026-10-15", "PETR4", 2, 31.0),
            ("2026-11-20", "PETR4", 2, 39.0),
            ("2026-11-18", "PETR4", 2, 35.0),
        ])
        from data_sources.b3.cotahist.query_engine import series_52w
        res = series_52w(["PETR4"])
        assert res["status"] == "ok"
        assert res["ref_date"] == "2026-11-20"
        assert res["window_from"] == "2025-11-20"
        row = res["symbols"][0]
        assert row["points"] == [31.0, 35.0, 39.0]   # ASC, last = latest
        assert row["last"] == 39.0

    def test_resample_caps_at_40_and_keeps_the_last(self, cotahist_db):
        """A full year of dailies (~250) resamples to ≤40 points and the
        LAST close is always kept — it is the price tag's anchor."""
        import datetime as dt
        base = dt.date(2026, 11, 20)
        rows = [((base - dt.timedelta(days=7 * i)).isoformat(),
                 "PETR4", 2, 30.0 + i) for i in range(0, 53)]  # ~1y weekly
        self._seed(cotahist_db, rows)
        from data_sources.b3.cotahist.query_engine import series_52w
        res = series_52w(["PETR4"])
        pts = res["symbols"][0]["points"]
        assert len(pts) <= 40
        assert pts[0] == 82.0            # the oldest in-window close
        assert pts[-1] == 30.0           # the latest close — always kept

    def test_universe_and_absent_symbols(self, cotahist_db):
        """Fractional duplicates stay out; share-like BDIs ride; absent
        symbols are simply missing (the caller degrades per-ticker)."""
        self._seed(cotahist_db, [
            ("2026-11-20", "PETR4", 2, 39.0),
            ("2026-11-20", "PETR4", 96, 90.0, 70),     # fractional — OUT
            ("2026-11-20", "BOVA11", 14, 129.0),       # ETF — IN
        ])
        from data_sources.b3.cotahist.query_engine import series_52w
        res = series_52w(["PETR4", "BOVA11", "ZZZZ99"])
        by_tk = {s["ticker"]: s for s in res["symbols"]}
        assert by_tk["PETR4"]["points"] == [39.0]      # not the 90.0 print
        assert by_tk["BOVA11"]["points"] == [129.0]
        assert "ZZZZ99" not in by_tk


# ── 5. [v2.0.18] quotes_for() ships the session OPEN ────────────────────────

def test_open_rides_the_quote(cotahist_db):
    """The ⭐ observados' Abertura column — the own session's first
    traded price, riding the same quotes_for() row (NULL open degrades
    to None → "—", never a fake 0.0)."""
    import sqlite3 as s3
    conn = s3.connect(str(cotahist_db))
    for ref, close, opn in (("2026-11-19", 40.38, 40.00),
                            ("2026-11-20", 39.00, 39.90)):
        conn.execute(
            "INSERT INTO cotahist (refdate, symbol, corp_name, bdi_code,"
            " market_type, close, high, low, open, volume, trade_count,"
            " _ingested_at) VALUES (?, 'PETR4', 'X', 2, 10, ?, 40.20,"
            " 38.10, ?, 1000, 100, 'x')", (ref, close, opn))
    conn.commit()
    conn.close()
    row = quotes_for(["PETR4"])["symbols"][0]
    assert row["open"] == 39.90                    # the OWN session's open
    assert row["close"] == 39.00
    assert row["prev_close"] == 40.38
    # NULL open degrades to None (the client renders "—")
    conn = s3.connect(str(cotahist_db))
    conn.execute(
        "UPDATE cotahist SET open = NULL WHERE refdate = '2026-11-20'")
    conn.commit()
    conn.close()
    row = quotes_for(["PETR4"])["symbols"][0]
    assert row["open"] is None



# ══════════════════════════════════════════════════════════════════════════
# FROM test_live_quotes.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_live_quotes.py — the LIVE quote chain's own tests.
#
# [v2.0.19] The round that made the chain real: FIVE sources (Yahoo with a
# cookie bootstrap + bar-based prev close, TradingView batch, Binance,
# Stooq, brapi), parallel per-key fetches inside a deadline, a negative
# cache, per-failure warning logs — the v2.0.18 chain had NO direct tests
# (openai's coverage note: test_home stubs _live_quotes, so the chain
# itself was never exercised). These tests stub each SOURCE (no network)
# and pin the contracts that matter.
# ══════════════════════════════════════════════════════════════════════════

# ── the source stubs — (row | None, error | None) per symbol ────────────────

def _row(value, prev, source="stub"):
    return {"value": value, "prev_close": prev,
            "source": source, "as_of": None}


def test_chain_first_source_wins(monkeypatch):
    """Yahoo first: a key Yahoo answers never touches TradingView."""
    calls = {"tv": 0}

    def fake_yahoo(sym):
        return _row(100.0, 98.0, "yahoo"), None

    def fake_tv(syms):
        calls["tv"] += 1
        return {}, None

    monkeypatch.setattr(live, "_yahoo", fake_yahoo)
    monkeypatch.setattr(live, "_tradingview_batch", fake_tv)
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov"])
    assert res["missing"] == []
    q = res["quotes"][0]
    assert q["value"] == 100.0 and q["source"] == "yahoo"
    # the batch only runs for keys that need it — none did
    assert calls["tv"] == 0


def test_chain_falls_through_to_tradingview(monkeypatch):
    """A dead Yahoo degrades to the TradingView batch answer."""
    monkeypatch.setattr(live, "_yahoo",
                        lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(
        live, "_tradingview_batch",
        lambda syms: ({"BMFBOVESPA:IBOV": _row(170.0, 168.0, "tradingview")},
                      None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov"])
    assert res["missing"] == []
    q = res["quotes"][0]
    assert q["source"] == "tradingview"
    assert q["value"] == 170.0
    assert q["variation_pct"] is not None


def test_binance_serves_crypto_when_others_dead(monkeypatch):
    """BTC: Yahoo dead + TradingView dead → Binance answers."""
    monkeypatch.setattr(live, "_yahoo", lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(live, "_tradingview_batch",
                        lambda syms: ({}, "HTTPError: boom"))
    monkeypatch.setattr(
        live, "_binance",
        lambda sym: ({"value": 50000.0, "prev_close": 48000.0,
                     "source": "binance", "as_of": None}, None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["btc"])
    assert res["missing"] == []
    assert res["quotes"][0]["source"] == "binance"


def test_one_missing_key_never_poisons_the_others(monkeypatch):
    """A key the whole chain misses degrades per-key; its neighbors ride."""
    monkeypatch.setattr(live, "_yahoo",
                        lambda sym: ((_row(1.0, 1.0, "yahoo"), None)
                                     if sym == "^BVSP" else (None, "x")))
    monkeypatch.setattr(live, "_tradingview_batch",
                        lambda syms: ({}, None))
    monkeypatch.setattr(live, "_binance",
                        lambda sym: (None, "nope"))
    monkeypatch.setattr(live, "_stooq",
                        lambda sym: (None, "interstitial"))
    monkeypatch.setattr(live, "_brapi",
                        lambda sym: (None, None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov", "btc"])
    assert res["missing"] == ["btc"]
    assert [q["key"] for q in res["quotes"]] == ["ibov"]


def test_negative_cache_short_circuits_the_dead_chain(monkeypatch):
    """A failed key is negative-cached: the second call does NOT refetch
    (the source stub counts calls — the v2.0.18 chain re-walked every
    provider timeout on every refresh, the 90s stall of openai P1)."""
    calls = {"n": 0}

    def dead_tv(syms):
        calls["n"] += 1
        return {}, "HTTPError: dead"

    monkeypatch.setattr(live, "_yahoo", lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(live, "_tradingview_batch", dead_tv)
    monkeypatch.setattr(live, "_binance", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_stooq", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_brapi", lambda sym: (None, None))
    live._cache.clear()
    live._neg.clear()

    r1 = live.quotes(["eth"])
    assert r1["missing"] == ["eth"]
    n_after_first = calls["n"]
    assert n_after_first == 1

    # TTL-expired positive cache miss + NEGATIVE cache hit → no network
    r2 = live.quotes(["eth"])
    assert r2["missing"] == ["eth"]
    assert calls["n"] == n_after_first


def test_successful_fallback_retires_its_negative_stamp(monkeypatch):
    """[v2.2.2.0] openai M2 (on the .18 round) — a successful
    TradingView fallback must RETIRE the negative stamp its earlier
    miss left. iron has NO Yahoo symbol and soy rides a dead Yahoo:
    both answer through the TV batch, but the .18 publication left
    ``_neg[key]`` stamped BESIDE the fresh ``_cache[key]`` row — once
    the positive TTL (60s) expired, the still-fresh negative TTL
    (120s) held the miss and quotes() reported the key MISSING for
    the gap even though its fallback source answers."""
    calls = {"tv": 0}

    def tv_ok(syms):
        calls["tv"] += 1
        return {s: _row(100.0, 98.0, "tradingview") for s in syms}, None

    monkeypatch.setattr(live, "_yahoo", lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(live, "_tradingview_batch", tv_ok)
    live._cache.clear()
    live._neg.clear()

    # iron: phase 1 misses by CONSTRUCTION (no Yahoo symbol — the
    # no-symbol diag path); soy: phase 1 misses by FAILURE — both
    # succeed through the batch
    r1 = live.quotes(["iron", "soy"])
    assert r1["missing"] == []
    assert [q["key"] for q in r1["quotes"]] == ["iron", "soy"]
    # THE FIX'S OWN PIN: the publication retired both negative stamps
    # (the .18 bug left them stamped beside the fresh rows)
    assert "iron" not in live._neg and "soy" not in live._neg

    # THE OBSERVABLE GAP openai described: age the POSITIVE stamps past
    # the 60s TTL while the .18-era negative stamps would still be
    # fresh — the retry must actually happen (never "missing")
    for k in ("iron", "soy"):
        t, row = live._cache[k]
        live._cache[k] = (t - live._TTL_SECONDS - 1.0, row)
    r2 = live.quotes(["iron", "soy"])
    assert r2["missing"] == []
    assert calls["tv"] >= 2    # the batch re-ran (the .18 code skipped it)

    # the late-straggler half of the same race is BEHAVIORAL now
    # ([v2.2.2.1] openai's coverage note answered: the .2.0 round could
    # only pin the race by source text — "do not prove the race is
    # handled" — the publication decision lives at module level and this
    # test drives the exact completion order: a successful TV fallback
    # lands FIRST, the straggler Yahoo failure lands SECOND, and the
    # fresh row must stay unpoisoned; at the EXACT TTL boundary the
    # comparison is strict (`< ttl`), so elapsed == ttl already lets the
    # failure stamp its miss)
    live._publish("iron", ({"key": "iron", "price": 1.0}, []), ttl=60.0)
    assert "iron" in live._cache and "iron" not in live._neg
    # the LATE failure — the fresh row already won this key's chain
    live._publish("iron", (None, ["yahoo failed: HTTP 429"]), ttl=60.0)
    assert "iron" in live._cache and "iron" not in live._neg
    # the EXACT boundary: age the stamp to elapsed == ttl → NOT fresh
    t, row = live._cache["iron"]
    live._cache["iron"] = (t - 60.0, row)
    live._publish("iron", (None, ["yahoo failed: HTTP 429"]), ttl=60.0)
    assert "iron" in live._neg               # the miss may stamp now
    assert live._cache["iron"][0] == t - 60.0  # the row itself never erased


def test_positive_cache_serves_the_second_call(monkeypatch):
    """A successful key is cached: the second call does not refetch."""
    calls = {"n": 0}

    def ok(sym):
        calls["n"] += 1
        return _row(10.0, 9.0, "yahoo"), None

    monkeypatch.setattr(live, "_yahoo", ok)
    live._cache.clear()
    live._neg.clear()
    live.quotes(["sp500"])
    live.quotes(["sp500"])
    assert calls["n"] == 1


def test_decimals_and_unit_ride_the_catalog(monkeypatch):
    """mistral J-S1: the per-key decimals/unit catalog stamps every row."""
    monkeypatch.setattr(live, "_yahoo",
                        lambda sym: (_row(1234.5, 1230.0, "yahoo"), None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov", "gold", "dxy"])
    by_key = {q["key"]: q for q in res["quotes"]}
    assert by_key["ibov"]["decimals"] == 0
    assert by_key["ibov"]["unit"] == "pts"
    assert by_key["gold"]["decimals"] == 2
    assert by_key["gold"]["unit"] == "usd"
    assert by_key["dxy"]["unit"] == ""


def test_brent_has_no_tradingview_symbol(monkeypatch):
    """Brent rides Yahoo + Stooq only (the scanner has no BRN1!); the
    chain with every OTHER source dead still tries stooq for it."""
    calls = {"stooq": []}

    def dead_tv(syms):
        # Brent must NOT be in the batch — it has no tv symbol
        assert all("BZ" not in s for s in syms)
        return {}, None

    def fake_stooq(sym):
        calls["stooq"].append(sym)
        return _row(90.11, 95.33, "stooq"), None

    monkeypatch.setattr(live, "_yahoo", lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(live, "_tradingview_batch", dead_tv)
    monkeypatch.setattr(live, "_stooq", fake_stooq)
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["brent"])
    assert res["missing"] == []
    assert res["quotes"][0]["source"] == "stooq"
    assert calls["stooq"] == ["cb.f"]


def test_all_dead_degrades_with_missing_and_logs(monkeypatch, capsys):
    """The all-providers-down path: every key rides ``missing`` (never
    raises), and the failure LOGS (the user's ask: "we should log those
    errors") — a [webui] live-quotes line on stdout."""
    monkeypatch.setattr(live, "_yahoo", lambda sym: (None, "HTTP 429"))
    monkeypatch.setattr(live, "_tradingview_batch",
                        lambda syms: ({}, "HTTPError: boom"))
    monkeypatch.setattr(live, "_binance", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_stooq", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_brapi", lambda sym: (None, None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov", "btc"])
    assert sorted(res["missing"]) == ["btc", "ibov"]
    assert res["quotes"] == []
    out = capsys.readouterr().out
    assert "[webui] live-quotes:" in out
    assert "IBOV" in out and "falharam" in out


def test_yahoo_prev_close_prefers_the_second_to_last_bar():
    """claude 3 — the honest yesterday: the bar-based prev close beats
    meta.chartPreviousClose (the ~5-session move) when bars exist."""
    import json as _json
    import urllib.request as _ur

    body = _json.dumps({
        "chart": {"result": [{
            "meta": {"regularMarketPrice": 7405.98,
                     "chartPreviousClose": 7182.78,
                     "regularMarketTime": 1796300000},
            "indicators": {"quote": [{"close": [7182.78, 7350.0,
                                                7401.26, 7405.98]}]},
        }]}}).encode()

    class _Resp:
        def __init__(self, body): self._b = body
        def read(self): return self._b
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class _Op:
        def addheaders(self): pass
        def open(self, url, timeout=None): return _Resp(body)

    monkeypatch_opener = _Op()
    live._yahoo_state["opener"] = monkeypatch_opener
    live._yahoo_state["boot"] = live.time.monotonic()
    live._cache.clear()
    live._neg.clear()
    row, err = live._yahoo("^GSPC")
    assert err is None and row is not None
    # the SECOND-TO-LAST bar (7401.26), NOT chartPreviousClose (7182.78)
    assert row["prev_close"] == 7401.26
    assert row["value"] == 7405.98


def test_worker_exception_degrades_not_raises(monkeypatch):
    """[v2.0.20] deepseek 1 — the "Never raises" contract: an unexpected
    worker exception (a malformed row, a MemoryError) degrades the key
    as a miss with the exception's name on the diag instead of blanking
    the whole macro row."""
    def boom(sym):
        raise RuntimeError("worker blew up")

    monkeypatch.setattr(live, "_yahoo", boom)
    monkeypatch.setattr(live, "_tradingview_batch",
                        lambda syms: ({}, None))
    monkeypatch.setattr(live, "_binance", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_stooq", lambda sym: (None, "x"))
    monkeypatch.setattr(live, "_brapi", lambda sym: (None, None))
    live._cache.clear()
    live._neg.clear()
    res = live.quotes(["ibov", "btc"])
    assert sorted(res["missing"]) == ["btc", "ibov"]
    assert res["quotes"] == []


def test_second_phase_gets_the_deadline_remainder(monkeypatch):
    """[v2.0.20] openai 1 + mistral K-O1 — ONE whole-call budget: the
    first phase burning the whole budget (a stalled Yahoo) leaves NO
    fresh allowance for the tail (the TradingView batch is skipped with
    the honest log line; the tail marks its keys prazo-esgotado). The old
    code granted each _parallel() its own fresh 15s.

    [v2.1.13] THE SPEED FIX: the test used to burn the REAL 15s budget
    with a literal sleep(15.5) — the single slowest test in the suite
    (the user's ask: tests taking really long are not necessary). The
    budget logic is deadline-agnostic: a 0.25s monkeypatched deadline
    + a 0.4s stall exercises the identical remainder arithmetic.
    """
    import time as _time

    monkeypatch.setattr(live, "_DEADLINE", 0.25)

    def stall_yahoo(sym):
        # burn the WHOLE budget in phase 1 (sleeps past the deadline)
        _time.sleep(0.40)
        return None, "stalled"

    live._cache.clear()
    live._neg.clear()
    monkeypatch.setattr(live, "_yahoo", stall_yahoo)
    monkeypatch.setattr(live, "_tradingview_batch",
                        lambda syms: ({"BMFBOVESPA:IBOV":
                                       _row(1.0, 1.0, "tv")}, None))
    monkeypatch.setattr(live, "_binance",
                        lambda sym: ({"value": 2.0, "prev_close": 2.0,
                                     "source": "binance",
                                     "as_of": None}, None))
    start = _time.monotonic()
    res = live.quotes(["ibov", "btc"])
    took = _time.monotonic() - start
    # the CALL returns near its own budget — not 2× the budget (the old
    # bug granted phase 2 a fresh allowance)
    assert took < 2 * live._DEADLINE, took
    # the tail keys degrade (prazo-esgotado), never a fresh 4s call
    assert res["status"] == "ok"
    assert "ibov" in res["missing"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_sync.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_sync.py — the sync-honesty area (the sync_guard
# registry, the bridge sync engine and the engines' desc fallbacks).
#
# The v1.28.6 round + its [fix 1] engine-fallback pins:
#
# 1. SYNC HONESTY — the sync_guard registry passes verbose=True to the
# CVM engines ([itr] lines in the drawer + terminal), a 'partial'
# engine result (year downloads failed) surfaces as a FAILED job (not
# 'concluída' over an empty DB), an honestly-ok one still reports ok.
# 2. NO BRAPI — the 401-noise ^BVSP call is gone: no brapi import in
# the beta engine (the local COTAHIST proxy is THE source) and no
# brapi import left anywhere in live code (the package + docs were
# deleted).
# 3. THE BRIDGE FCA FAST PATH — a ticker resolved via FCA (local, no
# network) still ensures its dividends (the Proventos 'Nenhum
# provento encontrado' for B3SA3 fix).
# 4. [v1.28.6 fix 1] THE DESC FALLBACKS — desc_like_clause() emits BOTH
# accented and unaccented stems (SQLite LIKE is accent-sensitive —
# THE accent bug), and a financial-template filer (accented
# descriptions, NO standard codes — the B3SA3 shape) resolves
# through EVERY engine's desc fallback.
#
# Run:  python -m pytest tests/webui/test_sync.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. Sync honesty — verbose CVM engines, partial → FALHOU ─────────────────

def test_sync_registry_verbose_for_cvm_engines():
    """dfp/itr/fre/ipe/cad syncs pass verbose=True — the [itr]/[dfp] …
    lines reach the terminal + the 📜 drawer (was: zero engine logs)."""
    import skills._base.sync_guard as sg
    for src in ("dfp", "itr", "fre", "ipe", "cad"):
        _, _, kwargs_fn = sg._SYNC_REGISTRY[src]
        kwargs = kwargs_fn(2026, 2025, None, "")
        assert kwargs.get("verbose") is True, src


def test_sync_partial_wrapped_as_failure(monkeypatch, capsys):
    """A 'partial' engine result (year downloads failed) surfaces as a
    FAILED job — was wrapped 'ok' → 'concluída' over an empty DB."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")

    def fake_sync(**kwargs):
        return {"status": "partial", "errors": [
            {"year": 2026, "error": "403 Forbidden"},
            {"year": 2025, "error": "timeout"}], "total_rows": 0}

    fake.sync = fake_sync
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    out = sg._trigger_sync("itr")
    assert out["status"] == "error"
    assert "403 Forbidden" in out["error"] and "timeout" in out["error"]
    assert "PARTIAL" in capsys.readouterr().out


def test_sync_ok_still_ok(monkeypatch):
    """An honestly-ok engine result still reports ok (no over-flagging)."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")
    fake.sync = lambda **kw: {"status": "ok", "total_rows": 100}
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    assert sg._trigger_sync("itr")["status"] == "ok"


def test_ultimo_sync_displays_one_clock():
    """[v2.1.15.7] THE SAME-TIME DIFFERENT-HOURS BUG (the user's report:
    sources synced at the same moment read "10:55 / 10:55 / 13:55" on
    the Último Sync column): the DDM/index engines stamp UTC "+00:00"
    while CVM/BCB/derivatives stamp local naive — _fmt_ts formatted the
    RAW string, so the UTC rows read +3h ahead of their local-naive
    twins. Every stamp now flows through sync_guard's tz-aware parser
    (the same one the staleness math uses): UTC converts to the host's
    zone, naive stays as-is."""
    from webui.routes.sync import _fmt_ts

    # the naive LOCAL stamp stays untouched (CVM/BCB/derivatives)
    assert _fmt_ts("2026-12-08T10:55:00") == "08/12/2026 10:55"
    # the UTC stamp CONVERTS to the host zone before formatting (DDM,
    # b3/index): the equivalent instant never reads +3h apart
    from datetime import datetime, timezone
    naive = datetime.fromisoformat("2026-12-08T10:55:00")
    utc = naive.astimezone(timezone.utc).replace(tzinfo=None)
    assert _fmt_ts(utc.isoformat() + "+00:00") == "08/12/2026 10:55"
    # the two conventions never disagree about THE INSTANT (the
    # regression: _fmt_ts formatting the RAW string printed the UTC
    # hour where the parser reads host-local): the tz-aware stamp
    # must format to whatever its parser says, whatever the host zone
    from skills._base.sync_guard import _parse_sync_ts
    utc_iso = "2026-12-08T13:55:00+00:00"
    assert _fmt_ts(utc_iso) == _parse_sync_ts(
        utc_iso).strftime("%d/%m/%Y %H:%M")
    # the empty/degenerate cases stay honest
    assert _fmt_ts("") == "—"
    assert _fmt_ts("garbage") == "garbage"


# ── 2. No brapi anywhere ─────────────────────────────────────────────────────

def test_beta_engine_has_no_brapi():
    """The 401-noise ^BVSP call is gone: no brapi import in the beta
    engine, the local COTAHIST proxy is THE source, and the package
    + docs are deleted."""
    src = (REPO / "skills" / "cvm" / "calculations" / "engines" / "beta.py").read_text(encoding="utf-8")
    assert "from data_sources.b3.brapi" not in src
    assert "_IBOV_BRAPI_FAILED" not in src
    assert "_fetch_ibov_proxy_from_cotahist" in src
    # the package, its tests and its docs are gone. [v1.28.8] The check
    # is SOURCE-shaped (no *.py under the path): a leftover __pycache__
    # dir — Python keeps the compiled cache of a deleted package alive
    # until cleaned — must not fail the "package is gone" contract.
    # (If your checkout trips this: git rm the dir or run
    # Remove-Item -Recurse -Force data_sources\b3\brapi + ...tests +
    # ...docs twins below.)
    for _gone in (
        REPO / "data_sources" / "b3" / "brapi",
        REPO / "tests" / "data_sources" / "b3" / "brapi",
        REPO / "docs" / "data_sources" / "b3" / "brapi",
    ):
        assert not _gone.exists() or not any(_gone.rglob("*.py")), (
            f"{_gone} still carries Python sources — the brapi package "
            f"must be fully deleted"
        )


def test_no_brapi_left_in_live_code():
    """No live Python file imports the brapi data source anymore (the
    historical 'REMOVED' comments in changelogs/docstrings are fine —
    only import statements would break)."""
    for py in REPO.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"^\s*(from|import)\s+.*brapi", text, re.M):
            # allow the removal notes inside strings/comments only if the
            # line is a pure comment
            line = m.group(0)
            assert line.lstrip().startswith("#"), f"{py}: {line.strip()}"


# ── 3. The bridge FCA fast path ensures dividends ────────────────────────────

def test_bridge_fca_fast_path_ensures_dividends(tmp_path, monkeypatch):
    """[v1.28.6] A ticker resolved via FCA (local, no network) used to
    return BEFORE the dividends step — its cash_dividends rows never
    landed (Proventos: 'Nenhum provento encontrado' for B3SA3). The
    fast-path now calls _ensure_dividends (idempotent via sync_state)."""
    import data_sources.cvm.bridge.sync_engine as se

    bdb = tmp_path / "bridge.db"
    bdb.write_bytes(b"")  # fresh file

    def fake_connect(read_only=False):
        conn = sqlite3.connect(str(bdb))
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(se, "connect", fake_connect)
    monkeypatch.setattr(
        se, "_try_fca_resolution",
        lambda ticker: {"cnpj": "09346601000125", "cd_cvm": "22686",
                        "nome_empresarial": "B3 S.A. — BRASIL, BOLSA DE VALORES"})
    monkeypatch.setattr(se, "_cad_lookup_by_cnpj", lambda cnpj: None)

    calls: list[tuple] = []

    def fake_ensure(ticker, force, trace_id):
        calls.append((ticker, force, trace_id))
        return "22686", "B3", "ok", ""

    monkeypatch.setattr(se, "_ensure_dividends", fake_ensure)

    res = se._sync_one("B3SA3", force=True, trace_id="t1")
    assert res["status"] == "ok"
    assert res["source"] == "fca"
    assert calls == [("B3SA3", True, "t1")]   # dividends ensured on the FCA path

    # and the mapping actually landed in bridge.db
    conn = sqlite3.connect(str(bdb))
    row = conn.execute("SELECT ticker, cnpj, cd_cvm FROM ticker_map "
                       "WHERE ticker='B3SA3'").fetchone()
    conn.close()
    assert row and row[1] == "09346601000125" and row[2] == "22686"


# ── 4. [v1.28.6 fix 1] the desc fallbacks ────────────────────────────────────

def test_desc_match_accent_variants():
    """THE ACCENT BUG: the old unaccented stems ('Lucro Liquido') never
    matched the accented CVM descriptions ('Lucro Líquido do Período')
    — SQLite LIKE is accent-sensitive. desc_like_clause() now emits
    BOTH forms, parameterized."""
    from skills.cvm.calculations.engines._desc_match import (
        strip_accents, stem_variants, desc_like_clause,
    )
    assert strip_accents("Lucro Líquido") == "Lucro Liquido"
    assert stem_variants("Lucro Líquido") == ("Lucro Líquido", "Lucro Liquido")
    clause, params = desc_like_clause(("Lucro Líquido",))
    assert clause == "(c.descricao LIKE ? OR c.descricao LIKE ?)"
    assert "%Lucro Líquido%" in params and "%Lucro Liquido%" in params
    # AND the real proof: SQLite matches the accented CVM row
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE t (descricao TEXT)")
    con.execute("INSERT INTO t VALUES ('Lucro Líquido do Período')")
    row = con.execute(f"SELECT COUNT(*) FROM t AS c WHERE {clause}", params).fetchone()
    assert row[0] == 1, "the accent fix must match the accented description"


def test_financial_filer_engine_fallback(tmp_path, monkeypatch):
    """A financial-template filer (accented descriptions, NO standard
    codes — the B3SA3 shape) resolves through EVERY engine's desc
    fallback: DRE (earnings/revenue/ebit), BPP (pl/debt), BPA
    (cash/total_assets) and DFC (fco/fci)."""
    root = tmp_path / "cvm"
    root.mkdir()
    con = sqlite3.connect(str(root / "dfp.db"))
    con.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    con.execute("INSERT INTO empresas (cnpj, nome, ano, cd_cvm) VALUES (?, ?, 2024, '1621')",
                (TEST, "B3 S.A. - BRASIL, BOLSA, BALCAO"))
    fin_rows = [
        ("1.1.9", "Ativo Total", 48901200000.0),
        ("1.1.1.1", "Caixa e Equivalentes de Caixa", 10872000000.0),
        ("2.9.9", "Patrimônio Líquido", 20471000000.0),
        ("2.5.1", "Empréstimos e Financiamentos", 7479000000.0),
        ("3.99.01", "Receitas de Intermediação Financeira", 12468000000.0),
        ("3.99.04", "Resultado Antes do Resultado Financeiro e dos Tributos", 5746000000.0),
        ("3.99.07", "Resultado Líquido Consolidado", 5426000000.0),
        ("6.99.01", "Caixa Líquido Atividades Operacionais", 10012000000.0),
        ("6.99.02", "Caixa Líquido Atividades de Investimento", -5248000000.0),
    ]
    for cod, desc, val in fin_rows:
        con.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, consolidado, "
            "data_ini_exerc, data_fim_exerc, meses, ordem_exerc, versao, st_conta_fixa, valor) "
            "VALUES (1, ?, ?, 'X', 1, '2024-01-01', '2024-12-31', 12, 'ÚLTIMO', '1', 1, ?)",
            (cod, desc, val))
    con.commit()
    con.close()
    # An empty ITR db (schema only) — the engines' ITR pass finds nothing
    # and falls back to the DFP annual values (the production shape when
    # the quarterly source is missing).
    itr = sqlite3.connect(str(root / "itr.db"))
    itr.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    itr.commit()
    itr.close()
    # Point the whole CVM layer at tmp_path (cfg.memory_root — the same
    # strategy as the vlmo fixture): dfp.db = tmp/cvm/dfp.db and the
    # bridge = tmp/cvm/bridge.db.
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import data_sources.cvm._db as cvmdb
    monkeypatch.setattr(cvmdb, "cvm_db_path", lambda: root, raising=False)
    import data_sources.cvm._bridge as cvmbr
    monkeypatch.setattr(cvmbr, "bridge_db_path", lambda: root / "bridge.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "dfp_db_path", lambda: root / "dfp.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "itr_db_path", lambda: root / "itr.db",
                        raising=False)
    _bridge(tmp_path, [("B3SA3", TEST)])

    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    from skills.cvm.calculations.engines.dre.earnings import ttm_earnings_at
    from skills.cvm.calculations.engines.dre.revenue import revenue_at
    from skills.cvm.calculations.engines.dre.ebit import ebit_at
    from skills.cvm.calculations.engines.bpp.pl import pl_at
    from skills.cvm.calculations.engines.bpp.debt import debt_at
    from skills.cvm.calculations.engines.bpa.cash import cash_at
    from skills.cvm.calculations.engines.bpa.total_assets import total_assets_at
    from skills.cvm.calculations.engines.dfc.operating_cf import operating_cf_at
    from skills.cvm.calculations.engines.dfc.investing_cf import investing_cf_at

    assert ttm_earnings_at("B3SA3", today) == pytest.approx(5426000000.0)
    assert revenue_at("B3SA3", today) == pytest.approx(12468000000.0)
    assert ebit_at("B3SA3", today) == pytest.approx(5746000000.0)
    assert pl_at("B3SA3", today) == pytest.approx(20471000000.0)
    assert debt_at("B3SA3", today) == pytest.approx(7479000000.0)
    assert cash_at("B3SA3", today) == pytest.approx(10872000000.0)
    assert total_assets_at("B3SA3", today) == pytest.approx(48901200000.0)
    assert operating_cf_at("B3SA3", today) == pytest.approx(10012000000.0)
    assert investing_cf_at("B3SA3", today) == pytest.approx(-5248000000.0)


# ── the v1.28.12 preflight-mirror drift guard (external review) ────────────

def test_preflight_db_inventory_does_not_drift_from_upstream():
    """[v1.28.12] preflight.py hand-mirrors the sync engines' DB inventory
    (paths + expected tables) — external review flagged it as the highest
    drift risk at the spin-off cut: upstream renames a table and the panel
    silently starts reporting 'tabelas ausentes' for tables that were only
    RENAMED. This pins the mirror: every mirrored (domain, file) must still
    be a DB the data_sources tree references, and every mirrored table must
    still exist upstream (as a created/declared name). An upstream rename
    fails HERE first — the failure names the exact row to update."""
    import re as _re
    from webui.services.preflight import _db_inventory

    src = []
    for dirpath, dirnames, filenames in os.walk(
            Path(__file__).resolve().parents[2] / "data_sources"):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            if fn.endswith(".py"):
                with open(Path(dirpath) / fn,
                          encoding="utf-8-sig") as _fh:
                    src.append(_fh.read())
    upstream = "\n".join(src)

    drift: list[str] = []
    for spec in _db_inventory():
        where = f"{spec['domain']}/{spec['file']}"
        if spec["file"] not in upstream:
            drift.append(f"{where}: the .db file is not referenced by any "
                         f"data_sources module anymore (renamed upstream?)")
        for tbl in spec["tables"]:
            if not _re.search(r"\b" + _re.escape(tbl) + r"\b", upstream):
                drift.append(f"{where}: table '{tbl}' does not exist "
                             f"upstream (renamed?)")
    assert not drift, (
        "preflight's DB inventory drifted from data_sources (update "
        "webui/services/preflight.py's _db_inventory to match "
        "upstream — the panel was about to report phantom 'tabelas "
        "ausentes'):\n  " + "\n  ".join(drift))


def test_the_data_root_resolution_is_pinned():
    """[v1.28.12] The WEBUI_DATA_ROOT / agent-config / cwd-fallback chain
    (external review's silent-fork finding) — pinned both ways: the env
    var BEATS the agent config, and the fallback only fires when
    core.config is unimportable (the loud stderr warning rides along)."""
    import data_sources._base.catalog as catalog

    # env wins over the agent config
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("WEBUI_DATA_ROOT", str(Path("/tmp/zzz-root")))
        assert catalog.data_root_source() == "env"
        d = catalog.data_dir("ddm")
        assert str(d) == str(Path("/tmp/zzz-root/ddm"))
        assert d.exists()  # created (idempotent mkdir stays)
    # without the env, the agent config wins (core.config imports in the
    # agent repo) — and the source is visible for the preflight panel
    assert catalog.data_root_source() == "agent-config"


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.10 force-sync route test moves
# here, into its ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_sync_all_force_param_reaches_the_service():
    """?force=1 → trigger_sync_all(stale_only=False) — the user's ask:
    "i couldnt sync sources as it is set to 24 hours"."""
    from fastapi.testclient import TestClient
    from webui.app import create_app
    client = TestClient(create_app(), base_url="http://127.0.0.1:8000")
    calls: list[bool] = []

    from webui.routes import sync as syncmod
    orig = syncmod._sync_service.trigger_sync_all

    def _spy(stale_only=True):
        calls.append(stale_only)
        return {"started": [], "skipped_fresh": 0, "already_running": 0,
                "total_sources": 0}

    syncmod._sync_service.trigger_sync_all = _spy
    try:
        assert client.post("/api/webui/sync/all").status_code == 200
        assert client.post("/api/webui/sync/all?force=1").status_code == 200
    finally:
        syncmod._sync_service.trigger_sync_all = orig
    assert calls == [True, False]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_db_source.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_db_source.py — the DB source contract (v1.28.14).
#
# docs/webui/SPINOFF.md §9b's groundwork: the memory stays readable from
# the SQLite FILES as it is, and the SAME data will eventually be readable
# from an EXTERNAL database (PostgreSQL via docker — the migration phase;
# nothing migrates yet). What ships now is the CONTRACT:
#
# - ``data_sources._base.catalog.db_source()`` — WEBUI_DB_SOURCE
# (file|external) + WEBUI_DB_URL, fail-loud on every bad shape (a
# typo must never silently read files while the operator believes an
# external DB answers);
# - ``resolve_data_root()`` — the ONE data-root chain (root + source
# label from the same call; the preflight panel and the launcher's
# WAL pass ride it);
# - the JSON stores (settings/portfolio) follow the SAME chain — the
# wave-2 external review proved the old private copies ignored
# WEBUI_DATA_ROOT (the §9 handoff would move the SQLite DBs and leave
# the portfolio behind, silently forking it);
# - the launcher refuses to start on WEBUI_DB_SOURCE=external (the
# external read path arrives with the migration — starting on the
# files anyway would be the silent fork the contract exists to kill).
#
# Run:  python -m pytest tests/webui/test_db_source.py -q
# ══════════════════════════════════════════════════════════════════════════

def _clean(monkeypatch):
    """The ambient environment never leaks in (the contract is
    env-driven — every test starts from the documented default)."""
    for key in ("WEBUI_DB_SOURCE", "WEBUI_DB_URL", "WEBUI_DATA_ROOT"):
        monkeypatch.delenv(key, raising=False)


# ── db_source(): the contract ────────────────────────────────────────────────

def test_default_source_is_file(monkeypatch):
    _clean(monkeypatch)
    assert db_source() == (DB_SOURCE_FILE, None)


def test_file_source_with_a_staged_url_returns_it_untouched(monkeypatch):
    # A staged URL + source=file is NOT an error — the launcher warns
    # (the knob is pre-staged for the migration; ignored until then).
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "FILE ")   # case/space folded
    monkeypatch.setenv("WEBUI_DB_URL",
                       "postgresql://u:p@localhost:5432/agent")
    assert db_source() == (DB_SOURCE_FILE,
                           "postgresql://u:p@localhost:5432/agent")


def test_external_requires_a_url(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    try:
        db_source()
        raise AssertionError("external without a URL must fail loud")
    except ValueError as e:
        assert "WEBUI_DB_URL" in str(e)


def test_external_is_postgresql_only(monkeypatch):
    # The engine decision is recorded in SPINOFF.md §9b — a non-Postgres
    # URL is a config error, not a silently-ignored knob.
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    monkeypatch.setenv("WEBUI_DB_URL", "mysql://u:p@localhost/db")
    try:
        db_source()
        raise AssertionError("a non-PostgreSQL URL must fail loud")
    except ValueError as e:
        assert "PostgreSQL" in str(e)


def test_external_postgres_url_is_recognized(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    monkeypatch.setenv("WEBUI_DB_URL", "postgresql://u:p@db:5432/agent")
    assert db_source() == (DB_SOURCE_EXTERNAL,
                           "postgresql://u:p@db:5432/agent")
    # the legacy postgres:// scheme reads the same decision
    monkeypatch.setenv("WEBUI_DB_URL", "postgres://u:p@db:5432/agent")
    assert db_source() == (DB_SOURCE_EXTERNAL,
                           "postgres://u:p@db:5432/agent")


def test_unknown_source_fails_loud(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "externel")   # the typo case
    try:
        db_source()
        raise AssertionError("a typo'd source must fail loud")
    except ValueError as e:
        assert "WEBUI_DB_SOURCE" in str(e)


def test_the_url_never_echoes_credentials():
    assert db_url_masked("postgresql://user:secret@db:5432/agent") == \
        "postgresql://…@db:5432/agent"
    assert db_url_masked("postgresql://no-creds/db") == "postgresql://no-creds/db"
    assert db_url_masked(None) == ""


# ── resolve_data_root(): the ONE chain ──────────────────────────────────────

def test_env_root_beats_the_agent_config(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    assert resolve_data_root() == (tmp_path, "env")


def test_agent_config_is_the_default_chain(monkeypatch):
    _clean(monkeypatch)
    from webui.ports import cfg
    root, src = resolve_data_root()
    assert (root, src) == (Path(getattr(cfg, "memory_root")), "agent-config")


def test_data_dir_follows_the_same_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from data_sources._base.catalog import data_dir
    assert data_dir("cvm") == tmp_path / "cvm"
    assert (tmp_path / "cvm").is_dir()   # data_dir keeps its mkdir contract


def test_data_root_source_is_the_label_half(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from data_sources._base.catalog import data_root_source
    assert data_root_source() == "env"


# ── the JSON stores follow the ONE chain (the wave-2 fork proof) ────────────

def test_settings_path_honors_webui_data_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from webui.services.settings import _settings_path
    assert _settings_path() == tmp_path / "webui_settings.json"


def test_portfolio_path_honors_webui_data_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from webui.services.portfolio import _portfolio_path
    assert _portfolio_path() == tmp_path / "webui_portfolio.json"


def test_data_file_never_mkdirs(monkeypatch, tmp_path):
    # The diagnostics contract: resolving a store's path must never
    # leave an empty tree behind (the preflight panel probes freely).
    _clean(monkeypatch)
    fresh = tmp_path / "fresh-root"
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(fresh))
    assert data_file("webui_settings.json") == fresh / "webui_settings.json"
    assert not fresh.exists()



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

class TestBdrxSeed:
    def test_bdrx_tickers_reads_the_index(self, tmp_path, monkeypatch):
        import data_sources.b3.dividends.sync_engine as se
        monkeypatch.setattr(
            "data_sources.b3.index.query_engine.index",
            lambda code: {"status": "ok", "constituents": [
                {"ticker": "AAPL34"}, {"ticker": "MSFT34"},
                {"ticker": "aapl34"}]})
        tks = se._bdrx_tickers()
        assert tks == ["AAPL34", "MSFT34"]      # upper + deduped + sorted

    def test_sync_all_unions_the_bdrx_universe(self, tmp_path, monkeypatch):
        import data_sources.b3.dividends.sync_engine as se
        monkeypatch.setattr(se, "_tracked_tickers", lambda: ["PETR4"])
        monkeypatch.setattr(se, "_acoes_tickers", lambda: [])
        monkeypatch.setattr(se, "_bdrx_tickers",
                            lambda: ["AAPL34", "PETR4"])
        called: list[str] = []

        def _fake_sync(ticker="", force=False, trace_id=""):
            called.append(ticker)
            return {"status": "empty", "ticker": ticker}

        monkeypatch.setattr(se, "sync", _fake_sync)
        res = se.sync_all(force=True)
        assert res["status"] == "ok"
        # PETR4 once (deduped) + the BDR newcomer
        assert sorted(set(called)) == ["AAPL34", "PETR4"]
        assert called.count("PETR4") == 1

    def test_sync_all_discloses_the_bdrx_seed_state(self, tmp_path,
                                                    monkeypatch):
        """[v2.1.14] The seed count rides sync_all()'s result: the
        "bdrx_seeded" key counts the NEW constituents this run pulled
        in (0 when they were all tracked already — coverage complete),
        and "bdrx_unavailable" is the honest key when the index read
        came back empty."""
        import data_sources.b3.dividends.sync_engine as se
        monkeypatch.setattr(se, "_tracked_tickers", lambda: ["PETR4"])
        monkeypatch.setattr(se, "_acoes_tickers", lambda: [])
        monkeypatch.setattr(se, "sync",
                            lambda **kw: {"status": "ok"})
        # seeding happens: 2 new constituents join the targets
        monkeypatch.setattr(se, "_bdrx_tickers",
                            lambda: ["AAPL34", "MSFT34"])
        res = se.sync_all(force=True)
        assert res["bdrx_seeded"] == 2
        assert "bdrx_unavailable" not in res
        # the seed answers but nothing new: 0 (already fully covered)
        monkeypatch.setattr(se, "_bdrx_tickers", lambda: ["PETR4"])
        res2 = se.sync_all(force=True)
        assert res2["bdrx_seeded"] == 0
        # the index read came back empty: the honest unavailable key
        monkeypatch.setattr(se, "_bdrx_tickers", lambda: [])
        res3 = se.sync_all(force=True)
        assert res3["bdrx_unavailable"] is True
        assert "bdrx_seeded" not in res3



# ── [v2.1.15] the LIVE engine's own round: the FX pair keys + the B3
# stock quotes (the carteira's live overlay chain) ─────────────────────────

class TestV2115LiveEngine:

    def test_the_fx_pair_keys_join_the_catalog(self):
        """USD/BRL + EUR/BRL ride the same chain (the user's ask: "USD/
        BRL (ptax) real time like the other KPIs and EUR/BRL as well")
        — 4-decimal BRL reads, yahoo =X symbols."""
        from data_sources.quotes.live import SYMBOLS
        assert "usd_brl" in SYMBOLS and "eur_brl" in SYMBOLS
        for k in ("usd_brl", "eur_brl"):
            spec = SYMBOLS[k]
            assert spec["currency"] == "BRL"
            assert spec["decimals"] == 4
            assert spec["yahoo"].endswith("=X")

    def test_b3_quotes_serves_quotes_for_shaped_rows(self, monkeypatch):
        """b3_quotes() answers the cotahist quotes_for() row shape + the
        live keys (live True, refdate = the last trade's own date) —
        the portfolio's overlay merge is drop-in."""
        import data_sources.quotes.live as livemod

        def _fake_yahoo_b3(tk):
            return ({"ticker": tk, "close": 42.5, "prev_close": 41.0,
                     "day_high": 43.0, "day_low": 42.0, "open": 42.1,
                     "refdate": "2026-12-07", "live": True,
                     "source": "yahoo",
                     "as_of": "2026-12-07T14:00-03:00"}, None)

        monkeypatch.setattr(livemod, "_yahoo_b3", _fake_yahoo_b3)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        res = livemod.b3_quotes(["PETR4", "HGLG11"])
        assert res["status"] == "ok"
        assert res["missing"] == []
        assert [s["ticker"] for s in res["symbols"]] == \
            ["PETR4", "HGLG11"]
        row = res["symbols"][0]
        assert row["close"] == 42.5
        assert row["live"] is True
        assert row["refdate"] == "2026-12-07"
        # the derived variation vs prev_close
        assert row["variation_pct"] == pytest.approx(
            (42.5 / 41.0 - 1.0) * 100.0)

    def test_b3_quotes_caches_and_negatively_caches(self, monkeypatch):
        """The 60s positive / 120s negative per-ticker caches: a second
        call never re-fetches; a failed ticker rides the negative cache
        as missing (the TV fallback stubbed — no network in the suite)."""
        import data_sources.quotes.live as livemod
        calls = {"n": 0}

        def _fake_yahoo_b3(tk):
            calls["n"] += 1
            if tk == "HGLG11":
                return None, "sem preço"
            return ({"ticker": tk, "close": 10.0, "prev_close": 9.9,
                     "day_high": 10.5, "day_low": 9.8, "open": 9.9,
                     "refdate": "2026-12-07", "live": True,
                     "source": "yahoo", "as_of": None}, None)

        monkeypatch.setattr(livemod, "_yahoo_b3", _fake_yahoo_b3)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        # the TV fallback must never run in the suite
        monkeypatch.setattr(
            livemod, "_tradingview_batch",
            lambda syms: ({}, "stubbed"))
        r1 = livemod.b3_quotes(["PETR4", "HGLG11"])
        assert [s["ticker"] for s in r1["symbols"]] == ["PETR4"]
        assert r1["missing"] == ["HGLG11"]
        r2 = livemod.b3_quotes(["PETR4", "HGLG11"])
        assert r2["symbols"] == r1["symbols"]
        assert calls["n"] == 2      # one per ticker, cached after
        r3 = livemod.b3_quotes(["PETR4", "HGLG11"])
        assert calls["n"] == 2      # both cache states hold

    def test_b3_quotes_walks_the_whole_book_not_just_40(self, monkeypatch):
        """[v2.1.15.1] deepseek 2 + mistral F1 + claude 6 — the 40-cap
        was a SILENT truncation: a 45-ticker book served tickers 41-45
        never, and they rode neither ``symbols`` nor ``missing`` (no
        quote was indistinguishable from never-asked). _B3_MAX is a
        CHUNK size now — the whole book walks."""
        import data_sources.quotes.live as livemod

        def _fake_yahoo_b3(tk):
            return ({"ticker": tk, "close": 10.0, "prev_close": 9.9,
                      "day_high": 10.5, "day_low": 9.8, "open": 9.9,
                      "refdate": "2026-12-08", "live": True,
                      "source": "yahoo", "as_of": None}, None)

        monkeypatch.setattr(livemod, "_yahoo_b3", _fake_yahoo_b3)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        monkeypatch.setattr(
            livemod, "_tradingview_batch",
            lambda syms: ({}, "stubbed"))
        wanted = [f"TKA{i:02d}" for i in range(45)]
        res = livemod.b3_quotes(wanted)
        assert res["missing"] == []
        served = {s["ticker"] for s in res["symbols"]}
        assert served == set(wanted)      # the 45th rides, no silence
        # the cached row carries the variation too (deepseek 7)
        with livemod._lock:
            cached = livemod._B3_CACHE["TKA44"][1]
        assert cached["variation_pct"] is not None

    def test_b3_quotes_stragglers_cache_after_the_deadline(
            self, monkeypatch):
        """[v2.1.15.1] F6 (openai P1 + deepseek 1 + claude 5) — a
        Yahoo answer that lands AFTER the whole-call budget still
        caches (every straggler carries the done callback): the old
        bare ``pass`` dropped it on the floor, so each 60s refresh
        re-paid the same slow fetch."""
        import time as _time
        import data_sources.quotes.live as livemod

        def _fake_yahoo_b3(tk):
            return ({"ticker": tk, "close": 10.0, "prev_close": 9.9,
                      "day_high": 10.5, "day_low": 9.8, "open": 9.9,
                      "refdate": "2026-12-08", "live": True,
                      "source": "yahoo", "as_of": None}, None)

        monkeypatch.setattr(livemod, "_yahoo_b3", _fake_yahoo_b3)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        monkeypatch.setattr(
            livemod, "_tradingview_batch",
            lambda syms: ({}, "stubbed"))

        def _boom(futs, timeout=None):
            raise TimeoutError()
            yield  # pragma: no cover

        monkeypatch.setattr(livemod, "as_completed", _boom)
        res = livemod.b3_quotes(["PETR4"])
        # the call answered inside its budget with nothing inline…
        assert res["symbols"] == []
        assert res["missing"] == ["PETR4"]
        # …but the straggler's done callback published it into the
        # cache in the background (the next call serves it free)
        deadline = _time.monotonic() + 2.0
        while _time.monotonic() < deadline:
            with livemod._lock:
                if "PETR4" in livemod._B3_CACHE:
                    break
            _time.sleep(0.01)
        assert "PETR4" in livemod._B3_CACHE

    def test_b3_quotes_tv_refdate_none_never_wipes_the_base(
            self, monkeypatch):
        """[v2.1.15.1] mistral F3 — the TradingView fallback row used
        to carry refdate "" (not None): the portfolio merge's only-None
        guard let the empty string WIPE the base row's synced refdate.
        The fallback now ships None — the merge keeps the base's own
        value."""
        import data_sources.quotes.live as livemod

        def _no_yahoo(tk):
            return None, "sem preço"

        def _fake_tv(syms):
            return ({syms[0]: {"value": 42.5, "prev_close": 41.0,
                              "as_of": None}}, None)

        monkeypatch.setattr(livemod, "_yahoo_b3", _no_yahoo)
        monkeypatch.setattr(livemod, "_tradingview_batch", _fake_tv)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        res = livemod.b3_quotes(["PETR4"])
        row = res["symbols"][0]
        assert row["source"] == "tradingview"
        assert "refdate" not in row or row["refdate"] is None

    def test_b3_quotes_short_budget_still_runs_yahoo(self, monkeypatch):
        """[v2.1.15.4] F1 (openai F1 + deepseek 1 + mistral F1 — mistral
        PROVED the bug by direct execution) — v2.1.15.3's reserve
        arithmetic NEVER let Yahoo start on the Painel's 8s budget:
        tv_reserve was a flat 5s, so yahoo_left = 8 − 5 = 3 ≤ _TIMEOUT
        (4s) and the chunk loop broke BEFORE submitting a single Yahoo
        future — the walk was silently TradingView-only. The reserve is
        capped at half the budget and the break gate is a 0.25s floor:
        Yahoo gets its shot on EVERY budget. This is the REAL
        b3_quotes run (only the providers stubbed — deepseek's pinned
        test, the arithmetic can't hide behind a mocked walk)."""
        import data_sources.quotes.live as livemod

        ran = {"yahoo": 0, "tv": 0}

        def _fake_yahoo_b3(tk):
            ran["yahoo"] += 1
            return ({"ticker": tk, "close": 10.0, "prev_close": 9.9,
                     "day_high": 10.5, "day_low": 9.8, "open": 9.9,
                     "refdate": "2026-12-08", "live": True,
                     "source": "yahoo", "as_of": None}, None)

        def _fake_tv(syms):
            ran["tv"] += 1
            return ({}, "stubbed")

        monkeypatch.setattr(livemod, "_yahoo_b3", _fake_yahoo_b3)
        monkeypatch.setattr(livemod, "_tradingview_batch", _fake_tv)
        monkeypatch.setattr(livemod, "_B3_CACHE", {})
        monkeypatch.setattr(livemod, "_B3_NEG", {})
        # the Painel walk's OWN budget (webui/services/home.py
        # _LIVE_WALK_BUDGET = 8.0) — the exact call the bug starved
        res = livemod.b3_quotes(["PETR4"], deadline=8.0)
        assert res["status"] == "ok"
        assert [s["ticker"] for s in res["symbols"]] == ["PETR4"]
        assert ran["yahoo"] >= 1        # Yahoo RAN (the starved primary)
        assert res["symbols"][0]["source"] == "yahoo"

    def test_intraday_series_shapes_the_day_walk(self, monkeypatch):
        """intraday_series() answers per-symbol {date, prev_close,
        times, closes} — the Diário pane's own fetch (15-minute bars)."""
        import data_sources.quotes.live as livemod

        class _Resp:
            def __init__(self, payload):
                self._p = payload

            def read(self):
                return self._p.encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        import json as _json
        _chart = {"chart": {"result": [{
            "meta": {"regularMarketPrice": 101.0,
                     "chartPreviousClose": 100.0,
                     "regularMarketTime": 1796660000},
            "timestamp": [1796658000, 1796658900],
            "indicators": {"quote": [{"close": [100.5, 101.0]}]},
        }]}}

        class _FakeOpener:
            def open(self, url, timeout=None):
                return _Resp(_json.dumps(_chart))

        # the shared session seam: the fake opener answers the chart
        # endpoint (no network in the suite)
        monkeypatch.setattr(livemod, "_yahoo_opener",
                            lambda refresh=False: _FakeOpener())
        monkeypatch.setattr(livemod, "_INTRADAY_CACHE", {})
        res = livemod.intraday_series(["^BVSP"])
        assert res["status"] == "ok"
        assert res["missing"] == []
        row = res["series"]["^BVSP"]
        assert row["prev_close"] == 100.0
        assert row["closes"] == [100.5, 101.0]
        assert len(row["times"]) == 2



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the panel-widen + live-eligibility round's live-walk universe
# (was tests/webui/test_v2204_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# U5 — THE LIVE-WALK UNIVERSE (open positions only)
# ══════════════════════════════════════════════════════════════════════════

class TestLiveEligibility:
    """The user's report: "old tickers that i bought and sold long ago …
    no need to get live prices for finished transactions" — the Yahoo
    chain 404s (AESB3, BPAN4, BRML3, CCRO3, FRTA3, STBP3) every time a
    carteira surface warmed the overlay with the FULL tx universe
    (state() feeds the selector warm; directory/overview feed the
    cards). The walk now filters by _live_eligible(): OPEN positions +
    the ⭐ watchlist + the explicit alerts."""

    def _svc(self, monkeypatch, tmp_path, txs, watch=(), alerts=()):
        import webui.services.portfolio as P
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
        store = {
            "users": [{"id": "u1", "name": "U", "created_at": "2026-01-01"}],
            "accounts": [{"id": "a1", "user_id": "u1", "name": "A",
                          "broker": "B", "created_at": "2026-01-01"}],
            "txs": txs,
            "watchlist": [{"id": f"w{i}", "ticker": t}
                          for i, t in enumerate(watch)],
            "tickers": {},
            "alerts": [{"id": f"al{i}", "ticker": t, "op": "above",
                        "price": 1.0, "note": "", "created_at": "2026-01-01"}
                       for i, t in enumerate(alerts)],
        }
        svc = P.PortfolioService()
        svc._store = store
        svc._save()          # persist: _maybe_reload then sees a stable file
        svc._bump_rev()
        return svc

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "account_id": "a1",
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def test_closed_tickers_never_join_the_walk(self, monkeypatch, tmp_path):
        txs = [
            self._tx(0, "buy", "AESB3", 100, 10, 1),
            self._tx(1, "sell", "AESB3", 100, 12, 1),   # fully closed
            self._tx(2, "buy", "PETR4", 50, 38, 1),     # still open
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        eligible = svc._live_eligible()
        assert "PETR4" in eligible
        assert "AESB3" not in eligible

    def test_watchlist_and_alerts_stay_eligible(self, monkeypatch, tmp_path):
        txs = [self._tx(0, "buy", "PETR4", 10, 38)]
        svc = self._svc(monkeypatch, tmp_path, txs,
                        watch=["BOVA11"], alerts=["SMAL11"])
        eligible = svc._live_eligible()
        assert {"PETR4", "BOVA11", "SMAL11"} <= eligible

    def test_the_walk_filters_the_request_set(self, monkeypatch, tmp_path):
        """state()'s selector warm passes EVERY tx ticker — the walk
        itself must drop the closed ones (the walk is the choke point,
        whatever surface asked)."""
        import webui.services.portfolio as P
        txs = [
            self._tx(0, "buy", "BPAN4", 10, 10),
            self._tx(1, "sell", "BPAN4", 10, 11),
            self._tx(2, "buy", "VALE3", 10, 60),
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        walked: list[str] = []

        def fake_live(want):
            walked.extend(want)
            return {"symbols": [{"ticker": t, "close": 1.0,
                                 "refdate": "2026-12-09"} for t in want]}

        monkeypatch.setattr(P, "_live_b3", fake_live)
        # the whole tx universe asks (state()'s shape)
        svc._maybe_refresh_live({"BPAN4", "VALE3"})
        assert "VALE3" in walked
        assert "BPAN4" not in walked

    def test_memo_follows_the_store_revision(self, monkeypatch, tmp_path):
        txs = [self._tx(0, "buy", "PETR4", 10, 38)]
        svc = self._svc(monkeypatch, tmp_path, txs)
        first = svc._live_eligible()
        assert "PETR4" in first
        # the position closes — the memo must invalidate on the new rev
        svc._bump_rev()
        svc._store["txs"].append(self._tx(5, "sell", "PETR4", 10, 40))
        svc._bump_rev()
        assert "PETR4" not in svc._live_eligible()

    def test_inplit_destination_of_an_open_position(self, monkeypatch,
                                                    tmp_path):
        """the RAIZ4→RAIZ55 lesson holds under the new universe: the
        OPEN position lives on the destination code, and that code is
        eligible."""
        txs = [
            self._tx(0, "buy", "RAIZ4", 100, 10, 1),
            self._tx(1, "corp", "RAIZ4", 0, 0, action="inplit",
                     factor=0.5, new_ticker="RAIZ55"),
        ]
        svc = self._svc(monkeypatch, tmp_path, txs)
        eligible = svc._live_eligible()
        assert "RAIZ55" in eligible
        assert "RAIZ4" not in eligible



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the SGS-OData-ready round (preflight sys:sgs + transport surface + remote merge + the reload identity)
# (was tests/webui/test_v2205_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# T1 + T2 — the 🩺 Diagnóstico sys:sgs check
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def sgs_check():
    """A clean preflight SGS check (pristine probe state + no env pin)."""
    import data_sources.bcb.sgs.fetcher as fetcher
    fetcher.reset_transport_state()
    yield None
    fetcher.reset_transport_state()


class TestSgsPreflightCheck:

    def _check(self):
        from webui.services.preflight import PreflightService
        return PreflightService()._sgs_transport_check()

    def test_the_check_exists_in_the_system_group(self, sgs_check, tmp_path):
        from webui.services.preflight import PreflightService
        svc = PreflightService()
        checks = svc._system_checks(tmp_path)
        ids = [c["id"] for c in checks]
        assert "sys:sgs" in ids
        c = next(x for x in checks if x["id"] == "sys:sgs")
        assert c["label"] == "BCB SGS — transporte (OData)"
        assert c["status"] in ("ok", "warn", "fail")

    def test_auto_reports_the_countdown(self, sgs_check, monkeypatch):
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        c = self._check()
        # The countdown is honest whichever side of 15/12 the clock sits.
        assert ("plataforma OData em" in c["detail"]
                or "OData no ar" in c["detail"])
        assert "2027-01-15" in c["detail"]  # the SOAP sunset always shows
        assert c["status"] == "ok"

    def test_the_check_never_touches_the_network(self, sgs_check, monkeypatch):
        def _boom(*a, **kw):
            raise AssertionError("sys:sgs must stay offline")
        monkeypatch.setattr(httpx, "get", _boom)
        c = self._check()
        assert c["status"] in ("ok", "warn", "fail")  # it answered anyway

    def test_legacy_pinned_warns_before_the_sunset(self, sgs_check,
                                                   monkeypatch):
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        c = self._check()
        assert c["status"] == "warn"
        assert "AGENT_SGS_TRANSPORT=auto" in (c.get("hint") or "")

    def test_legacy_pinned_after_the_sunset_stays_a_warn(self, sgs_check,
                                                          monkeypatch):
        import data_sources.bcb.sgs.catalog as cat
        import data_sources.bcb.sgs.fetcher as fetcher
        # [v2.2.0.6] openai F5 — the January 15 SOAP sunset does NOT
        # declare the BCData REST facade dead (this project never spoke
        # SOAP; BCData has no announced sunset). The old FAIL was an
        # unsupported conclusion: a pinned legacy after the sunset stays
        # a WARN with the honest reading until BCB announces BCData's
        # own retirement (the ROADMAP owns that future contract).
        # The calendar flips past BOTH dates — the check reads the
        # constants fresh on every call (catalog is the source of
        # truth; the fetcher's own import needs the twin).
        monkeypatch.setattr(cat, "ODATA_LIVE_DATE", "2000-01-01")
        monkeypatch.setattr(cat, "SOAP_SUNSET_DATE", "2000-01-02")
        monkeypatch.setattr(fetcher, "ODATA_LIVE_DATE", "2000-01-01")
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        c = self._check()
        assert c["status"] == "warn"
        assert "SEM prazo anunciado" in c["detail"]

    def test_odata_pinned_pre_live_warns_with_the_date(self, sgs_check,
                                                        monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        # pin the calendar BEFORE the live date regardless of wall clock
        monkeypatch.setattr(fetcher, "_calendar_gate_open", lambda: False)
        monkeypatch.setattr(
            "webui.services.preflight.datetime", __import__("datetime").datetime)
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "ODATA_LIVE_DATE", "2999-01-01")
        monkeypatch.setattr(cat, "SOAP_SUNSET_DATE", "2999-02-01")
        monkeypatch.setattr(fetcher, "ODATA_LIVE_DATE", "2999-01-01")
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        c = self._check()
        assert c["status"] == "warn"
        assert "só entra no ar" in c["detail"]

    def test_suspect_state_shows_in_the_detail(self, sgs_check, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        fetcher._mark_odata_suspect()
        c = self._check()
        assert "suspeito" in c["detail"] and "1 falha" in c["detail"]
        assert c["status"] == "ok"  # auto + fallback is healthy

    def test_a_broken_module_is_a_fail_never_a_500(self, sgs_check,
                                                    monkeypatch):
        import webui.services.preflight as pf
        real_import = __import__

        def _broken_import(name, *a, **kw):
            if "data_sources.bcb.sgs" in name:
                raise ImportError("simulated breakage")
            return real_import(name, *a, **kw)

        monkeypatch.setattr("builtins.__import__", _broken_import)
        c = pf.PreflightService()._sgs_transport_check()
        assert c["status"] == "fail"
        assert "indisponível" in c["detail"]


# ══════════════════════════════════════════════════════════════════════════
# T3 — the transport engine pins (webui-facing surface)
# ══════════════════════════════════════════════════════════════════════════

class TestTransportSurface:

    def test_env_pins_and_forgives_typos(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        fetcher.reset_transport_state()
        for mode in ("auto", "odata", "legacy"):
            monkeypatch.setenv("AGENT_SGS_TRANSPORT", mode)
            assert fetcher.transport_mode() == mode
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "SOAP?")
        assert fetcher.transport_mode() == "auto"

    def test_catalog_carries_the_migration_calendar(self):
        import data_sources.bcb.sgs.catalog as cat
        assert cat.ODATA_BASE == ("https://www3.bcb.gov.br/sgspub/rest/odata")
        assert cat.ODATA_LIVE_DATE == "2026-12-15"    # Comunicado 46.468
        assert cat.SOAP_SUNSET_DATE == "2027-01-15"   # Comunicado 46.468
        assert cat.LEGACY_WINDOW_YEARS == 10           # the 26/03/2025 cap
        assert cat.LEGACY_LAST_MAX == 20

    def test_url_builders_shape_both_transports(self):
        import data_sources.bcb.sgs.catalog as cat
        assert (cat.series_url(11)
                == "https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados")
        assert (cat.odata_values_url(11)
                == "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/valores")
        assert (cat.odata_last_url(11, 5)
                == "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
                   "valores/ultimos/5")
        assert cat.odata_search_url() == cat.ODATA_BASE + "/sgs"


# ══════════════════════════════════════════════════════════════════════════
# T4 — query_engine.search remote merge
# ══════════════════════════════════════════════════════════════════════════

class TestSearchRemoteMerge:

    def _sgs_db(self, tmp_path, monkeypatch):
        """A temp sgs.db with the 12-series catalog (search reads it)."""
        import sqlite3
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "bcb_data_dir", lambda: tmp_path)
        conn = sqlite3.connect(str(tmp_path / "sgs.db"))
        cat.ensure_schema(conn)
        conn.close()
        return tmp_path

    def test_remote_merge_dedups_by_code(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {
                "status": "ok", "count": 2, "transport": "odata",
                "series": [
                    {"code": 11, "name": "Selic (BCB remota)"},   # dup local
                    {"code": 20748, "name": "Taxa média de empréstimos",
                     "frequency": "mensal"},
                ]})
        r = q.search("Selic", remote=True)
        assert r["status"] == "ok"
        codes = [s["code"] for s in r["series"]]
        assert codes.count(11) == 1            # local won, remote dup dropped
        assert 20748 in codes                   # the remote-only find joined
        remote_row = next(s for s in r["series"] if s["code"] == 20748)
        assert remote_row["category"] == "BCB (remota)"

    def test_remote_unavailable_keeps_the_local_answer(self, tmp_path,
                                                        monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {"status": "unavailable",
                                     "error": "pré-15/12"})
        r = q.search("Selic", remote=True)
        assert r["status"] == "ok" and r["count"] >= 1
        assert r["remote"]["status"] == "unavailable"

    def test_not_yet_synced_db_still_searches_remote(self, tmp_path,
                                                      monkeypatch):
        # The [v2.2.0.5] door: remote search does not need a local DB.
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "bcb_data_dir",
                            lambda: tmp_path)  # no sgs.db in there
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {
                "status": "ok", "count": 1, "transport": "odata",
                "series": [{"code": 21620, "name": "EUR/BRL"}]})
        r = q.search("euro", remote=True)
        assert r["status"] == "ok"
        assert [s["code"] for s in r["series"]] == [21620]

    def test_local_only_search_is_unchanged(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: pytest.fail("remote must not be called"))
        r = q.search("Selic")
        assert r["status"] == "ok" and r["count"] >= 1
        assert "remote" not in r  # the legacy payload shape is untouched

    def test_route_dispatch_passes_remote_through(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import route
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {"status": "unavailable",
                                     "error": "x"})
        r = route("search", query="Selic", remote=True)
        assert r["status"] == "ok" and "remote" in r


# ══════════════════════════════════════════════════════════════════════════
# T6 — THE DETERMINISM ROUND (the reload identity + the singleton reset)
# ══════════════════════════════════════════════════════════════════════════

class TestReloadIdentity:

    def _store(self, name: str) -> dict:
        return {"users": [{"id": "u1", "name": name}],
                "accounts": [{"id": "acc1", "user_id": "u1", "name": "P",
                              "broker": "X"}],
                "txs": [], "watchlist": [], "tickers": {}, "notas": [],
                "alerts": [], "funds": [], "recurrences": [],
                "ir_darf_payments": [], "ir_receipts": {}, "settings": {},
                "layout": {}, "goals": {}, "version": 2}

    def test_same_mtime_different_file_still_reloads(self, tmp_path,
                                                      monkeypatch):
        """THE wandering-flake class kill: on a 1ms-mtime filesystem two
        DIFFERENT files can carry the very same mtime — a mtime-only
        reload identity skipped a genuinely new store (the singleton
        served the previous root's book). The identity is (path, mtime)
        now: same mtime + different path ⇒ RELOAD."""
        import json
        import webui.services.portfolio as pfmod
        from core.config import cfg

        a = tmp_path / "rootA"; b = tmp_path / "rootB"
        a.mkdir(); b.mkdir()
        (a / "webui_portfolio.json").write_text(
            json.dumps(self._store("Ana")), encoding="utf-8")
        (b / "webui_portfolio.json").write_text(
            json.dumps(self._store("Bruno")), encoding="utf-8")
        # force the SAME st_mtime_ns on both files (the collision is
        # real on 1ms filesystems — here it is pinned by hand)
        same_ns = 1796854994000000000
        import os
        for f in (a / "webui_portfolio.json", b / "webui_portfolio.json"):
            os.utime(f, ns=(same_ns, same_ns))
        assert (a / "webui_portfolio.json").stat().st_mtime_ns == \
               (b / "webui_portfolio.json").stat().st_mtime_ns

        svc = pfmod.PortfolioService()
        monkeypatch.setattr(cfg, "memory_root", str(a), raising=False)
        names_a = [u["name"] for u in svc._snapshot()["users"]]
        monkeypatch.setattr(cfg, "memory_root", str(b), raising=False)
        names_b = [u["name"] for u in svc._snapshot()["users"]]
        assert names_a == ["Ana"]
        assert names_b == ["Bruno"]      # same mtime, new path ⇒ reload

    def test_settings_same_mtime_different_file_still_reloads(self, tmp_path,
                                                                monkeypatch):
        """The settings store got the same (path, mtime) identity."""
        import os
        import webui.services.settings as stmod
        from core.config import cfg

        a = tmp_path / "rA"; b = tmp_path / "rB"
        a.mkdir(); b.mkdir()
        (a / "webui_settings.json").write_text(
            '{"sync.stale_hours": 11}', encoding="utf-8")
        (b / "webui_settings.json").write_text(
            '{"sync.stale_hours": 22}', encoding="utf-8")
        same_ns = 1796854994000000000
        for f in (a / "webui_settings.json", b / "webui_settings.json"):
            os.utime(f, ns=(same_ns, same_ns))

        svc = stmod.SettingsService()
        monkeypatch.setattr(cfg, "memory_root", str(a), raising=False)
        v_a = svc.get("sync.stale_hours")
        monkeypatch.setattr(cfg, "memory_root", str(b), raising=False)
        v_b = svc.get("sync.stale_hours")
        assert v_a == 11 and v_b == 22

    def test_the_singleton_starts_every_test_pristine(self):
        """The autouse conftest reset: within THIS test the process-wide
        singleton carries no previous test's book (empty store, no
        identity, replay memo clearable by a fresh rev)."""
        import webui.services.portfolio as pfmod
        sing = pfmod._portfolio_service
        assert sing._store["users"] == []
        assert sing._store["txs"] == []
        assert sing._loaded_mtime is None
        assert sing._loaded_path is None
        # [v2.2.0.10] the disarm is the instance no-op + the path-scoped
        # identity reset (the old boolean once-flag was replaced by
        # _meta_backfill_done_for — the root-isolation sweep)
        assert callable(sing._maybe_backfill_meta)  # never spawns in suite
        assert sing._meta_backfill_done_for is None
        assert callable(sing._spawn_meta_refresh)  # the no-op is armed



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-hardening round's engine half (the both-failed verdict + the live-eligibility race + the meta worker root)
# (was tests/webui/test_v2206_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── preflight: the both-transports-failed verdict ──────────────────────────

class TestPreflightBothFailed:
    """openai F4 — "The preflight must not infer operational
    availability from configuration alone."""

    @pytest.fixture()
    def sgs_check(self):
        import data_sources.bcb.sgs.fetcher as fetcher
        fetcher.reset_transport_state()
        yield None
        fetcher.reset_transport_state()

    def _check(self):
        from webui.services.preflight import PreflightService
        return PreflightService()._sgs_transport_check()

    def _auto_ok(self, monkeypatch):
        """auto + gate open + nothing suspect — the healthy baseline."""
        import data_sources.bcb.sgs.fetcher as fetcher
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "auto")
        monkeypatch.setattr(fetcher, "_calendar_gate_open", lambda: True)

    def test_both_transports_failed_is_a_fail(self, sgs_check, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        # OData suspect (a 503 led to a fallback) AND the legacy
        # fallback ALSO failed — the sticky book remembers both.
        # [v2.2.0.8] deepseek 6 — FAIL needs BOTH legs down (the odata
        # error stamp too: suspect + a legacy error with odata SERVING
        # is the fallback working, never a both-failed).
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now
            fetcher._transport_state["ok_at"]["legacy"] = now - 10.0
            fetcher._transport_state["error_at"]["odata"] = now
            fetcher._transport_state["ok_at"]["odata"] = now - 10.0
        c = self._check()
        assert c["status"] == "fail"
        assert "DOIS transportes" in c["detail"]

    def test_suspect_legacy_down_but_odata_serving_is_ok(
            self, sgs_check, monkeypatch):
        """[v2.2.0.8] deepseek 6 — the inverted both-failed verdict:
        auto+suspect makes LEGACY the primary; a fresh legacy error
        with the odata hop SERVING (its ok stamp past its error) is
        the fallback WORKING — never the false "os DOIS transportes
        caíram"."""
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now
            fetcher._transport_state["ok_at"]["legacy"] = now - 10.0
            fetcher._transport_state["error_at"]["odata"] = now - 30.0
            fetcher._transport_state["ok_at"]["odata"] = now - 5.0
        c = self._check()
        assert c["status"] == "ok"
        assert "BCData está servindo" in c["detail"]

    def test_suspect_with_a_serving_fallback_stays_ok(self, sgs_check,
                                                       monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            # legacy SERVED after the suspect fired (a serving fallback)
            fetcher._transport_state["ok_at"]["legacy"] = now
            fetcher._transport_state["error_at"]["legacy"] = now - 10.0
        c = self._check()
        assert c["status"] == "ok"
        assert "BCData servindo" in c["detail"]

    def test_a_legacy_success_clears_the_older_error(self, sgs_check,
                                                     monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now - 5.0
            fetcher._transport_state["ok_at"]["legacy"] = now - 1.0
        c = self._check()
        assert c["status"] == "ok"


# ── portfolio: the live-eligibility publication guard ──────────────────────

class TestLiveEligibleRace:

    def test_a_mid_walk_mutation_never_publishes_a_stale_memo(
            self, svc):
        """openai F8 — Thread A snapshots at rev N, a sale lands at
        rev N+1 while A walks, A finishes and must NOT publish its
        rev-N walk under the newer generation (the sold/bought ticker
        would stay absent from the live universe until the NEXT
        mutation)."""
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4")["ok"]
        assert _tx(svc, aid, ticker="VALE3", quantity=50,
                  date="2026-01-06")["ok"]
        frozen = svc._live_eligible()
        assert frozen == {"PETR4", "VALE3"}

        # A racing mutation lands MID-walk: the wrapper bumps the live
        # revision while _live_eligible walks its rev-N snapshot.
        orig = svc._replay_for

        def _racing(account_id, txs, rev=None):
            svc._rev += 1          # the sale lands right here
            return orig(account_id, txs, rev=rev)

        svc._live_eligible_cache = None
        svc._replay_for = _racing  # instance attribute wins the lookup
        try:
            out = svc._live_eligible()
            assert out == {"PETR4", "VALE3"}     # the walk itself is fine
            # but the memo was NOT published under the newer rev
            cache = svc._live_eligible_cache
            assert cache is None or cache[0] != svc._rev
        finally:
            svc._replay_for = orig

    def test_the_happy_path_publishes_and_serves_the_memo(self, svc):
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        rev = svc._rev
        svc._live_eligible()
        assert svc._live_eligible_cache is not None
        assert svc._live_eligible_cache[0] == rev
        assert svc._live_eligible() is svc._live_eligible_cache[1]

    def test_the_replay_memo_refuses_a_stale_generation(self, svc):
        """The rev-aware replay: a walk over a rev-N tx list never
        lands in the cache under rev N+1."""
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        snap = svc._snapshot()
        acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
        stale_rev = snap["rev"]
        svc._rev += 1                     # the store moves after the shot
        raw, _ = svc._replay_for(aid, acc_txs, rev=stale_rev)
        assert "PETR4" in raw             # computed fine…
        assert aid not in svc._replay_cache   # …but never published


# ── portfolio: the orphaned meta worker ────────────────────────────────────

class TestMetaWorkerRootGuard:

    def test_a_worker_refuses_to_write_when_the_root_moved(
            self, tmp_path, monkeypatch):
        """openai F10 + mimo's flake theory — the worker captures the
        portfolio path AT SPAWN and the write-back refuses when the
        root moved underneath (an orphaned worker from a previous
        test/config can no longer write into a later generation's
        store)."""
        import webui.services.portfolio as pfmod
        from core.config import cfg
        from tests.webui.conftest import _seed
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        real_spawn = pfmod.PortfolioService._spawn_meta_refresh
        # seeding must not auto-spawn workers (the conftest fixture's
        # own discipline — class-level no-op, restored at teardown)
        monkeypatch.setattr(pfmod.PortfolioService, "_spawn_meta_refresh",
                            lambda self, ticker: None)
        monkeypatch.setattr(pfmod.PortfolioService, "_maybe_backfill_meta",
                            lambda self: None)
        svc = pfmod.PortfolioService()
        _seed(svc)

        root2 = tmp_path / "moved"
        root2.mkdir()
        holder = {"path": str(tmp_path)}
        monkeypatch.setattr(pfmod, "_portfolio_path",
                            lambda: holder["path"])

        import threading
        started = threading.Event()
        release = threading.Event()

        def _slow_meta(ticker):
            started.set()
            release.wait(2.0)
            return {"name": "Nome Novo", "sector": "Setor Novo"}

        monkeypatch.setattr(svc, "_fetch_meta", _slow_meta)
        # re-arm the REAL spawn on this instance only (the instance
        # attribute wins over the class-level seeding no-op)
        import types
        svc._spawn_meta_refresh = types.MethodType(real_spawn, svc)
        svc._spawn_meta_refresh("PETR4")
        assert started.wait(1.0)
        holder["path"] = str(root2)        # the root moves mid-flight
        release.set()

        # [v2.2.0.9] G14 — the inflight dedup key is (owned root, ticker)
        def _inflight(tk):
            return any(k[1] == tk for k in svc._meta_inflight)

        for _ in range(200):               # join the daemon worker
            if not _inflight("PETR4"):
                break
            time.sleep(0.01)
        assert not _inflight("PETR4")
        # the write-back never ran: the store's ticker row is untouched
        row = svc._store["tickers"].get("PETR4") or {}
        assert row.get("name") != "Nome Novo"



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the grids-rework round's fetcher health book + pinned-odata health + revision propagation
# (was tests/webui/test_v2207_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── fetcher: the health book ───────────────────────────────────────────────

class TestFetcherHealthBook:
    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_not_found_fallback_never_stamps_a_failure(self, monkeypatch):
        """mistral 1 — a definitive not_found from the fallback is a
        VERDICT, not a failure: the old stamp poisoned error_at and the
        suspect+legacy-error pair fired a FALSE "os DOIS transportes
        caíram" while the fallback was serving fine."""
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp

        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        # odata 503 (suspect) + legacy not_found (a typo'd series)
        class _Seq:
            def __init__(self):
                self.n = 0

            def __call__(self, url, params=None, headers=None,
                         timeout=None, follow_redirects=None):
                self.n += 1
                if self.n == 1:
                    r = FakeResp({}, 503)
                    raise httpx.HTTPStatusError(
                        "503", request=None, response=None)
                return FakeResp("Value(s) not found")

        seq = _Seq()
        monkeypatch.setattr(f.httpx, "get", seq)
        r = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"
        st = f.transport_status()
        # the fallback ANSWERED (its ok stamp moved) — never errored
        assert st["ok_at"]["legacy"] > 0.0
        assert st["error_at"]["legacy"] == 0.0
        # and the preflight reads it as SERVING (not both-down)
        assert st["suspect"] is True

    def test_preflight_suspect_plus_serving_fallback_stays_ok(
            self, monkeypatch):
        """the end-to-end of mistral 1: suspect + the not_found fallback
        above = the panel stays honest (OK/WARN — never the false
        FAIL)."""
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "auto")
        now = time.time()
        with f._transport_lock:
            f._transport_state["suspect_until"] = now + 3600.0
            f._transport_state["failures"] = 1
            f._transport_state["ok_at"]["legacy"] = now      # served
            f._transport_state["error_at"]["legacy"] = now - 10.0
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"
        assert "BCData servindo" in c["detail"]

    def test_500_earns_the_suspect_cooldown(self, monkeypatch):
        """mistral 2 — a server-side 5xx is a dead service: the fallback
        marks OData suspect so the next hour's fetches skip the dead
        hop (a persistent 500 used to pay BOTH hops on every call)."""
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS)

        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        fake = FakeHTTP([({}, 500), LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"
        assert f.transport_status()["suspect"] is True

    def test_the_transport_reset_clears_the_fetch_cache(self):
        """mistral 3 — the module cache survived every determinism sweep
        (keyed on nothing test-local): reset_transport_state clears it
        too, so a test that fetched against root A can never serve root
        B's answer inside the TTL."""
        import data_sources.bcb.sgs.fetcher as f
        f._cache["series:11:x:y:auto"] = ({"status": "ok"}, time.time())
        assert f._cache
        f.reset_transport_state()
        assert not f._cache

    def test_a_malformed_live_date_fails_closed(self, monkeypatch, capsys):
        """mistral 4 — a typo'd constant must not burn the guaranteed
        404 on every auto fetch pre-migration: the gate stays CLOSED
        (legacy) with the stderr warning."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        assert f._calendar_gate_open() is False
        assert "ilegal" in capsys.readouterr().err

    def test_the_tzdb_fallback_is_brasilia_fixed_offset(self, monkeypatch):
        """openai F1 — a missing tz database falls back to UTC−3 (Brazil
        has had no DST since 2019), never the HOST's own clock (a US
        Pacific host could open the gate hours LATE)."""
        import data_sources.bcb.sgs.fetcher as f

        class _NoZone:
            def find_module(self, name, path=None):
                return self if name == "zoneinfo" else None

            def load_module(self, name):
                raise ImportError("no tzdb")

        import builtins
        real_import = builtins.__import__

        def _blocked(name, *a, **k):
            if name == "zoneinfo":
                raise ImportError("no tzdb")
            return real_import(name, *a, **k)

        monkeypatch.setattr(builtins, "__import__", _blocked)
        # 2026-12-15 01:00 UTC == 2026-12-14 22:00 in São Paulo — the
        # fixed-offset fallback answers the BRASÍLIA date
        from datetime import datetime, timezone

        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                base = datetime(2026, 12, 15, 1, 0, 0,
                                tzinfo=timezone.utc)
                return base

        monkeypatch.setattr(f, "datetime", _Frozen)
        assert str(f.brazil_today()) == "2026-12-14"

    def test_a_definitive_not_found_stamps_the_transport_success(
            self, monkeypatch):
        """openai F2 — a positively identified BCB not-found answer
        proves the endpoint served: the ok stamp moves so a later
        suspect-primary can never read "both transports down"."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP)

        fake = FakeHTTP(["Value(s) not found"])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"
        # the transport that ANSWERED (odata, the gate-open pick) got
        # its success stamp — the endpoint served a definitive verdict
        assert f.transport_status()["ok_at"]["odata"] > 0.0


# ── preflight: the pinned-transport health ────────────────────────────────

class TestPinnedOdataHealth:
    @pytest.fixture(autouse=True)
    def _clean(self):
        import data_sources.bcb.sgs.fetcher as f
        f.reset_transport_state()
        yield
        f.reset_transport_state()

    def test_a_pinned_odata_with_a_recorded_failure_warns(self, monkeypatch):
        """openai F3 — the branch used to answer OK purely from the
        calendar; a recorded odata FAILURE newer than its last success
        is an observation the diagnostic must carry."""
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        now = time.time()
        with f._transport_lock:
            f._transport_state["error_at"]["odata"] = now
            f._transport_state["ok_at"]["odata"] = now - 10.0
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "FALHOU" in c["detail"]

    def test_a_pinned_odata_with_no_failures_stays_ok(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"


# ── portfolio: the revision propagation + the worker root ────────────────

class TestRevisionPropagation:
    """openai F4 — every snapshot-based _replay_for caller passes the
    snapshot's own rev (source-pinned: the default self._rev read
    could publish a rev-N walk under rev N+1 — the F8 class through
    another door)."""

    def test_every_snapshot_caller_passes_the_rev(self):
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        # the snapshot-based call sites
        for needle in (
            'self._replay_for(aid, txs, rev=snap["rev"])[1]',
            'self._replay_for(\n                acc["id"], acc_txs, rev=snap["rev"])',
            'self._replay_for(\n                acc["id"], txs, rev=snap["rev"])[0]',
            'rev=snap["rev"])[0]\n            cost_parts',
        ):
            assert needle in src, f"missing rev= caller: {needle[:50]}"
        # the perf module's five sites
        perf = (REPO / "webui" / "services" / "portfolio_perf.py"
                ).read_text(encoding="utf-8")
        assert perf.count('rev=snap["rev"])') >= 5

    def test_the_worker_save_rides_the_captured_root(self):
        """openai F6 — the worker's reload AND save take the captured
        path (the TOCTOU window between the guard and the write)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "self._maybe_reload(origin_path)" in src
        assert "self._save(origin_path)" in src
        assert "def _save(self, path: Path | None = None)" in src
        assert "def _maybe_reload(self, path: Path | None = None)" in src



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-3 round's server half (preflight + fetcher health + sequencer + module caches)
# (was tests/webui/test_v2208_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV2208Preflight:
    """openai F1 — the malformed migration date WARNs (the old bare
    strptime broke the whole diagnostic response); deepseek 6 — the
    both-failed verdict needs BOTH legs down."""

    def test_a_malformed_live_date_warns(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from data_sources.bcb.sgs import catalog
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        monkeypatch.setattr(catalog, "ODATA_LIVE_DATE", "2026-13-99")
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "ilegais" in c["detail"]

    def test_the_transport_status_reads_the_gate_without_spamming(
            self, monkeypatch, capsys):
        """deepseek 7 — the malformed-constant warning prints ONCE,
        not at panel frequency."""
        import data_sources.bcb.sgs.fetcher as f
        f._GATE_WARNED = False
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        for _ in range(3):
            f.transport_status()
        err = capsys.readouterr().err
        assert err.count("ODATA_LIVE_DATE ilegal") == 1
        f._GATE_WARNED = False


class TestV2208FetcherHealth:
    """openai F3 (the search joins the health book), deepseek 8 (the
    not_found negative cache), openai F2 (the generation fence)."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_failed_search_stamps_the_error(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)

        def _boom(url, params=None, headers=None, timeout=None,
                  follow_redirects=None):
            raise httpx.ConnectError("dead")

        monkeypatch.setattr(f.httpx, "get", _boom)
        r = f.search_remote("Selic")
        assert r["status"] == "unavailable"
        assert f.transport_status()["error_at"]["odata"] > 0.0

    def test_a_serving_search_stamps_the_success(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp

        monkeypatch.setattr(f.httpx, "get", lambda *a, **k: FakeResp(
            {"value": [{"codigo": "11", "nome": "Selic"}]}))
        r = f.search_remote("Selic")
        assert r["status"] == "ok"
        assert f.transport_status()["ok_at"]["odata"] > 0.0

    def test_a_not_found_is_negatively_cached(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        calls = []

        def _not_found(url, params=None, headers=None, timeout=None,
                        follow_redirects=None):
            calls.append(url)
            return FakeResp("Value(s) not found")

        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp
        monkeypatch.setattr(f.httpx, "get", _not_found)
        r1 = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r1["status"] == "not_found"
        r2 = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r2["status"] == "not_found"
        # the second call answered from the NEGATIVE cache (60s)
        assert len(calls) == 1

    def test_the_reset_fences_in_flight_publishes(self):
        """openai F2 — an in-flight fetch that raced the reset cannot
        repopulate the cleared cache."""
        import data_sources.bcb.sgs.fetcher as f
        # simulate a fetch that captured the generation, then the
        # reset lands, then the fetch tries to publish
        gen = f._generation_now()
        f.reset_transport_state()
        assert f._gen_fresh(gen) is False
        assert f._gen_fresh(f._generation_now()) is True


class TestV2208SequencerGuard:
    """openai F5 + deepseek's flake theory — the meta-backfill
    sequencer pins the root it was built under and stops when it
    moves (the worker's own guard cannot see the cross-generation
    case)."""

    def test_the_sequencer_pins_the_root(self):
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "origin_path = _portfolio_path()" in src
        assert ("if _portfolio_path() != origin_path:\n"
                "                    return") in src


def _data_key(pp):
    """The module's own key builder (stable across the tuple-vs-concat
    internals)."""
    return pp._data_root_key()


class TestV2208ModuleCaches:
    """The wandering-flake theory (deepseek) — the module TTL caches
    carry the resolved data root in their keys (a root switch is a
    cache miss, never a cross-root hit)."""

    def test_the_cache_keys_carry_the_root(self):
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "cache_key = (_data_root_key(), scope, cutoff)" in src
        # [v2.2.0.9] G16 — the _ADJ_CACHE key is now CAPTURED ONCE
        # (the old pin was the bug: the publish re-resolved
        # _data_root_key() on its own, so a root switch mid-computation
        # stored root A's snapshot under root B's identity).
        assert 'cache_key = _data_root_key() + "|" + scope' in src
        assert "_ADJ_CACHE[cache_key] = " in src
        assert "def clear_provents_caches()" in src

    def test_a_root_switch_is_a_cache_miss(self, tmp_path, monkeypatch):
        import webui.services.portfolio_provents as pp
        from data_sources._base import catalog

        def _root(name):
            # resolve_data_root answers (root, source) — the tuple the
            # catalog's own data_file indexes
            monkeypatch.setattr(
                catalog, "resolve_data_root",
                lambda: (tmp_path / name, "test"))

        _root("rootA")
        pp._RECV12_CACHE.clear()
        key_a = (_data_key(pp), "scopeA", "2026-01-01")
        pp._RECV12_CACHE[key_a] = (0.0, {"PETR4": 1.0})
        assert key_a in pp._RECV12_CACHE
        # the same scope under a DIFFERENT root is a different key
        _root("rootB")
        assert (_data_key(pp), "scopeA", "2026-01-01") not in pp._RECV12_CACHE



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the race-fences round's root-isolation sweep + fetcher fence + preflight WARN (source pins + behavioral)
# (was tests/webui/test_v2209_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the root-isolation sweep ─────────────────────────────────────────────

class TestV2209RootIsolation:
    def test_proventos_carries_the_root_in_its_keys(self):
        """G15 — the events cache and the self-heal flags are (root,
        ticker)-scoped: a data-root switch is a miss (never the
        previous root's cached events) and re-arms the heal."""
        src = (REPO / "webui" / "services" / "proventos.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "self._events_cache: dict[tuple[str, str]," in src
        assert "self._selfheal_tried: dict[tuple[str, str], bool] = {}" in src
        assert "key = (_data_root_key(), tk)" in src

    def test_adj_cache_captures_the_root_once(self):
        """G16 — the _ADJ_CACHE key is CAPTURED ONCE (a root switch
        mid-computation must not store root A's snapshot under root
        B's identity)."""
        src = (REPO / "webui" / "services" / "portfolio_provents.py"
               ).read_text(encoding="utf-8")
        assert 'cache_key = _data_root_key() + "|" + scope' in src
        assert "hit = _ADJ_CACHE.get(cache_key)" in src
        assert "_ADJ_CACHE[cache_key] = " in src
        # ONE resolve, not one per read/write
        assert src.count("_data_root_key() + \"|\" + scope") == 1

    def test_the_fund_memos_carry_the_root(self):
        """G17 — _FUND_MEMO and _FIN_TTM_MEMO are root-prefixed (the
        root is captured ONCE per walk and shared with the TTM
        memo)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "root_key = _data_root_key()" in src
        assert "_FUND_MEMO.get((root_key, tuple(watch)))" in src
        assert "_FIN_TTM_MEMO.get((root_key, tk))" in src

    def test_the_sequencer_pins_the_origin_path_into_the_worker(self):
        """G14 — the spawn used to re-resolve the root itself (a
        TOCTOU window); the worker now owns EXACTLY the path the
        check verified, and the inflight dedup is (path, ticker)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "origin_path = _portfolio_path()" in src
        assert "self._spawn_meta_refresh(tk, origin_path)" in src
        assert "def _spawn_meta_refresh(self, ticker: str," in src
        assert "origin_path: Path | None = None) -> None:" in src
        assert "self._meta_inflight: set[tuple[str, str]] = set()" in src
        assert "inflight_key = (str(origin_path), ticker)" in src
        assert "self._meta_inflight.add(inflight_key)" in src
        assert "self._meta_inflight.discard(inflight_key)" in src

    def test_the_home_memo_signature_carries_the_root(self):
        """G18 — the Painel memo's signature appends the resolved data
        root (a root switch is a different payload, never a memo hit
        from the previous root)."""
        src = (REPO / "webui" / "services" / "home.py"
               ).read_text(encoding="utf-8")
        assert "def _data_root_key() -> str:" in src
        assert "_data_root_key())" in src.split("def overview")[1][:2000]


# ── the fetcher: the generation fence completed + the preflight WARN ────

class TestV2209FetcherFence:
    def test_the_marks_are_atomic_inside_the_lock(self):
        """G11 — check-then-mutate under ONE lock acquisition (the old
        pre-check outside the block raced a mid-flight reset into the
        fresh health book)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        for mark in ("_mark_odata_suspect", "_mark_transport_used",
                     "_mark_transport_error"):
            body = src.split(f"def {mark}(")[1].split("def _pick_transport")[0]
            assert "with _transport_lock:" in body
            assert 'if gen is not None and _transport_state["generation"] != gen:' \
                in body
            # the old OUTSIDE pre-check (code-indent — the docstring's
            # own backticked quote of it must not count)
            assert '\n        if not _gen_fresh(gen): return' not in body

    def test_fetch_full_threads_the_generation(self):
        """G12 — _fetch_full takes gen= and every health-book stamp
        inside it carries the caller's captured generation (the marks
        used to run with gen=None — the fence DISABLED)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        assert "def _fetch_full(code: int, chunks: list[tuple[str, str]],\n" \
               "                transport: str, mode: str = \"auto\",\n" \
               "                gen: int | None = None) -> dict:" in src
        assert "_mark_transport_used(transport, gen)  # [v2.2.0.9] G12" in src
        # fetch_series passes the capture on the primary AND both hops
        assert "result = _fetch_full(code, chunks, transport, mode, gen)" \
            in src
        assert 'fallback = _fetch_full(code, chunks, "legacy", mode, gen)' \
            in src
        assert 'fallback = _fetch_full(code, chunks, "odata", mode, gen)' \
            in src

    def test_search_remote_captures_the_generation(self):
        """G13 — the search captures gen at entry and every mark below
        rides it (a raced reset discards the stale observation)."""
        src = (REPO / "data_sources" / "bcb" / "sgs" / "fetcher.py"
               ).read_text(encoding="utf-8")
        search = src.split("def search_remote(")[1].split(
            "def fetch_series_concurrent")[0]
        assert "gen = _generation_now()" in search
        assert "_mark_transport_error(\"odata\", gen)" in search
        assert "_mark_odata_suspect(gen)" in search
        assert "_mark_transport_used(\"odata\", gen)" in search

    def test_the_preflight_auto_warn_branch(self):
        """G10 — auto + gate open + NOT suspect + a recent non-suspect
        OData error → the honest WARN (the old verdict answered an
        unqualified OK while the book held the failure)."""
        src = (REPO / "webui" / "services" / "preflight.py"
               ).read_text(encoding="utf-8")
        assert 'if ts["gate_open"] and not ts["suspect"] and odata_down:' \
            in src
        assert "a última tentativa OData FALHOU" in src


# ── BEHAVIORAL: the fetcher fence ────────────────────────────────────────

class TestV2209FetcherFenceBehavior:
    """A stale-generation mark must never land in the fresh book."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_stale_generation_mark_does_not_land(self):
        import data_sources.bcb.sgs.fetcher as f
        gen = f._generation_now()
        f.reset_transport_state()      # the reset bumps the generation
        assert f._gen_fresh(gen) is False
        # the raced fetch's observations die at the fence — the fresh
        # book stays clean (ok_at AND error_at)
        f._mark_transport_used("odata", gen)
        f._mark_transport_error("odata", gen)
        f._mark_odata_suspect(gen)
        ts = f.transport_status()
        assert ts["ok_at"]["odata"] == 0.0
        assert ts["error_at"]["odata"] == 0.0
        assert ts["suspect"] is False
        # the CURRENT generation lands
        f._mark_transport_used("odata", f._generation_now())
        assert f.transport_status()["ok_at"]["odata"] > 0.0

    def test_search_remote_is_gen_fenced(self):
        """A search that raced a reset cannot stamp the fresh book
        either (G13 — the search captures its generation at entry)."""
        import data_sources.bcb.sgs.fetcher as f
        gen = f._generation_now()
        f.reset_transport_state()
        assert f._gen_fresh(gen) is False
        # emulate the raced search's own marks with the STALE gen (the
        # exact calls search_remote's error path makes)
        f._mark_transport_error("odata", gen)
        f._mark_odata_suspect(gen)
        assert f.transport_status()["error_at"]["odata"] == 0.0
        assert f.transport_status()["suspect"] is False


# ── BEHAVIORAL: the preflight auto WARN ─────────────────────────────────

class TestV2209PreflightBehavior:
    """G10 — the seeded health book drives the WARN verdict."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_the_auto_warn_fires_on_a_seeded_book(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        # gate open + NOT suspect + a recent non-suspect OData error:
        # seed the book directly (the preflight reads transport_status)
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        with f._transport_lock:
            f._transport_state["suspect_until"] = 0.0
            f._transport_state["error_at"]["odata"] = time.time()
            f._transport_state["ok_at"]["odata"] = 0.0
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "a última tentativa OData FALHOU" in c["detail"]

    def test_a_suspect_book_still_tells_its_own_story(self, monkeypatch):
        """suspect==True never reaches the G10 branch (the suspect
        branches own that verdict — here: a plain OK with the re-probe
        note)."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        with f._transport_lock:
            f._transport_state["suspect_until"] = time.time() + 600.0
            f._transport_state["error_at"]["odata"] = time.time()
            f._transport_state["ok_at"]["odata"] = 0.0
        from webui.services.preflight import PreflightService
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"
        assert "OData suspeito" in c["detail"]



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fixes round's engine half (root-isolation sweep + SGS fetcher/nextLink hardening + the 20y sync backfill + the meta-backfill re-arm + the rev= sweep + conftest resets)
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the root-isolation sweep (behavioral: two roots, no cross hit) ─────────

class TestV22010RootIsolationSweep:
    """Every root-keyed cache this round touched: a different resolved
    root is a different KEY (the v2209 _events_cache convention — seed
    under root A, resolve root B, assert the miss)."""

    def _roots(self, monkeypatch, tmp_path):
        """Resolve roots A and B through the ONE catalog chain (the
        monkeypatched resolver also redirects every DB read under it,
        so the walks below stay hermetic)."""
        from data_sources._base import catalog
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (root_a, "t"))
        return str(root_a), str(root_b), catalog

    def test_split_factor_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.proventos as prov
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        # seed root A's chain directly (the v2209 seeding convention)
        prov._SPLIT_FACTOR_CACHE.clear()
        prov._SPLIT_FACTOR_CACHE[(root_a, "PETR4")] = [("2008-06-02", 2.0)]
        # root B resolves → its OWN key, never root A's chain
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        chain_b = prov._split_factor_chain("PETR4")
        assert chain_b == []                      # no cross-root hit
        assert prov._SPLIT_FACTOR_CACHE[(root_a, "PETR4")] == \
            [("2008-06-02", 2.0)]                 # A's entry survives
        assert (root_b, "PETR4") in prov._SPLIT_FACTOR_CACHE
        prov._SPLIT_FACTOR_CACHE.clear()

    def test_instrument_cache_is_root_keyed(self, tmp_path, monkeypatch):
        from data_sources.b3.cotahist import query_engine as qe
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        qe._INSTRUMENT_CACHE.clear()
        qe._INSTRUMENT_CACHE[(root_a, "HGBS11")] = \
            {"bdi": 12, "kind": "FII", "is_unit": False}
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        # root B has no cotahist (tmp) → the honest UNKNOWN class, never
        # root A's cached FII verdict
        assert qe.instrument_class("HGBS11") == \
            {"bdi": None, "kind": None, "is_unit": False}
        assert qe._INSTRUMENT_CACHE[(root_a, "HGBS11")]["kind"] == "FII"
        qe._INSTRUMENT_CACHE.clear()

    def test_header_memo_and_inflight_are_root_keyed(self, tmp_path,
                                                     monkeypatch):
        import webui.services.company as comp
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        comp._HEADER_MEMO.clear()
        comp._HEADER_INFLIGHT.clear()
        builds: list[str] = []
        monkeypatch.setattr(
            comp, "build_company_header",
            lambda tk: builds.append(tk) or {"ticker": tk})
        # root A builds once; the waiter under root A rides the memo
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert builds == ["PETR4"]
        assert (root_a, "PETR4") in comp._HEADER_MEMO
        # root B is a MISS — its own build, never root A's cached header
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert comp._memoized_header("PETR4") == {"ticker": "PETR4"}
        assert builds == ["PETR4", "PETR4"]
        assert (root_b, "PETR4") in comp._HEADER_MEMO
        comp._HEADER_MEMO.clear()
        comp._HEADER_INFLIGHT.clear()

    def test_px_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        import skills.cvm.calculations.engines.price as price_mod
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._px_cache.clear()
        closes = {"v": 10.0}

        def _fake_series(tk, d_from, d_to):
            return [{"date": "2026-01-05", "close": closes["v"]}]

        monkeypatch.setattr(price_mod, "price_series", _fake_series)
        _, got_a = pp._price_map("PETR4", "2026-01-01", "2026-01-31")
        assert got_a == [10.0]
        assert (root_a, "PETR4", "2026-01-01", "2026-01-31") in pp._px_cache
        # root B: a fresh read (the fake now answers 20.0) — never root
        # A's cached 10.0
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        closes["v"] = 20.0
        _, got_b = pp._price_map("PETR4", "2026-01-01", "2026-01-31")
        assert got_b == [20.0]
        assert (root_b, "PETR4", "2026-01-01", "2026-01-31") in pp._px_cache
        pp._px_cache.clear()

    def test_cdi_cache_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        import data_sources.bcb.sgs.query_engine as sgs_qe
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._cdi_cache.clear()

        def _fake_series(code, start="", end=""):
            return {"status": "ok", "observations": [
                {"ref_date": "2026-01-05", "value": 0.05}]}

        monkeypatch.setattr(sgs_qe, "series", _fake_series)
        pp._cdi_daily("2026-01-01", "2026-01-31")
        assert (root_a, "2026-01-01", "2026-01-31") in pp._cdi_cache
        # root B is a different key — the A entry never serves it
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert (root_b, "2026-01-01", "2026-01-31") not in pp._cdi_cache
        pp._cdi_daily("2026-01-01", "2026-01-31")
        assert (root_b, "2026-01-01", "2026-01-31") in pp._cdi_cache
        assert len(pp._cdi_cache) == 2
        pp._cdi_cache.clear()

    def test_darf_cache_nests_by_root(self, tmp_path, monkeypatch):
        import webui.services.portfolio_perf as pp
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        pp._darf_cache.clear()
        sentinel = [{"month": "2026-01", "value": 123.45}]
        pp._darf_cache[root_a] = {"when": time.monotonic(),
                                   "rows": sentinel}
        # root A's window answers the sentinel (the TTL hit)
        assert pp._open_darf_events() is sentinel
        # root B never reads root A's agenda
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        rows_b = pp._open_darf_events()
        assert rows_b is not sentinel
        assert pp._darf_cache[root_a]["rows"] is sentinel
        pp._darf_cache.clear()

    def test_class_memo_is_root_keyed(self, tmp_path, monkeypatch):
        import webui.services.ir_helper as irh
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        irh._class_memo.clear()
        irh._class_memo[(root_a, "HGBS11")] = "FII"
        # root B's key is a MISS — root A's verdict stays scoped
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        assert (root_b, "HGBS11") not in irh._class_memo
        assert irh._class_memo[(root_a, "HGBS11")] == "FII"
        irh._class_memo.clear()

    def test_events_memo_is_root_keyed(self, tmp_path, monkeypatch):
        import skills.cvm.calculations.engines.dividends as diveng
        root_a, root_b, catalog = self._roots(monkeypatch, tmp_path)
        diveng._events_memo.clear()
        seeded = [{"src": "b3", "type_key": "div", "rate": 1.0,
                   "date": "2026-01-05", "pay": "", "raw": {}}]
        diveng._events_memo[(root_a, "PETR4")] = (time.monotonic(), seeded)
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (Path(root_b), "t"))
        # root B has no b3/ddm DBs (tmp) → the honest EMPTY merge, never
        # root A's seeded events
        assert diveng._merged_events("PETR4") == []
        assert (root_a, "PETR4") in diveng._events_memo
        assert (root_b, "PETR4") in diveng._events_memo
        diveng._events_memo.clear()

    def test_the_local_helpers_shape(self):
        """The data_sources + skills twins are LOCAL (never a webui
        import — the layer boundary) and follow the canonical
        try/except shape."""
        for rel in ("data_sources/b3/cotahist/query_engine.py",
                    "skills/cvm/calculations/engines/dividends.py"):
            src = (REPO / rel).read_text(encoding="utf-8")
            assert "def _data_root_key() -> str:" in src, rel
            body = src.split("def _data_root_key() -> str:")[1]
            assert "from data_sources._base.catalog import " \
                   "resolve_data_root" in body, rel
            assert "from webui" not in body, rel


# ── the SGS fetcher hardening ──────────────────────────────────────────────

class TestV22010Fetcher:
    """The fetcher's five review fixes (the OData test suite's own
    FakeHTTP harness — fully mocked HTTP, no network)."""

    @pytest.fixture(autouse=True)
    def _clean_transport(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_parse_value_nan_inf_are_missing(self):
        import data_sources.bcb.sgs.fetcher as f
        for bad in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            assert f._parse_value(bad) is None, bad
        # normal floats keep flowing (dot AND comma shapes)
        assert f._parse_value("14.00") == 14.0
        assert f._parse_value("14,00") == 14.0
        assert f._parse_value(0.06) == 0.06
        assert f._parse_value("") is None
        assert f._parse_value(None) is None

    def test_the_d_results_wrapper_is_a_rows_payload(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        # the pure shape probe first…
        payload = {"d": {"results": [
            {"data": "2026-01-01", "valor": 0.05},
            {"data": "2026-01-02", "valor": 0.06}]}}
        assert f._extract_rows(payload) == payload["d"]["results"]
        # …then the whole walk: legacy OData v2 serves fine in a fetch
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([payload]))
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok"
        assert [o["value"] for o in r["observations"]] == [0.05, 0.06]

    def test_nextlink_pages_are_followed(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        _gate_open(monkeypatch, True)
        # [v2.2.0.11] F14 — the links must name an ALLOWED BCB host
        # (a plain https://sgs is refused now, so the walk would stop).
        page1 = {"value": [{"data": "2026-01-01", "valor": 0.05}],
                 "@odata.nextLink":
                     "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
                     "valores?page=2"}
        page2 = {"value": [{"data": "2026-01-02", "valor": 0.06}],
                 "@odata.nextLink":
                     "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
                     "valores?page=3"}
        page3 = {"value": [{"data": "2026-01-03", "valor": 0.07}]}
        fake = FakeHTTP([page1, page2, page3])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["count"] == 3
        assert [o["ref_date"] for o in r["observations"]] == [
            "2026-01-01", "2026-01-02", "2026-01-03"]
        # the pages rode the SAME transport/session (plain GETs on the
        # absolute links — all on the ALLOWED BCB host)
        assert [c[0] for c in fake.calls][1:] == [
            "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
            "valores?page=2",
            "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
            "valores?page=3"]

    def test_a_nextlink_failure_degrades_to_what_was_collected(
            self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, FakeResp, _gate_open)
        _gate_open(monkeypatch, True)
        page1 = {"value": [{"data": "2026-01-01", "valor": 0.05}],
                 "@odata.nextLink": "https://sgs/page2"}

        def _broken_get(url, *a, **kw):
            if "page2" in url:
                return FakeResp(None, 500)   # the page-2 hop dies
            return FakeResp(page1)

        monkeypatch.setattr(f.httpx, "get", _broken_get)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["count"] == 1   # page 1 only
        assert r["observations"][0]["ref_date"] == "2026-01-01"

    def test_the_cache_hit_generation_fence(self, monkeypatch):
        """A reset landing between the generation capture and the
        _cache_lock can no longer serve the pre-reset cached answer —
        the hit re-checks the fence and refetches."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS, _gate_open)
        _gate_open(monkeypatch, False)             # legacy transport
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([LEGACY_ROWS]))
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")  # prime
        # emulate the race: the fetch captures gen G, THEN a reset bumps
        # the generation (its clear_cache half still waiting on the
        # lock — the cache entry is still there for the hit to find)
        cur = f._generation_now()

        def _racing_generation():
            with f._transport_lock:
                f._transport_state["generation"] += 1
            return cur

        monkeypatch.setattr(f, "_generation_now", _racing_generation)
        fake = FakeHTTP([LEGACY_ROWS])              # the refetch
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok"
        assert len(fake.calls) == 1       # the stale hit was NOT served

    def test_renamed_search_fields_answer_formato_inesperado(
            self, monkeypatch):
        """Rows that carry NONE of the code+name vocabulary are a
        RENAME, not an empty catalog — the silent {"count": 0} answer
        is the data-loss bug this fixes."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, _gate_open)
        _gate_open(monkeypatch, True)
        payload = {"value": [{"codigoSerie": 11, "nomeSerie": "Selic"}]}
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([payload]))
        r = f.search_remote("Selic")
        assert r["status"] == "error"
        assert "Formato OData inesperado" in r["error"]
        assert "codigoSerie" in r["error"] and "nomeSerie" in r["error"]

    def test_the_default_window_is_20_years(self, monkeypatch):
        """The macro round's window — an empty start now fetches from
        today−20y (was 5y)."""
        import data_sources.bcb.sgs.fetcher as f
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS, _gate_open)
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([LEGACY_ROWS] * 4)   # a wide window → chunks
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11)               # start="" end=""
        assert r["status"] == "ok"
        floor = (datetime.now() - timedelta(days=20 * 365)
                 ).strftime("%Y-%m-%d")
        # the legacy transport speaks DD/MM/YYYY window params — the
        # first chunk's window starts at the 20y floor
        url, params = fake.calls[0]
        assert "api.bcb.gov.br" in url
        assert params["dataInicial"] == \
            datetime.strptime(floor, "%Y-%m-%d").strftime("%d/%m/%Y")
        # a 20y window rides the ~9.86y chunk splitter (3 chunks)
        assert len(fake.calls) == 3


# ── the sync engine's 20-year backfill ─────────────────────────────────────

class TestV22010SyncBackfill:
    def test_a_recent_db_backfills_to_20y(self, tmp_path, monkeypatch,
                                          caplog):
        """A DB whose earliest observation is YOUNGER than the 20y
        window triggers the one-time backfill: the series' fetch start
        moves back to today−20y (incremental + backfill in ONE fetch,
        absorbed by the same idempotent write pass). An OLDER series
        keeps its plain incremental start."""
        import data_sources.bcb.sgs.sync_engine as se
        db = tmp_path / "sgs.db"

        def _connect(read_only=True):
            c = sqlite3.connect(str(db))
            c.row_factory = sqlite3.Row
            return c

        # build the DB with the REAL schema helper, then seed:
        # 11 → earliest 2024 (recent → backfill), 433 → earliest 2006
        c = _connect(read_only=False)
        se.ensure_schema(c)
        c.executemany(
            "INSERT INTO series_observations "
            "(series_code, ref_date, value, synced_at) VALUES (?,?,?,?)",
            [(11, "2024-06-01", 10.5, "t"),
             (11, "2026-06-01", 10.9, "t"),
             (433, "2006-01-15", 0.4, "t"),
             (433, "2026-06-01", 0.3, "t")])
        c.commit()
        c.close()
        monkeypatch.setattr(se, "connect", _connect)

        starts: dict[int, str] = {}

        def _fake_fetch(code, start="", end="", force=False):
            starts[code] = start
            return {"status": "ok", "code": code, "observations": [
                {"ref_date": "2026-06-02", "value": 1.0}]}

        monkeypatch.setattr(se, "fetch_series", _fake_fetch)
        with caplog.at_level(logging.INFO, logger="bcb.sgs"):
            res = se.sync_all(force=False)
        assert res["status"] == "ok"
        floor = (datetime.now(timezone.utc) - timedelta(days=20 * 365)
                 ).strftime("%Y-%m-%d")
        # the recent series fetched from the 20y floor…
        assert starts[11] == floor
        assert any("Series 11: backfilling to 20y" in rec.message
                   for rec in caplog.records)
        # …the older-than-20y series kept its plain incremental start
        assert starts[433] == "2026-06-01"
        # a series with NO rows at all still starts empty (full fetch)
        assert starts.get(12, "") == ""

    def test_the_backfill_never_fails_the_sync(self, tmp_path, monkeypatch):
        """A MIN-read blow-up on one series keeps that series' plain
        incremental start — the backfill is an enhancement, never a
        failure mode."""
        import data_sources.bcb.sgs.sync_engine as se
        db = tmp_path / "sgs.db"

        def _connect(read_only=True):
            c = sqlite3.connect(str(db))
            c.row_factory = sqlite3.Row
            return c

        c = _connect(read_only=False)
        se.ensure_schema(c)
        c.execute(
            "INSERT INTO series_observations "
            "(series_code, ref_date, value, synced_at) VALUES (?,?,?,?)",
            (11, "2024-06-01", 10.5, "t"))
        c.commit()
        c.close()
        monkeypatch.setattr(se, "connect", _connect)

        def _boom(conn, code):
            raise RuntimeError("MIN read blew up")

        monkeypatch.setattr(se, "_get_earliest_ref_date", _boom)
        starts: dict[int, str] = {}

        def _fake_fetch(code, start="", end="", force=False):
            starts[code] = start
            return {"status": "ok", "code": code, "observations": []}

        monkeypatch.setattr(se, "fetch_series", _fake_fetch)
        res = se.sync_all(force=False)
        assert res["status"] == "ok"
        assert starts[11] == "2024-06-01"   # the plain incremental start


# ── the portfolio meta-backfill re-arm ─────────────────────────────────────

class TestV22010MetaBackfillRearm:
    def test_a_path_switch_rearms_the_backfill(self, tmp_path, monkeypatch):
        """The once-flag is PATH-SCOPED: after the walk completed under
        root A, a _maybe_reload() that swaps the loaded path (the root
        switch) re-arms the one-shot for root B's own book."""
        from core.config import cfg
        import webui.services.portfolio as pfmod
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        root_a.mkdir(parents=True, exist_ok=True)
        root_b.mkdir(parents=True, exist_ok=True)
        monkeypatch.delenv("WEBUI_DATA_ROOT", raising=False)
        monkeypatch.setattr(cfg, "memory_root", str(root_a), raising=False)

        svc = pfmod.PortfolioService()
        calls: list[str] = []
        monkeypatch.setattr(
            svc, "_spawn_meta_refresh",
            lambda tk, origin_path=None: calls.append(tk))
        svc._store["tickers"] = {"ZZZZ4": {"name": "", "sector": "",
                                           "updated_at": ""}}
        svc._save()                       # webui_portfolio.json under A
        svc._snapshot()                   # the walk fires under root A
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not calls:
            time.sleep(0.02)
        assert calls == ["ZZZZ4"]
        assert svc._meta_backfill_done_for == str(pfmod._portfolio_path())

        # ── the root switch: root B's OWN file loads ──
        monkeypatch.setattr(cfg, "memory_root", str(root_b), raising=False)
        svc_b = pfmod.PortfolioService()
        svc_b._store["tickers"] = {"YYYY4": {"name": "", "sector": "",
                                             "updated_at": ""}}
        svc_b._save()                     # webui_portfolio.json under B
        calls.clear()
        svc._maybe_reload()               # the identity swap loads path B
        assert svc._meta_backfill_done_for is None     # RE-ARMED
        svc._snapshot()                   # root B's own walk fires
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not calls:
            time.sleep(0.02)
        assert calls == ["YYYY4"]

    def test_the_reload_reset_hooks_the_identity_swap(self):
        """The reset hooks live where _maybe_reload swaps the loaded
        identity (the successful re-parse + the missing-file wipe)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "self._meta_backfill_done_for: str | None = None" in src
        assert "if self._loaded_path != path:" in src
        assert "if self._meta_backfill_done_for == str(origin_path):" in src


# ── the rev= sweep (the source-pin convention — v2209's own style) ─────────

class TestV22010RevSweep:
    """Every lock-free _snapshot() walker passes snap["rev"] into
    _replay_for — a mutation between the snapshot and the replay can
    neither serve nor publish a stale walk under the new revision."""

    def test_every_snapshot_caller_pins_the_snapshot_rev(self):
        pins = {
            "webui/services/home.py": [
                'svc._replay_for(aid, acc_txs, rev=snap["rev"])',
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                            '
                'rev=snap["rev"])',
                '_psvc()._replay_for(\n'
                '                        aid, _atxs, rev=_psnap["rev"])',
            ],
            "webui/services/portfolio_views.py": [
                'svc._replay_for(acc["id"], acc_txs, rev=snap["rev"])[0]',
            ],
            "webui/services/shareholders.py": [
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                                '
                'rev=snap["rev"])',
            ],
            "webui/services/portfolio_provents.py": [
                'svc._replay_for(\n'
                '            acc["id"], acc_txs, rev=snap["rev"])[0]',
                'by_acc.get(acc["id"]) or [],\n'
                '                        rev=snap["rev"])',
                'svc._replay_for(acc["id"], acc_txs,\n'
                '                                       rev=snap["rev"])',
                'rev=snap["rev"])[0].get(tk)',
            ],
            "webui/services/options.py": [
                'portfolio_service._replay_for(\n'
                '                acc["id"], acc_txs, rev=snap["rev"])',
            ],
        }
        for rel, needles in pins.items():
            src = (REPO / rel).read_text(encoding="utf-8")
            for needle in needles:
                assert needle in src, f"{rel}: missing {needle!r}"

    def test_the_snapshot_caller_count_matches_the_sweep(self):
        """13 snapshot-based callers + the store-based one in portfolio
        (all of them carry a rev= now). [v2.2.0.13] home.py grew the
        🧪 sim card's own held-tickers replay (the Painel widget).
        [v2.2.1.12] the 💼 resumo card's own replay MOVED to
        portfolio_perf.resumo_report (the shared walk the widget's
        /resumo route rides) — home.py 5 → 4, portfolio_perf 5 → 6.
        [v2.2.1.17] resumo_batch's union pass added the seventh
        (the directory's one-walk read — the .17 round's own miss,
        fixed in .18)."""
        for rel, expected in (
            ("webui/services/home.py", 4),
            ("webui/services/portfolio_perf.py", 7),
            ("webui/services/portfolio_views.py", 2),
            ("webui/services/shareholders.py", 1),
            ("webui/services/portfolio_provents.py", 5),
            ("webui/services/options.py", 1),
        ):
            src = (REPO / rel).read_text(encoding="utf-8")
            assert src.count('_replay_for(') == expected, rel
        # the store-based caller (under lock) pins the live rev too
        psrc = (REPO / "webui" / "services" / "portfolio.py"
                ).read_text(encoding="utf-8")
        assert 'self._replay_for(aid, txs, rev=self._rev)' in psrc


# ── the conftest reset list (the determinism contract) ─────────────────────

class TestV22010ConftestResets:
    def test_every_new_cache_rides_the_reset(self):
        src = (REPO / "tests" / "webui" / "conftest.py"
               ).read_text(encoding="utf-8")
        for pin in ("provmod._SPLIT_FACTOR_CACHE.clear()",
                    "_cotqe._INSTRUMENT_CACHE.clear()",
                    "compmod._HEADER_MEMO.clear()",
                    "compmod._HEADER_INFLIGHT.clear()",
                    "irmod._class_memo.clear()",
                    "diveng._events_memo.clear()",
                    "pfperf._darf_cache.clear()",
                    "_api._tickers_service._section_memo.clear()",
                    "_api._tickers_service._snap_memo.clear()"):
            assert pin in src, pin


# ── [v2.2.0.11] openai F9/F10 — THE LIVE-HISTORY MEMO'S ROOT ISOLATION ──────

def test_the_live_history_memo_never_serves_across_roots(tmp_path,
                                                          monkeypatch):
    """The memo keys on the resolved DATA ROOT: two roots with the same
    (scope, day, rev) must never share an entry — root A's walk can
    never serve as root B's "fresh" 90s answer (the conftest reset
    clears the memo, so the isolation is the key's own contract)."""
    import data_sources._base.catalog as catalog
    import webui.services.portfolio_perf as pf

    def _root(root):
        monkeypatch.setattr(
            catalog, "resolve_data_root",
            lambda: (str(root), "test"))

    a, b = tmp_path / "a", tmp_path / "b"
    _root(a)
    key_a = ("all", "2026-12-11", 7, str(a))
    _root(b)
    key_b = ("all", "2026-12-11", 7, str(b))
    assert key_a != key_b
    assert str(a) not in str(key_b) and str(b) not in str(key_a)
    # the memo + the lock registry accept both keys side by side
    with pf._LIVEHIST_MEMO_REGISTRY_LOCK:
        pf._LIVEHIST_MEMO[key_a] = (0.0, {"marker": "a"})
        pf._LIVEHIST_MEMO[key_b] = (0.0, {"marker": "b"})
        assert pf._LIVEHIST_MEMO[key_a][1]["marker"] == "a"
        assert pf._LIVEHIST_MEMO[key_b][1]["marker"] == "b"
        pf._LIVEHIST_MEMO.clear()
        pf._LIVEHIST_MEMO_LOCKS.clear()


# ── [v2.2.0.11] openai F14 — THE NEXTLINK DESTINATION ALLOW-LIST ────────────

def test_a_nextlink_to_a_foreign_host_is_refused(monkeypatch):
    """A server-provided @odata.nextLink steering at a non-BCB host (the
    SSRF hole) stops the walk: the collected rows survive, the walk
    answers complete=False, and NO request ever leaves for the foreign
    destination."""
    import data_sources.bcb.sgs.fetcher as f

    calls = []

    class _Resp:
        def __init__(self, payload):
            self._payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self._payload

    def fake_get(url, params=None, **kw):
        calls.append(url)
        return _Resp({"value": [{"data": "2026-01-02", "valor": 0.06}]})

    monkeypatch.setattr(f.httpx, "get", fake_get)
    rows, complete = f._follow_next_links(
        {"value": [{"data": "2026-01-01", "valor": 0.05}],
         "@odata.nextLink": "https://evil.example.com/steal"},
        [{"data": "2026-01-01", "valor": 0.05}])
    assert complete is False
    assert len(rows) == 1                     # only page one survived
    assert calls == []                        # nothing left for the host
    assert f._nextlink_allowed("https://www3.bcb.gov.br/x") is True
    assert f._nextlink_allowed("https://api.bcb.gov.br/x") is True
    assert f._nextlink_allowed("http://www3.bcb.gov.br/x") is False
    assert f._nextlink_allowed("https://evil.example.com/x") is False


# ── [v2.2.0.11] openai F15 — A PARTIAL WALK IS NEVER A SILENT OK ───────────

def test_a_partial_nextlink_walk_never_publishes_to_the_cache(monkeypatch):
    """A walk that stops early (a refused/failed page) answers
    partial=True and fetch_series refuses to CACHE it — a truncated
    window must never come back as the fresh answer inside the TTL."""
    import data_sources.bcb.sgs.fetcher as f
    from tests.data_sources.bcb.sgs.test_fetcher_odata import (
        FakeHTTP, _gate_open)
    _gate_open(monkeypatch, True)

    page1 = {"value": [{"data": "2026-01-01", "valor": 0.05}],
             "@odata.nextLink": "https://evil.example.com/page2"}
    monkeypatch.setattr(f.httpx, "get", FakeHTTP([page1]))
    r = f.fetch_series(11, start="2026-01-01", end="2026-01-31",
                       force=True)
    assert r["status"] == "ok"
    assert r.get("partial") is True
    assert "incomplete" in r.get("partial_note", "")
    # and the cache never carried it
    with f._cache_lock:
        assert not [k for k in f._cache if k.startswith("series:11:")]


# ── N. recent_sessions — the market session calendar ───────────────────────

class TestV2214RecentSessions:
    """[v2.2.1.14] The resumo mês baseline's calendar — the last n
    sessions (the dates ANY security printed, ASC, the DB's own latest
    — never today's clock)."""

    def test_reads_the_dbs_own_latest_sessions_asc(self, cotahist_db):
        _seed(cotahist_db, [
            ("2026-11-17", "PETR4", 2, 39.00, 40.00, 39.50),
            ("2026-11-18", "PETR4", 2, 38.00, 38.20, 37.10),
            ("2026-11-19", "PETR4", 2, 37.00, 37.40, 36.90),
        ])
        res = recent_sessions(2)
        assert res["status"] == "ok"
        assert res["sessions"] == ["2026-11-18", "2026-11-19"]

    def test_a_fractional_only_session_still_counts(self, cotahist_db):
        """[v2.2.1.16 · deepseek 2] the calendar rides the QUOTE
        universe's own scope — a refdate that exists ONLY as a
        fractional-market print (or a DIR/REC stub) is NOT a session
        of the share-like calendar: it used to shift the resumo's
        21-session window by one phantom session (every ticker's mês
        baseline fell one session older than the market's own)."""
        _seed(cotahist_db, [
            ("2026-11-18", "PETR4F", 96, 38.00, None, None, 70),
            ("2026-11-19", "PETR4", 2, 37.00, 37.40, 36.90),
        ])
        res = recent_sessions(5)
        assert res["status"] == "ok"
        # the share-like session only — the fractional-only refdate
        # never made the calendar
        assert res["sessions"] == ["2026-11-19"]

    def test_n_bigger_than_the_table_answers_what_exists(
            self, cotahist_db):
        _seed(cotahist_db, [
            ("2026-11-18", "PETR4", 2, 38.00, None, None),
            ("2026-11-19", "PETR4", 2, 37.00, None, None),
        ])
        res = recent_sessions(22)
        assert res["status"] == "ok"
        assert res["sessions"] == ["2026-11-18", "2026-11-19"]

    def test_an_empty_table_answers_not_found(self, cotahist_db):
        res = recent_sessions(22)
        assert res["status"] == "not_found"
        assert res["sessions"] == []
