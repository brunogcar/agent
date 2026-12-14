"""Tests for skills/cvm/calculations/metrics/dpa.py + engines/dividends.py.

Uses mocked engines (price, dividends, earnings, shares) — no database needed.
"""
from __future__ import annotations

import pytest
import sqlite3
import time as _time
from skills.cvm.calculations.metrics import dpa as dpa_metric
from skills.cvm.calculations.engines import dividends as dividends_engine


# ── Mock data ────────────────────────────────────────────────────────────────

MOCK_PRICES = [
    {"date": "2024-01-15", "close": 35.0},
    {"date": "2024-02-15", "close": 36.0},
    {"date": "2024-03-15", "close": 38.0},
    {"date": "2024-06-15", "close": 40.0},
]

MOCK_EARNINGS_PERIODS = [
    {"date": "2023-12-31", "ttm": 100e9},
    {"date": "2024-06-30", "ttm": 110e9},
]

MOCK_SHARES_PERIODS = [
    {"date": "2000-01-01", "shares": 13e9},
]


def _mock_engines(monkeypatch):
    """Mock price + dividends + earnings + shares for dpa metric tests."""
    monkeypatch.setattr(
        "skills.cvm.calculations.metrics.dpa.price_series",
        lambda ticker, df, dt: list(MOCK_PRICES),
    )
    monkeypatch.setattr(
        "skills.cvm.calculations.metrics.dpa.dividends_at",
        lambda ticker, date: 1.85 if date >= "2023-12-31" else 1.50,
    )
    monkeypatch.setattr(
        "skills.cvm.calculations.metrics.dpa.ttm_earnings_periods",
        lambda company: list(MOCK_EARNINGS_PERIODS),
    )
    monkeypatch.setattr(
        "skills.cvm.calculations.metrics.dpa.shares_periods",
        lambda company: list(MOCK_SHARES_PERIODS),
    )


# ── dpa_at() tests (per-share value = dividends TTM) ────────────────────────

class TestDpaAt:
    def test_basic_computation(self, monkeypatch):
        """dpa_at returns the TTM dividends per share."""
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85
        )
        result = dpa_metric.dpa_at("PETR4", "2024-06-30")
        assert result == 1.85

    def test_no_data_returns_none(self, monkeypatch):
        """None means no dividends data available at all."""
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: None
        )
        assert dpa_metric.dpa_at("PETR4", "2024-06-30") is None

    def test_zero_dividends_returns_zero(self, monkeypatch):
        """0.0 means company exists but pays no dividends (different from None)."""
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 0.0
        )
        assert dpa_metric.dpa_at("PETR4", "2024-06-30") == 0.0


# ── dy_at() tests (Dividend Yield = DPA / price) ─────────────────────────────

class TestDyAt:
    def test_basic_computation(self, monkeypatch):
        """dy_at = DPA / price."""
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.price_at", lambda t, d: 38.0)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85)
        result = dpa_metric.dy_at("PETR4", "2024-06-30")
        assert result == pytest.approx(1.85 / 38.0, rel=1e-3)

    def test_missing_price(self, monkeypatch):
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.price_at", lambda t, d: None)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85)
        assert dpa_metric.dy_at("PETR4", "2024-06-30") is None

    def test_zero_price_returns_none(self, monkeypatch):
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.price_at", lambda t, d: 0.0)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85)
        assert dpa_metric.dy_at("PETR4", "2024-06-30") is None

    def test_no_dividends_data(self, monkeypatch):
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.price_at", lambda t, d: 38.0)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: None)
        assert dpa_metric.dy_at("PETR4", "2024-06-30") is None

    def test_zero_dividends_returns_zero_yield(self, monkeypatch):
        """Company pays no dividends → yield = 0.0 (valid, not None)."""
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.price_at", lambda t, d: 38.0)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 0.0)
        result = dpa_metric.dy_at("PETR4", "2024-06-30")
        assert result == 0.0


# ── payout_at() tests (Payout = DPA / LPA) ───────────────────────────────────

