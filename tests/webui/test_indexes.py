"""tests/webui/test_indexes.py — the Mercado → Índices family area
(B3 index compositions + the [v2.0.11] rank-evolution feature).

The rank history round (the user's ask: "create a way to save rank per
ticker, so show evolution as one company raises or lower on that
rank"):

  - THE SAVE: every sync writes one rank_history snapshot per
    (ticker, day) + a one-time backfill of the historical ref_dates
    already in index_constituents
  - THE QUERY: rank_history() answers the dates + per-ticker ranks
  - THE VIEW: the constituents table wears the ticker suffix pill (the
    user's color-scheme ask) + the Δ column vs the previous snapshot,
    the movers chart (y REVERSED — rank 1 on top) and the per-date rank
    matrix (entries, exits, "—" for out-of-index days)
  - one snapshot only → no Δ column and no movers chart, but the rank
    MATRIX renders with its one-snapshot note ([v2.0.11 fix 1]: the
    feature is visible from day one — a fresh install used to see
    NOTHING until the second sync day)

Run:  python -m pytest tests/webui/test_indexes.py -v
"""
from __future__ import annotations

import sqlite3

import pytest

from webui.adapters.contract import error_payload  # noqa: F401


# ── the synthetic index.db every test patches onto ──────────────────────────

_CONS_D1 = [
    {"ticker": "VALE3", "company_name": "Vale ON", "type": "ON  N1",
     "theorical_qty": 1000, "participation": 10.0, "rank": 1},
    {"ticker": "PETR4", "company_name": "Petrobras PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 8.0, "rank": 2},
    {"ticker": "ITUB4", "company_name": "Itau PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 6.0, "rank": 3},
]
# day 2: PETR4 ↑ to 1, VALE3 ↓ to 2, ITUB4 OUT, BBAS3 IN
_CONS_D2 = [
    {"ticker": "PETR4", "company_name": "Petrobras PN", "type": "PN  N1",
     "theorical_qty": 1000, "participation": 9.0, "rank": 1},
    {"ticker": "VALE3", "company_name": "Vale ON", "type": "ON  N1",
     "theorical_qty": 1000, "participation": 8.5, "rank": 2},
    {"ticker": "BBAS3", "company_name": "Banco do Brasil ON",
     "type": "ON  N1", "theorical_qty": 1000, "participation": 5.0,
     "rank": 3},
]


def _tmp_index_db(tmp_path, snapshots=(("2026-12-01", _CONS_D1),
                                        ("2026-12-02", _CONS_D2))):
    """A real index.db under tmp_path carrying the rank_history rows —
    connect() reads it through catalog.db_path, which the fixture
    patches."""
    from data_sources.b3.index import catalog
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    for snap_date, cons in snapshots:
        for c in cons:
            conn.execute(
                """INSERT OR REPLACE INTO rank_history
                   (index_code, ticker, company_name, rank, participation,
                    snap_date) VALUES (?, ?, ?, ?, ?, ?)""",
                ("IBOV", c["ticker"], c["company_name"], c["rank"],
                 c["participation"], snap_date))
    conn.commit()
    conn.close()
    return db


@pytest.fixture()
def index_db(tmp_path, monkeypatch):
    """The two-day rank history + the day-2 composition as the live one."""
    from data_sources.b3.index import catalog
    _tmp_index_db(tmp_path)
    monkeypatch.setattr(catalog, "db_path", lambda: (
        tmp_path / "index.db"))

    import webui.services.indexes as ixmod
    # the per-index view reads the CURRENT composition through
    # _index_data (query_index) — the service reads the same DB, so a
    # real query would work; the day-2 list is stubbed for determinism.
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa",
        "description": "Principal índice", "ref_date": "2026-12-02",
        "constituents": _CONS_D2})
    return tmp_path


# ── 1. the save + the query (the data layer) ────────────────────────────────

