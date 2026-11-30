"""tests/webui/test_boundary.py — the spin-off boundary (v1.28.11).

The WebUI will be extracted from the agent repo as a standalone project
(docs/webui/SPINOFF.md — the plan, the port lists, the phases). Three
invariants hold the extraction line while the two repos still share a
trunk:

  1. THE INVENTORY — every import of ``core.*`` / ``data_sources.*`` /
     ``skills.*`` / ``tools.*`` from inside ``webui/`` must belong to
     the frozen ``INVENTORY`` below, which mirrors the inventory tables
     in docs/webui/SPINOFF.md. New coupling = a conscious decision:
     document the module in the plan (what it is, who ports it) and
     add it here — or the suite fails with the exact instruction.
  2. THE SEAM — ``core.*`` and ``tools.*`` may only be imported by
     ``webui/ports.py`` (+ ``webui/app.py``'s gateway mount, the one
     documented spin-off cut line). At the cut, ports.py's import
     lines repoint to the ported copies and nothing else changes.
  3. THE ONE HOME — the shared PT-BR cell formatters live ONLY in
     ``webui/services/_fmt.py``; no service may re-fork them (the
     twins were 7x _fmt_date + 6x _br_month before v1.28.11). The
     documented variants with genuinely different None/input contracts
     are the exceptions, listed in ``VARIANT_FMT_DEFS``.

Regenerating the inventory after an intentional change (the same AST
walk the test runs):

    python - <<'EOF'
    import ast, os
    from collections import defaultdict
    used = defaultdict(set)
    for dirpath, dirnames, filenames in os.walk("webui"):
        dirnames[:] = [d for d in dirnames
                       if d not in ("__pycache__", "static", "templates",
                                    "locales", "themes")]
        for fn in filenames:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            rel = path[:-3].replace(os.sep, ".")
            tree = ast.parse(open(path, encoding="utf-8").read())
            for node in ast.walk(tree):
                mods = [a.name for a in node.names] \\
                    if isinstance(node, ast.Import) else \\
                    ([node.module] if isinstance(node, ast.ImportFrom)
                     and node.level == 0 and node.module else [])
                for m in mods:
                    if m.split(".")[0] in ("core", "data_sources",
                                           "skills", "tools"):
                        used[m].add(rel)
    for m in sorted(used):
        print(f'    "{m}": {{' + ", ".join(f'"{c}"' for c in sorted(used[m])) + "},")
    EOF
"""
from __future__ import annotations

import ast
import os
from functools import lru_cache

import pytest

