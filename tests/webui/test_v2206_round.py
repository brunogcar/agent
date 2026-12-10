"""tests/webui/test_v2206_round.py — [v2.2.0.6] the review-hardening
round's WEBUI half (openai F4/F8/F9/F10 + deepseek 2).

  PREFLIGHT  the auto verdict reads OBSERVATIONS, not configurations:
             suspect + a sticky legacy error = BOTH transports down =
             a FAIL (the old code answered OK because auto "had a
             fallback").
  SETTINGS   the corrupt-file reload keeps the last good values and
             REFUSES updates until the file parses again (the v1.22
             portfolio-store discipline); the save transaction
             captures its path ONCE.
  PORTFOLIO  the live-eligibility memo publishes only under the
             generation it was computed from (a racing mutation can
             neither serve nor publish a stale walk); the replay memo
             is rev-aware; the meta worker refuses to write when the
             root moved under it.

Run:  AGENT_TEST_NO_DEPGUARD=1 python3 -m pytest tests/webui/test_v2206_round.py -v
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest


# ── preflight: the both-transports-failed verdict ──────────────────────────

class TestPreflightBothFailed:
    """openai F4 — "The preflight must not infer operational
    availability from configuration alone."""

    @pytest.fixture()
    def sgs_check(self):
        import data_sources.bcb.sgs.fetcher as fetcher
        fetcher.reset_transport_state()
        yield None
        fetcher.reset_transport_state()

    def _check(self):
        from webui.services.preflight import PreflightService
        return PreflightService()._sgs_transport_check()

    def _auto_ok(self, monkeypatch):
        """auto + gate open + nothing suspect — the healthy baseline."""
        import data_sources.bcb.sgs.fetcher as fetcher
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "auto")
        monkeypatch.setattr(fetcher, "_calendar_gate_open", lambda: True)

    def test_both_transports_failed_is_a_fail(self, sgs_check, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        # OData suspect (a 503 led to a fallback) AND the legacy
        # fallback ALSO failed — the sticky book remembers both.
        # [v2.2.0.8] deepseek 6 — FAIL needs BOTH legs down (the odata
        # error stamp too: suspect + a legacy error with odata SERVING
        # is the fallback working, never a both-failed).
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now
            fetcher._transport_state["ok_at"]["legacy"] = now - 10.0
            fetcher._transport_state["error_at"]["odata"] = now
            fetcher._transport_state["ok_at"]["odata"] = now - 10.0
        c = self._check()
        assert c["status"] == "fail"
        assert "DOIS transportes" in c["detail"]

    def test_suspect_legacy_down_but_odata_serving_is_ok(
            self, sgs_check, monkeypatch):
        """[v2.2.0.8] deepseek 6 — the inverted both-failed verdict:
        auto+suspect makes LEGACY the primary; a fresh legacy error
        with the odata hop SERVING (its ok stamp past its error) is
        the fallback WORKING — never the false "os DOIS transportes
        caíram"."""
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now
            fetcher._transport_state["ok_at"]["legacy"] = now - 10.0
            fetcher._transport_state["error_at"]["odata"] = now - 30.0
            fetcher._transport_state["ok_at"]["odata"] = now - 5.0
        c = self._check()
        assert c["status"] == "ok"
        assert "BCData está servindo" in c["detail"]

    def test_suspect_with_a_serving_fallback_stays_ok(self, sgs_check,
                                                       monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            # legacy SERVED after the suspect fired (a serving fallback)
            fetcher._transport_state["ok_at"]["legacy"] = now
            fetcher._transport_state["error_at"]["legacy"] = now - 10.0
        c = self._check()
        assert c["status"] == "ok"
        assert "BCData servindo" in c["detail"]

    def test_a_legacy_success_clears_the_older_error(self, sgs_check,
                                                     monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        self._auto_ok(monkeypatch)
        now = time.time()
        monkeypatch.setattr(fetcher, "_odata_suspect", lambda: True)
        with fetcher._transport_lock:
            fetcher._transport_state["suspect_until"] = now + 3600.0
            fetcher._transport_state["failures"] = 1
            fetcher._transport_state["error_at"]["legacy"] = now - 5.0
            fetcher._transport_state["ok_at"]["legacy"] = now - 1.0
        c = self._check()
        assert c["status"] == "ok"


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


# ── portfolio: the live-eligibility publication guard ──────────────────────

class TestLiveEligibleRace:

    def test_a_mid_walk_mutation_never_publishes_a_stale_memo(
            self, svc):
        """openai F8 — Thread A snapshots at rev N, a sale lands at
        rev N+1 while A walks, A finishes and must NOT publish its
        rev-N walk under the newer generation (the sold/bought ticker
        would stay absent from the live universe until the NEXT
        mutation)."""
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid, ticker="PETR4")["ok"]
        assert _tx(svc, aid, ticker="VALE3", quantity=50,
                  date="2026-01-06")["ok"]
        frozen = svc._live_eligible()
        assert frozen == {"PETR4", "VALE3"}

        # A racing mutation lands MID-walk: the wrapper bumps the live
        # revision while _live_eligible walks its rev-N snapshot.
        orig = svc._replay_for

        def _racing(account_id, txs, rev=None):
            svc._rev += 1          # the sale lands right here
            return orig(account_id, txs, rev=rev)

        svc._live_eligible_cache = None
        svc._replay_for = _racing  # instance attribute wins the lookup
        try:
            out = svc._live_eligible()
            assert out == {"PETR4", "VALE3"}     # the walk itself is fine
            # but the memo was NOT published under the newer rev
            cache = svc._live_eligible_cache
            assert cache is None or cache[0] != svc._rev
        finally:
            svc._replay_for = orig

    def test_the_happy_path_publishes_and_serves_the_memo(self, svc):
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        rev = svc._rev
        svc._live_eligible()
        assert svc._live_eligible_cache is not None
        assert svc._live_eligible_cache[0] == rev
        assert svc._live_eligible() is svc._live_eligible_cache[1]

    def test_the_replay_memo_refuses_a_stale_generation(self, svc):
        """The rev-aware replay: a walk over a rev-N tx list never
        lands in the cache under rev N+1."""
        from tests.webui.conftest import _seed, _tx
        uid, aid = _seed(svc)
        assert _tx(svc, aid)["ok"]
        snap = svc._snapshot()
        acc_txs = [t for t in snap["txs"] if t["account_id"] == aid]
        stale_rev = snap["rev"]
        svc._rev += 1                     # the store moves after the shot
        raw, _ = svc._replay_for(aid, acc_txs, rev=stale_rev)
        assert "PETR4" in raw             # computed fine…
        assert aid not in svc._replay_cache   # …but never published


# ── portfolio: the orphaned meta worker ────────────────────────────────────

class TestMetaWorkerRootGuard:

    def test_a_worker_refuses_to_write_when_the_root_moved(
            self, tmp_path, monkeypatch):
        """openai F10 + mimo's flake theory — the worker captures the
        portfolio path AT SPAWN and the write-back refuses when the
        root moved underneath (an orphaned worker from a previous
        test/config can no longer write into a later generation's
        store)."""
        import webui.services.portfolio as pfmod
        from core.config import cfg
        from tests.webui.conftest import _seed
        monkeypatch.setattr(cfg, "memory_root", str(tmp_path),
                            raising=False)
        real_spawn = pfmod.PortfolioService._spawn_meta_refresh
        # seeding must not auto-spawn workers (the conftest fixture's
        # own discipline — class-level no-op, restored at teardown)
        monkeypatch.setattr(pfmod.PortfolioService, "_spawn_meta_refresh",
                            lambda self, ticker: None)
        monkeypatch.setattr(pfmod.PortfolioService, "_maybe_backfill_meta",
                            lambda self: None)
        svc = pfmod.PortfolioService()
        _seed(svc)

        root2 = tmp_path / "moved"
        root2.mkdir()
        holder = {"path": str(tmp_path)}
        monkeypatch.setattr(pfmod, "_portfolio_path",
                            lambda: holder["path"])

        import threading
        started = threading.Event()
        release = threading.Event()

        def _slow_meta(ticker):
            started.set()
            release.wait(2.0)
            return {"name": "Nome Novo", "sector": "Setor Novo"}

        monkeypatch.setattr(svc, "_fetch_meta", _slow_meta)
        # re-arm the REAL spawn on this instance only (the instance
        # attribute wins over the class-level seeding no-op)
        import types
        svc._spawn_meta_refresh = types.MethodType(real_spawn, svc)
        svc._spawn_meta_refresh("PETR4")
        assert started.wait(1.0)
        holder["path"] = str(root2)        # the root moves mid-flight
        release.set()

        # [v2.2.0.9] G14 — the inflight dedup key is (owned root, ticker)
        def _inflight(tk):
            return any(k[1] == tk for k in svc._meta_inflight)

        for _ in range(200):               # join the daemon worker
            if not _inflight("PETR4"):
                break
            time.sleep(0.01)
        assert not _inflight("PETR4")
        # the write-back never ran: the store's ticker row is untouched
        row = svc._store["tickers"].get("PETR4") or {}
        assert row.get("name") != "Nome Novo"


# ── the fee mirror's remaining deterministic vectors (openai's 3rd
#    v2.2.0.4 priority: "expand deterministic coverage around
#    factor-below-one inplits, exact rights coverage and destination
#    merges") ────────────────────────────────────────────────────────

class TestFeeMirror2206Vectors:
    """The shapes the v2.2.0.4 round did not pin: the EXACT rights
    cover, the factor-below-one inplit onto a SHORT THAT SURVIVES, a
    net-zero merge that only the 1e-9 float guard sees, and several
    corporate actions on the SAME effective date. Every vector rides
    the differential oracle (engine_without − engine_with == mirror)."""

    def _tx(self, i, typ, tk, q, p, fees=0.0, **extra):
        d = {"id": f"t{i}", "seq": i, "type": typ, "ticker": tk,
             "date": f"2026-01-{i + 2:02d}", "quantity": q,
             "price": p, "fees": fees}
        d.update(extra)
        return d

    def _diff(self, txs):
        import math
        from webui.services.portfolio import PortfolioService
        from webui.services.portfolio_perf import _fees_recognized
        svc = PortfolioService.__new__(PortfolioService)
        zeroed = [dict(t, **({"fees": 0.0}
                             if t.get("type") in ("buy", "sell") else {}))
                  for t in txs]
        without = math.fsum(p["realized"] for p in
                           svc._positions_raw(zeroed).values())
        with_fees = math.fsum(p["realized"] for p in
                              svc._positions_raw(txs).values())
        return round(without - with_fees, 2), round(_fees_recognized(txs), 2)

    def test_rights_exactly_equal_to_the_short(self):
        """rights qty == the embedded short: the ENTIRE fee content
        realizes at the cover — nothing survives, nothing double. (The
        inplit leaves the short SURVIVING — 4 long onto −10 → −6;
        the rights then cover the −6 EXACTLY.)"""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10, fees=6),
            self._tx(1, "buy", "SRC", 4, 20, fees=50),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=1.0, new_ticker="TGT"),
            self._tx(3, "corp", "TGT", 6, 0, action="rights", factor=1.0),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 56.0

    def test_factor_below_one_inplit_onto_a_surviving_short(self):
        """factor 0.5 onto a short that does NOT net to zero (the
        destination stays short): the fee content scales with the
        merged pm and the tail trades' differential stays exact."""
        txs = [
            self._tx(0, "sell", "TGT", 10, 10),
            self._tx(1, "buy", "SRC", 8, 20, fees=40),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.5, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 4, 11, fees=5),
            self._tx(4, "sell", "TGT", 5, 14, fees=2),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror

    def test_net_zero_only_the_float_guard_sees_it(self):
        """3 shares × factor 1/3 onto a short of 1: the merged qty is
        ~1.1e-16 — the engine's 1e-9 net-zero guard discards the basis
        (a float residue, not a hand-built zero); the mirror must not
        resurrect the fee content."""
        txs = [
            self._tx(0, "sell", "TGT", 1, 10, fees=3),
            self._tx(1, "buy", "SRC", 3, 30, fees=51),
            self._tx(2, "corp", "SRC", 0, 0, action="inplit",
                     factor=0.3333333333333333, new_ticker="TGT"),
            self._tx(3, "buy", "TGT", 2, 11, fees=4),
            self._tx(4, "sell", "TGT", 2, 12, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror == 8.0

    def test_several_corporate_actions_on_the_same_date(self):
        """two inplits + a rights, all effective on the same date —
        the mirror's day-by-day walk must stay exact (no ordering
        assumptions between same-date actions)."""
        txs = [
            self._tx(0, "sell", "AAA", 10, 10, fees=8),
            self._tx(1, "sell", "BBB", 5, 20),
            self._tx(2, "buy", "S1", 10, 10, fees=30),
            self._tx(3, "buy", "S2", 6, 12, fees=24),
            # all three effective 2026-01-06
            self._tx(4, "corp", "S1", 0, 0, action="inplit", factor=1.0,
                     new_ticker="AAA", date="2026-01-06"),
            self._tx(5, "corp", "S2", 0, 0, action="inplit", factor=1.0,
                     new_ticker="BBB", date="2026-01-06"),
            self._tx(6, "corp", "AAA", 3, 0, action="rights", factor=1.0,
                     date="2026-01-06"),
            self._tx(7, "sell", "BBB", 4, 30, fees=2),
            self._tx(8, "buy", "AAA", 1, 9, fees=1),
        ]
        consumed, mirror = self._diff(txs)
        assert consumed == mirror


# ── the v2.2.0.6 UI pins (the static-asset contract) ─────────────────────

class TestV2206StaticPins:
    """The round's UI surfaces, pinned the way the other rounds pin
    theirs (source-text contracts — the regressions they prevent are
    the exact ones the rounds fixed)."""

    JS = (Path(__file__).resolve().parents[2] / "webui" / "static" /
          "js" / "app.js").read_text(encoding="utf-8")
    CSS = (Path(__file__).resolve().parents[2] / "webui" / "static" /
           "css" / "app.css").read_text(encoding="utf-8")
    BASE = (Path(__file__).resolve().parents[2] / "webui" / "templates" /
            "base.html").read_text(encoding="utf-8")
    DASH = (Path(__file__).resolve().parents[2] / "webui" / "templates" /
            "pages" / "dashboard.html").read_text(encoding="utf-8")

    def test_the_page_grids_module(self):
        import re
        assert "var PageGrids = (function() {" in self.JS
        assert "PageGrids.init();" in self.JS
        # every carteira/macro/mercado/company/tools KPI row rides a
        # view key now (the renderers swap)
        # [v2.2.0.9] 'carteira:conta' is GONE — the user's ask: the five
        # summary KPIs display ONLY on the 👤 user page, the account
        # pages don't repeat them (renderAccountPage has no KPI row)
        for key in ("'carteira:usuario'",
                    "'carteira:caixa'", "'carteira:evolucao'",
                    "'carteira:taxas'", "'carteira:alocacao'",
                    "'carteira:atribuicao'", "'tools:backtest'",
                    "'tools:screener'", "'carteira:usuarios'",
                    "'carteira:contas'"):
            assert key in self.JS, f"view key {key} missing"
        assert "'carteira:conta'" not in self.JS
        # the subtab renderers key on the stable pane id
        assert "PageGrids.kpis(panel.id, data.kpis)" in self.JS
        # the grid CSS: same track feel as the Painel
        assert ".pg-grid" in self.CSS
        assert "grid-auto-rows: var(--pg-row, 38px)" in self.CSS
        # [v2.2.0.7] THE MANAGER IS A PANEL SECTION (the modal retired):
        # base.html ships #sp-sec-grids + the 🔧 opens window.__spOpen
        assert 'id="sp-sec-grids"' in self.BASE
        assert 'id="sp-grids-body"' in self.BASE
        assert 'data-sp-sec="grids"' in self.BASE
        assert "window.__spOpen" in self.JS
        assert "page-grid-modal" not in self.BASE
        # U1 — zero-based pack coords translate at the render boundary
        assert "(p.row + 1) + ' / span '" in self.JS
        assert "(p.col + 1) + ' / span '" in self.JS
        # U2 — the manager checkbox reads the hidden flag
        assert "!!e && !e.hidden" in self.JS
        # U5 — the ResizeObserver recalcs the columns
        assert "ResizeObserver" in self.JS
        # the live drag preview ([v2.2.0.8] the preview rides _live —
        # the direct _layouts write left with it; the snapshot stays
        # the dragstart capture. [v2.2.0.9] G3 — the preview carries
        # the gesture's gid: a commit/cancel answers only its own)
        assert "snapshot: snapshot" in self.JS
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        # [v2.2.0.8] THE 🔧 BUTTON INJECTION IS RETIRED — the 🧩 panel
        # tab is the only door (the old company/subtab/action hosts)
        assert "injectHeaderButton" not in self.JS
        assert "pg-manage-btn" not in self.JS
        assert "subtab-nav" in self.CSS

    def test_the_no_live_ring(self):
        assert ".live-dot.is-nolive" in self.CSS
        assert "Sem cotação ao vivo (Yahoo/TradingView)" in self.JS
        # the macro card wears the twin (SGS series are never live)
        assert "dado síncrono (BCB/fechamento)" in self.JS

    def test_the_global_rename_and_hidden_tabs(self):
        from webui.nav import TABS, default_tab_ids
        by_id = {t["id"]: t for t in TABS}
        assert by_id["settings"]["icon"] == "🛠️"
        assert "sync" not in default_tab_ids()
        assert "settings" not in default_tab_ids()
        # the ids stay in the catalog (stored ui.tabs may name them)
        assert "sync" in by_id and "settings" in by_id
        # the locale: the tab reads "Global", the panel keeps its own
        # name (⚙️ Configurações)
        import json
        for loc, tab, panel in (("pt-BR", "Global", "Configurações"),
                                ("en-US", "Global", "Settings")):
            d = json.loads((Path(__file__).resolve().parents[2] /
                            "webui" / "locales" / f"{loc}.json")
                           .read_text(encoding="utf-8"))
            assert d["nav"]["settings"] == tab
            assert d["nav"]["panel"] == panel
        # the old default upgrades away (a stored copy of the seven)
        import webui.services.settings as st
        assert "ui.tabs" in st._DEFAULT_UPGRADES
        # the panel title carries the ⚙️ emote
        assert "⚙️ {{ t('nav.panel') }}" in self.BASE

    def test_the_theme_and_language_selected_state(self):
        # the dropdowns mark the ACTIVE entry like the accent always did
        assert ("{% if th.id == theme %} is-selected{% endif %}"
                in self.BASE)
        assert ("{% if th.id == theme %} ✓{% endif %}" in self.BASE)
        assert "dropdown-item{% if locale == 'pt-BR' %} is-selected" \
            in self.BASE
        # the lang button shows the emote ONLY
        assert '>🌐</button>' in self.BASE
        assert '.dropdown-item.is-selected' in self.CSS

    def test_the_gerenciar_tabs_and_icons(self):
        # the 🔧 icon: [v2.2.0.9] the header button is RETIRED (the
        # user's ask — 🔧 Gerenciar Painel lives in the ⚙️ panel's
        # rail; the modal left in v2.2.0.7 — the panel's manage
        # section carries the manager + its tab strip)
        assert ">🔧</button>" not in self.DASH
        assert 'id="home-manage-btn"' not in self.DASH
        assert 'id="home-manage-modal"' not in self.DASH
        # the shared tab builder paints BOTH rows + filters BOTH bodies
        assert "['home-manage-subsecs', 'sp-manage-subsecs']" in self.JS
        # [v2.2.0.7] the ✏️ icon editor is REMOVED (the user's ask) —
        # the tabs read the vocabulary read-only
        assert "data-hm-icon" not in self.JS
        assert "hm-icon-edit" not in self.JS
        assert "painel.icons" in self.JS
        assert "[data-hm-body][data-subsec]" in self.CSS
        # the icons flow: the manager's h4s + the page headers read the
        # same vocabulary (watch defaults to 🔎 — the user's example)
        assert "iconFor('watch')" in self.JS
        assert "window._pnlIcons" in self.JS
        assert "'🔎'" in self.JS
        # home.py ships the icons on BOTH payloads
        h = (Path(__file__).resolve().parents[2] / "webui" / "services" /
             "home.py").read_text(encoding="utf-8")
        assert '"icons": _icons_setting()' in h
        assert '"watch": "🔎"' in h

    def test_the_one_kpi_card_system(self):
        import re
        # the four typography variables — the one-edit contract
        assert "--kpi-label-size: 11.5px" in self.CSS
        assert "--kpi-value-size: 15.5px" in self.CSS
        assert "--kpi-value-weight: 600" in self.CSS
        # the home-grid override retired (the base IS the style)
        assert "#home-grid .kpi-card" not in self.CSS
        # every hand-painting renderer wraps the label text (the ones
        # left: valKpisHtml, homeMacroCard, screener — the rest ride
        # PageGrids' own cell builder)
        assert self.JS.count('<span class="kpi-label-txt">') >= 3
