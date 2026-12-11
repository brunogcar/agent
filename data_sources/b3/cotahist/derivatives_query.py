"""data_sources/b3/cotahist/derivatives_query.py -- Derivatives query functions.

Query the `cotahist_derivatives` table (same DB as equities).
Functions for options (chain, P/C ratio, volume by strike, exercise),
term (chain, history), and general derivatives stats.

[v1.2] Merged from the former `data_sources/b3/cotahist_derivatives/` sub-domain.
All derivatives data lives in the same cotahist.db -- no separate data source.

[v3] Term queries now query by `underlying` column (not `symbol`). Stock
tickers are stripped to the company root (PETR4 -> PETR) for the lookup.
Index tickers (IBOV, IBRX, SMLL) are used as-is. Stock term contracts
(BDI 26) are largely NOT in COTAHIST (B3 routes them to BTC -- Balcao
Organizado); the error message suggests ticker='IBOV' for index term data
(BDI 74, which IS in COTAHIST -- 134K+ rows of IBOV futures).

[v2.1.14] THE EXACT UNDERLYING CLASS (openai's v2.1.10 review, the
roadmap item): a PETR4 page used to read the MIXED PETR3+PETR4 book —
every option query collapsed the ticker to the root (PETR) because the
COTAHIST layout has no underlying-asset field (the class is lost at
parse time). The B3 INSTRUMENTS metadata carries the exact underlying
per option series (UndrlygTckrSymb1: PETRL260 -> PETR4), so when the
caller passes a FULL class ticker (PETR4) the query resolves the option
symbols of THAT class and filters on them. Degradation is explicit:
instruments.db missing/empty for the class -> the ROOT book answers
with "class_filter": "unavailable" (the caller says so on the page).
"""
from __future__ import annotations

from data_sources.b3.cotahist.catalog import connect
from data_sources.b3.cotahist.catalog import STOCK_EXERCISE_BDI, TERM_BDI


# -- Helpers -----------------------------------------------------------------

def _strip_trailing_digits(s: str) -> str:
    """Strip trailing digits from a ticker (PETR4 -> PETR, VALE3 -> VALE).

    For indices like IBOV, IBRX, SMLL (no trailing digit), returns as-is.
    """
    s = s.strip().upper()
    while s and s[-1].isdigit():
        s = s[:-1]
    return s


def _is_stock_ticker(ticker: str) -> bool:
    """Check if a ticker looks like a stock (ends with digit) vs an index."""
    t = ticker.strip().upper()
    return bool(t) and t[-1].isdigit()


# [v2.1.14] THE EXACT-CLASS RESOLVER -----------------------------------------

# (root, class) -> symbol list | None — None means "instruments can't
# answer for this pair" (missing DB, no UndrlygTckrSymb1 column, or no
# series resolved: the caller keeps the ROOT book and discloses it).
# [v2.1.15] openai P2 (the v2.1.14 review) — TTL-BACKED: a cached miss
# (and a successful-but-stale list) used to live for the whole process;
# a fresh instruments sync never invalidated it, so the degraded
# "class_filter: unavailable" outlived its cause. Positive answers
# live 15 min; misses 2 min (a sync completing in between re-answers).
_CLASS_SYMBOLS_CACHE: dict[str, "tuple[float, list[str] | None]"] = {}
_CLASS_TTL = 900.0
_CLASS_NEG_TTL = 120.0

# SQLite's default host-parameter cap is 999; a dual-class blue chip
# carries ~600-800 option series per class, but a guard is cheaper than
# a surprise OperationalError on an unusually wide universe.
_CLASS_SYMBOLS_MAX = 900

