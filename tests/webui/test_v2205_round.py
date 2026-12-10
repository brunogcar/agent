"""tests/webui/test_v2205_round.py — THE SGS-ODATA-READY ROUND.

The user's ask (this round): "this next commit will be to get ready for
this change as we get info from SGS - BCB" — the BCB Comunicado Nº
46.468 (09/12/2026): the new SGS platform + OData service go live
15/12/2026 (https://www3.bcb.gov.br/sgspub/rest/odata); the SOAP
service dies 15/01/2027.

  T1  the 🩺 Diagnóstico sys:sgs check — transport + migration
      countdown, pure local reads (never the network, never a 500);
  T2  the check's honest statuses: auto ok / legacy warn / odata
      pre-live warn / legacy post-sunset FAIL / suspect detail;
  T3  the transport engine pins (auto/odata/legacy + bad env);
  T4  query_engine.search remote merge (local + OData dedup; the
      unavailable note; the not-yet-synced DB keeps searching remote);
  T5  the static pins: catalog constants, fetcher surface, manifest,
      CHANGELOG row, docs (SGS.md migration + the 21620 table fix,
      ARCHITECTURE, ROADMAP residuals, BCB.md).

Run:  .\\venv\\Scripts\\python.exe -m pytest tests/webui/test_v2205_round.py -v
"""

from __future__ import annotations

import httpx
import pytest


# ══════════════════════════════════════════════════════════════════════════
# T1 + T2 — the 🩺 Diagnóstico sys:sgs check
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture()
def sgs_check():
    """A clean preflight SGS check (pristine probe state + no env pin)."""
    import data_sources.bcb.sgs.fetcher as fetcher
    fetcher.reset_transport_state()
    yield None
    fetcher.reset_transport_state()


