"""webui/services/financials.py — financial data service.

[WebUI v1.3 fix 1] Financial data for the Financials tab. Direct imports from
skills/cvm — NOT through the MCP dispatcher.

[v1.3 fix 1] Fixes from user feedback:
  - overview(): "Resultado TTM" now comes from the REAL ttm mode
    (compute_ttm_with_engines — trailing twelve months ending at the latest
    quarter), NOT the latest annual statement. Latest + year-ago TTM are
    returned so the UI can show a Δ 1A column.
  - overview(): Trajetória Anual now fetches periods=10 (matches the static
    dashboard: 2016→2025) and includes year-end closing prices for the
    dashed price overlay (right axis).
  - overview(): Red Flags are now computed server-side via
    build_red_flags_section() (BPA/BPP/DRE/DVA consistency + PL/FCO checks)
    instead of a client-side loading placeholder that never resolved.
  - statements(): ONE SQL pass via _fetch_all_statements_annual/_quarterly
    (replaces 5 separate mode calls). Quarterly values are STANDALONE
    (curr_cum − prev_cum), matching the static dashboard. Response is a
    compact columnar shape {labels, dates, statements: {G: rows[]}} so the
    client can switch Completo/BPA/BPP/DRE/DFC/DVA without refetching.

Provides:
  - overview(ticker) → ttm + annual + quarterly + ratios + prices + red flags
  - statements(ticker, period, periods) → all 5 statements, columnar

[WebUI v1.5] HARDENING:
  - overview() reuses the module-level CompanyService singleton (was a
    fresh instance per call).
  - statements() runs inside engine_cache_scope() (shares the in-memory
    engine cache with the rest of the request).
  - _red_flags() returns a distinct {"error": …} state instead of None on
    failure — the UI can now tell "checked, no warnings" apart from
    "couldn't check" (the old bare except showed a false all-clear).
  - *_error strings are PT-BR (raw exceptions logged server-side).

[WebUI v1.26.1] PAYLOAD CACHE: overview() and statements() were rebuilt
from scratch on every visit — the TTM (5 windows × ~30 engines), annual
(10 years), quarterly (8), WACC/DuPont/Altman and red-flags builds — even
though the result only changes when new demonstrações (DFP/ITR) or
cotações sync. Both now ride data_sources._cache's webui_payloads table:
the payload is stored keyed by the company's COMPOSITE fingerprint
(DFP+ITR × COTAHIST — see _cache.webui_fingerprint), which embeds
MAX(data_fim_exerc): the trimester reference. New filing/new quote →
fingerprint changes → automatic rebuild. Cache hits return in ~1ms with
a cache_note provenance line (the ⚡ line the UI shows); a fingerprint
that can't be resolved (data sources missing) skips the cache entirely.
This is also the foundation for the future cross-company comparador —
per-(ticker, trimestre) metrics are now materialized in one place.
"""
from __future__ import annotations

import sys
import threading
import traceback
from typing import Any

from webui.services.company import CompanyService

# Module-level singleton (overview() used to build a fresh CompanyService
# on every call — every other service here is a module singleton too).
_company = CompanyService()


# Number of TTM periods to fetch (latest + 4-back gives the Δ 1A comparison).
_TTM_PERIODS = 5
# Annual periods for the Trajetória chart (static dashboard uses 10 → 2016+).
_ANNUAL_PERIODS = 10
# Quarters shown in the quarterly trend table.
_QUARTERLY_PERIODS = 8


def _rf_paragraph_lines(text: str) -> list[str]:
    """[v2.2.0.2] A paragraph folded into readable lines: split on
    sentence boundaries (. ; : followed by a space+capital or a number)
    — conservative (never breaks numbers/abbreviations); each entry
    renders as its own wrapped .rf-line div. A single-line list when
    nothing splits.

    [v2.2.0.3] openai F11 + mistral S6 — the docstring always claimed
    ":" as a boundary; the code split only "." and ";". The colon rule
    is implemented now ("Cenário: A empresa…" folds at the colon), and
    an abbreviation guard keeps "S.A." / "S.A" / "Ltda." from taking a
    capital that follows them as a sentence start."""
    if not text:
        return ["—"]
    out: list[str] = []
    buf: list[str] = []
    words = text.split(" ")
    _ABBREV = {"s.a.", "s.a", "ltda.", "ltda", "s/a.", "s/a", "inc.",
               "inc", "corp.", "corp"}
    for i, w in enumerate(words):
        buf.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if not nxt:
            continue
        nxt0 = nxt[:1]
        if not (nxt0.isupper() or nxt0.isdigit()):
            continue
        # the abbreviation guard: "S.A. Petrobras" is not two lines
        if w.lower() in _ABBREV:
            continue
        if w.endswith((".", ";", ":")):
            out.append(" ".join(buf))
            buf = []
    if buf:
        out.append(" ".join(buf))
    return out or [text]



