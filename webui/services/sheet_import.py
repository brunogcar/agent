"""webui/services/sheet_import.py -- [v2.0.11 fix 1] CSV/XLSX tx import.

The user's ask: "make a button to import from those csv or xlsx like
the exemples i uploaded" (upload/Transaçoes.csv · upload/Transaçoes.xlsx
— the header ``Ticket, Data Compra, Quantidade, Valor Compra``: one row
per monthly buy of BOVA11/SMAL11/IVVB11) BESIDES the existing
📥 Importar nota (the broker PDF).

This module owns the PARSE (the dry-run preview); the WRITE is
PortfolioService.import_spreadsheet (the import_nota pattern: validate
every row first, one atomic save, the notas registry row so ↩️ Desfazer
removes the whole import in one click and the same file is refused on
a second import — the dedup key is ("PLANILHA", filename, "")).

Design notes:
  - Column names are matched by SYNONYMS (normalized: lowercased,
    accent-stripped, non-alphanumerics collapsed): the user's own file
    writes "Ticket" (not "Ticker") and "Valor Compra"; a sibling export
    may write "Preço" or "Valor Unitário". Missing columns are named
    in the error (the ask is a working preview, not a guess).
  - Numbers read PT-BR ("R$ 213,75", "1.234,56") and EN ("213.75")
    plus native Excel numerics; a lone dot is a decimal only when it
    has 1–2 digits behind it (the qty column never carries thousands
    separators in practice; "1.234" reads as 1234 there).
  - Dates read dd/mm/yyyy, dd-mm-yyyy, yyyy-mm-dd and native Excel
    datetime cells (openpyxl returns date/datetime objects).
  - A planilha of buys needs no Operação column — every row imports as
    ✅ compra; when a Tipo/Operação/C-V column IS present, compra/c/buy
    → buy and venda/v/sell → sell.
  - The parse is a PURE function of the bytes: no store access, no
    write, safe to run on the threadpool.
"""
from __future__ import annotations

import base64
import binascii
import csv
import io
import re
import unicodedata
from datetime import date as _date, datetime as _datetime
from typing import Any

from webui.services._fmt import brl2 as _brl2, fmt_date as _fmt_date

_MAX_ROWS = 5000          # a real sheet is ~100 rows; 5000 is the guard
_MAX_FILE_BYTES = 5 * 1024 * 1024   # the nota PDF's own limit

_TICKER_RE = re.compile(r"^[A-Z0-9]{4,8}$")
_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BR_DATE_RE = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")


# ── normalization helpers ───────────────────────────────────────────────────

def _norm(s: Any) -> str:
    """lowercase + accent-strip + collapse non-alphanumerics — the
    synonym key ("Data Compra" → "datacompra")."""
    t = unicodedata.normalize("NFKD", str(s or ""))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", t.lower())


# Column synonyms — the FIRST match in the header row wins. The user's
# exact header ("Ticket, Data Compra, Quantidade, Valor Compra") sits in
# each list's first entries; the siblings cover the common exports.
_TICKER_COLS = ["ticket", "ticker", "ativo", "codigodoativo", "codigo",
               "cod", "papel", "acao", "simbolo"]
_DATE_COLS = ["datacompra", "data", "datadacompra", "datadonegocio",
              "datanegociacao", "dataoperacao", "datadoperacao",
              "datacom", "datavencimento"]
_QTY_COLS = ["quantidade", "qtd", "qtde", "quant", "quantdeacoes",
             "numeroacoes", "qtdeacoes"]
_PRICE_COLS = ["valorcompra", "valor", "preco", "valorunitario",
               "precounitario", "valordacao", "precodecompra",
               "valorporacao", "cotacao", "precor"]
_TYPE_COLS = ["operacao", "tipo", "cv", "lado", "sentido", "tipodeoperacao",
              "compravenda"]
_FEES_COLS = ["taxas", "custos", "custostotais", "taxasecustos",
              "taxasdecusto", "custosoperacionais"]
# [v2.0.14] The TOTAL column (deepseek 4): a "Ticket, Data, Quantidade,
# Valor Total" export (no unit price) is a COMMON sheet shape — the
# docstring always promised "a derivable total" that the code never
# derived. "Valor Total" rides its own synonyms (exact, normalized —
# it can never collide with the unit-price "valor").
_TOTAL_COLS = ["valortotal", "valortotaldavenda", "valortotaldacompra",
               "valordoperacao", "valortotaloperacao", "montante"]

