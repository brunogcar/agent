"""Tests for data_sources/cvm/vlmo/ — VLMO insider trading data source.

Uses synthetic SQLite DBs — no network, no real CVM data.

[v2.2.2.6] THE FIXTURE CLOCK (the review's P3): most fixtures carry
FIXED dates (2026-06…2026-10) and the engine's date bounds compare
against the RUNNING clock — the suite is green on any machine whose
clock sits past 2026-10 (the sandbox's own convention; the future-bound
tests derive their dates from the clock itself). A machine with an
earlier clock will see the fixed fixtures fall out of the bound —
regenerating them relative to the clock is a Phase-2 cut step (the
BraFin CI round) together with the 3 environment-dependent skips.
"""
from __future__ import annotations

import sqlite3
import pytest
from pathlib import Path

from data_sources.cvm.vlmo.catalog import SCHEMA_SQL


def _idx_reset():
    """[v2.2.2.3] the ensure state machine's reset: the state
    (0/1/2), the cooldown deadline, the failure class and the busy
    ladder's step."""
    from data_sources.cvm.vlmo import query_engine as qe
    qe._IDX_STATE = 0
    qe._IDX_ATTEMPTS = 0
    qe._IDX_NEXT_AT = 0.0
    qe._IDX_LAST_CLASS = ""



