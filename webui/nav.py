"""webui/nav.py — the main tab catalog (the shell's ONE home).

[WebUI 2.0] The sidebar died; the shell is a top TAB BAR now (the
SD.Next pattern — vladmandic/sdnext: the horizontal tab-nav is the
primary navigation, options open as tabs, and the tab ORDER is a user
setting; their ``ui.ts`` even ships a ``switchToTab`` for programmatic
switching and their ``sortUIElements`` reorders tabs from the
``ui_tab_reorder`` option — ours is the ``ui.tabs`` setting below).

Every main tab's id, href, icon and i18n key lives HERE, once. The
renderers can never drift apart:

  - ``base.html`` renders the tab bar from ``nav_tabs()``;
  - ``webui/services/settings.py`` SCHEMA's ``ui.tabs`` default rides
    ``default_tab_ids()`` (the setting and the bar share ONE source);
  - ``routes/pages.py``'s ``_ctx`` resolves the configured order and
    passes the render-ready list to the template.

The company pages carry no main tab (the search box navigates to them;
``syncMainTabs()`` in app.js simply highlights none — the pre-2.0
shell's convention, kept).
"""
from __future__ import annotations

TABS: list[dict[str, str]] = [
    {"id": "dashboard", "href": "/webui",
     "icon": "🏠", "key": "nav.dashboard"},
    {"id": "carteira", "href": "/webui/carteira",
     "icon": "💼", "key": "nav.carteira"},
    {"id": "mercado", "href": "/webui/mercado",
     "icon": "📈", "key": "nav.mercado"},
    {"id": "macro", "href": "/webui/macro",
     "icon": "🌎", "key": "nav.macro"},
    {"id": "tools", "href": "/webui/tools",
     "icon": "🧰", "key": "nav.tools"},
    {"id": "sync", "href": "/webui/sync",
     "icon": "🔄", "key": "nav.sync"},
    {"id": "settings", "href": "/webui/settings",
     "icon": "⚙️", "key": "nav.settings"},
]

_TABS_BY_ID: dict[str, dict[str, str]] = {t["id"]: t for t in TABS}


def default_tab_ids() -> list[str]:
    """The schema default for ``ui.tabs`` — from the SAME list (no drift)."""
    return [t["id"] for t in TABS]


def nav_tabs(active_tab: str, configured: list[str] | None = None) -> list[dict]:
    """Render-ready tabs: configured order/visibility + the active flag.

    ``configured`` is the ``ui.tabs`` setting (ids, in order). Unknown
    ids are dropped (a typo must not render a dead tab); a missing or
    emptied list falls back to the default order (hiding every tab is
    not a state the shell supports — the Configurações tab itself would
    vanish with no way back but the URL).

    ``active`` is True only for the current page's tab (server-rendered
    full loads; the HTMX no-reload swaps re-sync it client-side in
    app.js's ``syncMainTabs()`` — the shell never re-renders).
    """
    ids = [i for i in (configured or []) if i in _TABS_BY_ID]
    if not ids:
        ids = default_tab_ids()
    out: list[dict] = []
    for tid in ids:
        t = dict(_TABS_BY_ID[tid])
        t["active"] = tid == active_tab
        out.append(t)
    return out
