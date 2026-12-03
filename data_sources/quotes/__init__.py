"""data_sources/quotes/__init__.py — the live-quotes domain manifest.

Auto-discovered by data_sources/dispatcher.py. [v2.0.18] A LIVE source,
not a synced one: no SQLite DB, no sync page, no freshness row — the
engine fetches on demand with a short in-process TTL cache (the
Painel's 📈 KPIs macro index cards read it every home payload build).

Coverage (the roadmap's "indices row" — the user's ask: "i want to add
those 3 to 📈 KPIs macro … also Bitcoin and Ethereun"): IBOV (^BVSP),
S&P 500 (^GSPC), NASDAQ (^IXIC), Bitcoin (BTC-USD) and Ethereum
(ETH-USD) — the REAL indices/crypto, not the ETF proxies BOVA11/
IVVB11 the 📊 ticker cards track.

The chain (the roadmap's own decision, as suggested): Yahoo Finance's
chart endpoint FIRST (free, no key, JSON, intraday-fresh), Stooq's CSV
second (no key), brapi.dev last (B3-native, IBOV only). Per-key
degradation (the house rule): a key every source misses renders its
card with the honest note, never blanks the row.
"""

from __future__ import annotations

from typing import Any

from data_sources.quotes.live import quotes as _quotes

MANIFEST = {
    "domain":          "quotes",
    "description":     (
        "LIVE quotes for the macro indices and crypto (IBOV, S&P 500, "
        "NASDAQ, Bitcoin, Ethereum) — Yahoo Finance first, Stooq CSV "
        "fallback, brapi.dev last (IBOV). No DB, no sync: fetched on "
        "demand with a short TTL cache."
    ),
    "has_sub_domains": False,
}


def route(sub_domain: str = "", mode: str = "", **kwargs: Any) -> Any:
    """Route data_source(domain="quotes", mode=...) calls.

    mode="quote" (default) — the live quotes for the requested keys
        (params: {"keys": ["ibov", "sp500", "nasdaq", "btc", "eth"]}).
    mode="status" — the symbol catalog + which keys the chain covers.
    """
    if sub_domain not in ("", "all", "live"):
        return {"ok": False,
                "error": f"sub_domain desconhecido: {sub_domain!r}"}
    mode = mode or "quote"
    if mode == "quote":
        keys = kwargs.get("keys") or []
        if isinstance(keys, str):
            keys = [k.strip() for k in keys.split(",") if k.strip()]
        return _quotes([str(k).strip().lower() for k in keys])
    if mode == "status":
        from data_sources.quotes.live import SYMBOLS
        return {"ok": True, "symbols": sorted(SYMBOLS.keys())}
    return {"ok": False,
            "error": f"modo desconhecido: {mode!r} (use 'quote' ou 'status')"}