class FinancialsService:
    """Financial data service — wraps financials modes directly."""

    # [v1.26.1] Payload-cache namespaces (data_sources._cache.webui_payloads).
    # [WebUI 2.0.1] _NS_OVERVIEW bumped to v2 — the payload grew the
    # margin_chips + roic keys (the Margens (TTM) ROE/ROA/ROIC rows), so
    # every pre-2.0.1 cached row is stale by shape (a hit would render
    # the new rows chip-less — the exact complaint that started 2.0.1's
    # fixes round).
    # [v2.1.7] bumped v3 → v4: the payload grew dva_payout +
    # wacc_components (the Financeiro review picks) — cached v3 payloads
    # would render without the new cards.
    _NS_OVERVIEW = "financials_overview_v4"
    # [v2.2.1.16] ITEM 5 — the statements payload gained the conditional
    # ``currency_note`` key (a foreign-currency filer's all-"—" columns
    # now explain themselves; a pre-bump cached row for such a filer
    # would keep serving the silently-BRL-assumed values — the ns bump
    # rebuilds every row once).
    _NS_STATEMENTS = "financials_statements_v2"
    # [v2.2.1.5] THE SUBTAB SPLIT — the Financeiro Visão Geral became
    # THREE lazy subtabs (Visão Geral · Trajetória · Risco & Retorno),
    # and each one now asks ONLY for the sections it renders: the
    # full overview (still served, view="full") builds every engine
    # (TTM + 10y annual + 8 quarterly + the 79-ratio walk + WACC +
    # red flags + DVA) before a single table paints — the user's
    # "3-minute load": the ratios walk + WACC alone are minutes on
    # a full COTAHIST. The scoped views build/cache independently,
    # so the DEFAULT subtab (main) never pays for the ratios walk
    # it no longer shows (the Risco & Retorno subtab owns it) and
    # the Trajetória subtab never pays for the TTM/red-flags it
    # doesn't render.
    _OVERVIEW_VIEWS = {"full", "main", "trajetoria", "risco"}
    # [v2.2.1.7] ns bumps: traj_v1 → v2 (the quarterly series grew 8 →
    # 20 periods — cached v1 rows would render 8) and risco_v1 → v2
    # (the ratios dict is SCOPED now — only the metrics the pane
    # renders, not the 79-walk's full set; a v1 row is a superset but
    # the new contract is the scoped one). [v2.2.1.8] the risco ns
    # bumped v2 → v3 — ROIC joined the manifest, and a cached v2 row
    # (computed without it) would render the pane's verdict line
    # empty until a sync moved the fingerprint.
    _NS_OVERVIEW_MAIN = "financials_overview_main_v1"
    _NS_OVERVIEW_TRAJ = "financials_overview_traj_v2"
    _NS_OVERVIEW_RISCO = "financials_overview_risco_v3"
    # [v2.2.1.7] THE RISCO METRIC MANIFEST (the user's "not having to
    # compute all 79" ask + PERF-A/B's picks): the Risco & Retorno pane
    # renders SEVEN registry numbers (app.js renderFinRiscoRetorno) —
    # WACC's official title read, the DuPont trio (margem líquida ·
    # giro · alavancagem), the dupont product, altman_z — plus roic
    # (the chips section's own single read). The full 79-metric walk
    # cost minutes on a full COTAHIST for numbers the pane throws
    # away; ``only=`` scopes the walk to exactly these (each still the
    # engine-cached ratio_fn the walk itself rides). The ``full`` view
    # keeps the whole walk (the legacy one-payload contract).
    # [v2.2.1.8] review A3 — ROIC JOINS the manifest (the docstring
    # always promised it: the WACC what-if's verdict row reads ROIC vs
    # WACC, and the scoped walk silently dropped it — the pane's
    # "valor criado" line rendered empty).
    _RISCO_METRICS = ("wacc", "net_margin", "asset_turnover",
                      "financial_leverage", "dupont", "altman_z",
                      "roic")
    # [v2.2.1.7] THE TRIMESTRAL DEPTH (the user's ask: the Trajetória
    # subtab's Trimestral mode shows 20 periods): the trajetória view's
    # quarterly read ships 20 quarters (5 years); every OTHER consumer
    # keeps the 8-quarter default (main trims to 1, full keeps 8).
    _QUARTERLY_PERIODS_TRAJ = 20
    # [v2.0.14] The Red Flags subtab's own namespace (the full-detail
    # payload — its own cache so the subtab never recomputes the
    # 1-SQL-pass after the first visit).
    # [v2.0.15] v2 — the payload SHAPE changed (the structured
    # {text, lines, analysis} detail cells + the per-year Divergência
    # breakdown); v1 payloads would render without the detail lines.
    # [v2.1.7] bumped v3 → v4: the earnings-quality trio (receivables ×
    # revenue, inventory × COGS, margin jump) joined the rows — cached
    # v3 payloads must not shadow the new checks.
    # [v2.2.1.16] ITEM 5 — bumped v4 → v5: the conditional
    # ``currency_note`` (a foreign-currency filer's "não verificável"
    # rows explain themselves; the pre-bump row would serve the
    # silently-BRL-assumed reads).
    _NS_RED_FLAGS = "financials_red_flags_v5"

    # [WebUI v2.2.1.4] PERF — SINGLE-FLIGHT. The overview build is the
    # heaviest payload in the app; the user's reload-while-pending
    # pattern fired a SECOND full build per reload (each minutes-long,
    # and both writing the same payload row). The registry now: one
    # PER-(ticker:view) lock (each scoped view builds only its own
    # sections, so two DIFFERENT views of one ticker building in
    # parallel costs two SMALL builds — never the same minutes-long
    # walk twice; the SAME view's late arrivals wait, re-check the
    # payload cache and return the first caller's row).
    # [v2.2.1.5] openai 1.2 — the registry is BOUNDED now (a long-lived
    # server receiving arbitrary tickers accumulated lock objects
    # forever): past _BUILD_LOCKS_MAX entries the sweep drops every
    # lock that is not currently held (held ones are pinned by the
    # building thread; a dropped-and-recreated lock only costs one
    # redundant build, never a deadlock).
    # [v2.2.1.6] openai 6.1 — THE HAND-OUT PIN (the sweep's probe
    # could drop a lock BETWEEN _build_lock returning it and the
    # caller acquiring it: a second thread then minted a second lock
    # for the same key and both built concurrently). Every handed-out
    # lock is now waiter-counted: the sweep skips keys with live
    # waiters exactly like held ones, and the count releases on the
    # `with` exit (the _PinnedLock wrapper).
    _BUILD_LOCKS: dict[str, "threading.Lock"] = {}
    _BUILD_LOCKS_WAIT: dict[str, int] = {}
    _BUILD_LOCKS_GUARD = threading.Lock()
    _BUILD_LOCKS_MAX = 64
    # [v2.2.1.8] THE SWR REBUILD REGISTRY — the stale-while-revalidate
    # kick runs in a BACKGROUND thread (a stale row serves the user
    # instantly; the rebuild lands for the NEXT load). The registry
    # keeps ONE background rebuild per (namespace, ticker): the
    # reload-while-pending pattern fired a second SWR kick per reload
    # (each building the same payload — the exact waste the single-
    # flight fix killed for the synchronous path, in bg form).
    _SWR_INFLIGHT: set[str] = set()
    _SWR_INFLIGHT_GUARD = threading.Lock()
    # [v2.2.1.9] THE FAILURE REGISTRY — the cold-miss kick (below)
    # answers an immediate {building: true} and the client polls; a
    # build that FAILS in the background would leave the poller
    # spinning forever. The bg thread records the failure (its message
    # + the monotonic ts); the next poll reads a FRESH failure as the
    # pane's own _error (the client stops polling with an honest
    # retry) and a NEW kick clears the marker.
    _SWR_FAILED: dict[str, tuple[float, str]] = {}
    _SWR_FAILED_GUARD = threading.Lock()
    # [v2.2.1.10] deepseek 2 — the TTL now COVERS the client's whole
    # poll budget (the ~12-min / 240×3s walk in finBuildPoll + slack):
    # the old 600s marker expired BEFORE the pane gave up, and a
    # failure recorded at minute 9 went silent for the last minutes
    # of polling. Every poller sees the marker for as long as it can
    # possibly still be polling.
    _SWR_FAILED_TTL_S = 780.0
    # [v2.2.1.10] deepseek 1 / openai 2 — THE GRACE WINDOW (the
    # consume-on-read fix): the marker used to POP on the first read,
    # so a SECOND pane polling the same (namespace, ticker) saw no
    # marker at all and spun for its entire ~12-min budget on a build
    # that had already failed. The marker now SURVIVES reads for this
    # window (every poller — every browser tab — sees the SAME
    # failure and stops); past the window a cold miss clears it and
    # re-kicks (the auto-retry), and the client's RETRY (force=True)
    # clears it immediately.
    _SWR_FAILED_GRACE_S = 30.0
    # [v2.2.1.8] A stale row older than this serves the build
    # synchronously instead (3 days: a "reloading from yesterday"
    # that quietly serves week-old numbers reads like a bug, not a
    # cache).
    _SWR_MAX_AGE_S = 3 * 24 * 3600

    class _PinnedLock:
        """A handed-out lock + its unpin (the waiter count drops when
        the `with` releases — the sweep can only reclaim a key whose
        every hand-out has returned AND whose lock is unheld).

        [v2.2.1.7] THE DISCARDED-WRAPPER NET (the reviews' hardening
        pick — openai: "a wrapper abandoned without entering never
        unpins"; deepseek #3): a caller that discards the wrapper
        without a `with` leaked its hand-out pin forever (registry
        growth only, never a deadlock — production always `with`s).
        ``__del__`` now unpins a wrapper that was NEVER entered (the
        CPython refcount makes that immediate; the try/except guards
        interpreter-shutdown ordering). An entered-and-exited wrapper
        carries ``_entered`` and never double-unpins.
        """

        __slots__ = ("_lk", "_unpin", "_entered")

        def __init__(self, lk: "threading.Lock", unpin) -> None:
            self._lk = lk
            self._unpin = unpin
            self._entered = False

        def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
            return self._lk.acquire(blocking, timeout)  # type: ignore[arg-type]

        def release(self) -> None:
            self._lk.release()

        def locked(self) -> bool:
            return self._lk.locked()

        def __enter__(self) -> "FinancialsService._PinnedLock":
            # [v2.2.1.10] deepseek 5 — ACQUIRE FIRST, FLAG AFTER: the
            # old order marked the wrapper entered BEFORE acquire()
            # ran, so an acquire that raised (a non-reentrant re-entry)
            # left an entered-but-unacquired wrapper — __del__ then
            # skipped the unpin and the hand-out waiter count leaked.
            # Acquired-then-flagged keeps the __del__ net exact: an
            # un-entered wrapper (acquire raised OR never entered)
            # unpins, an entered one never double-unpins.
            self._lk.acquire()
            self._entered = True
            return self

        def __exit__(self, *exc: object) -> None:
            # [v2.2.1.10] deepseek 7 — the redundant `_entered = True`
            # is gone (the flag was already True from __enter__; the
            # line only hid which path owns the flag).
            try:
                self._lk.release()
            finally:
                self._unpin()

        def __del__(self) -> None:
            if not self._entered:
                try:
                    self._unpin()
                except Exception:
                    pass

    @classmethod
    def _build_lock(cls, tk: str) -> "FinancialsService._PinnedLock":
        with cls._BUILD_LOCKS_GUARD:
            if len(cls._BUILD_LOCKS) >= cls._BUILD_LOCKS_MAX:
                # probe every lock; a probe we WIN is free to drop (we
                # release it right away) UNLESS a hand-out is still
                # live (its waiter count pins it); a probe we LOSE is
                # held by a live builder and stays pinned too.
                keep: dict[str, "threading.Lock"] = {}
                for k, lk in cls._BUILD_LOCKS.items():
                    if (cls._BUILD_LOCKS_WAIT.get(k, 0) > 0
                            or not lk.acquire(blocking=False)):
                        keep[k] = lk          # held or handed out — pinned
                    else:
                        lk.release()           # won the probe — droppable
                cls._BUILD_LOCKS = keep
            cls._BUILD_LOCKS_WAIT[tk] = cls._BUILD_LOCKS_WAIT.get(tk, 0) + 1
            lock = cls._BUILD_LOCKS.get(tk)
            if lock is None:
                lock = threading.Lock()
                cls._BUILD_LOCKS[tk] = lock

            def _unpin() -> None:
                with cls._BUILD_LOCKS_GUARD:
                    n = cls._BUILD_LOCKS_WAIT.get(tk, 0) - 1
                    if n > 0:
                        cls._BUILD_LOCKS_WAIT[tk] = n
                    else:
                        cls._BUILD_LOCKS_WAIT.pop(tk, None)

            return cls._PinnedLock(lock, _unpin)

    @staticmethod
    def _fingerprint(tk: str) -> str | None:
        """Composite DFP+ITR × COTAHIST fingerprint (None → skip cache)."""
        try:
            from data_sources import _cache as _dc
            return _dc.webui_fingerprint(tk)
        except Exception:
            return None

    # [v2.2.1.7] THE STATEMENTS-ONLY FINGERPRINT (PERF-B's fix 1 — the
    # 180s reload's structural root): the composite embeds
    # cot:MAX(refdate), so EVERY daily COTAHIST sync invalidated EVERY
    # payload — including the ones that are 100% statement-derived.
    # The MAIN view's whole payload (TTM tables · margins chips · ROIC
    # single read) derives from DFP/ITR/FRE only: it now caches on
    # the statements side alone and survives a quotes sync (the
    # risco/full views keep the full composite — they read prices).
    @staticmethod
    def _fingerprint_statements(tk: str) -> str | None:
        try:
            from data_sources import _cache as _dc
            fp = _dc.webui_fingerprint_statements(tk)
            return fp or _dc.webui_fingerprint(tk)
        except Exception:
            return None

    @staticmethod
    def _cache_note(cached_at: str | None) -> str | None:
        """PT-BR provenance line for a cache hit (None when not a hit)."""
        if not cached_at:
            return None
        ts = str(cached_at)
        try:
            from datetime import datetime as _dt
            ts = _dt.fromisoformat(ts).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
        return (f"Pré-calculado em {ts} — os indicadores só mudam com "
                "novas demonstrações (DFP/ITR) ou cotações; recalculam "
                "automaticamente após a sincronização.")

    @staticmethod
    def _cache_note_stale(cached_at: str | None) -> str | None:
        """[v2.2.1.8] The SWR variant — the row served is from a
        PREVIOUS fingerprint (a sync landed since it was computed):
        the note says WHEN it was computed, that newer data is syncing
        and the refresh already runs in the background (the next load
        reads it)."""
        if not cached_at:
            return None
        ts = str(cached_at)
        try:
            from datetime import datetime as _dt
            ts = _dt.fromisoformat(ts).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
        return (f"Pré-calculado em {ts} — dados novos foram sincronizados "
                "desde então; o recálculo já roda em segundo plano (a "
                "próxima visita lê os valores atualizados).")

    # [v2.2.1.8] THE STALE-WHILE-REVALIDATE SERVE — the user's "its not
    # caching at all, companies that i loaded on last run, trying to
    # load again": a fingerprint change (any sync) used to mean a
    # MINUTES-LONG synchronous rebuild on the next visit. When a row
    # from a PREVIOUS fingerprint exists and is recent enough, it is
    # served IMMEDIATELY (with the stale note) and the rebuild runs in
    # a background thread (one per namespace+ticker — see _SWR_INFLIGHT)
    # under the SAME single-flight lock a synchronous build rides.
    def _swr_serve(self, ns: str, tk: str, view: str,
                   fp: str, *, key: str | None = None,
                   lock_key: str | None = None, fp_fn=None,
                   build=None) -> dict[str, Any] | None:
        """[v2.2.1.16] ITEM 4 — GENERALIZED: ``key`` is the payload-cache
        key (today it was always tk — the statements cache keys are
        {tk}|{period}|{n}, the red-flags key is tk) and the background
        rebuild rides fp_fn/build (the kick's own dispatch — overview
        keeps its defaults). All defaults reproduce the overview path
        byte-for-byte; the statements/red-flags views ride the same
        stale-serve + bg-rebuild the overview does (a reload-while-pending
        used to fire 2+ concurrent FULL builds on THEM too).
        """
        key = tk if key is None else key
        try:
            from data_sources import _cache as _dc
            row = _dc.get_webui_payload_stale(ns, key)
        except Exception:
            row = None
        if row is None:
            # the miss-reason line — the user's log pinpoints WHY the
            # cache missed (the row never existed vs the fp moved)
            print(f"[webui] financials.overview({tk},{view}) payload "
                  f"cache miss (no row) — building", file=sys.stderr)
            return None
        stored_fp = str(row.get("fingerprint") or "")
        if stored_fp == fp:
            return None    # same fp — get_webui_payload should've hit
        # too old → build synchronously (see _SWR_MAX_AGE_S)
        try:
            from datetime import datetime as _dt
            age = (_dt.now()
                   - _dt.fromisoformat(str(row.get("computed_at")))).total_seconds()
        except Exception:
            age = None
        # [v2.2.1.9] openai 6 — A NEGATIVE AGE (a computed_at in the
        # future — a corrupt clock or a malformed timestamp) must not
        # qualify as "fresh forever"; the honest degrade is the
        # synchronous build, exactly like an unreadable age.
        if age is None or age < 0 or age > self._SWR_MAX_AGE_S:
            _age_txt = ("?" if age is None else
                        ("futuro" if age < 0 else f"{age / 3600:.1f}h"))
            print(f"[webui] financials.overview({tk},{view}) payload "
                  f"cache miss (fp moved, row age {_age_txt} — too "
                  f"old for SWR) — building", file=sys.stderr)
            return None
        # the miss-reason line: WHICH fingerprint side moved (dfp/fre/
        # div/cot — the stored vs expected parts)
        print(f"[webui] financials.overview({tk},{view}) payload cache "
              f"miss (fp moved) — serving stale + rebuilding in "
              f"background\n  stored:    {stored_fp}\n"
              f"  expected:  {fp}", file=sys.stderr)
        kick_ok = self._swr_kick(ns, tk, view, fp, key=key,
                                 lock_key=lock_key, fp_fn=fp_fn, build=build)
        payload = row.get("payload") or {}
        # [v2.2.1.8] review — _cached_at pops UNCONDITIONALLY (the
        # fresh-hit path does the same; a leaked underscore key in the
        # served JSON is harmless but inconsistent)
        # [v2.2.1.10] deepseek 4 — the pop rides _strip_cached_at now:
        # data_sources._cache returns a FRESH json.loads copy per
        # read, so the strip can never reach another reader's dict
        # (the regression test pins the copy-on-read contract).
        self._strip_cached_at(payload)
        # [v2.2.1.11] openai 6 — THE START ANSWER RIDES THE STALE PATH
        # TOO: the kick's bool was ignored here, so a failed thread
        # START still answered the stale payload claiming "o recálculo
        # já roda em segundo plano" — a note about a worker that
        # never existed. The stale data still serves (it IS the useful
        # answer); the NOTE now says the truth (the rebuild could not
        # start — try again). The kick already recorded the failure
        # in _SWR_FAILED, so the pane's own retry (force=True) re-kicks.
        if not kick_ok:
            print(f"[webui] financials.overview({tk},{view}) SWR kick "
                  f"FAILED to start — serving stale with the honest "
                  f"note", file=sys.stderr)
            try:
                from datetime import datetime as _dt
                _ts = str(row.get("computed_at") or "")
                try:
                    _ts = _dt.fromisoformat(_ts).strftime(
                        "%d/%m/%Y %H:%M")
                except Exception:
                    pass
                payload["cache_note"] = (
                    f"Pré-calculado em {_ts} — dados novos foram "
                    "sincronizados desde então; o recálculo em segundo "
                    "plano NÃO pôde ser iniciado agora (recursos do "
                    "servidor) — tente novamente para reconstruir.")
            except Exception:
                payload["cache_note"] = (
                    "Pré-calculado — dados novos foram sincronizados "
                    "desde então; o recálculo em segundo plano NÃO "
                    "pôde ser iniciado agora — tente novamente.")
            return payload
        note = self._cache_note_stale(row.get("computed_at"))
        if note:
            payload["cache_note"] = note
        return payload

    @classmethod
    def _resolve_fp(cls, tk: str, view: str) -> str | None:
        """[v2.2.1.8] ONE view→fingerprint rule (overview's own + the
        SWR rebuild's): ``main`` caches on the statements-only composite
        (its payload is DFP/ITR/FRE-derived), every other view on the
        full composite (they read prices)."""
        return (cls._fingerprint_statements(tk) if view == "main"
                else cls._fingerprint(tk))

    @staticmethod
    def _strip_cached_at(payload: dict[str, Any]) -> str | None:
        """[v2.2.1.10] deepseek 4 — ONE pinned place for the
        ``_cached_at`` strip. The cache layer (get_webui_payload /
        get_webui_payload_stale) returns a FRESH json.loads dict per
        call — never the stored object — so deleting the underscore
        key from THIS dict can't mutate what a later reader sees (the
        old inline pops looked exactly like the shared-dict mutation
        flagged in v2.2.1.5). The regression test pins the
        copy-on-read contract both reads rely on."""
        ts = payload.get("_cached_at")
        if ts is not None:
            del payload["_cached_at"]
        return ts

    def _swr_kick(self, ns: str, tk: str, view: str, fp: str, *,
                  key: str | None = None, lock_key: str | None = None,
                  fp_fn=None, build=None) -> bool:
        """The background rebuild — ONE per (ns, key) at a time.

        The rebuild re-checks the payload cache under the lock first:
        a synchronous builder (or an earlier background run) may have
        landed the same fingerprint's row while this thread waited on
        the single-flight lock — a re-check miss costs one SELECT, a
        rebuild without it costs the whole minutes-long walk twice.

        [v2.2.1.8] review A2 — THE FINGERPRINT RE-RESOLVES under the
        lock: the captured fp can be stale by build time (a sync landed
        mid-flight and a synchronous builder already stored the NEWER
        row — storing under the captured fp would REPLACE it with an
        older-fingerprinted row and force another full rebuild on the
        next visit). The re-check, the build and the store all read the
        CURRENT fingerprint for the view.

        [v2.2.1.9] openai 2 — THE POST-BUILD RE-CHECK: a sync can land
        DURING the build itself (minutes-long walks); a payload built
        from a mid-sync source snapshot is a mixed generation — storing
        it under the build's starting fp would serve mixed data until
        the next sync moves the fp again. The fingerprint re-resolves
        AFTER the build too; a MOVED fp skips the store (the next visit
        rebuilds clean) and says so in the log.

        [v2.2.1.10] openai 1 — THE START ANSWER: a failed thread START
        (thread exhaustion, resource limits) used to leave the caller
        answering {building: true} with NO worker running — the pane
        polled for its entire ~12-min budget on a build that never
        existed. The kick now records the start failure in
        _SWR_FAILED (the very next poll surfaces the honest _error)
        AND answers False so the caller can answer _error immediately.

        [v2.2.1.16] ITEM 4 — GENERALIZED: ``key`` (the payload-cache key
        — was always tk), ``lock_key`` (the single-flight lock key —
        was tk+":"+view), ``fp_fn`` (the fingerprint rule — was
        _resolve_fp(tk, view)) and ``build`` (the builder — was
        _build_overview(tk, view)) let statements()/red_flags_view ride
        the SAME background rebuild the overview does (overview's
        defaults reproduce its path exactly).
        """
        import time as _time
        key = tk if key is None else key
        lock_key = (tk + ":" + view) if lock_key is None else lock_key
        fp_fn = (lambda: self._resolve_fp(tk, view)) if fp_fn is None else fp_fn
        build = build or (lambda: self._build_overview(tk, view=view))
        guard_key = f"{ns}|{key}"
        with self._SWR_INFLIGHT_GUARD:
            if guard_key in self._SWR_INFLIGHT:
                return True   # a worker already owns this build
            self._SWR_INFLIGHT.add(guard_key)
        # a NEW kick clears any stale failure marker (this build gets
        # to fail on its own — see _SWR_FAILED)
        with self._SWR_FAILED_GUARD:
            self._SWR_FAILED.pop(guard_key, None)

        def _fail(msg: str) -> None:
            with self._SWR_FAILED_GUARD:
                self._SWR_FAILED[guard_key] = (_time.monotonic(), msg)

        def _bg() -> None:
            try:
                with self._build_lock(lock_key):
                    # re-resolve NOW (under the lock) — a sync that
                    # landed mid-flight moved the fingerprint
                    fp_now = fp_fn()
                    if fp_now:
                        try:
                            from data_sources import _cache as _dc
                            fresh = _dc.get_webui_payload(ns, key, fp_now)
                        except Exception:
                            fresh = None
                        if fresh is not None:
                            return    # landed while we waited
                    result = build()
                    if isinstance(result, dict) and "_error" in result:
                        _fail(str(result.get("_error") or
                                  "build errored"))
                        return
                    if not fp_now:
                        return    # cache skipped — nothing to store
                    # [v2.2.1.9] the POST-BUILD re-check — the
                    # fingerprint the build STARTED under may have
                    # moved while the walk ran (a mid-build sync mixes
                    # generations); a moved fp SKIPS the store (a
                    # mixed payload must not shadow a clean rebuild).
                    fp_after = fp_fn()
                    if fp_after != fp_now:
                        # NOT a failure marker: the poller's NEXT kick
                        # rebuilds clean under the new fp automatically
                        # (the self-healing path — a marker would stop
                        # the poll and wait for a manual retry).
                        print(f"[webui] financials.overview({tk},{view}) "
                              f"bg rebuild DISCARDED (fp moved during "
                              f"the build — the next kick rebuilds "
                              f"clean)", file=sys.stderr)
                        return
                    try:
                        from data_sources import _cache as _dc
                        _dc.set_webui_payload(ns, key, fp_now, result)
                    except Exception:
                        pass
            except Exception as e:
                # the poller reads this as the pane's own error (see
                # the cold-miss path in overview())
                _fail(str(e) or "build crashed")
            finally:
                with self._SWR_INFLIGHT_GUARD:
                    self._SWR_INFLIGHT.discard(guard_key)

        # [v2.2.1.8] review — a failed thread START must not leak the
        # inflight key (the finally in _bg never runs; SWR rebuilds for
        # this (ns, ticker) would stop firing until restart).
        # [v2.2.1.10] openai 1 — AND the caller must learn the start
        # FAILED (it answered building:true — the poller would spin
        # for its whole budget on a build that never existed): the
        # failure is recorded (the next poll surfaces _error) and the
        # kick answers False so THIS call answers _error now.
        try:
            threading.Thread(target=_bg, name=f"swr-{ns}-{key}",
                             daemon=True).start()
            return True
        except Exception as e:
            with self._SWR_INFLIGHT_GUARD:
                self._SWR_INFLIGHT.discard(guard_key)
            _fail(f"não foi possível iniciar a reconstrução em segundo "
                  f"plano ({e}) — tente novamente")
            return False

    @classmethod
    def _swr_failure(cls, ns: str, tk: str) -> "tuple[float, str] | None":
        """[v2.2.1.9] A FRESH background-build failure for this
        (namespace, ticker), if any — the cold-miss poller surfaces it
        as the pane's own _error (None when the last build landed, or
        its failure is older than the TTL).

        [v2.2.1.10] deepseek 1 / openai 2 — NO MORE CONSUME-ON-READ:
        the marker used to POP on the first read ("the pane that sees
        the _error stops polling and shows its RETRY button"), so a
        SECOND pane polling the same (ns, ticker) after the pop saw
        NO marker — no _error, no retry, a full ~12-min spin on a
        build that had already failed (and a deterministic failure
        could even loop new build/failure cycles). The marker now
        PEEKS: it survives for the grace window so EVERY poller reads
        the same failure; the grace's expiry (or the client's forced
        retry) clears it and re-kicks. The TTL is the hard fence — a
        marker older than the client's whole poll budget reads as no
        failure (the honest next step is a fresh build anyway)."""
        import time as _time
        with cls._SWR_FAILED_GUARD:
            hit = cls._SWR_FAILED.get(f"{ns}|{tk}")
        if not hit:
            return None
        ts, msg = hit
        if (_time.monotonic() - ts) > cls._SWR_FAILED_TTL_S:
            return None
        return (ts, msg or "o cálculo falhou")

    def overview(self, ticker: str, view: str = "full",
                 force: bool = False) -> dict[str, Any]:
        """Overview data — TTM + annual + quarterly summaries + risk metrics.

        [v1.26.1] Payload-cached (see module docstring): a hit returns the
        stored JSON + the ⚡ cache_note; a miss builds (the v1.3 fix 1
        body, unchanged) and stores.

        [v2.2.1.5] VIEW-SCOPED BUILDS (the Financeiro subtab split): each
        subtab asks for its own payload — ``main`` (the TTM tables + the
        DRE waterfall's latest periods + the margins chips),
        ``trajetoria`` (the 10y annual + 8 quarterly series + DVA payout
        + year-end prices) and ``risco`` (the ratios walk + WACC what-if
        + DuPont + Altman). ``full`` keeps every section (the legacy
        one-payload contract). Each view caches under its own namespace
        and builds ONLY its sections — the default landing subtab no
        longer pays for the 79-ratio walk it doesn't render.

        Returns the data needed for:
          - Resultado TTM table (real trailing-twelve-months, latest quarter)
          - Balanço + Fluxo de Caixa tables (TTM metrics / 4Q averages)
          - Margens table (computed from TTM flows)
          - Trajetória Anual chart (Receita/EBITDA/Lucro bars + price line,
            periods=10 → from 2016 like the static dashboard)
          - Quarterly Trend table (QoQ deltas)
          - WACC + DuPont + Altman Z tables
          - Red Flags (server-side accounting consistency checks)
        """
        tk = ticker.upper()
        # [v2.2.1.9] deepseek 4 — an UNKNOWN view reads MAIN now (the
        # old fallback was full: a client typo (?view=risk) paid the
        # whole one-payload 3-minute walk; the dedicated route gates
        # its own views, and nothing in the client asks full anymore —
        # the generic /sections/ adapter registers financials:overview
        # generic=False, so no external consumer rides the default).
        view = view if view in self._OVERVIEW_VIEWS else "main"
        ns = {"full": self._NS_OVERVIEW, "main": self._NS_OVERVIEW_MAIN,
              "trajetoria": self._NS_OVERVIEW_TRAJ,
              "risco": self._NS_OVERVIEW_RISCO}[view]
        # [v2.2.1.7] main caches on the STATEMENTS-ONLY fingerprint (its
        # whole payload is DFP/ITR/FRE-derived — see
        # _fingerprint_statements; a quotes sync no longer rebuilds the
        # landing subtab). Every other view keeps the full composite.
        # [v2.2.1.8] the rule lives in _resolve_fp (the SWR background
        # rebuild reads the SAME rule — see _swr_kick).
        fp = self._resolve_fp(tk, view)
        # [v2.2.1.8] THE UNRESOLVED-FINGERPRINT LINE — fp None means the
        # cache is SKIPPED entirely (every visit builds from scratch —
        # reads exactly like "its not caching at all" from the outside).
        # One stderr line pins it (a data source the fingerprint reads
        # is missing/offline for this ticker).
        if not fp:
            print(f"[webui] financials.overview({tk},{view}) fingerprint "
                  f"UNRESOLVED — payload cache skipped (every load "
                  f"builds)", file=sys.stderr)

        # ── [v1.26.1] payload cache ──
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(ns, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(
                    self._strip_cached_at(cached))
                if note:
                    cached["cache_note"] = note
                return cached
            # [v2.2.1.8] STALE-WHILE-REVALIDATE — a fingerprint change
            # no longer costs the user a minutes-long synchronous
            # rebuild: a recent row from a PREVIOUS fingerprint serves
            # NOW (with the stale note) and the rebuild runs in the
            # background (see _swr_serve).
            stale = self._swr_serve(ns, tk, view, fp)
            if stale is not None:
                return stale
            # [v2.2.1.9] THE COLD-MISS KICK — the user's "AXIA3 still
            # taking long to load, almost always fails on first try":
            # the FIRST-EVER visit used to build synchronously — a
            # minutes-long HTTP request that the browser/proxy gave
            # up on, and the retry then hit the just-landed row (the
            # reported exactly-fails-once pattern). The SCOPED views
            # now answer an immediate {building: true} + the SAME
            # background kick the SWR rides (the client shows its
            # building state and polls — short requests, honest
            # feedback, no long-lived connection to drop). The legacy
            # ``full`` view keeps the synchronous contract (nothing in
            # the client asks it; an external consumer still gets the
            # one-payload answer).
            if view != "full":
                # [v2.2.1.10] THE GRACE READ (deepseek 1 / openai 2 —
                # the consume-on-read fix): a PEEK, never a pop. Inside
                # the grace window EVERY poller (a second pane, a second
                # browser tab) reads the SAME _error and stops — the
                # old pop left the second pane spinning for its whole
                # budget on a build that had already failed. Past the
                # grace the marker clears and the cold miss re-kicks
                # (the auto-retry); the client's RETRY rides force=True
                # and clears it immediately (a fresh failure can never
                # dead-lock the retry button for the TTL).
                fail = self._swr_failure(ns, tk)
                if fail is not None:
                    import time as _t
                    age = _t.monotonic() - fail[0]
                    if age <= self._SWR_FAILED_GRACE_S and not force:
                        print(f"[webui] financials.overview({tk},{view}) "
                              f"bg build FAILED ({age:.0f}s atrás) — "
                              f"surfacing the error", file=sys.stderr)
                        return {"ticker": tk, "_error":
                                f"O cálculo falhou: {fail[1]}"}
                    with self._SWR_FAILED_GUARD:
                        self._SWR_FAILED.pop(f"{ns}|{tk}", None)
                print(f"[webui] financials.overview({tk},{view}) cold "
                      f"miss — answering building:true + kicking the bg "
                      f"rebuild", file=sys.stderr)
                # [v2.2.1.10] openai 1 — a kick whose thread NEVER
                # STARTED (thread exhaustion) must not answer
                # building:true (the pane would poll its whole budget
                # on a build that never existed): the kick records the
                # start failure and answers False — the honest answer
                # is the pane's own _error, now.
                if not self._swr_kick(ns, tk, view, fp):
                    return {"ticker": tk, "_error":
                            "O cálculo falhou: a reconstrução em segundo "
                            "plano não pôde ser iniciada (recursos de "
                            "thread esgotados no servidor) — tente "
                            "novamente"}
                return {"ticker": tk, "view": view, "building": True,
                        "cache_note": None}

        # [WebUI v2.2.1.4] single-flight — see _BUILD_LOCKS. Late
        # arrivals re-check the payload cache once the builder's
        # set_webui_payload lands; a build error degrades to building.
        import time as _time
        _t0 = _time.perf_counter()
        with self._build_lock(tk + ":" + view):
            if fp:
                try:
                    from data_sources import _cache as _dc
                    cached = _dc.get_webui_payload(ns, tk, fp)
                except Exception:
                    cached = None
                if cached is not None:
                    note = self._cache_note(
                        self._strip_cached_at(cached))
                    if note:
                        cached["cache_note"] = note
                    return cached
                # [v2.2.1.8] the in-lock SWR re-check — the background
                # rebuild may have LANDED while this request waited on
                # the single-flight lock (the fresh row is a HIT now).
                stale = self._swr_serve(ns, tk, view, fp)
                if stale is not None:
                    return stale
                # (the scoped views answer building:true BEFORE the
                # lock — see the cold-miss kick above; only a ``full``
                # view or an unresolved fingerprint reaches this lock,
                # and both build synchronously.)
            result = self._build_overview(tk, view=view)

            if fp and "_error" not in result:
                # [v2.2.1.9] openai 2 — THE POST-BUILD RE-CHECK (the
                # synchronous twin of the bg path): a sync that landed
                # DURING the walk mixed the generations; storing the
                # mixed payload under the starting fp would serve it
                # until the NEXT sync. A moved fp skips the store (the
                # user still gets this build's answer — the next visit
                # rebuilds clean).
                fp_after = self._resolve_fp(tk, view)
                if fp_after == fp:
                    try:
                        from data_sources import _cache as _dc
                        _dc.set_webui_payload(ns, tk, fp, result)
                    except Exception:
                        pass
                else:
                    print(f"[webui] financials.overview({tk},{view}) "
                          f"build NOT stored (fp moved during the build "
                          f"— the next visit rebuilds clean)",
                          file=sys.stderr)
        # [v2.2.1.7] THE BUILD TIMING LINE — one line per build (the
        # user's 180s loads become diagnosable from the server log:
        # which view, which ticker, how long the build took; a cached
        # load never prints). Section-level detail stays behind
        # AGENT_VERBOSE_FINANCIALS (the ratios walk's own gate).
        print(f"[webui] financials.overview({tk},{view}) built in "
              f"{_time.perf_counter() - _t0:.1f}s", file=sys.stderr)
        return result

    def _build_overview(self, tk: str, view: str = "full") -> dict[str, Any]:
        """The build — see _build_overview_body for the sections.

        [v2.2.1.16] ITEM 3 — ONE engine_cache_scope for the WHOLE build:
        the TTM engines, the ratios walk and the single-metric reads now
        share ONE in-memory cache (the per-section scopes below become
        re-entrant no-ops) AND one write-behind flush at exit (ITEM 1 —
        one set_cached_batch for every engine row the build computed
        instead of one connect+commit per miss).
        """
        from skills._base import engine_cache_scope
        with engine_cache_scope():
            return self._build_overview_body(tk, view=view)

    def _build_overview_body(self, tk: str, view: str = "full") -> dict[str, Any]:
        result: dict[str, Any] = {"ticker": tk}

        # [v2.2.1.5] the view's own section set — a section not in the
        # set is never built (the whole point of the split: no batch
        # compute of engines the subtab doesn't render).
        sec = {
            "ttm": view in ("full", "main"),
            "annual": view in ("full", "main", "trajetoria"),
            "quarterly": view in ("full", "main", "trajetoria"),
            "ratios": view in ("full", "risco"),
            "chips": view in ("full", "main", "risco"),
            "prices": view in ("full", "trajetoria"),
            "red_flags": view == "full",
            "dva": view in ("full", "trajetoria"),
            "wacc": view in ("full", "risco"),
        }
        # [v2.2.1.5] MAIN's OWN WEIGHT BUDGET: the DRE waterfall reads
        # only the LATEST annual period + the LATEST standalone quarter
        # — the main subtab trims both series to 1 period each (the
        # Trajetória subtab owns the full 10y/8q reads).
        # [v2.2.1.7] THE TRIMESTRAL DEPTH: the Trajetória subtab asks 20
        # quarters now (the user's ask — five years of Tendência); the
        # full view keeps the 8-quarter default.
        annual_periods = 1 if view == "main" else _ANNUAL_PERIODS
        if view == "main":
            quarterly_periods = 1
        elif view == "trajetoria":
            quarterly_periods = self._QUARTERLY_PERIODS_TRAJ
        else:
            quarterly_periods = _QUARTERLY_PERIODS

        # ── 0. [v2.2.1.16] ITEM 3 — THE SINGLE DFP PASS + THE SHARED
        # QUARTERLY FETCH. The build used to read the same DFP rows 4-5×
        # per payload (the annual summary's own pass, the red-flags'
        # _fetch_all_statements_annual, the DVA mode's
        # _fetch_complete_annual — and the TTM mode's internal
        # quarterly() ON TOP of the quarterly section's own). ONE
        # _fetch_all_statements_annual at the max depth any consumer
        # needs now feeds them all: (a) the annual summary section rides
        # _annual_summary_from_all_data (the reshape of its accounts into
        # what _extract_metrics consumes); (b) _red_flags takes the pass
        # as prefetched data (no second fetch); (c) _dva_payout takes the
        # DVA accounts from the same pass; (d) the TTM section and the
        # quarterly section share ONE quarterly() call (the TTM mode's
        # own fetch — trimmed to each consumer's depth).
        # The pass fetches the UNION code set (KEY_CODES_BY_GRUPO +
        # SUMMARY_CODES' extras — 2.08/7.11.04/6.01.04/6.02.01.02) so the
        # reshape's metrics read exactly what _build_annual_summary's own
        # query returned.
        all_data: dict | None = None
        if sec["annual"] or sec["red_flags"] or sec["dva"]:
            try:
                # [v2.2.1.16] SUMMARY_CODES rides the FETCHERS import (the
                # skill's own data layer re-exports it — the spin-off
                # boundary inventory pins fetchers as THIS service's seam,
                # and a second skills module would need a new INVENTORY
                # row for one constant).
                from skills.cvm.financials.fetchers import (
                    SUMMARY_CODES,
                    _fetch_all_statements_annual,
                )
                dfp_need = max(
                    annual_periods,
                    5 if sec["red_flags"] else 0,
                    10 if sec["dva"] else 0,
                )
                all_data = _fetch_all_statements_annual(
                    tk, 1, dfp_need, extra_codes=SUMMARY_CODES)
            except Exception as e:
                all_data = None
                print(f"[webui] financials.overview({tk},{view}) single "
                      f"DFP pass failed: {e}", file=sys.stderr)

        qrt_data: dict | None = None
        if sec["ttm"] or sec["quarterly"]:
            try:
                from skills.cvm.financials.modes.quarterly import quarterly
                # the TTM mode's own fetch needs periods+3 quarters (the
                # year-ago window's snapshot average); the quarterly
                # section's depth can be shallower (main: 1) or deeper
                # (trajetória: 20) — ONE call at the max, trimmed per read
                n_q = max(quarterly_periods,
                           _TTM_PERIODS + 3 if sec["ttm"] else 0)
                qrt_data = quarterly(company=tk, periods=n_q,
                                     include_ttm=False)
            except Exception as e:
                qrt_data = None
                print(f"[webui] financials.overview({tk},{view}) shared "
                      f"quarterly fetch failed: {e}", file=sys.stderr)

        # ── 1. Latest TTM (real trailing twelve months) ──
        # The ttm mode returns periods OLDEST-FIRST; the last entry is the
        # latest TTM window (ending at the most recent quarter). We keep the
        # last 2 to compute the Δ 1A in the UI (latest vs 4 quarters back).
        # [v2.2.1.8] THE ENDS-ONLY WALK (PERF — the user's 180s loads):
        # this build reads ONLY periods[0] (the year-ago window) and
        # periods[-1] (the latest); ``windows="ends"`` computes exactly
        # those two (the 3 middle 8-engine chains were computed and
        # thrown away on every build — 5 windows → 2).
        # [v2.2.1.16] ITEM 3 — the SHARED quarterly fetch rides in via
        # ``quarterly_data`` (the mode's own call is skipped when the
        # shared data is present).
        if sec["ttm"]:
            try:
                from skills.cvm.financials.modes.ttm import ttm as ttm_mode
                ttm_data = ttm_mode(company=tk, periods=_TTM_PERIODS,
                                    windows="ends",
                                    quarterly_data=qrt_data)
                if ttm_data.get("status") == "ok" and ttm_data.get("periods"):
                    periods = ttm_data["periods"]
                    latest = periods[-1]
                    # [v2.2.1.8] the ends walk ships [year-ago, latest]
                    # (2 entries) — the old >= _TTM_PERIODS guard was for
                    # the 5-window walk.
                    year_ago = periods[0] if len(periods) >= 2 else None
                    result["ttm"] = {
                        "period_range": latest.get("period_range", ""),
                        "ttm_date": latest.get("ttm_date", ""),
                        "quarter": latest.get("quarter", ""),
                        "metrics": latest.get("metrics", {}),
                        "ratios": latest.get("ratios", {}),
                        "year_ago_metrics": (year_ago or {}).get("metrics", {}),
                    }
                else:
                    result["ttm"] = None
            except Exception as e:
                result["ttm"] = None
                result["ttm_error"] = str(e)

        # ── 2. Annual summary (10 years — Trajetória from 2016) ──
        # [v2.2.1.16] ITEM 3 — derived from the SINGLE DFP pass (the
        # reshape), falling back to the annual mode's own pass only when
        # the pass failed (payload shape identical).
        if sec["annual"]:
            try:
                if all_data is not None:
                    from skills.cvm.financials.fetchers import (
                        _annual_summary_from_all_data,
                    )
                    annual_data = _annual_summary_from_all_data(
                        all_data, annual_periods)
                else:
                    from skills.cvm.financials.modes.annual import annual
                    annual_data = annual(company=tk, periods=annual_periods)
                result["annual"] = annual_data if annual_data.get("status") == "ok" else None
            except Exception as e:
                result["annual"] = None
                result["annual_error"] = str(e)

        # ── 3. Quarterly summary (8 quarters — trend table) ──
        # [v2.2.1.16] ITEM 3 — the SHARED quarterly fetch (the same call
        # the TTM section rode), trimmed to THIS section's depth (main's
        # single latest quarter; the payload content is byte-identical
        # to the section's own fetch).
        if sec["quarterly"]:
            try:
                if qrt_data is not None and qrt_data.get("status") == "ok":
                    pds = list(qrt_data.get("periods") or [])
                    if len(pds) > quarterly_periods:
                        pds = pds[-quarterly_periods:]
                    quarterly_data = {**qrt_data, "periods": pds}
                else:
                    from skills.cvm.financials.modes.quarterly import quarterly
                    # [v2.2.1.7] include_ttm=False — the WebUI reads only
                    # ``periods`` from this response (its own ttm section
                    # rides the TTM mode above; the response's own 8-
                    # engine ttm chain was computed and discarded on every
                    # build (PERF-B's fix 2 — the same skip the TTM mode
                    # itself and the comparison keeps opting out of).
                    quarterly_data = quarterly(
                        company=tk, periods=quarterly_periods,
                        include_ttm=False)
                result["quarterly"] = quarterly_data if quarterly_data.get("status") == "ok" else None
            except Exception as e:
                result["quarterly"] = None
                result["quarterly_error"] = str(e)

        # ── 4. Ratios (WACC / DuPont / Altman — point-in-time) ──
        # [v2.2.1.7] THE SCOPED WALK (the user's "not having to compute
        # all 79" ask): the RISCO view's pane renders six registry
        # numbers — the walk now asks for exactly those (``only=`` —
        # the registry's own engine-cached ratio_fns, the same cache the
        # full walk rides). The FULL view keeps the 79-metric walk (the
        # legacy one-payload contract — the generic /sections/ adapter's
        # consumers and the comparador still ride it).
        if sec["ratios"]:
            try:
                from datetime import date as _date
                from skills._base import engine_cache_scope
                from skills.cvm.calculations._registry import (
                    compute_all_ratios as _car,
                )
                today = _date.today().isoformat()
                with engine_cache_scope():
                    ratios = _car(tk, today,
                                  only=self._RISCO_METRICS) \
                        if view == "risco" else _car(tk, today)
                result["ratios"] = ratios if "_error" not in ratios else None
            except Exception as e:
                result["ratios"] = None
                result["ratios_error"] = "falha ao calcular indicadores"
                print(f"[webui] financials.overview ratios({tk}) failed: {e}\n"
                      f"{traceback.format_exc()}", file=sys.stderr)

        # ── 4b. [WebUI 2.0.1] Margens (TTM): ROE/ROA/ROIC chips + ROIC ──
        # The user's ask: "Margens (TTM) table — ROE and ROA didnt get the
        # color scheme, also add ROIC here". ROE/ROA wear the profitability
        # ladder (skills/_colors/profitability.py — the SAME scheme the
        # Retornos grid + the Resultado TTM table wear) computed from the
        # TTM ratios the table itself renders; ROIC rides the ratios
        # walk's own registry value (TTM NOPAT / capital investido — the
        # same number the valuation heatmap + the Resultado TTM table
        # show). Chips are absent (None) when the value is — the client
        # renders the plain value then (the pre-2.0.1 look).
        #
        # [WebUI v2.0.2] The four MARGIN rows (Margem Bruta / EBITDA /
        # EBIT / Líquida) + the DuPont box's Margem Líquida join them —
        # the user's NEW margins sheet (upload/Margem-bruta-liquida-ebit-
        # ebitda.png → skills/_colors/margins.py: ≤0 salmão Prejuízo /
        # 0–10% creme Fina / 10–20% verde Saudável / >20% azul Forte).
        # [v2.2.1.5] the MAIN view's light read: the Margens table's ROIC
        # row is the ONLY ratios-walk number it renders — the full 79-
        # ratio walk would be the whole cost of the subtab for one row.
        # The main view asks the registry for ROIC alone (resolve_metric
        # → ratio_fn, engine-cached like every other read).
        if sec["chips"]:
            try:
                from skills._colors.profitability import \
                    profitability_range_color as _prof_color
                from skills._colors.margins import margins_range_color as _marg_color

                def _pchip(v: Any) -> dict | None:
                    if v is None:
                        return None
                    try:
                        c = _prof_color(float(v))
                    except (TypeError, ValueError):
                        return None
                    return ({"bg": c["bg"], "color": c["color"],
                             "range": c["range"]} if c.get("bg") else None)

                def _mchip(v: Any) -> dict | None:
                    if v is None:
                        return None
                    try:
                        c = _marg_color(float(v))
                    except (TypeError, ValueError):
                        return None
                    return ({"bg": c["bg"], "color": c["color"],
                             "range": c["range"]} if c.get("bg") else None)

                ttm_ratios = ((result.get("ttm") or {}).get("ratios")) or {}
                fin_ratios = result.get("ratios") or {}
                roic_val = fin_ratios.get("roic")
                if roic_val is None and not sec["ratios"]:
                    roic_val = self._single_ratio(tk, "roic")
                result["roic"] = roic_val
                result["margin_chips"] = {
                    "roe": _pchip(ttm_ratios.get("roe")),
                    "roa": _pchip(ttm_ratios.get("roa")),
                    "roic": _pchip(roic_val),
                    # [v2.0.2] the margins ladder (the user's new sheet)
                    "marg_bruta": _mchip(ttm_ratios.get("marg_bruta")),
                    "marg_ebitda": _mchip(ttm_ratios.get("marg_ebitda")),
                    "marg_ebit": _mchip(ttm_ratios.get("marg_ebit")),
                    "marg_liquida": _mchip(ttm_ratios.get("marg_liquida")),
                    "dupont_marg_liquida": _mchip(
                        fin_ratios.get("net_margin")
                        if fin_ratios.get("net_margin") is not None
                        else fin_ratios.get("margem_liquida")),
                }
            except Exception as e:
                result["roic"] = None
                result["margin_chips"] = {"roe": None, "roa": None, "roic": None}
                print(f"[webui] financials.overview margin_chips({tk}) failed: {e}",
                      file=sys.stderr)

        # ── 5. Year-end prices for the Trajetória overlay ──
        # {year: close} — Dec-31 (or closest prior trading day) close.
        if sec["prices"]:
            result["year_end_prices"] = self._year_end_prices(tk, result.get("annual"))

        # ── 6. Red Flags (server-side accounting consistency checks) ──
        # [v2.2.1.16] ITEM 3 — the checks read the SINGLE DFP pass
        # (prefetched ``all_data`` — no second _fetch_all_statements_
        # annual).
        if sec["red_flags"]:
            result["red_flags"] = self._red_flags(
                tk, result.get("annual"), all_data=all_data)

        # ── 7. [v2.1.7] the DVA per-exercício payout table (the v2.1.1
        # review's still-open pick): JCP × Dividendos × Lucros Retidos per
        # year + the payout against each year's lucro líquido (the
        # Sustentabilidade's own numbers, per exercise).
        # [v2.2.1.16] ITEM 3 — the DVA accounts ride the SAME single DFP
        # pass (the dva mode's own _fetch_complete_annual is skipped when
        # the pass is present).
        if sec["dva"]:
            dva_periods = self._dva_periods_from_all_data(all_data)
            result["dva_payout"] = self._dva_payout(
                tk, result.get("annual") or {}, dva_periods=dva_periods)

        # ── 8. [v2.1.7] the WACC what-if pre-fill (the v2.1.2 review's
        # ~60% pick): the LAST wacc_history row's components — the card's
        # inputs start at the registry's own numbers (kd, weights); a
        # missing row ships nothing and the card starts at its neutral
        # defaults.
        if sec["wacc"]:
            result["wacc_components"] = self._wacc_components(tk)

        return result

    # [v2.2.1.5] ONE metric from the registry — the main view's ROIC row
    # without the 79-ratio walk. Same engine-cache contract the walk
    # rides; a metric that fails reads None (the walk's own behavior).
    @staticmethod
    def _single_ratio(tk: str, name: str) -> Any:
        try:
            from datetime import date as _date
            from skills._base import engine_cache_scope
            from skills.cvm.calculations._registry import resolve_metric
            spec = resolve_metric(name)
            if not spec or not spec.ratio_fn:
                return None
            today = _date.today().isoformat()
            with engine_cache_scope():
                return spec.ratio_fn(tk, today)
        except Exception:
            return None

    # ── [v2.1.7] the DVA payout read — one SQL pass over the DVA
    # statement, the per-exercise remuneração-do-capital-próprio split
    # (JCP 7.08.04.01 · Dividendos 7.08.04.02 · Lucros Retidos
    # 7.08.04.03 — the 7.10.04.x twins for the new CVM chart), each
    # year's lucro líquido and the payout the pair produces.
    # [v2.2.1.16] ITEM 3 — ``dva_periods``: the DVA accounts from the
    # build's SINGLE DFP pass (see _dva_periods_from_all_data) — the dva
    # mode's own _fetch_complete_annual runs only when absent.
    @staticmethod
    def _dva_payout(ticker: str, annual: dict | None,
                    dva_periods: list | None = None) -> dict[str, Any]:
        if dva_periods is not None:
            periods = dva_periods
        else:
            try:
                from skills.cvm.financials.modes.dva import dva as dva_mode
                data = dva_mode(company=ticker, periods=10)
                periods = data.get("periods") or [] \
                    if isinstance(data, dict) and data.get("status") == "ok" \
                    else []
            except Exception:
                periods = []
        lucro_by_year: dict[str, float | None] = {}
        for p in (annual or {}).get("periods") or []:
            try:
                # the annual periods carry `period` ("2025") and
                # data_fim_exerc — the year key varies by statement shape.
                yk = str(p.get("year") or p.get("period")
                          or (p.get("data_fim_exerc") or "")[:4])
                lucro_by_year[yk] = (p.get("metrics") or {}).get("lucro_liquido")
            except Exception:
                pass
        rows: list[dict[str, Any]] = []
        for p in periods:
            accounts = p.get("accounts") or {}
            year = str(p.get("year") or p.get("period")
                       or (p.get("data_fim_exerc") or "")[:4])

            def _v(*codes: str) -> float | None:
                for c in codes:
                    v = (accounts.get(c) or {}).get("valor_brl")
                    if v is not None:
                        return float(v)
                return None

            jcp = _v("7.08.04.01", "7.10.04.01")
            div = _v("7.08.04.02", "7.10.04.02")
            ret = _v("7.08.04.03", "7.10.04.03")
            total = _v("7.08.04", "7.10.04")
            lucro = lucro_by_year.get(year)
            # [v2.1.8] openai 1.8 + mistral 4 — the payout's basis is the
            # JCP + Dividendos SUB-ACCOUNTS only: the old `or total`
            # fallback read the PARENT 7.08.04 total, which can be
            # mostly LUCROS RETIDOS (retained earnings are not a
            # distribution — a zero-dividend filer with a parent total
            # read a 100%+ payout). The parent total stays in its own
            # accounting figure (total); the PAYOUT stays "—" when the
            # sub-accounts don't carry it. A loss year reads "—" too (a
            # negative payout means nothing).
            dist = ((jcp or 0.0) + (div or 0.0)
                    if (jcp is not None or div is not None) else None)
            payout = (dist / lucro
                      if (dist is not None and lucro and lucro > 0)
                      else None)
            rows.append({
                "year": year, "jcp": jcp, "dividendos": div,
                "retidos": ret, "distribuido": dist,
                "lucro_liquido": lucro, "payout": payout,
            })
        # newest first — the table reads latest-exercise-at-top.
        rows.sort(key=lambda r: r["year"], reverse=True)
        return {"rows": rows} if rows else {"rows": []}

    # [v2.2.1.16] ITEM 3 — the DVA slice of the SINGLE DFP pass reshaped
    # into the dva mode's keyed-accounts shape ({codigo: {valor_brl}} —
    # what _dva_payout reads), newest-first like the mode's periods.
    # None when the pass is absent/has no DVA (the mode's own fetch runs).
    @staticmethod
    def _dva_periods_from_all_data(all_data: dict | None) -> list | None:
        if not isinstance(all_data, dict):
            return None
        dva = all_data.get("DVA")
        if not isinstance(dva, dict) or dva.get("status") != "ok":
            return None
        out: list[dict] = []
        for p in dva.get("periods") or []:
            keyed = {a.get("codigo"): {"valor_brl": a.get("valor_brl")}
                    for a in p.get("accounts") or [] if a.get("codigo")}
            out.append({
                "year": p.get("year"),
                "period": p.get("period"),
                "data_fim_exerc": p.get("data_fim_exerc"),
                "accounts": keyed,
            })
        return out or None

    # ── [v2.1.7] the WACC what-if pre-fill — the latest wacc_history row
    # (COE, Kd, weights, and the effective tax rate the registry used).
    # [WebUI v2.2.1.4] PERF: was wacc_history(ticker, today−120d, today)
    # — a DAILY-axis walk (~80 trading days × COE/beta+price+shares+debt
    # +Kd+tax recomputes ≈ 640 engine calls, minutes on big COTAHISTs)
    # to keep only the LAST row. Now the one-date read with a small
    # back-off (wacc_components_latest) — same row, seconds not minutes.
    @staticmethod
    def _wacc_components(ticker: str) -> dict[str, Any] | None:
        try:
            from skills.cvm.calculations.metrics.wacc import (
                wacc_components_latest,
            )
            row = wacc_components_latest(ticker) or None
            if not row:
                return None
            w = row.get("weights") or {}
            # [v2.2.1.6] deepseek #3 (carried from the v2.2.1.4
            # review) — dw reads the ENGINE's own d_weight, not a
            # re-derivation: a company with market cap None (e=0) but
            # debt > 0 re-derived dw=1.0 — the what-if card pre-filled
            # 100% debt for a company the engine itself refused to
            # weight. d_weight is None exactly when the engine could
            # not weight the row; the card's slider falls back to its
            # own default then.
            dw = w.get("d_weight")
            # [v2.1.8] openai 1.9 — the EFFECTIVE TAX the engine used
            # rides the components (the what-if's IR input pre-fills with
            # it: the old hardcoded 34.0 disagreed with the official WACC
            # before the user touched anything — the engine's own
            # fallback is 25%).
            try:
                from skills.cvm.calculations.metrics.wacc import (
                    DEFAULT_TAX_RATE as _WACC_DEFAULT_TAX,
                )
            except Exception:
                _WACC_DEFAULT_TAX = 0.25
            return {
                "coe": row.get("coe"),
                "kd": row.get("kd"),
                "wacc": row.get("wacc"),
                "d_weight": dw,
                "tax": (row.get("tax") if row.get("tax") is not None
                        else _WACC_DEFAULT_TAX),
                # [v2.2.1.5] the IR tooltip's honest label: True = the
                # engine's own 25% fallback rode the row (no effective
                # tax the DRE could read), False = the company's own
                # alíquota efetiva.
                "tax_default": row.get("tax") is None,
                "date": row.get("date"),
            }
        except Exception:
            return None

    # ── helpers ─────────────────────────────────────────────────────────────

    @staticmethod
    def _company_sibling_tickers(ticker: str) -> list[str]:
        """The company's OTHER B3 tickers (renames · old class codes).

        [v2.2.1.6] THE TRAJETÓRIA ANUAL PRICE FILL — a renamed company
        (or a re-coded class) trades its whole history under a ticker
        the current one shadows: the Trajetória Anual chart's price
        line read only the CURRENT symbol, so a 2025 rename showed a
        2025-only line over 10 years of bars. The identity source the
        app already trusts — bridge.db's ticker_map (cd_cvm + CNPJ,
        one row per ticker ever resolved) — answers the siblings.

        [v2.2.1.7] THE MUTUALLY-EXCLUSIVE IDENTITY (openai's finding:
        the old loop matched cd_cvm AND cnpj when both exist — a CNPJ
        match could pull tickers with a DIFFERENT cd_cvm, an unrelated
        historical series): cd_cvm when present, CNPJ only as the
        fallback when the code is empty — the one identity rule the
        docstring always claimed.
        """
        try:
            from data_sources.cvm._db import cvm_db_path
            import sqlite3 as _sq
            # cvm_db_path() is the CVM DIRECTORY (memory_db/cvm) — the
            # bridge rides beside dfp.db/itr.db, not one level up.
            db = cvm_db_path() / "bridge.db"
            if not db.exists():
                return []
            tk = (ticker or "").strip().upper()
            conn = _sq.connect(f"file:{db}?mode=ro", uri=True)
            try:
                row = conn.execute(
                    "SELECT cd_cvm, cnpj FROM ticker_map WHERE ticker = ?",
                    (tk,)).fetchone()
                if not row:
                    return []
                cd_cvm, cnpj = (str(row[0] or "").strip(),
                                str(row[1] or "").strip())
                # [v2.2.1.7] ONE key — cd_cvm first, CNPJ only when the
                # code is empty (never both).
                key = "cd_cvm" if cd_cvm else ("cnpj" if cnpj else "")
                if not key:
                    return []
                cand = cd_cvm or cnpj
                sibs: list[str] = []
                for r in conn.execute(
                    f"SELECT ticker FROM ticker_map"
                    f" WHERE {key} = ? AND ticker != ?"
                    f" ORDER BY ticker",
                    (cand, tk)).fetchall():
                    s = str(r[0] or "").strip().upper()
                    if s and s not in sibs:
                        sibs.append(s)
                return sibs
            finally:
                conn.close()
        except Exception:
            return []

    @classmethod
    def _year_end_prices(cls, ticker: str,
                         annual_result: dict | None) -> dict[str, float]:
        """Dec-31 (closest prior trading day) close per year label.

        Mirrors skills/cvm/financials/report/overview.py::_fetch_year_end_prices
        (single price_series fetch for the whole year range).

        [v2.2.1.6] THE SIBLING FILL — years the CURRENT ticker never
        traded (a rename: the company's price history lives under the
        OLD symbol) read the company's OTHER tickers (same cd_cvm/CNPJ
        — see _company_sibling_tickers): each missing year takes the
        best Dec-31 close any sibling offers, so the Trajetória Anual
        line spans the bars' whole range. A year with NO price under
        any of the company's tickers stays honestly absent (the line
        breaks — spanGaps is off for a reason).

        [v2.2.1.7] DETERMINISTIC SELECTION (openai's finding: the old
        fill took the FIRST sibling that covered a missing year — the
        SQLite return order decided which series won, not the closest
        year-end date). The walk now keeps the (date, close) pair per
        year across the current ticker and every eligible sibling and
        picks the LATEST date in each still-missing year — the current
        ticker's own years always won already (they were never
        missing) and stay untouched. The sibling read is CAPPED at 2
        symbols (PERF-B's fence — a many-alias company paid one 10y
        price_series per alias; two covers renames + old class codes,
        the fill's own cases).
        """
        try:
            periods = (annual_result or {}).get("periods") or []
            years = [str(p.get("period")) for p in periods if p.get("period")]
            if not years:
                return {}
            from skills.cvm.calculations.engines.price import price_series
            d_from, d_to = f"{min(years)}-01-01", f"{max(years)}-12-31"
            # per year: (date, close) — the LAST point per year wins
            # (the series arrives oldest-first, so a later row is a
            # later trading date inside the same year).
            best: dict[str, tuple[str, float]] = {}
            series = price_series(ticker, d_from, d_to) or []
            for point in series:
                d = point.get("date") or ""
                if len(d) >= 4 and point.get("close") is not None:
                    best[d[:4]] = (d, float(point["close"]))
            out = {y: best[y][1] for y in years if y in best}
            missing = [y for y in years if y not in best]
            if missing:
                # [v2.2.1.7] no early break: the BEST date across
                # siblings requires visiting them all (the [:2] cap
                # already bounds the cost — the old break-after-first-
                # complete-fill stopped at whichever sibling SQLite
                # returned first).
                for sib in cls._company_sibling_tickers(ticker)[:2]:
                    s2 = price_series(sib, d_from, d_to) or []
                    for point in s2:
                        d = point.get("date") or ""
                        if len(d) >= 4 and point.get("close") is not None:
                            y = d[:4]
                            if y in missing and y not in best:
                                best[y] = (d, float(point["close"]))
                            elif (y in best and y in missing
                                  and d > best[y][0]):
                                best[y] = (d, float(point["close"]))
                    for y in missing:
                        # overwrite, not first-wins: a later sibling
                        # with a LATER date in the same year improves
                        # the read (best[y] already carries the max).
                        if y in best:
                            out[y] = best[y][1]
            return out
        except Exception:
            return {}

    @staticmethod
    def _red_flags(ticker: str, annual_result: dict | None,
                    full_detail: bool = False,
                    all_data: dict | None = None) -> dict | None:
        """Accounting red flags via build_red_flags_section.

        [WebUI v1.5] Returns {"error": …} on failure (distinct from None =
        nothing to check) so the UI can render "verificação indisponível"
        instead of a false "no red flags" all-clear.

        [v2.0.14] ``full_detail`` — the Red Flags SUBTAB's read (the
        user's ask: "explain eventual warnings"): the summary column
        keeps every warning UNTRUNCATED instead of the 220-char clip
        the Visão Geral compact box rides.

        [v2.0.15] The return also carries ``keyed`` — the SAME
        dict-keyed statements the checks read (BPA/BPP/DRE/DVA) — so
        the Red Flags view can build its per-year Divergência
        breakdown from one pass (the Visão Geral compact box ignores
        the extra key; the rows shape is untouched).

        Fetches the 5 statements in ONE SQL pass (annual, 5 years), reshapes
        them to the dict-keyed accounts shape validate_statement_consistency
        expects, and extracts the check rows for the UI.

        [v2.2.1.16] ITEM 3 — ``all_data``: the overview build's SINGLE DFP
        pass, prefetched (no second _fetch_all_statements_annual — the
        pass was already fetched for the annual summary/DVA); when absent
        the checks fetch their own exactly as before.

        [v2.2.1.16] ITEM 5 — the MOEDA disclosure: a foreign currency
        anywhere in the pass surfaces the note (the guarded accounts
        read None → the checks' "não verificável" rows + the note explain
        WHY — a silent all-"—" would read like a broken sync).
        """
        try:
            from skills.cvm.financials.report.analysis import build_red_flags_section

            if all_data is None:
                from skills.cvm.financials.fetchers import \
                    _fetch_all_statements_annual
                all_data = _fetch_all_statements_annual(ticker, 1, 5)
            if not isinstance(all_data, dict) or "BPA" not in all_data:
                return None

            def _keyed(grupo: str) -> dict:
                """Reshape accounts list → {codigo: {label, valor_brl}}."""
                src = all_data.get(grupo) or {}
                out_periods = []
                for p in src.get("periods") or []:
                    accounts = {}
                    for a in p.get("accounts") or []:
                        accounts[a.get("codigo", "")] = {
                            "label": a.get("descricao") or a.get("codigo", ""),
                            "valor_brl": a.get("valor_brl"),
                        }
                    out_periods.append({
                        "data_fim_exerc": p.get("data_fim_exerc")
                            or f"{p.get('year')}-12-31",
                        "accounts": accounts,
                    })
                return {"status": src.get("status", "ok"), "periods": out_periods}

            keyed = {g: _keyed(g) for g in ("BPA", "BPP", "DRE", "DVA")}
            section = build_red_flags_section(
                keyed["BPA"], keyed["BPP"], keyed["DRE"],
                _keyed("DFC_MI"), keyed["DVA"],
                (annual_result or {}).get("periods") or [],
                full_detail=full_detail,
            )
            rows: list[list[str]] = []
            for sub in section.get("sections") or []:
                rows.extend(sub.get("rows") or [])
            if not rows:
                return None
            out: dict[str, Any] = {
                "rows": rows,
                "has_warnings": any("⚠" in str(r[1]) for r in rows if len(r) > 1),
            }
            # [v2.1.3 · deepseek 2] ``keyed`` rides ONLY the subtab's
            # full-detail read — the Visão Geral compact box never reads
            # it (the comment always said so), and it carries the full
            # 5-statement account maps (several times the rest of the
            # payload) into the overview's cache row for nothing.
            if full_detail:
                out["keyed"] = keyed
            # [v2.2.1.16] ITEM 5 — the foreign-currency disclosure (only
            # when one actually appears — every REAL-only payload stays
            # byte-identical).
            currencies = FinancialsService._foreign_currencies(all_data)
            if currencies:
                out["currency_note"] = (
                    "Demonstração em moeda estrangeira ("
                    + ", ".join(sorted(currencies))
                    + ") — sem conversão disponível; os valores lidos "
                      "aparecem como “—”.")
            return out
        except Exception as e:
            print(f"[webui] red_flags({ticker}) failed: {e}\n"
                  f"{traceback.format_exc()}", file=sys.stderr)
            return {"error": "verificação indisponível"}

    # [v2.2.1.16] ITEM 5 — the foreign-currency codes a statements pass
    # carries (the fetchers attach "moeda" ONLY on non-REAL rows — see
    # skills/cvm/financials/fetchers.py). One pass over the accounts;
    # the codes feed the disclosure notes (statements + red-flags).
    @staticmethod
    def _foreign_currencies(all_data: dict | None) -> set[str]:
        out: set[str] = set()
        if not isinstance(all_data, dict):
            return out
        for _g, gres in all_data.items():
            if not isinstance(gres, dict):
                continue
            for p in gres.get("periods") or []:
                for a in p.get("accounts") or []:
                    cur = a.get("moeda")
                    if cur and cur != "BRL":
                        out.add(str(cur))
        return out

    # ── [v2.0.14] the Red Flags SUBTAB (the user's ask: split the Red
    # Flags Contábeis table out of the Visão Geral + "explain eventual
    # warnings") ────────────────────────────────────────────────────────────

    # Per-check explanations — the "explain eventual warnings" half of
    # the ask. One entry per check label build_red_flags_section emits;
    # the DETALHE column's text itself already carries the numbers —
    # this column carries what the check MEANS and why it can fire.
    _RF_EXPLAIN: tuple[tuple[str, str, str], ...] = (
        ("BPA: 1 = 1.01 + 1.02",
         "O Ativo Total (conta 1) precisa fechar com a soma do Ativo "
         "Circulante (1.01) + Ativo Não Circulante (1.02) — a identidade "
         "estrutural do balanço patrimonial.",
         "Divergência aqui costuma vir de arredondamento de escala "
         "(mil/milhões), reclassificação entre circulante e não "
         "circulante, ou conta sem código na taxonomia da CVM "
         "(2012+). Divergências grandes em geral indicam conta "
         "ausente no exercício — confira o período citado na aba "
         "Demonstrações."),
        ("BPP: 2 = 2.01 + 2.02 + PL (2.03|2.08)",
         "O Passivo Total (conta 2) precisa fechar com a soma do "
         "Circulante (2.01) + Não Circulante (2.02) + Patrimônio "
         "Líquido — na conta 2.03 no plano antigo da CVM ou na 2.08 no "
         "plano NOVO (onde a 2.03 virou passivo financeiro; a checagem "
         "prefere a 2.08 quando é o PL daquele plano).",
         "Mesmas causas do BPA: arredondamento, reclassificação ou "
         "conta sem código. Se o Passivo é maior que a soma, pode "
         "haver subconta nova que a extração ainda não mapeia."),
        ("DRE: 3.03 = 3.01 − 3.02",
         "O Resultado Bruto (3.03) precisa fechar com Receita de "
         "Venda de Bens e Serviços (3.01) menos o Custos (3.02).",
         "[v2.0.15] A checagem entende as DUAS convenções de sinal: "
         "custo POSITIVO (3.03 = 3.01 − 3.02) e custo NEGATIVO — o "
         "dedutivo da CVM (3.03 = 3.01 + 3.02). Só aponta divergência "
         "quando NENHUMA das duas fecha. Uma diferença estável de "
         "50–70% em TODOS os exercícios, com o custo negativo, é a "
         "assinatura clássica da convenção dedutiva — não é erro "
         "contábil. Divergências que variam ano a ano pedem conferência "
         "no período citado (receita/deduções fora de 3.01/3.02)."),
        ("DVA: 7.08 = Σ(7.08.01-04)",
         "A Distribuição da Riqueza Adicionada (conta 7.08 do plano "
         "antigo; 7.10 no novo) precisa fechar com a soma das quatro "
         "formas de distribuição: Pessoal (7.08.01) + Impostos, Taxas e "
         "Contribuições (7.08.02) + Remuneração de Capitais de "
         "Terceiros (7.08.03) + Remuneração de Capitais Próprios "
         "(7.08.04).",
         "Divergência aqui costuma vir de linha de distribuição AUSENTE "
         "no exercício (uma das quatro formas sem valor lançado deixa "
         "a soma menor que o total) ou de conta sem código na "
         "taxonomia. Dentro do 7.08.04 (só a remuneração do capital "
         "próprio) é que moram JCP (7.08.04.01), Dividendos "
         "(7.08.04.02) e Lucros Retidos (7.08.04.03) — a tabela "
         "Proventos por Exercício lê essas subcontas."),
        ("DFC: 6.05 = 6.01 + 6.02 + 6.03 (+ 6.04)",
         "O Aumento/Redução de Caixa e Equivalentes (conta 6.05 do DFC) "
         "precisa fechar com a soma dos três fluxos: Operacional "
         "(6.01) + Investimento (6.02) + Financiamento (6.03), mais a "
         "variação cambial sobre caixa (6.04) quando houver.",
         "[v2.1.3] A identidade de caixa mais barata da contabilidade — "
         "se o ΔCaixa que a própria DFC declara não fecha com os fluxos, "
         "há linha ausente ou extração incorreta no período citado. "
         "Sem as contas 6.05/6.04 no exercício, a linha lê “Não "
         "verificável” (sem dado não é aprovação)."),
        ("ROE: PL positivo (3 últimos anos)",
         "O ROE só tem sentido com Patrimônio Líquido positivo — "
         "PL negativo (passivo a maior) torna o retorno sobre o PL "
         "matematicamente sem interpretação.",
         "PL negativo é o próprio alerta: a empresa consumiu suas "
         "reservas e acumula prejuízos (ou fez recompras acima do "
         "PL). Verifique a trajetória do PL na aba Demonstrações → "
         "BPP e o histórico de lucros na Visão Geral."),
        ("FCO: tendência 3 anos (não-declínio)",
         "O Fluxo de Caixa Operacional (FCO) dos últimos 3 "
         "exercícios precisa não cair ano a ano — lucro contábil "
         "com caixa operacional encolhendo é o clássico alerta de "
         "qualidade dos lucros (receitas reconhecidas sem caixa "
         "correspondente).",
         "FCO caindo 3 anos seguidos pode ser ciclo (setor "
         "descapitalizado), crescimento de estoques/receivables, ou "
         "reconhecimento de receita sem entrada de caixa. Cruze com "
         "a variação do capital de giro na DFC completa antes de "
         "concluir."),
        # [v2.1.7] the earnings-quality TRIO (the v2.1.2 review's proposed
        # detections — the user's pick this round): receivables × revenue,
        # inventory × COGS and the margin jump.
        ("BPA×DRE: contas a receber × receita (YoY)",
         "Contas a Receber (BPA 1.01.03) crescendo mais rápido que a "
         "Receita Líquida (DRE 3.01) ano a ano — quando o a receber "
         "cresce ≥10 p.p. acima da receita, vendas estão sendo "
         "reconhecidas sem caixa correspondente entrando (o accrual "
         "clássico de qualidade de lucros).",
         "Salto pontual pode ser um cliente grande com prazo maior "
         "(setor público, exportação) ou aquisição — o padrão que "
         "importa é o a receber SUBINDO sistematicamente mais que a "
         "receita. Venda de recebíveis (engenharia) e factoring "
         "podem DERRUBAR o a receber sem mudar o negócio."),
        ("BPA×DRE: estoques × custo dos vendidos (YoY)",
         "Estoques (BPA 1.01.04) acumulando ≥10 p.p. acima do Custo "
         "dos Produtos Vendidos (DRE 3.02) — produção entrando no "
         "estoque sem sair pelo custo: expectativa de venda que não "
         "aconteceu (ou obsolescência por vir).",
         "Setores cíclicos (siderurgia, construção) carregam estoque "
         "de propósito no ponto baixo do ciclo; varejo acumula antes "
         "de datas sazonais. O alerta é o estoque subindo muito "
         "acima do custo POR MAIS DE UM EXERCÍCIO seguido."),
        ("Margem líquida: salto > 5 p.p. (YoY)",
         "A margem líquida (lucro ÷ receita) movendo mais de 500bps "
         "de um ano para o outro — margem é estrutural; um salto "
         "dessa magnitude costuma ser efeito único (venda de ativo, "
         "reestruturação, crédito tributário) e não o novo run-rate.",
         "O salto para CIMA pede a pergunta 'o que não se repete "
         "aqui?'; o salto para BAIXO pede 'foi operacional ou "
         "extraordinário?'. Confira as linhas não-operacionais da "
         "DRE e o resultado financeiro antes de concluir."),
    )

    def red_flags_view(self, ticker: str) -> dict[str, Any]:
        """The Financeiro → Red Flags subtab (the user's ask: the table
        that lived crammed at the bottom of the Visão Geral becomes its
        own tab, with FULL (untruncated) detail + per-check
        explanations — "explain eventual warnings").

        FLAT contract payload (kpis + sections) rendered by the generic
        renderer — the same shape every other subtab rides.

        [v2.2.1.16] ITEM 4 — SINGLE-FLIGHT + SWR (overview()'s recipe,
        ported): the payload cache had NO single-flight — a
        reload-while-pending fired 2+ concurrent full builds of this
        subtab (the checks' DFP pass + the analysis builders each time).
        Now: one per-(ticker) lock (``tk:``redflags``) with the in-lock
        cache re-check (the late arrival rides the first caller's row),
        and a fingerprint change serves the STALE row immediately with
        the rebuild in the background (_swr_serve — the statements-only
        fp rides its own fp_fn). The COLD miss builds synchronously —
        the subtab is one DFP pass + consistency checks (seconds, not
        the overview's minutes); the client has no building-state UI
        for it, and an immediate {building: true} contract would need a
        poller the route never had. Documented choice.
        """
        tk = ticker.upper()

        # ── payload cache (the overview pattern — the checks ride the
        # same 1-SQL-pass + annual metrics) ──
        # [v2.2.1.8] review A1 — THE STATEMENTS-ONLY FINGERPRINT: the
        # red-flags payload is 100% statement-derived (BPA/BPP/DRE/DFC
        # consistency + annual metrics), yet it cached on the FULL
        # composite — every daily COTAHIST sync (the startup +
        # schedule auto-syncs) invalidated it. THE cross-run "loaded
        # last run, slow again" pattern for this subtab, gone.
        fp = self._fingerprint_statements(tk)
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(self._NS_RED_FLAGS, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(
                    self._strip_cached_at(cached))
                if note:
                    cached["cache_note"] = note
                return cached
            # [v2.2.1.16] ITEM 4 — the SWR serve (stale row answers NOW,
            # the rebuild lands for the NEXT load).
            stale = self._swr_serve(
                self._NS_RED_FLAGS, tk, "redflags", fp,
                fp_fn=lambda: self._fingerprint_statements(tk),
                build=lambda: self._build_red_flags_view(tk))
            if stale is not None:
                return stale

        # [v2.2.1.16] ITEM 4 — single-flight (the in-lock re-check rides
        # the same registry overview uses; the build runs under
        # ``tk:``redflags`` — different tickers/subtabs never serialize
        # each other).
        with self._build_lock(tk + ":redflags"):
            if fp:
                try:
                    from data_sources import _cache as _dc
                    cached = _dc.get_webui_payload(self._NS_RED_FLAGS, tk, fp)
                except Exception:
                    cached = None
                if cached is not None:
                    note = self._cache_note(
                        self._strip_cached_at(cached))
                    if note:
                        cached["cache_note"] = note
                    return cached
            result = self._build_red_flags_view(tk)
            # [v2.2.1.16] the post-build fp re-check (the synchronous
            # twin of the overview path — a sync that landed DURING the
            # build must not be shadowed by a mixed-generation row).
            if fp and "_error" not in result:
                fp_after = self._fingerprint_statements(tk)
                if fp_after == fp:
                    try:
                        from data_sources import _cache as _dc
                        _dc.set_webui_payload(self._NS_RED_FLAGS, tk, fp,
                                              result)
                    except Exception:
                        pass
                else:
                    print(f"[webui] financials.red_flags_view({tk}) build "
                          f"NOT stored (fp moved during the build — the "
                          f"next visit rebuilds clean)", file=sys.stderr)
        return result

    # ── [v2.0.15] the Divergência ANALYSIS builders ────────────────────────
    # The user's ask ("i also wanted to expand and provide detailes
    # analisys in case like that with Divergência"): per-period numeric
    # LINES + a computed diagnosis paragraph, read from the SAME keyed
    # statements the checks validated. Each builder returns a
    # structured detail CELL — {"lines": [...], "analysis": "..."} —
    # which the client renders as one wrapped line per period (no more
    # single-line horizontal scroll) plus the highlighted analysis
    # block. None = "nothing worth expanding" (the row keeps its plain
    # detail).

    @staticmethod
    def _rf_n(v: Any) -> float | None:
        """valor_brl as float (None-safe)."""
        try:
            if v is None:
                return None
            return float(v)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _rf_dre_analysis(cls, dre: dict) -> dict | None:
        """DRE — per-year 3.01/3.02/3.03 read + the sign-convention
        diagnosis (the user's PETR4 case: negative COGS that closes
        EXACTLY under 3.03 = 3.01 + 3.02)."""
        from webui.ports import fmt_num
        lines: list[str] = []
        pcts: list[float] = []
        n_neg = n_classic = n_signed = n_div = 0
        for p in dre.get("periods") or []:
            acc = p.get("accounts") or {}
            rev = cls._rf_n((acc.get("3.01") or {}).get("valor_brl"))
            cogs = cls._rf_n((acc.get("3.02") or {}).get("valor_brl"))
            gp = cls._rf_n((acc.get("3.03") or {}).get("valor_brl"))
            if rev is None or cogs is None or gp is None:
                continue
            # [v2.1.3 · deepseek 1] the classic identity reads |COGS| —
            # the validation.py:94 twin: with a NEGATIVE cost, the old
            # ``rev - cogs`` was the SIGNED identity in disguise, dc
            # equaled ds, and the classic branch fired first (mislabeled
            # years + the signed analysis path never ran — the exact
            # double-sign class v2.0.18 closed in validation.py). A
            # NEGATIVE cost is the signed convention's own signature —
            # its identity is checked FIRST, so the year wears the
            # convention it actually closes under.
            classic_cogs = abs(cogs) if cogs < 0 else cogs
            classic = rev - classic_cogs
            signed = rev + cogs
            dc = abs(gp - classic) / max(abs(classic), 1.0) * 100
            ds = abs(gp - signed) / max(abs(signed), 1.0) * 100
            if cogs < 0:
                n_neg += 1
            if (ds <= 5.0 if cogs < 0 else dc <= 5.0):
                if cogs < 0:
                    n_signed += 1
                    tag = ("fecha na convenção com sinal: "
                           "3.03 = 3.01 + 3.02 (custo negativo)")
                else:
                    n_classic += 1
                    tag = "fecha: 3.03 = 3.01 − 3.02"
            elif (dc <= 5.0 if cogs < 0 else ds <= 5.0):
                if cogs < 0:
                    n_classic += 1
                    tag = "fecha: 3.03 = 3.01 − 3.02"
                else:
                    n_signed += 1
                    tag = ("fecha na convenção com sinal: "
                           "3.03 = 3.01 + 3.02 (custo negativo)")
            else:
                n_div += 1
                pcts.append(dc)
                tag = (f"DIVERGE {dc:.1f}% — 3.01 − 3.02 = "
                       f"{fmt_num(classic)} (na convenção com sinal: {ds:.1f}%)")
            lines.append(f"{(p.get('data_fim_exerc') or '')[:4]}: "
                         f"3.01 = {fmt_num(rev, 0)} · 3.02 = {fmt_num(cogs, 0)} "
                         f"· 3.03 = {fmt_num(gp, 0)} → {tag}")
        if not lines:
            return None
        if n_div:
            span = (f"{min(pcts):.1f}% a {max(pcts):.1f}%" if len(pcts) > 1
                    else f"{pcts[0]:.1f}%")
            stable = len(pcts) > 1 and (max(pcts) - min(pcts)) < 10.0
            analysis = (f"Análise: divergência em {n_div} de {len(lines)} "
                        f"exercícios ({span}). ")
            analysis += (
                "A diferença estável entre os exercícios sugere "
                "convenção de apresentação (sinal de custo/receita) "
                "ou linha fora das contas 3.01/3.02 — não um erro "
                "pontual. Confira o sinal das contas no período e se "
                "há deduções/outras receitas lançadas fora da linha "
                "principal. "
                if stable else
                "A diferença VARIA entre os exercícios — mais "
                "compatível com reclassificação ou conta específica "
                "de um período; abra o exercício citado na aba "
                "Demonstrações → DRE. ")
            if n_neg:
                analysis += (f"Obs.: o custo (3.02) vem NEGATIVO em "
                             f"{n_neg} exercício(s) — nesses períodos a "
                             "identidade dedutiva lê-se 3.03 = 3.01 + "
                             "3.02; a checagem entende as duas "
                             "convenções.")
            return {"lines": lines, "analysis": analysis.strip()}
        # OK rows — expand only when the SIGNED convention was
        # involved (the PETR4 read: explain WHY it closes).
        if n_signed:
            return {
                "lines": lines,
                "analysis": (
                    f"Análise: o custo (3.02) é reportado com sinal "
                    f"NEGATIVO (convenção dedutiva da CVM) e a "
                    "identidade fecha como 3.03 = 3.01 + 3.02 em "
                    f"{n_signed} de {len(lines)} exercícios — a "
                    "checagem entende as duas convenções, então isso "
                    "NÃO é divergência contábil (a leitura clássica "
                    "3.01 − 3.02 só fecha com custo positivo)."),
            }
        return None

    @classmethod
    def _rf_bpa_analysis(cls, bpa: dict) -> dict | None:
        """BPA — per-year 1 vs 1.01+1.02 read + the new-chart note."""
        from webui.ports import fmt_num
        lines, pcts = [], []
        for p in bpa.get("periods") or []:
            acc = p.get("accounts") or {}
            total = cls._rf_n((acc.get("1") or {}).get("valor_brl"))
            cur = cls._rf_n((acc.get("1.01") or {}).get("valor_brl"))
            noncur = cls._rf_n((acc.get("1.02") or {}).get("valor_brl"))
            if total is None or cur is None or noncur is None:
                continue
            s = cur + noncur
            pct = abs(total - s) / max(abs(s), 1.0) * 100
            tag = "fecha" if pct <= 5.0 else f"DIVERGE {pct:.1f}%"
            if pct > 5.0:
                pcts.append(pct)
            lines.append(f"{(p.get('data_fim_exerc') or '')[:4]}: "
                         f"1 = {fmt_num(total, 0)} · 1.01 + 1.02 = "
                         f"{fmt_num(cur, 0)} + {fmt_num(noncur, 0)} = "
                         f"{fmt_num(s, 0)} → {tag}")
        if not pcts:
            return None
        span = (f"{min(pcts):.1f}% a {max(pcts):.1f}%" if len(pcts) > 1
                else f"{pcts[0]:.1f}%")
        return {"lines": lines, "analysis": (
            f"Análise: divergência em {len(pcts)} de {len(lines)} "
            f"exercícios ({span}). No novo plano de contas da DFP "
            "(2023+) as contas 1.01/1.02 podem ser SUBLINHAS (Caixa e "
            "Aplicações Financeiras), não os subtotais Circulante/Não "
            "Circulante — nesses arquivos a identidade clássica não "
            "fecha por construção. Diferenças pequenas e variáveis "
            "pedem conferência no período citado na aba "
            "Demonstrações → BPA.")}

    @classmethod
    def _rf_bpp_analysis(cls, bpp: dict) -> dict | None:
        """BPP — per-year 2 vs 2.01+2.02+PL read + reclass note."""
        from webui.ports import fmt_num
        lines, pcts = [], []
        for p in bpp.get("periods") or []:
            acc = p.get("accounts") or {}
            total = cls._rf_n((acc.get("2") or {}).get("valor_brl"))
            cur = cls._rf_n((acc.get("2.01") or {}).get("valor_brl"))
            noncur = cls._rf_n((acc.get("2.02") or {}).get("valor_brl"))
            # [v2.1.3 · deepseek 5] the 2.08 preference falls through a
            # NULL valor (a {"valor_brl": None} row is truthy, so the old
            # ``or``-chain picked it and the period silently dropped
            # while the summary check validated it).
            v208 = cls._rf_n((acc.get("2.08") or {}).get("valor_brl"))
            v203 = cls._rf_n((acc.get("2.03") or {}).get("valor_brl"))
            eq = v208 if v208 is not None else v203
            if total is None or cur is None or noncur is None or eq is None:
                continue
            s = cur + noncur + eq
            pct = abs(total - s) / max(abs(s), 1.0) * 100
            tag = "fecha" if pct <= 5.0 else f"DIVERGE {pct:.1f}%"
            if pct > 5.0:
                pcts.append(pct)
            lines.append(f"{(p.get('data_fim_exerc') or '')[:4]}: "
                         f"2 = {fmt_num(total, 0)} · 2.01 + 2.02 + PL = "
                         f"{fmt_num(cur, 0)} + {fmt_num(noncur, 0)} + "
                         f"{fmt_num(eq, 0)} = {fmt_num(s, 0)} → {tag}")
        if not pcts:
            return None
        span = (f"{min(pcts):.1f}% a {max(pcts):.1f}%" if len(pcts) > 1
                else f"{pcts[0]:.1f}%")
        return {"lines": lines, "analysis": (
            f"Análise: divergência em {len(pcts)} de {len(lines)} "
            f"exercícios ({span}). As causas usuais: reclassificação "
            "entre circulante/não circulante, o PL em código fora do "
            "2.03 no plano antigo (a checagem já prefere o 2.08 do "
            "novo plano quando existe) ou subconta nova que a "
            "extração ainda não mapeia. Confira o período citado na "
            "aba Demonstrações → BPP.")}

    @classmethod
    def _rf_dva_analysis(cls, dva: dict) -> dict | None:
        """DVA — per-year total vs Σ distribution lines (the
        validation.py fallback codes included)."""
        from webui.ports import fmt_num
        lines, pcts = [], []
        for p in dva.get("periods") or []:
            acc = p.get("accounts") or {}
            total = cls._rf_n((acc.get("7.08") or acc.get("7.10") or {})
                              .get("valor_brl"))
            parts = []
            for old, new in (("7.08.01", "7.11.01"), ("7.08.02", "7.11.02"),
                             ("7.08.03", "7.11.03"), ("7.08.04", "7.11.04")):
                v = cls._rf_n((acc.get(old) or acc.get(new) or {})
                              .get("valor_brl"))
                if v is not None:
                    parts.append(v)
            if total is None or not parts:
                continue
            s = sum(parts)
            pct = abs(total - s) / max(abs(s), 1.0) * 100
            tag = "fecha" if pct <= 5.0 else f"DIVERGE {pct:.1f}%"
            if pct > 5.0:
                pcts.append(pct)
            lines.append(
                f"{(p.get('data_fim_exerc') or '')[:4]}: total = "
                f"{fmt_num(total, 0)} · Σ distribuições "
                f"({len(parts)} de 4) = {fmt_num(s, 0)} → {tag}")
        if not pcts:
            return None
        span = (f"{min(pcts):.1f}% a {max(pcts):.1f}%" if len(pcts) > 1
                else f"{pcts[0]:.1f}%")
        return {"lines": lines, "analysis": (
            f"Análise: divergência em {len(pcts)} de {len(lines)} "
            f"exercícios ({span}). A causa típica é uma das quatro "
            "linhas de distribuição AUSENTE no exercício (Pessoal, "
            "Impostos, Capitais de Terceiros ou Capitais Próprios "
            "sem valor lançado — a soma fica menor que o total), ou "
            "conta sem código na taxonomia. Confira o DVA completo "
            "na aba Demonstrações.")}

    @classmethod
    def _rf_roe_analysis(cls, annual: list) -> dict | None:
        """ROE — the PL-negativo check: per-year PL lines."""
        from webui.ports import fmt_num
        lines: list[str] = []
        for p in (annual or [])[:3]:
            pl = cls._rf_n((p.get("metrics") or {}).get("patrimonio_liquido"))
            if pl is not None and pl < 0:
                lines.append(f"{p.get('period', '?')}: PL = "
                             f"{fmt_num(pl, 0)} — negativo")
        if not lines:
            return None
        return {"lines": lines, "analysis": (
            "Análise: PL negativo = passivo maior que ativo — as "
            "reservas foram consumidas por prejuízos acumulados "
            "(ou recompras acima do PL). Nesses períodos o ROE "
            "não tem leitura matemática; verifique a trajetória "
            "do PL na aba Demonstrações → BPP.")}

    @classmethod
    def _rf_fco_analysis(cls, annual: list) -> dict | None:
        """FCO — the 3-year decline check + the per-year accrual
        warnings.

        [v2.2.0.3] openai F6 — the builder can emit TWO kinds of FCO
        warning (the 3-year decline AND positive-profit/negative-FCO
        per year); the v2.2.0.2 structured cell carried only the
        decline, and because it REPLACES the original detail, the
        accrual warnings silently vanished from the rendered cell.
        Both ride the structured lines now."""
        from webui.ports import fmt_num
        sp = sorted([p for p in (annual or []) if p.get("period")],
                    key=lambda p: str(p.get("period")))
        last3 = sp[-3:]
        vals: list[tuple[Any, float | None]] = [
            (p.get("period"), cls._rf_n((p.get("metrics") or {}).get("fco")))
            for p in last3]
        lines: list[str] = []
        analysis = ""
        if len(vals) == 3 and all(v is not None for _, v in vals):
            f0, f1, f2 = (v for _, v in vals)
            if f0 > f1 > f2:
                lines += [f"{y}: FCO = {fmt_num(v, 0)}" for y, v in vals]
                analysis = (
                    f"Análise: FCO caindo 3 anos consecutivos — queda de "
                    f"{fmt_num(f0 - f1, 0)} e depois {fmt_num(f1 - f2, 0)}. "
                    "Lucro contábil com caixa operacional encolhendo é o "
                    "clássico alerta de QUALIDADE DOS LUCROS (receita "
                    "reconhecida sem entrada de caixa): cruze com a "
                    "variação do capital de giro na DFC antes de "
                    "concluir.")
        accruals: list[str] = []
        for p, (_y, _f) in zip(last3, vals):
            m = p.get("metrics") or {}
            lucro = cls._rf_n(m.get("lucro_liquido"))
            fco = cls._rf_n(m.get("fco"))
            if lucro is not None and fco is not None \
                    and lucro > 0 and fco < 0:
                accruals.append(
                    f"{p.get('period')}: lucro positivo "
                    f"({fmt_num(lucro, 0)}) com FCO negativo "
                    f"({fmt_num(fco, 0)}) — lucro sem caixa "
                    "(acumulação de accruals).")
        if accruals:
            lines += accruals
            analysis += (" ⚠️ Ano(s) com lucro positivo e FCO negativo — "
                         "acumulação de accruals.")
        if not lines:
            return None
        return {"lines": lines, "analysis": analysis.strip()}

    def _build_red_flags_view(self, tk: str) -> dict[str, Any]:
        # The annual metrics feed the ROE/FCO checks (the same fetch the
        # overview's checks ride — one SQL pass, no second source).
        # [v2.2.1.16] ITEM 3 — ONE DFP pass for the WHOLE view: the annual
        # metrics (the ROE/FCO checks) and the statements the checks read
        # were TWO DFP passes (annual()'s own + _red_flags'
        # _fetch_all_statements_annual); both now ride the ONE single-fetch
        # pass (the annual summary via _annual_summary_from_all_data's
        # reshape; the statements prefetched into _red_flags — no second
        # query).
        all_data: dict | None = None
        try:
            # [v2.2.1.16] SUMMARY_CODES rides the FETCHERS import (the
            # allowed seam — see the overview's own note).
            from skills.cvm.financials.fetchers import (
                SUMMARY_CODES,
                _fetch_all_statements_annual,
                _annual_summary_from_all_data,
            )
            all_data = _fetch_all_statements_annual(
                tk, 1, 5, extra_codes=SUMMARY_CODES)
            annual_data = _annual_summary_from_all_data(all_data, 5)
            annual_ok = annual_data if annual_data.get("status") == "ok" else None
        except Exception:
            annual_ok = None

        rf = self._red_flags(tk, annual_ok, full_detail=True,
                             all_data=all_data)

        if rf is None or rf.get("error"):
            return {"status": "ok", "kpis": [], "sections": [{
                "type": "table",
                "title": "Red Flags Contábeis",
                "description": "Verificação indisponível.",
                "columns": ["Verificação", "Status", "Detalhe"],
                "rows": [["—", "—",
                          "Nenhum dado contábil disponível para validação — "
                          "sincronize a fonte CVM (DFP/ITR) e volte."]],
                "formats": {},
            }]}

        rows: list[list[str]] = rf.get("rows") or []
        keyed = rf.get("keyed") or {}
        annual_periods = (annual_ok or {}).get("periods") or []
        n_warn = sum(1 for r in rows if len(r) > 1 and "⚠" in str(r[1]))
        n_ok = len(rows) - n_warn

        kpis: list[dict[str, Any]] = [
            {"label": "Verificações", "value": str(len(rows)),
             "tooltip": "Identidades contábeis checadas contra as 5 "
                        "demonstrações dos últimos exercícios (DFP)."},
            {"label": "Com atenção", "value": str(n_warn),
             "tooltip": "Verificações que apontaram divergência acima da "
                        "tolerância de 5% — a tabela abaixo traz a "
                        "quebra por exercício e a análise de cada uma."},
            {"label": "OK", "value": str(n_ok),
             "tooltip": "Verificações que fecharam dentro da tolerância "
                        "de 5%."},
        ]

        # [v2.0.15] The per-check ANALYSIS builders (the user's ask:
        # "expand and provide detailes analisys in case like that with
        # Divergência") — one per check label, keyed off the SAME
        # keyed statements the checks validated.
        builders: dict[str, Any] = {}
        if isinstance(keyed.get("DRE"), dict):
            builders["DRE: 3.03 = 3.01 − 3.02"] = self._rf_dre_analysis(
                keyed["DRE"])
        if isinstance(keyed.get("BPA"), dict):
            builders["BPA: 1 = 1.01 + 1.02"] = self._rf_bpa_analysis(
                keyed["BPA"])
        if isinstance(keyed.get("BPP"), dict):
            builders["BPP: 2 = 2.01 + 2.02 + 2.03"] = self._rf_bpp_analysis(
                keyed["BPP"])
        if isinstance(keyed.get("DVA"), dict):
            builders["DVA: 7.08 = Σ(7.08.01-04)"] = self._rf_dva_analysis(
                keyed["DVA"])
        builders["ROE: PL positivo (3 últimos anos)"] = self._rf_roe_analysis(
            annual_periods)
        builders["FCO: tendência 3 anos (não-declínio)"] = self._rf_fco_analysis(
            annual_periods)

        # The main table — [v2.0.15] the detail column is now a
        # STRUCTURED cell: each period's warning/breakdown on its own
        # wrapped line + the computed analysis paragraph under it (the
        # 2.0.14 single-string column read as one long horizontal-
        # scrolling line, and the ⚠/✓ glyphs arrived uncolored).
        explain = {lbl: (what, why) for lbl, what, why in self._RF_EXPLAIN}
        tbl_rows: list[list[Any]] = []
        for r in rows:
            label, status, detail = (r + ["—"])[:3]
            what, why = explain.get(label, ("", ""))
            analysis = builders.get(label)
            if isinstance(analysis, dict) and (analysis.get("lines")
                                               or analysis.get("analysis")):
                cell: Any = dict(analysis)
                if why:
                    cell["tooltip"] = why
            elif detail and detail != "—":
                # Fallback (no keyed statements / plain rows): the full
                # text still rides — as a wrapped detail cell now.
                # [v2.2.0.2] the user's report ("just one huge 1 line
                # that breaks the table"): the per-year reads arrive
                # SEMICOLON-separated ("; " between exercises), so the
                # cell now folds each exercise onto its OWN wrapped
                # line instead of shipping one 400-char string that
                # forces the section's horizontal scroll.
                cell = {"lines": [seg.strip()
                                  for seg in detail.split("; ") if seg.strip()]}
                if why:
                    cell["tooltip"] = why
            else:
                cell = "—"
            tbl_rows.append([
                {"text": label, "tooltip": what} if what else label,
                status,
                cell,
            ])
        sections: list[dict[str, Any]] = [{
            "type": "table",
            "title": "Verificações de Consistência Contábil",
            "description": (
                "Cada verificação compara identidades contábeis (e.g., "
                "Ativo = Circulante + Não Circulante) entre as contas das "
                "demonstrações (DFP, últimos 5 exercícios), com tolerância "
                "de 5%. Nas verificações com ⚠, a coluna de detalhe traz "
                "a quebra ANO A ANO e uma análise do padrão (convenção de "
                "sinal, plano de contas, conta ausente); passe o mouse "
                "sobre a verificação e sobre o detalhe para o que a "
                "checagem significa."
            ),
            "columns": ["Verificação", "Status", "Detalhe e análise"],
            "rows": tbl_rows,
            "formats": {},
        }]

        # The explanations table — the ask's "explain" made explicit in
        # one place (tooltips carry the same text inline).
        sections.append({
            "type": "table",
            "title": "O que cada verificação significa",
            "description": (
                "O raciocínio por trás de cada checagem e as causas mais "
                "comuns de uma divergência — a maior parte dos alertas "
                "vem de convenção de sinal, reclassificação ou conta sem "
                "código na taxonomia, não de erro contábil."
            ),
            "columns": ["Verificação", "O que confere", "Por que pode divergir"],
            # [v2.2.0.2] the user's report (the three long texts "are
            # just one lines"): the paragraphs ride the wrapped
            # lines-cell (each sentence its own block, the cell wraps)
            # — the table no longer needs its horizontal scrollbar.
            "rows": [[lbl,
                      {"lines": _rf_paragraph_lines(what)},
                      {"lines": _rf_paragraph_lines(why)}]
                     for lbl, what, why in self._RF_EXPLAIN],
            "formats": {},
            "collapsed": True,
        })

        return {"status": "ok", "kpis": kpis, "sections": sections}

    # ── statements ──────────────────────────────────────────────────────────

    def statements(self, ticker: str, period: str = "annual",
                   periods: int | None = None) -> dict[str, Any]:
        """All 5 statements (BPA/BPP/DRE/DFC/DVA) in ONE SQL pass.

        [v1.26.1] Payload-cached like overview() (same composite
        fingerprint; the columnar payload only changes with new
        DFP/ITR filings). No cache_note on hits — the Demonstrações
        subtab has no provenance line, the data just arrives fast.

        [v2.2.1.16] ITEM 4 — SINGLE-FLIGHT + SWR (overview()'s recipe,
        ported): the payload cache had NO single-flight — a
        reload-while-pending fired 2+ concurrent full builds (each a
        DFP or ITR+DFP pass + the columnar reshape). Now: one
        per-(cache_key) lock (``tk:stmt:{cache_key}``) with the in-lock
        cache re-check, and a fingerprint change serves the STALE row
        immediately with the rebuild in the background (_swr_serve —
        keyed by the cache_key so different period/depth rows never
        serialize each other). The COLD miss builds synchronously —
        the build is ONE SQL pass + a reshape (seconds, not the
        overview's minutes) and the Demonstrações tables have no
        building-state UI to poll. Documented choice.

        [v1.3 fix 1] Replaces the per-statement mode calls (bpa/bpp/dre/dfc/dva —
        5 SQL passes, cumulative quarterly values) with the single-fetch
        helpers used by the static dashboard's financials mode:
          - annual    → _fetch_all_statements_annual   (DFP, meses=12)
          - quarterly → _fetch_all_statements_quarterly (ITR+DFP, STANDALONE
                        flows = curr_cum − prev_cum; BPA/BPP snapshots with
                        carry-forward)

        Returns a compact columnar shape — the client switches
        Completo/BPA/BPP/DRE/DFC/DVA views without refetching:
          {
            "ticker", "status": "ok", "period_type",
            "labels": ["2016", ..., "2025"] | ["4T2024", ..., "3T2026"],  # oldest-first [v1.3 fix 4]
            "dates":  ["2016-12-31", ...],
            "statements": {
              "BPA": {"rows": [{"codigo", "label", "section", "values": [...]}]},
              "BPP": {...}, "DRE": {...}, "DFC": {...}, "DVA": {...}
            }
          }

        Args:
          ticker: B3 ticker.
          period: "annual" (default) or "quarterly".
          periods: Number of periods. Default 10 annual / 20 quarterly
                   (matches the static dashboard).
        """
        tk = ticker.upper()
        period = (period or "annual").strip().lower()
        if period not in ("annual", "quarterly"):
            return {"_error": f"período inválido: use 'annual' ou 'quarterly' (recebido: '{period}')"}

        n = periods if periods else (10 if period == "annual" else 20)
        n = max(1, min(int(n), 40))

        # ── [v1.26.1] payload cache ──
        # [v2.2.1.8] review A1 — THE STATEMENTS-ONLY FINGERPRINT: the
        # statements payload is 100% statement-derived (the 5
        # statements' columnar rows), yet it cached on the FULL
        # composite — every daily COTAHIST sync (the startup + schedule
        # auto-syncs) invalidated it. THE cross-run "companies that i
        # loaded on last run, trying to load again" pattern for the
        # Completo/BPA/BPP/DRE/DFC/DVA tables, gone.
        fp = self._fingerprint_statements(tk)
        cache_key = f"{tk}|{period}|{n}"
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(self._NS_STATEMENTS, cache_key, fp)
            except Exception:
                cached = None
            if cached is not None:
                # [v2.2.1.10] deepseek 4 — the pinned strip (the same
                # copy-on-read contract the overview reads ride).
                self._strip_cached_at(cached)
                return cached
            # [v2.2.1.16] ITEM 4 — the SWR serve (stale row answers NOW,
            # the rebuild lands for the NEXT load — keyed by the
            # cache_key, the lock by tk:stmt:{cache_key}).
            stale = self._swr_serve(
                self._NS_STATEMENTS, tk, f"stmt:{cache_key}", fp,
                key=cache_key, lock_key=f"{tk}:stmt:{cache_key}",
                fp_fn=lambda: self._fingerprint_statements(tk),
                build=lambda: self._build_statements(tk, period, n))
            if stale is not None:
                return stale

        # [v2.2.1.16] ITEM 4 — single-flight (the in-lock re-check + the
        # post-build fp re-check — overview()'s recipe; the lock key
        # carries the cache_key so a (period, n) build never serializes
        # another row's).
        with self._build_lock(f"{tk}:stmt:{cache_key}"):
            if fp:
                try:
                    from data_sources import _cache as _dc
                    cached = _dc.get_webui_payload(self._NS_STATEMENTS,
                                                   cache_key, fp)
                except Exception:
                    cached = None
                if cached is not None:
                    self._strip_cached_at(cached)
                    return cached
            result = self._build_statements(tk, period, n)

            if fp and isinstance(result, dict) and result.get("status") == "ok":
                # [v2.2.1.16] the post-build fp re-check (the synchronous
                # twin of the overview path — a mid-build sync must not
                # be shadowed by a mixed-generation row).
                fp_after = self._fingerprint_statements(tk)
                if fp_after == fp:
                    try:
                        from data_sources import _cache as _dc
                        _dc.set_webui_payload(self._NS_STATEMENTS, cache_key,
                                              fp, result)
                    except Exception:
                        pass
                else:
                    print(f"[webui] statements({cache_key}) build NOT "
                          f"stored (fp moved during the build — the next "
                          f"visit rebuilds clean)", file=sys.stderr)
        return result

    def _build_statements(self, tk: str, period: str,
                          n: int) -> dict[str, Any]:
        """The v1.3 fix 1 statements build (one SQL pass + columnar reshape)."""
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.financials.fetchers import (
                _fetch_all_statements_annual,
                _fetch_all_statements_quarterly,
            )
            with engine_cache_scope():
                if period == "quarterly":
                    data = _fetch_all_statements_quarterly(tk, 1, n)
                else:
                    data = _fetch_all_statements_annual(tk, 1, n)
        except Exception as e:
            print(f"[webui] statements({tk}) failed: {e}\n{traceback.format_exc()}",
                  file=sys.stderr)
            return {"_error": "erro ao carregar demonstrações"}

        if not isinstance(data, dict) or "BPA" not in data:
            err = data.get("error") if isinstance(data, dict) else None
            return {"_error": err or "sem dados de demonstrações"}

        # ── Build the columnar shape from the per-grupo results ──
        from skills.cvm.financials.modes._statement_sections import (
            bpa_section_for, bpp_section_for, dre_section_for,
            dfc_section_for, dva_section_for,
        )

        # 1. Labels + dates from the first grupo with periods (all grupos
        #    share the same period list construction).
        #    NOTE: annual fetchers return NEWEST-FIRST; quarterly fetchers
        #    (_build_quarter_labels) return OLDEST-FIRST. [WebUI v1.3 fix 4]
        #    Normalize BOTH to OLDEST-FIRST — Comparativo Anual and
        #    Comparativo Trimestral tables (and their charts) flow left →
        #    right, oldest period first, matching the Visão Geral trend.
        labels: list[str] = []
        dates: list[str] = []
        for grupo in ("BPA", "BPP", "DRE", "DFC_MI", "DVA"):
            src = data.get(grupo) or {}
            if src.get("status") == "ok" and src.get("periods"):
                for p in src["periods"]:
                    if period == "quarterly":
                        labels.append(str(p.get("period") or ""))
                    else:
                        labels.append(str(p.get("year")
                                          or (p.get("data_fim_exerc") or "")[:4]))
                    dates.append(p.get("data_fim_exerc") or "")
                break

        if not labels:
            return {"_error": "sem períodos disponíveis"}

        # [WebUI v1.3 fix 4] Annual arrives newest-first → flip it. Quarterly
        # already arrives oldest-first → keep as-is. Both end up oldest-first.
        if period == "annual":
            labels.reverse()
            dates.reverse()

        n_cols = len(labels)
        label_to_idx = {lab: i for i, lab in enumerate(labels)}

        def _col_index(p: dict) -> int | None:
            """Column index for a grupo's period, matched BY LABEL (not by
            position — grupos can have diverging period lists, e.g. DVA
            starting later than BPA)."""
            if period == "quarterly":
                key = str(p.get("period") or "")
                return label_to_idx.get(key)
            key = str(p.get("year") or (p.get("data_fim_exerc") or "")[:4])
            return label_to_idx.get(key)

        def _code_sort_key(row: dict) -> tuple:
            """'1.01.02' → (1, 1, 2) — natural numeric account ordering."""
            parts: list[int] = []
            for chunk in str(row.get("codigo", "")).split("."):
                try:
                    parts.append(int(chunk))
                except ValueError:
                    parts.append(9999)
            return tuple(parts)

        # 2. Rows per grupo: {codigo, label, section, values[n_cols]}.
        #    Accounts missing in a given period → None (UI shows "—").
        def _rows(grupo: str, section_fn) -> list[dict]:
            src = data.get(grupo) or {}
            by_code: dict[str, dict] = {}
            for p in src.get("periods") or []:
                col = _col_index(p)
                if col is None:
                    continue
                for a in p.get("accounts") or []:
                    code = a.get("codigo") or ""
                    if not code:
                        continue
                    row = by_code.setdefault(code, {
                        "codigo": code,
                        "label": a.get("descricao") or code,
                        "section": section_fn(code),
                        "values": [None] * n_cols,
                    })
                    if a.get("descricao"):
                        row["label"] = a["descricao"]
                    row["values"][col] = a.get("valor_brl")
            return sorted(by_code.values(), key=_code_sort_key)

        statements = {
            "BPA": {"rows": _rows("BPA", bpa_section_for)},
            "BPP": {"rows": _rows("BPP", bpp_section_for)},
            "DRE": {"rows": _rows("DRE", dre_section_for)},
            "DFC": {"rows": _rows("DFC_MI", dfc_section_for)},
            "DVA": {"rows": _rows("DVA", dva_section_for)},
        }

        out = {
            "ticker": tk,
            "status": "ok",
            "period_type": period,
            "labels": labels,
            "dates": dates,
            "statements": statements,
        }
        # [v2.2.1.16] ITEM 5 — the MOEDA disclosure: a foreign currency
        # anywhere in the pass (the fetchers attach "moeda" ONLY on
        # non-REAL rows) explains the "—" columns; every REAL-only
        # payload stays byte-identical (no key).
        currencies = self._foreign_currencies(data)
        if currencies:
            out["currency_note"] = (
                "Demonstração em moeda estrangeira ("
                + ", ".join(sorted(currencies))
                + ") — sem conversão disponível; os valores lidos "
                  "aparecem como “—”.")
        return out
