"""engines/shares.py — FRE shares outstanding engine (+ B3 company_info fallback).

Gets shares outstanding at any historical date from FRE capital_social
+ distribuicao_capital tables.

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

[v2.1.14] THE ISSUED-FIRST + VERSAO + CLASS ROUND (openai P0 3.1 +
P1 3.2 + the ON/PN basis):
  - capital_social (the ISSUED count, qtd_acoes_total) now reads FIRST;
    distribuicao_capital (the FREE-FLOAT circulating count) is the
    FALLBACK. The old order handed every issuer with a controlling
    block — most of B3 — a free-float denominator: LPA, VPA, payout,
    EV and market-cap divide by TOTAL ISSUED shares, so each read off
    by the free-float fraction (live fre.db: PETR4 issued 13.136bi vs
    circulating 8.405bi → LPA ~1.56× too high, market cap ~1.56× low).
  - Both FRE queries resolve ONLY the MAX(versao) row per
    data_referencia — the amendment rule query_engine.py applies to
    distribuicao_capital and shareholders() to posicao_acionaria. A
    REAPRESENTED filing no longer feeds shares_at/shares_periods a
    superseded count (SQLite's arbitrary pick among same-date rows).
  - Optional share_class ("on"/"pn") picks qtd_acoes_on/qtd_acoes_pn
    (the circulacao twin as fallback) — the proventos R$ totals value
    a CLASS rate against the CLASS's own share count (a class rate ×
    issuer-wide shares overstated the R$ total ~3× for PETR4).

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


def _fre_count(row, total_col: str, on_col: str, pn_col: str,
               share_class: str | None = None) -> int | None:
    """[v2.1.14] One FRE row → the count the caller asked for.

    share_class=None → the row's TOTAL, falling back to its ON+PN sum
    (the pre-v2.1.14 within-row semantics, kept verbatim); "on"/"pn"
    → the class column ALONE — a class read never substitutes the
    total or the other class (PETR3's count is not PETR4's), and a
    missing class column falls through to the caller's next table
    (the honest None beats a wrong-class denominator).
    """
    if row is None:
        return None
    if share_class == "on":
        v = row[on_col]
        return int(v) if v else None
    if share_class == "pn":
        v = row[pn_col]
        return int(v) if v else None
    total = row[total_col] if row[total_col] else None
    if not total:
        on = row[on_col] if row[on_col] else 0
        pn = row[pn_col] if row[pn_col] else 0
        if on or pn:
            total = on + pn
    return int(total) if total else None


def _try_fre(cnpj: str, date: str, share_class: str | None = None) -> int | None:
    """Try FRE capital_social (ISSUED) + distribuicao_capital (circulating)
    for shares at `date` — the issuer TOTAL, or ONE class's own count.

    [v2.1.14] openai P0 3.1 — ISSUED FIRST: capital_social's
    qtd_acoes_total is read BEFORE distribuicao_capital's
    qtd_total_circulacao (the FREE-FLOAT circulating count — see the
    module header: LPA/VPA/payout/EV/market-cap divide by TOTAL
    ISSUED shares; the circulating count understates every one of
    those denominators by the free-float fraction). The circulating
    read stays as the FALLBACK — issuers whose capital_social sync
    is empty still resolve.

    [v2.1.14] openai P1 3.2 — THE VERSAO GUARD: a company can RE-FILE
    the same data_referencia with a higher Versao (an amended FRE) and
    the plain "latest row" read could pick the SUPERSEDED version's
    count (SQLite's arbitrary pick among same-date rows). Both
    queries now resolve only the MAX(versao) row per data_referencia —
    the same correlated-subselect amendment rule
    data_sources/cvm/fre/query_engine.py applies (dc/d2 there).
    """
    from data_sources.cvm._db import connect_fre

    try:
        conn = connect_fre(read_only=True)
    except FileNotFoundError:
        return None

    try:
        # [v2.1.14] ISSUED FIRST — capital_social's qtd_acoes_total. The
        # versao subselect correlates on the RAW cnpj column of both
        # sides (same-table correlation, the query_engine.py pattern;
        # the REPLACE-mangled predicate above still scopes the outer
        # rows — both see the same stored cnpj string).
        row = conn.execute(
            "SELECT qtd_acoes_total, qtd_acoes_on, qtd_acoes_pn "
            "FROM capital_social "
            "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
            "AND data_referencia <= ? "
            "AND versao = (SELECT MAX(versao) FROM capital_social t2 "
            "WHERE t2.cnpj = capital_social.cnpj "
            "AND t2.data_referencia = capital_social.data_referencia) "
            "ORDER BY data_referencia DESC LIMIT 1",
            (cnpj, date),
        ).fetchone()

        if row:
            issued = _fre_count(row, "qtd_acoes_total", "qtd_acoes_on",
                                "qtd_acoes_pn", share_class)
            if issued:
                return issued

        # FALLBACK — distribuicao_capital's FREE-FLOAT circulating
        # count (qtd_total_circulacao, the class twins), its own versao
        # guard riding the same amendment rule.
        row = conn.execute(
            "SELECT qtd_total_circulacao, qtd_on_circulacao, qtd_pn_circulacao "
            "FROM distribuicao_capital "
            "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
            "AND data_referencia <= ? "
            "AND versao = (SELECT MAX(versao) FROM distribuicao_capital t2 "
            "WHERE t2.cnpj = distribuicao_capital.cnpj "
            "AND t2.data_referencia = distribuicao_capital.data_referencia) "
            "ORDER BY data_referencia DESC LIMIT 1",
            (cnpj, date),
        ).fetchone()

        if row:
            circ = _fre_count(row, "qtd_total_circulacao", "qtd_on_circulacao",
                              "qtd_pn_circulacao", share_class)
            if circ:
                return circ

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


def _b3_company_info_class_shares(row, share_class: str) -> int | None:
    """[v2.1.14] The CLASS lane of the B3 company_info fallback.

    number_common_shares / number_preferred_shares are exactly the
    on/pn counts the class lane needs; a missing class column is None
    (the issuer total is NOT the class count — substituting it would
    re-create the ~3× overstatement the class lane exists to remove).
    The TOTAL lane's _b3_company_info_shares above stays untouched.
    """
    if row is None:
        return None
    col = "number_common_shares" if share_class == "on" \
        else "number_preferred_shares"
    v = _parse_share_count(row[col])
    return v if v > 0 else None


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


def _shares_at_impl(company: str, date: str,
                   share_class: str | None = None) -> int | None:
    """[v2.1.14] The uncached shares_at body (both lanes run it).

    Resolution order (the TOTAL lane — the class lane picks the class
    columns at each FRE step and the class column of the B3 fallback):
    1. [v2.1.14] FRE capital_social — the ISSUED count (qtd_acoes_total,
       MAX-versao row) at or before date, the class columns when a
       share_class rides
    2. FRE distribuicao_capital — the FREE-FLOAT circulating count, the
       MAX-versao row (the [v2.1.14] FALLBACK — was the primary)
    3. [v1.28.7] B3 dividends company_info — the CURRENT count (parsed
       from total_number_shares TEXT, else ON+PN sum; ticker looked up
       directly or reverse-resolved from the CNPJ via the bridge)

    [v2.2] investsite fallback removed. If FRE has no data, the B3
    company_info count is returned; if that's missing too, None (which
    cascades to None for P/L, P/VPA, market_cap, etc.).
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
    # [WebUI v2.2.1.4] THE UNREACHABLE B3 FALLBACK (the roadmap's P1 —
    # "shares_at() returns None on an empty CNPJ before the ticker-
    # keyed fallback"): the hard None gate here killed step 3's own
    # TICKER-KEYED lookup — _b3_company_info_row() resolves by TICKER
    # first and only uses the CNPJ to reverse-resolve, so an issuer the
    # bridge never mapped (a fresh install, an un-synced bridge) never
    # reached the one source that could answer. The gate now degrades
    # to the B3 ticker-keyed read before giving up; FRE still needs the
    # real CNPJ (unchanged — FRE's schema is CNPJ-keyed).
    if not cnpj:
        row = _b3_company_info_row(company, "")
        if share_class in ("on", "pn"):
            shares = _b3_company_info_class_shares(row, share_class)
        else:
            shares = _b3_company_info_shares(row)
        return shares or None

    # [v2.1.14] FRE first (capital_social's ISSUED count, then the
    # circulating fallback) — the class columns when a share_class rides
    shares = _try_fre(cnpj, date, share_class)
    if shares:
        return shares

    # [v1.28.7] B3 dividends company_info fallback — FRE had nothing
    # for this company; return the current count from the B3 listing
    # data (the TOTAL lane verbatim; the class lane reads the class
    # column — the issuer total is NOT the class count).
    row = _b3_company_info_row(company, cnpj)
    if share_class in ("on", "pn"):
        shares = _b3_company_info_class_shares(row, share_class)
    else:
        shares = _b3_company_info_shares(row)
    if shares:
        return shares

    return None


