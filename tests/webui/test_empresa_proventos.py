"""tests/webui/test_empresa_proventos.py — the company page's
proventos family: the dividends/JCP surface (the IPE announcements,
the Anual/Sazonalidade templates, the current-year "(parcial)" read),
the dividends engine's share-class correction + merged sources, the
DDM series math and the BDR agenda union.

[v2.1.12.1 manifest] absorbed: test_proventos.py +
test_dividends_engine.py + test_ddm_series.py (whole files) +
test_v2110_round.py::TestBdrs + test_v2112_round.py::
TestPartialYearDelta.

Run:  python -m pytest tests/webui/test_empresa_proventos.py -v"""

from __future__ import annotations

from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA
from data_sources.cvm.ipe.catalog import SCHEMA_SQL as IPE_SCHEMA
from data_sources.ddm.dividends.catalog import SCHEMA_SQL as DDM_SCHEMA
from datetime import date
import os
import pytest
import sqlite3

from tests.webui.conftest import PETR, _bridge, _seed_b3_events, fake_ddm
from tests.webui.js_bundle import WEBUI_JS


def _ev_key(ticker: str) -> tuple[str, str]:
    """[v2.2.0.9] G15 — the events cache key is (resolved data root,
    ticker): the seeding sites below speak the SAME key
    ProventosService._events reads (a root switch is a miss, never a
    cross-root hit)."""
    from webui.services.proventos import _data_root_key
    return (_data_root_key(), ticker)


# ══════════════════════════════════════════════════════════════════════════
# FROM test_proventos.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_proventos.py — the Proventos tab area (the company
# page's dividends/JCP surface).
#
# Three fronts:
#
# 1. THE IPE ANNOUNCEMENTS — the CVM cross-reference section
# (categoria/tipo proventos filter, link cell to the CVM document,
# graceful without the db).
# 2. THE TWO-SOURCE MERGE — the DDM agenda joins the B3 cash dividends:
# DDM-only rows appear, B3 rows win collisions (same type + near
# ex-date + close rate ⇒ NO duplicate); DDM-only when B3 is missing.
# 3. THE PAYLOAD SHAPES — the 6-decimal per-share form, the color
# palettes riding every event (rate_color / type_colors /
# label_color / the {text, dpa} cells) and the empty-ticker
# self-heal (ONE b3-dividends sync attempt per process).
#
# Run:  python -m pytest tests/webui/test_proventos.py -v
# ══════════════════════════════════════════════════════════════════════════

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


def test_historico_source_counts(tmp_path, monkeypatch, fake_ddm):
    """[v2.1.15.8] the roadmap's "Source filter on the company Histórico"
    (mistral's v2.1.7 review): the payload carries the per-source
    counts the client pill row (Todas · B3 · Agenda) reads — the events
    already carry `source`; the filter exposes what each source alone
    knows."""
    _seed_b3_events(tmp_path, monkeypatch, [
        ("PETR4", "JRS CAP PROPRIO", "BRPETRACNPR6", "2026-05-10",
         "2026-06-04", 0.30, "", "2026-06-30", "AGO 2026"),
        ("PETR4", "DIVIDENDO", "BRPETRACNPR6", "2026-04-10",
         "2026-05-02", 1.10, "", "2026-05-30", ""),
    ])
    from webui.services.proventos import ProventosService
    out = ProventosService().historico("PETR4")
    assert out["status"] == "ok"
    # 2 B3 rows + 2 DDM-only rows (the duplicate JCP folded)
    assert out["source_counts"] == {"b3": 2, "ddm": 2}
    assert {e["source"] for e in out["events"]} == {"b3", "ddm"}
    # a one-source book still answers the counts (the client hides the
    # pill row when a source has no rows)
    assert sum(out["source_counts"].values()) == len(out["events"])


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
    js = WEBUI_JS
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
    assert out["bg"] == "#93B1E8" and out["range"] == "1.0 < X ≤ 2.0 — Bom"
    pal = ps._prov_palette()
    assert pal["div"]["bg"] == "#F9CEA2"
    assert ps._evento_color("DESDOBRAMENTO")["bg"] == "#38761D"
    # the type vocabulary grew (AT MONETARIA + REST CAP DIN + JRS alias)
    assert ps._TYPES["AT MONETARIA"] == ("Atualização Monetária", "at_monetaria")
    assert ps._TYPES["REST CAP DIN"][1] == "rest"
    assert ps._TYPES["JRS"][1] == "jcp"
    # [v1.28.10] the three scheme helpers the new chips ride
    assert ps._divyield_chip(0.031)["bg"] == "#FFE599"      # the yield ladder
    assert ps._tipo_chip("jcp") == {"bg": "#ECA6A6", "color": "#7c2d2d"}
    assert ps._tipo_chip("div")["bg"] == "#F9CEA2"
    assert ps._tipo_chip("nope")["bg"] == "#CCD5E1"   # the outros fallback
    assert ps._tipo_chip(None) is None
    # the client renders the payload-driven shapes
    from tests.webui.conftest import REPO
    js = WEBUI_JS
    assert "cell.dpa" in js and "cell.prov" in js
    assert "provRateCell" in js and "ev-badge" in js
    # [v1.28.10] the generic table chip cell + the Yield Ex chip
    assert "cell.chip" in js and "provYieldCell" in js
    assert "yield_color" in js
    css = (REPO / "webui" / "static" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".dpa-chip" in css and ".ev-badge" in css
    assert ".prov-badge-atm" in css
    assert "#F9CEA2" in css  # the solid pastel set


def _chip_ev(**kw):
    """A minimal event dict for the overview/anual chip tests."""
    base = {"ex_date": "2026-10-01", "pay_date": "2026-10-15",
            "approved_on": "", "event_date": "2026-10-01",
            "year": 2026, "type": "Dividendo", "type_key": "div",
            "rate": 1.13, "rate_color": None, "yield_ex": None,
            "yield_color": None, "related_to": "", "remarks": "",
            "classes": 1, "future": False, "source": "b3"}
    base.update(kw)
    return base


def test_proventos_resumo_rows_wear_their_chips():
    """[v1.28.10] The two_column's Último/Próximo pagamento rows wear
    their schemes — Tipo the proventos pastel chip, Valor por ação the
    DPA ladder, Yield na data-ex the dividend-yield ladder — riding the
    same ``chip`` key the KPI cards use (valChipHtml renders them); the
    plain rows (dates, Relativo a) stay chip-less."""
    from webui.services.proventos import ProventosService

    svc = ProventosService()
    svc._events = lambda tk: [
        _chip_ev(yield_ex=0.031),                        # último (pago)
        _chip_ev(type="JCP", type_key="jcp", rate=0.50,
                 ex_date="2026-12-01", event_date="2026-12-01",
                 pay_date="2099-01-15", future=True),     # próximo (anunciado)
    ]
    r = svc.overview("PETR4")
    assert r["status"] == "ok"
    resumo = next(s for s in r["sections"] if s["type"] == "two_column")
    assert resumo["left_title"] == "Último pagamento realizado"
    assert resumo["right_title"] == "Próximo pagamento anunciado"
    left = {row["label"]: row for row in resumo["left_rows"]}
    right = {row["label"]: row for row in resumo["right_rows"]}

    # Tipo — the proventos badge pastel (Dividendo peach, JCP pink)
    assert left["Tipo"]["chip"] == {"bg": "#F9CEA2", "color": "#5f3a13"}
    assert right["Tipo"]["chip"]["bg"] == "#ECA6A6"
    # Valor por ação — the DPA ladder
    assert left["Valor por ação"]["chip"]["bg"] == "#93B1E8"
    assert left["Valor por ação"]["chip"]["range"] == "1.0 < X ≤ 2.0 — Bom"
    assert right["Valor por ação"]["chip"]["bg"] == "#C8D6F5"   # 0.50 band
    # Yield na data-ex — the dividend-yield ladder (0.031 → pale gold)
    assert left["Yield na data-ex"]["chip"]["bg"] == "#FFE599"
    assert left["Yield na data-ex"]["value"] == "3,10%"
    # without a computable yield the row simply doesn't exist (right side)
    assert "Yield na data-ex" not in right
    # the plain rows stay chip-less
    assert "chip" not in left["Data de pagamento"]
    assert "chip" not in left["Relativo a"]


def test_proventos_anual_yield_column_wears_the_divyield_chip():
    """[v1.28.10] The Anual table's Yield no ano cells wear the
    dividend-yield ladder chip — the {text, chip} cell contract (the
    same scheme the KPI card and the two_column row wear); the other
    value cells keep the {text, dpa} shape they already had."""
    from webui.services.proventos import ProventosService

    svc = ProventosService()
    svc._events = lambda tk: [
        _chip_ev(rate=1.13, yield_ex=0.113),
        _chip_ev(rate=0.87, ex_date="2025-06-01",
                 event_date="2025-06-01", pay_date="2025-06-20",
                 year=2025),
    ]
    # one close per year-end: 2026-12-31 (10.0) and 2025-12-31 (20.0)
    svc._price_map = staticmethod(
        lambda tk, a, b: (["2025-12-31", "2026-12-31"], [20.0, 10.0]))
    r = svc.anual("PETR4")
    assert r["status"] == "ok"
    tbl = r["sections"][0]
    assert tbl["title"] == "Proventos Recebidos por Ano (por data-ex)"
    assert tbl["columns"][-1] == "Yield no ano"
    rows = {row[0]: row for row in tbl["rows"]}
    # 2026: total 1.13 ÷ close 10.0 = 0.113 → the 0.10-0.20 pale-blue band
    # [v2.1.12] the CURRENT calendar year reads "(parcial)" (mistral 1 —
    # a running total never wears a bare year label)
    y26 = rows[f"{date.today().year} (parcial)"]
    assert y26[-1] == {"text": "11,30%",
                       "chip": {"bg": "#C9DAF8", "color": "#000",
                                "range": "0,10 < X ≤ 0,20 — Alto"}}
    # the Total cell keeps its DPA shape (unchanged contract)
    assert y26[5]["dpa"]["bg"] == "#93B1E8"


def test_events_carry_the_yield_color(tmp_path, monkeypatch):
    """[v1.28.10] Every fetched event gains yield_color — the
    dividend-yield ladder chip mirroring rate_color's contract —
    whenever the pre-ex price makes the yield computable; no price →
    no yield, no chip."""
    _seed_b3_events(tmp_path, monkeypatch, [
        ("PETR4", "DIVIDENDO", "BRPETRACNPR6", "2026-04-10",
         "2026-05-02", 1.10, "", "2026-05-30", ""),
    ])
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: (["2026-05-01"], [10.0])))
    events = svc._fetch_events("PETR4")
    # rate 1.10 ÷ the last close before the ex-date (10.0) = 0.11
    assert events[0]["yield_ex"] == pytest.approx(0.11)
    assert events[0]["yield_color"]["bg"] == "#C9DAF8"   # 0.10 < X ≤ 0.20
    # no price at all → the yield row degrades cleanly (None both)
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: ([], [])))
    svc2 = ProventosService()
    events2 = svc2._fetch_events("PETR4")
    assert events2[0]["yield_ex"] is None
    assert events2[0]["yield_color"] is None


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


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the external-review suites' proventos
# engine tests (the v2.0.8 share-class/TTM/YoY fixes, the v2.0.9
# ex-date/5A/last-paid fixes) move here, into their ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


# ── the share-class rule (the v2.0.8 round, openai P1) ──────────────────────

def _cls_rows():
    """Two class rows with different rates + a highest-rate tail (the
    ISIN marker sits at slice [9:11] of the 12-char code)."""
    return [
        {"isin_code": "BRXXXXACNOR1", "rate": 1.00},    # [9:11] = OR
        {"isin_code": "BRXXXXACNPR1", "rate": 2.00},    # [9:11] = PR
        {"isin_code": "BRXXXXACNZZ1", "rate": 3.00},    # unmatched marker
    ]


def test_pick_class_row_reads_the_full_suffix():
    from webui.services.proventos import ProventosService
    rows = _cls_rows()
    # 3 = ON → the OR row
    assert ProventosService._pick_class_row(rows, "PETR3") is rows[0]
    # 4-8 = PN classes A-D → the PR row (7 included: PNC is preferred)
    for suffix in ("4", "5", "6", "7", "8"):
        assert ProventosService._pick_class_row(
            rows, f"TEST{suffix}") is rows[1], suffix
    # [v2.1.14] deepseek 2 — 11 = UNIT with an OR+PR pair and no UN row
    # → the COMBINED row (rate_on + rate_pn = 1,00 + 2,00 = 3,00, the
    # standard 1 ON + 1 PN composition; the disclosure rides remarks).
    # The old rule kept the highest single rate (rows[2], the ZZ tail).
    combined = ProventosService._pick_class_row(rows, "BBSE11")
    assert combined is not rows[2]
    assert combined["rate"] == pytest.approx(3.0)
    assert "1 ON + 1 PN" in combined["remarks"]
    # a unit whose group carries B3's OWN unit row (ISIN …UN) keeps it —
    # the source of truth beats the combine
    unit_rows = _cls_rows() + [{"isin_code": "BRXXXXACNUN1", "rate": 2.50}]
    assert ProventosService._pick_class_row(
        unit_rows, "BBSE11")["isin_code"] == "BRXXXXACNUN1"
    # no digit → fallback
    assert ProventosService._pick_class_row(rows, "TEST") is rows[2]


