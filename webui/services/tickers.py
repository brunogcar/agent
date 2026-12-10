"""webui/services/tickers.py — Ticker page data service (DDM/B3, EOD only).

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

Degradation: cotahist missing → the four cards carry the Painel's
own _COTAHIST_ERR wording, the listing empties; instruments.db
missing → filters() answers the empty sets + the PT-BR note, search()
answers {"status": "not_synced"} naming the source. NEVER raises —
every miss is a payload.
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

# ── formatting (the ONE homes: ports for the compact BRL/int, _fmt for
#    the 2-decimal BRL — the no-forked-numerics rule) ────────────────────────
from webui.ports import fmt_brl, fmt_num
from webui.services._fmt import brl2 as _brl2, fmt_date as _fmt_date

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

        payload = self._build_section(category, cat)
        self._section_memo[(category, root)] = (now, payload)
        return payload

    def _build_section(self, category: str,
                       cat: dict[str, Any]) -> dict[str, Any]:
        snap = _market_snapshot()
        if snap.get("status") != "ok":
            # Degraded pane — the boxes render, each card names its own
            # missing source (home.py's _ranking_cards convention: the
            # error rides the CARD, never the whole page).
            return {
                "status": "ok", "category": category,
                "label": cat["label"], "session": None,
                "cards": [{"id": cid, "title": title, "subtitle": "",
                           "error": _COTAHIST_ERR, "rows": []}
                          for cid, title in _CARDS],
                "listing": {"rows": [], "total": 0},
                "note": _EOD_NOTE,
            }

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
            return {
                "ticker": s["ticker"],
                "name": s["name"],
                "value": _brl2(s.get("close")),
                "price": s.get("close"),        # the float for the pill
                "variation": _signed_pct(s.get("variation_pct")),
                "extra": extra,
                "live": False,
                "stale": False,
            }

        # Altas/Baixas — the >= 100-trades liquidity gate (home.py).
        liquid = [s for s in universe
                  if s.get("variation_pct") is not None
                  and s["trade_count"] >= _MIN_TRADES]
        gainers = sorted(liquid,
                         key=lambda s: -s["variation_pct"])[:_TOP]
        losers = sorted(liquid,
                        key=lambda s: s["variation_pct"])[:_TOP]
        # Negócios — by trade_count (ungated, the Painel's rule).
        by_trades = sorted(universe,
                           key=lambda s: -s["trade_count"])[:_TOP]
        # Volumes — the session's financial volume (ungated).
        by_volume = sorted(universe,
                           key=lambda s: -(s.get("volume") or 0.0))[:_TOP]

        rows_by_id: dict[str, list[dict[str, Any]]] = {
            "altas": [row(s) for s in gainers],
            "baixas": [row(s) for s in losers],
            "negocios": [row(s, {"label": "negócios",
                                 "text": fmt_num(s["trade_count"],
                                                 decimals=0)})
                         for s in by_trades],
            "volumes": [row(s, {"label": "volume",
                                "text": fmt_brl(s.get("volume") or 0.0)})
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
                "volume_br": fmt_brl(s.get("volume") or 0.0),
                "close": s.get("close"),
                "variation_pct": s.get("variation_pct"),
                "volume": s.get("volume") or 0.0,
            }
            for s in sorted(universe,
                            key=lambda s: -(s.get("volume") or 0.0))
        ]

        return {
            "status": "ok", "category": category,
            "label": cat["label"],
            "session": session_date or None,
            "cards": cards,
            "listing": {"rows": listing_rows, "total": len(listing_rows)},
            "note": _EOD_NOTE,
        }

    # ── the 🔍 Busca dropdowns ──────────────────────────────────────────────
    def filters(self) -> dict[str, Any]:
        """The three search dropdowns' options — SELECT DISTINCT of the
        instruments table's MktNm / SctyCtgyNm / SgmtNm columns.

        A missing/unsynced DB answers the EMPTY sets + the note (the
        pane renders its dropdowns with just the "(todos)" default and
        names the source to run); a column that a partial sync never
        carried answers [] for the same reason.
        """
        try:
            conn = _instruments_connect("instruments", read_only=True)
        except FileNotFoundError:
            return {"status": "ok", "mkts": [], "ctgys": [], "sgmts": [],
                    "note": _INSTRUMENTS_ERR}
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
            return {"status": "ok", **out}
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

        try:
            col_rows = conn.execute(
                "PRAGMA table_info(instruments)").fetchall()
            cols = {r["name"] for r in col_rows}
            # TckrSymb is the one column that must exist (it's the
            # table's pk); the rest ride if the sync carried them.
            wanted = ["TckrSymb", "CrpnNm", "SctyCtgyNm", "SgmtNm",
                      "MktNm", "ISIN"]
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
            return {"status": "ok", "columns": select_cols,
                    "count": len(rows), "rows": [dict(r) for r in rows]}
        finally:
            conn.close()
