"""engines/bpa/current_assets.py — Ativo Circulante (current assets) snapshot engine.

Gets consolidated Ativo Circulante (Current Assets) at any historical date
from DFP + ITR.

Current Assets is a SNAPSHOT (point-in-time balance), not a flow. So this
engine is simpler than earnings.py — no TTM derivation. We just find the
most recent BPA snapshot with data_fim_exerc <= date.

DATA SOURCE
-----------
DFP BPA (Balanço Patrimonial Ativo), codigo 1.01 = "Ativo Circulante"
  - Annual snapshot at Dec 31 (meses=12)
ITR BPA, same codigo 1.01
  - Quarterly snapshot at Mar/Jun/Sep 30 (meses=3/6/9)

Together: ~4 snapshots per year. Between snapshots, current assets are constant.

DATA RANGE
----------
DFP: 2010-present (annual)
ITR: 2011-present (quarterly)
Current assets snapshots computable from: 2010 onwards.

NOTE: codigo 1.01 is Ativo Circulante (current assets), NOT Ativo Total
(total assets, code "1"). The `total_assets` engine (codigo 1) is used by
ROA / Asset Turnover for the actual total assets figure.

Standalone module: importable by historical skill + future backtest skill.

Usage:
    from skills.cvm.calculations.engines.bpa.current_assets import current_assets_at, current_assets_periods
    v = current_assets_at("PETR4", "2024-06-30")        # → 380e9 (BRL)
    ps = current_assets_periods("PETR4")                # → [{date, current_assets}, ...]
"""

from __future__ import annotations

from core.br_validator import parse_escala, moeda_is_brl
from data_sources.cvm._db import connect_dfp, connect_itr
from data_sources.cvm._bridge import resolve_company
from skills._base import engine_cached  # [v1.8 F7]
from skills.cvm.calculations.engines._desc_match import desc_matches


# CVM account code for Ativo Circulante Consolidado (BPA group)
ATIVO_CIRCULANTE_CODE = "1.01"


@engine_cached
def _get_dfp_current_assets(company: str) -> dict[str, dict]:
    """Get all annual current assets snapshots from DFP (codigo 1.01, meses=12, BPA).

    Returns: {"2024-12-31": {"value": 380e9, "year": 2024}, ...}
    Values are in BRL (escala applied).
    """
    conn = connect_dfp(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.moeda, c.descricao, c.data_fim_exerc, e.ano
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo = '{ATIVO_CIRCULANTE_CODE}'
                 AND c.meses = 12
               ORDER BY e.ano DESC""",
            empresa_ids,
        ).fetchall()

        result = {}
        for r in rows:
            # [v2.1.3 · openai 3] THE TAXONOMY GUARD — the newer CVM BPA
            # chart reuses 1.01 for "Caixa e Equivalentes" (and 1.02 for
            # "Aplicações Financeiras"): a bare-code read would hand the
            # liquidity metrics a CASH balance as "current assets". A row
            # whose descricao names another account is DROPPED (fail
            # closed — unavailable beats wrong); a desc-less row keeps
            # the legacy read.
            if r["descricao"] and not desc_matches(
                    r["descricao"], "Ativo Circulante"):
                continue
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
                "year": r["ano"],
            }
        return result
    finally:
        conn.close()


@engine_cached
def _get_itr_current_assets(company: str) -> dict[str, dict]:
    """Get all quarterly current assets snapshots from ITR (codigo 1.01, meses 3/6/9, BPA).

    Returns: {"2024-06-30": {"value": 375e9, "meses": 6, "year": 2024}, ...}
    Values are in BRL (escala applied).
    """
    conn = connect_itr(read_only=True)
    try:
        empresa_ids, _ = resolve_company(conn, company)
        if not empresa_ids:
            return {}
        emp_ph = ",".join("?" * len(empresa_ids))
        rows = conn.execute(
            f"""SELECT c.valor, c.escala, c.moeda, c.descricao,
                      c.data_fim_exerc, c.meses, e.ano
               FROM contas c JOIN empresas e ON c.id_empresa = e.id
               WHERE c.id_empresa IN ({emp_ph})
                 AND c.consolidado = 1
                 AND c.codigo = '{ATIVO_CIRCULANTE_CODE}'
                 AND c.meses IN (3, 6, 9)
               ORDER BY e.ano DESC, c.data_fim_exerc DESC""",
            empresa_ids,
        ).fetchall()

        result = {}
        for r in rows:
            # [v2.1.3 · openai 3] the taxonomy guard (same as the DFP
            # twin — see _get_dfp_current_assets).
            if r["descricao"] and not desc_matches(
                    r["descricao"], "Ativo Circulante"):
                continue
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
def current_assets_at(company: str, date: str) -> float | None:
    """Get Ativo Circulante closest to date (most recent snapshot <= date).

    Current assets is a point-in-time balance, so we just find the most
    recent BPA snapshot at or before the requested date. No TTM derivation
    needed.

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        Current assets in BRL, or None if no snapshot available at or before date.
    """
    dfp = _get_dfp_current_assets(company)
    itr = _get_itr_current_assets(company)

    # Merge all snapshots (DFP + ITR), find most recent <= date
    all_dates = sorted(
        [d for d in dfp.keys() if d <= date] + [d for d in itr.keys() if d <= date],
        reverse=True,
    )
    if not all_dates:
        return None

    latest = all_dates[0]
    if latest in itr:
        return itr[latest]["value"]
    return dfp[latest]["value"]


@engine_cached
def current_assets_periods(company: str) -> list[dict]:
    """Get all current assets snapshot periods for a company.

    Returns: [{"date": "2024-06-30", "current_assets": 375e9}, ...]
    Sorted oldest-first. Each entry is a point where current assets changed
    (new BPA snapshot filed). Deduplicated by date.

    Useful for building step-function current assets overlays on price charts.
    """
    dfp = _get_dfp_current_assets(company)
    itr = _get_itr_current_assets(company)

    # Merge and dedupe by date (ITR takes precedence if same date — same value anyway)
    by_date: dict[str, float] = {}
    for d, v in dfp.items():
        by_date[d] = v["value"]
    for d, v in itr.items():
        by_date[d] = v["value"]

    return [{"date": d, "current_assets": by_date[d]} for d in sorted(by_date.keys())]


# ── Register with the engine registry ────────────────────────────────────────

from skills.cvm.calculations._registry import EngineSpec, register_engine  # noqa: E402

register_engine(EngineSpec(
    name="current_assets",
    quantity="current_assets",
    at_fn=current_assets_at,
    periods_fn=current_assets_periods,
    source="DFP + ITR BPA codigo 1.01 (Ativo Circulante snapshot)",
    category="bpa",
))
