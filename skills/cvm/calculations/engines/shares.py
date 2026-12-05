"""engines/shares.py — FRE shares outstanding engine (+ B3 company_info fallback).

Gets shares outstanding at any historical date from FRE distribuicao_capital
+ capital_social tables.

Standalone module: importable by historical skill + future backtest skill.

[v2.2] investsite fallback removed — investsite started forcing login
(token rotation), making it unreliable. If FRE has no data, shares_at
returned None (cascading to None for P/L, P/VPA, market_cap, etc.).

[v1.28.7] B3 company_info fallback. FRE-only left every company the FRE
sync lacks with NO share count at all — B3's own B3SA3, and any bank/
insurer whose FRE sync is missing — which cascaded to None for P/L,
P/VPA, EV/EBITDA, market_cap AND the whole LPA/VPA history. The B3
dividends DB's company_info table (populated by the same API fetch the
bridge uses) carries total_number_shares as TEXT ("5.350.000.000" or
plain digits). When FRE misses:
  - shares_at()     → the parsed CURRENT count (a point-in-time answer).
  - shares_periods() → ONE synthesized step point dated at
    quoted_per_share_since (or 2000-01-01 when unparsable) — a LAST-RESORT
    approximation that applies the current count backwards, unblocking
    LPA/VPA/EV/EBITDA/P/L history when FRE lacks the company. Share
    counts drift slowly, so the approximation is usually close; FRE-present
    behavior is unchanged.

Usage:
    from skills.cvm.calculations.engines.shares import shares_at
    s = shares_at("PETR4", "2024-06-30")  # → 13000000000
"""

from __future__ import annotations
import re

from skills._base import engine_cached  # [v1.8 F7]

# quoted_per_share_since must parse as a plain YYYY-MM-DD date before it
# may become the synthesized step-point date.
_YYYY_MM_DD = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _try_fre(cnpj: str, date: str) -> int | None:
    """Try FRE distribuicao_capital + capital_social for shares at date."""
    from data_sources.cvm._db import connect_fre

    try:
        conn = connect_fre(read_only=True)
    except FileNotFoundError:
        return None

    try:
        # Try distribuicao_capital — check qtd_total, then ON+PN sum
        row = conn.execute(
            "SELECT qtd_total_circulacao, qtd_on_circulacao, qtd_pn_circulacao "
            "FROM distribuicao_capital "
            "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
            "AND data_referencia <= ? "
            "ORDER BY data_referencia DESC LIMIT 1",
            (cnpj, date),
        ).fetchone()

        if row:
            total = row["qtd_total_circulacao"] if row["qtd_total_circulacao"] else None
            if not total:
                on = row["qtd_on_circulacao"] if row["qtd_on_circulacao"] else 0
                pn = row["qtd_pn_circulacao"] if row["qtd_pn_circulacao"] else 0
                if on or pn:
                    total = on + pn
            if total:
                return int(total)

        # Try capital_social — check qtd_acoes_total, then ON+PN sum
        row = conn.execute(
            "SELECT qtd_acoes_total, qtd_acoes_on, qtd_acoes_pn "
            "FROM capital_social "
            "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
            "AND data_referencia <= ? "
            "ORDER BY data_referencia DESC LIMIT 1",
            (cnpj, date),
        ).fetchone()

        if row:
            total = row["qtd_acoes_total"] if row["qtd_acoes_total"] else None
            if not total:
                on = row["qtd_acoes_on"] if row["qtd_acoes_on"] else 0
                pn = row["qtd_acoes_pn"] if row["qtd_acoes_pn"] else 0
                if on or pn:
                    total = on + pn
            if total:
                return int(total)

        return None
    except Exception:
        return None
    finally:
        conn.close()


# ── [v1.28.7] B3 dividends company_info fallback ─────────────────────────────

def _parse_share_count(raw) -> int:
    """'5.350.000.000' / '5350000000' / 5350000000 → 5350000000; junk → 0.

    company_info stores the share counts as TEXT in the B3 API's
    thousands-dotted form; plain digits (and ints, defensively) also occur.
    """
    if raw is None:
        return 0
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    return int(digits) if digits else 0


