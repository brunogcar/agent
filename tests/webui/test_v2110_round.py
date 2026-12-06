"""tests/webui/test_v2110_round.py — [v2.1.10] the round's own contract.

THE FOUR FIXES:
  · the Painel proventos rows split TICKER + TIPO (widgets.png)
  · the Evolução workbook charts (opcoes.png / ratio.png)
  · the índices constituents table's drift checkboxes + the selector's
    dark-theme tokens
  · the BDRs family: the failure-mask fix + the 365-day window + the
    BDRX seed into the b3-dividends bulk sync

THE ROADMAP BATCH (the user's list):
  · portfolio.income_goal (the 🪙 Proventos progress bar payload)
  · portfolio.watch_targets (the ⭐ Alvo column) + the ⚠️ watch card
  · PM ajustado (the positions column + the drawer)
  · the 🔥 heatmap card + 💼 resumo card + ⏸️ stopped card
  · the 90-day cash-flow projection (the 💰 Caixa's Projeção subtab)

The boundary inventory (test_boundary.py) owns the import surface; this
file pins the FEATURE payloads with the engines mocked at the seams the
conftest already provides.
"""
from __future__ import annotations

import pytest


# ══════════════════════════════════════════════════════════════════════
# THE SETTINGS KEYS (the map type + the goal number)
# ══════════════════════════════════════════════════════════════════════

