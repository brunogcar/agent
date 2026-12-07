"""data_sources/b3/api/query_engine.py -- Query B3 market data.

Query instruments (tickers, ISIN, company names), trades (prices, volume),
and other B3 tables stored in local SQLite DBs.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from data_sources.b3.api.catalog import B3_TABLES, connect, db_path


def query(
    table: str = "instruments",
    ticker: str = "",
    columns: list[str] | None = None,
    filters: dict | None = None,
    limit: int = 100,
) -> dict:
    """Query B3 data from local SQLite DB.

    Args:
        table: Table name (instruments, trades, after_hours, derivatives).
        ticker: Ticker symbol filter (e.g., "PETR4"). Empty = all.
        columns: Specific columns to return. None = all.
        filters: Dict of {column: value} for additional filtering.
        limit: Max rows. Default: 100.

    Returns:
        Dict with rows + column names.
    """
    if table not in B3_TABLES:
        return {"status": "error",
                "error": f"Unknown table '{table}'. Available: {list(B3_TABLES.keys())}"}

    try:
        conn = connect(table, read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        db_table = B3_TABLES[table]["table"]

        # Get actual column names from the table
        col_rows = conn.execute(f"PRAGMA table_info({db_table})").fetchall()
        if not col_rows:
            return {"status": "error", "error": f"Table {db_table} has no columns. Run sync first."}
        all_cols = [r["name"] for r in col_rows if r["name"] != "_ingested_at"]

        # Select columns
        if columns:
            select_cols = [c for c in columns if c in all_cols]
            if not select_cols:
                select_cols = all_cols
        else:
            select_cols = all_cols
        select_str = ", ".join(select_cols)

        # Build WHERE
        conditions = []
        params: list = []

        if ticker and "TckrSymb" in all_cols:
            conditions.append("TckrSymb = ?")
            params.append(ticker.upper())

        if filters:
            for col, val in filters.items():
                if col in all_cols:
                    conditions.append(f"{col} LIKE ?")
                    params.append(f"%{val}%")

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        rows = conn.execute(
            f"SELECT {select_str} FROM {db_table} {where} LIMIT ?",
            params + [limit],
        ).fetchall()

        if not rows:
            return {"status": "not_found", "table": table, "count": 0, "rows": []}

        return {
            "status": "ok",
            "table": table,
            "count": len(rows),
            "columns": select_cols,
            "rows": [dict(r) for r in rows],
        }

    finally:
        conn.close()


def lookup_ticker(ticker: str = "") -> dict:
    """Look up a single ticker in the instruments table.

    Returns company name, ISIN, segment, governance level, etc.
    """
    if not ticker:
        return {"status": "error", "error": "ticker is required"}

    result = query(table="instruments", ticker=ticker, limit=1)
    if result["status"] == "ok" and result["rows"]:
        return {"status": "ok", "ticker": ticker.upper(), "instrument": result["rows"][0]}
    return {"status": "not_found", "ticker": ticker, "error": f"Ticker '{ticker}' not found in instruments table"}


def search_company(name: str = "", limit: int = 20) -> dict:
    """Search instruments by company name fragment."""
    if not name:
        return {"status": "error", "error": "name is required"}

    result = query(
        table="instruments",
        filters={"CrpnNm": name},
        limit=limit,
    )
    if result["status"] == "ok":
        return {
            "status": "ok",
            "query": name,
            "count": result["count"],
            "instruments": result["rows"],
        }
    return result


# ── [v2.0] Open Positions (DerivativesOpenPosition) ─────────────────────────
#
# The derivatives.db table has 17 columns including:
#   TckrSymb      — option ticker (PETRA201)
#   SgmtNm        — "EQUITY CALL" or "EQUITY PUT" (also FORWARD, FINANCIAL...)
#   OpnIntrst     — open interest (total contracts)
#   VartnOpnIntrst — daily variation
#   CvrdQty       — covered quantity (Coberta)
#   TtlBlckdPos   — total blocked position (Travada)
#   UcvrdQty      — uncovered quantity (Descoberta)
#   TtlPos        — total position (Total)
#   BrrwrQty      — borrower quantity (Titulares = holders/longs)
#   LndrQty       — lender quantity (Lançadores = writers/shorts)
#   FwdPric       — forward price
#
# The instruments.db table (52 cols) is joined on TckrSymb to enrich each
# derivatives row with:
#   ExrcPric      — strike price (PT-BR format: "45,13")
#   XprtnDt       — expiration date (YYYY-MM-DD)
#   OptnStyle     — "AMER" or "EURO"
#   OptnTp        — "Call" or "Put"
#   CrpnNm        — company name
#   UndrlygTckrSymb1 — underlying ticker (PETR4)
#
# SQLite can't JOIN across DBs without ATTACH, so the join is done in Python.
# Graceful degradation: if instruments.db is missing, returns just the
# derivatives data without the join (strike=None, days_to_expiration=None).

def _strip_trailing_digits(s: str) -> str:
    """Strip trailing digits from a ticker (PETR4 -> PETR, VALE3 -> VALE)."""
    s = (s or "").strip().upper()
    while s and s[-1].isdigit():
        s = s[:-1]
    return s


def _to_int(value) -> int:
    """Parse a PT-BR number string to int (returns 0 for invalid/empty)."""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    try:
        from data_sources.ddm._parsers import parse_br_number
        f = parse_br_number(str(value))
        return int(f) if f is not None else 0
    except Exception:
        return 0


def _to_float(value) -> float | None:
    """Parse a PT-BR number string to float (returns None for invalid/empty)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        from data_sources.ddm._parsers import parse_br_number
        return parse_br_number(str(value))
    except Exception:
        return None


