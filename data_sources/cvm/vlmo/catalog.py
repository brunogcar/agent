"""data_sources/cvm/vlmo/catalog.py -- Schema + paths for VLMO database.

Two tables:
  vlmo_documents  -- filing metadata (who filed, when, link to PDF)
  vlmo_movements  -- the actual insider trading transactions
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

# [v2.2.2.5] THE ONE HOME — the expression-index literals ride the
# shared builder (data_sources/cvm/_db.cnpj_norm_sql), the same ONE
# expression the query engine's WHERE terms ride: the index and the
# WHERE must stay TEXTUALLY IDENTICAL for SQLite to match the index
# — one builder, zero drift (the review's centralization ask).
from data_sources.cvm._db import cnpj_norm_sql



# ── Database path ────────────────────────────────────────────────────────────

def db_path() -> Path:
    """Return the path to the VLMO database."""
    from data_sources.cvm._db import vlmo_db_path
    return vlmo_db_path()


def connect(read_only: bool = True) -> sqlite3.Connection:
    """Open a connection to the VLMO database."""
    from data_sources.cvm._db import connect_vlmo
    return connect_vlmo(read_only=read_only)


# ── Schema ───────────────────────────────────────────────────────────────────

SCHEMA_SQL = f"""
-- Filing metadata (one row per VLMO document filed)
CREATE TABLE IF NOT EXISTS vlmo_documents (
    Categoria                   TEXT,
    CNPJ_Companhia              TEXT,
    Codigo_CVM                  TEXT,
    Data_Entrega                TEXT,
    Data_Referencia             TEXT,
    Link_Download               TEXT,
    Nome_Companhia              TEXT,
    Protocolo_Entrega           TEXT,
    Tipo                        TEXT,
    Tipo_Apresentacao           TEXT,
    Versao                      INTEGER,
    Motivo_Reapresentacao       TEXT
);

CREATE INDEX IF NOT EXISTS idx_vlmo_doc_cnpj ON vlmo_documents(CNPJ_Companhia);
CREATE INDEX IF NOT EXISTS idx_vlmo_doc_cvm ON vlmo_documents(Codigo_CVM);
CREATE INDEX IF NOT EXISTS idx_vlmo_doc_ref ON vlmo_documents(Data_Referencia);

-- Insider trading movements (the valuable data — one row per transaction)
CREATE TABLE IF NOT EXISTS vlmo_movements (
    CNPJ_Companhia              TEXT,
    Data_Referencia             TEXT,
    Nome_Companhia              TEXT,
    Preco_Unitario              REAL,
    Tipo_Ativo                  TEXT,
    Versao                      INTEGER,
    Descricao_Movimentacao      TEXT,
    Intermediario               TEXT,
    Tipo_Cargo                  TEXT,
    Empresa                     TEXT,
    Data_Movimentacao           TEXT,
    Tipo_Movimentacao           TEXT,
    Quantidade                  REAL,
    Caracteristica_Valor_Mobiliario TEXT,
    Volume                      REAL,
    Tipo_Empresa                TEXT,
    Tipo_Operacao               TEXT
);

CREATE INDEX IF NOT EXISTS idx_vlmo_mov_cnpj ON vlmo_movements(CNPJ_Companhia);
CREATE INDEX IF NOT EXISTS idx_vlmo_mov_date ON vlmo_movements(Data_Movimentacao);
CREATE INDEX IF NOT EXISTS idx_vlmo_mov_tipo ON vlmo_movements(Tipo_Movimentacao);
CREATE INDEX IF NOT EXISTS idx_vlmo_mov_cargo ON vlmo_movements(Tipo_Cargo);

-- [v2.2.2.1] THE EXPRESSION INDEXES (the Painel insider-card hang —
-- every query filters the CNPJ through the REPLACE normalization, so
-- the plain idx_vlmo_mov_cnpj could never serve them: on a real
-- full-history db each query() call degenerated into a full-table
-- correlated anti-join scan measured in MINUTES, the 45s Painel abort
-- and the "card that never loads" the user reported). The expressions
-- below are TEXTUALLY IDENTICAL to the WHERE terms the query engine
-- builds (SQLite matches an expression index only on the same shape),
-- so the CNPJ equality, the anti-join's (CNPJ, Data_Referencia,
-- Versao) seek and the delivery join's doc lookup all become index
-- seeks. The query engine ALSO ensures these opportunistically on an
-- existing db (one writable connection, once per process — see
-- query_engine._ensure_query_indexes), so a db synced before this
-- round gains them on the first insider read, no re-sync needed.
CREATE INDEX IF NOT EXISTS idx_vlmo_mov_cnpjn ON vlmo_movements(
    {cnpj_norm_sql()},
    Data_Referencia, Versao);
CREATE INDEX IF NOT EXISTS idx_vlmo_doc_cnpjn ON vlmo_documents(
    {cnpj_norm_sql()},
    Data_Referencia, Versao, Data_Entrega);

-- Sync state
CREATE TABLE IF NOT EXISTS sync_state (
    synced_at   TEXT,
    year        INTEGER,
    rows_synced INTEGER
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create tables if they don't exist."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()
