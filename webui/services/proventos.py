"""webui/services/proventos.py — Proventos tab data service.

[WebUI v1.6] New "Proventos" company tab — the complete corporate-actions
view (dividendos, JCP, rendimentos, restituições, bonificações,
desdobramentos, grupamentos, subscrições). Improves on the static skill
dashboard (skills/cvm/dividends) which was the design reference:

  - HISTÓRICO COMPLETO: the skill dashboard sliced events[:5] (and its
    query layer capped at LIMIT 50). This service fetches EVERY
    cash_dividends row for the ticker — no slice, no cap.
  - ISIN DEDUPE: the B3 provents API returns one row PER SHARE CLASS
    (PETR3 ON + PETR4 PN → every event stored twice under the same
    ticker). Events are grouped by (label, dates, related_to) and merged;
    when the two classes carry DIFFERENT rates, the row matching the
    ticker's class (ISIN ...PR = preferencial, ...OR = ordinária) wins.
  - YIELD ENRICHMENT: each event gains yield-at-ex-date (rate ÷ last
    close strictly before the ex-date) when cotahist.db is available;
    gracefully omitted otherwise.
  - PT-BR type normalization: DIVIDENDO → Dividendo, JRS CAP PROPRIO →
    JCP, RENDIMENTO → Rendimento, RESTITUIÇÃO → Restituição (unknown
    labels pass through title-cased).
  - Event date = COALESCE(last_date_prior, payment_date, approved_on) —
    the EX-date is the investor-relevant date (own the share before it);
    the dpa engine prefers payment_date because old rows lack it, but
    for the per-event view the ex-date is the right anchor.

Endpoints (one lazy JSON per subtab, mirroring ValuationService):
  - overview()   → 6 KPI cards + Resumo two_column + 3 charts
                   (Proventos por Ano stacked, Sazonalidade mensal,
                   Yield TTM histórico when price data exists).
                   [v1.28.10] The two_column's Tipo / Valor por ação /
                   Yield na data-ex rows wear their chips (the proventos
                   badge pastel, the DPA ladder, the dividend-yield
                   ladder — the schemes the rest of the tab already wore)
  - historico()  → full event list + corporate actions + subscriptions
                   (custom client renderer: type pills, year filter,
                   sortable columns, upcoming-payments card; the Yield Ex
                   column wears the dividend-yield chip since [v1.28.10])
  - anual()      → per-ex-year aggregation table (Eventos, Dividendos,
                   JCP, Rendimento, Total, Δ% YoY, Yield no ano — the
                   yield column wears the dividend-yield ladder chip
                   since [v1.28.10]) + stacked chart + DVA-declared
                   table (DFP 7.08.04.*)

Sections are emitted in the SAME generic shape the valuation tab uses
(table / two_column / chart with chart_data) so the client reuses
valKpisHtml + valSectionsHtml + mountValCharts unchanged.
"""
from __future__ import annotations

import math
import os
import sys
import time
import traceback
from bisect import bisect_left
from datetime import date, timedelta
from typing import Any

# TTL for the per-ticker events cache — one dividends.db scan + (optional)
# cotahist range scan serves all three subtabs (mirrors PriceService).
_EVENTS_TTL = 60.0


def _log_err(where: str, e: Exception) -> None:
    print(f"[webui] {where} failed: {e}\n{traceback.format_exc()}", file=sys.stderr)


# ── Type normalization ───────────────────────────────────────────────────────

_TYPES: dict[str, tuple[str, str]] = {
    "DIVIDENDO":       ("Dividendo", "div"),
    "JRS CAP PROPRIO": ("JCP", "jcp"),
    "JRS":             ("JCP", "jcp"),
    "RENDIMENTO":      ("Rendimento", "rend"),
    "AT MONETARIA":    ("Atualização Monetária", "at_monetaria"),
    "REST CAP DIN":    ("Restituição de Capital", "rest"),
    "RESTITUICAO":     ("Restituição de Capital", "rest"),
    "RESTITUIÇÃO":     ("Restituição de Capital", "rest"),
}

# PT-BR tooltips for the event types (client shows them on the badge).
_TYPE_TOOLTIPS: dict[str, str] = {
    "Dividendo":   "Dividendo = distribuição de lucros aos acionistas.",
    "JCP":         "JCP = Juros sobre Capital Próprio (dedutível fiscalmente; valor bruto).",
    "Rendimento":  "Rendimento = distribuição de resultado (comum em fundos).",
    "Atualização Monetária": "Atualização Monetária = correção do valor nominal distribuído.",
    "Restituição de Capital": "Restituição de Capital = devolução de capital aos acionistas.",
}

# Chart palette — [v1.28.6 fix 1] the user's proventos.png pastels,
# [v1.28.8] the darker cut (the webui wash-out fix — same -0.09 HSL L
# drop as skills/_colors/proventos.py, the registry these mirror).
_C_DIVIDENDO = "#F9CEA2"
_C_JCP = "#ECA6A6"
_C_RENDIMENTO = "#DCB1C4"
_C_ATM = "#BFB3DA"
_C_REST = "#FFD96B"
_C_OUTROS = "#CCD5E1"  # [v1.28.9] registry value — was #CBD5E1 (1-bit drift)
_C_YIELD = "#16a34a"


def _fmt(value: Any, spec: str) -> str:
    """apply_fmt wrapper with dash fallback (mirrors dividends report.py)."""
    if value is None:
        return "—"
    try:
        from webui.ports import apply_fmt
        return apply_fmt(value, spec)
    except Exception:
        return str(value)


def _fmt_rate(value: float | None) -> str:
    """Per-share BRL with 6 decimals — [v1.28.6 fix 1] the user's ask:
    values like R$ 1,13 and R$ 0,994671 mix 2-4-6 decimal forms; one
    fixed 6-decimal form makes the tables comparable at a glance."""
    if value is None:
        return "—"
    try:
        s = f"{value:,.6f}"
        return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return "—"


def _fmt_date(iso: str | None) -> str:
    """ISO YYYY-MM-DD → DD/MM/YYYY (dash when missing/placeholder)."""
    if not iso or len(iso) < 10 or iso >= "9999":
        return "—"
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"


# [v1.28.6 fix 1] DPA-range color for a per-share rate (the user's
# DPA.png ranking — skills/_colors/dpa.py, the user's exact hexes).
def _dpa_color(rate: float | None) -> dict | None:
    if rate is None:
        return None
    try:
        from skills._colors.dpa import dpa_range_color
        c = dpa_range_color(float(rate))
        return {"bg": c["bg"], "color": c["color"], "range": c["range"]}
    except Exception:
        return None


# [v1.28.9] Div-Yield + Payout range chips for the proventos KPI cards
# (skills/_colors/divyield.py · payout.py — the same schemes the
# Comparação grid's Div Yield / Payout rows wear; no new colors).
def _range_chip(module: str, fn: str, value: float | None) -> dict | None:
    if value is None:
        return None
    try:
        import importlib
        c = getattr(importlib.import_module(f"skills._colors.{module}"), fn)(float(value))
        return {"bg": c["bg"], "color": c["color"], "range": c["range"]} if c.get("bg") else None
    except Exception:
        return None


def _divyield_chip(value: float | None) -> dict | None:
    return _range_chip("divyield", "divyield_range_color", value)


def _payout_chip(value: float | None) -> dict | None:
    return _range_chip("payout", "payout_range_color", value)


# [v1.28.10] The Tipo badge chip — the proventos palette (skills/_colors/
# proventos.py) on a KPI-shaped row: the same pastel the histórico's
# badges wear, riding the generic {bg, color} chip (no range — the chip's
# tooltip comes from the row's own tooltip).
def _tipo_chip(type_key: str | None) -> dict | None:
    if not type_key:
        return None
    try:
        from skills._colors.proventos import provento_color
        c = provento_color(type_key)
        return {"bg": c["bg"], "color": c["color"]} if c.get("bg") else None
    except Exception:
        return None


# [v1.28.6 fix 1] The proventos badge palette (skills/_colors/proventos.py
# — the user's Google-Sheets pastels, solid bg + dark text).
def _prov_palette() -> dict[str, dict[str, str]]:
    try:
        from skills._colors.proventos import provento_colors
        return provento_colors()
    except Exception:
        return {}


# [v1.28.6 fix 1] The corporate-actions palette (skills/_colors/eventos.py
# — dark solid backgrounds + white text, the eventos_proventos.png set).
def _evento_color(label: str) -> dict | None:
    try:
        from skills._colors.eventos import evento_color
        return evento_color(label)
    except Exception:
        return None


