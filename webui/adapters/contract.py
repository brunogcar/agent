"""webui/adapters/contract.py — the section payload contract.

[v1.7] Formalizes the ad-hoc section-dict pattern the WebUI has used since
v1.4 (Valuation) and v1.6 (Proventos): server builders produce plain dicts,
ONE generic client renderer (renderValSubtab + valSectionsHtml +
renderValChart in app.js) draws them. Improving a subtab = adding sections
server-side, zero client rework.

This module is the CONTRACT — the single source of truth for every shape
the generic renderer understands. New tabs (v1.8: Opções, Histórico,
Macro, …) build payloads through these helpers and get validated at
dispatch time; a payload that violates the contract is flagged in the
server log with `_contract_violations` attached (the client ignores
unknown keys, so a minor deviation degrades loudly in dev, not silently).

PAYLOAD SHAPES (exactly one per subtab response)
------------------------------------------------
1. FLAT (generic renderer, no pills):
     {"ticker": "PETR4", "status": "ok",
      "kpis": [KPI, …],               # optional, renders the KPI grid
      "sections": [Section, …]}       # 0+ sections in order
2. GROUPED (nested subtab pills):
     {"ticker": "PETR4", "status": "ok",
      "groups": [{"name": "Rentabilidade",
                  "subsections": [{"name": "Retornos", "sections": […]}, …],
                  "sections": […]}, …]}    # sections OR subsections
   ALL-METRICS variant (collapsible category list):
     {"ticker": "PETR4", "status": "ok",
      "groups": [{"name": "Mercado", "metrics": [KPI, …]}, …]}
3. ERROR (any shape):
     {"ticker": "PETR4", "_error": "mensagem PT-BR"}

SECTION TYPES
-------------
  chart       {type, title, description?, chart_data: {type, data}}
              chart_data is a plain Chart.js config subset: "type" (line,
              bar, radar, …) + "data" {labels, datasets}. Options are
              rebuilt client-side with chartTheme() — server-side options
              are intentionally discarded (except y.beginAtZero, stacked).
  table       {type, title?, description?, columns: [str, …],
               rows: [[cell, …], …], note?}
              cell = str | {text, tooltip} | {text, tooltip?, price}
                    | {text, tooltip?, pill} | {text, tooltip?, dpa}
                    | {text, tooltip?, prov}
              [v1.28.3] a cell carrying ``price`` (the price_pill()
              payload — {pill, text, range}) renders as the Ações
              price-range palette chip: the MAIN price of the row, per
              the user's rule ("just apply to main price") — min/max/
              averages/PM stay plain cells.
              [v1.26.1] ``pill`` (a hex string) renders the translucent
              vocabulary pill (insiders cargo/tipo, ticker endings).
              [v1.28.6 fix 1] ``dpa`` ({bg, color, range} — the DPA
              range palette, skills/_colors/dpa.py) renders the solid
              value chip on proventos values; ``prov`` ({bg, color} —
              skills/_colors/proventos.py) renders the SOLID pastel
              type badge (Dividendo/JCP/Rendimento/…).
  two_column  {type, left_title, left_rows: [KPI, …],
               right_title, right_rows: [KPI, …]}
  ratio_grid  {type, title?, description?,
               categories: [{items: [KPI, …]}, …]}
  heatmap     {type, title?, description?, columns: [str, …],
               rows: [[label, {text, bg, color, tooltip?}, …], …]}
  [v2.2.2.1] the two proventos-only card sections the renderer knows:
  sustentabilidade {type, title, badge, payout_br?, lucro_liquido_br?,
                    fco_br?, cobertura_fco_br?, distribuicao_est_br?,
                    note?}          — the badge + ONE inline numbers line
  consistencia     {type, title, classification,
                    classification_note?, nums: [str, …], …} — the
                    "é pagador confiável?" verdict card
  (both ride ONLY in proventos:overview payloads; app.js valSectionHtml
  renders them — the contract now names them instead of flagging every
  overview dispatch with a false "unknown type" violation.)

KPI = {"label": str, "value": str, "tooltip": str?}
      value is a PRE-FORMATTED PT-BR string (apply_fmt) — the client only
      colorizes (negative red, % green/red/yellow).
"""
from __future__ import annotations

from typing import Any

