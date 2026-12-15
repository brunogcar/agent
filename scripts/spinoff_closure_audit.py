#!/usr/bin/env python3
"""scripts/spinoff_closure_audit.py — [v2.2.2.3] Phase 0.5's instrument,
THE RECURSIVE CLOSURE (openai F1+F2 on v2.2.2.2's audit: the old walk
enumerated the moving trees ONCE and recorded their imports — it never
followed the imports, so a chain like core.config → core.config_backend.*
→ its own deps was invisible; relative imports (`from . import x`) were
skipped ENTIRELY; and dynamic imports were "detected" by flagging any
string constant with a known prefix, whether or not it ever reached an
import call — while a COMPUTED `importlib.import_module("core." + x)`
escaped unnoticed).

SPINOFF.md §6 Phase 0.5 (the closure audit): "Freeze the COMPLETE
import closure of the moving trees — their own core.*/tools.* imports
(§4.7's table), the launcher, the tests, optional imports, CLI entry
points… and DECIDE the compatibility packages." This script is the
measured half of that freeze; the DECISIONS live in SPINOFF.md §13/§14
(the doc and this script mirror each other — same rule as the boundary
inventory: the frozen manifest is the gate, the script only prints).

What it walks (read-only, zero behavior change):
  - webui/ + skills/ + data_sources/   — the trees that move wholesale
  - webui.py                           — the launcher (becomes run.py)
  - the §4.7 compat chain               — core.br_validator, core.tracer,
                                          core.config, core.db_wal,
                                          tools.report_ops.formats
  - …and NOW, recursively, EVERY module those files import inside the
    repo (moving or agent-root): relative imports resolve against the
    importing module's package, `from X import y` also enqueues y when
    it is a SUBMODULE, and every discovered agent-root module gets its
    own imports walked — the closure is closed (visited-set, cycles
    safe; the v2.2.2.2 walk stopped at depth one).

Dynamic imports (openai F2) are detected at the CALL SITE now:
  - `__import__`, `importlib.import_module` (plus every alias/assignment
    form) recognized as import calls;
  - a LITERAL string argument resolves like a real import (edge +
    enqueue);
  - a COMPUTED argument (f-string, concatenation, variable…) is
    recorded in `computed_dynamic_imports` and NEVER trusted as safe;
  - the old prefix-matching string scan survives as an ADVISORY bucket
    (`dynamic_flagged`) — flagged, not counted, not closure.

What it emits:
  1. THE MANIFEST (JSON): per walked module — the internal edges
     (inside the moving set), the agent-root edges, the third-party
     imports, the dynamic call sites (literal + computed), the
     advisory strings and the unresolved imports; plus the closure
     summary (the numbers §14 freezes).
  2. THE SUMMARY (stderr): closure size, moving→agent edges (§4.7's
     table), the agent-root set in the closure, the third-party set,
     the computed/unresolved/advisory lists.

Run:  python scripts/spinoff_closure_audit.py [--json PATH]
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# the moving set (package roots, wholesale)
MOVING_TREES = ("webui", "skills", "data_sources")
# the launcher (outside webui/ — the boundary test never saw it; §4.1)
LAUNCHER = ROOT / "webui.py"
# the §4.7 compat chain — the agent-root modules the moving trees still
# touch (each needs a compat-package DECISION at Phase 0.5, recorded in
# SPINOFF.md §4.7's table + the manifest)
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

# directories that never carry importable repo code (walked neither as
# targets nor as resolved modules — scratch, caches, vendored junk)
_SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", ".pytest_cache",
              "node_modules", "build", "dist", "logs", "memory_db",
              "workspace"}


def _modules_in(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    out: list[Path] = []
    for p in sorted(path.rglob("*.py")):
        if _SKIP_DIRS.intersection(p.parts):
            continue
        out.append(p)
    return out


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


# ── the module index: every repo .py file, by importable dotted name ────────
# (resolve `core.config` → core/config.py, `webui` → webui/__init__.py,
# `registry` → registry.py at the root; the index only ANSWERS — a
# module enters the closure solely when something the closure walks
# imports it.)
def _build_index() -> dict[str, Path]:
    idx: dict[str, Path] = {}
    for p in ROOT.rglob("*.py"):
        if _SKIP_DIRS.intersection(p.parts):
            continue
        idx[_modname(p)] = p
    return idx


_MODULE_INDEX: dict[str, Path] = _build_index()


def _resolve(name: str) -> Path | None:
    """Importable dotted name → repo file (package beats module at the
    same path — regular-package semantics; root files keep their
    dotted name with the .py suffix so `registry` resolves through the
    explicit root-file probe below)."""
    if not name:
        return None
    if name in _MODULE_INDEX:               # exact (packages + files)
        return _MODULE_INDEX[name]
    if not name.endswith(".py"):             # a root-level module file
        root_file = _MODULE_INDEX.get(name + ".py")
        if root_file is not None:
            return root_file
    return None


def _classify(name: str) -> str:
    """The import's home: 'moving' | 'agent' | 'stdlib' | 'third_party'
    (an in-repo module classified by the top of its PATH — webui.py the
    launcher and registry.py the registry sit at the agent root)."""
    top = name.split(".")[0]
    if top in MOVING_TREES:
        return "moving"
    if top in sys.stdlib_module_names and _resolve(name) is None:
        return "stdlib"
    if _resolve(name) is not None:
        return "agent"
    if top in sys.stdlib_module_names:
        return "stdlib"
    return "third_party"


# ── the dynamic-import call-site detector (openai F2) ───────────────────────
class _ImportCallables:
    """Tracks every name that can call an import at runtime:
    `importlib` (→ importlib.import_module), `from importlib import
    import_module [as im]`, and plain assignments aliasing either form.
    """

    def __init__(self) -> None:
        self.names: dict[str, str] = {}   # local name → canonical call form

    def feed_import(self, node: ast.Import) -> None:
        for a in node.names:
            if a.name == "importlib":
                self.names[a.asname or "importlib"] = "importlib.import_module"

    def feed_import_from(self, node: ast.ImportFrom) -> None:
        if (node.module or "") == "importlib" and node.level == 0:
            for a in node.names:
                if a.name == "import_module":
                    self.names[a.asname or a.name] = "import_module"

    def feed_assign(self, node: ast.Assign) -> None:
        for tgt in node.targets:
            if (isinstance(tgt, ast.Name) and isinstance(node.value, ast.Name)
                    and node.value.id in self.names):
                self.names[tgt.id] = self.names[node.value.id]

    def is_import_call(self, func: ast.expr) -> bool:
        if isinstance(func, ast.Name):
            return func.id == "__import__" or func.id in self.names
        if (isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "importlib"
                and func.attr == "import_module"):
            return True
        return False


def _walk_file(py: Path, modname: str) -> dict:
    """One module's import surface: internal / agent / third-party /
    dynamic call sites (literal-resolved + computed-unresolved) /
    advisory strings / unresolved imports."""
    out: dict[str, list] = {
        "internal": [], "agent": [], "third_party": [],
        "literal_dyn": [], "computed_dyn": [], "dynamic": [],
        "unresolved": [],
    }
    try:
        # utf-8-sig: a BOM header is legal Python source (the tokenizer
        # strips it) — the v2.2.2.2 walk never met the seven BOM'd
        # agent-root files because it never followed imports
        tree = ast.parse(py.read_text(encoding="utf-8-sig"))
    except SyntaxError as e:
        out["parse_error"] = [str(e)]
        return out
    except (OSError, UnicodeDecodeError) as e:
        out["parse_error"] = [str(e)]
        return out

    # a module a/b/c.py lives in package a.b; a/b/__init__.py IS a.b
    parts = modname.split(".")
    package = parts if py.name == "__init__.py" else parts[:-1]

    calls = _ImportCallables()
    literal_targets: set[str] = set()

    def _record(name: str, *, edge: bool = True) -> str | None:
        """Classify one imported dotted name; returns the repo file's
        module name when it should be enqueued into the closure."""
        home = _classify(name)
        if home == "moving":
            if edge:
                out["internal"].append(name)
            return name
        if home == "agent":
            if edge:
                out["agent"].append(name)
            return name
        if home == "third_party":
            out["third_party"].append(name)
        elif (edge and name.split(".")[0]
                not in sys.stdlib_module_names):
            # a moving/agent-root dotted name that resolves to NOTHING
            # inside the repo and is not stdlib — a broken/phantom edge
            # (typo, dead import, generated module): recorded, never
            # silently safe
            out["unresolved"].append(name)
        return None

    def _import_call_arg(node: ast.Call) -> None:
        if not node.args:
            return
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            v = arg.value.strip()
            literal_targets.add(v)
            tgt = _record(v, edge=True)
            if tgt is not None:
                out["literal_dyn"].append(v)
            return
        # computed (f-string / concat / variable / call…) — NEVER trusted
        try:
            expr = ast.unparse(arg)
        except Exception:
            expr = "<unparseable>"
        out["computed_dyn"].append(f"{modname}: {expr}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            calls.feed_import(node)
            for a in node.names:
                _record(a.name)
        elif isinstance(node, ast.ImportFrom):
            calls.feed_import_from(node)
            if node.level == 0:
                base = node.module or ""
            else:
                # relative: strip (level-1) components off the package
                cut = node.level - 1
                base_parts = package[:len(package) - cut] if cut else package
                if node.module:
                    base = ".".join(base_parts + node.module.split("."))
                else:
                    # `from . import a, b` — each NAME is the module
                    for a in node.names:
                        _record(".".join(base_parts + [a.name]))
                    continue
            if base:
                _record(base)
                # `from X import a, b` — a/b may be SUBMODULES of X
                if (node.level == 0
                        and _resolve(base) is not None
                        and (ROOT / Path(*base.split("."))
                             / "__init__.py").exists()):
                    for a in node.names:
                        sub = f"{base}.{a.name}"
                        if _resolve(sub) is not None and sub != base:
                            _record(sub)
        elif isinstance(node, ast.Assign):
            calls.feed_assign(node)
        elif isinstance(node, ast.Call) and calls.is_import_call(node.func):
            _import_call_arg(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # the ADVISORY scan survives (flagged, not trusted, not
            # closure): plausible module-path strings that a plugin
            # loader might reach through a helper the call-site
            # detector cannot see
            v = node.value.strip()
            if (v.startswith(("data_sources.", "skills.", "webui.",
                              "core.", "tools."))
                    and " " not in v and "\n" not in v and len(v) < 60):
                out["dynamic"].append(v)
            continue

    for k in out:
        if k == "parse_error":
            continue
        out[k] = sorted(set(out[k]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", metavar="PATH", help="write the manifest here")
    args = ap.parse_args()

    manifest: dict[str, dict] = {}
    queue: list[Path] = []
    for tree in MOVING_TREES:
        queue.extend(_modules_in(ROOT / tree))
    queue.append(LAUNCHER)
    for rel in COMPAT_CHAIN:
        p = ROOT / rel
        if p.exists():
            queue.append(p)

    # THE RECURSIVE CLOSURE (openai F1): every repo module the walked
    # files import — moving or agent-root — joins the walk; the visited
    # set keeps it finite and cycle-safe.
    while queue:
        py = queue.pop()
        name = _modname(py)
        if name in manifest:
            continue
        manifest[name] = _walk_file(py, name)
        for m in (manifest[name].get("internal", [])
                  + manifest[name].get("agent", [])):
            nxt = _resolve(m)
            if nxt is not None and _modname(nxt) not in manifest:
                queue.append(nxt)

    moving = {n for n in manifest
              if n.split(".")[0] in MOVING_TREES or n == "webui.py"}
    agent = set(manifest) - moving

    # the §4.7 compat chain's OWN surface (the chain's members are
    # agent-root, so their deps left the moving view — but the compat
    # DECISION needs exactly these: what a shimmed core.config drags
    # in, agent-root AND third-party)
    compat_names = [_modname(ROOT / rel) for rel in COMPAT_CHAIN
                     if (ROOT / rel).exists()]
    compat_agent = sorted({m for n in compat_names if n in manifest
                           for m in manifest[n].get("agent", [])})
    compat_third = sorted({m for n in compat_names if n in manifest
                           for m in manifest[n].get("third_party", [])})

    # the summary numbers (stderr — the frozen report §14 cites).
    # The MOVING view owns §4.7's decisions (what the moving trees
    # THEMSELVES import — the compat surface to DECIDE); the closure
    # view owns the honest transitive size (the agent-root continent
    # the compat chain would pull in if it stays).
    def _mcount(key: str) -> int:
        return sum(len(v.get(key, [])) for n, v in manifest.items()
                   if n in moving)

    # §4.7's table: the edges the MOVING set aims at agent-root modules
    agent_edges: dict[str, list[str]] = {}
    third_party: set[str] = set()
    dynamic_strings: set[str] = set()
    computed_calls: list[str] = []
    unresolved: set[str] = set()
    for name, surf in manifest.items():
        if name not in moving:
            continue
        for m in surf.get("agent", []):
            agent_edges.setdefault(m, []).append(name)
        third_party.update(surf.get("third_party", []))
        dynamic_strings.update(surf.get("dynamic", []))
        computed_calls.extend(surf.get("computed_dyn", []))
        unresolved.update(surf.get("unresolved", []))
    # the advisory strings that ARE literal import-call targets are
    # already counted as real edges — only the UNREACHED remain advisory
    literal_hits = {v for n, s in manifest.items() if n in moving
                     for v in s.get("literal_dyn", [])}
    dynamic_strings -= literal_hits

    err = sys.stderr
    print(f"[spinoff-audit] closure modules walked: {len(manifest)} "
          f"({len(moving)} moving · {len(agent)} agent-root, transitive)",
          file=err)
    print(f"[spinoff-audit] internal edges (moving→moving): "
          f"{_mcount('internal')}", file=err)
    print(f"[spinoff-audit] agent-only edges (moving→agent, §4.7's "
          f"table): {_mcount('agent')} "
          f"({len(agent_edges)} distinct modules)", file=err)
    for m in sorted(agent_edges):
        print(f"    core/tools edge: {m}  <- {len(agent_edges[m])} "
              f"module(s)", file=err)
    # the SPINOFF RUNTIME set (requirements-webui.txt's source of
    # truth): the moving trees' own imports ∪ the compat chain's —
    # the compat packages ship WITH the spin-off, so their deps ride
    # the requirements too
    spinoff_third = sorted(set(third_party) | set(compat_third))
    print(f"[spinoff-audit] third-party set (moving): "
          f"{sorted(third_party)}", file=err)
    print(f"[spinoff-audit] compat-chain OWN deps — agent-root: "
          f"{compat_agent}", file=err)
    print(f"[spinoff-audit] compat-chain OWN deps — third-party: "
          f"{compat_third}", file=err)
    print(f"[spinoff-audit] third-party set (SPINOFF RUNTIME — moving "
          f"∪ compat): {spinoff_third}", file=err)
    print(f"[spinoff-audit] dynamic import CALLS — literal-resolved "
          f"(counted): {sorted(literal_hits)}", file=err)
    print(f"[spinoff-audit] dynamic import CALLS — computed/UNRESOLVED "
          f"(never trusted): {computed_calls}", file=err)
    print(f"[spinoff-audit] dynamic string constants (advisory, not "
          f"trusted): {sorted(dynamic_strings)}", file=err)
    print(f"[spinoff-audit] unresolved imports: {sorted(unresolved)}",
          file=err)
    print(f"[spinoff-audit] parse errors: "
          f"{sum(1 for v in manifest.values() if v.get('parse_error'))}",
          file=err)

    blob = {
        "version": "v2.2.2.3",
        "moving_trees": list(MOVING_TREES),
        "compat_chain": list(COMPAT_CHAIN),
        "modules": manifest,
        "summary": {
            "modules": len(manifest),
            "moving_modules": len(moving),
            "agent_root_modules": sorted(agent),
            "internal_edges": _mcount("internal"),
            "agent_only_modules": sorted(agent_edges),
            "agent_only_edges": _mcount("agent"),
            "compat_chain_agent": compat_agent,
            "compat_chain_third_party": compat_third,
            "moving_third_party": sorted(third_party),
            "third_party": spinoff_third,
            "literal_dynamic_imports": sorted(literal_hits),
            "computed_dynamic_imports": computed_calls,
            "dynamic_flagged": sorted(dynamic_strings),
            "unresolved_imports": sorted(unresolved),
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
