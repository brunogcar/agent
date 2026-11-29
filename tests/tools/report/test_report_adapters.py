"""Tests for report_ops/adapters/ — skill JSON → table data adapters.

Covers: registry auto-discovery (12 adapters), the financials/valuation/
shareholders/dividends adapters, error handling, and the _kv_section helper.
"""
from __future__ import annotations

import pytest

# Importing the package triggers @register_adapter decorators
from tools.report_ops import adapters
from tools.report_ops.adapters import (
    ADAPTERS, apply_adapter, list_adapters, register_adapter,
    _ok, _error_table, _kv_section, _safe_num,
)


# ── Synthetic skill results ──────────────────────────────────────────────────

FINANCIALS_QUARTERLY = {
    "status": "ok", "company": "PETROBRAS", "period_type": "quarterly",
    "periods": [
        {"period": "1T2025",
         "metrics": {"receita_liquida": 100_000, "lucro_bruto": 30_000,
                     "ebit": 20_000, "ebitda": 25_000, "lucro_liquido": 15_000,
                     "fco": 22_000, "ativo_total": 500_000, "patrimonio_liquido": 200_000},
         "ratios": {"marg_bruta": 0.30, "marg_ebitda": 0.25,
                    "marg_liquida": 0.15, "roe": 0.18}},
        {"period": "2T2025",
         "metrics": {"receita_liquida": 120_000, "lucro_bruto": 36_000,
                     "ebit": 24_000, "ebitda": 30_000, "lucro_liquido": 18_000,
                     "fco": 26_000, "ativo_total": 520_000, "patrimonio_liquido": 210_000},
         "ratios": {"marg_bruta": 0.30, "marg_ebitda": 0.25,
                    "marg_liquida": 0.15, "roe": 0.20}},
    ],
}

VALUATION_RATIOS = {
    "status": "ok", "ticker": "PETR4",
    "ratios": {"price": 38.5, "p_l": 8.2, "p_vpa": 1.9, "ev_ebitda": 4.5,
               "dividend_yield": 0.12, "market_cap": 500_000_000_000,
               "total_shares": 13_000_000_000, "eps": 4.7, "vpa": 20.1},
    "sources": {},
}

SHAREHOLDERS = {
    "status": "ok", "company": "PETROBRAS", "cnpj": "33.000.167/0001-01",
    "data_referencia": "2024-12-31",
    "shareholders": [
        {"acionista": "União", "cpf_cnpj": "00000000000000", "tipo_pessoa": "PJ",
         "controlador": 1, "pct_on": 36.7, "pct_pn": 10.0, "pct_total": 28.3,
         "qtd_on": 1000, "qtd_pn": 200, "qtd_total": 1200},
    ],
}

DIVIDENDS_HISTORY = {
    "status": "ok", "ticker": "PETR4", "count": 2,
    "dividends": [
        {"approved_on": "2025-04-01", "last_date_prior": "2025-04-10",
         "payment_date": "2025-05-10", "rate": 1.55, "label": "Dividendo",
         "related_to": "1T2025"},
    ],
}


class TestRegistry:
    def test_adapters_registered(self):
        names = list_adapters()
        # NOTE: ~37+ adapters are dynamically generated (historical_<metric>_chart,
        # one per calculations metric). The remaining ~36 are static @register_adapter
        # calls. New calculations metrics auto-generate chart adapters, so the total
        # grows with each new metric. Use a floor assertion (>= 75) to catch
        # accidental registration failures without breaking when new metrics are added.
        assert len(names) >= 75

    def test_expected_adapter_names(self):
        # Check that all expected adapters are present (subset check, not exact
        # match — new calculations metrics auto-generate historical_*_chart
        # adapters, so the full set grows over time).
        expected = {
            "financials_quarterly", "financials_annual", "financials_summary",
            "financials_quarterly_chart", "financials_dashboard",
            "financials_statement",
            "valuation_ratios", "valuation_summary", "valuation_dashboard",
            "shareholders_shareholders", "shareholders_free_float",
            "shareholders_equity_structure", "shareholders_summary",
            "shareholders_dashboard",
            "dividends_history", "dividends_annual", "dividends_summary",
            "dividends_dashboard",
            "comparison_side_by_side", "comparison_summary", "comparison_growth",
            "comparison_dashboard",
            "cotahist_close_chart",
            "cotahist_candlestick_chart",
            "screener_sector", "screener_dashboard",
            "insider_history", "insider_by_role", "insider_summary",
            "insider_dashboard",
            "governance_practices", "governance_score", "governance_by_chapter",
            "governance_dashboard",
            "historical_lpa_chart", "historical_vpa_chart", "historical_dpa_chart",
            "historical_rps_chart", "historical_roe_chart",
            "historical_roa_chart", "historical_gross_margin_chart",
            "historical_operating_margin_chart", "historical_roic_chart",
            "historical_ev_ebitda_chart",
            "historical_net_margin_chart", "historical_ebitda_margin_chart",
            "historical_debt_equity_chart", "historical_net_debt_ebitda_chart",
            "historical_asset_turnover_chart",
            "historical_capex_revenue_chart", "historical_current_ratio_chart",
            "historical_p_ebit_chart", "historical_p_fco_chart",
            "historical_p_fcf_chart", "historical_graham_number_chart",
            "historical_effective_tax_rate_chart",
            "historical_ev_sales_chart", "historical_ev_fcf_chart",
            "historical_cash_ratio_chart", "historical_ocf_margin_chart",
            "historical_fcf_margin_chart", "historical_working_capital_chart",
            "historical_cash_flow_to_debt_chart", "historical_retention_ratio_chart",
            "historical_sustainable_growth_chart",
            "historical_quick_ratio_chart", "historical_interest_coverage_chart",
            "historical_inventory_turnover_chart", "historical_receivables_turnover_chart",
            "historical_fixed_asset_turnover_chart", "historical_price_to_tangible_book_chart",
            "historical_summary",
            "historical_dashboard",
            "backtest",
            "backtest_dashboard",
            "investsite_dashboard",
        }
        actual = set(list_adapters())
        # All expected adapters must be present (subset check)
        missing = expected - actual
        assert not missing, f"Missing adapters: {missing}"
        # No unexpected adapters with names that don't match known patterns
        # (historical_*_chart, or one of the expected set)
        unexpected = actual - expected
        for name in unexpected:
            # Auto-generated metric chart adapters are OK
            assert name.startswith("historical_") and name.endswith("_chart"), \
                f"Unexpected adapter (not a historical_*_chart): {name}"

    def test_duplicate_registration_raises(self):
        with pytest.raises(ValueError, match="Duplicate adapter"):
            @register_adapter("financials_quarterly")
            def _dup(result): return {}

    def test_apply_unknown_raises(self):
        with pytest.raises(ValueError, match="Unknown adapter"):
            apply_adapter("nope", {"status": "ok"})

    def test_apply_non_dict_raises(self):
        with pytest.raises(ValueError, match="dict"):
            apply_adapter("financials_quarterly", ["not", "a", "dict"])


class TestHelpers:
    def test_ok_true_for_ok(self):
        assert _ok({"status": "ok"}) is True

    def test_ok_false_for_errors(self):
        assert _ok({"status": "not_found"}) is False
        assert _ok({"status": "not_synced"}) is False
        assert _ok({}) is False
        assert _ok(None) is False

    def test_error_table_shape(self):
        out = _error_table({"status": "not_synced", "error": "db missing"})
        assert out["sections"][0]["columns"] == ["Status", "Detail"]
        assert out["sections"][0]["rows"] == [["not_synced", "db missing"]]

    def test_kv_section_preformats_values(self):
        sec = _kv_section("Indicators", [("Market Cap", 1_000_000, "brl")])
        assert sec["columns"] == ["Indicador", "Valor"]
        # value pre-formatted via apply_fmt -> "R$ 1,00 mi" (the [v2.5]
        # PT-BR compact suffixes: mi/bi/tri/mil — core br_validator's
        # M/B/T converted on the way out)
        assert sec["rows"] == [["Market Cap", "R$ 1,00 mi"]]
        assert sec["formats"]["Valor"] == "text"

    def test_safe_num_passthrough(self):
        assert _safe_num(42) == 42
        assert _safe_num(3.14) == 3.14
        assert _safe_num(None) is None

    def test_safe_num_coerces_numeric_string(self):
        assert _safe_num("42") == 42
        assert _safe_num("3,14") == 3.14


class TestFinancialsAdapters:
    def test_quarterly_reverses_to_newest_first(self):
        out = apply_adapter("financials_quarterly", FINANCIALS_QUARTERLY)
        assert out["company"] == "PETROBRAS"
        rows = out["sections"][0]["rows"]
        # skill periods are oldest-first [1T, 2T]; adapter reverses -> [2T, 1T]
        assert rows[0][0] == "2T2025"
        assert rows[1][0] == "1T2025"

    def test_quarterly_kpis_from_latest_period(self):
        out = apply_adapter("financials_quarterly", FINANCIALS_QUARTERLY)
        # latest = 2T2025 -> receita 120000
        labels = [k["label"] for k in out["kpis"]]
        assert "Receita Líquida" in labels
        receita_kpi = next(k for k in out["kpis"] if k["label"] == "Receita Líquida")
        assert receita_kpi["value"] == 120_000
        assert receita_kpi["format"] == "brl"

    def test_quarterly_has_money_and_pct_formats(self):
        out = apply_adapter("financials_quarterly", FINANCIALS_QUARTERLY)
        fmts = out["sections"][0]["formats"]
        assert fmts["Receita Líquida"] == "brl"
        assert fmts["EBITDA"] == "brl"
        assert fmts["Marg. EBITDA"] == "pct"
        assert fmts["ROE"] == "pct"

    def test_quarterly_error_renders_status_table(self):
        out = apply_adapter("financials_quarterly", {"status": "not_found", "error": "no data"})
        assert out["sections"][0]["title"] == "Quarterly Financials"
        assert out["sections"][0]["rows"][0] == ["not_found", "no data"]

    def test_annual_uses_first_period_as_latest(self):
        annual = {"status": "ok", "company": "X", "period_type": "annual",
                  "periods": [{"period": "2024", "metrics": {"receita_liquida": 1_000_000},
                               "ratios": {"roe": 0.15}}]}
        out = apply_adapter("financials_annual", annual)
        # annual is newest-first in the skill; adapter keeps order
        assert out["sections"][0]["rows"][0][0] == "2024"

    def test_summary_combines_kpis_trend_and_detail(self):
        summary = {"status": "ok", "company": "X", "sections": {
            "latest_annual": {"period": "2024", "metrics": {"receita_liquida": 1_000_000, "ebitda": 300_000},
                              "ratios": {"marg_ebitda": 0.30}},
            "quarterly_trend": FINANCIALS_QUARTERLY["periods"],
        }}
        out = apply_adapter("financials_summary", summary)
        # KPIs from latest_annual
        assert any(k["label"] == "Receita Líquida" for k in out["kpis"])
        # at least 2 sections: detail (KV) + quarterly trend
        assert len(out["sections"]) >= 2


class TestValuationAdapters:
    def test_ratios_kpis_present(self):
        out = apply_adapter("valuation_ratios", VALUATION_RATIOS)
        labels = [k["label"] for k in out["kpis"]]
        assert "Preço" in labels and "P/L" in labels and "Market Cap" in labels

    def test_ratios_section_is_indicator_table(self):
        out = apply_adapter("valuation_ratios", VALUATION_RATIOS)
        sec = out["sections"][0]
        assert sec["columns"] == ["Indicador", "Valor"]
        # values pre-formatted (KV section)
        assert sec["formats"]["Valor"] == "text"

    def test_ratios_market_cap_formatted(self):
        out = apply_adapter("valuation_ratios", VALUATION_RATIOS)
        rows = out["sections"][0]["rows"]
        mcap = next(r for r in rows if r[0] == "Market Cap")
        # [v2.5] PT-BR compact suffix (bi, not B)
        assert mcap[1] == "R$ 500,00 bi"

    def test_ratios_error_renders_status(self):
        out = apply_adapter("valuation_ratios", {"status": "error", "error": "no price"})
        assert out["sections"][0]["rows"][0] == ["error", "no price"]

    def test_summary_has_availability_section(self):
        summary = dict(VALUATION_RATIOS)
        summary["data_availability"] = {"price": "ok", "dfp_annual": "ok", "fre_shares": "missing"}
        out = apply_adapter("valuation_summary", summary)
        titles = [s["title"] for s in out["sections"]]
        assert any("Availability" in t for t in titles)


class TestShareholdersAdapters:
    def test_shareholders_table_shape(self):
        out = apply_adapter("shareholders_shareholders", SHAREHOLDERS)
        sec = out["sections"][0]
        assert "% Total" in sec["columns"]
        assert sec["formats"]["% Total"] == "pct_raw"  # CVM stores % as plain numbers
        assert sec["formats"]["Qtde Total"] == "int"
        assert sec["rows"][0][0] == "União"

    def test_shareholders_error(self):
        out = apply_adapter("shareholders_shareholders", {"status": "not_found", "error": "x"})
        assert out["sections"][0]["title"] == "Shareholders"


class TestDividendsAdapters:
    def test_history_table_shape(self):
        out = apply_adapter("dividends_history", DIVIDENDS_HISTORY)
        sec = out["sections"][0]
        assert "Valor/Ação" in sec["columns"]
        assert sec["formats"]["Valor/Ação"] == "brl_full"  # per-share -> full BRL
        assert out["kpis"][0]["label"] == "Total Eventos"
        assert out["kpis"][0]["value"] == 2

    def test_history_error(self):
        out = apply_adapter("dividends_history", {"status": "not_synced", "error": "db"})
        assert out["sections"][0]["rows"][0] == ["not_synced", "db"]


# ── Comparison skill results ─────────────────────────────────────────────────

COMPARISON_SIDE_BY_SIDE = {
    "status": "ok",
    "tickers": ["PETR4", "VALE3"],
    "sections": {
        "valuation": {
            "title": "Valuation Ratios",
            "columns": ["Ticker", "P/L", "Market Cap"],
            "rows": [["PETR4", 8.2, 500_000_000_000], ["VALE3", 6.5, 300_000_000_000]],
            "formats": {"Ticker": "text", "P/L": "num", "Market Cap": "brl"},
        },
        "financials": {
            "title": "Financial Metrics (latest annual)",
            "columns": ["Ticker", "Receita Líquida", "ROE"],
            "rows": [["PETR4", 400_000_000_000, 0.15], ["VALE3", 300_000_000_000, 0.14]],
            "formats": {"Ticker": "text", "Receita Líquida": "brl", "ROE": "pct"},
        },
        "dividends": {
            "title": "Dividend Metrics",
            "columns": ["Ticker", "Eventos (B3)"],
            "rows": [["PETR4", 3], ["VALE3", 2]],
            "formats": {"Ticker": "text", "Eventos (B3)": "int"},
        },
    },
    "errors": [],
}

COMPARISON_SUMMARY = {
    "status": "ok",
    "tickers": ["PETR4", "VALE3"],
    "sections": [{
        "title": "Quick Compare",
        "columns": ["Ticker", "P/L", "ROE", "Receita Líquida"],
        "rows": [["PETR4", 8.2, 0.15, 400_000_000_000], ["VALE3", 6.5, 0.14, 300_000_000_000]],
        "formats": {"Ticker": "text", "P/L": "num", "ROE": "pct", "Receita Líquida": "brl"},
    }],
    "errors": [],
}


class TestComparisonAdapters:
    def test_side_by_side_passes_through_3_sections(self):
        out = apply_adapter("comparison_side_by_side", COMPARISON_SIDE_BY_SIDE)
        assert len(out["sections"]) == 3
        titles = [s["title"] for s in out["sections"]]
        assert "Valuation Ratios" in titles
        assert "Financial Metrics (latest annual)" in titles
        assert "Dividend Metrics" in titles
        # company field joins tickers
        assert "PETR4" in out["company"] and "VALE3" in out["company"]

    def test_side_by_side_preserves_formats(self):
        out = apply_adapter("comparison_side_by_side", COMPARISON_SIDE_BY_SIDE)
        val = out["sections"][0]
        assert val["formats"]["P/L"] == "num"
        assert val["formats"]["Market Cap"] == "brl"

    def test_side_by_side_error_renders_status(self):
        out = apply_adapter("comparison_side_by_side",
                            {"status": "error", "error": "no tickers"})
        assert out["sections"][0]["rows"][0] == ["error", "no tickers"]

    def test_side_by_side_empty_sections_errors(self):
        out = apply_adapter("comparison_side_by_side",
                            {"status": "ok", "tickers": ["X"], "sections": {}})
        assert out["sections"][0]["title"] == "Comparison"

    def test_summary_single_section_with_kpis(self):
        out = apply_adapter("comparison_summary", COMPARISON_SUMMARY)
        assert len(out["sections"]) == 1
        assert out["sections"][0]["title"] == "Quick Compare"
        # KPI strip: one per ticker, showing its P/L
        assert len(out["kpis"]) == 2
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["PETR4", "VALE3"]
        # P/L values pre-formatted as "num" spec
        assert out["kpis"][0]["value"] == "8,20"
        assert out["kpis"][1]["value"] == "6,50"

    def test_summary_error_renders_status(self):
        out = apply_adapter("comparison_summary",
                            {"status": "error", "error": "failed"})
        assert out["sections"][0]["rows"][0] == ["error", "failed"]


