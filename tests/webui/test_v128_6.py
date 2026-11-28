"""tests/webui/test_v128_6.py — v1.28.6: the color-scheme registry + B3SA3 round.

Covers the version's five fronts:

  1. THE VOCAB REGISTRY — skills/_colors/vocab.py is the ONE home of the
     vocabulary color schemes: cargo/tipo (moved verbatim from insiders,
     the v1.26.1 tests keep passing), the NEW ativo vocabulary (Ações,
     Debêntures, Opção de Compra/Venda, Outros…), the user's Google-Sheets
     ticker-ending rules (3 ON yellow · 4 PN green · 5 PNA violet ·
     6 PNB rose · 11 UNIT sky · 32-39 BDR orange) and the ISIN type codes
     (ACNOR/ACNPR/ACNPA/ACNPB/CDAM, matched by contains).
  2. THE CLIENT MIRROR — app.js's TK_SUFFIX_COLORS / ISIN_TYPE_COLORS
     dicts are identical to the Python ones (anti-drift: the JS literals
     are JSON-parseable so this test reads them straight from the file),
     and the pill-column alignment logic exists (cargo/tipo/ativo headers
     left-align with their pills).
  3. POR ATIVO — the by_tipo twin on the asset-class axis: the VLMO
     query engine aggregates by Tipo_Ativo and the InsiderService subtab
     ships KPIs + the pill table + colored charts; the Movimentações
     tables render the ATIVO pill too.
  4. B3SA3 — the four letters-only ticker regexes that rejected B3's own
     ticker now accept stem digits (bridge lookups, the cotahist quote
     universe, validate_ticker, the Painel's add-ticker JS), and the
     bridge's FCA fast-path now ensures dividends (proventos for
     locally-resolved tickers like B3SA3).
  5. SYNC HONESTY — the sync_guard registry passes verbose=True to the
     CVM engines ([itr] lines in the drawer + terminal), "partial" engine
     results surface as FAILURES (the job reports FALHOU, not
     "concluída" over a failed year), and brapi is fully gone (the Beta
     engine reads the local COTAHIST proxy; the package + docs deleted).

Run:  python -m pytest tests/webui/test_v128_6.py -v
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from data_sources.cvm.vlmo.catalog import SCHEMA_SQL as VLMO_SCHEMA  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
APP_JS = REPO / "webui" / "static" / "js" / "app.js"
TEST = "11222333000181"


# ── shared fixture helpers ───────────────────────────────────────────────────

def _bridge(root: Path, pairs: list[tuple[str, str]]) -> None:
    b = sqlite3.connect(str(root / "cvm" / "bridge.db"))
    b.execute("""CREATE TABLE IF NOT EXISTS ticker_map (
        ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT, trading_name TEXT,
        cnpj TEXT, denom_social TEXT, denom_comerc TEXT, sit TEXT,
        setor_ativ TEXT, tp_merc TEXT, synced_at TEXT)""")
    for ticker, cnpj in pairs:
        b.execute("INSERT INTO ticker_map (ticker, cnpj) VALUES (?, ?)",
                  (ticker, cnpj))
    b.commit()
    b.close()


# (date, cargo, tipo, ATIVO, qty, price, volume) — the asset classes the
# user enumerated, AÇÕES the clear most-frequent winner.
_VLMO_ROWS = [
    ("2026-01-10", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 1000, 10.0, 10000.0),
    ("2026-01-20", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 200, 10.5, 2100.0),
    ("2026-01-15", "Diretor ou Vinculado", "Venda à vista", "OPÇÃO DE VENDA", 500, 11.0, 5500.0),
    ("2026-02-01", "Conselho de Administração ou Vinculado", "Posse", "AÇÕES", 2000, None, None),
    ("2026-02-10", "Controlador ou Vinculado", "Ações de plano de remuneração", "OPÇÃO DE COMPRA", 300, None, None),
    ("2026-03-01", "Diretor ou Vinculado", "Desligamento/saída", "OUTROS", 100, None, None),
]


@pytest.fixture()
def vlmo_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("TEST4", TEST)])
    v = sqlite3.connect(str(cvm / "vlmo.db"))
    v.executescript(VLMO_SCHEMA)
    for dt, cargo, tipo, ativo, qty, price, vol in _VLMO_ROWS:
        v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                     Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                     Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (TEST, dt, cargo, tipo, ativo, qty, price, vol))
    v.commit()
    v.close()
    return tmp_path


# ── 1. The vocab registry (skills/_colors/vocab.py) ─────────────────────────

def test_vocab_cargo_tipo_moved_verbatim():
    """The v1.26.1 cargo/tipo vocabularies now live in the registry —
    same keys, same colors (the re-export keeps old imports working)."""
    from skills._colors.vocab import CARGO_COLORS, TIPO_COLORS, cargo_color, tipo_color
    assert cargo_color("Diretor ou Vinculado") == "#0d9488"
    assert cargo_color("Controlador ou Vinculado") == "#7c3aed"
    assert tipo_color("Compra à vista") == "#16a34a"
    assert tipo_color("Venda à vista") == "#dc2626"
    # the old import path still resolves (tests + any caller)
    from webui.services.insiders import (  # noqa: F401
        CARGO_COLORS as _C, TIPO_COLORS as _T, cargo_color as _cc)
    assert _C is CARGO_COLORS and _T is TIPO_COLORS
    # the package re-exports them too
    from skills._colors import cargo_color as _pkg_cc, ATIVO_COLORS
    assert _pkg_cc is cargo_color and ATIVO_COLORS


def test_vocab_ticker_suffix_scheme():
    """The user's spreadsheet rules: one hue per ending, stable hash
    fallback for the rest (7, 8, 12, foreign…)."""
    from skills._colors.vocab import (
        ticker_suffix, ticker_suffix_color, ticker_suffix_label)
    assert ticker_suffix("PETR4") == "4"
    assert ticker_suffix_color("PETR4") == "#16a34a"      # PN green
    assert ticker_suffix_color("VALE3") == "#ca8a04"      # ON yellow
    assert ticker_suffix_color("KLBN11") == "#0369a1"     # UNIT sky
    assert ticker_suffix_color("TAEE11") == "#0369a1"
    assert ticker_suffix_color("CMIG4") == "#16a34a"
    assert ticker_suffix_color("ELET5") == "#7c3aed"      # PNA violet
    assert ticker_suffix_color("ELET6") == "#be185d"      # PNB rose
    assert ticker_suffix_color("AAPL34") == "#ea580c"     # BDR orange
    assert ticker_suffix_color("MSFT35") == "#ea580c"
    assert ticker_suffix("AAPL34") == "BDR"
    # labels carry the PT-BR class names (tooltips)
    assert ticker_suffix_label("PETR4") == "PN — Ação Preferencial"
    assert ticker_suffix_label("KLBN11") == "UNIT — Units / FIIs / ETFs"
    # unknown endings: stable fallback, never empty
    c1 = ticker_suffix_color("ODPV7")
    assert c1.startswith("#") and c1 == ticker_suffix_color("ODPV7")
    # case/whitespace tolerant
    assert ticker_suffix_color(" petr4 ") == "#16a34a"
    # B3's own ticker (the v1.28.6 regex fix) paints fine
    assert ticker_suffix_color("B3SA3") == "#ca8a04"


def test_vocab_isin_scheme():
    """The user's spreadsheet rules: the embedded security-type code
    picks the hue (contains-match, the same strategy), fallback else."""
    from skills._colors.vocab import isin_type, isin_type_color, isin_type_label
    assert isin_type("BRPETRACNPR4") == "ACNPR"
    assert isin_type_color("BRPETRACNPR4") == "#16a34a"   # PN green
    assert isin_type_color("BRPETRACNOR3") == "#ca8a04"   # ON yellow
    assert isin_type_color("BRBBSECDAM3") == "#0369a1"    # Unit sky
    assert isin_type_color("BRSIMHACNPA3") == "#7c3aed"   # Classe A violet
    assert isin_type_color("BRSIMHACNPB3") == "#be185d"   # Classe B rose
    assert "Ordinária" in isin_type_label("BRPETRACNOR3")
    # unknown ISIN → stable fallback (synthetic/legacy codes included)
    c = isin_type_color("BRPETR00000379")
    assert c.startswith("#") and c == isin_type_color("BRPETR00000379")
    assert isin_type("") == "" and isin_type(None) == ""


def test_vocab_ativo_scheme():
    """The Movimentações Ativo vocabulary: Ações teal, Debêntures sky,
    call green, put red, Outros slate — case-insensitive + prefixes."""
    from skills._colors.vocab import ativo_color
    assert ativo_color("AÇÕES") == "#0d9488"
    assert ativo_color("Ações") == "#0d9488"          # case-insensitive
    assert ativo_color("PN") == "#0d9488"             # share-class forms
    assert ativo_color("DEBÊNTURES") == "#0369a1"
    assert ativo_color("Debêntures Conversíveis") == "#0369a1"
    assert ativo_color("OPÇÃO DE COMPRA") == "#16a34a"
    assert ativo_color("Opção de Venda") == "#dc2626"
    assert ativo_color("OUTROS") == "#64748b"
    # unseen values → stable hash fallback (never empty)
    c = ativo_color("Títulos de Infraestrutura")
    assert c.startswith("#") and c == ativo_color("Títulos de Infraestrutura")


# ── 2. The client mirror (app.js) — anti-drift + alignment logic ────────────

def _js_dict(name: str) -> dict:
    """Extract a JSON-parseable dict literal from app.js by name."""
    src = APP_JS.read_text(encoding="utf-8")
    m = re.search(r"var\s+" + name + r"\s*=\s*(\{[^;]+?\})\s*;", src, re.S)
    assert m, f"{name} not found in app.js"
    return json.loads(m.group(1))


def test_js_ticker_suffix_colors_mirror_python():
    """app.js's TK_SUFFIX_COLORS is EXACTLY the Python registry's dict —
    the anti-drift contract (both sides wear the same hues)."""
    from skills._colors.vocab import TICKER_SUFFIX_COLORS
    assert _js_dict("TK_SUFFIX_COLORS") == dict(TICKER_SUFFIX_COLORS)


def test_js_isin_type_colors_mirror_python():
    from skills._colors.vocab import ISIN_TYPE_COLORS
    assert _js_dict("ISIN_TYPE_COLORS") == dict(ISIN_TYPE_COLORS)


def test_js_pill_alignment_and_pill_builder():
    """The renderer skips th-num on pill columns (cargo/tipo/ativo
    headers left-align with their pills) and the ticker pill builder
    exists with the safeColor + 8%-alpha background contract."""
    src = APP_JS.read_text(encoding="utf-8")
    assert "var pillCols = {};" in src
    assert "ci > 0 && !pillCols[ci] ? 'th-num' : ''" in src
    assert "function tkPillHtml(ticker, cls)" in src
    assert "class=\"v-pill" in src
    # the Painel add-ticker regex accepts stem digits (B3SA3, A1MD34)
    assert re.search(r"_HM_TICKER_RE = /\^\[A-Z\]\[A-Z0-9\]\{3,5\}", src)
    # the pill wears the surfaces: rankings, cards, carteira, screener
    assert "tkPillHtml(item.ticker)" in src          # ticker-row
    assert "tkPillHtml(tc.ticker)" in src            # ticker KPI cards
    assert "tkPillHtml(r.ticker)" in src             # carteira positions
    assert "tkPillHtml(t.ticker)" in src             # ledger + observados


def test_css_vpill_shape_exists():
    """The .v-pill shape-only class (the .ins-pill twin) + the
    identity-card size variant exist in app.css; the cache-bust bump
    (?v=93 — [v1.28.6 fix 1] bumped it again) shipped the round."""
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".v-pill {" in css
    assert ".v-pill-lg" in css
    base = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")
    assert "app.js?v=93" in base and "app.css?v=93" in base
    assert "v1.28.6" in base


def test_templates_render_pills():
    """The Identificação table ships the ISIN pill; the identity card
    ships the ticker pill; the Insiders nav gains Por Ativo."""
    visao = (REPO / "webui" / "templates" / "partials" / "tab_visao_geral.html").read_text(encoding="utf-8")
    assert "header.isin_color" in visao and "v-pill" in visao
    identity = (REPO / "webui" / "templates" / "partials" / "identity_card.html").read_text(encoding="utf-8")
    assert "header.ticker_color" in identity and "v-pill-lg" in identity
    ins = (REPO / "webui" / "templates" / "partials" / "tab_insiders.html").read_text(encoding="utf-8")
    assert "by_ativo" in ins and "Por Ativo" in ins
    assert "ins:by_ativo" in ins          # the lazy-load hook


# ── 3. Por Ativo — the engine + the service subtab ──────────────────────────

def test_vlmo_by_ativo_engine(vlmo_root):
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", by_ativo=True, limit=30)
    assert r["status"] == "ok"
    agg = {row["Tipo_Ativo"]: row for row in r["by_ativo"]}
    assert agg["AÇÕES"]["transaction_count"] == 3          # 2 compras + posse
    assert agg["AÇÕES"]["total_volume"] == pytest.approx(12100.0)
    assert agg["OPÇÃO DE VENDA"]["transaction_count"] == 1
    assert agg["OPÇÃO DE VENDA"]["total_volume"] == pytest.approx(5500.0)
    assert agg["OPÇÃO DE COMPRA"]["total_qty"] == pytest.approx(300.0)
    assert agg["OUTROS"]["total_volume"] in (None, 0)      # posse → no volume


def test_insiders_by_ativo_payload(vlmo_root):
    """The Por Ativo subtab: KPIs, the pill table (each class its color),
    and the per-class colored count chart — the by_tipo twin."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.by_ativo("TEST4")
    assert out["status"] == "ok"
    labels = [k["label"] for k in out["kpis"]]
    assert "Classes de Ativo" in labels and "Mais Frequente" in labels
    freq = [k for k in out["kpis"] if k["label"] == "Mais Frequente"][0]
    assert "AÇÕES" in freq["value"]            # 3× — the clear winner

    tbl = [s for s in out["sections"]
           if s.get("type") == "table" and "por Ativo" in s.get("title", "")][0]
    assert tbl["sortable"]
    by_first = {r[0]["text"]: r for r in tbl["rows"]}
    assert by_first["AÇÕES"][0]["pill"] == ativo_color("AÇÕES")
    assert by_first["OPÇÃO DE VENDA"][0]["pill"] == ativo_color("OPÇÃO DE VENDA")
    assert by_first["OPÇÃO DE COMPRA"][3] == "—"   # no price → no volume
    assert "12.100" in by_first["AÇÕES"][3]

    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    count_chart = [c for c in charts if c["title"] == "Movimentações por Ativo"]
    assert count_chart
    ds = count_chart[0]["chart_data"]["data"]["datasets"][0]
    assert len(set(ds["backgroundColor"])) >= 4      # per-class colors


