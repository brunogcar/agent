"""tests/webui/test_comparison.py — the Comparação tool area (the
Ferramentas page's first family).

The v1.27 tool + its v1.28.1/v1.28.4 follow-ups, one section per
surface (hand-computed fixtures mirroring the REAL data shapes):

  1. validate() — the 2-4 bound, order-preserving dedupe, the B3 shape,
     the string parsing (comma / space / dot separated).
  2. _best_indices — the ranking heart: min/max directions, the
     positive-only eligibility (a negative P/L is a loss, not a
     bargain), ties (both win), < 2 eligible values → no highlight.
  3. _build_groups — rows assembled from fake per-ticker entries: raw +
     apply_fmt-formatted values, all-None rows dropped, best wired.
  4. Demonstrativos ranking — the annual-statement rows rank MAX like
     every other row (the user's ask; the Mercado/Dividendos size pins
     live in the v1.28.1 section below).
  5. _normalize_pct — the radar 0-100 normalization (max → 100,
     negatives clamp to 0, all-non-positive axis → dropped).
  6. _build_price_hist — the two-resolution series (month-ends over
     the whole history + the last ~13 months of dailies).
  7. _build_charts — the multiples chart skips non-positive values; the
     margin bars scale fractions ×100.
  8. compare() — the payload-cache roundtrip (build once → ⚡ note on
     the hit, fingerprint change → rebuild, ANY unknown ticker → cache
     skipped entirely); the graceful degradation paths (validation
     error, no data at all → the PT-BR "sincronize" error, partial data
     → "dados parciais" with the English internals logged, not leaked).
  9. EVERY ROW RANKS ([v1.28.1]) — _ROWS carries best on 100% of the
     specs (Mercado size max, every dividend row max), the namespace
     moved to v3 (old cached payloads carried the half-ranked grid).
  10. MEDIANA DO SETOR ([v1.28.4]) — the Comparação's new column: its
     own payload (ONE median per comparison _ROWS metric, positive-only
     rows positive-only, unavailable metrics skipped), its API route,
     and the dividends bucket joining the fetch (the grid's Dividendos
     rows need it).
  11. HTTP surface — /api/webui/tools/comparison validates,
     /api/webui/tools/comparison/search hits the bridge DB (the page
     contract itself — the three family pills — lives in
     test_home.py's consolidated tools test).

Run:  python -m pytest tests/webui/test_comparison.py -v
"""
from __future__ import annotations

import sqlite3

import pytest

from tests.webui.conftest import (  # noqa: F401
    PETR, SECTOR, TEST, _entry,
    PETR_ENTRY, SECTOR_ENTRIES, VALE_ENTRY,
)


# ── shared fixtures ──────────────────────────────────────────────────────────
# The comparison pair's OWN root — PETR4 + TEST4 only, NOT conftest's
# sector trio: the search test pins results[0] == PETR4, and a PETR3
# row would sort ahead of it (the local fixture shadows conftest's
# bare memory_root on purpose).

@pytest.fixture()
def memory_root(tmp_path, monkeypatch):
    """Isolated memory_root with a bridge.db (ticker_map) — never touches
    the real memory_db. The comparison service's other sources all
    degrade to empty against an empty root (the no-data paths)."""
    from core.config import cfg
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True)
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b = sqlite3.connect(str(cvm / "bridge.db"))
    b.execute("""CREATE TABLE IF NOT EXISTS ticker_map (
        ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT, trading_name TEXT,
        cnpj TEXT, denom_social TEXT, denom_comerc TEXT, sit TEXT,
        setor_ativ TEXT, tp_merc TEXT, synced_at TEXT)""")
    b.execute("INSERT INTO ticker_map (ticker, trading_name, cnpj) VALUES ('PETR4', 'PETROBRAS', ?)", (PETR,))
    b.execute("INSERT INTO ticker_map (ticker, trading_name, cnpj) VALUES ('TEST4', 'TEST COMPANY', ?)", (TEST,))
    b.commit()
    b.close()
    return tmp_path


