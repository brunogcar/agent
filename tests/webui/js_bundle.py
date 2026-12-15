"""tests/webui/js_bundle.py — the app.js split's read-side contract.

[v2.2.2.2] THE APP.JS SPLIT (docs/webui/SPINOFF.md §13): the browser
loads NINE ordered plain <script> modules from base.html — and the
tests read THE SAME THING. This helper derives the file list from
base.html's own script tags, IN ORDER, and concatenates them — the
test source can never drift from what the browser actually executes
(the old direct app.js reads were a second copy of the truth that the
split would have silently broken).

[v2.2.2.3] openai F6 — THE LIST IS PINNED NOW: deriving the modules
from base.html alone meant a REMOVED script tag simply stopped being
read (the tests silently adopted the smaller bundle), a REORDER
silently became the new expected order, and a divergent cache version
across tags went unnoticed. The helper still derives from base.html
(single source of truth) but the EXPECTED nine — names, order, and
the one shared version — are asserted right here at import, so any
drift fails loudly before a single test reads WEBUI_JS.

The concatenation is byte-identical to the old single app.js (the
split's construction guarantee — plain ordered script tags share the
global lexical scope, so the module order IS the semantics).
"""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_BASE = (REPO / "webui" / "templates" / "base.html").read_text(
    encoding="utf-8")

# the app-js family: every /static/js/modules/*.js script tag, in order
_JS_TAGS = re.findall(
    r'<script src="(/static/js/modules/[^"]+)"></script>', _BASE)
JS_MODULES = [
    REPO / "webui" / "static" / tag.split("?")[0][len("/static/"):]
    for tag in _JS_TAGS
]
JS_BUNDLE_VERSION = (_JS_TAGS[0].split("?v=")[1]
                     if _JS_TAGS and "?v=" in _JS_TAGS[0] else "")

# [v2.2.2.3] openai F6 — THE PINNED EXPECTATION: exactly nine modules,
# these names, this order, all files present, all tags carrying ONE
# shared cache version. A removed/reordered/split-versions base.html
# fails HERE (at import), never silently inside a test.
EXPECTED_MODULES = [
    "00-bootstrap.js",
    "10-flight-charts.js",
    "20-company-charts.js",
    "30-ticker-tools.js",
    "40-sim-widgets.js",
    "50-grid-system.js",
    "60-alerts-global.js",
    "70-carteira-page.js",
    "80-settings-boot.js",
]
assert [p.name for p in JS_MODULES] == EXPECTED_MODULES, (
    f"the app-js module list drifted from the pinned nine: "
    f"{[p.name for p in JS_MODULES]!r}")
assert len(JS_MODULES) == len(set(JS_MODULES)), (
    "a script tag appears twice in base.html")
assert all(p.is_file() for p in JS_MODULES), (
    "a pinned module file is missing under webui/static/js/modules/")
_TAG_VERSIONS = {
    (t.split("?v=")[1] if "?v=" in t else "") for t in _JS_TAGS}
assert len(_TAG_VERSIONS) == 1 and "" not in _TAG_VERSIONS, (
    f"the nine script tags do not share one cache version: "
    f"{sorted(_TAG_VERSIONS)!r}")

WEBUI_JS = "".join(
    p.read_text(encoding="utf-8") for p in JS_MODULES)


def webui_js() -> str:
    """Fresh read (module-level WEBUI_JS is the cached default)."""
    return "".join(p.read_text(encoding="utf-8") for p in JS_MODULES)
