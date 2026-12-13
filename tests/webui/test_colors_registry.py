"""tests/webui/test_colors_registry.py — the color-scheme registry area
(skills/_colors/*) + its app.js mirror.

The v1.28.6 registry round + its [fix 1] expansion:

  1. THE VOCAB REGISTRY — skills/_colors/vocab.py is the ONE home of the
     vocabulary color schemes: cargo/tipo (moved verbatim from insiders,
     the v1.26.1 tests keep passing), the ativo vocabulary (Ações,
     Debêntures, Opção de Compra/Venda, Outros…), the user's
     Google-Sheets ticker-ending rules (3 ON yellow · 4 PN green ·
     5 PNA violet · 6 PNB rose · 11 UNIT sky · 32-39 BDR orange) and
     the ISIN type codes (ACNOR/ACNPR/ACNPA/ACNPB/CDAM, matched by
     contains).
  2. THE CLIENT MIRROR — app.js's TK_SUFFIX_COLORS / ISIN_TYPE_COLORS
     dicts are identical to the Python ones (anti-drift: the JS literals
     are JSON-parseable so the tests read them straight from the file).
  3. [v1.28.6 fix 1] THE EXPANSION — the BDR ending range opened to
     31-39, the ISIN vocabulary grew (BDR / CTF / UNT by contains + the
     new-format PA class marker), and the proventos / eventos / DPA
     palettes landed (the user's exact pastel/hex sets).

Run:  python -m pytest tests/webui/test_colors_registry.py -v
"""
from __future__ import annotations

import json
import re

import pytest

from tests.webui.conftest import APP_JS  # noqa: F401


# ── 1. The vocab registry (skills/_colors/vocab.py) ─────────────────────────

def test_vocab_cargo_tipo_moved_verbatim():
    """The v1.26.1 cargo/tipo vocabularies now live in the registry —
    same keys, same colors (the re-export keeps old imports working)."""
    from skills._colors.vocab import CARGO_COLORS, TIPO_COLORS, cargo_color, tipo_color
    assert cargo_color("Diretor ou Vinculado") == "#0d9488"
    assert cargo_color("Controlador ou Vinculado") == "#7c3aed"
    assert tipo_color("Compra à vista") == "#16a34a"
    assert tipo_color("Venda à vista") == "#dc2626"
    # the old import path still resolves (tests + any caller)
    from webui.services.insiders import (  # noqa: F401
        CARGO_COLORS as _C, TIPO_COLORS as _T, cargo_color as _cc)
    assert _C is CARGO_COLORS and _T is TIPO_COLORS
    # the package re-exports them too
    from skills._colors import cargo_color as _pkg_cc, ATIVO_COLORS
    assert _pkg_cc is cargo_color and ATIVO_COLORS


def test_vocab_ticker_suffix_scheme():
    """The user's spreadsheet rules: one hue per ending, stable hash
    fallback for the rest (7, 8, 12, foreign…)."""
    from skills._colors.vocab import (
        ticker_suffix, ticker_suffix_color, ticker_suffix_label)
    assert ticker_suffix("PETR4") == "4"
    assert ticker_suffix_color("PETR4") == "#16a34a"      # PN green
    assert ticker_suffix_color("VALE3") == "#ca8a04"      # ON yellow
    assert ticker_suffix_color("KLBN11") == "#0369a1"     # UNIT sky
    assert ticker_suffix_color("TAEE11") == "#0369a1"
    assert ticker_suffix_color("CMIG4") == "#16a34a"
    assert ticker_suffix_color("ELET5") == "#7c3aed"      # PNA violet
    assert ticker_suffix_color("ELET6") == "#be185d"      # PNB rose
    assert ticker_suffix_color("AAPL34") == "#ea580c"     # BDR orange
    assert ticker_suffix_color("MSFT35") == "#ea580c"
    assert ticker_suffix("AAPL34") == "BDR"
    # labels carry the PT-BR class names (tooltips)
    assert ticker_suffix_label("PETR4") == "PN — Ação Preferencial"
    assert ticker_suffix_label("KLBN11") == "UNIT — Units / FIIs / ETFs"
    # unknown endings: stable fallback, never empty
    c1 = ticker_suffix_color("ODPV7")
    assert c1.startswith("#") and c1 == ticker_suffix_color("ODPV7")
    # case/whitespace tolerant
    assert ticker_suffix_color(" petr4 ") == "#16a34a"
    # B3's own ticker (the v1.28.6 regex fix) paints fine
    assert ticker_suffix_color("B3SA3") == "#ca8a04"


def test_vocab_isin_scheme():
    """The user's spreadsheet rules: the embedded security-type code
    picks the hue (contains-match, the same strategy), fallback else."""
    from skills._colors.vocab import isin_type, isin_type_color, isin_type_label
    assert isin_type("BRPETRACNPR4") == "ACNPR"
    assert isin_type_color("BRPETRACNPR4") == "#16a34a"   # PN green
    assert isin_type_color("BRPETRACNOR3") == "#ca8a04"   # ON yellow
    assert isin_type_color("BRBBSECDAM3") == "#0369a1"    # Unit sky
    assert isin_type_color("BRSIMHACNPA3") == "#7c3aed"   # Classe A violet
    assert isin_type_color("BRSIMHACNPB3") == "#be185d"   # Classe B rose
    assert "Ordinária" in isin_type_label("BRPETRACNOR3")
    # unknown ISIN → stable fallback (synthetic/legacy codes included)
    c = isin_type_color("BRPETR00000379")
    assert c.startswith("#") and c == isin_type_color("BRPETR00000379")
    assert isin_type("") == "" and isin_type(None) == ""


def test_vocab_ativo_scheme():
    """The Movimentações Ativo vocabulary: Ações teal, Debêntures sky,
    call green, put red, Outros slate — case-insensitive + prefixes."""
    from skills._colors.vocab import ativo_color
    assert ativo_color("AÇÕES") == "#0d9488"
    assert ativo_color("Ações") == "#0d9488"          # case-insensitive
    assert ativo_color("PN") == "#0d9488"             # share-class forms
    assert ativo_color("DEBÊNTURES") == "#0369a1"
    assert ativo_color("Debêntures Conversíveis") == "#0369a1"
    assert ativo_color("OPÇÃO DE COMPRA") == "#16a34a"
    assert ativo_color("Opção de Venda") == "#dc2626"
    assert ativo_color("OUTROS") == "#64748b"
    # unseen values → stable hash fallback (never empty)
    c = ativo_color("Títulos de Infraestrutura")
    assert c.startswith("#") and c == ativo_color("Títulos de Infraestrutura")


# ── 2. The client mirror (app.js) — anti-drift ──────────────────────────────

def _js_dict(name: str) -> dict:
    """Extract a JSON-parseable dict literal from app.js by name."""
    src = APP_JS.read_text(encoding="utf-8")
    m = re.search(r"var\s+" + name + r"\s*=\s*(\{[^;]+?\})\s*;", src, re.S)
    assert m, f"{name} not found in app.js"
    return json.loads(m.group(1))


def test_js_ticker_suffix_colors_mirror_python():
    """app.js's TK_SUFFIX_COLORS is EXACTLY the Python registry's dict —
    the anti-drift contract (both sides wear the same hues)."""
    from skills._colors.vocab import TICKER_SUFFIX_COLORS
    assert _js_dict("TK_SUFFIX_COLORS") == dict(TICKER_SUFFIX_COLORS)


def test_js_isin_type_colors_mirror_python():
    from skills._colors.vocab import ISIN_TYPE_COLORS
    assert _js_dict("ISIN_TYPE_COLORS") == dict(ISIN_TYPE_COLORS)


# ── 3. [v1.28.6 fix 1] the expansion ─────────────────────────────────────────

def test_bdr_ending_range_31_39():
    """XPBR31 opened the BDR range: every 31-39 ending is a BDR (orange),
    on BOTH sides (the Python registry and the app.js mirror)."""
    from skills._colors.vocab import ticker_suffix, ticker_suffix_color
    assert ticker_suffix("XPBR31") == "BDR"
    assert ticker_suffix_color("XPBR31") == "#ea580c"
    assert ticker_suffix_color("A1MD34") == "#ea580c"
    assert ticker_suffix_color("ROXO34") == "#ea580c"
    js = APP_JS.read_text(encoding="utf-8")
    assert "n >= 31 && n <= 39" in js


