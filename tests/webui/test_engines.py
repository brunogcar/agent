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
from data_sources.b3.cotahist.query_engine import quotes_for
from pathlib import Path
from types import ModuleType
import data_sources.quotes.live as live
import os
import pytest
import re
import sqlite3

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
                src.append(open(Path(dirpath) / fn,
                                encoding="utf-8-sig").read())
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
