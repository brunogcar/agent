"""tests/webui/test_webui_core.py — the webui's core utilities: the
adapter contract (the delta-cell vocabulary + the registry's
dispatch-level validation), the shared validators (the ONE ticker
regex the forms and the API share) and the syslog surface (the
stdout tee + the request log).

[v2.1.12.1 manifest] absorbed: test_contract.py + test_validators.py
+ test_syslog.py (whole files).

Run:  python -m pytest tests/webui/test_webui_core.py -v"""

from __future__ import annotations

import pytest

from tests.webui.conftest import _seed, _tx
from tests.webui.js_bundle import WEBUI_JS


# ══════════════════════════════════════════════════════════════════════════
# FROM test_contract.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_contract.py — the FLAT payload contract area
# (webui/adapters/contract.py + the registry's dispatch-level validation).
#
# [v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
# per-round test files — one file per AREA): the v2.0.9 vocabulary tests
# that lived in test_review_round2.py move to their ONE topical home,
# merged with the same area's future tests:
#
# - the delta cell vocabulary ({text, delta: {text, dir}})
# - the heatmap cell vocabulary + two_column/ratio_grid rows
# - the color-box column vocabulary
# - [v2.0.11] value_num + spec on heatmap cells (openai 1.9: the 5A
# export's numeric metadata is a VALID key, not a violation)
#
# Run:  python -m pytest tests/webui/test_contract.py -v
# ══════════════════════════════════════════════════════════════════════════

def test_contract_delta_cell_vocabulary():
    from webui.adapters.contract import validate_section
    sec = {"type": "table", "columns": ["Data", "Ações"],
           "rows": [[{"text": "29/11/2026"},
                     {"text": "374",
                      "delta": {"text": "+2", "dir": 1}}]]}
    assert validate_section(sec) == []
    # a typo'd delta / cell / column key is REPORTED (never fatal)
    bad = {"type": "table", "columns": ["Data"],
           "rows": [[{"text": "x", "delta": {"texts": "+2"}}]]}
    assert validate_section(bad)
    bad_col = {"type": "table",
               "columns": [{"box": "#fff", "boxes": []}],
               "rows": [["a"]]}
    assert validate_section(bad_col)


def test_contract_heatmap_and_two_column_and_ratio_grid():
    from webui.adapters.contract import validate_section
    # heatmap: dict cells need text + the {bg, color, tooltip} vocab
    ok = {"type": "heatmap", "columns": ["M", "2026"],
          "rows": [["jan", {"text": "0,5", "bg": "#fff",
                            "color": "#000", "tooltip": "x"}]]}
    assert validate_section(ok) == []
    bad = {"type": "heatmap", "columns": ["M"],
           "rows": [["jan", {"bg": "#fff", "color": "#000"}]]}   # no text
    assert validate_section(bad)
    bad2 = {"type": "heatmap", "columns": ["M"],
            "rows": [["jan", {"text": "x", "highlight": True}]]}
    assert validate_section(bad2)
    # two_column rows + ratio_grid items ride the KPI vocabulary
    bad3 = {"type": "two_column", "left_title": "L", "right_title": "R",
            "left_rows": [{"label": "a", "value": "1", "chips": []}],
            "right_rows": []}
    assert validate_section(bad3)
    bad4 = {"type": "ratio_grid", "categories": [
        {"items": [{"label": "x", "value": "1", "delta": {}}]}]}
    assert validate_section(bad4)


def test_contract_heatmap_export_keys_are_valid():
    """[v2.0.11] openai 1.9: the Histórico 5A heatmap rides value_num +
    spec on every numeric cell (the XLSX export's native numbers) — the
    guard reported them as unknown keys, a systematic false-positive on
    every valid payload."""
    from webui.adapters.contract import validate_section
    sec = {"type": "heatmap", "columns": ["Métrica", "5A"],
           "rows": [["Payout", {"text": "22,94%", "bg": "#F9CEA2",
                                "color": "#5f3a13", "tooltip": "x",
                                "value_num": 22.94, "spec": "pct"}]]}
    assert validate_section(sec) == []


