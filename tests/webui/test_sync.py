"""tests/webui/test_sync.py — the sync-honesty area (the sync_guard
registry, the bridge sync engine and the engines' desc fallbacks).

The v1.28.6 round + its [fix 1] engine-fallback pins:

  1. SYNC HONESTY — the sync_guard registry passes verbose=True to the
     CVM engines ([itr] lines in the drawer + terminal), a 'partial'
     engine result (year downloads failed) surfaces as a FAILED job (not
     'concluída' over an empty DB), an honestly-ok one still reports ok.
  2. NO BRAPI — the 401-noise ^BVSP call is gone: no brapi import in
     the beta engine (the local COTAHIST proxy is THE source) and no
     brapi import left anywhere in live code (the package + docs were
     deleted).
  3. THE BRIDGE FCA FAST PATH — a ticker resolved via FCA (local, no
     network) still ensures its dividends (the Proventos 'Nenhum
     provento encontrado' for B3SA3 fix).
  4. [v1.28.6 fix 1] THE DESC FALLBACKS — desc_like_clause() emits BOTH
     accented and unaccented stems (SQLite LIKE is accent-sensitive —
     THE accent bug), and a financial-template filer (accented
     descriptions, NO standard codes — the B3SA3 shape) resolves
     through EVERY engine's desc fallback.

Run:  python -m pytest tests/webui/test_sync.py -v
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from types import ModuleType

import pytest

from tests.webui.conftest import REPO, TEST, _bridge  # noqa: F401


# ── 1. Sync honesty — verbose CVM engines, partial → FALHOU ─────────────────

def test_sync_registry_verbose_for_cvm_engines():
    """dfp/itr/fre/ipe/cad syncs pass verbose=True — the [itr]/[dfp] …
    lines reach the terminal + the 📜 drawer (was: zero engine logs)."""
    import skills._base.sync_guard as sg
    for src in ("dfp", "itr", "fre", "ipe", "cad"):
        _, _, kwargs_fn = sg._SYNC_REGISTRY[src]
        kwargs = kwargs_fn(2026, 2025, None, "")
        assert kwargs.get("verbose") is True, src


def test_sync_partial_wrapped_as_failure(monkeypatch, capsys):
    """A 'partial' engine result (year downloads failed) surfaces as a
    FAILED job — was wrapped 'ok' → 'concluída' over an empty DB."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")

    def fake_sync(**kwargs):
        return {"status": "partial", "errors": [
            {"year": 2026, "error": "403 Forbidden"},
            {"year": 2025, "error": "timeout"}], "total_rows": 0}

    fake.sync = fake_sync
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    out = sg._trigger_sync("itr")
    assert out["status"] == "error"
    assert "403 Forbidden" in out["error"] and "timeout" in out["error"]
    assert "PARTIAL" in capsys.readouterr().out


def test_sync_ok_still_ok(monkeypatch):
    """An honestly-ok engine result still reports ok (no over-flagging)."""
    import skills._base.sync_guard as sg

    fake = ModuleType("data_sources.cvm.itr.sync_engine")
    fake.sync = lambda **kw: {"status": "ok", "total_rows": 100}
    monkeypatch.setitem(__import__("sys").modules,
                        "data_sources.cvm.itr.sync_engine", fake)
    assert sg._trigger_sync("itr")["status"] == "ok"


# ── 2. No brapi anywhere ─────────────────────────────────────────────────────

def test_beta_engine_has_no_brapi():
    """The 401-noise ^BVSP call is gone: no brapi import in the beta
    engine, the local COTAHIST proxy is THE source, and the package
    + docs are deleted."""
    src = (REPO / "skills" / "cvm" / "calculations" / "engines" / "beta.py").read_text(encoding="utf-8")
    assert "from data_sources.b3.brapi" not in src
    assert "_IBOV_BRAPI_FAILED" not in src
    assert "_fetch_ibov_proxy_from_cotahist" in src
    # the package, its tests and its docs are gone. [v1.28.8] The check
    # is SOURCE-shaped (no *.py under the path): a leftover __pycache__
    # dir — Python keeps the compiled cache of a deleted package alive
    # until cleaned — must not fail the "package is gone" contract.
    # (If your checkout trips this: git rm the dir or run
    # Remove-Item -Recurse -Force data_sources\b3\brapi + ...tests +
    # ...docs twins below.)
    for _gone in (
        REPO / "data_sources" / "b3" / "brapi",
        REPO / "tests" / "data_sources" / "b3" / "brapi",
        REPO / "docs" / "data_sources" / "b3" / "brapi",
    ):
        assert not _gone.exists() or not any(_gone.rglob("*.py")), (
            f"{_gone} still carries Python sources — the brapi package "
            f"must be fully deleted"
        )


