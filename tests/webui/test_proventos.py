"""tests/webui/test_proventos.py — the Proventos tab area (the company
page's dividends/JCP surface).

Three fronts:

  1. THE IPE ANNOUNCEMENTS — the CVM cross-reference section
     (categoria/tipo proventos filter, link cell to the CVM document,
     graceful without the db).
  2. THE TWO-SOURCE MERGE — the DDM agenda joins the B3 cash dividends:
     DDM-only rows appear, B3 rows win collisions (same type + near
     ex-date + close rate ⇒ NO duplicate); DDM-only when B3 is missing.
  3. THE PAYLOAD SHAPES — the 6-decimal per-share form, the color
     palettes riding every event (rate_color / type_colors /
     label_color / the {text, dpa} cells) and the empty-ticker
     self-heal (ONE b3-dividends sync attempt per process).

Run:  python -m pytest tests/webui/test_proventos.py -v
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from tests.webui.conftest import (  # noqa: F401
    APP_JS, PETR, _bridge, _seed_b3_events, fake_ddm,
)
from data_sources.cvm.ipe.catalog import SCHEMA_SQL as IPE_SCHEMA  # noqa: E402


# ── 1. The IPE announcements cross-reference ─────────────────────────────────

_IPE_PROV_ROWS = [
    # (data_entrega, categoria, tipo, assunto, protocolo)
    ("2026-01-20", "Dividendos, Juros sobre o Capital Próprio e Outros",
     "Aviso aos Acionistas", "Aviso de dividendo 2026", "SECP1"),
    ("2025-04-15", "Dividendos, Juros sobre o Capital Próprio e Outros",
     "Aviso aos Acionistas", "Aviso de JCP 2025", "SECP2"),
    ("2026-02-01", "Assembleia", "AGO", "Ata AGO 2026", "SECP3"),  # NOT proventos
]


@pytest.fixture()
def ipe_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("PETR4", PETR)])
    c = sqlite3.connect(str(cvm / "ipe.db"))
    c.executescript(IPE_SCHEMA)
    for de, cat, tip, ass, prot in _IPE_PROV_ROWS:
        c.execute("""INSERT INTO eventos (cnpj, cd_cvm, nome, data_entrega,
                     data_referencia, categoria, tipo, especie, assunto,
                     tipo_apresentacao, versao, protocolo, link_download, ano_origem)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (PETR, "009512", "PETRÓLEO BRASILEIRO S.A. - PETROBRAS",
                   de, de, cat, tip, "", ass, "AP - Apresentação", 1, prot,
                   f"https://rad.cvm.gov.br/{prot}", de[:4]))
    c.commit()
    c.close()
    return tmp_path


def test_proventos_ipe_announcements_filter(ipe_root):
    """Only the proventos-family filings surface (the Assembleia row
    stays out); newest first; the bridge resolves PETR4 → CNPJ."""
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    rows = svc._ipe_announcements("PETR4")
    assert len(rows) == 2
    assert rows[0]["data_entrega"] == "2026-01-20"
    assert all("Dividendos" in r["categoria"] for r in rows)


def test_proventos_ipe_section_shape(ipe_root):
    """The section: link cell (opens the CVM PDF) + assunto tooltip on
    the date + the explanatory note."""
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    rows = svc._ipe_announcements("PETR4")
    sec = svc._ipe_section(rows)
    assert sec["type"] == "table"
    assert sec["title"] == "Anúncios de Proventos — CVM (2)"
    assert sec["columns"] == ["Data Entrega", "Categoria", "Tipo", "Assunto"]
    r0 = sec["rows"][0]
    assert r0[0]["link"] == "https://rad.cvm.gov.br/SECP1"
    assert r0[0]["tooltip"] == "Aviso de dividendo 2026"
    assert r0[0]["text"] == "20/01/2026"
    assert "CVM" in sec["note"]


def test_proventos_ipe_graceful_without_db(tmp_path, monkeypatch):
    """No ipe.db at all → [] (the section just doesn't render)."""
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("PETR4", PETR)])
    from webui.services.proventos import ProventosService
    assert ProventosService()._ipe_announcements("PETR4") == []


# ── 2. The DDM agenda merge (second source, no duplicates) ───────────────────

def test_ddm_merge_adds_and_dedupes(tmp_path, monkeypatch, fake_ddm):
    _seed_b3_events(tmp_path, monkeypatch, [
        ("PETR4", "JRS CAP PROPRIO", "BRPETRACNPR6", "2026-05-10",
         "2026-06-04", 0.30, "", "2026-06-30", "AGO 2026"),
        ("PETR4", "DIVIDENDO", "BRPETRACNPR6", "2026-04-10",
         "2026-05-02", 1.10, "", "2026-05-30", ""),
    ])
    from webui.services.proventos import ProventosService
    events = ProventosService()._fetch_events("PETR4")
    kinds = [(e["type"], e["ex_date"], round(e["rate"], 4), e["source"])
             for e in events]
    # B3 rows kept verbatim (2), DDM-only Dividendo added (1), the
    # DDM JCP duplicate dropped (same type, 1 day apart, same rate).
    assert ("JCP", "2026-06-04", 0.30, "b3") in kinds
    assert ("Dividendo", "2026-05-02", 1.10, "b3") in kinds
    assert ("Dividendo", "2026-09-02", 0.90, "ddm") in kinds
    assert ("Dividendo", "2026-06-05", 0.55, "ddm") in kinds
    assert len([k for k in kinds if k[0] == "JCP"]) == 1   # no dup
    assert len(events) == 4