def _num_or_none(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _days_between(a: str, b: str) -> int:
    """Calendar-day distance of two ISO dates (a huge number when
    either is empty — [v1.22.4] the DDM merge's near-date check must
    NEVER treat a missing date as "near")."""
    try:
        from datetime import date as _d
        if not a or not b:
            return 99999
        return (_d.fromisoformat(a[:10]) - _d.fromisoformat(b[:10])).days
    except ValueError:
        return 99999


# ── [v2.1.14] the split chain + the share-class helpers ─────────────────────

def _ticker_share_class(ticker: str) -> str | None:
    """[v2.1.14] The ticker's OWN share class (the B3 suffix rule — the
    same digit vocabulary _pick_class_row reads): …3 → "on"; …4–…8 →
    "pn" (the PN classes A–D all share the FRE PN column); …11 and
    anything else → None (units/ETFs/FIIs have no class of their own —
    the issuer-wide basis stays, which _unit_refused already refuses
    where it must)."""
    tk = str(ticker or "").strip().upper()
    if not tk or len(tk) < 2 or not tk[-1:].isdigit():
        return None
    if tk[-2:] == "11":
        return None
    d = tk[-1]
    if d == "3":
        return "on"
    if d in "45678":
        return "pn"
    return None


# [v2.1.14] Only the share-count MULTIPLIERS enter the chain. B3's
# stock_dividends table also carries redemption-shaped labels (RESG
# TOTAL RV · CIS RED CAP — rows that pay the holder OUT); those are
# not share-multiplications and never adjust a per-share rate
# (dividing a historical DPA by a redemption "factor" would invent a
# precision the source does not carry).
_SPLIT_ACTION_LABELS = ("DESDOBRAMENTO", "BONIFICACAO", "GRUPAMENTO",
                        "INPLIT", "SPLIT")

# [v2.1.14] ticker → [(effective_date, qty_multiplier)] — the in-module
# per-ticker cache the per-year/per-month loops need (each anual()/
# mensal() call adjusts EVERY event; one stock_dividends read per ticker
# per process, not one per event). Stock dividends are rare, immutable
# history — a process-lifetime cache is honest here.
# [v2.2.0.10] THE ROOT JOINS THE KEY (the root-isolation contract, same
# shape _events_cache/_selfheal_tried already carry — see
# _data_root_key below): the chain reads the resolved root's own
# b3-dividends DB, so a WEBUI_DATA_ROOT switch mid-process must never
# serve the previous root's split chain under the new root's adjusted
# rates. Key: (resolved data root, ticker).
_SPLIT_FACTOR_CACHE: dict[tuple[str, str], list[tuple[str, float]]] = {}


def _split_factor_chain(ticker: str) -> list[tuple[str, float]]:
    """The ticker's split chain — [(effective_date, qty_multiplier)]
    (new shares per old share), the B3 feed's per-ISIN duplicates
    already folded.

    B3's factor conventions (the v1.6 client note's own reading of the
    live feed, confirmed against the synced rows: PETR4's 2008 2:1
    desdobramento rides factor 100, its 1994 bonificação 33,33, its
    2000 grupamento 100→1 rides 0,01):
      - DESDOBRAMENTO / BONIFICAÇÃO ride the PERCENT-ON-POSITION form
        → multiplier = 1 + f/100 (f=100 dobra a posição; f=33,33 → ×1,3333);
      - GRUPAMENTO / INPLIT ride the DIRECT RATIO (new/old, < 1)
        → multiplier = f (0,01 = grupamento 100→1); a defensive f > 1
        reads as the inverse 1/f — the only grupamento shape that can
        be meant by a number that size.
    Effective date = COALESCE(last_date_prior, approved_on) — the
    historico()'s own ordering convention (a stock dividend without an
    ex-date still happened, anchored on its approval date).
    Dedupe by (date, label, multiplier): the feed stores ONE row per
    ISIN — PETR4's 2008 desdobramento rides TWO PETR4 rows (the ON +
    the PN ISINs) and a naive chain would compound it 2×.
    """
    tk = str(ticker or "").strip().upper()
    # [v2.2.0.10] the resolved root rides the key (see the cache's
    # block comment): a root switch is a MISS, never the previous
    # root's chain — the same contract _events' (root, ticker) key
    # already keeps.
    key = (_data_root_key(), tk)
    hit = _SPLIT_FACTOR_CACHE.get(key)
    if hit is not None:
        return hit
    chain: list[tuple[str, float]] = []
    try:
        from data_sources.b3.dividends.catalog import connect
        conn = connect(read_only=True)
        try:
            rows = conn.execute(
                "SELECT label, approved_on, last_date_prior, factor "
                "FROM stock_dividends WHERE ticker = ?",
                (tk,),
            ).fetchall()
        finally:
            conn.close()
        seen: set[tuple[str, str, float]] = set()
        for r in rows:
            label = (r["label"] or "").strip().upper()
            if not any(k in label for k in _SPLIT_ACTION_LABELS):
                continue          # the redemption family — see the note above
            f = _num_or_none(r["factor"])
            if f is None or f <= 0:
                continue          # B3 ships the occasional factor-less row
            if "GRUPAMENTO" in label or "INPLIT" in label:
                m = f if f < 1 else 1.0 / f
            else:
                m = 1.0 + f / 100.0
            eff = (r["last_date_prior"] or r["approved_on"] or "")[:10]
            if not eff:
                continue
            key = (eff, label, round(m, 9))
            if key in seen:
                continue
            seen.add(key)
            chain.append((eff, m))
        chain.sort()
    except Exception as e:
        # missing DB / missing table (the seeded fixtures carry only
        # cash_dividends) / any read error → NO chain → the raw rates
        # ride unchanged (an adjustment we cannot compute honestly is
        # an adjustment we do not make).
        _log_err("proventos split chain", e)
        chain = []
    _SPLIT_FACTOR_CACHE[key] = chain
    return chain


def _split_adjusted_rate(ticker: str, ex_date: str | None,
                         rate: float | None,
                         as_of: str | None = None) -> float | None:
    """[v2.1.14] The rate re-based onto a comparable per-share count.

    adjusted = rate ÷ Π(multiplier of every split whose effective date
    falls in ex_date ≤ eff ≤ as_of) — the cumulative chain: a dividend
    paid before a 2:1 split was paid on PRE-split shares (1 old share
    became 2), so its per-share value halves on today's count. `as_of`
    bounds the chain: None (default) → today (the per-year DPA table,
    Δ%, TTM reads — every year on ONE comparable basis); an explicit
    date → the chain up to that date (the year-end YIELD divides by
    THAT year's 31/12 close, so a LATER split must not discount it).
    Events after the last split ride an empty chain — the no-op that
    keeps the TTM reads safe (recent rates are already on current
    shares; a split inside the window adjusts exactly the months
    before it). No anchor date / no rate → the raw value stays (the
    honest read beats an invented adjustment).
    """
    if rate is None:
        return None
    if not ex_date or len(str(ex_date)) < 10:
        return rate
    ex = str(ex_date)[:10]
    cum = 1.0
    for eff, m in _split_factor_chain(ticker):
        if eff >= ex and (as_of is None or eff <= as_of):
            cum *= m
    if cum == 1.0:
        return rate
    return float(rate) / cum


# [v2.1.1 · the trio rework] _quarter_end RETIRED — the TTM quarterly
# series is gone (the overview now ships the Anual's own year-end
# yield twin); nothing else sampled by quarter.


def _data_root_key() -> str:
    """[v2.2.0.9] G15 — THE ROOT IN THE EVENTS-CACHE IDENTITY (the
    root-isolation sweep): the per-ticker events cache and the
    b3-dividends self-heal flags below were keyed by ticker alone, so
    a long-lived ProventosService (the module-level singletons the
    Carteira join — portfolio_provents._prov_svc — and the Painel's
    two proventos cards — home._PROV_SERVICE — ride) kept serving the
    PREVIOUS root's cached events, and never re-healed its own
    data-less tickers, for the TTL's remainder after a data-root
    switch. The resolved data root — the ONE catalog chain every
    data_source rides (imported from data_sources._base.catalog, never
    core.config directly: the §9 spinoff boundary keeps its import
    inventory) — joins every key: a different root is a cache miss,
    never a cross-root hit. The same contract portfolio_provents.py's
    v2.2.0.8 module caches (_RECV12_CACHE / _ADJ_CACHE) already carry."""
    try:
        from data_sources._base.catalog import resolve_data_root
        return str(resolve_data_root()[0])
    except Exception:
        return ""


class ProventosService:
    """Proventos data service — dividends.db + (optional) cotahist + DVA."""

    def __init__(self) -> None:
        # (data root, ticker) → (fetched_at_monotonic, events list)
        # [v2.1.10] the entry carries the OFFLINE flag (claude 2 — see
        # _events' cache-read rule). [v2.2.0.9] G15 — the resolved
        # data root rides the key (a root switch is a miss, never the
        # previous root's cached events — see _data_root_key above).
        self._events_cache: dict[tuple[str, str],
                                 tuple[float, list[dict], bool]] = {}
        # [v1.28.6 fix 1] tickers whose b3-dividends self-heal already ran
        # (one network attempt per ticker per process — a data-less ticker
        # must not re-fire on every visit). [v2.2.0.9] G15 — the flag is
        # (data root, ticker)-scoped: the verdict belongs to the root it
        # healed, so a data-root switch re-arms the heal for the new
        # root's own data-less tickers.
        self._selfheal_tried: dict[tuple[str, str], bool] = {}

    # ── shared: price map (cotahist, graceful) ──────────────────────────────

    @staticmethod
    def _price_map(ticker: str, date_from: str, date_to: str):
        """(dates_sorted, closes) from cotahist — ([], []) when unavailable."""
        try:
            from skills.cvm.calculations.engines.price import price_series
            series = price_series(ticker, date_from, date_to)
        except Exception as e:
            _log_err("proventos price_series", e)
            series = []
        return ([p["date"] for p in series], [p["close"] for p in series])

    @staticmethod
    def _last_close_before(dates: list[str], closes: list[float],
                           ref: str) -> float | None:
        """Last close strictly BEFORE `ref` (the cum-price for yield at ex)."""
        i = bisect_left(dates, ref) - 1
        if i < 0:
            return None
        return closes[i]

    # ── shared: all events, deduped + enriched + cached ─────────────────────

    def events_for(self, ticker: str, offline: bool = False) -> list[dict]:
        """[v1.22.3] PUBLIC read of ``_events`` for the Carteira join
        (proventos per position / yield-on-cost) — same deduped,
        normalized, cached events; an empty list on any failure (the
        Carteira view degrades to "sem proventos", never an error).

        [v2.1.9] ``offline=True`` skips the self-heal network sync —
        the Painel's two proventos cards ride it (the grid must never
        wait on the network: the v2.1.8 30s-grid-stall report; the
        per-ticker walk stays local-SQL and the sync happens where the
        user asked for it — the Sincronização page / the company page)."""
        try:
            return self._events(ticker, offline=offline)
        except Exception as e:
            _log_err("proventos events_for", e)
            return []

    def _events(self, ticker: str, offline: bool = False) -> list[dict]:
        """All cash provents for `ticker` — deduped, normalized, enriched.

        Each event: {ex_date, pay_date, approved_on, event_date, year, type,
        type_key, rate, rate_color, yield_ex, related_to, remarks, classes,
        future}. Sorted by event date ASC. Cached 60s.

        [v1.28.6 fix 1] SELF-HEAL: when NEITHER dividends.db NOR the DDM
        agenda has a single row for the ticker (the "Nenhum provento
        encontrado" wall — a ticker whose b3-dividends never synced, like
        B3SA3 pre-fix), ONE b3-dividends sync runs per ticker per process
        (the free B3 provents API), then the read retries. The
        per-process flag keeps a data-less ticker from re-firing.
        [v2.1.9] ``offline=True`` (the Painel grid's ask) NEVER fires the
        network sync — a data-less ticker answers empty and fast; the
        per-ticker page loads keep the self-heal.
        """
        tk = ticker.upper()
        # [v2.2.0.9] G15 — THE RESOLVED ROOT JOINS EVERY KEY (see
        # _data_root_key): the cache read, the self-heal verdict and
        # the write all speak (root, ticker), so a long-lived service
        # never serves the previous root's events — and a root switch
        # re-arms its own tickers' heal — after the data root moves.
        key = (_data_root_key(), tk)
        hit = self._events_cache.get(key)
        if hit and time.monotonic() - hit[0] < _EVENTS_TTL:
            # [v2.1.10] claude 2 — an OFFLINE-EMPTY result never blocks
            # the self-heal path: the Painel grid (offline=True) cached
            # ``[]`` for the full 60s TTL, so opening that ticker's own
            # Proventos page right after read the cached empty list and
            # the "Nenhum provento encontrado" wall — the self-heal
            # the offline walk was supposed to leave alone never ran.
            # The entry is served when it carries EVENTS or was written
            # by a NON-offline read (a heal already ran — a verdict);
            # an offline-empty entry is only served to another offline
            # read (which never heals anyway).
            if hit[1] or not hit[2] or offline:
                return hit[1]
        events = self._fetch_events(tk)
        # [v1.28.6 fix 1] The self-heal NEVER fires under pytest or the
        # CVM_SKIP_SYNC escape hatch (the established convention — tests
        # stay hermetic, no network from the suite).
        _heal_allowed = (
            not offline
            and os.environ.get("CVM_SKIP_SYNC") != "1"
            and "PYTEST_CURRENT_TEST" not in os.environ
        )
        if not events and _heal_allowed and not self._selfheal_tried.get(key):
            self._selfheal_tried[key] = True
            try:
                from data_sources.b3.dividends.sync_engine import sync as _b3div
                res = _b3div(ticker=tk, force=False)
                if res.get("status") in ("ok", "skipped"):
                    events = self._fetch_events(tk)
            except Exception as e:
                print(f"[webui] proventos self-heal({tk}) skipped: {e}",
                      file=sys.stderr)
        # [v2.1.10] an OFFLINE EMPTY result is not cached as a verdict
        # (the self-heal path re-reads on the next call); everything
        # else caches under the same 60s TTL.
        if events or not offline:
            self._events_cache[key] = (time.monotonic(), events, offline)
        return events

    # [v2.1.14] deepseek 2 — the composition disclosure the combined
    # unit row carries on its remarks (the histórico shows it on the
    # event; the honest caveat rides the number it qualifies).
    _UNIT_COMPOSE_NOTE = ("composição 1 ON + 1 PN assumida — TAEE11 e "
                          "KLBN11 têm 1 ON + 2 PN; sem o detalhe por "
                          "unidade na fonte, a soma é a melhor "
                          "estimativa honesta")

    @staticmethod
    def _unit_pair_rows(rows: list[dict]) -> tuple[dict, dict] | None:
        """[v2.1.14] The (OR, PN) class pair of a unit's event group —
        None when the group carries no dual-class pair, or carries the
        unit's OWN row (the UN marker — the source of truth that wins
        before any combine)."""
        unit_row = on_row = pn_row = None
        for r in rows:
            marker = (r.get("isin_code") or "")[9:11]
            if marker == "UN":
                unit_row = r
            elif marker == "OR" and on_row is None:
                on_row = r
            elif marker == "PR" and pn_row is None:
                pn_row = r
        if unit_row is not None:
            return None                    # B3 carries the unit itself
        if on_row is not None and pn_row is not None:
            return on_row, pn_row
        return None

    @staticmethod
    def _pick_class_row(rows: list[dict], ticker: str) -> dict:
        """When share classes carry DIFFERENT rates, pick the ticker's class.

        ISIN convention: the share-class marker sits at NSIN positions 7-8
        (string slice [9:11]): 'PR' = preferencial, 'OR' = ordinária. Ticker
        suffix rule (B3): '3' = ON (prefer 'OR'); '4'–'8' = PN classes A–D
        (prefer 'PR'); UNITS ('11') and anything unmatched → highest rate
        (the PN minimum-dividend asymmetry makes this the safer display).
        [v2.0.8] The old rule read ONLY the final digit and treated every
        even digit as PN — a '7' ticker (PNC, a preferred class) wrongly
        picked the ordinary row and an '11' unit wrongly picked ON (the
        external review's P1 finding).
        [v2.1.14] deepseek 2 — THE UNIT COMBINE: a …11 ticker's group
        with the two CLASS rows and NO row for the unit itself reads
        rate_on + rate_pn (the standard B3 unit is 1 ON + 1 PN — the
        unit's holder receives BOTH shares' proventos; the old
        highest-rate fallback kept ONE class's rate and understated the
        unit ~2×). B3's own unit row (ISIN marker 'UN') still wins —
        the source of truth; the 1 ON + 2 PN shapes (TAEE11, KLBN11)
        are the disclosed exception (the combined row's remarks carry
        the composition note).
        """
        want = None
        if ticker and len(ticker) >= 2 and ticker[-2:] == "11":
            # [v2.1.14] THE UNIT LANE — see docstring. B3's OWN unit row
            # (ISIN marker 'UN') is the source of truth: it carries the
            # unit's own per-unit rate and beats BOTH the combine and
            # the highest-rate fallback (a ZZ tail with a bigger number
            # is not the unit's provento).
            un_row = next((r for r in rows
                           if (r.get("isin_code") or "")[9:11] == "UN"), None)
            if un_row is not None:
                return un_row
            pair = ProventosService._unit_pair_rows(rows)
            if pair is not None:
                on_row, pn_row = pair
                r_on = _num_or_none(on_row.get("rate")) or 0.0
                r_pn = _num_or_none(pn_row.get("rate")) or 0.0
                combined = dict(on_row)
                combined["rate"] = r_on + r_pn
                base_rem = (on_row.get("remarks") or "").strip()
                combined["remarks"] = (
                    (base_rem + " · " if base_rem else "")
                    + ProventosService._UNIT_COMPOSE_NOTE)
                # [v2.1.15] deepseek 3 — the exception rides LOUD: the
                # ⚠ flag on the rate cell (a remarks footnote was the
                # only surface that said "assumed 1 ON + 1 PN" while
                # TAEE11/KLBN11's true 1+2 shape still reads ~33% low).
                combined["unit_composed"] = True
                return combined
            want = None            # units → highest-rate fallback (above)
        elif ticker and ticker[-1:].isdigit():
            digit = ticker[-1]
            if digit == "3":
                want = "OR"        # ordinária
            elif digit in "45678":
                want = "PR"        # PN classes A–D
        if want:
            for r in rows:
                if (r.get("isin_code") or "")[9:11] == want:
                    return r
        return max(rows, key=lambda r: _num_or_none(r.get("rate")) or 0.0)

    def _fetch_events(self, tk: str) -> list[dict]:
        from data_sources.b3.dividends.catalog import connect
        try:
            conn = connect(read_only=True)
        except FileNotFoundError:
            # [v1.22.4] No B3 dividends.db at all — the DDM merge below
            # still fills what the agenda source knows (graceful, not
            # an empty tab).
            conn = None
        rows: list[dict] = []
        if conn is not None:
            try:
                rows = [dict(r) for r in conn.execute(
                    "SELECT label, isin_code, approved_on, last_date_prior, "
                    "       rate, related_to, payment_date, remarks "
                    "FROM cash_dividends WHERE ticker=? "
                    "ORDER BY COALESCE(last_date_prior, payment_date, approved_on) ASC",
                    (tk,),
                ).fetchall()]
            finally:
                conn.close()

        if not rows:
            # Still run the pipeline (the DDM merge + enrichment) — an
            # empty B3 answer is not the end of the events.
            dates: list[str] = []
            closes: list[float] = []
            try:
                dates, closes = self._price_map(tk, "1990-01-01",
                                                date.today().isoformat())
            except Exception as e:
                _log_err("proventos price map", e)
            events = self._merge_ddm(tk, [], dates, closes,
                                     date.today().isoformat())
            events.sort(key=lambda e: e["event_date"] or "")
            return events

        # ── dedupe across share classes ──
        groups: dict[tuple, list[dict]] = {}
        order: list[tuple] = []
        for r in rows:
            key = (r.get("label"), r.get("approved_on"), r.get("last_date_prior"),
                   r.get("payment_date"), r.get("related_to"))
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(r)

        merged: list[tuple[dict, int]] = []
        for key in order:
            grp = groups[key]
            rates = {_num_or_none(r.get("rate")) for r in grp}
            rates.discard(None)
            # [v2.1.14] deepseek 2 — a UNIT ticker's group resolves
            # through _pick_class_row EVEN when the two class rates are
            # EQUAL (the common case: 1,00 ON + 1,00 PN): the old
            # len(rates) <= 1 branch kept grp[0] and understated the
            # unit's provento 2× (the unit holds BOTH shares — the
            # combine applies to equal rates just the same).
            if len(rates) <= 1 and not (
                    len(tk) >= 2 and tk[-2:] == "11"
                    and self._unit_pair_rows(grp) is not None):
                keep, classes = grp[0], len({r.get("isin_code") for r in grp})
            else:
                keep, classes = self._pick_class_row(grp, tk), 1
            merged.append((keep, classes))

        # ── price context for yield-at-ex (one scan, graceful when missing) ──
        today = date.today().isoformat()
        dates: list[str] = []
        closes: list[float] = []
        try:
            dates, closes = self._price_map(tk, "1990-01-01", today)
        except Exception as e:
            _log_err("proventos price map", e)

        # ── normalize + enrich ──
        events: list[dict] = []
        for keep, classes in merged:
            label_raw = (keep.get("label") or "").strip().upper()
            type_pt, type_key = _TYPES.get(label_raw,
                                           (label_raw.title() or "—", "outros"))
            ex_date = keep.get("last_date_prior") or ""
            pay_date = keep.get("payment_date") or ""
            approved = keep.get("approved_on") or ""
            event_date = ex_date or pay_date or approved
            rate = _num_or_none(keep.get("rate"))
            yield_ex = None
            if rate is not None and dates and ex_date:
                px = self._last_close_before(dates, closes, ex_date)
                if px is not None and px > 0:
                    yield_ex = rate / px
            events.append({
                "ex_date": ex_date,
                "pay_date": pay_date,
                "approved_on": approved,
                "event_date": event_date,
                "year": int(event_date[:4]) if event_date[:4].isdigit() else None,
                "type": type_pt,
                "type_key": type_key,
                "rate": rate,
                "rate_color": _dpa_color(rate),
                "yield_ex": yield_ex,
                # [v1.28.10] the dividend-yield ladder chip (the same
                # scheme the KPI + anual table wear) for the histórico's
                # Yield Ex column — mirrors rate_color's contract.
                "yield_color": _divyield_chip(yield_ex),
                "related_to": keep.get("related_to") or "",
                "remarks": keep.get("remarks") or "",
                # [v2.1.15] deepseek 3 — the unit-combine flag rides the
                # event (the client paints ⚠ on the rate cell).
                "unit_composed": bool(keep.get("unit_composed")),
                "classes": classes,
                "future": bool(pay_date and pay_date > today),
                "source": "b3",
            })
        events = self._merge_ddm(tk, events, dates, closes, today)
        events.sort(key=lambda e: e["event_date"] or "")
        return events

    # ── [v1.22.4] second source: DDM agenda ─────────

    _DDM_TYPES = {"Dividendo": ("Dividendo", "div"),
                  "JCP": ("JCP", "jcp"),
                  "Rendimento": ("Rendimento", "rend"),
                  "Atualização Monetária": ("Atualização Monetária", "at_monetaria"),
                  "Restituição": ("Restituição de Capital", "rest")}

    def _merge_ddm(self, tk: str, events: list[dict],
                   dates: list[str], closes: list[float],
                   today_iso: str) -> list[dict]:
        """Merge the DDM agenda rows into the B3 events — no duplicates.

        The two sources disagree on coverage (the B3 provents API misses
        recent/odd events the agenda publishes and vice-versa — the
        user-visible "proventos limitados"). B3 rows WIN on collision
        (they carry approved_on + remarks + the share-class detail);
        a DDM row is a duplicate when the type matches AND the ex-dates
        are within 5 days AND the per-share rates are within 2% (the
        sources follow slightly different date conventions — data com vs
        ex-date — and rounding).
        """
        try:
            from data_sources.ddm.dividends.catalog import connect as ddm_connect
        except Exception:
            return events
        try:
            conn = ddm_connect(read_only=True)
            rows = [dict(r) for r in conn.execute(
                "SELECT tipo, value, record_date, ex_date, payment_date "
                "FROM dividends WHERE ticker = ?", (tk,)).fetchall()]
            conn.close()
        except Exception:
            return events
        if not rows:
            return events

        def _iso(v: Any) -> str:
            s = str(v or "")
            return s[:10] if len(s) >= 10 else ""

        for r in rows:
            type_pt, type_key = self._DDM_TYPES.get(
                (r.get("tipo") or "").strip(),
                ((r.get("tipo") or "").strip().title() or "—", "outros"))
            rate = _num_or_none(r.get("value"))
            ex_date = _iso(r.get("ex_date")) or _iso(r.get("record_date"))
            pay_date = _iso(r.get("payment_date"))
            event_date = ex_date or pay_date
            if not event_date or rate is None:
                continue
            dup = False
            for ev in events:
                if ev.get("type_key") != type_key:
                    continue
                ev_ex = ev.get("ex_date") or ev.get("event_date") or ""
                near_date = (abs(_days_between(ev_ex, ex_date)) <= 5
                             or (pay_date and ev.get("pay_date") == pay_date))
                ev_rate = ev.get("rate")
                close_rate = (ev_rate is not None and
                              abs(ev_rate - rate) <= max(0.0005, abs(ev_rate) * 0.02))
                if near_date and (close_rate or ev_rate is None or rate == 0):
                    # [v2.1.14] openai P1 1.4 — ENRICH, don't discard:
                    # the B3 twin carries NO rate (ev_rate is None) while
                    # the DDM row HAS one — "B3 wins" used to drop BOTH
                    # (a B3 row with no per-share value AND the DDM row
                    # that carried it). The B3 row keeps its approved_on /
                    # remarks / share-class detail and GAINS the DDM rate
                    # (+ its yield-at-ex, recomputed on the same price
                    # map) — the merge's whole point is the two sources
                    # disagreeing on COVERAGE, not on truth.
                    if ev_rate is None and rate is not None and rate != 0:
                        ev["rate"] = rate
                        ev["rate_color"] = _dpa_color(rate)
                        if dates and ex_date:
                            px = self._last_close_before(dates, closes, ex_date)
                            if px is not None and px > 0:
                                ev["yield_ex"] = rate / px
                                ev["yield_color"] = _divyield_chip(ev["yield_ex"])
                        rem = (ev.get("remarks") or "").strip()
                        if "Dados de Mercado" not in rem:
                            ev["remarks"] = (
                                (rem + " · " if rem else "")
                                + "valor por ação: Dados de Mercado (agenda)")
                    dup = True
                    break
            if dup:
                continue
            yield_ex = None
            if dates and ex_date:
                px = self._last_close_before(dates, closes, ex_date)
                if px is not None and px > 0:
                    yield_ex = rate / px
            events.append({
                "ex_date": ex_date,
                "pay_date": pay_date,
                "approved_on": "",
                "event_date": event_date,
                "year": int(event_date[:4]) if event_date[:4].isdigit() else None,
                "type": type_pt,
                "type_key": type_key,
                "rate": rate,
                "rate_color": _dpa_color(rate),
                "yield_ex": yield_ex,
                "yield_color": _divyield_chip(yield_ex),
                "related_to": "",
                "remarks": "fonte: Dados de Mercado (agenda)",
                "classes": 1,
                "future": bool(pay_date and pay_date > today_iso),
                "source": "ddm",
            })
        return events

    # ── shared helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _type_totals(events: list[dict], year: int | None = None) -> dict[str, float]:
        """Sum of rates per type_key for a given ex-year (None = all)."""
        totals: dict[str, float] = {}
        for e in events:
            if year is not None and e["year"] != year:
                continue
            if e["rate"] is None:
                continue
            totals[e["type_key"]] = totals.get(e["type_key"], 0.0) + e["rate"]
        return totals

    def _year_end_yield(self, events: list[dict], dates: list[str],
                        closes: list[float], year: int,
                        ticker: str = "") -> float | None:
        """Total ex'd in `year` ÷ close at Dec-31 (or the year's last close).

        [v2.1.14] TWO NUMERATOR CHANGES: (1) restituição ("rest") is OUT
        — a yield on returned capital is not a yield (restituição is
        return OF capital, not income); (2) the rates ride the split
        chain BOUNDED at the year's own 31/12 (`as_of=f"{year}-12-31"`):
        a 2:1 split mid-year halves the pre-split rates so the
        numerator matches the post-split year-end close — and a split
        in a LATER year must NOT discount this one (the unbounded
        today-chain would understate every pre-split year against its
        own year-end price). Empty `ticker` (the pre-v2.1.14 callers'
        default) → no chain, no adjustment.
        """
        total = 0.0
        for e in events:
            if e["year"] != year or e["rate"] is None:
                continue
            if e.get("type_key") == "rest":
                continue          # [v2.1.14] income only — see docstring
            total += _split_adjusted_rate(
                ticker, e.get("ex_date") or e.get("event_date"),
                e["rate"], as_of=f"{year}-12-31") or 0.0
        if not total:
            return None
        ref = f"{year}-12-31"
        i = bisect_left(dates, ref)
        px: float | None = None
        if i < len(dates) and dates[i] == ref:
            px = closes[i]
        elif i > 0 and dates[i - 1][:4] == str(year):
            px = closes[i - 1]
        if px is None or not px or px <= 0:
            return None
        return total / px

    def _event_value(self, tk: str, ev: dict) -> float | None:
        """[v2.1.2] The event's estimated R$ TOTAL — rate × total de
        ações na data de data-ex (``ex_date``, event_date the fallback).

        The trio's third chart reads the VALUE of the proventos (the
        user's ask — the Anual's own DVA chart is the template: "the
        value of provents with stacked bar for types"), and the per-share
        events only carry the rate; the shares engine (FRE history + the
        B3 company_info fallback) supplies the count. The fallback
        applies the CURRENT count backwards when FRE lacks the company,
        so the SEASONALITY SHAPE holds while old absolute values ride a
        named approximation (the chart description says so). None when
        the rate or the share count is missing — the callers keep an
        honest gap (or the R$/ação fallback) instead of a fake zero.
        """
        rate = ev.get("rate")
        if rate is None:
            return None
        ref = ev.get("ex_date") or ev.get("event_date") or ""
        if not ref:
            return None
        # [v2.1.14] THE CLASS BASIS: the rate a …3/…4–…8 ticker carries is
        # its CLASS's own per-share value, so the count is the CLASS's
        # (qtd_acoes_on/qtd_acoes_pn via the shares engine's class lane) —
        # PETR4's DPA × the issuer-wide PETR3+PETR4 count overstated the
        # R$ total ~3×. Units/ETFs/FIIs (…11, letters) keep the issuer-wide
        # basis (their provento is quoted per UNIT — no class lane exists
        # until a units-outstanding resolver does).
        share_class = _ticker_share_class(tk)
        try:
            from skills.cvm.calculations.engines.shares import shares_at
            sh = (shares_at(tk, ref) if share_class is None
                  else shares_at(tk, ref, share_class))
        except Exception as e:                    # pragma: no cover - engine guard
            _log_err("proventos shares_at", e)
            return None
        if not sh or sh <= 0:
            return None
        return float(rate) * float(sh)

    @staticmethod
    def _value_unit(peak: float) -> tuple[float, str, int]:
        """[v2.1.2] The dynamic R$ unit (the DVA chart's own
        convention): R$ bilhões (3 dec) · R$ milhões (1 dec) · R$ (0)."""
        if peak >= 1e9:
            return 1e9, "R$ bilhões", 3
        if peak >= 1e6:
            return 1e6, "R$ milhões", 1
        return 1.0, "R$", 0

    @staticmethod
    def _kpi(label: str, value: Any, spec: str, unit: str = "",
             tooltip: str = "", chip: dict | None = None) -> dict:
        out = {"label": label, "value": _fmt(value, spec), "unit": unit}
        if tooltip:
            out["tooltip"] = tooltip
        # [v1.28.9] Optional range chip (the {bg, color, range} contract
        # the client renders as a .dpa-chip — Div Yield / Payout cards).
        if chip:
            out["chip"] = chip
        return out

    def _error(self, tk: str, e: Exception | None, fallback: str) -> dict:
        if e is not None:
            _log_err("proventos", e)
        return {"ticker": tk, "_error": fallback}

    # ══════════════════════════════════════════════════════════════════════
    # Subtab 1: Visão Geral
    # ══════════════════════════════════════════════════════════════════════

    def overview(self, ticker: str) -> dict[str, Any]:
        """6 KPI cards + Resumo two_column + the ANUAL-TEMPLATE chart pair
        (Composição Anual por Tipo + Yield de cada ano — the whole
        recorded history) + the Sazonalidade below them."""
        tk = ticker.upper()
        try:
            events = self._events(tk)
        except FileNotFoundError:
            return self._error(tk, None,
                "Sem dados de proventos — sincronize a fonte b3_dividends.")
        except Exception as e:
            return self._error(tk, e, "Falha ao consultar proventos.")

        if not events:
            return self._error(tk, None, "Nenhum provento encontrado para este ticker.")

        today = date.today().isoformat()
        today_dt = date.today()

        # ── price context (graceful) ──
        last_price = None
        try:
            from skills.cvm.calculations.engines.price import price_at
            last_price = price_at(tk, today)
        except Exception as e:
            _log_err("proventos price_at", e)

        # TTM paid (ex-date in the last 365 days) + yield
        # [v2.0.8] Bounded BOTH ways — the external review's P1 finding:
        # a future ex-date (an announced dividend whose ex-date hasn't
        # occurred yet) landed inside the trailing 12M because the filter
        # had only a lower bound, inflating ttm_total/yield/payout. The
        # trailing window is now cutoff ≤ event_date ≤ today.
        cutoff = (today_dt - timedelta(days=365)).isoformat()
        # [v2.0.9] EX-DATE ONLY (the external review round's P2): the
        # card reads "Proventos 12M (data-ex)" — an event whose
        # event_date fell back to a PAYMENT/approval date (no ex-date
        # shipped) used to enter the trailing window without an
        # ex-date to belong to it on. The fallback date stays for
        # display/ordering; the TTM window demands a real ex_date.
        #
        # [v2.1.14] INCOME ONLY + THE SPLIT CHAIN: (1) restituição
        # (type_key "rest") is return OF capital, not income — the 12M
        # card, the yield and the payout read INCOME ONLY now (a
        # rest-heavy window used to fabricate payout > 100% and a
        # "yield" that never was income); the CASH-PLANNING surfaces
        # (sazonalidade, agenda, carteira events) keep ALL types —
        # they're cash. A "Restituição 12M" card rides beside whenever
        # the window carried any. (2) the rates ride the split chain —
        # trivially safe here: a post-split event's chain is empty (a
        # no-op), so only the pre-split months inside the window adjust,
        # putting the whole 12M sum on the CURRENT share basis the
        # last_price / LPA it divides against already wear.
        ttm_income = 0.0
        ttm_rest = 0.0
        for e in events:
            if (e["rate"] is None or not e.get("ex_date")
                    or not (cutoff <= e["ex_date"] <= today)):
                continue
            adj = _split_adjusted_rate(tk, e["ex_date"], e["rate"]) or 0.0
            if e.get("type_key") == "rest":
                ttm_rest += adj
            else:
                ttm_income += adj
        ttm_total = ttm_income
        yield_ttm = (ttm_total / last_price) if (last_price and last_price > 0) else None

        # [v1.28.9] Payout (TTM) = proventos por ação (12M) ÷ LPA (12M).
        # The numerator is THIS service's ttm_total (consistent with the
        # "Pago nos últimos 12M" card beside it); the LPA comes from the
        # earnings + shares engines (the same math payout_at uses).
        # [v2.1.14] INCOME ONLY: the numerator is ttm_income — the same
        # ttm_total the 12M card wears (restituição OUT; a rest-heavy
        # year fabricated payout > 100%).
        payout_ttm = None
        if ttm_total:
            try:
                from skills.cvm.calculations.engines.dre.earnings import ttm_earnings_at
                from skills.cvm.calculations.engines.shares import shares_at
                _earn = ttm_earnings_at(tk, today)
                _shares = shares_at(tk, today)
                if _earn and _earn > 0 and _shares and _shares > 0:
                    _lpa = _earn / _shares
                    if _lpa > 0:
                        payout_ttm = ttm_total / _lpa
            except Exception as e:
                _log_err("proventos payout", e)

        # Annual totals per ex-year → média 5A + frequência
        # [v2.1.14] the per-year totals ride the SPLIT CHAIN (the today
        # basis — every year comparable; the 5A average, the CAGR/vol
        # inside _consistencia and the anual table's Δ% are all
        # cross-year reads). rest STAYS in these totals (the 5A card is
        # "total anual por ação", the all-types cash read; only the
        # yield/payout lanes are income-only).
        years = sorted({e["year"] for e in events if e["year"]})
        year_totals = {
            y: math.fsum(
                _split_adjusted_rate(tk, e.get("ex_date") or e.get("event_date"),
                                     e["rate"]) or 0.0
                for e in events
                if e["year"] == y and e["rate"] is not None)
            for y in years}
        complete_years = [y for y in years if y < today_dt.year]
        # [v2.0.9] The 5A average is over the EVENT-BEARING years (the
        # external review round's P2: a no-dividend year is not
        # distinguishable from a coverage gap, so zero-filling it would
        # invent precision) — the card LABELS it honestly now and the
        # tooltip discloses WHICH years the average rode.
        last5 = complete_years[-5:]
        avg_5y = (sum(year_totals[y] for y in last5) / len(last5)) if last5 else None
        freq = (len(events) / len(years)) if years else None

        # Próximo / último pagamento
        upcoming = sorted((e for e in events if e["future"]),
                          key=lambda e: e["pay_date"])
        next_ev = upcoming[0] if upcoming else None
        past = [e for e in events if e["pay_date"] and e["pay_date"] <= today]
        # [v2.0.9] The LAST PAID event by PAYMENT date (the external
        # review round's P2): the list is sorted by event_date (the
        # ex-date fallback order), so past[-1] could name an older
        # payment whose ex-date came later. max() by pay_date reads
        # "the most recent cash that landed".
        last_ev = max(past, key=lambda e: e["pay_date"],
                      default=None) if past else None

        next_val = _fmt_rate(next_ev["rate"]) if next_ev else "—"
        kpis = [
            # [v2.1.12] openai's PT-BR leftover — "Dividend Yield (TTM)"
            # was the only English KPI label on a PT-BR tab.
            self._kpi("Yield de Proventos (12M)", yield_ttm, "pct", "pct",
                      "Yield 12M = proventos por ação nos últimos 12 meses ÷ preço atual. "
                      "[v2.1.14] Renda apenas (exclui Restituição de Capital) e DPA "
                      "ajustado por desdobramentos/grupamentos.",
                      chip=_divyield_chip(yield_ttm)),
            self._kpi("Payout (TTM)", payout_ttm, "pct", "pct",
                      "Payout TTM = proventos por ação nos últimos 12 meses ÷ LPA (12M) — "
                      "quanto do lucro virou provento. Acima de 100% paga mais do que lucra. "
                      "[v2.1.14] Renda apenas — exclui Restituição de Capital "
                      "(devolução de capital, não lucro).",
                      chip=_payout_chip(payout_ttm)),
            self._kpi("Proventos 12M (data-ex)", ttm_total, "brl_full", "BRL",
                      "Soma dos valores por ação com data-ex nos últimos 365 "
                      "dias — proventos com ex-data futura já anunciados "
                      "ficam de fora (estão no Próximo Pagamento). [v2.1.14] "
                      "Renda apenas: exclui Restituição de Capital (devolução "
                      "de capital, não renda — está no card ao lado quando "
                      "houver); DPA ajustado por desdobramentos/grupamentos."),
            # [v2.0.9] The honest 5A label (the external review round's
            # finding): the average rides the EVENT-BEARING years (a
            # no-dividend year is indistinguishable from a coverage
            # gap) — the label says so and the tooltip names the years.
            self._kpi("Média dos Anos com Eventos (5A)", avg_5y, "brl_full", "BRL",
                      "Média do total anual por ação nos 5 anos COMPLETOS "
                      "mais recentes QUE TIVERAM eventos ("
                      + ("; ".join(str(y) for y in last5) if last5 else "sem histórico")
                      + ") — anos sem distribuição não são zero (não dá "
                      "para distinguir de lacuna de cobertura), ficam "
                      "fora da média. [v2.1.14] DPA ajustado por "
                      "desdobramentos/grupamentos."),
            self._kpi("Frequência",
                      f"{freq:.1f}".replace(".", ",") + " /ano" if freq else None,
                      "text", "", "Eventos por ano (média de todo o histórico)."),
            self._kpi("Próximo Pagamento", _fmt_date(next_ev["pay_date"]) if next_ev else None,
                      "text", "date",
                      f"Data do próximo pagamento já anunciado (valor: {next_val})."),
            self._kpi("Anos de Histórico", str(len(years)), "text", "",
                      f"De {years[0]} a {years[-1]}." if years else ""),
        ]
        # [v2.1.14] THE "Restituição 12M" CARD — beside the income card
        # whenever the trailing window carried ANY restituição (the cash
        # is real and the reader deserves the number; it just isn't
        # income — the yield/payout/12M cards above exclude it).
        if ttm_rest > 0:
            rest_card = self._kpi(
                "Restituição 12M (data-ex)", ttm_rest, "brl_full", "BRL",
                "Devolução de capital com data-ex nos últimos 365 dias — é "
                "retorno DE capital (não entra no Yield/Payout ao lado, que "
                "leem renda); DPA ajustado por desdobramentos/grupamentos.")
            for i, k in enumerate(kpis):
                if k["label"] == "Proventos 12M (data-ex)":
                    kpis.insert(i + 1, rest_card)
                    break
            else:
                kpis.append(rest_card)

        # ── [v2.1.8] THE HEAD PAIR — Sustentabilidade ∥ Consistência ──
        # the user's ask ("make Sustentabilidade dos proventos and
        # Consistência dos proventos be side by side and at the top of
        # the page below the KPIs and above Último pagamento realizado"):
        # the two reliability badge cards read FIRST (the verdict
        # before the calendar), wrapped in ONE .val-pair-grid
        # (pair_with_next — the flag only rides when BOTH exist, else
        # the pair would swallow whatever section follows; a lone one
        # renders alone).
        head_secs: list[dict] = []
        try:
            from webui.services.valuation import ValuationService
            s = ValuationService().sustainability(tk)
            if isinstance(s, dict) and "_error" not in s \
                    and s.get("payout") is not None:
                head_secs.append({
                    "type": "sustentabilidade",
                    "title": "Sustentabilidade dos proventos",
                    "badge": s.get("badge"),
                    "payout_br": s.get("payout_br"),
                    "cobertura_fco_br": s.get("cobertura_fco_br"),
                    "lucro_liquido_br": s.get("lucro_liquido_br"),
                    "fco_br": s.get("fco_br"),
                    "distribuicao_est_br": s.get("distribuicao_est_br"),
                    "note": s.get("note") or "",
                })
        except Exception:
            pass
        try:
            # [v2.1.14] the per-year FIRST EVENT MONTH rides along — the
            # coverage note's data (a history that starts in mar/2023
            # can't honestly read 2023 as a full year; the note names
            # the month the data starts).
            first_event_month: dict[int, int] = {}
            for e in events:
                if not e["year"]:
                    continue
                _m = (e.get("event_date") or "")[5:7]
                if _m.isdigit() and 1 <= int(_m) <= 12:
                    _y = e["year"]
                    if _y not in first_event_month or int(_m) < first_event_month[_y]:
                        first_event_month[_y] = int(_m)
            cons = self._consistencia(year_totals, complete_years,
                                      self._type_totals(events),
                                      first_event_month=first_event_month)
            if cons:
                head_secs.append(cons)
        except Exception:
            pass
        if len(head_secs) == 2:
            head_secs[0]["pair_with_next"] = True

        # ── Resumo two_column (now below the badge pair) ──
        # [v1.28.10] The three scheme-missing values wear their chips:
        # Tipo carries the proventos badge palette (the same pastels the
        # histórico's badges wear), Valor por ação the DPA ladder, Yield
        # na data-ex the dividend-yield ladder — the two_column rows are
        # KPI-shaped, so the chips ride the same ``chip`` key the KPI
        # cards use (valChipHtml renders them).
        def _ev_rows(ev: dict | None) -> list[dict]:
            if not ev:
                return [{"label": "Data de pagamento", "value": "—"}]
            tipo_chip = _tipo_chip(ev.get("type_key"))
            rows = [
                {"label": "Data de pagamento", "value": _fmt_date(ev["pay_date"])},
                {"label": "Data-ex", "value": _fmt_date(ev["ex_date"])},
                {"label": "Tipo", "value": ev["type"], "chip": tipo_chip,
                 "tooltip": _TYPE_TOOLTIPS.get(ev["type"], "")},
                {"label": "Valor por ação", "value": _fmt_rate(ev["rate"]),
                 "chip": _dpa_color(ev["rate"])},
                {"label": "Relativo a", "value": ev["related_to"] or "—"},
            ]
            if ev.get("yield_ex") is not None:
                rows.append({"label": "Yield na data-ex",
                             "value": _fmt(ev["yield_ex"], "pct"),
                             "chip": _divyield_chip(ev["yield_ex"])})
            return rows

        sections: list[dict] = [*head_secs, {
            "type": "two_column",
            "left_title": "Último pagamento realizado",
            "left_rows": _ev_rows(last_ev),
            "right_title": "Próximo pagamento anunciado",
            "right_rows": _ev_rows(next_ev),
        }]

        # ── [v2.1.0] THE AGGREGATION CHARTS ARE BACK on the Visão Geral
        # (the user's call: "also you can restore charts to visao geral,
        # as they are ment to ALL period recorded") — the per-year and
        # the 12-month aggregations ride BOTH surfaces: here they read
        # the WHOLE recorded history (the point of this tab), while the
        # Mensal subtab re-cuts the selected year month by month.
        #
        # [v2.1.1 · the trio rework] THE ANUAL IS THE TEMPLATE (the
        # user's ask: "make charts from [the 3 pages] similar in
        # function and order presented… use /proventos/anual as
        # template for order, this one is the best presentation and
        # function"): the Visão Geral now reads the ANUAL'S OWN PAIR —
        # (1) "Composição Anual por Tipo (R$/ação)" (the very chart,
        # same title, same whole-history data) and (2) "Yield de cada
        # ano (%)" (the year-end yield — the TTM quarterly series is
        # OUT, the odd one out), SIDE BY SIDE like the Anual's pair —
        # then (3) the page's own context chart (the sazonalidade)
        # BELOW the pair, the DVA's own position on Anual (the
        # full_row flag — the generic renderer flushes the pair grid
        # and gives the chart its own full-width row).

        # ── [v2.1.4] chart: Composição Mensal por Tipo — the user's
        # ask ("Composição Anual por Tipo chart - not anual - display
        # per month all the avaiable data"): the whole recorded history
        # cut MONTH BY MONTH, stacked by type. The axis spans EVERY
        # month from the first to the last recorded event (empty
        # months ride as zero — "dont skip months if empty"); the label
        # is MM/AAAA (the pt-BR month form). This is the visão geral
        # OWN read: everything recorded, at the finest granularity.
        month_labels: list[str] = []
        month_by_type: dict[str, list[float | None]] = {
            k: [] for k in ("div", "jcp", "rend", "at_monetaria",
                            "rest", "outros")}
        month_tot_map: dict[str, float] = {}
        for e in events:
            if e["rate"] is None or not e["event_date"]:
                continue
            ym = e["event_date"][:7]
            if len(ym) != 7 or ym[5:7] not in \
                    ("01", "02", "03", "04", "05", "06", "07", "08",
                     "09", "10", "11", "12"):
                continue
            key = e.get("type_key") or "outros"
            if key not in month_by_type:
                key = "outros"
            b = month_by_type.setdefault("_" + ym, {})
            b[key] = b.get(key, 0.0) + float(e["rate"])
            month_tot_map[ym] = month_tot_map.get(ym, 0.0) + float(e["rate"])
        first_ym = min(month_tot_map) if month_tot_map else ""
        # the window runs to the LATER of (the current month, the last
        # recorded/announced event month) — a FUTURE announced event is
        # available data too ("display per month all the avaiable
        # data"), so the axis reaches it.
        last_ym = max(today[:7], max(month_tot_map)) \
            if month_tot_map else today[:7]
        if first_ym and first_ym <= last_ym:
            _y, _m = int(first_ym[:4]), int(first_ym[5:7])
            while True:
                ym = f"{_y:04d}-{_m:02d}"
                month_labels.append(f"{_m:02d}/{_y}")
                for k in ("div", "jcp", "rend", "at_monetaria",
                          "rest", "outros"):
                    b = month_by_type.get("_" + ym) or {}
                    month_by_type[k].append(round(b.get(k, 0.0), 6))
                if ym == last_ym:
                    break
                _m += 1
                if _m > 12:
                    _m = 1
                    _y += 1
        if len(month_labels) >= 2:
            sections.append({
                "type": "chart",
                "title": "Composição Mensal por Tipo (R$/ação)",
                "description": "Proventos por ação empilhados por tipo, "
                               "mês a mês — todo o histórico gravado.",
                "chart_data": {
                    "type": "bar",
                    "data": {
                        "labels": month_labels,
                        "datasets": [
                            {"label": "Dividendo", "data": month_by_type["div"],
                             "backgroundColor": _C_DIVIDENDO, "borderWidth": 0},
                            {"label": "JCP", "data": month_by_type["jcp"],
                             "backgroundColor": _C_JCP, "borderWidth": 0},
                            {"label": "Rendimento", "data": month_by_type["rend"],
                             "backgroundColor": _C_RENDIMENTO, "borderWidth": 0},
                            {"label": "Atual. Monetária", "data": month_by_type["at_monetaria"],
                             "backgroundColor": _C_ATM, "borderWidth": 0},
                            {"label": "Restituição", "data": month_by_type["rest"],
                             "backgroundColor": _C_REST, "borderWidth": 0},
                            {"label": "Outros", "data": month_by_type["outros"],
                             "backgroundColor": _C_OUTROS, "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"stacked": True, "ticks": {"maxRotation": 90,
                                                          "autoSkip": True,
                                                          "maxTicksLimit": 36}},
                        "y": {"stacked": True, "beginAtZero": True},
                    }},
                },
            })

        # ── [v2.1.4] chart: Yield de cada mês (%) — the user's ask
        # ("Yield de cada ano (%) chart - not anual - display per month
        # all the avaiable data"): the monthly twin of the Anual's own
        # yield — total do mês ÷ último fechamento do mês, one point
        # per event-bearing month over the WHOLE recorded window, on
        # the SAME monthly axis the composition chart above rides
        # (the pair reads 1:1). Months without provento stay null (no
        # fake 0%) and the line SPANS the gaps (the v2.1.2 pair rule:
        # "even if its not continuos, show line"); a month with events
        # but no close is a gap too (dado ausente não é zero).
        try:
            _pmap_from = f"{years[0]}-01-01" if years else today
            dates, closes = self._price_map(tk, _pmap_from, today)
        except Exception as e:
            _log_err("proventos yield chart", e)
            dates, closes = [], []

        def _last_close_le(iso: str) -> float | None:
            """Last close ON or before `iso` (the month-end read)."""
            i = 0
            for j, d in enumerate(dates):
                if d <= iso:
                    i = j + 1
                else:
                    break
            return closes[i - 1] if i > 0 else None

        if len(month_labels) >= 2:
            _y, _m = int(first_ym[:4]), int(first_ym[5:7])
            y_vals: list[float | None] = []
            valid = 0
            for _lbl in month_labels:
                ym = f"{_y:04d}-{_m:02d}"
                # month end: first day of the NEXT month, minus 1
                if _m == 12:
                    me = date(_y, 12, 31)
                else:
                    me = date(_y, _m + 1, 1) - timedelta(days=1)
                me_iso = me.isoformat()
                tot = month_tot_map.get(ym, 0.0)
                px = (_last_close_le(me_iso)
                      if me_iso <= today else None)
                if tot > 0 and px and px > 0:
                    y_vals.append(round(tot / px * 100, 4))
                    valid += 1
                else:
                    y_vals.append(None)
                if ym == last_ym:
                    break
                _m += 1
                if _m > 12:
                    _m = 1
                    _y += 1
            if valid >= 2:
                sections.append({
                    "type": "chart",
                    "title": "Yield de cada mês (%)",
                    "description": "Total do mês ÷ fechamento do mês — "
                                   "todo o histórico gravado.",
                    "chart_data": {
                        "type": "line",
                        "data": {
                            "labels": month_labels,
                            "datasets": [{
                                "label": "Yield no mês (%)",
                                "data": y_vals,
                                "borderColor": _C_YIELD,
                                "backgroundColor": "rgba(22, 163, 74, 0.12)",
                                "fill": True, "tension": 0.25,
                                "spanGaps": True,
                            }],
                        },
                        "options": {"scales": {
                            "x": {"ticks": {"maxRotation": 90,
                                            "autoSkip": True,
                                            "maxTicksLimit": 36}},
                            "y": {"beginAtZero": True},
                        }},
                    },
                })

        # ── chart: Sazonalidade mensal — the whole history ──
        # [v2.1.1] MOVED to position 3 (the page's own context chart —
        # the DVA's position on Anual) AND bucketed by the PAYMENT date
        # (minimax 4 — the chart is titled "Sazonalidade dos PAGAMENTOS"
        # but bucketed the ex-date month; a JCP paid ~2 months later sat
        # in the wrong month, against the house rule "cash credits on
        # the payment date"). pay_date first, event_date the fallback
        # (a no-date event never invents a payment month).
        # [v2.1.2] THE $ VALUE + SIDE BY SIDE (the user's ask — the
        # Anual IS the template: "has 3 charts side by side… Proventos
        # Declarados na DVA por Exercício (R$ bilhões) — the value of
        # provents with stacked bar for types… the Sazonalidade isnt
        # side by side with the other 2 and isnt the $ value but
        # R$/ação"): the full_row flag is GONE (the trio rides ONE
        # fin-charts-grid, side by side like the Anual) and the chart
        # reads the VALUE of the proventos in R$ — rate × total de
        # ações na data-ex, stacked by type (the DVA chart's own
        # presentation). The R$/ação read stays only as the FALLBACK
        # when NO share count exists at all (never a fake zero).
        month_vals = {k: [0.0] * 12 for k in
                      ("div", "jcp", "rend", "at_monetaria", "rest", "outros")}
        month_rates = [0.0] * 12
        have_shares = False
        # [v2.1.3 · openai 6] PARTIAL MONTHS ARE GAPS, NOT ZERO/PARTIAL
        # TOTALS: a month whose events could not ALL be valued (share
        # count missing on some ex-date) renders None in the R$ chart
        # — an honest gap beats a partial sum wearing the month's total.
        month_unvalued = [False] * 12
        for e in events:
            if e["rate"] is None:
                continue
            bucket_date = e.get("pay_date") or e.get("event_date")
            if not (bucket_date and len(bucket_date) >= 7):
                continue
            m = bucket_date[5:7]
            if not (m.isdigit() and 1 <= int(m) <= 12):
                continue
            mi = int(m) - 1
            month_rates[mi] += e["rate"]
            val = self._event_value(tk, e)
            if val is None:
                month_unvalued[mi] = True
                continue
            have_shares = True
            key = e.get("type_key") or "outros"
            if key not in month_vals:
                key = "outros"
            month_vals[key][mi] += val
        month_tot = [sum(month_vals[k][i] for k in month_vals)
                     for i in range(12)]
        if have_shares and any(v > 0 for v in month_tot):
            div_, unit, decimals = self._value_unit(max(month_tot))
            sections.append({
                "type": "chart",
                "title": f"Sazonalidade dos Pagamentos ({unit})",
                "description": "Valor total pago por mês do ano, todo o "
                               "histórico gravado (agrupado pela data de "
                               "pagamento) — quando a empresa concentra "
                               "os pagamentos.",
                "chart_data": {
                    "type": "bar",
                    "data": {
                        "labels": ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
                                   "Jul", "Ago", "Set", "Out", "Nov", "Dez"],
                        "datasets": [
                            {"label": "Dividendo",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["div"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_DIVIDENDO, "borderWidth": 0},
                            {"label": "JCP",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["jcp"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_JCP, "borderWidth": 0},
                            {"label": "Rendimento",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["rend"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_RENDIMENTO, "borderWidth": 0},
                            {"label": "Atual. Monetária",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["at_monetaria"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_ATM, "borderWidth": 0},
                            {"label": "Restituição",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["rest"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_REST, "borderWidth": 0},
                            {"label": "Outros",
                             "data": [None if month_unvalued[i]
                                      else round(month_vals["outros"][i] / div_,
                                                 decimals)
                                      for i in range(12)],
                             "backgroundColor": _C_OUTROS, "borderWidth": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"stacked": True},
                        "y": {"stacked": True, "beginAtZero": True,
                              "title": {"text": unit}},
                    }},
                },
            })
        elif any(v > 0 for v in month_rates):
            # the R$/ação fallback — no share count at all (the honest
            # per-share read beats losing the seasonality)
            sections.append({
                "type": "chart",
                "title": "Sazonalidade dos Pagamentos (R$/ação)",
                "description": "Total por ação em cada mês do ano, todo o "
                               "histórico gravado — quando a empresa "
                               "concentra os pagamentos.",
                "chart_data": {
                    "type": "bar",
                    "data": {
                        "labels": ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
                                   "Jul", "Ago", "Set", "Out", "Nov", "Dez"],
                        "datasets": [{
                            "label": "R$/ação por mês",
                            "data": [round(v, 6) for v in month_rates],
                            "backgroundColor": _C_JCP, "borderWidth": 0,
                        }],
                    },
                    "options": {"scales": {"y": {"beginAtZero": True}}},
                },
            })

        # ── [v1.26.1] IPE announcements — the CVM cross-reference ──
        # The events above are the per-share sources (B3 ∪ DDM agenda).
        # IPE carries the OFFICIAL filings (atas, avisos aos acionistas)
        # announcing each provento — no parsed per-share rate, but the
        # ground truth of what was announced and when. Surfacing them
        # here shows what the per-share sources may have missed (the
        # "way less proventos than it actually had" gap) with the
        # document link for manual confirmation.
        ipe_rows = self._ipe_announcements(tk)
        if ipe_rows:
            sections.append(self._ipe_section(ipe_rows))

        # ── [v2.1.5 → v2.1.8] SUSTENTABILIDADE + [v2.1.7] CONSISTÊNCIA
        # now ride the HEAD PAIR above (the user's layout ask) — the
        # two blocks MOVED to before the two_column; nothing renders
        # here at the tail anymore.

        return {"ticker": tk, "status": "ok", "kpis": kpis, "sections": sections}

    # ── [v2.1.7] the consistência derivation (pure — the same year_totals
    # the overview already computed; kept a static so tests can pin it).
    @staticmethod
    def _consistencia(year_totals: dict[int, float],
                      complete_years: list[int],
                      type_totals_all: dict[str, float],
                      first_event_month: dict[int, int] | None = None) -> dict | None:
        """The reliability read of the payer's own history.

        - CAGR 3A/5A: (último ÷ ano-base)^(1/n) − 1 over CONSECUTIVE
          event-bearing calendar years (a missing base year reads None —
          no invented zero, the Média 5A's own honest rule).
        - streak: consecutive paying years ending at the last complete one.
        - vol (CV): stdev ÷ mean over the last ≤5 event-bearing years.
        - mix: Dividendo vs JCP share of the all-history total.
        - classification: redução (CAGR 3A ≤ −10%) → crescimento
          consistente (3+ consecutive growing years) → irregular
          (CV ≥ 40% or a paying-year gap) → estável.

        [v2.1.14] THE COVERAGE NOTE: the FIRST recorded year of the
        window is partial whenever its first event lands after January
        (the source's coverage starts there — a CAGR whose base year is
        2023-with-10-months overstates the growth); the note names the
        month the data starts, in the same nums line the CAGR/streak
        chips ride. The complete_years guard stays untouched (the
        current year is never complete).
        """
        import statistics as _st
        if not year_totals or not complete_years:
            return None
        last = complete_years[-1]

        def _cagr(n: int) -> float | None:
            base = last - n
            if base not in year_totals or last not in year_totals:
                return None
            b, e = year_totals[base], year_totals[last]
            if not b or not b > 0 or not e > 0:
                return None
            return (e / b) ** (1.0 / n) - 1.0

        # the consecutive paying streak ending at `last`.
        streak = 1 if last in year_totals else 0
        if streak:
            y = last
            while (y - 1) in year_totals:
                y -= 1
                streak += 1

        # the growing streak: consecutive years each paying MORE than
        # the one before (both event-bearing, calendar-consecutive).
        growing = 0
        y = last
        while y in year_totals and (y - 1) in year_totals \
                and year_totals[y] > year_totals[y - 1] > 0:
            growing += 1
            y -= 1

        sample = [year_totals[y] for y in complete_years[-5:]]
        cv = None
        if len(sample) >= 2:
            mean = sum(sample) / len(sample)
            if mean > 0:
                cv = _st.stdev(sample) / mean

        # the paying-year GAP check (a payer that skipped a year inside
        # its own history is irregular by definition).
        has_gap = False
        if len(complete_years) >= 2:
            paying = {y for y in complete_years if y in year_totals}
            if paying:
                lo, hi = min(paying), max(paying)
                has_gap = any(y not in paying for y in range(lo, hi + 1))

        div = type_totals_all.get("div") or 0.0
        jcp = type_totals_all.get("jcp") or 0.0
        tot = sum(type_totals_all.values())
        mix_div = (div / tot) if tot > 0 else None
        mix_jcp = (jcp / tot) if tot > 0 else None

        cagr3, cagr5 = _cagr(3), _cagr(5)
        if cagr3 is not None and cagr3 <= -0.10:
            cls, cls_note = "redução", (
                "O total anual caiu (CAGR 3A " + f"{cagr3 * 100:+.1f}".replace(".", ",")
                + "%) — confira se é um evento único ou o começo de um corte.")
        elif growing >= 3:
            cls, cls_note = "crescimento consistente", (
                f"{growing} anos consecutivos subindo o total anual "
                "(CAGR 3A " + (f"{cagr3 * 100:+.1f}".replace(".", ",") + "%)."
                               if cagr3 is not None else "não calculável)."))
        elif (cv is not None and cv >= 0.40) or has_gap:
            cls, cls_note = "irregular", (
                ("Volatilidade alta (CV " + f"{cv * 100:.0f}".replace(".", ",")
                 + "%)" if cv is not None and cv >= 0.40 else "Ano(s) sem pagamento no meio do histórico")
                + " — o total anual muda demais para ler tendência.")
        else:
            cls, cls_note = "estável", (
                "O total anual se repete ano a ano"
                + (f" (CV {cv * 100:.0f}".replace(".", ",") + "%)."
                   if cv is not None else "."))

        def _pct(v: float | None) -> str:
            return (f"{v * 100:+.1f}".replace(".", ",") + "%") \
                if v is not None else "—"

        nums = []
        nums.append("CAGR 3A " + _pct(cagr3))
        nums.append("CAGR 5A " + _pct(cagr5))
        nums.append(f"{streak} ano(s) seguidos pagando")
        if cv is not None:
            nums.append("vol " + f"{cv * 100:.0f}".replace(".", ",") + "%")
        if mix_div is not None or mix_jcp is not None:
            nums.append("mix "
                        + (f"{mix_div * 100:.0f}".replace(".", ",") + "% div"
                           if mix_div is not None else "—")
                        + " × "
                        + (f"{mix_jcp * 100:.0f}".replace(".", ",") + "% JCP"
                           if mix_jcp is not None else "—"))
        # [v2.1.14] THE COVERAGE NOTE — the first recorded year whose
        # data starts after January is a partial year for every
        # CAGR/base-year read (see docstring); mid-history years with a
        # late first event are just CADENCE (a quarterly payer starts
        # in March every year) and never flag.
        if first_event_month and year_totals:
            first_year = min(year_totals)
            m0 = first_event_month.get(first_year)
            if m0 and m0 > 1:
                mes = ["jan", "fev", "mar", "abr", "mai", "jun",
                       "jul", "ago", "set", "out", "nov", "dez"][m0 - 1]
                nums.append(f"{first_year} parcial — dados a partir de "
                            f"{mes}/{first_year}")
        return {
            "type": "consistencia",
            "title": "Consistência dos proventos",
            "classification": cls,
            "classification_note": cls_note,
            "cagr3_br": _pct(cagr3),
            "cagr5_br": _pct(cagr5),
            "streak": streak,
            "cv_br": (f"{cv * 100:.0f}".replace(".", ",") + "%")
                     if cv is not None else None,
            "mix_div_br": (f"{mix_div * 100:.0f}".replace(".", ",") + "%")
                          if mix_div is not None else None,
            "mix_jcp_br": (f"{mix_jcp * 100:.0f}".replace(".", ",") + "%")
                          if mix_jcp is not None else None,
            "nums": nums,
        }

    # ── [v1.26.1] IPE announcements (CVM) ──────────────────────────────────

    def _ipe_announcements(self, tk: str) -> list[dict]:
        """Proventos-related IPE filings for the ticker's CNPJ, newest first.

        Matches the CVM category taxonomy: the dividend family lives in
        the categoria "Dividendos, Juros sobre o Capital Próprio e
        Outros" plus avisos/atas whose tipo mentions dividendos/juros.
        Degrades to [] (missing ipe.db / bridge miss / any error — the
        section simply doesn't render).
        """
        try:
            from data_sources.cvm._db import connect_ipe
            from data_sources.cvm._bridge import _resolve_via_bridge
        except ImportError:
            return []
        try:
            cnpj, _cd = _resolve_via_bridge(tk)
        except Exception:
            cnpj = None
        if not cnpj:
            return []
        try:
            conn = connect_ipe(read_only=True)
        except Exception:
            return []
        try:
            rows = conn.execute(
                "SELECT data_entrega, categoria, tipo, assunto, link_download "
                "FROM eventos WHERE cnpj = ? AND ("
                "  lower(categoria) LIKE '%dividend%'"
                "  OR lower(tipo) LIKE '%dividend%'"
                "  OR lower(categoria) LIKE '%juros%capital%'"
                "  OR lower(tipo) LIKE '%juros%capital%')"
                " ORDER BY data_entrega DESC LIMIT 40",
                (cnpj,),
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception as e:
            _log_err("proventos ipe announcements", e)
            return []
        finally:
            conn.close()

    @staticmethod
    def _ipe_section(rows: list[dict]) -> dict[str, Any]:
        """'Anúncios de Proventos — CVM (IPE)' table section."""
        table_rows: list[list[Any]] = []
        for r in rows:
            entrega = r.get("data_entrega") or "—"
            assunto = (r.get("assunto") or "").strip()
            link = (r.get("link_download") or "").strip()
            table_rows.append([
                {"text": _fmt_date(entrega) if entrega != "—" else "—",
                 "tooltip": assunto or None, "link": link or None},
                r.get("categoria") or "—",
                r.get("tipo") or "—",
                assunto or "—",
            ])
        return {
            "type": "table",
            "title": f"Anúncios de Proventos — CVM ({len(rows)})",
            "description": (
                "Comunicados oficiais entregues à CVM (IPE — Informações "
                "Periódicas e Eventuais) que anunciam proventos: atas e "
                "avisos com dividendos/juros sobre capital próprio. É a "
                "referência cruzada dos eventos acima — se um anúncio "
                "não tem evento correspondente na lista, o valor por ação "
                "está no documento (a data abre o PDF no site da CVM)."
            ),
            "columns": ["Data Entrega", "Categoria", "Tipo", "Assunto"],
            "rows": table_rows,
            "note": "Fonte: CVM IPE — filtrada por categoria/tipo de "
                    "proventos. Não soma nos gráficos (sem valor por ação "
                    "estruturado).",
        }

    def historico(self, ticker: str) -> dict[str, Any]:
        """Full event list + corporate actions + subscriptions."""
        tk = ticker.upper()
        try:
            events = self._events(tk)
        except FileNotFoundError:
            return self._error(tk, None,
                "Sem dados de proventos — sincronize a fonte b3_dividends.")
        except Exception as e:
            return self._error(tk, e, "Falha ao consultar proventos.")

        if not events:
            return self._error(tk, None, "Nenhum provento encontrado para este ticker.")

        has_price = any(e["yield_ex"] is not None for e in events)

        # Corporate actions (bonificações / desdobramentos / grupamentos)
        # — deduped across share classes (the API returns one row per ISIN:
        # PETR3 ON + PETR4 PN → every desdobramento/bonificação twice).
        actions: list[dict] = []
        try:
            from data_sources.b3.dividends.catalog import connect
            conn = connect(read_only=True)
            try:
                rows = conn.execute(
                    "SELECT label, approved_on, last_date_prior, factor, asset_issued "
                    "FROM stock_dividends WHERE ticker=? "
                    "ORDER BY COALESCE(last_date_prior, approved_on) DESC",
                    (tk,),
                ).fetchall()
                seen: set[tuple] = set()
                for r in rows:
                    d = dict(r)
                    key = (d.get("label"), d.get("approved_on"),
                           d.get("last_date_prior"), _num_or_none(d.get("factor")))
                    if key in seen:
                        continue
                    seen.add(key)
                    actions.append({
                        "ex_date": d.get("last_date_prior") or "",
                        "approved_on": d.get("approved_on") or "",
                        "label": (d.get("label") or "").strip(),
                        "label_color": _evento_color(d.get("label") or ""),
                        "factor": _num_or_none(d.get("factor")),
                        "asset_issued": d.get("asset_issued") or "",
                    })
            finally:
                conn.close()
        except Exception as e:
            _log_err("proventos stock_dividends", e)

        # Subscriptions — deduped across share classes (same per-ISIN
        # duplication as stock_dividends).
        subs: list[dict] = []
        try:
            from data_sources.b3.dividends.catalog import connect
            conn = connect(read_only=True)
            try:
                rows = conn.execute(
                    "SELECT label, approved_on, last_date_prior, percentage, "
                    "       price_unit, subscription_date, trading_period "
                    "FROM subscriptions WHERE ticker=? "
                    "ORDER BY COALESCE(last_date_prior, approved_on) DESC",
                    (tk,),
                ).fetchall()
                seen_sub: set[tuple] = set()
                for r in rows:
                    d = dict(r)
                    key = (d.get("approved_on"), d.get("last_date_prior"),
                           _num_or_none(d.get("percentage")),
                           _num_or_none(d.get("price_unit")))
                    if key in seen_sub:
                        continue
                    seen_sub.add(key)
                    sub_date = d.get("subscription_date") or ""
                    subs.append({
                        "ex_date": d.get("last_date_prior") or "",
                        "approved_on": d.get("approved_on") or "",
                        "percentage": _num_or_none(d.get("percentage")),
                        "price_unit": _num_or_none(d.get("price_unit")),
                        # '9999-12-31' is B3's "no date" placeholder.
                        "subscription_date": "" if sub_date >= "9999" else sub_date,
                        "trading_period": d.get("trading_period") or "",
                    })
            finally:
                conn.close()
        except Exception as e:
            _log_err("proventos subscriptions", e)

        # Type counts (filter pills)
        counts: dict[str, int] = {}
        type_labels: dict[str, str] = {}
        for e in events:
            counts[e["type_key"]] = counts.get(e["type_key"], 0) + 1
            type_labels[e["type_key"]] = e["type"]
        # [v2.1.15.8] the SOURCE counts (the roadmap's "Source filter on
        # the company Histórico" — mistral's v2.1.7 review, ~95% reuse):
        # the events already carry their source (b3 ∪ the DDM agenda
        # merge); the client pill row (Todas · B3 · Agenda) exposes what
        # each source alone knows — the IPE cross-check workflow one
        # click shorter.
        source_counts: dict[str, int] = {}
        for e in events:
            src = e.get("source") or "b3"
            source_counts[src] = source_counts.get(src, 0) + 1

        years = sorted({e["year"] for e in events if e["year"]}, reverse=True)
        total_paid = sum(e["rate"] for e in events if e["rate"] is not None)

        return {
            "ticker": tk,
            "status": "ok",
            "has_price": has_price,
            "events": events,
            "actions": actions,
            "subscriptions": subs,
            "counts": counts,
            "type_labels": type_labels,
            "type_tooltips": _TYPE_TOOLTIPS,
            "source_counts": source_counts,
            # [v1.28.6 fix 1] the badge palette rides the payload — the
            # user's proventos.png pastels (solid bg + dark text), one
            # entry per type_key, straight from the color registry.
            "type_colors": _prov_palette(),
            "years": years,
            "total_paid": round(total_paid, 6),
            "first_date": events[0]["event_date"] if events else "",
            "last_date": events[-1]["event_date"] if events else "",
        }

    # ══════════════════════════════════════════════════════════════════════
    # Subtab 3: Anual
    # ══════════════════════════════════════════════════════════════════════

    def anual(self, ticker: str) -> dict[str, Any]:
        """Per-ex-year aggregation table + stacked chart + DVA declarado."""
        tk = ticker.upper()
        try:
            events = self._events(tk)
        except FileNotFoundError:
            return self._error(tk, None,
                "Sem dados de proventos — sincronize a fonte b3_dividends.")
        except Exception as e:
            return self._error(tk, e, "Falha ao consultar proventos.")

        if not events:
            return self._error(tk, None, "Nenhum provento encontrado para este ticker.")

        today = date.today().isoformat()
        years = sorted({e["year"] for e in events if e["year"]})

        # [v2.1.14] SPLIT-ADJUSTED RATES: the per-year reads (the table
        # cells, the Δ% and the stacked composition below) re-base every
        # historical rate onto the CURRENT share count — a pre-split
        # R$ 2,00/share paid on half of today's shares reads R$ 1,00 on
        # the one comparable basis (the table note says so). The RAW
        # rates stay where the contemporaneous read is the point: the
        # histórico list (what was actually paid per share at the time)
        # and the R$ VALUE twin (raw rate × the CONtemporaneous share
        # count = the actual R$ paid). The factor chain caches per
        # ticker in-module — the per-year loop below never re-queries.
        adj_events = [
            {**e, "rate": _split_adjusted_rate(
                tk, e.get("ex_date") or e.get("event_date"), e["rate"])}
            for e in events]

        # Price context for year-end yields (graceful)
        try:
            dates, closes = self._price_map(tk, f"{years[0]}-01-01", today)
        except Exception as e:
            _log_err("proventos.anual price map", e)
            dates, closes = [], []

        # ── table: per-year aggregation ──
        # [v2.0.14] OLDEST-FIRST (the user's ask: "table i ordered from
        # newest to older, i want older to newer"): the DVA table
        # below was already ASC (the chart's own need), and both year
        # tables now read the same direction — the timeline reads
        # top-down with the Δ% column (each year vs its own previous
        # calendar year, computed order-independently).
        # [v1.28.6 fix 1] Per-type + Total cells ride the DPA range palette
        # (the {text, dpa} cell contract — the client paints the chip).
        # [v1.28.10] Yield no ano wears the DIVIDEND-YIELD ladder chip
        # ("apply color scheme to dividend yield for Yield no ano column")
        # — the {text, chip} cell contract, the same scheme the KPI card
        # and the two_column row wear.
        def _dpa_cell(value: float | None) -> dict | str:
            if value is None:
                return "—"
            return {"text": _fmt_rate(value), "dpa": _dpa_color(value)}

        def _yield_cell(value: float | None) -> dict | str:
            if value is None:
                return "—"
            return {"text": _fmt(value, "pct"),
                    "chip": _divyield_chip(value)}

        columns = ["Ano", "Eventos", "Dividendos", "JCP", "Rendimento",
                   "Total (R$/ação)", "Δ% ano anterior", "Yield no ano"]
        rows: list[list] = []
        # [v2.0.8] The YoY delta now compares each year with its OWN
        # previous calendar year — the external review's P1 finding: the
        # old loop walked the years newest-first carrying prev_total
        # forward, so 2025 compared against 2026 (the NEWER year) and
        # read −33% where the honest YoY was +100%. A missing previous
        # calendar year shows "—" (no comparison against a non-adjacent
        # year).
        totals_by_year: dict[int, float] = {}
        events_by_year: dict[int, int] = {}
        for y in years:
            t = self._type_totals(adj_events, y)
            totals_by_year[y] = sum(t.values())
            events_by_year[y] = sum(1 for e in events if e["year"] == y)
        # [v2.1.14] THE COVERAGE FLAG's data — the first recorded year
        # whose first event lands after January is a partial-coverage
        # year (the source's window starts there, not the payer's
        # calendar): the row below reads "2023 (parcial — dados a
        # partir de mar/2023)". Mid-history years with a late first
        # event are just cadence and never flag.
        first_event_month: dict[int, int] = {}
        for e in events:
            if not e["year"]:
                continue
            _m = (e.get("event_date") or "")[5:7]
            if _m.isdigit() and 1 <= int(_m) <= 12:
                _y = e["year"]
                if _y not in first_event_month or int(_m) < first_event_month[_y]:
                    first_event_month[_y] = int(_m)
        first_year = years[0] if years else None
        for y in years:          # [v2.0.14] ASC — oldest → newest
            totals = self._type_totals(adj_events, y)
            total = totals_by_year.get(y, 0.0)
            n_events = events_by_year.get(y, 0)
            prev = totals_by_year.get(y - 1)
            # [v2.1.12] mistral 1 + deepseek 4 — the CURRENT calendar
            # year is a RUNNING total: its Δ% vs the previous year's
            # FINAL number fabricated a YoY crash for ~11 months every
            # year ("2026 · R$ 1,02 · Δ% −58%" in February is 2 months
            # of data against 12). The row now flags "(parcial)" and
            # the Δ% reads "—".
            partial = (y == date.today().year)
            delta = None if partial else (
                ((total - prev) / prev) if prev else None)
            # [v2.1.14] the yield reads the SPLIT-BOUNDED income chain
            # (_year_end_yield's own [v2.1.14] round: rest OUT, the
            # chain bounded at the year's 31/12).
            yld = (self._year_end_yield(events, dates, closes, y, ticker=tk)
                   if closes else None)
            if partial:
                label = f"{y} (parcial)"
            elif (y == first_year and first_event_month.get(y, 1) > 1):
                mes = self._MONTH_LABELS[first_event_month[y] - 1]
                label = f"{y} (parcial — dados a partir de {mes}/{y})"
            else:
                label = str(y)
            rows.append([
                label,
                n_events,
                _dpa_cell(totals.get("div")),
                _dpa_cell(totals.get("jcp")),
                _dpa_cell(totals.get("rend")),
                _dpa_cell(total),
                _fmt(delta, "pct") if delta is not None else "—",
                _yield_cell(yld),
            ])
        # [v2.0.20] NEWEST FIRST (the user's ask: "is sorted by asc 2025
        # then 2026, i want newest first") — the table rows read the
        # latest year on top; the YoY stays order-independent (each
        # year vs its own previous calendar year) and the charts below
        # keep their own chronological (ASC) axis.
        rows.reverse()
        sections: list[dict] = [{
            "type": "table",
            "title": "Proventos Recebidos por Ano (por data-ex)",
            "description": "Agregação anual por data-ex: eventos, "
                           "tipos e total por ação. Δ% vs ano anterior; "
                           "Yield no ano = total ÷ fechamento de 31/12 "
                           "(renda apenas — exclui Restituição de Capital).",
            "columns": columns,
            "rows": rows,
            "formats": {},
            # [v2.1.14] the split-adjustment disclosure the per-year reads
            # now carry (every year on the CURRENT share basis).
            "note": f"{len(years)} anos · {len(events)} eventos no "
                     "histórico · DPA ajustado por "
                     "desdobramentos/grupamentos.",
        }]

        # ── chart: stacked per year ──
        # [v2.1.14] the composition rides the SAME adjusted rates the
        # table cells wear (one basis across the whole surface).
        by_type = {k: [] for k in ("div", "jcp", "rend", "at_monetaria", "rest", "outros")}
        for y in years:
            totals = self._type_totals(adj_events, y)
            for k in by_type:
                by_type[k].append(round(totals.get(k, 0.0), 6))
        sections.append({
            "type": "chart",
            "title": "Composição Anual por Tipo (R$/ação)",
            "description": "Proventos por ação empilhados por tipo, "
                           "por ano — DPA ajustado por "
                           "desdobramentos/grupamentos.",
            "chart_data": {
                "type": "bar",
                "data": {
                    "labels": [str(y) for y in years],
                    "datasets": [
                        {"label": "Dividendo", "data": by_type["div"],
                         "backgroundColor": _C_DIVIDENDO, "borderWidth": 0},
                        {"label": "JCP", "data": by_type["jcp"],
                         "backgroundColor": _C_JCP, "borderWidth": 0},
                        {"label": "Rendimento", "data": by_type["rend"],
                         "backgroundColor": _C_RENDIMENTO, "borderWidth": 0},
                        {"label": "Atual. Monetária", "data": by_type["at_monetaria"],
                         "backgroundColor": _C_ATM, "borderWidth": 0},
                        {"label": "Restituição", "data": by_type["rest"],
                         "backgroundColor": _C_REST, "borderWidth": 0},
                        {"label": "Outros", "data": by_type["outros"],
                         "backgroundColor": _C_OUTROS, "borderWidth": 0},
                    ],
                },
                "options": {"scales": {
                    "x": {"stacked": True},
                    "y": {"stacked": True, "beginAtZero": True},
                }},
            },
        })

        # ── chart: year-end yield (needs price) ──
        # [v2.1.14] the yield's numerator is the year-bounded income
        # chain (_year_end_yield: rest OUT, splits bounded at 31/12 — see
        # its docstring); the note discloses both.
        y_labels: list[str] = []
        y_vals: list[float] = []
        for y in years:
            yld = self._year_end_yield(events, dates, closes, y, ticker=tk)
            if yld is not None:
                y_labels.append(str(y))
                y_vals.append(round(yld * 100, 4))
        if len(y_labels) >= 2:
            sections.append({
                "type": "chart",
                "title": "Yield de cada ano (%)",
                "description": "Total do ano ÷ fechamento de 31/12 — renda "
                               "apenas (exclui Restituição de Capital); DPA "
                               "ajustado por desdobramentos/grupamentos "
                               "até o 31/12 do próprio ano.",
                "chart_data": {
                    "type": "line",
                    "data": {
                        "labels": y_labels,
                        "datasets": [{
                            "label": "Yield anual (%)",
                            "data": y_vals,
                            "borderColor": _C_YIELD,
                            "backgroundColor": "rgba(22, 163, 74, 0.12)",
                            "fill": True, "tension": 0.25,
                        }],
                    },
                    "options": {"scales": {"y": {"beginAtZero": True}}},
                },
            })

        # ── DVA declarado (DFP) — the multi-year history ──
        # [v1.6 fix1] B3 events cover only the API window (~2 anos); the
        # DVA (Demonstração de Valor Adicionado, DFP 7.08.04.*) covers
        # every synced exercise — bumped to 15 periods and now ALSO
        # rendered as a stacked chart (Dividendos + JCP por exercício),
        # so the Anual subtab shows the long history the user asked for.
        try:
            from skills.cvm.dividends.modes.annual import annual as _annual_mode
            dva = _annual_mode(company=tk, periods=15)
        except Exception as e:
            _log_err("proventos DVA annual", e)
            dva = {}
        if dva.get("status") == "ok":
            # [v2.0.16] NEWEST-FIRST TABLE — the user's third report on
            # this table, this time with the exact state named and
            # tested "with many companies": "at the top we have 2011, at
            # the end still 2025" — still not the read they want. The
            # 15-exercise history reads BANK-STATEMENT style: the most
            # recent exercise at the TOP (what a daily reader looks
            # for), the oldest at the end. The CHART keeps the
            # time-series direction (oldest → newest, left → right) —
            # a chart's x-axis is time; a table's top row is "what am I
            # looking for". (The v2.0.15 round had read the 2.0.14/15
            # "older to newer" words as table direction and delivered
            # oldest-at-top — the wrong parse of the intent; this round
            # honors the tested, unambiguous state.)
            # The order stays EXPLICIT (no upstream promise — the v2.0.15
            # lesson): sorted by data_fim_exerc right here, descending
            # for the table, ascending for the chart.
            dva_periods = sorted(
                dva.get("periods", []),
                key=lambda p: (p.get("data_fim_exerc") or ""),
                reverse=True,
            )
            dva_chart = list(reversed(dva_periods))
            dva_labels = [(p.get("data_fim_exerc") or "")[:4] for p in dva_chart]
            dva_div: list[float] = []
            dva_jcp: list[float] = []
            for p in dva_chart:
                acc = p.get("accounts") or {}
                dva_div.append((acc.get("7.08.04.02") or {}).get("valor_brl") or 0.0)
                dva_jcp.append((acc.get("7.08.04.01") or {}).get("valor_brl") or 0.0)
            if len(dva_labels) >= 2 and any(v > 0 for v in dva_div + dva_jcp):
                # Dynamic unit: R$ bi for blue chips, R$ mi for the rest.
                peak = max(dva_div + dva_jcp)
                if peak >= 1e9:
                    div_, unit, decimals = 1e9, "R$ bilhões", 3
                else:
                    div_, unit, decimals = 1e6, "R$ milhões", 1
                sections.append({
                    "type": "chart",
                    "title": f"Proventos Declarados na DVA por Exercício ({unit})",
                    "description": "Valores contábeis declarados por "
                                   "exercício (DVA — Dividendos + JCP, "
                                   "empilhados): o TOTAL declarado, não o "
                                   "valor por ação.",
                    "chart_data": {
                        "type": "bar",
                        "data": {
                            "labels": dva_labels,
                            "datasets": [
                                {"label": "Dividendos",
                                 "data": [round(v / div_, decimals) for v in dva_div],
                                 "backgroundColor": _C_DIVIDENDO, "borderWidth": 0},
                                {"label": "JCP",
                                 "data": [round(v / div_, decimals) for v in dva_jcp],
                                 "backgroundColor": _C_JCP, "borderWidth": 0},
                            ],
                        },
                        "options": {"scales": {
                            "x": {"stacked": True},
                            "y": {"stacked": True, "beginAtZero": True,
                                  "title": {"text": unit}},
                        }},
                    },
                })
            dva_rows = []
            for p in dva_periods:
                acc = p.get("accounts") or {}
                dva_rows.append([
                    (p.get("data_fim_exerc") or "")[:4],
                    _fmt((acc.get("7.08.04.02") or {}).get("valor_brl"), "brl"),
                    _fmt((acc.get("7.08.04.01") or {}).get("valor_brl"), "brl"),
                    _fmt((acc.get("7.08.04") or {}).get("valor_brl"), "brl"),
                ])
            if dva_rows:
                sections.append({
                    "type": "table",
                    "title": "Proventos Declarados na DVA (DFP 7.08.04.*)",
                    "description": "Valores declarados por exercício "
                                   "(R$ total, não por ação).",
                    "columns": ["Exercício", "Dividendos", "JCP", "Total"],
                    "rows": dva_rows,
                    "formats": {},
                    "note": "Fonte: DFP/DVA — conta 7.08.04 e subcontas.",
                })

        return {"ticker": tk, "status": "ok", "sections": sections}

    # ── [v2.0.20] MENSAL — the per-month counterpart of anual() ──────────────

    _MONTH_LABELS = ["jan", "fev", "mar", "abr", "mai", "jun",
                      "jul", "ago", "set", "out", "nov", "dez"]

    def mensal(self, ticker: str) -> dict[str, Any]:
        """The per-MONTH aggregation — every year's 12-month breakdown in
        ONE payload.

        [v2.0.20] The user's ask ("create a subtab like anual but for
        months, with period selector of years — when you change that
        year, all the data adapts, default is current year"): the
        service ships the monthly rows for EVERY year + the per-year
        summary, so the client's year selector switches instantly (no
        refetch, no flicker); ``year`` names the DEFAULT (the current
        calendar year when it has events, else the newest year).

        Same event universe and type buckets as anual(); the delta
        reads the SAME year's previous month (January has none);
        "Yield no mês" = the month's total ÷ the last close of the
        month (graceful "—" without a price).

        [v2.1.14] SPLIT-ADJUSTED RATES: the per-month per-share reads
        (the cells, the Δ%, the best month, the year summary and the
        share-series chart) re-base every rate onto the CURRENT share
        count — the same basis the anual table wears, so the two
        surfaces never disagree. The month YIELD stays the
        CONTEMPORANEOUS ratio (raw total ÷ the month's own close): a
        yield is a rate-of-return, basis-invariant — adjusting the
        numerator without the price would compare two different bases
        (and raw÷raw ≡ adjusted÷adjusted-price anyway). The R$ VALUE
        twin keeps the RAW rate × the CONtemporaneous share count —
        the actual reais paid, not the re-based estimate.
        """
        tk = ticker.upper()
        try:
            events = self._events(tk)
        except FileNotFoundError:
            return self._error(tk, None,
                "Sem dados de proventos — sincronize a fonte b3_dividends.")
        except Exception as e:
            return self._error(tk, e, "Falha ao consultar proventos.")

        if not events:
            return self._error(tk, None, "Nenhum provento encontrado para este ticker.")

        today = date.today().isoformat()
        years = sorted({e["year"] for e in events if e["year"]})
        try:
            dates, closes = self._price_map(tk, f"{years[0]}-01-01", today)
        except Exception as e:
            _log_err("proventos.mensal price map", e)
            dates, closes = [], []

        def _last_close_le(iso: str) -> float | None:
            if not dates:
                return None
            i = 0
            for j, d in enumerate(dates):
                if d <= iso:
                    i = j + 1
                else:
                    break
            return closes[i - 1] if i > 0 else None

        def _dpa_cell(value: float | None):
            if value is None:
                return "—"
            return {"text": _fmt_rate(value), "dpa": _dpa_color(value)}

        def _yield_cell(value: float | None):
            if value is None:
                return "—"
            return {"text": _fmt(value, "pct"), "chip": _divyield_chip(value)}

        months_out: dict[str, list[dict[str, Any]]] = {}
        year_summary: dict[str, dict[str, Any]] = {}
        for y in years:
            rows: list[dict[str, Any]] = []
            best = None
            for m in range(1, 13):
                evs = [e for e in events
                       if e["year"] == y and (e.get("event_date") or "")[5:7]
                       == f"{m:02d}" and e.get("rate") is not None]
                if not evs:
                    continue
                # [v2.1.14] the per-month cells ride the split chain
                # (the today basis — same as anual()); the yield below
                # re-reads the RAW totals (the contemporaneous ratio —
                # see the docstring).
                totals = {"div": 0.0, "jcp": 0.0, "rend": 0.0,
                          "at_monetaria": 0.0, "rest": 0.0, "outros": 0.0}
                raw_total = 0.0
                for e in evs:
                    key = e.get("type_key") or "outros"
                    if key not in totals:
                        key = "outros"
                    totals[key] += _split_adjusted_rate(
                        tk, e.get("ex_date") or e.get("event_date"),
                        e["rate"]) or 0.0
                    # [v2.1.15] mistral F5 — restituição is OUT of the
                    # yield's numerator (a yield on returned capital is
                    # not a yield — the _year_end_yield's own basis; the
                    # same tab's year-end yield excluded it and a month
                    # with a restituição read inflated against its own
                    # year).
                    if key != "rest":
                        raw_total += float(e["rate"] or 0.0)
                total = sum(totals.values())
                # Δ% vs the SAME year's previous month (with events).
                prev = None
                for pm in range(m - 1, 0, -1):
                    if any(e["year"] == y
                           and (e.get("event_date") or "")[5:7] == f"{pm:02d}"
                           and e.get("rate") is not None for e in events):
                        prev = pm
                        break
                if prev is not None:
                    prev_total = math.fsum(
                        _split_adjusted_rate(
                            tk, e.get("ex_date") or e.get("event_date"),
                            e["rate"]) or 0.0
                        for e in events
                        if e["year"] == y
                        and (e.get("event_date") or "")[5:7] == f"{prev:02d}"
                        and e.get("rate") is not None)
                    delta = ((total - prev_total) / prev_total
                             if prev_total else None)
                else:
                    delta = None
                # Yield no mês: the month's RAW total ÷ the last close
                # of the month (the reading "what the month paid over
                # the price at its end" — both contemporaneous, the
                # [v2.1.14] basis-invariant ratio).
                last_day = date(y, m, 1)
                if m == 12:
                    nxt = date(y + 1, 1, 1)
                else:
                    nxt = date(y, m + 1, 1)
                me_iso = (nxt - timedelta(days=1)).isoformat()
                px = _last_close_le(me_iso) if me_iso <= today else None
                yld = (raw_total / px) if (px and px > 0) else None
                rows.append({
                    "m": m,
                    "label": self._MONTH_LABELS[m - 1],
                    "events": len(evs),
                    "div": _dpa_cell(totals["div"]),
                    "jcp": _dpa_cell(totals["jcp"]),
                    "rend": _dpa_cell(totals["rend"]),
                    "total": _dpa_cell(total),
                    "delta_br": (_fmt(delta, "pct")
                                 if delta is not None else "—"),
                    "yield": _yield_cell(yld),
                    # [v2.1.0] The RAW numbers for the charts (the client
                    # used to re-parse the PT-BR chip strings — and the
                    # 12-month axis needs the zero months the rows don't
                    # carry): div/jcp/rend/total in R$/ação, yield as the
                    # raw fraction (0.0053 = 0,53%).
                    "div_raw": round(totals["div"], 6),
                    "jcp_raw": round(totals["jcp"], 6),
                    "rend_raw": round(totals["rend"], 6),
                    "total_raw": round(total, 6),
                    "yield_raw": (round(yld, 6) if yld is not None else None),
                })
                if best is None or total > best[1]:
                    best = (self._MONTH_LABELS[m - 1], total)
            months_out[str(y)] = rows
            n_ev = sum(1 for e in events if e["year"] == y)
            # [v2.1.14] the year summary rides the SAME adjusted basis
            # the anual table wears (the two surfaces must never
            # disagree on a year total); the yield stays the
            # year-bounded income chain.
            y_total = math.fsum(
                _split_adjusted_rate(
                    tk, e.get("ex_date") or e.get("event_date"),
                    e["rate"]) or 0.0
                for e in events
                if e["year"] == y and e.get("rate") is not None)
            y_yld = (self._year_end_yield(events, dates, closes, y, ticker=tk)
                     if closes else None)
            year_summary[str(y)] = {
                "year": str(y),
                "events": n_ev,
                "total_br": _fmt(y_total, "brl"),
                "best_month": ({"label": best[0],
                                "br": _fmt_rate(best[1])}
                               if best else None),
                "yield": _yield_cell(y_yld),
            }

        default_year = (str(date.today().year)
                        if str(date.today().year) in months_out
                        else str(years[-1]) if years else "")
        # ── [v2.1.1→v2.1.4] THE PER-YEAR MONTHLY COMPOSITION — the
        # third chart's own data. [v2.1.1] the user's original ask: the
        # Anual's "Composição por Tipo" with monthly data. [v2.1.2] the
        # $ VALUE twin (rate × total de ações na data-ex — the DVA
        # chart's own presentation). [v2.1.4] THE USER'S REWORK ("the
        # Histórico chart - display just per year and dont skip months
        # if empty"): the chart now follows the YEAR SELECTOR like its
        # two siblings and rides ALL 12 months of the selected year
        # (zero for the empty ones — no skipped months); the payload
        # ships every year's own 12-month block, so the selector
        # switches instantly (no refetch). The value twin keeps its
        # honest gaps: a month whose events could not ALL be valued
        # reads None ([v2.1.3 · openai 6] — a partial sum never wears
        # the month's total).
        hist_share: dict[str, dict[int, dict[str, float]]] = {}
        hist_value: dict[str, dict[int, dict[str, float | None]]] = {}
        hist_val_any = False
        for y in years:
            for m in range(1, 13):
                evs = [e for e in events
                       if e["year"] == y and e["rate"] is not None
                       and (e.get("event_date") or "")[5:7] == f"{m:02d}"]
                # [v2.1.14] the share series rides the split chain (the
                # today basis — the per-month cells' own basis); the
                # VALUE twin below keeps the RAW rate × the
                # CONtemporaneous count (the actual R$ paid).
                dv = math.fsum(
                    _split_adjusted_rate(
                        tk, e.get("ex_date") or e.get("event_date"),
                        e["rate"]) or 0.0
                    for e in evs if (e.get("type_key") or "") == "div")
                jc = math.fsum(
                    _split_adjusted_rate(
                        tk, e.get("ex_date") or e.get("event_date"),
                        e["rate"]) or 0.0
                    for e in evs if (e.get("type_key") or "") == "jcp")
                rd = math.fsum(
                    _split_adjusted_rate(
                        tk, e.get("ex_date") or e.get("event_date"),
                        e["rate"]) or 0.0
                    for e in evs if (e.get("type_key") or "") == "rend")
                hist_share.setdefault(str(y), {})[m] = {
                    "div": round(dv, 6), "jcp": round(jc, 6),
                    "rend": round(rd, 6)}
                vdv = vjc = vrd = 0.0
                val_seen = False
                val_missing = False
                for e in evs:
                    if not ((e.get("type_key") or "") in
                            ("div", "jcp", "rend")):
                        continue
                    val = self._event_value(tk, e)
                    if val is None:
                        val_missing = True
                        continue
                    val_seen = True
                    tk_key = e.get("type_key") or ""
                    if tk_key == "div":
                        vdv += val
                    elif tk_key == "jcp":
                        vjc += val
                    elif tk_key == "rend":
                        vrd += val
                # the month's VALUE twin: a month with NO events is a
                # ZERO (nothing was paid), never a gap; a month whose
                # events could not ALL be valued is the None gap
                # ([v2.1.3 · openai 6] — a partial sum never wears the
                # month's total).
                if not evs:
                    hist_value.setdefault(str(y), {})[m] = {
                        "div": 0.0, "jcp": 0.0, "rend": 0.0}
                elif val_seen and not val_missing:
                    hist_val_any = True
                    hist_value.setdefault(str(y), {})[m] = {
                        "div": round(vdv, 2), "jcp": round(vjc, 2),
                        "rend": round(vrd, 2)}
                else:
                    hist_value.setdefault(str(y), {})[m] = None
        # the R$ twin's dynamic unit — ONE unit for every year (the
        # year selector must never re-scale the axis under the reader).
        hist_unit = ""
        hist_divisor = 1.0
        if hist_val_any:
            peak = 0.0
            for ym in hist_value.values():
                for v in ym.values():
                    if v:
                        peak = max(peak, v["div"] + v["jcp"] + v["rend"])
            hist_divisor, hist_unit, hist_dec = self._value_unit(peak)
            for ym in hist_value.values():
                for m, v in ym.items():
                    ym[m] = None if v is None else {
                        k: round(x / hist_divisor, hist_dec)
                        for k, x in v.items()}
        # the per-year chart blocks — all 12 months, zero floor (the
        # empty months are 0, not skipped); value months with no share
        # count read None (a gap bar, never a zero).
        hist_years: dict[str, dict[str, Any]] = {}
        for y in years:
            ys = str(y)
            share = hist_share.get(ys) or {}
            value = hist_value.get(ys) or {}
            hist_years[ys] = {
                "labels": list(self._MONTH_LABELS),
                "share": {k: [round((share.get(m) or {}).get(k, 0.0), 6)
                               for m in range(1, 13)]
                          for k in ("div", "jcp", "rend")},
                "value": ({k: [((value.get(m) or {}).get(k)
                                if value.get(m) is not None else None)
                               for m in range(1, 13)]
                           for k in ("div", "jcp", "rend")}
                          if hist_val_any else None),
            }
        return {
            "ticker": tk,
            "status": "ok",
            "years": [str(y) for y in reversed(years)],
            "year": default_year,
            "months": months_out,
            "year_summary": year_summary,
            "palette": {"div": _C_DIVIDENDO, "jcp": _C_JCP,
                        "rend": _C_RENDIMENTO, "outros": _C_OUTROS},
            # [v2.1.1] the history composition — the stacked-by-type
            # monthly cut of the WHOLE recorded history (chart 3's data).
            # [v2.1.2] the value twin — the same months in R$
            # (estimativa rate × ações; None = gap), already divided
            # into `value_unit`; `value` present only when any month
            # has a share count (the client renders the R$/ação series
            # as the fallback).
            # [v2.1.4] the per-year history blocks — the third chart
            # follows the year selector with ALL 12 months (zero floor,
            # no skipped months); `value` = the R$ twin (None months =
            # no share count, honest gaps), `share` = the R$/ação
            # fallback; ONE `unit` across every year (the selector
            # never re-scales).
            "history": {"years": hist_years,
                        "has_value": hist_val_any,
                        "unit": hist_unit},
        }
