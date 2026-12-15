"""webui/services/preflight.py — system pre-flight checks.

[v1.7] Health checks surfaced in the UI BEFORE things break at render
time: DB existence + schema + WAL + row sanity, sync coverage, runtime
(vendor assets, Python, disk, write access), the v1.7 adapter registry,
and launch configuration. Errors used to surface deep inside engines
("FileNotFoundError: dfp.db — Run sync first" mid-dashboard); the
preflight panel shows the same diagnosis on ONE page.

Checklist model:
  - Every check returns {id, label, status: ok|warn|fail, detail, hint?}.
  - Groups: bancos (per-DB), dados (sync coverage), sistema, adapters,
    configuracao. Overall status = worst check.
  - PT-BR labels/details (content language — same convention as the
    sync page partials).

Side-effect policy: diagnostics must not mutate anything ([v1.28.14]
the write probe included — ``os.access`` replaced the
``.preflight_probe`` write/delete). The ONE chain is
``data_sources._base.catalog.resolve_data_root()`` ([v1.28.14] — this
service's private ``_memory_root`` copy is gone; the canonical resolver
does NOT mkdir, so a missing DB never leaves empty domain folders
behind), and the JSON stores ride the same chain now (the panel checks
them below — the wave-2 review proved the runbook's instrument panel
was blind to the single most irreplaceable file in the tree).

DB source (v1.28.14): the ``cfg:dbsource`` row shows the
``WEBUI_DB_SOURCE`` / ``WEBUI_DB_URL`` contract's state (SPINOFF.md §9b
— file ok; external = the migration phase hasn't shipped, the launcher
refuses to start; bad values = FAIL with the reason; the URL never
echoes credentials).

DB inventory: paths mirror the sync engines' catalogs (single source of
truth upstream); expected tables mirror the CREATE TABLE statements in
``data_sources/*/catalog.py``. Row sanity uses ``MAX(rowid)`` (O(1) —
COUNT(*) would full-scan multi-GB tables; a handoff-grade integrity
proof needs real COUNT(*) + SHA-256 — see SPINOFF.md §9, not this panel).
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

_OK, _WARN, _FAIL = "ok", "warn", "fail"
_WORST = {_OK: 0, _WARN: 1, _FAIL: 2}

# Vendor assets the shell loads on every page (base.html) — a broken
# install (missing file) means a blank page, so this is a hard fail.
# [v2.2.2.2] app.js is NINE ordered modules now (the app.js split —
# docs/webui/SPINOFF.md §13): the whole family must exist.
_VENDOR_ASSETS = (
    "vendor/htmx.min.js",
    "vendor/alpine.min.js",
    "vendor/chart.umd.min.js",
    "vendor/hammer.min.js",
    "vendor/chartjs-plugin-zoom.min.js",
    "css/app.css",
    "js/modules/00-bootstrap.js",
    "js/modules/10-flight-charts.js",
    "js/modules/20-company-charts.js",
    "js/modules/30-ticker-tools.js",
    "js/modules/40-sim-widgets.js",
    "js/modules/50-grid-system.js",
    "js/modules/60-alerts-global.js",
    "js/modules/70-carteira-page.js",
    "js/modules/80-settings-boot.js",
)

_MIN_PY = (3, 10)          # codebase uses PEP 604 unions (int | None)
_MIN_FREE_GB = 2           # syncs download CVM ZIPs (hundreds of MB)


# ── DB inventory ─────────────────────────────────────────────────────────────
# (domain, file, sync source key, PT-BR label, expected tables, rows table,
#  core?, rekey?) — core DBs fail the panel when missing; feature DBs only
#  warn. rekey=True → the DB carries a user_version marker that must be
#  >= _REKEY_VERSION (set by the ITR engine's re-key pass — the sync
#  re-keys each year as it re-parses; see ARCHITECTURE.md decision 12).

_REKEY_VERSION = 2  # ITR snapshot re-key marker [v1.7.1]

def _db_inventory() -> list[dict[str, Any]]:
    return [
        # CVM
        dict(domain="cvm", file="dfp.db", source="dfp",
             label="DFP — demonstrações anuais",
             tables=["empresas", "contas", "sync_state"],
             rows_table="contas", core=True),
        dict(domain="cvm", file="itr.db", source="itr",
             label="ITR — demonstrações trimestrais",
             tables=["empresas", "contas", "sync_state"],
             rows_table="contas", core=True, rekey=True),
        dict(domain="cvm", file="fre.db", source="fre",
             label="FRE — formulário de referência",
             tables=["documentos", "posicao_acionaria", "sync_state"],
             rows_table="documentos", core=True),
        dict(domain="cvm", file="fca.db", source="fca",
             label="FCA — formulário cadastral",
             tables=["fca_geral", "fca_valor_mobiliario", "sync_state"],
             rows_table="fca_valor_mobiliario", core=True),
        dict(domain="cvm", file="cad.db", source="cad",
             label="CAD — cadastro de companhias",
             tables=["cia_aberta", "sync_state"],
             rows_table="cia_aberta", core=True),
        dict(domain="cvm", file="bridge.db", source="bridge",
             label="Bridge — ticker ↔ CNPJ",
             tables=["ticker_map", "sync_log"],
             rows_table="ticker_map", core=True),
        dict(domain="cvm", file="ipe.db", source="ipe",
             label="IPE — eventos corporativos",
             tables=["eventos", "sync_state"], rows_table="eventos"),
        dict(domain="cvm", file="vlmo.db", source="vlmo",
             label="VLMO — atividade de insiders",
             tables=["vlmo_documents", "vlmo_movements", "sync_state"],
             rows_table="vlmo_movements"),
        dict(domain="cvm", file="cgvn.db", source="cgvn",
             label="CGVN — práticas de governança",
             tables=["cgvn_documents", "cgvn_practices", "sync_state"],
             rows_table="cgvn_practices"),
        # B3
        dict(domain="b3", file="cotahist.db", source="cotahist",
             label="COTAHIST — cotações históricas",
             tables=["cotahist", "sync_state"],
             rows_table="cotahist", core=True),
        dict(domain="b3", file="dividends.db", source="b3_dividends",
             label="Proventos B3 (API)",
             tables=["company_info", "cash_dividends", "stock_dividends",
                     "subscriptions", "sync_state"],
             rows_table="cash_dividends"),
        dict(domain="b3", file="instruments.db", source="b3-api-instruments",
             label="B3 API — instrumentos",
             tables=["instruments", "sync_state"],
             rows_table="instruments"),
        dict(domain="b3", file="trades.db", source="b3-api-trades",
             label="B3 API — trades",
             tables=["trades", "sync_state"], rows_table="trades"),
        dict(domain="b3", file="after_hours.db", source="b3-api-after-hours",
             label="B3 API — after-hours",
             tables=["after_hours", "sync_state"],
             rows_table="after_hours"),
        dict(domain="b3", file="derivatives.db", source="b3-api-derivatives",
             label="B3 API — derivativos (posições em aberto)",
             tables=["derivatives", "sync_state"],
             rows_table="derivatives"),
        dict(domain="b3", file="index.db", source="b3-index",
             label="Índices B3",
             tables=["index_catalog", "index_constituents", "sync_state"],
             rows_table="index_constituents"),
        dict(domain="b3", file="isin_index.db", source="b3-isin",
             label="Índice ISIN (ponte B3)",
             tables=["isin_cnpj", "sync_state"], rows_table="isin_cnpj"),
        # BCB
        dict(domain="bcb", file="sgs.db", source="sgs",
             label="SGS — séries (Selic, IPCA, CDI…)",
             tables=["series_observations", "series_catalog", "sync_state"],
             rows_table="series_observations"),
        dict(domain="bcb", file="focus.db", source="focus",
             label="Focus BCB — expectativas de mercado",
             tables=["expectations_monthly", "expectations_annual",
                     "sync_state"],
             rows_table="expectations_annual"),
        # DDM
        dict(domain="ddm", file="inflation.db", source="ddm-inflation",
             label="DDM — índices de preços",
             tables=["index_observations", "index_catalog", "sync_state"],
             rows_table="index_observations"),
        dict(domain="ddm", file="juros.db", source="ddm-juros",
             label="DDM — juros",
             tables=["juros_observations", "juros_catalog", "sync_state"],
             rows_table="juros_observations"),
        dict(domain="ddm", file="poupanca.db", source="ddm-poupanca",
             label="DDM — poupança",
             tables=["poupanca_observations", "poupanca_catalog",
                     "sync_state"],
             rows_table="poupanca_observations"),
        dict(domain="ddm", file="acoes.db", source="ddm-acoes",
             label="DDM — ações B3",
             tables=["stocks", "stocks_history", "sync_state"],
             rows_table="stocks"),
        dict(domain="ddm", file="focus.db", source="ddm-focus",
             label="DDM — boletim Focus",
             tables=["focus_observations", "sync_state"],
             rows_table="focus_observations"),
        dict(domain="ddm", file="fluxo.db", source="ddm-fluxo",
             label="DDM — fluxo de investidores",
             tables=["fluxo_observations", "sync_state"],
             rows_table="fluxo_observations"),
        dict(domain="ddm", file="dividends.db", source="ddm-dividends",
             label="DDM — dividendos",
             tables=["dividends", "sync_state"], rows_table="dividends"),
    ]


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _fmt_rows(n: int | None) -> str:
    if not n:
        return "0"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} mi"
    if n >= 1_000:
        return f"{n / 1_000:.1f} mil"
    return str(n)


class PreflightService:
    """Runs the pre-flight checklist on demand (cheap — file stats,
    sqlite pragmas and MAX(rowid) probes; ~20 DBs in well under a second)."""

    # ── check helpers ───────────────────────────────────────────────────

    @staticmethod
    def _check(cid: str, label: str, status: str, detail: str,
               hint: str = "") -> dict[str, str]:
        out = {"id": cid, "label": label, "status": status, "detail": detail}
        if hint:
            out["hint"] = hint
        return out

    # ── group: bancos ───────────────────────────────────────────────────

    def _check_db(self, spec: dict[str, Any], root: Path) -> dict[str, str]:
        path = root / spec["domain"] / spec["file"]
        cid = f"db:{spec['source']}"
        label = f"{spec['file']} ({spec['domain']})"

        if not path.exists():
            status = _FAIL if spec.get("core") else _WARN
            return self._check(
                cid, label, status, "arquivo não encontrado",
                hint=f"{spec['label']} — sincronize a fonte "
                     f"'{spec['source']}' na página Sync")

        parts: list[str] = []
        try:
            size = _fmt_size(path.stat().st_size)
        except OSError:
            size = "?"
        parts.append(size)

        # Schema + rows + WAL + re-key marker through ONE read-only connection.
        missing_main: list[str] = []
        wal = ""
        rows_txt = ""
        rekey_pending = False
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
            try:
                names = {r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                for tbl in spec["tables"]:
                    if tbl not in names and tbl != "sync_state":
                        missing_main.append(tbl)
                if "sync_state" not in names:
                    parts.append("sem sync_state")
                mode = conn.execute("PRAGMA journal_mode").fetchone()
                wal = (mode[0] if mode else "").lower()
                if spec.get("rows_table") in names:
                    r = conn.execute(
                        f"SELECT MAX(rowid) FROM {spec['rows_table']}"
                    ).fetchone()
                    rows_txt = _fmt_rows(r[0] if r else None)
                if spec.get("rekey"):
                    uv = conn.execute("PRAGMA user_version").fetchone()
                    rekey_pending = bool(uv and uv[0] < _REKEY_VERSION)
            finally:
                conn.close()
        except sqlite3.Error as e:
            return self._check(cid, label, _FAIL,
                               f"{size} · banco ilegível ({e})")

        if rows_txt:
            parts.append(f"{rows_txt} linhas")
        if wal and wal != "wal":
            parts.append(f"journal={wal}")

        if missing_main:
            return self._check(
                cid, label, _FAIL,
                f"{size} · tabelas ausentes: {', '.join(missing_main)}",
                hint="esquema divergente — reinicie o servidor (se acabou "
                     "de atualizar o código; um processo antigo sincroniza "
                     "sem criar tabelas novas) ou re-sincronize a fonte "
                     f"'{spec['source']}'")
        if rekey_pending:
            return self._check(
                cid, label, _WARN, " · ".join(parts) + " · re-key pendente",
                hint="balanços trimestrais exibem valores de fim de ano — "
                     "sincronize a fonte 'itr' (o botão por fonte força o "
                     "re-download e o motor re-chaveia os snapshots na "
                     "passada); histórico completo: "
                     "sync(full_history=True, force=True) do motor ITR "
                     "(decisão 12 da ARCHITECTURE.md)")
        if rows_txt == "0":
            return self._check(
                cid, label, _WARN,
                f"{size} · tabela principal vazia",
                hint=f"sincronize a fonte '{spec['source']}'")
        if wal and wal != "wal":
            return self._check(
                cid, label, _WARN, " · ".join(parts),
                hint="WAL desativado — rode `python -m core.db_wal` "
                     "(leitores podem bloquear durante syncs)")
        return self._check(cid, label, _OK, " · ".join(parts))

    # ── group: bancos — the JSON stores (v1.28.14) ─────────────────────

    _JSON_STORES = (
        ("webui_settings.json", "Configurações do WebUI (JSON)"),
        ("webui_portfolio.json", "Carteira do WebUI (JSON)"),
    )

    def _json_store_checks(self, root: Path) -> list[dict[str, str]]:
        """[v1.28.14] The two root-level JSON stores join the panel —
        the wave-2 review proved the runbook's instrument panel was
        blind to the single most irreplaceable file in the tree (26
        SQLite DBs checked, 0 JSON stores: a handoff would move the DBs
        and leave the portfolio behind, silently). They ride the ONE
        chain now, so the panel checks them where they really live."""
        out: list[dict[str, str]] = []
        for name, label in self._JSON_STORES:
            cid = f"json:{name}"
            path = root / name
            if not path.exists():
                out.append(self._check(
                    cid, label, _WARN, "arquivo não encontrado",
                    hint="criado no primeiro salvamento — os padrões "
                         "(configurações) ou a carteira vazia servem "
                         "no lugar até lá"))
                continue
            try:
                size = _fmt_size(path.stat().st_size)
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                out.append(self._check(
                    cid, label, _FAIL, f"ilegível ({e})",
                    hint="restaure de um backup (a carteira mantém .bak "
                         "automático a cada gravação) ou substitua o "
                         "arquivo"))
                continue
            if name == "webui_portfolio.json" and isinstance(data, dict):
                out.append(self._check(
                    cid, label, _OK,
                    f"{size} · {len(data.get('users') or [])} usuários · "
                    f"{len(data.get('accounts') or [])} contas · "
                    f"{len(data.get('txs') or [])} transações"))
            else:
                n = len(data) if isinstance(data, dict) else "?"
                out.append(self._check(
                    cid, label, _OK, f"{size} · {n} chaves"))
        return out

    # ── group: dados (sync coverage) ────────────────────────────────────

    def _sync_checks(self) -> list[dict[str, str]]:
        checks: list[dict[str, str]] = []
        try:
            from skills._freshness import get_freshness
            fresh = get_freshness()
        except Exception as e:
            return [self._check("dados:erro", "Sincronizações", _FAIL,
                                f"indisponível ({e})")]

        never = sorted(k for k, ts in fresh.items() if not ts)
        if never:
            checks.append(self._check(
                "dados:never", "Fontes jamais sincronizadas", _WARN,
                f"{len(never)} de {len(fresh)}: {', '.join(never[:8])}"
                + ("…" if len(never) > 8 else ""),
                hint="fontes sem registro de sync — dados dessas fontes "
                     "não existem localmente"))
        else:
            checks.append(self._check(
                "dados:never", "Fontes jamais sincronizadas", _OK,
                f"todas as {len(fresh)} fontes têm registro de sync"))

        try:
            from skills._base.sync_guard import _SYNC_REGISTRY
            n_registry = len(_SYNC_REGISTRY)
        except Exception:
            n_registry = len(fresh)
        checks.append(self._check(
            "dados:registry", "Fontes registradas", _OK,
            f"{n_registry} fontes no sync guard — a tabela acima mostra "
            "a idade de cada uma"))
        return checks

    # ── group: sistema ──────────────────────────────────────────────────

    def _system_checks(self, root: Path) -> list[dict[str, str]]:
        checks: list[dict[str, str]] = []

        checks.append(self._check(
            "sys:python", "Python", _OK if sys.version_info >= _MIN_PY else _FAIL,
            f"{sys.version_info.major}.{sys.version_info.minor}."
            f"{sys.version_info.micro} ({sys.platform})",
            hint="" if sys.version_info >= _MIN_PY
                 else "o código usa uniões PEP 604 — requer 3.10+"))

        static = Path(__file__).resolve().parent.parent / "static"
        missing = [a for a in _VENDOR_ASSETS if not (static / a).exists()]
        checks.append(self._check(
            "sys:assets", "Assets estáticos (vendor + css + js)",
            _OK if not missing else _FAIL,
            "todos presentes" if not missing
            else f"ausentes: {', '.join(missing)}",
            hint="" if not missing else "instalação quebrada — restaure "
                 "webui/static/"))

        if root.exists():
            free = shutil.disk_usage(root).free
            gb = free / (1024 ** 3)
            checks.append(self._check(
                "sys:disk", "Espaço em disco (memory_db)",
                _OK if gb >= _MIN_FREE_GB else _WARN,
                f"{gb:.1f} GB livres",
                hint="" if gb >= _MIN_FREE_GB
                     else "syncs CVM baixam centenas de MB"))
            # [v1.28.14] os.access instead of the .preflight_probe
            # write+unlink — the side-effect policy is "diagnostics
            # never mutate" (the wave-2 reviews caught the probe: it
            # fails on read-only mounts and races when two preflights
            # run at once).
            if os.access(root, os.W_OK):
                checks.append(self._check(
                    "sys:write", "Escrita no memory_db", _OK,
                    "permissão de escrita confirmada"))
            else:
                checks.append(self._check(
                    "sys:write", "Escrita no memory_db", _FAIL,
                    "sem permissão (os.access)",
                    hint="syncs precisam gravar nesta pasta"))
        else:
            checks.append(self._check(
                "sys:disk", "Espaço em disco (memory_db)", _FAIL,
                f"raiz inexistente: {root}",
                hint="a pasta memory_db será criada no primeiro sync"))

        # [v2.2.0.5] SGS transport + the OData migration countdown (BCB
        # Comunicado Nº 46.468): the new platform goes live 15/12/2026;
        # the old SOAP service dies 15/01/2027. PURE LOCAL READS — env
        # config + the fetcher's sticky probe state + the calendar. No
        # network probe (the side-effect policy holds, and a dead
        # endpoint would hang the panel).
        checks.append(self._sgs_transport_check())
        return checks

    def _sgs_transport_check(self) -> dict[str, str]:
        """The SGS transport state + migration countdown (no network I/O).

        [v2.2.0.6] openai F1 — the countdown reads the same BRASÍLIA
        clock the fetcher's calendar gate reads (``brazil_today`` — the
        migration is a Brazilian calendar event; a UTC host must not
        celebrate the 15/12 a day early). openai F4/F5 — the verdicts
        are OBSERVATIONS, not configurations: a sticky legacy error
        newer than the last legacy success means BOTH transports fell
        (a FAIL — the old code answered OK because auto "had a
        fallback"); and the 15/01/2027 SOAP sunset does NOT declare
        the BCData REST facade dead (this project never spoke SOAP —
        BCData has no announced sunset, so a pinned legacy after the
        SOAP date stays a WARN, never a FAIL).
        """
        try:
            from data_sources.bcb.sgs.catalog import (
                ODATA_LIVE_DATE, SOAP_SUNSET_DATE)
            from data_sources.bcb.sgs.fetcher import (
                brazil_today, transport_status)
            ts = transport_status()
        except Exception as e:  # import guards — the panel never 500s
            return self._check(
                "sys:sgs", "BCB SGS — transporte (OData)", _FAIL,
                f"módulo sgs indisponível ({e})")

        today = brazil_today()
        # [v2.2.0.8] openai F1 — THE MALFORMED-DATE GUARD: the fetcher's
        # own _calendar_gate_open fails closed on a typo'd constant;
        # the preflight must never 500 on the same input (the old bare
        # strptime raised and broke the WHOLE diagnostic response).
        try:
            live = datetime.strptime(ODATA_LIVE_DATE, "%Y-%m-%d").date()
            sunset = datetime.strptime(SOAP_SUNSET_DATE, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return self._check(
                "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
                f"ODATA_LIVE_DATE/SOAP_SUNSET_DATE ilegais "
                f"({ODATA_LIVE_DATE!r} / {SOAP_SUNSET_DATE!r}) — o "
                f"fetcher fica no legado (gate fechado) até corrigir",
                hint="a constante mora em data_sources/bcb/sgs/catalog.py")
        d_live = (live - today).days
        d_sunset = (sunset - today).days

        # The honest countdown (PT-BR, negative = already happened).
        if d_live > 0:
            cal = (f"plataforma OData em {d_live}d ({ODATA_LIVE_DATE}); "
                   f"SOAP desliga em {d_sunset}d ({SOAP_SUNSET_DATE})")
        elif d_sunset > 0:
            cal = (f"plataforma OData no ar; SOAP desliga em {d_sunset}d "
                   f"({SOAP_SUNSET_DATE})")
        else:
            cal = "SOAP desligado — a série segue pelo OData/BCData"

        live_br = live.strftime("%d/%m")     # "15/12" — PT-BR short form
        last = ts.get("last_transport") or "—"
        # [v2.2.0.6] openai F4 — the sticky book now answers whether the
        # BCData fallback is SERVING, not just whether it is configured:
        # a legacy error NEWER than the last legacy success + OData
        # suspect = both transports failed recently = FAIL.
        err_at = ts.get("error_at") or {}
        ok_at = ts.get("ok_at") or {}
        legacy_down = (err_at.get("legacy", 0.0) > ok_at.get("legacy", 0.0))
        if ts["mode"] == "auto":
            # [v2.2.0.8] deepseek 6 — FAIL only when BOTH legs are down:
            # in auto+suspect LEGACY is the primary and OData the
            # fallback, so a fresh legacy error with the odata hop
            # SERVING (its ok stamp moved) is the fallback WORKING —
            # the old `ts["suspect"] and legacy_down` alone fired the
            # false "os DOIS transportes caíram" while OData was
            # serving the very fetch that just succeeded.
            odata_down = (err_at.get("odata", 0.0)
                          > ok_at.get("odata", 0.0))
            if ts["suspect"] and legacy_down and odata_down:
                return self._check(
                    "sys:sgs", "BCB SGS — transporte (OData)", _FAIL,
                    f"auto — OData suspeito ({ts['failures']} falha(s)) e "
                    f"o BCData também falhou na última tentativa — os "
                    f"DOIS transportes caíram. {cal}",
                    hint="verifique rede/proxy — Sincronizar tudo re-testa "
                         "os dois transportes")
            if ts["suspect"] and legacy_down:
                detail = (f"auto — OData suspeito ({ts['failures']} "
                          f"falha(s)); o legado falhou, mas o BCData está "
                          f"servindo (último: {last}). {cal}")
                return self._check(
                    "sys:sgs", "BCB SGS — transporte (OData)", _OK,
                    detail)
            # [v2.2.0.9] G10 — the NON-availability OData failure (400/
            # 403 — the caller-fault class: the fetcher stamps
            # error_at.odata, but a status outside _ODATA_UNAVAILABLE
            # does NOT mark suspect) leaves the gate open with auto
            # paying the failed OData hop on every fetch before the
            # legacy fallback serves. The old verdict read suspect==False
            # + gate_open and answered an unqualified OK ("OData
            # primeiro") while the health book held a recent OData
            # failure the verdict never disclosed. WARN whenever the
            # book shows an OData error NEWER than its last success
            # with the gate open and no suspect mark (the suspect
            # branches above already tell their story): the honest
            # "the last OData request failed; the legacy fallback may
            # be serving" reading — data is flowing, so never a FAIL.
            if ts["gate_open"] and not ts["suspect"] and odata_down:
                return self._check(
                    "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
                    f"auto — a última tentativa OData FALHOU (sem "
                    f"sucesso desde então); o fallback legado pode "
                    f"estar servindo no lugar (último: {last}). {cal}",
                    hint="Sincronizar tudo re-testa as duas rotas — o "
                         "OData segue sendo o caminho pós-migração")
            if ts["suspect"]:
                detail = (f"auto — OData suspeito ({ts['failures']} falha(s), "
                          f"re-sonda em breve); BCData servindo "
                          f"(último: {last}). {cal}")
            elif ts["gate_open"]:
                detail = (f"auto — OData primeiro (último: {last}). {cal}")
            else:
                detail = (f"auto — BCData até {live_br} "
                          f"(último: {last}). {cal}")
            return self._check("sys:sgs", "BCB SGS — transporte (OData)",
                               _OK, detail)
        if ts["mode"] == "odata":
            if ts["gate_open"]:
                # [v2.2.0.7] openai F3 — a pinned transport's health is
                # an OBSERVATION too: the branch used to answer OK purely
                # from the calendar (a recorded odata FAILURE newer than
                # its last success still said "fixado em OData" green —
                # a launch date is not endpoint health).
                odata_down = (err_at.get("odata", 0.0)
                              > ok_at.get("odata", 0.0))
                if odata_down:
                    return self._check(
                        "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
                        f"fixado em OData, mas a última tentativa FALHOU "
                        f"(sem sucesso desde então). {cal}",
                        hint="Sincronizar tudo re-testa o OData fixado")
                return self._check(
                    "sys:sgs", "BCB SGS — transporte (OData)", _OK,
                    f"fixado em OData (último: {last}). {cal}")
            return self._check(
                "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
                f"fixado em OData, mas o serviço só entra no ar em "
                f"{ODATA_LIVE_DATE} — os fetches falham até lá. {cal}",
                hint="remova AGENT_SGS_TRANSPORT=odata (ou use auto)")
        # mode == "legacy"
        if d_sunset > 0:
            return self._check(
                "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
                f"fixado no BCData (último: {last}). {cal}",
                hint="o auto testa o OData sozinho a partir de 15/12 — "
                     "considere AGENT_SGS_TRANSPORT=auto")
        # [v2.2.0.6] openai F5 — after 15/01/2027 the SOAP service is
        # gone, but this transport is the BCData REST facade — it has
        # NO announced sunset (the January deadline belongs to SOAP,
        # which this project never spoke). The old FAIL declared the
        # endpoint dead on the SOAP date — an unsupported conclusion.
        # WARN + the honest reading until BCB announces BCData's own
        # retirement (the ROADMAP owns that future contract).
        return self._check(
            "sys:sgs", "BCB SGS — transporte (OData)", _WARN,
            f"fixado no BCData (último: {last}) — o SOAP legado já "
            f"desligou ({SOAP_SUNSET_DATE}), mas o BCData REST segue "
            f"SEM prazo anunciado. {cal}",
            hint="considere AGENT_SGS_TRANSPORT=auto — o OData é o "
                 "caminho pós-migração")

    # ── group: adapters ─────────────────────────────────────────────────

    def _adapter_checks(self) -> list[dict[str, str]]:
        try:
            from webui.adapters import adapter_keys, adapters_info
            keys = adapter_keys()
            info = adapters_info()
        except Exception as e:
            return [self._check("adapt:erro", "Registry de adapters", _FAIL,
                                f"import falhou ({e})")]
        families = sorted({a["family"] for a in info})
        generic = sum(1 for a in info if a.get("generic"))
        return [
            self._check("adapt:registry", "Registry de adapters", _OK,
                        f"{len(keys)} subtabs em {len(families)} famílias "
                        f"({', '.join(families)})"),
            self._check("adapt:contract", "Contrato de seções", _OK,
                        f"{generic} payloads genéricos validados em "
                        "runtime (webui/adapters/contract.py)"),
        ]

    # ── group: configuração ─────────────────────────────────────────────

    def _config_checks(self, root: Path, src: str) -> list[dict[str, str]]:
        checks: list[dict[str, str]] = []
        lan = os.environ.get("WEBUI_ALLOW_LAN", "") == "1"
        checks.append(self._check(
            "cfg:binding", "Bind de rede",
            _WARN if lan else _OK,
            "LAN liberada (WEBUI_ALLOW_LAN=1)" if lan
            else "somente loopback (127.0.0.1)",
            hint="as rotas do gateway (/task, /chat) rodam sem "
                 "autenticação" if lan else ""))
        no_sync = os.environ.get("WEBUI_NO_SYNC", "") == "1"
        checks.append(self._check(
            "cfg:nosync", "Sync na inicialização",
            _WARN if no_sync else _OK,
            "desativado (--no-sync)" if no_sync
            else "verificação de freshness no startup",
            hint="fontes não são sincronizadas automaticamente"
                 if no_sync else ""))
        checks.append(self._check(
            "cfg:root", "Raiz de dados (memory_db)",
            _OK if root.exists() else _FAIL,
            str(root)))
        # [v1.28.12] WHICH rule resolved the root — a cwd-fallback root
        # is the #1 silent-DB-fork risk (external review proved it: an
        # empty tree gets mkdir'd and the app shows empty pages); it
        # stays visible here instead of passing silently.
        # [v1.28.14] The label now comes from run()'s ONE
        # resolve_data_root() call — the panel can never show a root
        # from one call and a label from another (the wave-2 review's
        # two-implementations-of-one-rule finding).
        checks.append(self._check(
            "cfg:rootsrc", "Origem da raiz de dados",
            _OK if src != "cwd-fallback" else _WARN,
            {"env": "WEBUI_DATA_ROOT (variável de ambiente)",
             "agent-config": "core.config (MEMORY_ROOT / padrão do repo)",
             "cwd-fallback": "diretório atual (fallback)"}[src],
            hint="core.config indisponível — a raiz caiu no fallback do "
                 "cwd. Fixe WEBUI_DATA_ROOT para não arriscar DBs "
                 "forkados/vazios" if src == "cwd-fallback" else ""))
        # [v1.28.14] THE DB SOURCE CONTRACT (SPINOFF.md §9b) — file
        # today, external (PostgreSQL via WEBUI_DB_URL) is the future
        # migration phase; the row makes the contract's state VISIBLE
        # (and the URL never echoes credentials).
        from data_sources._base.catalog import db_source, db_url_masked
        try:
            source, url = db_source()
        except ValueError as e:
            checks.append(self._check(
                "cfg:dbsource", "Fonte de dados (DB)", _FAIL, str(e),
                hint="corrija WEBUI_DB_SOURCE / WEBUI_DB_URL no .env "
                     "ou no ambiente"))
        else:
            if source == "external":
                checks.append(self._check(
                    "cfg:dbsource", "Fonte de dados (DB)", _FAIL,
                    f"external ({db_url_masked(url)}) — a leitura externa "
                    "(PostgreSQL) chega com a fase de migração "
                    "(SPINOFF.md §9b); hoje o WebUI lê os arquivos SQLite "
                    "e o launcher recusa iniciar",
                    hint="use WEBUI_DB_SOURCE=file"))
            else:
                checks.append(self._check(
                    "cfg:dbsource", "Fonte de dados (DB)",
                    _WARN if url else _OK,
                    "arquivos SQLite (WEBUI_DB_SOURCE=file)" + (
                        f" — AVISO: WEBUI_DB_URL ({db_url_masked(url)}) "
                        "definido mas ignorado até a migração" if url else ""),
                    hint="a URL fica guardada para a fase de migração "
                         "(SPINOFF.md §9b)" if url else ""))
        return checks

    # ── entry point ─────────────────────────────────────────────────────

    def run(self) -> dict[str, Any]:
        """Run every check. Cheap (<1s), stateless, side-effect free."""
        t0 = time.perf_counter()
        # [v1.28.14] the ONE resolver call — the root AND its source
        # label from the same call (the private _memory_root copy is
        # gone; a root from one call + a label from another is exactly
        # the two-implementations drift the wave-2 review killed).
        from data_sources._base.catalog import resolve_data_root
        root, src = resolve_data_root()

        groups: list[dict[str, Any]] = [
            {"id": "bancos", "name": "Bancos de Dados",
             "checks": [self._check_db(s, root)
                        for s in _db_inventory()]
             + self._json_store_checks(root)},
            {"id": "dados", "name": "Sincronizações",
             "checks": self._sync_checks()},
            {"id": "sistema", "name": "Sistema",
             "checks": self._system_checks(root)},
            {"id": "adapters", "name": "Adapters",
             "checks": self._adapter_checks()},
            {"id": "configuracao", "name": "Configuração",
             "checks": self._config_checks(root, src)},
        ]

        all_checks = [c for g in groups for c in g["checks"]]
        counts = {s: sum(1 for c in all_checks if c["status"] == s)
                  for s in (_OK, _WARN, _FAIL)}
        worst = max((_WORST[c["status"]] for c in all_checks), default=0)

        return {
            "status": {0: _OK, 1: _WARN, 2: _FAIL}[worst],
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "memory_root": str(root),
            "summary": {"ok": counts[_OK], "warn": counts[_WARN],
                        "fail": counts[_FAIL],
                        "total": len(all_checks)},
            "groups": groups,
        }