def _load_instruments_index() -> dict[str, dict] | None:
    """Load the instruments.db into a TckrSymb -> metadata dict.

    Returns None if instruments.db doesn't exist (graceful degradation).
    Loads the columns relevant to options AND forward contracts:
    ExrcPric, XprtnDt, OptnStyle, OptnTp, CrpnNm, UndrlygTckrSymb1
    (options) + ISIN, SctyCtgyNm, SpcfctnCd (forward contracts).

    [v2.1] Extended to also load ISIN, SctyCtgyNm, SpcfctnCd so the same
    index serves both open_positions() (options) and forward_positions()
    (forward contracts). Loading 10 string columns vs 7 over ~169K rows
    is a negligible cost (a few extra MB of dict memory).
    """
    try:
        conn = connect("instruments", read_only=True)
    except (FileNotFoundError, Exception):
        return None

    try:
        # Inspect which columns exist (the instruments table has 52 cols;
        # not all may be present if the sync was partial).
        col_rows = conn.execute("PRAGMA table_info(instruments)").fetchall()
        all_cols = {r["name"] for r in col_rows if r["name"] != "_ingested_at"}
        wanted = ["TckrSymb", "ExrcPric", "XprtnDt", "OptnStyle",
                  "OptnTp", "CrpnNm", "UndrlygTckrSymb1",
                  # [v2.1] forward-contract enrichment columns:
                  "ISIN", "SctyCtgyNm", "SpcfctnCd"]
        select_cols = [c for c in wanted if c in all_cols]
        if "TckrSymb" not in select_cols:
            return None  # Can't index without the primary key

        select_str = ", ".join(select_cols)
        rows = conn.execute(f"SELECT {select_str} FROM instruments").fetchall()

        index: dict[str, dict] = {}
        for r in rows:
            ticker = (r["TckrSymb"] or "").strip().upper()
            if not ticker:
                continue
            index[ticker] = {k: r[k] for k in select_cols if k != "TckrSymb"}
        return index
    finally:
        conn.close()


