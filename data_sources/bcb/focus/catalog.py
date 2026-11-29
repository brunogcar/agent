"""data_sources/bcb/focus/catalog.py -- Schema + indicator catalog for BCB Focus.

BCB Focus = Boletim Focus (weekly market expectations survey). Public, free,
no auth. The Olinda OData API exposes per-indicator market expectations:
median, mean, min, max + respondent count.

API: https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/
  - ExpectativaMercadoMensais  (monthly expectations, e.g. IPCA for 08/2028)
  - ExpectativasMercadoAnuais  (annual expectations, e.g. Selic for 2026)

OData query params:
  - $filter=Indicador eq 'IPCA'
  - $orderby=Data desc
  - $top=N
  - $format=json

Response fields (per row):
  Indicador            -- 'IPCA', 'Selic', 'PIB', 'Cambio'
  Data                 -- YYYY-MM-DD (date the expectation was made)
  DataReferencia       -- '2026' (annual) or '08/2028' (monthly)
  Media, Mediana       -- central tendency
  Minimo, Maximo       -- range
  numeroRespondentes   -- survey participant count
  baseCalculo          -- 0 (current month) or 1 (next month onward)

Storage: memory_db/bcb/focus.db
"""

from __future__ import annotations

API_BASE = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata"
)

# Curated indicator catalog. Tuple shape:
#   (indicador, frequency, description, unit_hint)
#   frequency in {monthly, annual}
#   unit_hint is a display hint (raw values are plain floats; the report
#   layer formats them per the indicator convention).
#
# [v1.28.9] Annual expectations for the FOUR key Focus indicators + the
# external/fiscal ones (the Boletim's own headline set): the Mercado → Focus
# evolution charts read the per-year mediana time series these syncs store
# (one row per survey date × reference year — focus.db accumulates the
# history, the same accumulation fluxo.db carries by design).
INDICATOR_CATALOG: dict[str, tuple[str, str, str, str]] = {
    "IPCA":  ("IPCA",  "monthly", "Inflacao - IPCA mensal (% no mes)",         "%"),
    "Selic": ("Selic", "annual",  "Juros - Meta Selic (% a.a.)",               "% a.a."),
    "Câmbio":("Câmbio","monthly", "Cambio - USD/BRL (R$ por dolar, fim mes)",  "R$"),
    "IPCA anual":  ("IPCA",  "annual", "Inflação - IPCA no ano (%)",                      "%"),
    "PIB Total":   ("PIB Total", "annual", "Atividade - PIB Total (variação real anual %)",   "%"),
    "PIB":         ("PIB", "annual", "Atividade - PIB (variação real anual %, grafia alternativa da Olinda)", "%"),
    "Câmbio anual":("Câmbio","annual", "Câmbio - USD/BRL fim de período (R$)",   "R$"),
    "IPCA Administrados":     ("IPCA Administrados", "annual", "Inflação - IPCA Administrados no ano (%)", "%"),
    "IGP-M":                  ("IGP-M", "annual", "Inflação - IGP-M no ano (%)", "%"),
    "Conta corrente":         ("Conta corrente", "annual", "Setor externo - Conta corrente (US$ bi)",  "US$ bi"),
    "Balança comercial":      ("Balança comercial", "annual", "Setor externo - Balança comercial (US$ bi)", "US$ bi"),
    "Investimento direto no país": ("Investimento direto no país", "annual", "Setor externo - Investimento direto no país (US$ bi)", "US$ bi"),
    "Dívida líquida do setor público": ("Dívida líquida do setor público", "annual", "Fiscal - Dívida líquida do setor público (% do PIB)", "% do PIB"),
    "Resultado primário":    ("Resultado primário", "annual", "Fiscal - Resultado primário (% do PIB)", "% do PIB"),
    "Resultado nominal":     ("Resultado nominal", "annual", "Fiscal - Resultado nominal (% do PIB)", "% do PIB"),
}

# Endpoints per frequency. Each maps to a single Olinda entity set.
ENDPOINTS: dict[str, str] = {
    "monthly": "ExpectativaMercadoMensais",
    "annual":  "ExpectativasMercadoAnuais",
}

