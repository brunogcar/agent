"""skills/_colors/vocab.py -- Vocabulary color schemes (ONE home).

[v1.28.6] THE COLOR-SCHEME REGISTRY for value vocabularies — the single
place every data-vocabulary → color mapping lives (the price/DPA RANGE
schemes stay in their own modules; this one owns the VOCABULARY ones).
The user's convention (born in v1.26.1 with the Insiders cargo/tipo
pills): each vocabulary value gets its own hue, the color rides inline
in the JSON payload, and the client renders it as a pill (border + text
in the hue, background = the same hue at ~8% alpha, hex suffix "14").

Schemes defined here:
  - CARGO_COLORS / cargo_color()    — Insiders Tipo_Cargo (v1.26.1, moved)
  - TIPO_COLORS  / tipo_color()     — Insiders Tipo_Movimentacao (v1.26.1, moved)
  - ATIVO_COLORS / ativo_color()    — Insiders Tipo_Ativo (NEW v1.28.6)
  - TICKER_SUFFIX_COLORS / ticker_suffix_color() — B3 ticker endings (NEW)
  - ISIN_TYPE_COLORS  / isin_type_color()        — ISIN security-type codes (NEW)

The ticker-suffix + ISIN palettes follow the user's Google-Sheets
conditional-formatting rules (pastel yellows/greens/blues/purples/pinks
per ending), translated to the pill style's medium-strong hues so the
8%-alpha background stays visible and the text stays readable:

    ending 3  (ON)   -> yellow   #ca8a04     ISIN ACNOR
    ending 4  (PN)   -> green    #16a34a     ISIN ACNPR
    ending 5  (PNA)  -> violet   #7c3aed     ISIN ACNPA / new-format PA
    ending 6  (PNB)  -> rose     #be185d     ISIN ACNPB
    ending 11 (UNIT) -> sky      #0369a1     ISIN CDAM / UNT
    BDR endings (31-39)          -> orange   #ea580c   ISIN BDR
    ETF (ISIN CTF)              -> teal     #0d9488

[v1.28.6 fix 1] The user's example round refined the palettes: BDR
ticker endings run 31-39 (XPBR31 — the old range missed 31), and the
ISIN vocabulary gained the BDR / CTF (ETF) / UNT (unit) codes plus the
new-format "PA" class marker (BRRAIZA01PA3 — RAIZ55, the digit-suffix
share classes that don't ride the ACN* codes).

Anything outside a vocabulary gets a STABLE hash-fallback hue (same
value → same color, across tables and reloads), so unseen CVM values
never break the scheme.

The WebUI mirrors two of these dicts in app.js (TK_SUFFIX_COLORS /
ISIN_TYPE_COLORS) for client-rendered ticker pills — tests/webui/
test_colors_registry.py asserts both sides stay identical (anti-drift).
"""
from __future__ import annotations

from typing import Any

# ── Insiders: Tipo_Cargo (moved verbatim from webui/services/insiders.py) ──
CARGO_COLORS: dict[str, str] = {
    "Controlador ou Vinculado": "#7c3aed",              # violet
    "Diretor ou Vinculado": "#0d9488",                  # teal
    "Conselho de Administração ou Vinculado": "#b45309",  # amber-brown
    "Órgão Estatutário ou Vinculado": "#be185d",          # rose
    "Conselho Fiscal ou Vinculado": "#0369a1",            # sky
}

# ── Insiders: Tipo_Movimentacao (moved verbatim) ──────────────────────────
TIPO_COLORS: dict[str, str] = {
    "Compra à vista": "#16a34a",
    "Compra à termo": "#059669",
    "Venda à vista": "#dc2626",
    "Ações de plano de remuneração": "#7c3aed",
    "Outras Entradas": "#0891b2",
    "Outras Saídas": "#ea580c",
    "Posse": "#d97706",
    "Desligamento/saída": "#64748b",
}

# ── Insiders: Tipo_Ativo (NEW v1.28.6 — the Movimentações "Ativo" column) ──
# The CVM VLMO vocabulary the user enumerated ("Ações", "Outros",
# "Debêntures", "Opção de Venda", "Opção de Compra", …) plus the share-
# class forms some datasets carry ("ON"/"PN"/"UNIT"). Compras/vendas de
# opções keep the buy-green / sell-red semantics of the tipo palette.
ATIVO_COLORS: dict[str, str] = {
    "AÇÕES": "#0d9488",        # teal   — the main asset class
    "ON": "#0d9488",
    "PN": "#0d9488",
    "UNIT": "#0d9488",
    "DEBÊNTURES": "#0369a1",   # sky   — fixed income
    "OPÇÃO DE COMPRA": "#16a34a",   # green — call
    "OPÇÃO DE VENDA": "#dc2626",    # red   — put
    "OUTROS": "#64748b",       # slate — everything else
}

