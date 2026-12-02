"""webui/ports.py — THE one import boundary to the agent repo (the seam).

[v1.28.11] The WebUI will eventually spin off the agent repo as its own
project (docs/webui/SPINOFF.md — the plan + the full inventory). What
the WebUI consumes from the agent world splits in two families:

  - ``data_sources/*`` and ``skills/*`` move WITH the spin-off (ported
    wholesale — the directories travel), so WebUI files keep importing
    them directly; tests/webui/test_boundary.py pins the exact module
    list so the moving surface is always known;
  - ``core/*`` and ``tools/*`` only move in PARTS (atomic_write, the
    config object, the report formatters) — every such import flows
    through THIS module, the seam: at the cut, only the import lines
    below repoint to the ported copies (``webui._vendor`` or wherever
    they land) and no service file changes.

The rules (enforced by tests/webui/test_boundary.py):
  1. WebUI may import ``core.*`` / ``tools.*`` ONLY here — app.py's
     gateway mount (``core.gateway_backend.routes``) is the one
     documented exception: the agent-tools mount is the SPIN-OFF CUT
     LINE itself (the standalone WebUI drops that block).
  2. Every external import must belong to the inventory in
     docs/webui/SPINOFF.md; new coupling fails the suite until the
     plan (and this file, when core/tools) grows with it.
"""
from __future__ import annotations

from core.atomic_write import atomic_write
from core.config import cfg
from tools.report_ops.formats import (
    apply_fmt,
    excel_format,
    fmt_brl,
    fmt_int,
    fmt_num,
    fmt_pct,
    is_numeric_spec,
)

__all__ = [
    "apply_fmt",
    "atomic_write",
    "cfg",
    "excel_format",
    "fmt_brl",
    "fmt_int",
    "fmt_num",
    "fmt_pct",
    "is_numeric_spec",
]
