"""tests/data_sources/b3/api/test_api_open_positions.py -- Open positions queries.

[v1.3] Tests for the open_positions() + lookup_option_positions() functions
added to data_sources/b3/api/query_engine.py for the options skill's new
"Posições em Aberto" tab.

Uses synthetic derivatives.db + instruments.db (in tmp_path). Never touches
real B3 data.
"""
from __future__ import annotations

import sqlite3
import pytest
from pathlib import Path

from data_sources.b3.api.catalog import B3_TABLES, ensure_schema


@pytest.fixture
def b3_open_pos_db(tmp_path, monkeypatch):
    """Create synthetic b3/derivatives.db + b3/instruments.db with open positions.

    Builds:
      - derivatives.db with 8 PETR options (4 CALL + 4 PUT) at strikes 36-42,
        plus a zero-position row (PETRG44) + a FORWARD row (PETRF38) that
        should be filtered out.
      - instruments.db with matching option metadata (ExrcPric, XprtnDt, etc.).
    """
    b3_dir = tmp_path / "b3"
    b3_dir.mkdir(parents=True, exist_ok=True)

    # ── derivatives.db ────────────────────────────────────────────────────
    deriv_path = b3_dir / B3_TABLES["derivatives"]["db_file"]
    conn = sqlite3.connect(str(deriv_path))
    conn.row_factory = sqlite3.Row
    deriv_cols = [
        "RptDt", "TckrSymb", "Asst", "ISIN", "SgmtNm",
        "OpnIntrst", "VartnOpnIntrst", "CvrdQty", "TtlBlckdPos",
        "UcvrdQty", "TtlPos", "BrrwrQty", "LndrQty", "FwdPric",
        "OptnStyle", "XprtnDt", "UndrlygTckrSymb",
    ]
    ensure_schema(conn, "derivatives", deriv_cols)

    deriv_samples = [
        # RptDt, Tckr, Asst, ISIN, Sgmt, OI, VarOI, Cvrd, Blckd, Ucvrd, Ttl, Brrwr, Lndr, Fwd, Style, Xprt, Undrlyg
        ("2026-01-15", "PETRG36", "PETR", "BRPETRACNPR6", "EQUITY CALL",
         "12.000", "500",  "4.000",  "2.000", "6.000", "12.000",
         "7.000", "5.000", "38,20", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRG38", "PETR", "BRPETRACNPR6", "EQUITY CALL",
         "30.000", "1.500", "10.000", "5.000",  "15.000", "30.000",
         "18.000", "12.000", "38,40", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRG40", "PETR", "BRPETRACNPR6", "EQUITY CALL",
         "50.000", "2.000", "20.000", "10.000", "20.000", "50.000",
         "30.000", "20.000", "38,60", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRG42", "PETR", "BRPETRACNPR6", "EQUITY CALL",
         "20.000", "-500",  "8.000",  "4.000", "8.000",  "20.000",
         "12.000", "8.000",  "38,80", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRS36", "PETR", "BRPETRACNPR6", "EQUITY PUT",
         "8.000",  "200",  "3.000",  "1.000", "4.000",  "8.000",
         "5.000", "3.000",  "38,20", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRS38", "PETR", "BRPETRACNPR6", "EQUITY PUT",
         "22.000", "800",   "8.000",  "3.000", "11.000", "22.000",
         "13.000", "9.000",  "38,40", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRS40", "PETR", "BRPETRACNPR6", "EQUITY PUT",
         "38.000", "1.200", "15.000", "5.000", "18.000", "38.000",
         "22.000", "16.000", "38,60", "AMER", "2026-08-17", "PETR4"),
        ("2026-01-15", "PETRS42", "PETR", "BRPETRACNPR6", "EQUITY PUT",
         "15.000", "-200",  "5.000",  "2.000", "8.000",  "15.000",
         "9.000", "6.000",  "38,80", "AMER", "2026-08-17", "PETR4"),
        # Zero-position row — should be filtered out.
        ("2026-01-15", "PETRG44", "PETR", "BRPETRACNPR6", "EQUITY CALL",
         "0", "0", "0", "0", "0", "0", "0", "0", "39,00", "AMER", "2026-08-17", "PETR4"),
        # FORWARD segment — should be filtered out (not EQUITY CALL/PUT).
        ("2026-01-15", "PETRF38", "PETR", "BRPETRACNPR6", "FORWARD",
         "99.999", "0", "0", "0", "0", "99.999", "0", "0", "38,40", "AMER", "2026-08-17", "PETR4"),
    ]
    for row in deriv_samples:
        conn.execute(
            "INSERT INTO derivatives (" + ", ".join(deriv_cols) + ", _ingested_at) "
            "VALUES (" + ", ".join(["?"] * (len(deriv_cols) + 1)) + ")",
            row + ("2026-01-15T12:00:00",),
        )
    conn.execute(
        "INSERT INTO sync_state (table_name, date, synced_at, row_count, page_count) "
        "VALUES ('derivatives', '2026-01-15', '2026-01-15T12:00:00', 10, 1)"
    )
    conn.commit()
    conn.close()

    # ── instruments.db ────────────────────────────────────────────────────
    instr_path = b3_dir / B3_TABLES["instruments"]["db_file"]
    conn = sqlite3.connect(str(instr_path))
    conn.row_factory = sqlite3.Row
    instr_cols = [
        "RptDt", "TckrSymb", "ISIN", "SgmtNm", "CrpnNm",
        "ExrcPric", "XprtnDt", "OptnStyle", "OptnTp", "UndrlygTckrSymb1",
    ]
    ensure_schema(conn, "instruments", instr_cols)

    instr_samples = [
        ("PETRG36", "36,00", "2026-08-17", "AMER", "Call", "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRG38", "38,00", "2026-08-17", "AMER", "Call", "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRG40", "40,00", "2026-08-17", "AMER", "Call", "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRG42", "42,00", "2026-08-17", "AMER", "Call", "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRS36", "36,00", "2026-08-17", "AMER", "Put",  "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRS38", "38,00", "2026-08-17", "AMER", "Put",  "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRS40", "40,00", "2026-08-17", "AMER", "Put",  "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETRS42", "42,00", "2026-08-17", "AMER", "Put",  "PETROLEO BRASILEIRO S.A. PETROBRAS", "PETR4"),
        ("PETR4",   "",      "",           "",     "",     "PETROLEO BRASILEIRO S.A. PETROBRAS", ""),
    ]
    for ticker, exrc, xprt, style, optp, crpn, undr in instr_samples:
        conn.execute(
            "INSERT INTO instruments (RptDt, TckrSymb, CrpnNm, ExrcPric, XprtnDt, "
            "OptnStyle, OptnTp, UndrlygTckrSymb1, _ingested_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-01-15", ticker, crpn, exrc, xprt, style, optp, undr,
             "2026-01-15T12:00:00"),
        )
    conn.execute(
        "INSERT INTO sync_state (table_name, date, synced_at, row_count, page_count) "
        "VALUES ('instruments', '2026-01-15', '2026-01-15T12:00:00', 9, 1)"
    )
    conn.commit()
    conn.close()

    # ── Monkeypatch db_path + connect ─────────────────────────────────────
    def mock_db_path(table_name):
        return b3_dir / B3_TABLES[table_name]["db_file"]

    def mock_connect(table_name, read_only=True):
        path = b3_dir / B3_TABLES[table_name]["db_file"]
        if not path.exists():
            if read_only:
                raise FileNotFoundError(f"B3 {table_name} database not found at {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
        if read_only:
            c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        else:
            c = sqlite3.connect(str(path))
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.b3.api.catalog.db_path", mock_db_path)
    monkeypatch.setattr("data_sources.b3.api.catalog.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.db_path", mock_db_path)
    return b3_dir


class TestOpenPositions:
    def test_open_positions_basic(self, b3_open_pos_db):
        """open_positions() returns the 8 expected PETR options (zero + FORWARD filtered)."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        assert result["underlying"] == "PETR"
        assert result["count"] == 8  # 10 rows - 1 zero-position - 1 FORWARD
        assert result["instruments_ok"] is True
        assert result["refdate"] == "2026-01-15"

    def test_open_positions_normalizes_ticker(self, b3_open_pos_db):
        """open_positions('PETR4') strips the trailing digit."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR4")
        assert result["status"] == "ok"
        assert result["underlying"] == "PETR"

    def test_open_positions_summary(self, b3_open_pos_db):
        """Summary aggregates CALL vs PUT totals correctly."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        summary = result["summary"]
        # CALL OI = 12+30+50+20 = 112 thousand contracts.
        assert summary["CALL"]["oi"] == 112_000
        # PUT OI = 8+22+38+15 = 83 thousand contracts.
        assert summary["PUT"]["oi"] == 83_000
        # CALL covered = 4+10+20+8 = 42.
        assert summary["CALL"]["covered"] == 42_000
        # CALL holders (BrrwrQty) = 7+18+30+12 = 67.
        assert summary["CALL"]["holders"] == 67_000
        # CALL writers (LndrQty) = 5+12+20+8 = 45.
        assert summary["CALL"]["writers"] == 45_000

    def test_open_positions_by_strike(self, b3_open_pos_db):
        """by_strike aggregates OI per strike for the bar chart."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        by_strike = result["by_strike"]
        # 4 strikes (36, 38, 40, 42), sorted ascending.
        assert len(by_strike) == 4
        assert by_strike[0]["strike"] == 36.0
        assert by_strike[-1]["strike"] == 42.0
        # Strike 36: CALL OI = 12000, PUT OI = 8000.
        s36 = next(s for s in by_strike if s["strike"] == 36.0)
        assert s36["call_oi"] == 12_000
        assert s36["put_oi"] == 8_000
        assert s36["call_count"] == 1
        assert s36["put_count"] == 1

    def test_open_positions_detail_join(self, b3_open_pos_db):
        """Detail rows include strike + expiration from instruments.db join."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        detail = result["detail"]
        # Find PETRG38 — should have strike=38.0 + expiration=2026-08-17.
        g38 = next(d for d in detail if d["ticker"] == "PETRG38")
        assert g38["strike"] == 38.0
        assert g38["expiration"] == "2026-08-17"
        assert g38["optn_style"] == "AMER"
        assert g38["company"] == "PETROLEO BRASILEIRO S.A. PETROBRAS"
        # days_to_expiration should be a non-negative int (computed from today).
        assert g38["days_to_expiration"] is not None
        assert isinstance(g38["days_to_expiration"], int)

    def test_open_positions_filters_zero_position(self, b3_open_pos_db):
        """PETRG44 has all-zero positions → excluded from detail."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        tickers = [d["ticker"] for d in result["detail"]]
        assert "PETRG44" not in tickers

    def test_open_positions_filters_forward_segment(self, b3_open_pos_db):
        """PETRF38 (FORWARD segment) → excluded from detail."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        tickers = [d["ticker"] for d in result["detail"]]
        assert "PETRF38" not in tickers

    def test_open_positions_not_found(self, b3_open_pos_db):
        """open_positions('XXXX') → not_found (no matching tickers)."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="XXXX")
        assert result["status"] == "not_found"

    def test_open_positions_no_underlying(self, b3_open_pos_db):
        """open_positions('') → error."""
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="")
        assert result["status"] == "error"

    def test_open_positions_not_synced(self, tmp_path, monkeypatch):
        """If derivatives.db doesn't exist → not_synced."""
        from data_sources.b3.api.catalog import B3_TABLES

        b3_dir = tmp_path / "b3"
        b3_dir.mkdir(parents=True, exist_ok=True)

        def mock_db_path(table_name):
            return b3_dir / B3_TABLES[table_name]["db_file"]

        def mock_connect(table_name, read_only=True):
            path = b3_dir / B3_TABLES[table_name]["db_file"]
            if not path.exists() and read_only:
                raise FileNotFoundError(f"B3 {table_name} database not found at {path}")
            if read_only:
                c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            else:
                c = sqlite3.connect(str(path))
            c.row_factory = sqlite3.Row
            return c

        monkeypatch.setattr("data_sources.b3.api.catalog.db_path", mock_db_path)
        monkeypatch.setattr("data_sources.b3.api.catalog.connect", mock_connect)
        monkeypatch.setattr("data_sources.b3.api.query_engine.connect", mock_connect)
        monkeypatch.setattr("data_sources.b3.api.query_engine.db_path", mock_db_path)

        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "not_synced"

    def test_open_positions_picks_the_LATEST_rptdt_not_the_busiest(
            self, b3_open_pos_db):
        """[v2.1.10] the three-review finding (openai 1.3 + deepseek 2 +
        claude 1): the sync RETAINS older reporting dates, and after a
        monthly expiry the NEWER snapshot can carry FEWER series — the
        old frequency heuristic (Counter.most_common) pinned the view to
        the OLDER, busier snapshot. max(RptDt) owns the one-snapshot
        contract now: a newer-but-thinner snapshot WINS."""
        import data_sources.b3.api.query_engine as qe
        from data_sources.b3.api.catalog import B3_TABLES
        path = b3_open_pos_db / B3_TABLES["derivatives"]["db_file"]
        conn = sqlite3.connect(str(path))
        # the NEWER day carries only ONE call series (a post-expiry
        # read): 9 older rows vs 1 newer row — the frequency heuristic
        # would read the older day.
        conn.execute(
            "INSERT INTO derivatives (RptDt, TckrSymb, Asst, ISIN, SgmtNm, "
            "OpnIntrst, VartnOpnIntrst, CvrdQty, TtlBlckdPos, UcvrdQty, "
            "TtlPos, BrrwrQty, LndrQty, FwdPric, OptnStyle, XprtnDt, "
            "UndrlygTckrSymb, _ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,"
            "?,?,?,?,?,?,?,?)",
            ("2026-02-10", "PETRG38", "PETR", "BRPETRACNPR6",
             "EQUITY CALL", "9.000", "0", "3.000", "1.000", "5.000",
             "9.000", "5.000", "4.000", "38,40", "AMER", "2026-08-17",
             "PETR4", "2026-02-10T12:00:00"))
        conn.commit()
        conn.close()

        result = qe.open_positions(underlying="PETR")
        assert result["status"] == "ok"
        # the chosen refdate is the LATEST day, not the most frequent
        assert result["refdate"] == "2026-02-10"
        # and the rows are constrained to it (one call series only)
        assert result["summary"]["CALL"]["oi"] == 9_000
        assert result["summary"]["PUT"]["oi"] == 0
        assert len(result["detail"]) == 1
        assert result["detail"][0]["ticker"] == "PETRG38"


