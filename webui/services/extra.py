"""webui/services/extra.py — the company page's Extra tab data service.

[v2.2.1.0] THE NON-COMMON INSTRUMENTS TAB (the user's ask: "i want to
add an Extra (actuall name) tab page, for non common situations have
subtabs, where we have from SctyCtgyNm STOCK FUTURE, RECEIPTS, RIGHTS,
WARRANT and Block Trading with SgmtNm = CASH. also from SgmtNm Equity
Block Trading Lot is another non common case").

[v2.2.1.1] THE FIRST-PASS REWORK (the user's real-data report: "got
you real exemples from tickers and companies, so you can refine the
pages, some of the data seems doubled, some data missing"):

  · THE DOUBLED/TRIPLED ROWS — the B3 instruments CSV is a FULL
    DAILY SNAPSHOT and the old sync never deleted the previous day's
    rows (see data_sources/b3/api/sync_engine.py's full-snapshot
    repair), so the same instrument read 2×/3×; every read here now
    GROUPs BY TckrSymb (identical duplicates collapse) AND stays
    correct against an as-yet-un-resynced catalog.
  · THE MISSING COLUMNS — the catalog carries far more than the ten
    columns v1 read: ISIN, Asst (the derivative's own underlying —
    the ativo-objeto the futures were showing "—" for), TradgStartDt
    and TradgEndDt (the user's own listing: "important columns in
    instruments that Asst TradgStartDt TradgEndDt ISIN"); the reads
    PROBE the available columns (PRAGMA) so an older/fixture DB with
    a subset keeps working.
  · THE DAILY MARKET DATA — "some of the trading data might be on
    trades.db … MinPric MaxPric TradAvrgPric LastPric OscnPctg
    RefPric TradQty FinInstrmQty NtlFinVol" — every subtab now
    joins trades.db's LATEST RptDt row per ticker (Último · Osc. %
    · Vol. R$), the honest "no trades this session" read staying "—".
  · THE ROOT BOUNDARY (deepseek #7 / openai Finding A — "does PETR
    accidentally own PETRAB1-style foreign roots?") — the SQL keeps
    the prefix discovery, but a post-filter accepts a row only when
    the issuer's ROOT really owns it: the ticker's own root (strips
    trailing digits AND the odd-lot/block-lot suffix letters —
    BBDC1F → BBDC, AGXY3M → AGXY), the underlying's root, the Asst
    root, or the stock-future ticker shape (ROOT + type-letter +
    month-code + YY — PETRAB1 fails the month-code/digit test).
  · THE FAIL-OPEN CAPABILITY (deepseek #1 / openai P1 — a missing or
    locked instruments DB hid the whole tab, inverting the honest-
    visibility rule) — capabilities() now answers db_ok=False and
    routes/pages.py keeps the tab VISIBLE (the pane's own empty
    owns the story).
  · THE COLOR SCHEMES (the user's ask: "apply color scheme to
    Segmento and Mercado / make new column with ISIN - apply color
    scheme") — Segmento/Mercado/ISIN cells ride the vocabulary
    palette homes (skills/_colors/vocab.py) as {text, pill} cells,
    and Último wears the price-range palette (contract.price_pill).
  · THE MONEY PARSER (deepseek #2) — a dot-decimal "26.00" read
    R$ 2.600,00 (100× the strike): numeric-first, the comma-PT-BR
    string second.
  · THE RIGHTS HISTORY (deepseek #5 / openai Finding D — the table
    over-included sibling classes AND hid which class) — the event's
    own ticker (the class) is now the first column, the rows
    deduplicate, and the LIKE-root match stays only for the
    company's own root.

The B3 instruments catalog (``memory_db/b3/instruments.db`` — the
b3-api-instruments source) carries every listed instrument with its
``SctyCtgyNm`` (security category) and ``SgmtNm`` (segment). The
COMMON read (SHARES / BDR / UNIT / FUNDS / ETF …) is served by the
other company tabs; this service collects the NON-COMMON situations
that share the company's underlying root:

  stock_futures → SctyCtgyNm 'STOCK FUTURE'
  receipts      → SctyCtgyNm 'RECEIPTS'
  rights        → SctyCtgyNm 'RIGHTS' (+ the B3 subscriptions events
                  history: %, preço de subscrição, prazos)
  warrants      → SctyCtgyNm 'WARRANT'
  block_trading → the SgmtNm case: 'Equity Block Trading Lot' (and any
                  SctyCtgyNm/SgmtNm carrying BLOCK — category OR
                  segment, the user's ask named both)

HONEST VISIBILITY (the user's rule): the tab itself only RENDERS when
the company has instruments in ANY bucket (``capabilities()``); each
SUBTAB renders its own honest empty when its bucket is empty. The deep
links stay live either way (a bookmark never 404s — the fragment
endpoint answers the honest "nenhum … encontrado" payload).

Every subtab returns the v1.7 FLAT contract payload
(``{"ticker", "status": "ok", "kpis"?, "sections"}``) and renders
through the generic renderer (loadExtraSubtab → PageGrids.kpis +
valSectionsHtml in app.js) — no custom client code beyond the loader.
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from webui.adapters.contract import (
    error_payload,
    kpi,
    price_pill as _price_pill,
    table_section,
)
from webui.services._fmt import fmt_date as _fmt_date, fmt_num as _fmt_num

# ── the data layer ─────────────────────────────────────────────────────────
from data_sources.b3.api.catalog import connect as _instruments_connect

# ── the vocabulary palette homes (ONE definition, no forked colors —
#    the company page's Instrumento B3 pills ride the same source) ──────────
from skills._colors.vocab import (
    isin_type_color as _isin_color,
    mkt_name_color as _mkt_color,
    sgmt_name_color as _sgmt_color,
)


# The five buckets — id, the PT-BR label, the SctyCtgyNm match, and the
# SgmtNm match (block_trading rides BOTH: the user's ask named the
# category AND the 'Equity Block Trading Lot' segment twin).
_EXTRA_BUCKETS: list[dict[str, Any]] = [
    {"id": "stock_futures", "label": "📈 Stock Future",
     "ctgy_like": "STOCK FUTURE", "sgmt_like": None,
     "empty": "Nenhum stock future encontrado para esta companhia — "
              "sincronize a fonte b3-api-instruments (B3 API — "
              "instrumentos) se faltar catálogo."},
    {"id": "receipts", "label": "🧾 Receipts",
     "ctgy_like": "RECEIPT", "sgmt_like": None,
     "empty": "Nenhum recibo (receipt) encontrado para esta companhia."},
    {"id": "rights", "label": "⚖️ Rights",
     "ctgy_like": "RIGHT", "sgmt_like": None,
     "empty": "Nenhum direito de subscrição (right) encontrado para esta "
              "companhia — o histórico de eventos de subscrição (B3 "
              "dividendos) também aparece aqui quando houver."},
    {"id": "warrants", "label": "🎟️ Warrants",
     "ctgy_like": "WARRANT", "sgmt_like": None,
     "empty": "Nenhum warrant encontrado para esta companhia."},
    {"id": "block_trading", "label": "🧊 Block Trading",
     "ctgy_like": "BLOCK", "sgmt_like": "BLOCK",
     "empty": "Nenhum instrumento de block trading (lote) encontrado "
              "para esta companhia."},
]
_BUCKET_IDS = [b["id"] for b in _EXTRA_BUCKETS]
_BUCKET_BY_ID = {b["id"]: b for b in _EXTRA_BUCKETS}

# [v2.2.1.1] the columns the Extra tables read — every entry PROBED
# (the catalog's real CSV carries all of them; the test fixtures and
# older DBs carry the ten v1 read — the SELECT asks for the
# intersection, never a "no such column").
_WANT_COLS = ("TckrSymb", "CrpnNm", "UndrlygTckrSymb1", "Asst", "ISIN",
              "SctyCtgyNm", "SgmtNm", "MktNm", "ExrcPric", "XprtnDt",
              "OptnStyle", "OptnTp", "TradgStartDt", "TradgEndDt")

# the stock-future ticker shape: ROOT + type-letter + MONTH-CODE + YY
# (ABEVOQ26 · ABEVOU26 · ABEVOV26 — the user's real examples). The
# month-code fence keeps a PETRAB1-style foreign root OUT (B is not a
# month code and the year is 2 digits — deepseek #7's exact probe).
_FUT_SHAPE = re.compile(r"^[A-Z]{3,6}[A-Z][FGHJKMNQUVX]\d{2}$")


def _root_of(ticker: str) -> str:
    """PETR4 → PETR (the issuer's root — the options/forwards
    convention: strip the trailing digit-suffix; units keep their 11
    (PETR11 → PETR), BDRs keep their 3x (AAPL34 → AAPL)."""
    t = (ticker or "").strip().upper()
    i = len(t)
    while i > 0 and t[i - 1].isdigit():
        i -= 1
    return t[:i] if i else t


def _norm_root(ticker: str) -> str:
    """[v2.2.1.1] the ISSUER root of an instrument ticker — strips
    the trailing digits AND the market suffix letters the non-common
    families carry (the odd-lot F: BBDC1F → BBDC · the block-lot
    M/Q: AGXY3M → AGXY · GFSA15F → GFSA). The plain digit strip alone
    left BBDC1F's root as BBDC1F (a trailing letter stops the strip —
    the whole Extra family mis-bucketed before)."""
    t = (ticker or "").strip().upper()
    t = t.rstrip("0123456789")
    # one market-suffix letter (F/M/Q) sitting right after a digit
    while len(t) > 1 and t[-1] in "FMQ" and len(t) > 1 and t[-2].isdigit():
        t = t[:-1].rstrip("0123456789")
    return t


def _row_in_root(r: dict[str, Any], root: str) -> bool:
    """[v2.2.1.1] the issuer-ownership fence (deepseek #7 / openai
    Finding A — "does PETR accidentally own PETRAB1-style foreign
    roots?"): the row belongs to the issuer when the issuer's root
    really owns the ticker, the underlying, the Asst, or (the futures'
    own shape) the ROOT+month-code ticker. A 4-letter prefix alone is
    discovery, never ownership."""
    if not root:
        return False
    for col in ("TckrSymb", "UndrlygTckrSymb1", "Asst"):
        v = str(r.get(col) or "").strip().upper()
        if v and _norm_root(v) == root:
            return True
    tk = str(r.get("TckrSymb") or "").strip().upper()
    if tk and _FUT_SHAPE.match(tk) and tk.startswith(root):
        return True
    return False


def _like(v: str | None) -> str:
    return "%" + " ".join(str(v or "").strip().upper().split()) + "%"


def _iso2br(v: Any) -> str:
    """ISO 'YYYY-MM-DD' → dd/mm/yyyy (pass-through otherwise)."""
    s = str(v or "").strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        try:
            return _dt.date(int(s[:4]), int(s[5:7]), int(s[8:10])) \
                .strftime("%d/%m/%Y")
        except ValueError:
            return s
    return s


def _br_float(v: Any) -> float | None:
    """[v2.2.1.1] the shared BR-number parser — numeric-first (a
    sqlite float, an API number, a dot-decimal "26.00"), the
    comma-PT-BR string second ("1.234,56"). The old _money_br stripped
    the dots BEFORE parsing, so a plain "26.00" read 2600 — a 100×
    exercise price (deepseek #2)."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _money_br(v: Any) -> str:
    """B3 sends exercise prices as comma-decimal strings ('26,00') —
    and the file/sqlite read can also be a plain float (26.0) or a
    dot-decimal ('26.00'): numeric-first (the _br_float rule)."""
    n = _br_float(v)
    if n is None:
        return "—" if v is None or str(v).strip() == "" else str(v)
    return "R$ " + _fmt_num(n, decimals=2)


def _pill(text: str, color: str | None, tooltip: str = "") -> dict[str, Any]:
    """A vocabulary pill cell — {text, pill} (the ins-pill contract:
    the hue's border + text, the same hue at ~8% alpha background)."""
    out: dict[str, Any] = {"text": text}
    if color:
        out["pill"] = color
    if tooltip:
        out["tooltip"] = tooltip
    return out


def _trades_latest(tickers: list[str]) -> dict[str, dict[str, Any]]:
    """[v2.2.1.1] the DAILY market read — trades.db
    (TradeInformationConsolidated) joined per TckrSymb, keeping each
    ticker's LATEST RptDt row: LastPric (último) · OscnPctg (oscilação)
    · NtlFinVol (volume R$) · TradQty. The user's own tip: "some of
    the trading data might be on trades.db for future as it has
    columns TckrSymb and ISIN to link and MinPric MaxPric
    TradAvrgPric LastPric OscnPctg RefPric TradQty FinInstrmQty
    NtlFinVol". A missing/locked DB answers {} (every column reads
    the honest '—', never a crash)."""
    out: dict[str, dict[str, Any]] = {}
    tks = sorted({str(t).strip().upper() for t in tickers if t})
    if not tks:
        return out
    try:
        from data_sources.b3.api.catalog import connect as _tr_connect
        conn = _tr_connect("trades", read_only=True)
    except Exception:
        return out
    try:
        for i in range(0, len(tks), 200):
            chunk = tks[i:i + 200]
            ph = ",".join("?" * len(chunk))
            rows = conn.execute(
                "SELECT TckrSymb, RptDt, LastPric, OscnPctg, NtlFinVol,"
                " TradQty FROM trades"
                f" WHERE TckrSymb IN ({ph})", chunk).fetchall()
            for r in rows:
                tk = str(r[0] or "").strip().upper()
                if not tk:
                    continue
                d = str(r[1] or "")
                prev = out.get(tk)
                if prev and str(prev.get("_d") or "") >= d:
                    continue     # keep the LATEST session per ticker
                out[tk] = {
                    "_d": d,
                    "last": _br_float(r[2]),
                    "osc": _br_float(r[3]),
                    "vol": _br_float(r[4]),
                    "qty": _br_float(r[5]),
                }
    except Exception:
        return out
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return out


def _trading_window(r: dict[str, Any]) -> str:
    """TradgStartDt → TradgEndDt as one compact 'Negociação' read."""
    s, e = _iso2br(r.get("TradgStartDt")), _iso2br(r.get("TradgEndDt"))
    if s == "—" or not s:
        return e if e and e != "—" else "—"
    if e == "—" or not e:
        return s
    return s + " → " + e


class ExtraService:
    """🧩 Extra tab — the non-common B3 instruments per company."""

    def __init__(self) -> None:
        # {root: (root_signature, classified, db_ok, company)} — a tiny
        # INSTANCE
        # memo (the registry's singleton shares it); the root key is the
        # v2.2.0.9 root-isolation rule (a WEBUI_DATA_ROOT switch must
        # never serve the previous root's probes). [v2.2.1.1] the memo
        # keeps the NEWEST entries (the old [:64] slice kept the OLDEST
        # — deepseek #4: once full, the entry just added sat at the
        # tail and was dropped by the very next insert, pinning the
        # first 64 tickers forever) and the classified scan is shared
        # by the capability probe AND every subtab payload (one read,
        # five answers — openai Finding B's five-scans probe).
        self._scan_memo: dict[str, tuple[str, dict[str, list], bool, str]] = {}


    # ── the catalog read ───────────────────────────────────────────────
    def _rows_for_root(self, root: str) -> tuple[list[dict[str, Any]], bool]:
        """Every instrument row whose Ticker, UNDERLYING or ASST starts
        with the issuer's root — ONE scan, grouped by TckrSymb (the
        full-snapshot catalog's duplicate rows collapse), post-fenced
        by the issuer-ownership rule (_row_in_root). Returns (rows,
        db_ok): a missing/locked DB answers ([], False) — the honest
        'unavailable' signal the visibility rule reads (never an
        empty-that-looks-like-no-data)."""
        if not root:
            return [], True
        try:
            conn = _instruments_connect("instruments", read_only=True)
        except Exception:
            return [], False
        try:
            avail = {r[1] for r in conn.execute(
                "PRAGMA table_info(instruments)").fetchall()}
            cols = [c for c in _WANT_COLS if c in avail] or \
                ["TckrSymb", "SctyCtgyNm", "SgmtNm", "MktNm"]
            # [v2.2.1.1] ASST JOINS THE DISCOVERY — the futures carry
            # their underlying on Asst (UndrlygTckrSymb1 reads empty for
            # them — the user's 'Ativo-objeto —' report); the OR chain
            # stays cheap (one scan) and the boundary post-filter owns
            # the ownership test.
            where = ["TckrSymb LIKE ?", "UndrlygTckrSymb1 LIKE ?"]
            params: list[Any] = [root + "%", root + "%"]
            if "Asst" in avail:
                where.append("Asst LIKE ?")
                params.append(root + "%")
            rows = conn.execute(
                "SELECT " + ", ".join(cols) + " FROM instruments"
                " WHERE " + " OR ".join(where) +
                " GROUP BY TckrSymb ORDER BY TckrSymb",
                params).fetchall()
            out = [dict(zip(cols, r)) for r in rows]
            # the issuer-ownership fence (PETRAB1 never rides PETR4)
            out = [r for r in out if _row_in_root(r, root)]
            return out, True
        except Exception:
            return [], False
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _classified(self, ticker: str) -> tuple[dict[str, list], bool, str]:
        """One scan, five buckets + the shared company-name fallback —
        the memoized read both capabilities() and every subtab ride.
        Returns (buckets, db_ok, company_name)."""
        root = _root_of((ticker or "").strip().upper())
        try:
            from data_sources._base.catalog import resolve_data_root
            sig = str(resolve_data_root()[0])
        except Exception:
            sig = ""
        hit = self._scan_memo.get(root)
        if hit and hit[0] == sig:
            return hit[1], hit[2], hit[3]
        rows, db_ok = self._rows_for_root(root)
        # the company-name fallback — the futures/receipts rows can
        # carry an empty CrpnNm while the SAME scan carries the
        # company's own share rows with the name (the user's
        # 'Empresa —' report on Stock Future); any row of this
        # root-fenced scan names the issuer.
        company = ""
        for r in rows:
            nm = str(r.get("CrpnNm") or "").strip()
            if nm:
                company = nm
                break
        buckets: dict[str, list] = {b["id"]: [] for b in _EXTRA_BUCKETS}
        for r in rows:
            c = str(r.get("SctyCtgyNm") or "").strip().upper()
            s = str(r.get("SgmtNm") or "").strip().upper()
            for b in _EXTRA_BUCKETS:
                ctgy = str(b["ctgy_like"] or "").strip().upper()
                sgmt = str(b["sgmt_like"] or "").strip().upper()
                # [v2.2.1.1] the predicates read PLAIN substrings (the
                # old %%-wrapped _like made in_sgmt vacuously True when
                # a bucket had no segment rule — deepseek #6)
                in_ctgy = bool(ctgy and ctgy in c)
                in_sgmt = bool(sgmt and sgmt in s)
                if b["id"] == "block_trading":
                    if in_ctgy or in_sgmt:
                        buckets[b["id"]].append(r)
                elif in_ctgy:
                    buckets[b["id"]].append(r)
        # the memo keeps the NEWEST entries (deepseek #4)
        self._scan_memo = dict(list(self._scan_memo.items())[-63:])
        self._scan_memo[root] = (sig, buckets, db_ok, company)
        return buckets, db_ok, company

    def _bucket_rows(self, ticker: str, bucket_id: str) -> list[dict]:
        buckets, _, _ = self._classified(ticker)
        return list(buckets.get(bucket_id) or [])

    # ── capabilities (the tab's own visibility probe) ──────────────────
    def capabilities(self, ticker: str) -> dict[str, Any]:
        """Which buckets have data — the page route's ONE cheap read
        (the Extra TAB renders only when any bucket answers).

        [v2.2.1.1] THE FAIL-OPEN CONTRACT (deepseek #1 / openai P1):
        a missing/locked instruments DB answers ``db_ok=False`` with
        ``any=None`` — the page route keeps the tab VISIBLE (the old
        fail-closed read hid the very tab whose empty message names
        the source to sync)."""
        tk = (ticker or "").strip().upper()
        buckets, db_ok, _company = self._classified(tk)
        if not db_ok:
            return {"any": None, "db_ok": False,
                    **{b["id"]: True for b in _EXTRA_BUCKETS},
                    **{b["id"] + "_count": 0 for b in _EXTRA_BUCKETS}}
        caps: dict[str, Any] = {"any": False, "db_ok": True}
        for b in _EXTRA_BUCKETS:
            n = len(buckets.get(b["id"]) or [])
            caps[b["id"]] = n > 0
            caps[b["id"] + "_count"] = n
            if n:
                caps["any"] = True
        return caps

    # ── the subtab payloads (FLAT contract) ────────────────────────────
    def _subtab(self, ticker: str, bucket_id: str) -> dict[str, Any]:
        tk = (ticker or "").strip().upper()
        b = _BUCKET_BY_ID.get(bucket_id)
        if not b:
            return error_payload(tk, "Subseção extra desconhecida.")
        _buckets, _db_ok, company = self._classified(tk)
        rows = list(_buckets.get(bucket_id) or [])

        # [v2.2.1.1] the daily market read — ONE trades.db pass for
        # the whole table (Último · Osc. % · Vol. R$)
        trades = _trades_latest([str(r.get("TckrSymb") or "") for r in rows])

        kpis: list[dict[str, Any]] = [
            kpi("Instrumentos", str(len(rows)),
                "Quantidade de instrumentos desta categoria cujo ticker "
                "ou ativo-objeto pertence à companhia (deduplicados — "
                "o catálogo da B3 é um snapshot diário)."),
            kpi("Categoria B3", b["label"].split(" ", 1)[-1] if " " in b["label"] else b["label"],
                "SctyCtgyNm — a classificação do instrumento no catálogo "
                "da B3 (InstrumentsConsolidated)."),
        ]
        # the nearest expiration (the most actionable read)
        exps = sorted({str(r.get("XprtnDt") or "").strip()
                       for r in rows
                       if str(r.get("XprtnDt") or "").strip()
                       and str(r.get("XprtnDt")).strip() >= "1900-01-01"})
        if exps:
            kpis.append(kpi("Próximo vencimento", _iso2br(exps[0]),
                            "O vencimento mais próximo entre os "
                            "instrumentos listados (XprtnDt)."))
        # the daily market read's own honest pill — how many of this
        # bucket actually traded the last session (the futures' data
        # lives in trades.db; receipts/rights lots can be quiet)
        with_trades = sum(1 for r in rows
                          if trades.get(str(r.get("TckrSymb") or "")))
        if rows and with_trades:
            kpis.append(kpi(
                "Negociados (último pregão)",
                str(with_trades) + " de " + str(len(rows)),
                "Instrumentos com negócios no último pregão sincronizado "
                "da fonte b3-api-trades (TradeInformationConsolidated) — "
                "Último · Osc. % · Vol. R$ vêm de lá."))

        sections: list[dict[str, Any]] = []

        columns = ["Ticker", "Categoria", "Segmento", "Mercado",
                   "Exercício", "Vencimento", "Tipo", "Estilo",
                   "Ativo-objeto", "ISIN", "Negociação",
                   "Último", "Osc.", "Vol. (R$)", "Empresa"]
        trows = []
        for r in rows:
            tk = str(r.get("TckrSymb") or "—")
            tr = trades.get(tk) or {}
            # [v2.2.1.1] Ativo-objeto — UndrlygTckrSymb1 with the Asst
            # fallback (the futures carry their underlying on Asst)
            und = str(r.get("UndrlygTckrSymb1") or "").strip() or \
                str(r.get("Asst") or "").strip() or "—"
            nm = str(r.get("CrpnNm") or "").strip() or company or "—"
            last = tr.get("last")
            osc = tr.get("osc")
            row = [
                {"text": tk,
                 "tooltip": "A página deste instrumento (a categoria "
                            "não-comum ainda não tem página própria)."},
                str(r.get("SctyCtgyNm") or "—"),
                _pill(str(r.get("SgmtNm") or "—"),
                      _sgmt_color(r.get("SgmtNm")),
                      "SgmtNm — o segmento de negociação (o vocabulário "
                      "de segmentos da B3 pinta o valor)."),
                _pill(str(r.get("MktNm") or "—"),
                      _mkt_color(r.get("MktNm")),
                      "MktNm — o mercado (o vocabulário de mercados da "
                      "B3 pinta o valor)."),
                _money_br(r.get("ExrcPric")),
                _iso2br(r.get("XprtnDt")),
                str(r.get("OptnTp") or "—"),
                str(r.get("OptnStyle") or "—"),
                und,
                _pill(str(r.get("ISIN") or "—"),
                      _isin_color(r.get("ISIN")),
                      "ISIN — o código do instrumento (a paleta por tipo "
                      "pinta o valor)."),
                _trading_window(r),
                ({"text": _fmt_num(last, decimals=2),
                  "price": _price_pill(last)} if last is not None else "—"),
                ({"text": _fmt_num(osc, decimals=2) + "%",
                  "cls": ("val-pos" if osc > 0 else
                          "val-neg" if osc < 0 else "")}
                 if osc is not None else "—"),
                (_fmt_num(tr.get("vol"), decimals=0)
                 if tr.get("vol") is not None else "—"),
                nm,
            ]
            trows.append(row)
        if trows:
            sections.append(table_section(
                "Instrumentos", columns, trows,
                note="Catálogo B3 (InstrumentsConsolidated) deduplicado "
                     "por ticker — o ticker, o ativo-objeto ou o Asst "
                     f"pertence à companhia ({tk}); Último · Osc. % · "
                     "Vol. R$ vêm do último pregão da fonte b3-api-trades "
                     "(trades.db) quando o instrumento negociou."))
        else:
            sections.append(table_section(
                "Instrumentos", columns, [],
                note=b["empty"]))

        # [v2.2.1.0] RIGHTS carries the subscriptions events — the B3
        # dividends DB's own table (the richest per-event read: %, preço
        # de subscrição, períodos). The page's own Proventos tab reads
        # the same source; here it is the RIGHTS context.
        # [v2.2.1.1] the event's own CLASS rides the first column and
        # the rows deduplicate (the user's BBDC3 example showed every
        # event 3× — the share classes each carry the same event and
        # the plain root-LIKE read them all without naming which class).
        if bucket_id == "rights":
            sub_rows = self._subscriptions_for(tk)
            if sub_rows:
                sections.append(table_section(
                    "Histórico de subscrições (B3)",
                    ["Classe", "Aprovado em", "Data com", "Proporção",
                     "Preço/sub", "Prazo final", "Período de negociação",
                     "ISIN emitido"],
                    sub_rows,
                    note="Eventos de subscrição da companhia — a tabela "
                         "subscriptions da fonte dividendos (B3); a "
                         "Classe é o ativo-objeto do evento (ON/PN/UNIT) "
                         "e a proporção é o % do posicionamento que "
                         "subscreve (ex.: 20% = 1 direito a cada 5 "
                         "ações)."))
                kpis.append(kpi(
                    "Eventos de subscrição", str(len(sub_rows)),
                    "A quantidade de eventos de subscrição registrados "
                    "para a companhia (fonte dividendos — B3)."))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    def _subscriptions_for(self, ticker: str) -> list[list[Any]]:
        root = _root_of(ticker)
        try:
            from data_sources.b3.dividends.catalog import connect as _div_connect
        except Exception:
            return []
        try:
            conn = _div_connect(read_only=True)
        except Exception:
            return []
        try:
            rows = conn.execute(
                "SELECT DISTINCT ticker, approved_on, last_date_prior,"
                " percentage, price_unit, subscription_date,"
                " trading_period, asset_issued FROM subscriptions"
                " WHERE ticker LIKE ? OR ticker = ?"
                " ORDER BY COALESCE(approved_on, '') DESC,"
                " ticker, asset_issued",
                (root + "%", ticker),
            ).fetchall()
        except Exception:
            return []
        finally:
            try:
                conn.close()
            except Exception:
                pass
        out = []
        for r in rows:
            pct = r[3]
            pct_br = _fmt_num(pct, decimals=2) + "%" if pct is not None else "—"
            out.append([
                str(r[0] or "—"),
                _iso2br(r[1]),
                _iso2br(r[2]),
                pct_br,
                _money_br(r[4]),
                _iso2br(r[5]),
                str(r[6] or "—"),
                str(r[7] or "—"),
            ])
        return out

    # the registry's bound methods (register("extra:<sub>", …))
    def stock_futures(self, ticker: str) -> dict[str, Any]:
        return self._subtab(ticker, "stock_futures")

    def receipts(self, ticker: str) -> dict[str, Any]:
        return self._subtab(ticker, "receipts")

    def rights(self, ticker: str) -> dict[str, Any]:
        return self._subtab(ticker, "rights")

    def warrants(self, ticker: str) -> dict[str, Any]:
        return self._subtab(ticker, "warrants")

    def block_trading(self, ticker: str) -> dict[str, Any]:
        return self._subtab(ticker, "block_trading")
