"""webui/services/portfolio_perf.py — TWR/XIRR vs CDI/IBOV + the
patrimônio evolution curve.

[v2.2.1.14] The file's header dates its LAST round. The round's
change (openai's review on v2.2.1.13, on resumo_report): a CASH-ONLY
book is not "no portfolio" — fund movements (aportes/retiradas)
without a single open position still own their six-cell grid (the
caixa cell live, patrimônio R$ 0,00 with its note, the four results'
honest zero), never the old "Posição zerada"/"Sem carteira ainda"
empty that buried a genuine balance behind "no book".

[v2.2.1.13] The SIGNED cost basis (openai 1 — Σ close × qty − Σ qty ×
PM; a long hedged by a short in another account keeps each side's
direction, never a |qty|-weighted PM on the net); a PM of R$ 0 is a
legitimate cost (openai 2 — rights received for free contribute close
× qty); the caixa cell owns its completeness flag (openai 3 — a failed
ledger read answers "—" with its why, never a fake R$ 0,00); and the
items ride the user's grid order (patrimônio · caixa on the first
line, dia · mês · ano · total after them).

[v1.22.3] Roadmap 4. Three numbers a serious investor asks ("am I
beating CDI?") and the picture behind them:

  - PATRIMÔNIO CURVE: the book replayed to every grid date (month ends
    + today) × the CLOSE of that date — per (account, ticker) the
    engine's own ladder gives the quantity held at any date (corp
    actions included), cotahist price_series gives the last close ≤
    that date. The same series feeds TWR (at every cashflow date).
  - XIRR (money-weighted): the tx cashflows (buys = −(q·p + taxas),
    sells = +(q·p − taxas)) + the current book value as the terminal
    inflow; the rate that zeroes the NPV, solved by bisection (the
    classic sign-change bracket; None + an honest note when it doesn't
    converge — e.g. an all-withdrawals book).
  - TWR (time-weighted): chained sub-period returns between cashflow
    dates — r_i = V(d_i) / (V(d_{i−1}) + CF(d_i)) − 1 (the cashflow
    lands end-of-day: it is inside V(d_i)); immune to deposit timing,
    the fair "how good were the decisions" number.
  - BENCHMARKS over the SAME window: CDI (sgs.db daily series 12 —
    % a.d. compounded per calendar trading day; the juros.db monthly
    series is the fallback) and IBOV proxied by BOVA11 (cotahist —
    the ETF tracks the index; when the paper is absent the payload
    names it and shows CDI only). Both annualized on the window's day
    count, same as TWR/XIRR.

[v2.0.9] THE TOTAL-RETURN LEDGER (the external review round's #1
impact finding): the report above measures PRICE performance only —
buys/sells are the cashflows, held quantity × close is the value, and
the dividends/JCP a real investor receives into the brokerage cash
were invisible (a dividend-heavy book read as underperforming its
actual investor return). The ledger joins THREE legs:

  - PROVENTOS as CASH on PAYMENT dates (the ex-date stays the
    entitlement join key — the cash lands when B3 pays); JCP credits
    NET of the 15% IRRF (the nota's line); dividends already net.
  - FUND MOVEMENTS (aportes/retiradas — the Carteira's new 💰 Caixa
    CRUD): external in/out, the TWR-neutral flows.
  - IMPLICIT DEPOSITS: a buy with no covering aporte/retirada/saldo
    is funded by an implicit deposit ON THE BUY'S DATE (a legacy book
    with no cash records behaves exactly as before — every buy is
    externally funded at its date, the price model's own convention).

  V_total(t) = stocks(t) + cash(t), and the TOTAL return = the same
  TWR/XIRR math over the EXTERNAL flows only (deposits + implicit −
  retiradas; buys/sells/proventos are internal). The price cards stay
  beside the total cards — "Retorno de preço (TWR)" vs "Retorno total
  (TWR + proventos)" — so both readings live on one screen.

Honesty notes shipped with the payload: shorts make the numbers
approximate (a negative book has no IRR meaning); the curve marks
partial months when a ticker has no quote before a grid date; CDI from
monthly fallback is a (1+r/100)^(1/252)-per-day derivation — [v2.0.9]
the payload now NAMES the CDI source actually used and refuses a
PARTIAL daily SGS series that would silently understate the benchmark.
"""
from __future__ import annotations

import math
import threading
import time
from datetime import date
from typing import Any

from webui.ports import fmt_num

from webui.services.portfolio import portfolio_service
from webui.services._fmt import brl2 as _brl2, fmt_date as _fmt_date


def _data_root_key() -> str:
    """[v2.2.0.10] The resolved data root as a cache-signature component
    — the canonical v2.2.0.9 root-isolation helper (same shape as
    tickers.py/proventos.py/home.py): every cache this module owns
    (_px_cache price maps, _cdi_cache benchmark factors, _darf_cache
    open-DARF rows) derives from data under the resolved root, so a
    WEBUI_DATA_ROOT switch mid-process must never be answered by the
    previous root's cached payload. Resolution failure degrades to
    "" (the pre-contract bucket).
    """
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


# ── price maps (cotahist price_series, cached) ───────────────────────────────

_PX_TTL = 120.0                 # seconds a per-ticker price map stays cached
# [v2.2.0.10] the resolved root prefixes the key (see _data_root_key):
# the price map reads the root's own cotahist, so a root switch is a
# MISS — the previous root's (ticker, window) entry never answers.
_px_cache: dict[tuple[str, str, str, str],
                tuple[float, list[str], list[float]]] = {}
_px_lock = threading.Lock()


def _price_map(ticker: str, date_from: str, date_to: str
               ) -> tuple[list[str], list[float]]:
    """(dates ASC, closes) for the ticker; ([], []) when unavailable.

    [v2.0.8] The cache key is the FULL (ticker, date_from, date_to)
    triple — the external review's P1 finding: the key used to be the
    ticker alone, so a second report whose scope held the SAME ticker
    with an OLDER first transaction (a wider date range) could reuse
    the first report's TRUNCATED history within the 120s TTL,
    corrupting the historical valuations and the TWR/XIRR math.
    [v2.2.0.10] The resolved root prefixes the triple (the
    root-isolation contract — a root switch is a miss, never the
    previous root's prices under the new root's book).
    """
    key = (_data_root_key(), ticker, date_from, date_to)
    hit = _px_cache.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < _PX_TTL:
        return hit[1], hit[2]
    try:
        from skills.cvm.calculations.engines.price import price_series
        series = price_series(ticker, date_from, date_to) or []
    except Exception:
        series = []
    dates = [p["date"] for p in series]
    closes = [float(p["close"]) for p in series]
    with _px_lock:
        _px_cache[key] = (now, dates, closes)
    return dates, closes


def _last_close_le(dates: list[str], closes: list[float],
                   when: str) -> float | None:
    """Last close at or before ``when`` (None when nothing yet)."""
    if not dates:
        return None
    lo, hi = 0, len(dates)
    while lo < hi:
        mid = (lo + hi) // 2
        if dates[mid] <= when:
            lo = mid + 1
        else:
            hi = mid
    return closes[lo - 1] if lo > 0 else None


# ── CDI — sgs.db daily (code 12), juros.db monthly fallback ──────────────────

_cdi_lock = threading.Lock()
# [v2.2.0.10] the resolved root prefixes the (date_from, date_to) key
# (see _data_root_key): the CDI factors read the root's own sgs.db /
# juros.db — a root switch is a MISS.
_cdi_cache: dict[tuple[str, str, str],
                 tuple[float, list[tuple[str, float]], dict]] = {}


def _business_days(d0: date, d1: date) -> int:
    """Mon–Fri day count between two dates (the ~9/year B3 holidays are
    the accepted residual of this weekday approximation)."""
    if d1 < d0:
        return 0
    days = (d1 - d0).days + 1
    full_weeks, rem = divmod(days, 7)
    n = full_weeks * 5
    wd = d0.weekday()
    for i in range(rem):
        if (wd + i) % 7 < 5:
            n += 1
    return n


def _cdi_daily(date_from: str, date_to: str
               ) -> tuple[list[tuple[str, float]], dict[str, Any]]:
    """([(date, daily factor)] ASC, provenance) — the compounding factors.

    Primary: sgs.db series 12 (CDI diária, % a.d. — factor =
    1 + value/100 per day). Fallback: juros.db monthly CDI →
    (1 + r/100)^(1/252) per business day of the month.

    [v2.0.9] The external review round's TWO CDI findings, both fixed
    here: (a) PARTIAL COVERAGE — a non-empty but incomplete daily
    series (an SGS sync gap) used to compound as if complete, silently
    understating the benchmark with no warning; the daily series now
    needs ≥ 98% of the window's business days or the fallback takes
    over (and the payload names it); (b) PROVENANCE — the KPI tooltip
    always claimed "BCB SGS série 12, taxa diária" even when the
    monthly-derived fallback produced the number; the returned
    provenance dict says which source actually ran
    (``sgs-diária`` / ``ddm-mensal (estimada)``) + the observed
    coverage.
    """
    key = (_data_root_key(), date_from, date_to)
    hit = _cdi_cache.get(key)
    if hit and time.monotonic() - hit[0] < _PX_TTL:
        return hit[1], hit[2]
    out: list[tuple[str, float]] = []
    try:
        from data_sources.bcb.sgs.query_engine import series as sgs_series
        res = sgs_series(12, start=date_from, end=date_to)
        if res.get("status") == "ok":
            out = [(o["ref_date"], 1.0 + float(o["value"]) / 100.0)
                   for o in res.get("observations", []) if o.get("ref_date")]
    except Exception:
        out = []
    # [v2.0.9] The coverage guard: SGS série 12 publishes every
    # business day — a series materially shorter than the window's
    # weekday count has a GAP (an incomplete sync), and compounding
    # the available factors alone would read as a REAL low CDI.
    # [v2.0.10] THRESHOLD 0.98 → 0.90 (the external review round's P1,
    # both openai and deepseek): ``expected`` counts Mon–Fri WEEKDAYS,
    # but SGS série 12 skips the ~9/year B3/BC holidays — a COMPLETE
    # series scores ~0.95–0.966 over a real year, so the 0.98 gate
    # tripped on EVERY real window and the primary path was effectively
    # unreachable (every CDI read "estimada"). 0.90 tolerates the
    # holiday residual while a genuine 10% sync gap still fails.
    expected = _business_days(date.fromisoformat(date_from),
                              date.fromisoformat(date_to))
    coverage = (len(out) / expected) if expected else 0.0
    prov: dict[str, Any] = {"source": "sgs-diária",
                            "coverage": round(coverage, 3)}
    if not out or coverage < 0.90:
        out = []
        try:
            # [v2.0.10] The REAL module path (the external-review round's
            # live probe found the latent v2.0.9 bug: the import said
            # ``skills.ddm.juros.history``, which does not exist — the
            # fallback silently failed to [] on EVERY degraded window,
            # so a partial SGS series read "CDI indisponível" instead of
            # the monthly derivation. The real engine lives in
            # data_sources.ddm.juros.query_engine).
            from data_sources.ddm.juros.query_engine import juros_history
            res = juros_history(slug="cdi", limit=0)
            if res.get("status") == "ok":
                monthly = {o["ref_date"]: float(o["month_value"])
                           for o in res.get("observations", [])
                           if o.get("ref_date") and o.get("month_value")}
                from datetime import timedelta
                d = date.fromisoformat(date_from)
                end = date.fromisoformat(date_to)
                while d <= end:
                    m = monthly.get(d.isoformat()[:7])
                    # [v2.0.8] The 252-root daily factor applies on
                    # BUSINESS days only — the external review's finding:
                    # stamping it on every CALENDAR day compounded ~30
                    # factors a month (~21 weekdays) and overstated the
                    # benchmark. Weekends are skipped; the ~9/year B3
                    # holidays are accepted as the degraded fallback's
                    # residual (the primary SGS daily path is exact).
                    if m is not None and d.weekday() < 5:
                        out.append((d.isoformat(),
                                    (1.0 + m / 100.0) ** (1.0 / 252.0)))
                    d += timedelta(days=1)
        except Exception:
            out = []
        if out:
            # [v2.0.9] An honest source label: the number a partial SGS
            # forced onto the monthly derivation reads "estimada" (the
            # fallback REASON distinguishes a partial daily series from
            # an empty one). An empty fallback stays "CDI indisponível"
            # — no estimate to flag.
            prov["source"] = "ddm-mensal (estimada)"
            prov["degraded_daily"] = True
            prov["fallback_reason"] = (
                "série diária incompleta" if expected else "sgs vazia")
        else:
            # [v2.0.14] BOTH down → the honest label (deepseek 1's test
            # round caught it): the empty result kept claiming
            # "sgs-diária" — a provenance line that names a source that
            # produced nothing reads as data that exists somewhere.
            prov["source"] = "indisponível"
    with _cdi_lock:
        _cdi_cache[key] = (time.monotonic(), out, prov)
    return out, prov


# ── helpers ──────────────────────────────────────────────────────────────────

def _scope_accounts(snap: dict, scope: str) -> list[dict]:
    if scope.startswith("user:"):
        uid = scope[5:]
        return [a for a in snap["accounts"] if a.get("user_id") == uid]
    if scope.startswith("account:"):
        aid = scope[8:]
        return [a for a in snap["accounts"] if a.get("id") == aid]
    return list(snap["accounts"])


def _month_end(d: date) -> date:
    if d.month == 12:
        return date(d.year, 12, 31)
    return date.fromordinal(date(d.year, d.month + 1, 1).toordinal() - 1)


def _brl(v: float | None) -> str | None:
    return _brl2(v) if v is not None else None


def _pct(v: float | None) -> str | None:
    """0.1234 → '12,34%' (annualized returns as ratios)."""
    if v is None:
        return None
    return fmt_num(v * 100.0, decimals=2) + "%"


def _annualize(total: float | None, days: int) -> float | None:
    """[v1.22.4] (1 + total) ** (365/days) − 1 — None when impossible.

    A cumulative return below −100% (the TWR chain flipped sign —
    possible when the book swaps long↔short between cashflow dates or
    a buy priced far above that day's close) makes the power a COMPLEX
    number in Python: it then reached json.dumps and blew the whole
    endpoint into a plain-text 500 ("Unexpected token 'I'" on the
    client). Annualization needs a positive base; the honest answer is
    None + a note, never a crash.
    """
    if total is None or days <= 0:
        return None
    base = 1.0 + total
    if base <= 0.0:
        return None
    return base ** (365.0 / days) - 1.0


def _xirr(flows: list[tuple[str, float]]) -> float | None:
    """Annualized rate zeroing the NPV (bisection, 240 iterations).

    flows: [(iso date, amount)] — deposits negative, withdrawals and
    the terminal value positive. None when the bracket has no sign
    change (no solution in [-99,9%, +1000%]).
    [v2.0.10] The dead ``end_date`` parameter is gone (the external
    review's O5 — the terminal value rides in ``flows``; the parameter
    documented nothing and did nothing).
    """
    if not flows:
        return None
    t0 = date.fromisoformat(min(f[0] for f in flows))
    days = [(date.fromisoformat(d) - t0).days for d, _ in flows]
    amounts = [a for _, a in flows]

    def npv(rate: float) -> float:
        return math.fsum(a / (1.0 + rate) ** (t / 365.0)
                         for a, t in zip(amounts, days))

    lo, hi = -0.999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(240):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-7:
            return mid
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2.0


# ── [v2.0.9] THE CASH LEDGER — proventos (payment-dated, net) + fund  ───────
#    movements + buys/sells, with implicit deposits filling uncovered buys.

_JCP_IRRF = 0.15        # the withholding on JCP credits (net on the nota)


def _net_rate(rate: float, ev_type: str) -> float:
    """The NET per-share cash: JCP credits land NET of the 15% IRRF
    (the nota's own line); dividends are already net."""
    if "jcp" in str(ev_type or "").lower():
        return rate * (1.0 - _JCP_IRRF)
    return rate


def _qty_at(rows: list[dict], dates: list[str], when: str) -> float:
    """Position after every ladder step dated ≤ ``when`` (0 when
    nothing yet) — the same entitlement bisect portfolio_provents
    rides, local for the perf module's import-light path."""
    i = _bisect_right_str(dates, when)
    if i == 0:
        return 0.0
    return float(rows[i - 1]["run_qty"])


def _dividend_cashflows(accounts: list[dict], txs: list[dict],
                        today: str, offline: bool = False
                        ) -> tuple[list[tuple[str, float, str]], dict]:
    """[(payment_date, net_cash, account_id)] — every provento this
    scope was ENTITLED to (ex-date join) and has been PAID
    (payment-date cash), JCP net of the IRRF, attributed PER ACCOUNT
    ([v2.0.10] — the account-isolated ledger's lanes).
    [v2.1.13.1] ``offline=True`` never fires the b3-dividends
    self-heal (the Painel's 💼 port card's ask — the v2.1.9 grid
    contract: the grid waits on local SQLite only).
    [v2.0.11] An event with NO payment date creates NO cashflow — the
    external reviews' P1 (openai 1.2): the old ``pay or ex`` fallback
    credited the cash on the ex-date while Proventos correctly showed
    it as pending, so the total-return curve could include cash the
    investor never received. The meta counts the skipped events so the
    payload's note can disclose them (they sit in "A receber" until
    the source publishes the date)."""
    from webui.services.portfolio_provents import _events as _prov_events
    out: list[tuple[str, float, str]] = []
    meta = {"events": 0, "no_pay_date": 0, "net_total": 0.0}
    tickers = sorted({t.get("ticker", "") for t in txs if t.get("ticker")})
    for tk in tickers:
        ladders: list[tuple[list[dict], list[str], str]] = []
        for acc in accounts:
            acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
            if not acc_txs:
                continue
            from webui.services.portfolio import portfolio_service as _psvc
            rows = _psvc()._ticker_ladder(acc_txs, tk)
            if rows:
                ladders.append((rows, [r["date"] for r in rows], acc["id"]))
        if not ladders:
            continue
        try:
            events = _prov_events(tk, offline=offline)
        except Exception:
            continue
        for ev in events:
            ex = ev.get("ex_date") or ""
            rate = ev.get("rate")
            if not ex or ex > today or rate is None:
                continue
            pay = ev.get("pay_date") or ""
            if pay and pay > today:
                continue            # announced, cash still to come
            # [v2.0.11] NO cashflow until the payment date exists AND
            # has passed (openai 1.2): ``ev_pay = pay or ex`` credited
            # a no-date event on the ex-date while Proventos showed it
            # as pending — the ledger and the Proventos view now agree
            # (pending until the source publishes the date).
            if not pay:
                meta["no_pay_date"] += 1
                continue
            # [v2.0.10] SIGNED, PER-ACCOUNT quantity (the external review
            # round, openai 1.2 + mistral B2): a short position PAYS the
            # distribution — the old max(0, …) clamp made the debit vanish
            # from the ledger (total return overstated for short books).
            # Per-account rows keep the account-isolated ledger honest (the
            # account that held the position is the account the cash
            # credits/debits); the walk already handles negative movements
            # (a short's debit lands as a negative dividend cashflow on
            # the payment date).
            event_paid = False
            for rows, dates, acc_id in ladders:
                qty = _qty_at(rows, dates, ex)
                if abs(qty) < 1e-9:
                    continue        # this account not held at the cum-date
                cash = _net_rate(float(rate), ev.get("type") or "") * qty
                if abs(cash) < 1e-9:
                    continue
                out.append((pay, cash, acc_id))
                # [v2.0.14] deepseek 8 — positions counts the PER-ACCOUNT
                # cashflows (one distribution held in three accounts =
                # three positions); events counts the EVENT once.
                meta.setdefault("positions", 0)
                meta["positions"] += 1
                meta["net_total"] += cash
                event_paid = True
            if event_paid:
                meta["events"] += 1
    return out, meta


# The within-date processing order for the implicit-deposit walk:
# aportes land first (they fund the day's trades), then dividends
# (credited before the session), sells (their proceeds can fund a
# same-day buy — the broker's own netting), buys, retiradas last.
_MOV_ORDER = {"deposit": 0, "dividend": 1, "sell": 2, "buy": 3,
              "withdraw": 4}


def _brazil_today() -> "date":
    """[v2.1.15.7] mistral F3 — ONE day for the whole performance page:
    the Brasília clock's own date (the LIVE walk's own seam), the host
    date as the honest fallback when the zone clock cannot answer. The
    five host-clock reads (cash ledger, projection, performance,
    attribution, value grid) used to roll at midnight UTC — one screen,
    two different days for three hours."""
    from webui.ports import brazil_now
    now = brazil_now()
    return now.date() if now is not None else date.today()


def cash_ledger(scope: str, offline: bool = False,
                today: str | None = None) -> dict[str, Any]:
    """The caixa: ONE chronological walk over aportes/retiradas +
    proventos (payment-dated, net) + buys/sells, with IMPLICIT DEPOSITS
    filling every uncovered buy (the money must come from somewhere —
    a legacy book with no cash records is fully implicitly funded at
    each buy's own date, exactly the price model's old convention).

    Returns the movements (funds only, newest first — the 💰 Caixa
    view's table), the running balance curve points, the totals the
    KPI cards read, and the implicit-deposit detail the performance
    report's total-return math consumes (external flows = deposits +
    implicit − retiradas).
    """
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    funds = [f for f in (snap.get("funds") or [])
             if f.get("account_id") in account_ids]
    # [v2.1.15.8] openai P3 #2 — the caller may hand the ONE date it
    # already captured (performance_report passes its own so a request
    # crossing Brasília midnight cannot mix two days in one payload);
    # the standalone callers keep their own single capture below.
    today = today or _brazil_today().isoformat()

    # [v2.0.10] ACCOUNT-ISOLATED walk (the external review round's P1,
    # openai 1.3): every movement carries its account_id and the implicit-
    # deposit walk runs PER ACCOUNT — Account A's aporte can no longer
    # fund Account B's purchase (the old single scalar cash pool let one
    # account's cash cover another's buy, suppressing B's implicit aporte
    # and understating the consolidated balance by exactly that amount).
    # Aggregation happens only AFTER each account's own shortfall is
    # resolved; a transfer between accounts must be registered as
    # retirada + aporte (two explicit external movements).
    movs: list[tuple[str, float, str, str]] = []
    # [v2.2.1.15] openai 3 — THE SETTLED/FUTURE SEAM: a movement dated
    # AFTER today is a SCHEDULED movement — it stays in ``movements``
    # (the funds table keeps showing it, the projection layer walks it)
    # but it no longer touches today's reads: ``balance_today``, the
    # per-account lanes and the totals only count what has SETTLED
    # (date <= today). The old walk fed every movement through one
    # chronological bag and read the FINAL balance as "today" — a
    # deposit dated TOMORROW already showed in today's available cash,
    # and a future withdrawal already drained it (the exact review
    # scenario: the displayed number is available financial resources).
    future_movs: list[tuple[str, float, str, str]] = []
    for f in funds:
        signed = f["amount"] if f.get("kind") == "deposit" else -f["amount"]
        movs.append((f["date"], signed, f["kind"],
                     f.get("account_id") or ""))
    for t in txs:
        if t.get("type") not in ("buy", "sell"):
            continue
        q = float(t.get("quantity") or 0.0)
        p = float(t.get("price") or 0.0)
        fees = float(t.get("fees") or 0.0)
        if t.get("type") == "buy":
            movs.append((t.get("date") or today, -(q * p + fees), "buy",
                         t.get("account_id") or ""))
        else:
            movs.append((t.get("date") or today, q * p - fees, "sell",
                         t.get("account_id") or ""))
    divs, div_meta = _dividend_cashflows(accounts, txs, today,
                                        offline=offline)
    # [v2.0.10] Per-account dividend cashflows (see _dividend_cashflows):
    # each (date, cash, account_id) credits/debits its OWN account's lane
    # — the account that held the position at the cum-date.
    for d, cash, acc_id in divs:
        movs.append((d, cash, "dividend", acc_id))
    # [v2.0.11] THE SORT KEY (the external reviews' unanimous P1 —
    # deepseek, openai 1.1/1.3, mistral B1): the tuple is
    # (date, amount, kind, account_id), so the KIND is index 2 — the
    # old ``m[1]`` looked up the signed AMOUNT and ``_MOV_ORDER.get``
    # returned 9 for EVERY row, killing the documented within-date
    # order (aportes → dividends → sells → buys → retiradas). A
    # same-day dividend could no longer fund a same-day buy (an
    # implicit aporte was invented instead), a sell's proceeds could
    # no longer net a same-day buy, and a same-day retirada drained
    # cash BEFORE the buy it should have followed — phantom external
    # flows that moved the total-return TWR/XIRR.
    movs.sort(key=lambda m: (m[0], _MOV_ORDER.get(m[2], 9)))

    # Per-account walks: cash may never go negative on a buy — the
    # shortfall is an external deposit ON that date, in THAT account.
    implicit: dict[str, float] = {}
    # [v2.0.11] The per-(date, account) drill-down (deepseek's P3 —
    # the date-keyed map couldn't say WHICH account was funded; the
    # consolidated ``implicit`` map stays, the UI's drill-down reads
    # this one).
    implicit_by_acc: dict[str, float] = {}
    totals = {"deposits": 0.0, "withdraws": 0.0, "dividends": 0.0,
              "buys": 0.0, "sells": 0.0}
    acc_cash: dict[str, float] = {}          # account → running balance
    acc_points: dict[str, list[tuple[str, float]]] = {}
    # [v2.2.0.1] THE AUDIT EVENTS — every line of the walk (aportes,
    # retiradas, implicit fills, proventos, compras, vendas) with the
    # consolidated running saldo after each. The user's report ("i
    # deleted a double transaction ... it adds funds to my account but
    # it doesnt show the credit on caixa or anywhere"): the Movimentações
    # table lists only the explicit fund CRUD, so a buy's deletion moved
    # the saldo with NO visible line to reconcile against the broker.
    # The ledger the 💰 Caixa view renders below the movements now shows
    # every credit/debit — the implicit aportes BADGED as such.
    events: list[dict[str, Any]] = []
    _run = 0.0
    for d, amt, kind, acc_id in movs:
        # [v2.2.1.15] openai 3 — settled gate: implicit fills, the
        # totals and every TODAY-facing lane only book movements that
        # have happened (d <= today). A future buy's shortfall is the
        # PROJECTION layer's business — the walk no longer invents an
        # implicit aporte in the future (a fabricated external flow
        # that would ride the TWR's ext_by_date today).
        settled = d <= today
        cash = acc_cash.get(acc_id, 0.0)
        if settled and amt < 0 and kind == "buy" \
                and cash + amt < 0.0:
            fill = -(cash + amt)
            implicit[d] = implicit.get(d, 0.0) + fill
            implicit_by_acc[f"{d}|{acc_id}"] = \
                implicit_by_acc.get(f"{d}|{acc_id}", 0.0) + fill
            cash += fill
            _run += fill
            events.append({"date": d, "kind": "implicit",
                           "amount": round(fill, 2),
                           "account_id": acc_id,
                           "balance": round(_run, 2)})
        cash += amt
        acc_cash[acc_id] = cash
        acc_points.setdefault(acc_id, []).append((d, round(cash, 2)))
        # [v2.2.1.16] deepseek 1 — THE AUDIT TRAIL IS SETTLED-ONLY: the
        # per-account curve still extends past today (balance_at's
        # "as of" bisect owns every read — a scheduled aporte is the
        # projection layer's business), but the LEDGER the 💰 Caixa
        # view renders and its running saldo now book ONLY settled
        # lines — the old unconditional block appended the future leg
        # with a future-inclusive "balance", a settled-looking line
        # for money that never happened (the walk's audit reads as a
        # reconciliation against the broker, and tomorrow's aporte
        # does not reconcile against today's statement).
        if settled:
            _run += amt
            events.append({"date": d, "kind": kind,
                           "amount": round(amt, 2),
                           "account_id": acc_id,
                           "balance": round(_run, 2)})
            if kind == "deposit":
                totals["deposits"] += amt
            elif kind == "withdraw":
                totals["withdraws"] += -amt
            elif kind == "dividend":
                totals["dividends"] += amt
            elif kind == "buy":
                totals["buys"] += -amt
            elif kind == "sell":
                totals["sells"] += amt
        else:
            future_movs.append((d, amt, kind, acc_id))

    # The consolidated balance curve: every movement date, the SUM of
    # every account's balance at that date (each account's balance is
    # piecewise-constant between its own movements — read at the merged
    # timeline's dates).
    acc_lists = {a: (pts and list(zip(*pts)))
                 for a, pts in acc_points.items()}
    def _acc_balance_at(a: str, when: str) -> float:
        got = acc_lists.get(a)
        if not got:
            return 0.0
        dates, vals = got[0], list(got[1])
        i = _bisect_right_str(list(dates), when)
        return vals[i - 1] if i > 0 else 0.0

    all_dates = sorted({d for pts in acc_points.values() for d, _ in pts})
    balance_points = [(d, round(math.fsum(_acc_balance_at(a, d)
                                          for a in acc_cash), 2))
                      for d in all_dates]

    balance_dates = [d for d, _ in balance_points]
    balance_vals = [v for _, v in balance_points]

    def balance_at(when: str) -> float:
        i = _bisect_right_str(balance_dates, when)
        return balance_vals[i - 1] if i > 0 else 0.0

    # [v2.2.1.15] openai 3 — TODAY'S OWN READ rides the curve's own
    # "as of" semantics (bisect on the merged timeline): every future
    # movement extends the curve past today, but the balance AT today
    # stops at the last point on or before it — the settled truth, per
    # account and consolidated, never the final-walk sum a future
    # aporte used to inflate (openai's review: a deposit dated TOMORROW
    # used to show in today's available cash; a future withdrawal used
    # to drain it).
    balance_today = round(balance_at(today), 2)
    accounts_today = {aid: round(_acc_balance_at(aid, today), 2)
                      for aid in sorted(acc_cash)}

    funds_out = sorted(funds, key=lambda f: f["date"], reverse=True)
    return {
        "ok": True,
        "movements": funds_out,
        "balance_today": balance_today,
        # [v2.1.14] PER-ACCOUNT BALANCES (the account-level cash
        # projection's starting lanes — roadmap "Account-level cash
        # projection", the projection's omission #1): the projection
        # starts each account's walk from its OWN lane. Only accounts
        # WITH movements get a key (a zero-activity account has no lane
        # — the caller defaults it to 0.0).
        # [v2.2.1.15] openai 3 — the lanes answer each account's
        # SETTLED balance AT today (a scheduled aporte extends an
        # account's curve past today without touching today's lane).
        "accounts": accounts_today,
        # the same lanes' names, trivially from the same snapshot — so
        # consumers label per-account rows/lines without a second read.
        "account_names": {a["id"]: str(a.get("name") or a["id"])
                          for a in accounts},
        "balance_at": balance_at,
        "future_movs": len(future_movs),
        "totals": {k: round(v, 2) for k, v in totals.items()},
        "implicit": {d: round(v, 2) for d, v in sorted(implicit.items())},
        # [v2.0.11] "date|account_id" → the implicit fill per lane.
        "implicit_by_account": {k: round(v, 2) for k, v in
                                 sorted(implicit_by_acc.items())},
        "implicit_total": round(sum(implicit.values()), 2),
        # [v2.2.0.1] the audit ledger — every SETTLED walk line,
        # chronological, with the consolidated running saldo after each
        # (the implicit fills included, kind "implicit"; [v2.2.1.16] the
        # future legs stay out — the funds table and future_movs carry
        # the scheduled rows).
        "events": events,
        "dividends_meta": div_meta,
        # [v2.2.1.16] openai 2 — first_date answers the book's first
        # SETTLED movement (a scheduled-only book owns none): the
        # resumo's has_movs gate and the Caixa view's no_txs gate both
        # ask "has anything happened", never "is anything scheduled"
        # (the funds table still carries the scheduled rows below).
        "first_date": next((m[0] for m in movs if m[0] <= today), None),
    }


