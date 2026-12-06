"""webui/services/correlacao.py — Ferramentas / Correlação: assets × macro.

[v2.1.7] The ativos × macro correlation matrix (openai's v2.1.1 pick,
~90% reuse — the user's call this round: "this one, i actually belive
should go to 🧰 Ferramentas"): the picked tickers' MONTHLY returns
correlated against each other and against the macro series the SGS
sync already carries (Selic · CDI · IPCA · IGP-M · USD/BRL · EUR/BRL),
over selectable windows (1A · 2A · 3A · 5A).

[v2.1.8] THE CORRECTNESS PASS — deepseek, mistral, claude and openai
all reviewed the v2.1.7 build and four findings landed together (every
reviewer's own top-3 list carried at least one of them):

  1. THE MONTH-END CLOSE was the month's FIRST close (mistral 1,
     deepseek 2, openai 1.1, confirmed against the query engine): the
     cotahist query returns ``ORDER BY refdate DESC`` and the old
     ``last_close[d] = c`` overwrite kept the LAST ROW READ — under a
     DESC stream that is the month's FIRST trading day. Every monthly
     return anchored ~3 weeks early. The rows now sort ASCENDING
     before the last-wins pass.
  2. THE CALENDAR GAPS (claude 4): adjacent months in the LIST paired
     even when a paper skipped a month (February without prints made
     March a two-month return correlated against a one-month macro
     value). A return now only pairs CALENDAR-consecutive months.
  3. THE SPLIT GUARD (mistral 2, claude 4): a 1:10 desdobramento read
     as a −90% return month and dominated every Pearson cell of that
     asset's row (the v2.1.6 Histórico guard existed one module away).
     A ≥2× month-end close step now drops that transition month (the
     count rides the payload's notes — the matrix reads the returns,
     not the event).
  4. SELIC/CDI read the LEVEL (claude 3): pairing a return with a
     persistent rate level reads the REGIME, not the co-movement — the
     card's own example ("a FII that reads +0,7 against Selic: its
     return RISES when rates rise") was always describing the CHANGE.
     The two rate columns now read the MoM Δ (p.p.) of the monthly
     mean level.

Plus the two contract fixes: ONE ticker is enough (the user's ask:
"whi its needed to have 2 tickers to be coorelated with macro? we can
start with just 1, up to 4" — the macro columns are the point) and 5A
is truly 5 years (the old ``99 if window == 5`` meant "Tudo" under a
5A label — deepseek 3.1 / claude 3.1). The payload cache namespace
bumped v1 → v2 (the old cached matrices were computed on the wrong
monthly closes) and the cache key is now ORDER-INVARIANT (claude 6:
PETR4,VALE3 and VALE3,PETR4 used to compute twice). A significance cue
rides every cell (claude 5: |r| ≥ 2/√n — with 6 overlapping months
only |r| ≳ 0,82 separates from noise, and the client mutes what
doesn't clear the bar).
"""
from __future__ import annotations

import math
from typing import Any

