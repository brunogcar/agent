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
    # [v2.1.15] THE FX PAIR KEYS (the user's ask: "USD/BRL (ptax) real
    # time like the other KPIs and EUR/BRL as well") — the macro KPI
    # row reads these LIVE first (Yahoo USDBRL=X / EURBRL=X carry the
    # intraday commercial rate) and falls back to the SGS ptax close
    # (home.py's own branch), so a dead chain degrades to the daily
    # ptax instead of "—". NOT a member of the Painel's _LIVE_KEYS —
    # the KPI branch renders them itself (4 decimals + the ptax
    # fallback) instead of the generic live-card path.
    "usd_brl": {"label": "USD/BRL", "currency": "BRL", "decimals": 4,
                "unit": "",
                "yahoo": "USDBRL=X", "tv": "FX:USDBRL", "stooq": "usdbrl"},
    "eur_brl": {"label": "EUR/BRL", "currency": "BRL", "decimals": 4,
                "unit": "",
                "yahoo": "EURBRL=X", "tv": "FX:EURBRL", "stooq": "eurb"},
    # [v2.2.1.18] THE 🌎 CÂBIO MAJORS (the user's ask: "lets add to 🌎
    # Câmbio: EUR/USD CAD/USD GBP/USD JPY/USD CNY/USD") — the FX major
    # pairs, USD-quoted (Yahoo's =X pair family; TradingView's FX:
    # namespace; Stooq's concatenation). unit "" (a plain FX rate
    # 1,0468, 4 decimals — the usd_brl/eur_brl twins' own convention).
    "eur_usd": {"label": "EUR/USD", "currency": "USD", "decimals": 4,
                "unit": "",
                "yahoo": "EURUSD=X", "tv": "FX:EURUSD", "stooq": "eurusd"},
    "cad_usd": {"label": "CAD/USD", "currency": "USD", "decimals": 4,
                "unit": "",
                "yahoo": "CADUSD=X", "tv": "FX:CADUSD", "stooq": "cadusd"},
    "gbp_usd": {"label": "GBP/USD", "currency": "USD", "decimals": 4,
                "unit": "",
                "yahoo": "GBPUSD=X", "tv": "FX:GBPUSD", "stooq": "gbpusd"},
    "jpy_usd": {"label": "JPY/USD", "currency": "USD", "decimals": 4,
                "unit": "",
                "yahoo": "JPYUSD=X", "tv": "FX:JPYUSD", "stooq": "jpyusd"},
    "cny_usd": {"label": "CNY/USD", "currency": "USD", "decimals": 4,
                "unit": "",
                "yahoo": "CNYUSD=X", "tv": "FX:CNYUSD", "stooq": "cnyusd"},
    # [v2.2.1.18] THE 🪙 CRIPTO EXTENSION (the user's ask: "lets add to
    # 🪙 Cripto: ADAUSDT SOLUSDT") — the Binance USDT pair twins of
    # btc/eth's own row shape (yahoo pair, tv scanner symbol, the
    # Binance 24h ticker itself, stooq's concat).
    "ada":    {"label": "Cardano", "currency": "USD", "decimals": 4,
               "unit": "usd",
               "yahoo": "ADA-USD", "tv": "BINANCE:ADAUSDT",
               "binance": "ADAUSDT", "stooq": "adausd"},
    "sol":    {"label": "Solana", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "SOL-USD", "tv": "BINANCE:SOLUSDT",
               "binance": "SOLUSDT", "stooq": "solusd"},
    # [v2.2.1.18] THE 🛢️ COMMODITIES EXTENSION (the user's ask: "minério
    # de ferro, soja, milho, café, celulose"). Soja/milho/café: the
    # CBOT/ICE futures (ZS=F/ZC=F/KC=F — the same shape Brent's BZ=F
    # owns; Stooq's futures family .f suffixes). Minério de ferro: no
    # clean Yahoo symbol exists (62% Fe is the Singapore TSI swap —
    # OTC); TradingView's TVC:IRON_ORE spot is the honest primary.
    # Celulose: the NBSK pulp swaps are OTC (no liquid public future);
    # TradingView's TVC:WOOD (the wood family) is the proxy, labeled
    # honestly "madeira" so the read never claims to be the pulp swap.
    "iron":   {"label": "Minério de ferro", "currency": "USD",
               "decimals": 2, "unit": "usd",
               "tv": "TVC:IRON_ORE"},
    "soy":    {"label": "Soja", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "ZS=F", "tv": "CBOT:ZS1!",
               "stooq": "zs.f"},
    "corn":   {"label": "Milho", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "ZC=F", "tv": "CBOT:ZC1!",
               "stooq": "zc.f"},
    "coffee": {"label": "Café", "currency": "USD", "decimals": 2,
               "unit": "usd",
               "yahoo": "KC=F", "tv": "ICEUS:KC1!",
               "stooq": "kc.f"},
    "pulp":   {"label": "Celulose (madeira)", "currency": "USD",
               "decimals": 2, "unit": "usd",
               "tv": "TVC:WOOD"},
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


