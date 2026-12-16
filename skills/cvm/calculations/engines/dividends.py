"""engines/dividends.py — DPA (Dividends Per Share) TTM engine + THE
canonical proventos event pipeline.

[v2.2.1.16] THE PROVENTOS × DPA ENGINE UNIFICATION (the roadmap's P1):
ONE normalized event model for the three consumers — the Proventos tab
(webui/services/proventos.py), the Valuation DPA/DY reads (this engine
via skills/cvm/valuation/modes/ratios.py + metrics/dpa.py) and the
Carteira's proventos credit (webui/services/portfolio_provents.py via
ProventosService.events_for). The canonical event construction lives in
ONE place — ``build_canonical_events`` HERE — which proventos.py's own
``_fetch_events`` DELEGATES to (with its price map injected): the rich
semantics the Proventos tab built across v1.6-v2.1.14 (the ISIN
share-class dedupe, the UNIT ON+PN combine, the DDM agenda merge, the
split chain, the yield-at-ex enrichment) MOVED here so the skills layer
stays webui-free (the layer boundary tests/webui/test_engines.py::
test_the_local_helpers_shape pins: this file never imports webui) while
the three consumers read the SAME event the SAME way.

THE EVENT MODEL (every event, one shape — the field set the roadmap
named, plus the surface fields the Proventos/Carteira payloads ride):
  data_com      — B3's last_date_prior (the DATA COM: the last session a
                   buyer still carries the right); DDM rows carry
                   record_date. "" when the source ships none.
  data_ex       — THE DATA EX: for B3 rows the next B3 session strictly
                   AFTER the data com, resolved against cotahist's own
                   session calendar (query_engine.next_session_on_or_after
                   — a DISTINCT refdate scan over the share-like universe,
                   the same scope recent_sessions reads). DDM rows carry
                   their own ex_date (the agenda's own truth). None when
                   the calendar can't see past the data com (a
                   future/unknown session) — surfaces read " - ".
  pagamento     — the payment date ("" when the source ships none).
  approved_on   — the declaration date.
  type_key      — div / jcp / rend / at_monetaria / rest / outros.
  rate          — the RAW per-share value (R$/acao; JCP is GROSS).
  rate_adj      — the rate split-adjusted to the CURRENT share count
                   (rate / Π multipliers of the splits with data_com <=
                   eff <= today — see _split_adjusted_rate).
  jcp_gross     — True for type_key "jcp" (the rate is the GROSS value;
                   the 15% IRRF shows on the nota — the surfaces that
                   show NET convert explicitly, never silently).
  share_class   — the event's class lane ("on"/"pn"; None for units and
                   letter tails — no class of their own).
  unit_composed — the UNIT ON+PN combine happened (the honest flag the
                   surfaces wear as the disclosure).
  source        — "b3" | "ddm".
  + surface fields: ex_date (== data_com, the entitlement anchor every
  window filter reads — B3's last_date_prior / DDM's ex-or-record), pay_date,
  event_date, year, type, yield_ex, related_to, remarks, classes, future.
  (The webui layer adds its chips on top — rate_color/yield_color stay
  proventos.py's; the model itself is palette-free.)

DPA TTM BASIS — documented ONCE, HERE (this block is the single source;
the Proventos tab's 12M card and the valuation tooltip point at it):

  DPA_TTM(D) = Σ split_adjusted(rate_i) over every event with
               data_com_i (the ex_date field) in [D - 365, D] AND a rate,
               INCOME ONLY (type_key != "rest" — restituição is return OF
               capital, not income).

  split_adjusted = rate / Π(multiplier of every split with data_com <=
  eff <= D) — the CURRENT-share basis BOUNDED at D; with D = today this
  is exactly the Proventos tab's own 12M card basis (a split inside the
  window deflates only the pre-split months; a split after D never
  discounts it).

  [v2.2.1.16] WHY THE BASIS CHANGED (was: _EVENT_DATE_EXPR =
  COALESCE(payment_date, last_date_prior, approved_on), a payment-anchored
  +/-365 window over RAW rates, ALL types): the three consumers read
  DIFFERENT numbers for the same event (the tab read ex-anchored,
  income-only, split-adjusted; the engine summed raw payment-anchored
  everything), and the payment-anchored window let a missing-payment old
  row vanish while a far-future payment fell inside the window. The
  documented basis above is the tab's own — the richest, externally
  reviewed semantics (v2.0.8 the window bounded both ways, v2.0.9
  ex-anchored, v2.1.14 income-only + the split chain) — and it is now
  the ONLY basis. The NONE/0.0 contract survives: None = no data at all
  (or nothing dated before D — can't anchor a window); 0.0 = the
  company exists in the sources and paid nothing in the window.

Standalone module: importable by historical skill + future backtest skill.
The public contract (dividends_at / dividends_periods / @engine_cached
registration) is INTACT for cache compatibility.

Usage:
    from skills.cvm.calculations.engines.dividends import dividends_at, dividends_periods
    d = dividends_at("PETR4", "2024-06-30")  # -> 1.85 (R$/share TTM)
    ps = dividends_periods("PETR4")          # -> [{date, dpa}, ...]
"""
# Color scheme: skills/_colors/dpa.py — 11 ranges (salmon → blue gradient for DPA values)

from __future__ import annotations

import math
import time as _time
from bisect import bisect_left
from datetime import datetime, timedelta
from typing import Any, Callable

from skills._base import engine_cached  # [v1.8 F7]


# [v2.2.1.16] The proventos pipeline's error log (the webui module's own
# convention, moved with the pipeline — a quiet failure is a silent
# wrong number on a money surface).
def _log_err(where: str, e: Exception) -> None:
    import sys
    print(f"[dividends-engine] {where} failed: {e}", file=sys.stderr)


def _num_or_none(v: Any) -> float | None:
    # [v2.2.1.17] F4 (the .16 review): a NaN/±Infinity parses as a
    # float and rides EVERY numeric gate that follows (NaN is truthy,
    # NaN <= 0 is False) — the honest parse rejects non-finite values
    # outright (a garbage share count never composes a rate).
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _iso(v: Any) -> str:
    s = str(v or "")
    return s[:10] if len(s) >= 10 else ""


