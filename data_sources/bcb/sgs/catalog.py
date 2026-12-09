"""data_sources/bcb/sgs/catalog.py -- Schema + series catalog for BCB SGS.

BCB SGS = Sistema Gerenciador de Series Temporais (Brazilian Central Bank
Time Series Manager). Public, free, no auth required.

[v2.2.0.5] THE ODATA MIGRATION (BCB Comunicado Nº 46.468, 09/12/2026):
the new SGS platform goes live 15/12/2026 with an OData service at
https://www3.bcb.gov.br/sgspub/rest/odata (Swagger docs at /odata-docs);
the old SOAP web service dies 15/01/2027. This project never spoke SOAP —
it speaks the BCData REST facade — but BOTH transports are wired now
(auto: OData first, BCData fallback), so the deadline cannot break the
sync. See fetcher.py for the transport policy and the sticky probe.

TRANSPORT 1 — LEGACY (BCData REST, api.bcb.gov.br):
  https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados
  - ?formato=json&dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY
  - /ultimos/{n}?formato=json   (last N observations)
  - ?formato=csv                (Portuguese CSV, comma decimal)
  Response: [{"data":"DD/MM/YYYY","valor":"<string-number>"}, ...]
  Known limits (since 26/03/2025): date filters are REQUIRED for daily
  series; the JSON/CSV window is capped at 10 YEARS per request; /ultimos
  is capped at 20 values. LEGACY_WINDOW_YEARS/LEGACY_LAST_MAX pin both.

TRANSPORT 2 — ODATA (new platform, from 15/12/2026):
  https://www3.bcb.gov.br/sgspub/rest/odata
  - /sgs/{code}/valores?dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY&$format=json
  - /sgs/{code}/valores/ultimos/{n}?$format=json
  - /sgs?@nome={query}&$format=json        (full-catalog series search —
    the NEW capability the old API never had; see fetcher.search_remote)
  Response: {"value":[{"data":"DD/MM/YYYY","valor":"<string>"}, ...]}
  (the OData wrapper `value` array; the fetcher accepts a bare list too
  and both DD/MM/YYYY and ISO dates — the parser is shape-tolerant on
  purpose: the exact production response shape ships 15/12/2026 and this
  boundary must not break on a minor surprise).

All `valor` fields may arrive as STRINGS -- the fetcher parses them to
float and normalizes dates to YYYY-MM-DD at the ingest boundary.

Storage: memory_db/bcb/sgs.db
"""

from __future__ import annotations

API_BASE = "https://api.bcb.gov.br/dados/serie"

# [v2.2.0.5] The new OData service root (live 15/12/2026 — Comunicado
# Nº 46.468). One constant here so the fetcher, the docs and the
# preflight check all quote the same URL.
ODATA_BASE = "https://www3.bcb.gov.br/sgspub/rest/odata"

# [v2.2.0.5] The legacy BCData limits (documented by BCB since
# 26/03/2025): daily series REQUIRE date filters; the JSON/CSV window is
# capped at 10 YEARS per request; /ultimos/{n} is capped at 20 values.
# The fetcher auto-splits windows above LEGACY_WINDOW_YEARS so a
# full-history sync never depends on the cap surviving the migration.
LEGACY_WINDOW_YEARS = 10
LEGACY_LAST_MAX = 20

# [v2.2.0.5] The migration calendar (Comunicado Nº 46.468): the new
# platform + OData service go live 15/12/2026; the old SOAP service dies
# 15/01/2027. The preflight check (webui/services/preflight.py sys:sgs)
# reads these to build the countdown without any network I/O.
ODATA_LIVE_DATE = "2026-12-15"
SOAP_SUNSET_DATE = "2027-01-15"