def open_positions(underlying: str = "") -> dict:
    """Get open positions (open interest + position breakdown) for an underlying.

    Queries the B3 API derivatives.db (DerivativesOpenPosition CSV bulk
    download) for all options where TckrSymb starts with the underlying,
    then joins with instruments.db to enrich each option with strike,
    expiration date, option style, and company name.

    Args:
        underlying: 4-letter code (e.g. "PETR") or full ticker ("PETR4").
                    Trailing digits are stripped automatically.
                    [v2.1.14] A CLASS ticker (PETR4) filters the book to
                    that class's own series — via the instruments metadata
                    (UndrlygTckrSymb1), with a derivatives.Asst fallback;
                    when neither can answer, the ROOT book answers with
                    "class_filter": "unavailable" (a PETR4 page never
                    silently reads the mixed PETR3+PETR4 book as PETR4's).

    Returns:
        {"status": "ok", "underlying": <normalized>, "underlying_class": ...,
         "class_filter": "exact"|"unavailable"|None, "refdate": ...,
         "summary": {CALL: {...}, PUT: {...}},
         "by_strike": [{strike, call_oi, put_oi, ...}, ...],
         "detail": [{ticker, type, strike, expiration, days_to_expiration,
                     oi, var_oi, covered, blocked, uncovered, total,
                     holders, writers, forward}, ...]}

    Graceful degradation:
        - If derivatives.db doesn't exist → {"status": "not_synced", ...}
        - If instruments.db doesn't exist → returns derivatives data with
          strike=None, days_to_expiration=None (degraded join).
        - Filters: only "EQUITY CALL" + "EQUITY PUT" SgmtNm; rows where
          OpnIntrst=0 AND TtlPos=0 are skipped (no positions).
    """
    if not underlying:
        return {"status": "error", "error": "underlying is required"}

    t = (underlying or "").strip().upper()
    u = _strip_trailing_digits(t)
    cls = t if (t and t != u) else None   # PETR4 → "PETR4"; PETR → None
    if not u:
        return {"status": "error", "error": f"invalid underlying: {underlying}"}

    # [v2.1.14] THE EXACT-CLASS FILTER for the open-positions book: the
    # B3 API CSV carries the class per series on the Asst column (live
    # data reads Asst='PETR4') — when present, the SQL itself filters
    # the class's rows. The instruments join below is the second
    # filter (and the primary one when Asst carries the ROOT only).

    # ── Connect to derivatives.db ────────────────────────────────────────
    try:
        conn = connect("derivatives", read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}

    try:
        col_rows = conn.execute("PRAGMA table_info(derivatives)").fetchall()
        all_cols = {r["name"] for r in col_rows if r["name"] != "_ingested_at"}
        if "TckrSymb" not in all_cols:
            return {"status": "error",
                    "error": "derivatives table has no TckrSymb column (sync may be partial)"}

        # Build SELECT for the columns we care about (skip missing ones).
        wanted = ["TckrSymb", "SgmtNm", "OpnIntrst", "VartnOpnIntrst",
                  "CvrdQty", "TtlBlckdPos", "UcvrdQty", "TtlPos",
                  "BrrwrQty", "LndrQty", "FwdPric", "RptDt"]
        select_cols = [c for c in wanted if c in all_cols]
        select_str = ", ".join(select_cols)

        # Filter: SgmtNm IN ('EQUITY CALL', 'EQUITY PUT') AND TckrSymb LIKE 'PETR%'
        # Use parameter binding for the LIKE pattern.
        like_pattern = f"{u}%"
        sql = (
            f"SELECT {select_str} FROM derivatives "
            f"WHERE TckrSymb LIKE ? "
            f"AND (SgmtNm = 'EQUITY CALL' OR SgmtNm = 'EQUITY PUT')"
        )
        sql_params: list = [like_pattern]
        # [v2.1.14] The Asst class filter (probe first — an Asst column
        # that carries only roots must not empty the book).
        asst_filtered = False
        if cls and "Asst" in all_cols:
            probe = conn.execute(
                "SELECT COUNT(*) AS n FROM derivatives "
                "WHERE TckrSymb LIKE ? AND Asst = ?"
                " AND (SgmtNm = 'EQUITY CALL' OR SgmtNm = 'EQUITY PUT')",
                (like_pattern, cls)).fetchone()
            if probe and (probe["n"] or 0) > 0:
                sql += " AND Asst = ?"
                sql_params.append(cls)
                asst_filtered = True
        rows = conn.execute(sql, tuple(sql_params)).fetchall()

        if not rows:
            return {"status": "not_found", "underlying": u,
                    "error": f"no open positions for {u} in derivatives.db"}

        # ── Load instruments index (graceful: None if missing) ──────────
        instr_index = _load_instruments_index()

        # [v2.1.14] THE EXACT-CLASS FILTER, primary path: the instruments
        # metadata names each series' own underlying (UndrlygTckrSymb1
        # = 'PETR4') — when the class was requested and the index can
        # answer, only the class's own rows survive (covers the
        # Asst-empty/Asst-root data; when Asst already filtered, the
        # two filters agree).
        # [v2.1.15] openai P1 (the v2.1.14 review) — THE FILTER RUNS
        # BEFORE THE RptDt PICK: the old order (refdate = max over the
        # ROOT rows → constrain → filter the class) let PETR3's newer
        # reporting date select the snapshot and then filter PETR4 out
        # of it — an "empty but successful" class book. The class's own
        # rows own every selection now.
        class_note: "str | None" = None
        if cls:
            if instr_index is not None:
                _cls_syms = {
                    tk for tk, meta in instr_index.items()
                    if (meta.get("UndrlygTckrSymb1") or "").strip().upper() == cls
                }
                if _cls_syms:
                    rows = [r for r in rows
                            if (r["TckrSymb"] or "").strip().upper() in _cls_syms]
                    class_note = "exact"
                else:
                    # instruments can't resolve the class — the Asst
                    # filter above is the only class separation.
                    class_note = "exact" if asst_filtered else "unavailable"
            else:
                class_note = "exact" if asst_filtered else "unavailable"

        if not rows:
            return {"status": "not_found", "underlying": u,
                    "underlying_class": cls, "class_filter": class_note,
                    "error": f"no open positions for {u}"
                             + (f" class {cls}" if cls else "")
                             + " in derivatives.db"}

        # Determine the reference date (the LATEST RptDt across the
        # CLASS-FILTERED rows).
        refdate = ""
        if "RptDt" in all_cols and rows:
            dates = [r["RptDt"] for r in rows if r["RptDt"]]
            if dates:
                # [v2.1.10] THE LATEST, NOT THE MOST FREQUENT (openai 1.3
                # + deepseek 2 + claude 1 — the v2.1.9 three-review
                # finding): the sync RETAINS older reporting dates, and
                # after a monthly expiry the newer snapshot can carry
                # FEWER series than the pre-expiry day — the frequency
                # heuristic then pinned the Posições tab to the OLDER,
                # busier snapshot while a newer one sat in the DB (a tie
                # wasn't deterministic either — no ORDER BY behind
                # Counter). max() is the one-snapshot contract: the
                # newest retained reporting date owns the view.
                refdate = max(dates)

        # [v2.1.9] THE MULTI-DATE AGGREGATE FIX (openai's B / deepseek's
        # confirmation): the sync engine RETAINS older reporting dates,
        # and this function read every one of them — the KPIs, strike
        # walls and coverage totals summed N days of positions as one.
        # The rows are now CONSTRAINED to the chosen refdate (the one-
        # snapshot contract the docstring always promised).
        if refdate and "RptDt" in all_cols:
            rows = [r for r in rows if r["RptDt"] == refdate] or rows

        # ── Build enriched detail rows + filter zero-position rows ──────
        from datetime import date as _date
        today = _date.today()

        detail: list[dict] = []
        for r in rows:
            oi = _to_int(r["OpnIntrst"]) if "OpnIntrst" in r.keys() else 0
            ttl_pos = _to_int(r["TtlPos"]) if "TtlPos" in r.keys() else 0
            # [v2 fix] OpnIntrst is empty in the CSV for most rows — fall back
            # to TtlPos (total position) so the OI KPIs + chart aren't all 0.
            if oi == 0 and ttl_pos > 0:
                oi = ttl_pos
            # Skip rows with all-zero positions (no open interest + no total).
            if oi == 0 and ttl_pos == 0:
                continue

            ticker = (r["TckrSymb"] or "").strip().upper()
            sgmt = (r["SgmtNm"] or "").strip().upper()
            opt_type = "CALL" if "CALL" in sgmt else "PUT" if "PUT" in sgmt else ""

            # Strike + expiration from the instruments join (or None).
            strike = None
            expiration = ""
            optn_style = ""
            crpn_nm = ""
            undrlyg = ""
            days_to_expiration = None
            if instr_index is not None:
                instr = instr_index.get(ticker)
                if instr:
                    strike = _to_float(instr.get("ExrcPric"))
                    expiration = (instr.get("XprtnDt") or "").strip()
                    optn_style = (instr.get("OptnStyle") or "").strip()
                    crpn_nm = (instr.get("CrpnNm") or "").strip()
                    undrlyg = (instr.get("UndrlygTckrSymb1") or "").strip()
                    if expiration:
                        try:
                            d_exp = _date.fromisoformat(expiration[:10])
                            days_to_expiration = (d_exp - today).days
                        except ValueError:
                            days_to_expiration = None

            detail.append({
                "ticker":              ticker,
                "type":                opt_type,
                "strike":              strike,
                "expiration":          expiration,
                "days_to_expiration":  days_to_expiration,
                "optn_style":          optn_style,
                "company":             crpn_nm,
                "underlying_ticker":   undrlyg,
                "oi":                  oi,
                "var_oi":              _to_int(r["VartnOpnIntrst"]) if "VartnOpnIntrst" in r.keys() else 0,
                "covered":             _to_int(r["CvrdQty"])        if "CvrdQty"        in r.keys() else 0,
                "blocked":             _to_int(r["TtlBlckdPos"])    if "TtlBlckdPos"    in r.keys() else 0,
                "uncovered":           _to_int(r["UcvrdQty"])       if "UcvrdQty"       in r.keys() else 0,
                "total":               ttl_pos,
                "holders":             _to_int(r["BrrwrQty"])       if "BrrwrQty"       in r.keys() else 0,
                "writers":             _to_int(r["LndrQty"])        if "LndrQty"        in r.keys() else 0,
                "forward":             _to_float(r["FwdPric"])      if "FwdPric"        in r.keys() else None,
            })

        if not detail:
            return {"status": "not_found", "underlying": u,
                    "error": f"no open positions (all zero) for {u}"}

        # ── Summary: CALL vs PUT totals ─────────────────────────────────
        def _sum(field: str, opt_type: str) -> int:
            return sum(d[field] for d in detail if d["type"] == opt_type)

        summary = {}
        for ot in ("CALL", "PUT"):
            oi_t = _sum("oi", ot)
            cov = _sum("covered", ot)
            blk = _sum("blocked", ot)
            unc = _sum("uncovered", ot)
            tot = _sum("total", ot)
            hld = _sum("holders", ot)
            wtr = _sum("writers", ot)
            summary[ot] = {
                "oi":         oi_t,
                "var_oi":     _sum("var_oi", ot),
                "covered":    cov,
                "blocked":    blk,
                "uncovered":  unc,
                "total":      tot,
                "holders":    hld,
                "writers":    wtr,
                "covered_pct":   (cov / tot * 100.0) if tot > 0 else 0.0,
                "uncovered_pct": (unc / tot * 100.0) if tot > 0 else 0.0,
            }

        # ── by_strike: aggregate OI per strike (for the bar chart) ──────
        strike_map: dict[float, dict] = {}
        for d in detail:
            if d["strike"] is None:
                continue
            s = d["strike"]
            if s not in strike_map:
                strike_map[s] = {"strike": s, "call_oi": 0, "put_oi": 0,
                                 "call_total": 0, "put_total": 0,
                                 "call_count": 0, "put_count": 0}
            bucket = strike_map[s]
            if d["type"] == "CALL":
                bucket["call_oi"]    += d["oi"]
                bucket["call_total"] += d["total"]
                bucket["call_count"] += 1
            elif d["type"] == "PUT":
                bucket["put_oi"]    += d["oi"]
                bucket["put_total"] += d["total"]
                bucket["put_count"] += 1
        by_strike = sorted(strike_map.values(), key=lambda b: b["strike"])

        return {
            "status":         "ok",
            "underlying":     u,
            "underlying_class": cls,
            "class_filter":   class_note,
            "refdate":        refdate,
            "instruments_ok": instr_index is not None,
            "count":          len(detail),
            "summary":        summary,
            "by_strike":      by_strike,
            "detail":         detail,
        }
    finally:
        conn.close()