def test_cvm_engine_pick_class_row_matches_the_proventos_rule():
    """[v2.2.1.16] the UNIFICATION pin: the engine's _pick_class_row IS
    the ProventosService's own (the ONE rule — the class lane lives in
    the canonical builder both ride); the ...11 unit now reads the
    COMBINED ON+PN row (rate_on + rate_pn — the old engine's max()
    fallback is retired: the roadmap's P1).
    """
    from skills.cvm.calculations.engines import dividends as _div
    from webui.services.proventos import ProventosService
    rows = _cls_rows()
    # ...11 = UNIT with an OR+PR pair and no UN row → the COMBINED row
    # (1,00 ON + 2,00 PN = 3,00 per unit — the ON+PN combine, NOT max)
    assert _div._pick_class_row(rows, "PETR3") is rows[0]
    assert _div._pick_class_row(rows, "KLBN7") is rows[1]      # PNC — was ON
    combined = _div._pick_class_row(rows, "PETR11")
    assert combined["rate"] == pytest.approx(3.0)
    assert combined["unit_composed"] is True
    # the class attribute IS the engine's function (ONE implementation)
    assert ProventosService._pick_class_row is _div._pick_class_row


# ── the TTM window is bounded BOTH ways (the v2.0.8 round) ───────────────────

def _prov_event(ex_date, pay_date, rate, ev_type="Dividendo"):
    return {"ex_date": ex_date, "pay_date": pay_date,
            "approved_on": ex_date,
            "event_date": ex_date or pay_date,
            "year": int((ex_date or pay_date)[:4]), "type": ev_type,
            "type_key": "jcp" if ev_type == "JCP" else "div",
            "rate": rate, "rate_color": None, "yield_ex": None,
            "yield_color": None, "related_to": "", "remarks": "",
            "classes": [], "future": False}


def test_ttm_excludes_future_ex_dates():
    """A dividend announced with a FUTURE ex-date stays out of the
    trailing 12M total (the old filter had only a lower bound)."""
    from datetime import timedelta
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [
        _prov_event((today - timedelta(days=100)).isoformat(), None, 0.10),
        _prov_event((today - timedelta(days=400)).isoformat(), None, 9.99),
        _prov_event((today + timedelta(days=30)).isoformat(), None, 5.00),
    ]
    for e in events:
        e["pay_date"] = e["ex_date"]
    svc._events_cache[_ev_key("TEST4")] = (_t.monotonic(), events)
    res = svc.overview("TEST4")
    by_label = {k["label"]: k for k in res["kpis"]}
    # 0.10 only — the future 5.00 never enters the trailing total
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 0,10"
    # the renamed card's tooltip says the date convention it uses
    assert "data-ex" in by_label["Proventos 12M (data-ex)"]["tooltip"]


def test_ttm_demands_a_real_ex_date():
    """An event whose event_date FELL BACK to a payment date (no
    ex-date shipped) stays OUT of the ex-date TTM window."""
    from datetime import timedelta
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [
        _prov_event((today - timedelta(days=100)).isoformat(), None, 0.10),
        # NO ex-date: the payment date carries it for display only —
        # the TTM must NOT count the 7.00
        _prov_event(None, (today - timedelta(days=50)).isoformat(), 7.00),
    ]
    for e in events:
        e["event_date"] = e["ex_date"] or e["pay_date"]
    svc._events_cache[_ev_key("TEST9")] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    by_label = {k["label"]: k for k in res["kpis"]}
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 0,10"


# ── the annual YoY compares with the PREVIOUS calendar year ─────────────────

def test_mensal_year_selector_payload():
    """[v2.0.20] The Mensal subtab: every year's 12-month breakdown in
    ONE payload + the year selector's list + the per-year summary; the
    DEFAULT year is the current calendar year when it has events (the
    user's ask — "period selector of years, default is current year")."""
    from datetime import date as _d
    import time as _t
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    y = _d.today().year
    events = [
        _prov_event(f"{y}-02-10", f"{y}-02-20", 1.0),
        _prov_event(f"{y}-02-25", f"{y}-03-05", 0.5),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 2.0, "JCP"),
        _prov_event(f"{y-1}-05-10", f"{y-1}-05-20", 3.0),
    ]
    svc._events_cache[_ev_key("TEST9")] = (_t.monotonic(), events)
    # a dense price series (one close per event month — the monthly
    # yield reads the last close ≤ each month's END)
    _pm = [
        (f"{y - 1}-05-01", 10.0), (f"{y - 1}-05-30", 10.0),
        (f"{y}-02-01", 20.0), (f"{y}-02-27", 20.0),
        (f"{y}-08-01", 40.0), (f"{y}-08-30", 40.0),
    ]
    svc._price_map = lambda *a, **k: (
        [d for d, _ in _pm], [c for _, c in _pm])
    res = svc.mensal("TEST9")
    assert res["status"] == "ok"
    # the years list rides NEWEST-first; the default is the current year
    assert res["years"] == [str(y), str(y - 1)]
    assert res["year"] == str(y)
    # the current year's rows: fev (2 events, total 1,50) + ago (JCP 2,00)
    rows = res["months"][str(y)]
    assert [r["label"] for r in rows] == ["fev", "ago"]
    fev = rows[0]
    assert fev["events"] == 2
    assert fev["total"]["text"] == "R$ 1,500000"
    # Δ% vs the previous month WITH events: ago 2,00 vs fev 1,50 → +33,33%
    ago = rows[1]
    assert ago["delta_br"] == "33,33%"
    assert ago["jcp"]["text"] == "R$ 2,000000"
    # the year summary: 3 events, total 3,50, best month ago
    ys = res["year_summary"][str(y)]
    assert ys["events"] == 3
    assert ys["best_month"]["label"] == "ago"
    # the previous year's own block rides the same payload (no refetch)
    assert res["months"][str(y - 1)][0]["label"] == "mai"


