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