# Section types the generic renderer (app.js valSectionHtml) understands.
# [v2.2.2.1] 'sustentabilidade' + 'consistencia' join the vocabulary —
# the proventos:overview head pair has rendered client-side since v2.1.5/
# v2.1.7, but the contract never named them, so EVERY overview dispatch
# logged "unknown type 'sustentabilidade'" (the stderr noise the user's
# report carried). The vocabulary and the renderer agree now.
SECTION_TYPES = ("chart", "table", "two_column", "ratio_grid", "heatmap",
                 "sustentabilidade", "consistencia")

# [v2.2.2.1] The proventos-only card sections' own key vocabulary (the
# pre-formatted PT-BR strings + the verdict fields the renderer reads —
# validate_section checks the shared ones, the optional *_br fields stay
# lenient: the renderer prints what exists).
_SUST_KEYS = {"type", "title", "badge", "payout_br", "lucro_liquido_br",
              "fco_br", "cobertura_fco_br", "distribuicao_est_br", "note",
              "pair_with_next"}
_CONS_KEYS = {"type", "title", "classification", "classification_note",
              "cagr3_br", "cagr5_br", "streak", "cv_br", "mix_div_br",
              "mix_jcp_br", "nums", "pair_with_next"}


# ── builders ────────────────────────────────────────────────────────────────
# Thin, typed constructors. They normalize optionals (drop empty
# description/note keys) so payloads stay minimal — but they do NOT
# silently fix wrong shapes: dispatch-time validation reports those.

def kpi(label: str, value: Any, tooltip: str = "",
        tone: str | None = None) -> dict[str, Any]:
    """One KPI card / table row cell pair. `value` should be a formatted
    string (use tools.report_ops.formats.apply_fmt specs upstream).
    [v2.2.0.8] `tone` ('pos'|'neg'|'zero') — the signed cards' own
    color: the client's cardHtml wraps the value in a val-pos/val-neg
    span when present (green positive, red negative)."""
    out: dict[str, Any] = {"label": label, "value": value}
    if tooltip:
        out["tooltip"] = tooltip
    if tone:
        out["tone"] = tone
    return out


def chart_section(title: str, chart_data: dict[str, Any],
                  description: str = "") -> dict[str, Any]:
    """Chart.js section. chart_data = {"type": "line|bar|radar|…",
    "data": {"labels": […], "datasets": […]}} (options are client-side)."""
    out: dict[str, Any] = {"type": "chart", "title": title,
                           "chart_data": chart_data}
    if description:
        out["description"] = description
    return out


def price_pill(price: float | int | None) -> dict[str, str] | None:
    """[v1.28.3] The Ações price-range palette entry for a price.

    THE shared payload builder for the price color scheme everywhere
    ("the price color scheme, everywhere — but just to main price"): the
    26-range palette lives in skills/_colors/price.py (the acoes.py
    import precedent — ONE definition, no forked colors; the 500+ violet
    BDR-overflow tail rides since v2.0.12) and every
    surface that shows a MAIN price ships this dict for the client's
    pill rendering — the Painel ticker/ranking cards (home.py), the
    Ações table's Última column (generic table cells), the Tickers
    Observados + carteira positions (portfolio.py), the comparison's
    Última Cotação row and the screener's peers table.

    Returns {pill, text, range} (background, per-band text contrast,
    the human range label) or None when there is no price to color
    (the client renders the plain text). Values are PRE-COMPUTED
    server-side — the client only renders.
    """
    if price is None:
        return None
    try:
        from skills._colors.price import price_range_color
        c = price_range_color(float(price))
    except Exception:
        return None
    if not c.get("bg"):
        return None
    return {"pill": c["bg"], "text": c["color"], "range": c["range"]}


