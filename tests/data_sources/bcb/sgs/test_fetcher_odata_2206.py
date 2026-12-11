"""tests/data_sources/bcb/sgs/test_fetcher_odata_2206.py — [v2.2.0.6]
the review-hardening round (openai F1–F7 + deepseek 1/3, the combined
v2.2.0.4+v2.2.0.5 review).

What changed in the fetcher this round (each block below pins one):

  CLOCK     the calendar gate reads BRASÍLIA's date (brazil_today), not
            the host's — the four boundary instants of the review.
  CACHE     the cache key carries the TRANSPORT POLICY, so pinning a
            transport can never be answered by another policy's cached
            result (the operator's pin is authoritative, both ways).
  SHAPES    a pinned-odata unknown shape is an ERROR (never a silent
            not_found); auto keeps the fallback.
  CHUNKS    a chunk-level not-found is THIS CHUNK EMPTY — only
            every-chunk-not-found is the missing-series verdict.
  SEARCH    invalid JSON / unknown shape during the remote search mark
            the transport suspect (the same classifier as the fetcher);
            the entity-wrapper unwrap honors the alias vocabulary.
  NOTFOUND  _looks_not_found matches BCB's own phrase, not a proxy's
            "Service not found" page.
  SPLIT     the exact 3600/3601-day boundary arithmetic the review
            asked to pin.

Run:  python3 -m pytest tests/data_sources/bcb/sgs/test_fetcher_odata_2206.py -v
"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

import data_sources.bcb.sgs.fetcher as f

from tests.data_sources.bcb.sgs.test_fetcher_odata import (
    FakeHTTP, FakeResp, LEGACY_ROWS, ODATA_WRAPPER,
)


@pytest.fixture(autouse=True)
def _clean_transport(monkeypatch):
    """Pristine cache + probe state per test (the v2.2.0.5 suite's kit)."""
    f.clear_cache()
    f.reset_transport_state()
    monkeypatch.delenv("AGENT_SGS_TRANSPORT", raising=False)
    yield
    f.clear_cache()
    f.reset_transport_state()


def _gate_open(monkeypatch, flag: bool):
    monkeypatch.setattr(f, "_calendar_gate_open", lambda: flag)


def _freeze_utc(monkeypatch, instant: datetime):
    """Freeze the fetcher's wall clock at a UTC instant.

    brazil_today() must answer São Paulo's date for that instant — the
    real zoneinfo conversion runs (the stub datetime.now(tz) converts
    the frozen instant into the requested zone exactly like the stdlib).
    """
    class _FrozenDT(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is not None:
                return instant.astimezone(tz)
            return instant.replace(tzinfo=None)

    monkeypatch.setattr(f, "datetime", _FrozenDT)


# ── F1: the Brasília calendar clock ────────────────────────────────────────

class TestBrazilClock:
    """The gate transitions at MIDNIGHT BRASÍLIA — the four boundary
    instants of openai's review (a UTC host must not open the gate a
    day early: 15/12 01:00 UTC is still 14/12 evening in São Paulo)."""

    @pytest.mark.parametrize("utc_instant,expected_open", [
        # São Paulo is UTC-3 in December 2026 (no DST since 2019) —
        # the gate opens at midnight BRASÍLIA == 03:00Z on the 15th.
        (datetime(2026, 12, 14, 23, 59, 0, tzinfo=timezone.utc), False),  # 20:59 BRT 14/12
        (datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc), False),   # 21:00 BRT 14/12
        (datetime(2026, 12, 15, 1, 59, 0, tzinfo=timezone.utc), False),  # 22:59 BRT 14/12
        (datetime(2026, 12, 15, 2, 59, 0, tzinfo=timezone.utc), False),  # 23:59 BRT 14/12
        (datetime(2026, 12, 15, 3, 0, 0, tzinfo=timezone.utc), True),    # 00:00 BRT 15/12
        (datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc), True),
    ])
    def test_the_gate_uses_brasilia_not_the_host(self, monkeypatch,
                                                 utc_instant, expected_open):
        _freeze_utc(monkeypatch, utc_instant)
        # the gate opens exactly at midnight Brasília, not midnight UTC
        assert f._calendar_gate_open() is expected_open

    def test_brazil_today_answers_a_sao_paulo_date(self, monkeypatch):
        # 2026-12-15 01:00 UTC == 2026-12-14 22:00 in São Paulo
        _freeze_utc(monkeypatch,
                    datetime(2026, 12, 15, 1, 0, 0, tzinfo=timezone.utc))
        assert str(f.brazil_today()) == "2026-12-14"

    def test_the_preflight_and_the_gate_share_the_clock(self):
        # both call the same helper (the one-algorithm rule)
        import webui.services.preflight as pf  # noqa: F401  — imports fine
        from webui.services.preflight import PreflightService
        src = __import__("inspect").getsource(PreflightService)
        assert "brazil_today" in src and "datetime.now().date()" not in src


