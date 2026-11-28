"""engines/dre/revenue.py -- TTM (trailing twelve months) net revenue engine.

Mirrors engines/dre/earnings.py with one change: CVM account code 3.01
(Receita Liquida) instead of 3.11 (Lucro Liquido). The TTM derivation
algorithm is identical.

DESCRIPTION-SEARCH FALLBACK
---------------------------
For commercial/industrial filers, codigo 3.01 is "Receita de Venda de Bens
e/ou Serviços" (net revenue). For financial-sector filers (banks/insurers),
however, the DRE uses a different template that does NOT have codigo 3.01 --
instead, the top revenue line is "Receitas de Intermediação Financeira"
(codigo 3.* with a different position). The reference implementation
(rapinav2) handles this with a wildcard + mandatory description match:
codigo '3.*' + descricao 'Receita Liquida' (or 'Receitas de Intermediação
Financeira' for banks).  We mirror that approach as a FALLBACK: the fast
path tries the exact 3.01 code (works for the vast majority of filers and
is O(1) on the codigo index), and only if that returns nothing do we fall
back to the description search within the 3.* DRE range.

TTM ALGORITHM
-------------
For a date D, find the most recent ITR period (data_fim_exerc <= D):

  TTM = DFP_prior_year - ITR_prior_year_same_period + ITR_current_period

Example for D = 2024-08-15 (most recent ITR = Q2 2024, data_fim = 2024-06-30):
  ITR 2024 Q2 (meses=6) = cumulative H1 2024 revenue
  ITR 2023 Q2 (meses=6) = cumulative H1 2023 revenue
  DFP 2023 (meses=12)   = full year 2023 revenue
  TTM = DFP_2023 - ITR_2023_H1 + ITR_2024_H1 = 12 months ending 2024-06-30

DATA RANGE
----------
DFP: 2010-present (annual, meses=12)
ITR: 2011-present (quarterly cumulative, meses=3/6/9)
TTM revenue computable from: ~2012 onwards (need 2 years of ITR)

Standalone module: importable by historical skill + future backtest skill.

Usage:
    from skills.cvm.calculations.engines.dre.revenue import revenue_at
    r = revenue_at("PETR4", "2024-06-30")  # -> 280000000000.0
"""

from __future__ import annotations

from core.br_validator import parse_escala
from data_sources.cvm._db import connect_dfp, connect_itr
from data_sources.cvm._bridge import resolve_company
from skills._base import engine_cached  # [v1.8 F7]
from skills.cvm.calculations.engines._desc_match import desc_like_clause


# CVM account code for net revenue (Receita Liquida). Standard position in
# the DRE for commercial/industrial filers. Banks/insurers use a different
# DRE template (their top-line revenue is "Receitas de Intermediação
# Financeira"), so we fall back to a description-based search within the
# 3.* DRE range when 3.01 returns nothing.
RECEITA_LIQUIDA_CODE = "3.01"

# Description stems used for the fallback search.  We match on partial
# stems (not the full string) so minor wording variations across filers
# are caught.  Banks use "Receitas de Intermediação Financeira" instead
# of "Receita Liquida".
_RECEITA_DESC_STEMS = (
    # [v1.28.6 fix 1] Stems ACCENTED (the real CVM spelling) —
    # desc_like_clause() adds the unaccented twins. The old
    # unaccented-only stems never matched (SQLite LIKE is
    # accent-sensitive), making the fallback dead code.
    "Receita Líquida",
    "Receitas de Intermediação Financeira",
    "Receita de Intermediação Financeira",
    "Receita Operacional Líquida",
    "Receitas Operacionais Líquidas",
)


@engine_cached
def _get_dfp_revenue(company: str) -> dict[str, dict]:
    """Get all annual net revenue from DFP (codigo 3.01, meses=12).

    Falls back to a description-based search within the DRE (codigo LIKE '3.%')
    if the exact 3.01 code returns nothing -- handles banks/insurers whose
    DRE structure uses "Receitas de Intermediação Financeira" instead of
    "Receita Liquida".

    Returns: {"2024": {"value": 280e9, "date": "2024-12-31"}, ...}
    Values are in BRL (escala applied).
    """
    result = _get_dfp_revenue_by_code(company, RECEITA_LIQUIDA_CODE)
    if result:
        return result
    # Fallback: description search within DRE (3.*) for banks/insurers where
    # 3.01 doesn't land on the revenue line.
    return _get_dfp_revenue_by_desc(company)


