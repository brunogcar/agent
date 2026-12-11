"""tests/data_sources/bcb/sgs/test_fetcher_odata.py — [v2.2.0.5] the
dual-transport fetcher (the OData migration round).

BCB Comunicado Nº 46.468 (09/12/2026): the new SGS platform + OData
service go live 15/12/2026; SOAP dies 15/01/2027. The fetcher carries
BOTH transports behind one contract. These tests pin the policy with
fully mocked HTTP (no network — the same FakeResp walk the other
fetcher tests use):

  PICKING   auto pre-live -> legacy; pinned modes pin; bad env -> auto
  ODATA     URL shape ($format literal), wrapper/ISO/numeric parsing,
            404 -> suspect + one legacy fallback, suspect cooldown,
            reverse hop (legacy fail -> odata), error objects,
            not_found is final, shape surprises
  SPLITTING 22y window -> 3 contiguous chunks; merged + deduped
  CACHE     default-window fetch caches under the CALLER's key
  SEARCH    @nome remote search: gate, pin, parse, unwrap, failure
  STATUS    transport_status() reads state, never the network

Run:  python3 -m pytest tests/data_sources/bcb/sgs/test_fetcher_odata.py -v
"""
from __future__ import annotations

import time

import httpx
import pytest

import data_sources.bcb.sgs.fetcher as f
from data_sources.bcb.sgs import catalog


# ── the mock HTTP layer ─────────────────────────────────────────────────────

class FakeResp:
    """A minimal httpx.Response stand-in (json + raise_for_status).

    [v2.2.0.13] the interface grew with the redirect-fenced nextLink
    hop: ``has_redirect_location`` (False — the fake never redirects),
    ``headers`` and ``url`` (the hop's Location inspection reads
    them; the fields model the real httpx.Response contract)."""

    def __init__(self, payload, status: int = 200):
        self._payload = payload
        self.status_code = status
        self.has_redirect_location = False
        self.headers: dict = {}
        self.url = ""

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}", request=None, response=None)

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON body")
        return self._payload


class FakeHTTP:
    """Replays a scripted list of (payload[, status]) responses, recording
    every URL + params it saw. Any extra call -> AssertionError."""

    def __init__(self, script):
        self.script = list(script)
        self.calls: list[tuple[str, dict | None]] = []

    def __call__(self, url, params=None, headers=None, timeout=None,
                 follow_redirects=None):
        self.calls.append((url, dict(params) if params else None))
        if not self.script:
            raise AssertionError(f"unexpected HTTP call: {url}")
        step = self.script.pop(0)
        return FakeResp(*step) if isinstance(step, tuple) else FakeResp(step)


@pytest.fixture(autouse=True)
def _clean_transport(monkeypatch):
    """Every test starts from a pristine cache + probe state; the env
    pin is removed so test order never leaks."""
    f.clear_cache()
    f.reset_transport_state()
    monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
    yield
    f.clear_cache()
    f.reset_transport_state()


LEGACY_ROWS = [
    {"data": "01/01/2026", "valor": "0.05"},
    {"data": "02/01/2026", "valor": "0.06"},
]
ODATA_WRAPPER = {"value": [
    {"data": "2026-01-01", "valor": 0.05},
    {"data": "2026-01-02", "valor": 0.06},
]}


def _gate_open(monkeypatch, flag: bool = True):
    monkeypatch.setattr(f, "_calendar_gate_open", lambda: flag)


# ── picking ────────────────────────────────────────────────────────────────

class TestTransportPicking:

    def test_auto_pre_live_picks_legacy_without_burning_a_404(self, monkeypatch):
        # Today is pre-15/12/2026 (the repo's clock contract) — but the
        # test must not depend on the wall clock: force BOTH branches.
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"
        assert len(fake.calls) == 1
        assert "api.bcb.gov.br" in fake.calls[0][0]

    def test_auto_post_gate_picks_odata_first(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "odata"
        assert "sgs/11/valores" in fake.calls[0][0]

    @pytest.mark.parametrize("mode", ["odata", "legacy"])
    def test_pinned_modes_pin(self, monkeypatch, mode):
        _gate_open(monkeypatch, False)  # even with the gate closed
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", mode)
        assert f._pick_transport() == mode

    def test_bad_env_falls_back_to_auto(self, monkeypatch):
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "soap-ish")
        assert f.transport_mode() == "auto"

    def test_suspect_odata_sends_auto_to_legacy(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f, "_odata_suspect", lambda: True)
        assert f._pick_transport() == "legacy"


# ── the odata walk ────────────────────────────────────────────────────────