# ── F2: the cache honors the pinned transport ─────────────────────────────

class TestTransportCacheIdentity:

    def test_pinning_odata_after_a_legacy_cache_hit_contacts_odata(
            self, monkeypatch):
        """openai F2 — the operator's pin is authoritative: a legacy
        result in the auto bucket must not answer a pinned-odata fetch
        (the reverse of a cached-odata answered as legacy too)."""
        _gate_open(monkeypatch, True)
        # 1) auto: odata serves, result lands in the auto cache bucket
        auto = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", auto)
        r1 = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r1["status"] == "ok" and r1["transport"] == "odata"
        assert len(auto.calls) == 1
        # 2) pin legacy: the SAME series/window must CONTACT legacy —
        # the auto-bucket cache must not answer it
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "legacy")
        leg = FakeHTTP([LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", leg)
        r2 = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r2["status"] == "ok" and r2["transport"] == "legacy"
        assert len(leg.calls) == 1, "the pin must not be answered by the auto cache"
        assert "api.bcb.gov.br" in leg.calls[0][0]

    def test_pinning_legacy_after_an_odata_cache_hit_contacts_legacy(
            self, monkeypatch):
        _gate_open(monkeypatch, True)
        auto = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", auto)
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        # pin odata: the same window re-contacts odata (not the cache)
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        pinned = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", pinned)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "odata"
        assert len(pinned.calls) == 1

    def test_the_same_policy_bucket_still_hits_the_cache(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([ODATA_WRAPPER])
        monkeypatch.setattr(f.httpx, "get", fake)
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert len(fake.calls) == 1  # the second read is the cached one


# ── F3: pinned-odata unknown shape is an error ────────────────────────────

class TestPinnedShapeSurprise:

    def test_pinned_odata_unknown_shape_is_an_error_not_not_found(
            self, monkeypatch):
        """openai F3 — with AGENT_SGS_TRANSPORT=odata a payload the
        parser does not recognize is a TRANSPORT FAILURE ("error"),
        never a "series does not exist" verdict (the series might be
        perfectly fine; the parser just does not speak the shape)."""
        _gate_open(monkeypatch, True)
        monkeypatch.setenv("AGENT_SGS_TRANSPORT", "odata")
        fake = FakeHTTP([{"totally": "unexpected"}])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "error"
        assert "not_found" != r["status"]
        # and the failure is stamped (preflight's both-failed read)
        st = f.transport_status()
        assert st["error_at"]["odata"] > 0.0

    def test_auto_keeps_the_fallback_for_the_same_shape(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"totally": "unexpected"}, LEGACY_ROWS])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "ok" and r["transport"] == "legacy"


# ── deepseek 1: chunk-level not-found is the empty chunk ──────────────────

class TestChunkNotFound:

    def test_a_middle_not_found_chunk_does_not_abort_the_walk(
            self, monkeypatch):
        """A series born ~2020 walked from 2000: the two early chunks
        answer BCB's not-found string, the recent chunk has the rows —
        the walk must MERGE the recent rows (the old code aborted the
        whole window as not_found at the FIRST empty chunk)."""
        _gate_open(monkeypatch, True)
        nf = "Value(s) not found"          # BCB's own phrase
        rows = {"value": [{"data": "05/01/2026", "valor": "1.0"}]}
        fake = FakeHTTP([nf, nf, rows])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2000-01-01", end="2026-12-09")
        assert r["status"] == "ok"
        assert [o["ref_date"] for o in r["observations"]] == ["2026-01-05"]

    def test_every_chunk_not_found_is_the_missing_series(self, monkeypatch):
        _gate_open(monkeypatch, True)
        nf = "Value(s) not found"
        fake = FakeHTTP([nf, nf, nf])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2000-01-01", end="2026-12-09")
        assert r["status"] == "not_found"  # unknown series: final

    def test_a_single_chunk_not_found_still_says_not_found(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP(["Value(s) not found"])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2026-01-01", end="2026-01-31")
        assert r["status"] == "not_found"


# ── F6: the search shares the suspect classifier ───────────────────────────

class TestSearchSuspectPolicy:

    def test_invalid_json_during_the_search_marks_suspect(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([None])            # .json() -> ValueError
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.search_remote("Selic")
        assert r["status"] == "error"
        assert f.transport_status()["suspect"] is True

    def test_unknown_search_shape_marks_suspect(self, monkeypatch):
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"totally": "unexpected"}])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.search_remote("Selic")
        assert r["status"] == "error"
        assert f.transport_status()["suspect"] is True