# [v2.2.1.0] mistral B6-F1 — THE ONE-TIME STRIKE MIGRATION (the
# already-synced DBs' repair; the ingest path's own fix lives in
# sync_engine.py): strike_parsed used to carry ONLY the digit-decode
# of the ticker (B3's old nomenclature — the adjusted strikes froze
# the digits, and 90%+ of 2026 option rows disagreed with the file's
# own strike column: PETRL14 displayed "R$ 14,00" where the file
# carries 42,2). Every OPTION row now reads strike_parsed = strike
# (the file's own field, always present); the migration runs ONCE per
# process+data-root on the first options query, quietly no-ops on a
# locked DB (the next process answers it again), and idempotent re-runs
# change nothing.
_STRIKE_MIGRATED: set[str] = set()
# [v2.2.1.2] THE RETRY COOLDOWN (deepseek/openai — a permanently
# locked DB made EVERY options query retry the write, each waiting
# out SQLite's connection timeout): a failed attempt backs off 300s
# per data root before trying again (a success still retires the
# repair for the whole process).
_STRIKE_MIGRATE_ATTEMPTED: dict[str, float] = {}
_STRIKE_MIGRATE_COOLDOWN = 300.0


def _migrate_strike_parsed() -> None:
    """One-time per (process, data root) strike_parsed repair — a
    failed attempt retries at most once per cooldown window (never
    once per query)."""
    import time as _time
    try:
        from data_sources._base.catalog import resolve_data_root
        key = str(resolve_data_root()[0])
    except Exception:
        key = ""
    if key in _STRIKE_MIGRATED:
        return
    now = _time.monotonic()
    last = _STRIKE_MIGRATE_ATTEMPTED.get(key)
    if last is not None and (now - last) < _STRIKE_MIGRATE_COOLDOWN:
        return    # the cooldown — a locked DB no longer taxes every query
    _STRIKE_MIGRATE_ATTEMPTED[key] = now
    try:
        conn = connect(read_only=False)
        try:
            conn.execute(
                "UPDATE cotahist_derivatives SET strike_parsed = strike"
                " WHERE (option_type = 'CALL' OR option_type = 'PUT')"
                " AND strike IS NOT NULL AND strike > 0"
                " AND (strike_parsed IS NULL OR strike_parsed != strike)")
            conn.commit()
        finally:
            conn.close()
    except Exception:
        # A locked/missing DB defers the repair — [v2.2.1.1] the key
        # is marked migrated ONLY AFTER the commit succeeds (deepseek
        # #3 / openai: the old add-before-try permanently retired the
        # repair for the whole process when the FIRST attempt hit a
        # locked DB, and a long-running WebUI is exactly that process
        # — PETRL14 kept reading R$ 14,00 until a restart); a failed
        # attempt retries after the cooldown (never once per query),
        # and the queries below keep answering the pre-migration
        # values rather than failing the whole pane.
        return
    _STRIKE_MIGRATED.add(key)
    _STRIKE_MIGRATE_ATTEMPTED.pop(key, None)


def _class_symbols(root: str, class_ticker: str) -> "list[str] | None":
    """Option symbols whose EXACT underlying is class_ticker.

    Reads the B3 instruments metadata (UndrlygTckrSymb1 — e.g.
    PETRL260 -> PETR4). None when instruments.db can't answer (the
    caller keeps the root book and says so); [] is normalized to None
    (an empty resolution is indistinguishable from a partial sync, so
    it degrades rather than showing a fabricated "no options").
    """
    import time as _time
    key = f"{root}|{class_ticker}"
    hit = _CLASS_SYMBOLS_CACHE.get(key)
    if hit is not None:
        at, cached = hit
        if _time.monotonic() - at < (
                _CLASS_TTL if cached is not None else _CLASS_NEG_TTL):
            return cached
    syms: "list[str] | None" = None
    try:
        from data_sources.b3.api.catalog import connect as _api_connect
        conn = _api_connect("instruments", read_only=True)
        try:
            col_rows = conn.execute(
                "PRAGMA table_info(instruments)").fetchall()
            cols = {r["name"] for r in col_rows}
            if "TckrSymb" in cols and "UndrlygTckrSymb1" in cols:
                rows = conn.execute(
                    "SELECT TckrSymb FROM instruments "
                    "WHERE UndrlygTckrSymb1 = ?",
                    (class_ticker,)).fetchall()
                found = sorted({(r["TckrSymb"] or "").strip().upper()
                                for r in rows if r["TckrSymb"]})
                syms = found if found else None
        finally:
            conn.close()
    except Exception:
        syms = None
    if syms is not None and len(syms) > _CLASS_SYMBOLS_MAX:
        syms = None   # too wide for one IN () — degrade to the root book
    _CLASS_SYMBOLS_CACHE[key] = (_time.monotonic(), syms)
    return syms


