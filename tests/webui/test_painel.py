"""tests/webui/test_painel.py — the Painel (home page) area.

Every moving part of the home page: the ticker KPI cards (the
snapshot window + the quotes_for fallback + the 52w range/spark), the
macro KPIs, the ranking cards, the 💼 RESUMO / ⏸️ STOPPED / 🔥 HEATMAP
portfolio cards, the ⚠️ Alertas surface, the market-snapshot
degradation and the layout schema the settings box drives.

[v2.1.12.1 manifest] absorbed: test_home.py (whole file) +
test_v2110_round.py::TestNewCards (renamed TestPortfolioCards) + its
_FixedEventsSvc helper. The per-round file is gone — the standing
rule (INSTRUCTIONS.md §20: one file per AREA) holds again.

Run:  python -m pytest tests/webui/test_painel.py -v"""

from __future__ import annotations

import re


from tests.webui.conftest import _fake_quotes_for, _fake_range_52w, _isolated_settings, _snap_fixture


# ══════════════════════════════════════════════════════════════════════════
# FROM test_home.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_home.py — the Painel (home page) area.
#
# The home page's every moving part, one section per surface:
#
# 1. THE TICKER KPI CARDS — home.ticker_kpis drives the row (ANY
# share-like instrument, order preserved, cleaned at read), the
# quotes_for() fallback fills symbols the snapshot window missed,
# the 52-week range + spark ride every card, the pos_52/volume
# extras, and the default BOVA11/SMAL11/IVVB11 trio.
# 2. THE RANKING CARDS — the BDR twins (Maiores Altas/Quedas BDR, the
# *34 universe, the liquidity gate, natives-only core cards), the
# standardized "ticker - extra - price - %" row and the home.cards
# select/order setting.
# 3. THE KPIs MACRO — home.kpis selects and orders the first set
# (per-KPI degradation, the family engines stay lazy), the Mercado
# families complete (the juros "mercado" twins + the ano
# acumulados) and their degradation names each sync source.
# 4. THE PRICE PILL — every price on the Painel wears the Ações
# 26-range palette (the shared contract.price_pill builder).
# 5. THE MEMO + THE PAGES — the 60s payload memo busts on a settings
# save, the ⚙️ manage button renders, and /webui/tools carries all
# three family pills (Comparação + Screener + Backtest).
#
# Run:  python -m pytest tests/webui/test_home.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. The ticker KPI cards ──────────────────────────────────────────────────

def test_ticker_kpis_setting_drives_the_cards(tmp_path, monkeypatch):
    """home.ticker_kpis owns the row: ANY share-like instrument, order
    preserved, typos/lowercase/dupes cleaned at read."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    from webui.services.settings import settings_service
    res = settings_service().update({"home.ticker_kpis":
                                     ["petr4", "AAPL34", "HGBS11", "BOVA11",
                                      "PETR4", "bad!!"]})
    assert res["ok"], res.get("errors")

    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    # lowercase normalized, dupe dropped, the invalid shape dropped
    assert [c["ticker"] for c in cards] == ["PETR4", "AAPL34", "HGBS11", "BOVA11"]
    # the instrument badge — a normal stock, a BDR, a FII, an ETF
    assert [c["kind"] for c in cards] == ["Ação", "BDR", "FII", "ETF"]
    assert cards[0]["value"] == "R$ 40,87"
    assert cards[1]["variation"].startswith("+")     # AAPL34 rose
    assert cards[3]["variation"].startswith("+")     # BOVA11 rose


def test_quotes_for_fallback_fills_the_snapshot_gaps(tmp_path, monkeypatch):
    """A symbol the snapshot window missed (10+ sessions silent) still
    gets its LAST TRADED price via quotes_for()."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_quotes_for", _fake_quotes_for)
    from webui.services.settings import settings_service
    assert settings_service().update({"home.ticker_kpis": ["POMO4", "BOVA11"]})["ok"]

    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    # POMO4 came from the fallback (not in the snapshot)
    assert by_tk["POMO4"]["value"] == "R$ 2,44"
    assert by_tk["POMO4"]["name"] == "MARCOPOLO"
    assert by_tk["POMO4"]["kind"] == "Ação"
    # BOVA11 from the snapshot, unchanged
    assert by_tk["BOVA11"]["value"] == "R$ 129,35"


def test_ticker_cards_carry_the_52_week_range(tmp_path, monkeypatch):
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_range_52w", _fake_range_52w)
    from webui.services.settings import settings_service
    assert settings_service().update({"home.ticker_kpis": ["BOVA11", "SMAL11"]})["ok"]

    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    assert by_tk["BOVA11"]["high_52"] == "R$ 140,10"
    assert by_tk["BOVA11"]["low_52"] == "R$ 118,30"
    # a symbol absent from the 52w window degrades to None ("—")
    assert by_tk["SMAL11"]["high_52"] is None
    assert by_tk["SMAL11"]["low_52"] is None


def test_ticker_cards_carry_negocios_do_dia(tmp_path, monkeypatch):
    """[v2.0.20] The 2×2 bottom grid's fourth cell — Negócios (dia), the
    session's trade count (COTAHIST's own TOTNEG, the same quote row the
    Volume reads; the user's ask for the two-column bottom layout)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.ticker_kpis": ["PETR4", "BOVA11"]})["ok"]
    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    # the snapshot fixture: PETR4 88.000 negócios, BOVA11 9.000
    assert by_tk["PETR4"]["trades"] == "88.000"
    assert by_tk["BOVA11"]["trades"] == "9.000"


def test_ticker_cards_carry_the_spark(tmp_path, monkeypatch):
    """_ticker_cards ships the 52-week series per card; a symbol the
    window missed renders spark-less (the middle third's empty state)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_series_52w", lambda s, max_points=40: {
        "status": "ok",
        "symbols": [{"ticker": "BOVA11",
                     "points": [118.3, 125.0, 129.35], "last": 129.35}]})
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.ticker_kpis": ["BOVA11", "PETR4"]})["ok"]
    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    assert by_tk["BOVA11"]["spark"] == [118.3, 125.0, 129.35]
    assert by_tk["PETR4"]["spark"] is None          # not in the window


def test_ticker_card_position_and_volume(tmp_path, monkeypatch):
    """The ticker card's extra info: pos_52 (where the close sits in the
    52-week range) and the day's financial volume — the MEDIUM size's
    content ("in length a bit bigger to display more info")."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_range_52w", _fake_range_52w)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.ticker_kpis": ["BOVA11", "SMAL11"]})["ok"]

    from webui.services.home import HomeService
    cards = HomeService()._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    # BOVA11: close 129,35 in [118,30 .. 140,10] → (11,05 / 21,80) = 50,7%
    assert by_tk["BOVA11"]["pos_52"] == 51
    assert by_tk["BOVA11"]["volume"] == "R$ 1,00 mi"
    # SMAL11: absent from the 52w window → no bar, volume still shows
    assert by_tk["SMAL11"]["pos_52"] is None
    assert by_tk["SMAL11"]["volume"] == "R$ 1,00 mi"
    # the bounds math — the fixture's POMO4 window
    from webui.services.home import _pos_52
    assert _pos_52(2.44, 3.10, 2.20) == 27       # (0,24 / 0,90) = 26,7 → 27
    assert _pos_52(2.20, 3.10, 2.20) == 0        # at the low
    assert _pos_52(3.10, 3.10, 2.20) == 100      # at the high
    assert _pos_52(2.44, 2.50, 2.50) is None     # degenerate window
    assert _pos_52(None, 3.10, 2.20) is None


def test_ticker_cards_default_trio(tmp_path, monkeypatch):
    """[v1.28.1→v1.28.3] the ETF row became the TICKER CARDS — the
    default home.ticker_kpis (BOVA11/SMAL11/IVVB11) still leads the
    grid, now as ranking-card-sized quote cards with the ETF badge
    ("kpi for the ETF are too large, make them the size of card of
    ranking like IBOV · Top 10")."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.home as homemod
    monkeypatch.setattr(homemod, "_quotes_for",
                        lambda s: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_range_52w",
                        lambda s: {"status": "not_synced"})
    from webui.services.home import HomeService
    snap = _snap_fixture()
    quotes = HomeService._quotes(snap)
    cards = HomeService()._ticker_cards(quotes)
    assert [c["ticker"] for c in cards] == ["BOVA11", "SMAL11", "IVVB11"]
    assert all(c["kind"] == "ETF" for c in cards)
    assert cards[0]["value"] == "R$ 129,35"
    assert cards[0]["variation"].startswith("+")
    assert cards[1]["variation"].startswith("-")   # SMAL11 fell
    assert all("COTAHIST" in c["tooltip"] for c in cards)
    # cotahist fully down (no snapshot quotes, no fallback) → the cards
    # still render, degraded per-card ("—" cells — the house rule)
    degraded = HomeService()._ticker_cards(None)
    assert [c["ticker"] for c in degraded] == ["BOVA11", "SMAL11", "IVVB11"]
    assert all(c["value"] == "—" for c in degraded)


# ── 2. The ranking cards ─────────────────────────────────────────────────────

def test_baixas_bdr_is_the_losers_twin():
    from webui.services.home import HomeService
    cards = HomeService()._ranking_cards(_snap_fixture())
    losers = next(c for c in cards if c["key"] == "baixas_bdr")
    assert losers["title"] == "Maiores Quedas BDR"
    # ascending variation — the falling BDR leads; the tail is the same
    # top-N-of-the-universe semantics the v1.28.1 gainers card uses
    assert [i["ticker"] for i in losers["items"]] == ["MSBR34", "AAPL34"]
    assert losers["items"][0]["variation"].startswith("-")
    # the liquidity gate applies to the losers card too
    snap = _snap_fixture()
    for s in snap["symbols"]:
        if s["bdi_code"] in (34, 35, 36):
            s["trade_count"] = 3
    dead = HomeService()._ranking_cards(snap)
    assert next(c for c in dead if c["key"] == "baixas_bdr")["items"] == []


def test_bdr_gainers_card_scopes_to_the_bdr_suffixes():
    from webui.services.home import HomeService
    cards = HomeService()._ranking_cards(_snap_fixture())
    bdr = next(c for c in cards if c["key"] == "altas_bdr")
    assert bdr["title"] == "Maiores Altas BDR"
    assert [i["ticker"] for i in bdr["items"]] == ["AAPL34", "MSBR34"]
    assert bdr["items"][0]["variation"].startswith("+")
    # [v1.28.2] the BDR movers sit AFTER the native baixas (natives
    # first, the instrument slices after); [v1.28.10] the family grew to
    # SIXTEEN cards — 4 kinds × {nativas, ETF, FII, BDR} — every kind's
    # instrument twins grouped together
    keys = [c["key"] for c in cards]
    assert keys == [
        "negocios", "negocios_etf", "negocios_fii", "negocios_bdr",
        "volumes", "volumes_etf", "volumes_fii", "volumes_bdr",
        "altas", "altas_etf", "altas_fii", "altas_bdr",
        "baixas", "baixas_etf", "baixas_fii", "baixas_bdr"]
    # the four gainers cards, then the four losers — the catalog's order
    assert keys.index("altas_bdr") > keys.index("altas")
    assert keys.index("baixas") > keys.index("altas_bdr")
    # [v1.28.2] the four NATIVE ranking cards stay natives-only (bdi 2):
    # the snapshot universe spans ETFs/FIIs/BDRs, so the equities slice
    # is explicit — the cards' content is unchanged (a BDR can no longer
    # lead Maiores Altas; an ETF can't top Mais Negócios)
    altas = next(c for c in cards if c["key"] == "altas")
    assert [i["ticker"] for i in altas["items"]] == ["PETR4"]
    negocios = next(c for c in cards if c["key"] == "negocios")
    assert [i["ticker"] for i in negocios["items"]] == ["PETR4"]
    # the degraded branch carries ALL SIXTEEN (cotahist down — every
    # ranking kind, every instrument slice)
    dead = HomeService()._ranking_cards({"status": "not_synced"})
    assert [c["key"] for c in dead] == [
        "negocios", "negocios_etf", "negocios_fii", "negocios_bdr",
        "volumes", "volumes_etf", "volumes_fii", "volumes_bdr",
        "altas", "altas_etf", "altas_fii", "altas_bdr",
        "baixas", "baixas_etf", "baixas_fii", "baixas_bdr"]
    assert all(c["error"] for c in dead)


def test_bdr_gainers_respect_the_liquidity_gate():
    from webui.services.home import HomeService
    snap = _snap_fixture()
    # both BDRs below the 100-trade gate → the card renders empty
    for s in snap["symbols"]:
        if s["bdi_code"] in (34, 35, 36):
            s["trade_count"] = 3
    cards = HomeService()._ranking_cards(snap)
    bdr = next(c for c in cards if c["key"] == "altas_bdr")
    assert bdr["items"] == []


def test_instrument_twins_scope_to_their_universes():
    """[v1.28.10] The family complete — every ranking kind carries its
    ETF / FII / BDR twins: negócios/volumes scoped by bdi_code (14=ETF,
    12=FII) and the is_bdr predicate for BDR, all on the same row
    grammar; the movers keep the >= 100-trades liquidity gate on every
    slice, negócios/volumes keep having none."""
    from webui.services.home import HomeService
    cards = {c["key"]: c for c in
             HomeService()._ranking_cards(_snap_fixture())}

    # negócios: the ETF card shows the ETF universe ONLY (PETR4's 88000
    # trades can't leak in), the FII card HGBS11, the BDR card the pair
    assert [i["ticker"] for i in cards["negocios_etf"]["items"]] == \
        ["BOVA11", "SMAL11", "IVVB11"]
    assert [i["ticker"] for i in cards["negocios_fii"]["items"]] == ["HGBS11"]
    assert [i["ticker"] for i in cards["negocios_bdr"]["items"]] == \
        ["AAPL34", "MSBR34"]
    assert cards["negocios_etf"]["title"] == "Mais Negócios ETF"
    assert cards["negocios_fii"]["items"][0]["extra"]["label"] == "negócios"

    # volumes: same scoping, the volume riding the extra slot
    assert [i["ticker"] for i in cards["volumes_etf"]["items"]] == \
        ["BOVA11", "SMAL11", "IVVB11"]
    assert [i["ticker"] for i in cards["volumes_fii"]["items"]] == ["HGBS11"]
    assert [i["ticker"] for i in cards["volumes_bdr"]["items"]] == \
        ["AAPL34", "MSBR34"]
    assert cards["volumes_fii"]["title"] == "Maiores Volumes (R$) FII"
    assert cards["volumes_etf"]["items"][0]["extra"]["label"] == "volume"

    # movers: the top-N-of-the-universe semantics every movers card uses
    # (the fixture's 3 liquid ETFs all fit in top-10): BOVA11 leads the
    # ETF gainers (desc), SMAL11 the ETF losers (asc); HGBS11 is the
    # lone FII on both; the BDR twins keep their shape
    assert [i["ticker"] for i in cards["altas_etf"]["items"]] == \
        ["BOVA11", "IVVB11", "SMAL11"]
    assert [i["ticker"] for i in cards["baixas_etf"]["items"]] == \
        ["SMAL11", "IVVB11", "BOVA11"]
    assert [i["ticker"] for i in cards["altas_fii"]["items"]] == ["HGBS11"]
    assert [i["ticker"] for i in cards["baixas_fii"]["items"]] == ["HGBS11"]
    assert [i["ticker"] for i in cards["altas_bdr"]["items"]] == \
        ["AAPL34", "MSBR34"]
    assert cards["baixas_fii"]["title"] == "Maiores Quedas FII"
    # no extra on movers rows — the client fills the slot with the NAME
    assert cards["altas_etf"]["items"][0]["extra"] is None

    # the liquidity gate applies to every movers twin (all ETFs under
    # 100 trades → both movers empty), while negócios/volumes NEVER had
    # one (the ETF cards stay populated)
    snap = _snap_fixture()
    for s in snap["symbols"]:
        if s["bdi_code"] == 14:
            s["trade_count"] = 3
    dead = {c["key"]: c for c in HomeService()._ranking_cards(snap)}
    assert dead["altas_etf"]["items"] == []
    assert dead["baixas_etf"]["items"] == []
    assert dead["negocios_etf"]["items"]
    assert dead["volumes_etf"]["items"]


def test_ranking_rows_are_standardized(tmp_path, monkeypatch):
    """"ticker - that extra info - price - %": the volumes card's
    COTAÇÃO is the main value (pill and all) with the volume riding the
    info slot; the altas/baixas rows carry no extra (the NAME fills the
    slot client-side); the negócios card keeps its negócios extra."""
    _isolated_settings(tmp_path, monkeypatch)
    from webui.services.home import HomeService
    rank = {c["key"]: c for c in
            HomeService()._ranking_cards(_snap_fixture())}

    # volumes: price is the MAIN value now, volume rides the extra
    vol = rank["volumes"]["items"][0]
    assert vol["value"].startswith("R$ ") and "mi" not in vol["value"] \
        or vol["value"] == "R$ 40,87"
    assert vol["price"]["range"]
    assert vol["extra"]["label"] == "volume"
    assert vol["extra"]["text"].startswith("R$")
    assert "price" not in vol["extra"]

    # negócios keeps its extra; the price is the main value with the pill
    neg = rank["negocios"]["items"][0]
    assert neg["extra"]["label"] == "negócios"
    assert neg["value"] == "R$ 40,87"
    assert neg["price"]["range"] == "40 \u2264 X < 50 \u2014 Alta"

    # altas/baixas (+BDR twins): no extra — the client fills the info
    # slot with the NAME
    for key in ("altas", "baixas", "altas_bdr", "baixas_bdr"):
        for item in rank[key]["items"]:
            assert item["extra"] is None
            assert item["name"]
            assert item["price"]["range"]


def test_cards_setting_selects_and_orders(tmp_path, monkeypatch):
    """home.cards picks WHICH boxes render and in WHAT order — unknown
    keys drop at read; the catalog (all 18) always rides the payload."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})   # ibov degrades
    from webui.services.settings import settings_service
    res = settings_service().update({"home.cards": ["baixas_bdr", "ibov", "nope"]})
    assert res["ok"], res.get("errors")

    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([], None, None, None)    # no SGS/live reads here
    payload = svc._compute()
    assert [c["key"] for c in payload["cards"]] == ["baixas_bdr", "ibov"]
    assert payload["cards"][0]["title"] == "Maiores Quedas BDR"
    # the degraded ibov card still renders (its own error message)
    assert payload["cards"][1]["error"]
    # the catalog — all 18, canonical order, for the ⚙️ box
    assert [c["key"] for c in payload["card_catalog"]] == [
        "ibov", "smll",
        "negocios", "negocios_etf", "negocios_fii", "negocios_bdr",
        "volumes", "volumes_etf", "volumes_fii", "volumes_bdr",
        "altas", "altas_etf", "altas_fii", "altas_bdr",
        "baixas", "baixas_etf", "baixas_fii", "baixas_bdr"]
    assert "etfs" not in payload          # the v1.28.1 row key is gone


def test_empty_cards_setting_renders_no_boxes(tmp_path, monkeypatch):
    """An explicitly empty home.cards is the user's choice — only the
    ticker KPI cards remain on the grid."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    from webui.services.settings import settings_service
    assert settings_service().update({"home.cards": []})["ok"]

    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([], None, None, None)
    payload = svc._compute()
    assert payload["cards"] == []
    assert len(payload["ticker_cards"]) == 3        # the default trio


# ── 3. The KPIs macro ────────────────────────────────────────────────────────

def test_kpis_setting_selects_and_orders(tmp_path, monkeypatch):
    """home.kpis owns the macro KPI row: order preserved, unknown keys
    dropped, the 13-key catalog rides the payload; the schema default
    is the v2.0.18 twelve — the v1.21 seven closed by the LIVE
    indices/crypto block."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_last",
                        lambda code: {"status": "ok", "value": 0.05,
                                      "ref_date": "2026-11-24"})
    monkeypatch.setattr(homemod, "_observations",
                        lambda code, rows: [{"ref_date": "2026-10-31",
                                             "value": 0.5}])
    monkeypatch.setattr(homemod, "_rolling_12m",
                        lambda obs: [{"acum_12m": 4.5}])
    monkeypatch.setattr(homemod, "_infl_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10", "month_value": 0.4,
        "year_acumulado": 3.2, "acumulado_12m": 3.9})
    from webui.services.settings import settings_service
    res = settings_service().update(
        {"home.kpis": ["usd_brl", "inpc_12m", "nope", "selic_aa"]})
    assert res["ok"], res.get("errors")

    from webui.services.home import HomeService
    kpis, note, _fr, _live = HomeService()._kpis()
    # order preserved; the unknown key dropped
    assert [k["label"] for k in kpis] == [
        "USD/BRL (ptax)", "INPC (12m)", "Selic (a.a.)"]
    assert note is None
    # the INPC option reads the ddm-inflation engine (the Mercado family)
    assert kpis[1]["value"] == "3,90%"

    # the schema default — [v2.0.18] the v1.21 seven CLOSED by the LIVE
    # indices/crypto block; [v2.0.19] closed AGAIN by the commodities/
    # FX block (Ouro, Prata, Brent, DXY — the user's ask; NDX stays
    # catalog-only)
    from webui.services.settings import SCHEMA
    by_key = {s["key"]: s for s in SCHEMA}
    # [v2.2.1.18] the user's round — the default grew the twelve
    # (the five FX majors, ADA/SOL, the five commodities)
    assert by_key["home.kpis"]["default"] == [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
        "usd_brl", "eur_brl", "ibov", "sp500", "nasdaq", "btc", "eth",
        "gold", "silver", "brent", "dxy",
        "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
        "ada", "sol", "iron", "soy", "corn", "coffee", "pulp"]
    assert settings_service().update(
        {"home.kpis": by_key["home.kpis"]["default"]})["ok"]
    from webui.services.home import _kpis_setting
    assert _kpis_setting() == ["selic_aa", "tr", "ipca_mes", "ipca_12m",
                               "igpm_mes", "igpm_12m", "usd_brl", "eur_brl",
                               "ibov", "sp500", "nasdaq", "btc", "eth",
                               "gold", "silver", "brent", "dxy",
                               "eur_usd", "cad_usd", "gbp_usd", "jpy_usd",
                               "cny_usd", "ada", "sol", "iron", "soy",
                               "corn", "coffee", "pulp"]

    # the catalog rides the payload — [v1.28.3] all 23 + [v2.0.18] the
    # five LIVE keys + [v2.0.19] the ndx twin + the four commodities
    # (33), canonical order (the families complete: the juros mercado
    # twins + the ano acumulados + the indices/crypto/commodities)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    svc = HomeService()
    svc._kpis = lambda keys=None: ([], None, None, None)
    payload = svc._compute()
    assert [c["key"] for c in payload["kpi_catalog"]] == [
        "selic_aa", "selic_mercado_mes", "selic_mercado_12m",
        "cdi_aa", "cdi_mercado_mes", "cdi_mercado_12m",
        "meta_selic", "meta_selic_mercado_mes", "meta_selic_mercado_12m",
        "tr", "ipca_mes", "ipca_ano", "ipca_12m",
        "igpm_mes", "igpm_ano", "igpm_12m",
        "inpc_mes", "inpc_ano", "inpc_12m",
        "poupanca_mes", "poupanca_ano", "poupanca_12m",
        "usd_brl", "eur_brl",
        # [v2.0.18] the LIVE indices/crypto block closes the catalog;
        # [v2.0.19] the ndx twin + the commodities/FX block follow
        "ibov", "sp500", "nasdaq", "ndx", "btc", "eth",
        "gold", "silver", "brent", "dxy",
        # [v2.2.1.18] the user's round — the FX majors, ADA/SOL and
        # the five commodities close the catalog (45 keys)
        "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
        "ada", "sol", "iron", "soy", "corn", "coffee", "pulp"]
    assert payload["kpi_catalog"][1]["title"] == "Selic mercado (mês)"
    assert payload["kpi_catalog"][11]["title"] == "IPCA (ano)"
    assert payload["kpi_catalog"][20]["title"] == "Poupança (ano)"
    assert payload["kpi_catalog"][23]["title"] == "EUR/BRL (ptax)"
    assert payload["kpi_catalog"][24]["title"] == "IBOV"
    assert payload["kpi_catalog"][28]["title"] == "Bitcoin (US$)"
    assert payload["kpi_catalog"][29]["title"] == "Ethereum (US$)"
    assert payload["kpi_catalog"][30]["title"] == "Ouro (US$)"
    assert payload["kpi_catalog"][33]["title"] == "DXY"
    # the twelve new keys — the families' own titles
    assert payload["kpi_catalog"][34]["title"] == "EUR/USD"
    assert payload["kpi_catalog"][38]["title"] == "CNY/USD"
    assert payload["kpi_catalog"][39]["title"] == "Cardano (US$)"
    assert payload["kpi_catalog"][40]["title"] == "Solana (US$)"
    assert payload["kpi_catalog"][41]["title"] == "Minério de ferro (US$)"
    assert payload["kpi_catalog"][44]["title"] == "Café (US$)"
    assert payload["kpi_catalog"][45]["title"] == "Celulose/madeira (US$)"



def test_kpi_degradation_is_per_kpi_and_families_lazy(tmp_path, monkeypatch):
    """A down SGS renders '-' cards + the note but never hides the
    INPC/Poupança cards (per-KPI degradation — a down source can't wipe
    the row); a down family degrades ITS card naming its source; the
    family engines are read ONLY when one of their KPIs is enabled."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_last",
                        lambda code: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: [])
    calls = {"infl": 0, "poup": 0}

    def fake_infl(slug):
        calls["infl"] += 1
        return {"status": "not_synced"}

    def fake_poup(slug):
        calls["poup"] += 1
        return {"status": "ok", "ref_date": "2026-10", "month_value": 0.62,
                "acumulado_no_ano": 5.5, "acumulado_12m": 7.94}

    monkeypatch.setattr(homemod, "_infl_last", fake_infl)
    monkeypatch.setattr(homemod, "_poup_last", fake_poup)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.kpis": ["selic_aa", "inpc_mes", "poupanca_12m"]})["ok"]

    from webui.services.home import HomeService
    kpis, note, _fr, _live = HomeService()._kpis()
    by_label = {k["label"]: k for k in kpis}
    # SGS down → the card degrades to '-' + the visible note (v1.19 role)
    assert by_label["Selic (a.a.)"]["value"] == "-"
    assert note and "sgs" in note
    # the family KPIs LIVE — their sources aren't SGS
    assert by_label["Poupança (12m)"]["value"] == "7,94%"
    # a down family degrades per-card, naming its sync source
    assert by_label["INPC (mês)"]["value"] == "-"
    assert "ddm-inflation" in by_label["INPC (mês)"]["tooltip"]

    # LAZY: the default seven never read the family engines
    assert settings_service().update(
        {"home.kpis": ["selic_aa", "tr", "ipca_mes", "ipca_12m",
                       "igpm_mes", "igpm_12m", "usd_brl"]})["ok"]
    HomeService()._kpis()
    assert calls["infl"] == 1 and calls["poup"] == 1   # unchanged


