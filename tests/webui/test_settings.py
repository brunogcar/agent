"""tests/webui/test_settings.py — the settings layer (the ⚙️ box + the
settings page).

The schema that drives the Painel's manage box and the settings page's
forms:

  1. THE SCHEMA — the Painel's list settings (home.ticker_kpis /
     home.cards / home.kpis) with the defaults the page opens on, and
     the sync.auto_on_startup default ([v1.28.6 fix 1] ON — ITR/DFP/
         FRE/IPE stay fresh without touching the button).
  2. THE COERCION — the list type accepts the ⚙️ box's real list OR the
     settings page's comma/space string; dedupes, caps at 40, keeps
     order.

Run:  python -m pytest tests/webui/test_settings.py -v
"""
from __future__ import annotations


# ── 1. The schema ────────────────────────────────────────────────────────────

def test_schema_carries_the_painel_settings():
    from webui.services.settings import SCHEMA
    by_key = {s["key"]: s for s in SCHEMA}
    assert by_key["home.ticker_kpis"]["default"] == ["BOVA11", "SMAL11", "IVVB11"]
    assert by_key["home.cards"]["default"] == [
        "ibov", "smll",
        "negocios", "negocios_etf", "negocios_fii", "negocios_bdr",
        "volumes", "volumes_etf", "volumes_fii", "volumes_bdr",
        "altas", "altas_etf", "altas_fii", "altas_bdr",
        "baixas", "baixas_etf", "baixas_fii", "baixas_bdr"]
    assert by_key["home.ticker_kpis"]["type"] == "list"
    assert by_key["home.cards"]["type"] == "list"
    # [v1.28.3] home.kpis — the macro row, default = the v1.21 seven…
    # [v2.0.18] …closed by the LIVE indices/crypto block (the user's
    # ask — IBOV, S&P 500, NASDAQ, Bitcoin, Ethereum on the row).
    assert by_key["home.kpis"]["type"] == "list"
    # [v2.0.19] …and by the commodities/FX block (Ouro, Prata, Brent,
    # DXY — the user's ask; NDX stays catalog-only).
    assert by_key["home.kpis"]["default"] == [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
        "usd_brl", "ibov", "sp500", "nasdaq", "btc", "eth",
        "gold", "silver", "brent", "dxy"]
    # [v2.0.18] home.watch_columns — the ⭐ column manager
    assert by_key["home.watch_columns"]["type"] == "list"
    assert by_key["home.watch_columns"]["default"][:6] == [
        "ticker", "name", "sector", "price", "prev_close", "open"]


def test_startup_sync_default_on():
    """sync.auto_on_startup now ships ON — ITR/DFP/FRE/IPE stay fresh
    without touching the button (the user's 'ITR não sincroniza ao
    iniciar' round)."""
    from webui.services.settings import SCHEMA
    entry = next(s for s in SCHEMA if s["key"] == "sync.auto_on_startup")
    assert entry["default"] is True


# ── 2. The list coercion ─────────────────────────────────────────────────────

def test_list_settings_coerce_strings_lists_and_caps(tmp_path, monkeypatch):
    """The list type accepts the ⚙️ box's real list OR the settings page's
    comma/space string; dedupes, caps at 40, keeps order."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import settings_service
    res = settings_service().update({"home.ticker_kpis": "BOVA11, SMAL11 PETR4"})
    assert res["ok"], res.get("errors")
    assert res["values"]["home.ticker_kpis"] == ["BOVA11", "SMAL11", "PETR4"]
    # dedup on a real list
    res = settings_service().update({"home.cards": ["baixas", "baixas", "altas"]})
    assert res["values"]["home.cards"] == ["baixas", "altas"]
    # the 40-item cap
    res = settings_service().update({"home.ticker_kpis":
                                     [f"T{i:03d}4" for i in range(45)]})
    assert not res["ok"]
    assert "40" in res["errors"]["home.ticker_kpis"]


# ── 3. The default evolution ─────────────────────────────────────────────────

def test_old_default_upgrades_to_the_new_one(tmp_path, monkeypatch):
    """[v1.28.10] A stored value EQUAL to a previous release's default
    upgrades to the CURRENT default on read (the home.cards 8-key list
    every pre-1.28.10 save carries — the ten new instrument twins
    appear, the way the BDR cards always did); a CUSTOM list is served
    verbatim, and the file itself is never rewritten."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import settings_service
    svc = settings_service()

    old_default = ["ibov", "smll", "negocios", "volumes", "altas",
                   "baixas", "altas_bdr", "baixas_bdr"]
    new_default = svc.get("home.cards")          # no file → the schema default
    assert len(new_default) == 18
    assert new_default[:2] == ["ibov", "smll"]

    # the stored OLD default → serves the NEW one (get + values)
    svc.update({"home.cards": old_default})
    assert svc.get("home.cards") == new_default
    assert svc.values()["home.cards"] == new_default
    # …but the FILE still carries the stored list (a virtual migration —
    # the next ⚙️ box save persists the new one)
    import json
    stored = json.loads((tmp_path / "webui_settings.json").read_text(
        encoding="utf-8"))
    assert stored["home.cards"] == old_default

    # a CUSTOM list (never was a default) is served verbatim
    custom = ["ibov", "negocios_etf", "baixas_fii"]
    svc.update({"home.cards": custom})
    assert svc.get("home.cards") == custom


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.8 accent-cookie whitelist test
# moves here, into its ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_settings_route_rejects_stray_accent_cookies(memory_root):
    """A webui_accent=chartreuse cookie must not leak into the settings
    payload (the old raw pass-through rendered an empty <select>)."""
    import webui.app as m
    from fastapi.testclient import TestClient
    client = TestClient(m.create_app(), base_url="http://127.0.0.1:8000")
    r = client.get("/api/webui/settings",
                   cookies={"webui_accent": "chartreuse"})
    assert r.status_code == 200
    assert r.json()["values"]["ui.accent"] == "teal"
    # and the valid accents pass through
    r = client.get("/api/webui/settings", cookies={"webui_accent": "violet"})
    assert r.json()["values"]["ui.accent"] == "violet"
