"""webui/services/portfolio_views.py — allocation & concentration +
the what-if simulator.

[v1.22.3] Roadmap 6. Two read-only views over the same replayed book
(the portfolio service's engine — no numerics forked here):

  - ALLOCATION: market-value weights per SETOR (the CVM sector cached
    in the store's ticker metadata) and per TICKER, the HHI
    concentration index (Σ weight² — the antitrust-familiar number:
    10.000 = one asset, ~1.667 = a perfectly flat 6-asset book), and
    the "maior posição" / "top 3" concentration lines. LONG positions
    feed the weights (a short has no "allocation" — it is a bet
    against; the short book sums into its own exposure line).
  - WHAT-IF: hypothetical trades applied to the CURRENT book without
    a single store write — sells realize against the live PM (the
    engine's own formula) and buys blend into it; the response is the
    before/after KPI pair + per-ticker deltas, with the simulation's
    assumed price replacing the quote for the traded ticker. The
    user's answer to "what happens if I sell half of PETR4 at 35?".
"""
from __future__ import annotations

import math
from typing import Any

from webui.ports import fmt_num

from webui.services.portfolio import portfolio_service
# [v2.0.18] mistral I-O2 (the v2.0.17 review round) — the SIGNED
# formatter (a positive Lucro riding the client's signedHtml reads
# warning-yellow when the server ships it unsigned — "+R$ 4.000,00"
# reads green; the helper already lives in portfolio.py).
from webui.services.portfolio import _signed_brl as _p_signed_brl
from webui.services._fmt import brl2 as _brl2


def _scope_accounts(snap: dict, scope: str) -> list[dict]:
    if scope.startswith("user:"):
        uid = scope[5:]
        return [a for a in snap["accounts"] if a.get("user_id") == uid]
    if scope.startswith("account:"):
        aid = scope[8:]
        return [a for a in snap["accounts"] if a.get("id") == aid]
    return list(snap["accounts"])


def _brl(v: float | None) -> str | None:
    return _brl2(v) if v is not None else None


def _pct_br(v: float | None) -> str | None:
    return fmt_num(v * 100.0, decimals=1) + "%" if v is not None else None


# ── allocation & concentration (roadmap 6) ───────────────────────────────────