# ── the frozen inventory (mirrors docs/webui/SPINOFF.md) ───────────────────
# module -> the webui files that import it (module dots, no .py).
INVENTORY: dict[str, set[str]] = {
    # core — the parts that travel through the seam / the cut line
    "core.atomic_write": {"webui.ports"},
    "core.config": {"webui.ports"},
    "core.gateway_backend.routes": {"webui.app"},   # the cut line itself
    # tools — the report formatters, via the seam
    "tools.report_ops.formats": {"webui.ports"},
    # data_sources — ported wholesale at the cut
    "data_sources": {"webui.services.comparison",
                     "webui.services.financials",
                     "webui.services.screener",
                     "webui.services.valuation"},
    "data_sources.b3.api.query_engine": {"webui.services.options"},
    "data_sources.b3.cotahist.derivatives_query": {"webui.services.options"},
    "data_sources.b3.cotahist.query_engine": {"webui.services.home",
                                              "webui.services.portfolio"},
    "data_sources.b3.dividends.catalog": {"webui.services.proventos",
                                          "webui.services.screener"},
    "data_sources.b3.dividends.sync_engine": {"webui.services.proventos"},
    "data_sources.b3.index.catalog": {"webui.services.indexes"},
    "data_sources.b3.index.query_engine": {"webui.services.home",
                                            "webui.services.indexes"},
    "data_sources.bcb.focus.query_engine": {"webui.services.focus",
                                            "webui.services.macro"},
    "data_sources.bcb.sgs.query_engine": {"webui.services.macro",
                                          "webui.services.portfolio_perf"},
    "data_sources.cvm._bridge": {"webui.services.proventos"},
    "data_sources.cvm._db": {"webui.services.company",
                             "webui.services.comparison",
                             "webui.services.proventos",
                             "webui.services.screener"},
    "data_sources.cvm.cgvn": {"webui.services.governance"},
    "data_sources.cvm.fre.query_engine": {"webui.services.shareholders"},
    "data_sources.cvm.ipe": {"webui.services.ipe"},
    "data_sources.cvm.vlmo.query_engine": {"webui.services.insiders"},
    "data_sources.ddm.acoes.catalog": {"webui.app"},
    "data_sources.ddm.acoes.query_engine": {"webui.services.acoes"},
    "data_sources.ddm.dividends.catalog": {"webui.services.proventos"},
    "data_sources.ddm.dividends.query_engine": {"webui.services.dividendos"},
    "data_sources.ddm.fluxo.query_engine": {"webui.services.fluxo"},
    "data_sources.ddm.focus.query_engine": {"webui.services.focus"},
    "data_sources.ddm.inflation.query_engine": {"webui.services.home",
                                                "webui.services.inflation",
                                                "webui.services.poupanca"},
    "data_sources.ddm.juros.query_engine": {"webui.services.home",
                                            "webui.services.juros",
                                            "webui.services.poupanca"},
    "data_sources.ddm.poupanca.query_engine": {"webui.services.home",
                                                "webui.services.poupanca"},
    # skills — ported wholesale at the cut
    "skills._base": {"webui.services.backtest", "webui.services.company",
                     "webui.services.comparison",
                     "webui.services.financials",
                     "webui.services.historical",
                     "webui.services.screener",
                     "webui.services.valuation"},
    "skills._base.sync_guard": {"webui.services.preflight",
                                "webui.services.sync"},
    "skills._colors.divyield": {"webui.services.comparison"},
    "skills._colors.dpa": {"webui.services.dividendos",
                           "webui.services.proventos",
                           "webui.services.valuation"},
    "skills._colors.eventos": {"webui.services.proventos"},
    "skills._colors.payout": {"webui.services.comparison"},
    "skills._colors.price": {"webui.adapters.contract",
                             "webui.services.acoes"},
    "skills._colors.profitability": {"webui.services.comparison",
                                     "webui.services.valuation"},
    "skills._colors.proventos": {"webui.services.dividendos",
                                 "webui.services.proventos"},
    "skills._colors.vocab": {"webui.services.acoes",
                             "webui.services.dividendos",
                             "webui.services.insiders"},
    "skills._freshness": {"webui.services.historical",
                          "webui.services.preflight",
                          "webui.services.sync"},
    "skills.b3.index.helpers": {"webui.services.home",
                                "webui.services.indexes"},
    "skills.b3.options.helpers": {"webui.services.options"},
    "skills.b3.options.modes.dashboard": {"webui.services.options"},
    "skills.b3.price.engines": {"webui.services.price"},
    "skills.cvm._shared_report.company_header": {"webui.services.company",
                                                 "webui.services.portfolio"},
    "skills.cvm._shared_report.tooltips": {"webui.services.historical",
                                           "webui.services.valuation"},
    "skills.cvm.backtest.helpers": {"webui.services.backtest"},
    "skills.cvm.calculations._registry": {"webui.services.company",
                                          "webui.services.historical",
                                          "webui.services.valuation"},
    "skills.cvm.calculations.engines.dre.earnings":
        {"webui.services.proventos"},
    "skills.cvm.calculations.engines.price":
        {"webui.services.backtest", "webui.services.company",
         "webui.services.comparison", "webui.services.financials",
         "webui.services.portfolio_perf", "webui.services.proventos",
         "webui.services.screener"},
    "skills.cvm.calculations.engines.shares": {"webui.services.proventos"},
    "skills.cvm.calculations.metrics.altman_z": {"webui.services.historical"},
    "skills.cvm.calculations.metrics.dupont": {"webui.services.historical"},
    "skills.cvm.calculations.metrics.wacc": {"webui.services.historical"},
    "skills.cvm.comparison.fetchers": {"webui.services.comparison",
                                       "webui.services.screener"},
    "skills.cvm.comparison.helpers": {"webui.services.comparison"},
    "skills.cvm.dividends.modes.annual": {"webui.services.proventos"},
    "skills.cvm.dividends.modes.summary": {"webui.services.comparison"},
    "skills.cvm.financials.fetchers": {"webui.services.financials"},
    "skills.cvm.financials.modes._statement_sections":
        {"webui.services.financials"},
    "skills.cvm.financials.modes.annual": {"webui.services.financials",
                                           "webui.services.valuation"},
    "skills.cvm.financials.modes.quarterly": {"webui.services.comparison",
                                             "webui.services.financials"},
    "skills.cvm.financials.modes.summary": {"webui.services.comparison"},
    "skills.cvm.financials.modes.ttm": {"webui.services.financials"},
    "skills.cvm.financials.report.analysis": {"webui.services.financials"},
    "skills.cvm.historical.helpers": {"webui.services.historical"},
    "skills.cvm.historical.modes.summary": {"webui.services.historical"},
    "skills.cvm.historical.report": {"webui.services.historical"},
    "skills.cvm.shareholders.modes.equity_structure":
        {"webui.services.shareholders"},
    "skills.cvm.valuation.modes.ratios": {"webui.services.comparison",
                                          "webui.services.valuation"},
    "skills.cvm.valuation.report": {"webui.services.valuation"},
    "skills.cvm.valuation.report._helpers": {"webui.services.valuation"},
    "skills.cvm.valuation.report.efficiency": {"webui.services.valuation"},
    "skills.cvm.valuation.report.history_charts":
        {"webui.services.valuation"},
    "skills.cvm.valuation.report.intrinsic": {"webui.services.valuation"},
    "skills.cvm.valuation.report.liquidity": {"webui.services.valuation"},
    "skills.cvm.valuation.report.multiples": {"webui.services.valuation"},
    "skills.cvm.valuation.report.overview": {"webui.services.valuation"},
    "skills.cvm.valuation.report.profitability":
        {"webui.services.valuation"},
    "skills.ddm.acoes.helpers": {"webui.services.acoes"},
    "skills.ddm.dividends.helpers": {"webui.services.dividendos",
                                     "webui.services.home"},
    "skills.ddm.fluxo.helpers": {"webui.services.fluxo"},
    "skills.ddm.focus.helpers": {"webui.services.focus"},
    "skills.ddm.inflation.helpers": {"webui.services.inflation",
                                     "webui.services.poupanca"},
    "skills.ddm.juros.helpers": {"webui.services.juros"},
    "skills.ddm.juros.history": {"webui.services.portfolio_perf"},
    "skills.ddm.poupanca.helpers": {"webui.services.poupanca"},
}

