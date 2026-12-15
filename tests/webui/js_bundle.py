"""tests/webui/js_bundle.py — the app.js split's read-side contract.

[v2.2.2.2] THE APP.JS SPLIT (docs/webui/SPINOFF.md §13): the browser
loads NINE ordered plain <script> modules from base.html — and the
tests read THE SAME THING. This helper derives the file list from
base.html's own script tags, IN ORDER, and concatenates them — the
test source can never drift from what the browser actually executes
(the old direct app.js reads were a second copy of the truth that the
split would have silently broken).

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

WEBUI_JS = "".join(
    p.read_text(encoding="utf-8") for p in JS_MODULES)


def webui_js() -> str:
    """Fresh read (module-level WEBUI_JS is the cached default)."""
    return "".join(p.read_text(encoding="utf-8") for p in JS_MODULES)
