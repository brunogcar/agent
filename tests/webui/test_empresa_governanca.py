"""tests/webui/test_empresa_governanca.py — the company page's
governança family: the CGVN self-assessment + IPE event index tabs,
the Acionistas ownership snapshot (the v2.1.12 Mudanças-vs-
formulário-anterior diff, the inplit annotation, the float drop) and
the insiders Movimentações (por tipo / por papel + the
disclosure-lag pair).

[v2.1.12.1 manifest] absorbed: test_governance_ipe.py +
test_shareholders.py + test_insiders.py (whole files) +
test_v2112_round.py::TestChangesBlock + TestFreeFloatTable +
TestDisclosureLag.

Run:  python -m pytest tests/webui/test_empresa_governanca.py -v"""

from __future__ import annotations

from data_sources.cvm.cgvn.catalog import SCHEMA_SQL as CGVN_SCHEMA
from data_sources.cvm.ipe.catalog import SCHEMA_SQL as IPE_SCHEMA
from data_sources.cvm.vlmo.catalog import SCHEMA_SQL as VLMO_SCHEMA
import pytest
import sqlite3

from tests.webui.conftest import TEST, _bridge


# ══════════════════════════════════════════════════════════════════════════
# FROM test_governance_ipe.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_governance_ipe.py — the Governança + Informações
# Periódicas tabs (two tabs, two purposes).
#
# [v1.26 fix 1] TWO tabs, TWO purposes (the user's verdict: "both
# provide info, but they are not supposed to be together, different
# purpose"): the 11th tab Governança (CGVN — the self-assessment) and
# the 12th tab Informações Periódicas (IPE — the event index, split
# into its own tab). HAND-COMPUTED values, fixtures that mirror the
# REAL data shapes (verified against the user's synced DBs via the
# v1.26 inspection dump):
#
# 1. IPE browse() — the faceted explorer's engine: the CASCADE (tipo=AGO
# narrows the categoria facet to Assembleia only), the __none__
# sentinel (72K of 502K real rows carry no tipo), EXACT match
# ("Assembleia" must not leak "Assembleia de Credores" — query() is
# LIKE-based, browse() must not be), pagination math, keyword,
# versao>1 passthrough (badged, never deduped) — and the ANOS
# ORDERING ([v1.26 fix 1] the user-reported bug: "ano is completely
# out of order… seems sorted by the number of items" — the facet
# must be CHRONOLOGICAL, newest first, never count-ordered).
# 2. CGVN filings() — the per-exercício history: the EXERCÍCIO label
# comes from Data_Fim_Exercicio_Social (ref 2026-12-31 → exercício
# 2025 — the CGVN convention ref = exercício + 1; the latest
# exercício is always filing-year-minus-1: the exercício-2026
# protocolos arrive with the 2027 ZIP), the score math per filing.
# 3. GovernanceService.overview — KPIs (score % Sim of TOTAL, the
# reference dashboard's 88,89% = 48/54 convention), nível thresholds
# (Alto ≥ 80 / Médio ≥ 50 / Baixo), the four-bucket donut (the
# static dropped "Não se Aplica"), the evolution chart labels,
# degradation when CGVN has nothing for the ticker.
# 4. GovernanceService.practices — default = latest filing, filters
# (capítulo/situação/busca) applied server-side, unknown data_ref
# falls back to latest (a stale select must not 404 the pane).
# 5. IpeService.events — chips + filters passthrough, the not_synced
# degradation naming the ipe source (the SPLIT: IpeService, not
# GovernanceService).
# 6. HTTP — the two dedicated routes (/governance/practices +
# /ipe/events) + the generic governance:overview section + the TWO
# tab fragments (Governança = 2 panes, NO Informações Periódicas;
# IPE = 1 pane) + both page routes + the unknown-tab 404 + the OLD
# /governance/events route being gone.
#
# Run:  python -m pytest tests/webui/test_governance_ipe.py -v
# ══════════════════════════════════════════════════════════════════════════

PETR = "33000167000101"
TEST = "11222333000181"

# ── the fixture world (hand-computed) ────────────────────────────────────────
# IPE/PETR — 10 rows:
#   Assembleia ×5: AGO/Ata ×3 (2024-03-15, 2023-03-15, 2022-03-15),
#                  AGE/Edital de Convocação ×2 (2024-08-10, 2023-08-10)
#   Fato Relevante ×3: tipo/espécie/assunto ALL empty (2024-04-08,
#                  2023-04-08, 2022-04-08) — the 31%-empty-assunto case
#   Comunicado ao Mercado ×2: tipo "Outros Comunicados Não Considerados
#                  Fatos Relevantes", assunto "Acordo Logum" v2 2026-11-05
#                  (the reapresentação) + "Comunicado geral" v1 2026-11-01
_IPE_ROWS = [
    # (de, cat, tipo, especie, assunto, versao, protocolo, ano)
    ("2024-03-15", "Assembleia", "AGO", "Ata", "Ata AGO 2024", 1, "P1", 2024),
    ("2023-03-15", "Assembleia", "AGO", "Ata", "Ata AGO 2023", 1, "P2", 2023),
    ("2022-03-15", "Assembleia", "AGO", "Ata", "Ata AGO 2022", 1, "P3", 2022),
    ("2024-08-10", "Assembleia", "AGE", "Edital de Convocação", "Edital AGE 2024", 1, "P4", 2024),
    ("2023-08-10", "Assembleia", "AGE", "Edital de Convocação", "Edital AGE 2023", 1, "P5", 2023),
    ("2024-04-08", "Fato Relevante", "", "", "", 1, "P6", 2024),
    ("2023-04-08", "Fato Relevante", "", "", "", 1, "P7", 2023),
    ("2022-04-08", "Fato Relevante", "", "", "", 1, "P8", 2022),
    ("2026-11-05", "Comunicado ao Mercado", "Outros Comunicados Não Considerados Fatos Relevantes",
     "", "Acordo Logum", 2, "P9", 2026),
    ("2026-11-01", "Comunicado ao Mercado", "Outros Comunicados Não Considerados Fatos Relevantes",
     "", "Comunicado geral", 1, "P10", 2026),
]

# CGVN/PETR — 2 filings. Latest (ref 2026-12-31, exercício 2025):
#   6 practices: 4 Sim, 1 Não, 1 Não se Aplica → score 4/6 = 0.6667
# Previous (ref 2025-12-31, exercício 2024): 3 Sim, 2 Não, 1 Parcialmente
#   → score 3/6 = 0.5
_CGVN_FILINGS = [
    {"ref": "2026-12-31", "entrega": "2026-06-30", "ex_ini": "2025-01-01",
     "ex_fim": "2025-12-31",
     "practices": [("1.1.1", "Acionistas", "Estrutura Acionária", "Capital só em ações ordinárias.", "Sim", ""),
                   ("1.2.1", "Acionistas", "Assembleia Geral", "Assembleia comunica a condução.", "Sim", ""),
                   ("2.1.1", "Conselho de Administração", "Composição", "Mandato ≤ 2 anos.", "Sim", ""),
                   ("2.2.1", "Conselho de Administração", "Composição", "Conselheiros independentes.", "Sim", ""),
                   ("1.3.1", "Acionistas", "Estrutura Acionária", "Tag along 100%.", "Não",
                    "Capital dividido em ON e PN conforme Lei 9.478/97."),
                   ("3.1.1", "Órgãos de Fiscalização e Controle", "Conselho Fiscal",
                    "Voto múltiplo não cumulativo.", "Não se Aplica", "Não aplicável à SEM.")],
     },
    {"ref": "2025-12-31", "entrega": "2025-07-04", "ex_ini": "2024-01-01",
     "ex_fim": "2024-12-31",
     "practices": [("1.1.1", "Acionistas", "Estrutura Acionária", "Capital só em ações ordinárias.", "Sim", ""),
                   ("1.2.1", "Acionistas", "Assembleia Geral", "Assembleia comunica a condução.", "Sim", ""),
                   ("2.1.1", "Conselho de Administração", "Composição", "Mandato ≤ 2 anos.", "Sim", ""),
                   ("1.3.1", "Acionistas", "Estrutura Acionária", "Tag along 100%.", "Não", "ON e PN."),
                   ("2.2.1", "Conselho de Administração", "Composição", "Conselheiros independentes.", "Não", "—"),
                   ("3.1.1", "Órgãos de Fiscalização e Controle", "Conselho Fiscal",
                    "Voto múltiplo não cumulativo.", "Parcialmente", "Em revisão.")],
     },
]


@pytest.fixture()
def memory_root(tmp_path, monkeypatch):
    """Isolated memory_root (the v123/v124 recipe) with synthetic
    ipe.db + cgvn.db + bridge.db — never touches the real memory_db."""
    from core.config import cfg
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True)
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)

    # bridge.db — ticker_map only (the resolution path the engines hit
    # after fca.db misses; keeps the tests network-free).
    b = sqlite3.connect(str(cvm / "bridge.db"))
    b.execute("""CREATE TABLE IF NOT EXISTS ticker_map (
        ticker TEXT PRIMARY KEY, issuing TEXT, cd_cvm TEXT, trading_name TEXT,
        cnpj TEXT, denom_social TEXT, denom_comerc TEXT, sit TEXT,
        setor_ativ TEXT, tp_merc TEXT, synced_at TEXT)""")
    b.execute("INSERT INTO ticker_map (ticker, cnpj) VALUES ('PETR4', ?)", (PETR,))
    b.execute("INSERT INTO ticker_map (ticker, cnpj) VALUES ('TEST4', ?)", (TEST,))
    b.commit(); b.close()

    # ipe.db — the 10-row PETR world + 2 rows for TEST4 (no CGVN).
    c = sqlite3.connect(str(cvm / "ipe.db"))
    c.executescript(IPE_SCHEMA)
    for de, cat, tip, esp, ass, ver, prot, ano in _IPE_ROWS:
        c.execute("""INSERT INTO eventos (cnpj, cd_cvm, nome, data_entrega,
                     data_referencia, categoria, tipo, especie, assunto,
                     tipo_apresentacao, versao, protocolo, link_download, ano_origem)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (PETR, "009512", "PETRÓLEO BRASILEIRO S.A. - PETROBRAS",
                   de, de, cat, tip, esp, ass, "AP - Apresentação", ver, prot,
                   f"https://rad.cvm.gov.br/{prot}", ano))
    for i, ano in enumerate((2025, 2024)):
        c.execute("""INSERT INTO eventos (cnpj, cd_cvm, nome, data_entrega,
                     data_referencia, categoria, tipo, especie, assunto,
                     tipo_apresentacao, versao, protocolo, link_download, ano_origem)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (TEST, "01234", "TESTE INDUSTRIAL S.A.", f"{ano}-04-20",
                   f"{ano}-04-20", "Assembleia", "AGO", "Ata", f"Ata AGO {ano}",
                   "AP - Apresentação", 1, f"T{i}", f"https://rad.cvm.gov.br/T{i}", ano))
    c.commit(); c.close()

    # cgvn.db — 2 PETR filings (TEST4 has none).
    g = sqlite3.connect(str(cvm / "cgvn.db"))
    g.executescript(CGVN_SCHEMA)
    for i, f in enumerate(_CGVN_FILINGS):
        g.execute("""INSERT INTO cgvn_documents (Categoria, CNPJ_Companhia,
                     Codigo_CVM, Data_Entrega, Data_Fim_Exercicio_Social,
                     Data_Inicio_Exercicio_Social, Data_Referencia,
                     ID_Documento, Link_Download, Nome_Empresarial, Versao,
                     Motivo_Reapresentacao)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                  ("Código de Governança", PETR, "009512", f["entrega"],
                   f["ex_fim"], f["ex_ini"], f["ref"], 100 + i,
                   f"https://rad.cvm.gov.br/doc{i}",
                   "PETRÓLEO BRASILEIRO S.A. - PETROBRAS", 1, ""))
        for iid, cap, prin, prat, adot, expl in f["practices"]:
            g.execute("""INSERT INTO cgvn_practices (CNPJ_Companhia,
                         Data_Referencia, ID_Documento, Nome_Empresarial,
                         Versao, ID_Item, Pratica_Recomendada, Pratica_Adotada,
                         Capitulo, Principio, Explicacao)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (PETR, f["ref"], 100 + i,
                       "PETRÓLEO BRASILEIRO S.A. - PETROBRAS", 1,
                       iid, prat, adot, cap, prin, expl))
    g.commit(); g.close()
    return tmp_path