def open_positions_history(underlying: str = "") -> dict:
    """[v2.1.9] Per-reporting-date open-position aggregates — the
    Opções EVOLUÇÃO data (the user's workbook: the OPT sheet's R1:U7
    summary block computed PER DAY).

    The workbook's original Google formulas (the xlsx export kept them
    as ``__xludf.DUMMYFUNCTION``):

        PM C (Call) = SUMPRODUCT((tipo="Call"), strike, TtlPos)
                      / SUMIF(tipo="Call", TtlPos)

    — the COMPOSITE MEDIUM strike (strike médio composto): each series'
    exercise price weighted by its TOTAL open position (Coberta +
    Travada + Descoberta). The count-based simple average (the sheet's
    PM) is obsolete — only the composite ships here.

    One row per retained RptDt (the sync engine keeps every reporting
    date it has synced — the history ACCRUES one snapshot per day the
    user syncs b3_derivatives):

        {"status": "ok", "underlying": "PETR", "days": [
            {"date": "2026-12-03",
             "call_count": 1000, "put_count": 964,      # séries c/ posição
             "call_pmc": 47.53, "put_pmc": 40.61,       # strike médio composto
             "call_diff": ..., "call_oi": N, "put_oi": N,
             "joined_call": 998, "joined_put": 960},     # strike-joined series
         … ascending by date],
         "instruments_ok": bool}

    Strike joins come from instruments.db (ExrcPric); a series without
    a join drops from the WEIGHTED sums (disclosed by the joined_*
    counts — a partial instruments sync shows a lower coverage, never a
    silent wrong number). "not_synced" when derivatives.db is missing.
    """
    if not underlying:
        return {"status": "error", "error": "underlying is required"}
    t = (underlying or "").strip().upper()
    u = _strip_trailing_digits(t)
    cls = t if (t and t != u) else None
    if not u:
        return {"status": "error", "error": f"invalid underlying: {underlying}"}

    try:
        conn = connect("derivatives", read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}

    try:
        col_rows = conn.execute("PRAGMA table_info(derivatives)").fetchall()
        all_cols = {r["name"] for r in col_rows if r["name"] != "_ingested_at"}
        if "TckrSymb" not in all_cols or "RptDt" not in all_cols:
            return {"status": "error",
                    "error": "derivatives table lacks TckrSymb/RptDt "
                             "(sync may be partial)"}

        like_pattern = f"{u}%"
        sql = (
            "SELECT TckrSymb, SgmtNm, TtlPos, RptDt FROM derivatives "
            "WHERE TckrSymb LIKE ? "
            "AND (SgmtNm = 'EQUITY CALL' OR SgmtNm = 'EQUITY PUT')"
            " ORDER BY RptDt"
        )
        sql_params: list = [like_pattern]
        # [v2.1.14] THE EXACT-CLASS FILTER (see open_positions): the
        # Asst column first (probe — never empty the book on a
        # root-only Asst), the instruments join below as the primary
        # path. A PETR4 evolução reads the PETR4 book only.
        asst_filtered = False
        if cls and "Asst" in all_cols:
            probe = conn.execute(
                "SELECT COUNT(*) AS n FROM derivatives "
                "WHERE TckrSymb LIKE ? AND Asst = ?"
                " AND (SgmtNm = 'EQUITY CALL' OR SgmtNm = 'EQUITY PUT')",
                (like_pattern, cls)).fetchone()
            if probe and (probe["n"] or 0) > 0:
                sql += " AND Asst = ?"
                sql_params.append(cls)
                asst_filtered = True
        rows = conn.execute(sql, tuple(sql_params)).fetchall()
        if not rows:
            return {"status": "not_found", "underlying": u,
                    "error": f"no open positions for {u} in derivatives.db"}

        instr_index = _load_instruments_index()

        # [v2.1.14] The instruments class set — the primary filter when
        # Asst didn't answer (and a no-op when it did).
        class_note: "str | None" = None
        _cls_syms: set = set()
        if cls:
            if instr_index is not None:
                _cls_syms = {
                    tk for tk, meta in instr_index.items()
                    if (meta.get("UndrlygTckrSymb1") or "").strip().upper() == cls
                }
                class_note = "exact" if (_cls_syms or asst_filtered) \
                    else "unavailable"
            else:
                class_note = "exact" if asst_filtered else "unavailable"

        # per (date, side): count of series with TtlPos > 0 + the weighted
        # strike sums (strike-joined series only) + total position weight
        agg: dict[str, dict[str, dict[str, float]]] = {}
        for r in rows:
            date = (r["RptDt"] or "").strip()
            if not date:
                continue
            _rtk = (r["TckrSymb"] or "").strip().upper()
            if cls and _cls_syms and _rtk not in _cls_syms:
                continue
            sgmt = (r["SgmtNm"] or "").strip().upper()
            side = "CALL" if "CALL" in sgmt else "PUT" if "PUT" in sgmt else ""
            if not side:
                continue
            ttl = _to_int(r["TtlPos"]) if "TtlPos" in r.keys() else 0
            if ttl <= 0:
                continue
            day = agg.setdefault(date, {"CALL": {"n": 0, "joined": 0,
                                                 "w": 0.0, "wt": 0},
                                        "PUT": {"n": 0, "joined": 0,
                                                "w": 0.0, "wt": 0}})
            a = day[side]
            a["n"] += 1
            if instr_index is not None:
                instr = instr_index.get((r["TckrSymb"] or "").strip().upper())
                strike = _to_float(instr.get("ExrcPric")) if instr else None
                if strike is not None and strike > 0:
                    a["joined"] += 1
                    a["w"] += strike * ttl
                    a["wt"] += ttl

        days = []
        for date in sorted(agg):
            day = {"date": date}
            for side in ("CALL", "PUT"):
                a = agg[date][side]
                day[f"{side.lower()}_count"] = int(a["n"])
                day[f"{side.lower()}_oi"] = int(a["wt"])
                day[f"joined_{side.lower()}"] = int(a["joined"])
                day[f"{side.lower()}_pmc"] = (
                    round(a["w"] / a["wt"], 4) if a["wt"] > 0 else None)
            days.append(day)

        return {"status": "ok", "underlying": u,
                "underlying_class": cls,
                "class_filter": class_note,
                "days": days,
                "instruments_ok": instr_index is not None}
    finally:
        conn.close()