class TestLookupOptionPositions:
    def test_lookup_basic(self, b3_open_pos_db):
        """lookup_option_positions('PETRG38') returns the row's positions."""
        from data_sources.b3.api.query_engine import lookup_option_positions
        result = lookup_option_positions(ticker="PETRG38")
        assert result["status"] == "ok"
        assert result["ticker"] == "PETRG38"
        assert result["oi"] == 30_000
        assert result["covered"] == 10_000
        assert result["uncovered"] == 15_000
        assert result["holders"] == 18_000
        assert result["writers"] == 12_000
        assert result["forward"] == 38.40

    def test_lookup_reads_the_latest_rptdt(self, b3_open_pos_db):
        """[v2.1.10] openai 1.1 — the single-ticker lookup used to be a
        bare ``LIMIT 1`` over every retained reporting date (an
        ARBITRARY historical snapshot). The newest reporting date for
        that ticker owns the row now."""
        from data_sources.b3.api.catalog import B3_TABLES
        import data_sources.b3.api.query_engine as qe
        path = b3_open_pos_db / B3_TABLES["derivatives"]["db_file"]
        conn = sqlite3.connect(str(path))
        # a NEWER snapshot for the SAME ticker (the post-expiry read)
        conn.execute(
            "INSERT INTO derivatives (RptDt, TckrSymb, Asst, ISIN, SgmtNm, "
            "OpnIntrst, VartnOpnIntrst, CvrdQty, TtlBlckdPos, UcvrdQty, "
            "TtlPos, BrrwrQty, LndrQty, FwdPric, OptnStyle, XprtnDt, "
            "UndrlygTckrSymb, _ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,"
            "?,?,?,?,?,?,?,?)",
            ("2026-02-10", "PETRG38", "PETR", "BRPETRACNPR6",
             "EQUITY CALL", "7.000", "0", "2.000", "1.000", "4.000",
             "7.000", "4.000", "3.000", "38,40", "AMER", "2026-08-17",
             "PETR4", "2026-02-10T12:00:00"))
        conn.commit()
        conn.close()
        result = qe.lookup_option_positions(ticker="PETRG38")
        assert result["status"] == "ok"
        assert result["oi"] == 7_000       # the NEWEST snapshot's row

    def test_lookup_not_found(self, b3_open_pos_db):
        """lookup_option_positions('XXXX') → not_found."""
        from data_sources.b3.api.query_engine import lookup_option_positions
        result = lookup_option_positions(ticker="XXXX")
        assert result["status"] == "not_found"

    def test_lookup_no_ticker(self, b3_open_pos_db):
        """lookup_option_positions('') → error."""
        from data_sources.b3.api.query_engine import lookup_option_positions
        result = lookup_option_positions(ticker="")
        assert result["status"] == "error"

    def test_lookup_normalizes_case(self, b3_open_pos_db):
        """lookup_option_positions('petrg38') is case-insensitive."""
        from data_sources.b3.api.query_engine import lookup_option_positions
        result = lookup_option_positions(ticker="petrg38")
        assert result["status"] == "ok"
        assert result["ticker"] == "PETRG38"


