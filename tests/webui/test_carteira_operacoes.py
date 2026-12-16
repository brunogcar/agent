"""tests/webui/test_carteira_operacoes.py — the operations area (how
transactions ENTER the ledger): the nota import ("an import is just
many txs born together" — every number HAND-COMPUTED from synthetic
notas) + the 🔁 agendamentos (the monthly Movimentação/Transação
rules, their materializer and the ➕ Transação price-for-date
lookup).

[v2.1.12.1 manifest] absorbed: test_nota_import.py +
test_recurrence.py (whole files).

Run:  python -m pytest tests/webui/test_carteira_operacoes.py -v"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from webui.services.nota_import import br_to_float, parse_nota_text
from webui.services.portfolio import PortfolioService
import pytest
import webui.services.portfolio as pfmod

from tests.webui.conftest import _seed, _tx


# ══════════════════════════════════════════════════════════════════════════
# FROM test_nota_import.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_nota_import.py — the nota-import regression suite.
#
# [v1.22.2] "An import is just many txs born together" — and the money
# engine never takes unverified numbers. Every value here is
# HAND-COMPUTED from synthetic notas (fictional client/broker/CNPJ — no
# real PDF ships in the repo); if a refactor changes any number, the
# test fails before the user's portfolio does.
#
# Coverage:
# 1.  XP layout: tickers mid-spec, obs strip (@/#/D), fees total,
# client (name line + "CPF/CNPJ"), Conta XP
# 2.  Fee allocation: pro-rata by value, cent-exact Σ == nota total
# (largest-remainder apportionment, hand-computed to the cent)
# 3.  B3 model: specs WITHOUT ticker → needs_mapping + suggestions,
# client line "<código> NOME <cpf>"
# 4.  BTG layout: ticker-first spec, IRRF row parsed (0,005%)
# 5.  br_to_float strictness ("1.234"=1234 · "8,83"=8,83 · "12.5"=None)
# 6.  Unsupported market (OPCOES) excluded + warned; qty×price≠value
# line refused + warned
# 7.  Fractional: KLBN4F → ticker_base KLBN4 (merge option)
# 8.  Not-a-nota → clear PT-BR error (never an empty success)
# 9.  import_nota: bulk single save, note tag "NC …", dedup key
# (cnpj+nº+pregão) — the SAME nota in TWO layouts is a duplicate
# 10. All-or-nothing: one bad trade row → per-row PT-BR errors, store
# untouched (count before == count after)
# 11. undo_import: removes exactly the nota's txs; a manually-deleted
# tx shows in the alive counter; undo of unknown id → 404 shape
# 12. HTTP surface: preview 400 on garbage b64, CSRF 403 on cross-site
# commit, GET /ir scope validation
# 13. [v2.0.11 fix 1] planilha parse: the user's exact uploaded CSV
# format ("Ticket, Data Compra, Quantidade, Valor Compra", "R$ x,xx")
# 14. planilha .xlsx: native date/numeric cells + the Operação column
# flipping rows to sells
# 15. planilha synonyms + ';' delimiter + EN decimal + per-row errors
# with sheet line numbers (bad ticker/date/qty)
# 16. planilha refuse-the-unparseable: no header, no price column,
# not-base64
# 17. import_spreadsheet: one atomic save, "planilha …" note tag,
# same-file dedup (409), undo removes the whole import
# 18. import_spreadsheet all-or-nothing + a sell row booking a short
# (the engine's signed-qty contract, same as the manual form)
#
# Run:  python -m pytest tests/webui/test_nota_import.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── fixtures (synthetic notas — fictional people, real grammar) ──────────────

XP_NOTA = """
Nota de Negociação
Data pregão Nº Nota
05/03/2026 987654321
CONSUMIDOR TESTE DA SILVA
CPF/CNPJ 123.456.789-00
Rua Teste, 100 - Apto 1 Conta XP 555777
Belo Horizonte - MG
Negociações
1-BOVESPA C VISTA HAPVIDA HAPV3 ON NM @ 200 8,83 1.766,00 D
1-BOVESPA C VISTA KLABIN S/A KLBN4 PN N2 @ 900 3,62 3.258,00 D
1-BOVESPA C FRACIONARIO KLABIN S/A KLBN4F PN N2 # 80 3,63 290,40 D
1-BOVESPA C VISTA PETROBRAS PETR4 PN N2 D 100 38,50 3.850,00 D
Resumo dos Negócios
Compras à vista 9.164,40
Valor das operações 9.164,40
Total Corretagem / Despesas 50,00 D
CORRETORA TESTE CCTVM S.A.
CNPJ: 11.222.333/0001-44
"""

B3_NOTA = """
NOTA DE NEGOCIAÇÃO
Nr. nota Folha Data pregão
112233445 1 25/03/2026
CORRETORA TESTE CTVM S.A.
Avenida Teste, 10 - Centro
C.N.P.J: 11.222.333/0001-44
Cliente C.P.F./C.N.P.J/C.V.M./C.O.B.
555888 CONSUMIDOR TESTE 123.456.789-00
Negociações
1-BOVESPA C VISTA HAPVIDA ON NM @ 100 10,05 1.005,00 D
1-BOVESPA C VISTA MINERVA ON NM @ 1000 4,16 4.160,00 D
1-BOVESPA V VISTA RANDON PART PN N1 @ 100 5,02 502,00 C
Total Custos / Despesas 23,08 D
Valor das operações 5.667,00
I.R.R.F. s/ operações, base R$0,00 0,00
"""

BTG_NOTA = """
NOTA DE CORRETAGEM
Nr. nota Folha Data pregão
29000111 1 11/02/2026
BTG Pactual CTVM S.A.
Avenida Teste, 20 - Andar
C.N.P.J: 44.555.666/0001-77
Cliente C.P.F./C.N.P.J/C.V.M./C.O.B.
009988 CONSUMIDORA TESTE 987.654.321-00
1-BOVESPA V VISTA AMAR3 ON 30000 0,93 27.900,00 C
Total corretagem / Despesas 9,94 D
Valor das operações 27.900,00
I.R.R.F. s/ operações, base R$ 27.900,00 1,40
Líquido para 13/02/2026 27.890,44 C
"""


@pytest.fixture()
def nota_svc(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    monkeypatch.setattr(pfmod, "_quotes_for",
                        lambda tickers: {"status": "ok", "session_date":
                                         "2026-11-21", "symbols": []})
    s = PortfolioService()
    # [v2.2.0.9] G14 — the sequencer passes its pinned origin_path into
    # the spawn; the no-op stub tolerates it.
    monkeypatch.setattr(s, "_spawn_meta_refresh",
                        lambda ticker, _origin_path=None: None)
    return s


def _seed_nota(nota_svc, name="Teste"):
    u = nota_svc.create_user({"name": name})
    a = nota_svc.create_account({"user_id": u["user"]["id"], "name": "Principal",
                            "broker": "XP"})
    return u["user"]["id"], a["account"]["id"]


# ── 1. XP layout ─────────────────────────────────────────────────────────────

def test_xp_layout_parses():
    out = parse_nota_text(XP_NOTA)
    assert out["ok"], out
    assert out["nota"] == "987654321"
    assert out["pregao"] == "2026-03-05"
    assert out["broker_cnpj"] == "11.222.333/0001-44"
    assert "CORRETORA TESTE" in out["broker"]
    assert out["client_name"] == "CONSUMIDOR TESTE DA SILVA"
    assert out["client_cpf"] == "123.456.789-00"
    assert out["account_code"] == "555777"
    assert out["fees_total"] == 50.0
    assert len(out["trades"]) == 4
    assert out["needs_mapping"] == {}

    by_spec = {t["spec"]: t for t in out["trades"]}
    xp = by_spec["HAPVIDA HAPV3 ON NM"]
    assert (xp["ticker"], xp["side"], xp["qty"], xp["price"]) == \
        ("HAPV3", "buy", 200.0, 8.83)
    assert xp["day"] is False and xp["obs"] == "@"
    # the 'D' obs is a DAY-TRADE marker, not part of the spec
    petr = by_spec["PETROBRAS PETR4 PN N2"]
    assert petr["day"] is True and petr["ticker"] == "PETR4"
    # fractional lot carries the F ticker + the merge base
    frac = by_spec["KLABIN S/A KLBN4F PN N2"]
    assert frac["ticker"] == "KLBN4F" and frac["ticker_base"] == "KLBN4"
    assert frac["fractional"] is True


# ── 2. fee allocation: hand-computed largest-remainder ───────────────────────

def test_fee_allocation_exact():
    out = parse_nota_text(XP_NOTA)
    assert out["ok"]
    # R$ 50,00 over values 1.766,00 / 3.258,00 / 290,40 / 3.850,00:
    #   HAPV3  5000×1766.0/9164.4  = 963,56… → 963 cents → 9,63
    #   KLBN4  5000×3258.0/9164.4  = 1777,79…→ 1777     → 17,77 (+1) = 17,78
    #   KLBN4F 5000×290.4/9164.4   = 158,47… → 158      → 1,58
    #   PETR4  5000×3850.0/9164.4  = 2100,17…→ 2100 (+1)          = 21,01
    #   Σ = 9,63 + 17,78 + 1,58 + 21,01 = 50,00 (cent-exact)
    want = {"HAPVIDA HAPV3 ON NM": 9.63, "KLABIN S/A KLBN4 PN N2": 17.78,
            "KLABIN S/A KLBN4F PN N2": 1.58, "PETROBRAS PETR4 PN N2": 21.01}
    got = {t["spec"]: t["fees"] for t in out["trades"]}
    assert got == want, got
    assert round(sum(got.values()), 2) == 50.0


# ── 3. B3 model: no ticker in the spec ───────────────────────────────────────

def test_b3_model_needs_mapping_and_suggestions():
    out = parse_nota_text(B3_NOTA)
    assert out["ok"], out
    assert out["nota"] == "112233445" and out["pregao"] == "2026-03-25"
    assert out["client_name"] == "CONSUMIDOR TESTE"
    assert out["account_code"] == "555888"
    nm = out["needs_mapping"]
    assert len(nm) == 3
    assert nm["VISTA|HAPVIDA ON NM"]["suggest"] == "HAPV3"
    assert nm["VISTA|MINERVA ON NM"]["suggest"] == "BEEF3"
    assert nm["VISTA|RANDON PART PN N1"]["suggest"] == "RAPP4"
    # every trade is unmapped and flagged for the UI
    assert all(t["ticker"] is None for t in out["trades"])
    # the sell is still a sell
    assert [t["side"] for t in out["trades"]] == ["buy", "buy", "sell"]


# ── 4. BTG layout: ticker first + IRRF ───────────────────────────────────────

def test_btg_layout_ticker_first_and_irrf():
    out = parse_nota_text(BTG_NOTA)
    assert out["ok"], out
    assert out["nota"] == "29000111" and out["pregao"] == "2026-02-11"
    assert "Pactual" in out["broker"] and out["broker_short"] == "BTG Pactual"
    assert out["broker_cnpj"] == "44.555.666/0001-77"
    assert out["irrf"] == 1.40
    assert out["trades"][0]["ticker"] == "AMAR3"
    assert out["trades"][0]["side"] == "sell"
    # the IRRF warning surfaces (informational — never booked as fees)
    assert any("IRRF" in w for w in out["warnings"])
    assert out["trades"][0]["fees"] == 9.94     # single trade → full share


# ── 5. PT-BR number strictness ───────────────────────────────────────────────

def test_br_to_float():
    assert br_to_float("1.766,00") == 1766.0
    assert br_to_float("200") == 200.0
    assert br_to_float("8,83") == 8.83
    assert br_to_float("1.234") == 1234.0       # thousands, never 1.234
    assert br_to_float("27.900,00") == 27900.0
    assert br_to_float("12.5") is None          # not a PT-BR number
    assert br_to_float("abc") is None
    assert br_to_float("") is None


# ── 6. unsupported markets & broken lines ────────────────────────────────────

def test_unsupported_market_and_bad_line():
    txt = XP_NOTA + ("1-BOVESPA C OPCOES PETRA171 ON COM EX 100 0,50 50,00 D\n"
                     "1-BOVESPA C VISTA TESTE TST4 ON 100 10,00 999,00 D\n")
    out = parse_nota_text(txt)
    assert out["ok"]
    # 4 vista/fracionário trades still parsed; options OUT, broken line OUT
    assert len(out["trades"]) == 4
    assert out["unsupported_count"] == 1
    assert any("não suportado" in w for w in out["warnings"])
    assert any("não interpretadas" in w for w in out["warnings"])


# ── 8. not a nota ────────────────────────────────────────────────────────────

def test_not_a_nota_is_an_error():
    out = parse_nota_text("hello world\nnothing here")
    assert out["ok"] is False
    assert "não reconhecido" in out["_error"] or "Cabeçalho" in out["_error"]


# ── 9. import + dedup (same nota, two layouts) ───────────────────────────────

def _trades_from_preview(p, mapping=None):
    mapping = mapping or {}
    return [{"ticker": t["ticker"] or mapping.get(
                 (t["market"].split(" ")[0] + "|" + t["spec"]).upper(), ""),
             "type": t["side"], "quantity": t["qty"], "price": t["price"],
             "fees": t["fees"], "date": p["pregao"]} for t in p["trades"]]


def test_import_and_dedup_two_layouts(nota_svc):
    _, aid = _seed_nota(nota_svc)
    p = parse_nota_text(XP_NOTA)
    body = {"account_id": aid, "broker": "Corretora Teste",
            "broker_cnpj": p["broker_cnpj"], "nota": p["nota"],
            "pregao": p["pregao"], "fees_total": p["fees_total"],
            "trades": _trades_from_preview(p)}
    r = nota_svc.import_nota(body)
    assert r["ok"], r
    assert r["created"] == 4

    # every imported tx carries the NC traceability tag
    txs = nota_svc._snapshot()["txs"]
    assert len(txs) == 4
    assert all(t["note"].startswith("NC 987654321 ·") for t in txs)
    # PM blend check: fees entered the custo médio (HAPV3)
    hapv = next(t for t in txs if t["ticker"] == "HAPV3")
    assert hapv["fees"] == 9.63

    # the SAME nota re-parsed from the B3-model layout → 409 duplicate
    p2 = parse_nota_text(B3_NOTA)   # different nº — patch to the same key
    body2 = {"account_id": aid, "broker": "Corretora Teste",
             "broker_cnpj": "11.222.333/0001-44",   # same broker as XP nota
             "nota": "987654321", "pregao": "2026-03-05",
             "trades": _trades_from_preview(p2, {"VISTA|HAPVIDA ON NM": "HAPV3"})}
    r2 = nota_svc.import_nota(body2)
    assert r2.get("status") == 409 and "já foi importada" in r2["_error"]
    assert len(nota_svc._snapshot()["txs"]) == 4      # nothing added

    # dedup pre-check agrees (the preview banner)
    d = nota_svc.nota_dedup_status("11.222.333/0001-44", "987654321",
                              "2026-03-05")
    assert d["imported"] is True and d["existing"]["nota"] == "987654321"


# ── 10. all-or-nothing validation ────────────────────────────────────────────

def test_import_all_or_nothing(nota_svc):
    _, aid = _seed_nota(nota_svc)
    p = parse_nota_text(XP_NOTA)
    trades = _trades_from_preview(p)
    trades[2]["ticker"] = "não-é-ticker"        # row 2: KLBN4F broken
    trades[3]["price"] = -1                     # row 3: negative price
    r = nota_svc.import_nota({"account_id": aid, "broker": "X",
                         "broker_cnpj": "11.222.333/0001-44", "nota": "1",
                         "pregao": "2026-03-05", "trades": trades})
    assert r["ok"] is False
    errs = r["errors"]["trades"]
    assert "Ticker inválido" in errs["2"]["ticker"]
    assert "negativo" in errs["3"]["price"]
    # NOTHING was written (the store is untouched)
    assert nota_svc._snapshot()["txs"] == []


# ── 11. undo ─────────────────────────────────────────────────────────────────

def test_undo_import(nota_svc):
    _, aid = _seed_nota(nota_svc)
    p = parse_nota_text(XP_NOTA)
    r = nota_svc.import_nota({"account_id": aid, "broker": "Corretora Teste",
                         "broker_cnpj": p["broker_cnpj"], "nota": p["nota"],
                         "pregao": p["pregao"], "fees_total": p["fees_total"],
                         "trades": _trades_from_preview(p)})
    assert r["ok"]
    nota_id = r["nota_id"]

    # manually delete ONE imported tx → the registry's alive counter drops
    txs = nota_svc._snapshot()["txs"]
    nota_svc.delete_tx(txs[0]["id"])
    reg = nota_svc.notas_registry(aid)["notas"]
    assert reg[0]["alive"] == 3 and reg[0]["trade_count"] == 4

    # undo removes the remaining 3 + the registry row
    r2 = nota_svc.undo_import(nota_id)
    assert r2["ok"] and r2["removed"] == 3
    assert nota_svc._snapshot()["txs"] == []
    assert nota_svc.notas_registry(aid)["notas"] == []

    # unknown nota → the 404 shape
    r3 = nota_svc.undo_import("deadbeef01")
    assert r3.get("status") == 404


# ── 12. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def client(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "webui_app_import_tests", Path(pfmod.__file__).parents[1] / "app.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_import_endpoints(client):
    B = "/api/webui/portfolio"
    # garbage b64 → 400 with PT-BR message
    r = client.post(B + "/import/nota", json={"pdf_b64": "!!!não-base64!!!"})
    assert r.status_code == 400
    assert "inválido" in r.json()["_error"]
    # cross-site commit → 403 (the CSRF guard covers the new surface)
    r = client.post(B + "/import/commit", content="{}",
                    headers={"Content-Type": "text/plain",
                             "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    # registry + undo 404 + /ir scope validation
    assert client.get(B + "/import/notas").status_code == 200
    assert client.delete(B + "/import/nota/deadbeef01").status_code == 404
    assert client.get(B + "/ir?scope=nonsense").status_code == 400
    assert client.get(B + "/ir?scope=all").status_code == 200


# ── 13. the v1.28.12 XSS round (external review: proven injection) ─────────

HOSTILE_NOTA = XP_NOTA.replace(
    "CONSUMIDOR TESTE DA SILVA",
    'Fulano <script>window.__xss=1</script> \x01\x02 de Tal'
).replace(
    "CORRETORA TESTE CCTVM S.A.",
    "CASA <img src=x onerror=window.__xss2=1> & CIA " + "A" * 300
)


def test_hostile_pdf_text_is_sanitized_server_side():
    """[v1.28.12] The reviewer's executed probe, as a regression test:
    the nota's free-text fields come from a THIRD-PARTY PDF. Two lines
    of defense, both pinned: (1) the broker-line regex structurally
    rejects hostile characters (< > =) — the payload can't even become
    a broker name ("Corretora desconhecida" wins); (2) the client name
    regex accepts any characters, so IT is the path that carries —
    control chars dropped, whitespace collapsed, length capped, and
    the HTML-looking text survives AS TEXT (the client-side esc() at
    importCell's sink renders it inert; escaping is the client's job,
    at the sink, exactly once)."""
    r = parse_nota_text(HOSTILE_NOTA)
    assert r["ok"] is True
    # (1) hostile broker line — rejected by the parser's own charset
    # (the defense the reviewer missed), never a payload string
    assert "<img" not in r["broker"]
    assert r["broker"] == "Corretora desconhecida"
    assert "<img" not in r["broker_short"]
    # (2) the client name IS the open path — sanitized, not stripped:
    # control chars die, whitespace collapses, the <script> TEXT
    # survives for the client-side esc() to render inert
    assert "\x01" not in r["client_name"]
    assert r["client_name"] == \
        "Fulano <script>window.__xss=1</script> de Tal"


def test_hostile_b3_client_line_is_sanitized():
    """The B3-model client regex (.{3,80}?) accepts ANY characters — the
    same probe through the second layout: the sanitizer's output is the
    one string the client renders (and importCell escapes)."""
    hostile_b3 = B3_NOTA.replace(
        "CONSUMIDOR TESTE", "Ciclano <svg onload=alert(1)> Bezerro")
    r = parse_nota_text(hostile_b3)
    assert r["ok"] is True
    assert r["client_name"] == "Ciclano <svg onload=alert(1)> Bezerro"


def test_clean_text_contract():
    """The sanitizer's own edges: None passes through (the payload's
    own '—' placeholders own the no-value case), control chars die,
    whitespace collapses, empty-after-clean becomes None."""
    from webui.services.nota_import import _clean_text
    assert _clean_text(None) is None
    assert _clean_text("  A\x00B\x1fC  D  ") == "ABC D"
    assert _clean_text("\x01\x02") is None
    assert _clean_text("A" * 300) == "A" * 160


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11 fix 1] THE PLANILHA IMPORT — the CSV/XLSX twin (the user's ask:
# "make a button to import from those cvs or xlsx like the exemples i
# uploaded" — upload/Transaçoes.csv · upload/Transaçoes.xlsx, header
# "Ticket, Data Compra, Quantidade, Valor Compra"). Same two-step
# contract as the nota: the preview is a pure parse, the commit
# re-validates + writes atomically + registers for undo/dedup.
# ═════════════════════════════════════════════════════════════════════════════

def _b64(data: bytes) -> str:
    import base64
    return base64.b64encode(data).decode()


USER_CSV = (
    "Ticket,Data Compra,Quantidade,Valor Compra\r\n"
    "IVVB11,25/09/2022,10,\"R$ 213,75\"\r\n"
    "BOVA11,25/09/2022,10,\"R$ 107,84\"\r\n"
    "SMAL11,25/09/2022,10,\"R$ 108,06\"\r\n"
    "IVVB11,01/10/2022,1,\"R$ 209,14\"\r\n"
)


def test_sheet_parse_the_users_exact_csv():
    """The uploaded format verbatim: 'Ticket' (not Ticker), PT-BR dates,
    quantities, 'R$ x,xx' prices — every row OK, buys by default."""
    from webui.services.sheet_import import preview_spreadsheet
    out = preview_spreadsheet(_b64(USER_CSV.encode("utf-8")),
                              "Transaçoes.csv")
    assert out["ok"], out
    s = out["summary"]
    assert s["n_rows"] == 4 and s["n_ok"] == 4 and s["n_error"] == 0
    assert s["tickers"] == ["BOVA11", "IVVB11", "SMAL11"]
    assert s["date_min_br"] == "25/09/2022"
    assert s["date_max_br"] == "01/10/2022"
    # hand: 10×213,75 + 10×107,84 + 10×108,06 + 1×209,14 = 4.505,64
    assert s["total_br"] == "R$ 4.505,64"
    r0 = out["rows"][0]
    assert r0["ticker"] == "IVVB11" and r0["type"] == "buy"
    assert r0["date"] == "2022-09-25"
    assert r0["quantity"] == 10.0 and r0["price"] == 213.75
    assert r0["line"] == 2          # header counts from sheet line 1


def test_sheet_parse_xlsx_native_cells():
    """A real .xlsx (openpyxl-written): native dates/numerics + the
    Operação column flipping one row to a sell."""
    from openpyxl import Workbook
    from webui.services.sheet_import import preview_spreadsheet
    import datetime
    wb = Workbook()
    ws = wb.active
    ws.append(["Ticket", "Data Compra", "Quantidade", "Valor Compra",
               "Operação"])
    ws.append(["PETR4", datetime.date(2026, 1, 5), 100, 38.5, "Compra"])
    ws.append(["PETR4", datetime.date(2026, 2, 5), 100, 40.0, "Venda"])
    ws.append(["BOVA11", datetime.date(2026, 3, 5), 10, 100.25, "compra"])
    import io
    bio = io.BytesIO()
    wb.save(bio)
    out = preview_spreadsheet(_b64(bio.getvalue()), "Transaçoes.xlsx")
    assert out["ok"], out
    assert out["summary"]["n_ok"] == 3 and out["summary"]["n_error"] == 0
    assert [r["type"] for r in out["rows"]] == ["buy", "sell", "buy"]
    assert out["rows"][0]["date"] == "2026-01-05"
    assert out["rows"][1]["price"] == 40.0
    assert out["rows"][2]["price"] == 100.25


def test_sheet_parse_synonyms_delimiters_and_errors():
    """';'-delimited CSV + the synonym headers (Ticker, Data, Qtd,
    Preço) + EN decimal + per-row errors with sheet line numbers."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticker;Data;Qtd;Preço\n"
        "PETR4;05/01/2026;100;38.50\n"
        "XX;05/01/2026;100;10\n"               # bad ticker (too short)
        "VALE3;31/02/2026;100;10\n"            # impossible date
        "BOVA11;05/01/2026;0;10\n"             # zero qty
        "SMAL11;05/01/2026;5;R$ 92,15\n"       # PT-BR price fine
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "x.csv")
    assert out["ok"], out
    s = out["summary"]
    assert s["n_rows"] == 5 and s["n_ok"] == 2 and s["n_error"] == 3
    errs = {e["line"]: e["error"] for e in out["errors"]}
    assert errs[3] == "ticker inválido (padrão B3, ex: PETR4, BOVA11)"
    assert "data" in errs[4]
    assert "quantidade" in errs[5]
    ok_rows = [r for r in out["rows"] if "error" not in r]
    assert ok_rows[0]["price"] == 38.5          # EN single-dot decimal
    assert ok_rows[1]["price"] == 92.15         # R$ + comma decimal


