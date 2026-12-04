"""data_sources/quotes/live.py — LIVE index/crypto/commodity quotes (the chain).

[v2.0.18] The roadmap's "📈 KPIs macro: the indices row" engine — real
IBOV/S&P 500/NASDAQ levels (plus Bitcoin and Ethereum) on the Painel's
macro KPI row, from a source with LIVE intraday prices.

[v2.0.19] THE REAL-WORLD REWRITE (the user's report: "none of those
widgets returned any value, and i didnt see any warning or error on
powershell console or 📜 Log do sistema"). The v2.0.18 chain was
Yahoo→Stooq→brapi, and in the field BOTH free sources degraded at
once: Yahoo rate-limits unknown clients (HTTP 429 — needs a cookie
bootstrap from the homepage first) and Stooq serves a JS-check
interstitial to bots (a blank HTML, never the CSV). The chain now has
FIVE sources, all free, no key:

  1. Yahoo Finance chart endpoint —
     https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d
     [v2.0.19] THREE fixes:
     - the session BOOTSTRAPS with a finance.yahoo.com homepage GET
       first (the anonymous 429 class — both hosts — goes away once
       the cookie jar carries the homepage cookies; re-bootstraps
       hourly, and once more on a mid-chain 429);
     - prev_close reads the SECOND-TO-LAST daily bar of the response
       (claude #3 — with range=5d, meta.chartPreviousClose is the
       close BEFORE THE FIRST BAR OF THE WINDOW, i.e. a ~5-session
       move painted as the day's; the bars are the honest yesterday);
     - new symbols: GC=F (gold), SI=F (silver), BZ=F (Brent), DX-Y.NYB
       (dollar index) + the NDX twin (^NDX).
  2. TradingView public scanner (ONE batch POST covers every key —
     https://scanner.tradingview.com/global/scan) — indices, crypto
     pairs, gold/silver/DXY; the `change` column IS the vs-previous-
     close % (prev derived from it).
  3. Binance 24h ticker (crypto only) — api.binance.com/api/v3/
     ticker/24hr?symbol=BTCUSDT — lastPrice + priceChangePercent.
  4. Stooq daily CSV (last-ditch — the JS-check interstitial parses
     to zero closes and reads as a miss, never a crash).
  5. brapi.dev (IBOV only, ONLY with BRAPI_TOKEN set).

THE AVAILABILITY CONTRACT (openai P1 + claude #2 — the v2.0.18 chain
could stall the Painel ~90-96s on a total outage: 5 keys × 3 sources
× 6s timeouts, sequential):
  - keys fetch in PARALLEL (a small thread pool), each source's HTTP
    capped at 4s, the whole ``quotes()`` call bounded by a 15s budget
    (stragglers finish in the background and land in the cache for
    the NEXT refresh);
  - a FAILED key is NEGATIVE-cached for 120s (the miss rides the
    payload's ``missing`` list without re-walking the dead chain on
    every refresh);
  - per-key degradation is unchanged: a key the whole chain misses
    rides ``missing`` so its KPI card says so honestly.

[v2.0.19] THE LOGGING CONTRACT (the user's ask): every failure prints
a ``[webui] live-quotes: …`` line — the powershell console AND the
📜 drawer (the StdoutTee captures [webui] lines; messages carry the
word "failed" so the tee classifies them as warnings, not info).

Contract (unchanged shape)::

    quotes(["ibov", "gold"]) ->
    {"status": "ok",                       # ok even with missing keys
     "quotes": [{"key": "ibov",
                 "label": "IBOV",
                 "currency": "BRL",        # "BRL" | "USD"
                 "decimals": 0,            # [v2.0.19] per-key display
                 "unit": "pts",            # "pts" | "usd" | ""
                 "value": 138432.15,
                 "prev_close": 137100.0,
                 "variation_pct": 0.97,    # vs prev_close, signed
                 "source": "yahoo",        # yahoo|tradingview|binance|stooq|brapi
                 "as_of": "2026-12-04T14:32:00-03:00"}],
     "missing": []}
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from http.cookiejar import CookieJar
from typing import Any

# ── the symbol catalog — one row per Painel key ─────────────────────────────
# [v2.0.19] decimals/unit ride the catalog (mistral J-S1: the old
# value-level rule — 2 decimals under 10.000, 0 above — made IBOV read
# "170.703 pts" while S&P 5.998 read "5.998,00 pts" on the same row).
# unit: "pts" (index points) | "usd" (US$ prefix) | "" (plain number).
SYMBOLS: dict[str, dict[str, Any]] = {
    "ibov":   {"label": "IBOV", "currency": "BRL", "decimals": 0,
               "unit": "pts",
               "yahoo": "^BVSP", "tv": "BMFBOVESPA:IBOV",
               "stooq": "^BVSP", "brapi": "^BVSP"},
    "sp500":  {"label": "S&P 500", "currency": "USD", "decimals": 0,
               "unit": "pts",
               "yahoo": "^GSPC", "tv": "SP:SPX", "stooq": "^spx"},
    "nasdaq": {"label": "NASDAQ", "currency": "USD", "decimals": 0,
               "unit": "pts",
               "yahoo": "^IXIC", "tv": "NASDAQ:IXIC", "stooq": "^ndq"},
    # [v2.0.19] the NDX twin — the user reads "NASDAQ - NDX" (the
    # Nasdaq-100); the Composite (^IXIC) keeps the `nasdaq` key.
    "ndx":    {"label": "Nasdaq-100 (NDX)", "currency": "USD",
               "decimals": 0, "unit": "pts",
               "yahoo": "^NDX", "tv": "NASDAQ:NDX", "stooq": "^ndx"},
    "btc":    {"label": "Bitcoin", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "BTC-USD", "tv": "BINANCE:BTCUSDT",
               "binance": "BTCUSDT", "stooq": "btcusd"},
    "eth":    {"label": "Ethereum", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "ETH-USD", "tv": "BINANCE:ETHUSDT",
               "binance": "ETHUSDT", "stooq": "ethusd"},
    # [v2.0.19] the four the user asked to add: GOLD, SILVER, BRN1!
    # (Brent) and DXY (gold/silver as the TVC spot on TradingView and
    # the COMEX futures on Yahoo — same level story, different quotes).
    "gold":   {"label": "Ouro", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "GC=F", "tv": "TVC:GOLD", "stooq": "xauusd"},
    "silver": {"label": "Prata", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "SI=F", "tv": "TVC:SILVER", "stooq": "xagusd"},
    "brent":  {"label": "Brent (BRN1!)", "currency": "USD",
               "decimals": 2, "unit": "usd",
               "yahoo": "BZ=F", "stooq": "cb.f"},
    "dxy":    {"label": "DXY", "currency": "USD", "decimals": 2,
               "unit": "",
               "yahoo": "DX-Y.NYB", "tv": "TVC:DXY"},
}

_TTL_SECONDS = 60.0            # positive cache (per key)
_NEG_TTL_SECONDS = 120.0        # [v2.0.19] negative cache (per key)
_TIMEOUT = 4.0                  # per HTTP request (was 6.0)
_DEADLINE = 15.0                 # [v2.0.19] whole quotes() budget
_MAX_WORKERS = 6
_BOOT_TTL = 3600.0               # Yahoo cookie-bootstrap refresh
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# ── [v2.0.19] logging — one line per failure (console + the drawer) ─────────
# print() is THE transport: under the webui the StdoutTee captures
# "[webui]"-prefixed lines into the 📜 drawer (a line containing
# "failed" classifies as warning); a bare console run sees the same
# line on stdout. Never raises, never blocks the fetch path.


def _log(msg: str) -> None:
    try:
        print(f"[webui] live-quotes: {msg}", flush=True)
    except Exception:
        pass


# ── the caches (one lock; the network runs OUTSIDE it) ──────────────────────

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_neg: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()


def _http_get(url: str, timeout: float = _TIMEOUT) -> str:
    """One GET → body text (timeout + UA; raises to the caller)."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                               "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


