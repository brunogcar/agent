"""tests/data_sources/b3/cotahist/test_derivatives_class.py — the
[v2.1.14] EXACT ON/PN CLASS round for the cotahist derivatives queries.

The COTAHIST layout has no underlying-asset field (the class is lost at
parse time) — every option query used to collapse the ticker to the
root (PETR) and a PETR4 page read the MIXED PETR3+PETR4 book. The B3
instruments metadata carries the exact underlying per series
(UndrlygTckrSymb1: PETRL260 → PETR4), so a FULL class ticker now
resolves the option symbols of THAT class and filters on them; the
degradation is explicit ("class_filter": "unavailable" — the ROOT book
answers, the caller says so on the page).

Synthetic cotahist.db (cotahist_derivatives) + b3/instruments.db in
tmp_path — same DB-fixture pattern as test_cotahist.py (the
mock_db_path/mock_connect seam) + the _make_b3_api_dbs instruments
shape from tests/skills/b3/options/conftest.py. Never touches real B3
data.
"""
from __future__ import annotations

import sqlite3
import pytest

from data_sources.b3.cotahist.catalog import DERIVATIVES_SCHEMA_SQL

# ── the synthetic book ───────────────────────────────────────────────────────
# Two classes, same root (PETR): the ON book (PETR3) and the PN book
# (PETR4). One maturity shared by both + a PETR3-only second maturity,
# so the class counts differ from the root counts.
#
#   PETR3-class (ON):  PETRJ26  CALL  2027-01-15  volume 1.000
#                      PETRJ60  CALL  2027-02-19  volume 2.000
#   PETR4-class (PN):  PETRL26  CALL  2027-01-15  volume 3.000
#                      PETRW26  PUT   2027-01-15  volume 1.500
_REFDATE = "2026-12-03"

_SAMPLES = [
    # (symbol, bdi, option_type, maturity, volume, undrlyg_class)
    ("PETRJ26", 78, "CALL", "2027-01-15", 1_000.0, "PETR3"),
    ("PETRJ60", 78, "CALL", "2027-02-19", 2_000.0, "PETR3"),
    ("PETRL26", 78, "CALL", "2027-01-15", 3_000.0, "PETR4"),
    ("PETRW26", 82, "PUT", "2027-01-15", 1_500.0, "PETR4"),
]