def table_section(title: str, columns: list, rows: list[list[Any]],
                  description: str = "", note: str = "",
                  sortable: bool = False,
                  layout: str = "") -> dict[str, Any]:
    """Table section. Cells are strings or {text, tooltip} dicts —
    [v1.28.3] or {text, tooltip?, price} for a MAIN-price cell
    (the price-range palette pill; see price_pill()) — [v2.0.7] or
    {text, chip} for a range-chip cell (valChipHtml's {bg, color,
    range}). A COLUMN entry can be a string or a {box, tooltip, text?}
    dict — the color-box header (a hex or a list of hexes rendered as a
    gradient strip; the Ações Evolução "Distribuição por data" bands).
    [v2.2.1.2] sortable=True marks the table's headers val-sortable
    (the user's ask: "make the tables sortable" — the generic
    renderer + initValTableSort own the click/sort; the PT-BR
    number/date parsers live there).
    [v2.2.1.18] ``layout='side-by-side'`` rides the section dict for
    valSectionsHtml's own responsive grid grouping (consecutive marked
    tables share ONE row — the user's "make tables side by side" ask
    on the stock-future's three market reads; the layout flag is the
    SAME mechanism the macro Juros/Inflação tables ride since
    v2.0.10)."""
    out: dict[str, Any] = {"type": "table", "title": title,
                           "columns": columns, "rows": rows}
    if description:
        out["description"] = description
    if note:
        out["note"] = note
    if sortable:
        out["sortable"] = True
    if layout:
        out["layout"] = layout
    return out