class TestPayoutAt:
    def test_basic_computation(self, monkeypatch):
        """payout_at = DPA / LPA = DPA / (TTM earnings / shares)."""
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.ttm_earnings_at", lambda c, d: 110e9)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.shares_at", lambda c, d: 13e9)
        result = dpa_metric.payout_at("PETR4", "2024-06-30")
        assert result == pytest.approx(1.85 / (110e9 / 13e9), rel=1e-3)

    def test_missing_dividends(self, monkeypatch):
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: None)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.ttm_earnings_at", lambda c, d: 110e9)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.shares_at", lambda c, d: 13e9)
        assert dpa_metric.payout_at("PETR4", "2024-06-30") is None

    def test_negative_earnings_returns_none(self, monkeypatch):
        """Negative earnings → LPA < 0 → payout meaningless → None."""
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.ttm_earnings_at", lambda c, d: -50e9)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.shares_at", lambda c, d: 13e9)
        assert dpa_metric.payout_at("PETR4", "2024-06-30") is None

    def test_zero_dividends_returns_zero_payout(self, monkeypatch):
        """Company pays no dividends → payout = 0.0 (valid)."""
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 0.0)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.ttm_earnings_at", lambda c, d: 110e9)
        monkeypatch.setattr("skills.cvm.calculations.metrics.dpa.shares_at", lambda c, d: 13e9)
        result = dpa_metric.payout_at("PETR4", "2024-06-30")
        assert result == 0.0


# ── dpa_history() tests (series with DPA + DY + Payout) ──────────────────────

class TestDpaHistory:
    def test_basic_shape(self, monkeypatch):
        _mock_engines(monkeypatch)
        result = dpa_metric.dpa_history("PETR4", "2024-01-01", "2024-06-30")
        assert len(result) == 4
        for entry in result:
            assert "date" in entry
            assert "price" in entry
            assert "dpa" in entry      # per-share value
            assert "dy" in entry       # dividend yield ratio
            assert "payout" in entry   # bonus ratio
            assert "lpa" in entry      # LPA (needed for payout)
            assert "ttm_earnings" in entry
            assert "shares" in entry

    def test_dy_computation(self, monkeypatch):
        _mock_engines(monkeypatch)
        result = dpa_metric.dpa_history("PETR4", "2024-01-01", "2024-06-30")
        for entry in result:
            if entry["dpa"] is not None and entry["price"] > 0:
                expected_dy = entry["dpa"] / entry["price"]
                assert entry["dy"] == pytest.approx(expected_dy, rel=1e-3)

    def test_payout_computation(self, monkeypatch):
        _mock_engines(monkeypatch)
        result = dpa_metric.dpa_history("PETR4", "2024-01-01", "2024-06-30")
        for entry in result:
            if (entry["dpa"] is not None and entry["lpa"] is not None
                and entry["lpa"] > 0):
                expected_payout = entry["dpa"] / entry["lpa"]
                assert entry["payout"] == pytest.approx(expected_payout, rel=1e-3)

    def test_empty_prices_returns_empty(self, monkeypatch):
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.price_series", lambda t, df, dt: []
        )
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.dividends_at", lambda t, d: 1.85
        )
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.ttm_earnings_periods", lambda c: []
        )
        monkeypatch.setattr(
            "skills.cvm.calculations.metrics.dpa.shares_periods", lambda c: []
        )
        assert dpa_metric.dpa_history("PETR4", "2024-01-01", "2024-06-30") == []


# ── Dividends engine tests (mocked DB) ───────────────────────────────────────

