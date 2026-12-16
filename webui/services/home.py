"""webui/services/home.py — Painel (landing page) data service.

[v2.2.2.1] The file's header dates its LAST round. The round's
changes (the user's reports + the two LLM reviews on v2.2.2.0): the
🏢 insider card rides the DEDICATED windowed read
(vlmo.query_engine.purchases_window — the full-history query() with
its REPLACE-normalized CNPJ defeated every index was the 45s+ Painel
hang: "the widget doesn't add to the grid and the painel doesn't
finish loading at all"); deepseek's stale "17-row" note retired; and
the payload's kpi_catalog keeps carrying the category (confirmed
clean — the .2.0 review could only read 393 of the file's lines).

[v2.2.1.14] The round's changes (openai's review on v2.2.1.13):
_held_tickers RAISES on a
broken book read (never the empty-set swallow that made every
held-tickers card report "no findings" over a failed store); the
proventos pair renders honest PARTIAL states (a failed primary B3
read raises into the dispatcher's error card; DDM/ticker-level
failures ride disclosure notes — a never-synced source still answers
its honest empty); the insider/sim cards stopped swallowing their own
failures into normal empty cards; and the 💼 card's account catalog
admits accounts with fund movements but no transactions (a cash-only
book's account rides the select).

[v2.2.1.13] The 💼 resumo card's subtitle rides the user's grid order
(patrimônio · caixa · dia · mês · ano · total) and a FAILED
resumo_report raises into the dispatcher's own error net (openai 7 —
a failed read renders the honest "Este card falhou ao carregar" card,
never the normal "Sem carteira ainda" empty state disguised as a
failed read).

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
import math
import sqlite3
import sys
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


def _radar_log(where: str, e: BaseException) -> None:
    """[v2.2.1.17] F3 — the radar seam's own stderr line (the webui
    module's convention): an operational DFP failure is LOGGED, never
    swallowed into a quiet "no results"."""
    print(f"[webui] radar financials: {where}: "
          f"{type(e).__name__}: {e}", file=sys.stderr)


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

from webui.ports import fmt_brl, fmt_num, fmt_pct

# ── the skill's display helpers (no forked numerics) ────────────────────────
from skills.b3.index.helpers import format_pct as _fmt_weight  # "10,886%"
# [v2.2.2.4] F1 — the dividends engine's ONE data-ex resolver (the
# same _resolve_data_ex the canonical model rides: root-keyed, 60s
# cached per (root, data-com), offline-safe calendar SQL — the painel
# cards' agenda twins resolve their TRUE data-ex through it, never a
# forked date arithmetic)
from skills.cvm.calculations.engines.dividends import (
    _resolve_data_ex,
)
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
# GREW past the v1.21 seven in v2.0.18/v2.0.19 (the LIVE indices/
# crypto/commodities block joined it — deepseek 4's v2.1.14 review:
# the stale "stays seven" note asked the next reader to "restore"
# seven and silently drop the user's own asks). New entries stay
# catalog options; the default list below OWNS the count (deepseek's
# v2.2.2.0 review flagged the stale "17-row" phrasing — the .18 macro
# extension grew it to 29; read the list, never the note).
# [v2.0.18] The LIVE index/crypto options (the user's ask: "i want to
# add those 3 to 📈 KPIs macro … also Bitcoin and Ethereun") — the REAL
# indices/crypto, not the ETF proxies the 📊 ticker cards track. The
# card reads the data_sources/quotes LIVE engine (Yahoo first,
# Stooq/brapi fallback — intraday-fresh on the user's machine; a
# network-blocked environment degrades the card to the honest note).
from data_sources.quotes.live import quotes as _live_quotes
# [v2.1.15.2] THE B3 LIVE OVERLAY for the Painel's 🃏 ranking cards +
# 📊 ticker KPIs (the user's ask: "add LIVE quotes for cards, and adapt
# Maiores Altas and Maiores Baixas, to reflect LIVE prices"). b3_quotes
# walks the Yahoo .SA chain (TradingView fallback) for the candidate
# tickers; a cotahist symbol overlaid with a live row carries the
# intraday close + variation (the EOD close survives underneath as the
# fallback). Volumes/negócios keep the cotahist ranking (live quotes
# don't carry volume/trade_count — the user's "dont know if we can get
# Maiores Volumes and Mais Negócios, to rank it properly for LIVE"),
# but the PRICE shown is live.
from data_sources.quotes.live import b3_quotes as _b3_live

_KPI_CATALOG: tuple[tuple[str, str], ...] = (
    ("selic_aa", "Selic (a.a.)"),
    ("selic_mercado_mes", "Selic mercado (mês)"),
    ("selic_mercado_12m", "Selic mercado (12m)"),
    ("cdi_aa", "CDI (a.a.)"),
    ("cdi_mercado_mes", "CDI mercado (mês)"),
    ("cdi_mercado_12m", "CDI mercado (12m)"),
    ("meta_selic", "Meta Selic"),
    ("meta_selic_mercado_mes", "Meta Selic mercado (mês)"),
    ("meta_selic_mercado_12m", "Meta Selic mercado (12m)"),
    ("tr", "TR"),
    ("ipca_mes", "IPCA (mês)"),
    ("ipca_ano", "IPCA (ano)"),
    ("ipca_12m", "IPCA (12m)"),
    ("igpm_mes", "IGP-M (mês)"),
    ("igpm_ano", "IGP-M (ano)"),
    ("igpm_12m", "IGP-M (12m)"),
    ("inpc_mes", "INPC (mês)"),
    ("inpc_ano", "INPC (ano)"),
    ("inpc_12m", "INPC (12m)"),
    ("poupanca_mes", "Poupança (mês)"),
    ("poupanca_ano", "Poupança (ano)"),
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
    # [v2.2.1.18] THE USER'S ROUND — Câmbio majors, the crypto
    # extension and the commodities extension (the Painel's 📈 KPIs
    # macro "lets add to" ask): the five FX majors (EUR/USD CAD/USD
    # GBP/USD JPY/USD CNY/USD), ADA + SOL, and minério de ferro/
    # soja/milho/café/celulose — every one a live-quotes key riding
    # the SAME chain (catalog options; the default below picks the
    # user's named set).
    ("eur_usd", "EUR/USD"),
    ("cad_usd", "CAD/USD"),
    ("gbp_usd", "GBP/USD"),
    ("jpy_usd", "JPY/USD"),
    ("cny_usd", "CNY/USD"),
    ("ada", "Cardano (US$)"),
    ("sol", "Solana (US$)"),
    ("iron", "Minério de ferro (US$)"),
    ("soy", "Soja (US$)"),
    ("corn", "Milho (US$)"),
    ("coffee", "Café (US$)"),
    ("pulp", "Celulose/madeira (US$)"),
)
_KPI_TITLES: dict[str, str] = dict(_KPI_CATALOG)
# [v2.2.2.0] U3 ("organize 🧩 Outros into the other existing categories")
# — the KPI's own FAMILY rides the catalog payload now (ONE source of
# truth): the ⚙️ Gerenciar Painel's hidden-KPIs block reads the
# category from the payload row itself, so a NEW catalog key can never
# land in an "Outros" bucket again (the .15-era JS-side-only map was
# the reason a stale map left keys bucketless). The six families are
# the Macro/Mercado pages' own: Juros · Inflação · Câmbio · Índices ·
# Cripto · Commodities.
_KPI_CATEGORY: dict[str, str] = {
    # Juros
    "selic_aa": "Juros", "selic_mercado_mes": "Juros",
    "selic_mercado_12m": "Juros", "cdi_aa": "Juros",
    "cdi_mercado_mes": "Juros", "cdi_mercado_12m": "Juros",
    "meta_selic": "Juros", "meta_selic_mercado_mes": "Juros",
    "meta_selic_mercado_12m": "Juros", "tr": "Juros",
    # Inflação
    "ipca_mes": "Inflação", "ipca_ano": "Inflação", "ipca_12m": "Inflação",
    "igpm_mes": "Inflação", "igpm_ano": "Inflação", "igpm_12m": "Inflação",
    "inpc_mes": "Inflação", "inpc_ano": "Inflação", "inpc_12m": "Inflação",
    "poupanca_mes": "Inflação", "poupanca_ano": "Inflação",
    "poupanca_12m": "Inflação",
    # Câmbio
    "usd_brl": "Câmbio", "eur_brl": "Câmbio", "eur_usd": "Câmbio",
    "cad_usd": "Câmbio", "gbp_usd": "Câmbio", "jpy_usd": "Câmbio",
    "cny_usd": "Câmbio",
    # Índices
    "ibov": "Índices", "sp500": "Índices", "nasdaq": "Índices",
    "ndx": "Índices",
    # Cripto
    "btc": "Cripto", "eth": "Cripto", "ada": "Cripto", "sol": "Cripto",
    # Commodities
    "gold": "Commodities", "silver": "Commodities", "brent": "Commodities",
    "dxy": "Commodities", "iron": "Commodities", "soy": "Commodities",
    "corn": "Commodities", "coffee": "Commodities", "pulp": "Commodities",
}
# The v1.21 row — rates (Selic, TR), inflation mês → 12m, then FX —
# [v2.0.18] closed by the LIVE indices/crypto block; [v2.0.19] closed
# by the commodities/FX block (Ouro, Prata, Brent, DXY — the user's
# ask; NDX stays catalog-only).
_KPI_DEFAULT: tuple[str, ...] = (
    "selic_aa", "tr", "ipca_mes", "ipca_12m", "igpm_mes", "igpm_12m",
    "usd_brl", "eur_brl", "ibov", "sp500", "nasdaq", "btc", "eth",
    "gold", "silver", "brent", "dxy",
    # [v2.2.1.18] the user's named additions join the default row —
    # the five FX majors, ADA/SOL and the five commodities.
    "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
    "ada", "sol", "iron", "soy", "corn", "coffee", "pulp",
)

# [v2.0.19] The live-keys set — which catalog entries read the LIVE
# engine (the occurrence check below rides it).
# [v2.2.1.18] the twelve new keys (the FX majors, ADA/SOL, the five
# commodities) ride the SAME live engine — every one a live-quotes key.
_LIVE_KEYS = frozenset({
    "ibov", "sp500", "nasdaq", "ndx", "btc", "eth",
    "gold", "silver", "brent", "dxy",
    "eur_usd", "cad_usd", "gbp_usd", "jpy_usd", "cny_usd",
    "ada", "sol", "iron", "soy", "corn", "coffee", "pulp",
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

# [v2.2.0.2] THE DIGEST'S ASSET KINDS (the user's ask: "add a config to
# select what kind of asset to show, if its BDR, regular B3 assets,
# UNITs, etc") — the 🕰️ O que mudou / 📈 Os maiores do dia movers read
# the same BDI vocabulary the ranking cards do, with the ticker's
# ending digits as the fallback (bdi first: Ação 2 · FII 12 · ETF 14 ·
# BDR 34-36; suffix then: 32-39 = BDR, 11/12 = unit, 3-10 = ação).
_DIGEST_KINDS = ("acao", "fii", "etf", "unit", "bdr")
_DIGEST_KIND_LABELS = {"acao": "Ações B3", "fii": "FIIs",
                       "etf": "ETFs", "unit": "UNITs", "bdr": "BDRs"}


def _digest_kind(ticker: str, bdi_code: Any) -> str:
    """[v2.2.0.3] mistral F3 + openai F9 — the order is: the SPECIFIC
    BDI codes first (FII 12 · ETF 14 · BDR 34-36), then the SUFFIX
    (11/12 = unit — B3's real units like SANB11 trade under BDI 02
    "Lote Padrão", so the bdi==2 default must NOT fire before the
    suffix or the whole UNIT class is dead code), then BDR 32-39,
    then acao. A FII's bdi 12 still wins over its 11-suffix
    (HGLG11), and a bdi-less 11-suffix stays the documented unit
    fallback (the tooltip names Units / FIIs / ETFs)."""
    t = (ticker or "").strip().upper()
    suf = t[-2:] if len(t) >= 2 else ""
    suffix_kind = None
    if suf.isdigit():
        n = int(suf)
        if 32 <= n <= 39:
            suffix_kind = "bdr"
        elif n in (11, 12):
            suffix_kind = "unit"
        elif 3 <= n <= 10:
            suffix_kind = "acao"
    try:
        b = int(bdi_code or 0)
    except (TypeError, ValueError):
        b = 0
    if b == 12:
        return "fii"
    if b == 14:
        return "etf"
    if b in (34, 35, 36):
        return "bdr"
    if suffix_kind:
        return suffix_kind
    return "acao"


def _bdi_of(snap: dict, ticker: str) -> Any:
    """The snapshot row's bdi_code for a ticker (None when absent)."""
    for r in (snap or {}).get("symbols") or []:
        if str(r.get("ticker") or "") == ticker:
            return r.get("bdi_code")
    return None


def _alert_val_br(last: float, unit: str | None) -> str:
    """[v2.2.0.3] minimax (low) — the market-alert card's value read:
    the unit belongs BEFORE the number ("R$ 12,00", never
    "12,00R$"); non-currency units trail with a space."""
    if unit == "R$":
        return "R$ " + fmt_num(last)
    return fmt_num(last) + ((" " + unit) if unit else "")


def _dpa_digest_br(v: float) -> str:
    """[v2.2.0.2] the ✅ Pagamentos read — 2 decimals (4 under R$ 0,10,
    the real sub-centavo DPA rates), the trailing zeros trimmed: the
    old 6-decimal float artifact read "R$ 0,060001"."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "R$ 0,00"
    dec = 4 if 0 < v < 0.10 else 2
    txt = fmt_num(v, decimals=dec)
    if "," in txt:
        while txt.endswith("0") and dec > 2:
            txt = txt[:-1]
            dec -= 1
    return "R$ " + txt


def _dpa_chip_for(v: float) -> dict | None:
    """The DPA ladder's own color on a per-share rate (the user's
    "apply color scheme to tickers, and DPA, etc" ask)."""
    try:
        from skills._colors.dpa import dpa_range_color
        return dpa_range_color(float(v))
    except Exception:
        return None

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


# [v2.2.0.6] THE SECTION ICONS — ONE editable vocabulary for BOTH the
# manager's tabs (the 🔧 Gerenciar Painel, modal + side panel) and the
# page's own family surfaces (the ⭐ Observados table header, the 🕰️
# digest header). The user's ask: "like i want to change the icon for
# ⭐ Observados to 🔎 so the icon changes on both places with 1 edit".
# Default watch = 🔎 (the ask's own example — two ⭐ families were
# confusing anyway).
_ICONS_DEFAULT: dict[str, str] = {
    "macro": "📈", "ticker": "📊", "ranking": "🃏", "star": "⭐",
    "alert": "⚠️", "watch": "🔎", "digest": "🕰️",
}


def _icons_setting() -> dict[str, str]:
    """painel.icons — the section emoji overrides over the defaults."""
    out = dict(_ICONS_DEFAULT)
    raw = settings_service().get("painel.icons") or {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in _ICONS_DEFAULT and isinstance(v, str) and v.strip():
                out[k] = v.strip()[:16]
    return out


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
# [v2.1.15.5] the ⭐ CARTEIRAS family — a starred account card:
# the ranking's own 4.5 (a header strip + the rows read the same
# band a 🃏 ranking card owns).
_ROW_HEIGHT = {"macro": 1, "ticker": 3, "ranking": 4.5,
              "alert": 2, "star": 4.5}
# [v2.1.4] the per-KEY alert heights (the seed's own defaults): the two
# 📅 tabbed cards need the tab bar + 5 single-line rows — 3 row units
# fit them whole with no scroll (the user's ask: "make it fit on that
# box, it has scroll bar that is not needed").
# [v2.1.9] THE SWAP (the user's correction): the two 📅/💰 proventos
# cards are BACK (offline + shared — see _ALERT_CATALOG's note) and
# the demonstrações pair LEFT with the round that removed them; the
# two tabbed cards keep their 3.
# [v2.1.10] the new ⚠️/🔥/💼 cards: the watch + stopped pair read as
# compact 2-unit strips (a handful of rows); the 📅-shaped pair
# (heatmap + portfolio resumo) ride 3 like the tabbed cards.
# [v2.1.15] deepseek 1 (the v2.1.14 review): the v2.1.13 list cards
# fell to the 2-unit default and scrolled inside their cell — cash
# is a day-by-day 30-day calendar and insider_cluster a per-week
# cluster list (both multi-row); market carries the threshold rules
# (2 often fits, 3 never scrolls). Same class of fix as the v2.1.4
# "no scroll" round.
# [v2.2.1.12] THE RESUMO'S OWN GRID (the user's ask: "make it fit in
# 2 col, 4 lines widgets") — the 💼 card's body is the account select
# + a 2-column × 3-line KPI grid (patrimônio · dia · mês · ano · total
# · caixa), so the card seeds at FOUR row units (proj12 left the
# catalog this round).
_ALERT_KEY_HEIGHT = {"prov": 3, "prov_last": 3, "div_heat": 3,
                     "port": 4, "cash": 3,
                     "insider_cluster": 3, "market": 3,
                     # [v2.2.0.13] the 🧪 what-if widget — the form +
                     # the KPI/total reads ride 4 units on a fresh
                     # grid (the interactive pair the carteira's own
                     # panel section carries).
                     "sim": 4,
                     # [v2.2.1.16] THE USER'S MACRO WIDGET — the four
                     # family rows (TR · juros · IPCA · IGP-M · INPC)
                     # with their three-per-row compact cells read
                     # whole at 3 units, no scroll.
                     "macro": 3,
                     # [v2.2.1.16] THE DPA-CUT RULE (the painel item):
                     # a handful of one-line rows (the latest DPA vs
                     # the trailing 4 average) — the compact 2-unit
                     # strip the watch/stopped pair wears.
                     "div_cut": 2,
                     # [v2.2.1.16] THE RESULTS RADAR (the painel item):
                     # one-line rows (Δ receita / Δ margem per held
                     # ticker) — the same compact 2-unit strip.
                     "results": 2}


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
# financeiras)") — the statutory ITR/DFP deadlines of the held tickers
# + each company's most recent filed period.
# [v2.1.8] the slim-down: the DARF card (a FULL IR replay per build) and
# the two proventos cards (a FRESH ProventosService per held ticker per
# card — self-heal network syncs included, TWICE) left over the 30s
# grid-stall report; the demonstrações pair stayed.
# [v2.1.9] THE CORRECTION (the user's call — "i actually wanted to remove
# 📅 Próximas demonstrações / 🧾 Últimas demonstrações, those are the
# ones making grid loading for long"): the proventos pair is BACK and
# the demonstrações pair is the one that LEFT (the CVM per-ticker walk
# was the slow pair). The proventos cards return OFFLINE + SHARED — one
# module-level ProventosService for both cards (each ticker walked ONCE
# per 60s, not once per card) and events_for(offline=True) (the grid
# NEVER waits on the b3-dividends self-heal network sync again — the
# sync happens where the user asks for it: the Sincronização page or
# the company page). A saved layout still naming dfp/dfp_last drops at
# resolve (the grid renders what it knows; the ⚙️ box prunes stale ids).
# [v2.2.1.12] THE 💼 CARTEIRA FAMILY SPLIT (the user's ask: "create
# new subtab for ⭐Carteiras and change icon to 💼 Carteira — move
# widgets 💰 Últimos proventos / 📅 Próximos proventos / 🧪 Simular
# (what-if) / 🔥 Proventos ano × mês / 💼 Carteira (resumo)"): the five
# carteira-flavored cards LEFT the ⚠️ Avisos family and own their
# ⚙️-manager subtab (the 💼 Carteira section — layout ids keep the
# alert:<key> scheme, so a SAVED painel.layout keeps every card in
# place; only the manager's own grouping changed). The projection card
# (proj12 — "Renda projetada 12m") LEFT the catalog entirely (the
# user's "remove widget Renda projetada 12m").
_ALERT_CATALOG: list[tuple[str, str]] = [
    ("watch", "⚠️ Alertas de preço"),
    # [v2.2.1.16] THE USER'S MACRO WIDGET — the curated twelve the
    # user named (TR · Meta Selic · Selic mercado 12m + the IPCA /
    # IGP-M / INPC families — mês · 12m · ano), a 2-col ⚠️Avisos
    # widget whose rows carry THREE indicators each. The 📈 KPIs
    # macro family KEEPS its individual cards (the composite the
    # user hated is gone): the widget is an ADDITION, not a
    # replacement — both coexist.
    ("macro", "📊 Indicadores macro"),
    ("cash", "📅 Caixa — próximos 30 dias"),
    ("market", "🌐 Alertas de mercado"),
    ("insider_cluster", "🏢 Registro de cluster (insiders)"),
    ("div_stopped", "⚠️ Proventos que pararam"),
    # [v2.2.1.16] THE DPA-CUT RULE (the roadmap's painel item): the
    # held payer whose latest DPA landed ≥30% below its trailing
    # 4-event average — "seu pagador cortou o dividendo". Reads the
    # SPLIT-ADJUSTED rate (rate_adj — the v2.2.1.16 unification's
    # current-share basis), so a split never fires a false cut.
    ("div_cut", "⚠️ Corte de dividendo"),
    # [v2.2.1.16] THE RESULTS RADAR (the roadmap's painel item): each
    # held ticker's latest annual DFP pair auto-compared — Δ receita +
    # Δ margem, flagged when the period is NEW (~90 days) or the move
    # is large (±15% receita / ±5pp margem).
    ("results", "📡 Radar de resultados"),
]
# the 💼 Carteira manager family (the user's own order): the two
# proventos cards, the 🧪 what-if widget, the 🔥 heatmap and the 💼
# resumo — every one a carteira read the sidebar's own 💼 tab lists.
_CART_CATALOG: list[tuple[str, str]] = [
    ("prov_last", "💰 Últimos proventos"),
    ("prov", "📅 Próximos proventos"),
    ("sim", "🧪 Simular (what-if)"),
    ("div_heat", "🔥 Proventos ano × mês"),
    ("port", "💼 Carteira (resumo)"),
]


def _all_alert_keys() -> list[tuple[str, str]]:
    """[v2.2.1.12] the RESOLVER's known set — the two manager families
    share the ONE alert:<key> layout id scheme, so every resolve/seed/
    dispatch pass reads this union (a saved layout never drops a
    carteira card for having changed its manager subtab). The 💼
    family leads (the manager's own subtab order — the seed band and
    the dispatch walk it first)."""
    return _CART_CATALOG + _ALERT_CATALOG


# [v2.2.1.16] THE USER'S MACRO WIDGET — the curated twelve, in the
# user's own grouping: the TR · Meta Selic · Selic mercado 12m trio
# first, then the three inflation families (IPCA · IGP-M · INPC) each
# as its mês · 12m · ano row. The widget reads the SAME KPI machinery
# the individual cards do (one _kpis pass per payload — see _compute),
# so every cell carries the same honest value, tooltip and delta the
# card would; the widget never re-reads a source the payload already
# read.
_MACRO_WIDGET_ROWS: tuple[tuple[str, ...], ...] = (
    ("tr", "meta_selic", "selic_mercado_12m"),
    ("ipca_mes", "ipca_12m", "ipca_ano"),
    ("igpm_mes", "igpm_12m", "igpm_ano"),
    ("inpc_mes", "inpc_12m", "inpc_ano"),
)
_MACRO_WIDGET_KEYS: list[str] = [
    k for row in _MACRO_WIDGET_ROWS for k in row]
_MACRO_WIDGET_KEY_SET = frozenset(_MACRO_WIDGET_KEYS)
# the stash the builder reads (filled by _compute the moment the kpis
# land — the alert cards build AFTER it; a builder without a stash
# answers its honest empty, never a stale read from another payload).
_WIDGET_KPIS: list[dict[str, Any]] = []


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


def _signed_brl(v: float | None) -> str:
    """[v2.1.10] The 💼 card's signed compact BRL ("+R$ 1,23 mi")."""
    if v is None:
        return "—"
    return (("+" if v >= 0 else "−") + fmt_brl(abs(v)))