# ── Growth comparison + chart adapter ────────────────────────────────────────

COMPARISON_GROWTH = {
    "status": "ok",
    "tickers": ["SUZB3", "KLBN11"],
    "sections": [{
        "title": "Growth Metrics (QoQ + YoY + TTM)",
        "columns": ["Ticker", "Receita QoQ", "Receita YoY", "ROE (TTM)"],
        "rows": [["SUZB3", 0.15, 0.20, 0.30], ["KLBN11", -0.05, 0.10, 0.12]],
        "formats": {"Ticker": "text", "Receita QoQ": "pct_raw",
                    "Receita YoY": "pct_raw", "ROE (TTM)": "pct"},
    }],
    "errors": [],
}

FINANCIALS_QUARTERLY_FOR_CHART = {
    "status": "ok", "company": "PETR4", "period_type": "quarterly",
    "periods": [
        {"period": "1T2025", "year": 2025, "quarter": 1,
         "metrics": {"receita_liquida": 100, "ebitda": 25, "lucro_liquido": 15}},
        {"period": "2T2025", "year": 2025, "quarter": 2,
         "metrics": {"receita_liquida": 120, "ebitda": 30, "lucro_liquido": 18}},
    ],
    "ttm": {"status": "insufficient_data"},
}


class TestComparisonGrowthAdapter:
    def test_growth_passes_through_section(self):
        out = apply_adapter("comparison_growth", COMPARISON_GROWTH)
        assert len(out["sections"]) == 1
        assert out["sections"][0]["title"] == "Growth Metrics (QoQ + YoY + TTM)"
        assert "SUZB3" in out["company"] and "KLBN11" in out["company"]

    def test_growth_error_renders_status(self):
        out = apply_adapter("comparison_growth",
                            {"status": "error", "error": "no data"})
        assert out["sections"][0]["rows"][0] == ["error", "no data"]


class TestFinancialsChartAdapter:
    def test_chart_adapter_multi_series(self):
        out = apply_adapter("financials_quarterly_chart", FINANCIALS_QUARTERLY_FOR_CHART)
        assert "x" in out and "datasets" in out
        # x labels oldest-first
        assert out["x"] == ["1T2025", "2T2025"]
        # 3 datasets (Receita, EBITDA, Lucro)
        assert len(out["datasets"]) == 3
        labels = [d["label"] for d in out["datasets"]]
        assert labels == ["Receita Líquida", "EBITDA", "Lucro Líquido"]
        # values landed
        assert out["datasets"][0]["data"] == [100, 120]
        assert out["datasets"][1]["data"] == [25, 30]

    def test_chart_adapter_error_returns_empty(self):
        out = apply_adapter("financials_quarterly_chart",
                            {"status": "not_synced", "error": "db"})
        assert out["x"] == []
        assert out["y"] == []


# ── COTAHIST chart adapter ───────────────────────────────────────────────────

COTAHIST_RESULT = {
    "status": "ok",
    "count": 3,
    "rows": [
        {"refdate": "2025-07-03", "close": 38.5},
        {"refdate": "2025-07-02", "close": 38.2},
        {"refdate": "2025-07-01", "close": 38.0},
    ],
}


class TestCotahistChartAdapter:
    def test_close_chart_from_result(self):
        out = apply_adapter("cotahist_close_chart", COTAHIST_RESULT)
        assert "x" in out and "y" in out
        # sorted oldest-first
        assert out["x"] == ["2025-07-01", "2025-07-02", "2025-07-03"]
        assert out["y"] == [38.0, 38.2, 38.5]

    def test_close_chart_error_result(self):
        out = apply_adapter("cotahist_close_chart",
                            {"status": "not_synced", "error": "db missing"})
        assert out["x"] == []
        assert "db missing" in out.get("_error", "")

    def test_close_chart_empty_rows(self):
        out = apply_adapter("cotahist_close_chart",
                            {"status": "ok", "count": 0, "rows": []})
        assert out["x"] == []
        assert "no rows" in out.get("_error", "")


# ── COTAHIST candlestick adapter ─────────────────────────────────────────────

COTAHIST_OHLC = {
    "status": "ok", "count": 3,
    "rows": [
        {"refdate": "2025-07-03", "open": 38.5, "high": 39.0, "low": 38.2, "close": 38.8},
        {"refdate": "2025-07-02", "open": 38.0, "high": 38.5, "low": 37.8, "close": 38.2},
        {"refdate": "2025-07-01", "open": 37.5, "high": 38.0, "low": 37.3, "close": 37.9},
    ],
}


class TestCotahistCandlestickAdapter:
    def test_candlestick_from_result(self):
        out = apply_adapter("cotahist_candlestick_chart", COTAHIST_OHLC)
        assert out.get("_candlestick") is True
        ohlc = out.get("ohlc_data") or []
        assert len(ohlc) == 3
        # sorted oldest-first
        assert ohlc[0]["t"] == "2025-07-01"
        assert ohlc[0]["o"] == 37.5
        assert ohlc[2]["c"] == 38.8

    def test_candlestick_error_result(self):
        out = apply_adapter("cotahist_candlestick_chart",
                            {"status": "not_synced", "error": "db missing"})
        assert out.get("_candlestick") is not True
        assert "db missing" in out.get("_error", "")

    def test_candlestick_skips_incomplete_rows(self):
        data = {"status": "ok", "rows": [
            {"refdate": "2025-07-01", "open": 37.5, "high": 38.0, "low": 37.3, "close": 37.9},
            {"refdate": "2025-07-02", "open": None, "high": 38.5, "low": 38.1, "close": 38.2},
        ]}
        out = apply_adapter("cotahist_candlestick_chart", data)
        ohlc = out.get("ohlc_data") or []
        assert len(ohlc) == 1  # second row skipped (open=None)


# ── Historical adapters ─────────────────────────────────────────────────────

