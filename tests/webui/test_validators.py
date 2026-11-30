"""tests/webui/test_validators.py — the webui validators (the input
boundaries the forms and the API share).

  1. THE TICKER REGEX — ONE ticker definition (moved verbatim from the
     engine suite, where it was scenario 7): B3's own paper (B3SA3) and
     BDRs (A1MD34) pass — a digit in the stem is legal B3 symbology.
     The pattern is a STRICT SUPERSET of the old letters-only one (the
     price of B3SA3/A1MD34): option-shaped strings like PETRF274 also
     match — they never get a quote, so they degrade to "—" rows; no
     data path cares. Junk is still rejected, and the SERVICE
     normalizes case before matching.
  2. THE REGEX FAMILY (the v1.28.6 B3SA3 round, moved verbatim from
     the v1.28.6 suite) — the three layers that had to widen together:
     the bridge's lookup gate, the cotahist quote universe (options
     stay out), and valuation's validate_ticker.

Run:  python -m pytest tests/webui/test_validators.py -v
"""
from __future__ import annotations

import pytest

from tests.webui.conftest import _seed, _tx  # noqa: F401


# ── 1. The ticker regex — ONE ticker definition (B3SA3, BDRs, options) ───────

def test_ticker_regex(svc):
    """B3's own paper (B3SA3) and BDRs (A1MD34) pass — a digit in the
    stem is legal B3 symbology. The pattern is a STRICT SUPERSET of the
    old letters-only one (the price of B3SA3/A1MD34): option-shaped
    strings like PETRF274 also match — they never get a quote, so they
    degrade to "—" rows; no data path cares. Junk is still rejected,
    and the SERVICE normalizes case before matching."""
    from webui.validators import TICKER_RE
    for good in ("PETR4", "B3SA3", "VALE3", "BOVA11", "A1MD34", "POMO4"):
        assert TICKER_RE.match(good), good
    for bad in ("PETR", "PETR41A ", "A-BCD1", "", "PETRF27442"):
        assert not TICKER_RE.match(bad), bad

    _, aid = _seed(svc)
    assert _tx(svc, aid, ticker="B3SA3", quantity=10, price=10.0)["ok"]
    # Lowercase normalizes to the canonical form (never a distinct book).
    assert _tx(svc, aid, ticker="petr4", quantity=10, price=10.0)["ok"]
    assert svc._snapshot()["txs"][1]["ticker"] == "PETR4"
    # Option-shaped strings pass the boundary (strict superset) and
    # simply carry no quote — documented behavior, not a rejection.
    assert _tx(svc, aid, ticker="PETRF274", quantity=1, price=1.0)["ok"]
    p = svc.positions(f"account:{aid}")
    row = next(x for x in p["positions"] if x["ticker"] == "PETRF274")
    assert row["price"] is None            # no quote → "—" degradation


# ── The B3SA3 round (v1.28.6): the regex family accepts stem digits ─────────

def test_bridge_ticker_re_accepts_b3sa3():
    """The DFP/ITR/FRE/IPE lookup gate accepts stem digits — B3SA3 and
    BDRs resolve. The shape is the v1.22 validators' strict superset
    (option SYMBOLS are well-formed too — they simply never resolve to
    a company in FCA/CAD, the DBs' job); garbage is still rejected."""
    from data_sources.cvm._bridge import looks_like_ticker
    for tk in ("B3SA3", "A1MD34", "PETR4", "VALE3", "KLBN11", "AAPL34", "RANI3"):
        assert looks_like_ticker(tk), tk
    for bad in ("PETR", "IBOV", "", "PETR4!", "1234", "P#TR4"):
        assert not looks_like_ticker(bad), bad


def test_cotahist_symbol_re_accepts_b3sa3():
    """The quote universe (market_snapshot / quotes_for / 52w) keeps
    B3SA3 — the IBOV Top-10 price/% fix — while option series stay out
    (a 3+ digit run is an option strike: PETRF274)."""
    from data_sources.b3.cotahist.query_engine import _symbol_ok
    for tk in ("B3SA3", "A1MD34", "PETR4", "BOVA11", "KLBN11", "AAPL34"):
        assert _symbol_ok(tk), tk
    assert not _symbol_ok("PETRF274")   # option series stay out
    assert not _symbol_ok("VALEF102")
    assert not _symbol_ok("") and not _symbol_ok("IBOV")


def test_br_validator_accepts_b3sa3():
    """Valuation's validate_ticker — the 'Invalid ticker format: B3SA3'
    fix; a strict superset (everything accepted before still is)."""
    from core.br_validator import validate_ticker
    assert validate_ticker("B3SA3") == "B3SA3"
    assert validate_ticker("b3sa3") == "B3SA3"
    assert validate_ticker("A1MD34") == "A1MD34"
    for ok in ("PETR4", "VALE3", "KLBN11", "IBOV", "WINZ25", "DOLM25"):
        assert validate_ticker(ok) == ok
    for bad in ("", "P3TR4!", "P#TR4"):
        with pytest.raises(ValueError):
            validate_ticker(bad)


# ── the v1.28.12 i18n negotiation round (external review) ───────────────────

def test_negotiate_locale_honors_quality_weights():
    """[v1.28.12] "pt-BR;q=0.5, en-US;q=0.9" must pick en-US — the first
    ACCEPTABLE language is not the PREFERRED one (external review's
    finding: the old loop returned the first tag that matched any
    supported prefix, ignoring the q= weights entirely)."""
    from webui.i18n import negotiate_locale, SUPPORTED_LOCALES, DEFAULT_LOCALE
    # weights decide
    assert negotiate_locale(accept_header="pt-BR;q=0.5, en-US;q=0.9") \
        == "en-US"
    # equal weights keep the caller's order
    assert negotiate_locale(accept_header="en-US;q=0.9, pt-BR;q=0.9") \
        == "en-US"
    # no weights → 1.0 for everyone, list order wins
    assert negotiate_locale(accept_header="pt-BR,en-US") == "pt-BR"
    # q=0 is an explicit refusal — skipped, not preferred
    assert negotiate_locale(accept_header="pt-BR;q=0, en-US;q=0.3") \
        == "en-US"
    # garbage q= degrades to 1.0 (never a crash, never a preference)
    assert negotiate_locale(accept_header="pt-BR;q=nonsense") == "pt-BR"
    # nothing supported → default
    assert negotiate_locale(accept_header="fr-FR,de-DE") == DEFAULT_LOCALE
    # query > cookie > header, unchanged
    assert negotiate_locale(query_lang="en-US", cookie_lang="pt-BR",
                            accept_header="pt-BR") == "en-US"
    assert negotiate_locale(cookie_lang="pt-BR",
                            accept_header="en-US") == "pt-BR"
    assert DEFAULT_LOCALE in SUPPORTED_LOCALES
