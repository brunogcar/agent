"""data_sources/cvm/dfp/sync_engine.py -- Download DFP ZIPs and populate dfp.db.

FIXES vs old skills/cvm/cvm_dfp_itr_sync.py (v1.0):
  1. meses computed with rapinav2's inclusive formula (not off-by-one)
  2. meses=15 preserved (not bucketed to 12)
  3. empresas.ano = fiscal year (DT_FIM_EXERC[:4]), not filing year (URL)
  4. ORDEM_EXERC filter: keep only ÚLTIMO (+ PENÚLTIMO for 2009 backfill)
  5. VERSAO dedup: keep only highest version per (CNPJ, ano)
  6. data_ini_exerc stored (needed to distinguish flows from snapshots)

DATA FLOW
---------
1. Download ZIP from dados.cvm.gov.br
2. For each CSV inside (BPA, BPP, DRE, DFC, DVA, DMPL):
   a. Parse CSV (ISO-8859-1, semicolon-separated)
   b. For each row:
      - Compute meses from DT_INI_EXERC + DT_FIM_EXERC
      - Filter: drop invalid meses, PENÚLTIMO (except 2009)
      - Set ano from DT_FIM_EXERC[:4]
   c. Upsert empresas (INSERT OR IGNORE)
   d. Upsert contas (INSERT OR REPLACE, with VERSAO dedup)
3. Record sync_state

STORAGE
-------
dfp.db in cfg.memory_root / "cvm/".
One table per entity: empresas, contas, sync_state.
"""

from __future__ import annotations

import csv
import io
import sqlite3
import sys
import time
import zipfile
from datetime import datetime, date
from pathlib import Path
from typing import Any

import requests

from core.tracer import tracer
from data_sources.cvm._db import connect_dfp, dfp_db_path, cnpj_digits  # [v1.2.1] cnpj_digits added
from data_sources.cvm._meses import compute_meses, should_keep_row, is_valid_meses
from data_sources.cvm.dfp.catalog import (
    URL_PATTERN, FIRST_YEAR, CSV_ENCODING, CSV_DELIMITER,
)


def sync(
    years: list[int] | None = None,
    full_history: bool = False,
    force: bool = False,
    trace_id: str = "",
    verbose: bool = True,
) -> dict:
    """Download DFP ZIPs and populate dfp.db.

    Args:
        years: Specific years to sync (e.g., [2023, 2024]). Default: current year.
        full_history: Sync all years from FIRST_YEAR (2010) to current.
        force: Re-download even if already synced.
        trace_id: Tracer ID for logging.
        verbose: Print progress to stderr (download, parse, store per year).

    Returns:
        Dict with sync status, years synced, row counts.
    """
    tid = trace_id or ""
    current_year = datetime.now().year

    # Determine which years to sync
    if full_history:
        years_to_sync = list(range(FIRST_YEAR, current_year + 1))
    elif years:
        years_to_sync = years
    else:
        years_to_sync = [current_year]

    def _log(msg: str) -> None:
        if verbose:
            print(f"[dfp] {msg}", file=sys.stderr, flush=True)

    _log(f"Starting DFP sync — {len(years_to_sync)} year(s): {years_to_sync[0]}..{years_to_sync[-1]}")
    tracer.step(tid, "dfp_sync", f"Starting DFP sync for years: {years_to_sync}")

    # Open DB for writing
    conn = connect_dfp(read_only=False)

    results = {"synced": [], "skipped": [], "errors": []}
    total_rows = 0
    sync_start = time.time()

    for idx, year in enumerate(years_to_sync, 1):
        _log(f"[{idx}/{len(years_to_sync)}] Year {year} ...")
        # Check if already synced (unless force)
        if not force:
            existing = conn.execute(
                "SELECT * FROM sync_state WHERE form='DFP' AND year=?",
                (year,),
            ).fetchone()
            if existing:
                _log(f"  skip (already synced, use force=True to re-download)")
                results["skipped"].append(year)
                continue

        url = URL_PATTERN.format(year=year)
        _log(f"  downloading {url}")
        tracer.step(tid, "dfp_sync", f"Downloading DFP {year}: {url}")

        try:
            t0 = time.time()
            raw = _download_zip(url)
            dl_secs = time.time() - t0
            if not raw:
                _log(f"  FAILED: empty response")
                results["errors"].append({"year": year, "error": "Download failed (empty response)"})
                continue
            _log(f"  downloaded {len(raw) / 1024 / 1024:.1f} MB in {dl_secs:.1f}s")

            t1 = time.time()
            row_count = _parse_and_store(conn, raw, year, tid, verbose=verbose)
            parse_secs = time.time() - t1
            _log(f"  parsed + stored {row_count:,} rows in {parse_secs:.1f}s")
            total_rows += row_count

            # Record sync state
            conn.execute(
                "INSERT OR REPLACE INTO sync_state (form, year, synced_at, row_count, file_size) "
                "VALUES ('DFP', ?, ?, ?, ?)",
                (year, datetime.now().isoformat(), row_count, len(raw)),
            )
            conn.commit()

            results["synced"].append({"year": year, "rows": row_count})
            tracer.step(tid, "dfp_sync", f"DFP {year}: {row_count} rows stored")

        except Exception as e:
            _log(f"  FAILED: {e}")
            results["errors"].append({"year": year, "error": str(e)})
            tracer.warning(tid, "dfp_sync", f"DFP {year} failed: {e}")

    conn.close()
    elapsed = time.time() - sync_start
    _log(f"Done in {elapsed:.1f}s — {total_rows:,} total rows, {len(results['errors'])} errors")

    return {
        "status": "ok" if not results["errors"] else "partial",
        "form": "DFP",
        "years_synced": results["synced"],
        "years_skipped": results["skipped"],
        "errors": results["errors"],
        "total_rows": total_rows,
    }