def _build(tmp_path, monkeypatch, with_instruments: bool):
    """The synthetic cotahist.db (derivatives table) + the b3 data dir
    (instruments.db — present only when ``with_instruments``); the
    catalog seams patched; the class-symbols cache reset per test."""
    db_path = tmp_path / "cotahist.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(DERIVATIVES_SCHEMA_SQL)
    for sym, bdi, otype, mat, vol, _cls in _SAMPLES:
        conn.execute(
            """INSERT INTO cotahist_derivatives
               (refdate, bdi_code, symbol, market_type, open, high, low,
                close, best_bid, best_ask, trade_count, contracts, volume,
                strike, maturity, lot_size, underlying, option_type,
                strike_parsed, _ingested_at)
               VALUES (?, ?, ?, 60, 1.0, 1.0, 1.0, 1.0, 0.9, 1.1, 10, 100,
                       ?, 10.0, ?, 100, 'PETR', ?, 10.0, '2026-12-03')""",
            (_REFDATE, bdi, sym, vol, mat, otype))
    conn.commit()
    conn.close()

    # ── the b3 api dir: instruments.db (TckrSymb → UndrlygTckrSymb1) ──
    from data_sources.b3.api.catalog import B3_TABLES, ensure_schema
    b3_dir = tmp_path / "b3"
    b3_dir.mkdir(parents=True, exist_ok=True)
    if with_instruments:
        instr_path = b3_dir / B3_TABLES["instruments"]["db_file"]
        iconn = sqlite3.connect(str(instr_path))
        iconn.row_factory = sqlite3.Row
        instr_cols = ["RptDt", "TckrSymb", "CrpnNm", "ExrcPric", "XprtnDt",
                      "OptnStyle", "OptnTp", "UndrlygTckrSymb1"]
        ensure_schema(iconn, "instruments", instr_cols)
        for sym, _bdi, otype, mat, _vol, cls in _SAMPLES:
            iconn.execute(
                "INSERT INTO instruments (RptDt, TckrSymb, CrpnNm, ExrcPric,"
                " XprtnDt, OptnStyle, OptnTp, UndrlygTckrSymb1, _ingested_at)"
                " VALUES (?, ?, 'PETROBRAS', '10,00', ?, 'AMER', ?, ?, ?)",
                (_REFDATE, sym, mat,
                 "Call" if otype == "CALL" else "Put", cls,
                 "2026-12-03T12:00:00"))
        iconn.commit()
        iconn.close()

    # ── the seams: cotahist (db_path/connect) + b3 api (db_path/connect) ──
    def mock_db_path():
        return db_path

    def mock_connect(read_only=True):
        c = sqlite3.connect(f"file:{db_path}?mode=ro" if read_only
                            else str(db_path), uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.b3.cotahist.catalog.db_path",
                        mock_db_path)
    monkeypatch.setattr("data_sources.b3.cotahist.catalog.connect",
                        mock_connect)
    monkeypatch.setattr(
        "data_sources.b3.cotahist.derivatives_query.connect", mock_connect)

    def mock_b3_db_path(table_name):
        return b3_dir / B3_TABLES[table_name]["db_file"]

    def mock_b3_connect(table_name, read_only=True):
        path = b3_dir / B3_TABLES[table_name]["db_file"]
        if not path.exists() and read_only:
            raise FileNotFoundError(
                f"B3 {table_name} database not found at {path}")
        c = sqlite3.connect(f"file:{path}?mode=ro" if read_only
                            else str(path), uri=read_only)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.b3.api.catalog.db_path",
                        mock_b3_db_path)
    monkeypatch.setattr("data_sources.b3.api.catalog.connect",
                        mock_b3_connect)

    # the module-level class-resolution cache is per-process — a fresh
    # dict per test keeps the with/without-instruments variants honest
    import data_sources.b3.cotahist.derivatives_query as dq
    monkeypatch.setattr(dq, "_CLASS_SYMBOLS_CACHE", {})
    return db_path


@pytest.fixture
def class_dbs(tmp_path, monkeypatch):
    """The full setup: cotahist derivatives + the instruments mapping."""
    return _build(tmp_path, monkeypatch, with_instruments=True)


@pytest.fixture
def no_instruments_dbs(tmp_path, monkeypatch):
    """instruments.db MISSING — the class can't resolve, the root book
    answers with the honest "unavailable" disclosure."""
    return _build(tmp_path, monkeypatch, with_instruments=False)


