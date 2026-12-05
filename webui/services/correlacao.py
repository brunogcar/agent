"""webui/services/correlacao.py — Ferramentas / Correlação: assets × macro.

[v2.1.7] The ativos × macro correlation matrix (openai's v2.1.1 pick,
~90% reuse — the user's call this round: "this one, i actually belive
should go to 🧰 Ferramentas"): the picked tickers' MONTHLY returns
correlated against each other and against the macro series the SGS
sync already carries (Selic · CDI · IPCA · IGP-M · USD/BRL · EUR/BRL),
over selectable windows (1A · 2A · 3A · Tudo).

The read answers "what actually moves with what": a FII that reads
+0,7 against Selic (its return RISES when rates rise) is the anomaly
worth seeing — most FIIs read negative.

Method (kept simple and honest):
  - ASSET returns: cotahist's own daily closes → the LAST close of each
    YYYY-MM → month-over-month pct change (the base-100 chart's own
    resampling discipline: month-ends, no interpolation).
  - MACRO series: Selic/CDI read the daily series' monthly MEAN (the
    month's rate level); IPCA/IGP-M read the monthly variation as
    published; USD/BRL + EUR/BRL read the daily PTAX monthly mean →
    MoM pct change (a return, like the assets').
  - Pearson r over the months BOTH series carry (≥ 6 overlapping
    months, else the cell reads "—" — a 2-point correlation is noise).

Payload-cached on the composite fingerprint (tickers + window + the
cotahist/SGS latest dates) — repeat reads are ⚡, the fingerprint only
moves when new data syncs.
"""
from __future__ import annotations

import math
from typing import Any

# The macro columns — every one the SGS catalog carries with a sync
# behind it; a series that never synced simply drops from the matrix.
_MACRO: list[dict[str, Any]] = [
    {"key": "selic", "label": "Selic", "code": 11,
     "kind": "level", "hint": "Média mensal da Selic diária (% a.d.)"},
    {"key": "cdi", "label": "CDI", "code": 12,
     "kind": "level", "hint": "Média mensal do CDI diário (% a.d.)"},
    {"key": "ipca", "label": "IPCA", "code": 433,
     "kind": "var", "hint": "Variação mensal do IPCA (%)"},
    {"key": "igpm", "label": "IGP-M", "code": 189,
     "kind": "var", "hint": "Variação mensal do IGP-M (%)"},
    {"key": "usdbrl", "label": "USD/BRL", "code": 1,
     "kind": "ret", "hint": "PTAX venda — retorno mensal da média"},
    {"key": "eurbrl", "label": "EUR/BRL", "code": 21620,
     "kind": "ret", "hint": "PTAX compra — retorno mensal da média"},
]

