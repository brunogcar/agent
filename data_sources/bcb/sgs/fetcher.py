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

import math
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
# per-TRANSPORT-POLICY ([v2.2.0.6] openai F2 — a pinned "odata" and a pinned
# "legacy" must not answer each other's cache; auto keeps one bucket). Same
# data whichever endpoint served it, but the POLICY is part of the identity.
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
#   ok_at          - [v2.2.0.6] per-transport epoch of the last SUCCESS
#                    ("odata"/"legacy") — what actually served.
#   error_at       - [v2.2.0.6] per-transport epoch of the last FAILURE
#                    (openai F4: preflight must tell "a fallback is
#                    configured" from "the fallback is SERVING" — a
#                    legacy error newer than the last legacy success
#                    means BOTH transports fell, whatever the mode says).
#
_ODATA_REPROBE_AFTER = 3600.0  # seconds an OData failure stays suspect

# [v2.2.0.8] deepseek 7 — one-shot latch for the malformed-constant
# warning (transport_status polls the gate at panel frequency).
_GATE_WARNED = False

# [v2.2.0.8] deepseek 8 — the NEGATIVE cache: a definitive not_found
# (the typo'd series code class) re-pays BOTH hops on every call — a
# 60s short-TTL answer matches the live-quotes chain's own negative
# cache (a not_found is stable for at least a minute; the ok cache's
# 5-min TTL stands).
_NEG_CACHE_TTL = 60.0

_transport_state: dict = {
    "suspect_until": 0.0,
    "failures": 0,
    "last_transport": None,
    "ok_at": {"odata": 0.0, "legacy": 0.0},
    "error_at": {"odata": 0.0, "legacy": 0.0},
    # [v2.2.0.8] openai F2 — THE GENERATION: reset_transport_state()
    # bumps it; a fetch captures the generation at entry and publishes
    # (cache entries + health stamps) ONLY while it is still current —
    # an in-flight fetch that raced the reset can no longer
    # repopulate the cleared cache or contaminate the fresh health
    # book with the OLD process-era observations.
    "generation": 0,
}
_transport_lock = threading.Lock()


def brazil_today():
    """[v2.2.0.6] TODAY IN BRASÍLIA — the migration clock.

    openai F1 + deepseek 3: the SGS migration is a Brazilian calendar
    event (Comunicado Nº 46.468) and both the calendar gate and the
    preflight countdown must transition at MIDNIGHT BRASÍLIA, not at the
    host's midnight. On a UTC host the old ``datetime.now().date()``
    opened the gate while it was still 14/12 evening in São Paulo —
    the exact premature-probe the docstring promised could not happen.
    zoneinfo is stdlib (3.9+). [v2.2.0.7] openai F1 — the FALLBACK is
    Brasília too: Brazil has had no DST since 2019, so America/Sao_Paulo
    is a fixed UTC−3 year-round — a missing tz database reads the UTC
    clock minus 3h (the host's own date could open the gate hours
    early on some hosts and hours LATE on others; the docstring's
    "never late" promise only holds on a fixed-offset fallback).
    """
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    except Exception:
        return (datetime.now(timezone.utc) - timedelta(hours=3)).date()