@engine_cached
def _get_dfp_revenue_by_code(company: str, code: str) -> dict[str, dict]:
    """Fast path: exact codigo match (3.01). Returns {} if nothing found."""
    conn = connect_dfp(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.data_fim_exerc, e.ano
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
def _get_dfp_revenue_by_desc(company: str) -> dict[str, dict]:
    """Fallback: search DRE (codigo LIKE '3.%') by revenue description stems.

    Used when the exact 3.01 code doesn't match (banks/insurers, non-standard
    DRE filers). Mirrors rapinav2's wildcard + description-match approach.
    """
    conn = connect_dfp(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        # [v1.28.6 fix 1] Accent-tolerant, parameterized clause (the old
        # unaccented stems never matched the accented CVM descriptions).
        desc_clause, desc_params = desc_like_clause(_RECEITA_DESC_STEMS)
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.data_fim_exerc, e.ano, c.descricao
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo LIKE '3.%'
                 AND {desc_clause}
                 AND c.meses = 12
               ORDER BY e.ano DESC""",
            empresa_ids + desc_params,
        ).fetchall()

        # If multiple rows match per year (shouldn't happen, but defensive),
        # take the first (most recent descricao match).
        result = {}
        for r in rows:
            ano = str(r["ano"])
            if ano in result:
                continue
            escala = parse_escala(r["escala"])
            valor = float(r["valor"] or 0) * escala
            result[ano] = {
                "value": valor,
                "date": r["data_fim_exerc"],
            }
        return result
    finally:
        conn.close()


@engine_cached
def _get_itr_revenue(company: str) -> dict[str, dict]:
    """Get all quarterly cumulative net revenue from ITR (codigo 3.01, meses 3/6/9).

    Falls back to a description-based search within the DRE (codigo LIKE '3.%')
    if the exact 3.01 code returns nothing -- mirrors the DFP fallback.

    Returns: {"2024-06-30": {"value": 140e9, "meses": 6, "year": 2024}, ...}
    Values are in BRL (escala applied). Cumulative (Jan->period end).
    """
    result = _get_itr_revenue_by_code(company, RECEITA_LIQUIDA_CODE)
    if result:
        return result
    return _get_itr_revenue_by_desc(company)


@engine_cached
def _get_itr_revenue_by_code(company: str, code: str) -> dict[str, dict]:
    """Fast path: exact codigo match (3.01). Returns {} if nothing found."""
    conn = connect_itr(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.data_fim_exerc, c.meses, e.ano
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
def _get_itr_revenue_by_desc(company: str) -> dict[str, dict]:
    """Fallback: search DRE (codigo LIKE '3.%') by revenue description stems."""
    conn = connect_itr(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        # [v1.28.6 fix 1] Accent-tolerant, parameterized clause (the old
        # unaccented stems never matched the accented CVM descriptions).
        desc_clause, desc_params = desc_like_clause(_RECEITA_DESC_STEMS)
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.data_fim_exerc, c.meses, e.ano, c.descricao
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo LIKE '3.%'
                 AND {desc_clause}
                 AND c.meses IN (3, 6, 9)
               ORDER BY e.ano DESC, c.data_fim_exerc DESC""",
            empresa_ids + desc_params,
        ).fetchall()

        # If multiple rows match per period (shouldn't happen), take the first.
        result = {}
        for r in rows:
            date = r["data_fim_exerc"]
            if date in result:
                continue
            escala = parse_escala(r["escala"])
            valor = float(r["valor"] or 0) * escala
            result[date] = {
                "value": valor,
                "meses": r["meses"],
                "year": r["ano"],
            }
        return result
    finally:
        conn.close()


@engine_cached
def revenue_at(company: str, date: str) -> float | None:
    """Get trailing twelve months net revenue ending at or before date.

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        TTM net revenue in BRL, or None if data not available.
    """
    dfp = _get_dfp_revenue(company)
    itr = _get_itr_revenue(company)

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
def revenue_periods(company: str) -> list[dict]:
    """Get all TTM revenue periods for a company.

    Returns a list of {"date": period_end_date, "ttm_rev": value} sorted oldest-first.
    Each entry represents a point where TTM revenue changed (new ITR/DFP filed).

    Useful for building step-function revenue overlays on price charts.
    """
    dfp = _get_dfp_revenue(company)
    itr = _get_itr_revenue(company)

    if not itr and not dfp:
        return []

    # Build all ITR periods sorted oldest-first
    all_itr_dates = sorted(itr.keys())
    periods = []

    for itr_date in all_itr_dates:
        ttm = revenue_at(company, itr_date)
        if ttm is not None:
            periods.append({"date": itr_date, "ttm_rev": ttm})

    # [new commit] Include ALL DFP annual dates, not just those before the
    # first ITR. Brazilian companies file ITR for Q1/Q2/Q3 but DFP for the
    # full year (Q4) — they don't file ITR Q4. So recent DFP annual dates
    # (e.g., 2025-12-31) were missing from the periods list, causing 3M
    # growth to return None (prior period not found in the 90-day window).
    # The dedup step below handles overlaps (ITR Q4 = DFP annual for same year).
    for year, data in sorted(dfp.items()):
        periods.append({"date": data["date"], "ttm_rev": data["value"]})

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
    name="revenue",
    quantity="ttm_rev",
    at_fn=revenue_at,
    periods_fn=revenue_periods,
    source="DFP (annual) + ITR (quarterly cumulative) DRE 3.01 -- Receita Liquida TTM (with description-search fallback for non-standard filers)",
    category="dre",
))