def test_anual_yoy_compares_with_the_previous_calendar_year():
    """2025 (2,00) vs 2024 (1,00) → +100% — the old code compared 2025
    with the NEWER 2026 and printed -33%.
    [v2.1.12] the CURRENT calendar year reads "(parcial)" and its Δ%
    stays "—" (mistral 1 + deepseek 4 — a running total never compares
    against a full year); the fixture's years all sit in the past/future
    so only the newest of them wears the flag when it IS the current
    year — here the tests use year+1 (future) so no flag fires.
    [v2.1.14] the FIRST recorded year (events from June) now reads its
    own COVERAGE flag "(parcial — dados a partir de jun/…)" — the
    source's window starts there, not the payer's calendar."""
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    # [v2.1.12] all three years sit in the FUTURE — none of them is the
    # current calendar year, so none wears the "(parcial)" flag (the
    # partial-year read has its own dedicated test below)
    year = date.today().year + 3
    events = [_prov_event(f"{y}-06-01", f"{y}-06-30", float(yi))
              for yi, y in enumerate((year - 2, year - 1, year), 1)]
    svc._events_cache[_ev_key("TEST4")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    res = svc.anual("TEST4")
    tbl = res["sections"][0]
    by_year = {r[0]: r for r in tbl["rows"]}
    # [v2.1.14] the oldest year's key wears the coverage flag (its
    # first event lands in June — the window's edge)
    oldest = by_year[f"{year - 2} (parcial — dados a partir de jun/{year - 2})"]
    assert oldest[6] == "—"          # no previous → still no YoY
    # newest first, delta vs the PREVIOUS calendar year (3.00 vs 2.00
    # → 50%; 2.00 vs 1.00 → 100% — the old code read −33%/+100% the
    # other way around, comparing with the NEWER year)
    assert by_year[str(year)][6] == "50,00%"
    assert by_year[str(year - 1)][6] == "100,00%"


def test_anual_current_year_is_parcial_with_no_yoy():
    """[v2.1.12] mistral 1 + deepseek 4 — the CURRENT calendar year is a
    running total: the row reads "(parcial)" and the Δ% reads "—"
    (never a half-built year against the previous full one)."""
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [_prov_event(f"{y}-06-01", f"{y}-06-30", float(yi))
              for yi, y in enumerate(
                  (today.year - 2, today.year - 1, today.year), 1)]
    svc._events_cache[_ev_key("TEST4P")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    tbl = svc.anual("TEST4P")["sections"][0]
    by_year = {r[0]: r for r in tbl["rows"]}
    cur = by_year[f"{today.year} (parcial)"]
    assert cur[6] == "—"
    # the PREVIOUS full year keeps its honest YoY
    assert by_year[str(today.year - 1)][6] == "100,00%"


# ── the 5A average + the last PAID event (the v2.0.9 round) ───────────────────

def test_5a_average_labels_the_event_bearing_years():
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    year = date.today().year + 1
    events = [_prov_event(f"{y}-06-01", f"{y}-06-30", 1.0)
              for y in (year - 3, year - 2, year - 1)]
    svc._events_cache[_ev_key("TEST9")] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    by_label = {k["label"]: k for k in res["kpis"]}
    card = by_label["Média dos Anos com Eventos (5A)"]
    assert card["value"] == "R$ 1,00"
    # the tooltip names the EVENT-BEARING COMPLETE years it rode
    # (the current year is never "complete")
    assert str(year - 2) in card["tooltip"] and "eventos" in card["tooltip"]


def test_last_paid_event_is_chosen_by_payment_date():
    """Two paid events whose payment dates do NOT follow their ex-date
    order: the card names the LATEST cash that landed."""
    from datetime import timedelta
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    today = date.today()
    events = [
        # ex LATER, paid EARLIER
        _prov_event((today - timedelta(days=80)).isoformat(),
                    (today - timedelta(days=70)).isoformat(), 9.99),
        # ex EARLIER, paid LATER ← the last pagamento realizado
        _prov_event((today - timedelta(days=100)).isoformat(),
                    (today - timedelta(days=40)).isoformat(), 0.10),
    ]
    for e in events:
        e["event_date"] = e["ex_date"]
    svc._events_cache[_ev_key("TEST9")] = (_t.monotonic(), events)
    res = svc.overview("TEST9")
    sec = next(s for s in res["sections"]
               if s.get("type") == "two_column"
               and "Último pagamento" in s.get("left_title", ""))
    pay_row = sec["left_rows"][0]            # "Data de pagamento"
    # the 0.10's payment (40 days ago) is the most recent cash — the
    # 9.99's (70 days ago) is NOT the last despite its later ex-date
    dd, mm, yy = (today - timedelta(days=40)).isoformat()[8:10], \
        (today - timedelta(days=40)).isoformat()[5:7], \
        (today - timedelta(days=40)).isoformat()[:4]
    assert pay_row["value"] == f"{dd}/{mm}/{yy}"

def test_anual_tables_read_newest_first():
    """[v2.0.14→v2.0.20 REVERSED AGAIN] The user's ask this round ("is
    sorted by asc 2025 then 2026, i want newest first"): the per-year
    events table reads NEWEST-FIRST (bank-statement style, like the
    DVA table and the month-ledger tables); the charts keep their own
    chronological axis and the YoY stays order-independent (each year vs
    its own previous calendar year)."""
    from webui.services.proventos import ProventosService
    import time as _t
    svc = ProventosService()
    year = date.today().year + 1
    events = [_prov_event(f"{y}-06-01", f"{y}-06-30", float(yi))
              for yi, y in enumerate((year - 2, year - 1, year), 1)]
    svc._events_cache[_ev_key("TEST4")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    res = svc.anual("TEST4")
    tbl = res["sections"][0]
    years_read = [r[0] for r in tbl["rows"]]
    assert years_read == sorted(years_read, reverse=True), years_read


def test_v2015_dva_table_order_is_explicitly_oldest_first(monkeypatch):
    """[v2.0.15→v2.0.16 RENAMED INTENT] The user reported the DVA table
    direction THREE times — the third report named the exact live state
    ("at the top we have 2011, at the end still 2025" — tested "with
    many companies"): the 15-exercise history reads BANK-STATEMENT
    style, the most recent exercise at the TOP. The order stays EXPLICIT
    (no upstream promise — sorted by data_fim_exerc right here):
    DESCENDING for the table, ASCENDING for the chart labels (a chart's
    x-axis is time, oldest → newest, left → right)."""
    import skills.cvm.dividends.modes.annual as annual_mode
    from webui.services.proventos import ProventosService

    def _mk(order):
        periods = [
            {"data_fim_exerc": f"{y}-12-31", "accounts": {
                "7.08.04.02": {"valor_brl": 10.0 * y},
                "7.08.04.01": {"valor_brl": 1.0 * y},
                "7.08.04": {"valor_brl": 11.0 * y},
            }} for y in range(2018, 2026)]
        return {"status": "ok",
                "periods": periods if order == "asc" else
                           list(reversed(periods))}

    for order in ("desc", "asc"):
        # the mode's own order varies; the VIEW's order must not
        monkeypatch.setattr(annual_mode, "annual",
                            lambda company, periods: _mk(order))
        svc = ProventosService()
        svc._events = lambda tk: [
            _chip_ev(rate=1.13, yield_ex=0.113),
            _chip_ev(rate=0.87, ex_date="2025-06-01",
                     event_date="2025-06-01", pay_date="2025-06-20",
                     year=2025),
        ]
        svc._price_map = staticmethod(
            lambda tk, a, b: (["2025-12-31", "2026-12-31"], [20.0, 10.0]))
        r = svc.anual("PETR4")
        assert r["status"] == "ok"
        dva = next(s for s in r["sections"]
                   if s.get("type") == "table"
                   and s["title"].startswith("Proventos Declarados na DVA"))
        years = [str(row[0]) for row in dva["rows"]]
        # [v2.0.16] the TABLE reads NEWEST-FIRST (2025 at the top, the
        # oldest at the end — bank-statement style)
        assert years == sorted(years, reverse=True), f"{order}: {years}"
        assert years[0] == "2025" and years[-1] == "2018"
        # the CHART reads the time-series direction (oldest → newest,
        # left → right)
        chart = next(s for s in r["sections"]
                     if s.get("type") == "chart"
                     and "DVA por Exercício" in s["title"])
        labels = chart["chart_data"]["data"]["labels"]
        assert labels == sorted(labels), f"{order}: {labels}"
        # [v2.0.20] the FIRST table reads NEWEST-FIRST (the user's ask
        # this round — "i want newest first"; the charts keep their
        # chronological axis)
        first = r["sections"][0]
        fy = [str(row[0]) for row in first["rows"]]
        assert fy == sorted(fy, reverse=True), f"{order}: {fy}"


# ── [v2.1.0] the mensal charts' raw fields + the restored overview charts ──────

def test_v210_mensal_raw_fields_and_the_restored_overview_charts():
    """[v2.1.0] (1) The Mensal rows carry the RAW numbers the charts read
    (div/jcp/rend/total in R$/ação + yield as the raw fraction — the
    client used to re-parse the PT-BR chip strings; the 12-month axis
    needs them). (2) The Visão Geral's aggregation charts are BACK (the
    user's call: "restore charts to visao geral, as they are ment to
    ALL period recorded") — Proventos por Ano (stacked, every recorded
    year) + Sazonalidade dos Pagamentos (12 months over the whole
    history)."""
    import time as _t
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    from datetime import date as _d
    y = _d.today().year
    events = [
        _prov_event(f"{y}-02-10", f"{y}-02-20", 1.0),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 2.0, "JCP"),
        _prov_event(f"{y-1}-05-10", f"{y-1}-05-20", 3.0),
    ]
    svc._events_cache[_ev_key("TEST9")] = (_t.monotonic(), events)
    # a dense price series (one close per event month — the monthly
    # yield reads the last close ≤ each month's END)
    _pm = [
        (f"{y - 1}-05-01", 10.0), (f"{y - 1}-05-30", 10.0),
        (f"{y}-02-01", 20.0), (f"{y}-02-27", 20.0),
        (f"{y}-08-01", 40.0), (f"{y}-08-30", 40.0),
    ]
    svc._price_map = lambda *a, **k: (
        [d for d, _ in _pm], [c for _, c in _pm])

    res = svc.mensal("TEST9")
    rows = res["months"][str(y)]
    fev = next(r for r in rows if r["label"] == "fev")
    # the raw numbers: div 1,00 · jcp 0 · total 1,00 · yield the raw
    # fraction 1,00 ÷ 20,00 = 0,05 (the [v2.1.4] price map serves the
    # month-end close 20,00 — the old no-price-map None stays a gap in
    # the overview charts below)
    assert fev["div_raw"] == 1.0 and fev["jcp_raw"] == 0.0
    assert fev["rend_raw"] == 0.0 and fev["total_raw"] == 1.0
    assert fev["yield_raw"] == 0.05
    ago = next(r for r in rows if r["label"] == "ago")
    assert ago["jcp_raw"] == 2.0 and ago["total_raw"] == 2.0

    # (2) [v2.1.4] the overview charts read MONTH BY MONTH over the
    # WHOLE recorded window ("display per month all the avaiable
    # data"): the composition is stacked per MONTH (MM/AAAA labels,
    # no month skipped) and the yield rides the same monthly axis —
    # one line per event-bearing month, null where there is no
    # provento/price. The Sazonalidade keeps the 12-month read.
    ov = svc.overview("TEST9")
    charts = {s.get("title"): s for s in ov["sections"]
              if s.get("type") == "chart"}
    comp = charts["Composição Mensal por Tipo (R$/ação)"]
    labels = comp["chart_data"]["data"]["labels"]
    ds = {d["label"]: d["data"] for d in
          comp["chart_data"]["data"]["datasets"]}
    # the window: {y-1}-05 … the LATER of (today, the announced future
    # event's own month) — every month present, no skipping.
    from datetime import date as _date
    _d0 = _date(y - 1, 5, 1)
    _end_y, _end_m = y, 8
    _today = _date.today()
    if (_today.year, _today.month) > (_end_y, _end_m):
        _end_y, _end_m = _today.year, _today.month
    _d1 = _date(_end_y, _end_m, 1)
    _nmonths = (_d1.year - _d0.year) * 12 + (_d1.month - _d0.month) + 1
    assert labels[0] == f"05/{y - 1}"
    assert labels[-1] == f"{_end_m:02d}/{_end_y}"
    assert len(labels) == _nmonths
    by_label = dict(zip(labels, ds["Dividendo"]))
    assert by_label[f"05/{y - 1}"] == 3.0
    assert by_label[f"02/{y}"] == 1.0
    assert by_label[f"08/{y}"] == 0.0
    jcp_by_label = dict(zip(labels, ds["JCP"]))
    assert jcp_by_label[f"08/{y}"] == 2.0
    assert sum(ds["Dividendo"]) == 4.0 and sum(ds["JCP"]) == 2.0
    # the months WITHOUT events ride as zero (never skipped)
    assert by_label[f"06/{y - 1}"] == 0.0
    # the monthly yield: one point per event-bearing month whose month
    # END has passed AND has a close (a future month is a gap — the
    # honest read; spanGaps connects the points that exist).
    _today = _d.today()
    _yld_valid = 1                                   # {y-1}-05: always past
    if _today >= _d(y, 2, 28):
        _yld_valid += 1                              # {y}-02: 1,00 / 20,00
    if _today >= _d(y, 8, 31):
        _yld_valid += 1                              # {y}-08: 2,00 / 40,00
    if _yld_valid >= 2:
        yld = charts["Yield de cada mês (%)"]
        yld_labels = yld["chart_data"]["data"]["labels"]
        yld_data = yld["chart_data"]["data"]["datasets"][0]["data"]
        assert yld_labels == labels
        yld_by_label = dict(zip(yld_labels, yld_data))
        assert yld_by_label[f"05/{y - 1}"] == 30.0    # 3,00 ÷ 10,00
        if _today >= _d(y, 2, 28):
            assert yld_by_label[f"02/{y}"] == 5.0     # 1,00 ÷ 20,00
        # months without provento are null (a gap, never an invented 0)
        assert yld_by_label[f"06/{y - 1}"] is None
        assert yld["chart_data"]["data"]["datasets"][0]["spanGaps"] is True
    else:
        assert "Yield de cada mês (%)" not in charts
    saz = charts["Sazonalidade dos Pagamentos (R$/ação)"]
    data = saz["chart_data"]["data"]["datasets"][0]["data"]
    assert len(data) == 12
    assert data[1] == 1.0          # fev (current year)
    assert data[4] == 3.0          # mai (last year)
    assert data[7] == 2.0          # ago
    assert sum(data) == 6.0


# ═══ [v2.1.1] THE PROVENTOS TRIO — same order, payment-date seasonality ══════


def test_v211_overview_chart_order_and_the_pay_date_seasonality():
    """[v2.1.1] The user's ask — "make those 3 pages display the chart in
    same order… this page you restored out of order, not the same as
    anual": the Visão Geral's charts read the Anual subtab's own order
    (composition → yield → context-last) and the Sazonalidade buckets by
    the PAYMENT date (minimax 4 — the chart is titled "Sazonalidade dos
    PAGAMENTOS" but bucketed the ex-date month; a JCP paid ~2 months
    later sat in the wrong month, against the house rule "cash credits
    on the payment date")."""
    import time as _t
    from webui.services.proventos import ProventosService
    from datetime import date as _d
    y = _d.today().year
    svc = ProventosService()
    # an ex-fev/pay-abr JCP: the seasonality reads ABRIL (payment), two
    # same-month events, one LAST-year event — plus one more
    # guaranteed-past LAST-year event so the monthly yield line always
    # has its ≥2 points whatever the day the suite runs (the {y-1}-05
    # and {y-1}-08 month-ends are always past)
    events = [
        _prov_event(f"{y}-02-10", f"{y}-04-15", 2.0, "JCP"),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 1.0),
        _prov_event(f"{y-1}-08-10", f"{y-1}-08-20", 4.0),
        _prov_event(f"{y-1}-05-10", f"{y-1}-06-15", 1.0),
    ]
    svc._events_cache[_ev_key("TEST10")] = (_t.monotonic(), events)
    # a price map with month-end closes so the monthly yield renders
    svc._price_map = lambda *a, **k: (
        [f"{y-1}-05-30", f"{y-1}-08-30", f"{y-1}-12-31",
         f"{y}-03-31", f"{y}-06-30", f"{y}-09-30"],
        [100.0, 100.0, 100.0, 100.0, 100.0, 100.0])

    ov = svc.overview("TEST10")
    titles = [s.get("title") for s in ov["sections"] if s.get("type") == "chart"]
    # THE ORDER: composition first, the yield line second, the
    # sazonalidade LAST (the Anual trio's own order — DVA's position)
    # [v2.1.1 · the trio rework] the ANUAL is the template.
    # [v2.1.2 · the trio UNIFIED] all three ride ONE fin-charts-grid
    # SIDE BY SIDE. [v2.1.4] the visão geral's own pair reads MONTHLY
    # granularity ("display per month all the avaiable data"): the
    # composition + the yield are per-MONTH over the whole recorded
    # window; the sazonalidade keeps the 12-month read. No shares
    # count for TEST10 → the R$/ação fallback title.
    assert titles == ["Composição Mensal por Tipo (R$/ação)",
                      "Yield de cada mês (%)",
                      "Sazonalidade dos Pagamentos (R$/ação)"]
    assert [s.get("full_row") for s in ov["sections"]
            if s.get("type") == "chart"] == [None, None, None]
    # the monthly yield: the guaranteed-past event months read their
    # own points (month total ÷ the last close ≤ the month end)
    yld = next(s for s in ov["sections"]
               if s.get("title") == "Yield de cada mês (%)")
    ylabels = yld["chart_data"]["data"]["labels"]
    ydata = yld["chart_data"]["data"]["datasets"][0]["data"]
    ymap = dict(zip(ylabels, ydata))
    assert ymap[f"05/{y - 1}"] == 1.0     # 1,00 ÷ 100,00
    assert ymap[f"08/{y - 1}"] == 4.0     # 4,00 ÷ 100,00
    assert ymap[f"07/{y - 1}"] is None    # no provento — a gap, not 0
    # the seasonality buckets by the PAYMENT month (abril, not fevereiro)
    saz = next(s for s in ov["sections"]
               if s.get("title") == "Sazonalidade dos Pagamentos (R$/ação)")
    data = saz["chart_data"]["data"]["datasets"][0]["data"]
    assert data[3] == 2.0          # abr — the payment month
    assert data[1] == 0.0         # fev — the ex month stays empty
    assert data[5] == 1.0          # jun — the last-year event's payment
    assert data[7] == 5.0          # ago — the two same-month events (1,0 + 4,0)


# ═══ [v2.1.2] THE $ VALUE TRIO — the third charts read the VALUE ═════════════


def test_v212_overview_seasonality_reads_the_r_value(monkeypatch):
    """[v2.1.2] The user's ask — "Sazonalidade dos Pagamentos… isnt the
    $ value but R$/ação": the trio's third chart reads the VALUE of the
    proventos in R$ (rate × total de ações na data-ex, stacked by type
    — the DVA chart's own presentation) whenever a share count exists;
    the R$/ação read is the FALLBACK only when none does."""
    import time as _t
    from webui.services.proventos import ProventosService
    from datetime import date as _d
    y = _d.today().year
    svc = ProventosService()
    events = [
        _prov_event(f"{y}-02-10", f"{y}-04-15", 2.0, "JCP"),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 1.0),
        _prov_event(f"{y-1}-08-10", f"{y-1}-08-20", 4.0),
    ]
    svc._events_cache[_ev_key("TEST12")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: (
        [f"{y-1}-12-31", f"{y}-03-31", f"{y}-06-30", f"{y}-09-30"],
        [100.0, 100.0, 100.0, 100.0])
    # the shares engine answers 1.000.000 actions for every date
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.shares.shares_at",
        lambda tk, ref: 1_000_000)

    ov = svc.overview("TEST12")
    charts = [s for s in ov["sections"] if s.get("type") == "chart"]
    saz = charts[2]
    # the VALUE title (the dynamic unit — peak 5.000.000 → R$ milhões)
    # + the stacked-by-type datasets (the DVA presentation)
    assert saz["title"] == "Sazonalidade dos Pagamentos (R$ milhões)"
    assert [d["label"] for d in saz["chart_data"]["data"]["datasets"]] == [
        "Dividendo", "JCP", "Rendimento", "Atual. Monetária",
        "Restituição", "Outros"]
    by_label = {d["label"]: d["data"] for d in
                saz["chart_data"]["data"]["datasets"]}
    # abr: the JCP 2,0 × 1.000.000 ações = 2.000.000 → 2,0 (em R$ mi)
    assert by_label["JCP"][3] == 2.0
    assert by_label["JCP"][1] == 0.0
    # ago: the two same-month dividends (1,0 + 4,0) × 1.000.000 → 5,0
    assert by_label["Dividendo"][7] == 5.0
    # the y-axis names the unit; NO full_row (side by side with the pair)
    assert saz["chart_data"]["options"]["scales"]["y"]["title"]["text"] \
        == "R$ milhões"
    assert saz.get("full_row") is None
    # the payment-month bucketing survives the value rework (abr, ago)
    assert sum(by_label["JCP"]) == 2.0
    assert sum(by_label["Dividendo"]) == 5.0


