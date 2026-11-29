"""data_sources/cvm/itr/sync_engine.py -- Download ITR ZIPs and populate itr.db.

ITR = Informações Trimestrais (quarterly financial statements).
Same CSV format as DFP, same sync logic, different URL + DB.

Same fixes as DFP sync_engine.py:
  1. meses computed with rapinav2's inclusive formula
  2. meses=15 preserved
  3. empresas.ano = fiscal year (DT_FIM_EXERC[:4])
  4. ORDEM_EXERC filter (ÚLTIMO + PENÚLTIMO for 2009)
  5. VERSAO dedup
  6. data_ini_exerc stored

[v1.7.1] 7. Snapshot re-key pass: BPA/BPP rows (DT_INI_EXERC="") get
    meses=12 from compute_meses() even when they belong to a Mar/Jun/Sep
    ITR filing. After the year's CSVs are stored, every filing whose flow
    rows (DRE/DFC/DVA — which DO have DT_INI_EXERC) report a 3/6/9-month
    period has its snapshot rows re-keyed into the matching quarter bucket.
    This is what every consumer (financials fetchers._snap, the bpa/* and
    bpp/* calculation engines) expects: quarter buckets 3/6/9 hold the
    period-end balances. PRAGMA user_version is bumped to 2 as a marker
    (pre-flight warns when an existing itr.db predates the re-key — a
    force re-sync re-downloads and re-keys as it re-parses; the whole
    history at once: sync(full_history=True, force=True)).
"""

from __future__ import annotations

import csv
import io
import sqlite3
import sys
import time
import zipfile
from datetime import datetime
from typing import Any

import requests

from core.tracer import tracer
from data_sources.cvm._db import connect_itr, itr_db_path, cnpj_digits  # [v1.2.1] cnpj_digits added
from data_sources.cvm._meses import compute_meses, should_keep_row, is_valid_meses
from data_sources.cvm.itr.catalog import (
    URL_PATTERN, FIRST_YEAR, CSV_ENCODING, CSV_DELIMITER,
)


def sync(
    years: list[int] | None = None,
    full_history: bool = False,
    force: bool = False,
    trace_id: str = "",
    verbose: bool = True,
) -> dict:
    """Download ITR ZIPs and populate itr.db.

    Args:
        years: Specific years to sync. Default: current year.
        full_history: Sync all years from FIRST_YEAR (2011) to current.
        force: Re-download even if already synced.
        trace_id: Tracer ID for logging.
        verbose: Print progress to stderr (download, parse, store per year).

    Returns:
        Dict with sync status, years synced, row counts.
    """
    tid = trace_id or ""
    current_year = datetime.now().year

    if full_history:
        years_to_sync = list(range(FIRST_YEAR, current_year + 1))
    elif years:
        years_to_sync = years
    else:
        years_to_sync = [current_year]

    def _log(msg: str) -> None:
        if verbose:
            print(f"[itr] {msg}", file=sys.stderr, flush=True)

    _log(f"Starting ITR sync — {len(years_to_sync)} year(s): {years_to_sync[0]}..{years_to_sync[-1]}")
    tracer.step(tid, "itr_sync", f"Starting ITR sync for years: {years_to_sync}")

    conn = connect_itr(read_only=False)

    results = {"synced": [], "skipped": [], "errors": []}
    total_rows = 0
    sync_start = time.time()

    for idx, year in enumerate(years_to_sync, 1):
        _log(f"[{idx}/{len(years_to_sync)}] Year {year} ...")
        if not force:
            existing = conn.execute(
                "SELECT * FROM sync_state WHERE form='ITR' AND year=?",
                (year,),
            ).fetchone()
            if existing:
                _log(f"  skip (already synced, use force=True to re-download)")
                results["skipped"].append(year)
                continue

        url = URL_PATTERN.format(year=year)
        _log(f"  downloading {url}")
        tracer.step(tid, "itr_sync", f"Downloading ITR {year}: {url}")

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

            conn.execute(
                "INSERT OR REPLACE INTO sync_state (form, year, synced_at, row_count, file_size) "
                "VALUES ('ITR', ?, ?, ?, ?)",
                (year, datetime.now().isoformat(), row_count, len(raw)),
            )
            conn.commit()

            results["synced"].append({"year": year, "rows": row_count})
            tracer.step(tid, "itr_sync", f"ITR {year}: {row_count} rows stored")

        except Exception as e:
            _log(f"  FAILED: {e}")
            results["errors"].append({"year": year, "error": str(e)})
            tracer.warning(tid, "itr_sync", f"ITR {year} failed: {e}")

    conn.close()
    elapsed = time.time() - sync_start
    _log(f"Done in {elapsed:.1f}s — {total_rows:,} total rows, {len(results['errors'])} errors")

    return {
        "status": "ok" if not results["errors"] else "partial",
        "form": "ITR",
        "years_synced": results["synced"],
        "years_skipped": results["skipped"],
        "errors": results["errors"],
        "total_rows": total_rows,
    }


