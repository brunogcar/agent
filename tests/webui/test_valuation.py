"""tests/webui/test_valuation.py — the valuation report area (the
company page's Múltiplos surface + the ratios diagnosis).

  1. MÚLTIPLOS MENOS COMUNS ([v1.26.1]) — the table became a colored
     heatmap (Métrica | Valor | Leitura; green/amber/red bands per
     direction, absence is not a verdict).
  2. THE RATIOS DIAGNOSIS NOTE ([v1.28.6 fix 1] + [v1.28.7]) — when
     every engine misses, ratios() says WHY: the DFP probe separates
     the FOUR failure families.

Run:  python -m pytest tests/webui/test_valuation.py -v
"""
from __future__ import annotations

import re

from tests.webui.conftest import REPO  # noqa: F401


# ── 1. Múltiplos Menos Comuns — the colored heatmap ──────────────────────────

def test_less_common_is_heatmap_with_verdict_colors():
    from skills.cvm.valuation.report.multiples import build_multiples_sections
    ratios = {
        "price": 10.0,
        "apa": 0.80,             # ≤ 1      → green "Barata"
        "ppa": 4.00,             # > 3      → red "Muito alavancado"
        "rbpa": 2.00,            # 1..3     → amber "Na faixa"
        "a_p_inverse": 1.25,     # ≥ 1 (high) → green "Favorável"
        "financial_leverage": 2.00,  # 1.5..3 → amber "Alavancagem média"
        "p_vpa": 2.50,           # 1..3     → amber "Na faixa"
        # p_cg / p_db / price_to_tangible_book absent → "—"
    }
    secs = build_multiples_sections(ratios)
    mc = [s for s in secs if s.get("title") == "Múltiplos Menos Comuns"]
    assert len(mc) == 1
    mc = mc[0]
    assert mc["type"] == "heatmap"
    assert mc["columns"] == ["Métrica", "Valor", "Leitura"]
    rows = {r[0]["text"]: r for r in mc["rows"]}
    assert rows["P/Ativos"][1]["bg"] == "rgba(34,197,94,0.2)"
    assert rows["P/Ativos"][2]["text"] == "Barata"
    assert rows["P/Passivos"][1]["bg"] == "rgba(220,38,38,0.2)"
    assert rows["P/Passivos"][2]["text"] == "Muito alavancado"
    assert rows["P/RB"][1]["bg"] == "rgba(245,158,11,0.2)"
    assert rows["P/RB"][2]["text"] == "Na faixa"
    assert rows["A/P"][2]["text"] == "Favorável"
    assert rows["A/P"][1]["bg"] == "rgba(34,197,94,0.2)"
    assert rows["A/PL"][2]["text"] == "Alavancagem média"
    # missing metric → uncolored "—" (absence is not a verdict)
    assert rows["P/Tangible Book"][1]["text"] == "—"
    assert rows["P/Tangible Book"][1]["bg"] == ""
    # the metric label keeps the formula tooltip
    assert rows["P/Ativos"][0]["tooltip"]


# ── 2. The ratios diagnosis note ─────────────────────────────────────────────

def test_ratios_diagnosis_note():
    """When every engine misses, ratios() says WHY — the [v1.28.7] DFP
    probe separates the FOUR failure families: 'companhia não encontrada',
    'resolvida mas SEM contas armazenadas' (interrupted sync), 'apenas
    demonstrações individuais' (engines read consolidado=1) and 'contas
    presentes mas nenhuma casou' (with a DRE sample to report)."""
    src = (REPO / "skills" / "cvm" / "valuation" / "modes" / "ratios.py").read_text(encoding="utf-8")
    # The literals are line-wrapped — merge adjacent string literals
    # before matching, then check the stable prefix + each new suffix.
    flat = re.sub(r'"\s*\n\s*"', '', src)
    assert "Financials unavailable: no data from calculations engines" in flat
    assert "companhia não encontrada no DFP" in flat
    assert "resolvida no DFP — porém SEM contas armazenadas" in flat
    assert "sincronização incompleta/interrompida; sincronize DFP/ITR" in flat
    assert "apenas demonstrações individuais no DFP" in flat
    assert "os motores leem a versão consolidada" in flat
    assert "contas no DFP mas nenhuma casou nos motores" in flat
    assert "relate estas contas para mapearmos o template" in flat
    # the probe counts contas + consolidado and samples the DRE lines
    assert "COALESCE(SUM(c.consolidado), 0)" in src
    assert "ORDER BY length(c.codigo) ASC" in src


# ── 3. [v2.1.5] Red Flags — the dead-warning-branch round ────────────────────
#
# minimax VF-1 + mistral V3: the engines None-guard exactly the cases the
# Red Flags rows were written to flag (p_vpa with PL <= 0, roe with lucro
# <= 0, ev_ebitda/net_debt_ebitda/interest_coverage with EBITDA/EBIT <= 0),
# so the ⚠ branches were DEAD — the rows read "— Sem dado"/"✓ OK". The
# tests below pin the fixed rows over a hand-built distressed ratios dict
# (the ratios-mode seam mocked, the same philosophy as the valuation
# suite's engine fixtures).