@pytest.fixture
def vlmo_db(tmp_path, monkeypatch):
    """Create a synthetic VLMO database with test data."""
    db = tmp_path / "vlmo.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA_SQL)

    # Insert test movements
    conn.executemany(
        """INSERT INTO vlmo_movements
           (CNPJ_Companhia, Data_Movimentacao, Tipo_Cargo, Empresa,
            Tipo_Movimentacao, Tipo_Ativo, Quantidade, Preco_Unitario,
            Volume, Descricao_Movimentacao, Data_Referencia, Nome_Companhia)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            ("33000167000101", "2026-07-15", "Diretor", "João Silva",
             "Compra", "Ação", 10000, 38.50, 385000,
             "Compra de ações ordinárias", "2026-07-16", "PETROBRAS"),
            ("33000167000101", "2026-07-10", "Diretor", "Maria Santos",
             "Venda", "Ação", 5000, 37.80, 189000,
             "Venda de ações preferenciais", "2026-07-11", "PETROBRAS"),
            ("33000167000101", "2026-06-20", "Oficial", "Carlos Lima",
             "Compra", "Ação", 20000, 36.00, 720000,
             "Compra de ações", "2026-06-21", "PETROBRAS"),
        ]
    )
    conn.execute("INSERT INTO sync_state VALUES ('2026-07-25T10:00:00', 2026, 3)")
    conn.commit()
    conn.close()

    # Patch db_path
    monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
    return db


class TestQueryEngine:
    def test_query_history(self, vlmo_db):
        from data_sources.cvm.vlmo.query_engine import query
        # Use CNPJ directly (no bridge needed)
        r = query(company="33000167000101", limit=10)
        assert r["status"] == "ok"
        assert r["count"] == 3
        assert len(r["movements"]) == 3
        # Newest first
        assert r["movements"][0]["Data_Movimentacao"] == "2026-07-15"

    def test_query_by_role(self, vlmo_db):
        from data_sources.cvm.vlmo.query_engine import query
        r = query(company="33000167000101", by_role=True)
        assert r["status"] == "ok"
        roles = r["by_role"]
        assert len(roles) == 2  # Diretor + Oficial
        # Diretor: 1 buy (10000) + 1 sell (5000)
        diretor = next(r for r in roles if r["Tipo_Cargo"] == "Diretor")
        assert diretor["total_bought"] == 10000
        assert diretor["total_sold"] == 5000

    def test_query_summary(self, vlmo_db):
        from data_sources.cvm.vlmo.query_engine import query
        r = query(company="33000167000101", summary=True)
        assert r["status"] == "ok"
        assert len(r["monthly"]) == 2  # July 2026 + June 2026
        july = next(m for m in r["monthly"] if m["month"] == "2026-07")
        assert july["bought"] == 10000
        assert july["sold"] == 5000
        assert july["net_shares"] == 5000  # 10000 - 5000

    def test_query_not_found(self, vlmo_db):
        from data_sources.cvm.vlmo.query_engine import query
        r = query(company="99999999000199", limit=10)
        assert r["status"] == "not_found"

    def test_query_requires_company(self, vlmo_db):
        from data_sources.cvm.vlmo.query_engine import query
        r = query()
        assert r["status"] == "error"


class TestStatusReporter:
    def test_status_ok(self, vlmo_db):
        from data_sources.cvm.vlmo.status_reporter import status
        r = status()
        assert r["status"] == "ok"
        assert r["movement_count"] == 3
        assert r["company_count"] == 1
        assert r["buy_transactions"] == 2
        assert r["sell_transactions"] == 1

    def test_status_not_synced(self, tmp_path, monkeypatch):
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path",
                            lambda: tmp_path / "nonexistent.db")
        from data_sources.cvm.vlmo.status_reporter import status
        r = status()
        assert r["status"] == "not_synced"


class TestTheV2221PerfContract:
    """[v2.2.2.1] THE EXPRESSION-INDEX PERF CONTRACT (the user's
    report: the 🏢 Registros de compra widget hung the whole Painel
    past its 45s abort — "it doesn't add to the grid and the painel
    doesn't finish loading at all"). The synthetic benchmark that
    drove the fix: at 300k movement rows the OLD query() shape did not
    finish in 300s (the REPLACE-normalized CNPJ defeated every index;
    the delivery join re-scanned its materialized subquery per outer
    row); with the expression indexes the rewritten reads answer in
    milliseconds. The pins here: the indexes actually land on an
    existing db through the query path, the dedicated windowed read
    is CORRECT (window + compras-only + the anti-join dedupe), the
    delivery join keeps its MIN semantics through the correlated
    rewrite (a reapresentação keeps the ORIGINAL delivery day; a
    >30-days-early doc drops to None), and a real-scale read answers
    inside a generous CI bound."""

    PETR = "33000167000101"          # the fixture's own CNPJ

    def _indexes(self, db):
        conn = sqlite3.connect(str(db))
        try:
            names = {r[1] for r in conn.execute(
                "PRAGMA index_list('vlmo_movements')")}
            docs = {r[1] for r in conn.execute(
                "PRAGMA index_list('vlmo_documents')")}
            return names, docs
        finally:
            conn.close()

    def test_the_schema_carries_the_expression_indexes(self):
        """A db created through the schema (a fresh sync) carries the
        two expression indexes — the CREATE statements textually match
        the query engine's WHERE expressions (SQLite matches an
        expression index only on the same shape)."""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "vlmo.db"
            conn = sqlite3.connect(str(db))
            conn.executescript(SCHEMA_SQL)
            conn.commit()
            conn.close()
            names, docs = self._indexes(db)
            assert "idx_vlmo_mov_cnpjn" in names
            assert "idx_vlmo_doc_cnpjn" in docs
        from data_sources.cvm.vlmo import query_engine as qe
        # the ONE literal: the catalog's expression and the engine's
        # WHERE term are the same string (drift = silent perf loss)
        assert qe._CNPJ_NORM in SCHEMA_SQL

    def test_an_existing_db_gains_the_indexes_on_the_query_path(
            self, tmp_path, monkeypatch):
        """A db synced BEFORE this round has the old schema only — the
        first query() after the upgrade creates the indexes
        opportunistically (one writable connection; never creating a
        missing db — not_synced stays the honest answer)."""
        from data_sources.cvm.vlmo import query_engine as qe
        # a PRE-ROUND db: the plain tables + the old indexes, NO
        # expression indexes
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        conn.execute("DROP INDEX idx_vlmo_mov_cnpjn")
        conn.execute("DROP INDEX idx_vlmo_doc_cnpjn")
        conn.execute(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)",
            (self.PETR, "2026-07-15", "Compra", 100.0, "2026-07-16", 1))
        conn.commit()
        conn.close()
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
        # reset the once-per-process flag — the first reader of THIS
        # db pays the (idempotent) ensure
        _idx_reset()
        try:
            r = qe.query(company=self.PETR, limit=10)
            assert r["status"] == "ok"
            names, docs = self._indexes(db)
            assert "idx_vlmo_mov_cnpjn" in names
            assert "idx_vlmo_doc_cnpjn" in docs
            # the flag latched — the second call is a plain read
            assert qe._IDX_STATE == 1
        finally:
            _idx_reset()

    def test_the_ensure_never_creates_a_missing_db(self, tmp_path, monkeypatch):
        """not_synced stays the honest answer: a missing vlmo.db is
        never CREATED by the index ensure (the read_only connect
        raises FileNotFoundError — the writable path is only opened
        when the file exists)."""
        from data_sources.cvm.vlmo import query_engine as qe
        gone = tmp_path / "nonexistent.db"
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: gone)
        _idx_reset()
        try:
            qe._ensure_query_indexes()
            assert not gone.exists()
            r = qe.query(company=self.PETR, limit=10)
            assert r["status"] == "not_synced"
        finally:
            _idx_reset()

    def test_purchases_window_filters_compras_and_dedupes(
            self, tmp_path, monkeypatch):
        """The 🏢 card's own read: compras only (the prefix superset —
        'Compra a vista'), from the window's start, DEDUPED by the
        anti-join (a re-presented v2 filing never double-counts the
        v1 row), and the vendas/outside-window rows stay out."""
        from data_sources.cvm.vlmo import query_engine as qe
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        rows = [
            # inside the window: a compra + a compra a vista (prefix
            # superset) — both count
            (self.PETR, "2026-10-01", "Compra", 100.0, "2026-10-02", 1),
            (self.PETR, "2026-10-05", "Compra a vista", 200.0,
             "2026-10-06", 1),
            # the REAPRESENTAÇÃO: the same filing key at Versao 2 — the
            # v1 row must drop (the anti-join), the v2 one stays
            (self.PETR, "2026-10-08", "Compra", 300.0, "2026-10-09", 1),
            (self.PETR, "2026-10-08", "Compra", 300.0, "2026-10-09", 2),
            # a venda inside the window — never rides the card read
            (self.PETR, "2026-10-10", "Venda", 999.0, "2026-10-11", 1),
            # a compra OUTSIDE the window — filtered by the since bound
            (self.PETR, "2026-01-02", "Compra", 50.0, "2026-01-03", 1),
        ]
        conn.executemany(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            r = qe.purchases_window(self.PETR, "2026-09-16")
            assert r["status"] == "ok"
            movs = r["movements"]
            # the three counted reads: compra, compra a vista, the v2
            # reapresentação — the venda, the out-of-window compra and
            # the superseded v1 row never ride
            assert len(movs) == 3
            assert {m["Data_Movimentacao"] for m in movs} == {
                "2026-10-01", "2026-10-05", "2026-10-08"}
            assert all(m["Tipo_Movimentacao"].startswith("Compra")
                       for m in movs)
            assert sum(m["Volume"] for m in movs) == 600.0
        finally:
            _idx_reset()

    def test_the_delivery_join_keeps_min_through_the_correlated_rewrite(
            self, tmp_path, monkeypatch):
        """_query_history's delivery read — the correlated-MIN rewrite
        keeps the v2.1.12 semantics IDENTICAL: the earliest
        Data_Entrega among the matching docs is the reaction day (a
        later re-presentation never moves it), and the v2.1.13 clamp
        drops a >30-days-early doc to the honest None."""
        from data_sources.cvm.vlmo import query_engine as qe
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        # one movement; its filing key has THREE docs: the earliest
        # (2026-07-01) wins as the reaction day even though a later
        # re-presentation (2026-07-20) exists
        conn.execute(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)",
            (self.PETR, "2026-07-15", "Compra", 100.0, "2026-07-16", 1))
        for entrega in ("2026-07-20", "2026-07-01", "2026-07-05"):
            conn.execute(
                "INSERT INTO vlmo_documents (CNPJ_Companhia, "
                "Data_Entrega, Data_Referencia, Versao) "
                "VALUES (?,?,?,?)",
                (self.PETR, entrega, "2026-07-16", 1))
        # a second movement whose own doc is >30 days EARLY — the clamp
        # drops it to the honest None
        conn.execute(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)",
            (self.PETR, "2026-08-30", "Compra", 200.0, "2026-08-31", 1))
        conn.execute(
            "INSERT INTO vlmo_documents (CNPJ_Companhia, "
            "Data_Entrega, Data_Referencia, Versao) VALUES (?,?,?,?)",
            (self.PETR, "2026-07-01", "2026-08-31", 1))
        conn.commit()
        conn.close()
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            r = qe.query(company=self.PETR, limit=10)
            assert r["status"] == "ok"
            movs = {m["Data_Movimentacao"]: m for m in r["movements"]}
            # the earliest delivery is the reaction day (MIN through
            # the correlated rewrite)
            assert movs["2026-07-15"]["Data_Entrega"] == "2026-07-01"
            # the >30-days-early doc drops to the honest None (clamp)
            assert movs["2026-08-30"]["Data_Entrega"] is None
        finally:
            _idx_reset()

    def test_the_real_scale_read_answers_inside_the_ci_bound(
            self, tmp_path, monkeypatch):
        """The perf pin: a 60k-row db (the painel book read = one call
        per held ticker) answers through BOTH reads inside a generous
        bound — with the expression indexes the seek path answers in
        milliseconds (the OLD shape measured >300s at 5× this scale:
        the benchmark that drove the fix; the CI bound here is loose
        enough for any runner while still catching a lost index, where
        the anti-join's full scan alone crosses it)."""
        import time
        from data_sources.cvm.vlmo import query_engine as qe
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        filler = [(f"{i % 30000:014d}", "2026-06-01", "Venda", 1.0,
                   "2026-06-02", 1) for i in range(60_000)]
        own = [(self.PETR, f"2026-{m:02d}-15", "Compra", 10.0,
                f"2026-{m:02d}-16", 1) for m in range(1, 13)]
        conn.executemany(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)",
            filler + own)
        conn.commit()
        conn.close()
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            t0 = time.monotonic()
            r1 = qe.purchases_window(self.PETR, "2026-01-01")
            t1 = time.monotonic()
            r2 = qe.query(company=self.PETR, limit=200)
            t2 = time.monotonic()
            assert r1["status"] == "ok" and len(r1["movements"]) == 12
            assert r2["status"] == "ok" and r2["count"] == 12
            # generous CI bounds (typical: milliseconds)
            assert (t1 - t0) < 2.0, f"purchases_window: {t1 - t0:.2f}s"
            assert (t2 - t1) < 4.0, f"query_history: {t2 - t1:.2f}s"
        finally:
            _idx_reset()