class TestDividendsEngine:
    def test_dividends_at_sums_window(self, monkeypatch):
        """dividends_at should sum rates in the trailing 365-day window."""
        monkeypatch.setattr(
            dividends_engine, "_sum_dividends_in_window", lambda t, d, days=365: 1.85
        )
        monkeypatch.setattr(
            dividends_engine, "_get_all_event_dates",
            lambda t: ["2023-06-30", "2023-12-31", "2024-06-30"]
        )
        result = dividends_engine.dividends_at("PETR4", "2024-06-30")
        assert result == 1.85

    def test_dividends_at_no_data_returns_none(self, monkeypatch):
        """No event dates at all → None (no data available)."""
        monkeypatch.setattr(
            dividends_engine, "_sum_dividends_in_window", lambda t, d, days=365: 0.0
        )
        monkeypatch.setattr(dividends_engine, "_get_all_event_dates", lambda t: [])
        assert dividends_engine.dividends_at("PETR4", "2024-06-30") is None

    def test_dividends_at_no_dividends_before_date_returns_none(self, monkeypatch):
        """All event dates are after the query date → None."""
        monkeypatch.setattr(
            dividends_engine, "_sum_dividends_in_window", lambda t, d, days=365: 0.0
        )
        monkeypatch.setattr(
            dividends_engine, "_get_all_event_dates",
            lambda t: ["2025-06-30"]  # after query date
        )
        assert dividends_engine.dividends_at("PETR4", "2024-06-30") is None

    def test_dividends_at_zero_in_window_returns_zero(self, monkeypatch):
        """Company has dividends before, but none in the 365-day window → 0.0."""
        monkeypatch.setattr(
            dividends_engine, "_sum_dividends_in_window", lambda t, d, days=365: 0.0
        )
        monkeypatch.setattr(
            dividends_engine, "_get_all_event_dates",
            lambda t: ["2020-06-30"]  # before query date but outside window
        )
        result = dividends_engine.dividends_at("PETR4", "2024-06-30")
        assert result == 0.0  # not None — company exists, just no dividends in window

    def test_dividends_periods_builds_step_function(self, monkeypatch):
        """dividends_periods should return one entry per event date."""
        monkeypatch.setattr(
            dividends_engine, "_get_all_event_dates",
            lambda t: ["2023-06-30", "2023-12-31", "2024-06-30"]
        )
        monkeypatch.setattr(
            dividends_engine, "dividends_at",
            lambda t, d: 1.50 if d == "2023-06-30" else (1.80 if d == "2023-12-31" else 1.85)
        )
        result = dividends_engine.dividends_periods("PETR4")
        assert len(result) == 3
        assert result[0] == {"date": "2023-06-30", "dpa": 1.50}
        assert result[1] == {"date": "2023-12-31", "dpa": 1.80}
        assert result[2] == {"date": "2024-06-30", "dpa": 1.85}

    def test_dividends_periods_empty(self, monkeypatch):
        monkeypatch.setattr(dividends_engine, "_get_all_event_dates", lambda t: [])
        assert dividends_engine.dividends_periods("PETR4") == []

    def test_dividends_at_uses_documented_ttm_basis(self, seeded_root):
        """[v2.2.1.16] THE UNIFIED TTM BASIS (the roadmap's P1 — replaces
        the old COALESCE(payment_date, last_date_prior, approved_on) pin):
        the window is DATA-COM-anchored (an event whose payment lands
        inside the window but whose data com sits OUTSIDE never enters),
        INCOME-ONLY (restituição out) and SPLIT-ADJUSTED bounded at the
        query date (a split between the data com and the query deflates
        the rate — the current-share basis of that date).
        """
        from skills.cvm.calculations.engines.dividends import dividends_at
        # window [2023-12-31, 2024-12-31]: E1 (data com 2024-01-10, rate
        # 2.00) deflated by the 2:1 split of 2024-06-01 → 1.00 + the JCP
        # (data com 2024-01-11, rate 0.40 gross — income — deflated → 0.20)
        # = 1.20; E2 (data com 2025-06-10) outside; E3 restituição OUT
        # (income only); E4 (NO data com, payment 2024-04-01) has no
        # anchor to enter the window on — the old payment-anchored basis
        # counted all of it (2.00 + 5.00 + 7.00 = 14.00 RAW).
        assert dividends_at("SPLT4", "2024-12-31") == pytest.approx(1.20)
        # window [2024-06-30, 2025-06-30]: E2 (data com 2025-06-10, rate
        # 1.00) — the split sits BEFORE its data com → empty chain → 1.00
        assert dividends_at("SPLT4", "2025-06-30") == pytest.approx(1.00)

    def test_canonical_event_model_date_trio(self, seeded_root):
        """[v2.2.1.16] THE MODEL: data_com / data_ex / pagamento are
        SEPARATE — the DATA EX resolves to the NEXT B3 session after the
        data com (cotahist's own calendar), jcp_gross rides the JCP
        event, and rate_adj is the split-adjusted current-share basis.
        """
        from skills.cvm.calculations.engines.dividends import (
            build_canonical_events,
        )
        events = build_canonical_events("SPLT4")
        by_type = {(e["type_key"], e["data_com"]): e for e in events}
        div = by_type[("div", "2024-01-10")]
        assert div["data_com"] == "2024-01-10"      # the B3 data com
        assert div["data_ex"] == "2024-01-11"      # next session (Thu)
        assert div["pagamento"] == "2024-03-01"    # the payment, separate
        assert div["approved_on"] == "2024-01-05"
        # the raw rate stays raw; the adjusted twin halves (2:1 split on
        # 2024-06-01, between the data com and today)
        assert div["rate"] == pytest.approx(2.00)
        assert div["rate_adj"] == pytest.approx(1.00)
        # the surface anchor (the entitlement field every window reads)
        assert div["ex_date"] == "2024-01-10"
        assert div["source"] == "b3"
        # the JCP event labels its GROSS basis on the model itself
        jcp = by_type[("jcp", "2024-01-11")]
        assert jcp["jcp_gross"] is True
        assert jcp["data_ex"] == "2024-01-12"      # Fri session after Thu com
        # the restituição keeps its type (income-only reads skip it)
        assert by_type[("rest", "2024-06-10")]["type_key"] == "rest"
        # the anchor-less row (no last_date_prior): data_ex None — the
        # honest "—" the surfaces read, never an invented session
        no_anchor = [e for e in events if e["type_key"] == "outros"]
        assert no_anchor and no_anchor[0]["data_ex"] is None
        assert no_anchor[0]["data_com"] == ""

    def test_unit_combine_on_the_engine_path(self, seeded_root):
        """[v2.2.1.16] THE UNIT ON+PN COMBINE on the canonical builder:
        a ...11 group with the two CLASS rows reads rate_on + rate_pn
        (the standard unit receives BOTH shares' proventos) with the
        unit_composed flag — the old engine's max() fallback is retired.
        """
        from skills.cvm.calculations.engines.dividends import (
            build_canonical_events,
        )
        events = build_canonical_events("UNT11")
        assert len(events) == 1
        ev = events[0]
        assert ev["rate"] == pytest.approx(3.00)      # 1.00 ON + 2.00 PN
        assert ev["unit_composed"] is True
        assert ev["share_class"] is None               # a unit has no class
        assert "1 ON + 1 PN" in ev["remarks"]          # the honest note
        # a REAL unit row (the UN marker) still wins — B3's own truth
        events_un = build_canonical_events("UNTR11")
        assert len(events_un) == 1
        assert events_un[0]["rate"] == pytest.approx(2.50)
        assert events_un[0]["unit_composed"] is False

    def test_engine_and_tab_share_one_pipeline(self, seeded_root):
        """[v2.2.1.16] THE UNIFICATION: the ENGINE's events and the
        Proventos tab's _fetch_events are the SAME build (the roadmap's
        "read the SAME event the SAME way" — one normalizer, the webui
        layer only adds its chips)."""
        from skills.cvm.calculations.engines import dividends as _div
        from webui.services.proventos import ProventosService
        engine_events = _div.build_canonical_events("SPLT4")
        tab_events = ProventosService()._fetch_events("SPLT4")
        strip = lambda evs: [{k: v for k, v in e.items()
                              if k not in ("rate_color", "yield_color",
                                           "yield_ex")}
                             for e in evs]
        assert strip(engine_events) == strip(tab_events)
        # the tab's chips ride ON TOP of the model (palette-free model);
        # its injected price map is the only other difference (the
        # engine's own read needs no yield enrichment)
        assert tab_events[0]["rate_color"] is not None