def test_isin_vocabulary_expansion():
    """The user's example list, verbatim: BDR / CTF (ETF) / UNT (unit) by
    contains + the new-format PA class marker at the tail."""
    from skills._colors.vocab import isin_type, isin_type_color
    # BDRs — the ISIN carries BDR
    assert isin_type("BRA1MDBDR002") == "BDR"
    assert isin_type("BRXPBRBDR001") == "BDR"
    assert isin_type("BRROXOBDR007") == "BDR"
    assert isin_type_color("BRA1MDBDR002") == "#ea580c"   # orange
    # ETFs — the ISIN carries CTF
    for etf in ("BRBOVACTF003", "BRSMALCTF002", "BRIVVBCTF001", "BRGOLDCTF015"):
        assert isin_type(etf) == "CTF", etf
    assert isin_type_color("BRBOVACTF003") == "#0d9488"   # teal
    # Units — UNT (new form) and CDAM (classic)
    assert isin_type("BRBPACUNT006") == "UNT"
    assert isin_type("BRKLBNCDAM18") == "CDAM"
    assert isin_type_color("BRBPACUNT006") == "#0369a1"   # sky
    assert isin_type_color("BRKLBNCDAM18") == "#0369a1"
    # The different case — RAIZ55's new-format ISIN ends PA+digit
    assert isin_type("BRRAIZA01PA3") == "PA"
    assert isin_type_color("BRRAIZA01PA3") == "#7c3aed"   # PNA violet
    # Share-class codes still WIN over form codes
    assert isin_type("BRPETRACNPR4") == "ACNPR"
    assert isin_type("BRPETRACNOR3") == "ACNOR"


def test_proventos_registry():
    """The user's proventos.png pastels — SOLID backgrounds, one per type
    (Dividendo peach · JCP pink · Rendimento mauve · Atualização
    Monetária lavender · Restituição gold), neutral fallback."""
    from skills._colors.proventos import (
        provento_colors, provento_color, provento_color_inline,
    )
    pal = provento_colors()
    assert pal["div"] == {"bg": "#F9CEA2", "color": "#5f3a13"}
    assert pal["jcp"] == {"bg": "#ECA6A6", "color": "#7c2d2d"}
    assert pal["rend"] == {"bg": "#DCB1C4", "color": "#6b3a6b"}
    assert pal["at_monetaria"] == {"bg": "#BFB3DA", "color": "#44357a"}
    assert pal["rest"] == {"bg": "#FFD96B", "color": "#7a5d00"}
    # fallback + inline form
    assert provento_color("nope")["bg"] == "#CCD5E1"
    assert provento_color_inline("jcp").startswith("background:#ECA6A6")


def test_eventos_registry():
    """The user's eventos_proventos.png set — dark solids + white text
    (Desdobramento green, Bonificação blue, Grupamento red, CIS magenta,
    Incorporação goldenrod, Restituição em ações indigo, Resgate teal)."""
    from skills._colors.eventos import evento_color
    assert evento_color("DESDOBRAMENTO") == {"bg": "#38761D", "color": "#ffffff"}
    assert evento_color("BONIFICACAO") == {"bg": "#1F6FE0", "color": "#ffffff"}
    assert evento_color("GRUPAMENTO") == {"bg": "#990000", "color": "#ffffff"}
    assert evento_color("CIS RED CAP") == {"bg": "#8E2060", "color": "#ffffff"}
    assert evento_color("INCORPORACAO") == {"bg": "#BF9000", "color": "#ffffff"}
    assert evento_color("REST CAP ACOES") == {"bg": "#3F3291", "color": "#ffffff"}
    assert evento_color("RESG TOTAL RV") == {"bg": "#0F608C", "color": "#ffffff"}
    # accent/case-insensitive variants + fallback
    assert evento_color("Bonificação")["bg"] == "#1F6FE0"
    assert evento_color("Redução de Capital")["bg"] == "#8E2060"
    assert evento_color("Evento Desconhecido")["bg"] == "#475569"


def test_dpa_palette_user_hexes():
    """The user's DPA.png exact hexes — salmon ≤0, cream, sage, then the
    blues darkening to vivid; white text from the 4-5 band up."""
    from skills._colors.dpa import dpa_range_color
    assert dpa_range_color(0.0)["bg"] == "#E19696"
    assert dpa_range_color(0.10)["bg"] == "#FCEFC7"
    assert dpa_range_color(0.20)["bg"] == "#CDE3CC"
    assert dpa_range_color(0.50)["bg"] == "#C8D6F5"
    assert dpa_range_color(1.50)["bg"] == "#93B1E8"
    assert dpa_range_color(2.50)["bg"] == "#4E86D8"
    assert dpa_range_color(3.50)["bg"] == "#3A7DD8"
    assert dpa_range_color(4.50)["bg"] == "#3172D9"
    assert dpa_range_color(4.50)["color"] == "#fff"
    assert dpa_range_color(5.50)["bg"] == "#1747C4"
    assert dpa_range_color(8.00)["bg"] == "#0A1EE8"
    assert dpa_range_color(None)["bg"] == ""


# ── 5. [v1.28.8] the fundamentalist schemes (payout · divyield ·
#    profitability — the user's three new Google-Sheets palettes) ────────────

def test_payout_scheme_user_bands():
    """The Dividend_payout.png scheme: strong red <= 0 (the data red
    flag), pink->cream->sage through the 0-1 corridor, blues > 1."""
    from skills._colors.payout import payout_range_color, payout_range_label
    assert payout_range_color(-0.01) == {"bg": "#CC0000", "color": "#fff",
                                         "range": "X \u2264 0 \u2014 Sem distribui\u00e7\u00e3o"}
    assert payout_range_color(0.0)["bg"] == "#CC0000"     # 0 = distributes nothing
    assert payout_range_color(0.10)["bg"] == "#F4CCCC"
    assert payout_range_color(0.30)["bg"] == "#FFF2CC"
    assert payout_range_color(0.60)["bg"] == "#D9EAD3"
    assert payout_range_color(0.90)["bg"] == "#C9DAF8"
    assert payout_range_color(1.50)["bg"] == "#A4C2F4"
    assert payout_range_color(3.00)["bg"] == "#6D9EEB"
    assert payout_range_color(6.00) == {"bg": "#3C78D8", "color": "#fff",
                                        "range": "X > 5,00 \u2014 Insustent\u00e1vel"}
    # boundaries are half-open (lo < X <= hi) — 0.25 sits in the SECOND band
    assert payout_range_color(0.25)["bg"] == "#F4CCCC"
    assert payout_range_label(0.25) == "0 < X \u2264 0,25 \u2014 Baixa"
    assert payout_range_color(None)["bg"] == ""


def test_divyield_scheme_gold_ladder_and_green_sweet_spot():
    """The Dividend_yield.png scheme: salmon <= 1%, the gold ladder
    3-5%, the GREEN 7.5-10% sweet spot, then the suspicious blues."""
    from skills._colors.divyield import divyield_range_color, divyield_range_label
    assert divyield_range_color(0.005)["bg"] == "#EA9999"
    assert divyield_range_color(0.015)["bg"] == "#F4CCCC"
    assert divyield_range_color(0.025)["bg"] == "#FFF2CC"
    assert divyield_range_color(0.035)["bg"] == "#FFE599"
    assert divyield_range_color(0.045)["bg"] == "#FFD966"
    assert divyield_range_color(0.06)["bg"] == "#D9EAD3"
    # the sweet spot — the ONLY green in the whole family
    sweet = divyield_range_color(0.08)
    assert sweet == {"bg": "#6AA84F", "color": "#000",
                     "range": "0,075 < X \u2264 0,10 \u2014 Muito bom"}
    assert divyield_range_color(0.15)["bg"] == "#C9DAF8"
    assert divyield_range_color(0.25)["bg"] == "#A4C2F4"
    assert divyield_range_color(0.35)["bg"] == "#6D9EEB"
    assert divyield_range_color(0.45) == {"bg": "#3C78D8", "color": "#fff",
                                          "range": "X > 0,40 \u2014 Raro, cuidado"}
    assert divyield_range_label(0.10) == "0,075 < X \u2264 0,10 \u2014 Muito bom"
    assert divyield_range_color(None)["bg"] == ""


def test_profitability_scheme_blue_ladder_red_closer():
    """The ROIC-ROE-ROA.png scheme: salmon <= 0, the corridor to 40%,
    strong/dark blue 40-100%, then PURE RED > 100% — 'too good to be
    true' (tiny equity base / one-off / data problem), never 'most
    awesome'. Black text on pure red (5.25:1 beats white's 4.0:1)."""
    from skills._colors.profitability import (profitability_range_color,
                                              profitability_range_label)
    assert profitability_range_color(-0.05)["bg"] == "#EA9999"
    assert profitability_range_color(0.0)["bg"] == "#EA9999"
    assert profitability_range_color(0.03)["bg"] == "#FFF2CC"
    assert profitability_range_color(0.08)["bg"] == "#D9EAD3"
    assert profitability_range_color(0.15)["bg"] == "#C9DAF8"
    assert profitability_range_color(0.25)["bg"] == "#A4C2F4"
    assert profitability_range_color(0.35)["bg"] == "#6D9EEB"
    assert profitability_range_color(0.45) == {"bg": "#3C78D8", "color": "#fff",
                                               "range": "0,40 < X \u2264 0,50 \u2014 Excelente"}
    assert profitability_range_color(0.80) == {"bg": "#1155CC", "color": "#fff",
                                               "range": "0,50 < X \u2264 1,00 \u2014 Excepcional"}
    alarm = profitability_range_color(1.20)
    assert alarm == {"bg": "#FF0000", "color": "#000", "range": "X > 1,00 \u2014 Suspeito"}
    assert profitability_range_label(0.80) == "0,50 < X \u2264 1,00 \u2014 Excepcional"
    assert profitability_range_color(None)["bg"] == ""