def _class_filter(underlying: str) -> tuple[str, "str | None",
                                             "str | None", "str | None",
                                             "list[str] | None"]:
    """Resolve the exact-class query parts for an `underlying` argument.

    Returns (root, class_ticker, where_extra, note, symbols):
    * root            — the 4-letter root always used in the base WHERE;
    * class_ticker    — "PETR4" when the arg carried one, else None;
    * where_extra     — " AND symbol IN (?,?,...)" when the class
                        resolved, "" otherwise ("" also for root-only);
    * note            — "exact" | "unavailable" | None — the payload's
                        own disclosure key (None = root-only, nothing to
                        say);
    * symbols         — the resolved symbol list (None = no filter).
    """
    t = (underlying or "").strip().upper()
    root = _strip_trailing_digits(t)
    cls = t if t and t != root else None
    if not cls:
        return root, None, "", None, None
    syms = _class_symbols(root, cls)
    if syms is None:
        return root, cls, "", "unavailable", None
    where = (" AND symbol IN ("
             + ",".join("?" for _ in syms) + ")")
    return root, cls, where, "exact", syms



# -- Options queries ---------------------------------------------------------

def options_chain(underlying: str = "", maturity: str = "", limit: int = 200) -> dict:
    """Get the options chain for an underlying + optional maturity.

    Args:
        underlying: 4-letter code (e.g. "PETR") or FULL ticker ("PETR4") —
                    [v2.1.14] a class suffix filters the chain to that
                    class's own series (via the instruments metadata) when
                    it can resolve; otherwise the root book answers with
                    "class_filter": "unavailable".
        maturity:   YYYY-MM-DD expiration date (optional -- if empty, returns
                    the nearest maturity).
        limit:      Max results. Default 200.

    Returns:
        {"status": "ok", "underlying": ..., "underlying_class": ...,
         "class_filter": ..., "maturity": ..., "count": N,
         "options": [{symbol, bdi_code, option_type, strike, strike_parsed,
                      maturity, close, volume, best_bid, best_ask, ...}, ...]}
    """
    _migrate_strike_parsed()   # [v2.2.1.0] B6-F1 — the one-time strike repair

    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    u, cls, _wx, _note, syms = _class_filter(underlying)
    if not u:
        return {"status": "error", "error": f"invalid underlying: {underlying}"}

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    def _cls_params(base: tuple) -> tuple:
        return base + tuple(syms) if syms is not None else base

    try:
        # [v2.1.15] openai P1 (the v2.1.14 review) — THE CLASS FILTER
        # JOINS EVERY SELECTION QUERY: maturity discovery and the
        # latest-refdate pick used to read the ROOT book and filter the
        # class only on the final data query — a PETR4 page could
        # inherit PETR3's newer maturity/refdate and answer an empty
        # chain. The class's own universe owns every selection now.
        if not maturity:
            row = conn.execute(
                "SELECT DISTINCT maturity FROM cotahist_derivatives "
                "WHERE underlying = ? AND maturity IS NOT NULL "
                "AND maturity >= date('now')"
                + (_wx if syms is not None else "")
                + " ORDER BY maturity ASC LIMIT 1",
                _cls_params((u,)),
            ).fetchone()
            if row:
                maturity = row["maturity"]
            else:
                row = conn.execute(
                    "SELECT DISTINCT maturity FROM cotahist_derivatives "
                    "WHERE underlying = ? AND maturity IS NOT NULL "
                    + (_wx if syms is not None else "")
                    + " ORDER BY maturity DESC LIMIT 1",
                    _cls_params((u,)),
                ).fetchone()
                if row:
                    maturity = row["maturity"]

        if not maturity:
            return {"status": "not_found", "underlying": u,
                    "error": f"no options found for {u}"}

        latest_row = conn.execute(
            "SELECT MAX(refdate) as latest FROM cotahist_derivatives "
            "WHERE underlying = ? AND maturity = ?"
            + (_wx if syms is not None else ""),
            _cls_params((u, maturity)),
        ).fetchone()
        latest_date = latest_row["latest"] if latest_row else None

        if not latest_date:
            return {"status": "not_found", "underlying": u, "maturity": maturity,
                    "error": f"no data for {u} maturity {maturity}"}

        # [v2.1.14] The class filter rides the same WHERE (symbol IN
        # the class's own series) — a PETR4 chain shows PETR4 options.
        rows = conn.execute(
            f"""SELECT symbol, bdi_code, market_type, corp_name, spec_code,
                      open, high, low, close, best_bid, best_ask,
                      trade_count, contracts, volume, strike, strike_parsed,
                      maturity, option_type, underlying, refdate
               FROM cotahist_derivatives
               WHERE underlying = ? AND maturity = ? AND refdate = ?
               {_wx if syms is not None else ''}
               ORDER BY option_type, strike_parsed""",
            _cls_params((u, maturity, latest_date)),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "underlying": u, "maturity": maturity,
                    "error": f"no options for {u} maturity {maturity} on {latest_date}"}

        options = [dict(r) for r in rows]
        out = {
            "status": "ok",
            "underlying": u,
            "maturity": maturity,
            "refdate": latest_date,
            "count": len(options),
            "options": options,
        }
        if cls:
            out["underlying_class"] = cls
            out["class_filter"] = "exact" if syms is not None else "unavailable"
        return out
    finally:
        conn.close()