def test_mercado_juros_and_ano_kpis(tmp_path, monkeypatch):
    """The new catalog options read their OWN family engines — the Juros
    mercado twins (slightly different from the SGS reads, exactly the
    user's point) and the ano acumulados — with the families' sync
    sources named in the degraded tooltips."""
    _isolated_settings(tmp_path, monkeypatch)
    import webui.services.home as homemod
    monkeypatch.setattr(homemod, "_last",
                        lambda code: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: [])
    monkeypatch.setattr(homemod, "_juros_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10",
        "month_value": {"selic": 13.65, "cdi": 13.59,
                        "meta-selic": 14.25}[slug],
        "media_no_ano": 14.02, "media_12m": 13.88})
    monkeypatch.setattr(homemod, "_infl_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10", "month_value": 0.5,
        "year_acumulado": {"ipca": 3.98, "igp-m": 5.71,
                           "inpc": 4.25}[slug], "acumulado_12m": 4.4})
    monkeypatch.setattr(homemod, "_poup_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10", "month_value": 0.62,
        "acumulado_no_ano": 5.5, "acumulado_12m": 7.94})

    from webui.services.settings import settings_service
    assert settings_service().update({"home.kpis": [
        "selic_mercado_mes", "selic_mercado_12m", "cdi_mercado_mes",
        "cdi_mercado_12m", "meta_selic_mercado_mes",
        "meta_selic_mercado_12m", "ipca_ano", "igpm_ano", "inpc_ano",
        "poupanca_ano"]})["ok"]

    from webui.services.home import HomeService
    kpis, _, _fr, _live = HomeService()._kpis()
    by_label = {k["label"]: k for k in kpis}
    # the Juros mercado twins — the DDM monthly reads
    assert by_label["Selic mercado (mês)"]["value"] == "13,65%"
    assert "Mercado → Juros" in by_label["Selic mercado (mês)"]["tooltip"]
    assert by_label["Selic mercado (12m)"]["value"] == "13,88%"
    assert by_label["CDI mercado (mês)"]["value"] == "13,59%"
    assert by_label["Meta Selic mercado (mês)"]["value"] == "14,25%"
    # the ano acumulados
    assert by_label["IPCA (ano)"]["value"] == "3,98%"
    assert by_label["IGP-M (ano)"]["value"] == "5,71%"
    assert by_label["INPC (ano)"]["value"] == "4,25%"
    assert by_label["Poupança (ano)"]["value"] == "5,50%"


def test_mercado_kpis_degrade_naming_their_source(tmp_path, monkeypatch):
    _isolated_settings(tmp_path, monkeypatch)
    import webui.services.home as homemod
    monkeypatch.setattr(homemod, "_juros_last",
                        lambda slug: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_infl_last",
                        lambda slug: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_poup_last",
                        lambda slug: {"status": "not_synced"})
    from webui.services.settings import settings_service
    assert settings_service().update({"home.kpis": [
        "selic_mercado_mes", "ipca_ano", "poupanca_ano"]})["ok"]

    from webui.services.home import HomeService
    kpis, _, _fr, _live = HomeService()._kpis()
    assert all(k["value"] == "-" for k in kpis)
    assert "ddm-juros" in kpis[0]["tooltip"]
    assert "ddm-inflation" in kpis[1]["tooltip"]
    assert "ddm-poupanca" in kpis[2]["tooltip"]


def test_family_reads_stay_lazy(tmp_path, monkeypatch):
    """The default seven never touch a family DB — and the (mês)/(12m)
    IPCA/IGP-M cards still ride SGS: only their — ano cards (and the
    INPC windows + the juros mercado twins) read the family engines."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_last",
                        lambda code: {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: [])
    calls = {"infl": 0, "poup": 0, "juros": 0}
    monkeypatch.setattr(homemod, "_infl_last",
                        lambda slug: calls.__setitem__(
                            "infl", calls["infl"] + 1) or {"status": "error"})
    monkeypatch.setattr(homemod, "_poup_last",
                        lambda slug: calls.__setitem__(
                            "poup", calls["poup"] + 1) or {"status": "error"})
    monkeypatch.setattr(homemod, "_juros_last",
                        lambda slug: calls.__setitem__(
                            "juros", calls["juros"] + 1) or {"status": "error"})

    from webui.services.settings import settings_service
    from webui.services.home import HomeService

    def _set(keys):
        assert settings_service().update({"home.kpis": keys})["ok"]
        HomeService()._kpis()

    # the default seven: nothing is read
    _set(["selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes",
          "igpm_12m", "usd_brl"])
    assert calls == {"infl": 0, "poup": 0, "juros": 0}
    # the SGS (mês)/(12m) cards still never read a family
    _set(["selic_aa", "cdi_aa", "meta_selic", "ipca_mes", "igpm_12m"])
    assert calls == {"infl": 0, "poup": 0, "juros": 0}
    # the — ano / mercado / INPC / Poupança cards DO
    _set(["ipca_ano"])
    assert calls["infl"] == 1 and calls["juros"] == 0
    _set(["selic_mercado_mes"])
    assert calls["juros"] == 1 and calls["infl"] == 1
    _set(["inpc_12m", "poupanca_mes"])
    assert calls["infl"] == 2 and calls["poup"] == 1


# ── 4. The price pill — the Ações palette on every Painel price ──────────────

def test_price_pills_wear_the_acoes_palette(tmp_path, monkeypatch):
    """Every PRICE on the Painel carries the Ações 26-range palette
    fields {pill, text, range} — the ticker cards' main price and every
    ranking row's value; the volumes card's main value is a financial
    VOLUME (no pill) — its cotação extra carries it."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.ticker_kpis": ["BOVA11", "PETR4"]})["ok"]

    from webui.services.home import HomeService
    svc = HomeService()

    cards = svc._ticker_cards(HomeService._quotes(_snap_fixture()))
    by_tk = {c["ticker"]: c for c in cards}
    # BOVA11 129,35 → the 125–150 band (royal blue, white text)
    assert by_tk["BOVA11"]["price"] == {
        "pill": "#2563eb", "text": "#fff", "range": "125 \u2264 X < 150 \u2014 High ticket"}
    # PETR4 40,87 → the 40–50 band (pale green, black text)
    assert by_tk["PETR4"]["price"] == {
        "pill": "#a5d6a7", "text": "#000", "range": "40 \u2264 X < 50 \u2014 Alta"}
    # the band matches the palette's own definition (no forked colors)
    from skills._colors.price import price_range_color
    assert by_tk["BOVA11"]["price"]["pill"] == price_range_color(129.35)["bg"]

    rank = {c["key"]: c for c in svc._ranking_cards(_snap_fixture())}
    petr = next(i for i in rank["altas"]["items"]
                if i["ticker"] == "PETR4")
    assert petr["price"]["range"] == "40 \u2264 X < 50 \u2014 Alta"
    # the volumes card: [v1.28.3] the row is STANDARDIZED with
    # every other card — the COTAÇÃO is the main value (pill and all)
    # and the volume rides the info slot
    vol_row = rank["volumes"]["items"][0]
    assert vol_row["price"]["range"] == "40 \u2264 X < 50 \u2014 Alta"
    assert vol_row["extra"]["label"] == "volume"
    assert vol_row["extra"]["text"].startswith("R$")
    assert "price" not in (vol_row["extra"] or {})
    # the ibov/smll cards pill their quote values too
    monkeypatch.setattr(homemod, "_query_index", lambda code: {
        "status": "ok", "ref_date": "2026-08-05",
        "constituents": [{"ticker": "PETR4", "company_name": "PETROBRAS",
                          "participation": 10.886}]})
    ibov = svc._index_card("IBOV", "IBOV · Top 10",
                           HomeService._quotes(_snap_fixture()))
    assert ibov["items"][0]["price"]["range"] == "40 \u2264 X < 50 \u2014 Alta"


def test_price_pill_is_the_shared_palette():
    """contract.price_pill is ONE definition — the palette's own colors
    (the acoes.py import precedent, no forks), None-safe, and the SAME
    payload every surface ships (home/ações/portfolio/comparison/
    screener)."""
    from webui.adapters.contract import price_pill
    from skills._colors.price import price_range_color
    assert price_pill(129.35) == {
        "pill": "#2563eb", "text": "#fff", "range": "125 \u2264 X < 150 \u2014 High ticket"}
    assert price_pill(40.87)["pill"] == price_range_color(40.87)["bg"]
    assert price_pill(None) is None
    # home.py's helper is the same builder
    from webui.services.home import _price_pill
    assert _price_pill(2.44) == price_pill(2.44)


# ── 5. The memo + the pages ──────────────────────────────────────────────────

def test_overview_memo_busts_on_a_settings_change(tmp_path, monkeypatch):
    """The 60s payload memo keys on kpis + ticker_kpis + cards — a save in
    the ⚙️ box is visible on the NEXT overview() call, not after the TTL."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service

    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([], None, None, None)
    first = svc.overview()
    assert len(first["cards"]) == 18                # the schema default

    assert settings_service().update({"home.cards": ["baixas"],
                                      "home.ticker_kpis": ["PETR4"]})["ok"]
    second = svc.overview()
    assert [c["key"] for c in second["cards"]] == ["baixas"]
    assert [c["ticker"] for c in second["ticker_cards"]] == ["PETR4"]

    # a home.kpis save busts the memo too (the ⚙️ 📈 list)
    assert settings_service().update({"home.kpis": ["usd_brl"]})["ok"]
    third = svc.overview()
    assert third is not second      # recomputed, not the cached object


def test_the_painel_page_renders_the_manage_button(client):
    """dashboard.html carries THE GRID slot ([v2.1.0] the three separate
    sets' slots became ONE #home-grid — the flat painel.layout renderer's
    container). [v2.2.0.9] the header 🔧 is RETIRED (the user's ask — 🔧
    Gerenciar Painel already lives in the ⚙️ right panel's rail; the
    Painel has no page grids, so 🧩 hides there too)."""
    r = client.get("/webui")
    assert r.status_code == 200
    html = r.text
    # [v2.2.0.9] the header 🔧 button is gone — the panel's rail is the
    # only door (the ⭐ table's data-hm-open doors keep working)
    assert 'id="home-manage-btn"' not in html
    assert '>🔧</button>' not in html
    assert "home-head-row" in html
    # [v2.1.0] ONE grid — the three legacy slots are gone
    assert 'id="home-grid"' in html
    assert 'class="home-painel-grid"' in html
    assert 'id="home-kpis"' not in html
    assert 'id="home-tickers"' not in html
    assert 'id="home-cards"' not in html


def test_tools_page_renders_all_families(client):
    """The Ferramentas page carries the THREE family pills + their
    panels/pickers: Comparação (v1.27), Screener (v1.28) and Backtest
    (v1.28.1, the third pill) — the consolidated page contract (the
    v1.27/v1.28 page tests folded their unique assertions in here)."""
    r = client.get("/webui/tools")
    assert r.status_code == 200
    body = r.text
    # the three pills
    assert ">Comparação<" in body and ">Screener<" in body
    assert ">Backtest<" in body                       # the new pill
    assert 'id="family-pill-backtest"' in body
    assert 'id="family-backtest"' in body             # the panel
    assert 'id="bt-tool-search"' in body              # the picker
    assert 'id="bt-tool-result"' in body              # the result box
    # the comparison picker + the screener picker/panel/result
    assert "cmp-search" in body and "scr-search" in body
    assert "family-pill-screener" in body
    assert 'id="family-screener"' in body        # the panel (hidden until pill)
    assert "scr-result" in body
    # the sidebar resolves its i18n keys (no raw key, both locales)
    assert "nav.tools" not in body         # t() resolved, not raw key
    assert ">Ferramentas<" in body         # the sidebar item (both locales)


# ── The ⭐ observados row: the FULL read (sector · day range · 52s · pill) ────

def test_observados_row_carries_setor_and_day_range(tmp_path, monkeypatch):
    """portfolio.overview()'s tickers rows ship the FULL read — sector
    (the cadastro's CVM cache), the day's low/high, the 52-week pair
    closed by Var. (52) (the series' first-vs-last) — and the pill
    stays on the Preço only. (The v1.28.3 watchlist test folded into
    this one — the superset read.)"""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod

    def fake_quotes(tickers):
        return {"status": "ok", "session_date": "2026-11-24",
                "symbols": [{"ticker": t, "name": t + " SA", "bdi_code": 2,
                             "close": 40.87, "prev_close": 40.38,
                             "variation_pct": 1.21, "volume": 1e6,
                             "trade_count": 800, "refdate": "2026-11-24",
                             "day_high": 41.20, "day_low": 40.05}
                            for t in tickers if t == "PETR4"]}

    monkeypatch.setattr(pfmod, "_quotes_for", fake_quotes)
    monkeypatch.setattr(pfmod, "_range_52w",
                        lambda tk: {"status": "ok",
                                    "symbols": [{"ticker": "PETR4",
                                                 "high_52": 45.0,
                                                 "low_52": 30.5}]})
    # the 52-week CLOSE series — first point ~52 weeks ago (30.00),
    # last = the quoted price (40.87): Var. (52) = +36,23%.
    monkeypatch.setattr(pfmod, "_series_52w",
                        lambda tk: {"status": "ok",
                                    "symbols": [{"ticker": "PETR4",
                                                 "points": [30.00, 33.20,
                                                            38.45, 40.87]}]})
    from webui.services.portfolio import PortfolioService
    s = PortfolioService()
    # [v2.2.0.9] G14 — the sequencer passes its pinned origin_path into
    # the spawn; the no-op stub tolerates it.
    monkeypatch.setattr(s, "_spawn_meta_refresh",
                        lambda ticker, _origin_path=None: None)
    assert s.add_watch({"ticker": "PETR4"})["ok"]

    # the cadastro's cached meta — the sector the row must now ship
    with s._lock:
        s._store["tickers"]["PETR4"] = {
            "name": "PETROBRAS PN", "sector": "Petróleo, Gás e Biocombustíveis",
            "updated_at": "2026-11-24T10:00:00"}

    obs = s.overview()["tickers"][0]
    assert obs["sector"] == "Petróleo, Gás e Biocombustíveis"
    assert obs["low_day"] == "R$ 40,05"          # the day's Mín
    assert obs["high_day"] == "R$ 41,20"         # the day's Máx
    assert obs["low_52"] == "R$ 30,50"           # 52s: Mín rides too
    assert obs["high_52"] == "R$ 45,00"
    # Var. (52) — the series' first close vs the last
    assert obs["var_52"] == "+36,23%"
    # the pill stays on the MAIN price only
    assert obs["price_pill"]["range"] == "40 \u2264 X < 50 \u2014 Alta"
    for plain in ("low_day", "high_day", "low_52", "high_52"):
        assert isinstance(obs[plain], str)       # plain strings, no pill


def test_observados_sector_degrades_to_none(tmp_path, monkeypatch):
    """No cadastro meta yet (the background FCA fetch hasn't landed) —
    sector is None → the client renders "—", the row never breaks."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod
    monkeypatch.setattr(pfmod, "_quotes_for",
                        lambda tk: {"status": "ok", "session_date": "x",
                                    "symbols": []})
    monkeypatch.setattr(pfmod, "_range_52w",
                        lambda tk: {"status": "ok", "symbols": []})
    monkeypatch.setattr(pfmod, "_series_52w",
                        lambda tk: {"status": "ok", "symbols": []})
    from webui.services.portfolio import PortfolioService
    s = PortfolioService()
    # [v2.2.0.9] G14 — the sequencer passes its pinned origin_path into
    # the spawn; the no-op stub tolerates it.
    monkeypatch.setattr(s, "_spawn_meta_refresh",
                        lambda ticker, _origin_path=None: None)
    assert s.add_watch({"ticker": "VALE3"})["ok"]
    obs = s.overview()["tickers"][0]
    assert obs["sector"] is None
    assert obs["low_day"] is None and obs["high_day"] is None
    assert obs["var_52"] is None                 # no series → "—"


def test_observados_and_positions_carry_the_pill(tmp_path, monkeypatch):
    """portfolio.py ships the pill on the observados' Preço and the
    positions' Valor Hoje — the main prices only (Máx/Mín 52s and PM
    have no pill key at all)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import webui.services.portfolio as pfmod

    def fake_quotes(tickers):
        return {"status": "ok", "session_date": "2026-11-24",
                "symbols": [{"ticker": t, "name": t + " SA", "bdi_code": 2,
                             "close": 40.87, "prev_close": 40.38,
                             "variation_pct": 1.21, "volume": 1e6,
                             "trade_count": 800, "refdate": "2026-11-24"}
                            for t in tickers if t == "PETR4"]}

    monkeypatch.setattr(pfmod, "_quotes_for", fake_quotes)
    monkeypatch.setattr(pfmod, "_range_52w",
                        lambda tk: {"status": "ok",
                                    "symbols": [{"ticker": "PETR4",
                                                 "high_52": 45.0,
                                                 "low_52": 30.5}]})
    from webui.services.portfolio import PortfolioService
    s = PortfolioService()
    # [v2.2.0.9] G14 — the sequencer passes its pinned origin_path into
    # the spawn; the no-op stub tolerates it.
    monkeypatch.setattr(s, "_spawn_meta_refresh",
                        lambda ticker, _origin_path=None: None)
    assert s.add_watch({"ticker": "PETR4"})["ok"]

    ov = s.overview()
    obs = ov["tickers"][0]
    assert obs["price_pill"]["range"] == "40 \u2264 X < 50 \u2014 Alta"
    assert "price_pill" not in obs["high_52"]      # min/max stay plain

    # a position: Valor Hoje carries the pill, PM does not
    assert s.create_user({"name": "U"})["ok"]
    users = s.state()["users"]
    acc = s.create_account({"user_id": users[0]["id"],
                            "name": "A"})["account"]
    assert s.create_tx({"account_id": acc["id"], "ticker": "PETR4",
                        "type": "buy", "quantity": 100,
                        "price": 38.0, "date": "2026-01-05"})["ok"]
    pos = s.positions("account:" + acc["id"])["positions"][0]
    assert pos["price_pill"]["pill"] == "#a5d6a7"
    assert "price_pill" not in pos["pm"]


def test_macro_cards_wear_the_family_ladders(tmp_path, monkeypatch):
    """[v2.0.7] The Painel macro cards chip through the SAME ladders the
    Mercado pages wear ("apply this everywhere"): IPCA/IGP-M/INPC +
    the ano/12m acumulados -> the inflation sheets; the Selic/CDI/Meta
    twins -> the juros stance ladder; the poupança cards -> the yield's
    own monotonic-up scheme. [v2.0.13+] TR wears its own 8-band yield
    ladder (the user's ask); USD/BRL stays plain (no ladder reads an
    exchange rate).

    [v2.0.14] mistral E-O1: the old "chip not in TR" assertion was
    VACUOUS — the shared _last mock returned not_synced for EVERY code,
    so the TR card degraded to None and the assertion could never catch
    a regression in either direction. The TR now returns a real value
    (0,1715 → the sage "Normal" chip) and the assertion reads the
    chip itself."""
    _isolated_settings(tmp_path, monkeypatch)
    import webui.services.home as homemod
    # TR (SGS 226) answers; every other SGS code stays not_synced.
    monkeypatch.setattr(homemod, "_last",
                        lambda code: (
                            {"status": "ok", "value": 0.1715,
                             "ref_date": "2026-12-01"}
                            if code == 226 else {"status": "not_synced"}))
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: [])
    monkeypatch.setattr(homemod, "_juros_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10",
        "month_value": 13.65, "media_no_ano": 14.02, "media_12m": 13.88})
    monkeypatch.setattr(homemod, "_infl_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10", "month_value": 0.5,
        "year_acumulado": 3.98, "acumulado_12m": 4.4})
    monkeypatch.setattr(homemod, "_poup_last", lambda slug: {
        "status": "ok", "ref_date": "2026-10", "month_value": 0.62,
        "acumulado_no_ano": 5.5, "acumulado_12m": 7.94})

    from webui.services.settings import settings_service
    assert settings_service().update({"home.kpis": [
        "selic_mercado_mes", "selic_mercado_12m", "ipca_mes", "ipca_ano",
        "ipca_12m", "inpc_ano", "poupanca_mes", "poupanca_ano",
        "poupanca_12m", "tr", "usd_brl"]})["ok"]

    from webui.services.home import HomeService
    kpis, _, _fr, _live = HomeService()._kpis()
    by_label = {k["label"]: k for k in kpis}

    # the juros stance ladder — 13,65 reads "Muito elevada" (red)
    assert by_label["Selic mercado (mês)"]["chip"] == {
        "bg": "#F70D0D", "color": "#fff",
        "range": "X > 12,0 — Muito elevada"}
    assert by_label["Selic mercado (12m)"]["chip"]["bg"] == "#F70D0D"

    # the inflation ladders — IPCA mocked via SGS: ipca_mes rides
    # _observations (not_synced) so it degrades; the ANO/12m cards read
    # the family engine (oct = 10 months deep)
    assert by_label["IPCA (ano)"]["chip"]["range"] == "3,0 < X ≤ 4,0 — Na meta"
    assert by_label["IPCA (12m)"].get("chip") is None      # SGS down — no chip
    assert by_label["INPC (ano)"]["chip"]["bg"] == "#2E7D1E"  # 3,98 na 10-month edges

    # the poupança own scheme — 0,62 sage "Bom", 5,5 at 10 months sage
    assert by_label["Poupança (mês)"]["chip"] == {
        "bg": "#CDE7C9", "color": "#000",
        "range": "0,6 < X ≤ 0,7 — Bom"}
    assert by_label["Poupança (ano)"]["chip"]["range"] == \
        "5,417 < X ≤ 6,667 — Bom"
    assert by_label["Poupança (12m)"]["chip"]["bg"] == "#CDE7C9"

    # [v2.0.13] the TR wears its OWN 8-band yield ladder (0,1715 reads
    # the classic 0,5% + TR rule's sage "Normal" zone — [v2.0.14] the
    # band's own deeper sage step); USD stays plain (no ladder reads an
    # exchange rate).
    assert by_label["TR"]["chip"] == {
        "bg": "#BDDDB6", "color": "#000",
        "range": "0,15 < X ≤ 0,18 — Normal"}
    assert "chip" not in by_label["USD/BRL (ptax)"]


def test_tr_card_reads_4_decimals_and_its_own_ladder(tmp_path, monkeypatch):
    """[v2.0.13] The user's TR ask: the Painel card reads FOUR decimals
    (SGS série 226 publishes 0,1715 — 2 decimals rounded every regime
    onto the same "0,17") + the TR's own yield ladder chip (the
    poupança formula's own base wears the poupança family's
    monotonic-UP reading)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_last", lambda code: {
        "status": "ok", "value": 0.1715, "ref_date": "2026-12-01"
        } if code == 226 else {"status": "not_synced"})
    monkeypatch.setattr(homemod, "_observations",
                        lambda code, rows: [])
    from webui.services.settings import settings_service
    assert settings_service().update({"home.kpis": ["tr"]})["ok"]

    from webui.services.home import HomeService
    kpis, note, _fr, _live = HomeService()._kpis()
    (tr,) = kpis
    # FOUR decimals — the series' own precision, not the rounded 0,17
    assert tr["label"] == "TR"
    assert tr["value"] == "0,1715%"
    # the chip reads the 0,15-0,18 sage "Normal" band (the classic
    # 0,5% + TR rule's zone) — [v2.0.14] the band's own DEEPER sage
    # step (the pairs read two lightness steps now, deepseek 9/claude 7)
    assert tr["chip"] == {"bg": "#BDDDB6", "color": "#000",
                          "range": "0,15 < X ≤ 0,18 — Normal"}
    # no second SGS observation → no delta (nothing to compare)
    assert "delta" not in tr