# HTTP status codes that mean "the OData service is not there (yet)" --
# availability failures mark OData suspect and fall back in auto mode.
# [v2.2.0.7] mistral 2 — 500 JOINS the set: a server-side 5xx is a dead
# service, not a bad parameter (400 stays out — a 400 IS the caller's
# fault). Without the suspect mark a persistent OData 500 made every
# auto fetch pay the failed hop + the fallback hop, forever, with no
# cooldown — and after 15/12 OData IS the primary.
_ODATA_UNAVAILABLE = {404, 405, 500, 501, 502, 503, 504}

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
    only optimizes the AUTO path.
    [v2.2.0.6] Clock: BRASÍLIA's date (``brazil_today`` — the launch is
    a Brazilian calendar event; a UTC late-evening 14/12 must not burn
    probes for a date that has not yet turned in São Paulo).
    """
    try:
        live = datetime.strptime(ODATA_LIVE_DATE, "%Y-%m-%d").date()
    except ValueError:
        # [v2.2.0.7] mistral 4 — fail CLOSED (legacy): the old fail-open
        # made a typo'd constant burn the guaranteed 404 on every auto
        # fetch pre-migration — the exact waste the gate exists to
        # prevent. A constant typo is a developer error; the stderr
        # line names it and the preflight's own WARN surfaces it.
        # [v2.2.0.8] deepseek 7 — the warning prints ONCE: the gate is
        # read on every preflight render AND every auto fetch, and a
        # malformed constant spammed stderr at panel frequency.
        global _GATE_WARNED
        if not _GATE_WARNED:
            _GATE_WARNED = True
            print(f"[bcb.sgs] ODATA_LIVE_DATE ilegal "
                  f"({ODATA_LIVE_DATE!r}) — o gate fica FECHADO até "
                  f"corrigir", file=sys.stderr)
        return False
    return brazil_today() >= live


def transport_status() -> dict:
    """Read-only transport snapshot for the preflight panel (NO network).

    Pure local reads: env config + the sticky state + the calendar. The
    preflight side-effect policy ("diagnostics never mutate") holds.
    """
    with _transport_lock:
        suspect_until = _transport_state["suspect_until"]
        failures = _transport_state["failures"]
        last = _transport_state["last_transport"]
        ok_at = dict(_transport_state["ok_at"])
        error_at = dict(_transport_state["error_at"])
    return {
        "mode": transport_mode(),
        "gate_open": _calendar_gate_open(),
        "suspect": suspect_until > time.time(),
        "suspect_until": suspect_until,
        "failures": failures,
        "last_transport": last,
        "ok_at": ok_at,
        "error_at": error_at,
    }


def reset_transport_state() -> None:
    """Reset the sticky probe state (tests + manual re-probe).

    [v2.2.0.7] mistral 3 — the FETCH CACHE rides the reset too: the
    module-level _cache (keyed on nothing test-local — no root, no
    test identity) survived every determinism sweep, so a test that
    fetched against root A could serve root B's answer inside the
    5-min TTL — order-dependent, timing-sensitive, the wandering-flake
    signature. Tests reset the transport book through this door; the
    cache resets with it.
    """
    with _transport_lock:
        _transport_state.update({"suspect_until": 0.0, "failures": 0,
                                 "last_transport": None,
                                 "ok_at": {"odata": 0.0, "legacy": 0.0},
                                 "error_at": {"odata": 0.0, "legacy": 0.0},
                                 "generation":
                                     _transport_state["generation"] + 1})
    clear_cache()


def _generation_now() -> int:
    """[v2.2.0.8] The current transport generation (the fence the
    in-flight fetches race — openai F2)."""
    with _transport_lock:
        return _transport_state["generation"]


def _gen_fresh(gen: int | None) -> bool:
    """True when the caller's captured generation is still current
    (None = ungated — the legacy callers keep their behavior)."""
    if gen is None:
        return True
    with _transport_lock:
        return _transport_state["generation"] == gen


def _odata_suspect() -> bool:
    with _transport_lock:
        return _transport_state["suspect_until"] > time.time()


def _mark_odata_suspect(gen: int | None = None) -> None:
    """OData was unavailable -> auto skips it for the cooldown window.
    [v2.2.0.8] ``gen`` — the caller's captured generation (a raced
    reset makes the mark a no-op; openai F2).
    [v2.2.0.9] G11 — check-then-mutate under ONE lock acquisition: the
    old ``if not _gen_fresh(gen): return`` ran OUTSIDE the block, so a
    reset could land in the gap between the check and the mark
    (generation bumped, health book cleared) and the raced fetch then
    stamped its PRE-reset observation into the fresh book — the exact
    stale write the fence exists to stop. ``_gen_fresh`` itself takes
    _transport_lock, so inside the block the comparison reads the
    field directly (``gen=None`` stays ungated — the legacy callers)."""
    with _transport_lock:
        if gen is not None and _transport_state["generation"] != gen:
            return
        _transport_state["suspect_until"] = time.time() + _ODATA_REPROBE_AFTER
        _transport_state["failures"] += 1


def _mark_transport_used(which: str, gen: int | None = None) -> None:
    """[v2.2.0.9] G11 — check-then-mutate under ONE lock acquisition:
    the pre-check outside the block raced a mid-flight reset into the
    fresh health book (the generation moved between the check and the
    stamp; see _mark_odata_suspect for the full anatomy)."""
    with _transport_lock:
        if gen is not None and _transport_state["generation"] != gen:
            return
        _transport_state["last_transport"] = which
        _transport_state["ok_at"][which] = time.time()


def _mark_transport_error(which: str, gen: int | None = None) -> None:
    """[v2.2.0.6] A transport answered with an error (per-transport
    stamp — preflight's both-failed verdict reads this, never the
    configuration alone). [v2.2.0.8] ``gen`` — the fenced variant.
    [v2.2.0.9] G11 — check-then-mutate under ONE lock acquisition (the
    pre-check outside the block raced a mid-flight reset into the
    fresh health book; see _mark_odata_suspect)."""
    with _transport_lock:
        if gen is not None and _transport_state["generation"] != gen:
            return
        _transport_state["error_at"][which] = time.time()


def _pick_transport(mode: str = None) -> str:
    """Resolve the transport for THIS fetch under the given mode.

    auto: OData when the calendar gate is open AND it is not suspect;
    legacy otherwise. odata/legacy: pinned, no gate, no suspect.
    [v2.2.0.6] ``mode`` is the CALLER'S SNAPSHOT of transport_mode()
    (openai F2: the environment used to be re-read in _pick_transport,
    _fetch_full and the fallback selection — a runtime change could
    flip one fetch halfway through; one fetch, one policy).
    """
    if mode is None:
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
    [v2.2.0.10] NaN/inf ARE MISSING, NOT NUMBERS: the strings "NaN",
    "Infinity", "-Infinity" and "1e999" all parse to float nan/inf —
    a NaN poisons every arithmetic it touches (math.fsum propagates it,
    min/max ordering turns undefined) and a compounding factor of inf
    compounds the whole benchmark to inf. math.isfinite() gates the
    return: any value that parses to nan/inf reads as None (the
    missing-value path the callers already degrade per-row).
    """
    if raw is None or raw == "":
        return None
    try:
        v = float(str(raw).replace(",", "."))
    except (ValueError, TypeError):
        return None
    return v if math.isfinite(v) else None


