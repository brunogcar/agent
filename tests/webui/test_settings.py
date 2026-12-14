"""tests/webui/test_settings.py — the settings area (the ⚙️ box + the
schema that drives the Painel's manage list): the list settings and
their defaults, the portfolio income-goal + watch-targets shapes (the
price+dir map), the ui.accent cookie contract + its per-theme
palettes, and the settings wire selector.

[v2.1.12.1 manifest] absorbed: test_settings.py (the file this area
keeps) + test_v2110_round.py::TestV2110Settings (renamed
TestGoalWatchSettings) + test_v2112_round.py's settings-map method
(now a standalone test) + test_half_ticker_round.py's two accent
tests.

Run:  python -m pytest tests/webui/test_settings.py -v"""

from __future__ import annotations

import json
import re

from tests.webui.conftest import REPO

_CSS = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
_BASE = (REPO / "webui" / "templates" / "base.html").read_text(encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════
# FROM test_settings.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_settings.py — the settings layer (the ⚙️ box + the
# settings page).
#
# The schema that drives the Painel's manage box and the settings page's
# forms:
#
# 1. THE SCHEMA — the Painel's list settings (home.ticker_kpis /
# home.cards / home.kpis) with the defaults the page opens on, and
# the sync.auto_on_startup default ([v1.28.6 fix 1] ON — ITR/DFP/
# FRE/IPE stay fresh without touching the button).
# 2. THE COERCION — the list type accepts the ⚙️ box's real list OR the
# settings page's comma/space string; dedupes, caps at 40, keeps
# order.
#
# Run:  python -m pytest tests/webui/test_settings.py -v
# ══════════════════════════════════════════════════════════════════════════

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
    # [v2.2.1.18] …and by the user's round (the FX majors, ADA/SOL and
    # the five commodities).
    assert by_key["home.kpis"]["default"] == [
        "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
        "usd_brl", "eur_brl", "ibov", "sp500", "nasdaq", "btc", "eth",
        "gold", "silver", "brent", "dxy",
        "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
        "ada", "sol", "iron", "soy", "corn", "coffee", "pulp"]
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
    # [v2.1.0] starlette deprecated per-request cookies= — the cookie
    # rides the CLIENT instance (set() overwrites between the two reads).
    client.cookies.set("webui_accent", "chartreuse")
    r = client.get("/api/webui/settings")
    assert r.status_code == 200
    assert r.json()["values"]["ui.accent"] == "teal"
    # and the valid accents pass through
    client.cookies.set("webui_accent", "violet")
    r = client.get("/api/webui/settings")
    assert r.json()["values"]["ui.accent"] == "violet"


# ═══════════════════════════════════════════════════════════════════════════════
# [v2.1.0] THE GRID PAINEL — painel.layout (the flat widget layout key)
# ═════════════════════════════════════════════════════════════════════════════


def test_v210_painel_layout_coerce(tmp_path, monkeypatch):
    """The `layout` type accepts the REAL list (the grid drag / the ⚙️
    box) AND the settings page's multi-line fallback string (one
    "id,seção,linha,coluna,tamanho" per line); malformed lines and bad
    fields drop (one bad row never fails the whole save); ids dedupe;
    the sections and buckets validate against the families.
    [v2.1.1 · the ratio rework] every entry carries `height` (1,0–9,0
    row units in 0,5 steps — 1 linha = 92px, the half-unit track grid)
    — a saved value kept, the FAMILY DEFAULT otherwise (macro 1 ·
    ticker 3 · ranking 4,5 · alert 2 — the user's ratio sheet); a
    5-field line still reads (the height falls back to the default);
    the pt-BR comma half ("4,5" splits into a 7th part — rejoined)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import settings_service
    svc = settings_service()
    layout = [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"},
        {"id": "ticker:PETR4", "section": "ticker", "row": 1, "col": 2,
         "width": "large"},
    ]
    res = svc.update({"painel.layout": layout})
    assert res["ok"], res.get("errors")
    # the height rides every entry (the family defaults)
    assert res["values"]["painel.layout"] == [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small", "height": 1},
        {"id": "ticker:PETR4", "section": "ticker", "row": 1, "col": 2,
         "width": "large", "height": 3},
    ]

    # the settings page's fallback: the multi-line STRING (5-field
    # lines still read — the height defaults per family)
    res = svc.update({"painel.layout":
                      "macro:tr,macro,1,1,small\n"
                      "ranking:ibov,ranking,2,1,medium\n"
                      "alert:dfp,alert,3,1,full"})
    assert res["ok"], res.get("errors")
    assert res["values"]["painel.layout"] == [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small", "height": 1},
        {"id": "ranking:ibov", "section": "ranking", "row": 2, "col": 1,
         "width": "medium", "height": 4.5},
        {"id": "alert:dfp", "section": "alert", "row": 3, "col": 1,
         "width": "full", "height": 2},
    ]

    # the 6-field line (the height explicit) + the height validation
    res = svc.update({"painel.layout": [
        "macro:tr,macro,1,1,small,2",
        "macro:tr2,macro,1,2,small,0",      # 0 — out of 1–9, default 1
        "macro:tr3,macro,1,3,small,9.5",    # 9.5 — out of 1,0–9,0, default 1
    ]})
    assert res["ok"], res.get("errors")
    assert [(e["id"], e["height"]) for e in res["values"]["painel.layout"]] == [
        ("macro:tr", 2), ("macro:tr2", 1), ("macro:tr3", 1)]

    # the HALF steps + the pt-BR comma form (the settings page's own
    # string: "4,5" splits into a 7th part — the N,5 tail rejoins)
    res = svc.update({"painel.layout": [
        "ranking:ibov,ranking,2,1,medium,4,5",
        "ranking:smll,ranking,2,2,medium,3.5",
        "ticker:PETR4,ticker,1,1,medium,2,5",
    ]})
    assert res["ok"], res.get("errors")
    assert [(e["id"], e["height"]) for e in res["values"]["painel.layout"]] == [
        ("ranking:ibov", 4.5), ("ranking:smll", 3.5), ("ticker:PETR4", 2.5)]

    # the silent drops: a bad line, an unknown family, a bad bucket, a
    # bad number, a dup id — the GOOD rows survive
    res = svc.update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"},
        "macro:tr,macro,1,1,small",            # a bare string line — ok
        {"id": "macro:tr", "section": "macro", "row": 2, "col": 1,
         "width": "small"},                    # dup id — drops
        {"id": "x:y", "section": "nope", "row": 1, "col": 1,
         "width": "small"},                    # unknown family — drops
        {"id": "macro:tr2", "section": "macro", "row": 1, "col": 1,
         "width": "giant"},                    # bad bucket — drops
        {"id": "macro:tr3", "section": "macro", "row": "x", "col": 1,
         "width": "small"},                    # bad number — drops
        {"id": "macro:tr4,macro,1", "section": "macro", "row": 1, "col": 1,
         "width": "small"},                    # malformed line — drops
    ]})
    assert res["ok"], res.get("errors")
    ids = [e["id"] for e in res["values"]["painel.layout"]]
    # the string form parses; the dup id (in EITHER form) drops
    assert ids == ["macro:tr"]

    # an explicitly EMPTY layout is the RESET (the seed path returns)
    res = svc.update({"painel.layout": []})
    assert res["ok"] and res["values"]["painel.layout"] == []
    # and a non-list/non-string value is refused
    res = svc.update({"painel.layout": 42})
    assert not res["ok"] and "painel.layout" in res["errors"]


def test_v211_all_malformed_layout_is_an_error(tmp_path, monkeypatch):
    """[v2.1.1] minimax 5 — a NON-EMPTY input where NO line validates is
    an ERROR, not a silent wipe: the all-malformed save used to
    persist [] which reads "unset" server-side and the Painel silently
    re-seeded (the user's saved arrangement wiped by one bad paste)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import settings_service
    svc = settings_service()
    assert svc.update({"painel.layout": [
        {"id": "macro:tr", "section": "macro", "row": 1, "col": 1,
         "width": "small"}]})["ok"]
    # every line malformed → the save FAILS and the stored layout stays
    res = svc.update({"painel.layout":
                      "garbage line here\nanother bad one"})
    assert not res["ok"]
    assert "Nenhuma linha válida" in res["errors"]["painel.layout"]
    assert [e["id"] for e in svc.get("painel.layout")] == ["macro:tr"]


def test_v2116_layout_roundtrip_keeps_empty_height_and_opts(tmp_path, monkeypatch):
    """[v2.1.6] minimax 2 + openai 13 — the positional layout line
    round-trip: (a) an EMPTY height field must not SHIFT the opts into
    the height slot (the old `if p.strip()` filter deleted empty fields
    — a {…, height: null, opts: {rows: 5}} entry lost its options and
    the height silently reverted); (b) an opts value carrying one of
    the line's own separators ("," ";" "|") used to produce a >7-part
    line the parser dropped WHOLE (the widget vanished from the Painel
    with a 200 OK) — the encoder rejects the unsafe pair now (the
    widget keeps its other options)."""
    # the tmp_path + cfg monkeypatch (the other tests' own isolation —
    # the singleton would otherwise write the REAL store)
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.settings import SettingsService
    svc = SettingsService()
    # (a) height null + opts → the opts survive, the height falls back
    res = svc.update({"painel.layout": [{
        "id": "ranking:altas", "section": "ranking", "row": 0, "col": 0,
        "width": "large", "height": None, "opts": {"rows": 5}}]})
    assert res["ok"], res.get("errors")
    out = res["values"]["painel.layout"]
    assert out[0]["height"] == 4.5      # the ranking family default
    assert out[0]["opts"] == {"rows": 5}
    # …and the serialized form re-parses to the same dict (the
    # save→file→reload cycle: the positional line keeps its slots)
    svc2 = SettingsService()
    res2 = svc2.update({"painel.layout": out})
    assert res2["ok"], res2.get("errors")
    assert res2["values"]["painel.layout"][0]["opts"] == {"rows": 5}

    # (b) the opts value with a comma/pipe/semicolon: the PAIR drops
    # (the widget keeps its other options), never the whole widget
    res3 = svc.update({"painel.layout": [{
        "id": "ranking:altas", "section": "ranking", "row": 0, "col": 0,
        "width": "large", "height": 4.5,
        "opts": {"rows": 7, "label": "R$ 1.000,00", "x": "a|b"}}]})
    assert res3["ok"], res3.get("errors")
    out3 = res3["values"]["painel.layout"]
    # rows kept; the separator-carrying values dropped (label, x)
    assert out3[0]["opts"] == {"rows": 7}
    # the positional-string twin: an empty height slot keeps the opts
    # in place (no shift)
    res4 = svc.update({"painel.layout":
                       "ranking:altas,ranking,0,0,large,,rows:9"})
    assert res4["ok"], res4.get("errors")
    out4 = res4["values"]["painel.layout"]
    assert out4[0]["opts"] == {"rows": 9}
    assert out4[0]["height"] == 4.5



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE SETTINGS KEYS (the map type + the goal number)
# ══════════════════════════════════════════════════════════════════════

class TestGoalWatchSettings:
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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

# ── 3. The roadmap's accent color ────────────────────────────────────────────

def test_accent_setting_schema_and_cookie():
    """ui.accent rides the ui.theme cookie contract: the SCHEMA select,
    the GET seed + the PUT Set-Cookie, the pages.py read + the
    base.html attr, the app.css per-theme palettes."""
    from webui.services.settings import SCHEMA, _SCHEMA_BY_KEY
    spec = _SCHEMA_BY_KEY.get("ui.accent")
    assert spec, "ui.accent missing from the settings schema"
    assert spec["type"] == "select"
    assert [o["value"] for o in spec["options"]] == [
        "teal", "blue", "violet", "orange"]
    routes = (REPO / "webui" / "routes" / "system.py").read_text(encoding="utf-8")
    assert 'request.cookies.get("webui_accent", "teal")' in routes
    assert 'set_cookie("webui_accent"' in routes
    pages = (REPO / "webui" / "routes" / "pages.py").read_text(encoding="utf-8")
    assert 'request.cookies.get("webui_accent", "teal")' in pages
    assert 'data-accent="{{ accent or \'teal\' }}"' in _BASE



# ══════════════════════════════════════════════════════════════════════════
# FROM test_half_ticker_round.py
# ══════════════════════════════════════════════════════════════════════════

def test_accent_css_palettes():
    """The per-theme accent overrides: --brand/--accent/--brand-dim for
    blue/violet/orange × light/dark (teal = the base themes, no
    override needed)."""
    for theme in ("light", "dark"):
        for accent in ("blue", "violet", "orange"):
            rule = f'[data-theme="{theme}"][data-accent="{accent}"]'
            block = re.search(re.escape(rule) + r"\s*\{[^}]*\}", _CSS)
            assert block, f"{rule} block missing from app.css"
            for var in ("--brand:", "--accent:", "--brand-dim:"):
                assert var in block.group(0)



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

# ── the watch-targets settings shape (v2.1.12) ──

def test_settings_map_accepts_the_price_dir_shape(tmp_path, monkeypatch):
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



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-hardening round's corrupt-file latch + one-path save
# (was tests/webui/test_v2206_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── settings: the corrupt-file latch + the one-path save ───────────────────

class TestSettingsHardening:

    def test_corrupt_reload_keeps_last_good_and_refuses_saves(
            self, tmp_path, monkeypatch):
        """deepseek 2 — the old code blanked the values, marked the
        corrupt file loaded, and the next save persisted the defaults
        over the user's settings (the exact data-loss class the
        portfolio store fixed in v1.22)."""
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        svc = st.SettingsService()
        r1 = svc.update({"home.cache_seconds": 120})
        assert r1["ok"], r1
        # corrupt the file on disk (a hand-edit mid-save)
        path = st._settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        # force a reload — mtime may not move on coarse filesystems,
        # so clear the identity the direct way (the read retries)
        svc._loaded_mtime = None
        assert svc.get("home.cache_seconds") == 120   # last good kept
        assert svc._load_failed is True
        # the save is REFUSED while the file is unreadable
        r2 = svc.update({"home.cache_seconds": 60})
        assert not r2["ok"] and "ilegível" in r2["errors"]["_"]
        # the file heals -> the save works again
        path.write_text(json.dumps({"home.cache_seconds": 90}),
                        encoding="utf-8")
        svc._loaded_mtime = None   # force the re-read
        r3 = svc.update({"home.cache_seconds": 60})
        assert r3["ok"], r3
        assert svc.get("home.cache_seconds") == 60

    def test_the_save_transaction_captures_its_path_once(
            self, tmp_path, monkeypatch):
        """openai F9 — the write, the mtime stamp and the identity
        stamp must all read the SAME captured path (the old code
        evaluated _settings_path() three times INSIDE the write
        transaction — write, mtime, identity — plus the reload reads;
        a memory_root change mid-save could write root A while
        stamping root B). The counter pins the transaction's read
        budget: reload(1) + capture(2) + the post-write values()
        re-read(3) — the old code spent 5 (a write/mtime/identity
        triple read).
        """
        import webui.services.settings as st
        paths = [tmp_path / f"root{i}.json" for i in range(6)]
        calls = {"n": 0}

        def _rotating():
            p = paths[min(calls["n"], len(paths) - 1)]
            calls["n"] += 1
            return p

        monkeypatch.setattr(st, "_settings_path", _rotating)
        svc = st.SettingsService()
        r = svc.update({"home.cache_seconds": 90})
        assert r["ok"], r
        # the transaction spent exactly THREE path reads — one reload,
        # ONE capture for write+mtime+identity, one post-write re-read
        # (the unfixed code spent five: the write/mtime/identity trio
        # each re-evaluated the path).
        assert calls["n"] == 3
        # the write went to the CAPTURED path (the second evaluation) —
        # and nowhere else
        assert paths[1].exists()
        assert json.loads(paths[1].read_text())["home.cache_seconds"] == 90
        for i in (2, 3, 4, 5):
            assert not paths[i].exists()



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the grids-rework round's OSError split
# (was tests/webui/test_v2207_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── settings: the OSError split ────────────────────────────────────────────

class TestSettingsOSErrorSplit:
    """openai F5 + mistral 5 — FileNotFoundError is the fresh-install
    case (defaults + the latch HEALS); every other OSError is an
    unreadable store (last good kept, the latch set, saves refused)."""

    def test_a_permission_error_keeps_last_good_and_latches(
            self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        assert svc.update({"home.cache_seconds": 120})["ok"]
        real_path = st._settings_path()
        svc._loaded_mtime = None     # force the re-read

        class _DeniedPath:
            """A path whose .stat() raises — an AV lock / a sharing
            violation (anything but FileNotFoundError)."""

            def stat(self):
                raise PermissionError("locked by the AV")

        monkeypatch.setattr(st, "_settings_path", lambda: _DeniedPath())
        svc.get("home.cache_seconds")            # the read survives
        assert svc._load_failed is True
        assert svc.get("home.cache_seconds") == 120   # the last good
        r = svc.update({"home.cache_seconds": 60})
        assert not r["ok"]                        # saves refused

        # the lock lifts -> the file heals -> the latch clears
        monkeypatch.setattr(st, "_settings_path", lambda: real_path)
        svc._loaded_mtime = None
        assert svc.update({"home.cache_seconds": 90})["ok"]
        assert svc.get("home.cache_seconds") == 90

    def test_a_deleted_file_heals_the_latch(self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        svc._load_failed = True          # a stale latch from a corrupt file
        path = st._settings_path()
        # no file exists -> the fresh-install read CLEARS the latch
        assert not path.exists()
        svc._maybe_reload()
        assert svc._load_failed is False



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-3 round's settings latch heal
# (was tests/webui/test_v2208_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the server round: settings / preflight / fetcher / portfolio ─────────

class TestV2208SettingsLatchHeal:
    """deepseek 5 (the only P1) + openai F4 — the corrupt/unreadable
    latch never healed when the file's mtime didn't change (a
    transient AV lock); the missing-file path left the identity when
    the store was legitimately empty."""

    def test_a_transient_lock_heals_without_the_workaround(
            self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        assert svc.update({"home.cache_seconds": 120})["ok"]
        real_path = st._settings_path()
        mtime = real_path.stat().st_mtime_ns

        class _DeniedPath:
            def stat(self):
                raise PermissionError("AV scan lock")

            def read_text(self, *a, **k):
                raise PermissionError("AV scan lock")

        monkeypatch.setattr(st, "_settings_path", lambda: _DeniedPath())
        svc.get("home.cache_seconds")            # the read latches
        assert svc._load_failed is True
        assert svc.update({"home.cache_seconds": 60})["ok"] is False

        # THE LOCK LIFTS — the file was NEVER rewritten (mtime
        # unchanged): the old identity early-return kept the latch on
        # forever; the store must heal on its own (no workaround).
        monkeypatch.setattr(st, "_settings_path", lambda: real_path)
        assert real_path.stat().st_mtime_ns == mtime
        assert svc.update({"home.cache_seconds": 90})["ok"]
        assert svc._load_failed is False
        assert svc.get("home.cache_seconds") == 90

    def test_the_missing_file_clears_the_identity_unconditionally(
            self, tmp_path, monkeypatch):
        import webui.services.settings as st
        from core.config import cfg
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path))
        svc = st.SettingsService()
        # a legitimately-empty store: a file with NO overrides loads
        # (values {}) and stamps the identity
        path = st._settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        svc._maybe_reload()
        assert svc._values == {}
        assert svc._loaded_mtime is not None
        assert svc._loaded_path is not None
        # deleted → the identity clears even with empty values (openai
        # F4 — a recreated same-mtime file must not be skipped)
        path.unlink()
        svc._maybe_reload()
        assert svc._loaded_mtime is None
        assert svc._loaded_path is None



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fixes round's page-grids null coercion
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── settings: an explicit JSON null row/col ─────────────────────────────────

class TestV22010SettingsPgridsNulls:
    def test_an_explicit_null_row_col_keeps_the_entry(self):
        """int(None) used to raise TypeError and drop the WHOLE entry —
        a client shipping nulls lost its card; both now map to −1."""
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"carteira": [{"id": "a", "row": None, "col": None}]})
        assert ok is True
        assert out["carteira"][0]["id"] == "a"
        assert out["carteira"][0]["row"] == -1
        assert out["carteira"][0]["col"] == -1

    def test_a_missing_row_col_still_maps_to_never_placed(self):
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"painel": [{"id": "b"}]})
        assert ok is True
        assert out["painel"][0]["row"] == -1
        assert out["painel"][0]["col"] == -1

    def test_junk_coordinates_still_drop_individually(self):
        from webui.services.settings import SettingsService
        ok, out = SettingsService._coerce(
            {"type": "pgrids"},
            {"carteira": [{"id": "a", "row": "x"},
                          {"id": "b", "row": 3, "col": 4}]})
        assert ok is True
        assert [e["id"] for e in out["carteira"]] == ["b"]