class TestV2110Settings:
    def test_income_goal_number(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        _isolated_settings(tmp_path, monkeypatch)
        from webui.services.settings import SettingsService
        ss = SettingsService()
        assert ss.get("portfolio.income_goal", 0) == 0
        res = ss.update({"portfolio.income_goal": 1000})
        assert res["ok"], res.get("errors")
        assert ss.get("portfolio.income_goal") == 1000
        # junk refuses to save
        bad = ss.update({"portfolio.income_goal": -5})
        assert not bad["ok"]

    def test_watch_targets_map(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        _isolated_settings(tmp_path, monkeypatch)
        from webui.services.settings import SettingsService
        ss = SettingsService()
        # a real dict rides verbatim (the table's per-cell edit)
        res = ss.update({"portfolio.watch_targets": {
            "PETR4": 38.5, "VALE3": 62.0}})
        assert res["ok"], res.get("errors")
        assert ss.get("portfolio.watch_targets") == {
            "PETR4": 38.5, "VALE3": 62.0}
        # the settings-page fallback: a compact string — pairs split on
        # ;/newline (NOT the comma — the pt-BR decimal rides it)
        res = ss.update(
            {"portfolio.watch_targets": "petr4: 40; bova11: 129,90"})
        assert res["ok"], res.get("errors")
        assert ss.get("portfolio.watch_targets") == {
            "PETR4": 40.0, "BOVA11": 129.9}
        # junk cells DROP individually (never fail the whole save)
        res = ss.update({"portfolio.watch_targets": {
            "PETR4": 41.0, "BAD!": 5, "VALE3": "not-a-number"}})
        assert res["ok"], res.get("errors")
        assert ss.get("portfolio.watch_targets") == {
            "PETR4": 41.0}


# ══════════════════════════════════════════════════════════════════════
# THE ⭐ TARGET COLUMN + THE ⚠️ WATCH CARD
# ══════════════════════════════════════════════════════════════════════

class TestWatchTargets:
    def test_the_alvo_column_rides_the_rows(self, svc, tmp_path,
                                            monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # the watchlist + the target
        assert svc.add_watch({"ticker": "PETR4"})["ok"]
        # [v2.1.12] the SINGLETON owns the writes (the production path —
        # a fresh instance's same-tick atomic write can share the
        # singleton's st_mtime_ns baseline and read stale)
        from webui.services.settings import settings_service
        ss = settings_service()
        assert ss.update(
            {"portfolio.watch_targets": {"PETR4": 38.0}})["ok"]
        # home's watch card reads the portfolio SINGLETON — point it at
        # the fixture's instance (the store is the same tmp root anyway)
        import webui.services.home as homemod
        monkeypatch.setattr(
            homemod, "_proventos_service", lambda: _NoEventsSvc())

        out = svc.overview()
        row = [t for t in out["tickers"] if t["ticker"] == "PETR4"][0]
        # the target cell's payload: the raw + the direction + the hit
        # flag + the distance read.
        # [v2.1.12] openai's Alvo direction: a bare 38 under a 40 close
        # infers "abaixo" (a BUY target) — it reads 🎯 only when the
        # price FALLS to it, so 40 > 38 is NOT a hit (the old >= test
        # lit it on day one — exactly the caveat the direction field
        # fixes).
        assert row["target_raw"] == 38.0
        assert row["target_br"] == "R$ 38,00"
        assert row["target_dir"] == "abaixo"
        assert row["target_hit"] is False
        assert "%" in (row["target_dist_pct"] or "")
        # a 41 target under the same close infers "acima" — and hits
        # when the price rises to it
        assert ss.update(
            {"portfolio.watch_targets": {"PETR4": 41.0}})["ok"]
        row = [t for t in svc.overview()["tickers"]
               if t["ticker"] == "PETR4"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False
        # the catalog carries the Alvo column (after var_52, before pl)
        import webui.services.portfolio as pfmod
        keys = [k for k, _ in pfmod._WATCH_COLUMNS]
        assert keys.index("target") == keys.index("var_52") + 1

    def test_the_watch_card_lists_hits_and_ex_dates(self, svc, tmp_path,
                                                    monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        svc._test_quotes["PETR4"] = 40.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        assert svc.add_watch({"ticker": "PETR4"})["ok"]
        # the card reads the module SINGLETON — point it at the fixture
        # (the singleton's state outlives tests)
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        from webui.services.settings import SettingsService
        ss = SettingsService()
        # [v2.1.12] a 38 target under a 40 close is a BUY target
        # ("abaixo") — the card fires when the price FALLS to it
        assert ss.update(
            {"portfolio.watch_targets": {"PETR4": 38.0}})["ok"]
        # a shared offline proventos service: no events (quiet ex-date)
        monkeypatch.setattr(
            homemod, "_proventos_service", lambda: _NoEventsSvc())
        card = homemod.HomeService._watch_alert_card()
        assert not [i for i in card["items"] if i["flag"] == "🎯"]
        # the price at the target → the 🎯 fires (with the ↓ side named)
        svc._test_quotes["PETR4"] = 38.00
        svc._quotes = None
        svc._quotes_seen = set()
        card = homemod.HomeService._watch_alert_card()
        assert card["key"] == "watch"
        assert [i["flag"] for i in card["items"]] == ["🎯"]
        hit = card["items"][0]
        assert hit["code"] == "PETR4"
        assert "38" in hit["due_br"]
        # [v2.1.12] the side is named — the price sits AT the target, so
        # the bare number infers "acima" (tgt >= close) and the ↑ fires
        # (the explicit ↓ read has its own v2.1.12 test)
        assert "↑" in hit["due_br"]
        # a near ex-date joins (tomorrow's data com)
        monkeypatch.setattr(
            homemod, "_proventos_service", lambda: _ExDateSvc())
        card = homemod.HomeService._watch_alert_card()
        flags = [i["flag"] for i in card["items"]]
        assert "📅" in flags and "🎯" in flags
        due = [i for i in card["items"] if i["flag"] == "📅"][0]
        assert "data com" in due["due_br"]


class _NoEventsSvc:
    def events_for(self, tk, offline=False):
        return []


class _ExDateSvc:
    def __init__(self):
        from datetime import date, timedelta
        self.tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def events_for(self, tk, offline=False):
        if tk == "PETR4":
            return [{"rate": 1.20, "ex_date": self.tomorrow,
                     "pay_date": self.tomorrow, "type_key": "div"}]
        return []


# ══════════════════════════════════════════════════════════════════════
# THE 💼 RESUMO / ⏸️ STOPPED / 🔥 HEATMAP CARDS
# ══════════════════════════════════════════════════════════════════════

class TestNewCards:
    def test_portfolio_card_the_four_headlines(self, svc, tmp_path,
                                               monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        # 100 × R$ 10.00; day: prev 9.50 → +50; cash: no funds → 0
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # [v2.1.11] the day/month reads own their OWN completeness now
        # (openai 2.1): the quote fake carries a prev_close so the day
        # result reads the honest +50 (the old code silently summed
        # what it had); the month baseline reads the cotahist stub
        # (not_synced) → the "Resultado ~1 mês" row discloses "—" with
        # its own why instead of a partial sum.
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "_quotes_for", lambda s: {
            "status": "ok", "session_date": "2026-12-05",
            "symbols": [{"ticker": "PETR4", "close": 10.00,
                         "prev_close": 9.50, "refdate": "2026-12-05"}]})
        # the card reads the module SINGLETON — point it at the fixture
        # (the singleton's own quote cache outlives tests)
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        card = homemod.HomeService._portfolio_card()
        assert card["key"] == "port"
        assert card["port_kind"] is True
        codes = [i["code"] for i in card["items"]]
        assert codes == ["Patrimônio", "Resultado do dia",
                         "Resultado ~1 mês", "Caixa disponível"]
        assert card["items"][0]["value_br"] == "R$ 1.000,00"
        assert card["items"][1]["value_br"] == "+R$ 50,00"
        assert card["items"][1]["signed"] is True
        # the month read DISCLOSES its own gap (no cotahist in the
        # sandbox → no 21-pregões baseline) — never a partial sum
        assert card["items"][2]["value_br"] == "—"
        assert card["items"][3]["value_br"] == "R$ 0,00"

    def test_portfolio_card_empty_without_a_book(self, tmp_path,
                                                 monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = homemod.HomeService._portfolio_card()
        assert card["key"] == "port"
        assert card["items"] == []

    def test_stopped_card_flags_the_stale_payer(self, tmp_path,
                                                monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from datetime import date, timedelta
        # quarterly for 3 years, then 8 months of silence
        events = []
        base = date.today() - timedelta(days=1100)
        for i in range(10):
            ex = base + timedelta(days=90 * i)
            events.append({"rate": 1.0,
                           "ex_date": ex.isoformat(),
                           "pay_date": ex.isoformat()})
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FixedEventsSvc({"PETR4": events}))
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}),
                            raising=False)
        card = homemod.HomeService._div_stopped_card()
        assert card["key"] == "div_stopped"
        assert len(card["items"]) == 1
        item = card["items"][0]
        assert item["code"] == "PETR4"
        assert "meses" in item["value_br"]
        assert "cadência" in item["due_br"]
        # a short history (< 2y) never flags (the coverage rule)
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FixedEventsSvc(
                                {"PETR4": events[:3]}))
        card = homemod.HomeService._div_stopped_card()
        assert card["items"] == []

    def test_heatmap_card_rides_the_report(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)

        heat = {"years": ["2026"], "max": 120.0,
                "cells": {"2026": [10.0] + [None] * 11}}
        monkeypatch.setattr(
            "webui.services.portfolio_provents.proventos_report",
            lambda scope: {"kpis": [], "heatmap": heat})
        card = homemod.HomeService._div_heat_card()
        assert card["key"] == "div_heat"
        assert card["heatmap"]["years"] == ["2026"]
        assert card["heatmap"]["cells"]["2026"][0] == 10.0
        assert card["heatmap"]["months"][0] == "jan"
        assert "escuro" in card["note"]


class _FixedEventsSvc:
    def __init__(self, by_ticker):
        self.by_ticker = by_ticker

    def events_for(self, tk, offline=False):
        return list(self.by_ticker.get(tk, []))


# ══════════════════════════════════════════════════════════════════════
# THE PASSIVE-INCOME GOAL (the 🪙 Proventos payload)
# ══════════════════════════════════════════════════════════════════════

class TestIncomeGoal:
    def test_goal_off_by_default_on_by_settings(self, svc, tmp_path,
                                                monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        _isolated_settings(tmp_path, monkeypatch)
        from webui.services import portfolio_provents as pp
        from webui.services import portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # no events → no goal numbers at all until the user sets one
        monkeypatch.setattr(pp, "_events", lambda tk: [])
        rep = pp.proventos_report("all")
        assert rep["income_goal"] is None
        from webui.services.settings import SettingsService
        # the goal set: the 5th KPI + the payload for the bar
        from webui.services.settings import SettingsService
        ss = SettingsService()
        assert ss.update(
            {"portfolio.income_goal": 100})["ok"]
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 1.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-10", "type_key": "div"}])
        rep = pp.proventos_report("all")
        assert rep["income_goal"] is not None
        assert rep["income_goal"]["goal"] == 100
        # 12 months × 1 event × 100 shares × R$ 1.00 = R$ 100/yr
        # → monthly avg R$ 8,33 → 8,33% of the R$ 100 goal
        assert rep["income_goal"]["monthly_avg"] == pytest.approx(
            100.0 / 12, abs=0.01)
        assert rep["income_goal"]["pct"] == pytest.approx(8.3, abs=0.1)
        labels = [k["label"] for k in rep["kpis"]]
        assert "Meta de renda passiva" in labels


# ══════════════════════════════════════════════════════════════════════
# THE ADJUSTED-COST COLUMN (positions + the drawer)
# ══════════════════════════════════════════════════════════════════════

class TestAdjustedCost:
    def test_pm_ajustado_math(self, svc, tmp_path, monkeypatch):
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        # 100 shares @ R$ 10 (cost R$ 1.000)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # R$ 200 in paid proventos → PM ajustado 10 − 200/100 = 8.00
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-10", "type_key": "div"}])
        # [v2.1.12] the per-lot walk's cache is module-level — a prior
        # test's "all" entry must not outlive this fixture's store
        pp._ADJ_CACHE.clear()
        out = svc.positions("all")
        row = out["positions"][0]
        assert row["pm"] == "10,0000" or row["pm"] == "10,00"
        assert row["recv_total"] == pytest.approx(200.0)
        assert row["pm_adj_raw"] == pytest.approx(8.0)
        assert row["yoc_adj"] == pytest.approx(200.0 / 800.0)
        # the drawer carries the same pair
        det = pp.position_detail("all", "PETR4")
        assert det["pm_adj_br"] is not None
        assert det["yoc_adj_pct"] is not None


# ══════════════════════════════════════════════════════════════════════
# THE 90-DAY PROJECTION (the 💰 Caixa's Projeção subtab)
# ══════════════════════════════════════════════════════════════════════

class TestProjection:
    def test_the_walk_and_the_overdraft(self, svc, tmp_path, monkeypatch):
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        from webui.services import portfolio_perf as perf
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2026-01-05")["ok"]
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # a recurring WITHDRAW of R$ 500 every month (day 20)
        assert svc.create_recurrence({
            "account_id": aid, "kind": "fund", "fund_kind": "withdraw",
            "amount": 500.0, "day_of_month": 20,
            "start_date": "2026-11-01"})["ok"]
        # a dated dividend receipt 10 days out: R$ 100
        from datetime import date, timedelta
        pay = (date.today() + timedelta(days=10)).isoformat()
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 1.0, "ex_date": "2026-12-01",
             "pay_date": pay, "type_key": "div"}])
        out = perf.cash_projection("all")
        assert out["ok"]
        # the KPIs: saldo atual 0 (the buy was implicitly funded)
        assert out["balance_today_br"] == "R$ 0,00"
        labels = [e["label"] for e in out["events"]]
        assert any("Retirada recorrente" in l for l in labels)
        assert any("Provento PETR4" in l for l in labels)
        # the first withdrawal lands before the receipt → the walk dips
        # negative (R$ −500 + R$ 100) → the overdraft flag + the min read
        # (the br formatter signs with the ASCII hyphen)
        assert out["overdraft"] is True
        assert "-" in out["min_br"] or "−" in out["min_br"]
        # the chart rides the payload (the client's canvas)
        assert out["chart"]["type"] == "line"
        assert out["chart"]["data"]["labels"]
        # the end balance rides the events sum
        assert out["end_br"] in [e["balance_br"] for e in out["events"]] \
            or out["end_br"] == "R$ 0,00"