def _days_between(a: str, b: str) -> int:
    """Calendar-day distance of two ISO dates (a huge number when either
    is empty — the DDM merge's near-date check must NEVER treat a
    missing date as "near")."""
    from datetime import date as _d
    try:
        if not a or not b:
            return 99999
        return (_d.fromisoformat(a[:10]) - _d.fromisoformat(b[:10])).days
    except ValueError:
        return 99999


def _ticker_share_class(ticker: str) -> str | None:
    """The ticker's OWN share class (the B3 suffix rule): ...3 -> "on";
    ...4-...8 -> "pn" (the PN classes A-D all share the lane); ...11 and
    anything else -> None (units/ETFs/FIIs have no class of their own)."""
    tk = str(ticker or "").strip().upper()
    if not tk or len(tk) < 2 or not tk[-1:].isdigit():
        return None
    if tk[-2:] == "11":
        return None
    d = tk[-1]
    if d == "3":
        return "on"
    if d in "45678":
        return "pn"
    return None


def _isin_share_class(isin: str | None) -> str | None:
    """[v2.2.1.16] The EVENT's own class lane from its ISIN's
    security-type segment — "ACNOR" (ação ordinária) -> "on",
    "ACNPR" (ação preferencial) -> "pn"; None when the row carries no
    legible class segment (BDR/CDAM/UNT segments, marker-less rows).

    The segment search is substring-based, not the fixed [9:11] slice
    `_pick_class_row` reads: B3's real 12-char ISINs ride BR + ROOT +
    ACN* + digit, but the feed ALSO ships the ticker-embedded shapes
    (BR + TICKER + ACN* + digit, 13 chars — the unit certificates'),
    where the slice lands off-marker. "ACNOR"/"ACNPR" never overlap
    and appear nowhere else in a B3 ISIN, so the substring read is
    safe on both shapes."""
    s = str(isin or "").upper()
    if "ACNOR" in s:
        return "on"
    if "ACNPR" in s:
        return "pn"
    return None


def _data_root_key() -> str:
    """[v2.2.0.10] The resolved data root as a memo-signature component
    — the same try/except shape the webui services carry (the
    canonical v2.2.0.9 pattern; local to this skills module so no
    webui import is needed). Resolution failure degrades to "".
    """
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


# B3 label -> (PT-BR label, type_key) — the merge's type axis ("Dividendo"
# and "DIVIDENDO" are the same thing; the PT-BR label rides the event's
# own "type" field every surface reads).
_TYPES: dict[str, tuple[str, str]] = {
    "DIVIDENDO":       ("Dividendo", "div"),
    "JRS CAP PROPRIO": ("JCP", "jcp"),
    "JRS":             ("JCP", "jcp"),
    "RENDIMENTO":      ("Rendimento", "rend"),
    "AT MONETARIA":    ("Atualização Monetária", "at_monetaria"),
    "REST CAP DIN":    ("Restituição de Capital", "rest"),
    "RESTITUICAO":     ("Restituição de Capital", "rest"),
    "RESTITUIÇÃO":     ("Restituição de Capital", "rest"),
}

_DDM_TYPES: dict[str, tuple[str, str]] = {
    "Dividendo": ("Dividendo", "div"),
    "JCP": ("JCP", "jcp"),
    "Rendimento": ("Rendimento", "rend"),
    "Atualização Monetária": ("Atualização Monetária", "at_monetaria"),
    "Restituição": ("Restituição de Capital", "rest"),
}


# [v2.1.14] Only the share-count MULTIPLIERS enter the chain. B3's
# stock_dividends table also carries redemption-shaped labels (RESG
# TOTAL RV - CIS RED CAP — rows that pay the holder OUT); those are
# not share-multiplications and never adjust a per-share rate.
_SPLIT_ACTION_LABELS = ("DESDOBRAMENTO", "BONIFICACAO", "GRUPAMENTO",
                        "INPLIT", "SPLIT")

# [v2.1.14] ticker -> [(effective_date, qty_multiplier)] — the in-module
# per-ticker cache the per-year/per-month/TTM loops need (one
# stock_dividends read per ticker per process, not one per event).
# [v2.2.0.10] THE ROOT JOINS THE KEY (the root-isolation contract).
# [v2.2.1.16] the cache MOVED here with the chain (proventos.py
# re-exports the SAME dict so the webui suite's reset fixture keeps
# speaking one object).
# [v2.2.1.18] TWO HONESTY GATES (deepseek HIGH 2 + MEDIUM 3 on .17):
# (a) a read EXCEPTION no longer caches its empty chain — the old
# ``except: chain = []`` + unconditional store POISONED the key for
# the PROCESS LIFETIME, so a transient locked/corrupt dividends.db
# during the first Proventos read permanently disabled split
# adjustment for that ticker (every rate_adj/DPA read stayed raw)
# until restart; the failure now degrades to a SHORT negative TTL
# (60s) so the next read retries, and only a SUCCESSFUL read caches
# for the process. (b) a successfully-cached chain is no longer
# immortal — a long-running WebUI that cached the chain BEFORE a new
# split was announced would never see the announcement (the .17
# future-bound fix works only for processes that read the chain
# AFTER the insert); a 10-minute TTL lets a later sync's announcement
# into the chain without re-reading stock_dividends per event.
# Tests that seed the cache DIRECTLY (no timestamp) stay immortal —
# the companion _SPLIT_CHAIN_AT map only stamps entries the reader
# itself caches.
_SPLIT_FACTOR_CACHE: dict[tuple[str, str], list[tuple[str, float]]] = {}
# [v2.2.1.18] the reader-cached entries' monotonic stamps — seeded
# entries (no stamp) ride the immortal path above.
_SPLIT_CHAIN_AT: dict[tuple[str, str], float] = {}
# [v2.2.1.18] a failed read retries after 60s (deepseek's negative
# TTL); a successful read re-reads after 10min (a new announcement
# must reach a running process).
_SPLIT_CHAIN_NEG_TTL = 60.0
_SPLIT_CHAIN_TTL = 600.0