def test_monthly_kpi_deltas_color_by_sign(tmp_path, monkeypatch):
    """[v2.0.13] The sign-based revert (the user's ask: "the negative
    ones should be red and positive ones green"): the v2.0.10 round
    painted the INFLATION chips by the news (a falling IPCA read
    green via good_when_down) — a chip whose color contradicts its
    sign reads as a bug. Every monthly KPI chip now colors by the
    SIGN: falling reads red (dir −1), rising reads green (dir +1).
    """
    homemod = _isolated_settings(tmp_path, monkeypatch)
    # SGS série 226 (TR) + série 433 (IPCA mensal): the TR FELL
    # 0,0065 on the month; the IPCA FELL 0,23 p.p.
    def _fake_last(code):
        if code == 226:
            return {"status": "ok", "value": 0.1715,
                    "ref_date": "2026-12-01"}
        return {"status": "not_synced"}
    def _fake_obs(code, rows):
        if code == 226:
            return [{"ref_date": "2026-11-28", "value": 0.1780},
                    {"ref_date": "2026-12-01", "value": 0.1715}]
        if code == 433:
            return [{"ref_date": "2026-11-01", "value": 0.50},
                    {"ref_date": "2026-12-01", "value": 0.27}]
        return []
    monkeypatch.setattr(homemod, "_last", _fake_last)
    monkeypatch.setattr(homemod, "_observations", _fake_obs)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.kpis": ["tr", "ipca_mes"]})["ok"]

    from webui.services.home import HomeService
    kpis, _note, _fr, _live = HomeService()._kpis()
    by_label = {k["label"]: k for k in kpis}
    # the TR FELL — the chip reads the fall (red), the sign it shows
    tr_d = by_label["TR"]["delta"]
    # [v2.0.14] FOUR decimals (claude 5 + mistral E-S3): the TR moves
    # hundredths of a p.p. — the shared 2-decimal/5e-3 gate swallowed
    # every real move; the TR now reads its own 4-decimal/5e-5 gate.
    assert tr_d["text"] == "−0,0065 p.p."    # 0,1715 − 0,1780 < 0
    assert tr_d["dir"] == -1
    # the IPCA FELL 0,23 — the sign-based read is RED now (the
    # v2.0.10 good_when_down painted this exact chip green)
    ipca_d = by_label["IPCA (mês)"]["delta"]
    assert ipca_d["text"] == "−0,23 p.p."
    assert ipca_d["dir"] == -1


def test_delta_threshold_and_decimal_gates(tmp_path, monkeypatch):
    """[v2.0.14] The _delta gates, pinned (deepseek 3's ask + claude 5 /
    mistral E-S3's fix): the 5e-3 threshold suppresses sub-noise moves,
    the "−" is the U+2212 glyph, dir maps the SIGN, and the TR call
    rides its own 4-decimal gate.

    [v2.0.15] deepseek 6 — the TR gate is the DISPLAY STEP (5e-4):
    the v2.0.14 5e-5 gate was tighter than the card's 4-decimal round,
    so a +0,0003 move chipped while both months still read the same
    "0,1718". The chip now only fires when the move is VISIBLE in the
    card (a 0,0006 move renders; a 0,0003 move doesn't)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    # Série 226 (TR): 0,1718 → 0,1724 (a +0,0006 move — VISIBLE at the
    # card's 4 decimals, above the 5e-4 display-step gate)
    def _fake_last(code):
        if code == 226:
            return {"status": "ok", "value": 0.1724,
                    "ref_date": "2026-12-01"}
        return {"status": "not_synced"}
    def _fake_obs(code, rows):
        if code == 226:
            return [{"ref_date": "2026-11-28", "value": 0.1718},
                    {"ref_date": "2026-12-01", "value": 0.1724}]
        return []
    monkeypatch.setattr(homemod, "_last", _fake_last)
    monkeypatch.setattr(homemod, "_observations", _fake_obs)
    from webui.services.settings import settings_service
    assert settings_service().update({"home.kpis": ["tr"]})["ok"]
    from webui.services.home import HomeService
    kpis, _note, _fr, _live = HomeService()._kpis()
    (tr,) = kpis
    d = tr["delta"]
    # 4 decimals, the U+2212/＋ signs, dir by SIGN
    assert d["text"] == "+0,0006 p.p."
    assert "−" not in d["text"]       # rising reads +
    assert d["dir"] == 1

    # the 5e-3 gate on the 2-decimal cards: a 0,004 move renders nothing
    # (sub-noise at 2 decimals); the TR's own display-step gate renders
    # it — and the "−" is the U+2212 glyph (not the ASCII hyphen)
    monkeypatch.setattr(homemod, "_last", lambda code: (
        {"status": "ok", "value": 0.1712, "ref_date": "2026-12-01"}
        if code == 226 else {"status": "not_synced"}))
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: (
        [{"ref_date": "2026-11-28", "value": 0.1718},
         {"ref_date": "2026-12-01", "value": 0.1712}]
        if code == 226 else []))
    kpis2, _n, _f, _live2 = HomeService()._kpis()
    d2 = kpis2[0]["delta"]
    assert d2["text"] == "−0,0006 p.p."      # the U+2212 glyph
    assert "−" in d2["text"] and "-" not in d2["text"]
    assert d2["dir"] == -1

    # [v2.0.16] openai 2 — a move that CROSSES a display boundary but is
    # smaller than the old 5e-4 gate: 0.17206 → 0.17238 displays
    # "0,1721" → "0,1724" (the card visibly changes) — the chip fires
    # with the honest "+0,0003 p.p." (the v2.0.15 fixed-step gate
    # wrongly suppressed it; the gate is now the display change itself).
    monkeypatch.setattr(homemod, "_last", lambda code: (
        {"status": "ok", "value": 0.17238, "ref_date": "2026-12-01"}
        if code == 226 else {"status": "not_synced"}))
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: (
        [{"ref_date": "2026-11-28", "value": 0.17206},
         {"ref_date": "2026-12-01", "value": 0.17238}]
        if code == 226 else []))
    kpis3, _n3, _f3, _live3 = HomeService()._kpis()
    d3 = kpis3[0]["delta"]
    assert d3["text"] == "+0,0003 p.p." and d3["dir"] == 1

    # the true same-display pair: 0.17206 → 0.17212 both round to
    # "0,1721" (the card does not change) — no chip
    monkeypatch.setattr(homemod, "_last", lambda code: (
        {"status": "ok", "value": 0.17212, "ref_date": "2026-12-01"}
        if code == 226 else {"status": "not_synced"}))
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: (
        [{"ref_date": "2026-11-28", "value": 0.17206},
         {"ref_date": "2026-12-01", "value": 0.17212}]
        if code == 226 else []))
    kpis4, _n4, _f4, _live4 = HomeService()._kpis()
    assert kpis4[0].get("delta") is None    # same displayed read: no chip

    # [v2.0.17] deepseek 7 — the chip reads the ROUNDED pair the card
    # displays, not the raw difference: a 0,00021 move that crosses TWO
    # display steps (0,1713 → 0,1716) used to read "+0,0002 p.p." (the
    # raw 0.00021 at 4 decimals) while the card itself moved 0,0003 —
    # the gate compares the rounded pair, the text now reads the same
    # pair, so the chip and the card can never disagree.
    monkeypatch.setattr(homemod, "_last", lambda code: (
        {"status": "ok", "value": 0.17155, "ref_date": "2026-12-01"}
        if code == 226 else {"status": "not_synced"}))
    monkeypatch.setattr(homemod, "_observations", lambda code, rows: (
        [{"ref_date": "2026-11-28", "value": 0.17134},
         {"ref_date": "2026-12-01", "value": 0.17155}]
        if code == 226 else []))
    kpis5, _n5, _f5, _live5 = HomeService()._kpis()
    d5 = kpis5[0]["delta"]
    # 0,17134 → 0,17155 displays 0,1713 → 0,1716 (+0,0003 in the card's
    # own numbers) — the raw 0,00021 read "+0,0002" before the fix
    assert d5["text"] == "+0,0003 p.p."
    assert d5["dir"] == 1


def test_macro_page_kpis_wear_the_family_ladders(monkeypatch):
    """[v2.0.14] The user's ask ("most of the KPIs on that page and
    subtabs didnt get the color scheme applied that we created"): the
    macro page's own KPI cards now chip through the SAME ladders the
    Painel cards + the Mercado pages wear — the juros stance ladder
    for the rate levels (% a.a.), the inflation monthly/accumulated
    ladders for IPCA/IGP-M. The Fisher real rate stays plain (the
    nominal ladder would misread a real rate). Hermetic: every SGS
    read is faked with hand values."""
    import webui.services.macro as mm

    # [v2.1.15] the FX KPI reads the LIVE chain first — the hermetic
    # fake: a dead chain (the ptax fallback the assertions expect).
    import data_sources.quotes.live as livemod
    monkeypatch.setattr(
        livemod, "quotes",
        lambda keys, ttl=None: {"status": "ok", "quotes": [],
                                "missing": list(keys)})

    SELIC, CDI, META, TR = 11, 12, 432, 226
    IPCA, IGPM, USD, PIB, SAL = 433, 189, 1, 4380, 1619

    def _obs(code, base=13.0):
        """Two observations (previous month + this month) for a code."""
        return [{"ref_date": "2026-10-20", "value": base},
                {"ref_date": "2026-11-20", "value": base}]

    # Selic/CDI diária 0,05% a.d. → ~13,42% a.a. ("Muito elevada", red)
    # TR 0,1715 (the sage "Normal" zone — the deeper v2.0.14 step).
    # IPCA (mês) 0,14 (the "Muito baixa" blue) · IGP-M 1,47 ("Muito alta").
    def _fake_last(code):
        val = {SELIC: 0.05, CDI: 0.05, META: 13.75, TR: 0.1715,
               IPCA: 0.14, IGPM: 1.47, USD: 5.8889, PIB: 2987123.0,
               SAL: 1621.0}.get(code)
        return {"status": "ok", "value": val,
                "ref_date": "2026-11-20"} if val is not None \
            else {"status": "not_synced"}

    def _fake_series(code, days=3650):
        base = {SELIC: 0.05, CDI: 0.05, META: 13.75, TR: 0.1715,
                4389: 13.42, USD: 5.8889, PIB: 2987123.0,
                SAL: 1621.0}.get(code)
        if base is not None:
            return {"status": "ok",
                    "observations": [
                        {"ref_date": "2026-10-20", "value": base},
                        {"ref_date": "2026-11-20", "value": base}]}
        # the monthly indices need 13 CONSECUTIVE months for the
        # rolling-12m read (the continuity rule — test_ddm_series)
        if code in (IPCA, IGPM):
            monthly = {IPCA: 0.14, IGPM: 1.47}[code]
            obs = [{"ref_date": f"2026-{m:02d}-01", "value": monthly}
                   for m in range(1, 13)]      # jan..dez/2026, consecutive
            return {"status": "ok", "observations": obs}
        return {"status": "not_synced"}

    monkeypatch.setattr(mm, "_last", _fake_last)
    monkeypatch.setattr(mm, "_sgs_series", _fake_series)

    svc = mm.MacroService()

    # ── overview: the rate levels + the IPCA (mês) wear theirs; USD stays
    rep = svc.overview()
    by_label = {k["label"]: k for k in rep["kpis"]}
    assert by_label["Selic (anualizada)"]["chip"]["bg"] == "#F70D0D"
    # [v2.2.0.10] the CDI KPI reads the DAILY value with the daily
    # ladder's own chip (0.05 a.d. × 252 = 12.6% a.a. — the same red
    # stance band, named at the ÷252 edges)
    assert by_label["CDI (diária)"]["chip"]["bg"] == "#F70D0D"
    assert by_label["IPCA (mês)"]["chip"]["bg"] == "#5B7FDB"
    assert "chip" not in by_label["USD/BRL (ptax)"]
    # the Indicadores Atuais table: the TR row keeps its own ladder cell
    tbl = rep["sections"][0]
    tr_row = next(r for r in tbl["rows"] if "TR" in str(r[0]))
    assert isinstance(tr_row[1], dict) and tr_row[1]["chip"]["bg"] == "#BDDDB6"

    # ── juros: the three rate levels + the acumulada + the TR ladder
    rep3 = svc.juros()
    by3 = {k["label"]: k for k in rep3["kpis"]}
    assert by3["Selic (a.a.)"]["chip"]["bg"] == "#F70D0D"
    assert by3["CDI (a.a.)"]["chip"]["bg"] == "#F70D0D"
    assert by3["Meta Selic (Copom)"]["chip"]["bg"] == "#F70D0D"
    assert by3["TR"]["chip"]["bg"] == "#BDDDB6"
    assert by3["Selic acumulada no mês (a.a., base 252)"]["chip"]["bg"] == "#F70D0D"

    # ── inflação: (mês) → the monthly ladder; (12m) → the accumulated one
    rep2 = svc.inflacao()
    by2 = {k["label"]: k for k in rep2["kpis"]}
    assert by2["IPCA (mês)"]["chip"]["bg"] == "#5B7FDB"
    assert by2["IPCA (acumulado 12m)"]["chip"]      # 1,68% reads a band
    assert by2["IGP-M (mês)"]["chip"]               # 1,47 > 1,0 — red
    assert by2["IGP-M (mês)"]["chip"]["bg"] == "#EE1111"
    assert by2["IGP-M (acumulado 12m)"]["chip"]

    # ── retorno real: nominal + inflation wear theirs; the Fisher REAL
    # rate stays plain (a nominal stance ladder would misread a real rate)
    rep4 = svc.retorno_real()
    by4 = {k["label"]: k for k in rep4["kpis"]}
    assert by4["Selic nominal (a.a.)"]["chip"]["bg"] == "#F70D0D"
    assert by4["IPCA acumulado 12m"]["chip"]
    assert "chip" not in by4["Retorno real (Fisher)"]


# ── 12. [v2.0.18] The LIVE index/crypto cards ─────────────────────────────

def test_live_index_kpi_cards(tmp_path, monkeypatch):
    """The 📈 indices/crypto block (the user's ask): IBOV/S&P/NASDAQ in
    points, BTC/ETH in US$, the vs-previous-close % as the sign-based
    delta rider, per-key degradation (a dead chain renders "—" + the
    honest note, never blanks), and every card stamped with its catalog
    key (the Painel drag's identity)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)

    def fake_live(keys):
        # [v2.0.19] the rows carry decimals/unit (the per-key catalog —
        # mistral J-S1: the old value-level rule made IBOV read
        # "138.432 pts" while the S&P read "5.987,23 pts" on the same
        # row). The real live.py stamps them; this stub mirrors it.
        rows = {
            "ibov": {"key": "ibov", "label": "IBOV", "currency": "BRL",
                     "decimals": 0, "unit": "pts",
                     "value": 138432.15, "prev_close": 137100.0,
                     "variation_pct": 0.97, "source": "yahoo",
                     "as_of": "2026-12-04T11:30:00-03:00"},
            "sp500": {"key": "sp500", "label": "S&P 500", "currency": "USD",
                      "decimals": 0, "unit": "pts",
                      "value": 5987.23, "prev_close": 5920.11,
                      "variation_pct": 1.13, "source": "yahoo",
                      "as_of": None},
            # [v2.0.19] the FLAT quote — an unchanged index is NEUTRAL,
            # never red (openai 3 / claude 4: dir 0 + the val-zero class
            # client-side).
            "gold": {"key": "gold", "label": "Ouro", "currency": "USD",
                     "decimals": 2, "unit": "usd",
                     "value": 3758.8, "prev_close": 3758.8,
                     "variation_pct": 0.0, "source": "tradingview",
                     "as_of": None},
        }
        have = [rows[k] for k in keys if k in rows]
        return {"status": "ok", "quotes": have,
                "missing": [k for k in keys if k not in rows]}

    monkeypatch.setattr(homemod, "_live_quotes", fake_live)
    from webui.services.settings import settings_service
    assert settings_service().update(
        {"home.kpis": ["ibov", "sp500", "gold", "btc"]})["ok"]
    from webui.services.home import HomeService
    kpis, _note, _fr, live_note = HomeService()._kpis()
    by_key = {k["key"]: k for k in kpis}
    # IBOV: points, 0 decimals (the per-key catalog rule)
    assert by_key["ibov"]["value"] == "138.432 pts"
    assert by_key["ibov"]["delta"]["dir"] == 1
    assert by_key["ibov"]["delta"]["text"] == "+0,97%"
    assert "yahoo" in by_key["ibov"]["tooltip"]
    # S&P: 0 decimals too — the SAME rule as IBOV (J-S1's own finding:
    # the row used to mix "138.432" with "5.987,23")
    assert by_key["sp500"]["value"] == "5.987 pts"
    # Gold: the US$ pair, 2 decimals, and the FLAT quote is NEUTRAL
    assert by_key["gold"]["value"] == "US$ 3.758,80"
    assert by_key["gold"]["delta"]["dir"] == 0
    assert by_key["gold"]["delta"]["text"] == "0,00%"
    # BTC: the chain missed it — "—" + the note names it (per-key
    # degradation; the row never blanks)
    assert by_key["btc"]["value"] == "—"
    assert by_key["btc"].get("delta") is None
    assert live_note and "Bitcoin" in live_note


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.1.0] THE GRID PAINEL — the flat layout (painel.layout) suite
# ═══════════════════════════════════════════════════════════════════════════════


def test_v210_grid_seed_migrates_the_legacy_lists(tmp_path, monkeypatch):
    """The ONE-TIME MIGRATION: with NO saved painel.layout the payload
    seeds itself from the three legacy lists (the user's order kept) —
    macro cards small, ticker cards medium, ranking cards medium (the
    v2.0.x look), the alert cards appended at the end — packed at 8
    columns by the same row-major first-fit the client speaks; the
    legacy lists stay readable (the seed path) until the first save.
    The BCB/DDM sync-stamp line is GONE from the payload (the user's
    report: "no need for that here")."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    assert settings_service().update({
        "home.kpis": ["usd_brl", "tr"],
        "home.ticker_kpis": ["BOVA11"],
        "home.cards": ["ibov", "baixas"],
    })["ok"]

    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: (
        [{"key": k, "label": k, "value": "1"} for k in keys], None, None, None)
    out = svc._compute()
    lay = out["layout"]
    # the seed keeps the user's order + the family defaults
    # [v2.1.9] THE SWAP: the proventos pair is back (offline + shared)
    # and the demonstrações pair left (the user's correction — THAT
    # pair was the 30s one).
    # [v2.1.10] the round's four new cards join the seed (the catalog's
    # own order — a SAVED layout on an existing install is the widget
    # truth and never auto-adds anything; the fresh grid just shows
    # them).
    # [v2.2.1.12] the 💼 CARTEIRA family leads the alert band (the
    # user's own order: prov_last · prov · sim · div_heat · port), the
    # ⚠️ family follows; proj12 left the catalog entirely.
    assert [(e["id"], e["section"], e["width"]) for e in lay] == [
        ("macro:usd_brl", "macro", "small"),
        ("macro:tr", "macro", "small"),
        ("ticker:BOVA11", "ticker", "medium"),
        ("ranking:ibov", "ranking", "medium"),
        ("ranking:baixas", "ranking", "medium"),
        ("alert:prov_last", "alert", "medium"),
        ("alert:prov", "alert", "medium"),
        ("alert:sim", "alert", "medium"),
        ("alert:div_heat", "alert", "medium"),
        ("alert:port", "alert", "medium"),
        ("alert:watch", "alert", "medium"),
        # [v2.2.1.16] THE USER'S MACRO WIDGET joins the ⚠️ band
        # (the curated twelve — the catalog's own order, right after
        # the price alerts)
        ("alert:macro", "alert", "medium"),
        # [v2.1.13] the round's three cards (cash calendar · market
        # rules · insider cluster-buy)
        ("alert:cash", "alert", "medium"),
        ("alert:market", "alert", "medium"),
        ("alert:insider_cluster", "alert", "medium"),
        ("alert:div_stopped", "alert", "medium"),
        # [v2.2.1.16] the roadmap pair joins the ⚠️ band after the
        # stopped-payers card: the DPA-cut rule + the results radar.
        ("alert:div_cut", "alert", "medium"),
        ("alert:results", "alert", "medium"),
    ]
    # [v2.1.1 · the ratio rework] the seed rides UNPLACED (row/col 0 =
    # never placed): the client flows the flat order at the LIVE column
    # count, so a fresh grid fills the whole width at every viewport
    # (the 8-column packed band with its dead right strip is gone); the
    # heights ride the user's ratio sheet (macro 1 · ticker 3 · ranking
    # 4,5 · alert 2 — human units, 1 linha = 92px).
    # [v2.1.3] the seed's alert band carries the three 📅 cards (the
    # DARF + the two new ones — the prov/dfp cards render their empty
    # states in this isolated fixture).
    # [v2.1.4] the two 📅 TABBED cards seed at 3 row units (the tab bar
    # + the 5 compact rows fit whole — "make it fit on that box"); the
    # DARF card keeps the 2.
    # [v2.1.13] + the round's three alert cards (cash · market ·
    # insider_cluster) — [v2.1.15] deepseek 1: the three seed at THREE
    # row units (the 2-unit default scrolled them inside their cell —
    # cash is a 30-day calendar and insider_cluster a per-week list).
    # [v2.2.1.12] 15 entries (proj12 retired) — [v2.2.1.16]
# 18 (the macro widget + the div_cut/results pair join the ⚠️ band)
    assert [(e["row"], e["col"]) for e in lay] == [
        (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0),
        (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0),
        (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)]
    # [v2.2.1.12] port rides 4 (the account select + the 2-col ×
    # 3-line KPI grid — the user's "2 col, 4 lines" fit)
    assert [e["height"] for e in lay] == [
        1, 1, 3, 4.5, 4.5, 3, 3, 4, 3, 4, 2, 3, 3, 3, 3, 2, 2, 2]
    # the alert family rides the payload (the two proventos cards
    # seed in, their empty states render in this isolated fixture —
    # offline + shared, no network ever on the grid path) + the
    # [v2.1.10] four (their empty states in this fixture too)
    # + catalog
    assert [c["key"] for c in out["alert_cards"]] == [
        "prov_last", "prov", "sim", "div_heat", "port",
        "watch", "macro", "cash", "market", "insider_cluster",
        "div_stopped", "div_cut", "results"]
    assert out["alert_catalog"] == [
        # [v2.2.1.8] the unification — the widget reads the ⚠️ Alertas
        # de preço store (every alert, not the ⭐ targets)
        {"key": "watch", "title": "⚠️ Alertas de preço"},
        # [v2.2.1.16] the user's macro widget joins the ⚠️ family
        {"key": "macro", "title": "📊 Indicadores macro"},
        {"key": "cash", "title": "📅 Caixa — próximos 30 dias"},
        {"key": "market", "title": "🌐 Alertas de mercado"},
        {"key": "insider_cluster",
         "title": "🏢 Registro de cluster (insiders)"},
        {"key": "div_stopped", "title": "⚠️ Proventos que pararam"},
        # [v2.2.1.16] the roadmap pair — the DPA-cut rule + the
        # results radar (the ⚠️ family's own new cards)
        {"key": "div_cut", "title": "⚠️ Corte de dividendo"},
        {"key": "results", "title": "📡 Radar de resultados"}]
    # [v2.2.1.12] the 💼 CARTEIRA family's own catalog — the manager's
    # new subtab lists the five carteira widgets (the user's own
    # order).
    assert out["cart_catalog"] == [
        {"key": "prov_last", "title": "💰 Últimos proventos"},
        {"key": "prov", "title": "📅 Próximos proventos"},
        {"key": "sim", "title": "🧪 Simular (what-if)"},
        {"key": "div_heat", "title": "🔥 Proventos ano × mês"},
        {"key": "port", "title": "💼 Carteira (resumo)"}]
    # the sync-stamp line is GONE (the live-chain note stays None-safe)
    assert "kpis_freshness" not in out


def test_v219_retired_alert_widgets_leave_the_grid(tmp_path, monkeypatch):
    """[v2.1.9] THE SWAP — the demonstrações pair (📅 Próximas /
    🧾 Últimas — the user's correction: THAT pair was the 30s grid
    stall, not the proventos one) and the older ⚠️ DARFs card are out
    of the catalog; a SAVED layout still naming them drops the ids at
    resolve (the grid renders what it knows) and the payload's alert
    family answers the RESTORED proventos pair."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    assert settings_service().update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"},
        {"id": "alert:darfs", "section": "alert", "row": 2, "col": 1,
         "width": "medium"},
        {"id": "alert:dfp", "section": "alert", "row": 2, "col": 2,
         "width": "medium"},
        {"id": "alert:dfp_last", "section": "alert", "row": 2,
         "col": 3, "width": "medium"},
        {"id": "alert:prov_last", "section": "alert", "row": 2,
         "col": 4, "width": "medium"},
    ]})["ok"]
    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([{"key": k, "label": k, "value": "1"}
                                    for k in keys], None, None, None)
    out = svc._compute()
    # the retired ids never resolve (no phantom widgets, no builders)
    assert [e["id"] for e in out["layout"]] == [
        "macro:tr", "alert:prov_last"]
    assert [c["key"] for c in out["alert_cards"]] == ["prov_last"]
    # [v2.1.10] the catalog grew the round's four cards (the retired
    # dfp/dfp_last ids still never resolve)
    # [v2.2.1.12] the 💼 family split — the five carteira cards left
    # the ⚠️ catalog (their own cart_catalog) and proj12 retired.
    assert [c["key"] for c in out["alert_catalog"]] == [
        "watch", "macro", "cash", "market", "insider_cluster",
        "div_stopped", "div_cut", "results"]
    assert [c["key"] for c in out["cart_catalog"]] == [
        "prov_last", "prov", "sim", "div_heat", "port"]
    assert all(c["key"] not in ("darfs", "dfp", "dfp_last")
               for c in out["alert_catalog"])