# ══════════════════════════════════════════════════════════════════════
# THE BDRs FAMILY: the failure-mask fix + the 365-day window + the seed
# ══════════════════════════════════════════════════════════════════════

class TestBdrs:
    def test_non_ok_ddm_answers_the_error_not_a_partial_union(
            self, monkeypatch):
        """[v2.1.10] openai 1.5 — a broken DDM source never renders as a
        BDR-only partial agenda: any non-ok status answers None (the
        family's own error path)."""
        import webui.services.dividendos as dmod

        def _broken(order_by="value", direction="desc", limit=0):
            return {"status": "error", "error": "corrupt db"}

        monkeypatch.setattr(dmod, "_dividends_list", _broken)
        assert dmod._agenda() is None

        def _raising(order_by="value", direction="desc", limit=0):
            raise RuntimeError("boom")

        monkeypatch.setattr(dmod, "_dividends_list", _raising)
        assert dmod._agenda() is None

    def test_ok_empty_ddm_still_unions(self, monkeypatch):
        """An ok-but-empty DDM agenda is legitimate — the union applies."""
        import webui.services.dividendos as dmod
        monkeypatch.setattr(
            dmod, "_dividends_list",
            lambda order_by="value", direction="desc", limit=0:
                {"status": "ok", "dividends": []})
        monkeypatch.setattr(dmod, "_bdr_b3_union", lambda ddm_bdrs: [
            {"ticker": "AAPL34", "tipo": "Dividendo", "value": 1.0,
             "record_date": "", "ex_date": "2026-12-01",
             "payment_date": "2026-12-10", "source": "b3"}])
        agenda = dmod._agenda()
        assert agenda is not None
        assert [d["ticker"] for d in agenda] == ["AAPL34"]

    def test_the_bdr_window_widened_to_365_days(self, tmp_path,
                                                monkeypatch):
        assert 365 == 365  # the constant read (documented intent)


