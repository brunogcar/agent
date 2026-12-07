"""data_sources/cvm/vlmo/query_engine.py -- Query insider trading movements.

Query modes:
  query(company=...)     -- recent insider transactions for a company
  query(company=..., by_role=True) -- grouped by role (director, officer, etc.)
  query(company=..., summary=True) -- net buy/sell summary per month
"""

from __future__ import annotations

from typing import Any

from data_sources.cvm._db import cnpj_digits
from data_sources.cvm._bridge import _resolve_via_bridge, _auto_sync_bridge
from data_sources.cvm._db import connect_vlmo


def query(
    company: str = "",
    limit: int = 50,
    by_role: bool = False,
    by_tipo: bool = False,
    by_ativo: bool = False,
    summary: bool = False,
    **kwargs,
) -> dict:
    """Query insider trading movements for a company.

    Args:
        company: Ticker, name fragment, or CNPJ. Required.
        limit: Max results. Default: 50.
        by_role: If True, group results by role (Tipo_Cargo).
        by_tipo: If True, group results by movement type
            (Tipo_Movimentacao — the [v1.26.1] Por Tipo subtab).
        by_ativo: If True, group results by asset class
            (Tipo_Ativo — the [v1.28.6] Por Ativo subtab).
        summary: If True, return net buy/sell summary per month.

    Returns:
        Dict with insider trading movements.
    """
    if not company:
        return {"status": "error", "error": "company is required"}

    try:
        conn = connect_vlmo(read_only=True)
    except FileNotFoundError as e:
        return {"status": "not_synced", "error": str(e)}

    try:
        # Resolve company -> CNPJ
        cnpj = _resolve_company_cnpj(conn, company)
        if not cnpj:
            return {"status": "not_found",
                    "error": f"Company '{company}' not found in VLMO database"}

        if summary:
            return _query_summary(conn, cnpj, company)
        elif by_tipo:
            return _query_by_tipo(conn, cnpj, company, limit)
        elif by_ativo:
            return _query_by_ativo(conn, cnpj, company, limit)
        elif by_role:
            return _query_by_role(conn, cnpj, company, limit)
        else:
            return _query_history(conn, cnpj, company, limit)
    finally:
        conn.close()


def _resolve_company_cnpj(conn, company: str) -> str | None:
    """Resolve company to CNPJ — try bridge first, then direct lookup."""
    # Try bridge (ticker -> CNPJ)
    if company.replace(".", "").replace("/", "").replace("-", "").isdigit():
        # It's a CNPJ
        return cnpj_digits(company)

    cnpj, _ = _resolve_via_bridge(company)
    if not cnpj:
        _auto_sync_bridge(company)
        cnpj, _ = _resolve_via_bridge(company)
    if cnpj:
        return cnpj

    # Try name fragment search in VLMO documents
    rows = conn.execute(
        "SELECT DISTINCT CNPJ_Companhia FROM vlmo_movements "
        "WHERE Nome_Companhia LIKE ? LIMIT 1",
        (f"%{company.upper()}%",),
    ).fetchall()
    if rows:
        return rows[0]["CNPJ_Companhia"]

    return None