def _resumo_baselines(held) -> dict[str, Any]:
    """[v2.2.1.17] F6 — THE SHARED BASELINE READ: the ONE market-
    calendar scan (recent_sessions(22)) + the ONE closes_on_or_before
    per bound (the 21-session-back close · the year-end close) for a
    set of held tickers. Extracted verbatim from resumo_report's own
    read so the SINGLE-scope walk keeps its exact behavior while
    resumo_batch() can feed the UNION of every scope's tickers ONE
    read — the directory's A+U walks used to re-scan the calendar
    and re-query the closes PER SCOPE (the ~5s /webui/carteira load
    the user reported). Degrades exactly like the inline read did:
    any failure answers the empty baselines (the cells' own "—").
    """
    month_close: dict[str, float] = {}
    year_close: dict[str, float] = {}
    month_session = ""          # the ONE baseline session (21 back)
    year_gate = ""               # the ANO gate (Jan 1, Brasília's year)
    month_carried: list[str] = []   # papers reading an older close
    try:
        from data_sources.b3.cotahist.query_engine import (
            closes_on_or_before as _closes_ob,
            recent_sessions as _recent_sessions,
        )
        # [v2.2.1.15] openai 5 — the baseline's OWN day reads the
        # Brasília clock (the seam _brazil_today() owns above): a UTC
        # host at 22:00 answers TOMORROW's year gate — the year
        # baseline would read one year forward of the real one.
        today = _brazil_today()
        year_gate = f"{today.year}-01-01"
        cal = _recent_sessions(22)
        # the market calendar owns the baseline session — the
        # 22nd-from-last date ANY security printed (the DB's own
        # latest session, never today's clock).
        if (cal or {}).get("status") == "ok":
            dates = cal.get("sessions") or []
            if len(dates) >= 22:
                month_session = str(dates[-22])
        # [v2.2.1.15] openai 2 — THE NO-CUTOFF BASELINE READ: each
        # ticker's last close ON or BEFORE the session/gate answers
        # straight from its own rows (closes_on_or_before).
        if month_session:
            mres = _closes_ob(sorted(held), month_session)
            if (mres or {}).get("status") == "ok":
                for tk, row in (mres.get("symbols") or {}).items():
                    month_close[str(tk)] = float(row.get("close"))
                    if str(row.get("date") or "") < month_session:
                        month_carried.append(str(tk))
        # the year baseline — the last close BEFORE Jan 1 (each name's
        # own year-end close, the v2.1.11 mistral 1 rule), read the
        # same no-cutoff way.
        yres = _closes_ob(sorted(held), f"{today.year - 1}-12-31")
        if (yres or {}).get("status") == "ok":
            for tk, row in (yres.get("symbols") or {}).items():
                year_close[str(tk)] = float(row.get("close"))
    except Exception:
        month_close = {}
        year_close = {}
        month_session = ""
        year_gate = ""
        month_carried = []
    return {"month_session": month_session, "year_gate": year_gate,
            "month_close": month_close, "year_close": year_close,
            "month_carried": month_carried}