# ── [v2.1.9] THE EVOLUÇÃO FIXTURE — TWO retained RptDt days ──────────────────
#
# The user's workbook ("PETR4 - 17.0": the Opções sheet = one row per
# day) rebuilt from the app's own derivatives.db: the sync engine
# RETAINS every reporting date it has synced, so the history accrues
# one snapshot per synced day. Day 1 (2026-01-14) carries an extra call
# strike (PETRG44) with NO instruments join — the composite drops it
# from the weighted sums and the joined_* count discloses the gap (the
# honest coverage, never a silently wrong number).

@pytest.fixture
def b3_open_pos_hist_db(tmp_path, monkeypatch):
    b3_dir = tmp_path / "b3"
    b3_dir.mkdir(parents=True, exist_ok=True)

    deriv_path = b3_dir / B3_TABLES["derivatives"]["db_file"]
    conn = sqlite3.connect(str(deriv_path))
    conn.row_factory = sqlite3.Row
    deriv_cols = [
        "RptDt", "TckrSymb", "Asst", "ISIN", "SgmtNm",
        "OpnIntrst", "VartnOpnIntrst", "CvrdQty", "TtlBlckdPos",
        "UcvrdQty", "TtlPos", "BrrwrQty", "LndrQty", "FwdPric",
        "OptnStyle", "XprtnDt", "UndrlygTckrSymb",
    ]
    ensure_schema(conn, "derivatives", deriv_cols)

    def _row(date, tckr, sgmt, ttl):
        return (date, tckr, "PETR", "BRPETRACNPR6", sgmt,
                str(ttl), "0", "0", "0", "0", str(ttl), "0", "0",
                "38,40", "AMER", "2026-08-17", "PETR4")

    # day 1 — 2026-01-14: the smaller book + the UNJOINED strike-44 call
    hist_samples = [
        _row("2026-01-14", "PETRG36", "EQUITY CALL", 10_000),
        _row("2026-01-14", "PETRG38", "EQUITY CALL", 20_000),
        _row("2026-01-14", "PETRG40", "EQUITY CALL", 30_000),
        _row("2026-01-14", "PETRG44", "EQUITY CALL", 4_000),   # no join
        _row("2026-01-14", "PETRS36", "EQUITY PUT", 6_000),
        _row("2026-01-14", "PETRS38", "EQUITY PUT", 12_000),
        _row("2026-01-14", "PETRS40", "EQUITY PUT", 20_000),
    ]
    # day 2 — 2026-01-15: the same book as b3_open_pos_db (4+4 strikes)
    for date, tckr, sgmt, ttl in [
        ("2026-01-15", "PETRG36", "EQUITY CALL", 12_000),
        ("2026-01-15", "PETRG38", "EQUITY CALL", 30_000),
        ("2026-01-15", "PETRG40", "EQUITY CALL", 50_000),
        ("2026-01-15", "PETRG42", "EQUITY CALL", 20_000),
        ("2026-01-15", "PETRS36", "EQUITY PUT", 8_000),
        ("2026-01-15", "PETRS38", "EQUITY PUT", 22_000),
        ("2026-01-15", "PETRS40", "EQUITY PUT", 38_000),
        ("2026-01-15", "PETRS42", "EQUITY PUT", 15_000),
    ]:
        hist_samples.append(_row(date, tckr, sgmt, ttl))

    for row in hist_samples:
        conn.execute(
            "INSERT INTO derivatives (" + ", ".join(deriv_cols) + ", _ingested_at) "
            "VALUES (" + ", ".join(["?"] * (len(deriv_cols) + 1)) + ")",
            row + ("2026-01-15T12:00:00",),
        )
    conn.execute(
        "INSERT INTO sync_state (table_name, date, synced_at, row_count, page_count) "
        "VALUES ('derivatives', '2026-01-15', '2026-01-15T12:00:00', 15, 1)"
    )
    conn.commit()
    conn.close()

    # instruments.db — PETRG44 deliberately MISSING (the unjoined series)
    instr_path = b3_dir / B3_TABLES["instruments"]["db_file"]
    conn = sqlite3.connect(str(instr_path))
    conn.row_factory = sqlite3.Row
    instr_cols = [
        "RptDt", "TckrSymb", "ISIN", "SgmtNm", "CrpnNm",
        "ExrcPric", "XprtnDt", "OptnStyle", "OptnTp", "UndrlygTckrSymb1",
    ]
    ensure_schema(conn, "instruments", instr_cols)
    for ticker, exrc in [
        ("PETRG36", "36,00"), ("PETRG38", "38,00"), ("PETRG40", "40,00"),
        ("PETRG42", "42,00"),
        ("PETRS36", "36,00"), ("PETRS38", "38,00"), ("PETRS40", "40,00"),
        ("PETRS42", "42,00"),
    ]:
        conn.execute(
            "INSERT INTO instruments (RptDt, TckrSymb, CrpnNm, ExrcPric, XprtnDt, "
            "OptnStyle, OptnTp, UndrlygTckrSymb1, _ingested_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2026-01-15", ticker, "PETROLEO BRASILEIRO S.A. PETROBRAS",
             exrc, "2026-08-17", "AMER",
             "Call" if "G" in ticker else "Put", "PETR4",
             "2026-01-15T12:00:00"),
        )
    conn.execute(
        "INSERT INTO sync_state (table_name, date, synced_at, row_count, page_count) "
        "VALUES ('instruments', '2026-01-15', '2026-01-15T12:00:00', 8, 1)"
    )
    conn.commit()
    conn.close()

    def mock_db_path(table_name):
        return b3_dir / B3_TABLES[table_name]["db_file"]

    def mock_connect(table_name, read_only=True):
        path = b3_dir / B3_TABLES[table_name]["db_file"]
        if not path.exists() and read_only:
            raise FileNotFoundError(f"B3 {table_name} database not found at {path}")
        if read_only:
            c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        else:
            c = sqlite3.connect(str(path))
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.b3.api.catalog.db_path", mock_db_path)
    monkeypatch.setattr("data_sources.b3.api.catalog.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.db_path", mock_db_path)
    return b3_dir


