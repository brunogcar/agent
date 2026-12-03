"""data_sources/quotes/live.py — LIVE index/crypto quotes (the chain).

[v2.0.18] The roadmap's "📈 KPIs macro: the indices row" engine — the
user's ask: real IBOV/S&P 500/NASDAQ levels (plus Bitcoin and Ethereum)
on the Painel's macro KPI row, from a source with LIVE intraday prices
("i guess we will need a new alternative sources (agent/data_sources/)
that also supports LIVE intraday prices, we can do as you suggested
with Yahoo first, Stooch/brapi as fallback").

THE CHAIN (first source that answers a key wins, per key):
  1. Yahoo Finance chart endpoint —
     https://query2.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d
     (query1 is the fallback host — one of the two rate-limits an
     unknown client before the other) — free, no key, JSON;
     meta.regularMarketPrice is intraday-fresh.
  2. Stooq daily CSV —
     https://stooq.com/q/d/l/?s={sym}&d1={-10d}&d2={today}&i=d
     Free, no key; the last two closes give price + prev close (the
     day granularity is the honest trade-off, disclosed in the note).
     A JS-check interstitial (a bot-guard) parses to zero closes and
     reads as a miss, never a crash.
  3. brapi.dev (IBOV only, ONLY with BRAPI_TOKEN set) —
     https://brapi.dev/api/quote/^BVSP?token=…
     B3-native; the free tier answers 401 without a token, so the
     source rides the chain only when the env var exists.

No DB, no sync page, no freshness row — this is a LIVE source: the
engine fetches on demand under a lock, caches per key for
``_TTL_SECONDS`` (60s default — the home payload's own memoization
already bounds the cadence), and degrades PER KEY (a key the whole
chain misses rides the payload's ``missing`` list so its KPI card can
say so honestly instead of blanking the row).

Contract::

    quotes(["ibov", "sp500"]) ->
    {"status": "ok",                       # ok even with missing keys
     "quotes": [{"key": "ibov",
                 "label": "IBOV",
                 "currency": "BRL",        # "BRL" | "USD"
                 "value": 138432.15,       # the live price
                 "prev_close": 137100.0,
                 "variation_pct": 0.97,    # vs prev_close, signed
                 "source": "yahoo",        # yahoo | stooq | brapi
                 "as_of": "2026-12-04T14:32:00-03:00"}],
     "missing": ["sp500"]}                  # every source missed it
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from typing import Any

# ── the symbol catalog — one row per Painel key ─────────────────────────────

# as_of note: Yahoo's meta.regularMarketTime is an epoch (tz-aware below);
# Stooq carries date only (the day granularity disclosed per source).
SYMBOLS: dict[str, dict[str, Any]] = {
    "ibov":  {"label": "IBOV",      "currency": "BRL",
              "yahoo": "^BVSP",  "stooq": "^BVSP",  "brapi": "^BVSP"},
    "sp500": {"label": "S&P 500",  "currency": "USD",
              "yahoo": "^GSPC",  "stooq": "^spx"},
    "nasdaq": {"label": "NASDAQ",   "currency": "USD",
               "yahoo": "^IXIC",  "stooq": "^ndq"},
    "btc":   {"label": "Bitcoin",  "currency": "USD",
              "yahoo": "BTC-USD", "stooq": "btcusd"},
    "eth":   {"label": "Ethereum", "currency": "USD",
              "yahoo": "ETH-USD", "stooq": "ethusd"},
}

_TTL_SECONDS = 60.0
_TIMEOUT = 6.0
_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# ── the per-key TTL cache (one lock; the fetch itself runs OUTSIDE it) ──────

_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_lock = threading.Lock()


def _http_get(url: str) -> str:
    """One GET → body text (timeout + UA; raises to the caller)."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                               "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


# ── source 1: Yahoo Finance (chart endpoint, no key, BOTH hosts) ─────────────

