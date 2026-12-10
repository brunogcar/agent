"""webui/services/ir_helper.py — the IR/DARF month-by-month helper.

[v1.22.2] Roadmap item 3: what the Carteira replay engine already knows
(positions by custo médio) turned into the two numbers a B3 retail
investor actually needs per month — IR a pagar swing (15%, isenção até
R$ 20 mil de vendas) and day trade (20%, sem isenção), IRRF estimates,
loss carry-forward, and the DARF (6015/6120) due dates.

Replay semantics (documented, deterministic):
  - Day-trade carve-out FIRST: on each (conta, ticker, dia) with buys
    AND sells, the matched min(qtd compras, qtd vendas) is day trade —
    result = matched × (média venda − média compra) − taxas rateadas.
    The matched portion NEVER touches the ongoing PM position (a
    round-trip that starts and ends flat changes nothing you hold).
  - The residual side (compras ou vendas além do casado) follows the
    SAME engine semantics as _positions_raw: residual buys blend into
    the custo médio (fees included), residual sells realize against PM
    (fees charged to the result) and may open/cover shorts.
  - Swing loss pool and day loss pool are SEPARATE (Receita rule) and
    tracked chronologically across months at the USER (CPF) level —
    the walk replays every month in order, so the carry is computed,
    not stored.
  - IRRF is ESTIMATED: 0,005% × vendas swing (retido só a partir de
    R$ 1,00/mês) and 1% × resultado day POSITIVO por conta (a nota do
    BTG diz: "IR fonte Day Trade de 1% não é descontado no líquido da
    nota" — o débito vem na conta). Feriados não são considerados no
    vencimento.

Honest boundaries (surfaced in the payload notes): regras próprias de
FII/ETF/BDR; vendas a descoberto com posição ainda aberta não têm
resultado realizado aqui; isenção vale para AÇÕES (mercado à vista).
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

from webui.ports import fmt_num
from webui.services._fmt import fmt_date as _fmt_date

# Aliquotas / limites (Lei 11.033 / regras B3 vigentes)
SWING_RATE = 0.15            # operações comuns acima da isenção
# [v2.1.5] deepseek P1 — FII swing gains are taxed at 20% (the fund
# income rate), NOT the ações/ETF/BDR 15%: the old `other_res` lump
# applied SWING_RATE to the FII slice and a R$ 10k FII gain read
# R$ 1.500 due instead of R$ 2.000 on the exact surface this tab
# reconciles against the broker.
FII_RATE = 0.20              # ganhos swing de FII (renda de fundo)
DAY_RATE = 0.20              # day trade
EXEMPT_LIMIT = 20_000.0      # vendas swing no mês ≤ R$ 20k → isento
SWING_IRRF = 0.00005         # 0,005% sobre vendas
DAY_IRRF = 0.01              # 1% sobre resultado day positivo (por conta)
DARF_SWING = "6015"
DARF_DAY = "6120"
# [v2.1.5] claude — DARFs under R$ 10,00 are NOT paid: the amount
# accumulates into the NEXT month's DARF of the same código de
# receita (the R$ 10 minimum); whatever is left in December is paid
# with the year's last DARF. The old code emitted a R$ 8,50 DARF and
# the ladder read "vencido" forever for a tax that cannot be paid.
DARF_MIN = 10.0


# [v2.0.19] The asset-class ladder (the roadmap's "realized gains by
# month and asset class"): B3's own bdi_code from the cotahist quote
# map (2=ação, 12=FII, 14=ETF) + the BDR suffix rule (34/35/36 — the
# shared is_bdr predicate). Unknown → "Ação" (the overwhelming case:
# the estimate is for the à-vista equity market; FII/ETF/BDR rules are
# the notes' own caveat).
_BDR_SUFFIXES = ("34", "35", "36")
_CLASS_BY_BDI = {2: "Ação", 12: "FII", 14: "ETF", 34: "BDR", 35: "BDR",
                36: "BDR"}


def _data_root_key() -> str:
    """[v2.2.0.10] The resolved data root as a memo-signature component
    — the canonical v2.2.0.9 root-isolation helper (same shape as
    tickers.py/proventos.py/home.py): the asset-class memo below
    derives from the root's own cotahist quote/BDI data, so a
    WEBUI_DATA_ROOT switch mid-process must never be answered by the
    previous root's memoized class. Resolution failure degrades to
    "" (the pre-contract bucket).
    """
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


# [v2.2.0.10] the resolved root joins the key (see _data_root_key):
# (root, ticker) → class. A root switch is a MISS — the new root's own
# quote map re-classifies on its first walk.
_class_memo: dict[tuple[str, str], str] = {}


def _asset_class(ticker: str) -> str:
    tk = str(ticker or "").upper().strip()
    if not tk:
        return "Ação"
    key = (_data_root_key(), tk)
    if key in _class_memo:
        return _class_memo[key]
    cls = ""
    if tk[-2:] in _BDR_SUFFIXES:
        cls = "BDR"
    else:
        try:
            from webui.services.portfolio import portfolio_service
            q = portfolio_service()._quote(tk)
            bdi = int(q.get("bdi_code")) if q and q.get("bdi_code") else 0
            cls = _CLASS_BY_BDI.get(bdi, "")
        except Exception:
            cls = ""
    if not cls:
        # [v2.0.20] openai 6 + mistral K-O2 — the fallback is NOT
        # memoized: _quote() is a pure cache read and the quote map
        # refreshes on its own TTL, so a ticker first classified while
        # its cotahist row was absent (an ETF/FII imported before the
        # sync landed) would keep the "Ação" fallback for the PROCESS
        # LIFETIME. Only a RESOLVED class (a known BDI or the BDR
        # suffix) persists; the fallback re-consults the map every
        # time until it resolves.
        return "Ação"
    _class_memo[key] = cls
    return cls


def _order_key(t: dict) -> tuple:
    """[v1.22.3] Same total order as the engine's _tx_order_key —
    corporate actions first within their date (the session already
    trades post-action quantities/prices). The two walks must NEVER
    disagree (the INSTRUCTIONS rule)."""
    return (t.get("date") or "",
            0 if t.get("type") == "corp" else 1,
            t.get("created_at") or "",
            t.get("seq") or 0)


def _walk_account(txs: list[dict],
                  sales: list[dict] | None = None,
                  account: str = "") -> dict[str, dict[str, float]]:
    """One account's txs → month buckets (the day-trade carve-out walk).

    bucket = {buy_vol, swing_vol, swing_res, day_vol, day_res}.

    [v2.1.4] THE MEMÓRIA DE CÁLCULO COLLECTOR — pass a ``sales`` list
    and the SAME walk appends one record per sale leg (the roadmap's
    "IR memória de cálculo por venda": ticker, BDI class, day/swing,
    qty, avg cost, proceeds, fees, realized, IRRF estimate, loss
    carry), the very numbers the month buckets add up — no second walk,
    no drift between the drill-down and the table (the collector rides
    the exact branches that update the buckets).

    [v1.28.5] The walk became GLOBAL-chronological (date-first, two
    passes per date) instead of per-ticker: an INPLIT moves the origin
    position into the NEW ticker, so a same-date sell of the new code
    must replay AFTER the migration (the per-ticker walk never saw the
    other ticker's event); RIGHTS land their zero-cost qty before the
    day's sells of the rights. Pass 1 applies every corp event of the
    date (engine-mirrored: re-base · migrate · grant); pass 2 replays
    the trades per ticker with the day-trade carve-out unchanged.
    """
    out: dict[str, dict[str, float]] = {}

    def bucket(month: str) -> dict[str, float]:
        return out.setdefault(month, {"buy_vol": 0.0, "swing_vol": 0.0,
                                      "swing_res": 0.0, "day_vol": 0.0,
                                      "day_res": 0.0, "by_class": {}})

    def cls_bucket(b: dict[str, float], cls: str) -> dict[str, float]:
        """[v2.0.19] The per-class sub-bucket (the roadmap's "gains by
        month and asset class" — the same four counters, sliced)."""
        return b["by_class"].setdefault(
            cls, {"swing_vol": 0.0, "swing_res": 0.0,
                  "day_vol": 0.0, "day_res": 0.0})

    pos_by_tk: dict[str, dict[str, float]] = {}

    def _pos(tk: str) -> dict[str, float]:
        return pos_by_tk.setdefault(tk, {"qty": 0.0, "pm": 0.0})

    by_date: dict[str, list[dict]] = {}
    for t in txs:
        by_date.setdefault(t.get("date") or "", []).append(t)

    for d, day_all in sorted(by_date.items()):
        b = bucket(d[:7])
        # ── pass 1 — corp events of the date, all tickers (the
        # engine's corp-first semantics; nothing realized, no volume).
        for t in sorted(day_all, key=_order_key):
            if t.get("type") != "corp":
                continue
            pos = _pos(t.get("ticker") or "")
            action = t.get("action") or ""
            f = float(t.get("factor") or 1.0)
            if action == "inplit":
                nt = (t.get("new_ticker") or "").strip().upper()
                if nt and nt != (t.get("ticker") or "") \
                        and abs(pos["qty"]) > 1e-9 and f > 0:
                    tgt = _pos(nt)
                    tc = tgt["qty"] * tgt["pm"] + pos["qty"] * pos["pm"]
                    tgt["qty"] += pos["qty"] * f
                    tgt["pm"] = tc / tgt["qty"] \
                        if abs(tgt["qty"]) > 1e-9 else 0.0
                    pos["qty"] = 0.0
                    pos["pm"] = 0.0
            elif action == "rights":
                q = float(t.get("quantity") or 0.0)
                if q > 0 and pos["qty"] >= -1e-9:
                    tc = pos["qty"] * pos["pm"]
                    pos["qty"] += q
                    pos["pm"] = tc / pos["qty"] if pos["qty"] > 0 else 0.0
            else:
                if abs(pos["qty"]) > 1e-9 and f > 0:
                    pos["qty"] *= f
                    pos["pm"] = pos["pm"] / f
        # ── pass 2 — the day's trades, per ticker ──
        by_tk_day: dict[str, list[dict]] = {}
        for t in day_all:
            if t.get("type") == "corp":
                continue
            by_tk_day.setdefault(t.get("ticker") or "", []).append(t)
        for tk, day in by_tk_day.items():
            pos = _pos(tk)
            buys = [t for t in day if t.get("type") == "buy"]
            sells = [t for t in day if t.get("type") == "sell"]
            b_qty = sum(float(t.get("quantity") or 0) for t in buys)
            b_val = sum(float(t.get("quantity") or 0) *
                        float(t.get("price") or 0) for t in buys)
            b_fees = sum(float(t.get("fees") or 0) for t in buys)
            s_qty = sum(float(t.get("quantity") or 0) for t in sells)
            s_val = sum(float(t.get("quantity") or 0) *
                        float(t.get("price") or 0) for t in sells)
            s_fees = sum(float(t.get("fees") or 0) for t in sells)
            b["buy_vol"] += b_val

            # ── day-trade matched portion (never touches the position) ──
            matched = min(b_qty, s_qty)
            if matched > 1e-9:
                b_avg = b_val / b_qty
                s_avg = s_val / s_qty
                fee_day = (b_fees * matched / b_qty +
                           s_fees * matched / s_qty)
                b["day_res"] += matched * (s_avg - b_avg) - fee_day
                b["day_vol"] += matched * s_avg
                # [v2.0.19] the same day-trade slice, per class
                cb = cls_bucket(b, _asset_class(tk))
                cb["day_res"] += matched * (s_avg - b_avg) - fee_day
                cb["day_vol"] += matched * s_avg
                # [v2.1.4] the memória de cálculo row — the matched
                # day-trade leg (avg cost = the day's own avg buy).
                if sales is not None:
                    _d_res = matched * (s_avg - b_avg) - fee_day
                    sales.append({
                        "date": d, "ticker": tk,
                        "class": _asset_class(tk), "kind": "day",
                        "qty": matched,
                        "avg_cost": round(b_avg, 6),
                        "avg_price": round(s_avg, 6),
                        "proceeds": round(matched * s_avg, 2),
                        "fees": round(fee_day, 2),
                        "realized": round(_d_res, 2),
                        "irrf": (round(_d_res * DAY_IRRF, 2)
                                 if _d_res > 0 else 0.0),
                        "account": account})

            # ── residual side — the engine semantics ─────────────────────
            resid_b = b_qty - matched
            resid_s = s_qty - matched
            if resid_b > 1e-9:
                price = b_val / b_qty
                fees = b_fees * resid_b / b_qty
                if pos["qty"] >= -1e-9:
                    total_cost = pos["qty"] * pos["pm"] + \
                        resid_b * price + fees
                    pos["qty"] += resid_b
                    pos["pm"] = total_cost / pos["qty"] \
                        if pos["qty"] > 0 else 0.0
                else:
                    covered = min(resid_b, -pos["qty"])
                    excess = resid_b - covered
                    fee_cov = fees * (covered / resid_b)
                    fee_exc = fees - fee_cov
                    b["swing_res"] += covered * (pos["pm"] - price) - fee_cov
                    cls_bucket(b, _asset_class(tk))["swing_res"] += \
                        covered * (pos["pm"] - price) - fee_cov
                    pos["qty"] += resid_b
                    if pos["qty"] > 1e-9:
                        pos["pm"] = ((price * excess + fee_exc) / excess
                                     if excess > 1e-9 else 0.0)
            if resid_s > 1e-9:
                price = s_val / s_qty
                fees = s_fees * resid_s / s_qty
                b["swing_vol"] += resid_s * price
                cls_bucket(b, _asset_class(tk))["swing_vol"] += \
                    resid_s * price
                # [v2.1.4] the memória de cálculo row — the swing leg
                # (avg cost = the PM at the sale; the UNCOVERED part of
                # a short sale opens the short — no realized result,
                # disclosed on the row's own note).
                _cls = _asset_class(tk)
                _pm_at_sale = pos["pm"]
                if pos["qty"] >= -1e-9:
                    covered = min(resid_s, pos["qty"])
                    _s_res = covered * (price - pos["pm"]) - fees
                    _unc = resid_s - covered
                    _cov_qty = covered
                else:
                    _s_res = -fees
                    _unc = resid_s
                    _cov_qty = 0.0
                if sales is not None:
                    _proceeds = resid_s * price
                    sales.append({
                        "date": d, "ticker": tk,
                        "class": _cls, "kind": "swing",
                        "qty": resid_s,
                        "avg_cost": round(_pm_at_sale, 6),
                        "avg_price": round(price, 6),
                        "proceeds": round(_proceeds, 2),
                        "fees": round(fees, 2),
                        "realized": round(_s_res, 2),
                        # 0,005% IRRF rides the à-vista equity classes
                        # (FII is exempt from retention — the month
                        # gate is the ≥ R$ 1 aggregate; disclosed).
                        "irrf": (round(_proceeds * SWING_IRRF, 2)
                                 if _cls in ("Ação", "ETF", "BDR")
                                 else 0.0),
                        "uncovered": round(_unc, 6)
                        if _unc > 1e-9 else None,
                        "covered_qty": round(_cov_qty, 6),
                        "account": account})
                if pos["qty"] >= -1e-9:
                    covered = min(resid_s, pos["qty"])
                    b["swing_res"] += covered * (price - pos["pm"]) - fees
                    cls_bucket(b, _asset_class(tk))["swing_res"] += \
                        covered * (price - pos["pm"]) - fees
                    pos["qty"] -= resid_s
                    if pos["qty"] < -1e-9:
                        pos["pm"] = price
                else:
                    old = -pos["qty"]
                    pos["pm"] = (old * pos["pm"] + resid_s * price) / \
                        (old + resid_s)
                    pos["qty"] -= resid_s
                    b["swing_res"] -= fees
                    cls_bucket(b, _asset_class(tk))["swing_res"] -= fees
    return out


def _due_date(month: str) -> str:
    """Last business day of the FOLLOWING month (DARF vencimento).

    Weekend → previous Friday for the month END (vencimento never lands
    on a weekend; feriados are the user's to check — noted in the UI).
    """
    y, m = int(month[:4]), int(month[5:7])
    if m == 12:
        ny, nm = y + 1, 1
    else:
        ny, nm = y, m + 1
    # last day of next month: first day of the month AFTER it, minus 1
    if nm == 12:
        last = date(ny, 12, 31)
    else:
        last = date.fromordinal(date(ny, nm + 1, 1).toordinal() - 1)
    while last.weekday() >= 5:                    # Sat/Sun → back to Fri
        last = date.fromordinal(last.toordinal() - 1)
    return last.isoformat()


def _fmt_month(month: str) -> str:
    names = ["jan", "fev", "mar", "abr", "mai", "jun",
             "jul", "ago", "set", "out", "nov", "dez"]
    return f"{names[int(month[5:7]) - 1]}/{month[:4]}"


def _brl(v: float) -> str:
    return fmt_num(v, decimals=2)


def _brl_signed(v: float) -> str:
    """[v2.0.20] '+1.234,56' / '-500,00' / '0,00' — the signed form the
    client's signedHtml reads (positive → green, negative → red, zero →
    the default text color; the openai 2 + mistral K-B1 contract).
    """
    sign = "+" if v > 1e-9 else ("-" if v < -1e-9 else "")
    return f"{sign}{fmt_num(abs(v), decimals=2)}"


def _user_rows(user: dict, accounts: list[dict], txs: list[dict],
               sales_out: list[dict] | None = None) -> dict[str, Any]:
    """One user's month rows (CPF-level: all their accounts summed).

    [v2.1.4] ``sales_out`` — the optional memória-de-cálculo collector
    (one record per sale leg, all of the user's accounts; see
    _walk_account).

    [v2.1.5] openai 1 + deepseek + mistral BUG#1 + minimax F1 + claude
    — THE PER-USER ACCOUNT FILTER (the round's headline bug, proven by
    execution twice): the ``all`` scope passed EVERY user's accounts
    here and the walk summed the whole book into every user's month
    buckets — with 2+ users/CPFs each user's IR table, the 🔍 vendas
    drill-down, the DARF validation and the Painel's ⚠️ card read the
    combined numbers (the v2.0.19 ``acc_ids`` was the dead filter that
    was evidently meant to exist). The walk now keeps only the
    user's OWN accounts (an account with no titular belongs to no
    CPF — it reads in no one's IR).
    """
    uid = str(user.get("id") or "")
    accounts = [a for a in accounts
                if str(a.get("user_id") or "") == uid]
    buckets: dict[str, dict[str, dict[str, float]]] = {}
    per_account: dict[str, dict[str, dict[str, float]]] = {}
    user_by_id = {u["id"]: u for u in [user]}
    for acc in accounts:
        acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
        if not acc_txs:
            continue
        _u = user_by_id.get(acc.get("user_id")) or {}
        _label = " · ".join(x for x in (_u.get("name"), acc.get("name"))
                            if x)
        walked = _walk_account(acc_txs, sales=sales_out,
                               account=_label or (acc.get("name") or ""))
        per_account[acc["id"]] = walked
        for month, b in walked.items():
            m = buckets.setdefault(month, {"buy_vol": 0.0, "swing_vol": 0.0,
                                           "swing_res": 0.0, "day_vol": 0.0,
                                           "day_res": 0.0, "by_class": {}})
            for k in ("buy_vol", "swing_vol", "swing_res",
                      "day_vol", "day_res"):
                m[k] += b[k]
            # [v2.0.19] the per-class sub-buckets merge the same way
            for cls, cb in (b.get("by_class") or {}).items():
                mc = m["by_class"].setdefault(
                    cls, {"swing_vol": 0.0, "swing_res": 0.0,
                          "day_vol": 0.0, "day_res": 0.0})
                for k in mc:
                    mc[k] += cb[k]

    # [v2.1.6] mistral 3 — THE PER-CATEGORIA POOLS. The app's own note
    # says "Prejuízos swing e day trade são compensáveis só dentro da
    # mesma categoria (pools separados)" — the Receita rule: renda
    # variável (Ações/ETF/BDR) and FIIs (renda de fundos) each carry
    # their OWN loss pool, in swing AND in day trade. The old single
    # carry_s/carry_d let a FII swing loss offset an Ação swing gain
    # (and a FII day loss offset an Ação day gain) — understating the
    # DARF on the exact surface this user reconciles against the real
    # one. Two pool keys: "var" (Ações + ETF + BDR — one renda
    # variável pool) and "fii".
    carry_s: dict[str, float] = {"var": 0.0, "fii": 0.0}
    carry_d: dict[str, float] = {"var": 0.0, "fii": 0.0}
    # [v2.1.5] deepseek P2/F2 — the IRRF CREDIT carry: IRRF is an
    # anticipation, and the old max(0, tax − irrf) silently DISCARDED
    # the excess (a month with R$ 50 withheld against R$ 30 due lost
    # the R$ 20 credit — the next month's DARF read that much high).
    # The balances carry month to month, per category, and surface on
    # the row ("IRRF a compensar").
    irrf_credit_s = 0.0
    irrf_credit_d = 0.0
    # [v2.1.5] claude — the sub-R$ 10 DARF accumulation (per código
    # de receita): what one month defers, the next month's DARF of
    # the same code carries in.
    defer_in_s = 0.0
    defer_in_d = 0.0
    today = date.today()
    rows: list[dict[str, Any]] = []
    # [v2.0.20] the RAW per-class buckets keyed by month (the year
    # summaries + class_years aggregate from the raw floats — never the
    # rounded BR strings; keyed, so rows.reverse() can't misalign it).
    raw_by_month: dict[str, dict[str, dict[str, float]]] = {}
    for month in sorted(buckets):
        b = buckets[month]
        swing_vol = b["swing_vol"]
        swing_res = b["swing_res"]
        day_res = b["day_res"]
        # [v2.0.20] openai 2 — the R$ 20k/month exemption (Lei 11.033)
        # is AÇÕES-ONLY: the old month-wide swing_vol let FII/ETF/BDR
        # sales ride the exemption meant for the à-vista equity
        # market. The exempt slice reads the AÇÃO sub-bucket's own
        # volume; the other classes keep their own rules (their swing
        # results are taxed at 15% — the notes disclose the estimate).
        by_cls = b.get("by_class") or {}
        acao = by_cls.get("Ação") or {}
        acao_vol = acao.get("swing_vol", 0.0)
        acao_res = acao.get("swing_res", 0.0)
        exempt = acao_vol <= EXEMPT_LIMIT + 1e-9
        # [v2.1.5] deepseek P1 — the per-SLICE swing walk: each class
        # reads its own rate (Ação 15% · FII 20% · ETF/BDR 15%), a
        # slice's loss feeds the shared swing pool, a slice's gain is
        # taxed after the carry — in a FIXED order (Ação → FII →
        # outros) so the pool's consumption is deterministic. The
        # AÇÃO slice rides the R$ 20k exemption in an exempt month
        # (the loss stays compensable — the exemption forgives gains,
        # never losses).
        fii_res = (by_cls.get("FII") or {}).get("swing_res", 0.0)
        other_res = swing_res - acao_res - fii_res

        swing_taxable = 0.0
        swing_tax = 0.0
        carry_used_s = 0.0

        def _swing_slice(res: float, rate: float, exempt_gain: bool,
                         pool: str = "var") -> None:
            """One slice: loss → its own pool; gain → taxed at its own
            rate (after ITS OWN pool's carry) unless it rides the
            exemption. [v2.1.6] mistral 3 — the pool key is the
            categoria ("var" = Ações/ETF/BDR, "fii"): a FII loss never
            offsets an Ação gain (pools separados — the note's own
            words)."""
            nonlocal carry_s, carry_used_s, swing_taxable, swing_tax
            if res < -1e-9:
                carry_s[pool] += -res
                return
            if res <= 1e-9 or exempt_gain:
                return
            used = min(carry_s[pool], res)
            carry_s[pool] -= used
            carry_used_s += used
            swing_taxable += res - used
            swing_tax += rate * (res - used)

        _swing_slice(acao_res, SWING_RATE, exempt, "var")
        _swing_slice(fii_res, FII_RATE, False, "fii")
        _swing_slice(other_res, SWING_RATE, False, "var")

        # [v2.1.6] mistral 3 — the DAY pools split per categoria too
        # (the same "pools separados" note): a FII day-trade loss never
        # offsets an Ação day-trade gain, and a FII day-trade gain
        # taxes at the FII rate (20%) — the day-trade preferential
        # rate is ações-only. Day-trade FIIs are rare; the rule is the
        # rule.
        fii_day_res = (by_cls.get("FII") or {}).get("day_res", 0.0)
        var_day_res = day_res - fii_day_res
        day_taxable = 0.0
        day_tax = 0.0
        carry_used_d = 0.0
        for _d_res, _d_rate, _d_pool in ((var_day_res, DAY_RATE, "var"),
                                          (fii_day_res, FII_RATE, "fii")):
            if _d_res > 0:
                used = min(carry_d[_d_pool], _d_res)
                carry_d[_d_pool] -= used
                carry_used_d += used
                day_taxable += _d_res - used
                day_tax += _d_rate * (_d_res - used)
            elif _d_res < 0:
                carry_d[_d_pool] += -_d_res

        # IRRF estimates — swing withheld only from R$ 1,00/month; day
        # 1% per ACCOUNT on that account's positive day result.
        # [v2.1.1] mistral L-O2 — the 0.005% swing IRRF base EXCLUDES
        # FII: under the app's own v2.0.20 class model the FII slice
        # has no sale withholding (only Ação/ETF/BDR à-vista sales
        # carry it), so the old TOTAL swing_vol invented ~R$ 5 per
        # R$ 100k of FII sales a broker never withheld — and `due_s`
        # read that much low on the exact surface this user reconciles
        # against real DARFs.
        by_cls = b.get("by_class") or {}
        irrf_base = sum(
            (by_cls.get(cls) or {}).get("swing_vol", 0.0)
            for cls in ("Ação", "ETF", "BDR"))
        irrf_s_raw = round(irrf_base * SWING_IRRF, 2)
        irrf_s = irrf_s_raw if irrf_s_raw >= 1.0 else 0.0
        irrf_d = round(sum(
            max(0.0, w.get(month, {}).get("day_res", 0.0)) * DAY_IRRF
            for w in per_account.values()), 2)

        # [v2.1.5] deepseek P2 — the IRRF credit applies BEFORE the
        # max(0, …): what the month's withholdings (plus the carried
        # credit) exceed becomes NEXT month's credit, never a silent
        # zero.
        due_s = swing_tax - irrf_s - irrf_credit_s
        if due_s < 0.0:
            irrf_credit_s = -due_s
            due_s = 0.0
        else:
            irrf_credit_s = 0.0
        due_d = day_tax - irrf_d - irrf_credit_d
        if due_d < 0.0:
            irrf_credit_d = -due_d
            due_d = 0.0
        else:
            irrf_credit_d = 0.0
        # [v2.1.5] claude — the sub-R$ 10 accumulation, per código: a
        # due DARF under R$ 10,00 defers into the next month (December
        # pays whatever accumulated — the year's last DARF).
        _is_dec = str(month)[5:7] == "12"
        due_s += defer_in_s
        due_d += defer_in_d
        deferred_s = deferred_d = 0.0
        if 0.005 < due_s < DARF_MIN and not _is_dec:
            deferred_s = due_s
            due_s = 0.0
        if 0.005 < due_d < DARF_MIN and not _is_dec:
            deferred_d = due_d
            due_d = 0.0
        darfs = []
        if due_s > 0.005:
            darfs.append({"code": DARF_SWING, "value": round(due_s, 2),
                          "value_br": _brl(due_s)})
        if due_d > 0.005:
            darfs.append({"code": DARF_DAY, "value": round(due_d, 2),
                          "value_br": _brl(due_d)})
        in_progress = (today.strftime("%Y-%m") == month)
        # [v2.1.5] the user's ask — the "Previsão de DARF do mês em
        # curso": the in-progress month carries the running exemption
        # margin (how much MORE in AÇÃO swing sales fits under the
        # R$ 20k Lei 11.033 ceiling before the month's stock gains lose
        # the exemption — "se vender até R$ X até o fim do mês",
        # both halves of the number the IR walk already computes).
        exempt_margin = (round(max(0.0, EXEMPT_LIMIT - acao_vol), 2)
                         if in_progress else None)
        # [v2.0.19] The DARF-attention flag (the roadmap item): 🚨 for
        # a due DARF whose vencimento already passed (check payment —
        # the app has no DARF-receipt anywhere), ⏰ for one inside the
        # next 10 days.
        darf_attention = None
        if due_s > 0.005 or due_d > 0.005:
            try:
                venc = date.fromisoformat(_due_date(month))
                days = (venc - today).days
                if days < 0:
                    darf_attention = "overdue"
                elif days <= 10:
                    darf_attention = "soon"
            except ValueError:
                pass

        # [v2.0.19] The per-class sub-buckets (the roadmap's "gains by
        # month and asset class") — rounded, BR-formatted, the same
        # four counters the month totals read. [v2.0.20] the RESULT
        # cells are SIGNED (the client's signedHtml reads green/red/
        # default off the leading sign — the positive used to fall
        # into the neutral else-branch of the color test).
        by_class = {
            cls: {"swing_vol_br": _brl(cb["swing_vol"]),
                  "swing_res_br": _brl_signed(cb["swing_res"]),
                  "day_vol_br": _brl(cb["day_vol"]),
                  "day_res_br": _brl_signed(cb["day_res"])}
            for cls, cb in sorted((b.get("by_class") or {}).items())
        }
        raw_by_month[month] = b.get("by_class") or {}

        rows.append({
            "darf_attention": darf_attention,
            "by_class": by_class,
            "month": month,
            "month_br": _fmt_month(month),
            "buy_vol": round(b["buy_vol"], 2),
            "buy_vol_br": _brl(b["buy_vol"]),
            "swing_vol": round(swing_vol, 2),
            "swing_vol_br": _brl(swing_vol),
            # [v2.0.20] the AÇÃO slice rides the row: the exempt flag
            # is Ações-only and the client discloses it (the 🛡️ flag
            # tooltip names the R$ 20k of AÇÃO sales).
            "acao_vol": round(acao_vol, 2),
            "acao_vol_br": _brl(acao_vol),
            "swing_res": round(swing_res, 2),
            "swing_res_br": _brl_signed(swing_res),
            "exempt": exempt,
            "swing_taxable": round(swing_taxable, 2),
            "swing_tax": round(swing_tax, 2),
            "swing_tax_br": _brl(swing_tax),
            "carry_used_s": round(carry_used_s, 2),
            "day_vol": round(b["day_vol"], 2),
            "day_vol_br": _brl(b["day_vol"]),
            "day_res": round(day_res, 2),
            "day_res_br": _brl_signed(day_res),
            "day_tax": round(day_tax, 2),
            # [v2.0.19] the taxable BASE rides the row too (the year
            # summary reads it).
            "day_taxable": round(day_taxable, 2),
            "day_tax_br": _brl(day_tax),
            "carry_used_d": round(carry_used_d, 2),
            "irrf_s": irrf_s, "irrf_s_br": _brl(irrf_s),
            "irrf_d": irrf_d, "irrf_d_br": _brl(irrf_d),
            "due_s": round(due_s, 2), "due_s_br": _brl(due_s),
            "due_d": round(due_d, 2), "due_d_br": _brl(due_d),
            "due_total": round(due_s + due_d, 2),
            "due_total_br": _brl(due_s + due_d),
            # [v2.1.5] the IRRF credit balance AFTER the month (the
            # withheld-in-excess the next month's DARF discounts).
            "irrf_credit_s": round(irrf_credit_s, 2),
            "irrf_credit_d": round(irrf_credit_d, 2),
            "irrf_credit": round(irrf_credit_s + irrf_credit_d, 2),
            "irrf_credit_br": (_brl(irrf_credit_s + irrf_credit_d)
                               if irrf_credit_s + irrf_credit_d > 0.005
                               else None),
            # [v2.1.5] the sub-R$ 10 accumulation reads on the row:
            # what THIS month deferred (no DARF — accumulates) and
            # whether the month's DARF carries a prior month's rest.
            "deferred_s": round(deferred_s, 2),
            "deferred_d": round(deferred_d, 2),
            "deferred_br": (_brl(deferred_s + deferred_d)
                            if deferred_s + deferred_d > 0.005 else None),
            "defer_in_br": (_brl(defer_in_s + defer_in_d)
                            if defer_in_s + defer_in_d > 0.005 else None),
            "no_darf_note": (
                "sem DARF — acumula (o mínimo é R$ 10,00 por código; "
                "soma no DARF do mês seguinte)"
                if deferred_s + deferred_d > 0.005 else None),
            # [v2.1.5] the in-progress month's exemption margin (the
            # "se vender até R$ X" read; None outside the running
            # month).
            "exempt_margin": exempt_margin,
            "exempt_margin_br": (_brl(exempt_margin)
                                 if exempt_margin is not None else None),
            "carry_after": round(sum(carry_s.values()) + sum(carry_d.values()), 2),
            "carry_s_after": round(sum(carry_s.values()), 2),
            "carry_s_after_br": _brl(sum(carry_s.values())),
            "carry_d_after": round(sum(carry_d.values()), 2),
            "carry_d_after_br": _brl(sum(carry_d.values())),
            "due_date": _due_date(month),
            "in_progress": in_progress,
            "darfs": darfs,
        })
        # [v2.1.5] claude — what this month deferred under the R$ 10
        # minimum rides into the next month's DARFs (the loop walks
        # months in order).
        defer_in_s = deferred_s
        defer_in_d = deferred_d

    # [v2.0.19] NEWEST FIRST (the user's ask — "Mês sorts from oldest
    # to newer, should be the opposite"): the ledger reads better
    # latest-month-on-top, and the default view is what the click-sort
    # would do first anyway.
    rows.reverse()

    # [v2.0.19] The YEAR summaries (the roadmap's "R$ 20k/month
    # exempt-sale running total"): per calendar year — total vendas
    # swing, how much landed in EXEMPT months (vendas <= R$ 20k) with
    # their RESULT (the money the exemption kept tax-free), the taxed
    # result, IR+day a pagar and the pending DARFs. ESTIMATES.
    # [v2.0.20] the exemption is AÇÕES-ONLY (see the month loop): the
    # exempt buckets read the AÇÃO slice — exempt_vol is the year's
    # Ação sales inside exempt months and exempt_res the positive AÇÃO
    # results the exemption kept tax-free.
    years: dict[str, dict[str, float]] = {}
    for m in rows:
        y = str(m["month"])[:4]
        y_ = years.setdefault(y, {
            "year": y,
            "months": 0, "exempt_months": 0,
            "swing_vol": 0.0, "exempt_vol": 0.0,
            "exempt_res": 0.0, "swing_taxable": 0.0,
            "day_taxable": 0.0, "due_total": 0.0,
            "irrf": 0.0, "open_darfs": 0})
        y_["months"] += 1
        y_["swing_vol"] += m["swing_vol"]
        if m["exempt"]:
            y_["exempt_months"] += 1
            y_["exempt_vol"] += m["acao_vol"]
            # the AÇÃO slice's own positive result — the money the
            # R$ 20k exemption kept tax-free (the non-Ação slice is
            # taxed even in an exempt month).
            acao_res_y = (raw_by_month.get(m["month"], {})
                          .get("Ação") or {}).get("swing_res", 0.0)
            y_["exempt_res"] += max(0.0, acao_res_y)
        y_["swing_taxable"] += m["swing_taxable"]
        y_["day_taxable"] += m["day_taxable"]
        y_["due_total"] += m["due_total"]
        y_["irrf"] += (m["irrf_s"] or 0.0) + (m["irrf_d"] or 0.0)
        if m["darfs"]:
            y_["open_darfs"] += len(m["darfs"])
    year_rows = []
    for y in sorted(years, reverse=True):
        y_ = years[y]
        year_rows.append({
            **{k: v for k, v in y_.items() if k != "year"},
            "year": y,
            "swing_vol_br": _brl(y_["swing_vol"]),
            "exempt_vol_br": _brl(y_["exempt_vol"]),
            "exempt_res_br": _brl_signed(y_["exempt_res"]),
            "swing_taxable_br": _brl(y_["swing_taxable"]),
            "day_taxable_br": _brl(y_["day_taxable"]),
            "due_total_br": _brl(y_["due_total"]),
            "irrf_br": _brl(y_["irrf"]),
        })

    # [v2.0.20] mistral K-S1 + K-B1 — the per-class YEAR aggregates,
    # pre-formatted and SIGNED server-side (the client used to re-parse
    # the PT-BR strings and re-sum month-by-month roundings, and the
    # unsigned positives rendered neutral). One entry per calendar year
    # PLUS a "total" (the whole-history aggregate the Tudo view reads):
    # the client never does math — it picks the selected year's block.
    class_years: dict[str, dict[str, dict[str, float]]] = {"total": {}}
    for m in rows:
        y = str(m["month"])[:4]
        class_years.setdefault(y, {})
        for cls, cb in (raw_by_month.get(m["month"]) or {}).items():
            slots = (class_years[y].setdefault(
                cls, {"swing_vol": 0.0, "swing_res": 0.0,
                      "day_vol": 0.0, "day_res": 0.0}),
                     class_years["total"].setdefault(
                cls, {"swing_vol": 0.0, "swing_res": 0.0,
                      "day_vol": 0.0, "day_res": 0.0}))
            for slot in slots:
                for k in ("swing_vol", "swing_res", "day_vol", "day_res"):
                    slot[k] += cb.get(k, 0.0)
    class_out: dict[str, dict[str, dict[str, Any]]] = {
        y: {cls: {"swing_vol_br": _brl(s["swing_vol"]),
                  "swing_res_br": _brl_signed(s["swing_res"]),
                  "day_vol_br": _brl(s["day_vol"]),
                  "day_res_br": _brl_signed(s["day_res"])}
            for cls, s in sorted(clss.items())}
        for y, clss in class_years.items()}
    available_years = sorted(years, reverse=True)
    # [v2.1.0] mistral — the "Prejuízos a compensar" saldo HOJE strip:
    # the pools are the engine's most valuable state and today only
    # appear scattered as carry_after cells. The FINAL carry_s/carry_d
    # (the pools after the last month walked — computed BEFORE the
    # year filter in ir_report, so a filtered view still reads the
    # true balance) are the one-glance answer.
    # [v2.1.6] mistral 3 — the pools are per-categoria now; the saldo
    # strip still reads one line per kind (swing/day), the sums of
    # their pools, with the split surfaced for the curious tooltip.
    _cs_total = sum(carry_s.values())
    _cd_total = sum(carry_d.values())
    return {"user_id": user.get("id"), "user_name": user.get("name"),
            "months": rows, "years": year_rows,
            "carry_now": {
                "swing": round(_cs_total, 2),
                "day": round(_cd_total, 2),
                "total": round(_cs_total + _cd_total, 2),
                "swing_br": _brl(_cs_total),
                "day_br": _brl(_cd_total),
                "total_br": _brl(_cs_total + _cd_total),
                # the per-categoria split (pools separados — the note's
                # own words; a FII prejuízo never offset an Ação gain)
                "swing_var": round(carry_s["var"], 2),
                "swing_fii": round(carry_s["fii"], 2),
                "day_var": round(carry_d["var"], 2),
                "day_fii": round(carry_d["fii"], 2),
                "any": bool(_cs_total > 0.005 or _cd_total > 0.005),
            },
            "class_years": class_out,
            "available_years": available_years}


def ir_report(scope: str, year: str = "") -> dict[str, Any]:
    """The GET /ir payload for 'all' | 'user:<id>' | 'account:<id>'.

    [v2.0.19] ``year`` ('' = every year, or 'YYYY') filters the month
    rows to one calendar year (the user's ask — the same Tudo/ano
    selector the 🪙 Proventos events table got); the year summaries
    always ride the payload (they cover the filtered set when a year
    is picked, the whole history when not).

    [v2.0.20] openai 7 — ``available_years`` rides the payload computed
    from the UNFILTERED months: the selector used to derive its years
    from the already-filtered rows, so picking 2026 dropped every
    other year from the dropdown (the Proventos selector's known-good
    pattern, mirrored here).
    """
    from webui.services.portfolio import portfolio_service
    snap = portfolio_service()._snapshot()          # same-package read

    partial = None
    if scope.startswith("account:"):
        aid = scope[8:]
        acc = next((a for a in snap["accounts"] if a.get("id") == aid),
                   None)
        if acc is None:
            return {"ok": False, "_error": "Conta não encontrada."}
        accounts = [acc]
        partial = acc.get("name") or ""
    elif scope.startswith("user:"):
        uid = scope[5:]
        accounts = [a for a in snap["accounts"] if a.get("user_id") == uid]
    else:
        accounts = list(snap["accounts"])

    user_ids: list[str] = []
    for a in accounts:
        uid = a.get("user_id") or ""
        if uid not in user_ids:
            user_ids.append(uid)
    users = [u for u in snap["users"] if u.get("id") in user_ids]

    out_users = [_user_rows(u, accounts, snap["txs"]) for u in users]
    # [v2.0.20] the dropdown's years — computed BEFORE the filter.
    available_years = sorted({y for u in out_users
                              for y in (u.get("available_years") or [])},
                             reverse=True)
    year = (year or "").strip()
    if year.isdigit() and len(year) == 4:
        out_users = [{
            **u,
            "months": [m for m in u["months"]
                       if str(m["month"]).startswith(year)],
            "years": [y for y in (u.get("years") or [])
                      if str(y.get("year")) == year],
            # the FILTERED class block (the Tudo view reads "total")
            "class_years": {"total": (u.get("class_years") or {})
                            .get("total", {})},
        } for u in out_users]
    out_users = [u for u in out_users if u["months"]]
    return {
        "ok": True,
        "scope": scope,
        "year": year if (year.isdigit() and len(year) == 4) else "",
        "partial_account": partial,
        "users": out_users,
        "available_years": available_years,
        "notes": [
            "Estimativas — a isenção e a alíquota aplicam-se às AÇÕES "
            "(mercado à vista + fracionário); FII, ETF e BDR têm regras "
            "próprias (a quebra por classe mostra o que é o quê; as "
            "regras são suas de conferir).",
            "Isenção (AÇÕES): vendas swing de ações até R$ 20.000,00/mês "
            "— o resultado swing positivo das ações fica isento "
            "(perdas continuam compensáveis); as OUTRAS classes seguem "
            "suas próprias alíquotas no swing (estimativa: FII 20% · "
            "ETF/BDR 15%).",
            "IRRF swing estimado em 0,005% das vendas (retido a partir "
            "de R$ 1,00/mês); IRRF day trade em 1% do resultado day "
            "positivo por conta — confira os extratos. O IRRF que "
            "exceder o imposto do mês é CRÉDITO: carrega para o mês "
            "seguinte (a linha do mês mostra o saldo a compensar).",
            "DARFs abaixo de R$ 10,00 não são pagos — acumulam no DARF "
            "do mês seguinte (mínimo por código de receita; dezembro "
            "paga o que sobrou).",
            "Prejuízos são compensáveis só dentro do mesmo TIPO (swing × "
            "day trade) e da mesma CATEGORIA (ações/ETF/BDR × FII — "
            "pools separados, mês a mês).",
            "Vencimento: último dia útil do mês seguinte (ESTIMADO — "
            "feriados não considerados, confira o calendário). DARF "
            "6015 = swing · 6120 = day trade.",
            "Vendas a descoberto com short ainda aberto não geram "
            "resultado realizado aqui (cobertura futura).",
        ],
    }


# ── [v2.1.4] THE MEMÓRIA DE CÁLCULO POR VENDA ───────────────────────────────
# The roadmap item (openai's review pick) the user asked for this round:
# "a drill-down from each IR month to EVERY sale (ticker, BDI class,
# day/swing, qty, avg cost, proceeds, fees, realized, IRRF, loss carry)
# + a CSV export — reconcile the estimate against the broker notes."

def ir_detail(scope: str, month: str) -> dict[str, Any]:
    """The per-sale drill-down of ONE month (the IR table's 🔍 vendas).

    Same replay semantics as ir_report (the very same walk, the sales
    collector riding the exact branches that update the month buckets —
    the drill-down and the table can never disagree). Per user: the
    month's own aggregate row (for the reconciliation header) + one
    record per sale leg. IRRF is per-row ESTIMATED (the month gates —
    the R$ 1,00 minimum on swing, the per-account positive day result
    — are aggregate rules; the notes disclose it); a negative realized
    feeds the month's loss-carry pool (the row carries the negative
    part; the month row above carries the pool walk).
    """
    import re as _re
    if not _re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month or ""):
        return {"ok": False, "_error": "Mês inválido — use AAAA-MM."}
    from webui.services.portfolio import portfolio_service
    snap = portfolio_service()._snapshot()

    partial = None
    if scope.startswith("account:"):
        aid = scope[8:]
        acc = next((a for a in snap["accounts"] if a.get("id") == aid),
                   None)
        if acc is None:
            return {"ok": False, "_error": "Conta não encontrada."}
        accounts = [acc]
        partial = acc.get("name") or ""
    elif scope.startswith("user:"):
        uid = scope[5:]
        accounts = [a for a in snap["accounts"]
                    if a.get("user_id") == uid]
    else:
        accounts = list(snap["accounts"])

    user_ids: list[str] = []
    for a in accounts:
        uid = a.get("user_id") or ""
        if uid not in user_ids:
            user_ids.append(uid)
    users = [u for u in snap["users"] if u.get("id") in user_ids]

    def _qty_br(v: float) -> str:
        return fmt_num(v, decimals=0) if float(v).is_integer() \
            else fmt_num(v, decimals=2)

    out_users: list[dict[str, Any]] = []
    for u in users:
        sales: list[dict] = []
        rows = _user_rows(u, accounts, snap["txs"], sales_out=sales)
        month_row = next((m for m in rows.get("months") or []
                          if str(m.get("month")) == month), None)
        legs = [s for s in sales if str(s.get("date") or "")[:7] == month]
        legs.sort(key=lambda s: (s.get("date") or "", s.get("ticker") or "",
                                 s.get("kind") or "", s.get("account") or ""))
        out_sales = []
        for i, s in enumerate(legs):
            realized = float(s.get("realized") or 0.0)
            out_sales.append({
                "n": i + 1,
                "date_br": _fmt_date(str(s.get("date"))),
                "ticker": s.get("ticker") or "",
                "class": s.get("class") or "Ação",
                "kind": "Day trade" if s.get("kind") == "day" else "Swing",
                "qty_br": _qty_br(float(s.get("qty") or 0.0)),
                "avg_cost_br": "R$ " + fmt_num(
                    float(s.get("avg_cost") or 0.0), decimals=4),
                "avg_price_br": "R$ " + fmt_num(
                    float(s.get("avg_price") or 0.0), decimals=4),
                "proceeds_br": _brl(float(s.get("proceeds") or 0.0)),
                "fees_br": _brl(float(s.get("fees") or 0.0)),
                "realized_br": _brl_signed(realized),
                "irrf_br": (_brl(float(s.get("irrf") or 0.0))
                            if (s.get("irrf") or 0) > 0 else "—"),
                # the negative realized feeds the month's loss pool
                "carry_br": (_brl(realized) if realized < -0.005 else "—"),
                "uncovered_br": (_qty_br(float(s.get("uncovered") or 0.0))
                                 if s.get("uncovered") else None),
                "account": s.get("account") or "—",
            })
        out_users.append({
            "user_id": u.get("id"), "user_name": u.get("name"),
            "month_row": month_row, "sales": out_sales})
    n_sales = sum(len(u["sales"]) for u in out_users)
    return {
        "ok": True, "scope": scope, "month": month,
        "month_br": _fmt_month(month), "partial_account": partial,
        "users": out_users,
        "notes": [
            "Cada linha é uma VENDA (a perna casada do day trade aparece "
            "como «Day trade» — o custo é a própria compra do dia; a "
            "perna swing lê o custo médio na data).",
            "IRRF estimado POR LINHA: swing 0,005% do valor da venda "
            "(Ação/ETF/BDR — a retenção de FII não existe; o mínimo de "
            "R$ 1,00/mês é uma regra do mês somado) · day 1% do resultado "
            "POSITIVO do dia (por conta — confira a nota).",
            "Uma venda além da posição coberta lê a parcela sem "
            "cobertura como a descoberto: o resultado realizado é só a "
            "parte coberta (a descoberta aguarda a futura recompra).",
            "Resultado negativo alimenta o pool de prejuízo da categoria "
            "no mês (a compensação é mensal, na tabela acima).",
        ],
        "sales_total": n_sales,
    }


# ── [v2.1.4] THE DARF FULL LIFECYCLE — the status ladder ────────────────────
# The user's ask (the roadmap item's open half): "the payment STATUS
# ladder (aguardando · pago parcialmente · divergência · vencido), the
# ACTUAL paid amount + date + reference, the difference vs the
# estimate, and the receipt attachment". The status is DERIVED, never
# stored: the estimate (the IR walk) and the recorded payments (the
# registry) decide it together.

def darf_month_status(estimate: float, due_date_iso: str,
                      paid_total: float, paid_flag: bool,
                      today_iso: str) -> dict[str, Any]:
    """One month's payment status — the ladder + the paid/remaining
    trio (all the dialog and the ⚠️ card read from here).

    pago            — the payments cover the estimate (tolerance) or
                      the v2.1.1 ✓ flag marked it (a paid month never
                      alarms — the v2.1.1 contract, kept);
    divergência     — paid BEYOND the estimate (the actual disagrees —
                      juros/multa or a wrong estimate; the dialog
                      exists to set the record straight);
    pago parcialmente — something paid, the rest open;
    vencido         — vencimento passed and NOTHING paid (the alarm);
    aguardando      — nothing paid, vencimento still ahead.
    """
    estimate = float(estimate or 0.0)
    tol = max(0.05, abs(estimate) * 0.005)
    if paid_flag or (paid_total > 0
                     and abs(paid_total - estimate) <= tol):
        status = "pago"
    elif paid_total > estimate + tol:
        status = "divergencia"
    elif paid_total > 0:
        status = "parcial"
    elif (due_date_iso or "") < today_iso:
        status = "vencido"
    else:
        status = "aguardando"
    overdue = (status != "pago") and ((due_date_iso or "") < today_iso)
    return {
        "status": status,
        "paid": round(paid_total, 2),
        # [v2.1.5] claude — a ✓-flagged month (the v2.1.1 legacy
        # override) reads remaining 0: the old cell kept "faltando
        # R$ 60" on a month the user marked paid, contradicting the
        # status right beside it.
        "remaining": round(0.0 if paid_flag
                            else max(0.0, estimate - paid_total), 2),
        "diff": round(paid_total - estimate, 2),
        "overdue": overdue,
    }


def attach_darf_payments(rep: dict[str, Any],
                         paid_by_user: dict[Any, set[str]],
                         payments: dict[tuple[Any, str], list[dict]],
                         today_iso: str = "") -> dict[str, Any]:
    """Attach the DARF lifecycle read to every month row of an
    ir_report payload: the derived ``darf_status`` block + the public
    ``darf_payments`` records (the 💳 dialog reads them). Shared by
    the GET /ir route and the Painel's ⚠️ DARF card (one derivation,
    two surfaces — they can never disagree)."""
    today_iso = today_iso or date.today().isoformat()
    for u in rep.get("users") or []:
        paid = paid_by_user.get(u.get("user_id")) or set()
        for m in u.get("months") or []:
            month = str(m.get("month") or "")
            pay_list = payments.get((u.get("user_id"), month)) or []
            est = float(m.get("due_total") or 0.0)
            paid_total = math.fsum(
                (float(p.get("amount")) if p.get("amount") is not None
                 else est) for p in pay_list)
            m["darf_status"] = darf_month_status(
                est, str(m.get("due_date") or ""), paid_total,
                month in paid, today_iso)
            m["darf_paid"] = m["darf_status"]["status"] == "pago"
            # [v2.1.5] deepseek V9 — the month's OWN attention flag
            # (computed inside _user_rows, before the registry existed)
            # must not out-shout the payment ladder: a paid month
            # never reads 🚨/⏰ (the ⚠️ card and the IR table both
            # read this field).
            if m["darf_paid"]:
                m["darf_attention"] = None
            m["darf_payments"] = [{
                "id": str(p.get("id") or ""),
                "amount": p.get("amount"),
                "amount_br": (_brl(float(p["amount"]))
                              if p.get("amount") is not None else None),
                "date_br": (_fmt_date(str(p.get("date")))
                            if p.get("date") else "—"),
                "reference": str(p.get("reference") or ""),
                "note": str(p.get("note") or ""),
                "receipt": ({"label": str((p.get("receipt") or {})
                                         .get("label") or "comprovante"),
                             "file": str((p.get("receipt") or {})
                                         .get("file") or "")}
                            if p.get("receipt") else None),
            } for p in pay_list]
    return rep
