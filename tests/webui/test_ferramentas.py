"""tests/webui/test_ferramentas.py — the Ferramentas page's three
families: the Comparação tool (validate + _best_indices + the
views), the Screener (the concept dashboard's hand-computed medians
+ the cache) and the Backtest simulator (the engine math, the
guards, the paired exits + the per-ticker HTTP endpoints).

[v2.1.12.1 manifest] absorbed: test_comparison.py + test_screener.py
+ test_backtest.py (whole files).

Run:  python -m pytest tests/webui/test_ferramentas.py -v"""

from __future__ import annotations

from webui.services.backtest import BacktestService, STRATEGY_SPECS, _drawdown_series, _downsample_indices, _sma_series
import pytest
import sqlite3

from tests.webui.conftest import PETR, PETR_ENTRY, PETR_ENTRY as CONCEPT_PETR_ENTRY, SECTOR, SECTOR_ENTRIES, SECTOR_ENTRIES as CONCEPT_SECTOR_ENTRIES, TEST, VALE_ENTRY, _entry, _screened, sector_root


# ══════════════════════════════════════════════════════════════════════════
# FROM test_comparison.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_comparison.py — the Comparação tool area (the
# Ferramentas page's first family).
#
# The v1.27 tool + its v1.28.1/v1.28.4 follow-ups, one section per
# surface (hand-computed fixtures mirroring the REAL data shapes):
#
# 1. validate() — the 2-4 bound, order-preserving dedupe, the B3 shape,
# the string parsing (comma / space / dot separated).
# 2. _best_indices — the ranking heart: min/max directions, the
# positive-only eligibility (a negative P/L is a loss, not a
# bargain), ties (both win), < 2 eligible values → no highlight.
# 3. _build_groups — rows assembled from fake per-ticker entries: raw +
# apply_fmt-formatted values, all-None rows dropped, best wired.
# 4. Demonstrativos ranking — the annual-statement rows rank MAX like
# every other row (the user's ask; the Mercado/Dividendos size pins
# live in the v1.28.1 section below).
# 5. _normalize_pct — the radar 0-100 normalization (max → 100,
# negatives clamp to 0, all-non-positive axis → dropped).
# 6. _build_price_hist — the two-resolution series (month-ends over
# the whole history + the last ~13 months of dailies).
# 7. _build_charts — the multiples chart skips non-positive values; the
# margin bars scale fractions ×100.
# 8. compare() — the payload-cache roundtrip (build once → ⚡ note on
# the hit, fingerprint change → rebuild, ANY unknown ticker → cache
# skipped entirely); the graceful degradation paths (validation
# error, no data at all → the PT-BR "sincronize" error, partial data
# → "dados parciais" with the English internals logged, not leaked).
# 9. EVERY ROW RANKS ([v1.28.1]) — _ROWS carries best on 100% of the
# specs (Mercado size max, every dividend row max), the namespace
# moved to v3 (old cached payloads carried the half-ranked grid).
# 10. MEDIANA DO SETOR ([v1.28.4]) — the Comparação's new column: its
# own payload (ONE median per comparison _ROWS metric, positive-only
# rows positive-only, unavailable metrics skipped), its API route,
# and the dividends bucket joining the fetch (the grid's Dividendos
# rows need it).
# 11. HTTP surface — /api/webui/tools/comparison validates,
# /api/webui/tools/comparison/search hits the bridge DB (the page
# contract itself — the three family pills — lives in
# test_home.py's consolidated tools test).
#
# Run:  python -m pytest tests/webui/test_comparison.py -v
# ══════════════════════════════════════════════════════════════════════════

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
    comparison_client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
    r = comparison_client.get("/api/webui/tools/comparison/medians?ticker=XX")
    assert r.status_code == 200
    assert r.json()["status"] == "error"
    # the screener's VALIDATION errors answer 400 now — [v2.0.8] the
    # review round's convention fix (a comparison_client error is not a successful
    # screen; a valid ticker with partial data still answers 200).
    r = comparison_client.get("/api/webui/tools/screener?ticker=XX")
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
def comparison_client(memory_root):
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_comparison_validation(comparison_client):
    # 1 ticker → the canonical error payload. [v2.0.8] Validation errors
    # answer HTTP 400 now (the review round's convention fix — a comparison_client
    # error is not a successful comparison; the comparison_client reads the JSON
    # body either way).
    r = comparison_client.get("/api/webui/tools/comparison", params={"tickers": "PETR4"})
    assert r.status_code == 400
    body = r.json()
    assert body["status"] == "error"
    assert "ao menos 2" in body["error"]

    r = comparison_client.get("/api/webui/tools/comparison",
                   params={"tickers": "PETR4,VALE3,ITUB4,WEGE3,BBAS3"})
    assert r.status_code == 400
    assert "máximo de 4" in r.json()["error"]