def test_v219_proventos_cards_share_one_offline_service(tmp_path,
                                                        monkeypatch):
    """[v2.1.9] THE PERF CONTRACT — the restored pair walks ONE shared
    ProventosService (not a fresh one per card) with
    events_for(tk, offline=True) (the b3-dividends self-heal NEVER
    fires from the grid: the v2.1.8 30s stall was per-card fresh
    services + network syncs, twice)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    calls: list[tuple[str, bool]] = []

    class _FakeSvc:
        def events_for(self, tk, offline=False):
            calls.append((tk, offline))
            return [{"rate": 1.0, "ex_date": "2099-01-01",
                     "pay_date": "2099-02-01", "type_key": "div"}]

    fake = _FakeSvc()
    monkeypatch.setattr(homemod, "_proventos_service", lambda: fake)
    monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                        staticmethod(lambda: {"PETR4"}), raising=False)
    card = homemod.HomeService._prov_alert_card()
    last = homemod.HomeService._prov_last_card()
    # every walk is OFFLINE and every walk rides the SAME instance
    assert calls and all(off is True for _tk, off in calls), calls
    assert all(c[0] == "PETR4" for c in calls)
    # the upcoming card lists the future event; the 30-day window
    # card's mine tab walks the same offline path
    mine = [t for t in card["tabs"] if t["key"] == "mine"][0]
    # [v2.1.10] the row splits TICKER + TIPO (the widgets.png ask) —
    # no 💰-per-row flag, no "TK · TIPO" composite code
    assert [(i["ticker"], i["type_key"], i["type_label"])
            for i in mine["items"]] == [("PETR4", "div", "DIV")]
    assert all("flag" not in i and "code" not in i
               for i in mine["items"])


def test_v210_grid_packing_the_row_major_first_fit():
    """The ONE placement algorithm (mirrored client-side in app.js):
    widgets fill left→right, a widget that doesn't fit wraps, and a
    `full` widget always owns its own row."""
    from webui.services.home import _pack_layout

    def _e(wid, width):
        return {"id": wid, "section": "macro", "row": 0, "col": 0,
                "width": width}

    packed = _pack_layout([_e("a", "small"), _e("b", "medium"),
                           _e("c", "small"), _e("d", "full"),
                           _e("e", "large")], 4)
    # [v2.1.1 · the ratio rework] the rows speak TRACKS (the 38px
    # half-unit rows): a macro entry's default 1,0 unit spans 2 tracks,
    # so the `full` widget's first all-free row is 3 and the large
    # lands at 5 (under the full's own 2 tracks).
    assert [(e["id"], e["row"], e["col"]) for e in packed] == [
        ("a", 1, 1), ("b", 1, 2), ("c", 1, 4), ("d", 3, 1), ("e", 5, 1)]
    # a wide widget that doesn't fit in the remaining columns wraps
    packed2 = _pack_layout([_e("a", "medium"), _e("b", "medium"),
                           _e("c", "medium")], 4)
    assert [(e["row"], e["col"]) for e in packed2] == [
        (1, 1), (1, 3), (3, 1)]


def test_v210_saved_layout_drives_the_widgets(tmp_path, monkeypatch):
    """The flat layout is the widget truth when saved: the per-section
    slices (in flat order) drive WHICH cards build; unknown ids drop at
    resolve; the ⚙️ box's catalogs keep riding the payload."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    res = settings_service().update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"},
        {"id": "ticker:PETR4", "section": "ticker", "row": 1, "col": 2,
         "width": "large"},
        {"id": "ranking:ibov", "section": "ranking", "row": 2, "col": 1,
         "width": "medium"},
        {"id": "alert:prov", "section": "alert", "row": 3, "col": 1,
         "width": "full"},
        {"id": "macro:nope", "section": "macro", "row": 9, "col": 9,
         "width": "small"},          # unknown — drops at resolve
        {"id": "bogus:xyz", "section": "macro", "row": 9, "col": 9,
         "width": "small"},          # unknown family — drops too
    ]})
    assert res["ok"], res.get("errors")

    from webui.services.home import HomeService
    svc = HomeService()
    got = {}

    def _fake_kpis(keys=None):
        got["macro"] = list(keys)
        return ([{"key": k, "label": k, "value": "1"} for k in keys],
                None, None, None)
    svc._kpis = _fake_kpis
    out = svc._compute()
    # the macro slice drives the KPI build (the unknown key dropped)
    # [v2.2.1.16] THE MACRO WIDGET'S KEYS JOIN THE SAME PASS — the
    # call carries the layout's own macro slice + the widget's twelve
    # (independent of the individual visibility, one family read).
    assert got["macro"][0] == "tr"
    assert got["macro"] == ["tr"] + [
        k for k in homemod._MACRO_WIDGET_KEYS if k != "tr"]
    # the layout keeps the saved entries (widths + coordinates), the
    # unknown ids gone
    assert [(e["id"], e["width"], e["row"], e["col"]) for e in out["layout"]] == [
        ("macro:tr", "small", 1, 1),
        ("ticker:PETR4", "large", 1, 2),
        ("ranking:ibov", "medium", 2, 1),
        ("alert:prov", "full", 3, 1),
    ]
    # the widgets follow their slices
    assert [t["ticker"] for t in out["ticker_cards"]] == ["PETR4"]
    assert [c["key"] for c in out["cards"]] == ["ibov"]
    assert [c["key"] for c in out["alert_cards"]] == ["prov"]


def test_v210_layout_change_busts_the_memo(tmp_path, monkeypatch):
    """A painel.layout save busts the payload memo immediately (the
    grid drag / the ⚙️ box must read back — not after the TTL)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([], None, None, None)
    first = svc.overview()
    assert settings_service().update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"}]})["ok"]
    second = svc.overview()
    assert second is not first       # recomputed, not the cached object
    assert [e["id"] for e in second["layout"]] == ["macro:tr"]


# ═══ [v2.1.1] THE GRID MADE FREE — the occupancy + heights suite ═════════════


def test_v211_occupancy_packer_and_the_ratio_chain(tmp_path, monkeypatch):
    """The user's ratio sheet, landed: (a) the OCCUPANCY packer is
    height-aware (a widget never lands ON a taller neighbor's rows —
    the v2.1.0 cursor only walked columns); (b) the DRAG's written
    positions — 3 📈 macro cards (1 unit each) stacked BESIDE 1 📊
    ticker (3 units) — ride the payload UNCHANGED (the positions are
    the truth the client renders; the packer is only the FLOW fallback
    for order-driven placement); (c) the packer never mutates its
    input (qwen 2).
    [v2.1.1 · the ratio rework] the heights are the measured sheet
    (macro 1,0 · ticker 3,0 · ranking 4,5 — 1 🃏 = 1,5 📊 = 9 📈 in
    volume, the ranking's "extra space for top 10" gone) and the grid
    rows speak TRACKS (the 38px half-unit: 2 tracks + 1 gap = exactly
    the old 92px row)."""
    from webui.services.home import _pack_layout

    def _m(wid):
        return {"id": wid, "section": "macro", "row": 0, "col": 0,
                "width": "small", "height": 1}

    def _t(wid):
        return {"id": wid, "section": "ticker", "row": 0, "col": 0,
                "width": "medium", "height": 3}

    # (a) the flow is height-aware: a 3-unit ticker (6 tracks) at
    # (1,1-2) and 4,5-unit rankings (9 tracks) BESIDE it — once the
    # first track-row is full, a small macro lands BELOW the ticker's
    # band (track 7 — the ticker ends at track 6), never ONTO the
    # rankings' tracks 1-9
    packed = _pack_layout([
        _t("ticker:PETR4"),
        {"id": "ranking:ibov", "section": "ranking", "row": 0, "col": 0,
         "width": "medium", "height": 4.5},
        {"id": "ranking:baixas", "section": "ranking", "row": 0, "col": 0,
         "width": "medium", "height": 4.5},
        {"id": "ranking:altas", "section": "ranking", "row": 0, "col": 0,
         "width": "medium", "height": 4.5},
        _m("macro:a")], 8)
    assert [(e["id"], e["row"], e["col"]) for e in packed] == [
        ("ticker:PETR4", 1, 1), ("ranking:ibov", 1, 3),
        ("ranking:baixas", 1, 5), ("ranking:altas", 1, 7),
        ("macro:a", 7, 1)]

    # (b) the drag's written positions ride the payload UNCHANGED —
    # the stack the placement drag builds (verified client-side, the
    # positions are the saved truth)
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    assert settings_service().update({"painel.layout": [
        {"id": "ticker:PETR4", "section": "ticker", "row": 1, "col": 1,
         "width": "medium", "height": 3},
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 3,
         "width": "small", "height": 1},
        {"id": "macro:usd_brl", "section": "macro", "row": 2, "col": 3,
         "width": "small", "height": 1},
        {"id": "macro:ipca_mes", "section": "macro", "row": 3, "col": 3,
         "width": "small", "height": 1},
    ]})["ok"]
    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([{"key": k, "label": k, "value": "1"}
                                    for k in keys], None, None, None)
    svc._ticker_cards = lambda quotes, ids, live_map=None: []
    out = svc._compute()
    assert [(e["id"], e["row"], e["col"], e["height"]) for e in out["layout"]] == [
        ("ticker:PETR4", 1, 1, 3), ("macro:tr", 1, 3, 1),
        ("macro:usd_brl", 2, 3, 1), ("macro:ipca_mes", 3, 3, 1)]

    # (c) the packer never mutates the input (the stored layout's
    # coordinates can never be overwritten by a render-time re-pack)
    raw = [_m("macro:a"), _t("ticker:PETR4")]
    raw_copy = [dict(e) for e in raw]
    _pack_layout(raw, 8)
    assert raw == raw_copy


def test_v211_heights_ride_the_layout_entries(tmp_path, monkeypatch):
    """Every layout entry carries `height` (1,0–9,0 row units in 0,5
    steps — 1 linha = 92px, the half-unit track grid): a saved value
    keeps, an out-of-range value falls back to the FAMILY DEFAULT
    (macro 1 · ticker 3 · ranking 4,5 · alert 2 — the user's ratio
    sheet) — AND the previous cut's defaults upgrade on read (ranking
    6 → 4,5 · alert 3 → 2: nobody chose those, the seed wrote them)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import settings_service
    from webui.services.home import _layout_setting
    assert settings_service().update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small", "height": 2},
        {"id": "ticker:PETR4", "section": "ticker", "row": 1, "col": 2,
         "width": "medium", "height": 99},     # out of range → 3
        {"id": "ranking:ibov", "section": "ranking", "row": 2, "col": 1,
         "width": "medium"},                    # missing → 4,5
        {"id": "alert:prov", "section": "alert", "row": 3, "col": 1,
         "width": "medium", "height": "x"},     # unparseable → 2
    ]})["ok"]
    got = [(e["id"], e["height"]) for e in _layout_setting()]
    assert got == [("macro:tr", 2), ("ticker:PETR4", 3),
                   ("ranking:ibov", 4.5), ("alert:prov", 2)]

    # [v2.2.1.13] THE HEIGHT MIGRATION RETIRED (the user's report: a
    # saved 3,0-height alert widget — 📅 Próximos proventos's own seed
    # height — was rewritten to 2 on EVERY read, so the user's resize
    # could never save): a stored height now rides VERBATIM, whatever
    # it is — the old rule rewrote ranking 6 → 4,5 and alert 3 → 2,
    # but since v2.1.10 several alert cards SEED at 3 (and port at 4),
    # so the section-wide rewrite reverted legitimate user choices.
    assert settings_service().update({"painel.layout": [
        {"id": "ranking:ibov", "section": "ranking", "row": 1, "col": 1,
         "width": "medium", "height": 6},      # rides verbatim now
        {"id": "ranking:smll", "section": "ranking", "row": 2, "col": 1,
         "width": "medium", "height": 5},      # custom → rides verbatim
        {"id": "alert:prov", "section": "alert", "row": 3, "col": 1,
         "width": "medium", "height": 3},      # the prov seed's own height
    ]})["ok"]
    got2 = [(e["id"], e["height"]) for e in _layout_setting()]
    assert got2 == [("ranking:ibov", 6), ("ranking:smll", 5),
                    ("alert:prov", 3)]

    # the 0,5 steps snap (a 4,2 read rounds to 4,0; "4,5" parses in the
    # settings page's own string form)
    assert settings_service().update({"painel.layout": [
        {"id": "ranking:ibov", "section": "ranking", "row": 1, "col": 1,
         "width": "medium", "height": 4.2},
    ]})["ok"]
    assert _layout_setting()[0]["height"] == 4.0


def test_v211_alert_walk_gated_by_the_layout(tmp_path, monkeypatch):
    """claude 4 — the IR walk replays EVERY user's history; with no
    alert widget in the layout it never runs at all (the empty-layout
    payload builds without touching ir_report)."""
    homemod = _isolated_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
    monkeypatch.setattr(homemod, "_query_index",
                        lambda code: {"status": "error"})
    from webui.services.settings import settings_service
    assert settings_service().update({
        "painel.layout": [
            {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
             "width": "small"}]})["ok"]
    called = {"n": 0}
    import webui.services.ir_helper as irmod
    real = irmod.ir_report

    def _spy(scope, year=""):
        called["n"] += 1
        return real(scope, year=year)

    monkeypatch.setattr(irmod, "ir_report", _spy, raising=False)
    from webui.services.home import HomeService
    svc = HomeService()
    svc._kpis = lambda keys=None: ([{"key": k, "label": k, "value": "1"}
                                    for k in keys], None, None, None)
    out = svc._compute()
    assert out["alert_cards"] == []
    assert called["n"] == 0          # the walk never ran


# ── [v2.1.6] THE REVIEW ROUND — the B3 universe + the full widget lists ──────
# [v2.1.9] the dfp TODOS B3-filter test left with the demonstrações cards
# (the filter served THAT pair's TODOS tab; the proventos cards read the
# dividends DBs directly — the union's cotahist fallback has no reader
# anymore). The v2.1.6 union rule itself stays pinned by the retired-ids
# + seed contracts above.



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE 💼 RESUMO / ⏸️ STOPPED / 🔥 HEATMAP CARDS
# ══════════════════════════════════════════════════════════════════════