def test_fundamentalist_schemes_share_the_dpa_family_bands():
    """Compatibility with upload/DPA.png — the user's ask. All three
    new schemes reuse the SAME Google-Sheets pastel family the DPA
    reference uses (cream #FFF2CC, sage #D9EAD3, the C9DAF8/A4C2F4/
    6D9EEB/3C78D8 blues), so the webui reads as ONE color language;
    each scheme's accents (payout's strong red, yield's golds + green,
    profitability's pure-red closer) don't collide with DPA's look."""
    from skills._colors.payout import ALL_RANGES as PAYOUT
    from skills._colors.divyield import ALL_RANGES as DIVYIELD
    from skills._colors.profitability import ALL_RANGES as PROFIT
    family = {"#FFF2CC", "#D9EAD3", "#C9DAF8", "#A4C2F4", "#6D9EEB", "#3C78D8"}
    for scheme in (PAYOUT, DIVYIELD, PROFIT):
        bgs = {bg for (_lbl, bg, _tc) in scheme}
        assert bgs & family, "every scheme shares the DPA family bands"
    # the DPA salmon opener is shared by yield + profitability
    assert "#EA9999" in {bg for (_l, bg, _t) in DIVYIELD}
    assert "#EA9999" in {bg for (_l, bg, _t) in PROFIT}
    # each scheme's own accents stay unique
    assert {bg for (_l, bg, _t) in PAYOUT} >= {"#CC0000", "#F4CCCC"}
    assert {bg for (_l, bg, _t) in DIVYIELD} >= {"#FFE599", "#FFD966", "#6AA84F"}
    assert {bg for (_l, bg, _t) in PROFIT} >= {"#1155CC", "#FF0000"}


def test_fundamentalist_distributions_cover_every_range():
    """The distribution helpers count into ALL ranges (even empty)."""
    from skills._colors.payout import payout_distribution
    from skills._colors.divyield import divyield_distribution
    from skills._colors.profitability import profitability_distribution
    d = payout_distribution([0.10, 0.12, 6.0, None, "x"])
    assert len(d) == 8
    assert sum(b["count"] for b in d) == 3
    assert d[0]["count"] == 0                      # nothing <= 0
    # 0.10 and 0.12 share the pink band; 6.0 is in the strong-blue tail
    assert d[1]["count"] == 2
    assert d[7]["count"] == 1
    assert len(divyield_distribution([])) == 11
    assert len(profitability_distribution([0.5])) == 9
    assert sum(b["count"] for b in profitability_distribution([0.5])) == 1


def test_app_js_renders_range_chips():
    """Anti-drift: app.js carries the row.chips rendering (the
    fundamentalist rows' cells) + the mediana chip fill — the client
    end of the skills/_colors payload."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "row.chips && row.chips[i] && row.chips[i].bg" in js
    assert "m.chip && m.chip.bg" in js
    assert "dpa-chip" in js


def test_app_js_colors_direction_glyphs():
    """[v1.28.9] Every table's direction glyphs wear the app's own
    semantics: ▲ val-pos (green), ▼ val-neg (red), = val-zero (the default text
color since v2.0.20 — the amber moved out) —
    exact-glyph cells only (the Focus Comp. columns), inside valNumHtml
    so every table/two_column/ratio_grid value path gets it."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "if (t === '▲') return '<span class=\"val-pos\">▲</span>'" in js
    assert "if (t === '▼') return '<span class=\"val-neg\">▼</span>'" in js
    assert "if (t === '=') return '<span class=\"val-zero\">=</span>'" in js
    css = APP_JS.parent.joinpath("..", "css", "app.css").resolve(). \
        read_text(encoding="utf-8")
    assert ".val-pos { color: var(--color-success)" in css
    assert ".val-neg { color: var(--color-danger)" in css
    # [v2.0.20] a zero reads the DEFAULT text color (the user's ask —
    # "no need to 0,00 to be yellow"), not the amber warning.
    assert ".val-zero { color: var(--color-text)" in css
    assert ".val-zero { color: var(--color-warning)" not in css


# ── 6. [WebUI v2.0.3] the multiples family (the five uploaded sheets:
#    pl-psr · p_vp-p_ev-p_divida_bruta-p_ativos-p_passivos ·
#    vpa-p_ebit-p_ebitda-ev_ebit-ev_ebitda · dl_ebit-dl_ebitda · lpa) ──────

def test_pl_psr_scheme_hill():
    """upload/pl-psr.png — the HILL: the 5-10 blue top, sage shoulders,
    creme tails, pink closer (very low = the value-trap warning, not a
    bargain)."""
    from skills._colors.multiples import pl_psr_range_color, pl_psr_range_label
    assert pl_psr_range_color(-1.0)["bg"] == "#E69999"      # prejuízo
    assert pl_psr_range_color(0.0)["bg"] == "#E69999"      # 0 = sem lucro
    assert pl_psr_range_color(0.5)["bg"] == "#FCE8B2"      # muito baixo
    assert pl_psr_range_color(3.0)["bg"] == "#C6E0B4"     # barato
    assert pl_psr_range_color(8.0) == {"bg": "#B6CFF7", "color": "#000",
                                        "range": "5 < X ≤ 10 — Faixa de valor"}
    assert pl_psr_range_color(15.0)["bg"] == "#C6E0B4"    # razoável
    assert pl_psr_range_color(25.0)["bg"] == "#FCE8B2"    # caro
    assert pl_psr_range_color(40.0) == {"bg": "#F4C7C3", "color": "#000",
                                        "range": "X > 30 — Muito caro"}
    assert pl_psr_range_label(8.0) == "5 < X ≤ 10 — Faixa de valor"
    assert pl_psr_range_color(None)["bg"] == ""


def test_pvp_scheme_hill():
    """upload/p_vp-p_ev-p_divida_bruta-p_ativos-p_passivos.png — the
    hill tops at 2-3 (the fair-value band), red negative opener, pink
    closer at >= 6."""
    from skills._colors.multiples import pvp_range_color
    assert pvp_range_color(-0.5)["bg"] == "#E06666"
    assert pvp_range_color(0.0)["bg"] == "#E06666"
    assert pvp_range_color(0.9)["bg"] == "#FCE8B2"
    assert pvp_range_color(1.5)["bg"] == "#C6E3B5"
    assert pvp_range_color(2.5) == {"bg": "#B6CFF5", "color": "#000",
                                    "range": "2 < X ≤ 3 — Faixa de valor"}
    assert pvp_range_color(3.5)["bg"] == "#C6E3B5"
    assert pvp_range_color(5.0)["bg"] == "#FCE8B2"
    assert pvp_range_color(9.0) == {"bg": "#E8B9BC", "color": "#000",
                                    "range": "X > 6 — Muito caro"}
    assert pvp_range_color(None)["bg"] == ""


def test_ebit_ebitda_scheme_hill():
    """upload/vpa-p_ebit-p_ebitda-ev_ebit-ev_ebitda.png — the hill tops
    at 4-6 (the operating-multiple corridor); VPA rides it too (kept as
    drawn — the absolute-value caveat is recorded in the module)."""
    from skills._colors.multiples import ebit_ebitda_range_color
    assert ebit_ebitda_range_color(-1.0)["bg"] == "#E08B8B"
    assert ebit_ebitda_range_color(0.0)["bg"] == "#E08B8B"
    assert ebit_ebitda_range_color(1.5)["bg"] == "#FCE8B2"
    assert ebit_ebitda_range_color(3.0)["bg"] == "#C6E2B5"
    assert ebit_ebitda_range_color(5.0) == {"bg": "#C9D7F8", "color": "#000",
                                            "range": "4 < X ≤ 6 — Faixa de valor"}
    assert ebit_ebitda_range_color(7.0)["bg"] == "#C6E2B5"
    assert ebit_ebitda_range_color(9.0)["bg"] == "#FCE8B2"
    assert ebit_ebitda_range_color(15.0) == {"bg": "#F4C7C3", "color": "#000",
                                             "range": "X > 10 — Muito caro"}
    assert ebit_ebitda_range_color(None)["bg"] == ""


def test_dl_ebitda_scheme_monotonic():
    """upload/dl_ebit-dl_ebitda.png — monotonic (lower = better): blue
    0-1.5, sage 1.5-3.5, creme 3.5-5.5, pink closer."""
    from skills._colors.multiples import dl_ebitda_range_color
    assert dl_ebitda_range_color(-0.5)["bg"] == "#E58B8B"
    assert dl_ebitda_range_color(0.0)["bg"] == "#E58B8B"  # X ≤ 0 — negativo
    assert dl_ebitda_range_color(1.0) == {"bg": "#C6DBF5", "color": "#000",
                                           "range": "0 < X ≤ 1,5 — Baixa alavancagem"}
    assert dl_ebitda_range_color(2.0)["bg"] == "#CDE5CB"
    assert dl_ebitda_range_color(4.0)["bg"] == "#FCEFC7"
    assert dl_ebitda_range_color(8.0) == {"bg": "#F2C7C9", "color": "#000",
                                          "range": "X > 5,5 — Endividado"}
    assert dl_ebitda_range_color(None)["bg"] == ""