# ── source 1: Yahoo Finance (chart endpoint; cookie-bootstrapped session) ──
# The anonymous 429 class: query1/query2 rate-limit a cookie-less
# client hard (the field report behind this rewrite). A session that
# first visits finance.yahoo.com (dropping the homepage cookies into
# the jar) answers the chart endpoint fine. The session re-bootstraps
# hourly and once more on a mid-chain 429.

_yahoo_lock = threading.Lock()
_yahoo_state: dict[str, Any] = {"opener": None, "boot": 0.0}


def _yahoo_opener(refresh: bool = False):
    """The shared cookie-bootstrapped opener (thread-safe, lazy)."""
    with _yahoo_lock:
        now = time.monotonic()
        if (not refresh and _yahoo_state["opener"] is not None
                and now - _yahoo_state["boot"] < _BOOT_TTL):
            return _yahoo_state["opener"]
        jar = CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar))
        opener.addheaders = [("User-Agent", _UA), ("Accept", "*/*")]
        try:
            opener.open("https://finance.yahoo.com", timeout=_TIMEOUT)
        except Exception:
            pass               # the homepage may 4xx — the jar is the point
        _yahoo_state["opener"] = opener
        _yahoo_state["boot"] = now
        return opener


def _yahoo(sym: str) -> tuple[dict[str, Any] | None, str | None]:
    """(row | None, error | None) — the chart call on the shared session.

    prev_close = the second-to-last DAILY BAR of the 5d response (the
    honest yesterday); meta.chartPreviousClose is only the fallback
    (it is the close before the window's FIRST bar — a ~5-session move).
    """
    op = _yahoo_opener()
    last_err: str | None = None
    for attempt in range(2):                    # 2nd attempt: re-bootstrap
        for host in ("query1", "query2"):
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                   + urllib.parse.quote(sym) + "?range=5d&interval=1d")
            try:
                data = json.loads(op.open(url, timeout=_TIMEOUT)
                                  .read().decode("utf-8", errors="replace"))
                res = (data.get("chart", {}).get("result") or [{}])[0]
                meta = res.get("meta", {})
                price = meta.get("regularMarketPrice")
                if price is None:
                    last_err = "sem regularMarketPrice"
                    continue
                raw_closes = ((res.get("indicators", {})
                               .get("quote") or [{}])[0]
                              .get("close") or [])
                closes = [c for c in raw_closes if c is not None]
                # [v2.0.20] mistral K-O3 — when the LAST bar's close is
                # null (the in-progress daily bar before Yahoo fills it,
                # a halted session), closes[-1] is the honest yesterday
                # and closes[-2] would paint a TWO-session move as the
                # day's. The last non-null close wins in that case.
                if raw_closes and raw_closes[-1] is None:
                    prev = closes[-1] if closes else None
                else:
                    prev = closes[-2] if len(closes) >= 2 else None
                if prev is None:
                    prev = meta.get("chartPreviousClose")
                ts = meta.get("regularMarketTime")
                as_of = None
                if isinstance(ts, (int, float)) and ts > 0:
                    as_of = (datetime.fromtimestamp(float(ts), tz=timezone.utc)
                             .astimezone(timezone(timedelta(hours=-3)))
                             .isoformat(timespec="minutes"))
                return ({"value": float(price),
                         "prev_close": float(prev) if prev is not None
                         and prev != 0 else None,
                         "source": "yahoo", "as_of": as_of}, None)
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code == 429 and attempt == 0:
                    op = _yahoo_opener(refresh=True)   # fresh cookies, once
                    break                            # restart both hosts
            except Exception as e:
                last_err = type(e).__name__
    return None, last_err


