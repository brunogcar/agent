#!/usr/bin/env python3
"""scripts/spinoff_closure_audit.py — [v2.2.2.2] Phase 0.5's instrument.

SPINOFF.md §6 Phase 0.5 (the closure audit): "Freeze the COMPLETE
import closure of the moving trees — their own core.*/tools.* imports
(§4.7's table), the launcher, the tests, optional imports, CLI entry
points… and DECIDE the compatibility packages." This script is the
measured half of that freeze; the DECISIONS live in SPINOFF.md §13
(the doc and this script mirror each other — same rule as the boundary
inventory: the frozen manifest is the gate, the script only prints).

What it walks (read-only, zero behavior change):
  - webui/ + skills/ + data_sources/   — the trees that move wholesale
  - webui.py                           — the launcher (becomes run.py)
  - the §4.7 compat chain               — core.br_validator, core.tracer,
                                          core.config, core.db_wal,
                                          tools.report_ops.formats

What it emits:
  1. THE MANIFEST (JSON): per module — the internal edges (inside the
     moving set), the agent-only edges (core.*/tools.* — the compat
     packages §4.7 must answer), the third-party imports
     (requirements-webui.txt's source of truth), and the dynamic string
     imports (the surface the static walk can still miss — flagged,
     not trusted).
  2. THE SUMMARY (stderr): the counts per tree, the third-party set,
     the agent-only set — the numbers §13 freezes.

Run:  python scripts/spinoff_closure_audit.py [--json PATH]
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# the moving set (package roots, wholesale)
MOVING_TREES = ("webui", "skills", "data_sources")
# the launcher (outside webui/ — the boundary test never saw it; §4.1)
LAUNCHER = ROOT / "webui.py"
# the §4.7 compat chain — the agent-root modules the moving trees still
# touch (each needs a compat-package DECISION at Phase 0.5, recorded in
# SPINOFF.md §4.7's table + §13's manifest)
COMPAT_CHAIN = (
    "core/br_validator.py",
    "core/tracer.py",
    "core/config.py",
    "core/db_wal.py",
    "tools/report_ops/formats.py",
)

# "registry" is the repo-root tool-registry module (the skills/
# data_sources dispatchers import it — an agent-repo edge, NOT a
# third-party dep; the first manifest wrongly classified it)
AGENT_ROOTS = ("core", "tools", "workflows", "benchmark", "registry")


def _modules_in(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.rglob("*.py"))


def _modname(py: Path) -> str:
    rel = py.relative_to(ROOT)
    # root-level files (webui.py the launcher, registry.py the tool
    # registry…) keep their dotted FILE name so they never collide with
    # a package of the same name (the launcher vs webui/ — the audit's
    # first run silently skipped the launcher on exactly that collision)
    if len(rel.parts) == 1:
        return rel.parts[0]
    if rel.name == "__init__.py":
        return ".".join(rel.parts[:-1])
    return ".".join(rel.parts[:-1] + (rel.stem,))


def _walk_file(py: Path) -> dict:
    """One module's import surface: internal / agent-only / third-party
    / dynamic-string (flagged — the static walk's known blind spot,
    SPINOFF.md §10.9)."""
    out: dict[str, list[str]] = {
        "internal": [], "agent": [], "third_party": [], "dynamic": [],
    }
    try:
        tree = ast.parse(py.read_text(encoding="utf-8"))
    except SyntaxError as e:
        out["parse_error"] = [str(e)]
        return out
    for node in ast.walk(tree):
        mods: list[str] = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods = [node.module]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            v = node.value.strip()
            # plausible module paths only: no spaces/newlines, bounded
            # length (docstrings that merely START with "webui." — the
            # launcher's own header being the live example — are noise)
            if (v.startswith(("data_sources.", "skills.", "webui.",
                              "core.", "tools."))
                    and " " not in v and "\n" not in v and len(v) < 60):
                out["dynamic"].append(v)
            continue
        else:
            continue
        for m in mods:
            top = m.split(".")[0]
            if top in MOVING_TREES:
                out["internal"].append(m)
            elif top in AGENT_ROOTS:
                out["agent"].append(m)
            elif top in sys.stdlib_module_names:
                continue
            else:
                out["third_party"].append(m)
    for k in out:
        out[k] = sorted(set(out[k]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", metavar="PATH", help="write the manifest here")
    args = ap.parse_args()

    manifest: dict[str, dict] = {}
    targets: list[Path] = []
    for tree in MOVING_TREES:
        targets.extend(_modules_in(ROOT / tree))
    targets.append(LAUNCHER)
    for rel in COMPAT_CHAIN:
        p = ROOT / rel
        if p.exists():
            targets.append(p)

    for py in targets:
        name = _modname(py)
        if name in manifest:
            continue
        manifest[name] = _walk_file(py)

    # the summary numbers (stderr — the frozen report §13 cites)
    def _count(key: str) -> int:
        return sum(len(v.get(key, [])) for v in manifest.values())

    agent_edges: dict[str, list[str]] = {}
    third_party: set[str] = set()
    dynamic_strings: set[str] = set()
    for name, surf in manifest.items():
        for m in surf.get("agent", []):
            agent_edges.setdefault(m, []).append(name)
        third_party.update(surf.get("third_party", []))
        dynamic_strings.update(surf.get("dynamic", []))

    err = sys.stderr
    print(f"[spinoff-audit] modules walked: {len(manifest)}", file=err)
    print(f"[spinoff-audit] internal edges: {_count('internal')}", file=err)
    print(f"[spinoff-audit] agent-only edges: {_count('agent')} "
          f"({len(agent_edges)} distinct modules)", file=err)
    for m in sorted(agent_edges):
        print(f"    core/tools edge: {m}  <- {len(agent_edges[m])} module(s)",
              file=err)
    print(f"[spinoff-audit] third-party set: "
          f"{sorted(third_party)}", file=err)
    print(f"[spinoff-audit] dynamic string constants (flagged, not "
          f"trusted): {sorted(dynamic_strings)}", file=err)
    print(f"[spinoff-audit] parse errors: "
          f"{sum(1 for v in manifest.values() if v.get('parse_error'))}",
          file=err)

    blob = {
        "version": "v2.2.2.2",
        "moving_trees": list(MOVING_TREES),
        "compat_chain": list(COMPAT_CHAIN),
        "modules": manifest,
        "summary": {
            "modules": len(manifest),
            "agent_only_modules": sorted(agent_edges),
            "third_party": sorted(third_party),
            "dynamic_flagged": sorted(dynamic_strings),
        },
    }
    if args.json:
        Path(args.json).write_text(
            json.dumps(blob, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(f"[spinoff-audit] manifest -> {args.json}", file=err)
    else:
        print(json.dumps(blob["summary"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