# ── [v2.2.0.11] deepseek 4 — THE FOCUS-SPLIT GRID-KEY MIGRATION ─────────────

def test_the_legacy_focus_grid_layout_migrates_to_the_split_panes():
    """A saved page.grids for the OLD tab-macro-focus pane (the pre-split
    trio) must NOT be orphaned: the coerce copies its entries to each new
    split pane (tab-macro-focus_ipca/_selic/_cambio) and retires the old
    key — the per-card ids the new panes don't know drop at the client's
    own resolve, so each pane keeps exactly its own cards."""
    from webui.services.settings import SettingsService as SC, _SCHEMA_BY_KEY
    spec = _SCHEMA_BY_KEY["page.grids"]
    raw = {"tab-macro-focus": [
        {"id": "ipca-mediana", "row": 0, "col": 0, "width": "medium",
         "height": 1},
        {"id": "selic-mediana", "row": 1, "col": 0, "width": "medium",
         "height": 2, "hidden": True},
    ]}
    ok, out = SC._coerce(spec, raw)
    assert ok, out
    assert "tab-macro-focus" not in out
    for new_key in ("tab-macro-focus_ipca", "tab-macro-focus_selic",
                    "tab-macro-focus_cambio"):
        assert new_key in out
        ids = [e["id"] for e in out[new_key]]
        assert ids == ["ipca-mediana", "selic-mediana"]
        assert out[new_key][1].get("hidden") is True


def test_the_focus_grid_migration_never_overwrites_newer_panes():
    """A user who already arranged a split pane keeps THEIR layout: the
    migration only fills keys that don't exist yet."""
    from webui.services.settings import SettingsService as SC, _SCHEMA_BY_KEY
    spec = _SCHEMA_BY_KEY["page.grids"]
    raw = {"tab-macro-focus": [{"id": "ipca-mediana", "row": 0,
                                 "col": 0, "width": "small",
                                 "height": 1}],
           "tab-macro-focus_ipca": [{"id": "ipca-mediana", "row": 3,
                                     "col": 4, "width": "large",
                                     "height": 2}]}
    ok, out = SC._coerce(spec, raw)
    assert ok
    ipca = out["tab-macro-focus_ipca"]
    assert ipca[0]["row"] == 3 and ipca[0]["col"] == 4   # the user's own
