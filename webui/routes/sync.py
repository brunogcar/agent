"""webui/routes/sync.py — sync status + SSE stream.

[WebUI v1] Server-Sent Events for sync progress. Per LLM consensus (9/9
reviewers): SSE, NOT WebSocket. One-way server→client, auto-reconnects,
works through proxies, no protocol library.

[WebUI v1.5] HARDENING (sync-page repair):
  - /status now returns an HTML PARTIAL (partials/sync_status.html) — the
    old JSON response was swapped into the page with hx-swap=innerHTML,
    painting raw JSON on the Sync page and Dashboard ribbon. /status.json
    keeps the JSON shape for programmatic use.
  - POST /{source} validates against the sync_guard allow-list (400 +
    PT-BR message for unknown sources) and returns the job dict (including
    the already-running dedupe case).
  - /stream sends an explicit retry: 3000 so the reconnect interval is
    visible in the contract.

[WebUI v1.19] /box — the COMPACT status box for the Painel's bottom slot
  (the dashboard no longer renders the full table at the top; the Sincronização
  page keeps the full panel). Same freshness pass, same table partial
  inside a collapsed <details> whose summary carries the overall count.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from webui.i18n import negotiate_locale, t
from webui.services.sync import SyncService, syncable_sources
from webui.templating import templates
# [v2.1.15.7] the freshness family's own tz-aware parser (UTC → local)
# — one definition of the timestamp, shared with the staleness math.
from skills._base.sync_guard import _parse_sync_ts

router = APIRouter(prefix="/api/webui/sync", tags=["webui-sync"])

_sync_service = SyncService()


def _fmt_ts(ts: str) -> str:
    """ISO timestamp → DD/MM/YYYY HH:MM (pt-BR).

    [v2.1.15.7] THE SAME-TIME DIFFERENT-HOURS BUG (the user's report:
    sources synced at the same moment read "10:55 / 10:55 / 13:55"):
    the freshness read normalizes via sync_guard._parse_sync_ts (the
    DDM + index engines stamp UTC "+00:00"; CVM/BCB/derivatives stamp
    local naive) but the DISPLAY formatted the raw string — the
    UTC-stamped rows read +3h ahead of their local-naive twins on the
    Último Sync column. Every stamp now flows through the SAME tz-aware
    parser the staleness math uses: UTC → local, then format.
    """
    if not ts:
        return "—"
    dt = _parse_sync_ts(ts)
    if dt is None:
        return ts
    return dt.strftime("%d/%m/%Y %H:%M")


def _bdrx_seed_note() -> str:
    """[v2.1.14] The live BDRX seed disclosure for the b3_dividends row
    (roadmap): how many constituents the dividends bulk sync seeds from —
    an OFFLINE index.db read (sync_engine._bdrx_tickers, the same list
    sync_all unions its targets with). try/except guards: a broken
    index db must never break the status table ("BDRX indisponível" is
    the honest worst case, the same wording the BDRs subtab wears)."""
    try:
        from data_sources.b3.dividends.sync_engine import _bdrx_tickers
        tks = _bdrx_tickers()
    except Exception:
        tks = []
    if tks:
        return f"semente BDRX: {len(tks)} tickers"
    return "BDRX indisponível"


def _status_rows() -> list[dict]:
    """Freshness rows for the status partial (source, badge, last sync)."""
    fresh = _sync_service.freshness()
    syncable = set(syncable_sources())
    rows = []
    for source, info in fresh.items():
        row = {
            "source": source,
            "last_sync": _fmt_ts(info.get("last_sync", "")),
            "stale": bool(info.get("stale")),
            "can_sync": source in syncable,
        }
        # [v2.1.14] The b3_dividends row carries the live BDRX seed
        # count as a muted line under it (the partial renders row.note)
        # — the coverage the bulk sync will run with, visible before
        # the first click.
        if source == "b3_dividends":
            row["note"] = _bdrx_seed_note()
        rows.append(row)
    return rows


@router.get("/status", response_class=HTMLResponse)
async def sync_status(request: Request):
    """Freshness table — HTML partial for HTMX swap (Sync page + Dashboard)."""
    return templates.TemplateResponse(
        request,
        "partials/sync_status.html",
        {"rows": _status_rows()},
    )


@router.get("/box", response_class=HTMLResponse)
async def sync_box(request: Request):
    """[v1.19] Compact sync status box — the Painel's bottom slot.

    Collapsed <details>: the summary line carries the overall freshness
    count; expanding reveals the same freshness table partial plus the
    link to the Sincronização page (the full panel with the live SSE log
    stays there). Same 30s refresh cadence the old dashboard ribbon used.
    """
    locale = negotiate_locale(
        query_lang=request.query_params.get("lang"),
        cookie_lang=request.cookies.get("webui_locale"),
        accept_header=request.headers.get("accept-language", ""),
    )
    rows = _status_rows()
    return templates.TemplateResponse(
        request,
        "partials/sync_box.html",
        {
            "rows": rows,
            "total": len(rows),
            "fresh_count": sum(1 for r in rows if not r["stale"]),
            "stale_count": sum(1 for r in rows if r["stale"]),
            "t": lambda key, **fmt: t(key, locale=locale, **fmt),
        },
    )


@router.get("/status.json")
async def sync_status_json():
    """Freshness snapshot — JSON (programmatic use)."""
    return JSONResponse(_sync_service.freshness())


@router.post("/all")
async def trigger_sync_all(force: bool = False):
    """[v1.5 fix1] Trigger background syncs for every syncable source.

    Stale sources only by default (fresh within the sync.stale_hours window
    are skipped) — one click brings everything up to date without
    re-downloading data that is current.
    [v2.0.10] ``?force=1`` syncs EVERY source regardless of freshness (the
    user's ask: "option on sync page to force sync" — the 24h window kept
    answering "Tudo atualizado" right after a sync, with no way to re-run
    a source on demand). The per-source buttons always forced; now the
    bulk button can too.
    Returns {started: [jobs], skipped_fresh, already_running, total_sources}.

    NOTE: this route MUST stay ABOVE POST /{source} — Starlette matches in
    registration order, and "/all" would otherwise be captured as a source
    name and rejected with 400.
    """
    return JSONResponse(_sync_service.trigger_sync_all(stale_only=not force))


@router.post("/{source}")
async def trigger_sync(source: str):
    """Trigger a background sync for one source. Returns the job dict.

    400 + PT-BR message for sources outside the sync_guard allow-list.
    A second click while a sync is running returns the existing job with
    already_running=True (no duplicate concurrent syncs).
    """
    try:
        job = _sync_service.trigger_sync(source)
    except ValueError:
        return JSONResponse(
            {"_error": f"Fonte de dados desconhecida: '{source}'"},
            status_code=400,
        )
    return JSONResponse(job)


@router.get("/stream")
async def sync_stream(request: Request):
    """SSE stream of sync events. Auto-reconnects on disconnect."""
    queue = _sync_service.subscribe()

    async def event_generator():
        try:
            # Explicit reconnect interval (ms) — makes the contract visible.
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    # Send keepalive comment (prevents proxy timeout)
                    yield ": keepalive\n\n"
        finally:
            _sync_service.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable nginx proxy buffering
        },
    )
