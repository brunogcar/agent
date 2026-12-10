"""tests/webui/test_v2207_round.py — [v2.2.0.7] the grids-rework +
review-hardening round (the user's reports + openai U1–U10 + mistral
1–5 + openai F1–F6, the combined d1b8de63 review).

  FETCHER   a not_found fallback never poisons the health book; a 500
            earns the suspect cooldown; the transport reset clears the
            FETCH CACHE (the wandering-flake theory); a malformed
            ODATA_LIVE_DATE fails CLOSED; the tzdb fallback is
            Brasília's own fixed UTC−3, not the host's clock; a
            definitive not_found stamps the transport's SUCCESS.
  PREFLIGHT a pinned odata with a recorded failure WARNs (never a green
            OK off the launch date alone).
  PORTFOLIO every snapshot-based _replay_for caller passes rev=; the
            meta worker's reload AND save ride the captured root.
  SETTINGS  a PermissionError keeps the last good values + latches
            (never blanks the in-memory settings); a deleted file
            HEALS a stale latch.
  UI        the +1 CSS-line fix, the manager-as-panel, the rich
            user/account cards, the Lucro coloring, the ♻️ reset.

Run:  AGENT_TEST_NO_DEPGUARD=1 python3 -m pytest tests/webui/test_v2207_round.py -v
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


# ── fetcher: the health book ───────────────────────────────────────────────

class TestFetcherHealthBook:
    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        f.clear_cache()
        f.reset_transport_state()
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        yield
        f.clear_cache()
        f.reset_transport_state()

    def test_a_not_found_fallback_never_stamps_a_failure(self, monkeypatch):
        """mistral 1 — a definitive not_found from the fallback is a
        VERDICT, not a failure: the old stamp poisoned error_at and the
        suspect+legacy-error pair fired a FALSE "os DOIS transportes
        caíram" while the fallback was serving fine."""
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        from tests.data_sources.bcb.sgs.test_fetcher_odata import FakeResp

        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        # odata 503 (suspect) + legacy not_found (a typo'd series)
        class _Seq:
            def __init__(self):
                self.n = 0

            def __call__(self, url, params=None, headers=None,
                         timeout=None, follow_redirects=None):
                self.n += 1
                if self.n == 1:
                    r = FakeResp({}, 503)
                    raise httpx.HTTPStatusError(
                        "503", request=None, response=None)
                return FakeResp("Value(s) not found")

        seq = _Seq()
        monkeypatch.setattr(f.httpx, "get", seq)
        r = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"
        st = f.transport_status()
        # the fallback ANSWERED (its ok stamp moved) — never errored
        assert st["ok_at"]["legacy"] > 0.0
        assert st["error_at"]["legacy"] == 0.0
        # and the preflight reads it as SERVING (not both-down)
        assert st["suspect"] is True

    def test_preflight_suspect_plus_serving_fallback_stays_ok(
            self, monkeypatch):
        """the end-to-end of mistral 1: suspect + the not_found fallback
        above = the panel stays honest (OK/WARN — never the false
        FAIL)."""
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "auto")
        now = time.time()
        with f._transport_lock:
            f._transport_state["suspect_until"] = now + 3600.0
            f._transport_state["failures"] = 1
            f._transport_state["ok_at"]["legacy"] = now      # served
            f._transport_state["error_at"]["legacy"] = now - 10.0
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"
        assert "BCData servindo" in c["detail"]

    def test_500_earns_the_suspect_cooldown(self, monkeypatch):
        """mistral 2 — a server-side 5xx is a dead service: the fallback
        marks OData suspect so the next hour's fetches skip the dead
        hop (a persistent 500 used to pay BOTH hops on every call)."""
        import data_sources.bcb.sgs.fetcher as f
        import httpx
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP, LEGACY_ROWS)

        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        fake = FakeHTTP([({}, 500), LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"
        assert f.transport_status()["suspect"] is True

    def test_the_transport_reset_clears_the_fetch_cache(self):
        """mistral 3 — the module cache survived every determinism sweep
        (keyed on nothing test-local): reset_transport_state clears it
        too, so a test that fetched against root A can never serve root
        B's answer inside the TTL."""
        import data_sources.bcb.sgs.fetcher as f
        f._cache["series:11:x:y:auto"] = ({"status": "ok"}, time.time())
        assert f._cache
        f.reset_transport_state()
        assert not f._cache

    def test_a_malformed_live_date_fails_closed(self, monkeypatch, capsys):
        """mistral 4 — a typo'd constant must not burn the guaranteed
        404 on every auto fetch pre-migration: the gate stays CLOSED
        (legacy) with the stderr warning."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "ODATA_LIVE_DATE", "2026-13-99")
        assert f._calendar_gate_open() is False
        assert "ilegal" in capsys.readouterr().err

    def test_the_tzdb_fallback_is_brasilia_fixed_offset(self, monkeypatch):
        """openai F1 — a missing tz database falls back to UTC−3 (Brazil
        has had no DST since 2019), never the HOST's own clock (a US
        Pacific host could open the gate hours LATE)."""
        import data_sources.bcb.sgs.fetcher as f

        class _NoZone:
            def find_module(self, name, path=None):
                return self if name == "zoneinfo" else None

            def load_module(self, name):
                raise ImportError("no tzdb")

        import builtins
        real_import = builtins.__import__

        def _blocked(name, *a, **k):
            if name == "zoneinfo":
                raise ImportError("no tzdb")
            return real_import(name, *a, **k)

        monkeypatch.setattr(builtins, "__import__", _blocked)
        # 2026-12-15 01:00 UTC == 2026-12-14 22:00 in São Paulo — the
        # fixed-offset fallback answers the BRASÍLIA date
        from datetime import datetime, timezone

        class _Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                base = datetime(2026, 12, 15, 1, 0, 0,
                                tzinfo=timezone.utc)
                return base

        monkeypatch.setattr(f, "datetime", _Frozen)
        assert str(f.brazil_today()) == "2026-12-14"

    def test_a_definitive_not_found_stamps_the_transport_success(
            self, monkeypatch):
        """openai F2 — a positively identified BCB not-found answer
        proves the endpoint served: the ok stamp moves so a later
        suspect-primary can never read "both transports down"."""
        import data_sources.bcb.sgs.fetcher as f
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        from tests.data_sources.bcb.sgs.test_fetcher_odata import (
            FakeHTTP)

        fake = FakeHTTP(["Value(s) not found"])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(999, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"
        # the transport that ANSWERED (odata, the gate-open pick) got
        # its success stamp — the endpoint served a definitive verdict
        assert f.transport_status()["ok_at"]["odata"] > 0.0


# ── preflight: the pinned-transport health ────────────────────────────────

class TestPinnedOdataHealth:
    @pytest.fixture(autouse=True)
    def _clean(self):
        import data_sources.bcb.sgs.fetcher as f
        f.reset_transport_state()
        yield
        f.reset_transport_state()

    def test_a_pinned_odata_with_a_recorded_failure_warns(self, monkeypatch):
        """openai F3 — the branch used to answer OK purely from the
        calendar; a recorded odata FAILURE newer than its last success
        is an observation the diagnostic must carry."""
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        now = time.time()
        with f._transport_lock:
            f._transport_state["error_at"]["odata"] = now
            f._transport_state["ok_at"]["odata"] = now - 10.0
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "warn"
        assert "FALHOU" in c["detail"]

    def test_a_pinned_odata_with_no_failures_stays_ok(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as f
        from webui.services.preflight import PreflightService
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        monkeypatch.setattr(f, "_calendar_gate_open", lambda: True)
        c = PreflightService()._sgs_transport_check()
        assert c["status"] == "ok"


# ── portfolio: the revision propagation + the worker root ────────────────

class TestRevisionPropagation:
    """openai F4 — every snapshot-based _replay_for caller passes the
    snapshot's own rev (source-pinned: the default self._rev read
    could publish a rev-N walk under rev N+1 — the F8 class through
    another door)."""

    def test_every_snapshot_caller_passes_the_rev(self):
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        # the snapshot-based call sites
        for needle in (
            'self._replay_for(aid, txs, rev=snap["rev"])[1]',
            'self._replay_for(\n                acc["id"], acc_txs, rev=snap["rev"])',
            'self._replay_for(\n                acc["id"], txs, rev=snap["rev"])[0]',
            'rev=snap["rev"])[0]\n            cost_parts',
        ):
            assert needle in src, f"missing rev= caller: {needle[:50]}"
        # the perf module's five sites
        perf = (REPO / "webui" / "services" / "portfolio_perf.py"
                ).read_text(encoding="utf-8")
        assert perf.count('rev=snap["rev"])') >= 5

    def test_the_worker_save_rides_the_captured_root(self):
        """openai F6 — the worker's reload AND save take the captured
        path (the TOCTOU window between the guard and the write)."""
        src = (REPO / "webui" / "services" / "portfolio.py"
               ).read_text(encoding="utf-8")
        assert "self._maybe_reload(origin_path)" in src
        assert "self._save(origin_path)" in src
        assert "def _save(self, path: Path | None = None)" in src
        assert "def _maybe_reload(self, path: Path | None = None)" in src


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


# ── the v2.2.0.7 UI pins ───────────────────────────────────────────────────

class TestV2207UiPins:
    JS = (REPO / "webui" / "static" / "js" / "app.js"
          ).read_text(encoding="utf-8")
    CSS = (REPO / "webui" / "static" / "css" / "app.css"
          ).read_text(encoding="utf-8")
    BASE = (REPO / "webui" / "templates" / "base.html"
            ).read_text(encoding="utf-8")

    def test_the_grid_line_fix_and_the_live_preview(self):
        # U1 — the render boundary translates zero-based → CSS lines
        assert "(p.row + 1) + ' / span '" in self.JS
        assert "(p.col + 1) + ' / span '" in self.JS
        # [v2.2.0.8] deepseek 2 — the ABSENCE check that actually
        # answers the question: no raw zero-based p.row/p.col CSS write
        # survives anywhere (the old replace-then-literal was a
        # tautology — a differently-phrased raw write passed it).
        import re
        stripped = self.JS.replace("(p.row + 1) + ' / span '", "") \
                           .replace("(p.col + 1) + ' / span '", "")
        assert not re.search(
            r"grid(Row|Column)\s*=\s*p\.(row|col)\b", stripped)
        # ONE translated write (applyGrid) serves the apply AND the
        # _live preview path now — the dragover repaint goes through
        # applyGrid, never its own gridRow write.
        assert self.JS.count("(p.row + 1)") >= 1
        # the LIVE drag preview ([v2.2.0.8] via _live — a COPY, never a
        # direct _layouts write) + the drop commits through the gate.
        # [v2.2.0.9] G3 — the preview carries the gesture's gid and
        # the drop commits only its OWN preview + the dragged card's
        # dirty id (G2)
        assert "_live = { key: _drag.key, entries: entries, gid: _drag.gid };" \
            in self.JS
        assert "_live = { key: _rs.key, entries: _rs.entries, gid: _rs.gid };" \
            in self.JS
        assert "_drag.dropped = true" in self.JS
        assert "setEntries(d.key, entries, [d.id])" in self.JS
        # U4 — the pitch counts the gap
        assert "ROW_H + GAP" in self.JS
        # U3 — the load gate (pending until the settings GET lands)
        assert "_pending[key] = entries" in self.JS
        assert "_loadFailed" in self.JS

    def test_the_manager_is_a_panel_section(self):
        # base.html ships the section; the 🔧 opens window.__spOpen
        assert 'id="sp-sec-grids"' in self.BASE
        assert 'id="sp-grids-body"' in self.BASE
        assert 'data-sp-sec="grids"' in self.BASE
        assert "window.__spOpen" in self.JS
        assert "window.__spOpen('manage')" in self.JS
        # the manager lists only the VISIBLE views (per-tab scoping)
        assert "function visibleViews()" in self.JS
        assert "offsetParent !== null" in self.JS
        # the modals are retired
        assert "page-grid-modal" not in self.BASE
        dash = (REPO / "webui" / "templates" / "pages" / "dashboard.html"
                ).read_text(encoding="utf-8")
        assert "home-manage-modal" not in dash

    def test_the_pencil_editor_is_gone(self):
        assert "data-hm-icon" not in self.JS
        assert "hm-icon-edit" not in self.JS
        assert ".hm-icon-edit" not in self.CSS

    def test_the_rich_user_account_cards(self):
        # the users + accounts walls ride PageGrids at the 📊 ticker
        # size (2 cols × 3 rows) — the user's ask that shipped wrong
        assert "'carteira:usuarios'" in self.JS
        assert "'carteira:contas'" in self.JS
        assert "width: 'medium', height: 3" in self.JS
        # the Lucro coloring: green positive (no plus), red negative
        assert "function statCellSigned" in self.JS
        assert "statCellSigned('Lucro não realizado'" in self.JS
        assert self.JS.count("statCellSigned('Lucro não realizado'") == 2
        # the rich-card chrome (the grip strip)
        assert ".pg-item.pg-rich" in self.CSS

    def test_the_global_reset_action(self):
        # the ♻️ Restaurar grids row on 🛠️ Global (page.grids only —
        # the Painel's own layout is a different key and stays)
        assert "sp-grids-reset-row" in self.JS
        assert "'page.grids': {}" in self.JS
        assert "não afeta o Painel" in self.JS

    def test_provmensal_rides_the_grid(self):
        # openai U7 — the one missed surface
        assert "company:prov-mensal-" in self.JS

    def test_the_panel_aria_name_matches_its_title(self):
        # openai U10 — the aside reads nav.panel (Configurações), not
        # the renamed tab (Global)
        assert "aria-label=\"{{ t('nav.panel') }} — painel lateral\"" \
            in self.BASE