# All indicators we sync, with their default frequency (some indicators
# are available in both monthly + annual — we sync the primary one).
# [v1.28.9] The annual pairs: the key four both ways (IPCA/Câmbio carry a
# monthly AND an annual row; Selic was annual already) + PIB (both of its
# Olinda spellings — one of them returns zero rows, dead weight at worst)
# + the external/fiscal set. The annual tables are the Mercado → Focus
# evolution charts' data layer.
DEFAULT_INDICATORS: list[tuple[str, str]] = [
    ("IPCA",   "monthly"),
    ("Selic",  "annual"),
    ("Câmbio", "monthly"),
    # [v1.28.9] annual history for the evolution charts
    ("IPCA",   "annual"),
    ("PIB Total", "annual"),
    ("PIB",    "annual"),
    ("Câmbio", "annual"),
    ("IPCA Administrados", "annual"),
    ("IGP-M",  "annual"),
    ("Conta corrente", "annual"),
    ("Balança comercial", "annual"),
    ("Investimento direto no país", "annual"),
    ("Dívida líquida do setor público", "annual"),
    ("Resultado primário", "annual"),
    ("Resultado nominal", "annual"),
]


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS expectations_monthly (
    indicador            TEXT NOT NULL,
    data                 TEXT NOT NULL,        -- YYYY-MM-DD (date expectation was made)
    data_referencia      TEXT NOT NULL,        -- 'MM/YYYY' for monthly
    media                REAL,
    mediana              REAL,
    minimo               REAL,
    maximo               REAL,
    numero_respondentes INTEGER,
    base_calculo         INTEGER,
    synced_at            TEXT,
    PRIMARY KEY (indicador, data, data_referencia, base_calculo)
);

CREATE INDEX IF NOT EXISTS idx_exp_monthly_ind ON expectations_monthly(indicador);
CREATE INDEX IF NOT EXISTS idx_exp_monthly_ref ON expectations_monthly(data_referencia);
CREATE INDEX IF NOT EXISTS idx_exp_monthly_date ON expectations_monthly(data);

CREATE TABLE IF NOT EXISTS expectations_annual (
    indicador            TEXT NOT NULL,
    data                 TEXT NOT NULL,        -- YYYY-MM-DD (date expectation was made)
    data_referencia      TEXT NOT NULL,        -- 'YYYY' for annual
    media                REAL,
    mediana              REAL,
    minimo               REAL,
    maximo               REAL,
    numero_respondentes INTEGER,
    base_calculo         INTEGER,
    synced_at            TEXT,
    PRIMARY KEY (indicador, data, data_referencia)
);

CREATE INDEX IF NOT EXISTS idx_exp_annual_ind ON expectations_annual(indicador);
CREATE INDEX IF NOT EXISTS idx_exp_annual_ref ON expectations_annual(data_referencia);
CREATE INDEX IF NOT EXISTS idx_exp_annual_date ON expectations_annual(data);

CREATE TABLE IF NOT EXISTS sync_state (
    indicador   TEXT PRIMARY KEY,
    frequency   TEXT,
    last_date   TEXT,
    synced_at   TEXT,
    row_count   INTEGER
);
"""


def bcb_data_dir():
    """Return the BCB data directory (creates it if missing).

    [Phase 4 C4] Delegates to data_sources._base.catalog.data_dir("bcb").
    Byte-for-byte identical to bcb/sgs/catalog.py:bcb_data_dir (was a 16-line
    copy in both files before this commit; now both delegate to _base).
    """
    from data_sources._base.catalog import data_dir
    return data_dir("bcb")


def db_path():
    """Return the path to focus.db."""
    return bcb_data_dir() / "focus.db"


def connect(read_only: bool = True):
    """Open a connection to focus.db.

    read_only=True uses the SQLite URI mode=ro (fails if DB missing).
    read_only=False opens (or creates) the DB for writes.

    [Phase 4 C4] Delegates to data_sources._base.catalog.connect. Error
    message preserved exactly by passing source_name="Focus".
    """
    from data_sources._base.catalog import connect as _base_connect
    return _base_connect(db_path(), "Focus", read_only)


def ensure_schema(conn):
    """Create tables if they don't exist."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def endpoint_url(frequency: str) -> str:
    """Build the Olinda OData endpoint URL for a frequency."""
    entity = ENDPOINTS.get(frequency)
    if not entity:
        raise ValueError(f"Unknown frequency: {frequency!r}")
    return f"{API_BASE}/{entity}"
