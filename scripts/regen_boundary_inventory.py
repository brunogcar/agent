#!/usr/bin/env python3
"""scripts/regen_boundary_inventory.py — regenerate the FROZEN inventories
of tests/webui/test_boundary.py (the spin-off moving surface).

[v1.28.12] Replaces the docstring snippet: the same walks the tests run,
printed as paste-ready blocks. The blocks stay FROZEN in the test file on
purpose — a self-regenerating inventory approves its own growth and
guards nothing (external review's point, agreed): this script prints a
PROPOSAL, the paste is the human act, and the diff you paste is exactly
what docs/webui/SPINOFF.md must mirror.

Run from the repo root:

    python scripts/regen_boundary_inventory.py
"""
from __future__ import annotations

import ast
import os
import re
import sys
from collections import defaultdict

ROOTS = ("core", "data_sources", "skills", "tools")
SKIP_DIRS = ("__pycache__", "static", "templates", "locales", "themes")
ROOT_PATH_RE = re.compile(
    r"^(core|tools|skills|data_sources)(?:\.[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\.[A-Za-z_][A-Za-z0-9_]*)*\.?$")


def docstring_ids(tree: ast.Module) -> set[int]:
    skip: set[int] = set()

    def first(body):
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            skip.add(id(body[0].value))
    first(tree.body)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            first(node.body)
    return skip


def module_path_strings(tree: ast.Module) -> set[str]:
    skip = docstring_ids(tree)
    out: set[str] = set()
    for node in ast.walk(tree):
        parts: list[str] = []
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in skip:
                continue
            parts.append(node.value)
        for s in parts:
            if ROOT_PATH_RE.match(s):
                out.add(s)
    return out


def main() -> int:
    os.chdir(os.path.join(os.path.dirname(__file__), ".."))

    used: dict[str, set[str]] = defaultdict(set)
    dynamic: dict[str, set[str]] = defaultdict(set)
    prefixes: dict[str, set[str]] = defaultdict(set)

    for dirpath, dirnames, filenames in os.walk("webui"):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            rel = path[:-3].replace(os.sep, ".")
            tree = ast.parse(open(path, encoding="utf-8-sig").read())
            for node in ast.walk(tree):
                mods: list[str] = []
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif (isinstance(node, ast.ImportFrom) and node.level == 0
                      and node.module):
                    mods = [node.module]
                for m in mods:
                    if m.split(".")[0] in ROOTS:
                        used[m].add(rel)
            for s in module_path_strings(tree):
                if s.endswith("."):
                    prefixes[s.rstrip(".")].add(rel)
                else:
                    dynamic[s].add(rel)

    def block(title: str, data: dict[str, set[str]]) -> None:
        print(f"# ── {title} ──")
        for m in sorted(data):
            consumers = ", ".join(f'"{c}"' for c in sorted(data[m]))
            print(f'    "{m}": {{{consumers}}},')
        print()

    # dynamic rows: only the string-reached modules whose consumer does
    # NOT already import them statically (a static edge is an INVENTORY
    # row, not a dynamic one — no double counting in the paste)
    dynamic_only = {m: {c for c in consumers if c not in used.get(m, set())}
                    for m, consumers in dynamic.items()}
    dynamic_only = {m: c for m, c in dynamic_only.items() if c}

    block("INVENTORY (paste over the INVENTORY dict)", used)
    block("DYNAMIC_INVENTORY (paste over DYNAMIC_INVENTORY)", dynamic_only)
    block("DYNAMIC_PREFIX_INVENTORY (paste over "
          "DYNAMIC_PREFIX_INVENTORY)", prefixes)
    print("# Mirror the SAME change in docs/webui/SPINOFF.md (the plan "
          "and the guard are each other's mirror).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
