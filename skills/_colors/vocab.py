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
  - SGMT_NAME_COLORS / MKT_NAME_COLORS / SCTY_CTGY_COLORS + their
    *_color()/_label() helpers — the B3 instrument vocabulary (NEW
    v2.0.2 — the Instrumento B3 pills: SgmtNm, MktNm, SctyCtgyNm)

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

import re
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
    # [v2.2.1.9] the market-suffix LETTERS (the user's T/F rule) —
    # TICKER_SUFFIX_LABELS carries their PT-BR tooltips.
    "TERMO": "#b45309",   # amber-700 — T · a termo (EQUITY FORWARD)
    "ODDLOT": "#f59e0b",  # amber-500 — F · mercado fracionário (odd lot)
    # [v2.2.1.10] deepseek 3 — THE REST OF THE DOCUMENTED MARKET
    # LETTERS (issuer_root_of already strips "FMQDE" — the repo's own
    # documented suffix set): D = direitos de subscrição (rights),
    # E = recibos (receipts), M/Q = block-trading lot units. Each
    # paints its FAMILY hue (the same single hue the Extra per-sub
    # tables ride) so a PETR4D on the Busca pane never reads as green
    # PN — the letter names the KIND, the class under it never matters.
    "RIGHTS": "#9333ea",   # purple-600 — D · direito de subscrição
    "RECEIPT": "#0891b2",  # cyan-600   — E · recibo (receipt)
    "BLOCK": "#475569",    # slate-600  — M/Q · block trading lot
}

# Ending → PT-BR label (tooltips on the ticker pills).
TICKER_SUFFIX_LABELS: dict[str, str] = {
    "3": "ON — Ação Ordinária",
    "4": "PN — Ação Preferencial",
    "5": "PNA — Preferencial Classe A",
    "6": "PNB — Preferencial Classe B",
    "11": "UNIT — Units / FIIs / ETFs",
    "BDR": "BDR — Brazilian Depositary Receipts",
    # [v2.2.1.9] THE GLOBAL MARKET-SUFFIX LETTERS (the user's rule:
    # "if it ends with T its termo, same for fractions if it ends
    # with F its ODD LOT" — one hue per instrument KIND, the 3/4/11
    # class under the letter never matters).
    "TERMO": "T — Termo (EQUITY FORWARD — o contrato a termo da classe)",
    "ODDLOT": "F — Fracionário (odd lot — o mercado fracionário da classe)",
    # [v2.2.1.10] deepseek 3 — the D/E and M/Q letters join the
    # documented set (one hue per KIND, the family's own).
    "RIGHTS": "D — Direito de subscrição (rights — a família dos direitos)",
    "RECEIPT": "E — Recibo (receipt — a família dos recibos)",
    "BLOCK": "M/Q — Block trading (lote negociado em bloco)",
}

# [v2.2.1.9] THE GLOBAL T/F LETTER RULES — the market-suffix letters
# ride the ticker pill EVERYWHERE now (the user's ask: "apply this
# color scheme to termo columns … apply those colors for global
# ticker color schemes"): a root+digits+T symbol is a TERMO contract
# (PETR4T) and a root+digits+F is the ODD-LOT (fracionário) listing
# of the class (PETR4F). One hue per KIND — the user's report was
# "all termo tickers have the same color, doesnt matter if its 3 or
# 4 or whatever".
TERMO_COLOR = "#b45309"       # amber-700 — T · a termo
ODD_LOT_COLOR = "#f59e0b"     # amber-500 — F · mercado fracionário

# The stock-future month shades (the user's ask: "you can add
# different shades of lets say orange to current month, then next
# and next, its always a set of current and + 1 and + 2 bases on the
# letter on ticker") — d = the future's month vs the CURRENT month
# (the month letter + YY digits on the ticker), d 0→3+ dark→light.
FUT_MONTH_SHADES: list[str] = ["#9a3412", "#c2410c", "#ea580c",
                               "#f97316"]