def _publish(k: str, res: tuple, ttl: float) -> None:
    """[v2.2.2.1] The cache-publication decision, module-level and
    BEHAVIORALLY testable (openai's coverage note on the .2.0 round:
    the straggler fences lived inside a closure in quotes() where the
    source-text assertions were the only pin — "do not prove the race
    is handled").

    [v2.2.2.0] openai M2 (on the .18 round) — the publication is
    TWO-SIDED now, so a successful fallback can never coexist with
    its own stale negative stamp: iron/pulp (and any key whose Yahoo
    phase misses while TradingView answers) used to leave ``_neg[k]``
    stamped beside the fresh ``_cache[k]`` row — the positive TTL
    (60s) expired first, the negative TTL (120s) was still fresh, and
    quotes() skipped the fetch to report the key MISSING for the gap
    even though its fallback source answers. A row now RETIRES the
    negative stamp; and the late-failure half of the same race is
    fenced too — a straggler Yahoo failure landing AFTER a successful
    TV fallback must not poison a fresh positive entry (the chain
    already produced a row after that failure — the phases are
    best-effort sources, not a verdict)."""
    row, diag = res
    with _lock:
        if row:
            _cache[k] = (time.monotonic(), row)
            _neg.pop(k, None)
        else:
            hit = _cache.get(k)
            if hit and time.monotonic() - hit[0] < ttl:
                return    # a fresh row already won this key's chain
            _neg[k] = (time.monotonic(), "; ".join(diag) or "sem fonte")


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
        # [v2.2.0.13] openai (the v2.2.0.11 review, the warning-hygiene
        # sweep) — the response is an explicit CONTEXT MANAGER now (the
        # bare ``urlopen(req).read()`` leaked the socket on every call —
        # a ResourceWarning under -W error and a FD held per fetch).
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as _tv_resp:
            data = json.loads(
                _tv_resp.read().decode("utf-8", errors="replace"))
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
        """Cache the row (or the miss) whatever the caller collected —
        the module-level ``_publish`` decision (see its docstring for
        the two-sided contract), with this call's own TTL."""
        _publish(k, res, ttl)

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


# ── [v2.1.15] B3 STOCK QUOTES — the carteira's own live overlay ──────────────
# The user's ask: "i want to implement real time to carteira > contas as
# well" — the positions/account cards read cotahist (EOD, whatever the
# last sync caught); this overlay serves the INTRADAY price per held
# ticker from the same free chain (Yahoo .SA first, TradingView's
# BMFBOVESPA scanner second). The rows are quotes_for()-SHAPED (the
# portfolio's quote-map merge is drop-in) with two extra keys: ``live``
# (True — the caller knows the read is intraday) and ``refdate`` (the
# last TRADE's own date — honest on weekends/closed sessions, so the
# stale-quote flag never fires on a live read).

_B3_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_B3_NEG: dict[str, tuple[float, str]] = {}
_B3_TTL = 60.0
_B3_NEG_TTL = 120.0
# [v2.1.15.1] the cap was a silent truncation all along (deepseek 2 +
# mistral F1 + claude 6): a 41st held ticker never entered the walk
# and never rode ``missing`` either — "no quote" was indistinguishable
# from "never asked". It is a CHUNK size now: the whole book walks
# (the Yahoo futures in chunks of this size, the TradingView batch in
# chunked POSTs), all inside the same 15s whole-call budget.
_B3_MAX = 40