# ── Ticker endings (NEW v1.28.6 — the user's Google-Sheets rules) ─────────
# B3 symbology: the numeric ending names the share class. Keyed by the
# ending digits ("3", "4", "11", …); "BDR" is the synthetic key for the
# 31-39 Brazilian Depositary Receipt range (XPBR31, AAPL34, MSFT35, …).
TICKER_SUFFIX_COLORS: dict[str, str] = {
    "3": "#ca8a04",    # ON   — Ação Ordinária            (yellow)
    "4": "#16a34a",    # PN   — Ação Preferencial          (green)
    "5": "#7c3aed",    # PNA  — Preferencial Classe A      (violet)
    "6": "#be185d",    # PNB  — Preferencial Classe B      (rose)
    "11": "#0369a1",   # UNIT — Units / FIIs / ETFs        (sky)
    "BDR": "#ea580c",  # 31-39 — Brazilian Depositary Receipts (orange)
}

# Ending → PT-BR label (tooltips on the ticker pills).
TICKER_SUFFIX_LABELS: dict[str, str] = {
    "3": "ON — Ação Ordinária",
    "4": "PN — Ação Preferencial",
    "5": "PNA — Preferencial Classe A",
    "6": "PNB — Preferencial Classe B",
    "11": "UNIT — Units / FIIs / ETFs",
    "BDR": "BDR — Brazilian Depositary Receipts",
}

# [v1.28.6 fix 1] BDR ticker endings run 31-39 (XPBR31 opened the range).
BDR_ENDING_MIN = 31
BDR_ENDING_MAX = 39

# ── ISIN security-type codes (NEW v1.28.6 — the user's Google-Sheets rules) ─
# B3 ISINs embed the security type in the middle of the code
# (BRPETRACNPR4, BRBBSECDAM3, …) — matched by "contains", the same
# strategy the user's conditional-formatting rules use. ACNOR/ACNPR/
# ACNPA/ACNPB = the four share classes, CDAM = Certificado de Depósito
# de Ativos Monitorados (units). Colors mirror the ticker endings.
ISIN_TYPE_COLORS: dict[str, str] = {
    "ACNOR": "#ca8a04",   # Ação Ordinária (ON)              (yellow)
    "ACNPR": "#16a34a",   # Ação Preferencial (PN)            (green)
    "ACNPA": "#7c3aed",   # Ação Classe A (PNA)               (violet)
    "ACNPB": "#be185d",   # Ação Classe B (PNB)               (rose)
    "CDAM": "#0369a1",    # Cert. de Depósito de Ativos Monit. (sky — units)
    "UNT": "#0369a1",     # Unit (new ISIN form — BRBPACUNT006) (sky)
    "BDR": "#ea580c",     # Brazilian Depositary Receipt        (orange)
    "CTF": "#0d9488",     # ETF — fundo de índice (BRBOVACTF003) (teal)
    "PA": "#7c3aed",      # Preferencial A, new format (BRRAIZA01PA3) (violet)
}

# ISIN type code → PT-BR label (tooltips on the ISIN pills).
ISIN_TYPE_LABELS: dict[str, str] = {
    "ACNOR": "ACNOR — Ação Ordinária (ON)",
    "ACNPR": "ACNPR — Ação Preferencial (PN)",
    "ACNPA": "ACNPA — Ação Classe A (PNA)",
    "ACNPB": "ACNPB — Ação Classe B (PNB)",
    "CDAM": "CDAM — Certificado de Depósito de Ativos Monitorados (Unit)",
    "UNT": "UNT — Unit (Units de ações)",
    "BDR": "BDR — Brazilian Depositary Receipt",
    "CTF": "CTF — Fundo negociado em bolsa (ETF)",
    "PA": "PA — Preferencial Classe A (formato novo de ISIN)",
}

# Fallback rotation for values outside the vocabularies: a stable hash
# picks a hue so an unseen value still gets a consistent color.
_FALLBACK_HUES = ["#0ea5e9", "#8b5cf6", "#f97316", "#14b8a6", "#e11d48",
                  "#65a30d", "#a16207", "#9333ea", "#475569", "#c026d3"]


def _fallback_color(value: Any, hues: list[str] = None) -> str:
    h = hues or _FALLBACK_HUES
    s = (value or "").strip().lower()
    return h[sum(ord(c) for c in s) % len(h)]


# ── Public helpers ────────────────────────────────────────────────────────

def cargo_color(cargo: Any) -> str:
    """Stable pill color for a Tipo_Cargo value (vocabulary + fallback)."""
    c = (cargo or "").strip()
    return CARGO_COLORS.get(c) or _fallback_color(c)