def lookup_option_positions(ticker: str = "") -> dict:
    """Look up open positions for a SINGLE option ticker.

    Lighter than open_positions() — fetches just one row from derivatives.db.
    Used by the Cadeia de Opções tab to enrich each chain row with
    OI / Coberta / Descoberta columns.

    Args:
        ticker: Option ticker (e.g. "PETRA201"). Required.

    Returns:
        {"status": "ok", "ticker": ..., "oi": N, "covered": N,
         "uncovered": N, "blocked": N, "total": N,
         "holders": N, "writers": N, "var_oi": N, "forward": float|None}

        Returns {"status": "not_found", ...} if the ticker isn't in
        derivatives.db or has no positions.
    """
    if not ticker:
        return {"status": "error", "error": "ticker is required"}

    t = ticker.strip().upper()

    try:
        conn = connect("derivatives", read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}

    try:
        col_rows = conn.execute("PRAGMA table_info(derivatives)").fetchall()
        all_cols = {r["name"] for r in col_rows if r["name"] != "_ingested_at"}
        if "TckrSymb" not in all_cols:
            return {"status": "error",
                    "error": "derivatives table has no TckrSymb column"}

        wanted = ["TckrSymb", "OpnIntrst", "VartnOpnIntrst", "CvrdQty",
                  "TtlBlckdPos", "UcvrdQty", "TtlPos", "BrrwrQty", "LndrQty",
                  "FwdPric"]
        # [v2.1.10] RptDt joins the wanted set when the table carries it
        # (openai 1.1 — the dormant-API debt the review flagged): the
        # sync RETAINS older reporting dates, so a bare LIMIT 1 read an
        # ARBITRARY historical snapshot. The newest reporting date for
        # that ticker owns the row now (deterministic + current).
        if "RptDt" in all_cols:
            wanted = ["RptDt"] + wanted
        select_cols = [c for c in wanted if c in all_cols]
        select_str = ", ".join(select_cols)

        if "RptDt" in all_cols:
            row = conn.execute(
                f"SELECT {select_str} FROM derivatives WHERE TckrSymb = ? "
                "ORDER BY RptDt DESC LIMIT 1",
                (t,),
            ).fetchone()
        else:
            row = conn.execute(
                f"SELECT {select_str} FROM derivatives WHERE TckrSymb = ? LIMIT 1",
                (t,),
            ).fetchone()

        if not row:
            return {"status": "not_found", "ticker": t,
                    "error": f"no open positions for {t}"}

        return {
            "status":    "ok",
            "ticker":    t,
            "oi":        _to_int(row["OpnIntrst"])      if "OpnIntrst"      in row.keys() else 0,
            "var_oi":    _to_int(row["VartnOpnIntrst"]) if "VartnOpnIntrst" in row.keys() else 0,
            "covered":   _to_int(row["CvrdQty"])        if "CvrdQty"        in row.keys() else 0,
            "blocked":   _to_int(row["TtlBlckdPos"])    if "TtlBlckdPos"    in row.keys() else 0,
            "uncovered": _to_int(row["UcvrdQty"])       if "UcvrdQty"       in row.keys() else 0,
            "total":     _to_int(row["TtlPos"])         if "TtlPos"         in row.keys() else 0,
            "holders":   _to_int(row["BrrwrQty"])       if "BrrwrQty"       in row.keys() else 0,
            "writers":   _to_int(row["LndrQty"])        if "LndrQty"        in row.keys() else 0,
            "forward":   _to_float(row["FwdPric"])      if "FwdPric"        in row.keys() else None,
        }
    finally:
        conn.close()