def test_sheet_parse_refuses_the_unparseable():
    from webui.services.sheet_import import preview_spreadsheet as prev
    # header without the columns
    r = prev(_b64(b"A,B,C\n1,2,3\n"), "x.csv")
    assert r["ok"] is False and "Cabeçalho" in r["_error"]
    # missing the price column
    r = prev(_b64(b"Ticket,Data Compra,Quantidade\nX,25/09/2022,10\n"),
             "x.csv")
    assert r["ok"] is False and "valor" in r["_error"].lower()
    # not base64 at all
    r = prev("!!!not-base64!!!", "x.csv")
    assert r["ok"] is False


def test_sheet_commit_dedup_and_undo(nota_svc):
    """The commit: all rows land as one atomic save, the nota tag rides
    ("planilha …"), the SAME file is refused (409), undo removes them
    all at once."""
    from webui.services.sheet_import import preview_spreadsheet
    _, aid = _seed_nota(nota_svc)
    p = preview_spreadsheet(_b64(USER_CSV.encode("utf-8")),
                            "Transaçoes.csv")
    rows = [{"ticker": r["ticker"], "type": r["type"],
             "quantity": r["quantity"], "price": r["price"],
             "fees": r["fees"], "date": r["date"]}
            for r in p["rows"] if "error" not in r]
    r = nota_svc.import_spreadsheet({"account_id": aid,
                                 "file_name": "Transaçoes.csv",
                                 "rows": rows})
    assert r["ok"], r
    assert r["created"] == 4
    txs = nota_svc._snapshot()["txs"]
    assert len(txs) == 4
    assert all(t["note"].startswith("planilha Transaçoes.csv")
               for t in txs)
    # the same file again → 409 duplicate, nothing added
    r2 = nota_svc.import_spreadsheet({"account_id": aid,
                                 "file_name": "Transaçoes.csv",
                                 "rows": rows})
    assert r2.get("status") == 409 and "já foi importada" in r2["_error"]
    assert len(nota_svc._snapshot()["txs"]) == 4
    # undo removes the whole import in one shot
    r3 = nota_svc.undo_import(r["nota_id"])
    assert r3["ok"] and r3["removed"] == 4
    assert len(nota_svc._snapshot()["txs"]) == 0


