"""engines/dre/financial_result.py -- TTM (trailing twelve months) Financial Result engine.

Mirrors engines/dre/revenue.py with one change: CVM account code 3.06
(Resultado Financeiro) instead of 3.01 (Receita Liquida). The TTM
derivation algorithm is identical.

NOTE: Financial Result is the NET figure = financial income - financial
expenses. It can be positive (net financial income) or negative (net
financial expense). This engine returns the RAW value from the database
-- callers handle the sign as needed.

For Interest Coverage Ratio, a more granular interest-expense engine would
be needed (the DRE splits Resultado Financeiro into Receitas Financeiras
+ Despesas Financeiras at codes 3.06.01 + 3.06.02). That split is a
ROADMAP item -- this engine returns only the net figure.

DESCRIPTION-SEARCH FALLBACK [v1.28.7]
-------------------------------------
The v1.28.6 note here claimed no fallback was needed ("codigo 3.06
exists uniformly") — WRONG for financial-template filers. Banks,
insurers and B3's own B3SA3 use a DRE template where the financial
result sits at a different 3.xx position with its own label, so the
exact 3.06 query misses and Cobertura de Juros (interest coverage)
went None. This engine now mirrors revenue.py: fast path = exact 3.06;
when that returns nothing, a description search within codigo LIKE
'3.%' with the stems "Resultado Financeiro" / "Resultados Financeiros".

CRITICAL EXCLUSION: "Resultado Financeiro" is a SUBSTRING of the EBIT
line "Resultado ANTES DO Resultado Financeiro e dos Tributos" (3.05) —
without the exclude_stems below the fallback would happily read EBIT
as the financial result. The "Antes do Resultado Financeiro" /
"Antes dos Resultados Financeiros" stems are AND-ed as NOT LIKE so the
EBIT line can never match.

TTM ALGORITHM
-------------
For a date D, find the most recent ITR period (data_fim_exerc <= D):

  TTM = DFP_prior_year - ITR_prior_year_same_period + ITR_current_period

Example for D = 2024-08-15 (most recent ITR = Q2 2024, data_fim = 2024-06-30):
  ITR 2024 Q2 (meses=6) = cumulative H1 2024 financial result
  ITR 2023 Q2 (meses=6) = cumulative H1 2023 financial result
  DFP 2023 (meses=12)   = full year 2023 financial result
  TTM = DFP_2023 - ITR_2023_H1 + ITR_2024_H1 = 12 months ending 2024-06-30

DATA RANGE
----------
DFP: 2010-present (annual, meses=12)
ITR: 2011-present (quarterly cumulative, meses=3/6/9)
TTM financial result computable from: ~2012 onwards (need 2 years of ITR)

Standalone module: importable by historical skill + future backtest skill.

Usage:
    from skills.cvm.calculations.engines.dre.financial_result import financial_result_at
    r = financial_result_at("PETR4", "2024-06-30")  # -> -5e9 (net expense)
"""

from __future__ import annotations

from core.br_validator import parse_escala, moeda_is_brl
from data_sources.cvm._db import connect_dfp, connect_itr
from data_sources.cvm._bridge import resolve_company
from skills._base import engine_cached  # [v1.8 F7]
from skills.cvm.calculations.engines._desc_match import desc_flows


# CVM account code for Resultado Financeiro (Financial Result = financial
# income - financial expenses, net figure).
RESULTADO_FINANCEIRO_CODE = "3.06"

# [v1.28.7] Description-search fallback stems (financial-template filers:
# banks/insurers/B3SA3 whose DRE carries Resultado Financeiro at a
# different 3.xx position). Accented — desc_flows adds the unaccented
# twins.
_FINRES_DESC_STEMS = (
    "Resultado Financeiro",
    "Resultados Financeiros",
)

# CRITICAL exclusions: "Resultado Financeiro" is a substring of the EBIT
# line "Resultado Antes do Resultado Financeiro e dos Tributos" (3.05) —
# those lines must NEVER be read as the financial result.
_FINRES_EXCLUDE_STEMS = (
    "Antes do Resultado Financeiro",
    "Antes dos Resultados Financeiros",
)