# ── 1. ipe.browse() — the faceted explorer engine ───────────────────────────

def test_browse_default_facets(memory_root):
    from data_sources.cvm.ipe import query_engine as ipe
    r = ipe.browse(company="PETR4")
    assert r["status"] == "ok" and r["total"] == 10 and r["pages"] == 1
    # order by n DESC, v ASC
    assert [(o["v"], o["n"]) for o in r["facets"]["categorias"]] == [
        ("Assembleia", 5), ("Fato Relevante", 3), ("Comunicado ao Mercado", 2)]
    # empty tipo ships as "" (the ipe_client labels it "— sem tipo —")
    tipos = {o["v"]: o["n"] for o in r["facets"]["tipos"]}
    assert tipos[""] == 3 and tipos["AGO"] == 3 and tipos["AGE"] == 2
    anos = {o["v"]: o["n"] for o in r["facets"]["anos"]}
    assert anos == {"2026": 2, "2024": 3, "2023": 3, "2022": 2}
    # [v1.26 fix 1] THE USER-REPORTED BUG — the Ano select must be
    # CHRONOLOGICAL (newest first), NEVER count-ordered. The fixture
    # discriminates: by-count would put 2024/2023 (3 events) before
    # 2026 (2); chronological is 2026 → 2022.
    assert [o["v"] for o in r["facets"]["anos"]] == [
        "2026", "2024", "2023", "2022"]


def test_browse_anos_ordering_under_filter(memory_root):
    """[v1.26 fix 1] The chronological order survives a narrowed facet:
    with categoria=Assembleia the counts change (2024:2, 2023:2, 2022:1)
    but the order must still be year-descending, not count-descending
    (count-desc would tie 2024/2023 then put 2022 last — same here, so
    pin the strict sequence AND the counts)."""
    from data_sources.cvm.ipe import query_engine as ipe
    r = ipe.browse(company="PETR4", categoria="Assembleia")
    assert [(o["v"], o["n"]) for o in r["facets"]["anos"]] == [
        ("2024", 2), ("2023", 2), ("2022", 1)]


def test_browse_cascade_and_exact_match(memory_root):
    from data_sources.cvm.ipe import query_engine as ipe
    r = ipe.browse(company="PETR4", tipo="AGO")
    assert r["total"] == 3
    # THE CASCADE: the categoria facet narrows to Assembleia only
    assert [(o["v"], o["n"]) for o in r["facets"]["categorias"]] == [("Assembleia", 3)]
    assert [(o["v"], o["n"]) for o in r["facets"]["especies"]] == [("Ata", 3)]
    # EXACT match, not LIKE: "Assembleia" must not be needed here, but a
    # categoria=Assembleia filter must not leak other categorias either.
    r2 = ipe.browse(company="PETR4", categoria="Assembleia")
    assert r2["total"] == 5
    assert all(e["categoria"] == "Assembleia" for e in r2["events"])


def test_browse_sentinel_pagination_keyword_versao(memory_root):
    from data_sources.cvm.ipe import query_engine as ipe
    # the sentinel selects the EMPTY value
    r = ipe.browse(company="PETR4", tipo="__none__")
    assert r["total"] == 3
    assert all(e["tipo"] == "" for e in r["events"])
    # pagination: 10 rows, 3 per page → 4 pages; page 2 = rows 4-6
    r2 = ipe.browse(company="PETR4", page=2, per_page=3)
    assert r2["pages"] == 4 and len(r2["events"]) == 3
    # per_page capped at 100, page floored at 1
    r3 = ipe.browse(company="PETR4", page=0, per_page=999)
    assert r3["page"] == 1 and r3["per_page"] == 100
    # keyword + the reapresentação badge source
    r4 = ipe.browse(company="PETR4", keyword="logum")
    assert r4["total"] == 1 and r4["events"][0]["versao"] == 2
    assert "Logum" in r4["events"][0]["assunto"]
    # unknown company → not_found with a PT-BR message
    r5 = ipe.browse(company="ZZZZ4")
    assert r5["status"] == "not_found" and "não encontrada" in r5["message"]


# ── 2. cgvn.filings() — the per-exercício history ───────────────────────────

def test_cgvn_filings_exercicio_and_scores(memory_root):
    from data_sources.cvm.cgvn import query_engine as cgvn
    r = cgvn.filings(company="PETR4")
    assert r["status"] == "ok" and r["count"] == 2
    latest, prev = r["filings"]
    # ref 2026-12-31 → exercício 2025 (Data_Fim_Exercicio_Social), not 2026
    assert latest["data_referencia"] == "2026-12-31"
    assert latest["exercicio"] == 2025
    assert latest["data_entrega"] == "2026-06-30"
    assert latest["sim"] == 4 and latest["nao"] == 1
    assert latest["nao_se_aplica"] == 1 and latest["parcialmente"] == 0
    assert latest["score_pct"] == pytest.approx(4 / 6, abs=1e-4)
    assert prev["exercicio"] == 2024 and prev["score_pct"] == pytest.approx(0.5)
    # [v1.26 fix 1] the "missing exercício 2026" question — the CVM
    # convention is ref = exercício + 1: the exercício-2026 protocolos
    # only exist in the 2027 ZIP. A DB whose MAX(Data_Referencia) year
    # equals the current year is ALREADY up to date.
    assert max(f["data_referencia"][:4] for f in r["filings"]) == "2026"
    assert max(f["exercicio"] for f in r["filings"]) == 2025
    # [v1.26 fix 1] the "missing exercício 2026" question — the CVM
    # convention is ref = exercício + 1: the exercício-2026 protocolos
    # only exist in the 2027 ZIP. A DB whose MAX(Data_Referencia) year
    # equals the current year is ALREADY up to date.
    assert max(f["data_referencia"][:4] for f in r["filings"]) == "2026"
    assert max(f["exercicio"] for f in r["filings"]) == 2025
    # TEST4 never declared CGVN
    assert cgvn.filings(company="TEST4")["status"] == "not_found"


# ── 3. GovernanceService.overview ───────────────────────────────────────────

def test_overview_kpis_donut_evolution(memory_root):
    from webui.services.governance import GovernanceService
    d = GovernanceService().overview("PETR4")
    assert d["status"] == "ok" and "_error" not in d
    kpis = {k["label"]: k["value"] for k in d["kpis"]}
    assert kpis["Score de Governança"] == "66,67%"      # 4/6 — % Sim of TOTAL
    assert kpis["Práticas"] == "6"
    assert kpis["Nível de Conformidade"] == "Médio"     # 66.67% < 80%
    assert kpis["Exercício"] == "2025"
    donut = d["sections"][0]["chart_data"]
    assert donut["type"] == "doughnut"
    assert donut["data"]["labels"] == ["Sim", "Parcialmente", "Não", "Não se Aplica"]
    assert donut["data"]["datasets"][0]["data"] == [4, 0, 1, 1]
    # evolution: oldest → newest, % Sim per exercício
    evo = next(s for s in d["sections"] if s["title"] == "Evolução do Score")
    assert evo["chart_data"]["data"]["labels"] == ["2024", "2025"]
    assert evo["chart_data"]["data"]["datasets"][0]["data"] == [50.0, pytest.approx(66.67)]
    # the protocolos ledger
    tbl = next(s for s in d["sections"] if s["type"] == "table")
    assert tbl["rows"][0] == ["2025", "30/06/2026", "4/6", "66,67%"]


def test_overview_nivel_thresholds():
    from webui.services.governance import _compliance_label
    assert _compliance_label(0.8889) == "Alto"    # PETR4 real: 88,89%
    assert _compliance_label(0.80) == "Alto"
    assert _compliance_label(0.7999) == "Médio"
    assert _compliance_label(0.50) == "Médio"
    assert _compliance_label(0.4999) == "Baixo"


def test_overview_degradation_no_cgvn(memory_root):
    from webui.services.governance import GovernanceService
    d = GovernanceService().overview("TEST4")
    assert "_error" in d and "CGVN" in d["_error"]
    assert "Sincronização" in d["_error"]          # the sync hint


# ── 4. GovernanceService.practices ──────────────────────────────────────────

def test_practices_default_latest_and_filters(memory_root):
    from webui.services.governance import GovernanceService
    svc = GovernanceService()
    d = svc.practices("PETR4")
    assert d["status"] == "ok"
    assert d["data_referencia"] == "2026-12-31"    # latest by default
    assert d["exercicio"] == 2025
    assert len(d["rows"]) == 6
    assert [f["exercicio"] for f in d["filings"]] == [2025, 2024]
    assert d["capitulos"] == ["Acionistas", "Conselho de Administração",
                              "Órgãos de Fiscalização e Controle"]
    # situação filter
    d2 = svc.practices("PETR4", adotada="Não")
    assert [r["id_item"] for r in d2["rows"]] == ["1.3.1"]
    # capítulo filter
    d3 = svc.practices("PETR4", capitulo="Acionistas")
    assert len(d3["rows"]) == 3
    # busca hits prática text + explicação
    d4 = svc.practices("PETR4", q="tag along")
    assert len(d4["rows"]) == 1 and d4["rows"][0]["adotada"] == "Não"
    d5 = svc.practices("PETR4", q="Lei 9.478")
    assert len(d5["rows"]) == 1     # the explicação match
    # unknown data_ref falls back to latest (a stale select ≠ a 404)
    d6 = svc.practices("PETR4", data_ref="1999-12-31")
    assert d6["data_referencia"] == "2026-12-31"
    # an OLDER filing loads with its own rows
    d7 = svc.practices("PETR4", data_ref="2025-12-31")
    assert d7["exercicio"] == 2024 and len(d7["rows"]) == 6


# ── 5. IpeService.events + degradation (its own tab since v1.26 fix 1) ─────

def test_events_chips_and_filters(memory_root):
    from webui.services.ipe import IpeService
    d = IpeService().events("PETR4", categoria="Assembleia",
                            tipo="AGO", page=1, per_page=2)
    assert d["status"] == "ok" and d["total"] == 3
    assert d["ticker"] == "PETR4"
    assert d["filters"]["categoria"] == "Assembleia"
    # chips passthrough (the ipe_client renders only those present in facets)
    labels = [c["label"] for c in d["chips"]]
    assert "AGO" in labels and "AGE" in labels
    assert any(c["field"] == "categoria" and c["value"] == "Assembleia"
               for c in d["chips"])
    # TEST4: IPE works even without CGVN (the split — independent sources)
    d2 = IpeService().events("TEST4")
    assert d2["status"] == "ok" and d2["total"] == 2


def test_events_degradation_not_synced(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "cvm").mkdir(exist_ok=True)
    # no ipe.db at all → FileNotFoundError → _error naming the source
    from webui.services.ipe import IpeService
    d = IpeService().events("PETR4")
    assert "_error" in d and "ipe" in d["_error"]


# ── 6. HTTP surface ──────────────────────────────────────────────────────────

@pytest.fixture()
def ipe_client(memory_root):
    import webui.app as m
    from fastapi.testclient import TestClient
    return TestClient(m.create_app(), base_url="http://127.0.0.1:8000")


def test_http_governance_sections_overview(ipe_client):
    r = ipe_client.get("/api/webui/company/PETR4/sections/governance:overview")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["kpis"]) == 6
    assert [s["type"] for s in body["sections"]] == [
        "chart", "chart", "chart", "table"]


def test_http_governance_practices_and_ipe_events(ipe_client):
    r = ipe_client.get("/api/webui/company/PETR4/governance/practices?adotada=Não")
    assert r.status_code == 200
    assert r.json()["rows"][0]["id_item"] == "1.3.1"

    # [v1.26 fix 1] the IPE route moved to /ipe/events (its own tab)
    r2 = ipe_client.get("/api/webui/company/PETR4/ipe/events",
                    params={"tipo": "AGO", "page": 1, "per_page": 2})
    assert r2.status_code == 200
    body = r2.json()
    assert body["total"] == 3 and body["per_page"] == 2
    assert body["facets"]["categorias"] == [{"v": "Assembleia", "n": 3}]
    # the anos facet ships CHRONOLOGICAL over HTTP too — the fix 1
    # regression (fixture: AGO rows are 2024/2023/2022)
    assert [o["v"] for o in body["facets"]["anos"]] == ["2024", "2023", "2022"]

    # the OLD route is gone (a stale bookmark must not half-work)
    r_old = ipe_client.get("/api/webui/company/PETR4/governance/events")
    assert r_old.status_code == 404

    # per_page validation (le=100)
    r3 = ipe_client.get("/api/webui/company/PETR4/ipe/events?per_page=500")
    assert r3.status_code == 422