def test_lpa_scheme_monotonic():
    """upload/lpa.png — monotonic (higher = better): red prejuízo opener,
    pink, creme, sage, blue >= 2 closer."""
    from skills._colors.multiples import lpa_range_color
    assert lpa_range_color(-0.5)["bg"] == "#E57373"
    assert lpa_range_color(0.0)["bg"] == "#E57373"
    assert lpa_range_color(0.3)["bg"] == "#F4C7C3"
    assert lpa_range_color(0.8)["bg"] == "#FCEFC7"
    assert lpa_range_color(1.5)["bg"] == "#C6E0B4"
    assert lpa_range_color(13.4) == {"bg": "#C9DAF8", "color": "#000",
                                     "range": "X > 2,00 — Excelente"}
    assert lpa_range_color(None)["bg"] == ""


def test_multiples_router_covers_every_family_key():
    """The key router: every key of the five families routes to its
    ladder; keys outside (D/E, roe, dpa) render no chip; the growth/CAGR
    keys route to the margins ladder; [v2.0.4] the four completion
    ladders (P/CG · P/FCO · P/FCF · RPA/rps) route too; [v2.0.5] the
    EV subtab's two (EV/Sales · EV/FCF) joined the router."""
    from skills._colors.multiples import (
        multiples_chip, growth_chip, scheme_for_key, is_growth_key,
        pl_psr_range_color, pvp_range_color, ebit_ebitda_range_color,
        dl_ebitda_range_color, lpa_range_color,
        p_cg_range_color, p_fco_range_color, p_fcf_range_color,
        rpa_range_color, ev_sales_range_color, ev_fcf_range_color,
    )
    assert scheme_for_key("p_l") is pl_psr_range_color
    assert scheme_for_key("psr") is pl_psr_range_color
    for k in ("p_vpa", "p_ev", "p_db", "apa", "ppa", "dbpa"):
        assert scheme_for_key(k) is pvp_range_color, k
    # [WebUI v2.0.4] P/RB — PSR's gross sibling on the pl-psr family
    assert scheme_for_key("rbpa") is pl_psr_range_color
    for k in ("vpa", "p_ebit", "p_ebitda", "ev_ebit", "ev_ebitda"):
        assert scheme_for_key(k) is ebit_ebitda_range_color, k
    for k in ("dl_ebit", "net_debt_ebit", "net_debt_ebitda",
              "divida_liquida_ebitda"):
        assert scheme_for_key(k) is dl_ebitda_range_color, k
    assert scheme_for_key("lpa") is lpa_range_color
    # [WebUI v2.0.4] the completion round's four
    assert scheme_for_key("p_cg") is p_cg_range_color
    assert scheme_for_key("cgpa") is p_cg_range_color
    assert scheme_for_key("p_fco") is p_fco_range_color
    assert scheme_for_key("p_fcf") is p_fcf_range_color
    assert scheme_for_key("rps") is rpa_range_color
    # [WebUI v2.0.5] the EV subtab's two
    assert scheme_for_key("ev_sales") is ev_sales_range_color
    assert scheme_for_key("ev_fcf") is ev_fcf_range_color
    # outside the families — no chip
    for k in ("debt_equity", "roe", "dpa",
              "quick_ratio", "current_ratio", "cash_ratio"):
        assert multiples_chip(k, 5.0) is None, k
    # NaN / None / bool safety
    assert multiples_chip("p_l", None) is None
    assert multiples_chip("p_l", float("nan")) is None
    assert multiples_chip("p_l", True) is None
    # [WebUI v2.0.4] the four ladders' bands (the hills + the RPA scale)
    assert p_fco_range_color(6.7)["bg"] == "#B6CFF7"       # 6–10 blue top
    assert p_fco_range_color(30.0)["bg"] == "#F4C7C3"     # >25 pink tail
    assert p_fcf_range_color(12.4)["bg"] == "#B6CFF7"      # 10–20 blue top
    assert p_fcf_range_color(45.0)["bg"] == "#F4C7C3"      # >40 pink tail
    assert p_cg_range_color(7.0)["bg"] == "#B6CFF7"        # the sheet's 5–10
    assert p_cg_range_color(0.0)["bg"] == "#E69999"        # ≤0 salmon
    assert rpa_range_color(63.10)["bg"] == "#C9DAF8"       # >60 blue
    assert rpa_range_color(0.0)["bg"] == "#E57373"         # ≤0 red
    # growth/CAGR keys → the margins ladder (receita, resultado bruto,
    # lucro líquido — every horizon; NOT ebitda growth)
    for k in ("revenue_growth_3m", "revenue_growth_1y", "revenue_growth_5y",
              "gross_profit_growth_3m", "net_income_growth_1y",
              "revenue_cagr_3m", "revenue_cagr_1y", "revenue_cagr_5y",
              "gross_profit_cagr_5y", "earnings_cagr_3m", "earnings_cagr_1y",
              "earnings_cagr_5y"):
        assert is_growth_key(k), k
        assert growth_chip(k, 0.05) is not None, k
    for k in ("ebitda_growth_1y", "ebitda_cagr_5y", "roe", "lpa", ""):
        assert not is_growth_key(k), k
    assert growth_chip("ebitda_growth_1y", 0.05) is None
    # the margins ladder semantics (a fraction rides the 4 bands)
    assert growth_chip("revenue_cagr_5y", 0.0557)["bg"] == "#FCE8B2"
    assert growth_chip("net_income_growth_1y", 0.25)["bg"] == "#BFD4F2"
    assert growth_chip("gross_profit_cagr_3m", -0.02)["bg"] == "#F4A7A3"


def test_multiples_distributions_cover_every_range():
    """The distribution helpers count into ALL ranges (even empty)."""
    from skills._colors.multiples import (
        pl_psr_distribution, pvp_distribution, ebit_ebitda_distribution,
        dl_ebitda_distribution, lpa_distribution,
        p_cg_distribution, p_fco_distribution, p_fcf_distribution,
        rpa_distribution,
    )
    assert len(pl_psr_distribution([])) == 7
    assert len(pvp_distribution([])) == 7
    assert len(ebit_ebitda_distribution([])) == 7
    assert len(dl_ebitda_distribution([])) == 5
    assert len(lpa_distribution([])) == 5
    # [WebUI v2.0.4] the completion round's four
    assert len(p_cg_distribution([])) == 7   # the sheet's P/L-shaped hill
    assert len(p_fco_distribution([])) == 7
    assert len(p_fcf_distribution([])) == 7
    assert len(rpa_distribution([])) == 5     # the LPA-shaped scale
    d = pl_psr_distribution([8.0, 9.0, 40.0, None, "x", -1.0])
    assert sum(b["count"] for b in d) == 4
    assert d[3]["count"] == 2   # the 5-10 blue top
    assert d[6]["count"] == 1   # the pink closer
    assert d[0]["count"] == 1   # the salmon opener


def test_liquidity_scheme_bands():
    """[WebUI v2.0.4] The uploaded liquidity ladder (upload/liquidez
    corrente- liquide imediata.png — D12:D13 covers Corrente + Imediata,
    the user's ask adds Seca): 4 bands, the 1,0 floor reads pink, the
    1,5–2 corridor sage, >2 blue; the chip helper is NaN-safe."""
    from skills._colors.liquidity import (
        liquidity_range_color, liquidity_range_label, liquidity_distribution,
        liquidity_chip, LIQUIDITY_KEYS, ALL_RANGES,
    )
    assert LIQUIDITY_KEYS == {"current_ratio", "quick_ratio", "cash_ratio"}
    assert len(ALL_RANGES) == 4
    # the sheet's bands, verbatim
    assert liquidity_range_color(1.0) == {
        "bg": "#F2C7C9", "color": "#000", "range": "X ≤ 1 — Crítica"}
    assert liquidity_range_color(1.2)["bg"] == "#FCEFC7"    # 1–1,5 creme
    assert liquidity_range_color(1.75)["bg"] == "#CDE5CB"   # 1,5–2 sage
    assert liquidity_range_color(2.5)["bg"] == "#C6DBF5"    # >2 blue
    # the boundaries are half-open (lo < X ≤ hi]
    assert liquidity_range_color(1.0001)["bg"] == "#FCEFC7"
    assert liquidity_range_color(1.5)["bg"] == "#FCEFC7"
    assert liquidity_range_color(2.0)["bg"] == "#CDE5CB"
    # PETR4's read (corrente 1,00 pink · imediata 0,12 pink)
    assert liquidity_range_label(1.00) == "X ≤ 1 — Crítica"
    assert liquidity_range_label(0.1173) == "X ≤ 1 — Crítica"
    # the distribution covers all 4 bands; the chip is NaN-safe
    assert len(liquidity_distribution([])) == 4
    d = liquidity_distribution([1.0, 0.5, 2.2, None, "x"])
    assert d[0]["count"] == 2
    assert d[3]["count"] == 1
    assert liquidity_chip(None) is None
    assert liquidity_chip(float("nan")) is None
    assert liquidity_chip(True) is None
    assert liquidity_chip(1.8)["bg"] == "#CDE5CB"