def resumo_report(scope: str = "all",
                 _shared: dict[str, Any] | None = None) -> dict[str, Any]:
    """[v2.2.1.12] The 💼 Carteira (resumo) widget's OWN read — the six
    headline numbers for ONE scope (all · user:{id} · account:{id}):

      · Patrimônio — Σ qty × último fechamento
      · Caixa disponível — o saldo do 💰 Caixa
      · Resultado (dia) — vs fech. anterior
      · Resultado (mês) — vs o fechamento de 21 pregões DO MERCADO atrás
      · Resultado (ano) — vs o último fechamento do ano passado
      · Resultado (total) — vs o preço médio de compra (o não-realizado)

    The Painel card (home.py ``_portfolio_card``) builds its "all"
    body from this same walk; the widget's account select re-scopes
    through the ``/api/webui/portfolio/resumo`` route (the sim
    widget's own contract). Every result owns its completeness note —
    a missing baseline/PM answers "—" with its why, never a partial
    sum that reads as the full result (the v2.1.11 openai 2.1 rule).

    [v2.2.1.17] F6 — the ``_shared`` context: resumo_batch() pre-
    computes the snapshot + the UNION baseline read ONE time and
    hands every per-scope report the SAME shared block (the baseline
    slicing below is per-scope); the single-scope call (no ``_shared``)
    keeps its own read, byte-for-byte the old behavior.

    [v2.2.1.13] THE SIGNED-BASIS ROUND (openai's review on
    v2.2.1.12): the Resultado (total) reads ``Σ close × qty − Σ(qty ×
    PM)`` — the cost basis keeps each account's POSITION DIRECTION
    (a long +100 @ 10 hedged by a short −50 @ 12 reads basis 400, not
    the old fabricated |qty|-weighted PM 32 on the net 50); a PM of 0
    (rights received for free) is a legitimate cost; the caixa cell
    owns its own completeness flag (a failed ledger read answers "—",
    never a fake R$ 0,00). The items ride the USER'S GRID ORDER —
    patrimônio · caixa on the first line, dia · mês · ano · total
    after them.

    [v2.2.1.14] THE TRUE 21-MARKET-SESSION BASELINE (the roadmap's
    [painel] item): the mês baseline reads the MARKET's session
    calendar (``recent_sessions`` — the dates ANY security printed)
    and each ticker's LAST close ON or BEFORE the 21st session back,
    so every name answers the SAME 21 trading sessions (the old read
    took the ticker's own 22nd print — a thinly traded paper's "21
    pregões" could span months of calendar time); a paper that didn't
    print on the baseline session carries its last traded close and
    the cell's note flags it.
    """
    from webui.ports import fmt_brl as _fmt_brl

    def _signed_compact(v: float | None) -> str:
        """home.py's ``_signed_brl`` twin — '+R$ 1,23 mi' (the widget
        cells keep the compact signed read the resumo always wore)."""
        if v is None:
            return "—"
        return (("+" if v >= 0 else "−") + _fmt_brl(abs(v)))
    out: dict[str, Any] = {"ok": True, "scope": scope, "items": [],
                           "empty": ""}
    svc = portfolio_service()
    # [v2.2.1.17] F6 — the batch hands its ONE snapshot down (A+U
    # deep copies of the whole tx list was its own line item on the
    # directory's wall time); the single-scope walk keeps its own.
    snap = (_shared or {}).get("snap") or svc._snapshot()
    # [v2.2.1.14] openai 2 — a book of FUND MOVEMENTS with no buy/sell
    # transactions is still a book: aportes exist, positions don't (the
    # old gate answered "Sem carteira ainda" over a funded caixa). The
    # gate only fires when there are no txs AND no fund records.
    if ((not snap["users"] or not snap["accounts"] or not snap["txs"])
            and not (snap.get("funds") or [])):
        out["empty"] = ("Sem carteira ainda — crie um usuário e uma conta "
                        "na aba Carteira e registre a primeira compra.")
        return out
    accounts = _scope_accounts(snap, scope)
    held: dict[str, float] = {}
    # [v2.2.1.13] openai 1 — THE SIGNED COST BASIS: the old read
    # aggregated ``abs(qty) × PM`` and divided by the NET qty, so a
    # long in one account (+100 @ 10) hedged by a short in another
    # (−50 @ 12) read a net 50-share position priced at a weighted
    # |qty| PM of 32 (R$ 1.600 of cost) — the (close − PM) × qty read
    # answered −R$ 1.050 at close 11 instead of the true +R$ 150. The
    # cost basis is now Σ qty × PM per ticker (the SHORT's qty carries
    # its own sign, so the hedge nets the basis honestly) and the
    # Resultado (total) reads ``Σ close × qty − Σ qty × PM`` — the
    # per-account direction never cancels into a fabricated PM.
    cost_by_tk: dict[str, float] = {}
    # the zero-PM gate: PM == 0 is a LEGITIMATE cost (rights received
    # for free — portfolio.py's own PM-0 contract), so the total's
    # completeness only flags a PM that is genuinely MISSING (None /
    # NaN), never a free position (openai 2).
    pm_missing: set[str] = set()
    for acc in accounts:
        acc_txs = [t for t in snap["txs"]
                   if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw, _shorts = svc._replay_for(acc["id"], acc_txs, rev=snap["rev"])
        for tk, pos in raw.items():
            if abs(pos.get("qty", 0.0)) > 1e-9:
                held[tk] = held.get(tk, 0.0) + pos["qty"]
                pm = pos.get("pm")
                try:
                    pm = float(pm) if pm is not None else None
                except (TypeError, ValueError):
                    pm = None
                if pm is None or pm != pm:      # None/NaN — genuinely missing
                    pm_missing.add(tk)
                    continue
                cost_by_tk[tk] = (cost_by_tk.get(tk, 0.0)
                                  + pos["qty"] * pm)
    if not held:
        # [v2.2.1.14] openai 2 — THE CASH-ONLY BOOK: movements in the
        # ledger (aportes/retiradas, or a fully-sold book's residual
        # cash) without open positions still own their six cells — the
        # caixa cell reads LIVE, patrimônio answers its honest R$ 0,00
        # with its why, and the four results read the honest zero of a
        # book with no positions (never the old "Posição zerada" empty
        # that buried a genuine balance). Only a book with NO movements
        # at all answers the zeroed-empty.
        cash = 0.0
        cash_ok = True
        has_movs = False
        try:
            led = cash_ledger(scope, offline=True)
            cash = float(led.get("balance_today") or 0.0)
            has_movs = (bool(led.get("first_date"))
                        or abs(cash) > 1e-9)
        except Exception:
            cash = 0.0
            cash_ok = False
            has_movs = True    # an UNREADABLE ledger never reads "no book"
        if has_movs:
            zero = "R$ " + fmt_num(0.0)
            out["items"] = [
                {"flag": "💼", "code": "Patrimônio",
                 "value_br": zero,
                 "due_br": "sem posições abertas — só caixa"},
                {"flag": "💰", "code": "Caixa disponível",
                 "value_br": ("R$ " + fmt_num(cash)) if cash_ok else "—",
                 "due_br": ("💰 Caixa da Carteira" if cash_ok
                            else "leitura do caixa indisponível")},
                {"flag": "📈", "code": "Resultado (dia)",
                 "value_br": zero, "due_br": "sem posições em carteira"},
                {"flag": "🗓️", "code": "Resultado (mês)",
                 "value_br": zero, "due_br": "sem posições em carteira"},
                {"flag": "📅", "code": "Resultado (ano)",
                 "value_br": zero, "due_br": "sem posições em carteira"},
                {"flag": "🎯", "code": "Resultado (total)",
                 "value_br": zero, "due_br": "sem posições em carteira"},
            ]
            return out
        # [v2.2.1.16] openai 2 — the empty now also owns the
        # SCHEDULED-ONLY book (a future aporte on the books, nothing
        # settled): has_movs reads cash_ledger's SETTLED first_date,
        # so the six cells never answer money that never happened.
        out["empty"] = ("Posição zerada — o resumo acende com a primeira "
                        "posição aberta ou movimentação liquidada.")
        return out
    svc._refresh_quotes(set(held))
    # [v2.2.1.14] THE TRUE 21-MARKET-SESSION BASELINE (the roadmap's
    # [painel] item — openai P1 3.3 on v2.1.11): the old read took
    # the ticker's OWN 22nd-from-last print (``closes[-22]``), so a
    # thinly traded paper's "21 pregões" could span months of calendar
    # time — two tickers, two different real periods, one label. The
    # baseline now reads the MARKET's session calendar
    # (recent_sessions — the dates ANY security printed) and each
    # ticker's LAST close ON or BEFORE the 21st session back, so
    # every name answers the SAME 21 trading sessions; a paper that
    # didn't print on the baseline session carries its last traded
    # close and the cell's note flags it (never a silent carry). The
    # year baseline keeps its own read (the last close BEFORE Jan 1 —
    # each name's own year-end close, the v2.1.11 mistral 1 rule; the
    # 500-calendar-day window crosses the year boundary with room).
    # [v2.2.1.17] F6 — the read lives in _resumo_baselines (verbatim
    # move): the batch hands the UNION read down through _shared and
    # the per-scope maps below slice it to THIS scope's tickers; the
    # single-scope call builds its own, same behavior as ever.
    if _shared is not None and "month_session" in (_shared or {}):
        bl = _shared
    else:
        bl = _resumo_baselines(held)
    month_session = str(bl.get("month_session") or "")
    year_gate = str(bl.get("year_gate") or "")
    _mc = bl.get("month_close") or {}
    _yc = bl.get("year_close") or {}
    month_close = {tk: _mc[tk] for tk in held if tk in _mc}
    year_close = {tk: _yc[tk] for tk in held if tk in _yc}
    month_carried = [tk for tk in (bl.get("month_carried") or [])
                     if tk in held]
    value = day_res = month_res = year_res = total_res = 0.0
    complete = day_complete = month_complete = True
    year_complete = total_complete = True
    for tk, qty in held.items():
        q = svc._quote(tk)
        if not q or q.get("close") is None:
            complete = day_complete = False
            month_complete = False
            year_complete = False
            total_complete = False
            continue
        close = float(q["close"])
        value += close * qty
        # [v2.2.1.15] openai 1 — THE QUOTE'S OWN SESSION: the current
        # close must be NEWER than the baseline it answers. A quote
        # whose refdate is ON or BEFORE the 21st-session-back close (or
        # on/before the year gate) is a stale-price comparison dressed
        # as a measured return — openai's scenario: the paper stopped
        # printing inside the window, both reads name the SAME close,
        # and the month answers a complete-looking "0,00" that is a
        # stale-price zero, not a measured 21-session return. The gates
        # read "—" instead.
        qd = str(q.get("refdate") or "").strip()
        prev = q.get("prev_close")
        if prev is not None:
            day_res += (close - float(prev)) * qty
        else:
            day_complete = False
        m0 = month_close.get(tk)
        if (m0 is not None and m0 > 0 and qd
                and qd > month_session):
            month_res += (close - m0) * qty
        else:
            month_complete = False
        y0 = year_close.get(tk)
        if (y0 is not None and y0 > 0 and qd
                and qd >= year_gate):
            year_res += (close - y0) * qty
        else:
            year_complete = False
        # [v2.2.1.13] openai 1 + 2 — the SIGNED-BASIS total: close × qty
        # − Σ(qty × PM); a PM of 0 (rights for free) is a real cost
        # (contributes close × qty), only a MISSING PM breaks the read.
        basis = cost_by_tk.get(tk)
        if tk not in pm_missing and basis is not None:
            total_res += close * qty - basis
        else:
            total_complete = False
    # [v2.2.1.13] openai 3 — THE CASH COMPLETENESS FLAG: a failed
    # ledger read used to answer "Caixa disponível R$ 0,00" — a failed
    # read disguised as a genuine zero balance. The flag owns the
    # honesty now (— with its why, the same contract every other cell
    # owns).
    cash = 0.0
    cash_ok = True
    try:
        led = cash_ledger(scope, offline=True)
        cash = float(led.get("balance_today") or 0.0)
    except Exception:
        cash = 0.0
        cash_ok = False
    # [v2.2.1.13] THE USER'S GRID ORDER ("💼 Patrimônio - 💰 Caixa
    # disponível / 📈 Resultado (dia) - 🗓️ Resultado (mês) / 📅
    # Resultado (ano) - 🎯 Resultado (total)") — the card's 2-column
    # grid reads row-pair by row-pair: patrimônio beside caixa, then
    # the four results in their own stair (dia · mês on the second
    # line, ano · total on the third).
    # [v2.2.1.14] the mês note — the SAME-21-sessions read plus the
    # carried flag: a paper without a print ON the baseline session
    # read its last traded close (honest, flagged — never silent).
    def _month_note(ok: bool, carried: list[str]) -> str:
        if not ok:
            return "sem cotação há 21 pregões"
        if carried:
            shown = ", ".join(carried[:6]) + ("…" if len(carried) > 6
                                              else "")
            return ("vs 21 pregões atrás · cotação mais antiga: "
                    + shown)
        return "vs 21 pregões atrás"
    out["items"] = [
        {"flag": "💼", "code": "Patrimônio",
         "value_br": ("R$ " + fmt_num(value)) if complete else "—",
         "due_br": ("último pregão com cotação" if complete
                    else "cotação incompleta")},
        {"flag": "💰", "code": "Caixa disponível",
         "value_br": ("R$ " + fmt_num(cash)) if cash_ok else "—",
         "due_br": ("💰 Caixa da Carteira" if cash_ok
                    else "leitura do caixa indisponível")},
        {"flag": "📈", "code": "Resultado (dia)",
         "value_br": _signed_compact(day_res) if day_complete else "—",
         "due_br": ("vs fech. anterior" if day_complete
                    else "fech. anterior incompleto"),
         "signed": day_complete},
        {"flag": "🗓️", "code": "Resultado (mês)",
         "value_br": _signed_compact(month_res) if month_complete else "—",
         "due_br": _month_note(month_complete, month_carried),
         "signed": month_complete},
        {"flag": "📅", "code": "Resultado (ano)",
         "value_br": _signed_compact(year_res) if year_complete else "—",
         "due_br": ("vs o último fechamento do ano passado"
                    if year_complete
                    else "série ano anterior incompleta"),
         "signed": year_complete},
        {"flag": "🎯", "code": "Resultado (total)",
         "value_br": _signed_compact(total_res) if total_complete else "—",
         "due_br": ("vs preço médio de compra (não-realizado)"
                    if total_complete else "preço médio indisponível"),
         "signed": total_complete},
    ]
    return out


def resumo_batch(scopes: list[str]) -> dict[str, dict[str, Any]]:
    """[v2.2.1.17] F6 — THE DIRECTORY'S ONE-WALK READ: the resumo
    reports for EVERY scope at once, sharing the expensive machinery
    the old A+U per-scope calls duplicated.

    The .16 directory called resumo_report() once per ACCOUNT and once
    per USER (the five reads the usuario/carteira cards carry) — each
    call re-copied the snapshot, re-refreshed quotes, re-scanned the
    market calendar (recent_sessions(22) DISTINCT scan) and re-read
    BOTH baseline closes (closes_on_or_before × 2) for its own
    tickers: a 10-account/3-user book paid 13 full walks before the
    first byte of the page (~5s, the user's report). The batch owns
    the shared block ONE time — ONE snapshot, ONE union quote
    refresh, ONE calendar scan, ONE closes pair — and hands it to
    every per-scope report (``_shared``); the per-scope replay rides
    the (account_id, rev) replay memo the directory walk already
    owns, and the per-scope ledger read stays scoped (it is the one
    genuinely per-scope leg). The per-scope RESULTS stay
    resumo_report's own — same items, same completeness notes, no
    second implementation.
    """
    svc = portfolio_service()
    snap = svc._snapshot()
    # the UNION of every scope's held tickers — one pass over the
    # scopes' accounts (the replay memo makes the per-scope reports'
    # own replays free re-reads).
    # [v2.2.1.18] F1 (openai MED 1 on .17): the union pass ISOLATES
    # per account — the old one-try-wrapping-everything cleared the
    # WHOLE union when ANY account's replay raised, so account B's
    # failure degraded account A's own healthy report (its month/year
    # baselines were handed an empty shared block and its results
    # read "—"). Each account's replay now rides its own net: the
    # healthy accounts' tickers STAY in the union; the failing
    # account contributes nothing (its OWN resumo_report call below
    # still owns its per-scope error item — the failing scope's report
    # replays for its own accounts again and fails on its own).
    union: set[str] = set()
    for scope in scopes:
        for acc in _scope_accounts(snap, scope):
            try:
                acc_txs = [t for t in snap["txs"]
                           if t.get("account_id") == acc["id"]]
                if not acc_txs:
                    continue
                raw, _shorts = svc._replay_for(
                    acc["id"], acc_txs, rev=snap["rev"])
                for tk, pos in raw.items():
                    if abs(pos.get("qty", 0.0)) > 1e-9:
                        union.add(tk)
            except Exception:
                # THIS account's replay failed — keep the healthy
                # union built so far (never erase it); the account's
                # own scoped report surfaces its own error below.
                continue
    if union:
        try:
            svc._refresh_quotes(set(union))
        except Exception:
            pass           # the per-scope reports degrade per quote
    bl = _resumo_baselines(union) if union else {
        "month_session": "", "year_gate": "",
        "month_close": {}, "year_close": {}, "month_carried": []}
    shared = dict(bl)
    shared["snap"] = snap
    out: dict[str, dict[str, Any]] = {}
    for scope in scopes:
        # per-scope isolation — the .16 directory swallowed a failed
        # scoped read into the empty list (the card's classic trio
        # still rendered); the batch keeps that contract per scope.
        try:
            out[scope] = resumo_report(scope, _shared=shared)
        except Exception:
            out[scope] = {"ok": False, "scope": scope, "items": [],
                          "empty": ""}
    return out


def funds_report(scope: str) -> dict[str, Any]:
    """The 💰 Caixa view's payload: the movements CRUD table (aportes /
    retiradas, newest first) + the ledger KPIs (what the 💰 Caixa view
    renders) + the notes that make the balance's basis readable."""
    led = cash_ledger(scope)
    if not led["first_date"] and not led["movements"]:
        return {"ok": True, "empty": "no_txs"}
    t = led["totals"]
    movs = []
    for f in led["movements"]:
        movs.append({
            "id": f["id"],
            "account_id": f["account_id"],
            "date": f["date"],
            "date_br": _fmt_date(f["date"]),
            "kind": "aporte" if f.get("kind") == "deposit" else "retirada",
            "raw_amount": f["amount"],
            "amount_br": _brl2(f["amount"]),
            "note": f.get("note") or "",
        })
    kpis = [
        {"label": "Saldo de caixa", "value": _brl2(led["balance_today"]),
         "tooltip": "Aportes − retiradas + proventos creditados (data de "
                    "pagamento, JCP líquido do IRRF) − compras + vendas. "
                    "Compras sem saldo viram aporte implícito na própria "
                    "data — carteira sem registros de caixa lê saldo = "
                    "proventos + vendas."},
        {"label": "Aportes", "value": _brl2(t["deposits"]),
         "tooltip": "Total de dinheiro que entrou (a movimentações de "
                    "aporte registradas nesta conta)."},
        {"label": "Retiradas", "value": _brl2(t["withdraws"]),
         "tooltip": "Total de dinheiro que saiu (as retiradas)."},
        {"label": "Proventos creditados", "value": _brl2(t["dividends"]),
         "tooltip": "Dividendos + JCP (líquido do IRRF de 15%) creditados "
                    "na data de PAGAMENTO dos eventos cujo direito a "
                    "posição deste escopo tinha na data com."},
        {"label": "Compras", "value": _brl2(t["buys"]),
         "tooltip": "O custo total das compras (incluindo taxas)."},
        {"label": "Vendas", "value": _brl2(t["sells"]),
         "tooltip": "O produto total das vendas (já líquido de taxas)."},
        # [v2.2.0.1] THE AUDIT TWIN — the implicit total was in the
        # payload (implicit_total_br) but rendered NOWHERE: a book with
        # an uncovered buy "invented" aporte money that only moved the
        # saldo, with no line to reconcile ("it doesnt show the credit
        # on caixa or anywhere"). The KPI names the number; the 📖
        # Livro de caixa below lists every line.
        {"label": "Aportes implícitos", "value": _brl2(led["implicit_total"]),
         "tooltip": "O total que o caixa INVENTOU para cobrir compras "
                    "sem saldo na data — cada linha aparece no 📖 Livro "
                    "de caixa abaixo, na própria data. Um aporte "
                    "explícito registrado na data certa substitui a "
                    "linha implícita (é só registrar o aporte de "
                    "verdade)."},
    ]
    notes = [
        "O caixa alimenta o Retorno total (TWR + proventos) da aba 📈 "
        "Evolução: aportes/retiradas são fluxos externos, proventos e "
        "operações são internos.",
        "Compra sem saldo cobre com um APORTE IMPLÍCITO na própria data "
        "(a carteira sem registros de caixa continua lendo certo — "
        "compras 100% implicitamente financiadas).",
    ]
    dmeta = led["dividends_meta"]
    if dmeta.get("no_pay_date"):
        notes.append(f"⚠️ {dmeta['no_pay_date']} evento(s) de provento sem "
                     "data de pagamento — NÃO contam no caixa nem no "
                     "retorno total (ficam em A receber na aba 🪙 "
                     "Proventos até a fonte publicar a data).")
    if led["balance_today"] < 0:
        notes.append("⚠️ Saldo NEGATIVO — há retirada maior que o caixa; "
                     "confira as movimentações.")
    # [v2.2.0.1] THE AUDIT LEDGER — every line of the walk as a display
    # row (newest first, the movements table's own convention), with the
    # running consolidated saldo after each. This is the surface the
    # deleted-a-transaction story was missing: the saldo moved with no
    # visible line; now every credit/debit (buys, sells, dividends and
    # the implicit fills included) is one auditable line.
    _LEDGER_KINDS = {
        "deposit": ("➕ Aporte", "dep"),
        "withdraw": ("➖ Retirada", "wd"),
        "implicit": ("➕ Aporte implícito", "imp"),
        "dividend": ("💸 Provento", "div"),
        "buy": ("🛒 Compra", "buy"),
        "sell": ("💰 Venda", "sell"),
    }
    ledger = []
    for ev in led["events"]:
        label, k = _LEDGER_KINDS.get(ev["kind"], (ev["kind"], ev["kind"]))
        ledger.append({
            "date": ev["date"], "date_br": _fmt_date(ev["date"]),
            "kind": k, "label": label,
            "amount": ev["amount"], "amount_br": _brl2(ev["amount"]),
            "balance": ev["balance"],
            "balance_br": (_brl2(ev["balance"])
                           if ev["balance"] is not None else "—"),
            "account_id": ev["account_id"],
        })
    ledger.reverse()  # newest first
    # [v2.2.1.5] THE AUDIT-TRAIL DRILL-DOWN (the roadmap's item — "the
    # payload already carries implicit_by_account (per date × account);
    # a drilldown surface makes the total-return math reconcilable
    # against brokerage statements"): the implicit fills as DISPLAY
    # rows — one line per date × account, the registered aporte that
    # would replace each one. The KPI names the total; the drill-down
    # answers "where did this cash number come from", one click deep.
    _acc_names = led.get("account_names") or {}
    implicit_rows = []
    for k, v in (led.get("implicit_by_account") or {}).items():
        date_part, _, acc_id = str(k).partition("|")
        implicit_rows.append({
            "date": date_part,
            "date_br": _fmt_date(date_part),
            "account_id": acc_id,
            "account_name": _acc_names.get(acc_id, acc_id),
            "amount": v,
            "amount_br": _brl2(v),
        })
    implicit_rows.sort(key=lambda r: (r["date"], r["account_id"]),
                       reverse=True)
    return {
        "ok": True,
        "empty": None,
        "kpis": kpis,
        "movements": movs,
        "ledger": ledger,
        "implicit_total_br": _brl2(led["implicit_total"]),
        "implicit_rows": implicit_rows,
        "implicit_count": len(implicit_rows),
        "notes": notes,
    }


# ── [v2.1.10] THE 90-DAY CASH-FLOW PROJECTION (roadmap) ─────────────────────
#    The 💰 Caixa's "Projeção" read: the projected balance for the next
#    90 days — the recurrence sweep (aportes/retiradas + compras/vendas
#    agendadas), the DATED dividend receipts (payment already announced)
#    and the announced agenda (ex-date still ahead, estimated), walked
#    day by day over the current balance. The overdraft shows BEFORE it
#    happens.
#    [v2.1.13] THE PAINEL'S 30-DAY CALENDAR (minimax F1's other half):
#    ``days=30`` + ``include_darfs=True`` — the DARF due dates join the
#    walk (the IR month table's OPEN months), TTL-cached so the Painel
#    grid never replays the IR walk per build (the v2.1.8 lesson — the
#    DARF card left over exactly that).
#    [v2.1.14] ACCOUNT-LEVEL WALK (roadmap "Account-level cash
#    projection" — openai's v2.1.10 review, "the projection's two
#    omissions"): (1) the walk ran over ONE consolidated scalar, so
#    account A's cash silently funded account B's scheduled purchase —
#    each account now walks its OWN lane from its own ledger balance
#    (cash_ledger's new ``accounts`` map) and the overdraft warning
#    reads the MINIMUM ACCOUNT balance (the consolidated curve/chart/
#    events/KPIs stay exactly as they were — the per-account lines ride
#    NEW payload fields); (2) the dated-dividend step skipped every
#    qty ≤ 0, so a SHORT position's distribution debit never appeared —
#    quantities are now PER-ACCOUNT and SIGNED, mirroring the ledger's
#    own _dividend_cashflows (a short held at the data com PAYS the
#    distribution; the debit books on that account's walk).

_PROJECTION_DAYS = 90

# [v2.1.13] the DARF walk's module-level TTL cache: the IR replay is
# the one heavy read in the projection (it replays every user's whole
# history); the Painel card reads it through this 5-minute window so a
# grid build pays it at most once per TTL. The cache stores the
# post-attach month rows ONLY (the open DARFs' due dates + remaining).
# [v2.2.0.10] the resolved root JOINS the identity (the root-isolation
# contract — the rows derive from the root's own IR replay + the
# portfolio's DARF registry): a {root: {when, rows}} map — a root
# switch is a MISS, never the previous root's open-DARF agenda.
_DARF_CACHE_TTL = 300.0
_darf_cache: dict[str, dict[str, Any]] = {}


def _open_darf_events() -> list[dict[str, Any]]:
    """The OPEN DARF months (any user) — [{month, due_date, value,
    value_br, user}] — TTL-cached (see _DARF_CACHE_TTL), per root."""
    import time as _time
    # [v2.2.0.10] the root captured ONCE (the _ADJ_CACHE pattern): the
    # read and the publish share one identity — a data-root switch
    # mid-computation never stores root A's rows under root B.
    root = _data_root_key()
    now = _time.monotonic()
    entry = _darf_cache.get(root)
    if entry and entry["rows"] and now - entry["when"] < _DARF_CACHE_TTL:
        return entry["rows"]
    rows: list[dict[str, Any]] = []
    try:
        from webui.services.ir_helper import (
            attach_darf_payments,
            ir_report,
        )
        rep = ir_report("all")
        paid_by_user: dict[Any, set[str]] = {}
        payments: dict[tuple[Any, str], list[dict]] = {}
        try:
            from webui.services.portfolio import portfolio_service
            _psvc = portfolio_service()
            paid_by_user = _psvc.ir_darfs_paid()
            payments = _psvc.ir_darf_payments()
        except Exception:
            pass
        try:
            attach_darf_payments(rep, paid_by_user, payments)
        except Exception:
            pass
        for u in rep.get("users") or []:
            uname = str(u.get("name") or "")
            for m in u.get("months") or []:
                if not m.get("darfs"):
                    continue
                ds = m.get("darf_status") or {}
                if ds.get("status") == "pago":
                    continue
                value = float(ds.get("remaining") or m.get("due_total") or 0.0)
                if value <= 0.005:
                    continue
                from webui.ports import fmt_brl as _fb
                rows.append({
                    "month": str(m.get("month") or ""),
                    "due_date": str(m.get("due_date") or ""),
                    "value": round(value, 2),
                    "value_br": _fb(value),
                    "user": uname,
                })
    except Exception:
        # stale is better than nothing — the previous window's rows for
        # THIS root, never another root's.
        return (entry or {}).get("rows") or []
    _darf_cache[root] = {"when": now, "rows": rows}
    return rows


def cash_projection(scope: str, days: int = 90,
                    include_darfs: bool = False,
                    offline: bool = True) -> dict[str, Any]:
    """The 90-day projected balance walk for a scope (see the block
    comment). Returns the day-by-day curve, the dated events, the
    minimum balance + its date and the 90-day end balance.

    [v2.1.14] ACCOUNT-LEVEL WALK: the same day-by-day walk now runs
    PER ACCOUNT (each account starts from its own cash_ledger lane)
    beside the consolidated curve — the payload adds ``per_account``
    (one row per account), ``overdraft_account``/``warning_br`` (the
    WORST account when any lane dips below zero — the consolidated
    curve can stay positive while one account is deep in overdraft)
    and ``chart_accounts`` (one line per account over the same date
    grid). The ``overdraft`` flag reads the MINIMUM ACCOUNT balance
    now (plus the consolidated minimum — the DARF case, see the walk)
    so account A's cash can no longer silently fund account B's
    scheduled purchase. The dated-dividend step books PER-ACCOUNT,
    SIGNED quantities (a short held at the data com PAYS the
    distribution — the debit lands on that account's walk), mirroring
    the ledger's own _dividend_cashflows.

    [v2.1.13.1] ``offline=True`` BY DEFAULT — the v2.1.13 Painel
    💰-agenda card's stall report ("the grid never opened, 3 min"):
    the dividend walk rode ``events_for(offline=False)`` and fired
    the b3-dividends SELF-HEAL network sync per data-less held
    ticker (the new ``[b3_div] Fetching CCRO3...`` lines — a 30s
    httpx timeout EACH, sequentially). The projection is a LOCAL
    read everywhere now (the Painel card AND the 💰 Caixa tab);
    the sync stays where the user asks for it (Sincronização / the
    company page) — the v2.1.9 grid contract, finally honored by
    every walk this function owns."""
    from datetime import timedelta

    svc = portfolio_service()
    snap = svc._snapshot()
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    accounts = _scope_accounts(snap, scope)
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    # [v2.1.15.8] openai P3 #2 — ONE capture BEFORE the nested ledger:
    # the projection used to read the clock twice (its own + the
    # cash_ledger's internal one), a midnight-crossing request away
    # from two days in one payload.
    today = _brazil_today()   # [v2.1.15.7] mistral F3 — one page, one day
    led = cash_ledger(scope, offline=offline, today=today.isoformat())
    balance = float(led.get("balance_today") or 0.0)
    # [v2.1.14] the per-account lanes: each account's own 90-day walk
    # starts from its OWN ledger lane (cash_ledger's ``accounts`` map —
    # the acc_cash the ledger already maintained) instead of the
    # consolidated scalar, so a scheduled buy on account A can only
    # draw on A's cash. A zero-activity account has no lane in the
    # map (no movements ever) — it starts at 0.0, the honest flat line.
    led_accounts = led.get("accounts") or {}
    acc_names = {a["id"]: str(a.get("name") or a["id"])
                 for a in accounts}
    acc_start: dict[str, float] = {
        a["id"]: float(led_accounts.get(a["id"]) or 0.0)
        for a in accounts}

    days = max(1, min(365, int(days or _PROJECTION_DAYS)))
    horizon = today + timedelta(days=days)
    # (iso date, signed cash, label, estimated?, allocs, all_accounts)
    #   allocs      — {account_id: signed}: the per-account lanes this
    #                  event's cash hits (the SPLIT of the same money,
    #                  never extra money — the consolidated walk books
    #                  the full ``signed`` exactly as before);
    #   all_accounts — a PORTFOLIO-LEVEL event (no account lane): it
    #                  rides the consolidated walk once AND every
    #                  account's walk (the account-less-recurrence
    #                  convention below);
    #   allocs == {} — a CONSOLIDATED-ONLY event (the DARF debit: a
    #                  user-level IR obligation with no account).
    events: list[tuple[str, float, str, bool,
                       dict[str, float] | None, bool]] = []

    # ── 1. the recurrence sweep (funds + scheduled buys/sells) ─────────
    for r in snap.get("recurrences", []):
        if not r.get("enabled", True):
            continue
        # [v2.1.14] the account filter: a rule on an account OUT of this
        # scope stays out (the old behavior — recurrences carry their
        # account at creation and the materializer books on it). A
        # rule with NO account cannot come from the CRUD (its own
        # _validate_recurrence refuses an empty account) nor from the
        # materializer (an account-less rule stalls forever, never
        # booking) — it can only live in hand-edited store JSON, and
        # the projection rides it as a PORTFOLIO-LEVEL event: the
        # consolidated walk books it once and EVERY account's walk
        # carries it (the v2.1.14 convention for legacy specs without
        # an account lane — a fund/tx without an account is a
        # portfolio-level event).
        r_acc = r.get("account_id") or None
        if r_acc and r_acc not in account_ids:
            continue
        all_acc = r_acc is None
        try:
            after = date.fromisoformat(r["last_done"]) \
                if r.get("last_done") else (
                    date.fromisoformat(r["start_date"])
                    - timedelta(days=1))
        except (ValueError, KeyError, TypeError):
            after = today - timedelta(days=1)
        try:
            end = (date.fromisoformat(r["end_date"]) if r.get("end_date")
                   else horizon)
        except ValueError:
            end = horizon
        # the tx cash impact needs a price
        price = None
        # [v2.1.11] mistral 4 — the recurrence's own price MODE decides
        # the estimated flag: a market-price buy/sell books TODAY's
        # last close (an estimate by the rule's own docs), while a
        # fixed price is the contract's own number. The old
        # ``price is None`` at the append was DEAD code — the ``break``
        # above it already guaranteed a price.
        est_price = True
        if r.get("kind") == "tx":
            if r.get("price_mode") == "fixed":
                est_price = False
                try:
                    price = float(r.get("price"))
                except (TypeError, ValueError):
                    price = None
            if price is None:
                q = svc._quote(str(r.get("ticker") or ""))
                price = (q.get("close") if q else None)
        for _ in range(4):                       # ≤ 4 monthly occurrences
            occ = svc._next_occurrence(r, after)
            if occ is None or occ > horizon or occ > end:
                break
            iso = occ.isoformat()
            if r.get("kind") == "fund":
                if not isinstance(r.get("amount"), (int, float)):
                    break
                amt = float(r["amount"])
                signed = amt if r.get("fund_kind") == "deposit" else -amt
                label = ("Aporte recorrente" if signed > 0
                         else "Retirada recorrente")
                events.append((iso, signed, label, False,
                               None if all_acc else {r_acc: signed},
                               all_acc))
            else:
                try:
                    qty = float(r.get("quantity") or 0.0)
                except (TypeError, ValueError):
                    break
                fees = float(r.get("fees") or 0.0)
                if price is None or qty <= 0:
                    break
                if r.get("tx_type") == "buy":
                    signed = -(qty * price + fees)
                    label = f"Compra recorrente {r.get('ticker') or ''}"
                else:
                    signed = qty * price - fees
                    label = f"Venda recorrente {r.get('ticker') or ''}"
                # [v2.1.11] the market-price occurrences read
                # "(estimado)" — the same honest flag the dividend
                # branch carries (the label + the flag agree now).
                if est_price:
                    label += " (estimado)"
                events.append((iso, signed, label, est_price,
                               None if all_acc else {r_acc: signed},
                               all_acc))
            after = occ

    # ── 2. the dated dividend receipts (the pending Agenda rows) ──────
    #      Every event with a KNOWN payment date inside the window: the
    #      already-entitled ones (data com passada, JCP net of IRRF) are
    #      solid; the still-future data-com ones ride the current qty
    #      (estimated — honestly flagged).
    #      [v2.1.14] PER-ACCOUNT + SIGNED (the projection's omission #2,
    #      mirroring the ledger's own _dividend_cashflows): the qty is
    #      read PER ACCOUNT — each account books its own credit/debit,
    #      so a long in A and a short in B no longer net into one
    #      consolidated number — and a NEGATIVE qty (a short held at
    #      the data com) books a DEBIT on that account's walk: a short
    #      position PAYS the distribution. The old two skips (the
    #      ``qty > 1e-9`` liveness prefilter and the ``qty_at <= 1e-9``
    #      walk skip) made every short's debit vanish from the
    #      projection while the ledger booked it. The consolidated
    #      row stays ONE event per (ticker, pagamento) carrying the
    #      NET across accounts — the walk's old shape and number for
    #      long books.
    try:
        txs = [t for t in snap["txs"]
               if t.get("account_id") in account_ids]
        tickers = sorted({t.get("ticker") for t in txs if t.get("ticker")})
        # each account's TODAY qty, SIGNED — the future-data-com basis
        # and the liveness prefilter below.
        acc_today: dict[str, dict[str, float]] = {}
        for acc in accounts:
            acc_txs = [t for t in txs
                       if t.get("account_id") == acc["id"]]
            if not acc_txs:
                continue
            pos = svc._replay_for(
                acc["id"], acc_txs, rev=snap["rev"])[0]
            acc_today[acc["id"]] = {
                tk: float(p.get("qty") or 0.0)
                for tk, p in pos.items()
                if abs(float(p.get("qty") or 0.0)) > 1e-9}
        from webui.services.portfolio_provents import \
            _events as _prov_events
        from webui.services.portfolio_provents import _qty_at as _qat
        for tk in tickers:
            # liveness: some account still HELD the paper today —
            # |qty|, because a short-only book is live too (the old
            # positive-only prefilter is exactly what hid the shorts).
            if not any(abs(q.get(tk, 0.0)) > 1e-9
                       for q in acc_today.values()):
                continue
            try:
                evs = _prov_events(tk, offline=offline)
            except Exception:
                continue
            # the per-account ladders, ONCE per ticker (the same
            # entitlement source _dividend_cashflows rides — the qty
            # at the data com is this account's own run_qty).
            acc_ladder: dict[str, tuple[list[dict], list[str]]] = {}
            for acc in accounts:
                acc_txs = [t for t in txs
                           if t.get("account_id") == acc["id"]]
                rows = svc._ticker_ladder(acc_txs, tk)
                if rows:
                    acc_ladder[acc["id"]] = (
                        rows, [r_["date"] for r_ in rows])
            for ev in evs:
                pay = str(ev.get("pay_date") or "")[:10]
                ex = str(ev.get("ex_date") or "")[:10]
                rate = ev.get("rate")
                if not pay or rate is None:
                    continue
                try:
                    pay_d = date.fromisoformat(pay)
                    ex_d = date.fromisoformat(ex) if ex else today
                except ValueError:
                    continue
                if not today < pay_d <= horizon:
                    continue
                try:
                    tkey = str(ev.get("type_key") or "div")
                except Exception:
                    tkey = "div"
                # the qty at the DATA COM is the honest basis; a future
                # data com rides TODAY's qty (estimated).
                estimated = ex_d > today
                allocs: dict[str, float] = {}
                # every account rides — an account that held at the
                # data com keeps its entitlement even after selling the
                # position later (the ladder at the ex-date is the
                # basis; the old walk summed exactly these lanes).
                for acc in accounts:
                    aid = acc["id"]
                    if estimated:
                        q = acc_today.get(aid, {}).get(tk, 0.0)
                    else:
                        lad = acc_ladder.get(aid)
                        q = _qat(lad[0], lad[1], ex) if lad else 0.0
                    if abs(q) < 1e-9:
                        continue   # this account not entitled at the cum-date
                    net_acc = float(rate) * q \
                        * (0.85 if tkey == "jcp" else 1.0)
                    if abs(net_acc) >= 1e-9:
                        allocs[aid] = allocs.get(aid, 0.0) + net_acc
                net = math.fsum(allocs.values())
                if abs(net) < 1e-9:
                    # nothing for the consolidated walk (the lanes' net
                    # is zero — per-account debits/credits that cancel;
                    # the old walk skipped the same case).
                    continue
                events.append((pay, net,
                               f"Provento {tk}"
                               + (" (estimado)" if estimated else ""),
                               estimated, allocs, False))
    except Exception:
        pass

    # ── 3. [v2.1.13] the OPEN DARF months (the IR walk, TTL-cached) ───
    #      A month with an open DARF bills on its due date (the last
    #      business day of the following month); the value reads the
    #      OPEN part (the paid registry + the payments' own ladder).
    #      [v2.1.14] A DARF is a USER-level obligation — the IR month
    #      table maps per USER, not per account, and no honest split
    #      across the user's accounts exists — so it stays a
    #      CONSOLIDATED-ONLY event (empty allocs: it rides the
    #      consolidated walk, not any account lane). The per-account
    #      rows/charts disclose it via notes when it lands.
    darf_landed = False
    if include_darfs:
        try:
            for d in _open_darf_events():
                iso = str(d.get("due_date") or "")[:10]
                if not iso:
                    continue
                try:
                    if not today < date.fromisoformat(iso) <= horizon:
                        continue
                except ValueError:
                    continue
                m_ = str(d.get("month") or "")
                mm = f"{m_[5:7]}/{m_[:4]}" if len(m_) >= 7 else m_
                who = (f" · {d['user']}" if d.get("user") else "")
                events.append((iso, -float(d.get("value") or 0.0),
                               f"DARF IR {mm}{who}", False, {}, False))
                darf_landed = True
        except Exception:
            pass

    # ── the walk: day by day, the running projected balance ───────────
    #      [v2.1.14] TWO walks in one pass: ``run`` — the consolidated
    #      scalar, exactly the old curve (chart + events + KPIs read
    #      it unchanged) — and ``acc_run`` — each account's OWN lane,
    #      starting from its own ledger balance. Every event books its
    #      full ``signed`` on the consolidated walk; ``allocs`` routes
    #      the SAME money to the account lanes (a portfolio-level
    #      event rides every lane; a DARF's empty allocs ride none —
    #      the user-level IR obligation). An account's own movement
    #      dates are a subset of the consolidated grid's dates, so the
    #      per-account series sampled on that grid never miss a dip.
    events.sort(key=lambda e: e[0])
    by_day: dict[str, list[tuple[float, str, bool,
                                 dict[str, float] | None, bool]]] = {}
    for ev in events:
        by_day.setdefault(ev[0], []).append(ev[1:])
    points: list[tuple[str, float]] = []
    acc_series: dict[str, list[float]] = {a["id"]: [] for a in accounts}
    table_rows: list[dict[str, Any]] = []
    # [v2.1.15] THE COMBO's columns (the user's daily.png idea — the
    # Google-Charts look: per-day flow columns + the accumulated walk
    # line): the day's NET flow, aligned to the SAME grid the walk's
    # points ride (day 0 + every event day). Every event that lands on
    # a grid day nets into ONE column — the same booking the walk
    # itself applies — and a no-event grid day carries None (no
    # column, not a fake R$ 0,00 bar).
    day_flows: list[float | None] = []
    run = balance
    acc_run = dict(acc_start)
    acc_min = dict(acc_start)
    acc_min_day = {a["id"]: today.isoformat() for a in accounts}
    min_bal, min_day = balance, today.isoformat()
    d = today
    for _ in range(days + 1):
        iso = d.isoformat()
        day_net = math.fsum(signed
                            for signed, *_ in by_day.get(iso, []))
        for signed, label, est, allocs, all_acc in by_day.get(iso, []):
            run += signed
            if all_acc:
                for k in acc_run:
                    acc_run[k] += signed
            elif allocs:
                for k, v in allocs.items():
                    acc_run[k] = acc_run.get(k, 0.0) + v
            table_rows.append({
                "date": iso, "date_br": _fmt_date(iso),
                "label": label,
                "signed_br": (("+" if signed >= 0 else "−")
                              + _brl2(abs(signed))),
                "signed": round(signed, 2),
                "balance_br": _brl2(run),
                "balance": round(run, 2),
                "estimated": est,
            })
        if by_day.get(iso) or not points:
            points.append((iso, round(run, 2)))
            day_flows.append(round(day_net, 2) if by_day.get(iso)
                             else None)
            for aid in acc_series:
                acc_series[aid].append(round(acc_run[aid], 2))
        if run < min_bal:
            min_bal, min_day = run, iso
        for aid in acc_run:
            if acc_run[aid] < acc_min[aid]:
                acc_min[aid], acc_min_day[aid] = acc_run[aid], iso
        d += timedelta(days=1)
    end_bal = points[-1][1] if points else run

    # [v2.1.14] THE PER-ACCOUNT READ: one row per account (its own end
    # balance + its own minimum and the day it hits), and the WORST
    # account when any lane dips below zero — the overdraft warning
    # reads the MINIMUM ACCOUNT balance (the consolidated curve can
    # stay positive while one account is deep in overdraft: B's cash
    # was silently funding A's scheduled purchase).
    per_account: list[dict[str, Any]] = []
    worst_aid: str | None = None
    for a in accounts:
        aid = a["id"]
        per_account.append({
            "account": acc_names[aid], "account_id": aid,
            "end_balance": round(acc_run[aid], 2),
            "end_balance_br": _brl2(acc_run[aid]),
            "min": round(acc_min[aid], 2),
            "min_br": _brl2(acc_min[aid]),
            "min_date": acc_min_day[aid],
            "min_date_br": _fmt_date(acc_min_day[aid]),
        })
        if acc_min[aid] < 0.0 and (worst_aid is None
                                  or acc_min[aid] < acc_min[worst_aid]):
            worst_aid = aid
    overdraft_account: dict[str, Any] | None = None
    if worst_aid is not None:
        overdraft_account = {
            "account": acc_names[worst_aid], "account_id": worst_aid,
            "min": round(acc_min[worst_aid], 2),
            "min_br": _brl2(acc_min[worst_aid]),
            "min_date": acc_min_day[worst_aid],
            "min_date_br": _fmt_date(acc_min_day[worst_aid]),
        }
    warning_br: str | None = None
    if overdraft_account:
        warning_br = ("⚠️ Estouro na conta "
                      f"{overdraft_account['account']}: mínimo "
                      f"{overdraft_account['min_br']} em "
                      f"{overdraft_account['min_date_br']} — o caixa "
                      "consolidado não cobre por conta.")
    kpis = [
        {"label": "Saldo atual", "value": _brl2(balance),
         "tooltip": "O saldo consolidado do 💰 Caixa hoje (aportes − "
                    "retiradas + proventos creditados − compras + vendas)."},
        {"label": f"Saldo projetado ({days}d)",
         "value": _brl2(end_bal),
         "tooltip": "O saldo projetado para daqui a "
                    + str(days) + " dias: o saldo atual + as recorrências "
                    "(aportes, retiradas, compras e vendas agendadas) + os "
                    "proventos com data de pagamento anunciada na janela"
                    + (" + os DARFs em aberto (replay a cada 5 min)"
                       if include_darfs else "") + "."},
        {"label": "Mínimo projetado",
         "value": _brl2(min_bal),
         "tooltip": "O menor saldo da janela — em "
                    + _fmt_date(min_day) + ". Um mínimo negativo é o "
                    "estouro ANTES de acontecer."
                    # [v2.1.14] the worst ACCOUNT lane names itself when
                    # one exists — the consolidated minimum alone can read
                    # positive while a single account estoura.
                    + (f" O pior saldo POR CONTA: "
                       f"{overdraft_account['account']} — mínimo "
                       f"{overdraft_account['min_br']} em "
                       f"{overdraft_account['min_date_br']}."
                       if overdraft_account else "")},
    ]
    notes = [
        "Compras agendadas a PREÇO DE MERCADO usam o último fechamento "
        "sincronizado; regras com preço fixo usam o próprio preço.",
        "Proventos com data com ainda futura contam pela quantidade "
        "ATUAL (estimado — a data com pode mudar a posição).",
    ]
    # [v2.1.14] the DARF disclosure: the per-account rows/lines carry
    # no account lane for the user-level IR obligation — the honest
    # note when one landed in a multi-account scope.
    if darf_landed and len(accounts) > 1:
        notes.append("DARFs de IR são obrigação do usuário, sem conta "
                     "— entram só na curva consolidada (as linhas por "
                     "conta não os carregam).")
    chart = {
        # [v2.1.15] THE COMBO (the user's daily.png idea — the Google
        # Charts look): the day's NET flow as COLUMNS on the left axis
        # + the saldo walk as a LINE on the right axis, ONE canvas.
        # The client owns the full config (it always has — this dict
        # is the data transport); dataset[0] stays the walk (the
        # v2.1.14 lane pin) and dataset[1] joins as the columns. The
        # old SECOND canvas ("Saldo projetado por conta") is gone —
        # the account lanes join this same combo when 2+ exist, so a
        # single-account scope can never render the same curve twice.
        "type": "bar",
        "data": {
            "labels": [p[0] for p in points],
            "datasets": [
                {
                    "label": "Saldo projetado",
                    "type": "line",
                    "data": [p[1] for p in points],
                    "borderColor": "#0d9488", "backgroundColor": "#0d9488",
                    "pointRadius": 0, "tension": 0.1, "spanGaps": True,
                    "fill": False, "yAxisID": "y1",
                },
                {
                    "label": "Fluxo do dia",
                    "type": "bar",
                    "data": day_flows,
                    "yAxisID": "y",
                },
            ],
        },
        "options": {
            "scales": {"y": {"title": {"display": True,
                                       "text": "Fluxo do dia (R$)"}},
                       "y1": {"title": {"display": True,
                                        "text": "Saldo (R$)"}}},
            "plugins": {"legend": {"display": True}},
        },
    }
    # [v2.1.14] the PER-ACCOUNT chart: one line per account over the
    # SAME date grid as the consolidated chart (day 0 + every event
    # day — each account's own movement dates are a subset, so its
    # dips always land on the grid). Minimal datasets on purpose: the
    # client owns the palette/theme (the same contract the main chart
    # rides, minus the styling the client re-applies anyway).
    # [v2.1.15] the second canvas is GONE — these lanes join the
    # COMBO above (the daily.png idea: bars + every walk line on one
    # canvas); the payload key survives so the >1-lane guard and the
    # lane data ride unchanged.
    chart_accounts = {
        "labels": [p[0] for p in points],
        "datasets": [{"label": acc_names[a["id"]],
                      "data": acc_series[a["id"]]}
                     for a in accounts],
    }
    return {
        "ok": True, "empty": None,
        "balance_today_br": _brl2(balance),
        "end_br": _brl2(end_bal),
        "min_br": _brl2(min_bal), "min_date": min_day,
        "min_date_br": _fmt_date(min_day),
        # [v2.1.14] the flag reads the MINIMUM ACCOUNT balance now (a
        # lane below zero fires it even with the consolidated curve
        # positive — B's cash can no longer silently fund A's buy),
        # PLUS the consolidated minimum — the one case it fires alone
        # is a DARF debit (a user-level obligation with no lane;
        # without DARFs the consolidated curve is the day-end sum of
        # the lanes, so a negative consolidated already implies a
        # negative lane). Never more silent than v2.1.13, strictly
        # louder where it matters.
        "overdraft": bool(min_bal < 0 or overdraft_account is not None),
        # [v2.1.14] the account-level reads (all additive — the client
        # renders per_account's rows, the second chart from
        # chart_accounts, and the warning line from warning_br).
        "per_account": per_account,
        "overdraft_account": overdraft_account,
        "warning_br": warning_br,
        "chart_accounts": chart_accounts,
        "kpis": kpis, "chart": chart,
        "events": table_rows,
        "notes": notes,
    }


# ── the report ───────────────────────────────────────────────────────────────

def performance_report(scope: str) -> dict[str, Any]:
    """The 📈 Evolução view: curve + XIRR/TWR + benchmarks."""
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not snap["users"]:
        return {"ok": True, "empty": "no_users"}
    if not accounts:
        return {"ok": True, "empty": "no_accounts"}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    # [v2.0.13] A CASH-ONLY book still reports (openai 1.5): the old
    # ``if not txs: no_txs`` exit hid a legitimate aporte-only book
    # (money in the caixa, no buys yet) — the Evolução view blanked
    # while the Caixa view showed the money, and the flow-adjusted
    # benchmarks ("what would the same R$ have earned") were exactly
    # the question the cash-only investor asks. no_txs now requires
    # no transactions AND no cash movements; a fund-only book walks
    # the same aporte-first window the aporte-before-buy book already
    # rides ([v2.0.10] mistral B3).
    today = _brazil_today().isoformat()   # [v2.1.15.7] mistral F3
    fund_dates_all = [f.get("date") for f in (snap.get("funds") or [])
                      if f.get("account_id") in account_ids and f.get("date")]
    # [v2.2.1.16] openai 2 — THE WINDOW READS SETTLED DATES ONLY: the
    # measurement period (first_date · perf_start · the days counters)
    # is money that HAS happened — a movement dated AFTER today is a
    # scheduled flow (the same settled/future seam the TWR chain, the
    # ledger and today's balance already own). The old gate answered
    # a FUTURE-ONLY book (no txs, one aporte dated next week) with a
    # live report whose window started in the future — price_days and
    # total_days NEGATIVE, perf_start after today, the monthly grid's
    # ``perf_start <= g <= today`` filter emptying every point — the
    # scheduled money moved the measurement itself. A scheduled-only
    # book owns no window at all: the honest not-yet-started empty
    # (the Caixa tab still shows the scheduled rows — the funds
    # table never filtered them).
    fund_dates_settled = [d for d in fund_dates_all if str(d) <= today]
    tx_dates_settled = [str(t.get("date") or today) for t in txs
                        if str(t.get("date") or today) <= today]
    if not tx_dates_settled and not fund_dates_settled:
        return {"ok": True, "empty": "no_txs"}
    # [v2.0.13] no SETTLED trades → the window starts at the first
    # settled fund date (the cash-only book above); with settled
    # trades it stays the first settled tx.
    first_date = (min(tx_dates_settled) if tx_dates_settled
                  else min(fund_dates_settled))
    # [v2.0.10] The days counter starts HERE, before either TWR branch
    # (the external review round's P1, openai 1.4): ``days`` used to be
    # assigned only inside the price-TWR branch — a book with ONLY corp
    # txs + a fund aporte left it UNBOUND at the total-return
    # annualization (UnboundLocalError → HTTP 500). Two separate windows
    # now: price_days (first tx) and total_days (first EXTERNAL flow —
    # an aporte that predates the first buy widens the total window,
    # which the benchmarks and the grid follow below).
    price_days = (date.fromisoformat(today) -
                  date.fromisoformat(first_date)).days

    # [v2.0.10] The benchmark/window base includes FUND dates (mistral
    # B3): an aporte before the first buy is part of the book's window —
    # the curve, the benchmarks and the notes start there (not at the
    # first trade only).
    # [v2.0.14] deepseek 7 — the SECOND _snapshot() call is gone:
    # fund_dates_all (the first snapshot's read) IS this list; the
    # mtime-cached duplicate made perf_start and fund_dates disagree
    # whenever the background metadata thread wrote between the two
    # calls (rare, but the pattern was one extra snapshot per report).
    # [v2.2.1.16] openai 2 — the benchmark base is the SETTLED list
    # (the window never rides a scheduled aporte's date).
    fund_dates = fund_dates_settled
    perf_start = min([first_date, *fund_dates]) if fund_dates else first_date
    total_days = (date.fromisoformat(today) -
                  date.fromisoformat(perf_start)).days

    # Per (account, ticker): the engine ladder + its date column; the
    # price map for the ticker (window padded to the month start for
    # the last-close-≤-date lookups).
    tickers: set[str] = set()
    for t in txs:
        if t.get("ticker"):
            tickers.add(t["ticker"])
    ladders: list[dict[str, Any]] = []
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        for tk in sorted(tickers):
            rows = svc._ticker_ladder(acc_txs, tk)
            if rows:
                ladders.append({"ticker": tk, "rows": rows,
                                "dates": [r["date"] for r in rows]})

    # [v2.0.11] The price window starts at PERF_START (deepseek's
    # overlooked finding): an aporte in January with the first buy in
    # February used to leave every January grid point without a price
    # (``px_from`` keyed on the first TRADE's month) — the benchmark
    # line started a month late while the total line started in
    # January. The month of perf_start covers both.
    px_from = perf_start[:8] + "01"
    prices: dict[str, tuple[list[str], list[float]]] = {}
    missing_px: list[str] = []
    for tk in sorted(tickers):
        pm = _price_map(tk, px_from, today)
        prices[tk] = pm
        if not pm[0]:
            missing_px.append(tk)

    def value_at(when: str) -> tuple[float, bool]:
        """Book value at close of ``when`` (+ completeness flag)."""
        total = 0.0
        complete = True
        for l in ladders:
            rows, dates = l["rows"], l["dates"]
            # quantity held after every tx dated ≤ when
            i = _bisect_right_str(dates, when)
            if i == 0:
                continue
            qty = rows[i - 1]["run_qty"]
            if abs(qty) < 1e-9:
                continue
            dates_px, closes_px = prices.get(l["ticker"], ([], []))
            px = _last_close_le(dates_px, closes_px, when)
            if px is None:
                complete = False
                continue
            total += px * qty
        return total, complete

    # Cashflows by date (investor perspective: in = buy cost, out =
    # sell proceeds — CF(d) is the money that ENTERED the book on d).
    cf_by_date: dict[str, float] = {}
    for t in txs:
        d = t.get("date") or ""
        if not d or t.get("type") == "corp":
            continue
        q = float(t.get("quantity") or 0.0)
        p = float(t.get("price") or 0.0)
        fees = float(t.get("fees") or 0.0)
        if t.get("type") == "buy":
            cf_by_date[d] = cf_by_date.get(d, 0.0) + (q * p + fees)
        else:
            cf_by_date[d] = cf_by_date.get(d, 0.0) - (q * p - fees)

    tx_dates = sorted(cf_by_date)

    # ── TWR: chained between cashflow dates ──
    # Convention: the cashflow executes AT the day's close (the bought
    # shares sit in V(d) at that day's price — they earned nothing on
    # their own entry day), so r_i = (V(d_i) − CF(d_i)) / V(d_{i−1}) − 1.
    # Verified: buy 100@10 → sell 50@12 gives (600−(−600))/1000 − 1 =
    # +20% — exactly the market move of the held book, timing-free.
    twr_total: float | None = None
    twr_annual: float | None = None
    twr_sign_flip = False
    partial = False
    if len(tx_dates) >= 1:
        chain = 1.0
        prev_v: float | None = None
        for i, d in enumerate(tx_dates):
            v, comp = value_at(d)
            if not comp:
                partial = True
            if i == 0 or prev_v is None or abs(prev_v) < 1e-9:
                prev_v = v
                continue
            denom = prev_v
            numer = v - cf_by_date[d]
            if abs(denom) > 1e-9:
                ratio = numer / denom
                # [v1.22.4] A negative sub-period ratio (the book value
                # and the prior book have OPPOSITE signs) makes the
                # chained product negative — no return interpretation
                # exists. Flag it, show no TWR, keep the curve honest.
                if ratio < 0:
                    twr_sign_flip = True
                chain *= ratio
            prev_v = v
        # final leg to today (no cashflow assumed after the last tx date)
        if tx_dates and tx_dates[-1] < today:
            v_end, comp = value_at(today)
            if not comp:
                partial = True
            if prev_v is not None and abs(prev_v) > 1e-9:
                ratio = v_end / prev_v
                if ratio < 0:
                    twr_sign_flip = True
                chain *= ratio
        if twr_sign_flip:
            # The chain crossed zero — "return" is undefined (a short
            # book flipping against a long one, or a buy far above the
            # day's close). Honest: no number, an explanatory note.
            twr_total = None
        elif chain > 0:
            twr_total = chain - 1.0
            twr_annual = _annualize(twr_total, price_days)
        else:
            twr_total = None

    # ── XIRR ──
    flows: list[tuple[str, float]] = []
    for d in tx_dates:
        # money that entered the book is a NEGATIVE flow (deposit)
        flows.append((d, -cf_by_date[d]))
    final_value, comp_final = value_at(today)
    if not comp_final:
        partial = True
    xirr = None
    if flows and final_value != 0.0:
        flows.append((today, final_value))
        xirr = _xirr(flows)

    # ── [v2.0.9] THE TOTAL-RETURN LEDGER — proventos + caixa + aportes ──
    # V_total(t) = stocks(t) + cash(t); EXTERNAL flows only break the
    # TWR chain (aportes + implicit deposits − retiradas) — buys, sells
    # and the proventos credited are internal. A legacy book with no
    # cash records degenerates to the price model + dividends kept as
    # cash (every buy implicitly funded at its own date).
    # [v2.1.15.8] openai P3 #2 — ONE DATE FOR THE WHOLE REQUEST: the
    # captured today flows into the nested cash_ledger (its own
    # _brazil_today() read could roll a different day across Brasília
    # midnight mid-request) and the grid compares against the captured
    # date object, not a fresh clock read inside the loop.
    ledger = cash_ledger(scope, today=today)
    div_net = ledger["totals"]["dividends"]
    ext_by_date: dict[str, float] = {}
    for d, v in ledger["implicit"].items():
        ext_by_date[d] = ext_by_date.get(d, 0.0) + v
    for f in ledger["movements"]:
        # [v2.2.1.15] openai 3 — the TWR's external-flow chain stops at
        # TODAY: a movement dated after today is a SCHEDULED flow (the
        # projection layer's own walk), never an external flow a
        # total-return measured TO today chains through.
        if str(f.get("date") or "") > today:
            continue
        signed = f["amount"] if f.get("kind") == "deposit" \
            else -f["amount"]
        ext_by_date[f["date"]] = ext_by_date.get(f["date"], 0.0) + signed
    ext_dates = sorted(ext_by_date)
    balance_at = ledger["balance_at"]

    def value_total_at(when: str) -> tuple[float, bool]:
        stocks, comp = value_at(when)
        return stocks + balance_at(when), comp

    twr_total_return: float | None = None
    twr_annual_return: float | None = None
    twrt_sign_flip = False
    if ext_dates:
        chain = 1.0
        prev_v: float | None = None
        for i, d in enumerate(ext_dates):
            v, comp = value_total_at(d)
            if not comp:
                partial = True
            if i == 0 or prev_v is None or abs(prev_v) < 1e-9:
                prev_v = v
                continue
            numer = v - ext_by_date[d]
            if abs(prev_v) > 1e-9:
                ratio = numer / prev_v
                if ratio < 0:
                    twrt_sign_flip = True
                chain *= ratio
            prev_v = v
        if ext_dates[-1] < today:
            v_end, comp = value_total_at(today)
            if not comp:
                partial = True
            if prev_v is not None and abs(prev_v) > 1e-9:
                ratio = v_end / prev_v
                if ratio < 0:
                    twrt_sign_flip = True
                chain *= ratio
        if twrt_sign_flip:
            twr_total_return = None
        elif chain > 0:
            twr_total_return = chain - 1.0
            twr_annual_return = _annualize(twr_total_return, total_days)

    v_total_final, comp_total_final = value_total_at(today)
    if not comp_total_final:
        partial = True
    xirr_total_return: float | None = None
    flows_total = [(d, -ext_by_date[d]) for d in ext_dates]
    if flows_total and v_total_final != 0.0:
        flows_total.append((today, v_total_final))
        xirr_total_return = _xirr(flows_total)

    # ── benchmarks over the same window ──
    # [v2.0.10] The window is perf_start (funds included — mistral B3):
    # an aporte before the first buy is part of the book's own window;
    # the benchmarks cover it too.
    cdi, cdi_prov = _cdi_daily(perf_start, today)
    cdi_total = None
    if cdi:
        cdi_total = 1.0
        for _d, f in cdi:
            cdi_total *= f
        cdi_total -= 1.0
    days = total_days
    cdi_annual = _annualize(cdi_total, days)

    ibov_dates, ibov_closes = _price_map("BOVA11", px_from, today)
    ibov_total = None
    if ibov_dates:
        start_px = _last_close_le(ibov_dates, ibov_closes, perf_start)
        end_px = _last_close_le(ibov_dates, ibov_closes, today)
        if start_px and start_px > 0 and end_px:
            ibov_total = end_px / start_px - 1.0
    ibov_annual = _annualize(ibov_total, days)

    # [v1.22.4] IVVB11 — the S&P 500 by proxy (the B3-listed ETF that
    # tracks the index in BRL). Same window, same treatment as BOVA11.
    ivvb_dates, ivvb_closes = _price_map("IVVB11", px_from, today)
    ivvb_total = None
    if ivvb_dates:
        start_px = _last_close_le(ivvb_dates, ivvb_closes, perf_start)
        end_px = _last_close_le(ivvb_dates, ivvb_closes, today)
        if start_px and start_px > 0 and end_px:
            ivvb_total = end_px / start_px - 1.0
    ivvb_annual = _annualize(ivvb_total, days)

    # ── the curve grid: month ends + today ──
    # [v2.0.10] from perf_start (the aporte-first book's window — the
    # total line starts there, not at the first trade).
    # [v2.0.14] THE MOVEMENT DATES JOIN THE GRID (openai 3): the grid
    # carried only month ends + today, so a cash-only book whose deposit
    # AND full withdrawal both fell between sampled dates rendered every
    # point zero — the report was non-empty (valid movements existed) but
    # curve_labels/curve_total stayed EMPTY: no TOTAL line showed the
    # money was ever there. Every external-flow date now rides the grid
    # alongside the month ends, so the curve shows the money's whole
    # round trip (deposit → withdrawal) even inside one month.
    grid: list[str] = []
    d0 = date.fromisoformat(perf_start)
    today_d = date.fromisoformat(today)   # [v2.1.15.8] openai P3 #2
    cur = d0
    while True:
        grid.append(_month_end(cur).isoformat())
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)
        if cur > today_d:   # [v2.1.15.7] mistral F3 — one clock, captured
            break
    grid.append(today)
    grid_set = {g for g in grid if perf_start <= g <= today}
    grid_set.update(d for d in ext_dates if perf_start <= d <= today)
    grid = sorted(grid_set)

    curve_labels: list[str] = []
    curve_pat: list[float] = []
    curve_total: list[float] = []
    curve_cdi: list[float | None] = []
    curve_ibov: list[float | None] = []
    curve_ivvb: list[float | None] = []
    pat0 = None
    # [v2.0.11] THE FLOW-ADJUSTED BENCHMARKS (the user's ask): the
    # benchmark lines no longer scale passively from the window's
    # first total — they apply the SAME external flows (aportes +
    # aportes implícitos − retiradas) the patrimônio line consumed:
    # every aporte "buys" the benchmark at its own date, every retirada
    # "sells" at its own date, so CDI/BOVA11/IVVB11 follow the money
    # actually invested over time and the lines read against
    # "Patrimônio total" as a real "what if I had put the SAME money
    # there" comparison (the old passive scaling read every later
    # aporte as instant benchmark under-performance — the line never
    # grew as more money entered).
    ext_flows = sorted(ext_by_date.items())
    # CDI prefix products: cum[i] = Π factors through cdi day i — the
    # factor from date d to g is cum(g) / cum(d) (money earns from the
    # day AFTER it lands, matching a same-day buy at the close).
    cdi_days = [dd for dd, _ in cdi]
    cdi_cums: list[float] = []
    _acc_cdi = 1.0
    for _dd, _f in cdi:
        _acc_cdi *= _f
        cdi_cums.append(_acc_cdi)

    def _cdi_cum_at(x: str) -> float | None:
        i = _bisect_right_str(cdi_days, x)
        return cdi_cums[i - 1] if i > 0 else None

    def _bench_cdi(g: str) -> float | None:
        """Σ flows × CDI growth from each flow's own date to g."""
        if not cdi or not ext_flows:
            return None
        cg = _cdi_cum_at(g)
        if cg is None:
            return None
        total = 0.0
        for d, amt in ext_flows:
            if d > g:
                break
            cd = _cdi_cum_at(d)
            if cd is None or cd <= 0:
                # [v2.0.13] A flow before the CDI series' first day
                # grows FROM THE SERIES' START (mistral D-O4 — mirror
                # of _bench_px's px_closes[0] fallback): the old
                # ``continue`` dropped the flow's PRINCIPAL from the
                # CDI line forever, understating the benchmark by the
                # full grown amount with no note.
                cd = cdi_cums[0]
            total += amt * (cg / cd)
        return total

    def _bench_px(g: str, px_dates: list[str],
                  px_closes: list[float]) -> float | None:
        """Σ flows × price growth from each flow's own date to g
        (each aporte buys at the last close ≤ its date)."""
        if not px_dates or not ext_flows or not px_closes:
            return None
        pg = _last_close_le(px_dates, px_closes, g)
        if pg is None or pg <= 0:
            return None
        total = 0.0
        for d, amt in ext_flows:
            if d > g:
                break
            pd = _last_close_le(px_dates, px_closes, d)
            if pd is None or pd <= 0:
                # a flow before the benchmark's first bar (rare — the
                # window starts at perf_start's month): buy at the
                # earliest close we know.
                pd = px_closes[0]
            total += amt * (pg / pd)
        return total

    for g in grid:
        v, comp = value_at(g)
        if not comp:
            partial = True
        # [v2.0.14] The TOTAL line anchors on its OWN first non-zero
        # point (openai 3's completion): the old anchor read only the
        # STOCK value, so a cash-only book that withdrew everything
        # after the deposit anchored NOTHING — every later point read
        # "nothing at all yet" and the whole round trip (1000 in → 0
        # out) vanished. g_total anchors the cash-first book; once
        # anchored, the zero points after a full withdrawal append
        # honestly (the money was there, then it left).
        # [v2.0.16] mistral's Round-F micro — computed ONCE now (the
        # g_total_early twin duplicated v + balance_at(g) per grid
        # point; the balance walk runs one time per date).
        g_total = v + balance_at(g)
        if pat0 is None and abs(v) > 1e-9:
            pat0 = v
        elif pat0 is None and abs(g_total) > 1e-9:
            pat0 = g_total
        # [v2.0.10] A grid point before the first BUY (an aporte-only
        # month) still counts: the total line starts at the aporte (100%
        # caixa) and the price line reads an honest 0 — the old
        # pat0-gate skipped the cash-only prefix an early aporte creates.
        if pat0 is None and abs(g_total) < 1e-9:
            continue            # nothing at all yet (no stock, no cash)
        curve_labels.append(g)
        curve_pat.append(round(v, 2))
        # [v2.0.9] The TOTAL patrimônio line — stocks + the cash ledger
        # (aportes + proventos pagos + vendas − compras − retiradas):
        # the distance between the two lines IS the cash the book paid
        # the investor that the price line never showed.
        curve_total.append(round(g_total, 2))
        # [v2.0.11] Each benchmark = the same flows grown from their
        # own dates (see _bench_cdi/_bench_px above); None when the
        # series or the flows are missing keeps the line honest.
        bc = _bench_cdi(g)
        curve_cdi.append(round(bc, 2) if bc is not None else None)
        # [v2.0.13] The price benchmarks ride whenever the PRICE SERIES
        # exists (openai 1.4): the old gate also required a valid
        # start close AT perf_start (``ibov_total is not None``), so a
        # book that starts before the ETF's first bar never got the
        # line at all — even though _bench_px's own earliest-close
        # fallback ("buy at the first bar we know") was built exactly
        # for that case and the gate made it unreachable. The pure-window
        # KPI (ibov_total/ivvb_total) stays responsible for its own
        # card; the LINE only needs prices + flows.
        bb = _bench_px(g, ibov_dates, ibov_closes) if ibov_dates else None
        curve_ibov.append(round(bb, 2) if bb is not None else None)
        # [v1.22.4] the S&P 500 (BRL) line — IVVB11 over the same grid.
        bi = _bench_px(g, ivvb_dates, ivvb_closes) if ivvb_dates else None
        curve_ivvb.append(round(bi, 2) if bi is not None else None)

    has_short = any(
        abs(l["rows"][-1]["run_qty"]) > 1e-9 and l["rows"][-1]["run_qty"] < 0
        for l in ladders if l["rows"])

    # [v2.0.9] PRICE vs TOTAL — the review round's #1 ask: the same
    # screen reads both numbers, so a dividend-heavy book no longer
    # looks like it underperforms. The annualized card rides the TOTAL
    # (the investor's real rate); the price cards keep their own rows.
    kpis = [
        {"label": "Retorno de preço (TWR)", "value": _pct(twr_total),
         "tooltip": "Retorno ponderado pelo tempo — encadeia os retornos "
                    "entre cada movimentação; imune ao timing dos aportes. "
                    "SÓ O PREÇO das posições (compras/vendas como "
                    "fluxos) — os proventos ficam de fora."},
        {"label": "Retorno total (TWR + proventos)",
         "value": _pct(twr_total_return),
         "tooltip": "O TWR da carteira COM caixa: patrimônio = posições "
                    "+ caixa (aportes, proventos CREDITADOS na data de "
                    "pagamento — JCP líquido do IRRF —, vendas); fluxos "
                    "externos = aportes e retiradas. A diferença para o "
                    "de preço é o que o caixa rendeu."},
        {"label": "TWR anualizado — total", "value": _pct(twr_annual_return),
         "tooltip": "O retorno total (com proventos) anualizado pelo "
                    "período em dias."},
        {"label": "XIRR — preço", "value": _pct(xirr),
         "tooltip": "Retorno ponderado pelo dinheiro — a taxa que zera o "
                    "valor presente dos fluxos (compras negativas, vendas "
                    "e o valor atual positivo). Só o preço das posições."},
        {"label": "XIRR — total (proventos)",
         "value": _pct(xirr_total_return),
         "tooltip": "O XIRR com o caixa na conta: proventos creditados "
                    "entram como fluxo interno (na data de pagamento, "
                    "JCP líquido), o patrimônio terminal inclui o saldo "
                    "de caixa."},
        {"label": "CDI no período",
         "value": _pct(cdi_total),
         "tooltip": ("CDI acumulado no mesmo intervalo. Fonte: "
                     + cdi_prov["source"] + "."
                     + (" Estimativa: a série diária do SGS veio "
                        "incompleta (" + f"{cdi_prov.get('coverage', 0):.0%}"
                        + " do período) — o número vem da taxa mensal "
                        "do DDM derivada em base diária (252)."
                        if cdi_prov.get("degraded_daily") else ""))},
        {"label": "CDI anualizado", "value": _pct(cdi_annual), "tooltip":
         "O acumulado do CDI anualizado pelo período em dias."},
        {"label": "IBOV (via BOVA11)", "value": _pct(ibov_total),
         "tooltip": "Retorno do BOVA11 (ETF que replica o Ibovespa) no "
                    "mesmo intervalo — proxy do índice."},
    ]
    if ibov_total is not None:
        kpis.append({"label": "IBOV anualizado", "value": _pct(ibov_annual),
                     "tooltip": "O retorno do BOVA11 anualizado."})
    if ivvb_total is not None:
        kpis.append({"label": "S&P 500 (via IVVB11)", "value": _pct(ivvb_total),
                     "tooltip": "Retorno do IVVB11 (ETF B3 que replica o "
                                "S&P 500, em R$) no mesmo intervalo — "
                                "inclui o câmbio."})
        kpis.append({"label": "S&P 500 anualizado", "value": _pct(ivvb_annual),
                     "tooltip": "O retorno do IVVB11 anualizado."})

    notes = [
        "Janela: " + _fmt_date(perf_start) + " → " + _fmt_date(today)
        + f" ({days} dias).",
        "XIRR — preço usa os fluxos das transações + o valor atual da "
        "carteira; TWR encadeia os retornos entre movimentações "
        "(cashflow no fim do dia).",
        "[v2.0.9] As cartas TOTAL: proventos creditados na DATA DE "
        "PAGAMENTO (a data com é só o direito; JCP líquido do IRRF de "
        "15%), aportes/retiradas como fluxos externos (aba 💰 Caixa), e "
        "compra sem saldo cobre com um aporte implícito na própria data "
        "— carteira sem registros de caixa lê igual ao modelo antigo.",
        "IBOV aproximado pelo BOVA11 e S&P 500 pelo IVVB11 (ETFs B3 em "
        "R$) — os índices em si não têm série no cotahist.",
        # [v2.0.11] The benchmark-curve methodology note (the user's
        # ask, made explicit at the point of reading): the lines apply
        # the SAME money, so a growing aporte line grows the benchmarks
        # too; the KPI percentages stay the pure window returns.
        "[v2.0.11] As linhas de benchmark do gráfico aplicam os MESMOS "
        "fluxos externos da carteira (aportes e aportes implícitos "
        "entram na data de cada um; retiradas saem na data de cada uma) "
        "— o mesmo dinheiro aplicado em CDI/BOVA11/IVVB11, comparável "
        "ao Patrimônio total linha a linha. Os percentuais dos cards "
        "acima continuam o retorno PURO da janela (sem aportes). "
        "BOVA11/IVVB11 carregam só o PREÇO do ETF (price-return — os "
        "proventos que os ETFs distribuem ficam fora da linha).",
    ]
    if div_net:
        notes.append(f"Proventos creditados no período (líquido): "
                     f"{_brl(div_net)} — a diferença entre o retorno "
                     f"total e o de preço.")
    dmeta = ledger["dividends_meta"]
    if dmeta.get("no_pay_date"):
        notes.append(f"⚠️ {dmeta['no_pay_date']} evento(s) sem data de "
                     "pagamento — NÃO contam no caixa nem neste retorno "
                     "(ficam em A receber na aba 🪙 Proventos até a "
                     "fonte publicar a data).")
    if twr_sign_flip or twrt_sign_flip:
        notes.append("⚠️ O patrimônio trocou de sinal entre "
                     "movimentações (short ou compra muito acima do "
                     "fechamento) — o TWR ficaria sem sentido; só a "
                     "curva e o XIRR são mostrados.")
    if has_short:
        notes.append("⚠️ Há posição vendida a descoberto aberta — TWR/XIRR "
                     "são aproximações (patrimônio negativo não tem taxa "
                     "interna de retorno bem definida).")
    if missing_px:
        notes.append("⚠️ Sem histórico de preços para "
                     + ", ".join(missing_px)
                     + " — os períodos antes da primeira cotação ficam "
                       "incompletos.")
    if partial:
        notes.append("⚠️ Alguns pontos da curva não têm cotação para todos "
                     "os ativos (papel ilíquido) — valores parciais.")
    if not cdi:
        notes.append("CDI indisponível — sincronize a fonte sgs (BCB) na "
                     "página Sincronização.")
    elif cdi_prov.get("degraded_daily"):
        notes.append("⚠️ CDI estimado: a série diária do SGS veio "
                     f"incompleta ({cdi_prov.get('coverage', 0):.0%} do "
                     "período) — derivado da taxa mensal do DDM "
                     "(base 252).")

    return {
        "ok": True,
        "empty": None,
        "from": perf_start,
        "to": today,
        "days": days,
        "kpis": kpis,
        "xirr": xirr,
        "twr_total": twr_total,
        "twr_annual": twr_annual,
        # [v2.0.9] the TOTAL twins (proventos + caixa) + the CDI source
        "xirr_total": xirr_total_return,
        "twr_total_return": twr_total_return,
        "twr_annual_return": twr_annual_return,
        "cdi_source": cdi_prov["source"],
        "dividends_net": round(div_net, 2),
        "cash_balance": ledger["balance_today"],
        "cdi_total": cdi_total,
        "cdi_annual": cdi_annual,
        "ibov_total": ibov_total,
        "ibov_annual": ibov_annual,
        "ivvb_total": ivvb_total,
        "ivvb_annual": ivvb_annual,
        "curve": {
            "labels": curve_labels,
            "patrimonio": curve_pat,
            "total": curve_total,
            "cdi": curve_cdi,
            "ibov": curve_ibov,
            "ivvb": curve_ivvb,
        },
        "final_value_br": _brl(final_value),
        "final_value_total_br": _brl(v_total_final),
        "notes": notes,
        # [v2.1.15.5] the LIVE pill's own dot state (the user's ask:
        # "green dot while stock exchange is open and can turn red
        # while its closed") — the perf payload renders the Evolução
        # pill bar, so the dot paints as soon as the pane opens.
        "b3_open": b3_session_state()["b3_open"],
        "b3_label": b3_session_state()["b3_label"],
    }