class TestHistoricalLpaChartAdapter:
    def test_lpa_chart_dual_dataset(self):
        """lpa_chart should produce TWO datasets: LPA (per-share) + P/L (ratio)."""
        data = {
            "status": "ok",
            "series": [
                {"date": "2024-01-15", "lpa": 8.46, "pe": 4.5},
                {"date": "2024-02-15", "lpa": 8.46, "pe": None},  # gap
                {"date": "2024-03-15", "lpa": 8.88, "pe": 5.2},
            ],
        }
        out = apply_adapter("historical_lpa_chart", data)
        assert out["x"] == ["2024-01-15", "2024-02-15", "2024-03-15"]
        assert len(out["datasets"]) == 2  # dual dataset
        # Dataset 0 = per-share value (LPA) on left axis
        assert out["datasets"][0]["label"] == "LPA"
        assert out["datasets"][0]["data"] == [8.46, 8.46, 8.88]
        assert out["datasets"][0]["yAxisID"] == "y"  # left axis
        # Dataset 1 = ratio (P/L) on right axis
        assert out["datasets"][1]["label"] == "P/L"
        assert out["datasets"][1]["data"] == [4.5, None, 5.2]
        assert out["datasets"][1]["yAxisID"] == "y1"  # right axis (dual-axis)

    def test_lpa_chart_error_result(self):
        out = apply_adapter("historical_lpa_chart",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table

    def test_lpa_chart_empty_series(self):
        out = apply_adapter("historical_lpa_chart",
                            {"status": "ok", "series": []})
        assert "sections" in out  # error table


class TestHistoricalVpaChartAdapter:
    def test_vpa_chart_dual_dataset(self):
        """vpa_chart should produce TWO datasets: VPA (per-share) + P/VPA (ratio)."""
        data = {
            "status": "ok",
            "series": [
                {"date": "2024-01-15", "vpa": 23.08, "pvpa": 1.45},
                {"date": "2024-02-15", "vpa": 23.08, "pvpa": None},  # gap
                {"date": "2024-03-15", "vpa": 23.85, "pvpa": 1.52},
            ],
        }
        out = apply_adapter("historical_vpa_chart", data)
        assert out["x"] == ["2024-01-15", "2024-02-15", "2024-03-15"]
        assert len(out["datasets"]) == 2  # dual dataset
        # Dataset 0 = per-share value (VPA) on left axis
        assert out["datasets"][0]["label"] == "VPA"
        assert out["datasets"][0]["data"] == [23.08, 23.08, 23.85]
        assert out["datasets"][0]["yAxisID"] == "y"  # left axis
        # Dataset 1 = ratio (P/VPA) on right axis
        assert out["datasets"][1]["label"] == "P/VPA"
        assert out["datasets"][1]["data"] == [1.45, None, 1.52]
        assert out["datasets"][1]["yAxisID"] == "y1"  # right axis (dual-axis)

    def test_vpa_chart_error_result(self):
        out = apply_adapter("historical_vpa_chart",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table

    def test_vpa_chart_empty_series(self):
        out = apply_adapter("historical_vpa_chart",
                            {"status": "ok", "series": []})
        assert "sections" in out  # error table


class TestHistoricalSummaryAdapter:
    def test_summary_lpa_metric(self):
        """Summary adapter with metric=lpa should render LPA + P/L + TTM Earnings rows."""
        data = {
            "status": "ok",
            "company": "PETR4",
            "metric": "lpa",
            "per_share_label": "LPA",
            "ratio_label": "P/L",
            "current": {
                "date": "2024-07-26", "lpa": 10.35, "pe": 4.75, "price": 38.5,
                "ttm_earnings": 134e9, "shares": 13e9,
            },
            "averages": {"1y": 6.2, "3y": 7.5, "5y": 8.1},
            "range": {"min": 3.1, "max": 12.5},
            "percentile": 25.0,
            "interpretation": "cheap (below 25th percentile of history)",
            "data_points": 1100,
        }
        out = apply_adapter("historical_summary", data)
        assert out["company"] == "PETR4"
        # KPI strip — should have both LPA and P/L
        kpi_labels = [k["label"] for k in out["kpis"]]
        assert "Current LPA" in kpi_labels
        assert "Current P/L" in kpi_labels
        assert "Percentile" in kpi_labels
        # Summary table — should mention P/L, LPA, TTM Earnings
        rows_text = " ".join(str(r) for r in out["sections"][0]["rows"])
        assert "P/L" in rows_text
        assert "LPA" in rows_text
        assert "TTM Earnings" in rows_text

    def test_summary_vpa_metric(self):
        """Summary adapter with metric=vpa should render VPA + P/VPA + PL rows."""
        data = {
            "status": "ok",
            "company": "PETR4",
            "metric": "vpa",
            "per_share_label": "VPA",
            "ratio_label": "P/VPA",
            "current": {
                "date": "2024-07-26", "vpa": 23.85, "pvpa": 1.45, "price": 38.5,
                "pl": 350e9, "shares": 13e9,
            },
            "averages": {"1y": 1.5, "3y": 1.6, "5y": 1.7},
            "range": {"min": 0.9, "max": 2.1},
            "percentile": 30.0,
            "interpretation": "fair (between 25th-75th percentile of history)",
            "data_points": 1100,
        }
        out = apply_adapter("historical_summary", data)
        # KPI strip — should have both VPA and P/VPA
        kpi_labels = [k["label"] for k in out["kpis"]]
        assert "Current VPA" in kpi_labels
        assert "Current P/VPA" in kpi_labels
        # Summary table — should mention VPA, P/VPA, Patrimônio Líquido
        rows_text = " ".join(str(r) for r in out["sections"][0]["rows"])
        assert "VPA" in rows_text
        assert "P/VPA" in rows_text
        assert "Patrim" in rows_text  # "Patrimônio Líquido"
        # Should NOT have TTM Earnings row for vpa metric
        assert "TTM Earnings" not in rows_text

    def test_summary_error_result(self):
        out = apply_adapter("historical_summary",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table


class TestHistoricalDpaChartAdapter:
    def test_dpa_chart_dual_dataset_dual_axis(self):
        """dpa_chart should produce TWO datasets with yAxisID for dual-axis."""
        data = {
            "status": "ok",
            "series": [
                {"date": "2024-01-15", "dpa": 1.85, "dy": 0.052},
                {"date": "2024-02-15", "dpa": 1.85, "dy": None},  # gap
                {"date": "2024-03-15", "dpa": 1.90, "dy": 0.050},
            ],
        }
        out = apply_adapter("historical_dpa_chart", data)
        assert out["x"] == ["2024-01-15", "2024-02-15", "2024-03-15"]
        assert len(out["datasets"]) == 2  # dual dataset
        # Dataset 0 = per-share value (DPA) on left axis
        assert out["datasets"][0]["label"] == "DPA"
        assert out["datasets"][0]["data"] == [1.85, 1.85, 1.90]
        assert out["datasets"][0]["yAxisID"] == "y"  # left axis
        # Dataset 1 = ratio (Div Yield) on right axis
        assert out["datasets"][1]["label"] == "Div Yield"
        assert out["datasets"][1]["data"] == [0.052, None, 0.050]
        assert out["datasets"][1]["yAxisID"] == "y1"  # right axis (dual-axis)

    def test_dpa_chart_error_result(self):
        out = apply_adapter("historical_dpa_chart",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table

    def test_dpa_chart_empty_series(self):
        out = apply_adapter("historical_dpa_chart",
                            {"status": "ok", "series": []})
        assert "sections" in out  # error table


class TestHistoricalSummaryDpaMetric:
    def test_summary_dpa_metric(self):
        """Summary adapter with metric=dpa should render DPA + Div Yield + TTM Earnings rows."""
        data = {
            "status": "ok",
            "company": "PETR4",
            "metric": "dpa",
            "per_share_label": "DPA",
            "ratio_label": "Div Yield",
            "current": {
                "date": "2024-07-26", "dpa": 1.85, "dy": 0.048, "price": 38.5,
                "ttm_earnings": 134e9, "shares": 13e9,
            },
            "averages": {"1y": 0.045, "3y": 0.042, "5y": 0.040},
            "range": {"min": 0.030, "max": 0.055},
            "percentile": 75.0,
            "interpretation": "expensive (above 75th percentile of history)",
            "data_points": 1100,
        }
        out = apply_adapter("historical_summary", data)
        # KPI strip — should have both DPA and Div Yield
        kpi_labels = [k["label"] for k in out["kpis"]]
        assert "Current DPA" in kpi_labels
        assert "Current Div Yield" in kpi_labels
        # Summary table — should mention DPA, Div Yield, TTM Earnings
        rows_text = " ".join(str(r) for r in out["sections"][0]["rows"])
        assert "DPA" in rows_text
        assert "Div Yield" in rows_text
        assert "TTM Earnings" in rows_text  # dpa uses earnings for payout


class TestHistoricalRpsChartAdapter:
    def test_rps_chart_dual_dataset_dual_axis(self):
        """rps_chart should produce TWO datasets with yAxisID for dual-axis."""
        data = {
            "status": "ok",
            "series": [
                {"date": "2024-01-15", "rps": 19.23, "psr": 1.82},
                {"date": "2024-02-15", "rps": 19.23, "psr": None},  # gap
                {"date": "2024-03-15", "rps": 20.00, "psr": 1.90},
            ],
        }
        out = apply_adapter("historical_rps_chart", data)
        assert out["x"] == ["2024-01-15", "2024-02-15", "2024-03-15"]
        assert len(out["datasets"]) == 2  # dual dataset
        # Dataset 0 = per-share value (RPS) on left axis
        assert out["datasets"][0]["label"] == "RPS"
        assert out["datasets"][0]["data"] == [19.23, 19.23, 20.00]
        assert out["datasets"][0]["yAxisID"] == "y"  # left axis
        # Dataset 1 = ratio (PSR) on right axis
        assert out["datasets"][1]["label"] == "PSR"
        assert out["datasets"][1]["data"] == [1.82, None, 1.90]
        assert out["datasets"][1]["yAxisID"] == "y1"  # right axis (dual-axis)

    def test_rps_chart_error_result(self):
        out = apply_adapter("historical_rps_chart",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table

    def test_rps_chart_empty_series(self):
        out = apply_adapter("historical_rps_chart",
                            {"status": "ok", "series": []})
        assert "sections" in out  # error table


class TestHistoricalSummaryRpsMetric:
    def test_summary_rps_metric(self):
        """Summary adapter with metric=rps should render RPS + PSR + TTM Revenue rows."""
        data = {
            "status": "ok",
            "company": "PETR4",
            "metric": "rps",
            "per_share_label": "RPS",
            "ratio_label": "PSR",
            "current": {
                "date": "2024-07-26", "rps": 21.54, "psr": 1.79, "price": 38.5,
                "ttm_rev": 280e9, "shares": 13e9,
            },
            "averages": {"1y": 1.85, "3y": 1.92, "5y": 2.10},
            "range": {"min": 1.50, "max": 2.80},
            "percentile": 40.0,
            "interpretation": "fair (between 25th-75th percentile of history)",
            "data_points": 1100,
        }
        out = apply_adapter("historical_summary", data)
        # KPI strip — should have both RPS and PSR
        kpi_labels = [k["label"] for k in out["kpis"]]
        assert "Current RPS" in kpi_labels
        assert "Current PSR" in kpi_labels
        # Summary table — should mention RPS, PSR, and TTM revenue field
        rows_text = " ".join(str(r) for r in out["sections"][0]["rows"])
        assert "RPS" in rows_text
        assert "PSR" in rows_text
        # The TTM revenue should be in the current block (engine-specific field)
        # The adapter includes engine-specific fields (ttm_rev, pl, ttm_earnings, shares)


class TestHistoricalRoeChartAdapter:
    def test_roe_chart_single_dataset(self):
        """roe_chart should produce ONE dataset (fundamental ratio, no per-share)."""
        data = {
            "status": "ok",
            "series": [
                {"date": "2024-03-31", "roe": 0.34},
                {"date": "2024-06-30", "roe": None},  # gap
                {"date": "2024-09-30", "roe": 0.38},
            ],
        }
        out = apply_adapter("historical_roe_chart", data)
        assert out["x"] == ["2024-03-31", "2024-06-30", "2024-09-30"]
        assert len(out["datasets"]) == 1  # single dataset (fundamental ratio)
        # Dataset 0 = ratio (ROE), NO yAxisID (single axis)
        assert out["datasets"][0]["label"] == "ROE"
        assert out["datasets"][0]["data"] == [0.34, None, 0.38]
        assert "yAxisID" not in out["datasets"][0]  # no dual-axis for fundamental

    def test_roe_chart_error_result(self):
        out = apply_adapter("historical_roe_chart",
                            {"status": "not_found", "error": "no data"})
        assert "sections" in out  # error table

    def test_roe_chart_empty_series(self):
        out = apply_adapter("historical_roe_chart",
                            {"status": "ok", "series": []})
        assert "sections" in out  # error table


class TestHistoricalSummaryRoeMetric:
    def test_summary_roe_metric(self):
        """Summary adapter with metric=roe should render ROE + TTM Earnings + PL (no per-share)."""
        data = {
            "status": "ok",
            "company": "PETR4",
            "metric": "roe",
            "per_share_label": None,  # fundamental ratio -- no per-share
            "ratio_label": "ROE",
            "current": {
                "date": "2024-06-30", "roe": 0.34,
                "ttm_earnings": 120e9, "pl": 350e9,
            },
            "averages": {"1y": 0.32, "3y": 0.30, "5y": 0.28},
            "range": {"min": 0.15, "max": 0.40},
            "percentile": 75.0,
            "interpretation": "expensive (above 75th percentile of history)",
            "data_points": 20,
        }
        out = apply_adapter("historical_summary", data)
        # KPI strip -- should have ROE but NO per-share KPI
        kpi_labels = [k["label"] for k in out["kpis"]]
        assert "Current ROE" in kpi_labels
        assert "Current LPA" not in kpi_labels  # no per-share for fundamental
        assert "Current VPA" not in kpi_labels
        # Summary table -- should mention ROE, TTM Earnings, PL
        rows_text = " ".join(str(r) for r in out["sections"][0]["rows"])
        assert "ROE" in rows_text
        assert "TTM Earnings" in rows_text
        assert "Patrim" in rows_text  # Patrimônio Líquido


# ── Backtest adapter ────────────────────────────────────────────────────────

BACKTEST_RESULT = {
    "status": "ok",
    "ticker": "PETR4",
    "strategy": "value_pe",
    "strategy_description": "Buy when P/L < 5 (cheap valuation)",
    "start_date": "2022-01-01",
    "end_date": "2025-01-01",
    "initial_capital": 10000.0,
    "final_equity": 15800.50,
    "performance": {
        "total_return_pct": 58.01,
        "cagr_pct": 16.55,
        "max_drawdown_pct": 12.34,
        "sharpe_ratio": 1.42,
        "win_rate_pct": 60.0,
        "num_trades": 5,
        "buy_hold_return_pct": 35.20,
        "alpha_vs_buy_hold": 22.81,
    },
    "trades": [
        {"entry_date": "2022-03-15", "entry_price": 28.50,
         "exit_date": "2022-09-20", "exit_price": 34.20,
         "shares": 350, "pnl": 1995.00, "return_pct": 20.00,
         "holding_days": 130, "exit_reason": "max_holding"},
        {"entry_date": "2023-02-10", "entry_price": 26.00,
         "exit_date": "2023-08-15", "exit_price": 31.50,
         "shares": 400, "pnl": 2200.00, "return_pct": 21.15,
         "holding_days": 145, "exit_reason": "max_holding"},
    ],
    "equity_curve": [
        {"date": "2022-03-15", "equity": 10000.00},
        {"date": "2022-09-20", "equity": 11995.00},
        {"date": "2023-02-10", "equity": 11995.00},
        {"date": "2023-08-15", "equity": 14195.00},
    ],
}


class TestBacktestAdapter:
    def test_backtest_kpis_present(self):
        """Backtest adapter should emit 6 KPIs: CAGR, Return, DD, Sharpe, Win, Alpha."""
        out = apply_adapter("backtest", BACKTEST_RESULT)
        labels = [k["label"] for k in out["kpis"]]
        assert "CAGR" in labels
        assert "Total Return" in labels
        assert "Max Drawdown" in labels
        assert "Sharpe" in labels
        assert "Win Rate" in labels
        assert "Alpha" in labels
        # KPI values are pre-formatted strings
        cagr = next(k for k in out["kpis"] if k["label"] == "CAGR")
        assert cagr["value"] == "16.55%"

    def test_backtest_has_4_sections(self):
        """Sections: Strategy (text), Equity Curve (chart), Trade Log (table), Performance (table)."""
        out = apply_adapter("backtest", BACKTEST_RESULT)
        assert len(out["sections"]) == 4
        titles = [s["title"] for s in out["sections"]]
        assert "Strategy" in titles
        assert "Equity Curve" in titles
        assert "Trade Log" in titles
        assert "Performance Summary" in titles

    def test_backtest_strategy_section_is_text(self):
        out = apply_adapter("backtest", BACKTEST_RESULT)
        sec = next(s for s in out["sections"] if s["title"] == "Strategy")
        assert sec["type"] == "text"
        # Plain text — no HTML markup (autoescape would mangle it).
        # NOTE: the strategy description itself contains "P/L < 5", so the
        # presence of "<" alone is fine; we just check there are no HTML tags.
        assert "PETR4" in sec["text"]
        assert "value_pe" in sec["text"]
        for tag in ("<strong>", "<br", "<code>", "<div", "<p>", "<a "):
            assert tag not in sec["text"]

    def test_backtest_equity_section_is_chart_config(self):
        """Equity section should produce a Chart.js config dict (chart_data)."""
        out = apply_adapter("backtest", BACKTEST_RESULT)
        sec = next(s for s in out["sections"] if s["title"] == "Equity Curve")
        assert sec["type"] == "chart"
        cfg = sec["chart_data"]
        # Must be a full Chart.js config (type + data + options)
        assert cfg["type"] == "line"
        assert "datasets" in cfg["data"]
        assert cfg["data"]["datasets"][0]["label"] == "Equity (R$)"
        # Equity values landed oldest-first
        assert cfg["data"]["datasets"][0]["data"] == [10000.00, 11995.00, 11995.00, 14195.00]
        assert cfg["data"]["labels"] == ["2022-03-15", "2022-09-20", "2023-02-10", "2023-08-15"]

    def test_backtest_trade_log_table_shape(self):
        out = apply_adapter("backtest", BACKTEST_RESULT)
        sec = next(s for s in out["sections"] if s["title"] == "Trade Log")
        assert sec["type"] == "table"
        assert "Entry Date" in sec["columns"]
        assert "Exit Date" in sec["columns"]
        assert "PnL (R$)" in sec["columns"]
        assert "Return %" in sec["columns"]
        assert "Exit Reason" in sec["columns"]
        # Two trades from the synthetic result
        assert len(sec["rows"]) == 2
        # First trade values landed in column order
        first = sec["rows"][0]
        assert first[0] == "2022-03-15"   # entry_date
        assert first[1] == 28.50          # entry_price
        assert first[2] == "2022-09-20"   # exit_date
        assert first[3] == 34.20          # exit_price
        assert first[4] == 350            # shares
        assert first[5] == 1995.00        # pnl
        assert first[6] == 20.00          # return_pct
        assert first[7] == 130            # holding_days
        assert first[8] == "max_holding"  # exit_reason
        # Per-column format specs
        assert sec["formats"]["Entry Price"] == "brl_full"
        assert sec["formats"]["Return %"] == "pct_raw"
        assert sec["formats"]["Shares"] == "int"

    def test_backtest_performance_summary_shape(self):
        out = apply_adapter("backtest", BACKTEST_RESULT)
        sec = next(s for s in out["sections"] if s["title"] == "Performance Summary")
        assert sec["type"] == "table"
        assert sec["columns"] == ["Metric", "Value"]
        # Should include the headline metrics
        rows_text = " ".join(str(r) for r in sec["rows"])
        assert "CAGR" in rows_text
        assert "Sharpe" in rows_text
        assert "Alpha" in rows_text
        assert "Buy & Hold" in rows_text

    def test_backtest_company_is_ticker(self):
        out = apply_adapter("backtest", BACKTEST_RESULT)
        assert out["company"] == "PETR4"

    def test_backtest_error_renders_status_table(self):
        out = apply_adapter("backtest", {"status": "error", "error": "no price data"})
        assert out["sections"][0]["rows"][0] == ["error", "no price data"]

    def test_backtest_no_trades_still_renders(self):
        """A backtest with zero trades should still produce all 4 sections."""
        result = dict(BACKTEST_RESULT)
        result["trades"] = []
        out = apply_adapter("backtest", result)
        trade_sec = next(s for s in out["sections"] if s["title"] == "Trade Log")
        assert len(trade_sec["rows"]) == 0
        assert "0 trade" in trade_sec["note"]


# ── Synthetic backtest.dashboard() result ───────────────────────────────────
# Mirrors the shape produced by skills/cvm/backtest/modes/dashboard.py:
#   {"status": "ok", "ticker": ..., "strategy": ..., "tabs": [...], "kpis": [...]}
# Each KPI carries a `unit` field (pct/num/int/BRL/ratio/x) that the
# backtest_dashboard adapter maps to a format spec.

BACKTEST_DASHBOARD = {
    "status": "ok",
    "ticker": "PETR4",
    "strategy": "value_pe",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"title": "Strategy", "type": "text",
                 "text": "Ticker: PETR4    Strategy: value_pe\n"
                         "Description: Buy when P/L < 5 (cheap valuation)\n"
                         "Period: 2022-01-01 -> 2025-01-01\n"
                         "Capital: R$ 10,000.00 -> R$ 15,800.50"},
                {"title": "Equity Curve", "type": "chart",
                 "chart_data": {
                     "type": "line",
                     "data": {
                         "labels": ["2022-03-15", "2022-09-20",
                                    "2023-02-10", "2023-08-15"],
                         "datasets": [{
                             "label": "Equity (R$)",
                             "data": [10000.0, 11995.0, 11995.0, 14195.0],
                             "borderColor": "#0d9488",
                             "backgroundColor": "rgba(13, 148, 136, 0.15)",
                             "borderWidth": 2,
                             "tension": 0.3,
                             "fill": True,
                         }],
                     },
                     "options": {"responsive": True, "maintainAspectRatio": False},
                 },
                 },
            ],
        },
        {
            "name": "Trades",
            "sections": [
                {"title": "Trade Log", "type": "table",
                 "columns": ["Entry Date", "Entry Price", "Exit Date", "Exit Price",
                             "Shares", "PnL (R$)", "Return %", "Holding Days",
                             "Exit Reason"],
                 "rows": [
                     ["2022-03-15", 28.50, "2022-09-20", 34.20,
                      350, 1995.00, 20.00, 130, "max_holding"],
                     ["2023-02-10", 26.00, "2023-08-15", 31.50,
                      400, 2200.00, 21.15, 145, "max_holding"],
                 ],
                 "formats": {"Entry Price": "brl_full", "Exit Price": "brl_full",
                             "PnL (R$)": "brl_full", "Return %": "pct_raw",
                             "Shares": "int", "Holding Days": "int",
                             "Entry Date": "text", "Exit Date": "text",
                             "Exit Reason": "text"},
                 "note": "2 trade(s) executed."},
            ],
        },
        {
            "name": "Performance",
            "sections": [
                {"title": "Performance Summary", "type": "table",
                 "columns": ["Metric", "Value"],
                 "rows": [
                     ["Total Return", "58.01%"],
                     ["CAGR", "16.55%"],
                     ["Max Drawdown", "12.34%"],
                     ["Sharpe Ratio", "1.42"],
                     ["Win Rate", "60.0%"],
                     ["Number of Trades", "5"],
                     ["Buy & Hold Return", "35.20%"],
                     ["Alpha vs Buy & Hold", "22.81%"],
                 ]},
            ],
        },
    ],
    "kpis": [
        {"label": "CAGR",          "value": "16.55%", "unit": "pct"},
        {"label": "Total Return",  "value": "58.01%", "unit": "pct"},
        {"label": "Max Drawdown",  "value": "12.34%", "unit": "pct"},
        {"label": "Sharpe",        "value": "1.42",   "unit": "num"},
        {"label": "Win Rate",      "value": "60.0%",  "unit": "pct"},
        {"label": "Alpha",         "value": "22.81%", "unit": "pct"},
    ],
}


class TestBacktestDashboardAdapter:
    """Tests for the backtest_dashboard adapter (consumes backtest.dashboard())."""

    def test_returns_3_tabs(self):
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Trades", "Performance"]

    def test_top_level_kpis_present(self):
        """6 KPI cards at the top level with exact labels."""
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        assert len(out["kpis"]) == 6
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["CAGR", "Total Return", "Max Drawdown",
                          "Sharpe", "Win Rate", "Alpha"]

    def test_kpi_values_preformatted(self):
        """KPI values should be strings (pass-through since report.py already
        pre-formatted them via apply_fmt)."""
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # pct KPIs end with %, num KPIs are plain numbers.
        cagr = next(k for k in out["kpis"] if k["label"] == "CAGR")
        assert cagr["value"].endswith("%")
        assert cagr["format"] == "pct_raw"
        sharpe = next(k for k in out["kpis"] if k["label"] == "Sharpe")
        assert sharpe["format"] == "num"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections should pass through verbatim (Strategy text
        + Equity Curve chart)."""
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Strategy", "Equity Curve"]
        # Strategy section is text.
        strategy_sec = overview["sections"][0]
        assert strategy_sec["type"] == "text"
        assert "PETR4" in strategy_sec["text"]
        # Equity curve section is a chart with Chart.js config.
        equity_sec = overview["sections"][1]
        assert equity_sec["type"] == "chart"
        cfg = equity_sec["chart_data"]
        assert cfg["type"] == "line"
        assert cfg["data"]["datasets"][0]["label"] == "Equity (R$)"

    def test_trades_tab_passes_through_table(self):
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        trades_tab = next(t for t in out["tabs"] if t["name"] == "Trades")
        assert len(trades_tab["sections"]) == 1
        sec = trades_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Trade Log"
        # Two synthetic trades.
        assert len(sec["rows"]) == 2
        # Column format specs preserved.
        assert sec["formats"]["Entry Price"] == "brl_full"
        assert sec["formats"]["Return %"] == "pct_raw"

    def test_performance_tab_passes_through_table(self):
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        perf_tab = next(t for t in out["tabs"] if t["name"] == "Performance")
        assert len(perf_tab["sections"]) == 1
        sec = perf_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Performance Summary"
        # 8 metric rows.
        assert len(sec["rows"]) == 8
        rows_text = " ".join(str(r[0]) for r in sec["rows"])
        assert "CAGR" in rows_text
        assert "Sharpe Ratio" in rows_text
        assert "Alpha vs Buy & Hold" in rows_text

    def test_error_renders_status_table(self):
        out = apply_adapter("backtest_dashboard",
                            {"status": "error", "error": "no price data"})
        assert out["sections"][0]["title"] == "Backtest Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "no price data"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (run() failed before composing tabs),
        the adapter should error gracefully."""
        out = apply_adapter("backtest_dashboard",
                            {"status": "ok", "ticker": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Backtest Dashboard"

    def test_company_uses_ticker(self):
        """Adapter maps result['ticker'] -> out['company'] for the report tool."""
        out = apply_adapter("backtest_dashboard", BACKTEST_DASHBOARD)
        assert out["company"] == "PETR4"


# ── Synthetic comparison.dashboard() result ─────────────────────────────────
# Mirrors the shape produced by skills/cvm/comparison/modes/dashboard.py:
#   {"status": "ok", "tickers": [...], "tabs": [...], "kpis": [...]}
# 5 tabs: Overview (Compared Tickers + Per-Ticker Errors) / Valuation /
# Financials / Dividends / Growth.
# 4 top-level KPI cards (Cheapest P/L, Best ROE, Best Div Yield, Cheapest
# EV/EBITDA) with values pre-formatted by report.py as "<ticker> (<fmt>)".

COMPARISON_DASHBOARD = {
    "status": "ok",
    "tickers": ["PETR4", "VALE3"],
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"title": "Compared Tickers", "type": "table",
                 "columns": ["Ticker", "Setor"],
                 "rows": [["PETR4", "Petróleo"], ["VALE3", "Mineração"]],
                 "formats": {"Ticker": "text", "Setor": "text"}},
                {"title": "Per-Ticker Errors (best-effort)", "type": "table",
                 "columns": ["#", "Error"],
                 "rows": [[1, "VALE3: valuation: no price"]],
                 "formats": {"#": "int", "Error": "text"}},
            ],
        },
        {
            "name": "Valuation",
            "sections": [
                {"title": "Valuation Ratios", "type": "table",
                 "columns": ["Ticker", "P/L", "EV/EBITDA", "Div Yield"],
                 "rows": [["PETR4", 8.2, 4.5, 0.12], ["VALE3", 6.5, 3.8, 0.09]],
                 "formats": {"Ticker": "text", "P/L": "num",
                             "EV/EBITDA": "num", "Div Yield": "pct"}},
            ],
        },
        {
            "name": "Financials",
            "sections": [
                {"title": "Financial Metrics (latest annual)", "type": "table",
                 "columns": ["Ticker", "Receita Líquida", "ROE"],
                 "rows": [["PETR4", 400_000_000_000, 0.15],
                          ["VALE3", 300_000_000_000, 0.14]],
                 "formats": {"Ticker": "text",
                             "Receita Líquida": "brl", "ROE": "pct"}},
            ],
        },
        {
            "name": "Dividends",
            "sections": [
                {"title": "Dividend Metrics", "type": "table",
                 "columns": ["Ticker", "Eventos (B3)"],
                 "rows": [["PETR4", 3], ["VALE3", 2]],
                 "formats": {"Ticker": "text", "Eventos (B3)": "int"}},
            ],
        },
        {
            "name": "Growth",
            "sections": [
                {"title": "Growth Metrics (QoQ + YoY + TTM)", "type": "table",
                 "columns": ["Ticker", "Receita QoQ", "Receita YoY"],
                 "rows": [["PETR4", 0.077, 0.40], ["VALE3", 0.05, 0.30]],
                 "formats": {"Ticker": "text",
                             "Receita QoQ": "pct_raw", "Receita YoY": "pct_raw"}},
            ],
        },
    ],
    "kpis": [
        {"label": "Cheapest P/L",       "value": "VALE3 (6,50)",  "unit": "num"},
        {"label": "Best ROE",           "value": "PETR4 (15,00%)","unit": "pct"},
        {"label": "Best Div Yield",     "value": "PETR4 (12,00%)","unit": "pct"},
        {"label": "Cheapest EV/EBITDA", "value": "VALE3 (3,80)",  "unit": "num"},
    ],
}