def test_insiders_tx_rows_ativo_pill(vlmo_root):
    """The Movimentações tables render the ATIVO column as a pill too
    (the cargo/tipo twin — third pill of the row)."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.transactions("TEST4")
    assert out["status"] == "ok"
    tbl = [s for s in out["sections"] if s.get("type") == "table"
           and s["title"].startswith("Movimentações de Insiders")][0]
    r0 = tbl["rows"][0]
    assert r0[3]["pill"] == ativo_color(r0[3]["text"])
    # the overview preview shares the same builder
    ov = svc.overview("TEST4")
    prev = [s for s in ov["sections"] if s.get("type") == "table"
            and "Últimas Movimentações" in s.get("title", "")][0]
    assert prev["rows"][0][3]["pill"]


def test_registry_has_by_ativo():
    """insiders:by_ativo is registered — the /sections/ route + the
    lazy-load hook resolve it."""
    from webui.adapters.registry import has, adapters_info
    assert has("insiders:by_ativo")
    entry = [e for e in adapters_info() if e["key"] == "insiders:by_ativo"][0]
    assert entry["family"] == "insiders"
    assert entry["label"] == "Insiders — Por Ativo"


# ── 4. B3SA3 — the ticker-regex family + the dividends fast-path ────────────

def test_bridge_ticker_re_accepts_b3sa3():
    """The DFP/ITR/FRE/IPE lookup gate accepts stem digits — B3SA3 and
    BDRs resolve. The shape is the v1.22 validators' strict superset
    (option SYMBOLS are well-formed too — they simply never resolve to
    a company in FCA/CAD, the DBs' job); garbage is still rejected."""
    from data_sources.cvm._bridge import looks_like_ticker
    for tk in ("B3SA3", "A1MD34", "PETR4", "VALE3", "KLBN11", "AAPL34", "RANI3"):
        assert looks_like_ticker(tk), tk
    for bad in ("PETR", "IBOV", "", "PETR4!", "1234", "P#TR4"):
        assert not looks_like_ticker(bad), bad


def test_cotahist_symbol_re_accepts_b3sa3():
    """The quote universe (market_snapshot / quotes_for / 52w) keeps
    B3SA3 — the IBOV Top-10 price/% fix — while option series stay out
    (a 3+ digit run is an option strike: PETRF274)."""
    from data_sources.b3.cotahist.query_engine import _symbol_ok
    for tk in ("B3SA3", "A1MD34", "PETR4", "BOVA11", "KLBN11", "AAPL34"):
        assert _symbol_ok(tk), tk
    assert not _symbol_ok("PETRF274")   # option series stay out
    assert not _symbol_ok("VALEF102")
    assert not _symbol_ok("") and not _symbol_ok("IBOV")


def test_br_validator_accepts_b3sa3():
    """Valuation's validate_ticker — the 'Invalid ticker format: B3SA3'
    fix; a strict superset (everything accepted before still is)."""
    from core.br_validator import validate_ticker
    assert validate_ticker("B3SA3") == "B3SA3"
    assert validate_ticker("b3sa3") == "B3SA3"
    assert validate_ticker("A1MD34") == "A1MD34"
    for ok in ("PETR4", "VALE3", "KLBN11", "IBOV", "WINZ25", "DOLM25"):
        assert validate_ticker(ok) == ok
    for bad in ("", "P3TR4!", "P#TR4"):
        with pytest.raises(ValueError):
            validate_ticker(bad)


def test_webui_validator_pattern_superset():
    """The route-boundary pattern (v1.22) — still the same shape the
    data-layer copies now mirror (a strict superset: option symbols
    pass the shape too, the documented v1.22 trade-off)."""
    from webui.validators import TICKER_RE
    assert TICKER_RE.match("B3SA3") and TICKER_RE.match("A1MD34")
    assert TICKER_RE.match("PETR4")
    assert not TICKER_RE.match("P#TR4") and not TICKER_RE.match("")


def test_bridge_fca_fast_path_ensures_dividends(tmp_path, monkeypatch):
    """[v1.28.6] A ticker resolved via FCA (local, no network) used to
    return BEFORE the dividends step — its cash_dividends rows never
    landed (Proventos: 'Nenhum provento encontrado' for B3SA3). The
    fast-path now calls _ensure_dividends (idempotent via sync_state)."""
    import data_sources.cvm.bridge.sync_engine as se

    bdb = tmp_path / "bridge.db"
    bdb.write_bytes(b"")  # fresh file

    def fake_connect(read_only=False):
        conn = sqlite3.connect(str(bdb))
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(se, "connect", fake_connect)
    monkeypatch.setattr(
        se, "_try_fca_resolution",
        lambda ticker: {"cnpj": "09346601000125", "cd_cvm": "22686",
                        "nome_empresarial": "B3 S.A. — BRASIL, BOLSA DE VALORES"})
    monkeypatch.setattr(se, "_cad_lookup_by_cnpj", lambda cnpj: None)

    calls: list[tuple] = []

    def fake_ensure(ticker, force, trace_id):
        calls.append((ticker, force, trace_id))
        return "22686", "B3", "ok", ""

    monkeypatch.setattr(se, "_ensure_dividends", fake_ensure)

    res = se._sync_one("B3SA3", force=True, trace_id="t1")
    assert res["status"] == "ok"
    assert res["source"] == "fca"
    assert calls == [("B3SA3", True, "t1")]   # dividends ensured on the FCA path

    # and the mapping actually landed in bridge.db
    conn = sqlite3.connect(str(bdb))
    row = conn.execute("SELECT ticker, cnpj, cd_cvm FROM ticker_map "
                       "WHERE ticker='B3SA3'").fetchone()
    conn.close()
    assert row and row[1] == "09346601000125" and row[2] == "22686"


# ── 5. Sync honesty — verbose CVM engines, partial → FALHOU, no brapi ────────

def test_sync_registry_verbose_for_cvm_engines():
    """dfp/itr/fre/ipe/cad syncs pass verbose=True — the [itr]/[dfp] …
    lines reach the terminal + the 📜 drawer (was: zero engine logs)."""
    import skills._base.sync_guard as sg
    for src in ("dfp", "itr", "fre", "ipe", "cad"):
        _, _, kwargs_fn = sg._SYNC_REGISTRY[src]
        kwargs = kwargs_fn(2026, 2025, None, "")
        assert kwargs.get("verbose") is True, src


def test_sync_partial_wrapped_as_failure(monkeypatch, capsys):
    """A 'partial' engine result (year downloads failed) surfaces as a
    FAILED job — was wrapped 'ok' → 'concluída' over an empty DB."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")

    def fake_sync(**kwargs):
        return {"status": "partial", "errors": [
            {"year": 2026, "error": "403 Forbidden"},
            {"year": 2025, "error": "timeout"}], "total_rows": 0}

    fake.sync = fake_sync
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    out = sg._trigger_sync("itr")
    assert out["status"] == "error"
    assert "403 Forbidden" in out["error"] and "timeout" in out["error"]
    assert "PARTIAL" in capsys.readouterr().out


def test_sync_ok_still_ok(monkeypatch):
    """An honestly-ok engine result still reports ok (no over-flagging)."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")
    fake.sync = lambda **kw: {"status": "ok", "total_rows": 100}
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    assert sg._trigger_sync("itr")["status"] == "ok"