def _extract_rows(payload) -> list | None:
    """Shape-tolerant row extraction.

    Legacy BCData returns a bare JSON array; OData wraps the array in
    {"value": [...]} (older OData stacks used {"d": [...]}). A JSON
    string body ("Value(s) not found...") is NOT a row set -> None so
    the caller can classify it. Anything else -> None too (the caller
    decides error vs not_found).
    [v2.2.0.10] the LEGACY OData wrapper {"d": {"results": [...]}}
    joins the recognized shapes: the older OData v2 stacks nest the
    rows under d.results (a dict, not the bare list the "d" probe
    above answers) — a payload that shape used to classify as a
    shape-surprise error, degrading auto mode to the legacy hop for a
    body the service answered perfectly well.
    """
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("value", "d", "rows"):
            inner = payload.get(key)
            if isinstance(inner, list):
                return inner
        # [v2.2.0.10] the d.results wrapper (dict-valued "d").
        d = payload.get("d")
        if isinstance(d, dict):
            results = d.get("results")
            if isinstance(results, list):
                return results
    return None


def _looks_not_found(payload) -> bool:
    """True when the payload reads as BCB's series-not-found reply.

    Legacy answers unknown series with a JSON string body ("Value(s)
    not found ..."). Only the string-body shape counts as not_found --
    an OData error OBJECT is a service error (the caller falls back in
    auto mode), never a silent "series missing" verdict.
    [v2.2.0.6] openai (the narrower signature): the substring is now
    BCB's own not-found PHRASE, not a bare "not found" — a proxy's
    "Service not found" or "Gateway not found" page is a SERVICE
    error, never a missing-series verdict (the difference is silent
    data loss on a launch-day outage).
    """
    if isinstance(payload, str):
        low = payload.lower()
        return ("value(s) not found" in low
                or "não encontrada" in low
                or "nao encontrada" in low)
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

    # [v2.2.0.6] ``cur <= e`` (was ``< e``): a span of exactly
    # k*3600+1 days advanced ``cur`` PAST the loop guard at the last
    # step (``cur = nxt + 1d`` lands ON end) and the final day was
    # silently never fetched — the exact-boundary test the review
    # asked for caught it (a 3601-day window answered 3600 days).
    chunks: list[tuple[str, str]] = []
    cur = s
    while cur <= e:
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


def _http_get_no_redirect(url: str) -> httpx.Response:
    """[v2.2.0.13] openai/deepseek (the v2.2.0.11/.12 reviews) — the
    nextLink hop's OWN transport: ``follow_redirects=True`` let an
    allowed BCB URL 302 at ANY internal host with no re-validation
    (the allow-list gated only the FIRST link, never the redirect
    chain). This twin never follows blindly — every hop is re-checked
    by the caller (``_nextlink_get`` below) before it is taken."""
    with _concurrency_semaphore:
        return httpx.get(url, headers=_HEADERS,
                         timeout=30, follow_redirects=False)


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


