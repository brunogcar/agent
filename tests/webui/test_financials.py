"""tests/webui/test_financials.py — the financials payload-cache area
(the company page's Fundamentos engine caching).

The v1.26.1 cache foundation + its [v1.28.6/v1.28.7] generation stamps:

  1. THE PAYLOAD CACHE — overview()/statements() store their payload in
     _cache.webui_payloads keyed by the composite fingerprint; a second
     call is a HIT (no rebuild, ⚡ cache_note added), a fingerprint
     change is a MISS (rebuild), no fingerprint → cache skipped
     entirely. The foundation for the future comparador.
  2. webui_fingerprint — the DFP+ITR × COTAHIST composite (embeds
     MAX(data_fim_exerc), the trimester reference the user asked for)
     and the [v1.26.1 fix] dividends-side fingerprint (B3 cash_dividends
     + DDM dividends max dates — the latent proventos-table bug).
  3. THE GENERATION STAMPS ([v1.28.6 fix 1] + [v1.28.7]) — the payload
     tag (gen2 → gen3) and the engine-cache tag (_ENGINE_GEN) that ride
     every fingerprint: code upgrades invalidate caches too (the stale
     all-'—' Visão Geral fix).

Run:  python -m pytest tests/webui/test_financials.py -v
"""
from __future__ import annotations

import sqlite3

from tests.webui.conftest import REPO  # noqa: F401
from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA  # noqa: E402
from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA  # noqa: E402


# ── 1. the payload cache ─────────────────────────────────────────────────────

def test_fin_overview_payload_cache_roundtrip(tmp_path, monkeypatch):
    """Build once → hit forever (same fingerprint); new fingerprint →
    rebuild. The hit carries the ⚡ cache_note; the fresh build doesn't."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok",
                "ttm": {"metrics": {"receita_liquida": 42.0}}}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))

    svc = FinancialsService()
    r1 = svc.overview("PETR4")
    assert calls["n"] == 1
    assert "cache_note" not in r1          # fresh build — no note

    r2 = svc.overview("PETR4")
    assert calls["n"] == 1                 # HIT — no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["ttm"]["metrics"]["receita_liquida"] == 42.0  # payload intact

    # fingerprint changed (new filing/quote synced) → miss → rebuild
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r3 = svc.overview("PETR4")
    assert calls["n"] == 2
    assert "cache_note" not in r3

    # another ticker never collides with PETR4's row
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc.overview("VALE3")
    assert calls["n"] == 3


def test_fin_overview_no_fingerprint_skips_cache(tmp_path, monkeypatch):
    """Fingerprint unresolvable (no DFP/ITR/cotahist at all) → the cache
    is skipped entirely: every call builds, nothing crashes."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = FinancialsService()
    svc.overview("PETR4")
    svc.overview("PETR4")
    assert calls["n"] == 2                 # never cached