def test_contract_proventos_card_sections_are_named():
    """[v2.2.2.1] the user's stderr report: ``[webui-adapters] contract
    violations in proventos:overview (PETR4): sections[0]: unknown type
    'sustentabilidade'`` — the proventos head pair (Sustentabilidade ∥
    Consistência) has rendered client-side since v2.1.5/v2.1.7, but the
    contract's SECTION_TYPES never named the two card shapes, so EVERY
    overview dispatch logged a false violation. The shapes are named
    now — and the real service payload validates CLEAN (the test pins
    the exact shapes ProventosService.overview emits, pair_with_next
    included)."""
    from webui.adapters.contract import validate_section
    # the exact sustentabilidade shape proventos.py builds (the Valuation
    # sustainability walk) — badge + the pre-formatted PT-BR numbers line
    sust = {"type": "sustentabilidade",
            "title": "Sustentabilidade dos proventos",
            "badge": "segura",
            "payout_br": "68,4%", "lucro_liquido_br": "R$ 36,7 bi",
            "fco_br": "R$ 52,4 bi", "cobertura_fco_br": "1,4×",
            "distribuicao_est_br": "R$ 25,0 bi", "note": "",
            "pair_with_next": True}
    assert validate_section(sust) == []
    # the exact consistencia shape (the classification + the nums line)
    cons = {"type": "consistencia",
            "title": "Consistência dos proventos",
            "classification": "crescimento consistente",
            "classification_note": "O total anual cresce…",
            "cagr3_br": "+12,3%", "cagr5_br": "+8,1%", "streak": 6,
            "cv_br": "12%", "mix_div_br": "82%", "mix_jcp_br": "18%",
            "nums": ["CAGR 3A +12,3%", "CAGR 5A +8,1%",
                     "6 ano(s) seguidos pagando", "vol 12%",
                     "mix 82% div × 18% JCP"]}
    assert validate_section(cons) == []
    # the shapes still REPORT real defects — a missing verdict field
    # and a key outside the documented vocabulary
    bad = {"type": "sustentabilidade", "title": "S", "payout_br": "1%"}
    assert validate_section(bad)
    bad2 = {"type": "consistencia", "title": "C",
            "classification": "estável", "typo_key": True}
    assert validate_section(bad2)
    # a still-unknown type keeps flagging (the vocabulary is not open-ended)
    assert validate_section({"type": "nova_coisa", "title": "?"})
    # [v2.2.2.2] openai's LOW — the ELEMENTS are part of the contract:
    # a non-str nums entry (the renderer's .join(' · ') would print
    # "[object Object]") reports with its index; nums: None stays valid
    bad3 = {"type": "consistencia", "title": "C",
            "classification": "estável",
            "nums": ["ok", {"not": "a str"}, 7]}
    issues3 = validate_section(bad3)
    assert any("nums[1]: needs a str (got dict)" in i for i in issues3)
    assert any("nums[2]: needs a str (got int)" in i for i in issues3)
    assert validate_section({**cons, "nums": None}) == []


def test_dispatch_path_validates_a_typo():
    """The v2.0.9 round's zero-coverage finding: the suite never ran
    dispatch() — the guard itself was untested. A typo'd cell key
    surfaces through the registry's validation path."""
    from webui.adapters import registry as reg

    class _FakeService:
        def typo_probe(self):
            return {"status": "ok", "kpis": [], "sections": [
                {"type": "table", "columns": ["A"],
                 "rows": [[{"texts": "typo"}]]}]}

    reg.register("_test:typo", lambda: _FakeService().typo_probe,
                 family="test", label="typo probe")
    try:
        out = reg.dispatch("_test:typo", "PETR4")
        assert out.get("_contract_violations"), "the typo must surface"
    finally:
        reg._REGISTRY.pop("_test:typo", None)


