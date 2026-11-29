"""tests/conftest.py — [v1.28.7] collection-critical dependency guard.

WHY THIS EXISTS
---------------
`pytest tests` under the WRONG interpreter (e.g. the system Python instead of
the project venv) used to die with ~202 opaque per-file collection errors —
ImportErrors deep inside `core/…` / `tools/…` chains, each with a full
traceback. This conftest turns that into ONE actionable pytest.UsageError
before a single test module is collected.

WHY EACH PACKAGE IS COLLECTION-CRITICAL (import chains from the test tree)
-------------------------------------------------------------------------
  - mcp (mcp.server.fastmcp)   → registry.py:50 + server.py:64; imported by
        tests/tools, tests/skills and tests/workflows fixtures that boot the
        tool registry / MCP server. mcp 2.x renamed FastMCP → MCPServer, so
        a wrong-interpreter run with mcp 2.x fails here (see the version
        probe below).
  - pyyaml (yaml)              → core/kgraph/test_mapper.py:8 (UNGUARDED
        top-level import; core.kgraph is imported by tests/core/kgraph and
        the understand workflow tests) + benchmark/benchmark.py.
  - structlog                  → core/observability/tracer_engine.py (guarded
        there, but core.tracer is on nearly every fixture's import chain).
  - chromadb                   → core/memory_engine.py + core/kgraph/vectors.py
        (lazy there, but tests/memory + understand vector tests reach it).
  - langgraph / langchain-core → workflows/*/graph.py + *_impl/state.py;
        imported at module level by every tests/workflows/*/conftest.py.
  - tiktoken                   → tools/agent_ops/context.py (tests/tools/agent).
  - tavily-python (tavily)     → tools/tavily_ops/ (tests/tools/tavily).
  - tree-sitter-languages      → core/kgraph/tree_sitter_parser.py (now
        gracefully degraded, v1.28.7 — but the kgraph/understand tests
        assert on real parse output, so the package is still required for
        a full green run).
  - chonkie                    → tools/file_ops/actions/read_file.py chunking
        (tests/tools/file) + kgraph doc-chunk tests.
  - slowapi                    → core/gateway_backend/ (tests/core/gateway).
  - plyer                      → tools/notify.py (tests/tools/notify).
  - crawl4ai                   → tools/web_ops/actions/crawl.py (tests/tools/web).
  - pytest-asyncio (pytest_asyncio) → plugin required by the ~9 async tests
        marked with @pytest.mark.asyncio (strict mode — see pytest.ini).
  - pytest-mock (pytest_mock)  → mocker fixture used across tests/workflows
        and tests/core (some suites also ship a local shim conftest).
  - pytest-timeout (pytest_timeout) → plugin that registers the `timeout`
        marker; tests using @pytest.mark.timeout error out without it.

The probe uses importlib.util.find_spec (no module EXECUTION — safe + fast).
mcp 2.x may still SHIP the mcp.server.fastmcp module path without the
FastMCP class, so an installed mcp with major version 2 is also flagged
explicitly (importlib.metadata.version).

Bypass for intentional partial runs (e.g. quick smoke without the venv):
    AGENT_TEST_NO_DEPGUARD=1 python -m pytest tests/core/kgraph -q
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import sys

import pytest

# (pip name, import name) — pip name is what the error message tells the user
# to install; import name is what find_spec() probes.
_CRITICAL_DEPS: list[tuple[str, str]] = [
    ("mcp", "mcp.server.fastmcp"),
    ("pyyaml", "yaml"),
    ("structlog", "structlog"),
    ("chromadb", "chromadb"),
    ("langgraph", "langgraph"),
    ("langchain-core", "langchain_core"),
    ("tiktoken", "tiktoken"),
    ("tavily-python", "tavily"),
    ("tree-sitter-languages", "tree_sitter_languages"),
    ("chonkie", "chonkie"),
    ("slowapi", "slowapi"),
    ("plyer", "plyer"),
    ("crawl4ai", "crawl4ai"),
    ("pytest-asyncio", "pytest_asyncio"),
    ("pytest-mock", "pytest_mock"),
    ("pytest-timeout", "pytest_timeout"),
]


def _spec_missing(import_name: str) -> bool:
    """True when `import_name` cannot be resolved (no execution)."""
    try:
        return importlib.util.find_spec(import_name) is None
    except (ImportError, ValueError):
        # Dotted names can raise if a parent package is broken/missing.
        return True


def pytest_configure(config: pytest.Config) -> None:
    # [v1.28.7] Dependency guard — see module docstring. Opt-out for partial
    # runs where the operator knowingly uses a bare interpreter.
    if os.environ.get("AGENT_TEST_NO_DEPGUARD"):
        return

    missing: list[tuple[str, str]] = [
        (pip_name, import_name)
        for pip_name, import_name in _CRITICAL_DEPS
        if _spec_missing(import_name)
    ]

    # Extra hardening: an installed mcp 2.x may resolve mcp.server.fastmcp
    # as a module path while the FastMCP class itself is gone (renamed
    # MCPServer) — the find_spec probe above passes but every import of the
    # class still fails. Flag it explicitly.
    try:
        _mcp_major = int(importlib.metadata.version("mcp").split(".")[0])
    except (importlib.metadata.PackageNotFoundError, ValueError):
        _mcp_major = None
    if _mcp_major == 2 and not any(pip == "mcp" for pip, _ in missing):
        missing.append(
            (
                "mcp>=1.0,<2",
                "mcp.server.fastmcp (installed mcp is 2.x — FastMCP was "
                "renamed to MCPServer; the code requires mcp 1.x)",
            )
        )

    if not missing:
        return

    detail = ", ".join(f"{pip} (import {imp})" for pip, imp in missing)
    raise pytest.UsageError(
        f"Missing {len(missing)} critical test dependencies: {detail}\n"
        f"You are running pytest with: {sys.executable}\n"
        f"The full suite must run with the project venv:\n"
        f"  Windows: .\\venv\\Scripts\\python.exe -m pytest tests\n"
        f"  Linux/macOS: source venv/bin/activate && python -m pytest tests\n"
        f"Or install them in the current interpreter: pip install -r requirements.txt\n"
        f"(bypass this guard for partial runs: set AGENT_TEST_NO_DEPGUARD=1)"
    )