def _bisect_right_str(dates: list[str], when: str) -> int:
    """bisect.bisect_right for a sorted ISO-date list (local, no import
    drift — the stdlib bisect is used elsewhere; this keeps the module
    import-light for the common path)."""
    lo, hi = 0, len(dates)
    while lo < hi:
        mid = (lo + hi) // 2
        if dates[mid] <= when:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _sbrl(v: float | None) -> str | None:
    """The SIGNED BRL cell (positive green / negative red — the client's
    signedHtml reads the leading sign)."""
    if v is None:
        return None
    sign = "+" if v > 1e-9 else ("-" if v < -1e-9 else "")
    return sign + _brl2(abs(v)) if (sign or abs(v) < 1e-9) else None


def _scope_label_of(snap: dict, scope: str) -> str:
    from webui.services.portfolio import portfolio_service as _ps
    return _ps()._scope_label(
        snap, scope, _scope_accounts(snap, scope))


# ── [v2.1.5] RETURN ATTRIBUTION BY TICKER — the "who made me money?"
#    read (the user's ask: "total return split into price, realized
#    gains, dividends/JCP and fees per ticker (R$ and p.p.
#    contribution), reconciled to the portfolio total"). The whole
#    window (Tudo): the open position's mark-to-market P&L + the
#    engine's realized + the received proventos, per ticker — the
#    three components that reconcile EXACTLY to the book's total
#    return by construction (fees ride inside the PM and the realized
#    result, and also surface as their own memo line).