class TestPortfolioCards:
    def test_portfolio_card_the_six_headlines(self, svc, tmp_path,
                                              monkeypatch):
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        # 100 × R$ 10.00; day: prev 9.50 → +50; total: PM 10.00 → 0;
        # cash: no funds → 0
        svc._test_quotes["PETR4"] = 10.00
        svc._test_refdates["PETR4"] = "2026-12-05"
        # [v2.1.11] the day/month reads own their OWN completeness now
        # (openai 2.1): the quote fake carries a prev_close so the day
        # result reads the honest +50 (the old code silently summed
        # what it had); the month/year baselines read the cotahist
        # stub (not_synced) → those rows disclose "—" with their own
        # why instead of a partial sum.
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
        # [v2.2.1.12] THE SIX HEADLINES (the user's renames + adds:
        # "rename Resultado do dia to Resultado (dia)" · "(mês)" · "+
        # Resultado (ano)" · "+ Resultado (total)" · keep Caixa)
        # [v2.2.1.13] THE USER'S GRID ORDER ("💼 Patrimônio - 💰 Caixa
        # disponível / 📈 Resultado (dia) - 🗓️ Resultado (mês) / 📅
        # Resultado (ano) - 🎯 Resultado (total)") — patrimônio beside
        # caixa on the first line, the four results after them.
        codes = [i["code"] for i in card["items"]]
        assert codes == ["Patrimônio", "Caixa disponível",
                         "Resultado (dia)",
                         "Resultado (mês)", "Resultado (ano)",
                         "Resultado (total)"]
        assert card["items"][0]["value_br"] == "R$ 1.000,00"
        assert card["items"][1]["value_br"] == "R$ 0,00"
        # the day result (100 × +0,50) — the second line's lead
        assert card["items"][2]["value_br"] == "+R$ 50,00"
        assert card["items"][2]["signed"] is True
        # the month + year reads DISCLOSE their own gaps (no cotahist
        # in the sandbox → no 21-pregões / last-year baselines) — never
        # a partial sum
        assert card["items"][3]["value_br"] == "—"
        assert card["items"][4]["value_br"] == "—"
        # the TOTAL reads the PM (100 × (10,00 − 10,00) → +0)
        assert card["items"][5]["value_br"] == "+R$ 0,00"
        assert card["items"][5]["signed"] is True
        # [v2.2.1.12] the account catalog rides the card (the select)
        assert isinstance(card["accounts"], list)
        assert isinstance(card["users"], list)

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
            lambda scope, year="", offline=False:
                {"kpis": [], "heatmap": heat})
        card = homemod.HomeService._div_heat_card()
        assert card["key"] == "div_heat"
        assert card["heatmap"]["years"] == ["2026"]
        assert card["heatmap"]["cells"]["2026"][0] == 10.0
        assert card["heatmap"]["months"][0] == "jan"
        assert "escuro" in card["note"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

class _FixedEventsSvc:
    def __init__(self, by_ticker):
        self.by_ticker = by_ticker

    def events_for(self, tk, offline=False):
        return list(self.by_ticker.get(tk, []))


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13 round — the three new cards (cash calendar · market
# rules · insider cluster-buy) + the what-changed digest.
# ══════════════════════════════════════════════════════════════════════════

class TestV2113CashAgendaCard:
    """📅 Caixa — próximos 30 dias (minimax F1's other half): every
    dated cash event with the projected balance after each (the 💰
    Caixa's own projection walk, 30-day window)."""

    def test_catalog_entry(self):
        from webui.services.home import _ALERT_CATALOG
        keys = [k for k, _t in _ALERT_CATALOG]
        assert "cash" in keys and "market" in keys \
            and "insider_cluster" in keys

    def test_empty_book_reads_the_honest_empty(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = homemod.HomeService._cash_agenda_card()
        assert card["key"] == "cash"
        assert card["items"] == []
        assert "carteira" in card["empty"].lower() \
            or "30 dias" in card["empty"]

    def test_a_dated_payment_walks_with_the_balance(self, svc, tmp_path,
                                                    monkeypatch):
        """A future-dated provento payment lands as a row carrying the
        projected balance AFTER it (the walk's running read)."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]           # 100 PETR4 @ 10
        # the card imports cash_projection at call time — patch the
        # portfolio_perf module's own function (the one import reads).
        # [v2.1.13.1] openai P1 — the mock now uses the PRODUCTION
        # contract (``events``, not ``rows``: the v2.1.13 mock masked
        # the empty-card bug), and the signature carries the new
        # ``offline`` kwarg the card passes.
        from webui.services import portfolio_perf
        monkeypatch.setattr(portfolio_perf, "cash_projection",
                            lambda scope, days=90, include_darfs=False,
                            offline=True: {
                                "ok": True,
                                "events": [{
                                    "date": (date.today()
                                             + timedelta(days=5)).isoformat(),
                                    "date_br": "05/12/2026",
                                    "label": "Provento PETR4",
                                    "signed_br": "+R$ 100,00",
                                    "signed": 100.0,
                                    "balance_br": "R$ 100,00",
                                    "balance": 100.0,
                                    "estimated": False}],
                                "kpis": [{"label": "Saldo atual",
                                          "value": "R$ 0,00"},
                                         {"label": "Saldo projetado (30d)",
                                          "value": "R$ 100,00"}]})
        card = homemod.HomeService._cash_agenda_card()
        assert card["items"], "the dated payment should walk"
        row = card["items"][0]
        assert row["code"] == "Provento PETR4"
        assert row["bal_br"] == "R$ 100,00"


class TestV2113MarketAlertsCard:
    """🌐 Alertas de mercado — THRESHOLD RULES over SGS + quotes (a
    SEPARATE family from the ⭐: market conditions, not your own book)."""

    def test_no_rules_reads_the_settings_pointer(self, tmp_path,
                                                 monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = homemod.HomeService._market_alert_card()
        assert card["key"] == "market"
        assert card["items"] == []
        # [v2.2.1.8] the pointer names the rules' own panel tab (they
        # left 🛠️ Global — the user's ask)
        assert "🌐 Alertas de mercado do painel ⚙️" in card["empty"]

    def test_a_rule_over_a_metric_reads_the_real_value(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        # a stubbed metric: IPCA 12m at 5.4% (prev 5.1%)
        monkeypatch.setattr(
            homemod.HomeService, "_market_metric_value",
            staticmethod(lambda metric: (
                {"ipca_12m": (5.4, 5.1, "%", "2026-10-31")}.get(
                    metric, (None, None, "", "")))))
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "ipca_12m", "op": ">", "value": 5},
            {"metric": "ipca_12m", "op": "<", "value": 5},
        ]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert [i["code"] for i in card["items"]] == [
            "IPCA acumulado 12m (%)"]
        assert "5,40" in card["items"][0]["value_br"]

    def test_a_changed_rule_reads_the_move(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod.HomeService, "_market_metric_value",
            staticmethod(lambda metric: (14.75, 14.25, "%",
                                          "2026-11-20")))
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "meta_selic", "op": "changed"}]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert card["items"] and "mudou" in card["items"][0]["due_br"]
        # [v2.2.2.4-fix1] every row carries its RAW RULE — the 🚫
        # button filters the rule out of painel.market_alerts on this
        # identity (the rules carry no id of their own)
        assert card["items"][0]["rule"] == {
            "metric": "meta_selic", "op": "changed", "value": None,
            "label": ""}

    def test_a_quote_rule_reads_the_snapshot_fell(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod, "_market_snapshot",
            lambda: {"status": "ok",
                     "symbols": [{"ticker": "BOVA11", "close": 100.0,
                                  "prev_close": 110.0}]})
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "quote:BOVA11", "op": "fell", "value": 3}]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert card["items"] and "BOVA11" in card["items"][0]["code"]

    def test_a_downed_source_reads_sem_dados_never_a_false_fire(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod.HomeService, "_market_metric_value",
            staticmethod(lambda metric: (None, None, "", "")))
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "usd_brl", "op": ">", "value": 6}]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert [i["flag"] for i in card["items"]] == ["🛰️"]
        assert "sem dados" in card["items"][0]["due_br"]


class TestV2113InsiderClusterCard:
    """[v2.2.2.2] 🏢 Registro de cluster (insiders) — the VLMO records
    (BOTH sides — compra ∥ venda) of the HELD tickers clustered by
    week, displayed CHRONOLOGICALLY, each row on the ticker pill +
    linked to the company's Insiders page (the honest label stays
    REGISTROS, never insiders — the VLMO table carries no stable person
    identifier)."""

    def test_no_book_reads_empty(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = homemod.HomeService._insider_cluster_card()
        assert card["key"] == "insider_cluster"
        assert card["items"] == []

    def test_a_weekly_cluster_of_compra_records_fires(
            self, svc, tmp_path, monkeypatch):
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]            # PETR4 held
        # [v2.1.15.9] THE SAME-WEEK ANCHOR — today−3 straddles the
        # ISO-week seam (Sat/Sun/Mon when today is Tue; Sun/Mon/Tue
        # when Wed): the 3 compras split 2+1 across two weeks and the
        # ≥3 cluster never fired on those days (the Tue/Wed flake).
        # The records anchor to LAST week's Monday — one ISO week,
        # always past, always inside the 90-day window.
        # [v2.2.0] G.3 — THE SERVICE READS BRASÍLIA NOW (the host
        # clock straddles the BRT/UTC midnight): the test freezes the
        # same clock the service reads, so the anchor and the window
        # walk ONE calendar (a fixed mid-week Tuesday — the flake-kill
        # convention).
        from datetime import datetime as _dt
        _frozen = _dt.fromisoformat("2026-12-08T16:30:00")
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: _frozen, raising=True)
        _today = date(2026, 12, 8)
        d0 = _today - timedelta(days=_today.weekday() + 7)
        movements = [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Compra à vista", "Tipo_Cargo": "Diretor",
             "Tipo_Ativo": "Ações", "Quantidade": 1000,
             "Volume": 30000.0 + i}
            for i in range(3)
        ] + [
            # old (outside the window) + a venda (not a compra)
            {"Data_Movimentacao": (_today - timedelta(days=120)
                                   ).isoformat(),
             "Tipo_Movimentacao": "Compra", "Tipo_Cargo": "Diretor",
             "Tipo_Ativo": "Ações", "Quantidade": 1, "Volume": 30.0},
            {"Data_Movimentacao": (d0 + timedelta(days=1)).isoformat(),
             "Tipo_Movimentacao": "Venda", "Tipo_Cargo": "Diretor",
             "Tipo_Ativo": "Ações", "Quantidade": 1, "Volume": 30.0},
        ]
        import webui.services.home as _h
        monkeypatch.setattr(
            _h, "HomeService", type(
                "HS", (homemod.HomeService,), {
                    "_held_tickers": staticmethod(lambda: {"PETR4"})}))
        # [v2.1.15.9] THE STRING TARGET — `_vl.query_engine` only
        # exists as a package attribute when some earlier test already
        # imported the submodule; in isolation the patch crashed with
        # AttributeError (the same order-dependence the .9 stash
        # diagnosis surfaced). The string form makes monkeypatch
        # import the module itself — order-independent.
        # [v2.2.2.1] the card rides the DEDICATED windowed read
        # (purchases_window — the full-history query() was the 45s+
        # hang; the fixture keeps the out-of-window compra + the
        # venda rows the card's own defensive guards still filter).
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": movements})
        card = _h.HomeService._insider_cluster_card()
        assert card["items"], "the 3-record weekly cluster should fire"
        row = card["items"][0]
        # [v2.2.2.2] the RENAMED card's row shape: the ticker-pill
        # branch (ticker + side badge + the per-item insiders link)
        assert row["ticker"] == "PETR4"
        assert row["type_label"] == "compra"
        assert row["type_key"] == "compras"
        assert row["href"] == "/webui/company/PETR4/insiders"
        assert "3 registros" in row["value_br"]
        assert "semana de" in row["due_br"]
        assert card["title"] == "🏢 Registro de cluster (insiders)"
        # [v2.2.2.3] U3b — the SPLIT-COLUMNS payload: Registros ·
        # Semana · Volume Total each own their own field (the renderer
        # renders five spans + the cols header row)
        assert row["cluster"] is True
        assert row["n_br"] == "3"
        # [v2.2.2.6] the compact week rides week_c (the ONE vocabulary —
        # the painel card renamed onto the carteira table's own field)
        assert row["week_c"]
        assert row["vol_br"]
        assert card["cols"] == ["Ticker", "Lado", "Reg.",
                                "Semana", "Volume"]

    def test_two_records_do_not_fire(self, tmp_path, monkeypatch):
        """The bar is ≥3 in the SAME week — two is noise."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        import webui.services.home as _h
        monkeypatch.setattr(
            _h, "HomeService", type(
                "HS", (homemod.HomeService,), {
                    "_held_tickers": staticmethod(lambda: {"PETR4"})}))
        d0 = date.today() - timedelta(days=2)
        movements = [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Compra", "Tipo_Cargo": "Diretor",
             "Tipo_Ativo": "Ações", "Quantidade": 1, "Volume": 1.0}
            for i in range(2)
        ]
        # [v2.1.15.9] THE STRING TARGET — `_vl.query_engine` only
        # exists as a package attribute when some earlier test already
        # imported the submodule; in isolation the patch crashed with
        # AttributeError (the same order-dependence the .9 stash
        # diagnosis surfaced). The string form makes monkeypatch
        # import the module itself — order-independent.
        # [v2.2.2.1] the card's own read is purchases_window now.
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": movements})
        card = _h.HomeService._insider_cluster_card()
        assert card["items"] == []

    def test_the_cluster_timeline_reads_newest_first(self, tmp_path,
                                                    monkeypatch):
        """[v2.2.2.3] U3 — the Painel cluster card reads NEWEST-FIRST
        (the user's ask): week desc — the most recent cluster week
        leads, matching the carteira and company surfaces."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        import webui.services.home as _h
        monkeypatch.setattr(
            _h, "HomeService", type(
                "HS", (homemod.HomeService,), {
                    "_held_tickers": staticmethod(lambda: {"PETR4"})}))
        from datetime import datetime as _dt
        _frozen = _dt.fromisoformat("2026-12-08T16:30:00")
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: _frozen, raising=True)
        _today = date(2026, 12, 8)
        wk_new = _today - timedelta(days=_today.weekday() + 7)
        wk_old = _today - timedelta(days=_today.weekday() + 21)

        def _mk(side):
            def _rd(company, since_iso, **kw):
                movs = []
                for wk in (wk_new, wk_old):
                    for i in range(4):
                        movs.append({
                            "Data_Movimentacao": (
                                wk + timedelta(days=i)).isoformat(),
                            "Tipo_Movimentacao": side,
                            "Volume": 100.0})
                return {"status": "ok", "company": company,
                        "movements": movs}
            return _rd

        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            _mk("Compra"))
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window",
            _mk("Venda"))
        card = _h.HomeService._insider_cluster_card()
        weeks = [i["due_br"] for i in card["items"]]
        assert len(weeks) >= 4
        # the NEWER week leads every same-side pair (week desc)
        got = [i["sort"][0] for i in card["items"]]
        assert got == sorted(got, reverse=True), (
            "the Painel cluster timeline reads NEWEST-FIRST")

    def test_not_synced_owns_the_sync_hint(self, tmp_path, monkeypatch):
        """[v2.2.2.3] openai F4 — the Painel twin of the carteira
        contract: a VLMO db that is NOT SYNCED answers the sync hint,
        never a false "Nenhum cluster" over a missing source."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        import webui.services.home as _h
        monkeypatch.setattr(
            _h, "HomeService", type(
                "HS", (homemod.HomeService,), {
                    "_held_tickers": staticmethod(lambda: {"PETR4"})}))

        def _ns(company, since_iso, **kw):
            return {"status": "not_synced", "error": "vlmo db not found"}

        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window", _ns)
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window", _ns)
        card = _h.HomeService._insider_cluster_card()
        assert card["items"] == []
        assert card.get("vlmo_not_synced") is True
        assert "sincronize" in card["empty"].lower()
        assert "Nenhum cluster" not in card["empty"]


class TestV2113Digest:
    """🕰️ The what-changed digest — computed against the previous
    visit's stamp (painel.last_visit, the ONLY new state), which each
    read rewrites."""

    def test_first_visit_flags_itself_and_writes_the_stamp(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        d = homemod.HomeService._digest(None)
        assert d["first"] is True
        assert d["groups"] == []
        assert d["since"] == ""
        assert d["generated"], "the stamp writes on every read"
        from webui.services.settings import SettingsService
        assert SettingsService().get("painel.last_visit") == d["generated"]

    def test_the_day_movers_group_reads_the_snapshot(self, tmp_path,
                                                     monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        homemod.HomeService._digest(None)      # write the stamp
        snap = {"status": "ok", "symbols": [
            {"ticker": "AAA1", "close": 110.0, "prev_close": 100.0},
            {"ticker": "BBB2", "close": 90.0, "prev_close": 100.0},
            {"ticker": "CCC3", "close": 100.0, "prev_close": 100.0},
        ]}
        d = homemod.HomeService._digest(snap)
        titles = [g["title"] for g in d["groups"]]
        # [v2.2.1.6] the user's ask — the TWO ENDS of the day: 3
        # highest + 3 lowest, one group each (the old single group
        # mixed both directions by ABSOLUTE move).
        assert "Os maiores do dia — alta" in titles
        assert "Os maiores do dia — baixa" in titles
        movers_up = next(g for g in d["groups"]
                         if g["title"] == "Os maiores do dia — alta")
        movers_dn = next(g for g in d["groups"]
                         if g["title"] == "Os maiores do dia — baixa")
        assert [i["code"] for i in movers_up["items"]] == ["AAA1"]
        assert [i["code"] for i in movers_dn["items"]] == ["BBB2"]
        # a no-move (CCC3) never rides either end
        codes = [i["code"] for g in d["groups"] for i in g["items"]
                 if g["title"].startswith("Os maiores do dia")]
        assert "CCC3" not in codes


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13.1 round — THE GRID-STALL FIX ROUND (the user's report:
# "added some of the new cards to Aviso and now grid isnt opening…
# 3 min… [b3_div] Fetching CCRO3… is new… cant open ⚙️ Gerenciar Painel")
# + the four LLM reviews' fixes (roll bug · events contract · RAPT4 TTM
# memo · layout payload · masked-key merge · %FF controlador).
# ══════════════════════════════════════════════════════════════════════════

class TestV21131GridStallFixes:
    """The stall's root cause — the cash card's dividend walk rode
    events_for(offline=False) and fired the b3-dividends self-heal
    network sync per data-less held ticker (30s httpx timeout EACH) —
    plus the ⚙️ box's own hang (it borrowed the FULL home payload for
    its catalogs)."""

    def test_cash_projection_never_self_heals(self, svc, tmp_path,
                                              monkeypatch):
        """[THE STALL FIX] cash_projection's dividend walk passes
        offline=True — the grid NEVER waits on the b3-dividends network
        sync again (the v2.1.9 contract, now honored by every walk the
        projection owns)."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]            # PETR4 held

        calls: list[bool] = []
        from webui.services import portfolio_provents as pp

        def _spy(ticker, offline=False):
            calls.append(bool(offline))
            # a pay-dated future event so the walk has work
            return [{"ex_date": (date.today() - timedelta(days=1)
                                 ).isoformat(),
                     "pay_date": (date.today()
                                  + timedelta(days=5)).isoformat(),
                     "rate": 1.0, "type_key": "div"}]
        monkeypatch.setattr(pp, "_events", _spy)
        from webui.services import portfolio_perf
        rep = portfolio_perf.cash_projection("all", days=30,
                                             include_darfs=True)
        assert rep["ok"]
        assert calls and all(calls), \
            "every events read on the projection path must be offline"

    def test_cash_card_reads_the_events_contract(self, svc, tmp_path,
                                                 monkeypatch):
        """[openai P1] the card consumes cash_projection's REAL output
        key (``events``) — the v2.1.13 card read ``rows`` and rendered
        the honest-empty forever."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]

        from webui.services import portfolio_provents as pp
        monkeypatch.setattr(pp, "_events", lambda ticker, offline=False: [
            {"ex_date": (date.today() - timedelta(days=1)).isoformat(),
             "pay_date": (date.today() + timedelta(days=5)).isoformat(),
             "rate": 1.0, "type_key": "div"}])
        card = homemod.HomeService._cash_agenda_card()
        assert card["items"], "the real-contract payment should walk"
        assert "Provento" in card["items"][0]["code"]

    def test_the_roll_metric_reads_acum_12m_not_dicts(
            self, tmp_path, monkeypatch):
        """[mistral 🔴 / openai P1 — THE ROLL BUG, proven by execution]
        _rolling_12m returns DICTS; the old ``float(roll[-1])`` raised
        TypeError inside the broad except → (None, None, "") → every
        ipca_12m/igpm_12m rule was "sem dados" FOREVER. The read now
        extracts acum_12m exactly like macro.py's own overview."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from webui.services import macro as macromod
        # healthy monthly observations → healthy rolling dicts
        monkeypatch.setattr(
            macromod, "_observations",
            lambda code, rows: [
                {"ref_date": f"2026-{m:02d}-01", "value": 0.5}
                for m in range(1, 14)])   # 13 months → 2 windows
        last, prev, unit, as_of = \
            homemod.HomeService._market_metric_value("ipca_12m")
        assert last is not None, "the roll metric must evaluate"
        assert last > 0
        assert prev is not None
        assert unit == "%"
        assert as_of[:4] == "2026"

    def test_the_roll_metric_with_no_data_degrades_honestly(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from webui.services import macro as macromod
        monkeypatch.setattr(macromod, "_observations",
                            lambda code, rows: [])
        last, prev, unit, as_of = \
            homemod.HomeService._market_metric_value("ipca_12m")
        assert last is None and prev is None

    def test_layout_payload_answers_without_the_card_bodies(
            self, tmp_path, monkeypatch):
        """[THE ⚙️ FIX] the lightweight payload: the three catalogs +
        the resolved layout, NOTHING else — the ⚙️ box no longer waits
        on the full home build (the stall's other half)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        payload = homemod.HomeService.layout_payload()
        assert payload["status"] == "ok"
        assert payload["card_catalog"], "the ranking catalog rides"
        assert payload["kpi_catalog"], "the macro KPI catalog rides"
        assert payload["alert_catalog"], "the alert catalog rides"
        assert payload["layout"], "the resolved layout rides"
        # the CARD BODIES never ride this payload (the whole point)
        for absent in ("cards", "ticker_cards", "alert_cards", "kpis"):
            assert absent not in payload

    def test_a_raising_builder_degrades_not_kills_the_grid(
            self, tmp_path, monkeypatch):
        """The diagnosis tool — the timed builders map: a card builder
        that RAISES renders its honest error card (the user keeps the
        grid + the ⚙️ box to disable the offender) — never a dead
        payload."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)

        def _boom():
            raise RuntimeError("synthetic card failure")
        monkeypatch.setattr(homemod.HomeService, "_market_alert_card",
                            staticmethod(_boom))
        cards = homemod.HomeService._alert_cards({"market"})
        assert len(cards) == 1, "the family survives a broken builder"
        assert cards[0]["key"] == "market"
        assert cards[0]["items"] == []
        assert "Erro ao montar" in cards[0]["empty"]

    def test_the_family_answers_empty_on_no_keys(self, tmp_path,
                                                 monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        assert homemod.HomeService._alert_cards(set()) == []


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.14 round — MACRO (the [object Object] fix + the combined
# snapshot + the union of dates + ONE question per Focus chart). The macro
# page's own tests live HERE (the MacroService seam this file established
# at test_macro_page_kpis_wear_the_family_ladders — _last/_sgs_series/
# _safe_focus module attrs).
# ══════════════════════════════════════════════════════════════════════════

class TestV2114MacroRound:
    """The v2.1.14 macro page changes, pinned with hermetic SGS/Focus
    fakes (the same module-attr seams the v2.0.14 ladder test uses)."""

    def test_overview_rate_cells_are_the_flat_text_chip_tooltip(self,
                                                                monkeypatch):
        """[v2.1.14] THE FLAT CHIP+TOOLTIP CELL (the user's bug: "Selic
        (anualizada) [object Object] ⓘ"): the v2.1.13.1 unit-column fold
        nested a {text, chip} dict INSIDE a {text, tooltip} cell — the
        generic renderer String()'s the inner dict (one unwrap level
        only). The cell is now ONE flat dict: text is a STRING, chip and
        tooltip ride the SAME level."""
        import webui.services.macro as mm

        def _fake_last(code):
            val = {11: 0.05, 12: 0.05, 432: 13.75, 433: 0.14, 189: 1.47,
                   1: 5.8889, 226: 0.1715, 1619: 1621.0}.get(code)
            return ({"status": "ok", "value": val, "ref_date": "2026-11-20"}
                    if val is not None else {"status": "not_synced"})

        def _fake_series(code, days=3650):
            # the rolling-12m reads need the monthly indices
            if code in (433, 189):
                monthly = {433: 0.14, 189: 1.47}[code]
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": monthly}
                    for m in range(1, 13)]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_last", _fake_last)
        monkeypatch.setattr(mm, "_sgs_series", _fake_series)

        rep = mm.MacroService().overview()
        assert rep["status"] == "ok"
        tbl = rep["sections"][0]                # Indicadores Atuais
        assert tbl["title"] == "Indicadores Atuais"
        by_label = {r[0]: r for r in tbl["rows"]}
        # [v2.2.0.10] the CDI row reads the DAILY value now (its chip the
        # daily ladder's own — the annualized rides the tooltip); the
        # Selic row keeps the annualized+tooltip fold.
        assert "Selic (anualizada)" in by_label
        assert "CDI (diária)" in by_label
        for label, tip_probe in (("Selic (anualizada)", "Diária"),
                                 ("CDI (diária)", "Anualizada")):
            cell = by_label[label][1]
            # ONE flat dict — chip + tooltip in the SAME cell
            assert isinstance(cell, dict)
            assert set(cell) == {"text", "chip", "tooltip"}
            assert isinstance(cell["text"], str) and cell["text"]
            assert tip_probe in cell["tooltip"]
            assert cell["chip"]["bg"]            # the ladder read
        # no cell anywhere nests a dict under "text" (the [object Object]
        # shape is gone from the whole table)
        for row in tbl["rows"]:
            for c in row:
                assert not (isinstance(c, dict)
                            and isinstance(c.get("text"), dict))

    def test_overview_carries_the_three_snapshot_charts(self, monkeypatch):
        """[v2.1.14] THE COMBINED SNAPSHOT: the landing tab was a table
        only — three small-multiples charts now ride the sections (one
        per FAMILY, each with its own axis/unit; exact titles)."""
        import webui.services.macro as mm

        def _obs_daily(code):
            # two daily points in each of the last two months
            return {"status": "ok", "observations": [
                {"ref_date": "2026-10-20", "value": 0.05},
                {"ref_date": "2026-11-20", "value": 0.05}]}

        def _fake_series(code, days=3650):
            if code in (11, 12):                 # Selic/CDI diárias
                return _obs_daily(code)
            if code == 432:                       # Meta Copom (a.a.)
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-10-20", "value": 13.75},
                    {"ref_date": "2026-11-20", "value": 13.75}]}
            if code in (433, 189):                # índices mensais
                monthly = {433: 0.14, 189: 1.47}[code]
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": monthly}
                    for m in range(1, 13)]}
            if code == 1:                        # USD/BRL ptax
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-10-20", "value": 5.80},
                    {"ref_date": "2026-11-20", "value": 5.89}]}
            return {"status": "not_synced"}

        def _fake_last(code):
            val = {11: 0.05, 12: 0.05, 432: 13.75, 433: 0.14, 189: 1.47,
                   1: 5.89}.get(code)
            return ({"status": "ok", "value": val,
                     "ref_date": "2026-11-20"}
                    if val is not None else {"status": "not_synced"})

        monkeypatch.setattr(mm, "_last", _fake_last)
        monkeypatch.setattr(mm, "_sgs_series", _fake_series)

        rep = mm.MacroService().overview()
        assert rep["status"] == "ok"
        titles = [s.get("title") for s in rep["sections"]]
        # the three families, exact titles
        assert "Juros básicos — Selic vs CDI vs Meta (% a.a.)" in titles
        assert "Inflação — acumulado 12 meses (%)" in titles
        assert "Câmbio — USD/BRL (média mensal, R$)" in titles
        # each is a CHART after the reference table (never replacing it)
        assert titles[0] == "Indicadores Atuais"
        for t in ("Juros básicos — Selic vs CDI vs Meta (% a.a.)",
                  "Inflação — acumulado 12 meses (%)",
                  "Câmbio — USD/BRL (média mensal, R$)"):
            sec = next(s for s in rep["sections"] if s.get("title") == t)
            assert sec["type"] == "chart"
            assert sec["price_range_selector"] is True

    def test_inflacao_charts_ride_the_union_of_dates(self, monkeypatch):
        """[v2.1.14] THE UNION OF DATES: the v2.1.13.1 date-map join
        plotted IGP-M onto IPCA's label list and DROPPED every IGP-M-only
        month (IGP-M publishes ~a week earlier). Both comparison charts
        now ride the UNION — a month only one index published renders
        with a None gap on the other line."""
        import webui.services.macro as mm

        def _fake_series(code, days=60):
            if code == 433:      # IPCA: oct + dec (NO nov)
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-10", "value": 0.50},
                    {"ref_date": "2026-12", "value": 0.60}]}
            if code == 189:      # IGP-M: nov + dec (NO oct)
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-11", "value": 1.00},
                    {"ref_date": "2026-12", "value": 1.10}]}
            return {"status": "not_synced"}

        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().inflacao()
        assert rep["status"] == "ok"
        monthly, acum = rep["sections"][0], rep["sections"][1]
        union = ["2026-10", "2026-11", "2026-12"]

        # chart 1 — variação mensal: labels are the UNION…
        assert monthly["title"] == "IPCA vs IGP-M — variação mensal (% ao mês)"
        labels = monthly["chart_data"]["data"]["labels"]
        assert labels == union
        ds = {d["label"]: d["data"] for d
              in monthly["chart_data"]["data"]["datasets"]}
        # …and each index carries None on the month it missed
        assert ds["IPCA"] == [0.50, None, 0.60]     # None at 2026-11
        assert ds["IGP-M"] == [None, 1.00, 1.10]    # None at 2026-10

        # chart 2 — acumulado 12m: the SAME union join (an IGP-M-only
        # month at either end keeps its row instead of being dropped)
        assert acum["title"] == "IPCA vs IGP-M — acumulado 12 meses (% em 12m)"
        assert acum["chart_data"]["data"]["labels"] == union

    def test_focus_one_question_per_chart(self, monkeypatch):
        """[v2.1.14] openai P1 — ONE QUESTION PER CHART: the old single
        chart per indicator plotted EVERY horizon's survey rows on one
        x-axis (survey dates repeating, medians connecting DIFFERENT
        reference periods). Now: the KPI + an "— evolução · ref." chart
        (ONE horizon over survey dates) AND a "— curva da pesquisa de"
        chart (ONE survey date over reference months) — the old mixed
        "IPCA — expectativas (%)" chart is GONE."""
        import webui.services.macro as mm
        from datetime import date as _date

        today = _date.today()

        def _ym_plus(k: int) -> str:
            y, m = today.year + (today.month - 1 + k) // 12, \
                (today.month - 1 + k) % 12 + 1
            return f"{y:04d}-{m:02d}"

        h1, h2 = _ym_plus(1), _ym_plus(2)     # the two nearest future months

        def _obs(survey, ref, med):
            return {"data": survey, "data_referencia": ref,
                    "media": med, "mediana": med, "minimo": med - 0.2,
                    "maximo": med + 0.2, "numero_respondentes": 50}

        # DESC by survey date (the engine's own contract): the newest
        # survey carries TWO reference periods; the older one carries h1.
        observations = [
            _obs("2026-12-05", h2, 4.80),
            _obs("2026-12-05", h1, 4.50),
            _obs("2026-11-05", h1, 4.40),
        ]

        def _fake_focus(indicador, frequency):
            if indicador == "IPCA":
                return {"status": "ok", "observations": observations}
            return {"status": "not_synced"}   # Selic/Câmbio degrade

        monkeypatch.setattr(mm, "_safe_focus", _fake_focus)
        rep = mm.MacroService().focus()
        assert rep["status"] == "ok"
        titles = [s.get("title") for s in rep["sections"]]

        # the KPI reads the SAME deterministic horizon (nearest future)
        kpis = {k["label"]: k for k in rep["kpis"]}
        ipca_kpi = next(k for lb, k in kpis.items()
                        if lb.startswith("IPCA (mediana"))
        assert "mediana · " in ipca_kpi["label"]
        assert mm._fmt_month(h1) in ipca_kpi["label"]   # "mediana · jan/2027"
        assert ipca_kpi["value"] == "4,50%"

        # chart A — evolução: ONE horizon, labels are SURVEY dates
        evo = next(t for t in titles if "— evolução · ref." in t)
        assert mm._fmt_month(h1) in evo
        evo_sec = next(s for s in rep["sections"]
                       if s.get("title") == evo)
        assert evo_sec["chart_data"]["data"]["labels"] == \
            ["2026-11-05", "2026-12-05"]          # survey dates ASC
        assert [d["data"] for d in
                evo_sec["chart_data"]["data"]["datasets"]][0] == [4.40, 4.50]

        # chart B — curva: ONE survey date, labels are reference months
        curva = next(t for t in titles if "— curva da pesquisa de" in t)
        assert "05/12/2026" in curva
        curva_sec = next(s for s in rep["sections"]
                         if s.get("title") == curva)
        assert curva_sec["chart_data"]["data"]["labels"] == \
            [mm._fmt_month(h1), mm._fmt_month(h2)]   # reference months

        # the old mixed-horizon chart is GONE
        assert "IPCA — expectativas (%)" not in titles


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.14 round — the 📊 Renda projetada 12m card + the cash
# card's honest error (openai P2 — THE SWALLOW IS GONE).
# ══════════════════════════════════════════════════════════════════════════

class TestV22112Proj12CardRetired:
    """[v2.2.1.12] 📊 RENDA PROJETADA 12M LEFT THE GRID (the user's ask:
    "remove widget Renda projetada 12m") — the builder, the catalog
    entry and the seed height retired; a SAVED layout still naming
    alert:proj12 drops at resolve; the 📅 Agenda keeps its own 📊
    Projeção 12m tab (the projection_12m walk lives there)."""

    def test_the_builder_and_catalog_left(self):
        import webui.services.home as homemod
        assert not hasattr(homemod.HomeService, "_proj12_card")
        assert all(k != "proj12"
                   for k, _t in homemod._ALERT_CATALOG)
        assert all(k != "proj12"
                   for k, _t in homemod._CART_CATALOG)
        assert "proj12" not in homemod._ALERT_KEY_HEIGHT

    def test_a_saved_layout_still_naming_proj12_drops(self, tmp_path,
                                                      monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from webui.services.settings import settings_service
        assert settings_service().update({"painel.layout": [
            {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
             "width": "small"},
            {"id": "alert:proj12", "section": "alert", "row": 2,
             "col": 1, "width": "medium"},
        ]})["ok"]
        from webui.services.home import HomeService
        svc = HomeService()
        svc._kpis = lambda keys=None: (
            [{"key": k, "label": k, "value": "1"}
             for k in keys], None, None, None)
        out = svc._compute()
        assert [e["id"] for e in out["layout"]] == ["macro:tr"]
        assert all(c["key"] != "proj12"
                   for c in out["alert_cards"])


class TestV2114CashCardSwallow:
    """[v2.1.14] openai P2 — THE SWALLOW IS GONE: a cash_projection
    failure used to land in _cash_agenda_card as items=[] (the honest
    empty state a VALID read wears). An exception is an ERROR now — the
    card re-raises and _alert_cards' degradation renders the honest
    "Este card falhou ao carregar" row."""

    def test_a_raising_projection_propagates_out_of_the_card(
            self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from webui.services import portfolio_perf

        import pytest

        def _boom(scope, days=90, include_darfs=False, offline=True):
            raise RuntimeError("synthetic projection failure")
        monkeypatch.setattr(portfolio_perf, "cash_projection", _boom)
        with pytest.raises(RuntimeError):
            homemod.HomeService._cash_agenda_card()

    def test_the_grid_renders_the_honest_error_card(self, tmp_path,
                                                    monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        from webui.services import portfolio_perf

        def _boom(scope, days=90, include_darfs=False, offline=True):
            raise RuntimeError("synthetic projection failure")
        monkeypatch.setattr(portfolio_perf, "cash_projection", _boom)
        cards = homemod.HomeService._alert_cards({"cash"})
        assert len(cards) == 1, "the family survives the broken builder"
        assert cards[0]["key"] == "cash"
        assert cards[0]["items"] == []
        assert cards[0]["subtitle"] == "Este card falhou ao carregar"
        assert "Erro ao montar" in cards[0]["empty"]


# ── [v2.1.15] THE FX PAIR KPIs — live-first with the ptax fallback (the
# user's ask: "USD/BRL (ptax) real time like the other KPIs and EUR/BRL
# as well if not already") ─────────────────────────────────────────────────

class TestV2115FxKpis:

    def test_fx_live_first_and_the_ptax_fallback(self, tmp_path,
                                                 monkeypatch):
        """usd_brl/eur_brl read the LIVE chain first (label without
        "(ptax)", the vs-prev-close delta); a dead chain degrades to the
        SGS ptax close — the label says which one answered."""
        homemod = _isolated_settings(tmp_path, monkeypatch)

        def _fake_live(keys):
            quotes = []
            for k in keys:
                if k == "usd_brl":
                    quotes.append({
                        "key": "usd_brl", "label": "USD/BRL",
                        "currency": "BRL", "decimals": 4, "unit": "",
                        "value": 5.4321, "prev_close": 5.4000,
                        "variation_pct": 0.595,
                        "source": "yahoo",
                        "as_of": "2026-12-07T14:00-03:00"})
            return {"status": "ok", "quotes": quotes,
                    "missing": [k for k in keys
                                if k not in ("usd_brl",)]}

        monkeypatch.setattr(homemod, "_live_quotes", _fake_live)
        # the SGS reads: the ptax fallback's data (and the degrade
        # surface below)
        monkeypatch.setattr(homemod, "_last",
                            lambda code: {"status": "ok",
                                         "value": 5.3000,
                                         "ref_date": "2026-12-04"})
        monkeypatch.setattr(homemod, "_observations",
                            lambda code, rows: [])
        from webui.services.settings import settings_service
        res = settings_service().update(
            {"home.kpis": ["usd_brl", "eur_brl"]})
        assert res["ok"], res.get("errors")

        from webui.services.home import HomeService
        kpis, _note, _fr, _live = HomeService()._kpis()
        by_label = {k["label"]: k for k in kpis}
        # LIVE: the label drops the (ptax) suffix, the value is the live
        # 4-decimal read, the delta vs prev_close rides
        usd = by_label["USD/BRL"]
        assert "5,4321" in usd["value"]
        assert usd["delta"]["dir"] == 1
        assert "ao vivo" in usd["tooltip"]
        # FALLBACK: the chain missed eur_brl → the SGS ptax answers
        # with the (ptax) label
        eur = by_label["EUR/BRL (ptax)"]
        assert "5,3000" in eur["value"]
        assert "ptax" in eur["label"].lower()
        assert "SGS" in eur["tooltip"]


class TestV2115SnapshotInflationUnion:
    """[v2.1.15] mistral F4 — the SNAPSHOT's inflation panel joins by
    the IPCA label set (the method inflacao() abandoned in v2.1.14):
    an IGP-M-only newest month silently vanished; the union keeps it
    with a None gap on the IPCA side."""

    def test_the_igpm_only_month_survives(self, monkeypatch):
        import webui.services.macro as mm

        def _fake_series(code, days=3650):
            if code in (11, 12, 432):
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-10-20", "value": 0.05}]}
            if code == 433:      # IPCA: through nov only
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": 0.14}
                    for m in range(1, 11)]}
            if code == 189:      # IGP-M: ONE month AHEAD (dez/2026)
                return {"status": "ok", "observations": [
                    {"ref_date": f"2026-{m:02d}-01", "value": 1.47}
                    for m in range(1, 12)]
                    + [{"ref_date": "2026-12-01", "value": 1.47}]}
            if code == 1:
                return {"status": "ok", "observations": [
                    {"ref_date": "2026-11-20", "value": 5.89}]}
            return {"status": "not_synced"}

        def _fake_last(code):
            val = {11: 0.05, 12: 0.05, 432: 13.75, 433: 0.14, 189: 1.47,
                   1: 5.89}.get(code)
            return ({"status": "ok", "value": val,
                     "ref_date": "2026-12-01"}
                    if val is not None else {"status": "not_synced"})

        monkeypatch.setattr(mm, "_last", _fake_last)
        monkeypatch.setattr(mm, "_sgs_series", _fake_series)
        rep = mm.MacroService().overview()
        chart = next(s for s in rep["sections"]
                     if s.get("title") == "Inflação — acumulado 12 (%)"
                     or s.get("title")
                     == "Inflação — acumulado 12 meses (%)")
        # the IGP-M-only dez/2026 rides the labels (with a None on the
        # IPCA side — never dropped)
        assert "2026-12-01" in chart["chart_data"]["data"]["labels"]
        ipca = next(d for d in chart["chart_data"]["data"]["datasets"]
                    if d["label"] == "IPCA 12m")
        i = chart["chart_data"]["data"]["labels"].index("2026-12-01")
        assert ipca["data"][i] is None
        igpm = next(d for d in chart["chart_data"]["data"]["datasets"]
                    if d["label"] == "IGP-M 12m")
        assert igpm["data"][i] is not None


class TestV21153LivePainelRound:
    """[v2.1.15.3] THE ALWAYS-ON LIVE ROUND — the priority-ordered live
    candidates (openai F2 + the IBOV/SMLL Top 10 constituents ask), the
    fallback-row overlay (F3), the walk's own 8s budget + stale memo
    (deepseek 1 / mistral F3), the 📈 macro + index-card live flags and
    the mixed-bases subtitle disclosure (mistral F2)."""

    def test_candidates_are_priority_ordered_with_the_constituents(self):
        """F2 (openai) + the user's ask — the result is an ORDERED LIST:
        the 📊 ticker KPIs first, the IBOV/SMLL constituents right
        after them, the ranking pools later; a set + sorted() used to
        discard that priority (the configured cards could starve)."""
        from webui.services.home import HomeService
        snap = _snap_fixture()
        cands = HomeService._live_candidates(snap, ["PETR4", "BOVA11"],
                                              ["HGBS11", "AAPL34"])
        assert isinstance(cands, list)
        assert cands[0] == "PETR4" and cands[1] == "BOVA11"
        assert cands[2] == "HGBS11" and cands[3] == "AAPL34"
        # deduped, never a set (order is the contract)
        assert len(cands) == len(set(cands))
        # the mover/volume pools join AFTER the displayed cards
        # (AAPL34's +6,27% is the snapshot's top |mover| anyway)
        assert "SMAL11" in cands and "IVVB11" in cands

    def test_the_walk_preserves_the_priority_order(self, monkeypatch):
        """F2 — the ordered list reaches b3_quotes unchanged (the head
        of the list is the head of the walk's budget)."""
        import webui.services.home as homemod
        from webui.services.home import HomeService
        seen: list[str] = []

        def _fake(tks, **kw):
            seen.extend(list(tks))
            return {"status": "ok", "symbols": [], "missing": []}

        monkeypatch.setattr(homemod, "_b3_live", _fake)
        HomeService._LIVE_MEMO.clear()
        out = HomeService._fetch_b3_live(["ZZZZ4", "PETR4"])
        assert out == {}
        assert seen == ["ZZZZ4", "PETR4"]
        HomeService._LIVE_MEMO.clear()

    def test_the_walk_rides_its_own_short_budget(self, monkeypatch):
        """deepseek 1 / mistral F3 — the Painel's live walk carries its
        OWN 8s deadline (never the whole 15s chain budget: the EOD
        snapshot answers underneath, a stalled paint is worse than a
        couple of EOD rows)."""
        import webui.services.home as homemod
        from webui.services.home import HomeService
        kw_seen: dict = {}

        def _fake(tks, **kw):
            kw_seen.update(kw)
            return {"status": "ok", "symbols": [], "missing": []}

        monkeypatch.setattr(homemod, "_b3_live", _fake)
        HomeService._LIVE_MEMO.clear()
        HomeService._fetch_b3_live(["PETR4"])
        assert kw_seen.get("deadline") == HomeService._LIVE_WALK_BUDGET
        assert HomeService._LIVE_WALK_BUDGET < 15.0
        HomeService._LIVE_MEMO.clear()

    def test_the_stale_memo_serves_without_a_second_walk(self, monkeypatch):
        """deepseek 1 / mistral F3 — stale-while-revalidate: a served
        row is memoized; the next loads read the memo instantly (no
        network walk per 60s payload expiry)."""
        import webui.services.home as homemod
        from webui.services.home import HomeService
        calls = {"n": 0}

        def _fake(tks, **kw):
            calls["n"] += 1
            return {"status": "ok", "symbols": [
                {"ticker": "PETR4", "close": 41.11, "prev_close": 40.38,
                 "variation_pct": 1.81, "refdate": "2026-12-08",
                 "live": True, "source": "yahoo", "as_of": "10:40"}],
                "missing": []}

        monkeypatch.setattr(homemod, "_b3_live", _fake)
        HomeService._LIVE_MEMO.clear()
        one = HomeService._fetch_b3_live(["PETR4"])
        two = HomeService._fetch_b3_live(["PETR4"])
        assert calls["n"] == 1
        assert one["PETR4"]["close"] == two["PETR4"]["close"] == 41.11
        HomeService._LIVE_MEMO.clear()

    def test_the_fallback_ticker_card_reads_the_live_overlay(self, tmp_path,
                                                             monkeypatch):
        """F3 (openai) — POMO4 is absent from the snapshot (the
        quotes_for fallback path); the live chain's answer overlays the
        fallback row instead of being discarded (the card used to show
        the last cotahist close even when the chain HAD just answered)."""
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(homemod, "_quotes_for", _fake_quotes_for)
        monkeypatch.setattr(homemod, "_range_52w", _fake_range_52w)
        live = {"POMO4": {"ticker": "POMO4", "close": 2.55,
                          "prev_close": 2.40, "variation_pct": 6.25,
                          "refdate": "2026-12-08", "live": True,
                          "source": "yahoo", "as_of": "10:40"}}
        from webui.services.home import HomeService
        cards = HomeService()._ticker_cards({}, ["POMO4"], live)
        pom = cards[0]
        # the LIVE price rides the card (the fallback's 2.44 never wins)
        assert pom["value"] == "R$ 2,55"
        assert pom["live"] is True
        assert "ao vivo" in pom["tooltip"]
        # the fallback's own metadata survives underneath
        assert pom["name"] == "MARCOPOLO"

    def test_the_macro_live_cards_carry_the_live_flag(self, tmp_path,
                                                       monkeypatch):
        """[v2.1.15.3] the user's ask — the 📈 macro KPIs wear the green
        dot when the live chain answered; a missed key keeps no dot."""
        homemod = _isolated_settings(tmp_path, monkeypatch)

        def _fake_live(keys):
            quotes = [{"key": "ibov", "label": "IBOV",
                       "value": 129351.0, "prev_close": 129001.0,
                       "variation_pct": 0.27, "decimals": 0,
                       "unit": "pts", "source": "yahoo",
                       "as_of": "2026-12-08T11:00-03:00"}]
            return {"status": "ok", "quotes": quotes,
                    "missing": [k for k in keys if k != "ibov"]}

        monkeypatch.setattr(homemod, "_live_quotes", _fake_live)
        from webui.services.settings import settings_service
        assert settings_service().update({"home.kpis": ["ibov"]})["ok"]
        from webui.services.home import HomeService
        kpis, _note, _fr, _live = HomeService()._kpis()
        assert kpis[0]["live"] is True

    def test_the_index_card_rows_carry_the_live_flag(self, monkeypatch):
        """[v2.1.15.3] the user's ask — the IBOV/SMLL Top 10 rows read
        live prices (the PESO stays cotahist) and wear the dot."""
        import webui.services.home as homemod
        monkeypatch.setattr(
            homemod, "_query_index",
            lambda code: {"status": "ok", "ref_date": "2026-11-24",
                          "constituents": [
                              {"ticker": "PETR4",
                               "company_name": "PETROBRAS",
                               "participation": 8.5}]})
        from webui.services.home import HomeService
        quotes = {"PETR4": {"close": 41.0, "variation_pct": 1.0,
                            "live": True}}
        card = HomeService()._index_card("IBOV", "IBOV · Top 10", quotes)
        assert card["items"][0]["live"] is True
        assert card["items"][0]["value"] == "R$ 41,00"

    def test_the_ranking_subtitle_discloses_the_mixed_bases(self):
        """[v2.1.15.3] mistral F2 — with live rows served, the subtitle
        names BOTH bases (a mixed-clock ranking never reads as a bug).
        [v2.1.15.4] F4 (openai P3) — the count is the CARD'S OWN now
        (N/M of the DISPLAYED rows), not the global walk count: the
        global len(live_map) mixed ticker KPIs, constituents, movers
        and rank pools into a number the card's own rows didn't own."""
        from webui.services.home import HomeService
        # overlay live rows on part of the fixture's symbols (the
        # b3_quotes overlay lands on the snapshot's own rows)
        snap = _snap_fixture()
        live_on = {"BOVA11", "SMAL11", "PETR4"}   # 3 of the 7 walk rows
        for s in snap["symbols"]:
            if s["ticker"] in live_on:
                s["live"] = True
        cards = HomeService()._ranking_cards(snap, live_count=3)
        by_key = {c["key"]: c for c in cards}
        subs = {k: c["subtitle"] for k, c in by_key.items()}
        # a FULLY-live card reads "M/M ao vivo" — no fallback mention
        # (the native universe is PETR4 alone, and it is live)
        assert "1/1 ao vivo" in subs["negocios"]
        assert "demais" not in subs["negocios"]
        # a MIXED card names the fallback basis: the ETF movers card
        # shows BOVA11/SMAL11 live + IVVB11 on the cotahist EOD
        assert ("2/3 ao vivo (demais: fechamento)"
                in subs["altas_etf"]), subs["altas_etf"]
        # and with NO live rows the subtitle stays the plain session line
        plain = HomeService()._ranking_cards(_snap_fixture(), live_count=0)
        assert "ao vivo" not in plain[0]["subtitle"]

    # ── [v2.1.15.4] THE LIVE-COVERAGE + DOT-HONESTY ROUND ──────────────

    def test_the_movers_pools_ride_before_the_rank_pools(self):
        """[v2.1.15.4] the user's report ("not all tickers in Maiores
        Baixas and Maiores Altas have LIVE dots") — the candidates are
        MOVERS-FIRST across every universe: on the 8s walk budget the
        altas/baixas pools own the head right after the displayed
        cards, never behind the ~96 rank-pool tickers the old
        per-universe loop put in front of them."""
        from webui.services.home import HomeService
        cands = HomeService._live_candidates(_snap_fixture(),
                                             ["PETR4"], [])
        # PETR4 (the ticker KPI) first, then the movers of EVERY
        # universe, and only then the trades/volumes rank pools —
        # within one universe the mover pool precedes its own rank
        # pool too (the fixture's rank pools are the trade-count /
        # volume sorts, whose leaders here are PETR4/BOVA11)
        assert cands[0] == "PETR4"
        # the ETF universe's movers (SMAL11 −1,54% | BOVA11 +1,21%)
        # ride before ANY bdr/fii rank entry
        assert cands.index("SMAL11") < cands.index("HGBS11")
        assert cands.index("BOVA11") < cands.index("HGBS11")
        # every displayed universe's mover pool is in the walk at all
        for tk in ("BOVA11", "SMAL11", "PETR4", "AAPL34", "MSBR34",
                   "HGBS11"):
            assert tk in cands

    def test_the_index_card_falls_back_to_the_live_row(self, monkeypatch):
        """[v2.1.15.4] F3 (openai P2) — a constituent ABSENT from the
        cotahist snapshot (an illiquid paper, 10+ sessions silent) was
        fetched live by the walk and then silently DISCARDED: the card
        rendered "—" under a quote the chain had earned. The card now
        falls back to the constituent's OWN live row (the peso/name
        stay the index's own)."""
        import webui.services.home as homemod
        monkeypatch.setattr(
            homemod, "_query_index",
            lambda code: {"status": "ok", "ref_date": "2026-11-24",
                         "constituents": [
                             {"ticker": "PETR4",
                              "company_name": "PETROBRAS",
                              "participation": 8.5},
                             {"ticker": "VALE3",
                              "company_name": "VALE",
                              "participation": 7.0}]})
        from webui.services.home import HomeService
        quotes = {"PETR4": {"close": 41.0, "variation_pct": 1.0,
                            "live": True}}
        live_map = {"VALE3": {"ticker": "VALE3", "close": 61.5,
                              "variation_pct": 0.8, "live": True}}
        card = HomeService()._index_card("IBOV", "IBOV · Top 10",
                                         quotes, live_map)
        # PETR4 rides the snapshot quote; VALE3 (absent from the
        # snapshot) falls back to its OWN live row — priced, dotted
        items = {i["ticker"]: i for i in card["items"]}
        assert items["PETR4"]["value"] == "R$ 41,00"
        assert items["PETR4"]["live"] is True
        assert items["VALE3"]["value"] == "R$ 61,50"
        assert items["VALE3"]["live"] is True
        # the index's OWN fields survive the fallback (peso/name)
        assert items["VALE3"]["extra"]["text"] == "7,000%"
        assert items["VALE3"]["name"] == "VALE"

    def test_the_stale_memo_loses_the_green_dot(self):
        """[v2.1.15.4] deepseek 3 — the 150s memo used to serve the
        green "● ao vivo" dot on a quote up to 149s old. After the
        60s honesty window the memo-served row wears live=False +
        stale=True (the client's gray ⏱ dot); the walk's fresh rows
        keep the green one."""
        from webui.services.home import HomeService
        import time as _time
        HomeService._LIVE_MEMO.clear()
        now = _time.monotonic()
        # a row memoized 100s ago (past the 60s window, inside the
        # 150s TTL) and a fresh one (memoized now)
        HomeService._LIVE_MEMO["OLD4"] = (
            now - 100.0,
            {"ticker": "OLD4", "close": 10.0, "live": True})
        HomeService._LIVE_MEMO["NEW4"] = (
            now - 5.0,
            {"ticker": "NEW4", "close": 20.0, "live": True})
        out = HomeService._fetch_b3_live(["OLD4", "NEW4"])
        assert out["NEW4"]["live"] is True
        assert "stale" not in out["NEW4"]
        assert out["OLD4"]["live"] is False
        assert out["OLD4"]["stale"] is True
        assert out["OLD4"]["close"] == 10.0   # the price itself serves
        # the ORIGINAL memo row keeps its own live=True (the stale
        # twin is a served COPY — the next walk re-serves it green)
        assert HomeService._LIVE_MEMO["OLD4"][1]["live"] is True
        HomeService._LIVE_MEMO.clear()


# ── [v2.1.15.5] THE ⭐ CARTEIRAS FAMILY + the STALE subtitle bucket ──────

class TestV21155StarCards:
    """One card per starred account — the header's day gain + the
    ranking-row family for every held ticker (the user's ask),
    hand-computed."""

    def _book(self, svc):
        from tests.webui.conftest import _seed, _tx
        _, aid = _seed(svc)
        _tx(svc, aid, ticker="PETR4", quantity=100, price=10.0,
            date="2026-12-01")
        _tx(svc, aid, ticker="VALE3", quantity=50, price=20.0,
            date="2026-12-01")
        return aid

    def _armed(self, svc, monkeypatch):
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "_portfolio_service", svc)
        from webui.services.home import HomeService
        return HomeService

    def test_the_star_card_reads_the_day_gain_and_live_rows(self, svc,
                                                            monkeypatch):
        """The header gain = Σ qty × (cotação − fech. anterior) — with a
        live row in the book, the header reads the LIVE rows only
        ([v2.1.15.6] mistral F3: an EOD row would contribute
        YESTERDAY's gain to a strip labeled "hoje"; PETR4 live +R$ 20
        over its own 1.000 base → +2,00%), the rows read live price +
        % + the position, and the subtitle discloses the card's own
        live coverage + the PARTIAL read."""
        aid = self._book(svc)
        HomeService = self._armed(svc, monkeypatch)
        quotes = {
            "PETR4": {"ticker": "PETR4", "name": "PETROBRAS",
                      "bdi_code": 2, "close": 10.2,
                      "prev_close": 10.0, "variation_pct": 2.0,
                      "live": True},
            "VALE3": {"ticker": "VALE3", "name": "VALE",
                      "bdi_code": 2, "close": 20.0,
                      "prev_close": 20.0, "variation_pct": 0.0},
        }
        cards = HomeService()._star_cards([aid], quotes, {})
        assert len(cards) == 1
        card = cards[0]
        # [v2.1.15.6] the title carries the USER ("include user name
        # before carteiras name") — same-named accounts across users
        # tell apart on the grid too.
        assert card["title"] == "⭐ Ana · Principal"
        assert card["key"] == aid and card["account_id"] == aid
        # the day gain, LIVE rows only: 100×(10,2−10,0) = +20 over the
        # live base 1.000 → +2,00% (the EOD VALE3 row stays out of the
        # "hoje" strip — its 50×0 would read yesterday's flat day)
        assert card["gain_brl"] == "+R$ 20,00"
        assert card["gain_pct"] == "+2,00%"
        assert card["tone"] == "pos"
        # [v2.1.15.7] deepseek #4 — a LIVE row owns the "hoje" clock
        assert card["gain_lbl"] == "hoje"
        # the heaviest position reads first (PETR4 1.020 > VALE3 1.000)
        assert [i["ticker"] for i in card["items"]] == ["PETR4", "VALE3"]
        petr = card["items"][0]
        assert petr["live"] is True
        assert petr["value"] == "R$ 10,20"
        assert petr["variation"] == "+2,00%"
        assert petr["extra"]["label"] == "posição"
        assert "1.020" in petr["extra"]["text"]
        vale = card["items"][1]
        assert vale["live"] is False
        # the subtitle: coverage + the PARTIAL read (mistral F3)
        assert "1/2 ao vivo" in card["subtitle"]
        assert "ganho parcial ao vivo (1/2)" in card["subtitle"]
        assert "hoje" not in card["subtitle"]

    def test_a_fully_eod_book_keeps_the_whole_book_gain(self, svc,
                                                        monkeypatch):
        """[v2.1.15.6] mistral F3's other half — a book with NO live
        row keeps the WHOLE-book EOD read (the partial rule only
        applies when a live row exists to own the "hoje" clock)."""
        aid = self._book(svc)
        HomeService = self._armed(svc, monkeypatch)
        quotes = {
            "PETR4": {"ticker": "PETR4", "close": 10.2,
                      "prev_close": 10.0, "variation_pct": 2.0},
            "VALE3": {"ticker": "VALE3", "close": 20.4,
                      "prev_close": 20.0, "variation_pct": 2.0},
        }
        cards = HomeService()._star_cards([aid], quotes, {})
        card = cards[0]
        # both rows EOD: the whole book — 100×0,2 + 50×0,4 = +40 over
        # the 2.000 base → +2,00%
        assert card["gain_brl"] == "+R$ 40,00"
        assert card["gain_pct"] == "+2,00%"
        assert "parcial" not in card["subtitle"]
        # [v2.1.15.7] deepseek #4 — the header NAMES ITS SESSION instead
        # of a "hoje" carrying the EOD pregão's move: the session date
        # rides the call ("08/12 · fechamento"); without one, the honest
        # bare "fechamento".
        assert card["gain_lbl"] == "fechamento"
        cards2 = HomeService()._star_cards([aid], quotes, {},
                                           session_date="2026-12-08")
        assert cards2[0]["gain_lbl"] == "08/12 · fechamento"

    def test_the_star_card_degrades_honestly(self, svc, monkeypatch):
        """A missing quote reads '—' and flags the incomplete gain; a
        zero-position account reads its own empty state; a deleted
        account's id drops."""
        aid = self._book(svc)
        HomeService = self._armed(svc, monkeypatch)
        # VALE3 without a quote row — the gain reads incomplete
        quotes = {"PETR4": {"ticker": "PETR4", "close": 10.2,
                            "prev_close": 10.0, "variation_pct": 2.0,
                            "live": True}}
        cards = HomeService()._star_cards([aid], quotes, {})
        card = cards[0]
        assert card["gain_brl"] is None
        assert "cotação incompleta" in card["subtitle"]
        assert any(i["ticker"] == "VALE3" and i["value"] == "—"
                   for i in card["items"])
        # a stale star id (the deleted account) drops — no phantom card
        assert HomeService()._star_cards(["nope"], quotes, {}) == []

    def test_the_live_pool_rides_the_starred_accounts_first(self):
        """[v2.1.15.5] the starred accounts' own held tickers own the
        head of the live walk right after the configured ticker KPIs —
        the user's money never sits behind the rank pools."""
        from webui.services.home import HomeService
        cands = HomeService._live_candidates(
            _snap_fixture(), ["PETR4"], ["BOVA11"], star_ids=["HGBS11"])
        assert cands.index("HGBS11") < cands.index("BOVA11")
        assert cands.index("HGBS11") > cands.index("PETR4")

    def test_the_star_layout_family_round_trips(self, tmp_path,
                                                monkeypatch):
        """The star: section validates through the settings save and
        survives the layout's own read (the ⚙️ box's save path)."""
        _isolated_settings(tmp_path, monkeypatch)
        from webui.services.settings import settings_service
        assert settings_service().update({"painel.layout": [
            {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
             "width": "small"},
            {"id": "star:acc1", "section": "star", "row": 2, "col": 1,
             "width": "medium"},
        ]})["ok"]
        from webui.services.home import _layout_setting, _ROW_HEIGHT
        lay = {e["id"]: e for e in _layout_setting()}
        assert "star:acc1" in lay
        assert lay["star:acc1"]["section"] == "star"
        assert _ROW_HEIGHT["star"] == 4.5

    def test_the_resolver_keeps_the_star_entries_and_the_grid_renders(
            self, svc, tmp_path, monkeypatch):
        """[v2.1.15.6] THE ROUND'S OWN BUG (openai P1 #2 / deepseek #3
        — the user: "after selecting the ones i wanted, it wasnt added
        to the grid"): _resolve_layout() built its known set from
        macro/ticker/ranking/alert only, so every saved star: entry
        DROPPED at resolve — the ⚙️ box saved the card, the grid never
        rendered it. The full path now answers: save → resolve → the
        overview payload carries the star card. The star slice also
        validates against the ⭐ (watch) accounts (the user's rule):
        an account that lost its ⭐ or was deleted drops at resolve."""
        _isolated_settings(tmp_path, monkeypatch)
        aid = self._book(svc)
        HomeService = self._armed(svc, monkeypatch)
        # the account carries the ⭐ (the carteira page's ☆→⭐ toggle)
        assert svc.update_account(aid, {"watch": True})["ok"]
        from webui.services.settings import settings_service
        assert settings_service().update({"painel.layout": [
            {"id": "star:" + aid, "section": "star", "row": 1,
             "col": 1, "width": "medium"},
        ]})["ok"]
        # the resolver KEEPS the entry (the v2.1.15.5 code dropped it)
        layout, _mk, _tk, _ck, _ak = HomeService._resolve_layout()
        assert [e["id"] for e in layout] == ["star:" + aid]
        # the full overview payload renders the card (deepseek's
        # save→resolve→overview path, not just the settings storage)
        payload = HomeService().overview()
        assert payload["status"] == "ok"
        stars = payload.get("star_cards") or []
        assert [c["account_id"] for c in stars] == [aid]
        assert stars[0]["title"] == "⭐ Ana · Principal"
        # an account that LOST its ⭐ drops at resolve — no phantom
        # card, no stale layout entry
        assert svc.update_account(aid, {"watch": False})["ok"]
        layout2, _mk, _tk, _ck, _ak = HomeService._resolve_layout()
        assert layout2 == []
        payload2 = HomeService().overview()
        assert payload2.get("star_cards") == []

    def test_the_star_catalog_lists_only_the_starred_accounts(
            self, svc, monkeypatch):
        """[v2.1.15.6] the user's rule — "i just want the carteiras
        with ⭐, to make easier to select": the ⚙️ box's ⭐ section
        catalog lists ONLY the accounts carrying the ⭐ (the carteira
        page's own toggle), each titled "usuário · carteira"."""
        from tests.webui.conftest import _seed, _tx
        uid, aid1 = _seed(svc, user="Ana", account="XP")
        _seed(svc, user="Ana", account="Rico")
        uid_b, aid_b = _seed(svc, user="Bruno", account="XP")
        _, aid_c = _seed(svc, user="Ana", account="Fatura")
        assert svc.update_account(aid1, {"watch": True})["ok"]
        assert svc.update_account(aid_b, {"watch": True})["ok"]
        # aid_c and Rico carry NO ⭐ — never candidates
        HomeService = self._armed(svc, monkeypatch)
        cat = HomeService._star_catalog()
        assert [c["key"] for c in cat] == [aid1, aid_b]
        # the USER rides before the carteira name (the user's ask) —
        # the two XP accounts tell apart across users
        titles = {c["key"]: c["title"] for c in cat}
        assert titles[aid1] == "Ana · XP"
        assert titles[aid_b] == "Bruno · XP"

    def test_the_ranking_subtitle_counts_the_stale_bucket(self):
        """[v2.1.15.5] openai P3 #6 — three states, not two: a stale
        memo row (the gray ⏱ dot) is neither 'ao vivo' nor a COTAHIST
        close — the subtitle reads its own bucket."""
        from webui.services.home import HomeService
        snap = _snap_fixture()
        # BOVA11 live, SMAL11 STALE (60–150s memo), IVVB11 on the EOD
        for s in snap["symbols"]:
            if s["ticker"] == "BOVA11":
                s["live"] = True
            if s["ticker"] == "SMAL11":
                s["stale"] = True
        cards = HomeService()._ranking_cards(snap, live_count=1)
        subs = {c["key"]: c["subtitle"] for c in cards}
        # the ETF movers slice shows all three ETFs: 1/3 ao vivo ·
        # 1 desatualizado (demais: fechamento)
        assert "1/3 ao vivo" in subs["altas_etf"], subs["altas_etf"]
        assert "1 desatualizado" in subs["altas_etf"]
        assert "demais: fechamento" in subs["altas_etf"]

    # ── [v2.2.0.13] the 🧪 what-if widget's payload ─────────────────────

    def test_sim_card_carries_the_held_tickers(self, svc, tmp_path,
                                               monkeypatch):
        """The user's ask (the ⚠️ Avisos family gains the 🧪 Simular
        widget): the card is the LIGHTWEIGHT seat — the held tickers
        ride the payload (the client's interactive form offers them),
        and no quotes are fetched at build time."""
        from tests.webui.conftest import _isolated_settings, _seed, _tx
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        _tx(svc, aid, ticker="VALE3", quantity=10, price=18.0)
        import webui.services.portfolio as pfmod
        monkeypatch.setattr(pfmod, "portfolio_service", lambda: svc)
        card = homemod.HomeService._sim_card()
        assert card["key"] == "sim"
        assert card["sim_kind"] is True
        assert card["tickers"] == ["PETR4", "VALE3"]
        # the honest empty names the door
        assert "Carteira" in card["empty"]
        # [v2.2.1.2] THE USER MAP — every account rides with its
        # owner's id + name and the users list rides with it (the
        # widget's selector names WHOSE account each option is and
        # offers the user:{id} scopes the Carteira saves under).
        assert card["users"], "the payload carries the users list"
        assert card["accounts"][0]["user_id"]
        assert "user_name" in card["accounts"][0]

    def test_sim_card_empty_without_a_book(self, tmp_path, monkeypatch):
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = homemod.HomeService._sim_card()
        assert card["key"] == "sim"
        assert card["tickers"] == []
        assert card["items"] == []

    def test_sim_card_registered_in_the_alert_catalog(self):
        """[v2.2.1.12] The ⚙️ manager's 💼 CARTEIRA family lists the
        widget (the catalog + the height bucket for a fresh grid) —
        the five carteira cards left the ⚠️ Avisos family for their
        own subtab at the user's ask."""
        import webui.services.home as homemod
        keys = [k for k, _t in homemod._CART_CATALOG]
        assert keys == ["prov_last", "prov", "sim", "div_heat", "port"]
        assert "sim" in keys
        assert homemod._ALERT_KEY_HEIGHT.get("sim") == 4
        # the ⚠️ family keeps the five avisos + [v2.2.1.16] the
        # roadmap pair (div_cut · results)
        assert [k for k, _t in homemod._ALERT_CATALOG] == [
            "watch", "macro", "cash", "market", "insider_cluster",
            "div_stopped", "div_cut", "results"]
        # proj12 left BOTH catalogs (the user's "remove widget Renda
        # projetada 12m")
        assert "proj12" not in keys
        assert all(k != "proj12" for k, _t in homemod._ALERT_CATALOG)
        assert homemod._ALERT_KEY_HEIGHT.get("port") == 4


# ════════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] THE USER'S UI ROUND — the ⚠️Avisos macro widget (the curated
# twelve, 3-per-row), the composite's retirement (pinned in
# test_static_assets) and the widget's own payload contract.
# ════════════════════════════════════════════════════════════════════════════

class TestTheV2216MacroWidget:
    """The ⚠️Avisos family's own curated macro read — the user's ask,
    delivered as a WIDGET (not a composite of the individual KPI cards,
    which render individually again)."""

    def test_the_widget_groups_the_twelve(self, tmp_path, monkeypatch):
        """The builder groups the payload's own kpi reads into the four
        family rows — TR · Meta Selic · Selic mercado 12m, then the
        IPCA · IGP-M · INPC families as their mês · 12m · ano rows.
        Every cell is the SAME read the individual card would carry
        (value, tooltip, delta, chip); a KPI the pass didn't answer
        still owns its cell (the honest "—")."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        homemod._WIDGET_KPIS[:] = [
            {"key": "tr", "label": "TR", "value": "0,1704",
             "tooltip": "a tooltip", "delta": {"text": "+0,0001",
                                               "dir": 1}},
            {"key": "meta_selic", "label": "Meta Selic", "value":
             "10,50"},
            {"key": "selic_mercado_12m", "label": "Selic mercado (12m)",
             "value": "10,12", "chip": {"text": "juros"}},
            {"key": "ipca_mes", "label": "IPCA (mês)", "value": "0,42"},
        ]
        card = homemod.HomeService._macro_widget_card()
        assert card["key"] == "macro"
        assert card["title"] == "📊 Indicadores macro"
        rows = card["rows"]
        assert len(rows) == 4
        assert [c["label"] for c in rows[0]] == ["TR", "Meta Selic",
                                                 "Selic mercado (12m)"]
        assert rows[0][0]["value"] == "0,1704"
        assert rows[0][0]["tooltip"] == "a tooltip"
        assert rows[0][0]["delta"]["dir"] == 1
        assert rows[0][2]["chip"] == {"text": "juros"}
        # the second row: IPCA (mês) answered, the 12m/ano honest "—"
        assert [c["label"] for c in rows[1]] == [
            "IPCA (mês)", "IPCA (12m)", "IPCA (ano)"]
        assert rows[1][0]["value"] == "0,42"
        assert rows[1][1]["value"] == "—"
        assert rows[1][2]["value"] == "—"
        # the IGP-M/INPC rows stand whole too (their honest gaps)
        assert len(rows[2]) == 3 and len(rows[3]) == 3
        assert all(c["value"] == "—" for c in rows[2])

    def test_the_widget_key_in_the_catalog_and_heights(self):
        import webui.services.home as homemod
        assert ("macro", "📊 Indicadores macro") in homemod._ALERT_CATALOG
        # the ⚠️ family order — the widget right after the price alerts
        assert [k for k, _t in homemod._ALERT_CATALOG][:3] == [
            "watch", "macro", "cash"]
        assert homemod._ALERT_KEY_HEIGHT.get("macro") == 3
        assert ("macro", "📊 Indicadores macro") in homemod._all_alert_keys()
        # the widget is an avisos key, NEVER a macro-family mutation:
        # the individual KPI family still seeds small × 1
        assert homemod._ROW_HEIGHT["macro"] == 1

    def test_the_widget_reads_the_same_pass(self, tmp_path, monkeypatch):
        """_compute unions the widget's twelve into the ONE _kpis call
        (the individual macro slice first — the user's own order — then
        the widget's keys the slice missed); the stash the builder
        reads is that same pass's output, never a second read."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(homemod, "_market_snapshot", _snap_fixture)
        monkeypatch.setattr(homemod, "_query_index",
                            lambda code: {"status": "error"})
        from webui.services.settings import settings_service
        assert settings_service().update({
            "home.kpis": ["usd_brl"],
        })["ok"]
        got: dict = {}

        def _fake_kpis(keys=None):
            got["keys"] = list(keys)
            return ([{"key": k, "label": k, "value": "1"} for k in keys],
                    None, None, None)

        svc = homemod.HomeService()
        svc._kpis = _fake_kpis
        out = svc._compute()
        assert got["keys"][0] == "usd_brl"
        assert got["keys"][1:] == [
            k for k in homemod._MACRO_WIDGET_KEYS if k != "usd_brl"]
        # the widget rides the alert family's payload with its rows
        macro_card = next((c for c in out["alert_cards"]
                           if c["key"] == "macro"), None)
        assert macro_card is not None
        assert len(macro_card["rows"]) == 4


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.2.1.16] THE ROADMAP PAIR — the ⚠️ Corte de dividendo rule (the DPA-cut
# flag on held tickers) + the 📡 Radar de resultados (the DFP pair's Δ reads).
# ═══════════════════════════════════════════════════════════════════════════════

class TestTheV2216DivCutCard:
    """⚠️ Corte de dividendo — the held payer whose LATEST income event
    landed ≥30% below the mean of the trailing 4 (the split-adjusted
    rate_adj basis: a desdobramento never fires a false cut)."""

    def _events(self, rates, start="2025-01-10", step_days=90,
                tkey="div"):
        """Five canonical income events (ASC event-date order — the
        order events_for owns), one per rate in `rates`. [v2.2.1.17]
        the ladder anchors at 2025 so EVERY event is in the past at
        any clock the suite runs under (F2's eligibility rule reads
        data_com against today)."""
        from datetime import date, timedelta
        base = date.fromisoformat(start)
        out = []
        for i, r in enumerate(rates):
            ex = (base + timedelta(days=step_days * i)).isoformat()
            out.append({"type_key": tkey, "rate": r, "rate_adj": r,
                       "ex_date": ex, "pay_date": ex,
                       "event_date": ex, "future": False,
                       "source": "b3"})
        return out

    def _card(self, homemod, monkeypatch, by_ticker):
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FixedEventsSvc(by_ticker))
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set(by_ticker)),
                            raising=False)
        return homemod.HomeService._div_cut_card()

    def test_a_cut_fires_with_the_right_numbers(self, tmp_path,
                                                monkeypatch):
        """[1.0, 1.0, 1.0, 1.0] then 0.5 — a 50% cut: the row fires
        with the latest DPA, the pct and the window size; the deeper
        cut sorts first (the severity order)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        # a non-income event must NEVER join the average (a
        # restituição is not a payment cut)
        rest = {"type_key": "rest", "rate": 10.0, "rate_adj": 10.0,
                "ex_date": "2026-01-05", "pay_date": "2026-01-05",
                "event_date": "2026-01-05", "future": False,
                "source": "b3"}
        card = self._card(homemod, monkeypatch, {
            # PETR4: 1.0 ×4 then 0.5 → 50% below the mean
            "PETR4": [rest] + self._events([1.0, 1.0, 1.0, 1.0, 0.5]),
            # VALE3: 2.0 ×4 then 0.8 → 60% below (the deeper cut)
            "VALE3": self._events([2.0, 2.0, 2.0, 2.0, 0.8])})
        assert card["key"] == "div_cut"
        assert card["title"] == "⚠️ Corte de dividendo"
        assert card["items"], "the 30% cut should fire"
        # the deeper cut first (the severity sort)
        assert [it["code"] for it in card["items"]] == ["VALE3", "PETR4"]
        vale, petr = card["items"]
        assert vale["flag"] == "🪓"
        assert vale["value_br"] == "R$ 0,8000"      # the latest DPA
        assert vale["due_br"] == "60% abaixo da média · 4 eventos"
        assert petr["value_br"] == "R$ 0,5000"
        assert petr["due_br"] == "50% abaixo da média · 4 eventos"

    def test_a_20pct_dip_does_not_fire(self, tmp_path, monkeypatch):
        """A 20% dip is noise, not a cut — the 30% threshold owns the
        rule (X = 30%, documented on _DIV_CUT_THRESHOLD)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = self._card(homemod, monkeypatch, {
            "PETR4": self._events([1.0, 1.0, 1.0, 1.0, 0.8])})
        assert card["items"] == []
        assert card["empty"] == ("Nenhum corte — os pagadores do book "
                                "mantêm o ritmo")
        # and a short history (< 1+4 income events) never reads
        card = self._card(homemod, monkeypatch, {
            "PETR4": self._events([1.0, 1.0, 1.0, 0.1])})
        assert card["items"] == []

    def test_a_split_never_fires_a_false_cut(self, tmp_path,
                                             monkeypatch):
        """The SPLIT-ADJUSTED basis is the contract: the RAW rate
        halves after a 2:1 split while rate_adj stays whole — the
        comparison rides rate_adj (the unification's current-share
        basis), so a desdobramento never acende the corte."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        # raw rates halve at the last event (the split), rate_adj is
        # whole across the whole chain
        evs = self._events([2.0, 2.0, 2.0, 2.0, 1.0])
        for e, raw in zip(evs, [2.0, 2.0, 2.0, 2.0, 1.0]):
            e["rate"] = raw
            e["rate_adj"] = 1.0            # the split-adjusted basis
        card = self._card(homemod, monkeypatch, {"PETR4": evs})
        assert card["items"] == []

    def test_a_broken_held_read_raises_the_honest_error(self, tmp_path,
                                                        monkeypatch):
        """The error contract the ⚠️ siblings own: a broken
        held-tickers read RAISES into the dispatcher's per-card net
        (the honest failed card), never a fake empty."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)

        def _boom():
            raise RuntimeError("book store broken")

        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(_boom), raising=False)
        import pytest
        with pytest.raises(RuntimeError):
            homemod.HomeService._div_cut_card()

    def test_the_catalog_entry_and_height_pin(self, tmp_path,
                                                monkeypatch):
        import webui.services.home as homemod
        assert ("div_cut", "⚠️ Corte de dividendo") \
            in homemod._ALERT_CATALOG
        # after div_stopped — the ⚠️ proventos family's own tail order
        keys = [k for k, _t in homemod._ALERT_CATALOG]
        assert keys.index("div_cut") == keys.index("div_stopped") + 1
        assert homemod._ALERT_KEY_HEIGHT.get("div_cut") == 2
        assert ("div_cut", "⚠️ Corte de dividendo") \
            in homemod._all_alert_keys()
        # the DISPATCH registration — _alert_cards' builders dict owns
        # the key (a missing registration would render the honest
        # error card, never this card's empty)
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FixedEventsSvc({}))
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set()), raising=False)
        cards = homemod.HomeService._alert_cards({"div_cut"})
        assert [c["key"] for c in cards] == ["div_cut"]
        assert cards[0]["items"] == []