def test_sync_writes_rank_history_and_backfills(tmp_path, monkeypatch):
    """_store_rank_history: today's snapshot + the one-time backfill of
    the historical ref_dates already in index_constituents (INSERT OR
    IGNORE — the historical days fill the gaps, today's rows win)."""
    from data_sources.b3.index import catalog, sync_engine
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    # a historical ref_date (pre-2.0.11 data) + today's fresh fetch
    for c in _CONS_D1:
        conn.execute(
            """INSERT OR REPLACE INTO index_constituents
               (index_code, ticker, company_name, type, theorical_qty,
                participation, rank, ref_date, synced_at)
               VALUES ('IBOV', ?, ?, ?, ?, ?, ?, '2026-11-05', 'x')""",
            (c["ticker"], c["company_name"], c["type"],
             c["theorical_qty"], c["participation"], c["rank"]))
    conn.commit()
    n = sync_engine._store_rank_history(conn, "IBOV", _CONS_D2,
                                        verbose=False)
    assert n == len(_CONS_D2)
    rows = conn.execute(
        """SELECT snap_date, COUNT(*) FROM rank_history
           WHERE index_code = 'IBOV' GROUP BY snap_date ORDER BY snap_date"""
    ).fetchall()
    by_date = dict(rows)
    # the backfill (2026-11-05) + today's snapshot
    assert by_date.get("2026-11-05") == len(_CONS_D1)
    assert by_date.get(date_today()) == len(_CONS_D2)
    conn.close()


def date_today() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d")


def test_rank_history_query_answers_dates_and_ranks(index_db):
    from data_sources.b3.index.query_engine import rank_history
    h = rank_history("IBOV")
    assert h["status"] == "ok"
    assert h["dates"] == ["2026-12-01", "2026-12-02"]
    by = {(r["ticker"], r["snap_date"]): r["rank"] for r in h["rows"]}
    assert by[("PETR4", "2026-12-01")] == 2
    assert by[("PETR4", "2026-12-02")] == 1     # ↑1
    assert by[("VALE3", "2026-12-02")] == 2      # ↓1
    assert ("ITUB4", "2026-12-02") not in by     # left the index
    assert by[("BBAS3", "2026-12-02")] == 3       # entered


def test_rank_history_unions_the_constituents_history(tmp_path, monkeypatch):
    """[v2.1.7] THE USER'S REPORT ("i still dont see anything on those
    pages, no charts so far"): a DB whose rank_history is EMPTY (the
    feature's backfill only runs at the NEXT sync) must still answer
    the evolution from index_constituents' own historical ref_dates —
    the table every sync has ALWAYS preserved. The read UNIONS both;
    rank_history stays the winner on shared dates."""
    from data_sources.b3.index import catalog
    from data_sources.b3.index.query_engine import rank_history
    db = tmp_path / "index.db"
    conn = sqlite3.connect(db)
    conn.executescript(catalog.SCHEMA_SQL)
    # rank_history: ONE live snapshot; index_constituents: an extra
    # HISTORICAL ref_date the backfill never reached.
    for c in _CONS_D2:
        conn.execute(
            """INSERT OR REPLACE INTO rank_history
               (index_code, ticker, company_name, rank, participation,
                snap_date) VALUES ('IBOV', ?, ?, ?, ?, '2026-12-02')""",
            (c["ticker"], c["company_name"], c["rank"], c["participation"]))
    for c in _CONS_D1:
        conn.execute(
            """INSERT OR REPLACE INTO index_constituents
               (index_code, ticker, company_name, type, theorical_qty,
                participation, rank, ref_date, synced_at)
               VALUES ('IBOV', ?, ?, ?, ?, ?, ?, '2026-12-01', 'x')""",
            (c["ticker"], c["company_name"], c["type"],
             c["theorical_qty"], c["participation"], c["rank"]))
    conn.commit()
    conn.close()
    monkeypatch.setattr(catalog, "db_path", lambda: db)
    h = rank_history("IBOV")
    assert h["status"] == "ok"
    # the union carries BOTH dates — the view renders the Δ + the
    # movers chart + the matrix from the very first run.
    assert h["dates"] == ["2026-12-01", "2026-12-02"]
    by = {(r["ticker"], r["snap_date"]): r["rank"] for r in h["rows"]}
    assert by[("PETR4", "2026-12-01")] == 2      # from constituents
    assert by[("PETR4", "2026-12-02")] == 1       # from rank_history
    # the empty-rank_history extreme (the pre-v2.1.7 read: not_found)
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM rank_history")
    conn.commit()
    conn.close()
    h2 = rank_history("IBOV")
    assert h2["status"] == "ok"
    assert h2["dates"] == ["2026-12-01"]
    assert all(r["snap_date"] == "2026-12-01" for r in h2["rows"])


# ── 2. the view: the pills, the Δ column, the movers chart, the matrix ──────

def test_view_wears_the_pills_and_the_delta_column(index_db):
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    # the Δ column rides beside Rank (2 snapshots exist)
    cols = [c if isinstance(c, str) else c.get("text") for c in tbl["columns"]]
    assert cols[:3] == ["Rank", "Δ", "Ticker"]
    rows = {r[2]["text"]: r for r in tbl["rows"]}
    # the ticker cells wear the suffix pill (the color-scheme ask)
    assert all("pill" in r[2] and r[2]["pill"] for r in tbl["rows"])
    # PETR4 ↑1 (green), VALE3 ↓1 (red), BBAS3 no history → "—"
    assert rows["PETR4"][1]["delta"] == {"text": "↑1", "dir": 1}
    assert rows["VALE3"][1]["delta"] == {"text": "↓1", "dir": -1}
    assert rows["BBAS3"][1] == "—"