def _split_chain_fresh(key: tuple[str, str]) -> bool:
    """[v2.2.1.18] The key's cache-hit gate: a seeded (stamp-less)
    entry is fresh forever; a reader-cached entry is fresh for
    _SPLIT_CHAIN_TTL; a failed read's negative stamp only holds the
    miss for _SPLIT_CHAIN_NEG_TTL (then the read retries — never a
    process-lifetime poison).

    [v2.2.2.0] deepseek BLOCKER on the .18 round: the negative-stamp
    gate shipped INVERTED (``> NEG_TTL``), so a failed read re-hit the
    DB on EVERY call inside the 60s window (the hot-loop re-raise the
    negative TTL exists to stop) and served the cached EMPTY chain
    FOREVER once 60s passed (the stamp never refreshes because the
    read never retries — the process-lifetime poison restored, delayed
    by 60s). The gate is ``elapsed < NEG_TTL``: hold the miss while the
    elapsed window is short, retry once it isn't; a FAILED retry
    re-stamps, so the window restarts."""
    at = _SPLIT_CHAIN_AT.get(key)
    if at is None:
        return True
    now = _time.monotonic()
    if at < 0.0:      # the negative stamp — a failed read's short miss
        # at = -t0 (the monotonic at the failure) -> now + at = elapsed;
        # fresh (hold the miss) only while the elapsed window is short.
        return (now + at) < _SPLIT_CHAIN_NEG_TTL
    return (now - at) < _SPLIT_CHAIN_TTL


def _split_factor_chain(ticker: str) -> list[tuple[str, float]]:
    """The ticker's split chain — [(effective_date, qty_multiplier)]
    (new shares per old share), the B3 feed's per-ISIN duplicates
    already folded.

    B3's factor conventions (the v1.6 client note's own reading of the
    live feed, confirmed against the synced rows: PETR4's 2008 2:1
    desdobramento rides factor 100, its 1994 bonificação 33,33, its
    2000 grupamento 100->1 rides 0,01):
      - DESDOBRAMENTO / BONIFICAÇÃO ride the PERCENT-ON-POSITION form
        -> multiplier = 1 + f/100 (f=100 dobra a posição; f=33,33 -> x1,3333);
      - GRUPAMENTO / INPLIT ride the DIRECT RATIO (new/old, < 1)
        -> multiplier = f (0,01 = grupamento 100->1); a defensive f > 1
        reads as the inverse 1/f — the only grupamento shape that can
        be meant by a number that size.
    Effective date = COALESCE(last_date_prior, approved_on) — the
    historico()'s own ordering convention. Dedupe by (date, label,
    multiplier): the feed stores ONE row per ISIN — PETR4's 2008
    desdobramento rides TWO PETR4 rows (the ON + the PN ISINs) and a
    naive chain would compound it 2x.
    """
    tk = str(ticker or "").strip().upper()
    key = (_data_root_key(), tk)
    hit = _SPLIT_FACTOR_CACHE.get(key)
    if hit is not None and _split_chain_fresh(key):
        return hit
    chain: list[tuple[str, float]] = []
    try:
        from data_sources.b3.dividends.catalog import connect
        conn = connect(read_only=True)
        try:
            rows = conn.execute(
                "SELECT label, approved_on, last_date_prior, factor "
                "FROM stock_dividends WHERE ticker = ?",
                (tk,),
            ).fetchall()
        finally:
            conn.close()
        seen: set[tuple[str, str, float]] = set()
        for r in rows:
            label = (r["label"] or "").strip().upper()
            if not any(k in label for k in _SPLIT_ACTION_LABELS):
                continue          # the redemption family — see the note above
            f = _num_or_none(r["factor"])
            if f is None or f <= 0:
                continue          # B3 ships the occasional factor-less row
            if "GRUPAMENTO" in label or "INPLIT" in label:
                m = f if f < 1 else 1.0 / f
            else:
                m = 1.0 + f / 100.0
            eff = (r["last_date_prior"] or r["approved_on"] or "")[:10]
            if not eff:
                continue
            dkey = (eff, label, round(m, 9))
            if dkey in seen:
                continue
            seen.add(dkey)
            chain.append((eff, m))
        chain.sort()
    except Exception as e:
        # missing DB / missing table (the seeded fixtures carry only
        # cash_dividends) / any read error -> NO chain -> the raw rates
        # ride unchanged (an adjustment we cannot compute honestly is
        # an adjustment we do not make). [v2.2.1.18] the failure NEVER
        # caches for the process (deepseek HIGH 2): the old unconditional
        # store poisoned the key for the process lifetime — a transient
        # locked DB permanently disabled split adjustment until restart.
        # A 60s negative stamp holds the miss so a hot loop doesn't
        # re-raise per event, then the read retries.
        _log_err("dividends split chain", e)
        _SPLIT_FACTOR_CACHE[key] = []
        _SPLIT_CHAIN_AT[key] = -_time.monotonic()
        return []
    _SPLIT_FACTOR_CACHE[key] = chain
    _SPLIT_CHAIN_AT[key] = _time.monotonic()
    return chain


def _split_adjusted_rate(ticker: str, ex_date: str | None,
                         rate: float | None,
                         as_of: str | None = None) -> float | None:
    """[v2.1.14] The rate re-based onto a comparable per-share count.

    adjusted = rate / Π(multiplier of every split whose effective date
    falls in ex_date <= eff <= as_of) — the cumulative chain: a dividend
    paid before a 2:1 split was paid on PRE-split shares (1 old share
    became 2), so its per-share value halves on today's count. `as_of`
    bounds the chain: None (default) -> today (the per-year DPA table,
    Δ%, TTM reads — every year on ONE comparable basis); an explicit
    date -> the chain up to that date (a year-end YIELD divides by THAT
    year's 31/12 close, so a LATER split must not discount it).
    [v2.2.1.16] the DPA engine's own read rides the SAME function with
    as_of = the query date — the documented TTM basis (module docstring).
    Events after the last split ride an empty chain — the no-op that
    keeps the TTM reads safe. No anchor date / no rate -> the raw value
    stays (the honest read beats an invented adjustment).
    """
    if rate is None:
        return None
    if not ex_date or len(str(ex_date)) < 10:
        return rate
    ex = str(ex_date)[:10]
    # [v2.2.1.17] F1 (openai HIGH on .16): ``as_of is None`` means
    # TODAY (the docstring's own contract), not +Infinity — the old
    # ``as_of is None or eff <= as_of`` gate let a split whose
    # effective date is still in the FUTURE compound the chain, so
    # an announced desdobramento pre-adjusted every historical rate
    # (the canonical rate_adj went wrong until the action became
    # effective). The bound resolves ONCE: explicit as_of wins, else
    # today; only ex <= eff <= bound compounds.
    # [v2.2.1.18] F6 (deepseek LOW 6 / openai LOW 4): "today" is the
    # BRASÍLIA date, not the host clock's — a UTC host between 21:00
    # and midnight BRT has already rolled its calendar day while
    # Brazil hasn't, so a split effective "amanhã" in Brazil would
    # compound early on the default path (the rate would flip before
    # the effective date has begun in the country whose market it
    # rides). The seam is the skills-layer twin of the app's own
    # ``_brazil_today`` convention: zoneinfo's America/Sao_Paulo, with
    # the honest fixed UTC−3 fallback (Brazil has had no DST since
    # 2019) — the same shape bcb/sgs/fetcher.py owns.
    bound = as_of or _brazil_today_iso()
    cum = 1.0
    for eff, m in _split_factor_chain(ticker):
        if ex <= eff <= bound:
            cum *= m
    if cum == 1.0:
        return rate
    return float(rate) / cum