def test_beta_engine_has_no_brapi():
    """The 401-noise ^BVSP call is gone: no brapi import in the beta
    engine, the local COTAHIST proxy is THE source, and the package
    + docs are deleted."""
    src = (REPO / "skills" / "cvm" / "calculations" / "engines" / "beta.py").read_text(encoding="utf-8")
    assert "from data_sources.b3.brapi" not in src
    assert "_IBOV_BRAPI_FAILED" not in src
    assert "_fetch_ibov_proxy_from_cotahist" in src
    # the package, its tests and its docs are gone
    assert not (REPO / "data_sources" / "b3" / "brapi").exists()
    assert not (REPO / "tests" / "data_sources" / "b3" / "brapi").exists()
    assert not (REPO / "docs" / "data_sources" / "b3" / "brapi").exists()


def test_no_brapi_left_in_live_code():
    """No live Python file imports the brapi data source anymore (the
    historical 'REMOVED' comments in changelogs/docstrings are fine —
    only import statements would break)."""
    for py in REPO.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"^\s*(from|import)\s+.*brapi", text, re.M):
            # allow the removal notes inside strings/comments only if the
            # line is a pure comment
            line = m.group(0)
            assert line.lstrip().startswith("#"), f"{py}: {line.strip()}"


# ════════════════════════════════════════════════════════════════════════════
# 6. [v1.28.6 fix 1] The second feedback round: the ISIN/ticker vocabulary
#    expansion (the user's example list), the proventos/eventos/DPA color
#    registries, the 6-decimal rule, the accent-tolerant engine fallbacks
#    (THE B3SA3 financial-filer fix), the payload-cache generation stamp,
#    the startup auto-sync default and the proventos self-heal.
# ════════════════════════════════════════════════════════════════════════════