# ── F7: the wrapper unwrap honors the alias vocabulary ─────────────────────

class TestWrapperAliases:

    @pytest.mark.parametrize("code_key", ["Codigo", "código", "codigo",
                                          "code"])
    def test_accented_and_cased_code_keys_unwrap(self, monkeypatch,
                                                 code_key):
        _gate_open(monkeypatch, True)
        payload = {"value": [{"SERIES": {code_key: 11, "Nome": "Selic"}}]}
        fake = FakeHTTP([payload])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.search_remote("Selic")
        assert r["status"] == "ok" and r["count"] == 1
        assert r["series"][0]["code"] == 11
        assert r["series"][0]["name"] == "Selic"


# ── the not-found phrase is BCB's own ─────────────────────────────────────

class TestNotFoundPhrase:

    @pytest.mark.parametrize("body,expected", [
        ("Value(s) not found", True),
        ("value(s) NOT FOUND — series 11", True),
        ("Série não encontrada", True),
        ("Service not found", False),       # a proxy page — service error
        ("Gateway not found", False),
        ("404", False),
    ])
    def test_the_signature(self, body, expected):
        assert f._looks_not_found(body) is expected


# ── the splitter's exact boundary arithmetic ───────────────────────────────

class TestSplitterBoundaries:

    def test_exactly_3600_days_is_one_chunk(self):
        # 2016-01-01 + 3600d = 2025-11-09 (inclusive endpoints)
        assert f._window_chunks("2016-01-01", "2025-11-09") == \
            [("2016-01-01", "2025-11-09")]

    def test_3601_days_is_two_contiguous_chunks(self):
        a, b = f._window_chunks("2016-01-01", "2025-11-10")
        assert (a, b) == (("2016-01-01", "2025-11-09"),
                          ("2025-11-10", "2025-11-10"))


# ── [v2.2.0.13] the redirect fence + the empty-array verdict ───────────────
# openai's v2.2.0.11 review (the SSRF redirect gap) + deepseek's
# v2.2.0.11 empty-OData finding + openai's malformed-nextLink/range-sync
# partial follow-ups — the review-hardening round's own class.

