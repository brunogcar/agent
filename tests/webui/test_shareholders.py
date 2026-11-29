"""tests/webui/test_shareholders.py — the Acionistas tab area.

The Visão Geral subtab's ownership snapshot:

  1. THE DEDUP — the overview stops repeating the other subtabs (the
     Free Float evolution charts + Principais Acionistas) and renders
     the CURRENT snapshot instead: the controle × free float doughnut
     + the top-N concentration bar (quantities ÷ total emitido).
  2. THE DEGRADATION — no capital social → no concentration bar; no
     declared % circulação → no doughnut — the KPIs + the two-column
     block keep the tab alive (degrade, never crash).

Run:  python -m pytest tests/webui/test_shareholders.py -v
"""
from __future__ import annotations


# ── 1. The Visão Geral dedup — the current-snapshot charts ───────────────────

def test_sh_overview_dedup_snapshot_charts(monkeypatch):
    """[v1.26.1 fix1] The Visão Geral stops repeating the other subtabs
    ("Evolução do Free Float (%)" + "Evolução de Acionistas (PF/PJ/Inst.)"
    = the Free Float subtab; "Principais Acionistas" = the Posição
    Acionária subtab) and renders the CURRENT ownership snapshot instead:
    the controle × free float doughnut + the top-N concentration bar
    (quantities ÷ total emitido — NOT the double-countable % Total, and
    the FRE's own "Outros" aggregate row excluded from the tops)."""
    import webui.services.shareholders as shm

    # 2 periods (DESC) — evolution data EXISTS, the overview just doesn't
    # repeat it anymore.
    ff = {"status": "ok", "periods": [
        {"data_referencia": "2024-12-31", "pct_total_circulacao": 62.5,
         "pct_on_circulacao": 70.0, "pct_pn_circulacao": 55.0,
         "qtd_acionistas_pf": 900, "qtd_acionistas_pj": 80,
         "qtd_acionistas_inst": 20},
        {"data_referencia": "2023-12-31", "pct_total_circulacao": 61.0,
         "qtd_acionistas_pf": 800, "qtd_acionistas_pj": 70,
         "qtd_acionistas_inst": 10},
    ]}
    # 12 declared holders (qtd sums: top1 2.5bi, top5 7.8bi, top10 9.1bi of
    # the 10bi total) + the "Outros" aggregate row that must NOT count.
    qtds = [2_500_000_000, 2_000_000_000, 1_500_000_000, 1_000_000_000,
            800_000_000, 400_000_000, 300_000_000, 250_000_000,
            200_000_000, 150_000_000, 100_000_000, 50_000_000]
    holders = [
        {"acionista": f"HOLDER {i:02d}", "cpf_cnpj": "0", "tipo_pessoa": "PJ",
         "pct_on": None, "pct_pn": None, "pct_total": q / 100_000_000.0,
         "qtd_total": q, "controlador": i == 0}
        for i, q in enumerate(qtds)]
    holders.append({"acionista": "Outros", "cpf_cnpj": "", "tipo_pessoa": "-",
                    "pct_on": None, "pct_pn": None, "pct_total": 7.5,
                    "qtd_total": 750_000_000, "controlador": False})
    sh = {"status": "ok", "data_referencia": "2024-12-31",
          "shareholders": holders}
    eq = {"status": "ok", "periods": [
        {"data_fim_exerc": "2024-12-31",
         "accounts": {"2.03": {"valor_brl": 415_000_000_000.0}}}]}
    cap = {"status": "ok", "periods": [
        {"data_referencia": "2024-12-31", "tipo_capital": "Nominativo",
         "valor_capital": 300_000_000_000.0, "qtd_acoes_on": 4_000_000_000,
         "qtd_acoes_pn": 6_000_000_000, "qtd_acoes_total": 10_000_000_000,
         "data_aprovacao": None}]}

    monkeypatch.setattr(shm, "_fre_free_float", lambda **k: ff)
    monkeypatch.setattr(shm, "_fre_shareholders", lambda **k: sh)
    monkeypatch.setattr(shm, "_dfp_equity_structure", lambda **k: eq)
    monkeypatch.setattr(shm, "_fre_capital", lambda **k: cap)

    res = shm.ShareholdersService().overview("TEST4")
    assert res["status"] == "ok"
    titles = [s["title"] for s in res["sections"] if "title" in s]
    # The duplicates are GONE…
    assert "Evolução do Free Float (%)" not in titles
    assert "Evolução de Acionistas (PF/PJ/Inst.)" not in titles
    assert "Principais Acionistas" not in titles
    # …replaced by the current-snapshot charts, with the KPIs and the
    # Mercado|Patrimônio two-column still in place.
    assert "Estrutura de Propriedade — Atual" in titles
    assert "Concentração — Maiores Acionistas" in titles
    assert any(s["type"] == "two_column" for s in res["sections"])
    assert len(res["kpis"]) == 6

    # Doughnut: 62.5% free float × 37.5% rest.
    dough = next(s for s in res["sections"]
                 if s["title"] == "Estrutura de Propriedade — Atual")
    assert dough["chart_data"]["data"]["datasets"][0]["data"] == [62.5, 37.5]
    assert dough["chart_data"]["data"]["labels"] == [
        "Free Float", "Controle / Demais"]

    # Concentration: quantities ÷ 10 bi shares — Top 1/5/10 + the FF bar.
    conc = next(s for s in res["sections"]
                if s["title"] == "Concentração — Maiores Acionistas")
    ds = conc["chart_data"]["data"]
    assert ds["labels"] == ["Top 1", "Top 5", "Top 10", "Free Float"]
    assert ds["datasets"][0]["data"] == [25.0, 78.0, 91.0, 62.5]
    # The FF reference bar is teal, the tops amber.
    assert ds["datasets"][0]["backgroundColor"] == [
        "#f59e0b", "#f59e0b", "#f59e0b", "#0d9488"]