def test_fix1_bdr_ending_range_31_39():
    """XPBR31 opened the BDR range: every 31-39 ending is a BDR (orange),
    on BOTH sides (the Python registry and the app.js mirror)."""
    from skills._colors.vocab import ticker_suffix, ticker_suffix_color
    assert ticker_suffix("XPBR31") == "BDR"
    assert ticker_suffix_color("XPBR31") == "#ea580c"
    assert ticker_suffix_color("A1MD34") == "#ea580c"
    assert ticker_suffix_color("ROXO34") == "#ea580c"
    js = APP_JS.read_text(encoding="utf-8")
    assert "n >= 31 && n <= 39" in js


def test_fix1_isin_vocabulary_expansion():
    """The user's example list, verbatim: BDR / CTF (ETF) / UNT (unit) by
    contains + the new-format PA class marker at the tail."""
    from skills._colors.vocab import isin_type, isin_type_color
    # BDRs — the ISIN carries BDR
    assert isin_type("BRA1MDBDR002") == "BDR"
    assert isin_type("BRXPBRBDR001") == "BDR"
    assert isin_type("BRROXOBDR007") == "BDR"
    assert isin_type_color("BRA1MDBDR002") == "#ea580c"   # orange
    # ETFs — the ISIN carries CTF
    for etf in ("BRBOVACTF003", "BRSMALCTF002", "BRIVVBCTF001", "BRGOLDCTF015"):
        assert isin_type(etf) == "CTF", etf
    assert isin_type_color("BRBOVACTF003") == "#0d9488"   # teal
    # Units — UNT (new form) and CDAM (classic)
    assert isin_type("BRBPACUNT006") == "UNT"
    assert isin_type("BRKLBNCDAM18") == "CDAM"
    assert isin_type_color("BRBPACUNT006") == "#0369a1"   # sky
    assert isin_type_color("BRKLBNCDAM18") == "#0369a1"
    # The different case — RAIZ55's new-format ISIN ends PA+digit
    assert isin_type("BRRAIZA01PA3") == "PA"
    assert isin_type_color("BRRAIZA01PA3") == "#7c3aed"   # PNA violet
    # Share-class codes still WIN over form codes
    assert isin_type("BRPETRACNPR4") == "ACNPR"
    assert isin_type("BRPETRACNOR3") == "ACNOR"