def test_http_comparison_search_hits_bridge(comparison_client):
    r = comparison_client.get("/api/webui/tools/comparison/search", params={"q": "PETR"})
    assert r.status_code == 200
    results = r.json()["results"]
    assert results and results[0]["ticker"] == "PETR4"
    assert results[0]["name"] == "PETROBRAS"

    r = comparison_client.get("/api/webui/tools/comparison/search", params={"q": "ZZZZ"})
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
    values render a None chip (plain dash comparison_client-side)."""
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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_screener.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_screener.py — the Screener tool area (the
# Ferramentas page's second family).
#
# The v1.28 tool + its v1.28.1/v1.28.4 follow-ups, hand-computed fixtures
# mirroring the REAL data shapes and the PETR4_screener_dashboard.html
# concept numbers:
#
# 1. validate() — one ticker, the B3 shape, the PT-BR error messages.
# 2. _median — odd/even counts, missing values never drag the median,
# positive-only (a negative P/L is a loss, not a bargain), NaN guard.
# 3. _verdict — cheap/expensive (lower-better) vs above/below
# (higher-better), the negative-multiple → na rule, net-debt
# negative → cheap (caixa líquido), ties and missing medians → na.
# 4. _sector_companies — the bridge setor_ativ discovery, the CNPJ-root
# dedupe (PETR3/PETR4 = ONE company, the most liquid class kept —
# suffix preference with no cotahist), the accent/case-insensitive
# sector key, subject-first ordering, the liquidity cap.
# 5. _vs_rows — the concept dashboard's own numbers: the 3-company
# sector's median P/L 11,87 / P/VPA 1,78 / EV/EBITDA 6,47 /
# ROE 15,14%, PETR4's P/L delta -78,08% → cheap, ROE above.
# 6. _build — the peers table P/L-cheapest-first with the subject row
# flagged, the 5 median KPI cards, the PT-BR partial-data contract
# (English internals logged, never leaked), price_hist subject-only.
# 7. _build_charts — the P/L and ROE position charts (sorted, the
# subject in amber, the median dashed line, losses excluded) and
# the vs_mediana grouped bars (negative multiples skipped).
# 8. screen() — the payload-cache roundtrip (build once → ⚡ note on
# the hit, fingerprint change → rebuild), the fingerprint composites
# the PEER LIST (membership changes invalidate), the degradation
# paths (unknown sector, single-company sector, no data at all →
# PT-BR sincronize hints).
# 9. RAW COMPANIONS ([v1.28.1]) — the sector table ships price_raw,
# mktcap_raw, … (the client's sortable headers + best-of-column ✓
# read them).
# 10. POSIÇÃO ([v1.28.4]) — the subject's rank per metric inside the
# sector ("P/L: 12º de 38"): the _position math (direction, ties,
# positive-only eligibility, missing values) and the vs_rows keys
# (pos_rank/pos_of/pos_fmt) + the namespace bump to v4.
# 11. HTTP surface — /api/webui/tools/screener validates and degrades
# in PT-BR (the page contract itself lives in test_home.py's
# consolidated tools test).
#
# NOTE — the TWO trios: this section keeps the v1.28 suite's OWN
# PETR4/PRIO3/UGPA3 entries local (its hand-computed medians depend on
# PRIO3 carrying NO dividend yield — the mirror image of conftest's
# concept trio, whose PRIO3 carries an explicit 0%). The [v1.28.4]
# position tests hand-compute over the CONCEPT trio (conftest's
# SCR_PETR_ENTRY/SCR_SECTOR_ENTRIES, imported with a CONCEPT_ prefix) — PRIO3's
# 0% DY keeps Div Yield "1º de 3" honest.
#
# Run:  python -m pytest tests/webui/test_screener.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── the v1.28 trio (local — PRIO3 carries NO dividend yield) ─────────────────


# The PETR4 / PRIO3 / UGPA3 sector from the concept dashboard (fractions
# as fractions — apply_fmt does the ×100). PRIO3/UGPA3 carry only the
# metrics the concept table showed for them.
SCR_PETR_ENTRY = _entry(
    "PETR4",
    val={"price": 40.87, "market_cap": 338.85e9, "p_l": 2.60,
         "p_vpa": 0.81, "p_ebit": 1.85, "ev_ebitda": 2.56, "psr": 0.63,
         "roe": 0.3119, "roa": 0.1065, "margem_liquida": 0.2416,
         "marg_ebitda": 0.3123, "dividend_yield": 0.1061,
         "divida_pl": 0.92, "divida_liquida_ebitda": 0.66},
    fin={"receita_liquida": 497.55e9, "ebitda": 155.37e9},
    grw={"receita_yoy": 0.0042},
    mkt={"price": 40.87, "price_date": "2026-11-24", "var_day": 0.012},
    hist_monthly=[{"date": "2026-10", "close": 38.0},
                  {"date": "2026-11", "close": 40.87}],
    hist_daily=[{"date": "2026-11-21", "close": 38.0},
                {"date": "2026-11-24", "close": 40.87}],
)
SCR_PRIO_ENTRY = _entry(
    "PRIO3",
    val={"price": 60.54, "market_cap": 45.84e9, "p_l": 11.87,
         "p_vpa": 1.78, "ev_ebitda": 6.47, "roe": 0.1498,
         "marg_ebitda": 0.4919},
    fin={"receita_liquida": 15.58e9, "ebitda": 7.67e9},
    grw={"receita_yoy": 0.0852},
    mkt={"price": 60.54, "price_date": "2026-11-24", "var_day": -0.004},
)
SCR_UGPA_ENTRY = _entry(
    "UGPA3",
    val={"price": 33.39, "market_cap": 35.66e9, "p_l": 13.29,
         "p_vpa": 2.01, "ev_ebitda": 6.84, "roe": 0.1514,
         "marg_ebitda": 0.0361, "dividend_yield": 0.0389},
    fin={"receita_liquida": 142.37e9, "ebitda": 5.14e9},
    grw={"receita_yoy": 0.0664},
    mkt={"price": 33.39, "price_date": "2026-11-24", "var_day": 0.003},
)

# The whole deduped sector (PETR3 folded into PETR4) in fetch order.
SCR_SECTOR_ENTRIES = [SCR_PETR_ENTRY, SCR_PRIO_ENTRY, SCR_UGPA_ENTRY]


# ── 1. validate ──────────────────────────────────────────────────────────────

def test_validate_single_ticker():
    from webui.services.screener import ScreenerService
    assert ScreenerService.validate("petr4") == ("PETR4", "")
    assert ScreenerService.validate(" PETR4 ") == ("PETR4", "")
    tk, err = ScreenerService.validate("")
    assert tk == "" and "informe o ticker" in err
    tk, err = ScreenerService.validate("XX")
    assert tk == "" and "ticker inválido" in err


# ── 2. _median ───────────────────────────────────────────────────────────────

def test_median_odd_even_missing_and_positive_only():
    from webui.services.screener import ScreenerService
    m = ScreenerService._median
    assert m([2.95, 11.87, 13.29], positive_only=True) == 11.87
    assert m([2.60, 11.87, 13.29, 77.17]) == pytest.approx(
        (11.87 + 13.29) / 2)                     # even → mean of the middle two
    assert m([0.1061, None, 0.0389]) == pytest.approx(
        (0.0389 + 0.1061) / 2)                   # missing never drags the median
    assert m([-5.0, 10.0, 20.0], positive_only=True) == 15.0   # loss excluded
    assert m([-5.0, -10.0], positive_only=True) is None        # no eligible value
    assert m([]) is None
    assert m([None, "x", True]) is None          # garbage never counts
    assert m([1.0, float("nan"), 3.0]) == 2.0    # NaN guard


# ── 3. _verdict ──────────────────────────────────────────────────────────────

def test_verdict_directions_and_edge_rules():
    from webui.services.screener import ScreenerService
    v = ScreenerService._verdict
    # lower-better rows: below the median = cheap, above = expensive
    assert v("cheap", 2.60, 11.87, True) == "cheap"
    assert v("cheap", 13.29, 11.87, True) == "expensive"
    # a negative multiple is a loss, not a bargain → na
    assert v("cheap", -1.0, 11.87, True) == "na"
    # …but net debt (positive_only=False) negative = caixa líquido → cheap
    assert v("cheap", -0.5, 1.10, False) == "cheap"
    assert v("cheap", 2.0, 1.10, False) == "expensive"
    # higher-better rows: above / below
    assert v("above", 0.3119, 0.1514, False) == "above"
    assert v("above", 0.0221, 0.1514, False) == "below"
    # ties and missing values → na
    assert v("cheap", 11.87, 11.87, True) == "na"
    assert v("above", None, 0.1514, False) == "na"
    assert v("cheap", 2.60, None, True) == "na"


# ── 4. sector discovery + dedupe ─────────────────────────────────────────────

def test_sector_companies_dedupes_classes_and_filters_sector(sector_root):
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    sector, peers = svc._sector_companies("PETR4")
    assert sector == SECTOR
    tickers = [p["ticker"] for p in peers]
    # PETR3 folded into PETR4 (CNPJ root; no cotahist in the fixture
    # root → the suffix preference keeps the 4), ITUB4 (other sector)
    # and TEST4 (no sector) never appear. Subject first, then the
    # liquidity order (all 0 → alphabetical).
    assert tickers == ["PETR4", "PRIO3", "UGPA3"]
    assert peers[0]["is_subject"] is True
    assert [p["is_subject"] for p in peers[1:]] == [False, False]
    assert all(p["name"] for p in peers)


def test_sector_key_is_accent_and_case_insensitive(sector_root, monkeypatch):
    """A CAD-fallback sector string ('PETROLEO E GAS') still matches the
    bridge rows synced as 'Petróleo e Gás'."""
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    monkey_sector = "PETROLEO E GAS"
    monkeypatch.setattr(ScreenerService, "_sector_of",
                        staticmethod(lambda tk: monkey_sector))
    sector, peers = svc._sector_companies("PETR4")
    assert sector == monkey_sector
    # the subject's own row has no setor_ativ match — it still joins
    # its sector as the screened company (prepended).
    assert peers[0]["ticker"] == "PETR4" and peers[0]["is_subject"]
    assert "PRIO3" in [p["ticker"] for p in peers]


def test_sector_cap_keeps_subject(sector_root, monkeypatch):
    """A huge sector is capped by liquidity — the subject always stays."""
    import webui.services.screener as mod
    from webui.services.screener import ScreenerService
    monkeypatch.setattr(mod, "MAX_COMPANIES", 2)
    sector, peers = ScreenerService()._sector_companies("UGPA3")
    assert sector == SECTOR
    assert len(peers) == 2
    assert "UGPA3" in [p["ticker"] for p in peers]
    assert sum(1 for p in peers if p["is_subject"]) == 1


def test_liquidity_missing_db_is_zero(sector_root):
    from webui.services.screener import ScreenerService
    liq = ScreenerService._liquidity(["PETR4", "NOPE3"])
    assert liq == {"PETR4": 0.0, "NOPE3": 0.0}


# ── 5. the vs-median rows (the concept dashboard's own numbers) ──────────────

def test_vs_rows_medians_and_verdicts(sector_root):
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    rows = {r["label"]: r for r in svc._vs_rows(SCR_PETR_ENTRY, SCR_SECTOR_ENTRIES)}
    # medians over the deduped sector INCLUDING the subject (3 companies:
    # PETR4 2,60 / PRIO3 11,87 / UGPA3 13,29 — the concept numbers)
    assert rows["P/L"]["med"] == pytest.approx(11.87)
    assert rows["P/L"]["med_fmt"] == "11,87"
    assert rows["P/VPA"]["med"] == pytest.approx(1.78)
    assert rows["EV/EBITDA"]["med"] == pytest.approx(6.47)
    assert rows["ROE"]["med"] == pytest.approx(0.1514)
    assert rows["ROE"]["med_fmt"] == "15,14%"
    # Div Yield: PETR4 10,61% / PRIO3 — / UGPA3 3,89% → median 7,25%
    assert rows["Div Yield"]["med"] == pytest.approx(0.0725)
    # PETR4's verdicts: cheap multiples, above-median quality
    assert rows["P/L"]["verdict"] == "cheap"
    assert rows["P/L"]["delta"] == pytest.approx(2.60 / 11.87 - 1)
    assert rows["P/L"]["delta_fmt"] == "-78,10%"       # 2,60 vs 11,87
    assert rows["ROE"]["verdict"] == "above"
    assert rows["Div Yield"]["verdict"] == "above"
    # a metric only PETR4 carries: the median IS its value → tie → na
    assert rows["Dívida Líq./EBITDA"]["med"] == pytest.approx(0.66)
    assert rows["Dívida Líq./EBITDA"]["verdict"] == "na"
    assert rows["PSR"]["verdict"] == "na"


def test_vs_rows_negative_multiple_is_na_not_cheap():
    """A subject with a NEGATIVE P/L (a loss) gets na — never 'cheap'."""
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    subject = _entry("LOSS3", val={"p_l": -4.2, "roe": 0.10})
    peers = [subject, _entry("A", val={"p_l": 10.0, "roe": 0.20}),
             _entry("B", val={"p_l": 20.0, "roe": 0.30})]
    rows = {r["label"]: r for r in svc._vs_rows(subject, peers)}
    assert rows["P/L"]["verdict"] == "na"
    assert rows["P/L"]["med"] == 15.0          # the loss never drags the median
    assert rows["ROE"]["verdict"] == "below"


# ── 6. payload assembly ──────────────────────────────────────────────────────

def test_build_payload_shape(sector_root, monkeypatch):
    r = _screened(sector_root, monkeypatch, SCR_SECTOR_ENTRIES)
    assert r["status"] == "ok"
    assert r["ticker"] == "PETR4" and r["sector"] == SECTOR
    assert r["company_count"] == 3
    assert r["name"] == "PETROBRAS"
    assert r["price"] == 40.87 and r["price_date"] == "2026-11-24"
    # the 5 median KPI cards (formatted server-side)
    assert [(k["label"], k["value"]) for k in r["kpis"]] == [
        ("Mediana P/L", "11,87"), ("Mediana P/VPA", "1,78"),
        ("Mediana EV/EBITDA", "6,47"), ("Mediana ROE", "15,14%"),
        ("Mediana Div Yield", "7,25%"),
    ]
    # the peers table: P/L cheapest-first, the subject flagged
    assert [t["ticker"] for t in r["table"]] == ["PETR4", "PRIO3", "UGPA3"]
    assert r["table"][0]["is_subject"] is True
    assert r["table"][0]["p_l"] == "2,60"
    assert r["table"][0]["market_cap"].startswith("R$")
    assert r["table"][0]["segmento"] == ""          # no FCA/B3 db in the root
    # the price history ships for the SUBJECT only
    assert list(r["price_hist"]["monthly"].keys()) == ["PETR4"]
    assert r["price_hist"]["monthly"]["PETR4"][0] == {
        "date": "2026-10", "close": 38.0}
    # vs rows + charts present
    assert any(row["verdict"] == "cheap" for row in r["vs_rows"])
    assert {c["id"] for c in r["charts"]} == {
        "pl_setor", "roe_setor", "vs_mediana"}


def test_build_partial_data_is_ptbr_not_english(sector_root, monkeypatch, capsys):
    broken = _entry("UGPA3", error="Financials unavailable: no data from calculations engines")
    entries = [SCR_PETR_ENTRY, SCR_PRIO_ENTRY, broken]
    r = _screened(sector_root, monkeypatch, entries)
    assert r["status"] == "ok"
    assert [t["ticker"] for t in r["table"]] == ["PETR4", "PRIO3", "UGPA3"]
    assert r["table"][-1]["partial"] is True
    assert r["errors"] == [
        "UGPA3: algumas fontes falharam (indicadores parciais — "
        "veja o log do sistema)"]
    assert "calculations engines" not in str(r)      # no English leak
    assert "calculations engines" in capsys.readouterr().err  # logged instead


def test_build_no_data_at_all(sector_root, monkeypatch):
    r = _screened(sector_root, monkeypatch,
                  [_entry("PETR4"), _entry("PRIO3"), _entry("UGPA3")])
    assert r["status"] == "error" and "sincronize" in r["error"].lower()


# ── 7. charts ────────────────────────────────────────────────────────────────

def test_position_charts_sort_highlight_and_median_line(sector_root, monkeypatch):
    r = _screened(sector_root, monkeypatch, SCR_SECTOR_ENTRIES)
    charts = {c["id"]: c for c in r["charts"]}
    pl = charts["pl_setor"]["cd"]
    # cheapest-first: PETR4 2,60 → PRIO3 11,87 → UGPA3 13,29
    assert pl["data"]["labels"] == ["PETR4", "PRIO3", "UGPA3"]
    assert pl["data"]["datasets"][0]["data"] == [2.60, 11.87, 13.29]
    # the subject's bar is amber, the others teal
    assert pl["data"]["datasets"][0]["backgroundColor"][0] == "#f59e0b"
    assert pl["data"]["datasets"][0]["backgroundColor"][1] == "#0d9488cc"
    # the sector median as a dashed line over every bar
    line = pl["data"]["datasets"][1]
    assert line["type"] == "line" and line["borderDash"] == [6, 4]
    assert line["data"] == [11.87, 11.87, 11.87]
    # ROE: descending, fractions ×100
    roe = charts["roe_setor"]["cd"]
    assert roe["data"]["labels"] == ["PETR4", "UGPA3", "PRIO3"]
    assert roe["data"]["datasets"][0]["data"] == [31.19, 15.14, 14.98]


def test_position_chart_excludes_losses_and_vs_bars_skip_negative():
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    # the SUBJECT carries a negative P/VPA (broken multiple) and one
    # peer carries a loss — neither charts; the P/L bars run over the
    # positives only and the vs_mediana P/VPA "my" value is skipped.
    subject = _entry("NEG3", val={"p_l": 10.0, "p_vpa": -0.5, "roe": 0.10})
    entries = [
        subject,
        _entry("OKAY3", val={"p_l": 20.0, "p_vpa": 2.0, "roe": 0.30}),
        _entry("LOSS3", val={"p_l": -5.0, "p_vpa": 1.0, "roe": 0.20}),
    ]
    vs_rows = svc._vs_rows(subject, entries)
    charts = {c["id"]: c for c in svc._build_charts("NEG3", entries, vs_rows)}
    pl = charts["pl_setor"]["cd"]
    assert pl["data"]["labels"] == ["NEG3", "OKAY3"]     # LOSS3 out
    assert pl["data"]["datasets"][0]["data"] == [10.0, 20.0]
    assert pl["data"]["datasets"][1]["data"] == [15.0, 15.0]  # median line
    # the negative P/VPA never bars — my value is None, the median runs
    # over the positive peers (1,0 / 2,0 → 1,5)
    vs = charts["vs_mediana"]["cd"]
    i = vs["data"]["labels"].index("P/VPA")
    assert vs["data"]["datasets"][0]["data"][i] is None   # NEG3's -0.5
    assert vs["data"]["datasets"][1]["data"][i] == 1.5


def test_vs_mediana_chart_scales_and_values(sector_root, monkeypatch):
    r = _screened(sector_root, monkeypatch, SCR_SECTOR_ENTRIES)
    vs = [c for c in r["charts"] if c["id"] == "vs_mediana"][0]["cd"]
    assert vs["data"]["labels"] == [
        "P/L", "P/VPA", "EV/EBITDA", "ROE", "Div Yield", "Marg. Líquida"]
    # PETR4 (teal) vs the median (amber) — % metrics ×100, multiples ×1
    assert vs["data"]["datasets"][0]["data"] == [
        2.60, 0.81, 2.56, 31.19, 10.61, 24.16]
    assert vs["data"]["datasets"][1]["data"] == [
        11.87, 1.78, 6.47, 15.14, 7.25, 24.16]
    # Marg. Líquida: only PETR4 carries it → the median IS its value.


# ── 8. screen() — cache + degradation ────────────────────────────────────────

def test_screen_payload_cache_roundtrip(sector_root, monkeypatch):
    from webui.services.screener import ScreenerService
    calls = {"n": 0}

    def fake_fetch_all(self, peers):
        calls["n"] += 1
        return SCR_SECTOR_ENTRIES

    monkeypatch.setattr(ScreenerService, "_fetch_all", fake_fetch_all)
    monkeypatch.setattr(ScreenerService, "_fingerprint",
                        lambda self, tks: "fp-A")
    svc = ScreenerService()

    r1 = svc.screen("PETR4")
    assert calls["n"] == 1 and r1["status"] == "ok"
    assert "cache_note" not in r1

    r2 = svc.screen("PETR4")
    assert calls["n"] == 1                       # HIT — no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["ticker"] == "PETR4" and r2["company_count"] == 3

    monkeypatch.setattr(ScreenerService, "_fingerprint",
                        lambda self, tks: "fp-B")   # any peer's data moved
    r3 = svc.screen("PETR4")
    assert calls["n"] == 2 and "cache_note" not in r3


def test_fingerprint_composites_the_peer_list(sector_root, monkeypatch):
    """The fingerprint carries the PEER LIST — a bridge resync that
    changes the sector membership invalidates the cached payload."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "sector_root", str(sector_root), raising=False)
    import data_sources._cache as _dc
    from webui.services.screener import ScreenerService
    monkeypatch.setattr(_dc, "webui_fingerprint", lambda tk: "x")
    fp = ScreenerService._fingerprint(["PETR4", "PRIO3", "UGPA3"])
    assert fp == "PETR4:x|PRIO3:x|UGPA3:x|members=PETR4,PRIO3,UGPA3"
    # ANY unknown ticker → None → the cache is skipped entirely
    monkeypatch.setattr(_dc, "webui_fingerprint",
                        lambda tk: None if tk == "UGPA3" else "x")
    assert ScreenerService._fingerprint(["PETR4", "PRIO3", "UGPA3"]) is None