def test_fin_statements_payload_cache(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, period, n):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "period_type": period,
                "labels": ["2024", "2025"], "dates": ["2024-12-31",
                                                      "2025-12-31"],
                "statements": {"BPA": {"rows": []}}}

    monkeypatch.setattr(FinancialsService, "_build_statements", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    r1 = svc.statements("PETR4", period="annual")
    r2 = svc.statements("PETR4", period="annual")
    assert calls["n"] == 1                 # second call = HIT
    assert r2["labels"] == r1["labels"]
    assert "cache_note" not in r2          # statements: fast, no note
    # different period → different key → separate build
    svc.statements("PETR4", period="quarterly")
    assert calls["n"] == 2


# ── 2. the composite fingerprints ────────────────────────────────────────────

def test_webui_fingerprint_composite(tmp_path, monkeypatch):
    """DFP side missing → COTAHIST side still identifies the data (and
    vice-versa); the string embeds the quote fingerprint so a new sync
    invalidates. TTL-cached in memory (second call same result).

    [v1.28.9] The fake DB now seeds the REAL cotahist schema (table
    ``cotahist``, columns ``symbol``/``refdate``) — this test used to
    create a ``daily_prices`` table that never existed in production
    (the sync engine's schema), which is exactly how the broken
    daily_prices fingerprint query in _cache.py looked green while the
    production quotes side of every composite fingerprint was dead."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    b3.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("CREATE TABLE cotahist (symbol TEXT, refdate TEXT)")
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-20')")
    c.commit()
    c.close()

    from data_sources import _cache as _dc
    _dc._fp_cache.clear()
    fp = _dc.webui_fingerprint("PETR4")
    # [v1.28.6 fix 1] the composite now embeds the payload CODE
    # GENERATION tag ("gen2|…") — code upgrades invalidate too.
    assert fp is not None and "cot:" in fp
    assert fp.startswith("gen")
    assert "2026-11-20" in fp
    # a new quote date changes the composite (cache invalidation)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-21')")
    c.commit()
    c.close()
    _dc._fp_cache.clear()                  # (TTL bypass — deterministic)
    assert _dc.webui_fingerprint("PETR4") != fp


def test_dividends_fingerprint_fixed(tmp_path, monkeypatch):
    """[the latent bug] _get_dividends_fingerprint used to query a
    `proventos` table on the B3 catalog (it only exists on DDM) — always
    None, the dividends engine cache was never valid. Now it combines
    B3 cash_dividends + DDM dividends max dates."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    c.execute("INSERT INTO cash_dividends (ticker, label, isin_code, "
              "approved_on, last_date_prior, rate) VALUES "
              "('PETR4', 'DIVIDENDO', 'BRPETRACNPR6', '2025-01-15', "
              "'2025-02-01', 1.0)")
    c.commit()
    c.close()
    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    d.execute("INSERT INTO dividends (ticker, tipo, value, record_date, "
              "ex_date, payment_date) VALUES "
              "('PETR4', 'Dividendo', 2.0, '2026-01-10', '2026-01-15', "
              "'2026-02-01')")
    d.commit()
    d.close()

    from data_sources import _cache as _dc
    fp = _dc._get_dividends_fingerprint("PETR4")
    assert fp is not None
    assert "b3:" in fp and "ddm:" in fp
    assert "2026-02-01" in fp             # DDM side must invalidate too


# ── 3. [v1.28.6 fix 1 + v1.28.7] the generation stamps ───────────────────────

def test_payload_cache_generation_stamp():
    """The webui fingerprint now embeds a CODE GENERATION tag — an old
    cached payload (pre-fix, fingerprint without the tag) can never
    match the new one, so every overview rebuilds once after the
    upgrade (the stale all-'—' Visão Geral fix).

    [v1.28.7] Both generations bumped: the payload tag (gen2 → gen3) and
    the NEW engine-cache tag (_ENGINE_GEN) that rides every per-engine
    fingerprint — the DFC-scope/DRE-stems/shares-fallback round changes
    what both caches compute.

    [v2.0.2] The payload tag moved again (gen3 → gen4): every range
    label gained the VERDICT suffix ("0,20 < X ≤ 0,30 — Bom") + the
    margins ladder joined the chips — every cached chip row is stale
    by shape. The engine tag stays g2 (the ENGINE computations did
    not change)."""
    from data_sources import _cache as dc
    assert dc._PAYLOAD_GEN == "gen5"
    assert dc._ENGINE_GEN == "g3"
    assert dc.webui_fingerprint.__doc__ is not None
    assert "GENERATION" in dc.webui_fingerprint.__doc__
    # the engine tag prefixes every fingerprint the cache writes/compares
    src = (REPO / "data_sources" / "_cache.py").read_text(encoding="utf-8")
    assert 'return f"{_ENGINE_GEN}|{fp}"' in src


# ── [v2.0.14] the two Red Flags subtabs (the user's asks) ───────────────────

def test_red_flags_subtabs_registered_and_routed():
    """[v2.0.14] The user's asks: "lets split Red Flags Contábeis into new
    sub tab" (financeiro) + "possibly create a valuation red flag subtab
    as well". Both subtabs registered in nav (the deep-link slug
    resolves), both adapters dispatchable, both templates carrying the
    pane."""
    from webui.nav import company_sub_from_slug

    # nav: the deep links resolve to the red_flags sub on both tabs
    fin = company_sub_from_slug("financials", "red-flags")
    assert fin and fin["id"] == "red_flags" and fin["label"] == "Red Flags"
    val = company_sub_from_slug("valuation", "red-flags")
    assert val and val["id"] == "red_flags"

    # the adapters: both keys dispatch (the registry's own gate)
    from webui.adapters import adapter_keys
    assert "financials:red_flags" in adapter_keys()
    assert "valuation:red_flags" in adapter_keys()

    # the templates carry the panes + the nav buttons
    fin_tpl = (REPO / "webui" / "templates" / "partials" /
               "tab_financials.html").read_text(encoding="utf-8")
    assert 'id="tab-fin-red-flags"' in fin_tpl
    assert "/financeiro/red-flags" in fin_tpl
    val_tpl = (REPO / "webui" / "templates" / "partials" /
               "tab_valuation.html").read_text(encoding="utf-8")
    assert 'id="tab-val-red-flags"' in val_tpl
    assert "/valuation/red-flags" in val_tpl

    # the client loads the financeiro pane through the generic endpoint
    app_js = (REPO / "webui" / "static" / "js" / "app.js").read_text(
        encoding="utf-8")
    assert "/sections/financials:red_flags" in app_js


def test_financials_red_flags_view_full_detail_and_explanations(tmp_path,
                                                                 monkeypatch):
    """[v2.0.14] The financeiro Red Flags subtab: FULL untruncated detail
    (the Visão Geral's compact box clips at 220 chars), the per-check
    explanation column ("explain eventual warnings" — the user's ask),
    and the KPI trio counts the checks."""
    import webui.services.financials as fm
    # a hand-built check payload with a LONG divergence detail
    long_detail = "DRE 2025-12-31: " + ("x" * 400)
    rows = [
        ["BPA: 1 = 1.01 + 1.02", "✓ OK", "—"],
        ["DRE: 3.03 = 3.01 − 3.02", "⚠ Divergência", long_detail],
        ["FCO: tendência 3 anos (não-declínio)", "⚠ Divergência",
         "FCO caiu 3 anos consecutivos: 1 → 2 → 3."],
    ]
    monkeypatch.setattr(
        fm.FinancialsService, "_red_flags",
        staticmethod(lambda ticker, annual, full_detail=False: {
            "rows": rows, "has_warnings": True}))

    out = fm.FinancialsService().red_flags_view("PETR4")
    assert out["status"] == "ok"
    by_label = {k["label"]: k for k in out["kpis"]}
    assert by_label["Verificações"]["value"] == "3"
    assert by_label["Com atenção"]["value"] == "2"
    assert by_label["OK"]["value"] == "1"
    main = out["sections"][0]
    assert main["type"] == "table"
    # FULL detail — the 400-char divergence rides UNTRUNCATED
    dre = next(r for r in main["rows"] if "DRE" in str(r[0]))
    detail = dre[2]
    detail_text = detail["text"] if isinstance(detail, dict) else detail
    assert len(str(detail_text)) > 400
    # the per-check explanation rides the row tooltips + the collapsed
    # explanations table ("explain eventual warnings")
    assert isinstance(dre[0], dict) and dre[0]["tooltip"]
    expl = out["sections"][1]
    assert expl["collapsed"] is True
    assert any("FCO" in str(r[0]) for r in expl["rows"])
    assert all(len(r) == 3 for r in expl["rows"])


def test_valuation_red_flags_view_reads_the_ratios(tmp_path, monkeypatch):
    """[v2.0.14] The valuation Red Flags subtab (the user's ask): the
    valuation/risk reads over the ratios dict — each row carries the
    check, the chipped Leitura (the family ladder where one reads the
    value), the ✓/⚠/— status and the explanation. A healthy PETR4-style
    book reads all-OK; the chip contract rides the Leitura cell."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _fake_ratios(self, ticker):
        return {
            "lpa": 13.40, "p_l": 2.88, "p_vpa": 0.66, "ev_ebitda": 2.57,
            "divida_liquida_ebitda": 0.5, "interest_coverage": 22.7,
            "liquidez_corrente": 1.7, "altman_z": 3.5, "roe": 0.2294,
            "net_margin": 0.2123, "dpa": 3.0, "revenue_growth_1y": 0.05,
            "fcf": 50000.0, "dcf_margin_of_safety": 0.31,
        }

    monkeypatch.setattr(ValuationService, "_ratios", _fake_ratios)
    # the payload cache would serve the first build forever — skip it
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    assert out["status"] == "ok"
    rows = out["sections"][0]["rows"]
    by_check = {r[0]: r for r in rows}
    # a healthy book: no ⚠ anywhere, every read has a value
    assert not any(str(r[2]).startswith("⚠") for r in rows), \
        [r[0] for r in rows if str(r[2]).startswith("⚠")]
    pl = by_check["P/L"]
    assert pl[2] == "✓ OK"
    assert isinstance(pl[1], dict) and pl[1]["chip"]["range"]  # chipped
    mos = by_check["Preço vs valor intrínseco (DCF)"]
    assert mos[2] == "✓ OK"
    # the distressed book: flip the inputs, the ⚠s read
    def _bad_ratios(self, ticker):
        r = _fake_ratios(self, ticker)
        r.update({"lpa": -1.5, "p_vpa": -0.4, "ev_ebitda": -3.2,
                  "divida_liquida_ebitda": 4.1, "interest_coverage": 1.2,
                  "liquidez_corrente": 0.8, "altman_z": 1.2, "roe": -0.05,
                  "net_margin": -0.1, "dpa": 3.0,
                  "revenue_growth_1y": -0.02, "fcf": -1000.0,
                  "dcf_margin_of_safety": -0.2})
        return r
    monkeypatch.setattr(ValuationService, "_ratios", _bad_ratios)
    out2 = svc.red_flags("PETR4")
    rows2 = out2["sections"][0]["rows"]
    warned = [str(r[0]) for r in rows2 if str(r[2]).startswith("⚠")]
    assert len(warned) >= 8, warned
    # the P/L with a negative LPA reads the honest "sem sentido" (NM)
    pl2 = next(r for r in rows2 if r[0] == "P/L")
    assert pl2[2] == "— Sem sentido"
    assert pl2[1] == "—"
    by_label2 = {k["label"]: k for k in out2["kpis"]}
    assert int(by_label2["Com atenção"]["value"]) >= 8


def test_v2017_valuation_red_flags_cache_namespace_bumped(tmp_path,
                                                          monkeypatch):
    """[v2.0.17] openai 3 — the v2.0.16 round changed the payload's SHAPE
    (the fourth "Sem dado" KPI + the Altman Z score without "×") but
    kept the _v1 cache namespace: a daily user with an UNCHANGED
    CVM/quote fingerprint kept serving the old three-card payload
    after upgrading (the fingerprint tracks source data, not code).
    A pre-existing older entry must NOT satisfy the new namespace's
    request — the namespace bumps with the payload's shape, never with
    its readers. [v2.1.3] bumped v2 → v3 (the Red Flags tri-state round:
    ℹ statuses + the DFC row + the BPP relabel)."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()
    # a fixed fingerprint: v1 and v2 rows share it
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: "fp-v2017"))
    # the builder: a minimal fresh shape (the 4-KPI read)
    monkeypatch.setattr(
        ValuationService, "_build_red_flags",
        staticmethod(lambda tk: {"ticker": tk, "status": "ok",
                                 "kpis": [{"label": "Verificações",
                                           "value": "14"}],
                                 "sections": []}))
    # a fake webui_payloads store seeded with a STALE v1 row
    store: dict = {("valuation_red_flags_v2", "PETR4"): {
        "ticker": "PETR4", "status": "ok",
        "kpis": [{"label": "Verificações", "value": "3-cartas-antigas"}],
        "sections": []}}
    reads: list = []
    writes: list = []

    def _fake_get(namespace, key, fingerprint):
        reads.append(namespace)
        row = store.get((namespace, key))
        if row is None:
            return None
        return dict(row, _cached_at="2026-12-01T00:00:00")

    def _fake_set(namespace, key, fingerprint, payload):
        writes.append(namespace)
        store[(namespace, key)] = dict(payload)
        return "2026-12-02T00:00:00"

    import data_sources._cache as _dc
    monkeypatch.setattr(_dc, "get_webui_payload", _fake_get)
    monkeypatch.setattr(_dc, "set_webui_payload", _fake_set)

    out = svc.red_flags("PETR4")
    # the read probed the CURRENT namespace (NOT the stale v2 row)
    # [v2.1.5] bumped v3 → v4 (the negative-denominator round: the
    # Cotação row + the dead-branch fixes below changed the shape).
    assert reads == ["valuation_red_flags_v4"]
    assert out["kpis"][0]["value"] == "14"      # the fresh build served
    assert "3-cartas-antigas" not in str(out)
    # the write stored under the current namespace (never back into v2)
    assert writes == ["valuation_red_flags_v4"]
    assert ("valuation_red_flags_v2", "PETR4") in store  # the old ns untouched
    # a second call now READS the stored v2 payload (no second write)
    reads.clear(); writes.clear()
    out2 = svc.red_flags("PETR4")
    assert reads == ["valuation_red_flags_v4"]
    assert not writes
    assert out2["kpis"][0]["value"] == "14"