_MIN_MONTHS = 6


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    """Pearson r over paired values; None when constant or too short."""
    n = len(xs)
    if n != len(ys) or n < _MIN_MONTHS:
        return None
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    num = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(math.fsum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(math.fsum((y - my) ** 2 for y in ys))
    if dx <= 0 or dy <= 0:
        return None
    return num / (dx * dy)


def _asset_monthly_returns(ticker: str, start: str) -> dict[str, float]:
    """{YYYY-MM: MoM pct return} from cotahist's own daily closes."""
    from data_sources.b3.cotahist.query_engine import query as _q
    rows = []
    res = _q(ticker=ticker, date_from=start, limit=100000)
    if isinstance(res, dict) and res.get("status") == "ok":
        rows = res.get("rows") or res.get("data") or []
    last_close: dict[str, float] = {}
    for r in rows:
        d = str(r.get("refdate") or r.get("date") or "")[:10]
        c = r.get("close") or r.get("avg_price") or r.get("close_price")
        if not d or c is None:
            continue
        try:
            last_close[d[:7]] = float(c)      # ascending dates → last wins
        except (TypeError, ValueError):
            continue
    months = sorted(last_close)
    out: dict[str, float] = {}
    for i in range(1, len(months)):
        prev, cur = last_close[months[i - 1]], last_close[months[i]]
        if prev > 0:
            out[months[i]] = cur / prev - 1.0
    return out


def _macro_monthly(spec: dict[str, Any], start: str) -> dict[str, float]:
    """{YYYY-MM: value} for one macro series, by its kind."""
    from data_sources.bcb.sgs.query_engine import series as _sgs
    try:
        res = _sgs(code=spec["code"], start=start,
                   end="9999-12-31")
    except Exception:
        return {}
    if not isinstance(res, dict) or res.get("status") != "ok":
        return {}
    obs = res.get("observations") or []
    buckets: dict[str, list[float]] = {}
    for o in obs:
        d = str(o.get("ref_date") or "")[:10]
        v = o.get("value")
        if not d or v is None:
            continue
        try:
            buckets.setdefault(d[:7], []).append(float(v))
        except (TypeError, ValueError):
            continue
    means = {m: math.fsum(vs) / len(vs) for m, vs in buckets.items()
             if vs}
    months = sorted(means)
    if spec["kind"] in ("var", "level"):
        # IPCA/IGP-M: the published monthly variation (already one value
        # per month); Selic/CDI: the month's mean rate LEVEL.
        return {m: means[m] for m in months}
    # ret (USD/BRL, EUR/BRL): the MoM pct change of the monthly mean.
    out: dict[str, float] = {}
    for i in range(1, len(months)):
        prev, cur = means[months[i - 1]], means[months[i]]
        if prev > 0:
            out[months[i]] = cur / prev - 1.0
    return out


def _fingerprint(tickers: list[str], window: int) -> str | None:
    """Composite: tickers + window + the sources' latest dates (the
    payload only changes when the underlying data does)."""
    try:
        from data_sources.b3.cotahist.catalog import connect as _cc
        conn = _cc(read_only=True)
        try:
            cot = conn.execute("SELECT MAX(refdate) FROM cotahist"
                               " WHERE market_type = 10").fetchone()
        finally:
            conn.close()
        cot_latest = str((cot and cot[0]) or "")
    except Exception:
        cot_latest = "?"
    parts = [f"t={','.join(sorted(tickers))}", f"w={window}",
             f"cot={cot_latest}"]
    try:
        from data_sources.bcb.sgs.query_engine import last_value as _lv
        for m in _MACRO:
            try:
                # One LIMIT-1 read per series (last_value's own payload —
                # summary() reads the CATALOG, which carries no dates and
                # no per-code key). NOTE: the expression stays on ONE line —
                # f-strings may span lines only on Python 3.12+ (PEP 701);
                # the repo's runtime floor is 3.11.
                last = _lv(m["code"])
                parts.append(f"{m['key']}={last.get('ref_date', '')}")
            except Exception:
                pass
    except Exception:
        pass
    return "|".join(parts)


def correlate(tickers: list[str], window: int = 2) -> dict[str, Any]:
    """The correlation matrix payload (assets × assets+macro, monthly)."""
    tks = [t.strip().upper() for t in tickers if t and t.strip()]
    tks = [t for t in tks if 4 <= len(t) <= 6 and t.isalnum()][:4]
    if len(tks) < 2:
        return {"status": "error",
                "error": "Escolha de 2 a 4 tickers para a correlação."}
    window = int(window) if window in (1, 2, 3, 5) else 2
    years = 99 if window == 5 else window

    from datetime import date as _date, timedelta as _td
    start = (_date.today() - _td(days=int(years * 365) + 45)).isoformat()

    fp = _fingerprint(tks, window)
    if fp:
        try:
            from data_sources import _cache as _dc
            cached = _dc.get_webui_payload("tools_correlacao_v1",
                                           ",".join(tks), fp)
            if cached is not None:
                return cached
        except Exception:
            pass

    series: dict[str, dict[str, float]] = {}
    names: dict[str, str] = {}
    for tk in tks:
        series[tk] = _asset_monthly_returns(tk, start)
    missing = [tk for tk in tks if len(series[tk]) < _MIN_MONTHS]
    for tk in missing:
        series.pop(tk, None)
    for spec in _MACRO:
        vals = _macro_monthly(spec, start)
        if len(vals) >= _MIN_MONTHS:
            series[spec["key"]] = vals
        else:
            series.pop(spec["key"], None)

    if len(series) < 2:
        return {"status": "error",
                "error": "Séries insuficientes — sincronize Cotações "
                         "(cotahist) e as fontes BCB (SGS: Selic, IPCA, "
                         "Câmbio) na página Sincronização."}

    keys = ([t for t in tks if t in series]
            + [m["key"] for m in _MACRO if m["key"] in series])
    labels = {m["key"]: m["label"] for m in _MACRO}
    hints = {m["key"]: m["hint"] for m in _MACRO}

    # The months each series carries (for the N column) + the matrix.
    def months_of(k: str) -> set[str]:
        return set(series.get(k) or {})

    matrix: list[list[dict[str, Any]]] = []
    for rk in keys:
        row: list[dict[str, Any]] = []
        for ck in keys:
            common = sorted(months_of(rk) & months_of(ck))
            r = _pearson([series[rk][m] for m in common],
                         [series[ck][m] for m in common]) \
                if rk != ck else 1.0
            cell: dict[str, Any] = {"text": "—", "r": None,
                                    "n": len(common)}
            if r is not None:
                cell = {"text": f"{r:+.2f}".replace(".", ","),
                        "r": round(r, 3), "n": len(common)}
            row.append(cell)
        matrix.append(row)

    payload: dict[str, Any] = {
        "status": "ok",
        "tickers": [t for t in tks if t in series],
        "keys": keys,
        "labels": {**{t: t for t in tks}, **labels},
        "hints": hints,
        "is_macro": {k: k not in tks for k in keys},
        "months": {k: len(months_of(k)) for k in keys},
        "matrix": matrix,
        "window": window,
        "window_label": "Tudo (5A+)" if window == 5 else f"{window}A",
        "notes": [
            "Pearson r sobre retornos MENSAIS (cotação de fim de mês, "
            "retorno mês a mês; Selic/CDI leem o nível da taxa média do "
            "mês, IPCA/IGP-M a variação publicada, câmbio o retorno da "
            "média mensal). Células com menos de "
            f"{_MIN_MONTHS} meses em comum leem “—”.",
            "Correlação não é causalidade — r alto com Selic num ano de "
            "alta de juros diz o que andou junto, não o porquê.",
        ],
    }
    if fp:
        try:
            from data_sources import _cache as _dc
            _dc.set_webui_payload("tools_correlacao_v1",
                                  ",".join(tks), fp, payload)
        except Exception:
            pass
    return payload