# ── 1. validate ──────────────────────────────────────────────────────────────

def test_validate_bounds_and_dedupe():
    from webui.services.comparison import ComparisonService
    cs = ComparisonService()
    # dedupe keeps FIRST occurrence, uppercases
    assert cs.validate(["petr4", "VALE3", "PETR4"]) == (["PETR4", "VALE3"], "")
    assert cs.validate(["PETR4"])[1].startswith("escolha ao menos 2")
    assert cs.validate(["A", "B", "C", "D", "E"])[1].startswith("máximo de 4")
    assert "ticker inválido" in cs.validate(["PETR4", "XX"])[1]
    # B3SA3 (digit in the stem) and BOVA11 are legal
    assert cs.validate(["B3SA3", "BOVA11"]) == (["B3SA3", "BOVA11"], "")


def test_validate_string_parsing():
    from webui.services.comparison import ComparisonService
    cs = ComparisonService()
    # comma, whitespace and dot all separate (the URL param uses dots)
    assert cs.validate("PETR4,VALE3 ITUB4")[0] == ["PETR4", "VALE3", "ITUB4"]
    assert cs.validate("PETR4.VALE3")[0] == ["PETR4", "VALE3"]
    assert cs.validate("")[1]  # empty → PT-BR error, never a crash


# ── 2. the ranking heart ─────────────────────────────────────────────────────

def test_best_indices_directions_ties_and_eligibility():
    from webui.services.comparison import _best_indices
    # min among positives
    assert _best_indices([2.6, 77.17, None], "min", True) == [0]
    # negative P/L is a LOSS, not a bargain → skipped; 2 positives still rank
    assert _best_indices([-5.0, 2.6, 77.17], "min", True) == [1]
    # only ONE positive → nothing to rank
    assert _best_indices([-5.0, 2.6, None], "min", True) == []
    # max direction, pct rows allow negatives to compete
    assert _best_indices([0.0042, -0.0006], "max", False) == [0]
    assert _best_indices([-0.05, -0.02, None], "max", False) == [1]
    # tie → both highlighted
    assert _best_indices([2.6, 2.6, 3.0], "min", True) == [0, 1]
    # no direction → never highlights
    assert _best_indices([1.0, 2.0], None, False) == []
    # all None → nothing
    assert _best_indices([None, None], "max", False) == []


# ── 3. the grid rows ─────────────────────────────────────────────────────────

def test_build_groups_formats_and_ranks():
    from webui.services.comparison import _build_groups
    groups = _build_groups([PETR_ENTRY, VALE_ENTRY])
    by_key = {g["key"]: g for g in groups}
    assert list(by_key) == ["mercado", "valuation", "rentabilidade",
                            "crescimento", "dividendos", "endividamento",
                            "demonstrativos"]

    pl = next(r for r in by_key["valuation"]["rows"] if r["label"] == "P/L")
    assert pl["raw"] == [2.60, 77.17]
    assert pl["values"] == ["2,60", "77,17"]       # apply_fmt PT-BR
    assert pl["best"] == [0]                        # cheaper wins

    roe = next(r for r in by_key["rentabilidade"]["rows"] if r["label"] == "ROE")
    assert roe["values"] == ["31,19%", "2,21%"]     # fractions ×100
    assert roe["best"] == [0]

    var_day = next(r for r in by_key["mercado"]["rows"] if r["label"] == "Var. Dia")
    assert var_day["best"] == [0]                   # +1,2% beats −0,8%
    # [v1.28.1] size ranks max now too — "not highlighting the best
    # option for all the items" (the Demonstrativos precedent)
    mcap = next(r for r in by_key["mercado"]["rows"] if r["label"] == "Market Cap")
    assert mcap["best"] == [0]                       # 338 bi > 82 bi
    assert mcap["values"][0].startswith("R$ 338,")  # compact bi