# ── [v2.0.15] the Red Flags PRESENTATION round: the structured detail
# cells (per-year lines + the computed analysis), the DRE both-sign-
# conventions check, the _RF_EXPLAIN coverage and the zero-ratio read ──

def test_v2015_dre_check_understands_both_sign_conventions():
    """[v2.0.15] The user's PETR4 case: filers that report the cost
    line (3.02) NEGATIVE close EXACTLY under 3.03 = 3.01 + 3.02 (the
    signed-deduction convention) — the old classic-only check flagged a
    stable 64-69% "divergence" on every year of a consistent statement.
    The check warns only when NEITHER convention closes."""
    from skills.cvm.financials.validation import validate_statement_consistency
    signed = [{"data_fim_exerc": f"{y}-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 497_549_000_000.0},
        "3.02": {"label": "c", "valor_brl": -260_551_000_000.0},
        "3.03": {"label": "g", "valor_brl": 236_998_000_000.0},
    }} for y in (2021, 2022, 2023, 2024, 2025)]
    assert validate_statement_consistency(signed, "dre") == []
    # a genuine divergence (neither convention closes) still warns
    bad = [{"data_fim_exerc": "2025-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 100.0},
        "3.02": {"label": "c", "valor_brl": 20.0},
        "3.03": {"label": "g", "valor_brl": 50.0},
    }}]
    w = validate_statement_consistency(bad, "dre")
    assert len(w) == 1 and "37,5% de divergência" in w[0]