def test_http_tab_fragments_and_pages(ipe_client):
    # [v1.26 fix 1] Governança fragment — CGVN ONLY: 2 panes, no IPE
    r = ipe_client.get("/api/webui/company/PETR4/tab/governance")
    assert r.status_code == 200
    html = r.text
    for pane in ("tab-gov-overview", "tab-gov-practices"):
        assert pane in html
    assert "tab-gov-events" not in html
    assert "Informações Periódicas" not in html

    # the IPE fragment — its OWN tab, ONE pane (no subtab nav)
    r_i = ipe_client.get("/api/webui/company/PETR4/tab/ipe")
    assert r_i.status_code == 200
    assert "tab-ipe-events" in r_i.text
    assert "subtab-nav" not in r_i.text

    # both deep-linkable page routes — slugs 200; the LEGACY ids (the
    # pre-2.0.1 internal names) 302 to the canonical slug ([WebUI 2.0.1]
    # the URL contract; this pin asserted the pre-2.0.1 direct render).
    assert ipe_client.get("/webui/company/PETR4/governanca",
                      follow_redirects=False).status_code == 200
    r_leg = ipe_client.get("/webui/company/PETR4/governance",
                       follow_redirects=False)
    assert r_leg.status_code == 302
    assert r_leg.headers["location"] == "/webui/company/PETR4/governanca"
    assert ipe_client.get("/webui/company/PETR4/informacoes-periodicas",
                      follow_redirects=False).status_code == 200
    assert ipe_client.get("/webui/company/PETR4/ipe",
                      follow_redirects=False).status_code == 302
    # unknown tab still 404 PT-BR
    r3 = ipe_client.get("/api/webui/company/PETR4/tab/nope")
    assert r3.status_code == 404 and "não implementada" in r3.text



# ══════════════════════════════════════════════════════════════════════════
# FROM test_shareholders.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_shareholders.py — the Acionistas tab area.
#
# The Visão Geral subtab's ownership snapshot:
#
# 1. THE DEDUP — the overview stops repeating the other subtabs (the
# Free Float evolution charts + Principais Acionistas) and renders
# the CURRENT snapshot instead: the controle × free float doughnut
# + the top-N concentration bar (quantities ÷ total emitido).
# 2. THE DEGRADATION — no capital social → no concentration bar; no
# declared % circulação → no doughnut — the KPIs + the two-column
# block keep the tab alive (degrade, never crash).
#
# Run:  python -m pytest tests/webui/test_shareholders.py -v
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_insiders.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_insiders.py — the Insiders tab area.
#
# The Movimentações de Insiders surface, both aggregation axes:
#
# 1. THE COLOR VOCABULARY — the cargo/tipo pills (the user's
# enumerated lists, stable colors, deterministic hash fallback) —
# now served from the ONE registry (skills/_colors/vocab.py).
# 2. POR TIPO — the vlmo query engine's GROUP BY Tipo_Movimentacao
# and the service subtab (KPIs + the pill table + colored charts).
# 3. POR ATIVO — the by_tipo twin on the asset-class axis: the engine
# aggregates by Tipo_Ativo, the subtab ships KPIs + the pill table
# + colored charts, the Movimentações tables render the ATIVO pill
# and insiders:by_ativo is registered in the adapter registry.
#
# Run:  python -m pytest tests/webui/test_insiders.py -v
# ══════════════════════════════════════════════════════════════════════════

# (date, cargo, tipo, ATIVO, qty, price, volume) — the vocabulary the
# user enumerated, AÇÕES the clear most-frequent winner (the superset
# shape: the v1.26.1 by_tipo rows + the v1.28.6 asset-class column).
_VLMO_ROWS = [
    ("2026-01-10", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 1000, 10.0, 10000.0),
    ("2026-01-20", "Diretor ou Vinculado", "Compra à vista", "AÇÕES", 200, 10.5, 2100.0),
    ("2026-01-15", "Diretor ou Vinculado", "Venda à vista", "OPÇÃO DE VENDA", 500, 11.0, 5500.0),
    ("2026-02-01", "Conselho de Administração ou Vinculado", "Posse", "AÇÕES", 2000, None, None),
    ("2026-02-10", "Controlador ou Vinculado", "Ações de plano de remuneração", "OPÇÃO DE COMPRA", 300, None, None),
    ("2026-03-01", "Diretor ou Vinculado", "Desligamento/saída", "OUTROS", 100, None, None),
]


def _vlmo_root(tmp_path, monkeypatch):
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("TEST4", TEST)])
    v = sqlite3.connect(str(cvm / "vlmo.db"))
    v.executescript(VLMO_SCHEMA)
    for dt, cargo, tipo, ativo, qty, price, vol in _VLMO_ROWS:
        v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                     Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                     Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (TEST, dt, cargo, tipo, ativo, qty, price, vol))
    v.commit()
    v.close()
    return tmp_path


@pytest.fixture()
def vlmo_root(tmp_path, monkeypatch):
    return _vlmo_root(tmp_path, monkeypatch)


# ── 1. The cargo/tipo color vocabulary ───────────────────────────────────────

def test_insider_color_vocabulary():
    """The user's cargo/tipo lists each carry their own stable color;
    unknown values still get a deterministic one (hash fallback)."""
    from webui.services.insiders import (
        CARGO_COLORS, TIPO_COLORS, cargo_color, tipo_color)
    for c in ("Controlador ou Vinculado", "Diretor ou Vinculado",
              "Conselho de Administração ou Vinculado",
              "Órgão Estatutário ou Vinculado",
              "Conselho Fiscal ou Vinculado"):
        assert CARGO_COLORS[c] and cargo_color(c) == CARGO_COLORS[c]
    for t in ("Compra à vista", "Venda à vista",
              "Ações de plano de remuneração", "Outras Saídas",
              "Outras Entradas", "Desligamento/saída", "Posse",
              "Compra à termo"):
        assert TIPO_COLORS[t] and tipo_color(t) == TIPO_COLORS[t]
    # semantic prefixes (plain/variant forms the DB may carry)
    assert tipo_color("Compra") == "#16a34a"
    assert tipo_color("Venda a prazo") == "#dc2626"
    # stable fallback for unknown vocabulary
    assert tipo_color("Doação").startswith("#")
    assert tipo_color("Doação") == tipo_color("Doação")
    assert cargo_color("Auditor Externo").startswith("#")


# ── 2. Por Tipo — the engine aggregation + the subtab ────────────────────────

def test_vlmo_by_tipo_engine(vlmo_root):
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", by_tipo=True, limit=30)
    assert r["status"] == "ok"
    agg = {row["Tipo_Movimentacao"]: row for row in r["by_tipo"]}
    assert agg["Compra à vista"]["transaction_count"] == 2
    assert agg["Compra à vista"]["total_volume"] == pytest.approx(12100.0)
    assert agg["Venda à vista"]["total_volume"] == pytest.approx(5500.0)
    assert agg["Posse"]["transaction_count"] == 1
    assert agg["Posse"]["total_volume"] in (None, 0)   # no price → no volume
    assert agg["Desligamento/saída"]["total_qty"] == pytest.approx(100.0)
    assert agg["Ações de plano de remuneração"]["transaction_count"] == 1


def test_insiders_by_tipo_payload(vlmo_root):
    """The Por Tipo subtab: KPIs, the pill table (each tipo its color),
    and the per-tipo colored count chart."""
    from webui.services.insiders import InsiderService, tipo_color
    svc = InsiderService()
    out = svc.by_tipo("TEST4")
    assert out["status"] == "ok"
    labels = [k["label"] for k in out["kpis"]]
    assert "Tipos" in labels and "Mais Frequente" in labels
    freq = [k for k in out["kpis"] if k["label"] == "Mais Frequente"][0]
    assert "Compra à vista" in freq["value"]      # 2× — the clear winner

    tbl = [s for s in out["sections"]
           if s.get("type") == "table" and "por Tipo" in s.get("title", "")][0]
    assert tbl["sortable"]
    by_first = {r[0]["text"]: r for r in tbl["rows"]}
    assert by_first["Compra à vista"][0]["pill"] == tipo_color("Compra à vista")
    assert by_first["Posse"][0]["pill"] == tipo_color("Posse")
    # volume only fills for priced movements
    assert by_first["Posse"][3] == "—"
    vol_txt = by_first["Compra à vista"][3]
    assert "12.100" in vol_txt

    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    assert any("Movimentações por Tipo" == c["title"] for c in charts)
    count_chart = [c for c in charts if c["title"] == "Movimentações por Tipo"][0]
    ds = count_chart["chart_data"]["data"]["datasets"][0]
    assert len(set(ds["backgroundColor"])) >= 4   # per-tipo colors
    vol_chart = [c for c in charts
                 if c["title"] == "Volume Declarado por Tipo (R$)"]
    assert vol_chart                             # 2+ priced tipos → drawn


def test_insiders_tx_rows_pills(vlmo_root):
    """The Movimentações table cargo/tipo cells are {text, pill} cells."""
    from webui.services.insiders import InsiderService, cargo_color
    svc = InsiderService()
    out = svc.transactions("TEST4")
    assert out["status"] == "ok"
    tbl = [s for s in out["sections"] if s.get("type") == "table"
           and s["title"].startswith("Movimentações de Insiders")][0]
    r0 = tbl["rows"][0]
    assert r0[1]["pill"] == cargo_color(r0[1]["text"])
    assert r0[2]["pill"]                      # tipo pill present


# ── 3. Por Ativo — the asset-class twin ──────────────────────────────────────

def test_vlmo_by_ativo_engine(vlmo_root):
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", by_ativo=True, limit=30)
    assert r["status"] == "ok"
    agg = {row["Tipo_Ativo"]: row for row in r["by_ativo"]}
    assert agg["AÇÕES"]["transaction_count"] == 3          # 2 compras + posse
    assert agg["AÇÕES"]["total_volume"] == pytest.approx(12100.0)
    assert agg["OPÇÃO DE VENDA"]["transaction_count"] == 1
    assert agg["OPÇÃO DE VENDA"]["total_volume"] == pytest.approx(5500.0)
    assert agg["OPÇÃO DE COMPRA"]["total_qty"] == pytest.approx(300.0)
    assert agg["OUTROS"]["total_volume"] in (None, 0)      # posse → no volume