def test_build_groups_drops_inapplicable_rows():
    from webui.services.comparison import _build_groups
    # rows NOBODY has are dropped: entries carrying only p_l → exactly one
    # row survives (the all-None majority never reaches the payload)
    a = _entry("AAAA3", val={"p_l": 5.0})
    b = _entry("BBBB3", val={"p_l": 7.0})
    groups = _build_groups([a, b])
    labels = [r["label"] for g in groups for r in g["rows"]]
    assert labels == ["P/L"]
    # one-sided rows survive with a single value — but no ranking
    groups = _build_groups([PETR_ENTRY, _entry("XXXX3")])
    pl = next(r for g in groups for r in g["rows"] if r["label"] == "P/L")
    assert pl["values"] == ["2,60", "—"]
    assert pl["best"] == []                          # 1 value can't win


# ── 4. Demonstrativos ranking (the annual-statement rows rank MAX) ─────────

def test_demonstrativos_rank_like_every_other_row():
    from webui.services.comparison import _build_groups
    groups = _build_groups([PETR_ENTRY, VALE_ENTRY])
    by_key = {g["key"]: g for g in groups}
    # the annual-statement rows carry the ✓ the others do — biggest wins
    demo = by_key["demonstrativos"]["rows"]
    lucro = next(r for r in demo if r["label"] == "Lucro Líquido")
    assert lucro["best"] == [0]           # 110,61 bi > 11,81 bi
    receita = next(r for r in demo if r["label"] == "Receita Líquida")
    assert receita["best"] == [0]         # 497,55 bi > 213,59 bi
    # a one-sided Demonstrativos row keeps its column but can't rank
    groups = _build_groups([PETR_ENTRY, _entry("XXXX3")])
    demo = next(g for g in groups if g["key"] == "demonstrativos")["rows"]
    lucro = next(r for r in demo if r["label"] == "Lucro Líquido")
    assert lucro["values"][1] == "—" and lucro["best"] == []


# ── 5. radar normalization ───────────────────────────────────────────────────

def test_normalize_pct():
    from webui.services.comparison import _normalize_pct
    assert _normalize_pct([0.3119, 0.0221]) == [100.0, 7.1]  # 0.0221/0.3119
    assert _normalize_pct([-0.05, 0.10]) == [0.0, 100.0]     # negative clamps
    assert _normalize_pct([None, 0.10]) == [None, 100.0]
    assert _normalize_pct([-0.1, -0.2]) == [None, None]      # no positive max
    assert _normalize_pct([None, None]) == [None, None]


# ── 6. price history (two resolutions) ───────────────────────────────────────

def test_build_price_hist_two_resolutions():
    from webui.services.comparison import _build_price_hist
    ph = _build_price_hist([PETR_ENTRY, VALE_ENTRY])
    # monthly: month-end closes over the whole history (the long pills)
    assert ph["monthly"]["PETR4"] == [
        {"date": "2026-10", "close": 38.0},
        {"date": "2026-11", "close": 40.87}]
    assert ph["monthly"]["VALE3"] == [{"date": "2026-11", "close": 75.68}]
    # daily: the recent dailies (the 1A/6M/3M/1M pills)
    assert ph["daily"]["VALE3"] == [{"date": "2026-11-28", "close": 75.68}]
    # an entry without cotações degrades to empty series, never a crash
    empty = _build_price_hist([_entry("XXXX3")])
    assert empty["monthly"]["XXXX3"] == [] and empty["daily"]["XXXX3"] == []


# ── 7. charts ────────────────────────────────────────────────────────────────