# [v2.2.0.10] @odata.nextLink paging — the caps: a sane upper bound on
# how many pages / rows ONE chunk's follow-walk may collect (a server
# bug that always answers a nextLink would otherwise walk forever).
_NEXTLINK_MAX_PAGES = 50
_NEXTLINK_MAX_ROWS = 100_000
# [v2.2.0.11] openai F14 — THE DESTINATION ALLOW-LIST: the nextLink is
# SERVER-PROVIDED, so following it blind is an SSRF hole (a hostile or
# compromised endpoint could steer this process at any internal host
# — the loopback-bound WebUI shares it). Only the BCB's own SGS hosts
# may be followed; anything else STOPS the walk (the collected rows
# survive, the walk degrades exactly like a paging failure).
_NEXTLINK_ALLOWED_HOSTS = frozenset({
    "www3.bcb.gov.br",      # the OData service root (ODATA_BASE)
    "api.bcb.gov.br",       # the legacy BCData facade
})


def _nextlink_allowed(link: str) -> bool:
    """[v2.2.0.11] openai F14 — one nextLink destination passes only
    when it names an ALLOWED BCB host over https (a scheme pin too: an
    http:// downgrade or a crafted userinfo prefix never rides).
    [v2.2.0.13] THE FENCE IS COMPLETE (openai's v2.2.0.11 review, the
    redirect gap): USERINFO and NONSTANDARD PORTS are rejected
    explicitly (``https://user@www3.bcb.gov.br:8443/…`` and friends
    never pass), and every REDIRECT HOP re-runs this same check (see
    _nextlink_get — the initial-link gate alone never fenced the
    chain)."""
    try:
        from urllib.parse import urlsplit
        parts = urlsplit(link)
        if parts.scheme != "https":
            return False
        if parts.hostname not in _NEXTLINK_ALLOWED_HOSTS:
            return False
        # userinfo never rides (a crafted user@host prefix)
        if parts.username is not None or parts.password is not None:
            return False
        # port 443 (or absent) only — anything else is a different door
        try:
            port = parts.port
        except ValueError:            # an unparseable port string
            return False
        return port is None or port == 443
    except Exception:
        return False


def _nextlink_get(link: str, max_hops: int = 5) -> httpx.Response:
    """[v2.2.0.13] THE REDIRECT-FENCED nextLink fetch — fetch WITHOUT
    following, inspect EVERY Location hop, re-validate each hop
    through _nextlink_allowed (scheme + host + no userinfo + port),
    and give up past ``max_hops``. Anything else raises (the walk's
    own except answers the honest partial — the same degradation a
    refused destination already rides)."""
    url = link
    for _hop in range(max_hops):
        resp = _http_get_no_redirect(url)
        if not resp.has_redirect_location:
            return resp
        from urllib.parse import urljoin
        nxt = resp.headers.get("location", "")
        url = urljoin(str(resp.url), nxt)
        if not _nextlink_allowed(url):
            _progress(f"[bcb.sgs] refusing @odata.nextLink redirect "
                      f"destination: {url!r} (host not allowed)")
            raise httpx.HTTPError(
                f"nextLink redirect destination not allowed: {url!r}")
    raise httpx.HTTPError("too many redirects on @odata.nextLink walk")


def _follow_next_links(payload, rows: list) -> tuple[list, bool]:
    """[v2.2.0.10] Follow OData paged responses — a payload dict that
    carries ``@odata.nextLink`` (a str) has MORE pages; each is fetched
    with the SAME transport/session the chunk used (_http_get) and its
    rows append to what the first page carried. A failure anywhere in
    the walk degrades to what was collected so far (NEVER raises — a
    paging miss is a partial-window miss, not an error). Caps:
    _NEXTLINK_MAX_PAGES followed links / _NEXTLINK_MAX_ROWS total rows.

    [v2.2.0.11] openai F15 — the return is (rows, complete) now: a
    walk that stops EARLY (a refused destination, a failed page, a
    shape miss, a cap) answers ``complete=False`` so the caller can
    name the partial window instead of blessing it whole (the old
    contract silently answered a truncated series as a full one).
    """
    out = list(rows)
    pages = 0
    while isinstance(payload, dict):
        link = payload.get("@odata.nextLink")
        # [v2.2.0.13] openai 3 (the v2.2.0.11 review) — ABSENT/None is
        # the walk's own end; a PRESENT-but-malformed value (a dict, an
        # int) is NOT: it is a shape surprise, and answering
        # complete=True would bless a possibly-truncated walk. The
        # honest answer is the partial (the collected rows survive).
        if link is None:
            return out, True         # the key is absent — the walk ended
        if not isinstance(link, str) or not link:
            return out, False        # malformed nextLink — honest partial
        if pages >= _NEXTLINK_MAX_PAGES or len(out) >= _NEXTLINK_MAX_ROWS:
            return out, False    # capped — an honest partial
        # F14 — only BCB's own hosts may be followed
        if not _nextlink_allowed(link):
            _progress(f"[bcb.sgs] refusing @odata.nextLink destination: "
                      f"{link!r} (host not allowed)")
            return out, False
        pages += 1
        try:
            # [v2.2.0.13] THE REDIRECT-FENCED HOP — _nextlink_get
            # re-validates every Location hop (never follows blindly;
            # a foreign-host 302 ends the walk as the honest partial).
            resp = _nextlink_get(link)   # absolute link — params ride the URL
            resp.raise_for_status()
            payload = resp.json()
        except Exception:
            return out, False   # degrade to what was collected — never raise
        page_rows = _extract_rows(payload)
        if page_rows is None:
            return out, False
        out.extend(page_rows)
    return out, True