def test_view_ships_the_movers_chart_and_matrix(index_db):
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    charts = [s for s in out["sections"] if s["type"] == "chart"]
    movers = [c for c in charts if "Evolução do rank" in c["title"]]
    assert movers, "the movers chart exists"
    cd = movers[0]["chart_data"]
    # the y axis is REVERSED — rank 1 on top (a rise on screen = a rise)
    assert cd["options"]["scales"]["y"]["reverse"] is True
    labels = [ds["label"] for ds in cd["data"]["datasets"]]
    assert "PETR4" in labels and "VALE3" in labels
    # the per-date rank matrix: one column per snapshot, newest first
    matrix = [s for s in out["sections"]
              if s["title"] == "Rank por sincronização"][0]
    hcols = [c if isinstance(c, str) else c.get("text")
             for c in matrix["columns"]]
    assert hcols[:4] == ["Ticker", "Empresa", "02/12/2026", "01/12/2026"]
    mrows = {r[0]["text"]: r for r in matrix["rows"]}
    # ITUB4: rank 3 on day 1 (a dict cell), "—" on day 2 (SAIU — the
    # exited row sorts last)
    assert mrows["ITUB4"][3]["text"] == "3"
    assert mrows["ITUB4"][2] == "—"
    # BBAS3: "—" on day 1, rank 3 on day 2 (entered)
    assert mrows["BBAS3"][3] == "—"
    assert mrows["BBAS3"][2]["text"] == "3"
    # the exited row sorts AFTER the current constituents
    assert matrix["rows"][-1][0]["text"] == "ITUB4"


def test_view_with_one_snapshot_stays_plain(tmp_path, monkeypatch):
    """One snapshot only: no Δ column, no movers chart — but the MATRIX
    RENDERS with its honest one-snapshot note ([v2.0.11 fix 1] the
    user: "no idea if you did this, i cant see anything … there is
    just today and current indices rankings" — a fresh install saw
    NOTHING; now the feature is visible from day one and says when the
    evolution starts)."""
    from data_sources.b3.index import catalog
    _tmp_index_db(tmp_path, snapshots=(("2026-12-02", _CONS_D2),))
    monkeypatch.setattr(catalog, "db_path",
                        lambda: tmp_path / "index.db")
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": _CONS_D2})
    out = ixmod.IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    cols = [c if isinstance(c, str) else c.get("text") for c in tbl["columns"]]
    assert "Δ" not in cols
    assert not [s for s in out["sections"]
                if "maiores movimentos" in s["title"]]
    # [v2.0.11 fix 1] the matrix DOES render — the feature is visible
    # on day one, with the one-snapshot note saying what comes next.
    matrix = [s for s in out["sections"]
              if s["title"] == "Rank por sincronização"]
    assert matrix, "the rank matrix must render with a single snapshot"
    m = matrix[0]
    assert len(m["rows"]) == len(_CONS_D2)
    assert "UM snapshot" in m["note"]
    assert "02/12/2026" in m["note"]
    # with a single snapshot every ticker is in the index that day —
    # no "—" cells anywhere
    assert "—" not in [c for row in m["rows"] for c in row]
    # the ticker pills still wear (the color-scheme ask is unconditional)
    # — with no Δ column the pill cell is index 1, right after Rank
    assert all("pill" in r[1] and r[1]["pill"] for r in tbl["rows"])
    # the matrix's own ticker cells wear pills too
    assert all("pill" in row[0] and row[0]["pill"] for row in m["rows"])


def test_view_delta_column_survives_identical_ranks(tmp_path, monkeypatch):
    """[v2.0.13] openai 2.3: two consecutive snapshots with EXACTLY the
    same ranks left delta_by_ticker empty — the Δ column VANISHED
    although the history was rich enough to say "0 movement". The
    column now rides whenever a previous snapshot exists; an
    unchanged book reads a clean column of "—"."""
    from data_sources.b3.index import catalog
    # BOTH days carry _CONS_D2 verbatim — identical ranks
    _tmp_index_db(tmp_path, snapshots=(("2026-12-01", _CONS_D2),
                                       ("2026-12-02", _CONS_D2)))
    monkeypatch.setattr(catalog, "db_path",
                        lambda: tmp_path / "index.db")
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": _CONS_D2})
    out = ixmod.IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    # the Δ column RIDES (prev_date exists)…
    cols = [c if isinstance(c, str) else c.get("text")
            for c in tbl["columns"]]
    assert cols[:3] == ["Rank", "Δ", "Ticker"]
    # …and every row reads "—" (no one moved)
    assert all(r[1] == "—" for r in tbl["rows"])
    # the movers chart stays hidden (nobody moved)
    assert not [s for s in out["sections"]
                if "maiores movimentos" in s["title"]]


