"""tests/skills/cvm/calculations/test_shares_v2114.py — the [v2.1.14]
shares engine round (the Proventos numerical-integrity pass).

Pins the four changes the round shipped to engines/shares.py:
  1. ISSUED FIRST — capital_social's qtd_acoes_total beats the FREE-FLOAT
     circulating count (openai P0 3.1: LPA/VPA/payout/EV/market-cap
     divide by total ISSUED shares; the circulating count understates
     every one of those denominators by the free-float fraction);
  2. THE VERSAO GUARD — only the MAX(versao) row per data_referencia
     resolves (openai P1 3.2: a REAPRESENTED filing's superseded count
     never wins — the query_engine.py amendment rule, now mirrored here);
  3. THE CLASS LANE — share_class="on"/"pn" picks qtd_acoes_on/pn (the
     circulacao twins as fallback), never the issuer total (a class
     count is not the issuer count);
  4. THE UNIT GUARD unchanged — a …11 ticker still refuses (None beats
     a 3–5× overstated per-unit number).

Plus the public 3-arg API's own contract: the dispatcher keeps the
decorated TOTAL lane (the registry's at_fn) and the class lane never
poisons the total's cache slot.

Follows tests/data_sources/cvm/fre/test_fre_query.py's own synthetic-FRE
kit (fre/catalog.SCHEMA_SQL + a connect_fre monkeypatch) — no real
fre.db, no network.

Run:  AGENT_TEST_NO_DEPGUARD=1 python3 -m pytest \
      tests/skills/cvm/calculations/test_shares_v2114.py -v
"""

from __future__ import annotations

import sqlite3

import pytest

from data_sources.b3.dividends.catalog import SCHEMA_SQL as B3DIV_SCHEMA
from data_sources.cvm.fre.catalog import SCHEMA_SQL as FRE_SCHEMA

# The synthetic issuer — TST4 (PN) / TST3 (ON), one CNPJ, two classes.
_CNPJ = "11222333000181"
# The FRE-less issuer — the B3 company_info fallback's own test subject.
_CNPJ_B = "01234567000191"