def _download_zip(url: str, timeout: int = 120) -> bytes:
    """Download a ZIP file from CVM."""
    resp = requests.get(url, timeout=timeout, stream=True)
    resp.raise_for_status()
    return resp.content


def _parse_and_store(conn: sqlite3.Connection, raw: bytes, year: int, tid: str, verbose: bool = True) -> int:
    """Parse an ITR ZIP and store all rows into the DB."""
    row_count = 0
    empresa_cache: dict[str, int] = {}
    versao_cache: dict[str, int] = {}
    # [v1.7.1] (empresa_id, dt_fim) → flow meses (3/6/9) seen in this ZIP.
    # Populated from DRE/DFC/DVA rows; drives the snapshot re-key pass.
    filing_period: dict[tuple[int, str], int] = {}
    # [v1.2] Track which (empresa_id, dt_fim) periods have been cleared in this
    # sync run. Prevents ghost rows: if a restated filing (VERSAO=2) has fewer
    # rows than the original (VERSAO=1), INSERT OR REPLACE won't delete the
    # stale VERSAO=1 rows. DELETE-before-INSERT per period fixes this.
    # Matches rapinav2's DELETE-then-INSERT pattern (scoped to period, not empresa).
    cleared_periods: set[str] = set()

    def _log(msg: str) -> None:
        if verbose:
            print(f"[itr]   {msg}", file=sys.stderr, flush=True)

    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        csv_files = [f for f in zf.infolist() if f.filename.endswith(".csv")]
        for fidx, info in enumerate(csv_files, 1):
            lower = info.filename.lower()
            if "meta_" in lower or "dicion" in lower:
                continue
            # [v1.0.1 P0] Skip DMPL files — 2D statement (COLUNA_DF) needs schema
            # support. rapinav2 also excludes DMPL for this reason.
            if "dmpl" in lower:
                continue

            _log(f"parsing [{fidx}/{len(csv_files)}] {info.filename}")
            raw_csv = zf.read(info.filename)
            text = raw_csv.decode(CSV_ENCODING, errors="replace")

            reader = csv.DictReader(io.StringIO(text), delimiter=CSV_DELIMITER)
            if not reader.fieldnames:
                continue

            file_rows = 0
            for row in reader:
                file_rows += _process_row(
                    conn, row, year, empresa_cache, versao_cache, cleared_periods,
                    filing_period,
                )
            row_count += file_rows
            _log(f"  {file_rows:,} rows stored")

    # [v1.7.1] Re-key this year's BPA/BPP snapshots into their filing's
    # quarter bucket, then mark the DB (pre-flight reads the marker).
    rekeyed = _rekey_snapshots(conn, filing_period)
    conn.commit()
    conn.execute("PRAGMA user_version = 2")
    if rekeyed:
        _log(f"  re-keyed {rekeyed:,} BPA/BPP snapshot rows to their filing's quarter")

    return row_count


