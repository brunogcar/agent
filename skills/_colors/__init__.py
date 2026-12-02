"""skills/_colors -- Modular color-scheme package for dashboard UIs.

Re-exports the per-domain coloring modules (price, dpa) so callers can do:

    from skills._colors import price_range_color, dpa_range_color

or import directly from the submodules:

    from skills._colors.price import price_range_color, ALL_RANGES as PRICE_RANGES
    from skills._colors.dpa   import dpa_range_color,   ALL_RANGES as DPA_RANGES

Each submodule owns its own range table + helpers; this __init__ just stitches
them together. Imports are wrapped in try/except so a broken / missing
submodule doesn't break the whole package import (e.g. during partial
installs or unit-test isolation).
"""
from __future__ import annotations

# Re-export the price color scheme (skills/_colors/price.py).
try:
    from skills._colors.price import (
        price_range_color,
        price_range_label,
        price_distribution,
        ALL_RANGES as PRICE_RANGES,
    )
except ImportError:  # pragma: no cover -- defensive: partial install / test isolation
    price_range_color = None  # type: ignore[assignment]
    price_range_label = None  # type: ignore[assignment]
    price_distribution = None  # type: ignore[assignment]
    PRICE_RANGES = []  # type: ignore[assignment]

# Re-export the DPA color scheme (skills/_colors/dpa.py).
try:
    from skills._colors.dpa import (
        dpa_range_color,
        dpa_range_label,
        dpa_distribution,
        ALL_RANGES as DPA_RANGES,
    )
except ImportError:  # pragma: no cover -- defensive: partial install / test isolation
    dpa_range_color = None  # type: ignore[assignment]
    dpa_range_label = None  # type: ignore[assignment]
    dpa_distribution = None  # type: ignore[assignment]
    DPA_RANGES = []  # type: ignore[assignment]

# [v1.28.6] Re-export the VOCABULARY color schemes (skills/_colors/
# vocab.py) — the single home of every value-vocabulary → pill-color
# mapping (insiders cargo/tipo/ativo, ticker endings, ISIN types).
try:
    from skills._colors.vocab import (
        CARGO_COLORS, TIPO_COLORS, ATIVO_COLORS,
        TICKER_SUFFIX_COLORS, TICKER_SUFFIX_LABELS,
        ISIN_TYPE_COLORS, ISIN_TYPE_LABELS,
        cargo_color, tipo_color, ativo_color,
        ticker_suffix, ticker_suffix_color, ticker_suffix_label,
        isin_type, isin_type_color, isin_type_label,
    )
except ImportError:  # pragma: no cover -- defensive: partial install / test isolation
    cargo_color = tipo_color = ativo_color = None  # type: ignore[assignment]
    ticker_suffix_color = ticker_suffix_label = None  # type: ignore[assignment]
    isin_type_color = isin_type_label = None  # type: ignore[assignment]
    CARGO_COLORS = TIPO_COLORS = ATIVO_COLORS = {}  # type: ignore[assignment]
    TICKER_SUFFIX_COLORS = TICKER_SUFFIX_LABELS = {}  # type: ignore[assignment]
    ISIN_TYPE_COLORS = ISIN_TYPE_LABELS = {}  # type: ignore[assignment]
    ticker_suffix = isin_type = None  # type: ignore[assignment]

# [v1.28.6 fix 1] Re-export the PROVENTOS event-type scheme (the user's
# Google-Sheets pastels — solid backgrounds, dark text) and the EVENTOS
# corporate-action scheme (dark backgrounds, white text).
try:
    from skills._colors.proventos import (
        provento_colors, provento_color, provento_color_inline,
    )
except ImportError:  # pragma: no cover -- defensive
    provento_colors = provento_color = provento_color_inline = None  # type: ignore[assignment]

try:
    from skills._colors.eventos import evento_color, evento_colors
except ImportError:  # pragma: no cover -- defensive
    evento_color = evento_colors = None

# [WebUI v2.0.3] Re-export the MULTIPLES family ladders (skills/_colors/
# multiples.py — the five uploaded sheets: P/L+PSR, the P/VP family, the
# EBIT/EBITDA family, DL/EBIT·DL/EBITDA, LPA) + the key router the
# services ride (multiples_chip / growth_chip).
try:
    from skills._colors.multiples import (
        pl_psr_range_color, pvp_range_color, ebit_ebitda_range_color,
        dl_ebitda_range_color, lpa_range_color,
        ev_sales_range_color, ev_fcf_range_color,
        scheme_for_key, is_growth_key,
        multiples_range_color, multiples_chip,
        growth_range_color, growth_chip,
    )