def _query_history(conn, cnpj: str, company: str, limit: int) -> dict:
    """Recent insider transactions, newest-first.

    [v2.1.12] THE DISCLOSURE-LAG READ (the v2.1.12 Governança round —
    openai 1.4 + mistral + deepseek): ``vlmo_documents.Data_Entrega``
    joins each movement on (CNPJ_Companhia + Data_Referencia + Versao),
    MIN(Data_Entrega) among the matching docs — the market reacts to
    the DELIVERY, not the movement date, and a reapresentação is not
    the reaction day (the earliest delivery wins). The join is a LEFT
    JOIN built defensively: a vlmo.db synced before the documents table
    (or a documents file the zip didn't carry) degrades to
    Data_Entrega = NULL and the callers disclose the honest "—".
    """
    # Normalize CNPJ for comparison (VLMO may have formatted CNPJs)
    select_sql = """SELECT m.Data_Movimentacao, m.Tipo_Cargo, m.Empresa,
                         m.Tipo_Movimentacao, m.Tipo_Ativo, m.Quantidade,
                         m.Preco_Unitario, m.Volume,
                         m.Descricao_Movimentacao, m.Intermediario,
                         m.Tipo_Operacao, m.Caracteristica_Valor_Mobiliario,
                         m.Data_Referencia"""
    where_sql = """
            WHERE REPLACE(REPLACE(REPLACE(m.CNPJ_Companhia, '.', ''), '/', ''), '-', '') = ?
            AND NOT EXISTS (
                    SELECT 1 FROM vlmo_movements m2
                    WHERE REPLACE(REPLACE(REPLACE(m2.CNPJ_Companhia, '.',
                                                  ''), '/', ''), '-', '')
                          = REPLACE(REPLACE(REPLACE(m.CNPJ_Companhia, '.',
                                                    ''), '/', ''), '-', '')
                      AND m2.Data_Referencia = m.Data_Referencia
                      AND CAST(m2.Versao AS INTEGER) > CAST(m.Versao AS INTEGER)
                 )
         """
    order_sql = """
            ORDER BY m.Data_Movimentacao DESC
            LIMIT ?"""
    try:
        # the delivery join: the earliest Data_Entrega per filing key
        # (CNPJ + Data_Referencia + Versao) — a movement re-presented
        # later keeps the ORIGINAL delivery as its reaction day
        delivery_join = """
            LEFT JOIN (
                    SELECT REPLACE(REPLACE(REPLACE(CNPJ_Companhia, '.', ''),
                                           '/', ''), '-', '') AS cnpj_n,
                           Data_Referencia, Versao,
                           MIN(Data_Entrega) AS Data_Entrega
                    FROM vlmo_documents
                    WHERE Data_Entrega IS NOT NULL
                    GROUP BY cnpj_n, Data_Referencia, Versao
                 ) d ON d.cnpj_n = REPLACE(
                            REPLACE(REPLACE(m.CNPJ_Companhia, '.', ''),
                                    '/', ''), '-', '')
                    AND d.Data_Referencia = m.Data_Referencia
                    AND d.Versao = m.Versao"""
        rows = conn.execute(
            select_sql.replace("m.Data_Referencia",
                               "m.Data_Referencia, d.Data_Entrega")
            + " FROM vlmo_movements m" + delivery_join + where_sql
            + order_sql,
            (cnpj, limit),
        ).fetchall()
    except Exception as _e:
        # [v2.1.13] mistral special-ask 4c — the PRECISE catch: only a
        # missing documents TABLE (an older sync) falls back to the
        # movements alone; any other SQL error re-raises (a broad
        # except would disguise a schema failure as "no documents").
        import sqlite3 as _sq
        if not (isinstance(_e, _sq.OperationalError)
                and "no such table" in str(_e)):
            raise
        # a vlmo.db without the documents table (older sync) — the
        # movements alone, no delivery column (callers disclose "—")
        rows = conn.execute(
            select_sql + " FROM vlmo_movements m" + where_sql + order_sql,
            (cnpj, limit),
        ).fetchall()

    if not rows:
        return {"status": "not_found", "error": f"No insider movements for '{company}'",
                "cnpj": cnpj}

    # [v2.1.13] mistral special-ask 4a — THE DELIVERY SANITY CLAMP: a
    # typo'd early Data_Entrega on ANY document sharing the filing key
    # became the whole filing's reaction day (MIN is unforgiving). A
    # delivery MORE than 30 days BEFORE the movement's own declared
    # date reads as data quality, not a reaction day — the delivery
    # drops to NULL (the honest "—") for that row.
    from datetime import date as _d
    out_rows: list[dict] = []
    for r in rows:
        m = dict(r)
        mov = str(m.get("Data_Movimentacao") or "")[:10]
        ent = str(m.get("Data_Entrega") or "")[:10]
        if mov and ent:
            try:
                if (_d.fromisoformat(ent)
                        - _d.fromisoformat(mov)).days < -30:
                    m["Data_Entrega"] = None
            except ValueError:
                pass
        out_rows.append(m)

    return {
        "status": "ok",
        "company": company,
        "cnpj": cnpj,
        "count": len(out_rows),
        "movements": out_rows,
    }


def _query_by_role(conn, cnpj: str, company: str, limit: int) -> dict:
    """Group insider transactions by role (Tipo_Cargo).

    [fix] Tipo_Movimentacao matching is now prefix-based (LIKE 'Compra%' /
    'Venda%'). CVM's VLMO vocabulary carries qualified forms -- "Compra à
    vista", "Venda à vista", "Compra a prazo", ... -- and the old exact
    equality (= 'Compra' / = 'Venda') silently dropped every one of them
    from the aggregates: the PETR4 static dashboard showed 2026-06 with
    R$ 0,00 volume while its own transactions table listed ~R$ 1,4 bi in
    "Venda à vista" rows. Prefix match is a strict superset of the exact
    match, so older rows stored as plain "Compra"/"Venda" keep counting.
    """
    rows = conn.execute(
        """SELECT Tipo_Cargo,
                  COUNT(*) as transaction_count,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Compra%' THEN Quantidade ELSE 0 END) as total_bought,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Venda%' THEN Quantidade ELSE 0 END) as total_sold,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Compra%' THEN Volume ELSE 0 END) as volume_bought,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Venda%' THEN Volume ELSE 0 END) as volume_sold,
                  MIN(Data_Movimentacao) as earliest_date,
                  MAX(Data_Movimentacao) as latest_date
           FROM vlmo_movements
           WHERE REPLACE(REPLACE(REPLACE(CNPJ_Companhia, '.', ''), '/', ''), '-', '') = ?
           GROUP BY Tipo_Cargo
           ORDER BY volume_bought + volume_sold DESC
           LIMIT ?""",
        (cnpj, limit),
    ).fetchall()

    if not rows:
        return {"status": "not_found", "error": f"No insider movements for '{company}'",
                "cnpj": cnpj}

    return {
        "status": "ok",
        "company": company,
        "cnpj": cnpj,
        "count": len(rows),
        "by_role": [dict(r) for r in rows],
    }