def test_screen_unknown_sector_and_single_company_sector(sector_root, monkeypatch):
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    # TEST4 carries no setor_ativ and no CAD → the sync hint
    r = svc.screen("TEST4")
    assert r["status"] == "error" and "setor" in r["error"].lower()
    assert "Bridge" in r["error"]
    # a sector with a SINGLE company → no medians to compare
    r = svc.screen("ITUB4")
    assert r["status"] == "error" and "não tem outras companhias" in r["error"]


# ── 9. [v1.28.1] the raw companions on the table rows ────────────────────────

def test_screener_table_rows_carry_raw_companions(sector_root, monkeypatch):
    out = _screened(sector_root, monkeypatch, SCR_SECTOR_ENTRIES)
    assert out["status"] == "ok"
    raw_keys = {"price_raw", "mktcap_raw", "p_l_raw", "p_vpa_raw",
                "ev_ebitda_raw", "roe_raw", "dy_raw", "receita_raw",
                "ebitda_raw", "marg_ebitda_raw", "cresc_raw"}
    for row in out["table"]:
        missing = raw_keys - set(row)
        assert not missing, f"{row['ticker']} missing raw keys: {missing}"
    petr = next(r for r in out["table"] if r["ticker"] == "PETR4")
    assert petr["price_raw"] == pytest.approx(40.87)
    assert petr["mktcap_raw"] == pytest.approx(338.85e9)
    assert petr["roe_raw"] == pytest.approx(0.3119)
    # the formatted strings still ship alongside
    assert petr["price"] and petr["p_l"]


