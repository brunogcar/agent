"""webui/services/extra.py — the company page's Extra tab data service.

[v2.2.1.0] THE NON-COMMON INSTRUMENTS TAB (the user's ask: "i want to
add an Extra tab page, for non common situations have subtabs, where we
have from SctyCtgyNm STOCK FUTURE, RECEIPTS, RIGHTS, WARRANT and Block
Trading with SgmtNm = CASH. also from SgmtNm Equity Block Trading Lot
is another non common case").

The B3 instruments catalog (``memory_db/b3/instruments.db`` — the
b3-api-instruments source) carries every listed instrument with its
``SctyCtgyNm`` (security category) and ``SgmtNm`` (segment). The
COMMON read (SHARES / BDR / UNIT / FUNDS / ETF …) is served by the
other company tabs; this service collects the NON-COMMON situations
that share the company's underlying root:

  stock_futures → SctyCtgyNm 'STOCK FUTURE' (contracts on the spot
                  share — the roll calendar lives in the derivatives
                  tables when synced)
  receipts      → SctyCtgyNm 'RECEIPTS' (subscription receipts)
  rights        → SctyCtgyNm 'RIGHTS' (subscription rights — enriched
                  with the B3 subscriptions events table, the richest
                  per-event source: %, preço de subscrição, prazos)
  warrants      → SctyCtgyNm 'WARRANT'
  block_trading → the SgmtNm-driven non-common case: 'Equity Block
                  Trading Lot' (and any SctyCtgyNm/SgmtNm carrying
                  'BLOCK' — the wholesale/auction book)

HONEST VISIBILITY (the user's rule): "those pages (tabs) as are not
common, should be not hidden just when those have data" — the tab
itself only RENDERS when the company has instruments in ANY of the
five buckets (``capabilities()`` — the cheap probe the page route
calls once per company); each SUBTAB renders its own honest empty
when its bucket is empty. The deep links stay live either way (a
bookmark never 404s — the fragment endpoint answers the honest
"nenhum … encontrado" payload).

Every subtab returns the v1.7 FLAT contract payload
(``{"ticker", "status": "ok", "kpis"?, "sections"}``) and renders
through the generic renderer (loadExtraSubtab → PageGrids.kpis +
valSectionsHtml in app.js) — no custom client code beyond the loader.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from webui.adapters.contract import (
    error_payload,
    kpi,
    table_section,
)
from webui.services._fmt import fmt_date as _fmt_date, fmt_num as _fmt_num

# ── the data layer ─────────────────────────────────────────────────────────
from data_sources.b3.api.catalog import connect as _instruments_connect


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


def _root_of(ticker: str) -> str:
    """PETR4 → PETR (the issuer's root — the options/forwards
    convention: strip the trailing digit-suffix; units keep their 11
    (PETR11 → PETR), BDRs keep their 3x (AAPL34 → AAPL)."""
    t = (ticker or "").strip().upper()
    i = len(t)
    while i > 0 and t[i - 1].isdigit():
        i -= 1
    return t[:i] if i else t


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


def _money_br(v: Any) -> str:
    """B3 sends exercise prices as comma-decimal strings ('26,00')."""
    if v is None or str(v).strip() == "":
        return "—"
    try:
        return "R$ " + _fmt_num(float(str(v).replace(".", "")
                                   .replace(",", ".")), decimals=2)
    except (TypeError, ValueError):
        return str(v)


class ExtraService:
    """🧩 Extra tab — the non-common B3 instruments per company."""

    def __init__(self) -> None:
        # {ticker: (root_signature, capabilities)} — a tiny INSTANCE memo
        # (the registry's singleton shares it); the root key is the
        # v2.2.0.9 root-isolation rule (a WEBUI_DATA_ROOT switch must
        # never serve the previous root's probes).
        self._cap_memo: dict[str, tuple[str, dict[str, Any]]] = {}

    # ── the catalog read ───────────────────────────────────────────────
    def _rows_for_root(self, root: str) -> list[dict[str, Any]]:
        """Every instrument row whose Ticker or UNDERLYING starts with
        the issuer's root — one indexed-ish scan, filtered client-side
        of SQL by nothing (the caller buckets by category/segment)."""
        if not root:
            return []
        try:
            conn = _instruments_connect("instruments", read_only=True)
        except FileNotFoundError:
            return []
        except Exception:
            return []
        try:
            rows = conn.execute(
                "SELECT TckrSymb, CrpnNm, UndrlygTckrSymb1, SctyCtgyNm,"
                " SgmtNm, MktNm, ExrcPric, XprtnDt, OptnStyle, OptnTp"
                " FROM instruments"
                " WHERE TckrSymb LIKE ? OR UndrlygTckrSymb1 LIKE ?"
                " ORDER BY TckrSymb",
                (root + "%", root + "%"),
            ).fetchall()
            cols = ("TckrSymb", "CrpnNm", "UndrlygTckrSymb1", "SctyCtgyNm",
                    "SgmtNm", "MktNm", "ExrcPric", "XprtnDt", "OptnStyle",
                    "OptnTp")
            return [dict(zip(cols, r)) for r in rows]
        except Exception:
            return []
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _bucket_rows(self, ticker: str, bucket_id: str) -> list[dict]:
        b = _BUCKET_BY_ID.get(bucket_id) or {}
        root = _root_of(ticker)
        rows = self._rows_for_root(root)
        ctgy = _like(b.get("ctgy_like"))
        sgmt = _like(b.get("sgmt_like"))
        out = []
        for r in rows:
            c = str(r.get("SctyCtgyNm") or "").strip().upper()
            s = str(r.get("SgmtNm") or "").strip().upper()
            in_ctgy = bool(ctgy and c and ctgy.strip("%") in c)
            in_sgmt = bool(sgmt and s and sgmt.strip("%") in s)
            if bucket_id == "block_trading":
                if in_ctgy or in_sgmt:
                    out.append(r)
            elif in_ctgy and (not sgmt or in_sgmt):
                out.append(r)
        return out

    # ── capabilities (the tab's own visibility probe) ──────────────────
    def capabilities(self, ticker: str) -> dict[str, Any]:
        """Which buckets have data — the page route's ONE cheap read
        (the Extra TAB renders only when any bucket answers)."""
        try:
            from data_sources._base.catalog import resolve_data_root
            sig = str(resolve_data_root()[0])
        except Exception:
            sig = ""
        tk = (ticker or "").strip().upper()
        memo = self._cap_memo.get(tk)
        if memo and memo[0] == sig:
            return memo[1]
        caps: dict[str, Any] = {"any": False}
        for b in _EXTRA_BUCKETS:
            n = len(self._bucket_rows(tk, b["id"]))
            caps[b["id"]] = n > 0
            caps[b["id"] + "_count"] = n
            if n:
                caps["any"] = True
        self._cap_memo = {k: v for k, v in list(self._cap_memo.items())[:64]}
        self._cap_memo[tk] = (sig, caps)
        return caps

    # ── the subtab payloads (FLAT contract) ────────────────────────────
    def _subtab(self, ticker: str, bucket_id: str) -> dict[str, Any]:
        tk = (ticker or "").strip().upper()
        b = _BUCKET_BY_ID.get(bucket_id)
        if not b:
            return error_payload(tk, "Subseção extra desconhecida.")
        rows = self._bucket_rows(tk, bucket_id)
        kpis: list[dict[str, Any]] = [
            kpi("Instrumentos", str(len(rows)),
                "Quantidade de instrumentos desta categoria cujo ticker "
                "ou ativo-objeto pertence à companhia."),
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
        sections: list[dict[str, Any]] = []

        columns = ["Ticker", "Categoria", "Segmento", "Mercado",
                   "Exercício", "Vencimento", "Tipo", "Estilo",
                   "Ativo-objeto", "Empresa"]
        trows = []
        for r in rows:
            trows.append([
                {"text": str(r.get("TckrSymb") or "—"),
                 "tooltip": "A página deste instrumento (a categoria "
                            "não-comum ainda não tem página própria)."},
                str(r.get("SctyCtgyNm") or "—"),
                str(r.get("SgmtNm") or "—"),
                str(r.get("MktNm") or "—"),
                _money_br(r.get("ExrcPric")),
                _iso2br(r.get("XprtnDt")),
                str(r.get("OptnTp") or "—"),
                str(r.get("OptnStyle") or "—"),
                str(r.get("UndrlygTckrSymb1") or "—"),
                str(r.get("CrpnNm") or "—"),
            ])
        if trows:
            sections.append(table_section(
                "Instrumentos", columns, trows,
                note="Catálogo B3 (InstrumentsConsolidated) — o ticker "
                     "ou o ativo-objeto pertence à companhia "
                     f"({tk})."))
        else:
            sections.append(table_section(
                "Instrumentos", columns, [],
                note=b["empty"]))

        # [v2.2.1.0] RIGHTS carries the subscriptions events — the B3
        # dividends DB's own table (the richest per-event read: %, preço
        # de subscrição, períodos). The page's own Proventos tab reads
        # the same source; here it is the RIGHTS context.
        if bucket_id == "rights":
            sub_rows = self._subscriptions_for(tk)
            if sub_rows:
                sections.append(table_section(
                    "Histórico de subscrições (B3)",
                    ["Aprovado em", "Data com", "Proporção",
                     "Preço/sub", "Prazo final", "Período de negociação",
                     "ISIN emitido"],
                    sub_rows,
                    note="Eventos de subscrição da companhia — a tabela "
                         "subscriptions da fonte dividendos (B3); a "
                         "proporção é o % do posicionamento que "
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
                "SELECT ticker, approved_on, last_date_prior, percentage,"
                " price_unit, subscription_date, trading_period,"
                " asset_issued FROM subscriptions"
                " WHERE ticker LIKE ? OR ticker = ?"
                " ORDER BY COALESCE(approved_on, '') DESC",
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
