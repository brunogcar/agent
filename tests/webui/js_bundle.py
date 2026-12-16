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

[v2.2.2.5] THE HONEST WORDING (the review's finding — the three texts
that claimed "byte-for-byte" were false: the split commit shipped the
v2.2.2.2 Insiders feature in the same breath, so the concatenation
differs from the pre-split app.js by those documented hunks): the
concatenation PRESERVES the pre-split app.js byte-for-byte APART FROM
the [v2.2.2.2] feature hunks committed in the same round; the split
loses no global (verified by execution at split time: 593 shared
names, 0 lost). Plain ordered script tags share the global lexical
scope, so the module order IS the semantics.

[v2.2.2.5] THE SPLIT'S REAL GUARD — no two modules may declare the
same top-level name (a duplicate `function NAME` / `var NAME` /
`window.NAME =` silently last-wins across the shared scope; the
execution check below fails at import the moment one appears).
[v2.2.2.6] THE HONEST PIN (the review's P3: "543 names pinned"
overstated — the guard scanned for UNIQUENESS but never asserted the
count, and the regex didn't recognize `async function NAME`). The
regex covers the async form now, and the UNIQUE count is PINNED
(`EXPECTED_TOP_NAMES == 543`): a deliberate add/rename must update
the pin in the same breath — an accidental one fails here, at
import, before any test reads WEBUI_JS. The two same-module var
redeclarations (recalcFib · corrSetWindow) are legal JS and stay
allowed by the home-map check.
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

# [v2.2.2.5] THE TOP-LEVEL NAME GUARD — one shared lexical scope means
# one name: every top-level declaration (function NAME / var NAME /
# window.NAME = / const NAME / let NAME at column 0) must be UNIQUE
# across the nine modules. A duplicate `function`/`var`/`window`
# silently last-wins (the exact hazard a spin-off edit invites); the
# const/let twins are per-script scoped but the codebase keeps them
# unique too (pinned so a stranger's edit cannot introduce one).
_TOPNAME_RE = re.compile(
    r"^(?:(?:async\s+)?function\s+([A-Za-z0-9_$]+)"
    r"|var\s+([A-Za-z0-9_$]+)"
    r"|window\.([A-Za-z0-9_$]+)\s*=(?!=)"
    r"|const\s+([A-Za-z0-9_$]+)"
    r"|let\s+([A-Za-z0-9_$]+))",
    re.M)
# [v2.2.2.6] the async form joins the guard (the review's P3 — a
# top-level `async function NAME` was invisible to the old regex).
_NAME_HOME: dict[str, str] = {}
for _p, _tag in zip(JS_MODULES, _JS_TAGS):
    for _m in _TOPNAME_RE.finditer(
            _p.read_text(encoding="utf-8")):
        _nm = next(g for g in _m.groups() if g)
        if _nm in _NAME_HOME and _NAME_HOME[_nm] != _p.name:
            raise AssertionError(
                f"the app-js split declares '{_nm}' at top level in "
                f"BOTH {_NAME_HOME[_nm]} and {_p.name} — one shared "
                f"lexical scope owns one name (last-wins is silent)")
        _NAME_HOME[_nm] = _p.name

# [v2.2.2.6] THE PINNED COUNT — 543 unique top-level names across the
# nine modules as of this round (the [v2.2.2.5] wording said "pinned"
# while only uniqueness was checked; the count is the contract now:
# adding or removing a top-level name is a deliberate act that must
# touch this pin in the same commit).
EXPECTED_TOP_NAMES = 543
assert len(_NAME_HOME) == EXPECTED_TOP_NAMES, (
    f"the nine modules declare {len(_NAME_HOME)} unique top-level names "
    f"— the pin says {EXPECTED_TOP_NAMES}. A deliberate add/rename "
    f"updates EXPECTED_TOP_NAMES in the same commit; an accidental "
    f"one dies here (import-time, before any test reads WEBUI_JS).")

WEBUI_JS = "".join(
    p.read_text(encoding="utf-8") for p in JS_MODULES)


def webui_js() -> str:
    """Fresh read (module-level WEBUI_JS is the cached default)."""
    return "".join(p.read_text(encoding="utf-8") for p in JS_MODULES)
