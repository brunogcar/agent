"""webui/services/tickers.py — Ticker page data service (DDM/B3, EOD only).

[v2.2.1.14] The file's header dates its LAST round (the repo's own
rule). The round's change (openai's review on v2.2.1.13): the Extra
catalog COUNTS are NULL-SAFE — each bucket counts COUNT(*) over
SELECT DISTINCT <the table's own grouped columns> (the old
COUNT(DISTINCT CASE … THEN col||'|'||col END) dropped every composite
with a NULL SgmtNm/MktNm from the badge while the table's GROUP BY
kept its row — the badge could undercount the table it opens; SELECT
DISTINCT and GROUP BY share the NULLs-equal-NULLs semantics, so the
badge == the table BY CONSTRUCTION), and the predicates ride the
listing's own bare-LIKE forms with the listing's join rule (OR only
when both category and segment ride).

[v2.2.1.13] The deepseek round (on v2.2.1.12): the Extra catalog
COUNTS scan pushes INTO SQLite (five count columns in ONE pass), the
empty-signature state memoizes too (a missing instruments DB never
re-pays the failing PRAGMA/SELECT per src-sub load), the bucket
PREDICATES ride the ONE vocabulary the table's own listing reads
(extra.py's _EXTRA_BUCKETS; badge/table drift is structurally gone),
and the counts memo owns the snapshot memo's prune cap (never
unbounded across roots).

[v2.2.1.12] The round before: the Extra catalog COUNTS are
category-deterministic (openai 2 — the grouping includes SctyCtgyNm,
each bucket counts the SET of composites its rows satisfy) and
MEMOIZED on the instruments DB's (mtime, size) signature (openai 5 +
deepseek 3); every termo/after-hours session key normalizes
substr(RptDt,1,10) at the SOURCE (openai 3 — a mixed-representation
pregão keeps ONE session on the badge, the table and the chart); and
the market termo dedups through the ONE shared _termo_rank +
_keep_ranked pair (openai 6 — never a third drift-prone copy). The
[v2.2.0.13] note (deepseek 3): the listing row's trades/volume reads
keep None in BOTH the display ("—") and the RAW sort field (the
null-last client comparator finally sees the None).

[v2.2.0.9] The 🏷️ Ticker main tab (the user's ask: "a new Main tab
'Ticker'. Inside: sub-tabs Ações, BDR, ETF and FII… Each category has
its KPI 🃏 Rankings from the painel as a grid… Below: rows and columns
listing their companies… Last sub-tab: search — options MktNm
(Mercado), SctyCtgyNm (Categoria), SgmtNm (Segmento B3); results can
be more than just companies — it basically searches Instruments.db").
The tab is the Painel's ranking cards PROMOTED to a page of their own
+ the complete per-category listing + the B3 instruments catalog's
search — the painel's four families (negócios / volumes / altas /
baixas) × this page's four categories (Ações / BDR / ETF / FII).

THE NO-LIVE CONTRACT (the user's explicit rule: "quote (NOT live — do
not stress yahoo/trademap; the list will have hundreds"): every row
ships ``live: False`` / ``stale: False`` — the close and the variação
are the COTAHIST EOD of the last synced pregão, NEVER the b3_quotes
overlay the Painel rides. A page with ~340 Ações + ~736 BDRs + ~234
ETFs + ~317 FIIs listed rows would hammer the live chain once per
symbol; the honest EOD read keeps the page instant and the chain
quiet. The payload says so in ``note``.

Ranking semantics — the SAME rules the Painel's _ranking_cards()
enforces (webui/services/home.py, one semantic per market concept):
  - Universe slices: ações = bdi_code 2, ETF = 14, FII = 12, BDR =
    the shared is_bdr ticker predicate (suffix 34/35/36 — the
    no-forked-predicates rule).
  - Altas/Baixas: liquidity-gated (trade_count >= 100 — an illiquid
    one-lot print would own any instrument's ranking), ranked by
    variation_pct (close vs previous session).
  - Negócios: by trade_count. Volumes: by the session's financial
    volume (quantidade × preço) — neither gated.
  - Row shape: the Painel's standardized ranking row (ticker · extra ·
    price-pill · %), minus the live flags (always False here).

The listing: every category symbol, volume-desc, {ticker, nome,
close, variação, volume} — hundreds of rows is fine (one JSON, no
live quotes to fetch per row).

The 🔍 Busca subtab reads memory_db/b3/instruments.db (the
b3-api-instruments source — InstrumentsConsolidated, 52 CSV columns).
The table's columns are DYNAMIC (a partial/options-focused sync
carries 10 columns, the full one 52 — ISIN may or may not exist), so
every read PRAGMA-checks the column set first and degrades to the
available subset (data_sources/b3/api/query_engine.py's own
convention). filters() feeds the three dropdowns (MktNm /
SctyCtgyNm / SgmtNm — SELECT DISTINCT); search() is the AND-composed
query (q → TckrSymb/CrpnNm LIKE, the dropdowns → exact match) with
LIKE wildcards escaped (the company search's own hardening).

Degradation: cotahist missing (or its DB corrupt — the v2.2.0.10
never-raise sweep) → the four cards carry the Painel's own
_COTAHIST_ERR wording, the listing empties; instruments.db missing →
filters() answers the empty sets + the PT-BR note, search() answers
{"status": "not_synced"} naming the source; a corrupt instruments.db
answers the note/error shapes (never a raise — an
sqlite3.OperationalError used to 500 the route). NEVER raises — every
miss is a payload.
"""
from __future__ import annotations

import time
from typing import Any

# ── the skill's data layer (single source of truth — same queries the
#    static dashboards / the Painel run; no SQL duplication) ─────────────────
from data_sources.b3.cotahist.query_engine import market_snapshot as _market_snapshot
# [v2.2.0.9] the instruments catalog's own connect (mode=ro, raises
# FileNotFoundError when the DB is missing — the preflight contract).
from data_sources.b3.api.catalog import connect as _instruments_connect
# The shared BDR predicate (suffix 34/35/36) — home.py's own rule: ONE
# definition of the BDR cut, never a forked twin.
from skills.ddm.dividends.helpers import is_bdr as _is_bdr
# [v2.2.0.10] the B3 instrument VOCABULARY palette (the user's ask:
# the Busca dropdowns + result cells wear the same scheme the
# company page's Instrumento B3 pills ride — skills/_colors/vocab.py,
# ONE home, the anti-drift rule).
from skills._colors.vocab import (
    # [v2.2.1.2] THE CALM VARIANT — an ISIN paints only when its type
    # code is known (the whole-ISIN hash painted a random rainbow on
    # every extra family — the user's "strange" report).
    isin_type_color_known as _isin_color,
    mkt_name_color as _mkt_color,
    scty_ctgy_color as _ctgy_color,
    sgmt_name_color as _sgmt_color,
    ticker_suffix_color_known as _suffix_color,
    # [v2.2.1.9] THE FAMILY HUES — one color per Extra family (the
    # user's per-sub rules: futures = the month-shade ramp of orange,
    # receipts/rights/warrants/block = the family hue with the F
    # variant surpassing the odd-lot rule, termo = the T hue).
    family_ticker_color as _family_color,
)

# ── formatting (the ONE homes: ports for the compact BRL/int, _fmt for
#    the 2-decimal BRL — the no-forked-numerics rule) ────────────────────────
from webui.ports import fmt_brl, fmt_num
from webui.services._fmt import brl2 as _brl2, fmt_date as _fmt_date
# [v2.2.1.4] the 2-decimal/int BRL formatter for the source-DB Extra
# subs' *_br strings (the same home the payload convention rides).
from webui.services._fmt import fmt_num as _fmt_num
# [v2.2.0.12] the SHARED price color-scheme builder (the user's ask:
# "apply price color scheme to Cotação") — the same 26-range palette
# contract every other main price rides (home.py's own import precedent;
# ONE definition, no forked colors).
from webui.adapters.contract import price_pill as _pill

# Same wording as the Painel's cards (home.py) — one message per source.
_COTAHIST_ERR = ("Cotações do pregão indisponíveis — sincronize a fonte "
                 "cotahist (B3 — COTAHIST) na página Sincronização.")
# The instruments twin (the Sincronização page's own source label).
_INSTRUMENTS_ERR = ("Instrumentos não sincronizados — rode a fonte "
                    "b3-api-instruments (B3 API — instrumentos) na página "
                    "Sincronização.")

# The categories: acoes/bdr/etf/fii (URL slug = internal id — nav.py's
# TICKER_FAMILIES is the one home). BDR has no bdi cut (34/35/36 ride
# the ticker suffix predicate — home.py's own universe rule).
_CATEGORIES: dict[str, dict[str, Any]] = {
    "acoes": {"label": "Ações", "bdi": 2},
    "bdr":   {"label": "BDR",   "bdi": None},
    "etf":   {"label": "ETF",   "bdi": 14},
    "fii":   {"label": "FII",   "bdi": 12},
}

# The Painel's own liquidity gate (home.py _MIN_TRADES) for the altas/
# baixas rankings — an illiquid one-lot print would own any category's
# movers; negócios/volumes never had a gate and keep it that way.
_MIN_TRADES = 100

# Top N per ranking card (the Painel's grid rows).
_TOP = 10

# The four ranking cards, canonical order (gainers, losers, activity,
# money — the user's own listing).
_CARDS: list[tuple[str, str]] = [
    ("altas", "Maiores Altas"),
    ("baixas", "Maiores Baixas"),
    ("negocios", "Mais Negócios"),
    ("volumes", "Maiores Volumes (R$)"),
]

# The EOD note — the no-live contract, said in the payload itself.
_EOD_NOTE = ("Cotações do último pregão (EOD) — sem cotações ao vivo "
             "nesta página.")

# [v2.2.0.9] The instance memo's TTL (seconds) — the section payload
# only changes when a sync runs; four category panes share ONE snapshot
# read per window (market_snapshot() walks the last sessions' CTE, so a
# per-request rebuild would 4× the same walk for one page load).
_SECTION_TTL = 30.0


def _data_root_key() -> str:
    """The resolved data root as a memo-signature component — the
    v2.2.0.9 root-isolation sweep's contract (a WEBUI_DATA_ROOT switch
    mid-process must never serve the PREVIOUS root's payload; the same
    key home.py's Painel memo carries)."""
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


