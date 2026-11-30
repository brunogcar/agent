"""data_sources/_base/catalog.py — Cross-domain SQLite catalog helpers.

Shared infrastructure for all data_source domains (bcb, b3, cvm, ddm).
Centralizes the connect/db_path/data_dir pattern that was duplicated
across 4 domains (7+ copies of the same 18-line connect() function).

[Phase 4 C1] Extracted per code review — the catalog layer is the only
genuinely cross-domain concern (SQLite connection plumbing). Sync/fetcher
patterns stay domain-specific (DDM scrapes HTML, CVM downloads ZIPs, etc.).

[Phase 4 C4] Adopted by all 4 domains (DDM, BCB, B3, CVM). The per-domain
`*_data_dir()` / `*_db_path()` / `connect_*()` helpers are now thin
wrappers that delegate to `data_dir(domain)` / `connect(...)` here.

Functions:
  - data_dir(domain)     -> Path  (memory_db/<domain>/ via cfg.memory_root)
  - db_path(domain, filename) -> Path
  - connect(path, source_name, read_only=True) -> sqlite3.Connection
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path


def data_root_source() -> str:
    """[v1.28.12] Which resolution rule wins for the data root — the
    preflight panel shows this so a cwd-fallback root is VISIBLE, not
    silent. Returns one of ``env`` / ``agent-config`` / ``cwd-fallback``.

    External review proved the fork scenario: run from a directory with
    no ``memory_db/`` and the cwd fallback mkdirs a fresh EMPTY tree —
    the app then shows empty pages, and a sync writes to a FORKED set of
    DBs. The fallback stays (standalone scripts without the agent
    package rely on it) but it is never silent again.
    """
    if os.environ.get("WEBUI_DATA_ROOT"):
        return "env"
    try:
        from core.config import cfg  # noqa: F401
        return "agent-config"
    except Exception:
        return "cwd-fallback"


def data_dir(domain: str) -> Path:
    """Return the data directory for a domain.

    Resolution order:
      1. ``WEBUI_DATA_ROOT`` env var — the explicit, fail-closed knob
         ([v1.28.12] the standalone spin-off's documented data root; it
         beats everything so a wrong cwd/env can never shadow it).
      2. ``core.config.cfg.memory_root / <domain>`` (canonical — always
         set in production via ``MEMORY_ROOT`` env var, defaults to
         ``<agent_root>/memory_db``).
      3. ``cwd / "memory_db" / <domain>`` (fallback when ``core.config``
         can't be imported — e.g. standalone scripts without the agent
         package on sys.path). [v1.28.12] The fallback now WARNS LOUDLY
         on first use: a cwd-resolved root is the #1 silent-DB-fork
         risk (empty app, forked syncs) and must never pass silently.

    Creates the directory if it doesn't exist (idempotent — safe to call on
    every read or write path).

    [Phase 4 C4 bugfix] Previously this consulted a ``MEMORY_DB_ROOT`` env
    var that was never set anywhere in the repo — meaning tests that
    patched ``cfg.memory_root = tmp_path`` were silently ignored by this
    function. Now it consults ``cfg.memory_root`` (the same source every
    domain already uses), so the resolution chain is unified across DDM /
    BCB / B3 / CVM.
    """
    env_root = os.environ.get("WEBUI_DATA_ROOT")
    if env_root:
        d = Path(env_root) / domain
        d.mkdir(parents=True, exist_ok=True)
        return d
    try:
        from core.config import cfg
        memory_root = getattr(cfg, "memory_root", None)
    except Exception:
        memory_root = None
    if memory_root:
        d = Path(memory_root) / domain
        d.mkdir(parents=True, exist_ok=True)
        return d
    # the last resort: warn LOUDLY, once per process (a silent cwd root
    # is how the DBs fork — see data_root_source's docstring)
    if not getattr(data_dir, "_warned_cwd_fallback", False):
        data_dir._warned_cwd_fallback = True  # type: ignore[attr-defined]
        print(
            "[data_sources] AVISO: core.config indisponível — resolvendo o "
            "data root a partir do DIRETÓRIO ATUAL (" + str(Path.cwd() /
                                                             "memory_db") +
            "). Set WEBUI_DATA_ROOT para fixar o caminho. Um cwd errado "
            "significa DBs vazios/forkados — veja docs/webui/SPINOFF.md.",
            file=sys.stderr)
    d = Path.cwd() / "memory_db" / domain
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path(domain: str, filename: str) -> Path:
    """Return the path to <domain>/<filename> in the data root."""
    return data_dir(domain) / filename


def connect(path: Path, source_name: str, read_only: bool = True) -> sqlite3.Connection:
    """Open a SQLite connection with the standard mode=ro pattern.

    Args:
        path:        Full path to the .db file.
        source_name: Human-readable name for error messages (e.g. "sgs").
        read_only:   True uses SQLite URI mode=ro (fails if DB missing).
                     False opens (or creates) the DB for writes.

    Returns a sqlite3.Connection with row_factory = sqlite3.Row.
    """
    if not path.exists():
        if read_only:
            raise FileNotFoundError(
                f"{source_name} database not found at {path}. Run sync first."
            )
        # For write mode, create the parent dir if needed.
        path.parent.mkdir(parents=True, exist_ok=True)

    if read_only:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn
