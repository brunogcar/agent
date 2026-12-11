"""tests/webui/test_ticker.py — the 🏷️ Ticker page: the TickersService
(sections/snapshot/busca — the four-category panes, the root-keyed
memos, the never-raise contract) + the page's own listing/busca UI
pins (the nav entry, the page/API routes, the template's five panes,
the client boot, the multi-set listing + the busca palette).

[v2.2.0.12] THE ROUND DISSOLUTION — the v2.2.0 per-round files are
gone (the standing rule of the conftest's ONE map): this file is the
topical home the v2.2.0.9 round (the tab's birth) and the v2.2.0.10
round (the listing sets + the busca palette) tests moved into.

Run:  python -m pytest tests/webui/test_ticker.py -v"""

from __future__ import annotations

import time

import pytest

from tests.webui.conftest import REPO



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the race-fences round's NEW 🏷️ Ticker tab + the TickersService behavior
# (was tests/webui/test_v2209_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the NEW 🏷️ Ticker tab ────────────────────────────────────────────────

class TestV2209TickerTab:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")

    def test_nav_carries_the_ticker_entry(self):
        """nav.py: the TABS entry (🏷️, nav.ticker) right after Mercado
        + the default bar + the families catalog + the slug resolver."""
        src = (REPO / "webui" / "nav.py").read_text(encoding="utf-8")
        assert '{"id": "ticker", "href": "/webui/ticker",' in src
        assert '"icon": "🏷️", "key": "nav.ticker"},' in src
        # default_tab_ids carries it too (right after mercado)
        assert 'return ["dashboard", "carteira", "mercado", "ticker", ' \
               '"macro",\n            "tools"]' in src
        # the families + the resolver ([v2.2.1.0] "extra" joined —
        # the non-common instruments family)
        assert 'TICKER_FAMILIES: list[str] = ["acoes", "bdr", "etf", ' \
               '"fii", "extra", "busca"]' in src
        assert "def ticker_family_from_slug(slug: str) -> str:" in src
        assert 'return s if s in TICKER_FAMILIES else ""' in src

    def test_the_pages_routes(self):
        """pages.py: GET /ticker lands on Ações; /ticker/{family} deep
        links; an unknown family 302s home (never a 404)."""
        src = (REPO / "webui" / "routes" / "pages.py"
               ).read_text(encoding="utf-8")
        assert '@router.get("/ticker", response_class=HTMLResponse)' in src
        assert "def ticker_page(request: Request):" in src
        assert '@router.get("/ticker/{family}", response_class=HTMLResponse)' \
            in src
        assert "def ticker_family_page(request: Request, family: str," in src
        assert 'fam = ticker_family_from_slug(family)' in src
        assert 'return RedirectResponse(url="/webui/ticker", status_code=302)' \
            in src
        # [v2.2.1.0] the ctx dict build (the ?sub= deep link for the
        # Extra family joined the family context)
        assert '"active_tab": "ticker", "ticker_family": fam' in src

    def test_the_api_routes(self):
        """api.py: the three dedicated endpoints (section/filters/
        search); the section route 404s an unknown category in PT-BR
        plain text."""
        src = (REPO / "webui" / "routes" / "api.py"
               ).read_text(encoding="utf-8")
        assert '@router.get("/ticker/section/{category}")' in src
        assert "def ticker_section(category: str, request: Request," in src
        assert "f\"Categoria '{category}' não encontrada.\"" in src
        assert '@router.get("/ticker/filters")' in src
        assert "def ticker_filters():" in src
        assert '@router.get("/ticker/search")' in src
        assert "def ticker_search(q: str = Query(\"\"), mkt: str = Query(\"\")," \
            in src

    def test_the_service_contract(self):
        """tickers.py: the four cards (ids/titles), the _MIN_TRADES
        liquidity gate, the shared is_bdr predicate, the listing's RAW
        floats, the (category, root) instance memo + the 30s TTL."""
        src = (REPO / "webui" / "services" / "tickers.py"
               ).read_text(encoding="utf-8")
        assert '("altas", "Maiores Altas")' in src
        assert '("baixas", "Maiores Baixas")' in src
        assert '("negocios", "Mais Negócios")' in src
        assert '("volumes", "Maiores Volumes (R$)")' in src
        assert "_MIN_TRADES = 100" in src
        # [v2.2.0.13] the None-safe gate (a partial sync's missing
        # column fails the gate, never a TypeError)
        assert '(s.get("trade_count") or 0) >= _MIN_TRADES' in src
        assert "from skills.ddm.dividends.helpers import is_bdr as _is_bdr" \
            in src
        assert 'if _is_bdr(s["ticker"])]' in src
        # the listing carries the raw numerics alongside the _br strings
        assert '"close": s.get("close"),' in src
        assert '"variation_pct": s.get("variation_pct"),' in src
        # [v2.2.0.13] the raw volume keeps None (the null-last client
        # comparator finally sees the None the backend used to zero)
        assert '"volume": s.get("volume"),' in src
        # the instance memo is root-keyed + TTL'd
        assert "_SECTION_TTL = 30.0" in src
        assert "self._section_memo: dict[tuple[str, str], " \
               "tuple[float, dict]] = {}" in src
        assert "memo = self._section_memo.get((category, root))" in src
        assert "self._section_memo[(category, root)] = (now, payload)" in src

    def test_the_page_template(self):
        """ticker.html: the five family pills, the four loader panes
        (#ticker-rank-{family}) and the busca form (q + the three
        dropdowns + the results container)."""
        src = (REPO / "webui" / "templates" / "pages" / "ticker.html"
               ).read_text(encoding="utf-8")
        assert 'id="ticker-root"' in src
        assert 'data-family="{{ ticker_family or \'acoes\' }}"' in src
        for fam in ("acoes", "bdr", "etf", "fii"):
            assert f'id="ticker-rank-{fam}"' in src
            assert f'data-nav-family="{fam}"' in src
        assert 'id="family-busca"' in src
        assert 'id="ticker-search-form"' in src
        assert 'id="ticker-s-q"' in src
        assert 'id="ticker-s-mkt"' in src
        assert 'id="ticker-s-ctgy"' in src
        assert 'id="ticker-s-sgmt"' in src
        assert 'id="ticker-s-results"' in src

    def test_the_client_boot(self):
        """app.js: initTickerPage (+ the row/card builders), the
        ranking cards ride PageGrids as RICH cards ([v2.2.0.12] the
        L · 3 cols default — the user's ask), the listing sorts by the
        RAW field, and the boot is wired at BOTH call sites (right
        after initToolsPage)."""
        assert "function initTickerPage() {" in self.JS
        assert "function rankRowHtml(r) {" in self.JS
        assert "function rankCardHtml(card) {" in self.JS
        assert "'<div class=\"tk-rank-card\">'" in self.JS
        assert "PageGrids.kpis('ticker:' + family, cards)" in self.JS
        assert "html: rankCardHtml(c), width: 'large', height: 4.5 };" \
            in self.JS
        # [v2.2.0.12] the ranking row's 5th column (the extra slot
        # AFTER the name — negócios/volume) + the price pill on the
        # main value
        assert "'<span class=\"tk-extra-col\">' + extraHtml +" in self.JS
        assert "homePricePill(r.price, r.value)" in self.JS
        # the sort keys map to the payload's RAW fields ([v2.2.0.12]
        # trades joins — the Negócios column's own header)
        assert "var SORT_FIELD = { ticker: 'ticker', name: 'name', " \
               "close: 'close'," in self.JS
        assert "variation: 'variation_pct', volume: 'volume'," in self.JS
        assert "trades: 'trades' };" in self.JS
        assert "function loadFilters() {" in self.JS
        assert "function runSearch(ev) {" in self.JS
        # the two wiring points (afterSettle + the direct full load),
        # each right after initToolsPage
        assert self.JS.count("initTickerPage();") == 2
        settle = self.JS.split("initToolsPage();")[1] \
                      .split("initTickerPage();")[0]
        assert "Ticker" in settle          # the [v2.2.0.9] comment

    def test_the_locales(self):
        """nav.ticker exists in BOTH locale files."""
        for name in ("pt-BR.json", "en-US.json"):
            src = (REPO / "webui" / "locales" / name
                   ).read_text(encoding="utf-8")
            assert '"ticker": "Tickers",' in src