def test_v2017_validation_warnings_are_pt_br(monkeypatch):
    """[v2.0.17] mistral H-S1 — the warning strings ride the Red Flags
    financeiro subtab's Detalhe column VERBATIM, and the app's
    non-negotiable is PT-BR on every user-facing surface: the old
    strings mixed EN copy ("diverges from … % off") with the PT-BR
    signed-convention suffix in ONE sentence. The numbers read PT-BR
    too (dot thousands, comma decimals — "497.549.000.000", not the
    EN "497,549,000,000")."""
    from skills.cvm.financials.validation import validate_statement_consistency
    # DRE with EN-formatted-scale numbers and NEITHER convention closing
    bad = [{"data_fim_exerc": "2024-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 497_549_000_000.0},
        "3.02": {"label": "c", "valor_brl": 260_551_000_000.0},
        "3.03": {"label": "g", "valor_brl": 50_000_000_000.0},
    }}]
    w = validate_statement_consistency(bad, "dre")
    assert len(w) == 1
    msg = w[0]
    assert "diverge de" in msg
    assert "diverges" not in msg and "% off" not in msg
    # the numbers read PT-BR (dot thousands), not EN commas
    assert "497.549.000.000" in msg
    assert "497,549,000,000" not in msg
    assert "% de divergência" in msg
    # the negative-cost suffix reads the same PT-BR format
    signed_bad = [{"data_fim_exerc": "2024-12-31", "accounts": {
        "3.01": {"label": "r", "valor_brl": 100.0},
        "3.02": {"label": "c", "valor_brl": -20.0},
        "3.03": {"label": "g", "valor_brl": 50.0},
    }}]
    w2 = validate_statement_consistency(signed_bad, "dre")
    assert len(w2) == 1
    assert "convenção com sinal" in w2[0]
    assert "% de divergência" in w2[0]
    assert "% off" not in w2[0]
    # the unknown-type refusal speaks PT-BR too
    w3 = validate_statement_consistency(bad, "xyz")
    assert len(w3) == 1
    assert "desconhecido" in w3[0] and "Suportados" in w3[0]
    assert "Unknown" not in w3[0]


