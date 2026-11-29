"""registry.py -- Auto-discovery tool registration.

CRITICAL: All output must go to stderr only.
stdout is the MCP stdio protocol channel -- any print() to stdout
before or during mcp.run() corrupts the JSON-RPC framing.

Scans tools/ for any function decorated with @tool and registers it
with FastMCP automatically. Adding a new tool requires zero changes
to server.py or this file -- just decorate the function.

Usage in tool files:
 from registry import tool

 @tool
 def web(action: str, query: str = "") -> dict:
     ...


[DESIGN] KEY DECISIONS — read before modifying:

  1. SCAN DEPTH IS ONE LEVEL for tools/: tools/*.py only, NOT tools/*_ops/ subpackages.
     Subpackages are imported INDIRECTLY — the facade (tools/git.py) imports its
     *_ops package, which triggers __init__.py auto-discovery and populates DISPATCH
     before @meta_tool runs. DO NOT add recursive scanning of tools/ — it would
     import action modules before their DISPATCH exists, and pull ChromaDB at MCP startup.

  2. skills/ IS scanned at the TOP LEVEL ONLY (flat modules in skills/).
     Only skills/dispatcher.py is expected to have @tool here.
     Sub-packages (skills/b3/, skills/news/, etc.) are SKIPPED (is_pkg check at line 136).
     The dispatcher imports them internally via its own domain discovery mechanism.
     DO NOT scan skills/ sub-packages — it would trigger ChromaDB/requests imports
     before MCP handshake completes.

  3. get_tool_names() returns [] before register_all_tools() runs.
     health.py /tools endpoint handles this with a static fallback list (which itself
     is stale — missing cli/browser/tavily/consult/parallel as of Jun 2026).

  4. NEVER use 'tool' as a variable name in any file that imports from registry.
     It shadows the @tool decorator.
"""

from __future__ import annotations

import importlib
import pkgutil
import sys
from types import ModuleType
from typing import Any

# [v1.28.7] Guarded import — mcp 2.x renamed mcp.server.fastmcp.FastMCP to
# MCPServer and changed other APIs, so a bare ImportError here used to surface
# as 200+ opaque pytest collection errors when pytest ran under an interpreter
# with mcp 2.x installed. Fail with ONE actionable message instead.
try:
    from mcp.server.fastmcp import FastMCP
except ImportError as e:  # pragma: no cover
    raise ImportError(
        "This project requires the 'mcp' 1.x SDK ('mcp>=1.0,<2', tested with 1.27.1). "
        "mcp 2.x renamed mcp.server.fastmcp.FastMCP to MCPServer and changed other APIs. "
        "Fix: pip install 'mcp>=1.0,<2' — in the interpreter you are using: "
        f"{sys.executable}"
    ) from e


def tool(fn: Any) -> Any:
    """Decorator that marks a function as an MCP tool for auto-discovery."""
    fn._is_mcp_tool = True
    return fn


# [P1 FIX] Module-level cache for discovered tool names.
# Populated during register_all_tools() and consumed by get_tool_names().
# This avoids re-scanning modules just to get a list of names.
_registered_tool_names: list[str] = []

# [GIT UN-MULTIPLEX v1] Cache for registered tool function references.
# Used by get_tool_actions() to introspect @meta_tool-decorated tools.
_registered_tool_fns: dict[str, Any] = {}


def get_tool_names() -> list[str]:
    """
    Return the list of tool names discovered during registration.

    This is used by health.py /tools endpoint to report the actual
    registered tools instead of a hardcoded list that drifts.

    If called before register_all_tools() has run, returns an empty list.
    In that case, the caller should fall back to a static list.
    """
    return list(_registered_tool_names)


def get_tool_actions(tool_name: str) -> list[str]:
    """
    Return action names for a @meta_tool-decorated tool.

    Looks up the registered function by name and reads its
    __tool_metadata__["actions"] list. Returns [] for non-meta
    tools or unknown tools (never raises).

    Used by the router to auto-generate tool capability lists
    without hardcoding action names.
    """
    fn = _registered_tool_fns.get(tool_name)
    if fn is None:
        return []
    return getattr(fn, "__tool_metadata__", {}).get("actions", [])