def _yahoo_b3(tk: str) -> tuple[dict[str, Any] | None, str | None]:
    """One B3 ticker's LIVE read on the shared Yahoo session.

    range=1d — meta carries the session's own high/low (the ⭐ table's
    Mín/Máx (dia) columns stay the LIVE session's, not yesterday's)
    and chartPreviousClose IS the previous session close (the honest
    prev for an intraday read; the 5d-window caveat in _yahoo's own
    docstring does not apply on a 1-day window).
    """
    op = _yahoo_opener()
    last_err: str | None = None
    for attempt in range(2):
        for host in ("query1", "query2"):
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                   f"{tk}.SA?range=1d&interval=1d")
            try:
                data = json.loads(op.open(url, timeout=_TIMEOUT)
                                  .read().decode("utf-8", errors="replace"))
                res = (data.get("chart", {}).get("result") or [{}])[0]
                meta = res.get("meta", {})
                price = meta.get("regularMarketPrice")
                if price is None:
                    last_err = "sem regularMarketPrice"
                    continue
                prev = meta.get("chartPreviousClose")
                ts = meta.get("regularMarketTime")
                refdate = ""
                as_of = None
                if isinstance(ts, (int, float)) and ts > 0:
                    _dt = datetime.fromtimestamp(
                        float(ts), tz=timezone(timedelta(hours=-3)))
                    refdate = _dt.date().isoformat()
                    as_of = _dt.isoformat(timespec="minutes")
                opens = ((res.get("indicators", {}).get("quote")
                          or [{}])[0].get("open") or [])
                return ({"ticker": tk,
                         "close": float(price),
                         "prev_close": (float(prev)
                                        if prev not in (None, 0) else None),
                         "day_high": (float(meta["regularMarketDayHigh"])
                                      if meta.get("regularMarketDayHigh")
                                      else None),
                         "day_low": (float(meta["regularMarketDayLow"])
                                     if meta.get("regularMarketDayLow")
                                     else None),
                         "open": (float(opens[0])
                                  if opens and opens[0] else None),
                         "refdate": refdate,
                         "live": True,
                         "source": "yahoo", "as_of": as_of}, None)
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code == 429 and attempt == 0:
                    op = _yahoo_opener(refresh=True)
                    break
            except Exception as e:
                last_err = type(e).__name__
    return None, last_err


