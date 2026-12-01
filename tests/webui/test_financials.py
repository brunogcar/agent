"""tests/webui/test_financials.py — the financials payload-cache area
(the company page's Fundamentos engine caching).

The v1.26.1 cache foundation + its [v1.28.6/v1.28.7] generation stamps:

  1. THE PAYLOAD CACHE — overview()/statements() store their payload in
     _cache.webui_payloads keyed by the composite fingerprint; a second
     call is a HIT (no rebuild, ⚡ cache_note added), a fingerprint
     change is a MISS (rebuild), no fingerprint → cache skipped
     entirely. The foundation for the future comparador.
  2. webui_fingerprint — the DFP+ITR × COTAHIST composite (embeds
     MAX(data_fim_exerc), the trimester reference the user asked for)
     and the [v1.26.1 fix] dividends-side fingerprint (B3 cash_dividends
     + DDM dividends max dates — the latent proventos-table bug).
  3. THE GENERATION STAMPS ([v1.28.6 fix 1] + [v1.28.7]) — the payload
     tag (gen2 → gen3) and the engine-cache tag (_ENGINE_GEN) that ride
     every fingerprint: code upgrades invalidate caches too (the stale
     all-'—' Visão Geral fix).

Run:  python -m pytest tests/webui/test_financials.py -v
"""
from __future__ import annotations

import sqlite3

from tests.webui.conftest import REPO  # noqa: F401
from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA  # noqa: E402
from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA  # noqa: E402


# ── 1. the payload cache ─────────────────────────────────────────────────────

def test_fin_overview_payload_cache_roundtrip(tmp_path, monkeypatch):
    """Build once → hit forever (same fingerprint); new fingerprint →
    rebuild. The hit carries the ⚡ cache_note; the fresh build doesn't."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok",
                "ttm": {"metrics": {"receita_liquida": 42.0}}}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))

    svc = FinancialsService()
    r1 = svc.overview("PETR4")
    assert calls["n"] == 1
    assert "cache_note" not in r1          # fresh build — no note

    r2 = svc.overview("PETR4")
    assert calls["n"] == 1                 # HIT — no rebuild
    assert "Pré-calculado" in r2["cache_note"]
    assert r2["ttm"]["metrics"]["receita_liquida"] == 42.0  # payload intact

    # fingerprint changed (new filing/quote synced) → miss → rebuild
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-B"))
    r3 = svc.overview("PETR4")
    assert calls["n"] == 2
    assert "cache_note" not in r3

    # another ticker never collides with PETR4's row
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc.overview("VALE3")
    assert calls["n"] == 3


def test_fin_overview_no_fingerprint_skips_cache(tmp_path, monkeypatch):
    """Fingerprint unresolvable (no DFP/ITR/cotahist at all) → the cache
    is skipped entirely: every call builds, nothing crashes."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "ttm": None}

    monkeypatch.setattr(FinancialsService, "_build_overview", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: None))
    svc = FinancialsService()
    svc.overview("PETR4")
    svc.overview("PETR4")
    assert calls["n"] == 2                 # never cached


