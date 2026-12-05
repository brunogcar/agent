"""webui/services/historical.py — historical (5A) data service.

[WebUI v1.24] The company page's Histórico tab — "is the company cheap
vs ITS OWN history?". Direct imports from skills/cvm (NOT through the
MCP dispatcher), mirroring webui/services/valuation.py.

The reference: the user-uploaded PETR4_historical_dashboard.html — the
static dashboard emitted by skills/cvm/historical's dashboard mode. That
dashboard had 9 main tabs, each with a Percentil / Gráfico / Tendência /
per-metric-5A subtab row (the Valuation tab alone carried 6 subtabs).
The user's v1.24 ask: combine them, charts side by side, and turn
"Análise de Percentis (5A)" into a colored-indicator heatmap that IS
the Visão Geral. This service reshapes the SAME data into 4 subtabs:

  - overview()       → 6 KPI cards + "Heatmap de Valoração — Indicadores
                       Coloridos" (all metrics, direction-aware green/
                       amber/red cells) + the Tendência table (Atual vs
                       médias 1A/3A/5A, ALL metrics, COLLAPSED — the
                       v1.23 matrix-first convention: the colored read
                       on top, the raw ledger behind a click)
  - valuation()      → P/L | P/VPA | EV/EBITDA | Div Yield 5A charts
                       (side by side, each with the 5A mín–máx band +
                       mediana) + the Tendência table for those 4
  - profitability()  → ROE | ROIC | Marg. Bruta | Marg. Líquida |
                       Cresc. Receita | Cresc. Lucro charts + Tendência
  - leverage()       → Dívida/PL | Dív. Líq./EBITDA | Cobertura Juros |
                       COE | Beta charts + Tendência + the Avançado
                       point-in-time table (WACC, DuPont, Altman Z)

Direction-aware coloring — the static dashboard's percentile section
said "cheap" for ANY metric below its 25th percentile, which reads
right for P/L but wrong for Div Yield (high = good) and nonsensical
for ROE. Every metric here carries a direction: 'low' (lower ratio is
favorable — P/L, P/VPA, EV/EBITDA, leverage, beta, COE) or 'high'
(higher is favorable — yields, returns, margins, coverage, turnover,
growth). Valuation metrics keep the Barata/Cara language; the rest read
Abaixo/Na/Acima da faixa with the color encoding favorability.

Performance — the static dashboard mode re-fetched everything per run
(~400s pre-optimization). Here ONE build inside a single
engine_cache_scope collects summary + quartiles + monthly-downsampled
series for all 17 metrics (~2.5s against real synced data — each engine
is queried once, the metric history_fn calls hit the shared cache), and
the result is memoized per ticker (10 min TTL) so the 4 subtabs slice
from the same payload. Series are month-end downsampled (61 points for
5Y, not ~1300 dailies) — the x axis renders "jul/2026" ticks.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

# TTL for the per-ticker metric cache (seconds). Long enough that the 4
# subtabs + a refresh cycle share one build; short enough that a sync
# shows up on the next visit.
_HIST_TTL = 600.0

# (metric name, PT-BR label, unit, category, direction)
#   unit      — 'ratio' (raw number) | 'pct' (fraction, ×100 to display)
#   direction — 'low' (lower is favorable) | 'high' (higher is favorable)
# Mirrors skills/cvm/historical/modes/dashboard.py's _METRIC_DEFS +
# the favorability direction the static dashboard's language lacked.
# [v1.28.10] The one addition the static doesn't carry: ROA right after
# ROIC (the registry computes it — earnings ÷ total_assets — it just
# never joined the dashboard's roster).
_METRIC_DEFS: list[tuple[str, str, str, str, str]] = [
    ("lpa", "P/L", "ratio", "valuation", "low"),
    ("vpa", "P/VPA", "ratio", "valuation", "low"),
    ("ev_ebitda", "EV/EBITDA", "ratio", "valuation", "low"),
    ("roe", "ROE", "pct", "profitability", "high"),
    ("roic", "ROIC", "pct", "profitability", "high"),
    # [v1.28.10] ROA joins right after ROIC — the user's ask ("add ROA
    # after ROIC" on the heatmap + the profitability subtab): the SAME
    # earnings/total_assets ratio the registry computes (Lucro Líquido ÷
    # Ativo Total), same high-is-favorable direction as ROE/ROIC.
    ("roa", "ROA", "pct", "profitability", "high"),
    ("dpa", "Dividend Yield", "pct", "profitability", "high"),
    ("gross_margin", "Marg. Bruta", "pct", "profitability", "high"),
    ("net_margin", "Marg. Líquida", "pct", "profitability", "high"),
    ("debt_equity", "Dívida/PL", "ratio", "leverage", "low"),
    ("net_debt_ebitda", "Dív. Líq./EBITDA", "ratio", "leverage", "low"),
    ("interest_coverage", "Cobertura Juros", "ratio", "leverage", "high"),
    ("asset_turnover", "Giro Ativo", "ratio", "efficiency", "high"),
    ("inventory_turnover", "Giro Estoque", "ratio", "efficiency", "high"),
    ("revenue_growth_3m", "Cresc. Receita", "pct", "growth", "high"),
    ("net_income_growth_3m", "Cresc. Lucro", "pct", "growth", "high"),
    ("coe", "COE (CAPM)", "pct", "market", "low"),
    ("beta", "Beta (5A)", "ratio", "market", "low"),
]
_METRICS_BY_NAME = {m[0]: m for m in _METRIC_DEFS}

# Category → display label (the heatmap/trend groupings read in order).
_CATEGORY_LABELS = {
    "valuation": "Valuation",
    "profitability": "Rentabilidade",
    "leverage": "Alavancagem",
    "efficiency": "Eficiência",
    "growth": "Crescimento",
    "market": "Risco de Mercado",
}

# Overview KPI cards — the 6 headline multiples/returns (label, metric).
_KPI_METRICS = [
    ("lpa", "P/L"), ("vpa", "P/VPA"), ("ev_ebitda", "EV/EBITDA"),
    ("dpa", "Dividend Yield"), ("roe", "ROE"), ("roic", "ROIC"),
]

# Chart rosters per subtab (metric names, in display order). DY pairs
# with the valuation charts — it IS a price ratio; ROE/margens/cresc.
# carry the profitability family; the leverage subtab absorbs the
# static's "Risco de Mercado" (COE + beta).
_VALUATION_CHARTS = ["lpa", "vpa", "ev_ebitda", "dpa"]
# [v1.28.10] ROA joins after ROIC — its own 5A band chart + the trend
# table row (the user's ask: "add ROA to this subtab as well — add
# chart and add to the table").
_PROFIT_CHARTS = ["roe", "roic", "roa", "gross_margin", "net_margin",
                  "revenue_growth_3m", "net_income_growth_3m"]
_LEVERAGE_CHARTS = ["debt_equity", "net_debt_ebitda",
                    "interest_coverage", "coe", "beta"]

# Heatmap cell colors (bg, fg) — same rgba palette the valuation
# heatmap (skills/cvm/valuation/report/overview.py) established.
_GOOD = ("rgba(34,197,94,0.18)", "#16a34a")   # favorable position
_BAD = ("rgba(220,38,38,0.18)", "#dc2626")    # unfavorable
_NEUTRAL = ("rgba(245,158,11,0.16)", "#d97706")  # faixa média

# [WebUI v2.0.4] The user's ask: "apply color schemes to tables on those
# pages Atual column" — the Tendência tables' Atual cell wears the same
# ladder every other view wears, routed per metric. The heatmap keeps its
# own verdict coloring (the 2.0.1 rule: a heatmap's coloring IS its
# scheme).
# [WebUI v2.0.5] The leftover-family note retired: Dívida/PL · Cobertura
# Juros · Giro Ativo/Estoque · COE · Beta all gained ladders (skills/
# _colors/leverage.py + efficiency.py — the fundamentos round's
# families), so no Tendência metric renders chip-less anymore (COE and
# Beta included — the "Risco de Mercado" rows, the last plain ones).
#
# metric name → its ladder, with the value the ladder reads:
#   lpa            → P/L raw ratio (the metric's ratio_key is 'pe')
#   vpa           → P/VPA raw ratio
#   ev_ebitda     → raw ratio
#   dpa           → the DY FRACTION (the metric's current is 'dy')
#   roe/roic/roa  → fractions
#   gross/net_margin → fractions
#   net_debt_ebitda → raw ratio
#   revenue/net_income_growth_3m → fractions (the growth ladder)
#   debt_equity   → raw ratio (the leverage family)
#   interest_coverage → raw ratio (the leverage family)
#   asset_turnover/inventory_turnover → raw ratios (the efficiency family)
#   coe           → fraction (the leverage family — designed bands)
#   beta          → raw ratio (the leverage family — designed bands)
def _atual_chip(name: str, cur) -> dict | None:
    """Chip dict for a Tendência Atual cell (None when no family)."""
    if cur is None:
        return None
    try:
        v = float(cur)
        if v != v:  # NaN guard
            return None
        if name in ("lpa", "vpa", "ev_ebitda", "dpa", "net_debt_ebitda",
                    "roe", "roic", "roa", "gross_margin", "net_margin",
                    "revenue_growth_3m", "net_income_growth_3m"):
            from skills._colors.multiples import (multiples_chip as _mc,
                                                   growth_chip as _gc)
            from skills._colors.divyield import divyield_range_color as _dy
            from skills._colors.profitability import profitability_range_color as _pr
            from skills._colors.margins import margins_range_color as _mg
            if name == "lpa":
                c = _mc("p_l", v)
            elif name == "vpa":
                c = _mc("p_vpa", v)
            elif name in ("ev_ebitda", "net_debt_ebitda"):
                c = _mc(name, v)
            elif name == "dpa":
                c = _dy(v)
            elif name in ("roe", "roic", "roa"):
                c = _pr(v)
            elif name in ("gross_margin", "net_margin"):
                c = _mg(v)
            else:  # the growth keys (the margins ladder via growth_chip)
                c = _gc(name, v)
        elif name in ("debt_equity", "interest_coverage", "coe", "beta",
                      "asset_turnover", "inventory_turnover"):
            # [WebUI v2.0.5] the leverage + efficiency families (the
            # fundamentos round — every leftover metric joined a family)
            from skills._colors.leverage import leverage_chip as _lc
            from skills._colors.efficiency import efficiency_chip as _ec
            c = _lc(name, v) or _ec(name, v)
        else:
            return None
        if c and c.get("bg"):
            return {"bg": c["bg"], "color": c["color"],
                    "range": c["range"]}
        return None
    except Exception:
        return None


# [v2.1.6] mistral 5 — the build's silent excepts go to STDERR now (the
# _safe_call/_registry convention this round adopted for the rest of the
# walk): a swallowed series/quartile failure used to leave a metric's
# row empty with no trace of WHY.
def _log_build_err(ticker: str, metric: str, e: BaseException) -> None:
    import sys
    print(f"[webui] historical build {ticker}/{metric}: {type(e).__name__}: {e}",
          file=sys.stderr)


class HistoricalService:
    """The Histórico tab's 4 subtab payloads (one lazy endpoint each)."""

    def __init__(self) -> None:
        # ticker → (monotonic_time, {metric → payload}) — ONE build feeds
        # every subtab (the PriceService OHLCV-cache pattern).
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        # ticker → (monotonic_time, advanced rows) — WACC/DuPont/Altman
        # (computed once per TTL window, only the leverage subtab asks).
        self._adv_cache: dict[str, tuple[float, list[list[Any]]]] = {}

    # ── [WebUI v2.0.3] the persistent payload cache (the every-visit ──
    # rebuild fix — the user's report: "i still feel its slower than
    # before, specially historical, it takes time to load everytime
    # same company"). The valuation/financials tabs ride webui_payloads
    # (skills/cvm/valuation/valuation.py's _cached_payload pattern — the
    # composite DFP+ITR × COTAHIST fingerprint): a repeat visit is ONE
    # SQLite row read, cold start included. Historical only had the
    # 10-min IN-MEMORY cache — every restart and every >10-min gap
    # re-ran the ~17-metric engine walk the valuation tabs skip. Now
    # each subtab payload rides the SAME persistent store: namespace
    # "historical_<sub>_v1", fingerprint = the same composite (a new
    # demonstração or cotação rebuilds automatically; series are
    # month-downsampled, so each payload is small). The in-memory layer
    # stays as the hot path on top.

    @staticmethod
    def _fingerprint(tk: str) -> str | None:
        """Composite DFP+ITR × COTAHIST fingerprint (None → skip cache)."""
        try:
            from data_sources import _cache as _dc
            return _dc.webui_fingerprint(tk)
        except Exception:
            return None

    @staticmethod
    def _cache_note(cached_at: str | None) -> str | None:
        """PT-BR provenance line for a cache hit (None when not a hit)."""
        if not cached_at:
            return None
        ts = str(cached_at)
        try:
            from datetime import datetime as _dt
            ts = _dt.fromisoformat(ts).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
        return (f"Pré-calculado em {ts} — as séries 5A só mudam com novas "
                "demonstrações (DFP/ITR) ou cotações; recalculam "
                "automaticamente após a sincronização.")

    def _cached_payload(self, namespace: str, ticker: str, build) -> dict[str, Any]:
        """webui_payloads read-through for one subtab payload.

        Hit → the stored JSON + the ⚡ cache_note; miss → build() and
        store (only when the build carries no _error — errors are never
        cached, so a transient failure always retries).
        """
        tk = (ticker or "").upper()
        fp = self._fingerprint(tk)
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(namespace, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(cached.pop("_cached_at", None))
                if note:
                    cached["cache_note"] = note
                return cached
        result = build()
        if fp and isinstance(result, dict) and "_error" not in result:
            try:
                from data_sources import _cache as _dc
                _dc.set_webui_payload(namespace, tk, fp, result)
            except Exception:
                pass
        return result

    # ── the shared build ────────────────────────────────────────────────

    # [v2.1.6] deepseek 1 — THE SIGNED DISTRIBUTIONS. The engines null
    # loss periods (roe_at: earnings <= 0 → None), and both the
    # percentile and the quartiles filter > 0 — so a company with four
    # loss years and one profitable one showed a 5A distribution of
    # ONE observation ("Mín 5A" = the only profitable year, percentile
    # 100, green) on a company that lost money 4 of 5 years. The sign
    # of the NUMERATOR is preserved when the DENOMINATOR is valid
    # (revenue/PL/total assets); the > 0 gate stays only where the
    # ratio is genuinely meaningless (multiples: P/L, P/VPA, EV/EBITDA,
    # DY). The rows' own components (ttm_earnings/pl, ttm_rev, …) feed
    # the recompute — no new engine call.
    _SIGNED_METRICS = ("roe", "roic", "roa", "net_margin", "gross_margin")

    @classmethod
    def _signed_ratio(cls, name: str, row: dict) -> float | None:
        """The SIGN-CARRYING ratio for one history row, from the row's
        own components (None when the denominator is invalid — a
        negative-PL or zero-revenue period keeps its gap)."""
        num = den = None
        if name == "roe":
            num, den = row.get("ttm_earnings"), row.get("pl")
        elif name == "roa":
            num, den = row.get("ttm_earnings"), row.get("total_assets")
        elif name == "net_margin":
            num, den = row.get("ttm_earnings"), row.get("ttm_rev")
        elif name == "gross_margin":
            num, den = row.get("ttm_gp"), row.get("ttm_rev")
        elif name == "roic":
            ebit, tax, ebt = (row.get("ttm_ebit"), row.get("ttm_tax"),
                              row.get("ttm_ebt"))
            pl, debt, cash = (row.get("pl"), row.get("debt"),
                              row.get("cash"))
            if None in (ebit, tax, ebt, pl, debt, cash):
                return None
            # the engine's own formula (effective_tax_rate_at clamps
            # to [0, 0.50]; EBT <= 0 reads rate 0.0)
            rate = (min(max(tax / ebt, 0.0), 0.50) if ebt > 0 else 0.0)
            num = ebit * (1.0 - rate)
            den = pl + debt - cash
        if num is None or den is None or den <= 0:
            return None
        return num / den

    @classmethod
    def _signed_series(cls, name: str,
                       series: list[dict]) -> list[dict]:
        """The series with the ratio recomputed SIGNED from components.

        Returns the original series when the metric keeps its > 0 gate
        (multiples) or the components aren't there (nothing changes).
        Rows whose ratio the engine nulled but whose components carry a
        sign get the signed value back — the loss years rejoin the
        distribution.
        """
        if name not in cls._SIGNED_METRICS:
            return series
        out: list[dict] = []
        for row in series:
            r = dict(row)
            v = cls._signed_ratio(name, r)
            if v is not None:
                r[name] = v
            out.append(r)
        return out

    @staticmethod
    def _corp_break(monthly: list[tuple[str, float | None]]) -> bool:
        """[v2.1.6] minimax P1 — the corporate-action jump guard. A
        desdobramento/inplit inside the window makes the UNADJUSTED
        ratio series step by ~the split factor (price steps, the FRE
        share count steps only at the next filing — up to a year
        later), and the percentile paints the artifact green ("Barata
        vs histórico" after an inplit). Until a split-adjusted series
        exists, a persisted >2× (or <0.5×) step between adjacent
        month-end values refuses the verdict — an honest gap beats a
        plausible wrong color.
        """
        vals = [v for _d, v in monthly if v is not None and abs(v) > 1e-9]
        for a, b in zip(vals, vals[1:]):
            aa, bb = abs(a), abs(b)
            if aa < 1e-6 or bb < 1e-6:
                continue
            if (b > 2.0 * a) or (b < 0.5 * a):
                return True
        return False

    def _build(self, ticker: str) -> dict[str, Any]:
        """All metrics' summary + quartiles + monthly series, cached.

        [v2.1.6] deepseek 4 — ONE series per metric: the old build ran
        summary() (which fetched the history internally) and then
        refetched the SAME series for the quartiles — every metric's
        history walk ran twice per build. The walk now fetches once and
        feeds compute_summary + compute_quartiles (the extracted pure
        helpers) the same rows.
        """
        hit = self._cache.get(ticker)
        if hit and (time.monotonic() - hit[0]) < _HIST_TTL:
            return hit[1]

        from skills._base import engine_cache_scope
        from skills.cvm.historical.helpers import _months_ago
        from skills.cvm.historical.modes.summary import compute_summary
        from skills.cvm.historical.report import compute_quartiles
        from skills.cvm.calculations._registry import resolve_metric

        data: dict[str, Any] = {}
        date_from = _months_ago(60)
        date_to = datetime.now().strftime("%Y-%m-%d")
        with engine_cache_scope():
            for name, _label, _unit, _cat, _dirn in _METRIC_DEFS:
                entry: dict[str, Any] = {"summary": None,
                                         "quartiles": None,
                                         "series": None}
                try:
                    spec = resolve_metric(name)
                    series = spec.history_fn(
                        ticker, date_from, date_to) or []
                except Exception as e:
                    series = []
                    _log_build_err(ticker, name, e)
                entry["series"] = series
                if series:
                    # [v2.1.6] the signed transform first (deepseek 1) —
                    # the distribution reads the sign-carrying rows.
                    signed = (self._signed_series(name, series)
                              if name in self._SIGNED_METRICS else series)
                    allow_neg = name in self._SIGNED_METRICS or getattr(
                        spec, "allow_negative", False)
                    try:
                        s = compute_summary(signed, spec,
                                            date_from, date_to,
                                            allow_negative=allow_neg)
                        entry["summary"] = s
                    except Exception as e:
                        _log_build_err(ticker, name, e)
                    try:
                        entry["quartiles"] = compute_quartiles(
                            signed, spec.ratio_key,
                            allow_negative=allow_neg)
                    except Exception as e:
                        _log_build_err(ticker, name, e)
                    # [v2.1.6] minimax P1 — the corp-action jump guard
                    # reads the month-end series (the chart's own
                    # resolution — a single-day artifact doesn't trip).
                    try:
                        entry["corp_break"] = self._corp_break(
                            self._month_end(signed, spec.ratio_key))
                    except Exception:
                        entry["corp_break"] = False
                data[name] = entry
        self._cache[ticker] = (time.monotonic(), data)
        return data

    # ── formatting / coloring helpers ───────────────────────────────────

    @staticmethod
    def _fmt(v: Any, spec: str) -> str:
        """apply_fmt wrapper that never raises ("—" on None/garbage)."""
        if v is None:
            return "—"
        try:
            from webui.ports import apply_fmt
            return apply_fmt(v, spec)
        except Exception:
            return str(v)

    @staticmethod
    def _pp(v: float | None) -> str:
        """Signed percent, pt-BR comma, ASCII sign — the _pp convention
        (poupança v1.23) so the client's valNumHtml colors it."""
        if v is None:
            return "—"
        s = f"{v * 100:+.2f}".replace(".", ",")
        return s + "%"

    @classmethod
    def _verdict(cls, direction: str, percentile: float | None,
                 is_valuation: bool) -> tuple[str, tuple[str, str]]:
        """Percentile + direction → (label, (bg, fg)) for the heatmap.

        Valuation metrics keep the dashboard's Barata/Cara language;
        every other family reads Abaixo/Na/Acima da faixa. The COLOR
        always encodes favorability (green = the current position is
        the good side of the 5A distribution).
        """
        if percentile is None:
            return "—", ("", "")
        if direction == "low":
            # Lower ratio is favorable → LOW percentile is good.
            if percentile <= 25:
                label = ("Barata vs histórico" if is_valuation
                         else "Abaixo da faixa")
                return label, _GOOD
            if percentile >= 75:
                label = ("Cara vs histórico" if is_valuation
                         else "Acima da faixa")
                return label, _BAD
        else:
            # Higher is favorable → HIGH percentile is good.
            if percentile >= 75:
                return ("Acima da faixa", _GOOD)
            if percentile <= 25:
                return ("Abaixo da faixa", _BAD)
        return "Na faixa", _NEUTRAL

    @staticmethod
    def _month_end(series: list[dict], ratio_key: str) -> list[tuple[str, float | None]]:
        """Downsample a daily series to month-end points (YYYY-MM key →
        the LAST observation of that month). ~61 points for 5Y.

        [v2.1.6] deepseek 3 — a month whose last row carries an INVALID
        ratio (a loss quarter's pe=None) now KEEPS its slot with a None
        value: the category axis preserves the calendar and Chart.js
        (spanGaps false by default) BREAKS the line across the gap —
        the old code dropped the month entirely and drew a continuous
        line straight through the earnings collapse the chart exists
        to show. The min/max band still reads the valid values only.
        """
        last: dict[str, tuple[str, float | None]] = {}
        for s in series or []:
            d = s.get("date", "")
            if not d:
                continue
            last[d[:7]] = (d, s.get(ratio_key))
        return [last[m] for m in sorted(last)]

    def _current_of(self, name: str, entry: dict) -> tuple[Any, Any]:
        """(current ratio value, spec) — (None, None) when unavailable."""
        s = entry.get("summary") or {}
        if s.get("status") != "ok":
            return None, None
        try:
            from skills.cvm.calculations._registry import resolve_metric
            spec = resolve_metric(name)
        except Exception:
            return None, None
        cur = (s.get("current") or {}).get(spec.ratio_key)
        return cur, spec

    # ── shared section builders ─────────────────────────────────────────

    def _heatmap_section(self, data: dict[str, Any]) -> dict[str, Any]:
        """'Heatmap de Valoração — Indicadores Coloridos'.

        One row per metric: Atual (colored by verdict), the 5A
        quartiles, the Percentil (colored) and the Leitura (colored).
        Percent-scaled for 'pct' metrics; the metric label carries the
        shared formula tooltip on the Atual cell.
        """
        from skills.cvm._shared_report.tooltips import get_tooltip as _gt

        columns = ["Métrica", "Atual", "Mín 5A", "25º", "Mediana 5A",
                   "75º", "Máx 5A", "Percentil", "Leitura"]
        rows: list[list[Any]] = []
        for name, label, unit, cat, direction in _METRIC_DEFS:
            entry = data.get(name) or {}
            cur, _spec = self._current_of(name, entry)
            q = entry.get("quartiles") or {}
            s = entry.get("summary") or {}
            pct = s.get("percentile") if isinstance(s, dict) else None
            spec_fmt = "pct" if unit == "pct" else "num"

            is_val = cat == "valuation"
            verdict, (bg, fg) = self._verdict(direction, pct, is_val)

            # [v2.1.6] deepseek 2 — THE MINIMUM-N GUARD. `data_points`
            # ships in every summary and the heatmap dropped it: a
            # two-quarter IPO read a confident green "Barata vs
            # histórico" on N=2. Below 8 observations the verdict
            # reads "— amostra insuficiente" in the neutral color (the
            # percentile still shows — the count tooltip discloses the
            # base).
            n_obs = (s.get("data_points")
                     if isinstance(s, dict) else None) or 0
            if pct is not None and n_obs < 8:
                verdict = f"— amostra insuficiente ({n_obs})"
                bg, fg = "", ""

            # [v2.1.6] minimax P1 — THE CORPORATE-ACTION GUARD. A
            # persisted >2× step inside the window means a
            # desdobramento/inplit the unadjusted series can't survive:
            # the percentile paints the artifact ("Barata" after an
            # inplit, 10× off), so the verdict refuses to read. The
            # honest gap beats a plausible wrong color.
            if entry.get("corp_break"):
                verdict = "— evento na série"
                bg, fg = "", ""

            # NOTE: no pre-scaling — apply_fmt's "pct" spec multiplies
            # by 100 itself (0.2294 → "22,94%"). Pre-scaling would give
            # 2294,00% (the double-multiplication bug the historical
            # report.py's ratio-grid once had).
            def _num(v: Any) -> str:
                return "—" if v is None else self._fmt(v, spec_fmt)

            # [v2.0.10] value_num + spec ride EVERY numeric cell (the
            # external review's minimax 2: the "Histórico 5A" xlsx sheet
            # used to ship every number as TEXT — "22,94" sorted after
            # "8,10" and nothing could be summed/charted; the page's
            # cells stay the formatted strings, the export writes the
            # numbers). The {text, value_num, spec} cell shape rides the
            # heatmap vocabulary like the table's price/pill cells.
            def _nnum(v: Any) -> Any:
                if v is None:
                    return {"text": "—"}
                return {"text": self._fmt(v, spec_fmt),
                        "value_num": float(v), "spec": spec_fmt}

            # [v2.1.6] deepseek/openai — the Atual cell's date tooltip:
            # the current block's own reference date (a P/L from a stale
            # ITR now says WHICH date it reads — "P/L de dd/mm/aaaa" —
            # instead of silently looking current), plus the sample
            # count on the Percentil cell (the base behind the number:
            # 60 monthly observations ≠ 1.250 dailies).
            _cur_date = ((s.get("current") or {}).get("date")
                         if isinstance(s, dict) else None) or ""
            _cur_tip = _gt(name)
            if _cur_date:
                try:
                    _cur_tip += (f"\nLeitura de "
                                 f"{_cur_date[8:10]}/{_cur_date[5:7]}/"
                                 f"{_cur_date[:4]}")
                except Exception:
                    pass
            if entry.get("corp_break"):
                _cur_tip += ("\n⚠ Série com evento corporativo no meio "
                             "da janela (desdobramento/inplit?) — os "
                             "percentis leem a série NÃO ajustada.")

            pct_txt = ("—" if pct is None
                       else f"{pct:.1f}".replace(".", ",") + "º")
            rows.append([
                # Metric label — the shared formula tooltip (the table
                # branch's {text, tooltip} col-0 shape, honored by the
                # heatmap renderer since v1.24).
                {"text": label, "tooltip": _gt(name)},
                {**_nnum(cur), "bg": bg, "color": fg,
                 "tooltip": _cur_tip or None},
                _nnum(q.get("min")), _nnum(q.get("p25")),
                _nnum(q.get("median")), _nnum(q.get("p75")),
                _nnum(q.get("max")),
                {"text": pct_txt, "bg": bg, "color": fg,
                 "tooltip": "Posição do valor atual na distribuição "
                            "dos últimos 5 anos (0º = mín, 100º = máx; "
                            f"{n_obs} observações na janela)."},
                {"text": verdict, "bg": bg, "color": fg},
            ])
        return {
            "type": "heatmap",
            "title": "Heatmap de Valoração — Indicadores Coloridos",
            "description": ("Posição de cada indicador na própria "
                            "história (5 anos). Verde = lado favorável "
                            "da faixa histórica · vermelho = lado "
                            "desfavorável · âmbar = faixa média. "
                            "Percentis de P/L, P/VPA e EV/EBITDA leem "
                            "direto (baixo = barata); yield, retornos, "
                            "margens e cobertura invertem (alto = "
                            "favorável). ROE/ROIC/ROA e margens contam "
                            "os anos de PREJUÍZO na distribuição (a "
                            "linha negativa é o dado, não ruído)."),
            "columns": columns,
            "rows": rows,
        }

    def _trend_section(self, data: dict[str, Any],
                       metric_names: list[str] | None = None,
                       collapsed: bool = False) -> dict[str, Any]:
        """'Tendência — Atual vs Médias (1A/3A/5A)'.

        The static dashboard's Tendência + Ratio Grid tables combined
        (both showed Atual vs 1A/3A/5A — the grid without Δ, the trend
        with). Δ = (atual − média) / média, signed pt-BR percent.
        """
        from skills.cvm._shared_report.tooltips import get_tooltip as _gt

        defs = _METRIC_DEFS if metric_names is None else [
            _METRICS_BY_NAME[n] for n in metric_names
            if n in _METRICS_BY_NAME]
        columns = ["Métrica", "Atual", "Média 1A", "Δ 1A", "Média 3A",
                   "Δ 3A", "Média 5A", "Δ 5A"]
        rows: list[list[Any]] = []

        def _chg(cur: Any, avg: Any) -> str:
            if cur is None or avg is None or avg == 0:
                return "—"
            return self._pp((cur - avg) / avg)

        for name, label, unit, _cat, _dirn in defs:
            entry = data.get(name) or {}
            cur, _spec = self._current_of(name, entry)
            s = entry.get("summary") or {}
            avgs = (s.get("averages") or {}) if isinstance(s, dict) else {}
            spec_fmt = "pct" if unit == "pct" else "num"
            # [WebUI v2.0.4] The Atual cell wears its ladder chip (the
            # same scheme every other view wears — the user's ask);
            # metrics without a family keep the plain formatted string.
            atual_txt = self._fmt(cur, spec_fmt)
            chip = _atual_chip(name, cur)
            atual_cell: Any = ({"text": atual_txt, "chip": chip}
                               if chip else atual_txt)
            rows.append([
                {"text": label, "tooltip": _gt(name)},
                atual_cell,
                self._fmt(avgs.get("1y"), spec_fmt),
                _chg(cur, avgs.get("1y")),
                self._fmt(avgs.get("3y"), spec_fmt),
                _chg(cur, avgs.get("3y")),
                self._fmt(avgs.get("5y"), spec_fmt),
                _chg(cur, avgs.get("5y")),
            ])
        out: dict[str, Any] = {
            "title": "Tendência — Atual vs Médias (1A/3A/5A)",
            "description": "Δ = (atual − média) / média, na janela de 5 anos.",
            "type": "table",
            "columns": columns,
            "rows": rows,
            "note": self._freshness_note(),
        }
        if collapsed:
            out["collapsed"] = True  # the v1.23 auto-collapsed convention
        return out

    @staticmethod
    def _freshness_note() -> str:
        """'DFP: … · ITR: … · COTAHIST: …' (best-effort, '' on failure)."""
        try:
            from skills._freshness import (get_freshness,
                                           get_last_synced_period)
            fresh = get_freshness()
            last = get_last_synced_period()
            return ("Fontes — DFP: {0} (até {1}) · ITR: {2} (até {3}) · "
                    "COTAHIST: {4}").format(
                (fresh.get("dfp") or "")[:10] or "—",
                last.get("dfp") or "—",
                (fresh.get("itr") or "")[:10] or "—",
                last.get("itr") or "—",
                (fresh.get("cotahist") or "")[:10] or "—")
        except Exception:
            return ""

    def _band_chart(self, name: str, entry: dict) -> dict[str, Any] | None:
        """One metric's 5A line chart: monthly series + the 5A mín–máx
        band + the mediana line. None when there is no series.

        Datasets: [faixa_mín (fill '+1' → the máx line, hidden from the
        legend), faixa_máx (hidden), mediana (dashed amber), the metric
        (teal)]. `hideLegend` is honored by renderValChart (v1.24) — the
        two band datasets collapse into ONE legend entry.
        """
        label = _METRICS_BY_NAME[name][1]
        unit = _METRICS_BY_NAME[name][2]
        _spec = None
        try:
            from skills.cvm.calculations._registry import resolve_metric
            _spec = resolve_metric(name)
        except Exception:
            return None
        if _spec is None:
            return None
        monthly = self._month_end(entry.get("series") or [],
                                  _spec.ratio_key)
        if len(monthly) < 2:
            return None
        sc = 100.0 if unit == "pct" else 1.0
        labels = [d[:7] for d, _v in monthly]  # YYYY-MM → fmtMonth axis
        # [v2.1.6] deepseek 3 — months with an invalid ratio keep their
        # slot as null: Chart.js (spanGaps false by default) BREAKS the
        # line across the gap instead of connecting through a loss
        # quarter. The description below discloses it.
        vals = [round(v * sc, 4) if v is not None else None
                for _d, v in monthly]

        datasets: list[dict[str, Any]] = []
        q = entry.get("quartiles") or {}
        if q.get("min") is not None and q.get("max") is not None:
            qmin = round(q["min"] * sc, 4)
            qmax = round(q["max"] * sc, 4)
            datasets.append({
                "label": "Faixa 5A (mín–máx)", "data": [qmin] * len(labels),
                "backgroundColor": "rgba(13,148,136,0.10)",
                "borderColor": "rgba(13,148,136,0.18)", "borderWidth": 0,
                "pointRadius": 0, "fill": "+1", "hideLegend": False,
            })
            datasets.append({
                "label": "Faixa máx", "data": [qmax] * len(labels),
                "borderColor": "rgba(13,148,136,0.18)", "borderWidth": 0,
                "pointRadius": 0, "fill": False, "hideLegend": True,
            })
            if q.get("median") is not None:
                datasets.append({
                    "label": "Mediana 5A",
                    "data": [round(q["median"] * sc, 4)] * len(labels),
                    "borderColor": "#f59e0b", "borderDash": [6, 4],
                    "borderWidth": 1.5, "pointRadius": 0, "fill": False,
                })
        datasets.append({
            "label": label, "data": vals, "borderColor": "#0d9488",
            "borderWidth": 2, "pointRadius": 0, "tension": 0.3,
            "fill": False,
        })
        chart_data: dict[str, Any] = {
            "type": "line",
            "data": {"labels": labels, "datasets": datasets},
        }
        if unit == "pct":
            # The series ships ×100 — tooltips get the % suffix (the
            # v1.14 tooltipUnit convention).
            chart_data["options"] = {"tooltipUnit": "%"}
        # [v2.1.6] deepseek 3 — the gap disclosure (a broken line asks
        # "where's the data?"; the note answers).
        _gap = any(v is None for v in vals)
        return {
            "type": "chart", "title": f"{label} — 5A",
            "description": "Mensal. Faixa sombreada = mín–máx dos últimos "
                           "5 anos; linha tracejada = mediana."
                           + (" Meses sem leitura válida ficam em branco "
                              "(a linha quebra — sem dado, não sem "
                              "movimento)." if _gap else ""),
            "chart_data": chart_data,
        }

    def _charts(self, data: dict[str, Any],
                names: list[str]) -> list[dict[str, Any]]:
        """Chart sections for the given metrics (missing series drop
        out gracefully — an empty roster renders 'Sem dados')."""
        out: list[dict[str, Any]] = []
        for n in names:
            sec = self._band_chart(n, data.get(n) or {})
            if sec:
                out.append(sec)
        return out

    # ── subtab 1: Visão Geral ───────────────────────────────────────────

    def overview(self, ticker: str) -> dict[str, Any]:
        """KPI cards + the colored heatmap + the collapsed trend table.

        [WebUI v2.0.3] Payload-cached (webui_payloads — the valuation
        pattern; see _cached_payload): repeat visits and cold starts
        read ONE SQLite row instead of re-running the 17-metric walk.
        [WebUI v2.0.4] Namespace bumped (historical_overview_v1 → _v2):
        the Tendência table's Atual column gained its ladder chips.
        [WebUI v2.0.5] Bumped again (_v2 → _v3): the Tendência rows
        Dívida/PL · Cobertura Juros · Giro Ativo · Giro Estoque · COE ·
        Beta gained the leverage/efficiency family chips (the last
        plain rows).
        """
        return self._cached_payload(
            "historical_overview_v4", ticker,
            lambda: self._build_overview(ticker))

    def _build_overview(self, ticker: str) -> dict[str, Any]:
        """The overview build (KPIs + heatmap + trend table)."""
        tk = ticker.upper()
        try:
            data = self._build(tk)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        from skills.cvm._shared_report.tooltips import get_tooltip as _gt

        kpis: list[dict[str, Any]] = []
        for name, label in _KPI_METRICS:
            entry = data.get(name) or {}
            cur, _spec = self._current_of(name, entry)
            unit = _METRICS_BY_NAME[name][2]
            kpis.append({
                "label": label,
                "value": self._fmt(cur, "pct" if unit == "pct" else "num"),
                "tooltip": _gt(name),
            })

        sections = [self._heatmap_section(data),
                    self._trend_section(data, collapsed=True)]
        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── subtab 2: Valuation 5A ──────────────────────────────────────────

    def valuation(self, ticker: str) -> dict[str, Any]:
        """P/L | P/VPA | EV/EBITDA | Div Yield 5A + the trend subset.

        [WebUI v2.0.3] Payload-cached (webui_payloads — see overview).
        [WebUI v2.0.4] Namespace bumped (historical_valuation_v1 → _v2):
        the Tendência table's Atual column gained its ladder chips.
        """
        return self._cached_payload(
            "historical_valuation_v3", ticker,
            lambda: self._build_valuation(ticker))

    def _build_valuation(self, ticker: str) -> dict[str, Any]:
        """The valuation build (charts + trend table)."""
        tk = ticker.upper()
        try:
            data = self._build(tk)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}
        sections = self._charts(data, _VALUATION_CHARTS)
        if not sections:
            return {"ticker": tk, "_error":
                    "sem séries históricas de valuation "
                    f"para {tk} (sincronize COTAHIST + DFP/ITR/FRE)"}
        sections.append(self._trend_section(data, _VALUATION_CHARTS))
        return {"ticker": tk, "status": "ok", "sections": sections}

    # ── subtab 3: Rentabilidade e Crescimento ───────────────────────────

    def profitability(self, ticker: str) -> dict[str, Any]:
        """ROE | ROIC | ROA | margens | crescimento 5A + the trend subset.

        [v1.28.10] ROA joins right after ROIC — its own band chart + the
        trend table row (the user's ask).
        [WebUI v2.0.3] Payload-cached (webui_payloads — see overview).
        [WebUI v2.0.4] Namespace bumped (historical_profitability_v1 →
        _v2): the Tendência table's Atual column gained its ladder chips.
        """
        return self._cached_payload(
            "historical_profitability_v3", ticker,
            lambda: self._build_profitability(ticker))

    def _build_profitability(self, ticker: str) -> dict[str, Any]:
        """The profitability build (charts + trend table)."""
        tk = ticker.upper()
        try:
            data = self._build(tk)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}
        sections = self._charts(data, _PROFIT_CHARTS)
        if not sections:
            return {"ticker": tk, "_error":
                    "sem séries históricas de rentabilidade para "
                    f"{tk} (sincronize DFP/ITR/FRE)"}
        sections.append(self._trend_section(data, _PROFIT_CHARTS))
        return {"ticker": tk, "status": "ok", "sections": sections}

    # ── subtab 4: Alavancagem e Risco ───────────────────────────────────

    def leverage(self, ticker: str) -> dict[str, Any]:
        """Alavancagem + risco 5A charts + trend + Avançado table.

        [WebUI v2.0.3] Payload-cached (webui_payloads — see overview).
        [WebUI v2.0.4] Namespace bumped (historical_leverage_v1 → _v2):
        the Tendência table's Atual column gained its ladder chips.
        [WebUI v2.0.5] Bumped again (_v2 → _v3): the Tendência rows
        Dívida/PL · Cobertura Juros · COE · Beta gained the leverage
        family chips (the fundamentos round — the leftover-family note
        retired).
        """
        return self._cached_payload(
            "historical_leverage_v4", ticker,
            lambda: self._build_leverage(ticker))

    def _build_leverage(self, ticker: str) -> dict[str, Any]:
        """The leverage build (charts + trend + advanced table)."""
        tk = ticker.upper()
        try:
            data = self._build(tk)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}
        sections = self._charts(data, _LEVERAGE_CHARTS)
        trend = self._trend_section(data, _LEVERAGE_CHARTS)
        if not sections:
            # No series at all — the trend table + advanced still render.
            sections = [trend]
        else:
            sections.append(trend)
        adv = self._advanced_section(tk)
        if adv:
            sections.append(adv)
        if len(sections) == 1 and not (sections[0].get("rows")):
            return {"ticker": tk, "_error":
                    "sem dados de alavancagem/risco para "
                    f"{tk} (sincronize DFP/ITR + COTAHIST)"}
        return {"ticker": tk, "status": "ok", "sections": sections}

    def _advanced_section(self, ticker: str) -> dict[str, Any] | None:
        """WACC / DuPont ROE / Altman Z — point-in-time (today), the
        static dashboard's 'Advanced Valuation' tab. Too expensive to
        run per-date (that's why they have no 5A series), so a single
        reading each, cached per TTL window."""
        hit = self._adv_cache.get(ticker)
        if hit and (time.monotonic() - hit[0]) < _HIST_TTL:
            rows = hit[1]
        else:
            rows: list[list[Any]] = []
            today = datetime.now().strftime("%Y-%m-%d")
            try:
                from skills.cvm.calculations.metrics.wacc import wacc_at
                from skills.cvm.calculations.metrics.dupont import dupont_at
                from skills.cvm.calculations.metrics.altman_z import (
                    altman_z_at)
                try:
                    v = wacc_at(ticker, today)
                    if v is not None:
                        rows.append(["WACC", self._fmt(v, "pct"),
                                     "Custo médio ponderado de capital "
                                     "(CAPM + estrutura de capital)"])
                except Exception:
                    pass
                try:
                    v = dupont_at(ticker, today)
                    if v is not None:
                        rows.append(["DuPont ROE", self._fmt(v, "pct"),
                                     "ROE decomposto (margem × giro × "
                                     "multiplicador)"])
                except Exception:
                    pass
                try:
                    v = altman_z_at(ticker, today)
                    if v is not None:
                        zone = ("Seguro" if v > 2.99
                                else "Cinza" if v > 1.81 else "Risco")
                        rows.append(["Altman Z-Score", f"{v:.2f} ({zone})",
                                     "Risco de falência: >2,99 seguro · "
                                     "1,81–2,99 cinza · <1,81 risco"])
                except Exception:
                    pass
            except Exception:
                rows = []
            self._adv_cache[ticker] = (time.monotonic(), rows)
        if not rows:
            return None
        return {
            "title": "Avançado (hoje)",
            "description": "Leituras pontuais — sem série histórica "
                           "(o cálculo por data é custoso demais para "
                           "uma série de 5 anos).",
            "type": "table",
            "columns": ["Métrica", "Valor", "Leitura"],
            "rows": rows,
        }
