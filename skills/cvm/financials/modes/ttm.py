"""Mode: ttm -- rolling TTM (anualizado) time series.

For each historical quarter-end date, computes TTM (trailing twelve months)
values using the existing `compute_ttm_with_engines()` — flow metrics via
calculations engines (revenue_at, ebit_at, etc.), snapshot metrics via
4-quarter averaging. Produces a time series with ~4 data points per year,
deseasonalized.

This is the "Anualiz" tab from the user's private spreadsheet — rolling
TTM recomputed at every quarter boundary, so you can chart trends without
quarterly noise.

Registered as "ttm" in skills.cvm.financials._registry.MODES via the
@register_mode decorator. Auto-discovered by __init__.py.
"""
from __future__ import annotations

from skills._base import engine_cache_scope
from skills.cvm.financials._registry import register_mode
from skills.cvm.financials.modes.quarterly import quarterly
from skills.cvm.financials.metrics import compute_ttm_with_engines


# Maps a quarter number (1-4) to its calendar end-date suffix (MM-DD).
_QUARTER_END_SUFFIX = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


@register_mode(
    "ttm",
    description=(
        "Rolling TTM (anualizado) time series. For each historical quarter, "
        "computes trailing-12-months values via calculations engines. "
        "Deseasonalizes flow metrics (DRE/DFC) — 4 data points per year "
        "with quarterly noise smoothed. Default: 8 TTM periods (2 years)."
    ),
    params={
        "company":     "str. B3 ticker (PETR4), name, or CNPJ. Required.",
        "periods":     "int. Number of TTM periods to return. Default: 8.",
        "consolidado": "int. 1=consolidated (default), 0=individual.",
        "windows":     "str. 'all' (default) computes every TTM window; "
                       "'ends' computes ONLY the first and the last (the "
                       "WebUI's main view reads just latest + year-ago — "
                       "the 3 middle windows were computed and thrown "
                       "away).",
        "quarterly_data": "dict. [WebUI v2.2.1.16] A PREFETCHED quarterly() "
                          "response (periods >= this mode's periods+3) — the "
                          "caller that already fetched the quarterly series "
                          "shares it here instead of this mode running its "
                          "own DFP+ITR pass (the financials.py overview's "
                          "single-fetch build). Trimmed to periods+3, the "
                          "newest quarters — identical to what the internal "
                          "call would have returned.",
    },
    include_in_all=False,
    examples=[
        'skill(domain="cvm", sub_domain="financials", mode="ttm", params=\'{"company":"PETR4"}\')',
    ],
)
def ttm(company: str = "", periods: int = 8, consolidado: int = 1,
        windows: str = "all", quarterly_data: dict | None = None) -> dict:
    """Rolling TTM (anualizado) time series.

    For each historical quarter-end date, computes TTM values:
      - Flow metrics (revenue, EBIT, D&A, earnings, FCO/FCI/FCF, EBITDA):
        via calculations engines (TTM derivation at that date)
      - Snapshot metrics (ativo_total, caixa, PL, divida_bruta):
        4-quarter average at that date (same as compute_ttm_with_engines)
      - Ratios (margins, ROA/ROE, debt ratios): computed from TTM metrics

    Skips quarters with fewer than 4 quarters of history behind them
    (can't compute TTM). The first TTM data point appears at the 4th
    quarter of available history.

    Args:
        company: Ticker, name, or CNPJ.
        periods: Number of TTM periods to return. Default: 8 (2 years).
        consolidado: 1=consolidated (default), 0=individual.
        windows: [WebUI v2.2.1.8] 'all' (default) computes every window
            in the range; 'ends' computes ONLY the OLDEST and NEWEST —
            the WebUI's overview build reads just ``periods[0]`` (the
            year-ago window) and ``periods[-1]`` (the latest), so the
            middle windows were 8-engine chains computed and thrown
            away on every build (the 180s loads' line item — 5 windows
            → 2, a ~60% cut of the section's cost). 'ends' still
            fetches the same ``periods + 3`` quarters (the year-ago
            window's snapshot average needs them) and bails honest
            (``insufficient_data``) when the NEWEST window can't
            compute — an older window must never wear the 'latest'
            label.
        quarterly_data: [WebUI v2.2.1.16] a PREFETCHED quarterly()
            response carrying at least ``periods + 3`` periods — skips
            the mode's own quarterly() call (the caller's shared fetch —
            the ITEM 3 single-fetch overview build; the newest
            ``periods + 3`` quarters are taken, exactly the window the
            internal call would have fetched).

    Returns:
        Dict shaped as ``{"status": "ok", "company": ..., "periods": [...]}``
        where each period is ``{"period_range", "ttm_date", "metrics",
        "ratios"}``. The periods are sorted oldest-first.
    """
    if not company:
        return {"status": "error", "error": "company is required"}

    print(f"[financials] TTM: Fetching quarterly data for {company}...", flush=True)

    # Fetch enough quarters to compute `periods` TTM data points.
    # Need `periods + 3` quarters (first 3 can't produce TTM).
    quarters_needed = periods + 3
    # [v2.2.1.16] the shared/prefetched quarterly series — when the caller
    # already ran quarterly() (the WebUI overview's single-fetch build:
    # the quarterly section + this mode ride ONE call), its newest
    # `periods + 3` quarters are exactly the window the internal fetch
    # would have returned (newest-N, oldest-first ordering preserved).
    if (isinstance(quarterly_data, dict)
            and quarterly_data.get("status") == "ok"):
        qrt = {**quarterly_data,
               "periods": list(quarterly_data.get("periods") or [])
               [-quarters_needed:]}
    else:
        # [WebUI v2.2.1.7] include_ttm=False — the TTM mode reads ONLY
        # ``periods`` (it computes its own windows right below); the
        # quarterly response's own ttm section was an 8-engine chain
        # computed and thrown away on every call (PERF-B's fix 2).
        qrt = quarterly(company=company, periods=quarters_needed,
                        consolidado=consolidado, include_ttm=False)
    if qrt.get("status") != "ok":
        return qrt

    all_quarters = qrt.get("periods") or []
    if len(all_quarters) < 4:
        return {"status": "insufficient_data",
                "error": f"Need 4+ quarters for TTM, got {len(all_quarters)}"}

    print(f"[financials] TTM: Computing TTM for {len(all_quarters) - 3} periods...", flush=True)

    ttm_periods: list[dict] = []
    # [v2.2.1.8] THE ENDS-ONLY ELIGIBLE SET (the WebUI's main/full
    # overview reads just the oldest (year-ago) and the newest
    # (latest) windows — the middle ones were computed and discarded).
    # Every other consumer keeps the full walk ('all').
    eligible = list(range(3, len(all_quarters)))
    if windows == "ends" and len(eligible) > 2:
        eligible = [eligible[0], eligible[-1]]
    # [v2.2.1.8] review — THE YEAR-AGO PAIRING GUARD: ends mode ships
    # [oldest, newest] as [year-ago, latest], but a SHORT history
    # (recent IPOs: 5-7 quarters) puts the two windows only 1-3
    # quarters apart — the service would label that Δ as "1 ano"
    # (the old >= _TTM_PERIODS walk suppressed it honestly). Only the
    # newest window ships when the ends aren't a real year apart.
    if (windows == "ends" and len(eligible) == 2
            and (eligible[-1] - eligible[0]) < 4):
        eligible = [eligible[-1]]
    # [v9] Wrap the TTM loop in engine_cache_scope() so the 8 engine calls
    # per period (revenue_at, ebit_at, da_at, ttm_earnings_at, operating_cf_at,
    # investing_cf_at, financing_cf_at, compute_ebitda_from_engines) share a
    # single cache. Without this, each _get_dfp_* / _get_itr_* fetcher
    # re-queries the DB on every call (8 periods × 8 engines = 64 redundant
    # fetches). When called via the dashboard, the dashboard's outer scope
    # (propagated via copy_context) already covers this — but when TTM is
    # called standalone, this scope is essential.
    with engine_cache_scope():
        # Iterate the eligible set (oldest-first; 'ends' = first + last)
        for i in eligible:
            if len(ttm_periods) >= periods:
                break

            # Quarters up to and including position i (oldest-first)
            window = all_quarters[:i + 1]
            latest = window[-1]
            year = latest.get("year")
            qnum = latest.get("quarter")

            if year is None or qnum not in _QUARTER_END_SUFFIX:
                # [v2.2.1.8] review — the malformed-NEWEST twin of the
                # bail below: a `continue` on the newest eligible index
                # would leave an OLDER window wearing the 'latest'
                # label (the one hole in the ends-mode contract).
                if windows == "ends" and i == eligible[-1]:
                    return {"status": "insufficient_data",
                            "error": ("latest TTM quarter malformed "
                                      f"for {company}")}
                continue

            ttm_date = f"{year}-{_QUARTER_END_SUFFIX[qnum]}"

            print(f"[financials] TTM:   {latest.get('period', '?')} (date={ttm_date})...", flush=True, end="")

            try:
                ttm_result = compute_ttm_with_engines(company, ttm_date, window)
                if ttm_result.get("status") == "ok":
                    ttm_periods.append({
                        "period_range": ttm_result.get("period_range", ""),
                        "ttm_date": ttm_date,
                        "quarter": latest.get("period", ""),
                        "metrics": ttm_result.get("metrics", {}),
                        "ratios": ttm_result.get("ratios", {}),
                    })
                    print(" done.", flush=True)
                else:
                    print(" skipped (insufficient).", flush=True)
                    # [v2.2.1.8] the ends-mode honesty twin: a SKIPPED
                    # newest window bails too (same rule as the errored
                    # one — an older window never wears 'latest').
                    if windows == "ends" and i == eligible[-1]:
                        return {"status": "insufficient_data",
                                "error": ("latest TTM window insufficient "
                                          f"for {company}")}
            except Exception as e:
                print(f" error: {e}", flush=True)
                # [v2.2.1.8] ENDS-MODE HONESTY: when the NEWEST window
                # can't compute, an older window must never wear the
                # 'latest' label — bail insufficient (the service's
                # fallback renders the latest ANNUAL statement, honestly
                # labelled) instead of shipping a stale window as new.
                if windows == "ends" and i == eligible[-1]:
                    return {"status": "insufficient_data",
                            "error": ("latest TTM window could not be "
                                      f"computed for {company}")}

    print(f"[financials] TTM: Done! {len(ttm_periods)} TTM periods.", flush=True)

    return {
        "status": "ok",
        "company": company,
        "periods": ttm_periods,
    }