class TestTheV2216RadarCard:
    """📡 Radar de resultados — each held ticker's latest annual DFP
    pair auto-compared (Δ receita % · Δ margem pp), flagged on a NEW
    period (~90 days) OR a big move (±15% / ±5pp). The financials
    read is the ONE seam _radar_financials — monkeypatched here."""

    def _card(self, homemod, monkeypatch, by_ticker):
        monkeypatch.setattr(
            homemod.HomeService, "_radar_financials",
            staticmethod(lambda tk: by_ticker.get(tk)), raising=False)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set(by_ticker)),
                            raising=False)
        return homemod.HomeService._radar_card()

    def _today(self):
        from webui.ports import brazil_now
        try:
            return brazil_now().date()
        except Exception:
            from datetime import date
            return date.today()

    def test_a_new_period_with_big_delta_fires(self, tmp_path,
                                               monkeypatch):
        """A fresh DFP (data_fim within the 90-day window) + a big
        receita move fires with the exact numbers — and the big-move-
        only branch (an OLD period, ±15% receita) fires too."""
        from datetime import timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        fim = (self._today() - timedelta(days=30)).isoformat()
        old = (self._today() - timedelta(days=400)).isoformat()
        card = self._card(homemod, monkeypatch, {
            # the new filing: receita 100→200 (+100%), margem 10%→15%
            # [v2.2.1.17] the seam's contract carries its status ("ok")
            "PETR4": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": fim,
                 "receita": 200.0, "lucro": 30.0},
                {"period": "2024", "data_fim_exerc": old,
                 "receita": 100.0, "lucro": 10.0}]},
            # the big-move-only branch: OLD period, receita +20%
            "VALE3": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": old,
                 "receita": 120.0, "lucro": 12.0},
                {"period": "2024", "data_fim_exerc": old,
                 "receita": 100.0, "lucro": 10.0}]},
            # no resolvable financials → simply doesn't row
            "UGPA3": None})
        assert card["key"] == "results"
        assert card["title"] == "📡 Radar de resultados"
        assert [it["code"] for it in card["items"]] == ["PETR4",
                                                        "VALE3"]
        petr, vale = card["items"]
        # the new period leads the sort (0 before 1)
        assert petr["flag"] == "📡"
        assert petr["new_period"] is True
        assert petr["value_br"] == "+100,0% receita"
        assert petr["due_br"] == "Δ margem +5,0pp · 2024→2025"
        # the big-move branch: new_period False, ±15% receita fires
        assert vale["new_period"] is False
        assert vale["value_br"] == "+20,0% receita"
        assert vale["due_br"] == "Δ margem +0,0pp · 2024→2025"

    def test_no_change_reads_the_honest_empty(self, tmp_path,
                                              monkeypatch):
        """A quiet pair (+2% receita, margem flat, periods long filed)
        never flags — the honest empty owns the card."""
        from datetime import timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        old = (self._today() - timedelta(days=400)).isoformat()
        card = self._card(homemod, monkeypatch, {
            "PETR4": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": old,
                 "receita": 102.0, "lucro": 10.2},
                {"period": "2024", "data_fim_exerc": old,
                 "receita": 100.0, "lucro": 10.0}]}})
        assert card["items"] == []
        assert card["empty"] == ("Nenhuma demonstração nova no radar — "
                                 "os resultados do book seguem sem "
                                 "surpresa")

    def test_the_catalog_entry_and_height_pin(self, tmp_path,
                                              monkeypatch):
        import webui.services.home as homemod
        assert ("results", "📡 Radar de resultados") \
            in homemod._ALERT_CATALOG
        keys = [k for k, _t in homemod._ALERT_CATALOG]
        assert keys.index("results") == keys.index("div_cut") + 1
        assert homemod._ALERT_KEY_HEIGHT.get("results") == 2
        assert ("results", "📡 Radar de resultados") \
            in homemod._all_alert_keys()
        # the DISPATCH registration — _alert_cards' builders dict owns
        # the key
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set()), raising=False)
        cards = homemod.HomeService._alert_cards({"results"})
        assert [c["key"] for c in cards] == ["results"]
        assert cards[0]["items"] == []