def b3_quotes(tickers: list[str], ttl: float | None = None,
              deadline: float | None = None) -> dict:
    """LIVE quotes for B3 tickers — quotes_for()'s own row shape.

    Chain: Yahoo ``{TK}.SA`` (parallel, cookie-bootstrapped) → the
    TradingView scanner batch (``BMFBOVESPA:{TK}`` — one POST for every
    Yahoo miss; close + change only, so high/low/open degrade to None
    and the caller keeps the base row's own). 60s positive / 120s
    negative per-ticker caches, the same 15s whole-call budget and
    never-raises contract as quotes().

    [v2.1.15.3] ``deadline`` — an optional SHORTER whole-call budget
    (the Painel's overlay walk uses one: the EOD snapshot answers
    underneath, so a bounded 8s wait beats a stalled 15s paint).
    [v2.1.15.3] F1+F5 (openai/mistral) — a CANCELLED future is not a
    provider failure (``cancel_futures`` drops the never-started queue
    tail; it never negative-caches), and Yahoo's chunk waits are
    capped to leave TradingView its own slice of the budget.
    [v2.1.15.4] F1 — the reserve is capped at half the budget and the
    Yahoo gate is a 0.25s floor, so BOTH providers get a real window on
    a short-budget call (v2.1.15.3's flat 5s reserve let the 8s Painel
    walk start ZERO Yahoo chunks — TV-only, silently).
    """
    wanted: list[str] = []
    seen: set[str] = set()
    for t in tickers or []:
        tk = str(t or "").strip().upper()
        if tk and tk not in seen:
            seen.add(tk)
            wanted.append(tk)
    if not wanted:
        return {"status": "ok", "symbols": [], "missing": []}
    ttl = _B3_TTL if ttl is None else max(0.0, float(ttl))

    now = time.monotonic()
    fresh: dict[str, dict[str, Any]] = {}
    to_fetch: list[str] = []
    with _lock:
        for tk in wanted:
            hit = _B3_CACHE.get(tk)
            if hit and now - hit[0] < ttl:
                fresh[tk] = hit[1]
                continue
            neg = _B3_NEG.get(tk)
            if neg and now - neg[0] < _B3_NEG_TTL:
                continue
            to_fetch.append(tk)
    if to_fetch:
        t0 = time.monotonic()

        def _b3_done(tk: str, res: tuple) -> None:
            row, diag = res
            with _lock:
                if row:
                    # [v2.1.15.1] deepseek 7: variation_pct rides the
                    # CACHED row too (the returned copy used to carry
                    # a field the cache never did — a future reader of
                    # the cache got a row missing what the docstring
                    # promises).
                    v, p = row.get("close"), row.get("prev_close")
                    row = dict(row)
                    row["variation_pct"] = (
                        (v / p - 1.0) * 100.0
                        if v is not None and p not in (None, 0) else None)
                    _B3_CACHE[tk] = (time.monotonic(), row)
                    # [v2.1.15.3] F1 (openai F1/mistral F1) — a SUCCESS
                    # also clears the ticker's negative-cache entry: the
                    # old flow left a stale _B3_NEG alive under the
                    # 60s positive row, and once THAT expired the
                    # 120s-old "failed" verdict silently suppressed
                    # the next refreshes of a name that IS answering.
                    _B3_NEG.pop(tk, None)
                else:
                    _B3_NEG[tk] = (time.monotonic(),
                                   "; ".join(diag) or "sem fonte")

        def _b3_yahoo(tk: str) -> tuple[dict[str, Any] | None, list[str]]:
            row, err = _yahoo_b3(tk)
            if row:
                return row, []
            return None, [f"yahoo failed: {err}"] if err else []

        # [v2.1.15.1] F6 (openai P1 + deepseek 1 + claude 5): the
        # timeout branch used to drop the stragglers on the floor — a
        # slow Yahoo answer that landed after the 15s budget never
        # passed through _b3_done, so the next 60s refresh re-paid the
        # same slow fetch. Every future now carries the done callback
        # (the quotes() chain's own _parallel discipline): a straggler
        # that lands publishes itself into the cache in the background.
        # [v2.1.15.3] F1 (openai F1/mistral F1) — a CANCELLED future is
        # NOT a provider failure: ``cancel_futures=True`` drops the
        # queued-never-started tail, and that tail must stay eligible
        # for the next refresh (the old branch wrote a 120s _B3_NEG
        # entry for a ticker Yahoo was never asked about, plus a false
        # failure line in the log). Only a real result publishes — the
        # exact semantics the intraday twin already had.
        def _straggler(fut, _tk: str) -> None:
            try:
                if fut.cancelled() or fut.exception() is not None:
                    return
                _b3_done(_tk, fut.result())
            except Exception:                     # noqa: BLE001
                pass

        ex = ThreadPoolExecutor(max_workers=_MAX_WORKERS)
        futs: dict[Any, str] = {}
        # [v2.1.15.3] F5 (openai P2) — RESERVE TradingView's slice: the
        # whole-call budget minus one TV POST (_TIMEOUT + margin). The
        # Yahoo chunk waits are capped to THAT reserve-adjusted budget,
        # so a slow Yahoo chunk can no longer consume the entire
        # deadline and starve the fallback (the chain degenerating into
        # Yahoo-only exactly when the fallback mattered most).
        # [v2.1.15.4] F1 (openai F1 + deepseek 1 + mistral F1 — all
        # three, mistral PROVED it by direct execution) — the v2.1.15.3
        # arithmetic NEVER let Yahoo start on the Painel's 8s budget:
        # tv_reserve was a flat 5s, so yahoo_left = 8 − 5 = 3 ≤ _TIMEOUT
        # (4s) and the chunk loop broke BEFORE submitting a single Yahoo
        # future — the walk was silently TradingView-only. Two changes:
        # (a) the reserve is capped at HALF the budget (a short call
        # splits its window evenly instead of handing the fallback a
        # fixed 5s majority), and (b) the break gate is a small floor,
        # not a full _TIMEOUT — a chunk's waits are already capped to
        # yahoo_left, so submitting while any useful window remains
        # never eats the TV reserve (the wait stops AT it), and the
        # futures that outlive the window ride the straggler callback
        # into the cache for the next refresh. Yahoo gets its shot on
        # EVERY budget again.
        budget = _DEADLINE if deadline is None else max(float(deadline),
                                                       2 * _TIMEOUT)
        tv_reserve = min(_TIMEOUT + 1.0, budget / 2.0)
        try:
            # [v2.1.15.2] F2 (openai P2) — BOUNDED CHUNK EXECUTION: each
            # Yahoo chunk submits, waits its slice of the SHARED deadline,
            # then the next — a 200-ticker book no longer queues every
            # chunk's futures BEFORE the first wait (the old loop submitted
            # the whole universe at once; only _MAX_WORKERS ran, the rest
            # piled in the executor queue and kept firing network calls
            # AFTER the response returned). The deadline bounds the WHOLE
            # walk; a chunk that doesn't fit the remaining budget is never
            # submitted — its tickers fall to the TV fallback / missing.
            for i in range(0, len(to_fetch), _B3_MAX):
                chunk = to_fetch[i:i + _B3_MAX]
                # Yahoo's own remaining budget — the FULL deadline minus
                # the TV reserve (the fallback keeps its window).
                # [v2.1.15.4] F1 — the gate is a 0.25s FLOOR, not a
                # whole _TIMEOUT: the chunk's wait is capped to
                # min(remaining, yahoo_left) below, so the reserve is
                # structurally protected and Yahoo may START whenever
                # any useful window is left (see the F1 note above).
                yahoo_left = (budget - tv_reserve
                              - (time.monotonic() - t0))
                remaining = budget - (time.monotonic() - t0)
                if yahoo_left <= 0.25:
                    break            # budget spent — TradingView gets the rest
                for tk in chunk:
                    futs[ex.submit(_b3_yahoo, tk)] = tk
                chunk_set = set(chunk)
                try:
                    for fut in as_completed(
                            [f for f, t in futs.items() if t in chunk_set],
                            timeout=min(max(remaining, 0.001),
                                        max(yahoo_left, 0.001))):
                        tk = futs[fut]
                        try:
                            res = fut.result()
                        except Exception as e:      # noqa: BLE001
                            res = (None, [f"worker error: {type(e).__name__}"])
                        if res[0]:
                            fresh[tk] = res[0]
                        _b3_done(tk, res)
                except TimeoutError:
                    break          # the chunk's slow tail → stragglers below
            # [v2.1.15.2] EVERY unserved future gets the straggler
            # callback (the v2.1.15.1 fix only attached them in the
            # TimeoutError branch — a chunk that broke on the budget
            # guard left its in-flight futures with no callback, so a
            # late Yahoo answer never cached). Installed unconditionally
            # now: a straggler that lands publishes itself into the cache
            # in the background regardless of which branch ended the walk.
            for fut, tk in futs.items():
                if tk not in fresh:
                    fut.add_done_callback(
                        lambda f, _tk=tk: _straggler(f, _tk))
        finally:
            # [v2.1.15.2] mistral F5 — cancel the QUEUED tail (futures
            # that never started) instead of letting them fire network
            # calls in the background after the response returned.
            # cancel_futures is 3.9+; a defensive fallback covers older
            # runtimes (the sandbox is 3.11, but the code travels).
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:          # pragma: no cover — <3.9
                ex.shutdown(wait=False)

        # ── the TradingView batch — chunked POSTs for the Yahoo misses
        # ([v2.1.15.1] the whole book walks — never a silent tail cut;
        # [v2.1.15.3] F5: the reserve above GUARANTEES this window;
        # [v2.1.15.4] F1 — the gate is 1.5s, not a whole _TIMEOUT: a
        # TV scanner POST answers in ~1s, so requiring a full 4s left
        # could skip the fallback entirely on a short budget whose
        # Yahoo window was used to the last tick — the inverse
        # starvation. Starting a POST with ≥1.5s left keeps the
        # fallback's own shot on EVERY budget; a rare slow POST may
        # overshoot the SOFT budget, once per memo cycle.)
        tv_need = [tk for tk in to_fetch if tk not in fresh]
        while tv_need and budget - (time.monotonic() - t0) > 1.5:
            chunk, tv_need = tv_need[:_B3_MAX], tv_need[_B3_MAX:]
            tv_syms = [f"BMFBOVESPA:{tk}" for tk in chunk]
            tv_rows, tv_err = _tradingview_batch(tv_syms)
            if tv_err:
                _log(f"tradingview B3 failed ({len(tv_syms)} tickers): "
                     f"{tv_err}")
            for tk in chunk:
                hit = (tv_rows.get(f"BMFBOVESPA:{tk}")
                       if not tv_err else None)
                if hit:
                    # [v2.1.15.1] refdate None (mistral F3): "" is not
                    # None — the portfolio merge would WIPE the base
                    # row's synced refdate ("" reads back as falsy) and
                    # the price-alert table lost its legit quote date.
                    # None means "this fallback doesn't own the key" —
                    # the merge keeps the base row's own value.
                    row = {"ticker": tk,
                           "close": hit.get("value"),
                           "prev_close": hit.get("prev_close"),
                           "day_high": None, "day_low": None,
                           "open": None, "refdate": None, "live": True,
                           "source": "tradingview",
                           "as_of": hit.get("as_of")}
                    fresh[tk] = row
                    _b3_done(tk, (row, []))
        for tk in to_fetch:
            if tk not in fresh:
                why = (_B3_NEG.get(tk, (0, "nenhuma fonte respondeu"))[1]
                       if tk in _B3_NEG else "nenhuma fonte respondeu")
                _log(f"{tk} (B3) — todas as fontes falharam (failed): {why}")

    def _var(row: dict[str, Any]) -> dict[str, Any]:
        v, p = row.get("close"), row.get("prev_close")
        row["variation_pct"] = (
            (v / p - 1.0) * 100.0
            if v is not None and p not in (None, 0) else None)
        return row

    out = [_var(dict(fresh[tk])) for tk in wanted if tk in fresh]
    missing = [tk for tk in wanted if tk not in fresh]
    return {"status": "ok", "symbols": out, "missing": missing}


