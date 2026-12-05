"""Mode: summary -- current ratio vs 1Y/3Y/5Y average + min/max/percentile.

Metric-aware: works for any registered metric (lpa, vpa, dpa, roe, roic,
ev_ebitda, etc.). The current block includes both the per-share value and
the ratio (when applicable), plus engine-specific components.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from skills._freshness import add_freshness
from skills.cvm.calculations._registry import resolve_metric, list_metrics
from skills.cvm.historical._registry import register_mode
from skills.cvm.historical.helpers import _months_ago


_ALL_METRIC_NAMES = ", ".join(list_metrics())


@register_mode(
    "summary",
    description=(
        "Current ratio vs 1Y/3Y/5Y average + min/max/percentile. "
        "Metric-aware: includes both per-share value and ratio in the result."
    ),
    include_in_all=True,
    params={
        "company": "str. Ticker. Required.",
        "metric": f"str. Metric name or alias ({_ALL_METRIC_NAMES}). Default: lpa.",
        "months": "int. History window for percentile. Default: 60.",
    },
    examples=[
        'skill(domain="cvm", sub_domain="historical", mode="summary", '
        'params=\'{"company":"PETR4"}\')',
        'skill(domain="cvm", sub_domain="historical", mode="summary", '
        'params=\'{"company":"PETR4","metric":"vpa"}\')',
    ],
)
def summary(company: str = "", metric: str = "lpa", months: int = 60) -> dict:
    """Current ratio vs 1Y/3Y/5Y average + min/max/percentile.

    Metric-aware: works for any registered metric. The current block includes
    both the per-share value and the ratio, plus engine-specific components.

    Args:
        company: Ticker. Required.
        metric: Metric name or alias. Default: lpa.
        months: History window for percentile (always uses max(months, 60)).
    """
    if not company:
        return {"status": "error", "error": "company is required"}

    try:
        spec = resolve_metric(metric)
    except ValueError as e:
        return {"status": "error", "error": str(e)}

    # Get 5Y of history for percentiles (even if months < 60)
    date_from = _months_ago(max(months, 60))
    date_to = datetime.now().strftime("%Y-%m-%d")

    series = spec.history_fn(company, date_from, date_to)

    result = compute_summary(series, spec, date_from, date_to)
    if result.get("status") == "ok":
        result["company"] = company
        return add_freshness(result)
    return result


def compute_summary(series: list[dict], spec, date_from: str = "",
                    date_to: str = "",
                    allow_negative: bool | None = None) -> dict:
    """Pure summary computation over an ALREADY-FETCHED series.

    [v2.1.6] deepseek 4 — the ONE-SERIES refactor: summary() used to
    build its own series internally and the WebUI's HistoricalService
    refetched the SAME series (spec.history_fn again) for the quartiles
    — every metric's history walk ran twice per build. Both consumers
    now share this function: the same series feeds the percentile, the
    averages, the current block AND the quartiles.

    [v2.1.6] deepseek 5 — ONE percentile convention: the old i/n rank
    disagreed with compute_quartiles' nearest-rank-on-(n-1) — a value
    exactly AT the p25 quartile read ≈24,6º in the Percentil cell right
    beside a "25º" column. The nearest-rank on (n-1) convention now
    feeds both; the top-of-history edge keeps reading 100,0.

    ``allow_negative`` (None = the spec's own flag) lets the caller
    feed a SIGN-CARRYING series (the WebUI's signed distributions for
    ROE/margins — see HistoricalService._signed_series).
    """
    if not series:
        return {"status": "not_found", "error": "no series data"}

    # Extract ratio values — percentile based on RATIO
    # [v1.13] allow_negative: growth/beta metrics accept negative values
    # (declining revenue, countercyclical beta). Default (valuation ratios)
    # filters <= 0 because negative P/L etc. are meaningless.
    ratio_key = spec.ratio_key
    if allow_negative is None:
        allow_negative = getattr(spec, "allow_negative", False)
    if allow_negative:
        ratio_values = [s[ratio_key] for s in series
                        if s.get(ratio_key) is not None]
    else:
        ratio_values = [s[ratio_key] for s in series
                        if s.get(ratio_key) is not None and s[ratio_key] > 0]

    if not ratio_values:
        return {"status": "not_found",
                "error": f"No valid {spec.ratio_label} data "
                         f"(possibly negative earnings/equity)"}

    # [v2.1.5] mistral V6 + deepseek V3 — the current block mixed two dates:
    # current_ratio came from the LAST row with a valid ratio, but
    # current_date + the per-share/engine values came from series[-1] —
    # which can be a LATER row whose ratio is invalid (None / <= 0).
    # ALL current-block values now come from the SAME row: the last row
    # with a valid ratio.
    _allow_neg = allow_negative

    def _valid_ratio(s: dict) -> bool:
        v = s.get(ratio_key)
        return v is not None and (_allow_neg or v > 0)

    current_row = next(s for s in reversed(series) if _valid_ratio(s))
    current_ratio = current_row[ratio_key]
    current_date = current_row["date"]

    # Compute averages for different windows (based on ratio)
    # [v1.13] Respect allow_negative for growth/beta metrics
    def _avg(window_days: int) -> float | None:
        cutoff = (datetime.now() - timedelta(days=window_days)).strftime("%Y-%m-%d")
        if _allow_neg:
            vals = [s[ratio_key] for s in series
                    if s.get(ratio_key) is not None and s["date"] >= cutoff]
        else:
            vals = [s[ratio_key] for s in series
                    if s.get(ratio_key) is not None and s[ratio_key] > 0
                    and s["date"] >= cutoff]
        return sum(vals) / len(vals) if vals else None

    avg_1y = _avg(365)
    avg_3y = _avg(365 * 3)
    avg_5y = _avg(365 * 5)

    # Percentile: what % of historical ratio values are below the current
    # ratio. [v2.1.6] ONE convention with compute_quartiles — nearest-rank
    # on (n-1): a value AT the p25 quartile reads 25,0º beside the 25º
    # column, not 24,6º.
    sorted_values = sorted(ratio_values)
    n = len(sorted_values)
    percentile = None
    if current_ratio < sorted_values[-1]:
        for i, v in enumerate(sorted_values):
            if v >= current_ratio:
                percentile = round((i / (n - 1)) * 100, 1) if n > 1 else 50.0
                break
    # [v2.1.5] mistral V6 + deepseek V3 — the top-of-history edges: a
    # current ratio AT/above every historical value IS the top of the
    # range: 100.0.
    if percentile is None or current_ratio >= sorted_values[-1]:
        percentile = 100.0

    min_value = min(ratio_values)
    max_value = max(ratio_values)

    # Interpretation (based on ratio percentile)
    if percentile is not None:
        if percentile <= 25:
            interpretation = "cheap (below 25th percentile of history)"
        elif percentile >= 75:
            interpretation = "expensive (above 75th percentile of history)"
        else:
            interpretation = "fair (between 25th-75th percentile of history)"
    else:
        interpretation = "unknown"

    # Build current block — includes ratio + per-share value (if applicable) + components
    # [v1.14] round(x, 4) NOT round(x, 2) — rounding the fraction to 2 decimals
    # destroys precision after ×100 percentage conversion (0.0269 → 0.03 → "3,00%"
    # instead of "2,69%"). round(x, 4) preserves 2 decimals of percentage precision.
    current_block = {
        "date": current_date,
        spec.ratio_key: round(current_ratio, 4),
    }
    # Add per-share value if this metric has one (None for fundamental ratios)
    # [v2.1.5] — every current-block field reads current_row (see above),
    # not series[-1].
    if spec.per_share_key:
        current_block[spec.per_share_key] = (
            round(current_row.get(spec.per_share_key), 4)
            if current_row.get(spec.per_share_key) is not None else None
        )
    # Add price if the series has it (fundamental metrics may not)
    if "price" in current_row:
        current_block["price"] = current_row["price"]
    # Include engine-specific fields from the series entry
    for key in ("ttm_earnings", "ttm_rev", "pl", "shares", "lpa", "dpa"):
        if key in current_row:
            current_block[key] = current_row[key]

    result = {
        "status": "ok",
        "metric": spec.name,
        "per_share_label": spec.per_share_label,
        "ratio_label": spec.ratio_label,
        "current": current_block,
        "averages": {
            # [v1.14] round(x, 4) + `is not None` check (was `if avg_1y else None`
            # which treated 0.0 as falsy → zero-growth averages showed as "—").
            "1y": round(avg_1y, 4) if avg_1y is not None else None,
            "3y": round(avg_3y, 4) if avg_3y is not None else None,
            "5y": round(avg_5y, 4) if avg_5y is not None else None,
        },
        "range": {
            "min": round(min_value, 4),
            "max": round(max_value, 4),
        },
        "percentile": percentile,
        "interpretation": interpretation,
        "data_points": len(ratio_values),
        "date_range": {"from": date_from, "to": date_to},
    }
    return result