def test_view_ships_the_daily_drift_chart(index_db, monkeypatch):
    """[v2.1.8] THE DAILY-DRIFT RANK — the user's insight ("i know
    officially the indexes are updated every 3 months, but daily the
    weight of the companies change depending on their prices rising or
    falling, and it does make the position on the rank to change"): the
    latest snapshot's theoretical quantities × each day's closes
    recompute the weights per pregão — the chart renders from ONE
    snapshot + cotahist (no second b3-index sync needed), the y axis is
    REVERSED (rank 1 on top) and the ISO labels ride the range
    selector's contract."""
    import data_sources.b3.cotahist.query_engine as qe

    def _fake_daily(symbols, date_from):
        return {"status": "ok", "symbols": {
            "PETR4": {"2026-12-02": 35.0, "2026-12-03": 34.0,
                      "2026-12-04": 33.0},
            "VALE3": {"2026-12-02": 30.0, "2026-12-03": 32.0,
                      "2026-12-04": 34.0},
            "BBAS3": {"2026-12-02": 20.0, "2026-12-03": 20.0,
                      "2026-12-04": 20.0},
        }, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    daily = [s for s in out["sections"]
             if s["title"] == "Evolução diária do rank (drift por preço)"]
    assert daily, "the daily drift chart renders from one snapshot + closes"
    sec = daily[0]
    cd = sec["chart_data"]
    # the y axis is REVERSED — rank 1 on top (the sync chart's own rule)
    assert cd["options"]["scales"]["y"]["reverse"] is True
    # ISO labels ride the range selector's lexicographic contract
    assert cd["data"]["labels"] == ["2026-12-02", "2026-12-03",
                                    "2026-12-04"]
    assert sec["price_range_selector"] is True
    # the qty-equal fixture makes the weights ∝ the prices: VALE3 rises
    # 2→1 (weight 30000→34000 passing PETR4's 35000→33000), PETR4 falls
    # 1→2, BBAS3 holds 3 — the honest per-pregão rank read
    by_tk = {ds["label"]: ds["data"] for ds in cd["data"]["datasets"]}
    assert by_tk["VALE3"] == [2, 2, 1]
    assert by_tk["PETR4"] == [1, 1, 2]
    assert by_tk["BBAS3"] == [3, 3, 3]
    # the anchor disclosure names the official snapshot
    assert "carteira oficial de 02/12/2026" in sec["description"]


# ── [v2.1.9] THE COLLAPSED TABLE + THE DRIFT SELECTOR + THE ONE BASIS ─────────

def test_v219_constituents_table_collapsed_by_default(index_db):
    """[v2.1.9] The user's ask: "for all the indices make the table Todos
    os constituintes collapsed by default" — the ~80-row reference ledger
    starts CLOSED (the <details> summary carries the count)."""
    from webui.services.indexes import IndexesService
    out = IndexesService()._view("IBOV")
    tbl = [s for s in out["sections"]
           if s["title"].startswith("Todos os constituintes")][0]
    assert tbl.get("collapsed") is True
    assert len(tbl["rows"]) == len(_CONS_D2)


def test_v219_drift_ships_every_member_and_the_selector_payload(
        index_db, monkeypatch):
    """[v2.1.9] The user's ask: "add a box to select which companies i
    want from each index to show on the Evolução diária do rank" — the
    chart carries EVERY chartable member (the default set visible, the
    rest hidden at dataset level) + the rank_selector payload (the
    localStorage key, the default set, the full member list).
    [v2.1.12] THE DEFAULT IS THE TOP 5 OF THE RANK (the user's ask: "by
    default select top 5 from rank, but we should be able to unselect
    it as well") — the 8-biggest-movers era ended; the default lights
    the 5 BEST-RANKED members on the latest session."""
    import data_sources.b3.cotahist.query_engine as qe

    # 10 members — the 5 best-ranked light by default, the rest ride
    # HIDDEN until the user picks them.
    cons = []
    for i in range(10):
        cons.append({"ticker": f"T{i:02d}3", "company_name": f"C{i}",
                     "type": "ON  N1", "theorical_qty": 1000,
                     "participation": 1.0, "rank": i + 1})
    import webui.services.indexes as ixmod
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": cons})

    def _fake_daily(symbols, date_from):
        syms = {}
        for j, tk in enumerate(symbols):
            # every member walks a distinct drift so the ranks move
            # (T00 holds the top price, T09 falls the most)
            syms[tk] = {"2026-12-02": 100.0,
                        "2026-12-03": 100.0 * (1.0 - 0.02 * j),
                        "2026-12-04": 100.0 * (1.0 - 0.04 * j)}
        return {"status": "ok", "symbols": syms, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    out = ixmod.IndexesService()._view("IBOV")
    sec = [s for s in out["sections"]
           if s["title"] == "Evolução diária do rank (drift por preço)"][0]
    cd = sec["chart_data"]
    # EVERY member rides the chart (10 datasets — the box's own universe)
    labels = [ds["label"] for ds in cd["data"]["datasets"]]
    assert len(labels) == 10
    # the selector payload: the per-index key, the default set, the
    # full member list
    rs = sec["rank_selector"]
    assert rs["key"] == "IBOV-drift"
    assert sorted(rs["tickers"]) == sorted(labels)
    # [v2.1.12] the DEFAULT = the 5 best-ranked members on the LATEST
    # session (the smallest price drop ranks 1st in this fixture: T003)
    assert len(rs["movers"]) == 5
    assert rs["movers"][0] == "T003"
    # the default view: the picked 5 VISIBLE, the rest hidden at the
    # dataset level (Chart.js honors the flag; the box flips it)
    hidden = {ds["label"]: ds.get("hidden") for ds in cd["data"]["datasets"]}
    assert all(hidden[tk] is False for tk in rs["movers"])
    assert all(hidden[tk] for tk in labels if tk not in rs["movers"])
    assert "🗂️" in sec["description"]
    # [v2.1.12] THE 2× HEIGHT (the user's ask: "make the actual chart
    # 2x bigger height") — 600px = 2× the 300px default.
    assert sec["chart_height"] == 600


def test_v219_drift_never_mixes_weight_bases(index_db, monkeypatch):
    """[v2.1.9] deepseek 2 / mistral 3 — theorical_qty is SHARES;
    participation ÷ the anchor close is a percent-per-price. The old
    per-member fallback MIXED them, pinning the qty-less member at ~1e-9
    of the others' weights (a wrong number that reads as a rank). The
    basis is now ONE for the whole book: a member without the chosen
    basis falls into the missing disclosure instead of a foreign scale."""
    import data_sources.b3.cotahist.query_engine as qe
    import webui.services.indexes as ixmod

    # A: qty + participation · B: qty, NO participation · C: NO qty,
    # participation — the qty basis is NOT full (C lacks it), so the
    # participation basis owns; B has no participation → the honest
    # missing note (NOT its shares-scale weight).
    cons = [
        {"ticker": "AAAA3", "company_name": "A", "type": "ON  N1",
         "theorical_qty": 1000, "participation": 6.0, "rank": 1},
        {"ticker": "BBBB3", "company_name": "B", "type": "ON  N1",
         "theorical_qty": 900, "participation": None, "rank": 2},
        {"ticker": "CCCC3", "company_name": "C", "type": "ON  N1",
         "theorical_qty": None, "participation": 4.0, "rank": 3},
    ]
    monkeypatch.setattr(ixmod, "_index_data", lambda code: {
        "status": "ok", "name": "Ibovespa", "description": "d",
        "ref_date": "2026-12-02", "constituents": cons})

    def _fake_daily(symbols, date_from):
        syms = {tk: {"2026-12-02": 10.0, "2026-12-03": 11.0}
                for tk in symbols}
        return {"status": "ok", "symbols": syms, "date_from": date_from}

    monkeypatch.setattr(qe, "daily_closes", _fake_daily)
    out = ixmod.IndexesService()._view("IBOV")
    sec = [s for s in out["sections"]
           if s["title"] == "Evolução diária do rank (drift por preço)"]
    assert sec, "the chart still renders on the participation basis"
    labels = [ds["label"] for ds in sec[0]["chart_data"]["data"]["datasets"]]
    # AAAA3 + CCCC3 ride the ONE basis; BBBB3 (no participation under the
    # part basis) falls into the missing disclosure — never a mixed-scale
    # weight that would pin it at the bottom rank forever
    assert labels == ["AAAA3", "CCCC3"]
    assert "BBBB3" in sec[0]["description"]