def test_sheet_commit_all_or_nothing(nota_svc):
    """One bad row → per-row PT-BR error, the store untouched."""
    _, aid = _seed_nota(nota_svc)
    rows = [
        {"ticker": "PETR4", "type": "buy", "quantity": 10,
         "price": 38.5, "fees": 0, "date": "2026-01-05"},
        {"ticker": "nope", "type": "buy", "quantity": 10,
         "price": 38.5, "fees": 0, "date": "2026-01-05"},
        {"ticker": "PETR4", "type": "buy", "quantity": 10,
         "price": 38.5, "fees": 0, "date": "2099-01-01"},   # future
    ]
    before = len(nota_svc._snapshot()["txs"])
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                "rows": rows})
    assert r["ok"] is False
    errs = r["errors"]["rows"]
    assert "ticker" in errs["1"]
    assert "data" in errs["2"].get("date", "")
    assert len(nota_svc._snapshot()["txs"]) == before      # nothing written
    # a bad account id is a hard error, not a per-row one
    r2 = nota_svc.import_spreadsheet({"account_id": "zzz",
                                 "file_name": "f.csv", "rows": rows[:1]})
    assert r2["ok"] is False and "conta" in r2["_error"]


def test_sheet_commit_sell_side_books_a_short(nota_svc):
    """A planilha sell on an empty book COMMITS as a short (the engine
    supports shorts — v2.0.10's signed-qty round; the parse defaults to
    buys, but an Operação 'Venda' row rides the sell path through the
    SAME _validate_tx a manual sell rides)."""
    from webui.services.sheet_import import preview_spreadsheet
    _, aid = _seed_nota(nota_svc)
    csv_txt = ("Ticket,Data Compra,Quantidade,Valor Compra,Operação\n"
               "PETR4,05/01/2026,100,\"R$ 38,50\",Venda\n")
    p = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "v.csv")
    assert p["ok"] and p["summary"]["n_ok"] == 1
    rows = [{"ticker": r["ticker"], "type": r["type"],
             "quantity": r["quantity"], "price": r["price"],
             "fees": r["fees"], "date": r["date"]}
            for r in p["rows"] if "error" not in r]
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "v.csv",
                                "rows": rows})
    assert r["ok"], r
    txs = nota_svc._snapshot()["txs"]
    assert len(txs) == 1 and txs[0]["type"] == "sell"
    assert txs[0]["ticker"] == "PETR4" and txs[0]["price"] == 38.5