def two_column_section(left_title: str, left_rows: list[dict[str, Any]],
                       right_title: str,
                       right_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Two side-by-side label/value blocks (rows are KPI-shaped)."""
    return {"type": "two_column", "left_title": left_title,
            "left_rows": left_rows, "right_title": right_title,
            "right_rows": right_rows}


def ratio_grid_section(title: str, categories: list[dict[str, Any]],
                       description: str = "") -> dict[str, Any]:
    """Stacked label/value tables under one title.
    categories = [{"items": [KPI, …]}, …]."""
    out: dict[str, Any] = {"type": "ratio_grid", "title": title,
                           "categories": categories}
    if description:
        out["description"] = description
    return out


def heatmap_section(title: str, columns: list[str],
                    rows: list[list[Any]],
                    description: str = "") -> dict[str, Any]:
    """Heatmap table. Row = [label, {text, bg, color, tooltip?}, …]."""
    out: dict[str, Any] = {"type": "heatmap", "title": title,
                           "columns": columns, "rows": rows}
    if description:
        out["description"] = description
    return out


def error_payload(ticker: str, message: str) -> dict[str, Any]:
    """Canonical error shape — every renderer shows data._error verbatim."""
    return {"ticker": (ticker or "").upper(), "_error": message}


# ── validation ──────────────────────────────────────────────────────────────

def _is_kpi(v: Any) -> bool:
    return (isinstance(v, dict) and "label" in v and "value" in v)


import re as _re_mod

_HEX_COLOR_RE = _re_mod.compile(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}")

# [v2.0.9] The CELL/ROW/COLUMN VOCABULARIES — one map per shape the
# client renderer actually reads. The v2.0.8 cell guard covered table
# rows only; the external review round's finding: the same typo'd key
# ("chips" instead of "chip") sailed through two_column / ratio_grid /
# heatmap / the color-box columns — every shape the generic renderer
# reads but the guard never walked. Same contract as the table branch:
# never fatal, dispatch logs + _contract_violations.
_KPI_KEYS = {"label", "value", "tooltip", "chip", "delta", "provenance"}
# [v2.1.15.8] THE FULL CELL VOCABULARY (the general read the user asked
# the reviews for): the client's object-cell contracts the guard never
# knew — "lines"/"analysis" (the v2.0.15 Red-Flags detail cells),
# "rs" (the v2.0.10 drift checkbox), "payers" (the v2.1.11 Principais
# Pagadores cells) and the v2.1.15.7 opcounts cell had all been
# logging "unknown keys" violations on VALID payloads every round
# (non-fatal — dispatch logs + _contract_violations — so nothing
# visibly broke, but every one of those responses shipped with a
# violations list attached). The .8 round's own "cls" (the colored
# value cells) and "band" (the opções Banda fold) join here too.
# [v2.1.15.9] "center" — the CENTER-ALIGNED count cells (the user's
# "centralize data on columns, nº of calls and nº of puts" ask: the
# server marks the cell, the client renders td.val-ctr + th.ctr).
# [v2.2.0.1] "heat" — the SPREADSHEET-STYLE solid fill cell (the
# opções heatmap ask: Coberta/Descoberta/Titulares/Lançadores read
# min → light red 3, p50 → light yellow, max → dark green 1 — the
# whole-cell background the Google Sheets conditional-format rules
# paint; {text, heat: {bg, color}}).
_CELL_KEYS = {"text", "tooltip", "price", "pill", "dpa", "prov",
              "chip", "link", "delta", "lines", "analysis", "rs",
              "payers", "cls", "band", "center", "heat"}
# [v2.1.15.8] the SELF-RENDERING cell shapes — a cell carrying one of
# these renders itself without a `text` (the lines fold, the band
# fold, the payers stack, the checkbox): the "dict needs a 'text' key"
# rule steps aside for them.
_CELL_SELF_RENDERING = {"lines", "band", "payers", "rs"}
_DELTA_KEYS = {"text", "dir"}
# [v2.1.15.9] deepseek #2 — the VALUE whitelists the client actually
# honors: a typo'd cls ("val-postive") or a future class name shipped
# silently through the .8 KEY-only check (the client regex accepts any
# safe chars and the cell rendered colorless). The guard now degrades
# loudly at the value level too — one line per class, the vocabulary
# grows with the class set.
# [v2.2.0.3] "val-warn" joins (the opções P/C Ratio traffic light:
# > 1 verde · = 1 amarelo · < 1 vermelho — the yellow case needs its
# own class; .val-warn has existed in app.css since v2.1).
_CELL_CLS_VALUES = {"val-pos", "val-neg", "val-warn"}
# [v2.0.11] value_num + spec join the heatmap cell vocabulary (openai
# 1.9): the v2.0.10 export rides them on every numeric cell so the
# XLSX writes native numbers — the guard reported them as unknown
# keys, a systematic false-positive on every valid Histórico payload.
# [v2.2.0] `cls` joins too — the heat-null hatch treatment (a null
# source month must never read like a zero month) rides it.
_HEAT_KEYS = {"text", "bg", "color", "tooltip", "value_num", "spec", "cls"}
_COL_KEYS = {"box", "tooltip", "text"}


def _cell_issues(cell: Any, path: str, allowed: set[str],
                 need_text: bool = True) -> list[str]:
    """One cell/row checked against its vocabulary (see _KPI_KEYS etc.).
    Strings and None pass untouched (the heatmap label cells and the
    contract's explicit None cell); dicts need `text` when the shape
    reads it and must not carry unknown keys.

    [v2.1.15.9] VALUE-level guards (deepseek #2/#4 + openai #5): a
    `cls` outside the renderer's class set, a `link` with a scheme
    other than http(s):// or a relative path, and an `analysis`
    without its `lines` all degrade loudly now — the same promise the
    key guard makes, one level down."""
    if isinstance(cell, str) or cell is None:
        return []
    if not isinstance(cell, dict):
        return [f"{path}: must be a string or a dict"]
    out: list[str] = []
    if need_text and "text" not in cell:
        out.append(f"{path}: dict needs a 'text' key")
    unknown = set(cell) - allowed
    if unknown:
        out.append(f"{path}: unknown keys {sorted(unknown)}")
    # [v2.1.15.9] deepseek #2 — the cls VALUE whitelist: the client
    # paints a server-named span; a typo ships colorless and silent.
    # [v2.2.0] F2-A — TYPE-SAFE: a list (or any unhashable) as cls
    # raised TypeError INSIDE the validator itself (`cell["cls"] not
    # in _CELL_CLS_VALUES` hashes the value) — the guard crashed on
    # exactly the malformed payloads it exists to report. The
    # isinstance check comes first; the validator never throws.
    # [v2.2.0] the cls vocabulary is CONTEXT-OWNED: table cells paint
    # val-pos/val-neg; heat cells paint the heat-null hatch. The heat
    # null-cell (s.d.) is a VALID heat cell class, not a violation.
    _HEAT_CLS_VALUES = {"heat-null"}
    if "cls" in cell:
        _cls = cell["cls"]
        _vocab = (_HEAT_CLS_VALUES if allowed is _HEAT_KEYS
                  else _CELL_CLS_VALUES)
        if not isinstance(_cls, str) or _cls not in _vocab:
            out.append(f"{path}: cls {cell['cls']!r} not in "
                       f"{sorted(_vocab)}")
    # [v2.1.15.9] deepseek #4 — the link SCHEME: javascript: (or any
    # non-http scheme) passes the key guard and the client renders it;
    # accept only http(s):// or a site-relative path.
    # [v2.2.0] F2 + F3 — the link must be a STRING of the two allowed
    # forms (a non-string silently str()ed before), and
    # protocol-relative "//host/path" URLs join the rejection (the
    # client anchors same-origin only — never hand it an open origin).
    # [v2.2.0.1] F5 (openai) — THE BACKSLASH BYPASS: browsers normalize
    # "/\\evil.example" to "//evil.example" in special URL schemes
    # (a backslash reads as a slash), so a site-relative link carrying
    # a "\\" escaped the "//" rejection and could still point at an
    # external authority. Backslashes + control chars are rejected
    # outright; "\\\\" never reaches the href.
    if "link" in cell:
        _lnk = cell["link"]
        if not isinstance(_lnk, str):
            out.append(f"{path}: link must be a string")
        elif "\\" in _lnk or any(ord(_c) < 0x20 for _c in _lnk):
            out.append(f"{path}: link must not carry backslashes or "
                       "control characters")
        elif _lnk.startswith("//"):
            out.append(f"{path}: protocol-relative links are not "
                       "allowed (site-relative only)")
        elif not (_lnk.startswith("http://") or
                  _lnk.startswith("https://") or
                  _lnk.startswith("/")):
            out.append(f"{path}: link must be http(s):// or a relative "
                       "path")
    # [v2.1.15.9] openai #5, read precisely — `analysis` renders ONLY
    # inside the lines branch client-side (an analysis-only cell
    # renders an empty <td>): instead of exempting it from need-text,
    # the guard REQUIRES its lines — the validator now matches the
    # renderer's actual capability.
    # [v2.2.0] F2-B — `lines` must actually be a LIST (the renderer
    # forEach's it; a string crashed the section render), `analysis`
    # a string (an object stringified to "[object Object]").
    # [v2.2.0.1] F2-G (openai's F2 additional) — the ELEMENTS must be
    # strings too (an object element rendered "[object Object]" in
    # the fold; the validator catches it before the client).
    if "lines" in cell:
        if not isinstance(cell["lines"], list):
            out.append(f"{path}: lines must be a list (the client folds "
                       "each entry)")
        elif not all(isinstance(_e, str) for _e in cell["lines"]):
            out.append(f"{path}: lines entries must be strings")
    if "analysis" in cell:
        if "lines" not in cell:
            out.append(f"{path}: analysis needs its 'lines' (the client "
                       "renders it inside the lines fold only)")
        elif not isinstance(cell["analysis"], str):
            out.append(f"{path}: analysis must be a string")
    # [v2.2.0] F2-C — `band` must be a LIST (the renderer joins it on
    # one nowrap line; a string crashed the section render — the
    # lines twin). [v2.2.0.1] F2-G — and its entries strings.
    if "band" in cell:
        if not isinstance(cell["band"], list):
            out.append(f"{path}: band must be a list (the client joins the "
                       "entries on one line)")
        elif not all(isinstance(_e, str) for _e in cell["band"]):
            out.append(f"{path}: band entries must be strings")
    # [v2.2.0.1] F2-H — `delta` (the table-cell shape too, not just the
    # KPI row): {text, dir} with dir exactly 1 or -1 (the renderer's
    # `=== 1` green read).
    # [v2.2.0.2] openai F7 — BOOLEANS ARE NOT DIRECTIONS: Python reads
    # `True == 1`, so `dir: true` passed the tuple check — but the
    # client's strict `=== 1` paints it RED. A boolean dir is now a
    # reported violation, and the delta text must be a string (the
    # renderer concatenates it).
    if "delta" in cell:
        _dl = cell["delta"]
        if (not isinstance(_dl, dict)
                or not isinstance(_dl.get("text"), str)
                or isinstance(_dl.get("dir"), bool)
                or _dl.get("dir") not in (1, -1)):
            out.append(f"{path}: delta must be a {{text: str, "
                       "dir: 1|-1}} dict (no booleans)")
    # [v2.2.0] F2 — `center` must be a boolean (the alignment contract
    # key the header's th-ctr reads; a truthy string read as
    # "centered" everywhere the JS !== true mattered).
    if "center" in cell and not isinstance(cell["center"], bool):
        out.append(f"{path}: center must be a boolean")
    # [v2.2.0.1] F2-D — `heat` must be a {bg, color} dict of strings
    # (the spreadsheet-fill cell; a malformed hex or a non-dict must
    # degrade loudly, not style="background:undefined").
    # [v2.2.0.2] openai F7 — and the STRINGS THEMSELVES must be hex
    # colors (#rrggbb or #rgb): a malformed color string passed the
    # type check and silently lost its paint in the client's
    # safeColor() fallback — the comment's promise ("malformed colors
    # reported") is now real.
    if "heat" in cell:
        _ht = cell["heat"]
        _hex_ok = (lambda s: isinstance(s, str)
                   and bool(_HEX_COLOR_RE.fullmatch(s.strip())))
        if (not isinstance(_ht, dict)
                or not _hex_ok(_ht.get("bg"))
                or not _hex_ok(_ht.get("color"))):
            out.append(f"{path}: heat must be a {{bg, color}} dict of "
                       "#rrggbb hex strings")
    # [v2.2.0.1] F2-E — `payers` must be a LIST of {tk, …} dicts (the
    # renderer forEach's it and reads p.tk/p.dpa/p.val_br; a non-list
    # threw at .forEach, a null element at p.tk — openai F2's residual).
    if "payers" in cell:
        _py = cell["payers"]
        if not isinstance(_py, list):
            out.append(f"{path}: payers must be a list (the client "
                       "stacks them)")
        else:
            for _j, _p in enumerate(_py):
                if not isinstance(_p, dict) or not isinstance(_p.get("tk"), str):
                    out.append(f"{path}.payers[{_j}]: needs a 'tk' "
                               "string")
                elif isinstance(_p.get("dpa"), dict) and not (
                        isinstance(_p["dpa"].get("bg"), str)
                        and isinstance(_p["dpa"].get("color"), str)):
                    out.append(f"{path}.payers[{_j}].dpa: bg/color "
                               "must be strings")
    # [v2.2.0.1] F2-F — `rs` must be a {key, tk, on} dict (the drift
    # checkbox; a malformed shape rendered a dead checkbox).
    if "rs" in cell:
        _rs = cell["rs"]
        if (not isinstance(_rs, dict)
                or not isinstance(_rs.get("key"), str)
                or not isinstance(_rs.get("tk"), str)
                or not isinstance(_rs.get("on"), bool)):
            out.append(f"{path}: rs must be a {{key, tk, on: bool}} dict")
    return out


def _kpi_row_issues(row: Any, path: str) -> list[str]:
    """A KPI-shaped row (two_column rows, ratio_grid items): label +
    value required; the chip/delta/provenance riders are optional but
    their KEYS are checked (the KPI_KEYS vocabulary)."""
    if not isinstance(row, dict):
        return [f"{path}: must be a dict"]
    out = _cell_issues(row, path, _KPI_KEYS, need_text=False)
    if "label" not in row or "value" not in row:
        out.append(f"{path}: needs label + value")
    d = row.get("delta")
    if d is not None:
        if not isinstance(d, dict) or "text" not in d:
            out.append(f"{path}.delta: needs a {{text, dir}} dict")
        else:
            unknown = set(d) - _DELTA_KEYS
            if unknown:
                out.append(f"{path}.delta: unknown keys {sorted(unknown)}")
            # [v2.2.0.1] F2-H (openai's F2 additional) — `dir` paints
            # green ONLY on the exact number 1 (the renderer's
            # `=== 1` read); a "1" string or 2 painted red silently.
            # [v2.2.0.2] openai F7 — a BOOLEAN dir passes Python's
            # `== 1` but fails the client's strict read: rejected.
            # The validator names the value now.
            if isinstance(d.get("dir"), bool) or d.get("dir") not in (1, -1):
                out.append(f"{path}.delta: dir must be 1 or -1 "
                           f"(got {d.get('dir')!r})")
    return out


def validate_section(sec: Any, path: str = "section") -> list[str]:
    """Structural validation of ONE section. Returns violation strings
    (empty list = valid). Mirrors what the client renderer actually reads:
    a section the renderer ignores (unknown type) is a contract violation."""
    issues: list[str] = []
    if not isinstance(sec, dict):
        return [f"{path}: not a dict"]
    t = sec.get("type")
    if t not in SECTION_TYPES:
        issues.append(f"{path}: unknown type {t!r} (expected one of "
                      f"{', '.join(SECTION_TYPES)})")
        return issues
    if t == "chart":
        cd = sec.get("chart_data")
        if not isinstance(cd, dict) or not isinstance(cd.get("type"), str):
            issues.append(f"{path}.chart_data: needs {{type: str, data: …}}")
        elif not isinstance(cd.get("data"), dict):
            issues.append(f"{path}.chart_data.data: missing dict "
                          "(needs labels + datasets)")
        elif "datasets" not in cd["data"]:
            issues.append(f"{path}.chart_data.data.datasets: missing")
    elif t == "table":
        cols = sec.get("columns")
        if not isinstance(cols, list):
            issues.append(f"{path}.columns: missing list")
        else:
            # [v2.0.9] The color-box column headers ({box, tooltip,
            # text?}) join the guard — the v2.0.7 shape the renderer
            # reads but no check walked (a typo'd "boxes" key rendered
            # a blank header silently).
            for ci, c in enumerate(cols):
                if isinstance(c, str) or c is None:
                    continue
                issues.extend(_cell_issues(
                    c, f"{path}.columns[{ci}]", _COL_KEYS,
                    need_text=False))
        rows = sec.get("rows")
        if not isinstance(rows, list):
            issues.append(f"{path}.rows: missing list")
        elif any(not isinstance(r, list) for r in rows):
            issues.append(f"{path}.rows: every row must be a list")
        else:
            # [v2.0.8] CELL-SHAPE guard — the external review's finding:
            # validate_section only checked that rows were lists, so a
            # typo'd cell key ("chips", "prices") validated fine and
            # then rendered as plain text (exactly the "minor deviation
            # degrades silently" this module exists to prevent). A cell
            # is a string, or a dict carrying `text` whose keys are a
            # subset of the documented vocabulary (tooltip / price /
            # pill / dpa / prov / chip / link / delta / lines /
            # analysis / rs / payers / cls / band); anything else
            # is reported (never fatal — dispatch logs and the payload
            # carries _contract_violations). [v2.0.9] the delta rider's
            # own {text, dir} shape is checked too. [v2.1.15.8] the
            # self-rendering shapes (lines/band/payers/rs) render
            # without a `text` — the need-text rule steps aside.
            for ri, r in enumerate(rows):
                for ci, cell in enumerate(r):
                    need_text = not (isinstance(cell, dict)
                                     and set(cell)
                                     & _CELL_SELF_RENDERING)
                    issues.extend(_cell_issues(
                        cell, f"{path}.rows[{ri}][{ci}]", _CELL_KEYS,
                        need_text))
                    if isinstance(cell, dict) and "delta" in cell:
                        d = cell["delta"]
                        if not isinstance(d, dict) or "text" not in d:
                            issues.append(
                                f"{path}.rows[{ri}][{ci}].delta: needs "
                                f"a {{text, dir}} dict")
                        else:
                            unknown = set(d) - _DELTA_KEYS
                            if unknown:
                                issues.append(
                                    f"{path}.rows[{ri}][{ci}].delta: "
                                    f"unknown keys {sorted(unknown)}")
    elif t == "two_column":
        for side in ("left_rows", "right_rows"):
            if not isinstance(sec.get(side), list):
                issues.append(f"{path}.{side}: missing list")
            else:
                for ri, row in enumerate(sec[side]):
                    issues.extend(_kpi_row_issues(
                        row, f"{path}.{side}[{ri}]"))
    elif t == "ratio_grid":
        cats = sec.get("categories")
        if not isinstance(cats, list):
            issues.append(f"{path}.categories: missing list")
        else:
            for gi, c in enumerate(cats):
                if not isinstance(c, dict) or not isinstance(c.get("items"), list):
                    issues.append(f"{path}.categories[{gi}]: needs 'items'")
                    continue
                for ii, item in enumerate(c["items"]):
                    issues.extend(_kpi_row_issues(
                        item, f"{path}.categories[{gi}].items[{ii}]"))
    elif t == "sustentabilidade":
        # [v2.2.2.1] the proventos head-pair badge card — validate_section
        # checks the shared fields (title + the badge chip) and reports
        # keys outside the documented vocabulary; the optional *_br
        # numbers stay lenient (the renderer prints what exists).
        if not isinstance(sec.get("title"), str):
            issues.append(f"{path}.title: needs a str")
        if not isinstance(sec.get("badge"), str):
            issues.append(f"{path}.badge: needs a str (a validade)")
        unknown = set(sec) - _SUST_KEYS
        if unknown:
            issues.append(f"{path}: unknown keys {sorted(unknown)}")
    elif t == "consistencia":
        # [v2.2.2.1] the "é pagador confiável?" card — the
        # classification badge + the inline nums line.
        if not isinstance(sec.get("title"), str):
            issues.append(f"{path}.title: needs a str")
        if not isinstance(sec.get("classification"), str):
            issues.append(f"{path}.classification: needs a str")
        nums = sec.get("nums")
        if nums is not None:
            # [v2.2.2.2] openai's LOW — the declared shape is
            # nums: [str, …] (the error message itself says list[str])
            # but the check only pinned the LIST half: an object
            # element sailed through and the renderer's
            # .join(' · ') printed "[object Object]" — a hole in the
            # validator, not a payload defect. None stays valid (the
            # card's own empty state).
            if not isinstance(nums, list):
                issues.append(f"{path}.nums: needs a list[str]")
            else:
                for ni, item in enumerate(nums):
                    if not isinstance(item, str):
                        issues.append(
                            f"{path}.nums[{ni}]: needs a str "
                            f"(got {type(item).__name__})")
        unknown = set(sec) - _CONS_KEYS
        if unknown:
            issues.append(f"{path}: unknown keys {sorted(unknown)}")
    elif t == "heatmap":
        rows = sec.get("rows")
        if not isinstance(rows, list):
            issues.append(f"{path}.rows: missing list")
        else:
            # [v2.0.9] The heatmap CELLS join the guard (the v2.0.8
            # round checked the rows list only): a dict cell needs
            # `text` and reads {bg, color, tooltip} — the exact shape
            # the gap cells carry since the matrix revert. Strings
            # stay valid (the histórico quartile cells are plain
            # "22,94%" strings by design).
            for ri, r in enumerate(rows):
                if not isinstance(r, list):
                    issues.append(f"{path}.rows[{ri}]: must be a list")
                    continue
                # [v2.0.10] Length-1 rows are label-only (nothing to
                # validate as a cell — and the old path said "index 1"
                # for the label at 0; deepseek's P3). Skip them.
                if len(r) < 2:
                    continue
                for ci, cell in enumerate(r[1:]):
                    issues.extend(_cell_issues(
                        cell, f"{path}.rows[{ri}][{ci + 1}]", _HEAT_KEYS))
    return issues


def validate_payload(payload: Any) -> list[str]:
    """Validate a full subtab payload (flat / grouped / all-metrics /
    error). Returns violation strings (empty = valid)."""
    issues: list[str] = []
    if not isinstance(payload, dict):
        return ["payload: not a dict"]
    if "_error" in payload:
        return issues  # error shape is always valid

    if "groups" in payload:
        groups = payload["groups"]
        if not isinstance(groups, list):
            return ["payload.groups: not a list"]
        for gi, g in enumerate(groups):
            gp = f"groups[{gi}]"
            if not isinstance(g, dict) or not isinstance(g.get("name"), str):
                issues.append(f"{gp}: needs a name")
                continue
            if "metrics" in g:  # all-metrics variant
                if not isinstance(g["metrics"], list):
                    issues.append(f"{gp}.metrics: not a list")
                elif any(not _is_kpi(m) for m in g["metrics"]):
                    issues.append(f"{gp}.metrics: every item needs "
                                  "label + value")
            elif "subsections" in g:
                subs = g["subsections"]
                if not isinstance(subs, list):
                    issues.append(f"{gp}.subsections: not a list")
                    continue
                for si, s in enumerate(subs):
                    sp = f"{gp}.subsections[{si}]"
                    if not isinstance(s, dict) or not s.get("name"):
                        issues.append(f"{sp}: needs a name")
                        continue
                    for sec in s.get("sections") or []:
                        issues.extend(validate_section(sec, f"{sp}.section"))
            elif "sections" in g:
                for sec in g["sections"] or []:
                    issues.extend(validate_section(sec, f"{gp}.section"))
            else:
                issues.append(f"{gp}: needs sections, subsections or metrics")
        return issues

    # FLAT shape
    if "kpis" in payload:
        kpis = payload["kpis"]
        if not isinstance(kpis, list):
            issues.append("payload.kpis: not a list")
        elif any(not _is_kpi(k) for k in kpis):
            issues.append("payload.kpis: every item needs label + value")
    if "sections" in payload:
        sections = payload["sections"]
        if not isinstance(sections, list):
            issues.append("payload.sections: not a list")
        else:
            for i, sec in enumerate(sections):
                issues.extend(validate_section(sec, f"sections[{i}]"))
    elif "kpis" not in payload:
        issues.append("payload: needs kpis and/or sections (or groups)")
    return issues