def test_fix1_proventos_registry():
    """The user's proventos.png pastels — SOLID backgrounds, one per type
    (Dividendo peach · JCP pink · Rendimento mauve · Atualização
    Monetária lavender · Restituição gold), neutral fallback."""
    from skills._colors.proventos import (
        provento_colors, provento_color, provento_color_inline,
    )
    pal = provento_colors()
    assert pal["div"] == {"bg": "#FCE5CD", "color": "#5f3a13"}
    assert pal["jcp"] == {"bg": "#F4CCCC", "color": "#7c2d2d"}
    assert pal["rend"] == {"bg": "#EAD1DC", "color": "#6b3a6b"}
    assert pal["at_monetaria"] == {"bg": "#D9D2E9", "color": "#44357a"}
    assert pal["rest"] == {"bg": "#FFF2CC", "color": "#7a5d00"}
    # fallback + inline form
    assert provento_color("nope")["bg"] == "#E9EDF2"
    assert provento_color_inline("jcp").startswith("background:#F4CCCC")


def test_fix1_eventos_registry():
    """The user's eventos_proventos.png set — dark solids + white text
    (Desdobramento green, Bonificação blue, Grupamento red, CIS magenta,
    Incorporação goldenrod, Restituição em ações indigo, Resgate teal)."""
    from skills._colors.eventos import evento_color
    assert evento_color("DESDOBRAMENTO") == {"bg": "#38761D", "color": "#ffffff"}
    assert evento_color("BONIFICACAO") == {"bg": "#1F6FE0", "color": "#ffffff"}
    assert evento_color("GRUPAMENTO") == {"bg": "#990000", "color": "#ffffff"}
    assert evento_color("CIS RED CAP") == {"bg": "#8E2060", "color": "#ffffff"}
    assert evento_color("INCORPORACAO") == {"bg": "#BF9000", "color": "#ffffff"}
    assert evento_color("REST CAP ACOES") == {"bg": "#3F3291", "color": "#ffffff"}
    assert evento_color("RESG TOTAL RV") == {"bg": "#0F608C", "color": "#ffffff"}
    # accent/case-insensitive variants + fallback
    assert evento_color("Bonificação")["bg"] == "#1F6FE0"
    assert evento_color("Redução de Capital")["bg"] == "#8E2060"
    assert evento_color("Evento Desconhecido")["bg"] == "#475569"