# Curated catalog of 12 priority macro series.
# Tuple shape: (name, frequency, unit, category, description)
#   frequency in {daily, monthly, quarterly, annual}
#   category   in {Juros, Inflacao, Cambio, Atividade}
#   unit       is the raw unit reported by BCB (display layer formats it)
SERIES_CATALOG: dict[int, tuple[str, str, str, str, str]] = {
    # Juros (Interest rates)
    11:    ("Selic diaria",                 "daily",    "% a.d.",  "Juros",
            "Taxa de juros - Selic diaria (base 252). Valor diario, nao anualizado."),
    12:    ("CDI diaria",                   "daily",    "% a.d.",  "Juros",
            "Taxa de juros - CDI diaria (base 252). Valor diario, nao anualizado."),
    226:   ("TR (Taxa Referencial)",        "daily",    "%",       "Juros",
            "TR - Taxa Referencial. Base para poupanca e contratos."),
    432:   ("Meta Selic Copom",             "daily",    "% a.a.",  "Juros",
            "Meta para a taxa Selic definida pelo Copom"),
    4389:  ("Selic acumulada mes base 252", "daily",    "% a.a.",  "Juros",
            "Taxa de juros - Selic acumulada no mes anualizada base 252"),
    4390:  ("Selic acumulada mes",          "monthly",  "%",       "Juros",
            "Taxa de juros - Selic acumulada no mes"),
    # Inflacao (Inflation indices)
    433:   ("IPCA mensal",                  "monthly",  "%",       "Inflacao",
            "Indice Nacional de Precos ao Consumidor Amplo (IPCA) - variacao mensal"),
    189:   ("IGP-M mensal",                 "monthly",  "%",       "Inflacao",
            "Indice Geral de Precos do Mercado (IGP-M) - variacao mensal"),
    # Cambio (Exchange rates)
    1:     ("USD/BRL ptax venda",           "daily",    "R$",      "Cambio",
            "Dolar americano venda - taxa ptax. Serie diaria usada tambem para calcular medias mensais."),
    # [v2.1.3] The euro twin (the user's ask: "as there is USD/BRL
    # (ptax) lets add EUR/BRL") — serie 21620 = the SGS Cambio family
    # (the same family series 1 comes from).
    # [v2.1.5] minimax F4 — THE LABEL FIX: two independent SGS catalogs
    # confirm 21620 is the COMPRA side (21619 is the venda one — the
    # ~0,02% spread never showed in the number, but the provenance
    # label was wrong and the stored-as-source rule forbids averaging
    # or swapping the series under the user's data). The series stays;
    # the label tells the truth now.
    21620: ("EUR/BRL ptax compra",           "daily",    "R$",      "Cambio",
            "Euro compra - taxa de cambio. Serie diaria, a mesma familia do dolar (serie 1; a serie da venda e a 21619)."),
    # Atividade (Economic activity)
    4380:  ("PIB nominal trimestral",       "quarterly","R$ milhões", "Atividade",
            "Produto Interno Bruto nominal - trimestral"),
    1619:  ("Salario minimo mensal",        "monthly",  "R$",      "Atividade",
            "Salario minimo mensal"),
}

# [v3] Schema uses the v1 sync_state shape (series_code / last_date /
# synced_at / row_count) instead of v2's generic (key / value / synced_at).
# The DROP TABLE IF EXISTS sync_state before CREATE ensures old v1 DBs
# (which may have a different shape) get migrated cleanly. CREATE TABLE
# IF NOT EXISTS alone would not update an existing table's columns.
SCHEMA_SQL = """
DROP TABLE IF EXISTS sync_state;

CREATE TABLE IF NOT EXISTS series_observations (
    series_code     INTEGER NOT NULL,
    ref_date        TEXT NOT NULL,        -- YYYY-MM-DD (normalized from DD/MM/YYYY)
    value           REAL,
    synced_at       TEXT,
    PRIMARY KEY (series_code, ref_date)
);

CREATE INDEX IF NOT EXISTS idx_obs_code ON series_observations(series_code);
CREATE INDEX IF NOT EXISTS idx_obs_date ON series_observations(ref_date);

CREATE TABLE IF NOT EXISTS series_catalog (
    code            INTEGER PRIMARY KEY,
    name            TEXT,
    frequency       TEXT,
    unit            TEXT,
    category        TEXT,
    description     TEXT
);

CREATE TABLE IF NOT EXISTS sync_state (
    series_code     TEXT PRIMARY KEY,     -- e.g. "11" or "11:2024-01-01:2024-12-31"
    last_date       TEXT,                 -- most recent ref_date synced
    synced_at       TEXT,                 -- ISO timestamp of the sync
    row_count       INTEGER               -- number of rows synced
);
"""