def test_v212_mensal_history_value_twin(monkeypatch):
    """[v2.1.2→v2.1.4] The Mensal's third chart reads the VALUE (rate ×
    total de ações, divided into the dynamic unit server-side; None
    months = honest gaps) with the R$/ação series as the fallback when
    no share count exists. [v2.1.4] the payload ships PER-YEAR blocks
    with ALL 12 months (the user's ask: "display just per year and
    dont skip months if empty") — the year selector switches the third
    chart like its two siblings."""
    import time as _t
    from webui.services.proventos import ProventosService
    from datetime import date as _d
    y = _d.today().year
    svc = ProventosService()
    events = [
        _prov_event(f"{y}-02-10", f"{y}-02-20", 1.0),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 2.0, "JCP"),
        _prov_event(f"{y-1}-05-10", f"{y-1}-05-20", 3.0),
    ]
    svc._events_cache[_ev_key("TEST13")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    # 2.000.000 ações on every date EXCEPT the oldest month's ex-date
    # (that month rides a None — an honest gap, never a fake zero)
    real = {"count": 2_000_000}

    # [v2.1.14] the class lane: TEST13 ends in '3' → _event_value asks
    # for the ON count (shares_at(tk, ref, "on")) — the fake accepts
    # the class arg (the [v2.1.14] 3-arg engine signature).
    def _shares(tk, ref, share_class=None):
        return real["count"] if ref and ref >= f"{y}-01-01" else None
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.shares.shares_at", _shares)

    res = svc.mensal("TEST13")
    hist = res["history"]
    assert hist["has_value"] is True
    # ONE unit across every year (peak 4.000.000 → R$ milhões; the
    # year selector never re-scales the axis under the reader)
    assert hist["unit"] == "R$ milhões"
    # the CURRENT year's block: ALL 12 months, zero floor
    blk = hist["years"][str(y)]
    assert len(blk["labels"]) == 12 and blk["labels"][1] == "fev"
    assert blk["share"]["div"][1] == 1.0
    assert blk["share"]["jcp"][7] == 2.0
    assert blk["share"]["div"][0] == 0.0       # months without events: zero
    # the VALUE twin: rate × ações ÷ 1e6 (2,0 · 4,0), the empty months
    # ZERO (nothing paid), never a gap
    assert blk["value"]["div"][1] == 2.0
    assert blk["value"]["jcp"][7] == 4.0
    assert blk["value"]["div"][0] == 0.0
    # the LAST year's block: the share series reads its own months…
    prev = hist["years"][str(y - 1)]
    assert prev["share"]["div"][4] == 3.0
    # …but the value twin reads the None gap there (no share count on
    # that ex-date — honest, never a fake zero)
    assert prev["value"]["div"][4] is None
    assert prev["value"]["div"][0] == 0.0      # its empty months are zero



def test_v212_mensal_history_value_fallback_without_shares():
    """No share count at all → the per-year blocks' value reads None
    (the client renders the R$/ação series as the fallback — the chart
    never disappears; has_value False, no unit)."""
    import time as _t
    from webui.services.proventos import ProventosService
    from datetime import date as _d
    y = _d.today().year
    svc = ProventosService()
    svc._events_cache[_ev_key("TEST14")] = (_t.monotonic(), [
        _prov_event(f"{y}-02-10", f"{y}-02-20", 1.0),
    ])
    svc._price_map = lambda *a, **k: ([], [])
    res = svc.mensal("TEST14")
    assert res["history"]["has_value"] is False
    assert res["history"]["unit"] == ""
    assert res["history"]["years"][str(y)]["value"] is None



def test_v211_mensal_history_payload():
    """[v2.1.1→v2.1.4] The Mensal subtab's THIRD chart data — the
    Anual's "Composição por Tipo" with monthly data. [v2.1.4] the
    payload ships PER-YEAR blocks with ALL 12 months (the user's ask:
    "display just per year and dont skip months if empty") — the chart
    follows the year selector like its two siblings."""
    import time as _t
    from webui.services.proventos import ProventosService
    from datetime import date as _d
    y = _d.today().year
    svc = ProventosService()
    events = [
        _prov_event(f"{y}-02-10", f"{y}-02-20", 1.0),
        _prov_event(f"{y}-08-10", f"{y}-08-20", 2.0, "JCP"),
        _prov_event(f"{y-1}-05-10", f"{y-1}-05-20", 3.0),
    ]
    svc._events_cache[_ev_key("TEST11")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])

    res = svc.mensal("TEST11")
    hist = res["history"]
    assert sorted(hist["years"]) == [str(y - 1), str(y)]
    blk = hist["years"][str(y)]
    # ALL 12 months on the axis — the empty months read ZERO (the
    # month gaps of the old flat axis are gone; the chart tells the
    # whole year's cadence)
    assert len(blk["labels"]) == 12
    assert blk["labels"][1] == "fev" and blk["labels"][7] == "ago"
    assert blk["share"]["div"][1] == 1.0      # fev
    assert blk["share"]["jcp"][7] == 2.0      # ago
    assert blk["share"]["div"][0] == 0.0      # jan — zero, not skipped
    prev = hist["years"][str(y - 1)]
    assert prev["share"]["div"][4] == 3.0      # mai do ano passado



# ══════════════════════════════════════════════════════════════════════════
# FROM test_dividends_engine.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_dividends_engine.py — the dividends DPA engine area
# (skills.cvm.calculations.engines.dividends).
#
# The v1.26.1 "DPA doesn't display anything while the company has
# proventos" fix — the TWO merged sources:
#
# 1. THE SHARE-CLASS CORRECTION — the B3 API stores PETR3+PETR4 rows
# under the SAME ticker; SUM(rate) used to double-count — now the
# group keeps ONE row, the ISIN match when cotahist knows the class.
# 2. THE DDM AGENDA MERGE with NO duplicates (same type + dates within
# 5 days + rates within 2%) — DDM-only events surface, B3 rows win
# collisions.
# 3. THE CONTRACT — periods cover BOTH sources' dates; a ticker with
# nothing in EITHER source → None (no data), the contract the
# ratios mode distinguishes from 0.0.
#
# Run:  python -m pytest tests/webui/test_dividends_engine.py -v
# ══════════════════════════════════════════════════════════════════════════

# B3 cash_dividends for DUAL4 — a dual-class issuer (both classes stored
# under the same ticker, the API's shape):
#   E1: DIVIDENDO 1,00 — PR3 + PR6 rows, SAME dates (payment 2024-03-01)
#   E2: JCP different rates per class — PR3 0,50 / PR6 0,80 (payment
#       2025-03-01); cotahist knows DUAL4 = ...PR6 → 0,80 counts.
# DDM agenda for DUAL4:
#   E3: Dividendo 2,00 ex 2026-01-15 (NOT in B3 — the missing-event case)
#   E4: JCP 0,81 ex 2025-02-02 (a DUPLICATE of E2: 1 day off, rate
#       within 2% — must NOT double-count)
_DUAL_B3 = [
    # (label, isin, approved, ldp, rate, payment)
    ("DIVIDENDO", "BRDUALACNPR3", "2024-01-15", "2024-02-01", 1.00, "2024-03-01"),
    ("DIVIDENDO", "BRDUALACNPR6", "2024-01-15", "2024-02-01", 1.00, "2024-03-01"),
    ("JRS CAP PROPRIO", "BRDUALACNPR3", "2025-01-10", "2025-02-01", 0.50, "2025-03-01"),
    ("JRS CAP PROPRIO", "BRDUALACNPR6", "2025-01-10", "2025-02-01", 0.80, "2025-03-01"),
]
_DUAL_DDM = [
    # (tipo, value, record, ex, payment)
    ("Dividendo", 2.00, "2026-01-10", "2026-01-15", "2026-02-01"),
    ("JCP", 0.81, "2025-02-01", "2025-02-02", "2025-03-02"),
]


@pytest.fixture()
def div_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    b3 = tmp_path / "b3"
    ddm = tmp_path / "ddm"
    b3.mkdir(parents=True, exist_ok=True)
    ddm.mkdir(parents=True, exist_ok=True)

    c = sqlite3.connect(str(b3 / "dividends.db"))
    c.executescript(B3DIV_SCHEMA)
    for label, isin, ap, ldp, rate, pay in _DUAL_B3:
        c.execute("INSERT INTO cash_dividends (ticker, label, isin_code, "
                  "approved_on, last_date_prior, rate, payment_date) "
                  "VALUES (?,?,?,?,?,?,?)",
                  ("DUAL4", label, isin, ap, ldp, rate, pay))
    c.commit()
    c.close()

    # cotahist — DUAL4's class ISIN (the PR6 preferred share)
    k = sqlite3.connect(str(b3 / "cotahist.db"))
    k.execute("CREATE TABLE cotahist (symbol TEXT, isin TEXT)")
    k.execute("INSERT INTO cotahist VALUES ('DUAL4', 'BRDUALACNPR6')")
    k.commit()
    k.close()

    d = sqlite3.connect(str(ddm / "dividends.db"))
    d.executescript(DDM_SCHEMA)
    for tipo, value, rec, ex, pay in _DUAL_DDM:
        d.execute("INSERT INTO dividends (ticker, tipo, value, record_date, "
                  "ex_date, payment_date) VALUES (?,?,?,?,?,?)",
                  ("DUAL4", tipo, value, rec, ex, pay))
    d.commit()
    d.close()

    # fresh merged-events memo (module-level 60s TTL cache)
    from skills.cvm.calculations.engines import dividends as _div
    _div._events_memo.clear()
    return tmp_path


def test_dpa_dual_class_not_doubled(div_root):
    """E1 exists as TWO class rows (PR3 + PR6, same rate 1,00) — the old
    SUM(rate) counted 2,00; the class-corrected merge counts ONCE."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    assert dividends_at("DUAL4", "2024-06-30") == pytest.approx(1.00)


def test_dpa_class_rate_picked_by_isin(div_root):
    """E2 carries DIFFERENT rates per class (0,50 ON vs 0,80 PN) — the
    ticker's ISIN (...PR6, from cotahist) wins: 0,80, not 1,30."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    assert dividends_at("DUAL4", "2025-06-30") == pytest.approx(0.80)