def _download_zip(url: str, timeout: int = 120) -> bytes:
    """Download a ZIP file from CVM. Returns raw bytes, or b"" on failure."""
    resp = requests.get(url, timeout=timeout, stream=True)
    resp.raise_for_status()
    return resp.content


def _parse_and_store(conn: sqlite3.Connection, raw: bytes, year: int, tid: str, verbose: bool = True) -> int:
    """Parse a DFP ZIP and store all rows into the DB.

    Returns the number of contas rows stored.
    """
    row_count = 0
    empresa_cache: dict[str, int] = {}  # (cnpj, ano) → empresa_id
    versao_cache: dict[str, int] = {}   # (cnpj, ano, dt_fim) → max versao seen
    # [v1.2] Track which (empresa_id, dt_fim) periods have been cleared in this
    # sync run. Prevents ghost rows: if a restated filing (VERSAO=2) has fewer
    # rows than the original (VERSAO=1), INSERT OR REPLACE won't delete the
    # stale VERSAO=1 rows. DELETE-before-INSERT per period fixes this.
    # Matches rapinav2's DELETE-then-INSERT pattern (scoped to period, not empresa).
    cleared_periods: set[str] = set()

    def _log(msg: str) -> None:
        if verbose:
            print(f"[dfp]   {msg}", file=sys.stderr, flush=True)

    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        csv_files = [f for f in zf.infolist() if f.filename.endswith(".csv")]
        for fidx, info in enumerate(csv_files, 1):
            # Skip META/dicionario files
            lower = info.filename.lower()
            if "meta_" in lower or "dicion" in lower:
                continue
            # [v1.0.1 P0] Skip DMPL files — 2D statement (COLUNA_DF) needs schema
            # support. rapinav2 also excludes DMPL for this reason.
            if "dmpl" in lower:
                continue

            _log(f"parsing [{fidx}/{len(csv_files)}] {info.filename}")
            # Read CSV (ISO-8859-1 encoding, semicolon-delimited)
            raw_csv = zf.read(info.filename)
            text = raw_csv.decode(CSV_ENCODING, errors="replace")

            # Parse CSV
            reader = csv.DictReader(io.StringIO(text), delimiter=CSV_DELIMITER)
            if not reader.fieldnames:
                continue

            file_rows = 0
            for row in reader:
                file_rows += _process_row(
                    conn, row, year, empresa_cache, versao_cache, cleared_periods,
                )
            row_count += file_rows
            _log(f"  {file_rows:,} rows stored")

    return row_count


