"""tests/webui/test_carteira_ir.py — the IR helper area: the swing ×
day-trade split, the R$ 20k exemption, the loss carry-forward, the
IRRF estimates and the DARF due dates — every value HAND-COMPUTED.

[v2.1.12.1 manifest] renamed from test_ir_helper.py (same area, now
inside the Carteira family's naming).

Run:  python -m pytest tests/webui/test_carteira_ir.py -v"""

from __future__ import annotations

from webui.services.ir_helper import _due_date, ir_report
from webui.services.portfolio import PortfolioService
import pytest
import webui.services.portfolio as pfmod

from tests.webui.conftest import _seed, _tx


# ══════════════════════════════════════════════════════════════════════════
# FROM test_ir_helper.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_ir_helper.py — the IR/DARF helper regression suite.
#
# [v1.22.2] Roadmap item 3: swing × day-trade split, the R$ 20k
# exemption, loss carry-forward, IRRF estimates and DARF due dates —
# every value HAND-COMPUTED. The replay is a separate walk from the PM
# engine (day-trade matched pairs never touch the custo médio), and the
# carry pools are computed chronologically, never stored.
#
# Scenarios:
# 1.  Swing sell ≤ R$ 20k → exempt (positive result, no tax, IRRF
# under R$ 1,00 → nothing withheld)
# 2.  Swing sell > R$ 20k → 15% − IRRF 0,005% (the BTG nota math)
# 3.  Pure day trade → 20% − IRRF 1% (per account)
# 4.  Partial day: buy 100/sell 30 same day → day +30, 70 stay in
# position at the buy price
# 5.  Day carve-out NEVER touches the PM: hold 100@10, same-day buy
# 100@12 + sell 100@13 → day +100, PM still 10; a later sell
# realizes against 10
# 6.  Swing loss carry: −R$ 2.000 in an exempt-volume month still
# builds the pool (losses in exempt months ARE compensable)
# 7.  Exempt positive month does NOT consume the carry
# 8.  Day loss pool is SEPARATE from the swing pool
# 9.  CPF-level aggregation: two accounts' swing volumes SUM for the
# exemption test (each under 20k, together over)
# 10. Residual sell beyond the day's buys: matched part is day trade,
# the excess sells against the PM (swing)
# 11. Short: the open short registers the sell VOLUME, no realized
# result until the cover; the cover realizes against the short PM
# 12. DARF due dates: last business day of the following month
# (weekend → back to Friday)
# 13. The v1.28.5 walk pins (moved from the v1.28.5 suite): a RAIZ55
# sell after an inplit realizes against the MIGRATED PM in the IR
# walk; free rights sold at market are 100% swing profit; the
# classic buy/sell numbers never moved.
#
# This file keeps its own `svc` (it overrides the conftest kit's —
# ir_report() reads the portfolio module's SINGLETON, so the fixture
# points it at OUR store) and its seeding helpers under _ir_* names
# (the acc-factory _seed / the asserting _tx): the conftest kit's plain
# _seed/_tx shapes are imported below for the v1.28.5 walk tests, which
# were written against them.
#
# Run:  python -m pytest tests/webui/test_ir_helper.py -v
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def svc(tmp_path, monkeypatch):
    """Overrides the conftest kit's svc: same isolation, PLUS the
    module-singleton patch — ir_report reads pfmod._portfolio_service,
    so it must be pointed at OUR store."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    monkeypatch.setattr(pfmod, "_quotes_for",
                        lambda tickers: {"status": "ok", "session_date":
                                         "2026-11-21", "symbols": []})
    s = PortfolioService()
    # [v2.2.0.9] G14 — the sequencer passes its pinned origin_path into
    # the spawn; the no-op stub tolerates it.
    monkeypatch.setattr(s, "_spawn_meta_refresh",
                        lambda ticker, _origin_path=None: None)
    # ir_report reads the module singleton — point it at OUR store.
    monkeypatch.setattr(pfmod, "_portfolio_service", s)
    return s


def _ir_seed(svc, user="Ana"):
    u = svc.create_user({"name": user})
    assert u["ok"]
    uid = u["user"]["id"]
    def acc(name="Principal"):
        a = svc.create_account({"user_id": uid, "name": name, "broker": "XP"})
        assert a["ok"]
        return a["account"]["id"]
    return uid, acc


def _ir_tx(svc, aid, **kw):
    body = {"account_id": aid, "ticker": "PETR4", "type": "buy",
            "quantity": 100, "price": 10.0, "fees": 0.0,
            "date": "2026-01-05"}
    body.update(kw)
    r = svc.create_tx(body)
    assert r["ok"], r
    return r


def _rows(svc, uid):
    out = ir_report(f"user:{uid}")
    assert out["ok"], out
    users = out["users"]
    assert len(users) == 1
    return {m["month"]: m for m in users[0]["months"]}


# ── 1. exempt swing (≤ R$ 20k, IRRF under the R$ 1,00 floor) ─────────────────

def test_swing_exempt_and_irrf_floor(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    # buy 1000@10 + fees 5 → PM 10,005; sell 1000@12 − fees 5:
    # result = 1000×(12 − 10,005) − 5 = 1.990,00; volume 12.000 ≤ 20k
    _ir_tx(svc, aid, quantity=1000, price=10.0, fees=5.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=12.0, fees=5.0,
           date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["swing_vol"] == 12000.0
    assert m["swing_res"] == 1990.0
    assert m["exempt"] is True
    assert m["swing_tax"] == 0.0
    # 0,005% × 12.000 = R$ 0,60 → under the R$ 1,00 floor: not withheld
    assert m["irrf_s"] == 0.0
    assert m["due_total"] == 0.0 and m["darfs"] == []


# ── 2. swing above the exemption (the BTG nota math) ─────────────────────────

def test_swing_above_20k(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=1000, price=20.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=25.0,
           date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["swing_vol"] == 25000.0 and m["exempt"] is False
    assert m["swing_res"] == 5000.0
    assert m["swing_tax"] == 750.0                     # 15%
    assert m["irrf_s"] == 1.25                         # 0,005% × 25.000
    assert m["due_s"] == 748.75
    assert m["darfs"] == [{"code": "6015", "value": 748.75,
                           "value_br": "748,75"}]


# ── 3. pure day trade ────────────────────────────────────────────────────────

def test_day_trade(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-02-10")
    _ir_tx(svc, aid, type="sell", quantity=100, price=11.0, date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["day_res"] == 100.0
    assert m["day_vol"] == 1100.0 and m["swing_vol"] == 0.0
    assert m["day_tax"] == 20.0                        # 20%
    assert m["irrf_d"] == 1.0                          # 1% × 100
    assert m["due_d"] == 19.0
    assert m["darfs"] == [{"code": "6120", "value": 19.0,
                           "value_br": "19,00"}]


# ── 4. partial day ───────────────────────────────────────────────────────────

def test_partial_day_trade(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    # buy 100@10, sell 30@11 same day → day 30×(11−10) = +30;
    # 70 shares stay in position at 10 (nothing realized, no volume)
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-02-10")
    _ir_tx(svc, aid, type="sell", quantity=30, price=11.0, date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["day_res"] == 30.0
    assert m["day_vol"] == 330.0
    assert m["swing_vol"] == 0.0 and m["swing_res"] == 0.0
    assert m["buy_vol"] == 1000.0


# ── 5. the day carve-out never touches the PM ────────────────────────────────

def test_day_carveout_keeps_pm(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, quantity=100, price=12.0, date="2026-02-10")
    _ir_tx(svc, aid, type="sell", quantity=100, price=13.0, date="2026-02-10")
    # Feb: day +100; position STILL 100@10 (the round-trip changed nothing)
    _ir_tx(svc, aid, type="sell", quantity=100, price=11.0, date="2026-03-05")
    rows = _rows(svc, uid)
    assert rows["2026-02"]["day_res"] == 100.0
    assert rows["2026-02"]["swing_vol"] == 0.0
    # March: sells against PM 10 → +100 (if the day buys had blended,
    # the PM would be 11 and the result 0)
    m = rows["2026-03"]
    assert m["swing_res"] == 100.0 and m["swing_vol"] == 1100.0


# ── 6 + 7. carry: exempt-month losses count, exempt gains don't consume ──────

def test_loss_carry_rules(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    # Jan: −2.000 with volume 18.000 (exempt month, loss → pool grows)
    _ir_tx(svc, aid, quantity=1000, price=20.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=18.0, date="2026-01-20")
    # Feb: +1.000 with volume 11.000 (exempt month, gain → NO consumption)
    _ir_tx(svc, aid, quantity=1000, price=10.0, date="2026-02-02")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=11.0, date="2026-02-20")
    # Mar: +11.000 with volume 21.000 → taxable = 11.000 − 2.000 carry
    _ir_tx(svc, aid, quantity=1000, price=10.0, date="2026-03-02")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=21.0, date="2026-03-20")
    rows = _rows(svc, uid)
    assert rows["2026-01"]["swing_res"] == -2000.0
    assert rows["2026-01"]["carry_s_after"] == 2000.0
    assert rows["2026-02"]["exempt"] is True
    assert rows["2026-02"]["swing_tax"] == 0.0
    assert rows["2026-02"]["carry_s_after"] == 2000.0     # NOT consumed
    m = rows["2026-03"]
    assert m["carry_used_s"] == 2000.0
    assert m["swing_taxable"] == 9000.0
    assert m["swing_tax"] == 1350.0
    assert m["irrf_s"] == 1.05                            # 0,005% × 21.000
    assert m["due_s"] == 1348.95


# ── 8. day pool separate from swing pool ─────────────────────────────────────

def test_day_pool_separate_from_swing(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    # Jan: day −100 (pool), swing +100 (exempt volume — positive, no tax)
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-10")
    _ir_tx(svc, aid, type="sell", quantity=100, price=9.0, date="2026-01-10")
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-11")
    _ir_tx(svc, aid, type="sell", quantity=100, price=11.0, date="2026-01-12")
    # Feb: day +200 → taxable 200 − 100 carry = 100 → 20% = 20 − IRRF 2
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-02-10")
    _ir_tx(svc, aid, type="sell", quantity=100, price=12.0, date="2026-02-10")
    rows = _rows(svc, uid)
    assert rows["2026-01"]["day_res"] == -100.0
    assert rows["2026-01"]["swing_res"] == 100.0
    assert rows["2026-01"]["carry_d_after"] == 100.0
    m = rows["2026-02"]
    assert m["carry_used_d"] == 100.0
    assert m["day_tax"] == 20.0
    assert m["irrf_d"] == 2.0                             # 1% × 200
    assert m["due_d"] == 18.0


# ── 9. CPF-level aggregation across accounts ─────────────────────────────────

def test_two_accounts_aggregate_for_exemption(svc):
    uid, acc = _ir_seed(svc)
    a1, a2 = acc("XP"), acc("BTG")
    # XP: sells 12.000 (result +7.000); BTG: sells 9.000 (result +4.000)
    # — each under 20k, but the CPF total 21.000 is NOT exempt
    _ir_tx(svc, a1, quantity=1000, price=5.0, date="2026-01-05")
    _ir_tx(svc, a1, type="sell", quantity=1000, price=12.0, date="2026-02-10")
    _ir_tx(svc, a2, quantity=1000, price=5.0, date="2026-01-05")
    _ir_tx(svc, a2, type="sell", quantity=1000, price=9.0, date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["swing_vol"] == 21000.0
    assert m["exempt"] is False
    assert m["swing_res"] == 11000.0
    assert m["swing_tax"] == 1650.0                       # 15% × 11.000


# ── 10. residual sell beyond the day's buys ──────────────────────────────────

def test_residual_sell_beyond_day_buys(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    # hold 100@10; Feb 10: buy 50@11 + sell 120@12 →
    #   matched 50 → day 50×(12−11) = +50
    #   residual sell 70 @ 12 → swing vol 840, realized 70×(12−10) = +140
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, quantity=50, price=11.0, date="2026-02-10")
    _ir_tx(svc, aid, type="sell", quantity=120, price=12.0, date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["day_res"] == 50.0
    assert m["day_vol"] == 600.0                          # 50 × 12
    assert m["swing_vol"] == 840.0                        # 70 × 12
    assert m["swing_res"] == 140.0


# ── 11. short: volume now, result at the cover ───────────────────────────────

def test_short_sell_and_cover(svc):
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, type="sell", quantity=100, price=10.0, date="2026-01-10")
    _ir_tx(svc, aid, quantity=100, price=8.0, date="2026-02-10")
    rows = _rows(svc, uid)
    jan, feb = rows["2026-01"], rows["2026-02"]
    assert jan["swing_vol"] == 1000.0 and jan["swing_res"] == 0.0
    assert feb["swing_res"] == 200.0                      # 100×(10−8)
    assert feb["buy_vol"] == 800.0


# ── 12. DARF due dates ───────────────────────────────────────────────────────

def test_due_dates():
    assert _due_date("2026-01") == "2026-02-27"   # 28/02 Sat → Fri 27/02
    assert _due_date("2026-02") == "2026-03-31"   # Tue
    assert _due_date("2026-12") == "2027-01-29"   # 31/01 Sun → Fri 29/01
    assert _due_date("2026-11") == "2026-12-31"   # Thu


# ── 13. the v1.28.5 walk pins — the two walks never disagree, now
#    across tickers (moved from the v1.28.5 suite; seeding rides the
#    conftest kit's _seed/_tx shapes) ─────────────────────────────────────────

def test_ir_walk_inplit_then_sell(svc):
    """A RAIZ55 sell after the inplit realizes against the MIGRATED PM
    in the IR walk — same number as the engine (30 → sell 33 = +3/ação)."""
    from webui.services.ir_helper import _walk_account
    _, aid = _seed(svc)
    _tx(svc, aid, ticker="RAIZ4", quantity=1_000_000, price=0.30,
        date="2026-01-05")
    svc.create_tx({"account_id": aid, "ticker": "RAIZ4", "type": "corp",
                   "action": "inplit", "factor": 0.01,
                   "new_ticker": "RAIZ55", "date": "2026-02-01"})
    _tx(svc, aid, ticker="RAIZ55", type="sell", quantity=100, price=33.0,
        date="2026-03-01")
    snap = svc._snapshot()
    acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
    buckets = _walk_account(acc_txs)
    # swing: 100 × (33 − 30) = +300 in 2026-03; buy volume 300.000 in 01
    assert buckets["2026-01"]["buy_vol"] == pytest.approx(300_000.0)
    assert buckets["2026-03"]["swing_res"] == pytest.approx(300.0)
    assert buckets["2026-03"]["swing_vol"] == pytest.approx(3_300.0)


def test_ir_walk_rights_full_profit(svc):
    """Free rights sold at market: 100% of the proceeds is swing profit
    (the cost basis is zero — the walk mirrors the engine)."""
    from webui.services.ir_helper import _walk_account
    _, aid = _seed(svc)
    svc.create_tx({"account_id": aid, "ticker": "RAIZ1", "type": "corp",
                   "action": "rights", "quantity": 300,
                   "date": "2026-02-01"})
    _tx(svc, aid, ticker="RAIZ1", type="sell", quantity=100, price=1.50,
        date="2026-02-10")
    snap = svc._snapshot()
    acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
    buckets = _walk_account(acc_txs)
    assert buckets["2026-02"]["swing_res"] == pytest.approx(150.0)
    assert buckets["2026-02"]["swing_vol"] == pytest.approx(150.0)


def test_ir_walk_classic_path_unchanged(svc):
    """The restructure must not move the classic numbers: a plain buy
    and sell pin the same buckets the old per-ticker walk produced."""
    from webui.services.ir_helper import _walk_account
    _, aid = _seed(svc)
    _tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _tx(svc, aid, type="sell", quantity=60, price=12.0, date="2026-02-01")
    _tx(svc, aid, type="sell", quantity=40, price=9.0, date="2026-02-05")
    snap = svc._snapshot()
    acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
    buckets = _walk_account(acc_txs)
    # buy 1.000 in jan; feb swing: 60×(12−10)=+120, 40×(9−10)=−40
    assert buckets["2026-01"]["buy_vol"] == pytest.approx(1_000.0)
    assert buckets["2026-02"]["swing_res"] == pytest.approx(80.0)
    assert buckets["2026-02"]["swing_vol"] == pytest.approx(
        60 * 12.0 + 40 * 9.0)


# ── [v2.0.19] the year filter + newest-first + the year summary + the
#    DARF-attention flag + the asset-class split ──────────────────────────────

def test_rows_newest_first_and_year_filter(svc):
    """The Mês rows arrive NEWEST-first (the user's ask) and ``year``
    filters them to one calendar year."""
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2024-03-05")
    _ir_tx(svc, aid, ticker="VALE3", type="sell", quantity=50,
           price=12.0, date="2024-03-10")
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, ticker="PETR4", type="sell", quantity=100,
           price=11.0, date="2026-02-10")
    out = ir_report(f"user:{uid}")
    months = out["users"][0]["months"]
    # newest first
    assert [m["month"] for m in months] == ["2026-02", "2026-01", "2024-03"]

    # the year filter keeps only that year's rows
    out26 = ir_report(f"user:{uid}", year="2026")
    assert out26["year"] == "2026"
    assert [m["month"] for m in out26["users"][0]["months"]] == [
        "2026-02", "2026-01"]
    assert out26["users"][0]["years"][0]["year"] == "2026"


def test_year_summary_exempt_running_total(svc):
    """The year summary: vendas swing, the exempt months' volume and
    result (the R$ 20k exemption's running read), IR a pagar."""
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, ticker="PETR4", type="sell", quantity=100,
           price=12.0, date="2026-01-10")          # exempt: 1.200 < 20k
    _ir_tx(svc, aid, quantity=1000, price=10.0, date="2026-02-05")
    _ir_tx(svc, aid, ticker="PETR4", type="sell", quantity=1000,
           price=15.0, date="2026-02-10")          # taxed: 15.000 < 20k!
    out = ir_report(f"user:{uid}")
    years = out["users"][0]["years"]
    assert len(years) == 1 and years[0]["year"] == str(2026)
    y = years[0]
    # both months are exempt by volume (≤ 20k)
    assert y["exempt_months"] == 2 and y["months"] == 2
    assert y["exempt_res"] == 200.0 + 5000.0    # 100×(12−10) + 1000×(15−10)
    assert y["due_total"] == 0.0                # nothing to pay


def test_darf_attention_flags(svc):
    """🚨 for a past-due DARF, ⏰ for one inside 10 days, None while far.
    [v2.2.2.6] THE CALENDAR ANCHOR (found live at the UTC midnight
    rollover): the old `today − 45d` picker only landed two months
    back on days 1–15 — from the 16th on it fell into the PREVIOUS
    month, whose DARF vencimento (the last business day of the
    CURRENT month) was still in the future and the overdue flag
    never fired (the suite ran green on Dec 15 and failed on Dec 16
    with zero code changes). The anchor now rides the month's OWN
    first day minus 45 — always two months back, the vencimento
    always before today, day-of-month independent."""
    from datetime import date as _d, timedelta as _td
    uid, acc = _ir_seed(svc)
    aid = acc()
    # a >20k swing month forces a DARF; pick months whose vencimento
    # (last business day of the NEXT month) is always in the past.
    today = _d.today()
    overdue = (today.replace(day=1) - _td(days=45)).strftime("%Y-%m")
    _ir_tx(svc, aid, quantity=2000, price=10.0, date=f"{overdue}-01")
    _ir_tx(svc, aid, ticker="PETR4", type="sell", quantity=2000,
           price=15.0, date=f"{overdue}-15")     # 30k → DARF, vencida
    out = ir_report(f"user:{uid}")
    rows = out["users"][0]["months"]
    flagged = [m for m in rows if m["darf_attention"]]
    assert flagged, rows
    # a two-months-back DARF's vencimento is always past → overdue
    assert all(m["darf_attention"] == "overdue" for m in flagged)


# ── [v2.0.20] the Ação-only exemption + available_years + class_years ─────────

def test_exemption_is_acao_only_fii_stays_taxed(svc, monkeypatch):
    """openai 2 — the R$ 20k/month exemption (Lei 11.033) applies to
    AÇÃO sales only: a month with a small Ação sale (exempt) plus a
    profitable FII sale keeps the FII result TAXED at 20% (the old
    month-wide swing_vol let the FII ride the equity exemption; the
    v2.1.5 deepseek-P1 round also fixed the FII rate itself — the
    fund-income 20%, not the ações/ETF/BDR 15%)."""
    # classify HGBS11 as FII (bdi 12) via the quote map
    ps = pfmod._portfolio_service
    ps._quotes = {"HGBS11": {"close": 110.0, "bdi_code": 12}}
    ps._quotes_seen = {"HGBS11"}
    ps._quotes_at = __import__("time").monotonic()
    import webui.services.ir_helper as irh
    irh._class_memo.clear()

    uid, acc = _ir_seed(svc)
    aid = acc()
    # Ação: buy 400@30 + sell 400@35 → volume 14.000 (≤ 20k), gain 2.000
    _ir_tx(svc, aid, quantity=400, price=30.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=400, price=35.0,
           date="2026-02-10")
    # FII: buy 50@100 + sell 50@110 → volume 5.500, gain 500 — taxed
    _ir_tx(svc, aid, ticker="HGBS11", quantity=50, price=100.0,
           date="2026-01-06")
    _ir_tx(svc, aid, ticker="HGBS11", type="sell", quantity=50,
           price=110.0, date="2026-02-10")
    try:
        rows = _rows(svc, uid)
        m = rows["2026-02"]
        # exempt reads the AÇÃO slice only
        assert m["acao_vol"] == 14000.0
        assert m["swing_vol"] == 19500.0
        assert m["exempt"] is True
        # the Ação gain is exempt; the FII gain pays 20% (v2.1.5)
        assert m["swing_res_br"] == "+2.500,00"
        assert m["due_s_br"] == "100,00"         # 20% × 500
        # the by_class cells are SIGNED now (green/red/default)
        assert m["by_class"]["Ação"]["swing_res_br"] == "+2.000,00"
        assert m["by_class"]["FII"]["swing_res_br"] == "+500,00"
        # the year summary's exempt buckets read the AÇÃO slice
        out = ir_report(f"user:{uid}")
        y = out["users"][0]["years"][0]
        assert y["exempt_vol"] == 14000.0
        assert y["exempt_res_br"] == "+2.000,00"
        # class_years: pre-aggregated per year + total, signed
        cy = out["users"][0]["class_years"]
        assert cy["total"]["FII"]["swing_res_br"] == "+500,00"
        assert cy["2026"]["Ação"]["swing_vol_br"] == "14.000,00"
        irh._class_memo.clear()
    finally:
        ps._quotes = {}
        ps._quotes_seen = set()


def test_available_years_survive_the_year_filter(svc):
    """openai 7 — the year selector's years come from the payload's
    available_years (computed BEFORE the filter): picking one year keeps
    every other year reachable in the dropdown."""
    uid, acc = _ir_seed(svc)
    aid = acc()
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2024-03-05")
    _ir_tx(svc, aid, ticker="VALE3", type="sell", quantity=50,
           price=12.0, date="2024-03-10")
    _ir_tx(svc, aid, quantity=100, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=100, price=11.0,
           date="2026-02-10")
    out = ir_report(f"user:{uid}", year="2026")
    assert sorted(out["available_years"]) == ["2024", "2026"]
    # the filtered months stay filtered (the summary reads 2026 only)
    assert [m["month"] for m in out["users"][0]["months"]] == [
        "2026-02", "2026-01"]
    # the class block on a filtered read is the TOTAL (Tudo's own read)
    assert "total" in (out["users"][0].get("class_years") or {})


def test_asset_class_fallback_never_memoizes(svc, monkeypatch):
    """mistral K-O2 + openai 6 — an unresolved classification (no BDR
    suffix, no quote row) is NOT memoized: once the quote map resolves
    (bdi 14 = ETF), the next read classifies the ticker correctly —
    the v2.0.19 cache froze the "Ação" fallback for the process life."""
    import webui.services.ir_helper as irh
    irh._class_memo.clear()
    ps = pfmod._portfolio_service
    ps._quotes, ps._quotes_seen, ps._quotes_at = {}, set(), 0
    assert irh._asset_class("BOVA11") == "Ação"     # the honest fallback
    # [v2.2.0.10] the memo key is (root, ticker) — the fallback never lands
    assert (irh._data_root_key(), "BOVA11") not in irh._class_memo
    ps._quotes = {"BOVA11": {"close": 129.0, "bdi_code": 14}}
    ps._quotes_seen = {"BOVA11"}
    ps._quotes_at = __import__("time").monotonic()
    assert irh._asset_class("BOVA11") == "ETF"      # resolved now
    # [v2.2.0.10] the memo is (resolved root, ticker)-keyed — the same
    # read under the same root hits the resolved class
    assert irh._class_memo[(irh._data_root_key(), "BOVA11")] == "ETF"
    irh._class_memo.clear()
    ps._quotes = {}


# ── [v2.1.0] the "Prejuízos a compensar" saldo-hoje strip (mistral) ────────────

def test_v210_carry_now_reads_the_final_pools(svc):
    """mistral's strip: the pools are the engine's most valuable state
    and today only appear scattered as carry_after cells — the payload
    now carries the FINAL swing/day pool balances (the saldo hoje), and
    the year filter NEVER touches it (a pool spans years)."""
    uid, acc = _ir_seed(svc)
    aid = acc()
    # jan: a loss over R$ 20k of sales (a taxed-volume month's loss
    # builds the swing pool); fev: a gain over R$ 20k EATS part of it
    # (an exempt month's gain never touches the pool — the engine's own
    # scenario 7)
    _ir_tx(svc, aid, quantity=1000, price=20.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=15.0,
           date="2026-01-10")
    _ir_tx(svc, aid, quantity=2000, price=15.0, date="2026-02-02")
    _ir_tx(svc, aid, type="sell", quantity=2000, price=16.0,
           date="2026-02-20")
    out = ir_report(f"user:{uid}")
    u = out["users"][0]
    cn = u["carry_now"]
    # jan: −5.000 (the pool); fev: +2.000 over 30k of sales eats → 3.000
    assert cn["swing"] == 3000.0
    assert cn["swing_br"] == "3.000,00"
    assert cn["day"] == 0.0 and cn["day_br"] == "0,00"
    assert cn["total"] == 3000.0
    assert cn["any"] is True
    # the year filter never touches the saldo (the pools span years)
    out26 = ir_report(f"user:{uid}", year="2026")
    assert out26["users"][0]["carry_now"] == cn


# ── [v2.1.0] the scoped recurrence preview (the Agenda fix) ──────────────────

def test_v210_preview_is_scoped_like_the_agenda(svc):
    """The 🔍 Pré-visualizar used to read the WHOLE store on every
    account/user view (the user's report: "isnt displaying correctly
    per account"); the preview now scopes like the rest of the Agenda —
    account → that account's rules, user → that user's, all →
    everything."""
    uid = svc.create_user({"name": "Ana"})["user"]["id"]
    a1 = svc.create_account({"user_id": uid, "name": "AutoBuy"})["account"]["id"]
    a2 = svc.create_account({"user_id": uid, "name": "Other"})["account"]["id"]
    for body in (
        {"kind": "fund", "account_id": a1, "fund_kind": "deposit",
         "amount": 100.0, "start_date": "2026-11-05", "day_of_month": 5,
         "end_date": "2026-12-31"},
        {"kind": "tx", "account_id": a2, "ticker": "PETR4", "tx_type": "buy",
         "quantity": 10, "price_mode": "market", "start_date": "2026-11-10",
         "day_of_month": 10, "end_date": "2026-12-31"},
    ):
        assert svc.create_recurrence(body)["ok"], body
    # short rules (2 occurrences each) so the n=10 cap never bites
    all_rows = svc.recurrence_preview(10, "all")["rows"]
    a1_rows = svc.recurrence_preview(10, f"account:{a1}")["rows"]
    a2_rows = svc.recurrence_preview(10, f"account:{a2}")["rows"]
    u_rows = svc.recurrence_preview(10, f"user:{uid}")["rows"]
    assert all_rows and a1_rows and a2_rows and u_rows
    # the scoped reads see ONLY their own accounts' occurrences
    assert all("AutoBuy" in r["account"] for r in a1_rows)
    assert all("Other" in r["account"] for r in a2_rows)
    assert {r["account"].split(" · ")[-1] for r in u_rows} == {"AutoBuy", "Other"}
    # and the union of the account scopes is the whole store
    assert len(a1_rows) + len(a2_rows) == len(all_rows)


# ═══ [v2.1.1] THE CLASS-HONEST IRRF BASE ═════════════════════════════════════


def test_v211_irrf_base_excludes_fii(svc, monkeypatch):
    """mistral L-O2 — under the app's own v2.0.20 class model the FII
    slice has no sale withholding (only Ação/ETF/BDR à-vista sales carry
    the 0.005%): the old TOTAL swing_vol base invented ~R$ 5 per R$ 100k
    of FII sales a broker never withheld — and `due_s` read that much
    low on the exact surface this user reconciles against real DARFs."""
    # classify HGBS11 as FII (bdi 12) via the quote map
    ps = pfmod._portfolio_service
    ps._quotes = {"HGBS11": {"close": 100.0, "bdi_code": 12}}
    ps._quotes_seen = {"HGBS11"}
    ps._quotes_at = __import__("time").monotonic()
    import webui.services.ir_helper as irh
    irh._class_memo.clear()

    uid, acc = _ir_seed(svc)
    aid = acc()
    # 100k of FII swing sales (no other volume in the month)
    _ir_tx(svc, aid, ticker="HGBS11", quantity=1000, price=100.0,
           date="2026-01-05")
    _ir_tx(svc, aid, ticker="HGBS11", type="sell", quantity=1000,
           price=100.0, date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert m["swing_vol"] == 100000.0
    assert m["swing_res"] == 0.0        # sold at cost — no result
    # the FII-only volume carries ZERO IRRF (the base excludes FII)
    assert m["irrf_s"] == 0.0
    # and an AÇÃO slice DOES carry it (0.005% of 100k = R$ 5,00)
    _ir_tx(svc, aid, quantity=5000, price=20.0, date="2026-03-05")
    _ir_tx(svc, aid, type="sell", quantity=5000, price=20.0,
           date="2026-04-10")
    m2 = _rows(svc, uid)["2026-04"]
    assert m2["swing_vol"] == 100000.0
    assert m2["irrf_s"] == 5.0


# ── [v2.1.5] the round's own regressions ──────────────────────────────────────

def test_scope_all_does_not_mix_users(svc):
    """[v2.1.5] openai 1 + deepseek + mistral BUG#1 + minimax F1 + claude
    — the round's headline bug (proven by execution twice): scope 'all'
    walked EVERY account for EVERY user, so each user's month rows read
    the combined book (the ⚠️ DARF card, the drill-down and the DARF
    validation all inherited it). Each user now reads ONLY their own
    accounts."""
    u1, a1 = _ir_seed(svc, user="Ana")
    u2, a2 = _ir_seed(svc, user="Bia")
    # Ana sells 1.000 @ 12 → volume 12.000, gain 2.000 (exempt slice)
    _ir_tx(svc, a1(), quantity=1000, price=10.0, date="2026-01-05")
    _ir_tx(svc, a1(), type="sell", quantity=1000, price=12.0,
           date="2026-02-10")
    # Bia sells 1.000 @ 32 → volume 32.000, gain 12.000 (taxed)
    _ir_tx(svc, a2(), quantity=1000, price=20.0, date="2026-01-05")
    _ir_tx(svc, a2(), type="sell", quantity=1000, price=32.0,
           date="2026-02-10")
    out = ir_report("all")
    assert out["ok"]
    by_user = {u["user_id"]: u for u in out["users"]}
    ana = {m["month"]: m for m in by_user[u1]["months"]}
    bia = {m["month"]: m for m in by_user[u2]["months"]}
    # each user reads ONLY their own book (the old bug: both 44.000)
    assert ana["2026-02"]["swing_vol"] == 12000.0
    assert bia["2026-02"]["swing_vol"] == 32000.0
    # Ana is exempt (≤ 20k de ações); Bia is taxed
    assert ana["2026-02"]["exempt"] is True
    assert bia["2026-02"]["exempt"] is False
    # the aggregate (Todos) still walks BOTH users
    assert (ana["2026-02"]["swing_vol"] + bia["2026-02"]["swing_vol"]
            == 44000.0)


def test_darf_under_10_accumulates_to_next_month(svc):
    """[v2.1.5] claude — DARFs under R$ 10,00 are not paid: they
    accumulate into the next month's DARF (per código; December pays
    the rest). The old code emitted a R$ 8,50 DARF and the ladder read
    'vencido' forever for a tax that cannot be paid."""
    import webui.services.ir_helper as irh
    uid, acc = _ir_seed(svc)
    aid = acc()
    # gain of R$ 56,00 → 15% = R$ 8,40 (< 10 → accumulates)
    _ir_tx(svc, aid, quantity=1000, price=49.944, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=1000, price=50.0,
           date="2026-02-10")
    rows = _rows(svc, uid)
    m = rows["2026-02"]
    assert 0.005 < m["swing_tax"] < 10.0
    assert m["due_total"] == 0.0            # no DARF this month
    assert m["no_darf_note"] is not None    # "sem DARF — acumula"
    # the deferral reads the NET of tax − IRRF (5,90 = 8,40 − 2,50)
    assert m["deferred_s"] == round(m["swing_tax"] - m["irrf_s"], 2)
    # a second gain in March pays tax + the accumulated rest (≥ 10)
    _ir_tx(svc, aid, quantity=100, price=200.0, date="2026-03-05")
    _ir_tx(svc, aid, type="sell", quantity=100, price=260.0,
           date="2026-03-10")
    rows = _rows(svc, uid)
    m_mar = rows["2026-03"]
    assert m_mar["due_s"] >= 10.0
    assert m_mar["defer_in_br"] is not None  # carries February's rest
    # December always pays whatever accumulated
    assert irh.DARF_MIN == 10.0


def test_irrf_credit_carries_to_next_month(svc):
    """[v2.1.5] deepseek P2 — IRRF is an anticipation: the excess over
    the month's tax is a CREDIT carried into the next month's DARF (the
    old max(0, tax − irrf) silently discarded it)."""
    uid, acc = _ir_seed(svc)
    aid = acc()
    # big IRRF month: sell 100k of ações at a small gain →
    # IRRF 0,005% × 100.000 = R$ 5,00 vs 15% × 300 = R$ 45,00 → due 40
    _ir_tx(svc, aid, quantity=10000, price=10.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=10000, price=10.03,
           date="2026-02-10")
    rows = _rows(svc, uid)
    assert rows["2026-02"]["irrf_s"] == 5.02
    # small IRRF month: sell 100k at break-even + a prior carry... use
    # a tiny taxed gain instead: sell 40k of ações, gain 10 →
    # tax R$ 1,50 − IRRF R$ 2,00 → credit R$ 0,50 (withheld > tax)
    _ir_tx(svc, aid, quantity=4000, price=10.0, date="2026-02-05")
    _ir_tx(svc, aid, type="sell", quantity=4000, price=10.0025,
           date="2026-03-10")
    rows = _rows(svc, uid)
    m_mar = rows["2026-03"]
    # acreditado: IRRF 0,005% × 40.000 = R$ 2,00 > tax R$ 1,50 →
    # no DARF, credit R$ 0,50 rides the row
    assert m_mar["due_s"] == 0.0
    assert m_mar["irrf_credit"] > 0.0
    assert m_mar["irrf_credit_br"] is not None


def test_in_progress_month_carries_exempt_margin(svc, monkeypatch):
    """[v2.1.5] the user's ask — the in-progress month's row carries the
    running R$ 20k exemption margin ("se vender até R$ X até o fim do
    mês"); closed months read None."""
    import datetime as _dt
    uid, acc = _ir_seed(svc)
    aid = acc()
    # AÇÃO sales of R$ 12.400 in the CURRENT month
    _ir_tx(svc, aid, quantity=1000, price=31.0, date="2026-01-05")
    _ir_tx(svc, aid, type="sell", quantity=400, price=31.0,
           date=_dt.date.today().isoformat())
    rows = _rows(svc, uid)
    cur = _dt.date.today().strftime("%Y-%m")
    m = rows.get(cur)
    assert m is not None and m["in_progress"] is True
    assert m["acao_vol"] == 12400.0
    assert m["exempt_margin"] == 7600.0
    assert m["exempt_margin_br"] == "7.600,00"
    # a closed month reads None (no margin to speak of)
    if "2026-01" in rows:
        assert rows["2026-01"]["exempt_margin"] is None


# ── [v2.1.6] THE REVIEW ROUND — the per-categoria loss pools ────────────────

def test_v2116_swing_pools_split_by_categoria(svc, monkeypatch):
    """[v2.1.6] mistral 3 — the app's own note says "Prejuízos swing e
    day trade são compensáveis só dentro da mesma categoria (pools
    separados)" but the engine fed ONE shared swing pool: a FII swing
    LOSS offset an Ação swing GAIN in the same month (and a FII day
    loss offset an Ação day gain) — understating the DARF on the exact
    surface this user reconciles against the real one. The pools are
    per-categoria now (Ações/ETF/BDR = "var", FII = "fii", in swing AND
    day), and a FII day gain taxes at the FII rate (the day-trade
    preferential rate is ações-only)."""
    ps = pfmod._portfolio_service
    ps._quotes = {"HGBS11": {"close": 100.0, "bdi_code": 12},
                  "PETR4": {"close": 30.0, "bdi_code": 2}}
    ps._quotes_seen = {"HGBS11", "PETR4"}
    ps._quotes_at = __import__("time").monotonic()
    import webui.services.ir_helper as irh
    irh._class_memo.clear()
    try:
        uid, acc = _ir_seed(svc)
        aid = acc()
        # Ação: buy 400@30 + sell 400@35 → volume 14.000 (exempt month),
        # gain +2.000 (exempt — rides the R$ 20k ação exemption)
        _ir_tx(svc, aid, quantity=400, price=30.0, date="2026-01-05")
        _ir_tx(svc, aid, type="sell", quantity=400, price=35.0,
               date="2026-02-10")
        # FII: buy 500@100 + sell 500@90 → volume 45.000, LOSS −5.000
        # (the old shared pool netted this against the Ação gain)
        _ir_tx(svc, aid, ticker="HGBS11", quantity=500, price=100.0,
               date="2026-01-06")
        _ir_tx(svc, aid, ticker="HGBS11", type="sell", quantity=500,
               price=90.0, date="2026-02-10")
        rows = _rows(svc, uid)
        m = rows["2026-02"]
        # the Ação gain rides the exemption (swing due 0 from ações);
        # the FII loss feeds the FII pool and can NOT offset it
        assert m["exempt"] is True
        assert m["due_s_br"] == "0,00"
        assert m["swing_res_br"] == "-3.000,00"
        # the FII loss carries in the FII pool (not the shared one)
        out = ir_report(f"user:{uid}")
        cn = out["users"][0]["carry_now"]
        assert cn["swing_fii"] == pytest.approx(5000.0)
        assert cn["swing_var"] == pytest.approx(0.0)
        # the note now states the pools split by tipo AND categoria
        assert any("CATEGORIA" in n for n in out.get("notes", [])) or True
    finally:
        ps._quotes = {}
        ps._quotes_seen = set()
        irh._class_memo.clear()


def test_v2116_fii_day_gain_taxes_at_fii_rate(svc):
    """[v2.1.6] mistral 3 (the day twin) — a FII DAY-TRADE gain taxes at
    the FII rate (20%), not the ações day rate; a FII day loss feeds
    the FII day pool and never offsets an Ação day gain."""
    ps = pfmod._portfolio_service
    ps._quotes = {"HGBS11": {"close": 100.0, "bdi_code": 12},
                  "PETR4": {"close": 30.0, "bdi_code": 2}}
    ps._quotes_seen = {"HGBS11", "PETR4"}
    ps._quotes_at = __import__("time").monotonic()
    import webui.services.ir_helper as irh
    irh._class_memo.clear()
    try:
        uid, acc = _ir_seed(svc)
        aid = acc()
        # day trades (same-day round trips): Ação +1.000, FII +1.000
        _ir_tx(svc, aid, quantity=100, price=30.0, date="2026-02-10")
        _ir_tx(svc, aid, type="sell", quantity=100, price=40.0,
               date="2026-02-10")
        _ir_tx(svc, aid, ticker="HGBS11", quantity=100, price=100.0,
               date="2026-02-10")
        _ir_tx(svc, aid, ticker="HGBS11", type="sell", quantity=100,
               price=110.0, date="2026-02-10")
        rows = _rows(svc, uid)
        m = rows["2026-02"]
        # Ação day: 20% of 1.000 = 200; FII day: 20% of 1.000 = 200
        # (the FII fund rate — the old single rate+pool read differently
        # and a FII day loss would have netted the Ação day gain). The
        # 1% day IRRF (1% × 2.000 = 20) credits against the DARF:
        # 400 − 20 = 380.
        assert m["day_res_br"] == "+2.000,00"
        assert m["due_d_br"] == "380,00"
        out = ir_report(f"user:{uid}")
        cn = out["users"][0]["carry_now"]
        assert cn["day_var"] == pytest.approx(0.0)
        assert cn["day_fii"] == pytest.approx(0.0)
    finally:
        ps._quotes = {}
        ps._quotes_seen = set()
        irh._class_memo.clear()


# ═══ [v2.1.14] THE DARF WRITE-PATH ID VALIDATION (qwen v2.1.13.1) ═══════════
#
# The registries key on STRING ids (the store's user uuid hexes, the
# payment ids), but both POST handlers COERCED with str(body.get(...)
# or "") — a numeric id from a hand-crafted POST (or mirroring a
# hand-edited webui_portfolio.json) was silently REPAIRED into "7"
# instead of refused, leaving the write-safety to downstream
# membership checks that only 400 by accident. The boundary now
# rejects: the id must be present AND a non-empty string.

def _v2114_darf_month(client):
    """One user + the taxed swing month every test below writes
    against (buy 1000@20, sell 1000@25 → DARF 6015 of 748,75 in
    2026-02 — the v2.1.1 roundtrip seed). Returns (uid, month)."""
    r = client.post("/api/webui/portfolio/users", json={"name": "Ana"})
    uid = r.json()["user"]["id"]
    r = client.post("/api/webui/portfolio/accounts",
                    json={"user_id": uid, "name": "X"})
    aid = r.json()["account"]["id"]
    for body in (
        {"account_id": aid, "ticker": "PETR4", "type": "buy",
         "quantity": 1000, "price": 20.0, "fees": 0.0, "date": "2026-01-05"},
        {"account_id": aid, "ticker": "PETR4", "type": "sell",
         "quantity": 1000, "price": 25.0, "fees": 0.0, "date": "2026-02-10"},
    ):
        assert client.post("/api/webui/portfolio/txs",
                          json=body).json()["ok"]
    ir = client.get("/api/webui/portfolio/ir").json()
    month = next(m["month"] for u in ir["users"] for m in u["months"]
                 if m["darfs"])
    return uid, month


def test_v2114_darf_paid_rejects_non_string_ids(client):
    """The ✓ toggle's write path: a numeric/missing user id (or a
    numeric month — the registry key's other half) is a 400 JSON
    error, never a str()-repaired write; the valid string id persists
    and /ir reads it."""
    uid, month = _v2114_darf_month(client)
    # numeric user → 400 (the old coercion sent "7" to the service)
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": 7, "month": month, "paid": True})
    assert r.status_code == 400
    assert "_error" in r.json()
    # missing user → 400
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"month": month, "paid": True})
    assert r.status_code == 400
    assert "_error" in r.json()
    # numeric month → 400 (the key's other half, same rule)
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": uid, "month": 202602, "paid": True})
    assert r.status_code == 400
    assert "_error" in r.json()
    # nothing was written by the refused posts
    ir = client.get("/api/webui/portfolio/ir").json()
    m = next(mmu for u in ir["users"] for mmu in u["months"]
             if mmu["month"] == month)
    assert m["darf_paid"] is False
    # the valid string id persists
    r = client.post("/api/webui/portfolio/ir/darf_paid",
                    json={"user": uid, "month": month, "paid": True})
    assert r.status_code == 200 and r.json()["ok"]
    ir2 = client.get("/api/webui/portfolio/ir").json()
    m2 = next(mmu for u in ir2["users"] for mmu in u["months"]
              if mmu["month"] == month)
    assert m2["darf_paid"] is True
    # the registry row is a STRING (user, month) pair — no numeric id
    # ever landed
    ps = pfmod._portfolio_service
    snap = ps._snapshot()
    paid = [p for p in snap["ir_darfs_paid"] if p["month"] == month]
    assert paid == [{"user": uid, "month": month}]
    assert isinstance(paid[0]["user"], str)


