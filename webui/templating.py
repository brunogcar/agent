"""webui/templating.py — ONE shared Jinja2Templates instance.

[WebUI v1.5] pages.py and api.py used to build two separate
Jinja2Templates(directory="webui/templates") envs — CWD-relative (launching
from another directory → TemplateNotFound) and duplicated (two template
caches, globals could drift). This module is the single owner now:

  - Directory resolved from __file__ (works from any CWD).
  - One Jinja env shared by every route module.
  - [WebUI v2.0.2] The ``tojson`` filter (json.dumps + ``</`` escaped +
    Markup-safe) for the #nav-catalog JSON island in base.html — plain
    Jinja2 ships no tojson (Flask's filter), and an autoescaped ``&quot;``
    storm inside a <script> is exactly the drift this module owns.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.templating import Jinja2Templates
from markupsafe import Markup

# webui/templating.py → webui/templates/
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _tojson(value) -> Markup:
    """json.dumps for inline <script> islands: ``</`` escaped (a closing
    tag inside a string can't end the script early), non-ASCII kept,
    marked safe (autoescape must not turn the quotes into &quot;)."""
    dumped = json.dumps(value, ensure_ascii=False).replace("</", "<\\/")
    return Markup(dumped)


templates.env.filters["tojson"] = _tojson

# [WebUI v2.0.2] nav_catalog — the template global base.html's #nav-catalog
# island renders from (webui.nav: the slug catalogs' ONE home; intra-webui
# import — nav.py still imports nothing, the frozen boundary row set
# unchanged).
from webui.nav import nav_catalog as _nav_catalog  # noqa: E402

templates.env.globals["nav_catalog"] = _nav_catalog