def test_fix1_dpa_palette_user_hexes():
    """The user's DPA.png exact hexes — salmon ≤0, cream, sage, then the
    blues darkening to vivid; white text from the 4-5 band up."""
    from skills._colors.dpa import dpa_range_color
    assert dpa_range_color(0.0)["bg"] == "#E19696"
    assert dpa_range_color(0.10)["bg"] == "#FCEFC7"
    assert dpa_range_color(0.20)["bg"] == "#CDE3CC"
    assert dpa_range_color(0.50)["bg"] == "#C8D6F5"
    assert dpa_range_color(1.50)["bg"] == "#93B1E8"
    assert dpa_range_color(2.50)["bg"] == "#4E86D8"
    assert dpa_range_color(3.50)["bg"] == "#3A7DD8"
    assert dpa_range_color(4.50)["bg"] == "#3172D9"
    assert dpa_range_color(4.50)["color"] == "#fff"
    assert dpa_range_color(5.50)["bg"] == "#1747C4"
    assert dpa_range_color(8.00)["bg"] == "#0A1EE8"
    assert dpa_range_color(None)["bg"] == ""


def test_fix1_desc_match_accent_variants():
    """THE ACCENT BUG: the old unaccented stems ('Lucro Liquido') never
    matched the accented CVM descriptions ('Lucro Líquido do Período')
    — SQLite LIKE is accent-sensitive. desc_like_clause() now emits
    BOTH forms, parameterized."""
    from skills.cvm.calculations.engines._desc_match import (
        strip_accents, stem_variants, desc_like_clause,
    )
    assert strip_accents("Lucro Líquido") == "Lucro Liquido"
    assert stem_variants("Lucro Líquido") == ("Lucro Líquido", "Lucro Liquido")
    clause, params = desc_like_clause(("Lucro Líquido",))
    assert clause == "(c.descricao LIKE ? OR c.descricao LIKE ?)"
    assert "%Lucro Líquido%" in params and "%Lucro Liquido%" in params
    # AND the real proof: SQLite matches the accented CVM row
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE t (descricao TEXT)")
    con.execute("INSERT INTO t VALUES ('Lucro Líquido do Período')")
    row = con.execute(f"SELECT COUNT(*) FROM t AS c WHERE {clause}", params).fetchone()
    assert row[0] == 1, "the accent fix must match the accented description"


