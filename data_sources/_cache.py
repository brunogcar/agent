"""data_sources/_cache.py — Persistent engine result cache (cross-skill).

Provides a SQLite-backed cache layer that sits BETWEEN the data sources
(CVM/B3/BCB) and the skills. It persists engine `*_at(company, date)` results
so that when multiple skills compute the same engine for the same company
(e.g., valuation computes revenue_at("PETR4", "2024-06-30"), then financials
computes the same), the second call is a cache hit (0.001s instead of ~1s).

## Why this exists

The in-memory `engine_cache_scope` (ContextVar in skills/_base.py) only
caches within a single `route()` call. When valuation finishes and financials
starts, the in-memory cache is wiped. PETR4's engines get recomputed 5 times
across valuation + financials + historical + screener + comparison. This DB
cache eliminates that redundancy.

## Architecture

    ┌─────────────────────────────────────────────────────┐
    │  skills (valuation, financials, historical, ...)    │
    └────────────────────┬────────────────────────────────┘
                         │ calls
    ┌────────────────────▼────────────────────────────────┐
    │  skills/cvm/calculations/engines/*.py               │
    │  @engine_cached wrapper                             │
    │  ┌─────────────────────────────────────────────┐    │
    │  │ 1. In-memory cache (ContextVar)             │    │
    │  │ 2. DB cache (THIS MODULE)                   │    │
    │  │ 3. Real engine fn (queries DFP/ITR/etc.)    │    │
    │  └─────────────────────────────────────────────┘    │
    └────────────────────┬────────────────────────────────┘
                         │ reads/writes
    ┌────────────────────▼────────────────────────────────┐
    │  memory_db/cache/engine_cache.db                    │
    │  ├── engine_cache        (cached values)            │
    │  ├── engine_cache_meta   (invalidation fingerprints)│
    │  └── sync_versions       (current data versions)    │
    └─────────────────────────────────────────────────────┘

## Invalidation

Per-company fingerprint (NOT the HEAD-check timestamp, which is per-source):
  - DFP/ITR engines: MAX(versao) || '|' || MAX(data_fim_exerc) for that CNPJ
  - COTAHIST engines: MAX(refdate) for that ticker
  - BCB SGS engines: MAX(ref_date) for the series
  - FRE engines: MAX(data_referencia) for that CNPJ

If the fingerprint matches, the cache is valid. If CVM publishes a new filing
(new versao or new period), the fingerprint changes → cache miss → recompute.

## Escape hatch

CVM_SKIP_DB_CACHE=1 env var disables the DB cache entirely (for tests).

## Location

This is a SHARED HELPER (underscore prefix), not a data source domain. It
benefits all 3 data source domains (CVM, B3, BCB) — engines read from DFP/ITR
(CVM), COTAHIST (B3), and SGS (BCB). Putting it in data_sources/cvm/ would
be wrong for the B3/BCB engines.

## Usage (internal — called by skills/cvm/calculations/_registry.py)

    from data_sources._cache import get_cached, set_cached, is_valid

    if is_valid(engine_name, cnpj):
        cached = get_cached(engine_name, cnpj, date)
        if cached is not None:
            return cached["value"]

    result = real_engine_fn(company, date)
    set_cached(engine_name, cnpj, date, result)
    return result
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


# ── Path resolution ──────────────────────────────────────────────────────────

def cache_data_dir() -> Path:
    """Return the cache database directory (creates it if missing).

    [Phase 4 C4] Delegates to data_sources._base.catalog.data_dir("cache").
    Previously mirrored the cvm_db_path() 5-level walk-up fallback (dead
    code — cfg.memory_root is always set in production via MEMORY_ROOT).
    The cross-domain _base.data_dir gives us the canonical resolution chain
    (cfg.memory_root first, cwd/memory_db fallback) for free, so we drop
    the local copy. tests/data_sources/test_cache_smoke.py monkeypatches
    this module attribute directly — the name + signature stay.
    """
    from data_sources._base.catalog import data_dir
    return data_dir("cache")


def db_path() -> Path:
    """Return the path to engine_cache.db."""
    return cache_data_dir() / "engine_cache.db"


# ── Schema ───────────────────────────────────────────────────────────────────

_SCHEMA = """
CREATE TABLE IF NOT EXISTS engine_cache (
    engine_name   TEXT NOT NULL,
    cnpj          TEXT NOT NULL,
    date          TEXT NOT NULL,
    value         REAL,
    computed_at   TEXT NOT NULL,
    PRIMARY KEY (engine_name, cnpj, date)
);

CREATE INDEX IF NOT EXISTS idx_engine_cnpj ON engine_cache(cnpj);

CREATE TABLE IF NOT EXISTS engine_periods (
    engine_name   TEXT NOT NULL,
    cnpj          TEXT NOT NULL,
    args_suffix   TEXT NOT NULL DEFAULT '',
    periods_json  TEXT NOT NULL,
    computed_at   TEXT NOT NULL,
    PRIMARY KEY (engine_name, cnpj, args_suffix)
);

CREATE TABLE IF NOT EXISTS engine_cache_meta (
    engine_name     TEXT NOT NULL,
    cnpj            TEXT NOT NULL,
    source_version  TEXT NOT NULL,
    cached_at       TEXT NOT NULL,
    PRIMARY KEY (engine_name, cnpj)
);