# ── [v2.1.9] THE SHARED PROVENTOS SERVICE — the Painel's two proventos
#    cards walk ONE instance (the v2.1.8 stall's root cause: each card
#    built a FRESH ProventosService per held ticker — the per-INSTANCE
#    60s events cache and per-INSTANCE self-heal flags multiplied the
#    whole walk per card). One module-level instance = each held ticker
#    walked ONCE per 60s for BOTH cards; the b3-dividends self-heal is
#    disabled on this path (events_for(offline=True)) — the grid waits
#    on local SQLite only, and the network sync stays where the user
#    asks for it (the Sincronização page / the company page).
_PROV_SERVICE: Any = None


def _proventos_service() -> Any:
    global _PROV_SERVICE
    if _PROV_SERVICE is None:
        from webui.services.proventos import ProventosService
        _PROV_SERVICE = ProventosService()
    return _PROV_SERVICE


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
        # [v2.1.15.5] "star" joins the families (the ⭐ Carteiras
        # cards — one layout id per starred ACCOUNT; a star id whose
        # account no longer exists drops at _compute's own resolve,
        # mirroring the ranking's stale-key discipline).
        if (not wid or wid in seen
                or sec not in ("macro", "ticker", "ranking", "alert",
                               "star")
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
        # [v2.2.1.16] the {fit: 1} vocabulary LEFT with the macro
        # composite it served (the user's revert — no fit migration
        # exists anymore; a stale hand-edited fit key drops silently
        # again, the pre-v2.2.1.15 contract).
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
    # [v2.2.1.12] the seed rides the UNION (the 💼 carteira cards
    # join in the user's own order — prov_last · prov · sim · div_heat
    # · port — with the ⚠️ family after them).
    for k, _t in _all_alert_keys():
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


def _data_root_key() -> str:
    """[v2.2.0.9] G18 — THE ROOT IN THE PAINEL MEMO'S SIGNATURE (the
    root-isolation sweep): overview()'s payload memo invalidated on
    the settings signature + the TTL but NOT on the resolved data
    root, so a data-root switch served the PREVIOUS root's dashboard
    (macro KPIs, rankings, proventos cards — every widget reads the
    root's own DBs) until the TTL expired. The ONE catalog chain
    (data_sources._base.catalog — the same resolver every data_source
    and JSON store rides, imported here, never core.config directly)
    joins the signature: a different root is a different payload,
    never a cross-root hit. The same contract portfolio_provents.py's
    v2.2.0.8 module caches carry."""
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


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
        # [v2.1.15] THE FX PAIRS JOIN THE LIVE FETCH (the user's ask:
        # "USD/BRL (ptax) real time like the other KPIs"): usd_brl/
        # eur_brl are NOT in _LIVE_KEYS (their KPI branch renders the
        # live read itself, with the SGS ptax as the honest fallback),
        # but they ride the SAME chain call — one quotes() budget for
        # the whole row.
        live_need = sorted(
            (_LIVE_KEYS | {"usd_brl", "eur_brl"}) & need)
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
                # [v2.1.15.3] the LIVE flag — the 📈 macro card wears
                # the green dot when its value came from the live chain
                # this refresh (the user's ask); a key the chain missed
                # renders "—" with NO dot (the honest fallback).
                _kpi = kpi(label, value_text or "—", tip)
                if v is not None:
                    _kpi["live"] = True
                kpis.append(_kpi)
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
                kpis.append(_card("Selic mercado (mês)", v,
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
                kpis.append(_card("Selic mercado (12m)", v,
                    _JUROS_ERR if not ok else
                    ("Média das taxas Selic dos últimos 12 meses "
                     "(DDM — juros) — o nível de juros que suaviza os "
                     "movimentos do Copom."),
                    None if v is None else _macro_chip(_juros_color(v))))
            elif k == "cdi_mercado_mes":
                j = juros.get("cdi") or {}
                ok = j.get("status") == "ok"
                v = j.get("month_value") if ok else None
                kpis.append(_card("CDI mercado (mês)", v,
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
                kpis.append(_card("CDI mercado (12m)", v,
                    _JUROS_ERR if not ok else
                    ("Média do CDI dos últimos 12 meses (DDM — juros)."),
                    None if v is None else _macro_chip(_juros_color(v))))
            elif k == "meta_selic_mercado_mes":
                j = juros.get("meta_selic") or {}
                ok = j.get("status") == "ok"
                v = j.get("month_value") if ok else None
                kpis.append(_card("Meta Selic mercado (mês)", v,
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
                kpis.append(_card("Meta Selic mercado (12m)", v,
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
                # [v1.28.3] The Inflação page's "IPCA (ano)" — the
                # year-to-date acumulado from the SAME ddm-inflation
                # read that page shows (the SGS series the (mês)/(12m)
                # cards read carries no year acumulado).
                i = infl.get("ipca") or {}
                ok = i.get("status") == "ok"
                v = i.get("year_acumulado") if ok else None
                kpis.append(_card("IPCA (ano)", v,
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
                kpis.append(_card("IGP-M (ano)", v,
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
                kpis.append(_card("INPC (ano)", v,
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
                # [v1.28.3] "Poupança (ano)" — the year-to-date
                # acumulado_no_ano from ddm-poupanca (the Poupança
                # page's own reading).
                ok = poup is not None and poup.get("status") == "ok"
                v = poup.get("acumulado_no_ano") if ok else None
                kpis.append(_card("Poupança (ano)", v,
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
                # [v2.1.15] LIVE-FIRST (the user's ask: "USD/BRL (ptax)
                # real time like the other KPIs"): the live chain serves
                # the intraday commercial rate (USDBRL=X); the SGS ptax
                # close stays the honest fallback — the label names
                # which one answered.
                _fx = _live.get("usd_brl") or {}
                _fxv = _fx.get("value")
                if _fxv is not None:
                    _prev = _fx.get("prev_close")
                    _src = _fx.get("source") or "—"
                    _asof = _fx.get("as_of")
                    _fx_card = kpi("USD/BRL", _brl4(_fxv),
                        ("Dólar comercial ao vivo (" + _src
                         + "); variação vs fechamento anterior."
                         + (f" Atualizado {_asof}."
                            if _asof else "")
                         + " Sem o ao vivo, lê a ptax (SGS série 1)."))
                    # [v2.1.15.3] the LIVE flag (the macro dot)
                    _fx_card["live"] = True
                    kpis.append(_fx_card)
                    if _prev:
                        _fx_pct = (_fxv / _prev - 1.0) * 100.0
                        kpis[-1]["delta"] = {
                            "text": _signed_pct(_fx_pct),
                            "dir": (1 if _fx_pct > 0
                                    else -1 if _fx_pct < 0 else 0),
                        }
                    continue
                v = _sgs_val("usd_brl")
                kpis.append(kpi("USD/BRL (ptax)", _brl4(v),
                    _SGS_DOWN_TIP if v is None else
                    ("Dólar venda — taxa ptax de fechamento. "
                     f"Ref: {_sgs_ref('usd_brl')}.") ))
            elif k == "eur_brl":
                # [v2.1.3] the euro twin — the same SGS read, its own
                # ref date; the down-tip teaches the sync (série 21620).
                # [v2.1.15] LIVE-FIRST (the same USDBRL treatment — the
                # user's ask: "EUR/BRL as well"): EURBRL=X ao vivo, a
                # ptax (SGS 21620) como fallback.
                _fx = _live.get("eur_brl") or {}
                _fxv = _fx.get("value")
                if _fxv is not None:
                    _prev = _fx.get("prev_close")
                    _src = _fx.get("source") or "—"
                    _asof = _fx.get("as_of")
                    _fx_card = kpi("EUR/BRL", _brl4(_fxv),
                        ("Euro comercial ao vivo (" + _src
                         + "); variação vs fechamento anterior."
                         + (f" Atualizado {_asof}."
                            if _asof else "")
                         + " Sem o ao vivo, lê a ptax (SGS série 21620)."))
                    # [v2.1.15.3] the LIVE flag (the macro dot)
                    _fx_card["live"] = True
                    kpis.append(_fx_card)
                    if _prev:
                        _fx_pct = (_fxv / _prev - 1.0) * 100.0
                        kpis[-1]["delta"] = {
                            "text": _signed_pct(_fx_pct),
                            "dir": (1 if _fx_pct > 0
                                    else -1 if _fx_pct < 0 else 0),
                        }
                    continue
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

    # ── [v2.1.15.2] THE B3 LIVE OVERLAY for the Painel cards ────────────────
    _LIVE_MOVER_POOL = 30          # per-universe EOD movers to re-rank live
    _LIVE_RANK_POOL = 12           # per-universe volumes/negócios to price live
    # [v2.1.15.3] the overlay walk's OWN budget (deepseek 1 / mistral F3):
    # the EOD snapshot answers underneath, so the Painel never pays the
    # full 15s chain budget on its critical path — a bounded 8s walk +
    # the 150s stale memo below (stale-while-revalidate: a still-fresh
    # memo serves instantly, the next expiry re-walks).
    _LIVE_WALK_BUDGET = 8.0
    _LIVE_MEMO_TTL = 150.0
    # [v2.1.15.4] deepseek 3 — the DOT's own honesty window: a memo
    # row older than this serves with live=False + stale=True (the
    # client paints the gray ⏱ dot, "última cotação: há Ns"), so the
    # green "● ao vivo" never claims a quote up to 149s old. The walk
    # re-serves it at the memo's own 150s expiry and the dot returns
    # green. (The memo KEY is the ticker itself — a new holding misses
    # and walks immediately, deepseek 6's contract, verified.)
    _LIVE_MEMO_STALE = 60.0
    _LIVE_MEMO: dict[str, tuple[float, dict[str, dict[str, Any]]]] = {}

    @staticmethod
    def _overlay_one(s: dict[str, Any], live: dict[str, Any]
                     ) -> dict[str, Any]:
        """Merge a live b3_quotes row over a cotahist symbol dict.

        The live row owns close / prev_close / variation_pct / day range /
        refdate / live / source / as_of; the cotahist fields survive
        underneath (name, bdi_code, volume, trade_count — the live chain
        doesn't carry those). A None/empty live value never wipes a base
        field (the TradingView fallback's absent refdate survives).
        """
        out = dict(s)
        for k, v in (live or {}).items():
            if v is not None and v != "":
                out[k] = v
        return out

    @classmethod
    def _live_candidates(cls, snap: dict, ticker_ids: list[str],
                         index_ids: list[str] | None = None,
                         star_ids: list[str] | None = None,
                         ) -> list[str]:
        """The bounded, PRIORITY-ordered tickers to fetch LIVE for the
        Painel cards.

        The cotahist snapshot spans the whole market (~1k symbols) —
        fetching live for all is infeasible inside the chain budget.
        Instead the candidates are the tickers the cards actually DISPLAY
        + a pool wide enough to re-rank the movers by live variation:

          - the user's 📊 ticker_kpis list (always live-priced);
          - [v2.1.15.3] the 📈 IBOV/SMLL Top 10 constituents (the user's
            ask: the card's PESO ranking stays cotahist, but the shown
            price/variation goes live — the same treatment every other
            card's rows carry);
          - [v2.1.15.4] the top EOD movers of ALL FOUR universes FIRST
            (the altas/baixas pool — re-sorted by live variation after
            the overlay; the cards the user reads own the budget's
            head, never behind a rank pool);
          - the top volumes + negócios per universe (price-only overlay
            — the ranking stays cotahist, the shown price goes live).

        [v2.1.15.3] F2 (openai P2) — the result is an ORDERED LIST, not a
        set: the ticker KPIs and the index constituents ride FIRST (the
        explicitly displayed cards own the head of the walk's budget;
        an alphabetical sort could starve them on a big book), the
        ranking pools after them. ``_fetch_b3_live`` preserves this
        order into b3_quotes, whose chunk loop serves the head first.
        """
        syms = snap.get("symbols", []) if snap.get("status") == "ok" else []
        ordered: list[str] = []
        seen: set[str] = set()

        def _add(tk: str) -> None:
            tk = str(tk or "").strip().upper()
            if tk and tk not in seen and _TICKER_RE.match(tk):
                seen.add(tk)
                ordered.append(tk)

        for tk in (ticker_ids or []):
            _add(tk)
        # [v2.1.15.5] THE ⭐ CARTEIRAS' OWN HELD TICKERS — the starred
        # accounts' positions ride right after the configured ticker
        # KPIs (the user's own money owns the head of the budget,
        # never behind the rank pools).
        for tk in (star_ids or []):
            _add(tk)
        for tk in (index_ids or []):
            _add(tk)
        # the per-universe pools — movers (by |variation|), volumes,
        # negócios. [v2.1.15.4] MOVERS FIRST, ACROSS EVERY UNIVERSE
        # (the user's report: "not all tickers in Maiores Baixas and
        # Maiores Altas have LIVE dots"): the old per-universe loop
        # rode each universe's movers + volumes + negócios together,
        # so on the 8s budget the ETF/FII/BDR MOVERS pools sat behind
        # ~96 rank-pool tickers — the movers cards the user reads
        # wore EOD prices while the walk was still pricing the
        # negócios/volumes pools. The movers pools of ALL FOUR
        # universes now own the head right after the displayed cards;
        # the rank pools (price-only overlays — the ranking itself
        # stays cotahist) ride the tail of the budget.
        slices = {
            2: [s for s in syms if s.get("bdi_code") == 2],
            14: [s for s in syms if s.get("bdi_code") == 14],
            12: [s for s in syms if s.get("bdi_code") == 12],
        }
        bdrs = [s for s in syms if _is_bdr(s.get("ticker", ""))]
        universes = (slices[2], slices[14], slices[12], bdrs)
        for pool in universes:
            liquid = [s for s in pool
                      if s.get("variation_pct") is not None
                      and s.get("trade_count", 0) >= _MIN_TRADES]
            for s in sorted(liquid,
                            key=lambda x: -abs(x["variation_pct"])
                            )[:cls._LIVE_MOVER_POOL]:
                _add(s["ticker"])
        for pool in universes:
            for s in sorted(pool,
                            key=lambda x: -x.get("trade_count", 0)
                            )[:cls._LIVE_RANK_POOL]:
                _add(s["ticker"])
            for s in sorted(pool,
                            key=lambda x: -x.get("volume") or 0.0
                            )[:cls._LIVE_RANK_POOL]:
                _add(s["ticker"])
        return ordered

    @classmethod
    def _live_overlay_snap(cls, snap: dict,
                           live_map: dict[str, dict[str, Any]]
                           ) -> dict:
        """A NEW snapshot whose symbols carry the live overlay (only the
        tickers the chain actually served — the rest keep their cotahist
        row untouched). The snapshot's status / session_date survive."""
        if not live_map or snap.get("status") != "ok":
            return snap
        syms = [cls._overlay_one(s, live_map.get(s.get("ticker", "")))
                for s in snap.get("symbols", [])]
        out = dict(snap)
        out["symbols"] = syms
        return out

    @classmethod
    def _fetch_b3_live(cls, tickers: list[str]
                      ) -> dict[str, dict[str, Any]]:
        """Live b3_quotes for the list (never raises; partial is honest).

        [v2.1.15.3] THE STALE-WHILE-REVALIDATE MEMO + the SHORT budget
        (deepseek 1 / mistral F3): the Painel's payload build used to
        pay the live walk synchronously on EVERY 60s expiry — a cold
        chain added up to the full 15s to the page the user opens
        first every morning. Now (a) the walk runs on the class's own
        8s budget (the EOD snapshot answers underneath — bounded
        staleness beats a stalled paint), and (b) a served row is
        MEMOIZED for 150s: the next loads read the memo instantly and
        the dot keeps its "ao vivo" meaning (a couple of minutes old
        live quote is still the freshest read on the page; the rows
        carry as_of). The PRIORITY ORDER of ``tickers`` is preserved —
        the head of the list is the head of the walk's budget (openai
        F2: the configured cards are served first, never starved by
        an alphabetical sort).
        """
        if not tickers:
            return {}
        now = time.monotonic()
        out: dict[str, dict[str, Any]] = {}
        to_fetch: list[str] = []
        for tk in tickers:
            hit = cls._LIVE_MEMO.get(tk)
            if hit and now - hit[0] < cls._LIVE_MEMO_TTL:
                row = hit[1]
                # [v2.1.15.4] deepseek 3 — THE DOT'S HONESTY WINDOW: a
                # memo-served row older than 60s no longer wears the
                # green "● ao vivo" (a 149s-old price is not "ao
                # vivo"); it serves with stale=True and the client
                # paints the gray ⏱ dot (the as_of tooltip already
                # names the stamp). The walk at the 150s expiry
                # re-serves it live and the dot returns green.
                if now - hit[0] >= cls._LIVE_MEMO_STALE:
                    row = dict(row)
                    row["live"] = False
                    row["stale"] = True
                out[tk] = row
            else:
                to_fetch.append(tk)
        if to_fetch:
            try:
                res = _b3_live(list(to_fetch),
                               deadline=cls._LIVE_WALK_BUDGET)
            except Exception:
                res = {"symbols": []}
            served = {r.get("ticker"): r
                      for r in res.get("symbols", [])
                      if r.get("ticker") and r.get("close")}
            out.update(served)
            for tk, row in served.items():
                cls._LIVE_MEMO[tk] = (time.monotonic(), row)
        return out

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
                       tickers: list[str] | None = None,
                       live_map: dict[str, dict[str, Any]] | None = None,
                       ) -> list[dict[str, Any]]:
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
                    # [v2.1.15.3] F3 (openai P2) — the FALLBACK rows get
                    # the live overlay TOO: a configured ticker absent from
                    # the active snapshot window (an illiquid paper, 10+
                    # sessions silent) used to display its last cotahist
                    # close even when the live chain HAD just answered it.
                    # The overlay owns only its own keys — the fallback
                    # row's name/bdi/volume/trades survive underneath.
                    row = s
                    if live_map and live_map.get(s["ticker"]):
                        row = self._overlay_one(s, live_map[s["ticker"]])
                    qmap[s["ticker"]] = row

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
                # [v2.1.15.2] the ``live`` flag — the close/variation
                # came from the b3_quotes chain this refresh (the user's
                # "update card to also use LIVE quotes"); the client
                # badges it so a live price is distinguishable from the
                # EOD fallback. The 52-week range / volume / trades stay
                # COTAHIST (the live chain carries none of those).
                "live": bool(q.get("live")),
                # [v2.1.15.4] deepseek 3 — the memo-served STALE flag
                # (60–150s old live quote: gray ⏱ dot, not green).
                "stale": bool(q.get("stale")),
                "tooltip": (f"{name or tk} · {kind} — "
                            + ("cotação ao vivo (Yahoo/TradingView)"
                               if q.get("live")
                               else ("cotação ao vivo de há alguns"
                                     " instantes (aguarda re-leitura)"
                                     if q.get("stale")
                                     else "cotação do último pregão "
                                          "(COTAHIST)"))
                            + "; máx/mín das últimas 52 semanas; "
                            "volume financeiro do pregão."),
            })
        return out

    # ── index cards (IBOV / SMLL) ───────────────────────────────────────────
    def _index_card(self, code: str, title: str, quotes: dict | None,
                    live_map: dict[str, dict[str, Any]] | None = None,
                    ) -> dict[str, Any]:
        """Top 10 constituents by weight, enriched with value + variation.

        [v2.1.15.4] openai F3 — the LIVE FALLBACK the ticker cards
        already had: the constituents joined the live WALK at priority
        (v2.1.15.3), but the card read its prices from the SNAPSHOT's
        quote map only — a constituent absent from the cotahist window
        (an illiquid paper, 10+ sessions silent) was fetched live and
        then silently DISCARDED, rendering "—" under a dot the chain
        had earned. Now each row prefers the snapshot quote with its
        live overlay, and a constituent the snapshot missed falls back
        to its OWN live row straight from the walk (name/peso stay
        the index's own — the live chain owns neither).
        """
        card: dict[str, Any] = {"key": code.lower(), "title": title,
                                "subtitle": "", "error": None, "items": []}
        try:
            data = _query_index(code)
        except Exception:
            data = {"status": "error"}
        if data.get("status") != "ok" or not data.get("constituents"):
            card["error"] = _INDEX_ERR
            return card

        def _row_quote(tk: str) -> dict[str, Any]:
            q = dict((quotes or {}).get(tk) or {})
            if not q and (live_map or {}).get(tk):
                q = dict(live_map[tk])
            return q

        constituents = data["constituents"][:_card_rows()]
        ref = _fmt_date(data.get("ref_date", ""))
        card["subtitle"] = f"Maiores pesos — carteira de {ref or '-'}"
        card["items"] = [
            {
                "ticker": c["ticker"],
                "name": c.get("company_name") or "",
                "value": _quote_text(_row_quote(c["ticker"]).get("close")),
                "price": _price_pill(_row_quote(c["ticker"]).get("close")),
                "variation": _signed_pct(
                    _row_quote(c["ticker"]).get("variation_pct")),
                "extra": {"label": "peso",
                          "text": _fmt_weight(c.get("participation"))},
                # [v2.1.15.3] the LIVE flag (the user's ask: "the tickers
                # in those can have their prices updated LIVE if
                # possible") — the constituents joined the live overlay
                # pool (their price/variation answer live during the
                # pregão), so the row wears the green dot like every
                # other live-priced card. The PESO stays cotahist.
                # [v2.1.15.4] the dot only fires when the DISPLAYED
                # price actually came from the live chain (openai F3's
                # "show the dot only when a live quote supplied the
                # price") — the snapshot row carries ``live`` only
                # when the overlay landed; the fallback row IS the
                # live one.
                "live": bool(_row_quote(c["ticker"]).get("live")),
                # [v2.1.15.4] deepseek 3 — the memo STALE flag rides
                # the index rows too (gray ⏱ when 60–150s old).
                "stale": bool(_row_quote(c["ticker"]).get("stale")),
            }
            for c in constituents
        ]
        return card

    # ── [v2.1.15.5] THE ⭐ CARTEIRAS FAMILY ────────────────────────────
    # The user's ask: "i want to add new set of Carts to Carteiras
    # selected to be on painel with ⭐ — display on header daily gain
    # and list of all the assets Tickers, volume, Live quotes $ and %
    # like apply color schemes like the other cards; create one card
    # per ⭐ account; similar to 🃏 Cards de ranking". One card per
    # starred account (the painel.layout's star:{account_id} entries,
    # picked in the ⚙️ box's own ⭐ Carteiras section): the header
    # strip reads the account's day gain (R$ and %, the same
    # Σ qty × (cotação − fech. anterior) the LIVE/Diário read serves)
    # and every held ticker rides a ranking-style row — the live dot,
    # the price pill, the signed % and the position as the row's own
    # extra. The account's held tickers joined the LIVE walk at
    # priority (see _live_candidates), so the prices answer live
    # during the pregão like every other card's rows.
    @staticmethod
    def _star_catalog() -> list[dict[str, Any]]:
        """The accounts that carry the ⭐ (the carteira page's own
        ☆→⭐ toggle) — the ONLY candidates the ⚙️ box's ⭐ section
        lists (the user's rule: "i just want the carteiras with ⭐, to
        make easier to select"), each titled "usuário · carteira" so
        same-named accounts across users tell apart (the user's own
        ask). A local store read, never the network."""
        try:
            from webui.services.portfolio import portfolio_service
            snap = portfolio_service()._snapshot()
            user_by_id = {u["id"]: (u.get("name") or "").strip()
                          for u in snap.get("users", [])}
            out: list[dict[str, Any]] = []
            for a in snap.get("accounts", []):
                if not a.get("watch"):
                    continue     # no ⭐ — not a candidate (the user's rule)
                uname = user_by_id.get(a.get("user_id") or "", "")
                title = (a.get("name") or a["id"]).strip()
                if uname:
                    title = f"{uname} · {title}"
                out.append({"key": a["id"], "title": title})
            return out
        except Exception:
            return []

    def _star_cards(self, star_keys: list[str],
                    quotes: dict | None,
                    live_map: dict[str, dict[str, Any]] | None = None,
                    session_date: str = "",
                    ) -> list[dict[str, Any]]:
        """One card per starred account — the header's day gain + every
        held ticker's live quote (price pill + signed % + position),
        the ranking row's own shape and color scheme.
        [v2.1.15.6] THE TITLE CARRIES THE USER (the user's ask:
        "include user name before carteiras name") — ⭐ Ana · XP,
        so same-named accounts across users tell apart on the grid
        too. [mistral F3] THE HEADER'S OWN CLOCK: a strip labeled
        "hoje" used to sum live rows (today's session) with EOD rows
        (the last two synced pregões — yesterday's gain); when any
        row is live-served the header reads the LIVE rows only and
        the subtitle names the partial read.
        [v2.1.15.7] deepseek #4 — a FULLY-EOD book (a weekend, an
        outage) names the SESSION the gain belongs to
        ("08/12 · fechamento") instead of a "hoje" that lies by a
        day; the label rides gain_lbl."""
        from webui.services.portfolio import portfolio_service
        svc = portfolio_service()
        snap = svc._snapshot()
        if not snap.get("accounts"):
            return []
        by_id = {a["id"]: a for a in snap["accounts"]}
        user_by_id = {u["id"]: (u.get("name") or "").strip()
                      for u in snap.get("users", [])}
        qmap = dict(quotes or {})
        out: list[dict[str, Any]] = []
        for aid in star_keys:
            acc = by_id.get(aid)
            if not acc:
                continue     # a deleted account — the id drops
            uname = user_by_id.get(acc.get("user_id") or "", "")
            acc_name = (acc.get("name") or aid).strip()
            card: dict[str, Any] = {
                "key": aid, "account_id": aid,
                "title": ("⭐ " + (f"{uname} · {acc_name}" if uname
                            else acc_name)),
                "subtitle": "", "error": None, "items": [],
                "gain_brl": None, "gain_pct": None, "tone": "zero",
            }
            acc_txs = [t for t in snap.get("txs", [])
                       if t.get("account_id") == aid]
            if not acc_txs:
                card["empty"] = ("Sem transações — a conta ainda não "
                                 "tem livro.")
                out.append(card)
                continue
            # [v2.2.0.10] rev= threading sweep — the walk keys on the
            # SNAPSHOT's revision (a mutation between the snapshot and
            # the replay must neither serve nor publish a stale walk
            # under the new revision).
            raw, _shorts = svc._replay_for(aid, acc_txs, rev=snap["rev"])
            held = {tk: pos for tk, pos in (raw or {}).items()
                    if abs(pos.get("qty", 0.0)) > 1e-9}
            if not held:
                card["empty"] = ("Posição zerada — a conta não mantém "
                                 "papéis.")
                out.append(card)
                continue
            # the quotes: the market snapshot's live-overlaid rows
            # first (name/bdi/volume ride underneath), the walk's own
            # live row when the snapshot window missed the paper, and
            # the portfolio's own quote as the honest EOD fallback.
            svc._refresh_quotes(set(held))
            rows: list[tuple[str, dict[str, Any]]] = []
            for tk, pos in held.items():
                # [v2.2.0.1] claude #4 — LIVE BEATS A STALE SNAPSHOT:
                # the old `qmap or live_map or …` chain let an EOD-only
                # snapshot row WIN over a fresher live row the walk had
                # fetched for the same paper (the snapshot's window can
                # carry yesterday's close while the chain carries now),
                # dropping the ticker from the header's live read. The
                # LIVE row now wins when the snapshot's is not itself
                # live — merged over the snapshot's metadata (name /
                # kind / volume / 52w ride underneath).
                _qs = qmap.get(tk)
                _lv = live_map.get(tk)
                if _qs is not None and not _qs.get("live") \
                        and _lv is not None:
                    q = {**_qs, **_lv}
                elif _qs is not None:
                    q = _qs
                elif _lv is not None:
                    q = _lv
                else:
                    q = svc._quote(tk) or {}
                rows.append((str(tk), {**q, "qty": pos.get("qty", 0.0)}))
            # by the position's weight — the heaviest paper reads first
            def _pos_val(r: tuple[str, dict[str, Any]]) -> float:
                c = r[1].get("close")
                try:
                    return abs(float(c) * float(r[1]["qty"]))
                except (TypeError, ValueError):
                    return 0.0
            rows.sort(key=_pos_val, reverse=True)

            gain = 0.0
            base = 0.0
            complete = True
            items: list[dict[str, Any]] = []
            for tk, q in rows:
                close = q.get("close")
                prev = q.get("prev_close")
                qty = float(q.get("qty") or 0.0)
                var = q.get("variation_pct")
                pos_val = (close * qty
                           if close is not None else None)
                if close is None:
                    complete = False
                if prev is not None and close is not None:
                    gain += (float(close) - float(prev)) * qty
                    base += float(prev) * qty
                else:
                    complete = False
                live_row = (live_map or {}).get(tk) or {}
                items.append({
                    "ticker": tk,
                    "name": (q.get("name") or live_row.get("name")
                             or "").strip(),
                    "value": _quote_text(close),
                    "price": _price_pill(close),
                    "variation": _signed_pct(var),
                    "extra": ({"label": "posição",
                               "text": fmt_brl(pos_val)}
                             if pos_val is not None else None),
                    "qty": qty,
                    "live": bool(q.get("live")),
                    "stale": bool(q.get("stale")),
                    "tooltip": (f"{qty:g} un × "
                                + _quote_text(close)
                                + " — o valor da posição no papel; a "
                                "cotação "
                                + ("ao vivo (Yahoo/TradingView)"
                                   if q.get("live")
                                   else ("ao vivo de há alguns instantes"
                                         " (aguarda re-leitura)"
                                         if q.get("stale")
                                         else "do último pregão "
                                              "(COTAHIST)"))
                                + "; o ganho do dia lê cotação − "
                                  "fechamento anterior."),
                })
            # [v2.1.15.6] mistral F3 — THE HEADER'S OWN CLOCK: with at
            # least one row live-served, the header's "hoje" reads the
            # LIVE rows only (an EOD row would contribute YESTERDAY's
            # gain to today's strip); the subtitle names the partial
            # read. A fully-EOD account keeps the whole-book EOD read.
            # The completeness gate stays the WHOLE book (a row with no
            # quote at all still hides the gain — "cotação incompleta",
            # the v2.1.15.5 convention): the partial rule only decides
            # which rows CONTRIBUTE, never whether the read is complete.
            live_src = [(tk, q) for tk, q in rows if q.get("live")]
            partial_live = bool(live_src) and len(live_src) < len(rows)
            if live_src:
                gain = 0.0
                base = 0.0
                for _tk, q in live_src:
                    close = q.get("close")
                    prev = q.get("prev_close")
                    qty = float(q.get("qty") or 0.0)
                    if close is None or prev is None:
                        continue
                    gain += (float(close) - float(prev)) * qty
                    base += float(prev) * qty
            pct = ((gain / base) * 100.0
                   if (complete and abs(base) > 1e-9) else None)
            n_live = sum(1 for it in items if it["live"])
            n_stale = sum(1 for it in items if it["stale"] and
                           not it["live"])
            # [v2.1.15.7] deepseek #4 — the ZERO-live book's header
            # names its session ("08/12 · fechamento"), never a
            # "hoje" carrying yesterday's move; any live row keeps
            # the honest "hoje".
            gain_lbl = "hoje"
            if not n_live:
                _d = str(session_date or "")[:10]
                gain_lbl = (f"{_d[8:10]}/{_d[5:7]} · fechamento"
                            if len(_d) == 10 else "fechamento")
            card.update({
                "items": items,
                "gain_brl": _signed_brl(gain) if complete else None,
                "gain_pct": _signed_pct(pct) if pct is not None else None,
                "tone": ("pos" if gain > 1e-9
                         else "neg" if gain < -1e-9 else "zero"),
                "day_complete": complete,
                "live_n": n_live,
                "live_m": len(items),
                "gain_lbl": gain_lbl,
            })
            # [v2.1.15.5] the subtitle reads the COVERAGE only — the
            # day gain lives in its own colored header strip (the
            # client's home-star-gain line, gain_brl/gain_pct/tone).
            # [v2.1.15.6] mistral F3 — the partial-live read names
            # itself ("ganho parcial ao vivo (N/M)").
            sub = f"{len(items)} posições"
            if n_live:
                sub += f" · {n_live}/{len(items)} ao vivo"
                if n_stale:
                    sub += f" · {n_stale} desatualizado"
            elif n_stale:
                sub += f" · {n_stale} desatualizado"
            if partial_live:
                sub += (f" · ganho parcial ao vivo "
                        f"({len(live_src)}/{len(items)})")
            if not complete:
                sub += " · cotação incompleta"
            card["subtitle"] = sub
            # [v2.2.0.2] THE 🔥 HEATMAP, PER ⭐ CARTEIRA (the roadmap
            # item: "Painel card: dividends year×month heatmap … but
            # per ⭐ Carteiras"): the account's own proventos year×month
            # grid rides the card — the seasonality question answered
            # on the Painel itself, one grid per starred account. The
            # offline walk (no network self-heal), the report's own
            # payment-date/cash-truth convention.
            try:
                from webui.services.portfolio_provents import \
                    proventos_report as _prov_rep
                _pr = _prov_rep(f"account:{aid}", offline=True)
                if _pr.get("ok") and (_pr.get("heatmap") or {}).get("years"):
                    card["heatmap"] = _pr["heatmap"]
            except Exception:
                pass
            out.append(card)
        return out

    # ── cotahist ranking cards ──────────────────────────────────────────────
    def _ranking_cards(self, snap: dict,
                       live_count: int = 0) -> list[dict[str, Any]]:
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

        [v2.1.15.2] THE LIVE OVERLAY — the snapshot's symbols already
        carry the b3_quotes overlay (close/variation go live where the
        chain answered; the rest keep the cotahist EOD). The altas/
        baixas ``sorted(variation_pct)`` therefore re-ranks by LIVE
        variation for the served tickers (the user's "adapt Maiores
        Altas and Maiores Baixas, to reflect LIVE prices"); negócios/
        volumes keep the cotahist trade_count/volume ranking (the live
        chain carries neither — the user's "dont know if we can get
        Maiores Volumes and Mais Negócios, to rank it properly for
        LIVE"), but the PRICE shown is live. Each row carries a ``live``
        flag so the client can badge the live-priced tickers.

        [v2.1.15.4] F4 (openai P3) — THE COUNT IS THE CARD'S OWN: the
        subtitle used to disclose the GLOBAL walk count (len(live_map)
        — ticker KPIs, index constituents, movers and rank pools all
        mixed), so a card could read "20 ao vivo" with only a few of
        ITS rows actually served. Each card now discloses its OWN
        displayed coverage — "N/M ao vivo" — the honest mixed-basis
        read (mistral F2's disclosure, scoped to what the reader is
        actually looking at). ``live_count`` (the global) stays only
        as the legacy parameter; the subtitle ignores it.
        """
        if snap.get("status") != "ok":
            err = {"subtitle": "", "error": _COTAHIST_ERR, "items": []}
            return [{"key": k, "title": t, **err}
                    for k, t in _COTAHIST_CARDS]

        session = _fmt_date(snap.get("session_date", "")) or "-"
        symbols = snap.get("symbols", [])
        base_sub = f"Pregão de {session}"

        def sub_for(items: list[dict[str, Any]]) -> str:
            # the card's OWN live coverage — N of the M displayed rows
            # wear the dot; the honest "demais: fechamento" names the
            # mixed basis only when it IS mixed.
            # [v2.1.15.5] openai P3 #6 — THREE states, not two: a STALE
            # memo row (60–150s old, the gray ⏱ dot) is neither "ao
            # vivo" nor a COTAHIST close — naming it "fechamento" lied
            # about the basis. The subtitle now counts the stale rows
            # in their own bucket ("· N desatualizado").
            n = sum(1 for s in items if s.get("live"))
            nst = sum(1 for s in items
                      if s.get("stale") and not s.get("live"))
            if not n and not nst:
                return base_sub
            out = base_sub
            if n:
                out += f" · {n}/{len(items)} ao vivo"
            if nst:
                out += (f" · {nst} desatualizado" if n
                        else f" · {nst}/{len(items)} desatualizado")
            if n and (len(items) - n - nst) > 0:
                out += " (demais: fechamento)"
            return out

        def row(s: dict[str, Any], extra: dict | None = None) -> dict[str, Any]:
            # [v1.28.3] The STANDARDIZED ranking row —
            # "ticker - that extra info - price - %": the extra (peso,
            # negócios, volume…) rides right after the ticker and the
            # PRICE is always the row's main value (pill). The NAME
            # moves to the tooltip when an extra exists (the client
            # shows it in the info slot otherwise).
            # [v2.1.15.2] the ``live`` flag — the symbol's close/
            # variation came from the live chain this refresh (the
            # client badges it so a live price is distinguishable from
            # the EOD fallback).
            return {
                "ticker": s["ticker"],
                "name": s["name"],
                "value": _quote_text(s.get("close")),
                "price": _price_pill(s.get("close")),
                "variation": _signed_pct(s.get("variation_pct")),
                "extra": extra,
                "live": bool(s.get("live")),
                # [v2.1.15.4] deepseek 3 — the STALE twin of the live
                # flag: the price came from the live chain but the memo
                # is 60–150s old (the gray ⏱ dot, not the green one).
                "stale": bool(s.get("stale")),
            }

        top = _card_rows()

        def trades_card(key: str, title: str,
                        universe: list[dict[str, Any]]) -> dict[str, Any]:
            # Mais negócios — by trade_count (volume as the row's context).
            data = sorted(universe,
                          key=lambda s: -s["trade_count"])[:top]
            items = [row(s, {"label": "negócios",
                             "text": fmt_num(s["trade_count"],
                                             decimals=0)})
                     for s in data]
            return {
                "key": key, "title": title, "subtitle": sub_for(items),
                "error": None, "items": items,
            }

        def volume_card(key: str, title: str,
                        universe: list[dict[str, Any]]) -> dict[str, Any]:
            # Maiores volumes — financial volume (quantidade × preço);
            # the row STANDARDIZED with every other card: the VOLUME
            # rides the info slot, the COTAÇÃO is the main value (pill).
            data = sorted(universe,
                          key=lambda s: -s.get("volume") or 0.0)[:top]
            items = [row(s, {"label": "volume",
                             "text": fmt_brl(s.get("volume") or 0.0)})
                     for s in data]
            return {
                "key": key, "title": title, "subtitle": sub_for(items),
                "error": None, "items": items,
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
            up_items = [row(s) for s in gainers]
            down_items = [row(s) for s in losers]
            return [
                {"key": key_up, "title": title_up,
                 "subtitle": sub_for(up_items),
                 "error": None, "items": up_items},
                {"key": key_down, "title": title_down,
                 "subtitle": sub_for(down_items),
                 "error": None, "items": down_items},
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
        """[v2.1.9] the proventos pair back (offline + shared — see
        _ALERT_CATALOG's note); the demonstrações pair left with the
        round that removed them (the user's correction: THAT pair was
        the 30s one).
        [v2.1.10] the round's four new cards join (see the catalog):
        watch (the ⚠️ price-alerts state — [v2.2.1.8] the unification:
        every alert in the book, not the ⭐ targets), div_stopped (⏸️
        pagadores que pararam), div_heat (🔥 ano × mês) and port (💼
        resumo da carteira) — every one reads local SQLite (offline
        walks), the same grid-speed contract the prov pair restored.
        [v2.1.13.1] THE CARD TIMING LOG — the user's diagnosis ask
        ("be able to load one by one to identify which one is the
        problem"): every card build is timed; anything over 1s prints
        ``[webui] slow card …`` to the server log, so a future stall
        names its own offender in the first line of the report."""
        import time as _time
        builders: dict[str, Any] = {
            "prov": HomeService._prov_alert_card,
            "prov_last": HomeService._prov_last_card,
            "watch": HomeService._price_alert_card,
            # [v2.2.1.16] THE USER'S MACRO WIDGET — the curated twelve
            # (TR · Meta Selic · Selic mercado 12m + the IPCA/IGP-M/
            # INPC families) as a ⚠️Avisos card; reads the stash
            # _compute filled from the payload's own _kpis pass.
            "macro": HomeService._macro_widget_card,
            # [v2.1.13] the round's three cards: the 30-day cash
            # calendar, the market-threshold rules (a family SEPARATE
            # from the ⭐) and the insider cluster-buy read (REGISTROS
            # DE COMPRA).
            "cash": HomeService._cash_agenda_card,
            "market": HomeService._market_alert_card,
            "insider_cluster": HomeService._insider_cluster_card,
            "div_stopped": HomeService._div_stopped_card,
            # [v2.2.1.16] THE DPA-CUT RULE — the held payer whose latest
            # DPA landed ≥30% below the trailing 4-event average (the
            # split-adjusted basis — see _div_cut_card).
            "div_cut": HomeService._div_cut_card,
            # [v2.2.1.16] THE RESULTS RADAR — the held tickers' latest
            # annual DFP pair auto-compared (Δ receita + Δ margem —
            # see _radar_card).
            "results": HomeService._radar_card,
            "div_heat": HomeService._div_heat_card,
            "port": HomeService._portfolio_card,
            # [v2.2.0.13] the what-if widget (the interactive client
            # body rides the payload's tickers — see _sim_card).
            # [v2.2.1.12] proj12 left the catalog this round (the
            # user's "remove widget Renda projetada 12m" — a saved
            # layout still naming it drops at resolve).
            "sim": HomeService._sim_card,
        }
        cards: list[dict[str, Any]] = []
        # [v2.2.1.12] the dispatch order rides the UNION (the two
        # manager families share the alert:<key> id scheme — the
        # carteira cards build in the user's own 💼 order).
        for k, _t in _all_alert_keys():
            if k not in keys:
                continue
            _t0 = _time.monotonic()
            try:
                cards.append(builders[k]())
            except Exception as _e:      # pragma: no cover — the safety net
                # ONE broken card must never kill the whole grid (the
                # user keeps every OTHER card + the ⚙️ box to disable
                # the offender): the card renders its honest error row.
                print(f"[webui] card error: alert:{k}: "
                      f"{type(_e).__name__}: {_e}", file=sys.stderr)
                title = next((t for _k, t in _all_alert_keys()
                              if _k == k), k)
                cards.append({
                    "key": k, "title": title,
                    "subtitle": "Este card falhou ao carregar",
                    "href": "/webui/settings",
                    "empty": (f"Erro ao montar este card "
                              f"({type(_e).__name__}) — os demais "
                              "seguem normais; desative-o ou recarregue "
                              "pelo ⚙️ Gerenciar Painel."),
                    "tooltip": "O card falhou ao montar — o erro está "
                               "no log do servidor ([webui] card error).",
                    "items": [],
                })
            finally:
                _dt = _time.monotonic() - _t0
                if _dt > 1.0:
                    print(f"[webui] slow card: alert:{k} "
                          f"took {_dt:.1f}s", file=sys.stderr)
        return cards

    # ── [v2.1.4] THE HELD-TICKERS READ — the CURRENTLY-OWNED set the
    #    proventos cards' Minha carteira tabs walk (the sold tickers
    #    stay out). [v2.1.9] the proventos pair is BACK (offline +
    #    shared — see _ALERT_CATALOG's note) and reads it again.
    #    [v2.1.10] the ⏸️ stopped-payers card reads it too. (The v2.1.7
    #    era's DUPLICATE definition below the first one — a dead first
    #    copy the round left behind — left with it.)
    @staticmethod
    def _held_tickers() -> set[str]:
        """[v2.1.4] The tickers the book CURRENTLY OWNS (long, > 0) —
        across every user/account (the sold tickers stay out: "dont
        include ones i have sold already, just what i current own").
        [v2.2.1.14] openai (the v2.2.1.13 review) — the old swallow
        caught every snapshot/replay failure into an EMPTY set, so a
        broken book made the proventos/stopped-payer/insider cards
        report "no findings" over a failed read (the false-empty
        class the round kills). The failure now PROPAGATES — the
        dispatcher's per-card net renders the honest failure card
        (the digest box keeps its own local degrade — the box is
        informational and must never take the whole grid down)."""
        from webui.services.portfolio import portfolio_service
        snap = portfolio_service()._snapshot()
        svc = portfolio_service()
        held: set[str] = set()
        for acc in snap["accounts"]:
            acc_txs = [t for t in snap["txs"]
                       if t.get("account_id") == acc["id"]]
            if not acc_txs:
                continue
            raw, _shorts = svc._replay_for(acc["id"], acc_txs,
                                            rev=snap["rev"])
            for tk, pos in raw.items():
                if pos.get("qty", 0.0) > 1e-9:
                    held.add(tk)
        return held

    # [v2.1.9] the compact type badge the cards' rows wear (DIV · JCP…).
    _PROV_SHORT_TYPE = {"div": "DIV", "jcp": "JCP", "rend": "REND",
                        "at_monetaria": "ATM", "rest": "REST"}

    @staticmethod
    def _prov_dpa(rate: float | None) -> dict[str, Any]:
        """[v2.1.11] The DPA chip payload for a proventos-widget row —
        the SAME salmon → blues range scheme every Proventos table
        wears (skills/_colors/dpa.py, single source of truth), so the
        widget value reads at a glance like every other DPA surface
        (the user's ask: "apply company color scheme and DPA to company
        names and proventos")."""
        try:
            from skills._colors.dpa import dpa_range_color
            return dpa_range_color(
                float(rate) if rate is not None else None)
        except Exception:
            return {"bg": "", "color": "", "range": "-"}

    # [v2.1.9] the "Últimos" pair's 30-day window (deeper history lives
    # on the company page + the 🔥 heatmap).
    _PROV_LAST_WINDOW_DAYS = 30

    @staticmethod
    def _prov_alert_card() -> dict[str, Any]:
        """📅 Próximos proventos — RESTORED [v2.1.9] (offline + shared).

        The v2.1.8 removal walked a FRESH ProventosService per held
        ticker PER CARD — the b3-dividends self-heal network syncs
        included, twice (the 30s grid). The pair is back reading the
        ONE module-level service (``_proventos_service()``) with
        ``events_for(tk, offline=True)`` — a ticker with no local data
        answers empty in local-SQL time; the grid never waits on the
        network again. Everything else is the card's own v2.1.7 shape:
        two tabs (MINHA CARTEIRA — the held tickers' own events — and
        TODOS — the market's announced agenda, B3 + DDM read straight
        from SQLite), the actionable date rule (com when the ex-date is
        still ahead, paga when only the credit remains).
        """
        card: dict[str, Any] = {
            "key": "prov", "title": "📅 Próximos proventos",
            # [v2.2.2.3] U4 — the ordering key is DATA EX now (the
            # user's ask: "DPA anunciados · por data com → change to
            # data ex"): the ex-date column + the ex-first sort; the
            # due column keeps the ACTIONABLE date (com/paga)
            "subtitle": "DPA anunciados · por data ex",
            "href": "/webui/carteira",
            # [v2.2.2.4-fix1] the user's asks: "DATA" renames to
            # "DATA PAG." and the cell reads the DATE ALONE (never
            # the "com dd/mm"/"paga dd/mm" prefix — the payment date
            # plainly, the com/ex fallback when only those exist)
            "cols": ["Ticker", "Tipo", "DPA", "Data ex", "Data pag."],
            "tabs": [],
            "empty": "Nenhum provento anunciado a caminho — os eventos "
                     "com data com (ou pagamento) futura aparecem aqui.",
            "tooltip": "Os próximos proventos ANUNCIADOS (DPA por ação, "
                       "ordenados pela DATA EX): a aba MINHA CARTEIRA "
                       "mostra só o que os tickers que você MANTÉM hoje "
                       "anunciaram; a aba TODOS mostra o mercado inteiro "
                       "(dividendo, JCP, rendimento… de qualquer ticker "
                       "com evento futuro gravado). O valor líquido da "
                       "SUA posição fica na 📅 Agenda da Carteira.",
        }
        # [v2.2.0.4] mistral S1 — the "today" of the 📅 Agenda reads
        # the Brasília clock (the same brazil_now seam the alert age
        # and the insider window use), not the host's UTC date — on a
        # UTC host the agenda rolled one BRT day early.
        try:
            from webui.ports import brazil_now as _brazil_now
            today = _brazil_now().date().isoformat()
        except Exception:
            today = date.today().isoformat()

        def _row(tk: str, ev: dict[str, Any]) -> dict[str, Any] | None:
            rate = ev.get("rate")
            if rate is None:
                return None
            ex = str(ev.get("ex_date") or "")
            # [v2.2.2.4] F1 — the ex_date alias IS the data-com (the
            # engine's own model: the entitlement anchor — B3
            # last_date_prior / the "com dd/mm" read / the future
            # window). The TRUE data-ex rides data_ex (B3: the
            # session-resolved next day · DDM: the agenda's own
            # ex_date · None when unresolved) — the Data ex column
            # and the ordering read THAT.
            dex = str(ev.get("data_ex") or "")[:10]
            pay = str(ev.get("pay_date") or "")
            # upcoming = entitlement (data com) or payment still to come
            if not ((ex and ex >= today) or (pay and pay >= today)):
                return None
            tkey = str(ev.get("type_key") or "")
            tlabel = HomeService._PROV_SHORT_TYPE.get(tkey, "OUTROS")
            dpa = (fmt_num(rate, decimals=4 if rate < 1 else 2))
            # [v2.2.2.4-fix1] the DUE CELL reads the DATE ALONE (the
            # user's ask: "the data doesnt need to have text paga,
            # just the date"): the payment date when the source ships
            # one, the com/ex date as the no-pay fallback — the
            # "com dd/mm" / "paga dd/mm" words are gone.
            # [v2.2.2.5] due_fb marks the FALLBACK cell (no payment
            # date — the com/ex under a "Data pag." header) so the
            # client can wear the muted + tooltip marker (deepseek's
            # ask — the date alone stays, the disclosure rides the
            # marker)
            due_fb = not pay
            due = (_fmt_date(pay) if pay
                   else _fmt_date(ex) if ex
                   else "anunciado")
            if not ex and not pay:
                due_fb = False
            sort_date = dex or ex or pay
            return {
                # [v2.1.10] the row reads TICKER + TIPO as SEPARATE
                # slots (the user's widgets.png: "split DIV and JCP from
                # company name column") — the 💰-per-row emoji LEFT and
                # the client renders the type as the SAME pastel badge
                # the company Proventos tab / the Mercado DVA family
                # wear (prov-badge-<tkey>, one vocabulary).
                # [v2.1.11] the VALUE carries the DPA chip payload (the
                # user's ask: "apply company color scheme and DPA to
                # company names and proventos") — the client paints the
                # R$ as the same salmon → blues chip the tables wear.
                "ticker": tk,
                "type_key": tkey,
                "type_label": tlabel,
                "value_br": f"R$ {dpa}",
                "dpa": HomeService._prov_dpa(rate),
                # [v2.2.2.3] U4 — the DATA EX column (the user's ask):
                # the ex-date always visible — the date the paper goes
                # ex — beside the actionable com/paga read.
                # [v2.2.2.4] F1 — the column reads the TRUE data-ex
                # (data_ex), never the com anchor the ex_date alias
                # carried: "—" when the calendar can't resolve it yet
                "ex_br": (_fmt_date(dex) if dex else "—"),
                "due_br": due,
                # [v2.2.2.5] the fallback marker (the muted + tooltip
                # read on the cell — a com/ex date under the "Data
                # pag." header)
                "due_fb": due_fb,
                "sort": (sort_date, tk, tkey),
            }

        # ── tab 1: MINHA CARTEIRA — the held tickers' own events ──
        # [v2.1.9] the SHARED OFFLINE walk: one service for both cards,
        # each ticker walked ONCE per 60s (the v2.1.7 pair walked one
        # fresh service per ticker per card — the 30s grid).
        # [v2.2.1.14] openai — the honest PARTIAL read: a ticker whose
        # events_for FAILED (a real read error — never a
        # never-synced-source FileNotFoundError, which is the honest
        # empty) rides a disclosure note, and the shared service/
        # held-tickers failures RAISE (the dispatcher's error card —
        # never "Nenhum provento" over a broken read).
        mine: list[dict[str, Any]] = []
        mine_failed: list[str] = []
        svc = _proventos_service()
        for tk in sorted(HomeService._held_tickers()):
            try:
                for ev in svc.events_for(tk, offline=True):
                    r = _row(tk, ev)
                    if r:
                        mine.append(r)
            except FileNotFoundError:
                continue        # the local source was never synced — the
                                # honest empty owns the message below
            except Exception:
                mine_failed.append(tk)
        mine.sort(key=lambda x: x["sort"])
        # ── tab 2: TODOS — every ticker's upcoming events (B3 + DDM) ──
        # [v2.2.1.14] openai — the PRIMARY B3 read owns the card's
        # honesty: a never-synced source (FileNotFoundError) still
        # answers the honest empty with its sync hint, but a FAILED
        # read over an existing DB RAISES into the dispatcher's error
        # card — never the old `all_rows = []` swallow that painted
        # "Nenhum provento futuro gravado" over a broken read. The
        # DDM twin (a secondary source) discloses its own failure as
        # a partial note instead.
        all_rows: list[dict[str, Any]] = []
        ddm_failed = False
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
                    # [v2.1.5] the two INDEPENDENT future conditions
                    # (a dividend already earned but not yet paid never
                    # reached the TODOS tab under the old COALESCE).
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
                # [v2.2.2.4] F1 — the agenda's B3 rows resolve their
                # TRUE data-ex through the engine's ONE resolver (the
                # canonical model's own _resolve_data_ex — root-keyed
                # and cached; the honest "" when the calendar can't
                # see past the com yet → the column reads "—")
                dex = (_resolve_data_ex(ex) or "")
                pay = str(keep.get("payment_date") or "")
                if rate is None or not tk:
                    continue
                if not ((ex and ex >= today) or (pay and pay >= today)):
                    continue
                b3_seen.add((tk, tkey, ex, rate))
                all_rows.append({
                    "ticker": tk, "type_key": tkey, "rate": rate,
                    # [v2.2.2.4] F1 — "dex" carries the TRUE data-ex;
                    # "ex" stays the com anchor (the due read + the
                    # dedupe's own convention)
                    "ex": ex, "dex": dex, "pay": pay})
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
                    # [v2.2.2.4] F2 — NO record_date substitute for the
                    # ex-date: the agenda's record_date IS the data-com
                    # (the com anchor — the "com dd/mm" read + the
                    # future window), ex_date is the TRUE data-ex on
                    # its own ("" when the agenda ships none — never
                    # its com wearing the ex costume)
                    com = str(r.get("record_date") or "")[:10]
                    ex = str(r.get("ex_date") or "")[:10]
                    pay = str(r.get("payment_date") or "")[:10]
                    if not tk or rate is None:
                        continue
                    if not ((com and com >= today)
                            or (ex and ex >= today)
                            or (pay and pay >= today)):
                        continue
                    # dedupe against the B3 rows — [v2.1.11] openai 5.5:
                    # the SAME rule the shared Proventos event service
                    # applies (5-day window AND the per-share rates within
                    # 2%, the 0.0005 floor): the old inline test matched
                    # only ticker+type+date, so two DISTINCT same-type
                    # declarations close together collapsed into one.
                    # [v2.2.2.4] F2 — the window rides the COM anchors
                    # on BOTH sides (the B3's last_date_prior vs the
                    # agenda's record_date — the same semantic), not
                    # the DDM's data-ex
                    dup = any(
                        tk == s[0] and tkey == s[1] and s[2] and com
                        and abs((date.fromisoformat(s[2])
                                 - date.fromisoformat(com)).days) <= 5
                        and (s[3] is None
                             or abs(float(s[3]) - rate)
                             <= max(0.0005, abs(float(s[3])) * 0.02))
                        for s in b3_seen)
                    if dup:
                        continue
                    all_rows.append({
                        "ticker": tk, "type_key": tkey, "rate": rate,
                        # [v2.2.2.4] F2 — "ex" carries the COM anchor
                        # (record_date — the due read + the dedupe's own
                        # convention), "dex" the TRUE data-ex
                        "ex": com, "dex": ex, "pay": pay})
            except FileNotFoundError:
                pass            # the optional DDM twin was never synced —
                                # a normal absent source, not a failure
            except Exception:
                # [v2.2.1.14] openai — a FAILED DDM read (the DB exists
                # but the read broke) discloses itself: the card keeps
                # its B3 rows but the tab carries the partial note.
                ddm_failed = True
            all_rows = sorted(all_rows,
                              key=lambda r: (
                                  # [v2.2.2.3] U4 + [v2.2.2.4] F1 — the
                                  # TRUE data-ex owns the order (the com
                                  # anchor as the unresolved fallback,
                                  # pay only as the no-ex one — the
                                  # mine tab's own rule)
                                  (r.get("dex") or r["ex"]
                                   or r["pay"] or ""),
                                  r["ticker"]))
        except FileNotFoundError:
            all_rows = []   # the B3 source was never synced — the honest
                            # empty below owns its sync hint
        except Exception:
            # [v2.2.1.14] openai — a FAILED primary read raises into the
            # dispatcher's per-card net (the honest "Este card falhou ao
            # carregar" card): never "Nenhum provento futuro gravado"
            # over a broken read again.
            raise
        for tab_key, label, rows in (("mine", "Minha carteira", mine),
                                     ("all", "Todos", [])):
            if tab_key == "all":
                rows = [{
                    "ticker": r["ticker"],
                    "type_key": r["type_key"],
                    "type_label": HomeService._PROV_SHORT_TYPE.get(
                        r["type_key"], "OUTROS"),
                    "value_br": "R$ " + fmt_num(
                        r["rate"], decimals=4 if r["rate"] < 1 else 2),
                    "dpa": HomeService._prov_dpa(r["rate"]),
                    # [v2.2.2.3] U4 + [v2.2.2.4] F1 — the DATA EX column
                    # reads the TRUE data-ex (dex — B3 session-resolved ·
                    # the DDM's own ex_date · "—" when the source ships
                    # none), never the com anchor the old ex field carried
                    "ex_br": (_fmt_date(r["dex"]) if r.get("dex") else "—"),
                    # [v2.2.2.4-fix1] the DATE-ALONE due (the user's
                    # ask: the payment date plainly — the com/ex fallback
                    # when only those exist; the "com/paga" words gone)
                    # [v2.2.2.5] due_fb marks the com/ex fallback (the
                    # muted + tooltip marker the client wears)
                    "due_br": (_fmt_date(r["pay"])
                                if r["pay"]
                                else (_fmt_date(r["ex"])
                                      if r["ex"] else "anunciado")),
                    "due_fb": (not r["pay"]) if r["ex"] else False,
                } for r in all_rows]
            # [v2.1.6] THE FULL LIST (the card's own scroll area owns
            # the height; the count rides the tab for the badge).
            tab: dict[str, Any] = {"key": tab_key, "label": label,
                                   "items": rows}
            if not rows:
                tab["empty"] = (
                    "Nenhum provento anunciado para os tickers que você "
                    "MANTÉM — a aba TODOS mostra o mercado inteiro."
                    if tab_key == "mine" else
                    "Nenhum provento futuro gravado — sincronize a fonte "
                    "dividendos (B3) na página Sincronização.")
            # [v2.2.1.14] openai — THE HONEST PARTIAL DISCLOSURE: a tab
            # that read PARTIALLY (per-ticker failures on mine, a failed
            # DDM read on all) says so — under the rows when they exist,
            # appended to the empty's why when they don't. A partial read
            # never wears the clean-empty costume.
            bits: list[str] = []
            if tab_key == "mine" and mine_failed:
                bits.append("leitura falhou para "
                            + ", ".join(sorted(mine_failed))
                            + " — aba parcial")
            if tab_key == "all" and ddm_failed:
                bits.append("agenda DDM indisponível agora — leitura "
                            "parcial (só B3)")
            if bits:
                if rows:
                    tab["extra_br"] = "; ".join(bits)
                else:
                    tab["empty"] = (tab.get("empty") or "—") \
                        + " — " + "; ".join(bits)
            card["tabs"].append(tab)
        return card

    @staticmethod
    def _prov_last_card() -> dict[str, Any]:
        """💰 Últimos proventos — RESTORED [v2.1.9] (offline + shared;
        see _prov_alert_card). The recent-credits twin: the 30-day
        payment window, the DATA-EX read — the newest data-ex first
        (the [v2.2.2.4-fix1] user's ask: "sorting by data ex isnt
        working properly, i want newest first" — the old sort rode
        the CREDIT date, so the Data ex column and the order disagreed),
        the same two tabs (MINHA CARTEIRA / TODOS — B3 + DDM straight
        from SQLite).
        """
        card: dict[str, Any] = {
            "key": "prov_last", "title": "💰 Últimos proventos",
            "subtitle": "Pagos nos últimos 30 dias · por data ex · "
                        "mais recentes primeiro",
            "href": "/webui/carteira",
            # [v2.2.2.3] U5 — the DATA EX column (the user's ask: the
            # recent credits read WHEN the paper went ex alongside the
            # payment date)
            # [v2.2.2.4-fix1] the user's asks: "DATA" → "DATA PAG."
            # with the DATE ALONE (no "pago dd/mm" prefix), and the
            # ORDER rides the data ex, newest first
            "cols": ["Ticker", "Tipo", "DPA", "Data ex", "Data pag."],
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
        # [v2.2.0.4] mistral S1 — the ✅ Pagamentos window's own clock
        # reads Brasília too (the brazil_now seam), not the host UTC
        # date — the 90-day window and the "já caiu" boundary rolled
        # one BRT day early on a UTC host.
        try:
            from webui.ports import brazil_now as _brazil_now
            today = _brazil_now().date()
        except Exception:
            today = date.today()
        window_start = (today - timedelta(
            days=HomeService._PROV_LAST_WINDOW_DAYS)).isoformat()

        def _row(tk: str, ev: dict[str, Any]) -> dict[str, Any] | None:
            rate = ev.get("rate")
            if rate is None:
                return None
            ex = str(ev.get("ex_date") or "")[:10]
            # [v2.2.2.4] F1 — the com anchor (the ex_date alias) keeps
            # the credit fallback + the "com dd/mm" due read; the TRUE
            # data-ex (data_ex) owns the Data ex column
            dex = str(ev.get("data_ex") or "")[:10]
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
                "ticker": tk,
                "type_key": tkey,
                "type_label": tlabel,
                "value_br": "R$ " + fmt_num(
                    rate, decimals=4 if rate < 1 else 2),
                # [v2.1.11] the DPA chip payload (the same scheme every
                # Proventos table wears) — see _prov_dpa.
                "dpa": HomeService._prov_dpa(rate),
                # [v2.2.2.3] U5 + [v2.2.2.4] F1 — the DATA EX column
                # reads the TRUE data-ex (data_ex), never the com
                # anchor the ex_date alias carried: "—" when the
                # source carries none / it can't resolve
                "ex_br": (_fmt_date(dex) if dex else "—"),
                # [v2.2.2.4-fix1] the DATE-ALONE due (the user's ask:
                # the payment date plainly, the com/ex fallback — the
                # "pago dd/mm"/"com dd/mm" words are gone)
                # [v2.2.2.5] due_fb marks the com/ex fallback (the
                # muted + tooltip marker the client wears)
                "due_br": (_fmt_date(pay) if pay
                           else _fmt_date(ex) if ex else "—"),
                "due_fb": (not pay) if ex else False,
                # [v2.2.2.4-fix1] THE SORT RIDES THE DATA EX (the
                # user's ask: "sorting by data ex … newest first"):
                # _date_desc_key(dex) descends the ex; the credit
                # (pay or com) is the fallback when the row carries
                # no resolvable ex
                "sort": (_date_desc_key(dex or credit), tk, tkey),
            }

        # ── tab 1: MINHA CARTEIRA — the held tickers' recent credits ──
        # [v2.2.1.14] openai — the same honest PARTIAL read the upcoming
        # card owns: per-ticker failures disclose, a failed shared
        # service/held read raises (never "Nenhum provento pago" over a
        # broken read); a never-synced source stays the honest empty.
        mine: list[dict[str, Any]] = []
        mine_failed: list[str] = []
        svc = _proventos_service()
        for tk in sorted(HomeService._held_tickers()):
            try:
                for ev in svc.events_for(tk, offline=True):
                    r = _row(tk, ev)
                    if r:
                        mine.append(r)
            except FileNotFoundError:
                continue        # the local source was never synced
            except Exception:
                mine_failed.append(tk)
        mine.sort(key=lambda x: x["sort"])

        # ── tab 2: TODOS — the market's recent credits (B3 + DDM) ──
        # [v2.2.1.14] openai — the primary-read contract the upcoming
        # card owns: FileNotFoundError is the never-synced honest
        # empty, any OTHER failure raises into the dispatcher's error
        # card, and the DDM twin discloses its own failure as a note.
        all_rows: list[dict[str, Any]] = []
        ddm_failed = False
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
                # [v2.2.2.4] F1 — the true data-ex through the engine's
                # ONE resolver (the canonical model's own)
                dex = (_resolve_data_ex(ex) or "")
                if not tk or not pay:
                    continue
                b3_seen.add((tk, tkey, pay))
                all_rows.append({
                    "ticker": tk, "type_key": tkey, "rate": rate,
                    "ex": ex, "dex": dex, "pay": pay})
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
                    # [v2.2.2.4] F2 — NO record_date substitute: the com
                    # anchor (record_date) and the TRUE data-ex
                    # (ex_date) are SEPARATE; "ex" carries the com for
                    # the honest fallbacks, "dex" the data-ex ("—" on
                    # the column when the agenda ships none)
                    com = str(r.get("record_date") or "")[:10]
                    ex = str(r.get("ex_date") or "")[:10]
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
                        "ex": com, "dex": ex, "pay": pay})
            except FileNotFoundError:
                pass            # the optional DDM twin was never synced
            except Exception:
                ddm_failed = True
        except FileNotFoundError:
            all_rows = []   # the B3 source was never synced — the honest
                            # empty below owns its sync hint
        except Exception:
            # [v2.2.1.14] openai — a FAILED primary read raises into the
            # dispatcher's per-card net (the honest "Este card falhou ao
            # carregar" card): never "Nenhum provento pago" over a
            # broken read again.
            raise
        tab_all: list[dict[str, Any]] = []
        # [v2.2.2.4-fix1] the TODOS tab rides the SAME data-ex-desc
        # order the MINHA CARTEIRA tab does (the user's ask: newest
        # data-ex first — the credit date is the no-ex fallback)
        for r in sorted(all_rows,
                        key=lambda r: (_date_desc_key(r.get("dex")
                                                      or r["pay"]),
                                       r["ticker"])):
            tab_all.append({
                "ticker": r["ticker"],
                "type_key": r["type_key"],
                "type_label": HomeService._PROV_SHORT_TYPE.get(
                    r["type_key"], "OUTROS"),
                "value_br": "R$ " + fmt_num(
                    r["rate"], decimals=4 if r["rate"] < 1 else 2),
                "dpa": HomeService._prov_dpa(r["rate"]),
                # [v2.2.2.3] U5 + [v2.2.2.4] F1 — the DATA EX column
                # reads the TRUE data-ex (dex), "—" when the source
                # ships none (never the com anchor)
                "ex_br": (_fmt_date(r["dex"]) if r.get("dex") else "—"),
                # [v2.2.2.4-fix1] the DATE-ALONE pay cell (no "pago "
                # prefix — the user's ask)
                "due_br": _fmt_date(r["pay"]),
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
            # [v2.2.1.14] openai — the honest PARTIAL disclosure (the
            # upcoming card's own contract — see _prov_alert_card).
            bits: list[str] = []
            if tab_key == "mine" and mine_failed:
                bits.append("leitura falhou para "
                            + ", ".join(sorted(mine_failed))
                            + " — aba parcial")
            if tab_key == "all" and ddm_failed:
                bits.append("agenda DDM indisponível agora — leitura "
                            "parcial (só B3)")
            if bits:
                if rows:
                    tab["extra_br"] = "; ".join(bits)
                else:
                    tab["empty"] = (tab.get("empty") or "—") \
                        + " — " + "; ".join(bits)
            card["tabs"].append(tab)
        return card

    # ── [v2.1.10] THE ROUND'S FOUR NEW CARDS ─────────────────────────────

    @staticmethod
    def _price_alert_card() -> dict[str, Any]:
        """⚠️ Alertas de preço — [v2.2.1.9] THE TRIGGERED-ONLY READ (the
        user's ask: "just display alerta that passed the set alert, not
        whats not triggered it yet"): the card lists ONLY the alerts
        whose live quote crossed the threshold — the waiting ones
        (⏳ aguardando) and the no-quote ones (📡 sem cotação) stay
        with the ⚠️ Alertas de preço manager (the ⚙️ painel da
        Carteira), where they're created and managed. An empty card is
        the GOOD state (nothing crossed). Each fired row still reads
        its live quote + the condition it crossed."""
        card: dict[str, Any] = {
            "key": "watch", "title": "⚠️ Alertas de preço",
            "subtitle": "Somente os disparados · estado ao vivo",
            "href": "/webui/carteira",
            "empty": "Nenhum alerta disparado — os limites definidos "
                     "ainda não foram cruzados (gerencie-os no ⚠️ "
                     "Alertas de preço do painel ⚙️ da Carteira).",
            "tooltip": "SOMENTE os alertas de preço que CRUZARAM o "
                       "limite definido (⚠️ disparado — a cotação "
                       "cruzou o limite). Os que ainda aguardam ficam "
                       "no gerenciador: ⚠️ Alertas de preço no painel "
                       "⚙️ da Carteira.",
            "items": [],
            # [v2.2.1.9] the COMPACT two-line row (the user's ask: the
            # widget "should with 1 entrie fit a 2 column, 2 line with
            # readable info" — no side/bottom scrollbars on a lone row;
            # the CSS compact family rides it).
            "compact": True,
        }
        # [v2.2.1.10] deepseek 6 / openai 3 — THE HONEST EMPTY STATE:
        # the triggered-only card used to collapse THREE materially
        # different conditions into one "nothing fired" line (nothing
        # configured · verified-and-not-crossed · UNVERIFIABLE — the
        # quotes source down for a day made a genuinely crossed limit
        # invisible and read as "all clear"). The card still lists ONLY
        # the crossed limits, but its empty state now names WHICH
        # honest state it is (and the quote-refresh failure is NEVER an
        # all-clear).
        try:
            from webui.services.portfolio import portfolio_service
            svc = portfolio_service()
            snap = svc._snapshot()
            alerts = [a for a in (snap.get("alerts") or [])
                      if a.get("ticker") and a.get("price") is not None]
            if not alerts:
                card["empty"] = ("Nenhum alerta de preço definido — crie "
                                 "os seus limites no ⚠️ Alertas de preço "
                                 "do painel ⚙️ da Carteira.")
                return card
            tickers = {str(a.get("ticker") or "").upper() for a in alerts}
            try:
                svc._refresh_quotes(tickers)
            except Exception:
                # the refresh itself failed — the quotes source is
                # unavailable, and NO alert could be verified: never
                # report an all-clear on unverifiable data
                card["empty"] = ("Cotações indisponíveis agora — não foi "
                                 "possível verificar nenhum dos "
                                 f"{len(alerts)} alerta(s) (a fonte de "
                                 "cotações pode estar fora do ar; "
                                 "gerencie-os no painel ⚙️ da Carteira).")
                return card
            items: list[dict[str, Any]] = []
            no_quote = 0
            for a in alerts:
                tk = str(a.get("ticker") or "").upper()
                above = a.get("op") == "above"
                op_txt = "acima" if above else "abaixo"
                thr = float(a.get("price"))
                cond = f"{op_txt} de R$ {fmt_num(thr)}"
                q = svc._quote(tk)
                price = (q.get("close") if q else None)
                if price is None:
                    # [v2.2.1.9] sem cotação never fired — the honest
                    # degrade stays with the manager (the card lists
                    # ONLY the crossed limits). [v2.2.1.10] the count
                    # rides the empty state (a no-quote alert is
                    # UNVERIFIED, not "not fired").
                    no_quote += 1
                    continue
                hit = (price >= thr if above else price <= thr)
                if not hit:
                    # [v2.2.1.9] waiting rows left the card too — only
                    # the TRIGGERED ones ride the widget now.
                    continue
                items.append({
                    "flag": "⚠️", "code": tk,
                    "value_br": "R$ " + fmt_num(price),
                    "due_br": f"{cond} · disparado",
                    # [v2.2.2.4] U4 — the fired row clicks into the
                    # TICKER'S OWN company page (the interaction the
                    # alert asks for: PETR4 crossed → see PETR4), not
                    # the carteira fallback the row inherited from the
                    # card head
                    "href": f"/webui/company/{tk}",
                    # [v2.2.2.4-fix1] the alert's own ID rides the row
                    # — the widget's 🚫 button deletes THIS alert via
                    # DELETE /api/webui/portfolio/alerts/{id} (the
                    # user's ask: "add icon to delete entries from the
                    # widget")
                    "aid": str(a.get("id") or ""),
                    "sort": (0, tk),
                })
            # the fired rows, ticker A-Z (one band now — everything on
            # the card already fired).
            items.sort(key=lambda x: x["sort"])
            card["items"] = items
            if not items:
                if no_quote == len(alerts):
                    # EVERY configured alert lacks a quote — nothing
                    # was verifiable; "nothing fired" would overstate
                    card["empty"] = (
                        "Nenhum alerta disparado — os "
                        f"{no_quote} alerta(s) estão sem cotação para "
                        "verificar agora (a fonte de cotações pode "
                        "estar indisponível).")
                elif no_quote:
                    card["empty"] = (
                        "Nenhum alerta disparado — os limites verificados "
                        "não foram cruzados; " + str(no_quote) +
                        " alerta(s) sem cotação ficaram sem verificação "
                        "(gerencie-os no painel ⚙️ da Carteira).")
        except Exception:
            # [v2.2.1.10] the outer failure is NEVER an all-clear
            # either — the honest read says the card itself failed.
            card["items"] = []
            card["empty"] = ("Não foi possível ler os alertas agora — "
                             "a fonte pode estar indisponível "
                             "(gerencie-os no painel ⚙️ da Carteira).")
        return card

    # ── [v2.1.13] THE ROUND'S THREE NEW CARDS ─────────────────────────────
    #    minimax F1's other half (the 30-day cash calendar over the 💰
    #    Caixa's own projection walk + the DARFs), mistral's v2.1.10
    #    leftover (the MARKET-threshold alerts — a family SEPARATE from
    #    the ⚠️ Alertas de preço: market conditions, not your own
    #    per-ticker limits) and the openai+mistral+deepseek insider
    #    cluster-buy (the VLMO DB read for held tickers — REGISTROS DE
    #    COMPRA, the honest label: the VLMO table carries no stable
    #    person identifier).

    # [v2.2.1.12] 📊 RENDA PROJETADA 12M LEFT THE GRID (the user's
    # ask: "remove widget Renda projetada 12m") — the card, its builder
    # and its seed entry retired this round; a SAVED layout still naming
    # alert:proj12 drops at resolve (the ⚙️ box prunes the stale id) and
    # the 📅 Agenda keeps its own 📊 Projeção 12m tab (the walk lives
    # there — webui.services.portfolio_provents.projection_12m).

    @staticmethod
    def _cash_agenda_card() -> dict[str, Any]:
        """📅 Caixa — próximos 30 dias (minimax F1's other half): every
        dated cash event of the next 30 days in ONE order — recurrence
        occurrences (aportes/compras/vendas agendadas), dividend pay
        dates and the OPEN DARF months — each row carrying the
        PROJECTED BALANCE after it lands (the 💰 Caixa's own projection
        walk, 30-day window; the DARF replay rides a 5-min TTL cache —
        the v2.1.8 grid-stall lesson)."""
        card: dict[str, Any] = {
            "key": "cash", "title": "📅 Caixa — próximos 30 dias",
            "subtitle": "O que entra e o que sai, em ordem",
            "href": "/webui/carteira",
            "empty": "Nada datado nos próximos 30 dias — sem "
                     "proventos com pagamento anunciado, recorrências "
                     "ou DARFs na janela.",
            "tooltip": "A agenda de CAIXA dos próximos 30 dias: as "
                       "ocorrências das recorrências (aportes, "
                       "retiradas, compras e vendas agendadas), os "
                       "proventos com data de pagamento anunciada e os "
                       "DARFs em aberto — cada linha mostra o saldo "
                       "PROJETADO depois do evento (a mesma conta da "
                       "Projeção da aba 💰 Caixa). O mínimo negativo é "
                       "o estouro ANTES de acontecer.",
            "items": [],
        }
        from webui.services.portfolio_perf import cash_projection
        rep = cash_projection("all", days=30, include_darfs=True)
        if not rep.get("ok"):
            if rep.get("empty"):
                card["empty"] = {
                    "no_users": "Sem usuários na carteira — crie a "
                                "estrutura em 💼 Carteira.",
                    "no_accounts": "Sem contas na carteira — adicione "
                                   "uma conta em 💼 Carteira.",
                    "no_txs": "Sem transações — a agenda nasce com a "
                              "primeira carteira.",
                }.get(str(rep.get("empty")), card["empty"])
            return card
        items: list[dict[str, Any]] = []
        # [v2.1.13.1] openai P1 — the card read ``rep["rows"]`` but
        # cash_projection returns the events under ``"events"`` (the
        # v2.1.13 test mocked the WRONG contract and masked the
        # empty card). Both keys accepted so a future rename can't
        # blank the card again.
        for r in (rep.get("events") or rep.get("rows") or []):
            signed = float(r.get("signed") or 0.0)
            items.append({
                "flag": ("💰" if signed >= 0 else "💸"),
                "code": str(r.get("label") or "Evento"),
                "value_br": str(r.get("signed_br") or "—"),
                "due_br": _fmt_date(str(r.get("date") or "")),
                "bal_br": str(r.get("balance_br") or "—"),
                "signed": True,
                "sort": (str(r.get("date") or ""), str(r.get("label") or "")),
            })
        card["items"] = items
        min_bal = rep.get("kpis") or []
        min_row = next((k for k in min_bal
                        if "Mínimo" in str(k.get("label") or "")), None)
        if items:
            sub = " · ".join(
                k.get("value") or "" for k in min_bal
                if str(k.get("label") or "").startswith("Saldo"))
            if min_row is not None:
                sub += " · mínimo " + str(min_row.get("value") or "")
            if sub:
                card["subtitle"] = sub
        if not items:
            card["empty"] = ("Nada datado nos próximos 30 dias — "
                             "proventos anunciados, recorrências e "
                             "DARFs aparecem aqui.")
        # [v2.1.14] openai P2 — THE SWALLOW IS GONE: a projection
        # failure used to land here as items=[] ("Nada datado"), the
        # empty state a VALID read wears — an exception is an ERROR,
        # and _alert_cards' own degradation renders the honest
        # "Este card falhou ao carregar" row instead. A card failure
        # must never be rendered as a legitimate empty state.
        return card

    # the market-threshold rules' metric whitelist — the rule form's own
    # options + the evaluator's dispatch (a rule with an unknown metric
    # degrades honestly, never errors the card).
    _MARKET_METRICS: list[tuple[str, str, str]] = [
        ("ipca_12m", "IPCA acumulado 12m (%)", "sgs"),
        ("igpm_12m", "IGP-M acumulado 12m (%)", "sgs"),
        ("selic_aa", "Selic (a.a. %)", "sgs"),
        ("meta_selic", "Meta Selic (%)", "sgs"),
        ("cdi_aa", "CDI (a.a. %)", "sgs"),
        ("usd_brl", "USD/BRL (R$)", "sgs"),
        ("eur_brl", "EUR/BRL (R$)", "sgs"),
    ]

    @staticmethod
    def _market_metric_value(metric: str) -> tuple[float | None,
                                                   float | None,
                                                   str, str]:
        """(last, previous, unit, as_of) for a whitelist metric —
        None→None when the source is down (the rule degrades to "sem
        dados", never to a false fire). The SGS reads ride the macro
        service's own helpers (the rolling 12m acumulado for the
        inflation indexes, the compounded annualization for the daily
        rates); the quote:* metrics read the cotahist snapshot (close +
        prev close — the day's own move).

        [v2.1.13.1] TWO review fixes ride this read:
        · mistral's 🔴/openai's P1 — the ROLL BUG: ``_rolling_12m``
          returns DICTS ({"ref_date", "value", "acum_12m"}), and the old
          ``float(roll[-1])`` raised TypeError inside the broad
          except → ``(None, None, "")`` → every ipca_12m/igpm_12m rule
          was "sem dados hoje" FOREVER with perfectly healthy SGS data
          (proven by execution: 6.17 vs None). The read now extracts
          ``acum_12m`` exactly like macro.py's own overview.
        · openai's P2 — the as_of disclosure: the metric carries its
          LAST OBSERVATION's ref-date so the card can show how fresh
          the number is (a monthly IPCA read is a month-old by
          definition; a stale sync must not read like today's)."""
        try:
            if metric.startswith("quote:"):
                tk = metric[6:].strip().upper()
                snap = _market_snapshot()
                if not snap or snap.get("status") != "ok":
                    return None, None, "R$", ""
                row = next((r for r in snap.get("symbols", [])
                            if r.get("ticker") == tk), None)
                if not row:
                    return None, None, "R$", ""
                last = row.get("close")
                prev = row.get("prev_close")
                return (float(last) if isinstance(last, (int, float))
                        else None,
                        float(prev) if isinstance(prev, (int, float))
                        else None, "R$",
                        str(snap.get("session_date") or ""))
            from webui.services.macro import (
                CDI_DAILY, EUR_BRL, IGPM_MENSAL, IPCA_MENSAL,
                META_COPOM, SELIC_DAILY, USD_BRL,
                _annualize, _observations, _rolling_12m,
            )
            code_map = {
                "ipca_12m": (IPCA_MENSAL, "roll"),
                "igpm_12m": (IGPM_MENSAL, "roll"),
                "selic_aa": (SELIC_DAILY, "annualize"),
                "meta_selic": (META_COPOM, "step"),
                "cdi_aa": (CDI_DAILY, "annualize"),
                "usd_brl": (USD_BRL, "last"),
                "eur_brl": (EUR_BRL, "last"),
            }
            entry = code_map.get(metric)
            if not entry:
                return None, None, "", ""
            code, mode = entry
            unit = "R$" if mode == "last" else "%"
            if mode == "roll":
                obs = _observations(code, rows=400)
                # the ROLL BUG fix — dicts in, acum_12m out (the old
                # ``float(dict)`` raised and every roll rule died as
                # "sem dados"; rows with a None acum_12m drop).
                roll = [r for r in _rolling_12m(obs)
                        if r.get("acum_12m") is not None]
                if not roll:
                    return None, None, unit, ""
                return (float(roll[-1]["acum_12m"]),
                        (float(roll[-2]["acum_12m"])
                         if len(roll) >= 2 else None),
                        unit, str(roll[-1].get("ref_date") or ""))
            obs = _observations(code, rows=30)
            dated = [(float(o.get("value")), str(o.get("ref_date") or ""))
                     for o in obs if o.get("value") is not None]
            if not dated:
                return None, None, unit, ""
            vals = [v for v, _d in dated]
            as_of = dated[-1][1]
            if mode == "annualize":
                last = _annualize(vals[-1])
                prev = _annualize(vals[-2]) if len(vals) >= 2 else None
            else:                              # "step" / "last"
                last = vals[-1]
                prev = vals[-2] if len(vals) >= 2 else None
            return (last, prev, unit, as_of)
        except Exception:
            return None, None, "", ""

    @staticmethod
    def _market_alert_card() -> dict[str, Any]:
        """🌐 Alertas de mercado (mistral's v2.1.10 review — the mislabeled
        leftover, now its own family): THRESHOLD RULES over the macro
        series and the live quotes chain ("IPCA 12m > 5%", "Selic mudou",
        "BOVA11 caiu > 3%") — market CONDITIONS, a SEPARATE card family
        from the ⚠️ Alertas de preço (those alarm on YOUR OWN limits per
        ticker). [v2.2.1.8] the rules now live in the ⚙️ painel's own
        🌐 Alertas de mercado tab (they left 🛠️ Global — the user's ask:
        "make Alertas de mercado (regras) its own main tab on ⚙️
        Configurações right side bar")."""
        card: dict[str, Any] = {
            "key": "market", "title": "🌐 Alertas de mercado",
            "subtitle": "Condições de mercado, não a sua carteira",
            "href": "/webui",
            "empty": "Nenhuma regra definida — crie regras no 🌐 Alertas "
                     "de mercado do painel ⚙️ (ex.: IPCA 12m acima de 5, "
                     "Selic mudou, BOVA11 caiu mais de 3%).",
            "tooltip": "Regras de MERCADO sobre as séries do SGS e as "
                       "cotações (ex.: IPCA 12m acima de 5, Meta Selic "
                       "mudou, BOVA11 caiu mais de 3%) — uma família "
                       "SEPARADA dos ⚠️ Alertas de preço (que lêem os "
                       "seus limites por ticker). Gerencie as regras no 🌐 "
                       "Alertas de mercado do painel ⚙️.",
            "items": [],
            # [v2.2.1.9] the COMPACT two-line row (the widget's own
            # ask — 1 entry fits a 2-column 2-line card, no scrollbar).
            "compact": True,
        }
        try:
            from webui.services.settings import settings_service
            rules = settings_service().get("painel.market_alerts") or []
            if not rules:
                return card
            items: list[dict[str, Any]] = []
            ops = {
                ">": lambda a, b: a > b,
                ">=": lambda a, b: a >= b,
                "<": lambda a, b: a < b,
                "<=": lambda a, b: a <= b,
            }
            for r in rules:
                metric = str(r.get("metric") or "")
                op = str(r.get("op") or "")
                thr = r.get("value")
                last, prev, unit, as_of = \
                    HomeService._market_metric_value(metric)
                name = next((t for m, t, _k
                             in HomeService._MARKET_METRICS
                             if m == metric), metric)
                if metric.startswith("quote:"):
                    name = metric[6:].upper()
                # the row label: the user's own label, else the friendly
                # metric name (never the raw key)
                label = str(r.get("label") or "") or name
                # [v2.1.13.1] openai P2 — the STALE-VALUE DISCLOSURE: the
                # row carries the observation's own ref-date ("ref
                # 25/11"), so a monthly IPCA or a stale sync never reads
                # like today's market read.
                ref = (" · ref " + _fmt_date(as_of)
                       if len(as_of) >= 10 else "")
                fired, why = False, ""
                if last is None:
                    # the honest degrade — a rule without data never
                    # fires and never reads "ok"
                    items.append({
                        "flag": "🛰️", "code": label,
                        "value_br": "—",
                        "due_br": "sem dados hoje",
                        # [v2.2.2.4-fix1] the RAW RULE rides every row
                        # (the 🚫 delete button filters the rule out of
                        # painel.market_alerts by identity — the user's
                        # ask: "add icon to delete entries from the
                        # widget")
                        "rule": {"metric": metric, "op": op,
                                  "value": thr,
                                  "label": str(r.get("label") or "")},
                        "sort": (2, label),
                    })
                    continue
                if op in ops and isinstance(thr, (int, float)):
                    fired = ops[op](last, float(thr))
                    why = (f"{name} {fmt_num(last)} "
                           f"{'>' if op == '>' else op} "
                           f"{fmt_num(float(thr))}{ref}")
                elif op == "changed" and prev is not None:
                    fired = abs(last - prev) > 1e-12
                    why = (f"{name} mudou: "
                           f"{fmt_num(prev)} → {fmt_num(last)}{ref}")
                elif op in ("rose", "fell") and prev:
                    try:
                        var = (last / prev - 1.0) * 100.0
                    except ZeroDivisionError:
                        var = 0.0
                    if op == "rose":
                        thr_n = float(thr) if isinstance(
                            thr, (int, float)) else 0.0
                        fired = var >= thr_n
                        why = (f"{name} +{fmt_num(var)}% "
                               f"(≥ {fmt_num(thr_n)}%)")
                    else:
                        thr_n = -(float(thr) if isinstance(
                            thr, (int, float)) else 0.0)
                        fired = var <= thr_n
                        why = (f"{name} {fmt_num(var)}% "
                               f"(≤ {fmt_num(thr_n)}%)")
                if not fired:
                    continue
                # [v2.2.0.2] openai's v2.1.13 P2, the FULL VERSION —
                # THE STALE-SOURCE MARKING: a fired rule whose SOURCE
                # is old (the metric's own ref-date) carries its own ⚠️
                # state instead of a clean fire. A quote reads daily
                # (stale after 5 calendar days); the macro series read
                # monthly (stale after 45) — a fired rule from a
                # month-old sync never reads like today's market read.
                # [v2.2.0.3] openai F4 — TWO hardening rules: (a) a
                # missing/malformed as_of is an UNKNOWN-freshness
                # state (the v2.2.0.2 default stale_days = 0 read
                # "fresco" for a source with no date at all); (b) the
                # age reads the Brasília clock (the same brazil_now
                # the insider window uses), not the host's UTC date —
                # on a UTC host the date rolls ahead of BRT and marks
                # a source stale one calendar day early.
                stale_days: int | None = None
                try:
                    if len(as_of) >= 10:
                        from webui.ports import brazil_now as _brazil_now
                        _bnow = _brazil_now().date()
                        _d = date.fromisoformat(as_of[:10])
                        stale_days = (_bnow - _d).days
                except ValueError:
                    stale_days = None
                stale_after = 5 if metric.startswith("quote:") else 45
                _alert_val = _alert_val_br
                if stale_days is None:
                    items.append({
                        "flag": "⚠️", "code": label,
                        "value_br": _alert_val(last, unit),
                        "due_br": why + " — fonte SEM data de referência "
                            "(idade desconhecida); sincronize antes de "
                            "confiar no disparo.",
                        "rule": {"metric": metric, "op": op,
                                  "value": thr,
                                  "label": str(r.get("label") or "")},
                        "sort": (1, label),
                    })
                    continue
                if stale_days > stale_after:
                    items.append({
                        "flag": "⚠️", "code": label,
                        "value_br": _alert_val(last, unit),
                        "due_br": why + " — FONTE desatualizada há "
                            + str(stale_days) + " dias (ref "
                            + _fmt_date(as_of) + "); sincronize antes de "
                            "confiar no disparo.",
                        "rule": {"metric": metric, "op": op,
                                  "value": thr,
                                  "label": str(r.get("label") or "")},
                        "sort": (1, label),
                    })
                    continue
                items.append({
                    "flag": "🌐", "code": label,
                    "value_br": _alert_val(last, unit),
                    "due_br": why,
                    "rule": {"metric": metric, "op": op,
                              "value": thr,
                              "label": str(r.get("label") or "")},
                    "sort": (0, label),
                })
            items.sort(key=lambda x: x["sort"])
            del items[12:]
            card["items"] = items
            if not items:
                card["empty"] = ("Nenhuma regra disparando — as "
                                 "condições definidas não foram "
                                 "atingidas hoje.")
        except Exception:
            # [v2.1.15] openai P2 (the v2.1.14 review) — NO inner
            # swallow: a builder that catches its own exception and
            # returns an empty card disguises a failure as a legitimate
            # empty state; the outer per-card net in _alert_cards
            # renders the honest "this card failed" message instead.
            raise
        return card
    # the cluster alert's honest constants: the window read (90 days of
    # declared movements) + the cluster bar (≥3 compra-records in the
    # SAME week — REGISTROS DE COMPRA, never "N insiders": the VLMO
    # table carries no stable person identifier)
    _INSIDER_WINDOW_DAYS = 90
    _INSIDER_CLUSTER_MIN = 3

    @staticmethod
    def _insider_cluster_card() -> dict[str, Any]:
        """🏢 Registro de cluster (insiders) — [v2.2.2.2] THE RENAMED
        BOTH-SIDES CARD (the user's SHUL4 ask: "update painel - widget
        🏢 Registros de compra (insiders) to support both, ofc rename to
        Registro de cluster (insiders) — also make it display the info
        cronologicly — also apply ticker color theme and make it link
        to the companies insiders page instead of carteira").

        For each HELD ticker, the last _INSIDER_WINDOW_DAYS days of
        compra AND venda records from the VLMO DB, clustered by week —
        the items ride CHRONOLOGICALLY (week asc → ticker → side),
        each row wears the TICKER PILL (the ending's hue — the app's
        color theme) and links to that company's Insiders page. The
        honest label stays REGISTROS (the VLMO table carries no stable
        person identifier, so counts are of RECORDS, not of people)."""
        card: dict[str, Any] = {
            "key": "insider_cluster",
            "title": "🏢 Registro de cluster (insiders)",
            "subtitle": "Compras e vendas de administradores nos papéis "
                        "mantidos",
            "href": "/webui/carteira",
            # [v2.2.2.3] U3b — the SPLIT COLUMNS (the user's ask: the
            # old "ticker · lado · texto corrido" row becomes Ticker ·
            # Lado · Registros · Semana · Volume — each value its own
            # column, the header row above them)
            # [v2.2.2.4-fix1] the user's asks: "Volume Total" → just
            # "Volume", and the widget must FIT a 2-column placement —
            # the week cell reads the compact dd/mm now (the 90-day
            # window carries no year ambiguity; the row's own tooltip
            # keeps the full dd/mm/aaaa), the volume font a touch
            # smaller (the CSS owns that) and the volume VALUE wears
            # the side's own color (compra green · venda red — the
            # renderer reads type_label)
            # [v2.2.2.5] THE ALIGNMENT ROUND'S OWN LABEL: "Registros" →
            # "Reg." (the fixed 34px track a 2-digit count owns — a
            # 62px "REGISTROS" label would waste the width the Volume
            # tail needs; the card's tooltip keeps the REGISTROS
            # vocabulary) + the week carries the YEAR BACK (the user's
            # ask — dd/mm/aa: the digest group reads dates that can
            # span years, and the widget matches) + the numeric `vol`
            # rides the payload (the zero-volume rule: R$ 0,00 wears
            # no green/red)
            "cols": ["Ticker", "Lado", "Reg.", "Semana",
                     "Volume"],
            "empty": "Nenhum cluster de insider (compra ou venda) nos "
                     f"últimos {HomeService._INSIDER_WINDOW_DAYS} dias "
                     "nos papéis mantidos.",
            "tooltip": "Para cada papel MANTIDO, os REGISTROS de COMPRA "
                       "E DE VENDA de administradores declarados na "
                       "VLMO (CVM) nos últimos "
                       f"{HomeService._INSIDER_WINDOW_DAYS} dias, "
                       "agrupados por semana: "
                       f"≥{HomeService._INSIDER_CLUSTER_MIN} registros "
                       "de um lado na mesma semana acendem aqui. O "
                       "rótulo é REGISTROS, não insiders — a tabela "
                       "VLMO não identifica a pessoa, então a "
                       "contagem é de registros declarados.",
            "items": [],
        }
        from data_sources.cvm.vlmo.query_engine import (
            purchases_window, sales_window)
        # [v2.2.2.1] THE DEDICATED WINDOWED READ (the card's own hang —
        # see query_engine.purchases_window's docstring): the old
        # ``query(company, limit=200)`` per held ticker walked the FULL
        # history read (delivery join + anti-join + ORDER BY over all
        # sessions, ~minutes on a real full-history db because the
        # REPLACE normalization defeated every index) just to
        # python-filter a 90-day window of compras — the user's report:
        # the widget "doesn't add to the grid and the painel doesn't
        # finish loading at all" (the 45s abort). The windowed read
        # rides the same anti-join dedupe (a re-presented filing never
        # double-counts a week) on the new expression indexes.
        # [v2.2.0] G.3 — THE WINDOW READS BRASÍLIA'S CALENDAR: the
        # service walked the HOST clock (date.today()), so a UTC-
        # hosted deployment at 21:00 BRT already sat on the next
        # calendar day and the 90-day cutoff drifted a day — the
        # same class of boundary the live-history/insider flake
        # round fixed on the TEST side. The seam (webui/ports.py)
        # supplies the Brasília clock with an explicit host
        # fallback; the last-week-Monday formula stays RELATIVE to
        # whichever date this captures.
        try:
            from webui.ports import brazil_now as _brazil_now
            _bnow = _brazil_now()
        except Exception:
            _bnow = None
        today = (_bnow.date() if _bnow is not None
                 else date.today())
        window_start = (today
                        - timedelta(days=HomeService._INSIDER_WINDOW_DAYS)).isoformat()
        items: list[dict[str, Any]] = []
        # [v2.2.1.14] openai — the honest PARTIAL read: a VLMO query
        # that RAISED (never a status-error answer, which is the
        # engine's own "no data for this ticker") rides the
        # disclosure note — the card says which tickers it could NOT
        # cover, never a clean "Nenhum registro" over partial data.
        vlmo_failed: list[str] = []
        # [v2.2.2.3] openai F4 — the status-error answers disclose
        # themselves: not_synced is db-level (the sync-hint empty,
        # never a false "Nenhum cluster"), not_found is the engine's
        # own honest no-data-for-this-ticker (silent), any other
        # status joins the failed list.
        vlmo_not_synced = False
        # [v2.2.2.2] BOTH SIDES, one walk: the readers pair up per side
        # (the windowed twins — the same expression-indexed shape, so
        # neither side ever re-opens the full-history hang the .1 round
        # closed). The items ride the ticker-pill row shape (the
        # renderer's it.ticker branch: the ending's hue + the side
        # badge + the per-item href) and sort NEWEST-FIRST (week desc
        # → ticker → side — [v2.2.2.3] the user's ordering ask).
        readers = (("compra", purchases_window, "compras"),
                   ("venda", sales_window, "vendas"))
        for tk in sorted(HomeService._held_tickers()):
            for side, reader, badge in readers:
                try:
                    res = reader(tk, window_start)
                except Exception:
                    vlmo_failed.append(tk)
                    continue
                if not isinstance(res, dict):
                    vlmo_failed.append(tk)
                    continue
                st = res.get("status")
                if st == "not_synced":
                    vlmo_not_synced = True
                    continue
                if st == "not_found":
                    continue   # the engine's honest no-data answer
                if st != "ok":
                    vlmo_failed.append(tk)
                    continue
                # week-key → [count, volume]
                weeks: dict[str, dict[str, Any]] = {}
                want = "compra" if side == "compra" else "venda"
                for m in res.get("movements") or []:
                    # the windowed read already filtered to the side
                    # inside the window — the defensive guards stay
                    # (the honest card never trusts a fence it doesn't
                    # own).
                    # [v2.2.2.5] the FUTURE BOUND (the review's
                    # date-semantics residue: a future-dated row must
                    # never cluster as a "newest" week) — the SQL owns
                    # its own upper bound; this is the belt on top.
                    tipo = str(m.get("Tipo_Movimentacao") or "").strip()
                    if not tipo.lower().startswith(want):
                        continue
                    mov = str(m.get("Data_Movimentacao") or "")[:10]
                    if not mov or mov < window_start:
                        continue
                    if mov > today.isoformat():
                        continue
                    try:
                        d = date.fromisoformat(mov)
                    except ValueError:
                        continue
                    wk = (d - timedelta(days=d.weekday())).isoformat()
                    w = weeks.setdefault(wk, {"count": 0, "vol": 0.0})
                    w["count"] += 1
                    try:
                        w["vol"] += float(m.get("Volume") or 0.0)
                    except (TypeError, ValueError):
                        pass
                for wk, w in weeks.items():
                    if w["count"] < HomeService._INSIDER_CLUSTER_MIN:
                        continue
                    items.append({
                        "ticker": tk,
                        "type_key": badge,
                        "type_label": side,
                        # [v2.2.2.3] U3b — the SPLIT-COLUMNS payload:
                        # n_br (Registros) · week_br (Semana) ·
                        # vol_br (Volume), each its own column
                        # (the old value_br text stays as the title
                        # tooltip's own string)
                        # [v2.2.2.4-fix1] the COMPACT week (dd/mm — the
                        # fit ask; the due_br tooltip keeps the full
                        # date) + the volume payload unchanged: the
                        # renderer colors it by the side
                        "cluster": True,
                        "n_br": fmt_num(w["count"], decimals=0),
                        # [v2.2.2.5] the compact week carries the YEAR
                        # back (the user's ask — dd/mm/aa; the due_br
                        # tooltip keeps the full date)
                        # [v2.2.2.6] the field rides the ONE vocabulary
                        # the carteira table owns — week_c (dd/mm/aa
                        # display) + the tooltip's own full date; the
                        # renderer reads week_c || week_br, so both
                        # surfaces speak the same names for the same
                        # meanings (the review's cross-surface smell:
                        # the painel's week_br and the carteira's
                        # week_br were two different reads under one
                        # name)
                        "week_c": f"{wk[8:10]}/{wk[5:7]}/{wk[2:4]}",
                        "vol_br": fmt_brl(w["vol"]),
                        # [v2.2.2.5] the numeric vol rides the payload —
                        # the zero-volume rule (R$ 0,00 wears no side
                        # color, the mensal table's own contract)
                        "vol": round(w["vol"], 2),
                        "value_br": (f"{w['count']} registros · "
                                     + fmt_brl(w["vol"])),
                        "due_br": f"semana de {_fmt_date(wk)}",
                        "href": f"/webui/company/{tk}/insiders",
                        "sort": (wk, tk, side),
                    })
        # [v2.2.2.3] NEWEST-FIRST (the user's ask): week desc → ticker
        # → side — the timeline reads today→past (the old sort was
        # asc, the user's report).
        # [v2.2.2.4] F5 — reverse=True flipped the WHOLE tuple, so the
        # SAME week read its tickers Z→A (the tie-breaker reversed
        # with the week). The two-pass STABLE sort owns the contract
        # now: the tie-breakers first (ticker A→Z · side compra→venda),
        # then the week desc rides ON TOP — same week, tickers in
        # alphabetical order, newest week leading.
        items.sort(key=lambda x: (x["ticker"], x["type_label"]))
        items.sort(key=lambda x: x["sort"][0], reverse=True)
        del items[16:]
        card["items"] = items
        # [v2.2.1.14] openai — the VLMO partial disclosure rides the
        # card's own extra line (under the rows when they exist,
        # appended to the empty's why when they don't).
        if vlmo_failed:
            _bit = ("VLMO indisponível para "
                    + ", ".join(sorted(vlmo_failed))
                    + " — leitura parcial")
            if items:
                card["extra_br"] = _bit
            else:
                card["empty"] = (card.get("empty")
                                  + " — " + _bit)
        # [v2.2.2.3] openai F4 — a missing VLMO db never wears the
        # "Nenhum cluster" costume: the sync hint owns the empty
        if vlmo_not_synced:
            card["vlmo_not_synced"] = True
            if not items:
                card["empty"] = ("A fonte vlmo (CVM — movimentação de "
                                 "valores mobiliários por administradores) "
                                 "não está sincronizada — sincronize-a na "
                                 "página Sincronização para ler os "
                                 "clusters.")
        # [v2.2.1.14] openai — NO outer swallow: a card that catches its
        # own exception and answers empty items disguises the failure as
        # "no findings" (the exact false-empty class this round kills);
        # the dispatcher's per-card net renders the honest failed card.
        return card

    @staticmethod
    def _macro_widget_card() -> dict[str, Any]:
        """[v2.2.1.16] THE USER'S MACRO WIDGET — the ⚠️Avisos family's
        curated read: the twelve indicators the user named, grouped in
        four rows of THREE (TR · Meta Selic · Selic mercado 12m, then
        the IPCA · IGP-M · INPC families as their mês · 12m · ano
        rows). Every cell is the SAME read the individual KPI card
        would show — value, tooltip, delta, the degradation honesty
        (a source that's down renders its "—" with its own why) — the
        builder only GROUPS; it never re-reads (the stash comes from
        the payload's own _kpis pass). The client renders it in the
        purpose-built 2-col widget shape (three cells per row, the
        smaller fonts), NOT the individual-card grid."""
        card: dict[str, Any] = {
            "key": "macro",
            "title": "📊 Indicadores macro",
            # [v2.2.1.17] U5 — the subtitle line left (the user's ask:
            # no "TR · juros · inflação — as 12 leituras-chave" text;
            # the tooltip keeps the full explanation).
            "href": "/webui/macro",
            "tooltip": ("Os mesmos KPIs da página Macro, lidos na mesma "
                        "passada do payload — o widget reúne os doze "
                        "que importam para a renda: TR e juros na "
                        "primeira linha, as três famílias de inflação "
                        "depois (mês · 12m · ano)."),
            "rows": [],
            "empty": ("Nenhuma leitura macro disponível — sincronize as "
                      "fontes (sgs · ddm) na página Sincronização."),
        }
        by_key: dict[str, dict[str, Any]] = {
            str(k.get("key") or ""): k for k in _WIDGET_KPIS}
        rows: list[list[dict[str, Any]]] = []
        for row in _MACRO_WIDGET_ROWS:
            cells: list[dict[str, Any]] = []
            for key in row:
                k = by_key.get(key)
                if not k:
                    # the honest gap: a KPI the pass didn't answer
                    # still OWNS its cell (the row keeps its shape).
                    cells.append({"key": key,
                                  "label": _KPI_TITLES.get(key, key),
                                  "value": "—"})
                    continue
                cell = {"key": key, "label": k.get("label") or key,
                        "value": k.get("value") if k.get("value") is not None
                        else "—"}
                if k.get("chip") is not None:
                    cell["chip"] = k["chip"]
                if k.get("delta"):
                    cell["delta"] = k["delta"]
                if k.get("live"):
                    cell["live"] = True
                if k.get("tooltip"):
                    cell["tooltip"] = k["tooltip"]
                cells.append(cell)
            rows.append(cells)
        card["rows"] = rows
        return card

    @staticmethod
    def _div_stopped_card() -> dict[str, Any]:
        """⚠️ Proventos que pararam (roadmap) — a payer that quietly
        stopped paying gets a card before you notice by accident: for
        each held ticker with ≥2 years of event history, flag the gap
        when it exceeds ~1.5× the ticker's own median cadence."""
        card: dict[str, Any] = {
            "key": "div_stopped", "title": "⚠️ Proventos que pararam",
            "subtitle": "Lacuna > 1,5× a cadência própria",
            "href": "/webui/carteira",
            "empty": "Nenhum pagador parou — os tickers mantidos seguem na "
                     "cadência esperada (a leitura exige ≥2 anos de "
                     "histórico por papel).",
            "tooltip": "Cada ticker MANTIDO com ≥2 anos de histórico de "
                       "eventos: a mediana dos intervalos entre pagamentos "
                       "é a cadência própria — quando a lacuna desde o "
                       "último evento passa de 1,5× essa cadência, o papel "
                       "acende aqui (a data-com base, B3 + DDM offline).",
            "items": [],
        }
        try:
            svc = _proventos_service()
            items: list[dict[str, Any]] = []
            # [v2.2.0.4] mistral S1 — the cadence card's "today" reads
            # the Brasília clock (the same seam as its sibling cards).
            try:
                from webui.ports import brazil_now as _brazil_now
                today = _brazil_now().date()
            except Exception:
                today = date.today()
            for tk in sorted(HomeService._held_tickers()):
                events = []
                try:
                    events = svc.events_for(tk, offline=True)
                except Exception:
                    continue
                dates = sorted({str(e.get("ex_date") or e.get("pay_date")
                                     or "")[:10]
                                for e in events
                                if (e.get("ex_date") or e.get("pay_date"))})
                if len(dates) < 4:
                    continue
                try:
                    dts = [date.fromisoformat(d) for d in dates]
                except ValueError:
                    continue
                span_days = (dts[-1] - dts[0]).days
                if span_days < 730:      # the ≥2y coverage rule
                    continue
                gaps = [(dts[i + 1] - dts[i]).days
                        for i in range(len(dts) - 1)]
                gaps.sort()
                n = len(gaps)
                median_gap = (gaps[n // 2] if n % 2
                              else (gaps[n // 2 - 1] + gaps[n // 2]) / 2)
                since_last = (today - dts[-1]).days
                if since_last > max(45.0, 1.5 * median_gap):
                    # [v2.1.11] mistral 5 — the PT-BR plural ("1 meses"
                    # read wrong on both sides of the card).
                    _ms = max(1, int(since_last // 30))
                    _mc = max(1, int(round(median_gap / 30)))
                    items.append({
                        "flag": "⏸️",
                        "code": tk,
                        "value_br": (f"{_ms} "
                                     + ("mês" if _ms == 1 else "meses")),
                        "due_br": ("sem provento · cadência ~"
                                   f"{_mc} "
                                   + ("mês" if _mc == 1 else "meses")),
                        "sort": (-since_last, tk),
                    })
            items.sort(key=lambda x: x["sort"])
            del items[10:]
            card["items"] = items
        except Exception:
            # [v2.1.15] openai P2 — no inner swallow (see _market_alert_
            # card's own note): the per-card net renders the honest
            # failed-card message instead of a fake empty list.
            raise
        return card

    # [v2.2.1.16] THE DPA-CUT RULE's threshold — the latest payment
    # must land at least 30% BELOW the trailing 4-event average to
    # flag (latest < 0.70 × mean); a 20% dip is noise, a 30%+ one is a
    # cut the payer made on purpose.
    _DIV_CUT_THRESHOLD = 0.70

    @staticmethod
    def _div_cut_card() -> dict[str, Any]:
        """[v2.2.1.16] ⚠️ Corte de dividendo (roadmap — the painel
        item): the held payer whose LATEST dividend-per-share payment
        lands ≥30% below its trailing 4-event average — "seu pagador
        cortou o dividendo".

        The comparison rides the SPLIT-ADJUSTED rate (``rate_adj`` —
        the v2.2.1.16 proventos/engine unification's current-share
        basis, straight out of the canonical events): a 2:1 split
        halves the RAW rate while ``rate_adj`` stays whole, so a
        desdobramento NEVER fires a false cut (the dependency that
        gated this item on the unification). Only INCOME events count
        (div · jcp · rend — a restituição or a bonificação is not a
        payment cut)."""
        card: dict[str, Any] = {
            "key": "div_cut", "title": "⚠️ Corte de dividendo",
            "subtitle": "Pagou ≥30% abaixo da média dos 4 anteriores",
            "href": "/webui/carteira",
            "empty": "Nenhum corte — os pagadores do book mantêm o ritmo",
            "tooltip": "Cada papel MANTIDO cujo último provento de renda "
                       "(dividendo, JCP, rendimento) ficou ≥30% ABAIXO da "
                       "média dos 4 anteriores — o corte do pagador, lido "
                       "no valor por ação AJUSTADO POR DESDOBRAMENTO (uma "
                       "divisão de ações nunca acende o corte: a base é a "
                       "quantidade atual de ações, o rate_adj da leitura "
                       "unificada).",
            "items": [],
        }
        try:
            svc = _proventos_service()
            items: list[dict[str, Any]] = []
            # [v2.2.1.17] F2 (the .16 review): the cut reads COMPLETED
            # ENTITLEMENTS — the card's own wording is "pagou ≥30%
            # abaixo", and events_for ships the FUTURE agenda too. The
            # eligibility rule is explicit: an event whose data-com
            # (entitlement) date is still in the FUTURE is an
            # ANNOUNCEMENT, not a payment — it never becomes the
            # "latest" event and never enters the trailing window (a
            # newly announced low rate cannot fire the cut before the
            # entitlement happens; an event the holder already owns
            # counts, even when its credit still rides a future pay
            # date — the payer's decision is made). The "today" reads
            # the Brasília clock (the sibling cards' own seam).
            try:
                from webui.ports import brazil_now as _brazil_now
                today_iso = _brazil_now().date().isoformat()
            except Exception:
                today_iso = date.today().isoformat()
            for tk in sorted(HomeService._held_tickers()):
                try:
                    events = svc.events_for(tk, offline=True)
                except Exception:
                    continue        # a failed ticker skips (the partial
                                    # read the sibling cards own)
                # INCOME events only, newest-last (events_for's own
                # ASC event-date order); rate_adj carries the current-
                # share basis (the split-adjusted DPA).
                rates: list[float] = []
                for e in events:
                    if str(e.get("type_key") or "") not in ("div", "jcp",
                                                            "rend"):
                        continue
                    ent = str(e.get("data_com") or e.get("ex_date")
                              or e.get("event_date") or "")[:10]
                    if ent and ent > today_iso:
                        continue    # the announced-but-not-entitled event
                    ra = e.get("rate_adj")
                    if ra is None:
                        continue
                    try:
                        ra = float(ra)
                    except (TypeError, ValueError):
                        continue
                    rates.append(ra)
                # the latest event vs the mean of the trailing 4 PRIOR
                # events (the 30% rule needs the full 1+4 window).
                if len(rates) < 5:
                    continue
                latest = rates[-1]
                window = rates[-5:-1]
                mean = math.fsum(window) / len(window)
                if not (mean > 0.0 and latest < mean *
                        HomeService._DIV_CUT_THRESHOLD):
                    continue
                pct = (1.0 - latest / mean) * 100.0
                items.append({
                    "flag": "🪓",
                    "code": tk,
                    # the latest DPA in the proventos cards' own format
                    # (the 4-decimal basis for sub-R$1 rates — see
                    # _prov_alert_card's _row).
                    "value_br": "R$ " + fmt_num(
                        latest, decimals=4 if latest < 1 else 2),
                    "due_br": (f"{fmt_num(pct, decimals=0)}% abaixo da "
                               f"média · {len(window)} eventos"),
                    "sort": (-pct, tk),
                })
            items.sort(key=lambda x: x["sort"])
            del items[10:]
            card["items"] = items
        except Exception:
            # [v2.1.15] openai P2 — no inner swallow: the broken
            # held-tickers read RAISES into the dispatcher's per-card
            # net (the honest failed card), the same error contract
            # _div_stopped_card owns.
            raise
        return card

    @staticmethod
    def _radar_financials(tk: str) -> dict[str, Any] | None:
        """[v2.2.1.16] The ticker's TWO latest annual DFP periods —
        THE ONE financials read the 📡 radar card owns (the seam the
        tests monkeypatch).

        [v2.2.1.17] F3 (the .16 review): the read now answers THREE
        distinct states, never one silent None for all of them —
          · None            → the ticker legitimately doesn't row (no
                              resolvable CNPJ, no DFP company, fewer
                              than two annual periods, metrics missing);
          · {"status": ...} → the ticker's read couldn't even be
                              attempted — the DFP source itself failed
                              (missing/locked SQLite, a non-"ok"/
                              "not_found" reader status, an exception
                              in the walk). The card counts these and a
                              FULL outage raises into the dispatcher's
                              error card — a DFP that's down is never
                              the quiet "nenhuma surpresa".
        The resolution rides the CNPJ (``data_sources._cache.resolve_
        cnpj`` — the engine-cache layer's own resolution, FCA/bridge
        local SQLite, in-process cached) so the DFP join is a PURE
        local-SQLite read (``_build_annual_summary`` resolves a
        14-digit CNPJ by direct equality — no ticker auto-sync on
        this path). The metrics read the summary's own receita_
        líquida / lucro_liquido (DRE 3.01 / 3.11 — the
        _extract_metrics codes)."""
        try:
            from data_sources._cache import resolve_cnpj
            cnpj = resolve_cnpj(tk)
            if not cnpj:
                return None            # the legit missing: no CNPJ to join
            from skills.cvm.financials.fetchers import (
                _build_annual_summary,
            )
            rep = _build_annual_summary(cnpj, periods=2, consolidado=1)
        except Exception as e:
            # the DFP DB missing/locked/the walk raised — the
            # OPERATIONAL failure state (the seam's own log).
            _radar_log(f"_radar_financials({tk})", e)
            return {"status": "error"}
        if not isinstance(rep, dict):
            _radar_log(f"_radar_financials({tk})",
                       TypeError(f"unexpected rep shape: {type(rep)!r}"))
            return {"status": "error"}
        st = str(rep.get("status") or "")
        if st not in ("ok", "not_found"):
            # the reader's own error contract ("error"/…): not a
            # per-ticker miss — the source failed to answer.
            _radar_log(f"_radar_financials({tk})",
                       RuntimeError(f"annual summary status={st!r}"))
            return {"status": "error"}
        if st == "not_found":
            return None            # the company isn't in DFP — legit miss
        periods = rep.get("periods") or []
        if len(periods) < 2:
            return None            # insufficient history — legit miss
        out: list[dict[str, Any]] = []
        for p in periods[:2]:
            m = p.get("metrics") or {}
            rec = m.get("receita_liquida")
            luc = m.get("lucro_liquido")
            # [v2.2.1.18] F2 (openai MED 2 on .17): the metric parse is
            # PER-TICKER-DEGRADING, never card-killing — a malformed
            # string ("N/A") used to raise ValueError out of float()
            # and escape into _radar_card's outer handler (one corrupt
            # issuer took down the WHOLE radar), and float("nan")
            # passed the old ``not float(rec)`` gate (NaN is truthy)
            # and propagated into the margin math. Both metrics parse
            # ONCE through a finite gate; a value that doesn't parse
            # finite is THIS ticker's miss (None), never an exception.
            try:
                rec_f = float(rec) if rec is not None else None
                luc_f = float(luc) if luc is not None else None
            except (TypeError, ValueError):
                return None        # the period's metric is malformed — miss
            if (rec_f is None or luc_f is None
                    or not math.isfinite(rec_f) or not math.isfinite(luc_f)
                    or not rec_f):
                return None        # the period exists, the metrics don't
            out.append({"period": str(p.get("period") or ""),
                        "data_fim_exerc":
                            str(p.get("data_fim_exerc") or ""),
                        "receita": rec_f,
                        "lucro": luc_f})
        return {"status": "ok", "periods": out}

    @staticmethod
    def _radar_card() -> dict[str, Any]:
        """[v2.2.1.16] 📡 Radar de resultados (roadmap — the painel
        item): each held ticker's latest annual DFP filing auto-
        compared against the previous one — Δ receita % + Δ margem
        (pontos). A row flags when the period is NEW (the
        data_fim_exerc landed within ~90 days) OR the move is large
        (receita ±15% / margem ±5pp) — the "surpresa" read without
        opening every 🧾 Financeiro page.

        Honest degradation ([v2.2.1.17] F3 — three states, never one
        silent None): no resolvable CNPJ, no DFP company or <2 annual
        periods → that ticker simply doesn't row (the legit miss); a
        DFP SOURCE failure per ticker → counted, no row, the tooltip
        carries the caveat; the source down for EVERY held ticker →
        the honest failed card (the dispatcher's error net), never a
        false "nenhuma surpresa" over a broken source."""
        card: dict[str, Any] = {
            "key": "results", "title": "📡 Radar de resultados",
            "subtitle": "DFP novo × anterior · Δ receita e margem",
            "href": "/webui/carteira",
            "empty": "Nenhuma demonstração nova no radar — os "
                     "resultados do book seguem sem surpresa",
            "tooltip": "Os dois últimos exercícios ANNUAIS (DFP) de "
                       "cada papel MANTIDO, comparados direto na "
                       "grade: variação de receita líquida e de margem "
                       "líquida (lucro / receita, em pontos). Um "
                       "exercício RECÉM-ENTREGUE (~90 dias) ou um "
                       "movimento grande (receita ±15% / margem ±5pp) "
                       "acende a linha — a leitura é local (DFP em "
                       "SQLite); o ITR trimestral segue na página 🧾 "
                       "da empresa.",
            "items": [],
        }
        # [v2.2.0.4] mistral S1 — the radar's "today" reads the
        # Brasília clock (the same brazil_now seam every sibling
        # card's calendar reads), never the host's UTC date.
        try:
            from webui.ports import brazil_now as _brazil_now
            today = _brazil_now().date()
        except Exception:
            today = date.today()
        items: list[dict[str, Any]] = []
        # [v2.2.1.17] F3 — the outage ledger: a per-ticker read that
        # answers {"status": "error"} is an OPERATIONAL failure (the
        # DFP source failed for that ticker), never a legit miss; the
        # held list is read ONCE and every attempted ticker counts.
        held_list = list(HomeService._held_tickers())
        radar_errors = 0
        try:
            for tk in sorted(held_list):
                fin = HomeService._radar_financials(tk)
                if fin is None:
                    continue          # the legit miss — no row for this one
                if str(fin.get("status") or "") != "ok":
                    radar_errors += 1
                    continue          # the source failed — counted, no row
                prev, last = fin["periods"][1], fin["periods"][0]
                rec_d = ((last["receita"] / prev["receita"] - 1.0)
                         * 100.0)
                marg_prev = prev["lucro"] / prev["receita"]
                marg_last = last["lucro"] / last["receita"]
                marg_d = (marg_last - marg_prev) * 100.0
                # a NEW filing: the latest exercise's end landed
                # within the ~90-day window.
                new_period = False
                try:
                    fim = date.fromisoformat(last["data_fim_exerc"])
                    new_period = 0 <= (today - fim).days <= 90
                except ValueError:
                    new_period = False
                big_move = (abs(rec_d) >= 15.0 or abs(marg_d) >= 5.0)
                if not (new_period or big_move):
                    continue
                sign = "+" if rec_d >= 0 else ""
                items.append({
                    "flag": "📡",
                    "code": tk,
                    "value_br": f"{sign}{fmt_num(rec_d, decimals=1)}"
                                "% receita",
                    "due_br": (f"Δ margem {marg_d:+.1f}".replace(".", ",")
                               .replace("-", "−") + "pp · "
                               f"{prev['period']}→{last['period']}"),
                    "new_period": new_period,
                    "sort": (0 if new_period else 1, -abs(rec_d), tk),
                })
            items.sort(key=lambda x: x["sort"])
            del items[10:]
            card["items"] = items
            # [v2.2.1.17] F3 — A DFP SOURCE THAT'S DOWN FOR EVERY HELD
            # TICKER IS AN OUTAGE, NOT A QUIET PERIOD: the old seam
            # collapsed every failure into None and the card answered
            # its normal empty ("nenhuma demonstração nova … sem
            # surpresa") over a broken source — a false assurance.
            # When EVERY attempted ticker errored (and the book isn't
            # empty), the RAISE lands in the dispatcher's per-card net
            # and renders the honest failed card; a PARTIAL outage
            # keeps the rows that answered, with the degraded caveat.
            if held_list and radar_errors == len(held_list):
                raise RuntimeError(
                    "DFP indisponível — a leitura dos exercícios falhou "
                    f"para todos os {len(held_list)} papéis mantidos "
                    "(banco DFP ausente/travado?)")
            if radar_errors:
                card["degraded"] = radar_errors
                card["tooltip"] = (str(card.get("tooltip") or "")
                                   + " · ⚠️ " + str(radar_errors)
                                   + " papel(is) sem leitura DFP "
                                   "(fonte indisponível).")
        except Exception:
            # the held-tickers failure PROPAGATES (the dispatcher's
            # per-card net renders the honest failed card — the same
            # contract every ⚠️ sibling owns); a per-ticker financials
            # failure already answered its own state inside the seam
            # (the F3 outage ledger above owns the full-outage raise).
            raise
        return card

    @staticmethod
    def _div_heat_card() -> dict[str, Any]:
        """🔥 Proventos ano × mês (roadmap) — the Carteira's own 🔥
        heatmap as a grid-native card (the which-months-pay-me read,
        without the click into the 🪙 Proventos tab).

        [v2.2.1.12] THE ACCOUNT SELECT (the user's ask: "add selection
        like Simular (what-if)") — the card's body is the client's own
        renderer (homeHeatCard): the account select re-scopes the
        heatmap through the /api/webui/portfolio/proventos report (the
        same walk the Carteira's 🪙 tab owns); the payload seeds the
        consolidated "all" grid + the accounts catalog."""
        card: dict[str, Any] = {
            "key": "div_heat", "title": "🔥 Proventos ano × mês",
            "subtitle": "Recebido por mês · consol. (a conta escolhe)",
            "href": "/webui/carteira",
            "empty": "Sem proventos recebidos ainda — a heatmap preenche "
                     "com os pagamentos creditados (a 🪙 Proventos da "
                     "Carteira carrega a leitura completa).",
            "tooltip": "Os proventos RECEBIDOS (data de pagamento) por "
                       "mês e ano — a mesma 🔥 heatmap da aba 🪙 "
                       "Proventos da Carteira, o escopo escolhido no "
                       "seletor (consolidado, um usuário ou uma conta): "
                       "quais meses pagam você.",
            "items": [], "accounts": [], "users": [],
        }
        card["heat_kind"] = True
        try:
            from webui.services.portfolio_provents import proventos_report
            rep = proventos_report("all", offline=True)
            heat = rep.get("heatmap") or {}
            years = heat.get("years") or []
            cells = heat.get("cells") or {}
            if not years:
                return card
            # the heatmap body rides the card (the client renders the
            # same 🔥 grid the Proventos tab wears); items stay empty —
            # the custom body owns the real estate.
            # [v2.1.11] openai 5.3 — the intensity MAX is recomputed
            # over the SIX years actually shown (the old all-years max
            # compressed the visible scale when an older out-of-range
            # year held the biggest month).
            _years6 = years[:6]
            _max6 = heat.get("max")
            try:
                _vals = [v for y in _years6
                         for v in (cells.get(y) or [])
                         if v is not None]
                _max6 = max(_vals) if _vals else heat.get("max")
            except Exception:
                _max6 = heat.get("max")
            card["heatmap"] = {
                "years": _years6,
                "cells": {y: cells.get(y) or [None] * 12
                          for y in _years6},
                "max": _max6,
                "months": _BR_MONTHS,
            }
            card["note"] = "Quanto mais escuro, mais recebeu no mês."
            # [v2.2.1.12] the account/user catalog (the sim widget's
            # own slim shape — the select offers 'todas' + 👤 user:{id}
            # + every account with its owner's name, the ⭐ first). Its
            # own net: a broken portfolio read never kills the heatmap
            # that already built (the select simply doesn't render).
            try:
                from webui.services.portfolio import portfolio_service
                snap = portfolio_service()._snapshot()
                users_by_id = {str(u.get("id")): u
                               for u in snap["users"]}
                accounts_out: list[dict[str, Any]] = []
                users_out: list[dict[str, Any]] = []
                seen_users: set[str] = set()
                for acc in snap["accounts"]:
                    # [v2.2.1.14] openai — an account with FUND MOVEMENTS
                    # but no transactions is still a scoped read (a
                    # cash-only book's account rides the select too —
                    # its resumo/heatmap answers; the old txs-only gate
                    # left it off the catalog).
                    acc_txs = [t for t in snap["txs"]
                               if t.get("account_id") == acc["id"]]
                    acc_funds = [f for f in (snap.get("funds") or [])
                                 if f.get("account_id") == acc["id"]]
                    if not acc_txs and not acc_funds:
                        continue
                    uid = str(acc.get("user_id") or "")
                    usr = users_by_id.get(uid) or {}
                    accounts_out.append({
                        "id": acc["id"], "name": acc["name"],
                        "user_id": uid,
                        "user_name": str(usr.get("name") or ""),
                        "watch": bool(acc.get("watch")),
                    })
                    if uid and uid not in seen_users:
                        seen_users.add(uid)
                        users_out.append(
                            {"id": uid,
                             "name": str(usr.get("name") or "")})
                accounts_out.sort(key=lambda a: (not a["watch"],
                                                 a["name"]))
                card["accounts"] = accounts_out
                card["users"] = sorted(users_out, key=lambda u: u["name"])
            except Exception:
                pass
        except Exception:
            # [v2.1.15] openai P2 — no inner swallow: a partial heatmap
            # that lost its cells to an exception reads as "nothing
            # received"; the per-card net says the truth instead.
            raise
        return card

    @staticmethod
    def _portfolio_card() -> dict[str, Any]:
        """💼 Carteira (resumo) — the portfolio's headline numbers ON
        the Painel: patrimônio, resultado (dia · mês · ano · total) and
        available cash, no click into the Carteira.

        [v2.2.1.12] THE ACCOUNT SELECT + THE NEW GRID (the user's
        asks: "add selection like Simular (what-if)" · the renames
        "Resultado do dia → Resultado (dia)" / "Resultado do mes →
        Resultado (mês)" · "+ Resultado (ano)" · "+ Resultado (total)"
        · keep "Caixa disponível" · "instead of text after value, just
        use it as tooltip" · "make it fit in 2 col, 4 lines widgets"):
        the card's body is the CLIENT's own renderer (homePortCard —
        the account select re-scopes through /api/webui/portfolio/
        resumo, the same contract the sim widget rides), and the six
        numbers come from the ONE shared walk
        (portfolio_perf.resumo_report — the route answers every
        scope: all · user:{id} · account:{id}). The subtitle's own
        label rides the cell tooltips now, never a line under the
        value."""
        card: dict[str, Any] = {
            "key": "port", "title": "💼 Carteira (resumo)",
            "subtitle": "Patrimônio · caixa · dia · mês · ano · total",
            "href": "/webui/carteira",
            "empty": "Sem carteira ainda — crie um usuário e uma conta na "
                     "aba Carteira e registre a primeira compra.",
            "tooltip": "Os números de cabeceira da carteira: patrimônio "
                       "= Σ quantidade × último fechamento; resultado "
                       "(dia) = vs o fechamento anterior; (mês) = vs o "
                       "fechamento de 21 pregões atrás; (ano) = vs o "
                       "último fechamento do ano passado; (total) = vs o "
                       "preço médio de compra (o não-realizado); caixa "
                       "disponível = o saldo do 💰 Caixa (aportes − "
                       "retiradas + proventos creditados − compras + "
                       "vendas) — leituras das posições ATUAIS, cada "
                       "célula com sua própria nota de completude. A "
                       "leitura completa vive na Carteira.",
            "items": [], "accounts": [], "users": [],
        }
        try:
            # [v2.2.1.12] the ONE shared walk (resumo_report owns the
            # six numbers + their completeness notes; the card builds
            # the consolidated "all" body from it — the account select
            # re-scopes through the route, never a re-render here).
            from webui.services.portfolio_perf import resumo_report
            rep = resumo_report("all")
            card["items"] = rep.get("items") or []
            if rep.get("empty"):
                card["empty"] = rep["empty"]
            card["port_kind"] = True
            # the account/user catalogs (the sim widget's own shape —
            # every account with its owner's name, the ⭐ first; the
            # client's select offers 'todas' + 👤 user:{id} + each
            # account). Its own net: a broken catalog read never
            # blanks the six numbers that already built.
            try:
                from webui.services.portfolio import portfolio_service
                snap = portfolio_service()._snapshot()
                users_by_id = {str(u.get("id")): u
                               for u in snap["users"]}
                accounts_out: list[dict[str, Any]] = []
                users_out: list[dict[str, Any]] = []
                seen_users: set[str] = set()
                for acc in snap["accounts"]:
                    # [v2.2.1.14] openai — an account with FUND MOVEMENTS
                    # but no transactions is still a scoped read (a
                    # cash-only book's account rides the select too —
                    # its resumo/heatmap answers; the old txs-only gate
                    # left it off the catalog).
                    acc_txs = [t for t in snap["txs"]
                               if t.get("account_id") == acc["id"]]
                    acc_funds = [f for f in (snap.get("funds") or [])
                                 if f.get("account_id") == acc["id"]]
                    if not acc_txs and not acc_funds:
                        continue
                    uid = str(acc.get("user_id") or "")
                    usr = users_by_id.get(uid) or {}
                    accounts_out.append({
                        "id": acc["id"], "name": acc["name"],
                        "user_id": uid,
                        "user_name": str(usr.get("name") or ""),
                        "watch": bool(acc.get("watch")),
                    })
                    if uid and uid not in seen_users:
                        seen_users.add(uid)
                        users_out.append(
                            {"id": uid,
                             "name": str(usr.get("name") or "")})
                accounts_out.sort(key=lambda a: (not a["watch"],
                                                 a["name"]))
                card["accounts"] = accounts_out
                card["users"] = sorted(users_out, key=lambda u: u["name"])
            except Exception:
                pass
        except Exception:
            # [v2.2.1.13] openai 7 — NO inner swallow: a failed
            # resumo_report used to return the card with EMPTY items,
            # which the grid painted as the normal "Sem carteira ainda"
            # empty state — a failed read disguised as a book that was
            # never created. The dispatcher's own error net (the
            # [v2.1.13] per-card handler in _alert_cards) renders the
            # honest "Este card falhou ao carregar" card instead.
            raise
        return card


    @staticmethod
    def _sim_card() -> dict[str, Any]:
        """[v2.2.0.13] 🧪 Simular (what-if) — the Carteira's simulator
        promoted to a Painel card (the user's ask: the ⚙️ Gerenciar
        Painel's ⚠️ Avisos family gains the widget). The card is the
        LIGHTWEIGHT seat: the held tickers ride the payload (the
        client's interactive form offers them), every run hits the
        same /simulate endpoint the carteira's own 🧪 section rides
        (scope "all" — the whole-book read), and the honest empty
        names the door to the Carteira when no position exists. NO
        quotes are fetched here (the run resolves them — the card
        builds as fast as the book replay).

        [v2.2.1.0] THE ⭐ PER-ACCOUNT READ (the user's ask: "is for ⭐
        shared accounts and its per account, so on the widget on painel
        we need to select the account to repeat the values saved") —
        the payload carries every account with its OWN held tickers
        (⭐ watched/shared first), so the client's account select
        re-scopes the run (scope "account:{id}") and rebuilds the
        ativo options per scope. The rows stay saved until cleared
        (localStorage) whichever scope is selected."""
        card: dict[str, Any] = {
            "key": "sim", "title": "🧪 Simular (what-if)",
            "subtitle": "O que acontece se eu vender X a Y?",
            "sim_kind": True,
            "href": "/webui/carteira",
            "empty": "Sem posições abertas — registre a primeira compra "
                     "na aba Carteira e o simulador acende aqui.",
            "tooltip": "Crie operações hipotéticas (vender X a Y) sobre "
                       "o livro CONSOLIDADO — nada é gravado; preço "
                       "vazio = a cotação ATUAL (ao vivo com fallback "
                       "no último fechamento).",
            "items": [],
            "tickers": [],
            "accounts": [],
            "users": [],
        }
        try:
            from webui.services.portfolio import portfolio_service
            svc = portfolio_service()
            snap = svc._snapshot()
            if not snap["users"] or not snap["accounts"] \
                    or not snap["txs"]:
                return card
            # [v2.2.1.0] THE ⭐ PER-ACCOUNT READ (the user's ask: "is
            # for ⭐ shared accounts and its per account, so on the
            # widget on painel we need to select the account to repeat
            # the values saved") — every account rides with its OWN
            # held tickers, so the client's account select rebuilds the
            # ativo options per scope (the ⭐ starred/shared accounts
            # first, the widget's own contract).
            # [v2.2.1.2] THE USER MAP (the user's report: "i see
            # another user, that i have not ⭐ any wallet" — the widget's
            # account selector must name WHOSE account each option is
            # and offer the USER scopes the Carteira's simulator saves
            # under): every account rides with its owner's id + name,
            # and the users list rides with it (the client renders
            # "usuário · conta" options and the user:{id} slots).
            users_by_id = {str(u.get("id")): u for u in snap["users"]}
            held: set[str] = set()
            accounts_out: list[dict[str, Any]] = []
            users_out: list[dict[str, Any]] = []
            seen_users: set[str] = set()
            for acc in snap["accounts"]:
                acc_txs = [t for t in snap["txs"]
                           if t.get("account_id") == acc["id"]]
                if not acc_txs:
                    continue
                raw, _shorts = svc._replay_for(acc["id"], acc_txs,
                                               rev=snap["rev"])
                acc_held = sorted(
                    str(tk).strip().upper()
                    for tk, pos in raw.items()
                    if abs(pos.get("qty", 0.0)) > 1e-9)
                uid = str(acc.get("user_id") or "")
                usr = users_by_id.get(uid) or {}
                accounts_out.append({
                    "id": acc["id"], "name": acc["name"],
                    "user_id": uid,
                    "user_name": str(usr.get("name") or ""),
                    "watch": bool(acc.get("watch")),
                    "tickers": acc_held,
                })
                if uid and uid not in seen_users:
                    seen_users.add(uid)
                    users_out.append({"id": uid,
                                      "name": str(usr.get("name") or "")})
                held.update(acc_held)
            # the ⭐ shared accounts first (the select reads them at
            # the top — the widget is FOR them, the user's words).
            accounts_out.sort(key=lambda a: (not a["watch"], a["name"]))
            card["accounts"] = accounts_out
            card["users"] = sorted(users_out, key=lambda u: u["name"])
            card["tickers"] = sorted(held)
            if not held:
                card["empty"] = ("Posição zerada — o simulador acende "
                                "com a primeira posição aberta.")
            return card
        except Exception:
            # [v2.2.1.14] openai — NO inner swallow: the old catch
            # answered the card's normal "Sem posições abertas" empty
            # over ANY failure (a broken book read disguised as a
            # position-less book — the exact false-empty class this
            # round kills). The dispatcher's per-card net renders the
            # honest "Este card falhou ao carregar" card.
            raise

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
        # [v2.2.0.9] G18 — the resolved DATA ROOT joined the signature
        # too (see _data_root_key): the payload is the root's own
        # data, so a root switch busts the memo — never the previous
        # root's dashboard for the TTL's remainder.
        self._cache_settings: tuple[Any, ...] | None = None

    # ── [v2.1.13] THE WHAT-CHANGED DIGEST ─────────────────────────────────
    #    The top-of-Painel box answering "what happened while I was away"
    #    in one glance: proventos ANNOUNCED since the last visit, corporate
    #    events PROCESSED in the ledger, payments that LANDED inside the
    #    confirmation window and the day's biggest movers. The ONLY new
    #    state is the painel.last_visit stamp (one settings key, written
    #    after each read — the next build diffs against it).

    @staticmethod
    def _digest(snap: dict | None) -> dict[str, Any]:
        from datetime import datetime
        from webui.services.settings import settings_service

        now = datetime.now()
        now_iso = now.strftime("%Y-%m-%dT%H:%M")
        stamp = str(settings_service().get("painel.last_visit") or "")
        since = stamp[:10] if len(stamp) >= 10 else ""
        # [v2.2.0.4] mistral S1 — the 🕰️ digest's day boundary reads
        # the Brasília clock (the same seam as the alert cards): the
        # "hoje" grouping rolls at BRT midnight, not the host's.
        try:
            from webui.ports import brazil_now as _brazil_now
            today = _brazil_now().date().isoformat()
        except Exception:
            today = date.today().isoformat()
        first = not since
        groups: list[dict[str, Any]] = []

        # [v2.2.1.14] the digest's own held read stays LOCALLY guarded
        # (openai — _held_tickers now RAISES on a broken book, but the
        # 🕰️ digest box is the informational summary: its own degrade
        # never takes the whole Painel payload down; the CARD family
        # carries the honest failure state instead).
        # [v2.2.1.15] openai 4 / deepseek 4 — but a silent empty-set
        # degrade is NOT honest: the digest read like an empty book
        # (no proventos, no dividend cuts — an apparently normal box)
        # while the six cards beside it failed loudly. The payload now
        # carries the degraded flag and the box paints its partial
        # note — "Resumo parcial" — instead of a clean-looking lie.
        held_failed = False
        try:
            held = HomeService._held_tickers()
        except Exception:
            held = set()
            held_failed = True
        if held and since:
            # 1) proventos ANNOUNCED for held tickers since the stamp
            ann: list[dict[str, Any]] = []
            pay_in: list[dict[str, Any]] = []
            # [v2.2.2.4-fix1] the user's digest asks: the 📅 Próximos
            # proventos group (the upcoming events with the DATA EX
            # as the item's own date) rides the same held walk — the
            # digest answers "what changed" AND "what's coming" for
            # the carteiras' own papers now
            upcoming: list[dict[str, Any]] = []
            try:
                svc = _proventos_service()
                for tk in sorted(held):
                    try:
                        evs = svc.events_for(tk, offline=True)
                    except Exception:
                        continue
                    for ev in evs:
                        rate = ev.get("rate")
                        ap = str(ev.get("approved_on") or "")[:10]
                        pd_ = str(ev.get("pay_date") or "")[:10]
                        ex = str(ev.get("ex_date") or "")[:10]
                        # the TRUE data-ex (the canonical model's own —
                        # never the com anchor the ex_date alias
                        # carries; the same F1 rule the cards own)
                        dex = str(ev.get("data_ex") or "")[:10]
                        if (rate is not None and ap and since <= ap
                                and ap <= today):
                            ann.append((ap, tk, rate,
                                        str(ev.get("type_key") or "")))
                        if (rate is not None and pd_ and since <= pd_
                                and pd_ <= today and (not ex or ex <= today)):
                            pay_in.append((pd_, tk, rate,
                                           str(ev.get("type_key") or "")))
                        # upcoming = the com/ex/pay still ahead — the
                        # 📅 group's item date is the DATA EX
                        if (rate is not None
                                and ((ex and ex >= today)
                                     or (pd_ and pd_ >= today))):
                            upcoming.append((dex, ex, pd_, tk, rate,
                                             str(ev.get("type_key")
                                                or "")))
            except Exception:
                pass
            ann.sort(key=lambda x: (x[0], x[1]))
            pay_in.sort(key=lambda x: (x[0], x[1]))
            # [v2.2.2.5] THE UNRESOLVED SEPARATION (the review's P2:
            # an unresolved ex keyed on its com could interleave
            # BEFORE a resolved ex — a com is always EARLIER than the
            # ex it precedes): the resolved rows own the chronological
            # read (asc, nearest ex first); the unresolved ones ride
            # the END of the list by their com/pay fallback — the
            # comment that always promised this, now the code too.
            upcoming.sort(key=lambda x: (not x[0],
                                           x[0] or x[1] or x[2], x[3]))
            if ann[:5]:
                groups.append({
                    "flag": "💰", "title": "Proventos anunciados",
                    "note": f"desde {_fmt_date(since)}",
                    "items": [{"code": tk,
                               "value_br": "R$ " + fmt_num(
                                   float(r), decimals=6
                                   if float(r) < 1 else 4),
                               "due_br": _fmt_date(ap)}
                              for ap, tk, r, _t in ann[:5]]
                              + ([{"more": len(ann) - 5}] if len(ann) > 5
                                 else []),
                })
            # [v2.2.2.4-fix1] the user's ask — the three digest
            # additions, in their own listing order: the 🏢 cluster
            # registrations on the carteiras' companies first, then
            # 💰 Últimos proventos (payment day), then 📅 Próximos
            # (data ex). The payments group itself RENAMES to the 💰
            # widget's own vocabulary ("Ultimos proventos" — the
            # "Pagamentos na janela" label the user never sees in
            # the widgets is gone).
            try:
                from datetime import timedelta as _td
                from data_sources.cvm.vlmo.query_engine import (
                    purchases_window as _pw, sales_window as _sw)
                clu: list[tuple[str, str, str, int, float]] = []
                # [v2.2.2.5] THE HONEST PARTIAL DISCLOSURE (the
                # review's P2: a VLMO read that raised or answered
                # not_ok was silently skipped — a partial group never
                # said so). not_found stays silent (the engine's own
                # honest no-data answer); every other miss discloses.
                vlmo_partial: list[str] = []
                for tk in sorted(held):
                    for side, reader in (("compra", _pw),
                                         ("venda", _sw)):
                        try:
                            res = reader(tk, since)
                        except Exception:
                            vlmo_partial.append(tk)
                            continue
                        if (not isinstance(res, dict)
                                or res.get("status") != "ok"):
                            if (isinstance(res, dict)
                                    and res.get("status") == "not_found"):
                                continue
                            vlmo_partial.append(tk)
                            continue
                        weeks: dict[str, dict[str, Any]] = {}
                        for m in res.get("movements") or []:
                            mov = str(m.get("Data_Movimentacao")
                                       or "")[:10]
                            if not mov or mov < since:
                                continue
                            # [v2.2.2.5] the FUTURE BOUND — the same
                            # belt the card wears (a future-dated row
                            # is never a "new" cluster; `today` is the
                            # digest's own ISO STRING here)
                            if mov > today:
                                continue
                            try:
                                d = date.fromisoformat(mov)
                            except ValueError:
                                continue
                            wk = (d - _td(
                                days=d.weekday())).isoformat()
                            w = weeks.setdefault(wk, {"n": 0, "v": 0.0})
                            w["n"] += 1
                            try:
                                w["v"] += float(m.get("Volume") or 0.0)
                            except (TypeError, ValueError):
                                pass
                        for wk, w in weeks.items():
                            if w["n"] >= HomeService._INSIDER_CLUSTER_MIN:
                                clu.append((wk, tk, side,
                                            w["n"], w["v"]))
                # the F5 two-pass stable order (week desc ON TOP of
                # the ticker/side tie-breakers — newest cluster week
                # leads, the same week reads A→Z)
                clu.sort(key=lambda x: (x[1], x[2]))
                clu.sort(key=lambda x: x[0], reverse=True)
                # [v2.2.2.6] THE PARTIAL-ONLY GROUP (the review's P2:
                # the note rode INSIDE `if clu[:5]` — a walk where
                # every held ticker missed (or no cluster qualified)
                # appended NO group, and the accumulated partial
                # status never reached the user; a fully-unavailable
                # digest read like a silent "nothing happened"). The
                # group rides whenever clusters exist OR the walk
                # missed anything — the renderer paints the note on
                # the group's own line, empty items or not.
                if clu[:5] or vlmo_partial:
                    groups.append({
                        "flag": "🏢",
                        "title": "Registro de cluster",
                        # [v2.2.2.5] the SIDE rides the item's own read
                        # (the review's P2: two same-week clusters — a
                        # compra and a venda — read as indistinguishable
                        # "N registros" twins; the value names the side
                        # now) + the partial note when the VLMO walk
                        # missed tickers (a partial group never wears
                        # the complete costume)
                        "note": (("novos registros nas empresas das "
                                 "carteiras") if clu
                                else "nenhum cluster na janela")
                                + (" — leitura parcial (VLMO indisponível "
                                   "para "
                                   + ", ".join(sorted(set(vlmo_partial)))
                                   + ")"
                                   if vlmo_partial else ""),
                        "items": [{"code": tk,
                                   "value_br": (f"{n} "
                                                + ("compras" if side == "compra"
                                                   else "vendas")),
                                   "due_br": f"semana de {_fmt_date(wk)}"}
                                  for wk, tk, side, n, v in clu[:5]]
                                  + ([{"more": len(clu) - 5}]
                                     if len(clu) > 5 else []),
                    })
            except Exception:
                pass
            if pay_in[:5]:
                groups.append({
                    "flag": "💰", "title": "Últimos proventos",
                    "note": "dia de pagamento",
                    # [v2.2.0.2] the user's report ("GRND3 R$ 0,060001"):
                    # the per-share DPA carried SIX decimals of float
                    # artifact — the read is now 2 decimals (4 when the
                    # value is under R$ 0,10, the real sub-centavo
                    # rates) with the trailing zeros trimmed, and the
                    # value wears the DPA ladder's own color chip.
                    "items": [{"code": tk,
                               "value_br": _dpa_digest_br(float(r)),
                               "chip": _dpa_chip_for(float(r)),
                               "due_br": _fmt_date(pd_)}
                              for pd_, tk, r, _t in pay_in[:5]]
                              + ([{"more": len(pay_in) - 5}]
                                 if len(pay_in) > 5 else []),
                })
            if upcoming[:5]:
                groups.append({
                    "flag": "📅", "title": "Próximos proventos",
                    "note": "dia data ex",
                    "items": [{"code": tk,
                               "value_br": _dpa_digest_br(float(r)),
                               "chip": _dpa_chip_for(float(r)),
                               # the item's own date IS the data ex (the
                               # TRUE ex — "—" when the calendar can't
                               # resolve it yet, the same honest read
                               # the 📅 widget's column owns)
                               "due_br": (_fmt_date(dx) if dx else "—")}
                              for dx, ex, pd_, tk, r, _t in upcoming[:5]]
                              + ([{"more": len(upcoming) - 5}]
                                 if len(upcoming) > 5 else []),
                })

        # 2) corporate events PROCESSED in the ledger since the stamp
        if since:
            try:
                from webui.services.portfolio import portfolio_service
                psnap = portfolio_service()._snapshot()
                corps = []
                # [v2.1.13.1] openai P2 — SAME-DAY CONSISTENCY: the
                # proventos walks read ``since <= date`` while the corp
                # events read ``since < date`` — an event PROCESSED on
                # the visit's own day could be missed forever (the next
                # visit's stamp already moved past it). Every group now
                # uses the SAME day-granularity rule: dated ON or after
                # the last visit's day shows (a same-day repeat is the
                # honest cost of date-only stamps — the alternative was
                # losing the event entirely).
                for t in psnap.get("txs") or []:
                    d = str(t.get("date") or "")[:10]
                    if (t.get("type") == "corp" and d
                            and since <= d <= today):
                        tk = str(t.get("ticker") or "")
                        act = str((t.get("meta") or {}).get("action")
                                  or t.get("action") or "")
                        factor = (t.get("meta") or {}).get("factor")
                        corps.append((d, tk, act, factor))
                corps.sort(key=lambda x: (x[0], x[1]))
                if corps[:5]:
                    groups.append({
                        "flag": "🏢", "title": "Eventos corporativos",
                        "note": "processados no livro",
                        "items": [{"code": tk,
                                   "value_br": (act or "evento")
                                       + (f" ×{factor}" if factor else ""),
                                   "due_br": _fmt_date(d)}
                                  for d, tk, act, factor in corps[:5]]
                                  + ([{"more": len(corps) - 5}]
                                     if len(corps) > 5 else []),
                    })
            except Exception:
                pass

        # 3) the day's biggest movers (a DAY read, not since-visit)
        try:
            if snap and snap.get("status") == "ok":
                movers = []
                for r in snap.get("symbols") or []:
                    try:
                        c = float(r.get("close") or 0)
                        p = float(r.get("prev_close") or 0)
                    except (TypeError, ValueError):
                        continue
                    if c <= 0 or p <= 0:
                        continue
                    if abs(c / p - 1.0) <= 1e-9:
                        continue        # a no-move is not a mover
                    movers.append((abs(c / p - 1.0), c / p - 1.0,
                                    str(r.get("ticker") or "")))
                movers.sort(reverse=True)
                # [v2.2.0.2] THE ASSET-KIND FILTER (the user's ask: "it
                # keeps showing me things with 11 ending like RZNE11 …
                # add a config to select what kind of asset to show"):
                # the kinds ride painel.digest_types (⚙️ Gerenciar
                # Painel → 🕰️ O que mudou; default = everything) and
                # the mover row classifies by the snapshot's own
                # bdi_code first (Ação 2 · FII 12 · ETF 14 · BDR
                # 34-36), the ticker's ending digits as the fallback.
                try:
                    _kinds = set((settings_service().get(
                        "painel.digest_types") or [])
                        or _DIGEST_KINDS)
                except Exception:
                    _kinds = set(_DIGEST_KINDS)
                movers = [m for m in movers
                          if _digest_kind(m[2], _bdi_of(snap, m[2]))
                          in _kinds]
                # [v2.2.1.6] the user's ask — the TWO ENDS of the day:
                # the old read showed only the 3 biggest ABSOLUTE moves
                # (three gainers on a green day = half the story). The
                # digest now carries BOTH the 3 HIGHEST (greatest
                # positive variation) and the 3 LOWEST (greatest
                # negative) — two groups, one per end, each with the
                # same "variação vs fechamento anterior" note.
                _ups = sorted((m for m in movers if m[1] > 0),
                               key=lambda m: (-m[1], m[2]))[:3]
                _downs = sorted((m for m in movers if m[1] < 0),
                                key=lambda m: (m[1], m[2]))[:3]
                if _ups:
                    groups.append({
                        "flag": "📈", "title": "Os maiores do dia — alta",
                        "note": "variação vs fechamento anterior",
                        "items": [{"code": tk,
                                   "kind": _digest_kind(
                                       tk, _bdi_of(snap, tk)),
                                   "value_br": fmt_pct(var),
                                   "due_br": ""}
                                  for _a, var, tk in _ups],
                    })
                if _downs:
                    groups.append({
                        "flag": "📉", "title": "Os maiores do dia — baixa",
                        "note": "variação vs fechamento anterior",
                        "items": [{"code": tk,
                                   "kind": _digest_kind(
                                       tk, _bdi_of(snap, tk)),
                                   "value_br": fmt_pct(var),
                                   "due_br": ""}
                                  for _a, var, tk in _downs],
                    })
        except Exception:
            pass

        out: dict[str, Any] = {"since": stamp, "generated": now_iso,
                              "groups": groups}
        # [v2.2.1.15] openai 4 — the degraded digest reads its note
        # (the held-tickers read failed; what follows is what the box
        # COULD read on its own — never a clean-looking empty book).
        if held_failed:
            out["degraded_book"] = True
        if first:
            out["first"] = True
        try:
            settings_service().update(
                {"painel.last_visit": now_iso})
        except Exception:
            pass
        return out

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
        [v2.2.0.9] G18 …and so does a DATA-ROOT switch (the resolved
        root rides the signature via _data_root_key — the payload is
        the root's own data, never the previous root's until expiry).
        """
        with self._lock:
            current = (_card_rows(), _cache_ttl(),
                       tuple(_ticker_kpis()), tuple(_cards_setting()),
                       tuple(_kpis_setting()),
                       json.dumps(_layout_setting(),
                                  sort_keys=True, ensure_ascii=False),
                       # [v2.2.0.9] G18 — the resolved data root joins
                       # the signature (appended — current[1] stays the
                       # TTL): a root switch is a different payload,
                       # never a memo hit from the previous root.
                       _data_root_key())
            if (self._cache is not None
                    and current == self._cache_settings
                    and time.monotonic() - self._cached_at < current[1]):
                # [v2.1.13] the digest rides EVERY answer (fresh per
                # request — the memo-hit path included; see the note by
                # the miss path)
                try:
                    fresh = dict(self._cache)
                    fresh["digest"] = self._digest(_market_snapshot())
                    return fresh
                except Exception:
                    return self._cache
            payload = self._compute()
            self._cache = payload
            self._cached_at = time.monotonic()
            self._cache_settings = current
            # [v2.1.13] the what-changed digest is computed OUTSIDE the
            # memo: fresh per REQUEST (the "since" is the previous
            # visit's stamp — THIS request's read rewrites it, so the
            # next diff is vs now); the rest of the payload stays cached.
            try:
                fresh = dict(payload)
                fresh["digest"] = self._digest(_market_snapshot())
                return fresh
            except Exception:
                return payload

    def bust(self) -> None:
        """[v2.1.1 · the ratio rework] Drop the memo NOW — the DARF
        registry's own toggle (the ⚠️ card's ✓ marcar pago) changes
        what the card shows; the next request recomputes instead of
        serving the stale cached card for the TTL's remainder."""
        with self._lock:
            self._cache = None

    @staticmethod
    def _resolve_layout() -> tuple[list[dict[str, Any]], list[str],
                                    list[str], list[str], list[str]]:
        """[v2.1.13.1] The saved-or-seeded flat layout + its four
        per-section slices — the resolution BOTH the full grid build
        and the lightweight layout_payload() share (a saved layout's
        unknown ids drop at resolve; a missing one seeds from the
        legacy lists — see _compute's own note).

        [v2.1.15.6] THE ⭐ FAMILY JOINS THE RESOLVER (openai P1 #2 /
        deepseek #3 — the round's own headline bug): the known set was
        built from macro:/ticker:/ranking:/alert: only, so every saved
        star:{account_id} entry DROPPED here — the ⚙️ box saved the
        card and the grid never rendered it ("after selecting the
        ones i wanted, it wasnt added to the grid"). The star slice
        validates against the accounts that carry the ⭐ (the carteira
        page's own ☆→⭐ toggle — the user's rule: "i just want the
        carteiras with ⭐"): an account that lost its ⭐ or was deleted
        drops here, never a phantom card."""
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
                                  for k, _t in _all_alert_keys())]
            star_ids: set[str] = set()
            try:
                from webui.services.portfolio import (
                    portfolio_service as _psvc,
                )
                _psnap = _psvc()._snapshot()
                star_ids = {a["id"] for a in _psnap.get("accounts", [])
                            if a.get("watch")}
            except Exception:
                star_ids = set()
            star_keys = [e["id"][len("star:"):]
                         for e in layout_stored
                         if e["id"].startswith("star:")
                         and e["id"][len("star:"):] in star_ids]
            known = ({f"macro:{k}" for k in macro_keys}
                     | {f"ticker:{t}" for t in ticker_ids}
                     | {f"ranking:{k}" for k in card_keys}
                     | {f"alert:{k}" for k in alert_keys}
                     | {f"star:{k}" for k in star_keys})
            layout = [dict(e) for e in layout_stored if e["id"] in known]
            return layout, macro_keys, ticker_ids, card_keys, alert_keys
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
        return layout, macro_keys, ticker_ids, card_keys, alert_keys

    @staticmethod
    def layout_payload() -> dict[str, Any]:
        """[v2.1.13.1] The ⚙️ Gerenciar Painel box's OWN lightweight
        payload — the three catalogs + the resolved layout, NOTHING
        else.

        The v2.1.13 stall report's other half: the box's loadState()
        borrowed the FULL /api/webui/home payload for its catalogs
        (window._homeData, or a cold fetch when the pane hadn't
        answered yet), so a stuck home build hung the ⚙️ box itself at
        "Carregando configurações…" — the ONE screen that could have
        disabled the offending card. This read answers in
        settings-read time: no quotes, no card bodies, no proventos
        walks — the ⚙️ box ALWAYS opens, stall or no stall."""
        layout, _mk, _tk, _ck, _ak = HomeService._resolve_layout()
        return {
            "status": "ok",
            "kpi_catalog": [{"key": k, "title": t,
                             "category": _KPI_CATEGORY.get(k, "")}
                            for k, t in _KPI_CATALOG],
            "card_catalog": [{"key": k, "title": t}
                             for k, t in _CARD_CATALOG],
            "alert_catalog": [{"key": k, "title": t}
                              for k, t in _ALERT_CATALOG],
            # [v2.2.1.12] the 💼 CARTEIRA family's own catalog (the
            # manager's new subtab lists the five carteira widgets).
            "cart_catalog": [{"key": k, "title": t}
                             for k, t in _CART_CATALOG],
            # [v2.1.15.5] the ⭐ Carteiras catalog — the ⚙️ box's own
            # section reads it here too (a local store read: the box
            # ALWAYS opens, stall or no stall — the payload's own
            # contract).
            "star_catalog": HomeService._star_catalog(),
            "layout": layout,
            # [v2.2.0.6] the section icons (the manager's tabs + the
            # page's own headers — one edit, both places)
            "icons": _icons_setting(),
        }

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
        # [v2.1.13.1] the resolution moved to _resolve_layout() (the
        # lightweight ⚙️ payload shares it verbatim).
        layout, macro_keys, ticker_ids, card_keys, alert_keys = \
            self._resolve_layout()

        # [v2.1.0] the BCB/DDM sync-stamp line is GONE from the Painel
        # (the user's report: "no need for that here") — the freshness
        # reads live on the Sincronização page + the sync box at the
        # bottom; the live chain's own degradation note stays.
        # [v2.2.1.16] THE USER'S MACRO WIDGET — the ⚠️Avisos family's
        # curated twelve ride the SAME _kpis pass as the individual
        # cards (ONE read of each family DB; the widget's keys join
        # the call even when the user's own KPIs don't include them —
        # the widget is independent of the individual visibility,
        # exactly the coexistence the user asked for). The payload's
        # kpis list then carries the union; the layout's macro:*
        # slice still picks which individual cards render (the
        # extras never layout), and the widget builder reads the
        # stashed slice below.
        _widget_extra = [k for k in _MACRO_WIDGET_KEYS
                         if k not in macro_keys]
        kpis, kpis_note, _kpis_freshness, kpis_live_note = self._kpis(
            macro_keys + _widget_extra)
        _WIDGET_KPIS[:] = [
            k for k in kpis if k.get("key") in _MACRO_WIDGET_KEY_SET]
        snap = _market_snapshot()          # ONE call — quotes + rankings
        # [v2.1.15.3] THE INDEX CONSTITUENTS JOIN THE LIVE POOL (the
        # user's ask: "even though IBOV Top 10 and SMLL Top 10 cant be
        # calculated with LIVE quotes, the tickers in those can have
        # their prices updated LIVE") — the 📈 cards' own Top 10 names
        # ride the candidate list at PRIORITY (right after the 📊 ticker
        # KPIs). The local b3-index query is a cheap SQLite read.
        index_ids: list[str] = []
        for code in ("IBOV", "SMLL"):
            if code.lower() not in card_keys:
                continue          # the card is off — its pool is not read
            try:
                data = _query_index(code)
            except Exception:
                data = {"status": "error"}
            if data.get("status") == "ok":
                for c in data.get("constituents", [])[:_card_rows()]:
                    tk = str(c.get("ticker") or "").strip().upper()
                    if tk and tk not in index_ids:
                        index_ids.append(tk)
        # [v2.1.15.2] THE B3 LIVE OVERLAY — fetch live quotes for the
        # Painel's candidate tickers (the user's ticker_kpis list + the
        # index constituents + the per-universe mover/volume/negócios
        # pools) and overlay them over the cotahist snapshot. The
        # ranking cards then re-rank the altas/baixas by LIVE variation
        # and every displayed price goes live; volumes/negócios keep the
        # cotahist ranking (the live chain carries no volume/trade_count)
        # but the shown price is live. A blocked chain degrades to the
        # cotahist EOD (the honest fallback — the cards never blank).
        # [v2.1.15.3] the walk rides its OWN 8s budget + the 150s memo
        # (deepseek 1 / mistral F3) and the candidate ORDER is preserved
        # (openai F2 — the displayed cards own the head of the budget).
        # [v2.1.15.5] THE ⭐ CARTEIRAS FAMILY — the starred accounts'
        # own held tickers join the live candidate pool at PRIORITY
        # (right after the configured ticker KPIs: the user's own
        # money reads live prices first, never behind the rank pools).
        star_keys = [e["id"][len("star:"):] for e in layout
                     if e["id"].startswith("star:")]
        star_pool: list[str] = []
        if star_keys:
            try:
                from webui.services.portfolio import (
                    portfolio_service as _psvc,
                )
                _psnap = _psvc()._snapshot()
                _acc_ids = {a["id"] for a in _psnap.get("accounts", [])}
                for aid in star_keys:
                    if aid not in _acc_ids:
                        continue    # a deleted account — no pool, no card
                    _atxs = [t for t in _psnap.get("txs", [])
                             if t.get("account_id") == aid]
                    if not _atxs:
                        continue
                    _raw, _ = _psvc()._replay_for(
                        aid, _atxs, rev=_psnap["rev"])
                    for tk, pos in (_raw or {}).items():
                        if abs(pos.get("qty", 0.0)) > 1e-9:
                            star_pool.append(str(tk).strip().upper())
            except Exception:
                star_pool = []
        live_cands = self._live_candidates(snap, ticker_ids, index_ids,
                                           star_ids=star_pool)
        live_map = self._fetch_b3_live(live_cands)
        snap = self._live_overlay_snap(snap, live_map)
        live_count = len(live_map)
        quotes = self._quotes(snap)
        ticker_cards = self._ticker_cards(quotes, ticker_ids, live_map)

        # [v1.28.3] home.cards owns WHICH ranking boxes render and in
        # what ORDER (the ⚙️ Gerenciar Painel box; unknown keys dropped
        # at read). The two b3-index cards build on demand; the six
        # cotahist cards come from the one _ranking_cards() pass — both
        # wrapped as zero-arg callables so the loop below is uniform.
        # [v2.1.0] the card_keys order is the GRID's ranking order (the
        # layout's ranking:* slice) when a layout is saved.
        # [v2.1.15.2] the ranking cards carry the live_count so the
        # subtitle can disclose how many tickers went live this refresh.
        # [v2.1.15.4] F4 (openai P3) — the global count no longer feeds
        # the subtitle (each card owns its N/M read); live_map rides
        # the INDEX cards now too (openai F3 — a constituent the
        # snapshot missed falls back to its own live row instead of
        # discarding a quote the walk had earned).
        rank = {c["key"]: (lambda c=c: c)
                for c in self._ranking_cards(snap, live_count)}
        builders: dict[str, Any] = {
            "ibov": lambda: self._index_card("IBOV", "IBOV · Top 10",
                                             quotes, live_map),
            "smll": lambda: self._index_card("SMLL", "SMLL · Top 10",
                                             quotes, live_map),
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

        # [v2.1.13] the what-changed digest rides the payload (the
        # top-of-page box — computed against the previous visit's stamp,
        # which THIS build rewrites: the next diff is vs now)
        out: dict[str, Any] = {
            "status": "ok", "kpis": kpis,
                               "kpi_catalog": [{"key": k, "title": t,
                                                "category": _KPI_CATEGORY.get(k, "")}
                                               for k, t in _KPI_CATALOG],
                               "ticker_cards": ticker_cards,
                               "cards": cards,
                               # [v2.1.15.5] the ⭐ family's own slice
                               # (renderHome keys them star:{id}).
                               "star_cards": (self._star_cards(
                                   star_keys, quotes, live_map,
                                   session_date=snap.get("session_date")
                                   or "")
                                   if star_keys else []),
                               "star_catalog": self._star_catalog(),
                               "card_catalog": [{"key": k, "title": t}
                                                for k, t in _CARD_CATALOG],
                               # [v2.1.0] THE GRID — the resolved flat
                               # layout + the alert family's cards +
                               # the catalog (the ⚙️ box's ⚠️ section).
                               "layout": layout,
                               "alert_cards": alert_cards,
                               "alert_catalog": [{"key": k, "title": t}
                                                  for k, t in _ALERT_CATALOG],
                               # [v2.2.1.12] the 💼 carteira family's
                               # own catalog rides the grid payload too.
                               "cart_catalog": [{"key": k, "title": t}
                                                 for k, t in _CART_CATALOG],
                               # [v2.2.0.6] the section icons (the
                               # manager's tabs + the page's own family
                               # headers read ONE vocabulary)
                               "icons": _icons_setting()}
        if kpis_note:
            out["kpis_note"] = kpis_note
        if kpis_live_note:
            # [v2.0.18] the live chain's own degradation line (rides
            # beside kpis_note — one names the SYNC sources, this one
            # the LIVE chain)
            out["kpis_live_note"] = kpis_live_note
        return out