class TestPutCallRatioClass:

    def test_class_ticker_reads_its_own_book(self, class_dbs):
        """put_call_ratio('PETR4') counts ONLY the PETR4-class rows —
        the class resolution names the book and the payload says so
        ("underlying_class" + "class_filter": "exact")."""
        from data_sources.b3.cotahist.derivatives_query import put_call_ratio
        res = put_call_ratio(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "exact"
        obs = res["observations"]
        assert len(obs) == 1
        # PETR4 book: PETRL26 call 3.000 + PETRW26 put 1.500 — the
        # PETR3 volumes (1.000 + 2.000) never leak in
        assert obs[0]["call_volume"] == 3_000.0
        assert obs[0]["put_volume"] == 1_500.0
        assert obs[0]["ratio"] == 0.5

    def test_the_other_class_reads_its_own_book(self, class_dbs):
        """The ON twin: put_call_ratio('PETR3') reads PETRJ26+PETRJ60 —
        the class filter is symmetric, not a PETR4 hardcode."""
        from data_sources.b3.cotahist.derivatives_query import put_call_ratio
        res = put_call_ratio(underlying="PETR3")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR3"
        assert res["class_filter"] == "exact"
        obs = res["observations"]
        assert obs[0]["call_volume"] == 3_000.0   # 1.000 + 2.000
        assert obs[0]["put_volume"] == 0.0

    def test_root_ticker_still_reads_the_mixed_book(self, class_dbs):
        """put_call_ratio('PETR') (root-only) sums BOTH classes and
        carries NO class keys — the root read is unchanged."""
        from data_sources.b3.cotahist.derivatives_query import put_call_ratio
        res = put_call_ratio(underlying="PETR")
        assert res["status"] == "ok"
        assert "underlying_class" not in res
        assert "class_filter" not in res
        obs = res["observations"]
        assert obs[0]["call_volume"] == 6_000.0   # both classes' calls
        assert obs[0]["put_volume"] == 1_500.0
        assert obs[0]["ratio"] == 0.25

    def test_missing_instruments_degrades_to_unavailable(
            self, no_instruments_dbs):
        """instruments.db MISSING → the ROOT book answers (both classes
        mixed) with the honest "class_filter": "unavailable" — never a
        fabricated empty PETR4 book, never a silent mixed read."""
        from data_sources.b3.cotahist.derivatives_query import put_call_ratio
        res = put_call_ratio(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "unavailable"
        obs = res["observations"]
        # the ROOT book: both classes' volumes
        assert obs[0]["call_volume"] == 6_000.0
        assert obs[0]["put_volume"] == 1_500.0


class TestOptionsChainClass:

    def test_class_chain_lists_only_the_class_series(self, class_dbs):
        from data_sources.b3.cotahist.derivatives_query import options_chain
        res = options_chain(underlying="PETR4", maturity="2027-01-15")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "exact"
        syms = {o["symbol"] for o in res["options"]}
        # PETRL26 + PETRW26 — the ON series (PETRJ26) stays out
        assert syms == {"PETRL26", "PETRW26"}
        assert res["count"] == 2

    def test_root_chain_lists_every_series(self, class_dbs):
        from data_sources.b3.cotahist.derivatives_query import options_chain
        res = options_chain(underlying="PETR", maturity="2027-01-15")
        assert res["status"] == "ok"
        assert "class_filter" not in res
        # the shared maturity carries every root series
        assert {o["symbol"] for o in res["options"]} == \
            {"PETRJ26", "PETRL26", "PETRW26"}

    def test_missing_instruments_chain_degrades_to_unavailable(
            self, no_instruments_dbs):
        from data_sources.b3.cotahist.derivatives_query import options_chain
        res = options_chain(underlying="PETR4", maturity="2027-01-15")
        assert res["status"] == "ok"
        assert res["class_filter"] == "unavailable"
        assert {o["symbol"] for o in res["options"]} == \
            {"PETRJ26", "PETRL26", "PETRW26"}


class TestAvailableMaturitiesClass:

    def test_class_counts_only_the_class_series(self, class_dbs):
        """The pill bar's counts read the class's own book: PETR4 sees
        ONE maturity with 2 series (the PETR3-only 2027-02-19 stays
        out); the root sees both maturities."""
        from data_sources.b3.cotahist.derivatives_query import (
            available_maturities,
        )
        res = available_maturities(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "exact"
        assert [(m["maturity"], m["count"]) for m in res["maturities"]] == \
            [("2027-01-15", 2)]

        root = available_maturities(underlying="PETR")
        assert [(m["maturity"], m["count"]) for m in root["maturities"]] == \
            [("2027-01-15", 3), ("2027-02-19", 1)]
        assert "class_filter" not in root

        on = available_maturities(underlying="PETR3")
        assert [(m["maturity"], m["count"]) for m in on["maturities"]] == \
            [("2027-01-15", 1), ("2027-02-19", 1)]

    def test_missing_instruments_maturities_degrade(
            self, no_instruments_dbs):
        from data_sources.b3.cotahist.derivatives_query import (
            available_maturities,
        )
        res = available_maturities(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["class_filter"] == "unavailable"
        # the ROOT counts answer
        assert [(m["maturity"], m["count"]) for m in res["maturities"]] == \
            [("2027-01-15", 3), ("2027-02-19", 1)]


class TestV2115SnapshotSelectionOrdering:
    """[v2.1.15] openai P1 (the v2.1.14 review) — the class's own
    universe owns every SELECTION query. The v2.1.14 order (discover
    maturity/refdate on the ROOT book, filter the class at the end)
    let the OTHER class's newer snapshot empty a class page: a
    PETR3-only maturity NEARER than the shared one selected the
    snapshot for a PETR4 chain and the late filter emptied it."""

    def _add_petrl3_only_maturity(self, class_dbs):
        """A PETR3-class series on 2026-12-18 — NEARER than the shared
        2027-01-15, so the ROOT discovery picks it (a PETR4 page used
        to answer an empty chain)."""
        import sqlite3
        conn = sqlite3.connect(str(class_dbs))
        conn.execute(
            """INSERT INTO cotahist_derivatives
               (refdate, bdi_code, symbol, market_type, open, high, low,
                close, best_bid, best_ask, trade_count, contracts, volume,
                strike, maturity, lot_size, underlying, option_type,
                strike_parsed, _ingested_at)
               VALUES (?, 78, 'PETRJ50', 60, 1.0, 1.0, 1.0, 1.0, 0.9, 1.1,
                       10, 100, 500.0, 10.0, '2026-12-18', 100, 'PETR',
                       'CALL', 10.0, '2026-12-03')""",
            (_REFDATE,))
        conn.commit()
        conn.close()

    def test_the_class_own_nearest_maturity_answers(self, class_dbs):
        self._add_petrl3_only_maturity(class_dbs)
        from data_sources.b3.cotahist.derivatives_query import options_chain
        res = options_chain(underlying="PETR4")
        # the PETR4 book's own nearest — NOT the PETR3-only 2026-12-18
        # (the old root discovery picked it and the late class filter
        # emptied the chain)
        assert res["status"] == "ok", res
        assert res["maturity"] == "2027-01-15"
        assert res["class_filter"] == "exact"
        assert {o["symbol"] for o in res["options"]} == {"PETRL26",
                                                         "PETRW26"}

    def test_volume_by_strike_the_same_own_universe(self, class_dbs):
        self._add_petrl3_only_maturity(class_dbs)
        from data_sources.b3.cotahist.derivatives_query import \
            volume_by_strike
        res = volume_by_strike(underlying="PETR4")
        assert res["status"] == "ok", res
        assert res["maturity"] == "2027-01-15"
        # the PETR4 strikes only — PETRJ50's strike never rides
        assert {s["strike"] for s in res["strikes"]} == {10.0}

    def test_the_class_own_latest_refdate_answers(self, class_dbs):
        """A NEWER PETR3 refdate must not empty the PETR4 chain: the
        latest-refdate pick runs on the CLASS rows (open_positions's
        own ordering bug, mirrored here on the cotahist chain)."""
        import sqlite3
        conn = sqlite3.connect(str(class_dbs))
        # PETR3-class row on a newer refdate
        conn.execute(
            """INSERT INTO cotahist_derivatives
               (refdate, bdi_code, symbol, market_type, open, high, low,
                close, best_bid, best_ask, trade_count, contracts, volume,
                strike, maturity, lot_size, underlying, option_type,
                strike_parsed, _ingested_at)
               VALUES ('2026-12-05', 78, 'PETRJ26', 60, 1.0, 1.0, 1.0, 1.0,
                       0.9, 1.1, 10, 100, 1.0, 10.0, '2027-01-15', 100,
                       'PETR', 'CALL', 10.0, '2026-12-05')""")
        conn.commit()
        conn.close()
        from data_sources.b3.cotahist.derivatives_query import options_chain
        res = options_chain(underlying="PETR4", maturity="2027-01-15")
        assert res["status"] == "ok", res
        # the PETR4 book's own latest refdate — 2026-12-03, not the
        # PETR3-only 2026-12-05
        assert res["refdate"] == "2026-12-03"
        assert {o["symbol"] for o in res["options"]} == {"PETRL26",
                                                         "PETRW26"}

    def test_the_class_symbols_cache_expires(self, class_dbs, monkeypatch):
        """[v2.1.15] openai P2 — the resolver cache is TTL-backed: an
        aged MISS (None) re-resolves after a fresh instruments sync
        instead of outliving its cause for the whole process."""
        import time as _time
        import data_sources.b3.cotahist.derivatives_query as dq
        # an aged miss — older than the negative TTL
        dq._CLASS_SYMBOLS_CACHE["PETR|PETR4"] = (
            _time.monotonic() - (dq._CLASS_NEG_TTL + 10.0), None)
        res = dq.put_call_ratio(underlying="PETR4")
        assert res["class_filter"] == "exact"
        # and the fresh answer is now cached
        assert dq._CLASS_SYMBOLS_CACHE["PETR|PETR4"][1] is not None
