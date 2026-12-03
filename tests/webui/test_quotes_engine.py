"""tests/webui/test_quotes_engine.py — the COTAHIST quotes query-engine
area (data_sources.b3.cotahist.query_engine).

The v1.28.3 engine reads the two surfaces the Painel's ticker cards
and the ⭐ observados table consume:

  1. QUOTES_FOR — the day range: the quote's OWN last-session high/low
     rides the row (the observados' Mín/Máx (dia) columns), the
     prev-close join stays anchored, NULL high/low degrade to None
     (never a fake 0.0), and the share-like universe (ETF/FII/BDR
     included, fractional market out) is unchanged.
  2. SERIES_52W — the ticker cards' chart series: the window anchors on
     the DB's OWN latest refdate, the series is date-ASC, resampled to
     ≤40 points with the LAST close always kept (the price tag's
     anchor), absent symbols simply missing.

Run:  python -m pytest tests/webui/test_quotes_engine.py -v
"""
from __future__ import annotations

from tests.webui.conftest import cotahist_db  # noqa: F401

# Import query_engine AT COLLECTION TIME, before any fixture patches
# catalog.connect: query_engine binds `connect` at ITS import, so a
# first import inside a fixture-patched test would freeze that test's
# mock_connect (a closure over ONE tmp db) into the module forever —
# every later test would silently read the first test's database. (The
# former test_v128_3_scheme.py dodged this by accident — home.py
# imported query_engine long before its TestSeries52w ran; now both
# classes share this ONE collection-time import.)
from data_sources.b3.cotahist.query_engine import quotes_for  # noqa: E402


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
