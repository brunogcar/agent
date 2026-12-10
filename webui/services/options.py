"""webui/services/options.py — Opções tab data service.

[v1.8] The B3 options view for the company page — a reorganized take on
the static ``PETR4_options_dashboard.html`` reference (which was built by
skills/b3/options/modes/dashboard.py). Same data layer (cotahist_derivatives
+ derivatives.db + instruments.db + SGS Selic + Black-Scholes IV), but
organized around the questions an options investor asks, not around the
six flat tabs of the static report:

  overview   → "where does the options market stand?"  (KPIs + P/C chart)
  chain      → "what's quoted?"   (maturity pills + Calls|Puts side by side)
  activity   → "what's trading / being exercised?"
  iv         → "what does the market price?"  (smile + term structure)
  positions  → "who's positioned where?"  (OI walls + coverage)

Every method returns the v1.7 FLAT contract payload
(``{"ticker", "status": "ok", "kpis"?, "sections", "maturities"?,
"active_maturity"?}``). ``maturities``/``active_maturity`` are extra keys
the contract validator ignores — the client (renderOptSubtab) reads them
to draw the maturity pill bar and refetch with ``?maturity=YYYY-MM-DD``.

Graceful degradation mirrors the skill's contract: a missing DB drops just
the sections that need it (open_positions KPIs become "-", the OI columns
show "-"); total failure (no cotahist_derivatives at all) returns the
canonical ``_error`` payload telling the user which source to sync.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.b3.cotahist.derivatives_query import (
    available_maturities,
    exercise_summary,
    options_chain,
    put_call_ratio,
    volume_by_strike,
)
from data_sources.b3.api.query_engine import open_positions as _open_positions
# [v2.1.9] the per-RptDt history (the Evolução subtab — the user's
# workbook's daily row: one composite-medium snapshot per reporting date).
from data_sources.b3.api.query_engine import (
    open_positions_history as _open_positions_history,
)
from skills.b3.options.helpers import (
    format_brl,
    format_int,
    format_pct,
    format_value,
)
# Black-Scholes inputs + IV engine (imported from the skill — private names,
# but stable within the repo; duplicating the Selic/spot/IV plumbing here
# would fork the numerics).
from skills.b3.options.modes.dashboard import (  # noqa: PLC2701 — see above
    _compute_iv_for_option,
    _fetch_selic_rate,
    _fetch_spot_price,
    _iv_color,
    _iv_text_color,
)

# Accent colors (same palette as the static dashboard / the rest of the UI).
_COLOR_CALL = "#22c55e"   # green — calls
_COLOR_PUT = "#ef4444"    # red   — puts
_COLOR_REF = "#9ca3af"    # gray  — reference line at 1.0
_COLOR_RATIO = "#3b82f6"  # blue  — P/C ratio line
# [v2.1.10] The Evolução workbook chart's own hexes (the user's
# opcoes.png/ratio.png — read straight from the Google Sheets export:
# the counts pair #6FA8DC blue bars + #F1C232 yellow stepped area; the
# ratio columns #6AA84F / #F1C232 / #CC0000; the diff lines dark).
_COLOR_COUNT_CALL = "#6FA8DC"          # Séries Calls — blue bars
_COLOR_COUNT_PUT = "#F1C232"           # Séries Puts — yellow stepped area
_COLOR_COUNT_PUT_FILL = "rgba(241, 195, 50, 0.22)"
_COLOR_RATIO_G = "#6AA84F"             # razão > 1 — green column
_COLOR_RATIO_Y = "#F1C232"             # razão = 1 — yellow column
_COLOR_RATIO_R = "#CC0000"             # razão < 1 — red column
_COLOR_DIFF = "#334155"                # diff composto — solid dark line
_COLOR_DIFF_ALT = "#64748b"            # diff séries — dashed gray-blue line

# Chain tables: top-N rows by volume (the static dashboard dumps every
# row — 151 calls + 124 puts straight into a 3.2 MB HTML file; the WebUI
# caps + lets the user sort). Positions tables: top-N by open interest.
_CHAIN_CAP = 30
_POS_CAP = 50

# Term-structure heatmap caps: strikes within ±25% of spot and the nearest
# 8 future expiries (the static version renders 615×291 — unreadable).
_HEAT_STRIKE_WINDOW = 0.25
_HEAT_MATURITY_CAP = 8

# Maturity pill bar cap: B3 lists monthlies + weeklies (PETR has ~290
# distinct expiries) — the bar shows only the nearest futures.
_MATURITY_PILL_CAP = 12


# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import fmt_date as _fmt_date


def _num2(v) -> str:
    """[v2.2.0] A bare PT-BR number ("45,67") — the Banda cell's own
    format (the column HEADER carries the R$ unit now, the compact
    single line must not repeat it twice)."""
    return format_brl(v).replace("R$ ", "") if v is not None else "-"


def _log_err(where: str, e: BaseException) -> None:
    print(f"[webui-options] {where}: {type(e).__name__}: {e}",
          file=__import__("sys").stderr)


def _safe(fn, **kwargs) -> dict:
    """Call a query-engine function defensively (same normalization the
    skill's dashboard uses: any failure → {"status": "error", "error": …}
    so one broken DB degrades sections, never the whole tab)."""
    try:
        return fn(**kwargs)
    except Exception as e:  # noqa: BLE001 — degrade, don't crash the tab
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}


def _underlying(ticker: str) -> str:
    """PETR4 / petr → PETR (4-letter underlying code)."""
    t = (ticker or "").upper().rstrip("0123456789")
    return t if len(t) >= 4 else (ticker or "").upper()


# [v2.1.14] THE EXACT ON/PN CLASS — the honest class disclosure for a
# response from the class-aware engines: "exact" says the page reads its
# OWN class's book; "unavailable" says the ROOT book answered (both
# classes mixed) and the page must say so — never a silent mixed read.
def _class_note(res: dict, u: str) -> str:
    cf = res.get("class_filter") if isinstance(res, dict) else None
    if cf == "exact":
        c = res.get("underlying_class") or ""
        return f" Livro da própria classe {c} (metadados B3 por série)."
    if cf == "unavailable":
        c = res.get("underlying_class") or ""
        return (f" ⚠️ Classe {c} sem metadados — lendo o livro raiz {u} "
                f"({u}3+{u}4 combinados), não só {c}.")
    return ""


# [v2.1.14] THE HELD-CONTRACT PIN — the user's option positions, from
# the Carteira replay (offline store read; a failure pins nothing —
# the pin is a bonus, never a blocker). Returns the HELD option tickers
# whose root matches the company (PETRA215 → PETR), with the net
# quantity each (signed — a lançador holds a negative qty).
#
# [v2.2.0.1] THE ALWAYS-EMPTY "Cart." COLUMN — the user's report
# ("first column is called Cart. but for both tables its empty, not a
# single entry"): the old pattern `^{u}[A-X]\d{2,3}[05]?$` capped the
# digit run at 4 — the B3 series code grew a 4-digit strike (×100) +
# check digit (5 digits total, e.g. PETRH38501), so every MODERN held
# series failed the match and the pin never fired. The shape is now
# root + series letter + 2–5 digits (the whole real B3 vocabulary —
# old 2-digit strikes through 4-digit+check). Share/unit tickers still
# never match: their suffixes are digits directly after the root,
# with NO letter between (PETR4/PETR11/PETR3 …).
def _held_option_tickers(u: str) -> dict[str, float]:
    if not u:
        return {}
    try:
        import re
        from webui.services.portfolio import portfolio_service
        snap = portfolio_service._snapshot()
        accounts = snap.get("accounts", [])
        held: dict[str, float] = {}
        for acc in accounts:
            acc_txs = [t for t in snap.get("txs", [])
                       if t.get("account_id") == acc.get("id")]
            if not acc_txs:
                continue
            raw, _shorts = portfolio_service._replay_for(
                acc["id"], acc_txs, rev=snap["rev"])
            for tk, pos in raw.items():
                qty = pos.get("qty", 0.0)
                if abs(qty) > 1e-9 and tk.startswith(u):
                    k = (tk or "").upper()
                    held[k] = held.get(k, 0.0) + qty
        # Only OPTION tickers — root + series letter + 2–5 digits
        # (the share itself PETR4/PETR11 has digits right after the
        # root, no letter, and never matches).
        # [v2.2.0.2] openai F15 — the series letter is A–X (A–L
        # calls, M–X puts — the convention table below this very
        # function); Y/Z never ride a B3 option series and are
        # no longer pinned.
        pat = re.compile(rf"^{u}[A-X]\d{{2,5}}$")
        return {t: q for t, q in held.items() if pat.match(t)}
    except Exception:
        return {}


def _err_section(title: str, message: str) -> dict[str, Any]:
    """A visible-but-graceful "this piece is unavailable" block — a table
    section with the message as description (the contract has no error
    section type; an empty-looking render hides problems, this doesn't)."""
    return table_section(title, ["—"], [["—"]], description=message)


# ── [v2.2.0.1] THE SPREADSHEET HEATMAP RAMP ─────────────────────────────
# The user's own conditional-format convention (their Google Sheets):
#   min value   → light red 3   (#EA9999 — the palette name they used)
#   percentile 50 → light yellow (#FFF2CC)
#   max value   → dark green 1   (#38761D)
# linear in between, half by half; the text flips to white once the
# green darkens (the AA pair, the same one the DPA palette carries).
_HEAT_MIN = (0xEA, 0x99, 0x99)      # light red 3
_HEAT_MED = (0xFF, 0xF2, 0xCC)      # light yellow
_HEAT_MAX = (0x38, 0x76, 0x1D)      # dark green 1

# [v2.2.0.3] THE LIGHT RAMP (the user's second Google-Sheets palette:
# "min value, light red 1 / percentile 50, yellow / max value, light
# green 1" — the cadeia Volume financeiro and the posições OI
# columns). One ramp vocabulary per column, the same machinery.
_HEAT_L_MIN = (0xF4, 0xCC, 0xCC)    # light red 1
_HEAT_L_MED = (0xFF, 0xD9, 0x66)    # yellow (light yellow 3)
_HEAT_L_MAX = (0xD9, 0xEA, 0xD3)    # light green 1


def _heat_hex(t: float, a: tuple, b: tuple) -> str:
    """Linear RGB interpolation between two anchors at t ∈ [0, 1]."""
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    mix = [round(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    return "#{:02x}{:02x}{:02x}".format(*mix)


def _heat_bg(v: float, vmin: float, vmed: float, vmax: float,
             ramp: tuple = (_HEAT_MIN, _HEAT_MED, _HEAT_MAX)) -> str:
    """The ramp: red → yellow on [min, p50], yellow → green on [p50, max].

    [v2.2.0.2] openai F6 — THE TIED-ENDPOINT CASES: a median that TIES
    an endpoint used to collapse the whole column onto one half-ramp
    ([1, 2, 2] painted the max YELLOW — vmed == vmax sent every value
    down the red→yellow branch; [1, 1, 2] painted the min YELLOW).
    The anchors are now guaranteed: the MIN always reads light red 3,
    the MAX always reads dark green 1, a degenerate half reads the
    other direction as one straight ramp, and the all-equal column
    keeps its flat yellow.
    [v2.2.0.3] ``ramp`` — the (min, med, max) RGB anchor triplet;
    the light-1 palette rides the same guarantees.
    """
    cmin, cmed, cmax = ramp
    if vmax <= vmin:
        return "#{:02x}{:02x}{:02x}".format(*cmed)  # flat = median
    if v >= vmax:
        return "#{:02x}{:02x}{:02x}".format(*cmax)  # the max anchor
    if v <= vmin:
        return "#{:02x}{:02x}{:02x}".format(*cmin)  # the min anchor
    if vmed >= vmax:
        # the yellow→green half collapsed: one red→yellow ramp.
        return _heat_hex((v - vmin) / (vmax - vmin), cmin, cmed)
    if vmed <= vmin:
        # the red→yellow half collapsed: one yellow→green ramp.
        return _heat_hex((v - vmin) / (vmax - vmin), cmed, cmax)
    if v <= vmed:
        return _heat_hex((v - vmin) / (vmed - vmin), cmin, cmed)
    return _heat_hex((v - vmed) / (vmax - vmed), cmed, cmax)


def _heat_text(bg: str) -> str:
    """White only when it actually MEETS AA on the background.

    [v2.2.0.2] openai F12 — the old 0.55 luma threshold flipped to
    white at ~#7B9F58, where white reads only 3.02:1 (the AA target
    for normal text is 4.5:1; the DARK pair still read 4.85:1 there).
    The flip is now a real WCAG relative-luminance contrast check:
    white when (1.0 + 0.05) / (L + 0.05) ≥ 4.5, the dark pair
    otherwise — the readable text stays on the mid greens that
    failed the old check.
    [v2.2.0.4] openai F4 — the fixed #1f2937 fallback missed AA on
    two Dias anchors (#E06666 4,38:1 and #3D85C6 3,75:1): when white
    fails, the dark pick is now the BEST CONTRAST among the theme's
    #1f2937 and pure #000000 (black clears 6,26:1 and 5,37:1 on the
    two failing anchors), so every anchor the scales ship reads
    ≥ 4,5:1 selected.
    """
    try:
        r, g, b = (int(bg[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, IndexError):
        return "#1f2937"

    def _lum(channel: int) -> float:
        c = channel / 255.0
        return (c / 12.92 if c <= 0.04045
                else ((c + 0.055) / 1.055) ** 2.4)

    def _lum_rgb(channels: tuple) -> float:
        return (0.2126 * _lum(channels[0])
                + 0.7152 * _lum(channels[1])
                + 0.0722 * _lum(channels[2]))

    L = _lum_rgb((r, g, b))
    if (1.05 / (L + 0.05)) >= 4.5:
        return "#ffffff"
    # [v2.2.0.4] the dark side competes: #1f2937 stays the pick when
    # IT clears AA (every pale anchor), pure black takes the anchors
    # the softer dark misses (F4's #E06666 / #3D85C6); the best of
    # the two is the floor for anything in between.
    best, best_c = "#1f2937", 0.0
    for cand in ((0x1f, 0x29, 0x37), (0x00, 0x00, 0x00)):
        lf = _lum_rgb(cand)
        lo, hi = min(L, lf), max(L, lf)
        c = (hi + 0.05) / (lo + 0.05)
        if c >= 4.5:
            return "#{:02x}{:02x}{:02x}".format(*cand)
        if c > best_c:
            best, best_c = "#{:02x}{:02x}{:02x}".format(*cand), c
    return best


def _heat_column(rows: list[list], values: list, col: int,
                 label: str,
                 ramp: tuple = (_HEAT_MIN, _HEAT_MED, _HEAT_MAX),
                 names: tuple = ("vermelho claro", "amarelo",
                                 "verde escuro"),
                 fmt=format_int) -> None:
    """Paint one table column with the ramp (in place, over the VISIBLE
    rows): each numeric cell becomes {text, heat: {bg, color}, tooltip}
    carrying its own value + the column's min/med/max — the spreadsheet
    read, one tooltip deep. Non-numeric cells (a "-") stay untouched.

    `values` aligns 1:1 with `rows` (None where the cell has no number).
    [v2.2.0.3] ``ramp`` + ``names`` + ``fmt`` — the light-1 palette
    rides the same machinery with its own tooltip color names and its
    own cell formatter (the cadeia's volume reads format_brl).
    """
    nums = [v for v in values if isinstance(v, (int, float))]
    if len(nums) < 2:
        return  # a 0/1-point column has no ramp worth painting
    srt = sorted(nums)
    vmin, vmax = srt[0], srt[-1]
    mid = len(srt) // 2
    vmed = (srt[mid - 1] + srt[mid]) / 2.0 if len(srt) % 2 == 0 else srt[mid]
    stats = (f"Faixa da coluna {label}: mín "
             + fmt(vmin) + " · mediana " + fmt(vmed)
             + " · máx " + fmt(vmax)
             + f" — {names[0]} = menor, {names[1]} = mediana, "
             + names[2] + " = maior.")
    for row, v in zip(rows, values):
        if not isinstance(v, (int, float)) or col >= len(row):
            continue
        bg = _heat_bg(float(v), vmin, vmed, vmax, ramp)
        row[col] = {"text": fmt(v), "tooltip": stats,
                    "heat": {"bg": bg, "color": _heat_text(bg)}}


# [v2.2.0.3] THE DIAS COLOR SCHEME (the user's uploaded dias.png — the
# Google-Sheets conditional-format rules for the posições' Dias column,
# read rule-by-rule from the screenshot: OCR over every "Value is
# between …" block + pixel sampling of each rule's own swatch): an
# 18-STEP discrete scale, bright red at the short end (≤1 dia =
# vencendo) through roses/pinks (2-10), gold/yellow (10-30) and the
# green ladder (30-100) to the blue ladder at the long end (>400) —
# every hex the sheet's own Google-Docs palette anchors (the sheet
# itself uses #FFE599 on BOTH the 15-20 and the 20-25 bands — kept
# verbatim, faithful to the upload). The text color rides the same
# WCAG flip as the heat cells (white on the dark navy/red/deep-green
# anchors, dark elsewhere).
_DIAS_STEPS: tuple[tuple[int, str], ...] = (
    (1, "#CC0000"), (2, "#E06666"), (5, "#EA9999"), (10, "#F4CCCC"),
    (15, "#F1C232"), (20, "#FFE599"), (25, "#FFE599"), (30, "#FFF2CC"),
    (40, "#D9EAD3"), (50, "#B6D7A8"), (60, "#93C47D"), (70, "#6AA84F"),
    (80, "#38761D"), (100, "#274E13"), (200, "#9FC5E8"), (300, "#6FA8DC"),
    (400, "#3D85C6"), (10 ** 9, "#073763"),
)


def _dias_cell(days: Any) -> Any:
    """One Dias cell on the dias.png 18-step scale: days ≤ bound takes
    that step's color (≤1 → #CC0000 … >400 → #073763). A non-numeric
    day stays the plain format_int read ("-" keeps its own meaning)."""
    if not isinstance(days, (int, float)):
        return format_int(days)
    d = float(days)
    hexc = _DIAS_STEPS[-1][1]
    for bound, cand in _DIAS_STEPS:
        if d <= bound:
            hexc = cand
            break
    # [v2.2.0.4] openai F9 — the >400 band is UNBOUNDED: the 10⁹
    # sentinel was a FINITE bound (a value past it fell through to the
    # raw number, breaking the heat-cell contract the renderer pins) —
    # anything above the last bound wears the last color.
    return {"text": format_int(days),
            "tooltip": ("Dias até o vencimento — vermelho = "
                        "vencendo, amarelo = meio do caminho, "
                        "verde/azul = longo prazo (escala "
                        "dias.png)."),
            "heat": {"bg": hexc, "color": _heat_text(hexc)}}


def _pc_ratio_cell(ratio: Any) -> Any:
    """[v2.2.0.3] the P/C Ratio traffic light (the user's ask): > 1
    verde (fluxo comprando puts — defensivo), = 1 amarelo, < 1 vermelho
    (fluxo comprando calls). A missing ratio stays the plain "-"."""
    if not isinstance(ratio, (int, float)):
        return format_value(ratio, "ratio")
    r = float(ratio)
    txt = format_value(r, "ratio")
    if abs(r - 1.0) < 1e-9:
        return {"text": txt, "cls": "val-warn"}
    return {"text": txt, "cls": "val-pos" if r > 1.0 else "val-neg"}


class OptionsService:
    """Opções data service — one method per lazy subtab.

    All queries are read-only SQLite against the synced DBs; no caching
    (the queries are single-digit ms on the derivatives tables and the
    tab is lazy-loaded per ticker).
    """

    # ── shared helpers ────────────────────────────────────────────────────

    def _maturity_pills(self, u: str, tk: str = "") -> tuple[list[str], str]:
        """Future expiries for the pill bar + the default (nearest).

        Returns (maturities, active). Empty list when the DB has none —
        callers then omit the pill bar entirely.
        [v2.1.14] The full ticker rides the engine when given: the pill
        counts read the class's own book (a PETR4 page's "12 séries"
        means 12 PETR4 series, not the mixed PETR root count).
        """
        res = _safe(available_maturities, underlying=(tk or u))
        if res.get("status") != "ok":
            return [], ""
        today = _dt.date.today().isoformat()
        mats = sorted({m["maturity"] for m in res.get("maturities", [])
                       if m.get("maturity") and m["maturity"] >= today})
        if not mats:  # all expired (stale sync) → fall back to the last one
            all_m = sorted({m["maturity"] for m in res.get("maturities", [])
                            if m.get("maturity")})
            # [v2.1.10] deepseek 1 — the bar showed the LATEST pill but
            # selected the EARLIEST maturity (all_m[0]): a stale sync
            # opened the OLDEST chain with no pill highlighted. Both
            # ends now read the SAME (latest) maturity.
            return (all_m[-1:], all_m[-1]) if all_m else ([], "")
        return mats[:_MATURITY_PILL_CAP], mats[0]

    @staticmethod
    def _fmt_mat(m: str) -> str:
        """2026-09-18 → 18/09/26 (compact pill + heatmap header)."""
        try:
            return _dt.date.fromisoformat(m).strftime("%d/%m/%y")
        except ValueError:
            return m

    def _pc_chart(self, obs: list[dict]) -> dict[str, Any]:
        """The dual-axis Put/Call chart config (calls/puts bars on y,
        P/C ratio line on y1, dashed reference at 1.0)."""
        labels = [o["ref_date"] for o in obs]
        return {
            "type": "bar",
            "data": {
                "labels": labels,
                "datasets": [
                    {
                        "label": "Volume Calls", "type": "bar",
                        "data": [o.get("call_volume", 0) or 0 for o in obs],
                        "backgroundColor": _COLOR_CALL,
                        "yAxisID": "y", "order": 3, "borderWidth": 0,
                    },
                    {
                        "label": "Volume Puts", "type": "bar",
                        "data": [o.get("put_volume", 0) or 0 for o in obs],
                        "backgroundColor": _COLOR_PUT,
                        "yAxisID": "y", "order": 2, "borderWidth": 0,
                    },
                    {
                        "label": "P/C Ratio", "type": "line",
                        "data": [o.get("ratio") for o in obs],
                        "borderColor": _COLOR_RATIO,
                        "backgroundColor": _COLOR_RATIO,
                        "yAxisID": "y1", "order": 1,
                        "pointRadius": 0, "pointHoverRadius": 3,
                        "borderWidth": 1.5, "tension": 0.2,
                    },
                    {
                        "label": "Referência (1,0)", "type": "line",
                        "data": [1.0] * len(labels),
                        "borderColor": _COLOR_REF,
                        "borderDash": [6, 4], "borderWidth": 1.2,
                        "yAxisID": "y1", "order": 0,
                        "pointRadius": 0,
                    },
                ],
            },
            "options": {
                "scales": {
                    "x": {"ticks": {"maxTicksLimit": 12}},
                    "y": {"beginAtZero": True, "position": "left",
                          "title": {"display": True, "text": "Volume (R$)"}},
                    "y1": {"position": "right", "beginAtZero": True,
                           "grid": {"drawOnChartArea": False},
                           "title": {"display": True, "text": "P/C Ratio"}},
                },
            },
        }

    # ── 1/5: Visão Geral ──────────────────────────────────────────────────

    def overview(self, ticker: str) -> dict[str, Any]:
        """The empty-KPI-grid fix: the market's state on one screen.

        6 KPI cards (Spot / Próx. Vencimento / OI Total / P/C hoje /
        Call-Put OI / Cobertura) + the 90-pregões P/C chart (range bar) +
        Últimas Observações paired with Resumo CALL vs PUT.
        """
        tk = (ticker or "").upper()
        u = _underlying(tk)
        sections: list[dict[str, Any]] = []
        kpis: list[dict[str, Any]] = []

        # Spot (cotahist equities) — everything degrades around it.
        spot, spot_ref = None, None
        try:
            spot, spot_ref = _fetch_spot_price(u)
        except Exception as e:  # noqa: BLE001
            _log_err("overview spot", e)

        # P/C ratio (90 pregões) — the chart + today's KPI.
        # [v2.1.14] The FULL ticker rides the engines: a PETR4 page
        # reads the PETR4 book (the class resolution in the engines).
        pc = _safe(put_call_ratio, underlying=tk, days=90)
        pc_ok = pc.get("status") == "ok" and pc.get("observations")
        obs = (pc.get("observations") or []) if pc_ok else []

        # Open positions (derivatives.db) — OI KPIs + CALL vs PUT resumo.
        op = _safe(_open_positions, underlying=tk)
        op_ok = op.get("status") == "ok"
        summary = op.get("summary", {}) if op_ok else {}
        by_strike = op.get("by_strike", []) if op_ok else []
        op_ref = op.get("refdate", "-") if op_ok else "-"

        call_sum = summary.get("CALL", {}) or {}
        put_sum = summary.get("PUT", {}) or {}
        total_oi = (call_sum.get("oi", 0) or 0) + (put_sum.get("oi", 0) or 0)
        call_oi = call_sum.get("oi", 0) or 0
        put_oi = put_sum.get("oi", 0) or 0
        cp_oi = (put_oi / call_oi) if call_oi > 0 else None
        ttl = (call_sum.get("total", 0) or 0) + (put_sum.get("total", 0) or 0)
        cov = (call_sum.get("covered", 0) or 0) + (put_sum.get("covered", 0) or 0)
        cov_pct = (cov / ttl * 100.0) if ttl > 0 else None

        # Next maturity + days to expiry.
        mats, active = self._maturity_pills(u, tk)
        days_to = ""
        if active:
            try:
                days_to = str((_dt.date.fromisoformat(active)
                               - _dt.date.today()).days)
            except ValueError:
                days_to = ""

        if not pc_ok and not op_ok and spot is None:
            return error_payload(
                tk, "Sem dados de opções — sincronize a fonte b3_cotahist "
                    "(derivativos) e b3_derivatives (posições abertas).")

        # ── KPI cards ─────────────────────────────────────────────────
        kpis = [
            kpi("Spot", format_brl(spot) if spot is not None else "-",
                f"Último fechamento do ativo-objeto no cotahist"
                + (f" (ref: {_fmt_date(spot_ref)})" if spot_ref else "")),
            kpi("Próx. Vencimento",
                (self._fmt_mat(active) + (f" · {days_to}d" if days_to else ""))
                if active else "-",
                "Vencimento mais próximo com opções listadas (dias corridos "
                "até o vencimento)."),
            kpi("P/C Ratio (volume)",
                format_value(obs[-1].get("ratio"), "ratio") if obs else "-",
                "Volume de puts / volume de calls no último pregão. "
                "> 1 = bearish (mais puts); < 1 = bullish (mais calls)."),
            kpi("OI Total",
                format_int(total_oi) if op_ok else "-",
                "Interesse aberto somado (calls + puts), do derivatives.db "
                f"(ref: {_fmt_date(op_ref)})."),
            # [v2.1.14] openai P1 — RENAMED: the value IS put/call
            # (put_oi / call_oi); the old "Call/Put OI" label read the
            # ratio backwards (a >1 read as call-heavy when it meant
            # put-heavy).
            kpi("Put/Call OI",
                format_value(cp_oi, "ratio") if cp_oi is not None else "-",
                "OI de puts / OI de calls. > 1 = mais posições em puts "
                "(bearish); < 1 = mais em calls (bullish)."),
            kpi("Cobertura",
                format_pct(cov_pct / 100.0) if cov_pct is not None else "-",
                "Posições cobertas (com lastro em ação) / total de posições."),
        ]

        # ── P/C chart + últimas observações ───────────────────────────
        if obs:
            sections.append(chart_section(
                f"Put/Call Ratio — {u}",
                self._pc_chart(obs),
                description=(
                    "Volume de calls (verde) + puts (vermelho) no eixo "
                    "esquerdo + razão P/C (azul) no direito. 90 pregões. "
                    "Ratio > 1,0 = bearish (mais puts); < 1,0 = bullish "
                    "(mais calls). Linha tracejada cinza = referência 1,0."
                    + _class_note(pc, u)
                ),
                # extra key: the client adds the Tudo/…/1M range bar
                # and filters client-side from chart_data (v1.7.2 pattern).
            ))
            sections[-1]["price_range_selector"] = True

            last15 = list(reversed(obs))[:15]
            # [v2.2.0.3] THE USER'S HEATMAP ASKS on the Últimas
            # Observações table: Vol. Calls (R$) and Vol. Puts (R$)
            # wear the STANDARD spreadsheet ramp (min = light red 3 ·
            # mediana = light yellow · máx = dark green 1 — the same
            # anchors the cadeia Coberta/Descoberta columns already
            # wear) and the P/C Ratio column reads its own traffic
            # light (> 1 verde · = 1 amarelo · < 1 vermelho). The table
            # is COLLAPSIVE (the ask right under the heatmap one).
            obs_rows = [[
                _fmt_date(o["ref_date"]),
                o.get("call_volume", 0),
                o.get("put_volume", 0),
                _pc_ratio_cell(o.get("ratio")),
            ] for o in last15]
            _heat_column(obs_rows, [r[1] for r in obs_rows], 1,
                         "Vol. Calls (R$)")
            _heat_column(obs_rows, [r[2] for r in obs_rows], 2,
                         "Vol. Puts (R$)")
            for r in obs_rows:
                # a genuinely non-numeric day (no volume at all) reads
                # "-"; a zero stays the heat cell's red-min "0".
                for i in (1, 2):
                    if not isinstance(r[i], dict):
                        r[i] = (format_int(r[i])
                                if isinstance(r[i], (int, float)) else "-")
            obs_sec = table_section(
                f"Últimas Observações — {u}",
                ["Data", "Vol. Calls (R$)", "Vol. Puts (R$)", "P/C Ratio"],
                obs_rows,
                description="Últimas 15 observações diárias (mais recente "
                            "primeiro). P/C > 1 = fluxo comprando puts "
                            "(defensivo); < 1 = fluxo comprando calls.",
            )
            obs_sec["sortable"] = True
            obs_sec["collapsed"] = True  # [v2.2.0.3] collapsive
            if op_ok:
                obs_sec["pair_with_next"] = True  # side by side w/ resumo
            sections.append(obs_sec)

        # ── Resumo CALL vs PUT (promoted from the bottom of the static
        #    tab 6 — it answers "who's positioned" in one glance) ──────
        if op_ok:
            resumo_rows = [
                [ot,
                 format_int((summary.get(ot) or {}).get("covered", 0)),
                 format_int((summary.get(ot) or {}).get("blocked", 0)),
                 format_int((summary.get(ot) or {}).get("uncovered", 0)),
                 format_int((summary.get(ot) or {}).get("total", 0)),
                 format_int((summary.get(ot) or {}).get("holders", 0)),
                 format_int((summary.get(ot) or {}).get("writers", 0))]
                for ot in ("CALL", "PUT")
            ]
            sections.append(table_section(
                f"Resumo CALL vs PUT — {u}",
                ["Tipo", "Coberta", "Travada", "Descoberta", "Total",
                 "Titulares", "Lançadores"],
                resumo_rows,
                description=(
                    f"Comparação CALL vs PUT (ref: {_fmt_date(op_ref)}). Coberta = "
                    "lastro em ação (covered); Travada = garantia em "
                    "cash/bloqueada (locked); Descoberta = sem lastro "
                    "(naked). Titulares = compradores; Lançadores = "
                    "vendedores." + _class_note(op, u)
                ),
            ))
        elif obs:
            sections.append(_err_section(
                f"Posições em Aberto — {u}",
                "derivatives.db indisponível — sincronize a fonte "
                "b3_derivatives para ver o resumo de posições (OIs, "
                "cobertura, titulares/lançadores)."))

        # OI walls chart — the single most useful positions visual, cheap
        # to add here and it belongs on the overview.
        if by_strike:
            sections.append(chart_section(
                f"Interesse Aberto por Strike — {u}",
                {
                    "type": "bar",
                    "data": {
                        "labels": [format_brl(s.get("strike"))
                                   for s in by_strike],
                        "datasets": [
                            {"label": "OI Calls", "data":
                             [s.get("call_oi", 0) for s in by_strike],
                             "backgroundColor": _COLOR_CALL,
                             "borderWidth": 0},
                            {"label": "OI Puts", "data":
                             [s.get("put_oi", 0) for s in by_strike],
                             "backgroundColor": _COLOR_PUT,
                             "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"ticks": {"maxTicksLimit": 25}},
                        "y": {"beginAtZero": True, "title": {
                            "display": True,
                            "text": "Open Interest (contratos)"}},
                    }},
                },
                description=(
                    f"Open Interest por strike (ref: {_fmt_date(op_ref)}). Barras verdes "
                    "= calls; vermelhas = puts. Concentrações de OI indicam "
                    "'paredões' de suporte (puts) ou resistência (calls)."
                ),
            ))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 2/5: Cadeia ───────────────────────────────────────────────────────

    def chain(self, ticker: str, maturity: str = "") -> dict[str, Any]:
        """The full quote ladder — maturity pills + Calls|Puts side by side.

        The static dashboard hard-locked the nearest expiry; here every
        future expiry is one pill click away (server refetch). Tables cap
        at the top 30 by volume (the note shows the real total — the
        static file shipped all 275 rows into the DOM).
        """
        tk = (ticker or "").upper()
        u = _underlying(tk)

        mats, default_mat = self._maturity_pills(u, tk)
        active = maturity if maturity in mats else default_mat

        # [v2.1.14] The FULL ticker rides the engines (class book) and
        # the HELD option series pin themselves beyond the top-30 cap
        # (the roadmap: "held contracts pinned independently of the
        # top-30 liquidity cap") — a series the user owns never
        # disappears from the ladder because it is illiquid TODAY.
        res = _safe(options_chain, underlying=tk, maturity=active)
        if res.get("status") != "ok":
            return error_payload(
                tk, "Sem dados de opções — sincronize a fonte b3_cotahist "
                    f"({res.get('error', 'sem cadeia para ' + u)}).")

        options = res.get("options", [])
        if not options:
            return error_payload(tk, f"nenhuma opção encontrada para {u}.")

        refdate = res.get("refdate", "-")
        mat_str = res.get("maturity", active or "-")

        # OI enrichment (graceful — derivatives.db is optional here).
        pos_map: dict[str, dict] = {}
        op = _safe(_open_positions, underlying=tk)
        if op.get("status") == "ok":
            for d in op.get("detail", []):
                t = (d.get("ticker") or "").upper()
                if t:
                    pos_map[t] = d

        held_syms = _held_option_tickers(u)

        # [v2.2.0.1] The Cart. column rides ONLY when something is held —
        # an always-empty first column reads as broken (the user's
        # report); nothing held → the column leaves the table entirely.
        # When held, the cell carries the 📌 pill + the net qty
        # ("📌 200" — a lançador's negative qty reads "📌 −200").
        def _cart_cell(sym: str) -> Any:
            q = held_syms.get(sym)
            if q is None:
                return ""
            qtxt = (f"{q:,.0f}".replace(",", ".") if abs(q) < 1e9 else "")
            return {"text": f"📌 {qtxt}" if qtxt else "📌",
                    "pill": "#0d9488" if q > 0 else "#b91c1c",
                    "tooltip": (f"{qtxt} contrato(s) em carteira"
                                if qtxt else "Em carteira")
                               + " — série pinada mesmo fora do top por volume."}

        def _rows(opts: list[dict]) -> list[list]:
            rows = []
            for o in opts:
                sym = (o.get("symbol") or "").upper()
                pos = pos_map.get(sym)
                row = []
                if held_syms:
                    # [v2.1.14] The 📌 CART marker on a held series (a
                    # {pill} cell — the insiders vocabulary's own shape,
                    # the same soft-hue pill the positions tables wear).
                    # [v2.2.0.1] + the net qty (green pill long, red
                    # pill short); when NOTHING is held the column (and
                    # its cell) leave the row entirely — no dead column.
                    row.append(_cart_cell(sym))
                row.extend([
                    o.get("symbol", ""),
                    format_brl(o.get("strike_parsed")),
                    _fmt_date(o.get("maturity", "")),
                    format_brl(o.get("close")),
                    # [v2.1.14] The COTAHIST volume column is FINANCIAL
                    # (R$ — the B3 layout's own field), not contracts —
                    # the header now says what the number is.
                    format_brl(o.get("volume")),
                    format_brl(o.get("best_bid")),
                    format_brl(o.get("best_ask")),
                    format_int(pos.get("oi")) if pos else "-",
                    format_int(pos.get("covered")) if pos else "-",
                    format_int(pos.get("uncovered")) if pos else "-",
                ])
                rows.append(row)
            return rows

        columns = (["Cart."] if held_syms else []) + [
            "Papel", "Exercício", "Vencimento", "Último",
            "Volume financeiro (R$)",
            "Bid", "Ask", "OI", "Coberta", "Descoberta"]
        sections: list[dict[str, Any]] = []

        for label, key in (("Calls", "CALL"), ("Puts", "PUT")):
            side = [o for o in options if o.get("option_type") == key]
            if not side:
                continue
            # Cap: top-N by volume, note carries the real total.
            total = len(side)
            capped = sorted(
                side, key=lambda o: -(o.get("volume") or 0))[:_CHAIN_CAP]
            # [v2.1.14] THE HELD PIN: a series the user owns joins the
            # ladder even when it didn't make the top-30 by volume.
            _capped_syms = {(o.get("symbol") or "").upper() for o in capped}
            _pinned = [o for o in side
                       if (o.get("symbol") or "").upper() in held_syms
                       and (o.get("symbol") or "").upper() not in _capped_syms]
            capped.extend(_pinned)
            pinned_n = len(_pinned)
            capped.sort(key=lambda o: float(o.get("strike_parsed") or 0))
            _cls_n = _class_note(res, u)
            if total > _CHAIN_CAP or pinned_n:
                note = (f"Mostrando {len(capped) - pinned_n} de {total} — top "
                        f"por volume"
                        + (f" + {pinned_n} 📌 pinada(s) em carteira"
                           if pinned_n else "")
                        + ". Clique nos cabeçalhos para reordenar.")
            else:
                note = ""
            rows = _rows(capped)
            # [v2.2.0.1] THE COBERTA/DESCOBERTA HEATMAP (the user's
            # spreadsheet conditional format — min → light red 3, p50 →
            # light yellow, max → dark green 1): painted over the VISIBLE
            # rows, per table (each side's own ramp). The Cart. column
            # shifts the indices when it rides.
            _base = 1 if held_syms else 0
            _cov_i, _unc_i = 8 + _base, 9 + _base
            _cov_vals = [(pos_map.get((o.get("symbol") or "").upper())
                          or {}).get("covered") for o in capped]
            _unc_vals = [(pos_map.get((o.get("symbol") or "").upper())
                          or {}).get("uncovered") for o in capped]
            _heat_column(rows, _cov_vals, _cov_i, "Coberta")
            _heat_column(rows, _unc_vals, _unc_i, "Descoberta")
            # [v2.2.0.3] THE VOLUME FINANCEIRO HEATMAP (the user's ask —
            # the LIGHT ramp: min → light red 1 #F4CCCC, p50 → yellow
            # #FFD966, máx → light green 1 #D9EAD3, painted over the
            # same visible rows; the values keep their format_brl
            # text inside the heat cell).
            _vf_i = 4 + _base
            _vf_vals = [o.get("volume") for o in capped]
            _heat_column(rows, _vf_vals, _vf_i, "Volume financeiro (R$)",
                         ramp=(_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX),
                         names=("vermelho claro 1", "amarelo",
                                "verde claro 1"),
                         fmt=format_brl)
            sec = table_section(
                f"{label} — {u} ({self._fmt_mat(mat_str)})",
                columns, rows,
                description=(
                    f"{total} {label.lower()} para o vencimento {_fmt_date(mat_str)} "
                    f"(ref: {_fmt_date(refdate)}). Colunas OI/Coberta/Descoberta vêm "
                    "do derivatives.db (B3 API CSV bulk download) quando "
                    "disponível. Volume financeiro em R$ (COTAHIST) com o "
                    "heatmap claro da planilha: vermelho claro 1 = menor "
                    "da coluna, amarelo = mediana, verde claro 1 = maior. "
                    "Coberta/Descoberta levam o heatmap padrão: vermelho "
                    "claro = menor, amarelo = mediana, verde escuro = "
                    "maior. 📌 = série em carteira." + _cls_n
                ),
                note=note,
            )
            sec["sortable"] = True
            sec["pair_with_next"] = True  # Calls | Puts side by side
            sections.append(sec)

        # Ticker convention — reference material, demoted from the static
        # dashboard's first screen to the bottom of the tab.
        sections.append(table_section(
            "Convenção de Ticker de Opções",
            ["CALLS (compra)", "PUTS (venda)"],
            [["A=Jan  B=Fev  C=Mar  D=Abr", "M=Jan  N=Fev  O=Mar  P=Abr"],
             ["E=Mai  F=Jun  G=Jul  H=Ago", "Q=Mai  R=Jun  S=Jul  T=Ago"],
             ["I=Set  J=Out  K=Nov  L=Dez", "U=Set  V=Out  W=Nov  X=Dez"]],
            description=(
                "Formato: UNDERLYING + MÊS + STRIKE (PETRH36 = PETR call de "
                "agosto, strike R$ 36; dígito final 5 = meio-ponto, "
                "PETRA215 → R$ 21,50). A-L = calls; M-X = puts."
            ),
        ))

        return {"ticker": tk, "status": "ok", "sections": sections,
                "maturities": mats, "active_maturity": active}

    # ── 3/5: Volume & Exercícios ──────────────────────────────────────────

    def activity(self, ticker: str, maturity: str = "") -> dict[str, Any]:
        """What traded (volume by strike, per-maturity) + what got
        exercised (BDI 38/42, 90 pregões) — the two thin static tabs,
        merged and paired."""
        tk = (ticker or "").upper()
        u = _underlying(tk)
        sections: list[dict[str, Any]] = []

        mats, default_mat = self._maturity_pills(u, tk)
        active = maturity if maturity in mats else default_mat

        any_ok = False

        # ── Volume por strike (maturity-scoped) ─────────────────────────
        vbs = _safe(volume_by_strike, underlying=tk, maturity=active)
        if vbs.get("status") == "ok" and vbs.get("strikes"):
            any_ok = True
            strikes = vbs["strikes"]
            v_ref, v_mat = vbs.get("refdate", "-"), vbs.get("maturity", "-")
            labels = [format_brl(s.get("strike")) for s in strikes]
            sections.append(chart_section(
                f"Volume por Strike — {u} ({self._fmt_mat(v_mat)})",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [
                            {"label": "Volume Calls", "data":
                             [s.get("call_volume", 0) for s in strikes],
                             "backgroundColor": _COLOR_CALL, "borderWidth": 0},
                            {"label": "Volume Puts", "data":
                             [s.get("put_volume", 0) for s in strikes],
                             "backgroundColor": _COLOR_PUT, "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"ticks": {"maxTicksLimit": 25}},
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "Volume financeiro (R$)"}},
                    }},
                },
                description=(
                    f"Volume financeiro (R$) por strike para o vencimento "
                    f"{_fmt_date(v_mat)} (ref: {_fmt_date(v_ref)}). Barras verdes = calls; "
                    "vermelhas = puts."
                    # [v2.1.15] mistral F3 — the class disclosure reaches
                    # the strikes surface too.
                    + _class_note(vbs, u)
                ),
            ))
            sections[-1]["pair_with_next"] = True  # paired w/ exercise chart
            # One merged table (the static had two) — strike-level detail.
            # [v2.2.0.3] COLLAPSIVE (the user's ask).
            sec = table_section(
                "Volume por Strike — Detalhe",
                ["Strike", "Vol. Calls (R$)", "# Calls",
                 "Vol. Puts (R$)", "# Puts"],
                [[format_brl(s.get("strike")),
                  format_int(s.get("call_volume")),
                  format_int(s.get("call_count")),
                  format_int(s.get("put_volume")),
                  format_int(s.get("put_count"))] for s in strikes],
                description="Volume financeiro + número de contratos por "
                            "strike (mesmo vencimento do gráfico).",
            )
            sec["sortable"] = True
            sec["collapsed"] = True  # [v2.2.0.3] collapsive (the user's ask)
            sections.append(sec)

        # ── Exercícios (90 pregões, maturity-independent) ──────────────
        ex = _safe(exercise_summary, underlying=tk, days=90)
        if ex.get("status") == "ok" and ex.get("observations"):
            any_ok = True
            ex_obs = ex["observations"]
            sections.append(chart_section(
                f"Exercícios de Opções — {u}",
                {
                    "type": "bar",
                    "data": {
                        "labels": [o["ref_date"] for o in ex_obs],
                        "datasets": [
                            {"label": "Exercício Calls", "data":
                             [o.get("call_exercise_volume", 0) or 0
                              for o in ex_obs],
                             "backgroundColor": _COLOR_CALL, "borderWidth": 0},
                            {"label": "Exercício Puts", "data":
                             [o.get("put_exercise_volume", 0) or 0
                              for o in ex_obs],
                             "backgroundColor": _COLOR_PUT, "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"ticks": {"maxTicksLimit": 12}},
                        "y": {"beginAtZero": True, "title": {
                            "display": True,
                            "text": "Volume de exercício (R$)"}},
                    }},
                },
                description=(
                    "Volume de exercício de calls (verde) + puts (vermelho) "
                    "nos últimos 90 pregões. Exercício = o titular exerce o "
                    "direito de comprar (call) ou vender (put) o ativo pelo "
                    "strike."
                ),
            ))
            last15 = list(reversed(ex_obs))[:15]
            sec = table_section(
                "Últimos Exercícios",
                ["Data", "Ex. Calls (R$)", "Ex. Puts (R$)", "Total (R$)"],
                [[_fmt_date(o["ref_date"]),
                  format_int(o.get("call_exercise_volume", 0)),
                  format_int(o.get("put_exercise_volume", 0)),
                  format_int(o.get("total", 0))] for o in last15],
                description="Últimos 15 dias com exercício (mais recente "
                            "primeiro).",
            )
            sec["sortable"] = True
            sections.append(sec)

        if not any_ok:
            return error_payload(
                tk, "Sem dados de atividade — sincronize a fonte "
                    "b3_cotahist (derivativos).")

        return {"ticker": tk, "status": "ok", "sections": sections,
                "maturities": mats, "active_maturity": active}

    # ── 4/5: Volatilidade Implícita ───────────────────────────────────────

    def iv(self, ticker: str, maturity: str = "") -> dict[str, Any]:
        """Black-Scholes IV: smile per maturity + term-structure heatmap
        (capped to strikes near spot × the nearest 8 expiries — the static
        615×291 wall is unreadable)."""
        tk = (ticker or "").upper()
        u = _underlying(tk)

        try:
            spot, spot_ref = _fetch_spot_price(u)
        except Exception as e:  # noqa: BLE001
            _log_err("iv spot", e)
            spot, spot_ref = None, None
        if spot is None:
            return error_payload(
                tk, "Não foi possível obter o preço spot de "
                    f"{u} no cotahist — verifique se o ativo está "
                    "sincronizado.")
        try:
            r_cont = _fetch_selic_rate()
        except Exception as e:  # noqa: BLE001
            _log_err("iv selic", e)
            r_cont = None
        if r_cont is None:
            return error_payload(
                tk, "Não foi possível obter a taxa Selic (série 432 do "
                    "SGS). Rode o sync do bcb_sgs para popular o sgs.db.")

        mats, default_mat = self._maturity_pills(u, tk)
        active = maturity if maturity in mats else default_mat

        chain_res = _safe(options_chain, underlying=tk, maturity=active)
        if chain_res.get("status") != "ok" or not chain_res.get("options"):
            return error_payload(
                tk, "Sem cadeia de opções — sincronize a fonte b3_cotahist.")

        options = chain_res["options"]
        refdate = chain_res.get("refdate") or spot_ref or ""
        mat_str = chain_res.get("maturity", active or "-")

        enriched = []
        for o in options:
            try:
                iv = _compute_iv_for_option(o, spot, r_cont, refdate or "")
            except Exception as e:  # noqa: BLE001
                _log_err("iv compute", e)
                iv = None
            enriched.append({**o, "_iv": iv})

        calls = sorted((o for o in enriched
                        if o.get("option_type") == "CALL"
                        and o.get("_iv") is not None),
                       key=lambda o: float(o.get("strike_parsed") or 0))
        puts = sorted((o for o in enriched
                       if o.get("option_type") == "PUT"
                       and o.get("_iv") is not None),
                      key=lambda o: float(o.get("strike_parsed") or 0))

        sections: list[dict[str, Any]] = []

        # ── Smile chart ────────────────────────────────────────────────
        smile_labels = ([format_brl(o.get("strike_parsed")) for o in calls]
                        or [format_brl(o.get("strike_parsed")) for o in puts])
        smile = chart_section(
            f"IV Smile — {u} ({self._fmt_mat(mat_str)})",
            {
                "type": "line",
                "data": {
                    "labels": smile_labels,
                    "datasets": [
                        {"label": "IV Calls", "data":
                         [round(o["_iv"] * 100, 2) for o in calls],
                         "borderColor": _COLOR_CALL,
                         "backgroundColor": _COLOR_CALL,
                         "borderWidth": 1.5, "pointRadius": 3,
                         "tension": 0.3},
                        {"label": "IV Puts", "data":
                         [round(o["_iv"] * 100, 2) for o in puts],
                         "borderColor": _COLOR_PUT,
                         "backgroundColor": _COLOR_PUT,
                         "borderWidth": 1.5, "pointRadius": 3,
                         "tension": 0.3},
                    ],
                },
                "options": {"scales": {
                    "x": {"title": {"display": True, "text": "Strike"},
                          "ticks": {"maxTicksLimit": 20}},
                    "y": {"title": {"display": True,
                                    "text": "Volatilidade Implícita (%)"}},
                }},
            },
            description=(
                f"IV por strike para o vencimento {_fmt_date(mat_str)} (ref: {_fmt_date(refdate)}"
                f"{' — ' + _fmt_date(spot_ref) if spot_ref and spot_ref != refdate else ''}). "
                f"Spot = {format_brl(spot)}; Selic (cont.) = "
                f"{r_cont * 100:.4f}% a.a. O 'smile' típico mostra IV mais "
                "alta nos strikes extremos (OTM) e mais baixa no ATM — "
                "desvios indicam skew de mercado."
            ),
        )
        sections.append(smile)

        # ── IV tables — CALL and PUT SPLIT, side by side, collapsible ──
        # [v2.2.0.1] The user's ask ("split it into call and put, but
        # them side by side and make those tables collapsive, and in the
        # column Tipo, make Call green and Put red; Estrutura a Termo de
        # IV move that table to below the 2 Volatilidade Implícita
        # tables"): the ONE mixed table (calls + puts interleaved,
        # `pair_with_next` glued to the heatmap) becomes TWO tables —
        # Calls | Puts in a pair grid, both collapsed on load (the
        # smile chart above already carries the story; the tables are
        # the reference ledger), each with its Tipo pill (Call green /
        # Put red). The Estrutura a Termo heatmap follows BELOW them,
        # full-width, no longer side-paired with the table.
        iv_columns = ["Papel", "Tipo", "Strike", "Prêmio", "IV"]
        _iv_desc = ("IV via Black-Scholes (Newton-Raphson + bisection "
                    "fallback). Opções sem IV (T≤0, prêmio < intrínseco, "
                    "ou falha de convergência) mostram '-'.")
        for _lbl, _key, _src in (
                ("Calls", "CALL", calls), ("Puts", "PUT", puts)):
            _side_rows = []
            for o in _src:
                iv = o.get("_iv")
                _side_rows.append([
                    o.get("symbol", ""),
                    {"text": _lbl[:-1], "pill": _COLOR_CALL if _key == "CALL"
                     else _COLOR_PUT},
                    format_brl(o.get("strike_parsed")),
                    format_brl(o.get("close")),
                    format_pct(iv) if iv is not None else "-",
                ])
            _iv_sec = table_section(
                f"Volatilidade Implícita — {_lbl} — {u} "
                f"({self._fmt_mat(mat_str)})",
                iv_columns, _side_rows,
                description=_iv_desc,
            )
            _iv_sec["sortable"] = True
            _iv_sec["collapsed"] = True  # [v2.2.0.1] collapsive
            if _key == "CALL":
                _iv_sec["pair_with_next"] = True  # Calls | Puts
            sections.append(_iv_sec)

        # ── Term structure heatmap (capped) ────────────────────────────
        heat_mats = mats[:_HEAT_MATURITY_CAP] or ([mat_str]
                                                   if mat_str != "-" else [])
        if heat_mats:
            strike_set: set[float] = set()
            iv_map: dict[tuple[float, str], float | None] = {}
            for mat in heat_mats:
                if mat == mat_str and options:
                    opts_for_mat, mat_ref = options, refdate
                else:
                    r = _safe(options_chain, underlying=tk, maturity=mat)
                    if r.get("status") != "ok":
                        continue
                    opts_for_mat = r.get("options", [])
                    mat_ref = r.get("refdate") or refdate or ""
                for o in opts_for_mat:
                    k = o.get("strike_parsed")
                    if k is None:
                        continue
                    try:
                        k = float(k)
                    except (TypeError, ValueError):
                        continue
                    # Keep only strikes near spot (±25%) — the far wings
                    # blow up the row count without adding signal.
                    if spot and abs(k - spot) / spot > _HEAT_STRIKE_WINDOW:
                        continue
                    strike_set.add(k)
                    try:
                        iv_map[(k, mat)] = _compute_iv_for_option(
                            o, spot, r_cont, mat_ref or "")
                    except Exception as e:  # noqa: BLE001
                        _log_err("iv heatmap", e)
                        iv_map[(k, mat)] = None

            if strike_set:
                heat_rows = []
                for k in sorted(strike_set):
                    row: list[Any] = [format_brl(k)]
                    for mat in heat_mats:
                        iv = iv_map.get((k, mat))
                        row.append({"text": "-", "bg": "", "color": ""}
                                   if iv is None else
                                   {"text": format_pct(iv),
                                    "bg": _iv_color(iv),
                                    "color": _iv_text_color(iv)})
                    heat_rows.append(row)
                from webui.adapters.contract import heatmap_section
                sections.append(heatmap_section(
                    f"Estrutura a Termo de IV — {u}",
                    ["Strike"] + [self._fmt_mat(m) for m in heat_mats],
                    heat_rows,
                    description=(
                        f"Mapa de calor strike × vencimento, strikes até "
                        f"±{int(_HEAT_STRIKE_WINDOW * 100)}% do spot "
                        f"({format_brl(spot)}), {len(strike_set)} strikes × "
                        f"{len(heat_mats)} vencimentos mais próximos. Cor = "
                        "IV (verde=calma <10% → amarela ~55% → vermelha="
                        "pânico >100%). Mostra a superfície de volatilidade "
                        "— o smile em cada vencimento + a estrutura a termo."
                    ),
                ))

        return {"ticker": tk, "status": "ok", "sections": sections,
                "maturities": mats, "active_maturity": active}

    # ── 5/5: Posições ─────────────────────────────────────────────────────

    def positions(self, ticker: str) -> dict[str, Any]:
        """Who's positioned where — OI walls + coverage + the per-option
        breakdown (CALL and PUT tables split, top 50 by OI each)."""
        tk = (ticker or "").upper()
        u = _underlying(tk)

        res = _safe(_open_positions, underlying=tk)
        if res.get("status") != "ok":
            return error_payload(
                tk, "Sem dados de posições — sincronize a fonte "
                    "b3_derivatives (derivatives.db + instruments.db, "
                    "CSV bulk download da B3).")

        summary = res.get("summary", {}) or {}
        by_strike = res.get("by_strike", []) or []
        detail = res.get("detail", []) or []
        refdate = res.get("refdate", "-")

        call_sum = summary.get("CALL", {}) or {}
        put_sum = summary.get("PUT", {}) or {}
        total_oi = (call_sum.get("oi", 0) or 0) + (put_sum.get("oi", 0) or 0)
        call_oi = call_sum.get("oi", 0) or 0
        put_oi = put_sum.get("oi", 0) or 0
        cp_oi = (put_oi / call_oi) if call_oi > 0 else None
        ttl = (call_sum.get("total", 0) or 0) + (put_sum.get("total", 0) or 0)
        cov = (call_sum.get("covered", 0) or 0) + (put_sum.get("covered", 0) or 0)
        unc = (call_sum.get("uncovered", 0) or 0) + (put_sum.get("uncovered", 0) or 0)
        cov_pct = (cov / ttl * 100.0) if ttl > 0 else None
        unc_pct = (unc / ttl * 100.0) if ttl > 0 else None

        kpis = [
            kpi("OI Total", format_int(total_oi),
                f"Interesse aberto somado (calls + puts) em {_fmt_date(refdate)}."),
            kpi("Put/Call OI", format_value(cp_oi, "ratio")
                if cp_oi is not None else "-",
                "> 1 = mais posições em puts (bearish); < 1 = mais em "
                "calls (bullish)."),
            kpi("Cobertura", format_pct(cov_pct / 100.0)
                if cov_pct is not None else "-",
                "Posições cobertas (com lastro) / total."),
            kpi("Descobertura", format_pct(unc_pct / 100.0)
                if unc_pct is not None else "-",
                "Posições sem lastro (naked) / total."),
            kpi("Titulares", format_int(
                (call_sum.get("holders", 0) or 0)
                + (put_sum.get("holders", 0) or 0)),
                "Compradores da opção (holders/longs), calls + puts."),
            kpi("Lançadores", format_int(
                (call_sum.get("writers", 0) or 0)
                + (put_sum.get("writers", 0) or 0)),
                "Vendedores da opção (writers/shorts), calls + puts."),
        ]

        sections: list[dict[str, Any]] = []

        # OI walls chart.
        if by_strike:
            sections.append(chart_section(
                f"Interesse Aberto por Strike — {u}",
                {
                    "type": "bar",
                    "data": {
                        "labels": [format_brl(s.get("strike"))
                                   for s in by_strike],
                        "datasets": [
                            {"label": "OI Calls", "data":
                             [s.get("call_oi", 0) for s in by_strike],
                             "backgroundColor": _COLOR_CALL, "borderWidth": 0},
                            {"label": "OI Puts", "data":
                             [s.get("put_oi", 0) for s in by_strike],
                             "backgroundColor": _COLOR_PUT, "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"ticks": {"maxTicksLimit": 25}},
                        "y": {"beginAtZero": True, "title": {
                            "display": True,
                            "text": "Open Interest (contratos)"}},
                    }},
                },
                description=(
                    f"Open Interest por strike (ref: {_fmt_date(refdate)}). "
                    "Concentrações de OI indicam 'paredões' de suporte "
                    "(puts) ou resistência (calls) — níveis onde muitos "
                    "traders têm posições abertas e podem defender o preço."
                    # [v2.1.15] mistral F3 — the class disclosure reaches
                    # this surface too (it lived only on overview/chain).
                    + _class_note(res, u)
                ),
            ))

        # Resumo CALL vs PUT.
        resumo_rows = [
            [ot,
             format_int((summary.get(ot) or {}).get("covered", 0)),
             format_int((summary.get(ot) or {}).get("blocked", 0)),
             format_int((summary.get(ot) or {}).get("uncovered", 0)),
             format_int((summary.get(ot) or {}).get("total", 0)),
             format_int((summary.get(ot) or {}).get("holders", 0)),
             format_int((summary.get(ot) or {}).get("writers", 0))]
            for ot in ("CALL", "PUT")
        ]
        sections.append(table_section(
            f"Resumo CALL vs PUT — {u}",
            ["Tipo", "Coberta", "Travada", "Descoberta", "Total",
             "Titulares", "Lançadores"],
            resumo_rows,
            description=(
                f"Comparação CALL vs PUT (ref: {_fmt_date(refdate)}). Coberta = lastro "
                "em ação; Travada = garantia em cash/bloqueada; Descoberta "
                "= sem lastro. Titulares = compradores; Lançadores = "
                "vendedores."
            ),
        ))

        # Per-option breakdown — CALL and PUT split, top-N by OI each.
        detail_columns = ["Ticker", "Tipo", "Strike", "Vencimento", "Dias",
                          "OI", "Var OI", "Coberta", "Descoberta",
                          "Titulares", "Lançadores"]

        def _detail_rows(rows: list[dict]) -> list[list]:
            out = []
            for d in rows:
                out.append([
                    d.get("ticker", ""),
                    # [v2.2.0.1] THE TIPO PILL (the user's ask: "make
                    # column tipo call green / put red") — the vocabulary
                    # pill in the table's own color scheme.
                    {"text": (d.get("type") or "").title(),
                     "pill": _COLOR_CALL if (d.get("type") or "").upper() == "CALL"
                     else _COLOR_PUT},
                    format_brl(d.get("strike")),
                    _fmt_date(d.get("expiration") or "-"),
                    # [v2.2.0.3] THE DIAS COLUMN WEARS THE UPLOADED
                    # dias.png 18-step scheme (the user's ask): red at
                    # the short end (vencendo) through yellow/green to
                    # the blues at the long end.
                    _dias_cell(d.get("days_to_expiration")),
                    format_int(d.get("oi")),
                    format_int(d.get("var_oi")),
                    format_int(d.get("covered")),
                    format_int(d.get("uncovered")),
                    format_int(d.get("holders")),
                    format_int(d.get("writers")),
                ])
            return out

        for label, key in (("CALL", "CALL"), ("PUT", "PUT")):
            side = [d for d in detail
                    if (d.get("type") or "").upper() == key]
            if not side:
                continue
            total = len(side)
            capped = sorted(side, key=lambda d: -(d.get("oi") or 0)
                            if isinstance(d.get("oi"), (int, float))
                            else 0)[:_POS_CAP]
            capped.sort(key=lambda d: float(d.get("strike") or 0)
                        if isinstance(d.get("strike"), (int, float)) else 0)
            note = (f"Mostrando {len(capped)} de {total} — top por OI. "
                    "Clique nos cabeçalhos para reordenar."
                    if total > _POS_CAP else "")
            drows = _detail_rows(capped)
            # [v2.2.0.1] THE FOUR-COLUMN HEATMAP (the user's ask:
            # "for columns Coberta, Descoberta, Titulares and Lançadores,
            # add heatmap for the values — min light red 3, percentile 50
            # light yellow, max dark green 1"): each column paints its
            # own ramp over the VISIBLE rows, per table.
            _heat_cols = (("covered", 7, "Coberta"),
                          ("uncovered", 8, "Descoberta"),
                          ("holders", 9, "Titulares"),
                          ("writers", 10, "Lançadores"))
            for _f, _i, _lbl in _heat_cols:
                _heat_column(drows,
                             [d.get(_f) for d in capped], _i, _lbl)
            # [v2.2.0.3] THE OI HEATMAP (the user's ask — the LIGHT
            # ramp: min → light red 1 #F4CCCC, p50 → yellow #FFD966,
            # máx → light green 1 #D9EAD3).
            _heat_column(drows, [d.get("oi") for d in capped], 5, "OI",
                         ramp=(_HEAT_L_MIN, _HEAT_L_MED, _HEAT_L_MAX),
                         names=("vermelho claro 1", "amarelo",
                                "verde claro 1"))
            sec = table_section(
                f"Posições — {label} — {u}",
                detail_columns, drows,
                description=(
                    f"{total} {label.lower()}s com posição aberta (ref: "
                    f"{_fmt_date(refdate)}). Join com instruments.db quando disponível "
                    "(strike + vencimento + estilo preenchidos). Var OI = "
                    "variação diária do interesse aberto. OI leva o heatmap "
                    "claro (vermelho claro 1 = menor, amarelo = mediana, "
                    "verde claro 1 = maior); Dias segue a escala do "
                    "dias.png (vermelho = vencendo, amarelo = meio, "
                    "verde/azul = longo); Coberta/Descoberta/Titulares/"
                    "Lançadores levam o heatmap padrão: vermelho claro = "
                    "menor da coluna, amarelo = mediana, verde escuro = "
                    "maior."
                ),
                note=note,
            )
            sec["sortable"] = True
            sec["pair_with_next"] = True  # CALL | PUT side by side
            sections.append(sec)

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 6/6: Evolução ──────────────────────────────────────────────────────

    # The rolling band window: the user's original Google formula takes
    # the last 20 non-null closes (AVERAGE/STDEV.P of QUERY(... Limit
    # 20)) — the workbook's AV/SD/UB/LB columns.
    _BAND_WINDOW = 20

    @staticmethod
    def _rolling_band(closes: list[tuple[str, float]], upto: str
                      ) -> tuple[float | None, float | None]:
        """The workbook's AV/SD at date `upto`: the mean + population
        stdev of the last ≤20 closes ON or before `upto` (ascending
        input). Returns (av, sd) — sd None with fewer than 2 prints
        (a single close has no dispersion; the band would degenerate
        to a line)."""
        win = [c for d, c in closes if d <= upto][-OptionsService._BAND_WINDOW:]
        if not win:
            return None, None
        av = sum(win) / len(win)
        if len(win) < 2:
            return av, None
        var = sum((c - av) ** 2 for c in win) / len(win)  # population σ
        return av, var ** 0.5

    def evolution(self, ticker: str) -> dict[str, Any]:
        """[v2.1.9] THE EVOLUÇÃO SUBTAB — the user's workbook as a tab.

        [v2.1.10] THE WORKBOOK'S OWN CHARTS: chart 1 became the
        planilha's main combo (nº de séries calls = BARRAS AZUIS and
        puts = ÁREA AMARELA ESCALONADA on the LEFT axis; cotação +
        PMC calls/puts + banda ±2σ on the RIGHT axis); the standalone
        "Diferença composta" chart LEFT (the user's call); and the
        second chart became the ratio chart (the planilha's H/I/J
        color-coded columns + the two diff lines — composto em R$ and
        nº calls − nº puts).

        The user tracks PETR4's options POSITION MARKET in a Google
        Sheet ("PETR4 - 17.0": the OPT sheet = one day's raw B3 open-
        position report + the R1:U7 summary block; the Opções sheet =
        one row per day). This subtab rebuilds that daily row from the
        app's own synced data — one snapshot per RptDt retained in
        derivatives.db (the history accrues one point per day the user
        syncs b3_derivatives — the índices rank-matrix story):

          Cotação     the underlying's close (cotahist)
          PMC Calls   STRIKE MÉDIO COMPOSTO das calls =
                      Σ(strike × posições) / Σ(posições)  — the original
                      SUMPRODUCT((tipo="Call"), strike, TtlPos) /
                      SUMIF(tipo="Call", TtlPos)
          PMC Puts    the same for puts
          Diff Comp   PMC Calls − PMC Puts
          Razão       nº de séries calls / nº de séries puts
          Banda       média dos últimos 20 fechamentos ± 2 desvios
                      (the workbook's AV/SD/UB/LB — AVERAGE + STDEV.P
                      of QUERY(últimos 20, Limit 20))

        The count-based simple PM (the sheet's PM column — strike
        average over the NUMBER of series) is deliberately NOT built:
        the user's call — "we just add composite medium, the other
        simpler one is obsolete".
        """
        tk = (ticker or "").upper()
        u = _underlying(tk)

        # ── the per-day position aggregates (derivatives.db history) ──
        hist = _safe(_open_positions_history, underlying=tk)
        days = hist.get("days") or [] if hist.get("status") == "ok" else []
        if not days:
            return error_payload(
                tk, "Sem histórico de posições — sincronize a fonte "
                    "b3_derivatives (posição de opções da B3); o histórico "
                    "cresce um ponto por dia sincronizado.")
        instr_ok = bool(hist.get("instruments_ok"))

        # ── the close series (cotahist) — the exact class first, then
        #    the root's 4/3 candidates (the _fetch_spot_price order) ───
        dates = [d["date"] for d in days]
        try:
            from datetime import timedelta as _td
            band_from = (_dt.date.fromisoformat(dates[0])
                         - _td(days=60)).isoformat()
        except ValueError:
            band_from = dates[0]
        closes: list[tuple[str, float]] = []
        close_tk = ""
        from data_sources.b3.cotahist.query_engine import (
            daily_closes as _daily_closes,
        )
        for cand in (tk, f"{u}4", f"{u}3"):
            if not cand or cand == close_tk:
                continue
            res = _daily_closes([cand], band_from)
            series = ((res.get("symbols") or {}).get(cand)
                      if isinstance(res, dict) else None)
            if series:
                closes = sorted(series.items())
                close_tk = cand
                break

        # per-snapshot rows: close ON/before the day + the rolling band
        rows: list[dict[str, Any]] = []
        for d in days:
            day = d["date"]
            close = None
            for cd, c in closes:
                if cd <= day:
                    close = c
                else:
                    break
            av, sd = (self._rolling_band(closes, day)
                      if closes else (None, None))
            cp, pp = d.get("call_pmc"), d.get("put_pmc")
            ratio = (d["call_count"] / d["put_count"]
                     if d.get("put_count") else None)
            rows.append({
                "date": day, "close": close,
                "av": av, "sd": sd,
                "ub": (av + 2 * sd) if (av is not None and sd is not None)
                      else None,
                "lb": (av - 2 * sd) if (av is not None and sd is not None)
                      else None,
                "call_count": d.get("call_count", 0),
                "put_count": d.get("put_count", 0),
                "call_pmc": cp, "put_pmc": pp,
                "diff": (cp - pp) if (cp is not None and pp is not None)
                        else None,
                "ratio": ratio,
                "joined_call": d.get("joined_call", 0),
                "joined_put": d.get("joined_put", 0),
            })
        last = rows[-1]

        # ── KPIs ──────────────────────────────────────────────────────
        kpis = [
            kpi("Strike médio Calls",
                format_brl(last["call_pmc"]) if last["call_pmc"] else "-",
                "COMPOSTO das calls: Σ(strike × posições) / Σ(posições) — "
                "cada série pesada pelo seu interesse aberto (ref: "
                + _fmt_date(last["date"]) + ")."),
            kpi("Strike médio Puts",
                format_brl(last["put_pmc"]) if last["put_pmc"] else "-",
                "COMPOSTO das puts: Σ(strike × posições) / Σ(posições) — "
                "o mesmo cálculo da coluna 'PM C' da planilha original "
                "(ref: " + _fmt_date(last["date"]) + ")."),
            kpi("Diferença composta",
                format_brl(last["diff"]) if last["diff"] is not None
                else "-",
                "Strike médio composto das CALLS − o das PUTS. Valores "
                "positivos = as posições em calls se concentram em "
                "strikes mais altos (leitura bullish); negativos = puts "
                "mais alto (bearish)."),
            kpi("Cotação",
                format_brl(last["close"]) if last["close"] else "-",
                "Último fechamento do ativo-objeto em ou antes do "
                "snapshot (" + close_tk + ", cotahist)." if close_tk else
                "Último fechamento do ativo-objeto (cotahist)."),
            kpi("Nº de séries",
                (format_int(last["call_count"]) + " · "
                 + format_int(last["put_count"])) if rows else "-",
                "Séries com posição aberta (calls · puts) no último "
                "snapshot — as mesmas contagens das colunas Call/Put "
                "da planilha original."),
            kpi("Banda ±2σ",
                ((format_brl(last["ub"]) + " · " + format_brl(last["lb"]))
                 if last["ub"] is not None else "-"),
                "Média dos últimos 20 fechamentos ± 2 desvios-padrão "
                "(populacional) — a banda UB/LB da planilha original "
                "(AVERAGE + STDEV.P dos últimos 20 fechamentos)."),
        ]

        # ── honest disclosures (the accrual + the strike coverage) ────
        notes: list[str] = []
        # [v2.1.15] mistral F3 — the exact-class disclosure reaches the
        # evolução too (it lived only on overview/posições/chain): a
        # PETR4 evolução must never read the mixed root book silently.
        _cls_note_evo = _class_note(hist, u)
        if _cls_note_evo:
            notes.append(_cls_note_evo.strip())
        if len(rows) == 1:
            notes.append("⏳ Só UM snapshot por enquanto ("
                         + _fmt_date(rows[0]["date"]) + ") — o snapshot "
                         "de cada dia sincronizado já está sendo SALVO; "
                         "sincronize a fonte b3_derivatives em outro dia "
                         "e a evolução aparece aqui automaticamente.")
        else:
            notes.append(f"{len(rows)} snapshots ("
                         + _fmt_date(rows[0]["date"]) + " → "
                         + _fmt_date(rows[-1]["date"])
                         + ") — cada sincronização da fonte b3_derivatives "
                           "registra o snapshot do dia; a evolução cresce "
                           "um ponto por dia sincronizado.")
        tot_j = sum(r["joined_call"] + r["joined_put"] for r in rows)
        tot_c = sum(r["call_count"] + r["put_count"] for r in rows)
        if tot_c and tot_j < tot_c:
            pct = tot_j / tot_c * 100.0
            notes.append(f"Cobertura de strikes: {tot_j}/{tot_c} séries "
                         f"({format_pct(pct / 100.0)}) — séries sem join "
                         "no instruments.db ficam de fora do composto; "
                         "sincronize a fonte b3_instruments para a "
                         "cobertura completa.")
        if not closes:
            notes.append("Sem fechamentos do ativo-objeto no cotahist "
                         "para o período — a linha de cotação e a banda "
                         "±2σ precisam da fonte b3_cotahist; os strikes "
                         "compostos seguem sozinhos.")
        if not instr_ok:
            notes.append("Sem strike por série (b3_instruments) — "
                         "sincronize a base de instrumentos para o "
                         "strike médio composto.")
        note = " ".join(notes)

        sections: list[dict[str, Any]] = []

        # ── chart 1 [v2.1.10 → v2.1.11]: the workbook's MAIN chart — nº
        #    de séries (eixo esquerdo) × cotação + PMCs (eixo direito).
        #    The user's opcoes.png: calls = BARRAS AZUIS, puts = ÁREA
        #    AMARELA ESCALONADA (só o contorno + o preenchimento leve —
        #    as duas leituras convivem); no eixo direito a cotação e o
        #    PM composto por lado seguem como estavam.
        #    [v2.1.11] THE BAND LINES LEFT (the user's call: "you can
        #    remove the legends banda +2σ, banda −2σ and média 20
        #    pregões and their lines") — the KPI "Banda ±2σ" and the
        #    Histórico table's UB · LB column keep the workbook's
        #    statistics alive; the chart reads clean.
        labels = [r["date"] for r in rows]
        sec1 = chart_section(
            f"Strike médio composto × Cotação — {u}",
            {
                "type": "bar",
                "data": {"labels": labels, "datasets": [
                    # [v2.1.15.7] the user's rename: "séries calls and
                    # séries puts, to just Puts and Calls" — the legend
                    # carries the short names (the description keeps
                    # the full "nº de séries" read).
                    {"label": "Calls", "type": "bar",
                     "data": [r["call_count"] for r in rows],
                     "backgroundColor": _COLOR_COUNT_CALL,
                     "yAxisID": "y", "order": 4, "borderWidth": 0},
                    {"label": "Puts", "type": "line",
                     "data": [r["put_count"] for r in rows],
                     "stepped": True, "fill": True,
                     "borderColor": _COLOR_COUNT_PUT,
                     "backgroundColor": _COLOR_COUNT_PUT_FILL,
                     "borderWidth": 1.5, "pointRadius": 0,
                     "yAxisID": "y", "order": 3, "spanGaps": True},
                    {"label": "PMC Puts", "type": "line",
                     "data": [r["put_pmc"] for r in rows],
                     "borderColor": _COLOR_PUT, "pointRadius": 0,
                     "tension": 0.15, "spanGaps": True,
                     "yAxisID": "y1", "order": 2},
                    {"label": "PMC Calls", "type": "line",
                     "data": [r["call_pmc"] for r in rows],
                     "borderColor": _COLOR_CALL, "pointRadius": 0,
                     "tension": 0.15, "spanGaps": True,
                     "yAxisID": "y1", "order": 1},
                    {"label": "Cotação", "type": "line",
                     "data": [r["close"] for r in rows],
                     "borderColor": "#334155", "pointRadius": 0,
                     "tension": 0.15, "spanGaps": True, "borderWidth": 2.5,
                     "yAxisID": "y1", "order": 0},
                ]},
                "options": {"scales": {
                    "y": {"beginAtZero": True, "position": "left",
                          "title": {"display": True,
                                    "text": "Nº de séries"}},
                    "y1": {"position": "right",
                           "grid": {"drawOnChartArea": False},
                           "title": {"display": True, "text": "R$"}},
                }},
            },
            description=(
                "Nº de séries com posição (barras azuis = calls, área "
                "amarela = puts, eixo esquerdo) × cotação e strike "
                "médio COMPOSTO por lado em R$ (eixo direito)."
            ),
        )
        sec1["price_range_selector"] = True
        # [v2.1.15.7] +50% taller (the user's ask — the fin-charts-grid
        # default 250px → 375px, the same ask the Ações evolution charts
        # got in v2.0.10).
        sec1["chart_height"] = 375
        sections.append(sec1)

        # ── chart 2 [v2.1.10 → v2.1.11 → v2.1.12]: the workbook's RATIO
        #    chart — the razão owns the LEFT axis and the RIGHT axis
        #    carries o COMPOSTO em R$ (linha sólida = PMC calls − PMC
        #    puts). O PM simples (obsoleto) segue fora.
        #    [v2.1.12] THE SHEET'S 3-COLUMN LIMIT GONE (the user's ask:
        #    "on googlesheet i had to place 3 columns green, yellow,
        #    red as googlesheet chart limitation but here we can set
        #    just one column with the rule, verde > 1, amarela = 1,
        #    vermelha < 1 — that will make this chart better than
        #    original"): ONE dataset, ONE column per day, and the RULE
        #    paints each column (a per-point backgroundColor array —
        #    Chart.js does natively what the sheet needed 3 columns
        #    for). The count split still drives the color (a 1:1 day
        #    reads yellow).
        sections.append(chart_section(
            f"Razão Call/Put — {u}",
            {
                "type": "bar",
                "data": {"labels": labels, "datasets": [
                    {"label": "Razão (C/P)", "type": "bar",
                     "data": [r["ratio"] for r in rows],
                     "backgroundColor": [
                         (_COLOR_RATIO_G
                          if r["ratio"] is not None
                          and r["call_count"] > r["put_count"]
                          else _COLOR_RATIO_Y
                          if r["ratio"] is not None
                          and r["call_count"] == r["put_count"]
                          else _COLOR_RATIO_R)
                         for r in rows],
                     "yAxisID": "y", "order": 5, "borderWidth": 0},
                    {"label": "Diff composto", "type": "line",
                     "data": [r["diff"] for r in rows],
                     "borderColor": _COLOR_DIFF,
                     "yAxisID": "y1", "order": 1, "pointRadius": 0,
                     "pointHoverRadius": 3, "borderWidth": 2,
                     "spanGaps": True},
                ]},
                "options": {"scales": {
                    "x": {"ticks": {"maxTicksLimit": 12}},
                    "y": {"beginAtZero": True, "position": "left",
                          "title": {"display": True,
                                    "text": "Razão (C/P)"}},
                    "y1": {"position": "right",
                           "grid": {"drawOnChartArea": False},
                           "title": {"display": True,
                                     "text": "Diferença (R$)"}},
                }},
            },
            description=(
                "Uma coluna por dia na COR DA REGRA (verde > 1, amarela "
                "= 1, vermelha < 1 — nº de séries calls ÷ puts, eixo "
                "esquerdo) e a diferença COMPOSTA em R$ (eixo direito: "
                "PMC calls − PMC puts)."
            ),
        ))
        # [v2.1.15.7] the user's ask: "add period selection like on
        # Strike médio composto × Cotação — chart" — the same
        # client-side Tudo/10A/…/1M bar (the labels are ISO dates, the
        # slicer reads them natively) + the same +50% height.
        sections[-1]["price_range_selector"] = True
        sections[-1]["chart_height"] = 375

        # ── the histórico table (newest first, sortable) ──────────────
        # [v2.1.15.8] THE USER'S CORRECTED ASKS (over the .7 read):
        # (a) the DATA column is the PLAIN date again — the counts the
        #     .7 round folded under it were NOT asked ("i didnt ask to
        #     add number of calls and number of puts on data column -
        #     remove what you added"); the day's counts live in their
        #     OWN columns, and
        # (b) THOSE wear the colors — Nº CALLS green, Nº PUTS red (the
        #     {cls} value cell paints the number client-side).
        # [v2.1.15.9] the .9 read centered the two count columns
        #     ({center: true}).
        # [v2.2.0] THE USER'S NEXT READ on .9: "align rigth nº calls
        #     and nº puts column header and data" — the counts are
        #     numbers like every other column: the {center} mark comes
        #     OFF and the cells ride the DEFAULT numeric alignment
        #     (td.val-val right/mono + th-num header — the pair every
        #     other money column wears); and the BANDA ±2σ goes
        #     COMPACT ("UB 45,67 · LB 40,01" — the R$ unit moves to the
        #     HEADER "Banda ±2σ (R$)", the numbers stay complete) so
        #     the 9-column table fits a laptop width without the
        #     section's own horizontal scroll (which the .val-cat
        #     overflow cascade fix below now makes actually work when
        #     it still overflows).
        hist_rows = []
        for r in reversed(rows):
            hist_rows.append([
                _fmt_date(r["date"]),
                format_brl(r["close"]) if r["close"] else "-",
                {"text": format_int(r["call_count"]), "cls": "val-pos"},
                format_brl(r["call_pmc"]) if r["call_pmc"] else "-",
                {"text": format_int(r["put_count"]), "cls": "val-neg"},
                format_brl(r["put_pmc"]) if r["put_pmc"] else "-",
                format_value(r["ratio"], "ratio"),
                format_brl(r["diff"]) if r["diff"] is not None else "-",
                {
                    "band": [f"UB {_num2(r['ub'])}",
                             f"LB {_num2(r['lb'])}"],
                    "tooltip": ("Banda ±2σ: média dos últimos 20 "
                                "fechamentos ± 2 desvios-padrão "
                                "(populacional), em R$ — UB = média + "
                                "2σ, LB = média − 2σ (a planilha "
                                "original AV/SD/UB/LB)."),
                }
                if r["ub"] is not None else "-",
            ])
        tbl = table_section(
            f"Histórico — snapshots por data — {u}",
            ["Data", "Cotação", "Nº Calls", "Strike Calls (C)",
             "Nº Puts", "Strike Puts (C)", "Razão séries",
             "Diff composto", "Banda ±2σ (R$)"],
            hist_rows,
            description=(
                "Uma linha por dia de snapshot no derivatives.db (mais "
                "recentes primeiro); a coluna Nº CALLS (verde) e a Nº "
                "PUTS (vermelho) carregam as contagens de séries do "
                "dia, alinhadas à direita como todo número da tabela. "
                "Strike (C) = strike médio COMPOSTO — Σ(strike × "
                "posições) / Σ(posições); Razão = nº de séries calls / "
                "puts; Banda (R$) = média 20 pregões ± 2 desvios "
                "(UB · LB numa linha à direita). Clique nos "
                "cabeçalhos para ordenar."
                + (" " + note if note else "")
            ),
        )
        tbl["sortable"] = True
        tbl["collapsed"] = True
        sections.append(tbl)

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}