def test_fin_statements_payload_cache(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    from webui.services.financials import FinancialsService

    calls = {"n": 0}

    def fake_build(self, tk, period, n):
        calls["n"] += 1
        return {"ticker": tk, "status": "ok", "period_type": period,
                "labels": ["2024", "2025"], "dates": ["2024-12-31",
                                                      "2025-12-31"],
                "statements": {"BPA": {"rows": []}}}

    monkeypatch.setattr(FinancialsService, "_build_statements", fake_build)
    monkeypatch.setattr(FinancialsService, "_fingerprint",
                        staticmethod(lambda tk: "fp-A"))
    svc = FinancialsService()
    r1 = svc.statements("PETR4", period="annual")
    r2 = svc.statements("PETR4", period="annual")
    assert calls["n"] == 1                 # second call = HIT
    assert r2["labels"] == r1["labels"]
    assert "cache_note" not in r2          # statements: fast, no note
    # different period → different key → separate build
    svc.statements("PETR4", period="quarterly")
    assert calls["n"] == 2


# ── 2. the composite fingerprints ────────────────────────────────────────────

def test_webui_fingerprint_composite(tmp_path, monkeypatch):
    """DFP side missing → COTAHIST side still identifies the data (and
    vice-versa); the string embeds the quote fingerprint so a new sync
    invalidates. TTL-cached in memory (second call same result).

    [v1.28.9] The fake DB now seeds the REAL cotahist schema (table
    ``cotahist``, columns ``symbol``/``refdate``) — this test used to
    create a ``daily_prices`` table that never existed in production
    (the sync engine's schema), which is exactly how the broken
    daily_prices fingerprint query in _cache.py looked green while the
    production quotes side of every composite fingerprint was dead."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    b3.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("CREATE TABLE cotahist (symbol TEXT, refdate TEXT)")
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-20')")
    c.commit()
    c.close()

    from data_sources import _cache as _dc
    _dc._fp_cache.clear()
    fp = _dc.webui_fingerprint("PETR4")
    # [v1.28.6 fix 1] the composite now embeds the payload CODE
    # GENERATION tag ("gen2|…") — code upgrades invalidate too.
    assert fp is not None and "cot:" in fp
    assert fp.startswith("gen")
    assert "2026-11-20" in fp
    # a new quote date changes the composite (cache invalidation)
    c = sqlite3.connect(str(b3 / "cotahist.db"))
    c.execute("INSERT INTO cotahist VALUES ('PETR4', '2026-11-21')")
    c.commit()
    c.close()
    _dc._fp_cache.clear()                  # (TTL bypass — deterministic)
    assert _dc.webui_fingerprint("PETR4") != fp


def test_dividends_fingerprint_fixed(tmp_path, monkeypatch):
    """[the latent bug] _get_dividends_fingerprint used to query a
    `proventos` table on the B3 catalog (it only exists on DDM) — always
    None, the dividends engine cache was never valid. Now it combines
    B3 cash_dividends + DDM dividends max dates."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    c.execute("INSERT INTO cash_dividends (ticker, label, isin_code, "
              "approved_on, last_date_prior, rate) VALUES "
              "('PETR4', 'DIVIDENDO', 'BRPETRACNPR6', '2025-01-15', "
              "'2025-02-01', 1.0)")
    c.commit()
    c.close()
    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    d.execute("INSERT INTO dividends (ticker, tipo, value, record_date, "
              "ex_date, payment_date) VALUES "
              "('PETR4', 'Dividendo', 2.0, '2026-01-10', '2026-01-15', "
              "'2026-02-01')")
    d.commit()
    d.close()

    from data_sources import _cache as _dc
    fp = _dc._get_dividends_fingerprint("PETR4")
    assert fp is not None
    assert "b3:" in fp and "ddm:" in fp
    assert "2026-02-01" in fp             # DDM side must invalidate too


# ── 3. [v1.28.6 fix 1 + v1.28.7] the generation stamps ───────────────────────

def test_payload_cache_generation_stamp():
    """The webui fingerprint now embeds a CODE GENERATION tag — an old
    cached payload (pre-fix, fingerprint without the tag) can never
    match the new one, so every overview rebuilds once after the
    upgrade (the stale all-'—' Visão Geral fix).

    [v1.28.7] Both generations bumped: the payload tag (gen2 → gen3) and
    the NEW engine-cache tag (_ENGINE_GEN) that rides every per-engine
    fingerprint — the DFC-scope/DRE-stems/shares-fallback round changes
    what both caches compute.

    [v2.0.2] The payload tag moved again (gen3 → gen4): every range
    label gained the VERDICT suffix ("0,20 < X ≤ 0,30 — Bom") + the
    margins ladder joined the chips — every cached chip row is stale
    by shape. The engine tag stays g2 (the ENGINE computations did
    not change)."""
    from data_sources import _cache as dc
    assert dc._PAYLOAD_GEN == "gen4"
    assert dc._ENGINE_GEN == "g2"
    assert dc.webui_fingerprint.__doc__ is not None
    assert "GENERATION" in dc.webui_fingerprint.__doc__
    # the engine tag prefixes every fingerprint the cache writes/compares
    src = (REPO / "data_sources" / "_cache.py").read_text(encoding="utf-8")
    assert 'return f"{_ENGINE_GEN}|{fp}"' in src