def available_maturities(underlying: str = "") -> dict:
    """Get all available expiration dates for an underlying.

    [v2.1.14] A full class ticker (PETR4) counts only that class's own
    series (the class resolution from the instruments metadata; the
    root fallback carries "class_filter": "unavailable").
    """
    _migrate_strike_parsed()   # [v2.2.1.0] B6-F1 — the one-time strike repair

    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    u, cls, _wx, _note, syms = _class_filter(underlying)

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        rows = conn.execute(
            f"""SELECT maturity, COUNT(*) as count
            FROM cotahist_derivatives WHERE underlying = ? AND maturity IS NOT NULL
            {_wx if syms is not None else ''}
            GROUP BY maturity ORDER BY maturity ASC""",
            ((u,) + tuple(syms)) if syms is not None else (u,),
        ).fetchall()
        if not rows:
            return {"status": "not_found", "underlying": u,
                    "error": f"no options found for {u}"}
        out = {
            "status": "ok",
            "underlying": u,
            "maturities": [{"maturity": r["maturity"], "count": r["count"]} for r in rows],
        }
        if cls:
            out["underlying_class"] = cls
            out["class_filter"] = "exact" if syms is not None else "unavailable"
        return out
    finally:
        conn.close()


def put_call_ratio(underlying: str = "", days: int = 90) -> dict:
    """Compute daily put/call ratio (volume-based) for an underlying.

    P/C ratio = total put volume / total call volume per day.
    High ratio (>1) = bearish sentiment. Low (<1) = bullish.

    [v2.1.14] A full class ticker (PETR4) reads that class's OWN book
    (the composite strike, the volumes and the ratio stop mixing two
    books) via the instruments class resolution; the root fallback
    carries "class_filter": "unavailable".
    """
    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    u, cls, _wx, _note, syms = _class_filter(underlying)

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        rows = conn.execute(
            f"""SELECT refdate,
                      SUM(CASE WHEN option_type = 'CALL' THEN volume ELSE 0 END) as call_vol,
                      SUM(CASE WHEN option_type = 'PUT'  THEN volume ELSE 0 END) as put_vol
               FROM cotahist_derivatives
               WHERE underlying = ?
               {_wx if syms is not None else ''}
               GROUP BY refdate
               ORDER BY refdate DESC
               LIMIT ?""",
            ((u,) + tuple(syms) + (days,)) if syms is not None
            else (u, days),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "underlying": u,
                    "error": f"no options data for {u}"}

        observations = []
        for r in reversed(rows):
            call_vol = r["call_vol"] or 0
            put_vol = r["put_vol"] or 0
            ratio = (put_vol / call_vol) if call_vol > 0 else None
            observations.append({
                "ref_date": r["refdate"],
                "call_volume": call_vol,
                "put_volume": put_vol,
                "ratio": ratio,
            })

        out = {
            "status": "ok",
            "underlying": u,
            "count": len(observations),
            "observations": observations,
        }
        if cls:
            out["underlying_class"] = cls
            out["class_filter"] = "exact" if syms is not None else "unavailable"
        return out
    finally:
        conn.close()