@engine_cached
def _get_dfp_financial_result(company: str) -> dict[str, dict]:
    """Get all annual financial result from DFP (codigo 3.06, meses=12).

    Falls back to a description-based search within the DRE (codigo LIKE
    '3.%', stems + exclusions — see _FINRES_DESC_STEMS) if the exact 3.06
    code returns nothing: financial-template filers (banks/insurers/B3SA3)
    shift the financial result to a different 3.xx position.

    Returns: {"2024": {"value": -5e9, "date": "2024-12-31"}, ...}
    Values are in BRL (escala applied). Sign preserved (net: + income, - expense).
    """
    result = _get_dfp_financial_result_by_code(company, RESULTADO_FINANCEIRO_CODE)
    if result:
        return result
    return _get_dfp_financial_result_by_desc(company)


@engine_cached
def _get_dfp_financial_result_by_code(company: str, code: str) -> dict[str, dict]:
    """Fast path: exact codigo match (3.06). Returns {} if nothing found."""
    conn = connect_dfp(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.moeda, c.data_fim_exerc, e.ano
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo = '{code}'
                 AND c.meses = 12
               ORDER BY e.ano DESC""",
            empresa_ids,
        ).fetchall()

        result = {}
        for r in rows:
            # [v2.2.1.16] ITEM 5 (dados) — the MOEDA guard: a non-REAL row
            # is DROPPED (no local FX source exists — a foreign amount
            # must never enter the engine's TTM/snapshot math as BRL;
            # the metric reads None → "—" downstream).
            if not moeda_is_brl(r["moeda"]):
                continue
            escala = parse_escala(r["escala"])
            valor = float(r["valor"] or 0) * escala
            result[str(r["ano"])] = {
                "value": valor,
                "date": r["data_fim_exerc"],
            }
        return result
    finally:
        conn.close()


@engine_cached
def _get_dfp_financial_result_by_desc(company: str) -> dict[str, dict]:
    """Fallback: search DRE (codigo LIKE '3.%') by financial-result stems.

    [v1.28.7] Used when the exact 3.06 code doesn't match (financial-
    template filers). The _FINRES_EXCLUDE_STEMS keep the EBIT line
    ("Resultado ANTES DO Resultado Financeiro e dos Tributos") out.
    """
    conn = connect_dfp(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        return desc_flows(conn, empresa_ids, "3.", _FINRES_DESC_STEMS, (12,),
                          per="year", exclude_stems=_FINRES_EXCLUDE_STEMS)
    finally:
        conn.close()


@engine_cached
def _get_itr_financial_result(company: str) -> dict[str, dict]:
    """Get all quarterly cumulative financial result from ITR (codigo 3.06, meses 3/6/9).

    Falls back to a description-based search within the DRE (codigo LIKE
    '3.%', same stems + exclusions as the DFP fallback) if the exact 3.06
    code returns nothing.

    Returns: {"2024-06-30": {"value": -2.5e9, "meses": 6, "year": 2024}, ...}
    Values are in BRL (escala applied). Cumulative (Jan -> period end).
    Sign preserved (net: + income, - expense).
    """
    result = _get_itr_financial_result_by_code(company, RESULTADO_FINANCEIRO_CODE)
    if result:
        return result
    return _get_itr_financial_result_by_desc(company)


@engine_cached
def _get_itr_financial_result_by_code(company: str, code: str) -> dict[str, dict]:
    """Fast path: exact codigo match (3.06). Returns {} if nothing found."""
    conn = connect_itr(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.moeda, c.data_fim_exerc, c.meses, e.ano
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo = '{code}'
                 AND c.meses IN (3, 6, 9)
               ORDER BY e.ano DESC, c.data_fim_exerc DESC""",
            empresa_ids,
        ).fetchall()

        result = {}
        for r in rows:
            # [v2.2.1.16] ITEM 5 (dados) — the MOEDA guard: a non-REAL row
            # is DROPPED (no local FX source exists — a foreign amount
            # must never enter the engine's TTM/snapshot math as BRL;
            # the metric reads None → "—" downstream).
            if not moeda_is_brl(r["moeda"]):
                continue
            escala = parse_escala(r["escala"])
            valor = float(r["valor"] or 0) * escala
            result[r["data_fim_exerc"]] = {
                "value": valor,
                "meses": r["meses"],
                "year": r["ano"],
            }
        return result
    finally:
        conn.close()


