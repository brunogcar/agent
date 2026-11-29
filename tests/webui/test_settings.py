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
        "ibov", "smll", "negocios", "volumes", "altas", "baixas",
        "altas_bdr", "baixas_bdr"]
    assert by_key["home.ticker_kpis"]["type"] == "list"
    assert by_key["home.cards"]["type"] == "list"
    # [v1.28.3] home.kpis — the macro row, default = the v1.21 seven
    assert by_key["home.kpis"]["type"] == "list"
    assert by_key["home.kpis"]["default"] == [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
        "usd_brl"]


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