# ── source 2: TradingView public scanner (ONE batch POST) ───────────────────

def _tradingview_batch(syms: list[str]
                       ) -> tuple[dict[str, dict[str, Any]], str | None]:
    """(symbol → row, error | None) — one POST answers every symbol.

    columns: [name, close, change] — change IS the vs-previous-close %
    (prev derived from it). Public, no key; the scanner answers
    indices, crypto pairs, TVC spot commodities and the DXY.
    """
    if not syms:
        return {}, None
    try:
        payload = json.dumps({
            "symbols": {"tickers": syms, "query": {"types": []}},
            "columns": ["name", "close", "change"]}).encode()
        req = urllib.request.Request(
            "https://scanner.tradingview.com/global/scan", data=payload,
            headers={"User-Agent": _UA,
                     "Content-Type": "application/json"})
        data = json.loads(
            urllib.request.urlopen(req, timeout=_TIMEOUT)
            .read().decode("utf-8", errors="replace"))
        out: dict[str, dict[str, Any]] = {}
        for row in data.get("data") or []:
            s, d = row.get("s"), row.get("d") or []
            if not s or len(d) < 3 or d[1] is None:
                continue
            # [v2.0.20] deepseek 6 — the scanner has served ``change`` as
            # a string in past API revisions; a bare ``change / 100.0``
            # raises TypeError and the key degrades with a generic diag
            # instead of the honest "all sources failed" line.
            try:
                close = float(d[1])
                change = float(d[2]) if d[2] is not None else None
            except (TypeError, ValueError):
                continue
            prev = (close / (1.0 + change / 100.0)
                    if change is not None and change > -100 else None)
            out[s] = {"value": close,
                      "prev_close": prev,
                      "source": "tradingview",
                      "as_of": None}
        return out, None
    except Exception as e:
        return {}, f"{type(e).__name__}: {e}"[:80]


