"""skills/_colors/eventos.py -- Corporate-actions (eventos) color scheme.

[v1.28.6] The user's Google-Sheets rules for corporate actions
(upload/eventos_proventos.png) — DARK solid backgrounds with WHITE text
(the opposite register of the pastel proventos scheme: cash payouts are
soft, structural events are loud):

    DESDOBRAMENTO   -> #38761D  green        (splits)
    BONIFICACAO     -> #1F6FE0  blue         (bonus shares)
    GRUPAMENTO      -> #990000  dark red     (reverse splits)
    CIS RED CAP     -> #8E2060  magenta      (capital reduction)
    INCORPORACAO    -> #BF9000  goldenrod    (mergers/incorporations)
    REST CAP ACOES  -> #3F3291  indigo       (capital return in shares)
    RESG TOTAL RV   -> #0F608C  teal-blue    (full redemption)

Unknown labels fall back to slate. Matching is case/accent-insensitive
(uppercases + strips the common accents) so "Bonificação" and
"BONIFICACAO" both hit.

Functions:
  - evento_color(label)   -> {"bg": "#38761D", "color": "#fff"}
  - evento_colors()       -> {key: {"bg", "color"}} (the whole set)
"""
from __future__ import annotations

import unicodedata
from typing import Any

# Normalized label -> (bg, text). Keys are UPPER, accent-stripped.
_EVENTO_STYLES: dict[str, tuple[str, str]] = {
    "DESDOBRAMENTO":  ("#38761D", "#ffffff"),
    "BONIFICACAO":    ("#1F6FE0", "#ffffff"),
    "GRUPAMENTO":     ("#990000", "#ffffff"),
    "CIS RED CAP":    ("#8E2060", "#ffffff"),
    "INCORPORACAO":   ("#BF9000", "#ffffff"),
    "REST CAP ACOES": ("#3F3291", "#ffffff"),
    "RESG TOTAL RV":  ("#0F608C", "#ffffff"),
}

_FALLBACK = ("#475569", "#ffffff")  # slate — unknown event types


def _norm(label: Any) -> str:
    """Uppercase + strip diacritics ('Bonificação' -> 'BONIFICACAO')."""
    s = str(label or "").strip().upper()
    return "".join(
        ch for ch in unicodedata.normalize("NFD", s)
        if unicodedata.category(ch) != "Mn"
    )


def evento_color(label: Any) -> dict[str, str]:
    """{"bg", "color"} for a corporate-action label (slate fallback)."""
    key = _norm(label)
    for k, (bg, txt) in _EVENTO_STYLES.items():
        if key == k or key.startswith(k) or k in key:
            return {"bg": bg, "color": txt}
    # Common long-form variants the B3/API labels carry.
    if "REDUCAO DE CAPITAL" in key:
        return {"bg": _EVENTO_STYLES["CIS RED CAP"][0], "color": "#ffffff"}
    if "INTEGRACAO" in key or "INCORPOR" in key:
        return {"bg": _EVENTO_STYLES["INCORPORACAO"][0], "color": "#ffffff"}
    if "DESDOBR" in key or "SPLIT" in key:
        return {"bg": _EVENTO_STYLES["DESDOBRAMENTO"][0], "color": "#ffffff"}
    if "GRUPAMENTO" in key or "SPLIT INVERSO" in key:
        return {"bg": _EVENTO_STYLES["GRUPAMENTO"][0], "color": "#ffffff"}
    if "BONIFICA" in key:
        return {"bg": _EVENTO_STYLES["BONIFICACAO"][0], "color": "#ffffff"}
    return {"bg": _FALLBACK[0], "color": _FALLBACK[1]}


def evento_colors() -> dict[str, dict[str, str]]:
    """The whole vocabulary: {label: {"bg": …, "color": …}}."""
    return {
        k: {"bg": bg, "color": txt}
        for k, (bg, txt) in _EVENTO_STYLES.items()
    }


__all__ = ["evento_color", "evento_colors"]