def test_v2015_red_flags_view_detail_lines_and_analysis(tmp_path,
                                                         monkeypatch):
    """[v2.0.15] The Red Flags subtab's presentation rework (the
    user's asks: ✓/⚠ colored, no single-line horizontal scroll, the
    Divergência DETAIL expanded): every check's detail cell now carries
    per-year LINES + a computed ANALYSIS paragraph; the DRE builder
    diagnoses the sign convention; the fallback keeps the full text."""
    import webui.services.financials as fm
    from webui.services.financials import FinancialsService as FS

    dre = {"status": "ok", "periods": [
        {"data_fim_exerc": f"{y}-12-31", "accounts": {
            "3.01": {"label": "r", "valor_brl": 100.0},
            "3.02": {"label": "c", "valor_brl": -40.0},
            "3.03": {"label": "g", "valor_brl": 60.0},
        }} for y in (2023, 2024, 2025)]}
    rows = [
        ["BPA: 1 = 1.01 + 1.02", "✓ OK", "—"],
        ["DRE: 3.03 = 3.01 − 3.02", "✓ OK", "—"],
        ["FCO: tendência 3 anos (não-declínio)", "⚠ Divergência",
         "FCO caiu 3 anos consecutivos: 1 → 2 → 3."],
    ]
    monkeypatch.setattr(
        FS, "_red_flags",
        staticmethod(lambda ticker, annual, full_detail=False: {
            "rows": rows, "has_warnings": True,
            "keyed": {"DRE": dre}}))
    monkeypatch.setattr(FS, "_fingerprint", staticmethod(lambda tk: None))
    # [v2.1.0] determinism — the FCO/ROE analysis builders read the REAL
    # annual walk (skills.cvm...annual), so a machine with synced DFPs
    # (the user's) builds a real FCO analysis and the fallback below never
    # runs. The fallback contract needs a machine with NO annual periods:
    # patch the fetch (same shape the v2.0.16 twin below already pins).
    monkeypatch.setattr(
        "skills.cvm.financials.modes.annual.annual",
        lambda **kw: {"status": "ok", "periods": []})
    out = FS().red_flags_view("PETR4")
    main = out["sections"][0]
    assert main["columns"][2] == "Detalhe e análise"
    # the DRE row (signed COGS closing exactly): per-year LINES + the
    # convention analysis (not the 2.0.14 single-string column)
    dre_row = next(r for r in main["rows"] if "DRE" in str(r[0]))
    cell = dre_row[2]
    assert isinstance(cell, dict) and len(cell["lines"]) == 3
    assert all("3.01 =" in ln for ln in cell["lines"])
    assert "NEGATIVO" in cell["analysis"] and "3.01 + 3.02" in cell["analysis"]
    # a divergent row without a keyed statement falls back to the FULL
    # text as a wrapped detail cell
    fco_row = next(r for r in main["rows"] if "FCO" in str(r[0]))
    assert fco_row[2] == {"text": "FCO caiu 3 anos consecutivos: 1 → 2 → 3.",
                          "tooltip": fco_row[2]["tooltip"]}