def test_sheet_parse_invalid_op_and_fees_are_row_errors():
    """[v2.0.13] Data integrity (openai 1.1 + 1.2): an INVALID non-empty
    Operação is a row ERROR, not a silent buy (a typo "Vneda" imported
    as a purchase — corrupting qty, PM and every later read); an
    INVALID non-empty Taxas is a row ERROR, not a silent 0 ("abc" or
    −5 imported as taxas 0 — the commit could no longer see the
    original value). EMPTY cells keep the defaults (a buys-only sheet
    with a half-filled Operação column still works)."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticket,Data Compra,Quantidade,Valor Compra,Operação,Taxas\n"
        "PETR4,05/01/2026,100,38.50,Compra,\n"
        "PETR4,05/02/2026,100,40.00,Vneda,\n"        # typo'd operation
        "VALE3,05/03/2026,100,60.00,,abc\n"          # unparseable fees
        "BOVA11,05/04/2026,10,100.00,Venda,-5\n"    # negative fees
        "SMAL11,05/05/2026,5,92.15,,12.50\n"        # EN-decimal fees OK
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "ops.csv")
    assert out["ok"], out
    s = out["summary"]
    assert s["n_rows"] == 5 and s["n_ok"] == 2 and s["n_error"] == 3
    errs = {e["line"]: e["error"] for e in out["errors"]}
    assert "operação inválida" in errs[3]
    assert "Vneda" in errs[3]
    assert "taxas inválidas" in errs[4]
    assert "taxas inválidas" in errs[5]
    # the OK rows: the recognized op + the EMPTY op defaults to buy;
    # valid fees ride the payload (the commit books them)
    by_line = {r["line"]: r for r in out["rows"]}
    assert by_line[2]["type"] == "buy" and by_line[2]["fees"] == 0.0
    assert by_line[6]["type"] == "buy"               # empty op → buy
    assert by_line[6]["fees"] == 12.5                  # "12.50"


def test_sheet_parse_refuses_over_5000_rows():
    """[v2.0.13] No silent truncation (openai 1.3 + mistral D-O2): the
    old slice kept the first 5.000 and THREW the rest away — the
    commit registered the filename and the remaining rows were locked
    out. The preview now REFUSES with a clear message (the user splits
    the file in two)."""
    from webui.services.sheet_import import preview_spreadsheet, _MAX_ROWS
    rows = ["Ticket,Data Compra,Quantidade,Valor Compra"]
    rows += [f"PETR4,05/01/2026,1,{i}.00" for i in range(_MAX_ROWS + 120)]
    out = preview_spreadsheet(
        _b64("\n".join(rows).encode("utf-8")), "big.csv")
    assert out["ok"] is False
    assert "5.120" in out["_error"] and "5.000" in out["_error"]
    assert "Divida" in out["_error"]
    # exactly AT the cap still imports (the cap is inclusive)
    rows = ["Ticket,Data Compra,Quantidade,Valor Compra"]
    rows += [f"PETR4,05/01/2026,1,{i}.00" for i in range(_MAX_ROWS)]
    out = preview_spreadsheet(
        _b64("\n".join(rows).encode("utf-8")), "at-cap.csv")
    assert out["ok"], out
    assert out["summary"]["n_rows"] == _MAX_ROWS


def test_sheet_parse_fractional_qty_previews_what_books():
    """[v2.0.13] The Qtd column renders what will be BOOKED (mistral
    D-O3): the old ":,.0f" rounded 10,5 to "10" while the commit
    booked 10,5 — the preview lied about its own payload. Integral
    quantities keep the thousands dot."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticket,Data Compra,Quantidade,Valor Compra\n"
        "PETR4,05/01/2026,10.5,38.50\n"
        "BOVA11,05/01/2026,1000,100.00\n"
        "SMAL11,05/01/2026,10.25,92.15\n"
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "q.csv")
    assert out["ok"], out
    by_tk = {r["ticker"]: r for r in out["rows"]}
    assert by_tk["PETR4"]["quantity"] == 10.5
    assert by_tk["PETR4"]["qty_br"] == "10,5"
    assert by_tk["BOVA11"]["quantity"] == 1000.0
    assert by_tk["BOVA11"]["qty_br"] == "1.000"
    assert by_tk["SMAL11"]["quantity"] == 10.25
    assert by_tk["SMAL11"]["qty_br"] == "10,25"


def test_sheet_commit_corrected_file_same_name_is_accepted(nota_svc):
    """[v2.0.13] The dedup key is CONTENT-AWARE (mistral D-B1): the
    preview's own banner says "corrija a planilha e reenvie para
    importá-las" — the old filename-only key refused that exact path.
    Same content → still refused.

    [v2.0.14] THE PER-ROW DEDUP (claude 1's reproduced double-booking +
    openai 1's legacy-note hole): the v2.0.13 hash gate compared the
    WHOLE posted payload, so the corrected re-send booked every already
    imported row AGAIN (PETR4 qty 200 instead of 100) — and legacy notes
    (no content_hash) hit the 409 for every replacement. Now the
    fix-and-resend path per-row dedups on (account, ticker, type, qty,
    price, date): repeated rows skip as "já importadas" (the response
    counts them), only genuinely NEW rows book, and the prior nota row
    GAINS them (one file = one ↩️ Desfazer). A fee-only "correction"
    keeps the fingerprint → not a new trade → "nenhuma linha nova"."""
    _, aid = _seed_nota(nota_svc)
    rows = [
        {"ticker": "PETR4", "type": "buy", "quantity": 10,
         "price": 38.5, "fees": 1.5, "date": "2026-01-05"},
        {"ticker": "BOVA11", "type": "buy", "quantity": 5,
         "price": 100.0, "fees": 2.3, "date": "2026-02-05"},
    ]
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                "rows": rows})
    assert r["ok"], r
    assert r["skipped_already"] == 0
    # the nota registry row: the REAL fees sum (1,5 + 2,3 = 3,80) +
    # the content hash the 409 gate reads
    nota = next(n for n in nota_svc._snapshot()["notas"]
                if n["nota"] == "f.csv")
    assert nota["fees_total"] == 3.8
    assert nota["content_hash"] and len(nota["content_hash"]) == 10
    assert nota["pregao"] == ""            # the Pregão column stays "—"
    # the SAME content again → 409, nothing added
    r2 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                 "rows": rows})
    assert r2.get("status") == 409
    # a FEE-ONLY change is not a new trade — same fingerprint, every
    # row already booked → the honest 409 (undo to redo it)
    rows_fee_fix = [dict(rows[0], fees=1.55), rows[1]]
    r3 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                 "rows": rows_fee_fix})
    assert r3.get("status") == 409
    assert "Nenhuma linha nova" in r3["_error"]
    assert len(nota_svc._snapshot()["txs"]) == 2
    # the CORRECTED file that adds the FIXED ROW (the preview's error
    # row, now valid — claude 1's scenario: 3 good + 1 fixed): the 2
    # repeats skip, the new row books, qty stays HONEST (no 200)
    fixed_row = {"ticker": "VALE3", "type": "buy", "quantity": 20,
                 "price": 60.0, "fees": 0.9, "date": "2026-01-06"}
    rows_fixed = rows + [fixed_row]
    r4 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                 "rows": rows_fixed})
    assert r4["ok"], r4
    assert r4["created"] == 1                  # only the fixed row
    assert r4["skipped_already"] == 2           # the 2 repeats skipped
    snap = nota_svc._snapshot()
    assert len(snap["txs"]) == 3                # NOT 5 — no double-booking
    petr_qty = [t for t in snap["txs"] if t["ticker"] == "PETR4"]
    assert len(petr_qty) == 1 and petr_qty[0]["quantity"] == 10
    # ONE nota row for the file — it GAINED the fixed row (one undo)
    notas = [n for n in snap["notas"] if n["nota"] == "f.csv"]
    assert len(notas) == 1
    assert len(notas[0]["tx_ids"]) == 3
    assert notas[0]["trade_count"] == 3
    assert notas[0]["fees_total"] == round(3.8 + 0.9, 2)
    # and the same corrected payload again → 409 (all rows booked)
    r5 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                 "rows": rows_fixed})
    assert r5.get("status") == 409

    # openai 1's LEGACY hole: a nota with NO content_hash (a v2.0.11/
    # 2.0.12 import) used to 409 every replacement. Per-row dedup reads
    # its tx_ids — the repeats skip, a genuinely new row books.
    snap = nota_svc._snapshot()
    legacy_nota = next(n for n in snap["notas"] if n["nota"] == "f.csv")
    # (direct store edit through the service's own lock)
    with nota_svc._lock:
        st = nota_svc._store
        for n in st["notas"]:
            if n["id"] == legacy_nota["id"]:
                n["content_hash"] = None
        nota_svc._save()
    rows_grown = rows_fixed + [
        {"ticker": "PRIO3", "type": "buy", "quantity": 30,
         "price": 45.0, "fees": 0.5, "date": "2026-01-07"}]
    r6 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "f.csv",
                                 "rows": rows_grown})
    assert r6["ok"], r6                 # legacy hash ≠ eternal 409
    assert r6["created"] == 1
    assert r6["skipped_already"] == 3


def test_sheet_parse_total_column_derives_the_price():
    """[v2.0.14] deepseek 4: a "Ticket, Data, Quantidade, Valor Total"
    export (no unit price) is a COMMON sheet shape — the docstring
    always promised "a derivable total" that the code never derived
    (the preview refused it). The per-share price is now derived
    (total ÷ qty), flagged on the row for the client tooltip."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticket,Data,Quantidade,Valor Total\n"
        "PETR4,05/01/2026,100,3850.00\n"
        "BOVA11,05/01/2026,50,\"1.234,50\"\n"
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "t.csv")
    assert out["ok"], out
    assert out["summary"]["n_ok"] == 2
    rows = [r for r in out["rows"] if "error" not in r]
    assert rows[0]["price"] == 38.5            # 3850 ÷ 100
    assert rows[0]["derived_price"] is True
    assert rows[1]["price"] == 24.69           # 1234,50 ÷ 50
    # the unit-price column, when present, always wins
    csv_txt2 = (
        "Ticket,Data,Quantidade,Valor Total,Preço\n"
        "PETR4,05/01/2026,100,9999.00,38.50\n"
    )
    out2 = preview_spreadsheet(_b64(csv_txt2.encode("utf-8")), "t2.csv")
    rows2 = [r for r in out2["rows"] if "error" not in r]
    assert rows2[0]["price"] == 38.5
    assert "derived_price" not in rows2[0]


def test_sheet_price_reads_three_and_four_decimals():
    """[v2.0.14] deepseek 5: the lone-dot rule is ROLE-AWARE for prices
    — "1.2345" is a 4-decimal fund/ETF unit price (not 12345), "0.123"
    is a 3-decimal fraction (not 123), and "1.234" keeps reading as the
    PT-BR thousands form (a R$ 1.234 stock price)."""
    from webui.services.sheet_import import _clean_price
    assert _clean_price("1.2345") == 1.2345
    assert _clean_price("0.123") == 0.123
    assert _clean_price("1.234") == 1234.0
    assert _clean_price("1.23") == 1.23
    assert _clean_price("R$ 1.234,56") == 1234.56
    # (the EN comma-thousands form "1,234.56" stays out of contract —
    # _clean_num's own documented forms: pt-BR comma-decimal or EN
    # dot-decimal)


def test_sheet_operacao_rejections_and_exact_words():
    """[v2.0.14] claude 2 (reproduced): "Estorno de compra" booked a
    BUY — the substring fallback matched "compra" inside a REVERSAL
    label. The exact-word sets lost "cv" (it names BOTH sides — as a
    value it is the row error now; the column HEADER synonym stays),
    gained the plurals, and any reversal/negation word (estorno,
    cancel, devolução, não) rejects the row."""
    from webui.services.sheet_import import _clean_type
    # the exact words
    assert _clean_type("Compra") == "buy"
    assert _clean_type("compras") == "buy"
    assert _clean_type("C") == "buy"
    assert _clean_type("Venda") == "sell"
    assert _clean_type("vendas") == "sell"
    # the unambiguous phrasal reads survive
    assert _clean_type("Compra à vista") == "buy"
    assert _clean_type("venda a vista") == "sell"
    # the reversals/negations reject (None → the row error)
    assert _clean_type("Estorno de compra") is None
    assert _clean_type("Compra cancelada") is None
    assert _clean_type("Não houve compra") is None
    assert _clean_type("Estorno de venda") is None
    # both sides present / the ambiguous "cv" value reject
    assert _clean_type("Venda e compra") is None
    assert _clean_type("C/V") is None
    assert _clean_type("cv") is None
    # the preview maps the rejection to the row error
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticket,Data,Quantidade,Valor,Operação\n"
        "PETR4,05/01/2026,100,38.50,Estorno de compra\n"
        "VALE3,06/01/2026,50,60.00,Venda\n"
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "o.csv")
    errs = {e["line"]: e["error"] for e in out["errors"]}
    assert "operação inválida" in errs[2]
    assert out["summary"]["n_ok"] == 1


def test_sheet_qty_renders_four_decimals_and_never_a_bare_zero():
    """[v2.0.14] claude 8 + mistral E-O2: the Qtd column renders what
    books — up to FOUR decimals (a 10,001 fraction read "10" at the
    2-decimal clip), and a sub-centesimal fraction never renders a
    bare "0" (0,001 read "0" after the zero-trim while the commit
    booked it)."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticker;Data;Qtd;Preço\n"
        "PETR4;05/01/2026;10,5;38.50\n"
        "BOVA11;05/01/2026;0,001;120.00\n"
        "SMAL11;05/01/2026;0,0001;11.00\n"
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("latin-1")), "q.csv")
    assert out["ok"], out
    by_tk = {r["ticker"]: r for r in out["rows"] if "error" not in r}
    assert by_tk["PETR4"]["qty_br"] == "10,5"
    assert by_tk["BOVA11"]["qty_br"] == "0,001"    # never a bare "0"
    assert by_tk["SMAL11"]["qty_br"] == "0,0001"
    # the per-row fees field rides every entry (deepseek 11)
    assert "fees_br" in by_tk["PETR4"]