# ── [WebUI v2.0.5] The EV subtab's two designed hills ───────────────────────

def test_ev_sales_ev_fcf_scheme_hills():
    """EV/Sales tops at 1–3 (the metric's own "cheap if < 1" note — the
    hill the P/L ladder's 5–10 could never give PSR's sibling) · EV/FCF
    tops at 10–20 with the note's >25 tail; the router chips both keys."""
    from skills._colors.multiples import (
        ev_sales_range_color, ev_fcf_range_color,
        ev_sales_distribution, ev_fcf_distribution,
        multiples_range_color, multiples_chip,
    )
    assert ev_sales_range_color(1.5) == {
        "bg": "#B6CFF5", "color": "#000", "range": "1 < X ≤ 3 — Faixa de valor"}
    assert ev_sales_range_color(0.7)["bg"] == "#C6E3B5"   # 0,5–1 sage
    assert ev_sales_range_color(-0.5)["bg"] == "#E06666"  # negative EV
    assert ev_sales_range_color(6.0)["bg"] == "#FCE8B2"   # 5–8 creme Caro
    assert ev_fcf_range_color(15.0)["range"] == "10 < X ≤ 20 — Faixa de valor"
    assert ev_fcf_range_color(5.0)["bg"] == "#C6E0B4"     # 2–10 sage Barato
    assert ev_fcf_range_color(28.0)["bg"] == "#FCE8B2"    # 25–35 creme Caro
    assert ev_fcf_range_color(0.0)["bg"] == "#E69999"    # X ≤ 0 — FCF negativo
    assert ev_fcf_range_color(0.5)["bg"] == "#FCE8B2"    # 0–2 desconfie
    # the boundaries are half-open (lo < X ≤ hi]
    assert ev_sales_range_color(3.0)["bg"] == "#B6CFF5"   # the inclusive edge
    assert ev_fcf_range_color(20.0)["bg"] == "#B6CFF7"    # the inclusive edge
    # the router grew the two keys (the EV table + all_metrics ride it)
    assert multiples_range_color("ev_sales", 2.0)["bg"] == "#B6CFF5"
    assert multiples_range_color("ev_fcf", 12.0)["bg"] == "#B6CFF7"
    assert multiples_chip("ev_sales", None) is None
    assert len(ev_sales_distribution([])) == 7
    assert len(ev_fcf_distribution([])) == 7


# ── [WebUI v2.0.5] The per-share R$ ladders (the Per-share table round) ──────

def test_pershare_scheme_ladders_and_router():
    """The Per-share Values (R$) table's Valor column round: CGPA the
    p_capital_giro.png hill VERBATIM (bands + colors, the labels read
    the stock-value form) · RBPA the RPA shape scaled · DBPA/PPA
    monotonic down · APA the RPA shape one octave up. The router reads
    the TRUE per-share value — never the P/ multiple the same keys
    carry in the ratios dict."""
    from skills._colors.pershare import (
        rbpa_ps_range_color, cgpa_ps_range_color, dbpa_ps_range_color,
        apa_ps_range_color, ppa_ps_range_color,
        pershare_range_color, pershare_chip, PERSHARE_KEYS,
        CGPA_PS_RANGES,
    )
    assert PERSHARE_KEYS == {"rbpa", "cgpa", "dbpa", "apa", "ppa"}
    # CGPA — the uploaded sheet's 7-band hill, verbatim bands + colors
    # (the ≤0 opener catches the exactly-zero giro — no cushion at all)
    assert len(CGPA_PS_RANGES) == 7
    assert cgpa_ps_range_color(0.0)["bg"] == "#E69999"    # X ≤ 0 salmon
    assert cgpa_ps_range_color(0.5)["bg"] == "#FCE8B2"    # 0–1 creme
    assert cgpa_ps_range_color(3.0)["bg"] == "#C6E0B4"   # 1–5 sage
    assert cgpa_ps_range_color(7.5)["bg"] == "#B6CFF7"    # 5–10 BLUE top
    assert cgpa_ps_range_color(15.07)["range"] == "10 < X ≤ 20 — Razoável"
    assert cgpa_ps_range_color(-1.0)["range"] == "X ≤ 0 — Giro negativo"
    # the designed siblings (PETR4's own post-split magnitudes)
    assert rbpa_ps_range_color(24.46)["range"] == "15 < X ≤ 30 — Bom"
    assert dbpa_ps_range_color(28.04)["bg"] == "#FCEFC7"  # 20–35 creme Atenção
    assert apa_ps_range_color(129.92)["bg"] == "#C9DAF8"  # >80 blue
    assert ppa_ps_range_color(71.99)["bg"] == "#F2C7C9"   # >45 pink
    # the router + NaN-safety
    assert pershare_range_color("cgpa", 7.5)["bg"] == "#B6CFF7"
    assert pershare_range_color("lpa", 13.4)["bg"] == ""   # not a ps key
    assert pershare_chip("rbpa", None) is None
    assert pershare_chip("dbpa", float("nan")) is None
    assert pershare_chip("apa", 50.0)["bg"] == "#C6E0B4"   # 40–80 sage Bom


# ── [WebUI v2.0.5] The leverage + market-risk family ────────────────────────

def test_leverage_scheme_ladders_and_router():
    """The Alavancagem round: Dívida/PL + FCO/Dívida (the user's ask) +
    the spotted siblings Multiplicador · Cobertura de Juros · COE ·
    Beta — each on its metric's own registry note (PETR4's synced
    values hand-checked)."""
    from skills._colors.leverage import (
        debt_equity_range_color, cash_flow_to_debt_range_color,
        financial_leverage_range_color, interest_coverage_range_color,
        coe_range_color, beta_range_color,
        leverage_range_color, leverage_chip, LEVERAGE_KEYS,
    )
    assert LEVERAGE_KEYS == {"debt_equity", "gross_debt_equity",
                             "cash_flow_to_debt", "financial_leverage",
                             "interest_coverage", "coe", "beta"}
    # the metric's own notes, PETR4's values
    assert debt_equity_range_color(0.48) == {
        "bg": "#C6DBF5", "color": "#000", "range": "X ≤ 0,5 — Baixa"}
    assert debt_equity_range_color(0.9)["bg"] == "#CDE5CB"    # 0,5–1,5 sage
    assert debt_equity_range_color(3.5)["bg"] == "#F2C7C9"    # >2,5 pink
    assert cash_flow_to_debt_range_color(0.602)["range"] == "X > 0,30 — Forte"
    assert cash_flow_to_debt_range_color(0.07)["bg"] == "#FCEFC7"  # apertada
    assert cash_flow_to_debt_range_color(-0.1)["bg"] == "#E58B8B"  # FCO neg
    assert financial_leverage_range_color(2.23)["range"] == \
        "1,5 < X ≤ 3 — Moderada"
    assert financial_leverage_range_color(-1.0)["range"] == "X ≤ 0 — PL negativo"
    assert interest_coverage_range_color(22.7)["range"] == "X > 20 — Forte"
    assert interest_coverage_range_color(0.8)["range"] == \
        "X ≤ 1 — Não cobre os juros"
    assert coe_range_color(0.10)["range"] == "0,08 < X ≤ 0,12 — Típico"
    assert beta_range_color(1.53)["range"] == "X > 1,5 — Muito agressivo"
    assert beta_range_color(0.5)["bg"] == "#C6DBF5"          # defensivo
    # the router (gross_debt_equity rides debt_equity's ladder) + safety
    assert leverage_range_color("gross_debt_equity", 0.48)["bg"] == "#C6DBF5"
    assert leverage_range_color("p_l", 8.0)["bg"] == ""      # not its family
    assert leverage_chip("coe", None) is None
    assert leverage_chip("beta", float("nan")) is None
    assert leverage_chip("beta", True) is None


# ── [WebUI v2.0.5] The efficiency family (the Giros round) ───────────────────

def test_efficiency_scheme_ladders_and_router():
    """The Índices de Eficiência round — every ladder on its metric's
    own registry note; CapEx/Receita reads the NEGATIVE fraction (the
    metric's own sign convention)."""
    from skills._colors.efficiency import (
        asset_turnover_range_color, inventory_turnover_range_color,
        receivables_turnover_range_color, fixed_asset_turnover_range_color,
        capex_revenue_range_color,
        efficiency_range_color, efficiency_chip, EFFICIENCY_KEYS,
    )
    assert EFFICIENCY_KEYS == {"asset_turnover", "inventory_turnover",
                               "receivables_turnover",
                               "fixed_asset_turnover", "capex_revenue"}
    # the notes' reads
    assert asset_turnover_range_color(0.48)["range"] == "0,3 < X ≤ 0,5 — Baixo"
    assert asset_turnover_range_color(1.4)["bg"] == "#C6DBF5"   # >1 blue
    assert inventory_turnover_range_color(6.0)["bg"] == "#FCEFC7"
    assert receivables_turnover_range_color(14.0)["bg"] == "#C6DBF5"  # >12
    assert fixed_asset_turnover_range_color(1.6)["bg"] == "#FCEFC7"
    # CapEx/Receita — NEGATIVE values, ascending band list
    assert capex_revenue_range_color(-0.15) == {
        "bg": "#CDE5CB", "color": "#000",
        "range": "-0,20 < X ≤ -0,05 — Moderado"}
    assert capex_revenue_range_color(-0.45)["bg"] == "#F2C7C9"  # muito pesado
    assert capex_revenue_range_color(-0.02)["bg"] == "#C6DBF5"  # leve
    # the router + NaN-safety
    assert efficiency_range_color("asset_turnover", 2.0)["bg"] == "#C6DBF5"
    assert efficiency_range_color("p_l", 8.0)["bg"] == ""  # not its family
    assert efficiency_chip("capex_revenue", None) is None
    assert efficiency_chip("asset_turnover", float("nan")) is None
    assert efficiency_chip("capex_revenue", True) is None