def test_contract_v21159_value_guards():
    """[v2.1.15.9] deepseek #2/#4 + openai #5 — the VALUE-level guards:
    a `cls` outside the renderer's class set, a `link` with a scheme
    other than http(s):// or a relative path, an `analysis` without
    its `lines`, and the new {center: true} key (the user's centered
    count columns — a VALID key, never a violation)."""
    from webui.adapters.contract import validate_section
    # the .9 VALID shapes — cls + center, a self-rendering lines fold
    # with its analysis rider, an https link
    ok = {"type": "table", "columns": ["Data", "Nº Calls", "Doc"],
          "rows": [[
              {"text": "03/12/2026"},
              {"text": "3", "cls": "val-pos", "center": True},
              {"text": "ipe", "link": "https://cvm.gov.br/x"}]]}
    assert validate_section(ok) == []
    ok2 = {"type": "table", "columns": ["D"],
           "rows": [[{"lines": ["a", "b"],
                      "analysis": "the computed read"}]]}
    assert validate_section(ok2) == []
    # relative links pass (the internal-site contract)
    ok3 = {"type": "table", "columns": ["D"],
           "rows": [[{"text": "x", "link": "/webui/acoes"}]]}
    assert validate_section(ok3) == []
    # deepseek #2 — the typo'd cls VALUE (the key guard passed it; the
    # client regex dropped the color silently)
    bad_cls = {"type": "table", "columns": ["N"],
               "rows": [[{"text": "3", "cls": "val-postive"}]]}
    assert validate_section(bad_cls)
    # deepseek #4 — the javascript: (and any non-http) scheme
    bad_link = {"type": "table", "columns": ["D"],
                "rows": [[{"text": "x", "link": "javascript:alert(1)"}]]}
    assert validate_section(bad_link)
    bad_link2 = {"type": "table", "columns": ["D"],
                 "rows": [[{"text": "x", "link": "ftp://x"}]]}
    assert validate_section(bad_link2)
    # openai #5, read precisely — analysis renders ONLY inside the
    # lines fold client-side: an analysis WITHOUT lines is the silent
    # empty <td>, reported now (not exempted from need-text)
    bad_ana = {"type": "table", "columns": ["D"],
               "rows": [[{"analysis": "the computed read"}]]}
    assert validate_section(bad_ana)



# ══════════════════════════════════════════════════════════════════════════
# FROM test_validators.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_validators.py — the webui validators (the input
# boundaries the forms and the API share).
#
# 1. THE TICKER REGEX — ONE ticker definition (moved verbatim from the
# engine suite, where it was scenario 7): B3's own paper (B3SA3) and
# BDRs (A1MD34) pass — a digit in the stem is legal B3 symbology.
# The pattern is a STRICT SUPERSET of the old letters-only one (the
# price of B3SA3/A1MD34): option-shaped strings like PETRF274 also
# match — they never get a quote, so they degrade to "—" rows; no
# data path cares. Junk is still rejected, and the SERVICE
# normalizes case before matching.
# 2. THE REGEX FAMILY (the v1.28.6 B3SA3 round, moved verbatim from
# the v1.28.6 suite) — the three layers that had to widen together:
# the bridge's lookup gate, the cotahist quote universe (options
# stay out), and valuation's validate_ticker.
#
# Run:  python -m pytest tests/webui/test_validators.py -v
# ══════════════════════════════════════════════════════════════════════════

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



# ══════════════════════════════════════════════════════════════════════════
# FROM test_syslog.py
# ══════════════════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════════════════
# tests/webui/test_syslog.py — the syslog area (the terminal tail the
# 📜 drawer reads + the request log).
#
# The v1.28.1 visibility round:
#
# 1. THE PRINT TEE — _StdoutTee parses [ratios]/[webui]/plain lines
# into sources and levels (the stderr tee warns/errors), coalesces
# partial writes, and passes every byte through to the original
# stream (PowerShell unchanged); attach_print_tee() is idempotent.
# 2. THE REQUEST LOG — the request lines carry the QUERY STRING minus
# the _t= cache-buster ("i want that log to display more info").
#
# Run:  python -m pytest tests/webui/test_syslog.py -v
# ══════════════════════════════════════════════════════════════════════════

