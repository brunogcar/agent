"""tests/webui/test_financial_filers.py — the v1.28.7 financial-template
filer round (B3SA3 and, by extension, banks/insurers whose DFP statements
don't use the commercial chart of accounts).

The round's five fronts, one test per capability:

  1. THE ENGINE FALLBACKS THAT WERE MISSING — financial_result (the
     Cobertura Juros wall: exact-3.06-only was never enough, and the
     desc fallback must NEVER read the EBIT line "Resultado ANTES DO
     Resultado Financeiro e dos Tributos", which CONTAINS the stem),
     D&A's 6.% scope (financial filers' DFC codes aren't 6.01.* — and
     the financing "Amortização de Empréstimos" decoy stays excluded),
     and tax's "antes do" exclusion (the EBT line "Resultado Antes do
     Imposto de Renda..." contains "Imposto de Renda").
  2. THE SHARES FALLBACK — FRE stays the source, but when it has
     nothing the B3 dividends DB's company_info row (total_number_
     shares, Brazilian-formatted TEXT) feeds shares_at + a single
     synthetic shares_periods step point (the current count applied
     backwards — the documented last-resort approximation that
     unblocks every per-share metric).
  3. desc_flows' PARENT PREFERENCE — when parent and child accounts
     share a description, the shortest codigo (the total line) wins.
  4. THE FULL CHAIN — ratios() for a complete financial filer: status
     ok, P/L · P/VPA · EV/EBITDA · ROE all real (the Valuation tab's
     five subtabs and the Histórico walls unblocked at the source).
  5. THE HONEST DIAGNOSIS — the "Financials unavailable" note now
     separates the three REAL causes: SEM contas (interrupted sync —
     the empresas-without-contas state the old per-empresa commit
     could leave), apenas individuais (consolidado=0 only), and
     contas-presentes-mas-sem-match (with a 4-line sample of the
     filer's actual DRE — so the next template to map is visible in
     the error itself). Plus the sync atomicity fix (DFP + ITR) and
     the engine cache's code-generation tag (g2| — code upgrades
     invalidate stale cached values).

Run:  python -m pytest tests/webui/test_financial_filers.py -v
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from tests.webui.conftest import TEST, _bridge  # noqa: F401

# ── The B3SA3-shaped fixture (financial template, no standard codes) ─────────
#
# 2024 values mirror the live seeded fixture; 2023 = 2024 × 0.93 so the
# TTM engines see two years (the engines read most-recent <= date).

_FIN_2024: list[tuple[str, str, float]] = [
    ("1.1.9",       "Ativo Total", 48_901_200_000.0),
    ("1.1.1.1",     "Caixa e Equivalentes de Caixa", 10_872_000_000.0),
    ("2.9.9",       "Patrimônio Líquido", 20_471_000_000.0),
    ("2.5.1",       "Empréstimos e Financiamentos", 7_479_000_000.0),
    ("3.99.01",     "Receitas de Intermediação Financeira", 12_468_000_000.0),
    # the EBIT line — the DECOY for financial_result (its description
    # CONTAINS the stem "Resultado Financeiro")
    ("3.99.04",     "Resultado Antes do Resultado Financeiro e dos Tributos",
                    6_570_000_000.0),
    # EBT — two spellings; tax's decoy ("...Imposto de Renda...") rides along
    ("3.99.05",     "Resultado Antes dos Tributos sobre o Lucro",
                    7_050_000_000.0),
    ("3.99.05.01",  "Resultado Antes do Imposto de Renda e Contribuição Social",
                    7_050_000_000.0),
    ("3.99.06",     "Resultado Financeiro", 480_000_000.0),
    ("3.99.07",     "Resultado Líquido Consolidado", 5_426_000_000.0),
    ("3.99.08",     "Imposto de Renda e Contribuição Social sobre o Lucro",
                    1_624_000_000.0),
    ("6.99.01",     "Caixa Líquido Atividades Operacionais", 10_012_000_000.0),
    ("6.99.02",     "Caixa Líquido Atividades de Investimento", -5_248_000_000.0),
    ("6.99.03",     "Depreciação e Amortização", 1_540_000_000.0),
    # the D&A DECOY — a financing line that matches the 'amort' keyword
    ("6.99.10",     "Amortização de Empréstimos e Financiamentos",
                    2_000_000_000.0),
]

_SCHEMA = """
CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
    cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
    cd_cvm TEXT, UNIQUE (cnpj, ano));
CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
    descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
    data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
    ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
    valor REAL, escala TEXT, moeda TEXT);
"""

_COMPANY_INFO_SCHEMA = """
CREATE TABLE IF NOT EXISTS company_info (
    ticker TEXT PRIMARY KEY, issuing_company TEXT, code_cvm TEXT,
    trading_name TEXT, segment TEXT, stock_capital TEXT,
    number_common_shares TEXT, number_preferred_shares TEXT,
    total_number_shares TEXT, round_lot TEXT,
    quoted_per_share_since TEXT, has_common TEXT, has_preferred TEXT,
    common_shares_form TEXT, preferred_shares_form TEXT,
    _ingested_at TEXT);
"""


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _grupo_for(codigo: str) -> str:
    """The statement family a codigo belongs to (the DFC engines —
    da/capex — filter by grupo LIKE '%Fluxo de Caixa%')."""
    if codigo.startswith("1."):
        return "DF BALANÇO PATRIMONIAL ATIVO"
    if codigo.startswith("2."):
        return "DF BALANÇO PATRIMONIAL PASSIVO"
    if codigo.startswith("6."):
        return "DF DEMONSTRAÇÃO DE FLUXO DE CAIXA"
    return "DF DEMONSTRAÇÃO DO RESULTADO"


def _seed_dfp(path, rows_2024=_FIN_2024, consolidado=1, with_empresa=True):
    con = sqlite3.connect(str(path))
    con.executescript(_SCHEMA)
    if with_empresa:
        # id 1 = 2023, id 2 = 2024 (insertion order) — the contas below
        # join on exactly that (the engines read most-recent <= date).
        con.execute(
            "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
            "VALUES (?, 'B3 S.A. - BRASIL, BOLSA, BALCÃO', 2023, '1621')",
            (TEST,))
        con.execute(
            "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
            "VALUES (?, 'B3 S.A. - BRASIL, BOLSA, BALCÃO', 2024, '1621')",
            (TEST,))
        for ano, scale in ((2023, 0.93), (2024, 1.0)):
            for cod, desc, val in rows_2024:
                con.execute(
                    "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
                    "consolidado, data_ini_exerc, data_fim_exerc, meses, "
                    "ordem_exerc, versao, st_conta_fixa, valor, escala, moeda) "
                    "VALUES (?, ?, ?, ?, ?, '01-01', ?, 12, "
                    "'ÚLTIMO', '1', 1, ?, 'UNIDADE', 'REAL')",
                    (1 if ano == 2023 else 2, cod, desc, _grupo_for(cod),
                     consolidado, f"{ano}-12-31", val * scale))
    con.commit()
    con.close()


def _filer_env(tmp_path, monkeypatch, *, rows=None, consolidado=1,
               with_empresa=True, with_shares=True):
    """Build the full financial-filer environment under tmp_path:
    dfp.db + empty itr.db + bridge.db (B3SA3 → TEST) + b3/dividends.db
    (company_info share count). Returns the cvm root path."""
    root = tmp_path / "cvm"
    root.mkdir()
    _seed_dfp(root / "dfp.db", rows or _FIN_2024, consolidado, with_empresa)
    itr = sqlite3.connect(str(root / "itr.db"))
    itr.executescript(_SCHEMA)
    itr.commit()
    itr.close()
    _bridge(tmp_path, [("B3SA3", TEST)])

    if with_shares:
        b3 = tmp_path / "b3"
        b3.mkdir(exist_ok=True)
        d = sqlite3.connect(str(b3 / "dividends.db"))
        d.executescript(_COMPANY_INFO_SCHEMA)
        d.execute(
            "INSERT OR REPLACE INTO company_info (ticker, issuing_company, "
            "code_cvm, total_number_shares, quoted_per_share_since, "
            "_ingested_at) VALUES ('B3SA3', 'B3 S.A. - BRASIL, BOLSA, "
            "BALCÃO', '1621', '5.350.000.000', '2017-01-02', '2026-11-28')")
        d.commit()
        d.close()

    # cotahist: two daily closes (market_type 10) so the PRICE engine —
    # and the 79-metric registry loop that recomputes ev_ebitda/psr with
    # it — works too (price 10.00 at 2026-11-20, matching the _get_price
    # mocks in the ratios tests below).
    (tmp_path / "b3").mkdir(exist_ok=True)
    from data_sources.b3.cotahist.catalog import SCHEMA_SQL as _COT_SCHEMA
    cot = sqlite3.connect(str(tmp_path / "b3" / "cotahist.db"))
    cot.executescript(_COT_SCHEMA.replace("DROP TABLE IF EXISTS cotahist;\n", ""))
    for refdate, close in (("2026-11-19", 9.8), ("2026-11-20", 10.0)):
        cot.execute(
            "INSERT INTO cotahist (refdate, symbol, bdi_code, market_type, "
            "close) VALUES (?, 'B3SA3', 2, 10, ?)", (refdate, close))
    cot.commit()
    cot.close()
    import data_sources.b3.cotahist.catalog as cotcat
    _cot_path = tmp_path / "b3" / "cotahist.db"
    monkeypatch.setattr(cotcat, "db_path", lambda: _cot_path, raising=False)

    def _cot_connect(read_only=True):
        c = sqlite3.connect(
            f"file:{_cot_path}?mode=ro" if read_only else str(_cot_path),
            uri=read_only)
        c.row_factory = sqlite3.Row
        return c
    monkeypatch.setattr(cotcat, "connect", _cot_connect, raising=False)

    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import data_sources.cvm._db as cvmdb
    monkeypatch.setattr(cvmdb, "cvm_db_path", lambda: root, raising=False)
    import data_sources.cvm._bridge as cvmbr
    monkeypatch.setattr(cvmbr, "bridge_db_path", lambda: root / "bridge.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "dfp_db_path", lambda: root / "dfp.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "itr_db_path", lambda: root / "itr.db",
                        raising=False)
    return root


# ── 1. The engine fallbacks that were missing ────────────────────────────────

def test_financial_result_fallback_ignores_the_ebit_decoy(tmp_path, monkeypatch):
    """No exact 3.06 anywhere — the desc fallback reads "Resultado
    Financeiro" (480M) and NEVER the EBIT line whose description
    CONTAINS the stem ("Resultado Antes do Resultado Financeiro e dos
    Tributos", 6,570M)."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.financial_result import (
        financial_result_at,
    )
    v = financial_result_at("B3SA3", _today())
    assert v == pytest.approx(480_000_000.0)


def test_da_scope_covers_financial_dfc_and_excludes_financing_lines(
        tmp_path, monkeypatch):
    """[v1.28.7] The D&A search's old `codigo LIKE '6.01.%'` scope never
    saw a financial filer's DFC — now 6.%: "Depreciação e Amortização"
    at 6.99.03 is found, and the financing decoy "Amortização de
    Empréstimos e Financiamentos" (6.99.10) stays excluded (1,540M —
    never 3,540M)."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dfc.da import da_at
    v = da_at("B3SA3", _today())
    assert v == pytest.approx(1_540_000_000.0)


def test_tax_exclusion_never_reads_the_ebt_line(tmp_path, monkeypatch):
    """The tax fallback's stems ("Imposto de Renda"…) substring-match
    the EBT line "Resultado ANTES DO Imposto de Renda e Contribuição
    Social" — the "antes do" exclusion keeps tax at 1,624M, never the
    EBT's 7,050M."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.tax import tax_at
    v = tax_at("B3SA3", _today())
    assert v == pytest.approx(1_624_000_000.0)


def test_ebt_reads_financial_wording(tmp_path, monkeypatch):
    """"Resultado Antes dos Tributos sobre o Lucro" (and its Imposto
    de Renda twin — same value, longer codigo: the parent wins) →
    7,050M. The ROIC chain unblocks."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.dre.ebt import ebt_at
    v = ebt_at("B3SA3", _today())
    assert v == pytest.approx(7_050_000_000.0)


# ── 2. The shares fallback (FRE miss → B3 dividends company_info) ───────────

def test_shares_fallback_from_b3_company_info(tmp_path, monkeypatch):
    """No FRE at all; the B3 dividends company_info row carries
    "5.350.000.000" (Brazilian-formatted TEXT). shares_at parses it and
    shares_periods synthesizes ONE step point at quoted_per_share_since
    (2017-01-02) — the approximation that unblocks LPA/VPA/EV/P/L."""
    _filer_env(tmp_path, monkeypatch)
    from skills.cvm.calculations.engines.shares import (
        shares_at, shares_periods,
    )
    assert shares_at("B3SA3", _today()) == 5_350_000_000
    pts = shares_periods("B3SA3")
    assert len(pts) == 1
    assert pts[0]["date"] == "2017-01-02"
    assert pts[0]["shares"] == 5_350_000_000


def test_shares_fallback_sums_on_pn_when_total_empty(tmp_path, monkeypatch):
    """total_number_shares empty → number_common + number_preferred
    (both formatted) summed: 2.000.000.000 + 3.350.000.000."""
    _filer_env(tmp_path, monkeypatch, with_shares=False)
    b3 = tmp_path / "b3"
    b3.mkdir(exist_ok=True)
    d = sqlite3.connect(str(b3 / "dividends.db"))
    d.executescript(_COMPANY_INFO_SCHEMA)
    d.execute(
        "INSERT OR REPLACE INTO company_info (ticker, number_common_shares, "
        "number_preferred_shares, total_number_shares, quoted_per_share_since) "
        "VALUES ('B3SA3', '2.000.000.000', '3.350.000.000', '', '')")
    d.commit()
    d.close()
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("B3SA3", _today()) == 5_350_000_000


# ── 3. desc_flows prefers the parent (shortest codigo) account ───────────────

def test_desc_flows_prefers_the_parent_account(tmp_path, monkeypatch):
    """When parent and child share a description ("Receitas de
    Intermediação Financeira"), the TOTAL (shortest codigo) wins — the
    parent/child ambiguity that made first-row-by-ORDER fragile."""
    root = tmp_path / "cvm"
    root.mkdir()
    con = sqlite3.connect(str(root / "dfp.db"))
    con.executescript(_SCHEMA)
    con.execute(
        "INSERT INTO empresas (cnpj, nome, ano, cd_cvm) "
        "VALUES (?, 'X', 2024, '1')", (TEST,))
    for cod, val in (("3.88.01", 12_468_000_000.0),      # the parent TOTAL
                     ("3.88.01.01", 8_000_000_000.0),    # a sub-line
                     ("3.88.01.01.02", 5_000_000_000.0)):
        con.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, "
            "consolidado, data_ini_exerc, data_fim_exerc, meses, ordem_exerc, "
            "versao, st_conta_fixa, valor, escala, moeda) "
            "VALUES (1, ?, 'Receitas de Intermediação Financeira', "
            "'DF DEMONSTRAÇÃO', 1, '2024-01-01', '2024-12-31', 12, 'ÚLTIMO', "
            "'1', 1, ?, 'UNIDADE', 'REAL')", (cod, val))
    con.commit()
    con.close()
    from skills.cvm.calculations.engines._desc_match import desc_flows
    dcon = sqlite3.connect(str(root / "dfp.db"))
    dcon.row_factory = sqlite3.Row
    out = desc_flows(dcon, [1], "3.",
                     ("Receitas de Intermediação Financeira",), (12,))
    assert out["2024"]["value"] == pytest.approx(12_468_000_000.0)


# ── 4. The full chain: ratios() for a complete financial filer ───────────────

def test_ratios_full_chain_for_a_financial_filer(tmp_path, monkeypatch):
    """The v1.28.6 wall was "Financials unavailable: no data from
    calculations engines" on every Valuation subtab. With the fallbacks
    + the shares chain complete, ratios() returns status ok with real
    P/L · P/VPA · EV/EBITDA · ROE (hand-checked: LPA 5426/5350 =
    1.01421 → P/L 10/1.01421 = 9.8601; VPA 20471/5350 = 3.82636 →
    P/VPA 2.61336; EV = 53.5 + 7.479 − 10.872 = 50.107 bn over EBITDA
    6.570 + 1.540 = 8.110 bn → 6.1787; ROE 5426/20471 = 26.51%)."""
    _filer_env(tmp_path, monkeypatch)

    import skills.cvm.valuation.modes.ratios as rmod
    monkeypatch.setattr(
        rmod, "_get_price",
        lambda tk: {"status": "ok", "last_price": 10.0,
                    "date": "2026-11-20", "source": "test"})

    r = rmod.ratios("B3SA3")
    assert r["sources"]["financials"]["status"] == "ok", r["sources"]
    rt = r["ratios"]
    assert rt["market_cap"] == pytest.approx(53.5e9, rel=1e-6)
    assert rt["p_l"] == pytest.approx(9.8601, rel=1e-3)
    assert rt["p_vpa"] == pytest.approx(2.61336, rel=1e-3)
    assert rt["ev_ebitda"] == pytest.approx(6.1787, rel=1e-3)
    assert rt["lpa"] == pytest.approx(1.01421, rel=1e-3)
    # the fallback-register PT aliases ship too (divida_pl etc.)
    assert rt["divida_pl"] == pytest.approx(7_479 / 20_471, rel=1e-3)


# ── 5. The honest diagnosis + the sync/cache fixes behind it ─────────────────

def _diag_env(tmp_path, monkeypatch, *, mode):
    """One of the three failure states: 'sem_contas' (empresa row, zero
    contas), 'individuais' (consolidado=0 only), 'sem_match' (consolidated
    contas nothing matches)."""
    if mode == "sem_contas":
        _filer_env(tmp_path, monkeypatch, with_empresa=True)
        con = sqlite3.connect(str(tmp_path / "cvm" / "dfp.db"))
        con.execute("DELETE FROM contas")
        con.commit()
        con.close()
    elif mode == "individuais":
        _filer_env(tmp_path, monkeypatch, consolidado=0)
    else:  # sem_match — consolidated contas with nothing the stems know
        alien = [("9.9.9", "Whatever Total", 1.0)]
        _filer_env(tmp_path, monkeypatch, rows=alien, with_shares=False)

    import skills.cvm.valuation.modes.ratios as rmod
    monkeypatch.setattr(
        rmod, "_get_price",
        lambda tk: {"status": "ok", "last_price": 10.0,
                    "date": "2026-11-20", "source": "test"})
    return rmod


def test_diagnosis_sem_contas(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="sem_contas")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert note.startswith("Financials unavailable: no data from "
                           "calculations engines")
    assert "SEM contas armazenadas" in note
    assert "sincronização incompleta/interrompida" in note


def test_diagnosis_apenas_individuais(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="individuais")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert "apenas demonstrações individuais" in note


def test_diagnosis_sem_match_lists_the_sample(tmp_path, monkeypatch):
    rmod = _diag_env(tmp_path, monkeypatch, mode="sem_match")
    note = rmod.ratios("B3SA3")["ratios"]["note"]
    assert "nenhuma casou nos motores" in note
    assert "amostra:" in note
    assert "9.9.9 Whatever Total" in note      # the filer's real account


def test_dfp_and_itr_years_are_atomic(tmp_path, monkeypatch):
    """[v1.28.7] The old per-empresa conn.commit() could leave empresas
    WITHOUT contas when a year's parse died mid-flight (the state behind
    the misleading 'resolvida no DFP — sem contas nos motores'). Now
    nothing lands until the year-level commit: a second connection sees
    neither empresas nor contas before it."""
    row = {
        "CNPJ_CIA": "09.346.601/0001-25", "DENOM_CIA": "B3 S.A.",
        "CD_CVM": "1621", "GRUPO_DFP": "DF DEMONSTRAÇÃO DO RESULTADO",
        "CD_CONTA": "3.99.07", "DS_CONTA": "Resultado Líquido Consolidado",
        "VL_CONTA": "5426000000", "ORDEM_EXERC": "ÚLTIMO", "VERSAO": "1",
        "ESCALA_MOEDA": "UNIDADE", "ST_CONTA_FIXA": "S",
        "DT_INI_EXERC": "2024-01-01", "DT_FIM_EXERC": "2024-12-31",
    }
    from data_sources.cvm.dfp.sync_engine import _process_row as dfp_row
    from data_sources.cvm.itr.sync_engine import _process_row as itr_row

    def _run(fn, db):
        con = sqlite3.connect(str(db))
        con.row_factory = sqlite3.Row      # the sync reads row["id"]
        con.executescript(_SCHEMA)
        kwargs = ({"filing_period": {}} if fn is itr_row else {})
        return con, kwargs

    for mod_fn, name in ((dfp_row, "dfp"), (itr_row, "itr")):
        db = tmp_path / f"{name}.db"
        con, extra = _run(mod_fn, db)
        stored = mod_fn(con, dict(row), 2025, {}, {}, set(), **extra)
        con.commit()          # only the YEAR-level commit persists rows
        assert stored == 1
        witness = sqlite3.connect(str(db))
        assert witness.execute("SELECT COUNT(*) FROM empresas") \
            .fetchone()[0] == 1
        assert witness.execute("SELECT COUNT(*) FROM contas") \
            .fetchone()[0] == 1
        witness.close()

        # and WITHOUT the commit: a crash mid-year leaves NOTHING —
        # the atomicity guarantee the diagnosis now leans on.
        con2 = sqlite3.connect(str(db))
        con2.row_factory = sqlite3.Row
        con2.execute("DELETE FROM contas")
        con2.execute("DELETE FROM empresas")
        con2.commit()
        mod_fn(con2, dict(row), 2025, {}, {}, set(), **extra)
        witness2 = sqlite3.connect(str(db))
        assert witness2.execute("SELECT COUNT(*) FROM empresas") \
            .fetchone()[0] == 0, f"{name}: empresas must not persist pre-commit"
        assert witness2.execute("SELECT COUNT(*) FROM contas") \
            .fetchone()[0] == 0, f"{name}: contas must not persist pre-commit"
        witness2.close()
        con2.close()
        con.close()


def test_engine_fingerprint_carries_the_code_generation_tag(
        tmp_path, monkeypatch):
    """[v1.28.7] The engine cache's validity was data-only — a code
    upgrade that changes computed values (the D&A scope) left stale
    values served. Every engine fingerprint now carries the g2| code
    tag, so old untagged rows invalidate exactly once per upgrade."""
    _filer_env(tmp_path, monkeypatch)
    from data_sources import _cache
    assert _cache._ENGINE_GEN == "g2"
    assert _cache._PAYLOAD_GEN == "gen4"
    fp = _cache.get_current_fingerprint("revenue", "B3SA3")
    assert fp is not None and fp.startswith("g2|")