-- [v1.26.1] WebUI payload cache — whole section payloads (the Financeiro
-- overview/statements builds) cached under (namespace, key) with the
-- company fingerprint they were computed from. Rebuilds automatically
-- when the fingerprint changes (new DFP/ITR filing or cotação).
CREATE TABLE IF NOT EXISTS webui_payloads (
    namespace     TEXT NOT NULL,
    key           TEXT NOT NULL,
    fingerprint   TEXT NOT NULL,
    payload_json  TEXT NOT NULL,
    computed_at   TEXT NOT NULL,
    PRIMARY KEY (namespace, key)
);
"""


# ── Connection (simple: open + close per call, protected by lock) ───────────
# [REVERT] The WAL + per-thread connection pool broke cache reads/writes.
# Going back to the proven v2 pattern: threading.Lock + open/close per call.
# This is simpler and correct. The lock serializes DB access but cache ops
# are milliseconds — not a bottleneck vs the seconds of engine computation.

import threading as _threading

_lock = _threading.Lock()
_aux_lock = _threading.Lock()


def connect(read_only: bool = False) -> sqlite3.Connection:
    """Open a connection to engine_cache.db.

    Simple pattern: open, use, close. Protected by _lock at the call sites.
    No connection pooling — avoids stale read issues.

    Args:
        read_only: If True, opens in read-only mode (for get/is_valid queries).
                   If False, opens for writes (creates the DB + schema if missing).

    [WebUI v2.2.1.4] PERF: the schema executescript+commit ran on EVERY
    write-mode connect — every set_cached()/set_cached_periods() call
    (≈100+ per Financeiro/Valuation build) re-ran 6 CREATE statements and
    an extra commit before its real write. On Windows/antivirus disks each
    commit is an fsync — the engine-cache dance alone could add seconds
    per request. Schema now initializes ONCE per process (per path).

    [WebUI v2.2.1.8] PERF (the 180s rebuild's per-write line item): the
    write connection runs ``PRAGMA synchronous = OFF`` — this DB is a
    REBUILDABLE CACHE (any corruption/power-loss costs one rebuild, the
    engine values are pure functions of DFP/ITR/COTAHIST), but each of
    the ~thousands of set_cached() commits a build performs paid a full
    fsync (worst on Windows/antivirus disks — minutes of pure disk
    flushing on a full ratios walk). OFF drops the fsync; process
    crashes stay safe (the rollback journal still applies), only an OS
    crash/power-loss can corrupt — the documented recovery is deleting
    engine_cache.db (the file rebuilds). Read-only connections never
    paid the fsync, so they stay untouched.
    """
    path = db_path()
    if read_only:
        if not path.exists():
            raise FileNotFoundError(f"Cache DB not found at {path}")
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True,
                               check_same_thread=False, timeout=10)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        try:
            conn.execute("PRAGMA synchronous = OFF")
        except sqlite3.Error:
            pass    # a locked/odd VFS falls back to the default — fine
        key = str(path)
        with _aux_lock:
            if not _SCHEMA_ONCE.get(key):
                conn.executescript(_SCHEMA)
                conn.commit()
                _SCHEMA_ONCE[key] = True
    conn.row_factory = sqlite3.Row
    return conn


# [WebUI v2.2.1.4] one-time schema init per process (see connect()).
_SCHEMA_ONCE: dict[str, bool] = {}


# ── Fingerprint cache (60s TTL) ──────────────────────────────────────────────
# [P1 #5] Cache fingerprints in-memory so we don't open DFP/ITR DBs on every
# is_valid() call. The fingerprint only changes when CVM publishes a new filing
# (quarterly max), so 60s TTL eliminates 99% of fingerprint queries.

_FP_TTL = 60  # seconds
_fp_cache: dict[str, tuple[str | None, float]] = {}  # key → (fingerprint, timestamp)


def _get_cached_fingerprint(engine_name: str, company: str) -> str | None:
    """Get fingerprint with 60s in-memory TTL.

    [v2.2.1.16] ITEM 2 (dados) — THE MEMO IS PER SOURCE, NOT PER ENGINE.
    The old key was f"{engine_name}|{company}": ~30 distinct DFP-sourced
    engine functions (revenue_at, earnings_at, ebit_at, …) each triggered
    its OWN DFP+ITR fingerprint refresh per company per TTL window —
    ~120 fingerprint queries (each a connect + MAX/SUM/COUNT over contas)
    for what is 4-5 queries' worth of information. The memo key is now
    the RESOLVED SOURCE (dfp/cotahist/dividends/sgs/fre) + company —
    two engines that share a source share ONE refresh. SGS keys carry
    the series code (different series = different MAX(ref_date) — they
    must not collide). Thread-safety unchanged (_aux_lock).

    [v2.2.0.9 G15 — the root-isolation contract] THE RESOLVED DATA ROOT
    JOINS THE KEY: the fingerprint reads the root's OWN DBs, so a
    data-root switch mid-process must never be answered by the previous
    root's memoized fingerprint (a stale fp silently served wrong
    generation data for the full TTL window).
    """
    source = _ENGINE_SOURCE_MAP.get(engine_name, "dfp")
    series = (_SGS_ENGINE_TO_SERIES.get(engine_name, 11)
              if source == "sgs" else None)
    root = ""
    try:
        from data_sources._base.catalog import resolve_data_root
        root = str(resolve_data_root()[0])
    except Exception:
        root = ""
    key = (f"{root}|{source}|{company}|{series}" if series is not None
           else f"{root}|{source}|{company}")
    import time as _time
    now = _time.time()

    with _aux_lock:
        if key in _fp_cache:
            fp, ts = _fp_cache[key]
            if now - ts < _FP_TTL:
                return fp

    fp = get_current_fingerprint_uncached(engine_name, company,
                                            source=source, series=series)

    with _aux_lock:
        _fp_cache[key] = (fp, now)

    return fp


# ── Escape hatch ─────────────────────────────────────────────────────────────

def is_enabled() -> bool:
    """Check if the DB cache is enabled (not disabled via env var)."""
    return os.environ.get("CVM_SKIP_DB_CACHE") != "1"


# ── Company → CNPJ resolution ────────────────────────────────────────────────

_cnpj_cache: dict[str, tuple[str | None, float | None]] = {}
_cnpj_cache_lock = threading.Lock()


def resolve_cnpj(company: str) -> str | None:
    """Resolve a company identifier (ticker/name/CNPJ) to its CNPJ.

    Uses the bridge resolver (FCA first, then bridge.db). Results are cached
    in-process to avoid repeated bridge lookups for the same company.

    [WebUI v2.2.1.4] PERF: negative results now cache with a short TTL.
    A ticker that can't resolve (FCA/bridge miss) was re-queried on EVERY
    engine call's is_valid()/get_cached()/set_cached() — on a cold
    Financeiro build that's hundreds of FCA + bridge.db opens for the
    same unresolvable name (0.3ms each, ≈0.5s of pure re-lookups in the
    sandbox profile). Negatives now live 60s (a sync landing mid-TTL
    repairs within a minute); positives stay cached forever as before.

    [v2.2.0.9 G15 — the root-isolation contract] THE RESOLVED DATA ROOT
    JOINS THE CACHE KEY: the bridge/FCA reads answer from the root's own
    DBs, so a root switch mid-process must never serve the previous
    root's resolution (a root-scoped bridge can hold a ticker the other
    root never heard of — and vice versa).

    Returns None if the company can't be resolved.
    """
    if not company or not company.strip():
        return None

    company = company.strip()

    # If it's already a 14-digit CNPJ, use it directly
    digits = "".join(c for c in company if c.isdigit())
    if len(digits) == 14:
        return digits

    # [v2.2.0.9 G15] the resolved root rides the key (see docstring).
    root = ""
    try:
        from data_sources._base.catalog import resolve_data_root
        root = str(resolve_data_root()[0])
    except Exception:
        root = ""
    key = f"{root}|{company}"

    # Check in-process cache
    import time as _time
    now = _time.time()
    with _cnpj_cache_lock:
        hit = _cnpj_cache.get(key)
        if hit is not None:
            val, exp = hit
            if val is not None or now < exp:
                return val

    # Resolve via bridge
    try:
        from data_sources.cvm._bridge import _resolve_via_bridge
        cnpj, _ = _resolve_via_bridge(company)
        if cnpj:
            # Normalize to digits only
            cnpj_digits = "".join(c for c in cnpj if c.isdigit())
            if len(cnpj_digits) == 14:
                with _cnpj_cache_lock:
                    _cnpj_cache[key] = (cnpj_digits, None)
                return cnpj_digits
    except Exception:
        pass

    # Negative: short-TTL (a later sync may make it resolvable)
    with _cnpj_cache_lock:
        _cnpj_cache[key] = (None, now + 60.0)
    return None


# ── Fingerprint queries ──────────────────────────────────────────────────────

def _get_dfp_fingerprint(cnpj: str) -> str | None:
    """Get the data fingerprint for a company in DFP/ITR.

    Returns MAX(versao) || '|' || MAX(data_fim_exerc) for that CNPJ.
    This changes when: (1) a new filing version is published (versao++),
    or (2) a new period is added (data_fim_exerc changes).
    """
    try:
        from data_sources.cvm._db import _get_company_fingerprint
        return _get_company_fingerprint(cnpj)
    except Exception:
        return None


def _get_cotahist_fingerprint(ticker: str) -> str | None:
    """Get the data fingerprint for a ticker in COTAHIST.

    Returns MAX(refdate) — the latest price date. Changes daily.

    [v1.28.9] FIX: this queried a ``daily_prices`` table (column
    ``ticker``) that does not exist in the COTAHIST schema — the real
    table is ``cotahist`` (column ``symbol``; the sync engine's layout,
    indexed on (symbol, refdate)). Every call raised "no such table",
    returned None, and the COTAHIST side of every fingerprint silently
    vanished: webui_fingerprint()'s composite never invalidated on new
    quotes (stale financials payloads), and cotahist-source engine
    caches could never validate. Now it reads the real table.
    """
    try:
        from data_sources.b3.cotahist.catalog import connect as connect_cot
        conn = connect_cot(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(refdate) as max_date FROM cotahist WHERE symbol = ?",
                (ticker,),
            ).fetchone()
            return row["max_date"] if row and row["max_date"] else None
        finally:
            conn.close()
    except Exception:
        return None


def _get_sgs_fingerprint(series_code: int = 432) -> str | None:  # [v2.1] Was 11
    """Get the data fingerprint for a BCB SGS series.

    Returns MAX(ref_date) — the latest observation date. Changes daily.
    """
    try:
        from data_sources.bcb.sgs.catalog import connect as connect_sgs
        conn = connect_sgs(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(ref_date) as max_date FROM series_observations "
                "WHERE series_code = ?",
                (series_code,),
            ).fetchone()
            return row["max_date"] if row and row["max_date"] else None
        finally:
            conn.close()
    except Exception:
        return None


def _get_fre_fingerprint(cnpj: str) -> str | None:
    """Get the data fingerprint for a company in FRE.

    Returns MAX(data_referencia) for that CNPJ. Changes quarterly.
    """
    try:
        from data_sources.cvm._db import fre_db_path
        path = fre_db_path()
        if not path.exists():
            return None
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            # FRE documentos table has cnpj + data_referencia
            row = conn.execute(
                "SELECT MAX(data_referencia) as max_date FROM documentos WHERE cnpj = ?",
                (cnpj,),
            ).fetchone()
            return row["max_date"] if row and row["max_date"] else None
        finally:
            conn.close()
    except Exception:
        return None


def _get_dividends_fingerprint(ticker: str) -> str | None:
    """[v2.1.6] The dividends side of the webui composite — MAX(payment
    date, approved date) over BOTH local dividend sources for the
    ticker (the B3 cash_dividends table + the DDM agenda). Changes when
    a new event lands (an isolated dividends sync now invalidates the
    cached DY/DPA/sustainability payloads). None when both are
    unreadable/empty for the ticker.
    """
    parts: list[str] = []
    try:
        from data_sources.b3.dividends.catalog import connect as _b3c
        conn = _b3c(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(COALESCE(payment_date, approved_on)),"
                "       MAX(approved_on) FROM cash_dividends"
                " WHERE ticker = ?", (ticker.upper(),)).fetchone()
            if row and (row[0] or row[1]):
                parts.append(str(row[0] or row[1])[:10])
        finally:
            conn.close()
    except Exception:
        pass
    try:
        from data_sources.ddm.dividends.catalog import connect as _ddmc
        conn = _ddmc(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(COALESCE(payment_date, ex_date, record_date))"
                " FROM dividends WHERE ticker = ?",
                (ticker.upper(),)).fetchone()
            if row and row[0]:
                parts.append(str(row[0])[:10])
        finally:
            conn.close()
    except Exception:
        pass
    return "|".join(parts) if parts else None


# ── Engine → source mapping ──────────────────────────────────────────────────

# Maps engine_name → (source_type, resolver_args)
# source_type determines which fingerprint query to use.
# This is populated lazily from the EngineSpec.source field.
#
# [v1.28.9] FUNCTION-NAME KEYS — the fix under the valuation slowness.
# engine_cache.py's @engine_cached wrapper calls is_valid()/set_cached()
# with fn.__name__ ("price_series", "beta_stats_at", …), NOT the engine
# name ("price", "beta") — so every non-DFP engine below fell through
# to the "dfp" default and had its cache validated against the DFP/ITR
# filing fingerprint. Consequence: every ITR/DFP sync (the auto-on-
# startup one included) invalidated ALL price/beta rows for a company
# and forced the full beta-chain recompute (11 × 5Y COTAHIST series +
# OLS + the 37-metric walk) — the "valuation taking long time again
# after recent updates". The fn-name keys below route each engine
# function to its REAL source; the old engine-name keys stay (harmless,
# and any direct engine-name caller keeps working). Old rows miss
# exactly once (fingerprint changes from dfp:… to cotahist:…) and are
# rewritten with the correct source.
_ENGINE_SOURCE_MAP: dict[str, str] = {
    # DFP+ITR engines (24)
    "revenue": "dfp", "earnings": "dfp", "ebit": "dfp", "ebt": "dfp",
    "cogs": "dfp", "gross_profit": "dfp", "tax": "dfp", "financial_result": "dfp",
    "pl": "dfp", "debt": "dfp", "cash": "dfp", "total_assets": "dfp",
    "current_assets": "dfp", "inventory": "dfp", "receivables": "dfp",
    "ppe": "dfp", "intangibles": "dfp", "payables": "dfp",
    "current_liabilities": "dfp",
    "operating_cf": "dfp", "investing_cf": "dfp", "financing_cf": "dfp",
    "capex": "dfp", "da": "dfp",
    # DVA engines (10) — also DFP+ITR
    "dividends_paid": "dfp", "interest_paid": "dfp", "total_tax": "dfp",
    "value_added": "dfp", "va_gross": "dfp", "va_inputs": "dfp",
    "va_net": "dfp", "va_retentions": "dfp", "va_revenue": "dfp",
    "va_received": "dfp",
    # COTAHIST engines
    "price": "cotahist", "beta": "cotahist",
    # BCB SGS engines
    "selic": "sgs",
    # FRE engines
    "shares": "fre",
    # B3 dividends engine — uses cotahist-style (per-ticker)
    "dividends": "dividends",
    # [v1.28.9] the fn-name keys (what @engine_cached actually passes):
    "price_at": "cotahist", "price_series": "cotahist",
    "beta_at": "cotahist", "beta_stats_at": "cotahist",
    "beta_periods": "cotahist",
    "dividends_at": "dividends", "dividends_periods": "dividends",
    "selic_at": "sgs", "selic_periods": "sgs",
    "shares_at": "fre", "shares_periods": "fre",
}

# [P1 #7] BCB SGS engine → series code mapping
# [v1.28.9] fn-name keys here too — the sgs branch looks the map up with
# the same fn.__name__ string, so "selic_at" fell to the dead series 11
# default (series 11 stopped syncing in v2.1 — MAX(ref_date) of a dead
# series is None → is_valid False → selic never cached).
_SGS_ENGINE_TO_SERIES: dict[str, int] = {
    "selic": 432,  # [v2.1] Was 11 — series 11 stopped syncing after switch to 432
    "selic_at": 432,
    "selic_periods": 432,
}


def _get_dividends_fingerprint(ticker: str) -> str | None:
    """Dividends fingerprint — B3 cash_dividends × DDM agenda combined.

    [v1.26.1] FIX: this used to import the B3 catalog and query a
    ``proventos`` table that only exists in the DDM schema — every call
    raised "no such table", returned None, and the dividends engine
    cache was NEVER valid (DPA recomputed on every request). Now it
    reads what actually exists: MAX(event date) from B3's
    cash_dividends + MAX(payment_date) from DDM's dividends (the DDM
    agenda is the second source the DPA engine merged in v1.26.1 —
    both must be able to invalidate the cache).
    """
    parts: list[str] = []
    try:
        from data_sources.b3.dividends.catalog import connect as connect_b3
        conn = connect_b3(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(COALESCE(payment_date, last_date_prior, "
                "approved_on)) as max_date FROM cash_dividends "
                "WHERE ticker = ?",
                (ticker,),
            ).fetchone()
            if row and row["max_date"]:
                parts.append("b3:" + str(row["max_date"]))
        finally:
            conn.close()
    except Exception:
        pass
    try:
        from data_sources.ddm.dividends.catalog import connect as connect_ddm
        conn = connect_ddm(read_only=True)
        try:
            row = conn.execute(
                "SELECT MAX(payment_date) as max_date FROM dividends "
                "WHERE ticker = ?",
                (ticker,),
            ).fetchone()
            if row and row["max_date"]:
                parts.append("ddm:" + str(row["max_date"]))
        finally:
            conn.close()
    except Exception:
        pass
    return "|".join(parts) if parts else None


def get_current_fingerprint_uncached(engine_name: str, company: str,
                                     source: str | None = None,
                                     series: int | None = None) -> str | None:
    """Get the current data fingerprint for an engine + company (no TTL cache).

    Returns a string like "g2|3|2025-12-31|47|1250" (DFP) or "g2|2026-08-09"
    (COTAHIST) — the [v1.28.7] ENGINE CODE GENERATION tag (see _ENGINE_GEN)
    prefixes the raw data fingerprint ("3|2025-12-31|47|1250" for DFP,
    "2026-08-09" for COTAHIST). The tag rides every fingerprint the cache
    layer writes AND compares (is_valid / set_cached / set_cached_periods all
    go through get_current_fingerprint), so a code generation that changes
    computed values — e.g. the v1.28.7 DFC '6.%' scope fix — makes every old
    untagged row miss exactly once and get rewritten with the tag.
    Returns None if the fingerprint can't be determined (→ cache miss).

    [v2.2.1.16] ITEM 2 — ``source``/``series`` may be PRE-RESOLVED by the
    caller (``_get_cached_fingerprint`` resolves them once to memo per
    SOURCE); omitted, they resolve from the engine name exactly as before.
    """
    if source is None:
        source = _ENGINE_SOURCE_MAP.get(engine_name, "dfp")

    if source == "dfp":
        cnpj = resolve_cnpj(company)
        if not cnpj:
            return None
        fp = _get_dfp_fingerprint(cnpj)
    elif source == "cotahist":
        fp = _get_cotahist_fingerprint(company.strip().upper())
    elif source == "dividends":
        fp = _get_dividends_fingerprint(company.strip().upper())
    elif source == "sgs":
        fp = _get_sgs_fingerprint(
            series if series is not None
            else _SGS_ENGINE_TO_SERIES.get(engine_name, 11))
    elif source == "fre":
        cnpj = resolve_cnpj(company)
        if not cnpj:
            return None
        fp = _get_fre_fingerprint(cnpj)
    else:
        return None

    if fp is None:
        return None
    return f"{_ENGINE_GEN}|{fp}"


def get_current_fingerprint(engine_name: str, company: str) -> str | None:
    """Get the current data fingerprint (with 60s in-memory TTL cache)."""
    return _get_cached_fingerprint(engine_name, company)


# ── Strict JSON encoder ──────────────────────────────────────────────────────
# [P1 #5] Replace default=str with a strict encoder that raises on unknown types
# instead of silently stringifying them (which could corrupt the cache).

class _StrictJSONEncoder(json.JSONEncoder):
    def default(self, obj):
        if hasattr(obj, "isoformat"):
            return obj.isoformat()
        if isinstance(obj, (set, frozenset)):
            return list(obj)
        raise TypeError(
            f"Object of type {type(obj).__name__} is not JSON serializable. "
            f"Engine periods must return list[dict] of str/float/int values."
        )


# ── Cache read/write ─────────────────────────────────────────────────────────

# [WebUI v2.2.1.4] PERF — is_valid() short-TTL memo. Every @engine_cached
# call on a scope miss runs is_valid() → one engine_cache.db open + meta
# query under the global _lock. A Financeiro/Valuation build issues ~100+
# of those for the same (engine, company) pairs. Memoized for 30s; the
# memo is keyed by the CURRENT fingerprint too, so a fingerprint change
# (new sync) never serves a stale verdict. set_cached()/set_cached_periods
# invalidate the pair after writing a fresh meta row.
_ISVALID_TTL = 30.0
_isvalid_memo: dict[tuple[str, str], tuple[str, bool, float]] = {}


def _isvalid_memo_invalidate(engine_name: str, cnpj: str) -> None:
    with _aux_lock:
        _isvalid_memo.pop((engine_name, cnpj), None)


def is_valid(engine_name: str, company: str) -> bool:
    """Check if the cached engine data for this company is still valid.

    Compares the current data fingerprint with the cached fingerprint in
    engine_cache_meta. If they match, the cache is valid.

    [WebUI v2.2.1.4] Memoized (30s TTL, see above) — the answer can only
    change when the fingerprint changes (already TTL-cached) or a fresh
    meta row is written (which invalidates the memo), so a 30s window is
    safe even across processes (a stale False just costs one recompute,
    exactly like a cold cache).
    """
    if not is_enabled():
        return False

    cnpj = resolve_cnpj(company)
    if not cnpj:
        return False

    current_fp = get_current_fingerprint(engine_name, company)
    if current_fp is None:
        return False  # can't determine → don't trust cache

    import time as _time
    now = _time.time()
    memo_key = (engine_name, cnpj)
    with _aux_lock:
        hit = _isvalid_memo.get(memo_key)
        if hit is not None:
            fp, verdict, exp = hit
            if fp == current_fp and now < exp:
                return verdict

    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                row = conn.execute(
                    "SELECT source_version FROM engine_cache_meta "
                    "WHERE engine_name = ? AND cnpj = ?",
                    (engine_name, cnpj),
                ).fetchone()
                verdict = bool(row is not None
                              and row["source_version"] == current_fp)
            finally:
                conn.close()
    except (FileNotFoundError, Exception):
        return False
    with _aux_lock:
        _isvalid_memo[memo_key] = (current_fp, verdict, now + _ISVALID_TTL)
    return verdict


def get_cached(engine_name: str, company: str, date: str) -> dict | None:
    """Get a cached engine value.

    Returns {"value": float|None, "computed_at": str} or None if not cached.
    Does NOT check validity — caller should call is_valid() first.

    [v1.11 fix] If the cached value is None, return None (treat as cache
    miss). This forces the caller to retry the real engine function.
    Previously, cached Nones were returned as-is, which meant stale Nones
    from old buggy code (e.g. wrong sgs.db path) persisted forever — the
    user had to manually delete engine_cache.db to fix. Now, None is never
    trusted from the cache; the real function is always retried.
    """
    if not is_enabled():
        return None

    cnpj = resolve_cnpj(company)
    if not cnpj:
        return None

    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                row = conn.execute(
                    "SELECT value, computed_at FROM engine_cache "
                    "WHERE engine_name = ? AND cnpj = ? AND date = ?",
                    (engine_name, cnpj, str(date)),
                ).fetchone()
                if row is None:
                    return None
                # [v1.11] Don't trust cached None — treat as cache miss.
                # This forces a retry of the real engine function, so that
                # code fixes (e.g. sgs.db path correction) take effect
                # without requiring the user to delete the cache DB.
                if row["value"] is None:
                    return None
                return {"value": row["value"], "computed_at": row["computed_at"]}
            finally:
                conn.close()
    except (FileNotFoundError, Exception):
        return None


def set_cached(engine_name: str, company: str, date: str, value: float | None) -> None:
    """Write an engine value to the cache + update the meta fingerprint.

    [v1.11 fix] None values are NOT cached. Previously, None was stored to
    "prevent re-querying missing data", but this caused stale Nones to
    persist across code fixes — the user had to manually delete
    engine_cache.db. Now, None is never stored, so the next call always
    retries the real function. This is correct because None means "data
    unavailable RIGHT NOW" (transient), not "data will never be available"
    (permanent).
    """
    if not is_enabled():
        return

    # [v1.11] Don't cache None — see docstring.
    if value is None:
        return

    cnpj = resolve_cnpj(company)
    if not cnpj:
        return

    current_fp = get_current_fingerprint(engine_name, company)
    if current_fp is None:
        return

    now = datetime.now().isoformat()

    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO engine_cache "
                    "(engine_name, cnpj, date, value, computed_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (engine_name, cnpj, str(date), value, now),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO engine_cache_meta "
                    "(engine_name, cnpj, source_version, cached_at) "
                    "VALUES (?, ?, ?, ?)",
                    (engine_name, cnpj, current_fp, now),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass  # never break the engine call on cache write failure
    finally:
        _isvalid_memo_invalidate(engine_name, cnpj)


def set_cached_batch(rows) -> None:
    """[v2.2.1.16] ITEM 1 (dados) — write N engine rows in ONE transaction.

    A cold build used to write the engine cache one row at a time (every
    @engine_cached miss → one set_cached → its own connect + journal +
    commit + close under the global _lock) — O(10²) cache-DB ops per
    Financeiro/Valuation build. engine_cache_scope now COLLECTS the
    (engine_name, company, date, value) rows of the whole scope and
    flushes here at exit: one _lock, one connect, two executemany
    (the engine_cache rows + one engine_cache_meta row per
    (engine_name, cnpj)), one commit, one close.

    Same drop rules as set_cached: disabled cache → nothing; None
    values never stored; pairs whose cnpj or fingerprint resolves None
    are dropped; the per-pair _isvalid_memo invalidations ride the
    finally. Never raises (a cache write failure degrades to no cache).
    """
    if not is_enabled():
        return
    # Group once per (engine_name, company): resolve cnpj + fingerprint
    # ONE time per pair (the ITEM 2 source-keyed memo makes the second+
    # engine of the same source a TTL hit).
    pairs: dict[tuple[str, str], tuple[str, str]] = {}
    value_rows: list[tuple] = []
    now = datetime.now().isoformat()
    # [v2.2.1.18] F3 — the DEDUPED invalidation set (built in the
    # finally from pairs; declared here so the finally never sees an
    # unbound name even on an early raise inside the try).
    invalidated: set[tuple[str, str]] = set()
    for engine_name, company, date, value in rows:
        if value is None:          # set_cached's contract — None never stored
            continue
        pair = (engine_name, str(company))
        if pair not in pairs:
            cnpj = resolve_cnpj(company)
            if not cnpj:
                pairs[pair] = ("", "")      # sentinel — dropped
                continue
            fp = get_current_fingerprint(engine_name, company)
            pairs[pair] = (cnpj, fp or "")
        cnpj, fp = pairs[pair]
        if not cnpj or not fp:               # unresolvable — same as today
            continue
        value_rows.append((engine_name, cnpj, str(date), value, now))
    meta_rows = [(e, c, fp, now)
                 for (e, _c), (c, fp) in pairs.items() if c and fp]
    if not value_rows and not meta_rows:
        return
    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                if value_rows:
                    conn.executemany(
                        "INSERT OR REPLACE INTO engine_cache "
                        "(engine_name, cnpj, date, value, computed_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        value_rows)
                if meta_rows:
                    conn.executemany(
                        "INSERT OR REPLACE INTO engine_cache_meta "
                        "(engine_name, cnpj, source_version, cached_at) "
                        "VALUES (?, ?, ?, ?)",
                        meta_rows)
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass  # never break the engine call on cache write failure
    finally:
        # [v2.2.1.17] F5 (the .16 review): the pair's SECOND member
        # is the COMPANY ALIAS, not the resolved CNPJ — ("revenue_at",
        # "PETR4") used to invalidate the memo under the alias key
        # while is_valid() keys (engine_name, resolved_cnpj), so a
        # ticker-aliased batch NEVER busted its own negative memo and
        # the next read kept missing the just-written cache until the
        # memo TTL expired. The VALUE tuple carries the resolved CNPJ.
        for (engine_name, _company), (cnpj, _fp) in pairs.items():
            if cnpj:
                # [v2.2.1.18] F3 (openai LOW 3 on .17): DEDUPE by the
                # resolved (engine, cnpj) — two aliases of the same
                # CNPJ in one flush (PETR4 + PETR4F) used to pop the
                # memo twice; the invalidation is idempotent so it
                # wasn't a correctness bug, but the one-invalidation-
                # per-(engine, cnpj) contract is now explicit.
                invalidated.add((engine_name, cnpj))
        for engine_name, cnpj in invalidated:
            _isvalid_memo_invalidate(engine_name, cnpj)


def set_cached_periods_batch(rows) -> None:
    """[v2.2.1.16] ITEM 1 — the engine_periods twin of set_cached_batch.

    rows: iterable of (engine_name, company, args_suffix, periods). One
    _lock + one connect + executemany over the serialized periods + one
    meta row per (engine_name, cnpj) + one commit. A period payload that
    fails the strict JSON encoder drops that row (never raises).
    """
    if not is_enabled():
        return
    pairs: dict[tuple[str, str], tuple[str, str]] = {}
    value_rows: list[tuple] = []
    now = datetime.now().isoformat()
    # [v2.2.1.18] F3 — the DEDUPED invalidation set (values writer's
    # own twin; declared before the try for the finally's safety).
    invalidated: set[tuple[str, str]] = set()
    for engine_name, company, args_suffix, periods in rows:
        try:
            periods_json = json.dumps(periods, cls=_StrictJSONEncoder)
        except Exception:
            continue
        pair = (engine_name, str(company))
        if pair not in pairs:
            cnpj = resolve_cnpj(company)
            if not cnpj:
                pairs[pair] = ("", "")
                continue
            fp = get_current_fingerprint(engine_name, company)
            pairs[pair] = (cnpj, fp or "")
        cnpj, fp = pairs[pair]
        if not cnpj or not fp:
            continue
        value_rows.append(
            (engine_name, cnpj, str(args_suffix or ""), periods_json, now))
    meta_rows = [(e, c, fp, now)
                 for (e, _c), (c, fp) in pairs.items() if c and fp]
    if not value_rows and not meta_rows:
        return
    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                if value_rows:
                    conn.executemany(
                        "INSERT OR REPLACE INTO engine_periods "
                        "(engine_name, cnpj, args_suffix, periods_json, "
                        "computed_at) VALUES (?, ?, ?, ?, ?)",
                        value_rows)
                if meta_rows:
                    conn.executemany(
                        "INSERT OR REPLACE INTO engine_cache_meta "
                        "(engine_name, cnpj, source_version, cached_at) "
                        "VALUES (?, ?, ?, ?)",
                        meta_rows)
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass
    finally:
        # [v2.2.1.17] F5 (the .16 review): the pair's SECOND member
        # is the COMPANY ALIAS, not the resolved CNPJ — ("revenue_at",
        # "PETR4") used to invalidate the memo under the alias key
        # while is_valid() keys (engine_name, resolved_cnpj), so a
        # ticker-aliased batch NEVER busted its own negative memo and
        # the next read kept missing the just-written cache until the
        # memo TTL expired. The VALUE tuple carries the resolved CNPJ.
        for (engine_name, _company), (cnpj, _fp) in pairs.items():
            if cnpj:
                # [v2.2.1.18] F3 (openai LOW 3 on .17): the resolved
                # (engine, cnpj) DEDUPE — same shape the values writer
                # owns just above (one invalidation per unique pair).
                invalidated.add((engine_name, cnpj))
        for engine_name, cnpj in invalidated:
            _isvalid_memo_invalidate(engine_name, cnpj)


# ── Cache read/write — *_periods() (JSON-serialized lists) ───────────────────

def get_cached_periods(engine_name: str, company: str, args_suffix: str = "") -> list | dict | None:
    """Get cached *_periods() result (JSON-deserialized).

    Args:
        engine_name: Engine name (e.g., "price")
        company: Company ticker/CNPJ
        args_suffix: For multi-arg periods functions (e.g., price_series(ticker, date_from, date_to)),
                     this is the serialized suffix of extra args (e.g., "2021-01-01_2026-01-01").
                     For 1-arg periods functions, this is "" (empty string).
    """
    if not is_enabled():
        return None
    cnpj = resolve_cnpj(company)
    if not cnpj:
        return None
    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                row = conn.execute(
                    "SELECT periods_json FROM engine_periods "
                    "WHERE engine_name = ? AND cnpj = ? AND args_suffix = ?",
                    (engine_name, cnpj, args_suffix),
                ).fetchone()
                if row is None:
                    return None
                return json.loads(row["periods_json"])
            finally:
                conn.close()
    except (FileNotFoundError, Exception):
        return None


def set_cached_periods(engine_name: str, company: str, periods: list | dict,
                       args_suffix: str = "") -> None:
    """Write *_periods() result to cache (JSON-serialized with strict encoder)."""
    if not is_enabled():
        return
    cnpj = resolve_cnpj(company)
    if not cnpj:
        return
    current_fp = get_current_fingerprint(engine_name, company)
    if current_fp is None:
        return
    now = datetime.now().isoformat()
    try:
        periods_json = json.dumps(periods, cls=_StrictJSONEncoder)
        with _lock:
            conn = connect(read_only=False)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO engine_periods "
                    "(engine_name, cnpj, args_suffix, periods_json, computed_at) VALUES (?, ?, ?, ?, ?)",
                    (engine_name, cnpj, args_suffix, periods_json, now),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO engine_cache_meta "
                    "(engine_name, cnpj, source_version, cached_at) VALUES (?, ?, ?, ?)",
                    (engine_name, cnpj, current_fp, now),
                )
                conn.commit()
            finally:
                conn.close()
    except Exception:
        pass  # never break on cache write failure
    finally:
        _isvalid_memo_invalidate(engine_name, cnpj)


# ── WebUI payload cache (v1.26.1) ────────────────────────────────────────────
# Whole-payload caching for the WebUI's expensive section builders (the
# Financeiro overview/statements builds). Keyed by (namespace, key) and
# validated against a COMPOSITE company fingerprint — the DFP+ITR filing
# fingerprint × the COTAHIST quote fingerprint — so a cached payload
# rebuilds automatically when either new demonstrações or new cotações
# sync. The fingerprint string embeds MAX(data_fim_exerc) (the trimester
# reference the user asked the cache to carry) — "store in db with
# reference to trimester" is literally the fingerprint column.

# [v1.28.6 fix 1] PAYLOAD CODE GENERATION. webui_fingerprint() is
# DATA-only (DFP+ITR × COTAHIST) — it does not change when the CODE that
# builds the payload changes. So a payload cached by OLD code (e.g. the
# pre-B3SA3-fix overview full of "—") kept being served after the code
# fix, because the data fingerprint was still a match. The generation
# tag below rides every payload fingerprint: bump it whenever a release
# changes how payloads are COMPUTED, and every old row misses (one
# rebuild per company, then the data-only freshness resumes).
# [v1.28.7] gen3 — the engine fixes (DFC '6.%' scope, DRE desc_flows
# dedup + stems, financial_result/tax exclusions, shares B3 fallback)
# change what the Financeiro sections compute.
# [v2.0.2] gen4 — the color-scheme round: EVERY range label gained the
# verdict suffix ("0,20 < X ≤ 0,30 — Bom" — the user's "say like heatmap,
# if its fair, cheap, low" ask) + the margins ladder joined the chips
# (financials margin_chips, the fundamentals' margins items, the
# comparison grid's Marg. rows, the screener's my/med cells) — every
# cached chip row is stale by shape, so the generation moves once and
# every payload rebuilds with the verdict-bearing labels.
# [v2.2.0.2] gen7 (openai F2) — the SIGN-CARRYING REGISTRY (v2.2.0.1:
# negative earnings over a positive PL is a real ROE/ROA/margin)
# changes what the cached payloads COMPUTE without touching a single
# data fingerprint: a cached comparison / screener / valuation /
# all-metrics / red-flags / fundamentals row built before the change
# still serves the old "None" reads. Every payload rebuilds once.
# (The engine math itself did not change — _ENGINE_GEN stays.)
_PAYLOAD_GEN = "gen7"

# [v1.28.7] ENGINE CODE GENERATION. Same rationale as _PAYLOAD_GEN, but
# for the per-engine DB cache (engine_cache / engine_periods validated
# via engine_cache_meta): the fingerprint was DATA-only, so engine code
# changes that alter computed values (e.g. the DFC scope fix flipping
# EBITDA-family values) left stale cached values served. The tag is
# prepended in get_current_fingerprint_uncached() — the single source
# that flows into BOTH the compare (is_valid) and the write
# (set_cached / set_cached_periods), so old untagged rows invalidate
# exactly once and are rewritten tagged. Bump on every release that
# changes engine math.
# [v2.2.1.16] g3 → g4 — the MOEDA guard (ITEM 5): the DFP/ITR engine
# fetch loops now DROP non-REAL rows (a foreign-currency amount never
# enters the math as BRL — the engine reads None). For BRL filers the
# values are bit-identical; for a foreign-currency filer every old row
# must miss exactly once and recompute under the guard.
_ENGINE_GEN = "g4"


def webui_fingerprint(ticker: str) -> str | None:
    """Composite fingerprint for WebUI payload caches (60s in-memory TTL).

    DFP+ITR (the statements side — TTM/annual/quarterly/red-flags all
    derive from it) joined with COTAHIST (the quotes side — WACC/DuPont/
    Altman + year-end prices). Either side syncing new data invalidates.
    [v1.28.6 fix 1] The payload CODE GENERATION tag prefixes the composite
    — code upgrades that change payload semantics invalidate too.
    Returns None when NEITHER side resolves (unknown ticker everywhere →
    caller skips the cache entirely, builds fresh every time).
    """
    tk = (ticker or "").strip().upper()
    if not tk:
        return None
    key = f"webui_composite|{_PAYLOAD_GEN}|{tk}"
    import time as _time
    now = _time.time()
    with _aux_lock:
        hit = _fp_cache.get(key)
        if hit and now - hit[1] < _FP_TTL:
            return hit[0]
    parts: list[str] = [_PAYLOAD_GEN]
    try:
        cnpj = resolve_cnpj(tk)
    except Exception:
        cnpj = None
    if cnpj:
        try:
            fp = _get_dfp_fingerprint(cnpj)
            if fp:
                parts.append("dfp:" + fp)
        except Exception:
            pass
        # [v2.1.6] openai 4 — THE FINGERPRINT'S MISSING SOURCES. The
        # LPA/VPA series ride FRE share counts and DY rides the B3/DDM
        # dividend events, but neither source fed the composite: an
        # isolated FRE or dividends sync left the cached payloads
        # reading stale numbers. Both sides invalidate now (MAX
        # period each — the same convention the DFP side uses).
        try:
            fp = _get_fre_fingerprint(cnpj)
            if fp:
                parts.append("fre:" + fp)
        except Exception:
            pass
    try:
        fp = _get_dividends_fingerprint(tk)
        if fp:
            parts.append("div:" + fp)
    except Exception:
        pass
    try:
        fp = _get_cotahist_fingerprint(tk)
        if fp:
            parts.append("cot:" + fp)
    except Exception:
        pass
    composite = "|".join(parts) if len(parts) > 1 else None
    with _aux_lock:
        _fp_cache[key] = (composite, now)
    return composite


def webui_fingerprint_statements(ticker: str) -> str | None:
    """[WebUI v2.2.1.7] The STATEMENTS-ONLY composite (PERF-B's fix 1).

    The full composite embeds ``cot:MAX(refdate)`` (and the dividends
    MAX), so EVERY daily COTAHIST sync invalidated every payload —
    including the ones that are 100% statement-derived (the Financeiro
    main view's TTM tables + margins chips + ROIC read derive from
    DFP/ITR/FRE alone). This variant joins ONLY the statements side
    (dfp + fre): a quotes sync no longer rebuilds those payloads, and
    a DFP/ITR/FRE sync still does (a new filing → new fingerprint →
    honest rebuild). Views that read prices (risco/full — WACC,
    multiples) keep the FULL composite.

    Same 60s in-memory TTL, same None-when-no-sources contract.
    """
    tk = (ticker or "").strip().upper()
    if not tk:
        return None
    key = f"webui_statements|{_PAYLOAD_GEN}|{tk}"
    import time as _time
    now = _time.time()
    with _aux_lock:
        hit = _fp_cache.get(key)
        if hit and now - hit[1] < _FP_TTL:
            return hit[0]
    parts: list[str] = [_PAYLOAD_GEN]
    try:
        cnpj = resolve_cnpj(tk)
    except Exception:
        cnpj = None
    if cnpj:
        try:
            fp = _get_dfp_fingerprint(cnpj)
            if fp:
                parts.append("dfp:" + fp)
        except Exception:
            pass
        try:
            fp = _get_fre_fingerprint(cnpj)
            if fp:
                parts.append("fre:" + fp)
        except Exception:
            pass
    composite = "|".join(parts) if len(parts) > 1 else None
    with _aux_lock:
        _fp_cache[key] = (composite, now)
    return composite


def get_webui_payload(namespace: str, key: str,
                      fingerprint: str | None) -> dict | None:
    """Read a cached WebUI payload. None on miss / mismatch / any error.

    The fingerprint match is the whole contract: a row cached under a
    different fingerprint (new filings or quotes synced since) is a
    miss, not a stale hit. On a hit the payload gains ``_cached_at``
    (the ISO computed_at from the row) so callers can surface a
    provenance note; strip it before re-storing.
    """
    if not is_enabled() or not fingerprint:
        return None
    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                row = conn.execute(
                    "SELECT fingerprint, payload_json, computed_at "
                    "FROM webui_payloads WHERE namespace = ? AND key = ?",
                    (namespace, key),
                ).fetchone()
            finally:
                conn.close()
        if row is None or row["fingerprint"] != fingerprint:
            return None
        payload = json.loads(row["payload_json"])
        if not isinstance(payload, dict):
            return None
        payload["_cached_at"] = row["computed_at"]
        return payload
    except Exception:
        return None


def get_webui_payload_stale(namespace: str, key: str) -> dict | None:
    """[WebUI v2.2.1.8] The STALE-WHILE-REVALIDATE read.

    Returns the stored row for (namespace, key) WHATEVER its
    fingerprint — the caller just MISSED on the current fingerprint
    (new filings/quotes synced since the row was computed) and wants
    the previous answer NOW, rebuilding in the background. Shape:
    ``{"payload": <dict with _cached_at>, "fingerprint": str,
    "computed_at": str}`` or None (no row / any error — the caller
    builds synchronously, the pre-v2.2.1.8 behavior).
    """
    if not is_enabled():
        return None
    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                row = conn.execute(
                    "SELECT fingerprint, payload_json, computed_at "
                    "FROM webui_payloads WHERE namespace = ? AND key = ?",
                    (namespace, key),
                ).fetchone()
            finally:
                conn.close()
        if row is None:
            return None
        payload = json.loads(row["payload_json"])
        if not isinstance(payload, dict):
            return None
        payload["_cached_at"] = row["computed_at"]
        return {"payload": payload,
                "fingerprint": row["fingerprint"],
                "computed_at": row["computed_at"]}
    except Exception:
        return None


def set_webui_payload(namespace: str, key: str, fingerprint: str | None,
                      payload: dict) -> str | None:
    """Store a WebUI payload. Returns the stored computed_at (ISO) or None.

    Never raises — a cache write failure degrades to "no cache", the
    caller's payload is already built either way. Payloads are capped at
    ~4 MB of JSON (defensive: a pathological payload must not bloat
    engine_cache.db).
    """
    if not is_enabled() or not fingerprint or not isinstance(payload, dict):
        return None
    try:
        payload_json = json.dumps(payload, cls=_StrictJSONEncoder)
    except Exception:
        return None
    if len(payload_json) > 4_000_000:
        return None
    now = datetime.now().isoformat()
    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO webui_payloads "
                    "(namespace, key, fingerprint, payload_json, computed_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (namespace, key, fingerprint, payload_json, now),
                )
                conn.commit()
            finally:
                conn.close()
        return now
    except Exception:
        return None


def clear_webui_payloads(namespace: str | None = None) -> int:
    """Clear WebUI payload cache rows (all, or one namespace)."""
    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                if namespace:
                    cur = conn.execute(
                        "DELETE FROM webui_payloads WHERE namespace = ?",
                        (namespace,))
                else:
                    cur = conn.execute("DELETE FROM webui_payloads")
                conn.commit()
                return cur.rowcount
            finally:
                conn.close()
    except Exception:
        return 0


# ── Maintenance ──────────────────────────────────────────────────────────────

def clear_cache(engine_name: str | None = None, cnpj: str | None = None) -> int:
    """Clear cache entries. Returns count of deleted rows."""
    try:
        with _lock:
            conn = connect(read_only=False)
            try:
                clauses = []
                params = []
                if engine_name:
                    clauses.append("engine_name = ?")
                    params.append(engine_name)
                if cnpj:
                    clauses.append("cnpj = ?")
                    params.append(cnpj)
                where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

                cur = conn.execute(f"DELETE FROM engine_cache {where}", params)
                conn.execute(f"DELETE FROM engine_periods {where}", params)
                conn.execute(f"DELETE FROM engine_cache_meta {where}", params)
                conn.commit()
                return cur.rowcount
            finally:
                conn.close()
    except Exception:
        return 0


def cache_stats() -> dict:
    """Return cache statistics for monitoring."""
    try:
        with _lock:
            conn = connect(read_only=True)
            try:
                total = conn.execute("SELECT COUNT(*) as n FROM engine_cache").fetchone()["n"]
                periods_total = conn.execute("SELECT COUNT(*) as n FROM engine_periods").fetchone()["n"]
                engines = conn.execute("SELECT COUNT(DISTINCT engine_name) as n FROM engine_cache").fetchone()["n"]
                companies = conn.execute("SELECT COUNT(DISTINCT cnpj) as n FROM engine_cache").fetchone()["n"]
                return {
                    "total_at_entries": total,
                    "total_periods_entries": periods_total,
                    "engines_cached": engines,
                    "companies_cached": companies,
                    "db_path": str(db_path()),
                }
            finally:
                conn.close()
    except Exception:
        return {"total_at_entries": 0, "total_periods_entries": 0,
                "engines_cached": 0, "companies_cached": 0,
                "db_path": str(db_path())}