def _b3_company_info_row(ticker_or_company: str, cnpj: str):
    """Fetch the company_info row for a company from the B3 dividends DB.

    Lookup order: by ticker (the uppercased arg) directly; if no row and a
    CNPJ is known, reverse-resolve the ticker via the CVM bridge's
    ticker_map (SELECT ticker WHERE cnpj = ?) and retry. Returns the
    sqlite3.Row (or None) — never raises (missing DB → None).
    """
    import sqlite3

    from data_sources.b3.dividends.catalog import connect as _connect_b3div

    try:
        conn = _connect_b3div(read_only=True)
    except FileNotFoundError:
        return None

    try:
        ticker = (ticker_or_company or "").strip().upper()
        row = None
        if ticker:
            row = conn.execute(
                "SELECT total_number_shares, number_common_shares, "
                "number_preferred_shares, quoted_per_share_since "
                "FROM company_info WHERE ticker = ?",
                (ticker,),
            ).fetchone()
        if row is None and cnpj:
            # Reverse-resolve ticker ← CNPJ via the bridge DB.
            from data_sources.cvm._db import bridge_db_path
            bridge = bridge_db_path()
            if bridge.exists():
                digits = "".join(ch for ch in str(cnpj) if ch.isdigit())
                bconn = sqlite3.connect(f"file:{bridge}?mode=ro", uri=True)
                bconn.row_factory = sqlite3.Row
                try:
                    trow = None
                    for cand in (cnpj, digits):
                        if not cand:
                            continue
                        trow = bconn.execute(
                            "SELECT ticker FROM ticker_map WHERE cnpj = ?",
                            (cand,),
                        ).fetchone()
                        if trow and trow["ticker"]:
                            break
                        trow = None
                finally:
                    bconn.close()
                if trow and trow["ticker"]:
                    row = conn.execute(
                        "SELECT total_number_shares, number_common_shares, "
                        "number_preferred_shares, quoted_per_share_since "
                        "FROM company_info WHERE ticker = ?",
                        (trow["ticker"],),
                    ).fetchone()
        return row
    except Exception:
        return None
    finally:
        conn.close()


def _b3_company_info_shares(row) -> int | None:
    """Extract the share count from a company_info row (total, else ON+PN)."""
    if row is None:
        return None
    total = _parse_share_count(row["total_number_shares"])
    if total <= 0:
        total = (_parse_share_count(row["number_common_shares"])
                 + _parse_share_count(row["number_preferred_shares"]))
    return total if total > 0 else None


def _try_b3_company_info(ticker_or_company: str, cnpj: str) -> int | None:
    """[v1.28.7] Last-resort share count from the B3 dividends company_info.

    The FRE tables stay the primary source; when FRE lacks the company
    (B3SA3 — banks/insurers whose FRE sync is missing), the B3 dividends
    DB carries the current total (TEXT, thousands-dotted). Returns the
    parsed count as int > 0, or None (missing DB / no row / unparsable).
    """
    return _b3_company_info_shares(_b3_company_info_row(ticker_or_company, cnpj))


def _unit_refused(company: str) -> bool:
    """[v2.1.6] minimax 1 + openai 6 — TRUE units refuse the issuer-wide
    share count. FRE reports the ISSUER's total (ON+PN) while a unit is
    a BASKET of shares (KLBN11 = 1 KLBN4 + 1 KLBN3-ish): price ×
    issuer-wide shares overstates a unit's market cap ~3–5× and
    per-share LPA/VPA misprice every unit-dependent multiple. The
    BDI-based classifier (bdi 2 + spec UNT = a true unit; FIIs/ETFs
    ending in 11 are NOT units and keep their legitimate counts)
    decides; no cotahist rows → the conservative suffix fallback. One
    guard HERE covers the whole per-share/market-cap family (LPA,
    VPA, EV-EBITDA, EV-EBIT, EV/Sales, WACC's E, Altman's X4, Graham)
    coherently — honest None instead of a plausible-but-overstated
    number, on every path (manual ratios AND registry metrics).
    """
    tk = str(company or "").strip().upper()
    if not tk or len(tk) > 12 or not tk[-1:].isdigit():
        return False
    try:
        from data_sources.b3.cotahist.query_engine import (
            instrument_class)
        ic = instrument_class(tk)
        if ic.get("bdi") is not None:
            return bool(ic.get("is_unit"))
        return tk.endswith("11")     # no cotahist rows — conservative
    except Exception:
        return False