def _process_row(
    conn: sqlite3.Connection,
    csv_row: dict[str, str],
    filing_year: int,
    empresa_cache: dict[str, int],
    versao_cache: dict[str, int],
    cleared_periods: set[str],
) -> int:
    """Process a single CSV row. Returns 1 if stored, 0 if skipped.

    Applies all fixes:
      - compute_meses with rapinav2's formula
      - ano = fiscal year (DT_FIM_EXERC[:4])
      - ORDEM_EXERC filter (ÚLTIMO only, + PENÚLTIMO for 2009)
      - VERSAO dedup (keep highest)
      - Invalid meses dropped
    """
    # Extract fields
    # [v1.2.1] Normalize CNPJ to 14 digits (was raw formatted "33.000.167/0001-01")
    cnpj = cnpj_digits(csv_row.get("CNPJ_CIA") or "")
    nome = (csv_row.get("DENOM_CIA") or "").strip()
    cd_cvm = (csv_row.get("CD_CVM") or "").strip()
    grupo = (csv_row.get("GRUPO_DFP") or "").strip()
    dt_ini = (csv_row.get("DT_INI_EXERC") or "").strip()
    dt_fim = (csv_row.get("DT_FIM_EXERC") or "").strip()
    codigo = (csv_row.get("CD_CONTA") or "").strip()
    descricao = (csv_row.get("DS_CONTA") or "").strip()
    valor_str = (csv_row.get("VL_CONTA") or "0").strip()
    ordem = (csv_row.get("ORDEM_EXERC") or "").strip()
    versao_str = (csv_row.get("VERSAO") or "1").strip()
    moeda = (csv_row.get("MOEDA") or "").strip()
    escala = (csv_row.get("ESCALA_MOEDA") or "").strip()
    st_conta_fixa = (csv_row.get("ST_CONTA_FIXA") or "").strip()

    # Validate essential fields
    if not cnpj or not dt_fim or not codigo:
        return 0

    # ── FIX 1: ano = fiscal year (DT_FIM_EXERC[:4]), not filing year ────────
    try:
        ano = int(dt_fim[:4])
    except (ValueError, IndexError):
        return 0

    # ── FIX 2: ORDEM_EXERC filter ───────────────────────────────────────────
    if not should_keep_row(ordem, dt_fim):
        return 0

    # ── FIX 3: compute meses with rapinav2's inclusive formula ──────────────
    meses = compute_meses(dt_ini, dt_fim)
    if not is_valid_meses(meses):
        return 0  # drop invalid periods

    # ── FIX 4: VERSAO dedup (keep only highest version per cnpj+ano) ────────
    try:
        versao = int(versao_str)
    except ValueError:
        versao = 1

    # VERSAO dedup — keyed on (cnpj, ano, dt_fim) NOT (cnpj, ano).
    # Each quarter (Q1/Q2/Q3) is a separate filing with its own VERSAO number.
    # Keying on just (cnpj, ano) caused Q1/Q3 rows (VERSAO=1) to be dropped
    # when a restated Q2 (VERSAO=2) was processed — silently deleting
    # current-period data.
    cache_key = f"{cnpj}_{ano}_{dt_fim}"
    if cache_key in versao_cache and versao < versao_cache[cache_key]:
        return 0  # a higher version was already stored
    versao_cache[cache_key] = max(versao_cache.get(cache_key, 0), versao)

    # ── Determine consolidado (1=consolidated, 0=individual) ────────────────
    consolidado = 1 if "CONSOLID" in grupo.upper() else 0

    # ── Parse valor ──────────────────────────────────────────────────────────
    try:
        valor = float(valor_str)
    except ValueError:
        valor = 0.0

    # ── Upsert empresa ───────────────────────────────────────────────────────
    empresa_key = f"{cnpj}_{ano}"
    if empresa_key not in empresa_cache:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO empresas (cnpj, nome, ano, cd_cvm) VALUES (?, ?, ?, ?)",
            (cnpj, nome, ano, cd_cvm),
        )
        # [v1.28.7] NO conn.commit() here. The old immediate commit let a
        # failed/interrupted year leave empresas rows WITHOUT contas — the
        # misleading "companhia resolvida no DFP — porém SEM contas
        # armazenadas" state that ratios.py has to diagnose. empresas +
        # contas now commit together at the year level (sync()'s
        # conn.commit() after the sync_state INSERT); the same-connection
        # SELECT below still sees the uncommitted row.
        # Get the empresa id (either just inserted or already existed)
        row = conn.execute(
            "SELECT id FROM empresas WHERE cnpj=? AND ano=?", (cnpj, ano),
        ).fetchone()
        if row:
            empresa_cache[empresa_key] = row["id"]
        else:
            return 0
    empresa_id = empresa_cache[empresa_key]

    # [v1.2] DELETE-before-INSERT per period — prevents ghost rows.
    # If a restated filing (VERSAO=2) has fewer rows than the original
    # (VERSAO=1), INSERT OR REPLACE won't delete the stale rows. This
    # DELETE clears the period once per sync run, so only the current
    # filing's rows remain. Matches rapinav2's DELETE-then-INSERT pattern.
    period_key = f"{empresa_id}_{dt_fim}"
    if period_key not in cleared_periods:
        conn.execute(
            "DELETE FROM contas WHERE id_empresa = ? AND data_fim_exerc = ?",
            (empresa_id, dt_fim),
        )
        cleared_periods.add(period_key)

    # ── Upsert conta ─────────────────────────────────────────────────────────
    conn.execute(
        """INSERT OR REPLACE INTO contas
           (id_empresa, codigo, descricao, grupo, consolidado,
            data_ini_exerc, data_fim_exerc, meses, ordem_exerc, versao,
            st_conta_fixa, valor, escala, moeda)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (empresa_id, codigo, descricao, grupo, consolidado,
         dt_ini, dt_fim, meses, ordem, versao,
         st_conta_fixa, valor, escala, moeda),
    )

    return 1