# ── 10. [v1.28.4] the _position math + the vs_rows position keys ─────────────

def test_position_rank_math():
    """Cheap = smallest first; above = largest first; ties share the
    better rank (standard competition ranking)."""
    from webui.services.screener import ScreenerService
    pos = ScreenerService._position
    vals = [5.0, 10.0, 10.0, 20.0]
    # "cheap" (multiples): only the 5.0 is strictly better than 10.0
    assert pos(10.0, vals, "cheap", False) == (2, 4)
    # "above" (quality): only the 20.0 is strictly better than 10.0
    assert pos(10.0, vals, "above", False) == (2, 4)
    # the extremes
    assert pos(5.0, vals, "cheap", False) == (1, 4)
    assert pos(20.0, vals, "cheap", False) == (4, 4)
    assert pos(20.0, vals, "above", False) == (1, 4)
    # a tie on the podium: two 5.0s both rank 1º
    assert pos(5.0, [5.0, 5.0, 8.0], "cheap", False) == (1, 3)


def test_position_positive_only_eligibility():
    """A loss never ranks (positive-only multiples); the ineligible
    values leave the denominator too."""
    from webui.services.screener import ScreenerService
    pos = ScreenerService._position
    vals = [-4.2, 10.0, 20.0]
    # the loss itself carries no position — but the count is honest
    assert pos(-4.2, vals, "cheap", True) == (None, 2)
    # 10.0 ranks among the POSITIVE values only
    assert pos(10.0, vals, "cheap", True) == (1, 2)
    assert pos(20.0, vals, "cheap", True) == (2, 2)
    # positive_only off: the loss is just the cheapest
    assert pos(-4.2, vals, "cheap", False) == (1, 3)


def test_position_missing_and_garbage_values():
    """None/NaN/bool/garbage peers never enter the ranking; a subject
    with no value carries no rank — but an honest denominator when
    eligible peers exist (None, N)."""
    from webui.services.screener import ScreenerService
    pos = ScreenerService._position
    nan = float("nan")
    # the subject itself has nothing — the count stays honest
    assert pos(None, [1.0, 2.0], "cheap", False) == (None, 2)
    assert pos(nan, [1.0, 2.0], "cheap", False) == (None, 2)
    assert pos("n/a", [1.0, 2.0], "cheap", False) == (None, 2)
    # garbage peers are skipped, the rank still counts the clean ones
    assert pos(2.0, [None, nan, True, "x", 1.0, 2.0], "cheap", False) == (2, 2)
    # nothing eligible at all
    assert pos(1.0, [None, None], "cheap", False) == (None, None)


