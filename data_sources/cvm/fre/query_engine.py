"""data_sources/cvm/fre/query_engine.py -- Query FRE data (governance + ownership + compensation).

Unlike DFP/ITR (financial statements), FRE contains corporate governance data:
  - Shareholder composition (who owns the company)
  - Free float / shareholder counts
  - Executive/board compensation
  - Stock capital + share counts

These are point-in-time snapshots from annual filings, not period flows.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from data_sources.cvm._db import connect_fre, cnpj_digits
from data_sources.cvm._bridge import resolve_company, not_found_message, looks_like_ticker, _resolve_via_bridge


def _resolve_fre_company(conn: sqlite3.Connection, company: str) -> tuple[list[str], str]:
    """Resolve company to CNPJ(s) using FRE documentos table.

    FRE doesn't have an empresas table — it has documentos with cnpj.
    """
    if not company:
        return [], ""

    # Try ticker → bridge → CNPJ
    if looks_like_ticker(company):
        # [v1.2.1] _resolve_via_bridge now returns (cnpj, cd_cvm) tuple
        cnpj, _cd_cvm = _resolve_via_bridge(company)
        if cnpj:
            rows = conn.execute(
                "SELECT DISTINCT cnpj, nome FROM documentos WHERE cnpj=? ORDER BY dt_refer DESC",
                (cnpj,),
            ).fetchall()
            if rows:
                return [r["cnpj"] for r in rows], rows[0]["nome"]

    # Try CNPJ
    cnpj = cnpj_digits(company)
    if cnpj:
        rows = conn.execute(
            "SELECT DISTINCT cnpj, nome FROM documentos WHERE cnpj=? ORDER BY dt_refer DESC",
            (cnpj,),
        ).fetchall()
        if rows:
            return [r["cnpj"] for r in rows], rows[0]["nome"]

    # Try name fragment
    rows = conn.execute(
        "SELECT DISTINCT cnpj, nome FROM documentos WHERE nome LIKE ? ORDER BY dt_refer DESC LIMIT 20",
        (f"%{company}%",),
    ).fetchall()
    if rows:
        return list(set(r["cnpj"] for r in rows)), rows[0]["nome"]

    return [], ""


def shareholders(company: str = "", limit: int = 50) -> dict:
    """Query shareholder composition for a company.

    Returns: list of shareholders with their ownership % (ON/PN/total).
    """
    if not company:
        return {"status": "error", "error": "company is required"}

    conn = connect_fre(read_only=True)
    try:
        cnpjs, company_name = _resolve_fre_company(conn, company)
        if not cnpjs:
            return {"status": "not_found", "error": not_found_message(company)}

        cnpj = cnpjs[0]
        placeholders = ",".join("?" * 1)

        # [v1.2] Fixed: resolve to a SINGLE id_documento (the latest filing's
        # highest version) to avoid mixing rows from multiple versions of the
        # same data_referencia (amended/restated filings). The old v1.1 fix
        # filtered by MAX(data_referencia) but didn't dedup by versao — if a
        # company re-files with the same data_referencia but higher versao,
        # both versions' rows would be returned, potentially double-counting.
        # Now resolves to the single latest (max date, then max versao).
        rows = conn.execute(
            f"""SELECT acionista, cpf_cnpj_acionista, tipo_pessoa,
                      acionista_controlador, pct_on, pct_pn, pct_total,
                      qtd_on, qtd_pn, qtd_total,
                      data_referencia, versao, nome_companhia
               FROM posicao_acionaria
               WHERE cnpj = ?
                 AND id_documento = (
                   SELECT id_documento
                   FROM posicao_acionaria
                   WHERE cnpj = ?
                   ORDER BY data_referencia DESC, versao DESC
                   LIMIT 1
                 )
               ORDER BY pct_total DESC
               LIMIT ?""",
            (cnpj, cnpj, limit),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "error": f"No shareholder data found for '{company}'"}

        return {
            "status": "ok",
            "company": rows[0]["nome_companhia"] if rows else company_name,
            "cnpj": cnpj,
            "data_referencia": rows[0]["data_referencia"] if rows else "",
            "shareholders": [{
                "acionista": r["acionista"],
                "cpf_cnpj": r["cpf_cnpj_acionista"],
                "tipo_pessoa": r["tipo_pessoa"],
                "controlador": r["acionista_controlador"],
                "pct_on": r["pct_on"],
                "pct_pn": r["pct_pn"],
                "pct_total": r["pct_total"],
                "qtd_on": r["qtd_on"],
                "qtd_pn": r["qtd_pn"],
                "qtd_total": r["qtd_total"],
            } for r in rows],
        }
    finally:
        conn.close()


def shareholders_filings(company: str = "", filings: int = 2,
                        limit_per_filing: int = 200) -> dict:
    """Query the N LATEST DISTINCT shareholder filings for a company.

    [v2.1.12] The "who entered/left the top shareholders" read (the
    v2.1.12 Governança round): ``posicao_acionaria`` retains EVERY
    filing (keyed by id_documento), so the 2 latest — each resolved to
    ONE id_documento (the max (data_referencia, versao) pair, the same
    amendment rule shareholders() applies) — can be diffed by the
    caller. ``filings`` defaults to 2 (the latest + the previous);
    ``limit_per_filing`` caps the rows per filing (the FRE's own
    declared-holder lists run long on complex structures).
    """
    if not company:
        return {"status": "error", "error": "company is required"}

    conn = connect_fre(read_only=True)
    try:
        cnpjs, company_name = _resolve_fre_company(conn, company)
        if not cnpjs:
            return {"status": "not_found", "error": not_found_message(company)}

        cnpj = cnpjs[0]
        # [v2.1.13] mistral 1 — THE TWO-DISTINCT-DATES FIX: the old
        # GROUP BY (data_referencia, versao) made a REAPRESENTED filing
        # occupy BOTH slots (v2 then v1 of the same reference date), so
        # the "Mudanças vs o formulário anterior" block diffed a filing
        # against ITSELF whenever the latest FRE was re-presented (and
        # the bare id_documento pick was SQLite-arbitrary per group).
        # The selection now reads the N latest DISTINCT reference
        # dates, each resolved to its MAX versao — the amendment rule
        # shareholders() already applies, at selection level.
        date_rows = conn.execute(
            """SELECT data_referencia, MAX(versao) AS versao
               FROM posicao_acionaria
               WHERE cnpj = ?
               GROUP BY data_referencia
               ORDER BY data_referencia DESC
               LIMIT ?""",
            (cnpj, filings),
        ).fetchall()
        doc_rows = []
        for dr in date_rows:
            row = conn.execute(
                """SELECT data_referencia, versao, id_documento
                   FROM posicao_acionaria
                   WHERE cnpj = ? AND data_referencia = ? AND versao = ?
                   LIMIT 1""",
                (cnpj, dr["data_referencia"], dr["versao"]),
            ).fetchone()
            if row:
                doc_rows.append(row)
        if not doc_rows:
            return {"status": "not_found",
                    "error": f"No shareholder data found for '{company}'"}

        out_filings: list[dict] = []
        first_name = ""
        for doc in doc_rows:
            rows = conn.execute(
                """SELECT acionista, cpf_cnpj_acionista, tipo_pessoa,
                          acionista_controlador, pct_on, pct_pn, pct_total,
                          qtd_on, qtd_pn, qtd_total, nome_companhia
                   FROM posicao_acionaria
                   WHERE cnpj = ? AND id_documento = ?
                   ORDER BY pct_total DESC
                   LIMIT ?""",
                (cnpj, doc["id_documento"], limit_per_filing),
            ).fetchall()
            if rows:
                if not first_name:
                    first_name = rows[0]["nome_companhia"] or company_name
                out_filings.append({
                    "data_referencia": doc["data_referencia"],
                    "versao": doc["versao"],
                    "shareholders": [{
                        "acionista": r["acionista"],
                        "cpf_cnpj": r["cpf_cnpj_acionista"],
                        "tipo_pessoa": r["tipo_pessoa"],
                        "controlador": r["acionista_controlador"],
                        "pct_on": r["pct_on"],
                        "pct_pn": r["pct_pn"],
                        "pct_total": r["pct_total"],
                        "qtd_on": r["qtd_on"],
                        "qtd_pn": r["qtd_pn"],
                        "qtd_total": r["qtd_total"],
                    } for r in rows],
                })
        if not out_filings:
            return {"status": "not_found",
                    "error": f"No shareholder data found for '{company}'"}
        return {
            "status": "ok",
            "company": first_name or company_name,
            "cnpj": cnpj,
            "filings": out_filings,
        }
    finally:
        conn.close()


def free_float(company: str = "") -> dict:
    """Query free float / shareholder distribution for a company."""
    if not company:
        return {"status": "error", "error": "company is required"}

    conn = connect_fre(read_only=True)
    try:
        cnpjs, company_name = _resolve_fre_company(conn, company)
        if not cnpjs:
            return {"status": "not_found", "error": not_found_message(company)}

        cnpj = cnpjs[0]
        # [v2.1.11] openai 1.3 — the HIGHEST VERSION per reference date
        # wins: a company can RE-FILE the same data_referencia with a
        # higher Versao (an amended FRE), and the old "every row, by
        # date" read plotted BOTH the superseded and the amended values
        # at the same date (duplicate chart points + an ambiguous
        # "latest" row). The window function picks max(versao) per
        # data_referencia — the same amendment rule shareholders()
        # already applies to posicao_acionaria.
        rows = conn.execute(
            """SELECT * FROM distribuicao_capital dc
               WHERE cnpj=?
                 AND versao = (
                     SELECT MAX(versao) FROM distribuicao_capital d2
                     WHERE d2.cnpj = dc.cnpj
                       AND d2.data_referencia = dc.data_referencia)
               ORDER BY data_referencia DESC""",
            (cnpj,),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "error": f"No free float data for '{company}'"}

        return {
            "status": "ok",
            "company": rows[0]["nome_companhia"],
            "cnpj": cnpj,
            "periods": [{
                "data_referencia": r["data_referencia"],
                "pct_on_circulacao": r["pct_on_circulacao"],
                "pct_pn_circulacao": r["pct_pn_circulacao"],
                "pct_total_circulacao": r["pct_total_circulacao"],
                "qtd_on_circulacao": r["qtd_on_circulacao"],
                "qtd_pn_circulacao": r["qtd_pn_circulacao"],
                "qtd_total_circulacao": r["qtd_total_circulacao"],
                "qtd_acionistas_pf": r["qtd_acionistas_pf"],
                "qtd_acionistas_pj": r["qtd_acionistas_pj"],
                "qtd_acionistas_inst": r["qtd_acionistas_inst"],
                "data_ultima_assembleia": r["data_ultima_assembleia"],
            } for r in rows],
        }
    finally:
        conn.close()


def compensation(company: str = "") -> dict:
    """Query executive/board compensation for a company."""
    if not company:
        return {"status": "error", "error": "company is required"}

    conn = connect_fre(read_only=True)
    try:
        cnpjs, company_name = _resolve_fre_company(conn, company)
        if not cnpjs:
            return {"status": "not_found", "error": not_found_message(company)}

        cnpj = cnpjs[0]
        rows = conn.execute(
            """SELECT * FROM remuneracao_orgao WHERE cnpj=? ORDER BY data_referencia DESC""",
            (cnpj,),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "error": f"No compensation data for '{company}'"}

        return {
            "status": "ok",
            "company": rows[0]["nome_companhia"],
            "cnpj": cnpj,
            "periods": [{
                "data_referencia": r["data_referencia"],
                "orgao": r["orgao"],
                "dt_ini_exercicio": r["dt_ini_exercicio"],
                "dt_fim_exercicio": r["dt_fim_exercicio"],
                "num_membros": r["num_membros"],
                "num_membros_remunerados": r["num_membros_remunerados"],
                "salario": r["salario"],
                "beneficios": r["beneficios"],
                "bonus": r["bonus"],
                "participacao_resultados": r["participacao_resultados"],
                "baseada_acoes": r["baseada_acoes"],
                "total_remuneracao": r["total_remuneracao"],
                "total_remuneracao_orgao": r["total_remuneracao_orgao"],
            } for r in rows],
        }
    finally:
        conn.close()


def capital(company: str = "") -> dict:
    """Query stock capital + share counts for a company."""
    if not company:
        return {"status": "error", "error": "company is required"}

    conn = connect_fre(read_only=True)
    try:
        cnpjs, company_name = _resolve_fre_company(conn, company)
        if not cnpjs:
            return {"status": "not_found", "error": not_found_message(company)}

        cnpj = cnpjs[0]
        rows = conn.execute(
            """SELECT * FROM capital_social WHERE cnpj=? ORDER BY data_referencia DESC""",
            (cnpj,),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "error": f"No capital data for '{company}'"}

        return {
            "status": "ok",
            "company": rows[0]["nome_companhia"],
            "cnpj": cnpj,
            "periods": [{
                "data_referencia": r["data_referencia"],
                "tipo_capital": r["tipo_capital"],
                "valor_capital": r["valor_capital"],
                "qtd_acoes_on": r["qtd_acoes_on"],
                "qtd_acoes_pn": r["qtd_acoes_pn"],
                "qtd_acoes_total": r["qtd_acoes_total"],
                "data_aprovacao": r["data_aprovacao"],
            } for r in rows],
        }
    finally:
        conn.close()


def search(query: str = "", limit: int = 10) -> dict:
    """Search for companies by name fragment in the FRE database."""
    if not query:
        return {"status": "error", "error": "query is required"}

    conn = connect_fre(read_only=True)
    try:
        rows = conn.execute(
            """SELECT DISTINCT cnpj, nome, cd_cvm,
                      GROUP_CONCAT(DISTINCT ano_origem) as anos,
                      COUNT(DISTINCT ano_origem) as num_anos
               FROM documentos
               WHERE nome LIKE ? OR cnpj LIKE ?
               GROUP BY cnpj
               ORDER BY num_anos DESC
               LIMIT ?""",
            (f"%{query}%", f"%{query}%", limit),
        ).fetchall()

        if not rows:
            return {"status": "not_found", "error": f"No companies matching '{query}'"}

        return {
            "status": "ok",
            "query": query,
            "companies": [{
                "cnpj": r["cnpj"],
                "nome": r["nome"],
                "cd_cvm": r["cd_cvm"],
                "anos": [int(a) for a in r["anos"].split(",")] if r["anos"] else [],
                "num_anos": r["num_anos"],
            } for r in rows],
        }
    finally:
        conn.close()
