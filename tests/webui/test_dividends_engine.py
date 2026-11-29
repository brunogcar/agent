"""tests/webui/test_dividends_engine.py — the dividends DPA engine area
(skills.cvm.calculations.engines.dividends).

The v1.26.1 "DPA doesn't display anything while the company has
proventos" fix — the TWO merged sources:

  1. THE SHARE-CLASS CORRECTION — the B3 API stores PETR3+PETR4 rows
     under the SAME ticker; SUM(rate) used to double-count — now the
     group keeps ONE row, the ISIN match when cotahist knows the class.
  2. THE DDM AGENDA MERGE with NO duplicates (same type + dates within
     5 days + rates within 2%) — DDM-only events surface, B3 rows win
     collisions.
  3. THE CONTRACT — periods cover BOTH sources' dates; a ticker with
     nothing in EITHER source → None (no data), the contract the
     ratios mode distinguishes from 0.0.

Run:  python -m pytest tests/webui/test_dividends_engine.py -v
"""
from __future__ import annotations

import sqlite3

import pytest

from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA  # noqa: E402
from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA  # noqa: E402


# B3 cash_dividends for DUAL4 — a dual-class issuer (both classes stored
# under the same ticker, the API's shape):
#   E1: DIVIDENDO 1,00 — PR3 + PR6 rows, SAME dates (payment 2024-03-01)
#   E2: JCP different rates per class — PR3 0,50 / PR6 0,80 (payment
#       2025-03-01); cotahist knows DUAL4 = ...PR6 → 0,80 counts.
# DDM agenda for DUAL4:
#   E3: Dividendo 2,00 ex 2026-01-15 (NOT in B3 — the missing-event case)
#   E4: JCP 0,81 ex 2025-02-02 (a DUPLICATE of E2: 1 day off, rate
#       within 2% — must NOT double-count)
_DUAL_B3 = [
    # (label, isin, approved, ldp, rate, payment)
    ("DIVIDENDO", "BRDUALACNPR3", "2024-01-15", "2024-02-01", 1.00, "2024-03-01"),
    ("DIVIDENDO", "BRDUALACNPR6", "2024-01-15", "2024-02-01", 1.00, "2024-03-01"),
    ("JRS CAP PROPRIO", "BRDUALACNPR3", "2025-01-10", "2025-02-01", 0.50, "2025-03-01"),
    ("JRS CAP PROPRIO", "BRDUALACNPR6", "2025-01-10", "2025-02-01", 0.80, "2025-03-01"),
]
_DUAL_DDM = [
    # (tipo, value, record, ex, payment)
    ("Dividendo", 2.00, "2026-01-10", "2026-01-15", "2026-02-01"),
    ("JCP", 0.81, "2025-02-01", "2025-02-02", "2025-03-02"),
]


@pytest.fixture()
def div_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)

    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    for label, isin, ap, ldp, rate, pay in _DUAL_B3:
        c.execute("INSERT INTO cash_dividends (ticker, label, isin_code, "
                  "approved_on, last_date_prior, rate, payment_date) "
                  "VALUES (?,?,?,?,?,?,?)",
                  ("DUAL4", label, isin, ap, ldp, rate, pay))
    c.commit()
    c.close()

    # cotahist — DUAL4's class ISIN (the PR6 preferred share)
    k = sqlite3.connect(str(b3 / "cotahist.db"))
    k.execute("CREATE TABLE cotahist (symbol TEXT, isin TEXT)")
    k.execute("INSERT INTO cotahist VALUES ('DUAL4', 'BRDUALACNPR6')")
    k.commit()
    k.close()

    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    for tipo, value, rec, ex, pay in _DUAL_DDM:
        d.execute("INSERT INTO dividends (ticker, tipo, value, record_date, "
                  "ex_date, payment_date) VALUES (?,?,?,?,?,?)",
                  ("DUAL4", tipo, value, rec, ex, pay))
    d.commit()
    d.close()

    # fresh merged-events memo (module-level 60s TTL cache)
    from skills.cvm.calculations.engines import dividends as _div
    _div._events_memo.clear()
    return tmp_path


def test_dpa_dual_class_not_doubled(div_root):
    """E1 exists as TWO class rows (PR3 + PR6, same rate 1,00) — the old
    SUM(rate) counted 2,00; the class-corrected merge counts ONCE."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    assert dividends_at("DUAL4", "2024-06-30") == pytest.approx(1.00)


def test_dpa_class_rate_picked_by_isin(div_root):
    """E2 carries DIFFERENT rates per class (0,50 ON vs 0,80 PN) — the
    ticker's ISIN (...PR6, from cotahist) wins: 0,80, not 1,30."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    assert dividends_at("DUAL4", "2025-06-30") == pytest.approx(0.80)


def test_dpa_ddm_merge_and_dedupe(div_root):
    """E3 (DDM-only, 2,00) counts in the TTM window ending 2026-06-30 —
    the 'DPA missing while the company pays' fix. E4 (the DDM duplicate
    of E2: 1 day off, rate within 2%) must NOT add on top of E2."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    # window 2025-06-30..2026-06-30: only E3 (DDM-only)
    assert dividends_at("DUAL4", "2026-06-30") == pytest.approx(2.00)
    # window 2024-06-30..2025-06-30: E2 (0,80) + E4 duplicate NOT added
    assert dividends_at("DUAL4", "2025-06-30") == pytest.approx(0.80)


def test_dpa_periods_cover_merged_sources(div_root):
    from skills.cvm.calculations.engines.dividends import dividends_periods
    dates = [p["date"] for p in dividends_periods("DUAL4")]
    # B3 event dates (payment-preferred) + the DDM-only ex date
    assert "2024-03-01" in dates and "2025-03-01" in dates
    assert "2026-01-15" in dates


def test_dpa_no_data_returns_none(div_root):
    """A ticker with nothing in EITHER source → None (no data), the
    contract the ratios mode distinguishes from 0.0."""
    from skills.cvm.calculations.engines import dividends as _div
    _div._events_memo.clear()
    assert _div.dividends_at("NOTHR4", "2025-06-30") is None
