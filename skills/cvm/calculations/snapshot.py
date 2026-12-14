"""skills/cvm/calculations/snapshot.py — THE canonical market snapshot.

[v2.2.1.16] THE ONE SNAPSHOT (the roadmap's "One canonical valuation
snapshot"): ONE {price, price_source, price_date, shares, shares_date,
market_cap, enterprise_value} block per response, resolved HERE, consumed
by the company header card (skills/cvm/_shared_report/company_header.py +
webui identity_card.html — the session stamp "fechamento: dd/mm/aaaa"
rides the snapshot's price_date), the Valuation tab's manual ratios
(skills/cvm/valuation/modes/ratios.py — which used to carry its OWN
_get_price + market-cap/EV block) and — next round, see the report — the
metric registry's basis (compute_all_ratios' price/market-cap lane).

THE SHAPE (every consumer reads THIS block; missing pieces read None and
the surfaces render "—" — never a fabricated number):
  ticker           the resolved B3 ticker
  price            the last price on the two-tier read
  price_source     "b3_trades" | "cotahist" (the tier that answered)
  price_date       the price's OWN session date (ISO) — the session stamp
  price_date_br    dd/mm/aaaa ("" when undated)
  shares           the share count (FRE via the shares engine; the B3
                   company_info fallback rides the engine's own lanes)
  shares_date      the count's own basis date (the last FRE point; None
                   on the fallback — honest, "—")
  market_cap       price x shares — UPGRADED to the class-aware read
                   (on_n x preço(ON) + pn_n x preço(PN)) when both class
                   counts and both class prices are knowable and sum back
                   to the total; None for true units (the honest "no
                   units-outstanding resolver" guard the ratios mode
                   pinned since v2.1.5)
  market_cap_source "computed" | "none"
  enterprise_value market_cap + (divida_bruta - caixa) — ONLY when both
                   sides of the net-debt identity exist (never a silent
                   market_cap fallback)
  unit_ticker      the BDI-based unit verdict (bdi 2 + spec UNT*, the
                   suffix the conservative fallback)
  class_prices     {on: {price, date} | None, pn: {price, date} | None}
                   — each class's OWN last-trade date (never implying one
                   shared session: PETR3 and PETR4 can close on different
                   sessions); the page's own class reuses the MAIN price
                   (the two-tier read), the sibling reads its own last
                   price through the SAME chain (_class_close rides
                   fetchers._get_price — ONE price implementation)

THE PRICE TIERING absorbed here is fetchers.py's own chain
(skills/cvm/valuation/fetchers._get_price — b3 trades.db -> cotahist
daily close, the v2.4 two-tier): ONE implementation, lazily imported so
the module never creates an import cycle with the valuation skill.

Standalone module (skills layer — importable by every skills consumer);
all reads are lazy + graceful: a missing DB degrades its own field to
None, never raises through the caller.
"""
from __future__ import annotations

from typing import Any


def _fmt_date_br(iso: str | None) -> str:
    """ISO YYYY-MM-DD -> dd/mm/aaaa ("" when missing/unparseable)."""
    s = str(iso or "")[:10]
    if len(s) != 10 or s < "1000":
        return ""
    return f"{s[8:10]}/{s[5:7]}/{s[0:4]}"


def _root_and_page_class(tk: str) -> tuple[str | None, str | None]:
    """(the stem, the page ticker's own class) — PETR4 -> ("PETR", "pn");
    PETR3 -> ("PETR", "on"); TAEE11 -> ("TAEE", None) (a unit has no
    class of its own); anything unshaped -> (None, None)."""
    if not tk or len(tk) < 5 or not tk[-1:].isdigit():
        return None, None
    if tk[-2:] == "11":
        return tk[:-2], None
    d = tk[-1]
    if d == "3":
        return tk[:-1], "on"
    if d in "45678":
        return tk[:-1], "pn"
    return None, None


def _class_close(ticker: str) -> dict | None:
    """The class sibling's OWN last price from the SAME two-tier chain
    the main price rides (fetchers._get_price — b3 trades -> cotahist,
    lazily imported so the module never cycles with the valuation
    skill) — {price, date}: the sibling's OWN session, never the main
    session's. [v2.2.1.16] ONE price implementation: the sibling lane
    reading its own raw cotahist close could disagree with the tier
    that answered the page's price (a b3-trades tier on one lane, a
    cotahist close on the other); riding the SAME chain keeps the
    disclosure honest — the same tiering, the sibling's own date."""
    try:
        from skills.cvm.valuation.fetchers import _get_price
        pd = _get_price(ticker)
        if pd.get("status") == "ok" and pd.get("last_price"):
            return {"price": float(pd["last_price"]),
                    "date": str(pd.get("date") or "")[:10] or None}
    except Exception:
        pass
    return None