class TestSgsPreflightCheck:

    def _check(self):
        from webui.services.preflight import PreflightService
        return PreflightService()._sgs_transport_check()

    def test_the_check_exists_in_the_system_group(self, sgs_check, tmp_path):
        from webui.services.preflight import PreflightService
        svc = PreflightService()
        checks = svc._system_checks(tmp_path)
        ids = [c["id"] for c in checks]
        assert "sys:sgs" in ids
        c = next(x for x in checks if x["id"] == "sys:sgs")
        assert c["label"] == "BCB SGS — transporte (OData)"
        assert c["status"] in ("ok", "warn", "fail")

    def test_auto_reports_the_countdown(self, sgs_check, monkeypatch):
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        c = self._check()
        # The countdown is honest whichever side of 15/12 the clock sits.
        assert ("plataforma OData em" in c["detail"]
                or "OData no ar" in c["detail"])
        assert "2027-01-15" in c["detail"]  # the SOAP sunset always shows
        assert c["status"] == "ok"

    def test_the_check_never_touches_the_network(self, sgs_check, monkeypatch):
        def _boom(*a, **kw):
            raise AssertionError("sys:sgs must stay offline")
        monkeypatch.setattr(httpx, "get", _boom)
        c = self._check()
        assert c["status"] in ("ok", "warn", "fail")  # it answered anyway

    def test_legacy_pinned_warns_before_the_sunset(self, sgs_check,
                                                   monkeypatch):
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        c = self._check()
        assert c["status"] == "warn"
        assert "AGENT_SGS_TRANSPORT=auto" in (c.get("hint") or "")

    def test_legacy_pinned_after_the_sunset_stays_a_warn(self, sgs_check,
                                                          monkeypatch):
        import data_sources.bcb.sgs.catalog as cat
        import data_sources.bcb.sgs.fetcher as fetcher
        # [v2.2.0.6] openai F5 — the January 15 SOAP sunset does NOT
        # declare the BCData REST facade dead (this project never spoke
        # SOAP; BCData has no announced sunset). The old FAIL was an
        # unsupported conclusion: a pinned legacy after the sunset stays
        # a WARN with the honest reading until BCB announces BCData's
        # own retirement (the ROADMAP owns that future contract).
        # The calendar flips past BOTH dates — the check reads the
        # constants fresh on every call (catalog is the source of
        # truth; the fetcher's own import needs the twin).
        monkeypatch.setattr(cat, "ODATA_LIVE_DATE", "2000-01-01")
        monkeypatch.setattr(cat, "SOAP_SUNSET_DATE", "2000-01-02")
        monkeypatch.setattr(fetcher, "ODATA_LIVE_DATE", "2000-01-01")
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        c = self._check()
        assert c["status"] == "warn"
        assert "SEM prazo anunciado" in c["detail"]

    def test_odata_pinned_pre_live_warns_with_the_date(self, sgs_check,
                                                        monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        # pin the calendar BEFORE the live date regardless of wall clock
        monkeypatch.setattr(fetcher, "_calendar_gate_open", lambda: False)
        monkeypatch.setattr(
            "webui.services.preflight.datetime", __import__("datetime").datetime)
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "ODATA_LIVE_DATE", "2999-01-01")
        monkeypatch.setattr(cat, "SOAP_SUNSET_DATE", "2999-02-01")
        monkeypatch.setattr(fetcher, "ODATA_LIVE_DATE", "2999-01-01")
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        c = self._check()
        assert c["status"] == "warn"
        assert "só entra no ar" in c["detail"]

    def test_suspect_state_shows_in_the_detail(self, sgs_check, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
        fetcher._mark_odata_suspect()
        c = self._check()
        assert "suspeito" in c["detail"] and "1 falha" in c["detail"]
        assert c["status"] == "ok"  # auto + fallback is healthy

    def test_a_broken_module_is_a_fail_never_a_500(self, sgs_check,
                                                    monkeypatch):
        import webui.services.preflight as pf
        real_import = __import__

        def _broken_import(name, *a, **kw):
            if "data_sources.bcb.sgs" in name:
                raise ImportError("simulated breakage")
            return real_import(name, *a, **kw)

        monkeypatch.setattr("builtins.__import__", _broken_import)
        c = pf.PreflightService()._sgs_transport_check()
        assert c["status"] == "fail"
        assert "indisponível" in c["detail"]


# ══════════════════════════════════════════════════════════════════════════
# T3 — the transport engine pins (webui-facing surface)
# ══════════════════════════════════════════════════════════════════════════

class TestTransportSurface:

    def test_env_pins_and_forgives_typos(self, monkeypatch):
        import data_sources.bcb.sgs.fetcher as fetcher
        fetcher.reset_transport_state()
        for mode in ("auto", "odata", "legacy"):
            monkeypatch.setenv("AGENT_SGS_TRANSPORT", mode)
            assert fetcher.transport_mode() == mode
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "SOAP?")
        assert fetcher.transport_mode() == "auto"

    def test_catalog_carries_the_migration_calendar(self):
        import data_sources.bcb.sgs.catalog as cat
        assert cat.ODATA_BASE == ("https://www3.bcb.gov.br/sgspub/rest/odata")
        assert cat.ODATA_LIVE_DATE == "2026-12-15"    # Comunicado 46.468
        assert cat.SOAP_SUNSET_DATE == "2027-01-15"   # Comunicado 46.468
        assert cat.LEGACY_WINDOW_YEARS == 10           # the 26/03/2025 cap
        assert cat.LEGACY_LAST_MAX == 20

    def test_url_builders_shape_both_transports(self):
        import data_sources.bcb.sgs.catalog as cat
        assert (cat.series_url(11)
                == "https://api.bcb.gov.br/dados/serie/bcdata.sgs.11/dados")
        assert (cat.odata_values_url(11)
                == "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/valores")
        assert (cat.odata_last_url(11, 5)
                == "https://www3.bcb.gov.br/sgspub/rest/odata/sgs/11/"
                   "valores/ultimos/5")
        assert cat.odata_search_url() == cat.ODATA_BASE + "/sgs"


# ══════════════════════════════════════════════════════════════════════════
# T4 — query_engine.search remote merge
# ══════════════════════════════════════════════════════════════════════════

