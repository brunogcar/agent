"""metrics/wacc.py -- WACC (Weighted Average Cost of Capital) valuation metric.

[v2.0]

WACC = COE × (E / (D + E)) + Kd × (1 - tax) × (D / (D + E))

Where:
  COE = Cost of Equity (CAPM)        -- from coe_at() (returns FRACTION, e.g. 0.166)
  E   = Market Cap                   -- price_at() × shares_at()  (BRL)
  D   = Total Debt                   -- debt_at()                 (BRL)
  Kd  = Cost of Debt                 -- interest_paid_at() / debt_at()
                                        (falls back to financial_result_at() / debt_at()
                                         when interest_paid is None)
  tax = Effective Tax Rate           -- effective_tax_rate_at() (FRACTION, e.g. 0.25)
                                        (defaults to 0.25 -- Brazilian combined IRPJ+CSLL --
                                         when tax is None)

SIGN-HANDLING CONVENTION
-------------------------
DVA 7.08.03 (interest_paid) is reported as a NEGATIVE figure (wealth OUTFLOW).
DRE 3.06 (financial_result) is the NET figure (income - expense; negative when
expense > income). To keep Kd a POSITIVE cost-of-debt rate, we take the
absolute value of interest_paid (or financial_result) before dividing by debt.
This avoids Kd being negative (which would nonsensically REDUCE WACC).

INTERPRETATION
--------------
  - WACC < 8%:  cheap capital (low risk, low rates)
  - WACC 8-12%: typical Brazilian corporate range
  - WACC > 14%: expensive capital (high risk, high rates, or high leverage)
  - WACC = COE when debt = 0 (all-equity firm)
  - WACC = None when D+E == 0 (no capital structure) or when COE/price/shares
    are missing (can't compute the equity cost leg)

DCF USAGE
---------
WACC is the standard discount rate for DCF (Discounted Cash Flow) valuation.
Future free cash flows are discounted at WACC to compute enterprise value:
  EV = Σ FCF_t / (1 + WACC)^t

ENGINES + METRICS COMPOSED
--------------------------
  - coe (metric)            -- Cost of Equity (CAPM: Rf + β × ERP)
  - price                   -- B3 daily close (COTAHIST)
  - shares                  -- FRE shares outstanding
  - debt                    -- BPP 2.01.04 + 2.02.01 (Empréstimos e Financiamentos)
  - interest_paid (engine)  -- DVA 7.08.03 (Remuneração do Capital de Terceiros, TTM)
  - financial_result        -- DRE 3.06 (Resultado Financeiro, TTM) -- fallback Kd
  - effective_tax_rate      -- EBT-based effective tax rate

Usage:
    from skills.cvm.calculations.metrics.wacc import wacc_at, wacc_history
    w = wacc_at("PETR4", "2024-06-30")    # -> 0.12 (12% as a fraction)
    h = wacc_history("PETR4", "2024-01-01", "2024-12-31")
"""
from __future__ import annotations

from skills.cvm.calculations.engines.price import price_at, price_series
from skills.cvm.calculations.engines.shares import shares_at, shares_periods
from skills.cvm.calculations.engines.bpp.debt import debt_at, debt_periods
from skills.cvm.calculations.engines.dva.interest_paid import (
    interest_paid_at,
    interest_paid_periods,
)
from skills.cvm.calculations.engines.dre.financial_result import (
    financial_result_at,
    financial_result_periods,
)
from skills.cvm.calculations.metrics.coe import coe_at, coe_history
from skills.cvm.calculations.metrics.effective_tax_rate import (
    effective_tax_rate_at,
    effective_tax_rate_history,
)
from skills.cvm.calculations.engines.selic import selic_at
from skills.cvm.calculations._registry import MetricSpec, register_metric


# Default effective tax rate when the metric returns None.
# Brazilian combined IRPJ (15% + 10% surtax on profit > R$240k/yr) + CSLL (9%)
# ≈ 34% for large companies. The 25% default here is a conservative midpoint
# used by the rapinav2 reference implementation for missing-tax fallback.
DEFAULT_TAX_RATE = 0.25


