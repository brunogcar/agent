"""tests/webui/test_live_quotes.py — the LIVE quote chain's own tests.

[v2.0.19] The round that made the chain real: FIVE sources (Yahoo with a
cookie bootstrap + bar-based prev close, TradingView batch, Binance,
Stooq, brapi), parallel per-key fetches inside a deadline, a negative
cache, per-failure warning logs — the v2.0.18 chain had NO direct tests
(openai's coverage note: test_home stubs _live_quotes, so the chain
itself was never exercised). These tests stub each SOURCE (no network)
and pin the contracts that matter.
"""
from __future__ import annotations

import data_sources.quotes.live as live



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
    first phase burning the 15s (a stalled Yahoo) leaves NO fresh
    allowance for the tail (the TradingView batch is skipped with the
    honest log line; the tail marks its keys prazo-esgotado). The old
    code granted each _parallel() its own fresh 15s."""
    import time as _time
    t0 = {"v": None}

    def stall_yahoo(sym):
        # burn the whole 15s budget in phase 1
        _time.sleep(15.5)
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
    # the CALL returns near its own 15s budget — not 2×15s
    assert took < 2 * live._DEADLINE, took
    # the tail keys degrade (or land via binance on its own 4s call)
    assert res["status"] == "ok"
    assert "ibov" in res["missing"]