# ═════════════════════════════════════════════════════════════════════════════
# [v2.2.1.17] THE REVIEW ROUND — F2 (the DPA-cut eligibility rule) +
# F3 (the radar's three honest states).
# ═════════════════════════════════════════════════════════════════════════════

class TestTheV2217DivCutEligibility:
    """F2 — the cut reads COMPLETED ENTITLEMENTS: an announced event
    whose data-com is still in the FUTURE is not a payment and never
    becomes the "latest" event of the 30% window."""

    def _events(self, rates, start="2025-01-10", step_days=90):
        from datetime import date, timedelta
        base = date.fromisoformat(start)
        out = []
        for i, r in enumerate(rates):
            ex = (base + timedelta(days=step_days * i)).isoformat()
            out.append({"type_key": "div", "rate": r, "rate_adj": r,
                       "data_com": ex, "ex_date": ex, "pay_date": ex,
                       "event_date": ex, "future": False,
                       "source": "b3"})
        return out

    def _card(self, homemod, monkeypatch, by_ticker):
        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FixedEventsSvc(by_ticker))
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set(by_ticker)),
                            raising=False)
        return homemod.HomeService._div_cut_card()

    def test_future_announcement_never_fires_the_cut(self, tmp_path,
                                                     monkeypatch):
        """Four historical 1.0 payments + a fifth LOW-rate event whose
        data-com is still in the FUTURE (the announced cut): the card
        keeps its honest empty — the cut reads completed entitlements,
        never the payer's announcement."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        hist = self._events([1.0, 1.0, 1.0, 1.0])
        # the announced low payment: data-com a month from TODAY
        fut = (date.today() + timedelta(days=30)).isoformat()
        announced = {"type_key": "div", "rate": 0.4, "rate_adj": 0.4,
                     "data_com": fut, "ex_date": fut, "pay_date": fut,
                     "event_date": fut, "future": True,
                     "source": "b3"}
        card = self._card(homemod, monkeypatch, {
            "PETR4": hist + [announced]})
        assert card["items"] == []
        # the same low rate with a PAST data-com (the holder already
        # owns it) DOES fire — the eligibility rule doesn't over-reach
        ent_past = (date.today() - timedelta(days=120)).isoformat()
        pay_next = (date.today() + timedelta(days=30)).isoformat()
        past = dict(announced, data_com=ent_past, ex_date=ent_past,
                    event_date=ent_past, pay_date=pay_next,
                    future=True)
        card = self._card(homemod, monkeypatch, {
            "PETR4": hist + [past]})
        assert [it["code"] for it in card["items"]] == ["PETR4"]
        assert card["items"][0]["due_br"] == \
            "60% abaixo da média · 4 eventos"

    def test_a_future_high_rate_event_never_masks_a_cut(self, tmp_path,
                                                        monkeypatch):
        """The mirror case: a REAL historical cut (1.0 ×4 → 0.4) with a
        HIGH-rate future announcement after it — the future event must
        not become the latest and hide the cut that already happened."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        hist = self._events([1.0, 1.0, 1.0, 1.0, 0.4])
        fut = (date.today() + timedelta(days=60)).isoformat()
        announced = {"type_key": "div", "rate": 5.0, "rate_adj": 5.0,
                     "data_com": fut, "ex_date": fut, "pay_date": fut,
                     "event_date": fut, "future": True,
                     "source": "b3"}
        card = self._card(homemod, monkeypatch, {
            "PETR4": hist + [announced]})
        assert [it["code"] for it in card["items"]] == ["PETR4"]
        assert card["items"][0]["value_br"] == "R$ 0,4000"