def _compute_kd(company: str, date: str, debt: float) -> float | None:
    """Compute the pre-tax cost of debt (Kd) at a given date.

    Kd = |interest_paid| / debt   (primary, from DVA 7.08.03)
    Kd = |financial_result| / debt (fallback, from DRE 3.06 — net, less precise)

    Returns None when neither interest_paid nor financial_result is available.

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.
        debt: Total debt at date (must be > 0 -- caller is responsible).

    Returns:
        Kd as a FRACTION (e.g., 0.06 for 6%), or None.
    """
    interest = interest_paid_at(company, date)
    if interest is not None:
        return abs(interest) / debt

    # Fallback: use the net financial result (less precise -- includes
    # financial income, not just interest expense on debt).
    fin_result = financial_result_at(company, date)
    if fin_result is not None:
        return abs(fin_result) / debt

    return None


# -- Ratio: WACC = COE × E/(D+E) + Kd × (1-tax) × D/(D+E) ---------------------

def wacc_at(company: str, date: str) -> float | None:
    """Compute WACC (Weighted Average Cost of Capital) at a specific date.

    WACC = COE × (E / (D + E)) + Kd × (1 - tax) × (D / (D + E))

    Args:
        company: Ticker, name, or CNPJ.
        date: YYYY-MM-DD.

    Returns:
        WACC as a FRACTION (e.g., 0.12 for 12%), or None if:
        - COE is None (CAPM inputs missing)
        - Market Cap (E) is None (price or shares missing)
        - Debt (D) is None (BPP snapshots missing)
        - D + E == 0 (no capital structure)
        - Kd is None (interest_paid AND financial_result both missing while D > 0)
          — only when D > 0; for D == 0, WACC collapses to COE (all-equity firm).
    """
    coe = coe_at(company, date)
    if coe is None:
        # [v4 fix] COE returns None when Beta is unavailable (the COTAHIST IBOV proxy
        # fails + COTAHIST proxy fails). Instead of giving up, compute a
        # rough COE = Rf + ERP (assuming Beta = 1.0, market-average risk).
        # [v1.12] Falls back to DEFAULT_RF_PCT when SGS DB is missing.
        selic_pct = selic_at(company, date)
        if selic_pct is None:
            selic_pct = 14.0  # DEFAULT_RF_PCT — current Brazilian Selic target
        rf = selic_pct / 100.0
        erp = 0.055  # Damodaran 2024 EM ERP
        coe = rf + 1.0 * erp  # Beta = 1.0 default

    price = price_at(company, date)
    if price is None or price <= 0:
        return None

    shares = shares_at(company, date)
    if shares is None or shares <= 0:
        return None

    # Market Cap (equity value)
    e = price * shares

    # Debt (book value -- market value of debt is rarely disclosed in Brazil)
    d = debt_at(company, date)
    if d is None:
        # No debt snapshot — treat as missing data, not zero debt
        return None

    # Capital structure total
    v = d + e
    if v == 0:
        return None

    # All-equity firm: WACC = COE (debt weight = 0, equity weight = 1)
    if d == 0:
        return coe

    # Cost of debt (with financial_result fallback)
    kd = _compute_kd(company, date, d)
    if kd is None:
        # [v3 fix] If neither interest_paid nor financial_result is available,
        # use a default Kd = Selic + 3% credit spread (common for Brazilian
        # corporates). [v1.12] Falls back to DEFAULT_RF_PCT when SGS missing.
        selic_pct = selic_at(company, date)
        if selic_pct is None:
            selic_pct = 14.0  # DEFAULT_RF_PCT — current Brazilian Selic target
        kd = (selic_pct + 3.0) / 100.0  # Selic (fraction) + 3% spread

    # Effective tax rate (default to Brazilian 25% if missing)
    tax = effective_tax_rate_at(company, date)
    if tax is None:
        tax = DEFAULT_TAX_RATE

    # Capital structure weights
    w_e = e / v
    w_d = d / v

    return coe * w_e + kd * (1.0 - tax) * w_d