def tipo_color(tipo: Any) -> str:
    """Stable pill color for a Tipo_Movimentacao value.

    Vocabulary first; then semantic prefixes (any "Compra*" leans
    green, any "Venda*" leans red — "Compra"/"Venda" plain forms and
    future variants); then the stable-hash fallback.
    """
    t = (tipo or "").strip()
    hit = TIPO_COLORS.get(t)
    if hit:
        return hit
    low = t.lower()
    if low.startswith("compra"):
        return "#16a34a"
    if low.startswith("venda"):
        return "#dc2626"
    return _fallback_color(t)


def ativo_color(ativo: Any) -> str:
    """Stable pill color for a Tipo_Ativo value (Movimentações' Ativo).

    Vocabulary first (case-insensitive — CVM CSVs carry "AÇÕES" but
    older datasets may carry "Ações"/"PN"); then semantic prefixes
    ("Opção de Compra*" leans green, "Opção de Venda*" leans red,
    any "Ação*"/"ON"/"PN"/"UNIT" share form leans teal, "Debênture*"
    leans sky); then the stable-hash fallback.
    """
    a = (ativo or "").strip()
    hit = ATIVO_COLORS.get(a.upper())
    if hit:
        return hit
    up = a.upper()
    if up.startswith("OPÇÃO DE COMPRA") or up.startswith("OPCAO DE COMPRA"):
        return "#16a34a"
    if up.startswith("OPÇÃO DE VENDA") or up.startswith("OPCAO DE VENDA"):
        return "#dc2626"
    if up.startswith("AÇÃO") or up.startswith("ACAO"):
        return "#0d9488"
    if "DEBÊNTURE" in up or "DEBENTURE" in up:
        return "#0369a1"
    return _fallback_color(a)


def ticker_suffix(ticker: Any) -> str:
    """The scheme KEY for a B3 ticker: its numeric ending, or "BDR".

    "PETR4" -> "4", "KLBN11" -> "11", "XPBR31" -> "BDR" (any 31-39
    ending is a BDR), "IBOV" -> "" (no ending -> fallback color).
    """
    t = (ticker or "").strip().upper()
    digits = ""
    for ch in reversed(t):
        if ch.isdigit():
            digits = ch + digits
        else:
            break
    if not digits:
        return ""
    if digits in TICKER_SUFFIX_COLORS:
        return digits
    if digits.isdigit() and BDR_ENDING_MIN <= int(digits) <= BDR_ENDING_MAX:
        return "BDR"
    return digits


def ticker_suffix_color(ticker: Any) -> str:
    """Stable pill color for a B3 ticker (by its ending + fallback)."""
    key = ticker_suffix(ticker)
    hit = TICKER_SUFFIX_COLORS.get(key)
    if hit:
        return hit
    return _fallback_color(str(ticker or "").strip().upper())


def ticker_suffix_label(ticker: Any) -> str:
    """PT-BR label for a ticker's ending ("" when none)."""
    return TICKER_SUFFIX_LABELS.get(ticker_suffix(ticker), "")


def isin_type(isin: Any) -> str:
    """The scheme KEY for an ISIN: the embedded security-type code.

    Matched by "contains" (BRPETRACNPR4 contains "ACNPR") — the same
    strategy as the user's conditional-formatting rules. [v1.28.6 fix 1]
    The share-class codes (ACNOR/ACNPR/ACNPA/ACNPB) win over the
    security-form codes (CDAM/UNT/BDR/CTF), and the new-format "PA"
    class marker (BRRAIZA01PA3 — RAIZ55) matches when the ISIN ENDS
    with "PA" + one digit. "" when the ISIN carries no known code.
    """
    s = (isin or "").strip().upper()
    if not s:
        return ""
    for code in ("ACNOR", "ACNPR", "ACNPA", "ACNPB",
                 "CDAM", "UNT", "BDR", "CTF"):
        if code in s:
            return code
    # New-format ISINs (BRRAIZA01PA3): the share-class marker "PA"
    # sits at the tail, immediately before the final check digit.
    if len(s) >= 3 and s[-3:-1] == "PA" and s[-1].isdigit():
        return "PA"
    return ""


def isin_type_color(isin: Any) -> str:
    """Stable pill color for an ISIN (by its type code + fallback)."""
    hit = ISIN_TYPE_COLORS.get(isin_type(isin))
    if hit:
        return hit
    return _fallback_color(str(isin or "").strip().upper())


def isin_type_label(isin: Any) -> str:
    """PT-BR label for an ISIN's type code ("" when none)."""
    return ISIN_TYPE_LABELS.get(isin_type(isin), "")


__all__ = [
    "CARGO_COLORS", "TIPO_COLORS", "ATIVO_COLORS",
    "TICKER_SUFFIX_COLORS", "TICKER_SUFFIX_LABELS",
    "ISIN_TYPE_COLORS", "ISIN_TYPE_LABELS",
    "cargo_color", "tipo_color", "ativo_color",
    "ticker_suffix", "ticker_suffix_color", "ticker_suffix_label",
    "isin_type", "isin_type_color", "isin_type_label",
]