def test_fix1_financial_filer_engine_fallback(tmp_path, monkeypatch):
    """A financial-template filer (accented descriptions, NO standard
    codes — the B3SA3 shape) resolves through EVERY engine's desc
    fallback: DRE (earnings/revenue/ebit), BPP (pl/debt), BPA
    (cash/total_assets) and DFC (fco/fci)."""
    root = tmp_path / "cvm"
    root.mkdir()
    con = sqlite3.connect(str(root / "dfp.db"))
    con.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    con.execute("INSERT INTO empresas (cnpj, nome, ano, cd_cvm) VALUES (?, ?, 2024, '1621')",
                (TEST, "B3 S.A. - BRASIL, BOLSA, BALCAO"))
    fin_rows = [
        ("1.1.9", "Ativo Total", 48901200000.0),
        ("1.1.1.1", "Caixa e Equivalentes de Caixa", 10872000000.0),
        ("2.9.9", "Patrimônio Líquido", 20471000000.0),
        ("2.5.1", "Empréstimos e Financiamentos", 7479000000.0),
        ("3.99.01", "Receitas de Intermediação Financeira", 12468000000.0),
        ("3.99.04", "Resultado Antes do Resultado Financeiro e dos Tributos", 5746000000.0),
        ("3.99.07", "Resultado Líquido Consolidado", 5426000000.0),
        ("6.99.01", "Caixa Líquido Atividades Operacionais", 10012000000.0),
        ("6.99.02", "Caixa Líquido Atividades de Investimento", -5248000000.0),
    ]
    for cod, desc, val in fin_rows:
        con.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, consolidado, "
            "data_ini_exerc, data_fim_exerc, meses, ordem_exerc, versao, st_conta_fixa, valor) "
            "VALUES (1, ?, ?, 'X', 1, '2024-01-01', '2024-12-31', 12, 'ÚLTIMO', '1', 1, ?)",
            (cod, desc, val))
    con.commit()
    con.close()
    # An empty ITR db (schema only) — the engines' ITR pass finds nothing
    # and falls back to the DFP annual values (the production shape when
    # the quarterly source is missing).
    itr = sqlite3.connect(str(root / "itr.db"))
    itr.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    itr.commit()
    itr.close()
    # Point the whole CVM layer at tmp_path (cfg.memory_root — the same
    # strategy as the vlmo fixture): dfp.db = tmp/cvm/dfp.db and the
    # bridge = tmp/cvm/bridge.db.
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import data_sources.cvm._db as cvmdb
    monkeypatch.setattr(cvmdb, "cvm_db_path", lambda: root, raising=False)
    import data_sources.cvm._bridge as cvmbr
    monkeypatch.setattr(cvmbr, "bridge_db_path", lambda: root / "bridge.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "dfp_db_path", lambda: root / "dfp.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "itr_db_path", lambda: root / "itr.db",
                        raising=False)
    _bridge(tmp_path, [("B3SA3", TEST)])

    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    from skills.cvm.calculations.engines.dre.earnings import ttm_earnings_at
    from skills.cvm.calculations.engines.dre.revenue import revenue_at
    from skills.cvm.calculations.engines.dre.ebit import ebit_at
    from skills.cvm.calculations.engines.bpp.pl import pl_at
    from skills.cvm.calculations.engines.bpp.debt import debt_at
    from skills.cvm.calculations.engines.bpa.cash import cash_at
    from skills.cvm.calculations.engines.bpa.total_assets import total_assets_at
    from skills.cvm.calculations.engines.dfc.operating_cf import operating_cf_at
    from skills.cvm.calculations.engines.dfc.investing_cf import investing_cf_at

    assert ttm_earnings_at("B3SA3", today) == pytest.approx(5426000000.0)
    assert revenue_at("B3SA3", today) == pytest.approx(12468000000.0)
    assert ebit_at("B3SA3", today) == pytest.approx(5746000000.0)
    assert pl_at("B3SA3", today) == pytest.approx(20471000000.0)
    assert debt_at("B3SA3", today) == pytest.approx(7479000000.0)
    assert cash_at("B3SA3", today) == pytest.approx(10872000000.0)
    assert total_assets_at("B3SA3", today) == pytest.approx(48901200000.0)
    assert operating_cf_at("B3SA3", today) == pytest.approx(10012000000.0)
    assert investing_cf_at("B3SA3", today) == pytest.approx(-5248000000.0)


def test_fix1_payload_cache_generation_stamp():
    """The webui fingerprint now embeds a CODE GENERATION tag — an old
    cached payload (pre-fix, fingerprint without the tag) can never
    match the new one, so every overview rebuilds once after the
    upgrade (the stale all-'—' Visão Geral fix)."""
    from data_sources import _cache as dc
    assert dc._PAYLOAD_GEN == "gen2"
    assert dc.webui_fingerprint.__doc__ is not None
    assert "GENERATION" in dc.webui_fingerprint.__doc__


def test_fix1_startup_sync_default_on():
    """sync.auto_on_startup now ships ON — ITR/DFP/FRE/IPE stay fresh
    without touching the button (the user's 'ITR não sincroniza ao
    iniciar' round)."""
    from webui.services.settings import SCHEMA
    entry = next(s for s in SCHEMA if s["key"] == "sync.auto_on_startup")
    assert entry["default"] is True


