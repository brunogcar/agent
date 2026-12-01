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
    semantics: ▲ val-pos (green), ▼ val-neg (red), = val-zero (yellow) —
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
    assert ".val-zero { color: var(--color-warning)" in css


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
    ladder; keys outside (EV/Sales, D/E, roe, dpa) render no chip; the
    growth/CAGR keys route to the margins ladder; [v2.0.4] the four
    completion ladders (P/CG · P/FCO · P/FCF · RPA/rps) route too."""
    from skills._colors.multiples import (
        multiples_chip, growth_chip, scheme_for_key, is_growth_key,
        pl_psr_range_color, pvp_range_color, ebit_ebitda_range_color,
        dl_ebitda_range_color, lpa_range_color,
        p_cg_range_color, p_fco_range_color, p_fcf_range_color,
        rpa_range_color,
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
    # outside the families — no chip
    for k in ("ev_sales", "ev_fcf", "debt_equity", "roe", "dpa",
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