def volume_by_strike(underlying: str = "", maturity: str = "") -> dict:
    """Get total volume per strike for an underlying + maturity.

    [v2.1.14] A full class ticker (PETR4) aggregates that class's own
    strikes only (instruments class resolution; root fallback carries
    "class_filter": "unavailable").
    """
    _migrate_strike_parsed()   # [v2.2.1.0] B6-F1 — the one-time strike repair

    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    u, cls, _wx, _note, syms = _class_filter(underlying)

    def _cls_params(base: tuple) -> tuple:
        return base + tuple(syms) if syms is not None else base

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        # [v2.1.15] openai P1 — the class filter joins every selection
        # query here too (see options_chain's own note): the class's own
        # maturities and refdates, never the root book's.
        if not maturity:
            row = conn.execute(
                "SELECT DISTINCT maturity FROM cotahist_derivatives "
                "WHERE underlying = ? AND maturity IS NOT NULL "
                "AND maturity >= date('now')"
                + (_wx if syms is not None else "")
                + " ORDER BY maturity ASC LIMIT 1",
                _cls_params((u,)),
            ).fetchone()
            if row:
                maturity = row["maturity"]
            else:
                row = conn.execute(
                    "SELECT DISTINCT maturity FROM cotahist_derivatives "
                    "WHERE underlying = ? AND maturity IS NOT NULL "
                    + (_wx if syms is not None else "")
                    + " ORDER BY maturity DESC LIMIT 1",
                    _cls_params((u,)),
                ).fetchone()
                if row:
                    maturity = row["maturity"]

        if not maturity:
            return {"status": "not_found", "underlying": u,
                    "error": f"no options found for {u}"}

        latest_row = conn.execute(
            "SELECT MAX(refdate) as latest FROM cotahist_derivatives "
            "WHERE underlying = ? AND maturity = ?"
            + (_wx if syms is not None else ""),
            _cls_params((u, maturity)),
        ).fetchone()
        latest_date = latest_row["latest"] if latest_row else None

        if not latest_date:
            return {"status": "not_found", "underlying": u, "maturity": maturity}

        rows = conn.execute(
            f"""SELECT strike_parsed,
                      SUM(CASE WHEN option_type = 'CALL' THEN volume ELSE 0 END) as call_vol,
                      SUM(CASE WHEN option_type = 'PUT'  THEN volume ELSE 0 END) as put_vol,
                      SUM(CASE WHEN option_type = 'CALL' THEN 1 ELSE 0 END) as call_count,
                      SUM(CASE WHEN option_type = 'PUT'  THEN 1 ELSE 0 END) as put_count
               FROM cotahist_derivatives
               WHERE underlying = ? AND maturity = ? AND refdate = ?
               {_wx if syms is not None else ''}
               GROUP BY strike_parsed
               ORDER BY strike_parsed""",
            ((u, maturity, latest_date) + tuple(syms)) if syms is not None
            else (u, maturity, latest_date),
        ).fetchall()

        strikes = [{
            "strike": r["strike_parsed"],
            "call_volume": r["call_vol"] or 0,
            "put_volume": r["put_vol"] or 0,
            "call_count": r["call_count"],
            "put_count": r["put_count"],
        } for r in rows]

        out = {
            "status": "ok",
            "underlying": u,
            "maturity": maturity,
            "refdate": latest_date,
            "count": len(strikes),
            "strikes": strikes,
        }
        if cls:
            out["underlying_class"] = cls
            out["class_filter"] = "exact" if syms is not None else "unavailable"
        return out
    finally:
        conn.close()


