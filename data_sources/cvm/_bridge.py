"""data_sources/cvm/_bridge.py -- Shared company resolution for ALL cvm sub-domains.

Resolves a user-provided company identifier (B3 ticker, name fragment, or CNPJ)
into empresa IDs in the DFP/ITR databases.

RESOLUTION ORDER
----------------
1. B3 ticker pattern (PETR4, VALE3) → bridge.db lookup (fast, unambiguous)
2. 14-digit CNPJ → direct DB query (no bridge needed)
3. Name fragment → CAD (cad.db) lookup first, then LIKE search in empresas.nome

[v1.0.1 P2 fix] Step 3 now guards against ambiguous name fragments matching
multiple DIFFERENT companies (different CNPJs). If multiple distinct CNPJs match,
returns a disambiguation error instead of silently merging data.

[v1.0.1 P2 fix] CAD (cad.db) is now the primary name resolver. When cad.db
exists, name lookups go through it first (exact DENOM_COMERC → exact DENOM_SOCIAL
→ LIKE search), returning a single CNPJ. This avoids the ambiguous-fragment
problem at the source. If cad.db doesn't exist, falls back to empresas.nome LIKE.

The bridge (step 1) is optional — if bridge.db doesn't exist or the ticker
isn't found, we fall through to CNPJ or name search. This means all cvm data
sources work without the bridge, just with slightly less convenient input.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from typing import Any

from data_sources.cvm._db import cnpj_digits, dfp_db_path, itr_db_path, bridge_db_path, cad_db_path


# [v1.28.6] THE TICKER RE — one shape everywhere (the same fix the
# WebUI validators.py got in v1.22, now applied to the data-layer
# copies that had drifted letters-only and rejected B3's OWN ticker
# B3SA3 — a digit in the stem is legal B3 symbology — and BDRs like
# A1MD34). Letter + 3-5 alphanumerics + 1-2 digits + optional letter.
_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$")

# [v1.4] CNPJ is normalized to 14 plain digits at the data level (all 8 sync
# engines use cnpj_digits() at ingest since v1.1). _find_empresa_ids() now tries
# direct equality first (uses UNIQUE(cnpj, ano) index — fast), falling back to
# the REPLACE chain only if no results (covers any DB not yet repaired).
_CNPJ_NORM = "REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '')"


def _find_empresa_ids(conn, cnpj: str) -> list:
    """Find empresa IDs by CNPJ — direct equality first (index), REPLACE fallback.

    Tries `WHERE cnpj = ?` first (uses the UNIQUE(cnpj, ano) index — <1ms).
    Falls back to the REPLACE(REPLACE(REPLACE(...))) chain only if no results,
    covering any DB that hasn't been through the normalize_cnpj repair script.
    """
    # Fast path: direct equality (uses index)
    rows = conn.execute(
        "SELECT id, nome FROM empresas WHERE cnpj = ? ORDER BY ano DESC",
        (cnpj,),
    ).fetchall()
    if rows:
        return rows
    # Fallback: REPLACE chain for un-repaired legacy DBs
    return conn.execute(
        f"SELECT id, nome FROM empresas WHERE {_CNPJ_NORM} = ? ORDER BY ano DESC",
        (cnpj,),
    ).fetchall()


def looks_like_ticker(s: str) -> bool:
    """Check if a string looks like a B3 ticker (PETR4, VALE3, etc.)."""
    if not s:
        return False
    s = s.strip().upper()
    return bool(_TICKER_RE.match(s))


def _resolve_via_bridge(ticker: str) -> tuple[str | None, str | None]:
    """Resolve a B3 ticker to (cnpj, cd_cvm).

    RESOLUTION ORDER (v1.3):
    1. FCA (fca.db) — local query, no network. ticker → CNPJ + CD_CVM directly
       from fca_valor_mobiliario + fca_geral tables. Fastest path. Also provides
       listing segment (Novo Mercado, etc.) — see _resolve_via_fca().
    2. bridge.db (ticker_map) — cached from a prior B3 dividends API + CAD sync.
       This is the original bridge resolution path.
    3. B3 dividends API → CAD (via _auto_sync_bridge) — network fallback when
       both FCA and bridge.db miss. See _auto_sync_bridge().

    Returns:
        (cnpj, cd_cvm) — both may be None/empty if all resolution paths fail.
        cnpj is preferred for DFP/ITR joins; cd_cvm is a fallback.
    """
    ticker = ticker.strip().upper()

    # [v1.3] Step 1: FCA (fca.db) — primary source, local query, no network
    fca_cnpj, fca_cd_cvm = _resolve_via_fca(ticker)
    if fca_cnpj:
        return fca_cnpj, fca_cd_cvm

    # Step 2: bridge.db (ticker_map) — cached from prior sync
    bridge = bridge_db_path()
    if not bridge.exists():
        return None, None

    try:
        conn = sqlite3.connect(f"file:{bridge}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT cnpj, cd_cvm FROM ticker_map WHERE ticker = ?",
            (ticker,),
        ).fetchone()
        conn.close()
        if row:
            return row["cnpj"] or None, row["cd_cvm"] or None
    except Exception:
        pass
    return None, None


def _resolve_via_fca(ticker: str) -> tuple[str | None, str | None]:
    """[v1.3] Resolve a B3 ticker via FCA (fca.db) — primary bridge source.

    FCA's fca_valor_mobiliario table maps Codigo_Negociacao (ticker) → CNPJ.
    fca_geral table provides CD_CVM. Both are local SQLite queries — no network.

    Returns:
        (cnpj, cd_cvm) — both may be None if fca.db doesn't exist, the ticker
        isn't found, or CD_CVM isn't available.
    """
    from data_sources.cvm._db import fca_db_path
    fca = fca_db_path()
    if not fca.exists():
        return None, None

    try:
        conn = sqlite3.connect(f"file:{fca}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row

        # Get CNPJ from fca_valor_mobiliario (latest filing)
        row = conn.execute(
            "SELECT CNPJ_Companhia FROM fca_valor_mobiliario "
            "WHERE UPPER(Codigo_Negociacao) = ? "
            "ORDER BY Data_Referencia DESC LIMIT 1",
            (ticker,),
        ).fetchone()

        if not row or not row["CNPJ_Companhia"]:
            conn.close()
            return None, None

        cnpj = cnpj_digits(row["CNPJ_Companhia"])
        if not cnpj:
            conn.close()
            return None, None

        # Get CD_CVM from fca_geral (latest filing for this CNPJ)
        cvm_row = conn.execute(
            "SELECT Codigo_CVM FROM fca_geral "
            "WHERE REPLACE(REPLACE(REPLACE(CNPJ_Companhia,'.',''),'/',''),'-','') = ? "
            "ORDER BY Data_Referencia DESC LIMIT 1",
            (cnpj,),
        ).fetchone()

        cd_cvm = cvm_row["Codigo_CVM"] if cvm_row and cvm_row["Codigo_CVM"] else None
        conn.close()
        return cnpj, cd_cvm
    except Exception:
        return None, None


def _resolve_via_fca_segmento(ticker: str) -> str | None:
    """[v1.3] Get the listing segment (Novo Mercado, Nível 1, etc.) for a ticker.

    Returns the Segmento string or None if FCA not synced or ticker not found.
    Used by the screener skill to filter "only Novo Mercado companies".
    """
    from data_sources.cvm._db import fca_db_path
    fca = fca_db_path()
    if not fca.exists():
        return None

    try:
        conn = sqlite3.connect(f"file:{fca}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT Segmento FROM fca_valor_mobiliario "
            "WHERE UPPER(Codigo_Negociacao) = ? "
            "ORDER BY Data_Referencia DESC LIMIT 1",
            (ticker.strip().upper(),),
        ).fetchone()
        conn.close()
        if row and row["Segmento"]:
            return row["Segmento"]
        return None
    except Exception:
        return None


def _resolve_via_cad(name: str) -> tuple[str | None, str | None]:
    """[v1.0.1] Resolve a name fragment to a single CNPJ via cad.db.

    Tries exact DENOM_COMERC → exact DENOM_SOCIAL → LIKE search.
    Returns (cnpj, company_name) if exactly 1 distinct CNPJ matches.
    Returns (None, None) if 0 matches or if multiple distinct CNPJs match
    (ambiguous — caller should ask for disambiguation).
    """
    cad = cad_db_path()
    if not cad.exists():
        return None, None

    try:
        conn = sqlite3.connect(f"file:{cad}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row

        # Try exact commercial name first
        row = conn.execute(
            "SELECT CNPJ_CIA, DENOM_SOCIAL FROM cia_aberta "
            "WHERE UPPER(DENOM_COMERC) = ? AND SIT = 'ATIVO' LIMIT 1",
            (name.upper(),),
        ).fetchone()
        if row:
            cnpj = cnpj_digits(row["CNPJ_CIA"])
            conn.close()
            return cnpj, row["DENOM_SOCIAL"]

        # Try exact social name
        row = conn.execute(
            "SELECT CNPJ_CIA, DENOM_SOCIAL FROM cia_aberta "
            "WHERE UPPER(DENOM_SOCIAL) = ? AND SIT = 'ATIVO' LIMIT 1",
            (name.upper(),),
        ).fetchone()
        if row:
            cnpj = cnpj_digits(row["CNPJ_CIA"])
            conn.close()
            return cnpj, row["DENOM_SOCIAL"]

        # LIKE search — check if multiple distinct CNPJs match
        rows = conn.execute(
            "SELECT DISTINCT REPLACE(REPLACE(REPLACE(CNPJ_CIA,'.',''),'/',''),'-','') as cnpj, "
            "DENOM_SOCIAL FROM cia_aberta "
            "WHERE (UPPER(DENOM_SOCIAL) LIKE ? OR UPPER(DENOM_COMERC) LIKE ?) "
            "AND SIT = 'ATIVO' LIMIT 5",
            (f"%{name.upper()}%", f"%{name.upper()}%"),
        ).fetchall()
        conn.close()

        if len(rows) == 1:
            return rows[0]["cnpj"], rows[0]["DENOM_SOCIAL"]
        # 0 matches or 2+ distinct CNPJs — ambiguous
        return None, None

    except Exception:
        return None, None


# [v2.1.6] ONE auto-sync attempt per ticker per PROCESS. The read path
# (compute_all_ratios runs its engines in a thread pool) used to fire a
# live B3 fetch from EVERY parallel engine call for a ticker that can
# never resolve — an FII's bridge row is PARTIAL (no CNPJ: FIIs are not
# CVM-registered companhias), so `shares_at` re-fetched on every call,
# forever, and a whole-book walk (the 🌱 Sustentabilidade read) took
# minutes of pure network stampede. The tried-set dedupes the attempt
# itself; a failed/partial attempt NEVER retries this process (the
# explicit sync routes still re-sync — they call the engine directly).
_auto_sync_tried: set[str] = set()
_auto_sync_lock = threading.Lock()


def _auto_sync_bridge(ticker: str) -> bool:
    """[v1.2] Auto-sync a ticker into bridge.db. Returns True on success.

    Called by resolve_company when a ticker isn't in bridge.db. Delegates to
    bridge.sync_engine.sync, which: fetches dividends (if needed) → CAD join →
    upserts bridge.db. If the sync fails (network error, etc.), returns False
    and the resolver falls through to other resolution methods.

    Wrapped in a try/except so resolver failures never crash the caller.
    [v2.1.6] ONE attempt per ticker per process (the _auto_sync_tried set
    above) — the check-and-set sits under one lock so parallel engine
    calls can't stampede the same ticker (the first caller fetches, the
    rest see the attempt already made and fall through instantly).
    """
    tk = (ticker or "").strip().upper()
    if not tk:
        return False
    with _auto_sync_lock:
        if tk in _auto_sync_tried:
            return False
        _auto_sync_tried.add(tk)
    try:
        from data_sources.cvm.bridge.sync_engine import sync as bridge_sync
        result = bridge_sync(ticker=tk, force=False)
        return result.get("status") == "ok"
    except Exception:
        return False


def resolve_company(
    conn: sqlite3.Connection,
    query: str,
    auto_sync: bool = True,
) -> tuple[list[int], str]:
    """Resolve a company identifier to empresa IDs in the connected DB.

    Args:
        conn: SQLite connection to dfp.db or itr.db.
        query: B3 ticker, CNPJ, or company name fragment.
        auto_sync: [v1.2] If True (default), auto-sync the bridge when a ticker
            isn't in bridge.db. This makes the first query for a new ticker
            slower (network fetch) but all subsequent queries instant. Set to
            False for batch operations or tests.

    Returns:
        (empresa_ids, company_name) — list of IDs + the best-matching name.
        ([], "") if not found.

    [v1.0.1 P2] If a name fragment matches multiple distinct companies
    (different CNPJs), returns ([], "") — the caller should surface a
    disambiguation error. This prevents silently merging data from
    unrelated companies.

    [v1.2] Auto-sync-on-demand: when a ticker isn't in bridge.db, the resolver
    calls bridge.sync_engine.sync(ticker=...) transparently, then retries.
    This means you can query DFP/ITR/FRE/IPE with any ticker without pre-syncing
    the bridge — the first query populates it.
    """
    if not query or not query.strip():
        return [], ""

    query = query.strip()

    # Step 1: B3 ticker → bridge → (cnpj, cd_cvm)
    if looks_like_ticker(query):
        cnpj, cd_cvm = _resolve_via_bridge(query)
        # 1a. Try CNPJ first (preferred join key)
        # [v1.4] Uses _find_empresa_ids() — direct equality (index) + REPLACE fallback
        if cnpj:
            rows = _find_empresa_ids(conn, cnpj)
            if rows:
                ids = [r["id"] for r in rows]
                return ids, rows[0]["nome"]
        # 1b. [v1.1] Fallback: try cd_cvm (empresas has a cd_cvm column).
        #     This handles the case where the bridge has cd_cvm but no CNPJ
        #     (CAD miss / stale cad.db / very new listing).
        if cd_cvm:
            rows = conn.execute(
                "SELECT id, nome FROM empresas WHERE cd_cvm = ? ORDER BY ano DESC",
                (str(cd_cvm).strip(),),
            ).fetchall()
            if rows:
                ids = [r["id"] for r in rows]
                return ids, rows[0]["nome"]
        # 1c. [v1.2] Auto-sync-on-demand: if the ticker isn't in bridge.db at all
        #     (both cnpj and cd_cvm are None), automatically sync the bridge for
        #     this ticker, then retry. This makes the bridge self-healing — the
        #     first time a ticker is queried, it's fetched + bridged transparently.
        #     Subsequent queries hit the cache (instant).
        #     Disabled when auto_sync=False (e.g., tests, batch operations).
        if auto_sync and cnpj is None and cd_cvm is None:
            synced = _auto_sync_bridge(query)
            if synced:
                cnpj, cd_cvm = _resolve_via_bridge(query)
                if cnpj:
                    rows = _find_empresa_ids(conn, cnpj)
                    if rows:
                        ids = [r["id"] for r in rows]
                        return ids, rows[0]["nome"]
                if cd_cvm:
                    rows = conn.execute(
                        "SELECT id, nome FROM empresas WHERE cd_cvm = ? ORDER BY ano DESC",
                        (str(cd_cvm).strip(),),
                    ).fetchall()
                    if rows:
                        ids = [r["id"] for r in rows]
                        return ids, rows[0]["nome"]

    # Step 2: CNPJ (14 digits)
    # [v1.4] Uses _find_empresa_ids() — direct equality (index) + REPLACE fallback
    cnpj = cnpj_digits(query)
    if cnpj:
        rows = _find_empresa_ids(conn, cnpj)
        if rows:
            ids = [r["id"] for r in rows]
            return ids, rows[0]["nome"]

    # Step 3a: [v1.0.1] Name → CAD (cad.db) → single CNPJ → DB
    # [v1.4] Uses _find_empresa_ids() — direct equality (index) + REPLACE fallback
    cad_cnpj, cad_name = _resolve_via_cad(query)
    if cad_cnpj:
        rows = _find_empresa_ids(conn, cad_cnpj)
        if rows:
            ids = [r["id"] for r in rows]
            return ids, rows[0]["nome"]
        # CNPJ found in CAD but not in DFP/ITR — company may not have filings
        return [], cad_name or ""

    # Step 3b: [v1.0.1] Fallback — LIKE search in empresas.nome (no CAD available)
    # Guard against ambiguous matches (multiple distinct CNPJs)
    rows = conn.execute(
        "SELECT id, nome, cnpj FROM empresas WHERE nome LIKE ? ORDER BY ano DESC LIMIT 50",
        (f"%{query}%",),
    ).fetchall()
    if rows:
        # Check if all rows belong to the same CNPJ (same company, different years)
        distinct_cnpjs = set(r["cnpj"] for r in rows)
        if len(distinct_cnpjs) > 1:
            # [v1.0.1 P2] Ambiguous — multiple different companies matched.
            # Return empty to signal disambiguation needed.
            company_names = list(set(r["nome"] for r in rows))[:5]
            return [], f"AMBIGUOUS: '{query}' matches {len(distinct_cnpjs)} companies: {company_names}. Use CNPJ or a more specific name."

        # Single company — return all year IDs
        ids = [r["id"] for r in rows]
        return ids, rows[0]["nome"]

    return [], ""


def not_found_message(query: str) -> str:
    """Return a helpful error message for a not-found company."""
    if looks_like_ticker(query):
        return (
            f"Company '{query}' not found. Ticker resolution requires the B3-CVM "
            f"bridge database (bridge.db). Sync it with: "
            f"data_source(domain='cvm', sub_domain='bridge', mode='sync', "
            f"params='{{\"ticker\":\"{query}\"}}'). "
            f"Or search by company name instead: mode='search', "
            f"params='{{\"query\":\"{query}\"}}'"
        )
    return f"Company '{query}' not found in the database."
