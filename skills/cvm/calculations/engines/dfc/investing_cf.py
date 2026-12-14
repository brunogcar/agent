"""engines/dfc/investing_cf.py -- TTM (trailing twelve months) investing cash flow engine.

Mirrors engines/dre/revenue.py with one change: CVM account code 6.02
(Fluxo de Caixa de Investimento / FCI) instead of 3.01 (Receita Liquida).
The TTM derivation algorithm is identical.

FCI lives in the DFC (Demonstração do Fluxo de Caixa) statement group,
but the SQL filters by `codigo` directly (same as revenue/ebit), which
works across all statement groups. No `grupo` filter needed.

TTM ALGORITHM
-------------
For a date D, find the most recent ITR period (data_fim_exerc <= D):

  TTM = DFP_prior_year - ITR_prior_year_same_period + ITR_current_period

Example for D = 2024-08-15 (most recent ITR = Q2 2024, data_fim = 2024-06-30):
  ITR 2024 Q2 (meses=6) = cumulative H1 2024 FCI
  ITR 2023 Q2 (meses=6) = cumulative H1 2023 FCI
  DFP 2023 (meses=12)   = full year 2023 FCI
  TTM = DFP_2023 - ITR_2023_H1 + ITR_2024_H1 = 12 months ending 2024-06-30

DATA RANGE
----------
DFP: 2010-present (annual, meses=12)
ITR: 2011-present (quarterly cumulative, meses=3/6/9)
TTM FCI computable from: ~2012 onwards (need 2 years of ITR)

FCI values are typically NEGATIVE (cash spent on investments / capex).
This is normal: a healthy company invests in capex, acquisitions, etc.,
which are cash OUTFLOWS in the investing section of the DFC.

Standalone module: importable by historical skill + future backtest skill.

Usage:
    from skills.cvm.calculations.engines.dfc.investing_cf import investing_cf_at
    r = investing_cf_at("PETR4", "2024-06-30")  # -> -80000000000.0
"""

from __future__ import annotations

from core.br_validator import parse_escala, moeda_is_brl
from data_sources.cvm._db import connect_dfp, connect_itr
from data_sources.cvm._bridge import resolve_company
from skills._base import engine_cached  # [v1.8 F7]
from skills.cvm.calculations.engines._desc_match import desc_snapshots


# CVM account code for FCI (Fluxo de Caixa de Investimento)
FCI_CODE = "6.02"

# [v1.28.6 fix 1] Description fallback stems (financial-template
# filers) — accent-tolerant via desc_snapshots().
_FCI_DESC_STEMS = ("Caixa Líquido Atividades de Investimento",
                    "Caixa Líquido das Atividades de Investimento",
                    "Fluxo de Caixa das Atividades de Investimento")


@engine_cached
def _get_dfp_investing_cf(company: str) -> dict[str, dict]:
    """Get all annual FCI from DFP (codigo 6.02, meses=12).

    Returns: {"2024": {"value": -80e9, "date": "2024-12-31"}, ...}
    Values are in BRL (escala applied). Typically negative (cash outflow).
    """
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
                 AND c.codigo = '{FCI_CODE}'
                 AND c.meses = 12
               ORDER BY e.ano DESC""",
            empresa_ids,
        ).fetchall()

        # [v1.28.6 fix 1] Financial-template fallback (accent-tolerant).
        if not rows:
            rows = desc_snapshots(conn, empresa_ids, "6.",
                                  _FCI_DESC_STEMS, (12,))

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
def _get_itr_investing_cf(company: str) -> dict[str, dict]:
    """Get all quarterly cumulative FCI from ITR (codigo 6.02, meses 3/6/9).

    Returns: {"2024-06-30": {"value": -40e9, "meses": 6, "year": 2024}, ...}
    Values are in BRL (escala applied). Cumulative (Jan->period end).
    Typically negative (cash outflow).
    """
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
                 AND c.codigo = '{FCI_CODE}'
                 AND c.meses IN (3, 6, 9)
               ORDER BY e.ano DESC, c.data_fim_exerc DESC""",
            empresa_ids,
        ).fetchall()

        # [v1.28.6 fix 1] Financial-template fallback (accent-tolerant).
        if not rows:
            rows = desc_snapshots(conn, empresa_ids, "6.",
                                  _FCI_DESC_STEMS, (3, 6, 9))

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
def investing_cf_at_period(company: str, date: str) -> tuple[float | None, str | None]:
    """[v2.2.0.2] openai F8 — the ALIGNED twin of investing_cf_at: returns
    (value, resolved_period_end). The value is identical; the second
    element names the period the number actually ends at (the ITR
    period-end, or the DFP year's date), so the FCF family can refuse
    to sum two components that resolved to DIFFERENT periods (one
    side's data gap used to blend Q2 with Q1 silently).

    Get trailing twelve months FCI ending at or before date.

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        (TTM FCI in BRL (typically negative), or None if data not available.
    """
    dfp = _get_dfp_investing_cf(company)
    itr = _get_itr_investing_cf(company)

    if not itr and not dfp:
        return None, None

    # Find the most recent ITR period <= date
    itr_dates = sorted([d for d in itr.keys() if d <= date], reverse=True)
    if not itr_dates:
        # No ITR data before this date -- try DFP annual
        dfp_years = sorted([y for y in dfp.keys() if dfp[y]["date"] <= date], reverse=True)
        if dfp_years:
            return dfp[dfp_years[0]]["value"], dfp[dfp_years[0]]["date"]
        return None, None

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
        return ttm, current_itr_date
    elif prior_dfp and not prior_itr_date:
        # No ITR for prior year same period -- use DFP directly as approximation
        return prior_dfp["value"], prior_dfp["date"]
    elif current and not prior_dfp:
        # No DFP for prior year -- can't derive TTM
        return None, None
    else:
        return None, None


@engine_cached
def investing_cf_at(company: str, date: str) -> float | None:
    """Get trailing twelve months FCI ending at or before date.

    [v2.2.0.2] A thin wrapper over investing_cf_at_period (the value alone —
    the historical public contract; the resolved period rides the
    _period twin for the alignment-aware FCF family).

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        TTM FCI in BRL (typically negative), or None if data not available.
    """
    return investing_cf_at_period(company, date)[0]


@engine_cached
def investing_cf_periods(company: str) -> list[dict]:
    """Get all TTM FCI periods for a company.

    Returns a list of {"date": period_end_date, "ttm_fci": value} sorted oldest-first.
    Each entry represents a point where TTM FCI changed (new ITR/DFP filed).

    Useful for building step-function FCI overlays on price charts.
    """
    dfp = _get_dfp_investing_cf(company)
    itr = _get_itr_investing_cf(company)

    if not itr and not dfp:
        return []

    # Build all ITR periods sorted oldest-first
    all_itr_dates = sorted(itr.keys())
    periods = []

    for itr_date in all_itr_dates:
        ttm = investing_cf_at(company, itr_date)
        if ttm is not None:
            periods.append({"date": itr_date, "ttm_fci": ttm})

    # Also add DFP-only periods (for years before ITR data)
    for year, data in sorted(dfp.items()):
        if data["date"] < all_itr_dates[0] if all_itr_dates else True:
            periods.append({"date": data["date"], "ttm_fci": data["value"]})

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
    name="investing_cf",
    quantity="ttm_fci",
    at_fn=investing_cf_at,
    periods_fn=investing_cf_periods,
    source="DFP (annual) + ITR (quarterly cumulative) DFC 6.02 -- FCI TTM",
    category="dfc",
))