def bcb_data_dir():
    """Return the BCB data directory (creates it if missing).

    [Phase 4 C4] Delegates to data_sources._base.catalog.data_dir("bcb").
    Kept as a module-level wrapper (not inlined into db_path) because
    tests/data_sources/bcb/sgs/conftest.py:24 monkeypatches
    ``catalog.bcb_data_dir`` directly — the module attribute must stay.
    """
    from data_sources._base.catalog import data_dir
    return data_dir("bcb")


def db_path():
    """Return the path to sgs.db."""
    return bcb_data_dir() / "sgs.db"


def connect(read_only: bool = True):
    """Open a connection to sgs.db.

    read_only=True uses the SQLite URI mode=ro (fails if DB missing).
    read_only=False opens (or creates) the DB for writes.

    [Phase 4 C4] Delegates to data_sources._base.catalog.connect. Error
    message is preserved exactly ("SGS database not found at <path>.
    Run sync first.") by passing source_name="SGS".
    """
    from data_sources._base.catalog import connect as _base_connect
    return _base_connect(db_path(), "SGS", read_only)


def ensure_schema(conn):
    """Create tables if they don't exist + populate series_catalog.

    [v3] The DROP TABLE IF EXISTS sync_state before CREATE ensures that
    old v1 DBs (with a different sync_state shape) are migrated to the
    new schema. This runs every time ensure_schema is called, but since
    the table is empty before the first sync, the DROP is a no-op on
    fresh DBs and a one-time migration on old v1 DBs.
    """
    conn.executescript(SCHEMA_SQL)
    # Populate catalog (INSERT OR REPLACE so re-syncs update metadata).
    rows = [
        (code, meta[0], meta[1], meta[2], meta[3], meta[4])
        for code, meta in SERIES_CATALOG.items()
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO series_catalog "
        "(code, name, frequency, unit, category, description) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()


def series_url(code: int) -> str:
    """Build the JSON data endpoint URL for a series (LEGACY BCData REST)."""
    return f"{API_BASE}/bcdata.sgs.{code}/dados"


def series_last_url(code: int, n: int = 1) -> str:
    """Build the ultimos/N (last-N) endpoint URL for a series (LEGACY)."""
    return f"{API_BASE}/bcdata.sgs.{code}/dados/ultimos/{n}"


# ── [v2.2.0.5] OData URL builders (the new platform, live 15/12/2026) ──────

def odata_values_url(code: int) -> str:
    """OData values endpoint for a series.

    Callers append the query string: ?dataInicial=DD/MM/YYYY&
    dataFinal=DD/MM/YYYY&$format=json (dates stay DD/MM/YYYY — the new
    service kept the legacy parameter names AND format, so one date
    helper serves both transports).
    """
    return f"{ODATA_BASE}/sgs/{code}/valores"


def odata_last_url(code: int, n: int = 1) -> str:
    """OData last-N endpoint for a series (no date params)."""
    return f"{ODATA_BASE}/sgs/{code}/valores/ultimos/{n}"


def odata_search_url() -> str:
    """OData series-search endpoint (full BCB catalog, by name fragment).

    Callers append ?@nome={query}&$format=json. This is the capability
    the legacy BCData never had — the new platform's catalog search over
    EVERY published series (the local SERIES_CATALOG only curates 12).
    """
    return f"{ODATA_BASE}/sgs"