def test_v2015_rf_explain_covers_every_emitted_check(tmp_path,
                                                      monkeypatch):
    """[v2.0.15] deepseek 5 — the explanations map can never lag the
    engine: every check label the real rows carry must have an
    _RF_EXPLAIN entry (a new check name without an explanation cell
    renders a blank row).

    [v2.0.16] mistral G-B1 — the v2.0.15 twin called the REAL fetcher:
    on any machine without memory_db/cvm/dfp.db (a clean clone, CI, or
    the app before its first CVM sync) the build hits the unavailable
    fallback whose placeholder row's label is "—" — the test then
    failed deterministically while its own docstring promised the
    fallback was tolerated. The unavailable placeholder is now skipped
    (its "—" is not a check label); every REAL check label — the
    engine's emitted names AND every label the analysis builders key
    on — is asserted covered, DB or no DB."""
    from webui.services.financials import FinancialsService as FS
    # The REAL rows from the local DFP (or the unavailable fallback —
    # tolerated). The labels the builders key on are asserted TOO, so
    # the guarantee holds even without the DB.
    monkeypatch.setattr(FS, "_fingerprint", staticmethod(lambda tk: None))
    out = FS().red_flags_view("PETR4")
    explain_labels = {lbl for lbl, _w, _y in FS._RF_EXPLAIN}
    emitted = []
    for r in out["sections"][0]["rows"]:
        lbl = r[0]["text"] if isinstance(r[0], dict) else r[0]
        if lbl == "—":
            continue    # the unavailable placeholder — not a check
        emitted.append(lbl)
    # the analysis builders' keys are part of the emitted contract
    for lbl in ("DRE: 3.03 = 3.01 − 3.02", "BPA: 1 = 1.01 + 1.02",
                "BPP: 2 = 2.01 + 2.02 + PL (2.03|2.08)",
                "DVA: 7.08 = Σ(7.08.01-04)",
                "DFC: 6.05 = 6.01 + 6.02 + 6.03 (+ 6.04)",
                "ROE: PL positivo (3 últimos anos)",
                "FCO: tendência 3 anos (não-declínio)"):
        if lbl not in emitted:
            emitted.append(lbl)
    missing = [l for l in emitted if l not in explain_labels]
    assert not missing, f"checks without explanation: {missing}"


