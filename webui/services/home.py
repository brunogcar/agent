"""webui/services/home.py — Painel (landing page) data service.

[v1.19] The landing page of the WebUI — a one-screen summary of the
Brazilian market. The old dashboard was a sync ribbon + three hardcoded
company suggestions; the sync details moved to the bottom box (and the
full panel stays on the Sincronização page), and the page itself now
answers "where does Brazil stand?" in one glance:

  KPI row        → [v1.28.3] MANAGED (home.kpis — the ⚙️ Gerenciar
                   Painel box organizes/hides/adds) in THREE separate
                   sets, per the user's review: (1) the macro KPI cards
                   (small boxes, as they always were — Selic, TR, IPCA
                   mês/12m, IGP-M mês/12m, USD/BRL by default) with the
                   NEW catalog options from the Mercado families
                   ("add more KPIs as options"): CDI (a.a.) + Meta
                   Selic [SGS], INPC mês/12m [ddm-inflation], Poupança
                   mês/12m [ddm-poupanca]; [v1.28.3] the families
                   COMPLETE — the Juros "mercado" twins (Selic/CDI/Meta
                   Selic mercado mês/12m [ddm-juros] — "slightly
                   different" from the SGS reads, exactly the user's
                   point) + the ANO acumulados (IPCA/IGP-M/INPC — ano
                   [ddm-inflation] + Poupança — ano [ddm-poupanca]);
                   (2) the ticker KPI cards (MEDIUM height — own grid,
                   ranking-card WIDTH, richer
                   than the v1.28.1 strips: price pill + day % + the
                   52-week position bar + Máx/Mín 52 sem + Volume do
                   dia); [v1.28.3] the card reads in THREE
                   HORIZONTAL BANDS (the header — ticker+badge+name
                   left, price pill + day % right · the FULL-WIDTH
                   green 52-week line chart with the value's dashed
                   reference line + the position bar under it · the
                   stats rows Mín 52 (first), Máx 52, Volume dia); (3) the ranking cards (full size,
                   as always) with the STANDARDIZED row —
                   "ticker - that extra info - price - %" (peso /
                   negócios / volume rides the info slot; the name fills
                   it for the altas/baixas cards; the volumes card's
                   cotação is now the main value with the pill).
  ticker cards   → [v1.28.3] the QUOTE CARDS, one per home.ticker_kpis
                   entry (default BOVA11/SMAL11/IVVB11) — ANY share-like
                   instrument now (ações, FIIs, ETFs, BDRs — "make it
                   support BDR and normal tickers as well"). Close +
                   signed day % + the 52-week range. The v1.28.1 ETF
                   row was three wide strips; [v1.28.3] these
                   live in their OWN grid between the macro KPIs and
                   the rankings ("i want them separately") — wider as
                   the rankings, in length between the old strips and
                   the ranking boxes, sized to carry the extra info.
  price scheme   → [v1.28.3] the MAIN PRICES on the Painel (the
                   ticker cards + every ranking row's price) render as
                   colored pills wearing the Ações family's 26-range
                   price palette (skills/_colors/price.py — "use color
                   scheme from mercado - Ações for the range of prices")
                   in the Insiders cargo/tipo pill display (rounded
                   chip, bold, the range label in the tooltip).
                   [v1.28.3] the scheme goes EVERYWHERE ("the
                   price color scheme, everywhere"): the SAME payload
                   (contract.price_pill — one shared builder) feeds the
                   Ações table's Última column (generic table cells),
                   the ⭐ Tickers Observados' Preço, the carteira
                   positions' Valor Hoje, the comparison's Última
                   Cotação row and the screener's peers table — always
                   on the MAIN price only ("if it has multiple prices
                   like min, max… just apply to main price": Máx/Mín
                   52s, PM, averages stay plain).
  ranking cards  → [v1.28.3] home.cards selects WHICH boxes show and in
                   what ORDER (the ⚙️ Gerenciar Painel box). Catalog:
                   Top 10 IBOV · Top 10 SMLL          [b3-index + cotahist]
                   Mais Negócios · Maiores Volumes ·
                   Maiores Altas · Maiores Baixas ·
                   and the instrument twins of each   [cotahist]
                   (Mais Negócios / Maiores Volumes /
                   Maiores Altas / Maiores Quedas × ETF / FII / BDR)
                   ("add box with maiores quedas BDR as well" — the
                   losers twin of v1.28.1's gainers card; [v1.28.10] the
                   family complete: every kind gains its ETF + FII +
                   BDR slices)

[v1.21 fix 1] KPI row reorganized (rates → inflation mês+12m → FX) with
the three additions the user asked (IPCA mês, IGP-M mês, TR); new
"Maiores Volumes (R$)" card right after Mais Negócios — the financial
volume (quantidade × preço do pregão), the cotahist ``volume`` column.

Every ticker row links to its company page (/webui/company/{ticker}).

Per the v1.7–v1.18 service lineage:
  - Data layer = the SAME query engines the skills' static dashboards run
    (read-only; no SQL duplication in the WebUI): BCB SGS (macro.py's
    helpers — no forked numerics), b3.index (Índices family's engine),
    the cotahist ``market_snapshot()`` (rankings + the quote map),
    [v1.28.3] ``quotes_for()`` + ``range_52w()`` (the ticker cards' own
    per-symbol fallback + the 52-week range) and [v1.28.3] the
    DDM family engines' ``last_value()`` (the KPI catalog's INPC +
    Poupança options) + ``skills/_colors/price.py`` (the price pill
    palette — the acoes.py precedent, no forked colors).
  - Degradation is SECTION-scoped: SGS down → KPIs show "-" + a note
    naming the ``sgs`` source; index.db down → the IBOV/SMLL cards carry
    the b3-index message (the Índices family's exact wording); cotahist
    down → the ranking cards name ``cotahist``; a ticker card whose
    symbol is absent everywhere degrades PER-CARD ("—" cells). The page
    NEVER blanks wholesale — each section degrades where its data lives.
  - Every number is a PRE-FORMATTED PT-BR string (comma decimals,
    explicit +/- signs on variations); the client only colorizes.
  - Variation = close vs the symbol's PREVIOUS COTAHIST SESSION
    (DENSE_RANK per symbol), lote padrão spot rows only
    (market_type=10, share-like BDIs — no options, no rights, no
    fractional-market duplicates; the snapshot universe spans
    equities/FIIs/ETFs/BDRs and each row carries its bdi_code — the
    four native ranking cards slice it to EQUITIES (bdi 2), the two
    BDR cards scope by ticker suffix, the ticker cards read their own
    symbols). Gainers/losers require >= 100 trades
    (illiquid one-lot prints would own the ranking).

Serving: ``GET /api/webui/home`` (api.py) → loadHomeData() in app.js
(KPI row via the shared valKpisHtml renderer; ticker cards + ranking
cards via the home-card renderers — links, not tables: the landing page
is a launcher).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import date, timedelta
from typing import Any

from webui.adapters.contract import kpi
from webui.adapters.contract import price_pill as _pill

# [v2.0.7] the macro family ladders — the SAME schemes the Mercado
# pages wear (inflation monthly/accumulated, juros rate levels, the
# poupança yield's own monotonic-up design), chipped on the Painel
# macro cards so both surfaces read one way ("apply this everywhere").
from skills._colors.inflation import (
    inflation_mes_range_color as _imes_color,
    inflation_acum_range_color as _iacum_color,
)
from skills._colors.juros import juros_range_color as _juros_color
from skills._colors.poupanca import (
    poupanca_mes_range_color as _pmes_color,
    poupanca_acum_range_color as _pacum_color,
)
# [v2.0.13] The TR's own ladder (the user's ask: "i dont remember if we
# created a color scheme to TR, if not analise how it behaves ... and
# create color scheme to it and aply here and other places with TR"):
# the TR is a YIELD (the poupança formula's own base), so it wears the
# poupança family's monotonic-UP reading — higher = more generous.
from skills._colors.tr import tr_range_color as _tr_color


def _macro_chip(color: dict | None) -> dict | None:
    """A ladder {bg,color,range} read -> the generic KPI chip payload."""
    return {"bg": color["bg"], "color": color["color"],
            "range": color["range"]} if color and color.get("bg") else None

# ── the skill's data layer (single source of truth — same queries the
#    static dashboards run; no SQL duplication in the WebUI) ─────────────────
from data_sources.b3.index.query_engine import index as _query_index
from data_sources.b3.cotahist.query_engine import market_snapshot as _market_snapshot
# [v1.28.3] the ticker cards' per-symbol fallback (an illiquid paper
# silent for 10+ sessions falls out of the snapshot window — its LAST
# TRADED price is still the honest quote) + the 52-week range.
from data_sources.b3.cotahist.query_engine import quotes_for as _quotes_for
from data_sources.b3.cotahist.query_engine import range_52w as _range_52w
# [v1.28.3] The ticker cards' SPARKLINE — the trailing-52-week
# close series (≤40 points per symbol), the same window range_52w()
# aggregates ("1/3 of the space to a simple chart with line with green").
from data_sources.b3.cotahist.query_engine import series_52w as _series_52w

# ── macro.py's helpers (the no-forked-numerics rule: ONE definition of
#    Selic annualization, PT-BR percent/BRL formatting, 12m rolling sum) ─────
from webui.services.macro import (
    CDI_DAILY,
    EUR_BRL,
    IGPM_MENSAL,
    IPCA_MENSAL,
    META_COPOM,
    SELIC_DAILY,
    TR_DAILY,
    USD_BRL,
    _annualize,
    _brl2,
    _brl4,
    _fmt_date,
    _last,
    _observations,
    _pct,
    _rolling_12m,
    _sgs_unavailable,
)

# [v1.28.3] The Mercado families' engines — the KPI catalog's INPC
# (Inflação) and Poupança options ("add more KPIs as options from
# Mercado - Inflação, Juros, Poupança"). CDI and Meta Selic ride SGS
# (the same daily reads the Selic KPI makes — one source, one cache).
from data_sources.ddm.inflation.query_engine import last_value as _infl_last
from data_sources.ddm.poupanca.query_engine import last_value as _poup_last
# [v2.0.9] The HISTORIES behind the "vs mês anterior" delta chips —
# 2-observation reads, same engines the last_value() reads ride.
from data_sources.ddm.inflation.query_engine import index_history as _infl_hist
from data_sources.ddm.poupanca.query_engine import poupanca_history as _poup_hist
from data_sources.ddm.juros.query_engine import juros_history as _juros_hist
# [v1.28.3] The JUROS family engine — the KPI catalog's "Selic
# mercado" options ("you didnt include some kpics with selic from
# mercado, they are slightly different"): the DDM monthly Selic reads
# differ slightly from the SGS daily annualization, and now both live
# in the catalog. The palette import below moved to the SHARED
# contract.price_pill() builder (one definition, every surface).
from data_sources.ddm.juros.query_engine import last_value as _juros_last

from webui.ports import fmt_brl, fmt_num

# ── the skill's display helpers (no forked numerics) ────────────────────────
from skills.b3.index.helpers import format_pct as _fmt_weight  # "10,886%"
# [v1.28.2] the shared *34/35/36 predicate — BDRs are the FOREIGN
# companies' shares traded on B3 (BDI 34/35/36, ticker suffix mirrors it)
from skills.ddm.dividends.helpers import is_bdr as _is_bdr
# [v1.28.3] ONE ticker definition for every layer (webui/validators.py —
# the same RE the carteira CRUD uses; no forked predicates)
from webui.validators import TICKER_RE as _TICKER_RE

_MIN_TRADES = 100    # liquidity gate for the gainers/losers ranking

# [v1.28.3] The macro-KPI CATALOG — every KPI card the
# Painel can show, canonical order (taxas → inflação → poupança →
# câmbio). ``home.kpis`` (the ⚙️ Gerenciar Painel box) selects the subset
# AND the display order; unknown keys drop at read.
#
# [v1.28.3] THE MERCADO FAMILIES, COMPLETE ("you didnt include
# some kpics with selic from mercado… / IPCA — ano, IGP-M — ano, INPC
# — ano / Poupança — ano"): (a) the Juros family's own monthly reads
# join as the "mercado" twins of the SGS rates — Selic/CDI/Meta Selic
# mercado (mês/12m) [ddm-juros], slightly different numbers from the
# SGS annualizations (the DDM monthly series the Mercado → Juros page
# shows); (b) the ANO (year-to-date) acumulados the Inflação page
# carries — IPCA/IGP-M/INPC — ano [ddm-inflation, year_acumulado];
# (c) Poupança — ano [ddm-poupanca, acumulado_no_ano]. The default
# stays the v1.21 seven — everything new is an OPTION in the ⚙️ box.
# [v2.0.18] The LIVE index/crypto options (the user's ask: "i want to
# add those 3 to 📈 KPIs macro … also Bitcoin and Ethereun") — the REAL
# indices/crypto, not the ETF proxies the 📊 ticker cards track. The
# card reads the data_sources/quotes LIVE engine (Yahoo first,
# Stooq/brapi fallback — intraday-fresh on the user's machine; a
# network-blocked environment degrades the card to the honest note).
from data_sources.quotes.live import quotes as _live_quotes

_KPI_CATALOG: tuple[tuple[str, str], ...] = (
    ("selic_aa", "Selic (a.a.)"),
    ("selic_mercado_mes", "Selic mercado — mês"),
    ("selic_mercado_12m", "Selic mercado — 12m"),
    ("cdi_aa", "CDI (a.a.)"),
    ("cdi_mercado_mes", "CDI mercado — mês"),
    ("cdi_mercado_12m", "CDI mercado — 12m"),
    ("meta_selic", "Meta Selic"),
    ("meta_selic_mercado_mes", "Meta Selic mercado — mês"),
    ("meta_selic_mercado_12m", "Meta Selic mercado — 12m"),
    ("tr", "TR"),
    ("ipca_mes", "IPCA (mês)"),
    ("ipca_ano", "IPCA — ano"),
    ("ipca_12m", "IPCA (12m)"),
    ("igpm_mes", "IGP-M (mês)"),
    ("igpm_ano", "IGP-M — ano"),
    ("igpm_12m", "IGP-M (12m)"),
    ("inpc_mes", "INPC (mês)"),
    ("inpc_ano", "INPC — ano"),
    ("inpc_12m", "INPC (12m)"),
    ("poupanca_mes", "Poupança (mês)"),
    ("poupanca_ano", "Poupança — ano"),
    ("poupanca_12m", "Poupança (12m)"),
    ("usd_brl", "USD/BRL (ptax)"),
    # [v2.1.3] the euro twin (the user's ask: "as there is USD/BRL
    # (ptax) lets add EUR/BRL") — the same SGS Cambio family (21620).
    ("eur_brl", "EUR/BRL (ptax)"),
    # [v2.0.18] The indices/crypto row — live quotes (points/US$).
    # [v2.0.19] The four the user asked to add (GOLD, SILVER, BRN1!
    # Brent, DXY) + the NDX twin (the catalog-only option — the user
    # reads "NASDAQ - NDX"; the Composite keeps the `nasdaq` key).
    ("ibov", "IBOV"),
    ("sp500", "S&P 500"),
    ("nasdaq", "NASDAQ"),
    ("ndx", "Nasdaq-100 (NDX)"),
    ("btc", "Bitcoin (US$)"),
    ("eth", "Ethereum (US$)"),
    ("gold", "Ouro (US$)"),
    ("silver", "Prata (US$)"),
    ("brent", "Brent (US$)"),
    ("dxy", "DXY"),
)
_KPI_TITLES: dict[str, str] = dict(_KPI_CATALOG)
# The v1.21 row — rates (Selic, TR), inflation mês → 12m, then FX —
# [v2.0.18] closed by the LIVE indices/crypto block; [v2.0.19] closed
# by the commodities/FX block (Ouro, Prata, Brent, DXY — the user's
# ask; NDX stays catalog-only).
_KPI_DEFAULT: tuple[str, ...] = (
    "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
    "usd_brl", "eur_brl", "ibov", "sp500", "nasdaq", "btc", "eth",
    "gold", "silver", "brent", "dxy",
)

# [v2.0.19] The live-keys set — which catalog entries read the LIVE
# engine (the occurrence check below rides it).
_LIVE_KEYS = frozenset({
    "ibov", "sp500", "nasdaq", "ndx", "btc", "eth",
    "gold", "silver", "brent", "dxy",
})

_BR_MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun",
              "jul", "ago", "set", "out", "nov", "dez")


def _ym_label(ym: Any) -> str:
    """'2026-10' → 'out/2026' (the DDM family tables' month label)."""
    s = str(ym or "")
    if (len(s) == 7 and s[4] == "-" and s[:4].isdigit()
            and s[5:].isdigit()):
        mi = int(s[5:]) - 1
        if 0 <= mi < 12:
            return f"{_BR_MONTHS[mi]}/{s[:4]}"
    return s or "-"

# [v1.28.3] The ranking-card CATALOG — every box the Painel can show, in
# canonical order. ``home.cards`` (the ⚙️ Gerenciar Painel box) selects the
# subset AND the display order; unknown keys are dropped at read. The
# catalog rides the payload (``card_catalog``) so the manage UI never
# hardcodes titles.
# [v1.28.10] The catalog DOUBLES: the BDR twins (v1.28.1/v1.28.3) were the
# first of a FAMILY — every ranking kind now carries its ETF / FII / BDR
# slices ("create Maiores Altas and Maiores Quedas for ETF and FII same
# way as it was created for BDR" + "mais negocios, maiores volumes — ETF
# FII BDR"). Canonical order: kind first (negócios → volumes → altas →
# baixas), instrument inside it (nativas → ETF → FII → BDR).
_CARD_CATALOG: tuple[tuple[str, str], ...] = (
    ("ibov", "IBOV · Top 10"),
    ("smll", "SMLL · Top 10"),
    ("negocios", "Mais Negócios"),
    ("negocios_etf", "Mais Negócios ETF"),
    ("negocios_fii", "Mais Negócios FII"),
    ("negocios_bdr", "Mais Negócios BDR"),
    ("volumes", "Maiores Volumes (R$)"),
    ("volumes_etf", "Maiores Volumes (R$) ETF"),
    ("volumes_fii", "Maiores Volumes (R$) FII"),
    ("volumes_bdr", "Maiores Volumes (R$) BDR"),
    ("altas", "Maiores Altas"),
    ("altas_etf", "Maiores Altas ETF"),
    ("altas_fii", "Maiores Altas FII"),
    ("altas_bdr", "Maiores Altas BDR"),
    # [v2.0.8] One term for the losers family — the old catalog said
    # "Baixas" for the native card and "Quedas" for the twins (the
    # external review's naming finding); "Baixas" is the native card's
    # own B3 wording, so it wins everywhere.
    ("baixas", "Maiores Baixas"),
    ("baixas_etf", "Maiores Baixas ETF"),
    ("baixas_fii", "Maiores Baixas FII"),
    ("baixas_bdr", "Maiores Baixas BDR"),
)
_CARD_TITLES: dict[str, str] = dict(_CARD_CATALOG)

# [v1.28.10] The SIXTEEN cotahist cards (the catalog minus the two
# b3-index ones), in the order ``_ranking_cards`` builds them — the
# degraded branch (snapshot down) renders every one of them with the
# cotahist message.
_COTAHIST_CARDS: tuple[tuple[str, str], ...] = _CARD_CATALOG[2:]

# [v1.28.3] The ticker cards' instrument badge — the snapshot's bdi_code
# names the kind (2=ação, 12=FII, 14=ETF, 34/35/36=BDR).
_KIND_BY_BDI = {2: "Ação", 12: "FII", 14: "ETF", 34: "BDR", 35: "BDR", 36: "BDR"}

from webui.services.settings import settings_service


def _ticker_kpis() -> list[str]:
    """[v1.28.3] home.ticker_kpis — the Painel's quote cards, in ORDER.

    The ⚙️ Gerenciar Painel box owns the list (arrange/add/remove); the
    settings page's comma input is the fallback editor. Any share-like
    instrument ("make it support BDR and normal tickers as well") — the
    B3 shape guard (validators.TICKER_RE) drops typos at read, dedupes,
    caps at 12 (a quote-card wall helps nobody).
    """
    raw = settings_service().get("home.ticker_kpis") or []
    out: list[str] = []
    seen: set[str] = set()
    for t in raw:
        tk = str(t).strip().upper()
        if _TICKER_RE.match(tk) and tk not in seen:
            seen.add(tk)
            out.append(tk)
    return out[:12]


def _kpis_setting() -> list[str]:
    """[v1.28.3] home.kpis — WHICH macro KPI cards show and in what
    ORDER (the enabled subset of the catalog, unknown keys dropped; the
    ⚙️ Gerenciar Painel box owns the list)."""
    raw = settings_service().get("home.kpis") or []
    return [k for k in raw if k in _KPI_TITLES]


def _cards_setting() -> list[str]:
    """[v1.28.3] home.cards — WHICH ranking boxes show and in what ORDER
    (the enabled subset of the catalog, unknown keys dropped)."""
    raw = settings_service().get("home.cards") or []
    return [k for k in raw if k in _CARD_TITLES]


# ── [v2.1.0] THE GRID PAINEL — the flat widget layout ───────────────────────
# The user's stated next direction, landed: ONE settings key (painel.layout)
# holding a flat list of {id, section, row, col, width} instead of the three
# per-section ordered lists. The `id` is the STABLE GLOBAL identity every
# card already carries (data-painel-id — macro:ibov vs ranking:ibov never
# collide), `section` is placement (macro/ticker/ranking/alert — an id
# survives moving anywhere on the grid), `row`/`col` are the DESKTOP grid
# coordinates (mobile collapses to the saved order; the client re-packs at
# the live column count), and `width` is the size bucket replacing the
# sibling-derived px-var height math (--home-tk-h/--home-kpi-h/--home-rank-h
# retired with it):
#   small  = 1 column  · the macro cards' size (compact height)
#   medium = 2 columns · the ticker cards' size (~300px height)
#   large  = 3 columns · a wide read
#   full   = the whole row
#
# [v2.1.1] THE HEIGHTS JOIN THE GRID — the user's ask ("on ⚙️ Gerenciar
# Painel there is a way to manage the size in height, but not width… my
# goal with those widgets and grid is to freely organize them, dont auto
# resize them, if i need i do it manually"): every entry also carries
# `height` — the ROW UNITS it spans on the same 8-column grid. The rows
# are a FIXED unit, so a card's height is exactly its bucket and NEVER
# auto-resizes when a taller card shares the row (the v2.1.0
# align-items:stretch "moving widgets make KPIs macro get height
# resized" is gone).
#
# [v2.1.1 · the same commit's ratio rework] THE USER'S RATIO SHEET (the uploaded edited-grid example
# + the reports: "📊 KPIs de tickers is supposed to have 3x heigh and 2x
# width of 📈 KPIs macro — that is correct" + the ranking's old 6-unit
# bucket rejected BOTH ways — "5x of 📈… that is not correct", "2x of 📊…
# that is not correct" — and the "extra space for top 10" report): the
# measured target is 🃏 ranking = 1,5 📊 ticker = 4,5 📈 macro. To
# express the HALF unit on the grid, the CSS row became the HALF-UNIT
# TRACK (--painel-row, 38px in app.css): 2 tracks + 1 gap = exactly the
# old 92px row, so every height below stays in the HUMAN unit language
# (1 linha = 92px, 0,5 steps) while the CSS rows and the packer speak
# TRACKS (units × 2). The ratio chain that ships as defaults:
#   macro   = 1,0 unit   (the compact card, 92px)
#   ticker  = 3,0 units  (308px — 3 📈 macro stack beside 1 📊 ticker)
#   ranking = 4,5 units  (470px — the header + the 10 ranking rows fit
#                         SNUGLY: 1 🃏 = 1,5 📊 = 9 📈 in volume, the
#                         "extra space for top 10" gone)
#   alert   = 2,0 units  (200px — a compact attention strip)
# The packer below is the 2D OCCUPANCY first-fit (the row-major cursor
# could not stack widgets BESIDE taller ones — the whole point of the
# ratio chain); the client's packPainelLayout mirrors it line-for-line
# (the one-algorithm rule). Saved row/col are ADVISORY — every render
# re-packs from the flat ORDER at the live column count (a save on a
# narrow window never narrows a wider screen); row/col 0 = NEVER PLACED
# (the seed rides it — the client flows an unplaced layout at the LIVE
# column count, so a fresh grid fills the whole width instead of
# keeping the 8-column seed band with the dead right strip).
_BUCKET_SPAN = {"small": 1, "medium": 2, "large": 3}
# Default row units per family, in the HUMAN unit (1 linha = 92px, 0,5
# steps — the packer multiplies by 2 for the track spans). A saved entry
# keeps its own — the ⚙️ box's height select writes it.
_ROW_HEIGHT = {"macro": 1, "ticker": 3, "ranking": 4.5, "alert": 2}
# [v2.1.4] the per-KEY alert heights (the seed's own defaults): the two
# 📅 tabbed cards need the tab bar + 5 single-line rows — 3 row units
# fit them whole with no scroll (the user's ask: "make it fit on that
# box, it has scroll bar that is not needed").
_ALERT_KEY_HEIGHT = {"prov": 3, "dfp": 3, "prov_last": 3, "dfp_last": 3}


def _valid_width(width: Any) -> Any:
    """[v2.1.3] A layout width the grid speaks — a BUCKET (small /
    medium / large / full — the ⚙️ select's language) or a NUMERIC
    column count 1..16 (the resize grip writes it; the client's
    painelSpanFor mirrors this). Anything else is invalid (None)."""
    if isinstance(width, bool):
        return None
    if isinstance(width, (int, float)):
        try:
            n = int(width)
        except (TypeError, ValueError):
            return None
        return n if 1 <= n <= 16 else None
    w = str(width or "").strip()
    if w in ("small", "medium", "large", "full"):
        return w
    if w.isdigit() and 1 <= int(w) <= 16:
        return int(w)
    return None


def _width_span(width: Any, cols: int) -> int:
    """[v2.1.3] The width's column SPAN at the live column count —
    `full` owns the row, a bucket reads its bucket span, a NUMERIC
    width IS the span (clamped to the live columns — the client's
    painelSpanFor mirrors this); anything else reads medium."""
    if width == "full":
        return cols
    if isinstance(width, bool):
        return 2
    if isinstance(width, (int, float)):
        try:
            return max(1, min(int(width), cols))
        except (TypeError, ValueError):
            return 2
    return _BUCKET_SPAN.get(str(width or "medium"), 2)

# The alert-cards catalog (the fourth widget family — the Painel's own
# attention surface; ids ride as alert:<key>).
# [v2.1.3] the two 📅 cards (the user's ask: "i want to create a widget
# to upcoming proventos and upcoming financial statements (demonstrações
# financeiras)") — the Agenda's own proventos walk + the statutory ITR/DFP
# deadlines of the held tickers.
# [v2.1.7] the two LAST twins (the user's ask: "we can add new widget
# for last provents as well" + "for last financil statements as well,
# the last ones released") — the most recent PAID proventos and the most
# recent FILED statements, the mirror reads of the two 📅 cards.
_ALERT_CATALOG: list[tuple[str, str]] = [
    ("darfs", "⚠️ DARFs a pagar"),
    ("prov", "📅 Próximos proventos"),
    ("dfp", "📅 Próximas demonstrações"),
    ("prov_last", "💰 Últimos proventos"),
    ("dfp_last", "🧾 Últimas demonstrações"),
]


def _date_desc_key(iso: str) -> str:
    """[v2.1.1] The DESCENDING sort twin of an ISO date string — the
    9999/12/31 complement ("2026-03-31" → "7973-09-00"): sorting the
    complements ascending reads the dates newest-first (the overdue
    DARFs — the most recent one is the actionable one)."""
    try:
        y, m, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        return f"{9999 - y:04d}-{12 - m:02d}-{31 - d:02d}"
    except (ValueError, IndexError):
        return iso


def _height_units(e: dict[str, Any]) -> float:
    """[v2.1.1] The entry's row units in the HUMAN scale (1 linha =
    92px, 0,5 steps — 1,0 a 9,0) — a saved value kept, the family
    default by section otherwise (macro 1 · ticker 3 · ranking 4,5 ·
    alert 2 — the user's ratio sheet)."""
    raw = e.get("height")
    if isinstance(raw, bool):
        raw = None
    if isinstance(raw, str):
        raw = raw.strip().replace(",", ".")
    try:
        h = float(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        h = None
    if h is not None and 1 <= h <= 9:
        return round(h * 2) / 2      # snap to the 0,5 step
    return _ROW_HEIGHT.get(str(e.get("section") or ""), 3)


def _layout_setting() -> list[dict[str, Any]]:
    """The stored painel.layout — validated entries, [] when unset.

    [v2.1.1] row/col 0 = NEVER PLACED (the seed's sentinel): the client
    keeps a saved position only when it is positive, so a 0 flows the
    entry by the reading order at the LIVE column count (a fresh grid
    fills the whole width — the 8-column seed band with its dead right
    strip is gone)."""
    raw = settings_service().get("painel.layout") or []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for e in raw:
        if not isinstance(e, dict):
            continue
        wid = str(e.get("id") or "").strip()
        sec = str(e.get("section") or "").strip()
        width = _valid_width(e.get("width"))
        if (not wid or wid in seen
                or sec not in ("macro", "ticker", "ranking", "alert")
                or width is None):
            continue
        try:
            row = max(0, min(400, int(e.get("row") or 0)))
            col = max(0, min(24, int(e.get("col") or 0)))
        except (TypeError, ValueError):
            continue
        seen.add(wid)
        # [v2.1.5] THE PER-WIDGET OPTS (minimax F4 + claude 5 + qwen —
        # the user's ask: "an `opts` passthrough per entry (row counts,
        # range selectors) ... this is applicable to 🃏 Cards de
        # ranking"): the layout entry grows ONE key, consciously —
        # {rows: N} today (the ranking card's own row count; more
        # selectors can join). Validated here at the read boundary so a
        # hand-edited opts never reaches a renderer.
        opts_out: dict[str, Any] = {}
        raw_opts = e.get("opts")
        if isinstance(raw_opts, dict):
            try:
                _rows = int(raw_opts.get("rows"))
                if 1 <= _rows <= 20:
                    opts_out["rows"] = _rows
            except (TypeError, ValueError):
                pass
        out.append({"id": wid, "section": sec, "row": row, "col": col,
                    "width": width, "height": _height_units(e),
                    **({"opts": opts_out} if opts_out else {})})
    return out


def _pack_layout(entries: list[dict[str, Any]],
                 cols: int = 8) -> list[dict[str, Any]]:
    """[v2.1.1] 2D OCCUPANCY first-fit packing — the ONE placement
    algorithm both the seed and the client's drag reflow speak.

    The v2.1.0 row-major cursor (row/col walk) could not stack a
    widget BESIDE a taller one: three macro cards could never read
    beside one ticker card (the user's ratio ask). The occupancy model
    walks every entry in flat order and places each at the FIRST
    (row, col) — scanning row-major — whose width×height footprint is
    free; a `full` widget still owns the first all-free row. The list's
    ORDER is the truth (the mobile stack reads it too); row/col are
    packer OUTPUT (advisory once saved — every render re-packs at the
    live column count).

    The row spans speak TRACKS (the 38px half-unit rows — units × 2):
    a 4,5-unit ranking card occupies 9 tracks, exactly the header +
    the 10 normalized ranking rows.

    Never mutates the input (qwen 2): each entry is a fresh dict, so
    the stored layout's coordinates can never be overwritten by a
    render-time re-pack.
    """
    cols = max(2, int(cols or 8))
    occ: dict[int, set[int]] = {}

    def _free(row: int, col: int, span: int, rspan: int) -> bool:
        for rr in range(row, row + rspan):
            for cc in range(col, col + span):
                if cc in occ.get(rr, ()):
                    return False
        return True

    out: list[dict[str, Any]] = []
    for e in entries:
        span = _width_span(e.get("width"), cols)
        rspan = max(1, int(round(_height_units(e) * 2)))   # tracks
        ent = dict(e)
        if span >= cols:                     # full — the first all-free row
            row = 1
            while occ.get(row):
                row += 1
            ent["row"], ent["col"] = row, 1
        else:
            row, col = 1, 1
            while True:
                if col + span - 1 > cols:
                    row += 1
                    col = 1
                if _free(row, col, span, rspan):
                    break
                col += 1
            ent["row"], ent["col"] = row, col
        for rr in range(ent["row"], ent["row"] + rspan):
            occ.setdefault(rr, set()).update(
                range(ent["col"], ent["col"] + span))
        out.append(ent)
    return out


def _seed_layout() -> list[dict[str, Any]]:
    """The one-time MIGRATION — reads the three legacy lists (the
    _DEFAULT_UPGRADES-evolved values the v2.0.x Painel served), keeps the
    user's order, and seeds the family defaults: the macro cards first
    (small — the compact row), the ticker cards next (medium), the ranking
    cards after (medium — the v2.0.x look, one ranking card ≈ one ticker
    card wide), and the alert cards at the end (medium). The legacy lists
    stay READABLE (delete painel.layout and the Painel re-seeds from
    them) — but the first grid save makes the flat layout the truth.

    [v2.1.1] the heights ride the family defaults (macro 1 · ticker 3 ·
    ranking 4,5 · alert 2 row units — the user's ratio sheet: 3 macro =
    1 ticker, 1,5 tickers = 1 ranking) and every entry seeds UNPLACED
    (row 0/col 0): the client flows the flat order at the LIVE column
    count, so the fresh grid fills the whole width at every viewport
    (the 8-column packed band with its dead right strip is gone); the
    first drag/⚙️ save pins real coordinates."""
    entries: list[dict[str, Any]] = []
    for k in _kpis_setting():
        entries.append({"id": f"macro:{k}", "section": "macro",
                        "row": 0, "col": 0, "width": "small",
                        "height": _ROW_HEIGHT["macro"]})
    for tk in _ticker_kpis():
        entries.append({"id": f"ticker:{tk}", "section": "ticker",
                        "row": 0, "col": 0, "width": "medium",
                        "height": _ROW_HEIGHT["ticker"]})
    for k in _cards_setting():
        entries.append({"id": f"ranking:{k}", "section": "ranking",
                        "row": 0, "col": 0, "width": "medium",
                        "height": _ROW_HEIGHT["ranking"]})
    for k, _t in _ALERT_CATALOG:
        entries.append({"id": f"alert:{k}", "section": "alert",
                        "row": 0, "col": 0, "width": "medium",
                        # [v2.1.4] the two 📅 tabbed cards ride 3 row
                        # units on a FRESH grid (the tab bar + the 5
                        # compact rows) — the DARF card keeps the 2.
                        "height": _ALERT_KEY_HEIGHT.get(k,
                                                        _ROW_HEIGHT["alert"])})
    return entries


def _card_rows() -> int:
    """[v1.20] Rows per ranking card — the home.card_rows SETTING
    (default 10; clamped to the schema's 5-25 range)."""
    n = settings_service().get("home.card_rows", 10)
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 10
    return max(5, min(25, n))


def _cache_ttl() -> float:
    """[v1.20] The landing payload's memoization TTL — the
    home.cache_seconds SETTING (default 60s, clamped 5-600).
    [v1.19 fix 1] Nothing on the page changes between syncs, and the OLD
    behavior fired the heavy snapshot per request (three concurrent page
    loads + the 30s sync-box refresh kept the server churning). The lock
    makes concurrent callers coalesce into ONE computation (single-
    flight); the TTL bounds staleness after a sync."""
    s = settings_service().get("home.cache_seconds", 60)
    try:
        s = float(s)
    except (TypeError, ValueError):
        s = 60.0
    return max(5.0, min(600.0, s))

_SGS_ERR = ("Dados macroeconômicos indisponíveis — sincronize a fonte "
            "sgs (BCB — Sistema Gerenciador de Séries Temporais) na "
            "página Sincronização.")
_COTAHIST_ERR = ("Cotações do pregão indisponíveis — sincronize a fonte "
                 "cotahist (B3 — COTAHIST) na página Sincronização.")
# Same wording as the Índices family (indexes.py) — one message per source.
_INDEX_ERR = ("Composição de índices indisponível — sincronize a fonte "
              "b3-index (Índices B3) na página Sincronização.")


# ── formatting ───────────────────────────────────────────────────────────────
def _signed_pct(v: float | None) -> str | None:
    """11.31 → '+11,31%'; -0.45 → '-0,45%'; None → None (client shows '—')."""
    if v is None:
        return None
    body = fmt_num(abs(v), decimals=2)
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return f"{sign}{body}%"


def _quote_text(close: float | None) -> str:
    """Close → 'R$ 34,50' ('—' without a synced quote)."""
    return _brl2(close) if close is not None else "—"


def _price_pill(close: float | None) -> dict[str, str] | None:
    """[v1.28.3] The Ações price-range palette entry for a
    quote — now a thin delegate to the SHARED contract.price_pill()
    builder (the price scheme went EVERYWHERE this round: the same
    payload shape feeds the Ações table cells, the observados, the
    carteira positions, the comparison and the screener — one
    definition, no forked colors). None when there is no price to
    color (the client renders the plain text).
    """
    return _pill(close)


def _pos_52(close: float | None, high: float | None,
            low: float | None) -> int | None:
    """[v1.28.3] Where the close sits in the 52-week range,
    0–100 (the ticker card's position bar). None without a usable
    window (missing bounds, or a degenerate high ≤ low)."""
    if close is None or high is None or low is None:
        return None
    if high <= low or low <= 0:
        return None
    p = round((close - low) / (high - low) * 100)
    return max(0, min(100, int(p)))


# ── service ─────────────────────────────────────────────────────────────────
class HomeService:
    """Painel landing page — KPI row + ticker cards + the managed
    ranking-card set (FLAT, no ticker)."""

    # ── KPI row (BCB SGS + the DDM families — the home.kpis catalog) ────────
    def _kpis(self, keys: list[str] | None = None
              ) -> tuple[list[dict[str, Any]], str | None,
                         str | None, str | None]:
        """(kpis, note, freshness, live-note).

        [v1.28.3] home.kpis owns WHICH cards render and in WHAT
        ORDER (the ⚙️ Gerenciar Painel box); the seven v1.21 entries keep
        their exact labels and computations. The catalog's new options
        ride the same SGS reads where the series live (CDI, Meta Selic)
        and the DDM family engines otherwise (INPC, Poupança — read
        ONLY when one of their KPIs is enabled, so the default row
        never pays for a family DB it doesn't show).

        Per-KPI degradation (the house rule): a source that's down
        renders its card with "-" and a tooltip naming its sync
        source — the row never blanks wholesale, and a down SGS no
        longer hides the INPC/Poupança cards that don't depend on it.
        The kpis_note keeps its v1.19 role: the visible line under the
        row when the SGS block is fully down.

        [v2.1.0] ``keys`` — the GRID's macro order (the layout's
        macro:* ids, in flat order). None reads the legacy list (the
        seed path).
        """
        enabled = list(keys) if keys is not None else _kpis_setting()
        need = set(enabled)

        # ── [v2.0.18] The LIVE index/crypto reads — ONE chain call for
        # every enabled live key (the engine's own TTL cache bounds the
        # network; a fully-down chain degrades per-key, the house rule).
        _live: dict[str, dict[str, Any]] = {}
        _live_missing: list[str] = []
        kpis_note_live: str | None = None
        live_need = sorted(_LIVE_KEYS & need)
        if live_need:
            try:
                res = _live_quotes(live_need)
                _live = {q["key"]: q for q in res.get("quotes", [])}
                _live_missing = list(res.get("missing", []))
            except Exception:
                _live, _live_missing = {}, live_need

        # ── SGS reads — one per series the ENABLED kpis need ──────────
        sgs: dict[str, dict[str, Any]] = {}
        for key, code in (("selic_aa", SELIC_DAILY), ("cdi_aa", CDI_DAILY),
                          ("meta_selic", META_COPOM), ("tr", TR_DAILY),
                          ("usd_brl", USD_BRL), ("eur_brl", EUR_BRL)):
            if key in need:
                sgs[key] = _last(code)
        monthly: dict[str, list[dict[str, Any]]] = {}
        for key, code in (("ipca", IPCA_MENSAL), ("igpm", IGPM_MENSAL)):
            if {key + "_mes", key + "_12m"} & need:
                monthly[key] = _observations(code, 60)

        # ── [v2.0.9] The "vs mês anterior" deltas (claude's roadmap
        # suggestion): the previous-month read of every point-measure
        # card (the SGS daily rates vs the last obs of the previous
        # calendar month; the monthly series vs obs[-2]; the DDM
        # family cards vs their own history). Window reads (12m/ano)
        # carry no delta — the window moved, not the rate.
        sgs_hist: dict[str, list[dict[str, Any]]] = {}
        for key, code in (("selic_aa", SELIC_DAILY), ("cdi_aa", CDI_DAILY),
                          ("meta_selic", META_COPOM), ("tr", TR_DAILY)):
            if key in need:
                sgs_hist[key] = _observations(code, 45)

        def _prev_daily(key: str) -> Any:
            """Last observation of the PREVIOUS calendar month (the
            daily SGS series — Selic/CDI/Meta/TR)."""
            obs = sgs_hist.get(key) or []
            if len(obs) < 2:
                return None
            last = obs[-1]
            ym = str(last.get("ref_date") or "")[:7]
            for o in reversed(obs[:-1]):
                if str(o.get("ref_date") or "")[:7] != ym:
                    return o.get("value")
            return None

        def _prev_monthly(obs: list[dict[str, Any]]) -> Any:
            return obs[-2].get("value") if len(obs) >= 2 else None

        def _prev_ddm(slug_key: str, field: str = "month_value") -> Any:
            o = (ddm_hist.get(slug_key) or {}).get("observations") or []
            return o[-2].get(field) if len(o) >= 2 else None

        def _delta(now: Any, prev: Any, decimals: int = 2,
                   threshold: float = 5e-3) -> dict[str, Any] | None:
            """The signed percentage-point rider: "+0,25 p.p." green /
            "−0,12 p.p." red / None when nothing to compare.

            [v2.0.13] The sign-based revert (the user's ask: the IPCA /
            IGP-M / INPC (mês) chips "have like −0,23 p.p. or +0,05
            p.p., they are all green, i think the negative ones should
            be red and positive ones green"): the v2.0.10 round had
            painted the inflation chips by the NEWS (``good_when_down``
            — a falling IPCA read green), but a chip whose COLOR
            contradicts its SIGN reads as a bug, and every other delta
            in the app (the rate cards, the stock deltas) is
            sign-based. The chips now color by the SIGN everywhere —
            the inflation LEVEL story stays told by the faixa chip
            right beside (the ladder that paints high inflation red
            still reads the level).

            [v2.0.14] ``decimals``/``threshold`` (claude 5 + mistral
            E-S3, both right): the TR moves hundredths of a
            percentage point month to month — 0,1715 → 0,1691 is
            −0,0024 p.p., and the shared 5e-3 gate + the 2-decimal
            text swallowed every real TR move (the chip only rendered
            when the move crossed ±0,005, and then read "+0,01 p.p."
            — noise). The TR call now rides decimals=4; the GATE lives
            at the call site (the v2.0.16 rounded-pair display-change
            compare — round(now,4) != round(prev,4)), not here.
            """
            if now is None or prev is None:
                return None
            try:
                d = float(now) - float(prev)
            except (TypeError, ValueError):
                return None
            if abs(d) < threshold:
                return None
            return {"text": (f"{d:+.{decimals}f}".replace(".", ",") +
                             " p.p.").replace("-", "−"),
                    "dir": 1 if d > 0 else -1}


        # [v2.0.18] The live-source note rides the freshness/notes
        # line — a degraded live card names its missing keys without
        # blanking the row.
        note = None
        sgs_reads = list(sgs.values())
        if sgs_reads and all(_sgs_unavailable(r) for r in sgs_reads):
            note = _SGS_ERR

        def _sgs_val(key: str) -> Any:
            return sgs.get(key, {}).get("value")

        def _sgs_ref(key: str) -> Any:
            return _fmt_date(sgs.get(key, {}).get("ref_date"))

        def _mon(key: str) -> dict[str, Any]:
            obs = monthly.get(key) or []
            return obs[-1] if obs else {}

        def _mon_12m(key: str) -> Any:
            obs = monthly.get(key) or []
            return (_rolling_12m(obs)[-1].get("acum_12m")
                    if obs else None)

        # ── the DDM family reads — ONLY when their KPIs are enabled ───
        def _family(fetch) -> dict[str, Any]:
            try:
                return fetch()
            except Exception:
                return {"status": "error"}

        # [v2.0.9] The DDM family HISTORIES (2 obs each — the delta's
        # previous-month read; lazily, only for the enabled cards).
        ddm_hist: dict[str, dict[str, Any]] = {}
        if {"inpc_mes", "inpc_ano", "inpc_12m"} & need:
            ddm_hist["inpc"] = _family(
                lambda: _infl_hist("inpc", 2))
        if {"poupanca_mes", "poupanca_ano", "poupanca_12m"} & need:
            ddm_hist["poupanca"] = _family(
                lambda: _poup_hist("poupanca", 2))
        for _rk, _slug in (("selic", "selic"), ("cdi", "cdi"),
                           ("meta_selic", "meta-selic")):
            if {_rk + "_mercado_mes", _rk + "_mercado_12m"} & need:
                ddm_hist[_rk] = _family(
                    lambda s=_slug: _juros_hist(s, 2))

        # [v1.28.3] The families grew per-SLUG: the Inflação
        # engine now serves ipca/igp-m/inpc (the ano KPIs read the SAME
        # last_value() the Inflação page shows), and the Juros family
        # joins with its three rates (the "mercado" Selic/CDI/Meta —
        # slightly different from the SGS reads, exactly why they're
        # separate options). LAZY per family: IPCA/IGP-M read
        # ddm-inflation ONLY for their — ano cards (the (mês)/(12m)
        # ones ride SGS); INPC and Poupança read their engines for
        # every window (no SGS twin here); the Juros rates only for
        # their mercado twins. The default seven never touch a DB.
        infl: dict[str, dict[str, Any]] = {}
        for slug_key, slug, keys in (
                ("inpc", "inpc", {"inpc_mes", "inpc_ano", "inpc_12m"}),
                ("ipca", "ipca", {"ipca_ano"}),
                ("igpm", "igp-m", {"igpm_ano"})):
            if keys & need:
                infl[slug_key] = _family(lambda s=slug: _infl_last(s))
        poup: dict[str, Any] | None = None
        if {"poupanca_mes", "poupanca_ano", "poupanca_12m"} & need:
            poup = _family(lambda: _poup_last("poupanca"))
        # The Juros "mercado" KPIs — slug per rate (ddm-juros).
        _JUROS_SLUGS = {"selic": "selic", "cdi": "cdi",
                        "meta_selic": "meta-selic"}
        juros: dict[str, dict[str, Any]] = {}
        for rate_key, slug in _JUROS_SLUGS.items():
            if {rate_key + "_mercado_mes",
                rate_key + "_mercado_12m"} & need:
                juros[rate_key] = _family(lambda s=slug: _juros_last(s))

        _INFL_ERR = ("Índice indisponível — sincronize a fonte "
                     "ddm-inflation (Inflação — DDM) na página "
                     "Sincronização.")
        _POUP_ERR = ("Poupança indisponível — sincronize a fonte "
                     "ddm-poupanca (Poupança — DDM) na página "
                     "Sincronização.")
        _JUROS_ERR = ("Taxa indisponível — sincronize a fonte "
                      "ddm-juros (DDM — juros) na página "
                      "Sincronização.")
        _SGS_DOWN_TIP = ("Série indisponível — sincronize a fonte sgs "
                         "(BCB — SGS) na página Sincronização.")

        def _card(label: str, v: Any, tip: str,
                  chip: dict | None = None,
                  delta: dict | None = None) -> dict[str, Any]:
            """One macro KPI card — value + tooltip + the ladder chip +
            [v2.0.9] the optional "vs mês anterior" delta rider."""
            card = kpi(label, _pct(v), tip)
            if chip:
                card["chip"] = chip
            if delta:
                card["delta"] = delta
            return card

        def _months_of(ym: Any) -> int:
            """The YTD's own month depth (1..12) from a YYYY-MM ref."""
            ym = str(ym or "")
            return int(ym[5:7]) if len(ym) == 7 and ym[5:7].isdigit() else 12

        kpis: list[dict[str, Any]] = []
        for k in enabled:
            # [v2.0.18] The LIVE index/crypto cards (the user's ask): a
            # REAL index level, not an ETF proxy — points for IBOV/S&P/
            # NASDAQ, US$ for BTC/ETH, the vs-previous-close % as the
            # SIGN-BASED delta rider (up green / down red, the stock
            # deltas' own convention), the live source + as-of time in
            # the tooltip. Per-key degradation (the house rule): a key
            # the whole chain misses renders "—" + the honest note —
            # the row never blanks wholesale.
            if k in _LIVE_KEYS:
                row = _live.get(k) or {}
                v = row.get("value")
                prev = row.get("prev_close")
                label = _KPI_TITLES.get(k, k)
                # [v2.0.19] The decimals AND the unit ride the quote's
                # own catalog row (mistral J-S1 — the old value-level
                # rule, 2 decimals under 10.000, made IBOV read
                # "170.703 pts" while the S&P read "5.998,00 pts" on
                # the same row): indices 0 decimals in "pts", crypto/
                # commodities 2 in "US$", DXY plain.
                decimals = row.get("decimals", 2)
                unit = row.get("unit", "usd")
                value_text = None
                if v is not None:
                    body = fmt_num(v, decimals=decimals)
                    value_text = (f"{body} pts" if unit == "pts"
                                  else f"US$ {body}" if unit == "usd"
                                  else body)
                src = row.get("source") or "—"
                as_of = row.get("as_of")
                tip = (f"{label} — cotação ao vivo ({src}); variação "
                       f"vs fechamento anterior."
                       + (f" Atualizado {as_of}." if as_of else ""))
                kpis.append(kpi(label, value_text or "—", tip))
                if v is not None and prev is not None and prev:
                    pct = (v / prev - 1.0) * 100.0
                    # [v2.0.19] openai 3 / claude 4 — an exactly flat
                    # quote (pct == 0) is NEUTRAL, not negative: the old
                    # ``1 if pct > 0 else -1`` painted "0,00%" red (the
                    # renderer's everything-but-1 branch).
                    kpis[-1]["delta"] = {
                        "text": _signed_pct(pct),
                        "dir": (1 if pct > 0
                                else -1 if pct < 0 else 0),
                    }
                continue
            if k == "selic_aa":
                v = _annualize(_sgs_val("selic_aa"))
                kpis.append(_card("Selic (a.a.)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("Taxa Selic diária anualizada (base 252, composta) "
                     "— a taxa básica da economia. "
                     f"Ref: {_sgs_ref('selic_aa')}."
                     " A cor lê a POSTURA da taxa (azul=ultra frouxa, "
                     "verde=neutra, vermelha=restrictiva) — para o "
                     "investidor de renda fixa, taxa alta é bom "
                     "rendimento."),
                    None if v is None else
                    _macro_chip(_juros_color(v)),
                    delta=_delta(v, _annualize(_prev_daily("selic_aa")))))
            elif k == "cdi_aa":
                v = _annualize(_sgs_val("cdi_aa"))
                kpis.append(_card("CDI (a.a.)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("CDI diário anualizado (base 252, composto) — a "
                     "taxa do interbank que remunera CDBs e fundos DI. "
                     f"Ref: {_sgs_ref('cdi_aa')}."
                     " A cor lê a POSTURA da taxa (azul=ultra frouxa, "
                     "verde=neutra, vermelha=restrictiva) — para o "
                     "investidor de renda fixa, taxa alta é bom "
                     "rendimento."),
                    None if v is None else
                    _macro_chip(_juros_color(v)),
                    delta=_delta(v, _annualize(_prev_daily("cdi_aa")))))
            elif k == "meta_selic":
                v = _sgs_val("meta_selic")
                kpis.append(_card("Meta Selic", v,
                    _SGS_DOWN_TIP if v is None else
                    ("Meta Selic definida pelo Copom — a taxa que orienta "
                     "a política monetária. "
                     f"Ref: {_sgs_ref('meta_selic')}."
                     " A cor lê a POSTURA da taxa (azul=ultra frouxa, "
                     "verde=neutra, vermelha=restrictiva) — para o "
                     "investidor de renda fixa, taxa alta é bom "
                     "rendimento."),
                    None if v is None else
                    _macro_chip(_juros_color(v))))
            elif k == "selic_mercado_mes":
                # [v1.28.3] The Juros family's Selic — the DDM
                # monthly read ("selic from mercado, they are slightly
                # different") vs the SGS daily annualization above.
                j = juros.get("selic") or {}
                ok = j.get("status") == "ok"
                v = j.get("month_value") if ok else None
                kpis.append(_card("Selic mercado — mês", v,
                    _JUROS_ERR if not ok else
                    (f"Taxa Selic mensal do mercado (DDM — juros) — a "
                     f"leitura de {_ym_label(j.get('ref_date'))} que a "
                     "página Mercado → Juros mostra; a média no ano: "
                     f"{_pct(j.get('media_no_ano'))}."),
                    None if v is None else _macro_chip(_juros_color(v)),
                    delta=_delta(v, _prev_ddm("selic"))))
            elif k == "selic_mercado_12m":
                j = juros.get("selic") or {}
                ok = j.get("status") == "ok"
                v = j.get("media_12m") if ok else None
                kpis.append(_card("Selic mercado — 12m", v,
                    _JUROS_ERR if not ok else
                    ("Média das taxas Selic dos últimos 12 meses "
                     "(DDM — juros) — o nível de juros que suaviza os "
                     "movimentos do Copom."),
                    None if v is None else _macro_chip(_juros_color(v))))
            elif k == "cdi_mercado_mes":
                j = juros.get("cdi") or {}
                ok = j.get("status") == "ok"
                v = j.get("month_value") if ok else None
                kpis.append(_card("CDI mercado — mês", v,
                    _JUROS_ERR if not ok else
                    (f"CDI mensal do mercado interbancário (DDM — juros) "
                     f"— leitura de {_ym_label(j.get('ref_date'))}; a "
                     f"média no ano: {_pct(j.get('media_no_ano'))}."),
                    None if v is None else _macro_chip(_juros_color(v)),
                    delta=_delta(v, _prev_ddm("cdi"))))
            elif k == "cdi_mercado_12m":
                j = juros.get("cdi") or {}
                ok = j.get("status") == "ok"
                v = j.get("media_12m") if ok else None
                kpis.append(_card("CDI mercado — 12m", v,
                    _JUROS_ERR if not ok else
                    ("Média do CDI dos últimos 12 meses (DDM — juros)."),
                    None if v is None else _macro_chip(_juros_color(v))))
            elif k == "meta_selic_mercado_mes":
                j = juros.get("meta_selic") or {}
                ok = j.get("status") == "ok"
                v = j.get("month_value") if ok else None
                kpis.append(_card("Meta Selic mercado — mês", v,
                    _JUROS_ERR if not ok else
                    (f"Meta Selic mensal do Copom (DDM — juros) — leitura "
                     f"de {_ym_label(j.get('ref_date'))}; a média no ano: "
                     f"{_pct(j.get('media_no_ano'))}."),
                    None if v is None else _macro_chip(_juros_color(v)),
                    delta=_delta(v, _prev_ddm("meta_selic"))))
            elif k == "meta_selic_mercado_12m":
                j = juros.get("meta_selic") or {}
                ok = j.get("status") == "ok"
                v = j.get("media_12m") if ok else None
                kpis.append(_card("Meta Selic mercado — 12m", v,
                    _JUROS_ERR if not ok else
                    ("Média da Meta Selic dos últimos 12 meses (DDM — "
                     "juros)."),
                    None if v is None else _macro_chip(_juros_color(v))))
            elif k == "tr":
                v = _sgs_val("tr")
                # [v2.0.13] FOUR decimals + the TR's own ladder chip
                # (the user's ask): SGS série 226 publishes the
                # monthly-equivalent TR with 4 decimal places (0,1715
                # — the ptax convention) and 2 decimals rounded every
                # regime move onto the same "0,17". The chip reads the
                # yield's generosity (the poupança family's
                # monotonic-UP ladder — TR is the poupança formula's
                # own base).
                kpis.append(kpi("TR", _pct(v, 4),
                    _SGS_DOWN_TIP if v is None else
                    ("Taxa Referencial — base da poupança (0,5% a.m. "
                     "+ TR acima de Selic 8,5% a.a.) e de contratos "
                     "indexados. "
                     f"Ref: {_sgs_ref('tr')}.") ))
                if v is not None:
                    kpis[-1]["chip"] = _macro_chip(_tr_color(v))
                    # [v2.0.14] FOUR decimals + the TR-sized threshold
                    # (claude 5 + mistral E-S3): the TR moves ±0,003 a
                    # month — the shared 2-decimal/5e-3 gate suppressed
                    # every real move.
                    # [v2.0.15] deepseek 6 — the gate moved to the display
                    # step (5e-4).
                    # [v2.0.16] openai 2 + deepseek 3 — the gate is the
                    # DISPLAY CHANGE itself: the chip fires exactly when
                    # the card's 4-decimal read actually changes
                    # (round(now, 4) != round(prev, 4)). The fixed 5e-4
                    # step had two edge classes: a 0,00032 move that
                    # CROSSED a rounding boundary (0,17206 → 0,17238
                    # displays 0,1721 → 0,1724) was suppressed while the
                    # card visibly changed; deepseek's own test vector
                    # (0,17154 → 0,17160) showed the same hole. The
                    # chip and the card can no longer disagree.
                    _pv = _prev_daily("tr")
                    _d = None
                    try:
                        # [v2.0.17] deepseek 7 — the chip reads the
                        # ROUNDED pair the card displays, not the raw
                        # difference: a 0,00021 move that crosses TWO
                        # display steps (0,1713 → 0,1716) used to read
                        # "+0,0002 p.p." while the card itself moved
                        # 0,0003 — the gate compares the rounded pair,
                        # the text now reads the same pair, so the chip
                        # and the card can never disagree.
                        _rv = round(float(v), 4)
                        _rp = (round(float(_pv), 4)
                               if _pv is not None else None)
                        if _rp is not None and _rv != _rp:
                            _d = _delta(_rv, _rp, decimals=4,
                                        threshold=0.0)
                    except (TypeError, ValueError):
                        _d = None
                    if _d:
                        kpis[-1]["delta"] = _d
            elif k == "ipca_mes":
                last = _mon("ipca")
                v = last.get("value")
                kpis.append(_card("IPCA (mês)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("IPCA — variação do mês (a meta do Copom é 3% a.a.). "
                     f"Ref: {_fmt_date(last.get('ref_date'))}."),
                    None if v is None else _macro_chip(_imes_color(v)),
                    delta=_delta(v, _prev_monthly(monthly.get("ipca") or []))))
            elif k == "ipca_ano":
                # [v1.28.3] The Inflação page's "IPCA — ano" — the
                # year-to-date acumulado from the SAME ddm-inflation
                # read that page shows (the SGS series the (mês)/(12m)
                # cards read carries no year acumulado).
                i = infl.get("ipca") or {}
                ok = i.get("status") == "ok"
                v = i.get("year_acumulado") if ok else None
                kpis.append(_card("IPCA — ano", v,
                    _INFL_ERR if not ok else
                    (f"IPCA acumulado no ano — variação de jan a "
                     f"{_ym_label(i.get('ref_date'))} (IBGE — a mesma "
                     "leitura da página Mercado → Inflação)."),
                    None if v is None else _macro_chip(
                        _iacum_color(v, _months_of(i.get("ref_date"))))))
            elif k == "ipca_12m":
                last = _mon("ipca")
                v = _mon_12m("ipca")
                kpis.append(_card("IPCA (12m)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("IPCA acumulado em 12 meses — a leitura do calendário "
                     "de metas do Copom (a meta atual é 3%). "
                     f"Ref: {_fmt_date(last.get('ref_date'))}."),
                    None if v is None else _macro_chip(_iacum_color(v))))
            elif k == "igpm_mes":
                last = _mon("igpm")
                v = last.get("value")
                kpis.append(_card("IGP-M (mês)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("IGP-M — variação do mês (preços ao produtor). "
                     f"Ref: {_fmt_date(last.get('ref_date'))}."),
                    None if v is None else _macro_chip(_imes_color(v)),
                    delta=_delta(v, _prev_monthly(monthly.get("igpm") or []))))
            elif k == "igpm_ano":
                i = infl.get("igpm") or {}
                ok = i.get("status") == "ok"
                v = i.get("year_acumulado") if ok else None
                kpis.append(_card("IGP-M — ano", v,
                    _INFL_ERR if not ok else
                    (f"IGP-M acumulado no ano — variação de jan a "
                     f"{_ym_label(i.get('ref_date'))} (FGV — o índice "
                     "que indexa aluguéis e contratos)."),
                    None if v is None else _macro_chip(
                        _iacum_color(v, _months_of(i.get("ref_date"))))))
            elif k == "igpm_12m":
                last = _mon("igpm")
                v = _mon_12m("igpm")
                kpis.append(_card("IGP-M (12m)", v,
                    _SGS_DOWN_TIP if v is None else
                    ("IGP-M acumulado em 12 meses — o índice de preços ao "
                     "produtor que indexa aluguéis e contratos. "
                     f"Ref: {_fmt_date(last.get('ref_date'))}."),
                    None if v is None else _macro_chip(_iacum_color(v))))
            elif k == "inpc_mes":
                i = infl.get("inpc") or {}
                ok = i.get("status") == "ok"
                v = i.get("month_value") if ok else None
                kpis.append(_card("INPC (mês)", v,
                    _INFL_ERR if not ok else
                    (f"INPC — variação de {_ym_label(i.get('ref_date'))} "
                     "(IBGE — o IPCA é o índice amplo; o INPC cobre as "
                     "famílias com renda de até 5 salários mínimos). "
                     f"Acumulado no ano: "
                     f"{_pct(i.get('year_acumulado'))}."),
                    None if v is None else _macro_chip(_imes_color(v)),
                    delta=_delta(v, _prev_ddm("inpc"))))
            elif k == "inpc_ano":
                i = infl.get("inpc") or {}
                ok = i.get("status") == "ok"
                v = i.get("year_acumulado") if ok else None
                kpis.append(_card("INPC — ano", v,
                    _INFL_ERR if not ok else
                    (f"INPC acumulado no ano — variação de jan a "
                     f"{_ym_label(i.get('ref_date'))} (IBGE)."),
                    None if v is None else _macro_chip(
                        _iacum_color(v, _months_of(i.get("ref_date"))))))
            elif k == "inpc_12m":
                i = infl.get("inpc") or {}
                ok = i.get("status") == "ok"
                v = i.get("acumulado_12m") if ok else None
                kpis.append(_card("INPC (12m)", v,
                    _INFL_ERR if not ok else
                    ("INPC acumulado em 12 meses (janela móvel) — a "
                     "leitura que acompanha a remuneração de salários e "
                     "contratos. Fonte: IBGE (DDM Inflação)."),
                    None if v is None else _macro_chip(_iacum_color(v))))
            elif k == "poupanca_mes":
                ok = poup is not None and poup.get("status") == "ok"
                v = poup.get("month_value") if ok else None
                kpis.append(_card("Poupança (mês)", v,
                    _POUP_ERR if not ok else
                    (f"Rendimento da caderneta em "
                     f"{_ym_label(poup.get('ref_date'))} — 0,5% a.m. + TR "
                     "quando a Selic está acima de 8,5% a.a.; 70% da "
                     "Selic + TR abaixo. Acumulado no ano: "
                     f"{_pct(poup.get('acumulado_no_ano'))}."),
                    None if v is None else _macro_chip(_pmes_color(v)),
                    delta=_delta(v, _prev_ddm("poupanca"))))
            elif k == "poupanca_ano":
                # [v1.28.3] "Poupança — ano" — the year-to-date
                # acumulado_no_ano from ddm-poupanca (the Poupança
                # page's own reading).
                ok = poup is not None and poup.get("status") == "ok"
                v = poup.get("acumulado_no_ano") if ok else None
                kpis.append(_card("Poupança — ano", v,
                    _POUP_ERR if not ok else
                    (f"Rendimento da caderneta acumulado de jan a "
                     f"{_ym_label(poup.get('ref_date'))} — o que a "
                     "poupança pagou neste ano."),
                    None if v is None else _macro_chip(
                        _pacum_color(v, _months_of(poup.get("ref_date"))))))
            elif k == "poupanca_12m":
                ok = poup is not None and poup.get("status") == "ok"
                v = poup.get("acumulado_12m") if ok else None
                kpis.append(_card("Poupança (12m)", v,
                    _POUP_ERR if not ok else
                    ("Poupança acumulada em 12 meses — o que a caderneta "
                     "pagou (a comparação com IPCA e CDI está em Mercado "
                     "→ Poupança)."),
                    None if v is None else _macro_chip(_pacum_color(v))))
            elif k == "usd_brl":
                v = _sgs_val("usd_brl")
                kpis.append(kpi("USD/BRL (ptax)", _brl4(v),
                    _SGS_DOWN_TIP if v is None else
                    ("Dólar venda — taxa ptax de fechamento. "
                     f"Ref: {_sgs_ref('usd_brl')}.") ))
            elif k == "eur_brl":
                # [v2.1.3] the euro twin — the same SGS read, its own
                # ref date; the down-tip teaches the sync (série 21620).
                v = _sgs_val("eur_brl")
                kpis.append(kpi("EUR/BRL (ptax)", _brl4(v),
                    _SGS_DOWN_TIP if v is None else
                    ("Euro venda — taxa de câmbio de fechamento "
                     f"(SGS série 21620). Ref: {_sgs_ref('eur_brl')}.") ))
        # [v2.0.18] Every card carries its catalog KEY — the Painel's
        # direct drag-and-drop reads data-painel-key to persist the new
        # order into home.kpis (the kpis list is 1:1 with `enabled`:
        # every branch above appends exactly one card, unknown keys
        # never reach the loop — filtered at read).
        for _card_row, _k in zip(kpis, enabled):
            _card_row["key"] = _k
        if _live_missing:
            # [v2.0.19] The chain grew (Yahoo→TradingView→Binance→
            # Stooq→brapi); the note names it, and the per-failure
            # warning lines land in the 📜 drawer + console (live.py's
            # own _log).
            kpis_note_live = (
                "Cotação ao vivo indisponível para "
                + ", ".join(_KPI_TITLES.get(k, k) for k in _live_missing)
                + " — nenhuma fonte respondeu "
                "(Yahoo/TradingView/Binance/Stooq/brapi). "
                "O card recupera sozinho na próxima atualização.")
        # ── [v2.0.9] The freshness line (openai's roadmap #3): the
        # source, the last observation, the last successful sync and
        # the missing-month warning — beside the KPIs it describes.
        # [v2.0.11] A source the overview NEEDS is always present in
        # the line (openai 1.10): an ok-but-empty source (a fresh
        # install, an empty DB after a sync) used to be OMITTED
        # entirely — the KPI showed nothing and the line showed no
        # "sem observações" warning. The part rides with last_obs=None
        # and freshness_line() renders the missing-observation state.
        parts: list[dict[str, Any]] = []
        if sgs:
            _lasts = [str(r.get("ref_date") or "") for r in sgs.values()
                      if r.get("ref_date")]
            parts.append({"label": "BCB SGS", "sync": "sgs",
                          "last_obs": (max(_lasts) if _lasts else None)})
        for _label, _sync, _src, _keys in (
                ("DDM Inflação", "ddm-inflation", infl,
                 ("ipca_ano", "inpc_mes", "inpc_ano", "inpc_12m")),
                ("DDM Juros", "ddm-juros", juros,
                 ("selic_mercado_mes", "cdi_mercado_mes",
                  "meta_selic_mercado_mes")),
                ("DDM Poupança", "ddm-poupanca", poup,
                 ("poupanca_mes", "poupanca_ano", "poupanca_12m"))):
            if not (set(_keys) & need):
                continue
            _src = _src or {}
            _lo = _src.get("ref_date") if _src.get("status") == "ok" else None
            # [v2.0.11] status ok but no ref_date → the part STILL rides
            # (last_obs None) — the line's "sem observações" state names
            # the source instead of dropping it.
            if _src.get("status") == "ok" or _lo:
                parts.append({"label": _label, "sync": _sync,
                              "last_obs": (str(_lo) if _lo else None),
                              "monthly": True})
        freshness = None
        if parts:
            from webui.services.freshness import freshness_line
            from skills._freshness import get_freshness
            try:
                freshness = freshness_line(parts, get_freshness())
            except Exception:
                freshness = None
        live_note = (kpis_note_live if _live_missing else None)
        return kpis, note, freshness, live_note

    # ── shared quote map (cotahist) ─────────────────────────────────────────
    @staticmethod
    def _quotes(snap: dict | None) -> dict[str, dict[str, Any]] | None:
        """ticker → latest quote row; None when cotahist is unavailable.

        [v1.19 fix 1] Takes the ALREADY-FETCHED snapshot — overview() used
        to call market_snapshot() twice (once here, once in
        _ranking_cards), doubling the heavy query per request.
        """
        if not snap or snap.get("status") != "ok":
            return None
        return {s["ticker"]: s for s in snap.get("symbols", [])}

    # ── [v1.28.3] ticker cards (home.ticker_kpis — any share-like) ──────────
    @staticmethod
    def _kind_label(bdi_code: int | None, ticker: str) -> str:
        """The instrument badge — the snapshot's bdi_code, the *34/35/36
        suffix as the fallback (a quotes_for row missed by the snapshot
        still carries bdi; a totally unknown paper reads "Ativo")."""
        if bdi_code in _KIND_BY_BDI:
            return _KIND_BY_BDI[bdi_code]
        return "BDR" if _is_bdr(ticker) else "Ativo"

    def _ticker_cards(self, quotes: dict | None,
                       tickers: list[str] | None = None) -> list[dict[str, Any]]:
        """One quote card per home.ticker_kpis entry — close + signed
        day % + the 52-week range + the day volume, ANY share-like
        instrument (ações, FIIs, ETFs, BDRs).

        [v1.28.3] The card gained the extras the MEDIUM size buys
        ("in length a bit bigger to display more info"): the price pill
        (the Ações 26-range palette) and the 52-week POSITION bar
        (pos_52 — where the close sits between low and high, painted
        with the same band color) over the Volume (dia) row.

        Quotes come from the SAME snapshot the cards read; a symbol the
        snapshot window missed (illiquid, silent 10+ sessions) falls
        back to quotes_for() — its own last session, the honest "last
        traded" price. A symbol absent everywhere still renders — a
        degraded card with "—" cells (per-card degradation, the house
        rule). The 52-week range rides ONE range_52w() call for the
        whole list.

        [v2.1.0] ``tickers`` — the GRID's ticker order (the layout's
        ticker:* ids, in flat order). None reads the legacy list (the
        seed path).
        """
        if tickers is None:
            tickers = _ticker_kpis()
        else:
            # the same shape guard the legacy read applies (typos drop)
            seen: set[str] = set()
            tickers = [t for t in (str(x).strip().upper() for x in tickers)
                       if _TICKER_RE.match(t) and not (t in seen or seen.add(t))]
        if not tickers:
            return []

        qmap: dict[str, dict[str, Any]] = dict(quotes or {})
        missing = [t for t in tickers if t not in qmap]
        if missing:
            res = _quotes_for(missing)
            if res.get("status") == "ok":
                for s in res.get("symbols", []):
                    qmap[s["ticker"]] = s

        r52: dict[str, dict[str, Any]] = {}
        res = _range_52w(tickers)
        if res.get("status") == "ok":
            r52 = {r["ticker"]: r for r in res.get("symbols", [])}

        # [v1.28.3] The SPARKLINE series — the same 52-week window
        # as r52, as the close series (≤40 points). ONE call for the
        # whole list; a symbol absent from the window degrades to a
        # spark-less card (the chart band renders the empty state).
        spark: dict[str, list[float]] = {}
        res = _series_52w(tickers)
        if res.get("status") == "ok":
            spark = {s["ticker"]: s["points"]
                     for s in res.get("symbols", []) if s.get("points")}

        out: list[dict[str, Any]] = []
        for tk in tickers:
            q = qmap.get(tk) or {}
            rng = r52.get(tk) or {}
            kind = self._kind_label(q.get("bdi_code"), tk)
            name = (q.get("name") or "").strip()
            close = q.get("close")
            high = rng.get("high_52")
            low = rng.get("low_52")
            out.append({
                "ticker": tk,
                "name": name,
                "kind": kind,
                "value": _quote_text(close),
                "price": _price_pill(close),
                "variation": _signed_pct(q.get("variation_pct")),
                "high_52": _brl2(high) if high is not None else None,
                "low_52": _brl2(low) if low is not None else None,
                "pos_52": _pos_52(close, high, low),
                # [v1.28.3] the 52-week close series — the chart
                # band's green line, last point = the quoted price (the
                # dashed reference line marks it in the band color).
                "spark": spark.get(tk),
                "volume": (fmt_brl(q.get("volume"))
                           if q.get("volume") else None),
                # [v2.0.20] Negócios (dia) — the session's trade count
                # (the 2×2 bottom grid's fourth cell, the user's ask;
                # COTAHIST's own TOTNEG, same source as Volume).
                "trades": (fmt_num(q.get("trade_count"), decimals=0)
                           if q.get("trade_count") else None),
                "tooltip": (f"{name or tk} · {kind} — cotação e variação do "
                            "último pregão com negócio (COTAHIST); máx/mín "
                            "das últimas 52 semanas; volume financeiro do "
                            "pregão."),
            })
        return out

    # ── index cards (IBOV / SMLL) ───────────────────────────────────────────
    def _index_card(self, code: str, title: str, quotes: dict | None
                    ) -> dict[str, Any]:
        """Top 10 constituents by weight, enriched with value + variation."""
        card: dict[str, Any] = {"key": code.lower(), "title": title,
                                "subtitle": "", "error": None, "items": []}
        try:
            data = _query_index(code)
        except Exception:
            data = {"status": "error"}
        if data.get("status") != "ok" or not data.get("constituents"):
            card["error"] = _INDEX_ERR
            return card

        constituents = data["constituents"][:_card_rows()]
        ref = _fmt_date(data.get("ref_date", ""))
        card["subtitle"] = f"Maiores pesos — carteira de {ref or '-'}"
        card["items"] = [
            {
                "ticker": c["ticker"],
                "name": c.get("company_name") or "",
                "value": _quote_text(quotes.get(c["ticker"], {}).get("close")
                                     if quotes else None),
                "price": _price_pill(
                    quotes.get(c["ticker"], {}).get("close")
                    if quotes else None),
                "variation": _signed_pct(
                    quotes.get(c["ticker"], {}).get("variation_pct")
                    if quotes else None),
                "extra": {"label": "peso",
                          "text": _fmt_weight(c.get("participation"))},
            }
            for c in constituents
        ]
        return card

    # ── cotahist ranking cards ──────────────────────────────────────────────
    def _ranking_cards(self, snap: dict) -> list[dict[str, Any]]:
        """The FOUR kinds (negócios / volumes / altas / baixas) × the FOUR
        universe slices (nativas / ETF / FII / BDR) — sixteen cards.

        [v1.19 fix 1] Takes the ALREADY-FETCHED snapshot (see _quotes).
        [v1.21 fix 1] "Maiores Volumes (R$)" joins after Mais Negócios —
        ranked by the session's FINANCIAL volume (quantidade × preço, the
        cotahist ``volume`` column); the quote rides as the row's extra.
        [v1.28.1/v1.28.3] the BDR twins (Maiores Altas / Maiores Quedas
        BDR) — same rows, same liquidity gate, scoped by the shared
        is_bdr predicate. [v1.28.10] the family COMPLETE: every kind
        gains its ETF + FII + BDR slices ("create Maiores Altas and
        Maiores Quedas for ETF and FII same way as it was created for
        BDR" + "create mais negocios, maiores volumes — ETF FII BDR").
        Universe scoping: nativas = bdi 2, ETF = bdi 14, FII = bdi 12,
        BDR = the is_bdr ticker predicate (suffix 34/35/36 — the
        no-forked-predicates rule). The altas/baixas liquidity gate
        (>= 100 negócios) applies to EVERY slice; negócios/volumes never
        had one and keep it that way.
        """
        if snap.get("status") != "ok":
            err = {"subtitle": "", "error": _COTAHIST_ERR, "items": []}
            return [{"key": k, "title": t, **err}
                    for k, t in _COTAHIST_CARDS]

        session = _fmt_date(snap.get("session_date", "")) or "-"
        symbols = snap.get("symbols", [])
        sub = f"Pregão de {session}"

        def row(s: dict[str, Any], extra: dict | None = None) -> dict[str, Any]:
            # [v1.28.3] The STANDARDIZED ranking row —
            # "ticker - that extra info - price - %": the extra (peso,
            # negócios, volume…) rides right after the ticker and the
            # PRICE is always the row's main value (pill). The NAME
            # moves to the tooltip when an extra exists (the client
            # shows it in the info slot otherwise).
            return {
                "ticker": s["ticker"],
                "name": s["name"],
                "value": _quote_text(s.get("close")),
                "price": _price_pill(s.get("close")),
                "variation": _signed_pct(s.get("variation_pct")),
                "extra": extra,
            }

        top = _card_rows()

        def trades_card(key: str, title: str,
                        universe: list[dict[str, Any]]) -> dict[str, Any]:
            # Mais negócios — by trade_count (volume as the row's context).
            data = sorted(universe,
                          key=lambda s: -s["trade_count"])[:top]
            return {
                "key": key, "title": title, "subtitle": sub, "error": None,
                "items": [row(s, {"label": "negócios",
                                  "text": fmt_num(s["trade_count"],
                                                  decimals=0)})
                          for s in data],
            }

        def volume_card(key: str, title: str,
                        universe: list[dict[str, Any]]) -> dict[str, Any]:
            # Maiores volumes — financial volume (quantidade × preço);
            # the row STANDARDIZED with every other card: the VOLUME
            # rides the info slot, the COTAÇÃO is the main value (pill).
            data = sorted(universe,
                          key=lambda s: -s.get("volume") or 0.0)[:top]
            return {
                "key": key, "title": title, "subtitle": sub, "error": None,
                "items": [row(s, {"label": "volume",
                                  "text": fmt_brl(s.get("volume") or 0.0)})
                          for s in data],
            }

        def movers_cards(key_up: str, title_up: str, key_down: str,
                         title_down: str,
                         universe: list[dict[str, Any]]
                         ) -> list[dict[str, Any]]:
            # Variações — close vs previous session, liquidity-gated
            # (the same >= 100-trades gate on every slice: an illiquid
            # one-lot print would own ANY instrument's ranking).
            liquid = [s for s in universe
                      if s.get("variation_pct") is not None
                      and s["trade_count"] >= _MIN_TRADES]
            gainers = sorted(liquid,
                             key=lambda s: -s["variation_pct"])[:top]
            losers = sorted(liquid,
                            key=lambda s: s["variation_pct"])[:top]
            return [
                {"key": key_up, "title": title_up, "subtitle": sub,
                 "error": None, "items": [row(s) for s in gainers]},
                {"key": key_down, "title": title_down, "subtitle": sub,
                 "error": None, "items": [row(s) for s in losers]},
            ]

        # The universe slices: the snapshot spans equities / FIIs / ETFs
        # / BDRs and every row carries its bdi_code (2=ação, 12=FII,
        # 14=ETF) — the BDR cut rides the shared is_bdr predicate
        # (suffix 34/35/36), same as the v1.28.1 BDR cards.
        natives = [s for s in symbols if s.get("bdi_code") == 2]
        etfs = [s for s in symbols if s.get("bdi_code") == 14]
        fiis = [s for s in symbols if s.get("bdi_code") == 12]
        bdrs = [s for s in symbols if _is_bdr(s["ticker"])]

        trades = [
            trades_card("negocios", "Mais Negócios", natives),
            trades_card("negocios_etf", "Mais Negócios ETF", etfs),
            trades_card("negocios_fii", "Mais Negócios FII", fiis),
            trades_card("negocios_bdr", "Mais Negócios BDR", bdrs),
        ]
        volumes = [
            volume_card("volumes", "Maiores Volumes (R$)", natives),
            volume_card("volumes_etf", "Maiores Volumes (R$) ETF", etfs),
            volume_card("volumes_fii", "Maiores Volumes (R$) FII", fiis),
            volume_card("volumes_bdr", "Maiores Volumes (R$) BDR", bdrs),
        ]
        mover_pairs = [
            movers_cards("altas", "Maiores Altas",
                         "baixas", "Maiores Baixas", natives),
            movers_cards("altas_etf", "Maiores Altas ETF",
                         "baixas_etf", "Maiores Quedas ETF", etfs),
            movers_cards("altas_fii", "Maiores Altas FII",
                         "baixas_fii", "Maiores Quedas FII", fiis),
            movers_cards("altas_bdr", "Maiores Altas BDR",
                         "baixas_bdr", "Maiores Quedas BDR", bdrs),
        ]
        # Gainers first, then the losers — the catalog's order
        # (altas × 4 universes, then baixas × 4).
        return (trades + volumes
                + [pair[0] for pair in mover_pairs]
                + [pair[1] for pair in mover_pairs])

    # ── [v2.1.0] THE ALERT CARDS — the grid's fourth widget family ──────────
    # mistral's review suggestion (~100% reuse of the IR payload): "a
    # Painel card listing open DARFs (code · valor · vencimento) with the
    # 🚨/⏰ flags, linking to the IR subtab — a DARF due in 5 days should
    # not require opening Carteira → IR". The first cross-family citizen
    # of the flat layout (alert:darfs), seeded at the END of the grid so
    # the macro row still opens the page; drag it wherever it belongs.
    #
    # [v2.1.1] THE PAID REGISTRY ROUNDS IT OUT (the user's ask: "should
    # just display upcomming DARFs to pay, or have on carteira a way to
    # set that those old ones were paid" — BOTH): the IR month table's
    # new "DARF liquidado" toggle writes portfolio store's
    # ir_darfs_paid (user + month), and this card reads the SAME
    # registry — a paid month's DARFs never render, so 🚨 means
    # genuinely open again (the v2.1.0 "permanent false alarm" the
    # reviews flagged: minimax 2 + claude 3). The order answers the
    # other half: ⏳/⏰ (soonest due first) THEN 🚨 (the most recent
    # overdue first — the oldest paid-or-not is the least actionable),
    # capped at 5 with an honest "+N em atraso — marque os pagos no 🧾
    # IR" overflow line. And a FAILED IR walk renders a DEGRADED card
    # (openai 1.1) — never "nenhum DARF a pagar" over a broken store.
    @staticmethod
    def _alert_cards(keys: set[str]) -> list[dict[str, Any]]:
        def _empty_card(items: list[dict[str, Any]],
                        error: str | None = None) -> dict[str, Any]:
            card: dict[str, Any] = {
                "key": "darfs", "title": "⚠️ DARFs em aberto",
                "subtitle": "Estimativa — marque os pagos no 🧾 IR",
                "href": "/webui/carteira",
                "items": items,
                "empty": "Nenhum DARF em aberto — nada vencido ou a "
                         "vencer sem pagamento registrado. Os DARFs "
                         "estimados de cada mês aparecem aqui quando o "
                         "vencimento chega; os pagos saem ao marcar o "
                         "mês no 🧾 IR da Carteira.",
                "tooltip": "Os DARFs estimados do 🧾 IR (mês a mês) "
                           "EM ABERTO: 🚨 vencido e não marcado como "
                           "pago · ⏰ vence nos próximos 10 dias · ⏳ o "
                           "mês em curso ainda se move. Os meses "
                           "marcados como pagos no 🧾 IR da Carteira "
                           "saem daqui. Clique para abrir a Carteira → "
                           "👤 usuário → 🧾 IR."}
            if error:
                card["error"] = error
            return card
        cards: list[dict[str, Any]] = []
        if "darfs" in keys:
            cards.append(HomeService._darf_alert_card(_empty_card))
        if "prov" in keys:
            cards.append(HomeService._prov_alert_card())
        if "dfp" in keys:
            cards.append(HomeService._dfp_alert_card())
        # [v2.1.7] the two LAST twins ("we can add new widget for last
        # provents as well" + "for last financil statements as well")
        if "prov_last" in keys:
            cards.append(HomeService._prov_last_card())
        if "dfp_last" in keys:
            cards.append(HomeService._dfp_last_card())
        return cards

    @staticmethod
    def _darf_alert_card(_empty_card) -> dict[str, Any]:
        try:
            from webui.services.ir_helper import attach_darf_payments, ir_report
            rep = ir_report("all")
        except Exception:
            # a store-less / broken IR walk NEVER reads as "zero open
            # DARFs" (openai 1.1 — a calculation failure is not a
            # successful empty calculation): the degraded card asks the
            # user to check the IR.
            return _empty_card([], error="Não foi possível consultar "
                                        "os DARFs — verifique o 🧾 IR "
                                        "na Carteira.")
        # the paid registry (user_id → paid month set) — the same
        # key the IR table's toggle writes — + [v2.1.4] the FULL
        # LIFECYCLE payments (one derived status per month: aguardando ·
        # pago parcialmente · divergência · vencido · pago — the same
        # read the IR table's rows and the 💳 dialog ship).
        paid_by_user: dict[Any, set[str]] = {}
        payments: dict[tuple[Any, str], list[dict]] = {}
        try:
            from webui.services.portfolio import portfolio_service
            _psvc = portfolio_service()
            paid_by_user = _psvc.ir_darfs_paid()
            payments = _psvc.ir_darf_payments()
        except Exception:
            pass
        try:
            attach_darf_payments(rep, paid_by_user, payments)
        except Exception:
            pass
        items: list[dict[str, Any]] = []
        overdue_extra = 0
        multi = len(rep.get("users") or []) > 1
        for u in rep.get("users") or []:
            for m in u.get("months") or []:
                if not m.get("darfs"):
                    continue
                month = str(m.get("month") or "")
                # [v2.1.4] the DERIVED status decides (the ✓ flag AND
                # the payments — one ladder everywhere): a month the
                # payments cover never alarms again.
                ds = m.get("darf_status") or {}
                if ds.get("status") == "pago":
                    continue
                # only the months that ASK for attention: overdue 🚨 /
                # soon ⏰ + the month still in progress ⏳ + [v2.1.4]
                # a PARTIAL payment (something paid, something open —
                # the remaining is the alarm) or a DIVERGÊNCIA.
                att = m.get("darf_attention")
                partial = ds.get("status") in ("parcial", "divergencia")
                if (att not in ("overdue", "soon") and
                        not m.get("in_progress") and not partial):
                    continue
                flag = ("🟡" if ds.get("status") == "parcial" else
                        "⚠️" if ds.get("status") == "divergencia" else
                        "🚨" if att == "overdue"
                        else "⏰" if att == "soon" else "⏳")
                due_iso = str(m.get("due_date") or "")
                due_br = (f"{due_iso[8:10]}/{due_iso[5:7]}/{due_iso[:4]}"
                          if len(due_iso) >= 10 else due_iso)
                # the VALUE reads the OPEN part (what is left to pay) on
                # a partially-paid month — the estimate stands otherwise.
                # [v2.1.5] openai 18 — a DIVERGÊNCIA reads the DIFFERENCE
                # (paid vs estimate — the discrepancy IS the alarm);
                # the old cell kept showing the estimate under a
                # "⚠️ divergência" flag that disputed it.
                value_br = str(m.get("due_total_br") or "")
                from webui.ports import fmt_brl as _fb
                if ds.get("status") == "parcial" and ds.get("remaining"):
                    value_br = _fb(float(ds.get("remaining") or 0.0))
                elif (ds.get("status") == "divergencia"
                      and abs(float(ds.get("diff") or 0.0)) > 0.005):
                    value_br = _fb(abs(float(ds.get("diff") or 0.0)))
                for d in m.get("darfs") or []:
                    items.append({
                        "flag": flag,
                        "code": str(d.get("code") or ""),
                        "value_br": value_br,
                        "due_br": due_br,
                        "month_br": str(m.get("month_br") or ""),
                        "user": str(u.get("user_name") or ""),
                        "show_user": multi,
                        # [v2.1.1 · the ratio rework] the machine pair
                        # the ✓ marcar pago button on THIS card posts
                        # (the same POST /ir/darf_paid the IR table's
                        # own button makes — the management right where
                        # the alarm is).
                        "user_id": u.get("user_id"),
                        "month": month,
                        # ⏳/⏰ first (soonest due), then 🚨 (most
                        # RECENT overdue first — the actionable one):
                        # rank 0 asc by due date, rank 1 desc (the
                        # 9999-complement inverts the ISO string).
                        "sort": (0 if flag != "🚨" else 1,
                                 due_iso if flag != "🚨"
                                 else _date_desc_key(due_iso),
                                 str(d.get("code") or "")),
                    })
        items.sort(key=lambda x: x["sort"])
        # cap at 5 — the dropped ones name themselves (the honest
        # overflow, not a silent cut).
        # [v2.1.2] mistral L-O4 — the overflow copy is NEUTRAL: the sort
        # reads ⏳/⏰ first, so the hidden tail is 🚨 only when ≥5
        # in-progress items filled the card — "+N em atraso" mislabeled
        # ⏳ months as overdue. The line names them what they are: open
        # DARFs of any flag.
        shown = items[:5]
        if len(items) > 5:
            overdue_extra = len(items) - 5
        card = _empty_card(shown)
        if overdue_extra:
            card["extra_br"] = (f"+{overdue_extra} outros DARFs em aberto "
                                f"— marque os pagos no 🧾 IR")
        return card

    # ── [v2.1.3] 📅 PRÓXIMOS PROVENTOS. [v2.1.4] THE DPA + TABS REWORK
    #    (the user's asks: "make it display just DPA - not total amount
    #    $ that i will get by date - just ticker and if dividend or jpc,
    #    etc / DPA / Ex-date" + "make tab it to ALL tickers and My
    #    assets, that way i can see upcoming DVA for the companyes i own
    #    and all others as well"): the card now ships TWO tabbed lists —
    #    MINHA CARTEIRA (the CURRENTLY-HELD tickers only — the same
    #    owned-only rule the demonstrações card got: sold tickers stay
    #    out) and TODOS (every ticker in the dividends DBs — B3 +
    #    DDM-agenda — with an announced DPA still to come), each row
    #    reading TICKER · TIPO | DPA | DATA COM. No position math on the
    #    rows (the DPA is the same number for everyone); the net-value
    #    walk lives on the 📅 Agenda da Carteira, where the positions
    #    belong.
    @staticmethod
    def _held_tickers() -> set[str]:
        """[v2.1.4] The tickers the book CURRENTLY OWNS (long, > 0) —
        across every user/account (the sold tickers stay out: "dont
        include ones i have sold already, just what i current own")."""
        try:
            from webui.services.portfolio import portfolio_service
            snap = portfolio_service()._snapshot()
            svc = portfolio_service()
            held: set[str] = set()
            for acc in snap["accounts"]:
                acc_txs = [t for t in snap["txs"]
                           if t.get("account_id") == acc["id"]]
                if not acc_txs:
                    continue
                raw, _shorts = svc._replay_for(acc["id"], acc_txs)
                for tk, pos in raw.items():
                    if pos.get("qty", 0.0) > 1e-9:
                        held.add(tk)
            return held
        except Exception:
            return set()

    @staticmethod
    def _b3_stocks_by_cotahist() -> set[str] | None:
        """[v2.1.6] openai 12 — the COTAHIST BDI fallback for the 📅
        TODOS universe. Every ticker that PRINTED as bdi 2 (ação à
        vista — the same class the instruments table's
        SHARES·EQUITY-CASH·MERCADO A VISTA trio selects) joined against
        the bridge's tickers; None when cotahist is unavailable (the
        caller then falls through to the suffix rule).
        """
        try:
            from data_sources.b3.cotahist.catalog import connect as _cc
            conn = _cc(read_only=True)
            try:
                return {str(r[0] or "").upper() for r in conn.execute(
                    "SELECT DISTINCT symbol FROM cotahist"
                    " WHERE bdi_code = 2 AND market_type IN (10, 20)"
                    "   AND (spec_code IS NULL OR"
                    "        UPPER(TRIM(spec_code)) NOT LIKE 'DIR/REC%')"
                ).fetchall()}
            finally:
                conn.close()
        except Exception:
            return None

    _PROV_SHORT_TYPE = {"div": "DIV", "jcp": "JCP", "rend": "REND",
                        "at_monetaria": "ATM", "rest": "REST"}

    @staticmethod
    def _prov_alert_card() -> dict[str, Any]:
        card: dict[str, Any] = {
            "key": "prov", "title": "📅 Próximos proventos",
            "subtitle": "DPA anunciados · por data com",
            "href": "/webui/carteira",
            "tabs": [],
            "empty": "Nenhum provento anunciado a caminho — os eventos "
                     "com data com (ou pagamento) futura aparecem aqui.",
            "tooltip": "Os próximos proventos ANUNCIADOS (DPA por ação, "
                       "agrupados pela data com): a aba MINHA CARTEIRA "
                       "mostra só o que os tickers que você MANTÉM hoje "
                       "anunciaram; a aba TODOS mostra o mercado inteiro "
                       "(dividendo, JCP, rendimento… de qualquer ticker "
                       "com evento futuro gravado). O valor líquido da "
                       "SUA posição fica na 📅 Agenda da Carteira.",
        }
        today = date.today().isoformat()

        def _row(tk: str, ev: dict[str, Any]) -> dict[str, Any] | None:
            rate = ev.get("rate")
            if rate is None:
                return None
            ex = str(ev.get("ex_date") or "")
            pay = str(ev.get("pay_date") or "")
            # upcoming = entitlement (data com) or payment still to come
            if not ((ex and ex >= today) or (pay and pay >= today)):
                return None
            tkey = str(ev.get("type_key") or "")
            tlabel = HomeService._PROV_SHORT_TYPE.get(tkey, "OUTROS")
            dpa = (fmt_num(rate, decimals=4 if rate < 1 else 2))
            # [v2.1.7] the row reads the ACTIONABLE date (a past ex-date
            # with a future payment reads "paga dd/mm" — "com 26/03/2025"
            # on an upcoming card was the v2.1.5 ex-or-pay rows' own
            # confusion); the sort reads it too.
            if ex and ex >= today:
                due, sort_date = f"com {_fmt_date(ex)}", ex
            elif pay:
                due, sort_date = f"paga {_fmt_date(pay)}", pay
            else:
                due, sort_date = "anunciado", ""
            return {
                "flag": "💰",
                "code": f"{tk} · {tlabel}",
                "value_br": f"R$ {dpa}",
                "due_br": due,
                "sort": (sort_date, tk, tkey),
            }

        # ── tab 1: MINHA CARTEIRA — the held tickers' own events ──
        mine: list[dict[str, Any]] = []
        try:
            from webui.services.proventos import ProventosService
            svc = ProventosService()
            for tk in sorted(HomeService._held_tickers()):
                try:
                    for ev in svc.events_for(tk):
                        r = _row(tk, ev)
                        if r:
                            mine.append(r)
                except Exception:
                    continue
        except Exception:
            mine = []
        mine.sort(key=lambda x: x["sort"])
        # ── tab 2: TODOS — every ticker's upcoming events (B3 + DDM) ──
        all_rows: list[dict[str, Any]] = []
        try:
            from webui.services.proventos import ProventosService
            from webui.services.proventos import _TYPES
            from data_sources.b3.dividends.catalog import connect
            conn = connect(read_only=True)
            try:
                rows = [dict(r) for r in conn.execute(
                    "SELECT ticker, label, isin_code, approved_on, "
                    "       last_date_prior, payment_date, rate, related_to "
                    "FROM cash_dividends "
                    # [v2.1.5] openai 4 — the two INDEPENDENT future
                    # conditions: the old COALESCE(ex, pay, approved) >=
                    # today preferred the ex-date, so a record with a
                    # PAST ex-date and a FUTURE payment date was dropped
                    # by SQL before the Python check's own ex-or-pay rule
                    # could keep it (a dividend already earned but not
                    # yet paid never reached the TODOS tab).
                    "WHERE (last_date_prior >= ?) OR (payment_date >= ?)",
                    (today, today)).fetchall()]
            finally:
                conn.close()
            groups: dict[tuple, list[dict]] = {}
            order: list[tuple] = []
            for r in rows:
                key = (r.get("ticker"), r.get("label"), r.get("approved_on"),
                       r.get("last_date_prior"), r.get("payment_date"),
                       r.get("related_to"))
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append(r)
            b3_seen: set[tuple] = set()
            for key in order:
                grp = groups[key]
                tk = str(key[0] or "")
                keep = (ProventosService._pick_class_row(grp, tk)
                        if len(grp) > 1 else grp[0])
                label_raw = (keep.get("label") or "").strip().upper()
                tkey = _TYPES.get(label_raw, ("", "outros"))[1]
                rate = keep.get("rate")
                try:
                    rate = float(rate) if rate is not None else None
                except (TypeError, ValueError):
                    rate = None
                ex = str(keep.get("last_date_prior") or "")
                pay = str(keep.get("payment_date") or "")
                if rate is None or not tk:
                    continue
                if not ((ex and ex >= today) or (pay and pay >= today)):
                    continue
                b3_seen.add((tk, tkey, ex))
                all_rows.append({
                    "ticker": tk, "type_key": tkey, "rate": rate,
                    "ex": ex, "pay": pay})
            # the DDM agenda twins (the second source the per-ticker walk
            # merges — no per-ticker walk here, so the merge is inline)
            try:
                from data_sources.ddm.dividends.catalog import \
                    connect as ddm_connect
                dconn = ddm_connect(read_only=True)
                try:
                    drows = [dict(r) for r in dconn.execute(
                        "SELECT ticker, tipo, value, record_date, ex_date, "
                        "       payment_date FROM dividends "
                        # [v2.1.5] openai 4 — the same independent
                        # ex-or-pay future rule (the COALESCE twin
                        # dropped a past-ex/future-pay record here too).
                        "WHERE (COALESCE(ex_date, record_date) >= ?) "
                        "   OR (payment_date >= ?)",
                        (today, today)).fetchall()]
                finally:
                    dconn.close()
                for r in drows:
                    tk = str(r.get("ticker") or "")
                    tipo = (r.get("tipo") or "").strip()
                    tmap = {"Dividendo": "div", "JCP": "jcp",
                            "Rendimento": "rend",
                            "Atualização Monetária": "at_monetaria",
                            "Restituição": "rest"}
                    tkey = tmap.get(tipo, "outros")
                    try:
                        rate = float(r.get("value"))
                    except (TypeError, ValueError):
                        continue
                    ex = str(r.get("ex_date") or r.get("record_date") or "")[:10]
                    pay = str(r.get("payment_date") or "")[:10]
                    if not tk or rate is None:
                        continue
                    if not ((ex and ex >= today) or (pay and pay >= today)):
                        continue
                    # dedupe against the B3 rows (the 5-day/2% rule)
                    dup = any(tk == s[0] and tkey == s[1]
                              and s[2] and ex and abs(
                                  (date.fromisoformat(s[2]) -
                                   date.fromisoformat(ex)).days) <= 5
                              for s in b3_seen)
                    if dup:
                        continue
                    all_rows.append({
                        "ticker": tk, "type_key": tkey, "rate": rate,
                        "ex": ex, "pay": pay})
            except Exception:
                pass
            all_rows = sorted(all_rows,
                              key=lambda r: (
                                  # [v2.1.7] the actionable date owns the
                                  # sort (the past-ex/future-pay record
                                  # sorts by its PAYMENT, not its past ex).
                                  (r["ex"]
                                   if (r["ex"] and r["ex"] >= today) else
                                   (r["pay"] or r["ex"])),
                                  r["ticker"]))
        except Exception:
            all_rows = []
        for tab_key, label, rows in (("mine", "Minha carteira", mine),
                                    ("all", "Todos", [])):
            if tab_key == "all":
                rows = [{
                    "flag": "💰",
                    "code": f"{r['ticker']} · "
                            + HomeService._PROV_SHORT_TYPE.get(
                                r["type_key"], "OUTROS"),
                    "value_br": "R$ " + fmt_num(
                        r["rate"], decimals=4 if r["rate"] < 1 else 2),
                    # [v2.1.7] the actionable-date read (com when the ex
                    # is still ahead, paga when only the credit remains).
                    "due_br": ((f"com {_fmt_date(r['ex'])}"
                                if (r["ex"] and r["ex"] >= today)
                                else (f"paga {_fmt_date(r['pay'])}"
                                      if r["pay"] else "anunciado"))),
                } for r in all_rows]
            # [v2.1.6] THE FULL LIST (the user's ask: "I want them all
            # to be displayed in this widget" — the "+N outros
            # anunciados" cap hid exactly what the widget exists to
            # show). The card's own scroll area owns the height; the
            # count rides the tab for the badge.
            tab: dict[str, Any] = {"key": tab_key, "label": label,
                                   "items": rows}
            if not rows:
                tab["empty"] = (
                    "Nenhum provento anunciado para os tickers que você "
                    "MANTÉM — a aba TODOS mostra o mercado inteiro."
                    if tab_key == "mine" else
                    "Nenhum provento futuro gravado — sincronize a fonte "
                    "dividendos (B3) na página Sincronização.")
            card["tabs"].append(tab)
        return card

    # ── [v2.1.3] 📅 PRÓXIMAS DEMONSTRAÇÕES. [v2.1.4] THE TABS REWORK
    #    (the user's asks: "make it fit on the box, side scroll bar isnt
    #    wanted here and we have plenty of space" + "make tab to ALL
    #    tickers and My Assets as well, and to my Assets dont include
    #    ones i have sold already, just what i current own witn my
    #    users/accounts"): the card ships TWO tabbed lists — MINHA
    #    CARTEIRA (only the tickers the book currently OWNS across every
    #    user/account — the sold ones stay out) and TODOS (every ticker
    #    with CVM data — the batch SQL walk over the ticker_map bridge).
    #    The deadlines stay the PRAZO REGULAMENTAR (CVM: ITR até 45 dias
    #    após o trimestre · DFP até 90 dias após o exercício — a
    #    previsão legal, not a company-confirmed date).
    @staticmethod
    def _dfp_alert_card() -> dict[str, Any]:
        card: dict[str, Any] = {
            "key": "dfp", "title": "📅 Próximas demonstrações",
            "subtitle": "Prazos regulamentares (CVM) — ITR 45d · DFP 90d",
            "href": "/webui/carteira",
            "tabs": [],
            "empty": "Nenhuma empresa com demonstrações no radar — os "
                     "prazos regulamentares aparecem aqui para cada "
                     "ticker com dados CVM.",
            "tooltip": "Os PRAZOS REGULAMENTARES (previsão legal CVM, "
                       "não datas confirmadas pela empresa) da próxima "
                       "demonstração: ITR até 45 dias após o fim do "
                       "trimestre (1T/2T/3T) · DFP até 90 dias após "
                       "31/12. A última entrega gravada decide qual é "
                       "a próxima (uma entrega já feita não vira "
                       "alerta). FIIs, ETFs e BDRs não entregam ITR/DFP "
                       "e ficam de fora.",
        }
        today = date.today()

        def _build(items: list[dict[str, Any]],
                  tab_key: str = "") -> dict[str, Any]:
            items.sort(key=lambda x: x["sort"])
            # [v2.1.6] THE FULL LIST (the user's ask: every company on
            # the widget — the "+N outras empresas" cap hid exactly
            # what the card exists to list). The card's own scroll
            # area owns the height.
            tab: dict[str, Any] = {
                "key": tab_key, "label": "",
                "items": [{"flag": i["flag"], "code": i["code"],
                           "value_br": i["value_br"],
                           "due_br": i["due_br"]} for i in items]}
            if not items:
                tab["empty"] = (
                    "Nenhuma empresa que você MANTÉM tem entrega no radar "
                    "— só o que você possui HOJE aparece nesta aba."
                    if tab_key == "mine" else
                    "Nenhuma empresa com dados CVM no radar — sincronize "
                    "as fontes CVM (ITR/DFP) na página Sincronização.")
            return tab

        # ── tab 1: MINHA CARTEIRA — the currently-OWNED tickers only ──
        try:
            mine_tickers = sorted(HomeService._held_tickers())
        except Exception:
            mine_tickers = []
        from data_sources.cvm._db import connect_dfp, connect_itr
        try:
            itr_conn = connect_itr(read_only=True)
        except Exception:
            itr_conn = None
        try:
            dfp_conn = connect_dfp(read_only=True)
        except Exception:
            dfp_conn = None
        try:
            if itr_conn or dfp_conn:
                mine_items = HomeService._dfp_alert_walk(
                    itr_conn, dfp_conn, mine_tickers, today)
                mine_tab = _build(mine_items, "mine")
                mine_tab["label"] = "Minha carteira"
                card["tabs"].append(mine_tab)

            # ── tab 2: TODOS — the batch walk over the ticker bridge ──
            # No per-ticker resolve (the per-ticker walk over the whole
            # B3 universe would be thousands of resolve chains): TWO SQL
            # queries carry the per-CNPJ last-filed periods, the bridge's
            # ticker_map maps CNPJ → tickers, and the same pure deadline
            # ladder computes each ticker's next statutory date.
            all_items: list[dict[str, Any]] = []
            try:
                from data_sources.cvm._db import connect_bridge
                bconn = connect_bridge(read_only=True)
                try:
                    tick_map = [dict(r) for r in bconn.execute(
                        "SELECT ticker, cnpj FROM ticker_map "
                        "ORDER BY ticker").fetchall()]
                finally:
                    bconn.close()
            except Exception:
                tick_map = []
            # [v2.1.5] the user's ask — the TODOS tab only counts
            # companies that are B3 AÇÕES: the B3 instruments table's
            # own classification (Segmento B3 = EQUITY-CASH · Mercado =
            # MERCADO A VISTA · Categoria = SHARES). Without this the
            # batch walk alarmed statutory deadlines for every CVM
            # registrant the ticker bridge maps (FIIs, ETFs, BDRs and
            # off-B3 names that never file ITR/DFP as listed stocks).
            # [v2.1.6] openai 12 — THE UNION, NEVER FAIL-OPEN. Two
            # holes closed: (a) an EMPTY/unavailable instruments DB
            # used to SKIP the filter entirely (the TODOS tab showed
            # the unfiltered universe — the user's report); (b) a
            # PARTIALLY-synced instruments DB under-filtered to its
            # own fragment. Both sources now UNION — either one proving
            # a ticker traded as a B3 ação (the instruments trio or a
            # cotahist bdi-2 print — the user's own synced cotahist)
            # puts it in; the filter only lifts when BOTH sources are
            # unreadable.
            b3_stocks: set[str] = set()
            try:
                from data_sources.b3.api.catalog import connect as \
                    _b3_connect
                iconn = _b3_connect("instruments", read_only=True)
                try:
                    b3_stocks |= {
                        str(r[0] or "").upper() for r in iconn.execute(
                            "SELECT DISTINCT TckrSymb FROM instruments"
                            " WHERE SctyCtgyNm = 'SHARES'"
                            "   AND SgmtNm = 'EQUITY-CASH'"
                            "   AND MktNm = 'MERCADO A VISTA'").fetchall()}
                finally:
                    iconn.close()
            except Exception:
                pass
            b3_stocks |= (HomeService._b3_stocks_by_cotahist() or set())
            if b3_stocks:
                tick_map = [tm for tm in tick_map
                            if str(tm.get("ticker") or "").upper()
                            in b3_stocks]
            by_cnpj_itr: dict[str, str] = {}
            by_cnpj_dfp: dict[str, str] = {}
            itr_fil: dict[str, str] = {}
            try:
                if itr_conn:
                    for r in itr_conn.execute(
                            "SELECT e.cnpj AS cnpj, MAX(c.data_fim_exerc) "
                            "AS fim, COUNT(DISTINCT c.id_empresa) AS n "
                            "FROM contas c JOIN empresas e "
                            "ON e.id = c.id_empresa GROUP BY e.cnpj"):
                        if r[1]:
                            by_cnpj_itr[str(r[0] or "")] = str(r[1])
                            itr_fil[str(r[0] or "")] = True
            except Exception:
                pass
            try:
                if dfp_conn:
                    for r in dfp_conn.execute(
                            "SELECT e.cnpj AS cnpj, MAX(c.data_fim_exerc) "
                            "AS fim FROM contas c JOIN empresas e "
                            "ON e.id = c.id_empresa GROUP BY e.cnpj"):
                        if r[1]:
                            by_cnpj_dfp[str(r[0] or "")] = str(r[1])
            except Exception:
                pass
            for tm in tick_map:
                tk = str(tm.get("ticker") or "")
                cnpj = str(tm.get("cnpj") or "")
                if not tk or not cnpj:
                    continue
                next_ = HomeService._dfp_next_deadline(
                    by_cnpj_itr.get(cnpj, ""), by_cnpj_dfp.get(cnpj, ""),
                    bool(itr_fil.get(cnpj)), today)
                if next_ is None:
                    continue
                deadline, doc, label = next_
                days = (deadline - today).days
                iso = deadline.isoformat()
                # [v2.1.7] THE DATE FIRST (the same rework the mine walk
                # got): value = the estimated release date; the countdown
                # rides the muted slot.
                all_items.append({
                    "flag": "🧾" if doc == "DFP" else "📊",
                    "code": f"{tk} · {label}",
                    "value_br": f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}",
                    "due_br": (f"em {days}d" if days > 0 else "hoje"),
                    "sort": (iso, tk),
                })
            all_tab = _build(all_items, "all")
            all_tab["label"] = "Todos"
            card["tabs"].append(all_tab)
        finally:
            for c in (itr_conn, dfp_conn):
                try:
                    if c:
                        c.close()
                except Exception:
                    pass
        return card

    # ── [v2.1.7] 💰 ÚLTIMOS PROVENTOS — the mirror of the 📅 Próximos
    #    card (the user's ask: "we can add new widget for last provents
    #    as well"): the most recent PAID events, newest credit first.
    #    Same two tabs (Minha carteira — only what the book currently
    #    OWNS — and Todos — the market), same row shape (TICKER · TIPO |
    #    DPA | pago dd/mm), the 30-day window the "last" read owns
    #    (deeper history lives on the company page + the 🔥 heatmap).
    _PROV_LAST_WINDOW_DAYS = 30

    @staticmethod
    def _prov_last_card() -> dict[str, Any]:
        card: dict[str, Any] = {
            "key": "prov_last", "title": "💰 Últimos proventos",
            "subtitle": "Pagos nos últimos 30 dias · mais recentes primeiro",
            "href": "/webui/carteira",
            "tabs": [],
            "empty": "Nenhum provento pago nos últimos 30 dias — os "
                     "créditos recentes aparecem aqui.",
            "tooltip": "Os proventos PAGOS recentemente (janela de 30 "
                       "dias, o crédito mais recente primeiro): a aba "
                       "MINHA CARTEIRA lista o que os tickers que você "
                       "MANTÉM hoje pagaram; a aba TODOS o mercado "
                       "inteiro (dividendo, JCP, rendimento…). O valor "
                       "líquido da SUA posição e o histórico completo "
                       "ficam na 📅 Agenda e na aba Proventos da empresa.",
        }
        today = date.today()
        window_start = (today - timedelta(
            days=HomeService._PROV_LAST_WINDOW_DAYS)).isoformat()

        def _row(tk: str, ev: dict[str, Any]) -> dict[str, Any] | None:
            rate = ev.get("rate")
            if rate is None:
                return None
            ex = str(ev.get("ex_date") or "")[:10]
            pay = str(ev.get("pay_date") or "")[:10]
            # the CREDIT date decides (pay when known, ex otherwise) —
            # inside the window and already landed.
            credit = pay or ex
            if not credit or credit >= today.isoformat():
                return None
            if credit < window_start:
                return None
            tkey = str(ev.get("type_key") or "")
            tlabel = HomeService._PROV_SHORT_TYPE.get(tkey, "OUTROS")
            return {
                "flag": "💰",
                "code": f"{tk} · {tlabel}",
                "value_br": "R$ " + fmt_num(
                    rate, decimals=4 if rate < 1 else 2),
                "due_br": (f"pago {_fmt_date(pay)}" if pay
                           else f"com {_fmt_date(ex)}"),
                "sort": (_date_desc_key(credit), tk, tkey),
            }

        # ── tab 1: MINHA CARTEIRA — the held tickers' recent credits ──
        mine: list[dict[str, Any]] = []
        try:
            from webui.services.proventos import ProventosService
            svc = ProventosService()
            for tk in sorted(HomeService._held_tickers()):
                try:
                    for ev in svc.events_for(tk):
                        r = _row(tk, ev)
                        if r:
                            mine.append(r)
                except Exception:
                    continue
        except Exception:
            mine = []
        mine.sort(key=lambda x: x["sort"])

        # ── tab 2: TODOS — the market's recent credits (B3 + DDM) ──
        all_rows: list[dict[str, Any]] = []
        try:
            from data_sources.b3.dividends.catalog import connect
            conn = connect(read_only=True)
            try:
                rows = [dict(r) for r in conn.execute(
                    "SELECT ticker, label, isin_code, approved_on, "
                    "       last_date_prior, payment_date, rate, related_to "
                    "FROM cash_dividends "
                    # the CREDIT (payment) date owns the window; rows
                    # without one never read as "paid".
                    "WHERE payment_date IS NOT NULL"
                    "   AND payment_date < ? AND payment_date >= ?",
                    (today.isoformat(), window_start)).fetchall()]
            finally:
                conn.close()
            groups: dict[tuple, list[dict]] = {}
            order: list[tuple] = []
            for r in rows:
                key = (r.get("ticker"), r.get("label"), r.get("approved_on"),
                       r.get("last_date_prior"), r.get("payment_date"),
                       r.get("related_to"))
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append(r)
            from webui.services.proventos import ProventosService, _TYPES
            b3_seen: set[tuple] = set()
            for key in order:
                grp = groups[key]
                tk = str(key[0] or "")
                keep = (ProventosService._pick_class_row(grp, tk)
                        if len(grp) > 1 else grp[0])
                label_raw = (keep.get("label") or "").strip().upper()
                tkey = _TYPES.get(label_raw, ("", "outros"))[1]
                try:
                    rate = float(keep.get("rate"))
                except (TypeError, ValueError):
                    continue
                pay = str(keep.get("payment_date") or "")[:10]
                ex = str(keep.get("last_date_prior") or "")[:10]
                if not tk or not pay:
                    continue
                b3_seen.add((tk, tkey, pay))
                all_rows.append({
                    "ticker": tk, "type_key": tkey, "rate": rate,
                    "ex": ex, "pay": pay})
            # the DDM agenda twins (same window, same dedupe rule)
            try:
                from data_sources.ddm.dividends.catalog import \
                    connect as ddm_connect
                dconn = ddm_connect(read_only=True)
                try:
                    drows = [dict(r) for r in dconn.execute(
                        "SELECT ticker, tipo, value, record_date, ex_date, "
                        "       payment_date FROM dividends "
                        "WHERE payment_date IS NOT NULL"
                        "   AND payment_date < ? AND payment_date >= ?",
                        (today.isoformat(), window_start)).fetchall()]
                finally:
                    dconn.close()
                tmap = {"Dividendo": "div", "JCP": "jcp",
                        "Rendimento": "rend",
                        "Atualização Monetária": "at_monetaria",
                        "Restituição": "rest"}
                for r in drows:
                    tk = str(r.get("ticker") or "")
                    tkey = tmap.get((r.get("tipo") or "").strip(), "outros")
                    try:
                        rate = float(r.get("value"))
                    except (TypeError, ValueError):
                        continue
                    pay = str(r.get("payment_date") or "")[:10]
                    ex = str(r.get("ex_date") or r.get("record_date")
                             or "")[:10]
                    if not tk or not pay:
                        continue
                    dup = any(tk == s[0] and tkey == s[1]
                              and abs((date.fromisoformat(s[2]) -
                                       date.fromisoformat(pay)).days) <= 5
                              for s in b3_seen)
                    if dup:
                        continue
                    all_rows.append({
                        "ticker": tk, "type_key": tkey, "rate": rate,
                        "ex": ex, "pay": pay})
            except Exception:
                pass
        except Exception:
            all_rows = []
        tab_all: list[dict[str, Any]] = []
        for r in sorted(all_rows,
                        key=lambda r: (_date_desc_key(r["pay"]),
                                       r["ticker"])):
            tab_all.append({
                "flag": "💰",
                "code": f"{r['ticker']} · " + HomeService._PROV_SHORT_TYPE
                    .get(r["type_key"], "OUTROS"),
                "value_br": "R$ " + fmt_num(
                    r["rate"], decimals=4 if r["rate"] < 1 else 2),
                "due_br": f"pago {_fmt_date(r['pay'])}",
            })
        for tab_key, label, rows in (("mine", "Minha carteira", mine),
                                     ("all", "Todos", tab_all)):
            tab: dict[str, Any] = {"key": tab_key, "label": label,
                                   "items": rows}
            if not rows:
                tab["empty"] = (
                    "Nenhum provento pago nos últimos 30 dias para os "
                    "tickers que você MANTÉM — a aba TODOS mostra o "
                    "mercado inteiro."
                    if tab_key == "mine" else
                    "Nenhum provento pago nos últimos 30 dias gravado — "
                    "sincronize a fonte dividendos (B3) na página "
                    "Sincronização.")
            card["tabs"].append(tab)
        return card

    @staticmethod
    def _dfp_next_deadline(last_itr: str, last_dfp: str, files_itr: bool,
                           today: date) -> tuple[date, str, str] | None:
        """[v2.1.4] The PURE statutory ladder (extracted from the walk
        so the TODOS tab can compute deadlines WITHOUT a per-ticker
        resolve): the next ITR/DFP deadline given the last filed periods
        — the same rules the walk applies (an already-filed report never
        alarms; a non-ITR filer's DFP-only calendar)."""
        y = today.year
        cands: list[tuple[str, str, date, date]] = []
        for qe in (date(y, 3, 31), date(y, 6, 30), date(y, 9, 30),
                   date(y + 1, 3, 31), date(y + 1, 6, 30),
                   date(y + 1, 9, 30)):
            # [v2.1.7] the labels ship FULLY-QUALIFIED ("ITR 3T26" ·
            # "DFP 2026") — the rows print them as-is (the v2.1.4 code
            # printed "· {doc} {label}" on top of an already-qualified
            # DFP label and read "DFP DFP 2026").
            cands.append(("ITR", f"ITR {qe.month // 3}T{str(qe.year)[-2:]}",
                          qe, qe + timedelta(days=45)))
        for ye in (date(y - 1, 12, 31), date(y, 12, 31)):
            cands.append(("DFP", f"DFP {ye.year}", ye,
                          ye + timedelta(days=90)))
        best: tuple[date, str, str] | None = None
        for doc, label, period_end, deadline in cands:
            if deadline < today:
                continue
            if doc == "ITR" and not files_itr:
                continue
            if doc == "ITR" and last_itr and \
                    period_end.isoformat() <= last_itr:
                continue
            if doc == "DFP" and last_dfp and \
                    period_end.isoformat() <= last_dfp:
                continue
            if best is None or deadline < best[0]:
                best = (deadline, doc, label)
        return best

    # [v2.1.7] hoisted from the walk so the 🧾 Últimas card reads the
    # same per-ticker resolve pair (one definition, no forked reads).
    @staticmethod
    def _cvm_last_end(conn, ticker: str) -> str:
        """The ticker's LAST filed period end in one CVM DB ("" = none)."""
        try:
            from data_sources.cvm._bridge import resolve_company
            ids, _name = resolve_company(conn, ticker, auto_sync=False)
            if not ids:
                return ""
            marks = ",".join("?" for _ in ids)
            row = conn.execute(
                f"SELECT MAX(data_fim_exerc) FROM contas "
                f"WHERE id_empresa IN ({marks})", tuple(ids)).fetchone()
            return str(row[0] or "") if row else ""
        except Exception:
            return ""

    @staticmethod
    def _cvm_has_itr(itr_conn, ticker: str) -> bool:
        """Whether the ticker ever filed an ITR (the quarterly filer test)."""
        if not itr_conn:
            return False
        try:
            from data_sources.cvm._bridge import resolve_company
            ids, _name = resolve_company(itr_conn, ticker, auto_sync=False)
            if not ids:
                return False
            marks = ",".join("?" for _ in ids)
            row = itr_conn.execute(
                f"SELECT 1 FROM contas WHERE id_empresa IN ({marks}) "
                f"LIMIT 1", tuple(ids)).fetchone()
            return bool(row)
        except Exception:
            return False

    @staticmethod
    def _dfp_alert_walk(itr_conn, dfp_conn, tickers: list[str],
                        today: date) -> list[dict[str, Any]]:
        """[v2.1.3] The held-tickers deadline walk (unchanged rules):
        one next statutory deadline per company."""
        items: list[dict[str, Any]] = []
        for tk in tickers:
            last_itr = (HomeService._cvm_last_end(itr_conn, tk)
                        if itr_conn else "")
            last_dfp = (HomeService._cvm_last_end(dfp_conn, tk)
                        if dfp_conn else "")
            if not last_dfp and not last_itr:
                continue        # no CVM data at all — not an equities filer
            files_itr = HomeService._cvm_has_itr(itr_conn, tk)
            next_ = HomeService._dfp_next_deadline(
                last_itr, last_dfp, files_itr, today)
            if next_ is None:
                continue
            deadline, doc, label = next_
            days = (deadline - today).days
            iso = deadline.isoformat()
            # [v2.1.7] THE DATE FIRST (the user's ask: "we need date of
            # estimated release of financial statements not time untill
            # 31/03/2027") — the mono value column reads the ESTIMATED
            # RELEASE DATE itself; the days-until countdown moved to the
            # muted right slot (still one glance, no longer the headline).
            items.append({
                "flag": "🧾" if doc == "DFP" else "📊",
                "code": f"{tk} · {label}",
                "value_br": f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}",
                "due_br": (f"em {days}d" if days > 0 else "hoje"),
                "sort": (iso, tk),
            })
        return items

    # ── [v2.1.7] 🧾 ÚLTIMAS DEMONSTRAÇÕES — the mirror of the 📅 Próximas
    #    card (the user's ask: "we can add new widget for last financil
    #    statements as well, the last ones released"): each company's
    #    MOST RECENT FILED period (ITR or DFP — whichever ended later),
    #    newest period first. The exercise-end date is the best recency
    #    proxy the CVM databases carry (they hold no filing timestamp) —
    #    the tooltip says so honestly. Rows read TICKER · ITR 3T26 |
    #    30/09/2026 | próx. até dd/mm/aa (the same statutory ladder).
    @staticmethod
    def _dfp_period_label(doc: str, iso_end: str) -> str:
        """ITR quarter label ("3T26") / DFP year label ("DFP 2026")."""
        try:
            y, m = int(iso_end[:4]), int(iso_end[5:7])
        except (ValueError, IndexError):
            return doc
        if doc == "DFP":
            return f"DFP {y}"
        return f"ITR {(m + 2) // 3}T{str(y)[-2:]}"

    @staticmethod
    def _dfp_last_card() -> dict[str, Any]:
        card: dict[str, Any] = {
            "key": "dfp_last", "title": "🧾 Últimas demonstrações",
            "subtitle": "Últimos períodos entregues · mais recentes primeiro",
            "href": "/webui/carteira",
            "tabs": [],
            "empty": "Nenhuma demonstração entregue no radar — os "
                     "períodos mais recentes de cada empresa aparecem "
                     "aqui.",
            "tooltip": "O período MAIS RECENTE que cada empresa entregou "
                       "(ITR ou DFP — o que terminou por último), o mais "
                       "recente primeiro: a aba MINHA CARTEIRA só o que "
                       "você MANTÉM hoje; a aba TODOS as ações da B3 com "
                       "dados CVM. O banco CVM não grava a data de "
                       "entrega — a recência lê o FIM do período "
                       "entregue (o 3T26 é o mais recente até que o DFP "
                       "2026 chegue). A data da DIREITA é o próximo "
                       "prazo regulamentar da mesma empresa.",
        }
        today = date.today()

        def _row(tk: str, doc: str, iso_end: str,
                 next_: tuple[date, str, str] | None) -> dict[str, Any]:
            nd = next_ or (None, None, None)
            nxt = ""
            if nd[0] is not None:
                ni = nd[0].isoformat()
                nxt = (f"próx. {ni[8:10]}/{ni[5:7]}/{ni[2:4]} · "
                       + (f"{(nd[0] - today).days}d"
                          if (nd[0] - today).days > 0 else "hoje"))
            return {
                "flag": "🧾" if doc == "DFP" else "📊",
                "code": f"{tk} · {HomeService._dfp_period_label(doc, iso_end)}",
                "value_br": f"{iso_end[8:10]}/{iso_end[5:7]}/{iso_end[:4]}",
                "due_br": nxt or "—",
                "sort": (_date_desc_key(iso_end), tk),
            }

        # ── tab 1: MINHA CARTEIRA — the held tickers' latest filings ──
        try:
            mine_tickers = sorted(HomeService._held_tickers())
        except Exception:
            mine_tickers = []
        from data_sources.cvm._db import connect_dfp, connect_itr
        itr_conn = dfp_conn = None
        try:
            try:
                itr_conn = connect_itr(read_only=True)
            except Exception:
                itr_conn = None
            try:
                dfp_conn = connect_dfp(read_only=True)
            except Exception:
                dfp_conn = None
            mine: list[dict[str, Any]] = []
            if itr_conn or dfp_conn:
                for tk in mine_tickers:
                    last_itr = (HomeService._cvm_last_end(itr_conn, tk)
                                if itr_conn else "")
                    last_dfp = (HomeService._cvm_last_end(dfp_conn, tk)
                                if dfp_conn else "")
                    if not last_itr and not last_dfp:
                        continue
                    doc, iso_end = (
                        ("ITR", last_itr) if last_itr >= last_dfp
                        else ("DFP", last_dfp))
                    files_itr = (HomeService._cvm_has_itr(itr_conn, tk)
                                 if itr_conn else False)
                    next_ = HomeService._dfp_next_deadline(
                        last_itr, last_dfp, files_itr, today)
                    mine.append(_row(tk, doc, iso_end, next_))
            mine.sort(key=lambda x: x["sort"])
            mine_tab: dict[str, Any] = {"key": "mine",
                                        "label": "Minha carteira",
                                        "items": mine}
            if not mine:
                mine_tab["empty"] = (
                    "Nenhuma empresa que você MANTÉM tem entrega gravada "
                    "— só o que você possui HOJE aparece nesta aba.")
            card["tabs"].append(mine_tab)

            # ── tab 2: TODOS — the market's latest filings, batch ──
            # (the same ticker_map + by-CNPJ walk the 📅 Próximas TODOS
            # tab runs; the B3-ações union filter applies identically.)
            try:
                from data_sources.cvm._db import connect_bridge
                bconn = connect_bridge(read_only=True)
                try:
                    tick_map = [dict(r) for r in bconn.execute(
                        "SELECT ticker, cnpj FROM ticker_map "
                        "ORDER BY ticker").fetchall()]
                finally:
                    bconn.close()
            except Exception:
                tick_map = []
            b3_stocks: set[str] = set()
            try:
                from data_sources.b3.api.catalog import connect as \
                    _b3_connect
                iconn = _b3_connect("instruments", read_only=True)
                try:
                    b3_stocks |= {
                        str(r[0] or "").upper() for r in iconn.execute(
                            "SELECT DISTINCT TckrSymb FROM instruments"
                            " WHERE SctyCtgyNm = 'SHARES'"
                            "   AND SgmtNm = 'EQUITY-CASH'"
                            "   AND MktNm = 'MERCADO A VISTA'").fetchall()}
                finally:
                    iconn.close()
            except Exception:
                pass
            b3_stocks |= (HomeService._b3_stocks_by_cotahist() or set())
            if b3_stocks:
                tick_map = [tm for tm in tick_map
                            if str(tm.get("ticker") or "").upper()
                            in b3_stocks]
            by_cnpj_itr: dict[str, str] = {}
            by_cnpj_dfp: dict[str, str] = {}
            itr_fil: dict[str, bool] = {}
            try:
                if itr_conn:
                    for r in itr_conn.execute(
                            "SELECT e.cnpj AS cnpj, MAX(c.data_fim_exerc) "
                            "AS fim, COUNT(DISTINCT c.id_empresa) AS n "
                            "FROM contas c JOIN empresas e "
                            "ON e.id = c.id_empresa GROUP BY e.cnpj"):
                        if r[1]:
                            by_cnpj_itr[str(r[0] or "")] = str(r[1])
                            itr_fil[str(r[0] or "")] = True
            except Exception:
                pass
            try:
                if dfp_conn:
                    for r in dfp_conn.execute(
                            "SELECT e.cnpj AS cnpj, MAX(c.data_fim_exerc) "
                            "AS fim FROM contas c JOIN empresas e "
                            "ON e.id = c.id_empresa GROUP BY e.cnpj"):
                        if r[1]:
                            by_cnpj_dfp[str(r[0] or "")] = str(r[1])
            except Exception:
                pass
            all_items: list[dict[str, Any]] = []
            for tm in tick_map:
                tk = str(tm.get("ticker") or "")
                cnpj = str(tm.get("cnpj") or "")
                if not tk or not cnpj:
                    continue
                last_itr = by_cnpj_itr.get(cnpj, "")
                last_dfp = by_cnpj_dfp.get(cnpj, "")
                if not last_itr and not last_dfp:
                    continue
                doc, iso_end = (
                    ("ITR", last_itr) if last_itr >= last_dfp
                    else ("DFP", last_dfp))
                next_ = HomeService._dfp_next_deadline(
                    last_itr, last_dfp, bool(itr_fil.get(cnpj)), today)
                all_items.append(_row(tk, doc, iso_end, next_))
            all_items.sort(key=lambda x: x["sort"])
            all_tab: dict[str, Any] = {"key": "all", "label": "Todos",
                                       "items": all_items}
            if not all_items:
                all_tab["empty"] = (
                    "Nenhuma empresa com dados CVM no radar — sincronize "
                    "as fontes CVM (ITR/DFP) na página Sincronização.")
            card["tabs"].append(all_tab)
        finally:
            for c in (itr_conn, dfp_conn):
                try:
                    if c:
                        c.close()
                except Exception:
                    pass
        return card

    # ── the landing payload ─────────────────────────────────────────────────
    def __init__(self) -> None:
        # [v1.19 fix 1] TTL memoization state — see _cache_ttl().
        self._lock = threading.Lock()
        self._cache: dict[str, Any] | None = None
        self._cached_at: float = 0.0
        # [v1.20] The settings the cached payload was built with — a
        # home.* change in Configurações busts the memo on the next call.
        # [v1.28.3] ticker_kpis + cards joined the key (the ⚙️ Gerenciar
        # Painel box saves them — the Painel must reflect a save
        # immediately, not after the TTL).
        self._cache_settings: tuple[Any, ...] | None = None

    def overview(self) -> dict[str, Any]:
        """One call, one screen: THE GRID — every widget on one flat
        layout (macro KPIs + ticker cards + ranking cards + alert
        cards), placed by ``painel.layout``.

        [v1.19 fix 1] Memoized for home.cache_seconds (the v1.20 setting;
        60s default) under a lock (single-flight): concurrent loads
        coalesce into one computation and repeat loads are instant — the
        payload only changes on sync. [v1.20] A settings change (rows /
        TTL) invalidates the memo immediately. [v1.28.3] …and so does
        any ticker_kpis/cards change (the Gerenciar box's saves).
        [v2.1.0] …and so does any painel.layout change (the grid drag /
        the ⚙️ box — the flat layout is the widget truth now).
        """
        with self._lock:
            current = (_card_rows(), _cache_ttl(),
                       tuple(_ticker_kpis()), tuple(_cards_setting()),
                       tuple(_kpis_setting()),
                       json.dumps(_layout_setting(),
                                  sort_keys=True, ensure_ascii=False))
            if (self._cache is not None
                    and current == self._cache_settings
                    and time.monotonic() - self._cached_at < current[1]):
                return self._cache
            payload = self._compute()
            self._cache = payload
            self._cached_at = time.monotonic()
            self._cache_settings = current
            return payload

    def bust(self) -> None:
        """[v2.1.1 · the ratio rework] Drop the memo NOW — the DARF
        registry's own toggle (the ⚠️ card's ✓ marcar pago) changes
        what the card shows; the next request recomputes instead of
        serving the stale cached card for the TTL's remainder."""
        with self._lock:
            self._cache = None

    def _compute(self) -> dict[str, Any]:
        # ── [v2.1.0] THE GRID RESOLUTION ──────────────────────────────────
        # The flat layout is the widget truth when saved: its ids drive
        # WHICH cards build and their order (the per-section slices of the
        # flat list, in flat order). Unset/empty → the ONE-TIME MIGRATION
        # seeds from the three legacy lists (the user's order kept) +
        # the alert cards appended — the seed the renderer re-packs at
        # the live column count when the window is narrower than the
        # packed 8. Unknown ids in a saved layout drop at resolve (a
        # removed ticker / a renamed card never breaks the grid).
        layout_stored = _layout_setting()
        if layout_stored:
            macro_keys = [e["id"][len("macro:"):]
                         for e in layout_stored
                         if e["id"].startswith("macro:")
                         and e["id"][len("macro:"):] in _KPI_TITLES]
            ticker_ids = [e["id"][len("ticker:"):]
                         for e in layout_stored
                         if e["id"].startswith("ticker:")]
            card_keys = [e["id"][len("ranking:"):]
                         for e in layout_stored
                         if e["id"].startswith("ranking:")
                         and e["id"][len("ranking:"):] in _CARD_TITLES]
            alert_keys = [e["id"][len("alert:"):]
                          for e in layout_stored
                          if e["id"].startswith("alert:")
                          and any(e["id"][len("alert:"):] == k
                                  for k, _t in _ALERT_CATALOG)]
            known = ({f"macro:{k}" for k in macro_keys}
                     | {f"ticker:{t}" for t in ticker_ids}
                     | {f"ranking:{k}" for k in card_keys}
                     | {f"alert:{k}" for k in alert_keys})
            layout = [dict(e) for e in layout_stored if e["id"] in known]
        else:
            # the seed — the legacy lists (order kept) + the alerts
            layout = _seed_layout()
            macro_keys = [e["id"][len("macro:"):] for e in layout
                          if e["id"].startswith("macro:")]
            ticker_ids = [e["id"][len("ticker:"):] for e in layout
                          if e["id"].startswith("ticker:")]
            card_keys = [e["id"][len("ranking:"):] for e in layout
                         if e["id"].startswith("ranking:")]
            alert_keys = [e["id"][len("alert:"):] for e in layout
                          if e["id"].startswith("alert:")]

        # [v2.1.0] the BCB/DDM sync-stamp line is GONE from the Painel
        # (the user's report: "no need for that here") — the freshness
        # reads live on the Sincronização page + the sync box at the
        # bottom; the live chain's own degradation note stays.
        kpis, kpis_note, _kpis_freshness, kpis_live_note = self._kpis(
            macro_keys)
        snap = _market_snapshot()          # ONE call — quotes + rankings
        quotes = self._quotes(snap)
        ticker_cards = self._ticker_cards(quotes, ticker_ids)

        # [v1.28.3] home.cards owns WHICH ranking boxes render and in
        # what ORDER (the ⚙️ Gerenciar Painel box; unknown keys dropped
        # at read). The two b3-index cards build on demand; the six
        # cotahist cards come from the one _ranking_cards() pass — both
        # wrapped as zero-arg callables so the loop below is uniform.
        # [v2.1.0] the card_keys order is the GRID's ranking order (the
        # layout's ranking:* slice) when a layout is saved.
        rank = {c["key"]: (lambda c=c: c)
                for c in self._ranking_cards(snap)}
        builders: dict[str, Any] = {
            "ibov": lambda: self._index_card("IBOV", "IBOV · Top 10", quotes),
            "smll": lambda: self._index_card("SMLL", "SMLL · Top 10", quotes),
            **rank,
        }
        cards = [builders[k]() for k in card_keys if k in builders]

        # [v2.1.0] the alert cards (the grid's fourth family — the ⚠️
        # DARF card first); the layout's alert slice picks which show.
        # [v2.1.1] claude 4 — the IR walk replays EVERY user's whole
        # history; it never runs when no alert widget is in the layout
        # (the filter-by-keys happened after the walk before).
        alert_all = self._alert_cards(set(alert_keys)) if alert_keys else []
        alert_cards = [c for c in alert_all if c["key"] in alert_keys]

        out: dict[str, Any] = {"status": "ok", "kpis": kpis,
                               "kpi_catalog": [{"key": k, "title": t}
                                                for k, t in _KPI_CATALOG],
                               "ticker_cards": ticker_cards,
                               "cards": cards,
                               "card_catalog": [{"key": k, "title": t}
                                                for k, t in _CARD_CATALOG],
                               # [v2.1.0] THE GRID — the resolved flat
                               # layout + the alert family's cards +
                               # the catalog (the ⚙️ box's ⚠️ section).
                               "layout": layout,
                               "alert_cards": alert_cards,
                               "alert_catalog": [{"key": k, "title": t}
                                                  for k, t in _ALERT_CATALOG]}
        if kpis_note:
            out["kpis_note"] = kpis_note
        if kpis_live_note:
            # [v2.0.18] the live chain's own degradation line (rides
            # beside kpis_note — one names the SYNC sources, this one
            # the LIVE chain)
            out["kpis_live_note"] = kpis_live_note
        return out