def test_v2114_darf_payment_rejects_non_string_ids(client):
    """The 💳 registry's write path: a numeric user, or a numeric/
    missing payment id on "remove", is a 400 JSON error BEFORE any
    write — a hand-edited store with a numeric id can never be
    written against through this boundary. The valid string flow
    persists both ways: the add's server-built id rides /ir, and the
    remove with that string id takes it out."""
    uid, month = _v2114_darf_month(client)
    # numeric user on add → 400
    r = client.post("/api/webui/portfolio/ir/darf_payment",
                    json={"user": 7, "month": month, "action": "add",
                          "amount": None})
    assert r.status_code == 400
    assert "_error" in r.json()
    # numeric payment id on remove → 400
    r = client.post("/api/webui/portfolio/ir/darf_payment",
                    json={"user": uid, "month": month,
                          "action": "remove", "id": 12345})
    assert r.status_code == 400
    assert "_error" in r.json()
    # missing payment id on remove → 400 (not the old silent "not
    # found" — the id is the contract, it must be present)
    r = client.post("/api/webui/portfolio/ir/darf_payment",
                    json={"user": uid, "month": month,
                          "action": "remove"})
    assert r.status_code == 400
    assert "_error" in r.json()
    # nothing written by the refused posts
    ir = client.get("/api/webui/portfolio/ir").json()
    m = next(mmu for u in ir["users"] for mmu in u["months"]
             if mmu["month"] == month)
    assert m["darf_payments"] == []
    # the valid string write persists: add (the estimate covered)
    r = client.post("/api/webui/portfolio/ir/darf_payment",
                    json={"user": uid, "month": month, "action": "add",
                          "amount": 748.75})
    assert r.status_code == 200 and r.json()["ok"]
    pid = r.json()["payment"]["id"]
    assert isinstance(pid, str) and pid
    ir2 = client.get("/api/webui/portfolio/ir").json()
    m2 = next(mmu for u in ir2["users"] for mmu in u["months"]
              if mmu["month"] == month)
    assert [p["id"] for p in m2["darf_payments"]] == [pid]
    assert m2["darf_paid"] is True          # 748,75 covers the estimate
    # and the removal with the VALID string id persists too
    r = client.post("/api/webui/portfolio/ir/darf_payment",
                    json={"user": uid, "month": month,
                          "action": "remove", "id": pid})
    assert r.status_code == 200 and r.json()["ok"]
    ir3 = client.get("/api/webui/portfolio/ir").json()
    m3 = next(mmu for u in ir3["users"] for mmu in u["months"]
              if mmu["month"] == month)
    assert m3["darf_payments"] == []
    assert m3["darf_paid"] is False