except ImportError:  # pragma: no cover -- defensive
    pl_psr_range_color = pvp_range_color = None  # type: ignore[assignment]
    ebit_ebitda_range_color = dl_ebitda_range_color = None  # type: ignore[assignment]
    lpa_range_color = None  # type: ignore[assignment]
    ev_sales_range_color = ev_fcf_range_color = None  # type: ignore[assignment]
    scheme_for_key = is_growth_key = None  # type: ignore[assignment]
    multiples_range_color = multiples_chip = None  # type: ignore[assignment]
    growth_range_color = growth_chip = None  # type: ignore[assignment]

# [WebUI v2.0.4] Re-export the LIQUIDITY ladder (skills/_colors/
# liquidity.py — upload/liquidez corrente- liquide imediata.png, the
# 4-band sheet covering Liquidez Corrente + Imediata + Seca).
try:
    from skills._colors.liquidity import (
        liquidity_range_color, liquidity_range_label,
        liquidity_distribution, liquidity_chip, LIQUIDITY_KEYS,
    )
except ImportError:  # pragma: no cover -- defensive
    liquidity_range_color = liquidity_range_label = None  # type: ignore[assignment]
    liquidity_distribution = liquidity_chip = None  # type: ignore[assignment]
    LIQUIDITY_KEYS = set()  # type: ignore[assignment]

# [WebUI v2.0.5] Re-export the PER-SHARE R$ ladders (skills/_colors/
# pershare.py — the Per-share Values (R$) table's Valor column:
# RBPA · CGPA (the p_capital_giro.png hill, verbatim) · DBPA · APA ·
# PPA — note the router reads the TRUE per-share R$ value, never the
# P/ multiple the same keys carry in the ratios dict).
try:
    from skills._colors.pershare import (
        rbpa_ps_range_color, cgpa_ps_range_color, dbpa_ps_range_color,
        apa_ps_range_color, ppa_ps_range_color,
        pershare_range_color, pershare_chip, PERSHARE_KEYS,
    )
except ImportError:  # pragma: no cover -- defensive
    rbpa_ps_range_color = cgpa_ps_range_color = dbpa_ps_range_color = None  # type: ignore[assignment]
    apa_ps_range_color = ppa_ps_range_color = None  # type: ignore[assignment]
    pershare_range_color = pershare_chip = None  # type: ignore[assignment]
    PERSHARE_KEYS = set()  # type: ignore[assignment]

# [WebUI v2.0.5] Re-export the LEVERAGE + MARKET-RISK ladders (skills/
# _colors/leverage.py — Dívida/PL · FCO/Dívida · Multiplicador de
# Alavancagem · Cobertura de Juros + COE · Beta, the spotted siblings).
try:
    from skills._colors.leverage import (
        debt_equity_range_color, cash_flow_to_debt_range_color,
        financial_leverage_range_color, interest_coverage_range_color,
        coe_range_color, beta_range_color,
        leverage_range_color, leverage_chip, LEVERAGE_KEYS,
    )
except ImportError:  # pragma: no cover -- defensive
    debt_equity_range_color = cash_flow_to_debt_range_color = None  # type: ignore[assignment]
    financial_leverage_range_color = interest_coverage_range_color = None  # type: ignore[assignment]
    coe_range_color = beta_range_color = None  # type: ignore[assignment]
    leverage_range_color = leverage_chip = None  # type: ignore[assignment]
    LEVERAGE_KEYS = set()  # type: ignore[assignment]

# [WebUI v2.0.5] Re-export the EFFICIENCY ladders (skills/_colors/
# efficiency.py — the Índices de Eficiência table's Giros + CapEx/
# Receita, each on its metric's own registry note).
try:
    from skills._colors.efficiency import (
        asset_turnover_range_color, inventory_turnover_range_color,
        receivables_turnover_range_color, fixed_asset_turnover_range_color,
        capex_revenue_range_color,
        efficiency_range_color, efficiency_chip, EFFICIENCY_KEYS,
    )
except ImportError:  # pragma: no cover -- defensive
    asset_turnover_range_color = inventory_turnover_range_color = None  # type: ignore[assignment]
    receivables_turnover_range_color = fixed_asset_turnover_range_color = None  # type: ignore[assignment]
    capex_revenue_range_color = None  # type: ignore[assignment]
    efficiency_range_color = efficiency_chip = None  # type: ignore[assignment]
    EFFICIENCY_KEYS = set()  # type: ignore[assignment]
# [WebUI v2.0.7] Re-export the MACRO family ladders — INFLAÇÃO (skills/
# _colors/inflation.py — the two uploaded sheets: monthly variation +
# accumulated 12m, every 12m edge exactly 12x the monthly one, so a
# YTD at ANY month depth reads its own pace), JUROS (skills/_colors/
# juros.py — the accumulated sheet's edges reading Selic/Meta Selic/CDI
# RATE LEVELS as policy stance), POUPANÇA (skills/_colors/poupanca.py
# — its OWN monotonic-up ladder: yield is income, higher is better —
# the inflation semantics would read it backwards).
try:
    from skills._colors.inflation import (
        inflation_mes_range_color, inflation_mes_range_label,
        inflation_mes_distribution,
        inflation_acum_range_color, inflation_acum_range_label,
        inflation_acum_distribution,
    )