# The macro columns — every one the SGS catalog carries with a sync
# behind it; a series that never synced simply drops from the matrix.
# [v2.1.8] Selic/CDI read the MoM CHANGE of the monthly mean level
# (kind "delta" — the co-movement read, not the regime level).
_MACRO: list[dict[str, Any]] = [
    {"key": "selic", "label": "Selic", "code": 11,
     "kind": "delta", "hint": "Δ mensal (p.p.) da Selic diária"},
    {"key": "cdi", "label": "CDI", "code": 12,
     "kind": "delta", "hint": "Δ mensal (p.p.) do CDI diário"},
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
# [v2.1.8] the corp-action guard's bar (mistral 2 / claude 4): a
# month-end close step ≥ 2× inside the window is a desdobramento/
# grupamento, not a market move — that transition month drops from
# every pair it would join (Pearson is outlier-sensitive; one −90%
# "month" drags a whole row). The same >2× bar the v2.1.6 Histórico
# guard rides.
_SPLIT_RATIO = 2.0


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


def _month_next(m: str) -> str:
    """The calendar month right after YYYY-MM ("" on a bad shape)."""
    try:
        y, mo = int(m[:4]), int(m[5:7])
    except (ValueError, IndexError):
        return ""
    if not 1 <= mo <= 12:
        return ""
    if mo == 12:
        return f"{y + 1:04d}-01"
    return f"{y:04d}-{mo + 1:02d}"


def _asset_monthly_returns(ticker: str,
                           start: str) -> tuple[dict[str, float], int]:
    """({YYYY-MM: MoM pct return}, n event steps) from cotahist closes.

    [v2.1.8] the honest resample: the query returns refdate DESC, so
    the points are sorted ASCENDING first — the LAST row of each month
    is the month-END close (the old "last wins" over the DESC stream
    kept the month's FIRST close — every reviewer's top finding). A
    return only pairs CALENDAR-consecutive months (a skipped month is
    not a two-month return), and a ≥2× close step between consecutive
    month-ends is a corp-action artifact — that transition drops
    (counted, and disclosed by the caller).
    """
    from data_sources.b3.cotahist.query_engine import query as _q
    rows = []
    res = _q(ticker=ticker, date_from=start, limit=100000)
    if isinstance(res, dict) and res.get("status") == "ok":
        rows = res.get("rows") or res.get("data") or []
    pts: list[tuple[str, float]] = []
    for r in rows:
        d = str(r.get("refdate") or r.get("date") or "")[:10]
        c = r.get("close") or r.get("avg_price") or r.get("close_price")
        if not d or c is None:
            continue
        try:
            pts.append((d, float(c)))
        except (TypeError, ValueError):
            continue
    pts.sort(key=lambda p: p[0])            # ASC — the month's last row wins
    last_close: dict[str, float] = {}
    for d, c in pts:
        last_close[d[:7]] = c                # month-END close now
    months = sorted(last_close)
    out: dict[str, float] = {}
    eventos = 0
    for i in range(1, len(months)):
        prev_m, cur_m = months[i - 1], months[i]
        if _month_next(prev_m) != cur_m:
            continue          # calendar gap — not a one-month return
        prev, cur = last_close[prev_m], last_close[cur_m]
        if not prev > 0:
            continue
        ratio = cur / prev
        if ratio >= _SPLIT_RATIO or ratio <= 1.0 / _SPLIT_RATIO:
            eventos += 1     # corp-action step — the transition drops
            continue
        out[cur_m] = ratio - 1.0
    return out, eventos


def _macro_monthly(spec: dict[str, Any], start: str) -> dict[str, float]:
    """{YYYY-MM: value} for one macro series, by its kind.

    [v2.1.8] Selic/CDI ("delta") read the MoM CHANGE of the monthly
    mean level (Δ p.p.) — pairing a return with a persistent LEVEL
    read the regime, not the co-movement (claude 3). IPCA/IGP-M keep
    the published monthly variation; câmbio keeps the MoM return of
    the monthly mean. The Δ and the return only pair calendar-
    consecutive months too (the same gap rule the assets ride).
    """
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
    if spec["kind"] == "var":
        # IPCA/IGP-M: the published monthly variation (already one
        # value per month — independent, gaps need no pairing).
        return {m: means[m] for m in months}
    out: dict[str, float] = {}
    for i in range(1, len(months)):
        prev_m, cur_m = months[i - 1], months[i]
        if _month_next(prev_m) != cur_m:
            continue
        prev, cur = means[prev_m], means[cur_m]
        if spec["kind"] == "delta":
            out[cur_m] = cur - prev           # Δ p.p. of the level
        elif prev > 0:
            out[cur_m] = cur / prev - 1.0      # câmbio: MoM return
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
    """The correlation matrix payload (assets × assets+macro, monthly).

    [v2.1.8] ONE ticker is enough (the user's ask: "we can start with
    just 1, up to 4") — the macro columns are the point; the asset ×
    asset cells simply don't exist with one pick. 5A is truly 5 years
    (the old window relabeled "Tudo" as 5A). Selected tickers without
    a series (or dropped by the shape/limit guards) are DISCLOSED in
    the notes — the chips and the matrix never disagree silently.
    """
    raw = [t.strip().upper() for t in tickers if t and t.strip()]
    # order-keeping dedup (the UI never sends dupes; the API might)
    seen: list[str] = []
    for t in raw:
        if t not in seen:
            seen.append(t)
    valid = [t for t in seen if 4 <= len(t) <= 6 and t.isalnum()]
    tks = valid[:4]
    ignored = [t for t in raw if t not in tks]
    if not tks:
        return {"status": "error",
                "error": "Escolha de 1 a 4 tickers para a correlação."}
    window = int(window) if window in (1, 2, 3, 5) else 2
    years = window                 # [v2.1.8] 5A reads truly 5 years

    from datetime import date as _date, timedelta as _td
    start = (_date.today() - _td(days=int(years * 365) + 45)).isoformat()

    # [v2.1.8] the cache key is ORDER-INVARIANT (claude 6) and the
    # namespace bumped v1 → v2 — the v1 payloads were computed on the
    # month's FIRST close and must never answer again.
    fp = _fingerprint(tks, window)
    cache_key = ",".join(sorted(tks))
    if fp:
        try:
            from data_sources import _cache as _dc
            cached = _dc.get_webui_payload("tools_correlacao_v2",
                                           cache_key, fp)
            if cached is not None:
                return cached
        except Exception:
            pass

    series: dict[str, dict[str, float]] = {}
    eventos_by_tk: dict[str, int] = {}
    for tk in tks:
        vals, ev = _asset_monthly_returns(tk, start)
        eventos_by_tk[tk] = ev
        if len(vals) >= _MIN_MONTHS:
            series[tk] = vals
    for spec in _MACRO:
        vals = _macro_monthly(spec, start)
        if len(vals) >= _MIN_MONTHS:
            series[spec["key"]] = vals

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

    def _cell(rk: str, ck: str) -> dict[str, Any]:
        if rk == ck:
            return {"text": "+1,00", "r": 1.0,
                    "n": len(series[rk]), "sig": True}
        common = sorted(months_of(rk) & months_of(ck))
        n = len(common)
        r = (_pearson([series[rk][m] for m in common],
                      [series[ck][m] for m in common])
             if n >= _MIN_MONTHS else None)
        if r is None:
            return {"text": "—", "r": None, "n": n, "sig": False}
        # [v2.1.8] claude 5 — the significance cue: |r| ≥ 2/√n ≈ the
        # 95% bar (n=6 asks |r| ≳ 0,82; n=24 asks ~0,41). The client
        # mutes the cells that don't clear it — a confident teal/red
        # cell on 6 months is noise wearing a number.
        sig = abs(r) >= (2.0 / math.sqrt(n)) if n > 0 else False
        return {"text": f"{r:+.2f}".replace(".", ","),
                "r": round(r, 3), "n": n, "sig": sig}

    matrix = [[_cell(rk, ck) for ck in keys] for rk in keys]

    notes: list[str] = [
        "Pearson r sobre retornos MENSAIS (a cotação de FIM de mês de "
        "cada ativo; Selic/CDI leem a variação (Δ p.p.) da taxa média "
        "do mês, IPCA/IGP-M a variação publicada, câmbio o retorno da "
        "média mensal). Células com menos de "
        + f"{_MIN_MONTHS} meses em comum leem “—”; células APAGADAS = "
        "r abaixo do ruído (|r| < 2/√n) — a cor está lá, o dado não "
        "sustenta.",
        "Correlação não é causalidade — r alto com Selic num ano de "
        "alta de juros diz o que andou junto, não o porquê.",
    ]
    evento_tks = [tk for tk in tks if eventos_by_tk.get(tk)]
    if evento_tks:
        notes.append(
            "⚠️ " + ", ".join(evento_tks)
            + ": degrau ≥ 2× no fechamento dentro da janela "
            "(desdobramento/grupamento provável) — o mês do degrau "
            "foi descartado dos pares.")
    sem_serie = [tk for tk in tks if tk not in series]
    if sem_serie:
        notes.append(
            "Sem série suficiente (menos de "
            + f"{_MIN_MONTHS} meses com cotações): "
            + ", ".join(sem_serie) + ".")
    if ignored:
        notes.append(
            "Fora da matriz (formato inválido, ou além do limite de 4): "
            + ", ".join(dict.fromkeys(ignored)) + ".")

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
        "window_label": f"{window}A",
        "eventos": {tk: ev for tk, ev in eventos_by_tk.items() if ev},
        "notes": notes,
    }
    if fp:
        try:
            from data_sources import _cache as _dc
            _dc.set_webui_payload("tools_correlacao_v2",
                                  cache_key, fp, payload)
        except Exception:
            pass
    return payload