@engine_cached
def shares_at(company: str, date: str) -> int | None:
    """Get shares outstanding closest to date.

    Resolution order:
    1. FRE distribuicao_capital (qtd_total or ON+PN) at or before date
    2. FRE capital_social (qtd_acoes_total or ON+PN) at or before date
    3. [v1.28.7] B3 dividends company_info — the CURRENT count (parsed
       from total_number_shares TEXT, else ON+PN sum; ticker looked up
       directly or reverse-resolved from the CNPJ via the bridge)

    [v2.2] investsite fallback removed. If FRE has no data, the B3
    company_info count is returned; if that's missing too, None (which
    cascades to None for P/L, P/VPA, market_cap, etc.).

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        Total shares outstanding as int, or None if not available.
    """
    # [v2.1.6] _unit_refused — see the helper above (the one guard the
    # whole per-share/market-cap family rides: a TRUE unit's honest
    # share count doesn't exist until a units-outstanding resolver
    # does — None beats a 3–5× overstated market cap).
    if _unit_refused(company):
        return None
    from data_sources.cvm._bridge import _resolve_via_bridge, _auto_sync_bridge

    # Resolve ticker → CNPJ
    cnpj, _ = _resolve_via_bridge(company)
    if not cnpj:
        _auto_sync_bridge(company)
        cnpj, _ = _resolve_via_bridge(company)
    if not cnpj:
        return None

    # Try FRE first (distribuicao_capital, then capital_social)
    shares = _try_fre(cnpj, date)
    if shares:
        return shares

    # [v1.28.7] B3 dividends company_info fallback — FRE had nothing for
    # this company; return the current count from the B3 listing data.
    shares = _try_b3_company_info(company, cnpj)
    if shares:
        return shares

    return None


@engine_cached
def shares_periods(company: str) -> list[dict]:
    """Get all shares outstanding periods for a company.

    Returns: [{"date": "2024-12-31", "shares": 13000000000}, ...]
    Sorted oldest-first.

    [v1.28.7] When FRE yields NO points, ONE step point is synthesized
    from the B3 dividends company_info: date = quoted_per_share_since (if
    it parses as YYYY-MM-DD, else "2000-01-01"), shares = the parsed
    current count. LAST-RESORT approximation — the current count applied
    backwards — that unblocks LPA/VPA/EV/EBITDA/P/L history when FRE
    lacks the company (B3SA3). FRE-present behavior is unchanged.
    """
    # [v2.1.6] _unit_refused — see shares_at's note: the history path
    # refuses true units the same way (a unit's LPA/VPA history on
    # issuer-wide counts is 3–5× off per unit).
    if _unit_refused(company):
        return []
    from data_sources.cvm._db import connect_fre
    from data_sources.cvm._bridge import _resolve_via_bridge

    cnpj, _ = _resolve_via_bridge(company)

    periods = []

    if cnpj:
        try:
            conn = connect_fre(read_only=True)
        except FileNotFoundError:
            conn = None

        if conn:
            try:
                # Try distribuicao_capital
                rows = conn.execute(
                    "SELECT data_referencia, qtd_total_circulacao, qtd_on_circulacao, qtd_pn_circulacao "
                    "FROM distribuicao_capital "
                    "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
                    "ORDER BY data_referencia ASC",
                    (cnpj,),
                ).fetchall()

                for r in rows:
                    total = r["qtd_total_circulacao"] if r["qtd_total_circulacao"] else None
                    if not total:
                        on = r["qtd_on_circulacao"] if r["qtd_on_circulacao"] else 0
                        pn = r["qtd_pn_circulacao"] if r["qtd_pn_circulacao"] else 0
                        if on or pn:
                            total = on + pn
                    if total:
                        periods.append({"date": r["data_referencia"], "shares": int(total)})

                # If no distribuicao_capital, try capital_social
                if not periods:
                    rows = conn.execute(
                        "SELECT data_referencia, qtd_acoes_total, qtd_acoes_on, qtd_acoes_pn "
                        "FROM capital_social "
                        "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
                        "ORDER BY data_referencia ASC",
                        (cnpj,),
                    ).fetchall()

                    for r in rows:
                        total = r["qtd_acoes_total"] if r["qtd_acoes_total"] else None
                        if not total:
                            on = r["qtd_acoes_on"] if r["qtd_acoes_on"] else 0
                            pn = r["qtd_acoes_pn"] if r["qtd_acoes_pn"] else 0
                            if on or pn:
                                total = on + pn
                        if total:
                            periods.append({"date": r["data_referencia"], "shares": int(total)})
            except Exception:
                pass
            finally:
                conn.close()

    if not periods:
        # [v1.28.7] LAST-RESORT approximation — see docstring. The current
        # B3 count becomes ONE step point dated at the listing date.
        row = _b3_company_info_row(company, cnpj or "")
        shares = _b3_company_info_shares(row)
        if row is not None and shares:
            since = (row["quoted_per_share_since"] or "").strip()
            if not _YYYY_MM_DD.match(since):
                since = "2000-01-01"
            periods.append({"date": since, "shares": int(shares)})

    return periods


# ── Register with the engine registry ────────────────────────────────────────

from skills.cvm.calculations._registry import EngineSpec, register_engine  # noqa: E402

register_engine(EngineSpec(
    name="shares",
    quantity="shares",
    at_fn=shares_at,
    periods_fn=shares_periods,
    source="FRE (distribuicao_capital) + B3 dividends company_info fallback [v1.28.7]",
    category="shares",
))