def register_all_tools(mcp: FastMCP) -> int:
    """
    Discover and register all @tool-decorated functions in tools/, data_sources/, and skills/.
    Returns the count of registered tools.
    All output goes to stderr -- never stdout.

    SCANNING RULES
    --------------
    tools/ -- scanned recursively one level (flat package).
    Every module is imported; every @tool function is registered.

    data_sources/ -- scanned at the TOP LEVEL ONLY (flat modules).
    Only data_sources/dispatcher.py is expected to have @tool here.
    Sub-packages (data_sources/cvm/, etc.) are pure Python modules --
    they are NOT scanned directly. The dispatcher imports them internally
    via its own domain discovery mechanism.

    skills/ -- scanned at the TOP LEVEL ONLY (flat modules).
    Only skills/dispatcher.py is expected to have @tool here (future).
    Currently empty — the skills/ layer will contain domain expertise
    packages that combine data sources with reasoning.
    """
    global _registered_tool_names, _registered_tool_fns
    _registered_tool_names = []  # Reset on each registration call
    _registered_tool_fns = {}
    registered = 0
    errors: list[str] = []

    # ── Scan tools/ ──────────────────────────────────────────────────────────
    import tools
    for finder, module_name, _ in pkgutil.iter_modules(tools.__path__):
        full_name = f"tools.{module_name}"
        try:
            module: ModuleType = importlib.import_module(full_name)
        except Exception as e:
            errors.append(f"Failed to import {full_name}: {e}")
            continue

        for attr_name in dir(module):
            fn = getattr(module, attr_name)
            if callable(fn) and getattr(fn, "_is_mcp_tool", False):
                try:
                    mcp.tool()(fn)
                    _registered_tool_names.append(attr_name)
                    _registered_tool_fns[attr_name] = fn
                    registered += 1
                except Exception as e:
                    errors.append(f"Failed to register {full_name}.{attr_name}: {e}")

    # ── Scan data_sources/ (top-level flat modules only) ─────────────────────
    # Only imports modules directly in data_sources/ (not sub-packages).
    # dispatcher.py lives here and is the sole @tool entry point for all data sources.
    try:
        import data_sources
        for finder, module_name, is_pkg in pkgutil.iter_modules(data_sources.__path__):
            if is_pkg:
                continue
            full_name = f"data_sources.{module_name}"
            try:
                module = importlib.import_module(full_name)
            except Exception as e:
                errors.append(f"Failed to import {full_name}: {e}")
                continue

            for attr_name in dir(module):
                fn = getattr(module, attr_name)
                if callable(fn) and getattr(fn, "_is_mcp_tool", False):
                    try:
                        mcp.tool()(fn)
                        _registered_tool_names.append(attr_name)
                        _registered_tool_fns[attr_name] = fn
                        registered += 1
                    except Exception as e:
                        errors.append(f"Failed to register {full_name}.{attr_name}: {e}")

        print(f"[registry] Scanned data_sources/ for @tool functions", file=sys.stderr)
    except ImportError:
        print("[registry] data_sources/ package not found, skipping", file=sys.stderr)

    # ── Scan skills/ (top-level flat modules only) ────────────────────────────
    # Only imports modules directly in skills/ (not sub-packages).
    # dispatcher.py lives here and is the sole @tool entry point for all skills.
    # [v1.5] skills/ is currently empty — the expertise layer will be built
    # on top of data_sources/ once they're stable.
    try:
        import skills
        for finder, module_name, is_pkg in pkgutil.iter_modules(skills.__path__):
            if is_pkg:
                # Sub-packages -- skip, dispatcher loads them
                continue
            full_name = f"skills.{module_name}"
            try:
                module = importlib.import_module(full_name)
            except Exception as e:
                errors.append(f"Failed to import {full_name}: {e}")
                continue

            for attr_name in dir(module):
                fn = getattr(module, attr_name)
                if callable(fn) and getattr(fn, "_is_mcp_tool", False):
                    try:
                        mcp.tool()(fn)
                        _registered_tool_names.append(attr_name)
                        _registered_tool_fns[attr_name] = fn
                        registered += 1
                    except Exception as e:
                        errors.append(f"Failed to register {full_name}.{attr_name}: {e}")

        print(f"[registry] Scanned skills/ for @tool functions", file=sys.stderr)
    except ImportError:
        # skills/ package doesn't exist yet -- not an error, just skip
        print("[registry] skills/ package not found, skipping", file=sys.stderr)

    # stderr only -- never stdout
    if errors:
        for err in errors:
            print(f"[registry] WARNING: {err}", file=sys.stderr)

    print(f"[registry] Registered {registered} tools total (tools/ + data_sources/ + skills/)", file=sys.stderr)
    return registered
