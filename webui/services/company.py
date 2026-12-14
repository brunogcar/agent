"""webui/services/company.py — company data service.

[WebUI v1] The ONLY layer that imports skills/cvm/_shared_report +
calculations engines. Routes call this, not the engines directly.

Reuses build_company_header() directly (it already fetches FCA/CAD/
COTAHIST/B3-instruments + computes market cap + total shares).

For the valuation tab, the ratios ride the SAME valuation ratios mode the
Valuation tab's service reads ([v2.2.1.16] — skills.cvm.valuation.modes.
ratios.ratios, the canonical-snapshot basis; the old direct
compute_all_ratios bypass answered a different basis) — bypasses the
MCP skill() dispatcher — 10-100x faster, type-safe, no JSON
serialization overhead.

[WebUI v1.5] HARDENING:
  - search(): LIKE wildcards in user input are escaped (a literal "%" or
    "_" used to match every row); results are relevance-ranked (exact
    ticker first, then ticker prefix, then name substring); the sqlite
    connection now closes on the error path too (try/finally — a locked
    DB used to leak the handle on Windows).
  - ratios(): raw str(e) no longer reaches the UI (English internals in
    a pt-BR UI); the exception is logged server-side and the UI gets a
    short PT-BR message.
"""
from __future__ import annotations

import sys
import threading
import time
import traceback
from datetime import date
from typing import Any

from skills.cvm._shared_report.company_header import build_company_header


# ── [WebUI v2.0.2] The header's 60s in-process memo ──────────────────────
# A company page load asks for the header TWICE — the identity card's
# fragment (/api/webui/company/{t}/header, hx-trigger="load") AND the
# Visão Geral tab's fragment (company_tab_fragment renders the
# registration tables from it). Both requests fire within milliseconds
# and both raced the payload builders (FCA/CAD/COTAHIST/B3 queries ×2
# per page load). The home.py memo pattern + one in-flight Event per
# ticker: the first caller builds, the concurrent second WAITS for it
# (bounded by one header build) instead of duplicating the queries.
# [v2.2.0.10] THE ROOT-ISOLATION SWEEP (the v2.2.0.9 contract — see
# _data_root_key below): build_company_header walks the resolved
# root's FCA/CAD/COTAHIST/B3-instruments DBs, so BOTH structures are
# (resolved data root, ticker)-keyed — a data-root switch mid-process
# is a MISS (never the previous root's cached header) and an in-flight
# build from one root can never satisfy another root's waiter (the
# inflight Event identity is (root, ticker) too).
_HEADER_MEMO: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_HEADER_INFLIGHT: dict[tuple[str, str], threading.Event] = {}
_HEADER_MEMO_LOCK = threading.Lock()
_HEADER_MEMO_TTL = 60.0


def _data_root_key() -> str:
    """[v2.2.0.10] The resolved data root as a memo-signature component
    — the same helper shape every root-scoped webui service carries
    (tickers.py/proventos.py/home.py, the v2.2.0.9 canonical pattern):
    the header's payload derives from the root's own synced DBs, so a
    WEBUI_DATA_ROOT switch must never be answered by the previous
    root's cached build. Resolution failure degrades to "".
    """
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


def _memoized_header(tk: str) -> dict[str, Any]:
    """build_company_header() behind the 60s per-(root, ticker) memo."""
    now = time.monotonic()
    key = (_data_root_key(), tk)   # [v2.2.0.10] root-scoped identity
    with _HEADER_MEMO_LOCK:
        hit = _HEADER_MEMO.get(key)
        if hit and now - hit[0] < _HEADER_MEMO_TTL:
            return hit[1]
        ev = _HEADER_INFLIGHT.get(key)
        owner = ev is None
        if owner:
            ev = threading.Event()
            _HEADER_INFLIGHT[key] = ev
    if not owner:
        ev.wait(timeout=30.0)
        with _HEADER_MEMO_LOCK:
            hit = _HEADER_MEMO.get(key)
        if hit:
            return hit[1]
        return build_company_header(tk)  # the owner failed — build anyway
    try:
        built = build_company_header(tk)
        with _HEADER_MEMO_LOCK:
            _HEADER_MEMO[key] = (time.monotonic(), built)
        return built
    finally:
        with _HEADER_MEMO_LOCK:
            _HEADER_INFLIGHT.pop(key, None)
        ev.set()


