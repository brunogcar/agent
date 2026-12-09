"""data_sources/bcb/sgs/fetcher.py -- HTTP fetcher for BCB SGS API.

[v2.2.0.5] THE ODATA MIGRATION (BCB Comunicado Nº 46.468, 09/12/2026):
the new SGS platform goes live 15/12/2026 with an OData service; the old
SOAP service dies 15/01/2027. This project never spoke SOAP -- it spoke
the BCData REST facade (api.bcb.gov.br), which has no announced sunset,
but the round wires BOTH transports behind ONE fetch contract so the
calendar cannot break the sync:

  TRANSPORT "odata"  (NEW — https://www3.bcb.gov.br/sgspub/rest/odata):
    /sgs/{code}/valores?dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY&$format=json
    /sgs/{code}/valores/ultimos/{n}?$format=json
    /sgs?@nome={query}&$format=json   (full-catalog search — search_remote)
    Response: {"value":[{"data":"DD/MM/YYYY","valor":"<string>"}, ...]}
    (the parser also accepts a bare list, ISO dates and numeric values --
    the production shape ships 15/12/2026 and this boundary is
    shape-tolerant on purpose; see _extract_rows/_normalize_date).

  TRANSPORT "legacy" (BCData REST — the pre-migration path, unchanged):
    https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados
    ?formato=json&dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY
    Limits since 26/03/2025: date filters REQUIRED; window capped at
    10 YEARS per request; /ultimos capped at 20 values. Windows above
    the cap are AUTO-SPLIT into ~9.9-year chunks and merged (dedup by
    ref_date) -- a full-history sync never depends on the cap.

TRANSPORT POLICY (AGENT_SGS_TRANSPORT, default "auto"):
  auto   -> calendar-gated: before 15/12/2026 the gate is closed and
            legacy runs alone (no wasted 404s); from 15/12/2026 OData is
            tried first and, on an availability failure (404/405/501/
            502/503/504, connect/timeout, invalid JSON/shape), the call
            falls back to legacy ONCE and OData goes "suspect" for 1h
            (subsequent calls go straight to legacy; the fetch after
            the cooldown re-probes OData -- that is how the switch lands
            by itself). The fallback is BIDIRECTIONAL: a legacy failure
            with the gate open retries the window on OData once -- if
            the BCData facade ever shares the old platform's fate, auto
            keeps serving from whichever endpoint lives.
  odata  -> OData only (errors are errors -- for testing the platform).
  legacy -> BCData only (the pre-migration behavior).

Handles (unchanged contracts):
  - Strict date normalization: DD/MM/YYYY (BCB format) -> YYYY-MM-DD at
    the ingest boundary (cnpj_digits-style pattern - never store raw
    DD/MM/YYYY). ISO dates from OData responses normalize too.
  - String -> float parsing (BCB returns `valor` as STRING; the parser
    handles dot AND comma decimals, plus JSON numbers).
  - Thread-safe in-memory cache (5-min TTL, Lock-guarded).
  - Concurrency limiting via a Semaphore(5) - mirrors brapi v1.1 pattern.
  - fetch_series()/fetch_series_concurrent() return the SAME shape as
    before, plus a "transport" field on ok results (additive; callers
    that check .get("status") are unaffected).

NO local database writes - this module only fetches. sync_engine.py stores.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from data_sources.bcb.sgs.catalog import (
    LEGACY_WINDOW_YEARS,
    ODATA_LIVE_DATE,
    odata_search_url,
    odata_values_url,
    series_url,
)

# 5-minute cache TTL. BCB publishes daily series once per business day, so 5min
# is well within the freshness window. Cache is per-series + per-window and
# TRANSPORT-AGNOSTIC (same data whichever endpoint served it).
_CACHE_TTL = 300

_cache: dict[str, tuple[object, float]] = {}

# Thread-safety primitives (mirror brapi fetcher):
#   _cache_lock             - guards all reads/writes to the _cache dict
#   _concurrency_semaphore  - caps in-flight HTTP requests to 5 (BCB has no
#                             documented rate limit; this is conservative)
_cache_lock = threading.Lock()
_concurrency_semaphore = threading.Semaphore(5)

# ── [v2.2.0.5] Transport state ─────────────────────────────────────────────
#
# _transport_state is the sticky probe book (guarded by its own lock; read
# by transport_status() for the preflight panel WITHOUT any network I/O):
#   suspect_until  - epoch seconds; while now < suspect_until, auto skips
#                    OData (an availability failure fired recently). The
#                    fetch after the cooldown re-probes -- the switch to
#                    the new platform lands by itself, no restart needed.
#   failures       - how many OData availability failures led to suspect
#   last_transport - what actually served the last successful fetch
#                    (None before the first fetch in this process)
#
_ODATA_REPROBE_AFTER = 3600.0  # seconds an OData failure stays suspect

_transport_state: dict = {
    "suspect_until": 0.0,
    "failures": 0,
    "last_transport": None,
}
_transport_lock = threading.Lock()

# HTTP status codes that mean "the OData service is not there (yet)" --
# availability failures mark OData suspect and fall back in auto mode.
# Other errors (400/500/…) fall back for THIS call but do NOT mark
# suspect: a bad parameter is not a dead service, and the next call
# tries OData again.
_ODATA_UNAVAILABLE = {404, 405, 501, 502, 503, 504}

# A modest UA for both transports (some WAFs dislike the bare httpx
# default; the legacy API ignores it, the new platform may log it).
_HEADERS = {"Accept": "application/json",
            "User-Agent": "brunogcar-agent-webui/2.2 (sgs; +https://github.com/brunogcar/agent)"}


def _progress(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def transport_mode() -> str:
    """[v2.2.0.5] The configured transport: AGENT_SGS_TRANSPORT env var.

    Values: "auto" (default) | "odata" | "legacy". Invalid values fall
    back to "auto" (a typo must not silently pin a dead transport).
    """
    mode = (os.environ.get("AGENT_SGS_TRANSPORT") or "auto").strip().lower()
    return mode if mode in ("auto", "odata", "legacy") else "auto"


def _calendar_gate_open() -> bool:
    """True once the new platform's calendar says OData is live.

    Before 15/12/2026 (Comunicado Nº 46.468) the OData service does not
    exist -- auto mode saves the guaranteed-404 and goes straight to
    legacy. Pinned "odata" ignores the gate (operator testing); the gate
    only optimizes the AUTO path. Clock: local date (the launch is a
    Brazilian calendar event -- a UTC late-evening 14/12 does not burn
    probes for a date that has already turned in São Paulo).
    """
    try:
        live = datetime.strptime(ODATA_LIVE_DATE, "%Y-%m-%d").date()
    except ValueError:
        return True  # a malformed constant must never pin legacy forever
    return datetime.now().date() >= live


def transport_status() -> dict:
    """Read-only transport snapshot for the preflight panel (NO network).

    Pure local reads: env config + the sticky state + the calendar. The
    preflight side-effect policy ("diagnostics never mutate") holds.
    """
    with _transport_lock:
        suspect_until = _transport_state["suspect_until"]
        failures = _transport_state["failures"]
        last = _transport_state["last_transport"]
    return {
        "mode": transport_mode(),
        "gate_open": _calendar_gate_open(),
        "suspect": suspect_until > time.time(),
        "suspect_until": suspect_until,
        "failures": failures,
        "last_transport": last,
    }


def reset_transport_state() -> None:
    """Reset the sticky probe state (tests + manual re-probe)."""
    with _transport_lock:
        _transport_state.update({"suspect_until": 0.0, "failures": 0,
                                 "last_transport": None})


def _odata_suspect() -> bool:
    with _transport_lock:
        return _transport_state["suspect_until"] > time.time()


def _mark_odata_suspect() -> None:
    """OData was unavailable -> auto skips it for the cooldown window."""
    with _transport_lock:
        _transport_state["suspect_until"] = time.time() + _ODATA_REPROBE_AFTER
        _transport_state["failures"] += 1


def _mark_transport_used(which: str) -> None:
    with _transport_lock:
        _transport_state["last_transport"] = which


def _pick_transport() -> str:
    """Resolve the transport for THIS fetch under the current mode.

    auto: OData when the calendar gate is open AND it is not suspect;
    legacy otherwise. odata/legacy: pinned, no gate, no suspect.
    """
    mode = transport_mode()
    if mode in ("odata", "legacy"):
        return mode
    if _odata_suspect() or not _calendar_gate_open():
        return "legacy"
    return "odata"


def _normalize_date(dmy: str) -> str:
    """Normalize a BCB date to YYYY-MM-DD.

    Legacy returns DD/MM/YYYY strings. The OData service may return the
    same DD/MM/YYYY (its documented shape) or ISO dates (OData
    Edm.Date/DateTimeOffset convention) -- both normalize here so
    nothing downstream ever sees a raw BCB date format.

    Returns "" if the input is empty or unparseable.
    """
    if not dmy:
        return ""
    s = str(dmy).strip()
    if "T" in s:                      # ISO datetime ("2026-12-08T00:00:00Z")
        s = s.split("T", 1)[0]
    if "-" in s and len(s) >= 10:      # already ISO ("2026-12-08")
        try:
            datetime.strptime(s[:10], "%Y-%m-%d")
            return s[:10]
        except ValueError:
            pass
    try:                              # legacy DD/MM/YYYY
        dt = datetime.strptime(s, "%d/%m/%Y")
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return ""


def _parse_value(raw) -> float | None:
    """Parse BCB `valor` (string) -> float.

    [v2.0 fix] BCB SGS API returns values with DOT decimal separator (e.g.
    "14.00"), NOT Brazilian comma format. The old code used parse_brl()
    which treats "." as thousands separator → "14.00" became 1400.0 (wrong).
    Fix: use float() directly with comma→dot replacement. This handles
    both "14.00" (dot) and "14,00" (comma) correctly -- and JSON numbers
    (OData may serve those) pass straight through.
    """
    if raw is None or raw == "":
        return None
    try:
        return float(str(raw).replace(",", "."))
    except (ValueError, TypeError):
        return None


def _extract_rows(payload) -> list | None:
    """Shape-tolerant row extraction.

    Legacy BCData returns a bare JSON array; OData wraps the array in
    {"value": [...]} (older OData stacks used {"d": [...]}). A JSON
    string body ("Value(s) not found...") is NOT a row set -> None so
    the caller can classify it. Anything else -> None too (the caller
    decides error vs not_found).
    """
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("value", "d", "rows"):
            inner = payload.get(key)
            if isinstance(inner, list):
                return inner
    return None


def _looks_not_found(payload) -> bool:
    """True when the payload reads as BCB's series-not-found reply.

    Legacy answers unknown series with a JSON string body ("Value(s)
    not found ..."). Only the string-body shape counts as not_found --
    an OData error OBJECT is a service error (the caller falls back in
    auto mode), never a silent "series missing" verdict.
    """
    if isinstance(payload, str):
        low = payload.lower()
        return "not found" in low or "não encontrada" in low
    return False


def _window_chunks(start: str, end: str) -> list[tuple[str, str]]:
    """Split [start, end] into chunks of <= LEGACY_WINDOW_YEARS.

    BCB caps the JSON window at 10 years per request (since 26/03/2025).
    3600-day chunks (~9.86y) stay under the cap in leap-year edge
    cases; chunks are contiguous (each day belongs to exactly one
    chunk, inclusive boundaries) so nothing is lost or duplicated.
    Windows within the cap come back as ONE chunk -- the common path
    (5-year default, incremental syncs) never splits.
    """
    try:
        s = datetime.strptime(start, "%Y-%m-%d")
        e = datetime.strptime(end, "%Y-%m-%d")
    except ValueError:
        return [(start, end)]  # unparseable dates: let the endpoint judge

    chunk_days = LEGACY_WINDOW_YEARS * 360  # 3600d ≈ 9.86y — safe under 10y
    if (e - s).days <= chunk_days:
        return [(start, end)]

    chunks: list[tuple[str, str]] = []
    cur = s
    while cur < e:
        nxt = min(cur + timedelta(days=chunk_days), e)
        chunks.append((cur.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d")))
        cur = nxt + timedelta(days=1)
    return chunks or [(start, end)]


def _dmy(iso: str) -> str:
    """YYYY-MM-DD -> DD/MM/YYYY (both BCB transports speak this in params)."""
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso


def _http_get(url: str, params: dict | None = None) -> httpx.Response:
    """One GET through the semaphore (all transports share it)."""
    with _concurrency_semaphore:
        return httpx.get(url, params=params, headers=_HEADERS,
                          timeout=30, follow_redirects=True)


# ── [v2.2.0.5] Transport call-outs (one window each) ───────────────────────
#
# _fetch_legacy/_fetch_odata raise httpx errors (and ValueError on a
# non-JSON body) upward -- the caller classifies them; both return the
# raw parsed payload. The normalization (_extract_rows -> observations)
# is shared.

def _fetch_legacy(code: int, start: str, end: str) -> object:
    """Legacy BCData REST call for one window (params as pre-migration)."""
    params = {
        "formato": "json",
        "dataInicial": _dmy(start),
        "dataFinal": _dmy(end),
    }
    resp = _http_get(series_url(code), params=params)
    resp.raise_for_status()
    return resp.json()


def _fetch_odata(code: int, start: str, end: str) -> object:
    """OData call for one window.

    The query string is hand-built so `$format=json` stays literal ($
    must NOT be percent-encoded; httpx's param encoder would send %24);
    dates are percent-encoded per RFC (the same encoding httpx applies
    to the legacy params).
    """
    url = (f"{odata_values_url(code)}"
           f"?dataInicial={quote(_dmy(start), safe='')}&dataFinal={quote(_dmy(end), safe='')}"
           f"&$format=json")
    resp = _http_get(url)
    resp.raise_for_status()
    return resp.json()


def _rows_to_observations(rows: list) -> list[dict]:
    """Normalize raw rows -> [{"ref_date", "value"}, ...] (shared path)."""
    observations = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ref_date = _normalize_date(row.get("data") or row.get("dataValor") or "")
        value = _parse_value(row.get("valor", row.get("valorStr")))
        if not ref_date:
            continue  # skip rows with unparseable dates
        observations.append({"ref_date": ref_date, "value": value})
    return observations


def _fetch_full(code: int, chunks: list[tuple[str, str]],
                transport: str) -> dict:
    """Run the whole (already split) window on ONE transport, no fallback.

    The shared engine for the primary walk and both fallback directions
    (auto mode hops at most ONCE per fetch -- no ping-pong). Merges
    chunk results dedup-by-ref_date; a not_found payload anywhere ends
    the walk as not_found (the series does not exist on that service).
    Caching is NOT done here -- fetch_series owns the cache (the key
    must stay the CALLER's original params, not the resolved window,
    or default-window fetches would never hit).
    """
    merged: dict[str, float | None] = {}
    try:
        for c_start, c_end in chunks:
            if transport == "odata":
                payload = _fetch_odata(code, c_start, c_end)
            else:
                payload = _fetch_legacy(code, c_start, c_end)
            if _looks_not_found(payload):
                return {"status": "not_found", "code": code,
                        "error": f"No data for series {code}"}
            rows = _extract_rows(payload)
            if rows is None:
                # An OData error OBJECT (HTTP 200 + {"error": …}) is a
                # service error, not a missing series — it routes to the
                # auto fallback like any other odata failure.
                if isinstance(payload, dict) and isinstance(
                        payload.get("error"), (dict, str)):
                    err = payload["error"]
                    detail = (err.get("message") if isinstance(err, dict)
                             else str(err))
                    return {"status": "error", "code": code,
                            "transport": transport, "http_status": None,
                            "error": f"bcb.sgs ({transport}): {detail}"}
                # Unusable shape otherwise. In auto mode an OData
                # surprise is exactly what the fallback exists for;
                # pinned modes keep the pre-migration not_found verdict.
                if transport == "odata" and transport_mode() == "auto":
                    raise httpx.HTTPError(
                        "odata payload shape not recognized "
                        f"({type(payload).__name__})")
                return {"status": "not_found", "code": code,
                        "error": f"No data for series {code}"}
            for obs in _rows_to_observations(rows):
                merged[obs["ref_date"]] = obs["value"]
    except (httpx.HTTPError, ValueError) as e:
        status = _http_status(e)
        if transport == "odata":
            return {"status": "error", "code": code, "transport": "odata",
                    "http_status": status, "error": f"bcb.sgs (odata): {e}"}
        return {"status": "error", "code": code,
                "http_status": status, "error": f"bcb.sgs: {e}"}

    observations = [{"ref_date": d, "value": merged[d]}
                    for d in sorted(merged)]
    _mark_transport_used(transport)
    return {"status": "ok", "code": code, "count": len(observations),
            "observations": observations, "synced_at": _now_iso(),
            "transport": transport}


def _http_status(e: Exception) -> int | None:
    """HTTP status behind an httpx error (None for connect/parse errors)."""
    return getattr(getattr(e, "response", None), "status_code", None)


def fetch_series(code: int, start: str = "", end: str = "",
                 force: bool = False) -> dict:
    """Fetch observations for a series between start/end (YYYY-MM-DD).

    Args:
        code:  BCB SGS series code (e.g. 11 = Selic diaria).
        start: Start date YYYY-MM-DD (optional - empty = ~5 years back).
        end:   End date YYYY-MM-DD (optional - empty = today).
        force: Bypass cache.

    Returns:
        {"status": "ok", "code": <int>, "count": <int>,
         "observations": [{"ref_date": "YYYY-MM-DD", "value": <float>}, ...],
         "transport": "odata"|"legacy"}
        (the "transport" key is [v2.2.0.5]-additive; error/not_found
        shapes are unchanged from the pre-migration contract)
    """
    cache_key = f"series:{code}:{start}:{end}"

    with _cache_lock:
        if not force and cache_key in _cache:
            data, ts = _cache[cache_key]
            if time.time() - ts < _CACHE_TTL:
                return data

    # [v4] ALWAYS include date params - the legacy BCB API returns 406
    # Not Acceptable for daily series when no date range is specified.
    now = datetime.now()
    if not end:
        end = now.strftime("%Y-%m-%d")
    if not start:
        # [v4 P1] Use timedelta, not .replace(year=...), to avoid Feb 29 crash
        start = (now - timedelta(days=5 * 365)).strftime("%Y-%m-%d")

    # [v2.2.0.5] Windows above the legacy 10y cap split into chunks;
    # both transports run the SAME chunks (OData window limits are
    # undocumented until 15/12/2026 -- one splitter, no surprises).
    chunks = _window_chunks(start, end)

    transport = _pick_transport()
    _progress(f"[bcb.sgs] Fetching series {code} via {transport} "
              f"({start} -> {end}"
              + (f", {len(chunks)} chunks" if len(chunks) > 1 else "")
              + ")")

    try:
        result = _fetch_full(code, chunks, transport)
    except Exception as e:  # _fetch_full guards its own; belt for callers
        return {"status": "error", "code": code, "error": f"bcb.sgs: {e}"}

    if result.get("status") == "ok":
        with _cache_lock:
            _cache[cache_key] = (result, time.time())
        return result
    if result.get("status") == "not_found":
        return result  # the series does not exist -- final

    # status == "error" -- one fallback hop in auto mode, none when pinned.
    mode = transport_mode()
    if mode != "auto":
        return result
    if transport == "odata":
        status = result.get("http_status")
        if status is None or status in _ODATA_UNAVAILABLE:
            _mark_odata_suspect()
        _progress(f"[bcb.sgs] odata unavailable — falling back to legacy "
                  f"for series {code}")
        fallback = _fetch_full(code, chunks, "legacy")
    else:
        # legacy failed in auto: the reverse hop. Only when the calendar
        # says OData exists (pre-15/12 a 404 would be certain).
        if not _calendar_gate_open():
            return result
        _progress(f"[bcb.sgs] legacy failed — retrying series {code} "
                  f"via odata")
        fallback = _fetch_full(code, chunks, "odata")

    if fallback.get("status") == "ok":
        with _cache_lock:
            _cache[cache_key] = (fallback, time.time())
    return fallback


# ── [v2.2.0.5] The NEW capability: full-catalog OData search ────────────────

# Field-name candidates for the search rows. The documented shape uses
# Portuguese names (codigo/nome/periodicidade/unidade); the parser also
# accepts the English twins so an OData entity rename on launch day
# degrades to fewer fields instead of a hard error.
_CODE_KEYS = ("codigo", "código", "code", "Codigo")
_NAME_KEYS = ("nome", "name", "Nome")
_FREQ_KEYS = ("periodicidade", "periodicity", "Periodicidade")
_UNIT_KEYS = ("unidade", "unidadeFonte", "unit", "Unidade")


def _first_key(row: dict, keys: tuple[str, ...]):
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def search_remote(query: str, limit: int = 20) -> dict:
    """Search the FULL BCB series catalog via the new OData service.

    This is the capability the legacy BCData facade never had: `@nome`
    searches every published SGS series (thousands), not just the 12
    the local SERIES_CATALOG curates. Used by query_engine.search
    (remote=True); the WebUI's macro surfaces keep reading the local
    catalog, this is the agent-side door.

    Args:
        query: Name fragment (e.g. "Selic", "IPCA").
        limit: Max rows to return (server-side may cap lower).

    Returns:
        {"status": "ok", "count": n, "transport": "odata",
         "series": [{"code", "name", "frequency"?, "unit"?}, ...]}
        {"status": "unavailable", ...} when OData is not reachable /
        not live yet (the local search keeps working — callers merge).
    """
    query = (query or "").strip()
    if not query:
        return {"status": "error", "error": "query is required"}

    # The search has NO legacy fallback (the old API cannot search);
    # auto mode still respects the calendar gate + suspect state so a
    # pre-launch or dead service costs zero requests.
    mode = transport_mode()
    if mode == "legacy":
        return {"status": "unavailable",
                "error": "Busca remota exige o serviço OData "
                         "(AGENT_SGS_TRANSPORT=legacy)."}
    if mode == "auto":
        if not _calendar_gate_open():
            return {"status": "unavailable",
                    "error": "Serviço OData do SGS entra no ar em "
                             f"{ODATA_LIVE_DATE} (Comunicado Nº 46.468)."}
        if _odata_suspect():
            return {"status": "unavailable",
                    "error": "Serviço OData indisponível "
                             "(sondagem falhou recentemente)."}

    url = f"{odata_search_url()}?@nome={quote(query, safe='')}&$format=json"
    _progress(f"[bcb.sgs] OData catalog search: {query!r}")
    try:
        with _concurrency_semaphore:
            resp = httpx.get(url, headers=_HEADERS, timeout=30,
                            follow_redirects=True)
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as e:
        status = _http_status(e)
        if status is None or status in _ODATA_UNAVAILABLE:
            _mark_odata_suspect()
        return {"status": "unavailable",
                "error": f"Serviço OData indisponível (HTTP {status})."}
    except ValueError as e:
        return {"status": "error",
                "error": f"bcb.sgs (odata): JSON inválido — {e}"}

    rows = _extract_rows(payload)
    if rows is None:
        # Unknown shape: report it with the keys we saw (bounded) so a
        # launch-day rename is diagnosable from the error alone.
        sample = ""
        if isinstance(payload, dict):
            sample = ",".join(sorted(payload.keys())[:8])
        return {"status": "error",
                "error": f"Formato OData inesperado "
                         f"(payload keys: {sample or type(payload).__name__})."}

    series: list[dict] = []
    for row in rows[:max(1, limit)]:
        if not isinstance(row, dict):
            continue
        item = row
        # OData entity wrappers nest the entity (e.g. {"SERIES": {...}});
        # unwrap the first dict-valued key when the row is a wrapper.
        if "codigo" not in item and "code" not in item:
            for v in item.values():
                if isinstance(v, dict) and ("codigo" in v or "code" in v):
                    item = v
                    break
        code = _first_key(item, _CODE_KEYS)
        name = _first_key(item, _NAME_KEYS)
        if code is None or name is None:
            continue
        try:
            code_int = int(str(code).strip())
        except (ValueError, TypeError):
            continue
        entry = {"code": code_int, "name": str(name).strip()}
        freq = _first_key(item, _FREQ_KEYS)
        unit = _first_key(item, _UNIT_KEYS)
        if freq:
            entry["frequency"] = str(freq).strip()
        if unit:
            entry["unit"] = str(unit).strip()
        series.append(entry)

    return {"status": "ok", "count": len(series), "transport": "odata",
            "series": series}


def fetch_series_concurrent(codes: list[int], start: str = "", end: str = "",
                            force: bool = False) -> dict[int, dict]:
    """Fetch multiple series CONCURRENTLY (up to 5 at a time via Semaphore).

    Args:
        codes: List of BCB SGS series codes.
        start: Start date YYYY-MM-DD (optional).
        end:   End date YYYY-MM-DD (optional).
        force: Bypass cache.

    Returns:
        {code: fetch_result, ...} - one entry per code.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_code = {
            executor.submit(fetch_series, c, start, end, force): c
            for c in codes
        }
        for future in as_completed(future_to_code):
            code = future_to_code[future]
            try:
                results[code] = future.result()
            except Exception as e:
                results[code] = {"status": "error", "code": code, "error": str(e)}
    return results


def clear_cache():
    """Clear the in-memory cache (thread-safe)."""
    with _cache_lock:
        _cache.clear()