# ── 1. The print tee ─────────────────────────────────────────────────────────

def test_stdout_tee_parses_sources_and_levels():
    import io
    from webui.services.syslog import _StdoutTee, syslog

    # unique markers — the ring buffer is process-global and other tests
    # (the HTTP clients, engine runs) flood it; anchoring on len() would
    # race. Search for OUR lines instead.
    marker = f"zz{next(iter({id(object()): 1}))}"
    buf = io.StringIO()
    tee = _StdoutTee(buf, is_stderr=False)
    tee.write(f"  [ratios] 12/49 {marker}-r (0.00s, total 0.1s) = 0.5841\n")
    tee.write(f"[webui] screener {marker}-w partial: valuation indisponível\n")
    tee.write(f"plain informational line {marker}-a\n")
    err_tee = _StdoutTee(io.StringIO(), is_stderr=True)
    err_tee.write(f"[webui] backtest run failed: {marker}-f\n")
    err_tee.write(f"Traceback (most recent call last): {marker}-t\n")
    tee.write(f"{marker}-p1")
    tee.write(" coalesced\n")   # partial writes must NOT log twice

    def find(tag):
        for e in reversed(syslog.snapshot(5000)):
            if marker in e["message"] and tag in e["message"]:
                return e
        return None

    r = find(f"{marker}-r");  assert r and r["source"] == "ratios" and r["level"] == "info"
    w = find(f"{marker}-w");  assert w and w["source"] == "webui" and w["level"] == "info"
    a = find(f"{marker}-a");  assert a and a["source"] == "app" and a["level"] == "info"
    f = find(f"{marker}-f");  assert f and f["source"] == "webui" and f["level"] == "warning"
    t = find(f"{marker}-t");  assert t and t["source"] == "stderr" and t["level"] == "error"
    p = find("coalesced");    assert p and p["message"].strip() == f"{marker}-p1 coalesced"
    # the ORIGINAL stream still received every byte (PowerShell unchanged)
    assert marker in buf.getvalue()


# ── 2. The request log's query string ────────────────────────────────────────

def test_request_log_carries_the_query_string_sans_cache_buster():
    from webui.services.syslog import RequestLoggingMiddleware
    scope = {"type": "http", "method": "GET", "path": "/api/webui/tools/comparison/search",
             "query_string": b"q=pomo4&_t=1795648483839"}
    assert RequestLoggingMiddleware._path_with_query(scope) == \
        "/api/webui/tools/comparison/search?q=pomo4"
    # only the cache-buster → bare path; nothing at all → bare path
    assert RequestLoggingMiddleware._path_with_query(
        {"path": "/x", "query_string": b"_t=42"}) == "/x"
    assert RequestLoggingMiddleware._path_with_query(
        {"path": "/x", "query_string": b""}) == "/x"


def test_attach_print_tee_is_idempotent(monkeypatch):
    import sys as _sys
    import webui.services.syslog as sl
    saved_out, saved_err = _sys.stdout, _sys.stderr
    try:
        sl.attach_print_tee()
        wrapped_out, wrapped_err = _sys.stdout, _sys.stderr
        assert isinstance(wrapped_out, sl._StdoutTee)
        sl.attach_print_tee()                     # second call → no-op
        assert _sys.stdout is wrapped_out and _sys.stderr is wrapped_err
        # the tee passes everything through to the original stream
        assert wrapped_out.write("x") >= 1
    finally:
        monkeypatch.setattr(_sys, "stdout", saved_out, raising=False)
        monkeypatch.setattr(_sys, "stderr", saved_err, raising=False)