def resolve_snapshot(ticker: str) -> dict[str, Any]:
    """THE ONE market snapshot for `ticker` (see the module docstring).

    Every field is best-effort: missing pieces read None and consumers
    render "—". Never raises through the caller.
    """
    tk = (ticker or "").strip().upper()
    out: dict[str, Any] = {
        "ticker": tk,
        "price": None, "price_source": None, "price_date": None,
        "price_date_br": "",
        "shares": None, "shares_date": None,
        "market_cap": None, "market_cap_source": "none",
        "enterprise_value": None,
        "unit_ticker": bool(tk.endswith("11")),
        "class_prices": {"on": None, "pn": None},
    }
    if not tk:
        return out

    from datetime import date as _d
    today = _d.today().isoformat()

    # ── 1. the price: the two-tier read (b3_trades -> cotahist) ──────────
    # [v2.2.1.16] the tiering is ABSORBED from the valuation fetchers
    # (fetchers._get_price — the ONE implementation; lazy import so this
    # skills module never cycles with the valuation skill).
    try:
        from skills.cvm.valuation.fetchers import _get_price
        pd = _get_price(tk)
        if pd.get("status") == "ok" and pd.get("last_price"):
            out["price"] = float(pd["last_price"])
            out["price_date"] = str(pd.get("date") or "")[:10] or None
            out["price_source"] = pd.get("source") or "b3_trades"
            out["price_date_br"] = _fmt_date_br(out["price_date"])
    except Exception:
        pass

    # ── 2. the unit verdict (the BDI classification, suffix fallback) ────
    try:
        from data_sources.b3.cotahist.query_engine import instrument_class
        ic = instrument_class(tk)
        if ic.get("bdi") is not None:
            out["unit_ticker"] = bool(ic.get("is_unit"))
    except Exception:
        pass

    # ── 3. shares + the count's own basis date ─────────────────────────────
    try:
        from skills.cvm.calculations.engines.shares import (
            shares_at, shares_periods,
        )
        periods = shares_periods(tk)
        if periods:
            last = periods[-1]
            if last.get("shares"):
                out["shares"] = last["shares"]
                out["shares_date"] = str(last.get("date") or "")[:10] or None
        else:
            sh = shares_at(tk, today)
            if sh and sh > 0:
                # the B3 company_info fallback has no date of its own —
                # shares_date stays None (the honest "—").
                out["shares"] = sh
    except Exception:
        pass

    # ── 4. the class prices (each class's OWN last-trade date) ────────────
    # [v2.2.1.16] THE LANE RULE: the page's OWN class reuses the MAIN price
    # (the two-tier read the block carries); the SIBLING class reads its
    # OWN last price through the same chain (_class_close — its own
    # session date, never implying one shared session). An ON page (…3)
    # rides the on lane + the …4 sibling; every OTHER shape (…4-…8 PN
    # pages and the …11 UNITS) rides the pn lane + the …3 sibling — a
    # unit certificate is the page's own quote riding the pn lane (the
    # …11 bundle is the PN-composite quote; its composing ON sibling
    # rides next to it), so the disclosure never implies the unit's
    # price IS a class price of the main session.
    root, page_class = _root_and_page_class(tk)
    if root and len(root) >= 4:
        main_lane = ({"price": out["price"], "date": out["price_date"]}
                     if out["price"] else None)
        if page_class == "on":
            out["class_prices"]["on"] = main_lane
            out["class_prices"]["pn"] = _class_close(root + "4")
        else:
            out["class_prices"]["pn"] = main_lane
            out["class_prices"]["on"] = _class_close(root + "3")

    # ── 5. market cap (price x shares, class-aware upgrade) ─────────────
    price = out["price"]
    shares = out["shares"]
    if out["unit_ticker"]:
        # [v2.1.5] deepseek VF-4 — the honest unit guard: FRE's count is
        # issuer-wide (ON+PN), so unit price x total_shares overstates the
        # cap ~3-5x. No units-outstanding resolver exists: None (source
        # "none") — P/L, P/VPA and EV stay None rather than fabricated.
        out["market_cap"] = None
        out["market_cap_source"] = "none"
    elif price and shares and shares > 0:
        cap = price * shares
        # [v2.2.1.4 -> v2.2.1.16] THE CLASS-AWARE UPGRADE (the identity
        # card's own math, now derived from THIS snapshot's class prices):
        # on_n x preço(ON) + pn_n x preço(PN) — a dual-class issuer whose
        # other class trades at a different price (PETR4's PN price over
        # the ON+PN total misses the ON premium). Fail-open everywhere:
        # any miss keeps the total x page price read above.
        try:
            from skills.cvm.calculations.engines.shares import shares_at
            on_n = shares_at(tk, today, share_class="on") or 0
            pn_n = shares_at(tk, today, share_class="pn") or 0
            on_p = out["class_prices"]["on"]
            pn_p = out["class_prices"]["pn"]
            if (on_n > 0 and pn_n > 0 and on_p and pn_p
                    and on_p.get("price") and pn_p.get("price")
                    and abs(on_n + pn_n - shares)
                    <= max(1, shares * 0.01)):
                cap = (on_n * float(on_p["price"])
                       + pn_n * float(pn_p["price"]))
        except Exception:
            pass
        out["market_cap"] = cap
        out["market_cap_source"] = "computed"

    # ── 6. enterprise value (only with BOTH net-debt sides) ──────────────
    if out["market_cap"] is not None:
        try:
            from skills.cvm.calculations.engines.bpp.debt import debt_at
            from skills.cvm.calculations.engines.bpa.cash import cash_at
            debt = debt_at(tk, today)
            cash = cash_at(tk, today)
            if debt is not None and cash is not None:
                out["enterprise_value"] = out["market_cap"] + (debt - cash)
        except Exception:
            pass

    return out