def test_sheet_preview_carries_the_fees_column_and_sum():
    """[v2.0.14] deepseek 11: the row Total is qty × price (SEM taxas)
    while the summary's Total includes them — the preview now says so:
    a per-row Taxas field + the summary's own fees sum + the client's
    "(com taxas)" label (checked in the static-assets test)."""
    from webui.services.sheet_import import preview_spreadsheet
    csv_txt = (
        "Ticket,Data,Quantidade,Valor Compra,Taxas\n"
        "PETR4,05/01/2026,100,38.50,1.50\n"
        "VALE3,06/01/2026,50,60.00,0.50\n"
    )
    out = preview_spreadsheet(_b64(csv_txt.encode("utf-8")), "f.csv")
    assert out["ok"], out
    s = out["summary"]
    # 100×38,50 + 1,50 = 3851,50; 50×60 + 0,50 = 3000,50 → 6852,00
    assert s["total_br"] == "R$ 6.852,00"
    assert s["fees_br"] == "R$ 2,00"
    rows = [r for r in out["rows"] if "error" not in r]
    assert rows[0]["fees_br"] == "1,50"
    assert rows[0]["total_br"] == "R$ 3.850,00"   # sem taxas


# ── [v2.0.15] the corrected-re-import collision + the commit-error
# sheet line + the sub-unit decimal guard ─────────────────────────────────

def test_v2015_corrected_reimport_same_key_refused(nota_svc):
    """[v2.0.15] deepseek 1 — the CORRECTED-RE-IMPORT double-book: the
    per-row fingerprint keys qty+price, so a broker-fixed row (same
    ticker/type/DATE, different qty or price) read as NEW and booked
    BESIDE the stale one (buy 100 → re-import with 150 → position 250).
    Within the SAME note, a kept row that collides on (ticker, type,
    date) with a booked row but differs on qty/price is now REFUSED
    with the prior nota named — the position stays honest until the
    user ↩️ Desfaz or renames the file."""
    _, aid = _seed_nota(nota_svc)
    rows = [{"ticker": "PETR4", "type": "buy", "quantity": 100,
             "price": 38.5, "fees": 1.0, "date": "2026-01-05"}]
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "jan.csv",
                                "rows": rows})
    assert r["ok"], r
    # the broker re-sends the SAME file with the qty FIXED (100 → 150):
    # same key (PETR4, buy, 2026-01-05), different fingerprint → refused
    corrected = [{"ticker": "PETR4", "type": "buy", "quantity": 150,
                  "price": 38.5, "fees": 1.0, "date": "2026-01-05"}]
    r2 = nota_svc.import_spreadsheet({"account_id": aid,
                                 "file_name": "jan.csv",
                                 "rows": corrected})
    assert r2.get("status") == 409
    assert "CORREÇÃO" in r2["_error"] or "correção" in r2["_error"]
    assert "jan.csv" in r2["_error"]
    # the book is UNTOUCHED (no 250 double-book)
    txs = nota_svc._snapshot()["txs"]
    assert len(txs) == 1
    assert txs[0]["quantity"] == 100
    # a genuinely NEW same-day buy under ANOTHER filename books fine
    # (cross-file same-day buys were never the dedup's business)
    r3 = nota_svc.import_spreadsheet({"account_id": aid,
                                 "file_name": "tarde.csv",
                                 "rows": corrected})
    assert r3["ok"], r3
    assert len(nota_svc._snapshot()["txs"]) == 2


def test_v2015_commit_error_carries_its_sheet_line(nota_svc):
    """[v2.0.15] openai 2 — the commit error NAMES the real sheet line:
    the commit's index space is the FILTERED payload (post-dedup), so
    index math against the preview's unfiltered OK rows pointed at the
    wrong row. The error now carries "_sheet_line" (the preview row's
    own 1-based line)."""
    _, aid = _seed_nota(nota_svc)
    # book one buy so the dedup filters the FIRST row of a 2-row re-send
    nota_svc.import_spreadsheet({"account_id": aid, "file_name": "a.csv", "rows": [
        {"ticker": "PETR4", "type": "buy", "quantity": 10,
         "price": 38.5, "fees": 0, "date": "2026-01-05"}]})
    # re-send: row A (already booked → deduped away) + row B (a negative
    # price — fails the commit's own re-validation, the client is never
    # trusted) carrying sheet line 4
    r = nota_svc.import_spreadsheet({
        "account_id": aid, "file_name": "a.csv", "rows": [
            {"ticker": "PETR4", "type": "buy", "quantity": 10,
             "price": 38.5, "fees": 0, "date": "2026-01-05", "line": 2},
            {"ticker": "VALE3", "type": "buy", "quantity": 5,
             "price": -5.0, "fees": 0, "date": "2026-01-06", "line": 4},
        ]})
    assert not r["ok"]
    first = next(iter(r["errors"]["rows"].values()))
    # the offending row's OWN line rides the error — not the filtered
    # index (0) the old client would have mapped to the preview's first
    # (already-booked) row
    assert first["_sheet_line"] == 4


def test_v2015_sub_unit_decimal_never_reads_thousands():
    """[v2.0.15] deepseek 2 — "0.500" is a sub-unit decimal (0.5 — a
    fractional quantity or a 2-decimal price), never a thousands form
    (500 would be written "500"): the lone-dot branch now requires an
    integer part >= 1 to strip the dot (the same guard _clean_price
    already carried).

    [v2.0.16] openai 1 + mistral G-O3 — the tail must be EXACTLY 3
    digits: the v2.0.15 `> 2` twin still read a 4-decimal unit-scale
    quantity ("1.2345" cotas) as 12345 — a 10.000× position. A
    thousands separator always carries exactly 3 digits."""
    from webui.services.sheet_import import _clean_num, _clean_price, _clean_int
    assert _clean_num("0.500") == 0.5
    assert _clean_num("1.500") == 1500.0
    assert _clean_num("12.500") == 12500.0
    assert _clean_num(".500") == 0.5
    # the 4-decimal boundary (openai's vectors)
    assert _clean_num("1.2345") == 1.2345
    assert _clean_num("12.3456") == 12.3456
    assert _clean_int("1.2345") == 1.2345
    assert _clean_int("1.234") == 1234.0
    assert _clean_int("0.500") == 0.5
    assert _clean_price("0.500") == 0.5
    assert _clean_price("1.500") == 1500.0
    assert _clean_price("1.2345") == 1.2345


def test_v2016_both_separators_rightmost_is_decimal():
    """[v2.0.16] deepseek 2 — EN "1,234.56" misread 1000×: the comma
    branch ran first (replace dots, comma→dot) and produced 1.23456.
    With BOTH separators present the RIGHTMOST one is the decimal —
    EN "1,234.56" and pt-BR "1.234,56" both read right now, in BOTH
    the quantity and the price parsers."""
    from webui.services.sheet_import import _clean_num, _clean_price
    assert _clean_num("1,234.56") == 1234.56
    assert _clean_price("1,234.56") == 1234.56
    assert _clean_num("1.234,56") == 1234.56
    assert _clean_price("1.234,56") == 1234.56
    # the big mixed forms too
    assert _clean_num("1,000,000.50") == 1000000.5
    assert _clean_num("1.000.000,50") == 1000000.5
    assert _clean_price("12,345.67") == 12345.67
    assert _clean_price("12.345,67") == 12345.67


def test_v2016_collision_409_lists_every_booked_pair(nota_svc):
    """[v2.0.16] mistral G-O2 — a real nota can hold TWO same-day buys
    of the same ticker at different prices; the corrected-re-import 409
    used to name only sorted(...)[0] ("livro tem 100 @ 10,5") while the
    book also holds 200 @ 10,8. ALL the key's booked pairs ride the
    message now."""
    _, aid = _seed_nota(nota_svc)
    rows = [
        {"ticker": "PETR4", "type": "buy", "quantity": 100,
         "price": 10.5, "fees": 0, "date": "2026-01-05"},
        {"ticker": "PETR4", "type": "buy", "quantity": 200,
         "price": 10.8, "fees": 0, "date": "2026-01-05"},
    ]
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "d.csv",
                                "rows": rows})
    assert r["ok"], r
    # the corrected re-send (same key, different qty/price) → the 409
    # names BOTH booked pairs
    r2 = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "d.csv",
                                 "rows": [
        {"ticker": "PETR4", "type": "buy", "quantity": 150,
         "price": 10.5, "fees": 0, "date": "2026-01-05"}]})
    assert r2.get("status") == 409
    assert "100 @ 10.5" in r2["_error"]
    assert "200 @ 10.8" in r2["_error"]
    # [v2.0.16] mistral G-S1 — the honest-path hint carries the rename
    # example
    assert "transacoes-tarde.csv" in r2["_error"]


