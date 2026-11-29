"""skills/_colors/proventos.py -- Proventos event-type color scheme (ONE home).

[v1.28.6] The CASH proventos vocabulary — Dividendo, JCP/JRS, Rendimento,
Atualização Monetária, Restituição de Capital — following the user's
Google-Sheets conditional-formatting rules (upload/proventos.png).

[v1.28.8] THE DARKER CUT — the user's verdict on the webui render ("all
alike, too pastel, washed out"): every pastel drops ~9 HSL lightness
points (same hue, same saturation — a "richer pastel", still the
Google-Sheets solid style, dark text keeps >= 5.8:1 contrast). The REST
base is also corrected to the sheet's actual #FFE599 (v1.28.6 had
#FFF2CC — the DPA cream, not the sheet's gold) before darkening:

    DIVIDENDO      -> #F9CEA2  rich peach      (was #FCE5CD)
    JRS (JCP)      -> #ECA6A6  deep pink       (was #F4CCCC)
    RENDIMENTO     -> #DCB1C4  deep mauve      (was #EAD1DC)
    AT MONETARIA   -> #BFB3DA  deep lavender   (was #D9D2E9)
    REST CAP DIN   -> #FFD96B  deep gold       (was #FFF2CC / sheet #FFE599)
    outros         -> #CCD5E1  deep slate      (was #E9EDF2)

THE STYLE — the user's "third style": SOLID pastel backgrounds with dark
text (the Google-Sheets look), NOT the translucent vocab pill. JRS and
JCP are the same event (Juros sobre Capital Próprio — B3's provents API
labels it "JRS CAP PROPRIO", the DDM agenda "JCP"), so both keys share
the pink.

Unknown labels fall back to the neutral slate.

Functions:
  - provento_colors()      -> {type_key: {"bg", "color"}} (the whole set)
  - provento_color(key)    -> {"bg", "color"} for ONE type_key
  - provento_color_html()  -> {type_key: "background:#…;color:#…"} (inline)
"""
from __future__ import annotations

from typing import Any

# type_key (the proventos service's normalized key) -> (bg, text).
# Keys: div, jcp, rend, at_monetaria, rest, outros (the service's set).
_PROVENTO_STYLES: dict[str, tuple[str, str]] = {
    # Dividendo — peach/cream (user's sheet rule "Text contains DIVIDENDO")
    "div":         ("#F9CEA2", "#5f3a13"),
    # JCP / JRS CAP PROPRIO — pink ("Text contains JRS"; JRS == JCP)
    "jcp":         ("#ECA6A6", "#7c2d2d"),
    # Rendimento — mauve pink ("Text contains RENDIMENTO")
    "rend":        ("#DCB1C4", "#6b3a6b"),
    # Atualização Monetária — lavender ("Text is exactly AT MONETARIA")
    "at_monetaria": ("#BFB3DA", "#44357a"),
    # Restituição de Capital (dinheiro) — pale gold ("REST CAP DIN")
    "rest":        ("#FFD96B", "#7a5d00"),
    # Everything else — neutral slate (no sheet rule)
    "outros":      ("#CCD5E1", "#475569"),
}

# Dark-theme twins: the pastels are light enough to keep the SAME bg in
# dark mode; the text tones lift slightly for contrast on dark surfaces.
_PROVENTO_STYLES_DARK_TEXT: dict[str, str] = {
    "div": "#7c4d1e",
    "jcp": "#9c3d3d",
    "rend": "#8a4f8a",
    "at_monetaria": "#6b5aa8",
    "rest": "#9a7a10",
    "outros": "#8a97a8",
}


def provento_colors(dark: bool = False) -> dict[str, dict[str, str]]:
    """The whole vocabulary: {type_key: {"bg": …, "color": …}}."""
    out: dict[str, dict[str, str]] = {}
    for key, (bg, txt) in _PROVENTO_STYLES.items():
        out[key] = {
            "bg": bg,
            "color": _PROVENTO_STYLES_DARK_TEXT.get(key, txt) if dark else txt,
        }
    return out


def provento_color(type_key: Any, dark: bool = False) -> dict[str, str]:
    """{"bg", "color"} for ONE proventos type_key (neutral fallback)."""
    k = (str(type_key or "")).strip().lower()
    styles = provento_colors(dark=dark)
    return styles.get(k) or styles["outros"]


def provento_color_inline(type_key: Any, dark: bool = False) -> str:
    """Inline CSS string ("background:#…;color:#…") for a type_key."""
    c = provento_color(type_key, dark=dark)
    return f"background:{c['bg']};color:{c['color']}"


__all__ = [
    "provento_colors", "provento_color", "provento_color_inline",
]