# [v2.2.1.9] THE EXTRA-FAMILY SINGLE HUES (one color per family, the
# user's ask: "column ticker, all that is receipts uses same color
# for ticker, if its F just add a different shade and it surpasses
# the rule F its ODD LOT") — the per-sub tables paint every ticker
# with the family hue; the F variant (a different SHADE of the same
# family) SURPASSES the global odd-lot rule (an odd-lot receipt reads
# "an odd-lot receipt", not "an odd-lot share").
FAMILY_TICKER_COLORS: dict[str, dict[str, str]] = {
    "receipts":      {"base": "#0891b2", "f": "#155e75"},   # cyan
    "rights":        {"base": "#9333ea", "f": "#6b21a8"},   # purple
    "warrants":      {"base": "#db2777", "f": "#9d174d"},       # pink
    "block_trading": {"base": "#475569", "f": "#334155"},   # slate
    "termo":         {"base": TERMO_COLOR},                   # amber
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

# ── B3 instrument vocabulary (NEW v2.0.2 — the user's Google-Sheets rules) ─
# The three Instrumento B3 fields of the company header (B3's instruments.db
# reference columns): MktNm (Mercado), SctyCtgyNm (Categoria) and SgmtNm
# (Segmento B3). The user's Sheets colors (upload/SgmtNm.png, MktNm.png,
# SctyCtgyNm.png) are Google-Sheets fills — translated to the pill style's
# medium-strong hues (the ticker/ISIN precedent: the 8%-alpha background
# stays visible and the text stays readable), keeping each map's own rainbow
# ordering. Anything outside a vocabulary gets the stable hash fallback.

# SgmtNm — the B3 segment (upload/SgmtNm.png: CASH brick red → ODD LOT coral
# → Equity Block pink → EQUITY FORWARD orange → FINANCIAL yellow →
# AGRIBUSINESS green → FORWARD teal → METAL sky → EQUITY CALL violet →
# EQUITY PUT orchid → ETF PRIMARY MARKET white).
SGMT_NAME_COLORS: dict[str, str] = {
    "CASH": "#c0392b",                  # mercado à vista (dinheiro)
    "ODD LOT": "#d65c5c",              # mercado fracionário
    "EQUITY BLOCK TRADING LOT": "#cc6f6f",  # bloco de equidades
    "EQUITY FORWARD": "#d97706",       # termo de ações
    "FINANCIAL": "#ca8a04",            # financeiro
    "AGRIBUSINESS": "#65a30d",          # agroindústria
    "FORWARD": "#0891b2",              # termo
    "METAL": "#0369a1",                # metal
    "EQUITY CALL": "#7c3aed",          # call de ações
    "EQUITY PUT": "#be185d",            # put de ações
    "ETF PRIMARY MARKET": "#64748b",   # mercado primário de ETF (neutro)
}

SGMT_NAME_LABELS: dict[str, str] = {
    "CASH": "CASH — Mercado à vista (dinheiro)",
    "ODD LOT": "ODD LOT — Mercado fracionário",
    "EQUITY BLOCK TRADING LOT": "Equity Block Trading Lot — Bloco de negociações de equidades",
    "EQUITY FORWARD": "EQUITY FORWARD — Termo de ações",
    "FINANCIAL": "FINANCIAL — Financeiro",
    "AGRIBUSINESS": "AGRIBUSINESS — Agroindústria",
    "FORWARD": "FORWARD — Termo",
    "METAL": "METAL — Metal",
    "EQUITY CALL": "EQUITY CALL — Call de ações",
    "EQUITY PUT": "EQUITY PUT — Put de ações",
    "ETF PRIMARY MARKET": "ETF Primary Market — Mercado primário de ETF",
}

# MktNm — the B3 market (upload/MktNm.png: the red → orange → yellow → green
# → cyan → blue → purple → magenta rainbow, EQUITY-CASH the dark-red anchor).
MKT_NAME_COLORS: dict[str, str] = {
    "EQUITY-CASH": "#991b1b",       # ações à vista (vermelho escuro)
    "EQUITY-DERIVATE": "#dc2626",  # ações — derivativos
    "FUTURE": "#ea580c",           # futuro
    "OPTIONS ON FUTURE": "#ca8a04",  # opções sobre futuro
    "OPTIONS ON SPOT": "#16a34a",   # opções sobre à vista
    "METAL": "#0891b2",            # metal
    "SPOT": "#2563eb",             # à vista
    "FORWARD": "#7c3aed",          # termo
    "FIXED INCOME": "#c026d3",     # renda fixa
}

MKT_NAME_LABELS: dict[str, str] = {
    "EQUITY-CASH": "Equity-Cash — Ações à vista",
    "EQUITY-DERIVATE": "Equity-Derivate — Ações (derivativos)",
    "FUTURE": "FUTURE — Futuro",
    "OPTIONS ON FUTURE": "Options on Future — Opções sobre futuro",
    "OPTIONS ON SPOT": "Options on Spot — Opções sobre à vista",
    "METAL": "METAL — Metal",
    "SPOT": "SPOT — À vista",
    "FORWARD": "FORWARD — Termo",
    "FIXED INCOME": "Fixed Income — Renda fixa",
}

# SctyCtgyNm — the B3 security category (upload/SctyCtgyNm.png: the 22-rule
# salmon → pink → peach → yellow → sage → green → lavender → steel → violet
# → sky → periwinkle → teal → gold → coral → raspberry rainbow).
SCTY_CTGY_COLORS: dict[str, str] = {
    "FUNDS": "#f43f5e",
    "SHARES": "#f472b6",
    "BDR": "#fb923c",
    "COMMON EQUITIES": "#facc15",
    "RECEIPTS": "#a3e635",
    "ETF FOREIGN INDEX": "#4ade80",
    "UNIT": "#2dd4bf",
    "RIGHTS": "#38bdf8",
    "WARRANT": "#818cf8",
    "STOCK FUTURE": "#f87171",
    "ROLLOVER": "#e879f9",
    "ETF EQUITIES": "#a78bfa",
    "INDEX": "#60a5fa",
    "FORWARD RATE": "#7dd3fc",
    "FORWARD POINTS": "#5eead4",
    "FORW/FUT GOLD": "#86efac",
    "FX SWAP": "#fde047",
    "VOLATILITY": "#fdba74",
    "OPTION ON EQUITIES": "#fb7185",
    "OPTION ON INDEX": "#ef4444",
    "FIXED INCOME TRADABLE": "#b91c1c",
    "ETF PRIMARY MARKET": "#e11d48",
}

SCTY_CTGY_LABELS: dict[str, str] = {
    "FUNDS": "FUNDS — Fundos",
    "SHARES": "SHARES — Ações",
    "BDR": "BDR — Brazilian Depositary Receipt",
    "COMMON EQUITIES": "Common Equities — Ações (classe comum)",
    "RECEIPTS": "RECEIPTS — Recibos",
    "ETF FOREIGN INDEX": "ETF Foreign Index — ETF de índice estrangeiro",
    "UNIT": "UNIT — Units (ação + bônus de subscrição)",
    "RIGHTS": "RIGHTS — Direitos (subscrição)",
    "WARRANT": "WARRANT — Warrants",
    "STOCK FUTURE": "Stock Future — Futuro de ações",
    "ROLLOVER": "ROLLOVER — Rollover",
    "ETF EQUITIES": "ETF Equities — ETF de ações",
    "INDEX": "INDEX — Índice",
    "FORWARD RATE": "Forward Rate — Taxa a termo",
    "FORWARD POINTS": "Forward Points — Pontos a termo",
    "FORW/FUT GOLD": "Forw/Fut Gold — Termo/futuro de ouro",
    "FX SWAP": "FX Swap — Swap cambial",
    "VOLATILITY": "VOLATILITY — Volatilidade",
    "OPTION ON EQUITIES": "Option on Equities — Opção sobre ações",
    "OPTION ON INDEX": "Option on Index — Opção sobre índice",
    "FIXED INCOME TRADABLE": "Fixed Income Tradable — Renda fixa negociável",
    "ETF PRIMARY MARKET": "ETF Primary Market — Mercado primário de ETF",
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

    [v2.2.1.9] THE MARKET-SUFFIX LETTERS join the key FIRST: a symbol
    ending in T right after a digit is a TERMO contract (PETR4T) and
    one ending in F is the class's ODD-LOT listing (PETR4F) — one hue
    per KIND, whatever the 3/4/11 class under the letter is.

    [v2.2.1.10] deepseek 3 — D (rights) and E (receipts) join the
    set: a PETR4D used to fall through to the digit suffix and paint
    PN green on every global surface (the Busca pane, the watch
    table) — a rights symbol is its own KIND and paints the family
    hue. M/Q (the block-trading lot units) ride the same rule.
    """
    t = (ticker or "").strip().upper()
    if len(t) >= 2 and t[-2].isdigit():
        last = t[-1]
        if last == "T":
            return "TERMO"
        if last == "F":
            return "ODDLOT"
        if last == "D":
            return "RIGHTS"
        if last == "E":
            return "RECEIPT"
        if last in ("M", "Q"):
            return "BLOCK"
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


def isin_type_color_known(isin: Any) -> "str | None":
    """[v2.2.1.2] The CALM variant — a color ONLY when the ISIN carries a
    KNOWN type code (ACNOR/ACNPR/…/BDR/CTF/PA). The plain fallback above
    hashes the WHOLE ISIN, so the extra families' codes (a future's
    BRABEV380038, a receipt's BRABCBR21PR7, a right's BRBBDCD14OR9, a
    warrant's BRAZEVN01M14) each painted a DIFFERENT bright hue — a
    random rainbow the user's report called "strange for all extra
    pages". An unknown type now answers None: the caller renders the
    plain mono text, and the color stays meaningful (a known type
    paints; nothing else does)."""
    return ISIN_TYPE_COLORS.get(isin_type(isin)) or None


# the stock-future ticker shape (the [v2.2.1.2] vocab-side twin — the
# month-code table includes Z: December, the B3's own listing:
# F G H J K M N Q U V X Z).
_FUT_SHAPE_V2 = re.compile(
    r"^[A-Z]{3,6}[A-Z][FGHJKMNQUVXZ]\d{2}$")

# [v2.2.1.9] The month letters in calendar order (the shade walk's own
# table — F=Jan … Z=Dec, the B3's own symbology).
_FUT_MONTH_CODES = "FGHJKMNQUVXZ"


def issuer_root_of(ticker: Any) -> str:
    """[v2.2.1.2] The ISSUER root of an instrument ticker — strips the
    trailing digits AND the market-suffix letters (the odd-lot F, the
    block-lot M/Q, the direito D, the receipt E) that sit right after
    a digit: ABEVOQ26 → ABEV · AGXY3M → AGXY · BBDC1F → BBDC · GFSA15F
    → GFSA. A stock-future's own shape (ROOT + class-letter + month +
    YY — ABEVOQ26) carries the class letter BEFORE the month code, so
    the plain digit-strip alone would keep 'ABEVO'; the shape rule
    takes the whole last-4 block off (tk[:-4] = ABEV)."""
    t = (ticker or "").strip().upper()
    if not t:
        return ""
    # the stock-future shape: ROOT + ONE class letter + month + YY —
    # the issuer root is everything except the last 4 characters.
    if _FUT_SHAPE_V2.match(t):
        return t[:-4]
    t = t.rstrip("0123456789")
    # one market-suffix letter sitting right after a digit
    while len(t) > 1 and t[-1] in "FMQDE" and t[-2].isdigit():
        t = t[:-1].rstrip("0123456789")
    return t


def issuer_root_color(ticker: Any) -> str:
    """[v2.2.1.2] ONE HUE PER ISSUER FAMILY — the extra families'
    tickers (futures with month codes, odd-lot/block-lot suffixes) had
    no vocabulary suffix to paint, so the fallback hashed the WHOLE
    ticker and every row read a different bright hue. The root keys the
    color now: ABEVOQ26 · ABEVOU26 · ABEV3 all wear AMBEV's one hue, so
    a family reads as a family (the hash stays stable per issuer)."""
    root = issuer_root_of(ticker)
    if not root:
        return _fallback_color(str(ticker or "").strip().upper())
    return _fallback_color(root)


def ticker_suffix_color_known(ticker: Any) -> "str | None":
    """[v2.2.1.2] The CALM ticker variant — a color ONLY when the
    ticker's numeric suffix is a KNOWN class (3=ON · 4=PN · 11=unit ·
    BDR 31-39 …); AZEV3 paints the ON hue, AZEV11 the unit hue, and a
    root without a known suffix answers None (the caller renders the
    neutral text — never the whole-ticker hash rainbow).

    [v2.2.1.9] the T/F market letters are KNOWN kinds — PETR4T paints
    the termo hue and PETR4F the odd-lot one (the "it ends with T its
    termo / F its ODD LOT" global rule).
    [v2.2.1.10] the D/E/M/Q letters are known kinds too (deepseek 3
    — a rights D paints the rights family hue, never the class
    under it).
    """
    key = ticker_suffix(ticker)
    if key in ("TERMO", "ODDLOT", "RIGHTS", "RECEIPT", "BLOCK"):
        return TICKER_SUFFIX_COLORS[key]
    return TICKER_SUFFIX_COLORS.get(key) or None


def isin_type_label(isin: Any) -> str:
    """PT-BR label for an ISIN's type code ("" when none)."""
    return ISIN_TYPE_LABELS.get(isin_type(isin), "")


def _vocab_hit(value: Any, colors: dict[str, str]) -> str | None:
    """Case-insensitive vocabulary lookup (B3 reference values ship in
    mixed case — "Equity Block Trading Lot", "CASH", …)."""
    v = (value or "").strip()
    if not v:
        return None
    return colors.get(v) or colors.get(v.upper())


def sgmt_name_color(segment: Any) -> str:
    """Stable pill color for a B3 SgmtNm value (vocabulary + fallback)."""
    hit = _vocab_hit(segment, SGMT_NAME_COLORS)
    if hit:
        return hit
    return _fallback_color(str(segment or "").strip().upper())


def sgmt_name_label(segment: Any) -> str:
    """PT-BR label for a B3 SgmtNm value ("" when unknown)."""
    v = (segment or "").strip()
    return SGMT_NAME_LABELS.get(v) or SGMT_NAME_LABELS.get(v.upper(), "")


def mkt_name_color(market: Any) -> str:
    """Stable pill color for a B3 MktNm value (vocabulary + fallback)."""
    hit = _vocab_hit(market, MKT_NAME_COLORS)
    if hit:
        return hit
    return _fallback_color(str(market or "").strip().upper())


def mkt_name_label(market: Any) -> str:
    """PT-BR label for a B3 MktNm value ("" when unknown)."""
    v = (market or "").strip()
    return MKT_NAME_LABELS.get(v) or MKT_NAME_LABELS.get(v.upper(), "")


def scty_ctgy_color(category: Any) -> str:
    """Stable pill color for a B3 SctyCtgyNm value (vocab + fallback)."""
    hit = _vocab_hit(category, SCTY_CTGY_COLORS)
    if hit:
        return hit
    return _fallback_color(str(category or "").strip().upper())


def scty_ctgy_label(category: Any) -> str:
    """PT-BR label for a B3 SctyCtgyNm value ("" when unknown)."""
    v = (category or "").strip()
    return SCTY_CTGY_LABELS.get(v) or SCTY_CTGY_LABELS.get(v.upper(), "")


def future_month_shade(ticker: Any,
                       today: "tuple[int, int] | None" = None) -> "str | None":
    """[v2.2.1.9] The stock-future MONTH SHADE — the user's rule: "all
    that is future uses same color for ticker, you can add different
    shades of lets say orange to current month, then next and next,
    its always a set of current and + 1 and + 2 bases on the letter on
    ticker". Parses the ROOT+class+MONTH+YY shape (the same
    _FUT_SHAPE_V2 the issuer root rides), reads the month letter
    (F G H J K M N Q U V X Z) + the 2-digit year, computes the month
    distance vs TODAY (Brasília's clock — the market's own) and picks
    the orange ramp: d=0 darkest → d=3+ lightest. None when the symbol
    isn't a stock-future shape."""
    t = str(ticker or "").strip().upper()
    if not _FUT_SHAPE_V2.match(t):
        return None
    month = _FUT_MONTH_CODES.index(t[-3]) + 1
    try:
        year = 2000 + int(t[-2:])
    except ValueError:
        return None
    if today is None:
        # Brasília's clock (the market's own) — the stdlib zoneinfo read
        # keeps the one-way rule (agent trees never import webui; the
        # boundary suite pins it) and degrades to the host date.
        try:
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo as _ZI
            now = _dt.now(_ZI("America/Sao_Paulo"))
        except Exception:
            from datetime import date as _date
            now = _date.today()
        today = (now.year, now.month)
    d = (year * 12 + month) - (today[0] * 12 + today[1])
    if d < 0:
        d = 0
    return FUT_MONTH_SHADES[min(d, len(FUT_MONTH_SHADES) - 1)]


def family_ticker_color(ticker: Any, family: str) -> "str | None":
    """[v2.2.1.9] The EXTRA-FAMILY ticker hue — ONE color per family
    (the user's per-sub rules: "column ticker, all that is receipts
    uses same color for ticker" — receipts/rights/warrants/block
    trading/termo), the F-variant (a different SHADE of the same
    family) SURPASSING the global odd-lot rule, and the stock-futures'
    own month-shade ramp. None when the family paints nothing (the
    caller falls back to the regular scheme — e.g. after_hours'
    3/4/11)."""
    t = str(ticker or "").strip().upper()
    if family == "stock_futures":
        return future_month_shade(t)
    spec = FAMILY_TICKER_COLORS.get(family)
    if not spec:
        return None
    if (t.endswith("F") and len(t) >= 2 and t[-2].isdigit()
            and spec.get("f")):
        return spec["f"]
    return spec.get("base")


__all__ = [
    "CARGO_COLORS", "TIPO_COLORS", "ATIVO_COLORS",
    "TICKER_SUFFIX_COLORS", "TICKER_SUFFIX_LABELS",
    "ISIN_TYPE_COLORS", "ISIN_TYPE_LABELS",
    "SGMT_NAME_COLORS", "SGMT_NAME_LABELS",
    "MKT_NAME_COLORS", "MKT_NAME_LABELS",
    "SCTY_CTGY_COLORS", "SCTY_CTGY_LABELS",
    "cargo_color", "tipo_color", "ativo_color",
    "ticker_suffix", "ticker_suffix_color", "ticker_suffix_label",
    "isin_type", "isin_type_color", "isin_type_label",
    "sgmt_name_color", "sgmt_name_label",
    "mkt_name_color", "mkt_name_label",
    "scty_ctgy_color", "scty_ctgy_label",
    "TERMO_COLOR", "ODD_LOT_COLOR", "FUT_MONTH_SHADES",
    "FAMILY_TICKER_COLORS", "future_month_shade",
    "family_ticker_color", "ticker_suffix_color_known",
]