def _fre_seed(conn: sqlite3.Connection) -> None:
    """The synthetic FRE rows every engine test below rides.

    capital_social (the ISSUED counts — [v2.1.14] the PRIMARY):
      2026-12-31 v1: ON 7bi · PN 5bi · total 12bi (the newest issued)
      2024-12-31 v1: ON 6bi · PN 4bi · total 10bi
      2023-12-31 v1: ON NULL · PN 3bi · total 9bi (the ON-less row — the
                     class lane must FALL THROUGH to the circulating twin)
      2022-12-31 v1: total 8bi (the SUPERSEDED amendment)
      2022-12-31 v2: total 9bi (the amended re-filing — the one that wins)
    distribuicao_capital (the FREE-FLOAT circulating counts — the
    [pre-v2.1.14] primary, now the FALLBACK):
      2024-12-31 v1: circ ON 3bi · PN 2bi · total 5bi
      2023-12-31 v1: circ ON 2bi · PN 1bi · total 3bi (the ON twin the
                     2023 class lane falls through to)
      2020-12-31 v1: circ ON 1bi · PN 1bi · total 2bi (older than every
                     capital_social row — the fallback's own test date)
    """
    cs = ("INSERT INTO capital_social (cnpj, id_documento, data_referencia, "
          "versao, nome_companhia, tipo_capital, valor_capital, "
          "qtd_acoes_on, qtd_acoes_pn, qtd_acoes_total, data_aprovacao) "
          "VALUES (?,?,?,?,?,?,?,?,?,?,?)")
    conn.execute(cs, (_CNPJ, 1001, "2026-12-31", 1, "TST S.A.", "Subscrito",
                      12e9, 7_000_000_000, 5_000_000_000, 12_000_000_000,
                      "2026-12-31"))
    conn.execute(cs, (_CNPJ, 1002, "2024-12-31", 1, "TST S.A.", "Subscrito",
                      10e9, 6_000_000_000, 4_000_000_000, 10_000_000_000,
                      "2024-12-31"))
    conn.execute(cs, (_CNPJ, 1003, "2023-12-31", 1, "TST S.A.", "Subscrito",
                      9e9, None, 3_000_000_000, 9_000_000_000, "2023-12-31"))
    # the amendment pair — v1 FIRST so a naive "latest row wins without
    # the versao guard" would serve the SUPERSEDED 8bi (the guard's pin)
    conn.execute(cs, (_CNPJ, 1004, "2022-12-31", 1, "TST S.A.", "Subscrito",
                      8e9, 5_000_000_000, 3_000_000_000, 8_000_000_000,
                      "2022-12-31"))
    conn.execute(cs, (_CNPJ, 1005, "2022-12-31", 2, "TST S.A.", "Subscrito",
                      9e9, 6_000_000_000, 3_000_000_000, 9_000_000_000,
                      "2022-12-31"))
    dc = ("INSERT INTO distribuicao_capital (cnpj, id_documento, "
          "data_referencia, versao, nome_companhia, pct_on_circulacao, "
          "pct_pn_circulacao, pct_total_circulacao, qtd_on_circulacao, "
          "qtd_pn_circulacao, qtd_total_circulacao, qtd_acionistas_pf, "
          "qtd_acionistas_pj, qtd_acionistas_inst, data_ultima_assembleia) "
          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    conn.execute(dc, (_CNPJ, 2001, "2024-12-31", 1, "TST S.A.", 30.0, 20.0,
                      50.0, 3_000_000_000, 2_000_000_000, 5_000_000_000,
                      12000, 50, 30, "2025-04-30"))
    conn.execute(dc, (_CNPJ, 2002, "2023-12-31", 1, "TST S.A.", 20.0, 10.0,
                      30.0, 2_000_000_000, 1_000_000_000, 3_000_000_000,
                      12000, 50, 30, "2024-04-30"))
    conn.execute(dc, (_CNPJ, 2003, "2020-12-31", 1, "TST S.A.", 10.0, 10.0,
                      20.0, 1_000_000_000, 1_000_000_000, 2_000_000_000,
                      12000, 50, 30, "2021-04-30"))
    conn.commit()


@pytest.fixture()
def fre_root(tmp_path, monkeypatch):
    """A synthetic fre.db + the bridge pinned to it (TST4/TST3 → the
    seeded CNPJ; B3FB4 → an FRE-less CNPJ) + NO B3 dividends fallback.

    The B3 catalog connect raises FileNotFoundError — the FRE answers
    alone here (the fallback's own test seeds its own db)."""
    db_path = tmp_path / "fre.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(FRE_SCHEMA)
    _fre_seed(conn)
    conn.close()

    def mock_connect_fre(read_only=True):
        if read_only:
            c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        else:
            c = sqlite3.connect(str(db_path))
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr("data_sources.cvm._db.connect_fre", mock_connect_fre)
    # the bridge: TST4/TST3 → the seeded issuer; B3FB4 → the FRE-less one
    tick_map = {"TST4": _CNPJ, "TST3": _CNPJ, "TST11": _CNPJ,
                "B3FB4": _CNPJ_B, "B3FB3": _CNPJ_B}
    monkeypatch.setattr(
        "data_sources.cvm._bridge._resolve_via_bridge",
        lambda t: (tick_map.get(str(t).strip().upper()), "0001"))

    import data_sources.b3.dividends.catalog as b3cat

    def _missing(read_only=True):
        raise FileNotFoundError("no b3 dividends.db")

    monkeypatch.setattr(b3cat, "connect", _missing)
    return db_path


# ── 1. ISSUED FIRST (openai P0 3.1) ──────────────────────────────────────────

def test_v2114_issued_capital_social_beats_free_float_circulating(fre_root):
    """The ISSUED count (capital_social) reads FIRST: at 2026-06-30 the
    answer is 10bi (the 2024 ISSUED row) even though the 2024
    distribuicao_capital row (5bi circulating) carries the same window —
    the old order served the free-float count and understated every
    denominator by the free-float fraction. At 2027-06-30 the 2026
    issued row (12bi) resolves."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("TST4", "2026-06-30") == 10_000_000_000
    assert shares_at("TST4", "2027-06-30") == 12_000_000_000


def test_v2114_circulating_is_the_fallback_when_no_issued_row(fre_root):
    """Before the first capital_social row (2022), the FREE-FLOAT
    circulating count still resolves — the fallback, not the dead end."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("TST4", "2021-06-30") == 2_000_000_000


# ── 2. THE VERSAO GUARD (openai P1 3.2) ───────────────────────────────────────

def test_v2114_versao_resolution_picks_the_max_amendment(fre_root):
    """A REAPRESENTED filing (2022-12-31, versao 1 → 8bi superseded by
    versao 2 → 9bi): only the MAX(versao) row resolves — the naive
    "latest row" read could serve the superseded count (v1 was inserted
    first, the arbitrary-pick trap)."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("TST4", "2023-06-30") == 9_000_000_000


def test_v2114_versao_guard_rides_the_periods_read_too(fre_root):
    """shares_periods resolves the same MAX(versao) amendment rule — the
    2022 point carries the AMENDED count (9bi), never the superseded one."""
    from skills.cvm.calculations.engines.shares import shares_periods
    periods = {p["date"]: p["shares"] for p in shares_periods("TST4")}
    assert periods["2022-12-31"] == 9_000_000_000
    # the issued-first order: the periods ARE the capital_social history
    assert periods["2024-12-31"] == 10_000_000_000
    assert periods["2026-12-31"] == 12_000_000_000


# ── 3. THE CLASS LANE ─────────────────────────────────────────────────────────

def test_v2114_class_lane_picks_the_class_columns(fre_root):
    """share_class="on"/"pn" reads qtd_acoes_on/qtd_acoes_pn — the class's
    OWN count, never the issuer total (PETR4's DPA × PETR3+PETR4 shares
    overstated the R$ ~3×; the class lane is the fix)."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("TST4", "2026-06-30", "on") == 6_000_000_000
    assert shares_at("TST4", "2026-06-30", "pn") == 4_000_000_000
    # the plain 2-arg read keeps the ISSUER TOTAL (the default lane)
    assert shares_at("TST4", "2026-06-30") == 10_000_000_000
    assert shares_at("TST4", "2027-06-30", "on") == 7_000_000_000
    assert shares_at("TST4", "2027-06-30", "pn") == 5_000_000_000


def test_v2114_class_lane_falls_through_to_the_circulating_twin(fre_root):
    """A capital_social row with a NULL class column falls through to the
    circulacao twin (2023-12-31: ON missing issued → 2bi circulating ON);
    the issuer total never substitutes for a missing class count."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("TST4", "2023-12-31", "on") == 2_000_000_000
    # the PN column exists on the issued row → 3bi (no fall-through)
    assert shares_at("TST4", "2023-12-31", "pn") == 3_000_000_000


def test_v2114_class_lane_periods(fre_root):
    """shares_periods(company, "on") rides the class columns over the WHOLE
    history (the class LPA/VPA history on the class's own counts). A row
    with a NULL class column is a GAP (skipped) — the periods read never
    substitutes the circulating twin per-row (an issued-ON 6bi beside a
    circulating-ON 2bi in ONE series would be a false 3× step in an LPA
    history; the point read _try_fre falls through, the series reads a
    gap — each the honest shape for its own question)."""
    from skills.cvm.calculations.engines.shares import shares_periods
    on_periods = {p["date"]: p["shares"]
                  for p in shares_periods("TST4", "on")}
    assert on_periods["2022-12-31"] == 6_000_000_000
    assert on_periods["2024-12-31"] == 6_000_000_000
    assert on_periods["2026-12-31"] == 7_000_000_000
    # the 2023 ON-less issued row reads as a GAP, never the twin
    assert "2023-12-31" not in on_periods


# ── 4. THE UNIT GUARD (unchanged) ────────────────────────────────────────────

def test_v2114_unit_ticker_still_refused(fre_root):
    """A …11 ticker refuses — None from shares_at, [] from shares_periods
    (a unit's honest count doesn't exist until a units-outstanding
    resolver does; the [v2.1.6] guard is untouched by the round)."""
    from skills.cvm.calculations.engines.shares import (
        shares_at, shares_periods)
    assert shares_at("TST11", "2026-06-30") is None
    assert shares_at("TST11", "2026-06-30", "on") is None
    assert shares_periods("TST11") == []
    assert shares_periods("TST11", "on") == []


# ── the public 3-arg API + the cache lanes ────────────────────────────────────

def test_v2114_public_api_and_the_cache_lane_separation(fre_root):
    """The [v2.1.14] dispatcher: share_class=None → the DECORATED total
    lane (the registry's at_fn — the DB cache's engine_name binding);
    "on"/"pn" → the uncached class lane. Inside an engine_cache_scope a
    class query must never poison the total's cache slot (the class count
    served to the next total read would be the exact cross-
    contamination the round exists to remove)."""
    from skills._base import engine_cache_scope
    from skills.cvm.calculations._registry import ENGINES
    import skills.cvm.calculations.engines.shares as shares_mod
    from skills.cvm.calculations.engines.shares import shares_at

    # the registry still binds the DECORATED total lane
    assert ENGINES["shares"].at_fn is shares_mod._shares_at_total
    # the public module name is the 3-arg dispatcher
    assert shares_mod.shares_at is shares_at

    with engine_cache_scope() as scope:
        t1 = shares_at("TST4", "2026-06-30")        # total (miss → cached)
        assert t1 == 10_000_000_000
        c = shares_at("TST4", "2026-06-30", "pn")   # class (uncached lane)
        assert c == 4_000_000_000
        t2 = shares_at("TST4", "2026-06-30")        # total again — cached
        assert t2 == t1 and t2 != c
        assert scope.stats["hits"] == 1              # the total's ONE re-read


# ── the B3 company_info fallback's class lane ────────────────────────────────

@pytest.fixture()
def b3_root(tmp_path, monkeypatch):
    """The FRE-less issuer (B3FB4/B3FB3 → _CNPJ_B, no FRE rows) + a
    seeded b3 dividends.db company_info row — the [v1.28.7] fallback's
    own kit, for the class lane's read of number_common_shares /
    number_preferred_shares."""
    db_path = tmp_path / "b3-dividends.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(B3DIV_SCHEMA)
    conn.execute(
        "INSERT INTO company_info (ticker, issuing_company, code_cvm, "
        "trading_name, segment, stock_capital, number_common_shares, "
        "number_preferred_shares, total_number_shares, round_lot, "
        "quoted_per_share_since, has_common, has_preferred, "
        "common_shares_form, preferred_shares_form) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("B3FB4", "B3FB", "1234", "B3 FALLBACK", "Novo Mercado", "1.000",
         "1.500.000.000", "500.000.000", "2.000.000.000", "100",
         "2005-01-03", "S", "S", "1.500.000.000", "500.000.000"))
    conn.commit()
    conn.close()

    def mock_connect_fre(read_only=True):
        # FRE present but EMPTY for _CNPJ_B — the fallback fires
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript(FRE_SCHEMA)
        return c

    monkeypatch.setattr("data_sources.cvm._db.connect_fre", mock_connect_fre)
    tick_map = {"B3FB4": _CNPJ_B, "B3FB3": _CNPJ_B}
    monkeypatch.setattr(
        "data_sources.cvm._bridge._resolve_via_bridge",
        lambda t: (tick_map.get(str(t).strip().upper()), "0002"))

    import data_sources.b3.dividends.catalog as b3cat

    def _connect(read_only=True):
        c = sqlite3.connect(str(db_path))
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(b3cat, "connect", _connect)
    return db_path


def test_v2114_b3_fallback_class_lane(b3_root):
    """The [v1.28.7] B3 company_info fallback reads the CLASS columns
    when a class rides (number_common_shares / number_preferred_shares
    — the TEXT thousands-dotted form the total lane already parses);
    the issuer total never substitutes for a class count."""
    from skills.cvm.calculations.engines.shares import shares_at
    assert shares_at("B3FB4", "2026-06-30", "on") == 1_500_000_000
    assert shares_at("B3FB4", "2026-06-30", "pn") == 500_000_000
    # the total lane keeps the [v1.28.7] behavior verbatim
    assert shares_at("B3FB4", "2026-06-30") == 2_000_000_000