def test_vs_rows_carry_position_keys():
    """The concept trio's own numbers: PETR4 tops P/L, P/VPA, EV/EBITDA,
    ROE and DY; trails on Cresc. Receita; owns Dívida Líq./EBITDA
    alone; and Marg. EBITDA (which it lacks) carries no position."""
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    rows = {r["label"]: r for r in svc._vs_rows(CONCEPT_PETR_ENTRY,
                                                CONCEPT_SECTOR_ENTRIES)}

    # cheapest of {2,60 · 11,87 · 13,29}
    assert rows["P/L"]["pos_rank"] == 1
    assert rows["P/L"]["pos_of"] == 3
    assert rows["P/L"]["pos_fmt"] == "1º de 3"
    # cheapest of {0,81 · 1,78 · 2,01}
    assert rows["P/VPA"]["pos_fmt"] == "1º de 3"
    # cheapest of {2,56 · 6,47 · 6,84}
    assert rows["EV/EBITDA"]["pos_fmt"] == "1º de 3"
    # highest ROE of {31,19% · 14,98% · 15,14%}
    assert rows["ROE"]["pos_rank"] == 1
    assert rows["ROE"]["pos_fmt"] == "1º de 3"
    # DY (not positive-only): highest of {10,61% · 0% · 3,89%}
    assert rows["Div Yield"]["pos_fmt"] == "1º de 3"
    # growth (above): SLOWEST of {0,42% · 8,52% · 6,64%}
    assert rows["Cresc. Receita YoY"]["pos_rank"] == 3
    assert rows["Cresc. Receita YoY"]["pos_of"] == 3
    assert rows["Cresc. Receita YoY"]["pos_fmt"] == "3º de 3"
    # only PETR4 carries net debt → 1º de 1
    assert rows["Dívida Líq./EBITDA"]["pos_fmt"] == "1º de 1"
    # PETR4 has no marg_ebitda → no position at all
    assert rows["Marg. EBITDA"]["pos_rank"] is None
    assert rows["Marg. EBITDA"]["pos_fmt"] == "—"


def test_vs_rows_position_of_a_negative_pL_subject():
    """A loss-making subject: no P/L position (positive-only), but a
    rank on the metrics it does carry."""
    from webui.services.screener import ScreenerService
    svc = ScreenerService()
    subject = _entry("LOSS3", val={"p_l": -4.2, "roe": 0.10})
    peers = [subject, _entry("A", val={"p_l": 10.0, "roe": 0.20}),
             _entry("B", val={"p_l": 20.0, "roe": 0.30})]
    rows = {r["label"]: r for r in svc._vs_rows(subject, peers)}
    assert rows["P/L"]["pos_rank"] is None
    assert rows["P/L"]["pos_fmt"] == "—"
    assert rows["ROE"]["pos_rank"] == 3
    assert rows["ROE"]["pos_fmt"] == "3º de 3"


def test_namespace_bumped():
    from webui.services.screener import ScreenerService
    # [v1.28.4] v4 — the vs_rows carry the Posição keys (pos_rank/
    # pos_of/pos_fmt); cached v3 payloads lack them. [v2.0.3] v5 —
    # the Meu Valor × Mediana rows gained the multiples-family/growth
    # chips; cached v4 payloads are chip-less for them.
    assert ScreenerService._NS == "tools_screener_v5"
    # the Comparação's Mediana do Setor rides its own namespace
    # ([v1.28.8] v2: the medians now carry the fundamentalist range
    # chips; [v2.0.3] v3: the multiples family + growth chips joined)
    assert ScreenerService._MED_NS == "tools_sector_medians_v3"


# ── 11. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def screener_client(sector_root):
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_screener_validation(screener_client):
    # [v2.0.8] validation errors answer HTTP 400 now (the review round's
    # convention fix — a screener_client error is not a successful screen; the
    # screener_client reads the JSON body either way).
    r = screener_client.get("/api/webui/tools/screener")
    assert r.status_code == 400
    body = r.json()
    assert body["status"] == "error" and "informe o ticker" in body["error"]

    r = screener_client.get("/api/webui/tools/screener", params={"ticker": "XX"})
    assert r.status_code == 400
    assert "ticker inválido" in r.json()["error"]


def test_http_screener_no_sector_degrades_in_ptbr(screener_client):
    # [v2.0.8] every {"status": "error"} answer carries HTTP 400 now
    # (the canonical payload + the status agree).
    r = screener_client.get("/api/webui/tools/screener", params={"ticker": "TEST4"})
    assert r.status_code == 400
    body = r.json()
    assert body["status"] == "error"
    assert "sincronize a Bridge" in body["error"]


def test_http_screener_full_payload(screener_client):
    """The full path over HTTP against the seeded bridge: the sector
    resolves (PETR3 folded into PETR4) but the engines degrade (empty
    DFP/ITR in the fixture root) → the PT-BR sincronize hint."""
    r = screener_client.get("/api/webui/tools/screener", params={"ticker": "PETR4"})
    assert r.status_code == 400          # [v2.0.8] the error status agrees
    body = r.json()
    assert body["status"] == "error"
    assert "sincronize" in body["error"].lower()


# ── The peers table's price pill (the price scheme on the screener) ─────────

