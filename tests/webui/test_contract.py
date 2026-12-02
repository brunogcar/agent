"""tests/webui/test_contract.py — the FLAT payload contract area
(webui/adapters/contract.py + the registry's dispatch-level validation).

[v2.0.11] The DISSOLUTION round (the user's standing rule: no generic
per-round test files — one file per AREA): the v2.0.9 vocabulary tests
that lived in test_review_round2.py move to their ONE topical home,
merged with the same area's future tests:

  - the delta cell vocabulary ({text, delta: {text, dir}})
  - the heatmap cell vocabulary + two_column/ratio_grid rows
  - the color-box column vocabulary
  - [v2.0.11] value_num + spec on heatmap cells (openai 1.9: the 5A
    export's numeric metadata is a VALID key, not a violation)

Run:  python -m pytest tests/webui/test_contract.py -v
"""
from __future__ import annotations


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