# ── source 3: Binance 24h ticker (crypto only) ──────────────────────────────

def _binance(sym: str) -> tuple[dict[str, Any] | None, str | None]:
    url = (f"https://api.binance.com/api/v3/ticker/24hr?symbol="
           + urllib.parse.quote(sym))
    try:
        data = json.loads(_http_get(url))
        last = data.get("lastPrice")
        pcp = data.get("priceChangePercent")
        if last is None:
            return None, "sem lastPrice"
        last = float(last)
        # [v2.0.20] deepseek 6 — guard the -100% total-loss edge (a zero
        # denominator raises instead of degrading) and a non-numeric pcp.
        try:
            pcp = float(pcp) if pcp is not None else None
        except (TypeError, ValueError):
            pcp = None
        prev = (last / (1.0 + pcp / 100.0)
                if pcp is not None and pcp > -100 else None)
        return ({"value": last,
                 "prev_close": prev,
                 "source": "binance", "as_of": None}, None)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:80]


# ── source 4: Stooq (daily CSV, no key — the interstitial reads a miss) ─────

def _stooq(sym: str) -> tuple[dict[str, Any] | None, str | None]:
    d2 = date.today()
    d1 = d2 - timedelta(days=10)
    url = ("https://stooq.com/q/d/l/?s=" + urllib.parse.quote(sym)
           + f"&d1={d1.strftime('%Y%m%d')}&d2={d2.strftime('%Y%m%d')}&i=d")
    try:
        text = _http_get(url)
        lines = [ln for ln in text.strip().splitlines() if ln.strip()]
        if lines and "html" in lines[0].lower():
            return None, "interstitial JS-check (não é o CSV)"
        closes: list[tuple[str, float]] = []
        for ln in lines[1:]:
            parts = ln.split(",")
            if len(parts) >= 5:
                try:
                    closes.append((parts[0], float(parts[4])))
                except ValueError:
                    continue
        if not closes:
            return None, "sem linhas no CSV"
        last_d, last = closes[-1]
        prev = closes[-2][1] if len(closes) >= 2 else None
        return ({"value": last, "prev_close": prev,
                 "source": "stooq",
                 "as_of": f"{last_d} (fechamento diário)"}, None)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:80]


# ── source 5: brapi.dev (IBOV only; needs BRAPI_TOKEN) ─────────────────────

def _brapi(sym: str) -> tuple[dict[str, Any] | None, str | None]:
    import os
    token = (os.environ.get("BRAPI_TOKEN") or "").strip()
    if not token:
        return None, None                 # no token → not tried, not an error
    url = ("https://brapi.dev/api/quote/"
           + urllib.parse.quote(sym)
           + "?token=" + urllib.parse.quote(token))
    try:
        data = json.loads(_http_get(url))
        row = (data.get("results") or [{}])[0]
        price = row.get("regularMarketPrice")
        if price is None:
            return None, "sem regularMarketPrice"
        prev = row.get("previousClose")
        return ({"value": float(price),
                 "prev_close": float(prev) if prev is not None else None,
                 "source": "brapi", "as_of": None}, None)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"[:80]


# ── the per-key chain — yahoo → tradingview → binance → stooq → brapi ───────

def _finish(row: dict[str, Any], key: str, spec: dict[str, Any]
            ) -> dict[str, Any]:
    """Stamp the catalog fields + the derived variation on a source row."""
    hit = dict(row)
    hit["key"] = key
    hit["label"] = spec["label"]
    hit["currency"] = spec["currency"]
    hit["decimals"] = spec.get("decimals", 2)
    hit["unit"] = spec.get("unit", "usd")
    v, p = hit.get("value"), hit.get("prev_close")
    hit["variation_pct"] = (
        (v / p - 1.0) * 100.0
        if v is not None and p not in (None, 0) else None)
    return hit