class TestV2223IdxCooldownLadder:
    """[v2.2.2.3] openai F3 — the cooldown ladder replaces the
    3-strike latch: three TRANSIENT busy failures in a row used to
    latch state 2 for the whole process life (every later read kept
    the slow plan until restart). Now every failure class arms its own
    cooldown and only SUCCESS latches — a busy db retries on the
    exponential ladder (60s doubling, capped 1h) forever; a read-only
    filesystem and a half-synced schema pay one attempt per 12h; a
    missing db defers to the sync lifecycle (state 2, re-synced by
    ensure_schema itself)."""

    def _db(self, tmp_path, monkeypatch):
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        conn.close()
        monkeypatch.setattr(
            "data_sources.cvm._db.vlmo_db_path", lambda: db)
        return db

    def test_transient_busy_then_success_after_cooldown(
            self, tmp_path, monkeypatch):
        """The openai scenario, honestly: the FIRST ensure attempt dies
        with 'database is locked' — a read WITHIN the cooldown pays no
        new attempt, and the first read AFTER the cooldown retries,
        succeeds, and only then latches."""
        from data_sources.cvm.vlmo import query_engine as qe
        self._db(tmp_path, monkeypatch)

        calls = {"n": 0}
        real_connect = qe.connect_vlmo

        def _busy_then_ok(read_only=True):
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database is locked")
            return real_connect(read_only=read_only)

        monkeypatch.setattr(qe, "connect_vlmo", _busy_then_ok)
        _idx_reset()
        try:
            qe._ensure_query_indexes()
            # the transient failure armed the busy cooldown — the state
            # stayed retryable (0) and the class is honest
            assert qe._IDX_STATE == 0
            assert qe._IDX_LAST_CLASS == "busy"
            assert qe._IDX_NEXT_AT > 0.0
            assert calls["n"] == 1
            # a read INSIDE the cooldown pays no new attempt (the
            # ladder never spams DDL on every request)
            qe._ensure_query_indexes()
            assert calls["n"] == 1
            # the cooldown expires (the test kit's own seam: the
            # deadline is the ONLY gate) — the retry runs and succeeds
            qe._IDX_NEXT_AT = 0.0
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 1
            assert calls["n"] == 2
            # ensured latches: the third call pays no further attempt
            qe._ensure_query_indexes()
            assert calls["n"] == 2
        finally:
            _idx_reset()

    def test_busy_never_latches_permanently(self, tmp_path, monkeypatch):
        """The F3 table itself: SQLITE_BUSY three times in a row used
        to end at state 2 with read 4 never attempting — the ladder
        retries forever instead (each rung one attempt, within the
        cooldown free)."""
        from data_sources.cvm.vlmo import query_engine as qe
        self._db(tmp_path, monkeypatch)

        calls = {"n": 0}

        def _always_busy(read_only=True):
            calls["n"] += 1
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(qe, "connect_vlmo", _always_busy)
        _idx_reset()
        try:
            import time as _time
            for step in range(1, 6):
                qe._IDX_NEXT_AT = 0.0          # cooldown expiry seam
                _now = _time.monotonic()
                qe._ensure_query_indexes()
                assert qe._IDX_STATE == 0, (
                    "a busy failure must NEVER latch a permanent state")
                assert qe._IDX_LAST_CLASS == "busy"
                assert calls["n"] == step
                # the ladder: 60s · 2^step-1, capped at 1h (the
                # DELTA off the pre-attempt clock, never the absolute
                # monotonic value)
                want = min(60.0 * (2 ** (step - 1)), qe._IDX_BUSY_CAP)
                delta = qe._IDX_NEXT_AT - _now
                assert want - 5.0 <= delta <= want + 5.0
                # inside the cooldown: free
                qe._ensure_query_indexes()
                assert calls["n"] == step
        finally:
            _idx_reset()

    def test_readonly_is_a_daily_cooldown_not_never(
            self, tmp_path, monkeypatch):
        """A read-only filesystem is permanent-until-config — but a
        mount/config change can revive it, so the retry stays armed
        at one attempt per 12h (never a whole-process latch)."""
        from data_sources.cvm.vlmo import query_engine as qe
        self._db(tmp_path, monkeypatch)

        calls = {"n": 0}

        def _readonly(read_only=True):
            calls["n"] += 1
            raise sqlite3.OperationalError(
                "attempt to write a readonly database")

        monkeypatch.setattr(qe, "connect_vlmo", _readonly)
        _idx_reset()
        try:
            import time as _time
            _now = _time.monotonic()
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 0
            assert qe._IDX_LAST_CLASS == "readonly"
            # the 12h cooldown (the DELTA), not the never of the old latch
            assert (qe._IDX_NEXT_AT - _now) >= qe._IDX_LONG_COOLDOWN - 5.0
            qe._ensure_query_indexes()
            assert calls["n"] == 1          # inside: free
            qe._IDX_NEXT_AT = 0.0          # half a day later
            qe._ensure_query_indexes()
            assert calls["n"] == 2          # the daily re-check runs
            assert qe._IDX_STATE == 0      # and stays retryable
        finally:
            _idx_reset()

    def test_schema_error_defers_to_the_sync_lifecycle(
            self, tmp_path, monkeypatch):
        """A 'no such table' answer (a db the sync left half-built)
        pays at most one attempt per 12h — the sync owns the schema."""
        from data_sources.cvm.vlmo import query_engine as qe
        self._db(tmp_path, monkeypatch)

        real_connect = qe.connect_vlmo

        class _NoTable:
            def __init__(self, real):
                self._real = real

            def execute(self, *a):
                raise sqlite3.OperationalError(
                    "no such table: vlmo_movements")

            def close(self):
                self._real.close()

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            qe, "connect_vlmo",
            lambda read_only=True: _NoTable(
                real_connect(read_only=read_only)))
        _idx_reset()
        try:
            import time as _time
            _now = _time.monotonic()
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 0
            assert qe._IDX_LAST_CLASS == "schema"
            assert (qe._IDX_NEXT_AT - _now) >= qe._IDX_LONG_COOLDOWN - 5.0
        finally:
            _idx_reset()

    def test_missing_db_defers_to_the_sync(self, tmp_path, monkeypatch):
        """No db at all → state 2, the honest defer: the sync path
        itself creates the indexes (catalog.ensure_schema on every
        sync), so THIS process never re-probes an absent file."""
        from data_sources.cvm.vlmo import query_engine as qe
        monkeypatch.setattr(
            "data_sources.cvm._db.vlmo_db_path",
            lambda: tmp_path / "vlmo.db")     # never created
        _idx_reset()
        try:
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 2
            assert qe._IDX_LAST_CLASS == "no_db"
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 2
        finally:
            _idx_reset()

    def test_success_latches_only_after_the_commit(self, tmp_path,
                                                   monkeypatch):
        """A failure BETWEEN the two CREATE statements (the second one
        raises — the commit never runs) must NOT latch: only the
        state-after-commit is 'ensured' — and the mid-batch failure
        arms the busy cooldown like any other transient."""
        from data_sources.cvm.vlmo import query_engine as qe
        self._db(tmp_path, monkeypatch)

        real_connect = qe.connect_vlmo

        class _SecondExecFails:
            """A connection whose SECOND execute raises (after the
            first CREATE INDEX ran — inside the try, before commit)."""

            def __init__(self, real):
                self._real = real
                self._n = 0

            def execute(self, *a):
                self._n += 1
                if self._n == 2:
                    raise sqlite3.OperationalError(
                        "database is locked mid-batch")
                return self._real.execute(*a)

            def commit(self):
                raise AssertionError(
                    "commit must never run when the batch failed")

            def close(self):
                self._real.close()

            def __getattr__(self, name):
                return getattr(self._real, name)

        monkeypatch.setattr(
            qe, "connect_vlmo",
            lambda read_only=True: _SecondExecFails(
                real_connect(read_only=read_only)))
        _idx_reset()
        try:
            qe._ensure_query_indexes()
            assert qe._IDX_STATE == 0, (
                "a mid-batch failure latched the ensured state — only "
                "the completed commit may latch")
            assert qe._IDX_LAST_CLASS == "busy"
            assert qe._IDX_NEXT_AT > 0.0
        finally:
            _idx_reset()