def allocation_report(scope: str) -> dict[str, Any]:
    """The 🥧 Alocação view: per-setor / per-ticker weights + HHI."""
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

    merged: dict[str, dict[str, Any]] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw = svc._replay_for(acc["id"], acc_txs)[0]
        for tk, p in raw.items():
            # [v2.0.13] has_long/has_short per ticker (deepseek 2): a
            # consolidated ticker held LONG in one account and SHORT in
            # another has no honest net PM — the positions table's own
            # documented rule ("consolidated scopes with a long AND a
            # short leg show PM/Lucro % as '—'") now reaches this
            # derived table too (the old cost merge summed the short's
            # NEGATIVE cost into the long base and showed a net Lucro
            # the Positions table refused to show).
            m = merged.setdefault(tk, {"qty": 0.0, "cost": 0.0,
                                       "has_long": False, "has_short": False})
            m["qty"] += p["qty"]
            m["cost"] += p["qty"] * p["pm"]
            if p["qty"] > 1e-9:
                m["has_long"] = True
            elif p["qty"] < -1e-9:
                m["has_short"] = True
    held = [tk for tk, m in merged.items() if abs(m["qty"]) > 1e-9]
    if not held:
        return {"ok": True, "empty": "no_txs"}

    svc._refresh_quotes(set(held))
    quotes_ok = bool(svc._quotes_ok)

    # LONG market values drive the weights; shorts sum separately.
    # [v2.0.17] openai 1 — a SIGNED per-ticker market value rides the
    # TABLE too: the long-only ``values`` dict fed ticker_rows, so a
    # PURE SHORT (qty < 0, no long leg) never reached the pure_leg
    # cost/Lucro logic below — the KPI said "Exposição short R$ …"
    # while the table had no row for the shorted ticker. The table now
    # shows every held ticker (signed value; weight only for longs);
    # the donuts and the weights stay long-only.
    values: dict[str, float] = {}
    market: dict[str, float] = {}
    missing: list[str] = []
    short_value = 0.0
    for tk in sorted(held):
        q = svc._quote(tk)
        px = q.get("close") if q else None
        if px is None:
            missing.append(tk)
            continue
        v = px * merged[tk]["qty"]
        market[tk] = v
        if v > 0:
            values[tk] = v
        elif v < 0:
            short_value += -v
    total_long = math.fsum(values.values())
    complete = quotes_ok and not missing
    by_sector: dict[str, dict[str, Any]] = {}
    for tk, v in values.items():
        meta = snap["tickers"].get(tk) or {}
        sector = meta.get("sector") or "Sem setor"
        s = by_sector.setdefault(sector, {"value": 0.0, "tickers": []})
        s["value"] += v
        s["tickers"].append(tk)
    sector_rows = []
    for sector, s in sorted(by_sector.items(),
                            key=lambda kv: -kv[1]["value"]):
        w = s["value"] / total_long if total_long > 1e-9 else None
        sector_rows.append({
            "sector": sector,
            "value": round(s["value"], 2),
            "value_br": _brl(s["value"]),
            "weight": w,
            "weight_br": _pct_br(w),
            "tickers": sorted(s["tickers"]),
            "count": len(s["tickers"]),
        })

    ticker_rows = []
    # [v2.0.17] openai 1 — the table walks the SIGNED market map (all
    # held tickers), longs first (value desc) then shorts (exposure
    # desc); the weight stays a LONG-only read (a short reads "—" —
    # the weights don't net a negative book into the donut math).
    for tk, v in sorted(market.items(),
                        key=lambda kv: (kv[1] <= 0, -abs(kv[1]))):
        meta = snap["tickers"].get(tk) or {}
        w = (v / total_long
             if v > 0 and total_long > 1e-9 else None)
        q = svc._quote(tk)
        # [v2.0.13] The mixed-leg rule (see the merge above): cost and
        # Lucro read "—" when the consolidated book holds the ticker
        # BOTH long and short across accounts (the Positions table's
        # own rule — one decision, both surfaces).
        # [v2.0.15] qwen 3 — a PURE SHORT (qty < 0, no long leg) reads
        # its cost/Lucro now too: the old `qty > 0` twin blanked the
        # short-only book while the Positions table showed the same
        # numbers (value − cost is the per-leg profit either way);
        # only the genuinely MIXED leg stays "—".
        mixed_leg = merged[tk]["has_long"] and merged[tk]["has_short"]
        pure_leg = (abs(merged[tk]["qty"]) > 1e-9) and not mixed_leg
        ticker_rows.append({
            "ticker": tk,
            "name": meta.get("name") or (q.get("name") if q else "") or tk,
            "sector": meta.get("sector") or "Sem setor",
            "value": round(v, 2),
            "value_br": _brl(v),
            "weight": w,
            "weight_br": _pct_br(w),
            "cost_br": _brl(merged[tk]["cost"]) if pure_leg else None,
            # [v2.0.18] mistral I-O2 — the SIGNED Lucro (positive green /
            # negative red; the unsigned positive used to fall into the
            # client's warning-yellow else branch, and a LOSING short
            # read red while a WINNING one read yellow).
            "profit_br": (_p_signed_brl(v - merged[tk]["cost"])
                           if pure_leg else None),
        })

    # HHI over the long weights (Σ w², w as 0-1 fractions → ×10.000
    # reads like the antitrust scale).
    hhi = None
    top_w = None
    top3 = None
    if total_long > 1e-9 and not missing:
        ws = [v / total_long for v in values.values()]
        hhi = math.fsum(w * w for w in ws) * 10_000.0
        ws_sorted = sorted(ws, reverse=True)
        top_w = ws_sorted[0]
        top3 = math.fsum(ws_sorted[:3])

    def _conc_label(h: float | None) -> str:
        if h is None:
            return "—"
        if h >= 5_000:
            return "muito concentrada"
        if h >= 2_500:
            return "concentrada"
        if h >= 1_500:
            return "moderada"
        return "diversificada"

    kpis = [
        {"label": "Patrimônio long", "value": _brl(total_long) if complete
         else "—", "tooltip": "Soma dos valores de mercado das posições "
         "compradas (os shorts ficam na linha de exposição)."},
        {"label": "Exposição short", "value": _brl(short_value)
         if complete and short_value > 0 else
         ("R$ 0,00" if complete else "—"),
         "tooltip": "Soma dos valores absolutos das posições vendidas a "
                    "descoberto."},
        {"label": "HHI", "value": fmt_num(hhi, decimals=0) if hhi is not None
         else "—", "tooltip": "Índice de concentração Herfindahl-"
         "Hirschman sobre os pesos long (10.000 = um ativo só; abaixo de "
         "1.500 = diversificada). Carteira " + _conc_label(hhi) + "."},
        {"label": "Maior posição",
         "value": _pct_br(top_w) if top_w is not None else "—",
         "tooltip": "Peso do maior ativo no patrimônio long."},
        {"label": "Top 3",
         "value": _pct_br(top3) if top3 is not None else "—",
         "tooltip": "Peso somado dos 3 maiores ativos."},
    ]

    # [v2.0.12] The 🎯 Por ativo doughnut (the user's ask: "🏭 Por setor
    # nas its donut chart — create similar to 🎯 Por ativo"): EVERY
    # section now owns a labeled ring. A wide book paints a hair-thin
    # rainbow nobody reads, so the ring caps at the 15 biggest tickers
    # and aggregates the tail into ONE "Outros (N)" slice.
    _MAX_SLICES = 15
    # [v2.0.17] the ring stays LONG-only (openai 1): the table's new
    # short rows never paint a slice — a doughnut of negative values
    # paints nothing; the short exposure reads in its own KPI line
    # (and in the table's signed Valor column).
    long_rows = [r for r in ticker_rows if r["value"] > 0]
    top_rows = long_rows[:_MAX_SLICES]
    if len(long_rows) > _MAX_SLICES:
        rest = long_rows[_MAX_SLICES:]
        top_labels = ([r["ticker"] for r in top_rows]
                      + [f"Outros ({len(rest)})"])
        top_data = ([round(r["value"], 2) for r in top_rows]
                    + [round(sum(r["value"] for r in rest), 2)])
        # [v2.0.13] the Outros slice's own tooltip (mistral D-S2): the
        # aggregated tail tickers ride the payload so the ring names
        # its own contents (the by-ticker table beside it already
        # lists them — the tooltip saves the cross-reference on a
        # wide book).
        outros_tickers = [r["ticker"] for r in rest]
    else:
        top_labels = [r["ticker"] for r in top_rows]
        top_data = [round(r["value"], 2) for r in top_rows]
        outros_tickers = []

    payload: dict[str, Any] = {
        "ok": True,
        "empty": None,
        "kpis": kpis,
        "by_sector": sector_rows,
        "by_ticker": ticker_rows,
        "concentration": _conc_label(hhi),
        "chart": {
            # doughnut over the sector weights (the client mounts it
            # with the vendored Chart.js — same pattern as the Índices
            # composition rings).
            "labels": [r["sector"] for r in sector_rows],
            "data": [round(r["value"], 2) for r in sector_rows],
        },
        "chart_ticker": {
            # [v2.0.12] the per-ticker twin — the same doughnut shape
            # over the asset weights (top 15 + the "Outros" tail).
            "labels": top_labels,
            "data": top_data,
            # [v2.0.13] the tail's tickers (the Outros tooltip).
            "other_tickers": outros_tickers,
        },
    }
    # [v2.0.13] A short-only book paints two EMPTY rings (deepseek 1):
    # ``held`` is non-empty (the short qty ≠ 0 passes the gate) but
    # ``values`` is long-only — the KPIs say "Exposição short R$ …"
    # while the two donuts stay blank with no word. The note names
    # the reason ([v2.0.17] the by-ativo table DOES show the short
    # rows now — signed Valor, no weight — the rings are what stay
    # empty).
    if total_long <= 1e-9 and short_value > 0:
        payload["short_note"] = ("Sem posições compradas — os donuts "
                                 "ficam vazios (o book é só short; a "
                                 "exposição vendida lê no KPI acima e "
                                 "nas linhas de Valor negativo da "
                                 "tabela 🎯 Por ativo).")
    if not quotes_ok:
        payload["quotes_note"] = ("Cotações indisponíveis — sincronize a "
                                  "fonte cotahist na página Sincronização.")
    elif missing:
        payload["quotes_note"] = ("Sem cotação para " + ", ".join(missing)
                                  + " — os pesos excluem esses ativos.")
    return payload