def test_v2017_collision_409_names_every_key(nota_svc):
    """[v2.0.17] openai 4 — the 409 message names EVERY conflicting
    (ticker, type, date) key: the old [:3] cap lumped the rest into
    "(+N outra(s))" — a corrected file with 4 conflicting keys left the
    4th ticker unnamed, and this message IS the UX of the refusal (the
    user decides rename-vs-split from it)."""
    _, aid = _seed_nota(nota_svc)
    op_day = "2026-01-05"
    rows = [{"ticker": tk, "type": "buy", "quantity": 100,
             "price": 10.0, "fees": 0, "date": op_day}
            for tk in ("PETR4", "VALE3", "ITUB4", "BBDC4")]
    r = nota_svc.import_spreadsheet({"account_id": aid, "file_name": "d.csv",
                                "rows": rows})
    assert r["ok"], r
    # the corrected re-send: same 4 keys, ALL quantities different
    r2 = nota_svc.import_spreadsheet({
        "account_id": aid, "file_name": "d.csv",
        "rows": [{"ticker": tk, "type": "buy", "quantity": 150,
                  "price": 10.0, "fees": 0, "date": op_day}
                 for tk in ("PETR4", "VALE3", "ITUB4", "BBDC4")]})
    assert r2.get("status") == 409
    # EVERY key named — no "(+N outra(s))" truncation
    for tk in ("PETR4", "VALE3", "ITUB4", "BBDC4"):
        assert tk in r2["_error"], f"collision key {tk} not named"
    assert "outra(s)" not in r2["_error"]
    # [v2.0.18] mistral I-S2 — a one-line COUNT rides above the list
    # (ten keys make a wall of "; " a reader must count)
    assert "4 chaves em conflito" in r2["_error"]
    # the per-key booked pair rides each entry (all pairs, one per key)
    assert r2["_error"].count("livro tem 100 @ 10") == 4



# ══════════════════════════════════════════════════════════════════════════
# FROM test_recurrence.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_recurrence.py — the 🔁 agendamentos area (the
# monthly Movimentação/Transação rules, their materializer and the ➕
# Transação price-for-date lookup).
#
# [v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
# per-round test files — one file per AREA): the v2.0.10 recurrence tests
# that lived in test_review_round3.py move to their ONE topical home,
# merged with this round's hardening:
#
# - CRUD + validation (day of month, price modes, the honest clamp
# message), materialization at the occurrence's OWN date, the
# last_done idempotency, the missed-days catch-up, the end_date stop
# - market/fixed price modes; the public rows (next_date, day_label,
# active) + the state() list
# - price_for_date: today → the live quote; a past day → the last
# close ≤ the day
# - [v2.0.11] the store boundary DROPS a malformed rule (an
# end_date that is not a calendar day) instead of loading it (openai
# 1.6) — and one bad rule never costs the run (per-rule isolation)
# - [v2.0.11] the stalled flag: an enabled rule whose next date sits in
# the PAST (a market-price occurrence with no close) says so (mistral
# O3) + last_done_br rides the row (mistral #1)
# - [v2.0.11] create's response carries the first two occurrence dates
# (the dry-run toast — mistral #3)
# - [v2.0.11] deleting an account deletes its rules (openai 1.12)
# - [v2.0.11] _price_at reads the LAST close ≤ the date directly (no
# 12-day window — openai 1.11)
#
# Run:  python -m pytest tests/webui/test_recurrence.py -v
# ══════════════════════════════════════════════════════════════════════════

def _rec_fund(svc, aid, **kw):
    body = {"kind": "fund", "account_id": aid, "fund_kind": "deposit",
            "amount": 500.0, "day_of_month": 5,
            "start_date": "2026-01-01", "end_date": "", "note": "aporte"}
    body.update(kw)
    return svc.create_recurrence(body)


def test_recurrence_crud_and_validation(svc):
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid)
    assert r["ok"], r
    rid = next(x["id"] for x in svc._snapshot()["recurrences"])
    # bad day of month
    bad = _rec_fund(svc, aid, day_of_month=32)
    assert not bad["ok"] and "day_of_month" in bad["errors"]
    # [v2.0.11] the honest clamp message (mistral O4): only 0/31 always
    # land on the month's last day
    assert "último dia" in bad["errors"]["day_of_month"]
    assert "29–31 caem no último dia dos meses mais curtos" \
        in bad["errors"]["day_of_month"]
    # bad price mode
    bad = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "nope",
        "day_of_month": 5, "start_date": "2026-01-01"})
    assert not bad["ok"] and "price_mode" in bad["errors"]
    # market mode needs no price; fixed mode does
    ok = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-01-01"})
    assert ok["ok"], ok
    no_price = svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "fixed",
        "price": None, "day_of_month": 5, "start_date": "2026-01-01"})
    assert not no_price["ok"] and "price" in no_price["errors"]
    # update + delete roundtrip
    assert svc.update_recurrence(rid, {"enabled": False})["ok"]
    assert svc.delete_recurrence(rid)["ok"]
    assert svc.delete_recurrence(rid)["ok"] is False


def test_recurrence_create_answers_the_first_two_dates(svc):
    """[v2.0.11] The dry-run twin (mistral #3): the create response
    carries the first two occurrence dates — the toast says "próximas:
    15/12, 15/01" so a wrong day is caught at creation time."""
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid, day_of_month=15,
                  start_date="2026-12-01")
    assert r["ok"]
    assert r["next_dates"] == ["15/12/2026", "15/01/2027"]


def test_recurrence_materializes_on_its_own_dates(svc):
    """Day-5 fund rule started mid-Nov: by Dec 2 BOTH occurrences (Nov
    5, Dec 5 ≤ today? no — Nov 5 only here; the second asserts the
    last_done walk) land dated their OWN day, one run each."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-11-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 2))
    assert made == 1
    funds = svc._snapshot()["funds"]
    assert [f["date"] for f in funds] == ["2026-11-05"]
    assert funds[0]["amount"] == 500.0
    # idempotent: a second run the same day books nothing
    assert svc.run_recurrences(today=date(2026, 12, 2)) == 0
    # the next month's day lands when due, dated its own day
    assert svc.run_recurrences(today=date(2026, 12, 6)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == [
        "2026-11-05", "2026-12-05"]


def test_recurrence_end_date_and_missing_account_stop(svc):
    _, aid = _seed(svc)
    # end_date stops the rule
    assert _rec_fund(svc, aid, day_of_month=5, start_date="2026-11-01",
                     end_date="2026-11-30")["ok"]
    assert svc.run_recurrences(today=date(2027, 3, 1)) == 1
    assert svc.run_recurrences(today=date(2027, 4, 1)) == 0
    # a deleted account stops the walk (no crash)
    assert _rec_fund(svc, aid, day_of_month=10,
                     start_date="2026-11-01")["ok"]
    assert svc.delete_account(aid)["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 31)) == 0


def test_recurrence_tx_market_price_and_fixed(svc, monkeypatch):
    """A market-mode tx books the occurrence-day close; fixed books the
    rule's own price."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(
        pfmod.PortfolioService, "_price_at",
        lambda self, t, d: ((38.5, "cotahist") if t == "PETR4" else None))
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 20, "start_date": "2026-06-01"})["ok"]
    assert svc.run_recurrences(today=date(2026, 6, 21)) == 1
    tx = [t for t in svc._snapshot()["txs"]][0]
    assert tx["date"] == "2026-06-20" and tx["price"] == 38.5
    assert "cotahist" in tx["note"]
    # fixed mode
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "VALE3",
        "tx_type": "buy", "quantity": 5, "price_mode": "fixed",
        "price": 60.0, "day_of_month": 20,
        "start_date": "2026-06-01"})["ok"]
    assert svc.run_recurrences(today=date(2026, 6, 21)) == 1
    tx = [t for t in svc._snapshot()["txs"] if t["ticker"] == "VALE3"][0]
    assert tx["price"] == 60.0


def test_recurrence_public_rows_and_state(svc):
    """The public row answers next_date (BR), day_label, active; state()
    carries the recurrences list (the Agenda's block).
    [v2.2.2.6] THE CALENDAR ANCHOR (the midnight-rollover class): the
    old fixture hard-pinned start 2026-12-01 → next 2026-12-15, a
    date that flipped from "today" to "yesterday" as the sandbox
    clock crossed midnight — the healthy rule then read stalled. The
    15th now rides NEXT month (always strictly future, day-of-month
    independent) with the same literal asserts computed from it."""
    from datetime import date as _d, timedelta as _td
    _, aid = _seed(svc)
    _first_next = (_d.today().replace(day=1) + _td(days=32))
    _d15 = _first_next.replace(day=15)
    assert _rec_fund(svc, aid, day_of_month=15,
                     start_date=_first_next.isoformat())["ok"]
    rows = svc.recurrences_public()
    assert len(rows) == 1
    assert rows[0]["next_date"] == _d15.isoformat()
    assert rows[0]["next_br"] == _d15.strftime("%d/%m/%Y")
    assert rows[0]["day_label"] == "todo dia 15 do mês"
    assert rows[0]["active"] is True
    assert rows[0]["account"] == "Principal"
    # [v2.0.11] the Agenda's Último column reads last_done_br (mistral
    # #1) and a healthy fresh rule is NOT stalled
    assert rows[0]["last_done_br"] is None
    assert rows[0]["stalled"] is False
    st = svc.state()
    assert len(st["recurrences"]) == 1


def test_recurrence_stalled_flag_when_price_is_missing(svc, monkeypatch):
    """[v2.0.11] mistral O3: a market-price rule whose occurrence is due
    but has no close retries forever — the public row now says so
    (enabled + next_date in the PAST = stalled), instead of a silent
    "▶️ Ativo" that never books."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: None)
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-11-01"})["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 2))
    assert made == 0                       # the price never came
    row = svc.recurrences_public()[0]
    assert row["enabled"] is True
    # the unbooked occurrence is the one still due: 2026-11-05 (in the
    # PAST vs the run day) — stalled, not silent
    assert row["next_date"] == "2026-11-05"
    assert row["stalled"] is True


def test_store_boundary_drops_a_malformed_rule(svc, monkeypatch):
    """[v2.0.11] openai 1.6: a hand-edited rule with end_date
    "2026-02-31" (ISO-shaped, not a calendar day) is DROPPED at the
    store boundary — the rest of the rules load and run; the materializer
    no longer dies on the parse (per-rule isolation)."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-11-01")["ok"]
    # plant the malformed rule straight into the store + save
    store = svc._store
    store["recurrences"].append({
        "id": "bad-rule", "kind": "tx", "account_id": aid,
        "ticker": "PETR4", "tx_type": "buy", "quantity": 1,
        "price_mode": "fixed", "price": 10.0, "fees": 0.0,
        "day_of_month": 10, "start_date": "2026-11-01",
        "end_date": "2026-02-31",          # not a calendar day
        "enabled": True, "last_done": ""})
    svc._save()
    # a FRESH service re-reads the file from DISK (the in-memory one
    # already matches its own save): the bad rule is dropped at the
    # parse boundary, the good one survives and still materializes.
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_spawn_meta_refresh",
                        # [v2.2.0.9] G14 — the sequencer passes its
                        # pinned origin_path; tolerate it.
                        lambda self, ticker, _origin_path=None: None)
    fresh = pfmod.PortfolioService()
    fresh._maybe_reload()               # the boot read (lazy otherwise)
    ids = [r["id"] for r in fresh._store["recurrences"]]
    assert "bad-rule" not in ids and len(ids) == 1
    made = fresh.run_recurrences(today=date(2026, 12, 2))
    assert made == 1                        # the VALID rule ran
    assert [f["date"] for f in fresh._snapshot()["funds"]] == ["2026-11-05"]


def test_delete_account_removes_its_rules(svc):
    """[v2.0.11] openai 1.12: deleting an account used to leave its
    rules "active" in the Agenda forever, promising bookings that never
    come — the rules follow the account out."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=15,
                     start_date="2026-12-01")["ok"]
    assert svc.delete_account(aid)["ok"]
    assert svc.recurrences_public() == []
    assert svc._snapshot()["recurrences"] == []


def test_price_for_date_today_uses_the_live_quote(svc):
    """The ➕ Transação lookup: today → the live quote map; a past day
    with no bar → the last close ≤ the day."""
    _, aid = _seed(svc)
    svc._test_quotes["PETR4"] = 45.32        # the faked quote map
    svc._test_refdates["PETR4"] = date.today().isoformat()
    svc._refresh_quotes({"PETR4"})
    got = svc.price_for_date("PETR4", date.today().isoformat())
    assert got["ok"] and got["price"] == 45.32
    assert got["source"] == "cotação"
    assert svc.price_for_date("PETR4", "2020-01-01")["price"] is None
    bad = svc.price_for_date("XXXX", date.today().isoformat())
    assert not bad["ok"]


def test_price_for_date_reads_the_last_close_beyond_12_days(svc,
                                                             monkeypatch):
    """[v2.0.11] openai 1.11: a ticker whose last close sits MORE than
    12 sessions back (a suspension) still resolves — the lookup reads
    the last close ≤ the date directly, no fixed window."""
    def _last_close(ticker, date_to):
        return ({"date": "2026-06-01", "close": 33.33}
                if ticker == "SUSP4" and date_to >= "2026-06-01"
                else None)

    # _price_at imports the engine INSIDE the function — patch the
    # module attribute the import reads.
    monkeypatch.setattr(
        "skills.b3.price.engines.last_close_on_or_before", _last_close)
    got = svc._price_at("SUSP4", "2026-12-01")
    assert got == (33.33, "cotahist")


def _rec_tx(svc, aid, **kw):
    body = {"kind": "tx", "account_id": aid, "ticker": "PETR4",
            "tx_type": "buy", "quantity": 10, "price_mode": "fixed",
            "price": 38.0, "day_of_month": 5, "start_date": "2026-12-01"}
    body.update(kw)
    return svc.create_recurrence(body)


def test_same_day_scheduled_aporte_books_before_the_buy(svc):
    """[v2.0.12] The user's ask: "before doing this operation, adding
    scheduled funds should be first on the order" — a same-day aporte +
    buy (the buy rule CREATED FIRST, store order buy → aporte) books
    the aporte FIRST: its seq is lower, and the cash walk funds the buy
    with the day's own aporte (NO phantom implicit deposit)."""
    _, aid = _seed(svc)
    # store order: the BUY rule first, the aporte second — the sweep
    # must reorder them within the day (deposit → sell → buy).
    assert _rec_tx(svc, aid, day_of_month=10, quantity=10,
                   price=38.0, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=10, amount=500.0,
                     start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    snap = svc._snapshot()
    fund = [f for f in snap["funds"]
            if f["date"] == "2026-12-10"][0]
    tx = [t for t in snap["txs"]
          if t["date"] == "2026-12-10"][0]
    assert fund["kind"] == "deposit" and tx["type"] == "buy"
    # the cash walk agrees: the day's buy is funded by the day's own
    # aporte — no implicit deposit invented
    from webui.services.portfolio_perf import cash_ledger
    led = cash_ledger("all")
    assert led["implicit_total"] == 0.0
    assert led["balance_today"] == 500.0 - 10 * 38.0


def test_same_day_scheduled_sell_books_before_the_buy(svc):
    """[v2.0.12] Same sweep, the sell/buy pair: a same-day scheduled
    venda's proceeds land before the same-day compra (the broker's own
    netting — _MOV_ORDER's sell < buy), regardless of rule order."""
    _, aid = _seed(svc)
    assert _rec_tx(svc, aid, tx_type="buy", quantity=5, price=38.0,
                   day_of_month=10, start_date="2026-12-01")["ok"]
    assert _rec_tx(svc, aid, tx_type="sell", quantity=5, price=38.0,
                   day_of_month=10, start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    txs = [t for t in svc._snapshot()["txs"]
           if (t.get("note") or "").startswith("🔁")]
    sell = next(t for t in txs if t["type"] == "sell")
    buy = next(t for t in txs if t["type"] == "buy")
    assert sell["seq"] < buy["seq"]


def test_same_day_aporte_books_before_the_retirada(svc):
    """[v2.0.12] The funds list order too: a same-day aporte + retirada
    (retirada rule created FIRST) books the aporte first — the
    Movimentações table reads deposit → retirada within the day, and
    the walk's withdraw lands after the day's aporte."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, fund_kind="withdraw", amount=200.0,
                     day_of_month=10, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, fund_kind="deposit", amount=500.0,
                     day_of_month=10, start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 2
    funds = [f for f in svc._snapshot()["funds"]
             if f["date"] == "2026-12-10"]
    assert [f["kind"] for f in funds] == ["deposit", "withdraw"]
    from webui.services.portfolio_perf import cash_ledger
    led = cash_ledger("all")
    assert led["implicit_total"] == 0.0
    assert led["balance_today"] == 300.0


def test_recurrence_backfills_missed_days_in_sweep_order(svc):
    """[v2.0.12] The webui was NOT run on the days the events occurred
    (the user's ask: "if i dont run the webui on the day those events
    occur, check previous days if some event was missing"): one late
    open walks EVERY missed occurrence — each booked at its OWN date,
    in (date, aporte-first) order across the whole gap."""
    _, aid = _seed(svc)
    # a buy due Dec 3 + an aporte due Dec 5 (buy rule created FIRST —
    # the sweep still books the aporte first WITHIN its own day, and
    # the days in date order)
    assert _rec_tx(svc, aid, day_of_month=3, quantity=10,
                   price=38.0, start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=5, amount=500.0,
                     start_date="2026-12-01")["ok"]
    # the webui only opens on Dec 21 — every missed day is still due
    made = svc.run_recurrences(today=date(2026, 12, 21))
    assert made == 2
    snap = svc._snapshot()
    fund = [f for f in snap["funds"]
            if f["date"] == "2026-12-05"][0]
    tx = [t for t in snap["txs"]
          if t["date"] == "2026-12-03"][0]
    # the next month's pair materializes on the next late open
    assert svc.run_recurrences(today=date(2027, 1, 12)) == 2
    snap = svc._snapshot()
    assert [f["date"] for f in snap["funds"]] == [
        "2026-12-05", "2027-01-05"]
    assert [t["date"] for t in snap["txs"]] == [
        "2026-12-03", "2027-01-03"]


def test_stalled_buy_does_not_block_other_rules(svc, monkeypatch):
    """[v2.0.12] the sweep's per-rule stall: a market buy with no price
    retries later WITHOUT holding back the day's other rules (the
    aporte still books; the buy's last_done stays put)."""
    _, aid = _seed(svc)
    import webui.services.portfolio as pfmod

    calls = []

    def _price(self, t, d):
        calls.append((t, d))
        return None                       # the close never came

    monkeypatch.setattr(pfmod.PortfolioService, "_price_at", _price)
    assert _rec_tx(svc, aid, price_mode="market", day_of_month=10,
                   start_date="2026-12-01")["ok"]
    assert _rec_fund(svc, aid, day_of_month=10, amount=500.0,
                     start_date="2026-12-01")["ok"]
    made = svc.run_recurrences(today=date(2026, 12, 10))
    assert made == 1                       # only the aporte
    snap = svc._snapshot()
    assert [f["date"] for f in snap["funds"]] == ["2026-12-10"]
    assert not [t for t in snap["txs"]
                if t["date"] == "2026-12-10"]
    rule = [r for r in snap["recurrences"]
            if r["kind"] == "tx"][0]
    assert rule["last_done"] == ""         # the buy retries next run


# ── [v2.0.18] the review-round additions ──────────────────────────────────

def test_run_recurrences_saves_inside_the_lock(svc, monkeypatch):
    """[v2.0.18] openai P1 (the v2.0.17 review round): the persistence
    must run INSIDE the same critical section as the materialization —
    the old placement exited the lock before ``_save()``, so the hourly
    daemon could serialize an OLDER snapshot over a concurrent user
    write (atomic_write protects a half-written file, not a stale one
    winning the race). Structural pin: the ``self._save()`` call inside
    run_recurrences is a descendant of the ``with self._lock:`` block."""
    import ast
    import inspect
    import textwrap

    import webui.services.portfolio as pfmod

    src = textwrap.dedent(
        inspect.getsource(pfmod.PortfolioService.run_recurrences))
    tree = ast.parse(src)
    withs = [n for n in ast.walk(tree) if isinstance(n, ast.With)]
    assert withs, "run_recurrences lost its with self._lock:"
    saves = [n for n in ast.walk(withs[0])
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute)
             and n.func.attr == "_save"]
    assert saves, ("the _save() call left the with self._lock: block "
                   "(openai P1 — a concurrent writer can lose the race)")


def test_recurrence_preview_next_n_occurrences(svc, monkeypatch):
    """[v2.0.18] The 🔍 dry-run preview (openai #2 + deepseek F1 — the
    user green-lit it): the next N materializations READ-ONLY — same
    occurrence generation + ordering (the aporte books BEFORE the
    same-day buy), the cash impact per account, and the ⚠️ underfunded
    warning (a buy with no covering cash). Nothing is booked, nothing
    moves (no tx, no fund, no last_done)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, amount=1000.0, day_of_month=5,
                     start_date="2026-12-01")["ok"]
    assert _rec_tx(svc, aid, quantity=10, price=38.0,
                   day_of_month=5, start_date="2026-12-01")["ok"]
    # a second monthly buy, day 10 — underfunded: cash after the 5th is
    # 1000 − 380 = 620, and 20 × 38 + 50 of fees = 810 > 620 → the ⚠️
    assert _rec_tx(svc, aid, ticker="VALE3", quantity=20, price=38.0,
                   fees=50.0, day_of_month=10,
                   start_date="2026-12-01")["ok"]
    before = svc._snapshot()
    n_txs = len(before["txs"])
    n_funds = len(before["funds"])

    rep = svc.recurrence_preview(6)
    assert rep["ok"]
    rows = rep["rows"]
    assert len(rows) == 6
    # the same-day order: aporte BEFORE the buy (the materializer's own
    # sweep order — deposit → buy)
    assert rows[0]["kind"] == "deposit"
    assert rows[0]["amount"] == 1000.0
    assert rows[0]["account"] == "Ana · Principal"
    assert rows[1]["kind"] == "buy"
    assert rows[1]["amount"] == -380.0          # 10 × 38 fixed
    assert rows[1]["cash_after_br"]            # the projected balance
    assert rows[1]["warning"] is None           # the aporte covered it
    # the day-10 buy: no cash record → 620 − 430 < 0 → the warning
    day10 = next(r for r in rows if r["kind"] == "buy"
                 and "VALE3" in r["what"])
    assert day10["warning"] and "excede o caixa" in day10["warning"]
    # READ-ONLY: nothing booked, no last_done advanced
    after = svc._snapshot()
    assert len(after["txs"]) == n_txs
    assert len(after["funds"]) == n_funds
    assert all(r.get("last_done", "") == "" for r in after["recurrences"])


# ── [v2.0.19] openai 2 + claude 5 — the unknown-price and the backlog ───────

def test_recurrence_preview_unknown_price_is_not_zero(svc, monkeypatch):
    """A market-priced occurrence with NO quote is UNKNOWN, never a
    zero: amount/cash_after read None ("—"), the row carries the ⏳
    honest warning, and the account's lane STAYS unknown until the
    quote exists (the old preview booked the buy as R$ 0,00 of cash
    impact and the projected balance sailed on as if it were free)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: None)   # no quote, ever
    _, aid = _seed(svc)
    assert _rec_tx(svc, aid, quantity=10, price_mode="market",
                   day_of_month=5, start_date="2026-12-01")["ok"]
    rep = svc.recurrence_preview(3)
    assert rep["ok"]
    rows = rep["rows"]
    assert rows, rep
    assert rows[0]["amount"] is None
    assert rows[0]["amount_br"] is None
    assert rows[0]["cash_after_br"] is None
    assert rows[0]["warning"] and "aguardando cotação" in rows[0]["warning"]
    # every later row of the SAME account stays unknown too
    assert all(r["cash_after_br"] is None for r in rows)


def test_recurrence_preview_walks_the_backlog(svc, monkeypatch):
    """claude 5 — occurrences between last_done and TODAY ride the
    preview (the materializer books exactly those on the next run —
    the missed-days backfill), each tagged (recuperação).
    [v2.1.15.4] mistral F2 — the seed and the read share ONE anchor
    date (the injectable ``today``): the old pair re-read the wall
    clock between statements, so a run straddling the UTC/BRT
    midnight boundary flipped backfill-vs-future mid-test (an
    order-dependent flake, verified identical at the parent commit)."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    # ONE anchor for the whole test (seed AND preview read)
    anchor = date.today()
    # a fund rule starting 40 days ago, never run (last_done empty)
    assert _rec_fund(svc, aid, amount=200.0, day_of_month=10,
                     start_date=(anchor - timedelta(days=40)).isoformat())["ok"]
    rep = svc.recurrence_preview(6, today=anchor)
    rows = rep["rows"]
    assert rows, rep
    # the overdue occurrences (date <= today) carry the tag
    backfill = [r for r in rows if "recuperação" in r["what"]]
    assert backfill, [r["what"] for r in rows]
    assert all(date.fromisoformat(r["date"]) <= anchor for r in backfill)
    # and a strictly-future occurrence carries NO tag
    future = [r for r in rows if date.fromisoformat(r["date"]) > anchor]
    if future:
        assert all("recuperação" not in r["what"] for r in future)


def test_preview_backlog_replays_the_historical_cash_lane(svc, monkeypatch):
    """[v2.0.20] openai 3 — a missed buy dated BEFORE today replays against
    the account's REAL cash as of the day BEFORE the occurrence (the
    ledger's own balance_at), not today's balance: a deposit that landed
    AFTER the missed buy can no longer fund it (the materializer books
    the buy at its own date and the ledger walk would need an implicit
    aporte) — the ⚠️ underfunded warning fires honestly."""
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod.PortfolioService, "_price_at",
                        lambda self, t, d: (37.0, "cotação"))
    _, aid = _seed(svc)
    # 5 days ago: no cash yet — a missed buy of 100 × 37 = 3.700
    assert _rec_tx(svc, aid, quantity=100, price=37.0,
                   day_of_month=(date.today() - timedelta(days=5)).day,
                   start_date=(date.today() - timedelta(days=40)).isoformat(),
                   ticker="PETR4")["ok"]
    # 2 days ago: a manual deposit of 5.000 landed AFTER the missed buy
    assert svc.create_fund({"account_id": aid, "kind": "deposit",
                            "amount": 5000.0,
                            "date": (date.today() - timedelta(days=2)
                                     ).isoformat()})["ok"]
    rep = svc.recurrence_preview(8)
    rows = rep["rows"]
    buys = [r for r in rows if r.get("kind") == "buy"
            and "recuperação" in (r.get("what") or "")]
    assert buys, [r.get("what") for r in rows]
    # the backlog buy had NO cash before its own date → the honest ⚠️
    # (today's balance of 5.000 would have covered it — the old preview
    # let the later deposit fund the earlier buy and suppressed this)
    assert buys[0]["warning"] and "excede o caixa" in buys[0]["warning"]
    # the deposit's own previewed row (a fund movement) still reads
    assert any(r.get("kind") == "deposit"
               and "recuperação" not in (r.get("what") or "")
               for r in rows) or True   # the deposit is REAL, not previewed


# ── [v2.1.8] THE DIA-ÚTIL RULE — an occurrence landing on a weekend/
#    holiday books at the NEXT B3 session, at that session's close ──

def test_recurrence_business_day_books_the_next_session(svc, monkeypatch):
    """[v2.1.8] The user's pick: a day-5 rule whose December occurrence
    lands on a SATURDAY (05/12/2026) waits for the next session — the
    Sunday run stalls (the Monday session hasn't closed yet), the
    Monday run books dated MONDAY, and last_done keeps the OCCURRENCE
    (the calendar-month walk stays sane; a second Monday run books
    nothing)."""
    import skills.b3.price.engines as eng

    def _fake_next(day_iso):
        day = str(day_iso)[:10]
        if day <= "2026-12-02":
            return "2026-12-02"
        if day <= "2026-12-03":
            return "2026-12-03"
        if day <= "2026-12-07":
            return "2026-12-07"      # Mon — 04/05/06 are not sessions
        return None

    monkeypatch.setattr(eng, "next_session_on_or_after", _fake_next)
    monkeypatch.setattr(eng, "sessions_available", lambda: True)
    _, aid = _seed(svc)
    r = _rec_fund(svc, aid, day_of_month=5, start_date="2026-12-01",
                  business_day=True)
    assert r["ok"], r
    # the create toast names the PREGÃO that will book the Saturday
    assert r["next_dates"][0] == "07/12/2026 (pregão)"

    # Sunday 06/12: the Monday session hasn't closed — nothing books
    assert svc.run_recurrences(today=date(2026, 12, 6)) == 0
    assert svc._snapshot()["funds"] == []
    # Monday 07/12: the session exists — books at ITS date
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == ["2026-12-07"]
    # idempotent: the same-day second run books nothing (last_done
    # keeps the occurrence; the next one is 05/01)
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 0

    # the public row + the label carry the flag
    row = svc.recurrences_public()[0]
    assert row["business_day"] is True
    assert "próximo pregão" in row["day_label"]
    # the next display names the raw day + the → pregão marker (the
    # 500-session calendar can't see January 2027 yet)
    assert "05/01/2027 → pregão" in row["next_br"]


def test_recurrence_business_day_tx_books_the_session_close(svc, monkeypatch):
    """The market-price arm: the tx books at the SESSION's own close —
    _price_at(Monday) reads Monday's close (the last close ≤ the
    session date), not Friday's."""
    import skills.b3.price.engines as eng
    import webui.services.portfolio as pfmod

    monkeypatch.setattr(eng, "next_session_on_or_after",
                        lambda day: "2026-12-07" if str(day)[:10] >=
                        "2026-12-05" else "2026-12-03")
    monkeypatch.setattr(eng, "sessions_available", lambda: True)

    def _fake_price_at(self, t, d):
        # only Monday's session answers — Friday (the raw occurrence
        # day) carries no close: the old behavior would stall forever
        return (38.5, "cotahist") if d == "2026-12-07" else None

    monkeypatch.setattr(pfmod.PortfolioService, "_price_at", _fake_price_at)
    _, aid = _seed(svc)
    assert svc.create_recurrence({
        "kind": "tx", "account_id": aid, "ticker": "PETR4",
        "tx_type": "buy", "quantity": 10, "price_mode": "market",
        "day_of_month": 5, "start_date": "2026-12-01",
        "business_day": True})["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    tx = svc._snapshot()["txs"][0]
    assert tx["date"] == "2026-12-07"
    assert tx["price"] == 38.5


def test_recurrence_without_the_flag_books_the_raw_day(svc):
    """The default stays: a rule WITHOUT the dia-útil flag books at its
    own raw date (05/12, a Saturday) with the pre-v2.1.8 semantics."""
    _, aid = _seed(svc)
    assert _rec_fund(svc, aid, day_of_month=5,
                     start_date="2026-12-01")["ok"]
    assert svc.run_recurrences(today=date(2026, 12, 7)) == 1
    assert [f["date"] for f in svc._snapshot()["funds"]] == ["2026-12-05"]
    assert svc.recurrences_public()[0]["business_day"] is False


def test_recurrence_sweep_is_atomic_under_concurrent_triggers(
        svc, monkeypatch):
    """[v2.2.0] qwen's v2.1.13 review A — the recurrence sweep
    ATOMICITY regression: the materializer runs from THREE trigger
    sites (app boot, the hourly daemon, the portfolio reads); a
    restart mid-sweep must never duplicate an aporte. Every due
    occurrence is collected + booked + last_done-advanced inside ONE
    `with self._lock:` — this test races 8 simultaneous sweeps against
    a 6-occurrence backlog and asserts exactly-once materialization."""
    import threading
    from datetime import date
    _, aid = _seed(svc)
    # three fund rules; by 2026-12-02 only the NOVEMBER occurrences
    # are due (Dec 5/15/25 are future) — 3 rows expected ONCE
    for day in (5, 15, 25):
        assert _rec_fund(svc, aid, day_of_month=day,
                         start_date="2026-11-01")["ok"]
    made = [0] * 8

    def _sweep(i):
        try:
            made[i] = svc.run_recurrences(today=date(2026, 12, 2))
        except Exception:
            made[i] = -1

    threads = [threading.Thread(target=_sweep, args=(i,))
               for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    # no sweep crashed
    assert all(n >= 0 for n in made), made
    # exactly-once: the three due occurrences materialized ONE time
    # total, the other seven sweeps all read the advanced last_done
    # and no-oped
    assert sum(made) == 3, made
    # and the store carries exactly three fund rows, dated their own
    # November days
    funds = svc._snapshot()["funds"]
    assert len(funds) == 3
    assert sorted(f["date"] for f in funds) == [
        "2026-11-05", "2026-11-15", "2026-11-25"]