class CompanyService:
    """Company data service — wraps skill engines for the WebUI."""

    def header(self, ticker: str) -> dict[str, Any]:
        """Company header data (identity + registration + market cap + shares).

        Reuses build_company_header() — already fetches FCA/CAD/COTAHIST/
        B3-instruments + computes market_cap + total_shares.
        [WebUI v2.0.2] Behind the 60s per-ticker memo (_memoized_header):
        the identity card + the Visão Geral fragment share one build per
        page load instead of racing two (the "slower than what it was"
        report was this double computation + the syncs' cold caches).
        """
        tk = (ticker or "").strip().upper() or ticker
        return _memoized_header(tk)

    def search(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        """Ticker search via the bridge DB. Returns [{ticker, name}, ...].

        [WebUI v1.5] Wildcard-escaped + relevance-ranked (exact > prefix >
        name match). Connection closes even when the query raises.
        """
        q = (query or "").strip().upper()
        if not q:
            return []
        try:
            import contextlib
            import sqlite3
            from data_sources.cvm._db import bridge_db_path
            db = bridge_db_path()
            if not db.exists():
                return []
            # Escape LIKE wildcards so a literal "%"/"_" in the query can't
            # match every row (ESCAPE '\' declares the escape character).
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            with contextlib.closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                # The bridge table is "ticker_map" with columns:
                # ticker, cd_cvm, trading_name, cnpj.
                rows = conn.execute(
                    """SELECT ticker, trading_name as name FROM ticker_map
                       WHERE UPPER(ticker) LIKE ? ESCAPE '\\'
                          OR UPPER(trading_name) LIKE ? ESCAPE '\\'
                       ORDER BY CASE
                           WHEN UPPER(ticker) = ? THEN 0
                           WHEN UPPER(ticker) LIKE ? ESCAPE '\\' THEN 1
                           ELSE 2
                       END, ticker LIMIT ?""",
                    (f"{esc}%", f"%{esc}%", esc, f"{esc}%", limit),
                ).fetchall()
            return [{"ticker": r["ticker"], "name": r["name"] or ""} for r in rows]
        except Exception:
            return []

    def ratios(self, ticker: str) -> dict[str, Any]:
        """Valuation ratios via the SAME ratios mode the Valuation tab rides.

        [v2.2.1.16] CompanyService.ratios × ValuationService._ratios
        UNIFICATION (the roadmap's item 3): this method used to call RAW
        compute_all_ratios — a DIFFERENT basis from the Valuation tab (no
        snapshot price/date, no market-cap/EV lane, the per-share
        overwrite quirks the ratios mode exists to fix). It now routes
        through skills.cvm.valuation.modes.ratios.ratios — the SAME mode
        (and thus the SAME canonical snapshot + the SAME unified DPA
        basis) ValuationService._ratios reads; the engine cache scope
        wraps it exactly like the valuation service does. Still no live
        caller (the raw JSON route was never wired) — now it answers the
        same numbers the Valuation tab would.
        """
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.valuation.modes.ratios import ratios as _ratios_mode
            tk = (ticker or "").strip().upper()
            with engine_cache_scope():
                out = _ratios_mode(tk)
            if isinstance(out, dict) and out.get("status") == "ok":
                r = out.get("ratios")
                if isinstance(r, dict) and "status" not in r:
                    return r
                # the mode's inner error/partial path (price/fundamentals
                # missing) — surface its note the PT-BR way, same shape
                # ValuationService._ratios answers.
                note = ((r.get("note") or r.get("error"))
                        if isinstance(r, dict) else None)
                # [v2.2.1.16] the mode's price-less error ships English
                # ("Price unavailable for <tk> (…)" — the skills-layer
                # contracts pin the prefix); the WEBUI house rule is
                # PT-BR user-facing strings — ValuationService._pt_price_error
                # owns the ONE translation both surfaces ride.
                try:
                    from webui.services.valuation import ValuationService
                    note = ValuationService._pt_price_error(note)
                except Exception:
                    pass
                return {"_error": note or "sem dados de valuation"}
            err = (out.get("error") if isinstance(out, dict) else None)
            return {"_error": err or "sem dados de valuation"}
        except Exception as e:
            # Log the real error server-side; UI gets a short PT-BR message
            # (raw exception text leaked English internals into the UI).
            print(f"[webui] ratios({ticker}) failed: {e}\n{traceback.format_exc()}",
                  file=sys.stderr)
            return {"_error": "falha ao calcular os indicadores"}

    def price_series(self, ticker: str, years: int = 5) -> list[dict]:
        """Historical daily price series for the price chart.

        Accepts fractional years (0.083 = 1 month, 0.5 = 6 months, 10 = 10 years).
        """
        try:
            from skills.cvm.calculations.engines.price import price_series as _price_series
            from datetime import date, timedelta
            if not years or years <= 0 or years > 50:
                return []
            date_to = date.today().isoformat()
            # Convert years to days (365.25 to account for leap years)
            days = int(years * 365.25)
            date_from = (date.today() - timedelta(days=days)).isoformat()
            return _price_series(ticker, date_from, date_to)
        except Exception:
            return []