def test_contract_v220_type_safe_cell_values():
    """[v2.2.0] F2 — the validator never THROWS on a malformed cell:
    a list as `cls` (unhashable — the .9 membership test crashed the
    validator itself), a string as `lines`/`band` (the renderer's
    forEach/map would throw), a non-string `analysis`, a non-bool
    `center` and a non-string `link` all degrade into REPORTED
    violations, never exceptions."""
    from webui.adapters.contract import validate_section

    # cls as a LIST — the .9 `not in _CELL_CLS_VALUES` raised
    # TypeError: unhashable type: 'list' INSIDE the guard
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "3", "cls": ["val-pos"]}]]}
    issues = validate_section(bad)
    assert issues and "cls" in issues[0]

    # band as a STRING — the renderer joins it on one line; a string
    # has no .map (the JS half guards Array.isArray too)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "band": "UB 45,67 · LB 40,01"}]]}
    assert validate_section(bad)

    # lines as a STRING (forEach would throw client-side)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "lines": "not a list"}]]}
    assert validate_section(bad)

    # a valid lines list still passes
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "x", "lines": ["a", "b"]}]]}
    assert validate_section(ok) == []

    # analysis must be a string (an object stringifies to
    # "[object Object]" client-side)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "lines": ["a"],
                      "analysis": 42}]]}
    assert validate_section(bad)

    # center must be a boolean (the alignment contract key)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "3", "center": "yes"}]]}
    assert validate_section(bad)
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "3", "center": True}]]}
    assert validate_section(ok) == []


def test_contract_v220_link_forms():
    """[v2.2.0] F3 — the link contract and the renderer AGREE: a
    site-relative path is valid AND the client anchors it (same tab);
    a protocol-relative //host/path URL is REJECTED server-side (the
    client never receives an open origin); a non-string link is a
    violation (it silently str()ed before)."""
    from webui.adapters.contract import validate_section

    # site-relative — valid (the client anchors it, same tab)
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "ver carteira",
                     "link": "/webui/carteira"}]]}
    assert validate_section(ok) == []

    # http(s) — valid
    ok2 = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "CVM",
                      "link": "https://www.gov.br/cvm"}]]}
    assert validate_section(ok2) == []

    # protocol-relative — REJECTED (open origin)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "link": "//evil.example/p"}]]}
    issues = validate_section(bad)
    assert issues and "protocol-relative" in issues[0]

    # javascript: — still rejected
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x",
                      "link": "javascript:alert(1)"}]]}
    assert validate_section(bad)

    # non-string link — reported (str() no longer launders it)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "link": {"a": 1}}]]}
    assert validate_section(bad)

    # the client half: the renderer anchors relative paths
    from pathlib import Path as _P
    js = WEBUI_JS
    # app.js anchors "/path" but never "//host" — the char class
    # [^/] rejects the protocol-relative form
    want = "/^" + chr(92) + "/[^/]/.test(cell.link)"
    assert want in js


def test_contract_v220_heat_null_class():
    """[v2.2.0] the heat cell's own `cls` key is contract-valid (the
    hatched s.d. treatment rides it — None vs 0.00)."""
    from webui.adapters.contract import validate_section
    ok = {"type": "heatmap", "columns": ["M", "x"],
          "rows": [["jan", {"text": "s.d.", "cls": "heat-null",
                            "tooltip": "sem observação"}]]}
    assert validate_section(ok) == []


def test_contract_v2201_the_residual_shapes():
    """[v2.2.0.1] openai F2's residuals — the cell vocabulary the
    renderer executes but the validator never shape-checked: `payers`
    (forEach + p.tk/p.dpa/p.val_br reads), `rs` (the drift checkbox's
    key/tk/on), `delta.dir` (paints green ONLY on the exact number 1),
    the lines/band ELEMENTS (an object element rendered "[object
    Object]"), and F5's backslash link bypass (browsers read "/\\evil"
    as "//evil" — an open origin the "//" rejection never caught)."""
    from webui.adapters.contract import validate_section

    # payers as a NON-LIST — the renderer's .forEach would throw
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "payers": "PETR4"}]]}
    assert validate_section(bad)
    # a NULL payer element — p.tk throws client-side
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "payers": [None]}]]}
    assert validate_section(bad)
    # a valid payers stack passes
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "x", "payers": [
              {"tk": "PETR4", "val_br": "R$ 1,00",
               "dpa": {"bg": "#fff", "color": "#000", "range": "r"}}]}]]}
    assert validate_section(ok) == []

    # rs must be {key, tk, on} — a malformed shape renders a dead box
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "rs": {"key": 1}}]]}
    assert validate_section(bad)
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "x", "rs": {"key": "i", "tk": "PETR4",
                                         "on": True}}]]}
    assert validate_section(ok) == []

    # delta.dir must be exactly 1 or -1 (the renderer's === 1 green
    # read; a "1" string painted red silently)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "5", "delta": {"text": "+3", "dir": "1"}}]]}
    assert validate_section(bad)
    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "5", "delta": {"text": "+3", "dir": 1}}]]}
    assert validate_section(ok) == []

    # lines/band ELEMENTS must be strings ([object Object] otherwise)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "lines": [{"a": 1}]}]]}
    assert validate_section(bad)
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "band": [42]}]]}
    assert validate_section(bad)

    # F5 — THE BACKSLASH BYPASS: browsers normalize "/\evil.example"
    # to "//evil.example" in special schemes; the validator rejects
    # backslashes outright before the // test ever runs
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "link": "/\\evil.example/p"}]]}
    issues = validate_section(bad)
    assert issues and any("backslash" in i for i in issues)