def test_build_charts_shapes_and_scales():
    from webui.services.comparison import _build_charts
    charts = {c["id"]: c for c in _build_charts([PETR_ENTRY, VALE_ENTRY],
                                                ["PETR4", "VALE3"])}
    # radar: normalized axes, one dataset per company
    radar = charts["radar"]["cd"]
    assert radar["type"] == "radar"
    assert len(radar["data"]["datasets"]) == 2
    roe_axis = radar["data"]["labels"].index("ROE")
    assert radar["data"]["datasets"][0]["data"][roe_axis] == 100.0
    assert radar["data"]["datasets"][1]["data"][roe_axis] == 7.1

    # multiples: ×1 scale, non-positives dropped
    mult = charts["multiplos"]["cd"]
    pl_idx = mult["data"]["labels"].index("P/L")
    assert mult["data"]["datasets"][0]["data"][pl_idx] == 2.6
    neg = _entry("NEG3", val={"p_l": -3.0, "p_vpa": 1.0})
    neg_charts = {c["id"]: c for c in _build_charts(
        [PETR_ENTRY, neg], ["PETR4", "NEG3"])}
    neg_mult = neg_charts["multiplos"]["cd"]
    assert neg_mult["data"]["datasets"][1]["data"][pl_idx] is None

    # margins: fractions ×100 into percent units
    marg = charts["margens"]["cd"]
    bruta_idx = marg["data"]["labels"].index("Marg. Bruta")
    assert marg["data"]["datasets"][0]["data"][bruta_idx] == 47.63

    # a company with no chart data at all contributes no dataset
    lone = _build_charts([PETR_ENTRY, _entry("XXXX3")], ["PETR4", "XXXX3"])
    for ch in lone:
        assert len(ch["cd"]["data"]["datasets"]) == 1


# ── 8. compare() — cache + degradation ───────────────────────────────────────