def _rekey_snapshots(
    conn: sqlite3.Connection,
    filing_period: dict[tuple[int, str], int],
) -> int:
    """[v1.7.1] Re-key ITR BPA/BPP snapshot rows to their filing's quarter.

    compute_meses() returns 12 for snapshot rows (DT_INI_EXERC is empty —
    a snapshot has no period). With every quarter's snapshots parked at
    meses=12, the (year, meses) buckets collided (Q1/Q2/Q3 overwrote each
    other) and every consumer looking for quarter buckets 3/6/9 found
    nothing — fetchers._snap() and the bpa/* + bpp/* engines carried
    year-end values forward, so quarterly balance sheets rendered as
    Dec-31 of the prior year.

    The filing's own flow rows define the period: a filing whose DRE/DFC
    covers 3/6/9 months is that quarter's filing, so its BPA/BPP rows
    belong in the same bucket. Fiscal-year filers (quarter-ends in
    May/Aug/Nov) are handled for free — the flow months, not the calendar
    month of data_fim_exerc, drive the bucket. Snapshots of Dec-31 ITR
    filings (no 3/6/9 flow) correctly stay at meses=12.

    Idempotent: only rows still at meses=12 are touched, so re-runs and
    re-syncs (force) are free. Scoped to the filings seen in this run.
    """
    total = 0
    for (emp_id, dt_fim), meses in filing_period.items():
        cur = conn.execute(
            """UPDATE contas SET meses = ?
               WHERE id_empresa = ? AND data_fim_exerc = ?
                 AND data_ini_exerc = '' AND meses = 12""",
            (meses, emp_id, dt_fim),
        )
        if cur.rowcount and cur.rowcount > 0:
            total += cur.rowcount
    return total


def _process_row(
    conn: sqlite3.Connection,
    csv_row: dict[str, str],
    filing_year: int,
    empresa_cache: dict[str, int],
    versao_cache: dict[str, int],
    cleared_periods: set[str],
    filing_period: dict[tuple[int, str], int],
) -> int:
    """Process a single CSV row. Returns 1 if stored, 0 if skipped."""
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

    if not cnpj or not dt_fim or not codigo:
        return 0

    # ano = fiscal year
    try:
        ano = int(dt_fim[:4])
    except (ValueError, IndexError):
        return 0

    # ORDEM_EXERC filter
    if not should_keep_row(ordem, dt_fim):
        return 0

    # Compute meses
    meses = compute_meses(dt_ini, dt_fim)
    if not is_valid_meses(meses):
        return 0

    # VERSAO dedup — keyed on (cnpj, ano, dt_fim) NOT (cnpj, ano).
    # Each quarter (Q1/Q2/Q3) is a separate filing with its own VERSAO number.
    # Keying on just (cnpj, ano) caused Q1/Q3 rows (VERSAO=1) to be dropped
    # when a restated Q2 (VERSAO=2) was processed — silently deleting
    # current-period data.
    try:
        versao = int(versao_str)
    except ValueError:
        versao = 1

    cache_key = f"{cnpj}_{ano}_{dt_fim}"
    if cache_key in versao_cache and versao < versao_cache[cache_key]:
        return 0
    versao_cache[cache_key] = max(versao_cache.get(cache_key, 0), versao)

    # Consolidado
    consolidado = 1 if "CONSOLID" in grupo.upper() else 0

    # Valor
    try:
        valor = float(valor_str)
    except ValueError:
        valor = 0.0

    # Upsert empresa
    empresa_key = f"{cnpj}_{ano}"
    if empresa_key not in empresa_cache:
        conn.execute(
            "INSERT OR IGNORE INTO empresas (cnpj, nome, ano, cd_cvm) VALUES (?, ?, ?, ?)",
            (cnpj, nome, ano, cd_cvm),
        )
        # [v1.28.7] No per-empresa commit: empresas + contas land in the
        # same transaction (committed with the year's batch) — a failed or
        # interrupted ITR year can never leave empresas-without-contas,
        # the state behind the misleading "resolvida no DFP — sem contas
        # nos motores" diagnosis. Same-connection SELECT still sees the
        # uncommitted row.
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
    # filing's rows remain. Matches rapinav2's DELETE-then-INSERT pattern
    # (scoped to period, not whole empresa — safer for partial failures).
    period_key = f"{empresa_id}_{dt_fim}"
    if period_key not in cleared_periods:
        conn.execute(
            "DELETE FROM contas WHERE id_empresa = ? AND data_fim_exerc = ?",
            (empresa_id, dt_fim),
        )
        cleared_periods.add(period_key)

    # [v1.7.1] Record the filing's flow period (3/6/9 months) so the
    # post-parse re-key can move this filing's BPA/BPP snapshots into the
    # matching quarter bucket. setdefault: all flow statements of one
    # filing share the period; first one wins on any disagreement.
    if dt_ini and meses in (3, 6, 9):
        filing_period.setdefault((empresa_id, dt_fim), meses)

    # Upsert conta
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