# ── [v2.1.15] INTRADAY SERIES — the 📅 Diário chart's own fetch ────────────
# The user's ask: "now that we get LIVE quotes for carteira we can set a
# chart to follow how carteira evolves intra day and by patrimonio we
# can calculate and compare with IBOV and SP500". One Yahoo chart call
# per symbol (range=1d, 15-minute bars) — the symbols are FULL Yahoo
# tickers ("PETR4.SA", "^BVSP", "^GSPC"); the caller (portfolio_perf.
# intraday_report) samples the qty×close grid and the index twins.

_INTRADAY_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_INTRADAY_TTL = 60.0


def intraday_series(symbols: list[str], interval: str = "15m") -> dict:
    """Today's intraday close series per Yahoo symbol (never raises).

    Returns::

        {"status": "ok",
         "series": {"PETR4.SA": {"date": "2026-12-08",
                                  "prev_close": 41.78,
                                  "times": ["10:00", …],   # BRT HH:MM
                                  "closes": [41.85, …]},
                    "^BVSP": {…}},
         "missing": ["HGLG11.SA"]}      # the honest misses

    60s per-symbol cache (the pane's own auto-refresh cadence); a
    market-closed day still answers the LAST session's bars (Yahoo
    serves range=1d as the last trading day) — the caller names the
    session date from the payload's own ``date``.
    """
    wanted: list[str] = []
    seen: set[str] = set()
    for s in symbols or []:
        sym = str(s or "").strip()
        if sym and sym not in seen:
            seen.add(sym)
            wanted.append(sym)
    if not wanted:
        return {"status": "ok", "series": {}, "missing": []}
    interval = interval if interval in ("1m", "5m", "15m", "30m",
                                         "60m", "1h") else "15m"

    def _fetch(sym: str) -> tuple[dict[str, Any] | None, str | None]:
        op = _yahoo_opener()
        for host in ("query1", "query2"):
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/"
                   + urllib.parse.quote(sym)
                   + f"?range=1d&interval={interval}")
            try:
                data = json.loads(op.open(url, timeout=_TIMEOUT)
                                  .read().decode("utf-8", errors="replace"))
                res = (data.get("chart", {}).get("result") or [{}])[0]
                meta = res.get("meta", {})
                stamps = res.get("timestamp") or []
                closes = (((res.get("indicators", {}).get("quote")
                            or [{}])[0].get("close")) or [])
                if not stamps or not closes:
                    return None, "sem barras intraday"
                times: list[str] = []
                vals: list[float] = []
                for ts, c in zip(stamps, closes):
                    if c is None:
                        continue
                    _dt = datetime.fromtimestamp(
                        float(ts), tz=timezone(timedelta(hours=-3)))
                    times.append(_dt.strftime("%H:%M"))
                    vals.append(float(c))
                if not vals:
                    return None, "barras nulas"
                d = meta.get("regularMarketTime")
                refdate = ""
                if isinstance(d, (int, float)) and d > 0:
                    refdate = datetime.fromtimestamp(
                        float(d), tz=timezone(timedelta(hours=-3))
                    ).date().isoformat()
                prev = meta.get("chartPreviousClose")
                return ({"date": refdate,
                         "prev_close": (float(prev)
                                        if prev not in (None, 0) else None),
                         "times": times, "closes": vals}, None)
            except Exception as e:
                last = f"{type(e).__name__}: {e}"[:80]
        return None, last

    now = time.monotonic()
    out: dict[str, dict[str, Any]] = {}
    to_fetch: list[str] = []
    with _lock:
        for sym in wanted:
            hit = _INTRADAY_CACHE.get(sym)
            if hit and now - hit[0] < _INTRADAY_TTL:
                out[sym] = hit[1]
            else:
                to_fetch.append(sym)
    if to_fetch:
        t0 = time.monotonic()

        def _intraday_straggler(fut, _sym: str) -> None:
            # [v2.1.15.2] F2 (mistral P2) — mirror b3_quotes' done-callback
            # discipline: a slow Yahoo chart answer that lands AFTER the
            # 15s budget publishes itself into _INTRADAY_CACHE in the
            # background, so the next 60s auto-refresh doesn't re-pay the
            # same slow fetch (the exact loop the v2.1.15.1 fix closed for
            # b3_quotes but left open here — the bare ``except: pass``
            # dropped every straggler on the floor).
            try:
                if fut.cancelled() or fut.exception() is not None:
                    return
                row, _err = fut.result()
                if row:
                    with _lock:
                        _INTRADAY_CACHE[_sym] = (time.monotonic(), row)
            except Exception:                # noqa: BLE001
                pass

        ex = ThreadPoolExecutor(max_workers=_MAX_WORKERS)
        futs: dict[Any, str] = {}
        try:
            futs = {ex.submit(_fetch, sym): sym for sym in to_fetch}
            budget = _DEADLINE - (time.monotonic() - t0)
            for fut in as_completed(futs, timeout=max(budget, 0.001)):
                sym = futs[fut]
                try:
                    row, _err = fut.result()
                except Exception:                # noqa: BLE001
                    row = None
                if row:
                    out[sym] = row
                    with _lock:
                        _INTRADAY_CACHE[sym] = (time.monotonic(), row)
        except TimeoutError:
            # [v2.1.15.2] stragglers cache in the background via their
            # callback — a slow ^GSPC fetch no longer re-pays every 60s.
            for fut, sym in futs.items():
                if sym not in out:
                    fut.add_done_callback(
                        lambda f, _sym=sym: _intraday_straggler(f, _sym))
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:          # pragma: no cover — <3.9
                ex.shutdown(wait=False)
    missing = [sym for sym in wanted if sym not in out]
    if missing:
        _log("intraday: sem série para " + ", ".join(missing))
    return {"status": "ok", "series": out, "missing": missing}