def _fetch_full(code: int, chunks: list[tuple[str, str]],
                transport: str, mode: str = "auto",
                gen: int | None = None) -> dict:
    """Run the whole (already split) window on ONE transport, no fallback.

    The shared engine for the primary walk and both fallback directions
    (auto mode hops at most ONCE per fetch -- no ping-pong). Merges
    chunk results dedup-by-ref_date. Caching is NOT done here --
    fetch_series owns the cache (the key must stay the CALLER's
    original params, not the resolved window, or default-window
    fetches would never hit).
    [v2.2.0.6] deepseek 1 — CHUNK-LEVEL not_found is "this chunk empty",
    not "the series is missing": a full-history walk of a series born
    in 2020 legitimately gets not-found STRING bodies for the
    2000-2009 chunks on the OData side; one empty chunk must not
    abort the whole walk. Only EVERY-chunk-not-found is the missing-
    series verdict (a genuinely unknown series answers not-found on
    every chunk).
    [v2.2.0.6] openai F3 — an unknown OData payload shape is an ERROR
    in EVERY mode now (pinned "odata" included): a parser surprise is
    a transport failure, and reporting it as "series does not exist"
    would be the wrong diagnosis with the opposite remediation. Only
    a positively identified BCB not-found reply (string body, the
    _looks_not_found signature) earns the not_found verdict. The
    LEGACY transport keeps the pre-migration contract (unknown shape
    -> not_found) — that behavior shipped years before the migration.
    [v2.2.0.9] G12 — ``gen``: the caller's captured generation, now
    threaded to every health-book stamp below. The marks used to run
    with the default gen=None, which DISABLES the generation fence —
    an in-flight _fetch_full that raced a reset_transport_state()
    stamped its ok/error observations into the FRESH book anyway (the
    exact hole openai F2's fence was built to close). fetch_series
    passes its captured generation on the primary walk AND both
    fallback hops, so the whole fetch publishes under one fence.
    """
    merged: dict[str, float | None] = {}
    not_found_chunks = 0
    # [v2.2.0.11] openai F15 — a nextLink walk that stopped early marks
    # the whole fetch partial (see _follow_next_links).
    partial = False
    try:
        for c_start, c_end in chunks:
            if transport == "odata":
                payload = _fetch_odata(code, c_start, c_end)
            else:
                payload = _fetch_legacy(code, c_start, c_end)
            if _looks_not_found(payload):
                not_found_chunks += 1
                continue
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
                # Unusable shape otherwise. An OData surprise is a
                # TRANSPORT FAILURE in every mode (auto falls back,
                # pinned odata reports the error honestly); legacy
                # keeps the pre-migration not_found verdict.
                if transport == "odata":
                    raise httpx.HTTPError(
                        "odata payload shape not recognized "
                        f"({type(payload).__name__})")
                return {"status": "not_found", "code": code,
                        "error": f"No data for series {code}"}
            # [v2.2.0.10] @odata.nextLink — a dict payload carrying a
            # nextLink has MORE pages; follow them (same transport,
            # capped, degrading to what was collected on any failure).
            # [v2.2.0.11] openai F15 — the tuple names the walk's own
            # completeness; a partial chunk marks the WHOLE fetch.
            rows, chunk_complete = _follow_next_links(payload, rows)
            if not chunk_complete:
                partial = True
            if not rows:
                # [v2.2.0.13] deepseek 1 (the v2.2.0.11 review) — an
                # EMPTY ARRAY body ({"value": []}) is the OData
                # transport's own "no data for this window" answer,
                # the SAME verdict the legacy string body earns: the
                # chunk counts toward not_found_chunks (an unknown
                # series read identically on BOTH transports now —
                # ok-with-0-rows vs not_found was the ambiguity). A
                # series that legitimately starts mid-window keeps
                # its other chunks' rows: only EVERY-chunk-empty is
                # the missing-series verdict (the gate below).
                # [v2.2.1.0] openai P1 — THE PARTIAL PRECEDENCE: an
                # empty array WITH a present-but-malformed nextLink
                # is NOT a definitive not-found (the walk could not
                # complete — the series may exist on the pages we
                # never reached). Only a COMPLETE empty chunk counts
                # toward not_found_chunks; the incomplete one keeps
                # the fetch on the partial path below.
                if chunk_complete:
                    not_found_chunks += 1
                continue
            for obs in _rows_to_observations(rows):
                merged[obs["ref_date"]] = obs["value"]
    except (httpx.HTTPError, ValueError) as e:
        status = _http_status(e)
        if transport == "odata":
            return {"status": "error", "code": code, "transport": "odata",
                    "http_status": status, "error": f"bcb.sgs (odata): {e}"}
        return {"status": "error", "code": code,
                "http_status": status, "error": f"bcb.sgs: {e}"}

    if not_found_chunks and not_found_chunks == len(chunks):
        # Every chunk answered BCB's not-found signature — the series
        # does not exist on that service. [v2.2.0.7] openai F2 — the
        # endpoint ANSWERED (a definitive, understood verdict): the
        # transport served; the health book records the success so a
        # later suspect-primary + this not_found can never read as
        # "both transports down".
        # [v2.2.0.9] G12 — fenced: the generation threads through from
        # fetch_series, so a raced reset discards the stale stamp.
        _mark_transport_used(transport, gen)
        return {"status": "not_found", "code": code,
                "error": f"No data for series {code}"}

    observations = [{"ref_date": d, "value": merged[d]}
                    for d in sorted(merged)]
    _mark_transport_used(transport, gen)  # [v2.2.0.9] G12 — fenced
    # [v2.2.0.11] openai F15 — a partial walk is NEVER a silent ok:
    # the payload carries ``partial: True`` + the honest note, and
    # fetch_series refuses to CACHE it (a truncated window must never
    # come back as a "fresh" answer inside the TTL).
    result = {"status": "ok", "code": code, "count": len(observations),
              "observations": observations, "synced_at": _now_iso(),
              "transport": transport}
    if partial:
        result["partial"] = True
        result["partial_note"] = ("@odata.nextLink walk stopped early — "
                                  "the window may be incomplete; "
                                  "re-sync to retry the missing pages")
    return result


