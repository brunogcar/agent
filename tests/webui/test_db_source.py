"""tests/webui/test_db_source.py — the DB source contract (v1.28.14).

docs/webui/SPINOFF.md §9b's groundwork: the memory stays readable from
the SQLite FILES as it is, and the SAME data will eventually be readable
from an EXTERNAL database (PostgreSQL via docker — the migration phase;
nothing migrates yet). What ships now is the CONTRACT:

  - ``data_sources._base.catalog.db_source()`` — WEBUI_DB_SOURCE
    (file|external) + WEBUI_DB_URL, fail-loud on every bad shape (a
    typo must never silently read files while the operator believes an
    external DB answers);
  - ``resolve_data_root()`` — the ONE data-root chain (root + source
    label from the same call; the preflight panel and the launcher's
    WAL pass ride it);
  - the JSON stores (settings/portfolio) follow the SAME chain — the
    wave-2 external review proved the old private copies ignored
    WEBUI_DATA_ROOT (the §9 handoff would move the SQLite DBs and leave
    the portfolio behind, silently forking it);
  - the launcher refuses to start on WEBUI_DB_SOURCE=external (the
    external read path arrives with the migration — starting on the
    files anyway would be the silent fork the contract exists to kill).

Run:  python -m pytest tests/webui/test_db_source.py -q
"""
from __future__ import annotations

from pathlib import Path

from data_sources._base.catalog import (
    DB_SOURCE_EXTERNAL,
    DB_SOURCE_FILE,
    data_file,
    db_source,
    db_url_masked,
    resolve_data_root,
)


def _clean(monkeypatch):
    """The ambient environment never leaks in (the contract is
    env-driven — every test starts from the documented default)."""
    for key in ("WEBUI_DB_SOURCE", "WEBUI_DB_URL", "WEBUI_DATA_ROOT"):
        monkeypatch.delenv(key, raising=False)


# ── db_source(): the contract ────────────────────────────────────────────────

def test_default_source_is_file(monkeypatch):
    _clean(monkeypatch)
    assert db_source() == (DB_SOURCE_FILE, None)


def test_file_source_with_a_staged_url_returns_it_untouched(monkeypatch):
    # A staged URL + source=file is NOT an error — the launcher warns
    # (the knob is pre-staged for the migration; ignored until then).
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "FILE ")   # case/space folded
    monkeypatch.setenv("WEBUI_DB_URL",
                       "postgresql://u:p@localhost:5432/agent")
    assert db_source() == (DB_SOURCE_FILE,
                           "postgresql://u:p@localhost:5432/agent")


def test_external_requires_a_url(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    try:
        db_source()
        raise AssertionError("external without a URL must fail loud")
    except ValueError as e:
        assert "WEBUI_DB_URL" in str(e)


def test_external_is_postgresql_only(monkeypatch):
    # The engine decision is recorded in SPINOFF.md §9b — a non-Postgres
    # URL is a config error, not a silently-ignored knob.
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    monkeypatch.setenv("WEBUI_DB_URL", "mysql://u:p@localhost/db")
    try:
        db_source()
        raise AssertionError("a non-PostgreSQL URL must fail loud")
    except ValueError as e:
        assert "PostgreSQL" in str(e)


def test_external_postgres_url_is_recognized(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "external")
    monkeypatch.setenv("WEBUI_DB_URL", "postgresql://u:p@db:5432/agent")
    assert db_source() == (DB_SOURCE_EXTERNAL,
                           "postgresql://u:p@db:5432/agent")
    # the legacy postgres:// scheme reads the same decision
    monkeypatch.setenv("WEBUI_DB_URL", "postgres://u:p@db:5432/agent")
    assert db_source() == (DB_SOURCE_EXTERNAL,
                           "postgres://u:p@db:5432/agent")


def test_unknown_source_fails_loud(monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DB_SOURCE", "externel")   # the typo case
    try:
        db_source()
        raise AssertionError("a typo'd source must fail loud")
    except ValueError as e:
        assert "WEBUI_DB_SOURCE" in str(e)


def test_the_url_never_echoes_credentials():
    assert db_url_masked("postgresql://user:secret@db:5432/agent") == \
        "postgresql://…@db:5432/agent"
    assert db_url_masked("postgresql://no-creds/db") == "postgresql://no-creds/db"
    assert db_url_masked(None) == ""


# ── resolve_data_root(): the ONE chain ──────────────────────────────────────

def test_env_root_beats_the_agent_config(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    assert resolve_data_root() == (tmp_path, "env")


def test_agent_config_is_the_default_chain(monkeypatch):
    _clean(monkeypatch)
    from webui.ports import cfg
    root, src = resolve_data_root()
    assert (root, src) == (Path(getattr(cfg, "memory_root")), "agent-config")


def test_data_dir_follows_the_same_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from data_sources._base.catalog import data_dir
    assert data_dir("cvm") == tmp_path / "cvm"
    assert (tmp_path / "cvm").is_dir()   # data_dir keeps its mkdir contract


def test_data_root_source_is_the_label_half(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from data_sources._base.catalog import data_root_source
    assert data_root_source() == "env"


# ── the JSON stores follow the ONE chain (the wave-2 fork proof) ────────────

def test_settings_path_honors_webui_data_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from webui.services.settings import _settings_path
    assert _settings_path() == tmp_path / "webui_settings.json"


def test_portfolio_path_honors_webui_data_root(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(tmp_path))
    from webui.services.portfolio import _portfolio_path
    assert _portfolio_path() == tmp_path / "webui_portfolio.json"


def test_data_file_never_mkdirs(monkeypatch, tmp_path):
    # The diagnostics contract: resolving a store's path must never
    # leave an empty tree behind (the preflight panel probes freely).
    _clean(monkeypatch)
    fresh = tmp_path / "fresh-root"
    monkeypatch.setenv("WEBUI_DATA_ROOT", str(fresh))
    assert data_file("webui_settings.json") == fresh / "webui_settings.json"
    assert not fresh.exists()