def _yahoo(sym: str) -> dict[str, Any] | None:
    for host in ("query2", "query1"):
        url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/"
               + urllib.parse.quote(sym)
               + "?range=5d&interval=1d")
        try:
            data = json.loads(_http_get(url))
            meta = (data.get("chart", {}).get("result", [{}])[0]
                    .get("meta", {}))
            price = meta.get("regularMarketPrice")
            prev = meta.get("chartPreviousClose")
            if price is None:
                continue
            ts = meta.get("regularMarketTime")
            as_of = None
            if isinstance(ts, (int, float)) and ts > 0:
                as_of = (datetime.fromtimestamp(float(ts), tz=timezone.utc)
                         .astimezone(timezone(timedelta(hours=-3)))
                         .isoformat(timespec="minutes"))
            return {"value": float(price),
                    "prev_close": float(prev) if prev is not None else None,
                    "source": "yahoo", "as_of": as_of}
        except Exception:
            continue                # the next host gets its own chance
    return None


# ── source 2: Stooq (daily CSV, no key) ──────────────────────────────────────

def _stooq(sym: str) -> dict[str, Any] | None:
    d2 = date.today()
    d1 = d2 - timedelta(days=10)
    url = ("https://stooq.com/q/d/l/?s=" + urllib.parse.quote(sym)
           + f"&d1={d1.strftime('%Y%m%d')}&d2={d2.strftime('%Y%m%d')}&i=d")
    try:
        text = _http_get(url)
        lines = [ln for ln in text.strip().splitlines() if ln.strip()]
        # header "Date,Open,High,Low,Close,Volume" + rows; keep the closes
        closes: list[tuple[str, float]] = []
        for ln in lines[1:]:
            parts = ln.split(",")
            if len(parts) >= 5:
                try:
                    closes.append((parts[0], float(parts[4])))
                except ValueError:
                    continue
        if not closes:
            return None
        last_d, last = closes[-1]
        prev = closes[-2][1] if len(closes) >= 2 else None
        return {"value": last,
                "prev_close": prev,
                "source": "stooq",
                "as_of": f"{last_d} (fechamento diário)"}
    except Exception:
        return None


# ── source 3: brapi.dev (IBOV only; needs BRAPI_TOKEN) ──────────────────────

def _brapi(sym: str) -> dict[str, Any] | None:
    import os
    token = (os.environ.get("BRAPI_TOKEN") or "").strip()
    if not token:
        return None                # no token → the chain skips brapi
    url = ("https://brapi.dev/api/quote/"
           + urllib.parse.quote(sym)
           + "?token=" + urllib.parse.quote(token))
    try:
        data = json.loads(_http_get(url))
        row = (data.get("results") or [{}])[0]
        price = row.get("regularMarketPrice")
        if price is None:
            return None
        prev = row.get("previousClose")
        return {"value": float(price),
                "prev_close": float(prev) if prev is not None else None,
                "source": "brapi", "as_of": None}
    except Exception:
        return None


_CHAIN = (("yahoo", _yahoo), ("stooq", _stooq), ("brapi", _brapi))


def _fetch_one(key: str) -> dict[str, Any] | None:
    """The chain for ONE key — first source that answers wins."""
    spec = SYMBOLS.get(key)
    if not spec:
        return None
    for name, fn in _CHAIN:
        sym = spec.get(name)
        if not sym:
            continue                       # this source doesn't cover it
        hit = fn(sym)
        if hit:
            hit.setdefault("label", spec["label"])
            hit["key"] = key
            hit["currency"] = spec["currency"]
            v, p = hit.get("value"), hit.get("prev_close")
            hit["variation_pct"] = (
                (v / p - 1.0) * 100.0
                if v is not None and p not in (None, 0) else None)
            return hit
    return None


def quotes(keys: list[str], ttl: float | None = None) -> dict[str, Any]:
    """The live quotes for ``keys`` (TTL-cached per key; per-key degrade).

    Never raises: a fetch failure is the ``missing`` list, the same way
    a synced source's missing symbol rides its own degradation note.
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
            else:
                to_fetch.append(k)
    # The network runs OUTSIDE the lock (one slow Yahoo call must not
    # serialize every other key's cache read).
    for k in to_fetch:
        row = _fetch_one(k)
        if row:
            fresh[k] = row
            with _lock:
                _cache[k] = (time.monotonic(), row)
    out = [fresh[k] for k in wanted if k in fresh]
    missing = [k for k in wanted if k not in fresh]
    return {"status": "ok", "quotes": out, "missing": missing}