@engine_cached
def shares_at(company: str, date: str) -> int | None:
    """Get shares outstanding (the ISSUER TOTAL) closest to date.

    The decorated TOTAL lane — the name "shares_at" is load-bearing:
    the engine registry's at_fn and the @engine_cached DB layer's
    (engine_name, cnpj, date) key both bind it (see the rebind note at
    the module tail for why the public 3-arg API dispatches AROUND
    this lane instead of widening its signature).

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        Total shares outstanding as int, or None if not available.
        ([v2.1.14] for the per-class count use shares_at(company, date,
        "on"/"pn") — the public 3-arg API below.)
    """
    return _shares_at_impl(company, date, None)


@engine_cached
def shares_periods(company: str, share_class: str | None = None) -> list[dict]:
    """Get all shares outstanding periods for a company — the issuer
    TOTAL (share_class=None) or ONE class's own history ("on"/"pn").

    Returns: [{"date": "2024-12-31", "shares": 13000000000}, ...]
    Sorted oldest-first.

    [v2.1.14] THE SAME ISSUED-FIRST + VERSAO + CLASS ROUND shares_at
    got: capital_social (the ISSUED counts, qtd_acoes_total — the
    class columns when a share_class rides) reads FIRST with the
    MAX(versao)-per-data_referencia guard, the FREE-FLOAT circulating
    counts (distribuicao_capital) are the FALLBACK, and the class lane
    picks qtd_acoes_on/qtd_acoes_pn (the circulacao twins below) —
    never the issuer total (a class LPA/VPA history on issuer-wide
    counts is the same 3× misread the point reads carry). The
    share_class arg rides POSITIONALLY in the cache lanes: a 2-arg
    call lands on the multi-arg periods branch of @engine_cached,
    which keys the DB row on ("shares_periods", cnpj,
    args_suffix="on"/"pn") — a SEPARATE slot from the 1-arg total's
    (no suffix), so the two lanes never cross-contaminate.

    [v1.28.7] When FRE yields NO points, ONE step point is synthesized
    from the B3 dividends company_info: date = quoted_per_share_since (if
    it parses as YYYY-MM-DD, else "2000-01-01"), shares = the parsed
    current count (the CLASS column when a share_class rides). LAST-RESORT
    approximation — the current count applied backwards — that unblocks
    LPA/VPA/EV/EBITDA/P/L history when FRE lacks the company (B3SA3).
    FRE-present behavior is unchanged.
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
                # [v2.1.14] ISSUED FIRST — capital_social, the versao
                # guard riding the same amendment rule _try_fre applies.
                rows = conn.execute(
                    "SELECT data_referencia, qtd_acoes_total, qtd_acoes_on, qtd_acoes_pn "
                    "FROM capital_social "
                    "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
                    "AND versao = (SELECT MAX(versao) FROM capital_social t2 "
                    "WHERE t2.cnpj = capital_social.cnpj "
                    "AND t2.data_referencia = capital_social.data_referencia) "
                    "ORDER BY data_referencia ASC",
                    (cnpj,),
                ).fetchall()

                for r in rows:
                    issued = _fre_count(r, "qtd_acoes_total", "qtd_acoes_on",
                                        "qtd_acoes_pn", share_class)
                    if issued:
                        periods.append({"date": r["data_referencia"],
                                        "shares": int(issued)})

                # FALLBACK — the FREE-FLOAT circulating counts
                # (distribuicao_capital), the [pre-v2.1.14] primary.
                if not periods:
                    rows = conn.execute(
                        "SELECT data_referencia, qtd_total_circulacao, "
                        "qtd_on_circulacao, qtd_pn_circulacao "
                        "FROM distribuicao_capital "
                        "WHERE REPLACE(REPLACE(REPLACE(cnpj, '.', ''), '/', ''), '-', '') = ? "
                        "AND versao = (SELECT MAX(versao) FROM distribuicao_capital t2 "
                        "WHERE t2.cnpj = distribuicao_capital.cnpj "
                        "AND t2.data_referencia = distribuicao_capital.data_referencia) "
                        "ORDER BY data_referencia ASC",
                        (cnpj,),
                    ).fetchall()

                    for r in rows:
                        circ = _fre_count(r, "qtd_total_circulacao",
                                          "qtd_on_circulacao",
                                          "qtd_pn_circulacao", share_class)
                        if circ:
                            periods.append({"date": r["data_referencia"],
                                            "shares": int(circ)})
            except Exception:
                pass
            finally:
                conn.close()

    if not periods:
        # [v1.28.7] LAST-RESORT approximation — see docstring. The current
        # B3 count becomes ONE step point dated at the listing date (the
        # CLASS column when a share_class rides — never the total).
        row = _b3_company_info_row(company, cnpj or "")
        if share_class in ("on", "pn"):
            shares = _b3_company_info_class_shares(row, share_class)
        else:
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
    source="FRE capital_social (issued) + distribuicao_capital (circulating "
           "fallback) + B3 dividends company_info fallback "
           "[v1.28.7] · [v2.1.14] issued-first + MAX(versao) + class lane",
    category="shares",
))


# ── [v2.1.14] THE PUBLIC 3-ARG shares_at — the class-lane dispatch ──────────
# WHY A REBIND (and not a wider decorated signature): the @engine_cached
# wrapper keys its PERSISTENT DB cache on (fn.__name__, cnpj, date) ONLY —
# positional args past the second never reach the key (engine_cache.py's
# at_fn branch reads company=args[0], date=args[1]). A decorated
# shares_at(company, date, share_class) would store a CLASS count under
# the TOTAL's cache slot and serve a cached TOTAL to class queries — the
# exact cross-contamination this integrity round exists to remove. The
# decorated TOTAL lane above therefore keeps the 2-arg shape (its
# "shares_at" name still binds the registry's at_fn AND the DB cache's
# engine_name → FRE fingerprint), and the PUBLIC module-level shares_at
# rebinds to this thin dispatcher: share_class=None → the decorated
# total lane (cache + registry semantics unchanged for every existing
# caller); "on"/"pn" → the uncached class lane (per-event SQLite reads —
# the same order of DB work the proventos per-event path already did
# pre-v2.1.14; no persistent cache to poison).
_shares_at_total = shares_at       # the decorated TOTAL lane (keep!)


def shares_at(company: str, date: str, share_class: str | None = None) -> int | None:
    """Shares outstanding closest to `date` — the issuer TOTAL
    (share_class=None, default) or ONE class's own count
    (share_class="on"/"pn" → qtd_acoes_on/qtd_acoes_pn, the
    circulacao twins as fallback).

    See the [v2.1.14] block above for why the class lane dispatches
    around the cached total lane instead of widening its signature.
    """
    if share_class is None:
        return _shares_at_total(company, date)
    return _shares_at_impl(company, date, share_class)