def test_dpa_ddm_merge_and_dedupe(div_root):
    """E3 (DDM-only, 2,00) counts in the TTM window ending 2026-06-30 —
    the 'DPA missing while the company pays' fix. E4 (the DDM duplicate
    of E2: 1 day off, rate within 2%) must NOT add on top of E2."""
    from skills.cvm.calculations.engines.dividends import dividends_at
    # window 2025-06-30..2026-06-30: only E3 (DDM-only)
    assert dividends_at("DUAL4", "2026-06-30") == pytest.approx(2.00)
    # window 2024-06-30..2025-06-30: E2 (0,80) + E4 duplicate NOT added
    assert dividends_at("DUAL4", "2025-06-30") == pytest.approx(0.80)


def test_dpa_periods_cover_merged_sources(div_root):
    """[v2.2.1.16] the periods ride the EX-ANCHOR dates (data com / the
    DDM ex-date — the documented TTM basis): the DPA step function
    changes when an event's ANCHOR crosses the trailing window, not
    when its payment lands (the old payment-preferred dates 2024-03-01 /
    2025-03-01 are the OLD basis's artifact).
    """
    from skills.cvm.calculations.engines.dividends import dividends_periods
    dates = [p["date"] for p in dividends_periods("DUAL4")]
    # the events' own anchors: B3 data com (2024-02-01, 2025-02-01) +
    # the DDM-only ex date — and NOTHING else (E4 stays a duplicate).
    assert dates == ["2024-02-01", "2025-02-01", "2026-01-15"]


def test_dpa_no_data_returns_none(div_root):
    """A ticker with nothing in EITHER source → None (no data), the
    contract the ratios mode distinguishes from 0.0."""
    from skills.cvm.calculations.engines import dividends as _div
    _div._events_memo.clear()
    assert _div.dividends_at("NOTHR4", "2025-06-30") is None



# ══════════════════════════════════════════════════════════════════════════
# FROM test_ddm_series.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_ddm_series.py — the DDM/BCC series-math area.
#
# [v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
# per-round test files — one file per AREA): every series-math test the
# three external-review rounds shipped (the v2.0.8 annualization/
# rolling-12m fixes, the v2.0.9 DDM fetcher YTD-continuity fixes, the
# v2.0.10 ytd_months/full_12m_window rules) now lives in its ONE topical
# home, merged with the same area's future tests:
#
# - juros/macro annualization compounds on base 252 (never d*252)
# - the rolling 12m acumulado compounds AND demands 12 CONSECUTIVE
# calendar months (a gap poisons the window, no silent bridging)
# - the skill helper and the webui service agree (no forked numerics)
# - the poupança/CDI 12m lines ride the same compounded basis
# - a missing month inside a year NULLS the fetchers' acumulados
# (média no ano / acumulado no ano / the site's own acumulado)
# - ytd_months starts in JANUARY; full_12m_window spans EXACTLY 12
# - [v2.0.11] a month whose own observation failed to parse poisons
# the window too (dates alone are not continuity — openai 1.5)
#
# Run:  python -m pytest tests/webui/test_ddm_series.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. the annualization compounds (the v2.0.8 round, openai P1) ────────────

def test_annualize_compounds_base_252():
    """0.05% a.d. → ~13.42% a.a. compounded, NOT the 12.60% simple d*252."""
    from webui.services.macro import _annualize
    assert _annualize(None) is None
    assert _annualize(0.0) == pytest.approx(0.0)
    # ((1 + 0.0005)^252 - 1) * 100 ≈ 13.4255%
    assert _annualize(0.05) == pytest.approx(13.4255, abs=1e-3)
    assert _annualize(0.05) > 0.05 * 252.0   # strictly above the simple take


def test_skill_annualize_rate_matches_the_service():
    from skills.bcb.macro.helpers import annualize_rate
    from webui.services.macro import _annualize
    assert annualize_rate(0.04) == _annualize(0.04)


# ── 2. the rolling 12m: compounded + consecutive months ────────────────────

def test_rolling_12m_compounds():
    """Twelve months of 0.5% → 6.17% compounded (a plain sum read 6.00)."""
    from webui.services.macro import _rolling_12m
    monthly = [{"ref_date": f"2025-{m:02d}", "value": 0.5}
               for m in range(1, 13)]
    out = _rolling_12m(monthly)
    assert out[10]["acum_12m"] is None            # 11 months only
    assert out[11]["acum_12m"] == pytest.approx(6.1678, abs=1e-3)


def test_rolling_12m_gap_poisons_the_window():
    """12 AVAILABLE observations spanning 13 calendar months (a missing
    month) are NOT a 12-month window — no silent bridging."""
    from webui.services.macro import _rolling_12m
    monthly = ([{"ref_date": f"2024-{m:02d}", "value": 0.5}
                for m in range(1, 13)]
               + [{"ref_date": f"2025-{m:02d}", "value": 0.5}
                  for m in (2, 3, 4, 5)])          # 2025-01 is missing
    out = _rolling_12m(monthly)
    assert out[-1]["acum_12m"] is None


def test_skill_accumulate_12m_compounds_and_guards_gaps():
    from skills.bcb.macro.helpers import accumulate_12m
    ok = [{"ref_date": f"2025-{m:02d}", "value": 0.5} for m in range(1, 13)]
    assert accumulate_12m(ok)[-1]["acum_12m"] == pytest.approx(6.1678, abs=1e-3)
    gapped = ([{"ref_date": f"2024-{m:02d}", "value": 0.5}
               for m in range(1, 13)]
              + [{"ref_date": "2025-03", "value": 0.5}])  # 2025-01/02 missing
    assert accumulate_12m(gapped)[-1]["acum_12m"] is None


# ── 3. the poupança/CDI 12m compounded basis ────────────────────────────────

def test_poup_12m_compounds_from_monthly_yields():
    """Flat 0.5%/month × 12 → 6.17% compounded — the same basis the CDI
    line uses (the source's summed field stays on the labeled KPI)."""
    from webui.services.poupanca import _poup_12m
    obs = [{"ref_date": f"2025-{m:02d}", "month_value": 0.5}
           for m in range(1, 13)]
    assert _poup_12m(obs) == {"2025-12": pytest.approx(6.1678, abs=1e-3)}
    # a None month (the fixture's jul gap) poisons every window over it
    obs[6]["month_value"] = None
    assert _poup_12m(obs) == {}


def test_cdi_12m_requires_consecutive_months():
    from webui.services.poupanca import _cdi_12m
    obs = ([{"ref_date": f"2024-{m:02d}", "month_value": 12.0}
            for m in range(1, 13)]
           + [{"ref_date": f"2025-{m:02d}", "month_value": 12.0}
              for m in (2, 3)])                     # 2025-01 missing
    out = _cdi_12m(obs)
    # the window ENDING at 2024-12 is intact and still reads
    assert out["2024-12"] == pytest.approx(12.0, abs=1e-9)
    # every window spanning the missing 2025-01 is poisoned (2025-02/03)
    assert "2025-02" not in out and "2025-03" not in out


# ── 4. the fetchers' YTD continuity (a gap nulls the acumulado) ─────────────

def test_juros_gap_nulls_the_media_no_ano():
    """A missing month inside the year: the média no ano is None (a
    bridged average never reads as a complete year-to-date)."""
    from data_sources.ddm.juros.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 1.0, "Mar": 1.0, "Abr": 1.0}}}
    # Fev missing → the chain breaks at Mar
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["media_no_ano"] == pytest.approx(1.0)
    assert by_ref["2026-03"]["media_no_ano"] is None   # the gap
    assert by_ref["2026-04"]["media_no_ano"] is None


def test_poupanca_gap_nulls_the_acumulado_no_ano():
    from data_sources.ddm.poupanca.fetcher import flatten_matrix_to_observations
    matrix = {"years": [2026], "months": ["Jan", "Fev", "Mar", "Abr"],
              "matrix": {2026: {"Jan": 0.5, "Mar": 0.6, "Abr": 0.6}}}
    out = flatten_matrix_to_observations(matrix)
    by_ref = {o["ref_date"]: o for o in out}
    assert by_ref["2026-01"]["acumulado_no_ano"] == pytest.approx(0.5)
    assert by_ref["2026-03"]["acumulado_no_ano"] is None
    assert by_ref["2026-03"]["acumulado_12m"] is None


def test_inflation_gap_nulls_the_site_acumulado():
    """The SITE's year_acumulado bridges its own gaps — the fetcher
    validates what it parsed: a broken year chain nulls it."""
    import data_sources.ddm.inflation.fetcher as f
    html = (
        "<table><tr><td>Ano</td><td>Jan</td></tr>"
        "<tr><td>2026</td><td>0,5</td></tr></table>"
        "<table>"
        "<tr><td>Mes/Ano</td><td>Indice</td><td>Acum ano</td><td>Acum12m</td></tr>"
        # DESC: Abr (no Mar before it → Jan-Fev gap at Fev)
        "<tr><td>Abr/2026</td><td>0,40</td><td>2,00</td><td>5,00</td></tr>"
        "<tr><td>Fev/2026</td><td>0,30</td><td>0,80</td><td>4,00</td></tr>"
        "<tr><td>Jan/2026</td><td>0,50</td><td>0,50</td><td>3,00</td></tr>"
        "</table>")
    rows = f.parse_historical_table(html)
    by_ref = {r["ref_date"]: r for r in rows}
    # Jan's chain is fine; Fev's too (Jan→Fev consecutive); Abr's is NOT
    # (Fev→Abr skips Mar) — the site's 2,00 was a bridged YTD
    assert by_ref["2026-01"]["year_acumulado"] == pytest.approx(0.5)
    assert by_ref["2026-02"]["year_acumulado"] == pytest.approx(0.8)
    assert by_ref["2026-04"]["year_acumulado"] is None


# ── 5. the month-chain helpers (ytd/12m window rules) ────────────────────────

def test_consecutive_months_helper():
    from data_sources.ddm._parsers import consecutive_months, months_apart
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-12", "2027-01"])
    assert months_apart("2026-01", "2026-03") == 2
    assert months_apart("bad", "2026-03") is None


def test_ytd_months_and_full_12m_window():
    from data_sources.ddm._parsers import (
        consecutive_months, full_12m_window, ytd_months,
    )
    # consecutive_months keeps its own contract
    assert consecutive_months(["2026-01", "2026-02", "2026-03"])
    assert not consecutive_months(["2026-01", "2026-03"])
    assert consecutive_months(["2026-02"])          # one element: "consecutive"
    # ytd: a February start is NOT a year-to-date (openai 1.8)
    assert not ytd_months(["2026-02", "2026-03"])
    assert ytd_months(["2026-01", "2026-02", "2026-03"])
    assert not ytd_months([])
    # 12m: EXACTLY twelve consecutive (openai 1.9)
    assert full_12m_window([f"2025-{m:02d}" for m in range(1, 13)])
    assert not full_12m_window(["2026-01", "2026-02"])          # partial
    assert not full_12m_window(                                  # 13 months
        [f"2025-{m:02d}" for m in range(1, 13)] + ["2026-01"])
    assert not full_12m_window(                                  # 12 with a gap
        ["2025-01", "2025-02", "2025-04"] + [f"2025-{m:02d}"
                                             for m in range(5, 14)])


# ── 6. [v2.0.11] a blank month value poisons the window (openai 1.5) ────────

def test_inflation_blank_month_value_nulls_the_windows():
    """A row whose month cell failed to PARSE (month_value None) still
    counted as a calendar month in the continuity check — the site's
    acumulado cells kept their numbers while a month of data was
    missing. The window refs now require the observation itself; a
    None month nulls its own row's acumulados and poisons every
    window over it."""
    import data_sources.ddm.inflation.fetcher as f
    html = (
        "<table><tr><td>Ano</td><td>Jan</td></tr>"
        "<tr><td>2026</td><td>0,5</td></tr></table>"
        "<table>"
        "<tr><td>Mes/Ano</td><td>Indice</td><td>Acum ano</td><td>Acum12m</td></tr>"
        # Mar's own monthly cell is BLANK (parse fails) — continuity by
        # DATES alone would still pass Jan→Fev→Mar→Abr.
        "<tr><td>Abr/2026</td><td>0,40</td><td>2,00</td><td>5,00</td></tr>"
        "<tr><td>Mar/2026</td><td></td><td>1,70</td><td>4,50</td></tr>"
        "<tr><td>Fev/2026</td><td>0,30</td><td>0,80</td><td>4,00</td></tr>"
        "<tr><td>Jan/2026</td><td>0,50</td><td>0,50</td><td>3,00</td></tr>"
        "</table>")
    rows = f.parse_historical_table(html)
    by_ref = {r["ref_date"]: r for r in rows}
    # Jan/Fev: their own observations are fine and their chains are
    assert by_ref["2026-01"]["year_acumulado"] == pytest.approx(0.5)
    assert by_ref["2026-02"]["year_acumulado"] == pytest.approx(0.8)
    # Mar's own row: no month value → no honest acumulado of any kind
    assert by_ref["2026-03"]["month_value"] is None
    assert by_ref["2026-03"]["year_acumulado"] is None
    assert by_ref["2026-03"]["acumulado_12m"] is None
    # Abr: the YTD chain can no longer span the blank Mar (the window
    # refs exclude it — dates alone are not continuity)
    assert by_ref["2026-04"]["year_acumulado"] is None



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2110_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE BDRs FAMILY: the failure-mask fix + the 365-day window + the seed
# ══════════════════════════════════════════════════════════════════════