def test_insiders_by_ativo_payload(vlmo_root):
    """The Por Ativo subtab: KPIs, the pill table (each class its color),
    and the per-class colored count chart — the by_tipo twin."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.by_ativo("TEST4")
    assert out["status"] == "ok"
    labels = [k["label"] for k in out["kpis"]]
    assert "Classes de Ativo" in labels and "Mais Frequente" in labels
    freq = [k for k in out["kpis"] if k["label"] == "Mais Frequente"][0]
    assert "AÇÕES" in freq["value"]            # 3× — the clear winner

    tbl = [s for s in out["sections"]
           if s.get("type") == "table" and "por Ativo" in s.get("title", "")][0]
    assert tbl["sortable"]
    by_first = {r[0]["text"]: r for r in tbl["rows"]}
    assert by_first["AÇÕES"][0]["pill"] == ativo_color("AÇÕES")
    assert by_first["OPÇÃO DE VENDA"][0]["pill"] == ativo_color("OPÇÃO DE VENDA")
    assert by_first["OPÇÃO DE COMPRA"][3] == "—"   # no price → no volume
    assert "12.100" in by_first["AÇÕES"][3]

    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    count_chart = [c for c in charts if c["title"] == "Movimentações por Ativo"]
    assert count_chart
    ds = count_chart[0]["chart_data"]["data"]["datasets"][0]
    assert len(set(ds["backgroundColor"])) >= 4      # per-class colors


def test_insiders_tx_rows_ativo_pill(vlmo_root):
    """The Movimentações tables render the ATIVO column as a pill too
    (the cargo/tipo twin — third pill of the row)."""
    from webui.services.insiders import InsiderService, ativo_color
    svc = InsiderService()
    out = svc.transactions("TEST4")
    assert out["status"] == "ok"
    tbl = [s for s in out["sections"] if s.get("type") == "table"
           and s["title"].startswith("Movimentações de Insiders")][0]
    r0 = tbl["rows"][0]
    assert r0[3]["pill"] == ativo_color(r0[3]["text"])
    # the overview preview shares the same builder
    ov = svc.overview("TEST4")
    prev = [s for s in ov["sections"] if s.get("type") == "table"
            and "Últimas Movimentações" in s.get("title", "")][0]
    assert prev["rows"][0][3]["pill"]


def test_registry_has_by_ativo():
    """insiders:by_ativo is registered — the /sections/ route + the
    lazy-load hook resolve it."""
    from webui.adapters.registry import has, adapters_info
    assert has("insiders:by_ativo")
    entry = [e for e in adapters_info() if e["key"] == "insiders:by_ativo"][0]
    assert entry["family"] == "insiders"
    assert entry["label"] == "Insiders — Por Ativo"


# ── the v1.28.12 /api/webui/adapters manifest (external review) ────────────

def test_adapters_manifest_endpoint(client):
    """[v1.28.12] The server's adapter contract is SELF-DESCRIBING: the
    registry keys are the contract but the client half lived only as
    string literals (data-lazy attributes + app.js) — a rename broke
    the UI silently (external review). The manifest serves key/family/
    label/generic so any consumer can validate against the live
    server."""
    r = client.get("/api/webui/adapters")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["count"] == len(body["adapters"]) > 0
    keys = [a["key"] for a in body["adapters"]]
    assert keys == sorted(keys)                 # stable, sorted by key
    assert len(keys) == len(set(keys))           # no dupes
    for a in body["adapters"]:
        assert set(a) == {"key", "family", "label", "generic"}
        assert isinstance(a["generic"], bool)
        assert a["family"] and a["label"]
    # the manifest mirrors the registry's own snapshot exactly
    from webui.adapters import adapter_keys
    assert keys == sorted(adapter_keys())


# ── [v2.1.11] THE MONTHLY GROSS/NET CHART + THE 24-CALENDAR-MONTH WINDOW ────

def _recent_vlmo_root(tmp_path, monkeypatch, months_back):
    """A VLMO db whose rows sit INSIDE the last 24 calendar months
    (dynamic dates — the window test would rot with hardcoded ones):
    two months with two-sided activity — month1 buys R$ 10.000 + sells
    R$ 9.500 (the NETTING case the chart used to hide), month2 a clean
    buy."""
    import sqlite3
    from datetime import date
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    cvm = tmp_path / "cvm"
    cvm.mkdir(parents=True, exist_ok=True)
    _bridge(tmp_path, [("TEST4", TEST)])
    v = sqlite3.connect(str(cvm / "vlmo.db"))
    v.executescript(VLMO_SCHEMA)
    m0 = (date.today().replace(day=1))
    from datetime import timedelta
    m1 = (m0 - timedelta(days=1)).replace(day=10)   # the previous month
    m2 = (m0 - timedelta(days=40)).replace(day=5)   # two months back
    rows = [
        # month1: bought 10.000 AND sold 9.500 — net reads a quiet
        # 500; the gross bars must tell the real activity
        (m1.isoformat(), "Diretor ou Vinculado", "Compra à vista",
         "AÇÕES", 1000, 10.0, 10000.0),
        (m1.isoformat(), "Diretor ou Vinculado", "Venda à vista",
         "AÇÕES", 500, 19.0, 9500.0),
        (m2.isoformat(), "Diretor ou Vinculado", "Compra à vista",
         "AÇÕES", 200, 10.5, 2100.0),
    ]
    for dt, cargo, tipo, ativo, qty, price, vol in rows:
        v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                     Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                     Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (TEST, dt, cargo, tipo, ativo, qty, price, vol))
    v.commit()
    v.close()
    return tmp_path


def test_monthly_chart_gross_bars_plus_net_line(tmp_path, monkeypatch):
    """[v2.1.11] openai 1.2 + mistral 8 + deepseek 2 (all three right):
    the chart used to plot ONLY net_volume — a R$ 10.000-bought /
    R$ 9.500-sold month read as a quiet R$ 500. The honest chart is
    Vol Comprado (teal bars) + Vol Vendido (red bars) + the NET line.
    [v2.2.2.4-fix1] the user's read: the SOLD bars ride NEGATIVE (the
    bar goes DOWN) and the line is the CUMULATIVE running net — the
    title/legend renamed to "acumulado"."""
    _recent_vlmo_root(tmp_path, monkeypatch, 2)
    from webui.services.insiders import InsiderService
    out = InsiderService().monthly("TEST4")
    assert out["status"] == "ok"
    charts = [s for s in out["sections"] if s.get("type") == "chart"]
    mc = [c for c in charts
          if "comprado" in c.get("title", "").lower()
          and "acumulado" in c.get("title", "").lower()][0]
    ds = {d["label"]: d for d in mc["chart_data"]["data"]["datasets"]}
    # the three series: gross bought + gross sold (bars) + the
    # CUMULATIVE running-net LINE (renamed from Líquido)
    assert set(ds) == {"Vol Comprado (R$)", "Vol Vendido (R$)",
                       "Acumulado (R$)"}
    assert ds["Vol Comprado (R$)"]["type"] == "bar"
    assert ds["Vol Vendido (R$)"]["type"] == "bar"
    assert ds["Acumulado (R$)"]["type"] == "line"
    # the netting month: bought 10.000 / sold 9.500 / net 500 — ALL
    # three numbers visible (the old chart showed only the 500)
    bought = ds["Vol Comprado (R$)"]["data"]
    sold = ds["Vol Vendido (R$)"]["data"]
    cum = ds["Acumulado (R$)"]["data"]
    assert 10000.0 in bought
    # [v2.2.2.4-fix1] the sold bars ride NEGATIVE (the user's ask:
    # "make vol vendido as negative so the bar will go down instead")
    assert -9500.0 in sold
    # the line = the values ADDING UP: the older month (2100) reads
    # its own net, the recent two-sided month reads 2100 + 500 = 2600
    # — never a lone per-month net
    i = bought.index(10000.0)
    assert sold[i] == -9500.0
    assert cum == [2100.0, 2600.0]
    assert cum[i] == 2600.0
    # the description tells the gross + cumulative story
    assert "COMPRADO" in mc["description"]
    assert "ACUMULADO" in mc["description"]
    assert "NEGATIVAS" in mc["description"]


def test_monthly_window_is_24_calendar_months(tmp_path, monkeypatch):
    """[v2.1.11] openai 1.4 — the 24 rows used to be the 24 months
    WITH events (several YEARS for an infrequent issuer, all labeled
    "últimos 24 meses"). The engine now cuts at 24 calendar months:
    a 30-month-old movement never enters the window."""
    import sqlite3
    from datetime import date, timedelta
    root = _recent_vlmo_root(tmp_path, monkeypatch, 2)
    old = (date.today() - timedelta(days=30 * 31)).isoformat()
    v = sqlite3.connect(str(root / "cvm" / "vlmo.db"))
    v.execute("""INSERT INTO vlmo_movements (CNPJ_Companhia,
                 Data_Movimentacao, Tipo_Cargo, Tipo_Movimentacao,
                 Tipo_Ativo, Quantidade, Preco_Unitario, Volume)
                 VALUES (?,?,?,?,?,?,?,?)""",
              (TEST, old, "Diretor ou Vinculado", "Compra à vista",
               "AÇÕES", 100, 100.0, 10000.0))
    v.commit()
    v.close()
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", summary=True)
    assert r["status"] == "ok"
    months = {m["month"] for m in r["monthly"]}
    assert old[:7] not in months          # outside the 24m window
    assert len(months) == 2               # the two recent months stay



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

def _sh(name, doc, pct_total, qty=1_000_000):
    return {"acionista": name, "cpf_cnpj": doc, "tipo_pessoa": "PJ",
            "controlador": False, "pct_on": None, "pct_pn": None,
            "pct_total": pct_total, "qtd_on": None, "qtd_pn": None,
            "qtd_total": qty}


class TestChangesBlock:

    def test_the_diff_classifies_and_reads_in_pp(self):
        """Entrou / Saiu / Aumentou / Reduziu by normalized CPF/CNPJ,
        Δ in p.p. of % Total — and "Saiu" reads 'saiu da lista', never
        'vendeu tudo'."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ", "123.456.789-01", 10.0),
                _sh("Fundos Itaú", "98765432000199", 5.5),
                _sh("Novo Fundo", "11122233344", 3.0),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Previ", "12345678901", 8.0),        # masked vs raw
                _sh("Fundos Itaú", "98.765.432/0001-99", 5.0),
                _sh("Saiu do Rank", "99988877766", 4.0),
            ]},
        ]
        sec = ShareholdersService._changes_block(filings)
        assert sec is not None
        assert sec["title"].startswith("Mudanças vs o formulário anterior")
        sit = {r[0]["text"]: r for r in sec["rows"]}
        # Aumentou +2.0 p.p. — the masked/raw CNPJ normalization worked
        assert "Previ" in sit
        assert "Aumentou" in sit["Previ"][1]
        assert sit["Previ"][3] == "+2,00 p.p."
        assert "Fundos Itaú" in sit
        assert "Aumentou" in sit["Fundos Itaú"][1]
        assert sit["Fundos Itaú"][3] == "+0,50 p.p."
        # Entrou (no previous row for the key)
        assert "Novo Fundo" in sit
        assert "Entrou" in sit["Novo Fundo"][1]
        assert sit["Novo Fundo"][3] == "—"
        # Saiu — "saiu da lista", never "vendeu tudo"
        assert "Saiu do Rank" in sit
        assert "Saiu" in sit["Saiu do Rank"][1]
        assert "não necessariamente" in sit["Saiu do Rank"][4]
        # the description carries the inplit guard + threshold caveat
        assert "nunca quantidades absolutas" in sec["description"]
        assert "não significa que vendeu tudo" in sec["description"]

    def test_one_filing_reads_no_block(self):
        """The first filing year has no previous to diff — the block
        simply doesn't render."""
        from webui.services.shareholders import ShareholdersService
        assert ShareholdersService._changes_block(
            [{"data_referencia": "2026-12-31",
              "shareholders": [_sh("Previ", "123", 10.0)]}]) is None



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

class TestFreeFloatTable:

    def test_the_qtde_column_and_the_inplit_annotation(self):
        """The Qtde Circ. column rides the table and a ≥ 2× consecutive
        quantity jump reads the ⚠️ provável inplit/desdobramento."""
        from webui.services.shareholders import ShareholdersService
        periods = [
            {"data_referencia": "2026-12-31",
             "pct_on_circulacao": 30.0, "pct_pn_circulacao": 40.0,
             "pct_total_circulacao": 35.0, "qtd_on_circulacao": 1e9,
             "qtd_pn_circulacao": 1e9, "qtd_total_circulacao": 2e9,
             "qtd_acionistas_pf": 100, "qtd_acionistas_pj": 20,
             "qtd_acionistas_inst": 5, "data_ultima_assembleia": None},
            {"data_referencia": "2025-12-31",
             "pct_on_circulacao": 30.0, "pct_pn_circulacao": 40.0,
             "pct_total_circulacao": 34.0, "qtd_on_circulacao": 1e8,
             "qtd_pn_circulacao": 1e8, "qtd_total_circulacao": 2e8,
             "qtd_acionistas_pf": 90, "qtd_acionistas_pj": 18,
             "qtd_acionistas_inst": 4, "data_ultima_assembleia": None},
        ]
        sec = ShareholdersService()._ff_table(periods)
        assert "Qtde Circ. (ON+PN)" in sec["columns"]
        jump = sec["rows"][0][4]           # the LATEST row's Qtde cell
        assert isinstance(jump, dict) and "⚠️" in jump["text"]
        assert "inplit/desdobramento" in jump["tooltip"]
        assert "inplit" in sec["note"]     # the note names it too

    def test_the_float_drop_decoration(self):
        """The latest row's % Total Circ. cell carries the ▼ X p.p. vs
        ano anterior decoration (openai's compromise — a cell read, NOT
        a Painel card)."""
        from webui.services.shareholders import ShareholdersService
        periods = [
            {"data_referencia": "2026-12-31",
             "pct_on_circulacao": None, "pct_pn_circulacao": None,
             "pct_total_circulacao": 30.0, "qtd_on_circulacao": None,
             "qtd_pn_circulacao": None, "qtd_total_circulacao": None,
             "qtd_acionistas_pf": None, "qtd_acionistas_pj": None,
             "qtd_acionistas_inst": None,
             "data_ultima_assembleia": None},
            {"data_referencia": "2025-12-31",
             "pct_on_circulacao": None, "pct_pn_circulacao": None,
             "pct_total_circulacao": 35.5, "qtd_on_circulacao": None,
             "qtd_pn_circulacao": None, "qtd_total_circulacao": None,
             "qtd_acionistas_pf": None, "qtd_acionistas_pj": None,
             "qtd_acionistas_inst": None,
             "data_ultima_assembleia": None},
        ]
        sec = ShareholdersService()._ff_table(periods)
        cell = sec["rows"][0][3]
        assert isinstance(cell, dict)
        assert "▼" in cell["text"]
        assert "5,50 p.p." in cell["text"]
        assert "CAIU" in cell["tooltip"]