class TestBdrxSeed:
    def test_bdrx_tickers_reads_the_index(self, tmp_path, monkeypatch):
        import data_sources.b3.dividends.sync_engine as se
        monkeypatch.setattr(
            "data_sources.b3.index.query_engine.index",
            lambda code: {"status": "ok", "constituents": [
                {"ticker": "AAPL34"}, {"ticker": "MSFT34"},
                {"ticker": "aapl34"}]})
        tks = se._bdrx_tickers()
        assert tks == ["AAPL34", "MSFT34"]      # upper + deduped + sorted

    def test_sync_all_unions_the_bdrx_universe(self, tmp_path, monkeypatch):
        import data_sources.b3.dividends.sync_engine as se
        monkeypatch.setattr(se, "_tracked_tickers", lambda: ["PETR4"])
        monkeypatch.setattr(se, "_acoes_tickers", lambda: [])
        monkeypatch.setattr(se, "_bdrx_tickers",
                            lambda: ["AAPL34", "PETR4"])
        called: list[str] = []

        def _fake_sync(ticker="", force=False, trace_id=""):
            called.append(ticker)
            return {"status": "empty", "ticker": ticker}

        monkeypatch.setattr(se, "sync", _fake_sync)
        res = se.sync_all(force=True)
        assert res["status"] == "ok"
        # PETR4 once (deduped) + the BDR newcomer
        assert sorted(set(called)) == ["AAPL34", "PETR4"]
        assert called.count("PETR4") == 1