class TestBdrs:
    def test_non_ok_ddm_answers_the_error_not_a_partial_union(
            self, monkeypatch):
        """[v2.1.10] openai 1.5 — a broken DDM source never renders as a
        BDR-only partial agenda: any non-ok status answers None (the
        family's own error path)."""
        import webui.services.dividendos as dmod

        def _broken(order_by="value", direction="desc", limit=0):
            return {"status": "error", "error": "corrupt db"}

        monkeypatch.setattr(dmod, "_dividends_list", _broken)
        assert dmod._agenda() is None

        def _raising(order_by="value", direction="desc", limit=0):
            raise RuntimeError("boom")

        monkeypatch.setattr(dmod, "_dividends_list", _raising)
        assert dmod._agenda() is None

    def test_ok_empty_ddm_still_unions(self, monkeypatch):
        """An ok-but-empty DDM agenda is legitimate — the union applies."""
        import webui.services.dividendos as dmod
        monkeypatch.setattr(
            dmod, "_dividends_list",
            lambda order_by="value", direction="desc", limit=0:
                {"status": "ok", "dividends": []})
        monkeypatch.setattr(dmod, "_bdr_b3_union", lambda ddm_bdrs: [
            {"ticker": "AAPL34", "tipo": "Dividendo", "value": 1.0,
             "record_date": "", "ex_date": "2026-12-01",
             "payment_date": "2026-12-10", "source": "b3"}])
        agenda = dmod._agenda()
        assert agenda is not None
        assert [d["ticker"] for d in agenda] == ["AAPL34"]

    def test_the_bdr_window_widened_to_365_days(self):
        """[v2.1.10] The widened BDR union window, pinned for
        real — a 30-day window held a handful of semiannual
        payers at best. (v2.1.12.1: this was a literal
        `assert 365 == 365` no-op; it now reads the constant
        it documents.)"""
        from webui.services import dividendos as dmod
        assert dmod._BDR_UNION_WINDOW_DAYS == 365



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE PARTIAL-YEAR Δ% (mistral 1 + deepseek 4)
# ══════════════════════════════════════════════════════════════════════

class TestPartialYearDelta:

    def test_the_current_year_reads_parcial_and_no_yoy(self, monkeypatch):
        """The Anual table's current-year row: "(parcial)" on the year
        cell, "—" on the Δ% — never a half-built year vs a full one."""
        from datetime import date as _d
        import webui.services.proventos as pv
        monkeypatch.setattr(
            pv.ProventosService, "_events",
            lambda self, tk, offline=False: [
                # 2024: 1 event (the honest YoY baseline for 2025)
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2024-06-10", "pay_date": "2024-06-30",
                 "event_date": "2024-06-10", "year": 2024},
                # last year: 2 events; this year: 1 so far
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2025-06-10", "pay_date": "2025-06-30",
                 "event_date": "2025-06-10", "year": 2025},
                {"type": "Dividendo", "type_key": "div", "rate": 1.0,
                 "ex_date": "2025-11-10", "pay_date": "2025-11-30",
                 "event_date": "2025-11-10", "year": 2025},
                {"type": "Dividendo", "type_key": "div", "rate": 0.5,
                 "ex_date": f"{_d.today().year}-02-10",
                 "pay_date": f"{_d.today().year}-02-28",
                 "event_date": f"{_d.today().year}-02-10",
                 "year": _d.today().year},
            ])
        out = pv.ProventosService().anual("PETR4")
        sec = out["sections"][0]
        # newest first: the CURRENT year is row 0
        assert sec["rows"][0][0] == f"{_d.today().year} (parcial)"
        assert sec["rows"][0][6] == "—"          # Δ% suppressed
        # the PREVIOUS full year keeps its honest YoY
        assert sec["rows"][1][0] == str(_d.today().year - 1)
        assert sec["rows"][1][6] == "100,00%"   # the pct spec has no sign



# ══════════════════════════════════════════════════════════════════════
# [v2.1.14] THE MERCADO → PROVENTOS POLISH ROUND
# (openai P2 x3: the honest per-event DPA labels, the calendar axis and
# the Último Pagamento fallback + the roadmap BDRX seed disclosure)
# ══════════════════════════════════════════════════════════════════════

# Two B3 natives (no *34) — the Visão Geral's own slice of the agenda.
_DIV_NATIVES = [
    {"ticker": "PETR4", "tipo": "Dividendo", "value": 1.0,
     "record_date": "2026-11-05", "ex_date": "2026-11-10",
     "payment_date": "2026-11-20"},
    {"ticker": "VALE3", "tipo": "JCP", "value": 0.5,
     "record_date": "2026-11-06", "ex_date": "2026-11-12",
     "payment_date": "2026-11-25"},
]


class TestDividendosV2114:

    def test_kpi_label_says_soma_de_dpa(self, monkeypatch):
        """[v2.1.14] openai P2 — "Valor Total" summed per-share amounts
        across events and read as cash: the label now says what it sums
        (DPA por evento), and the tooltip keeps the per-share warning."""
        import webui.services.dividendos as dmod
        monkeypatch.setattr(dmod, "_agenda", lambda: list(_DIV_NATIVES))
        import skills._freshness as fr
        monkeypatch.setattr(fr, "get_freshness",
                            lambda: {"ddm-dividends":
                                     "2026-11-29T17:50:18"})
        out = dmod.DividendosService().overview()
        labels = [k["label"] for k in out["kpis"]]
        assert "Soma de DPA (por evento)" in labels
        assert "Valor Total" not in labels
        k = [x for x in out["kpis"]
             if x["label"] == "Soma de DPA (por evento)"][0]
        assert "não se somam em caixa" in k["tooltip"]
        # the freshness line: the freshest DDM record (registro) date +
        # the last sync stamp (the juros template)
        assert "DDM Dividendos" in out["freshness"]
        assert "06/11/2026" in out["freshness"]
        assert "29/11 17:50" in out["freshness"]

    def test_calendar_axis_sums_dpa_per_share(self, monkeypatch):
        """[v2.1.14] openai P2 — the daily bars SUM per-share amounts
        across securities (DPA somado do dia), never cash paid: the
        y-axis says what it measures."""
        import webui.services.dividendos as dmod
        monkeypatch.setattr(dmod, "_agenda", lambda: list(_DIV_NATIVES))
        out = dmod.DividendosService().calendario()
        chart = [s for s in out["sections"] if s["type"] == "chart"][0]
        y = chart["chart_data"]["options"]["scales"]["y"]
        assert y["title"]["text"] == "Soma de DPA (R$/ação)"

    def test_ultimo_pagamento_fallback_when_no_upcoming(self, monkeypatch):
        """[v2.1.14] openai P2 — with NO future dates left in the
        window, days[-1] is the LAST day with an event (a paid one): the
        KPI says "Último Pagamento" + the honest tooltip; a future-carrying
        agenda keeps the "Próximo" label."""
        import webui.services.dividendos as dmod
        # far-past payments only → upcoming is empty
        past = [dict(_DIV_NATIVES[0], payment_date="2020-01-10"),
                dict(_DIV_NATIVES[1], payment_date="2020-02-15")]
        monkeypatch.setattr(dmod, "_agenda", lambda: past)
        k0 = dmod.DividendosService().calendario()["kpis"][0]
        assert k0["label"] == "Último Pagamento"
        assert "Sem pagamentos futuros na agenda" in k0["tooltip"]
        assert k0["value"] == "15/02/2020"          # the LAST paid day
        # upcoming exists → the plain "Próximo" label stays
        future = [dict(_DIV_NATIVES[0], payment_date="2099-01-10")]
        monkeypatch.setattr(dmod, "_agenda", lambda: future)
        k0 = dmod.DividendosService().calendario()["kpis"][0]
        assert k0["label"] == "Próximo Pagamento"
        assert "Sem pagamentos futuros" not in k0["tooltip"]

    def test_bdrs_carries_the_bdrx_seed_note(self, monkeypatch):
        """[v2.1.14] roadmap BDRX — the BDRs subtab SAYS the coverage
        state: the seed count when the index read answers (the agenda
        covers the BDRX constituents), the softer "already-synced only"
        when it doesn't."""
        import webui.services.dividendos as dmod
        agenda = list(_DIV_NATIVES) + [
            {"ticker": "AAPL34", "tipo": "Dividendo", "value": 1.70,
             "record_date": "2026-11-01", "ex_date": "2026-11-05",
             "payment_date": "2026-11-15", "source": "b3"}]
        monkeypatch.setattr(dmod, "_agenda", lambda: agenda)
        # the seed answers: the count rides the agenda table's note
        monkeypatch.setattr(
            "data_sources.b3.dividends.sync_engine._bdrx_tickers",
            lambda: ["AAPL34", "MSFT34"])
        out = dmod.DividendosService().bdrs()
        tbl = [s for s in out["sections"] if s["type"] == "table"][0]
        assert "Semente BDRX: 2 tickers" in tbl["note"]
        assert "Soma de DPA (BDR)" in [k["label"] for k in out["kpis"]]
        # the seed read is down but the agenda HAS BDRs → the softer note
        monkeypatch.setattr(
            "data_sources.b3.dividends.sync_engine._bdrx_tickers",
            lambda: [])
        out2 = dmod.DividendosService().bdrs()
        tbl2 = [s for s in out2["sections"] if s["type"] == "table"][0]
        assert "BDRX indisponível neste momento" in tbl2["note"]

    def test_bdrs_empty_agenda_names_the_blind_seed(self, monkeypatch):
        """[v2.1.14] roadmap BDRX — an empty BDR agenda AND an empty
        seed: the degradation message says the next sync may STILL miss
        the universe (the honest "coverage may be incomplete")."""
        import webui.services.dividendos as dmod
        monkeypatch.setattr(dmod, "_agenda", lambda: list(_DIV_NATIVES))
        monkeypatch.setattr(
            "data_sources.b3.dividends.sync_engine._bdrx_tickers",
            lambda: [])
        out = dmod.DividendosService().bdrs()
        assert "Sem BDRs na agenda atual" in out["_error"]
        assert ("BDRX indisponível — sem os constituintes"
                in out["_error"])
        # the seed answering keeps the original message (the window is
        # the why, not the coverage)
        monkeypatch.setattr(
            "data_sources.b3.dividends.sync_engine._bdrx_tickers",
            lambda: ["AAPL34"])
        out2 = dmod.DividendosService().bdrs()
        assert "Sem BDRs na agenda atual" in out2["_error"]
        assert "cobertura BDR pode estar incompleta" not in out2["_error"]


# ════════════════════════════════════════════════════════════════════════════
# [v2.1.14] THE NUMERICAL-INTEGRITY ROUND — split-adjusted DPA, the rest ≠
# renda split, the unit combine on the events path, the DDM enrichment of a
# B3-null rate, the _event_value class basis and the consistência coverage
# note.
# ════════════════════════════════════════════════════════════════════════════

from tests.webui.conftest import _seed_b3_events  # noqa: E402  (already imported — kept for the local seeders below)