class TestComparisonDashboardAdapter:
    """Tests for the comparison_dashboard adapter (consumes comparison.dashboard())."""

    def test_returns_5_tabs(self):
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        assert out["company"] == "PETR4 vs VALE3"
        assert len(out["tabs"]) == 5
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Valuation", "Financials", "Dividends", "Growth"]

    def test_top_level_kpis_present(self):
        """4 KPI cards at the top level with exact labels."""
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        assert len(out["kpis"]) == 4
        labels = [k["label"] for k in out["kpis"]]
        assert labels == [
            "Cheapest P/L", "Best ROE", "Best Div Yield", "Cheapest EV/EBITDA",
        ]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them as '<ticker> (<fmt>)')."""
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # num KPIs end with a number, pct KPIs end with %.
        cheapest_pl = next(k for k in out["kpis"] if k["label"] == "Cheapest P/L")
        assert cheapest_pl["value"].startswith("VALE3")
        assert cheapest_pl["format"] == "num"
        best_roe = next(k for k in out["kpis"] if k["label"] == "Best ROE")
        assert best_roe["value"].startswith("PETR4")
        assert best_roe["format"] == "pct"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Compared Tickers table
        + Per-Ticker Errors table)."""
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Compared Tickers", "Per-Ticker Errors (best-effort)"]
        tickers_sec = overview["sections"][0]
        assert tickers_sec["type"] == "table"
        assert tickers_sec["columns"] == ["Ticker", "Setor"]
        assert len(tickers_sec["rows"]) == 2

    def test_valuation_tab_passes_through_table(self):
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        valuation_tab = next(t for t in out["tabs"] if t["name"] == "Valuation")
        sec = valuation_tab["sections"][0]
        assert sec["type"] == "table"
        assert "P/L" in sec["columns"]
        assert "EV/EBITDA" in sec["columns"]
        # Format specs preserved.
        assert sec["formats"]["P/L"] == "num"

    def test_growth_tab_passes_through_table(self):
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        growth_tab = next(t for t in out["tabs"] if t["name"] == "Growth")
        sec = growth_tab["sections"][0]
        assert sec["type"] == "table"
        assert "Receita QoQ" in sec["columns"]
        assert sec["formats"]["Receita QoQ"] == "pct_raw"

    def test_error_renders_status_table(self):
        out = apply_adapter("comparison_dashboard",
                            {"status": "error", "error": "tickers required"})
        assert out["sections"][0]["title"] == "Comparison Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "tickers required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (side_by_side failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("comparison_dashboard",
                            {"status": "ok", "tickers": ["PETR4", "VALE3"]})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Comparison Dashboard"

    def test_company_uses_tickers_joined(self):
        """Adapter joins tickers with ' vs ' for the report tool's company field."""
        out = apply_adapter("comparison_dashboard", COMPARISON_DASHBOARD)
        assert out["company"] == "PETR4 vs VALE3"


# ── Synthetic dividends.dashboard() result ──────────────────────────────────
# Mirrors the shape produced by skills/cvm/dividends/modes/dashboard.py:
#   {"status": "ok", "company": ..., "tabs": [...], "kpis": [...]}
# 3 tabs: Overview (Summary text) / History (B3 events table) / Annual (DVA
# 7.08.04.* per fiscal year table).
# 4 top-level KPI cards (Total Dividends Paid, Dividend Yield, Payout Ratio,
# Last Payment Date) with values pre-formatted by report.py via apply_fmt.

DIVIDENDS_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"title": "Summary", "type": "text",
                 "text": "Company: PETR4\nTicker: PETR4\nRecent events: 2\n"
                         "Years of history: 2\nLast payment date: 2024-09-15\n"
                         "Payable: available"},
            ],
        },
        {
            "name": "History",
            "sections": [
                {"title": "Histórico de Proventos (B3)", "type": "table",
                 "columns": ["Data Aprovação", "Data Ex", "Data Pagamento",
                             "Valor/Ação", "Tipo", "Relativo a"],
                 "rows": [
                     ["2024-08-15", "2024-08-10", "2024-09-15", 0.35, "JCP", "2T2024"],
                     ["2024-04-15", "2024-04-10", "2024-05-15", 1.55, "Dividendo", "1T2024"],
                 ],
                 "formats": {"Valor/Ação": "brl_full",
                             "Data Aprovação": "text", "Data Ex": "text",
                             "Data Pagamento": "text", "Tipo": "text",
                             "Relativo a": "text"},
                 "note": "2 evento(s) recente(s). Valor/Ação em R$. "
                         "Tipo distingue Dividendo de JCP."},
            ],
        },
        {
            "name": "Annual",
            "sections": [
                {"title": "Proventos Anuais Declarados (DVA 7.08.04.*)",
                 "type": "table",
                 "columns": ["Ano", "Dividendos", "JCP", "Total Remuneração"],
                 "rows": [
                     ["2023", 35000000000000.0, 15000000000000.0, 50000000000000.0],
                     ["2022", 30000000000000.0, None, 45000000000000.0],
                 ],
                 "formats": {"Ano": "text", "Dividendos": "brl", "JCP": "brl",
                             "Total Remuneração": "brl"},
                 "note": "Totais anuais declarados em BRL por exercício social."},
            ],
        },
    ],
    "kpis": [
        {"label": "Total Dividends Paid", "value": "R$ 50,00 B", "unit": "BRL"},
        {"label": "Dividend Yield",       "value": "—",          "unit": "pct"},
        {"label": "Payout Ratio",         "value": "—",          "unit": "pct"},
        {"label": "Last Payment Date",    "value": "2024-09-15", "unit": "date"},
    ],
}