# ══════════════════════════════════════════════════════════════════════════
# FROM test_v2112_round.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════
# THE INSIDERS DISCLOSURE-LAG PAIR
# ══════════════════════════════════════════════════════════════════════

class TestDisclosureLag:

    def test_the_declarado_em_and_lag_columns(self):
        """The table carries the delivery pair — "Declarado em" +
        "+Nd" — and a missing vlmo_documents reads the honest "—"."""
        from webui.services.insiders import InsiderService
        movements = [
            {"Data_Movimentacao": "2026-06-03", "Tipo_Cargo": "Diretor",
             "Tipo_Movimentacao": "Compra à vista", "Tipo_Ativo": "AÇÕES",
             "Quantidade": 1000, "Preco_Unitario": 38.0, "Volume": 38000.0,
             "Data_Entrega": "2026-06-09"},
            {"Data_Movimentacao": "2026-05-10", "Tipo_Cargo": "Diretor",
             "Tipo_Movimentacao": "Venda à vista", "Tipo_Ativo": "AÇÕES",
             "Quantidade": 500, "Preco_Unitario": 37.0, "Volume": 18500.0,
             "Data_Entrega": None},
        ]
        svc = InsiderService()
        rows = svc._tx_rows(movements)
        assert "Declarado em" in svc._tx_table(movements, "t", "n")["columns"]
        assert "Lag" in svc._tx_table(movements, "t", "n")["columns"]
        # moved on the 3rd, the market could only know on the 9th: +6d
        entrega_cell = rows[0][7]
        assert entrega_cell["text"] == "09/06/2026"
        assert rows[0][8]["text"] == "+6d"
        # the pre-v2.1.12 sync (no documents table) → "—"
        assert rows[1][7]["text"] == "—"
        assert rows[1][8]["text"] == "—"

    def test_the_lag_histogram_buckets(self):
        from webui.services.insiders import InsiderService
        movements = [
            {"Data_Movimentacao": "2026-06-03", "Data_Entrega": "2026-06-03"},
            {"Data_Movimentacao": "2026-06-01", "Data_Entrega": "2026-06-02"},
            {"Data_Movimentacao": "2026-05-01", "Data_Entrega": "2026-05-13"},
            {"Data_Movimentacao": "2026-04-01", "Data_Entrega": None},
            # [v2.1.13] deepseek 5 + mistral 5 — a delivery BEFORE the
            # declared movement (a corrected date at the source) reads
            # its OWN bucket now, not "no dia".
            {"Data_Movimentacao": "2026-06-20", "Data_Entrega": "2026-06-05"},
        ]
        hist = InsiderService()._lag_histogram(movements)
        assert hist is not None
        ds = hist["chart_data"]["data"]["datasets"][0]["data"]
        assert ds == [1, 1, 1, 0, 0, 1]
        # antes · no dia · 1–2 · 3–5 · 6–10 · >10
        assert "entrega" in hist["title"].lower() or "Atraso" in hist["title"]

    def test_no_documents_no_histogram(self):
        """A vlmo.db synced without the documents table → the histogram
        honestly skips (None), never a fake all-zero read."""
        from webui.services.insiders import InsiderService
        movements = [{"Data_Movimentacao": "2026-06-01",
                      "Data_Entrega": None}]
        assert InsiderService()._lag_histogram(movements) is None


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13 review-fix round (openai + deepseek + mistral + claude
# on v2.1.12) — the shareholders diff's integrity fixes, the freshness
# stamps, the % basis bridge and the VLMO dedupe.
# ══════════════════════════════════════════════════════════════════════════

class TestV2113ChangesBlockFixes:

    def test_the_same_holder_s_two_rows_sum(self):
        """openai 1 / deepseek 1 / claude G1 — a holder with MULTIPLE
        rows in one filing (ON + PN) SUMS into one key: the old
        first-row-wins compared only the smaller row and could miss a
        real change."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Dupla ON", "111", 6.0),
                _sh("Dupla PN", "111", 4.0),      # same doc: 10% TOTAL
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Dupla ON", "111", 3.0),
            ]},
        ]
        sec = ShareholdersService._changes_block(filings)
        assert sec is not None
        row = [r for r in sec["rows"] if r[0]["text"].startswith("Dupla")][0]
        assert row[1] == "🟢 Aumentou"
        assert row[3] == "+7,00 p.p."      # (6+4) − 3, not 6 − 3

    def test_the_masked_document_keys_on_visible_digits_plus_name(self):
        """claude 3 — a masked CPF (***.456.789-**) digits down to
        "456789", which neither matches the same person's full form nor
        stays unique between two masked holders. The masked form keys on
        the visible digits + the normalized name — the same person
        across filings reads ONE key (a false Saiu+Entrou pair is the
        bug)."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ", "***.456.789-**", 10.0),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("PREVI", "123.456.789-01", 8.0),
            ]},
        ]
        # [v2.1.13.1] mistral F8 — the reconciliation contract: a
        # masked doc whose visible digits live in the other filing's
        # full doc + the SAME name (case-insensitive) is ONE person —
        # no false Saiu+Entrou pair, the Aumentou row carries it.
        sec = ShareholdersService._changes_block(filings)
        assert sec is not None
        sit = [str(r) for r in sec["rows"]]
        assert len(sec["rows"]) == 1
        assert "Aumentou" in sit[0]
        assert "Entrou" not in sit[0] and "Saiu" not in sit[0]
        # the SAME name in both filings reads ONE key — no pair
        filings2 = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ", "***.456.789-**", 10.0),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Previ", "***456789**", 8.0),
            ]},
        ]
        sec2 = ShareholdersService._changes_block(filings2)
        assert sec2 is not None
        assert len(sec2["rows"]) == 1
        assert sec2["rows"][0][3] == "+2,00 p.p."

    def test_entrou_rows_rank_by_their_own_pct(self):
        """claude 4 — a 12% NEWCOMER ranks ABOVE a +0,10 p.p. mover
        (the old magnitude parse read Entrou's "—" as 0)."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Novato Grande", "111", 12.0),
                _sh("Movimento Pequeno", "222", 10.10),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Movimento Pequeno", "222", 10.00),
                _sh("Saiu Qualquer", "333", 1.0),
            ]},
        ]
        sec = ShareholdersService._changes_block(filings)
        assert sec is not None
        assert sec["rows"][0][0]["text"] == "Novato Grande"

    def test_the_dilution_sentence_rides_the_description(self):
        """deepseek 2 — 'Aumentou/Reduziu' never says whether it was a
        trade or a dilution; the description now does."""
        from webui.services.shareholders import ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31",
             "shareholders": [_sh("A", "1", 10.0)]},
            {"data_referencia": "2025-12-31",
             "shareholders": [_sh("A", "1", 9.0)]},
        ]
        sec = ShareholdersService._changes_block(filings)
        assert "emissão ou recompra" in sec["description"]


def test_v2113_fre_filings_two_distinct_dates(tmp_path, monkeypatch):
    """mistral 1 — the selection bug: GROUP BY (data_referencia,
    versao) made a REAPRESENTED filing occupy both slots (v2 + v1 of
    the SAME reference date), so the changes block diffed a filing
    against ITSELF. The engine now reads the two latest DISTINCT
    dates, each at its max versao."""
    import sqlite3
    from data_sources.cvm.fre.catalog import SCHEMA_SQL as FRE_SCHEMA
    root = _vlmo_root(tmp_path, monkeypatch)    # the bridge + the cvm dir
    cnpj = TEST                        # TEST4's root (the bridge fixture)
    db = sqlite3.connect(str(root / "cvm" / "fre.db"))
    db.executescript(FRE_SCHEMA)
    # the bridge resolves TEST4 → the CNPJ; the FRE's own documentos
    # table confirms the company has FRE data (the resolution contract)
    db.execute(
        """INSERT INTO documentos (id_doc, cnpj, cd_cvm, nome, categ_doc,
               dt_receb, dt_refer, versao, link_doc, ano_origem)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (1, cnpj, "1023", "TESTE4", "FRE", "2027-02-01", "2026-12-31",
         2, "", 2027))
    # two reference dates; the latest carries TWO versions (a
    # reapresentação) — only the max version counts for that date
    for ref, ver, doc, pct in [
            ("2026-12-31", 1, "d261-a", 11.0),
            ("2026-12-31", 2, "d261-b", 12.0),
            ("2025-12-31", 1, "d251", 10.0)]:
        db.execute(
            """INSERT INTO posicao_acionaria (
                   cnpj, data_referencia, versao, id_documento,
                   acionista, cpf_cnpj_acionista, tipo_pessoa,
                   pct_on, pct_pn, pct_total,
                   qtd_on, qtd_pn, qtd_total)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (cnpj, ref, ver, doc, "Fundação X", "11122233344", "PJ",
             None, None, pct, None, None, 1_000_000))
    db.commit()
    db.close()
    from data_sources.cvm.fre.query_engine import shareholders_filings
    res = shareholders_filings(company="TEST4", filings=2)
    assert res["status"] == "ok", res
    fl = res["filings"]
    assert len(fl) == 2
    # the two latest DISTINCT dates — NOT v2+v1 of the same one
    assert fl[0]["data_referencia"] == "2026-12-31"
    assert fl[0]["versao"] == 2           # the max version
    assert fl[1]["data_referencia"] == "2025-12-31"
    # and the diff reads the AMENDED numbers vs the PREVIOUS FILING
    assert fl[0]["shareholders"][0]["pct_total"] == 12.0


def test_v2113_vlmo_max_versao_dedupe(tmp_path, monkeypatch):
    """claude 5 — the same declared movement re-presented in a v2
    filing must read ONCE (the max-versao rule the FRE engine already
    applies), not double-count in the history."""
    import sqlite3
    root = _vlmo_root(tmp_path, monkeypatch)
    cnpj = TEST                        # TEST4's own root (the bridge)
    db = sqlite3.connect(str(root / "cvm" / "vlmo.db"))
    for versao in (1, 2):
        db.execute(
            """INSERT INTO vlmo_movements (
                   CNPJ_Companhia, Data_Movimentacao, Tipo_Cargo,
                   Empresa, Tipo_Movimentacao, Tipo_Ativo, Quantidade,
                   Preco_Unitario, Volume, Data_Referencia, Versao)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (cnpj, "2026-06-01", "Diretor", "Diretor X", "Compra à vista",
             "AÇÕES", 1000, 10.0, 10000.0, "2026-06-30", versao))
    db.commit()
    db.close()
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", limit=50)
    assert r["status"] == "ok"
    # the fixture's own rows ride along; MY movement (2026-06-01) reads
    # ONCE — the v1 copy is gone, the v2 copy stays
    mine = [m for m in r["movements"]
            if m.get("Data_Movimentacao") == "2026-06-01"]
    assert len(mine) == 1, "the re-presented movement must read ONCE"


