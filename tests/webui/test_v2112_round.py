"""tests/webui/test_v2112_round.py — the v2.1.12 round's pins.

THE ROUND'S ASKS + the governança batch + the review fixes:
  • PM ajustado on an HONEST basis (openai's v2.1.10 caveats) — the
    per-lot walk (partial sales stop crediting the survivors with the
    whole book's cash) + the JCP leg net of the 15% IRRF.
  • ⭐ Alvo direction (openai's v2.1.10 review) — a target owns a SIDE
    (acima/abaixo); the hit test follows it (a BUY target below the
    price no longer reads "alvo alcançado" on day one).
  • The shareholders Governança batch — the entered/left diff, the
    inplit annotation, the float drop decoration, the float value KPI.
  • The insiders disclosure-lag pair — "Declarado em" + the lag
    histogram (a vlmo.db without the documents table degrades to "—").
  • The mistral 1 partial-year Δ% fix (the Anual table's current year
    reads "(parcial)" and its Δ% reads "—").
"""
from __future__ import annotations

import pytest


class _NoEventsSvc:
    """A shared offline proventos service with no events (the watch
    card's ex-date walk stays quiet)."""
    def events_for(self, tk, offline=False):
        return []


# ══════════════════════════════════════════════════════════════════════
# THE HONEST PM AJUSTADO — the per-lot walk (portfolio_provents)
# ══════════════════════════════════════════════════════════════════════

class TestAdjustedCostPerLot:

    def test_partial_sale_stops_crediting_the_survivors(self, svc, tmp_path,
                                                        monkeypatch):
        """openai's caveat (a): the old book-total division credited the
        remaining 10 shares with the ENTIRE proventos of the 100 bought
        (100 bought, 90 sold, one R$ 1,00/share event → the old PM
        ajustado read the survivors as having received R$ 100). The
        per-lot walk: the 10 survivors carry THEIR OWN R$ 10."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-01-05")["ok"]          # 100 @ 10
        assert _tx(svc, aid, type="sell", quantity=90, price=11.0,
                   date="2026-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk: [
            # ex BEFORE the sell: the 100 held earn 1.0/share = R$ 100
            {"rate": 1.0, "ex_date": "2026-01-10",
             "pay_date": "2026-01-30", "type_key": "div"}])
        pp._ADJ_CACHE.clear()
        out = pp.adjusted_cost_by_ticker("all")
        lot = out["PETR4"]
        assert lot["ok"] is True
        assert lot["qty"] == pytest.approx(10.0)
        # THE HONEST READ: the survivors earned 1.0 × 10 shares = R$ 10
        # (the old book-total math read R$ 100 — the whole book's cash)
        assert lot["recv_net"] == pytest.approx(10.0)
        # PM ajustado = (10×10 − 10) ÷ 10 = 9.00
        assert lot["pm_adj"] == pytest.approx(9.0)

    def test_jcp_pays_net_of_the_15_irff(self, svc, tmp_path, monkeypatch):
        """openai's caveat (b): the JCP leg read the GROSS rate while
        the cash ledger books NET-of-IRFF — a net-cash PM uses the
        15%-net rate (a R$ 2,00 JCP pays R$ 1,70/share)."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]          # 100 @ 10
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-30", "type_key": "jcp"}])
        pp._ADJ_CACHE.clear()
        lot = pp.adjusted_cost_by_ticker("all")["PETR4"]
        # 100 shares × R$ 2,00 × 0,85 = R$ 170 (never the gross 200)
        assert lot["recv_net"] == pytest.approx(170.0)
        assert lot["pm_adj"] == pytest.approx((1000.0 - 170.0) / 100.0)

    def test_two_lots_fifo_partial_crossing(self, svc, tmp_path,
                                            monkeypatch):
        """The FIFO walk: a sell that eats ALL of lot 1 + HALF of lot 2
        carries out lot 1's whole cash + half of lot 2's — the survivors
        (50 shares of lot 2) carry only their own half."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-01-05")["ok"]           # 100 @ 10
        assert _tx(svc, aid, date="2025-03-05",
                   price=20.0)["ok"]                            # 100 @ 20
        assert _tx(svc, aid, type="sell", quantity=150, price=15.0,
                   date="2026-06-05")["ok"]
        svc._test_quotes["PETR4"] = 25.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 1.0, "ex_date": "2026-01-10",
             "pay_date": "2026-01-30", "type_key": "div"}])
        pp._ADJ_CACHE.clear()
        lot = pp.adjusted_cost_by_ticker("all")["PETR4"]
        assert lot["qty"] == pytest.approx(50.0)                # lot 2 half
        assert lot["recv_net"] == pytest.approx(50.0)           # 1.0 × 50
        # PM ajustado = (50×20 − 50) ÷ 50 = 19.00
        assert lot["pm_adj"] == pytest.approx(19.0)

    def test_short_walk_reads_infeasible(self, svc, tmp_path, monkeypatch):
        """A walk that ever goes SHORT has no honest per-lot basis —
        ok=False and the positions column suppresses ("—")."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, type="sell", quantity=100, price=10.0,
                   date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk: [])
        pp._ADJ_CACHE.clear()
        out = pp.adjusted_cost_by_ticker("all")
        assert out["PETR4"]["ok"] is False
        assert out["PETR4"]["pm_adj"] is None
        row = svc.positions("all")["positions"][0]
        assert row["pm_adj"] is None
        assert row["pm_adj_raw"] is None

    def test_positions_column_reads_the_lot_walk(self, svc, tmp_path,
                                                 monkeypatch):
        """The positions() row wires the walk (the qty guard suppresses
        any drift between the walk and the engine's own replay)."""
        from tests.webui.conftest import _seed, _tx
        from webui.services import portfolio_provents as pp
        _uid, aid = _seed(svc)
        assert _tx(svc, aid, date="2025-06-05")["ok"]
        svc._test_quotes["PETR4"] = 12.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        monkeypatch.setattr(pp, "_events", lambda tk: [
            {"rate": 2.0, "ex_date": "2026-06-01",
             "pay_date": "2026-06-30", "type_key": "jcp"}])
        pp._ADJ_CACHE.clear()
        row = svc.positions("all")["positions"][0]
        # JCP líquido: 100 × 2 × 0,85 = 170 → PM ajustado 8,30
        assert row["recv_total"] == pytest.approx(170.0)
        assert row["pm_adj_raw"] == pytest.approx(8.30)
        assert row["yoc_adj"] == pytest.approx(170.0 / 830.0)