# -- History: time series with WACC + components ------------------------------

def wacc_history(company: str, date_from: str, date_to: str) -> list[dict]:
    """Compute WACC time series for a date range.

    WACC changes whenever ANY component changes:
      - COE changes when Selic (daily) or Beta (rolling 30-day window) changes
      - Market Cap (E) changes when price (daily) or shares (annual) change
      - Debt (D) changes quarterly (BPP snapshots)
      - Kd changes quarterly (interest_paid / debt)
      - Effective tax rate changes quarterly (EBT / tax)

    We build the date axis from the UNION of:
      - coe_history() dates           (Selic + Beta changes)
      - price_series() dates          (daily -- dominant axis when available)
      - shares_periods() dates        (annual)
      - debt_periods() dates          (quarterly)
      - interest_paid_periods() dates (quarterly TTM)
      - effective_tax_rate_history()  (quarterly — tax + EBT changes)

    For each date, we call wacc_at() (which recomputes COE, price, shares,
    debt, Kd, tax from the *_at functions -- consistent point-in-time values).
    The dict also returns the components so consumers can show WACC bridges.

    Args:
        company: Ticker.
        date_from: YYYY-MM-DD.
        date_to: YYYY-MM-DD.

    Returns:
        List of {"date", "wacc", "coe", "kd", "weights"} sorted oldest-first.
        weights = {"e": market_cap, "d": debt, "e_weight": e/(d+e), "d_weight": d/(d+e)}
        Entries with None WACC (missing inputs) are included with wacc=None
        so charts show gaps.
    """
    # Collect candidate dates from each source
    all_dates: set[str] = set()

    # coe_history (quarterly — Selic + Beta changes)
    try:
        for entry in coe_history(company, date_from, date_to):
            all_dates.add(entry["date"])
    except Exception:
        pass

    # price_series (daily — dominant axis)
    try:
        for entry in price_series(company, date_from, date_to):
            all_dates.add(entry["date"])
    except Exception:
        pass

    # shares_periods (annual step function — filter by range)
    try:
        for sp in shares_periods(company):
            if date_from <= sp["date"] <= date_to:
                all_dates.add(sp["date"])
    except Exception:
        pass

    # debt_periods (quarterly step function)
    try:
        for dp in debt_periods(company):
            if date_from <= dp["date"] <= date_to:
                all_dates.add(dp["date"])
    except Exception:
        pass

    # interest_paid_periods (quarterly TTM)
    try:
        for ip in interest_paid_periods(company):
            if date_from <= ip["date"] <= date_to:
                all_dates.add(ip["date"])
    except Exception:
        pass

    # effective_tax_rate_history (quarterly)
    try:
        for entry in effective_tax_rate_history(company, date_from, date_to):
            all_dates.add(entry["date"])
    except Exception:
        pass

    if not all_dates:
        return []

    sorted_dates = sorted(all_dates)
    result: list[dict] = []

    for date in sorted_dates:
        # Gather each component individually so we can also surface them
        # in the result dict (for WACC bridge charts).
        coe = coe_at(company, date)

        price = price_at(company, date)
        shares = shares_at(company, date)
        e = (price * shares) if (price is not None and shares is not None
                                  and price > 0 and shares > 0) else None

        d = debt_at(company, date)

        kd = None
        if d is not None and d > 0:
            kd = _compute_kd(company, date, d)

        tax = effective_tax_rate_at(company, date)
        tax_eff = tax if tax is not None else DEFAULT_TAX_RATE

        wacc: float | None = None
        weights: dict = {"e": e, "d": d, "e_weight": None, "d_weight": None}

        if (coe is not None and e is not None and d is not None
                and (d + e) != 0):
            v = d + e
            w_e = e / v
            w_d = d / v
            weights["e_weight"] = w_e
            weights["d_weight"] = w_d

            if d == 0:
                # All-equity firm: WACC = COE
                wacc = coe
            elif kd is not None:
                wacc = coe * w_e + kd * (1.0 - tax_eff) * w_d

        result.append({
            "date": date,
            "wacc": wacc,
            "coe": coe,
            "kd": kd,
            # [v2.1.8] the effective tax the row itself used (the 25%
            # fallback included) — the WebUI's WACC what-if pre-fills
            # its IR input with it (openai 1.9: a hardcoded 34% baseline
            # disagreed with the official number before any input).
            "tax": tax_eff,
            "weights": weights,
        })

    return result