class TestDividendsDashboardAdapter:
    """Tests for the dividends_dashboard adapter (consumes dividends.dashboard())."""

    def test_returns_3_tabs(self):
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "History", "Annual"]

    def test_top_level_kpis_present(self):
        """4 KPI cards at the top level with exact labels."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        assert len(out["kpis"]) == 4
        labels = [k["label"] for k in out["kpis"]]
        assert labels == [
            "Total Dividends Paid", "Dividend Yield",
            "Payout Ratio", "Last Payment Date",
        ]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt)."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # Total Dividends Paid -> pre-formatted BRL string with "R$" prefix.
        total_paid = next(k for k in out["kpis"] if k["label"] == "Total Dividends Paid")
        assert total_paid["value"].startswith("R$")
        assert total_paid["format"] == "brl"
        # Dividend Yield + Payout Ratio -> dash (no price/net income in summary).
        dy = next(k for k in out["kpis"] if k["label"] == "Dividend Yield")
        assert dy["value"] == "—"
        assert dy["format"] == "pct"
        pr = next(k for k in out["kpis"] if k["label"] == "Payout Ratio")
        assert pr["value"] == "—"
        assert pr["format"] == "pct"
        # Last Payment Date -> ISO date string passes through as text.
        lpd = next(k for k in out["kpis"] if k["label"] == "Last Payment Date")
        assert lpd["value"] == "2024-09-15"
        assert lpd["format"] == "text"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Company: PETR4" in summary_sec["text"]
        assert "Recent events: 2" in summary_sec["text"]

    def test_history_tab_passes_through_table(self):
        """History tab table passes through verbatim."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        history_tab = next(t for t in out["tabs"] if t["name"] == "History")
        assert len(history_tab["sections"]) == 1
        sec = history_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Histórico de Proventos (B3)"
        assert sec["columns"] == [
            "Data Aprovação", "Data Ex", "Data Pagamento",
            "Valor/Ação", "Tipo", "Relativo a",
        ]
        # Two synthetic events.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Valor/Ação"] == "brl_full"

    def test_annual_tab_passes_through_table(self):
        """Annual tab table passes through verbatim."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        annual_tab = next(t for t in out["tabs"] if t["name"] == "Annual")
        assert len(annual_tab["sections"]) == 1
        sec = annual_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Proventos Anuais Declarados (DVA 7.08.04.*)"
        assert sec["columns"] == ["Ano", "Dividendos", "JCP", "Total Remuneração"]
        # Two fiscal years.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Dividendos"] == "brl"
        assert sec["formats"]["Total Remuneração"] == "brl"

    def test_error_renders_status_table(self):
        out = apply_adapter("dividends_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Dividends Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (summary() failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("dividends_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Dividends Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("dividends_dashboard", DIVIDENDS_DASHBOARD)
        assert out["company"] == "PETR4"


# ── Synthetic financials.dashboard() result ─────────────────────────────────
# [v1.12] Updated for the 7-tab dashboard layout: Overview / Indicadores /
# Crescimento / Balanço (subtabs) / DRE / DFC / DVA. Sections carry their
# `type` field so the financials_dashboard adapter passes them through.

FINANCIALS_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "kpis": [
        {"label": "Receita (TTM)",          "value": "R$ 500,00 B", "unit": "BRL"},
        {"label": "EBITDA",                  "value": "R$ 230,00 B", "unit": "BRL"},
        {"label": "Lucro Líquido",           "value": "R$ 120,00 B", "unit": "BRL"},
        {"label": "ROE",                      "value": "30,00%",      "unit": "ratio"},
        {"label": "ROIC",                     "value": "18,00%",      "unit": "ratio"},
        {"label": "Dívida Líquida/EBITDA",    "value": "0,82",        "unit": "x"},
    ],
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"type": "text", "text": "Período mais recente: 2023."},
                {"title": "Latest Annual Summary",
                 "type": "table",
                 "columns": ["Indicador", "Valor"],
                 "rows": [["Receita Líquida", "R$ 500,00 B"],
                          ["EBITDA", "R$ 230,00 B"],
                          ["Lucro Líquido", "R$ 120,00 B"]]},
                {"title": "Data Freshness",
                 "type": "table",
                 "columns": ["Database", "Last Updated"],
                 "rows": [["dfp", "2024-01-15"], ["itr", "2024-01-15"]]},
            ],
        },
        {
            "name": "Indicadores",
            "sections": [
                {"title": "Indicadores (as of 2024-01-15)",
                 "type": "ratio_grid",
                 "categories": [
                     {"label": "Rentabilidade", "items": [
                         {"label": "ROE", "value": "30,00%"},
                         {"label": "ROA", "value": "15,00%"},
                         {"label": "ROIC", "value": "18,00%"},
                     ]},
                     {"label": "Liquidez", "items": [
                         {"label": "Liquidez Corrente", "value": "1,50"},
                         {"label": "Liquidez Seca", "value": "1,10"},
                     ]},
                     {"label": "Endividamento", "items": [
                         {"label": "Dívida/PL", "value": "93,00%"},
                         {"label": "Dív. Líq/EBITDA", "value": "0,82"},
                     ]},
                 ]},
            ],
        },
        {
            "name": "Crescimento",
            "sections": [
                {"title": "Growth Metrics (3M / 1Y / 5Y)",
                 "type": "table",
                 "columns": ["Métrica", "3M", "1Y", "5Y"],
                 "rows": [
                     ["Receita Líquida", "—", "11,11%", "25,00%"],
                     ["Lucro Bruto", "—", "10,00%", "—"],
                     ["Lucro Líquido", "—", "20,00%", "—"],
                 ]},
                {"type": "chart",
                 "chart_data": {
                    "type": "bar",
                    "data": {
                        "labels": ["Receita Líquida", "Lucro Bruto", "Lucro Líquido"],
                        "datasets": [
                            {"label": "1Y", "data": [11.11, 10.0, 20.0],
                             "backgroundColor": "#22c55e"},
                            {"label": "5Y", "data": [25.0, None, None],
                             "backgroundColor": "#3b82f6"},
                        ],
                    },
                    "options": {"responsive": True, "maintainAspectRatio": False},
                 }},
            ],
        },
        {
            "name": "Balanço",
            "sections": [
                {"type": "subtabs", "tabs": [
                    {"name": "BPA", "sections": [
                        {"title": "Ativo — 2023-12-31",
                         "type": "table",
                         "columns": ["Código", "Descrição", "Valor (BRL)"],
                         "rows": [
                             ["1", "Ativo Total", "R$ 800,00 B"],
                             ["1.01.01", "Caixa", "R$ 34,00 B"],
                         ]},
                    ]},
                    {"name": "BPP", "sections": [
                        {"title": "Passivo — 2023-12-31",
                         "type": "table",
                         "columns": ["Código", "Descrição", "Valor (BRL)"],
                         "rows": [
                             ["2.03", "Patrimônio Líquido", "R$ 400,00 B"],
                             ["2.01.04", "Dívida Circulante", "R$ 371,00 B"],
                         ]},
                    ]},
                ]},
            ],
        },
        {
            "name": "DRE",
            "sections": [
                {"title": "DRE — 2023-12-31",
                 "type": "table",
                 "columns": ["Código", "Descrição", "Valor (BRL)"],
                 "rows": [
                     ["3.01", "Receita Líquida", "R$ 500,00 B"],
                     ["3.03", "Lucro Bruto", "R$ 200,00 B"],
                     ["3.05", "EBIT", "R$ 200,00 B"],
                     ["3.11", "Lucro Líquido", "R$ 120,00 B"],
                 ]},
                {"type": "chart",
                 "chart_data": {
                    "type": "line",
                    "data": {
                        "labels": ["2019", "2020", "2021", "2022", "2023"],
                        "datasets": [
                            {"label": "Marg. Bruta", "data": [40, 41, 39, 40, 40],
                             "borderColor": "#22c55e", "fill": False},
                            {"label": "Marg. EBITDA", "data": [44, 45, 47, 46, 46],
                             "borderColor": "#f59e0b", "fill": False},
                        ],
                    },
                    "options": {"responsive": True, "maintainAspectRatio": False},
                 }},
            ],
        },
        {
            "name": "DFC",
            "sections": [
                {"title": "DFC — 2023-12-31",
                 "type": "table",
                 "columns": ["Código", "Descrição", "Valor (BRL)"],
                 "rows": [
                     ["6.01", "FCO", "R$ 180,00 B"],
                     ["6.02", "FCI", "-R$ 80,00 B"],
                     ["6.03", "FCF", "R$ 100,00 B"],
                 ]},
                {"type": "chart",
                 "chart_data": {
                    "type": "bar",
                    "data": {
                        "labels": ["2019", "2020", "2021", "2022", "2023"],
                        "datasets": [
                            {"label": "FCO", "data": [150, 160, 170, 175, 180],
                             "backgroundColor": "#22c55e"},
                            {"label": "FCI", "data": [-60, -70, -75, -78, -80],
                             "backgroundColor": "#ef4444"},
                            {"label": "FCF", "data": [80, 85, 90, 95, 100],
                             "backgroundColor": "#3b82f6"},
                        ],
                    },
                    "options": {"responsive": True, "maintainAspectRatio": False,
                                "scales": {"x": {"stacked": True},
                                           "y": {"stacked": True}}},
                 }},
            ],
        },
        {
            "name": "DVA",
            "sections": [
                {"title": "DVA — 2023-12-31",
                 "type": "table",
                 "columns": ["Código", "Descrição", "Valor (BRL)"],
                 "rows": [
                     ["7", "Valor Adicionado Total", "R$ 200,00 B"],
                     ["7.08.04", "Remuneração Capitais Próprios", "R$ 60,00 B"],
                 ]},
                {"type": "chart",
                 "chart_data": {
                    "type": "doughnut",
                    "data": {
                        "labels": ["Acionistas"],
                        "datasets": [{"label": "Distribuição de Riqueza",
                                       "data": [60_000_000_000],
                                       "backgroundColor": ["#3b82f6"]}],
                    },
                    "options": {"responsive": True, "maintainAspectRatio": False},
                 }},
            ],
        },
    ],
}


class TestFinancialsDashboardAdapter:
    """[v1.12] Tests for the financials_dashboard adapter — 7-tab payload."""

    def test_returns_7_tabs(self):
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 7
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Indicadores", "Crescimento",
                         "Balanço", "DRE", "DFC", "DVA"]

    def test_overview_kpis_pulled_to_top_level(self):
        """The top-level `kpis` field should have 6 KPI cards (v1.12 labels)."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        assert len(out["kpis"]) == 6
        labels = [k["label"] for k in out["kpis"]]
        assert "Receita (TTM)" in labels
        assert "ROE" in labels
        assert "ROIC" in labels

    def test_overview_kpis_formatted_by_unit(self):
        """KPI values that are already strings (pre-formatted) pass through; raw
        numbers would be formatted via the unit->spec map."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        receita = next(k for k in out["kpis"] if k["label"] == "Receita (TTM)")
        # BRL -> compact format R$ X,XX B (pre-formatted in the synthetic)
        assert "R$" in receita["value"]
        assert receita["format"] == "brl"
        roe = next(k for k in out["kpis"] if k["label"] == "ROE")
        # ratio -> pct format XX,XX%
        assert roe["value"].endswith("%")
        assert roe["format"] == "pct"

    def test_dre_tab_has_table_and_margin_chart(self):
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        dre_tab = next(t for t in out["tabs"] if t["name"] == "DRE")
        titles = [s.get("title", "") for s in dre_tab["sections"]]
        assert any("DRE" in t for t in titles)
        types = [s.get("type") for s in dre_tab["sections"]]
        assert "table" in types
        assert "chart" in types

    def test_balanco_tab_uses_subtabs(self):
        """The Balanço tab should be a type=subtabs section with BPA + BPP."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        balanco_tab = next(t for t in out["tabs"] if t["name"] == "Balanço")
        assert len(balanco_tab["sections"]) == 1
        sec = balanco_tab["sections"][0]
        assert sec["type"] == "subtabs"
        sub_names = [t["name"] for t in sec["tabs"]]
        assert sub_names == ["BPA", "BPP"]

    def test_indicadores_tab_is_ratio_grid_section(self):
        """The Indicadores tab should produce a section with type=ratio_grid."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        indic_tab = next(t for t in out["tabs"] if t["name"] == "Indicadores")
        assert len(indic_tab["sections"]) == 1
        sec = indic_tab["sections"][0]
        assert sec["type"] == "ratio_grid"
        # categories should be a list of {label, items}
        assert isinstance(sec["categories"], list)
        cat_labels = [c["label"] for c in sec["categories"]]
        assert "Rentabilidade" in cat_labels  # profitability -> PT-BR
        assert "Liquidez" in cat_labels        # liquidity
        assert "Endividamento" in cat_labels   # leverage

    def test_ratio_grid_items_have_label_and_value(self):
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        indic_tab = next(t for t in out["tabs"] if t["name"] == "Indicadores")
        sec = indic_tab["sections"][0]
        profitability = next(c for c in sec["categories"] if c["label"] == "Rentabilidade")
        assert len(profitability["items"]) > 0
        first_item = profitability["items"][0]
        assert "label" in first_item
        assert "value" in first_item
        # ROE value should be pct-formatted
        roe_item = next(i for i in profitability["items"] if i["label"] == "ROE")
        assert roe_item["value"].endswith("%")

    def test_crescimento_tab_has_table_and_chart(self):
        """The Crescimento tab should have a growth table + a bar chart."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        cresc_tab = next(t for t in out["tabs"] if t["name"] == "Crescimento")
        types = [s.get("type") for s in cresc_tab["sections"]]
        assert "table" in types
        assert "chart" in types

    def test_dva_tab_has_table_and_doughnut_chart(self):
        """The DVA tab should have a table + a doughnut chart."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        dva_tab = next(t for t in out["tabs"] if t["name"] == "DVA")
        types = [s.get("type") for s in dva_tab["sections"]]
        assert "table" in types
        assert "chart" in types
        chart_sec = next(s for s in dva_tab["sections"] if s.get("type") == "chart")
        assert chart_sec["chart_data"]["type"] == "doughnut"

    def test_error_renders_status_table(self):
        out = apply_adapter("financials_dashboard",
                            {"status": "not_found", "error": "company not found"})
        assert out["sections"][0]["title"] == "Financials Dashboard"

    def test_freshness_section_converted_to_table(self):
        """The Overview tab's freshness section should be a small table."""
        out = apply_adapter("financials_dashboard", FINANCIALS_DASHBOARD)
        overview_tab = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s.get("title", "") for s in overview_tab["sections"]]
        assert "Data Freshness" in titles
        freshness_sec = next(s for s in overview_tab["sections"]
                             if s.get("title") == "Data Freshness")
        assert freshness_sec["type"] == "table"
        assert "Database" in freshness_sec["columns"]
        assert "Last Updated" in freshness_sec["columns"]


# ── Synthetic bpa/bpp/dre/dfc/dva standalone-mode results ────────────────────

FINANCIALS_STATEMENT_DRE = {
    "status": "ok",
    "company": "PETROLEO BRASILEIRO S.A.",
    "period_type": "annual",
    "statement": "DRE",
    "grupo_filter": "DRE",
    "periods": [
        {
            "data_fim_exerc": "2023-12-31", "meses": 12,
            "period": "2023", "year": 2023, "quarter": None,
            "accounts": {
                "3.01": {"label": "Receita Líquida",  "section": "DRE",
                         "valor_brl": 500_000_000_000},
                "3.03": {"label": "Lucro Bruto",      "section": "DRE",
                         "valor_brl": 200_000_000_000},
                "3.05": {"label": "EBIT",             "section": "DRE",
                         "valor_brl": 200_000_000_000},
                "3.11": {"label": "Lucro Líquido",    "section": "DRE",
                         "valor_brl": 120_000_000_000},
            },
        },
    ],
}

FINANCIALS_STATEMENT_DVA = {
    "status": "ok",
    "company": "PETROLEO BRASILEIRO S.A.",
    "period_type": "annual",
    "statement": "DVA",
    "grupo_filter": "DVA",
    "periods": [
        {
            "data_fim_exerc": "2023-12-31", "meses": 12,
            "period": "2023", "year": 2023, "quarter": None,
            "accounts": {
                "7":       {"label": "Valor Adicionado Total",
                            "section": "Geração",      "valor_brl": 200_000_000_000},
                "8.01":    {"label": "Pessoal",
                            "section": "Distribuição", "valor_brl":  80_000_000_000},
                "8.02":    {"label": "Governo",
                            "section": "Distribuição", "valor_brl":  40_000_000_000},
                "8.03":    {"label": "Credores",
                            "section": "Distribuição", "valor_brl":  20_000_000_000},
                "8.04":    {"label": "Acionistas",
                            "section": "Distribuição", "valor_brl":  60_000_000_000},
            },
        },
    ],
}


class TestFinancialsStatementAdapter:
    """[v1.12] Tests for the financials_statement adapter — generic table
    adapter that consumes any of the 5 standalone statement modes (bpa /
    bpp / dre / dfc / dva)."""

    def test_dre_returns_one_section_with_table(self):
        out = apply_adapter("financials_statement", FINANCIALS_STATEMENT_DRE)
        assert out["company"] == "PETROLEO BRASILEIRO S.A."
        # DRE has a single section ("DRE") since all accounts share section.
        assert len(out["sections"]) == 1
        sec = out["sections"][0]
        assert sec["type"] == "table"
        assert sec["columns"] == ["Código", "Descrição", "Valor (BRL)"]
        # 4 DRE accounts.
        assert len(sec["rows"]) == 4
        # First row: codigo "3.01", label "Receita Líquida", value formatted.
        assert sec["rows"][0][0] == "3.01"
        assert sec["rows"][0][1] == "Receita Líquida"
        # BRL formatting → "R$ 500,00 B"
        assert "R$" in sec["rows"][0][2]

    def test_dva_groups_by_section_generation_vs_distribution(self):
        """DVA statement groups accounts into Geração + Distribuição sections."""
        out = apply_adapter("financials_statement", FINANCIALS_STATEMENT_DVA)
        section_titles = [s["title"] for s in out["sections"]]
        assert "Geração" in section_titles
        assert "Distribuição" in section_titles
        # Distribuição section has 4 accounts.
        dist = next(s for s in out["sections"] if s["title"] == "Distribuição")
        assert len(dist["rows"]) == 4
        # Geração section has 1 account (the total wealth).
        gen = next(s for s in out["sections"] if s["title"] == "Geração")
        assert len(gen["rows"]) == 1
        assert gen["rows"][0][0] == "7"

    def test_kpis_carry_statement_label_and_period(self):
        """Top-level KPI strip shows the statement label + period + account count."""
        out = apply_adapter("financials_statement", FINANCIALS_STATEMENT_DRE)
        labels = [k["label"] for k in out["kpis"]]
        assert "Demonstração" in labels
        assert "Período" in labels
        assert "Contas" in labels
        demo = next(k for k in out["kpis"] if k["label"] == "Demonstração")
        assert "Demonstração do Resultado" in demo["value"]
        contas = next(k for k in out["kpis"] if k["label"] == "Contas")
        assert contas["value"] == 4

    def test_error_renders_status_table(self):
        """A non-ok result renders as a status table, not a crash."""
        out = apply_adapter("financials_statement",
                            {"status": "not_found", "error": "no data",
                             "statement": "DRE"})
        assert out["sections"][0]["title"] == "Demonstração do Resultado do Exercício"
        assert out["sections"][0]["rows"][0] == ["not_found", "no data"]

    def test_empty_periods_renders_error(self):
        """An ok status with no periods renders an error (not a crash)."""
        out = apply_adapter("financials_statement",
                            {"status": "ok", "company": "X", "statement": "BPA",
                             "periods": []})
        assert "sections" in out
        # Should mention no data / not_found.
        assert out["sections"][0]["rows"][0][0] == "not_found"

    def test_empty_accounts_renders_error(self):
        """An ok status with a period but no accounts renders an error."""
        out = apply_adapter("financials_statement",
                            {"status": "ok", "company": "X", "statement": "BPA",
                             "periods": [{"data_fim_exerc": "2023-12-31",
                                          "accounts": {}}]})
        assert "sections" in out
        assert out["sections"][0]["rows"][0][0] == "not_found"


# ── Synthetic valuation.ratios() result ─────────────────────────────────────

VALUATION_DASHBOARD_INPUT = {
    "status": "ok",
    "ticker": "PETR4",
    "ratios": {
        "price": 38.5, "price_date": "2024-01-15", "price_source": "investsite",
        "total_shares": 13e9, "market_cap": 500.5e9,
        "ev": 570.5e9, "ebitda": 85e9, "ebitda_method": "ebit+da",
        "lucro_liquido": 120e9, "receita_liquida": 280e9,
        "patrimonio_liquido": 350e9, "divida_bruta": 100e9, "caixa": 30e9,
        "p_l": 4.17, "p_vpa": 1.43, "p_ebit": 7.15, "p_fco": 6.26, "p_fcf": 10.01,
        "psr": 1.79, "ev_ebitda": 6.71, "ev_sales": 2.05, "ev_fcf": 11.41,
        "dividend_yield": 0.048, "dpa": 0.048,
        "divida_liquida_ebitda": 0.82,
        # From compute_all_ratios():
        "roe": 0.28, "roa": 0.15, "roic": 0.18,
        "gross_margin": 0.35, "operating_margin": 0.25, "net_margin": 0.20,
        "ebitda_margin": 0.30, "ocf_margin": 0.286, "fcf_margin": 0.179,
        "cash_ratio": 0.30, "current_ratio": 1.5, "quick_ratio": 1.10,
        "working_capital": 50e9,
        "debt_equity": 0.29, "net_debt_ebitda": 0.82,
        "interest_coverage": 8.0, "cash_flow_to_debt": 0.80,
        "asset_turnover": 0.35, "inventory_turnover": 5.0,
        "receivables_turnover": 8.0, "fixed_asset_turnover": 0.80,
        "capex_revenue": 0.05,
        "retention_ratio": 0.50, "sustainable_growth": 0.14,
        "graham_number": 75.0, "price_to_tangible_book": 1.55,
        "effective_tax_rate": 0.34,
    },
    "sources": {},
}