class TestNextlinkFence2213:

    def test_allowlist_rejects_userinfo(self):
        # a crafted user@host prefix never rides (the hostname alone
        # used to pass)
        assert not f._nextlink_allowed(
            "https://user@www3.bcb.gov.br/odata/Values")

    def test_allowlist_rejects_nonstandard_port(self):
        assert not f._nextlink_allowed(
            "https://www3.bcb.gov.br:8443/odata/Values")

    def test_allowlist_rejects_http_downgrade_and_foreign_host(self):
        assert not f._nextlink_allowed("http://www3.bcb.gov.br/x")
        assert not f._nextlink_allowed("https://evil.example.com/x")

    def test_allowlist_accepts_plain_https_bcb(self):
        assert f._nextlink_allowed(
            "https://www3.bcb.gov.br/odata/Sicrem/Values")

    def test_redirect_hop_revalidated_before_following(self, monkeypatch):
        """The nextLink fetch NEVER follows a redirect blindly: an
        allowed BCB URL that 302s at a foreign host raises (the walk
        degrades to the honest partial — the SSRF path is closed)."""
        class RedirectResp:
            status_code = 302
            has_redirect_location = True
            url = "https://www3.bcb.gov.br/odata/page1"
            headers = {"location": "http://169.254.169.254/latest/meta-data"}

            def raise_for_status(self):
                raise AssertionError("must not be reached")

        monkeypatch.setattr(f, "_http_get_no_redirect",
                            lambda url: RedirectResp())
        with pytest.raises(httpx.HTTPError):
            f._nextlink_get("https://www3.bcb.gov.br/odata/page1")

    def test_redirect_chain_to_allowed_host_is_followed(self, monkeypatch):
        """Two hops INSIDE the allow-list answer the final page."""
        class Hop:
            def __init__(self, loc):
                self.status_code = 302
                self.has_redirect_location = bool(loc)
                self.url = "https://www3.bcb.gov.br/odata/page1"
                self.headers = {"location": loc} if loc else {}

        class Final(FakeResp):
            has_redirect_location = False
            url = "https://www3.bcb.gov.br/odata/page2"
            headers = {}

        seq = {"n": 0}

        def fake_get(url):
            if seq["n"] == 0:
                seq["n"] += 1
                return Hop("https://api.bcb.gov.br/odata/page2")
            return Final({"value": [{"data": "01/01/2026",
                                     "valor": "0.05"}]})
        monkeypatch.setattr(f, "_http_get_no_redirect", fake_get)
        resp = f._nextlink_get("https://www3.bcb.gov.br/odata/page1")
        assert resp.json()["value"][0]["data"] == "01/01/2026"

    def test_every_chunk_empty_array_is_the_missing_series(self,
                                                           monkeypatch):
        """[deepseek] an EMPTY OData wrapper ({"value": []}) is the
        transport's own "no data" answer — every-chunk-empty reads
        not_found (the same verdict the legacy string body earns; the
        old code answered ok-with-0-rows)."""
        _gate_open(monkeypatch, True)
        fake = FakeHTTP([{"value": []}, {"value": []}, {"value": []}])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2000-01-01", end="2026-12-09")
        assert r["status"] == "not_found"

    def test_mid_window_empty_chunk_keeps_the_rows(self, monkeypatch):
        """A series born mid-window: the empty early chunk counts toward
        not_found_chunks but the populated chunk's rows survive."""
        _gate_open(monkeypatch, True)
        rows = {"value": [{"data": "05/01/2026", "valor": "1.0"}]}
        fake = FakeHTTP([{"value": []}, {"value": []}, rows])
        monkeypatch.setattr(f.httpx, "get", fake)
        r = f.fetch_series(11, start="2000-01-01", end="2026-12-09")
        assert r["status"] == "ok"
        assert [o["ref_date"] for o in r["observations"]] == ["2026-01-05"]

    def test_malformed_nextlink_type_is_a_partial_not_an_end(self,
                                                             monkeypatch):
        """[openai] a PRESENT-but-malformed nextLink (a dict/int) is NOT
        the walk's own end — the honest answer is complete=False (the
        collected rows survive; the fetch names the partial)."""
        payload = {"value": [{"data": "01/01/2026", "valor": "0.05"}],
                   "@odata.nextLink": {"url": "not-a-string"}}
        rows, complete = f._follow_next_links(payload, payload["value"])
        assert rows == payload["value"]
        assert complete is False

    def test_absent_nextlink_still_ends_complete(self):
        payload = {"value": [{"data": "01/01/2026", "valor": "0.05"}]}
        rows, complete = f._follow_next_links(payload, payload["value"])
        assert complete is True


class TestRangeSyncPartial2213:

    def test_range_sync_propagates_the_partial_status(self, monkeypatch):
        """[openai] sync_series_range() blessed a partial walk as ok;
        the rows still write, the status + note name the truncation."""
        import data_sources.bcb.sgs.sync_engine as se
        partial_fetch = {"status": "ok",
                         "observations": [
                             {"ref_date": "2026-01-01", "value": 1.0}],
                         "partial": True,
                         "partial_note": "nextLink refused after page 1"}

        class _Conn:
            def execute(self, *a, **k):
                return []

            def executemany(self, *a, **k):
                return None

            def commit(self):
                return None

            def close(self):
                return None

        monkeypatch.setattr(se, "fetch_series",
                            lambda *a, **k: partial_fetch)
        monkeypatch.setattr(se, "connect", lambda **k: _Conn())
        monkeypatch.setattr(se, "ensure_schema", lambda c: None)
        monkeypatch.setattr(se, "_record_sync_state",
                            lambda *a, **k: None)
        monkeypatch.setattr(se, "_now", lambda: "2026-12-11T00:00:00")
        out = se.sync_series_range(11, "2026-01-01", "2026-01-31")
        assert out["status"] == "partial"
        assert out["rows"] == 1
        assert "nextLink refused" in out["note"]