def test_v2113_vlmo_delivery_clamp(tmp_path, monkeypatch):
    """mistral special-ask 4a — a typo'd early Data_Entrega (> 30 days
    BEFORE the movement) reads as data quality, not a reaction day: the
    delivery drops to NULL (the honest "—")."""
    import sqlite3
    root = _vlmo_root(tmp_path, monkeypatch)
    cnpj = TEST
    mov, ent = "2026-06-01", "2026-03-01"      # 92 days BEFORE
    db = sqlite3.connect(str(root / "cvm" / "vlmo.db"))
    db.execute(
        """INSERT INTO vlmo_movements (
               CNPJ_Companhia, Data_Movimentacao, Tipo_Cargo, Empresa,
               Tipo_Movimentacao, Tipo_Ativo, Quantidade,
               Preco_Unitario, Volume, Data_Referencia, Versao)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (cnpj, mov, "Diretor", "Diretor X", "Compra à vista", "AÇÕES",
         1000, 10.0, 10000.0, "2026-06-30", 1))
    db.execute(
        """INSERT INTO vlmo_documents (
               CNPJ_Companhia, Data_Referencia, Versao, Data_Entrega)
           VALUES (?,?,?,?)""",
        (cnpj, "2026-06-30", 1, ent))
    db.commit()
    db.close()
    from data_sources.cvm.vlmo.query_engine import query
    r = query(company="TEST4", limit=50)
    assert r["status"] == "ok"
    m = r["movements"][0]
    assert m.get("Data_Entrega") is None, \
        "a delivery 92 days before the movement is data quality, " \
        "not a reaction day"


def test_v2113_fre_freshness_stamp(monkeypatch):
    """mistral F5 — the % Free Float KPI's tooltip carries the AGE of
    the latest FRE ('último FRE ... há N mês(es)'), so annual data
    stops presenting itself as current."""
    from datetime import date, timedelta
    import webui.services.shareholders as shm
    from webui.services.shareholders import ShareholdersService

    ff = {"status": "ok", "periods": [{
        "data_referencia": (date.today() - timedelta(days=95)).isoformat(),
        "pct_on_circulacao": None, "pct_pn_circulacao": None,
        "pct_total_circulacao": 40.0, "qtd_total_circulacao": None,
        "qtd_acionistas_pf": 100, "qtd_acionistas_pj": 10,
        "qtd_acionistas_inst": 2, "data_ultima_assembleia": None}]}
    monkeypatch.setattr(shm, "_fre_free_float", lambda **k: ff)
    monkeypatch.setattr(shm, "_fre_shareholders",
                        lambda **k: {"status": "not_synced"})
    monkeypatch.setattr(shm, "_dfp_equity_structure",
                        lambda **k: {"status": "not_synced"})
    monkeypatch.setattr(shm, "_fre_capital",
                        lambda **k: {"status": "not_synced"})
    out = ShareholdersService().overview("PETR4")
    tip = next(k for k in out["kpis"]
               if k["label"] == "% Free Float")["tooltip"]
    assert "último FRE" in tip
    assert "há 3 mês(es)" in tip


def test_v2113_percent_of_free_float_bridge(monkeypatch):
    """deepseek Part-2 #4 — the holders table carries the BRIDGE
    column: the declared % of the total ÷ the same filing's % in
    circulation (the two '100%' bases reconcile in the tooltip)."""
    import webui.services.shareholders as shm
    from webui.services.shareholders import ShareholdersService
    sh = {"status": "ok",
          "data_referencia": "2026-12-31",
          "shareholders": [_sh("Previ", "111", 25.0)]}
    ff = {"status": "ok", "periods": [{
        "data_referencia": "2026-12-31", "pct_on_circulacao": None,
        "pct_pn_circulacao": None, "pct_total_circulacao": 62.5,
        "qtd_total_circulacao": None, "qtd_acionistas_pf": None,
        "qtd_acionistas_pj": None, "qtd_acionistas_inst": None,
        "data_ultima_assembleia": None}]}
    monkeypatch.setattr(shm, "_fre_shareholders", lambda **k: sh)
    monkeypatch.setattr(shm, "_fre_free_float", lambda **k: ff)
    monkeypatch.setattr(shm, "_fre_shareholders_filings",
                        lambda **k: {"status": "not_synced"})
    monkeypatch.setattr(shm, "_dfp_equity_structure",
                        lambda **k: {"status": "not_synced"})
    monkeypatch.setattr(shm, "_fre_capital",
                        lambda **k: {"status": "not_synced"})
    out = ShareholdersService().holders("PETR4")
    sec = next(s for s in out["sections"]
               if s.get("title", "").startswith("Posição Acionária"))
    assert any("Free Float" in str(c) for c in sec["columns"])
    row = sec["rows"][0]
    cell = row[6]
    assert cell["text"] == "40,00%"       # 25 ÷ 62,5 × 100
    assert "62,50%" in cell["tooltip"]

# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.13.1 round — mistral F8 (masked↔full reconciliation) +
# openai P2 (%FF controlador safeguard).
# ══════════════════════════════════════════════════════════════════════════
class TestV21131ShareholderReconciliation:
    """mistral F8 — the masked↔full document reconciliation: the same
    holder with a full doc in one filing and a masked one in the other
    must read as ONE person, not a false Saiu+Entrou pair."""

    def test_a_masked_new_filing_links_to_the_full_old_one(self):
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-09-30",
             "shareholders": [
                 {"acionista": "João da Silva",
                  "cpf_cnpj": "123.456.789-00", "pct_total": 10.0},
             ]},
            {"data_referencia": "2025-12-31",
             "shareholders": [
                 {"acionista": "João da Silva",
                  "cpf_cnpj": "123.456.789-00", "pct_total": 10.0},
             ]},
        ]
        block = cls._changes_block(filings)
        # no fabricated Saiu/Entrou pair — the two filings link by the
        # full doc; the pct is unchanged so no row at all
        rows = (block or {}).get("rows") or []
        for r in rows:
            txt = str(r)
            assert "Entrou" not in txt and "Saiu" not in txt, \
                "same person + same % must not read as a move"

    def test_a_masked_doc_links_by_visible_digits_and_name(self):
        """The masked form (***.456.789-**) links to the full
        123.456.789-00 when the visible digits + the name agree."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-09-30",
             "shareholders": [
                 {"acionista": "João da Silva",
                  "cpf_cnpj": "***.456.789-**", "pct_total": 12.0},
             ]},
            {"data_referencia": "2025-12-31",
             "shareholders": [
                 {"acionista": "João da Silva",
                  "cpf_cnpj": "123.456.789-00", "pct_total": 10.0},
             ]},
        ]
        block = cls._changes_block(filings)
        assert block is not None
        rows = (block or {}).get("rows") or []
        joined = " | ".join(str(r) for r in rows)
        assert "Entrou" not in joined and "Saiu" not in joined, \
            "the masked↔full pair is ONE person — the Aumentou row " \
            "carries the story, not a false exit+entry"
        assert "Aumentou" in joined

    def test_controlador_rows_do_not_carry_a_ff_pct(self):
        """openai P2 — the % do Free Float bridge column: a controlling
        block is outside the float by definition; the cell reads the
        honest '—', never a nonsensical 150%."""
        from webui.services.shareholders import ShareholdersService
        rows = ShareholdersService._sh_rows(
            [{"acionista": "Controle", "cpf_cnpj": "",
              "tipo_pessoa": "PJ", "pct_on": None, "pct_pn": None,
              "pct_total": 45.0, "qtd_total": 1000,
              "controlador": True},
             {"acionista": "Minoritário", "cpf_cnpj": "",
              "tipo_pessoa": "PF", "pct_on": None, "pct_pn": None,
              "pct_total": 5.0, "qtd_total": 100,
              "controlador": False}],
            ff_pct=30.0)
        # col 6 = the % FF bridge cell
        ctl_ff = rows[0][6]
        assert isinstance(ctl_ff, dict) and ctl_ff["text"] == "—"
        assert "controle" in ctl_ff["tooltip"].lower()
        # the minority holder keeps the bridge number
        min_ff = rows[1][6]
        assert isinstance(min_ff, dict) and "free float" in \
            str(min_ff.get("tooltip", "")).lower()


# ══════════════════════════════════════════════════════════════════════════
# FROM the v2.1.14 round — masked-doc reconciliation BEYOND the pair: the
# cross-filing key union (deeper evidence window + transitive chains) and
# the %FF-consistency tolerance link.
# ══════════════════════════════════════════════════════════════════════════

class TestV2114MaskedReconciliationBeyondThePair:
    """[v2.1.14] A masked holder with EVOLVING names across >2 filings
    reads as ONE continuous position: the full-doc identity can live in
    ANY filing of the window (not just the pair), the union resolves the
    transitive chain, and a stable stake (≤ 0.5 p.p. of % Total)
    rescues the link the name check can no longer make."""

    def test_masked_full_masked_chain_is_one_holder(self):
        """The roadmap chain: filing N masked (name evolved once), N-1
        FULL doc, N-2 masked again (name evolved twice) — the table
        still diffs ONLY N vs N-1, but the transitive union makes all
        three keys ONE: no fake Saiu+Entrou pair, one honest mover row,
        and the N-2 filing never leaks a row of its own."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Acme Invest", "***.456.789-**", 10.30),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Acme Investimentos LTDA", "123.456.789-01", 10.00),
            ]},
            {"data_referencia": "2024-12-31", "shareholders": [
                _sh("ACME", "***456789**", 9.90),
            ]},
        ]
        sec = cls._changes_block(filings)
        assert sec is not None
        rows = sec["rows"]
        joined = " | ".join(str(r) for r in rows)
        # the holder MOVED (+0.30 p.p.) — exactly ONE row, a mover row
        assert len(rows) == 1
        assert "Aumentou" in joined
        assert "+0,30 p.p." in joined
        assert "Entrou" not in joined and "Saiu" not in joined, \
            "the masked→full→masked chain is ONE person — a " \
            "Saiu+Entrou pair is the bug"
        # the table reads ONLY the two latest reference dates: the N-2
        # filing is evidence, never a rendered row/date
        assert "2024" not in (sec["note"] + sec["description"])

    def test_the_full_identity_can_live_outside_the_pair_window(self):
        """The payoff of the deeper window: BOTH table filings carry the
        holder MASKED under different evolved names — no direct
        masked↔masked edge exists; only the full doc in filing N-2
        (outside the pair) proves they are one person."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Acme Invest", "***.456.789-**", 10.30),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Acme Investimentos", "***456789**", 10.10),
            ]},
            {"data_referencia": "2024-12-31", "shareholders": [
                _sh("Acme Investimentos LTDA", "123.456.789-01", 10.00),
            ]},
        ]
        sec = cls._changes_block(filings)
        assert sec is not None
        rows = sec["rows"]
        joined = " | ".join(str(r) for r in rows)
        assert len(rows) == 1
        assert "Aumentou" in joined and "+0,20 p.p." in joined
        assert "Entrou" not in joined and "Saiu" not in joined
        # the counterfactual — WITHOUT the deeper window the same two
        # latest filings read the FAKE pair (two masked keys, no full
        # doc to link them): the N-2 filing is exactly what fixes it
        sec2 = cls._changes_block(filings[:2])
        joined2 = " | ".join(str(r) for r in sec2["rows"])
        assert "Entrou" in joined2 and "Saiu" in joined2, \
            "a shallow window cannot prove the identity — the fake " \
            "pair is the honest shallow read"

    def test_the_pct_tolerance_links_an_evolved_name(self):
        """Same visible digits, EVOLVED name, stake stable within 0.5
        p.p. → ONE holder: a rename with a stable stake is the same
        position, not an exit+entry."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ Novo Nome", "***.456.789-**", 10.20),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Previ", "123.456.789-01", 10.00),
            ]},
        ]
        sec = cls._changes_block(filings)
        assert sec is not None
        rows = sec["rows"]
        joined = " | ".join(str(r) for r in rows)
        assert len(rows) == 1
        assert "Aumentou" in joined and "+0,20 p.p." in joined
        assert "Entrou" not in joined and "Saiu" not in joined

    def test_a_far_pct_with_different_names_does_not_link(self):
        """Same digits window, different names, stake FAR apart
        (> 0.5 p.p.): the window alone is not identity — two DIFFERENT
        holders read as the honest Entrou + Saiu pair (a false merge
        would be a lie, a false pair is merely annoying)."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Outra Pessoa", "***.456.789-**", 20.00),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("João da Silva", "123.456.789-01", 5.00),
            ]},
        ]
        sec = cls._changes_block(filings)
        assert sec is not None
        rows = sec["rows"]
        joined = " | ".join(str(r) for r in rows)
        assert len(rows) == 2
        assert "Entrou" in joined and "Saiu" in joined

    def test_an_undeclared_pct_cannot_carry_the_tolerance_link(self):
        """A None % on either side is UNVERIFIABLE — it is not
        'consistent' with anything, so an evolved name + a missing
        declaration must NOT link (the tolerance needs both pcts)."""
        from webui.services.shareholders import ShareholdersService
        cls = ShareholdersService
        filings = [
            {"data_referencia": "2026-12-31", "shareholders": [
                _sh("Previ Renomeado", "***.456.789-**", None),
            ]},
            {"data_referencia": "2025-12-31", "shareholders": [
                _sh("Previ", "123.456.789-01", 10.00),
            ]},
        ]
        sec = cls._changes_block(filings)
        # no honest % on both sides → no mover row; the pair reads as
        # Entrou + Saiu because nothing links the evolved name
        assert sec is not None
        joined = " | ".join(str(r) for r in sec["rows"])
        assert "Entrou" in joined and "Saiu" in joined