def wacc_components_at(company: str, date: str) -> dict:
    """Compute ONE wacc_history-shaped row directly at a single date.

    [WebUI v2.2.1.4] THE FINANCEIRO PERF FIX — the one-date read. The
    WebUI's WACC what-if pre-fill only needs the LATEST row; walking
    wacc_history() built a DAILY date axis (price_series' union — ~80
    trading days per 120-day window) and recomputed COE (beta: a 5Y
    IBOV proxy fetch + OLS per distinct end-date), price, shares, debt,
    Kd and tax for EVERY one of them (~640 engine calls) to then throw
    everything but the last row away — the 3-minute Financeiro load.
    This function computes exactly one row with the SAME logic
    (no wacc_at() beta=1 COE fallback — a None COE row stays None, so
    callers can back off to an earlier date exactly like the history
    walk's "last row with coe or wacc non-None" semantics).

    Returns a wacc_history() row dict:
    {"date", "wacc", "coe", "kd", "tax", "weights"}.
    """
    coe = coe_at(company, date)

    price = price_at(company, date)
    shares = shares_at(company, date)
    e = (price * shares) if (price is not None and shares is not None
                             and price > 0 and shares > 0) else None

    d = debt_at(company, date)

    kd = None
    if d is not None and d > 0:
        kd = _compute_kd(company, date, d)

    tax = effective_tax_rate_at(company, date)
    tax_eff = tax if tax is not None else DEFAULT_TAX_RATE

    wacc: float | None = None
    weights: dict = {"e": e, "d": d, "e_weight": None, "d_weight": None}

    if (coe is not None and e is not None and d is not None
            and (d + e) != 0):
        v = d + e
        w_e = e / v
        w_d = d / v
        weights["e_weight"] = w_e
        weights["d_weight"] = w_d
        if d == 0:
            wacc = coe
        elif kd is not None:
            wacc = coe * w_e + kd * (1.0 - tax_eff) * w_d

    return {
        "date": date,
        "wacc": wacc,
        "coe": coe,
        "kd": kd,
        "tax": tax_eff,
        "weights": weights,
    }


