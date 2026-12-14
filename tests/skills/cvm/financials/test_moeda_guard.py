"""tests/skills/cvm/financials/test_moeda_guard.py — [v2.2.1.16] ITEM 5.

The DFP moeda currency guard: the pipeline applied ESCALA_MOEDA but never
interpreted MOEDA — a foreign-currency filer's amounts were scale-multiplied
and silently presented as BRL. Pins the guarded contract:

  - REAL (and the historical unmarked rows) keep the scale-normalized value
    — EXACTLY the pre-guard behavior (the whole existing suite is the
    regression net for this half).
  - a foreign currency (the conftest's USD row) reads valor_brl None with
    the code disclosed ("moeda": "USD") — the surfaces render "—" and the
    webui discloses the currency; never a silent BRL assumption.

Run: python -m pytest tests/skills/cvm/financials/test_moeda_guard.py -v
"""
from __future__ import annotations


# ── the shared helper (core/br_validator.py) ─────────────────────────────────

class TestNormalizeAmountHelper:
    """core.br_validator._normalize_amount — the guard's single contract."""

    def test_real_applies_scale_unchanged(self):
        from core.br_validator import _normalize_amount
        out = _normalize_amount(7000000, "MIL", "REAL")
        assert out["currency"] == "BRL"
        assert out["scale"] == 1_000.0
        assert out["normalized_value"] == 7_000_000_000.0
        assert out["raw_value"] == 7_000_000.0

    def test_null_moeda_is_real(self):
        """Unmarked rows (NULL/'') behaved as REAL since the first sync —
        the guard keeps that (today's behavior)."""
        from core.br_validator import _normalize_amount
        for moeda in (None, ""):
            out = _normalize_amount(2.0, "MILHOES", moeda)
            assert out["currency"] == "BRL"
            assert out["normalized_value"] == 2_000_000.0

    def test_none_raw_reads_zero_scaled(self):
        """A NULL valor read 0*scale pre-guard — kept (REAL only)."""
        from core.br_validator import _normalize_amount
        out = _normalize_amount(None, "MIL", "REAL")
        assert out["normalized_value"] == 0.0

    def test_foreign_currency_normalizes_none(self):
        """USD: normalized_value None + the code carried — no FX source
        exists, so the honest answer is '—' + disclosure, never a silent
        BRL assumption."""
        from core.br_validator import _normalize_amount
        out = _normalize_amount(7000000, "MIL", "USD")
        assert out["currency"] == "USD"
        assert out["normalized_value"] is None
        assert out["raw_value"] == 7_000_000.0
        assert out["scale"] == 1_000.0

    def test_unknown_currency_same_as_foreign(self):
        from core.br_validator import _normalize_amount
        out = _normalize_amount(1.0, "UNIDADE", "XYZ")
        assert out["currency"] == "XYZ"
        assert out["normalized_value"] is None

    def test_parse_moeda_and_is_brl(self):
        from core.br_validator import parse_moeda, moeda_is_brl
        assert parse_moeda("REAL") == "BRL"
        assert parse_moeda(None) == "BRL"
        assert parse_moeda("") == "BRL"
        assert parse_moeda("USD") == "USD"
        assert moeda_is_brl("REAL") and moeda_is_brl(None) and moeda_is_brl("")
        assert not moeda_is_brl("USD") and not moeda_is_brl("xyz")


# ── the fetchers sweep (REAL unchanged + the USD row) ───────────────────────