from datetime import date as _date, timedelta as _timedelta  # noqa: E402

_DISTRESSED = {
    "price": 2.0,
    "price_date": _date.today().isoformat(),
    "price_source": "cotahist",
    "total_shares": 1e9,
    "lpa": -2.5,                      # per-share loss present
    "lucro_liquido": -2.5e9,
    "patrimonio_liquido": -3e9,
    "ebit": -0.8e9,
    "ebitda": -0.5e9,
    "divida_bruta": 10e9,
    "caixa": 8e9,                     # net debt = +2e9
    "p_l": -5.0,                      # negative with lpa absent below
    "p_vpa": None,                    # ratios.py None-guards PL <= 0
    "roe": None,                      # registry None-guards lucro <= 0
    "ev_ebitda": None,                # registry None-guards EBITDA <= 0
    "net_debt_ebitda": None,          # registry None-guards EBITDA <= 0
    "divida_liquida_ebitda": -4.0,    # the TRAP: manual ratio, negative
    "interest_coverage": None,        # registry None-guards EBIT <= 0
    "current_ratio": 1.2,
    "altman_z": 0.5,
    "net_margin": -0.05,
    "fcf": -1e8,
    "dcf_margin_of_safety": 0.10,
}


def _red_flags(monkeypatch, ratios: dict) -> dict:
    """The Red Flags payload over a hand-built ratios dict (the
    ValuationService._ratios seam patched — deterministic, no DBs)."""
    from webui.services.valuation import ValuationService
    monkeypatch.setattr(ValuationService, "_ratios",
                        lambda self, tk: dict(ratios))
    payload = ValuationService()._build_red_flags("TEST4")
    assert payload.get("status") == "ok", payload.get("_error")
    return payload


def _rows(payload: dict) -> dict:
    """The Red Flags table rows keyed by the Verificação label."""
    sec = payload["sections"][0]
    return {row[0]: row for row in sec["rows"]}


def test_red_flags_negative_equity_warns(monkeypatch):
    """VF-1a — patrimonio_liquido <= 0 fires '⚠ Patrimônio negativo' (the
    old pvpa < 0 branch was dead: ratios.py None-guards p_vpa)."""
    rows = _rows(_red_flags(monkeypatch, _DISTRESSED))
    row = rows["P/VPA"]
    assert row[2] == "⚠ Patrimônio negativo"
    assert "R$" in str(row[1])          # the PL itself in the Leitura cell


def test_red_flags_negative_ebitda_with_net_debt(monkeypatch):
    """VF-1e — negative EBITDA with positive net debt reads '⚠ EBITDA ≤ 0
    com dívida líquida' — never the old '✓ OK' that the negative manual
    divida_liquida_ebitda (-4.0) produced against the > 3.0 threshold."""
    rows = _rows(_red_flags(monkeypatch, _DISTRESSED))
    assert rows["Dívida líquida / EBITDA"][2] == "⚠ EBITDA ≤ 0 com dívida líquida"


def test_red_flags_net_cash_negative_ebitda_not_leverage(monkeypatch):
    """VF-1e — negative EBITDA with NET CASH (net debt < 0) is 'sem
    sentido', not an over-leverage warning."""
    ratios = dict(_DISTRESSED, caixa=20e9)   # net debt = 10e9 - 20e9 < 0
    rows = _rows(_red_flags(monkeypatch, ratios))
    row = rows["Dívida líquida / EBITDA"]
    assert row[2] == "— Sem sentido (EBITDA não positivo)"
    assert not str(row[2]).startswith("⚠")


def test_red_flags_loss_rows_all_fire(monkeypatch):
    """VF-1b/1c/1d/1f — the prejuízo/EBITDA/EBIT warnings that the
    None-guarded ratios never delivered, in one pass."""
    ratios = dict(_DISTRESSED, lpa=None)     # the VF-1c "lpa absent" case
    rows = _rows(_red_flags(monkeypatch, ratios))
    assert rows["P/L"][2] == "— Sem sentido (prejuízo)"
    assert rows["ROE"][2] == "⚠ Prejuízo (ROE sem sentido)"
    assert rows["EV/EBITDA"][2] == "⚠ EBITDA negativo"
    assert rows["Cobertura de juros"][2] == "⚠ EBIT ≤ 0 (juros não cobertos)"


def test_red_flags_dcf_implausible_margin(monkeypatch):
    """VF-1g — a DCF margin of safety above 100% is its own warning
    ('modelo implausível'), not the blanket OK."""
    ratios = dict(_DISTRESSED, dcf_margin_of_safety=1.5)
    rows = _rows(_red_flags(monkeypatch, ratios))
    assert rows["Preço vs valor intrínseco (DCF)"][2] == \
        "⚠ Modelo implausível (margem > 100%)"


