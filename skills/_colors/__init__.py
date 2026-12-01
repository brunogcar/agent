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
        scheme_for_key, is_growth_key,
        multiples_range_color, multiples_chip,
        growth_range_color, growth_chip,
    )
except ImportError:  # pragma: no cover -- defensive
    pl_psr_range_color = pvp_range_color = None  # type: ignore[assignment]
    ebit_ebitda_range_color = dl_ebitda_range_color = None  # type: ignore[assignment]
    lpa_range_color = None  # type: ignore[assignment]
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
    "scheme_for_key", "is_growth_key",
    "multiples_range_color", "multiples_chip",
    "growth_range_color", "growth_chip",
    # [WebUI v2.0.4] the liquidity ladder
    "liquidity_range_color", "liquidity_range_label",
    "liquidity_distribution", "liquidity_chip", "LIQUIDITY_KEYS",
]