def test_no_brapi_left_in_live_code():
    """No live Python file imports the brapi data source anymore (the
    historical 'REMOVED' comments in changelogs/docstrings are fine —
    only import statements would break)."""
    for py in REPO.rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"^\s*(from|import)\s+.*brapi", text, re.M):
            # allow the removal notes inside strings/comments only if the
            # line is a pure comment
            line = m.group(0)
            assert line.lstrip().startswith("#"), f"{py}: {line.strip()}"


# ── 3. The bridge FCA fast path ensures dividends ────────────────────────────

def test_bridge_fca_fast_path_ensures_dividends(tmp_path, monkeypatch):
    """[v1.28.6] A ticker resolved via FCA (local, no network) used to
    return BEFORE the dividends step — its cash_dividends rows never
    landed (Proventos: 'Nenhum provento encontrado' for B3SA3). The
    fast-path now calls _ensure_dividends (idempotent via sync_state)."""
    import data_sources.cvm.bridge.sync_engine as se

    bdb = tmp_path / "bridge.db"
    bdb.write_bytes(b"")  # fresh file

    def fake_connect(read_only=False):
        conn = sqlite3.connect(str(bdb))
        conn.row_factory = sqlite3.Row
        return conn

    monkeypatch.setattr(se, "connect", fake_connect)
    monkeypatch.setattr(
        se, "_try_fca_resolution",
        lambda ticker: {"cnpj": "09346601000125", "cd_cvm": "22686",
                        "nome_empresarial": "B3 S.A. — BRASIL, BOLSA DE VALORES"})
    monkeypatch.setattr(se, "_cad_lookup_by_cnpj", lambda cnpj: None)

    calls: list[tuple] = []

    def fake_ensure(ticker, force, trace_id):
        calls.append((ticker, force, trace_id))
        return "22686", "B3", "ok", ""

    monkeypatch.setattr(se, "_ensure_dividends", fake_ensure)

    res = se._sync_one("B3SA3", force=True, trace_id="t1")
    assert res["status"] == "ok"
    assert res["source"] == "fca"
    assert calls == [("B3SA3", True, "t1")]   # dividends ensured on the FCA path

    # and the mapping actually landed in bridge.db
    conn = sqlite3.connect(str(bdb))
    row = conn.execute("SELECT ticker, cnpj, cd_cvm FROM ticker_map "
                       "WHERE ticker='B3SA3'").fetchone()
    conn.close()
    assert row and row[1] == "09346601000125" and row[2] == "22686"


# ── 4. [v1.28.6 fix 1] the desc fallbacks ────────────────────────────────────

def test_desc_match_accent_variants():
    """THE ACCENT BUG: the old unaccented stems ('Lucro Liquido') never
    matched the accented CVM descriptions ('Lucro Líquido do Período')
    — SQLite LIKE is accent-sensitive. desc_like_clause() now emits
    BOTH forms, parameterized."""
    from skills.cvm.calculations.engines._desc_match import (
        strip_accents, stem_variants, desc_like_clause,
    )
    assert strip_accents("Lucro Líquido") == "Lucro Liquido"
    assert stem_variants("Lucro Líquido") == ("Lucro Líquido", "Lucro Liquido")
    clause, params = desc_like_clause(("Lucro Líquido",))
    assert clause == "(c.descricao LIKE ? OR c.descricao LIKE ?)"
    assert "%Lucro Líquido%" in params and "%Lucro Liquido%" in params
    # AND the real proof: SQLite matches the accented CVM row
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE t (descricao TEXT)")
    con.execute("INSERT INTO t VALUES ('Lucro Líquido do Período')")
    row = con.execute(f"SELECT COUNT(*) FROM t AS c WHERE {clause}", params).fetchone()
    assert row[0] == 1, "the accent fix must match the accented description"