def _http_status(e: Exception) -> int | None:
    """HTTP status behind an httpx error (None for connect/parse errors)."""
    return getattr(getattr(e, "response", None), "status_code", None)


def fetch_series(code: int, start: str = "", end: str = "",
                 force: bool = False) -> dict:
    """Fetch observations for a series between start/end (YYYY-MM-DD).

    Args:
        code:  BCB SGS series code (e.g. 11 = Selic diaria).
        start: Start date YYYY-MM-DD (optional - empty = ~20 years back
               [v2.2.0.10] the macro round's window; was ~5 years).
        end:   End date YYYY-MM-DD (optional - empty = today).
        force: Bypass cache.

    Returns:
        {"status": "ok", "code": <int>, "count": <int>,
         "observations": [{"ref_date": "YYYY-MM-DD", "value": <float>}, ...],
         "transport": "odata"|"legacy"}
        (the "transport" key is [v2.2.0.5]-additive; error/not_found
        shapes are unchanged from the pre-migration contract)
    """
    # [v2.2.0.6] openai F2 — ONE POLICY SNAPSHOT per fetch: the mode is
    # read ONCE here (the environment could flip mid-flight before —
    # _pick_transport, the shape classification and the fallback hop
    # each re-read it; one fetch, one policy) and the CACHE KEY carries
    # it too, so pinning a transport can never be answered by another
    # policy's cached result (the operator's pin is authoritative).
    mode = transport_mode()
    cache_key = f"series:{code}:{start}:{end}:{mode}"
    # [v2.2.0.8] openai F2 — the GENERATION fence: everything this
    # fetch publishes (cache entries + health stamps) only lands while
    # the generation it captured is still current (a reset_transport_
    # state() mid-flight cannot be answered by the raced fetch).
    gen = _generation_now()

    with _cache_lock:
        if not force and cache_key in _cache:
            data, ts = _cache[cache_key]
            # [v2.2.0.8] deepseek 8 — the NEGATIVE cache rides a SHORT
            # ttl (a definitive not_found re-paid both hops on every
            # call before; 60s matches the live-quotes chain's own
            # negative cache).
            ttl = (_NEG_CACHE_TTL
                   if data.get("status") == "not_found" else _CACHE_TTL)
            if time.time() - ts < ttl:
                # [v2.2.0.10] THE CACHE-HIT GENERATION FENCE (the
                # review's race): the generation was captured BEFORE
                # this lock; a reset_transport_state() that landed in
                # that window already bumped it AND cleared the cache —
                # but a reset STILL WAITING on _cache_lock would let
                # THIS hit return the pre-reset answer after the reset
                # returns. _gen_fresh re-checks under the fence (the
                # same lock-ordering the publish paths below already
                # use): a stale generation treats the hit as a MISS and
                # refetches.
                if _gen_fresh(gen):
                    return data

    # [v4] ALWAYS include date params - the legacy BCB API returns 406
    # Not Acceptable for daily series when no date range is specified.
    now = datetime.now()
    if not end:
        end = now.strftime("%Y-%m-%d")
    if not start:
        # [v4 P1] Use timedelta, not .replace(year=...), to avoid Feb 29 crash
        # [v2.2.0.10] THE 20-YEAR DEFAULT (the macro round): the old 5y
        # window silently truncated every chart/compounding baseline —
        # the incremental sync + the one-time backfill ride 20y now
        # (sync_engine's backfill + this default are the same window).
        start = (now - timedelta(days=20 * 365)).strftime("%Y-%m-%d")

    # [v2.2.0.5] Windows above the legacy 10y cap split into chunks;
    # both transports run the SAME chunks (OData window limits are
    # undocumented until 15/12/2026 -- one splitter, no surprises).
    chunks = _window_chunks(start, end)

    transport = _pick_transport(mode)
    _progress(f"[bcb.sgs] Fetching series {code} via {transport} "
              f"({start} -> {end}"
              + (f", {len(chunks)} chunks" if len(chunks) > 1 else "")
              + ")")

    try:
        # [v2.2.0.9] G12 — the captured generation rides the primary
        # walk too (the health-book marks inside _fetch_full publish
        # only while it is still current; a raced reset discards the
        # stale stamps — the marks used to run with gen=None, the
        # fence disabled).
        result = _fetch_full(code, chunks, transport, mode, gen)
    except Exception as e:  # _fetch_full guards its own; belt for callers
        return {"status": "error", "code": code, "error": f"bcb.sgs: {e}"}

    if result.get("status") == "ok":
        # [v2.2.0.11] openai F15 — a PARTIAL ok never publishes to the
        # cache (a truncated window must not serve as the fresh answer
        # for the TTL — every caller re-pays the walk until it lands
        # whole, which is the honest cost of an incomplete answer).
        if not result.get("partial"):
            with _cache_lock:
                if _gen_fresh(gen):
                    _cache[cache_key] = (result, time.time())
        return result
    if result.get("status") == "not_found":
        # [v2.2.0.8] deepseek 8 — the negative cache: a definitive
        # not_found is stable for at least a minute (a typo'd series
        # code re-paid BOTH hops on every call before).
        with _cache_lock:
            if _gen_fresh(gen):
                _cache[cache_key] = (result, time.time())
        return result  # the series does not exist -- final

    # status == "error" — one fallback hop in auto mode, none when pinned.
    _mark_transport_error(transport, gen)   # [v2.2.0.6] preflight's both-failed read
    if mode != "auto":
        return result
    if transport == "odata":
        status = result.get("http_status")
        if status is None or status in _ODATA_UNAVAILABLE:
            _mark_odata_suspect(gen)
        _progress(f"[bcb.sgs] odata unavailable — falling back to legacy "
                  f"for series {code}")
        # [v2.2.0.9] G12 — the fallback hop carries the SAME captured
        # generation: the whole fetch publishes under one fence.
        fallback = _fetch_full(code, chunks, "legacy", mode, gen)
    else:
        # legacy failed in auto: the reverse hop. Only when the calendar
        # says OData exists (pre-15/12 a 404 would be certain).
        if not _calendar_gate_open():
            return result
        _progress(f"[bcb.sgs] legacy failed — retrying series {code} "
                  f"via odata")
        # [v2.2.0.9] G12 — same fence on the reverse hop.
        fallback = _fetch_full(code, chunks, "odata", mode, gen)

    if fallback.get("status") == "ok":
        # [v2.2.0.11] openai F15 — the fallback hop's partial twin.
        if not fallback.get("partial"):
            with _cache_lock:
                if _gen_fresh(gen):
                    _cache[cache_key] = (fallback, time.time())
    elif fallback.get("status") == "error":
        # [v2.2.0.6] the fallback transport ALSO failed — stamp it so
        # preflight can tell "both transports down" from "configured".
        # [v2.2.0.7] mistral 1 — a not_found fallback is a VERDICT (the
        # endpoint answered definitively), never a failure: stamping it
        # poisoned error_at and the suspect+legacy-error pair fired a
        # FALSE "os DOIS transportes caíram" on the panel while the
        # fallback was serving fine.
        _mark_transport_error("legacy" if transport == "odata" else "odata",
                              gen)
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

    # [v2.2.0.9] G13 — the search joins the generation fence: every
    # health-book mark below used to run with gen=None (the fence
    # DISABLED), so a search that raced a reset_transport_state()
    # stamped the fresh book with the old process-era OData
    # observation. Capture at entry — one generation per search, the
    # same contract fetch_series already keeps.
    gen = _generation_now()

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
        # [v2.2.0.8] openai F3 — the search's OData observations join
        # the health book (the preflight's pinned-odata verdict reads
        # error_at/ok_at; a failed search used to leave the book
        # untouched — a dead endpoint still read OK, a recovered one
        # still read WARN).
        # [v2.2.0.9] G13 — fenced: the entry generation gates the
        # stamp (a raced reset discards it).
        _mark_transport_error("odata", gen)
        if status is None or status in _ODATA_UNAVAILABLE:
            _mark_odata_suspect(gen)
        return {"status": "unavailable",
                "error": f"Serviço OData indisponível (HTTP {status})."}
    except ValueError as e:
        # [v2.2.0.6] openai F6 — the SAME suspect policy as the series
        # fetcher: an OData observation made anywhere (invalid JSON here,
        # an unknown shape below) marks the transport suspect, or the
        # next ordinary fetch re-probes a service the search just
        # learned is sick.
        # [v2.2.0.9] G13 — fenced (the entry generation).
        _mark_odata_suspect(gen)
        return {"status": "error",
                "error": f"bcb.sgs (odata): JSON inválido — {e}"}

    rows = _extract_rows(payload)
    if rows is None:
        # [v2.2.0.6] openai F6 — same classifier, same sticky state.
        # [v2.2.0.9] G13 — fenced (the entry generation).
        _mark_odata_suspect(gen)
        # Unknown shape: report it with the keys we saw (bounded) so a
        # launch-day rename is diagnosable from the error alone.
        sample = ""
        if isinstance(payload, dict):
            sample = ",".join(sorted(payload.keys())[:8])
        return {"status": "error",
                "error": f"Formato OData inesperado "
                         f"(payload keys: {sample or type(payload).__name__})."}

    # [v2.2.0.8] openai F3 — a recognized search response (including
    # a valid EMPTY result) proves the endpoint served: the success
    # stamp moves so a later preflight reads the observation.
    # [v2.2.0.9] G13 — fenced (the entry generation).
    _mark_transport_used("odata", gen)

    series: list[dict] = []
    for row in rows[:max(1, limit)]:
        if not isinstance(row, dict):
            continue
        item = row
        # OData entity wrappers nest the entity (e.g. {"SERIES": {...}});
        # unwrap the first dict-valued key when the row is a wrapper.
        # [v2.2.0.6] openai F7 — the wrapper test uses the SAME alias
        # vocabulary as the extraction ("Codigo"/"código" must unwrap
        # too, or the row is silently discarded below).
        if not any(k in item for k in _CODE_KEYS):
            for v in item.values():
                if isinstance(v, dict) and any(k in v for k in _CODE_KEYS):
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

    if rows and not series:
        # [v2.2.0.10] RENAMED FIELDS ARE A FORMAT SURPRISE, NOT AN EMPTY
        # CATALOG: rows arrived but NONE carried code+name — the entity
        # was renamed on the service side, and the old "count": 0 answer
        # read as "your query matched nothing" (a silent data loss:
        # the local search merges an empty remote result without a
        # word). The same formato inesperado payload the unknown-shape
        # branch answers, with the sample keys the rows DID carry — a
        # launch-day rename stays diagnosable from the error alone.
        sample = ""
        for row in rows:
            if isinstance(row, dict):
                sample = ",".join(sorted(row.keys())[:8])
                break
        return {"status": "error",
                "error": f"Formato OData inesperado "
                         f"(row keys: {sample or type(rows[0]).__name__})."}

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