# ── what-if simulator (roadmap 6) ────────────────────────────────────────────

def simulate(scope: str, trades: list[dict]) -> dict[str, Any]:
    """Hypothetical trades over the current book — NOTHING is written.

    Body trades: [{ticker, type: sell|buy, quantity, price}] (fees 0 —
    the simulator is a direction check, not a nota). Sells realize
    against the scope's live PM (the engine's formula, feeless), buys
    blend into it; the traded ticker's after-value uses the SIM price.
    """
    svc = portfolio_service()
    snap = svc._snapshot()
    accounts = _scope_accounts(snap, scope)
    if not accounts:
        return {"ok": False, "_error": "Nenhuma conta no escopo.",
                "status": 400}
    account_ids = {a["id"] for a in accounts}
    txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
    if not txs:
        return {"ok": False, "_error": "Sem transações para simular.",
                "status": 400}

    # Validate + normalize the trades.
    clean: list[dict[str, Any]] = []
    for i, t in enumerate(trades or []):
        tk = str(t.get("ticker") or "").strip().upper()
        ttype = str(t.get("type") or "").strip().lower()
        try:
            q = float(t.get("quantity") or 0)
            p = float(t.get("price") or 0)
        except (TypeError, ValueError):
            q = p = 0.0
        if ttype not in ("buy", "sell") or q <= 0 or p < 0 or not tk:
            return {"ok": False,
                    "_error": f"Simulação Nº{i + 1} inválida — informe "
                              "ticker, tipo (compra/venda), quantidade > 0 "
                              "e preço ≥ 0.", "status": 400}
        clean.append({"ticker": tk, "type": ttype, "qty": q, "price": p})
    if not clean:
        return {"ok": False, "_error": "Informe ao menos uma operação "
                                       "simulada.", "status": 400}

    # Scope-merged positions per ticker.
    merged: dict[str, dict[str, float]] = {}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        raw = svc._replay_for(acc["id"], acc_txs)[0]
        for tk, pos in raw.items():
            m = merged.setdefault(tk, {"qty": 0.0, "cost": 0.0,
                                       "realized": 0.0})
            m["qty"] += pos["qty"]
            m["cost"] += pos["qty"] * pos["pm"]
            m["realized"] += pos["realized"]

    all_tickers = set(merged) | {t["ticker"] for t in clean}
    svc._refresh_quotes(all_tickers)
    quotes_ok = bool(svc._quotes_ok)

    def _book_value(sim_prices: dict[str, float]) -> tuple[float, bool]:
        total = 0.0
        complete = quotes_ok
        for tk, m in merged.items():
            if abs(m["qty"]) < 1e-9:
                continue
            px = sim_prices.get(tk)
            if px is None:
                q = svc._quote(tk)
                px = q.get("close") if q else None
            if px is None:
                complete = False
                continue
            total += px * m["qty"]
        return total, complete

    sim_prices = {t["ticker"]: t["price"] for t in clean}
    before_value, before_complete = _book_value({})
    before_cost = math.fsum(m["cost"] for m in merged.values())
    before_realized = math.fsum(m["realized"] for m in merged.values())

    # Apply the simulated trades (scope-merged book — the same weighted-
    # PM semantics as positions()).
    per_ticker: list[dict[str, Any]] = []
    for t in clean:
        tk = t["ticker"]
        m = merged.setdefault(tk, {"qty": 0.0, "cost": 0.0,
                                   "realized": 0.0})
        before_m = dict(m)
        delta_realized = 0.0
        if t["type"] == "sell":
            if m["qty"] >= -1e-9:
                covered = min(t["qty"], m["qty"])
                delta_realized = covered * (t["price"] - (m["cost"] / m["qty"]
                                         if abs(m["qty"]) > 1e-9 else 0.0))
                m["qty"] -= t["qty"]
                if m["qty"] < -1e-9:
                    m["cost"] = m["qty"] * t["price"]   # short at the sim px
                else:
                    m["cost"] = m["qty"] * (before_m["cost"] /
                                            before_m["qty"]
                                            if abs(before_m["qty"]) > 1e-9
                                            else 0.0)
            else:
                old = -m["qty"]
                pm = abs(m["cost"] / m["qty"]) if old > 1e-9 else 0.0
                new_pm = (old * pm + t["qty"] * t["price"]) / (old + t["qty"])
                m["qty"] -= t["qty"]
                m["cost"] = m["qty"] * new_pm
                delta_realized = 0.0
        else:   # buy
            if m["qty"] >= -1e-9:
                total_cost = m["cost"] + t["qty"] * t["price"]
                m["qty"] += t["qty"]
                m["cost"] = total_cost
            else:
                covered = min(t["qty"], -m["qty"])
                excess = t["qty"] - covered
                pm = abs(m["cost"] / m["qty"]) if m["qty"] < -1e-9 else 0.0
                delta_realized = covered * (pm - t["price"])
                m["qty"] += t["qty"]
                if m["qty"] > 1e-9:
                    m["cost"] = m["qty"] * t["price"]
                else:
                    m["cost"] = m["qty"] * pm
        m["realized"] += delta_realized
        per_ticker.append({
            "ticker": tk,
            "type": t["type"],
            "qty_br": fmt_num(t["qty"], decimals=0)
            if float(t["qty"]).is_integer() else
            fmt_num(t["qty"], decimals=2),
            "price_br": fmt_num(t["price"], decimals=2),
            "delta_realized": round(delta_realized, 2),
            "delta_realized_br": ("+" if delta_realized > 0 else "")
                                 + _brl2(delta_realized),
            "qty_before": round(before_m["qty"], 4),
            "qty_after": round(m["qty"], 4),
            "qty_after_br": fmt_num(m["qty"], decimals=0)
            if float(m["qty"]).is_integer() else
            fmt_num(m["qty"], decimals=2),
        })

    after_value, after_complete = _book_value(sim_prices)
    after_cost = math.fsum(m["cost"] for m in merged.values())
    after_realized = math.fsum(m["realized"] for m in merged.values())
    complete = before_complete and after_complete

    def _kpi_row(label: str, before: str | None, after: str | None,
                 tooltip: str) -> dict[str, Any]:
        return {"label": label, "before": before, "after": after,
                "tooltip": tooltip}

    kpis = [
        _kpi_row("Patrimônio", _brl(before_value) if before_complete else "—",
                 _brl(after_value) if complete else "—",
                 "Valor de mercado das posições — o ativo simulado usa o "
                 "preço da simulação."),
        _kpi_row("Custo (PM)", _brl(before_cost), _brl(after_cost),
                 "Quantidade × preço médio das posições abertas."),
        _kpi_row("Lucro não realizado",
                 _brl(before_value - before_cost) if before_complete else "—",
                 _brl(after_value - after_cost) if complete else "—",
                 "Patrimônio − custo."),
        _kpi_row("Lucro realizado", _brl(before_realized),
                 _brl(after_realized),
                 "Vendas efetuadas acumuladas — a simulação adiciona o "
                 "resultado sobre o PM (sem taxas)."),
    ]
    notes = ["Simulação sem taxas — o resultado real depende da nota "
             "(corretagem, emolumentos, ISS).",
             "Nada foi gravado — a carteira só muda ao registrar a "
             "transação de verdade."]
    if not complete:
        notes.append("⚠️ Sem cotação para algum ativo — os valores "
                     "parciais estão marcados com —.")

    return {
        "ok": True,
        "kpis": kpis,
        "trades": per_ticker,
        "notes": notes,
    }