# ── 2. The degradation — no capital, no declared circulação ──────────────────

def test_sh_overview_snapshot_degrades_without_capital(monkeypatch):
    """[v1.26.1 fix1] Degradation: no capital social → no concentration
    bar (it needs the total shares); no declared % circulação → no
    doughnut — but the KPIs + the two-column block keep the tab alive
    (same policy as every other subtab: degrade, never crash)."""
    import webui.services.shareholders as shm

    ff = {"status": "ok", "periods": [
        {"data_referencia": "2024-12-31", "pct_total_circulacao": None,
         "pct_on_circulacao": None, "pct_pn_circulacao": None,
         "qtd_acionistas_pf": 10, "qtd_acionistas_pj": 2,
         "qtd_acionistas_inst": None}]}
    sh = {"status": "ok", "data_referencia": "2024-12-31", "shareholders": [
        {"acionista": "H", "cpf_cnpj": "", "tipo_pessoa": "PF",
         "pct_on": None, "pct_pn": None, "pct_total": 5.0,
         "qtd_total": 100, "controlador": True}]}
    err = {"status": "error", "error": "no db"}
    monkeypatch.setattr(shm, "_fre_free_float", lambda **k: ff)
    monkeypatch.setattr(shm, "_fre_shareholders", lambda **k: sh)
    monkeypatch.setattr(shm, "_dfp_equity_structure", lambda **k: err)
    monkeypatch.setattr(shm, "_fre_capital", lambda **k: err)

    res = shm.ShareholdersService().overview("TEST4")
    assert res["status"] == "ok"
    titles = [s["title"] for s in res["sections"] if "title" in s]
    assert "Estrutura de Propriedade — Atual" not in titles
    assert "Concentração — Maiores Acionistas" not in titles
    assert any(s["type"] == "two_column" for s in res["sections"])