class TestSearchRemoteMerge:

    def _sgs_db(self, tmp_path, monkeypatch):
        """A temp sgs.db with the 12-series catalog (search reads it)."""
        import sqlite3
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "bcb_data_dir", lambda: tmp_path)
        conn = sqlite3.connect(str(tmp_path / "sgs.db"))
        cat.ensure_schema(conn)
        conn.close()
        return tmp_path

    def test_remote_merge_dedups_by_code(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {
                "status": "ok", "count": 2, "transport": "odata",
                "series": [
                    {"code": 11, "name": "Selic (BCB remota)"},   # dup local
                    {"code": 20748, "name": "Taxa média de empréstimos",
                     "frequency": "mensal"},
                ]})
        r = q.search("Selic", remote=True)
        assert r["status"] == "ok"
        codes = [s["code"] for s in r["series"]]
        assert codes.count(11) == 1            # local won, remote dup dropped
        assert 20748 in codes                   # the remote-only find joined
        remote_row = next(s for s in r["series"] if s["code"] == 20748)
        assert remote_row["category"] == "BCB (remota)"

    def test_remote_unavailable_keeps_the_local_answer(self, tmp_path,
                                                        monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {"status": "unavailable",
                                     "error": "pré-15/12"})
        r = q.search("Selic", remote=True)
        assert r["status"] == "ok" and r["count"] >= 1
        assert r["remote"]["status"] == "unavailable"

    def test_not_yet_synced_db_still_searches_remote(self, tmp_path,
                                                      monkeypatch):
        # The [v2.2.0.5] door: remote search does not need a local DB.
        import data_sources.bcb.sgs.catalog as cat
        monkeypatch.setattr(cat, "bcb_data_dir",
                            lambda: tmp_path)  # no sgs.db in there
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {
                "status": "ok", "count": 1, "transport": "odata",
                "series": [{"code": 21620, "name": "EUR/BRL"}]})
        r = q.search("euro", remote=True)
        assert r["status"] == "ok"
        assert [s["code"] for s in r["series"]] == [21620]

    def test_local_only_search_is_unchanged(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import query_engine as q
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: pytest.fail("remote must not be called"))
        r = q.search("Selic")
        assert r["status"] == "ok" and r["count"] >= 1
        assert "remote" not in r  # the legacy payload shape is untouched

    def test_route_dispatch_passes_remote_through(self, tmp_path, monkeypatch):
        self._sgs_db(tmp_path, monkeypatch)
        from data_sources.bcb.sgs import route
        monkeypatch.setattr(
            "data_sources.bcb.sgs.fetcher.search_remote",
            lambda query, limit=20: {"status": "unavailable",
                                     "error": "x"})
        r = route("search", query="Selic", remote=True)
        assert r["status"] == "ok" and "remote" in r


# ══════════════════════════════════════════════════════════════════════════
# T5 — the static pins (docs + manifest + changelog)
# ══════════════════════════════════════════════════════════════════════════

class TestStaticPins:

    def test_sgs_doc_carries_the_migration_and_the_21620_fix(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "data_sources" / "bcb" / "SGS.md").read_text(
                   encoding="utf-8")
        assert "46.468" in doc
        assert "sgspub/rest/odata" in doc
        assert "AGENT_SGS_TRANSPORT" in doc
        # the stale 24369 row never comes back (21620 replaced it in
        # v2.1.3; the doc table had missed the swap)
        assert "| 24369 |" not in doc
        assert "| 21620 |" in doc

    def test_architecture_doc_carries_the_transport_design(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "data_sources" / "bcb" / "sgs"
               / "ARCHITECTURE.md").read_text(encoding="utf-8")
        assert "dual-transport" in doc
        assert "suspect" in doc and "calendar-gated" in doc

    def test_roadmap_registers_the_odata_residuals(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "ROADMAP.md").read_text(encoding="utf-8")
        assert "OData cutover" in doc
        assert "OData catalog search in the UI" in doc

    def test_changelog_row_exists_and_stays_short(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "CHANGELOG.md").read_text(encoding="utf-8")
        row = next((ln for ln in doc.splitlines()
                    if ln.startswith("| **v2.2.0.5**")), "")
        assert row, "v2.2.0.5 row missing"
        assert len(row) < 500
        assert "SGS-ODATA-READY" in row

    def test_manifest_declares_both_transports(self):
        from data_sources.bcb.sgs import MANIFEST
        src = MANIFEST["source"]
        assert "OData" in src and "BCData" in src
        search = MANIFEST["modes"]["search"]
        assert "remote" in search["params"]
        assert any('"remote":true' in ex for ex in search["examples"])

    def test_preflight_doc_row_mentions_sys_sgs(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "webui" / "ARCHITECTURE.md").read_text(
                   encoding="utf-8")
        assert "sys:sgs" in doc