# ── [v2.1] Forward Positions (EQUITY FORWARD) ───────────────────────────────
#
# B3 routes stock term contracts (BDI 26) to the BTC (Balcão Organizado) —
# the COTAHIST table has 0 rows for stock term in 17 years of history. The
# new b3.api derivatives.db (DerivativesOpenPosition CSV bulk download)
# DOES have EQUITY FORWARD entries (one per stock with an open forward
# position): ticker "PETR4T" is the forward contract for PETR4, with
# OpnIntrst (open interest in contracts), CurQty (total contracted quantity
# in shares), and FwdPric (aggregate forward price in R$, PT-BR format).
#
# The forward_price_per_share = FwdPric / CurQty gives the average agreed
# forward price per share. This is the closest thing to a "term price" for
# stocks — the term skill uses it as the fallback when COTAHIST has no data.
#
# Joined with instruments.db (SctyCtgyNm, ISIN, SpcfctnCd, CrpnNm) for the
# contract snapshot. Graceful degradation: if instruments.db is missing,
# returns derivatives data with company="" etc. (instruments_ok=False).

def forward_positions(ticker: str = "") -> dict:
    """Get the EQUITY FORWARD open position for a stock ticker.

    Constructs the forward ticker (`{TICKER}T` — e.g. PETR4 → PETR4T) and
    queries derivatives.db WHERE SgmtNm = 'EQUITY FORWARD' (also accepts
    the bare 'FORWARD' segment name used in some B3 CSV snapshots). Joins
    instruments.db on TckrSymb for company name, ISIN, security category,
    and specification.

    Used by the term skill as a fallback when COTAHIST has no term data
    (which is always for stocks — B3 routes stock term to BTC). Shows the
    forward contract snapshot (open interest, total quantity, forward
    price per share) instead of the "Sem dados" fallback.

    Args:
        ticker: Stock ticker (e.g. "PETR4", "VALE3"). Required.
                Trailing digits are NOT stripped — PETR4T ≠ PETR3T.
                If the ticker already ends in "T" (e.g. "PETR4T"), it is
                used as-is.

    Returns:
        {"status": "ok",
         "ticker": "PETR4T", "underlying": "PETR4", "refdate": "2026-08-21",
         "company": "PETROLEO BRASILEIRO S.A. PETROBRAS",
         "isin": "BRPETRTNP008",
         "security_category": "COMMON EQUITIES FORWARD",
         "specification": "PN      N2",
         "open_interest": 1196,
         "total_quantity": 1358721,
         "forward_price_aggregate": 58828062.67,
         "forward_price_per_share": 43.32,
         "instruments_ok": True}

    Graceful degradation:
        - If derivatives.db doesn't exist → {"status": "not_synced", ...}
        - If instruments.db doesn't exist → returns derivatives data with
          company="", isin="", security_category="", specification="",
          instruments_ok=False.
        - If the forward ticker isn't in derivatives.db → {"status": "not_found", ...}
        - If FwdPric or CurQty is missing/zero → forward_price_per_share=None.
    """
    if not ticker:
        return {"status": "error", "error": "ticker is required"}

    t = (ticker or "").strip().upper()
    if not t:
        return {"status": "error", "error": "ticker is required"}

    # Construct the forward ticker: append "T" (PETR4 -> PETR4T).
    # If the input already ends in "T" (e.g. user passed "PETR4T"), use as-is.
    fwd_ticker = t if t.endswith("T") else t + "T"
    underlying = t[:-1] if t.endswith("T") else t

    # ── Connect to derivatives.db ────────────────────────────────────────
    try:
        conn = connect("derivatives", read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}
    except Exception as e:
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}

    try:
        col_rows = conn.execute("PRAGMA table_info(derivatives)").fetchall()
        all_cols = {r["name"] for r in col_rows if r["name"] != "_ingested_at"}
        if "TckrSymb" not in all_cols:
            return {"status": "error",
                    "error": "derivatives table has no TckrSymb column (sync may be partial)"}

        # Build SELECT for the columns we care about (skip missing ones).
        wanted = ["TckrSymb", "SgmtNm", "OpnIntrst", "CurQty", "FwdPric", "RptDt"]
        select_cols = [c for c in wanted if c in all_cols]
        select_str = ", ".join(select_cols)

        # Filter: TckrSymb = ? AND SgmtNm matches FORWARD.
        # Accept both 'EQUITY FORWARD' (the documented B3 segment name) and
        # the bare 'FORWARD' that appears in some B3 CSV snapshots.
        row = conn.execute(
            f"SELECT {select_str} FROM derivatives "
            f"WHERE TckrSymb = ? "
            f"AND (SgmtNm = 'EQUITY FORWARD' OR SgmtNm = 'FORWARD') "
            f"LIMIT 1",
            (fwd_ticker,),
        ).fetchone()

        if not row:
            return {"status": "not_found", "ticker": fwd_ticker,
                    "underlying": underlying,
                    "error": f"no EQUITY FORWARD position for {fwd_ticker}"}

        # ── Parse derivatives fields ─────────────────────────────────────
        refdate = ""
        if "RptDt" in row.keys() and row["RptDt"]:
            refdate = (row["RptDt"] or "").strip()

        open_interest = _to_int(row["OpnIntrst"]) if "OpnIntrst" in row.keys() else 0
        total_quantity = _to_int(row["CurQty"])    if "CurQty"    in row.keys() else 0
        fwd_agg = _to_float(row["FwdPric"])        if "FwdPric"   in row.keys() else None

        # Forward price per share = aggregate / total quantity (R$ per share).
        fwd_per_share: float | None = None
        if fwd_agg is not None and total_quantity > 0:
            fwd_per_share = round(fwd_agg / total_quantity, 2)

        # ── Join with instruments.db for company name, ISIN, etc. ────────
        instr_index = _load_instruments_index()
        company = ""
        isin = ""
        scty_ctgy = ""
        spec = ""
        if instr_index is not None:
            instr = instr_index.get(fwd_ticker)
            if instr:
                company = (instr.get("CrpnNm") or "").strip()
                isin = (instr.get("ISIN") or "").strip()
                scty_ctgy = (instr.get("SctyCtgyNm") or "").strip()
                spec = (instr.get("SpcfctnCd") or "").strip()

        return {
            "status":                     "ok",
            "ticker":                     fwd_ticker,
            "underlying":                 underlying,
            "refdate":                    refdate,
            "company":                    company,
            "isin":                       isin,
            "security_category":          scty_ctgy,
            "specification":              spec,
            "open_interest":              open_interest,
            "total_quantity":             total_quantity,
            "forward_price_aggregate":    fwd_agg,
            "forward_price_per_share":    fwd_per_share,
            "instruments_ok":             instr_index is not None,
        }
    finally:
        conn.close()