class TestOpenPositionsHistory:
    """[v2.1.9] open_positions_history — the Opções Evolução data layer.

    One row per retained RptDt: the series counts + the COMPOSITE strike
    médio per side (Σ(strike × TtlPos) / Σ(TtlPos) — the user's workbook
    PM C; the count-based simple PM is obsolete and NOT built).
    """

    def test_history_two_days_ascending(self, b3_open_pos_hist_db):
        from data_sources.b3.api.query_engine import open_positions_history
        result = open_positions_history(underlying="PETR")
        assert result["status"] == "ok"
        assert result["underlying"] == "PETR"
        assert result["instruments_ok"] is True
        days = result["days"]
        assert [d["date"] for d in days] == ["2026-01-14", "2026-01-15"]

    def test_history_composite_medium_math(self, b3_open_pos_hist_db):
        """The workbook's PM C formula per day and side.

        Day 2 (2026-01-15) calls: (36·12k + 38·30k + 40·50k + 42·20k)/112k
        = 4 412 000 / 112 000 = 39.3928571…
        Day 2 puts: (36·8k + 38·22k + 40·38k + 42·15k)/83k = 3 274 000/83k
        = 39.4457831…
        """
        from data_sources.b3.api.query_engine import open_positions_history
        days = open_positions_history(underlying="PETR")["days"]
        d2 = days[1]
        assert d2["call_count"] == 4
        assert d2["put_count"] == 4
        assert d2["joined_call"] == 4
        assert d2["joined_put"] == 4
        assert d2["call_pmc"] == pytest.approx(4_412_000 / 112_000, abs=1e-4)
        assert d2["put_pmc"] == pytest.approx(3_274_000 / 83_000, abs=1e-4)
        assert d2["call_oi"] == 112_000
        assert d2["put_oi"] == 83_000

    def test_history_unjoined_series_drops_from_composite(
            self, b3_open_pos_hist_db):
        """Day 1's PETRG44 has NO instruments join — the composite drops
        it from the weighted sums (joined_call discloses the gap: 3 of 4).

        Day 1 calls (joined only): (36·10k + 38·20k + 40·30k)/60k
        = 2 320 000/60 000 = 38.6666…
        """
        from data_sources.b3.api.query_engine import open_positions_history
        days = open_positions_history(underlying="PETR")["days"]
        d1 = days[0]
        assert d1["call_count"] == 4          # the strike-44 series HAS position
        assert d1["joined_call"] == 3          # but NO strike join
        assert d1["call_pmc"] == pytest.approx(2_320_000 / 60_000, abs=1e-4)
        # puts: all 3 joined — (36·6k + 38·12k + 40·20k)/38k = 1 472 000/38k
        assert d1["put_pmc"] == pytest.approx(1_472_000 / 38_000, abs=1e-4)

    def test_history_normalizes_ticker(self, b3_open_pos_hist_db):
        from data_sources.b3.api.query_engine import open_positions_history
        assert open_positions_history(
            underlying="PETR4")["underlying"] == "PETR"

    def test_history_not_synced(self, tmp_path, monkeypatch):
        from data_sources.b3.api.query_engine import open_positions_history

        b3_dir = tmp_path / "b3"
        b3_dir.mkdir(parents=True, exist_ok=True)

        def mock_db_path(table_name):
            return b3_dir / B3_TABLES[table_name]["db_file"]

        def mock_connect(table_name, read_only=True):
            path = b3_dir / B3_TABLES[table_name]["db_file"]
            if not path.exists() and read_only:
                raise FileNotFoundError(
                    f"B3 {table_name} database not found at {path}")
            c = sqlite3.connect(str(path))
            c.row_factory = sqlite3.Row
            return c

        monkeypatch.setattr("data_sources.b3.api.catalog.db_path", mock_db_path)
        monkeypatch.setattr("data_sources.b3.api.catalog.connect",
                            mock_connect)
        monkeypatch.setattr(
            "data_sources.b3.api.query_engine.connect", mock_connect)
        monkeypatch.setattr(
            "data_sources.b3.api.query_engine.db_path", mock_db_path)
        assert open_positions_history(
            underlying="PETR")["status"] == "not_synced"

    def test_history_no_underlying(self, b3_open_pos_hist_db):
        from data_sources.b3.api.query_engine import open_positions_history
        assert open_positions_history(underlying="")["status"] == "error"