# ══════════════════════════════════════════════════════════════════════════
# T6 — THE DETERMINISM ROUND (the reload identity + the singleton reset)
# ══════════════════════════════════════════════════════════════════════════

class TestReloadIdentity:

    def _store(self, name: str) -> dict:
        return {"users": [{"id": "u1", "name": name}],
                "accounts": [{"id": "acc1", "user_id": "u1", "name": "P",
                              "broker": "X"}],
                "txs": [], "watchlist": [], "tickers": {}, "notas": [],
                "alerts": [], "funds": [], "recurrences": [],
                "ir_darf_payments": [], "ir_receipts": {}, "settings": {},
                "layout": {}, "goals": {}, "version": 2}

    def test_same_mtime_different_file_still_reloads(self, tmp_path,
                                                      monkeypatch):
        """THE wandering-flake class kill: on a 1ms-mtime filesystem two
        DIFFERENT files can carry the very same mtime — a mtime-only
        reload identity skipped a genuinely new store (the singleton
        served the previous root's book). The identity is (path, mtime)
        now: same mtime + different path ⇒ RELOAD."""
        import json
        import webui.services.portfolio as pfmod
        from core.config import cfg

        a = tmp_path / "rootA"; b = tmp_path / "rootB"
        a.mkdir(); b.mkdir()
        (a / "webui_portfolio.json").write_text(
            json.dumps(self._store("Ana")), encoding="utf-8")
        (b / "webui_portfolio.json").write_text(
            json.dumps(self._store("Bruno")), encoding="utf-8")
        # force the SAME st_mtime_ns on both files (the collision is
        # real on 1ms filesystems — here it is pinned by hand)
        same_ns = 1796854994000000000
        import os
        for f in (a / "webui_portfolio.json", b / "webui_portfolio.json"):
            os.utime(f, ns=(same_ns, same_ns))
        assert (a / "webui_portfolio.json").stat().st_mtime_ns == \
               (b / "webui_portfolio.json").stat().st_mtime_ns

        svc = pfmod.PortfolioService()
        monkeypatch.setattr(cfg, "memory_root", str(a), raising=False)
        names_a = [u["name"] for u in svc._snapshot()["users"]]
        monkeypatch.setattr(cfg, "memory_root", str(b), raising=False)
        names_b = [u["name"] for u in svc._snapshot()["users"]]
        assert names_a == ["Ana"]
        assert names_b == ["Bruno"]      # same mtime, new path ⇒ reload

    def test_settings_same_mtime_different_file_still_reloads(self, tmp_path,
                                                                monkeypatch):
        """The settings store got the same (path, mtime) identity."""
        import os
        import webui.services.settings as stmod
        from core.config import cfg

        a = tmp_path / "rA"; b = tmp_path / "rB"
        a.mkdir(); b.mkdir()
        (a / "webui_settings.json").write_text(
            '{"sync.stale_hours": 11}', encoding="utf-8")
        (b / "webui_settings.json").write_text(
            '{"sync.stale_hours": 22}', encoding="utf-8")
        same_ns = 1796854994000000000
        for f in (a / "webui_settings.json", b / "webui_settings.json"):
            os.utime(f, ns=(same_ns, same_ns))

        svc = stmod.SettingsService()
        monkeypatch.setattr(cfg, "memory_root", str(a), raising=False)
        v_a = svc.get("sync.stale_hours")
        monkeypatch.setattr(cfg, "memory_root", str(b), raising=False)
        v_b = svc.get("sync.stale_hours")
        assert v_a == 11 and v_b == 22

    def test_the_singleton_starts_every_test_pristine(self):
        """The autouse conftest reset: within THIS test the process-wide
        singleton carries no previous test's book (empty store, no
        identity, replay memo clearable by a fresh rev)."""
        import webui.services.portfolio as pfmod
        sing = pfmod._portfolio_service
        assert sing._store["users"] == []
        assert sing._store["txs"] == []
        assert sing._loaded_mtime is None
        assert sing._loaded_path is None
        # [v2.2.0.10] the disarm is the instance no-op + the path-scoped
        # identity reset (the old boolean once-flag was replaced by
        # _meta_backfill_done_for — the root-isolation sweep)
        assert callable(sing._maybe_backfill_meta)  # never spawns in suite
        assert sing._meta_backfill_done_for is None
        assert callable(sing._spawn_meta_refresh)  # the no-op is armed
