"""data_sources/b3/cotahist/query_engine.py -- Query COTAHIST data.

Read-only queries against cotahist.db:
  - query(ticker, date_from, date_to, year, limit) — OHLCV history
  - market_snapshot() — latest-session close + previous close per symbol
    (the WebUI landing page rankings: most traded / gainers / losers;
    quote enrichment for index constituents) [v1.19]
  - quotes_for(symbols) — same quote shape for a GIVEN symbol list, each
    at its OWN last session (portfolio valuation: illiquid papers silent
    for 10+ sessions still get their last traded price) [v1.21]
  - range_52w(symbols) — trailing-52-week high/low per symbol (the
    Painel's Tickers Observados "Máx/Mín 52 sem" columns) [v1.28.3]
  - series_52w(symbols) — trailing-52-week close series per symbol,
    resampled to ≤40 points (the Painel ticker cards' sparklines) [v1.28.3]
  - DB stats (years synced, row counts, date range)
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from data_sources.b3.cotahist.catalog import connect, db_path, BDI_SHARE_LIKE

# B3 share-like symbols (PETR4, BOVA11, AAPL34, B3SA3…) — the same shape
# the WebUI ticker validation uses. Filters option series (PETRF274 —
# 3 trailing digits) and malformed codes out of the market-wide snapshot.
# [v1.28.6] Stem digits are legal (B3SA3, A1MD34) — the old letters-only
# stem silently dropped B3SA3 from every quote surface (IBOV Top-10,
# ticker cards, carteira quotes). The shape alone can't tell an option
# from a digit-stem share, so _symbol_ok() adds the old contract back:
# a 3+ consecutive-digit run is an option strike (PETRF274) — rejected.
_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$")
_OPT_STRIKE_RE = re.compile(r"\d{3}")


def _symbol_ok(t: str) -> bool:
    """Share-like shape: the stem-digit pattern MINUS option series."""
    return bool(_SYMBOL_RE.match(t)) and not _OPT_STRIKE_RE.search(t)


# [v1.28.2] The quotable universe in the WHERE clauses below — the share-like
# BDI set as an SQL IN list ("bdi_code = 2" was the old scope: equities only,
# which silently hid ETFs — BDI 14 — from the landing page's BOVA11/SMAL11/
# IVVB11 KPI row, and would have hidden the BDR rows too).
_BDI_IN = "(" + ",".join(str(c) for c in sorted(BDI_SHARE_LIKE)) + ")"

# [v2.0.20] DIR/REC (direitos e recibos de subscrição) ride the SAME
# symbol as the share in COTAHIST but are NOT the instrument — a
# stub-priced right row (R$ 0,40–0,60 on a share that trades at R$ 38)
# owned the 52-week MIN (the Painel's "Mín 52 sem R$ 0,40" on PETR4)
# and dented the sparkline series. Every share-like universe query
# below excludes them; the spec_code spelling is B3's own ('DIR/REC').
_NOT_DIRREC = ("AND (spec_code IS NULL OR "
                "UPPER(TRIM(spec_code)) NOT LIKE 'DIR/REC%')")


# [v2.1.6] THE INSTRUMENT CLASSIFICATION — minimax 1 + openai 6. The B3
# BDI code is the AUTHORITATIVE instrument class (2 = Ação · 12 = FII
# · 14 = ETF · 34/35/36 = BDR), and cotahist carries it on every row.
# The "ends with 11" suffix heuristic conflated Units with FIIs and
# ETFs (HGBS11/BOVA11 are NOT units — their price × share count is a
# legitimate market cap; KLBN11 IS a unit — bdi 2 + spec UNT — whose
# FRE share count is issuer-wide ON+PN and overstates the cap ~3–5×).
# A TRUE unit = bdi 2 AND spec_code starting "UNT".
# [v2.2.0.10] THE RESOLVED DATA ROOT JOINS THE KEY (the root-isolation
# contract — see _data_root_key just below): the classification reads
# the resolved root's own cotahist DB at fill time, so a data-root
# switch mid-process must never serve the previous root's class under
# the new root's tickers. Key: (resolved data root, ticker).
_INSTRUMENT_CACHE: dict[tuple[str, str], dict] = {}


def _data_root_key() -> str:
    """[v2.2.0.10] The resolved data root as a cache-signature component
    — the same helper shape webui/services/tickers.py carries (the
    canonical v2.2.0.9 root-isolation pattern). This is a data_sources
    layer: the import stays LOCAL to the try/except (never a webui
    import — that would be a layering violation/circular risk), and a
    resolution failure degrades to "" (the pre-contract behavior —
    every root reading the same bucket — instead of an error).
    """
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


def instrument_class(ticker: str) -> dict:
    """(cached) The BDI-based instrument classification for a ticker.

    Returns {"bdi": int|None, "kind": str|None, "is_unit": bool} —
    bdi/kind None when cotahist has no rows for the ticker (the caller
    decides its own fallback), kind in {"Ação", "FII", "ETF", "BDR"}.
    "is_unit" is True only for a true unit (bdi 2, spec UNT*).
    """
    tk = (ticker or "").strip().upper()
    if not tk:
        return {"bdi": None, "kind": None, "is_unit": False}
    # [v2.2.0.10] the resolved root rides the key (see the cache's
    # block comment) — a root switch is a MISS, never the previous
    # root's class.
    key = (_data_root_key(), tk)
    hit = _INSTRUMENT_CACHE.get(key)
    if hit is not None:
        return hit
    bdi: int | None = None
    is_unit = False
    kind_map = {2: "Ação", 12: "FII", 14: "ETF",
                34: "BDR", 35: "BDR", 36: "BDR"}
    try:
        conn = connect(read_only=True)
        try:
            row = conn.execute(
                "SELECT bdi_code, spec_code, COUNT(*) AS n FROM cotahist"
                " WHERE symbol = ? AND market_type IN (10, 20)" + " "
                + _NOT_DIRREC +
                " GROUP BY bdi_code ORDER BY n DESC LIMIT 1",
                (tk,)).fetchone()
            if row is not None:
                bdi = int(row[0]) if row[0] is not None else None
                spec = str(row[1] or "").strip().upper()
                is_unit = (bdi == 2 and spec.startswith("UNT"))
        finally:
            conn.close()
    except Exception:
        bdi = None
    out = {"bdi": bdi, "kind": kind_map.get(bdi), "is_unit": is_unit}
    _INSTRUMENT_CACHE[key] = out
    return out


def query(
    ticker: str = "",
    date_from: str = "",
    date_to: str = "",
    year: int = 0,
    limit: int = 100,
    market_type: int = 10,
) -> dict:
    """Query historical OHLCV from COTAHIST.

    Args:
        ticker: Ticker symbol (PETR4). Empty = all tickers.
        date_from: Start date YYYY-MM-DD.
        date_to: End date YYYY-MM-DD.
        year: Filter by year (e.g., 2025). Takes precedence over date_from/date_to.
        limit: Max rows. Default: 100.
        market_type: Filter by market type. 10=lote padrão (default, avoids
                     duplicate rows from fractional market). 0 = all market types.

    Returns:
        Dict with OHLCV rows.
    """
    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        conditions = []
        params: list = []

        if ticker:
            conditions.append("symbol = ?")
            params.append(ticker.strip().upper())

        if year:
            conditions.append("refdate LIKE ?")
            params.append(f"{year}%")
        else:
            if date_from:
                conditions.append("refdate >= ?")
                params.append(date_from)
            if date_to:
                conditions.append("refdate <= ?")
                params.append(date_to)

        # [v1.0.1] Filter by market_type to avoid duplicate rows (lote padrão vs fracionário)
        if market_type > 0:
            conditions.append("market_type = ?")
            params.append(market_type)

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        rows = conn.execute(
            f"""SELECT refdate, symbol, corp_name, open, high, low, close,
                      average, volume, trade_count, contracts, isin,
                      market_type, bdi_code, best_bid, best_ask
               FROM cotahist {where}
               ORDER BY refdate DESC, symbol
               LIMIT ?""",
            params + [limit],
        ).fetchall()

        if not rows:
            return {"status": "not_found", "count": 0, "rows": []}

        return {
            "status": "ok",
            "count": len(rows),
            "rows": [dict(r) for r in rows],
        }
    finally:
        conn.close()


# [v1.19 fix 1] The snapshot only needs each symbol's LATEST and PREVIOUS
# session — restricting the window functions to the last few sessions turns
# a whole-history scan (minutes on a multi-year cotahist.db) into an indexed
# sub-second query. 10 sessions is generous headroom: DENSE_RANK s=1/s=2
# within the window are the true latest/previous sessions for every symbol
# that traded in it (only symbols silent for 10+ sessions fall out — none
# of them belong on a landing-page ranking).
_SNAPSHOT_SESSIONS = 10


def market_snapshot() -> dict:
    """Latest-session snapshot for EVERY symbol — close + previous close.

    [WebUI v1.19] Powers the landing page rankings (most traded / maiores
    altas / maiores baixas) and the quote enrichment of the index top-10
    cards (value + variação vs previous close per constituent).

    Scope: lote padrão spot rows (market_type=10, bdi_code IN (2, 12, 14,
    34, 35, 36) — the share-like universe: stocks, units, FIIs, ETFs and
    BDRs, no subscription rights / split receipts / fractional-market
    duplicates, close > 0, share-like symbols only. [v1.28.2] the scope
    used to be bdi_code=2 (equities): the ETFs (BDI 14) never reached the
    quotes map, so the Painel's BOVA11/SMAL11/IVVB11 KPI row rendered
    empty and BDR rows (BDI 34/35/36, once synced) would have met the
    same fate; each symbol row now carries its ``bdi_code`` so the
    callers can slice the universe (the rankings stay equities-only, the
    BDR card scopes by ticker, the ETF row reads the three tickers).

    [v1.19 fix 1] PERF: the window functions originally ran over the WHOLE
    table — every session ever synced, all BDIs — which took minutes on a
    real multi-year cotahist.db (and the landing page fired it repeatedly).
    Now a cheap indexed ``DISTINCT refdate`` query takes the last
    ``_SNAPSHOT_SESSIONS`` sessions and the CTE is restricted to them
    (``refdate >= floor`` rides the idx_cotahist_refdate range scan).

    Returns::

        {
          "status": "ok",
          "session_date": "2026-11-20",       # latest session overall
          "symbols": [
            {"ticker": "PETR4", "name": "PETROBRAS PN N2",
             "bdi_code": 2,                       # 2=equity 12=FII 14=ETF
             "close": 34.5, "prev_close": 38.9,   # None when single-session
             "variation_pct": -11.31,             # None without prev_close
             "volume": 2.1e9, "trade_count": 88000},
            ...
          ]
        }

    "not_synced" when cotahist.db is missing; "not_found" when the table
    is empty. Rankings are the caller's job (presentation, not data).
    """
    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        # Step 1 — the last N sessions overall (reverse index scan on
        # idx_cotahist_refdate; microseconds even on a huge table).
        sessions = [
            r[0] for r in conn.execute(
                "SELECT DISTINCT refdate FROM cotahist "
                "ORDER BY refdate DESC LIMIT ?",
                (_SNAPSHOT_SESSIONS,),
            ).fetchall()
        ]
        if not sessions:
            return {"status": "not_found", "count": 0, "symbols": []}
        floor = min(sessions)

        # Step 2 — the ranked CTE, restricted to the recent window.
        rows = conn.execute(
            f"""
            WITH scoped AS (
              SELECT symbol, corp_name, refdate, bdi_code, close, volume, trade_count
              FROM cotahist
              WHERE market_type = 10 AND bdi_code IN {_BDI_IN}
                AND close IS NOT NULL AND close > 0
                AND refdate >= ?
                {_NOT_DIRREC}
            ),
            deduped AS (
              SELECT symbol, corp_name, refdate, bdi_code, close, volume, trade_count,
                     ROW_NUMBER() OVER (
                       PARTITION BY symbol, refdate
                       ORDER BY volume DESC, trade_count DESC) AS d,
                     DENSE_RANK() OVER (
                       PARTITION BY symbol ORDER BY refdate DESC) AS s
              FROM scoped
            )
            SELECT r1.symbol, r1.corp_name, r1.refdate, r1.bdi_code,
                   r1.close, r1.volume, r1.trade_count,
                   r2.close AS prev_close
            FROM deduped r1
            LEFT JOIN deduped r2
              ON r2.symbol = r1.symbol AND r2.s = 2 AND r2.d = 1
            WHERE r1.d = 1 AND r1.s = 1
            """,
            (floor,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {"status": "not_found", "count": 0, "symbols": []}

    symbols: list[dict] = []
    session_date = ""
    for r in rows:
        ticker = (r["symbol"] or "").strip().upper()
        if not _symbol_ok(ticker):
            continue
        close = float(r["close"])
        prev = float(r["prev_close"]) if r["prev_close"] else None
        variation = ((close / prev) - 1.0) * 100.0 if prev else None
        if r["refdate"] and r["refdate"] > session_date:
            session_date = r["refdate"]
        symbols.append({
            "ticker": ticker,
            "name": (r["corp_name"] or "").strip(),
            "bdi_code": int(r["bdi_code"]) if r["bdi_code"] else None,
            "close": close,
            "prev_close": prev,
            "variation_pct": variation,
            "volume": float(r["volume"]) if r["volume"] else 0.0,
            "trade_count": int(r["trade_count"]) if r["trade_count"] else 0,
        })

    return {
        "status": "ok",
        "session_date": session_date,
        "count": len(symbols),
        "symbols": symbols,
    }


# [v1.21] Portfolio quotes — latest + previous close for a GIVEN symbol
# list. market_snapshot() windows the scan to the last _SNAPSHOT_SESSIONS
# sessions (the landing-page rankings only care about actives); an
# illiquid paper silent for 10+ sessions falls out of that window, which
# is wrong for portfolio valuation (the LAST TRADED price is the honest
# "Valor Hoje"). This variant rides idx_cotahist_symbol instead: the
# filter IS the bound, so per-symbol window functions run over each
# symbol's own history (a few thousand rows each — sub-second for a
# whole portfolio). Same deduped CTE + row shape as market_snapshot().
def quotes_for(symbols: list[str]) -> dict:
    """Latest-session quote per requested symbol (own last session).

    [v1.28.2] Same share-like universe as market_snapshot() (equities,
    FIIs, ETFs, BDRs — bdi_code IN (2, 12, 14, 34, 35, 36)): a portfolio
    can hold any of them, and the old ``bdi_code = 2`` scope left ETF/FII/
    BDR positions quote-less.

    [v1.28.3] Each symbol ALSO carries its own last session's
    HIGH/LOW (``day_high``/``day_low``) — the Painel's ⭐ Tickers
    Observados "Mín (dia) / Máx (dia)" columns. NULL high/low (the
    fixture shape) degrades to None → "—".

    Returns the market_snapshot() symbols shape filtered to ``symbols``
    plus the day range::

        {"status": "ok",
         "symbols": [{"ticker": "POMO4", "name": "MARCOPOLO",
                      "bdi_code": 2,
                      "close": 2.44, "prev_close": 2.40,
                      "open": 2.41,
                      "variation_pct": 1.67,
                      "volume": 1.2e5, "trade_count": 340,
                      "day_high": 2.50, "day_low": 2.38}],
         "session_date": "2026-11-20"}    # latest refdate among the returns

    [v2.0.18] ``open`` joins the row (the ⭐ Tickers Observados
    "Abertura" column — the user's ask); NULL open degrades to None →
    "—" like the other quote fields.

    "not_synced" when cotahist.db is missing. Symbols with no rows are
    simply absent from ``symbols`` (the caller degrades per-ticker).
    Invalid shapes are dropped (the _symbol_ok guard).
    """
    wanted = sorted({(s or "").strip().upper() for s in symbols
                     if _symbol_ok((s or "").strip().upper())})
    if not wanted:
        return {"status": "ok", "session_date": "", "symbols": []}

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    out: list[dict] = []
    session_date = ""
    try:
        # SQLite's default host-parameter limit is 999 — chunk defensively.
        for i in range(0, len(wanted), 500):
            chunk = wanted[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""
                WITH scoped AS (
                  SELECT symbol, corp_name, refdate, bdi_code, close, high, low,
                         open, volume, trade_count
                  FROM cotahist
                  WHERE market_type = 10 AND bdi_code IN {_BDI_IN}
                    AND close IS NOT NULL AND close > 0
                    AND symbol IN ({marks})
                    {_NOT_DIRREC}
                ),
                deduped AS (
                  SELECT symbol, corp_name, refdate, bdi_code, close, high, low,
                         open, volume, trade_count,
                         ROW_NUMBER() OVER (
                           PARTITION BY symbol, refdate
                           ORDER BY volume DESC, trade_count DESC) AS d,
                         DENSE_RANK() OVER (
                           PARTITION BY symbol ORDER BY refdate DESC) AS s
                  FROM scoped
                )
                SELECT r1.symbol, r1.corp_name, r1.refdate, r1.bdi_code,
                       r1.close, r1.volume, r1.trade_count,
                       r1.high AS day_high, r1.low AS day_low,
                       r1.open AS open,
                       r2.close AS prev_close
                FROM deduped r1
                LEFT JOIN deduped r2
                  ON r2.symbol = r1.symbol AND r2.s = 2 AND r2.d = 1
                WHERE r1.d = 1 AND r1.s = 1
                """,
                chunk,
            ).fetchall()
            for r in rows:
                close = float(r["close"])
                prev = float(r["prev_close"]) if r["prev_close"] else None
                variation = ((close / prev) - 1.0) * 100.0 if prev else None
                if r["refdate"] and r["refdate"] > session_date:
                    session_date = r["refdate"]
                out.append({
                    "ticker": (r["symbol"] or "").strip().upper(),
                    "name": (r["corp_name"] or "").strip(),
                    "bdi_code": int(r["bdi_code"]) if r["bdi_code"] else None,
                    "close": close,
                    "prev_close": prev,
                    "variation_pct": variation,
                    "volume": float(r["volume"]) if r["volume"] else 0.0,
                    "trade_count": int(r["trade_count"]) if r["trade_count"] else 0,
                    # [v1.28.3] The OWN session's high/low — the
                    # Painel's ⭐ Tickers Observados "Mín/Máx (dia)"
                    # columns. NULL (the fixture shape) degrades to None
                    # → "—" on the row.
                    "day_high": float(r["day_high"]) if r["day_high"] else None,
                    "day_low": float(r["day_low"]) if r["day_low"] else None,
                    # [v2.0.18] The OWN session's OPEN — the ⭐ table's
                    # "Abertura" column (same NULL-degrades-to-None rule).
                    "open": float(r["open"]) if r["open"] else None,
                })
    finally:
        conn.close()

    return {"status": "ok", "session_date": session_date,
            "count": len(out), "symbols": out}


# [v1.28.3] The Painel's Tickers Observados gained "Máx/Mín 52 sem"
# columns — the trailing-52-week range per watched ticker. The window is
# anchored on the DB's OWN latest refdate (not the wall clock): a stale
# sync still yields the honest 52-week window of the data we have, and
# the query never depends on the machine's date.
_52W_DAYS = 365


def range_52w(symbols: list[str]) -> dict:
    """Trailing-52-week high + low for a GIVEN symbol list.

    Same universe as quotes_for() (lote padrão, share-like BDIs, close >
    0) plus ``high > 0 AND low > 0`` — a spurious zero print would own
    the MIN. Rows with NULL high/low (the fixture shape) are simply not
    aggregated by MAX/MIN.

    Returns::

        {"status": "ok",
         "symbols": [{"ticker": "PETR4", "high_52": 40.10, "low_52": 30.15},
                     ...],
         "window_from": "2025-11-26",   # cutoff actually used
         "ref_date": "2026-11-26"}      # the DB's latest refdate

    "not_synced" when cotahist.db is missing; symbols with no rows in
    the window are simply absent from ``symbols`` (the caller degrades
    per-ticker). Invalid shapes are dropped (the _symbol_ok guard).
    """
    wanted = sorted({(s or "").strip().upper() for s in symbols
                     if _symbol_ok((s or "").strip().upper())})
    if not wanted:
        return {"status": "ok", "symbols": [], "window_from": "",
                "ref_date": ""}

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        row = conn.execute(
            "SELECT MAX(refdate) AS latest FROM cotahist "
            "WHERE market_type = 10 AND bdi_code IN " + _BDI_IN
            + " " + _NOT_DIRREC + " "
        ).fetchone()
        latest = (row["latest"] if row else None) or ""
        if not latest:
            return {"status": "not_found", "symbols": [],
                    "window_from": "", "ref_date": ""}
        # latest is YYYY-MM-DD — the arithmetic rides Python's date.
        cutoff = (date.fromisoformat(latest) - timedelta(days=_52W_DAYS)
                  ).isoformat()

        out: list[dict] = []
        # SQLite's default host-parameter limit is 999 — chunk defensively.
        for i in range(0, len(wanted), 500):
            chunk = wanted[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""
                SELECT symbol, MAX(high) AS high_52, MIN(low) AS low_52
                FROM cotahist
                WHERE market_type = 10 AND bdi_code IN {_BDI_IN}
                  AND close IS NOT NULL AND close > 0
                  AND high IS NOT NULL AND high > 0
                  AND low IS NOT NULL AND low > 0
                  AND refdate >= ? AND symbol IN ({marks})
                  {_NOT_DIRREC}
                GROUP BY symbol
                """,
                [cutoff, *chunk],
            ).fetchall()
            for r in rows:
                out.append({
                    "ticker": (r["symbol"] or "").strip().upper(),
                    "high_52": float(r["high_52"]) if r["high_52"] else None,
                    "low_52": float(r["low_52"]) if r["low_52"] else None,
                })
    finally:
        conn.close()

    return {"status": "ok", "symbols": out,
            "window_from": cutoff, "ref_date": latest}


# [v1.28.3] The Painel's ticker KPI cards render a SPARKLINE of the
# trailing 52 weeks — the same window range_52w() aggregates, as the close
# SERIES instead of the high/low bounds. The resample cap keeps the payload
# light (12 cards × 40 points ≈ 480 floats — a full daily series would be
# ~3.000) while the line still reads as the year's shape: the stride
# sampling keeps the first point, every Nth close and ALWAYS the last one
# (the last close is the dot the price tag points at — it must be there).
_SERIES_MAX_POINTS = 40


def series_52w(symbols: list[str],
               max_points: int = _SERIES_MAX_POINTS) -> dict:
    """Trailing-52-week CLOSE series per symbol, resampled to max_points.

    Same universe and window anchor as range_52w() (lote padrão,
    share-like BDIs, close > 0, cutoff on the DB's OWN latest refdate —
    a stale sync still yields the honest window of the data we have).
    The series is ASCENDING by date and ends on the symbol's LAST close
    in the window (the sparkline's right edge = the quoted price).

    Returns::

        {"status": "ok",
         "symbols": [{"ticker": "PETR4",
                      "points": [38.10, 37.95, ...],   # ≤ max_points
                      "last": 38.10}, ...],            # points[-1]
         "window_from": "2025-11-26",   # cutoff actually used
         "ref_date": "2026-11-26"}      # the DB's latest refdate

    "not_synced" when cotahist.db is missing; symbols with no rows in
    the window are simply absent from ``symbols`` (the caller degrades
    per-ticker). Invalid shapes are dropped (the _symbol_ok guard).
    """
    wanted = sorted({(s or "").strip().upper() for s in symbols
                     if _symbol_ok((s or "").strip().upper())})
    if not wanted:
        return {"status": "ok", "symbols": [], "window_from": "",
                "ref_date": ""}

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    def _resample(closes: list[float]) -> list[float]:
        """Stride-sample to ≤ max_points, ALWAYS keeping first + last."""
        n = len(closes)
        if n <= max_points:
            return closes
        step = n / float(max_points)
        # max_points - 1 stride picks + the last close → ≤ max_points
        idxs = {int(i * step) for i in range(max_points - 1)}
        idxs.add(n - 1)          # the sparkline's dot = the last close
        return [closes[i] for i in sorted(idxs)]

    try:
        row = conn.execute(
            "SELECT MAX(refdate) AS latest FROM cotahist "
            "WHERE market_type = 10 AND bdi_code IN " + _BDI_IN
            + " " + _NOT_DIRREC + " "
        ).fetchone()
        latest = (row["latest"] if row else None) or ""
        if not latest:
            return {"status": "not_found", "symbols": [],
                    "window_from": "", "ref_date": ""}
        cutoff = (date.fromisoformat(latest) - timedelta(days=_52W_DAYS)
                  ).isoformat()

        out: list[dict] = []
        # SQLite's default host-parameter limit is 999 — chunk defensively.
        for i in range(0, len(wanted), 500):
            chunk = wanted[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""
                SELECT symbol, refdate, close
                FROM cotahist
                WHERE market_type = 10 AND bdi_code IN {_BDI_IN}
                  AND close IS NOT NULL AND close > 0
                  AND refdate >= ? AND symbol IN ({marks})
                  {_NOT_DIRREC}
                ORDER BY symbol, refdate
                """,
                [cutoff, *chunk],
            ).fetchall()
            by_sym: dict[str, list[float]] = {}
            for r in rows:
                by_sym.setdefault((r["symbol"] or "").strip().upper(),
                                   []).append(float(r["close"]))
            for sym, closes in by_sym.items():
                points = _resample(closes)
                out.append({"ticker": sym, "points": points,
                            "last": points[-1]})
    finally:
        conn.close()

    return {"status": "ok", "symbols": out,
            "window_from": cutoff, "ref_date": latest}


# [v2.1.8] THE INDEX DAILY-DRIFT READ — the Índices page's own "the rank
# changes every day the prices move" chart (the user's insight: the
# official composition updates quarterly, but the WEIGHTS drift daily
# with the closes — and so do the rank positions). One chunked query
# walks every constituent's close series since the anchor snapshot.
# No BDI filter: an index member IS the universe here — a member that
# never printed just has no data (the caller lists it honestly); the
# same no-DIR/REC exclusion the share-like universe reads stays.
def daily_closes(symbols: list[str], date_from: str) -> dict:
    """Per-symbol close series from a GIVEN symbol list, one dict each.

    ``{"status": "ok", "symbols": {TICKER: {refdate: close, …}},
    "date_from": …}`` — the series ASCENDING by date (the month-end/
    drift math needs the ORDER). "not_synced" when cotahist is missing;
    symbols with no rows in the window are simply absent (the caller
    degrades per-ticker). Invalid shapes drop at the _symbol_ok guard.
    """
    wanted = sorted({(s or "").strip().upper() for s in symbols
                     if _symbol_ok((s or "").strip().upper())})
    if not wanted or not date_from:
        return {"status": "ok", "symbols": {}, "date_from": date_from or ""}
    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    out: dict[str, dict[str, float]] = {}
    try:
        # SQLite's default host-parameter limit is 999 — chunk defensively.
        for i in range(0, len(wanted), 500):
            chunk = wanted[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""
                SELECT symbol, refdate, close
                FROM cotahist
                WHERE market_type = 10
                  AND close IS NOT NULL AND close > 0
                  AND refdate >= ?
                  AND symbol IN ({marks})
                  {_NOT_DIRREC}
                ORDER BY symbol, refdate
                """,
                [date_from, *chunk],
            ).fetchall()
            for r in rows:
                out.setdefault((r["symbol"] or "").strip().upper(),
                               {})[str(r["refdate"])] = float(r["close"])
    finally:
        conn.close()
    return {"status": "ok", "symbols": out, "date_from": date_from}


def recent_sessions(n: int = 22) -> dict:
    """The last ``n`` MARKET sessions — the session calendar, ASC.

    [WebUI v2.2.1.14] Powers the Carteira resumo's "Resultado (mês) —
    vs 21 pregões atrás" baseline (the roadmap's true-21-market-session
    item): the calendar gives the ONE baseline session every held
    ticker reads against, so a thinly traded paper's "21 pregões" is
    the MARKET's last 21 sessions — never "whenever this one happened
    to print". [v2.2.1.16] deepseek 2 — the scan rides the QUOTE
    UNIVERSE's own scope (market_type=10 · _BDI_IN · no DIR/REC): a
    session is a session of the share-like calendar (the dates ANY
    quotable security printed — mirroring market_snapshot()'s own
    Step-1 scan), never a DIR/REC-stub-only or fractional-only
    refdate that would shift the 21-session window by one.

    Returns ``{"status": "ok", "sessions": ["2026-11-02", ...]}``
    (ASC); "not_synced" when cotahist.db is missing, "not_found" when
    the table is empty — the caller degrades per its own completeness
    contract.
    """
    try:
        wanted = int(n)
    except (TypeError, ValueError):
        return {"status": "error", "sessions": []}
    # [v2.2.1.15] deepseek 8 — n < 1 answers its own empty calendar (the
    # old ``max(1, int(n))`` fetched ONE session for a caller that asked
    # for zero — a harmless but off-contract read).
    if wanted < 1:
        return {"status": "ok", "sessions": []}
    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    except sqlite3.Error as e:
        # [v2.2.1.15] deepseek 2 — a locked/corrupt cotahist.db answers
        # its OWN error status instead of raising through the caller
        # (the resumo's blanket net already degrades honestly, but the
        # public contract promises a status dict, never an exception).
        return {"status": "error", "sessions": [], "error": str(e)}
    try:
        rows = [r[0] for r in conn.execute(
            # [v2.2.1.16] deepseek 2 — the calendar counts sessions a
            # SHARE-LIKE paper printed (the quote universe's own
            # market_type=10 + _BDI_IN + no-DIR/REC scope): a refdate
            # that exists ONLY as a DIR/REC stub or a fractional-only
            # print is NOT a session of the equity calendar — without
            # the scope it shifted the 21-session window by one and the
            # baseline read fell back one phantom session older.
            "SELECT DISTINCT refdate FROM cotahist"
            f" WHERE market_type = 10 AND bdi_code IN {_BDI_IN}"
            f" {_NOT_DIRREC}"
            " ORDER BY refdate DESC LIMIT ?",
            (wanted,),
        ).fetchall()]
    except sqlite3.Error as e:
        return {"status": "error", "sessions": [], "error": str(e)}
    finally:
        # [v2.2.1.16] openai 8 — a failing close() (locked DB, a torn
        # handle) never raises through the caller and never overrides
        # the status the query already answered: the cleanup itself
        # is guarded, the contract's "a status dict, never an
        # exception" holds on every path.
        try:
            conn.close()
        except Exception:
            pass
    sessions = sorted(str(r) for r in rows if r)
    if not sessions:
        return {"status": "not_found", "sessions": []}
    return {"status": "ok", "sessions": sessions}


# [v2.2.1.16] THE DATA EX RESOLUTION (the roadmap's "Proventos × DPA engine
# unification" — the ONE calendar read the canonical proventos event model
# rides): a provento's DATA EX is the NEXT B3 session after its DATA COM
# (last_date_prior — the last session a buyer still carries the right), not
# a calendar guess (a Friday data com's ex is MONDAY, a holiday moves it a
# day further). ONE small scan — the same share-like scope recent_sessions
# reads (market_type=10 · _BDI_IN · no DIR/REC) — answers the first
# session ON or AFTER a given date; the proventos normalizer calls it with
# data_com + 1 day to get the session strictly after the data com. None
# when the calendar can't see past the date (a future/unknown session —
# the caller surfaces "—", never an invented date).
def next_session_on_or_after(on_or_after: str) -> str | None:
    """The first market session ON or AFTER ``on_or_after`` — or None.

    A DISTINCT refdate scan over the share-like universe (the same scope
    recent_sessions reads — a refdate that exists only as a DIR/REC stub
    or a fractional-only print is not a session of the equity calendar).
    None (never a raise) when cotahist.db is missing/locked, the date is
    malformed, or no synced session sits on/after the date — the
    future/unknown case the data-ex resolution surfaces as "—".
    """
    d = str(on_or_after or "").strip()[:10]
    if not d:
        return None
    try:
        conn = connect(read_only=True)
    except (FileNotFoundError, sqlite3.Error):
        return None
    try:
        row = conn.execute(
            f"SELECT DISTINCT refdate FROM cotahist"
            f" WHERE market_type = 10 AND bdi_code IN {_BDI_IN}"
            f" {_NOT_DIRREC} AND refdate >= ?"
            " ORDER BY refdate ASC LIMIT 1",
            (d,),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass
    if not row or not row[0]:
        return None
    return str(row[0])[:10]


# [WebUI v2.2.1.15] THE NO-CUTOFF BASELINE READ (openai's v2.2.1.14
# review #2): the Carteira resumo's mês/ano baselines need each ticker's
# LAST close ON or BEFORE a date — the old read fetched the per-ticker
# series over a today−500-calendar-day window and picked the qualifying
# close in Python, so a paper whose last print was OLDER than the
# window (a >500-day suspension) lost its baseline close even though a
# valid one exists — "last close on or before" carried an arbitrary
# cutoff the contract never promised. This read answers the last
# qualifying row directly, however old it is.
def closes_on_or_before(symbols: list[str], on_or_before: str) -> dict:
    """Each symbol's LAST close ON or BEFORE a date, one row each.

    ``{"status": "ok", "symbols": {TICKER: {"date": …, "close": …}}}``
    (the date is the row the close rode — a date BEFORE the asked one
    tells the caller the paper carried an older close, the flag the
    resumo's "cotação mais antiga" note reads). "not_synced" when
    cotahist.db is missing; symbols with no qualifying row are simply
    absent (the caller degrades per-ticker). Invalid shapes drop at the
    _symbol_ok guard; the same market_type=10 / close>0 / no-DIR-REC
    rules the series reads ride. [v2.2.1.16] openai 1 — the BDI scope
    joins too (``bdi_code IN _BDI_IN``, the quotable universe every
    quote read owns): a BDI 96 fractional-market print on the same
    symbol/date never wins the baseline the current quote universe
    would itself reject — and a same-day duplicate resolves to the
    day's MOST-traded print (the tie-break below), never an arbitrary
    row order.
    """
    wanted = sorted({(s or "").strip().upper() for s in symbols
                     if _symbol_ok((s or "").strip().upper())})
    if not wanted or not on_or_before:
        return {"status": "ok", "symbols": {}, "date": on_or_before or ""}
    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    out: dict[str, dict] = {}
    try:
        # SQLite's default host-parameter limit is 999 — chunk defensively.
        for i in range(0, len(wanted), 500):
            chunk = wanted[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"""
                SELECT symbol, refdate, close
                FROM cotahist
                WHERE market_type = 10
                  AND bdi_code IN {_BDI_IN}
                  AND close IS NOT NULL AND close > 0
                  AND refdate <= ?
                  AND symbol IN ({marks})
                  {_NOT_DIRREC}
                ORDER BY symbol, refdate, volume, trade_count, close
                """,
                [on_or_before, *chunk],
            ).fetchall()
            for r in rows:
                # ORDER BY symbol, refdate ASC + the volume/trade_count
                # ASC tie-break: the LAST row per symbol IS its latest
                # qualifying date, and WITHIN that date the walk's last
                # write is the day's MOST-traded print (volume ASC puts
                # the lote-padrão row AFTER the fractional stub — a
                # same-day BDI-2/BDI-96 duplicate or a doubled snapshot
                # resolves deterministically to the heavier print, the
                # same volume-first preference the quote universe owns).
                out[(r["symbol"] or "").strip().upper()] = {
                    "date": str(r["refdate"]),
                    "close": float(r["close"]),
                }
    finally:
        conn.close()
    return {"status": "ok", "symbols": out, "date": on_or_before}