# ── [WebUI v2.0.7] the MACRO family ladders (inflação + juros + poupança) ───
# upload/mes-igpm_ipca_inpc.png + upload/acumulado_12m-igpm_ipca_inpc.png —
# the user's two inflation sheets, VERBATIM (12 bands each), plus the
# juros ladder (the accumulated sheet's edges reading rate levels) and
# the poupança own scheme (yield is income — its OWN monotonic-up
# ladder, not the inflation semantics).

def test_inflation_sheets_verbatim():
    """The two uploaded sheets band-for-band: hexes + verdict words,
    the boundary convention (lo < X ≤ hi, first match wins)."""
    from skills._colors.inflation import (
        _MES, _ACUM, _pt, _label, inflation_mes_range_color,
        inflation_acum_range_color,
    )
    assert len(_MES) == 12 and len(_ACUM) == 12
    # monthly — the sheet's own hexes (VLM-read verbatim)
    assert [b[2] for b in _MES] == [
        "#E8B4B0", "#1F4EBE", "#5B7FDB", "#9FB6EC", "#3A7A2A",
        "#7CBB6A", "#C7DFC2", "#FFEE00", "#E3B733", "#E7DCA8",
        "#F2EBCD", "#EE1111",
    ]
    # accumulated 12m — the sheet's own hexes
    assert [b[2] for b in _ACUM] == [
        "#D9A0A0", "#1148C8", "#5B8BE0", "#CDD2F0", "#2E7D1E",
        "#7CB96A", "#D6E8D0", "#F5F500", "#B89B0A", "#F7D354",
        "#FAF0C8", "#F70D0D",
    ]
    # the verdict words ride every band
    assert [b[4] for b in _MES] == [
        "Deflação", "Quase zero", "Muito baixa", "Baixa", "Na meta",
        "Saudável", "Normal", "Elevada", "Acima do normal", "Alta",
        "No limite", "Muito alta",
    ]
    # boundary semantics (the sheets' own rule order): X < 0 salmon,
    # the ZERO itself in band 2 (Google-Sheets "between 0 and 0,1"),
    # first match wins on the shared edges (0,1 rides band 2)
    assert inflation_mes_range_color(-0.32)["bg"] == "#E8B4B0"   # deflation
    assert inflation_mes_range_color(0.0) == {
        "bg": "#1F4EBE", "color": "#fff", "range": "0 ≤ X ≤ 0,1 — Quase zero"}
    assert inflation_mes_range_color(0.1)["bg"] == "#1F4EBE"     # 0,1 → band 2
    assert inflation_mes_range_color(0.33) == {
        "bg": "#3A7A2A", "color": "#fff",
        "range": "0,3 < X ≤ 0,4 — Na meta"}                      # target pace
    assert inflation_mes_range_color(2.73)["bg"] == "#EE1111"    # IGP-M spike
    assert inflation_acum_range_color(4.63) == {
        "bg": "#2E7D1E", "color": "#fff",
        "range": "3,6 < X ≤ 4,8 — Na meta"}
    assert inflation_acum_range_color(-2.66)["bg"] == "#D9A0A0"
    assert inflation_mes_range_color(None) == {"bg": "", "color": "", "range": "-"}
    # the edges format PT-BR (0,1 … 1,0 / 1,2 … 12,0)
    assert _pt(0.1) == "0,1" and _pt(12.0) == "12,0" and _pt(0.0) == "0"
    assert _label(_MES[4]) == "0,3 < X ≤ 0,4 — Na meta"


def test_inflation_sheets_math_1_to_12_months_match():
    """THE USER'S CHECK — "the math from 1 to 12 months match": every
    accumulated edge is exactly 12x the monthly one, so an N-month YTD
    reads the monthly edges x N (months=12 == the sheet verbatim,
    months=1 == the monthly edges, the labels rebuilt from the scaled
    edges — never the 12-month ones)."""
    from skills._colors.inflation import (
        _MES, _ACUM, inflation_acum_range_color,
        inflation_acum_range_label, inflation_mes_range_color,
    )
    for m_band, a_band in zip(_MES, _ACUM):
        if m_band[0] is None:
            assert a_band[0] is None
            continue
        assert a_band[0] == pytest.approx(12.0 * m_band[0], abs=1e-12)
    for m_band, a_band in zip(_MES, _ACUM):
        if m_band[1] is None:
            assert a_band[1] is None
        else:
            assert a_band[1] == pytest.approx(12.0 * m_band[1], abs=1e-12)
    # months=12 is the sheet itself
    assert inflation_acum_range_color(6.26)["range"] == "6,0 < X ≤ 7,2 — Normal"
    # a March YTD of 1.92 (0.64/month pace) reads "Elevada" on the
    # 3-month edges — the SAME verdict a 7.7% 12m would read at 12
    assert inflation_acum_range_label(1.92, months=3) == "1,8 < X ≤ 2,1 — Elevada"
    assert inflation_acum_range_label(7.70, months=12) == "7,2 < X ≤ 8,4 — Elevada"
    # months=1 == the monthly sheet's edges (the two sheets' HUES are
    # their own — slightly different greens — but the EDGES and verdicts
    # are the same ladder)
    assert inflation_acum_range_label(0.33, months=1) == "0,3 < X ≤ 0,4 — Na meta"
    from skills._colors.inflation import _scaled
    one = _scaled(_ACUM, 1)
    for one_band, mes_band in zip(one, _MES):
        assert one_band[0] == pytest.approx(mes_band[0], abs=1e-9)
        assert one_band[1] == pytest.approx(mes_band[1], abs=1e-9)
    # nonsense months clamp to 12 (the sheet's own window)
    assert inflation_acum_range_label(4.63, months=0) == "3,6 < X ≤ 4,8 — Na meta"


def test_juros_ladder_reads_rate_levels_as_stance():
    """The user's proposal ("i think same color scheme can be applied to
    juros as selic and cdi as well") — the accumulated sheet's EDGES on
    rate LEVELS with juros' own stance words; the fairness verdict
    recorded in the module (blues = the 2020-21 trough, greens = the
    neutral corridor, reds = the double-digit cycles)."""
    from skills._colors.juros import (
        _RANGES, juros_range_color, juros_range_label, juros_distribution,
    )
    assert len(_RANGES) == 12
    # same edges as the inflation accumulated sheet (the same-scheme ask)
    from skills._colors.inflation import _ACUM
    assert [b[:2] for b in _RANGES] == [b[:2] for b in _ACUM]
    # the stance words
    assert [b[4] for b in _RANGES] == [
        "Negativa", "Quase zero", "Muito baixa", "Muito baixa", "Baixa",
        "Baixa", "Neutra", "Moderada", "Moderada", "Elevada", "Elevada",
        "Muito elevada",
    ]
    # the real reads: 2020-21's 2% trough, the neutral corridor, the
    # current restrictive cycle
    assert juros_range_color(1.90)["range"] == "1,2 < X ≤ 2,4 — Muito baixa"
    assert juros_range_color(6.50)["range"] == "6,0 < X ≤ 7,2 — Neutra"
    assert juros_range_color(13.65) == {
        "bg": "#F70D0D", "color": "#fff",
        "range": "X > 12,0 — Muito elevada"}
    assert juros_range_color(None) == {"bg": "", "color": "", "range": "-"}
    dist = juros_distribution([1.9, 6.5, 13.65, 13.65])
    assert sum(d["count"] for d in dist) == 4
    assert [d["count"] for d in dist] == [0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 2]
    assert juros_range_label(4.50) == "3,6 < X ≤ 4,8 — Baixa"