def wacc_components_latest(company: str, max_back_days: int = 14) -> dict | None:
    """The latest computable WACC row — a newest-first back-off, not a history.

    [WebUI v2.2.1.4] replaced the v2.1.x consumer's full
    ``wacc_history(today−120d, today)`` walk (a DAILY date axis — ~80
    trading days × COE/beta+price+shares+debt+Kd+tax recomputes) with
    this one-date read: try candidate dates newest-first, return the
    FIRST row whose COE or WACC is non-None.

    [v2.2.1.5] THE DATE-AXIS FIX (openai 1.1 + deepseek — the 14-day
    CALENDAR walk was a selection regression): the old consumer walked
    the HISTORY's own date axis — the union of coe/price/shares/debt/
    tax dates — so a thinly-traded company whose last qualifying date
    sat 20+ days back still got its WACC. A pure today-back calendar
    walk returns None for exactly that company (the last price print
    is older than the window). The candidates now come from the SAME
    union the history walk builds — the DATE LISTS only (no per-date
    engine computes; each source is one SQL/period read), newest-first.
    Only when the union is empty does the calendar back-off run (the
    degenerate no-sources case).

    Returns None when no candidate date in the window yields a
    computable row.
    """
    from datetime import date as _date, timedelta as _td
    today = _date.today()

    # 1) the history's own candidate dates, newest-first. Each source
    #    read is the SAME one the history walk pays per source (once),
    #    not per date.
    #    [v2.2.1.6] deepseek #4 — THE COE-DATE-FIRST ORDERING: the
    #    union mixes DAILY price dates with the sparse statement dates;
    #    a liquid name with a COE/beta gap walked every daily price
    #    date first (each a full wacc_components_at compute that can
    #    only fail the same way — COE is None on all of them). The
    #    walk now takes the COE HISTORY's own dates first (the dates a
    #    row can actually qualify on), then the rest of the union.
    #
    #    [v2.2.1.7] TWO REVIEW FIXES (openai: the coe_history read ran
    #    TWICE — once for coe_dates, once for the union; deepseek #5:
    #    coe_dates included the axis's None-COE dates, so the "first"
    #    segment was dates that can only fail):
    #    a) coe_history is read ONCE and the result feeds both sets;
    #    b) coe_dates carries ONLY the dates the COE history actually
    #       COMPUTED (coe non-None — the dates a row can qualify on).
    #       A stale-beta company (no computable COE in the 120d window
    #       on the history's axis) falls through to the union — its
    #       per-date coe_at reads may still resolve older betas, so
    #       skipping the union outright (deepseek's proposal) would
    #       break that case; the QUALIFYING dates first still stops the
    #       walk on the first try for every healthy name.
    candidates: set[str] = set()
    coe_dates: set[str] = set()
    date_to = today.isoformat()
    date_from = (today - _td(days=120)).isoformat()
    try:
        coe_rows = coe_history(company, date_from, date_to) or []
    except Exception:
        coe_rows = []
    for entry in coe_rows:
        d = (entry or {}).get("date")
        if not d:
            continue
        d = str(d)
        candidates.add(d)
        if (entry or {}).get("coe") is not None:
            coe_dates.add(d)
    for reader in (
        lambda: price_series(company, date_from, date_to),
    ):
        try:
            for entry in reader() or []:
                d = (entry or {}).get("date")
                if d:
                    candidates.add(str(d))
        except Exception:
            pass
    for reader in (
        lambda: shares_periods(company),
        lambda: debt_periods(company),
        lambda: interest_paid_periods(company),
    ):
        try:
            for sp in reader() or []:
                d = (sp or {}).get("date")
                if d and date_from <= str(d) <= date_to:
                    candidates.add(str(d))
        except Exception:
            pass
    try:
        for entry in effective_tax_rate_history(company, date_from, date_to) or []:
            d = (entry or {}).get("date")
            if d:
                candidates.add(str(d))
    except Exception:
        pass

    # [v2.2.1.7] THE SHARED ENGINE SCOPE — the walk's per-date
    # wacc_components_at calls share one engine_cache_scope (the same
    # series fetches underneath COE/price/debt/tax are (company,
    # window)-shaped, and the scope is the registry's own contract).
    from skills._base import engine_cache_scope
    if candidates or coe_dates:
        with engine_cache_scope():
            for d in (sorted(coe_dates, reverse=True)
                      + sorted(candidates - coe_dates, reverse=True)):
                row = wacc_components_at(company, d)
                if row.get("coe") is not None or row.get("wacc") is not None:
                    return row
        return None

    # 2) degenerate fallback — no candidate dates at all: a short
    #    calendar walk (the pre-v2.2.1.5 behavior, kept for honesty).
    for i in range(max_back_days):
        row = wacc_components_at(company, (today - _td(days=i)).isoformat())
        if row.get("coe") is not None or row.get("wacc") is not None:
            return row
    return None


# -- Register with the metric registry ----------------------------------------

register_metric(MetricSpec(
    name="wacc",
    per_share_label=None,        # Valuation ratio -- no per-share value
    per_share_key=None,
    per_share_fn=None,
    ratio_label="WACC",
    ratio_key="wacc",
    ratio_fn=wacc_at,
    history_fn=wacc_history,
    engines=["coe", "price", "shares", "debt", "interest_paid", "financial_result"],
    category="valuation",
    aliases=["weighted_average_cost_of_capital", "custo_medio_capital", "cmcap"],
    allow_negative=False,
    tooltip=(
        "WACC = COE × E/(D+E) + Kd×(1-tax) × D/(D+E). "
        "Custo Médio Ponderado de Capital. Discount rate for DCF."
    ),
))