@engine_cached
def _get_itr_financial_result_by_desc(company: str) -> dict[str, dict]:
    """Fallback: search DRE (codigo LIKE '3.%') by financial-result stems."""
    conn = connect_itr(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        return desc_flows(conn, empresa_ids, "3.", _FINRES_DESC_STEMS, (3, 6, 9),
                          per="date", exclude_stems=_FINRES_EXCLUDE_STEMS)
    finally:
        conn.close()


@engine_cached
def financial_result_at(company: str, date: str) -> float | None:
    """Get trailing twelve months financial result ending at or before date.

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        TTM financial result in BRL (net: + income, - expense; sign
        preserved from DRE), or None if data not available.
    """
    dfp = _get_dfp_financial_result(company)
    itr = _get_itr_financial_result(company)

    if not itr and not dfp:
        return None

    # Find the most recent ITR period <= date
    itr_dates = sorted([d for d in itr.keys() if d <= date], reverse=True)
    if not itr_dates:
        # No ITR data before this date -- try DFP annual
        dfp_years = sorted([y for y in dfp.keys() if dfp[y]["date"] <= date], reverse=True)
        if dfp_years:
            return dfp[dfp_years[0]]["value"]
        return None

    current_itr_date = itr_dates[0]
    current = itr[current_itr_date]
    current_meses = current["meses"]
    current_year = current["year"]

    # Find same period (same meses) from prior year
    prior_year = current_year - 1
    prior_itr_date = None
    for d, v in itr.items():
        if v["year"] == prior_year and v["meses"] == current_meses:
            prior_itr_date = d
            break

    # Get DFP for prior year
    prior_dfp = dfp.get(str(prior_year))

    if prior_itr_date and prior_dfp:
        # TTM = DFP_prior_year - ITR_prior_year_same_period + ITR_current_period
        ttm = prior_dfp["value"] - itr[prior_itr_date]["value"] + current["value"]
        return ttm
    elif prior_dfp and not prior_itr_date:
        # No ITR for prior year same period -- use DFP directly as approximation
        return prior_dfp["value"]
    elif current and not prior_dfp:
        # No DFP for prior year -- can't derive TTM
        return None
    else:
        return None


@engine_cached
def financial_result_periods(company: str) -> list[dict]:
    """Get all TTM financial result periods for a company.

    Returns a list of {"date": period_end_date, "ttm_financial_result": value}
    sorted oldest-first. Each entry represents a point where TTM financial
    result changed (new ITR/DFP filed).

    Useful for building step-function financial-result overlays on price charts.
    """
    dfp = _get_dfp_financial_result(company)
    itr = _get_itr_financial_result(company)

    if not itr and not dfp:
        return []

    # Build all ITR periods sorted oldest-first
    all_itr_dates = sorted(itr.keys())
    periods = []

    for itr_date in all_itr_dates:
        ttm = financial_result_at(company, itr_date)
        if ttm is not None:
            periods.append({"date": itr_date, "ttm_financial_result": ttm})

    # Also add DFP-only periods (for years before ITR data)
    for year, data in sorted(dfp.items()):
        if data["date"] < all_itr_dates[0] if all_itr_dates else True:
            periods.append({"date": data["date"], "ttm_financial_result": data["value"]})

    # Sort and deduplicate by date
    periods.sort(key=lambda p: p["date"])
    seen = set()
    result = []
    for p in periods:
        if p["date"] not in seen:
            result.append(p)
            seen.add(p["date"])

    return result


# -- Register with the engine registry ---------------------------------------

from skills.cvm.calculations._registry import EngineSpec, register_engine  # noqa: E402
register_engine(EngineSpec(
    name="financial_result",
    quantity="ttm_financial_result",
    at_fn=financial_result_at,
    periods_fn=financial_result_periods,
    source="DFP (annual) + ITR (quarterly cumulative) DRE 3.06 -- Resultado Financeiro TTM (with description-search fallback for financial-template filers)",
    category="dre",
))