def test_compare_payload_cache_roundtrip(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.comparison import ComparisonService

    calls = {"n": 0}

    def fake_fetch_all(self, tks):
        calls["n"] += 1
        return [PETR_ENTRY, VALE_ENTRY]

    monkeypatch.setattr(ComparisonService, "_fetch_all", fake_fetch_all)
    monkeypatch.setattr(ComparisonService, "_fingerprint",
                        lambda self, tks: "fp-A")

    svc = ComparisonService()
    r1 = svc.compare(["PETR4", "VALE3"])
    assert calls["n"] == 1 and r1["status"] == "ok"
    assert "cache_note" not in r1
    assert "kpis" not in r1                       # the leader cards are gone
    assert r1["price_hist"]["monthly"]["PETR4"][0] == {
        "date": "2026-10", "close": 38.0}

    r2 = svc.compare(["PETR4", "VALE3"])
    assert calls["n"] == 1                       # HIT — no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["tickers"] == ["PETR4", "VALE3"]   # payload intact

    monkeypatch.setattr(ComparisonService, "_fingerprint",
                        lambda self, tks: "fp-B")   # any ticker's data moved
    r3 = svc.compare(["PETR4", "VALE3"])
    assert calls["n"] == 2 and "cache_note" not in r3

    # a different ORDER is a different comparison (cache key = join order)
    monkeypatch.setattr(ComparisonService, "_fingerprint",
                        lambda self, tks: "fp-A")
    svc.compare(["VALE3", "PETR4"])
    assert calls["n"] == 3


def test_compare_no_fingerprint_skips_cache(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.comparison import ComparisonService

    calls = {"n": 0}

    def fake_fetch_all(self, tks):
        calls["n"] += 1
        return [PETR_ENTRY, VALE_ENTRY]

    monkeypatch.setattr(ComparisonService, "_fetch_all", fake_fetch_all)
    monkeypatch.setattr(ComparisonService, "_fingerprint",
                        lambda self, tks: None)   # ANY unknown ticker
    svc = ComparisonService()
    svc.compare(["PETR4", "VALE3"])
    svc.compare(["PETR4", "VALE3"])
    assert calls["n"] == 2                        # never cached


def test_compare_validation_and_no_data(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.comparison import ComparisonService
    svc = ComparisonService()

    # < 2 tickers → PT-BR error, nothing fetched
    r = svc.compare(["PETR4"])
    assert r["status"] == "error" and "ao menos 2" in r["error"]

    # no data at all → the sync hint names the sources
    monkeypatch.setattr(ComparisonService, "_fetch_all",
                        lambda self, tks: [_entry("PETR4"), _entry("VALE3")])
    r = svc.compare(["PETR4", "VALE3"])
    assert r["status"] == "error" and "sincronize" in r["error"].lower()


def test_compare_partial_data_is_ptbr_not_english(monkeypatch, tmp_path):
    """A ticker whose engines failed keeps its column — the UI sees
    'dados parciais', the English internals go to stderr only."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.comparison import ComparisonService

    broken = _entry("VALE3", error="Financials unavailable: no data from calculations engines")
    monkeypatch.setattr(ComparisonService, "_fetch_all",
                        lambda self, tks: [PETR_ENTRY, broken])
    monkeypatch.setattr(ComparisonService, "_fingerprint",
                        lambda self, tks: None)
    r = ComparisonService().compare(["PETR4", "VALE3"])
    assert r["status"] == "ok"
    assert r["companies"][1]["error"] == "dados parciais"
    assert "calculations engines" not in str(r)     # no English leak


# ── 9. [v1.28.1] every row ranks ─────────────────────────────────────────────

def test_every_row_spec_carries_a_ranking_direction():
    from webui.services.comparison import _ROWS
    unranked = [label for _gk, label, _c, _f, best, _p, _t in _ROWS
                if best not in ("min", "max")]
    assert not unranked, f"rows without a best direction: {unranked}"
    # the v1.28.1 conversions specifically: cotação min, size max,
    # every dividend row max
    by_label = {label: best for _gk, label, _c, _f, best, _p, _t in _ROWS}
    assert by_label["Última Cotação"] == "min"
    assert by_label["Market Cap"] == "max"
    assert by_label["Enterprise Value (EV)"] == "max"
    assert by_label["Total de Ações"] == "max"
    for lbl in ("DPA", "Payout", "Eventos (B3)", "Remun. Total (últ. ano)"):
        assert by_label[lbl] == "max", lbl


def test_build_groups_ranks_mercado_and_dividendos_rows():
    from webui.services.comparison import _build_groups
    groups = {g["key"]: g for g in _build_groups(SECTOR_ENTRIES)}
    rows = {r["label"]: r for g in groups.values() for r in g["rows"]}
    # Mercado: cheapest share price (UGPA3 33,39) + biggest market cap
    # (PETR4) both carry the ✓ now
    assert rows["Última Cotação"]["best"] == [2]          # UGPA3
    assert rows["Market Cap"]["best"] == [0]              # PETR4
    assert rows["Enterprise Value (EV)"]["best"] == [0]   # PETR4
    # Dividendos: DPA max = PETR4 (4,20); DY max = PETR4 too
    assert rows["DPA"]["best"] == [0]
    assert rows["Div Yield"]["best"] == [0]
    # a row with values on ONE company only never ranks (2+ rule)
    solo = _entry("PETR4", val={"quick_ratio": 1.5})
    empty = _entry("PRIO3")
    g2 = [r for g in _build_groups([solo, empty]) for r in g["rows"]]
    qr = next(r for r in g2 if r["label"] == "Liquidez Seca")
    assert qr["best"] == []


def test_comparison_namespace_bumped():
    """[v2.0.3] v4 — the valuation + endividamento + crescimento rows
    gained the multiples-family/growth chips; pre-v4 cached payloads are
    chip-less for those rows."""
    from webui.services.comparison import ComparisonService
    assert ComparisonService._NS == "tools_comparison_v4"


# ── 10. [v1.28.4] the Comparação's Mediana do Setor payload ──────────────────

def _medians_stub(monkeypatch, entries, peers=None, subject="PETR4"):
    """sector_medians() over a stubbed sector (no engines, no cache)."""
    from webui.services.screener import ScreenerService
    if peers is None:
        peers = [{"ticker": e["ticker"], "is_subject": e["ticker"] == subject}
                 for e in entries]
    monkeypatch.setattr(ScreenerService, "_sector_companies",
                        lambda self, tk: (SECTOR, peers), raising=False)
    monkeypatch.setattr(ScreenerService, "_fetch_all",
                        lambda self, p: entries, raising=False)
    # None → the webui_payloads read/write is skipped entirely
    monkeypatch.setattr(ScreenerService, "_fingerprint",
                        staticmethod(lambda tks: None), raising=False)
    return ScreenerService().sector_medians(subject)


def test_sector_medians_payload_shape(monkeypatch):
    r = _medians_stub(monkeypatch, SECTOR_ENTRIES)

    assert r["status"] == "ok"
    assert r["ticker"] == "PETR4"
    assert r["sector"] == SECTOR
    assert r["company_count"] == 3
    meds = r["medians"]
    # P/L: median of {2,60 · 11,87 · 13,29} = 11,87
    assert meds["P/L"]["raw"] == pytest.approx(11.87)
    assert meds["P/L"]["fmt"] == "11,87"
    # ROE: median of {31,19% · 14,98% · 15,14%} = 15,14%
    assert meds["ROE"]["raw"] == pytest.approx(0.1514)
    assert meds["ROE"]["fmt"] == "15,14%"
    # Última Cotação (the comparison's own row): median price 40,87
    assert meds["Última Cotação"]["raw"] == pytest.approx(40.87)
    # the Dividendos rows (the dividends bucket the fetch now reads):
    # DPA {4,20 · 0,00 · —} → median 2,10 (DPA is not positive-only)
    assert meds["DPA"]["raw"] == pytest.approx(2.10)
    # Payout {55% · 10% · —} → median 32,5%
    assert meds["Payout"]["raw"] == pytest.approx(0.325)
    assert meds["Payout"]["fmt"] == "32,50%"
    # a metric NOBODY carries (Eventos reads the dividends bucket the
    # stub entries lack) is simply absent — no cell, not a fake zero
    assert "Eventos (B3)" not in meds
    assert "Remun. Total (últ. ano)" not in meds


def test_sector_medians_positive_only_rows(monkeypatch):
    """The P/L median counts POSITIVE values only (the v1.27 rule) — a
    loss-making peer never drags the sector's P/L median."""
    entries = [_entry("AAAA", val={"p_l": 10.0, "price": 10.0}),
               _entry("BBBB", val={"p_l": 20.0, "price": 20.0}),
               _entry("LOSS", val={"p_l": -5.0, "price": 5.0})]
    r = _medians_stub(monkeypatch, entries, subject="AAAA")
    assert r["status"] == "ok"
    # median of {10 · 20} — the -5 never enters
    assert r["medians"]["P/L"]["raw"] == pytest.approx(15.0)
    # prices are NOT positive-only: {10 · 20 · 5} → 10
    assert r["medians"]["Última Cotação"]["raw"] == pytest.approx(10.0)


def test_sector_medians_validation_and_error_paths(monkeypatch):
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    # bad ticker → the canonical error payload
    r = svc.sector_medians("XX")
    assert r == {"status": "error", "error": "ticker inválido: XX"}
    assert svc.sector_medians("")["status"] == "error"
    # unresolvable sector → the PT-BR sync hint
    monkeypatch.setattr(ScreenerService, "_sector_companies",
                        lambda self, tk: ("", []), raising=False)
    r = svc.sector_medians("PETR4")
    assert r["status"] == "error"
    assert "setor" in r["error"]
    # a sector with NO data at all → the PT-BR sources hint
    empty = [_entry("AAAA"), _entry("BBBB")]
    monkeypatch.setattr(ScreenerService, "_sector_companies",
                        lambda self, tk: (SECTOR, [{"ticker": "AAAA"},
                                                  {"ticker": "BBBB"}]),
                        raising=False)
    monkeypatch.setattr(ScreenerService, "_fetch_all",
                        lambda self, p: empty, raising=False)
    monkeypatch.setattr(ScreenerService, "_fingerprint",
                        staticmethod(lambda tks: None), raising=False)
    r = svc.sector_medians("AAAA")
    assert r["status"] == "error"
    assert "indicador" in r["error"]


def test_sector_medians_route_registered(memory_root):
    """/api/webui/tools/comparison/medians answers (not 404) with the
    canonical error payload on a bad ticker."""
    import webui.app as m
    from fastapi.testclient import TestClient
    client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
    r = client.get("/api/webui/tools/comparison/medians?ticker=XX")
    assert r.status_code == 200
    assert r.json()["status"] == "error"
    # the screener's VALIDATION errors answer 400 now — [v2.0.8] the
    # review round's convention fix (a client error is not a successful
    # screen; a valid ticker with partial data still answers 200).
    r = client.get("/api/webui/tools/screener?ticker=XX")
    assert r.status_code == 400
    assert r.json()["status"] == "error"


def test_fetch_all_reads_the_dividends_bucket(memory_root, monkeypatch):
    """The [v1.28.4] fetch line: _fetch_all also runs the dividends
    bucket — the comparison grid's Dividendos rows (DPA, payout,
    eventos, remun.) need it, and the medians payload asks for every
    _ROWS metric."""
    from webui.services import comparison as cmp_mod
    from webui.services.screener import ScreenerService

    called = []

    def _rec(name):
        def _f(entry):
            called.append(name)
        return _f

    for fname in ("_fetch_ratios", "_fetch_financials", "_fetch_growth",
                  "_fetch_dividends"):
        monkeypatch.setattr(cmp_mod.ComparisonService, fname,
                            staticmethod(_rec(fname)), raising=False)
    peers = [{"ticker": "PETR4", "is_subject": True}]
    entries = ScreenerService()._fetch_all(peers)
    assert entries, "the fetch pipeline still assembles entries"
    for fname in ("_fetch_ratios", "_fetch_financials", "_fetch_growth",
                  "_fetch_dividends"):
        assert fname in called, f"{fname} never ran"


# ── 11. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def client(memory_root):
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_comparison_validation(client):
    # 1 ticker → the canonical error payload. [v2.0.8] Validation errors
    # answer HTTP 400 now (the review round's convention fix — a client
    # error is not a successful comparison; the client reads the JSON
    # body either way).
    r = client.get("/api/webui/tools/comparison", params={"tickers": "PETR4"})
    assert r.status_code == 400
    body = r.json()
    assert body["status"] == "error"
    assert "ao menos 2" in body["error"]

    r = client.get("/api/webui/tools/comparison",
                   params={"tickers": "PETR4,VALE3,ITUB4,WEGE3,BBAS3"})
    assert r.status_code == 400
    assert "máximo de 4" in r.json()["error"]


def test_http_comparison_search_hits_bridge(client):
    r = client.get("/api/webui/tools/comparison/search", params={"q": "PETR"})
    assert r.status_code == 200
    results = r.json()["results"]
    assert results and results[0]["ticker"] == "PETR4"
    assert results[0]["name"] == "PETROBRAS"

    r = client.get("/api/webui/tools/comparison/search", params={"q": "ZZZZ"})
    assert r.json()["results"] == []


# ── The Última Cotação row's pills (the price scheme on the comparison) ──────

def test_comparison_ultima_cotacao_row_pills(tmp_path, monkeypatch):
    """The comparison's Última Cotação row carries one pill per cell
    (the row IS the price row — every other metric stays plain)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.comparison import _build_groups

    def _entry(tk, price):
        return {"ticker": tk, "val": {"price": price, "p_l": 2.6},
                "fin": {}, "div": {}, "grw": {},
                "mkt": {"price": price}, "hist_monthly": [],
                "hist_daily": [], "error": ""}

    groups = _build_groups([_entry("PETR4", 40.87), _entry("VALE3", 68.20)])
    mkt = next(g for g in groups if g["key"] == "mercado")
    cot = next(r for r in mkt["rows"] if r["label"] == "Última Cotação")
    assert cot["pills"][0]["pill"] == "#a5d6a7"     # 40 ≤ X < 50
    assert cot["pills"][1]["pill"] == "#43a047"     # 60 ≤ X < 70
    # every other row carries no pills key
    pl = next(g for g in groups if g["key"] == "valuation")
    assert all("pills" not in r for r in pl["rows"])


# ── [v1.28.8] the fundamentalist range chips (Div Yield · Payout · ROE · ROA) ─

def test_build_groups_range_chips_on_fundamentalist_rows():
    """The four rows the user's three new sheets cover carry chips —
    one {bg, color, range} per cell (skills/_colors/payout · divyield ·
    profitability), None where the value is missing."""
    from webui.services.comparison import _build_groups
    groups = _build_groups([PETR_ENTRY, VALE_ENTRY])
    rows = {r["label"]: r for g in groups for r in g["rows"]}

    # Div Yield: PETR 10.61% -> 0.10-0.20 pale blue; VALE 7.24% ->
    # sage (0.05-0.075, JUST below the green sweet spot)
    dy = rows["Div Yield"]["chips"]
    assert dy[0]["bg"] == "#C9DAF8"
    assert dy[0]["range"] == "0,10 < X \u2264 0,20 \u2014 Alto"
    assert dy[1]["bg"] == "#D9EAD3"
    assert dy[1]["range"] == "0,05 < X \u2264 0,075 \u2014 Bom"

    # Payout: PETR 0.55 -> 0.50-0.75 sage; VALE 1.0 -> 0.75-1.00 pale
    # blue (pays exactly all its earnings)
    pay = rows["Payout"]["chips"]
    assert pay[0]["bg"] == "#D9EAD3"
    assert pay[1]["bg"] == "#C9DAF8"

    # ROE: PETR 0.3119 -> 0.30-0.40 medium blue
    assert rows["ROE"]["chips"][0]["bg"] == "#6D9EEB"
    # ROA: PETR 0.1065 -> 0.10-0.20 pale blue
    assert rows["ROA"]["chips"][0]["bg"] == "#C9DAF8"


def test_build_groups_chips_absent_elsewhere_and_none_when_missing():
    """Rows outside the user's sheets carry NO chips key; missing
    values render a None chip (plain dash client-side)."""
    from webui.services.comparison import _build_groups
    # one-sided: VALE3 has no roa -> its ROA chip is None, PETR's isn't
    groups = _build_groups([PETR_ENTRY, _entry("XXXX3")])
    rows = {r["label"]: r for g in groups for r in g["rows"]}
    roa = rows["ROA"]["chips"]
    assert roa[0]["bg"] == "#C9DAF8"
    assert roa[1] is None
    # [v2.0.3] P/L joined the sheets (pl-psr.png) -> it chips now;
    # EV/Receita is NOT in the sheets -> no chips at all
    assert rows["P/L"]["chips"][0]["bg"]  # the pl-psr hill
    assert "chips" not in rows["EV/Receita"]


def test_medians_payload_carries_range_chips():
    """[v1.28.8] the sector medians payload chips the four
    fundamentalist rows too (the same skills/_colors schemes — one
    color language across companies AND the mediana column)."""
    import pathlib
    src = pathlib.Path("webui/services/screener.py").read_text(encoding="utf-8")
    assert 'from webui.services.comparison import _RANGE_ROWS' in src
    assert 'entry["chip"] = resolver(float(med))' in src
    # the v3 cache namespace (the v2 payloads predate the multiples
    # family + growth chips — [v2.0.3])
    assert 'tools_sector_medians_v3' in src