def test_contract_v2201_heat_cell_shape():
    """[v2.2.0.1] THE HEAT CELL (the opções spreadsheet conditional
    format): {text, heat: {bg, color}} — a malformed hex or a non-dict
    heat degrades loudly, a valid one passes; the vocabulary accepts
    the key."""
    from webui.adapters.contract import validate_section

    ok = {"type": "table", "columns": ["A"],
          "rows": [[{"text": "1.234", "tooltip": "Faixa da coluna…",
                     "heat": {"bg": "#ea9999", "color": "#1f2937"}}]]}
    assert validate_section(ok) == []
    # heat as a string — the renderer must never style="undefined"
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "heat": "#fff"}]]}
    assert validate_section(bad)
    # a non-string bg
    bad = {"type": "table", "columns": ["A"],
           "rows": [[{"text": "x", "heat": {"bg": None, "color": "#000"}}]]}
    assert validate_section(bad)



# ════════════════════════════════════════════════════════════════════════════
# [v2.2.0 → dissolved] the review-fix round's digest/alert/paragraph-splitter fixes
# (was tests/webui/test_v2203_round.py — see the conftest's ONE map)
# ════════════════════════════════════════════════════════════════════════════


class TestV2203ReviewFixes:
    """[v2.2.0.3] F3/openai F9 (the digest-kind order) + minimax
    (the alert unit read) + openai F11/mistral S6 (the colon
    split) + openai F4 (the unknown-date alert state) — the
    home-service + financials text-shape review fixes (the
    thesis-route + FCO twins live in test_empresa_fundamentos.py)."""

    def test_digest_kind_order_units_before_the_bdi2_default(
            self, tmp_path, monkeypatch):
        """mistral F3 + openai F9: the SPECIFIC BDI codes win (FII 12,
        ETF 14, BDR 34-36), then the SUFFIX (11/12 = unit — real B3
        units trade under BDI 02 lote padrão, so the bdi==2 default
        must NOT fire first), then BDR 32-39, then acao."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        k = homemod._digest_kind
        # a real unit: SANB11 under BDI 02 → UNIT (the v2.2.0.2 bug
        # read "acao" — the whole UNIT class was dead)
        assert k("SANB11", 2) == "unit"
        # a FII's bdi 12 still wins over its 11 suffix
        assert k("HGLG11", 12) == "fii"
        # an ETF's bdi 14 too
        assert k("BOVA11", 14) == "etf"
        # a bdi-less 11 suffix stays the documented unit fallback
        assert k("TAEE11", None) == "unit"
        # the plain share
        assert k("PETR4", 2) == "acao"
        # a BDR by bdi AND by suffix
        assert k("AAPB34", 34) == "bdr"
        assert k("MSFT34", None) == "bdr"

    def test_alert_value_unit_before_the_number(self):
        """minimax (low) — "R$ 12,00", never "12,00R$"."""
        from webui.services.home import _alert_val_br
        assert _alert_val_br(12.0, "R$") == "R$ 12,00"
        assert _alert_val_br(5.4, "%") == "5,40 %"
        assert _alert_val_br(6.1, None) == "6,10"

    def test_paragraph_splitter_now_splits_on_colons(self):
        """openai F11 + mistral S6 — the docstring always claimed
        ". ; :" but the code split only "." and ";": a colon boundary
        now folds too (and the abbreviation guard holds)."""
        from webui.services.financials import _rf_paragraph_lines
        text = "Cenário: A empresa consumiu caixa. Lucro alto; mas o FCO caiu."
        lines = _rf_paragraph_lines(text)
        assert len(lines) >= 3
        assert " ".join(lines) == text  # lossless, always
        assert any(ln.startswith("A empresa") for ln in lines)
        # the abbreviation guard: "S.A. Petrobras" stays one line
        guarded = _rf_paragraph_lines(
            "A Petrobras S.A. Divulgou o resultado.")
        assert " ".join(guarded) == "A Petrobras S.A. Divulgou o resultado."

    def test_market_alert_without_a_ref_date_reads_unknown(
            self, tmp_path, monkeypatch):
        """openai F4 — a source that fires a threshold with NO
        as_of must read 'SEM data de referência', never 'fresh'."""
        from tests.webui.conftest import _isolated_settings
        homemod = _isolated_settings(tmp_path, monkeypatch)
        monkeypatch.setattr(
            homemod.HomeService, "_market_metric_value",
            staticmethod(lambda metric: (5.4, 5.1, "%", "")))  # no date
        from webui.services.settings import SettingsService
        assert SettingsService().update({"painel.market_alerts": [
            {"metric": "ipca_12m", "op": ">", "value": 5}]})["ok"]
        card = homemod.HomeService._market_alert_card()
        assert card["items"]
        assert "SEM data de referência" in card["items"][0]["due_br"]
        assert card["items"][0]["flag"] == "⚠️"


# ═══ [v2.2.2.2] THE --standalone SMOKE MODE (Phase 1's early proof) ═══════
class TestTheV2222StandaloneSmokeMode:
    """SPINOFF.md §6 Phase 1's bootstrap-trial proof, shipped early:
    WEBUI_STANDALONE=1 boots the app WITHOUT the agent gateway mount —
    the §4.1 cut line dropped exactly as the spin-off drops it. The
    default behavior is untouched (the mount stays)."""

    def test_stalone_env_skips_the_gateway_mount(self, monkeypatch):
        from fastapi.testclient import TestClient
        from webui.app import create_app
        monkeypatch.setenv("WEBUI_STANDALONE", "1")
        app = create_app()
        paths = {r.path for r in app.routes}
        for gone in ("/chat", "/task", "/ws"):
            assert gone not in paths, (
                f"{gone} mounted in standalone smoke mode — the cut "
                "line does not drop cleanly")
        # the WebUI itself answers (the app is whole without the mount)
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        assert client.get("/webui").status_code in (200, 307, 302)

    def test_default_env_keeps_the_gateway_mount(self):
        from fastapi.testclient import TestClient
        from webui.app import create_app
        app = create_app()
        paths = {r.path for r in app.routes}
        assert "/chat" in paths, (
            "the default boot lost the gateway mount — the in-repo "
            "feature must keep working until the cut")

    def test_the_launcher_flag_sets_the_env_channel(self):
        """webui.py --standalone → WEBUI_STANDALONE=1 (the env channel
        the factory-mode app reads — the --no-sync pattern)."""
        from pathlib import Path as _P
        src = (_P(__file__).resolve().parents[2] / "webui.py").read_text(
            encoding="utf-8")
        assert '"--standalone"' in src
        assert 'os.environ["WEBUI_STANDALONE"] = "1"' in src
        # the app half consumes the channel
        app_src = (_P(__file__).resolve().parents[2] / "webui" / "app.py"
                   ).read_text(encoding="utf-8")
        assert 'os.environ.get("WEBUI_STANDALONE") == "1"' in app_src