def test_screener_peers_price_pill(tmp_path, monkeypatch):
    """The screener's peers table rows carry price_pill (the Preço
    column's chip); the multiples ride as plain strings as before."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "sector_root", str(tmp_path), raising=False)
    from webui.services.screener import ScreenerService

    svc = ScreenerService()
    monkeypatch.setattr(svc, "_sector_companies",
                        lambda subject: ("Petróleo", [
                            {"ticker": "PETR4", "name": "PETROBRAS",
                             "is_subject": True},
                            {"ticker": "PRIO3", "name": "PRIO",
                             "is_subject": False}]))

    def fake_fetch(peers):
        return [
            {"ticker": p["ticker"],
             "val": {"price": 40.87 if p["ticker"] == "PETR4" else 44.0,
                     "p_l": 2.6},
             "fin": {}, "grw": {}, "mkt": {}, "error": ""}
            for p in peers]

    monkeypatch.setattr(svc, "_fetch_all", fake_fetch)
    payload = svc.screen("PETR4")
    assert payload["status"] == "ok", payload.get("error")
    tbl_row = next(r for r in payload["table"] if r["ticker"] == "PETR4")
    assert tbl_row["price_pill"]["range"] == "40 \u2264 X < 50 \u2014 Alta"
    assert tbl_row["price"] == "R$ 40,87"



# ══════════════════════════════════════════════════════════════════════════
# FROM test_backtest.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_backtest.py — the Backtest tool area (the
# Ferramentas page's third family + the per-ticker simulator endpoints).
#
# Focused (the user's standing rule: "no need to worry too much about the
# tests, just add important ones if really needed"). What actually matters
# in a simulator — the NUMBERS and the GUARDS:
#
# 1.  ENGINE MATH, hand-computed on a 25-bar synthetic series:
# buy & hold +60% (100 shares @ 10 → 16), the fee guard (99 shares
# when R$ 10 corretagem must fit inside R$ 1.000 → +57,4%), 50%
# position sizing (+30%), the ma_cross stop-loss path (enter 29,
# stop at 10 = −65,52%, re-enter 10, signal-exit 10 = 0% → −64,6%
# total — exactly the REPL verification), max drawdown measured
# from the PEAK (1.034 → 354 = 65,76%), profit factor 0 when every
# trade loses, entry/exit markers, and the underwater curve.
# 2.  SIGNAL EVALUATION — the step-function lookup honours "most recent
# ≤ date", the scale conversion (ROE 20% in the form → 0,20 fraction
# the engines emit), composite entry is AND ('all') and its exit is
# OR ('any').
# 3.  THE FUNDAMENTAL PATH — a patched _precompute_signals drives a
# value_pe run: entry only under the threshold, exit_on_signal at
# the reversal, max_holding when left on, and the honest warning
# when a metric series is MISSING (the "sync CVM" note).
# 4.  VALIDATION — bad strategy, out-of-bounds engine params, malformed
# / inverted dates, sma fast ≥ slow, and the date clamping to the
# ticker's own price range.
# 5.  CLEAN PRICE FETCH — bdi_code=2 preferred (DIR/REC rights rows at
# R$ 0,50 dropped), per-date dedupe (highest volume wins), fallback
# to the plain market filter when a ticker has no lote-padrão rows.
# 6.  PURE HELPERS — _sma_series (None until the window fills),
# _drawdown_series, _downsample_indices (first/last always kept).
# 7.  HTTP — meta (8 strategies, presets, range), run (buy_hold ok,
# validation error → 400 JSON, text/plain body → 400 — the v1.22
# CSRF rule).
# 8.  [v1.28.5] THE EXIT-RULE CONTRACT — the exit thresholds the fixed
# UI toggles are in the strategy catalog, and the pairing the Trade
# Log's audit line advertises is true BY CONSTRUCTION (every
# entrada has its saída; a leftover position is force-closed at the
# last close, reason "fim do período").
# 9.  [v1.28.1] THE TAB IS GONE — the Backtest TAB left the company
# page (the simulator moved to the Ferramentas page); the tab
# fragment 404s, the unknown-tab page redirects to the overview
# (the 302 folded in from the retired v1.25 page test), and the
# per-ticker endpoints the TOOL calls stay alive.
#
# Run:  python -m pytest tests/webui/test_backtest.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── the synthetic world ─────────────────────────────────────────────────────
# TWO series, each hand-computed:
#   PRICES (25 bars) — the ma_cross/stop study: prices rise 10→30 so
#   SMA(5) crosses above SMA(20) first at idx 19 (close 29); the crash
#   to 10 trips the 20% stop; recovery re-crosses; ends flat at 10.
#   BH_PRICES (10 bars) — the money math: buy 100 @10, end at 16 (+60%).
CLOSING = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
           25, 26, 27, 28, 29, 30, 10, 10, 10, 10]
PRICES = [("2026-01-%02d" % (i + 1), p) for i, p in enumerate(CLOSING)]
RANGE = ("2026-01-01", "2026-01-25")
DATES = {"start_date": "2026-01-01", "end_date": "2026-01-25"}

BH_CLOSING = [10, 10, 11, 12, 13, 14, 15, 5, 15, 16]
BH_PRICES = [("2026-01-%02d" % (i + 1), p) for i, p in enumerate(BH_CLOSING)]
BH_RANGE = ("2026-01-01", "2026-01-10")
BH_DATES = {"start_date": "2026-01-01", "end_date": "2026-01-10"}


def _mk(monkeypatch, prices, rng):
    s = BacktestService()
    monkeypatch.setattr(s, "_clean_prices", lambda t, f, e: list(prices))
    monkeypatch.setattr(s, "_price_range", lambda t: rng)
    return s


@pytest.fixture()
def svc(monkeypatch):
    """A service pinned to the 25-bar synthetic price world."""
    return _mk(monkeypatch, PRICES, RANGE)


@pytest.fixture()
def svc10(monkeypatch):
    """The 10-bar world (buy & hold gains — the money-math checks)."""
    return _mk(monkeypatch, BH_PRICES, BH_RANGE)


# ── 1. engine math (hand-computed) ──────────────────────────────────────────

def test_buy_hold_math(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold", initial_capital=1000))
    assert r["status"] == "ok"
    t = r["trades"][0]
    assert (t["shares"], t["entry_price"], t["exit_price"]) == (100, 10, 16)
    assert t["exit_reason"] == "end_of_period"
    assert r["performance"]["total_return_pct"] == 60.0
    assert r["performance"]["buy_hold_return_pct"] == 60.0
    assert r["performance"]["alpha_vs_buy_hold"] == 0.0


def test_fee_fits_inside_cash(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold",
                             initial_capital=1000, fee_brl=10))
    # int(1000/10)=100 shares would cost 1010 — the guard walks to 99
    assert r["trades"][0]["shares"] == 99
    # 99×16 − 10 = 1574 → +57,4%
    assert r["performance"]["total_return_pct"] == 57.4


def test_position_sizing_half(svc10):
    r = svc10.run("T", dict(BH_DATES, strategy="buy_hold",
                             initial_capital=1000, position_pct=50))
    # 50 shares @10 (cash 500) → 500 + 50×16 = 1300 → +30%
    assert r["performance"]["total_return_pct"] == 30.0


def test_ma_cross_stop_loss_path(svc):
    r = svc.run("T", dict(DATES, strategy="ma_cross", sma_fast=5, sma_slow=20,
                          initial_capital=1000, stop_loss_pct=20))
    trades = r["trades"]
    assert [(t["entry_price"], t["exit_price"], t["exit_reason"])
            for t in trades] == [(29, 10, "stop_loss"), (10, 10, "signal")]
    assert [t["return_pct"] for t in trades] == [-65.52, 0.0]
    assert r["performance"]["total_return_pct"] == -64.6
    # equity peaked at 1.034 (34 shares × 30) then fell to 354 → 65,76%
    assert r["performance"]["max_drawdown_pct"] == 65.76
    # every trade lost-or-zero → PF 0, win rate 0
    assert r["performance"]["profit_factor"] == 0.0
    assert r["performance"]["win_rate_pct"] == 0.0
    assert r["performance"]["avg_holding_days"] == 2.0
    # the trade markers ride the payload (the price chart reads them)
    assert r["curves"]["entries"] == [{"date": "2026-01-20", "price": 29},
                                      {"date": "2026-01-22", "price": 10}]
    assert [e["reason"] for e in r["curves"]["exits"]] == ["stop_loss", "signal"]
    # the underwater curve hangs BELOW zero (the static's convention)
    assert min(r["curves"]["drawdown"]) == -65.76


def test_max_holding_exit(svc):
    r = svc.run("T", dict(DATES, strategy="ma_cross", sma_fast=5, sma_slow=20,
                          initial_capital=1000, max_holding_days=1))
    assert all(t["exit_reason"] in ("max_holding", "signal",
                                    "end_of_period") for t in r["trades"])
    assert any(t["exit_reason"] == "max_holding" for t in r["trades"])


def test_buy_hold_ignores_stops_and_never_reenters(svc):
    r = svc.run("T", dict(DATES, strategy="buy_hold", initial_capital=1000,
                          stop_loss_pct=50, take_profit_pct=5,
                          max_holding_days=1))
    assert len(r["trades"]) == 1
    assert r["trades"][0]["exit_reason"] == "end_of_period"


# ── 2. signal evaluation ────────────────────────────────────────────────────

def test_signal_ok_step_scale_and_modes():
    from webui.services.backtest import BacktestService as S
    signal = {"pe": {"2026-01-05": 4.0, "2026-01-15": 9.0},
              "roe": {"2026-01-05": 0.25, "2026-01-15": 0.08}}
    conds = [
        {"key": "pe_max", "metric": "pe", "op": "<", "scale": 1.0},
        {"key": "roe_min", "metric": "roe", "op": ">", "scale": 0.01},
    ]
    th = {"pe_max": 5.0, "roe_min": 20.0}  # 20% form → 0.20 fraction
    # 2026-01-10: pe step = 4.0 (< 5 ✓), roe step = 0.25 (> 0.20 ✓) → AND ok
    assert S._signal_ok(conds, "2026-01-10", signal, th, "all") is True
    # 2026-01-20: pe = 9.0 (✗), roe = 0.08 (✗) → AND fails, OR fails
    assert S._signal_ok(conds, "2026-01-20", signal, th, "all") is False
    # OR mode: one leg holding is enough (composite exit semantics)
    th2 = {"pe_max": 1.0, "roe_min": 20.0}
    assert S._signal_ok(conds, "2026-01-20", signal, th2, "any") is False
    th3 = {"pe_max": 10.0, "roe_min": 50.0}   # pe 9 < 10 ✓, roe 8% < 50% ✗
    assert S._signal_ok(conds, "2026-01-20", signal, th3, "any") is True
    # before the first observation → no signal
    assert S._signal_ok(conds, "2026-01-01", signal, th, "all") is False


# ── 3. the fundamental path (patched signal precompute) ─────────────────────

_PE_SERIES = {"pe": {"2026-01-0%d" % d: (4.0 if d <= 6 else 9.0)
                     for d in range(1, 10)}}


def test_value_pe_entry_exit_and_max_holding(svc, monkeypatch):
    import skills.cvm.backtest.helpers as helpers
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: dict(_PE_SERIES))
    # pe < 5 from day 1; exit_on_signal pe > 8 fires on day 7
    r = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000,
                          exit_on_signal=True, pe_exit=8))
    trades = r["trades"]
    assert trades and trades[0]["entry_date"] == "2026-01-01"
    assert trades[0]["exit_date"] == "2026-01-07"
    assert trades[0]["exit_reason"] == "signal"
    # without exit_on_signal: max_holding (defaults 252 — capped by the
    # period end) → end_of_period with exit reason fallback
    r2 = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000,
                           max_holding_days=3))
    assert r2["trades"][0]["exit_reason"] == "max_holding"
    assert r2["trades"][0]["holding_days"] == 3


def test_value_pe_missing_metric_warns(svc, monkeypatch):
    import skills.cvm.backtest.helpers as helpers
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: {"pe": {}})
    r = svc.run("T", dict(DATES, strategy="value_pe", initial_capital=1000))
    assert r["status"] == "ok"
    assert r["performance"]["num_trades"] == 0
    assert any("P/L" in w and "sincronize" in w for w in r["warnings"])
    # the generic no-entry warning must NOT double up on the missing one
    assert len(r["warnings"]) == 1


# ── 4. validation ───────────────────────────────────────────────────────────

def test_validation_errors(svc):
    cases = [
        ({"strategy": "nope"}, "Estratégia inválida"),
        ({"strategy": "value_pe", "initial_capital": 10}, "initial_capital"),
        ({"strategy": "value_pe", "position_pct": 200}, "position_pct"),
        ({"strategy": "value_pe", "start_date": "13/01/2026"}, "Período inválido"),
        ({"strategy": "value_pe", "start_date": "2026-01-25",
          "end_date": "2026-01-01"}, "anterior à final"),
        ({"strategy": "ma_cross", "sma_fast": 300}, "Média rápida"),
        ({"strategy": "ma_cross", "sma_fast": 100, "sma_slow": 50},
         "menor que a lenta"),
        ({"strategy": "value_pe", "start_date": "2026-02-01",
          "end_date": "2026-03-01"}, "não cruza o histórico"),
    ]
    for body, frag in cases:
        r = svc.run("T", body)
        assert r.get("_error") and frag in r["_error"], (body, r)


def test_dates_clamp_to_range(svc):
    r = svc.run("T", {"strategy": "buy_hold", "initial_capital": 1000,
                      "start_date": "2015-01-01", "end_date": "2030-01-01"})
    assert r["status"] == "ok"
    assert r["period"]["start"] == "2026-01-01"
    assert r["period"]["end"] == "2026-01-25"


def test_no_prices_error(svc):
    svc._clean_prices = lambda t, f, e: [("2026-01-01", 10.0)]
    r = svc.run("T", dict(DATES, strategy="buy_hold"))
    assert "Sem preços suficientes" in r["_error"]


# ── 5. the clean price fetch ────────────────────────────────────────────────

def test_clean_prices_bdi_and_dedupe(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    rows = [
        # day 1: the real share + a DIR/REC right + a low-volume dupe
        ("2026-01-01", "T", 2, 10, 10.0, 1_000_000),
        ("2026-01-01", "T", 14, 10, 0.5, 25_000),
        ("2026-01-01", "T", 2, 10, 10.5, 500),     # dupe — loses on volume
        # day 2: only a rights row (the 0.5 trap)
        ("2026-01-02", "T", 2, 10, 11.0, 800_000),
        ("2026-01-02", "T", 96, 10, 0.5, 25_000),
    ]
    conn.executemany("INSERT INTO cotahist VALUES (?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    s = BacktestService()
    monkeypatch.setattr(s, "_cotahist_path", lambda: db)
    series = s._clean_prices("T", "2026-01-01", "2026-01-31")
    # one row per date, the rights rows dropped, the max-volume dupe won
    assert series == [("2026-01-01", 10.0), ("2026-01-02", 11.0)]


def test_clean_prices_fallback_without_bdi2(tmp_path, monkeypatch):
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    # a paper with ONLY odd bdi codes (BDR-ish) — the fallback keeps it
    conn.execute("INSERT INTO cotahist VALUES ('2026-01-01','T',82,10,3.0,10)")
    conn.commit()
    conn.close()
    s = BacktestService()
    monkeypatch.setattr(s, "_cotahist_path", lambda: db)
    assert s._clean_prices("T", "2026-01-01", "2026-01-31") == [("2026-01-01", 3.0)]


# ── 6. pure helpers ─────────────────────────────────────────────────────────

def test_sma_series():
    out = _sma_series([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2:] == [2.0, 3.0, 4.0]


def test_drawdown_series():
    # negatives — the classic underwater form (0 = at the peak)
    assert _drawdown_series([100, 120, 60, 90]) == [0.0, 0.0, -50.0, -25.0]


def test_downsample_indices():
    assert _downsample_indices(10, 100) == list(range(10))
    idx = _downsample_indices(2500, 1000)
    assert len(idx) <= 1001 and idx[0] == 0 and idx[-1] == 2499
    assert idx == sorted(idx)


# ── 7. HTTP surface ─────────────────────────────────────────────────────────

@pytest.fixture()
def backtest_client(tmp_path, monkeypatch):
    # [v1.28.12] HERMETIC — external review proved the old fixture's
    # hole: it pointed memory_root at REPO/"memory_db" (the REAL synced
    # DBs — read-only), so on a fresh clone with no cotahist.db the
    # meta endpoint degraded to the "_error" payload and test_http_meta
    # died at KeyError: 'status' (60 failed / 175 errors at collection
    # was the sibling disease). Now the fixture SYNTHESIZES its own
    # cotahist.db (the BH_PRICES world — same dates, market_type 10,
    # bdi 2) and _cotahist_path points at it: no real DB, no live sync,
    # runs green on any clone.
    import sqlite3
    db = tmp_path / "cotahist.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE cotahist (refdate TEXT, symbol TEXT, "
                 "bdi_code INT, market_type INT, close REAL, volume REAL)")
    conn.executemany(
        "INSERT INTO cotahist VALUES (?, 'PETR4', 2, 10, ?, 1000)",
        [(d, p) for d, p in BH_PRICES])
    conn.commit()
    conn.close()
    monkeypatch.setattr(BacktestService, "_cotahist_path", lambda self: db)
    monkeypatch.setattr(BacktestService, "_clean_prices",
                        lambda self, t, f, e: list(BH_PRICES))
    monkeypatch.setattr(BacktestService, "_price_range",
                        lambda self, t: BH_RANGE)
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_meta(backtest_client):
    r = backtest_client.get("/api/webui/company/PETR4/backtest/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    names = [s["name"] for s in body["strategies"]]
    assert names == list(STRATEGY_SPECS)            # all 8, in order
    pe = body["strategies"][0]
    assert pe["entry"][0]["key"] == "pe_max" and pe["entry"][0]["default"] == 5.0
    assert [p["label"] for p in body["presets"]] == ["1A", "3A", "5A", "10A", "Máximo"]
    assert body["range"]["first"] <= body["defaults"]["start_date"]


def test_http_run_ok_and_errors(backtest_client):
    r = backtest_client.post("/api/webui/company/PETR4/backtest/run",
                    json=dict(BH_DATES, strategy="buy_hold", initial_capital=1000))
    assert r.status_code == 200
    assert r.json()["performance"]["total_return_pct"] == 60.0
    # validation error → 400 + JSON (never a plain-text 500)
    r2 = backtest_client.post("/api/webui/company/PETR4/backtest/run",
                     json={"strategy": "nope"})
    assert r2.status_code == 400
    assert "Estratégia inválida" in r2.json()["_error"]
    # the v1.22 CSRF rule: text/plain must not parse
    r3 = backtest_client.post("/api/webui/company/PETR4/backtest/run",
                     content='{"strategy":"buy_hold"}',
                     headers={"Content-Type": "text/plain"})
    assert r3.status_code == 400
    assert "JSON" in r3.json()["_error"]


# ── 8. [v1.28.5] the exit-rule contract + the pairing audit ─────────────────

# The flat world — 25 bars at R$ 10,00: any entry condition fires, no
# stop/max-holding interferes, and the last bar closes every position
# (the pairing audit's clean stage).
FLAT_PRICES = [(f"2026-01-{d:02d}", 10.0) for d in range(1, 26)]
FLAT_RANGE = ("2026-01-01", "2026-01-25")


def test_bt_meta_carries_exit_conditions():
    """The exit thresholds the fixed UI toggles below the checkbox are
    in the strategy catalog — labeled, bounded, defaulted (they were
    always in the payload; the form just drew them above the toggle).
    Asserted on STRATEGY_SPECS (the catalog meta() serves verbatim)
    so the test stays DB-free."""
    from webui.services.backtest import STRATEGY_SPECS
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["key"] == "pe_exit"
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["label"] == "Sair se P/L acima de"
    assert STRATEGY_SPECS["value_pe"]["exit"][0]["default"] == 10.0
    assert STRATEGY_SPECS["composite"]["exit"][0]["key"] == "pe_exit"
    assert len(STRATEGY_SPECS["composite"]["exit"]) == 2
    # technical/buy_hold carry no exit conditions — the toggle itself
    # hides for those kinds (the UI's hasExitConds gate).
    assert STRATEGY_SPECS["ma_cross"]["exit"] == []
    assert STRATEGY_SPECS["buy_hold"]["exit"] == []


def test_bt_every_entry_has_its_exit(monkeypatch):
    """[v1.28.5] The pairing audit: the trade log's entradas/saídas
    counts match BY CONSTRUCTION — a trade is only booked when a
    position CLOSES, and a position still open at the last bar is
    force-closed there (reason end_of_period). A buy at bar 0 with no
    exit rule and no max-holding must end as exactly one paired trade.
    """
    from skills.cvm.backtest import helpers
    s = _mk(monkeypatch, FLAT_PRICES, FLAT_RANGE)
    # hermetic signals: pe 4.0 every bar → the entry condition (pe < 5)
    # fires on bar 0 regardless of any DB state
    monkeypatch.setattr(helpers, "_precompute_signals",
                        lambda t, f, e, m: {"pe": {d: 4.0
                                                   for d, _ in FLAT_PRICES}})
    r = s.run("PETR4", {
        "strategy": "value_pe", "start_date": "2026-01-01",
        "end_date": "2026-01-25", "initial_capital": 10000.0,
        "position_pct": 100.0, "max_holding_days": 0,
        "stop_loss_pct": 0.0, "take_profit_pct": 0.0, "fee_brl": 0.0,
        "exit_on_signal": False, "thresholds": {"pe_max": 5.0},
    })
    assert r.get("status") == "ok", r
    trades = r["trades"]
    assert trades, "the entry must fire (pe < 5 every bar)"
    assert len(trades) == 1
    t = trades[0]
    # one entrada, one saída — same shares, exit at the LAST bar
    assert t["entry_date"] == "2026-01-01"
    assert t["exit_date"] == "2026-01-25"
    assert t["exit_reason"] == "end_of_period"
    assert t["shares"] > 0
    assert t["entry_price"] == pytest.approx(10.0)
    assert t["exit_price"] == pytest.approx(10.0)


def test_bt_exit_on_signal_paired_trades(monkeypatch):
    """With exit_on_signal + the exit thresholds, entries and exits
    alternate — every trade closed by the signal, none left open."""
    s = _mk(monkeypatch, FLAT_PRICES, FLAT_RANGE)
    from skills.cvm.backtest import helpers

    def _signals(ticker, start, end, metrics):
        # pe 4.0 (entry) on even days, 12.0 (exit) on odd days
        days = [f"2026-01-{d:02d}" for d in range(1, 26)]
        return {"pe": {d: (4.0 if i % 2 == 0 else 12.0)
                       for i, d in enumerate(days)}}

    monkeypatch.setattr(helpers, "_precompute_signals", _signals)
    r = s.run("PETR4", {
        "strategy": "value_pe", "start_date": "2026-01-01",
        "end_date": "2026-01-25", "initial_capital": 10000.0,
        "position_pct": 100.0, "max_holding_days": 0,
        "stop_loss_pct": 0.0, "take_profit_pct": 0.0, "fee_brl": 0.0,
        "exit_on_signal": True,
        "thresholds": {"pe_max": 5.0, "pe_exit": 10.0},
    })
    assert r.get("status") == "ok", r
    trades = r["trades"]
    assert len(trades) >= 2
    # every trade closed by the reversal signal — except a position
    # still open on the LAST bar, which the engine force-closes there
    # (end_of_period; entry and exit share the last session's date)
    reasons = {t["exit_reason"] for t in trades}
    assert reasons <= {"signal", "end_of_period"}
    assert reasons == {"signal", "end_of_period"}
    assert trades[-1]["exit_reason"] == "end_of_period"
    assert trades[-1]["exit_date"] == "2026-01-25"
    assert all(t["entry_date"] <= t["exit_date"] for t in trades)
    # entry(i+1) comes at/after exit(i) — a buy only exists flat
    for a, b in zip(trades, trades[1:]):
        assert a["exit_date"] <= b["entry_date"]


# ── 9. [v1.28.1] the tab is gone (the tool stays) ────────────────────────────

@pytest.fixture()
def page_client(sector_root):
    """The company-page backtest_client — the sector-seeded root (the v1.28.1
    recipe); no engine patches, the page degrades alone."""
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_company_page_lost_the_backtest_tab(page_client):
    r = page_client.get("/webui/company/PETR4")
    assert r.status_code == 200
    assert "tab/backtest" not in r.text
    frag = page_client.get("/api/webui/company/PETR4/tab/backtest")
    assert frag.status_code == 404
    # the unknown-tab PAGE redirects to the overview (folded in from the
    # retired v1.25 test_http_tab_and_page)
    r2 = page_client.get("/webui/company/PETR4/backtest",
                         follow_redirects=False)
    assert r2.status_code == 302
    # the per-ticker endpoints the TOOL calls stay alive
    meta = page_client.get("/api/webui/company/PETR4/backtest/meta")
    assert meta.status_code == 200