def test_poupanca_own_monotonic_up_scheme():
    """The user's ask ("not sure if the same can be applied to savings,
    check and if not create its own color scheme") — CHECKED: no (the
    inflation semantics read a yield backwards — income is higher =
    better). Its OWN house-hue monotonic-up ladder: salmon quase nada →
    creme baixo → sage normal/bom → blue cheia."""
    from skills._colors.poupanca import (
        _MES, _ACUM, poupanca_mes_range_color, poupanca_acum_range_color,
        poupanca_mes_range_label, poupanca_acum_range_label,
        poupanca_mes_distribution,
    )
    # monotonic-up hue order — the last band is the blue "cheia"
    assert _MES[0][2] == "#F4A7A3" and _MES[-1][2] == "#BFD4F2"
    assert _ACUM[0][2] == "#F4A7A3" and _ACUM[-1][2] == "#BFD4F2"
    # the real reads: the 2020-21 floor, the current cycle, the max
    assert poupanca_mes_range_color(0.12)["range"] == "X ≤ 0,15 — Quase nada"
    assert poupanca_mes_range_color(0.67) == {
        "bg": "#CDE7C9", "color": "#000",
        "range": "0,6 < X ≤ 0,7 — Bom"}
    assert poupanca_mes_range_color(0.76)["range"] == "X > 0,7 — Cheia"
    assert poupanca_acum_range_color(7.94)["range"] == "6,5 < X ≤ 8,0 — Bom"
    assert poupanca_acum_range_color(0.51)["range"] == "X ≤ 1,0 — Quase nada"
    # the YTD ladder scales by the year's own depth (mar/2026 1.94 →
    # the 3-month edges, never the 12-month ones)
    assert poupanca_acum_range_label(1.94, months=3) == "1,625 < X ≤ 2,0 — Bom"
    assert poupanca_acum_range_label(1.94) == "1,0 < X ≤ 3,0 — Muito baixo"
    dist = poupanca_mes_distribution([0.12, 0.67, 0.67, None])
    assert sum(d["count"] for d in dist) == 3
    assert dist[0]["count"] == 1 and dist[4]["count"] == 2


def test_app_js_renders_the_color_box_header():
    """[v2.0.7] the generic table renderer accepts {box, tooltip, text?}
    column dicts — the COLOR-BOX header (the Ações Evolução bands): a
    one-hex or multi-hex `box` (a gradient strip), the range in the
    tooltip, and its own .th-arrow span so the sort never clobbers it."""
    js = APP_JS.read_text(encoding="utf-8")
    assert "th-color-box" in js
    assert "linear-gradient(90deg," in js
    # the sort arrow rides its own span (the legacy textContent rewrite
    # would clobber the box strip)
    assert "querySelector('.th-arrow')" in js


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.11] THE DISSOLUTION ROUND — the v2.0.8 ladder edge-alignment test
# (claude's float-dust finding) moves here, into its ONE topical home.
# ═════════════════════════════════════════════════════════════════════════════


def test_scaled_edges_match_the_monthly_ladder_at_one_month():
    """0.1 at months=1 sits EXACTLY on the monthly edge — the float dust
    (1.2 * 1/12 = 0.09999…) used to push it one band off (claude's
    finding). The two sheets' COLORS differ by design ("notice there is
    difference between monthly and acumulated") — what must align is
    the RANGE: the edge lands in the SAME band of each ladder, never
    one band up."""
    from skills._colors.inflation import (
        inflation_acum_range_color, inflation_mes_range_color)
    m = inflation_mes_range_color(0.1)
    a = inflation_acum_range_color(0.1, 1)
    assert m["range"] == "0 ≤ X ≤ 0,1 — Quase zero"      # the monthly read
    assert a["range"] == m["range"]                        # aligned, not #5B7FDB
    # the same edge-alignment fix on the poupança ladder (0.25/0.5/0.75
    # were the three values the float dust pushed one band up). The two
    # ladders' edges differ BY DESIGN (the accumulated sheet's own), so
    # what must hold is the VERDICT word at each edge — never the next
    # band up.
    from skills._colors.poupanca import (
        poupanca_acum_range_color, poupanca_mes_range_color)
    for edge, verdict in ((0.25, "Muito baixo"), (0.5, "Normal"),
                          (0.75, "Cheia")):
        m = poupanca_mes_range_color(edge)["range"]
        a = poupanca_acum_range_color(edge, 1)["range"]
        assert m.split(" — ")[-1] == verdict, (edge, m)
        assert a.split(" — ")[-1] == verdict, (edge, a)


# ═════════════════════════════════════════════════════════════════════════════
# [v2.0.12] THE BDR OVERFLOW BINS (qwen's roadmap item — the price palette's
# own section in the registry's topical home)
# ═════════════════════════════════════════════════════════════════════════════


def test_price_palette_bdr_overflow_bins():
    """[v2.0.12] "BDRs trade far above the native palette's top band
    (MELI34 reads the same color as a R$ 100 stock)": the old X ≥ 300
    tail was ONE pale-ice bin — every BDR painted identically no
    matter the price. The tail is now 5 explicit bins (300–500 keeps
    the pale ice, then a VIOLET gradient — a different hue than the
    blue family, so a BDR never masquerades as a native high ticket)."""
    from skills._colors.price import (
        ALL_RANGES, _RANGES, price_distribution, price_range_color)
    assert len(_RANGES) == 26 and len(ALL_RANGES) == 26
    # the native bands are unchanged (PETR4-style prices read as before)
    assert price_range_color(38.0)["bg"] == "#c8e6c9"
    assert price_range_color(400.0)["bg"] == "#dbeafe"
    # the BDR ladder — violet, graduated, a DIFFERENT hue than #dbeafe
    assert price_range_color(800.0) == {          # MELI34-ish
        "bg": "#6d28d9", "color": "#fff",
        "range": "500 ≤ X < 1.000 — BDR"}
    assert price_range_color(1500.0)["bg"] == "#8b5cf6"
    assert price_range_color(3000.0)["bg"] == "#c4b5fd"
    assert price_range_color(8000.0) == {
        "bg": "#ede9fe", "color": "#000",
        "range": "X ≥ 5.000 — BDR extrema"}
    # no BDR bin ever shares a color with the native blue family
    native = {c for c in ("#1e3a8a", "#2563eb", "#3b82f6", "#60a5fa",
                          "#93c5fd", "#bfdbfe", "#dbeafe")}
    bdr = {"#6d28d9", "#8b5cf6", "#c4b5fd", "#ede9fe"}
    assert not (native & bdr)
    # the distribution carries all 26 bins, BDR tail included
    d = price_distribution([800.0, 3000.0])
    assert len(d) == 26
    assert [b["range"] for b in d if b["count"]] == [
        "500 ≤ X < 1.000 — BDR", "2.500 ≤ X < 5.000 — BDR muito alta"]


def test_tr_scheme_monotonic_up_yield_ladder():
    """[v2.0.13] The TR's own 8-band ladder (the user's ask: a color
    scheme for the TR, analyzed on how the series behaves): it is a
    YIELD (the poupança formula's own base), so it reads the poupança
    family's monotonic-UP direction — the zero floor era (the
    max(0,·) formula parked the TR at 0,0000 in the ultra-loose
    2020-21) salmon, the low-Selic creme, the 0,5+TR rule's sage
    zone, the 2011-12 tail + the 90s blues."""
    from skills._colors.tr import (
        ALL_RANGES, _RANGES, tr_distribution, tr_range_color,
        tr_range_label)
    assert len(_RANGES) == 8 and len(ALL_RANGES) == 8
    # the zero floor + the modern regimes. [v2.0.14] Each hue-family
    # pair reads TWO lightness steps (deepseek 9 + claude 7: the
    # v2.0.13 pairs shared one bg, so "Zerada" and "Quase nada" painted
    # identical salmon and only the label differed) — the LOWER band of
    # each pair is one step deeper, the hue walk keeps its story.
    assert tr_range_color(0.0) == {
        "bg": "#E08E8A", "color": "#000",
        "range": "X ≤ 0,01 — Zerada"}
    assert tr_range_color(0.03)["bg"] == "#F4A7A3"      # Quase nada
    assert tr_range_color(0.07)["bg"] == "#FADC90"      # Muito baixa
    assert tr_range_color(0.12)["bg"] == "#FCE8B2"      # Baixa
    assert tr_range_color(0.17) == {                    # the classic
        "bg": "#BDDDB6", "color": "#000",               # 0,5% + TR zone
        "range": "0,15 < X ≤ 0,18 — Normal"}
    assert tr_range_color(0.19)["bg"] == "#CDE7C9"      # Generosa
    assert tr_range_color(0.26)["bg"] == "#BFD4F2"      # the 2011-12 tail
    assert tr_range_color(2.5) == {                    # the 90s
        "bg": "#A9C6EA", "color": "#000",
        "range": "X > 0,30 — Muito alta"}
    # [v2.0.14] the pairs are DISTINGUISHABLE — no two adjacent bands
    # share a bg (the deepseek 9 / claude 7 finding), and the 8 bgs are
    # all distinct.
    bgs = [b[2] for b in _RANGES]
    assert len(set(bgs)) == 8
    # boundaries are half-open (lo < X <= hi) — 0.05 rides the SECOND
    # band's inclusive hi; 0.06 is the first "Muito baixa"
    assert tr_range_label(0.05) == "0,01 < X ≤ 0,05 — Quase nada"
    assert tr_range_label(0.06) == "0,05 < X ≤ 0,10 — Muito baixa"
    assert tr_range_label(0.18) == "0,15 < X ≤ 0,18 — Normal"
    # the hue sequence is monotonic-UP (the yield direction, the
    # poupança family's own salmon→creme→sage→blue walk)
    bgs = [b[2] for b in _RANGES]
    # [v2.0.14] the pairs read two lightness steps — the deeper first
    # band of each hue family (deepseek 9 + claude 7's rework).
    assert bgs == ["#E08E8A", "#F4A7A3", "#FADC90", "#FCE8B2",
                   "#BDDDB6", "#CDE7C9", "#BFD4F2", "#A9C6EA"]
    # the distribution carries all 8 bands, count=0 kept
    d = tr_distribution([0.17, 0.19, None])
    assert len(d) == 8
    assert [b["range"] for b in d if b["count"]] == [
        "0,15 < X ≤ 0,18 — Normal", "0,18 < X ≤ 0,22 — Generosa"]
    assert tr_range_color(None) == {"bg": "", "color": "", "range": "-"}



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the dias-scale round's WCAG + unbounded-band fixes
# (was tests/webui/test_v2204_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════════
# THE DIAS SCALE'S OWN v2.2.0.4 FIXES (openai F4 + F9)
# ══════════════════════════════════════════════════════════════════════════