# [v2.0.14] THE OPERAÇÃO RULES (claude 2 — reproduced: "Estorno de
# compra" booked a BUY): "cv" leaves the VALUE word set (it stays a
# HEADER synonym — as a value it says "compra E venda", neither side;
# "C/V" normalizes to "cv" and now reads a row error), "compras"/
# "vendas" join the exact sets, and any value carrying estorno/
# cancel/devolução/reversão (or "não"/"nao" — "Não houve compra") is a
# REVERSAL/NEGATION, never a trade — the exact-words + the unambiguous
# containment read below send it to the row error ("operação inválida").
_BUY_WORDS = {"compra", "comprar", "compras", "c", "buy", "b"}
_SELL_WORDS = {"venda", "vender", "vendas", "v", "sell", "s"}
_REJECT_SUBSTRINGS = ("estorno", "cancel", "devolu", "revert",
                      "revers", "nao")
# [v2.0.16] mistral's Round-F micro — the dead "naohouve" twin is gone:
# _norm strips accents, so "nao" already covers "não houve compra"
# (any string containing "naohouve" contains "nao" — the entry could
# never match anything its shorter twin had not already caught).
# _norm strips accents first — the "não"/"nao" pair above covers both.


def _clean_num(raw: Any) -> float | None:
    """PT-BR/EN number → float ("R$ 213,75" → 213.75, "1.234,56" →
    1234.56, "213.75" → 213.75, native numerics pass through)."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"(?i)^(r\$|us\$|brl|usd)\s*", "", s).strip()
    s = s.replace(" ", "").replace("\u00a0", "")
    s = re.sub(r"[^0-9.,\-]", "", s)
    if not s or not re.search(r"\d", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "," in s and "." in s:
        # [v2.0.16] deepseek 2 — BOTH separators present: the RIGHTMOST
        # one is the decimal. EN "1,234.56" and pt-BR "1.234,56" both
        # read right; the old comma-first branch read EN "1,234.56" as
        # 1.23456 — a 1000× corruption on EN-formatted XLSX sheets.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        # [v2.1.2] qwen 2 — multi-dot WITHOUT a comma is only the STRICT
        # pt-BR thousands form (1-3 digits, then groups of exactly 3:
        # "1.234.567" = 1234567). Anything else ("1.234.56", "1.2345.6",
        # a PDF-paste fragment) FAILS CLOSED (None → the row error the
        # field's own missing-value path raises) — silently stripping
        # every dot booked a 1000× position.
        if not re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            return None
        s = s.replace(".", "")
    # a lone dot: decimal only when 1–2 digits follow (else thousands)
    elif "." in s:
        head, _, tail = s.partition(".")
        # [v2.0.15] deepseek 2 — the same >= 1 guard _clean_price already
        # carries: "0.500" is a sub-unit decimal (0.5 — a fractional
        # quantity or a 2-decimal price), never a thousands form (500
        # would be written "500"); only integer parts >= 1 can be
        # thousands ("1.500" → 1500).
        # [v2.0.16] openai 1 + mistral G-O3 — the tail must be EXACTLY
        # three digits: the v2.0.15 `> 2` twin still read a 4-decimal
        # unit-scale quantity ("1.2345" cotas — the FI/fund fractional
        # form the preview's own 4-decimal Qtd renders) as 12345, a
        # 10.000× position. A thousands separator always carries
        # EXACTLY 3 digits ("1.500" = 1500; "12.345" = 12345); a
        # 4-digit tail is a decimal. Mirrors _clean_price's own rule.
        if (len(tail) == 3 and head.isdigit() and int(head) >= 1):
            s = head + tail
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _clean_int(raw: Any) -> float | None:
    """Quantity: a whole number (int-like; 1.000 reads as 1000)."""
    v = _clean_num(raw)
    if v is None or v <= 0 or v > 1e12:
        return None
    return v


def _clean_price(raw: Any) -> float | None:
    """[v2.0.14] A PRICE/TOTAL read (deepseek 5) — role-aware lone-dot:

    Decimal UNLESS it is exactly the PT-BR thousands form (one dot,
    3 digits after it, integer part ≥ 1):
      "1.234"  → 1234.0    (thousands — a R$ 1.234 stock price)
      "1.23"   → 1.23      (a 2-decimal price)
      "1.2345" → 1.2345    (a 4-decimal fund/ETF unit price)
      "0.123"  → 0.123     (integer part < 1 — always decimal)

    The qty rule's ``len(tail) > 2 → strip the dot`` reads "1.2345" as
    12345 — right for quantities, thousandfold-wrong for a unit price.
    "R$" prefixes, pt-BR "1.234,56" and EN "1,234.56" pass through the
    same as _clean_num.
    """
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = re.sub(r"(?i)^(r\$|us\$|brl|usd)\s*", "", str(raw).strip()).strip()
    s = s.replace(" ", "").replace("\u00a0", "")
    s = re.sub(r"[^0-9.,\-]", "", s)
    if not s or not re.search(r"\d", s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "," in s and "." in s:
        # [v2.0.16] deepseek 2 — BOTH separators: the RIGHTMOST one is
        # the decimal (the same rightmost rule as _clean_num; the old
        # comma-first branch read EN "1,234.56" as 1.23456 — 1000× off).
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        # [v2.1.2] qwen 2 — the SAME fail-closed rule _clean_num carries:
        # multi-dot without a comma must be the strict pt-BR thousands
        # form ("1.234.567"); anything else fails closed instead of
        # booking a 1000× price/total.
        if not re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            return None
        s = s.replace(".", "")
    elif s.count(".") == 1:
        head, _, tail = s.partition(".")
        if head.isdigit() and len(tail) == 3 and int(head) >= 1:
            s = head + tail       # the 3-digit thousands form
        # else: keep the dot — a genuine decimal read
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _clean_date(raw: Any) -> str | None:
    """dd/mm/yyyy | dd-mm-yyyy | yyyy-mm-dd | datetime → ISO."""
    if raw is None:
        return None
    if isinstance(raw, _datetime):
        return raw.date().isoformat()
    if isinstance(raw, _date):
        return raw.isoformat()
    s = str(raw).strip()
    if not s:
        return None
    m = _BR_DATE_RE.match(s)
    if m:
        d, mo, y = (int(g) for g in m.groups())
        try:
            return _date(y, mo, d).isoformat()
        except ValueError:
            return None
    if _ISO_RE.match(s):
        try:
            return _date.fromisoformat(s).isoformat()
        except ValueError:
            return None
    # Excel serial (rare — openpyxl already converts; a plain-text
    # serial still works): days since 1899-12-30.
    if re.match(r"^\d{5}(\.\d+)?$", s):
        try:
            return (_date(1899, 12, 30)
                    + __import__("datetime").timedelta(days=float(s))
                    ).isoformat()
        except (ValueError, OverflowError):
            return None
    return None


def _clean_ticker(raw: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(raw or "")).upper()


def _clean_type(raw: Any) -> str | None:
    """Operação column value → "buy"/"sell" (None = row error).

    [v2.0.14] The claude-2 rework (he reproduced "Estorno de compra"
    booking a BUY — the v2.0.13 integrity rule's own class of
    corruption, one layer down): the exact sets lost "cv" (as a VALUE
    it names both sides — the column HEADER keeps it), gained the
    plurals; any value carrying a reversal/negation word is rejected
    (None → the row error); the containment fallback survives ONLY
    for unambiguous phrasal values ("compra à vista" → buy, "venda à
    vista" → sell) — both words present ("venda e compra") reads the
    row error (a day-trade row cannot be one book row).
    """
    t = _norm(raw)
    if not t:
        return None
    if any(w in t for w in _REJECT_SUBSTRINGS):
        return None         # estorno/cancelamento/devolução — never a trade
    if t in _BUY_WORDS:
        return "buy"
    if t in _SELL_WORDS:
        return "sell"
    has_buy, has_sell = "compra" in t, "venda" in t
    if has_buy and not has_sell:
        return "buy"
    if has_sell and not has_buy:
        return "sell"
    return None


# ── the readers (bytes → header + data rows) ────────────────────────────────

def _read_csv(data: bytes) -> list[list[Any]]:
    """CSV → rows (delimiter sniffed ; , or tab; encoding utf-8 →
    latin-1 fallback — Excel-pt-BR exports latin-1 with ';' often)."""
    last_err: Exception | None = None
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = data.decode(enc)
        except (UnicodeDecodeError, LookupError) as e:
            last_err = e
            continue
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
            delim = dialect.delimiter
        except csv.Error:
            delim = ";" if text.count(";") > text.count(",") else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        if rows:
            return rows
    if last_err is not None:      # pragma: no cover - decode paranoia
        raise ValueError(f"não foi possível decodificar o CSV ({last_err})")
    return []


def _read_xlsx(data: bytes) -> list[list[Any]]:
    """XLSX → rows (openpyxl, first sheet, values-only)."""
    try:
        from openpyxl import load_workbook
    except ImportError:  # pragma: no cover - openpyxl is a dep
        raise ValueError("o leitor de .xlsx (openpyxl) não está instalado")
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def _find_header(rows: list[list[Any]]) -> tuple[int, dict[str, int]] | None:
    """The first row (within the first 25) that maps ticker + date +
    qty (+ price, or a TOTAL column the preview derives a price from —
    [v2.0.14] deepseek 4: the docstring always promised "a derivable
    total" that the code never derived) — column indexes by role."""
    for i, row in enumerate(rows[:25]):
        cols: dict[str, int] = {}
        for ci, cell in enumerate(row):
            n = _norm(cell)
            if not n:
                continue
            if "ticker" not in cols and n in _TICKER_COLS:
                cols["ticker"] = ci
            elif "date" not in cols and n in _DATE_COLS:
                cols["date"] = ci
            elif "qty" not in cols and n in _QTY_COLS:
                cols["qty"] = ci
            elif "price" not in cols and n in _PRICE_COLS:
                cols["price"] = ci
            elif "total" not in cols and n in _TOTAL_COLS:
                cols["total"] = ci
            elif "type" not in cols and n in _TYPE_COLS:
                cols["type"] = ci
            elif "fees" not in cols and n in _FEES_COLS:
                cols["fees"] = ci
        if "ticker" in cols and "date" in cols and "qty" in cols and \
                ("price" in cols or "total" in cols):
            return i, cols
    return None


# ── the preview (parse + validate, NO write) ─────────────────────────────────

def preview_spreadsheet(file_b64: str, filename: str) -> dict[str, Any]:
    """base64 CSV/XLSX → the import preview (rows + summary + errors).

    Every row validates standalone (ticker B3, date ≤ today, qty > 0,
    price ≥ 0); the COMMIT re-validates against the store (account
    exists, sell-side position guards) — this parse is the advisory
    dry-run, exactly the nota preview's contract.
    """
    fn = str(filename or "planilha").strip() or "planilha"
    raw = str(file_b64 or "").strip()
    if not raw:
        return {"ok": False, "_error": "Arquivo vazio — selecione um "
                                       "arquivo .csv ou .xlsx."}
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return {"ok": False, "_error": "Arquivo inválido — não foi "
                                       "possível decodificar o conteúdo."}
    if not data:
        return {"ok": False, "_error": "Arquivo vazio."}
    if len(data) > _MAX_FILE_BYTES:
        return {"ok": False, "_error": "Arquivo muito grande (limite "
                                       "5 MB)."}
    low = fn.lower()
    try:
        if low.endswith(".xlsx") or low.endswith(".xlsm"):
            rows = _read_xlsx(data)
        elif low.endswith(".csv") or low.endswith(".txt"):
            rows = _read_csv(data)
        elif data[:2] == b"PK":          # xlsx without the extension
            rows = _read_xlsx(data)
        else:
            rows = _read_csv(data)
    except ValueError as e:
        return {"ok": False, "_error": f"Não foi possível ler o arquivo: "
                                        f"{e}."}
    except Exception as e:  # noqa: BLE001 — parse must answer, not 500
        return {"ok": False, "_error": f"Não foi possível ler o arquivo "
                                        f"({type(e).__name__})."}

    # empty trailing rows are common in hand-made sheets
    rows = [r for r in rows
            if any(str(c or "").strip() for c in (r or []))]
    if not rows:
        return {"ok": False, "_error": "A planilha está vazia."}

    found = _find_header(rows)
    if found is None:
        return {"ok": False,
                "_error": "Cabeçalho não encontrado — a planilha precisa "
                          "das colunas Ticket/Ticker, Data (Compra) e "
                          "Quantidade (ex.: Ticket, Data Compra, "
                          "Quantidade, Valor Compra)."}
    hidx, cols = found
    if "price" not in cols and "total" not in cols:
        return {"ok": False,
                "_error": "Coluna de valor/preço não encontrada — use "
                          "\"Valor Compra\", \"Valor\", \"Preço\" ou "
                          "\"Valor Unitário\" — ou uma coluna \"Valor "
                          "Total\" (o preço por ação é derivado: total "
                          "÷ quantidade)."}

    # [v2.0.13] NO SILENT TRUNCATION (the external review round's
    # openai 1.3 / mistral D-O2): the old slice kept the first 5.000
    # rows and THREW the rest away with no warning — a 6.200-row
    # export imported 5.000, the commit REGISTERED the filename (the
    # dedup key), and the remaining 1.200 rows were locked out
    # unless the whole import was undone. Refusing the preview is the
    # honest read: the user splits the file in two (two names, two
    # imports) instead of silently losing a fifth of the history.
    data_rows = rows[hidx + 1:]
    if not data_rows:
        return {"ok": False, "_error": "Nenhuma linha de dados após o "
                                        "cabeçalho."}
    if len(data_rows) > _MAX_ROWS:
        _br_int = lambda n: f"{n:,}".replace(",", ".")  # noqa: E731
        return {"ok": False,
                "_error": f"Planilha com {_br_int(len(data_rows))} linhas "
                          f"de dados — o limite é {_br_int(_MAX_ROWS)}. "
                          "Divida o arquivo em partes (dois arquivos com "
                          "nomes diferentes) e importe cada parte."}

    out_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    n_ok = 0
    tickers: set[str] = set()
    dates: list[str] = []
    total = 0.0
    total_fees = 0.0          # [v2.0.14] deepseek 11 — the summary's own
    for i, row in enumerate(data_rows):
        line = hidx + 2 + i       # 1-based sheet line (header included)
        tk = _clean_ticker(row[cols["ticker"]] if len(row) > cols["ticker"] else "")
        dt = _clean_date(row[cols["date"]] if len(row) > cols["date"] else None)
        qty = _clean_int(row[cols["qty"]] if len(row) > cols["qty"] else None)
        # [v2.0.14] THE PRICE READ (deepseek 5): role-aware — a lone dot
        # reads DECIMAL unless it is the 3-digit thousands form
        # ("1.2345" is a 4-decimal unit price, not 12345). The TOTAL
        # column uses the same read.
        price = (_clean_price(row[cols["price"]])
                 if "price" in cols and len(row) > cols["price"]
                 else None)
        # [v2.0.14] The TOTAL column (deepseek 4): no unit price → the
        # per-share price is DERIVED (total ÷ qty) — the docstring's
        # always-promised "derivable total" now real. A unit price
        # column, when present, always wins.
        derived_from_total = False
        if price is None and "total" in cols and len(row) > cols["total"] \
                and qty is not None and qty > 0:
            row_total = _clean_price(row[cols["total"]])
            if row_total is not None and row_total >= 0:
                price = round(row_total / qty, 6)
                derived_from_total = True
        # [v2.0.13] An INVALID non-empty Operação is a row ERROR, not
        # a silent buy (openai 1.1: a typo "Vneda" imported as a
        # PURCHASE — corrupting quantity, PM and every later read).
        # An EMPTY cell keeps the buy default (a buys-only sheet with
        # a half-filled Operação column still works).
        ttype = "buy"
        raw_type = (row[cols["type"]] if "type" in cols
                    and len(row) > cols["type"] else None)
        type_problem = ""
        if raw_type is not None and str(raw_type).strip():
            t = _clean_type(raw_type)
            if t is None:
                type_problem = ("operação inválida (" +
                                str(raw_type).strip()[:20] +
                                " — use Compra ou Venda)")
            else:
                ttype = t
        # [v2.0.13] An INVALID non-empty Taxas is a row ERROR, not a
        # silent zero (openai 1.2: "abc" or −5 imported with taxas 0
        # — the commit could no longer see the original invalid
        # value). An EMPTY cell keeps fees 0.
        fees = 0.0
        raw_fees = (row[cols["fees"]] if "fees" in cols
                    and len(row) > cols["fees"] else None)
        fees_problem = ""
        if raw_fees is not None and str(raw_fees).strip():
            f = _clean_num(raw_fees)
            if f is None or f < 0:
                fees_problem = ("taxas inválidas (" +
                                str(raw_fees).strip()[:20] +
                                " — número ≥ 0 ou vazio)")
            else:
                fees = f
        row_total = round((qty or 0.0) * (price or 0.0), 2)
        entry: dict[str, Any] = {
            "line": line, "ticker": tk, "type": ttype, "fees": fees,
            "quantity": qty, "price": price, "date": dt,
        }
        problem = ""
        if type_problem:
            problem = type_problem
        elif fees_problem:
            problem = fees_problem
        elif not _TICKER_RE.match(tk):
            problem = "ticker inválido (padrão B3, ex: PETR4, BOVA11)"
        elif not dt:
            problem = "data inválida (use dd/mm/aaaa)"
        elif dt > _date.today().isoformat():
            problem = "data no futuro"
        elif qty is None:
            problem = "quantidade inválida (maior que zero)"
        elif price is None or price < 0:
            problem = "valor/preço inválido"
        if problem:
            entry["error"] = problem
            errors.append({"line": line, "ticker": tk, "error": problem})
        else:
            n_ok += 1
            tickers.add(tk)
            dates.append(dt)
            total += qty * price + fees        # type: ignore[operator]
            total_fees += fees                # [v2.0.14] deepseek 11
        entry["total_br"] = _brl2(row_total)
        entry["price_br"] = _brl2(price) if price is not None else "—"
        entry["date_br"] = _fmt_date(dt) if dt else "—"
        # [v2.0.14] The fees column (deepseek 11): the preview's row Total
        # is qty × price (SEM taxas) while the summary's Total includes
        # them — a user cross-checking the rows against the summary
        # found them short by the fees with no column explaining why.
        # The Taxas column + the summary's "(com taxas)" label close the
        # gap. The DERIVED read (total ÷ qty) also rides the tooltip.
        entry["fees_br"] = (f"{fees:,.2f}"
                            .replace(",", "@@").replace(".", ",")
                            .replace("@@", ".")) if fees else "—"
        # [v2.0.14] The Qtd column renders what will actually be BOOKED
        # (mistral D-O3 v2 + claude 8 + mistral E-O2 — the completion):
        # up to FOUR decimals now (10,001 previews as "10,001" — the old
        # 2-decimal clip rounded it to "10"), and the "0" trap is gone
        # (a stray 0,001 cell rendered "0" after the zero-trim — the
        # fallback keeps the untrimmed form while the value is > 0).
        if qty is None:
            entry["qty_br"] = "—"
        elif float(qty).is_integer():
            entry["qty_br"] = f"{int(qty):,}".replace(",", ".")
        else:
            def _q4(v: float) -> str:
                s = (f"{v:,.4f}"
                     .replace(",", "@@").replace(".", ",")
                     .replace("@@", "."))
                s = s.rstrip("0").rstrip(",")
                if s in ("", "0") and v > 0:
                    s = (f"{v:,.4f}"
                         .replace(",", "@@").replace(".", ",")
                         .replace("@@", "."))
                return s
            entry["qty_br"] = _q4(qty)
        if derived_from_total:
            entry["derived_price"] = True
        out_rows.append(entry)

    summary: dict[str, Any] = {
        "file": fn[:80],
        "n_rows": len(out_rows),
        "n_ok": n_ok,
        "n_error": len(errors),
        "tickers": sorted(tickers),
        "date_min_br": _fmt_date(min(dates)) if dates else "",
        "date_max_br": _fmt_date(max(dates)) if dates else "",
        "total_br": _brl2(total),
        # [v2.0.14] The fees sum (deepseek 11) — the summary's Total
        # includes the fees; the separate sum explains the difference
        # against the row totals (qty × price).
        "fees_br": _brl2(round(total_fees, 2)),
    }
    return {"ok": True, "rows": out_rows, "errors": errors,
            "summary": summary}