class TestValuationDashboardAdapter:
    """[v1.5] Tests for the valuation_dashboard adapter."""

    def test_returns_5_tabs(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 5
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Multiples", "Profitability",
                         "Liquidity & Leverage", "Efficiency & Growth"]

    def test_overview_kpis_present(self):
        """Top-level KPIs: P/L, P/VPA, EV/EBITDA, Div Yield, Market Cap, ROE."""
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        assert len(out["kpis"]) == 6
        labels = [k["label"] for k in out["kpis"]]
        assert "P/L" in labels
        assert "P/VPA" in labels
        assert "EV/EBITDA" in labels
        assert "Div Yield" in labels
        assert "Market Cap" in labels
        assert "ROE" in labels

    def test_overview_kpis_preformatted(self):
        """KPI values are pre-formatted strings (apply_fmt applied)."""
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        pl = next(k for k in out["kpis"] if k["label"] == "P/L")
        # num spec -> "4,17" (BR separator)
        assert "," in pl["value"]
        # Market Cap -> brl compact -> contains "R$"
        mcap = next(k for k in out["kpis"] if k["label"] == "Market Cap")
        assert "R$" in mcap["value"]
        # Div Yield -> pct -> ends with %
        dy = next(k for k in out["kpis"] if k["label"] == "Div Yield")
        assert dy["value"].endswith("%")

    def test_overview_tab_has_key_value_table(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        overview_tab = next(t for t in out["tabs"] if t["name"] == "Overview")
        assert len(overview_tab["sections"]) >= 1
        sec = overview_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["columns"] == ["Indicador", "Valor"]
        # Should include headline metrics
        all_rows_text = " ".join(str(r) for r in sec["rows"])
        assert "Market Cap" in all_rows_text
        assert "P/L" in all_rows_text

    def test_multiples_tab_has_all_9_multiples(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        multiples_tab = next(t for t in out["tabs"] if t["name"] == "Multiples")
        sec = multiples_tab["sections"][0]
        labels_in_table = [r[0] for r in sec["rows"]]
        for expected in ("P/L", "P/VPA", "P/EBIT", "P/FCO", "P/FCF",
                         "PSR", "EV/EBITDA", "EV/Sales", "EV/FCF"):
            assert expected in labels_in_table, f"Missing multiple: {expected}"

    def test_profitability_tab_has_roe_roa_roic_margins(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        profitability_tab = next(t for t in out["tabs"] if t["name"] == "Profitability")
        sec = profitability_tab["sections"][0]
        labels_in_table = [r[0] for r in sec["rows"]]
        for expected in ("ROE", "ROA", "ROIC", "Marg. Bruta",
                         "Marg. Líquida", "Marg. EBITDA"):
            assert expected in labels_in_table, f"Missing profitability metric: {expected}"

    def test_liquidity_leverage_tab_has_all_metrics(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        ll_tab = next(t for t in out["tabs"] if t["name"] == "Liquidity & Leverage")
        sec = ll_tab["sections"][0]
        labels_in_table = [r[0] for r in sec["rows"]]
        for expected in ("Liquidez Corrente", "Liquidez Seca", "Liquidez Imediata",
                         "Dívida/PL", "Dív. Líq/EBITDA", "Cobertura Juros"):
            assert expected in labels_in_table, f"Missing liquidity/leverage metric: {expected}"

    def test_efficiency_growth_tab_has_all_metrics(self):
        out = apply_adapter("valuation_dashboard", VALUATION_DASHBOARD_INPUT)
        eg_tab = next(t for t in out["tabs"] if t["name"] == "Efficiency & Growth")
        sec = eg_tab["sections"][0]
        labels_in_table = [r[0] for r in sec["rows"]]
        for expected in ("Giro do Ativo", "Giro Estoque",
                         "Taxa de Retenção", "Crescimento Sustentável",
                         "Taxa de Tributo Efetiva"):
            assert expected in labels_in_table, f"Missing efficiency/growth metric: {expected}"

    def test_summary_input_adds_availability_section(self):
        """If the input has data_availability (summary() was called), the
        Overview tab should include a Data Source Availability section."""
        result = dict(VALUATION_DASHBOARD_INPUT)
        result["data_availability"] = {
            "price": "ok", "dfp_ttm": "ok", "fre_shares": "ok",
        }
        out = apply_adapter("valuation_dashboard", result)
        overview_tab = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s.get("title", "") for s in overview_tab["sections"]]
        assert "Data Source Availability" in titles

    def test_error_renders_status_table(self):
        out = apply_adapter("valuation_dashboard",
                            {"status": "error", "error": "price unavailable"})
        assert out["sections"][0]["title"] == "Valuation Dashboard"

    def test_missing_ratios_renders_error(self):
        """If the result has no ratios dict, the adapter should error gracefully."""
        out = apply_adapter("valuation_dashboard",
                            {"status": "ok", "ticker": "PETR4"})
        # Falls through to _error_table (no ratios to render)
        assert "sections" in out
        assert out["sections"][0]["title"] == "Valuation Dashboard"


# ── Synthetic governance.dashboard() result ──────────────────────────────────

GOVERNANCE_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {
                    "title": "Summary",
                    "type": "text",
                    "text": (
                        "Company: PETR4\n"
                        "CNPJ: 33000167000101\n"
                        "Data de Referência: 2025-06-30\n"
                        "Total de Práticas: 2\n"
                        "Adotadas (Sim): 1\n"
                        "Parcialmente: 0\n"
                        "Não Adotadas: 1\n"
                        "Nível de Conformidade: Médio"
                    ),
                },
            ],
        },
        {
            "name": "Practices",
            "sections": [
                {
                    "title": "Governance Practices (2 practices)",
                    "type": "table",
                    "columns": ["Item", "Capítulo", "Princípio",
                                "Prática Recomendada", "Adotada", "Explicação"],
                    "rows": [
                        ["1.1", "Conselho", "Independência",
                         "Diretoria independente", "Sim",
                         "Aplicada integralmente"],
                        ["2.1", "Transparência", "Divulgação",
                         "Transações relacionadas", "Não", "Não aplicável"],
                    ],
                    "formats": {
                        "Item": "text", "Capítulo": "text", "Princípio": "text",
                        "Prática Recomendada": "text", "Adotada": "text",
                        "Explicação": "text",
                    },
                },
            ],
        },
        {
            "name": "By Chapter",
            "sections": [
                {
                    "title": "Governance by Chapter (2 chapters)",
                    "type": "table",
                    "columns": ["Capítulo", "Total", "Adotadas",
                                "Parciais", "Não Adotadas", "Score %"],
                    "rows": [
                        ["Conselho", 1, 1, 0, 0, "100,00%"],
                        ["Transparência", 1, 0, 0, 1, "0,00%"],
                    ],
                    "formats": {
                        "Capítulo": "text", "Total": "int", "Adotadas": "int",
                        "Parciais": "int", "Não Adotadas": "int", "Score %": "text",
                    },
                },
            ],
        },
    ],
    "kpis": [
        {"label": "Governance Score",  "value": "50,00%", "unit": "pct"},
        {"label": "Practices Count",   "value": "2",       "unit": "int"},
        {"label": "Compliance Level",  "value": "Médio",   "unit": "text"},
    ],
}


class TestGovernanceDashboardAdapter:
    """[v1.8] Tests for the governance_dashboard adapter."""

    def test_returns_3_tabs(self):
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Practices", "By Chapter"]

    def test_top_level_kpis_present(self):
        """3 KPI cards at the top level with exact labels."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        assert len(out["kpis"]) == 3
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["Governance Score", "Practices Count", "Compliance Level"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # Governance Score -> pre-formatted pct string with %.
        score = next(k for k in out["kpis"] if k["label"] == "Governance Score")
        assert score["value"].endswith("%")
        assert score["format"] == "pct"
        # Practices Count -> pre-formatted int string "2".
        count = next(k for k in out["kpis"] if k["label"] == "Practices Count")
        assert "2" in count["value"]
        assert count["format"] == "int"
        # Compliance Level -> text label "Médio".
        level = next(k for k in out["kpis"] if k["label"] == "Compliance Level")
        assert level["value"] == "Médio"
        assert level["format"] == "text"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Company: PETR4" in summary_sec["text"]
        assert "Total de Práticas: 2" in summary_sec["text"]
        assert "Nível de Conformidade: Médio" in summary_sec["text"]

    def test_practices_tab_passes_through_table(self):
        """Practices tab table passes through verbatim."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        practices_tab = next(t for t in out["tabs"] if t["name"] == "Practices")
        assert len(practices_tab["sections"]) == 1
        sec = practices_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Governance Practices (2 practices)"
        assert sec["columns"] == [
            "Item", "Capítulo", "Princípio",
            "Prática Recomendada", "Adotada", "Explicação",
        ]
        # Two synthetic practices.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Item"] == "text"
        assert sec["formats"]["Adotada"] == "text"

    def test_by_chapter_tab_passes_through_table(self):
        """By Chapter tab table passes through verbatim."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        chapter_tab = next(t for t in out["tabs"] if t["name"] == "By Chapter")
        assert len(chapter_tab["sections"]) == 1
        sec = chapter_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Governance by Chapter (2 chapters)"
        assert sec["columns"] == [
            "Capítulo", "Total", "Adotadas",
            "Parciais", "Não Adotadas", "Score %",
        ]
        # Two synthetic chapters.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Capítulo"] == "text"
        assert sec["formats"]["Total"] == "int"
        assert sec["formats"]["Score %"] == "text"

    def test_error_renders_status_table(self):
        out = apply_adapter("governance_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Governance Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (sub-calls all failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("governance_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Governance Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("governance_dashboard", GOVERNANCE_DASHBOARD)
        assert out["company"] == "PETR4"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(GOVERNANCE_DASHBOARD)
        result["kpis"] = [
            {"label": "Governance Score", "value": 0.5, "unit": "pct"},
            {"label": "Practices Count", "value": 2, "unit": "int"},
        ]
        out = apply_adapter("governance_dashboard", result)
        score = next(k for k in out["kpis"] if k["label"] == "Governance Score")
        # 0.5 -> "50,00%" via pct spec.
        assert score["value"].endswith("%")
        count = next(k for k in out["kpis"] if k["label"] == "Practices Count")
        # 2 -> "2" via int spec.
        assert "2" in count["value"]


# ── Synthetic historical.dashboard() result ──────────────────────────────────

HISTORICAL_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"title": "Summary", "type": "text",
                 "text": (
                     "Company: PETR4\n"
                     "Metrics covered:\n"
                     "  - P/L: 4,95\n"
                     "  - P/VPA: 1,70\n"
                     "  - EV/EBITDA: 4,50\n"
                     "  - ROE: 20,00%\n"
                     "  - ROIC: 12,00%\n"
                     "  - Div Yield: 9,00%"
                 )},
            ],
        },
        {
            "name": "Percentile Analysis",
            "sections": [
                {"title": "Percentile Analysis (5Y)", "type": "table",
                 "columns": ["Metric", "Current", "Min", "25th", "Median",
                             "75th", "Max", "Percentile", "Interpretation"],
                 "rows": [
                     ["P/L",       4.95, 4.55, 4.63, 4.72, 4.88, 4.95, 83.3,
                      "expensive (above 75th percentile of history)"],
                     ["P/VPA",     1.70, 1.52, 1.55, 1.59, 1.67, 1.70, 83.3,
                      "expensive (above 75th percentile of history)"],
                     ["EV/EBITDA", 4.50, 4.00, 4.10, 4.20, 4.40, 4.50, 83.3,
                      "expensive (above 75th percentile of history)"],
                     ["ROE",       20.0, 15.0, 16.0, 17.0, 19.0, 20.0, 83.3,
                      "expensive (above 75th percentile of history)"],
                     ["ROIC",      12.0, 10.0, 10.5, 11.0, 12.0, 12.5, 83.3,
                      "expensive (above 75th percentile of history)"],
                     ["Div Yield", 9.0,  8.0,  8.2,  8.4,  8.8,  9.0,  83.3,
                      "expensive (above 75th percentile of history)"],
                 ],
                 "formats": {
                     "Metric":         "text",
                     "Current":        "num",
                     "Min":            "num",
                     "25th":           "num",
                     "Median":         "num",
                     "75th":           "num",
                     "Max":            "num",
                     "Percentile":     "num",
                     "Interpretation": "text",
                 },
                 "note": "Where current values sit vs their 5Y historical distribution."},
            ],
        },
        {
            "name": "Trend",
            "sections": [
                {"title": "Trend (Current vs 1Y/3Y averages)", "type": "table",
                 "columns": ["Metric", "Current", "1Y Avg", "1Y Change",
                             "3Y Avg", "3Y Change"],
                 "rows": [
                     ["P/L",       4.95, 4.75, 0.0421, None, None],
                     ["P/VPA",     1.70, 1.61, 0.0559, None, None],
                     ["EV/EBITDA", 4.50, 4.25, 0.0588, None, None],
                     ["ROE",       20.0, 18.0, 0.1111, None, None],
                     ["ROIC",      12.0, 11.0, 0.0909, None, None],
                     ["Div Yield", 9.0,  9.0,  0.0,    None, None],
                 ],
                 "formats": {
                     "Metric":     "text",
                     "Current":    "num",
                     "1Y Avg":     "num",
                     "1Y Change":  "pct",
                     "3Y Avg":     "num",
                     "3Y Change":  "pct",
                 },
                 "note": "Latest value vs 1Y/3Y averages."},
            ],
        },
    ],
    "kpis": [
        {"label": "P/L",       "value": "4,95",   "unit": "ratio"},
        {"label": "P/VPA",     "value": "1,70",   "unit": "ratio"},
        {"label": "EV/EBITDA", "value": "4,50",   "unit": "ratio"},
        {"label": "ROE",       "value": "20,00%", "unit": "pct"},
        {"label": "ROIC",      "value": "12,00%", "unit": "pct"},
        {"label": "Div Yield", "value": "9,00%",  "unit": "pct"},
    ],
}


class TestHistoricalDashboardAdapter:
    """[v1.8] Tests for the historical_dashboard adapter."""

    def test_returns_3_tabs(self):
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Percentile Analysis", "Trend"]

    def test_top_level_kpis_present(self):
        """6 KPI cards at the top level with exact labels."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        assert len(out["kpis"]) == 6
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["P/L", "P/VPA", "EV/EBITDA", "ROE", "ROIC", "Div Yield"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # Ratio-kind KPIs (P/L, P/VPA, EV/EBITDA) -> format=num, no "%" suffix.
        pl = next(k for k in out["kpis"] if k["label"] == "P/L")
        assert "%" not in pl["value"]
        assert pl["format"] == "num"
        ev = next(k for k in out["kpis"] if k["label"] == "EV/EBITDA")
        assert "%" not in ev["value"]
        assert ev["format"] == "num"
        # Pct-kind KPIs (ROE, ROIC, Div Yield) -> format=pct, "%" suffix.
        roe = next(k for k in out["kpis"] if k["label"] == "ROE")
        assert roe["value"].endswith("%")
        assert roe["format"] == "pct"
        dy = next(k for k in out["kpis"] if k["label"] == "Div Yield")
        assert dy["value"].endswith("%")
        assert dy["format"] == "pct"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Company: PETR4" in summary_sec["text"]
        assert "Metrics covered:" in summary_sec["text"]
        # All 6 metric labels appear in the text.
        for label in ("P/L:", "P/VPA:", "EV/EBITDA:", "ROE:", "ROIC:", "Div Yield:"):
            assert label in summary_sec["text"]

    def test_percentile_tab_passes_through_table(self):
        """Percentile Analysis tab table passes through verbatim."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        percentile = next(t for t in out["tabs"] if t["name"] == "Percentile Analysis")
        assert len(percentile["sections"]) == 1
        sec = percentile["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Percentile Analysis (5Y)"
        assert sec["columns"] == [
            "Metric", "Current", "Min", "25th", "Median",
            "75th", "Max", "Percentile", "Interpretation",
        ]
        # 6 metric rows.
        assert len(sec["rows"]) == 6
        # Format specs preserved.
        assert sec["formats"]["Current"] == "num"
        assert sec["formats"]["25th"] == "num"
        assert sec["formats"]["Interpretation"] == "text"

    def test_trend_tab_passes_through_table(self):
        """Trend tab table passes through verbatim."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        trend = next(t for t in out["tabs"] if t["name"] == "Trend")
        assert len(trend["sections"]) == 1
        sec = trend["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Trend (Current vs 1Y/3Y averages)"
        assert sec["columns"] == [
            "Metric", "Current", "1Y Avg", "1Y Change",
            "3Y Avg", "3Y Change",
        ]
        # 6 metric rows.
        assert len(sec["rows"]) == 6
        # Format specs preserved.
        assert sec["formats"]["1Y Change"] == "pct"
        assert sec["formats"]["3Y Change"] == "pct"
        assert sec["formats"]["Current"] == "num"

    def test_error_renders_status_table(self):
        out = apply_adapter("historical_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Historical Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (summary() failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("historical_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Historical Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("historical_dashboard", HISTORICAL_DASHBOARD)
        assert out["company"] == "PETR4"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(HISTORICAL_DASHBOARD)
        result["kpis"] = [
            {"label": "P/L", "value": 4.95, "unit": "ratio"},
            {"label": "ROE", "value": 0.20, "unit": "pct"},
        ]
        out = apply_adapter("historical_dashboard", result)
        pl = next(k for k in out["kpis"] if k["label"] == "P/L")
        # 4.95 -> "4,95" via num spec.
        assert pl["format"] == "num"
        assert "," in pl["value"] or "." in pl["value"]
        roe = next(k for k in out["kpis"] if k["label"] == "ROE")
        # 0.20 -> "20,00%" via pct spec.
        assert roe["value"].endswith("%")
        assert roe["format"] == "pct"


# ── Synthetic screener.dashboard() result ────────────────────────────────────

SCREENER_DASHBOARD = {
    "status": "ok",
    "company": "SUZB3",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {"title": "Summary", "type": "text",
                 "text": (
                     "Setor: Papel e Celulose\n"
                     "Peer Count: 2\n"
                     "Ticker Comparado: SUZB3 (SUZANO S.A.)\n"
                     "Classificação vs Setor: cheap=4, expensive=0, "
                     "above=4, below=0, n/a=0"
                 )},
            ],
        },
        {
            "name": "Peers",
            "sections": [
                {"title": "Sector: Papel e Celulose (2 peers, sorted by P/L cheapest-first)",
                 "type": "table",
                 "columns": ["Ticker", "Preço", "Market Cap", "P/L", "P/VPA",
                             "EV/EBITDA", "ROE", "Div Yield", "Receita Líquida",
                             "EBITDA", "Marg. EBITDA", "Cresc. Receita", "Segmento"],
                 "rows": [
                     ["SUZB3",  42.0, 53_000_000_000, 4.0,  1.2,  6.0,
                      0.295, 0.250, 10_000_000_000, 3_000_000_000, 0.30,
                      0.1111, "Novo Mercado"],
                     ["KLBN11", 17.0, 22_000_000_000, 13.0, 7.0, 20.0,
                      0.118, 0.015, 9_000_000_000,  2_500_000_000, 0.27,
                      0.0500, "Novo Mercado"],
                 ],
                 "formats": {
                     "Ticker": "text", "Preço": "brl_full", "Market Cap": "brl",
                     "P/L": "num", "P/VPA": "num", "EV/EBITDA": "num",
                     "ROE": "pct", "Div Yield": "pct",
                     "Receita Líquida": "brl", "EBITDA": "brl",
                     "Marg. EBITDA": "pct", "Cresc. Receita": "pct",
                     "Segmento": "text",
                 },
                 "note": "2 peer(s) listados para o setor 'Papel e Celulose'."},
            ],
        },
        {
            "name": "Comparison",
            "sections": [
                {"title": "My Ticker vs Sector Medians", "type": "table",
                 "columns": ["Metric", "My Value", "Sector Median",
                             "Delta %", "vs Sector"],
                 "rows": [
                     ["P/L",           "4,00",   "8,50",   "-52,94%", "cheap"],
                     ["P/VPA",         "1,20",   "4,10",   "-70,73%", "cheap"],
                     ["EV/EBITDA",     "6,00",   "13,00",  "-53,85%", "cheap"],
                     ["Dívida/PL",     "0,85",   "1,18",   "-27,66%", "cheap"],
                     ["ROE",           "29,50%", "20,65%", "42,86%",  "above"],
                     ["Div Yield",     "25,00%", "13,25%", "88,68%",  "above"],
                     ["ROA",           "10,00%", "7,00%",  "42,86%",  "above"],
                     ["Marg. Líquida", "25,00%", "17,50%", "42,86%",  "above"],
                 ],
                 "formats": {"Metric": "text", "My Value": "text",
                             "Sector Median": "text", "Delta %": "text",
                             "vs Sector": "text"},
                 "note": "Comparação métrica-a-métrica entre o ticker e a mediana do setor."},
            ],
        },
    ],
    "kpis": [
        {"label": "Median P/L",       "value": "8,50",   "unit": "num"},
        {"label": "Median P/VPA",     "value": "4,10",   "unit": "num"},
        {"label": "Median EV/EBITDA", "value": "13,00",  "unit": "num"},
        {"label": "Median ROE",       "value": "20,65%", "unit": "pct"},
        {"label": "Median Div Yield", "value": "13,25%", "unit": "pct"},
    ],
}