# ══════════════════════════════════════════════════════════════════════
# THE ⭐ ALVO DIRECTION (openai's v2.1.10 review)
# ══════════════════════════════════════════════════════════════════════

class TestAlvoDirection:

    @staticmethod
    def _watch(svc, close=38.0, refdate="2026-12-05"):
        assert svc.add_watch({"ticker": "PETR4"})["ok"]
        svc._test_quotes["PETR4"] = close
        svc._test_refdates["PETR4"] = refdate
        # the quotes memo must not outlive a hand-set price (the same
        # reset the engine suite's overview tests apply)
        svc._quotes = None
        svc._quotes_seen = set()

    @staticmethod
    def _requote(svc, close):
        svc._test_quotes["PETR4"] = close
        svc._quotes = None
        svc._quotes_seen = set()

    def test_buy_target_below_does_not_hit_on_day_one(self, svc, tmp_path,
                                                      monkeypatch):
        """The old hit test (`close >= target`) lit a BUY target below
        the current price immediately — a "abaixo" target now waits for
        the price to FALL to it."""
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import SettingsService
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        assert SettingsService().update({"portfolio.watch_targets":
                                         {"PETR4": {"price": 30.0,
                                                    "dir": "abaixo"}}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_raw"] == 30.0
        assert row["target_dir"] == "abaixo"
        assert row["target_hit"] is False       # 38 > 30 — still waiting
        # and it HITS when the price falls to it
        self._requote(svc, 29.5)
        assert svc.overview()["tickers"][0]["target_hit"] is True

    def test_sell_target_above_hits_when_risen(self, svc, tmp_path,
                                               monkeypatch):
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import SettingsService
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        assert SettingsService().update({"portfolio.watch_targets":
                                         {"PETR4": {"price": 45.0,
                                                    "dir": "acima"}}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False       # 38 < 45 — has to climb
        self._requote(svc, 45.1)
        assert svc.overview()["tickers"][0]["target_hit"] is True

    def test_legacy_number_infers_the_side(self, svc, tmp_path,
                                           monkeypatch):
        """A bare number (the pre-v2.1.12 shape) stays valid — the side
        infers from the close (above = sell target, below = buy)."""
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import settings_service
        _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        # the SINGLETON owns the writes (the production path — a fresh
        # instance's same-tick atomic write can share the singleton's
        # st_mtime_ns baseline and read stale)
        assert settings_service().update({"portfolio.watch_targets":
                                          {"PETR4": 30.0}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_raw"] == 30.0
        assert row["target_dir"] == "abaixo"    # 30 < 38 → a buy target
        assert row["target_hit"] is False
        assert settings_service().update({"portfolio.watch_targets":
                                          {"PETR4": 50.0}})["ok"]
        row = svc.overview()["tickers"][0]
        assert row["target_dir"] == "acima"
        assert row["target_hit"] is False

    def test_settings_map_accepts_the_price_dir_shape(self, tmp_path,
                                                      monkeypatch):
        from tests.webui.conftest import _isolated_settings
        from webui.services.settings import SettingsService
        _isolated_settings(tmp_path, monkeypatch)
        ss = SettingsService()
        assert ss.update({"portfolio.watch_targets": {
            "PETR4": {"price": 30.0, "dir": "abaixo"},
            "VALE3": {"price": 62.5, "dir": "acima"},
            "BOVA11": 129.9,                    # legacy shape stays
        }})["ok"]
        got = ss.get("portfolio.watch_targets")
        assert got["PETR4"] == {"price": 30.0, "dir": "abaixo"}
        assert got["VALE3"] == {"price": 62.5, "dir": "acima"}
        assert got["BOVA11"] == 129.9

    def test_the_painel_card_follows_the_direction(self, svc, tmp_path,
                                                    monkeypatch):
        """The ⚠️ Alertas card's 🎯 row shares the direction-aware hit
        test (and names the side: 'alvo 30,00 ↓')."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        self._watch(svc, close=38.0)
        from webui.services.settings import SettingsService
        assert SettingsService().update({"portfolio.watch_targets":
                                         {"PETR4": {"price": 30.0,
                                                    "dir": "abaixo"}}})["ok"]
        # the card reads the module SINGLETON — point it at the fixture
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        # a shared offline proventos service: no events (quiet ex-date)
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _NoEventsSvc())
        card = homemod.HomeService._watch_alert_card()
        assert not [i for i in card["items"] if i["flag"] == "🎯"]
        self._requote(svc, 29.9)
        card = homemod.HomeService._watch_alert_card()
        hit = [i for i in card["items"] if i["flag"] == "🎯"]
        assert hit and "↓" in hit[0]["due_br"]


# ══════════════════════════════════════════════════════════════════════
# THE SHAREHOLDERS GOVERNANÇA BATCH
# ══════════════════════════════════════════════════════════════════════

def _sh(name, doc, pct_total, qty=1_000_000):
    return {"acionista": name, "cpf_cnpj": doc, "tipo_pessoa": "PJ",
            "controlador": False, "pct_on": None, "pct_pn": None,
            "pct_total": pct_total, "qtd_on": None, "qtd_pn": None,
            "qtd_total": qty}


class TestChangesBlock:

    def test_the_diff_classifies_and_reads_in_pp(self):
        """Entrou / Saiu / Aumentou / Reduziu by normalized CPF/CNPJ,
        Δ in p.p. of % Total — and "Saiu" reads 'saiu da lista', never
        'vendeu tudo'."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ", "123.456.789-01", 10.0),
                _sh("Fundos Itaú", "98765432000199", 5.5),
                _sh("Novo Fundo", "11122233344", 3.0),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Previ", "12345678901", 8.0),        # masked vs raw
                _sh("Fundos Itaú", "98.765.432/0001-99", 5.0),
                _sh("Saiu do Rank", "99988877766", 4.0),
            ]},
        ]
        sec = ShareholdersService._changes_block(filings)
        assert sec is not None
        assert sec["title"].startswith("Mudanças vs o formulário anterior")
        sit = {r[0]["text"]: r for r in sec["rows"]}
        # Aumentou +2.0 p.p. — the masked/raw CNPJ normalization worked
        assert "Previ" in sit
        assert "Aumentou" in sit["Previ"][1]
        assert sit["Previ"][3] == "+2,00 p.p."
        assert "Fundos Itaú" in sit
        assert "Aumentou" in sit["Fundos Itaú"][1]
        assert sit["Fundos Itaú"][3] == "+0,50 p.p."
        # Entrou (no previous row for the key)
        assert "Novo Fundo" in sit
        assert "Entrou" in sit["Novo Fundo"][1]
        assert sit["Novo Fundo"][3] == "—"
        # Saiu — "saiu da lista", never "vendeu tudo"
        assert "Saiu do Rank" in sit
        assert "Saiu" in sit["Saiu do Rank"][1]
        assert "não necessariamente" in sit["Saiu do Rank"][4]
        # the description carries the inplit guard + threshold caveat
        assert "nunca quantidades absolutas" in sec["description"]
        assert "não significa que vendeu tudo" in sec["description"]

    def test_one_filing_reads_no_block(self):
        """The first filing year has no previous to diff — the block
        simply doesn't render."""
        from webui.services.shareholders import ShareholdersService
        assert ShareholdersService._changes_block(
            [{"data_referencia": "2026-12-31",
              "shareholders": [_sh("Previ", "123", 10.0)]}]) is None


class TestFreeFloatTable:

    def test_the_qtde_column_and_the_inplit_annotation(self):
        """The Qtde Circ. column rides the table and a ≥ 2× consecutive
        quantity jump reads the ⚠️ provável inplit/desdobramento."""
        from webui.services.shareholders import ShareholdersService
        periods = [
            {"data_referencia": "2026-12-31",
             "pct_on_circulacao": 30.0, "pct_pn_circulacao": 40.0,
             "pct_total_circulacao": 35.0, "qtd_on_circulacao": 1e9,
             "qtd_pn_circulacao": 1e9, "qtd_total_circulacao": 2e9,
             "qtd_acionistas_pf": 100, "qtd_acionistas_pj": 20,
             "qtd_acionistas_inst": 5, "data_ultima_assembleia": None},
            {"data_referencia": "2025-12-31",
             "pct_on_circulacao": 30.0, "pct_pn_circulacao": 40.0,
             "pct_total_circulacao": 34.0, "qtd_on_circulacao": 1e8,
             "qtd_pn_circulacao": 1e8, "qtd_total_circulacao": 2e8,
             "qtd_acionistas_pf": 90, "qtd_acionistas_pj": 18,
             "qtd_acionistas_inst": 4, "data_ultima_assembleia": None},
        ]
        sec = ShareholdersService()._ff_table(periods)
        assert "Qtde Circ. (ON+PN)" in sec["columns"]
        jump = sec["rows"][0][4]           # the LATEST row's Qtde cell
        assert isinstance(jump, dict) and "⚠️" in jump["text"]
        assert "inplit/desdobramento" in jump["tooltip"]
        assert "inplit" in sec["note"]     # the note names it too

    def test_the_float_drop_decoration(self):
        """The latest row's % Total Circ. cell carries the ▼ X p.p. vs
        ano anterior decoration (openai's compromise — a cell read, NOT
        a Painel card)."""
        from webui.services.shareholders import ShareholdersService
        periods = [
            {"data_referencia": "2026-12-31",
             "pct_on_circulacao": None, "pct_pn_circulacao": None,
             "pct_total_circulacao": 30.0, "qtd_on_circulacao": None,
             "qtd_pn_circulacao": None, "qtd_total_circulacao": None,
             "qtd_acionistas_pf": None, "qtd_acionistas_pj": None,
             "qtd_acionistas_inst": None,
             "data_ultima_assembleia": None},
            {"data_referencia": "2025-12-31",
             "pct_on_circulacao": None, "pct_pn_circulacao": None,
             "pct_total_circulacao": 35.5, "qtd_on_circulacao": None,
             "qtd_pn_circulacao": None, "qtd_total_circulacao": None,
             "qtd_acionistas_pf": None, "qtd_acionistas_pj": None,
             "qtd_acionistas_inst": None,
             "data_ultima_assembleia": None},
        ]
        sec = ShareholdersService()._ff_table(periods)
        cell = sec["rows"][0][3]
        assert isinstance(cell, dict)
        assert "▼" in cell["text"]
        assert "5,50 p.p." in cell["text"]
        assert "CAIU" in cell["tooltip"]


# ══════════════════════════════════════════════════════════════════════
# THE INSIDERS DISCLOSURE-LAG PAIR
# ══════════════════════════════════════════════════════════════════════

class TestDisclosureLag:

    def test_the_declarado_em_and_lag_columns(self):
        """The table carries the delivery pair — "Declarado em" +
        "+Nd" — and a missing vlmo_documents reads the honest "—"."""
        from webui.services.insiders import InsiderService
        movements = [
            {"Data_Movimentacao": "2026-06-03", "Tipo_Cargo": "Diretor",
             "Tipo_Movimentacao": "Compra à vista", "Tipo_Ativo": "AÇÕES",
             "Quantidade": 1000, "Preco_Unitario": 38.0, "Volume": 38000.0,
             "Data_Entrega": "2026-06-09"},
            {"Data_Movimentacao": "2026-05-10", "Tipo_Cargo": "Diretor",
             "Tipo_Movimentacao": "Venda à vista", "Tipo_Ativo": "AÇÕES",
             "Quantidade": 500, "Preco_Unitario": 37.0, "Volume": 18500.0,
             "Data_Entrega": None},
        ]
        svc = InsiderService()
        rows = svc._tx_rows(movements)
        assert "Declarado em" in svc._tx_table(movements, "t", "n")["columns"]
        assert "Lag" in svc._tx_table(movements, "t", "n")["columns"]
        # moved on the 3rd, the market could only know on the 9th: +6d
        entrega_cell = rows[0][7]
        assert entrega_cell["text"] == "09/06/2026"
        assert rows[0][8]["text"] == "+6d"
        # the pre-v2.1.12 sync (no documents table) → "—"
        assert rows[1][7]["text"] == "—"
        assert rows[1][8]["text"] == "—"

    def test_the_lag_histogram_buckets(self):
        from webui.services.insiders import InsiderService
        movements = [
            {"Data_Movimentacao": "2026-06-03", "Data_Entrega": "2026-06-03"},
            {"Data_Movimentacao": "2026-06-01", "Data_Entrega": "2026-06-02"},
            {"Data_Movimentacao": "2026-05-01", "Data_Entrega": "2026-05-13"},
            {"Data_Movimentacao": "2026-04-01", "Data_Entrega": None},
        ]
        hist = InsiderService()._lag_histogram(movements)
        assert hist is not None
        ds = hist["chart_data"]["data"]["datasets"][0]["data"]
        assert ds == [1, 1, 0, 0, 1]       # no dia · 1–2 · 3–5 · 6–10 · >10
        assert "entrega" in hist["title"].lower() or "Atraso" in hist["title"]

    def test_no_documents_no_histogram(self):
        """A vlmo.db synced without the documents table → the histogram
        honestly skips (None), never a fake all-zero read."""
        from webui.services.insiders import InsiderService
        movements = [{"Data_Movimentacao": "2026-06-01",
                      "Data_Entrega": None}]
        assert InsiderService()._lag_histogram(movements) is None


# ══════════════════════════════════════════════════════════════════════
# THE PARTIAL-YEAR Δ% (mistral 1 + deepseek 4)
# ══════════════════════════════════════════════════════════════════════

class TestPartialYearDelta:

    def test_the_current_year_reads_parcial_and_no_yoy(self, monkeypatch):
        """The Anual table's current-year row: "(parcial)" on the year
        cell, "—" on the Δ% — never a half-built year vs a full one."""
        from datetime import date as _d
        import webui.services.proventos as pv
        monkeypatch.setattr(
            pv.ProventosService, "_events",
            lambda self, tk, offline=False: [
                # 2024: 1 event (the honest YoY baseline for 2025)
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2024-06-10", "pay_date": "2024-06-30",
                 "event_date": "2024-06-10", "year": 2024},
                # last year: 2 events; this year: 1 so far
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2025-06-10", "pay_date": "2025-06-30",
                 "event_date": "2025-06-10", "year": 2025},
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2025-11-10", "pay_date": "2025-11-30",
                 "event_date": "2025-11-10", "year": 2025},
                {"type": "Dividendo", "type_key": "div", "rate": 0.5,
                 "ex_date": f"{_d.today().year}-02-10",
                 "pay_date": f"{_d.today().year}-02-28",
                 "event_date": f"{_d.today().year}-02-10",
                 "year": _d.today().year},
            ])
        out = pv.ProventosService().anual("PETR4")
        sec = out["sections"][0]
        # newest first: the CURRENT year is row 0
        assert sec["rows"][0][0] == f"{_d.today().year} (parcial)"
        assert sec["rows"][0][6] == "—"          # Δ% suppressed
        # the PREVIOUS full year keeps its honest YoY
        assert sec["rows"][1][0] == str(_d.today().year - 1)
        assert sec["rows"][1][6] == "100,00%"   # the pct spec has no sign