class TestTheV2217RadarOutageStates:
    """F3 — the radar's seam answers THREE states: None (legit miss),
    {"status": "error"} (the source failed for that ticker) and the
    ok payload; a FULL outage raises the honest error card, a partial
    one carries the degraded caveat."""

    def _card(self, homemod, monkeypatch, by_ticker):
        monkeypatch.setattr(
            homemod.HomeService, "_radar_financials",
            staticmethod(lambda tk: by_ticker.get(tk)), raising=False)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: set(by_ticker)),
                            raising=False)
        return homemod.HomeService._radar_card()

    def test_full_dfp_outage_raises_the_honest_error(self, tmp_path,
                                                     monkeypatch):
        """Every held ticker's financials read errored (the DFP DB is
        down) — the card RAISES into the dispatcher's per-card net
        (the honest failed card), never its normal empty message
        disguised as a quiet period."""
        import pytest
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        with pytest.raises(RuntimeError, match="DFP"):
            self._card(homemod, monkeypatch, {
                "PETR4": {"status": "error"},
                "VALE3": {"status": "error"}})

    def test_partial_outage_keeps_the_rows_and_flags_the_caveat(
            self, tmp_path, monkeypatch):
        """One ticker answered, one errored: the row stands, the
        tooltip carries the degraded caveat (the reader knows one
        paper read failed), no raise."""
        from tests.webui.conftest import _isolated_settings
        from webui.ports import brazil_now
        from datetime import timedelta
        try:
            today = brazil_now().date()
        except Exception:
            from datetime import date
            today = date.today()
        homemod = _isolated_settings(tmp_path, monkeypatch)
        fim = (today - timedelta(days=30)).isoformat()
        old = (today - timedelta(days=400)).isoformat()
        card = self._card(homemod, monkeypatch, {
            "PETR4": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": fim,
                 "receita": 200.0, "lucro": 30.0},
                {"period": "2024", "data_fim_exerc": old,
                 "receita": 100.0, "lucro": 10.0}]},
            "VALE3": {"status": "error"}})
        assert [it["code"] for it in card["items"]] == ["PETR4"]
        assert card["degraded"] == 1
        assert "1 papel(is) sem leitura DFP" in card["tooltip"]

    def test_legit_misses_keep_the_quiet_empty(self, tmp_path,
                                               monkeypatch):
        """No CNPJ / no DFP company / short history — the honest quiet
        empty, no raise, no caveat (nothing failed; nothing rows)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        card = self._card(homemod, monkeypatch, {
            "PETR4": None, "VALE3": None})
        assert card["items"] == []
        assert "degraded" not in card
        assert card["empty"].startswith("Nenhuma demonstração nova")


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.2.1.18] THE REVIEW ROUND (openai MED 2 — the radar's metric parse)
# ═══════════════════════════════════════════════════════════════════════════════

class TestV2218RadarMetricParse:
    """openai MED 2 on .17: a malformed DFP metric ("N/A") raised
    ValueError out of float() and took down the WHOLE radar (one
    corrupt issuer killed every other ticker's row); float("nan")
    passed the old truthiness gate and rode into the margin math. The
    parse is per-ticker-degrading now — the seam answers its own None
    for a malformed metric, never an exception."""

    def _seam(self, homemod, monkeypatch, periods):
        """_radar_financials with the DFP reader monkeypatched to the
        given periods payload (the annual summary's own shape)."""
        def _reader(cnpj, periods=2, consolidado=1):
            return {"status": "ok", "periods": periods}
        # rebind: the payload rides a closure (the kwarg shadows the
        # outer name inside a plain lambda)
        def _make(pl):
            def _r(cnpj, periods=2, consolidado=1):
                return {"status": "ok", "periods": pl}
            return _r
        monkeypatch.setattr(
            "skills.cvm.financials.fetchers._build_annual_summary",
            _make(periods), raising=False)
        monkeypatch.setattr(
            "data_sources._cache.resolve_cnpj",
            lambda tk: "12345678000195", raising=False)
        return homemod.HomeService._radar_financials

    def test_malformed_na_metric_degrades_to_the_ticker_miss(self, tmp_path,
                                                             monkeypatch):
        """A 'N/A' string never escapes as ValueError — the ticker is
        a miss (None), the card survives (other tickers still row)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        seam = self._seam(homemod, monkeypatch, [
            {"period": "2025", "data_fim_exerc": "2025-12-31",
             "metrics": {"receita_liquida": "N/A",
                         "lucro_liquido": "100.0"}},
            {"period": "2024", "data_fim_exerc": "2024-12-31",
             "metrics": {"receita_liquida": "90.0",
                         "lucro_liquido": "9.0"}}])
        assert seam("PETR4") is None

    def test_nan_metric_degrades_to_the_ticker_miss(self, tmp_path,
                                                    monkeypatch):
        """float('nan') passes the old ``not float(rec)`` gate (NaN is
        truthy) — the finite gate rejects it as the ticker's own miss."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        seam = self._seam(homemod, monkeypatch, [
            {"period": "2025", "data_fim_exerc": "2025-12-31",
             "metrics": {"receita_liquida": "nan",
                         "lucro_liquido": "100.0"}},
            {"period": "2024", "data_fim_exerc": "2024-12-31",
             "metrics": {"receita_liquida": "90.0",
                         "lucro_liquido": "9.0"}}])
        assert seam("PETR4") is None

    def test_the_card_survives_one_corrupt_issuer(self, tmp_path,
                                                  monkeypatch):
        """The per-ticker degradation contract: a corrupt metric on one
        held ticker never takes the card down — the valid ticker still
        rows, no nan reaches the output."""
        from tests.webui.conftest import _isolated_settings
        from datetime import timedelta
        from webui.ports import brazil_now
        try:
            today = brazil_now().date()
        except Exception:
            from datetime import date
            today = date.today()
        homemod = _isolated_settings(tmp_path, monkeypatch)
        fim = (today - timedelta(days=30)).isoformat()
        old = (today - timedelta(days=400)).isoformat()
        by = {
            # the corrupt issuer: the reader itself answered garbage
            "GARB4": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": fim,
                 "metrics": {"receita_liquida": "N/A",
                             "lucro_liquido": "10.0"}},
                {"period": "2024", "data_fim_exerc": old,
                 "metrics": {"receita_liquida": "90.0",
                             "lucro_liquido": "9.0"}}]},
            # the healthy one rides the same seam (status ok, metrics)
            "PETR4": {"status": "ok", "periods": [
                {"period": "2025", "data_fim_exerc": fim,
                 "receita": 200.0, "lucro": 30.0},
                {"period": "2024", "data_fim_exerc": old,
                 "receita": 100.0, "lucro": 10.0}]},
        }

        # GARB4's seam call degrades to None (the parse); PETR4's rows
        monkeypatch.setattr(
            "skills.cvm.financials.fetchers._build_annual_summary",
            lambda cnpj, periods=2, consolidado=1: {
                "status": "ok", "periods": by["GARB4"]["periods"]},
            raising=False)
        monkeypatch.setattr(
            "data_sources._cache.resolve_cnpj",
            lambda tk: "12345678000195", raising=False)
        assert homemod.HomeService._radar_financials("GARB4") is None

        # the card-level seam: GARB4 already degraded to None (the
        # parse gate above), PETR4 rows its own payload
        by_card = {"GARB4": None, "PETR4": by["PETR4"]}
        monkeypatch.setattr(
            homemod.HomeService, "_radar_financials",
            staticmethod(lambda tk: by_card.get(tk)), raising=False)
        monkeypatch.setattr(
            homemod.HomeService, "_held_tickers",
            staticmethod(lambda: {"GARB4", "PETR4"}), raising=False)
        card = homemod.HomeService._radar_card()
        # the corrupt issuer is a MISS, never a raise; the healthy
        # ticker's row stands
        assert [it["code"] for it in card["items"]] == ["PETR4"]
        assert "degraded" not in card


class TestV2222InsiderClusterCardBothSides:
    """[v2.2.2.2] the RENAMED card's new contract: vendas fire too,
    the display is CHRONOLOGICAL (week asc — not the old -count
    order), and both sides' rows carry the per-item insiders link.
    [v2.2.2.3] U3 — the timeline reads NEWEST-FIRST now (week desc —
    the user's ask); the same structure, the reverse read."""

    def test_venda_cluster_fires_and_orders_newest_first(
            self, tmp_path, monkeypatch):
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        import webui.services.home as _h
        monkeypatch.setattr(
            _h, "HomeService", type(
                "HS", (homemod.HomeService,), {
                    "_held_tickers": staticmethod(lambda: {"PETR4"})}))
        from datetime import datetime as _dt
        _frozen = _dt.fromisoformat("2026-12-08T16:30:00")
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: _frozen, raising=True)
        _today = date(2026, 12, 8)
        last_mon = _today - timedelta(days=_today.weekday() + 7)
        prev_mon = last_mon - timedelta(days=7)

        def _rows(week0, n, side):
            return [
                {"Data_Movimentacao": (week0 + timedelta(days=i % 4)
                                       ).isoformat(),
                 "Tipo_Movimentacao": side, "Volume": 10.0}
                for i in range(n)]

        # compras: one cluster LAST week; vendas: one cluster LAST week
        # + a BIGGER one the week BEFORE — newest-first order puts the
        # LAST week's rows FIRST (week desc; the old card's -count
        # order would have won the 4-record venda week the lead).
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": _rows(last_mon, 3, "Compra à vista")})
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": _rows(prev_mon, 4, "Venda")
                + _rows(last_mon, 3, "Venda à vista")})
        card = _h.HomeService._insider_cluster_card()
        assert card["title"] == "🏢 Registro de cluster (insiders)"
        items = card["items"]
        assert len(items) == 3
        # NEWEST-FIRST: the LAST week's rows ride FIRST (week desc),
        # the older venda week (prev_mon) LAST; inside the SAME week
        # the tie-break is side ASCENDING ("compra" < "venda" —
        # [v2.2.2.4] F5: the old reverse=True flipped the whole tuple,
        # the same-week sides read venda-then-compra; the two-pass
        # stable sort owns the contract now).
        assert items[0]["type_label"] == "compra"  # last week
        assert items[1]["type_label"] == "venda"   # last week
        assert items[2]["type_label"] == "venda"   # prev week (4 recs)
        assert items[0]["href"] == "/webui/company/PETR4/insiders"
        assert items[0]["ticker"] == "PETR4"
        # the sort key is the ISO week first (the honest timeline
        # contract — the old card's key was -count, the user's report;
        # [v2.2.2.3] the read is week DESC)
        assert items[2]["sort"][0] < items[0]["sort"][0]
        assert items[0]["sort"][0] == items[1]["sort"][0]
        assert items[0]["sort"][2] < items[1]["sort"][2]  # compra < venda


# ═══ [v2.2.2.4] THE DATE-SEMANTICS ROUND (F1/F2) — the Data ex column ═══
# reads the TRUE data-ex (data_ex — the canonical model's field), never
# the com anchor the ex_date alias carried; the DDM record_date
# substitute is gone (record_date IS the com); the ordering rides the
# true data-ex with the com as the unresolved fallback.

class TestTheV2224DateSemanticsRound:

    def test_the_mine_rows_ex_br_reads_the_true_data_ex(
            self, tmp_path, monkeypatch):
        """F1 — the 📅 card's rows read events_for: the Data ex column
        shows the event's data_ex (the engine's resolved next session /
        the DDM's own ex-date), "—" when unresolved — never the com
        anchor the ex_date alias carries. The ordering rides the
        data-ex (com as the unresolved fallback, pay last)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)

        class _FakeSvc:
            def events_for(self, tk, offline=False):
                # two events: one RESOLVED data-ex, one unresolved (no
                # calendar answer yet) — both future coms
                return [
                    {"rate": 1.0, "ex_date": "2099-01-04",
                     "data_ex": "2099-01-05", "pay_date": "2099-02-01",
                     "type_key": "div"},
                    {"rate": 0.5, "ex_date": "2099-03-04",
                     "data_ex": None, "pay_date": "2099-04-01",
                     "type_key": "jcp"},
                ]

        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FakeSvc())
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}), raising=False)
        card = homemod.HomeService._prov_alert_card()
        mine = [t for t in card["tabs"] if t["key"] == "mine"][0]
        by_type = {i["type_key"]: i for i in mine["items"]}
        # the resolved event: the column reads the DATA-EX; the due
        # cell reads the DATE ALONE (the [v2.2.2.4-fix1] user's ask:
        # "the data doesnt need to have text paga, just the date" —
        # the payment date plainly, the com/ex as the no-pay fallback)
        assert by_type["div"]["ex_br"] == "05/01/2099"
        assert by_type["div"]["due_br"] == "01/02/2099"
        # the unresolved event: the honest "—" (never its com wearing
        # the ex costume); the due reads its own payment date alone
        assert by_type["jcp"]["ex_br"] == "—"
        assert by_type["jcp"]["due_br"] == "01/04/2099"
        # the ORDER rides the true data-ex: the resolved event (data-ex
        # 05/01) leads the unresolved one (com fallback 04/03)
        assert mine["items"][0]["type_key"] == "div"
        assert mine["items"][1]["type_key"] == "jcp"

    def test_the_todos_b3_rows_resolve_through_the_one_resolver(
            self, tmp_path, monkeypatch):
        """F1 — the TODOS tab's inline B3 rows resolve their data-ex
        through the engine's ONE resolver (the canonical model's own
        _resolve_data_ex — home.py imports it; no forked arithmetic)."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)

        resolved: list[str] = []

        def _fake_resolve(data_com):
            resolved.append(data_com)
            return "2099-01-05" if data_com == "2099-01-04" else None

        monkeypatch.setattr(homemod, "_resolve_data_ex", _fake_resolve)
        # a B3 agenda row whose com is future — the resolver answers
        import data_sources.b3.dividends.catalog as b3cat
        import sqlite3

        db = tmp_path / "b3-dividends.db"
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        conn.execute("""CREATE TABLE cash_dividends (
            ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
            last_date_prior TEXT, rate REAL, related_to TEXT,
            payment_date TEXT, remarks TEXT)""")
        conn.execute(
            "INSERT INTO cash_dividends VALUES "
            "('PETR4','DIVIDENDO','BRPETRACNPR6','2099-01-02',"
            "'2099-01-04',1.0,'','2099-02-01','')")
        conn.commit()
        conn.close()
        def _b3conn(read_only=True):
            c = sqlite3.connect(db)
            c.row_factory = sqlite3.Row
            return c

        monkeypatch.setattr(b3cat, "connect", _b3conn)

        # the DDM twin absent (the optional source) — a FileNotFoundError
        import data_sources.ddm.dividends.catalog as ddmcat
        monkeypatch.setattr(
            ddmcat, "connect",
            lambda read_only=True: (_ for _ in ()).throw(
                FileNotFoundError("no ddm db")))

        card = homemod.HomeService._prov_alert_card()
        todos = [t for t in card["tabs"] if t["key"] == "all"][0]
        assert resolved == ["2099-01-04"]     # the ONE resolver answered
        row = todos["items"][0]
        assert row["ex_br"] == "05/01/2099"  # the resolved data-ex
        # the due cell reads the payment date ALONE ([v2.2.2.4-fix1]
        # the user's ask — the "com dd/mm" prefix is gone)
        assert row["due_br"] == "01/02/2099"

    def test_the_ddm_record_date_never_wears_the_ex_costume(
            self, tmp_path, monkeypatch):
        """F2 — the DDM agenda twin: a row with a record_date (the
        data-COM) but NO ex_date reads the honest "—" on the Data ex
        column — record_date never substitutes for the ex-date again;
        the row stays listed (the com anchor + the payment both
        future), the due read rides the com."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(homemod, "_resolve_data_ex",
                            lambda com: "2099-02-10")
        import sqlite3

        db = tmp_path / "b3-dividends.db"
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        conn.execute("""CREATE TABLE cash_dividends (
            ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
            last_date_prior TEXT, rate REAL, related_to TEXT,
            payment_date TEXT, remarks TEXT)""")
        conn.commit()
        conn.close()
        import data_sources.b3.dividends.catalog as b3cat

        def _b3conn2(read_only=True):
            c = sqlite3.connect(db)
            c.row_factory = sqlite3.Row
            return c

        monkeypatch.setattr(b3cat, "connect", _b3conn2)

        # the DDM agenda: a row with record_date + payment, NO ex_date
        ddb = tmp_path / "ddm-dividends.db"
        dconn = sqlite3.connect(ddb)
        dconn.execute("""CREATE TABLE dividends (
            ticker TEXT NOT NULL, tipo TEXT, value REAL,
            record_date TEXT, ex_date TEXT, payment_date TEXT,
            synced_at TEXT,
            PRIMARY KEY (ticker, record_date, tipo))""")
        dconn.execute(
            "INSERT INTO dividends VALUES "
            "('VALE3','Dividendo',0.90,'2099-02-09',NULL,"
            "'2099-03-01','2099-01-01')")
        # and a twin WITH its own ex_date (the true data-ex surfaces)
        dconn.execute(
            "INSERT INTO dividends VALUES "
            "('PETR4','Dividendo',1.10,'2099-02-11','2099-02-12',"
            "'2099-03-02','2099-01-01')")
        dconn.commit()
        dconn.close()
        import data_sources.ddm.dividends.catalog as ddmcat

        def _ddmconn(read_only=True):
            c = sqlite3.connect(ddb)
            c.row_factory = sqlite3.Row
            return c

        monkeypatch.setattr(ddmcat, "connect", _ddmconn)

        card = homemod.HomeService._prov_alert_card()
        todos = [t for t in card["tabs"] if t["key"] == "all"][0]
        rows = {i["ticker"]: i for i in todos["items"]}
        # record_date-only: the honest "—" (never the com in the
        # column); the due cell reads the payment date ALONE
        assert rows["VALE3"]["ex_br"] == "—"
        assert rows["VALE3"]["due_br"] == "01/03/2099"
        # the ex_date-carrying twin: the agenda's OWN ex-date surfaces;
        # the due reads the payment date alone
        assert rows["PETR4"]["ex_br"] == "12/02/2099"
        assert rows["PETR4"]["due_br"] == "02/03/2099"

    def test_the_cluster_card_same_week_reads_tickers_a_to_z(
            self, tmp_path, monkeypatch):
        """F5 — the same-week tie-break reads ticker A→Z (the old
        reverse=True flipped the whole tuple: Z→A within the week)."""
        from tests.webui.conftest import _isolated_settings
        from datetime import date, timedelta
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod.HomeService, "_held_tickers",
            staticmethod(lambda: {"PETR4", "VALE3"}), raising=False)
        _today = date(2026, 12, 8)
        last_mon = _today - timedelta(days=_today.weekday())
        from datetime import datetime as _dt
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: _dt.fromisoformat("2026-12-08T16:30:00"),
                            raising=True)

        def _rows(side):
            return [{"Data_Movimentacao": last_mon.isoformat(),
                     "Tipo_Movimentacao": side, "Volume": 10.0}
                    for _ in range(3)]

        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": _rows("Compra à vista")})
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": []})
        card = homemod.HomeService._insider_cluster_card()
        same_week = [i for i in card["items"]
                     if i["sort"][0] == last_mon.isoformat()]
        assert [i["ticker"] for i in same_week] == ["PETR4", "VALE3"]


# ═══ [v2.2.2.4-fix1] THE USER'S ROUND — digest groups · the 💰 data-ex
# order · the compact week · the watch/manage payloads ═════════════════

class TestTheV2224Fix1Round:
    """The user's fix1 asks, each pinned at the payload level."""

    def test_digest_carries_the_three_new_groups(
            self, tmp_path, monkeypatch):
        """🕰️ O que mudou + the three asks: 🏢 Registro de cluster (new
        clusters on the carteiras' companies) · 💰 Últimos proventos
        (the payments group RENAMED, dia de pagamento) · 📅 Próximos
        proventos (dia data ex — the item's own date is the TRUE
        data-ex, "—" when unresolved)."""
        from datetime import date, datetime, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _today = date(2026, 12, 8)
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: datetime.fromisoformat(
                                "2026-12-08T16:30:00"),
                            raising=True)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}), raising=False)

        class _FakeSvc:
            def events_for(self, tk, offline=False):
                # a payment INSIDE the window (ex already past) + an
                # upcoming event with a resolved data-ex + one without
                return [
                    {"rate": 1.0, "approved_on": "2026-12-05",
                     "ex_date": "2026-11-20", "data_ex": "2026-11-21",
                     "pay_date": "2026-12-05", "type_key": "div"},
                    {"rate": 2.0, "approved_on": "2026-12-05",
                     "ex_date": "2027-01-04", "data_ex": "2027-01-05",
                     "pay_date": "2027-02-01", "type_key": "div"},
                    {"rate": 3.0, "approved_on": "2026-12-05",
                     "ex_date": "2027-03-04", "data_ex": None,
                     "pay_date": "2027-04-01", "type_key": "jcp"},
                ]

        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FakeSvc())
        # three compra records since the stamp (one cluster)
        wk = (_today - timedelta(days=_today.weekday())).isoformat()
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": [
                    {"Data_Movimentacao": wk, "Volume": 10.0}
                    for _ in range(3)]})
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company, "movements": []})
        from webui.services.settings import settings_service
        settings_service().update(
            {"painel.last_visit": "2026-12-01T00:00"})

        d = homemod.HomeService._digest(None)
        titles = [g["title"] for g in d["groups"]]
        assert "Registro de cluster" in titles
        assert "Últimos proventos" in titles
        assert "Próximos proventos" in titles
        # the payments group's own note (the user's "dia pagamento")
        pay = next(g for g in d["groups"]
                   if g["title"] == "Últimos proventos")
        assert pay["note"] == "dia de pagamento"
        assert pay["items"][0]["due_br"] == "05/12/2026"
        # the cluster group: the held ticker's 3 registros, the week
        clu = next(g for g in d["groups"]
                   if g["title"] == "Registro de cluster")
        assert clu["items"][0]["code"] == "PETR4"
        # [v2.2.2.5] the item names the SIDE (the review's P2: a
        # compra and a venda cluster in the same week read as
        # indistinguishable "N registros" twins before)
        assert clu["items"][0]["value_br"] == "3 compras"
        assert "semana de" in clu["items"][0]["due_br"]
        # [v2.2.2.5] the unresolved data-ex rides AFTER the resolved
        # ones (the review's P2: the com fallback used to interleave
        # AHEAD of a later resolved ex)
        upc = next(g for g in d["groups"]
                   if g["title"] == "Próximos proventos")
        assert upc["note"] == "dia data ex"
        dues = [i["due_br"] for i in upc["items"]]
        assert "05/01/2027" in dues and "—" in dues
        # [v2.2.2.5] the unresolved data-ex rides AFTER the resolved
        # ones (the review's P2: the com fallback used to interleave
        # AHEAD of a later resolved ex)
        assert dues.index("05/01/2027") < dues.index("—")

    def test_digest_partial_cluster_group_discloses_when_empty(
            self, tmp_path, monkeypatch):
        """[v2.2.2.6] the review's P2 (openai): the partial note rode
        INSIDE `if clu[:5]` — a VLMO walk where every held ticker
        missed (not_synced/raised) appended NO 🏢 group at all, and
        the accumulated partial status never reached the user (a fully
        unavailable digest read like a silent "nothing happened"). The
        group rides whenever clusters exist OR the walk missed
        anything — empty items, the partial note on the group's line."""
        from datetime import date, datetime
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _today = date(2026, 12, 8)
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: datetime.fromisoformat(
                                "2026-12-08T16:30:00"),
                            raising=True)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}), raising=False)
        # every read misses: purchases raises, sales answers
        # not_synced — NEITHER cluster can exist, the walk is partial
        def _boom(company, since_iso, **kw):
            raise RuntimeError("db locked")

        def _ns(company, since_iso, **kw):
            return {"status": "not_synced"}

        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window", _boom)
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window", _ns)
        from webui.services.settings import settings_service
        settings_service().update(
            {"painel.last_visit": "2026-12-01T00:00"})

        d = homemod.HomeService._digest(None)
        clu = next(g for g in d["groups"]
                   if g["title"] == "Registro de cluster")
        # the group EXISTS with NO items — the partial note owns the line
        assert clu["items"] == []
        assert "nenhum cluster na janela" in clu["note"]
        assert "leitura parcial" in clu["note"]
        assert "PETR4" in clu["note"]

    def test_prov_last_orders_by_data_ex_newest_first(
            self, tmp_path, monkeypatch):
        """💰 Últimos proventos — the user's ask: "sorting by data ex
        isnt working properly, i want newest first": the order rides
        the DATA-EX descending (the credit date was the old, wrong
        key), the due cell reads the DATE ALONE (no "pago"/"com")."""
        from datetime import date, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _today = date(2026, 12, 8)
        d15 = (_today - timedelta(days=15)).isoformat()
        d5 = (_today - timedelta(days=5)).isoformat()

        class _FakeSvc:
            def events_for(self, tk, offline=False):
                # two paid credits: the OLDER credit has the NEWER
                # data-ex — the data-ex order must NOT follow the
                # credit order (the old bug class)
                return [
                    {"rate": 1.0, "ex_date": d5, "data_ex": None,
                     "pay_date": d5, "type_key": "div"},
                    {"rate": 2.0, "ex_date": d15,
                     "data_ex": (_today - timedelta(days=2)).isoformat(),
                     "pay_date": d15, "type_key": "div"},
                ]

        monkeypatch.setattr(homemod, "_proventos_service",
                            lambda: _FakeSvc())
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}), raising=False)
        card = homemod.HomeService._prov_last_card()
        assert card["cols"] == ["Ticker", "Tipo", "DPA", "Data ex",
                                "Data pag."]
        assert "por data ex" in card["subtitle"]
        mine = [t for t in card["tabs"] if t["key"] == "mine"][0]
        items = mine["items"]
        # the newest data-ex leads (the row whose ex = today−2);
        # the data-ex-less twin (credit fallback) rides last
        assert [i["ex_br"] for i in items] == ["06/12/2026", "—"]
        assert items[0]["due_br"] == "23/11/2026"
        assert items[1]["due_br"] == "03/12/2026"
        # the due cells carry NO pago/com prefix — the date alone
        assert all("pago" not in i["due_br"] and "com " not in i["due_br"]
                   for i in items)

    def test_the_cluster_card_week_is_compact(
            self, tmp_path, monkeypatch):
        """The 🏢 cluster card's fit ask: the Semana cell reads the
        compact dd/mm (the 90-day window carries no year ambiguity)
        while the row's own due_br tooltip keeps the full date."""
        from datetime import date, datetime, timedelta
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        _today = date(2026, 12, 8)
        last_mon = _today - timedelta(days=_today.weekday())
        monkeypatch.setattr("webui.ports.brazil_now",
                            lambda: datetime.fromisoformat(
                                "2026-12-08T16:30:00"), raising=True)
        monkeypatch.setattr(homemod.HomeService, "_held_tickers",
                            staticmethod(lambda: {"PETR4"}), raising=False)
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company,
                "movements": [
                    {"Data_Movimentacao": last_mon.isoformat(),
                     "Tipo_Movimentacao": "Compra à vista", "Volume": 1.0}
                    for _ in range(3)]})
        monkeypatch.setattr(
            "data_sources.cvm.vlmo.query_engine.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "company": company, "movements": []})
        card = homemod.HomeService._insider_cluster_card()
        row = card["items"][0]
        # [v2.2.2.5] the compact week carries the YEAR back (the
        # user's ask: dd/mm/aa — the digest reads dates that can span
        # years) + the numeric vol rides the payload (the zero-volume
        # rule: R$ 0,00 wears no side color)
        # [v2.2.2.6] the field rides the ONE vocabulary the carteira
        # table owns — week_c (dd/mm/aa display, the tooltip's full
        # date in due_br): the same names mean the same things on both
        # surfaces (the review's cross-surface smell)
        assert row["week_c"] == "07/12/26"
        assert "week_br" not in row
        assert row["vol"] == 3.0
        # the full week date survives in the row's own due tooltip
        assert row["due_br"] == "semana de 07/12/2026"