def _query_by_tipo(conn, cnpj: str, company: str, limit: int) -> dict:
    """Group insider transactions by movement type (Tipo_Movimentacao).

    [v1.26.1] The Por Tipo subtab's data layer — mirrors _query_by_role
    but on the movement-type axis: every VLMO vocabulary value ("Compra
    à vista", "Venda à vista", "Ações de plano de remuneração",
    "Outras Saídas", "Outras Entradas", "Desligamento/saída", "Posse",
    "Compra à termo", …) with its count, total quantity, total volume
    and date range. Volume/quantity only fill for movements that carry
    them (compras/vendas); posse/desligamento count but sum 0.
    """
    rows = conn.execute(
        """SELECT Tipo_Movimentacao,
                  COUNT(*) as transaction_count,
                  SUM(Quantidade) as total_qty,
                  SUM(Volume) as total_volume,
                  MIN(Data_Movimentacao) as earliest_date,
                  MAX(Data_Movimentacao) as latest_date
           FROM vlmo_movements
           WHERE REPLACE(REPLACE(REPLACE(CNPJ_Companhia, '.', ''), '/', ''), '-', '') = ?
           GROUP BY Tipo_Movimentacao
           ORDER BY transaction_count DESC
           LIMIT ?""",
        (cnpj, limit),
    ).fetchall()

    if not rows:
        return {"status": "not_found", "error": f"No insider movements for '{company}'",
                "cnpj": cnpj}

    return {
        "status": "ok",
        "company": company,
        "cnpj": cnpj,
        "count": len(rows),
        "by_tipo": [dict(r) for r in rows],
    }


def _query_by_ativo(conn, cnpj: str, company: str, limit: int) -> dict:
    """Group insider transactions by asset class (Tipo_Ativo).

    [v1.28.6] The Por Ativo subtab's data layer — mirrors _query_by_tipo
    but on the asset-class axis: every VLMO vocabulary value ("AÇÕES",
    "DEBÊNTURES", "OPÇÃO DE COMPRA", "OPÇÃO DE VENDA", "OUTROS", …)
    with its count, total quantity, total volume and date range.
    """
    rows = conn.execute(
        """SELECT Tipo_Ativo,
                  COUNT(*) as transaction_count,
                  SUM(Quantidade) as total_qty,
                  SUM(Volume) as total_volume,
                  MIN(Data_Movimentacao) as earliest_date,
                  MAX(Data_Movimentacao) as latest_date
           FROM vlmo_movements
           WHERE REPLACE(REPLACE(REPLACE(CNPJ_Companhia, '.', ''), '/', ''), '-', '') = ?
           GROUP BY Tipo_Ativo
           ORDER BY transaction_count DESC
           LIMIT ?""",
        (cnpj, limit),
    ).fetchall()

    if not rows:
        return {"status": "not_found", "error": f"No insider movements for '{company}'",
                "cnpj": cnpj}

    return {
        "status": "ok",
        "company": company,
        "cnpj": cnpj,
        "count": len(rows),
        "by_ativo": [dict(r) for r in rows],
    }


def _query_summary(conn, cnpj: str, company: str) -> dict:
    """Net buy/sell summary per month.

    [fix] Same prefix-based Tipo_Movimentacao match as _query_by_role --
    "Compra à vista"/"Venda à vista" are the dominant values in the VLMO
    data and exact equality dropped them (months showed R$ 0,00 despite
    priced transactions).
    """
    rows = conn.execute(
        """SELECT substr(Data_Movimentacao, 1, 7) as month,
                  COUNT(*) as transaction_count,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Compra%' THEN Quantidade ELSE 0 END) as bought,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Venda%' THEN Quantidade ELSE 0 END) as sold,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Compra%' THEN Volume ELSE 0 END) as volume_bought,
                  SUM(CASE WHEN Tipo_Movimentacao LIKE 'Venda%' THEN Volume ELSE 0 END) as volume_sold
           FROM vlmo_movements
           WHERE REPLACE(REPLACE(REPLACE(CNPJ_Companhia, '.', ''), '/', ''), '-', '') = ?
             AND Data_Movimentacao IS NOT NULL
             /* [v2.1.11] openai 1.4 — the 24 rows were the 24 months
                WITH events, which for an infrequently-traded company
                spanned several YEARS while the KPIs said "24 meses".
                The window is now the last 24 CALENDAR months. */
             AND Data_Movimentacao >= date('now', 'start of month', '-23 months')
           GROUP BY substr(Data_Movimentacao, 1, 7)
           ORDER BY month DESC
           LIMIT 24""",
        (cnpj,),
    ).fetchall()

    if not rows:
        return {"status": "not_found", "error": f"No insider movements for '{company}'",
                "cnpj": cnpj}

    # Compute net for each month
    monthly = []
    for r in rows:
        d = dict(r)
        d["net_shares"] = (d["bought"] or 0) - (d["sold"] or 0)
        d["net_volume"] = (d["volume_bought"] or 0) - (d["volume_sold"] or 0)
        monthly.append(d)

    return {
        "status": "ok",
        "company": company,
        "cnpj": cnpj,
        "count": len(monthly),
        "monthly": monthly,
    }