except ImportError:  # pragma: no cover -- defensive
    inflation_mes_range_color = inflation_mes_range_label = None  # type: ignore[assignment]
    inflation_mes_distribution = None  # type: ignore[assignment]
    inflation_acum_range_color = inflation_acum_range_label = None  # type: ignore[assignment]
    inflation_acum_distribution = None  # type: ignore[assignment]

try:
    from skills._colors.juros import (
        juros_range_color, juros_range_label, juros_distribution,
    )
except ImportError:  # pragma: no cover -- defensive
    juros_range_color = juros_range_label = None  # type: ignore[assignment]
    juros_distribution = None  # type: ignore[assignment]

try:
    from skills._colors.poupanca import (
        poupanca_mes_range_color, poupanca_mes_range_label,
        poupanca_mes_distribution,
        poupanca_acum_range_color, poupanca_acum_range_label,
        poupanca_acum_distribution,
    )
except ImportError:  # pragma: no cover -- defensive
    poupanca_mes_range_color = poupanca_mes_range_label = None  # type: ignore[assignment]
    poupanca_mes_distribution = None  # type: ignore[assignment]
    poupanca_acum_range_color = poupanca_acum_range_label = None  # type: ignore[assignment]
    poupanca_acum_distribution = None  # type: ignore[assignment]


__all__ = [
    # price color scheme
    "price_range_color",
    "price_range_label",
    "price_distribution",
    "PRICE_RANGES",
    # dpa color scheme
    "dpa_range_color",
    "dpa_range_label",
    "dpa_distribution",
    "DPA_RANGES",
    # [v1.28.6] vocabulary color schemes
    "CARGO_COLORS", "TIPO_COLORS", "ATIVO_COLORS",
    "TICKER_SUFFIX_COLORS", "TICKER_SUFFIX_LABELS",
    "ISIN_TYPE_COLORS", "ISIN_TYPE_LABELS",
    "cargo_color", "tipo_color", "ativo_color",
    "ticker_suffix", "ticker_suffix_color", "ticker_suffix_label",
    "isin_type", "isin_type_color", "isin_type_label",
    # [v1.28.6 fix 1] proventos + eventos schemes
    "provento_colors", "provento_color", "provento_color_inline",
    "evento_color", "evento_colors",
    # [WebUI v2.0.3] multiples family ladders + the key router
    "pl_psr_range_color", "pvp_range_color", "ebit_ebitda_range_color",
    "dl_ebitda_range_color", "lpa_range_color",
    "ev_sales_range_color", "ev_fcf_range_color",
    "scheme_for_key", "is_growth_key",
    "multiples_range_color", "multiples_chip",
    "growth_range_color", "growth_chip",
    # [WebUI v2.0.4] the liquidity ladder
    "liquidity_range_color", "liquidity_range_label",
    "liquidity_distribution", "liquidity_chip", "LIQUIDITY_KEYS",
    # [WebUI v2.0.5] the per-share R$ ladders + router
    "rbpa_ps_range_color", "cgpa_ps_range_color", "dbpa_ps_range_color",
    "apa_ps_range_color", "ppa_ps_range_color",
    "pershare_range_color", "pershare_chip", "PERSHARE_KEYS",
    # [WebUI v2.0.5] the leverage + market-risk ladders + router
    "debt_equity_range_color", "cash_flow_to_debt_range_color",
    "financial_leverage_range_color", "interest_coverage_range_color",
    "coe_range_color", "beta_range_color",
    "leverage_range_color", "leverage_chip", "LEVERAGE_KEYS",
    # [WebUI v2.0.5] the efficiency ladders + router
    "asset_turnover_range_color", "inventory_turnover_range_color",
    "receivables_turnover_range_color", "fixed_asset_turnover_range_color",
    "capex_revenue_range_color",
    "efficiency_range_color", "efficiency_chip", "EFFICIENCY_KEYS",
    # [WebUI v2.0.7] the macro family ladders (inflação + juros + poupança)
    "inflation_mes_range_color", "inflation_mes_range_label",
    "inflation_mes_distribution",
    "inflation_acum_range_color", "inflation_acum_range_label",
    "inflation_acum_distribution",
    "juros_range_color", "juros_range_label", "juros_distribution",
    "poupanca_mes_range_color", "poupanca_mes_range_label",
    "poupanca_mes_distribution",
    "poupanca_acum_range_color", "poupanca_acum_range_label",
    "poupanca_acum_distribution",
]