class TestODataFetch:

    def test_url_shape_the_dollar_stays_literal(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", fake)
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        url = fake.calls[0][0]
        assert url == (f"{catalog.ODATA_BASE}/sgs/11/valores"
                      "?dataInicial=01%2F01%2F2026"
                      "&dataFinal=31%2F01%2F2026&$format=json"), url

    def test_wrapper_iso_dates_and_numeric_values_normalize(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([ODATA_WRAPPER]))
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["count"] == 2
        assert r["observations"][0] == {"ref_date": "2026-01-01",
                                        "value": 0.05}

    def test_legacy_bare_list_still_parses_the_pre_migration_way(self, monkeypatch):
        _gate_open(monkeypatch, False)
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([LEGACY_ROWS]))
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["count"] == 2
        assert r["observations"][0]["ref_date"] == "2026-01-01"

    def test_odata_404_falls_back_once_and_marks_suspect(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([(None, 404), LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"
        st = f.transport_status()
        assert st["suspect"] and st["failures"] == 1
        assert st["last_transport"] == "legacy"
        # …and the NEXT call skips the dead odata entirely
        fake2 = FakeHTTP([LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake2)
        f.clear_cache()
        r2 = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r2["transport"] == "legacy" and len(fake2.calls) == 1

    def test_the_cooldown_re_probes_odata(self, monkeypatch):
        _gate_open(monkeypatch, True)
        f._mark_odata_suspect()
        # expire the cooldown like an hour would
        with f._transport_lock:
            f._transport_state["suspect_until"] = time.time() - 1
        assert f._pick_transport() == "odata"

    def test_reverse_hop_legacy_failure_retries_odata(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f, "_odata_suspect", lambda: True)  # legacy pick
        fake = FakeHTTP([(None, 500), ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "odata"

    def test_no_reverse_hop_before_the_platform_exists(self, monkeypatch):
        _gate_open(monkeypatch, False)
        monkeypatch.setattr(f, "_odata_suspect", lambda: True)
        fake = FakeHTTP([(None, 503)])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "error"  # odata 404s would be certain
        assert len(fake.calls) == 1

    def test_pinned_odata_error_is_an_error_no_fallback(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        fake = FakeHTTP([(None, 404)])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "error" and len(fake.calls) == 1

    def test_odata_error_object_routes_to_the_fallback(self, monkeypatch):
        # HTTP 200 + {"error": {...}} — a service error, not a missing
        # series; auto mode gives it one legacy chance.
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"error": {"code": "500", "message": "boom"}},
                          LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"

    def test_not_found_is_final_neither_transport_retries(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP(['Value(s) not found with ...'])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(99999, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"
        assert len(fake.calls) == 1  # no fallback burned on a dead series

    def test_odata_shape_surprise_falls_back_in_auto(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"totally": "unexpected"}, LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"


# ── window splitting (the legacy 10y cap) ─────────────────────────────────

class TestWindowSplitting:

    def test_wide_windows_split_into_contiguous_chunks(self):
        chunks = f._window_chunks("2005-01-01", "2026-12-09")
        assert len(chunks) == 3
        # contiguous: no day lost, no overlap
        starts = [c[0] for c in chunks]
        ends = [c[1] for c in chunks]
        assert starts[0] == "2005-01-01" and ends[-1] == "2026-12-09"
        for i in range(1, len(chunks)):
            from datetime import date, timedelta
            prev_end = date.fromisoformat(ends[i - 1])
            cur_start = date.fromisoformat(starts[i])
            assert cur_start == prev_end + timedelta(days=1)

    def test_common_windows_never_split(self):
        assert len(f._window_chunks("2021-01-01", "2026-12-09")) == 1
        assert f._window_chunks("", "") == [("", "")]  # judge upstream

    def test_chunked_fetch_merges_and_dedups(self, monkeypatch):
        # a 22-year window -> 3 chunks. The server echoes the boundary
        # day 10/11/2014 in BOTH chunk 1 and chunk 2 (inclusive-end
        # surprise) — the merge must dedup by ref_date, and the
        # per-chunk rows all survive otherwise.
        _gate_open(monkeypatch, False)
        chunk1_rows = [{"data": "01/01/2005", "valor": "1.0"},
                       {"data": "10/11/2014", "valor": "2.0"}]
        chunk2_rows = [{"data": "10/11/2014", "valor": "2.0"},   # dup
                       {"data": "01/06/2024", "valor": "2.5"}]
        chunk3_rows = [{"data": "03/06/2026", "valor": "3.0"}]
        fake = FakeHTTP([chunk1_rows, chunk2_rows, chunk3_rows])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2005-01-01", end="2026-12-09")
        assert r["status"] == "ok"
        assert r["count"] == 4  # 5 rows, one duplicated ref_date
        assert len(fake.calls) == 3
        assert [o["ref_date"] for o in r["observations"]] == [
            "2005-01-01", "2014-11-10", "2024-06-01", "2026-06-03"]
        assert [o["value"] for o in r["observations"]] == [1.0, 2.0, 2.5, 3.0]


# ── the cache contract ─────────────────────────────────────────────────────

class TestCacheContract:

    def test_default_window_caches_under_the_callers_key(self, monkeypatch):
        # The v2.2.0.5 bug this pins: the cache MUST key on the CALLER's
        # params ("" defaults), not the resolved window — a default
        # fetch that cached under the resolved dates would never hit.
        # [v2.2.0.10] the default window is 20 YEARS now (the macro
        # round) — 3 chunks under the legacy 10y cap; the second
        # default fetch still rides the cache (no refetch).
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([LEGACY_ROWS] * 3)   # 20y → 3 ~9.86y chunks
        monkeypatch.setattr(f.httpx, "get", fake)
        r1 = f.fetch_series(11)  # start="" end=""
        r2 = f.fetch_series(11)  # same key — must NOT refetch
        assert r1 is r2 or r2 == r1
        assert len(fake.calls) == 3            # ONE walk of 3 chunks

    def test_force_bypasses_the_cache(self, monkeypatch):
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([LEGACY_ROWS, LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        f.fetch_series(11, start="2026-01-01", end="2026-01-31", force=True)
        f.fetch_series(11, start="2026-01-01", end="2026-01-31", force=True)
        assert len(fake.calls) == 2


# ── the remote catalog search (the NEW capability) ─────────────────────────

class TestSearchRemote:

    def test_pre_live_auto_costs_zero_requests(self, monkeypatch):
        _gate_open(monkeypatch, False)
        fake = FakeHTTP([])  # any call would raise
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.search_remote("Selic")
        assert r["status"] == "unavailable"
        assert "15/12/2026" in r["error"] or "2026-12-15" in r["error"]
        assert len(fake.calls) == 0

    def test_pinned_legacy_says_what_it_needs(self, monkeypatch):
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        r = f.search_remote("Selic")
        assert r["status"] == "unavailable"
        assert "OData" in r["error"]

    def test_post_gate_search_parses_and_unwraps(self, monkeypatch):
        _gate_open(monkeypatch, True)
        # the documented shape + the OData entity-wrapper tolerance
        payload = {"value": [
            {"SERIES": {"codigo": 11, "nome": "Taxa de juros - Selic",
                        "periodicidade": "diária", "unidade": "% a.d."}},
            {"codigo": 433, "nome": "IPCA mensal"},
            {"codigo": "abc", "nome": "bad code, dropped"},
        ]}
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([payload]))
        r = f.search_remote("juros")
        assert r["status"] == "ok" and r["count"] == 2
        assert r["series"][0] == {"code": 11,
                                  "name": "Taxa de juros - Selic",
                                  "frequency": "diária", "unit": "% a.d."}
        assert r["series"][1]["code"] == 433
        assert r["series"][1].get("frequency") in (None, "")

    def test_search_url_keeps_nome_and_dollar_literal(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"value": []}])
        monkeypatch.setattr(f.httpx, "get", fake)
        f.search_remote("IPCA 12")
        url = fake.calls[0][0]
        assert url.startswith(f"{catalog.ODATA_BASE}/sgs?@nome=IPCA%2012")
        assert url.endswith("&$format=json")

    def test_search_404_marks_suspect(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get", FakeHTTP([(None, 404)]))
        r = f.search_remote("Selic")
        assert r["status"] == "unavailable"
        assert f.transport_status()["suspect"]

    def test_unknown_shape_reports_the_keys_it_saw(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get",
                            FakeHTTP([{"items": [], "meta": 1}]))
        r = f.search_remote("Selic")
        assert r["status"] == "error"
        assert "items" in r["error"] and "meta" in r["error"]

    def test_empty_query_is_rejected_without_a_request(self, monkeypatch):
        fake = FakeHTTP([])
        monkeypatch.setattr(f.httpx, "get", fake)
        assert f.search_remote("")["status"] == "error"
        assert f.search_remote("   ")["status"] == "error"
        assert len(fake.calls) == 0


# ── transport_status (the preflight's read) ───────────────────────────────

class TestTransportStatus:

    def test_snapshot_is_read_only_and_never_calls_the_network(self, monkeypatch):
        def _boom(*a, **kw):
            raise AssertionError("transport_status must not touch the net")
        monkeypatch.setattr(f.httpx, "get", _boom)
        st = f.transport_status()
        assert st["mode"] == "auto"
        assert st["last_transport"] is None
        assert st["suspect"] is False
        assert st["failures"] == 0

    def test_status_reflects_a_fallback(self, monkeypatch):
        _gate_open(monkeypatch, True)
        monkeypatch.setattr(f.httpx, "get",
                            FakeHTTP([(None, 503), LEGACY_ROWS]))
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        st = f.transport_status()
        assert st["suspect"] and st["failures"] == 1
        assert st["last_transport"] == "legacy"