class TestMoedaGuardFetchers:
    """fetchers.py reads moeda + routes every row through the guard."""

    def test_real_rows_unchanged_annual_summary(self, financials_env):
        """The REAL half: the annual summary's 2023 metrics read exactly
        the pre-guard values (scale applied; no moeda key anywhere)."""
        from skills.cvm.financials.modes.annual import annual
        out = annual(company="33000167000101", periods=2)
        assert out["status"] == "ok"
        p2023 = next(p for p in out["periods"] if p["period"] == "2023")
        m = p2023["metrics"]
        assert m["receita_liquida"] == 50_000_000_000.0   # 50_000_000 * MIL
        assert m["lucro_liquido"] == 12_000_000_000.0
        assert m["ativo_total"] == 100_000_000_000.0
        assert m["patrimonio_liquido"] == 40_000_000_000.0

    def test_usd_row_valor_brl_none_currency_disclosed(self, financials_env):
        """The USD half: complete-mode DRE carries the 3.04 line with
        valor_brl None + "moeda": "USD"; every REAL account carries NO
        moeda key (the payload stays byte-identical for REAL filers)."""
        from skills.cvm.financials.modes.complete import complete
        out = complete(company="33000167000101", period="annual", grupo="DRE")
        assert out["status"] == "ok"
        accounts = [a for p in out["periods"] for a in p["accounts"]]
        usd = [a for a in accounts if a["codigo"] == "3.04"]
        assert len(usd) == 1
        assert usd[0]["valor_brl"] is None
        assert usd[0]["moeda"] == "USD"
        real = [a for a in accounts if a["codigo"] == "3.01"]
        assert real[0]["valor_brl"] == 50_000_000_000.0
        assert "moeda" not in real[0]

    def test_all_statements_annual_usd_guard(self, financials_env):
        """The single-pass fetcher (_fetch_all_statements_annual) keeps the
        same guarded contract (the webui statements/red-flags ride it)."""
        from skills.cvm.financials.fetchers import _fetch_all_statements_annual
        out = _fetch_all_statements_annual("33000167000101", 1, 2)
        dre = out["DRE"]
        assert dre["status"] == "ok"
        accounts = [a for p in dre["periods"] for a in p["accounts"]]
        usd = [a for a in accounts if a["codigo"] == "3.04"]
        assert len(usd) == 1
        assert usd[0]["valor_brl"] is None
        assert usd[0]["moeda"] == "USD"

    def test_all_statements_quarterly_usd_guard(self, financials_env):
        """The quarterly single-pass: the foreign row keeps its account
        line (valor_brl None → "—") with the code disclosed — 4T2023 reads
        the DFP 2023 annual row."""
        from skills.cvm.financials.fetchers import _fetch_all_statements_quarterly
        out = _fetch_all_statements_quarterly("33000167000101", 1, 6)
        dre = out["DRE"]
        assert dre["status"] == "ok"
        p4t23 = next(p for p in dre["periods"] if p.get("period") == "4T2023")
        usd = [a for a in p4t23["accounts"] if a["codigo"] == "3.04"]
        assert len(usd) == 1
        assert usd[0]["valor_brl"] is None
        assert usd[0]["moeda"] == "USD"

    def test_quarterly_summary_real_metrics_unchanged(self, financials_env):
        """The quarterly summary's standalone math is untouched by the
        guard (all-REAL fixture rows) — the Q1 standalone receita reads
        25% of the annual."""
        from skills.cvm.financials.modes.quarterly import quarterly
        out = quarterly(company="33000167000101", periods=4, include_ttm=False)
        assert out["status"] == "ok"
        q1 = next(p for p in out["periods"] if p["period"] == "1T2023")
        assert q1["metrics"]["receita_liquida"] == 12_500_000_000.0

    def test_fetch_quarterly_cumulative_scope_and_real(self, financials_env):
        """_fetch_quarterly_cumulative fetches SUMMARY_CODES only (the
        3.04 USD row is out of its scope — the KEY-codes fetchers carry
        it); its REAL leaves keep the scale-normalized values."""
        from data_sources.cvm._bridge import resolve_company
        from data_sources.cvm._db import connect_dfp
        from skills.cvm.financials.fetchers import _fetch_quarterly_cumulative
        conn = connect_dfp(read_only=True)
        try:
            empresa_ids, _ = resolve_company(conn, "33000167000101")
            data = _fetch_quarterly_cumulative(empresa_ids, 1, 2, "DFP")
        finally:
            conn.close()
        assert data[2023][12]["3.01"] == 50_000_000_000.0
        assert "3.04" not in data[2023][12]   # SUMMARY_CODES scope

    def test_fetch_cumulative_full_carries_moeda(self, financials_env):
        """_fetch_cumulative_full's leaf carries the currency code for the
        foreign row (the quarterly statements' disclosure source)."""
        from data_sources.cvm._bridge import resolve_company
        from data_sources.cvm._db import connect_dfp
        from skills.cvm.financials.fetchers import _fetch_cumulative_full
        conn = connect_dfp(read_only=True)
        try:
            empresa_ids, _ = resolve_company(conn, "33000167000101")
            data = _fetch_cumulative_full(empresa_ids, 1, 2, "DFP", ["3.01", "3.04"])
        finally:
            conn.close()
        assert data[2023][12]["3.01"]["valor"] == 50_000_000_000.0
        assert "moeda" not in data[2023][12]["3.01"]
        assert data[2023][12]["3.04"]["valor"] is None
        assert data[2023][12]["3.04"]["moeda"] == "USD"

    def test_cumulative_full_quarterly_shape_still_truthy(self, financials_env):
        """[regression] _build_quarter_labels truthiness: the foreign row's
        leaf (a non-empty dict with valor None) still marks the quarter
        present — no quarter disappears behind the guard."""
        from data_sources.cvm._bridge import resolve_company
        from data_sources.cvm._db import connect_dfp
        from skills.cvm.financials.fetchers import (
            _fetch_cumulative_full, _build_quarter_labels)
        conn = connect_dfp(read_only=True)
        try:
            empresa_ids, _ = resolve_company(conn, "33000167000101")
            data = _fetch_cumulative_full(empresa_ids, 1, 2, "DFP",
                                          ["3.01", "3.04"])
        finally:
            conn.close()
        labels = _build_quarter_labels({}, data, 4)
        assert ("4T2023", 2023, 4) in labels
