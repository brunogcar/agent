"""data_sources/b3/cotahist/sync_engine.py -- Download + parse COTAHIST ZIP files.

Downloads annual COTAHIST ZIP files from B3, parses the fixed-width text
format (streaming — line by line, not loading full 765MB into memory),
and stores to SQLite with batch commits.

Default: syncs 2010-present (matching CVM DFP start year).
Each year is ~87MB ZIP → ~765MB TXT → ~2-5 min download + parse + store.

[I12] Incremental sync: for the current year, when force=False, only INSERT
rows with refdate > MAX(refdate) in the DB. This avoids re-parsing + re-inserting
~170K rows when only 1 new trading day was added. Past years are skipped
entirely (already synced). When force=True, full-refresh (DELETE year + re-INSERT).

[v1.28.2] BDR backfill: BDRs (BDI 34/35/36) joined BDI_FILTER, but a DB
synced before the extension has no BDR rows for ingested dates — and the
incremental path can't add them. When the CURRENT year is synced but carries
zero BDR rows, _sync_year falls through to the full path once (delete year +
rebuild with the extended filter). Past years keep their pre-BDR state unless
force-synced by hand.
"""

from __future__ import annotations

import io
import logging
import sqlite3
import time
import zipfile
from datetime import datetime, timezone

import httpx

from data_sources.b3.cotahist.catalog import (
    COTAHIST_URL, FIRST_YEAR, CSV_ENCODING,
    COTAHIST_LAYOUT, NUMERIC_COLS, INTEGER_COLS, BDI_FILTER,
    connect, ensure_schema,
)
# [v1.2] Derivatives support — options, term, forward stored in the same DB.
# [v1.3] Merged — derivatives constants + parser now live in cotahist/catalog.py
from data_sources.b3.cotahist.catalog import (
    DERIVATIVES_BDI_FILTER, parse_option_ticker, BDI_TO_DERIVATIVE_TYPE,
    ensure_derivatives_schema as _ensure_deriv_schema,
)

BATCH_SIZE = 50000  # commit every 50K rows (~1MB per batch)