def test_v2015_valuation_zero_ratio_is_a_value_not_a_gap(tmp_path,
                                                         monkeypatch):
    """[v2.0.15] openai 5 — a ZERO current ratio (zero current assets —
    the worst liquidity) is a VALUE: the old `or` fallback twin read
    0.0 as missing and rendered "— Sem dado" instead of the ⚠ warning.
    Same for a genuine zero net margin."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _zero_ratios(self, ticker):
        return {"liquidez_corrente": 0.0, "net_margin": 0.0}

    monkeypatch.setattr(ValuationService, "_ratios", _zero_ratios)
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    by_check = {r[0]: r for r in out["sections"][0]["rows"]}
    liq = by_check["Liquidez corrente"]
    assert liq[2] == "⚠ Atenção"          # 0.0 < 1.0 — the warning fires
    nm = by_check["Margem líquida"]
    assert nm[2] == "✓ OK"               # 0.0 is NOT negative — OK reads


def test_v2016_valuation_red_flags_kpis_sum_and_altman_wears_no_times(
        tmp_path, monkeypatch):
    """[v2.0.16] mistral F-O2 + F-O3 (carried from Round F): the KPI
    trio did not sum (— Sem dado/— Sem sentido rows left Com atenção +
    OK short of Verificações); the fourth "Sem dado" card completes the
    read. And the Altman Z is a SCORE, not a multiple — it never wore
    the "×" suffix."""
    from webui.services.valuation import ValuationService

    svc = ValuationService()

    def _mixed_ratios(self, ticker):
        return {"lpa": -1.5, "p_l": 2.0, "liquidez_corrente": 1.7,
                "altman_z": 1.5}

    monkeypatch.setattr(ValuationService, "_ratios", _mixed_ratios)
    monkeypatch.setattr(ValuationService, "_fingerprint",
                        staticmethod(lambda tk: None))
    out = svc.red_flags("PETR4")
    by_label = {k["label"]: k for k in out["kpis"]}
    n = int(by_label["Verificações"]["value"])
    warn = int(by_label["Com atenção"]["value"])
    ok = int(by_label["OK"]["value"])
    assert n == len(out["sections"][0]["rows"])
    nodata_card = by_label.get("Sem dado")
    assert nodata_card is not None
    assert warn + ok + int(nodata_card["value"]) == n
    # the Altman Z row reads "1,50" — the score, not "1,50×"
    z_row = next(r for r in out["sections"][0]["rows"]
                 if r[0] == "Altman Z-Score")
    assert z_row[1] == "1,50"
    assert "×" not in str(z_row[1])


# ── [v2.0.18] the review-round additions (openai 2 + deepseek 6/7) ───────

def test_bpp_warning_names_the_equity_code_used():
    """[v2.0.18] openai 2 (the v2.0.17 review): the BPP identity string
    always said "2.03" even when the VALUE came from 2.08 (the
    new-chart PL) — pointing an investigator at the wrong account. The
    selected code rides with the selected value."""
    from skills.cvm.financials.validation import (
        validate_statement_consistency,
    )
    period = {"accounts": {
        "2": {"valor_brl": 300.0},
        "2.01": {"valor_brl": 100.0},
        "2.02": {"valor_brl": 100.0},
        # the OLD chart's 2.03 is NOT equity here (amortized debt)…
        "2.03": {"valor_brl": 50.0},
        # …the NEW chart's 2.08 is the PL the check must prefer
        "2.08": {"valor_brl": 150.0},
    }}
    warnings = validate_statement_consistency(
        [{"data_fim_exerc": "2025-12-31", **period}], "bpp")
    bpp = [w for w in warnings if w.startswith("BPP")]
    assert bpp, "expected a BPP divergence warning"
    # the identity names 2.08 (the code the value came from)
    assert "2.01 + 2.02 + 2.08" in bpp[0]
    assert "2.01 + 2.02 + 2.03" not in bpp[0]


def test_fmt_int_keeps_decimals_below_one():
    """[v2.0.18] deepseek 7: ``_fmt_int(0.5)`` used to round to "0" — a
    0,5% divergence read "0% de divergência" (a real divergence that
    looked like none). Sub-1 values keep ONE decimal, comma separator."""
    from skills.cvm.financials.validation import _fmt_int
    assert _fmt_int(0.5) == "0,5"
    assert _fmt_int(-0.4) == "\u22120,4"
    assert _fmt_int(497549000000.0) == "497.549.000.000"
    # the duplicated block is gone (mistral I-O1): ONE def each
    import inspect
    import skills.cvm.financials.validation as val
    src = inspect.getsource(val)
    assert src.count("def _fmt_int(") == 1
    assert src.count("def _fmt_pct(") == 1


def test_negative_cogs_warning_has_no_double_sign(monkeypatch):
    """[v2.0.18] deepseek 6: a NEGATIVE cost double-signed the classic
    line ("497,5 bi − −260,5 bi"). The classic identity reads |COGS|;
    the signed line parenthesizes the negative addend."""
    from skills.cvm.financials.validation import (
        validate_statement_consistency,
    )
    period = {"accounts": {
        "3.01": {"valor_brl": 497_549_000_000.0},
        "3.02": {"valor_brl": -260_551_000_000.0},   # signed cost
        "3.03": {"valor_brl": 300_000_000_000.0},    # diverges from both
    }}
    warnings = validate_statement_consistency(
        [{"data_fim_exerc": "2025-12-31", **period}], "dre")
    dre = [w for w in warnings if w.startswith("DRE")]
    assert dre
    # the classic line: |COGS|, no "− −"
    assert "\u2212 \u2212" not in dre[0]
    assert "497.549.000.000 \u2212 260.551.000.000" in dre[0]
    # the signed line: the negative addend in parentheses
    assert "(260.551.000.000)" in dre[0] or "\u2212260.551.000.000" in dre[0]