def test_red_flags_price_freshness_row(monkeypatch):
    """VF-2 — the Cotação row reads the price date: fresh (≤ 7 dias) =
    '✓ atualizada', stale = '⚠ Preço defasado (N dias)', absent = '— Sem
    cotação'; the payload carries price_date_br + price_source first-class."""
    fresh = _red_flags(monkeypatch, _DISTRESSED)
    rows = _rows(fresh)
    assert rows["Cotação"][2] == "✓ atualizada"
    assert rows["Cotação"][1].endswith("· COTAHIST")
    assert fresh["price_date_br"] == _date.today().strftime("%d/%m/%Y")
    assert fresh["price_source"] == "cotahist"

    stale_date = (_date.today() - _timedelta(days=30)).isoformat()
    stale = _red_flags(monkeypatch, dict(_DISTRESSED, price_date=stale_date))
    assert _rows(stale)["Cotação"][2] == "⚠ Preço defasado (30 dias)"

    absent = _red_flags(
        monkeypatch, dict(_DISTRESSED, price_date=None, price_source=None))
    assert _rows(absent)["Cotação"][2] == "— Sem cotação"
    assert absent["price_date_br"] is None


def test_red_flags_kpi_trio_sums(monkeypatch):
    """[v2.0.16/v2.0.17 contract, re-pinned for VF-2] Verificações =
    Com atenção + OK + Sem dado — the Cotação row's '✓ atualizada' counts
    as OK (startswith ✓), not as 'Sem dado'."""
    payload = _red_flags(monkeypatch, _DISTRESSED)
    rows = payload["sections"][0]["rows"]
    kpi = {k["label"]: int(k["value"]) for k in payload["kpis"]}
    assert kpi["Verificações"] == len(rows)
    assert kpi["Verificações"] == kpi["Com atenção"] + kpi["OK"] + kpi.get("Sem dado", 0)


# ── 4. [v2.1.5] Historical summary — percentile + current-block edges ───────
#
# mistral V6 + deepseek V3 (the historical half of the round; tested here
# because the historical test files stayed outside this round's edit set —
# the summary() seams are the registry MetricSpec history_fn mocks, the
# same pattern tests/skills/cvm/historical/test_historical.py uses).

def test_summary_percentile_above_all_history(monkeypatch):
    """A current ratio above every historical value reads the TOP of the
    range — percentile 100.0, not None ('—') nor (n-1)/n."""
    from skills.cvm.calculations._registry import METRICS
    from skills.cvm.historical.modes import summary as _summod
    from skills.cvm.historical.modes.summary import summary

    # keep the test hermetic/fast: no real sync-timestamp DB reads
    monkeypatch.setattr(_summod, "add_freshness", lambda r: r)
    series = [
        {"date": "2024-01-15", "price": 35.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 35.0 / (100e9 / 13e9)},
        {"date": "2024-02-15", "price": 36.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 36.0 / (100e9 / 13e9)},
        {"date": "2024-03-15", "price": 99.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 99.0 / (100e9 / 13e9)},
    ]
    monkeypatch.setattr(METRICS["lpa"], "history_fn",
                        lambda c, d_from, d_to: series)
    r = summary(company="PETR4")
    assert r["status"] == "ok"
    assert r["percentile"] == 100.0
    assert r["interpretation"] == "expensive (above 75th percentile of history)"


def test_summary_current_block_single_row(monkeypatch):
    """The current block (date + per-share + price + ratio) comes from the
    LAST row with a valid ratio — not from a later series[-1] row whose
    ratio is invalid (prejuízo quarter → pe None)."""
    from skills.cvm.calculations._registry import METRICS
    from skills.cvm.historical.modes import summary as _summod
    from skills.cvm.historical.modes.summary import summary

    # keep the test hermetic/fast: no real sync-timestamp DB reads
    monkeypatch.setattr(_summod, "add_freshness", lambda r: r)
    series = [
        {"date": "2024-01-15", "price": 35.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 35.0 / (100e9 / 13e9)},
        {"date": "2024-02-15", "price": 36.0, "ttm_earnings": 100e9,
         "shares": 13e9, "lpa": 100e9 / 13e9, "pe": 36.0 / (100e9 / 13e9)},
        # a LATER row whose ratio is invalid — the current block must not
        # take its date/price/lpa
        {"date": "2024-03-15", "price": 40.0, "ttm_earnings": -5e9,
         "shares": 13e9, "lpa": -5e9 / 13e9, "pe": None},
    ]
    monkeypatch.setattr(METRICS["lpa"], "history_fn",
                        lambda c, d_from, d_to: series)
    r = summary(company="PETR4")
    assert r["status"] == "ok"
    assert r["current"]["date"] == "2024-02-15"
    assert r["current"]["price"] == 36.0
    # the engine-key "lpa" overwrite (raw series value) is pre-existing
    # behavior — what matters is that it comes from the 02-15 row
    # (100e9/13e9 ≈ 7.69), NOT the invalid tail row (-5e9/13e9 < 0)
    assert r["current"]["lpa"] == 100e9 / 13e9
    assert r["current"]["pe"] == round(36.0 / (100e9 / 13e9), 4)