def quotes(keys: list[str], ttl: float | None = None) -> dict[str, Any]:
    """The live quotes for ``keys`` (TTL-cached per key; per-key degrade).

    Never raises: a fetch failure is the ``missing`` list, the same way
    a synced source's missing symbol rides its own degradation note.

    [v2.0.19] Availability: parallel per-key fetches inside a 15s
    budget (stragglers finish in the background and land in the cache
    for the next refresh), a 120s negative cache per failed key, and a
    warning log line per failure (console + the 📜 drawer).
    """
    wanted: list[str] = []
    seen: set[str] = set()
    for k in keys or []:
        kk = str(k).strip().lower()
        if kk in SYMBOLS and kk not in seen:
            seen.add(kk)
            wanted.append(kk)
    if not wanted:
        return {"status": "ok", "quotes": [], "missing": []}
    ttl = _TTL_SECONDS if ttl is None else max(0.0, float(ttl))

    now = time.monotonic()
    fresh: dict[str, dict[str, Any]] = {}
    to_fetch: list[str] = []
    with _lock:
        for k in wanted:
            hit = _cache.get(k)
            if hit and now - hit[0] < ttl:
                fresh[k] = hit[1]
                continue
            neg = _neg.get(k)
            if neg and now - neg[0] < _NEG_TTL_SECONDS:
                continue            # recently failed — ride as missing
            to_fetch.append(k)
    if not to_fetch:
        out = [fresh[k] for k in wanted if k in fresh]
        missing = [k for k in wanted if k not in fresh]
        return {"status": "ok", "quotes": out, "missing": missing}

    # ── PHASE 1 — Yahoo, in parallel (the primary source for every
    # key it covers). Only the misses fall through to the batch, so a
    # healthy Yahoo day never pays the TradingView round trip.
    results: dict[str, tuple[dict[str, Any] | None, list[str]]] = {}

    # [v2.0.20] ONE WHOLE-CALL BUDGET (openai 1 + deepseek 1 + mistral
    # K-O1 — the three reviews of v2.0.19 agreed): the old code gave
    # EACH _parallel() phase a fresh 15s allowance (and the ``with
    # ThreadPoolExecutor`` exit joined every straggler via
    # shutdown(wait=True), so even the 15s was not enforced on the
    # caller's wait). The budget is now measured from quotes()'s own
    # t0: every phase sees the SAME deadline, the tail phase gets the
    # remainder, and the executor shuts down with wait=False so
    # stragglers genuinely finish in the background and land in the
    # cache via _done (the docstring's original promise, finally true).
    t0 = time.monotonic()

    def _done(k: str, res: tuple) -> None:
        """Cache the row (or the miss) whatever the caller collected."""
        row, diag = res
        with _lock:
            if row:
                _cache[k] = (time.monotonic(), row)
            else:
                _neg[k] = (time.monotonic(), "; ".join(diag) or "sem fonte")

    def _parallel(fn, keys: list[str]) -> None:
        """Run ``fn(k)`` for every key, collect results within the
        REMAINDER of the whole-call budget (stragglers finish in the
        background and cache via _done when they land)."""
        if not keys:
            return
        ex = ThreadPoolExecutor(max_workers=_MAX_WORKERS)
        try:
            futs = {ex.submit(fn, k): k for k in keys}
            budget = _DEADLINE - (time.monotonic() - t0)
            if budget <= 0:
                # the call's 15s are already spent — no more waiting:
                # mark the keys, let the workers cache in the background.
                for fut, k in futs.items():
                    if k not in results:
                        results[k] = (None, ["prazo esgotado (15s de orçamento)"])
                        fut.add_done_callback(
                            lambda f, _k=k: _done(
                                _k, f.result()
                                if not f.cancelled() and f.exception() is None
                                else (None, ["fallback cancelado"])))
                return
            try:
                for fut in as_completed(futs, timeout=budget):
                    k = futs[fut]
                    # [v2.0.20] deepseek 1 — an unexpected worker
                    # exception must not take the macro row down (the
                    # "Never raises" contract): it degrades as a miss
                    # with the exception's own name on the diag.
                    try:
                        res = fut.result()
                    except Exception as e:             # noqa: BLE001
                        res = (None, [f"worker error: {type(e).__name__}"])
                    results[k] = res
                    _done(k, res)
            except TimeoutError:
                for fut, k in futs.items():
                    if k not in results:
                        results[k] = (None, ["prazo esgotado (15s de orçamento)"])
                        fut.add_done_callback(
                            lambda f, _k=k: _done(
                                _k, f.result()
                                if not f.cancelled() and f.exception() is None
                                else (None, ["fallback cancelado"])))
        finally:
            # wait=False — the caller returns at the budget; stragglers
            # keep running on the executor's own threads (the process
            # outlives this call; _done publishes their rows).
            ex.shutdown(wait=False)

    def _yahoo_step(k: str) -> tuple[dict[str, Any] | None, list[str]]:
        spec = SYMBOLS[k]
        if not spec.get("yahoo"):
            return None, []
        row, err = _yahoo(spec["yahoo"])
        if row:
            return _finish(row, k, spec), []
        return None, [f"yahoo failed: {err}"] if err else []

    _parallel(_yahoo_step, to_fetch)

    # ── PHASE 2 — the TradingView batch, ONE POST for every key the
    # scanner covers that Yahoo just missed (a failed batch degrades
    # to the per-symbol diag line).
    tv_need = [k for k in to_fetch
               if k not in results or not results[k][0]]
    tv_rows: dict[str, dict[str, Any]] = {}
    tv_err: str | None = None
    tv_syms = [SYMBOLS[k]["tv"] for k in tv_need if SYMBOLS[k].get("tv")]
    if tv_syms and _DEADLINE - (time.monotonic() - t0) > _TIMEOUT:
        tv_rows, tv_err = _tradingview_batch(tv_syms)
        if tv_err:
            _log(f"tradingview failed ({len(tv_syms)} símbolos): {tv_err}")
        for k in tv_need:
            spec = SYMBOLS[k]
            hit = tv_rows.get(spec.get("tv") or "") if not tv_err else None
            if hit:
                row = _finish(hit, k, spec)
                results[k] = (row, [])
                _done(k, (row, []))
            elif spec.get("tv") and k not in results:
                # [v2.0.20] mistral K-O4 — only keys the scanner was
                # actually asked about carry the TV diag line: Brent has
                # NO tv symbol and was never in the batch POST, so its
                # miss must blame the sources that exist (stooq), not
                # TradingView.
                results[k] = (None, [f"tradingview failed: "
                                     + (tv_err or "símbolo sem resposta")])
    elif tv_syms and tv_need:
        _log("tradingview skipped — orçamento de 15s esgotado no Yahoo")

    # ── PHASE 3 — the tail chain per remaining key: binance → stooq
    # → brapi, in parallel (each key walks its own order).
    def _tail_step(k: str) -> tuple[dict[str, Any] | None, list[str]]:
        spec = SYMBOLS[k]
        diag = list(results.get(k, (None, []))[1])
        if spec.get("binance"):
            row, err = _binance(spec["binance"])
            if row:
                return _finish(row, k, spec), []
            if err:
                diag.append(f"binance failed: {err}")
        if spec.get("stooq"):
            row, err = _stooq(spec["stooq"])
            if row:
                return _finish(row, k, spec), []
            if err:
                diag.append(f"stooq failed: {err}")
        if spec.get("brapi"):
            row, err = _brapi(spec["brapi"])
            if row:
                return _finish(row, k, spec), []
            if err:
                diag.append(f"brapi failed: {err}")
        return None, diag

    tail_need = [k for k in to_fetch
                 if k not in results or not results[k][0]]
    # the tail results REPLACE the phase-1/2 misses (keep the earlier
    # diag lines when the tail also misses)
    pre_diag = {k: results.get(k, (None, []))[1] for k in tail_need}

    def _tail_collect(k: str) -> tuple[dict[str, Any] | None, list[str]]:
        row, diag = _tail_step(k)
        return row, (diag if row else pre_diag.get(k, []) + diag)

    _parallel(_tail_collect, tail_need)

    for k in to_fetch:
        row, diag = results.get(k, (None, []))
        if row:
            fresh[k] = row
        else:
            spec = SYMBOLS[k]
            why = "; ".join(diag) or "nenhuma fonte respondeu"
            _log(f"{spec['label']} — todas as fontes falharam (failed): {why}")
    out = [fresh[k] for k in wanted if k in fresh]
    missing = [k for k in wanted if k not in fresh]
    return {"status": "ok", "quotes": out, "missing": missing}