def attribution_report(scope: str) -> dict[str, Any]:
    """The per-ticker return split: price (não realizado) + realizado
    + proventos recebidos + taxas (memo), in R$ and p.p. of the
    portfolio total."""
    from webui.services.portfolio import portfolio_service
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

    # the scope-merged per-ticker positions (the allocation's own
    # merge semantics: qty, cost, realized summed per ticker)
    merged: dict[str, dict[str, float]] = {}
    fees_by_tk: dict[str, float] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw = svc._replay_for(
            acc["id"], acc_txs, rev=snap["rev"])[0]
        for tk, p in raw.items():
            m = merged.setdefault(tk, {"qty": 0.0, "cost": 0.0,
                                       "realized": 0.0})
            m["qty"] += p["qty"]
            m["cost"] += p["qty"] * p["pm"]
            m["realized"] += p["realized"]
        for t in acc_txs:
            tk = str(t.get("ticker") or "").upper()
            if tk:
                fees_by_tk[tk] = (fees_by_tk.get(tk, 0.0)
                                  + float(t.get("fees") or 0.0))
    if not merged:
        return {"ok": True, "empty": "no_txs"}

    svc._refresh_quotes(set(merged))
    quotes_ok = bool(svc._quotes_ok)

    # the received proventos per ticker (the same entitlement join the
    # 🪙 Proventos view walks — payment-date window, long legs)
    from webui.services.portfolio_provents import _events as _prov_events
    from webui.services.portfolio_provents import _qty_at as _prov_qty_at
    recv_by_tk: dict[str, float] = {}
    today = _brazil_today().isoformat()   # [v2.1.15.7] mistral F3
    for tk in merged:
        total = 0.0
        for acc in accounts:
            acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
            rows = svc._ticker_ladder(acc_txs, tk)
            if not rows:
                continue
            dates = [r["date"] for r in rows]
            for ev in _prov_events(tk):
                ex = ev.get("ex_date") or ""
                pay = ev.get("pay_date") or ""
                rate = ev.get("rate")
                if (not ex or ex > today or not pay or pay > today
                        or rate is None):
                    continue
                # [v2.1.6] openai 2 + 9 — SIGNED and NET, exactly like
                # the total-return ledger this table claims to reconcile
                # with: (a) JCP credits land NET of the 15% IRRF (the
                # ledger's own _net_rate — the old gross sum overstated
                # proventos by 15/85 ≈ 17,6% for every JCP payer and the
                # price+realizado+proventos split missed the total by
                # exactly the IRRF); (b) a SHORT position over the
                # ex-date OWES the distribution (the ledger books the
                # negative cashflow) — the old `q > 1e-9` gate dropped
                # the liability entirely and overstated the ticker's
                # return.
                q = _prov_qty_at(rows, dates, ex)
                if abs(q) > 1e-9:
                    total += _net_rate(float(rate),
                                       str(ev.get("type") or "")) * q
        # [v2.1.6] openai 9 — SIGNED totals: a net short over an ex-date
        # carries a NEGATIVE provento (the owed distribution) — the old
        # `> 0.009` gate kept only positive totals and hid the cost.
        if abs(total) > 0.009:
            recv_by_tk[tk] = round(total, 2)

    rows: list[dict[str, Any]] = []
    totals = {"price": 0.0, "realized": 0.0, "prov": 0.0, "fees": 0.0}
    missing_quotes: list[str] = []
    for tk in sorted(merged):
        m = merged[tk]
        q = svc._quote(tk)
        px = q.get("close") if q else None
        value = px * m["qty"] if px is not None else None
        price_ret = ((value - m["cost"])
                     if (px is not None and abs(m["qty"]) > 1e-9)
                     else None)
        if px is None and abs(m["qty"]) > 1e-9:
            missing_quotes.append(tk)
        prov = recv_by_tk.get(tk, 0.0)
        fees = fees_by_tk.get(tk, 0.0)
        # fees ride inside the PM (buys) and the realized (sells) —
        # they surface as their own MEMO line, never double-counted
        tot = (price_ret if price_ret is not None else 0.0) \
            + m["realized"] + prov
        if price_ret is not None:
            totals["price"] += price_ret
        totals["realized"] += m["realized"]
        totals["prov"] += prov
        totals["fees"] += fees
        rows.append({
            "ticker": tk,
            "name": (snap["tickers"].get(tk) or {}).get("name")
            or ((q or {}).get("name") or tk),
            "qty": m["qty"],
            "open": abs(m["qty"]) > 1e-9,
            "value_br": _brl(value) if value is not None else "—",
            "price_ret": (round(price_ret, 2)
                          if price_ret is not None else None),
            "realized": round(m["realized"], 2),
            "fees": round(fees, 2),
            "price_ret_br": (_sbrl(price_ret)
                             if price_ret is not None else "—"),
            "realized_br": _sbrl(m["realized"]),
            "prov": round(prov, 2),
            "prov_br": (_brl(prov) if prov else "—"),
            "fees_br": _brl(fees) if fees else "—",
            "total": round(tot, 2),
            "total_br": _sbrl(tot),
        })
    grand = totals["price"] + totals["realized"] + totals["prov"]
    for r in rows:
        share = None
        if abs(grand) > 1e-9:
            share = (r["total"] or 0.0) / grand
        r["pp"] = (round(share * 100.0, 1) if share is not None else None)
        r["pp_br"] = (
            (("+" if (r["pp"] or 0) > 0 else "")
             + fmt_num(abs(r["pp"]), decimals=1).replace("-", "") + " p.p.")
            if r["pp"] is not None else "—")
    rows.sort(key=lambda r: -(r["total"] or 0.0))
    return {
        "ok": True,
        "empty": None,
        "scope_label": _scope_label_of(snap, scope),
        "rows": rows,
        "totals": {
            "price_br": _sbrl(totals["price"]),
            "realized_br": _sbrl(totals["realized"]),
            "prov_br": _brl(totals["prov"]) if totals["prov"] else "R$ 0,00",
            "fees_br": _brl(totals["fees"]) if totals["fees"] else "R$ 0,00",
            "total_br": _sbrl(grand),
            "price": round(totals["price"], 2),
            "realized": round(totals["realized"], 2),
            "prov": round(totals["prov"], 2),
            "fees": round(totals["fees"], 2),
            "total": round(grand, 2),
        },
        "missing_quotes": missing_quotes,
        "notes": [
            "Preço = (cotação − PM) × quantidade em carteira (o não "
            "realizado); Realizado = o que as vendas já apuraram contra "
            "o PM; Proventos = o que caiu (JCP já líquido do IRRF). A "
            "soma dos três é o retorno TOTAL do livro — reconciliado "
            "por construção com o ledger de retorno total.",
            "As TAXAS são linha de memória: elas já estão DENTRO do PM "
            "(compras) e do resultado realizado (vendas) — somá-las "
            "novamente seria contar duas vezes.",
        ],
    }


# ── [v2.1.15.9] 💸 TAXAS — the brokerage-fee drag analyzer ──────────────────
# The roadmap's ~90-95% reuse read ("the data is already in the store"):
# every tx carries its own fees; the broker rides the account row. What
# your brokers really cost you, per account, per month, against the
# volume you traded and the profit you realized.

def _bps(fees: float, volume: float) -> float | None:
    """Fees ÷ volume in basis points (None when nothing traded)."""
    if volume <= 1e-9:
        return None
    return fees / volume * 10_000.0


def _bps_br(v: float | None) -> str:
    """'12,3 bps' — the drag per R$ 10.000 traded (1 bp = 0,01%)."""
    if v is None:
        return "—"
    return fmt_num(v, decimals=1) + " bps"


def _fees_recognized(acc_txs: list[dict]) -> float:
    """[v2.2.0.3] minimax #1 — the mirror IS the engine's own CUSTO
    MÉDIO fee algebra, not FIFO lots. The v2.2.0.2 mirror recognized
    buy fees FIFO-per-lot, but the replay engine (portfolio.py
    _positions_raw) blends every buy into ONE average PM: a partial
    sell consumes q_sold × (fees capitalized)/qty — never "the first
    lot's fee". Two buys at different fee rates + a partial sell (the
    most ordinary retail sequence) read 1,00 where the engine's
    realized-with-fees had consumed 50,50 — a ~50× overstatement of
    the Impacto numerator (606/4000 fuzz books mismatched).

    The exact engine differential: consumed = realized_without_fees −
    realized_with_fees, per event:
      · buy onto long/flat  → 0 (the fee capitalizes into the PM);
        fees_cap += fees.
      · buy covering a short → fee_cov immediately + the short's own
        fee content (0 for a real short; an inplit-blended book can
        carry content — the general form keeps the oracle exact).
      · sell (any)          → the covered share q×fees_cap/qty + the
        WHOLE sell fee (the pure-short-open convention); the
        remaining content scales (1 − q/qty).
      · rights              → free shares onto a long dilute (no fee);
        onto a SHORT the engine realizes covered × pm — the pm's fee
        slice (fees_cap/qty per share) is fee content the engine
        recognizes HERE, and the remaining content scales with the
        remaining position ([v2.2.0.4] openai F3/F8 — an inplit-merged
        short can carry embedded content; a rights cover realizes it).
      · inplit(t→d, f)      → fees are MONEY and migrate WHOLE —
        fees_cap[d] += fees_cap[t], never scaled by f (the engine
        carries the whole source basis; the PER-SHARE content re-bases
        with the quantity). A NET-ZERO destination discards the
        merged basis (the engine's pm=0 at qty=0) — the fee content
        dies with it, UNREALIZED ([v2.2.0.4] openai F3 Case A).
      · same-ticker rebase  → fees stay the same money (cost
        invariant).

    Pinned by the differential fuzz oracle in test_carteira_perf.py
    (engine realized with fees − engine realized without fees must
    equal the mirror, over random books including corp actions).
    """
    from webui.services.portfolio import PortfolioService
    qty: dict[str, float] = {}
    fees_cap: dict[str, float] = {}    # fee money in the cost basis
    rec = 0.0

    for t in sorted(acc_txs, key=PortfolioService._tx_order_key):
        tk = (t.get("ticker") or "").upper()
        typ = t.get("type")
        if typ == "corp":
            action = t.get("action")
            f = float(t.get("factor") or 1.0)
            if action == "inplit":
                nt = (t.get("new_ticker") or "").strip().upper()
                if nt and nt != tk and abs(qty.get(tk, 0.0)) > 1e-9:
                    # the cost invariant (qty·pm) migrates pos_qty×f —
                    # fees are MONEY: the engine carries the WHOLE
                    # source basis (10@30.1 → 5@60.2), so the fee
                    # content migrates in full, never scaled by f.
                    qty[nt] = qty.get(nt, 0.0) + qty.pop(tk, 0.0) * f
                    fees_cap[nt] = (fees_cap.get(nt, 0.0)
                                    + fees_cap.pop(tk, 0.0))
                    # [v2.2.0.4] openai F3 Case A — the NET-ZERO
                    # destination: the engine sets pm=0 at qty=0 and
                    # the whole merged basis is DISCARDED (nothing
                    # realized) — the fee content dies with it, or a
                    # later trade on the destination would recognize
                    # money the engine never carries.
                    if abs(qty[nt]) <= 1e-9:
                        fees_cap[nt] = 0.0
                elif nt and nt != tk:
                    # a pure rename (factor 1): same book, new home.
                    qty[nt] = qty.get(nt, 0.0) + qty.pop(tk, 0.0)
                    fees_cap[nt] = (fees_cap.get(nt, 0.0)
                                    + fees_cap.pop(tk, 0.0))
                    if abs(qty[nt]) <= 1e-9:
                        fees_cap[nt] = 0.0
                continue
            if action == "rights":
                q = float(t.get("quantity") or 0.0)
                if q > 0:
                    pos_r = qty.get(tk, 0.0)
                    if pos_r < -1e-9:
                        # [v2.2.0.4] openai F8 — free shares covering
                        # a SHORT: the engine realizes covered × pm,
                        # and the pm's fee slice (fees_cap/qty per
                        # share — an inplit-merged short can carry
                        # embedded content) is fee content recognized
                        # HERE; the remaining content scales with the
                        # remaining position (the engine keeps pm).
                        covered = min(q, -pos_r)
                        if covered > 1e-9:
                            rec += (covered
                                    * fees_cap.get(tk, 0.0) / (-pos_r))
                            fees_cap[tk] = (fees_cap.get(tk, 0.0)
                                            * (pos_r + covered) / pos_r)
                        # the excess beyond the short arrives free —
                        # the engine opens it at pm 0, no fee content.
                    # onto a long/flat: the free shares dilute (the
                    # fee content is unchanged money).
                    qty[tk] = qty.get(tk, 0.0) + q
                continue
            if f > 0:
                # the same-ticker rebase (desdobramento/grupamento/
                # bonificação): qty×=f, pm÷=f — the fee money in the
                # basis is the same money. No fee effect.
                qty[tk] = qty.get(tk, 0.0) * f
            continue
        if typ not in ("buy", "sell"):
            continue
        q = float(t.get("quantity") or 0.0)
        fees = float(t.get("fees") or 0.0)
        pos = qty.get(tk, 0.0)
        if typ == "buy":
            if pos >= -1e-9:
                # the Brazilian custo médio blend — the fee capitalizes.
                fees_cap[tk] = fees_cap.get(tk, 0.0) + fees
            else:
                covered = min(q, -pos)
                fee_cov = fees * (covered / q) if q > 0 else fees
                # the cover's fee share realizes now; the short's own
                # embedded content (zero for a real short) returns
                # with the covered shares (the engine's (pm−p)·covered
                # carries it: pm−pm0 = fees_cap/qty, qty < 0).
                cps = fees_cap.get(tk, 0.0) / pos if pos < -1e-9 else 0.0
                rec += fee_cov - covered * cps
                if pos + q > 1e-9:
                    # the flip: the engine discards the short's basis
                    # and opens the long at p + fee_exc — its fee
                    # content is exactly the excess's fee share.
                    fees_cap[tk] = fees - fee_cov
                else:
                    # still short: content per share is preserved.
                    fees_cap[tk] = fees_cap.get(tk, 0.0) + covered * cps
            qty[tk] = pos + q
        else:
            covered = min(q, max(pos, 0.0))
            if pos > 1e-9:
                # selling long (possibly opening a short): the average
                # fee content of the covered shares + the whole sell
                # fee (the pure-short-open convention).
                rec += covered * fees_cap.get(tk, 0.0) / pos + fees
                fees_cap[tk] = fees_cap.get(tk, 0.0) * (1.0 - covered / pos)
            else:
                # adding to a short — the whole sell fee, nothing else.
                rec += fees
            qty[tk] = pos - q
    return round(rec, 2)


def fees_report(scope: str) -> dict[str, Any]:
    """The 💸 Taxas subtab of 📈 Evolução — the roadmap's fee-drag
    analyzer: fees per broker/account and per month, the fees ÷
    traded-volume drag (bps), and the fee impact on the realized
    profit (the fees the sells already paid inside their realized).

    The scope/empty envelope follows the perf-family convention (the
    client's renderPerfFees reads ok/empty/_error first)."""
    from webui.services.portfolio import portfolio_service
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

    # per-account: fees, volume, realized (the replay engine's own
    # after-fee realized — the honest denominator for the impact read)
    per_acc: dict[str, dict[str, Any]] = {}
    per_month: dict[str, dict[str, float]] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        user = user_by_id.get(acc.get("user_id"))
        label = " · ".join(x for x in (
            acc.get("broker") or "Sem corretora",
            user["name"] if user else None,
            acc.get("name")) if x)
        a = per_acc.setdefault(acc["id"], {
            "label": label, "n": 0, "fees": 0.0, "volume": 0.0,
            "realized": 0.0})
        a["realized"] += math.fsum(
            p["realized"] for p in
            svc._replay_for(
                acc["id"], acc_txs, rev=snap["rev"])[0].values())
        # [v2.2.0.1] openai F4 — the fees the realized P&L actually
        # consumed (sell fees + the SOLD lots' buy-fee share): the
        # honest Impacto numerator. The open positions' buy fees stay
        # capitalized in the PM and out of this number.
        a["fees_rec"] = _fees_recognized(acc_txs)
        for t in acc_txs:
            if t.get("type") not in ("buy", "sell"):
                continue
            fees = float(t.get("fees") or 0.0)
            vol = abs(float(t.get("quantity") or 0.0)
                      * float(t.get("price") or 0.0))
            m = str(t.get("date") or "")[:7]      # YYYY-MM
            if m:
                mo = per_month.setdefault(m, {"fees": 0.0, "volume": 0.0})
                mo["fees"] += fees
                mo["volume"] += vol
            a["n"] += 1
            a["fees"] += fees
            a["volume"] += vol

    if not per_acc:
        return {"ok": True, "empty": "no_txs"}

    total_fees = math.fsum(a["fees"] for a in per_acc.values())
    total_volume = math.fsum(a["volume"] for a in per_acc.values())
    total_realized = math.fsum(a["realized"] for a in per_acc.values())
    total_bps = _bps(total_fees, total_volume)
    # [v2.2.0.1] openai F4 — the recognized twin (the Impacto
    # numerator): sell fees + the SOLD lots' buy fees. The difference
    # vs total_fees is exactly the open positions' capitalized buy fees.
    total_fees_rec = math.fsum(a["fees_rec"] for a in per_acc.values())

    # ── the KPI strip ──
    kpis: list[dict[str, Any]] = [
        {"label": "Taxas pagas", "value": _brl(total_fees) or "R$ 0,00",
         "tooltip": "Soma das taxas de todas as operações (corretagem "
                    "+ emolumentos + ISS) no escopo — a linha de "
                    "custos das notas."},
        {"label": "Volume operado",
         "value": _brl(total_volume) or "R$ 0,00",
         "tooltip": "Σ |quantidade × preço| de compras e vendas — a "
                    "base do custo médio."},
        {"label": "Custo médio", "value": _bps_br(total_bps),
         "tooltip": "Taxas ÷ volume operado, em basis points (1 bps = "
                    "0,01% — R$ 1 de taxa para cada R$ 10.000 operados)."},
        # [v2.2.0] F4 — ALWAYS in the strip: the old `if total_realized
        # != 0.0` guard made the card VANISH for exactly-zero realized
        # books (accumulating investors with no sells; offsetting
        # accounts) while the value itself already carried the
        # zero-denominator fallback. A stable KPI schema beats a
        # disappearing card — "—" is the honest zero-realized read.
        # [v2.2.0.1] openai F4 — THE NUMERATOR IS THE FEES ALREADY
        # RECOGNIZED in the realized P&L (sell fees + the SOLD lots'
        # buy fees), not the TOTAL: a buy fee capitalized in an open
        # position's PM has not consumed any realized profit yet. The
        # open positions' fees read below (the delta to Taxas pagas).
        {"label": "Impacto no realizado",
         "value": (_pct(total_fees_rec / abs(total_realized))
                   if abs(total_realized) > 1e-9 else "—"),
         "tooltip": "Taxas JÁ RECONHECIDAS no resultado realizado (taxas "
                    "de venda + a fatia das compras dos lotes vendidos) "
                    "÷ resultado realizado absoluto — o pedaço do lucro "
                    "das vendas que o custo de operar já consumiu. As "
                    "taxas de compra dos lotes AINDA ABERTOS seguem "
                    "capitalizadas no PM (ainda não consumiram lucro). "
                    f"Reconhecidas: {_brl(total_fees_rec)} de "
                    f"{_brl(total_fees)} pagas. Sem vendas realizadas no "
                    "escopo, lê — (não há denominador)."},
    ]
    worst = max(per_month.items(), key=lambda kv: kv[1]["fees"],
                default=None)
    if worst and worst[1]["fees"] > 0:
        kpis.append({
            "label": "Mês mais caro",
            "value": f"{worst[0]} · {_brl(worst[1]['fees'])}",
            "tooltip": "O mês com maior taxa paga no escopo."})

    # ── per-account table ──
    from webui.adapters.contract import table_section
    acc_rows: list[list[Any]] = []
    for a in sorted(per_acc.values(), key=lambda x: -x["fees"]):
        bps = _bps(a["fees"], a["volume"])
        # [v2.2.0.1] openai F4 — the account's own recognized fees are
        # the Impacto numerator (the PM-capitalized open-position fees
        # stay out).
        impact = (a["fees_rec"] / abs(a["realized"])
                  if abs(a["realized"]) > 1e-9 else None)
        acc_rows.append([
            a["label"],
            # [v2.2.0] G2 — the counter walks EVERY buy/sell op (the
            # volume's own population), fee or no fee; the old tooltip
            # said "com taxa lançada" and promised a narrower count.
            {"text": fmt_num(a["n"], decimals=0),
             "tooltip": "Operações de compra/venda no escopo (com ou "
                        "sem taxa lançada — a mesma população do "
                        "volume operado).",
             "center": True},
            _brl(a["volume"]) or "R$ 0,00",
            _brl(a["fees"]) or "R$ 0,00",
            {"text": _bps_br(bps),
             "tooltip": "Taxas ÷ volume da conta.",
             "center": True},
            # [v2.2.0] deepseek #2 — THE DOUBLE-COUNT WARNING rides the
            # realized column itself: the replay engine buys sell fees
            # OUT of the realized and buy fees INTO the PM, so
            # subtracting this table's Taxas column from this column
            # counts the sell fees twice. The label says what it is.
            {"text": _brl(a["realized"]) or "R$ 0,00",
             "tooltip": "Já LÍQUIDO das taxas de venda (o motor as "
                        "deduz do realizado) — NÃO subtraia a coluna "
                        "Taxas daqui: seria contar duas vezes.",
             "center": True},
            {"text": _pct(impact) or "—",
             "tooltip": "Taxas já reconhecidas no realizado da conta "
                        "(venda + lotes vendidos) ÷ |resultado "
                        "realizado| — sem vendas realizadas lê —.",
             "center": True},
        ])
    acc_sec = table_section(
        "Taxas por corretora · conta",
        ["Conta", "Operações", "Volume operado", "Taxas",
         "Custo médio", "Resultado realizado", "Impacto"],
        acc_rows,
        description=(
            "Uma linha por conta no escopo (corretora · usuário · "
            "conta). Custo médio = taxas ÷ volume, em bps; Impacto = "
            "taxas JÁ RECONHECIDAS no resultado realizado (vendas + a "
            "fatia dos lotes vendidos) ÷ resultado realizado absoluto "
            "— as compras ainda abertas seguem no PM. O resultado "
            "realizado já vem LÍQUIDO das taxas de venda (não subtraia "
            "a coluna Taxas de novo)."))
    acc_sec["sortable"] = True

    # ── per-month table + chart ──
    # [v2.2.0] E — THE ACCUMULATION ORDER: the .9 walk sorted
    # newest-first and accumulated on the way DOWN, so January's
    # "Acumulado" read the fees of the FUTURE months (Feb's row
    # carried only R$ 3,00 of a two-month 5,70 total). The running
    # total now accrues in CHRONOLOGICAL order (per month, through
    # that month) and the table renders newest-first on top of the
    # honest numbers.
    month_rows: list[list[Any]] = []
    asc_cum: dict[str, float] = {}
    _cum = 0.0
    for m, v in sorted(per_month.items()):
        _cum += v["fees"]
        asc_cum[m] = _cum
    for m, v in sorted(per_month.items(), reverse=True):
        month_rows.append([
            m,
            _brl(v["volume"]) or "R$ 0,00",
            _brl(v["fees"]) or "R$ 0,00",
            {"text": _bps_br(_bps(v["fees"], v["volume"])),
             "center": True},
            _brl(asc_cum[m]) or "R$ 0,00",
        ])
    month_sec = table_section(
        "Taxas por mês",
        ["Mês", "Volume operado", "Taxas", "Custo médio", "Acumulado"],
        month_rows,
        description=(
            "O custo de operar mês a mês — Acumulado = as taxas DESDE O "
            "PRIMEIRO mês da base ATÉ aquele mês (a soma crescente, "
            "não os meses à frente); o arrasto composto que a curva de "
            "patrimônio já carrega dentro do PM e do realizado."))
    month_sec["sortable"] = True

    chart: dict[str, Any] | None = None
    if len(per_month) >= 2:
        asc = sorted(per_month.items())
        from webui.adapters.contract import chart_section as _cs
        chart = _cs(
            "Taxas por mês — R$",
            {"type": "bar",
             "data": {
                 "labels": [m for m, _ in asc],
                 "datasets": [{
                     "label": "Taxas (R$)",
                     "data": [round(v["fees"], 2) for _, v in asc],
                     "backgroundColor": "#CC5500",
                 }]}},
            description=(
                "Uma barra por mês — quanto custou operar. O eixo é o "
                "R$ bruto lançado nas notas, sem ajuste."))

    sections: list[dict[str, Any]] = [acc_sec, month_sec]
    if chart:
        sections.append(chart)

    return {
        "ok": True,
        "empty": None,
        "scope_label": _scope_label_of(snap, scope),
        "kpis": kpis,
        "sections": sections,
        "totals": {
            "fees": round(total_fees, 2),
            "volume": round(total_volume, 2),
            "realized": round(total_realized, 2),
            "bps": round(total_bps, 2) if total_bps is not None else None,
        },
        "notes": [
            "As taxas já estão DENTRO do PM das posições (compras) e "
            "do resultado realizado (vendas) — o motor aplica as "
            "regras 'taxa de compra entra no PM' / 'taxa de venda sai "
            "do realizado'. Este relatório NÃO soma ao retorno: ele "
            "mede o arrasto.",
            "Volume operado = Σ |qtd × preço| de compras e vendas — "
            "operações corporativas (splits, agrupamentos) não pagam "
            "taxa e ficam de fora.",
            "A compra que cobre uma short e vira long SPLITa as taxas "
            "entre o realizado da cobertura e o PM do novo longo — a "
            "regra do motor; a leitura aqui soma a taxa integral da "
            "nota.",
        ],
    }