def exercise_summary(underlying: str = "", days: int = 90) -> dict:
    """Get daily exercise summary for stock options (BDI 38/42).

    Exercise = when option holders exercise their right to buy (calls) or
    sell (puts) the underlying stock at the strike price.

    [v2.1.14] A full class ticker (PETR4) reads that class's own
    exercises (instruments class resolution; root fallback carries
    "class_filter": "unavailable").
    """
    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    u, cls, _wx, _note, syms = _class_filter(underlying)

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        bdi_list = ",".join(str(b) for b in STOCK_EXERCISE_BDI)
        rows = conn.execute(
            f"""SELECT refdate,
                       SUM(CASE WHEN bdi_code = 38 THEN volume ELSE 0 END) as call_ex_vol,
                       SUM(CASE WHEN bdi_code = 42 THEN volume ELSE 0 END) as put_ex_vol,
                       SUM(CASE WHEN bdi_code = 38 THEN contracts ELSE 0 END) as call_ex_count,
                       SUM(CASE WHEN bdi_code = 42 THEN contracts ELSE 0 END) as put_ex_count
                FROM cotahist_derivatives
                WHERE underlying = ? AND bdi_code IN ({bdi_list})
                {_wx if syms is not None else ''}
                GROUP BY refdate
                ORDER BY refdate DESC
                LIMIT ?""",
            ((u,) + tuple(syms) + (days,)) if syms is not None
            else (u, days),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "underlying": u,
                    "error": f"no exercise data for {u}"}

        observations = []
        for r in reversed(rows):
            call_vol = r["call_ex_vol"] or 0
            put_vol = r["put_ex_vol"] or 0
            observations.append({
                "ref_date": r["refdate"],
                "call_exercise_volume": call_vol,
                "put_exercise_volume": put_vol,
                "total": call_vol + put_vol,
                "call_exercise_contracts": r["call_ex_count"] or 0,
                "put_exercise_contracts": r["put_ex_count"] or 0,
            })

        out = {
            "status": "ok",
            "underlying": u,
            "count": len(observations),
            "observations": observations,
        }
        if cls:
            out["underlying_class"] = cls
            out["class_filter"] = "exact" if syms is not None else "unavailable"
        return out
    finally:
        conn.close()


# -- Term queries ------------------------------------------------------------
# [v3] Term queries search by `underlying` column (NOT `symbol`).
# - Indices (IBOV): underlying = "IBOV" -> matches 134K+ rows (BDI 74)
# - Stocks (PETR4): underlying = "PETR" (stripped) -> BDI 26 has 0 rows
#   (B3 routes stock term to BTC). The error message explains this.