class TestDiasWCAGAndBound:
    """openai F4 — the fixed #1f2937 fallback failed AA on #E06666
    (4,38:1) and #3D85C6 (3,75:1): the dark pick is now the BEST
    contrast among #1f2937 and #000000, so every one of the 18 anchors
    carries ≥ 4,5:1. openai F9 — the >400 band is unbounded (a value
    past the 10⁹ sentinel used to fall through to a raw number,
    breaking the heat-cell contract)."""

    @staticmethod
    def _contrast(hexbg, hexfg):
        def lum(h):
            r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
            def ch(c):
                c = c / 255.0
                return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)
        a, b = lum(hexbg), lum(hexfg)
        hi, lo = max(a, b), min(a, b)
        return (hi + 0.05) / (lo + 0.05)

    def test_every_anchor_meets_aa_selected(self):
        from webui.services.options import _DIAS_STEPS, _heat_text
        for _bound, hexc in _DIAS_STEPS:
            fg = _heat_text(hexc)
            ratio = self._contrast(hexc, fg)
            assert ratio >= 4.5, (hexc, fg, ratio)

    def test_the_two_failing_anchors_take_black(self):
        from webui.services.options import _heat_text
        # openai's computed failures — the softer #1f2937 read 4,38:1
        # and 3,75:1; black clears 6,26:1 / 5,37:1.
        assert _heat_text("#E06666") == "#000000"
        assert _heat_text("#3D85C6") == "#000000"

    def test_the_pale_anchors_keep_the_softer_dark(self):
        from webui.services.options import _heat_text
        assert _heat_text("#F4CCCC") == "#1f2937"
        assert _heat_text("#FFE599") == "#1f2937"
        assert _heat_text("#D9EAD3") == "#1f2937"

    def test_the_last_band_is_unbounded(self):
        from webui.services.options import _dias_cell
        for d in (401, 450, 10 ** 9, 10 ** 9 + 1, 2 * 10 ** 9):
            cell = _dias_cell(d)
            assert isinstance(cell, dict), d
            assert cell["heat"]["bg"] == "#073763", d
            assert cell["text"]  # format_int answered


# ── [v2.2.0.11] deepseek 2 — THE DAILY/ANNUAL BOUNDARY AGREEMENT ────────────

def test_the_daily_cdi_chip_agrees_with_its_annual_twin_at_every_edge():
    """The daily CDI chip resolves its band on the value's COMPOUNDED
    annualization against the ANNUAL ladder, answering the parallel
    daily band at the same index — so the daily read and the annual
    read can never straddle two bands at a boundary (the review's
    "same rate, two chips, on the same page")."""
    from skills._colors.juros import (
        juros_range_color, juros_daily_range_color)
    # every annual edge, probed INSIDE each adjacent band (the exact
    # seam is a float round-trip coin-flip at the 1e-12 level — the
    # review's straddle was the 4-DECIMAL kind, which is what the
    # annualized-index fix kills; ±0.01 probes both sides of every
    # seam deterministically).
    for edge in (0.0, 1.2, 2.4, 3.6, 4.8, 6.0, 7.2, 8.4, 9.6, 10.8, 12.0):
        for annual in (edge - 0.01, edge + 0.01):
            # the daily value whose compounded annualization IS the twin
            daily = ((1.0 + annual / 100.0) ** (1.0 / 252.0) - 1.0) * 100.0
            a = juros_range_color(annual)
            d = juros_daily_range_color(daily)
            a_verdict = a["range"].rsplit("— ", 1)[-1].strip()
            d_verdict = d["range"].rsplit("— ", 1)[-1].strip()
            assert a_verdict == d_verdict, (
                f"annual {annual} reads {a_verdict!r} while its daily "
                f"twin {daily!r} reads {d_verdict!r}")


# ── [v2.2.1.10] deepseek 3 / openai 5 — the D/E/M/Q letters + the family
# mirror (one symbol, one color, every surface) ──────────────────────────────

def test_the_d_e_m_q_market_letters():
    """deepseek 3 — a rights symbol ending in D (PETR4D) used to fall
    through to the digit suffix and paint PN green on the Busca pane;
    the letter now names the KIND (D rights · E receipts · M/Q block
    lot), each wearing its FAMILY hue — the same hue the Extra per-sub
    tables ride."""
    from skills._colors.vocab import (TICKER_SUFFIX_COLORS,
                                      ticker_suffix,
                                      ticker_suffix_color_known)
    assert ticker_suffix("PETR4T") == "TERMO"
    assert ticker_suffix("ABCB10F") == "ODDLOT"
    assert ticker_suffix("PETR4D") == "RIGHTS"
    assert ticker_suffix("BBDC3E") == "RECEIPT"
    assert ticker_suffix("AGXY3M") == "BLOCK"
    assert ticker_suffix("GFSA15Q") == "BLOCK"
    # the family hues (the same single hues the per-sub tables paint)
    assert ticker_suffix_color_known("PETR4D") == TICKER_SUFFIX_COLORS["RIGHTS"]
    assert ticker_suffix_color_known("PETR4D") == "#9333ea"    # rights
    assert ticker_suffix_color_known("BBDC3E") == "#0891b2"    # receipts
    assert ticker_suffix_color_known("AGXY3M") == "#475569"    # block
    # the ordinary classes never changed
    assert ticker_suffix("PETR4") == "4"
    assert ticker_suffix("KLBN11") == "11"
    assert ticker_suffix("XPBR31") == "BDR"


def test_the_js_family_mirror_matches_python():
    """openai 5 / deepseek 9 — the client-side family mirror
    (TK_FAMILY_COLORS + FUT_MONTH_SHADES) answers the SAME hues
    family_ticker_color paints server-side, so a receipt's F-suffixed
    symbol wears ONE color on the Busca pane AND the Receipts subtab."""
    from skills._colors.vocab import (FAMILY_TICKER_COLORS,
                                      FUT_MONTH_SHADES)
    js = APP_JS.read_text(encoding="utf-8")
    # the four JS-mirrored families (the termo entry rides the T letter
    # rule — TK_SUFFIX_COLORS — not the family map)
    mirrored = ("receipts", "rights", "warrants", "block_trading")
    for fam in mirrored:
        spec = FAMILY_TICKER_COLORS[fam]
        # the JS literal is not JSON (unquoted keys, nested single-
        # quoted objects) — each family's base/f hexes are pinned by
        # regex against the Python registry's own values
        for key in ("base", "f"):
            if not spec.get(key):
                continue
            m = re.search(
                fam + r":\s*\{[^}]*" + key +
                r":\s*'#([0-9a-f]{6})'", js)
            assert m, (fam, key)
            assert "#" + m.group(1) == spec[key], (fam, key)
    # the month-shade ramp mirrors the Python list exactly
    m = re.search(r"var FUT_MONTH_SHADES = \[(.*?)\];", js, re.S)
    assert m
    shades = json.loads("[" + m.group(1).replace("'", '"') + "]")
    assert shades == FUT_MONTH_SHADES


def test_the_market_letters_wear_the_family_hues():
    """[v2.2.1.11] deepseek 7 — the global D/E/M/Q/T suffix keys and the
    FAMILY_TICKER_COLORS map are TWO constants that must never drift
    apart (a future palette edit splitting them would paint one hue on
    the Busca pane and another on the Extra tables — "one symbol, one
    color on every surface" is the user's standing rule)."""
    from skills._colors.vocab import (FAMILY_TICKER_COLORS,
                                      TICKER_SUFFIX_COLORS)
    assert TICKER_SUFFIX_COLORS["RIGHTS"] == \
        FAMILY_TICKER_COLORS["rights"]["base"]
    assert TICKER_SUFFIX_COLORS["RECEIPT"] == \
        FAMILY_TICKER_COLORS["receipts"]["base"]
    assert TICKER_SUFFIX_COLORS["BLOCK"] == \
        FAMILY_TICKER_COLORS["block_trading"]["base"]
    assert TICKER_SUFFIX_COLORS["TERMO"] == \
        FAMILY_TICKER_COLORS["termo"]["base"]