# [I9] Set up logger.
_logger = logging.getLogger("b3.cotahist")
if not _logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("[%(name)s] %(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)


def _progress(msg: str) -> None:
    """[I9] Log via stdlib logging."""
    _logger.info(msg)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_latest_refdate(conn, year: int) -> str:
    """[I12] Get the latest refdate for a year in the DB.

    Returns "" if the year has no rows.
    """
    try:
        row = conn.execute(
            f"SELECT MAX(refdate) as d FROM cotahist WHERE refdate LIKE '{year}%'"
        ).fetchone()
        return row["d"] if row and row["d"] else ""
    except sqlite3.Error:
        return ""


# [v1.28.2] BDR BDI codes (Nível I/II/III) — the filter extension that
# brought BDRs into the DB. Kept local to the sync so catalog.py owns the
# FILTER set and the sync engine owns the backfill decision.
_BDR_BDIS = (34, 35, 36)


def _bdr_rows_missing(conn, year: int) -> bool:
    """[v1.28.2] True when the year's stored rows carry ZERO BDR codes.

    A DB synced before the BDR filter extension (BDI 34/35/36) has no BDR
    rows for dates already ingested — and the incremental path only
    inserts rows NEWER than the latest refdate, so BDRs would stay
    missing forever. The probe rides idx_cotahist_refdate (year range)
    and short-circuits at the first BDR row found: on a BDR-carrying DB
    it stops within the first session block, on a pre-extension DB it
    scans the year once (~1s on a 1GB DB — a sync operation anyway).
    """
    in_list = ",".join(str(c) for c in _BDR_BDIS)
    try:
        row = conn.execute(
            f"SELECT 1 FROM cotahist "
            f"WHERE refdate >= ? AND bdi_code IN ({in_list}) LIMIT 1",
            (f"{year}-01-01",),
        ).fetchone()
        return row is None
    except sqlite3.Error:
        # Table missing / schema oddity — let the normal paths handle it.
        return False


# ── Public API ───────────────────────────────────────────────────────────────

def sync(
    year: int = 0,
    years: list[int] | None = None,
    force: bool = False,
    trace_id: str = "",
) -> dict:
    """Download and store COTAHIST data for one or more years.

    Args:
        year: Single year (e.g., 2025). Ignored if `years` is given.
        years: List of years. Takes precedence over `year`.
               If neither given, syncs current year.
        force: Re-download even if already synced.
        trace_id: Tracer ID.

    Returns:
        For single year: the per-year result dict.
        For multiple years: {"status": "ok", "results": {year: result, ...}, ...}
    """
    # Determine which years to sync
    if years:
        targets = sorted(set(years))
    elif year:
        targets = [year]
    else:
        targets = [datetime.now().year]

    if len(targets) == 1:
        return _sync_year(targets[0], force=force)

    # Multiple years — aggregate
    results = {}
    synced = skipped = errors = 0
    for y in targets:
        r = _sync_year(y, force=force)
        results[y] = r
        st = r.get("status")
        if st == "ok":
            synced += 1
        elif st == "skipped":
            skipped += 1
        else:
            errors += 1

    return {
        "status": "ok",
        "total": len(targets),
        "synced": synced,
        "skipped": skipped,
        "errors": errors,
        "results": results,
    }


def sync_full_history(force: bool = False) -> dict:
    """Download and store COTAHIST data for ALL years (2010 to current).

    [v3] Also available as ``sync_all()`` for consistency with other data sources
    (BCB SGS, B3 dividends, B3 index all use ``sync_all``).
    """
    """Sync all years from FIRST_YEAR (2010) to current year.

    Args:
        force: Re-download even if already synced.
    """
    current_year = datetime.now().year
    years = list(range(FIRST_YEAR, current_year + 1))
    return sync(years=years, force=force)


# ── Internal: sync a single year ─────────────────────────────────────────────

def _sync_year(year: int, force: bool = False) -> dict:
    """Download, parse, and store COTAHIST data for a single year.

    [I12] Incremental sync: when force=False and the year is already in the DB,
    only INSERT rows with refdate > MAX(refdate). This avoids re-parsing +
    re-inserting ~170K rows when only 1 new trading day was added. When
    force=True, full-refresh (DELETE year + re-INSERT all rows).
    """
    t0 = time.time()
    now = _now()

    conn = connect(read_only=False)
    ensure_schema(conn)
    try:
        # [I12] Check if already synced (non-force).
        if not force:
            existing = conn.execute(
                "SELECT * FROM sync_state WHERE year=?", (year,),
            ).fetchone()
            if existing:
                # Already synced — check if we need incremental update.
                latest_in_db = _get_latest_refdate(conn, year)
                if latest_in_db:
                    # [v1.28.2] BDR BACKFILL — a year synced before BDI
                    # 34/35/36 joined BDI_FILTER has no BDR rows, and the
                    # incremental path (below) only inserts rows NEWER
                    # than latest_in_db, so BDRs would NEVER land. When
                    # the CURRENT year carries zero BDR rows, fall through
                    # to the full path once: it deletes + rebuilds the
                    # year with the extended filter (one ~87MB download,
                    # a few minutes). Past years are left alone (the
                    # registry syncs the current year; force-sync older
                    # ones by hand if their BDR history is wanted).
                    if year == datetime.now().year and _bdr_rows_missing(conn, year):
                        _progress(
                            f"[cotahist] Year {year}: no BDR rows (BDI 34/35/36) "
                            f"— full re-sync to backfill the BDR universe"
                        )
                    else:
                        # Incremental: download + parse, but only INSERT new rows.
                        _progress(f"[cotahist] Year {year}: incremental sync (latest_in_db={latest_in_db})")
                        result = _incremental_sync(conn, year, latest_in_db, now)
                        if result.get("status") == "ok":
                            duration = round(time.time() - t0, 1)
                            _progress(f"[cotahist] Year {year}: {result['rows']:,} new rows in {duration}s")
                            return {**result, "duration_s": duration, "synced_at": now}
                        # If incremental failed (e.g., download error), fall through to full sync.
                        _progress(f"[cotahist] Year {year}: incremental failed ({result.get('error')}), falling back to full sync")
                else:
                    # No existing rows — skip (already synced but empty).
                    return {
                        "status": "skipped",
                        "year": year,
                        "rows": existing["rows_added"],
                        "synced_at": existing["synced_at"],
                    }

        # Download ZIP
        url = COTAHIST_URL.format(year=year)
        _progress(f"[cotahist] Downloading {url}...")
        try:
            resp = httpx.get(url, timeout=120, follow_redirects=True,
                            headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
        except httpx.HTTPError as e:
            return {"status": "error", "year": year,
                    "error": f"Download failed: {e}"}

        if resp.content[:2] != b"PK":
            return {"status": "error", "year": year,
                    "error": "Response is not a ZIP file"}

        _progress(f"[cotahist] Downloaded {len(resp.content):,} bytes")

        # Parse + store (streaming)
        rows_added = _parse_and_store(conn, resp.content, year, now)
        duration = round(time.time() - t0, 1)

        # Record sync state
        conn.execute(
            "INSERT OR REPLACE INTO sync_state (year, synced_at, rows_added, duration_s) "
            "VALUES (?, ?, ?, ?)",
            (year, now, rows_added, duration),
        )
        conn.commit()

        _progress(f"[cotahist] Year {year}: {rows_added:,} rows in {duration}s")
        return {
            "status": "ok",
            "year": year,
            "rows": rows_added,
            "duration_s": duration,
            "synced_at": now,
        }
    except Exception as e:
        import traceback
        return {"status": "error", "year": year,
                "error": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc()}
    finally:
        conn.close()


def _incremental_sync(conn, year: int, latest_in_db: str, now: str) -> dict:
    """[I12] Download + parse the year's ZIP, but only INSERT rows with refdate > latest_in_db.

    This avoids re-inserting ~170K existing rows when only 1 new trading day
    was added. The ZIP is still downloaded (87MB) — B3 doesn't offer daily
    COTAHIST files at a public URL — but only new rows are written to the DB.
    """
    url = COTAHIST_URL.format(year=year)
    try:
        resp = httpx.get(url, timeout=120, follow_redirects=True,
                        headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
    except httpx.HTTPError as e:
        return {"status": "error", "year": year,
                "error": f"Download failed: {e}"}

    if resp.content[:2] != b"PK":
        return {"status": "error", "year": year,
                "error": "Response is not a ZIP file"}

    # Parse + filter to only new rows (refdate > latest_in_db).
    rows_added = _parse_and_store_filtered(conn, resp.content, year, now, latest_in_db)

    # Update sync state (don't overwrite rows_added — keep the cumulative count).
    conn.execute(
        "INSERT OR REPLACE INTO sync_state (year, synced_at, rows_added, duration_s) "
        "VALUES (?, ?, ?, ?)",
        (year, now, rows_added, 0),  # duration_s=0 for incremental (not measured)
    )
    conn.commit()

    return {"status": "ok", "year": year, "rows": rows_added}


# ── Internal: parse + store (streaming) ──────────────────────────────────────

def _parse_and_store(conn: sqlite3.Connection, zip_bytes: bytes, year: int,
                     ingested_at: str) -> int:
    """Extract ZIP, parse fixed-width lines (streaming), batch insert to SQLite.

    Only processes record type '01' (daily quote records). Skips '00' (header) and '99' (trailer).
    [v1.0.1] Also filters by BDI code (equities, FIIs, ETFs, fractional only).
    [v1.2] Derivatives (options/term/forward) are written to a separate
           `cotahist_derivatives` table in the same DB. Rows with BDI codes in
           DERIVATIVES_BDI_FILTER are parsed + the ticker is decoded (underlying,
           option_type, strike) + written to the derivatives table.
    Uses batch inserts (BATCH_SIZE) for performance.
    """
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))

    # Find the TXT file inside the ZIP
    txt_name = next(
        (n for n in zf.namelist() if n.lower().endswith(('.txt', '.csv'))),
        zf.namelist()[0] if zf.namelist() else None,
    )
    if not txt_name:
        raise ValueError("No TXT file found in COTAHIST ZIP")

    _progress(f"[cotahist] Parsing {txt_name} (streaming)...")

    # Delete old data for this year (equities table)
    conn.execute(f"DELETE FROM cotahist WHERE refdate LIKE '{year}%'")
    # [v1.2] Also delete old derivatives data for this year.
    try:
        _ensure_deriv_schema(conn)
        conn.execute(f"DELETE FROM cotahist_derivatives WHERE refdate LIKE '{year}%'")
    except Exception:
        pass  # derivatives table might not exist yet on first run
    conn.commit()

    # Build column list for equities (exclude id + _ingested_at)
    cols = [c[0] for c in COTAHIST_LAYOUT]  # all layout columns
    col_str = ", ".join(cols) + ", _ingested_at"
    placeholders = ", ".join(["?"] * (len(cols) + 1))
    insert_sql = f"INSERT INTO cotahist ({col_str}) VALUES ({placeholders})"

    # [v1.2] Build column list for derivatives (same layout cols + derived cols)
    deriv_cols = cols + ["underlying", "option_type", "expiration_month", "strike_parsed", "derivative_type"]
    deriv_col_str = ", ".join(deriv_cols) + ", _ingested_at"
    deriv_placeholders = ", ".join(["?"] * (len(deriv_cols) + 1))
    deriv_insert_sql = f"INSERT INTO cotahist_derivatives ({deriv_col_str}) VALUES ({deriv_placeholders})"

    rows_added = 0
    deriv_rows_added = 0
    batch: list[tuple] = []
    deriv_batch: list[tuple] = []

    # Stream the file line by line
    with zf.open(txt_name) as f:
        raw = io.TextIOWrapper(f, encoding=CSV_ENCODING, errors="replace")
        for line in raw:
            line = line.rstrip("\n\r")
            if len(line) < 245:
                continue
            # Only process daily quote records (type 01). Skip header (00) and trailer (99).
            if line[:2] != "01":
                continue

            # [v1.0.1] Filter by BDI code.
            bdi_str = line[10:12].strip()  # positions 11-12 (0-based: 10-11)
            try:
                bdi = int(bdi_str) if bdi_str else 0
            except ValueError:
                bdi = 0

            if bdi in BDI_FILTER:
                # Equities path (existing).
                row = _parse_line(line)
                if row is None:
                    continue
                values = tuple(row.get(c, None) for c in cols) + (ingested_at,)
                batch.append(values)
                if len(batch) >= BATCH_SIZE:
                    conn.executemany(insert_sql, batch)
                    conn.commit()
                    rows_added += len(batch)
                    batch = []
                    if rows_added % 500000 == 0:
                        _progress(f"[cotahist] {rows_added:,} rows stored...")

            elif bdi in DERIVATIVES_BDI_FILTER:
                # [v1.2] Derivatives path — parse + decode ticker + write to derivatives table.
                row = _parse_line(line)
                if row is None:
                    continue
                # Parse the option ticker to extract underlying, type, strike.
                symbol = row.get("symbol", "")
                parsed = parse_option_ticker(symbol)
                if parsed:
                    row["underlying"] = parsed["underlying"]
                    row["option_type"] = parsed["option_type"]
                    row["expiration_month"] = parsed["expiration_month"]
                    # [v2.2.1.0] mistral B6-F1 — THE FILE'S OWN STRIKE
                    # WINS (the digit-decode is the OLD nomenclature:
                    # adjusted strikes rebased the contract and froze
                    # the digits — 90%+ of 2026 option rows disagreed
                    # with the file's strike field, and PETRL14 read
                    # "R$ 14,00" where the file carries 42,2). The
                    # COTAHIST positions-189-201 strike (mapped at
                    # catalog.py as `strike`) is ALWAYS present for
                    # options; the decode only stands as the fallback.
                    _file_strike = row.get("strike")
                    row["strike_parsed"] = (
                        float(_file_strike) if _file_strike not in
                        (None, "", 0, "0", "0.0")
                        else parsed["strike_parsed"])
                else:
                    # Not an option ticker (term/forward/exercise).
                    # [v2] Derive underlying by stripping trailing digits from symbol
                    # (PETR4 -> PETR, VALE3 -> VALE). This allows exercise/term
                    # queries to filter by underlying (same as options).
                    sym = row.get("symbol", "")
                    u_base = sym.strip().upper()
                    while u_base and u_base[-1].isdigit():
                        u_base = u_base[:-1]
                    row["underlying"] = u_base if u_base else None
                    row["option_type"] = None
                    row["expiration_month"] = None
                    row["strike_parsed"] = None
                # [v1.1] Populate derivative_type from BDI code.
                row["derivative_type"] = BDI_TO_DERIVATIVE_TYPE.get(bdi)

                deriv_values = tuple(row.get(c, None) for c in deriv_cols) + (ingested_at,)
                deriv_batch.append(deriv_values)
                if len(deriv_batch) >= BATCH_SIZE:
                    conn.executemany(deriv_insert_sql, deriv_batch)
                    conn.commit()
                    deriv_rows_added += len(deriv_batch)
                    deriv_batch = []
                    if deriv_rows_added % 500000 == 0:
                        _progress(f"[cotahist_deriv] {deriv_rows_added:,} derivatives rows stored...")

    # Insert remaining equities
    if batch:
        conn.executemany(insert_sql, batch)
        conn.commit()
        rows_added += len(batch)

    # [v1.2] Insert remaining derivatives
    if deriv_batch:
        conn.executemany(deriv_insert_sql, deriv_batch)
        conn.commit()
        deriv_rows_added += len(deriv_batch)

    if deriv_rows_added > 0:
        _progress(f"[cotahist_deriv] {deriv_rows_added:,} derivatives rows stored for {year}")

    return rows_added


def _parse_and_store_filtered(conn: sqlite3.Connection, zip_bytes: bytes, year: int,
                               ingested_at: str, latest_in_db: str) -> int:
    """[I12] Parse + store only rows with refdate > latest_in_db.

    Same streaming logic as _parse_and_store, but skips rows whose refdate
    is <= latest_in_db. No DELETE (incremental — preserves existing rows).
    """
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))

    txt_name = next(
        (n for n in zf.namelist() if n.lower().endswith(('.txt', '.csv'))),
        zf.namelist()[0] if zf.namelist() else None,
    )
    if not txt_name:
        raise ValueError("No TXT file found in COTAHIST ZIP")

    _progress(f"[cotahist] Parsing {txt_name} (incremental, filtering > {latest_in_db})...")

    # NO DELETE — incremental sync preserves existing rows.

    cols = [c[0] for c in COTAHIST_LAYOUT]
    col_str = ", ".join(cols) + ", _ingested_at"
    placeholders = ", ".join(["?"] * (len(cols) + 1))
    insert_sql = f"INSERT INTO cotahist ({col_str}) VALUES ({placeholders})"

    deriv_cols = cols + ["underlying", "option_type", "expiration_month", "strike_parsed", "derivative_type"]
    deriv_col_str = ", ".join(deriv_cols) + ", _ingested_at"
    deriv_placeholders = ", ".join(["?"] * (len(deriv_cols) + 1))
    deriv_insert_sql = f"INSERT INTO cotahist_derivatives ({deriv_col_str}) VALUES ({deriv_placeholders})"

    rows_added = 0
    deriv_rows_added = 0
    batch: list[tuple] = []
    deriv_batch: list[tuple] = []
    skipped = 0

    with zf.open(txt_name) as f:
        raw = io.TextIOWrapper(f, encoding=CSV_ENCODING, errors="replace")
        for line in raw:
            line = line.rstrip("\n\r")
            if len(line) < 245:
                continue
            if line[:2] != "01":
                continue

            # [I12] Quick filter: extract refdate (positions 3-10, 1-based) + compare.
            # refdate is YYYYMMDD in the raw line — convert to YYYY-MM-DD for comparison.
            refdate_raw = line[2:10].strip()  # positions 3-10 (0-based: 2-9)
            if len(refdate_raw) == 8:
                refdate_iso = f"{refdate_raw[:4]}-{refdate_raw[4:6]}-{refdate_raw[6:8]}"
                if refdate_iso <= latest_in_db:
                    skipped += 1
                    continue

            bdi_str = line[10:12].strip()
            try:
                bdi = int(bdi_str) if bdi_str else 0
            except ValueError:
                bdi = 0

            if bdi in BDI_FILTER:
                row = _parse_line(line)
                if row is None:
                    continue
                values = tuple(row.get(c, None) for c in cols) + (ingested_at,)
                batch.append(values)
                if len(batch) >= BATCH_SIZE:
                    conn.executemany(insert_sql, batch)
                    conn.commit()
                    rows_added += len(batch)
                    batch = []

            elif bdi in DERIVATIVES_BDI_FILTER:
                row = _parse_line(line)
                if row is None:
                    continue
                symbol = row.get("symbol", "")
                parsed = parse_option_ticker(symbol)
                if parsed:
                    row["underlying"] = parsed["underlying"]
                    row["option_type"] = parsed["option_type"]
                    row["expiration_month"] = parsed["expiration_month"]
                    # [v2.2.1.0] mistral B6-F1 — the file's own strike
                    # wins over the digit-decode (see the annual path's
                    # note above).
                    _file_strike = row.get("strike")
                    row["strike_parsed"] = (
                        float(_file_strike) if _file_strike not in
                        (None, "", 0, "0", "0.0")
                        else parsed["strike_parsed"])
                else:
                    sym = row.get("symbol", "")
                    u_base = sym.strip().upper()
                    while u_base and u_base[-1].isdigit():
                        u_base = u_base[:-1]
                    row["underlying"] = u_base if u_base else None
                    row["option_type"] = None
                    row["expiration_month"] = None
                    row["strike_parsed"] = None
                row["derivative_type"] = BDI_TO_DERIVATIVE_TYPE.get(bdi)

                deriv_values = tuple(row.get(c, None) for c in deriv_cols) + (ingested_at,)
                deriv_batch.append(deriv_values)
                if len(deriv_batch) >= BATCH_SIZE:
                    conn.executemany(deriv_insert_sql, deriv_batch)
                    conn.commit()
                    deriv_rows_added += len(deriv_batch)
                    deriv_batch = []

    if batch:
        conn.executemany(insert_sql, batch)
        conn.commit()
        rows_added += len(batch)

    if deriv_batch:
        conn.executemany(deriv_insert_sql, deriv_batch)
        conn.commit()
        deriv_rows_added += len(deriv_batch)

    _progress(f"[cotahist] Incremental: {rows_added:,} new rows, {deriv_rows_added:,} new derivatives, {skipped:,} skipped (already in DB)")
    return rows_added