# ── [v2.2.1.16] the seeded canonical-pipeline fixture ───────────────────────

@pytest.fixture()
def seeded_root(tmp_path, monkeypatch):
    """A tmp data root with b3-dividends + cotahist sessions + an empty
    DDM, mirroring the webui suite's div_root pattern (the engine reads
    the resolved root's own DBs — cfg.memory_root points here)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)

    from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA
    from data_sources.b3.cotahist.catalog import SCHEMA_SQL as COT_SCHEMA
    from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA

    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    rows = [
        # (ticker, label, isin, approved, data com, rate, related, payment)
        ("SPLT4", "DIVIDENDO", "BRSPLTACNPR6", "2024-01-05", "2024-01-10",
         2.00, "", "2024-03-01"),
        ("SPLT4", "DIVIDENDO", "BRSPLTACNPR6", "2025-06-05", "2025-06-10",
         1.00, "", "2025-09-01"),
        ("SPLT4", "JRS CAP PROPRIO", "BRSPLTACNPR6", "2024-01-06",
         "2024-01-11", 0.40, "", "2024-02-01"),
        ("SPLT4", "REST CAP DIN", "BRSPLTACNPR6", "2024-06-05",
         "2024-06-10", 5.00, "", "2024-06-20"),
        # no data com at all (the old COALESCE counted it via payment)
        ("SPLT4", "DIVIDENDO ESPECIAL", "BRSPLTACNPR6", "2024-03-20",
         None, 7.00, "", "2024-04-01"),
        # the UNIT combine: 1,00 ON + 2,00 PN under UNT11 (no UN row)
        ("UNT11", "DIVIDENDO", "BRUNTTACNOR1", "2024-01-05", "2024-01-10",
         1.00, "", "2024-03-01"),
        ("UNT11", "DIVIDENDO", "BRUNTTACNPR1", "2024-01-05", "2024-01-10",
         2.00, "", "2024-03-01"),
        # the UN row wins over any combine
        ("UNTR11", "DIVIDENDO", "BRUNTRACNUN1", "2024-01-05", "2024-01-10",
         2.50, "", "2024-03-01"),
    ]
    c.executemany(
        "INSERT INTO cash_dividends (ticker, label, isin_code, approved_on, "
        "last_date_prior, rate, related_to, payment_date) "
        "VALUES (?,?,?,?,?,?,?,?)", rows)
    # the 2:1 split (percent form: factor 100) effective 2024-06-01
    c.execute(
        "INSERT INTO stock_dividends (ticker, label, isin_code, approved_on, "
        "last_date_prior, factor) VALUES (?,?,?,?,?,?)",
        ("SPLT4", "DESDOBRAMENTO", "BRSPLTACNPR6", "2024-05-01",
         "2024-06-01", 100.0))
    c.commit()
    c.close()

    # cotahist: the session calendar (the data-ex resolution's own truth)
    # — Wed 2024-01-10, Thu 2024-01-11, Fri 2024-01-12 + the SPLT4 isin
    k = sqlite3.connect(str(b3 / "cotahist.db"))
    k.executescript(COT_SCHEMA.replace(
        "DROP TABLE IF EXISTS cotahist;\n", ""))
    sessions = ["2024-01-10", "2024-01-11", "2024-01-12"]
    for d in sessions:
        k.execute(
            "INSERT INTO cotahist (symbol, isin, refdate, market_type, "
            "bdi_code, close) VALUES (?,?,?,?,?,?)",
            ("SPLT4", "BRSPLTACNPR6", d, 10, 2, 10.0))
    k.commit()
    k.close()

    # the DDM agenda exists (empty — the merge degrades gracefully)
    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    d.commit()
    d.close()

    # fresh module-level caches (the 60s TTLs would cross-serve)
    dividends_engine._events_memo.clear()
    dividends_engine._SPLIT_FACTOR_CACHE.clear()
    dividends_engine._NEXT_SESSION_CACHE.clear()
    return tmp_path


# ── Metric registry test ────────────────────────────────────────────────────

class TestMetricRegistry:
    def test_dpa_registered(self):
        from skills.cvm.calculations._registry import METRICS
        assert "dpa" in METRICS
        assert METRICS["dpa"].ratio_key == "dy"
        assert METRICS["dpa"].per_share_key == "dpa"

    def test_dpa_aliases(self):
        from skills.cvm.calculations._registry import resolve_metric
        assert resolve_metric("dy").name == "dpa"
        assert resolve_metric("dividend_yield").name == "dpa"
        assert resolve_metric("yld").name == "dpa"
        assert resolve_metric("payout").name == "dpa"


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.2.1.17] THE REVIEW ROUND (openai HIGH 1 + medium 4 on the .16 commit)
# ═══════════════════════════════════════════════════════════════════════════════

class TestTheV2217Round:
    """F1 — a FUTURE-effective split never pre-adjusts rate_adj when
    as_of is None (today); F4 — non-finite/implausible company_info
    counts never compose a unit rate."""

    def test_future_split_never_pre_adjusts_rate_adj(self, seeded_root):
        """[v2.2.1.17] F1 (openai HIGH): the docstring's own contract —
        as_of=None means TODAY, not +Infinity. A desdobramento whose
        effective date is still in the FUTURE must NOT compound the
        chain on the default path (the canonical rate_adj stays whole
        until the action becomes effective); the explicit as_of path
        keeps its own bound."""
        import sqlite3 as _sq
        from datetime import date as _d
        from skills.cvm.calculations.engines import dividends as _div
        # a 2:1 desdobramento effective NEXT YEAR (announced, future)
        fut = f"{_d.today().year + 1}-06-01"
        c = _sq.connect(str(seeded_root / "b3" / "dividends.db"))
        c.execute(
            "INSERT INTO stock_dividends (ticker, label, isin_code, "
            "approved_on, last_date_prior, factor) VALUES (?,?,?,?,?,?)",
            ("FUTR4", "DESDOBRAMENTO", "BRFUTRACNPR6", "2024-05-01",
             fut, 100.0))
        c.execute(
            "INSERT INTO cash_dividends (ticker, label, isin_code, "
            "approved_on, last_date_prior, rate, related_to, "
            "payment_date) VALUES (?,?,?,?,?,?,?,?)",
            ("FUTR4", "DIVIDENDO", "BRFUTRACNPR6", "2024-01-05",
             "2024-01-10", 2.00, "", "2024-03-01"))
        c.commit()
        c.close()
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._events_memo.clear()
        # the default path (as_of=None = today): the FUTURE split is
        # still beyond the bound — the rate stays whole
        assert _div._split_adjusted_rate(
            "FUTR4", "2024-01-10", 2.00) == pytest.approx(2.00)
        # an explicit as_of BEYOND the future split still compounds
        assert _div._split_adjusted_rate(
            "FUTR4", "2024-01-10", 2.00, as_of=fut) == pytest.approx(1.00)
        # the canonical builder rides the today bound (its rate_adj is
        # the default-path twin — the surface consumers read it)
        ev = _div.build_canonical_events("FUTR4")
        assert ev and ev[0]["rate_adj"] == pytest.approx(2.00)

    def test_non_finite_unit_counts_never_compose_a_rate(self, seeded_root):
        """[v2.2.1.17] F4: company_info's TEXT counts parsing to
        NaN/±Infinity (or an implausible ratio) fall back to the
        honest 1 ON + 1 PN combine + the disclosure note — a garbage
        count can never poison the composed per-unit rate."""
        import sqlite3 as _sq
        from skills.cvm.calculations.engines import dividends as _div
        c = _sq.connect(str(seeded_root / "b3" / "dividends.db"))
        # NaN/Infinity parse as floats — the OLD gates let them ride
        c.executemany(
            "INSERT INTO company_info (ticker, number_common_shares, "
            "number_preferred_shares) VALUES (?,?,?)",
            [("NANA11", "nan", "2"), ("INFN11", "1e400", "2"),
             ("EXTR11", "1", "1e18"), ("SANE11", "1", "3")])
        # each unit rides the two CLASS rows (1,00 ON + 2,00 PN) —
        # the 12-char ISIN shape the class-marker slice [9:11] reads
        # (BR + ROOT + ACNOR/ACNPR + digit, the v2.2.1.16 twin test's
        # own convention)
        for tk in ("NANA11", "INFN11", "EXTR11", "SANE11"):
            c.executemany(
                "INSERT INTO cash_dividends (ticker, label, isin_code, "
                "approved_on, last_date_prior, rate, related_to, "
                "payment_date) VALUES (?,?,?,?,?,?,?,?)",
                [(tk, "DIVIDENDO", "BR" + tk[:4] + "ACNOR1", "2024-01-05",
                  "2024-01-10", 1.00, "", "2024-03-01"),
                 (tk, "DIVIDENDO", "BR" + tk[:4] + "ACNPR1", "2024-01-05",
                  "2024-01-10", 2.00, "", "2024-03-01")])
        c.commit()
        c.close()
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._events_memo.clear()
        # the parse itself rejects non-finite values
        assert _div._num_or_none(float("nan")) is None
        assert _div._num_or_none(float("inf")) is None
        assert _div._num_or_none(float("-inf")) is None
        assert _div._num_or_none("1e400") is None
        assert _div._num_or_none(2.5) == 2.5
        # the composition: non-finite counts and the implausible 1e18
        # ratio answer None (the caller's 1+1 fallback); the sane 3
        # derives (1 ON + 3 PN)
        assert _div._unit_composition("NANA11") is None
        assert _div._unit_composition("INFN11") is None
        assert _div._unit_composition("EXTR11") is None
        assert _div._unit_composition("SANE11") == (1.0, 3.0)
        # the canonical combine: the garbage trio reads the honest
        # 1+1 (rate 3.00) with the disclosure note; the sane one
        # composes 1,00 + 3 × 2,00 = 7.00
        for tk in ("NANA11", "INFN11", "EXTR11"):
            ev = _div.build_canonical_events(tk)
            assert len(ev) == 1
            assert ev[0]["rate"] == pytest.approx(3.00)
            assert "1 ON + 1 PN" in ev[0]["remarks"]
        sane = _div.build_canonical_events("SANE11")
        assert sane[0]["rate"] == pytest.approx(7.00)
        assert "company_info" in sane[0]["remarks"]


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.2.1.18] THE REVIEW ROUND (openai+deepseek on the .17 commit)
# ═══════════════════════════════════════════════════════════════════════════════

class TestTheV2218Round:
    """deepseek HIGH 2 + MEDIUM 3 (the split-chain cache) and LOW 6 (the
    Brasília bound) — plus deepseek HIGH 1's FALSE-POSITIVE pin (the DDM
    event's own data_ex)."""

    def test_failed_chain_read_never_poisons_the_cache(self, seeded_root,
                                                       monkeypatch):
        """[v2.2.1.18] deepseek HIGH 2: a read exception must NEVER cache
        its empty chain for the process lifetime — the old ``except:
        chain = []`` + unconditional store permanently disabled split
        adjustment for the ticker until restart (a transient locked
        dividends.db during the first Proventos read). The failure rides
        a SHORT negative TTL (60s): an immediate re-read retries, and a
        SUCCESSFUL read after the failure caches the real chain.

        [v2.2.2.0] deepseek BLOCKER pin — the .18 gate shipped INVERTED
        (``elapsed > NEG_TTL`` == "fresh"): inside the window the miss
        re-hit the DB on EVERY call, and past the window the cached
        EMPTY chain served forever (the poison, delayed by 60s). This
        rewrite is BEHAVIORAL: it counts the reader's actual DB hits
        (the miss must HOLD inside the window and RETRY once it
        doesn't) and proves a successful read after a failed one caches
        the real chain."""
        from skills.cvm.calculations.engines import dividends as _div
        key = (_div._data_root_key(), "POISN4")
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._SPLIT_CHAIN_AT.clear()
        # the real chain the recovery read must find
        c = sqlite3.connect(str(seeded_root / "b3" / "dividends.db"))
        c.execute(
            "INSERT INTO stock_dividends (ticker, label, isin_code, "
            "approved_on, last_date_prior, factor) VALUES (?,?,?,?,?,?)",
            ("POISN4", "DESDOBRAMENTO", "BRPOISACNPR6", "2024-05-01",
             "2024-06-02", 100.0))
        c.commit()
        c.close()

        hits = {"n": 0}

        def _boom(*_a, **_kw):
            hits["n"] += 1
            raise RuntimeError("locked DB")

        monkeypatch.setattr(
            "data_sources.b3.dividends.catalog.connect", _boom)
        # the failed read answers [] AND stamps the negative TTL
        assert _div._split_factor_chain("POISN4") == []
        assert hits["n"] == 1
        assert key in _div._SPLIT_FACTOR_CACHE
        assert key in _div._SPLIT_CHAIN_AT and _div._SPLIT_CHAIN_AT[key] < 0
        # INSIDE the window the miss HOLDS — the cached empty chain
        # serves WITHOUT another DB hit (the inverted .18 gate re-raised
        # per event here)
        assert _div._split_factor_chain("POISN4") == []
        assert hits["n"] == 1
        assert _div._split_chain_fresh(key) is True
        # age the stamp past the 60s window (t0 moves BACK, not forward:
        # at = -(t_now - NEG_TTL - 1) -> elapsed = NEG_TTL + 1)
        _div._SPLIT_CHAIN_AT[key] = -(
            _time.monotonic() - _div._SPLIT_CHAIN_NEG_TTL - 1.0)
        assert _div._split_chain_fresh(key) is False
        # the stale miss RETRIES the DB read (still failing -> re-stamp,
        # the window restarts — never a process-lifetime poison)
        assert _div._split_factor_chain("POISN4") == []
        assert hits["n"] == 2
        assert _div._SPLIT_CHAIN_AT[key] < 0
        # the lock lifts: age past the window again and the SUCCESSFUL
        # read caches the REAL chain (the honest recovery path)
        def _real_connect(**_kw):
            c = sqlite3.connect(str(seeded_root / "b3" / "dividends.db"))
            c.row_factory = sqlite3.Row
            return c
        monkeypatch.setattr(
            "data_sources.b3.dividends.catalog.connect", _real_connect)
        _div._SPLIT_CHAIN_AT[key] = -(
            _time.monotonic() - _div._SPLIT_CHAIN_NEG_TTL - 1.0)
        ch = _div._split_factor_chain("POISN4")
        assert ch and ch[0][0] == "2024-06-02"
        assert ch[0][1] == pytest.approx(2.0)
        # the success is a positive stamp now — a 10min TTL hit
        assert _div._SPLIT_CHAIN_AT[key] > 0
        assert _div._split_chain_fresh(key) is True

    def test_chain_refreshes_after_ttl_for_new_announcement(self, seeded_root,
                                                            monkeypatch):
        """[v2.2.1.18] deepseek MEDIUM 3: a long-running process that
        cached the chain BEFORE a new split was announced must see the
        announcement — a 10-minute TTL re-reads the chain (the .17
        future-bound fix only worked for processes that read the chain
        AFTER the insert)."""
        import sqlite3 as _sq
        from datetime import date as _d
        from skills.cvm.calculations.engines import dividends as _div
        fut = f"{_d.today().year + 1}-06-01"
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._SPLIT_CHAIN_AT.clear()
        # first read: the chain caches (no split yet)
        ch1 = _div._split_factor_chain("NEWSP4")
        assert ch1 == []
        # the announcement lands
        c = _sq.connect(str(seeded_root / "b3" / "dividends.db"))
        c.execute(
            "INSERT INTO stock_dividends (ticker, label, isin_code, "
            "approved_on, last_date_prior, factor) VALUES (?,?,?,?,?,?)",
            ("NEWSP4", "DESDOBRAMENTO", "BRNEWACNPR6", "2024-05-01",
             fut, 100.0))
        c.commit()
        c.close()
        # an IMMEDIATE re-read is the TTL hit (the 10min window holds)
        assert _div._split_factor_chain("NEWSP4") == []
        # age-bend the stamp past the TTL: the next read re-reads the DB
        key = (_div._data_root_key(), "NEWSP4")
        _div._SPLIT_CHAIN_AT[key] = _time.monotonic() - (
            _div._SPLIT_CHAIN_TTL + 1.0)
        ch2 = _div._split_factor_chain("NEWSP4")
        assert ch2 and ch2[0][0] == fut
        assert ch2[0][1] == pytest.approx(2.0)

    def test_seeded_cache_entry_stays_immortal(self, seeded_root,
                                                monkeypatch):
        """[v2.2.1.18] the compatibility contract: a cache entry SEEDED
        directly by a test (no timestamp in _SPLIT_CHAIN_AT) rides the
        immortal path — the webui suite's reset fixture and the root-
        isolation tests keep speaking the old object."""
        from skills.cvm.calculations.engines import dividends as _div
        key = (_div._data_root_key(), "SEED4")
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._SPLIT_CHAIN_AT.clear()
        _div._SPLIT_FACTOR_CACHE[key] = [("2008-06-02", 2.0)]
        # no stamp — fresh forever, even after hours
        assert _div._split_chain_fresh(key) is True

    def test_split_bound_reads_brasilia_date(self, monkeypatch):
        """[v2.2.1.18] deepseek LOW 6 / openai LOW 4: the default path's
        bound is the BRASÍLIA calendar date, not the host clock's — the
        seam answers America/Sao_Paulo's own date (a UTC host between
        21:00-00:00 BRT never flips the rate a day early)."""
        from skills.cvm.calculations.engines import dividends as _div
        from datetime import datetime, timezone, timedelta
        # the honest fixed-offset shape (zoneinfo missing): UTC−3
        got = _div._brazil_today_iso()
        utc_now = datetime.now(timezone.utc)
        sp_now = utc_now + timedelta(hours=-3)
        # the same calendar day as São Paulo's clock (a UTC host at
        # 23:00 has already rolled — the Brasília date hasn't)
        assert got == sp_now.date().isoformat()
        assert (sp_now.date() - datetime.fromisoformat(got).date()
                ).days == 0
        # an explicit as_of path is untouched (the caller's own bound):
        # a split effective 2024-06-02 must NOT compound when the
        # explicit as_of predates it, and MUST when it postdates it —
        # whatever TODAY's Brasília date is (the default path's seam
        # must never override an explicit bound)
        key = (_div._data_root_key(), "BNDR4")
        _div._SPLIT_FACTOR_CACHE.clear()
        _div._SPLIT_CHAIN_AT.clear()
        _div._SPLIT_FACTOR_CACHE[key] = [("2024-06-02", 2.0)]
        # before the split: the explicit bound caps the chain -> raw rate
        assert _div._split_adjusted_rate(
            "BNDR4", "2024-03-15", 10.0, as_of="2024-05-31") == 10.0
        # after the split: the explicit bound includes it -> halved
        assert _div._split_adjusted_rate(
            "BNDR4", "2024-03-15", 10.0, as_of="2024-12-31") == pytest.approx(5.0)
        # a future split never compounds on the default path either
        _div._SPLIT_FACTOR_CACHE[key] = [("2099-06-02", 2.0)]
        assert _div._split_adjusted_rate("BNDR4", "2024-03-15", 10.0) == 10.0

    def test_ddm_only_event_keeps_its_own_data_ex(self, seeded_root):
        """[v2.2.1.18] deepseek HIGH 1 — THE FALSE-POSITIVE PIN: the DDM
        agenda's own ex_date IS the event's data_ex (the source truth —
        the module docstring's own model). An agenda-only event (no B3
        row) ships data_ex non-null: the .17 review misread
        _norm_event's ``src == "b3"`` branch (the B3 row's calendar
        resolution) as the DDM path; the regression test pins the real
        contract so a future refactor can't silently drop it."""
        import sqlite3 as _sq
        from skills.cvm.calculations.engines import dividends as _div
        d = _sq.connect(str(seeded_root / "ddm" / "dividends.db"))
        d.execute(
            "INSERT INTO dividends (ticker, tipo, value, record_date, "
            "ex_date, payment_date) VALUES (?,?,?,?,?,?)",
            ("DDMO4", "Dividendo", 1.23, "2024-02-09", "2024-02-12",
             "2024-03-01"))
        d.commit()
        d.close()
        _div._events_memo.clear()
        ev = _div.build_canonical_events("DDMO4")
        assert len(ev) == 1
        assert ev[0]["source"] == "ddm"
        # the agenda's OWN ex_date — non-null, exactly it
        assert ev[0]["data_ex"] == "2024-02-12"
        assert ev[0]["ex_date"] == "2024-02-12"
        assert ev[0]["data_com"] == "2024-02-09"