# ── [v2.1.15] 📅 Evolução → Diário — the intraday patrimônio walk ────────────
# The user's ask: "now that we get LIVE quotes for carteira we can set a
# chart to follow how carteira evolves intra day and by patrimonio we
# can calculate and compare with IBOV and SP500".
#
# [v2.1.15.1] THE DAILY.PNG REDRAW (the user's ask: "i actually want
# it to be more like the image i uploaded: bar to Carteira (ganho do
# dia), stepped area for IBOV and SP500, also remove se aplicado"):
#   · the Carteira's day gain wears COLUMNS (the daily.png's own
#     Ganho bars);
#   · the index twins wear STEPPED AREAS (the daily.png's IBOV step
#     area) — plain "IBOV"/"S&P 500", the "se aplicado" label retired;
#   · the session clock: the grid measures ONLY the B3 regular pregão
#     (10:00–17:05 BRT — the user's ask: "should just measure during
#     working hours of the stock market, pointless if the stocks never
#     change value"); a not-yet-open index sits FLAT at its previous
#     close (zero gain) until its own first bar — the walk opens at
#     the BOOK's first bar, never at the S&P's (US winter opens it
#     11:30 BRT — it must not cut B3's 10:00 lane).
#
# ONE walk, honest by construction:
#   · the held book (signed quantities — shorts subtract) × the 15-min
#     LIVE bars (Yahoo .SA via data_sources.quotes.live.intraday_series);
#   · the day's baseline is the PREVIOUS SESSION's close (Σ qty ×
#     prev_close) — the same "Var. (dia)" basis every B3 read uses;
#   · a ticker the chain can't serve (or serves WITHOUT a previous
#     close — a new listing; a zero baseline would book the whole
#     position as phantom day-gain) rides the payload's missing lists
#     and stays OUT of the walk (the notes name both classes).

_IBOV_SYM = "^BVSP"
_SP500_SYM = "^GSPC"


def _us_dst_active(d: "date | None" = None) -> bool:
    """Whether the US is in daylight saving time on the given date.

    US DST (since 2007): 2nd Sunday of March → 1st Sunday of November.
    The date-level check is exact to the day (the 2:00 AM transition
    is a negligible edge for a session-clamp). [v2.1.15.8] this is now
    ONLY the US-calendar predicate — the B3 GRADE that follows it (the
    2025/2026 shortening + the 2027+ seasonal tail below) lives in the
    period table, not here: the old branch read "US DST ⇒ B3 EXTENDS"
    (the user's own early note) — the source-verified chronology is
    the OPPOSITE (the US-DST windows ran the SHORTENED grade).
    """
    from datetime import timedelta
    d = d or date.today()
    y = d.year
    mar1 = date(y, 3, 1)
    start = mar1 + timedelta(days=((6 - mar1.weekday()) % 7) + 7)
    nov1 = date(y, 11, 1)
    end = nov1 + timedelta(days=(6 - nov1.weekday()) % 7)
    return start <= d < end


# [v2.1.15.8] THE GRADE PERIOD TABLE (openai P2 #1 + deepseek F1/F2 +
# mistral F1/F2 — the v2.1.15.7 "PERMANENT extended session" was the
# code's own assumption, not B3's): the reviews' source-verified
# chronology of the cash-equity regular grade (negotiation close +
# closing-call end — the bound catches the call's END stamp, the label
# names the negotiation window):
#   · before 9 Mar 2025 — the long-standing 10:00–17:55 + call 18:00,
#     year-round (the seasonal shortening began with the 2025 US DST);
#   · 9 Mar 2025 – 2 Nov 2025 and 9 Mar 2026 – 2 Nov 2026 (the US-DST
#     windows): SHORTENED to 10:00–16:55 + call 17:00 — the NY close
#     rides 17:00 BRT while the US is in DST, and B3 follows the US
#     close (the v2.1.15.7 code had this direction INVERTED and its
#     tests pinned the inversion — mistral F2's direct-execution proof:
#     2026-10-30 answered 18:05 where the real grade that Friday was
#     16:55/17:00);
#   · from 3 Nov 2026 (Ofício Circular 050/2026-VNC) — back to
#     10:00–17:55 + call 18:00. The press (Valor, Diário do Mercado,
#     Jornal da Orla — deepseek F1's sources; traderbrasil/investireco
#     per mistral F1) reads this as THIS winter's grade, NOT a
#     permanent change: the expectation is a return to 16:55/17:00
#     when the US enters DST again on 14 Mar 2027.
# From 15 Mar 2027 (the first business day after the 2027 US-DST
# start) the table degrades to that SEASONAL EXPECTATION — US DST ⇒
# the shortened grade, otherwise extended — flagged here so B3's March
# 2027 notice can correct it with one line; a wrong guess fails the
# same way both directions (the dot lies for a season), and the press
# chronology is the best evidence available today.
_B3_SESSION_GRADES: list[tuple[str, str, str]] = [
    # (from, negotiation close, closing-call end) — newest first.
    ("2026-11-03", "17:55", "18:00"),   # Ofício 050/2026-VNC
    ("2026-03-09", "16:55", "17:00"),   # the 2026 US-DST shortening
    ("2025-11-03", "17:55", "18:00"),   # back to extended (winter)
    # [v2.1.15.9] openai P3/deepseek #3 — THE 2025 EFFECTIVE DATE: B3's
    # own Ofício Circular 014/2025-PRE (retained by 040/2025-PRE) says
    # "a partir de 10 de março de 2025" — March 9 was the US-DST
    # TRANSITION SUNDAY, not the first shortened SESSION. The boundary
    # now pins the notice's own date (March 9, a non-trading Sunday,
    # maps to the long-standing grade either way — no session moved;
    # the table line and the code's chronology now agree).
    ("2025-03-10", "16:55", "17:00"),   # Ofício 014/2025-PRE
    ("0000-01-01", "17:55", "18:00"),   # the long-standing grade
]
# the seasonal-tail boundary (see the note above — the press-expected
# revert lands on the first business day after the 2027 US-DST start).
_B3_SEASONAL_TAIL_FROM = "2027-03-15"


def _session_bounds(session_iso: str = "") -> tuple[str, str, str]:
    """B3 regular session (open, close bound, disclosed label) BRT HH:MM.

    [v2.1.15.8] THE GRADE PERIOD TABLE — the answer rides the verified
    chronology above (see _B3_SESSION_GRADES): a date resolves to ONE
    (negotiation close, call end) pair; the bound catches the closing
    call's END stamp (18:00 extended / 17:00 shortened) and the
    after-market stays out. Quarta-feira de Cinzas rides its OWN late
    opening (13:00 — B3's special calendar, verified) over the DAY's
    grade: the openai P2 #1 fix — the v2.1.15.7 code applied the
    inverted legacy close to every pre-extension Cinzas, so
    2026-02-18 read 13:00–17:05 ("13:00–17:00 · Cinzas") where B3's
    published Cinzas grade was 13:00–17:55 + call to 18:00 (the
    afternoon dot read CLOSED from 17:05 and the clamp dropped the
    17:05–17:55 bars).

    The grade reads the SESSION's own date (the book_date Yahoo
    answered), not today's clock — a Sunday re-fetch that serves
    Friday's bars clamps to Friday's session window, and a test with a
    fixed December date reads the December grade regardless of when
    it runs. A garbled/unset date resolves to TODAY's own grade — ONE
    deterministic schedule (deepseek F3: the old fallback answered any
    of three closes depending on the branch).

    Times are the payload's own BRT "HH:MM" stamps, so a lexicographic
    clamp is exact.
    """
    d = None
    if session_iso:
        try:
            d = date.fromisoformat(session_iso)
        except ValueError:
            d = None
    if d is None:
        # [v2.1.15.8] deepseek F3 — the honest single fallback: the
        # Brasília clock's own day (the host date when the zone clock
        # cannot answer), never a branch-dependent answer.
        d = _brazil_today()
    iso = d.isoformat()
    if iso >= _B3_SEASONAL_TAIL_FROM:
        # the expected-revert tail: US DST ⇒ the shortened grade.
        neg_close, call_end = (("16:55", "17:00") if _us_dst_active(d)
                               else ("17:55", "18:00"))
    else:
        neg_close = call_end = ""
        for from_iso, neg, bound in _B3_SESSION_GRADES:
            if iso >= from_iso:
                neg_close, call_end = neg, bound
                break
    # [v2.1.15.7] openai P2 #3 (B3-verified) — Cinzas opens at 13:00
    # (pre-open 12:45); the morning has no pregão. The late open rides
    # OVER the day's own grade (the close follows the calendar, not the
    # late opening).
    open_h = _B3_LATE_OPEN.get(iso) or "10:00"
    label = (f"{open_h}–{neg_close}"
             + (" · Cinzas" if open_h != "10:00" else ""))
    return open_h, call_end, label


# [v2.1.15.7] openai P2 #3 — B3's special late openings (the session-
# calendar facts the holiday table cannot express): Quarta-feira de
# Cinzas opens at 13:00 every covered year (Easter − 46 days).
_B3_LATE_OPEN: dict[str, str] = {
    "2024-02-14": "13:00",
    "2025-03-05": "13:00",
    "2026-02-18": "13:00",
    "2027-02-10": "13:00",
    "2028-03-01": "13:00",
    "2029-02-14": "13:00",
    "2030-03-06": "13:00",
}


def intraday_report(scope: str) -> dict[str, Any]:
    """The DAY's carteira: the day gain per 15-minute bar (columns) +
    the IBOV/S&P 500 stepped twins."""
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    # [v2.1.15.7] openai P3 #7 — the EMPTY books answer the session
    # clock too (the dot repaints on the 60s refresh whatever the book).
    if not snap["users"]:
        return _attach_session_clock({"ok": True, "empty": "no_users"})
    if not accounts:
        return _attach_session_clock({"ok": True, "empty": "no_accounts"})
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return _attach_session_clock({"ok": True, "empty": "no_txs"})

    # the merged held book (signed qty per ticker)
    held: dict[str, float] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw = svc._replay_for(
            acc["id"], acc_txs, rev=snap["rev"])[0]
        for tk, p in raw.items():
            if abs(p["qty"]) > 1e-9:
                held[tk] = held.get(tk, 0.0) + p["qty"]
    if not held:
        return _attach_session_clock({"ok": True, "empty": "no_txs"})

    from data_sources.quotes.live import intraday_series
    syms = [f"{tk}.SA" for tk in sorted(held)] + [_IBOV_SYM, _SP500_SYM]
    res = intraday_series(syms, interval="15m")
    series = res.get("series") or {}

    # split: the held tickers vs the index twins.
    # [v2.1.15.1] F1 (openai P1 + claude 2 + deepseek 2 + mistral F2):
    # a ticker served WITHOUT a valid previous close must NEVER join
    # the walk — the old ``or 0.0`` zeroed its baseline term while its
    # bars carried the full price, booking the whole position as a
    # phantom day-gain. Such a ticker rides ``no_prev`` (its own note)
    # and stays out of BOTH the baseline and the walk.
    #
    # [v2.1.15.2] F1 (mistral P2) — TWO-PASS DATE GUARD: the bench twins
    # were date-checked but the HELD tickers were not — a leg whose
    # Yahoo range=1d series is the PREVIOUS session (a halted paper, a
    # symbol lagging the session rollover) joined tk_series anyway and
    # priced the whole day at yesterday's close. Now the candidates are
    # collected first, book_date is computed from them, and a held leg
    # whose date != book_date drops into ``stale_leg`` (its own note) —
    # the same guard the twins already had, applied symmetrically.
    tk_candidates: dict[str, dict] = {}
    missing: list[str] = []
    no_prev: list[str] = []
    for tk in sorted(held):
        s = series.get(f"{tk}.SA")
        if not (s and s.get("closes") and s.get("times")):
            missing.append(tk)
            continue
        prev = s.get("prev_close")
        try:
            prev_v = float(prev)
        except (TypeError, ValueError):
            prev_v = 0.0
        if not (math.isfinite(prev_v) and prev_v > 0.0):
            no_prev.append(tk)
        else:
            tk_candidates[tk] = s

    ibov = series.get(_IBOV_SYM) or {}
    sp500 = series.get(_SP500_SYM) or {}

    # [v2.1.15.2] THE BOOK'S OWN SESSION DATE — the max over the
    # candidate series' dates (the reference every leg + twin must
    # match; a range=1d series from another pregão never pairs with
    # today's B3 bars).
    book_date = ""
    for s in tk_candidates.values():
        if s.get("date"):
            book_date = max(book_date, s["date"])

    # [v2.1.15.4] deepseek 2 — THE SESSION-INDEPENDENT KPIs: the
    # fail-closed states (no_baseline / no_session) used to blank ALL
    # KPIs, but "Valor agora" needs NO baseline — it is Σ qty × last
    # close of whatever the series DID serve (the same read the
    # no_prev exclusion already applies to the WALK). A transient
    # sync hiccup now costs the day-gain pane, not the whole value
    # read; the tooltip names the partial coverage honestly.
    def _partial_kpis() -> list[dict[str, Any]]:
        value = 0.0
        valued = 0
        for tk in sorted(held):
            s = series.get(f"{tk}.SA") or {}
            closes = s.get("closes") or []
            if closes:
                try:
                    value += held[tk] * float(closes[-1])
                    valued += 1
                except (TypeError, ValueError):
                    pass
        out: list[dict[str, Any]] = []
        if valued:
            out.append({
                "label": "Valor agora",
                "value": _brl2(value),
                "tooltip": ("O patrimônio AGORA — Σ quantidade × última "
                            "cotação da série ao vivo (leitura PARCIAL: "
                            f"{valued} de {len(held)} papéis com série; "
                            "o ganho do dia pede a linha de base, que "
                            "ainda não respondeu).")})
        out.append({
            "label": "Posições",
            "value": str(len(held)),
            "tooltip": "Os papéis do livro (posições abertas)."})
        return out

    # the two-pass drop: a held leg whose date isn't the book's session
    # rides ``stale_leg`` (named in the notes) — never the walk.
    #
    # [v2.1.15.3] F4 (openai P2) — FAIL-CLOSED on a DATELESS BOOK: when
    # NO candidate carries a session date, the walk has no reference to
    # pair legs and twins against (and ``_session_bounds`` would read
    # TODAY's clock for a historical session). The honest state names it
    # ``no_session`` — retryable, never a silently-unverifiable chart.
    # [v2.1.15.4] mistral F3 — the note carries the SAME no_prev
    # disclosure the other states have (a dateless book with prev-less
    # legs names BOTH gaps), and deepseek 2's KPIs ride the payload
    # (the value read survives the failed pairing).
    if tk_candidates and not book_date:
        # [v2.1.15.6] openai P3 #6 — the retryable states carry the
        # session state too: the dot repaints on every 60s refresh,
        # including while the pane waits for the session date to land.
        _sess = b3_session_state()
        return {"ok": True, "empty": None, "no_session": True,
                "kpis": _partial_kpis(),
                "b3_open": _sess["b3_open"],
                "b3_label": _sess["b3_label"],
                "note": ("Yahoo respondeu, mas nenhuma série do livro "
                         "trouxe a data do pregão — sem a sessão de "
                         "referência as curvas não podem ser emparelhadas "
                         "com segurança. Tente recarregar em alguns "
                         "instantes.")
                + ("" if not missing else
                   " Sem série para: " + ", ".join(missing) + ".")
                + ("" if not no_prev else
                   " Sem fechamento anterior para: "
                   + ", ".join(no_prev) + ".")}
    tk_series: dict[str, dict] = {}
    stale_leg: list[str] = []
    for tk, s in tk_candidates.items():
        sd = s.get("date")
        if book_date and not sd:
            # [v2.1.15.2] fail-closed: a series with NO date can't be
            # verified against the book's session — it rides stale_leg
            # instead of being silently accepted.
            stale_leg.append(tk)
        elif book_date and sd != book_date:
            stale_leg.append(tk)
        else:
            tk_series[tk] = s

    # [v2.1.15.2] F3 (openai P2) — NO_BASELINE vs NO_LIVE: a responding
    # provider whose tickers all lack a previous close (or all landed on
    # the wrong session) is NOT an outage — Yahoo answered, the daily
    # comparison just can't be built. The honest state names it
    # ``no_baseline`` (with the affected positions + their exclusion
    # from the Valor-agora KPI), distinct from ``no_live`` (no series
    # answered at all). Both stay retryable — a missing baseline can
    # resolve when Yahoo publishes the previous close; an outage
    # resolves when the chain recovers.
    if not tk_series:
        has_obs = bool(no_prev or stale_leg)
        state = "no_baseline" if has_obs else "no_live"
        if state == "no_baseline":
            note = ("Yahoo respondeu, mas nenhum papel trouxe "
                    "fechamento anterior válido (ou todos vieram de "
                    "outro pregão) — a variação do dia não pode ser "
                    "calculada e o Valor-agora NÃO inclui esses "
                    "papéis. Tente recarregar; com o pregão avançado "
                    "a série costuma publicar o fechamento anterior.")
        else:
            note = ("Cotação ao vivo indisponível agora — a série "
                    "intradiária (Yahoo) não respondeu. Tente "
                    "recarregar em alguns instantes; com o pregão "
                    "fechado, a 📈 Curva segue sendo a leitura "
                    "completa.")
        note += ("" if not missing else
                 " Sem série para: " + ", ".join(missing) + ".")
        note += ("" if not no_prev else
                 " Sem fechamento anterior para: " +
                 ", ".join(no_prev) + ".")
        note += ("" if not stale_leg else
                 " Série de outro pregão: " + ", ".join(stale_leg) + ".")
        # [v2.1.15.4] deepseek 2 — the session-independent KPIs ride
        # the no_baseline state (the value read survives the missing
        # baseline; no_live keeps the plain empty state — nothing
        # answered at all).
        return {"ok": True, "empty": None, state: True, "note": note,
                "kpis": _partial_kpis() if state == "no_baseline"
                else [],
                "b3_open": b3_session_state()["b3_open"],
                "b3_label": b3_session_state()["b3_label"]}

    def _bench_ok(s: dict) -> bool:
        if not (s.get("closes") and s.get("times")):
            return False
        prev = s.get("prev_close")
        try:
            return math.isfinite(float(prev)) and float(prev) > 0.0
        except (TypeError, ValueError):
            return False

    # [v2.1.15.1] INDEPENDENT BENCHMARK AVAILABILITY (openai B-2): the
    # old all-or-nothing guard dropped the whole pane when ONE index
    # failed; now the walk renders whenever the BOOK answers, and each
    # twin rides only when its own series does — a dead twin is omitted
    # and named, never the chart.
    #
    # [v2.1.15.3] THE TWIN IS ALWAYS ON THE CHART (the user's ask: "you
    # removed area to SP500 with ganho, i didnt ask for that") — a twin
    # that ANSWERS but can't be proven to belong to the book's session
    # (dateless, or the pre-open window: before ~11:30 BRT Yahoo serves
    # the S&P's PREVIOUS session) used to be dropped entirely, and the
    # morning chart lost the curve. Dropping also mixed nothing — but
    # it deleted a curve the user tracks. Now such a twin charts as a
    # FLAT-ZERO area (the honest "ainda não abriu hoje": no bar of
    # TODAY'S session exists, so the applied-money gain is zero) with
    # its own disclosure note; the moment Yahoo serves the book's own
    # session the real bars flow in. Yesterday's bars are NEVER charted
    # on today's clock (the session mixing the guard was built for).
    bench: dict[str, dict] = {}
    bench_flat: list[str] = []
    bench_dead: list[str] = []
    for name, s in (("IBOV", ibov), ("S&P 500", sp500)):
        if not _bench_ok(s):
            bench_dead.append(name)
        elif s.get("date") == book_date:
            bench[name] = s
        else:
            bench_flat.append(name)

    # [v2.1.15.2] DYNAMIC SESSION BOUNDS — the grid clamps to B3's
    # regular session (the GRADE PERIOD TABLE above: 10:00–17:55 + call
    # 18:00 since 3 Nov 2026; the 2025/2026 US-DST windows ran the
    # shortened 10:00–16:55 + call 17:00); the close bound catches the
    # closing-call stamp. The grade reads the SESSION's own date
    # (book_date) — a Sunday re-fetch serving Friday's bars clamps to
    # Friday's window.
    sess_open, sess_close, sess_label = _session_bounds(book_date)

    # the grid: the union of every served series' timestamps, CLAMPED
    # to the B3 regular session (the working-hours ask) — the walk
    # opens at the earliest served bar (min, never the old max: the
    # S&P's 10:30/11:30 BRT open must not cut B3's opening lane).
    times: list[str] = []
    seen_t = set()
    for s in list(tk_series.values()) + list(bench.values()):
        for t in s.get("times") or []:
            if (sess_open <= t <= sess_close
                    and t not in seen_t):
                seen_t.add(t)
                times.append(t)
    times.sort()
    if not times:
        return {"ok": True, "empty": None, "no_live": True,
                "b3_open": b3_session_state()["b3_open"],
                "b3_label": b3_session_state()["b3_label"],
                "note": (f"Sem barras dentro do pregão da B3 "
                         f"({sess_label} de Brasília) — a série ao "
                         f"vivo não serve o horário regular. Tente "
                         f"recarregar em alguns instantes.")}

    # per-ticker ffill maps + the prev-close baseline
    def _ffill(s: dict) -> tuple[dict[str, float], float]:
        m = dict(zip(s["times"], s["closes"]))
        return m, float(s["prev_close"])

    maps: dict[str, dict[str, float]] = {}
    prevs: dict[str, float] = {}
    for tk, s in tk_series.items():
        maps[tk], prevs[tk] = _ffill(s)

    # [v2.1.15] THE FFILL GRID — every series carries its own LAST
    # KNOWN value forward on the union grid (the standard intraday
    # treatment: a not-yet-open index holds its previous close = zero
    # gain until its first bar; a B3 ticker past its last bar holds
    # its price instead of collapsing to prev_close).
    def _ffill_grid(m: dict[str, float], t0: float
                    ) -> dict[str, float]:
        out: dict[str, float] = {}
        last = t0
        for t in times:
            v = m.get(t)
            if v is not None:
                last = v
            out[t] = last
        return out

    tk_ff: dict[str, dict[str, float]] = {}
    for tk, m in maps.items():
        tk_ff[tk] = _ffill_grid(m, prevs[tk])
    bench_ff: dict[str, dict[str, float]] = {}
    bench_prev: dict[str, float] = {}
    for name, s in bench.items():
        m, prev = _ffill(s)
        bench_ff[name] = _ffill_grid(m, prev)
        bench_prev[name] = prev
    # [v2.1.15.3] the FLAT twins — an answered-but-off-session twin
    # carries no bar of the book's session: its grid is the twin's own
    # prev_close at every slot, so the applied-money gain reads a flat
    # honest zero all day (and the twin's pct KPI stays "—", below).
    _flat_names = list(bench_flat)
    for name in _flat_names:
        prev = float((ibov if name == "IBOV" else sp500)
                     .get("prev_close") or 0.0)
        if prev > 0.0:
            bench_ff[name] = {t: prev for t in times}
            bench_prev[name] = prev
        else:
            _flat_names.remove(name)
            bench_dead.append(name)
    bench_flat = _flat_names

    base_prev = math.fsum(held[tk] * prevs[tk] for tk in tk_series)
    if abs(base_prev) < 1e-9:
        base_prev = math.fsum(held[tk] * tk_ff[tk][times[0]]
                              for tk in tk_series) or 1.0

    # [v2.2.1.16] THE DIÁRIO WALK'S DIVIDEND CREDITS (the caixa item):
    # a pay-date DURING the session steps the walk once — the day's net
    # provento credit for THIS book (the events whose PAGAMENTO equals
    # the session's own date). The read reuses _dividend_cashflows's
    # entitlement × net-rate walk VERBATIM (the same ex-date ladder +
    # the same _net_rate JCP netting the 💰 Caixa ledger rides — never
    # a forked entitlement): called with today=book_date it answers
    # every PAID flow, and the pay_date == book_date filter keeps only
    # today's credits (offline: local SQLite, the same grid-speed
    # contract the walk's other reads own). The settlement point is
    # the session's CLOSE — the B3 payout lands at fechamento — so the
    # credit rides the LAST slot of the grid: the curve steps ONCE at
    # the end (a cash event, never a price move; a series that ends
    # before the close still lands the credit at its own last known
    # point — the grid's own close).
    day_credit = 0.0
    try:
        if book_date:
            flows, _prov_meta = _dividend_cashflows(accounts, txs,
                                                    book_date,
                                                    offline=True)
            day_credit = math.fsum(cash for pay, cash, _acc in flows
                                   if pay == book_date)
    except Exception:
        day_credit = 0.0

    profit: list[float] = []
    bench_gain: dict[str, list[float]] = {n: [] for n in bench}
    bench_gain.update({n: [] for n in bench_flat})
    value_now = base_prev
    # [v2.2.0.2] openai F10 — THE TWIN'S APPLIED BASE CLAMPS AT ZERO,
    # exactly like the EOD walk's own `v = prev_val if (prev_val or
    # 0.0) > 0 else 0.0`: a net-short/flat book applies NOTHING to the
    # twin (the old negative base made the twin move INVERSE to the
    # index — a read the EOD series and the new ⚠ note both call 0).
    bench_base = max(base_prev, 0.0)
    for t in times:
        v = math.fsum(held[tk] * tk_ff[tk].get(t, prevs[tk])
                      for tk in tk_series)
        # [v2.2.1.16] the credit lands at FECHAMENTO — the last slot
        # of the grid steps once by the day's net credit (see the
        # day_credit block above); value_now/day_gain follow, so the
        # day's read owns the credit that actually landed today.
        if day_credit and t == times[-1]:
            v += day_credit
        value_now = v
        profit.append(round(v - base_prev, 2))
        for n in list(bench) + list(bench_flat):
            iv = bench_ff[n].get(t)
            g = ((iv / bench_prev[n] - 1.0) * bench_base
                 if iv else 0.0)
            bench_gain[n].append(round(g, 2))

    # the KPIs read each series' OWN last value on the grid
    ibov_last = (bench_ff.get("IBOV", {}).get(times[-1])
                 if "IBOV" in bench else None)
    sp500_last = (bench_ff.get("S&P 500", {}).get(times[-1])
                  if "S&P 500" in bench else None)
    ibov_prev = bench_prev.get("IBOV")
    sp500_prev = bench_prev.get("S&P 500")
    ibov_pct = ((ibov_last / ibov_prev - 1.0) * 100.0
                if ibov_last and ibov_prev else None)
    sp500_pct = ((sp500_last / sp500_prev - 1.0) * 100.0
                 if sp500_last and sp500_prev else None)
    day_gain = value_now - base_prev
    day_pct = ((value_now / base_prev - 1.0) * 100.0
               if base_prev else None)

    def _pct_txt(v: float | None) -> str:
        return ("—" if v is None
                else f"{v:+.2f}".replace(".", ",").replace("-", "−")
                + "%")

    def _tone(v: float | None) -> str:
        # [v2.1.15.2] the KPI's green/red driver — computed off the
        # actual numeric sign (the % formatter's unicode minus would
        # otherwise read as neutral to the old signedHtml sign check).
        if v is None or abs(v) < 1e-9:
            return "zero"
        return "pos" if v > 0 else "neg"

    # [v2.1.15.2] SPLIT Variação do dia into R$ and % — the user's
    # ask ("split Variação do dia in 2 $ and %, red if negative green
    # positive for both"). The ``tone`` field drives the client's
    # green/red coloring (val-pos / val-neg / val-zero).
    kpis = [
        {"label": "Valor agora",
         "value": _brl2(value_now),
         "tooltip": "O patrimônio AGORA — Σ quantidade × cotação ao "
                    "vivo (posições vendidas subtraem)."},
        {"label": "Variação (R$)",
         "value": _sbrl(day_gain),
         "tone": _tone(day_gain),
         "tooltip": "O ganho/perda do pregão em REAIS: Σ quantidade × "
                    "(cotação agora − fechamento anterior)."},
        {"label": "Variação (%)",
         "value": _pct_txt(day_pct),
         "tone": _tone(day_pct),
         "tooltip": "O ganho/perda do pregão em %: variação do "
                    "patrimônio sobre o fechamento anterior."},
        {"label": "IBOV (dia)", "value": _pct_txt(ibov_pct),
         "tone": _tone(ibov_pct),
         # [v2.1.15.4] F5 (openai P3) — THREE explicit states, not
         # "live vs everything else": a DEAD benchmark (the chain
         # answered nothing) is an outage, NOT an index waiting for
         # its session to open — the old tooltip told the outage
         # "ainda não abriu".
         "tooltip": ("A variação do IBOV no pregão (ao vivo)."
                     if "IBOV" in bench else
                     ("A variação do IBOV — o índice ainda não abriu "
                      "no pregão de hoje (a curva segue plana até a "
                      "abertura)."
                      if "IBOV" in bench_flat else
                      "A variação do IBOV está indisponível agora — a "
                      "série ao vivo do índice não respondeu nesta "
                      "atualização (o restante do gráfico segue)."))},
        {"label": "S&P 500 (dia)", "value": _pct_txt(sp500_pct),
         "tone": _tone(sp500_pct),
         "tooltip": ("A variação do S&P 500 no pregão (ao vivo)."
                     if "S&P 500" in bench else
                     ("A variação do S&P 500 — o índice ainda não "
                      "abriu no pregão de hoje (a curva segue plana "
                      "até ~11:30 de Brasília, quando o pregão dos "
                      "EUA abre)."
                      if "S&P 500" in bench_flat else
                      "A variação do S&P 500 está indisponível agora "
                      "— a série ao vivo do índice não respondeu nesta "
                      "atualização (o restante do gráfico segue)."))},
    ]

    notes = [
        # [v2.1.15.4] the carteira is a STEPPED AREA now (the user's
        # ask) — the note reads the area, not the retired columns +
        # cumulative line.
        f"Cotações ao vivo (Yahoo), barras de 15 minutos DENTRO do "
        f"pregão da B3 ({sess_label} de Brasília) — a ÁREA DOURADA é o "
        f"ganho do dia da carteira em R$ sobre o fechamento anterior "
        f"(a leitura de cada 15 minutos).",
        "IBOV e S&P 500 em DEGRAUS: o mesmo patrimônio de partida "
        "(fechamento anterior, líquido) aplicado em cada índice — uma "
        "ESTIMATIVA de quanto renderia se aplicado (como na aba 📈 "
        "Curva); planos até o índice abrir (o S&P só entra no pregão "
        "~10:30/11:30 de Brasília, conforme o horário de verão dos "
        "EUA).",
    ]
    if missing:
        notes.append("Sem cotação ao vivo para " + ", ".join(missing)
                     + " — fora do gráfico (o Valor agora não inclui "
                       "esses papéis).")
    if no_prev:
        notes.append("Sem fechamento anterior na série do Yahoo para "
                     + ", ".join(no_prev)
                     + " — fora da linha de base e do gráfico "
                       "(recém-listado ou retomado de leilão).")
    if stale_leg:
        notes.append("Série de outro pregão para "
                     + ", ".join(stale_leg)
                     + " — fora do gráfico (a série do Yahoo veio de "
                       "pregão diferente do livro, "
                       + (book_date or "hoje") + ").")
    for n in bench_dead:
        notes.append(f"Sem série ao vivo do {n} agora — fora do "
                     "gráfico nesta atualização.")
    # [v2.1.15.3] the flat twins' disclosure — the curve is ON the
    # chart (the user's ask), and the note explains WHY it reads zero.
    for n in bench_flat:
        twin_date = str((ibov if n == "IBOV" else sp500)
                        .get("date") or "").strip()
        when = (f"pregão de {twin_date}" if twin_date
                else "uma série sem data de pregão")
        notes.append(f"{n} ainda não abriu no pregão de hoje — o Yahoo "
                     f"serve o {when}; a curva segue PLANA (zero) até o "
                     "índice abrir, quando as barras de hoje passam a "
                     "responder.")
    if any(q < 0 for q in held.values()):
        notes.append("O livro tem posições vendidas — as quantidades "
                     "negativas subtraem do patrimônio e a leitura "
                     "aplicada nos índices lê sobre o valor LÍQUIDO "
                     "de partida.")
    # [v2.1.15.1] claude 7 — a tx dated TODAY is valued as if held
    # since the previous close (a tx carries no time): the honest
    # disclosure instead of a silent whole-day move.
    if book_date and any(t.get("date") == book_date for t in txs):
        notes.append("Há transações com data deste pregão — o ganho do "
                     "dia as lê como se mantidas desde o fechamento "
                     "anterior (a transação não carrega hora).")
    # [v2.2.1.16] the day's dividend credit disclosure — a provento
    # whose pagamento landed ON this session steps the walk once at the
    # close (the credit rides the curve); the note names the number so
    # the step at the last slot reads for what it is.
    if day_credit:
        notes.append("💰 Proventos creditados hoje: "
                     + (_sbrl(day_credit) or "")
                     + " (a curva do dia inclui o crédito)")

    # [v2.1.15.2] THE DAILY.PNG CONTRACT — the carteira's day gain as
    # COLUMNS + the index twins as STEPPED AREAS (the BOVA/SP500
    # estimate, like the 📈 Curva subtab applies the same money). No
    # "se aplicado" labels (the same-money concept rides the note
    # above).
    # [v2.1.15.3] THE LEGEND ORDER (the user's ask: "make legend in
    # this order") — the payloads ride in the exact order the legend
    # reads: Carteira (ganho do dia) → IBOV → S&P 500; the client
    # sorts the legend by datasetIndex so it matches the payload
    # order (Chart.js lists _sortedMetasets by ``order`` — the draw
    # stacking — which reversed the legend). A flat twin ("aguarda
    # abertura") rides in ITS OWN slot, dashed — the area stays
    # visible, the reader sees it's not today's bars.
    # [v2.1.15.4] THE CARTEIRA IS A STEPPED AREA TOO (the user's
    # ask: "remove carteira (acumulado) and make carteira (ganho do
    # dia) stteped area like the others") — the v2.1.15.2/3 round
    # drew the day gain as gold COLUMNS plus a separate amber
    # cumulative LINE; the user wants ONE gold STEPPED AREA reading
    # the same ganho-do-dia grid, in the family style of the index
    # twins. The ACUMULADO dataset is retired; the legend order keeps
    # Carteira (ganho do dia) → IBOV → S&P 500.
    datasets: list[dict[str, Any]] = [
        {"label": "Carteira (ganho do dia)", "data": profit,
         "step": True, "main": True},
    ]
    if "IBOV" in bench:
        datasets.append({"label": "IBOV", "data": bench_gain["IBOV"],
                         "step": True})
    elif "IBOV" in bench_flat:
        # [v2.1.15.4] deepseek 4 — the flat twin's LABEL names its own
        # state: a dashed line sitting at zero must read "aguarda
        # abertura" (unavailable), never "flat day" — the note explains
        # it, the label now does too.
        datasets.append({"label": "IBOV (aguarda abertura)",
                         "data": bench_gain["IBOV"],
                         "step": True, "flat": True})
    if "S&P 500" in bench:
        datasets.append({"label": "S&P 500",
                         "data": bench_gain["S&P 500"], "step": True})
    elif "S&P 500" in bench_flat:
        datasets.append({"label": "S&P 500 (aguarda abertura)",
                         "data": bench_gain["S&P 500"],
                         "step": True, "flat": True})

    return {
        "ok": True,
        "empty": None,
        "session_date": book_date or None,
        "session_label": sess_label,
        "chart": {"labels": times, "datasets": datasets},
        "kpis": kpis,
        "notes": notes,
        "missing": missing,
        # [v2.1.15.1] the two missing-data classes, named separately:
        # no series at all vs. a series WITHOUT a previous close (the
        # F1 class — off the baseline, never a phantom day-gain).
        # [v2.1.15.2] + stale_leg (a series from another pregão).
        "no_prev": no_prev,
        "stale_leg": stale_leg,
        # [v2.1.15.5] the LIVE pill's own dot state (b3_session_state
        # — the Diário's 60s refresh re-paints it).
        "b3_open": b3_session_state()["b3_open"],
        "b3_label": b3_session_state()["b3_label"],
    }


