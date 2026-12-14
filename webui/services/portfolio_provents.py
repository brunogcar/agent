"""webui/services/portfolio_provents.py — proventos per position /
yield-on-cost + the position-detail PM ladder.

[v1.22.3] Roadmap 2 ("the data is two joins away") + the roadmap-7
position-detail drawer. The Carteira txs × dividends.db events join:

  ENTITLEMENT (the join key): the B3 "data com" (last_date_prior) is
  the LAST session a buyer still carries the right — so the entitled
  quantity of an event is the position AFTER every tx dated ≤ data com
  (buys on the cum-date receive, sells on it don't; corporate actions
  re-base the quantity before the day's trades — the engine's own
  corp-first order). The per-(account, ticker) ladder
  (PortfolioService._ticker_ladder — the ENGINE, same file as the PM
  math, never a forked numeric) carries the running qty each step; a
  bisect over its rows answers "what did this account hold at date D".

  YIELD ON COST: Σ(rate × entitled qty) over the events ÷ the CURRENT
  cost basis (qty × PM) of the position — the number a buy-and-hold
  investor reads as "how much of my cost the company already paid me
  back". Closed positions keep their received total (yield shows "—":
  there is no current cost to divide by — honest, not a fake 0).

  SHORTS don't receive — they PAY the provento (B3 debits the lender's
  dividend to the short seller). Negative entitlements sum into a
  separate "debitado" bucket and a payload note; never into "recebido".

Boundaries surfaced in the payload: JCP rates are GROSS (the 15% IRRF
shows on the nota); rates are per-share NET-of-nothing values from
the canonical proventos event model ([v2.2.1.16] the ONE pipeline the
Proventos tab and the DPA engine read — ProventosService._fetch_events
delegates to the dividends engine's build_canonical_events); the
jcp_gross flag rides the event itself and the Carteira's OWN NET
conversion (rate × 0,85 below) stays EXPLICIT — the surfaces that show
net say so, the surfaces that show gross label bruto (the Proventos tab's
tooltips). A missing dividends.db degrades to the empty report with the
sync hint.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

from webui.ports import fmt_num

from webui.services.portfolio import portfolio_service
# [v2.0.18] mistral I-O2 (the v2.0.17 review round) — the SIGNED
# twins (a positive YOC riding signedHtml reads warning-yellow when
# the server ships it unsigned; the helpers already live in portfolio.py).
from webui.services.portfolio import _signed_brl as _p_signed_brl
from webui.services.portfolio import _signed_pct as _p_signed_pct

# [v1.22.3] Formatting: the portfolio.py house style (macro.py owns
# the PT-BR numerics — no forks).
from webui.services._fmt import (
    brl2 as _brl2,
    fmt_date as _fmt_date,
    pct as _pct,
)

_MAX_EVENT_ROWS = 300          # the events table cap (newest first)

# Module-level ProventosService (its per-ticker events cache is the
# same 60s TTL the Proventos tab rides). [v2.2.0.9] G15 — the
# singleton SURVIVES the round because the fix lives in the service:
# ProventosService._events_cache/_selfheal_tried are keyed by
# (resolved data root, ticker), so this long-lived instance can never
# serve the previous root's events after a data-root switch.
_prov_svc = None


def _events(ticker: str, offline: bool = False) -> list[dict]:
    global _prov_svc
    if _prov_svc is None:
        from webui.services.proventos import ProventosService
        _prov_svc = ProventosService()
    return _prov_svc.events_for(ticker, offline=offline)


def _brl(v: float | None) -> str | None:
    return _brl2(v) if v is not None else None


def _pct_br(v: float | None) -> str | None:
    return _pct(v * 100.0) if v is not None else None


# [v2.0.11] The proventos pastel palette (skills/_colors/proventos.py —
# the same Google-Sheets set the company Proventos tab wears), riding
# the Carteira payloads so the 📅 Agenda's Tipo column and the 🪙
# Proventos events table badge like the rest of the app.
def _prov_palette() -> dict[str, dict[str, str]]:
    try:
        from skills._colors.proventos import provento_colors
        return provento_colors()
    except Exception:
        return {}


# [v2.0.19] The DY 12m chip — the dividend-yield ladder
# (skills/_colors/divyield.py, the Google-Sheets band the Comparação
# grid's DY column wears): {bg, color, range} or None.
def _dy_chip(v: float | None) -> dict[str, str] | None:
    if v is None or v <= 0:
        return None
    try:
        from skills._colors.divyield import divyield_range_color
        return divyield_range_color(float(v))
    except Exception:
        return None


# ── the entitlement ladder ───────────────────────────────────────────────────

def _qty_at(ladder_rows: list[dict], dates: list[str], when: str) -> float:
    """Position after every tx dated ≤ ``when`` (0 when nothing yet).

    ``dates`` is the ladder's date column (already in replay order).
    """
    i = bisect_right(dates, when)
    if i == 0:
        return 0.0
    return float(ladder_rows[i - 1]["run_qty"])


def _scope_accounts(snap: dict, scope: str) -> list[dict]:
    if scope.startswith("user:"):
        uid = scope[5:]
        return [a for a in snap["accounts"] if a.get("user_id") == uid]
    if scope.startswith("account:"):
        aid = scope[8:]
        return [a for a in snap["accounts"] if a.get("id") == aid]
    return list(snap["accounts"])


def _scope_label(snap: dict, scope: str) -> str:
    svc = portfolio_service()
    accounts = _scope_accounts(snap, scope)
    return svc._scope_label(snap, scope, accounts)


# ── proventos per position (roadmap 2) ───────────────────────────────────────

def proventos_report(scope: str, year: str = "",
                     offline: bool = False) -> dict[str, Any]:
    """The 🪙 Proventos view payload for a scope.

    [v2.1.13.1] ``offline=True`` (the Painel's 🔥 heatmap card's own
    ask — the v2.1.9 grid contract): the per-ticker events reads NEVER
    fire the b3-dividends self-heal network sync; a data-less ticker
    answers empty in local-SQL time. The deliberate pages (the
    Carteira's own 🪙 Proventos tab) keep the heal.

    [v2.0.19] ``year`` (YYYY) filters the 📋 Eventos recebidos table to
    one PAYMENT year (the Tudo/ano selector that replaced the inner
    scroll); ``events_years`` rides the payload with every distinct
    payment year (newest first) for the selector.
    """
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return {"ok": True, "empty": "no_txs"}

    today = date.today().isoformat()
    user_by_id = {u["id"]: u for u in snap["users"]}

    # Per-account raw positions (the memoized engine) + the tickers set.
    raw_by_acc: dict[str, dict[str, dict[str, float]]] = {}
    tickers: set[str] = set()
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw_by_acc[acc["id"]] = svc._replay_for(
            acc["id"], acc_txs, rev=snap["rev"])[0]
        tickers |= set(raw_by_acc[acc["id"]].keys())

    # The join: per ticker, every account's ladder × the events window.
    per_ticker: dict[str, dict[str, Any]] = {}
    events_out: list[dict[str, Any]] = []
    monthly: dict[str, float] = {}
    any_db = False
    held_no_events: list[str] = []
    no_pay_total = 0
    # [v2.0.19] The 12m window + the recent-payments disclosure window
    # (moved up — the per-ticker DY 12m column reads both).
    one_year_ago_iso = (date.today() - timedelta(days=365)).isoformat()
    _recent_cutoff_iso = (date.today() - _PAST_DUE_GRACE).isoformat()
    recent_paid_total = 0.0
    # [v2.0.19] DY 12m needs the CURRENT price per held ticker (the
    # last cotahist close — the same quote map the positions view
    # reads; the 30s memo keeps the refresh cheap).
    held_now = sorted(
        tk for tk in tickers
        if abs(math.fsum(raw_by_acc[a][tk]["qty"]
                         for a in raw_by_acc if tk in raw_by_acc[a])) > 1e-9)
    try:
        svc._refresh_quotes(set(held_now))
    except Exception:
        pass
    for tk in sorted(tickers):
        ladders: list[tuple[dict, list[dict], list[str]]] = []
        for acc in accounts:
            if acc["id"] not in raw_by_acc:
                continue
            if tk not in raw_by_acc[acc["id"]]:
                continue
            acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
            rows = svc._ticker_ladder(acc_txs, tk)
            if rows:
                user = user_by_id.get(acc.get("user_id"))
                label = " · ".join(x for x in (user["name"] if user else None,
                                               acc.get("name")) if x)
                ladders.append((acc, rows, [r["date"] for r in rows]))
        if not ladders:
            continue

        # Current position (scope-merged, weighted PM — same math as
        # positions()) — computed BEFORE the events loop so the
        # "held ticker with zero events" note can use it.
        # [v2.0.20] openai 4 — the MIXED flag: long in one account and
        # short in another. The receipts below are GROSS-LONG while
        # qty/pm_cost/market value are NETTED across accounts, so the
        # YOC/DY denominators would read a different exposure basis
        # than the numerators (a 100-long + 50-short book yields a
        # doubled YOC). The mixed rows suppress PM/YOC/DY — the same
        # honest handling the Posições view already gives a mixed PM.
        qty = pm_cost = realized = 0.0
        long_seen = short_seen = False
        for acc in accounts:
            p = raw_by_acc.get(acc["id"], {}).get(tk)
            if p:
                qty += p["qty"]
                pm_cost += p["qty"] * p["pm"]
                realized += p["realized"]
                if p["qty"] > 1e-9:
                    long_seen = True
                elif p["qty"] < -1e-9:
                    short_seen = True
        mixed = long_seen and short_seen

        events = _events(tk, offline=offline)
        if events:
            any_db = True
        received = 0.0
        # [v2.0.18] deepseek 1 (the v2.0.17 review) — the pending bucket
        # SPLIT: gross LONG still to come vs gross SHORT debit still to
        # come. The old ``pending += valor - debit`` netted a short's
        # obligation into the receivable — a future short JCP read a
        # NEGATIVE "A receber" under a tooltip that says "Direito já
        # garantido", and a mixed book hid both gross numbers behind
        # one net. The card now reads the gross LONG; the shorts'
        # payable rides its own disclosure (the notes line), exactly
        # the split agenda_report already makes.
        pending_recv = 0.0
        pending_pay = 0.0
        no_pay_pending = 0
        tk_events: list[dict[str, Any]] = []
        for ev in events:
            ex = ev.get("ex_date") or ""
            if not ex or ex > today:
                continue            # no firm entitlement yet (future ex)
            rate = ev.get("rate")
            if rate is None:
                continue
            entitled = math.fsum(
                max(0.0, _qty_at(rows, dates, ex))
                for _acc, rows, dates in ladders)
            short_qty = math.fsum(
                max(0.0, -_qty_at(rows, dates, ex))
                for _acc, rows, dates in ladders)
            if abs(entitled) < 1e-9 and abs(short_qty) < 1e-9:
                continue            # not held at the cum-date
            valor = rate * entitled
            debit = rate * short_qty
            pay = ev.get("pay_date") or ""
            # [v2.0.10] PAID = the payment date exists AND has passed
            # (deepseek's P1, survived two rounds): the old
            # ``bool(pay and pay > today)`` read a MISSING pay_date as
            # "already received" — cash that never landed counted in
            # Recebido, in yield-on-cost and in the monthly chart, while
            # "A receber" omitted it. No-date events now sit in A receber
            # until the source publishes the date (the agenda keeps
            # skipping them — no date to schedule).
            #
            # [v2.0.19] THE HOLLOW-TAIL FIX (deepseek P1 + mistral J-O1
            # + claude #1 — all three reviewers of the v2.0.18 round):
            # the v2.0.18 "one window, one truth" change made ``paid``
            # share the Agenda's 30-day grace, which hollowed every
            # RECORD surface — "Recebido", the monthly bars, "Últimos
            # 12 meses", the 🔥 heatmap and YOC systematically excluded
            # the last 30 days of REAL payments (a monthly payer's two
            # newest bars always read near-zero). The record surfaces
            # now read the cash truth (pay <= today); the 30-day pending
            # WINDOW stays in the 📅 Agenda's own wording
            # ("pendente desde dd/mm") and rides this view only as the
            # "pagamentos recentes não confirmados" disclosure note.
            paid = bool(pay) and pay <= today
            future = not paid
            if future:
                pending_recv += valor
                pending_pay += debit
                no_pay_pending += (0 if pay else 1)
            else:
                received += valor
                if pay > _recent_cutoff_iso:
                    recent_paid_total += valor
                month = pay[:7]
                # [v2.0.11] The monthly bars are GROSS LONG (valor only,
                # deepseek's finding): the old ``valor − debit`` netted
                # the shorts' obligation into the bar while the
                # "Recebido" card sums the long leg only — the bars
                # couldn't match the card whenever a short paid in the
                # window. The shorts' debits stay disclosed in the
                # notes ("Proventos debitados por shorts"), each correct
                # in isolation, no silent mixing.
                monthly[month] = monthly.get(month, 0.0) + valor
            tk_events.append({
                "ex_date": ex, "ex_br": _fmt_date(ex),
                "pay_date": pay, "pay_br": _fmt_date(pay) if pay else None,
                "type": ev.get("type") or "—",
                "type_key": ev.get("type_key") or "",
                "rate": rate,
                "rate_br": fmt_num(rate, decimals=4)
                if rate < 1 else fmt_num(rate, decimals=2),
                "qty": entitled,
                # [v2.0.19] round-tolerance (the phantom-,00 fix — see
                # the per-ticker qty_br note): a factor-math residue
                # like 3300.0000000005 is a whole lot, not a fraction.
                "qty_br": fmt_num(entitled, decimals=0)
                if abs(entitled - round(entitled)) < 0.005
                else fmt_num(entitled, decimals=2),
                "short_qty": short_qty,
                "valor": round(valor, 2),
                "valor_br": _brl(valor),
                "debit_br": _brl(debit) if debit > 1e-9 else None,
                "future": future,
                # [v1.22.4] which source carried the event (the 🅓 tag).
                "source": ev.get("source") or "b3",
            })
        if not tk_events:
            # [v1.22.4] An OPEN position with zero events is suspicious —
            # the dividends sources may simply not cover it yet.
            if abs(qty) > 1e-9:
                held_no_events.append(tk)
            continue

        meta = snap["tickers"].get(tk) or {}
        pm = pm_cost / qty if abs(qty) > 1e-9 else None
        open_cost = pm_cost if qty > 1e-9 else 0.0
        total_received = math.fsum(e["valor"] for e in tk_events
                                   if not e["future"])
        # [v2.0.20] openai 4 — a MIXED book (long + short across
        # accounts) suppresses PM/YOC/DY: the receipts are gross-long
        # while the cost/market-value denominators read the NETTED
        # book — a different exposure basis (a 100-long + 50-short
        # book would show a doubled YOC). Same handling as the
        # Posições view's mixed PM.
        if mixed:
            pm = None
            yoc = None
        else:
            yoc = total_received / open_cost if open_cost > 1e-9 else None
        # [v2.0.19] The DY 12m column (the roadmap's ask, the user's
        # green light): the SAME 12m window the "Últimos 12 meses"
        # card reads, per TICKER, ÷ the CURRENT price — the
        # buy-more/skip number (YOC reads the cost, DY reads the price;
        # the YOC÷DY divergence is itself a signal: a YOC far above the
        # DY means the price ran past the cost basis).
        recv_12m = math.fsum(
            e["valor"] for e in tk_events
            if not e["future"] and (e.get("pay_date") or "")
            >= one_year_ago_iso)
        q = svc._quote(tk)
        px = (q.get("close") if q else None)
        # DY = (receipts per share) ÷ price — equivalently the total
        # receipts ÷ the position's market value (the same reading the
        # Fundamentalista DY row makes; NOT total ÷ per-share price).
        _mv = px * qty if (px and qty and qty > 1e-9) else None
        dy_12m = (recv_12m / _mv if _mv and _mv > 0 else None)
        if mixed:
            dy_12m = None
        tk_no_pay = sum(1 for e in tk_events
                        if e["future"] and not e.get("pay_date"))
        if tk_no_pay:
            no_pay_total += tk_no_pay

        per_ticker[tk] = {
            "ticker": tk,
            "name": meta.get("name") or tk,
            "sector": meta.get("sector") or "—",
            "events": len(tk_events),
            "received": round(total_received, 2),
            "received_br": _brl(total_received),
            "received_12m": round(recv_12m, 2),
            "received_12m_br": _brl(recv_12m)
                if recv_12m > 0.005 else None,
            "dy_12m": dy_12m,
            "dy_12m_br": _p_signed_pct(dy_12m),
            # [v2.0.19] the dividend-yield ladder chip (the same
            # Google-Sheets band the Comparação grid's DY column wears).
            "dy_12m_chip": _dy_chip(dy_12m),
            # [v2.0.18] deepseek 1 — gross LONG receivable; the shorts'
            # payable rides pending_pay (the notes disclose the total).
            "pending": round(pending_recv, 2),
            "pending_br": _brl(pending_recv)
                if pending_recv > 1e-9 else None,
            "pending_pay": round(pending_pay, 2),
            "pending_pay_br": _brl(pending_pay)
                if pending_pay > 1e-9 else None,
            "yoc": yoc,
            # [v2.0.18] mistral I-O2 — the SIGNED format (a positive YOC
            # reads green, a negative red — the client's signedHtml keys
            # the color off the leading sign; an unsigned positive fell
            # into the warning-yellow else branch).
            "yoc_br": _p_signed_pct(yoc),
            "qty": qty,
            # [v2.0.19] The quantity rule (the user's report: "3.300"
            # displayed as "3.300,00"): a corp action's factor math can
            # leave 3300.0000000005 — is_integer() says False and the
            # cell shows phantom decimals. The rule is now
            # round-tolerance: anything within half a cent of a whole
            # share renders WITHOUT decimals (B3 shares are integers;
            # only a true fraction — a fractional-market odd lot —
            # carries them).
            "qty_br": fmt_num(qty, decimals=0)
            if abs(qty - round(qty)) < 0.005
            else fmt_num(qty, decimals=2),
            "pm_br": fmt_num(pm, decimals=4 if (pm or 0) < 1 else 2)
            if pm is not None else None,
            "open_cost": round(open_cost, 2),
            "open_cost_br": _brl(open_cost) if open_cost else None,
            "realized_br": _brl(realized) if abs(realized) > 1e-9 else None,
            "first_ex_br": tk_events[0]["ex_br"],
            "last_ex_br": tk_events[-1]["ex_br"],
        }
        for e in tk_events:
            events_out.append({"ticker": tk, **e,
                               "name": meta.get("name") or tk})

    rows = sorted(per_ticker.values(),
                  key=lambda r: -r["received"])
    # [v2.1.8] deepseek 4 — the RECEIPTS table sorts by the PAYMENT date
    # (the cash that landed — what "Eventos recebidos" means and what
    # the year selector filters), ex-date as the fallback: the old
    # ex-date sort put a late-ex/early-pay event ABOVE one paid later.
    events_out.sort(
        key=lambda e: (str(e.get("pay_date") or ""),
                       str(e.get("ex_date") or "")),
        reverse=True)
    total_received = math.fsum(r["received"] for r in rows)
    total_pending = math.fsum(r["pending"] for r in rows)
    total_pending_pay = math.fsum(r["pending_pay"] for r in rows)
    # [v2.0.10] The 12m window filters on the PAYMENT date only — the
    # card's copy says "pagamento" and the paid events all carry one
    # (the no-pay events sit in A receber, see ``paid`` above).
    # [v2.0.19] one_year_ago_iso moved up (the per-ticker DY 12m reads
    # it inside the loop); the Feb-29 note above stands.
    received_12m = math.fsum(
        e["valor"] for e in events_out
        if not e["future"] and (e.get("pay_date") or "")
        >= one_year_ago_iso)
    open_cost_all = math.fsum(r["open_cost"] for r in rows)
    yoc_all = total_received / open_cost_all if open_cost_all > 1e-9 else None
    total_debit = math.fsum(
        (e.get("short_qty", 0.0) * e["rate"]) for e in events_out
        if not e["future"])

    # [v2.1.2] qwen 4 — the A receber card's own NET rider: the card
    # reads the GROSS LONG (the v2.0.18 split — a short's debit never
    # nets it), and a pending short debit hides the cash that will
    # LEAVE. The tooltip now names the estimated NET beside the gross
    # (the exact pending debit amount rides the ⚠️ note below too).
    a_receber_tip = ("Direito já garantido (data com passada), pagamento "
                     "futuro — BRUTO das posições compradas (débitos de "
                     "shorts ficam à parte, na nota abaixo). INCLUI "
                     "eventos ainda SEM data de pagamento publicada "
                     "(contam aqui até a fonte publicar a data). "
                     "[v2.0.19] Pagamentos já creditados (data passada) "
                     "contam em Recebido — a 📅 Agenda os mantém \"pendente\" "
                     "por 30 dias até a confirmação (a mesma janela vira "
                     "uma nota abaixo, não um número aqui).")
    if total_pending_pay > 0.009:
        a_receber_tip += (f" Líquido estimado após os débitos a pagar de "
                          f"posições vendidas: "
                          f"{_brl(max(0.0, total_pending - total_pending_pay))}.")

    # [v2.2.0.2] THE INCOME MIX (mistral's v2.1.11 proposal 1 — the
    # roadmap item): the last 12 months' receipts by TYPE, rendered once
    # beside the Meta bar (the honest-labeling half of the
    # income-vs-capital-return question: cash that is RESTITUIÇÃO is
    # return of capital, not income).
    _mix_keys = {"dividendo": "div", "jcp": "jcp",
                 "restituição de capital": "rest", "restituicao": "rest",
                 "rendimento": "rend", "atualização monetária": "atm",
                 "atualizacao monetaria": "atm"}
    mix_12m: dict[str, float] = {"div": 0.0, "jcp": 0.0, "rest": 0.0,
                                 "rend": 0.0, "atm": 0.0, "outros": 0.0}
    # [v2.2.0.8] THE POR ATIVO TWIN — the same 12m walk accumulates
    # per-TICKER receipts (the por ativos donut beside the type donut,
    # the user's ask); top 8 + the rest lumped as "outros".
    mix_tk: dict[str, float] = {}
    for e in events_out:
        if e["future"] or (e.get("pay_date") or "") < one_year_ago_iso:
            continue
        tl = str(e.get("type") or "").strip().lower()
        key = "outros"
        for probe, k in _mix_keys.items():
            if probe in tl:
                key = k
                break
        mix_12m[key] += e["valor"]
        tk_key = str(e.get("ticker") or "?").upper()
        mix_tk[tk_key] = mix_tk.get(tk_key, 0.0) + e["valor"]
    mix_total = math.fsum(mix_12m.values())

    def _by_ticker_payload() -> dict[str, Any] | None:
        """Top 8 tickers + 'outros', each {v, br, pct} — the donut's
        chart data + legend read it straight (None when nothing paid
        in the window)."""
        if not mix_tk or mix_total <= 1e-9:
            return None
        ranked = sorted(mix_tk.items(), key=lambda kv: -kv[1])
        top, rest = ranked[:8], ranked[8:]
        out: dict[str, Any] = {}
        for tk, v in top:
            out[tk] = {
                "v": round(v, 2),
                "br": _brl(v),
                "pct": round(v / mix_total * 100.0, 1),
            }
        if rest:
            rv = math.fsum(v for _, v in rest)
            out["outros"] = {
                "v": round(rv, 2), "br": _brl(rv),
                "pct": round(rv / mix_total * 100.0, 1),
            }
        return out

    income_mix = {
        "total": round(mix_total, 2),
        "total_br": _brl(mix_total),
        "by_type": {k: round(v, 2) for k, v in mix_12m.items() if v > 0.009},
        "by_type_br": {k: _brl(v) for k, v in mix_12m.items() if v > 0.009},
        "rest_br": _brl(mix_12m["rest"]) if mix_12m["rest"] > 0.009 else None,
        "pct": {k: round(v / mix_total * 100.0, 1)
                for k, v in mix_12m.items()
                if v > 0.009 and mix_total > 1e-9},
        # [v2.2.0.8] the por ativo donut's own data
        "by_ticker": _by_ticker_payload(),
    } if mix_total > 1e-9 else None

    kpis = [
        {"label": "Recebido no período", "value": _brl(total_received),
         "tooltip": "Dividendos + JCP creditados conforme a posição de "
                    "cada data com (data com = last_date_prior da B3)."},
        {"label": "Últimos 12 meses", "value": _brl(received_12m),
         "tooltip": "Proventos com pagamento nos últimos 12 meses."},
        # [v2.2.0.10] THE MÉDIA 12M WIDGET (the user's ask: "add a new
        # widget Média Proventos Últ. 12 Meses") — the trailing-12m
        # total's own monthly average (the same number the 🎯 Meta
        # mensal bar's head reads, now a scannable KPI card of its own;
        # the v2.2.0.8 retirement undone by an explicit ask).
        {"label": "Média Proventos Últ. 12 Meses",
         "value": _brl(received_12m / 12.0),
         "tooltip": "A média mensal dos proventos recebidos nos "
                    "últimos 12 meses (total 12m ÷ 12)."},
        {"label": "A receber", "value": _brl(total_pending),
         "tooltip": a_receber_tip},
        {"label": "Yield sobre o custo",
         "value": _pct_br(yoc_all),
         "tooltip": "Total recebido ÷ custo das posições ainda abertas "
                    "(yield-on-cost)."},
    ]

    # ── [v2.1.10] THE PASSIVE-INCOME GOAL (roadmap, mistral ~90% reuse):
    #    one settings key (portfolio.income_goal, R$/mês — 0 = off) and
    #    the progress read the user is actually working toward — the
    #    monthly average of the last 12 months' proventos vs the goal,
    #    as a progress bar payload the client renders. [v2.2.0.8] the
    #    KPI card twin is RETIRED (the user's ask: the BARS carry the
    #    read — a KPI that repeats the bar's own number is noise) and
    #    the ANNUAL goal joins (portfolio.income_goal_year_map — its
    #    own value, the Meta anual bar).
    income_goal: dict[str, Any] | None = None
    try:
        from webui.services.settings import settings_service as _ss
        # [v2.2.0.2] THE GOAL IS PER-SCOPE (the user: "that is per
        # account on carteira, not global config"): the map
        # portfolio.income_goal_map ({scope: R$/mês}) answers first —
        # the ✏️ on the Meta bar writes THIS scope's key — and the
        # legacy GLOBAL key stays the fallback (an old book keeps
        # reading its configured goal until re-set per scope).
        def _goal_for(map_key: str, legacy_key: str) -> float:
            try:
                _m = _ss().get(map_key, {}) or {}
                if isinstance(_m, dict) and scope in _m:
                    _g = float(_m[scope] or 0)
                    if _g > 0:
                        return _g
            except (TypeError, ValueError):
                pass
            try:
                return float(_ss().get(legacy_key, 0) or 0)
            except (TypeError, ValueError):
                return 0.0

        _goal = _goal_for("portfolio.income_goal_map",
                          "portfolio.income_goal")
        _goal_year = _goal_for("portfolio.income_goal_year_map",
                               "portfolio.income_goal_year")
        _avg = received_12m / 12.0
        _pct = (min(1000.0, _avg / _goal * 100.0) if _goal > 0
                else None)
        _pct_txt = (f"{_pct:.1f}".replace(".", ",") + "%"
                    if _pct is not None else "")
        # [v2.2.0.2] "NO RITMO DE" — the YTD pace twin (mistral's
        # proposal 2, the roadmap item): the calendar-year read the
        # trailing-12m average can't answer ("am I on pace THIS
        # year?").
        # [v2.2.0.3] mistral S5 — the year/month read the Brasília
        # clock (the one-clock convention), not the host's UTC date
        # (a UTC host flips the year one BRT day early).
        # [v2.2.0.8] THE PACE READ — the user's correction: the pace
        # line's OWN number is the year's monthly AVERAGE (YTD ÷ 12),
        # not the annualized YTD/months×12 (the old take printed
        # "No ritmo de R$ 4.483,07/mês" beside "YTD R$ 4.483,07 em 12
        # meses" — the SAME number twice, the annualization adds
        # nothing once the year has ended).
        from webui.ports import brazil_now as _brazil_now
        _bnow = _brazil_now().date()
        _yr = str(_bnow.year)
        _ytd = math.fsum(v for m, v in monthly.items()
                         if m.startswith(_yr))
        _months_elapsed = max(1, _bnow.month)
        _pace = _ytd / 12.0
        # [v2.2.0.8] the ANNUAL goal's own progress: YTD vs the
        # year's goal (a goal of 0 = unset — the bar renders its
        # "define a meta" state).
        _ytd_pct = (min(1000.0, _ytd / _goal_year * 100.0)
                    if _goal_year > 0 else None)
        _ytd_pct_txt = (f"{_ytd_pct:.1f}".replace(".", ",") + "%"
                        if _ytd_pct is not None else "")
        income_goal = {
            "goal": _goal, "monthly_avg": round(_avg, 2),
            "received_12m": round(received_12m, 2),
            "pct": (round(_pct, 1) if _pct is not None else None),
            "goal_br": _brl(_goal), "avg_br": _brl(_avg),
            "pct_br": _pct_txt or "—",
            # [v2.2.0.8] the annual twins (the Meta anual bar)
            "goal_year": _goal_year,
            "goal_year_br": _brl(_goal_year),
            "ytd_pct": (round(_ytd_pct, 1) if _ytd_pct is not None
                         else None),
            "ytd_pct_br": _ytd_pct_txt or "—",
            # the bar's own ✏️ writes this scope's key
            "scope": scope,
            # the YTD pace riders
            "ytd": round(_ytd, 2), "ytd_br": _brl(_ytd),
            "months_elapsed": _months_elapsed,
            "pace_br": _brl(_pace),
        }
    except Exception:
        income_goal = None
    month_rows = [{"month": m, "total_br": _brl(v)}
                  for m, v in sorted(monthly.items(), reverse=True)]
    # [v2.2.0.2] the income mix rides the payload (the donut beside
    # the Meta bar — mistral's proposal 1).

    notes = [
        "Direito ao provento = posição na DATA COM (compras do dia "
        "contam, vendas não) — campo data com (last_date_prior) da B3.",
        # [v2.0.10] The gross/net link (the external review's O1): the
        # Proventos tab books JCP GROSS while 💰 Caixa and 📈 Evolução
        # book it NET (IRRF 15%) — the note now says so at the point of
        # comparison, instead of the tabs disagreeing by exactly 15% of
        # every JCP with no explanation.
        "JCP é o valor BRUTO por ação — o IRRF de 15% aparece na nota "
        "da corretora. O 💰 Caixa e o 📈 Evolução usam o valor LÍQUIDO "
        "desta coluna (rate × 0,85): somar JCP aqui e lá conta o mesmo "
        "provento duas vezes, uma bruta e uma líquida.",
        "Posições vendidas a descoberto PAGAM o provento ao emprestador "
        "(debitado pela B3) — não entram no recebido.",
        "[v1.22.4] Eventos combinam DUAS fontes: B3 (provents) + "
        "Dados de Mercado (agenda), sem duplicatas (mesma data com e "
        "valor por ação).",
    ]
    if total_debit > 0.009:
        notes.append(f"⚠️ Proventos debitados por shorts no período: "
                     f"{_brl(total_debit)}.")
    # [v2.0.18] deepseek 1 — the shorts' PAYABLE is its own disclosure
    # (the gross split's other half; a pending short debit used to net
    # into "A receber" and could read it NEGATIVE).
    if total_pending_pay > 0.009:
        notes.append(f"⚠️ A PAGAR por posições vendidas a descoberto "
                     f"(ainda a debitar): {_brl(total_pending_pay)} — "
                     f"não entram no A receber.")
    if no_pay_total:
        notes.append(f"ℹ️ {no_pay_total} evento(s) com data com passada "
                     "ainda SEM data de pagamento — contam em A receber "
                     "até a fonte publicar a data (não contam como "
                     "recebidos).")
    # [v2.0.19] The recent-payments disclosure (the hollow-tail fix's
    # honest tail): the last 30 days of payments ARE in "Recebido" /
    # monthly / 12m / heatmap / YOC (the cash truth) — the 📅 Agenda
    # still holds them "pendente" for one statement cycle, so the
    # numbers here lead the Agenda's by up to 30 days.
    if recent_paid_total > 0.009:
        # [v2.0.20] deepseek 4 — "conforme a data de pagamento ATUAL":
        # the window recomputes at every render (a corrected pay date
        # moves the event in/out of it — the note's set is the reader's
        # of the moment, not a stored one).
        notes.append(f"ℹ️ Pagamentos creditados nos últimos 30 dias "
                     f"(ainda \"pendente\" na 📅 Agenda, conforme a "
                     f"data de pagamento atual): "
                     f"{_brl(recent_paid_total)} — já contam no Recebido.")
    if not any_db:
        notes.insert(0, "Sem eventos de proventos no dividends.db — "
                        "sincronize a fonte dividendos na página "
                        "Sincronização.")
    elif held_no_events:
        notes.append("⚠️ Sem NENHUM evento para "
                     + ", ".join(held_no_events[:8])
                     + (" e outros" if len(held_no_events) > 8 else "")
                     + " — sincronize as fontes dividendos (B3) e "
                       "ddm-dividends (agenda) na página Sincronização "
                       "para cobrir esses papéis.")

    # [v2.0.18] THE ANO × MÊS HEATMAP (mistral #3 + openai #1-adjacent —
    # the user green-lit it this round): one row per year, twelve
    # columns, proventos RECEIVED per month (payment dates — the same
    # gross-long convention the monthly bars and the "Recebido" card
    # read). The "which months pay me" cash-flow question the monthly
    # table answers only by mental arithmetic.
    heat: dict[str, list[float | None]] = {}
    heat_max = 0.0
    for e in events_out:
        if e["future"] or not e.get("pay_date"):
            continue
        pay = str(e["pay_date"])
        if len(pay) < 7 or not pay[:4].isdigit():
            continue
        mi = int(pay[5:7]) - 1
        if not 0 <= mi < 12:
            continue
        row = heat.setdefault(pay[:4], [None] * 12)
        row[mi] = (row[mi] or 0.0) + e["valor"]
        if row[mi] and row[mi] > heat_max:
            heat_max = row[mi]
    heatmap = {
        # years newest first (the Anual tables' own order)
        "years": sorted(heat.keys(), reverse=True),
        "cells": heat,
        "max": round(heat_max, 2) if heat_max > 0 else None,
    }

    # [v2.0.19] The events-year selector: every distinct payment year
    # (newest first) + the filter itself (payment-year — the table is
    # "Eventos recebidos", so the year is when the cash landed).
    events_years = sorted({
        str(e["pay_date"])[:4] for e in events_out
        if e.get("pay_date")}, reverse=True)
    year = (year or "").strip()
    if year.isdigit() and len(year) == 4:
        events_out = [e for e in events_out
                      if str(e.get("pay_date") or "")[:4] == year]
    else:
        year = ""
    return {
        "ok": True,
        "empty": None,
        "scope_label": _scope_label(snap, scope),
        "kpis": kpis,
        "income_goal": income_goal,
        # [v2.2.0.2] the last-12m income mix (the donut beside the
        # Meta bar — mistral's proposal 1, the roadmap item)
        "income_mix": income_mix,
        "by_ticker": rows,
        "events": events_out[:_MAX_EVENT_ROWS],
        "events_total": len(events_out),
        "events_year": year,
        "events_years": events_years,
        "monthly": month_rows[:24],
        "heatmap": heatmap,
        # [v2.0.11] the Tipo badge palette (the events table's Tipo
        # column badges like the company tab's — the user's ask).
        "type_colors": _prov_palette(),
        "notes": notes,
    }


# ── [v2.0.19] THE YOC 12m MAP — the Posições column's per-ticker 12m ────────
#    received proventos (the same entitlement join proventos_report
#    walks — payment-date window, long legs only), memoized per scope
#    (60s — the same TTL the provents tab rides) so the Carteira page
#    does not re-walk every ladder on every load.

_RECV12_CACHE: dict[tuple[str, str, str],
                    tuple[float, dict[str, float]]] = {}
_RECV12_TTL = 60.0


def _data_root_key() -> str:
    """[v2.2.0.8] THE ROOT IN THE CACHE KEY (the wandering-flake
    theory — deepseek's next candidate): a module-level cache keyed
    only on (scope, cutoff) served the PREVIOUS root's report inside
    its TTL after the data root moved — the disk file carried one
    store while the report answered another. Every module cache key
    now carries the resolved store path (the same catalog chain the
    portfolio store itself rides), so a different root is a different
    key (a cache miss, never a cross-root hit)."""
    try:
        return str(_portfolio_store_path())
    except Exception:
        return ""


def _portfolio_store_path():
    """The resolved store path — the portfolio service's own root
    (data_sources/_base.catalog's ONE chain, no cfg import: the §9
    spinoff boundary keeps its import inventory)."""
    from data_sources._base.catalog import data_file
    return data_file("webui_portfolio.json")


def clear_provents_caches() -> None:
    """[v2.2.0.8] the determinism sweep's reset door — every
    module-level TTL cache this module owns (tests + root switches)."""
    _RECV12_CACHE.clear()
    _ADJ_CACHE.clear()


def received_12m_by_ticker(scope: str) -> dict[str, float]:
    """{ticker: proventos recebidos nos últimos 12 meses} for a scope.

    The payment-date window (``cutoff <= pay <= today``), the
    data-com entitlement (position after every tx dated <= data com),
    long legs only — the same reading the 🪙 Proventos view's
    "Últimos 12 meses" card makes, per ticker.
    """
    return _received_by_ticker(scope, (date.today() - timedelta(days=365)).isoformat())


# [v2.1.10] THE TOTAL RECEIVED TWIN (the roadmap's adjusted-cost
# column: "average price − (dividends received ÷ qty) per position")
# — the same entitlement join, NO cutoff window (every PAID event).
def received_total_by_ticker(scope: str) -> dict[str, float]:
    """{ticker: proventos TOTALMENTE recebidos} for a scope (all paid)."""
    return _received_by_ticker(scope, "")


# ── [v2.1.12] THE HONEST ADJUSTED COST — per-lot attribution ────────────────
#    (openai's v2.1.10 PM-ajustado caveats, green-lit this round).
#
# The v2.1.10 column divided the BOOK's total received cash by the
# CURRENT qty — a 100-bought/90-sold position read its 10 survivors as
# if they had pocketed the cash of all 100 (openai: "a partial sale
# credits the remaining shares with the ENTIRE historical proventos").
# And the JCP leg read the GROSS rate while the cash ledger books
# NET-of-IRFF (openai 1.5) — a gross leg overstates the payback by the
# 15% it never saw.
#
# The honest walk (per account, per ticker — the SAME ladders every
# other surface replays):
#   • every BUY opens a lot {qty, unit_cost, recv};
#   • every PAID event (ex + payment dates passed) pays rate_net per
#     share to every lot ALIVE at the ex-date — rate_net = rate × 0.85
#     for JCP (the 15% IRRF the ledger books), rate otherwise;
#   • every SELL removes lots FIFO — a lot's accumulated cash LEAVES
#     with it (realized payback, never a credit to the survivors);
#   • corp factors transform the lots (qty × f, unit_cost ÷ f — the
#     cash already received does not multiply); a rights bonus opens a
#     zero-cost lot; an inplit ORIGIN empties the lots;
#   • an inplit ARRIVAL (the position came from another ticker) or a
#     walk that ever goes SHORT is INFEASIBLE per-lot (the arrival's
#     lot history lives in the origin's own timeline) — the caller
#     suppresses the read honestly instead of inventing a number.
#
# Result: PM ajustado = (CUSTO DO LIVRO − Σ recv_net dos lotes
# sobreviventes) ÷ qty do livro — "the real cost after the dividends
# paid me back" on the SAME average-cost basis the PM column itself
# reads (the walk attributes the cash per lot; the basis is the
# engine's — [v2.1.13] claude 2, the FIFO-basis PM read HIGHER than
# the book PM right after a dividend).
_JCP_IRRF = 0.15

_ADJ_CACHE: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}
_ADJ_TTL = 60.0


def adjusted_cost_by_ticker(scope: str) -> dict[str, dict[str, Any]]:
    """{ticker: {ok, qty, cost, recv_net, pm_adj, yoc_adj}} — the
    per-lot adjusted-cost read (see the block comment above).

    ``pm_adj``/``yoc_adj`` are None whenever the honest basis can't be
    derived (an infeasible walk, or the proventos ate the whole cost).
    """
    import time as _time
    now = _time.monotonic()
    # [v2.2.0.9] G16 — THE ROOT CAPTURED ONCE (the _RECV12_CACHE
    # pattern, mirrored): the lookup and the publish each recomputed
    # _data_root_key() on their own, so a data-root switch MID-
    # computation published root A's snapshot under root B's identity
    # (the TTL then served the wrong root's walk for 60s). One key,
    # read AND written — the root cannot move under it.
    cache_key = _data_root_key() + "|" + scope
    hit = _ADJ_CACHE.get(cache_key)
    if hit and now - hit[0] < _ADJ_TTL:
        return hit[1]
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    out: dict[str, dict[str, Any]] = {}
    today = date.today().isoformat()
    if accounts:
        ids = {a["id"] for a in accounts}
        txs = [t for t in snap["txs"] if t.get("account_id") in ids]
        by_acc: dict[str, list[dict]] = {}
        for t in txs:
            by_acc.setdefault(t.get("account_id") or "", []).append(t)
        tickers = sorted({t.get("ticker") for t in txs if t.get("ticker")})
        for tk in tickers:
            # every account's SURVIVING lots pool together at the end
            # (each account walks its OWN lots — one account's events
            # never pay another account's lots)
            pool: list[dict[str, float]] = []
            ok = True
            # [v2.1.13] claude 2 — THE ENGINE BASIS rides the walk: the
            # book's PM is AVERAGE cost, the walk's lots are FIFO —
            # computing pm_adj from the FIFO lots made the "adjusted" PM
            # read HIGHER than the book PM right after a dividend (buy
            # 100@10 + 100@20, sell 100: the book PM 15,00, the walk
            # 19,00). The walk now only ATTRIBUTES the received cash to
            # the surviving lots (its whole purpose); the cost basis is
            # the engine's own (Σ pm×qty per account — the same number
            # every other surface calls PM).
            eng_cost = 0.0
            eng_qty = 0.0
            for acc in accounts:
                lots: list[dict[str, float]] = []
                rows = svc._ticker_ladder(by_acc.get(acc["id"]) or [], tk)
                if not rows:
                    continue
                try:
                    _raw, _sh = svc._replay_for(
                        acc["id"],
                        by_acc.get(acc["id"]) or [],
                        rev=snap["rev"])
                    _pos = _raw.get(tk) or {}
                    if float(_pos.get("qty") or 0.0) > 1e-9:
                        eng_cost += float(_pos.get("qty") or 0.0)                             * float(_pos.get("pm") or 0.0)
                        eng_qty += float(_pos.get("qty") or 0.0)
                except Exception:
                    pass
                # the PAID events (entitlement earned AND cash landed)
                events = [
                    ev for ev in _events(tk)
                    if (ev.get("ex_date") and ev.get("pay_date")
                        and ev.get("rate") is not None
                        and str(ev.get("ex_date")) <= today
                        and str(ev.get("pay_date")) <= today)]
                # one merged stream, by date; a tx dated <= the ex-date
                # is IN the entitlement (the same rule _qty_at applies)
                # — txs sort before same-date events.
                stream: list[tuple[str, str, Any]] = [
                    ("tx", str(r.get("date") or ""), r) for r in rows]
                stream += [("ev", str(ev.get("ex_date")), ev)
                           for ev in events]
                stream.sort(key=lambda x: (x[1],
                                          0 if x[0] == "tx" else 1))

                def _attribute(ev: dict) -> None:
                    """Pay one event to every lot alive NOW (at its ex)."""
                    rate = float(ev.get("rate"))
                    # [v2.2.1.16] the canonical model's jcp_gross flag
                    # names the GROSS basis (the type_key twin); the NET
                    # conversion the cash ledger books stays EXPLICIT
                    # here — never a silent basis switch.
                    rate_net = (
                        rate * (1.0 - _JCP_IRRF)
                        if str(ev.get("type_key") or "") == "jcp"
                        or ev.get("jcp_gross")
                        else rate)
                    for lot in lots:
                        lot["r"] += rate_net * lot["q"]

                for kind, _d, payload in stream:
                    if kind == "ev":
                        if lots:
                            _attribute(payload)
                        continue
                    r = payload
                    rtype = str(r.get("type") or "")
                    if rtype == "corp":
                        action = str(r.get("action") or "")
                        f = float(r.get("factor") or 1.0)
                        if action == "inplit":
                            if (str(r.get("new_ticker") or "")
                                    .upper() == tk):
                                # the position ARRIVED from another
                                # ticker — its lots' history lives in
                                # the origin's own timeline
                                ok = False
                            else:
                                lots = []   # the origin: the lots left
                        elif action == "rights":
                            q = float(r.get("qty") or 0.0)
                            if q > 0:
                                lots.append({"q": q, "c": 0.0, "r": 0.0})
                        elif f and f > 0 and lots:
                            # split / group / bonus — the engine's own
                            # qty×f · pm÷f transform, per lot (the cash
                            # already received does not multiply)
                            for lot in lots:
                                lot["q"] *= f
                                lot["c"] = (lot["c"] / f
                                            if lot["c"] else 0.0)
                        continue
                    q = float(r.get("qty") or 0.0)
                    p = float(r.get("price") or 0.0)
                    fees = float(r.get("fees") or 0.0)
                    if rtype == "buy":
                        held = math.fsum(lot["q"] for lot in lots)
                        if held >= -1e-9:
                            unit = ((q * p + fees) / q) if q > 0 else 0.0
                            lots.append({"q": q, "c": unit, "r": 0.0})
                        else:
                            ok = False      # a buy covering a short
                    elif rtype == "sell":
                        held = math.fsum(lot["q"] for lot in lots)
                        if held < -1e-9 or q > held + 1e-9:
                            ok = False      # shorting / overselling
                            continue
                        rem = q
                        for lot in lots:
                            if rem <= 1e-9:
                                break
                            take = min(lot["q"], rem)
                            # the cash the SOLD shares earned rides out
                            # with them (realized payback) — a partial
                            # sell inside a lot removes its proportional
                            # share of the lot's accumulated cash
                            if lot["q"] > 1e-9:
                                lot["r"] -= lot["r"] * (take / lot["q"])
                            lot["q"] -= take
                            rem -= take
                        lots = [lot for lot in lots if lot["q"] > 1e-9]
                pool.extend(lots)
            if not ok:
                out[tk] = {"ok": False, "qty": 0.0, "cost": 0.0,
                           "recv_net": 0.0, "pm_adj": None,
                           "yoc_adj": None}
                continue
            lots = pool
            qty = math.fsum(lot["q"] for lot in lots) if lots else 0.0
            recv = math.fsum(lot["r"] for lot in lots) if lots else 0.0
            # [v2.1.13] claude 2 — the cost basis reads the ENGINE (the
            # average-cost book the PM column itself is), the received
            # cash reads the WALK (the per-lot attribution). The FIFO
            # lots' own cost never reaches the output again.
            cost = round(eng_cost, 2) if eng_qty > 1e-9 else 0.0
            qty = eng_qty if eng_qty > 1e-9 else qty
            pm_adj = ((cost - recv) / qty
                      if qty > 1e-9 and cost - recv > 1e-9 else None)
            yoc_adj = (recv / (cost - recv)
                       if recv and cost - recv > 1e-9 else None)
            out[tk] = {"ok": bool(lots) and eng_qty > 1e-9, "qty": qty,
                       "cost": cost,
                       "recv_net": round(recv, 2), "pm_adj": pm_adj,
                       "yoc_adj": yoc_adj}
    _ADJ_CACHE[cache_key] = (_time.monotonic(), out)
    return out


def _received_by_ticker(scope: str, cutoff: str) -> dict[str, float]:
    """The entitlement join behind both received maps (see callers)."""
    import time as _time
    cache_key = (_data_root_key(), scope, cutoff)
    now = _time.monotonic()
    hit = _RECV12_CACHE.get(cache_key)
    if hit and now - hit[0] < _RECV12_TTL:
        return hit[1]
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    out: dict[str, float] = {}
    today = date.today().isoformat()
    if accounts:
        ids = {a["id"] for a in accounts}
        txs = [t for t in snap["txs"] if t.get("account_id") in ids]
        by_acc: dict[str, list[dict]] = {}
        for t in txs:
            by_acc.setdefault(t.get("account_id") or "", []).append(t)
        tickers = sorted({t.get("ticker") for t in txs if t.get("ticker")})
        for tk in tickers:
            total = 0.0
            any_event = False
            for acc in accounts:
                rows = svc._ticker_ladder(by_acc.get(acc["id"]) or [], tk)
                if not rows:
                    continue
                dates = [r["date"] for r in rows]
                for ev in _events(tk):
                    ex = ev.get("ex_date") or ""
                    pay = ev.get("pay_date") or ""
                    rate = ev.get("rate")
                    if (not ex or ex > today or not pay or rate is None
                            or not (cutoff <= pay <= today if cutoff
                                    else pay <= today)):
                        continue
                    qty = _qty_at(rows, dates, ex)
                    if qty > 1e-9:
                        any_event = True
                        total += rate * qty
            if any_event:
                out[tk] = round(total, 2)
    _RECV12_CACHE[cache_key] = (_time.monotonic(), out)
    return out


# ── [v2.0.9] THE DIVIDEND CASHFLOW CALENDAR — the roadmap's item 2 ───────────
#    One agenda of upcoming ex-dates + payment dates with the estimated
#    gross/net amounts per account and ticker (the external review's #2;
#    this module's own ladders + events join holds every piece).

_AGENDA_HORIZON = timedelta(days=30)   # the "próximos 30 dias" card's window
# [v2.0.16] deepseek 1 — a past-due payment (pay date passed, no
# received-check anywhere in the app) stays on the Agenda for ONE
# statement cycle reading "(pendente desde dd/mm)"; past the window it
# reads as received (the overwhelming case) and leaves the view.
_PAST_DUE_GRACE = timedelta(days=30)

def _receipt_view(entry: dict, expected_net: float) -> dict[str, Any]:
    """[v2.1.4] The registry entry's public view — the actual credit
    date + amount vs the expected (the "conferir" record), or the
    "não recebi" mark."""
    out: dict[str, Any] = {"status": str(entry.get("status") or "")}
    if entry.get("date"):
        out["date_br"] = _fmt_date(str(entry["date"]))
    if entry.get("amount") is not None:
        out["amount"] = float(entry["amount"])
        out["amount_br"] = _brl(float(entry["amount"]))
        diff = float(entry["amount"]) - float(expected_net or 0.0)
        out["diff"] = round(diff, 2)
        out["diff_br"] = _p_signed_brl(diff) if abs(diff) > 0.005 else "R$ 0,00"
    if entry.get("note"):
        out["note"] = str(entry["note"])
    return out


def agenda_report(scope: str) -> dict[str, Any]:
    """The 📅 Agenda view: every event still to COME for the held
    tickers — future ex-dates (the entitlement is still an ESTIMATE:
    the position on the ex-date is what will count, today's is the
    best guess) and past-ex/future-payment dates (the entitlement is
    FIRM, the cash has a date). Gross = rate × qty; NET = gross minus
    the 15% IRRF on JCP (the nota's line)."""
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return {"ok": True, "empty": "no_txs"}
    today = date.today().isoformat()
    # [v2.0.16] the past-due grace cutoff (deepseek 1 — see the constant)
    _past_due_cutoff = (date.today() - _PAST_DUE_GRACE).isoformat()
    user_by_id = {u["id"]: u for u in snap["users"]}
    from webui.ports import fmt_num

    # [v2.1.4] THE RECEIPT REGISTRY — the Agenda reconciliation's truth
    # (the user's rule: by DEFAULT everything the pay date passed is
    # RECEIVED — "funds went to my account"; the registry only exists
    # where the user ACTS: "conferir" (the actual date + amount) or
    # "não recebi" (missing — stays pending)).
    try:
        receipts = svc.prov_receipts()
    except Exception:
        receipts = {}

    def _row_key(acc_id: str, ticker: str, ex: str, pay: str,
                 rate: float, type_key: str) -> str:
        return "|".join((str(acc_id or ""), str(ticker or ""),
                         str(ex or ""), str(pay or ""),
                         f"{float(rate or 0):.6f}", str(type_key or "")))

    tickers: set[str] = set()
    for acc in accounts:
        for t in txs:
            if t.get("account_id") == acc["id"] and t.get("ticker"):
                tickers.add(t["ticker"])

    rows: list[dict[str, Any]] = []
    any_db = False
    for tk in sorted(tickers):
        try:
            events = _events(tk)
        except Exception:
            continue
        if events:
            any_db = True
        for ev in events:
            ex = ev.get("ex_date") or ""
            pay = ev.get("pay_date") or ""
            rate = ev.get("rate")
            if rate is None:
                continue
            future_ex = bool(ex and ex > today)
            future_pay = bool(pay and pay > today)
            # [v2.1.6] openai 1 — the grace window flag, event-scoped:
            # the per-account loop below reads it (each account's own
            # key decides its own row — see the check by the rkey).
            _grace_row = False
            if not (future_ex or future_pay):
                # [v2.0.15] openai 4 — the drop is scoped to the
                # fully-past event (ex passed AND pay passed): a PAST
                # ex-date with NO published pay date falls through to
                # the no-pay branch below (the entitlement is already
                # firm — the money is coming, the date just isn't out
                # yet). Undated events (no ex) still drop.
                # [v2.0.16] deepseek 1 — a fully-past DATED event is no
                # longer an unconditional drop: the v2.0.13
                # "(pendente desde dd/mm)" card suffix was UNREACHABLE
                # (every past-pay row was dropped before the card could
                # see it — a late payment was invisible on the one
                # screen that exists to catch it). A past-pay row now
                # stays for a 30-day GRACE window (the "pendente"
                # read — the app has no received-check, so a late
                # credit stays visible for a statement cycle); past the
                # grace window it reads as received (the overwhelming
                # case) and leaves the Agenda.
                # [v2.1.4] THE RECEIPT REGISTRY OWNS THE GRACE NOW: a
                # row the user MARKED "não recebi" NEVER drops (the
                # alarm stays until reconciled); everything else past
                # the grace window reads as received — the user's
                # default: "funds went to my account". A "conferido"
                # row lands in the RECEBIMENTOS block below (the
                # reconciliation history rides its own key).
                # [v2.1.6] openai 1 — THE SUFFIX LEAK. The v2.1.5 fix
                # matched ANY account's key sharing the same
                # ticker|ex|pay|rate|type suffix, which over-corrected:
                # the grace window is per-ROW and every row IS an
                # account row — account A's "não recebi" mark kept the
                # event alive in account B's agenda too (B never marked
                # anything; past the 30-day carência B's row should
                # read as received and leave). The check moved INTO the
                # per-account loop and consults the FULL account-scoped
                # key — each account's own marks decide each account's
                # own grace window.
                # (The v2.1.5 history: the original lookup built the
                # key with an EMPTY account id while every UI mark
                # writes the account-scoped key — the mark was
                # invisible and the row vanished even for the marking
                # account. The full-key per-account check fixes BOTH.)
                _grace_row = (not ex or pay < _past_due_cutoff)
                if pay:
                    if _grace_row:
                        _rkey0 = _row_key("§", tk, ex, pay, float(rate or 0),
                                           str(ev.get("type_key") or ""))
                        _suffix0 = "|" + _rkey0.split("|", 1)[1]
                        _any_mark = any(
                            k.endswith(_suffix0)
                            and receipts[k].get("status") in ("missing",
                                                              "confirmed")
                            for k in receipts)
                        if not _any_mark:
                            # NO account marked it — every account's row
                            # reads as received past the grace window.
                            # (When SOME account did, the per-account
                            # check below decides each row on its own
                            # key.)
                            continue
                elif not ex:
                    continue        # undated announcement — nothing to show
            if not pay:
                # [v2.0.14] deepseek 6 — an ANNOUNCED event with a future
                # ex-date but no published payment date used to vanish
                # from the Agenda entirely (the "what is coming?" view —
                # the one surface where it belongs), while the Proventos
                # KPI correctly showed it as "A receber / a anunciar".
                # The row now stays, sorted AFTER every dated row (the
                # "9999" sort key), its pay cell reading "—" with the
                # own status explaining it. The cash totals still
                # exclude it (no date to schedule money).
                # [v2.0.15] openai 4 — a PAST ex-date with no published
                # payment date stays too (the entitlement is already
                # FIRM — the position on the ex-date; Proventos' own
                # test_proventos_no_pay_date_is_pending_not_received
                # reads this case as "A receber", and the Agenda used
                # to drop it instead). Future-ex keeps the estimated
                # read (today's position is the best guess).
                if rate is None:
                    continue    # no rate, no entitlement to show
                for acc in accounts:
                    acc_txs = [t for t in txs
                               if t.get("account_id") == acc["id"]]
                    if not acc_txs:
                        continue
                    ladder = svc._ticker_ladder(acc_txs, tk)
                    if not ladder:
                        continue
                    dates_l = [r["date"] for r in ladder]
                    if future_ex:
                        qty = _qty_at(ladder, dates_l, today)
                        firm = False
                    else:
                        qty = _qty_at(ladder, dates_l, ex)
                        firm = True
                    if abs(qty) < 1e-9:
                        continue
                    is_short = qty < 0.0
                    gross = rate * qty
                    is_jcp = "jcp" in str(ev.get("type") or "").lower()
                    net = gross * (1.0 - 0.15) if is_jcp else gross
                    user = user_by_id.get(acc.get("user_id"))
                    label = " · ".join(x for x in (
                        user["name"] if user else None,
                        acc.get("name")) if x)
                    rows.append({
                        "ticker": tk,
                        "name": (snap["tickers"].get(tk)
                                 or {}).get("name") or tk,
                        "account": label,
                        "ex_br": _fmt_date(ex) if ex else "—",
                        "pay_br": "—",
                        "pay": "9999-12-31",   # sorts after dated rows
                        "ex": ex,
                        "type": ev.get("type") or "—",
                        "type_key": ev.get("type_key") or "",
                        "source": ev.get("source") or "b3",
                        "qty": qty,
                        "qty_br": fmt_num(qty, decimals=0)
                        if float(qty).is_integer() else
                        fmt_num(qty, decimals=2),
                        "rate_br": fmt_num(rate,
                                           decimals=4 if rate < 1 else 2),
                        "rate": float(rate),
                        "net": round(net, 2),
                        "gross_br": _brl(gross),
                        "net_br": _brl(net),
                        "firm": firm,
                        "short": is_short,
                        "no_pay_date": True,
                        "status": (
                            "direito garantido — pagamento a anunciar "
                            "(a data com já passou; a posição da data "
                            "com é o que vale)"
                            if firm else
                            "anunciado — data de pagamento a definir; a "
                            "posição na data com é o que valerá"),
                    })
                continue
            for acc in accounts:
                acc_txs = [t for t in txs
                           if t.get("account_id") == acc["id"]]
                if not acc_txs:
                    continue
                ladder = svc._ticker_ladder(acc_txs, tk)
                if not ladder:
                    continue
                dates = [r["date"] for r in ladder]
                if future_ex:
                    qty = _qty_at(ladder, dates, today)
                    firm = False
                else:
                    qty = _qty_at(ladder, dates, ex)
                    firm = True
                if abs(qty) < 1e-9:
                    continue    # this account holds nothing
                # [v2.1.6] openai 1 — THE PER-ACCOUNT GRACE. The event is
                # fully past the 30-day carência and at least one account
                # marked it; THIS account's own key decides its own row
                # (the suffix pre-filter above only proved SOMEONE did).
                # An account without its own "missing"/"confirmed" mark
                # reads its row as received and leaves the Agenda.
                if _grace_row:
                    _acc_st = ((receipts.get(_row_key(
                        acc["id"], tk, ex, pay, float(rate),
                        str(ev.get("type_key") or ""))) or {}
                    ).get("status"))
                    if _acc_st not in ("missing", "confirmed"):
                        continue
                # [v2.0.10] SIGNED quantity (minimax 6 + openai 1.2): a
                # short position's distribution is a LIABILITY — the
                # agenda books it as an "A pagar" row (negative, red in
                # the table) instead of silently dropping it (the old
                # max(0, …) clamp made the obligation invisible and "A
                # receber" understated it).
                is_short = qty < 0.0
                gross = rate * qty
                is_jcp = "jcp" in str(ev.get("type") or "").lower()
                net = gross * (1.0 - 0.15) if is_jcp else gross
                user = user_by_id.get(acc.get("user_id"))
                label = " · ".join(x for x in (
                    user["name"] if user else None, acc.get("name")) if x)
                # [v2.1.4] the row's own KEY — the deterministic
                # account|ticker|ex|pay|rate|type identity the receipt
                # registry keys on ("conferir"/"não recebi" post it).
                rkey = _row_key(acc["id"], tk, ex, pay, float(rate),
                                str(ev.get("type_key") or ""))
                _rec = receipts.get(rkey)
                rows.append({
                    "ticker": tk,
                    "name": (snap["tickers"].get(tk) or {}).get("name") or tk,
                    "account": label,
                    "account_id": acc["id"],
                    "key": rkey,
                    "ex_br": _fmt_date(ex) if ex else "—",
                    "pay_br": _fmt_date(pay),
                    "pay": pay,
                    "ex": ex,
                    "type": ev.get("type") or "—",
                    "type_key": ev.get("type_key") or "",
                    "source": ev.get("source") or "b3",
                    "qty": qty,
                    "qty_br": fmt_num(qty, decimals=0)
                    if float(qty).is_integer() else
                    fmt_num(qty, decimals=2),
                    "rate_br": fmt_num(rate, decimals=4 if rate < 1 else 2),
                    "rate": float(rate),
                    "net": round(net, 2),
                    "gross_br": _brl(gross),
                    "net_br": _brl(net),
                    "firm": firm,
                    "short": is_short,
                    "receipt": (_receipt_view(_rec, net)
                                if _rec else None),
                    "status": (
                        ("A PAGAR — short na data com (quem vende a "
                         "descoberto paga o provento)") if is_short else
                        ("🚨 NÃO recebido — marcado por você (veja os "
                         "recebimentos abaixo)"
                         if _rec and _rec.get("status") == "missing" else
                         ("direito garantido — pagamento pendente"
                          if firm else "estimado — posição na data com"))),
                })
    rows.sort(key=lambda r: (r["pay"], r["ticker"], r["account"]))

    # [v2.1.4] THE RECEBIMENTOS SPLIT — the user's default owns the read
    # now: a dated row whose payment date PASSED is RECEIVED by default
    # ("funds went to my account") and leaves the upcoming table for
    # the 📥 RECEBIMENTOS block (presumed ✓ · or the user's own
    # "conferido" record with the actual date + amount + the diff). A
    # row the user MARKED "não recebi" stays in the upcoming table (the
    # alarm) until it is reconciled. The block keeps the last 30 days
    # of presumed receipts + every confirmed record (the history).
    # the ex-date guard: a FUTURE ex-date with a past announced pay
    # date is the pay-before-ex anomaly some sources publish — the
    # entitlement has not even been decided (the position on the
    # data com), so it stays PENDING in the Agenda (the "(pendente)"
    # read), never "received".
    received_rows = [r for r in rows
                     if not r.get("no_pay_date") and not r.get("short")
                     and r.get("pay", "9999") < today
                     and (not r.get("ex") or r.get("ex") <= today)
                     and (r.get("receipt") or {}).get("status") != "missing"]
    received_rows.sort(key=lambda r: (r["pay"], r["ticker"], r["account"]),
                       reverse=True)
    # [v2.1.5] openai 14 — the RECEBIDO (30d) KPI reads the COMPLETE
    # set (the old code truncated to 50 BEFORE the KPI math — a busy
    # book undercounted its own receipts) and the 30-day window keys
    # on the ACTUAL credit date for confirmed records (the expected
    # pay date used to move a late-credited payment out of the window
    # it actually landed in).
    def _credit_date(r: dict) -> str:
        rec = r.get("receipt") or {}
        if rec.get("status") == "confirmed" and rec.get("date"):
            return str(rec["date"])
        return str(r.get("pay") or "")
    _recv30_all_full = [r for r in received_rows
                        if _past_due_cutoff <= _credit_date(r)]
    received_rows = received_rows[:50]
    _received_keys = {r["key"] for r in received_rows}
    rows = [r for r in rows
            if r.get("no_pay_date") or r.get("short")
            or r.get("pay", "9999") >= today
            or r.get("ex", "") > today
            or (r.get("receipt") or {}).get("status") == "missing"]

    # [v2.0.14] The no-pay-date rows (deepseek 6) sit AFTER every dated
    # row (their "9999" key) but do NOT enter the cash totals — the
    # receivable/payable sums stay a schedule-of-money read; the
    # no-date rows are announcements, and the Proventos view already
    # counts them in "A receber".
    dated = [r for r in rows if not r.get("no_pay_date")]

    # [v2.0.10] Receivable and payable split — the shorts' obligations
    # no longer net silently inside "A receber" (openai 1.2's minimal
    # fix: show receivable and payable totals separately).
    total_recv = math.fsum(r["net"] for r in dated if not r.get("short"))
    total_pay = math.fsum(-r["net"] for r in dated if r.get("short"))
    horizon = (date.today() + _AGENDA_HORIZON).isoformat()
    # [v2.0.17] openai 2 + mistral H-O1 — the grace window keeps
    # past-due rows inside ``dated`` (they belong in A receber and in
    # the próximo-pagamento card with the "(pendente desde dd/mm)"
    # suffix), but a FORWARD-looking card counts them only from
    # TODAY: a payment 20 days past is not money "marcado para os
    # próximos 30 dias" — the old upper-bound-only read leaked the
    # overdue chunk into the 30-day total.
    next30_net = math.fsum(r["net"] for r in dated
                          if not r.get("no_pay_date")
                          and today <= r["pay"] <= horizon)
    # [v2.0.13] The "próximo pagamento" card (minimax's old suggestion,
    # re-ranked by this round): the table's first row — date + ticker +
    # líquido of the NEXT payment — is the one-glance answer a daily
    # investor wants; the aggregate cards never named it.
    # [v2.0.14] claude 6 — the card now aggregates EVERY row that shares
    # the first (pay, ticker): the same distribution held in two accounts
    # (or a user-wide scope spanning them) used to show only the first
    # account's líquido, understating the headline; the card shows the
    # summed líquido + the account count rides the tooltip. And mistral
    # E-S2 — a past-due pending payment (pay < today) reads its own
    # "(pendente desde dd/mm)" suffix, so an overdue receivable doesn't
    # dress as a future one.
    next_group = [r for r in dated if not r.get("short")][:1]
    next_row = next_group[0] if next_group else None
    next_value: str = "—"
    next_tip = ("Nenhum pagamento a receber agendado (shorts pagam — "
                "veja A pagar).")
    if next_row:
        group = [r for r in dated
                 if not r.get("short")
                 and r["pay"] == next_row["pay"]
                 and r["ticker"] == next_row["ticker"]]
        net_sum = math.fsum(r["net"] for r in group)
        # [v2.0.20] the user's ask — "make it display just the date of
        # next provento": the value reads the DATE only (the value and
        # the ticker ride the tooltip; the table below already carries
        # the full line).
        past_due = next_row["pay"] < today
        next_value = next_row["pay_br"] + (" (pendente)" if past_due else "")
        next_tip = (f"Próximo pagamento a RECEBER: {next_row['pay_br']} — "
                    f"líquido estimado {_brl(net_sum)} de "
                    f"{next_row['ticker']}"
                    + (f", {len(group)} conta(s)"
                       if len(group) > 1 else "")
                    + (" — a data já passou sem o crédito; o valor "
                       "permanece em A receber até o pagamento."
                       if past_due else "")
                    + ".")
    else:
        # [v2.0.15] deepseek 3 — a book whose only coming events are
        # ANNOUNCEMENTS (no published payment date) used to read the
        # empty card ("Nenhum…") while the table right below showed the
        # event — the card now names the first announcement instead.
        # [v2.0.16] mistral G-O1 — "first" means the EARLIEST com-date,
        # not ann[0]: every no-pay row shares the "9999-12-31" sort key,
        # so the table's own order (ticker, account) made the card name
        # the alphabetically-first ticker while a genuinely sooner
        # com-date from another ticker read as later.
        ann = [r for r in rows if r.get("no_pay_date")
               and not r.get("short")]
        if ann:
            a = min(ann, key=lambda r: r.get("ex") or "")
            n_ann = len(ann)
            next_value = (f"a anunciar · {a['ticker']} · com "
                          f"{a['ex_br']}")
            next_tip = ("Nenhum pagamento com data publicada — o próximo "
                        "evento é um anúncio sem data de pagamento "
                        "(ex " + a["ex_br"] + "); "
                        + (f"{n_ann} evento(s) nesse caso; "
                           if n_ann > 1 else "")
                        + "o valor entra em A receber quando a data "
                          "for publicada.")
    kpis = [
        {"label": "Eventos futuros", "value": str(len(rows)),
         "tooltip": "Eventos com data de pagamento futura para os tickers "
                    "que este escopo mantém hoje (data com futura OU data "
                    "com passada com pagamento pendente) — inclui os "
                    "anunciados sem data de pagamento (últimas linhas)."},
        {"label": "Próximo pagamento",
         "value": next_value,
         "tooltip": next_tip},
        {"label": "A receber (líquido)",
         "value": _brl(total_recv) if rows else _brl(0.0),
         "tooltip": "Soma do valor LÍQUIDO estimado dos eventos futuros "
                    "(JCP já descontando o IRRF de 15%) — SÓ posições "
                    "compradas."},
        {"label": "Próximos 30 dias",
         "value": _brl(next30_net) if next30_net else "—",
         "tooltip": "O líquido estimado com pagamento marcado para os "
                    "próximos 30 dias."},
    ]
    if total_pay > 0.009:
        kpis.append({"label": "A pagar (shorts, líquido)",
                     "value": _brl(total_pay),
                     "tooltip": "Proventos que as posições VENDIDAS A "
                                "DESCOBERTO deste escopo terão que PAGAR "
                                "nas datas com futuras (JCP líquido do "
                                "IRRF) — obrigação, não recebimento."})
    # [v2.1.4] THE RECEBIDO KPI — the last 30 days' credits (presumed by
    # default; the user's "conferido" amounts when recorded — the
    # actual wins). The grace window is the reconcile workflow now.
    # [v2.1.5] openai 14 — the window rides the FULL set + the ACTUAL
    # credit date (see _recv30_all_full above), never the truncated
    # display list keyed on the expected pay date.
    _recv30 = [r for r in _recv30_all_full
               if _past_due_cutoff <= _credit_date(r)
               and (r.get("receipt") or {}).get("amount") is not None]
    if _recv30_all_full:
        kpis.append({
            "label": "Recebido (30d)",
            "value": _brl(math.fsum(
                (r["receipt"]["amount"] if (r.get("receipt") or {})
                 .get("amount") is not None else r["net"])
                for r in _recv30_all_full)),
            "tooltip": "Os créditos dos últimos 30 dias — RECEBIDO por "
                       "padrão (o valor esperado; o valor CONFERIDO "
                       "quando você registrou o que caiu de verdade). "
                       f"{len(_recv30)} de {len(_recv30_all_full)} "
                       "conferido(s) — confira na 📥 agenda de "
                       "recebimentos abaixo."})

    notes = [
        "Data com futura ⇒ a quantidade é a posição ATUAL (estimada — o "
        "que conta é a posição na data com); data com passada ⇒ a "
        "quantidade é a posição NA data com (direito garantido).",
        "JCP: o líquido desconta o IRRF de 15%; dividendo já é líquido.",
        # [v2.0.14] deepseek 6 — the no-date rows ARE on the Agenda now.
        "Linhas com pagamento em \"—\": eventos anunciados (data com "
        "futura) cuja data de pagamento o pagador ainda não publicou — "
        "entram nos totais quando a data sair.",
    ]
    if not any_db:
        notes.insert(0, "Sem eventos no dividends.db — sincronize a fonte "
                        "dividendos (B3) e a ddm-dividends (agenda) na "
                        "página Sincronização.")

    # ── [v2.1.5] THE PREVISÃO DE CAIXA — the calendário the user asked
    # for: "every expected dividend/JCP/FII payment in the next 30/60/90
    # days with the entitled quantity and the paid/pending status
    # (firm/estimado flagged), per account" — one table answering
    # "when does money land in the next quarter, and how much". The
    # same agenda rows (one payload, a new subtab's read): the dated
    # rows sorted by payment date + the 30/60/90 window KPIs.
    def _fc_row(r: dict) -> dict:
        rec = r.get("receipt") or {}
        # [v2.1.14] mistral proposal 4 — "dinheiro em N dias": the days
        # from TODAY to the pay date (the planning read — when does cash
        # land — without mental arithmetic per row). "sem data" rows
        # (the 9999 sentinel) carry no_pay_date and sort last (the
        # existing pay-asc sort already puts them there).
        _pay = r.get("pay")
        _no_date = bool(r.get("no_pay_date")) \
            or (not _pay) or str(_pay).startswith("9999")
        _days: int | None = None
        if not _no_date and _pay:
            try:
                _days = (date.fromisoformat(str(_pay)[:10])
                         - date.today()).days
            except ValueError:
                _days = None
        # [v2.1.11] the DPA chip payload (the user's ask: "apply DPA
        # column the DPA color scheme") — the same salmon → blues
        # range every proventos table wears, computed server-side from
        # the raw rate (single source of truth).
        try:
            from skills._colors.dpa import dpa_range_color
            _dpa = dpa_range_color(r.get("rate"))
        except Exception:
            _dpa = {"bg": "", "color": "", "range": "-"}
        return {
            "pay": r.get("pay"), "pay_br": r.get("pay_br"),
            "ex_br": r.get("ex_br"),
            "days_to_pay": _days,
            "no_pay_date": _no_date,
            "ticker": r.get("ticker"), "name": r.get("name"),
            "type": r.get("type"), "type_key": r.get("type_key"),
            "account": r.get("account"),
            "qty_br": r.get("qty_br"), "qty": r.get("qty"),
            "rate_br": r.get("rate_br"),
            "rate": r.get("rate"), "dpa": _dpa,
            "gross_br": r.get("gross_br"), "net_br": r.get("net_br"),
            "net": r.get("net"), "firm": r.get("firm"),
            "short": bool(r.get("short")),
            "status": r.get("status"),
            "receipt_status": (rec.get("status") or None),
        }
    # [v2.1.14] THE FORECAST CARRIES THE "SEM DATA" ROWS TOO (the
    # roadmap: "'sem data' events sorted last and flagged"): the old
    # `_fc_row(r) for r in dated` built the table from the DATED rows
    # only — an announced event whose pay date the payer never
    # published vanished from the Previsão table entirely (it rides
    # the Agenda's own rows but never the cash forecast, the table the
    # user plans with). The pay-asc sort already puts the 9999 sentinel
    # last; the 30/60/90 windows' date guards already exclude it; the
    # client's no_pay_date badge + last-sort finally have rows to
    # paint. Shorts still ride (their debit IS the forecast).
    _fc_all = [_fc_row(r) for r in rows]
    _fc_all.sort(key=lambda r: (str(r.get("pay") or "9999"),
                                str(r.get("ticker") or ""),
                                str(r.get("account") or "")))
    _fc_windows = {}
    for _wd in (30, 60, 90):
        _horizon = (date.today() + timedelta(days=_wd)).isoformat()
        _in = [r for r in _fc_all
               if not r.get("short")
               and today <= str(r.get("pay") or "9999") <= _horizon]
        _fc_windows[str(_wd)] = {
            "days": _wd,
            "count": len(_in),
            "net": round(math.fsum(r["net"] for r in _in), 2),
            "net_br": _brl(math.fsum(r["net"] for r in _in)),
            "firm": sum(1 for r in _in if r.get("firm")),
        }
    _fc_overdue = [r for r in _fc_all
                   if not r.get("short")
                   and str(r.get("pay") or "9999") < today]
    forecast = {
        "rows": _fc_all[:150],
        "rows_total": len(_fc_all),
        "windows": _fc_windows,
        "overdue": {
            "count": len(_fc_overdue),
            "net": round(math.fsum(r["net"] for r in _fc_overdue), 2),
            "net_br": _brl(math.fsum(r["net"] for r in _fc_overdue)),
        },
    }

    return {
        "ok": True,
        "empty": None if rows else "no_rows",
        "scope_label": _scope_label(snap, scope),
        "kpis": kpis,
        "rows": rows[:200],
        "rows_total": len(rows),
        # [v2.1.4] the RECEBIMENTOS block — the last 30 days' presumed
        # receipts + every confirmed record (the reconciliation
        # workflow: ✓ conferir / 🚨 não recebi / ↩ presumir).
        "received": [{
            "key": r["key"],
            "ticker": r["ticker"],
            "name": r["name"],
            "account": r["account"],
            "ex_br": r["ex_br"],
            "pay_br": r["pay_br"],
            "pay": r["pay"],
            "firm": r["firm"],
            "type": r["type"],
            "type_key": r["type_key"],
            "qty_br": r["qty_br"],
            "rate_br": r["rate_br"],
            "net_br": r["net_br"],
            "net": r["net"],
            "receipt": r.get("receipt"),
        } for r in received_rows],
        # [v2.1.5] the 🪙 Proventos "Previsão" subtab — the cash
        # calendar (30/60/90-day windows, firm vs estimado, per
        # account).
        "forecast": forecast,
        # [v2.0.11] the Tipo badge palette (the user's ask: the Agenda's
        # ticker + Tipo columns wear the schemes).
        "type_colors": _prov_palette(),
        "notes": notes,
    }


def projection_12m(scope: str) -> dict[str, Any]:
    """[v2.1.14] qwen v2.1.13 review — THE RECURRING-INCOME 12-MONTH
    PROJECTION (the 📅 Agenda's 📊 Projeção 12m tab + the Painel card).

    Per-position payment-pattern history → projected monthly income:
    for every held ticker, the split-adjusted rates it paid in each
    CALENDAR month (the seasonality the company's own pattern carries)
    drive next year's monthly projection at TODAY's quantity:

    * base  = current qty × mean historical rate for that month-of-year;
    * low   = current qty × min observed rate (0 when the month never
              paid — an honest floor, not a fabricated one);
    * high  = current qty × max observed rate;
    * a FIRM future event already announced (the agenda's dated rows)
              REPLACES the pattern for that month (known beats pattern).

    Income types only (div/jcp/rend — restituição is return OF capital,
    not income; the projection answers "renda", same rule the
    Proventos TTM reads wear this round). Every number is a PATTERN
    estimate, not a guarantee — the note says so.
    """
    from webui.services.proventos import ProventosService, \
        _split_adjusted_rate

    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    account_ids = {a["id"] for a in accounts}
    today = date.today()

    held: dict[str, float] = {}
    for acc in accounts:
        acc_txs = [t for t in snap["txs"]
                   if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw, _shorts = svc._replay_for(acc["id"], acc_txs,
                                       rev=snap["rev"])
        for tk, pos in raw.items():
            held[tk] = held.get(tk, 0.0) + pos.get("qty", 0.0)
    # Income rides LONG positions only (a short PAYS the distribution —
    # a different sign the income projection deliberately doesn't mix).
    held = {tk: q for tk, q in held.items() if q > 1e-9}
    if not held:
        return {"ok": True, "empty": "no_positions",
                "scope_label": _scope_label(snap, scope),
                "note": "Sem posições compradas neste escopo — nada a "
                        "projetar."}

    prov = ProventosService()

    # The 12 projection months (current month + 11 forward — the month
    # in course can still pay).
    months: list[tuple[int, int]] = []
    _y, _m = today.year, today.month
    for i in range(12):
        _yy, _mm = _y + ((_m - 1 + i) // 12), ((_m - 1 + i) % 12) + 1
        months.append((_yy, _mm))
    labels = [f"{_mm:02d}/{_yy}" for _yy, _mm in months]

    # Per ticker: {month-of-year: [split-adjusted rates]} from history +
    # the firm future events (announced pay dates inside the window).
    per_ticker_month: dict[str, dict[int, list[float]]] = {}
    firm_events: dict[tuple[int, int], dict[str, float]] = {}
    # [v2.1.15] the announced-but-undated pool (the payload's own note —
    # never a fabricated month)
    undated_br = 0.0
    for tk in sorted(held):
        hist: dict[int, list[float]] = {}
        try:
            events = prov.events_for(tk, offline=True)
        except Exception:
            events = []
        for e in events or []:
            if e.get("type_key") not in ("div", "jcp", "rend"):
                continue
            rate = e.get("rate")
            if rate is None:
                continue
            # [v2.1.14] split-adjusted (the integrity round's chain) —
            # a 2020 pre-split rate must not read 3× today's share.
            rate = _split_adjusted_rate(tk, e.get("ex_date"), rate)
            if rate is None or rate <= 0:
                continue
            # [v2.1.15] openai P2 (the v2.1.14 review) — THE PAY-DATE
            # RULE: a firm event's month is its PAY date, never its
            # ex-date (the cash-receipt month is what a projection
            # answers). An announced event with NO pay date stays
            # UNDATED — its money rides the payload's undated note
            # instead of a fabricated month.
            d = str(e.get("pay_date") or "")[:10]
            if d:
                try:
                    dt = date.fromisoformat(d)
                except ValueError:
                    dt = None
            else:
                dt = None
            if dt is None:
                # announced but pay-date-less: today's quantity is the
                # honest basis for the note (the same qty the grid
                # carries); only FUTURE events count as announced.
                _ex = str(e.get("ex_date") or "")[:10]
                if not _ex or _ex >= today.isoformat():
                    undated_br += held.get(tk, 0.0) * float(rate)
                continue
            if dt >= today:
                # FIRM future event (announced, pay-dated) — known
                # beats pattern.
                if dt <= date(months[11][0], months[11][1], 28) \
                        or (dt.year, dt.month) in set(months):
                    key = (dt.year, dt.month)
                    firm_events.setdefault(key, {})
                    firm_events[key][tk] = \
                        firm_events[key].get(tk, 0.0) + float(rate)
                continue
            hist.setdefault(dt.month, []).append(float(rate))
        per_ticker_month[tk] = hist

    # The projection grid.
    base: list[float] = []
    low: list[float] = []
    high: list[float] = []
    monthly_detail: list[dict] = []
    for (yy, mm) in months:
        b = l = h = 0.0
        firm_total = 0.0
        pattern_total = 0.0
        n_obs = 0
        contrib: dict[str, float] = {}
        firm = firm_events.get((yy, mm), {})
        for tk, qty in held.items():
            if tk in firm:
                v = qty * firm[tk]
                firm_total += v
            else:
                rates = per_ticker_month.get(tk, {}).get(mm, [])
                if rates:
                    v = qty * (sum(rates) / len(rates))
                    l += qty * min(rates)
                    h += qty * max(rates)
                    pattern_total += v
                    n_obs += len(rates)
                else:
                    v = 0.0
            if v > 0:
                contrib[tk] = v
        b = sum(contrib.values())
        # [v2.1.15] openai P2 — the month's STATUS: firm = all the
        # money is announced; pattern = nothing announced; mixed =
        # both (the old single "firm" bool painted a whole month
        # "anunciado" when ONE ticker was announced while the rest
        # still read the pattern).
        if firm_total > 0 and pattern_total > 0:
            status = "mixed"
        elif firm_total > 0:
            status = "firm"
        else:
            status = "pattern"
        # The firm money is KNOWN — it enters the band at its exact
        # value; only the pattern money carries its min/max band.
        _lo = firm_total + l
        _hi = firm_total + h
        if b <= 0:
            _lo = _hi = 0.0
        base.append(round(b, 2))
        low.append(round(min(_lo, b), 2))
        high.append(round(max(_hi, b), 2))
        monthly_detail.append({
            "label": f"{mm:02d}/{yy}", "base_br": _brl(b),
            "low_br": _brl(min(_lo, b)), "high_br": _brl(max(_hi, b)),
            # the v2.1.14 bool stays for older readers — True only when
            # the WHOLE month is announced now
            "firm": status == "firm",
            "status": status,
            "firm_br": _brl(firm_total) if firm_total > 0 else None,
            "pattern_br": _brl(pattern_total) if pattern_total > 0
            else None,
            "n_obs": n_obs,
            "top": sorted(
                ((tk, round(v, 2)) for tk, v in contrib.items()),
                key=lambda x: -x[1])[:3],
        })

    total_12 = round(math.fsum(base), 2)
    best = max(monthly_detail, key=lambda d: _num(d["base_br"]))
    worst = min(monthly_detail, key=lambda d: _num(d["base_br"]))

    # Per-ticker contribution table.
    tk_total: dict[str, float] = {}
    for tk in sorted(held):
        t = 0.0
        for (yy, mm) in months:
            firm = firm_events.get((yy, mm), {})
            if tk in firm:
                t += held[tk] * firm[tk]
            else:
                rates = per_ticker_month.get(tk, {}).get(mm, [])
                if rates:
                    t += held[tk] * (sum(rates) / len(rates))
        tk_total[tk] = round(t, 2)
    rows = [[
        tk,
        fmt_num(held[tk], 0),
        _brl(tk_total[tk]),
        (f"{(tk_total[tk] / total_12 * 100):.1f}%".replace(".", ",")
         if total_12 > 1e-9 else "—"),
    ] for tk in sorted(tk_total, key=lambda k: -tk_total[k]) if
        tk_total[tk] > 0.0]

    return {
        "ok": True,
        "scope_label": _scope_label(snap, scope),
        "kpis": [
            {"label": "Renda projetada 12m",
             "value": _brl(total_12),
             "tooltip": "Soma dos 12 meses projetados (base = padrão "
                        "histórico por mês do ano, quantidade atual)."},
            {"label": "Média mensal",
             "value": _brl(total_12 / 12 if total_12 else 0),
             "tooltip": "Total 12m ÷ 12."},
            {"label": "Melhor mês",
             "value": f"{best['label']} · {best['base_br']}",
             "tooltip": "O mês com a maior renda projetada (base)."},
            {"label": "Pior mês",
             "value": f"{worst['label']} · {worst['base_br']}",
             "tooltip": "O mês com a menor renda projetada (base)."},
        ],
        "chart": {
            "labels": labels,
            "datasets": [
                {"label": "Base (padrão)", "data": base},
                {"label": "Piso (mín. histórico)", "data": low,
                 "dash": True},
                {"label": "Teto (máx. histórico)", "data": high,
                 "dash": True},
            ],
        },
        "monthly": monthly_detail,
        "by_ticker": {"columns": ["Ticker", "Quantidade",
                                  "Renda 12m (est.)", "Parte"],
                      "rows": rows},
        "note": ("Projeção de PADRÃO: histórico de pagamentos por mês do "
                 "ano × quantidade atual (DPA ajustado por "
                 "desdobramentos); eventos já anunciados substituem o "
                 "padrão no mês. Não é garantia — é o planejamento "
                 "honesto de quem a carteira já pagou. O piso/teto é o "
                 "MÍNIMO/MÁXIMO OBSERVADO no histórico — faixa de "
                 "evidência, não intervalo estatístico."),
        "undated_br": (round(undated_br, 2) if undated_br > 0
                       else None),
        "undated_note": (
            f"{_brl(undated_br)} anunciados SEM data de pagamento — "
            "aguardando a data para entrar no mês certo (não alocados "
            "em nenhum mês acima)."
            if undated_br > 0 else None),
    }


def _num(brl_str: str) -> float:
    """'R$ 1.234,56' → 1234.56 (the monthly_detail comparator)."""
    try:
        return float(str(brl_str).replace("R$", "").replace(".", "")
                     .replace(",", ".").strip() or 0)
    except ValueError:
        return 0.0


def position_detail(scope: str, ticker: str) -> dict[str, Any]:
    """One ticker's full story in the scope: per-account PM ladder +
    merged position + live quote + the proventos it paid."""
    svc = portfolio_service()
    snap = svc._snapshot()
    tk = (ticker or "").strip().upper()
    accounts = _scope_accounts(snap, scope)
    account_ids = {a["id"] for a in accounts}
    user_by_id = {u["id"]: u for u in snap["users"]}

    txs = [t for t in snap["txs"]
           if t.get("account_id") in account_ids
           and (t.get("ticker") or "").upper() == tk]
    if not txs:
        return {"ok": False, "_error": "Nenhuma transação deste ticker "
                                       "neste escopo.", "status": 404}

    ladders = []
    merged = {"qty": 0.0, "cost": 0.0, "realized": 0.0}
    for acc in accounts:
        acc_txs = [t for t in snap["txs"] if t.get("account_id") == acc["id"]]
        rows = svc._ticker_ladder(acc_txs, tk)
        if not rows:
            continue
        raw = svc._replay_for(
            acc["id"], acc_txs, rev=snap["rev"])[0].get(tk)
        if raw:
            merged["qty"] += raw["qty"]
            merged["cost"] += raw["qty"] * raw["pm"]
            merged["realized"] += raw["realized"]
        user = user_by_id.get(acc.get("user_id"))
        ladders.append({
            "account": " · ".join(x for x in (
                user["name"] if user else None, acc.get("name")) if x),
            "rows": rows,
        })

    svc._refresh_quotes({tk})
    q = svc._quote(tk)
    price = q.get("close") if q else None
    value = price * merged["qty"] if price is not None else None
    meta = snap["tickers"].get(tk) or {}

    # The ticker's proventos (same join, one ticker).
    today = date.today().isoformat()
    prov_rows = []
    for ev in _events(tk):
        ex = ev.get("ex_date") or ""
        rate = ev.get("rate")
        if not ex or ex > today or rate is None:
            continue
        entitled = math.fsum(
            max(0.0, _qty_at(l["rows"], [r["date"] for r in l["rows"]], ex))
            for l in ladders)
        if entitled < 1e-9:
            continue
        prov_rows.append({
            "ex": ex,
            "ex_br": _fmt_date(ex),
            "pay_br": _fmt_date(ev.get("pay_date") or "") or None,
            "type": ev.get("type") or "—",
            "rate_br": fmt_num(rate, decimals=4 if rate < 1 else 2),
            "qty_br": fmt_num(entitled, decimals=0)
            if float(entitled).is_integer() else
            fmt_num(entitled, decimals=2),
            "valor": round(rate * entitled, 2),
            "valor_br": _brl(rate * entitled),
            # [v2.0.10] same no-pay honesty as the report: a missing
            # payment date is NOT "received" — it stays future (pending).
            "future": (not ev.get("pay_date")
                       or ev["pay_date"] > today),
        })
    prov_rows.sort(key=lambda r: r["ex"], reverse=True)

    # [v2.2.0.2] THE THESIS (the roadmap item: "a note + target price
    # per ticker in the drawer, with 'distance to target %'") — the
    # store's per-ticker meta carries note + target; the drawer shows
    # both beside the position, the distance to target reads against
    # the CURRENT price (green when the price is BELOW a buy-side
    # target — the discount left to run).
    thesis_note = str(meta.get("note") or "")
    thesis_target = meta.get("target")
    try:
        thesis_target = (float(thesis_target)
                         if thesis_target not in (None, "", 0) else None)
    except (TypeError, ValueError):
        thesis_target = None
    target_dist = None
    if thesis_target and price and price > 0:
        # the FRACTION — _pct_br does its own ×100
        target_dist = price / thesis_target - 1.0

    pm = merged["cost"] / merged["qty"] if abs(merged["qty"]) > 1e-9 else None
    prov_total = math.fsum(
        r.get("valor", 0.0) for r in prov_rows if not r["future"])
    # [v2.1.10] the adjusted-cost pair the drawer shows beside the PM —
    # PM ajustado = PM − (proventos recebidos ÷ quantidade); the yield
    # rides the ADJUSTED cost (the shares' real cost after the payback).
    pm_adj = (pm - prov_total / merged["qty"]
              if pm is not None and merged["qty"] > 1e-9
              and prov_total > 0
              and merged["cost"] - prov_total > 1e-9 else None)
    yoc_adj = (prov_total / (merged["cost"] - prov_total)
               if pm_adj is not None
               and (merged["cost"] - prov_total) > 1e-9 else None)
    return {
        "ok": True,
        "ticker": tk,
        "name": meta.get("name") or (q.get("name") if q else "") or tk,
        "sector": meta.get("sector") or "—",
        "qty_br": fmt_num(merged["qty"], decimals=0)
        if float(merged["qty"]).is_integer() else
        fmt_num(merged["qty"], decimals=2),
        "short": merged["qty"] < -1e-9,
        "pm_br": fmt_num(pm, decimals=4 if (pm or 0) < 1 else 2)
        if pm is not None else None,
        "pm_adj_br": fmt_num(pm_adj, decimals=4 if (pm_adj or 0) < 1 else 2)
        if pm_adj is not None else None,
        "yoc_adj_pct": _pct_br(yoc_adj * 100.0) if yoc_adj else None,
        "cost_br": _brl(merged["cost"]) if abs(merged["cost"]) > 1e-9 else None,
        "price_br": fmt_num(price, decimals=4 if (price or 0) < 1 else 2)
        if price is not None else None,
        "value_br": _brl(value) if value is not None else None,
        "realized_br": _brl(merged["realized"]),
        "ladders": ladders,
        # [v2.2.0.2] the thesis riders
        "thesis": {
            "note": thesis_note,
            "target": thesis_target,
            "target_br": (fmt_num(thesis_target,
                                  decimals=4 if thesis_target < 1 else 2)
                          if thesis_target else None),
            "target_dist_pct": _pct_br(target_dist)
            if target_dist is not None else None,
        },
        "proventos": prov_rows[:60],
        "proventos_total": round(prov_total, 2),
        "proventos_total_br": _brl(prov_total),
    }


# ── [v2.1.5] 🏢 CENTRAL DE EVENTOS CORPORATIVOS — the audit timeline ─────────
#    The user's ask: "one audit timeline of splits/groupings/bonuses/
#    inplits/rights with before/after qty+PM, cost-basis preservation
#    check and warnings for suspicious factors" — the corp txs the
#    engine already replays (its own math is the audit), surfaced as
#    the list you can hand your accountant.

_CORP_LABEL = {
    "split": "Desdobramento",
    "group": "Grupamento",
    "bonus": "Bonificação",
    "inplit": "Grupamento com troca de ticker",
    "rights": "Direitos de subscrição",
}


def corp_events_report(scope: str) -> dict[str, Any]:
    """Every corporate action that touched this scope's PM — one row
    per event: what it was, the qty/PM before → after, the custo total
    preservation check, and the warnings (a factor that breaks the
    cost invariance is a wrong-factor entry; a corp on a flat position
    is a no-op that deserves a look)."""
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return {"ok": True, "empty": "no_txs"}
    user_by_id = {u["id"]: u for u in snap["users"]}

    # the (account, ticker) pairs that own corp txs — plus the inplit
    # TARGET tickers (their arrival is part of the story)
    pairs: set[tuple[str, str]] = set()
    for t in txs:
        if t.get("type") != "corp":
            continue
        aid = t.get("account_id") or ""
        pairs.add((aid, str(t.get("ticker") or "").upper()))
        if t.get("action") == "inplit" and t.get("new_ticker"):
            pairs.add((aid, str(t.get("new_ticker") or "").upper()))
    if not pairs:
        return {"ok": True, "empty": "no_events",
                "scope_label": _scope_label(snap, scope), "rows": [],
                "notes": ["Nenhum evento corporativo registrado — os "
                          "desdobramentos/grupamentos/bonificações que "
                          "você registrar nas transações aparecem aqui."]}

    rows: list[dict[str, Any]] = []
    for aid, tk in sorted(pairs):
        acc = next((a for a in accounts if a.get("id") == aid), None)
        if acc is None:
            continue
        acc_txs = [t for t in txs if t.get("account_id") == aid]
        ladder = svc._ticker_ladder(acc_txs, tk)
        if not ladder:
            continue
        user = user_by_id.get(acc.get("user_id"))
        label = " · ".join(x for x in (
            user["name"] if user else None, acc.get("name")) if x)
        prev: dict[str, Any] = {"run_qty": 0.0, "run_pm": 0.0}
        for r in ladder:
            if r.get("type") != "corp":
                prev = r
                continue
            action = str(r.get("action") or "")
            factor = r.get("factor")
            f = float(factor or 0.0)
            qb, pb = float(prev.get("run_qty") or 0.0), \
                float(prev.get("run_pm") or 0.0)
            qa, pa = float(r.get("run_qty") or 0.0), \
                float(r.get("run_pm") or 0.0)
            cost_b = qb * pb
            cost_a = qa * pa
            # the cost-preservation check: a split/group/bonus keeps
            # qty×PM invariant (rights ADD zero-cost shares on
            # purpose — its invariance is the cost itself; inplit
            # migrates it to the target ticker).
            keeps = None
            if action in ("split", "group", "bonus"):
                keeps = (abs(cost_b - cost_a)
                         <= max(0.01, abs(cost_b) * 0.005)
                         if abs(qb) > 1e-9 else None)
            warns: list[str] = []
            if action in ("split", "group", "bonus") and abs(qb) > 1e-9:
                if keeps is False:
                    warns.append("O custo total MUDOU no evento — "
                                 "confira o fator (o custo qty×PM é "
                                 "invariante em desdobramento/"
                                 "grupamento/bonificação).")
                if factor is not None and round(f, 4) != f:
                    warns.append("Fator com mais de 3 decimais — parece "
                                 "digitado; confira o comunicado.")
            if action == "rights":
                keeps = True
            if abs(qb) <= 1e-9 and action != "inplit":
                warns.append("Evento sobre posição ZERADA — não alterou "
                             "nada (confira a data/ticker).")
            ratio_br = ""
            if action == "split" and f > 0:
                ratio_br = (f"1 ação virou {fmt_num(f, decimals=2)}"
                            .replace(".", ","))
            elif action == "group" and f > 0:
                ratio_br = (f"{fmt_num(1.0 / f, decimals=2)}"
                            " viraram 1" if f < 1 else
                            fmt_num(f, decimals=2) + ":1")
            elif action == "bonus":
                ratio_br = (f"+{fmt_num((f - 1) * 100, decimals=1)}% "
                            "de graça")
            elif action == "inplit":
                ratio_br = (f"fator {fmt_num(f, decimals=4)} → "
                            + str(r.get("new_ticker") or ""))
            elif action == "rights":
                ratio_br = (f"{fmt_num(float(r.get('qty') or 0), decimals=0)}"
                            " ações a R$ 0,00")
            rows.append({
                "date": r.get("date") or "",
                "date_br": _fmt_date(str(r.get("date") or "")),
                "ticker": tk,
                "action": action,
                "action_label": _CORP_LABEL.get(action, action),
                "ratio_br": ratio_br,
                "account": label,
                "account_id": aid,
                "new_ticker": r.get("new_ticker"),
                "factor": factor,
                "qty_before": round(qb, 2),
                "pm_before": round(pb, 4),
                "qty_after": round(qa, 2),
                "pm_after": round(pa, 4),
                "qty_before_br": fmt_num(qb, decimals=0)
                if float(qb).is_integer() else fmt_num(qb, decimals=2),
                "qty_after_br": fmt_num(qa, decimals=0)
                if float(qa).is_integer() else fmt_num(qa, decimals=2),
                "pm_before_br": "R$ " + fmt_num(pb, decimals=4),
                "pm_after_br": "R$ " + fmt_num(pa, decimals=4),
                "cost_before": round(cost_b, 2),
                "cost_after": round(cost_a, 2),
                "cost_before_br": _brl(cost_b) if abs(cost_b) > 1e-9 else None,
                "cost_after_br": _brl(cost_a) if abs(cost_a) > 1e-9 else None,
                "keeps_cost": keeps,
                "warnings": warns,
                "note": r.get("note") or "",
            })
            prev = r
    rows.sort(key=lambda r: (r["date"], r["ticker"], r["account"]))
    rows.reverse()
    n_warn = sum(1 for r in rows if r["warnings"])
    return {
        "ok": True,
        "empty": None,
        "scope_label": _scope_label(snap, scope),
        "rows": rows[:200],
        "rows_total": len(rows),
        "warn_count": n_warn,
        "notes": [
            "O custo total (quantidade × PM) é INVARIANTE em "
            "desdobramento, grupamento e bonificação — a linha mostra o "
            "antes/depois e o ✓/⚠ da preservação.",
            "Fatores com muitos decimais ou eventos sobre posição zerada "
            "ganham ⚠ — confira o comunicado da empresa antes de "
            "confiar no número.",
        ],
    }


# ── [v2.1.5] SUSTENTABILIDADE DE PROVENTOS — the Carteira read ──────────────
#    The user's ask: the 🪙 Proventos "Sustentabilidade" view — every
#    currently-held payer wearing the coverage badge ("distribui dentro
#    do que ganha" vs "pagando mais do que lucra"), payout vs lucro vs
#    FCO, weighted by the position (a red badge on 2% of the book is
#    not the same as on 25%).

def sustainability_report(scope: str) -> dict[str, Any]:
    """Per-ticker payout sustainability for the currently-HELD book:
    the valuation walk's payout/cobertura numbers (cached per ticker)
    + the position weight + what each name paid in the last 12 months
    (the same memoized received-12m map the Posições column reads)."""
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return {"ok": True, "empty": "no_txs"}

    merged: dict[str, float] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw = svc._replay_for(acc["id"], acc_txs, rev=snap["rev"])[0]
        for tk, p in raw.items():
            if p.get("qty", 0.0) > 1e-9:
                merged[tk] = merged.get(tk, 0.0) + p["qty"]
    if not merged:
        return {"ok": True, "empty": "no_positions"}

    svc._refresh_quotes(set(merged))
    quotes_ok = bool(svc._quotes_ok)
    values: dict[str, float] = {}
    missing: list[str] = []
    for tk in sorted(merged):
        q = svc._quote(tk)
        px = q.get("close") if q else None
        if px is None:
            missing.append(tk)
            continue
        values[tk] = px * merged[tk]
    total_long = math.fsum(values.values())

    from webui.services.valuation import ValuationService
    vs = ValuationService()
    recv12 = received_12m_by_ticker(scope)

    # [v2.1.7] THE PAYOUT LADDER CHIP — the user's own Google-Sheets
    # conditional formatting (skills/_colors/payout.py, the same scheme
    # the Comparação grid's Payout column wears: "apply color scheme we
    # have to Payout, i believe we already created one for this").
    from skills._colors.payout import payout_range_color

    def _payout_chip(v: float | None) -> dict[str, str] | None:
        if v is None:
            return None
        try:
            c = payout_range_color(float(v))
            return {"bg": c["bg"], "color": c["color"],
                    "range": c["range"]} if c.get("bg") else None
        except Exception:
            return None

    rows: list[dict[str, Any]] = []
    any_data = False
    # [v2.1.6] THE PARALLEL WALK. One valuation ratios walk per ticker is
    # its own engine_cache scope (SQLite reads — WAL-safe in parallel),
    # and a real book holds dozens of payers: the sequential walk spent
    # ~0.5–2s per name and the 🌱 sub-tab read "⏳ Calculando" for the
    # better part of a minute on first open. Four workers cap the DB
    # contention; each ticker's payload still lands whole in its own
    # webui_payloads row (the per-ticker caches are independent).
    ordered = sorted(values.items(), key=lambda kv: -kv[1])

    def _sust_for(item: tuple[str, float]) -> dict[str, Any]:
        tk, v = item
        s = vs.sustainability(tk)
        if not isinstance(s, dict):
            s = {}
        return s

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_sust_for, ordered))
    for (tk, v), s in zip(ordered, results):
        w = v / total_long if total_long > 1e-9 else None
        has = "_error" not in s and s.get("payout") is not None
        any_data = any_data or has
        rows.append({
            "ticker": tk,
            "name": (snap["tickers"].get(tk) or {}).get("name") or tk,
            "weight": w,
            "weight_br": _pct_br(w),
            "value_br": _brl(v),
            "badge": s.get("badge"),
            "payout_br": s.get("payout_br"),
            "payout": s.get("payout"),
            # [v2.1.7] the payout-ladder chip (the user's sheets scheme)
            "payout_chip": _payout_chip(s.get("payout")),
            "cobertura_fco_br": s.get("cobertura_fco_br"),
            "lucro_liquido_br": s.get("lucro_liquido_br"),
            "fco_br": s.get("fco_br"),
            # [v2.1.7] THE TOTAL PAYOUT AMOUNT column (the user's ask:
            # "add a column after Lucro 12m to display the amount is
            # total payout") — payout × lucro, the R$ the company
            # distributed in the last 12 months (the DVA total read
            # through the payout ratio).
            "distribuicao_est_br": s.get("distribuicao_est_br"),
            "recv12_br": (_brl(recv12.get(tk))
                          if recv12.get(tk) is not None else None),
            "note": s.get("note") or s.get("_error") or "—",
            "has_data": has,
        })
    n_red = sum(1 for r in rows if r["badge"] == "vermelho")
    n_green = sum(1 for r in rows if r["badge"] == "verde")
    return {
        "ok": True,
        "empty": None if any_data else "no_data",
        "scope_label": _scope_label(snap, scope),
        "rows": rows,
        "counts": {"vermelho": n_red, "verde": n_green,
                   "total": len(rows)},
        "missing_quotes": missing,
        "notes": [
            "Payout = DPA ÷ LPA (os últimos 12 meses do valuation); a "
            "cobertura de caixa = a distribuição estimada ÷ FCO — uma "
            "empresa pode pagar mais do que lucra por um tempo, usando "
            "caixa antigo ou dívida.",
            "O peso é o da POSIÇÃO na carteira (o badge vermelho em 2% "
            "do patrimônio não é o mesmo risco que em 25%).",
        ],
    }