class TestOpenPositionsMultiDateFix:
    """[v2.1.9] The multi-date aggregate fix — open_positions reads ONLY
    the chosen refdate's rows (the retained older RptDt days must never
    leak into the one-day KPIs/walls/totals — openai's B / deepseek's
    confirmation)."""

    def test_open_positions_reads_only_the_latest_refdate(
            self, b3_open_pos_hist_db):
        from data_sources.b3.api.query_engine import open_positions
        result = open_positions(underlying="PETR")
        assert result["status"] == "ok"
        assert result["refdate"] == "2026-01-15"
        # ONLY day 2's book: 8 series (not 15 rows / 12 series across days)
        assert result["count"] == 8
        summary = result["summary"]
        assert summary["CALL"]["oi"] == 112_000   # day 2 only
        assert summary["PUT"]["oi"] == 83_000



# ════════════════════════════════════════════════════════════════════════════
# [v2.1.14] THE EXACT ON/PN CLASS — open_positions/open_positions_history
# filter the book to the class's own series when the caller passes a FULL
# class ticker (via the instruments UndrlygTckrSymb1 metadata, the Asst
# column as fallback), and disclose the resolution in the payload
# ("underlying_class"/"class_filter"); the root read is unchanged.
# ════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def b3_class_pos_db(tmp_path, monkeypatch):
    """derivatives.db + instruments.db with BOTH PETR classes.

    The derivatives rows carry the ROOT Asst ('PETR' — the realistic CSV
    shape), so the class separation must come from the instruments
    metadata (UndrlygTckrSymb1):
      PETR4-class (PN): PETRL36/PETRL38 calls + PETRW38 put
      PETR3-class (ON): PETRJ36 call + PETRN38 put
    """
    b3_dir = tmp_path / "b3"
    b3_dir.mkdir(parents=True, exist_ok=True)

    # ── derivatives.db (Asst carries the ROOT — the class lives in
    #    instruments only) ───────────────────────────────────────────────
    deriv_path = b3_dir / B3_TABLES["derivatives"]["db_file"]
    conn = sqlite3.connect(str(deriv_path))
    conn.row_factory = sqlite3.Row
    deriv_cols = [
        "RptDt", "TckrSymb", "Asst", "ISIN", "SgmtNm",
        "OpnIntrst", "VartnOpnIntrst", "CvrdQty", "TtlBlckdPos",
        "UcvrdQty", "TtlPos", "BrrwrQty", "LndrQty", "FwdPric",
        "OptnStyle", "XprtnDt", "UndrlygTckrSymb",
    ]
    ensure_schema(conn, "derivatives", deriv_cols)

    # (tckr, sgmt, oi) — one RptDt, every TtlPos > 0
    class_samples = [
        # PETR4-class (PN) book
        ("PETRL36", "EQUITY CALL", "12.000"),
        ("PETRL38", "EQUITY CALL", "30.000"),
        ("PETRW38", "EQUITY PUT",  "22.000"),
        # PETR3-class (ON) book
        ("PETRJ36", "EQUITY CALL", "5.000"),
        ("PETRN38", "EQUITY PUT",  "7.000"),
    ]
    for tckr, sgmt, oi in class_samples:
        conn.execute(
            "INSERT INTO derivatives (" + ", ".join(deriv_cols)
            + ", _ingested_at) VALUES ("
            + ", ".join(["?"] * (len(deriv_cols) + 1)) + ")",
            ("2026-01-15", tckr, "PETR", "BRPETRACNPR6", sgmt,
             oi, "0", "0", "0", "0", oi, "0", "0", "38,40",
             "AMER", "2026-08-17", "PETR4", "2026-01-15T12:00:00"))
    conn.execute(
        "INSERT INTO sync_state (table_name, date, synced_at, row_count, page_count) "
        "VALUES ('derivatives', '2026-01-15', '2026-01-15T12:00:00', 5, 1)")
    conn.commit()
    conn.close()

    # ── instruments.db: the class map (UndrlygTckrSymb1) ─────────────────
    instr_path = b3_dir / B3_TABLES["instruments"]["db_file"]
    conn = sqlite3.connect(str(instr_path))
    conn.row_factory = sqlite3.Row
    instr_cols = [
        "RptDt", "TckrSymb", "CrpnNm", "ExrcPric", "XprtnDt",
        "OptnStyle", "OptnTp", "UndrlygTckrSymb1",
    ]
    ensure_schema(conn, "instruments", instr_cols)
    cls_map = {
        "PETRL36": ("36,00", "Call", "PETR4"),
        "PETRL38": ("38,00", "Call", "PETR4"),
        "PETRW38": ("38,00", "Put",  "PETR4"),
        "PETRJ36": ("36,00", "Call", "PETR3"),
        "PETRN38": ("38,00", "Put",  "PETR3"),
    }
    for tckr, (exrc, optp, undr) in cls_map.items():
        conn.execute(
            "INSERT INTO instruments (RptDt, TckrSymb, CrpnNm, ExrcPric, "
            "XprtnDt, OptnStyle, OptnTp, UndrlygTckrSymb1, _ingested_at) "
            "VALUES (?, ?, 'PETROBRAS', ?, '2026-08-17', 'AMER', ?, ?, ?)",
            ("2026-01-15", tckr, exrc, optp, undr,
             "2026-01-15T12:00:00"))
    conn.commit()
    conn.close()

    def mock_db_path(table_name):
        return b3_dir / B3_TABLES[table_name]["db_file"]

    def mock_connect(table_name, read_only=True):
        path = b3_dir / B3_TABLES[table_name]["db_file"]
        if not path.exists() and read_only:
            raise FileNotFoundError(f"B3 {table_name} database not found at {path}")
        if read_only:
            c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        else:
            c = sqlite3.connect(str(path))
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.b3.api.catalog.db_path", mock_db_path)
    monkeypatch.setattr("data_sources.b3.api.catalog.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.connect", mock_connect)
    monkeypatch.setattr("data_sources.b3.api.query_engine.db_path", mock_db_path)
    return b3_dir


