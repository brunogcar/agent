"""webui.py — Single-process WebUI entry point.

[WebUI v1.5] One command boots the whole thing:
    python webui.py

Architecture (per LLM review consensus):
  - Extends the existing FastAPI gateway (one process, one port)
  - Jinja2 + HTMX + Alpine.js + Chart.js (no SPA, no build step)
  - Direct skill engine imports (NOT through the MCP dispatcher)
  - SSE for sync progress (NOT WebSocket)
  - CSS variables for themes (3-layer token system)
  - JSON files for i18n (NOT gettext)
  - SQLite WAL mode for concurrent read/write

The WebUI routes are mounted at /webui/* and /api/webui/* on the same
FastAPI app that serves /chat, /task, /ws (the existing MCP gateway).
LM Studio / Claude Desktop continue to use server.py (MCP stdio) —
they're unaffected.

Usage:
    python webui.py                      # default port 8000, host 127.0.0.1
    python webui.py --port 7860          # custom port
    python webui.py --reload             # dev mode (auto-restart on file change)
    python webui.py --no-sync            # skip the startup freshness CHECK
    python webui.py --standalone         # [v2.2.2.2] spin-off smoke mode —
                                         # boots WITHOUT the agent gateway
                                         # mount (SPINOFF.md §6 Phase 1's
                                         # bootstrap-trial proof)
    python webui.py --standalone --sync  # [v2.2.2.3] openai F8 — the smoke
                                         # mode WITH the startup freshness
                                         # check kept on (the explicit
                                         # override; without it the smoke
                                         # boot stays fast and quiet)

Security note [v1.5]: the app is loopback-only by default. To bind a
non-loopback host (--host 0.0.0.0) you must ALSO set WEBUI_ALLOW_LAN=1 —
the gateway routes (/task, /chat, /ws) run agent tools unauthenticated.

Data source note [v1.28.14]: WEBUI_DB_SOURCE=file (the SQLite files under
the ONE resolved data root — WEBUI_DATA_ROOT > MEMORY_ROOT (.env) > cwd
fallback) is the only working mode today; WEBUI_DB_SOURCE=external
(PostgreSQL via WEBUI_DB_URL) is the future migration phase
(docs/webui/SPINOFF.md §9b) and the launcher REFUSES to start on it
until then — fail-loud on purpose: a half-configured external must
never silently read the files (that is the fork scenario the data-root
contract exists to kill).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# ── Bootstrap sys.path (same as server.py) ──────────────────────────────────
_AGENT_ROOT = Path(__file__).resolve().parent
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))


def _data_source_gate() -> int:
    """[v1.28.14] Validate the DB source contract BEFORE anything touches
    the data (SPINOFF.md §9b). Returns 0 to proceed; 2 = refuse (the exit
    code uvicorn never sees because we exit first — fail-loud beats a
    half-configured start)."""
    from data_sources._base.catalog import DB_SOURCE_EXTERNAL, db_source, db_url_masked
    try:
        source, url = db_source()
    except ValueError as e:
        print(f"[startup] ERRO: {e}", file=sys.stderr)
        return 2
    if source == DB_SOURCE_EXTERNAL:
        print("[startup] ERRO: WEBUI_DB_SOURCE=external — a leitura externa "
              "(PostgreSQL) chega com a fase de migração "
              "(docs/webui/SPINOFF.md §9b); hoje o WebUI lê os arquivos "
              "SQLite. Use WEBUI_DB_SOURCE=file para iniciar.",
              file=sys.stderr)
        return 2
    if url:
        print(f"[startup] AVISO: WEBUI_DB_URL definido ({db_url_masked(url)}) "
              "mas WEBUI_DB_SOURCE=file — a URL fica guardada para a fase "
              "de migração (docs/webui/SPINOFF.md §9b); as leituras seguem "
              "nos arquivos SQLite.", file=sys.stderr)
    return 0


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Brazilian Financial Data WebUI")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Dev mode: auto-restart on file change")
    parser.add_argument("--no-sync", action="store_true", help="Skip startup freshness check / auto-sync")
    parser.add_argument("--sync", action="store_true",
                        help="[v2.2.2.3] openai F8 — keep the startup "
                             "freshness check ON even in --standalone "
                             "smoke mode (the explicit override; the "
                             "smoke boot defaults to no-sync)")
    parser.add_argument("--standalone", action="store_true",
                        help="[v2.2.2.2] Spin-off smoke mode (SPINOFF.md "
                             "§6 Phase 1): boot WITHOUT the agent gateway "
                             "mount — the §4.1 cut line dropped exactly as "
                             "the spin-off drops it (loopback; no-sync "
                             "unless --sync overrides).")
    args = parser.parse_args()

    # ── [v2.2.2.2] The standalone smoke flag → the env channel the
    # factory-mode app actually sees (same pattern as --no-sync: with
    # --reload the app runs in a child process — an env var is the one
    # channel that survives both). webui/app.py skips the gateway
    # mount when it reads WEBUI_STANDALONE=1; the default mount is
    # untouched.
    # [v2.2.2.3] openai F8 — the sync contract is EXPLICIT: standalone
    # boots smoke-quiet (no freshness walk) by default; --no-sync
    # agrees; --sync is the ONE override that keeps the check on.
    # (The v2.2.2.2 comment said "unless the operator explicitly asked"
    # — but no flag existed to ask; --sync is that flag now.)
    if args.standalone:
        os.environ["WEBUI_STANDALONE"] = "1"
        if not args.sync:
            # the smoke run wants a fast, quiet boot (no freshness
            # walk) unless the operator explicitly asked for it
            os.environ["WEBUI_NO_SYNC"] = "1"

    try:
        import uvicorn
    except ImportError:
        print("uvicorn not installed. Run: pip install uvicorn fastapi", file=sys.stderr)
        raise SystemExit(1)

    # ── [v1.28.14] The DB source gate — BEFORE any data access ───────────
    if (rc := _data_source_gate()) != 0:
        raise SystemExit(rc)

    # ── Critical: SQLite WAL mode BEFORE any request ────────────────────────
    # Concurrent reads (WebUI) + background sync writes need WAL or you get
    # `database is locked`. Idempotent — safe to run on every startup.
    # [v1.28.14] The root comes from the ONE catalog chain now — the wave-2
    # external reviews proved the launcher's WAL pass walked
    # core.config's root while the engines honored WEBUI_DATA_ROOT: the WAL
    # setup could scan a DIFFERENT tree than the app reads/writes.
    try:
        from core.db_wal import enable_wal_on_all_dbs
        from data_sources._base.catalog import resolve_data_root
        _wal_root, _root_label = resolve_data_root()
        enabled, already, failed = enable_wal_on_all_dbs(
            memory_root=_wal_root)
        print(f"[startup] SQLite WAL: {enabled} enabled, {already} already "
              f"WAL, {failed} failed (root: {_wal_root})", file=sys.stderr)
        if failed:
            print(f"[startup] WARNING: {failed} DBs failed WAL setup (may be read-only or locked)",
                  file=sys.stderr)
    except Exception as e:
        print(f"[startup] WARNING: WAL setup failed: {e}", file=sys.stderr)

    # ── Launch ────────────────────────────────────────────────────────────────
    # [WebUI v1.5] --no-sync must reach create_app(), but uvicorn factory
    # mode (factory=True + import string) can't take arguments — and with
    # --reload the app runs in a child process. An env var is the one channel
    # that survives both. Consumer: webui/app.py::lifespan.
    if args.no_sync:
        os.environ["WEBUI_NO_SYNC"] = "1"
    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    if args.host not in ("127.0.0.1", "localhost", "::1") and os.environ.get("WEBUI_ALLOW_LAN") != "1":
        print("[startup] WARNING: non-loopback bind requires WEBUI_ALLOW_LAN=1 — "
              "TrustedHostMiddleware will reject requests. The gateway routes "
              "(/task, /chat, /ws) run agent tools unauthenticated.", file=sys.stderr)
    print(f"[startup] WebUI on http://{display_host}:{args.port}", file=sys.stderr)
    print(f"[startup] Docs:   http://{display_host}:{args.port}/docs", file=sys.stderr)
    print(f"[startup] WebUI:  http://{display_host}:{args.port}/webui", file=sys.stderr)
    print(f"[startup] Startup freshness check: {'disabled' if args.no_sync else 'enabled'}", file=sys.stderr)

    uvicorn.run(
        "webui.app:create_app",
        host=args.host,
        port=args.port,
        factory=True,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