def test_fix1_proventos_six_decimals():
    """The user's comparability ask: per-share proventos values use ONE
    fixed 6-decimal form (R$ 1,130000 · R$ 0,994671) — service format,
    DDM helper format AND the client formatter."""
    from webui.services.proventos import _fmt_rate
    from skills.ddm.dividends.helpers import format_brl
    assert _fmt_rate(1.13) == "R$ 1,130000"
    assert _fmt_rate(0.994671) == "R$ 0,994671"
    assert format_brl(1.13) == "R$ 1,130000"
    assert format_brl(0.994671) == "R$ 0,994671"
    js = APP_JS.read_text(encoding="utf-8")
    assert "minimumFractionDigits: 6, maximumFractionDigits: 6" in js


def test_fix1_proventos_payload_carries_colors():
    """The proventos payloads ride the palettes: every event gains
    rate_color (the DPA chip), the histórico ships type_colors (the
    badge set), corporate actions gain label_color (the eventos set)
    and the anual table cells carry {text, dpa}."""
    from webui.services import proventos as ps

    svc = ps.ProventosService.__new__(ps.ProventosService)
    events = [
        {"type": "Dividendo", "type_key": "div", "rate": 1.13},
    ]
    out = ps._dpa_color(1.13)
    assert out["bg"] == "#93B1E8" and out["range"] == "1.0 < X ≤ 2.0"
    pal = ps._prov_palette()
    assert pal["div"]["bg"] == "#FCE5CD"
    assert ps._evento_color("DESDOBRAMENTO")["bg"] == "#38761D"
    # the type vocabulary grew (AT MONETARIA + REST CAP DIN + JRS alias)
    assert ps._TYPES["AT MONETARIA"] == ("Atualização Monetária", "at_monetaria")
    assert ps._TYPES["REST CAP DIN"][1] == "rest"
    assert ps._TYPES["JRS"][1] == "jcp"
    # the client renders the payload-driven shapes
    js = APP_JS.read_text(encoding="utf-8")
    assert "cell.dpa" in js and "cell.prov" in js
    assert "provRateCell" in js and "ev-badge" in js
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".dpa-chip" in css and ".ev-badge" in css
    assert ".prov-badge-atm" in css
    assert "#FCE5CD" in css  # the solid pastel set


def test_fix1_dividendos_tables_use_the_schemes():
    """Mercado → Proventos: the agenda/empresas/calendário tables ride
    the ticker pill, the proventos badge and the DPA chip contracts."""
    src = (REPO / "webui" / "services" / "dividendos.py").read_text(encoding="utf-8")
    assert "ticker_suffix_color" in src
    assert "provento_color" in src
    assert "dpa_range_color" in src
    assert '"pill": ticker_suffix_color' in src
    assert '"prov": c' in src
    assert '"dpa": c' in src or '"dpa": dpa_range_color' in src


def test_fix1_proventos_selfheal_once():
    """'Nenhum provento encontrado' self-heals: an empty ticker fires ONE
    b3-dividends sync attempt per process, then retries the read; a
    second visit never re-fires (the flag short-circuits)."""
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    calls = []

    def _fake_fetch(tk):
        calls.append(("fetch", tk))
        # first read empty; after the sync the data "arrives"
        if any(c[0] == "sync" for c in calls):
            return [{"type": "Dividendo", "type_key": "div", "rate": 1.0,
                     "event_date": "2026-01-01", "ex_date": "2026-01-01",
                     "pay_date": "2026-01-10", "approved_on": "",
                     "year": 2026, "yield_ex": None, "related_to": "",
                     "remarks": "", "classes": 1, "future": False,
                     "source": "b3", "rate_color": None}]
        return []

    import data_sources.b3.dividends.sync_engine as bse
    orig_sync = bse.sync
    bse.sync = lambda ticker="", force=False, trace_id="": (
        calls.append(("sync", ticker)) or {"status": "ok", "cash_count": 1})
    # The self-heal is suppressed under pytest (PYTEST_CURRENT_TEST) and
    # under CVM_SKIP_SYNC (skills conftests set it globally at collection
    # time) — this test exercises the heal, so lift BOTH guards for its
    # scope.
    orig_flag = os.environ.pop("PYTEST_CURRENT_TEST", None)
    orig_skip = os.environ.pop("CVM_SKIP_SYNC", None)
    try:
        # instance attribute → plain function (no self binding)
        svc._fetch_events = _fake_fetch
        first = svc._events("ZZZZ4")
        assert first, "the self-heal refilled the events"
        n_syncs = sum(1 for c in calls if c[0] == "sync")
        assert n_syncs == 1, "exactly ONE sync attempt"
        svc._events_cache.clear()
        second = svc._events("ZZZZ4")
        n_syncs = sum(1 for c in calls if c[0] == "sync")
        assert n_syncs == 1, "a second visit never re-fires the sync"
        assert second
    finally:
        bse.sync = orig_sync
        if orig_flag is not None:
            os.environ["PYTEST_CURRENT_TEST"] = orig_flag
        if orig_skip is not None:
            os.environ["CVM_SKIP_SYNC"] = orig_skip


def test_fix1_ratios_diagnosis_note():
    """When every engine misses, ratios() says WHY — the DFP probe
    separates 'companhia não encontrada' from 'resolvida sem contas'."""
    src = (REPO / "skills" / "cvm" / "valuation" / "modes" / "ratios.py").read_text(encoding="utf-8")
    assert "companhia não encontrada no DFP" in src
    assert "resolvida no DFP" in src