def _seed_b3_stock_dividends(tmp_path, monkeypatch, rows):
    """[v2.1.14] A tiny b3 dividends.db carrying stock_dividends rows —
    the split chain's own seeder ((label, approved, ldp, factor) tuples;
    the conftest kit creates only cash_dividends)."""
    p = tmp_path / "b3-dividends-sd.db"
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE stock_dividends (
        ticker TEXT, label TEXT, isin_code TEXT, approved_on TEXT,
        last_date_prior TEXT, factor REAL, asset_issued TEXT,
        remarks TEXT)""")
    conn.executemany(
        "INSERT INTO stock_dividends (ticker, label, isin_code, "
        "approved_on, last_date_prior, factor, asset_issued, remarks) "
        "VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()

    import data_sources.b3.dividends.catalog as b3cat

    def _connect(read_only=True):
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(b3cat, "connect", _connect)
    # the chain caches per ticker per process — every test re-seeds its
    # own rows, so the cache must read them afresh
    from webui.services import proventos as _ps
    _ps._SPLIT_FACTOR_CACHE.clear()
    return p


def test_v2114_split_adjusted_rate_chain(tmp_path, monkeypatch):
    """[v2.1.14] openai P0 — the split chain: a position-DOUBLING split
    (B3 percent form: factor 100) with ex-date AFTER the dividend halves
    the adjusted rate (the dividend was paid on pre-split shares); a
    split BEFORE the ex-date does NOT (the rate is already on the
    post-split count); the grupamento 0,01 (the direct-ratio form,
    100→1) multiplies the adjusted rate ×100; the per-ISIN duplicate
    rows fold (the chain compounds ONCE, not per row); the as_of bound
    keeps a LATER split from discounting a year-end-bounded read."""
    _seed_b3_stock_dividends(tmp_path, monkeypatch, [
        # SPLT4: the doubling split ex 2024-06-01 — TWICE (the ON + PN
        # ISIN twins under the same ticker) + a pre-2023 bonificação
        # +33,33% (percent form) — both compound
        ("SPLT4", "DESDOBRAMENTO", "BRSPLACNOR1", "2024-05-01",
         "2024-06-01", 100.0, "BRSPLACNOR1", ""),
        ("SPLT4", "DESDOBRAMENTO", "BRSPLACNPR1", "2024-05-01",
         "2024-06-01", 100.0, "BRSPLACNPR1", ""),
        ("SPLT4", "BONIFICACAO", "BRSPLACNOR1", "2022-05-01",
         "2022-06-01", 33.333333333, "BRSPLACNOR1", ""),
        # the redemption family — NEVER enters the chain
        ("SPLT4", "RESG TOTAL RV", "BRSPLACNOR1", "2023-01-01",
         "2023-02-01", 100.0, "BRSPLACNOR1", ""),
        # GRUP4: the 100→1 grupamento (direct ratio), ex 2026-06-01
        ("GRUP4", "GRUPAMENTO", "BRGRUPCNOR1", "2026-05-01",
         "2026-06-01", 0.01, "BRGRUPCNOR1", ""),
    ])
    from webui.services.proventos import (
        _split_factor_chain, _split_adjusted_rate)

    # the chains themselves: the deduped multipliers in date order (the
    # per-ISIN twins fold; the redemption row never rides)
    assert _split_factor_chain("SPLT4") == [
        ("2022-06-01", pytest.approx(1.3333333333)),
        ("2024-06-01", pytest.approx(2.0)),
    ]
    assert _split_factor_chain("GRUP4") == [("2026-06-01", pytest.approx(0.01))]

    # a dividend BEFORE the 2:1 split halves on today's count
    assert _split_adjusted_rate("SPLT4", "2024-01-15", 2.00) == \
        pytest.approx(1.00)
    # a dividend AFTER it rides the empty chain (no-op)
    assert _split_adjusted_rate("SPLT4", "2024-09-15", 2.00) == 2.00
    # before BOTH the split and the +33,33% bonus: 2,00 ÷ 2 ÷ 1,3333
    assert _split_adjusted_rate("SPLT4", "2021-01-15", 2.00) == \
        pytest.approx(0.75)
    # the grupamento (100→1): a pre-grupamento rate ×100 on today's
    # count; a post-grupamento rate rides the empty chain
    assert _split_adjusted_rate("GRUP4", "2025-01-15", 0.02) == \
        pytest.approx(2.00)
    assert _split_adjusted_rate("GRUP4", "2026-09-15", 2.00) == 2.00
    # as_of BOUND: a 2023 read of SPLT4 sees ONLY the chain up to
    # 2023-12-31 (the 2024 split must not discount it)
    assert _split_adjusted_rate("SPLT4", "2022-01-15", 1.3333333333,
                                as_of="2023-12-31") == \
        pytest.approx(1.0)
    # no rate / no anchor → the raw value stays (never an invented adj.)
    assert _split_adjusted_rate("SPLT4", "2024-01-15", None) is None
    assert _split_adjusted_rate("SPLT4", "", 2.00) == 2.00


def test_v2114_anual_reads_the_split_adjusted_totals(tmp_path, monkeypatch):
    """[v2.1.14] The anual table's per-year cells + Δ% + the stacked
    composition ride the ADJUSTED rates (one comparable basis across
    years), and the table note discloses it.
    [v2.2.1.18] THE FIXTURE MOVED INTO THE PAST (the .17 round's own
    missed update): the future-bound rule (as_of=None = TODAY) means a
    split effective in the FUTURE never compounds — the old fixture
    sat its whole world 3 years ahead (split effective year+2), so the
    .17 rule correctly stopped adjusting it and the test read the RAW
    R$ 2,00. The years are today−2/today−1 now: the split is history
    and the adjusted basis holds."""
    import time as _t
    year = date.today().year + 1
    _seed_b3_stock_dividends(tmp_path, monkeypatch, [
        # the doubling split BETWEEN the two event years (in the past)
        ("SPLT4", "DESDOBRAMENTO", "BRSPLACNOR1", f"{year - 1}-05-01",
         f"{year - 1}-06-01", 100.0, "BRSPLACNOR1", ""),
    ])
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    # year-2: two R$ 1,00 dividends PRE-split (→ 0,50 each adjusted,
    # total 1,00); year-1: one R$ 1,00 POST-split (total 1,00). The
    # adjusted Δ% reads 0,00% — the RAW read would show R$ 2,00 and
    # −50,00% (a fake cut invented by the share-count change).
    events = [_prov_event(f"{year - 2}-03-10", f"{year - 2}-03-30", 1.0),
              _prov_event(f"{year - 2}-09-10", f"{year - 2}-09-30", 1.0),
              _prov_event(f"{year - 1}-09-10", f"{year - 1}-09-30", 1.0)]
    svc._events_cache[_ev_key("SPLT4")] = (_t.monotonic(), events)
    svc._price_map = lambda *a, **k: ([], [])
    res = svc.anual("SPLT4")
    tbl = res["sections"][0]
    by_year = {r[0]: r for r in tbl["rows"]}
    # [v2.1.14] the first recorded year (first event in March) wears the
    # COVERAGE flag — the same label rule the yoy test pins
    y_first = f"{year - 2} (parcial — dados a partir de mar/{year - 2})"
    assert by_year[y_first][5]["text"] == "R$ 1,000000"
    # [v2.2.1.18] the fixture's second year IS the current calendar
    # year now (the past-shifted world) — the row wears the current
    # year's own "(parcial)" coverage label
    y_last = (str(year - 1)
              if str(year - 1) != str(date.today().year)
              else f"{year - 1} (parcial)")
    assert by_year[y_last][5]["text"] == "R$ 1,000000"
    # a CURRENT partial year carries no full-year Δ% (the honest "—")
    assert by_year[y_last][6] == "—"
    # the note discloses the basis
    assert "DPA ajustado por desdobramentos/grupamentos" in tbl["note"]
    # the stacked composition rides the same basis (both years 1,00)
    comp = next(s for s in res["sections"] if s.get("type") == "chart"
                and "Composição Anual" in s["title"])
    ds = {d["label"]: d["data"] for d in
          comp["chart_data"]["data"]["datasets"]}
    assert ds["Dividendo"][0] == pytest.approx(1.0)   # year-2 adjusted
    assert ds["Dividendo"][1] == pytest.approx(1.0)   # year-1


def test_v2114_rest_excluded_from_ttm_income_and_payout(monkeypatch):
    """[v2.1.14] Restituição ≠ renda: the TTM card / yield / payout read
    INCOME ONLY (a rest-heavy window used to fabricate payout > 100%);
    the "Restituição 12M" card rides beside with the excluded cash; the
    sazonalidade (cash planning) keeps ALL types; the year-end YIELD
    excludes rest too (a yield on returned capital is not a yield)."""
    from datetime import timedelta
    import time as _t
    from webui.services.proventos import ProventosService
    svc = ProventosService()
    today = date.today()
    rest_ev = _prov_event((today - timedelta(days=100)).isoformat(),
                          (today - timedelta(days=90)).isoformat(), 5.00)
    rest_ev["type"], rest_ev["type_key"] = \
        "Restituição de Capital", "rest"
    div_ev = _prov_event((today - timedelta(days=80)).isoformat(),
                         (today - timedelta(days=70)).isoformat(), 1.00)
    for e in (rest_ev, div_ev):
        e["event_date"] = e["ex_date"]
    svc._events_cache[_ev_key("RSTT4")] = (_t.monotonic(), [rest_ev, div_ev])
    svc._price_map = lambda *a, **k: ([], [])
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.price.price_at",
        lambda tk, d: 20.0)
    # LPA (12M) = 10 ÷ 10 shares = R$ 1,00 → payout = income ÷ 1,00
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.dre.earnings.ttm_earnings_at",
        lambda tk, d: 10.0)
    monkeypatch.setattr(
        "skills.cvm.calculations.engines.shares.shares_at",
        lambda tk, d, share_class=None: 10)

    res = svc.overview("RSTT4")
    by_label = {k["label"]: k for k in res["kpis"]}
    # INCOME ONLY: 1,00 (the 5,00 rest stays out); yield 1,00 ÷ 20,00
    assert by_label["Proventos 12M (data-ex)"]["value"] == "R$ 1,00"
    assert by_label["Yield de Proventos (12M)"]["value"] == "5,00%"
    # payout 100% — with the rest wrongly inside it would read 600%
    assert by_label["Payout (TTM)"]["value"] == "100,00%"
    # the "Restituição 12M" card rides BESIDE the income card
    labels = [k["label"] for k in res["kpis"]]
    assert "Restituição 12M (data-ex)" in labels
    assert labels.index("Restituição 12M (data-ex)") == \
        labels.index("Proventos 12M (data-ex)") + 1
    assert by_label["Restituição 12M (data-ex)"]["value"] == "R$ 5,00"

    # the sazonalidade (cash planning) keeps ALL types — the R$ VALUE
    # chart (the shares fake answers 10) stacks the rest in: the
    # Dividendo bucket carries 10,00 (1,00 × 10 ações) and the
    # Restituição bucket 50,00 (5,00 × 10) — the rest NEVER vanishes
    # from the cash view
    saz = next(s for s in res["sections"] if s.get("type") == "chart"
               and s["title"].startswith("Sazonalidade"))
    ds = {d["label"]: d["data"] for d in
          saz["chart_data"]["data"]["datasets"]}
    assert sum(v for v in ds["Dividendo"] if v) == pytest.approx(10.0)
    assert sum(v for v in ds["Restituição"] if v) == pytest.approx(50.0)

    # the year-end YIELD excludes rest: 1,00 ÷ 10,00 (not 6,00 ÷ 10,00)
    yld = svc._year_end_yield(
        [dict(rest_ev, year=today.year), dict(div_ev, year=today.year)],
        [f"{today.year}-12-31"], [10.0], today.year, ticker="RSTT4")
    assert yld == pytest.approx(0.10)


def test_v2114_unit_combines_class_rates_on_the_events_path(
        tmp_path, monkeypatch):
    """[v2.1.14] deepseek 2 — a …11 ticker whose group carries the two
    CLASS rows (no UN row) combines even when the rates are EQUAL (the
    common case: 1,00 ON + 1,00 PN = 2,00 per unit); the disclosure
    rides the event's remarks."""
    _seed_b3_events(tmp_path, monkeypatch, [
        # the SAME event under the two class ISINs, EQUAL rates (the
        # class marker sits at ISIN [9:11] — the 12-char codes: root
        # padded so 'OR'/'PR' land at 9–10)
        ("UNT11", "DIVIDENDO", "BRUNTTACNOR1", "2026-04-10",
         "2026-05-02", 1.00, "", "2026-05-30", ""),
        ("UNT11", "DIVIDENDO", "BRUNTTACNPR1", "2026-04-10",
         "2026-05-02", 1.00, "", "2026-05-30", ""),
    ])
    from webui.services.proventos import ProventosService
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: ([], [])))
    svc = ProventosService()
    events = svc._fetch_events("UNT11")
    # ONE event, the combined unit rate (the old equal-rate path kept
    # grp[0] and understated the unit 2×)
    assert len(events) == 1
    assert events[0]["rate"] == pytest.approx(2.00)
    assert "1 ON + 1 PN" in events[0]["remarks"]
    assert events[0]["classes"] == 1