class TestScreenerDashboardAdapter:
    """[v1.1] Tests for the screener_dashboard adapter."""

    def test_returns_3_tabs(self):
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        assert out["company"] == "SUZB3"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Peers", "Comparison"]

    def test_top_level_kpis_present(self):
        """5 KPI cards at the top level with exact labels."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        assert len(out["kpis"]) == 5
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["Median P/L", "Median P/VPA", "Median EV/EBITDA",
                          "Median ROE", "Median Div Yield"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # num-kind KPIs (Median P/L, P/VPA, EV/EBITDA) -> format=num, no "%" suffix.
        pl = next(k for k in out["kpis"] if k["label"] == "Median P/L")
        assert "%" not in pl["value"]
        assert pl["format"] == "num"
        ev = next(k for k in out["kpis"] if k["label"] == "Median EV/EBITDA")
        assert "%" not in ev["value"]
        assert ev["format"] == "num"
        # pct-kind KPIs (Median ROE, Div Yield) -> format=pct, "%" suffix.
        roe = next(k for k in out["kpis"] if k["label"] == "Median ROE")
        assert roe["value"].endswith("%")
        assert roe["format"] == "pct"
        dy = next(k for k in out["kpis"] if k["label"] == "Median Div Yield")
        assert dy["value"].endswith("%")
        assert dy["format"] == "pct"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Setor: Papel e Celulose" in summary_sec["text"]
        assert "Peer Count: 2" in summary_sec["text"]
        assert "Ticker Comparado: SUZB3" in summary_sec["text"]
        assert "Classificação vs Setor:" in summary_sec["text"]

    def test_peers_tab_passes_through_table(self):
        """Peers tab table passes through verbatim."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        peers_tab = next(t for t in out["tabs"] if t["name"] == "Peers")
        assert len(peers_tab["sections"]) == 1
        sec = peers_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"].startswith("Sector: Papel e Celulose")
        assert sec["columns"] == [
            "Ticker", "Preço", "Market Cap", "P/L", "P/VPA", "EV/EBITDA",
            "ROE", "Div Yield", "Receita Líquida", "EBITDA",
            "Marg. EBITDA", "Cresc. Receita", "Segmento",
        ]
        # Two synthetic peers.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Ticker"] == "text"
        assert sec["formats"]["Preço"] == "brl_full"
        assert sec["formats"]["P/L"] == "num"
        assert sec["formats"]["ROE"] == "pct"

    def test_comparison_tab_passes_through_table(self):
        """Comparison tab table passes through verbatim."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        comp_tab = next(t for t in out["tabs"] if t["name"] == "Comparison")
        assert len(comp_tab["sections"]) == 1
        sec = comp_tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "My Ticker vs Sector Medians"
        assert sec["columns"] == ["Metric", "My Value", "Sector Median",
                                  "Delta %", "vs Sector"]
        # 8 metric rows.
        assert len(sec["rows"]) == 8
        # All format specs are text (values pre-formatted via _fmt).
        for col in sec["columns"]:
            assert sec["formats"][col] == "text"

    def test_error_renders_status_table(self):
        out = apply_adapter("screener_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Screener Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (compare() failed before composing tabs),
        the adapter should error gracefully."""
        out = apply_adapter("screener_dashboard",
                            {"status": "ok", "company": "SUZB3"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Screener Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("screener_dashboard", SCREENER_DASHBOARD)
        assert out["company"] == "SUZB3"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(SCREENER_DASHBOARD)
        result["kpis"] = [
            {"label": "Median P/L", "value": 8.5,   "unit": "num"},
            {"label": "Median ROE", "value": 0.2065, "unit": "pct"},
        ]
        out = apply_adapter("screener_dashboard", result)
        pl = next(k for k in out["kpis"] if k["label"] == "Median P/L")
        # 8.5 -> "8,50" via num spec.
        assert pl["format"] == "num"
        assert "," in pl["value"] or "." in pl["value"]
        roe = next(k for k in out["kpis"] if k["label"] == "Median ROE")
        # 0.2065 -> "20,65%" via pct spec.
        assert roe["value"].endswith("%")
        assert roe["format"] == "pct"


# ── Synthetic shareholders.dashboard() result ────────────────────────────────

SHAREHOLDERS_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {
                    "title": "Summary",
                    "type": "text",
                    "text": (
                        "Company: PETROLEO BRASILEIRO S.A.\n"
                        "Data de Referência: 2023-12-31\n"
                        "% Free Float: 71,10%\n"
                        "Total Acionistas: 250.620\n"
                        "PL Total: R$ 500,00 T"
                    ),
                },
            ],
        },
        {
            "name": "Top Shareholders",
            "sections": [
                {
                    "title": "Principais Acionistas (2 acionistas)",
                    "type": "table",
                    "columns": ["Acionista", "% Total", "Qtde Total",
                                "Controlador"],
                    "rows": [
                        ["UNIAO FEDERAL", 28.9, 5000000000, "Sim"],
                        ["BLACKROCK INC",  3.0, 300000000,  "Não"],
                    ],
                    "formats": {
                        "Acionista":   "text",
                        "% Total":     "pct_raw",
                        "Qtde Total":  "int",
                        "Controlador": "text",
                    },
                    "note": "Data de referência: 2023-12-31. Top 5 acionistas por % total.",
                },
            ],
        },
        {
            "name": "Free Float",
            "sections": [
                {
                    "title": "Free Float / Distribuição de Acionistas",
                    "type": "table",
                    "columns": ["% Free Float", "Acionistas PF",
                                "Acionistas PJ", "Acionistas Inst."],
                    "rows": [[71.1, 250000, 500, 120]],
                    "formats": {
                        "% Free Float":     "pct_raw",
                        "Acionistas PF":    "int",
                        "Acionistas PJ":    "int",
                        "Acionistas Inst.": "int",
                    },
                    "note": "Data de referência: 2023-12-31. % Free Float = pct_total_circulacao (ON+PN).",
                },
            ],
        },
        {
            "name": "Equity Structure",
            "sections": [
                {
                    "title": "Composição do PL (2023-12-31)",
                    "type": "table",
                    "columns": ["Componente", "Valor BRL"],
                    "rows": [
                        ["PL Total",            500000000000000.0],
                        ["Capital Social",      200000000000000.0],
                        ["Reservas de Capital",   5000000000000.0],
                        ["Reservas de Lucros",  100000000000000.0],
                        ["Lucros Acumulados",   145000000000000.0],
                        ["Minority Interest",    50000000000000.0],
                    ],
                    "formats": {
                        "Componente": "text",
                        "Valor BRL":  "brl",
                    },
                    "note": "Valores de balanço (snapshot) em BRL por exercício. BPP 2.03.* — Patrimônio Líquido e componentes.",
                },
            ],
        },
    ],
    "kpis": [
        {"label": "% Free Float",     "value": "71,10%",       "unit": "pct_raw"},
        {"label": "Total Acionistas", "value": "250.620",       "unit": "int"},
        {"label": "PL Total",         "value": "R$ 500,00 T",   "unit": "brl"},
    ],
}


class TestShareholdersDashboardAdapter:
    """[v1.1] Tests for the shareholders_dashboard adapter."""

    def test_returns_4_tabs(self):
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 4
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Top Shareholders", "Free Float",
                         "Equity Structure"]

    def test_top_level_kpis_present(self):
        """3 KPI cards at the top level with exact labels."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        assert len(out["kpis"]) == 3
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["% Free Float", "Total Acionistas", "PL Total"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # % Free Float -> pre-formatted pct_raw string with %.
        ff = next(k for k in out["kpis"] if k["label"] == "% Free Float")
        assert ff["value"].endswith("%")
        assert ff["format"] == "pct_raw"
        # Total Acionistas -> pre-formatted int string "250.620".
        ta = next(k for k in out["kpis"] if k["label"] == "Total Acionistas")
        assert "250" in ta["value"]
        assert ta["format"] == "int"
        # PL Total -> pre-formatted brl string "R$ 500,00 T".
        pl = next(k for k in out["kpis"] if k["label"] == "PL Total")
        assert "R$" in pl["value"]
        assert pl["format"] == "brl"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Company: PETROLEO BRASILEIRO S.A." in summary_sec["text"]
        assert "% Free Float: 71,10%" in summary_sec["text"]
        assert "Total Acionistas: 250.620" in summary_sec["text"]
        assert "PL Total: R$ 500,00 T" in summary_sec["text"]

    def test_top_shareholders_tab_passes_through_table(self):
        """Top Shareholders tab table passes through verbatim."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Top Shareholders")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Principais Acionistas (2 acionistas)"
        assert sec["columns"] == ["Acionista", "% Total", "Qtde Total",
                                  "Controlador"]
        # Two synthetic shareholders.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Acionista"] == "text"
        assert sec["formats"]["% Total"] == "pct_raw"
        assert sec["formats"]["Qtde Total"] == "int"
        assert sec["formats"]["Controlador"] == "text"

    def test_free_float_tab_passes_through_table(self):
        """Free Float tab table passes through verbatim (single-row table)."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Free Float")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Free Float / Distribuição de Acionistas"
        assert sec["columns"] == ["% Free Float", "Acionistas PF",
                                  "Acionistas PJ", "Acionistas Inst."]
        # Single row.
        assert len(sec["rows"]) == 1
        # Format specs preserved.
        assert sec["formats"]["% Free Float"] == "pct_raw"
        assert sec["formats"]["Acionistas PF"] == "int"
        assert sec["formats"]["Acionistas Inst."] == "int"

    def test_equity_structure_tab_passes_through_table(self):
        """Equity Structure tab table passes through verbatim (6 component rows)."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Equity Structure")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Composição do PL (2023-12-31)"
        assert sec["columns"] == ["Componente", "Valor BRL"]
        # 6 component rows (one per BPP 2.03.* code).
        assert len(sec["rows"]) == 6
        # First row is PL Total.
        assert sec["rows"][0][0] == "PL Total"
        # Format specs preserved.
        assert sec["formats"]["Componente"] == "text"
        assert sec["formats"]["Valor BRL"] == "brl"

    def test_error_renders_status_table(self):
        out = apply_adapter("shareholders_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Shareholders Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (summary() failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("shareholders_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Shareholders Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("shareholders_dashboard", SHAREHOLDERS_DASHBOARD)
        assert out["company"] == "PETR4"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(SHAREHOLDERS_DASHBOARD)
        result["kpis"] = [
            {"label": "% Free Float",     "value": 71.1,            "unit": "pct_raw"},
            {"label": "Total Acionistas", "value": 250620,         "unit": "int"},
            {"label": "PL Total",         "value": 500000000000000, "unit": "brl"},
        ]
        out = apply_adapter("shareholders_dashboard", result)
        # 71.1 -> "71,10%" via pct_raw spec.
        ff = next(k for k in out["kpis"] if k["label"] == "% Free Float")
        assert ff["value"].endswith("%")
        assert ff["format"] == "pct_raw"
        # 250620 -> "250.620" via int spec.
        ta = next(k for k in out["kpis"] if k["label"] == "Total Acionistas")
        assert "250" in ta["value"]
        assert ta["format"] == "int"
        # 500000000000000 -> "R$ 500,00 T" via brl spec.
        pl = next(k for k in out["kpis"] if k["label"] == "PL Total")
        assert "R$" in pl["value"]
        assert pl["format"] == "brl"


# ── Synthetic insider.dashboard() result ─────────────────────────────────────

INSIDER_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {
                    "title": "Summary",
                    "type": "text",
                    "text": (
                        "Company: PETR4\n"
                        "CNPJ: 33000167000101\n"
                        "Total de Transações: 2\n"
                        "Volume Comprado: R$ 385,00 K\n"
                        "Volume Vendido: R$ 189,00 K\n"
                        "Net Volume: R$ 196,00 K\n"
                        "Sentimento: BUYING"
                    ),
                },
            ],
        },
        {
            "name": "Recent Transactions",
            "sections": [
                {
                    "title": "Insider Transactions (2 recent)",
                    "type": "table",
                    "columns": ["Data", "Cargo", "Tipo", "Ativo",
                                "Qtd", "Preço", "Volume"],
                    "rows": [
                        ["2026-07-15", "Diretor", "Compra", "Ação",
                         10000, 38.5, 385000],
                        ["2026-07-10", "Diretor", "Venda", "Ação",
                         5000, 37.8, 189000],
                    ],
                    "formats": {
                        "Data": "text", "Cargo": "text", "Tipo": "text",
                        "Ativo": "text", "Qtd": "num", "Preço": "brl_full",
                        "Volume": "brl",
                    },
                    "note": "Movimentações recentes de insiders (newest-first).",
                },
            ],
        },
        {
            "name": "By Role",
            "sections": [
                {
                    "title": "Insider Trading by Role (1 roles)",
                    "type": "table",
                    "columns": ["Cargo", "Transações", "Qtd Comprada",
                                "Qtd Vendida", "Vol Comprado",
                                "Vol Vendido", "Net Volume"],
                    "rows": [
                        ["Diretor", 2, 10000, 5000, 385000, 189000, 196000],
                    ],
                    "formats": {
                        "Cargo": "text", "Transações": "int",
                        "Qtd Comprada": "num", "Qtd Vendida": "num",
                        "Vol Comprado": "brl", "Vol Vendido": "brl",
                        "Net Volume": "brl",
                    },
                    "note": "Movimentações agrupadas por cargo (Tipo_Cargo).",
                },
            ],
        },
        {
            "name": "Monthly Net",
            "sections": [
                {
                    "title": "Insider Net Buy/Sell per Month (1 months)",
                    "type": "table",
                    "columns": ["Mês", "Transações", "Comprado", "Vendido",
                                "Vol Comprado", "Vol Vendido", "Net Volume"],
                    "rows": [
                        ["2026-07", 2, 10000, 5000, 385000, 189000, 196000],
                    ],
                    "formats": {
                        "Mês": "text", "Transações": "int",
                        "Comprado": "num", "Vendido": "num",
                        "Vol Comprado": "brl", "Vol Vendido": "brl",
                        "Net Volume": "brl",
                    },
                    "note": "Resumo mensal de compra/venda de insiders.",
                },
            ],
        },
    ],
    "kpis": [
        {"label": "Sentimento",      "value": "BUYING",      "unit": "text"},
        {"label": "Volume Comprado", "value": "R$ 385,00 K", "unit": "brl"},
        {"label": "Volume Vendido",  "value": "R$ 189,00 K", "unit": "brl"},
        {"label": "Net Volume",      "value": "R$ 196,00 K", "unit": "brl"},
    ],
}