def _term_not_found_response(ticker: str, underlying: str) -> dict:
    """Build a helpful 'not found' response for term queries.

    Explains WHY no data was found + suggests alternatives.
    """
    is_stock = _is_stock_ticker(ticker)
    if is_stock:
        return {
            "status": "not_found",
            "ticker": underlying,
            "error": (
                f"no term contracts for {ticker} (underlying={underlying}). "
                "Stock term contracts (BDI 26) are largely NOT available in "
                "COTAHIST -- B3 routes them to BTC (Balcao Organizado). "
                "COTAHIST term data is predominantly IBOV index futures "
                "(BDI 74). Try ticker='IBOV' for index term data."
            ),
        }
    return {
        "status": "not_found",
        "ticker": underlying,
        "error": f"no term contracts for {underlying}",
    }


def term_chain(ticker: str = "", limit: int = 100) -> dict:
    """Get active term contracts for a ticker.

    [v3] Queries by `underlying` column (not `symbol`).
    - Indices (IBOV, IBRX, SMLL): underlying = ticker as-is -> matches
      134K+ rows for IBOV (BDI 74).
    - Stocks (PETR4, VALE3): underlying = stripped company root (PETR, VALE)
      -> BDI 26 has 0 rows (B3 routes stock term to BTC).

    Args:
        ticker: Stock ticker (e.g. "PETR4") or index (e.g. "IBOV").
        limit:  Max results. Default 100.

    Returns:
        {"status": "ok", "ticker": ..., "count": N,
         "contracts": [{refdate, symbol, maturity, close, volume, contracts, days_settle}, ...]}
    """
    if not ticker:
        return {"status": "error", "error": "ticker is required"}

    t = ticker.strip().upper()
    u = _strip_trailing_digits(t)  # PETR4 -> PETR; IBOV -> IBOV

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        bdi_list = ",".join(str(b) for b in TERM_BDI)
        rows = conn.execute(
            f"""SELECT refdate, symbol, maturity, close, volume, contracts, days_settle,
                      best_bid, best_ask, open, high, low, trade_count
               FROM cotahist_derivatives
               WHERE underlying = ? AND bdi_code IN ({bdi_list})
               ORDER BY refdate DESC
               LIMIT ?""",
            (u, limit),
        ).fetchall()

        if not rows:
            return _term_not_found_response(t, u)

        contracts = [dict(r) for r in rows]
        return {
            "status": "ok",
            "ticker": u,
            "count": len(contracts),
            "contracts": contracts,
        }
    finally:
        conn.close()


def term_history(ticker: str = "", days: int = 90) -> dict:
    """Get daily term volume + term price history for a ticker.

    [v3] Queries by `underlying` column (not `symbol`).
    See `term_chain` for the lookup rules + data availability notes.

    Shows the daily total volume + average term price for term contracts.
    Used to plot the term market activity over time.

    Args:
        ticker: Stock ticker (e.g. "PETR4") or index (e.g. "IBOV").
        days:   Number of most-recent trading days. Default 90.

    Returns:
        {"status": "ok", "ticker": ..., "count": N,
         "observations": [{ref_date, total_volume, total_contracts, avg_price}, ...]}
    """
    if not ticker:
        return {"status": "error", "error": "ticker is required"}

    t = ticker.strip().upper()
    u = _strip_trailing_digits(t)

    try:
        conn = connect(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        bdi_list = ",".join(str(b) for b in TERM_BDI)
        rows = conn.execute(
            f"""SELECT refdate,
                       SUM(volume) as total_vol,
                       SUM(contracts) as total_contracts,
                       AVG(close) as avg_price
               FROM cotahist_derivatives
               WHERE underlying = ? AND bdi_code IN ({bdi_list})
               GROUP BY refdate
               ORDER BY refdate DESC
               LIMIT ?""",
            (u, days),
        ).fetchall()

        if not rows:
            return _term_not_found_response(t, u)

        observations = []
        for r in reversed(rows):
            observations.append({
                "ref_date": r["refdate"],
                "total_volume": r["total_vol"] or 0,
                "total_contracts": r["total_contracts"] or 0,
                "avg_price": r["avg_price"],
            })

        return {
            "status": "ok",
            "ticker": u,
            "count": len(observations),
            "observations": observations,
        }
    finally:
        conn.close()