class TestV2114OpenPositionsClass:

    def test_class_ticker_filters_to_the_class_book(self, b3_class_pos_db):
        """open_positions('PETR4') reads ONLY the PETR4-class series (the
        instruments UndrlygTckrSymb1 resolution) and discloses it."""
        from data_sources.b3.api.query_engine import open_positions
        res = open_positions(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["underlying"] == "PETR"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "exact"
        tickers = {d["ticker"] for d in res["detail"]}
        # the ON series (PETRJ36/PETRN38) never leak into the PN page
        assert tickers == {"PETRL36", "PETRL38", "PETRW38"}
        assert res["count"] == 3
        # the summary reads the class's own book: 12k + 30k calls, 22k puts
        assert res["summary"]["CALL"]["oi"] == 42_000
        assert res["summary"]["PUT"]["oi"] == 22_000

    def test_the_other_class_reads_its_own_book(self, b3_class_pos_db):
        """The ON twin: open_positions('PETR3') — the filter is
        symmetric, not a PETR4 hardcode."""
        from data_sources.b3.api.query_engine import open_positions
        res = open_positions(underlying="PETR3")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR3"
        assert res["class_filter"] == "exact"
        assert {d["ticker"] for d in res["detail"]} == {"PETRJ36", "PETRN38"}
        assert res["summary"]["CALL"]["oi"] == 5_000
        assert res["summary"]["PUT"]["oi"] == 7_000

    def test_root_ticker_is_unchanged(self, b3_class_pos_db):
        """open_positions('PETR') reads the mixed book with NO class
        separation (the root read is unchanged)."""
        from data_sources.b3.api.query_engine import open_positions
        res = open_positions(underlying="PETR")
        assert res["status"] == "ok"
        assert res.get("underlying_class", None) is None
        assert res.get("class_filter", None) is None
        assert res["count"] == 5
        assert res["summary"]["CALL"]["oi"] == 47_000   # both classes
        assert res["summary"]["PUT"]["oi"] == 29_000

    def test_the_legacy_fixture_reads_exact_through_instruments(
            self, b3_open_pos_db):
        """The v1.3 fixture maps every PETR series to PETR4 — a PETR4
        call resolves exact and keeps the whole (PETR4-only) book."""
        from data_sources.b3.api.query_engine import open_positions
        res = open_positions(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["class_filter"] == "exact"
        assert res["underlying_class"] == "PETR4"
        assert res["count"] == 8


class TestV2114OpenPositionsHistoryClass:

    def test_class_history_counts_only_the_class_series(
            self, b3_class_pos_db):
        """open_positions_history('PETR4') — the Evolução walk reads the
        class's own book and discloses the resolution."""
        from data_sources.b3.api.query_engine import open_positions_history
        res = open_positions_history(underlying="PETR4")
        assert res["status"] == "ok"
        assert res["underlying_class"] == "PETR4"
        assert res["class_filter"] == "exact"
        days = res["days"]
        assert len(days) == 1
        # the PN book: 2 call series + 1 put series
        assert days[0]["call_count"] == 2
        assert days[0]["put_count"] == 1
        assert days[0]["call_oi"] == 42_000
        assert days[0]["put_oi"] == 22_000

    def test_root_history_is_unchanged(self, b3_class_pos_db):
        from data_sources.b3.api.query_engine import open_positions_history
        res = open_positions_history(underlying="PETR")
        assert res["status"] == "ok"
        assert res.get("underlying_class", None) is None
        assert res.get("class_filter", None) is None
        days = res["days"]
        assert len(days) == 1
        # the mixed book: 3 call series + 2 put series
        assert days[0]["call_count"] == 3
        assert days[0]["put_count"] == 2