class TestV2222SalesWindow:
    """[v2.2.2.2] the vendas twin of purchases_window: the same windowed
    read shape (prefix superset, dedupe anti-join, no delivery join) —
    one home (_movements_window), two sides."""

    PETR = "33000167000101"          # the fixture's own CNPJ

    def test_sales_window_filters_vendas_and_dedupes(
            self, tmp_path, monkeypatch):
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        rows = [
            # vendas: the plain + à vista variants (the prefix
            # superset) — both count
            (self.PETR, "2026-10-01", "Venda", 100.0, "2026-10-02", 1),
            (self.PETR, "2026-10-05", "Venda à vista", 200.0,
             "2026-10-06", 1),
            # the REAPRESENTAÇÃO: v1 of a venda drops, v2 stays
            (self.PETR, "2026-10-08", "Venda", 300.0, "2026-10-09", 1),
            (self.PETR, "2026-10-08", "Venda", 300.0, "2026-10-09", 2),
            # a compra inside the window — never rides the venda read
            (self.PETR, "2026-10-10", "Compra", 999.0, "2026-10-11", 1),
            # a venda OUTSIDE the window — filtered by the since bound
            (self.PETR, "2026-01-02", "Venda", 50.0, "2026-01-03", 1),
        ]
        conn.executemany(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()
        monkeypatch.setattr("data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            from data_sources.cvm.vlmo.query_engine import sales_window
            r = sales_window(self.PETR, "2026-09-16")
            assert r["status"] == "ok"
            movs = r["movements"]
            assert len(movs) == 3
            assert {m["Data_Movimentacao"] for m in movs} == {
                "2026-10-01", "2026-10-05", "2026-10-08"}
            assert all(m["Tipo_Movimentacao"].startswith("Venda")
                       for m in movs)
            assert sum(m["Volume"] for m in movs) == 600.0
        finally:
            _idx_reset()


class TestTheV2224LadderExponent:
    """[v2.2.2.4] F6 — the busy ladder's exponent is CLAMPED: the
    attempts counter is unbounded and ``60.0 * (2 ** n)`` overflows
    the float conversion once 2**n passes the float range (n ≈ 1025) —
    the OverflowError escaped the "never raises" contract into the
    read path. Any rung ≥ 2**7 already sits on the 1h ceiling, so the
    clamp changes no reachable delay."""

    def test_many_busy_failures_never_raise_and_cap(self):
        from data_sources.cvm.vlmo import query_engine as qe
        _idx_reset()
        try:
            import time as _t
            # the long-running busy db: far past the overflow point
            for _ in range(2000):
                qe._idx_cooldown(
                    sqlite3.OperationalError("database is locked"))
            assert qe._IDX_ATTEMPTS == 2000
            assert qe._IDX_LAST_CLASS == "busy"
            # the ladder sits ON the 1h ceiling — never beyond, never
            # the OverflowError the unbounded pow raised
            assert qe._IDX_NEXT_AT - _t.monotonic() <= 3600.0 + 1.0
            assert qe._IDX_STATE == 0       # still retryable, never dead
        finally:
            _idx_reset()

    def test_the_reachable_ladder_unchanged_by_the_clamp(self):
        """The first seven rungs read 60 · 120 · 240 · 480 · 960 ·
        1920 · 3600 (capped) — the clamp changes no reachable delay
        (the pre-fix ladder's own values)."""
        from data_sources.cvm.vlmo import query_engine as qe
        _idx_reset()
        try:
            import time as _t
            for want in (60.0, 120.0, 240.0, 480.0, 960.0,
                         1920.0, 3600.0, 3600.0):
                before = _t.monotonic()
                qe._idx_cooldown(
                    sqlite3.OperationalError("database is locked"))
                got = qe._IDX_NEXT_AT - before
                assert abs(got - want) <= 1.0, (got, want)
        finally:
            _idx_reset()


class TestV2225FutureBoundAndOneCnpjHome:
    """[v2.2.2.5] the review-wave round: the FUTURE bound (a
    future-dated row — a data error at the source — never reads as the
    newest trade, a future week cluster or a future month bucket) +
    the CNPJ normalization's ONE home (the engine's WHERE terms and the
    catalog's expression indexes ride the same builder)."""

    PETR = "33000167000101"

    def _db_with_rows(self, tmp_path, rows):
        db = tmp_path / "vlmo.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(SCHEMA_SQL)
        conn.executemany(
            "INSERT INTO vlmo_movements (CNPJ_Companhia, "
            "Data_Movimentacao, Tipo_Movimentacao, Volume, "
            "Data_Referencia, Versao) VALUES (?,?,?,?,?,?)", rows)
        conn.commit()
        conn.close()
        return db

    def test_future_dated_rows_never_ride_the_reads(
            self, tmp_path, monkeypatch):
        """A row dated BEYOND today is excluded from the windowed
        read, the history read and the monthly summary — the
        date-semantics residue the review found (no future bound at
        all on the VLMO side)."""
        from datetime import date, timedelta
        from data_sources.cvm.vlmo import query_engine as qe
        past = (date.today() - timedelta(days=10)).isoformat()
        future = (date.today() + timedelta(days=30)).isoformat()
        db = self._db_with_rows(tmp_path, [
            (self.PETR, past, "Compra", 100.0, past, 1),
            (self.PETR, future, "Compra", 999.0, future, 1),
            (self.PETR, future, "Venda", 777.0, future, 1),
        ])
        monkeypatch.setattr(
            "data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            # the windowed read: only the past row rides
            r = qe.purchases_window(self.PETR, "2026-01-01")
            assert r["status"] == "ok"
            assert [m["Data_Movimentacao"]
                    for m in r["movements"]] == [past]
            # the history read: the newest is the PAST row (the future
            # compra never reads as the latest trade)
            h = qe.query(company=self.PETR, limit=10)
            assert h["status"] == "ok"
            dates = [m["Data_Movimentacao"] for m in h["movements"]]
            assert dates == [past]
            # the monthly summary: no future month bucket
            s = qe.query(company=self.PETR, summary=True)
            assert s["status"] == "ok"
            assert all(m["month"] <= date.today().strftime("%Y-%m")
                       for m in s["monthly"])
        finally:
            _idx_reset()

    def test_the_bound_is_the_brasilia_day_not_utc(
            self, tmp_path, monkeypatch):
        """[v2.2.2.6] the review's P2 (openai + deepseek, BOTH
        directions): the bound is the BRASÍLIA calendar day —
        date('now','-3 hours') — never UTC's. A row dated TODAY-BRT
        rides the windowed read at EVERY hour of the day (the old UTC
        bound dropped it from 00h00–02h59 BRT, when UTC still sat on
        yesterday), and a row dated TOMORROW-BRT never rides (the old
        bound admitted it 21h00–23h59 BRT, when UTC had already
        rolled). Both fixture dates derive from the same −3h clock
        the SQL owns, so the pin holds at whatever wall time it runs."""
        from datetime import datetime, timedelta, timezone
        from data_sources.cvm.vlmo import query_engine as qe
        _bnow = datetime.now(timezone.utc) - timedelta(hours=3)
        brt_today = _bnow.date().isoformat()
        brt_tomorrow = (_bnow.date() + timedelta(days=1)).isoformat()
        db = self._db_with_rows(tmp_path, [
            (self.PETR, brt_today, "Compra", 100.0, brt_today, 1),
            (self.PETR, brt_tomorrow, "Compra", 999.0, brt_tomorrow, 1),
        ])
        monkeypatch.setattr(
            "data_sources.cvm._db.vlmo_db_path", lambda: db)
        _idx_reset()
        try:
            r = qe.purchases_window(self.PETR, "2000-01-01")
            assert r["status"] == "ok"
            # TODAY-BRT rides — the early-morning exclusion is dead
            assert [m["Data_Movimentacao"]
                    for m in r["movements"]] == [brt_today]
            # the history read answers the same: the newest is
            # TODAY-BRT, never tomorrow-BRT
            h = qe.query(company=self.PETR, limit=10)
            assert [m["Data_Movimentacao"]
                    for m in h["movements"]] == [brt_today]
        finally:
            _idx_reset()

    def test_the_cnpj_expression_has_one_home(self):
        """The engine's WHERE terms and the catalog's expression
        indexes ride the ONE builder (data_sources/cvm/_db.
        cnpj_norm_sql) — the textual parity that makes SQLite match
        the index is structural now, not discipline."""
        from data_sources.cvm._db import cnpj_norm_sql
        from data_sources.cvm.vlmo import query_engine as qe
        # the no-alias shape is the schema's own expression
        assert cnpj_norm_sql() in SCHEMA_SQL
        assert qe._CNPJ_NORM == cnpj_norm_sql()
        # the aliased twins the engine's SQL rides
        assert "m.CNPJ_Companhia" in cnpj_norm_sql("m")
        assert "m2.CNPJ_Companhia" in cnpj_norm_sql("m2")
        assert "dd.CNPJ_Companhia" in cnpj_norm_sql("dd")
        # the SQL text itself rides the builder calls (no private
        # .replace chains left in the engine)
        src = Path(qe.__file__).read_text(encoding="utf-8")
        assert ".replace('CNPJ_Companhia'" not in src