def test_ddm_only_when_b3_missing(tmp_path, monkeypatch, fake_ddm):
    # No B3 dividends.db at all → the DDM events still surface.
    import data_sources.b3.dividends.catalog as b3cat

    def _missing(read_only=True):
        raise FileNotFoundError("no b3 dividends.db")

    monkeypatch.setattr(b3cat, "connect", _missing)
    from webui.services.proventos import ProventosService
    events = ProventosService()._fetch_events("PETR4")
    assert {e["source"] for e in events} == {"ddm"}
    assert len(events) == 3


# ── 3. The payload shapes — decimals, colors, the self-heal ──────────────────

def test_proventos_six_decimals():
    """The user's comparability ask: per-share proventos values use ONE
    fixed 6-decimal form (R$ 1,130000 · R$ 0,994671) — service format,
    DDM helper format AND the client formatter."""
    from webui.services.proventos import _fmt_rate
    from skills.ddm.dividends.helpers import format_brl
    assert _fmt_rate(1.13) == "R$ 1,130000"
    assert _fmt_rate(0.994671) == "R$ 0,994671"
    assert format_brl(1.13) == "R$ 1,130000"
    assert format_brl(0.994671) == "R$ 0,994671"
    js = APP_JS.read_text(encoding="utf-8")
    assert "minimumFractionDigits: 6, maximumFractionDigits: 6" in js


def test_proventos_payload_carries_colors():
    """The proventos payloads ride the palettes: every event gains
    rate_color (the DPA chip), the histórico ships type_colors (the
    badge set), corporate actions gain label_color (the eventos set)
    and the anual table cells carry {text, dpa}."""
    from webui.services import proventos as ps

    events = [
        {"type": "Dividendo", "type_key": "div", "rate": 1.13},
    ]
    out = ps._dpa_color(1.13)
    assert out["bg"] == "#93B1E8" and out["range"] == "1.0 < X ≤ 2.0"
    pal = ps._prov_palette()
    assert pal["div"]["bg"] == "#F9CEA2"
    assert ps._evento_color("DESDOBRAMENTO")["bg"] == "#38761D"
    # the type vocabulary grew (AT MONETARIA + REST CAP DIN + JRS alias)
    assert ps._TYPES["AT MONETARIA"] == ("Atualização Monetária", "at_monetaria")
    assert ps._TYPES["REST CAP DIN"][1] == "rest"
    assert ps._TYPES["JRS"][1] == "jcp"
    # the client renders the payload-driven shapes
    from tests.webui.conftest import REPO
    js = APP_JS.read_text(encoding="utf-8")
    assert "cell.dpa" in js and "cell.prov" in js
    assert "provRateCell" in js and "ev-badge" in js
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".dpa-chip" in css and ".ev-badge" in css
    assert ".prov-badge-atm" in css
    assert "#F9CEA2" in css  # the solid pastel set


def test_proventos_selfheal_once():
    """'Nenhum provento encontrado' self-heals: an empty ticker fires ONE
    b3-dividends sync attempt per process, then retries the read; a
    second visit never re-fires (the flag short-circuits)."""
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    calls = []

    def _fake_fetch(tk):
        calls.append(("fetch", tk))
        # first read empty; after the sync the data "arrives"
        if any(c[0] == "sync" for c in calls):
            return [{"type": "Dividendo", "type_key": "div", "rate": 1.0,
                     "event_date": "2026-01-01", "ex_date": "2026-01-01",
                     "pay_date": "2026-01-10", "approved_on": "",
                     "year": 2026, "yield_ex": None, "related_to": "",
                     "remarks": "", "classes": 1, "future": False,
                     "source": "b3", "rate_color": None}]
        return []

    import data_sources.b3.dividends.sync_engine as bse
    orig_sync = bse.sync
    bse.sync = lambda ticker="", force=False, trace_id="": (
        calls.append(("sync", ticker)) or {"status": "ok", "cash_count": 1})
    # The self-heal is suppressed under pytest (PYTEST_CURRENT_TEST) and
    # under CVM_SKIP_SYNC (skills conftests set it globally at collection
    # time) — this test exercises the heal, so lift BOTH guards for its
    # scope.
    orig_flag = os.environ.pop("PYTEST_CURRENT_TEST", None)
    orig_skip = os.environ.pop("CVM_SKIP_SYNC", None)
    try:
        # instance attribute → plain function (no self binding)
        svc._fetch_events = _fake_fetch
        first = svc._events("ZZZZ4")
        assert first, "the self-heal refilled the events"
        n_syncs = sum(1 for c in calls if c[0] == "sync")
        assert n_syncs == 1, "exactly ONE sync attempt"
        svc._events_cache.clear()
        second = svc._events("ZZZZ4")
        n_syncs = sum(1 for c in calls if c[0] == "sync")
        assert n_syncs == 1, "a second visit never re-fires the sync"
        assert second
    finally:
        bse.sync = orig_sync
        if orig_flag is not None:
            os.environ["PYTEST_CURRENT_TEST"] = orig_flag
        if orig_skip is not None:
            os.environ["CVM_SKIP_SYNC"] = orig_skip