def test_v2114_ddm_enriches_a_b3_null_rate(tmp_path, monkeypatch):
    """[v2.1.14] openai P1 1.4 — a B3 twin carrying NO rate + a DDM row
    that HAS one: the B3 row is ENRICHED (rate + yield-at-ex + the
    provenance remark) instead of both being discarded; the collision
    rule otherwise stays (a true duplicate still drops the DDM row)."""
    p = tmp_path / "ddm-dividends.db"
    dconn = sqlite3.connect(p)
    dconn.executescript(DDM_SCHEMA)
    # (a) the ENRICH twin: the B3 JCP row has rate NULL; (b) a true
    # duplicate of the B3 Dividendo row (same type, ±1 day, same rate)
    dconn.executemany(
        "INSERT INTO dividends (ticker, tipo, value, record_date, "
        "ex_date, payment_date, synced_at) VALUES (?,?,?,?,?,?,?)",
        [("PETR4", "JCP", 0.90, "2026-06-04", "2026-06-05",
          "2026-06-30", "2026-11-01"),
         ("PETR4", "Dividendo", 1.10, "2026-05-01", "2026-05-02",
          "2026-05-30", "2026-11-01")])
    dconn.commit()
    dconn.close()

    import data_sources.ddm.dividends.catalog as ddm_cat

    def _ddm_connect(read_only=True):
        c = sqlite3.connect(p)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(ddm_cat, "connect", _ddm_connect)

    _seed_b3_events(tmp_path, monkeypatch, [
        # the rate-less B3 JCP twin (B3 knows the event, not the value)
        ("PETR4", "JRS CAP PROPRIO", "BRPETRACNPR6", "2026-05-10",
         "2026-06-04", None, "", "2026-06-30", ""),
        # the valued B3 Dividendo (the DDM duplicate drops against it)
        ("PETR4", "DIVIDENDO", "BRPETRACNPR6", "2026-04-10",
         "2026-05-02", 1.10, "", "2026-05-30", ""),
    ])
    from webui.services.proventos import ProventosService
    monkeypatch.setattr(
        ProventosService, "_price_map",
        staticmethod(lambda tk, a, b: (["2026-06-01"], [10.0])))
    svc = ProventosService()
    events = svc._fetch_events("PETR4")
    by_type = {(e["type"], e["ex_date"]): e for e in events}
    assert len(events) == 2
    # (a) the B3 JCP twin GAINED the DDM rate (source stays b3 — the
    # approved_on/remarks/class detail survive) + its yield-at-ex
    jcp = by_type[("JCP", "2026-06-04")]
    assert jcp["rate"] == pytest.approx(0.90)
    assert jcp["source"] == "b3"
    assert jcp["yield_ex"] == pytest.approx(0.09)   # 0,90 ÷ 10,00
    assert "Dados de Mercado" in jcp["remarks"]
    # (b) the true duplicate still drops (ONE Dividendo, B3's own rate)
    assert by_type[("Dividendo", "2026-05-02")]["rate"] == \
        pytest.approx(1.10)


def test_v2114_event_value_passes_the_class_suffix(monkeypatch):
    """[v2.1.14] _event_value asks the shares engine for the TICKER'S OWN
    class count — …3 → "on", …4–…8 → "pn", …11/letters → the issuer-wide
    basis (the 2-arg call) — a class rate × issuer-wide shares overstated
    the R$ total ~3×."""
    import skills.cvm.calculations.engines.shares as shares_mod
    from webui.services.proventos import ProventosService
    calls = []

    def _spy(tk, ref, share_class=None):
        calls.append((tk, ref, share_class))
        return 100

    monkeypatch.setattr(shares_mod, "shares_at", _spy)
    svc = ProventosService()
    ev = {"rate": 2.0, "ex_date": "2026-06-01", "event_date": "2026-06-01"}
    assert svc._event_value("PETR4", ev) == 200.0
    assert calls[-1] == ("PETR4", "2026-06-01", "pn")
    assert svc._event_value("PETR3", ev) == 200.0
    assert calls[-1] == ("PETR3", "2026-06-01", "on")
    assert svc._event_value("KLBN7", ev) == 200.0      # PNC → pn
    assert calls[-1] == ("KLBN7", "2026-06-01", "pn")
    # units/ETFs/FIIs (…11) and letter tails keep the issuer-wide basis
    assert svc._event_value("TAEE11", ev) == 200.0
    assert calls[-1] == ("TAEE11", "2026-06-01", None)
    assert svc._event_value("TEST", ev) == 200.0
    assert calls[-1] == ("TEST", "2026-06-01", None)


def test_v2114_consistencia_partial_year_coverage_note():
    """[v2.1.14] The consistência card names the FIRST recorded year's
    coverage edge ("2023 parcial — dados a partir de mar/2023") — a CAGR
    whose base year is 2023-with-10-months overstates the growth; a
    mid-history year with a late first event (2024's fevereiro) is just
    cadence and never flags; a January start never flags."""
    from webui.services.proventos import ProventosService
    cons = ProventosService._consistencia(
        {2023: 1.0, 2024: 2.0, 2025: 2.0}, [2023, 2024, 2025],
        {"div": 5.0, "jcp": 0.0},
        first_event_month={2023: 3, 2024: 2, 2025: 1})
    assert cons is not None
    # the coverage note rides the nums line (the client's chip strip)
    assert "2023 parcial — dados a partir de mar/2023" in cons["nums"]
    assert not any("2024 parcial" in n for n in cons["nums"])
    # a January edge never flags (the window genuinely covers the year)
    cons2 = ProventosService._consistencia(
        {2023: 1.0, 2024: 2.0}, [2023, 2024], {"div": 3.0},
        first_event_month={2023: 1, 2024: 1})
    assert not any("parcial" in n for n in cons2["nums"])


# ═══ [v2.2.2.4] THE DATE-SEMANTICS ROUND — the engine's own contract ═══
# F2 — the DDM merge never substitutes record_date for the ex-date: a
# row without ex_date reads an honest None data_ex (event_date falls
# back to the payment), never its com wearing the ex costume.

def test_the_ddm_merge_never_substitutes_record_date(
        tmp_path, monkeypatch, fake_ddm):
    """The agenda's record_date IS the data-com; a row shipping NO
    ex_date reads data_ex None (every surface reads "—"), and the
    merge's dedupe window guards the None (the pay match alone rides
    it — the old `or record_date` substitute presented the com as the
    data-ex AND indexed the dedupe on the invented date)."""
    import sqlite3
    # the fixture's db plus ONE record_date-only row
    db = fake_ddm
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO dividends VALUES "
        "('PETR4','Rendimento',0.20,'2026-10-06',NULL,"
        "'2026-11-15','2026-11-01')")
    conn.commit()
    conn.close()
    from webui.services.proventos import ProventosService
    events = ProventosService()._fetch_events("PETR4")
    no_ex = [e for e in events
             if e["source"] == "ddm" and e["rate"] == 0.20]
    assert len(no_ex) == 1
    ev = no_ex[0]
    # the honest empty (None or "" — the engine's _iso form) —
    # record_date never wears the ex costume
    assert ev["data_ex"] in (None, "")
    # the com stays the com (the model's own field)
    assert ev["data_com"] == "2026-10-06"
    # the event anchors on the payment when no ex exists
    assert ev["event_date"] == "2026-11-15"
    # the ex_date alias (the entitlement anchor the surfaces read)
    # reads empty too — the honest "—" everywhere
    assert ev["ex_date"] in (None, "")


def test_ddm_record_date_only_row_survives_and_com_dedupe(
        tmp_path, monkeypatch, fake_ddm):
    """[v2.2.2.5] the merge's two review residues (claude P2 x2):
    (a) an agenda row that ships ONLY a record_date (announced,
    nothing scheduled yet) kept hitting `not event_date: continue`
    and VANISHING from Proximos — event_date falls back to the com
    now; (b) a DDM row without ex_date and a different pay_date could
    duplicate the B3 row of the SAME com — the dedupe compares the
    com anchors too."""
    _seed_b3_events(tmp_path, monkeypatch, [
        ("PETR4", "JRS CAP PROPRIO", "BRPETRACNPR6", "2026-05-10",
         "2026-06-04", 0.30, "", "2026-06-30", "AGO 2026"),
    ])
    # extend the fake_ddm db with the two residue rows
    import sqlite3 as _sq
    p = tmp_path / "ddm-dividends.db"
    conn = _sq.connect(p)
    conn.execute(
        "INSERT INTO dividends VALUES (?,?,?,?,?,?,?)",
        ("PETR4", "Dividendo", 1.50, "2027-01-10", None, None,
         "2026-11-01"))      # (a) record_date-ONLY, no ex, no pay
    conn.execute(
        "INSERT INTO dividends VALUES (?,?,?,?,?,?,?)",
        ("PETR4", "JCP", 0.30, "2026-06-05", None, "2027-01-01",
         "2026-11-01"))      # (b) same com as the B3 JCP (±1d), no
                             # ex, a DIFFERENT pay date
    conn.commit()
    conn.close()
    from webui.services.proventos import ProventosService
    events = ProventosService()._fetch_events("PETR4")
    kinds = [(e["type"], e["ex_date"], round(e["rate"], 4), e["source"])
             for e in events]
    # (a) the record_date-only row SURVIVES — event_date falls back
    # to the com (2027-01-10), ex_date stays the honest None/empty
    row = next(e for e in events
               if (e.get("rate") or 0) == 1.50 and e["source"] == "ddm")
    assert not row["ex_date"]            # no ex on the source
    assert not row["pay_date"]           # no pay on the source
    assert row["event_date"] == "2027-01-10"   # the com fallback
    assert row["data_com"] == "2027-01-10"
    # (b) the same-com twin is a DUPLICATE of the B3 row (dropped) —
    # only ONE JCP around 2026-06-04/05 exists
    jcps = [k for k in kinds if k[0] == "JCP" and k[1] is not None
            and str(k[1]).startswith("2026-06")]
    assert jcps == [("JCP", "2026-06-04", 0.30, "b3")]


def test_two_distinct_same_com_ddm_declarations_survive(
        tmp_path, monkeypatch, fake_ddm):
    """[v2.2.2.6] openai's P2 — the CONVERSE pin the v2.2.2.5 test
    lacked: two DISTINCT near-com DDM declarations must BOTH survive.
    The DDM source's own PRIMARY KEY (ticker, record_date, tipo)
    already forbids literal same-com same-type twins — so the real
    hazard is the com-bridge eating PK-legal rows that DISAGREE with
    each other: a second filing three days apart (its com sits within
    the 5-day window of the first row's ex) and an installment twin
    (the first row's own ex, a later pay). The com-anchor bridge is
    for the B3-vs-DDM twins (the sources disagree on dates BY
    CONVENTION); the same bridge must not eat a DDM-vs-DDM pair that
    disagrees with itself.

    Three rows, one type, one rate, three coms (03-01 · 03-03 · 03-05
    — PK-legal): A (ex 03-02, pay 03-20) · B (ex 03-25, pay 04-20 —
    the second filing) · C (A's own ex 03-02, pay 05-20 — the
    installment twin). All three ride the merged events.

    Without the guard the bridge collapsed B and C into A (B's com
    03-03 within 5d of A's ex; C's ex == A's ex): the agenda
    published three declarations and the merge answered one."""
    import sqlite3
    _seed_b3_events(tmp_path, monkeypatch, [
        ("PETR4", "JRS CAP PROPRIO", "BRPETRACNPR6", "2026-05-10",
         "2026-06-04", 0.30, "", "2026-06-30", "AGO 2026"),
    ])
    p = fake_ddm
    conn = sqlite3.connect(p)
    conn.executemany(
        "INSERT INTO dividends VALUES (?,?,?,?,?,?,?)",
        [
            # A — the first declaration
            ("PETR4", "Dividendo", 0.40, "2027-03-01", "2027-03-02",
             "2027-03-20", "2026-11-01"),
            # B — the SECOND FILING: its com (03-03) sits 1 day from
            # A's ex — the com bridge alone used to eat it
            ("PETR4", "Dividendo", 0.40, "2027-03-03", "2027-03-25",
             "2027-04-20", "2026-11-01"),
            # C — the INSTALLMENT twin: A's own ex, a different pay —
            # the ex match alone used to eat it too
            ("PETR4", "Dividendo", 0.40, "2027-03-05", "2027-03-02",
             "2027-05-20", "2026-11-01"),
        ])
    conn.commit()
    conn.close()
    from webui.services.proventos import ProventosService
    events = ProventosService()._fetch_events("PETR4")
    trio = [e for e in events
            if e["source"] == "ddm" and e["rate"] == 0.40]
    # all THREE distinct declarations survive — none collapsed
    assert len(trio) == 3
    exes = sorted(e["ex_date"] for e in trio)
    pays = sorted(e["pay_date"] for e in trio)
    assert exes == ["2027-03-02", "2027-03-02", "2027-03-25"]
    assert pays == ["2027-03-20", "2027-04-20", "2027-05-20"]