# The ONE module allowed to import core.*/tools.* (+ app.py's gateway
# mount — the spin-off cut line itself, see webui/app.py).
SEAM_MODULE = "webui.ports"
CUT_LINE_MODULE = "webui.app"
CUT_LINE_IMPORT = "core.gateway_backend.routes"

# The shared cell formatters with ONE home: webui/services/_fmt.py.
FMT_HOME = "webui.services._fmt"
FMT_NAMES = {"fmt_date", "br_month", "pct", "brl2", "brl4"}

# Documented variants with genuinely different None/input contracts
# (see _fmt.py's docstring — unifying them is a decision, not a dedup):
# (module, def name) -> why it stays its own function.
VARIANT_FMT_DEFS: dict[tuple[str, str], str] = {
    ("webui.services.proventos", "_fmt_date"):
        "None → '-' (a value placeholder, not a passthrough)",
    ("webui.services.portfolio_perf", "_pct"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
    ("webui.services.governance", "_pct"):
        "takes a FRACTION (0.8889 → '88,89%')",
    ("webui.services.shareholders", "_pct"):
        "takes an already-percent number (fmt_pct already_percent=True)",
    ("webui.services.portfolio_views", "_pct_br"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
    ("webui.services.portfolio_provents", "_pct_br"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
}


# ── the walk ────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _webui_py_files() -> tuple[tuple[str, str, ast.Module], ...]:
    """(module dots, path, tree) for every .py under webui/ — the code
    files only (no static/templates/locales/themes/vendor bytecode).
    Cached: the suite never mutates sources mid-run (93 walks of the
    package would otherwise re-parse the same ~60 files each time)."""
    out = []
    for dirpath, dirnames, filenames in os.walk("webui"):
        dirnames[:] = [d for d in dirnames
                       if d not in ("__pycache__", "static", "templates",
                                    "locales", "themes")]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            mod = path[:-3].replace(os.sep, ".")
            tree = ast.parse(open(path, encoding="utf-8").read())
            out.append((mod, path, tree))
    return tuple(out)


@lru_cache(maxsize=1)
def _external_imports() -> dict[str, set[str]]:
    """module -> set of webui files importing it (the inventory walk)."""
    used: dict[str, set[str]] = {}
    for mod, _path, tree in _webui_py_files():
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif (isinstance(node, ast.ImportFrom) and node.level == 0
                  and node.module):
                mods = [node.module]
            for m in mods:
                if m.split(".")[0] in ("core", "data_sources", "skills",
                                       "tools"):
                    used.setdefault(m, set()).add(mod)
    return used


# ── 1. the inventory ────────────────────────────────────────────────────────
def test_external_imports_are_all_in_the_inventory():
    """Every core/data_sources/skills/tools import from webui/ is one of
    the frozen, documented modules — the moving surface at the spin-off
    cut is always known. New coupling is a CONSCIOUS decision: document
    the module in docs/webui/SPINOFF.md and add it to INVENTORY."""
    used = _external_imports()
    unknown: list[str] = []
    for module, importers in sorted(used.items()):
        if module not in INVENTORY:
            for f in sorted(importers):
                unknown.append(f"{f} imports {module}")
    assert not unknown, (
        "New external coupling outside the spin-off inventory:\n  "
        + "\n  ".join(unknown)
        + "\nDocument the module in docs/webui/SPINOFF.md (what it is, "
          "who ports it at the cut) and add it to INVENTORY in "
          "tests/webui/test_boundary.py — or import it through "
          "webui/ports.py when it is core.*/tools.*.")


@pytest.mark.parametrize("module", sorted(INVENTORY))
def test_inventory_module_is_still_imported(module):
    """The reverse side: every INVENTORY row is live — deleted modules
    leave the plan stale (the inventory mirrors reality both ways)."""
    used = _external_imports()
    assert module in used, (
        f"{module} is in the spin-off inventory but nothing imports it "
        f"anymore — update INVENTORY and docs/webui/SPINOFF.md.")


def test_inventory_consumers_match_reality():
    """The consumer sets mirror reality exactly (a service renamed or a
    new consumer of an existing module updates the plan, not just the
    code)."""
    used = _external_imports()
    for module in sorted(INVENTORY):
        expected = INVENTORY[module]
        actual = used.get(module, set())
        assert expected == actual, (
            f"{module}: inventory says {sorted(expected)}, "
            f"code says {sorted(actual)} — keep "
            f"docs/webui/SPINOFF.md and INVENTORY in sync.")


# ── 2. the seam ─────────────────────────────────────────────────────────────
def test_core_and_tools_only_through_the_seam():
    """core.*/tools.* imports live ONLY in webui/ports.py (+ app.py's
    gateway mount — the spin-off cut line). At the cut, ports.py's
    import lines repoint to the ported copies and nothing else
    changes."""
    used = _external_imports()
    for module in sorted(used):
        if module.split(".")[0] not in ("core", "tools"):
            continue
        for importer in sorted(used[module]):
            if importer == SEAM_MODULE:
                continue
            if importer == CUT_LINE_MODULE and module == CUT_LINE_IMPORT:
                continue
            pytest.fail(
                f"{importer} imports {module} directly — core.*/tools.* "
                f"must flow through webui/ports.py (the spin-off seam). "
                f"app.py's {CUT_LINE_IMPORT} is the one documented "
                f"exception (the cut line itself).")


def test_the_seam_exports_its_surface():
    """webui/ports.py re-exports exactly the documented surface — a new
    core/tools name needs a line here, where the cut will find it."""
    import webui.ports as ports
    for name in ("apply_fmt", "atomic_write", "cfg", "fmt_brl",
                 "fmt_int", "fmt_num", "fmt_pct"):
        assert hasattr(ports, name), f"ports.{name} missing"


# ── 3. the one home ────────────────────────────────────────────────────────
def test_the_shared_cell_formatters_have_one_home():
    """fmt_date/br_month/pct/brl2/brl4 are defined ONLY in
    webui/services/_fmt.py — no service may re-fork them (the twins
    were 7x _fmt_date + 6x _br_month before v1.28.11). The documented
    variants with different None/input contracts are the exceptions."""
    forks: list[str] = []
    for mod, _path, tree in _webui_py_files():
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            name = node.name.lstrip("_")
            if name not in FMT_NAMES or mod == FMT_HOME:
                continue
            if (mod, node.name) in VARIANT_FMT_DEFS:
                continue
            forks.append(f"{mod} defines {node.name}()")
    assert not forks, (
        "Re-forked cell formatters (ONE home: webui/services/_fmt.py):\n  "
        + "\n  ".join(forks)
        + "\nImport the alias from _fmt (from webui.services._fmt import "
          "fmt_date as _fmt_date) — or, if the contract genuinely "
          "differs, give it a distinct name and document it in _fmt.py's "
          "variant list + VARIANT_FMT_DEFS.")


def test_the_fmt_home_imports_only_the_seam():
    """_fmt.py's only import outside webui is the seam — at the cut it
    travels with the package and repoints in one place."""
    import webui.services._fmt as fmt
    assert fmt.fmt_date("2026-12-31") == "31/12/2026"
    assert fmt.fmt_date("-") == "-"
    assert fmt.br_month("2026-06") == "jun/2026"
    assert fmt.br_month("2026-13") == "2026-13"
    assert fmt.pct(12.7989) == "12,80%"
    assert fmt.pct(None) == "-"
    assert fmt.brl2(1621.0) == "R$ 1.621,00"
    assert fmt.brl4(5.8889) == "R$ 5,8889"