class TestInsiderDashboardAdapter:
    """[v1.1] Tests for the insider_dashboard adapter."""

    def test_returns_4_tabs(self):
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 4
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Recent Transactions",
                         "By Role", "Monthly Net"]

    def test_top_level_kpis_present(self):
        """4 KPI cards at the top level with exact labels."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        assert len(out["kpis"]) == 4
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["Sentimento", "Volume Comprado",
                          "Volume Vendido", "Net Volume"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # Sentimento -> "BUYING" pre-formatted text string.
        sent = next(k for k in out["kpis"] if k["label"] == "Sentimento")
        assert sent["value"] == "BUYING"
        assert sent["format"] == "text"
        # Volume Comprado -> "R$ 385,00 K" pre-formatted brl string.
        bought = next(k for k in out["kpis"] if k["label"] == "Volume Comprado")
        assert "R$" in bought["value"]
        assert bought["format"] == "brl"
        # Volume Vendido -> "R$ 189,00 K" pre-formatted brl string.
        sold = next(k for k in out["kpis"] if k["label"] == "Volume Vendido")
        assert "R$" in sold["value"]
        assert sold["format"] == "brl"
        # Net Volume -> "R$ 196,00 K" pre-formatted brl string.
        net = next(k for k in out["kpis"] if k["label"] == "Net Volume")
        assert "R$" in net["value"]
        assert net["format"] == "brl"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Company: PETR4" in summary_sec["text"]
        assert "Volume Comprado: R$ 385,00 K" in summary_sec["text"]
        assert "Net Volume: R$ 196,00 K" in summary_sec["text"]
        assert "Sentimento: BUYING" in summary_sec["text"]

    def test_recent_transactions_tab_passes_through_table(self):
        """Recent Transactions tab table passes through verbatim."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Recent Transactions")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Insider Transactions (2 recent)"
        assert sec["columns"] == ["Data", "Cargo", "Tipo", "Ativo",
                                  "Qtd", "Preço", "Volume"]
        # Two synthetic transactions.
        assert len(sec["rows"]) == 2
        # Format specs preserved.
        assert sec["formats"]["Data"] == "text"
        assert sec["formats"]["Cargo"] == "text"
        assert sec["formats"]["Tipo"] == "text"
        assert sec["formats"]["Ativo"] == "text"
        assert sec["formats"]["Qtd"] == "num"
        assert sec["formats"]["Preço"] == "brl_full"
        assert sec["formats"]["Volume"] == "brl"

    def test_by_role_tab_passes_through_table(self):
        """By Role tab table passes through verbatim."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "By Role")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Insider Trading by Role (1 roles)"
        assert sec["columns"] == ["Cargo", "Transações", "Qtd Comprada",
                                  "Qtd Vendida", "Vol Comprado",
                                  "Vol Vendido", "Net Volume"]
        # One synthetic role row.
        assert len(sec["rows"]) == 1
        # Format specs preserved.
        assert sec["formats"]["Cargo"] == "text"
        assert sec["formats"]["Transações"] == "int"
        assert sec["formats"]["Qtd Comprada"] == "num"
        assert sec["formats"]["Qtd Vendida"] == "num"
        assert sec["formats"]["Vol Comprado"] == "brl"
        assert sec["formats"]["Vol Vendido"] == "brl"
        assert sec["formats"]["Net Volume"] == "brl"

    def test_monthly_net_tab_passes_through_table(self):
        """Monthly Net tab table passes through verbatim."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Monthly Net")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Insider Net Buy/Sell per Month (1 months)"
        assert sec["columns"] == ["Mês", "Transações", "Comprado", "Vendido",
                                  "Vol Comprado", "Vol Vendido", "Net Volume"]
        # One synthetic monthly row.
        assert len(sec["rows"]) == 1
        # Format specs preserved.
        assert sec["formats"]["Mês"] == "text"
        assert sec["formats"]["Transações"] == "int"
        assert sec["formats"]["Comprado"] == "num"
        assert sec["formats"]["Vendido"] == "num"
        assert sec["formats"]["Vol Comprado"] == "brl"
        assert sec["formats"]["Vol Vendido"] == "brl"
        assert sec["formats"]["Net Volume"] == "brl"

    def test_error_renders_status_table(self):
        out = apply_adapter("insider_dashboard",
                            {"status": "error", "error": "company is required"})
        assert out["sections"][0]["title"] == "Insider Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "company is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (summary() failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("insider_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Insider Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("insider_dashboard", INSIDER_DASHBOARD)
        assert out["company"] == "PETR4"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(INSIDER_DASHBOARD)
        result["kpis"] = [
            {"label": "Sentimento",      "value": "BUYING", "unit": "text"},
            {"label": "Volume Comprado", "value": 385000,   "unit": "brl"},
            {"label": "Volume Vendido",  "value": 189000,   "unit": "brl"},
            {"label": "Net Volume",      "value": 196000,   "unit": "brl"},
        ]
        out = apply_adapter("insider_dashboard", result)
        # Sentimento -> "BUYING" pre-formatted text string (passthrough).
        sent = next(k for k in out["kpis"] if k["label"] == "Sentimento")
        assert sent["value"] == "BUYING"
        assert sent["format"] == "text"
        # 385000 -> "R$ 385,00 K" via brl spec.
        bought = next(k for k in out["kpis"] if k["label"] == "Volume Comprado")
        assert "R$" in bought["value"]
        assert bought["format"] == "brl"
        # 189000 -> "R$ 189,00 K" via brl spec.
        sold = next(k for k in out["kpis"] if k["label"] == "Volume Vendido")
        assert "R$" in sold["value"]
        assert sold["format"] == "brl"
        # 196000 -> "R$ 196,00 K" via brl spec.
        net = next(k for k in out["kpis"] if k["label"] == "Net Volume")
        assert "R$" in net["value"]
        assert net["format"] == "brl"


# ── Synthetic investsite.dashboard() result ──────────────────────────────────

INVESTSITE_DASHBOARD = {
    "status": "ok",
    "company": "PETR4",
    "tabs": [
        {
            "name": "Overview",
            "sections": [
                {
                    "title": "Summary",
                    "type": "text",
                    "text": (
                        "Ticker: PETR4\n"
                        "Empresa: PETROBRAS\n"
                        "P/L: 5,15\n"
                        "P/VPA: 1,24\n"
                        "EV/EBITDA: 3,80\n"
                        "ROE: 27,18%\n"
                        "Dividend Yield: 15,00%"
                    ),
                },
            ],
        },
        {
            "name": "Key Indicators",
            "sections": [
                {
                    "title": "Key Indicators (8 metrics)",
                    "type": "table",
                    "columns": ["Indicador", "Valor"],
                    "rows": [
                        ["P/L",              "5,15"],
                        ["P/VPA",            "1,24"],
                        ["EV/EBITDA",        "3,80"],
                        ["Dividend Yield",   "15,00%"],
                        ["ROE",              "27,18%"],
                        ["ROA",              "10,50%"],
                        ["Margem EBITDA",    "46,35%"],
                        ["Margem Líquida",   "21,60%"],
                    ],
                    "formats": {"Indicador": "text", "Valor": "text"},
                    "note": ("Valuation (preços relativos) + retornos/margens "
                             "extraídos da página principais_indicadores.php."),
                },
            ],
        },
        {
            "name": "Latest Events",
            "sections": [
                {
                    "title": "Latest Events (2 recent)",
                    "type": "table",
                    "columns": ["Data", "Categoria", "Descrição", "Link"],
                    "rows": [
                        ["02/06/2026", "Fato Relevante",
                         "Petrobras informa sobre adesão",
                         "https://www.rad.cvm.gov.br/ENET/frmExibirArquivoIPEExterno.aspx?ID=1529607&flnk"],
                        ["20/05/2026", "Fato Relevante",
                         "Petrobras informa sobre adesão",
                         "https://www.rad.cvm.gov.br/ENET/frmExibirArquivoIPEExterno.aspx?ID=1525282&flnk"],
                    ],
                    "formats": {"Data": "text", "Categoria": "text",
                                "Descrição": "text", "Link": "text"},
                    "note": "Fatos Relevantes recentes com links diretos para o CVM (rad.cvm.gov.br).",
                },
            ],
        },
    ],
    "kpis": [
        {"label": "P/L",             "value": "5,15",   "unit": "num"},
        {"label": "P/VPA",           "value": "1,24",   "unit": "num"},
        {"label": "EV/EBITDA",       "value": "3,80",   "unit": "num"},
        {"label": "ROE",             "value": "27,18%", "unit": "pct"},
        {"label": "Dividend Yield",  "value": "15,00%", "unit": "pct"},
    ],
}


class TestInvestsiteDashboardAdapter:
    """[v1.1] Tests for the investsite_dashboard adapter.

    investsite is a TOP-LEVEL flat domain (not under cvm/), so this is the
    FIRST investsite adapter — investsite modes were previously consumed
    directly via route() + JSON, not via the report tool's adapter layer.
    """

    def test_returns_3_tabs(self):
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        assert out["company"] == "PETR4"
        assert len(out["tabs"]) == 3
        names = [t["name"] for t in out["tabs"]]
        assert names == ["Overview", "Key Indicators", "Latest Events"]

    def test_top_level_kpis_present(self):
        """5 KPI cards at the top level with exact labels."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        assert len(out["kpis"]) == 5
        labels = [k["label"] for k in out["kpis"]]
        assert labels == ["P/L", "P/VPA", "EV/EBITDA", "ROE", "Dividend Yield"]

    def test_kpi_values_preformatted(self):
        """KPI values pass through verbatim (report.py already pre-formatted
        them via apply_fmt — they are strings, not raw numbers)."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        for kpi in out["kpis"]:
            assert isinstance(kpi["value"], str)
            assert kpi["value"]  # non-empty
        # P/L -> "5,15" pre-formatted num string.
        pl = next(k for k in out["kpis"] if k["label"] == "P/L")
        assert pl["value"] == "5,15"
        assert pl["format"] == "num"
        # P/VPA -> "1,24" pre-formatted num string.
        pvpa = next(k for k in out["kpis"] if k["label"] == "P/VPA")
        assert pvpa["value"] == "1,24"
        assert pvpa["format"] == "num"
        # EV/EBITDA -> "3,80" pre-formatted num string.
        ev = next(k for k in out["kpis"] if k["label"] == "EV/EBITDA")
        assert ev["value"] == "3,80"
        assert ev["format"] == "num"
        # ROE -> "27,18%" pre-formatted pct string.
        roe = next(k for k in out["kpis"] if k["label"] == "ROE")
        assert roe["value"] == "27,18%"
        assert roe["format"] == "pct"
        # Dividend Yield -> "15,00%" pre-formatted pct string.
        dy = next(k for k in out["kpis"] if k["label"] == "Dividend Yield")
        assert dy["value"] == "15,00%"
        assert dy["format"] == "pct"

    def test_overview_tab_passes_through_sections(self):
        """Overview tab sections pass through verbatim (Summary text)."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        overview = next(t for t in out["tabs"] if t["name"] == "Overview")
        titles = [s["title"] for s in overview["sections"]]
        assert titles == ["Summary"]
        summary_sec = overview["sections"][0]
        assert summary_sec["type"] == "text"
        assert "Ticker: PETR4" in summary_sec["text"]
        assert "Empresa: PETROBRAS" in summary_sec["text"]
        assert "P/L: 5,15" in summary_sec["text"]
        assert "ROE: 27,18%" in summary_sec["text"]
        assert "Dividend Yield: 15,00%" in summary_sec["text"]

    def test_key_indicators_tab_passes_through_table(self):
        """Key Indicators tab table passes through verbatim."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Key Indicators")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Key Indicators (8 metrics)"
        assert sec["columns"] == ["Indicador", "Valor"]
        # 8 metric rows.
        assert len(sec["rows"]) == 8
        # First row is P/L with pre-formatted value.
        assert sec["rows"][0] == ["P/L", "5,15"]
        # Format specs preserved.
        assert sec["formats"]["Indicador"] == "text"
        assert sec["formats"]["Valor"] == "text"

    def test_latest_events_tab_passes_through_table(self):
        """Latest Events tab table passes through verbatim."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        tab = next(t for t in out["tabs"] if t["name"] == "Latest Events")
        assert len(tab["sections"]) == 1
        sec = tab["sections"][0]
        assert sec["type"] == "table"
        assert sec["title"] == "Latest Events (2 recent)"
        assert sec["columns"] == ["Data", "Categoria", "Descrição", "Link"]
        # Two synthetic events.
        assert len(sec["rows"]) == 2
        # First event: 02/06/2026 Fato Relevante with CVM link.
        assert sec["rows"][0][0] == "02/06/2026"
        assert sec["rows"][0][1] == "Fato Relevante"
        assert "Petrobras" in sec["rows"][0][2]
        assert "rad.cvm.gov.br" in sec["rows"][0][3]
        # Format specs preserved (all text).
        assert sec["formats"]["Data"] == "text"
        assert sec["formats"]["Categoria"] == "text"
        assert sec["formats"]["Descrição"] == "text"
        assert sec["formats"]["Link"] == "text"

    def test_error_renders_status_table(self):
        out = apply_adapter("investsite_dashboard",
                            {"status": "error", "error": "ticker is required"})
        assert out["sections"][0]["title"] == "Investsite Dashboard"
        assert out["sections"][0]["rows"][0] == ["error", "ticker is required"]

    def test_missing_tabs_renders_error(self):
        """If the result has no tabs (dashboard() failed before composing
        tabs), the adapter should error gracefully."""
        out = apply_adapter("investsite_dashboard",
                            {"status": "ok", "company": "PETR4"})
        assert "sections" in out
        assert out["sections"][0]["title"] == "Investsite Dashboard"

    def test_company_uses_company_field(self):
        """Adapter uses result['company'] -> out['company'] for the report tool."""
        out = apply_adapter("investsite_dashboard", INVESTSITE_DASHBOARD)
        assert out["company"] == "PETR4"

    def test_kpi_with_raw_number_value_is_formatted(self):
        """If a KPI value is a raw number (not pre-formatted), the adapter
        should re-format it via apply_fmt using the unit -> spec map."""
        result = dict(INVESTSITE_DASHBOARD)
        result["kpis"] = [
            {"label": "P/L",             "value": 5.15,   "unit": "num"},
            {"label": "P/VPA",           "value": 1.24,   "unit": "num"},
            {"label": "EV/EBITDA",       "value": 3.80,   "unit": "num"},
            {"label": "ROE",             "value": 0.2718, "unit": "pct"},
            {"label": "Dividend Yield",  "value": 0.15,   "unit": "pct"},
        ]
        out = apply_adapter("investsite_dashboard", result)
        # 5.15 -> "5,15" via num spec.
        pl = next(k for k in out["kpis"] if k["label"] == "P/L")
        assert pl["value"] == "5,15"
        assert pl["format"] == "num"
        # 3.80 -> "3,80" via num spec.
        ev = next(k for k in out["kpis"] if k["label"] == "EV/EBITDA")
        assert ev["value"] == "3,80"
        assert ev["format"] == "num"
        # 0.2718 -> "27,18%" via pct spec.
        roe = next(k for k in out["kpis"] if k["label"] == "ROE")
        assert roe["value"] == "27,18%"
        assert roe["format"] == "pct"
        # 0.15 -> "15,00%" via pct spec.
        dy = next(k for k in out["kpis"] if k["label"] == "Dividend Yield")
        assert dy["value"] == "15,00%"
        assert dy["format"] == "pct"