# ── [v2.1.15.4] THE 🔴 LIVE TAB'S OWN HISTORY — Anual + Mensal ────────────────
# The user's ask: "rename 📅 Diário to LIVE and make subtabs Anual - Mensal -
# Diario, where mensal is cumulative for the month of diario and Anual would
# be just the final values of diário for the day, for both mensal and anual,
# shouldnt save on weekends, etc". The daily final gain of the book for every
# B3 pregão of the current year (cotahist EOD closes — the same
# Σ qty × (close_D − close_{D−1}) read the Diário walk applies intraday),
# served as two series:
#
#   - ANUAL: one point per pregão — the day's FINAL gain (non-cumulative);
#   - MENSAL: the CURRENT month's pregões with the month's RUNNING CUMULATIVE
#     ("cumulative for the month of diário").
#
# Weekends/holidays never appear: the calendar is the union of the served
# EOD close dates — only real pregões have closes ("shouldn't save on
# weekends, etc" holds by construction). TODAY rides the tail as a LIVE point
# when the intraday chain answers (the same payload the Diário subtab reads,
# its own session guards included); when it doesn't, the series ends at the
# last completed pregão and the note says so.
#
# [v2.1.15.5] THE ROUND'S REWRITES (the uploaded reviews + the user's asks):
#   · ALL THREE SERIES (the user: "Mensal ... with all 3 Carteira, IBOV and
#     SP500" / "Anual - just save the last position of daily for all 3
#     Carteira-IBOX-SP500"): the IBOV (BOVA11) and S&P 500 (IVVB11) twins
#     join BOTH series — the same "applied money" read the Diário serves
#     ((índice_D/índice_{D−1} − 1) × o patrimônio do pregão anterior),
#     one point per pregão, its own cumulative for the month.
#   · [F1 openai P1 / mistral F1] CORPORATE ACTIONS never fabricate a
#     gain: the qty ladder already folds desdobramentos/grupamentos/
#     bonificações into run_qty, but the closes are RAW cotahist — a 2:1
#     split booked 200 × (15 − 30) = −R$ 3.000 of phantom loss. The walk
#     now factors the BASELINE: for each booking window the product of
#     the pure corp factors (Π f) divides the previous close
#     (qty_after × (close_D − close_{D−1}/F)) — the split above books
#     200 × (15 − 30/2) = 0, the honest day. Inplit migrations (and a
#     bonificação onto a zero position) have no clean factor — those
#     DAYS are guarded out of the booking and disclosed in the notes
#     (the house rule: skip + name, never guess).
#   · [openai P3 #4] THE WEEKEND BASELINE: a glitched Saturday row used
#     to become Monday's baseline (px_closes[i−1] is the RAW previous
#     row); the walker now tracks the LAST VALID weekday close, so
#     Monday books against Friday's real close.
#   · [openai P2 #2] LIVE-ONLY BOOKS: the no_data return fired before
#     the intraday read — a book whose first position opened TODAY
#     (before any EOD sync) showed "Sem pregões lidos" even with a
#     valid live reading. The intraday read now runs FIRST; a valid
#     today-live tail serves a live-only series.
#   · [openai P2 #3] CLOSED-DAY STATS: "Dias +/−", "Melhor dia" and
#     "Pior dia" now read the EOD-ONLY gains (today's live tail never
#     counts as a closed pregão); the accumulated totals keep it.
#   · [mistral F2] THE 90s MEMO: the EOD year walk re-ran on every 60s
#     tick — a memo keyed (scope, today) serves the assembled payload
#     for 90s; the 🔄 Atualizar button passes force=1 (bypasses it).
#   · [v2.1.15.5] b3_open — the LIVE pill's own dot state (the user's
#     ask: "green dot while stock exchange is open and can turn red
#     while its closed").
#   · [v2.1.15.6] HOLIDAY HONESTY (all three reviews — openai #5 /
#     deepseek #2 / mistral F2): the clock alone paints a pulsing GREEN
#     "ABERTO" dot on Carnaval at 14:00. A LOCAL B3 holiday table
#     (2024–2030, the official no-pregão calendar: the 9 fixed national
#     dates + the vésperas 24/12 and 31/12 + Carnaval Mon+Tue, Sexta-
#     feira Santa and Corpus Christi, Easter-derived) answers the
#     weekday check; a year OUTSIDE the table degrades honestly (the
#     label names "feriados não verificados" — never a guessed green
#     or red). The synced cotahist calendar CANNOT answer "today"
#     mid-pregão (its rows only exist post-close — is_session(today)
#     reads False while the pregão runs), so the table is the honest
#     source, not the EOD set.
_B3_HOLIDAYS: dict[int, frozenset[str]] = {
    2024: frozenset(("01-01", "02-12", "02-13", "03-29", "04-21",
                     "05-01", "05-30", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    2025: frozenset(("01-01", "03-03", "03-04", "04-18", "04-21",
                     "05-01", "06-19", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    2026: frozenset(("01-01", "02-16", "02-17", "04-03", "04-21",
                     "05-01", "06-04", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    2027: frozenset(("01-01", "02-08", "02-09", "03-26", "04-21",
                     "05-01", "05-27", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    2028: frozenset(("01-01", "02-28", "02-29", "04-14", "04-21",
                     "05-01", "06-15", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    2029: frozenset(("01-01", "02-12", "02-13", "03-30", "04-21",
                     "05-01", "05-31", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
    # [v2.1.15.7] F2 (openai + mistral, Easter-arithmetic verified):
    # Good Friday 2030 is 04-19 (Easter Sunday = 04-21), not 04-20.
    2030: frozenset(("01-01", "03-04", "03-05", "04-19", "04-21",
                     "05-01", "06-20", "09-07", "10-12", "11-02",
                     "11-15", "11-20", "12-24", "12-25", "12-31")),
}


_LIVEHIST_MEMO_TTL = 90.0
# [v2.1.15.7] the key is (scope, today, store-rev) — see live_history_report
# (deepseek #3: a mutation busts the memo).
# [v2.2.0.11] openai F9 — THE ROOT JOINS THE KEY: the walk reads the
# RESOLVED data root's portfolio (portfolio_service() resolves
# WEBUI_DATA_ROOT per call), but the memo keyed only (scope, today,
# rev) — two roots with the same scope/day/rev (the test fixture's
# every-test root swap; a multi-root deployment) shared one entry, so
# root A's walk could serve as root B's "fresh" 90s answer. The root
# identity rides the key (the same signature the v2.2.0.9/0.10 root-
# isolation sweep applied to the home/tickers memos).
_LIVEHIST_MEMO: dict[tuple[str, str, int, str], tuple[float, dict[str, Any]]] = {}
# [v2.1.15.6] openai P3 #8 — the per-key single-flight locks (one walk
# per (scope, today, rev); concurrent callers wait and serve the memo the
# first walker wrote, never a second walk).
# [v2.2.0.11] F9's own twin — the lock registry rides the same
# root-scoped key shape.
_LIVEHIST_MEMO_LOCKS: dict[tuple[str, str, int, str], Any] = {}
# [v2.1.15.8] openai P3 #3 / mistral F4 — THE REGISTRY GUARD: every
# request mutates the lock registry (setdefault) and every walker prunes
# it, but the v2.1.15.7 prune ran UNGUARDED — (a) the .items()
# iteration could raise RuntimeError under a concurrent insert, and
# (b) a lock HANDED OUT via setdefault but not yet acquired read as
# idle (unlocked, no hot memo) and got pruned, so the next arrival
# created a SECOND lock for the same key and the stalled holder walked
# alongside it — single-flight defeated exactly where the registry
# pruning was supposed to keep it cheap. Every registry mutation and
# iteration now rides this guard, and a walker re-checks its lock's
# IDENTITY inside the acquired region: a pruned-and-replaced handout
# re-acquires the canonical lock instead of walking on the orphan.
_LIVEHIST_MEMO_REGISTRY_LOCK: Any = threading.Lock()


def _b3_holiday(day_iso: str) -> bool | None:
    """True/False from the local B3 table (2024–2030); None when the
    year is outside it — the honest "cannot answer"."""
    d = str(day_iso or "")[:10]
    try:
        days = _B3_HOLIDAYS.get(int(d[:4]))
    except ValueError:
        return None
    if days is None:
        return None
    return d[5:10] in days


def _b3_grade_source(session_iso: str) -> str:
    """[v2.1.15.9] deepseek F1 — WHICH SCHEDULE the answer rides: an
    Ofício-published row ("oficio") or the press-expected seasonal
    tail from 15 Mar 2027 ("press" — the extension is this winter's
    grade; the press expects the shortened 16:55/17:0 back when the
    US enters DST, but B3 has NOT published the 2027 notice). The
    session payload carries it so the dot's label can say "(esperado)"
    — a press guess presented as fact is the same class of plausible-
    wrong the .7 "permanent" claim was."""
    return ("press" if (session_iso or _brazil_today().isoformat())
            >= _B3_SEASONAL_TAIL_FROM else "oficio")


def b3_session_state() -> dict[str, Any]:
    """[v2.1.15.5] The B3 regular session's clock state — open or
    closed RIGHT NOW (Brasília), for the LIVE pill's dot (the user's
    ask). Weekends read closed. [v2.1.15.6] A B3 HOLIDAY the local
    table knows reads CLOSED (never a green pulse on Carnaval); a year
    outside the table degrades to the clock read, disclosed in the
    label (deepseek's honest fallback). [v2.1.15.9] The label carries
    "(esperado)" while the grade rides the press-expected 2027 tail
    (deepseek F1 — the user can see the guess, not just trust it)."""
    # [v2.1.15.5] the Brasília clock rides the seam (webui/ports.py —
    # core.* never imports directly from a service).
    from webui.ports import brazil_now
    now = brazil_now()
    if now is None:
        # [v2.2.0] F1 — THE NO-CLOCK FALLBACK CARRIES THE SAME
        # DISCLOSURE: the .9 early return resolved the label from ""
        # (and the grade from "" — each re-reading its own fallback
        # date) and RETURNED BEFORE the "(esperado)" suffix, so a 2027
        # press-grade day with an unavailable clock read as the
        # official schedule while the machine field said press. The
        # fallback date is captured ONCE, the grade and the label
        # resolve from that SAME date, and the disclosure appends
        # exactly like the clocked path.
        fb_iso = _brazil_today().isoformat()
        fb_grade = _b3_grade_source(fb_iso)
        fb_label = _session_bounds(fb_iso)[2]
        if fb_grade == "press":
            fb_label += " (esperado)"
        return {"b3_open": None, "b3_label": fb_label,
                "b3_grade": fb_grade}
    today_iso = now.date().isoformat()
    grade = _b3_grade_source(today_iso)
    open_h, close_h, label = _session_bounds(today_iso)
    if grade == "press":
        label += " (esperado)"
    hol = _b3_holiday(today_iso)
    if hol is True:
        return {"b3_open": False, "b3_label": label + " · feriado B3",
                "b3_grade": grade}
    hm = now.strftime("%H:%M")
    is_open = bool(now.weekday() < 5 and open_h <= hm <= close_h)
    if hol is None:
        label += " (feriados não verificados)"
    return {"b3_open": is_open, "b3_label": label, "b3_grade": grade}


def _attach_session_clock(rep: dict[str, Any]) -> dict[str, Any]:
    """[v2.1.15.7] openai P3 #7 — EVERY envelope answers the session
    state, including the empty books: the client only repaints the LIVE
    dot when the response carries b3_open, so an early no_users/
    no_accounts/no_txs return left a stale dot on the 60s refresh. The
    clock read is cheap and side-effect free."""
    try:
        sess = b3_session_state()
        rep = dict(rep)
        rep["b3_open"] = sess["b3_open"]
        rep["b3_label"] = sess["b3_label"]
    except Exception:
        pass
    return rep


def live_history_report(scope: str, force: bool = False) -> dict[str, Any]:
    import threading
    import time as _time
    from datetime import timedelta

    # [v2.1.15.6] openai P3 #7 — ONE TODAY, FROM THE BRASÍLIA CLOCK: the
    # memo key and the walk's own calendar used to read date.today(),
    # so a UTC host rolled the day at 21:00 BRT (the memo re-keyed and
    # the year/month metadata read "tomorrow" for three hours). The
    # session dot's own clock now owns the day; the host date stays the
    # honest fallback when the zone clock cannot answer.
    from webui.ports import brazil_now
    _now = brazil_now()
    today_iso = (_now.date() if _now is not None
                 else date.today()).isoformat()
    # [v2.1.15.7] deepseek #3 — THE MEMO BUSTS ON A MUTATION: the key
    # carries the store's own revision (bumped by every tx/fund/user
    # create-update-delete), so a fixed transaction NEVER serves the
    # pre-fix walk for the rest of the 90s TTL — the old (scope, today)
    # key kept the stale number looking current for up to 90s with the
    # force=1 escape hatch as the only way out.
    try:
        _rev = int(portfolio_service()._snapshot().get("rev") or 0)
    except Exception:
        _rev = 0
    # [v2.2.0.11] openai F9 — the ROOT IDENTITY joins the key (see
    # _LIVEHIST_MEMO's own note): the walk reads the resolved root's
    # portfolio store, so the memo must key on the same identity.
    try:
        from data_sources._base.catalog import resolve_data_root
        _root_id = str(resolve_data_root()[0])
    except Exception:
        _root_id = ""
    memo_key = (scope, today_iso, _rev, _root_id)

    # [v2.1.15.6] openai P3 #6 — the MEMOIZED clock never serves: a
    # memo-served payload can carry a b3_open up to 90s old while the
    # panes refresh every 60s. Every serve answers the state RIGHT NOW.
    _serve_fresh_clock = _attach_session_clock

    # [v2.1.15.6] openai P3 #8 — PER-KEY SINGLE-FLIGHT: the memo lookup
    # and write were uncoordinated — two concurrent misses walked the
    # whole year twice, and an older normal request could finish AFTER
    # a forced refresh and overwrite the newer payload. A per-key lock
    # (double-checked) serializes the walks; a waiter serves the first
    # walker's fresh memo instead of re-walking.
    # [v2.1.15.7] openai P3 #6 — THE FORCED TWIN: a force that WAITED
    # on the lock serves the walk that finished AFTER it was asked
    # (entered below) — a double-clicked 🔄 Atualizar no longer runs
    # two serial full-year walks.
    # [v2.1.15.8] openai P3 #3 / mistral F4 — THE IDENTITY RECHECK: the
    # handout and the acquire are separate steps, and a prune between
    # them (the v2.1.15.7 prune ran unguarded — see the registry-lock
    # note above) could orphan our handout. The walk only proceeds
    # while holding the lock that IS the registry's canonical entry for
    # the key: prune never drops a LOCKED lock and setdefault never
    # replaces an existing entry, so a canonical check inside the
    # acquired region is stable for the whole critical section; an
    # orphaned holder releases and retries on the fresh lock instead.
    while True:
        with _LIVEHIST_MEMO_REGISTRY_LOCK:
            lock = _LIVEHIST_MEMO_LOCKS.setdefault(memo_key,
                                                   threading.Lock())
        entered = _time.monotonic()
        with lock:
            with _LIVEHIST_MEMO_REGISTRY_LOCK:
                if _LIVEHIST_MEMO_LOCKS.get(memo_key) is not lock:
                    continue          # pruned mid-stall — retry, fresh
            hit = _LIVEHIST_MEMO.get(memo_key)
            if (not force or (hit is not None and hit[0] >= entered)):
                # non-forced: serve the hot memo; forced: only when a
                # walk finished after this request was made (the
                # overlap case).
                if hit and _time.monotonic() - hit[0] < _LIVEHIST_MEMO_TTL:
                    return _serve_fresh_clock(hit[1])
            rep = _live_history_walk(scope, today_iso)
            # [v2.1.15.8] the memo write + both prunes ride the
            # registry guard, iterating SNAPSHOT lists (a concurrent
            # setdefault can no longer raise "dictionary changed size
            # during iteration").
            with _LIVEHIST_MEMO_REGISTRY_LOCK:
                _LIVEHIST_MEMO[memo_key] = (_time.monotonic(), rep)
                if len(_LIVEHIST_MEMO) > 24:        # a stale-scope prune
                    now = _time.monotonic()
                    for k in [k for k, v in list(_LIVEHIST_MEMO.items())
                              if now - v[0] > _LIVEHIST_MEMO_TTL]:
                        _LIVEHIST_MEMO.pop(k, None)
                # [v2.1.15.7] openai P3 #6 — the LOCK registry prunes too
                # (one lock per (scope, day, rev) leaked otherwise; an
                # idle, unlocked entry with no hot memo is safe to drop —
                # a fresh request re-creates its own lock, and the
                # identity recheck above makes that handoff safe).
                if len(_LIVEHIST_MEMO_LOCKS) > 24:
                    # [v2.1.15.9] mistral F1 — THE PRUNE `NameError`: the
                    # .8 identity guard referenced `lk` OUTSIDE the list
                    # comprehension that binds it (Python 3 comprehension
                    # variables don't leak), so the first prune with a
                    # candidate — >24 keys with any idle, memo-less lock,
                    # the steady state of a busy deployment — raised
                    # NameError AFTER paying the full walk, on every
                    # walk-completing request, forever (the hot memos
                    # masked it). The identity check rides INSIDE the
                    # comprehension, where `lk` is in scope.
                    for k in [k for k, lk in
                              list(_LIVEHIST_MEMO_LOCKS.items())
                              if not lk.locked()
                              and not _LIVEHIST_MEMO.get(k)
                              and _LIVEHIST_MEMO_LOCKS.get(k) is lk]:
                        _LIVEHIST_MEMO_LOCKS.pop(k, None)
            return _serve_fresh_clock(rep)


def _live_history_walk(scope: str, today: str) -> dict[str, Any]:
    from datetime import timedelta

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

    # [v2.1.15.6] openai P3 #7 — the walk reads the ONE today it was
    # handed (the Brasília clock's own day — see live_history_report);
    # no internal date.today() re-reads the host clock.
    year_start = f"{date.fromisoformat(today).year}-01-01"
    # the price window pads 20 days before the YEAR'S OWN START (not
    # before today — the map must span the whole year, or the walk
    # reads nothing on a book whose closes predate the last 20 days):
    # the first in-year close of each ticker pairs against LAST
    # December's close (a year-boundary gain is a real gain, not a
    # phantom "no baseline" day).
    px_from = (date.fromisoformat(today).replace(month=1, day=1)
               - timedelta(days=20)).isoformat()

    # the traded tickers of the WHOLE year window — a name sold in March
    # earned Jan–Mar gains and must ride the walk (the book-at-each-date
    # read, not the currently-held read).
    tickers: set[str] = set()
    for t in txs:
        tk = t.get("ticker")
        if tk and (t.get("date") or "") >= year_start:
            tickers.add(tk)
    # a name only traded BEFORE the year still held now also earns: the
    # current book joins the walk too.
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        for tk in (svc._replay_for(
                acc["id"], acc_txs, rev=snap["rev"])[0] or {}):
            tickers.add(tk)
    if not tickers:
        return {"ok": True, "empty": "no_txs"}

    # the merged qty step per ticker — Σ over accounts of each ladder's
    # own run_qty deltas (a corp action the engine already adjusts rides
    # the ladder; raw tx qty arithmetic would miss it).
    # [v2.1.15.5] F1 (openai P1 / mistral F1) — THE CORP FACTOR MAP:
    # alongside the qty delta, each PURE corp multiply (desdobramento
    # f, grupamento 1/f, bonificação (run_after/run_before)) is
    # collected per DATE so the walk can fold the baseline. Inplits
    # (migrations) and a bonificação onto a zero position carry no
    # clean factor — the date is GUARDED instead (skip + disclose,
    # never a guessed phantom).
    # [v2.1.15.6] openai P1 #1 — THE SAME MARKET EVENT ONCE: the ladder
    # rides per account, but the underlying event is ONE — the same
    # 2:1 split recorded in both accounts multiplied the same
    # ticker/date entry into 4 and booked a phantom +R$ 3.000 on a
    # flat day (200 shares × (15 − 30/4); the honest fold is 2). The
    # map now collects the DISTINCT factors per (ticker, date) —
    # equivalent records across accounts deduplicate; genuinely
    # different events on the same date still multiply.
    deltas: dict[str, dict[str, float]] = {tk: {} for tk in tickers}
    # [v2.1.15.8] openai's typing note — the annotation now matches the
    # (factor, action) tuple keys the .7 round's dedup stores.
    corp_f: dict[str, dict[str, dict[tuple[float, str], None]]] = {}
    corp_guard: dict[str, set[str]] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        for tk in sorted(tickers):
            rows = svc._ticker_ladder(acc_txs, tk)
            prev_q = 0.0
            for r in rows or []:
                d = r.get("date") or ""
                q = float(r.get("run_qty") or 0.0)
                if d:
                    deltas[tk][d] = deltas[tk].get(d, 0.0) + (q - prev_q)
                    if r.get("type") == "corp":
                        action = r.get("action") or ""
                        f = float(r.get("factor") or 0.0)
                        if action == "inplit":
                            # a ticker migration — the position arrives
                            # from another paper's own timeline; no
                            # pure factor exists for THIS close series.
                            corp_guard.setdefault(tk, set()).add(d)
                        elif action == "rights":
                            # bonificação/subscrição: qty += q at no
                            # price — the honest factor is the qty
                            # ratio (run_after/run_before); a rights
                            # step onto a ZERO position is an arrival
                            # (guarded, like the inplit).
                            if abs(prev_q) > 1e-9 and abs(q) > 1e-9:
                                eff = q / prev_q
                                if eff > 0 and abs(eff - 1.0) > 1e-9:
                                    m = corp_f.setdefault(tk, {})\
                                        .setdefault(d, {})
                                    # [v2.1.15.7] mistral F4 / openai #4
                                    # — the key carries the ACTION: two
                                    # genuinely different same-date events
                                    # with the SAME ratio (a split and a
                                    # bonificação, both ×2) multiply; only
                                    # the SAME class of event at the same
                                    # ratio (the two-account duplicate
                                    # split) folds once.
                                    m[(round(eff, 9), "rights")] = None
                            else:
                                corp_guard.setdefault(tk, set()).add(d)
                        elif f > 0 and abs(f - 1.0) > 1e-9:
                            m = corp_f.setdefault(tk, {})\
                                .setdefault(d, {})
                            # [v2.1.15.7] the (factor, action) key — same
                            # class at the same ratio folds once (the
                            # duplicated cross-account event), different
                            # classes multiply.
                            m[(round(f, 9), action)] = None
                prev_q = q
    # the per-date product of the DISTINCT factors (the dedup above —
    # openai P1 #1): a single factor maps to itself; two different
    # events on the same date multiply. [v2.1.15.7] the keys are
    # (factor, action) pairs now — the product reads the factor back.
    corp_factors: dict[str, dict[str, float]] = {
        tk: {d: math.prod(k[0] for k in mm) for d, mm in m.items()}
        for tk, m in corp_f.items()
    }

    # the daily gains — per ticker over ITS OWN close dates (each move
    # books exactly once, on the day the new close printed; an illiquid
    # paper's 3-day-old close books nothing until a fresh close lands).
    # [v2.1.15.5] the LAST-VALID-CLOSE walker (openai P3 #4): the
    # baseline only advances on valid WEEKDAY rows, so a glitched
    # Saturday close never leaks into Monday's gain; and each booking
    # window folds its corp factors into the baseline (F1 above).
    gain_by_day: dict[str, float] = {}
    no_px: list[str] = []
    tk_val_step: dict[str, dict[str, float]] = {}
    guarded_days: set[str] = set()
    for tk in sorted(tickers):
        px_dates, px_closes = _price_map(tk, px_from, today)
        if not px_dates:
            no_px.append(tk)
            continue
        step = deltas.get(tk) or {}
        factors = corp_factors.get(tk) or {}
        guarded = corp_guard.get(tk) or set()
        qty = 0.0
        di = 0               # the step walker's cursor (tx dates ASC)
        tx_dates = sorted(step)
        prev_valid: float | None = None
        for i in range(len(px_dates)):
            d = px_dates[i]
            # [the user's rule] "shouldn't save on weekends, etc" —
            # the close-date union already excludes them (cotahist has
            # no weekend rows), but a glitched/foreign row in the feed
            # never becomes a pregão point NOR a baseline: the explicit
            # weekday guard (openai P3 #4 — the RAW i−1 row used to
            # serve Saturday's close to Monday).
            try:
                if date.fromisoformat(d).weekday() >= 5:
                    continue
            except ValueError:
                continue
            c = float(px_closes[i])
            # advance the qty walker for EVERY valid close (the
            # pre-year ones too): a December tx must already own its
            # qty by the year's first close — only the BOOKING is
            # year-gated. The window's corp product (F) and guard
            # flags ride the same advance.
            f_win = 1.0
            guard_win = False
            while di < len(tx_dates) and tx_dates[di] <= d:
                dd = tx_dates[di]
                qty += step[dd]
                if dd in factors:
                    f_win *= factors[dd]
                if dd in guarded:
                    guard_win = True
                di += 1
            # the book's value step (the applied-money base the index
            # twins read): this ticker's qty × ITS close at each valid
            # close date, ffill-ed onto the union calendar below.
            if abs(qty) > 1e-9:
                tk_val_step.setdefault(tk, {})[d] = qty * c
            elif tk in tk_val_step:
                tk_val_step[tk][d] = 0.0
            if prev_valid is None:
                prev_valid = c
                continue
            if d >= year_start:
                # F1 — the baseline FOLD: on a corp-event window the
                # previous close is divided by the window's factor
                # product (a 2:1 split's 30 becomes 15); a guarded
                # window (inplit/bonificação-from-zero) books nothing
                # and the day is named in the notes — the disclosure
                # fires even when the qty LEFT with the migration (the
                # origin's inplit day holds qty 0, still a guarded day).
                if guard_win:
                    guarded_days.add(d)
                elif abs(qty) > 1e-9 and f_win > 0:
                    gain_by_day[d] = (gain_by_day.get(d, 0.0)
                                      + qty * (c - prev_valid / f_win))
            prev_valid = c

    days = sorted(d for d in gain_by_day if d >= year_start)

    # TODAY's LIVE point — the Diário payload's own final gains (its
    # session guards included: an off-day re-fetch serves the LAST
    # pregão's series and must never claim today). [v2.1.15.5] openai
    # P2 #2 — the read runs BEFORE the no_data decision: a live-only
    # book (first position TODAY, EOD not yet synced) serves its live
    # point instead of "Sem pregões lidos".
    today_gain: float | None = None
    today_ibov: float | None = None
    today_sp: float | None = None
    today_date = ""
    try:
        rep = intraday_report(scope)
        if (rep.get("ok") and not rep.get("empty")
                and not (rep.get("no_live") or rep.get("no_baseline")
                         or rep.get("no_session"))
                and rep.get("session_date") == today):
            data = (rep.get("chart", {}).get("datasets") or [{}])
            if data and data[0].get("data"):
                today_gain = round(float(data[0]["data"][-1]), 2)
                today_date = str(rep.get("session_date"))
            # [v2.2.0.2] openai F14 — THE RAW-INDEX TWIN FALLBACK IS
            # GONE: the Diário's own "IBOV"/"S&P 500" datasets ride
            # ^BVSP/^GSPC (the raw INDEXES — ^GSPC in DOLLARS, no FX),
            # so serving them as the twins' tail reintroduced the exact
            # definition mismatch the ETF rewrite removed. The twins'
            # tail now comes from the SAME ETFs the history rides
            # (BOVA11.SA/IVVB11.SA — the block after the EOD walk) or
            # the point stays an honest gap.
    except Exception:
        today_gain = None

    # today's EOD close may already exist (post-close + sync): today
    # rode as a normal EOD day above — the LIVE point never double-
    # books a day the EOD already covered; it only fills today BEFORE
    # its close lands (mid-pregão).
    today_is_eod = today in gain_by_day
    tail_rides = (today_gain is not None and not today_is_eod)
    if not days and not tail_rides:
        # [v2.1.15.6] openai P3 #6 — the retryable states carry the
        # session state too (the dot repaints on the 60s refresh even
        # while the pane waits for the COTAHIST sync).
        sess = b3_session_state()
        return {"ok": True, "empty": None, "no_data": True,
                "note": ("Nenhum pregão do ano teve cotação de fechamento "
                         "para os papéis do livro ainda — sincronize a "
                         "fonte COTAHIST na página Sincronização."),
                "b3_open": sess["b3_open"], "b3_label": sess["b3_label"]}

    # ── the three EOD series: carteira + the applied twins ──────────
    gains: list[float] = []
    labels: list[str] = []
    for d in days:
        labels.append(d)
        gains.append(round(gain_by_day[d], 2))

    # the book's value per union date (ffill of each ticker's own
    # qty×close steps) — the money the twins apply each pregão.
    all_val_dates = sorted({d for m in tk_val_step.values() for d in m})
    val_by_date: dict[str, float] = {}
    if all_val_dates:
        last_vals = {tk: 0.0 for tk in tk_val_step}
        for d in all_val_dates:
            for tk, m in tk_val_step.items():
                v = m.get(d)
                if v is not None:
                    last_vals[tk] = v
            val_by_date[d] = math.fsum(last_vals.values())

    def _val_at(d: str) -> float | None:
        # the book's value at (or before) date d — None when the
        # calendar has nothing there yet.
        best: float | None = None
        for vd in all_val_dates:
            if vd > d:
                break
            best = val_by_date[vd]
        return best

    # [v2.1.15.5] THE INDEX TWINS' EOD WALK — the Diário's applied read
    # on the year: for each pregão the twin's realized return × the
    # book's value at the PREVIOUS pregão (the money that would have
    # ridden it). A twin with no closes serves no series (dead, named);
    # a leading label with no prior twin close reads None (spanGaps).
    def _bench_eod(sym: str) -> tuple[list[Any], bool]:
        bdates, bcloses = _price_map(sym, px_from, today)
        bd: list[str] = []
        bc: list[float] = []
        for d, c in zip(bdates, bcloses):
            try:
                if date.fromisoformat(d).weekday() >= 5:
                    continue
            except ValueError:
                continue
            bd.append(d)
            bc.append(float(c))
        if not bd:
            return [], False
        out: list[Any] = []
        idx = 0
        prev_close: float | None = None
        prev_val: float | None = None
        # [v2.1.15.6] openai P2 #3 — THE CARRIED BOOK'S FIRST POINT: the
        # price window pads 20 days before the year, so the twin usually
        # has a close BEFORE the first displayed label. Seeding
        # prev_close/prev_val from that last valid session books the
        # first label's applied gain ((index return) × the previous
        # pregão's book value) instead of a flat None — a book carried
        # through year-end read "—" on its first session's twin. The
        # seed stays None when no prior twin close exists (a twin that
        # only starts with the year) or the BOOK had no value there yet
        # (a first-label None remains the honest no-prior-book read).
        if labels:
            j = 0
            while j < len(bd) and bd[j] < labels[0]:
                j += 1
            if j > 0:
                prev_close = bc[j - 1]
                prev_val = _val_at(bd[j - 1])
        for d in labels:
            while idx + 1 < len(bd) and bd[idx + 1] <= d:
                idx += 1
            if bd[idx] > d:
                out.append(None)
                prev_close = None
                prev_val = None
                continue
            c_now = bc[idx]
            if prev_close is None or prev_val is None:
                out.append(None)
            else:
                r = (c_now / prev_close - 1.0) if prev_close > 0 else 0.0
                v = prev_val if (prev_val or 0.0) > 0 else 0.0
                out.append(round(v * r, 2))
            prev_close = c_now
            prev_val = _val_at(d)
        return out, True

    ibov_eod, ibov_ok = _bench_eod("BOVA11")
    sp_eod, sp_ok = _bench_eod("IVVB11")

    # [v2.2.0.1] claude #1 — THE TAIL READS ITS OWN INSTRUMENTS: the
    # EOD twins ride BOVA11/IVVB11 (the B3 ETFs, in REAIS), but the
    # tail read the Diário's own ^BVSP/^GSPC datasets — the RAW
    # indexes, with ^GSPC in DOLLARS and no FX — so the S&P twin's
    # final point jumped by the day's USD/BRL move (and the IBOV twin
    # by the ETF-vs-index tracking error): the twin CHANGED DEFINITION
    # on its last point. The tail now fetches the SAME ETFs' live
    # series and books (ETF return) × the book value at the previous
    # pregão — one instrument, one definition, start to end.
    if tail_rides:
        try:
            from data_sources.quotes.live import \
                intraday_series as _tail_is
            _et = (_tail_is(["BOVA11.SA", "IVVB11.SA"],
                            interval="15m").get("series") or {})

            def _etf_tail(sym_sa: str) -> float | None:
                s = _et.get(sym_sa) or {}
                if s.get("date") != today:   # a stale range=1d series
                    return None               # never serves today's point
                closes = s.get("closes") or []
                if not closes:
                    return None
                try:
                    c = float(closes[-1])
                    p = float(s.get("prev_close"))
                except (TypeError, ValueError):
                    return None
                # [v2.2.0.3] openai F5 — the LATEST close needs the
                # same validation prev_close always had: intraday_series
                # floats its values and can pass NaN/inf through, which
                # poisoned the daily return and the cumulative total
                # (_last_valid treated any non-None as valid). An
                # invalid observation is a GAP (None), never a value.
                if not (math.isfinite(c) and c > 0.0):
                    return None
                if not (math.isfinite(p) and p > 0.0):
                    return None
                # the applied-gain basis: the book's value at the LAST
                # completed pregão (the same prev_val the EOD walk
                # books against).
                v = _val_at(labels[-1]) if labels else None
                if v is None:
                    return None
                # [v2.2.0.2] openai F10 — a NON-POSITIVE applied book
                # reads 0.0 (nothing applied — the EOD walk's own
                # clamp), NOT a gap: a None left the old intraday
                # value in place, contradicting the flat-twin note.
                if v <= 0.0:
                    return 0.0
                _ret = v * (c / p - 1.0)
                if not math.isfinite(_ret):
                    return None
                return round(_ret, 2)

            _tb = _etf_tail("BOVA11.SA")
            _ts = _etf_tail("IVVB11.SA")
            if _tb is not None:
                today_ibov = _tb
            if _ts is not None:
                today_sp = _ts
        except Exception:
            pass  # the intraday datasets stay as the honest fallback

    # the LIVE tail slots (all three twins together — the Diário's own
    # final readings for today).
    if tail_rides:
        labels.append(today)
        gains.append(today_gain)
        if ibov_ok:
            ibov_eod.append(today_ibov)
        if sp_ok:
            sp_eod.append(today_sp)

    def _cum(src: list[Any]) -> list[Any]:
        out: list[Any] = []
        run = 0.0
        for v in src:
            if v is None:
                out.append(None)
                continue
            run = round(run + float(v), 2)
            out.append(run)
        return out

    cums = _cum(gains)
    ibov_cums = _cum(ibov_eod) if ibov_ok else []
    sp_cums = _cum(sp_eod) if sp_ok else []

    # the month slice + its OWN cumulative for ALL THREE series (the
    # user's "cumulative for the month of diário").
    month_prefix = today[:7]

    def _month_slice(vals: list[Any]) -> list[Any]:
        return [v for d, v in zip(labels, vals) if d[:7] == month_prefix]

    m_labels = [d for d in labels if d[:7] == month_prefix]
    m_gains = _month_slice(gains)
    m_cum = _cum(m_gains)
    m_ibov = _month_slice(ibov_eod) if ibov_ok else []
    m_ibov_cum = _cum(m_ibov) if ibov_ok else []
    m_sp = _month_slice(sp_eod) if sp_ok else []
    m_sp_cum = _cum(m_sp) if sp_ok else []

    year_total = (cums[-1] or 0.0) if cums else 0.0
    month_total = (m_cum[-1] or 0.0) if m_cum else 0.0
    # [v2.2.0.2] openai F13 — A MISSING TODAY POINT NEVER ZEROES THE
    # TOTAL: `cums[-1] or 0.0` read the trailing None (today's live
    # twin that could not answer) as a 0,00 acumulado and ERASED the
    # year-to-date benchmark KPI on a single unavailable quote. The
    # total now keeps the LAST VALID cumulative; today's missing
    # point stays a gap on the chart.
    def _last_valid(vals: list[Any]) -> float | None:
        for v in reversed(vals):
            if v is not None:
                return float(v)
        return None

    ibov_total = (_last_valid(ibov_cums)
                  if ibov_ok and ibov_cums else None)
    sp_total = (_last_valid(sp_cums)
                if sp_ok and sp_cums else None)
    # [v2.1.15.5] openai P2 #3 — the closed-pregão stats read the
    # EOD-ONLY gains: today's live tail rides the accumulated totals
    # but never counts as a closed positive/negative day, nor as the
    # final best/worst pregão.
    eod_gains = [round(gain_by_day[d], 2) for d in days]
    pos = sum(1 for g in eod_gains if g > 1e-9)
    neg = sum(1 for g in eod_gains if g < -1e-9)
    best = max(eod_gains, default=0.0)
    worst = min(eod_gains, default=0.0)
    best_d = days[eod_gains.index(best)] if eod_gains and best > 1e-9 else ""
    worst_d = (days[eod_gains.index(worst)]
               if eod_gains and worst < -1e-9 else "")

    def _tone(v: float | None) -> str:
        if v is None or abs(v) < 1e-9:
            return "zero"
        return "pos" if v > 0 else "neg"

    # [v2.1.15.6] THE ANUAL RESTORE (the user's call: "restore what
    # you did originally for anual, having multiple areas in this
    # one will just polute the data") — the KPI strip splits: the
    # SHARED five (the original v2.1.15.4 set) + the twins' year pair
    # as the MENSAL pane's own (the Diário's three-series family rides
    # the Mensal/Diário panes only — "the other 2 are ok").
    kpis = [
        {"label": "Ano (acumulado)", "value": _sbrl(year_total),
         "tone": _tone(year_total),
         "tooltip": "O ganho acumulado do ano em R$ — a soma dos ganhos "
                    "de cada pregão (Σ qty × (fechamento − fechamento "
                    "anterior))."},
        {"label": "Mês (acumulado)", "value": _sbrl(month_total),
         "tone": _tone(month_total),
         "tooltip": "O ganho acumulado no mês corrente — a leitura "
                    "cumulativa do Diário para os pregões do mês."},
        {"label": "Melhor dia", "value": _sbrl(best) if best > 1e-9 else "—",
         "tone": _tone(best),
         "tooltip": ("O melhor pregão ENCERRADO do ano em R$"
                     + (f" ({_fmt_date(best_d)})." if best_d else ".")
                     + " O pregão de hoje ao vivo não conta aqui.")},
        {"label": "Pior dia", "value": _sbrl(worst) if worst < -1e-9 else "—",
         "tone": _tone(worst),
         "tooltip": ("O pior pregão ENCERRADO do ano em R$"
                     + (f" ({_fmt_date(worst_d)})." if worst_d else ".")
                     + " O pregão de hoje ao vivo não conta aqui.")},
        {"label": "Dias +/−", "value": f"{pos}↑ / {neg}↓",
         "tone": "pos" if pos >= neg else "neg",
         "tooltip": f"Quantos pregões ENCERRADOS do ano fecharam no "
                    f"positivo ({pos}) e no negativo ({neg}) — de "
                    f"{len(eod_gains)} pregões com leitura; o pregão de "
                    "hoje ao vivo não conta até fechar."},
    ]
    # [v2.2.0.2] openai F13 — the totals can now be None when every
    # point (incl. today's) was a gap; the KPI reads "—" for that.
    mensal_kpis = [
        {"label": "IBOV (ano)",
         "value": (_sbrl(ibov_total) or "—") if ibov_ok else "—",
         "tone": _tone(ibov_total) if (ibov_ok and ibov_total is not None) else "zero",
         "tooltip": ("O mesmo dinheiro do livro aplicado no IBOV "
                     "(BOVA11) no acumulado do ano — a leitura gêmea "
                     "do Diário, pregão a pregão."
                     if ibov_ok else
                     "Sem série de fechamento do BOVA11 — a curva "
                     "gêmea não entra nesta leitura.")},
        {"label": "S&P 500 (ano)",
         "value": (_sbrl(sp_total) or "—") if sp_ok else "—",
         "tone": _tone(sp_total) if (sp_ok and sp_total is not None) else "zero",
         "tooltip": ("O mesmo dinheiro do livro aplicado no S&P 500 "
                     "(IVVB11) no acumulado do ano — a leitura gêmea "
                     "do Diário, pregão a pregão."
                     if sp_ok else
                     "Sem série de fechamento do IVVB11 — a curva "
                     "gêmea não entra nesta leitura.")},
    ]

    notes = [
        "Leitura EOD (COTAHIST): o ganho FINAL de cada pregão — Σ "
        "quantidade × (fechamento do dia − fechamento anterior), a "
        "mesma leitura do Diário aplicada ao fechamento. Só pregões "
        "reais aparecem — finais de semana e feriados nunca têm ponto "
        "(não são 'salvos').",
        "O ANUAL lê o valor final de cada dia; o MENSAL acumula os "
        "pregões do mês corrente. Proventos e caixa ficam fora desta "
        "leitura (o ganho do dia é o do PREÇO das posições, como no "
        "Diário).",
        # [v2.2.0.1] claude #5 — THE GAIN BOOKING'S OWN OMISSIONS, named
        # where the curve reads: the gain is booked only while a
        # position is OPEN at the close (a position SOLD today books
        # nothing for today's move; a position BOUGHT today is credited
        # with the whole day's move from the previous close) — the
        # cumulative curve is a PRICE read, not the total return.
        "Como o ganho é lançado: só posições ABERTAS no fechamento "
        "ganham o ponto do dia (uma venda no dia D não conta a variação "
        "de D; uma compra em D já conta o dia INTEIRO desde o "
        "fechamento anterior) — a curva é a leitura de PREÇO, não o "
        "retorno total.",
    ]
    # [v2.2.0.1] claude #2 — A NET-SHORT/FLAT BOOK gets an honest twin
    # note instead of a silently-flat curve: the applied twins read 0
    # on the days the book's value is ≤ 0 (nothing applied), while the
    # Carteira line can still move.
    if any((v is not None and v <= 0.0)
           for v in val_by_date.values()):
        notes.append("⚠️ Em dias com patrimônio ≤ 0 (livro zerado ou "
                     "vendido a descoberto), os gêmeos aplicados leem 0 "
                     "— nada estava aplicado — enquanto a linha da "
                     "Carteira pode se mover.")
    if tail_rides:
        notes.append("O último ponto é o pregão de HOJE ao vivo (a "
                     "leitura do Diário agora) — muda até o fechamento; "
                     "com o EOD sincronizado ele congela no valor final.")
        if not days:
            # the live-only book (openai P2 #2): the EOD walk has
            # nothing yet, but today's live reading serves alone.
            notes.append("Primeiro pregão do livro AO VIVO — ainda sem "
                         "fechamentos EOD no ano: a série lê só o ponto "
                         "de hoje; com a sincronização COTAHIST os "
                         "pregões encerrados entram.")
    elif not today_is_eod:
        notes.append("Hoje ainda não tem ponto: a série cobre os "
                     "pregões ENCERRADOS (o EOD de hoje entra após o "
                     "fechamento + sincronização; o valor ao vivo lê na "
                     "sub-aba Diário).")
    if no_px:
        notes.append("Sem série de fechamento para "
                     + ", ".join(no_px)
                     + " — fora do gráfico (os ganhos desses papéis "
                       "não entram na leitura).")
    if guarded_days:
        notes.append("Dias com evento corporativo sem fator limpo "
                     "(inplit/bonificação sem posição) — fora da "
                     "leitura: "
                     + ", ".join(_fmt_date(d) for d in sorted(guarded_days))
                     + ".")
    # [v2.1.15.6] the twin-specific notes ride the MENSAL pane only
    # (the Anual pane's chart no longer carries the gêmeas — a dead-
    # twin note there would name a curve the pane doesn't draw).
    mensal_notes: list[str] = [
        "IBOV e S&P 500 são os GÊMEOS aplicados (BOVA11/IVVB11): o "
        "retorno do índice no pregão × o patrimônio do pregão "
        "anterior — a mesma leitura do Diário, acumulada no mês.",
    ]
    for name, sym, ok in (("IBOV", "BOVA11", ibov_ok),
                          ("S&P 500", "IVVB11", sp_ok)):
        if not ok:
            mensal_notes.append(f"Sem série de fechamento do {name} "
                                f"({sym}) — a curva gêmea não entra "
                                "nesta leitura.")
    if tail_rides and ibov_ok and today_ibov is None:
        mensal_notes.append("O gêmeo IBOV de hoje não respondeu na "
                            "leitura ao vivo — o ponto de hoje fica "
                            "vazio na curva do índice.")
    if tail_rides and sp_ok and today_sp is None:
        mensal_notes.append("O gêmeo S&P 500 de hoje não respondeu na "
                            "leitura ao vivo — o ponto de hoje fica "
                            "vazio na curva do índice.")

    sess = b3_session_state()
    return {
        "ok": True,
        "empty": None,
        "year": date.fromisoformat(today).year,
        # the current month as YYYY-MM (the Mensal pane's own header —
        # the client never guesses it from the labels).
        "month_ym": month_prefix,
        "today_live": ({"date": today_date, "gain": today_gain,
                        "ibov": today_ibov, "sp500": today_sp}
                       if today_gain is not None else None),
        # [v2.1.15.5] the twins' own flags — a dead twin has no arrays.
        "ibov_ok": ibov_ok,
        "sp_ok": sp_ok,
        # [v2.1.15.6] THE ANUAL RESTORE — the year series is the
        # CARTEIRA alone again (one point per pregão, the day's final
        # gain): the gêmeas' arrays left the year payload (they ride
        # the month series + the mensal KPIs, where the three-series
        # family lives — "the other 2 are ok").
        "year_series": {"labels": labels, "gain": gains, "cum": cums},
        "month_series": {"labels": m_labels, "gain": m_gains, "cum": m_cum,
                         "ibov_gain": m_ibov if ibov_ok else None,
                         "ibov_cum": m_ibov_cum if ibov_ok else None,
                         "sp_gain": m_sp if sp_ok else None,
                         "sp_cum": m_sp_cum if sp_ok else None},
        "kpis": kpis,
        "mensal_kpis": mensal_kpis,
        "notes": notes,
        "mensal_notes": mensal_notes,
        "b3_open": sess["b3_open"],
        "b3_label": sess["b3_label"],
    }