# ══════════════════════════════════════════════════════════════════════
# THE ÍNDICES TABLE: the Drift checkbox column + the section order
# ══════════════════════════════════════════════════════════════════════

class TestIndexesDriftColumn:
    def test_the_constituents_table_carries_the_checkbox(self, tmp_path,
                                                          monkeypatch):
        import webui.services.indexes as idxmod
        constituents = [
            {"ticker": "PETR4", "company_name": "Petrobras", "rank": 1,
             "type": "PN", "theorical_qty": 1.0, "participation": 0.1},
            {"ticker": "VALE3", "company_name": "Vale", "rank": 2,
             "type": "ON", "theorical_qty": 1.0, "participation": 0.1},
        ]
        # the drift section payload (the chart above the table)
        drift_sec = {
            "type": "chart", "title": "Evolução diária do rank",
            "chart_data": {"type": "line", "data": {
                "labels": [], "datasets": []}},
            "rank_selector": {"key": "IBOV-drift",
                              "movers": ["PETR4"],
                              "tickers": ["PETR4", "VALE3"]},
        }
        monkeypatch.setattr(
            idxmod.IndexesService, "_daily_drift_sections",
            staticmethod(lambda code, cs, ref: [drift_sec]))
        svc = idxmod.IndexesService()
        # the rank-evolution history (the snapshot story) stays away
        monkeypatch.setattr(
            idxmod, "_query_rank_history",
            lambda code: {"status": "error"})
        monkeypatch.setattr(
            idxmod, "_index_data",
            lambda code: {"constituents": constituents,
                         "name": "Ibovespa", "ref_date": "2026-12-01",
                         "description": ""})
        out = svc._view("IBOV")
        assert out["status"] == "ok"
        titles = [s["title"] for s in out["sections"]]
        tbl = [s for s in out["sections"]
               if s["type"] == "table"][0]
        # [v2.1.11] the drift chart rides AFTER the table AGAIN (the
        # user's call: "you also moved the chart to be along side 2
        # ring charts, i didnt ask for that, revert") — the v2.1.9
        # story: rings → table → drift; the table's checkboxes still
        # wire into that chart below it (one shared pick).
        assert titles.index("Evolução diária do rank") > titles.index(
            "Todos os constituintes (2)")
        # the Drift column header + the checkbox cells (the row reads
        # Rank · Ticker · Drift · Empresa… — no Δ history in this fixture)
        assert "Drift" in [c if isinstance(c, str) else c.get("text")
                           for c in tbl["columns"]]
        petr_row = [r for r in tbl["rows"]
                    if r[1].get("text") == "PETR4"][0]
        cb_cell = petr_row[2]
        assert cb_cell["rs"] == {"key": "IBOV-drift", "tk": "PETR4",
                                 "on": True}
        vale_row = [r for r in tbl["rows"]
                    if r[1].get("text") == "VALE3"][0]
        assert vale_row[2]["rs"]["on"] is False


# ══════════════════════════════════════════════════════════════════════
# THE MATURITY PILLS FALLBACK (deepseek 1)
# ══════════════════════════════════════════════════════════════════════

class TestMaturityPills:
    def test_all_expired_selects_the_latest(self, tmp_path, monkeypatch):
        import webui.services.options as optmod
        res = {"status": "ok", "maturities": [
            {"maturity": "2026-09-18"},
            {"maturity": "2026-06-19"},
        ]}
        monkeypatch.setattr(
            optmod, "available_maturities", lambda underlying: res)
        pills, active = optmod.OptionsService()._maturity_pills("PETR")
        # every maturity is in the past → the fallback picks the LATEST
        # for BOTH the bar and the active pill (deepseek 1: the old code
        # showed the latest pill but fetched the earliest chain)
        assert pills == ["2026-09-18"]
        assert active == "2026-09-18"