def test_financial_filer_engine_fallback(tmp_path, monkeypatch):
    """A financial-template filer (accented descriptions, NO standard
    codes — the B3SA3 shape) resolves through EVERY engine's desc
    fallback: DRE (earnings/revenue/ebit), BPP (pl/debt), BPA
    (cash/total_assets) and DFC (fco/fci)."""
    root = tmp_path / "cvm"
    root.mkdir()
    con = sqlite3.connect(str(root / "dfp.db"))
    con.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    con.execute("INSERT INTO empresas (cnpj, nome, ano, cd_cvm) VALUES (?, ?, 2024, '1621')",
                (TEST, "B3 S.A. - BRASIL, BOLSA, BALCAO"))
    fin_rows = [
        ("1.1.9", "Ativo Total", 48901200000.0),
        ("1.1.1.1", "Caixa e Equivalentes de Caixa", 10872000000.0),
        ("2.9.9", "Patrimônio Líquido", 20471000000.0),
        ("2.5.1", "Empréstimos e Financiamentos", 7479000000.0),
        ("3.99.01", "Receitas de Intermediação Financeira", 12468000000.0),
        ("3.99.04", "Resultado Antes do Resultado Financeiro e dos Tributos", 5746000000.0),
        ("3.99.07", "Resultado Líquido Consolidado", 5426000000.0),
        ("6.99.01", "Caixa Líquido Atividades Operacionais", 10012000000.0),
        ("6.99.02", "Caixa Líquido Atividades de Investimento", -5248000000.0),
    ]
    for cod, desc, val in fin_rows:
        con.execute(
            "INSERT INTO contas (id_empresa, codigo, descricao, grupo, consolidado, "
            "data_ini_exerc, data_fim_exerc, meses, ordem_exerc, versao, st_conta_fixa, valor) "
            "VALUES (1, ?, ?, 'X', 1, '2024-01-01', '2024-12-31', 12, 'ÚLTIMO', '1', 1, ?)",
            (cod, desc, val))
    con.commit()
    con.close()
    # An empty ITR db (schema only) — the engines' ITR pass finds nothing
    # and falls back to the DFP annual values (the production shape when
    # the quarterly source is missing).
    itr = sqlite3.connect(str(root / "itr.db"))
    itr.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY AUTOINCREMENT,
            cnpj TEXT NOT NULL, nome TEXT NOT NULL, ano INTEGER NOT NULL,
            cd_cvm TEXT, UNIQUE (cnpj, ano));
        CREATE TABLE contas (id_empresa INTEGER NOT NULL, codigo TEXT NOT NULL,
            descricao TEXT NOT NULL, grupo TEXT, consolidado INTEGER,
            data_ini_exerc TEXT, data_fim_exerc TEXT, meses INTEGER,
            ordem_exerc TEXT, versao TEXT, st_conta_fixa INTEGER,
            valor REAL, escala TEXT, moeda TEXT);
    """)
    itr.commit()
    itr.close()
    # Point the whole CVM layer at tmp_path (cfg.memory_root — the same
    # strategy as the vlmo fixture): dfp.db = tmp/cvm/dfp.db and the
    # bridge = tmp/cvm/bridge.db.
    from core.config import cfg
    monkeypatch.setattr(cfg, "memory_root", str(tmp_path), raising=False)
    import data_sources.cvm._db as cvmdb
    monkeypatch.setattr(cvmdb, "cvm_db_path", lambda: root, raising=False)
    import data_sources.cvm._bridge as cvmbr
    monkeypatch.setattr(cvmbr, "bridge_db_path", lambda: root / "bridge.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "dfp_db_path", lambda: root / "dfp.db",
                        raising=False)
    monkeypatch.setattr(cvmbr, "itr_db_path", lambda: root / "itr.db",
                        raising=False)
    _bridge(tmp_path, [("B3SA3", TEST)])

    from datetime import datetime
    today = datetime.now().strftime("%Y-%m-%d")
    from skills.cvm.calculations.engines.dre.earnings import ttm_earnings_at
    from skills.cvm.calculations.engines.dre.revenue import revenue_at
    from skills.cvm.calculations.engines.dre.ebit import ebit_at
    from skills.cvm.calculations.engines.bpp.pl import pl_at
    from skills.cvm.calculations.engines.bpp.debt import debt_at
    from skills.cvm.calculations.engines.bpa.cash import cash_at
    from skills.cvm.calculations.engines.bpa.total_assets import total_assets_at
    from skills.cvm.calculations.engines.dfc.operating_cf import operating_cf_at
    from skills.cvm.calculations.engines.dfc.investing_cf import investing_cf_at

    assert ttm_earnings_at("B3SA3", today) == pytest.approx(5426000000.0)
    assert revenue_at("B3SA3", today) == pytest.approx(12468000000.0)
    assert ebit_at("B3SA3", today) == pytest.approx(5746000000.0)
    assert pl_at("B3SA3", today) == pytest.approx(20471000000.0)
    assert debt_at("B3SA3", today) == pytest.approx(7479000000.0)
    assert cash_at("B3SA3", today) == pytest.approx(10872000000.0)
    assert total_assets_at("B3SA3", today) == pytest.approx(48901200000.0)
    assert operating_cf_at("B3SA3", today) == pytest.approx(10012000000.0)
    assert investing_cf_at("B3SA3", today) == pytest.approx(-5248000000.0)


# ── the v1.28.12 preflight-mirror drift guard (external review) ────────────

def test_preflight_db_inventory_does_not_drift_from_upstream():
    """[v1.28.12] preflight.py hand-mirrors the sync engines' DB inventory
    (paths + expected tables) — external review flagged it as the highest
    drift risk at the spin-off cut: upstream renames a table and the panel
    silently starts reporting 'tabelas ausentes' for tables that were only
    RENAMED. This pins the mirror: every mirrored (domain, file) must still
    be a DB the data_sources tree references, and every mirrored table must
    still exist upstream (as a created/declared name). An upstream rename
    fails HERE first — the failure names the exact row to update."""
    import re as _re
    from webui.services.preflight import _db_inventory

    src = []
    for dirpath, dirnames, filenames in os.walk(
            Path(__file__).resolve().parents[2] / "data_sources"):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            if fn.endswith(".py"):
                src.append(open(Path(dirpath) / fn,
                                encoding="utf-8-sig").read())
    upstream = "\n".join(src)

    drift: list[str] = []
    for spec in _db_inventory():
        where = f"{spec['domain']}/{spec['file']}"
        if spec["file"] not in upstream:
            drift.append(f"{where}: the .db file is not referenced by any "
                         f"data_sources module anymore (renamed upstream?)")
        for tbl in spec["tables"]:
            if not _re.search(r"\b" + _re.escape(tbl) + r"\b", upstream):
                drift.append(f"{where}: table '{tbl}' does not exist "
                             f"upstream (renamed?)")
    assert not drift, (
        "preflight's DB inventory drifted from data_sources (update "
        "webui/services/preflight.py's _db_inventory to match "
        "upstream — the panel was about to report phantom 'tabelas "
        "ausentes'):\n  " + "\n  ".join(drift))


def test_the_data_root_resolution_is_pinned():
    """[v1.28.12] The WEBUI_DATA_ROOT / agent-config / cwd-fallback chain
    (external review's silent-fork finding) — pinned both ways: the env
    var BEATS the agent config, and the fallback only fires when
    core.config is unimportable (the loud stderr warning rides along)."""
    import data_sources._base.catalog as catalog

    # env wins over the agent config
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("WEBUI_DATA_ROOT", str(Path("/tmp/zzz-root")))
        assert catalog.data_root_source() == "env"
        d = catalog.data_dir("ddm")
        assert str(d) == str(Path("/tmp/zzz-root/ddm"))
        assert d.exists()  # created (idempotent mkdir stays)
    # without the env, the agent config wins (core.config imports in the
    # agent repo) — and the source is visible for the preflight panel
    assert catalog.data_root_source() == "agent-config"


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.10 force-sync route test moves
# here, into its ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_sync_all_force_param_reaches_the_service():
    """?force=1 → trigger_sync_all(stale_only=False) — the user's ask:
    "i couldnt sync sources as it is set to 24 hours"."""
    from fastapi.testclient import TestClient
    from webui.app import create_app
    client = TestClient(create_app(), base_url="http://127.0.0.1:8000")
    calls: list[bool] = []

    from webui.routes import sync as syncmod
    orig = syncmod._sync_service.trigger_sync_all

    def _spy(stale_only=True):
        calls.append(stale_only)
        return {"started": [], "skipped_fresh": 0, "already_running": 0,
                "total_sources": 0}

    syncmod._sync_service.trigger_sync_all = _spy
    try:
        assert client.post("/api/webui/sync/all").status_code == 200
        assert client.post("/api/webui/sync/all?force=1").status_code == 200
    finally:
        syncmod._sync_service.trigger_sync_all = orig
    assert calls == [True, False]