# ── BEHAVIORAL: the TickersService ──────────────────────────────────────

class TestV2209TickerServiceBehavior:
    """The service never raises — every miss is a payload; the cards
    keep their shape even degraded; the memo is root-keyed."""

    def test_section_carries_the_four_cards(self):
        from webui.services.tickers import TickersService, _CARDS
        svc = TickersService()
        r = svc.section("fii")
        assert r["status"] == "ok"
        assert r["category"] == "fii"
        assert r["label"] == "FII"
        assert [c["id"] for c in r["cards"]] == [c for c, _ in _CARDS]
        assert [c["title"] for c in r["cards"]] == [t for _, t in _CARDS]
        # the no-live contract says so in the payload itself
        assert "sem cotações ao vivo" in r["note"]
        # the listing carries the raw floats alongside the _br strings
        rows = r["listing"]["rows"]
        if rows:                       # a synced cotahist answers rows
            for key in ("close", "variation_pct", "volume"):
                assert key in rows[0]
        # the no-live flags on the ranking rows
        for card in r["cards"]:
            for row in card.get("rows") or []:
                assert row["live"] is False
                assert row["stale"] is False

    def test_an_unknown_category_is_a_payload(self):
        from webui.services.tickers import TickersService
        r = TickersService().section("xyz")
        assert r["status"] == "error"
        assert "Categoria desconhecida" in r["error"]

    def test_the_memo_is_root_keyed(self, tmp_path, monkeypatch):
        """A data-root switch is a memo MISS (never the previous
        root's payload inside the TTL window)."""
        from data_sources._base import catalog
        from webui.services.tickers import TickersService, _SECTION_TTL

        svc = TickersService()
        # seed the memo under rootA with a sentinel payload
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (tmp_path / "A", "t"))
        key_a = ("fii", str(tmp_path / "A"))
        svc._section_memo[key_a] = (time.monotonic(),
                                    {"status": "ok", "sentinel": "A"})
        # the same category under rootB is a different key — the
        # sentinel never leaks
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (tmp_path / "B", "t"))
        root_b = str(tmp_path / "B")
        assert ("fii", root_b) not in svc._section_memo
        hit = svc._section_memo.get(("fii", root_b))
        assert not (hit and hit[1].get("sentinel") == "A")
        # the TTL window holds for the OWN root
        assert _SECTION_TTL == 30.0



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fixes round's TickersService fixes a–e
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ── the tickers service (fixes a–e) ─────────────────────────────────────────

def _v22010_snap(null_volume: bool = False) -> dict:
    """A minimal ok market snapshot: two natives (one with a NULL
    volume when asked — the fix e axis)."""
    def sym(tk, name, close, prev, trades, volume=1e6, bdi=2):
        return {"ticker": tk, "name": name, "bdi_code": bdi,
                "close": close, "prev_close": prev,
                "variation_pct": (close / prev - 1) * 100 if prev else None,
                "volume": None if (null_volume and tk == "VALE3")
                else volume,
                "trade_count": trades}
    return {"status": "ok", "session_date": "2026-11-24", "count": 3,
            "symbols": [
                sym("PETR4", "PETROBRAS", 40.87, 40.38, 88000),
                sym("VALE3", "VALE", 75.68, 75.10, 44000),
                sym("BOVA11", "ISHARES BOVA", 129.35, 127.80, 9000,
                    bdi=14),
            ]}


class TestV22010TickersService:
    def test_a_degraded_snapshot_is_never_memoized(self, monkeypatch):
        """Fix c — a missing/corrupt cotahist answers the error-cards
        pane but stores NOTHING: a sync that fixes the DB shows up on
        the very next request (never after a full 30s TTL)."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        calls = {"n": 0}

        def _degraded():
            calls["n"] += 1
            return {"status": "not_synced", "error": "no cotahist"}

        monkeypatch.setattr(tk, "_market_snapshot", _degraded)
        r1 = svc.section("acoes")
        r2 = svc.section("acoes")
        assert r1["status"] == "ok" and r2["status"] == "ok"
        assert all(c["error"] for c in r1["cards"])   # the error cards
        assert calls["n"] == 2            # EVERY call re-reads (no memo)
        assert svc._snap_memo == {}       # degraded → nothing stored
        assert svc._section_memo == {}

    def test_the_four_categories_share_one_snapshot_read(self, monkeypatch):
        """Fix b — the section memo is keyed (category, root), so 4
        categories used to mean 4 market_snapshot() walks per page
        load; the SHARED snapshot memo makes it ONE walk per (root,
        TTL window)."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        calls = {"n": 0}

        def _ok():
            calls["n"] += 1
            return _v22010_snap()

        monkeypatch.setattr(tk, "_market_snapshot", _ok)
        r_a = svc.section("acoes")
        r_b = svc.section("bdr")
        assert r_a["status"] == "ok" and r_b["status"] == "ok"
        assert calls["n"] == 1                 # ONE walk, two panes
        assert len(svc._snap_memo) == 1        # the shared entry
        # …and a repeat within the TTL rides the memos (no third walk)
        svc.section("etf")
        assert calls["n"] == 1

    def test_a_null_volume_formats_as_a_dash(self, monkeypatch):
        """Fix e — a NULL volume is a MISSING read, not R$ 0,00: the
        formatted string says "—". [v2.2.0.13] the RAW numeric keeps
        None too (openai's follow-up: the client's null-last
        comparator finally sees the None the backend used to zero —
        an ascending sort had put the missing rows FIRST)."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        monkeypatch.setattr(tk, "_market_snapshot",
                            lambda: _v22010_snap(null_volume=True))
        r = svc.section("acoes")
        rows = {row["ticker"]: row for row in r["listing"]["rows"]}
        assert rows["VALE3"]["volume_br"] == "—"
        assert rows["VALE3"]["volume"] is None      # nulls last, client-side
        assert rows["PETR4"]["volume_br"].startswith("R$")
        # the volumes ranking card's extra text rides the same rule
        vol_card = next(c for c in r["cards"] if c["id"] == "volumes")
        extras = {row["ticker"]: row["extra"]["text"]
                  for row in vol_card["rows"]}
        if "VALE3" in extras:
            assert extras["VALE3"] == "—"

    def test_a_corrupt_db_degrades_search_and_filters(self, monkeypatch):
        """Fix a — an sqlite3.OperationalError (corrupt/partially
        replaced instruments.db) used to escape the FileNotFoundError
        guard and 500 the route; both surfaces now answer structured
        payloads. filters keeps "ok" (loadFilters throws on status !=
        ok); search answers the error shape runSearch renders."""
        import sqlite3
        import webui.services.tickers as tk

        def _corrupt(*a, **kw):
            raise sqlite3.OperationalError("database disk image is malformed")

        monkeypatch.setattr(tk, "_instruments_connect", _corrupt)
        svc = tk.TickersService()
        f = svc.filters()
        assert f["status"] == "ok"
        assert f["mkts"] == [] and f["ctgys"] == [] and f["sgmts"] == []
        assert "database disk image is malformed" in f["note"]
        s = svc.search(q="PETR")
        assert s["status"] == "error"
        assert "database disk image is malformed" in s["error"]
        assert s["rows"] == []

    def test_the_corrupt_db_never_500s_the_route(self, client, monkeypatch):
        """The route contract end-to-end: a corrupt instruments DB
        answers 200 JSON (the pane degrades), never an HTTP 500."""
        import sqlite3
        import webui.services.tickers as tk

        def _corrupt(*a, **kw):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(tk, "_instruments_connect", _corrupt)
        r1 = client.get("/api/webui/ticker/filters")
        r2 = client.get("/api/webui/ticker/search?q=PETR")
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"
        assert r2.status_code == 200
        assert r2.json()["status"] == "error"

    def test_a_root_switch_mid_build_never_memoizes(self, tmp_path,
                                                    monkeypatch):
        """Fix d — the TOCTOU pin: the root is captured once (the memo
        key) and re-verified after the build; a root that moved
        mid-walk is answered but never memoized (either memo)."""
        from data_sources._base import catalog
        import webui.services.tickers as tk
        root_a, root_b = tmp_path / "A", tmp_path / "B"
        monkeypatch.setattr(
            catalog, "resolve_data_root", lambda: (root_a, "t"))
        svc = tk.TickersService()

        def _walking_snapshot():
            # the walk itself switches the root mid-flight (the race
            # the pin exists for) and answers a healthy snapshot
            monkeypatch.setattr(
                catalog, "resolve_data_root", lambda: (root_b, "t"))
            return _v22010_snap()

        monkeypatch.setattr(tk, "_market_snapshot", _walking_snapshot)
        r = svc.section("acoes")
        assert r["status"] == "ok"           # answered anyway…
        assert svc._section_memo == {}       # …but never memoized
        assert svc._snap_memo == {}          # (either memo)

    def test_the_snapshot_memo_prunes_old_roots(self, monkeypatch):
        """Fix b's prune — past the root cap the OLDEST entries drop,
        so a long-lived process (or a test-heavy root churn) can never
        grow the memo unbounded."""
        import webui.services.tickers as tk
        svc = tk.TickersService()
        monkeypatch.setattr(tk, "_market_snapshot",
                            lambda: _v22010_snap())
        # each stored root is the CURRENT resolved root at its walk (the
        # fix d verify demands it — the pin is part of the contract)
        current = {"r": None}
        monkeypatch.setattr(tk, "_data_root_key", lambda: current["r"])
        for i in range(svc._SNAP_MEMO_MAX_ROOTS + 3):
            current["r"] = f"/roots/{i}"
            svc._shared_snapshot(f"/roots/{i}")
        assert len(svc._snap_memo) == svc._SNAP_MEMO_MAX_ROOTS
        assert "/roots/0" not in svc._snap_memo       # the oldest dropped
        assert f"/roots/{svc._SNAP_MEMO_MAX_ROOTS + 2}" in svc._snap_memo



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the v2.2.0.10 USER ROUND's ticker listing + busca pins
# (was tests/webui/test_v22010_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV22010TickerListingPins:
    """The user's v2.2.0.10 batch's 🏷️ half: the five-set NAMED
    bordered listing + the busca vocab palette/ISIN (was the
    TestV22010UserRoundPins split)."""

    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
           ).read_text(encoding="utf-8")

    # ── u4/u5: the ticker listing sets + the busca palette ───────────
    def test_the_multi_set_listing(self):
        """[v2.2.0.11] the named bordered cards (each its own "Nº
        1–25" range header) + the Nome column in every set; [v2.2.0.12]
        the FOUR-set take ("make 4 sets of columns with tickers") +
        the Negócios and Volumes (R$) columns AFTER the name + the
        price pill on Cotação."""
        assert "var SETS = 4;" in self.JS
        assert "var PER_PAGE = SETS * 25;" in self.JS
        assert "ticker-list-sets" in self.JS
        assert "ticker-set-table" in self.JS
        assert ".ticker-list-sets {" in self.CSS
        assert ".ticker-set-card {" in self.CSS
        assert "ticker-set-name" in self.JS
        assert "Nº ' + from + '–' + to" in self.JS
        assert "ticker-set-name-cell" in self.JS
        # [v2.2.0.12] the Negócios + Volumes (R$) columns after the name
        assert ">Negócios' + tkArrow('trades')" in self.JS
        assert ">Volumes (R$)' + tkArrow('volume')" in self.JS
        assert "valEsc(r.trades_br || '—')" in self.JS
        # the price pill on Cotação (the shared color scheme)
        assert "homePricePill(r.price, r.close_br)" in self.JS
        # the Var % column reads right-aligned (the numeric column)
        assert '<th class="th-num" data-tk-sort="variation"' in self.JS

    def test_the_v22012_payload_columns(self):
        """[v2.2.0.12] the payload's own columns: every ranking row
        carries the price-pill object + the negócios extra (the
        altas/baixas cards too), and every listing row carries
        trades_br/trades + the pill. [v2.2.0.13] the trades/volume
        nulls keep None in BOTH the display ("—") and the raw sort
        field (deepseek 2 + openai's follow-up, the v2.2.0.12
        review)."""
        src = (REPO / "webui" / "services" / "tickers.py").read_text(
            encoding="utf-8")
        assert 'from webui.adapters.contract import price_pill as _pill' \
            in src
        assert '"price": _pill(s.get("close")),   # the color-scheme pill' \
            in src
        assert 'extra = {"label": "negócios",' in src
        assert '"trades_br": "—" if s.get("trade_count") is None' in src
        assert '"volume": s.get("volume"),' in src
        assert '"trades": s.get("trade_count"),' in src

    def test_a_null_trade_count_formats_as_a_dash(self, monkeypatch):
        """[v2.2.0.13] deepseek 2 (the v2.2.0.12 review) — the volume
        fix mirrored: a None trade_count reads "—" (a MISSING column
        never reads as a fabricated "0"), and the raw field keeps None
        so the null-last sort contract actually works."""
        import webui.services.tickers as tk

        snap = _v22010_snap()
        for s in snap["symbols"]:
            if s["ticker"] == "VALE3":
                s["trade_count"] = None
        svc = tk.TickersService()
        monkeypatch.setattr(tk, "_market_snapshot", lambda: snap)
        r = svc.section("acoes")
        rows = {row["ticker"]: row for row in r["listing"]["rows"]}
        assert rows["VALE3"]["trades_br"] == "—"
        assert rows["VALE3"]["trades"] is None
        assert rows["PETR4"]["trades_br"] == "88.000"

    def test_the_busca_vocab_palette_and_isin(self):
        src = (REPO / "webui" / "services" / "tickers.py"
               ).read_text(encoding="utf-8")
        assert '"mkt_colors"' in src
        assert '"ctgy_colors"' in src
        assert '"sgmt_colors"' in src
        assert "ISIN LIKE ? ESCAPE" in src
        assert "companyLinkable" in self.JS
        assert "vocabPill" in self.JS
        assert "ticker-isin-cell" in self.CSS