# ═══ [v2.2.2.2] THE INSIDER CLUSTER TWINS + THE 💼 CARTEIRA TAB ═════════
# The user's SHUL4 asks: the venda twin on the company page (both tables
# side by side, hidden when empty), the portfolio-scoped cluster read
# behind the carteira's new 🕵️ Insiders view, and the windowed
# sales_window engine read.

class TestV2222InsiderClusterTwins:
    """_side_clusters serves BOTH sides off the same builder; nothing
    clusters → None (the hide rule); the venda twin reads Venda rows
    only."""

    def _svc(self):
        from webui.services.insiders import InsiderService
        return InsiderService()

    def test_compra_and_venda_twins(self):
        from datetime import date, timedelta
        svc = self._svc()
        # [v2.2.2.6] THE CALENDAR ANCHOR (the midnight-rollover class):
        # the old `today − 5d` spanned a WEEK boundary whenever today
        # sat late in its week (a Wednesday's −5d lands Friday and the
        # 4 vendas split 3+1 across two Mondays — the twins test then
        # read two rows). The fixture anchors LAST week's Monday: the
        # 3 compras and the 4 vendas each ride ONE week, any weekday
        # the suite runs on.
        d0 = (date.today()
              - timedelta(days=date.today().weekday())
              - timedelta(days=7))
        movs = [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Compra", "Volume": 1000.0 * (i + 1)}
            for i in range(3)
        ] + [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Venda", "Volume": 500.0 * (i + 1)}
            for i in range(4)
        ] + [
            # a posse row — neither side counts it
            {"Data_Movimentacao": d0.isoformat(),
             "Tipo_Movimentacao": "Posse", "Volume": None},
        ]
        buys = svc._side_clusters(movs, "compra")
        sells = svc._side_clusters(movs, "venda")
        assert buys and sells
        assert buys["title"] == "Clusters de compra (semanas)"
        assert sells["title"] == "Clusters de venda (semanas)"
        # both sides fired ONE cluster week each: 3 compras / 4 vendas
        assert [r[1] for r in buys["rows"]] == ["3"]
        assert [r[1] for r in sells["rows"]] == ["4"]
        assert "R$ 6.000" in buys["rows"][0][2]
        assert "R$ 5.000" in sells["rows"][0][2]

    def test_the_company_clusters_read_newest_first(self):
        """[v2.2.2.3] U1 — the company page's twins read NEWEST-FIRST
        (the user's ask: "are sorted from oldest to newest, i want
        newest first"): the most recent cluster week leads each
        table."""
        from datetime import date, timedelta
        from webui.services.insiders import InsiderService
        svc = InsiderService()
        _today = date.today()
        # three cluster weeks anchored on their OWN Mondays (1 · 3 ·
        # 6 weeks back — all inside the 90-day window, 4 records each)
        mondays = [_today - timedelta(days=_today.weekday())
                   - timedelta(weeks=k) for k in (0, 2, 5)]
        movs = []
        for wk in mondays:
            for i in range(4):
                movs.append({
                    "Data_Movimentacao": (
                        wk + timedelta(days=i)).isoformat(),
                    "Tipo_Movimentacao": "Compra", "Volume": 10.0})
        buys = svc._side_clusters(movs, "compra")
        assert buys and len(buys["rows"]) == 3
        # the week cell reads "⚠️ semana de dd/mm/yyyy" — parse the
        # date and assert the order, not the display string
        def _d(cell):
            dd, mm, yy = cell.split("de ")[1].split("/")
            return date(int(yy), int(mm), int(dd))
        got = [_d(r[0]) for r in buys["rows"]]
        assert got == sorted(got, reverse=True), (
            "the company page's cluster tables read NEWEST-FIRST — "
            "the newest week leads")

    def test_nothing_clusters_hides_both(self):
        svc = self._svc()
        movs = [{"Data_Movimentacao": "2026-01-05",
                 "Tipo_Movimentacao": "Compra", "Volume": 1.0}]
        assert svc._side_clusters(movs, "compra") is None
        assert svc._side_clusters(movs, "venda") is None
        assert svc._side_clusters([], "venda") is None

    def test_pair_with_next_rides_only_when_both_exist(self, monkeypatch):
        """The overview's pair contract, BEHAVIORAL: with movements on
        BOTH sides the overview ships the two cluster sections and the
        compra one carries pair_with_next (the side-by-side ride); with
        compras only, the section renders alone (no dangling pair)."""
        from datetime import date, timedelta
        from webui.services.insiders import InsiderService
        d0 = date.today() - timedelta(days=5)

        def _mv(side, n):
            return [{"Data_Movimentacao": d0.isoformat(),
                     "Tipo_Movimentacao": side, "Volume": 100.0}
                    for _ in range(n)]

        for sides, want_pair, want_secs in (
            (("Compra", 3), False, 1),
            (("Venda", 3), False, 1),
            (("Compra", 3), False, 1),
        ):
            pass  # (the loop below is the real walk — kept explicit)
        # both sides → two sections, the first paired
        # [v2.2.2.5] the overview's cluster feed is the windowed
        # twins now (the genuinely date-bounded read — the 400-row cap
        # residue); the preview/movements read stays _vlmo_query
        monkeypatch.setattr(
            "webui.services.insiders._vlmo_query",
            lambda company, limit=50, **kw: {
                "status": "ok",
                "movements": _mv("Compra", 3) + _mv("Venda", 4)})
        monkeypatch.setattr(
            "webui.services.insiders.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok",
                "movements": _mv("Compra", 3)})
        monkeypatch.setattr(
            "webui.services.insiders.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok",
                "movements": _mv("Venda", 4)})
        out = InsiderService().overview("PETR4")
        secs = [x for x in out.get("sections", [])
                if str(x.get("title", "")).startswith("Clusters")]
        assert len(secs) == 2
        assert secs[0]["title"] == "Clusters de compra (semanas)"
        assert secs[1]["title"] == "Clusters de venda (semanas)"
        assert secs[0].get("pair_with_next") is True
        # compras only → one section, no pair flag
        monkeypatch.setattr(
            "webui.services.insiders.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "movements": []})
        out2 = InsiderService().overview("PETR4")
        secs2 = [x for x in out2.get("sections", [])
                 if str(x.get("title", "")).startswith("Clusters")]
        assert len(secs2) == 1
        assert secs2[0].get("pair_with_next") is None


class TestV2222PortfolioInsidersTab:
    """InsiderService.portfolio_clusters — the carteira's 🕵️ Insiders
    payload: the scope's held tickers, both sides' weekly clusters,
    CHRONOLOGICAL rows, per-row insiders links, the honest empty."""

    def _patch_scope(self, monkeypatch, held):
        """The scope's positions read → the held tickers (the service
        reads portfolio_service().positions(scope) — patch the
        accessor's return)."""
        class _FakeSvc:
            def positions(self, scope):
                return {"status": "ok", "positions": [
                    {"ticker": t, "qty": 10.0} for t in held]}
        monkeypatch.setattr(
            "webui.services.portfolio.portfolio_service",
            lambda: _FakeSvc())

    def test_rows_are_newest_first_with_both_sides(self, monkeypatch):
        from datetime import date, timedelta
        from webui.services.insiders import InsiderService
        self._patch_scope(monkeypatch, ["PETR4", "VALE3"])
        d = date.today() - timedelta(days=10)
        older = date.today() - timedelta(days=40)

        def fake_purchases(company, since_iso):
            if company == "PETR4":
                return {"status": "ok", "movements": [
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Compra", "Volume": 100.0},
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Compra", "Volume": 100.0},
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Compra", "Volume": 100.0},
                ]}
            return {"status": "ok", "movements": [
                {"Data_Movimentacao": older.isoformat(),
                 "Tipo_Movimentacao": "Compra", "Volume": 10.0},
                {"Data_Movimentacao": older.isoformat(),
                 "Tipo_Movimentacao": "Compra", "Volume": 10.0},
                {"Data_Movimentacao": older.isoformat(),
                 "Tipo_Movimentacao": "Compra", "Volume": 10.0},
            ]}

        def fake_sales(company, since_iso):
            if company == "VALE3":
                return {"status": "ok", "movements": [
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Venda", "Volume": 50.0},
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Venda", "Volume": 50.0},
                    {"Data_Movimentacao": d.isoformat(),
                     "Tipo_Movimentacao": "Venda", "Volume": 50.0},
                ]}
            return {"status": "ok", "movements": []}

        monkeypatch.setattr(
            "webui.services.insiders.purchases_window", fake_purchases)
        monkeypatch.setattr(
            "webui.services.insiders.sales_window", fake_sales)
        out = InsiderService().portfolio_clusters("account:1")
        assert out["status"] == "ok"
        rows = out["rows"]
        assert len(rows) == 3
        # [v2.2.2.3] U2 — NEWEST-FIRST: week desc first (the recent
        # PETR4/VALE3 week before the older VALE3 compra week).
        # [v2.2.2.4] F5 — the tie-breakers read ASCENDING now (ticker
        # A→Z · side compra→venda): the old reverse=True flipped the
        # whole tuple (the same-week rows read Z→A, venda-before-
        # compra); the two-pass stable sort owns the contract.
        weeks = [r["week"] for r in rows]
        assert weeks == sorted(weeks, reverse=True)
        assert rows[0]["ticker"] == "PETR4" and rows[0]["side"] == "compra"
        # the same recent week: ticker asc → PETR4 before VALE3; the
        # older VALE3 compra week LAST
        assert rows[1]["ticker"] == "VALE3" and rows[1]["side"] == "venda"
        assert rows[2]["ticker"] == "VALE3" and rows[2]["side"] == "compra"
        # every row links to its company's insiders page
        assert all(r["href"] == f"/webui/company/{r['ticker']}/insiders"
                    for r in rows)
        assert "empty" not in out or not out["empty"]

    def test_empty_answer_is_honest(self, monkeypatch):
        """[v2.2.2.3] openai F4 — the not_synced answer owns the SYNC
        HINT, never the false "Nenhum cluster" (the v2.2.2.2 shape
        this test pinned was exactly the costume the review killed)."""
        from webui.services.insiders import InsiderService
        self._patch_scope(monkeypatch, ["PETR4"])
        monkeypatch.setattr(
            "webui.services.insiders.purchases_window",
            lambda company, since_iso: {"status": "not_synced"})
        monkeypatch.setattr(
            "webui.services.insiders.sales_window",
            lambda company, since_iso: {"status": "not_synced"})
        out = InsiderService().portfolio_clusters("account:1")
        assert out["rows"] == []
        assert out.get("vlmo_not_synced") is True
        assert "sincronize" in out["empty"].lower()
        assert "nenhum cluster" not in out["empty"].lower()

    def test_failed_reads_disclose_the_ticker(self, monkeypatch):
        from webui.services.insiders import InsiderService
        self._patch_scope(monkeypatch, ["PETR4"])

        def boom(company, since_iso):
            raise RuntimeError("vlmo exploded")

        monkeypatch.setattr(
            "webui.services.insiders.purchases_window", boom)
        monkeypatch.setattr(
            "webui.services.insiders.sales_window", boom)
        out = InsiderService().portfolio_clusters("account:1")
        assert out["failed"] == ["PETR4"]
        assert out["rows"] == []


# ═══ [v2.2.2.4] THE HONEST-CONTRACT GAP (F4) — the company twins ═══
# The windowed 400-row read is the ONLY feed the cluster sections may
# count from (the v2.1.13.1 cap rule): a failed/errored windowed read
# hides the sections (the hide rule) — never the capped 20-row preview
# rebuilding them (the understated-counts bug reborn on the error path).

class TestTheV2224CompanyClusterHonesty:

    def test_the_cluster_pair_hides_when_the_windowed_read_errors(
            self, tmp_path, monkeypatch):
        """The main reads answer ok (movements present — the page's own
        preview), but the WINDOWED read answers a status error: the
        cluster sections simply do not render — no preview fallback, no
        understated clusters."""
        from tests.webui.conftest import _isolated_settings
        from datetime import date, timedelta
        homemod = _isolated_settings(tmp_path, monkeypatch)
        d0 = date.today() - timedelta(days=5)
        movs = [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Compra", "Volume": 1000.0}
            for i in range(6)
        ]

        # [v2.2.2.5] the overview's cluster feed is the windowed
        # twins (not the 400-row capped read): the preview's own read
        # answers ok (movements present — the page renders) but the
        # twins error — the sections hide, never understated
        monkeypatch.setattr(
            "webui.services.insiders._vlmo_query",
            lambda company, limit=50, **kw: {
                "status": "ok", "movements": movs})
        monkeypatch.setattr(
            "webui.services.insiders.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "error", "error": "boom"})
        monkeypatch.setattr(
            "webui.services.insiders.sales_window",
            lambda company, since_iso, **kw: {
                "status": "error", "error": "boom"})
        from webui.services.insiders import InsiderService
        out = InsiderService().overview("PETR4")
        titles = " | ".join(str(s.get("title", "")) for s in
                            out.get("sections", []))
        assert "Clusters de compra" not in titles
        assert "Clusters de venda" not in titles

    def test_the_cluster_pair_reads_the_windowed_rows_when_ok(
            self, tmp_path, monkeypatch):
        """The ok path is unchanged: the windowed read's rows feed the
        sections (the same 6 movs → one compra cluster week)."""
        from tests.webui.conftest import _isolated_settings
        from datetime import date, timedelta
        homemod = _isolated_settings(tmp_path, monkeypatch)
        d0 = date.today() - timedelta(days=5)
        movs = [
            {"Data_Movimentacao": (d0 + timedelta(days=i)).isoformat(),
             "Tipo_Movimentacao": "Compra", "Volume": 1000.0}
            for i in range(6)
        ]

        # [v2.2.2.5] the ok path: the twins' rows feed the sections
        # (the same 6 movs → one compra cluster week — now riding the
        # DATE-BOUNDED read, never the 400-row cap); the preview
        # reads its own feed as before
        monkeypatch.setattr(
            "webui.services.insiders._vlmo_query",
            lambda company, limit=50, **kw: {
                "status": "ok", "movements": movs})
        monkeypatch.setattr(
            "webui.services.insiders.purchases_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "movements": movs})
        monkeypatch.setattr(
            "webui.services.insiders.sales_window",
            lambda company, since_iso, **kw: {
                "status": "ok", "movements": []})
        from webui.services.insiders import InsiderService
        out = InsiderService().overview("PETR4")
        titles = " | ".join(str(s.get("title", "")) for s in
                            out.get("sections", []))
        assert "Clusters de compra (semanas)" in titles


# ── [v2.2.2.4-fix1] THE VOLUME COLORS — the user's asks ────────────────────

def test_the_volume_cells_wear_the_side_color(tmp_path, monkeypatch):
    """The user's asks: "volume colum, if its compra make font green if
    venda make font red" (Movimentações) + "same color for fonts to vol
    comprado, vol vendido and net volume" (the Mensal table) — the
    {text, cls} cells carry val-pos/val-neg, the generic renderer's own
    class contract."""
    from webui.services.insiders import InsiderService
    svc = InsiderService()
    movs = [
        {"Data_Movimentacao": "2026-12-01", "Tipo_Cargo": "Diretor",
         "Tipo_Movimentacao": "Compra à vista", "Tipo_Ativo": "AÇÕES",
         "Quantidade": 100, "Preco_Unitario": 10.0, "Volume": 1000.0},
        {"Data_Movimentacao": "2026-12-02", "Tipo_Cargo": "Diretor",
         "Tipo_Movimentacao": "Venda à vista", "Tipo_Ativo": "AÇÕES",
         "Quantidade": 50, "Preco_Unitario": 20.0, "Volume": 1000.0},
        {"Data_Movimentacao": "2026-12-03", "Tipo_Cargo": "Diretor",
         "Tipo_Movimentacao": "Posse", "Tipo_Ativo": "AÇÕES",
         "Quantidade": None, "Preco_Unitario": None, "Volume": None},
    ]
    rows = svc._tx_rows(movs)
    # the compra row's Volume cell: green; the venda row: red; the
    # posse row (no volume): the plain string, no cls
    assert rows[0][6] == {"text": "R$ 1.000,00", "cls": "val-pos"}
    assert rows[1][6] == {"text": "R$ 1.000,00", "cls": "val-neg"}
    assert rows[2][6] == "—"

    # the Mensal table's three volume columns: comprado green ·
    # vendido red · net by its sign (the _signed_vol_cell contract)
    from webui.services.insiders import _signed_vol_cell
    assert _signed_vol_cell(10.0) == {"text": "R$ 10,00",
                                       "cls": "val-pos"}
    assert _signed_vol_cell(-4.5) == {"text": "R$ -4,50",
                                      "cls": "val-neg"}
    assert _signed_vol_cell(0.0) == "R$ 0,00"
    assert _signed_vol_cell(None) == "—"


def test_the_monthly_table_volume_columns_carry_the_cls_cells(
        tmp_path, monkeypatch):
    """The Mensal table's rows ship the {text, cls} cells for Vol
    Comprado / Vol Vendido / Net Volume (the renderer wraps them in
    their own spans — the fonts the user asked to color)."""
    _recent_vlmo_root(tmp_path, monkeypatch, 2)
    from webui.services.insiders import InsiderService
    out = InsiderService().monthly("TEST4")
    tbl = [s for s in out["sections"] if s.get("type") == "table"][0]
    assert tbl["columns"] == ["Mês", "Transações", "Qtd Comprada",
                              "Qtd Vendida", "Vol Comprado",
                              "Vol Vendido", "Net Volume"]
    # the netting month (bought 10.000 / sold 9.500 / net 500)
    row = next(r for r in tbl["rows"]
               if r[4]["text"] == "R$ 10.000,00")
    assert row[4] == {"text": "R$ 10.000,00", "cls": "val-pos"}
    assert row[5] == {"text": "R$ 9.500,00", "cls": "val-neg"}
    assert row[6] == {"text": "R$ 500,00", "cls": "val-pos"}


def test_the_zero_volume_cells_wear_no_color():
    """[v2.2.2.5] the user's zero rule ("vol comprado and vol vendido
    when the value is 0 dont color font"): a R$ 0,00 volume reads the
    PLAIN string on every insider surface — the side color rides the
    VALUE, not the column (_side_vol_cell).
    [v2.2.2.6] the NEGATIVE twin (the user's mensal ask: "vol comprado
    is value is negative, font red / vol vendido if value is negative
    font green — its the oposite of the regular rule for this case
    makes sense, keep current rules as well"): a negative volume
    INVERTS the side colors — comprado negativo → RED, vendido
    negativo → GREEN — while the positive rules and the plain zero
    stay untouched."""
    from webui.services.insiders import _side_vol_cell
    assert _side_vol_cell(0.0, "compra") == "R$ 0,00"
    assert _side_vol_cell(0.0, "venda") == "R$ 0,00"
    assert _side_vol_cell(10.0, "compra") == {
        "text": "R$ 10,00", "cls": "val-pos"}
    assert _side_vol_cell(10.0, "venda") == {
        "text": "R$ 10,00", "cls": "val-neg"}
    # [v2.2.2.6] the inverted negative colors
    assert _side_vol_cell(-10.0, "compra") == {
        "text": "R$ -10,00", "cls": "val-neg"}
    assert _side_vol_cell(-10.0, "venda") == {
        "text": "R$ -10,00", "cls": "val-pos"}
    assert _side_vol_cell(None, "compra") == "—"
    # the Movimentações rows: a ZERO-volume compra reads plain
    from webui.services.insiders import InsiderService
    svc = InsiderService()
    movs = [
        {"Data_Movimentacao": "2026-12-01", "Tipo_Cargo": "Diretor",
         "Tipo_Movimentacao": "Compra à vista", "Tipo_Ativo": "AÇÕES",
         "Quantidade": 100, "Preco_Unitario": 0.0, "Volume": 0.0},
    ]
    rows = svc._tx_rows(movs)
    assert rows[0][6] == "R$ 0,00"        # no cls on the zero


def test_the_portfolio_clusters_ship_week_c_and_vol(
        tmp_path, monkeypatch):
    """[v2.2.2.5] the carteira 🕵️ payload rows carry week_c (the
    dd/mm/aa compact year the cell reads) + the numeric vol (the
    zero-volume rule) beside the full week_br tooltip date."""
    from datetime import date, datetime, timedelta
    from tests.webui.conftest import _isolated_settings
    _isolated_settings(tmp_path, monkeypatch)
    _today = date(2026, 12, 8)
    last_mon = _today - timedelta(days=_today.weekday())
    monkeypatch.setattr("webui.ports.brazil_now",
                        lambda: datetime.fromisoformat(
                            "2026-12-08T16:30:00"), raising=True)
    class _FakeSvc:
        def positions(self, scope):
            return {"status": "ok",
                    "positions": [{"ticker": "PETR4", "qty": 100}]}
    monkeypatch.setattr(
        "webui.services.portfolio.portfolio_service",
        lambda: _FakeSvc())
    import webui.services.insiders as insmod
    monkeypatch.setattr(
        insmod, "purchases_window",
        lambda company, since_iso, **kw: {
            "status": "ok", "company": company,
            "movements": [
                {"Data_Movimentacao": last_mon.isoformat(),
                 "Volume": 0.0} for _ in range(3)]})
    monkeypatch.setattr(
        insmod, "sales_window",
        lambda company, since_iso, **kw: {
            "status": "ok", "company": company, "movements": []})
    from webui.services.insiders import InsiderService
    out = InsiderService().portfolio_clusters("all")
    row = out["rows"][0]
    assert row["week_c"] == "07/12/26"
    assert row["week_br"] == "07/12/2026"      # the tooltip's own
    assert row["vol"] == 0.0                   # numeric rides zero
    assert row["vol_br"] == "R$ 0,00"          # and stays plain


def test_the_by_role_volume_columns_carry_the_cls_cells(
        tmp_path, monkeypatch):
    """The Por Cargo table matches (the "adapt the other tabs and
    tables as well" ask) and its chart's sold bars ride NEGATIVE."""
    _recent_vlmo_root(tmp_path, monkeypatch, 2)
    from webui.services.insiders import InsiderService
    out = InsiderService().by_role("TEST4")
    tbl = [s for s in out["sections"] if s.get("type") == "table"][0]
    assert tbl["columns"][-3:] == ["Vol Comprado", "Vol Vendido",
                                   "Net Volume"]
    row = tbl["rows"][0]
    assert row[-3] == {"text": "R$ 12.100,00", "cls": "val-pos"}
    assert row[-2] == {"text": "R$ 9.500,00", "cls": "val-neg"}
    assert row[-1] == {"text": "R$ 2.600,00", "cls": "val-pos"}
    chart = [s for s in out["sections"] if s.get("type") == "chart"][0]
    ds = {d["label"]: d for d in chart["chart_data"]["data"]["datasets"]}
    assert -9500.0 in ds["Vol Vendido"]["data"]