def _parse_line(line: str) -> dict | None:
    """Parse one COTAHIST fixed-width line into a dict.

    Handles:
    - Text columns: strip whitespace
    - Integer columns: int()
    - Numeric (real) columns: int(value) / 100.0 (B3 implicit 2 decimals)
    - Date: YYYYMMDD → YYYY-MM-DD
    """
    row = {}
    for name, typ, start, end, _ in COTAHIST_LAYOUT:
        # B3 uses 1-based positions; Python is 0-based
        val = line[start - 1:end].strip()

        if not val:
            row[name] = None
            continue

        try:
            if name in NUMERIC_COLS:
                # B3 stores prices without decimal point (implicit /100)
                # e.g., "539800000000" → 53980000.00
                row[name] = int(val) / 100.0
            elif name in INTEGER_COLS:
                row[name] = int(val)
            elif name == "refdate":
                # YYYYMMDD → YYYY-MM-DD
                row[name] = f"{val[:4]}-{val[4:6]}-{val[6:8]}" if len(val) == 8 else val
            elif name == "maturity":
                # YYYYMMDD → YYYY-MM-DD (may be empty for non-derivatives)
                row[name] = f"{val[:4]}-{val[4:6]}-{val[6:8]}" if len(val) == 8 and val != "00000000" else None
            else:
                row[name] = val
        except (ValueError, TypeError):
            row[name] = val  # keep as string if parse fails

    return row


# [v3] Alias for consistency with other data sources (BCB SGS, B3 dividends, etc.)
sync_all = sync_full_history