# [v2.2.1.16] THE PLUGGABLE UNIT COMPOSITION (roadmap d): a ...11 unit's
# holder receives BOTH classes' proventos (1 ON + 1 PN is the standard B3
# unit, but TAEE11/KLBN11 are 1 ON + 2 PN). company_info carries the
# issuer's common/preferred counts — when BOTH parse, the per-unit ratio
# derives (pn / on) and the combine weights the PN leg by it; else the
# honest 1+1 fallback + the disclosure note below. Syncing the B3 units
# table would carry the composition per unit directly and close the
# residual — documented here so the next sync round knows where to plug.
_UNIT_COMPOSE_NOTE = ("composição 1 ON + 1 PN assumida — TAEE11 e "
                      "KLBN11 têm 1 ON + 2 PN; sem o detalhe por "
                      "unidade na fonte, a soma é a melhor "
                      "estimativa honesta")

_UNIT_COMPOSE_NOTE_DERIVED = "composição 1 ON + {} PN (company_info)"


def _unit_composition(ticker: str) -> tuple[float, float] | None:
    """(on_units, pn_units) per unit from company_info's class counts
    when both are knowable — None (the caller's honest 1+1 fallback)
    otherwise.

    The B3 dividends company_info carries number_common_shares /
    number_preferred_shares as TEXT (the API's own shape); the per-unit
    ratio pn/on (2.0 for a 1 ON + 2 PN unit) weights the PN leg of the
    combine. A ratio that doesn't land on a clean small rational rides
    as-is (rounded to 4dp) — the counts ARE the composition's truth.
    """
    tk = str(ticker or "").strip().upper()
    try:
        from data_sources.b3.dividends.catalog import connect
        conn = connect(read_only=True)
        try:
            row = conn.execute(
                "SELECT number_common_shares, number_preferred_shares "
                "FROM company_info WHERE ticker = ? LIMIT 1", (tk,)
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    if not row:
        return None
    on_n = _num_or_none(row["number_common_shares"])
    pn_n = _num_or_none(row["number_preferred_shares"])
    if not on_n or not pn_n or on_n <= 0 or pn_n <= 0:
        return None
    ratio = pn_n / on_n
    # [v2.2.1.17] F4: NaN/±Inf counts die at _num_or_none above; a
    # REAL number can still be garbage (a swapped/garbage TEXT column
    # parsing to 1e18). A unit is 1 ON + a small PN multiple — the
    # honest 1+1 fallback + the disclosure note beat a composed rate
    # riding an implausible composition, so the ratio must land in a
    # sane band (the real B3 units read 1–4; 99 is the generous cap).
    if ratio < 0.01 or ratio > 99.0:
        return None
    return (1.0, round(ratio, 4))


def _ticker_isin(ticker: str) -> str | None:
    """The ticker's ISIN from cotahist (None when unavailable).

    Same resolution the engine's class lane always used: DISTINCT isin
    for the symbol. [v2.2.1.16] the canonical builder's group
    resolution reads it FIRST (the exact-row match beats the suffix
    heuristic — a multi-PN-class group under the same ticker resolves
    to the ticker's OWN class row, never the first row with the right
    marker).
    """
    try:
        import sqlite3
        from data_sources.b3.cotahist.catalog import connect as _connect
    except ImportError:
        return None
    try:
        conn = _connect(read_only=True)
        try:
            row = conn.execute(
                "SELECT DISTINCT isin FROM cotahist "
                "WHERE symbol = ? AND isin IS NOT NULL AND isin != '' LIMIT 1",
                (ticker.strip().upper(),),
            ).fetchone()
        finally:
            conn.close()
        if row:
            return row["isin"] if isinstance(row, sqlite3.Row) else row[0]
    except Exception:
        pass
    return None


def _unit_pair_rows(rows: list[dict]) -> tuple[dict, dict] | None:
    """[v2.1.14] The (OR, PN) class pair of a unit's event group —
    None when the group carries no dual-class pair, or carries the unit's
    OWN row (the UN marker — the source of truth that wins before any
    combine)."""
    unit_row = on_row = pn_row = None
    for r in rows:
        marker = (r.get("isin_code") or "")[9:11]
        if marker == "UN":
            unit_row = r
        elif marker == "OR" and on_row is None:
            on_row = r
        elif marker == "PR" and pn_row is None:
            pn_row = r
    if unit_row is not None:
        return None                    # B3 carries the unit itself
    if on_row is not None and pn_row is not None:
        return on_row, pn_row
    return None


def _pick_class_row(rows: list[dict], ticker: str) -> dict:
    """When share classes carry DIFFERENT rates, pick the ticker's class.

    ISIN convention: the share-class marker sits at NSIN positions 7-8
    (string slice [9:11]): 'PR' = preferencial, 'OR' = ordinária. Ticker
    suffix rule (B3): '3' = ON (prefer 'OR'); '4'-'8' = PN classes A-D
    (prefer 'PR'); UNITS ('11') and anything unmatched -> highest rate
    (the PN minimum-dividend asymmetry makes this the safer display).
    [v2.0.8] The old rule read ONLY the final digit and treated every
    even digit as PN — a '7' ticker (PNC, a preferred class) wrongly
    picked the ordinary row (the external review's P1 finding).
    [v2.1.14] deepseek 2 — THE UNIT COMBINE: a ...11 ticker's group
    with the two CLASS rows and NO row for the unit itself reads
    rate_on + rate_pn (the standard B3 unit is 1 ON + 1 PN — the
    unit's holder receives BOTH shares' proventos; the old
    highest-rate fallback kept ONE class's rate and understated the
    unit ~2x). B3's own unit row (ISIN marker 'UN') still wins — the
    source of truth. [v2.2.1.16] the composition is PLUGGABLE
    (_unit_composition): company_info's class counts weight the PN leg
    when they're knowable (1 ON + 2 PN reads on + 2*pn); the 1+1
    fallback keeps the honest note.
    """
    want = None
    if ticker and len(ticker) >= 2 and ticker[-2:] == "11":
        # [v2.1.14] THE UNIT LANE — see docstring. B3's OWN unit row
        # (ISIN marker 'UN') is the source of truth: it carries the
        # unit's own per-unit rate and beats BOTH the combine and the
        # highest-rate fallback.
        un_row = next((r for r in rows
                       if (r.get("isin_code") or "")[9:11] == "UN"), None)
        if un_row is not None:
            return un_row
        pair = _unit_pair_rows(rows)
        if pair is not None:
            on_row, pn_row = pair
            r_on = _num_or_none(on_row.get("rate")) or 0.0
            r_pn = _num_or_none(pn_row.get("rate")) or 0.0
            comp = _unit_composition(ticker)
            on_u, pn_u = comp if comp else (1.0, 1.0)
            combined = dict(on_row)
            combined["rate"] = r_on * on_u + r_pn * pn_u
            base_rem = (on_row.get("remarks") or "").strip()
            if comp is not None and pn_u != 1.0:
                note = _UNIT_COMPOSE_NOTE_DERIVED.format(
                    f"{pn_u:g}".replace(".", ","))
            else:
                note = _UNIT_COMPOSE_NOTE
            combined["remarks"] = (
                (base_rem + " · " if base_rem else "") + note)
            # [v2.1.15] deepseek 3 — the exception rides LOUD: the
            # flag on the rate cell (a remarks footnote was the only
            # surface that said "assumed 1 ON + 1 PN" while TAEE11/
            # KLBN11's true 1+2 shape still read ~33% low).
            combined["unit_composed"] = True
            combined["unit_composition"] = (on_u, pn_u)
            return combined
        want = None            # units -> highest-rate fallback (above)
    elif ticker and ticker[-1:].isdigit():
        digit = ticker[-1]
        if digit == "3":
            want = "OR"        # ordinária
        elif digit in "45678":
            want = "PR"        # PN classes A-D
    if want:
        for r in rows:
            if (r.get("isin_code") or "")[9:11] == want:
                return r
    return max(rows, key=lambda r: _num_or_none(r.get("rate")) or 0.0)


# [v2.2.1.16] THE DATA EX RESOLUTION'S CACHE: (root, data_com) ->
# (monotonic, session | None). A RESOLVED session is immutable history
# (a refdate that exists cannot un-exist) — cached for the process; an
# unresolved None (the calendar can't see past the data com yet) re-probes
# after 60s — a later sync can add the session and the event's data_ex
# must resolve then, not stay frozen.
_NEXT_SESSION_TTL = 60.0
_NEXT_SESSION_CACHE: dict[tuple[str, str], tuple[float, str | None]] = {}


def _resolve_data_ex(data_com: str) -> str | None:
    """The DATA EX for a DATA COM — the next B3 session strictly after
    it (see the module docstring's model). None when unresolvable."""
    dc = _iso(data_com)
    if not dc:
        return None
    key = (_data_root_key(), dc)
    now = _time.monotonic()
    hit = _NEXT_SESSION_CACHE.get(key)
    if hit is not None and (hit[1] is not None or now - hit[0] < _NEXT_SESSION_TTL):
        return hit[1]
    session: str | None = None
    try:
        from data_sources.b3.cotahist.query_engine import (
            next_session_on_or_after,
        )
        day_after = (datetime.strptime(dc, "%Y-%m-%d")
                     + timedelta(days=1)).strftime("%Y-%m-%d")
        session = next_session_on_or_after(day_after)
    except Exception:
        session = None
    _NEXT_SESSION_CACHE[key] = (now, session)
    return session


def _last_close_before(dates: list[str], closes: list[float],
                       ref: str) -> float | None:
    """Last close strictly BEFORE `ref` (the cum-price for yield at ex)."""
    i = bisect_left(dates, ref) - 1
    if i < 0:
        return None
    return closes[i]


# ── THE CANONICAL BUILDER ──────────────────────────────────────────────────

def build_canonical_events(ticker: str,
                            price_map: Callable[[str, str, str],
                                                 tuple[list, list]]
                            | None = None) -> list[dict]:
    """[v2.2.1.16] THE ONE event normalizer — the pipeline the Proventos
    tab, the DPA engine and the Carteira's credit all read.

    ``price_map(tk, date_from, date_to) -> (dates, closes)`` is INJECTED
    (the webui layer hands its own cotahist-backed map — including the
    test fakes that patch ProventosService._price_map; None -> no
    yield-at-ex enrichment, the pure engine path that needs no price
    read at all). Everything else rides the local catalogs:
    b3 cash_dividends (class-deduped, UNIT-combined) UNION the DDM
    agenda (no duplicates), every event carrying the model in the module
    docstring. Offline-safe: pure SQL, no self-heal, no network.
    """
    tk = str(ticker or "").strip().upper()

    def _pm() -> tuple[list, list]:
        if price_map is None:
            return [], []
        try:
            return price_map(tk, "1990-01-01", _today_iso())
        except Exception as e:
            _log_err("canonical price map", e)
            return [], []

    rows: list[dict] = []
    try:
        from data_sources.b3.dividends.catalog import connect
        conn = connect(read_only=True)
        try:
            rows = [dict(r) for r in conn.execute(
                "SELECT label, isin_code, approved_on, last_date_prior, "
                "       rate, related_to, payment_date, remarks "
                "FROM cash_dividends WHERE ticker=? "
                "ORDER BY COALESCE(last_date_prior, payment_date, approved_on) ASC",
                (tk,),
            ).fetchall()]
        finally:
            conn.close()
    except FileNotFoundError:
        # [v1.22.4] No B3 dividends.db at all — the DDM merge below
        # still fills what the agenda source knows (graceful, not an
        # empty answer).
        rows = []
    except Exception as e:
        _log_err("canonical cash_dividends", e)
        rows = []

    dates: list[str]
    closes: list[float]
    if not rows:
        dates, closes = _pm()
        events = _merge_ddm(tk, [], dates, closes, _today_iso())
        events.sort(key=lambda e: e["event_date"] or "")
        return events

    # — dedupe across share classes —
    groups: dict[tuple, list[dict]] = {}
    order: list[tuple] = []
    for r in rows:
        key = (r.get("label"), r.get("approved_on"), r.get("last_date_prior"),
               r.get("payment_date"), r.get("related_to"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)

    merged: list[tuple[dict, int]] = []
    # [v2.2.1.16] the ISIN LANE — the engine's own v1.26.1 precision,
    # now the ONE group resolution's first step: when cotahist knows the
    # ticker's ISIN, the group's EXACT class row wins (a ...4 ticker
    # whose group carries PRA + PRB rows resolves to the ticker's own
    # row; the suffix heuristic alone would keep the first marker match).
    isin = _ticker_isin(tk)
    for key in order:
        grp = groups[key]
        rates = {_num_or_none(r.get("rate")) for r in grp}
        rates.discard(None)
        # [v2.1.14] deepseek 2 — a UNIT ticker's group resolves
        # through _pick_class_row EVEN when the two class rates are
        # EQUAL (the common case: 1,00 ON + 1,00 PN): the old
        # len(rates) <= 1 branch kept grp[0] and understated the
        # unit's provento 2x (the unit holds BOTH shares).
        isin_row = (next((r for r in grp
                          if r.get("isin_code") == isin), None)
                    if isin else None)
        if isin_row is not None:
            keep, classes = isin_row, len({r.get("isin_code") for r in grp})
        elif len(rates) <= 1 and not (
                len(tk) >= 2 and tk[-2:] == "11"
                and _unit_pair_rows(grp) is not None):
            keep, classes = grp[0], len({r.get("isin_code") for r in grp})
        else:
            keep, classes = _pick_class_row(grp, tk), 1
        merged.append((keep, classes))

    # — price context for yield-at-ex (one scan, only when injected) —
    dates, closes = _pm()

    # — normalize: the ONE model (see the module docstring) —
    share_class = _ticker_share_class(tk)
    events: list[dict] = []
    for keep, classes in merged:
        label_raw = (keep.get("label") or "").strip().upper()
        type_pt, type_key = _TYPES.get(label_raw,
                                       (label_raw.title() or "—", "outros"))
        data_com = keep.get("last_date_prior") or ""
        pay_date = keep.get("payment_date") or ""
        approved = keep.get("approved_on") or ""
        event_date = data_com or pay_date or approved
        rate = _num_or_none(keep.get("rate"))
        yield_ex = None
        if rate is not None and dates and data_com:
            px = _last_close_before(dates, closes, data_com)
            if px is not None and px > 0:
                yield_ex = rate / px
        events.append(_norm_event(
            tk, "b3", type_key, type_pt, rate, data_com, pay_date,
            approved, event_date, yield_ex, keep, classes,
            share_class=share_class))
    events = _merge_ddm(tk, events, dates, closes, _today_iso())
    events.sort(key=lambda e: e["event_date"] or "")
    return events


def _norm_event(tk: str, src: str, type_key: str, type_pt: str,
                rate: float | None, data_com: str, pay_date: str,
                approved: str, event_date: str, yield_ex: float | None,
                raw: dict, classes: int = 1,
                share_class: str | None = None) -> dict:
    """The ONE event constructor — the model in the module docstring.

    [v2.2.1.16] data_com / data_ex / pagamento are SEPARATE (the old
    flat {date, pay} conflated them); data_ex resolves against the
    session calendar (None -> surfaces read "—"); rate_adj re-bases the
    rate on the CURRENT share count; jcp_gross labels the GROSS basis on
    the event itself (the surfaces that net convert explicitly).

    share_class — the EVENT's OWN class lane, resolved in this order:
    (1) a UNIT-combined event carries None (the composite holds BOTH
    classes — no class of its own); (2) the kept row's ISIN segment
    (ACNOR -> on / ACNPR -> pn — a unit ticker's own PN row says "pn",
    the honest per-ROW read); (3) the caller's fallback (the ticker's
    own suffix class — DDM rows ship no ISIN).
    """
    row_class = (None if raw.get("unit_composed")
                 else _isin_share_class(raw.get("isin_code")))
    return {
        # — the roadmap's canonical field set —
        "data_com": data_com or "",
        "data_ex": _resolve_data_ex(data_com) if src == "b3" else None,
        "pagamento": pay_date or "",
        "approved_on": approved or "",
        "type_key": type_key,
        "rate": rate,
        "rate_adj": _split_adjusted_rate(tk, data_com or event_date, rate),
        "jcp_gross": bool(type_key == "jcp"),
        "share_class": row_class if row_class is not None else share_class,
        "unit_composed": bool(raw.get("unit_composed")),
        "source": src,
        # — the surface fields every consumer already reads —
        "ex_date": data_com or "",       # the entitlement anchor (== data_com)
        "pay_date": pay_date or "",
        "event_date": event_date or "",
        "year": int(event_date[:4]) if event_date[:4].isdigit() else None,
        "type": type_pt,
        "yield_ex": yield_ex,
        "related_to": raw.get("related_to") or "",
        "remarks": raw.get("remarks") or "",
        "classes": classes,
        "future": bool(pay_date and pay_date > _today_iso()),
    }


def _today_iso() -> str:
    from datetime import date as _d
    return _d.today().isoformat()


def _brazil_today_iso() -> str:
    """[v2.2.1.18] F6 — the Brasília calendar date as ISO (the split
    bound's own "today"): America/Sao_Paulo via zoneinfo, with the
    fixed UTC−3 arithmetic fallback (no DST since 2019 — the same
    convention bcb/sgs/fetcher.py's gate owns). Used ONLY by the split
    bound; the module's other today reads (future-flag, DDM window)
    keep their own conventions."""
    try:
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        from zoneinfo import ZoneInfo
        return _dt.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    except Exception:
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        return (_dt.now(_tz.utc) - _td(hours=3)).date().isoformat()


def _merge_ddm(tk: str, events: list[dict],
               dates: list[str], closes: list[float],
               today_iso: str) -> list[dict]:
    """Merge the DDM agenda rows into the B3 events — no duplicates.

    The two sources disagree on coverage (the B3 provents API misses
    recent/odd events the agenda publishes and vice-versa — the
    user-visible "proventos limitados"). B3 rows WIN on collision (they
    carry approved_on + remarks + the share-class detail); a DDM row is
    a duplicate when the type matches AND the ex-dates are within 5 days
    AND the per-share rates are within 2% (the sources follow slightly
    different date conventions — data com vs ex-date — and rounding).

    [v2.2.1.16] DDM rows carry their own ex_date (the agenda's own
    truth — data_ex IS it, no calendar resolution needed; data_com
    reads record_date when shipped).
    """
    try:
        from data_sources.ddm.dividends.catalog import connect as ddm_connect
    except Exception:
        return events
    try:
        conn = ddm_connect(read_only=True)
        rows = [dict(r) for r in conn.execute(
            "SELECT tipo, value, record_date, ex_date, payment_date "
            "FROM dividends WHERE ticker = ?", (tk,)).fetchall()]
        conn.close()
    except Exception:
        return events
    if not rows:
        return events

    for r in rows:
        type_pt, type_key = _DDM_TYPES.get(
            (r.get("tipo") or "").strip(),
            ((r.get("tipo") or "").strip().title() or "—", "outros"))
        rate = _num_or_none(r.get("value"))
        # [v2.2.2.4] F2 — NO record_date substitute for the ex-date: the
        # agenda's record_date IS the data-com (the model's own docstring
        # — the doc below kept the truth all along); a row that ships no
        # ex_date reads an honest None data_ex ("—" on every surface)
        # instead of wearing its com as its ex. The dedupe's 5-day
        # window guards both sides' dates now (the pay match alone
        # rides a None ex).
        # [v2.2.2.5] THE REVIEW'S TWO MERGE RESIDUES (claude P2 ×2):
        # (a) an agenda row that ships ONLY a record_date (announced,
        # nothing scheduled yet) hit `if not event_date: continue`
        # and VANISHED from Próximos — event_date falls back to the
        # com now (the future window's own anchor semantics);
        # (b) the dedupe never compared the COM anchors — a DDM row
        # without ex_date and with a different/missing pay_date could
        # duplicate the B3 row of the SAME com; near_date rides the
        # com pair too now.
        ex_date = _iso(r.get("ex_date"))
        data_com = _iso(r.get("record_date"))
        pay_date = _iso(r.get("payment_date"))
        event_date = ex_date or pay_date or data_com
        if not event_date or rate is None:
            continue
        dup = False
        for ev in events:
            if ev.get("type_key") != type_key:
                continue
            ev_ex = ev.get("ex_date") or ev.get("event_date") or ""
            # [v2.2.2.6] openai P2 — THE DISTINCT-EVENT GUARD: the com
            # anchor must never collapse two DIFFERENT DDM declarations.
            # When the candidate is itself a DDM row (this loop appends
            # DDM rows onto B3 rows + earlier DDM rows), a pair the two
            # DDM rows DISAGREE on — ex dates more than 5 days apart, or
            # both owning pay dates that differ — reads as two distinct
            # declarations (two installments of one announcement, or
            # two filings), and this candidate is skipped: the com/
            # proximity bridges below belong to the B3-vs-DDM twins
            # (those two sources disagree on dates BY CONVENTION — the
            # v2.2.2.5 com-pair case; the same-convention rule must not
            # eat a same-source pair that disagrees with itself).
            if (ev.get("source") or "b3") == "ddm":
                if (ex_date and ev_ex
                        and abs(_days_between(ev_ex, ex_date)) > 5):
                    continue
                if (pay_date and ev.get("pay_date")
                        and ev.get("pay_date") != pay_date):
                    continue
            near_date = ((ex_date and abs(_days_between(ev_ex, ex_date)) <= 5)
                         or (data_com and ev_ex
                             and abs(_days_between(ev_ex, data_com)) <= 5)
                         or (pay_date and ev.get("pay_date") == pay_date))
            ev_rate = ev.get("rate")
            close_rate = (ev_rate is not None and
                          abs(ev_rate - rate) <= max(0.0005, abs(ev_rate) * 0.02))
            if near_date and (close_rate or ev_rate is None or rate == 0):
                # [v2.1.14] openai P1 1.4 — ENRICH, don't discard: the
                # B3 twin carries NO rate (ev_rate is None) while the DDM
                # row HAS one — "B3 wins" used to drop BOTH. The B3 row
                # keeps its approved_on / remarks / share-class detail
                # and GAINS the DDM rate (+ its yield-at-ex, recomputed
                # on the same price map).
                if ev_rate is None and rate is not None and rate != 0:
                    ev["rate"] = rate
                    ev["rate_adj"] = _split_adjusted_rate(
                        tk, ev.get("ex_date") or ev.get("event_date"), rate)
                    if dates and ex_date:
                        px = _last_close_before(dates, closes, ex_date)
                        if px is not None and px > 0:
                            ev["yield_ex"] = rate / px
                    rem = (ev.get("remarks") or "").strip()
                    if "Dados de Mercado" not in rem:
                        ev["remarks"] = (
                            (rem + " · " if rem else "")
                            + "valor por ação: Dados de Mercado (agenda)")
                dup = True
                break
        if dup:
            continue
        yield_ex = None
        if dates and ex_date:
            px = _last_close_before(dates, closes, ex_date)
            if px is not None and px > 0:
                yield_ex = rate / px
        # DDM events: data_ex is the agenda's OWN ex_date (the source
        # truth — None when the agenda ships none, never the com);
        # data_com is record_date when the agenda ships one.
        events.append({
            "data_com": data_com,
            "data_ex": ex_date,
            "pagamento": pay_date,
            "approved_on": "",
            "type_key": type_key,
            "rate": rate,
            "rate_adj": _split_adjusted_rate(tk, data_com or ex_date, rate),
            "jcp_gross": bool(type_key == "jcp"),
            "share_class": _ticker_share_class(tk),
            "unit_composed": False,
            "source": "ddm",
            "ex_date": ex_date,
            "pay_date": pay_date,
            "event_date": event_date,
            "year": int(event_date[:4]) if event_date[:4].isdigit() else None,
            "type": type_pt,
            "yield_ex": yield_ex,
            "related_to": "",
            "remarks": "fonte: Dados de Mercado (agenda)",
            "classes": 1,
            "future": bool(pay_date and pay_date > today_iso),
        })
    return events


# [v2.2.1.16] Module-level merged-events memo — dividends_periods iterates
# every event date x dividends_at, so the canonical build (2-3 SQL reads)
# must not run per point. 60s TTL, same convention as the webui services.
# [v2.2.0.10] THE RESOLVED DATA ROOT JOINS THE KEY (the v2.2.0.9
# root-isolation contract): the merged events read the root's own
# b3-dividends/ddm-dividends DBs, so a data-root switch mid-process
# must never be answered by the previous root's memoized events.
_EVENTS_TTL = 60.0
_events_memo: dict[tuple[str, str], tuple[float, list[dict]]] = {}


def _merged_events(ticker: str) -> list[dict]:
    """The canonical events (memoized 60s, root-keyed) — the DPA ground
    truth, the SAME pipeline proventos.py's _fetch_events rides."""
    tk = ticker.strip().upper()
    key = (_data_root_key(), tk)
    hit = _events_memo.get(key)
    now = _time.monotonic()
    if hit and now - hit[0] < _EVENTS_TTL:
        return hit[1]
    events = build_canonical_events(tk)
    events = [e for e in events if e.get("event_date")]
    events.sort(key=lambda e: e["event_date"])
    _events_memo[key] = (now, events)
    return events


def _sum_dividends_in_window(ticker: str, date_to: str, days: int = 365) -> float:
    """[v2.2.1.16] THE DOCUMENTED TTM BASIS (the module docstring's ONE
    source): ex-date-anchored (data_com in [date_to - days, date_to]),
    INCOME ONLY (restituição out) and split-adjusted BOUNDED at
    ``date_to`` (the current-share basis of that date)."""
    try:
        date_to_dt = datetime.strptime(date_to, "%Y-%m-%d")
    except (ValueError, TypeError):
        return 0.0
    cutoff = (date_to_dt - timedelta(days=days)).strftime("%Y-%m-%d")
    total = 0.0
    for ev in _merged_events(ticker):
        if ev.get("type_key") == "rest":
            continue                    # income only — restituição is OUT
        ex = (ev.get("ex_date") or "")[:10]
        if not ex or not (cutoff <= ex <= date_to):
            continue                    # the window demands a real ex anchor
        rate = ev.get("rate")
        if rate is None:
            continue
        total += _split_adjusted_rate(ticker, ex, rate, as_of=date_to) or 0.0
    return total


def _get_all_event_dates(ticker: str) -> list[str]:
    """All distinct event ANCHOR dates (the ex_date field — B3's data
    com / DDM's ex), oldest-first. The DPA step function changes on
    these dates (an event without an anchor never enters the window and
    never moves the TTM)."""
    seen: set[str] = set()
    dates: list[str] = []
    for ev in _merged_events(ticker):
        d = (ev.get("ex_date") or "")[:10]
        if d and d not in seen:
            seen.add(d)
            dates.append(d)
    return dates


@engine_cached
def dividends_at(ticker: str, date: str) -> float | None:
    """Get trailing twelve months dividends per share ending at or before date.

    DPA_TTM = Σ split_adjusted(rate) WHERE data_com (ex_date) BETWEEN
    date-365 AND date, INCOME ONLY — the documented basis (the module
    docstring's DPA TTM BASIS block is the ONE source; the Proventos
    tab's 12M card reads the same window with date = today).

    Args:
        ticker: B3 ticker (PETR4).
        date: YYYY-MM-DD.

    Returns:
        DPA TTM in BRL per share (on the share basis of `date`), or None
        if no dividends data. Returns 0.0 if the company pays no
        dividends (different from None which means "no data available").
    """
    total = _sum_dividends_in_window(ticker, date, days=365)
    if total == 0.0:
        # Distinguish "no data" from "company pays no dividends"
        event_dates = _get_all_event_dates(ticker)
        if not event_dates:
            return None  # No data at all
        # Check if there are any dividends BEFORE this date (company exists in DB)
        dates_before = [d for d in event_dates if d <= date]
        if not dates_before:
            return None  # No dividends before this date — can't compute TTM
        return 0.0  # Company exists but paid nothing in the window
    return total


@engine_cached
def dividends_periods(ticker: str) -> list[dict]:
    """Get all DPA TTM periods for a ticker.

    Returns: [{"date": "2024-06-30", "dpa": 1.85}, ...] sorted oldest-first.
    Each entry represents a point where DPA changed (a new dividend's
    anchor crossed into the trailing window). Between event dates, DPA
    is constant.

    Useful for building step-function DPA overlays on price charts.
    """
    event_dates = _get_all_event_dates(ticker)
    if not event_dates:
        return []

    periods = []
    for date in event_dates:
        dpa = dividends_at(ticker, date)
        if dpa is not None:
            periods.append({"date": date, "dpa": dpa})

    return periods


# ── Register with the engine registry ────────────────────────────────────────

from skills.cvm.calculations._registry import EngineSpec, register_engine  # noqa: E402

register_engine(EngineSpec(
    name="dividends",
    quantity="dpa",
    at_fn=dividends_at,
    periods_fn=dividends_periods,
    source="B3 cash_dividends (share-class corrected, UNIT ON+PN combine) ∪ DDM dividends agenda — the canonical proventos event model; DPA TTM = data-com-anchored 12M income-only split-adjusted window",
    category="market",
))