def _signed_pct(v: float | None) -> str | None:
    """11.31 → '+11,31%'; -0.45 → '-0,45%'; None → None (the client
    shows '—') — home.py's own signed-percent shape, verbatim."""
    if v is None:
        return None
    body = fmt_num(abs(v), decimals=2)
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return f"{sign}{body}%"


def _like_escape(q: str) -> str:
    r"""Escape LIKE wildcards so a literal '%', '_' or '\' in the query
    can't match every row (ESCAPE '\' declares the escape character —
    the company search's own hardening, webui/services/company.py)."""
    return (q.replace("\\", "\\\\")
             .replace("%", "\\%")
             .replace("_", "\\_"))


class TickersService:
    """🏷️ Ticker page — 4 category sections + the instruments search."""

    def __init__(self) -> None:
        # {(category, data_root): (monotonic_ts, payload)} — an INSTANCE
        # memo (the registry's singleton shares it across requests), never
        # a module-level cache; the root key is the v2.2.0.9 review rule.
        # No lock: the worst race is two threads computing the same
        # idempotent payload once each (dict ops are GIL-atomic).
        self._section_memo: dict[tuple[str, str], tuple[float, dict]] = {}
        # [v2.2.0.10] fix b — THE SHARED SNAPSHOT MEMO — {data_root:
        # (monotonic_ts, snapshot)}: market_snapshot() walks the last
        # sessions' CTE ONCE per (root, TTL window) and the FOUR
        # category panes share that one read (the section memo is
        # keyed (category, root), so the per-category memo alone made 4
        # categories = 4 identical snapshot walks per page load). The
        # per-category payload memo stays — only the EXPENSIVE read is
        # shared. A DEGRADED snapshot is never stored (fix c — a sync
        # that fixes the DB shows up on the next request, never after a
        # full TTL); past _SNAP_MEMO_MAX_ROOTS the OLDEST entries drop.
        self._snap_memo: dict[str, tuple[float, dict]] = {}
        # [v2.2.1.12] THE CATALOG-COUNTS MEMO (openai 5 + deepseek 3 on
        # v2.2.1.11) — {data_root: (sig, counts)}: the five Extra badge
        # counts are a FULL instruments GROUP BY (~169k rows), and
        # EVERY src-sub load (termo · after_hours) ran it again; the
        # memo keys the instruments DB's own (mtime, size) signature —
        # a sync that replaces the DB busts it, anything else reuses
        # the pass.
        self._counts_memo: dict[str, tuple[tuple, dict[str, int]]] = {}

    # [v2.2.0.10] the shared snapshot memo's prune cap — one root per
    # running WebUI in production, but the tests swap roots per test:
    # past this many roots the oldest entries drop, so the memo can
    # never grow unbounded in a long-lived process.
    _SNAP_MEMO_MAX_ROOTS = 8

    def _shared_snapshot(self, root: str) -> dict[str, Any]:
        """[v2.2.0.10] fix b — market_snapshot() read ONCE per (root,
        _SECTION_TTL): the ONE walk the four category panes share.

        Never raises (fix a): a walk that RAISES (a corrupt or
        partially-replaced DB answers sqlite3.OperationalError on the
        PRAGMA/SELECT) degrades to the error-cards pane — the same
        never-raise contract filters()/search() carry, closed at the
        snapshot read too.
        """
        now = time.monotonic()
        hit = self._snap_memo.get(root)
        if hit and now - hit[0] < _SECTION_TTL:
            return hit[1]
        try:
            snap = _market_snapshot()
        except Exception:
            # [v2.2.0.10] fix a — the never-raise guard: any snapshot
            # miss (corrupt DB, read error) degrades to the caller's
            # error cards — the page renders its boxes, never a 500.
            snap = {}
        if snap.get("status") != "ok":
            # [v2.2.0.10] fix c — a DEGRADED snapshot is never
            # memoized: a sync that fixes the DB shows up on the very
            # next request (a full-TTL cached degradation would pin the
            # error pane for the whole 30s window).
            return snap
        # [v2.2.0.10] fix d — the ROOT VERIFY closes the read end of the
        # TOCTOU window: the walk ran under whatever the catalog chain
        # resolved mid-flight; if the root moved DURING the walk, the
        # snapshot does not belong to the CAPTURED root this memo keys
        # on — answer it, but never store it.
        if _data_root_key() != root:
            return snap
        self._snap_memo[root] = (now, snap)
        if len(self._snap_memo) > self._SNAP_MEMO_MAX_ROOTS:
            # [v2.2.0.10] the prune — the oldest roots drop first.
            for old_root in sorted(
                    self._snap_memo,
                    key=lambda k: self._snap_memo[k][0]
            )[:len(self._snap_memo) - self._SNAP_MEMO_MAX_ROOTS]:
                self._snap_memo.pop(old_root, None)
        return snap

    # ── category section (Ações / BDR / ETF / FII) ──────────────────────────
    def section(self, category: str) -> dict[str, Any]:
        """One category's whole pane payload: the four ranking cards +
        the complete listing (volume-desc) + the EOD session.

        Calls market_snapshot() ONCE per (category, TTL window); a
        degraded snapshot (missing/empty cotahist) still answers
        ``{"status": "ok", ...}`` with the four error cards + an empty
        listing — the page renders its boxes, each card names its own
        missing source (the Painel's own degraded shape).
        """
        cat = _CATEGORIES.get((category or "").strip().lower())
        if cat is None:
            # never raises — an unknown category is the route's 404, but
            # a direct caller gets the canonical error payload.
            return {"status": "error",
                    "error": f"Categoria desconhecida: {category!r}."}
        category = (category or "").strip().lower()

        root = _data_root_key()
        memo = self._section_memo.get((category, root))
        now = time.monotonic()
        if memo and (now - memo[0]) < _SECTION_TTL:
            return memo[1]

        # [v2.2.0.10] fix d — THE ROOT IS PINNED FOR THE WHOLE BUILD: it
        # is captured ONCE (the memo key above) and passed INTO the
        # build (the shared snapshot read keys on the CAPTURED root,
        # never its own re-resolution — the TOCTOU window where the
        # snapshot answered a DIFFERENT root's DB than the memo key
        # claims is closed at the read end)...
        payload, snapshot_ok = self._build_section(category, cat, root)
        # ...and re-verified BEFORE the memo store: if the root moved
        # mid-build the payload is still answered, but never memoized
        # (a later reader under the NEW root must not be served the OLD
        # root's cached pane). fix c rides the same gate — a degraded
        # snapshot is never stored for the section either.
        if snapshot_ok and _data_root_key() == root:
            self._section_memo[(category, root)] = (now, payload)
        return payload

    def _build_section(self, category: str, cat: dict[str, Any],
                       root: str = "") -> tuple[dict[str, Any], bool]:
        """Build one pane from the SHARED snapshot read (fix b). Returns
        (payload, snapshot_ok) — the ok flag tells section() whether the
        walk was healthy (a degraded pane is answered but never
        memoized — fix c; see section's verify-gate).
        """
        # [v2.2.0.10] fix b — the SHARED read: all four categories ride
        # the ONE (root, TTL) snapshot the memo serves (fix a's guard
        # lives in _shared_snapshot — the walk itself never raises).
        snap = self._shared_snapshot(root)
        if snap.get("status") != "ok":
            # Degraded pane — the boxes render, each card names its own
            # missing source (home.py's _ranking_cards convention: the
            # error rides the CARD, never the whole page).
            return ({
                "status": "ok", "category": category,
                "label": cat["label"], "session": None,
                "cards": [{"id": cid, "title": title, "subtitle": "",
                           "error": _COTAHIST_ERR, "rows": []}
                          for cid, title in _CARDS],
                "listing": {"rows": [], "total": 0},
                "note": _EOD_NOTE,
            }, False)

        session_date = snap.get("session_date", "") or ""
        session = _fmt_date(session_date) or "-"
        subtitle = f"Pregão de {session}"

        # The universe slice — home.py's own rule (bdi 2/12/14; BDR by
        # the shared suffix predicate).
        symbols = snap.get("symbols", [])
        if cat["bdi"] is None:            # BDR — the suffix cut
            universe = [s for s in symbols if _is_bdr(s["ticker"])]
        else:                              # acoes/etf/fii — the bdi cut
            universe = [s for s in symbols
                        if s.get("bdi_code") == cat["bdi"]]

        def row(s: dict[str, Any],
                extra: dict[str, Any] | None = None) -> dict[str, Any]:
            # The Painel's standardized ranking row (ticker · extra ·
            # price · %) — with the LIVE flags pinned False (the
            # page's no-live contract; the client never badges here).
            # [v2.2.0.12] TWO reads join every ranking row: the PRICE
            # PILL (the user's ask: "apply price color scheme to
            # Cotação" — the same {pill, text, range} object the
            # Painel's ranking rows carry, the client's homePricePill
            # twin) and the NEGÓCIOS count in the extra slot for the
            # altas/baixas cards too (the user's ask: "Maiores Altas —
            # after name add Negócios" — every card's row answers "how
            # busy was this paper" at a glance).
            if extra is None:
                extra = {"label": "negócios",
                         "text": fmt_num(s["trade_count"], decimals=0)}
            return {
                "ticker": s["ticker"],
                "name": s["name"],
                "value": _brl2(s.get("close")),
                "price": _pill(s.get("close")),   # the color-scheme pill
                "variation": _signed_pct(s.get("variation_pct")),
                "extra": extra,
                "live": False,
                "stale": False,
            }

        # Altas/Baixas — the >= 100-trades liquidity gate (home.py).
        # [v2.2.0.13] a None trade_count (a partial sync's missing
        # column) fails the gate — never a TypeError mid-render.
        liquid = [s for s in universe
                  if s.get("variation_pct") is not None
                  and (s.get("trade_count") or 0) >= _MIN_TRADES]
        gainers = sorted(liquid,
                         key=lambda s: -s["variation_pct"])[:_TOP]
        losers = sorted(liquid,
                        key=lambda s: s["variation_pct"])[:_TOP]
        # Negócios — by trade_count (ungated, the Painel's rule); a
        # None trade_count sorts LAST (the None-coalescing key).
        by_trades = sorted(universe,
                           key=lambda s: -((s.get("trade_count") or 0)
                                           if s.get("trade_count") is not
                                           None else -1))[:_TOP]
        # Volumes — the session's financial volume (ungated).
        by_volume = sorted(universe,
                           key=lambda s: -(s.get("volume") or 0.0))[:_TOP]

        rows_by_id: dict[str, list[dict[str, Any]]] = {
            "altas": [row(s) for s in gainers],
            "baixas": [row(s) for s in losers],
            "negocios": [row(s, {"label": "negócios",
                                 # [v2.2.0.13] the None twin (deepseek
                                 # 2): a MISSING trade_count reads
                                 # "—", never a fabricated "0".
                                 "text": "—"
                                 if s.get("trade_count") is None
                                 else fmt_num(s["trade_count"],
                                              decimals=0)})
                         for s in by_trades],
            "volumes": [row(s, {"label": "volume",
                                # [v2.2.0.10] fix e — a NULL volume
                                # is a MISSING read, not R$ 0,00 (a
                                # session the paper never traded);
                                # the raw numeric stays 0.0 for the
                                # sort, the TEXT says “—”.
                                "text": "—" if s.get("volume") is None
                                else fmt_brl(s["volume"])})
                        for s in by_volume],
        }
        cards = [{"id": cid, "title": title, "subtitle": subtitle,
                  "error": None, "rows": rows_by_id[cid]}
                 for cid, title in _CARDS]

        # The listing — EVERY category symbol, volume-desc, the EOD
        # reads only (hundreds of rows is fine: one JSON, no live chain).
        # [v2.2.0.9] Each row also carries the RAW numerics (close /
        # variation_pct / volume) alongside the pt-BR formatted strings —
        # the page's client-side sort/filter (app.js initTickerPage)
        # orders by VALUE, never by the formatted string ("9,99" would
        # sort above "10,00" under a string compare). None stays None;
        # the client sorts nulls last (the val-table's own convention).
        listing_rows = [
            {
                "ticker": s["ticker"],
                "name": s["name"],
                "close_br": _brl2(s.get("close")),
                "variation_br": _signed_pct(s.get("variation_pct")),
                # [v2.2.0.10] fix e — a NULL volume formats as “—” (the
                # old `or 0.0` fabricated “R$ 0,00” for a paper the
                # session never traded); the RAW numeric keeps the 0.0
                # so the client's numeric sort still orders it last.
                "volume_br": "—" if s.get("volume") is None
                             else fmt_brl(s["volume"]),
                # [v2.2.0.12] the NEGÓCIOS twin rides every listing row
                # too (the user's ask: "add to listagem completa,
                # columns after name — Negócios and Volumes (R$)"), and
                # the Cotação cell wears the SHARED price pill (the
                # user's ask: "apply price color scheme to Cotação").
                # [v2.2.0.13] deepseek 2 (the v2.2.0.12 review) — the
                # NULL ASYMMETRY IS GONE: a None trade_count formats as
                # “—” (the volume line's own v2.2.0.10 fix, mirrored —
                # a MISSING column never reads as a fabricated “0”),
                # and BOTH raw numerics keep None (openai's follow-up:
                # the client's null-last comparator never saw the None
                # the backend zeroed — an ascending sort put the
                # missing rows FIRST).
                "trades_br": "—" if s.get("trade_count") is None
                             else fmt_num(s["trade_count"], decimals=0),
                "price": _pill(s.get("close")),
                "close": s.get("close"),
                "variation_pct": s.get("variation_pct"),
                "volume": s.get("volume"),
                "trades": s.get("trade_count"),
            }
            for s in sorted(universe,
                            key=lambda s: -((s.get("volume") or 0.0)))
        ]

        return ({
            "status": "ok", "category": category,
            "label": cat["label"],
            "session": session_date or None,
            "cards": cards,
            "listing": {"rows": listing_rows, "total": len(listing_rows)},
            "note": _EOD_NOTE,
        }, True)   # [v2.2.0.10] snapshot_ok — section() memoizes

    # ── [v2.2.1.0] the Extra family (the non-common instruments) ─────────
    _EXTRA_SUBS: dict[str, dict[str, Any]] = {
        "stock_futures": {"label": "📈 Stock Future", "ctgy": "STOCK FUTURE",
                          "sgmt": None},
        "receipts": {"label": "🧾 Receipts", "ctgy": "RECEIPT", "sgmt": None},
        "rights": {"label": "⚖️ Rights", "ctgy": "RIGHT", "sgmt": None},
        "warrants": {"label": "🎟️ Warrants", "ctgy": "WARRANT", "sgmt": None},
        "block_trading": {"label": "🧊 Block Trading", "ctgy": "BLOCK",
                          "sgmt": "BLOCK"},
        # [WebUI v2.2.1.4] THE USER'S ASK ("you didnt add after and term
        # like the other extras") — the two v2.2.1.3 company-Extra reads
        # join the Tickers Extra family: 🧮 Termo (derivatives.db —
        # EQUITY FORWARD open positions, market-wide) and 🌙 After Hours
        # (after_hours.db — the post-market session's prints). These do
        # NOT live in the instruments catalog (a PETR4T symbol never
        # rides InstrumentsConsolidated), so they carry a "src" marker
        # and route to their own dedicated readers below.
        "termo": {"label": "🧮 Termo", "ctgy": None, "sgmt": None,
                  "src": "derivatives"},
        "after_hours": {"label": "🌙 After Hours", "ctgy": None, "sgmt": None,
                        "src": "after_hours"},
    }

    def _extra_catalog_counts(self, conn: Any) -> dict[str, int]:
        """[v2.2.1.11] THE FIVE CATALOG COUNTS — ONE shared pass
        (openai's dedup review twin + the user's report: "isnt
        displaying the correct number of entries after the tab name,
        its not 0 on those"). The badge must agree with the table the
        pill opens: the SAME composite GROUP BY (TckrSymb, SgmtNm,
        MktNm — a ticker listed in two segments keeps BOTH honest
        listings) and the SAME five-bucket classification both the
        catalog branch and the source-DB branch (🧮 Termo · 🌙 After
        Hours) read, so the pill bar never paints 0 on a sub that
        owns rows.

        [v2.2.1.12] openai 2 — THE CATEGORY-DETERMINISTIC READ: the
        old pass SELECTed SctyCtgyNm over a GROUP BY that did NOT
        include it, so SQLite answered an ARBITRARY category among a
        composite's duplicate snapshots (a RIGHT row whose other
        snapshot carries WARRANT answered whichever SQLite picked —
        the badge and the table could disagree). The grouping now
        includes the category: every DISTINCT (composite, category)
        pair is its own deterministic row, each bucket counts the
        SET of composite keys any of its rows satisfy — exactly what
        the table's WHERE-predicate listing shows.

        [v2.2.1.12] openai 5 + deepseek 3 — THE MEMO: the counts are a
        full ~169k-row catalog GROUP BY, and EVERY src-sub load
        (🧮 Termo · 🌙 After Hours) re-ran it; the pass is memoized on
        the instruments DB's own (mtime, size) signature — a sync that
        replaces the DB busts the memo, every other load reuses it.

        [v2.2.1.13] THE DEEPSEEK ROUND (on v2.2.1.12): ① the
        empty-signature state (a missing/unstat-able instruments DB)
        memoizes TOO — the fail-open zeros never re-pay the failing
        PRAGMA/SELECT per src-sub load (a DB that appears later
        carries a real (mtime, size) and busts it); ② the scan pushed
        INTO SQLite — five COUNT(DISTINCT composite) CASE columns
        answer in ONE pass over the raw table (the old read fetched
        every grouped row and Python-filtered ~169k of them — the
        memo covers the steady state, the first load after a sync paid
        the whole fetch); ③ the bucket PREDICATES ride the ONE
        vocabulary the table's own listing reads (extra.py's
        _EXTRA_BUCKETS — import-at-call, the lazy pattern this module
        already rides) — the badge and the listing can never drift;
        ④ the memo owns the snapshot memo's own prune cap (roots are
        one in production, one per test in the suite — never
        unbounded).
        """
        # only the FIVE catalog subs — the two source-DB counts
        # (termo · after_hours) are answered by their own DBs
        # (_extra_src_counts) and must survive this update.
        counts = {k: 0 for k in self._EXTRA_SUBS
                  if not self._EXTRA_SUBS[k].get("src")}
        root = _data_root_key()
        sig: tuple = ()
        try:
            from data_sources.b3.api.catalog import db_path
            import os as _os
            _p = db_path("instruments")
            sig = (_os.path.getmtime(_p), _os.path.getsize(_p))
        except Exception:
            sig = ()
        hit = self._counts_memo.get(root)
        # [v2.2.1.13] deepseek 2 — the empty signature IS a state: the
        # match rides the comparison alone (no `and sig`), so a missing
        # catalog memoizes its zeros instead of re-running the failing
        # pass on every src-sub load.
        if hit is not None and hit[0] == sig:
            return dict(hit[1])
        ok = False
        try:
            avail = {r[1] for r in conn.execute(
                "PRAGMA table_info(instruments)").fetchall()}
            grp_cols = [c for c in ("TckrSymb", "SgmtNm", "MktNm")
                        if c in avail] or ["TckrSymb"]
            # [v2.2.1.14] openai 3 — NULL-SAFE GROUPED SUBQUERIES: the old
            # pass counted COUNT(DISTINCT CASE WHEN … THEN
            # TckrSymb || '|' || SgmtNm || '|' || MktNm END) — the '||'
            # concatenation is SQL NULL whenever ANY grouped column is
            # NULL, so a row with a NULL SgmtNm/MktNm VANISHED from the
            # badge while the table's own GROUP BY kept its group (the
            # badge could undercount the table it opens). Each bucket now
            # counts COUNT(*) over SELECT DISTINCT <the same grouped
            # columns> — SELECT DISTINCT and GROUP BY share ONE NULL
            # semantics (NULLs equal NULLs), so the badge == the table's
            # row count BY CONSTRUCTION, NULL composites included.
            from webui.services.extra import _EXTRA_BUCKETS as _buckets
            bkt = {b["id"]: b for b in _buckets}
            has_ctgy = "SctyCtgyNm" in avail
            grp = ", ".join(grp_cols)
            # [v2.2.1.15] deepseek 3 — THE ONE-SCAN FORM: the v2.2.1.14
            # NULL-safe rewrite answered five SCALAR subqueries, each
            # its own scan+sort of the ~169k-row table (five full
            # passes on the first load after every sync — the memo
            # covers the steady state only). The five buckets now ride
            # ONE scan as COUNT(DISTINCT CASE WHEN <bucket predicate>
            # THEN <null-safe composite key> END): CASE's implicit ELSE
            # NULL drops the non-matching rows (COUNT skips NULLs).
            # [v2.2.1.16] openai 7 — THE COMPOSITE IS INJECTIVE now: the
            # v2.2.1.15 COALESCE(char(1)) || '|' || … encoding collapsed
            # two different tuples whenever a real value carried the
            # '|' separator, and a real char(1) value was indistinguishable
            # from the NULL sentinel (impossible in today's B3 vocabulary,
            # but the schema never promised it). Each field now rides a
            # TAG + ESCAPE encoding — 'N' for a NULL, 'S' + the value with
            # every '|' doubled — joined by single '|': the decoder is
            # deterministic (a '|' inside a value always arrives doubled;
            # a lone '|' is always the delimiter), so DISTINCT counts
            # exactly the distinct tuples and the badge == the table BY
            # CONSTRUCTION holds for EVERY vocabulary, B3's or not.
            ns_key = " || '|' || ".join(
                f"CASE WHEN {c} IS NULL THEN 'N' "
                f"ELSE 'S' || REPLACE({c}, '|', '||') END"
                for c in grp_cols)
            exprs: list[str] = []
            params: list[str] = []
            for k in counts:
                b = bkt.get(k)
                ctgy = str(b.get("ctgy_like") or "").strip().upper() \
                    if b is not None else ""
                sgmt = str(b.get("sgmt_like") or "").strip().upper() \
                    if b is not None else ""
                conds: list[str] = []
                # [v2.2.1.14] the predicates ride the table listing's OWN
                # forms (bare LIKE — SQLite's LIKE is ASCII-case-blind, so
                # the UPPER() twin matched the same rows; the join rule
                # mirrors the listing's: OR when BOTH ride, else AND).
                if ctgy and has_ctgy:
                    conds.append("SctyCtgyNm LIKE ?")
                    params.append(f"%{ctgy}%")
                if sgmt and "SgmtNm" in grp_cols:
                    conds.append("SgmtNm LIKE ?")
                    params.append(f"%{sgmt}%")
                if not conds:
                    exprs.append("0")
                    continue
                joined = (" OR ".join(conds) if (ctgy and sgmt)
                         else " AND ".join(conds))
                exprs.append(
                    "COUNT(DISTINCT CASE WHEN " + joined
                    + " THEN " + ns_key + " END)")
            row = conn.execute(
                "SELECT " + ", ".join(exprs) + " FROM instruments",
                params).fetchone()
            if row is not None:
                for _k, _v in zip(counts, row):
                    counts[_k] = int(_v or 0)
            ok = True
        except Exception:
            ok = False
        # only a SUCCEEDED pass memoizes (a transient lock/PRAGMA
        # failure answers its zeros without caching them under a
        # healthy signature — the next load retries).
        if ok:
            self._counts_memo[root] = (sig, dict(counts))
            # [v2.2.1.13] deepseek 9 — the snapshot memo's own prune
            # cap, mirrored: never unbounded across roots.
            if len(self._counts_memo) > 64:
                self._counts_memo = dict(
                    list(self._counts_memo.items())[-64:])
        return counts

    def extra_section(self, sub: str = "") -> dict[str, Any]:
        """[v2.2.1.0] The 🏷️ Ticker page's Extra family — one subtab per
        non-common category (the user's ask: "make an Extra subtab in
        🏷️Tickers just to show if any company has atm has STOCK FUTURE,
        RECEIPTS, RIGHTS, WARRANT and Block Trading create subtab for
        each and display relevant info for each").

        [v2.2.1.1] THE REAL-DATA PASS (the user's report: "got you real
        exemples from tickers and companies … some of the data seems
        doubled, some data missing"): the rows now ride the SAME
        shared reads the company Extra tab owns (webui/services/
        extra.py — one home): the deduplicated catalog (GROUP BY
        TckrSymb — the B3 instruments CSV is a full daily snapshot and
        the old counts read every instrument 2×/3×), the PROBED
        columns (ISIN · Asst · TradgStartDt · TradgEndDt — the user's
        own listing), the ativo-objeto with the Asst fallback (the
        futures carry their underlying there), the company-name
        fallback for the futures' empty CrpnNm, the trades.db daily
        market read (Último · Osc. % · Vol. R$) and the vocabulary
        color pills (Segmento · Mercado · ISIN). Custom payload — the
        pane's own renderer (initTickerPage's Extra pane), not the
        generic section contract.
        """
        from webui.services.extra import (
            _FUT_SHAPE, _iso2br, _money_br, _norm_root, _root_color,
            _trading_end, _trading_start, _trades_latest,
        )
        sub_id = sub if sub in self._EXTRA_SUBS else "stock_futures"
        meta = self._EXTRA_SUBS[sub_id]
        out: dict[str, Any] = {"status": "ok", "sub": sub_id,
                               "label": meta["label"], "rows": [],
                               "total": 0, "companies": 0, "shown": 0,
                               "counts": {k: 0 for k in self._EXTRA_SUBS}}
        # [WebUI v2.2.1.4] the SOURCE-DB subs (termo · after_hours) do
        # not need the instruments catalog to ANSWER — the counts come
        # from their own DBs, and a missing catalog just leaves the
        # Empresa column name-less (the rows still render). The catalog
        # subs keep the fail-closed not_synced read.
        # [v2.2.1.11] THE FIVE CATALOG COUNTS RIDE THE SRC SUBS TOO
        # (the user's report on /ticker/extra: "Stock Future 0 ·
        # Receipts 0 · Rights 0 …" while viewing 🧮 Termo) — the src
        # branch used to answer only its own two counts, so the five
        # catalog pills painted 0 on the very bar that owns them; ONE
        # shared pass now answers all seven (a missing catalog keeps
        # the fail-open 0 contract).
        if meta.get("src"):
            try:
                conn = _instruments_connect("instruments", read_only=True)
            except Exception:
                conn = None
            try:
                name_by_root: dict[str, str] = {}
                mains_by_root: dict[str, list[str]] = {}
                cls_vocab: dict[str, dict[str, str]] = {}
                # [v2.2.1.11] the SOURCE-DB counts answer FIRST and
                # ALWAYS (they never need the catalog — the user's
                # "🧮 Termo 0" twin of the five-zero report: a missing
                # catalog must not zero its own DB's badge); the five
                # catalog counts ride the shared pass only when the
                # catalog answers.
                out["counts"].update(self._extra_src_counts())
                if conn is not None:
                    out["counts"].update(
                        self._extra_catalog_counts(conn))
                    # [v2.2.1.5] openai 3.1 — the SHARED map builders (the
                    # early block used to re-inline a third copy of the
                    # name/mains logic; drift risk: one copy edited, the
                    # other stale — one vocabulary now).
                    name_by_root = self._extra_name_map(conn)
                    mains_by_root = self._extra_mains_map(conn)
                    # [v2.2.1.9] the CLASS VOCAB map — the termo table's
                    # Categoria/Mercado columns read each class symbol's
                    # own instruments row (PETR4T → PETR4's SctyCtgyNm/
                    # MktNm; a termo symbol never rides the catalog).
                    cls_vocab = self._extra_class_vocab(conn)
                if meta["src"] == "derivatives":
                    self._extra_termo_rows(out, name_by_root, mains_by_root,
                                           cls_vocab)
                else:
                    self._extra_after_hours_rows(out, name_by_root,
                                                mains_by_root)
                out["total"] = out["counts"].get(sub_id, 0) or len(
                    out["rows"])
                out["shown"] = len(out["rows"])
                out["companies"] = len(
                    {(r.get("name") or r.get("ticker"))
                     for r in out["rows"]})
                out["quoted"] = out["shown"]
                return out
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        try:
            conn = _instruments_connect("instruments", read_only=True)
        except FileNotFoundError:
            out["status"] = "not_synced"
            out["error"] = _INSTRUMENTS_ERR
            return out
        except Exception as e:
            out["status"] = "error"
            out["error"] = f"Instrumentos indisponíveis — {e}."
            return out
        try:
            avail = {r[1] for r in conn.execute(
                "PRAGMA table_info(instruments)").fetchall()}
            want = ("TckrSymb", "CrpnNm", "UndrlygTckrSymb1", "Asst",
                    "ISIN", "SctyCtgyNm", "SgmtNm", "MktNm", "ExrcPric",
                    "XprtnDt", "OptnStyle", "OptnTp", "TradgStartDt",
                    "TradgEndDt")
            cols = [c for c in want if c in avail] or \
                ["TckrSymb", "SctyCtgyNm", "SgmtNm", "MktNm"]

            # [v2.2.1.1] THE FIVE COUNTS IN ONE DEDUPLICATED PASS —
            # GROUP BY TckrSymb collapses the full-snapshot catalog's
            # duplicate rows first (the old COUNT(*) read every daily
            # insert; the user's "500 instrumentos" was the LIMIT
            # riding the inflation), then one Python classification
            # answers all five pill badges (openai: no five scans).
            # [v2.2.1.2] THE COMPOSITE GROUP KEY (openai #1/#8) —
            # TckrSymb + SgmtNm + MktNm: a ticker carrying two
            # segment/market rows keeps BOTH honest listings while
            # identical duplicates still collapse (GROUP BY TckrSymb
            # alone let SQLite pick arbitrary metadata).
            # [v2.2.1.11] the pass rides the ONE shared helper
            # (_extra_catalog_counts) — the same counts the source-DB
            # subs answer on their own pill bar.
            out["counts"].update(self._extra_catalog_counts(conn))
            # [WebUI v2.2.1.4] the two SOURCE-DATABASE counts join the
            # pill bar (termo/after_hours never ride the instruments
            # catalog — their own DBs answer; fail-open 0 like every
            # other Extra read).
            out["counts"].update(self._extra_src_counts())
            out["total"] = out["counts"][sub_id]

            # [v2.2.1.2] the row read's own COMPOSITE GROUP KEY (the
            # same TckrSymb+SgmtNm+MktNm triple the shared counts
            # helper rides — one deduplicated listing set everywhere).
            grp_cols = [c for c in ("TckrSymb", "SgmtNm", "MktNm")
                        if c in avail] or ["TckrSymb"]
            grp = ", ".join(grp_cols)

            # the company-name map — the futures rows carry an EMPTY
            # CrpnNm (the user's "Empresa —" report): every named row of
            # the deduplicated catalog lends its name to the issuer's
            # root (PETR4 → PETR → PETROLEO BRASILEIRO…).
            # [v2.2.1.5] openai 3.1 — the SHARED builder (the early
            # source-DB block and this catalog branch read the same
            # maps now; the local third copy is gone).
            name_by_root = self._extra_name_map(conn)

            # [v2.2.1.2] THE MAIN-TICKER MAP (the user's ask: "after
            # Empresa we should try to link to the real company MAIN
            # Ticker not just the TckrSymb for that security — for
            # ABEVO its ABEV3, for ITUB its ITUB3 and ITUB4, for KLBNI
            # its KLBN3, KLBN4 and KLBN11") — one pass over the
            # share-like universe builds issuer-root → the company's
            # own listed tickers (ON/PN/UNIT/FUNDS/BDR, ordered by the
            # numeric suffix: 3, 4, 11 …; ABCB10F-style suffixed rows
            # are NOT mains, a rights BBDC1 is NOT a main).
            mains_by_root = self._extra_mains_map(conn)

            # [WebUI v2.2.1.4] NOTE — the SOURCE-DB subs (termo ·
            # after_hours) returned EARLY above (their own readers,
            # market-wide); only the catalog subs reach this point.

            # the CURRENT sub's rows — the same WHERE the classification
            # owns (block trading OR, the others AND the category),
            # deduplicated by TckrSymb, the fallback name resolved after
            ctgy = str(meta["ctgy"] or "").strip().upper()
            sgmt = str(meta["sgmt"] or "").strip().upper()
            conds: list[str] = []
            params: list[Any] = []
            if ctgy:
                conds.append("SctyCtgyNm LIKE ?")
                params.append(f"%{ctgy}%")
            if sgmt:
                conds.append("SgmtNm LIKE ?")
                params.append(f"%{sgmt}%")
            or_mode = bool(ctgy and sgmt)   # block trading rides OR
            wsql = (" WHERE " + (" OR ".join(conds) if or_mode
                                 else " AND ".join(conds))) if conds else ""
            raw = conn.execute(
                "SELECT " + ", ".join(cols) + " FROM instruments" + wsql +
                " GROUP BY " + grp, params).fetchall()

            # [v2.2.1.5] the SHARED builders — assigned above (the
            # local third copy left with openai 3.1's dedup).
            name_by_root = (name_by_root or self._extra_name_map(conn))
            mains_by_root = (mains_by_root or self._extra_mains_map(conn))

            def _issuer_root(d: dict) -> str:
                """The row's ISSUER root — a stock-future's own shape
                (ABEVOQ26 → ABEV — the class letter sits before the
                month code, so a plain strip would keep ABEVO), else
                the underlying's/Asst's/ticker's own root."""
                tk = str(d.get("TckrSymb") or "").strip().upper()
                if tk and _FUT_SHAPE.match(tk):
                    return tk[:-4]
                und = str(d.get("UndrlygTckrSymb1") or "").strip() or \
                    str(d.get("Asst") or "").strip()
                root = _norm_root(und) if und else ""
                if root in name_by_root or root in mains_by_root:
                    return root
                return root or _norm_root(tk)

            def _issuer_name(d: dict, root: str) -> str:
                nm = str(d.get("CrpnNm") or "").strip()
                if nm:
                    return nm
                return name_by_root.get(root, "")

            # [v2.2.1.1] the daily market read — ONE trades.db pass for
            # the whole table (the user's tip: the futures' trading data
            # lives in trades.db — MinPric/MaxPric/TradAvrgPric/
            # LastPric/OscnPctg/RefPric/TradQty/FinInstrmQty/NtlFinVol)
            rows_d = [dict(zip(cols, r)) for r in raw]
            trades = _trades_latest(
                [str(d.get("TckrSymb") or "") for d in rows_d])

            companies: set[str] = set()
            out_rows = []
            for d in rows_d:
                root = _issuer_root(d)
                name = _issuer_name(d, root)
                tk = str(d.get("TckrSymb") or "—")
                companies.add(name or tk)
                tr = trades.get(tk) or {}
                last, osc = tr.get("last"), tr.get("osc")
                xpr = str(d.get("XprtnDt") or "").strip()
                if len(xpr) == 10 and xpr[4] == "-" and xpr[7] == "-":
                    xpr = xpr[8:10] + "/" + xpr[5:7] + "/" + xpr[:4]
                # [v2.2.1.2] the MAIN tickers of this row's issuer —
                # ABEVOQ26's Empresa links ABEV3 (the user's own
                # examples: ITUB → ITUB3+ITUB4 · KLBNI → KLBN3/4/11);
                # a BDR's main is its own 3x ticker (AURA → AURA33).
                mains = mains_by_root.get(root) or []
                # [v2.2.1.2] the session read — the pregão date + the
                # block-lot's via provenance ride the payload (the
                # client tooltips them: a stale trades.db must not
                # read as today, a lot's borrowed quote must not read
                # as its own negócio).
                ses_d = str(tr.get("_d") or "")[:10]
                out_rows.append({
                    "ticker": tk,
                    "name": name or "—",
                    "ctgy": d.get("SctyCtgyNm") or "—",
                    "sgmt": d.get("SgmtNm") or "—",
                    "mkt": d.get("MktNm") or "—",
                    # Ativo-objeto — UndrlygTckrSymb1 with the Asst
                    # fallback (the futures carry the underlying on Asst)
                    "underlying": (str(d.get("UndrlygTckrSymb1") or
                                       "").strip()
                                   or str(d.get("Asst") or "").strip()
                                   or "—"),
                    "exercise": _money_br(d.get("ExrcPric")),
                    "expiry": xpr or "—",
                    "opt_style": d.get("OptnStyle") or "—",
                    "opt_type": d.get("OptnTp") or "—",
                    "isin": str(d.get("ISIN") or "").strip() or "—",
                    "ctgy_color": _ctgy_color(d.get("SctyCtgyNm")),
                    # [v2.2.1.2] NEGOCIAÇÃO SPLIT (the user's ask: "split
                    # Negociação into start and end columns instead of
                    # both in negociação") — Início/Fim on their own, the
                    # 31/12/9999 sentinel wearing the honest '—'.
                    "trading_start": _trading_start(d),
                    "trading_end": _trading_end(d),
                    # the trades.db daily read
                    "last_br": (fmt_num(last, decimals=2)
                                if last is not None else "—"),
                    "osc_br": (fmt_num(osc, decimals=2) + "%"
                               if osc is not None else "—"),
                    "osc_dir": (1 if (osc or 0) > 0 else
                                (-1 if (osc or 0) < 0 else 0)),
                    "vol_br": (fmt_num(tr.get("vol"), decimals=0)
                               if tr.get("vol") is not None else "—"),
                    # [v2.2.1.2] the with-quote FILTER'S OWN KEYS (the
                    # user's ask: "i think we should only display if the
                    # entries that has data in Último / Osc. / Vol. (R$)
                    # columns - but also say total of entries") — an OWN
                    # quote counts (a via fallback — the ativo-objeto's
                    # price on a block lot — does NOT: the filter keeps
                    # the honest read).
                    # [v2.2.1.5] openai 5.3 — a direct ticker record
                    # whose EVERY quote field is NULL still counted as
                    # "negotiated" (the dict exists, via is false);
                    # an own quote now requires at least one
                    # meaningful field (last · osc · vol).
                    "has_own_quote": bool(tr) and not tr.get("via") and any(
                        tr.get(k) is not None for k in ("last", "osc", "vol")),
                    "quote_via": bool(tr.get("via")),
                    "session_br": _iso2br(ses_d),
                    # [v2.2.1.1] the vocabulary color pills (the user's
                    # ask: "apply color scheme to Segmento and Mercado /
                    # make new column with ISIN - apply color scheme") —
                    # the same palette homes the Busca pane rides
                    # (skills/_colors/vocab.py — ONE definition).
                    # [v2.2.1.2] THE CALM VARIANTS — isin/ticker paint
                    # ONLY when the vocabulary really owns the value
                    # (the user's report: "solor scheme for Ticker and
                    # ISIN are strange for all extra pages"); the ticker
                    # pill keys the ISSUER ROOT (one hue per family).
                    "sgmt_color": _sgmt_color(d.get("SgmtNm")),
                    "mkt_color": _mkt_color(d.get("MktNm")),
                    "isin_color": _isin_color(d.get("ISIN")
                                              if str(d.get("ISIN") or
                                                     "").strip() else None),
                    "root_color": _root_color(tk),
                    # [v2.2.1.9] THE FAMILY HUE — the user's per-sub
                    # rules: futures paint the month-shade ramp of
                    # orange, receipts/rights/warrants/block paint the
                    # family hue (an F-suffixed symbol paints the F
                    # VARIANT — the shade SURPASSES the global odd-lot
                    # rule); None → the renderer keeps the root hue.
                    "ticker_color": _family_color(tk, sub_id),
                    "mains": mains,
                    # the price-range palette on the MAIN price (the
                    # same {pill, text, range} the Ações Última rides)
                    "last_pill": _pill(last),
                })
            # company order (the fallback name included), then ticker
            out_rows.sort(key=lambda r: (str(r["name"]), str(r["ticker"])))
            SHOWN_CAP = 500
            out["rows"] = out_rows[:SHOWN_CAP]
            out["shown"] = len(out["rows"])
            out["companies"] = len(companies)
            # [v2.2.1.2] the quoted count rides the payload (the
            # client's own filter badge: "N com negócio de M")
            out["quoted"] = sum(1 for r in out["rows"]
                                if r.get("has_own_quote"))
            return out
        except Exception as e:
            out["status"] = "error"
            out["error"] = f"Instrumentos indisponíveis — {e}."
            return out
        finally:
            try:
                conn.close()
            except Exception:
                pass

    # ── [WebUI v2.2.1.4] the SOURCE-DB Extra subs (termo · after hours) ────

    @staticmethod
    def _src_connect(which: str):
        """Open derivatives.db / after_hours.db read-only (None on any
        miss — the fail-open contract every Extra read owns)."""
        try:
            from data_sources.b3.api.catalog import connect as _api_connect
            return _api_connect(which, read_only=True)
        except Exception:
            return None

    # [v2.2.1.5] THE SHARED MAP BUILDERS (openai 3.1 — the early
    # source-DB block re-inlined a third copy of the name/mains logic;
    # one edit could leave the two paths disagreeing — one vocabulary
    # now, consumed by BOTH the catalog branch and the source-DB subs).
    @staticmethod
    def _extra_name_map(conn) -> dict[str, str]:
        """issuer-root → company name (every named deduplicated catalog
        row lends its name to the root — PETR4 → PETR → PETROLEO…)."""
        from webui.services.extra import _norm_root
        m: dict[str, str] = {}
        try:
            for r in conn.execute(
                "SELECT TckrSymb, CrpnNm FROM instruments"
                " WHERE CrpnNm IS NOT NULL AND TRIM(CrpnNm) != ''"
                " GROUP BY TckrSymb, SgmtNm, MktNm"
            ).fetchall():
                root = _norm_root(str(r[0] or ""))
                if root and len(root) >= 4 and root not in m:
                    m[root] = str(r[1] or "").strip()
        except Exception:
            return {}
        return m

    @staticmethod
    def _extra_mains_map(conn) -> dict[str, list[str]]:
        """issuer-root → the company's own MAIN tickers (ON/PN/UNIT/
        FUNDS/BDR, numeric suffix order; ABCB10F-style suffixed rows
        are NOT mains, a rights BBDC1 is NOT a main)."""
        from webui.services.extra import _norm_root
        m: dict[str, list[str]] = {}
        try:
            main_ctgy = {"SHARES", "COMMON EQUITIES", "UNIT", "FUNDS",
                         "BDR"}
            for r in conn.execute(
                "SELECT TckrSymb, SctyCtgyNm FROM instruments"
                " GROUP BY TckrSymb, SctyCtgyNm"
            ).fetchall():
                tk = str(r[0] or "").strip().upper()
                if str(r[1] or "").strip().upper() not in main_ctgy \
                        or not tk:
                    continue
                root = _norm_root(tk)
                if not root or len(root) < 3:
                    continue
                rest = tk[len(root):]
                if not rest or not rest.isdigit():
                    continue    # ABCB10F (suffix letter) is not a main
                lst = m.setdefault(root, [])
                if tk not in lst:
                    lst.append(tk)
            for root, lst in m.items():
                lst.sort(key=lambda t: (int(t[len(root):]), t))
        except Exception:
            return {}
        return m

    @staticmethod
    def _extra_class_vocab(conn) -> dict[str, dict[str, str]]:
        """[v2.2.1.9] class symbol → its instruments-row vocabulary
        (SctyCtgyNm/MktNm + the vocab palette colors) — the termo
        table's Categoria/Mercado columns read each CLASS's own catalog
        row (PETR4T → PETR4), since a termo symbol never rides the
        instruments catalog itself."""
        try:
            avail = {r[1] for r in conn.execute(
                "PRAGMA table_info(instruments)").fetchall()}
            if "SctyCtgyNm" not in avail and "MktNm" not in avail:
                return {}
            m: dict[str, dict[str, str]] = {}
            for r in conn.execute(
                "SELECT TckrSymb, SctyCtgyNm, MktNm FROM instruments"
                " GROUP BY TckrSymb, SctyCtgyNm, MktNm"
            ).fetchall():
                tk = str(r[0] or "").strip().upper()
                if not tk:
                    continue
                ctgy = str(r[1] or "").strip()
                mkt = str(r[2] or "").strip()
                if tk not in m and (ctgy or mkt):
                    m[tk] = {
                        "ctgy": ctgy or "—",
                        "ctgy_color": _ctgy_color(ctgy) if ctgy else "",
                        "mkt": mkt or "—",
                        "mkt_color": _mkt_color(mkt) if mkt else "",
                    }
            return m
        except Exception:
            return {}

    @classmethod
    def _extra_src_counts(cls) -> dict[str, int]:
        """The termo/after_hours pill counts — the latest session's
        DISTINCT symbols in each source DB (0 on a missing/locked DB —
        the same fail-open 0 every other Extra count answers)."""
        counts: dict[str, int] = {"termo": 0, "after_hours": 0}
        # termo — EQUITY FORWARD open positions
        conn = cls._src_connect("derivatives")
        if conn is not None:
            try:
                # [v2.2.1.12] openai 3 — the session key NORMALIZES to
                # the 10-char date at the SOURCE (substr(RptDt,1,10)):
                # a pregão carrying MIXED representations (date-only
                # rows beside '…T00:00:00' timestamps) made the raw
                # MAX(RptDt) pick the timestamp form while the exact
                # equality match dropped the date-only rows of the
                # same session — the badge/table/chart now share ONE
                # normalized key, the same one the company read
                # normalizes on build.
                row = conn.execute(
                    "SELECT MAX(substr(RptDt, 1, 10)) FROM derivatives"
                    " WHERE SgmtNm = 'EQUITY FORWARD' OR SgmtNm = 'FORWARD'"
                ).fetchone()
                if row and row[0]:
                    # [v2.2.1.10] openai 6 — the T-fence rides the COUNT
                    # too (the badge and the table must agree: a non-T
                    # drift inside the segment never rides the table,
                    # so it must not inflate the badge either).
                    # [v2.2.1.11] openai 5 — the fence is the ONE shared
                    # TERM-SHAPE rule now (_is_termo_symbol: root +
                    # class digits + T), the SAME shape the table, the
                    # chart and the company read fence with — a
                    # malformed drift (PETRAT) never rides any surface.
                    from webui.services.extra import (
                        _is_termo_symbol, _norm_root)
                    counts["termo"] = sum(
                        1 for (t,) in conn.execute(
                            "SELECT DISTINCT TckrSymb FROM derivatives"
                            " WHERE (SgmtNm = 'EQUITY FORWARD'"
                            " OR SgmtNm = 'FORWARD')"
                            " AND substr(RptDt, 1, 10) = ?",
                            (row[0],),
                        ).fetchall()
                        if _is_termo_symbol(str(t or "")))
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        # after hours — the post-market session's prints
        conn = cls._src_connect("after_hours")
        if conn is not None:
            try:
                row = conn.execute(
                    "SELECT MAX(substr(RptDt, 1, 10)) FROM after_hours"
                ).fetchone()
                if row and row[0]:
                    # the share-class fence in the COUNT too (ROOT+digits
                    # only — a termo PETR4T must not inflate the badge):
                    # DISTINCT symbols are few; the digit-tail test runs
                    # in Python (SQL GLOB can't express 'letters-then-
                    # digits-only').
                    from webui.services.extra import _norm_root
                    n = 0
                    for (t,) in conn.execute(
                        "SELECT DISTINCT TckrSymb FROM after_hours"
                        " WHERE substr(RptDt, 1, 10) = ?", (row[0],),
                    ).fetchall():
                        t = str(t or "").strip().upper()
                        rt = _norm_root(t)
                        if rt and t[len(rt):].isdigit():
                            n += 1
                    counts["after_hours"] = n
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        return counts

    def _extra_termo_rows(self, out: dict[str, Any],
                          name_by_root: dict[str, str],
                          mains_by_root: dict[str, list[str]],
                          cls_vocab: dict[str, dict[str, str]] | None = None) -> None:
        """🧮 Termo — the MARKET-WIDE EQUITY FORWARD book, latest session
        (derivatives.db — the same source the company Extra's Termo
        subtab reads; here one row per class symbol, market-wide).

        [WebUI v2.2.1.4] the user's ask: "you didnt add after and term
        like the other extras" — the Tickers Extra family's own 🧮
        Termo sub. Rows carry BOTH the raw numbers (the client's sort)
        and the formatted strings (the payload's own *_br convention).

        [v2.2.1.9] THE VOCABULARY COLUMNS (the user's ask: "also add
        Segmento - categoria - mercado - columns"): derivatives.db
        owns the SEGMENTO (SgmtNm — EQUITY FORWARD/FORWARD); the
        categoria/mercado come from the class symbol's own instruments
        row (PETR4T reads PETR4's SctyCtgyNm/MktNm — a termo symbol
        never rides InstrumentsConsolidated, its CLASS does). The
        ticker pill wears the global T-termo hue (the user's rule:
        "all termo tickers have the same color, doesnt matter if its 3
        or 4 or whatever").
        """
        from skills._colors.vocab import TERMO_COLOR
        from webui.services.extra import (
            _br_float, _is_termo_symbol, _norm_root, _root_color)
        out["src_note"] = ("Fonte derivatives.db (B3 API — "
                           "DerivativesOpenPosition, segmento EQUITY "
                           "FORWARD) — a mesma fonte da aba Termo da "
                           "página da empresa.")
        cls_vocab = cls_vocab or {}
        conn = self._src_connect("derivatives")
        if conn is None:
            out["db_missing"] = True
            return
        try:
            # [v2.2.1.12] openai 3 — the session key normalizes [:10] at
            # the SOURCE (the same substr the badge owns): a mixed-
            # representation pregão keeps ONE session on every surface.
            mx = conn.execute(
                "SELECT MAX(substr(RptDt, 1, 10)) FROM derivatives"
                " WHERE SgmtNm = 'EQUITY FORWARD' OR SgmtNm = 'FORWARD'"
            ).fetchone()
            latest = (mx[0] if mx else None) or ""
            if not latest:
                return
            out["session_br"] = _fmt_date(latest)
            # [v2.2.1.11] openai 1/4/5 — THE SHARED DEDUP + THE ONE
            # T-FENCE: the source table has NO primary key, so a
            # duplicate (symbol, session) row used to ride the TABLE
            # raw (while the chart deduped its Σ — the badge counted
            # DISTINCT symbols and the three surfaces disagreed). ONE
            # dedup rule now feeds BOTH the table and the chart — the
            # SAME deterministic winner the company read owns: the
            # (OI, CurQty, FwdPric) tuple, the largest wins — and the
            # symbol shape rides the ONE shared validator
            # (_is_termo_symbol: issuer root + class digits + T), so
            # a malformed drift (PETRAT) never rides any surface.
            # [v2.2.1.12] openai 6 — the dedup rides the ONE shared
            # helpers the company read owns (_termo_rank + _keep_ranked
            # — the (OI, qtd, valor) winner rule, never a third copy).
            from webui.services.extra import _keep_ranked, _termo_rank
            best: dict[str, tuple[tuple[float, float, float],
                                  tuple[Any, ...]]] = {}
            for r in conn.execute(
                "SELECT TckrSymb, RptDt, SgmtNm, OpnIntrst, CurQty, FwdPric"
                " FROM derivatives"
                " WHERE (SgmtNm = 'EQUITY FORWARD' OR SgmtNm = 'FORWARD')"
                " AND substr(RptDt, 1, 10) = ?"
                " ORDER BY TckrSymb", (latest,),
            ).fetchall():
                sym = str(r[0] or "").strip().upper()
                if not sym:
                    continue
                if not _is_termo_symbol(sym):
                    continue
                _keep_ranked(best, sym,
                             _termo_rank(_br_float(r[3]) or 0.0,
                                        _br_float(r[4]) or 0.0,
                                        _br_float(r[5])), r)
            rows: list[dict[str, Any]] = []
            for sym, (_rk, r) in best.items():
                cls = sym[:-1]
                root = _norm_root(cls)
                # [v2.2.1.9] the vocabulary columns — the termo's own
                # SgmtNm + the CLASS's instruments row (categoria /
                # mercado) when the catalog carries it.
                cv = cls_vocab.get(cls) or {}
                oi = _br_float(r[3]) or 0.0
                qty = _br_float(r[4]) or 0.0
                val = _br_float(r[5])
                per = ((val / qty) if (val is not None and qty > 0)
                       else None)
                sgmt = str(r[2] or "").strip()
                rows.append({
                    "ticker": sym, "cls": cls, "root": root,
                    "name": name_by_root.get(root, ""),
                    "mains": mains_by_root.get(root) or [],
                    "oi": oi, "qty": qty, "val": val, "per": per,
                    "oi_br": _fmt_num(oi, decimals=0),
                    "qty_br": _fmt_num(qty, decimals=0),
                    "val_br": _fmt_num(val, decimals=2),
                    "per_br": (_fmt_num(per, decimals=2)
                               if per is not None else "—"),
                    "root_color": _root_color(sym),
                    # the user's rule — ONE hue for every termo ticker
                    # (T — the 3/4/11 class under it never matters).
                    "ticker_color": TERMO_COLOR,
                    "cls_color": _suffix_color(cls),
                    "sgmt": sgmt or "—",
                    "sgmt_color": _sgmt_color(sgmt),
                    "ctgy": cv.get("ctgy", "—"),
                    "ctgy_color": (cv.get("ctgy_color") or ""),
                    "mkt": cv.get("mkt", "—"),
                    "mkt_color": (cv.get("mkt_color") or ""),
                })
            rows.sort(key=lambda d: (-(d["val"] or 0.0), d["ticker"]))
            out["rows"] = rows
            # [v2.2.1.10] THE MARKET EVOLUTION (the user's uploaded
            # termo 2.png kind — Contratos on the left axis, the value
            # on the right): the market-wide Σ per pregão, every class
            # symbol summed. The (session × symbol) dedup rides the
            # SAME max-(OI, Qtd, Valor) rule the company read AND the
            # market table above own (the source table has no primary
            # key — a duplicate row would double-count the Σ; openai
            # 4: the old (OI, Valor) tie-break could pick a DIFFERENT
            # source row than the table on a same-OI tie — one rule
            # everywhere now).
            try:
                # [v2.2.1.12] openai 6 — the chart dedup rides the ONE
                # shared (OI, qtd, valor) helpers too (the old third
                # copy could pick a different winner on a same-OI tie).
                ev: dict[tuple[str, str],
                         tuple[tuple[float, float, float],
                               tuple[float, float]]] = {}
                for r2 in conn.execute(
                    "SELECT RptDt, TckrSymb, OpnIntrst, CurQty, FwdPric"
                    " FROM derivatives"
                    " WHERE SgmtNm = 'EQUITY FORWARD' OR SgmtNm = 'FORWARD'"
                ).fetchall():
                    d2 = str(r2[0] or "")[:10]
                    sym2 = str(r2[1] or "").strip().upper()
                    if not (d2 and sym2 and _is_termo_symbol(sym2)):
                        continue
                    _keep_ranked(
                        ev, (d2, sym2),
                        _termo_rank(_br_float(r2[2]) or 0.0,
                                    _br_float(r2[3]) or 0.0,
                                    _br_float(r2[4])),
                        (_br_float(r2[2]) or 0.0,
                         _br_float(r2[4]) or 0.0))
                by_date: dict[str, dict[str, float]] = {}
                for (d2, _s2), (_rk2, (oi2, val2)) in ev.items():
                    acc2 = by_date.setdefault(d2, {"oi": 0.0, "val": 0.0})
                    acc2["oi"] += oi2
                    acc2["val"] += val2
                dts = sorted(by_date)
                if len(dts) >= 2:
                    out["chart"] = {
                        "type": "line",
                        "data": {"labels": dts, "datasets": [
                            {"label": "Contratos (Σ OI)",
                             "data": [round(by_date[d2]["oi"], 0)
                                      for d2 in dts],
                             "borderColor": "#e8c33a", "borderWidth": 1.5,
                             "backgroundColor": "#e8c33a55",
                             "pointRadius": 0, "tension": 0.25,
                             "fill": True, "yAxisID": "y"},
                            {"label": "Valor (R$)",
                             "data": [round(by_date[d2]["val"], 2)
                                      for d2 in dts],
                             "borderColor": "#15803d", "borderWidth": 2,
                             "pointRadius": 0, "tension": 0.25,
                             "fill": False, "yAxisID": "y1"},
                        ]}}
                    out["chart_title"] = ("Evolução do termo — mercado "
                                          "(Σ das classes)")
                    out["chart_note"] = (
                        "A posição a termo de TODO o mercado por pregão "
                        "sincronizado — Σ contratos em aberto (área "
                        "amarela, eixo esq.) e Σ valor financeiro em R$ "
                        "(eixo dir.), as classes deduplicadas por "
                        "pregão (o maior (OI, qtd, valor) de cada "
                        "(símbolo, pregão)).")
            except Exception:
                out.pop("chart", None)
        except Exception:
            out["rows"] = []
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _extra_after_hours_rows(self, out: dict[str, Any],
                               name_by_root: dict[str, str],
                               mains_by_root: dict[str, list[str]]) -> None:
        """🌙 After Hours — the MARKET-WIDE post-market session, latest
        RptDt (after_hours.db — the same source the company Extra's
        After Hours subtab reads; one row per class, market-wide).

        The share-class fence from the company read applies here too:
        ROOT+digits only (PETR3/PETR4/PETR11 — a termo PETR4T or an
        option PETRL260 never rides the read).
        """
        from webui.services.extra import _br_float, _norm_root, _root_color
        out["src_note"] = ("Fonte after_hours.db (B3 API — "
                           "TradeInformationConsolidatedAfterHours — a "
                           "sessão pós-pregão; o mesmo esquema do "
                           "trades.db).")
        conn = self._src_connect("after_hours")
        if conn is None:
            out["db_missing"] = True
            return
        try:
            # [v2.2.1.12] openai 3 — the session key normalizes [:10]
            # here too (the badge's own substr — one session on every
            # surface, never a mixed-representation split).
            mx = conn.execute(
                "SELECT MAX(substr(RptDt, 1, 10)) FROM after_hours"
            ).fetchone()
            latest = (mx[0] if mx else None) or ""
            if not latest:
                return
            out["session_br"] = _fmt_date(latest)
            # [v2.2.1.11] THE (symbol × session) DEDUP — the source
            # table has no primary key, so a duplicate (TckrSymb,
            # RptDt) row would double-render a symbol while the badge
            # counts DISTINCT symbols; ONE row per symbol wins (the
            # largest financial volume, TradQty as the tie-break) so
            # the badge, the table and the "N registros" header all
            # read the same set.
            _best: dict[str, tuple[tuple[float, float],
                                   tuple[Any, ...]]] = {}
            for r in conn.execute(
                "SELECT TckrSymb, RptDt, LastPric, OscnPctg, MinPric,"
                " MaxPric, TradAvrgPric, TradQty, NtlFinVol"
                " FROM after_hours WHERE substr(RptDt, 1, 10) = ?"
                " ORDER BY TckrSymb", (latest,),
            ).fetchall():
                t = str(r[0] or "").strip().upper()
                if not t:
                    continue
                root = _norm_root(t)
                rest = t[len(root):] if root else ""
                # the share-class fence (ROOT+digits)
                if not (root and rest.isdigit()):
                    continue
                _rk = (_br_float(r[8]) or 0.0, _br_float(r[7]) or 0.0)
                cur = _best.get(t)
                if cur is None or _rk > cur[0]:
                    _best[t] = (_rk, r)
            rows: list[dict[str, Any]] = []
            for t, (_rk, r) in _best.items():
                root = _norm_root(t)
                last = _br_float(r[2])
                osc = _br_float(r[3])
                vol = _br_float(r[8])
                rows.append({
                    "ticker": t, "root": root,
                    "name": name_by_root.get(root, ""),
                    "mains": mains_by_root.get(root) or [],
                    "last": last, "osc": osc,
                    "min": _br_float(r[4]), "max": _br_float(r[5]),
                    "avg": _br_float(r[6]),
                    "qty": _br_float(r[7]), "vol": vol,
                    "last_br": (_fmt_num(last, decimals=2)
                               if last is not None else "—"),
                    "osc_br": (_fmt_num(osc, decimals=2) + "%"
                               if osc is not None else "—"),
                    "osc_dir": (1 if (osc or 0) > 0 else
                                (-1 if (osc or 0) < 0 else 0)),
                    "min_br": _fmt_num(_br_float(r[4]), decimals=2),
                    "max_br": _fmt_num(_br_float(r[5]), decimals=2),
                    "avg_br": _fmt_num(_br_float(r[6]), decimals=2),
                    "qty_br": _fmt_num(_br_float(r[7]), decimals=0),
                    "vol_br": (_fmt_num(vol, decimals=2)
                               if vol is not None else "—"),
                    "root_color": _root_color(t),
                    # [v2.2.1.9] the REGULAR scheme (the user's ask:
                    # "apply regular color schme for tickers, its just
                    # a random rainbow at the moment, apply colors if
                    # its 3,4 unit, bdr, fii, etc") — the class suffix
                    # paints the same 3/4/11/31-39 palette everywhere
                    # else rides; the renderer prefers it over the
                    # root hue (None → neutral, never the rainbow).
                    "suffix_color": _suffix_color(t),
                    "last_pill": _pill(last),
                })
            rows.sort(key=lambda d: (-(d["vol"] or 0.0), d["ticker"]))
            out["rows"] = rows
        except Exception:
            out["rows"] = []
        finally:
            try:
                conn.close()
            except Exception:
                pass
    # ── the 🔍 Busca dropdowns ──────────────────────────────────────────────
    def filters(self) -> dict[str, Any]:
        """The three search dropdowns' options — SELECT DISTINCT of the
        instruments table's MktNm / SctyCtgyNm / SgmtNm columns.

        A missing/unsynced DB answers the EMPTY sets + the note (the
        pane renders its dropdowns with just the "(todos)" default and
        names the source to run); a column that a partial sync never
        carried answers [] for the same reason.
        [v2.2.0.10] fix a — the NEVER-RAISE contract is complete: a
        corrupt or partially-replaced DB answers sqlite3.OperationalError
        on the PRAGMA/SELECT (the connect guard only caught
        FileNotFoundError, so the route 500'd); every miss now answers
        the empty-sets payload with the note carrying the reason —
        "ok" + note is the one shape the client's loadFilters renders
        (it throws on status != ok and paints .error — the pane would
        lose its dropdown placeholders entirely).
        """
        try:
            conn = _instruments_connect("instruments", read_only=True)
        except FileNotFoundError:
            return {"status": "ok", "mkts": [], "ctgys": [], "sgmts": [],
                    "note": _INSTRUMENTS_ERR}
        except Exception as e:
            # [v2.2.0.10] fix a — connect itself raising (locked/corrupt
            # DB) degrades to the same empty-sets + note shape.
            return {"status": "ok", "mkts": [], "ctgys": [], "sgmts": [],
                    "note": f"Instrumentos indisponíveis — {e}."}
        try:
            cols = {r["name"] for r in conn.execute(
                "PRAGMA table_info(instruments)").fetchall()}
            out: dict[str, list[str]] = {}
            for key, col in (("mkts", "MktNm"), ("ctgys", "SctyCtgyNm"),
                             ("sgmts", "SgmtNm")):
                if col in cols:
                    out[key] = [
                        r[0] for r in conn.execute(
                            f"SELECT DISTINCT {col} FROM instruments "
                            f"WHERE {col} IS NOT NULL AND TRIM({col}) != '' "
                            f"ORDER BY {col}").fetchall()
                    ]
                else:
                    out[key] = []
            # [v2.2.0.10] THE VOCAB COLORS (the user's ask: the three
            # dropdowns' options and the results table's cells wear the
            # MktNm/SctyCtgyNm/SgmtNm scheme — the same palette the
            # company page's Instrumento B3 pills ride). One map per
            # vocabulary rides the payload; the client paints the
            # <option> backgrounds and the table's v-pills from it.
            out["mkt_colors"] = {v: _mkt_color(v) for v in out["mkts"]}
            out["ctgy_colors"] = {v: _ctgy_color(v) for v in out["ctgys"]}
            out["sgmt_colors"] = {v: _sgmt_color(v) for v in out["sgmts"]}
            return {"status": "ok", **out}
        except Exception as e:
            # [v2.2.0.10] fix a — the operational-error guard (corrupt
            # DB / PRAGMA miss): the empty-sets + note shape, never a
            # raise. The note rides the results area (loadFilters' own
            # degraded render path).
            return {"status": "ok", "mkts": [], "ctgys": [], "sgmts": [],
                    "note": f"Instrumentos indisponíveis — {e}."}
        finally:
            conn.close()

    # ── the 🔍 Busca query ─────────────────────────────────────────────────
    def search(self, q: str = "", mkt: str = "", ctgy: str = "",
               sgmt: str = "", limit: int = 200) -> dict[str, Any]:
        """The instruments catalog search — TckrSymb + whatever of the
        relevant columns the synced table carries (PRAGMA-checked: the
        CSV schema is DYNAMIC, 10 to 52 columns).

        ``q`` → TckrSymb LIKE %q% OR CrpnNm LIKE %q% (wildcards
        escaped); ``mkt``/``ctgy``/``sgmt`` → exact match on MktNm /
        SctyCtgyNm / SgmtNm (the dropdowns' own values). ORDER BY
        TckrSymb, LIMIT clamped 1..200. An empty q + no filter answers
        the EMPTY rows (the table holds ~169K instruments — a bare
        "dump everything" is never what the pane wants).
        [v2.2.0.10] THE ISIN TWIN (the user's ask: "make it search by
        ticker, name and isin as well") — a q also probes ISIN LIKE
        when the synced table carries the column (the PRAGMA gate
        keeps a partial 10-column sync honest).
        [v2.2.0.10] fix a — the NEVER-RAISE contract is complete: an
        sqlite3.OperationalError (corrupt/partially-replaced DB) used
        to escape the FileNotFoundError-only connect guard and 500
        the route; every miss now answers the structured error payload
        ("status": "error" — runSearch renders non-ok/not_synced as
        the error box, never a crash).
        """
        try:
            limit = max(1, min(200, int(limit)))
        except (TypeError, ValueError):
            limit = 200

        try:
            conn = _instruments_connect("instruments", read_only=True)
        except FileNotFoundError:
            return {"status": "not_synced", "error": _INSTRUMENTS_ERR,
                    "columns": [], "rows": []}
        except Exception as e:
            # [v2.2.0.10] fix a — connect itself raising (locked/corrupt
            # DB): the structured error payload, never a raise.
            return {"status": "error",
                    "error": f"Instrumentos indisponíveis — {e}.",
                    "columns": [], "rows": []}

        try:
            col_rows = conn.execute(
                "PRAGMA table_info(instruments)").fetchall()
            cols = {r["name"] for r in col_rows}
            # TckrSymb is the one column that must exist (it's the
            # table's pk); the rest ride if the sync carried them.
            # [v2.2.0.11] THE ORDER SWAP (the user's ask: Mercado -
            # Categoria - Segmento, was Categoria - Segmento - Mercado)
            # — the payload's columns drive BOTH the dropdown order and
            # the results table's headers.
            wanted = ["TckrSymb", "CrpnNm", "MktNm", "SctyCtgyNm",
                      "SgmtNm", "ISIN"]
            select_cols = [c for c in wanted if c in cols]
            if "TckrSymb" not in select_cols:
                # A table without the pk column is not the instruments
                # catalog we know — degrade to the same not_synced read.
                return {"status": "not_synced", "error": _INSTRUMENTS_ERR,
                        "columns": [], "rows": []}

            q = (q or "").strip()
            mkt = (mkt or "").strip()
            ctgy = (ctgy or "").strip()
            sgmt = (sgmt or "").strip()
            if not q and not (mkt or ctgy or sgmt):
                # don't dump the table — the pane asks, then receives.
                return {"status": "ok", "columns": select_cols, "rows": []}

            where: list[str] = []
            params: list[Any] = []
            if q:
                like = f"%{_like_escape(q)}%"
                conds = ["TckrSymb LIKE ? ESCAPE '\\'"]
                params.append(like)
                if "CrpnNm" in select_cols:
                    conds.append("CrpnNm LIKE ? ESCAPE '\\'")
                    params.append(like)
                # [v2.2.0.10] the ISIN twin — a q probes ISIN too (when
                # the column rides the synced schema).
                if "ISIN" in select_cols:
                    conds.append("ISIN LIKE ? ESCAPE '\\'")
                    params.append(like)
                where.append("(" + " OR ".join(conds) + ")")
            for col, val in (("MktNm", mkt), ("SctyCtgyNm", ctgy),
                             ("SgmtNm", sgmt)):
                if val and col in select_cols:
                    where.append(f"{col} = ?")
                    params.append(val)

            sql = ("SELECT " + ", ".join(select_cols)
                   + " FROM instruments")
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY TckrSymb LIMIT ?"
            rows = conn.execute(sql, params + [limit]).fetchall()
            # [v2.2.0.10] THE VOCAB COLORS — the same MktNm/Categoria/
            # Segmento palette rides the results (one map per column of
            # the DISTINCT values the page carries — smaller than a
            # per-cell color and the client caches it for the next
            # search's render too).
            def _vocab_maps() -> dict[str, dict[str, str]]:
                maps: dict[str, dict[str, str]] = {}
                for col, fn in (("MktNm", _mkt_color),
                                ("SctyCtgyNm", _ctgy_color),
                                ("SgmtNm", _sgmt_color)):
                    if col in select_cols:
                        vals = {str(r[col]) for r in rows
                                if r[col] not in (None, "")}
                        maps[col] = {v: fn(v) for v in vals}
                return maps
            return {"status": "ok", "columns": select_cols,
                    "colors": _vocab_maps(),
                    "count": len(rows), "rows": [dict(r) for r in rows]}
        except Exception as e:
            # [v2.2.0.10] fix a — the operational-error guard (corrupt
            # DB / PRAGMA miss / SELECT on a half-replaced file): the
            # structured error payload — runSearch renders non-ok as the
            # pane's error box, never a 500.
            return {"status": "error",
                    "error": f"Instrumentos indisponíveis — {e}.",
                    "columns": [], "rows": []}
        finally:
            conn.close()
