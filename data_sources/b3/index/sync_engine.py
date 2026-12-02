"""data_sources/b3/index/sync_engine.py -- Download + store B3 index compositions.

Syncs index composition from B3 indexProxy into local SQLite (index.db).
Supports:
  sync_index(code)  -- sync a single index
  sync_all()        -- sync all active indices (IBOV, SMLL, BDRX, IFIX, IDIV)

IDEMPOTENT: INSERT OR REPLACE on (index_code, ticker, ref_date) PK.
HISTORICAL: Each sync stores with the ref_date from B3, so historical
compositions are preserved for tracking changes over time.

[v2.0.11] RANK HISTORY: every sync ALSO writes one rank_history
snapshot keyed on the sync DAY (snap_date) — the rank/participation
the API returned that day — plus a one-time backfill from every
historical ref_date already in index_constituents, so the WebUI can
chart a company rising or falling in its index from the very first
run (the user's ask: "save rank per ticker, show the evolution").
"""
from __future__ import annotations

import sys
import time
from datetime import datetime

from data_sources.b3.index.catalog import (
    INDEX_CATALOG, ACTIVE_INDICES, connect, ensure_schema,
)
from data_sources.b3.index.fetcher import fetch_index, fetch_indices_concurrent


def _store_rank_history(conn, index_code: str, constituents: list,
                        verbose: bool = True) -> int:
    """[v2.0.11] One rank_history snapshot for TODAY + the one-time
    backfill from index_constituents' historical ref_dates.

    The backfill uses INSERT OR IGNORE — historical ref_dates fill the
    gaps, today's rows (written after, INSERT OR REPLACE) win for the
    snap_date they share. Returns the snapshot's row count.
    """
    snap_date = datetime.now().strftime("%Y-%m-%d")
    # (a) the one-time backfill: every historical ref_date of this index
    #     becomes a rank_history snapshot dated its own ref_date.
    try:
        conn.execute(
            """INSERT OR IGNORE INTO rank_history
               (index_code, ticker, company_name, rank, participation, snap_date)
               SELECT index_code, ticker, company_name, rank, participation, ref_date
               FROM index_constituents WHERE index_code = ?""",
            (index_code,),
        )
    except Exception as e:
        if verbose:
            print(f"[b3.index] rank_history backfill failed for {index_code}: {e}",
                  file=sys.stderr, flush=True)
    # (b) today's snapshot — one per (ticker, day); a same-day re-sync
    #     replaces it.
    for c in constituents:
        conn.execute(
            """INSERT OR REPLACE INTO rank_history
               (index_code, ticker, company_name, rank, participation, snap_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (index_code, c["ticker"], c.get("company_name"), c.get("rank"),
             c.get("participation"), snap_date),
        )
    return len(constituents)


def sync_index(index_code: str, force: bool = False, verbose: bool = True) -> dict:
    """Sync a single B3 index composition.

    Args:
        index_code: B3 index code (IBOV, SMLL, etc).
        force: Bypass cache.
        verbose: Print progress.

    Returns:
        Dict with sync status, index code, constituent count.
    """
    def _log(msg: str) -> None:
        if verbose:
            print(f"[b3.index] {msg}", file=sys.stderr, flush=True)

    name = INDEX_CATALOG.get(index_code, ("unknown", "", False))[0]
    _log(f"Syncing {index_code} ({name})...")

    result = fetch_index(index_code, force=force)
    if result.get("status") != "ok":
        return result

    constituents = result.get("constituents", [])
    if not constituents:
        return {"status": "not_found", "index": index_code, "error": "No constituents returned"}

    ref_date = result.get("ref_date", "")
    if not ref_date:
        ref_date = datetime.now().strftime("%Y-%m-%d")

    conn = connect(read_only=False)
    ensure_schema(conn)
    try:
        synced_at = result.get("synced_at", datetime.now().isoformat())

        for c in constituents:
            conn.execute(
                """INSERT OR REPLACE INTO index_constituents
                   (index_code, ticker, company_name, type, theorical_qty,
                    participation, rank, ref_date, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (index_code, c["ticker"], c["company_name"], c["type"],
                 c.get("theorical_qty"), c.get("participation"),
                 c.get("rank"), ref_date, synced_at),
            )

        # [v2.0.11] the rank snapshot of the DAY (the user's rank-evolution
        # ask) + the one-time backfill of historical ref_dates.
        _store_rank_history(conn, index_code, constituents, verbose=verbose)

        conn.execute(
            """INSERT OR REPLACE INTO sync_state
               (index_code, last_date, synced_at, row_count)
               VALUES (?, ?, ?, ?)""",
            (index_code, ref_date, synced_at, len(constituents)),
        )
        conn.commit()

        _log(f"  stored {len(constituents)} constituents (ref: {ref_date})")

        return {
            "status": "ok",
            "index": index_code,
            "name": name,
            "constituents_stored": len(constituents),
            "ref_date": ref_date,
            "synced_at": synced_at,
        }
    except Exception as e:
        return {"status": "error", "index": index_code, "error": str(e)}
    finally:
        conn.close()


def sync_all(force: bool = False, verbose: bool = True) -> dict:
    """Sync ALL active indices concurrently.

    Args:
        force: Bypass cache.
        verbose: Print progress.

    Returns:
        Dict with per-index results + summary.
    """
    def _log(msg: str) -> None:
        if verbose:
            print(f"[b3.index] {msg}", file=sys.stderr, flush=True)

    codes = ACTIVE_INDICES
    _log(f"Syncing {len(codes)} active indices: {codes}")
    sync_start = time.time()

    results = fetch_indices_concurrent(codes, force=force)

    conn = connect(read_only=False)
    ensure_schema(conn)
    try:
        synced_at = datetime.now().isoformat()
        summary = {"synced": [], "errors": []}
        total_rows = 0

        for code, result in results.items():
            name = INDEX_CATALOG.get(code, ("unknown", "", False))[0]
            if result.get("status") != "ok":
                _log(f"  {code} ({name}): FAILED - {result.get('error', '')}")
                summary["errors"].append({"index": code, "name": name, "error": result.get("error", "")})
                continue

            constituents = result.get("constituents", [])
            ref_date = result.get("ref_date", "")
            if not ref_date:
                ref_date = datetime.now().strftime("%Y-%m-%d")
            row_synced_at = result.get("synced_at", synced_at)

            for c in constituents:
                conn.execute(
                    """INSERT OR REPLACE INTO index_constituents
                       (index_code, ticker, company_name, type, theorical_qty,
                        participation, rank, ref_date, synced_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (code, c["ticker"], c["company_name"], c["type"],
                     c.get("theorical_qty"), c.get("participation"),
                     c.get("rank"), ref_date, row_synced_at),
                )

            # [v2.0.11] the rank snapshot of the DAY + backfill.
            _store_rank_history(conn, code, constituents, verbose=verbose)

            conn.execute(
                """INSERT OR REPLACE INTO sync_state
                   (index_code, last_date, synced_at, row_count)
                   VALUES (?, ?, ?, ?)""",
                (code, ref_date, row_synced_at, len(constituents)),
            )

            total_rows += len(constituents)
            summary["synced"].append({"index": code, "name": name, "constituents": len(constituents), "ref_date": ref_date})
            _log(f"  {code} ({name}): {len(constituents)} constituents (ref: {ref_date})")

        conn.commit()
        elapsed = time.time() - sync_start
        _log(f"Done in {elapsed:.1f}s - {total_rows} total constituents, {len(summary['errors'])} errors")

        return {
            "status": "ok" if not summary["errors"] else "partial",
            "indices_synced": len(summary["synced"]),
            "indices_failed": len(summary["errors"]),
            "total_constituents": total_rows,
            "elapsed_s": round(elapsed, 1),
            **summary,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}
    finally:
        conn.close()
