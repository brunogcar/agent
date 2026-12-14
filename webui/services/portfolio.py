"""webui/services/portfolio.py — Carteira (portfolio) data service.

[v1.21] The user's own money: multiple USUÁRIOS → multiple CONTAS
(brokerage accounts) → TRANSAÇÕES (buys/sells), consolidated into
positions with the Brazilian PREÇO MÉDIO method, plus a WATCHLIST the
Painel summarizes.

[v1.21 fix 1] The management rework:
  - SHORTS: a sell may exceed the position — qty goes NEGATIVE (the
    engine no longer clamps, the CRUD no longer rejects; the rows flag
    ``short`` and the tx that first crossed zero flags ``short`` too).
  - PRICE 0: buys at R$ 0,00 are valid (bonificações) — rows flag
    ``zero``; only NEGATIVE prices are rejected.
  - ``directory()``: the users → accounts tree with live KPIs (the
    Carteira landing/user pages; per-USER sums only — never across
    users).
  - ``overview()``: the Painel widget groups watched accounts BY USER
    with per-user subtotals (no cross-user “Geral”) — and the Lucro %
    double-×100 bug is gone (``_signed_pct`` takes the RATIO).
  - ``_tx_rows()``: chronological ASC (oldest → newest) by default.

[v1.22] HARDENING (the adversarial-review wave — money math + store):
  - SHORTS count in the totals: ``positions()`` used to drop negative
    market values from Patrimônio while keeping their negative cost —
    the KPIs lied about the whole book (``directory``/``overview``
    didn't). The ``-1.0`` "no quote" sentinel died with it (it
    collided with any real negative value).
  - the store NEVER answers a corrupt file with an empty store (the
    next save would silently destroy the portfolio): the damaged file
    is quarantined (``.corrupt-<ts>`` copies, capped at 7), the last
    good in-memory store keeps serving reads, the ``.bak`` of the
    previous good save is a boot fallback, and writes are refused
    with a PT-BR error until the file on disk parses again.
  - NaN/Infinity are rejected at the ``_num()`` boundary (they passed
    every range comparison — ``nan <= 0`` is False — got persisted as
    bare ``NaN`` tokens and poisoned every position of the account).
  - same-second transactions replay in INSERTION order (monotonic
    ``seq``; the uuid tiebreak made PM/realized nondeterministic).
  - a buy that covers a short and flips long SPLITS its fees between
    the realized cover and the new long's PM (the "buy fees enter
    the PM" rule applied to the flip — sell fees stay in realized,
    the short-open convention).
  - sells at R$ 0,00 are rejected (bonificação is a BUY at 0).
  - a never-traded ticker no longer defeats the 30s quote cache.
  - consolidated scopes with a long AND a short leg of the same ticker
    show PM/Lucro % as "—" (the blended number existed in no broker).
  - ``update_tx`` refuses moving a transaction to ANOTHER USER's
    account; edits/deletes that leave shorts open return warnings.

Model (one JSON file, the settings.py storage pattern — atomic_write +
mtime refresh + in-memory cache under a lock):

    users    [{id, name, created_at}]
    accounts [{id, user_id, name, broker, watch, created_at}]
    txs      [{id, account_id, ticker, type: buy|sell, quantity, price,
               fees, date, note, created_at, seq}]
               (seq: [v1.22] monotonic insertion order — the
               same-second replay tiebreak; never the uuid)
    watchlist [{ticker, added_at}]
    tickers  {TICKER: {name, sector, updated_at}}   # cached metadata

Position engine (per account, chronological replay):
    buy  → pm = (qty·pm + q·price + fees) / (qty + q)   [fees enter the PM]
    sell → realized += q·(price − pm) − fees; qty −= q   [PM unchanged;
           qty may go NEGative — short a descoberto]
    Consolidated scopes merge per-account positions by
    pm_merged = Σ(qty·pm) / Σqty (weighted — no forked numerics: ONE
    engine, the scope only chooses which accounts feed it).

Quotes ("Valor Hoje") come from the cotahist quotes_for() query (the
[v1.21] per-symbol variant of the landing page's market_snapshot),
memoized 30s. Names/sectors are cached per ticker: fetched
ONCE from build_company_header (FCA/CAD — "Material Rodoviário"-style
CVM sectors) in a background thread when a ticker first appears, with a
manual refresh endpoint; cotahist's corp_name is the live fallback.

Every number is a PRE-FORMATTED PT-BR string (the v1.7+ house rule —
the client only colorizes by the leading sign). Scope degradation: no
quotes → the price/value/lucro cells degrade to "—" with one note
naming the cotahist source; no users/accounts → the payload says so
(the client renders the setup guide).

CRUD is validated ALL-OR-NOTHING (settings.py pattern: every field
checked before anything is written; PT-BR error per field). Sells are
free to short (negative position — flagged, never rejected); only
negative prices/quantities, zero-price SELLS and future dates are
refused.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import math
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

from webui.ports import atomic_write
from webui.adapters.contract import kpi
# [v1.28.3] The SHARED price-pill payload builder — the price
# color scheme everywhere (contract.price_pill, one palette, no forked
# colors): the observados' Preço and the positions' Valor Hoje ship it;
# Máx/Mín 52s and PM stay plain ("just apply to main price").
from webui.adapters.contract import price_pill as _pill
# [v1.22] ONE ticker definition for every layer (webui/validators.py) —
# the old letters-only stem rejected B3's own ticker (B3SA3) and BDRs.
from webui.validators import TICKER_RE as _TICKER_RE

# ── formatting helpers (the ONE home owns the PT-BR numerics — no forks) ────
from webui.services._fmt import brl2 as _brl2, fmt_date as _fmt_date

from webui.ports import fmt_num

# ── the skill's data layer (single source of truth — same DB the Painel
# cards read; no SQL duplication in the WebUI). [v1.21] quotes_for(): the
# per-symbol variant of market_snapshot() — illiquid papers silent for
# 10+ sessions still get their LAST TRADED price (portfolio valuation
# needs the honest "Valor Hoje", not the landing-page actives window).
# [v1.28.3] range_52w(): the trailing-52-week high/low — the Painel's
# Tickers Observados "Máx/Mín 52 sem" columns.
from data_sources.b3.cotahist.query_engine import (  # noqa: E401
    quotes_for as _quotes_for,
    range_52w as _range_52w,
    series_52w as _series_52w,
)
# [v2.1.15] THE LIVE OVERLAY's own chain (the user's ask: real-time
# quotes on the carteira) — Yahoo .SA first, the TradingView BMFBOVESPA
# scanner as fallback; a blocked network leaves the synced cotahist
# close answering (never "—"). Module-level so the test suite stubs it
# the same way it stubs _quotes_for.
from data_sources.quotes.live import b3_quotes as _live_b3

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# [v2.1.1] the IR month key (YYYY-MM) — the DARF paid registry's own shape.
_ISO_YM_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _valid_calendar_date(iso: Any) -> bool:
    """[v2.0.11] An ISO-shaped date that is also a REAL calendar date
    (``2026-02-31`` matches the regex but is not a day) — the recurrence
    store boundary's rule-level check."""
    try:
        date.fromisoformat(str(iso))
        return True
    except (TypeError, ValueError):
        return False


_QUOTE_TTL = 30.0            # seconds the filtered quote map stays memoized
_COTAHIST_ERR = ("Cotações do pregão indisponíveis — sincronize a fonte "
                 "cotahist (B3 — COTAHIST) na página Sincronização para "
                 "ver Valor Hoje e Lucro.")

# [v2.0.18] The ⭐ Tickers Observados COLUMN catalog — which columns the
# Painel's watchlist table can show, in canonical order (the row payload
# keys). home.watch_columns (the ⚙️ Gerenciar Painel box's ⭐ section)
# selects the subset AND the order; unknown keys drop at read.
_WATCH_COLUMNS: tuple[tuple[str, str], ...] = (
    ("ticker", "Ticker"),
    ("name", "Nome"),
    ("sector", "Setor"),
    ("price", "Preço"),
    ("prev_close", "Fech. Anterior"),
    ("open", "Abertura"),
    ("low_day", "Mín (dia)"),
    ("high_day", "Máx (dia)"),
    ("variation", "Var. (dia)"),
    ("low_52", "Mín (52)"),
    ("high_52", "Máx (52)"),
    ("var_52", "Var. (52)"),
    # [v2.1.10] THE TARGET COLUMN (roadmap — mistral, ~85% reuse): the
    # user's own price target per watched ticker (settings key
    # portfolio.watch_targets), editable in the cell; 🎯 when the quote
    # reaches it.
    ("target", "Alvo"),
    # [v2.0.19] The FUNDAMENTALS block (the user's ask): P/L, LPA,
    # P/VP, VPA, ROE, ROA, ROIC, Margem Líquida, Margem EBITDA,
    # Dividend Yield, DPA, Liquidez Corrente, Liquidez Imediata and
    # DL/EBITDA — the valuation ratios' own keys (TTM), rendered from
    # the lazy /watch_fundamentals map (a "…" cell until it lands —
    # the ratios walk is heavier than the quote read and must not
    # hold the Painel's first paint).
    ("pl", "P/L"),
    ("lpa", "LPA"),
    ("p_vp", "P/VP"),
    ("vpa", "VPA"),
    ("roe", "ROE"),
    ("roa", "ROA"),
    ("roic", "ROIC"),
    ("m_liq", "Marg. Líq."),
    ("m_ebitda", "Marg. EBITDA"),
    ("dy", "Div. Yield"),
    ("dpa", "DPA"),
    ("liq_corr", "Liq. Corrente"),
    ("liq_imed", "Liq. Imediata"),
    ("dl_ebitda", "DL/EBITDA"),
)
_WATCH_TITLES: dict[str, str] = dict(_WATCH_COLUMNS)

# [v2.0.19] The ⭐ fundamentals memo (watch_fundamentals) — keyed by
# the watchlist tuple (an add/remove changes the key), 15-min TTL.
# [v2.2.0.9] G17 — the resolved data root PREFIXES the key (see
# _data_root_key): the ratios walk reads the root's own statement
# DBs, so a root switch is a miss, never the previous root's map.
_FUND_MEMO: dict[tuple, tuple[float, dict]] = {}
_FUND_TTL = 900.0
# [v2.1.13.1] THE FINANCEIRO-TTM FALLBACK'S OWN MEMO — the user's
# report ("RAPT4, we always recalculate … the other tickers in that
# list dont need to be recalculated all the time"): the ⭐ map's
# fallback runs the WHOLE TTM engine walk (quarterly fetch + compute)
# for every ticker the ratios walk blanks, on every watch_fundamentals
# miss (fresh process / 15-min memo expiry) — RAPT4's "Fetching
# quarterly data" lines every single boot. A statement read changes
# QUARTERLY; a per-ticker 24h memo is generous by an order of
# magnitude, and a failed compute still caches as {} so a broken
# ticker can't re-fire the walk every load either.
# [v2.2.0.9] G17 — (root, ticker) keys, same contract as _FUND_MEMO.
_FIN_TTM_MEMO: dict[tuple, tuple[float, dict]] = {}
_FIN_TTM_TTL = 86400.0


def _watch_columns_setting() -> list[str]:
    """[v2.0.18] home.watch_columns — WHICH ⭐ columns show and in what
    ORDER (the enabled subset of the catalog, unknown keys dropped; the
    ⚙️ Gerenciar Painel box's ⭐ section owns the list)."""
    from webui.services.settings import settings_service
    raw = settings_service().get("home.watch_columns") or []
    cols = [c for c in raw if c in _WATCH_TITLES]
    # A fully-empty/invalid list falls back to the catalog's own order —
    # the table always renders at least its identity column.
    return cols or [c for c, _ in _WATCH_COLUMNS]


# ── storage path (the ONE catalog chain — v1.28.14) ──────────────────────────
def _portfolio_path() -> Path:
    """memory_db/webui_portfolio.json — via ``data_sources/_base.catalog``
    ([v1.28.14] the ONE chain, same as _settings_path: WEBUI_DATA_ROOT
    beats the agent config's MEMORY_ROOT, cwd fallback warns. The old
    local copy ignored WEBUI_DATA_ROOT — the wave-2 external review
    proved the §9 handoff would move the SQLite DBs and leave the
    PORTFOLIO behind: the standalone would boot with an empty carteira
    and default settings, silently — the worst fork of them all)."""
    from data_sources._base.catalog import data_file
    return data_file("webui_portfolio.json")


def _data_root_key() -> str:
    """[v2.2.0.9] G17 — THE ROOT IN THE MEMO KEYS (the root-isolation
    sweep; the same contract portfolio_provents.py's v2.2.0.8 module
    caches ride): the ⭐ fundamentals memo and the Financeiro-TTM
    fallback memo below are MODULE-level and were keyed by
    watchlist/ticker alone, so after a data-root switch the previous
    root's ratios kept serving until their own TTLs expired (24h for
    the TTM rows). The resolved store path — the ONE catalog chain —
    prefixes every key: a different root is a miss, never a
    cross-root hit."""
    try:
        return str(_portfolio_path())
    except Exception:
        return ""


def _empty_store() -> dict[str, Any]:
    return {"users": [], "accounts": [], "txs": [],
            "watchlist": [], "tickers": {}, "notas": [],
            "alerts": [], "funds": [], "recurrences": [],
            "ir_darfs_paid": [],
            # [v2.1.4] The DARF FULL-LIFECYCLE registry — one entry per
            # payment event (amount null = "the estimate"): the actual
            # paid amount + date + reference + the receipt attachment
            # (the roadmap item's open half).
            "ir_darf_payments": [],
            # [v2.1.4] The dividend receipt reconciliation registry —
            # the Agenda events the user marked received/confirmed with
            # the ACTUAL credit date + amount (default: presumed paid).
            "prov_receipts": [],
            # [v2.1.5] The 🥧 Alocação's 🎯 Meta weights — the user's
            # target % per ticker (the rebalance planner's own input;
            # ticker → 0..100).
            "alloc_targets": {}}


class PortfolioStoreError(RuntimeError):
    """[v1.22] A mutation was attempted while the store is degraded
    (the file on disk is corrupt/unreadable and writes are refused)."""


_MAX_QUARANTINE = 7        # newest .corrupt-<ts> copies kept as evidence
_MAX_UNDO = 20              # [v1.22.3] undo-toast stack depth (in-memory)


def _parse_store(data: Any) -> dict[str, Any]:
    """Validated store shape — anything else is corruption.

    [v1.22] Pre-v1.22 loaded leniently: a wrong-typed key was silently
    DROPPED (``{"users": {...}}`` read as "no users") and the next
    save destroyed the data on disk. Wrong shapes now raise — the
    caller quarantines instead of ever answering with a partial store.

    [v1.22.3] TX RECONCILIATION at the boundary: every numeric field of
    every tx is checked FINITE and inside its magnitude cap (a hand
    edit that plants ``1e999`` — json.loads parses it to inf — used to
    sail into the replay). Numbers stored as strings that parse are
    NORMALIZED in place (the canonical store leaves this function);
    anything unparseable/out-of-range raises like any other corruption.
    """
    if not isinstance(data, dict):
        raise ValueError("store deve ser um objeto JSON")
    store = _empty_store()
    for key in ("users", "accounts", "txs", "watchlist"):
        val = data.get(key, [])
        if not isinstance(val, list) or any(not isinstance(x, dict) for x in val):
            raise ValueError(f"{key!r} deve ser uma lista de objetos")
        store[key] = val
    if "tickers" in data:
        if not isinstance(data["tickers"], dict):
            raise ValueError("'tickers' deve ser um objeto")
        store["tickers"] = data["tickers"]
    # [v1.22.2] Nota-import registry (dedup + undo). Optional like
    # 'tickers' — pre-v1.22.2 stores simply have no notas yet.
    if "notas" in data:
        if not isinstance(data["notas"], list) or any(
                not isinstance(x, dict) for x in data["notas"]):
            raise ValueError("'notas' deve ser uma lista de objetos")
        store["notas"] = data["notas"]
    # [v1.22.3] Price alerts (roadmap 6). Optional like 'notas'.
    if "alerts" in data:
        if not isinstance(data["alerts"], list) or any(
                not isinstance(x, dict) for x in data["alerts"]):
            raise ValueError("'alerts' deve ser uma lista de objetos")
        store["alerts"] = data["alerts"]
    # [v2.0.9] Fund movements (aportes/retiradas — the total-return
    # round). Optional like 'notas'/'alerts'; pre-v2.0.9 stores simply
    # have no cash movements yet.
    if "funds" in data:
        if not isinstance(data["funds"], list) or any(
                not isinstance(x, dict) for x in data["funds"]):
            raise ValueError("'funds' deve ser uma lista de objetos")
        store["funds"] = data["funds"]
    # [v2.0.10] Recurrences (🔁 agendamentos — monthly Movimentações /
    # Transações). Optional like 'funds'.
    # [v2.0.11] RULE-LEVEL validation at the boundary (openai 1.6): the
    # materializer's per-rule try/except contains the damage, but a
    # malformed rule (a non-calendar ``end_date: "2026-02-31"``) used
    # to survive the load looking alive in the Agenda forever. A rule
    # whose id/kind/dates/day_of_month fail the shape checks is
    # DROPPED here with a stderr warning — the rest of the store loads
    # (one bad rule never costs the book), and the drop is visible in
    # the syslogs, not silent.
    if "recurrences" in data:
        if not isinstance(data["recurrences"], list) or any(
                not isinstance(x, dict) for x in data["recurrences"]):
            raise ValueError("'recurrences' deve ser uma lista de objetos")
        kept: list[dict] = []
        for r in data["recurrences"]:
            ok = (isinstance(r.get("id"), str) and r.get("id")
                  and str(r.get("kind") or "") in ("fund", "tx")
                  and isinstance(r.get("start_date"), str)
                  and _ISO_DATE_RE.match(r.get("start_date") or "")
                  and _valid_calendar_date(r.get("start_date"))
                  and (not r.get("end_date")
                       or (_ISO_DATE_RE.match(r.get("end_date") or "")
                           and _valid_calendar_date(r.get("end_date"))))
                  and (not r.get("last_done")
                       or (_ISO_DATE_RE.match(r.get("last_done") or "")
                           and _valid_calendar_date(r.get("last_done"))))
                  and isinstance(r.get("day_of_month"), int)
                  and 0 <= r.get("day_of_month", -1) <= 31
                  and isinstance(r.get("enabled"), bool))
            if ok:
                kept.append(r)
            else:
                print(f"[webui] agendamento inválido descartado ao carregar: "
                      f"{r.get('id') or r.get('kind') or '?'} "
                      f"(start={r.get('start_date')}, "
                      f"end={r.get('end_date')}, "
                      f"last_done={r.get('last_done')})",
                      file=sys.stderr)
        store["recurrences"] = kept
    # [v2.1.1] IR DARF payment registry (the "DARF liquidado" toggle —
    # the user's ask: the app could only say 🚨 about the past forever).
    # Optional like the others; entries are {user, month} with the
    # month the YYYY-MM the IR month table keys on. The registry only
    # ever GROWS through the toggle — a bad entry drops at load (never
    # costs the book).
    # [v2.1.2] THE PERSISTENCE FIX (openai 1.1 + mistral L-O1, both
    # reviews of v2.1.1, both proven): the writer stores the user id as
    # the STRING uuid hex the whole app keys on (routes coerce str,
    # set_darf_paid appends it verbatim), but this guard demanded an
    # INT — every real payment record was discarded on the next
    # parse (app restart, any _maybe_reload re-read), the ✓ pago mark
    # evaporated and the ⚠️ card re-alarmed on paid months. The guard
    # now accepts the ids the writer actually produces (non-empty
    # strings; a legacy int stays readable too — bools never pass).
    # [v2.1.5] openai 5 — LENIENT PER-ENTRY, not wall-per-registry: the
    # old top-level check rejected the WHOLE list when ANY member
    # wasn't a dict (a hand-edited store with one null killed every
    # valid record and degraded the store); the container check stays,
    # the members drop individually.
    if "ir_darfs_paid" in data:
        if not isinstance(data["ir_darfs_paid"], list):
            raise ValueError("'ir_darfs_paid' deve ser uma lista de objetos")
        kept_paid: list[dict] = []
        seen_paid: set[tuple[Any, str]] = set()
        for p in data["ir_darfs_paid"]:
            if not isinstance(p, dict):
                continue
            month = str(p.get("month") or "")
            uid = p.get("user")
            uid_ok = ((isinstance(uid, str) and uid.strip())
                      or (isinstance(uid, int)
                          and not isinstance(uid, bool)))
            if (uid_ok and _ISO_YM_RE.match(month)
                    and (uid, month) not in seen_paid):
                seen_paid.add((uid, month))
                kept_paid.append({"user": uid, "month": month})
        store["ir_darfs_paid"] = kept_paid
    # [v2.1.4] The DARF payments registry — lenient like the paid flags
    # (a bad entry drops, never a corruption wall): every entry carries
    # id/user/month; amount may be null ("the estimate"); the receipt
    # sub-object stays optional (label + the server-side filename).
    # [v2.1.5] openai 5 — the per-entry drop (same as above) +
    # mistral O2a — DEDUP BY ID KEEPING THE LAST: two entries sharing
    # an id used to both survive (attach_darf_payments' fsum
    # double-counted the payment) until the next edit; the parse now
    # keeps only the last occurrence per id. And the parse-side
    # non-negative amount (openai 16) — the write boundary rejects
    # negatives, a hand-edit planting one drops here too.
    if "ir_darf_payments" in data:
        if not isinstance(data["ir_darf_payments"], list):
            raise ValueError(
                "'ir_darf_payments' deve ser uma lista de objetos")
        kept_pay: list[dict] = []
        by_pid: dict[str, dict] = {}
        for e in data["ir_darf_payments"]:
            if not isinstance(e, dict):
                continue
            month = str(e.get("month") or "")
            uid = e.get("user")
            uid_ok = ((isinstance(uid, str) and uid.strip())
                      or (isinstance(uid, int)
                          and not isinstance(uid, bool)))
            pid = str(e.get("id") or "")
            amt = e.get("amount")
            amt_ok = amt is None or (isinstance(amt, (int, float))
                                     and not isinstance(amt, bool)
                                     and math.isfinite(float(amt))
                                     and 0 <= float(amt) < 1e12)
            if not (uid_ok and _ISO_YM_RE.match(month) and pid.strip()
                    and amt_ok):
                continue
            out_e = {"id": pid, "user": uid, "month": month,
                     "amount": (round(float(amt), 2)
                                if amt is not None else None)}
            for k in ("date", "reference", "note"):
                if e.get(k) is not None:
                    out_e[k] = str(e.get(k))[:120]
            r = e.get("receipt")
            if isinstance(r, dict) and str(r.get("file") or ""):
                # [v2.1.6] openai 14 — the parser REJECTS unsafe receipt
                # filenames the serving path already refuses (separators,
                # dot segments): a hand-edited registry with
                # "../../some-file" used to persist and survive every
                # read; serving it was already contained, but the DELETE
                # path unlinked whatever the string said. The unsafe
                # attachment drops; the otherwise valid payment entry
                # stays (the registry is the truth — see the unlink
                # guard in remove_darf_payment).
                _rf = str(r.get("file") or "")
                if ("/" not in _rf and "\\" not in _rf
                        and ".." not in _rf and _rf not in (".", "..")):
                    out_e["receipt"] = {
                        "file": _rf[:80],
                        "label": str(r.get("label") or "comprovante")[:80]}
                else:
                    out_e["receipt_dropped"] = True
            by_pid[pid] = out_e          # the LAST one wins (dedup)
        kept_pay = list(by_pid.values())
        store["ir_darf_payments"] = kept_pay
    # [v2.1.4] The prov receipts registry — same lenient shape (key:
    # the agenda event's deterministic key; status: confirmed/missing).
    # [v2.1.5] openai 5/16 — the per-entry drop + the non-negative
    # amount guard (a negative "confirmed" credit used to persist and
    # reduce the received total).
    if "prov_receipts" in data:
        if not isinstance(data["prov_receipts"], list):
            raise ValueError(
                "'prov_receipts' deve ser uma lista de objetos")
        kept_r: list[dict] = []
        seen_r: set[str] = set()
        for e in data["prov_receipts"]:
            if not isinstance(e, dict):
                continue
            key = str(e.get("key") or "")
            status = str(e.get("status") or "")
            if not (key.strip() and status in ("confirmed", "missing")
                    and key not in seen_r):
                continue
            amt = e.get("amount")
            amt_ok = (amt is not None and
                      isinstance(amt, (int, float)) and
                      not isinstance(amt, bool) and
                      math.isfinite(float(amt)) and float(amt) >= 0)
            seen_r.add(key)
            out_e = {"key": key, "status": status}
            if e.get("date") is not None:
                out_e["date"] = str(e.get("date"))[:10]
            if amt_ok:
                out_e["amount"] = round(float(amt), 2)
            if e.get("note") is not None:
                out_e["note"] = str(e.get("note"))[:160]
            kept_r.append(out_e)
        store["prov_receipts"] = kept_r
    # [v2.1.5] The 🥧 Alocação's 🎯 Meta weights — the rebalance
    # planner's own input. [v2.1.15] THE VALUE + SIDE MODEL: a meta is
    # {side: buy|sell, value: R$} (the user's ask — "make it in value
    # instead of %, and select buy or sell"); the LEGACY bare float
    # (0..100 %) survives for old stores/imports. Lenient: a bad value
    # drops (a hand-edited 42% stays, "abc" or 250 doesn't).
    if "alloc_targets" in data:
        src_t = data.get("alloc_targets")
        if src_t is not None and not isinstance(src_t, dict):
            raise ValueError("'alloc_targets' deve ser um objeto ticker "
                             "→ meta")
        out_t: dict[str, Any] = {}
        for tk, val in (src_t or {}).items():
            tk = str(tk or "").strip().upper()[:12]
            if not tk:
                continue
            if isinstance(val, dict):
                # [v2.1.15] the {side, value} shape — side defaults to
                # buy; a value that isn't a finite non-negative number
                # degrades to None (side preference survives).
                side = str(val.get("side") or "buy").strip().lower()
                if side not in ("buy", "sell"):
                    side = "buy"
                v = val.get("value")
                if v is None or (isinstance(v, str) and not v.strip()):
                    v_v = None
                else:
                    try:
                        v_v = round(float(str(v).replace(",", ".")), 2)
                    except (TypeError, ValueError):
                        v_v = None
                if v_v is not None and (not math.isfinite(v_v)
                                        or v_v < 0):
                    v_v = None
                out_t[tk] = {"side": side, "value": v_v}
                continue
            try:
                v = float(val)
            except (TypeError, ValueError):
                continue
            if math.isfinite(v) and 0 <= v <= 100:
                out_t[tk] = round(v, 2)
        store["alloc_targets"] = out_t
    for t in store["txs"]:
        _reconcile_tx(t)
    for f in store["funds"]:
        _reconcile_fund(f)
    _ensure_seq(store)
    return store


# [v1.22.3] Magnitude caps the CRUD itself enforces — the SAME numbers
# guard the load path now (a store is only as good as its worst hand
# edit). Factor is the corporate-action quantity multiplier.
_QTY_MAX = 1e12
_PX_MAX = 1e9
_FACTOR_MIN, _FACTOR_MAX = 0.001, 1000.0


def _reconcile_num(value: Any, cap: float, field: str) -> float:
    """Store-boundary number check: finite, ≤ cap; strings normalized.

    Returns the canonical float. Raises ValueError on anything the
    replay must never see (NaN/±inf, out-of-range, unparseable).
    """
    f = _num(value)
    if f is None or not math.isfinite(f) or f > cap or f < -cap:
        raise ValueError(
            f"número inválido em {field!r} ({value!r}) — campo fora "
            f"dos limites ou não numérico")
    return f


def _reconcile_tx(t: dict) -> None:
    """One tx normalized + range-checked IN PLACE (see _parse_store)."""
    ttype = t.get("type")
    if ttype not in ("buy", "sell", "corp"):
        raise ValueError(f"tipo de transação inválido: {ttype!r}")
    if ttype == "corp":
        # [v1.28.5] The corp family grows by two: INPLIT (grupamento
        # COM TROCA DE TICKER — RAIZ4 → RAIZ55, the position migrates
        # old→new with qty×=f and PM÷=f, custo total intact; fator 1
        # allowed = pure ticker rename) and RIGHTS (direitos de
        # subscrição recebidos de graça — the RIGHTS ticker is the
        # tx's own ticker and the qty is the absolute quantity; no
        # factor, price locked at 0).
        if t.get("action") not in ("split", "group", "bonus",
                                   "inplit", "rights"):
            raise ValueError(f"evento corporativo inválido: {t.get('action')!r}")
        if t.get("action") == "rights":
            q = _reconcile_num(t.get("quantity"), _QTY_MAX, "quantity")
            if q <= 0:
                raise ValueError(f"quantidade de direitos inválida: {q!r}")
            t["quantity"] = q
            t["price"] = 0.0
            t["fees"] = 0.0
            t.pop("factor", None)
            t.pop("new_ticker", None)
            return
        if t.get("action") == "inplit":
            f = _reconcile_num(t.get("factor"), _FACTOR_MAX, "factor")
            nt = str(t.get("new_ticker") or "").strip().upper()
            if f < _FACTOR_MIN or f > _FACTOR_MAX:
                raise ValueError(f"fator de inplit inválido: {f!r}")
            if not _TICKER_RE.match(nt) or \
                    nt == (t.get("ticker") or "").strip().upper():
                raise ValueError(f"novo ticker de inplit inválido: {nt!r}")
            t["factor"] = f
            t["new_ticker"] = nt
            t["quantity"] = 0.0
            t["price"] = 0.0
            t["fees"] = 0.0
            return
        f = _reconcile_num(t.get("factor"), _FACTOR_MAX, "factor")
        if f < _FACTOR_MIN or f == 1.0:
            raise ValueError(f"fator de evento corporativo inválido: {f!r}")
        t["factor"] = f
        # [v1.22.4] Corp rows are SELF-DESCRIBING: nothing was traded,
        # so quantity and price canonicalize to 0 (the form shows them
        # locked at 0; pre-v1.22.4 rows without the keys gain them).
        t["quantity"] = 0.0
        t["price"] = 0.0
        t["fees"] = 0.0
        return
    q = _reconcile_num(t.get("quantity"), _QTY_MAX, "quantity")
    if q <= 0:
        raise ValueError(f"quantidade inválida: {q!r}")
    t["quantity"] = q
    p = _reconcile_num(t.get("price"), _PX_MAX, "price")
    if p < 0:
        raise ValueError(f"preço inválido: {p!r}")
    t["price"] = p
    fees = _reconcile_num(t.get("fees") or 0.0, _PX_MAX, "fees")
    if fees < 0:
        raise ValueError(f"taxas inválidas: {fees!r}")
    t["fees"] = fees


# [v2.0.9] One fund movement normalized + range-checked IN PLACE — the
# same store-boundary discipline _reconcile_tx rides (a hand-edited
# file must never smuggle NaN/inf into the cash ledger). kind: deposit
# (aporte — money in from outside) / withdraw (retirada — money out).
def _reconcile_fund(f: dict) -> None:
    if f.get("kind") not in ("deposit", "withdraw"):
        raise ValueError(f"tipo de movimentação inválido: {f.get('kind')!r}")
    amount = _reconcile_num(f.get("amount"), 1e12, "amount")
    if amount <= 0:
        raise ValueError(f"valor da movimentação inválido: {amount!r}")
    f["amount"] = amount
    d = str(f.get("date") or "")
    if not _ISO_DATE_RE.match(d):
        raise ValueError(f"data da movimentação inválida: {d!r}")
    f["date"] = d


def _ensure_seq(store: dict) -> None:
    """[v1.22] Backfill a monotonic insertion ``seq`` on transactions.

    The txs list IS insertion order (append-only store; filters keep
    relative order), so pre-v1.22 files get seq = list position —
    idempotent when seq is already present, and the random uuid is
    never a replay tiebreak again.
    """
    txs = store.get("txs") or []
    nxt = 1 + max((t.get("seq") for t in txs
                   if isinstance(t.get("seq"), int)), default=-1)
    for t in txs:
        if not isinstance(t.get("seq"), int):
            t["seq"] = nxt
            nxt += 1


def _now_iso() -> str:
    return date.today().isoformat()


def _new_id() -> str:
    return uuid.uuid4().hex[:10]


def _px(v: float | None) -> str | None:
    """Adaptive price decimals: 2 by default ('2,44' · '0,95'); 4 only
    when the value carries REAL sub-cent digits ('0,0432').

    COTAHIST closes carry 4+ decimals on penny stocks; the 2-decimal
    _brl2 would round a R$ 0,0432 entry to R$ 0,04. [v2.1.15] the
    user's report closed the other side: a stock quote under R$ 1 that
    LANDS on the centavo (0,95) read "0,9500" — "there is no quotes
    with decimals with 4 digits to stocks" (B3 stocks tick at R$ 0,01,
    so a 4-decimal stock quote is always the same number with phantom
    zeros). The centavo-landing read now wears 2 decimals everywhere;
    only a genuinely sub-cent value (a weighted PM, an odd instrument)
    keeps the 4.
    """
    if v is None:
        return None
    if v >= 1.0 or abs(round(v, 2) - v) < 5e-9:
        return fmt_num(v, decimals=2)
    return fmt_num(v, decimals=4)


def _qty(q: float) -> str:
    """3000 → '3.000'; 12.5 → '12,50' (fractional-market lots).

    [v2.0.19] Round-tolerance (the user's report: a 3.300-share lot
    displaying "3.300,00"): a corp action's factor math can leave
    3300.0000000005 — is_integer() says False and the phantom ,00
    appears. B3 shares are whole units (the "fraction" IS an odd lot
    below 100, still a whole count); only a true fraction carries
    decimals.
    """
    q = float(q)
    return fmt_num(q, decimals=0 if abs(q - round(q)) < 0.005 else 2)


# [v2.0.19] The yield-ladder chip (skills/_colors/divyield.py — the
# Google-Sheets band the Comparação grid's DY column wears): the YOC 12m
# and DY 12m columns ride it. None for missing/nonpositive values.
def _dy_chip(v: float | None) -> dict[str, str] | None:
    if v is None or v <= 0:
        return None
    try:
        from skills._colors.divyield import divyield_range_color
        return divyield_range_color(float(v))
    except Exception:
        return None


def _signed_pct(v: float | None) -> str | None:
    """0.4837 → '+48,37%'; -0.045 → '-4,50%'; None → None."""
    if v is None:
        return None
    body = fmt_num(abs(v) * 100.0, decimals=2)
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return f"{sign}{body}%"


def _signed_brl(v: float | None) -> str | None:
    """1234.5 → '+R$ 1.234,50'; -45.1 → '-R$ 45,10'."""
    if v is None:
        return None
    body = _brl2(abs(v))
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return f"{sign}{body}"


def _brl_auto(v: float | None) -> str | None:
    """Positive (or zero) as 'R$ 1.234,50'; NEGATIVE as '-R$ 45,10'.

    [v1.21 fix 1] Shorts carry negative cost / market value — the plain
    _brl2 would print 'R$ -3.800,00' (an odd hybrid the client's sign
    parser doesn't color either); this keeps the house style.
    """
    if v is None:
        return None
    return _signed_brl(v) if v < 0 else _brl2(v)


def _factor_br(f: float) -> str:
    """[v1.22.3] Corporate-action factor, PT-BR, trailing zeros trimmed:
    2 → '×2' · 0.5 → '×0,5' · 1.1 → '×1,1' · 1.5625 → '×1,5625'."""
    s = fmt_num(f, decimals=4)
    if "," in s:
        s = s.rstrip("0").rstrip(",")
    return "×" + s


def _num(value: Any) -> float | None:
    """JSON value → float; None if not one.

    [v1.21 fix 1] Strings: PT-BR aware — a COMMA means decimals and any
    DOTS before it are thousands ("1.234,56" → 1234.56, the BR money
    mask output); a dot-only string stays a plain decimal ("3.65"). The
    WebUI form itself sends JSON numbers (parseBr client-side) — this
    branch covers direct API calls.
    """
    if isinstance(value, bool):
        return None
    f: float | None = None
    if isinstance(value, (int, float)):
        try:
            f = float(value)
        except (ValueError, OverflowError):     # absurd ints
            return None
    elif isinstance(value, str):
        s = value.strip()
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
            # [v1.22.1] Dot-only BUT strictly 3-digit groups is PT-BR
            # thousands ("1.234" → 1234) — the SAME rule the client's
            # parseBr applies on paste (v1.22); the server half of the
            # "'1.234' stays thousands" promise (it parsed as 1,234 —
            # caught by the regression suite). "3.65"/"0.0432" (not
            # 3-digit groups) stay US decimals.
            s = s.replace(".", "")
        try:
            f = float(s)
        except ValueError:
            return None
    # [v1.22] NaN/±inf pass EVERY range comparison (nan <= 0 is False,
    # nan > 1e9 is False) — they sailed through validation, persisted
    # as bare NaN tokens (invalid strict JSON) and poisoned whole
    # accounts. The coercion boundary is the one place to stop them.
    return f if f is not None and math.isfinite(f) else None


class PortfolioService:
    """Carteira store + PM position engine + quote enrichment."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, Any] = _empty_store()
        self._loaded_mtime: int | None = None      # st_mtime_ns
        # [v2.2.0.5] THE RELOAD IDENTITY IS (path, mtime) — the mtime
        # alone is NOT a file identity: this box's filesystem carries
        # 1ms mtime granularity (95% of back-to-back writes share a
        # timestamp), so a DIFFERENT file that happens to carry the
        # same mtime made _maybe_reload skip a genuinely new store
        # (the wandering carteira-flake class: the singleton served a
        # previous root's book). The path half of the identity is
        # cheap and absolute.
        self._loaded_path: Path | None = None
        # [v1.22] Degraded mode: the file on disk failed to parse.
        # Reads keep serving the last good store; writes are refused.
        self._load_error: str | None = None
        # [v1.22.3] Store revision — bumped on every _save() and every
        # actual reload; the replay memo (below) keys on it, so any
        # mutation or external edit invalidates every cached walk.
        self._rev: int = 0
        # [v1.22.3] Replay memoization (roadmap 8): account_id →
        # (rev, raw positions, short ids). _positions_raw itself stays
        # pure; _replay_for() serves the memoized copy.
        self._replay_cache: dict[str, tuple[int, dict, frozenset]] = {}
        # Filtered quote map memoization (the v1.19-fix-1 single-flight idea,
        # scoped to the tiny ticker set the portfolio needs).
        self._q_lock = threading.Lock()
        # [v1.22.3] QuoteSet immutability: the published map is a
        # MappingProxyType — every refresh builds a NEW dict and swaps
        # the reference (readers see the old or the new set, never a
        # half-mutated one; nothing outside _refresh_quotes can write).
        self._quotes: MappingProxyType | None = None
        self._quotes_at: float = 0.0
        # [v1.22] Requested-set memo: tickers ALREADY looked up (found or
        # not) — a never-traded paper no longer defeats the TTL cache.
        self._quotes_seen: set[str] = set()
        self._session_date: str = ""
        self._quotes_ok: bool | None = None
        # [v2.1.15] THE LIVE OVERLAY state (the user's ask: "i want to
        # implement real time to carteira > contas as well"): the
        # cotahist close stays the BASE (and the fallback); the Yahoo
        # .SA chain OVERLAYS the held tickers' intraday reads — same
        # MappingProxyType swap discipline as the base map. _live_at is
        # its own TTL clock (60s); _live_seen covers the miss-memo so a
        # dead chain never re-walks every read.
        self._live_map: MappingProxyType | None = None
        self._live_seen: set[str] = set()
        self._live_at: float = 0.0
        self._live_inflight: float = 0.0
        # [v2.1.15.2] F1 (openai P1) — PER-TICKER FRESHNESS: the global
        # _live_at recorded the last ATTEMPT, so a failed refresh (every
        # provider down) STILL touched the clock and the stale guard
        # kept accepting the old price "as fresh" indefinitely. Worse,
        # a successful refresh of ONE ticker extended the freshness of
        # every OTHER ticker's older observation. Now each ticker that
        # the chain actually SERVED carries its own last-success stamp
        # (+ the live refdate it answered); _quote retires a row whose
        # OWN stamp is older than _LIVE_MAX_AGE — a dead ticker's price
        # expires even when the chain answers for the rest of the book.
        self._live_meta: dict[str, dict[str, Any]] = {}
        # [v2.2.0.4] THE LIVE-WALK UNIVERSE MEMO (the user's ask: "no
        # need to get live prices for finished transactions" — the
        # transações page's old-ticker 404 spam): (store rev, the
        # frozenset of tickers the live overlay may EVER walk — the
        # OPEN positions + the watchlist + the explicit alerts). Keyed
        # on the store revision the replay memo itself uses, so every
        # mutation/reload invalidates it with the same guarantee.
        self._live_eligible_cache: tuple[int, frozenset] | None = None
        # Background ticker-metadata refreshes (dedup in-flight).
        # [v2.2.0.9] G14 — the dedup key is (owned root path, ticker):
        # a worker pinned to root A must not suppress a LEGITIMATE
        # worker for the same ticker under root B (the ticker-keyed
        # set crossed roots — a data-root switch mid-backfill could
        # drop the new root's own fetch).
        self._meta_inflight: set[tuple[str, str]] = set()
        # [v1.22.1] The inflight check-then-add raced: _ensure_ticker_meta
        # runs under the MAIN lock but refresh_ticker spawns OUTSIDE it —
        # two concurrent calls could both see "not inflight" and fetch
        # twice. A dedicated lock makes the dedup atomic from every caller
        # (and never nests with the main lock, so no ordering exists).
        self._meta_lock = threading.Lock()
        # [v1.22.3] In-memory undo stack (roadmap 7 — the undo toast):
        # token → restore data. Session-scoped by design (the toast lives
        # seconds); nota imports keep their PERSISTED registry instead.
        self._undo_stack: dict[str, dict] = {}
        self._undo_order: list[str] = []
        # [v1.22.4] One-shot boot backfill: tickers stored with an empty
        # name/sector (fetched when the CVM source had less data) get a
        # background re-fetch on the first read — the v1.22.4 fallback
        # chain fills what the first attempt missed, no 🔄 clicking.
        # [v2.2.0.10] THE COMPLETION IDENTITY IS PATH-SCOPED (the
        # root-isolation sweep): a single boolean once-flag never
        # re-armed when _maybe_reload() swapped the loaded portfolio
        # path (a data-root switch mid-process), so the NEW root's own
        # incomplete metadata never got its one-shot walk. The flag now
        # holds the COMPLETED portfolio path — a different path is a
        # re-arm (see _maybe_reload's reset hook).
        self._meta_backfill_done_for: str | None = None

    def _bump_rev(self) -> None:
        """[v1.22.3] New store generation — drop every replay memo."""
        self._rev += 1
        self._replay_cache.clear()

    # ── store plumbing ───────────────────────────────────────────────────────

    def _maybe_reload(self, path: Path | None = None) -> None:
        """Re-read the JSON when its mtime changed (external edit / reload).

        [v1.22] A file that cannot be read/parsed is NEVER answered with
        an empty store — the next mutation would save that emptiness and
        silently destroy the portfolio. See ``_degrade``.
        [v2.2.0.7] openai F6 — ``path`` is the caller's captured root
        (the meta worker reloads the store it OWNS, not whatever the
        live root resolved to mid-flight).
        """
        path = path or _portfolio_path()
        try:
            mtime = path.stat().st_mtime_ns
        except FileNotFoundError:
            # No file on disk. Degraded mode keeps serving the last good
            # store (the damaged file was quarantined away); otherwise a
            # missing file is simply the empty portfolio.
            if not self._load_error:
                self._store = _empty_store()
                self._loaded_mtime = None
                self._loaded_path = None
                # [v2.2.0.10] the loaded identity moved — the backfill's
                # completion identity must not outlive it (the next
                # loaded path re-arms its own one-shot walk).
                self._meta_backfill_done_for = None
            return
        except OSError:
            # Transient stat failure (AV / backup locks on Windows) —
            # keep whatever we have; never reset memory on unknown I/O.
            return
        if mtime == self._loaded_mtime and self._loaded_path == path:
            return
        try:
            store = _parse_store(json.loads(path.read_text(encoding="utf-8")))
        except Exception as e:
            self._degrade(path, mtime, e)
            return
        # [v2.2.0.10] A ROOT/PATH SWITCH re-arms the meta backfill: the
        # once-flag is per loaded path now (a boolean never re-armed —
        # the new root's incomplete metadata never got its walk).
        if self._loaded_path != path:
            self._meta_backfill_done_for = None
        self._store = store
        self._loaded_mtime = mtime
        self._loaded_path = path
        self._bump_rev()          # [v1.22.3] external edit = new generation
        if self._load_error:
            self._syslog("info", "arquivo da carteira voltou a ler — "
                                 "modo degradado encerrado")
        self._load_error = None

    def _degrade(self, path: Path, mtime: int, err: Exception) -> None:
        """Corrupt/unreadable store — the [v1.22] never-wipe contract.

        1. quarantine a copy (``webui_portfolio.json.corrupt-<ts>``,
           newest 7 kept) so nothing is ever overwritten away;
        2. keep the last good in-memory store serving reads — or boot
           from the ``.bak`` of the previous good save when memory is
           empty (fresh start against a damaged file);
        3. refuse every mutation (``_load_error`` → PT-BR 503) until
           the file on disk parses again — replacing it (the .bak
           serves) changes the mtime and self-heals.
        """
        qname = ""
        try:
            q = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
            shutil.copy2(path, q)
            qname = q.name
            olds = sorted(path.parent.glob(f"{path.name}.corrupt-*"))
            for old in olds[:-_MAX_QUARANTINE]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except Exception:
            qname = ""
        self._loaded_mtime = mtime      # same mtime → no re-parse loop
        self._loaded_path = path   # [v2.2.0.5] identity stays paired
        served = ""
        empty_now = not self._store.get("txs") and not self._store.get("users")
        bak = path.with_name(path.name + ".bak")
        if empty_now and bak.exists():
            try:
                self._store = _parse_store(
                    json.loads(bak.read_text(encoding="utf-8")))
                served = "Servindo, em modo leitura, o último backup (.bak). "
            except Exception:
                pass
        self._load_error = (
            "Arquivo da carteira corrompido ou ilegível — "
            + (f"cópia preservada em {qname}. " if qname
               else "não foi possível preservar uma cópia. ")
            + served
            + "As alterações estão desativadas: substitua o arquivo por uma "
            "cópia válida (o .bak serve) e o erro se limpa sozinho.")
        self._syslog("error", f"arquivo da carteira ilegível: {err!r}"
                              + (f" — cópia em {qname}" if qname else ""))

    def _save(self, path: Path | None = None) -> None:
        """Persist the store (caller holds the lock).

        [v1.22] Never writes while degraded (overwriting a file we
        could not read is the data-loss bug), and keeps a ``.bak`` of
        the previous good file on every write (best-effort — a locked
        .bak logs a warning but must not block the save).
        [v2.2.0.7] openai F6 — ``path`` is the CALLER'S captured root
        (the meta worker passes the path it owned at spawn; the default
        resolves the live one for every other caller): a worker whose
        root moved between its guard and the write can no longer write
        through whatever the live root resolved to mid-flight — the
        TOCTOU window between the check and the write closes.
        """
        if self._load_error:
            raise PortfolioStoreError(self._load_error)
        path = path or _portfolio_path()
        try:
            if path.exists():
                shutil.copy2(path, path.with_name(path.name + ".bak"))
        except OSError as e:
            self._syslog("warning", f"backup .bak da carteira falhou: {e}")
        atomic_write(path, json.dumps(self._store, indent=2, ensure_ascii=False))
        self._bump_rev()          # [v1.22.3] mutation = new generation
        try:
            self._loaded_mtime = path.stat().st_mtime_ns
            self._loaded_path = path
        except OSError:
            pass

    def _write_guard(self) -> dict | None:
        """None = writable; otherwise the PT-BR error payload to return."""
        if self._load_error:
            return {"ok": False, "_error": self._load_error, "status": 503}
        return None

    def _maybe_backfill_meta(self) -> None:
        """[v1.22.4] First successful load: re-fetch incomplete metadata.

        Called under the lock from _snapshot(). Spawn ONE sequencer
        thread (staggered — a big book must not stampede sqlite) that
        walks the tickers with an empty name or sector through the
        same _spawn_meta_refresh path (dedup + never-clobber-empty
        semantics included). Once per process, degraded stores skip.
        [v2.2.0.10] "Once" is PER LOADED PATH now (the
        root-isolation sweep): the completion identity is the resolved
        portfolio path, so a root switch that swaps the loaded path
        re-arms the walk for the new root's own book.
        """
        origin_path = _portfolio_path()
        if self._load_error:
            return
        if self._meta_backfill_done_for == str(origin_path):
            return
        self._meta_backfill_done_for = str(origin_path)
        pending = [tk for tk, meta in (self._store.get("tickers") or {}).items()
                   if not (meta or {}).get("sector")
                   or not (meta or {}).get("name")]
        if not pending:
            return
        # [v2.2.0.8] openai F5 + deepseek — THE SEQUENCER'S ROOT GUARD:
        # the ticker list derives from the CURRENT store; the worker
        # (v2.2.0.7) captures its root at spawn time, but the sequencer
        # SLEEPS between tickers — a root change mid-sleep used to
        # schedule workers under the NEW root for an OLD store's list
        # (the worker's own guard cannot see it: the new root is what
        # it captured). The origin path is pinned here; before every
        # delayed spawn the pin must still match, else the walk stops.
        # NOTE: this runs UNDER self._lock (called from _snapshot) —
        # no nested acquire (the lock is a plain Lock, not an RLock).
        # The rev is deliberately NOT part of the pin: the backfill's
        # OWN workers bump it on every write-back (a rev guard would
        # stop the walk after the first ticker); the ROOT is the
        # identity that must hold (openai F5's cross-generation case).

        def _sequencer() -> None:
            for i, tk in enumerate(sorted(pending)):
                time.sleep(0.35 * i)          # stagger the herd
                if self._load_error:
                    return
                if _portfolio_path() != origin_path:
                    return                    # the root changed — stop
                # [v2.2.0.9] G14 — THE PINNED ROOT RIDES INTO THE
                # WORKER: the spawn used to re-resolve _portfolio_path()
                # itself, leaving a TOCTOU window (the root could move
                # between the check above and the worker's capture —
                # the worker then ran under the NEW root for the OLD
                # store's list, invisible to every guard). The worker
                # now owns EXACTLY the path this check verified.
                self._spawn_meta_refresh(tk, origin_path)

        threading.Thread(target=_sequencer, daemon=True,
                         name="portfolio-meta-backfill").start()

    def _snapshot(self) -> dict[str, Any]:
        """Deep-enough copy for readers (lists of dicts are re-copied)."""
        with self._lock:
            self._maybe_reload()
            self._maybe_backfill_meta()
            return {
                "users": [dict(u) for u in self._store["users"]],
                "accounts": [dict(a) for a in self._store["accounts"]],
                "txs": [dict(t) for t in self._store["txs"]],
                "watchlist": [dict(w) for w in self._store["watchlist"]],
                "tickers": {k: dict(v) for k, v in self._store["tickers"].items()},
                "notas": [dict(n) for n in self._store.get("notas") or []],
                "alerts": [dict(x) for x in self._store.get("alerts") or []],
                # [v2.0.9] The cash ledger's own leg (aportes/retiradas).
                "funds": [dict(f) for f in self._store.get("funds") or []],
                # [v2.0.10] The 🔁 recurrence rules.
                "recurrences": [dict(r) for r in
                                self._store.get("recurrences") or []],
                # [v2.1.1] the IR DARF payment registry (the "DARF
                # liquidado" toggle's truth — the /ir merge + the ⚠️
                # Painel card read it through here).
                "ir_darfs_paid": [dict(p) for p in
                                  self._store.get("ir_darfs_paid") or []],
                # [v2.1.4] the DARF FULL-LIFECYCLE payment records
                # (valor pago + data + referência + comprovante).
                "ir_darf_payments": [dict(e) for e in
                                      self._store.get("ir_darf_payments")
                                      or []],
                # [v2.1.4] the Agenda's dividend receipt records.
                "prov_receipts": [dict(e) for e in
                                   self._store.get("prov_receipts") or []],
                # [v2.1.5] the 🎯 Meta allocation weights.
                "alloc_targets": dict(
                    self._store.get("alloc_targets") or {}),
                "rev": self._rev,       # [v1.22.3] memoization key carrier
            }

    # ── lookups ──────────────────────────────────────────────────────────────

    @staticmethod
    def _user(store: dict, user_id: str) -> dict | None:
        return next((u for u in store["users"] if u.get("id") == user_id), None)

    @staticmethod
    def _account(store: dict, account_id: str) -> dict | None:
        return next((a for a in store["accounts"] if a.get("id") == account_id), None)

    @staticmethod
    def _tx_order_key(t: dict) -> tuple:
        """Chronological replay order: date, then created_at, then seq.

        [v1.22] The final tiebreak is the monotonic insertion ``seq`` —
        NEVER the uuid id: created_at has 1-second resolution, and two
        txs inside the same second used to replay in RANDOM order
        (same trades, different PM/realized). Callers pass lists in
        store (= insertion) order and sorted() is stable on top of seq.

        [v1.22.3] CORPORATE ACTIONS sort FIRST within their date (the
        0/1 type priority): a desdobramento/grupamento/bonificação is
        effective BEFORE the session — the day's own trades already
        happen in post-action quantities and prices (B3 ex-date
        semantics), so the factor must hit the position before any
        same-day buy/sell replays.
        """
        return (t.get("date") or "",
                0 if t.get("type") == "corp" else 1,
                t.get("created_at") or "",
                t.get("seq") or 0)

    @staticmethod
    def _next_seq(store: dict) -> int:
        """[v1.22] Next insertion sequence (see ``_tx_order_key``)."""
        txs = store.get("txs") or []
        return 1 + max((t.get("seq") for t in txs
                        if isinstance(t.get("seq"), int)), default=-1)

    # ── quotes (cotahist quotes_for, memoized) ────────────────────────────────

    def _refresh_quotes(self, tickers: set[str]) -> None:
        """Populate the memoized quote map for ``tickers`` (30s TTL).

        ONE quotes_for() call covers the requested set (symbol-indexed,
        sub-second). A missing DB degrades to quotes_ok=False + the
        cotahist note; a symbol simply absent from the synced history
        degrades PER-TICKER — the row shows "—" and the payload names
        the stragglers.

        [v1.22.3] The published map is an immutable MappingProxyType:
        each refresh COPIES the live map, adds the new symbols to the
        copy, and swaps the reference under _q_lock — a published set
        is never mutated in place (readers race-free by GIL-atomic
        reference swap).
        """
        with self._q_lock:
            # [v1.22] The memo covers the tickers already LOOKED UP
            # (found or not): a delisted/never-traded/typo ticker used
            # to fail ``issubset(self._quotes)`` forever and re-query
            # cotahist on every single request.
            if (self._quotes is not None
                    and time.monotonic() - self._quotes_at < _QUOTE_TTL
                    and tickers.issubset(self._quotes_seen)):
                return
            res = _quotes_for(sorted(tickers))
            self._quotes_seen |= set(tickers)
            if res.get("status") != "ok":
                # Keep the old map (if any) for the tickers it covers; the
                # NEW tickers get no quote and the note names the source.
                if self._quotes is None:
                    self._quotes = MappingProxyType({})
                self._quotes_ok = False
                self._quotes_at = time.monotonic()
            else:
                quotes = dict(self._quotes or {})
                for s in res.get("symbols", []):
                    quotes[s["ticker"]] = s
                self._quotes = MappingProxyType(quotes)
                self._quotes_seen = set(quotes.keys()) | set(tickers)
                self._quotes_ok = True
                self._quotes_at = time.monotonic()
                self._session_date = res.get("session_date") or ""
        # [v2.1.15] THE LIVE OVERLAY rides the same call — see
        # _maybe_refresh_live (its own 60s TTL + inflight dedup; the
        # network runs OUTSIDE this lock).
        # [v2.1.15.1] F2 (openai P1): a historical-database outage must
        # NOT disable a working real-time provider — the overlay
        # refreshes on the FAILED path too (the old early return used
        # to skip it, so Yahoo/TradingView stayed unreachable exactly
        # when the base read failed).
        self._maybe_refresh_live(tickers)

    # ── [v2.1.15] THE LIVE QUOTE OVERLAY ───────────────────────────────────
    #
    # The user's ask ("i want to implement real time to carteira > contas
    # as well" + "now that we get LIVE quotes for carteira we can set a
    # chart to follow how carteira evolves intra day"): the positions
    # tables, the account cards and the patrimônio KPIs all read the
    # cotahist close (EOD, whatever the last sync caught). The overlay
    # serves the intraday price per held ticker (Yahoo .SA first, the
    # TradingView BMFBOVESPA scanner as fallback — data_sources/quotes/
    # live.b3_quotes) and MERGES it over the base row: close/prev_close/
    # variation/day range/refdate become the live session's, the
    # cotahist fields survive underneath (name, bdi_code) and the whole
    # base stays when the chain can't answer (the honest degrade — a
    # blocked network reads the synced close, never "—").
    _LIVE_TTL = 60.0
    # [v2.1.15.1] claude 1 — a live row is only trusted while the
    # chain answers: the overlay never outlives 3 refresh cycles of
    # silence (a Monday intraday price must not masquerade as
    # Wednesday's current quote while Yahoo is blocked).
    _LIVE_MAX_AGE = 3 * 60.0
    # [v2.1.15.1] the SEEN-TAIL cap (the ⭐/sold tickers beyond the
    # current book): b3_quotes walks the whole list in chunks, so
    # this bounds only the tail — the CURRENT tickers never get cut.
    _LIVE_TAIL_MAX = 40

    def _live_eligible(self) -> frozenset:
        """[v2.2.0.4] THE LIVE-WALK UNIVERSE — open positions only.

        The user's ask ("old tickers that i bought and sold long ago …
        no need to get live prices for finished transactions" — the
        AESB3/BPAN4/BRML3/CCRO3/FRTA/STBP3 HTTP-404 spam on the
        transações page): the overlay walks ONLY the tickers that
        still matter live — every account's OPEN replayed positions
        (abs(qty) > 1e-9, shorts included — a negative position still
        needs its Valor Hoje), the ⭐ watchlist and the explicit price
        alerts. A fully-closed position never joins a walk — and since
        the walk itself filters, the request sets can keep warming the
        BASE map (corp names for the manage selectors) without the
        live chain ever hearing about the dead tickers again.

        Memoized on the store revision — the same key _replay_for
        uses, so a mutation or an external edit invalidates both
        together. Runs OUTSIDE _q_lock (it takes its own brief locks
        through _snapshot; _replay_for is lock-free on the memo hit).
        [v2.2.0.6] openai F8 — THE PUBLICATION GUARD: the memo is
        keyed on the SNAPSHOT'S OWN revision (``snap["rev"]``), not
        the live counter, and it is published ONLY when the store has
        not moved under the walk. Before, a mutation that landed
        between the snapshot and the cache write relabelled a rev-10
        walk as rev-11 — a ticker bought in that window could stay
        absent from the live universe until the NEXT mutation. The
        replay helper is rev-aware too (it takes the snapshot's rev
        and refuses to publish under a newer generation).
        """
        snap = self._snapshot()
        rev = snap["rev"]
        hit = self._live_eligible_cache
        if hit is not None and hit[0] == rev:
            return hit[1]
        out: set[str] = set()
        for acc in snap.get("accounts") or []:
            acc_txs = [t for t in snap.get("txs") or []
                       if t.get("account_id") == acc.get("id")]
            if not acc_txs:
                continue
            raw, _shorts = self._replay_for(acc.get("id") or "", acc_txs,
                                            rev=rev)
            for tk, pos in raw.items():
                if abs(pos.get("qty") or 0.0) > 1e-9:
                    out.add((tk or "").upper())
        out |= {(w.get("ticker") or "").upper()
                for w in snap.get("watchlist") or []
                if w.get("ticker")}
        out |= {(a.get("ticker") or "").upper()
                for a in snap.get("alerts") or []
                if a.get("ticker")}
        frozen = frozenset(t for t in out if _TICKER_RE.match(t))
        # Publish ONLY under the generation the walk was computed from —
        # a racing mutation must never be answered by a stale walk
        # labelled current (the next caller recomputes on the new rev).
        if self._rev == rev:
            self._live_eligible_cache = (rev, frozen)
        return frozen

    def _maybe_refresh_live(self, tickers: set[str]) -> None:
        """Overlay refresh — own TTL, inflight-deduped, never raises.

        The check runs under _q_lock (the state read), the network call
        strictly OUTSIDE it (a 4s Yahoo fetch must never hold the map
        lock every portfolio read takes); the apply pass re-locks and
        swaps a NEW immutable map (the _refresh_quotes discipline). A
        failed chain leaves the old overlay in place (staleness beats
        absence — the base row still answers, and _quote's own age
        guard retires a row the chain stopped refreshing).

        [v2.1.15.1] F1 (mistral F1 + claude 6 + deepseek 2): the want
        list is PRIORITY-ordered — the CURRENT tickers first (a
        41-ticker book never starves its own held names again), the
        seen tail after them (the ⭐/sold tickers keep their overlay
        warm while there's room). The subset guard saturates on the
        full requested set (it never did with the alphabetical 40-cap:
        a >40 book re-entered the overlay on every single read).
        [v2.2.0.4] THE ELIGIBILITY FILTER (the user's "no live prices
        for finished transactions" ask): the walk universe is
        _live_eligible() — OPEN positions + watchlist + alerts. A
        closed ticker never enters `want` again, whatever surface
        asked for it (state()'s selector warm, directory(), the seen
        tail); its stale overlay row retires on its own clock
        (_LIVE_MAX_AGE) and the Yahoo 404 spam on dead codes ends.
        """
        if not tickers:
            return
        # OUTSIDE _q_lock: _snapshot takes its own brief locks and
        # _replay_for is memoized (lock-free on the hit).
        eligible = self._live_eligible()
        with self._q_lock:
            now = time.monotonic()
            if (self._live_map is not None
                    and now - self._live_at < self._LIVE_TTL
                    and tickers.issubset(self._live_seen)):
                return
            if self._live_inflight and now - self._live_inflight < 30.0:
                return      # another thread is mid-fetch; next read merges
            self._live_inflight = now
            cur = sorted({t for t in tickers
                          if _TICKER_RE.match(t or "")
                          and t in eligible})
            tail = sorted({t for t in (set(self._live_seen) - tickers)
                           if _TICKER_RE.match(t or "")
                           and t in eligible})
            # current tickers NEVER get cut; the seen tail fills the
            # remainder of the walk window (the cap bounds the tail,
            # never the book — b3_quotes walks any length in chunks).
            want = cur + tail[:max(0, self._LIVE_TAIL_MAX - len(cur))]
        try:
            if not want:
                return
            try:
                res = _live_b3(want)
            except Exception:
                res = {"symbols": []}
            rows = {r.get("ticker"): r
                    for r in res.get("symbols", [])
                    if r.get("ticker") and r.get("close")}
        finally:
            with self._q_lock:
                self._live_inflight = 0.0
        with self._q_lock:
            live = dict(self._live_map or {})
            now_mono = time.monotonic()
            for tk, r in rows.items():
                live[tk] = r
                # [v2.1.15.2] F1 (openai P1) — record the SUCCESS per
                # ticker (the chain actually answered THIS name): the
                # refdate the live row carries + the success clock. A
                # ticker the chain DIDN'T serve keeps its OLD stamp
                # (and expires against _LIVE_MAX_AGE on its own — a
                # partial refresh no longer revives the dead legs).
                self._live_meta[tk] = {
                    "last_success_at": now_mono,
                    "refdate": str(r.get("refdate") or "").strip(),
                }
            self._live_map = MappingProxyType(live)
            # the seen set carries the FULL requested universe — the
            # TTL guard saturates even when the tail was capped
            self._live_seen = (set(live) | set(tickers)
                               | set(self._live_seen))
            self._live_at = now_mono

    def _quote(self, ticker: str) -> dict[str, Any] | None:
        """The base cotahist row with the LIVE overlay applied.

        The overlay row carries only the keys it owns (close, prev_close,
        variation_pct, day range, refdate, live, source, as_of) — the
        merge never Nones a base field a fallback read owns.

        [v2.1.15.1] claude 1 — THE STALE GUARD: a live row is applied
        only while (a) the chain still answers (the overlay's last
        refresh is within a few TTLs — a dead chain's rows retire
        instead of freezing as "current") and (b) the live row's own
        session is not OLDER than the base row's (a Monday intraday
        quote never overrides Wednesday's synced close).

        [v2.1.15.2] F1 (openai P1) — PER-TICKER FRESHNESS: the age
        check now reads THIS ticker's own last-success stamp, not the
        global _live_at. A failed refresh no longer extends the life of
        an old quote: a ticker the chain stopped answering for retires
        on its OWN clock (within _LIVE_MAX_AGE of its last SUCCESS),
        while a ticker that keeps answering stays fresh. The global
        _live_at survives only as the TTL entry guard (the next refresh
        is skipped while it's young) — never as a freshness witness.

        [v2.1.15.3] F6 (openai P2) — the row and its stamp now read as
        ONE pair under _q_lock: the old flow read the immutable live
        row BEFORE the lock and its meta inside it, so a concurrent
        refresh could publish a NEWER stamp that an OLDER row then
        validated itself against. The captured pair is validated after
        the release — the same guarantee, one coherent read.
        """
        base = (self._quotes or {}).get(ticker)
        with self._q_lock:
            live = (self._live_map or {}).get(ticker)
            fresh = False
            live_date = ""
            if live is not None:
                meta = self._live_meta.get(ticker) or {}
                last_ok = float(meta.get("last_success_at") or 0.0)
                fresh = (last_ok > 0.0
                         and time.monotonic() - last_ok
                         <= self._LIVE_MAX_AGE)
                live_date = str(meta.get("refdate")
                                or live.get("refdate") or "").strip()
            base_date = str((base or {}).get("refdate") or "").strip()
            if fresh and (not base_date or not live_date
                          or live_date >= base_date):
                merged = dict(base) if base else {}
                for key, val in live.items():
                    # [v2.1.15.1] mistral F3: "" is not None — an
                    # empty-string field (the TradingView row's old
                    # refdate) must not wipe a base value the fallback
                    # doesn't own.
                    if val is not None and val != "":
                        merged[key] = val
                return merged
        return base

    # ── ticker metadata (name + CVM sector, cached) ─────────────────────────

    def _ensure_ticker_meta(self, store: dict, ticker: str) -> None:
        """Seed name/sector for a NEW ticker (caller holds the lock).

        Best-effort synchronous seed from cotahist's corp_name (instant —
        the quote map is usually warm); the full CVM lookup (FCA sector)
        runs in a background thread and lands on the next render.
        """
        if ticker in store["tickers"]:
            return
        store["tickers"][ticker] = {"name": "", "sector": "",
                                    "updated_at": _now_iso()}
        self._spawn_meta_refresh(ticker)

    def _spawn_meta_refresh(self, ticker: str,
                            origin_path: Path | None = None) -> None:
        """Background FCA/CAD metadata fetch (deduped, daemon thread).

        [v2.2.0.6] openai F10 + mimo's orphaned-worker theory — the
        worker OWNS the store root it was scheduled under: the
        portfolio path is captured AT SPAWN and the write-back REFUSES
        to run when the root moved underneath (an orphaned worker
        from a previous test/config can no longer write into a later
        generation's store — the wandering-flake class).

        [v2.2.0.9] G14 — the caller's PINNED root: the backfill
        sequencer passes the origin_path IT captured (before its
        staggered sleeps), and the worker rides THAT exact path —
        never re-resolving — so the TOCTOU window between the
        sequencer's root check and this capture is closed (the root
        could move in between and the worker would run under the NEW
        root for the OLD store's ticker list, invisible to every
        guard). Callers without a pin (the tx-path seeds, the manual
        ↻ button) keep the [v2.2.0.6] behavior — the live root at
        spawn time. The inflight dedup carries the same owned
        identity — (root path, ticker) — so a worker pinned to root A
        never suppresses a legitimate worker for the same ticker
        under root B.
        """
        if origin_path is None:
            origin_path = _portfolio_path()     # [v2.2.0.6] owned root
        with self._meta_lock:                  # [v1.22.1] atomic dedup
            # [v2.2.0.9] G14 — the dedup key rides the OWNED root too
            # (see the docstring: a cross-root suppression is a
            # dropped fetch under the root that actually asked for it).
            inflight_key = (str(origin_path), ticker)
            if inflight_key in self._meta_inflight:
                return
            self._meta_inflight.add(inflight_key)

        def _work() -> None:
            try:
                if self._load_error:
                    return                # degraded store — writes refused
                meta = self._fetch_meta(ticker)
                if not meta:
                    return
                with self._lock:
                    if _portfolio_path() != origin_path:
                        return            # root moved — not our store anymore
                    # [v2.2.0.7] openai F6 — the reload AND the save ride
                    # the OWNED path: the live root could move between
                    # this guard and the write (the TOCTOU window); a
                    # worker writes only through the root it captured.
                    self._maybe_reload(origin_path)
                    cur = dict(self._store["tickers"].get(ticker) or {})
                    # Never clobber a manual edit with empty values.
                    changed = False
                    if meta.get("name") and meta.get("name") != cur.get("name"):
                        cur["name"] = meta["name"]
                        changed = True
                    if meta.get("sector") and meta.get("sector") != cur.get("sector"):
                        cur["sector"] = meta["sector"]
                        changed = True
                    if not changed:
                        return            # [v1.22.4] no no-op store writes
                    cur["updated_at"] = _now_iso()
                    self._store["tickers"][ticker] = cur
                    self._save(origin_path)
                self._syslog("info", f"cadastro do {ticker} atualizado "
                                     f"({meta.get('sector') or 'sem setor'})")
            except Exception as e:  # never raise in a daemon thread
                print(f"[webui] portfolio meta({ticker}) failed: {e}\n"
                      f"{traceback.format_exc()}")
            finally:
                with self._meta_lock:            # [v1.22.1] matched discard
                    self._meta_inflight.discard(inflight_key)

        threading.Thread(target=_work, daemon=True,
                         name=f"portfolio-meta-{ticker}").start()

    @staticmethod
    def _fetch_meta(ticker: str) -> dict[str, str] | None:
        """CVM name + sector for one ticker (FCA first, CAD fallback)."""
        try:
            from skills.cvm._shared_report.company_header import (
                build_company_header,
            )
            h = build_company_header(ticker)
            if not isinstance(h, dict):
                return None
            return {
                "name": (h.get("company_name") or h.get("name") or "").strip(),
                "sector": (h.get("sector") or "").strip(),
            }
        except Exception:
            return None

    # ── syslog ───────────────────────────────────────────────────────────────

    @staticmethod
    def _syslog(level: str, message: str) -> None:
        try:
            from webui.services.syslog import syslog
            syslog.log(level, "carteira", message)
        except Exception:
            pass

    # ════════════════════════════════════════════════════════════════════════
    # CRUD — users
    # ════════════════════════════════════════════════════════════════════════

    def create_user(self, body: dict) -> dict:
        errs: dict[str, str] = {}
        name = str(body.get("name") or "").strip()
        if not (1 <= len(name) <= 60):
            errs["name"] = "Informe um nome de 1 a 60 caracteres."
        if errs:
            return {"ok": False, "errors": errs}
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()      # reload may have degraded us
            if guard:
                return guard
            user = {"id": _new_id(), "name": name, "created_at": _now_iso()}
            self._store["users"].append(user)
            self._save()
        self._syslog("info", f"usuário criado: {name}")
        return {"ok": True, "user": user}

    def update_user(self, user_id: str, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            user = self._user(self._store, user_id)
            if user is None:
                return {"ok": False, "_error": "Usuário não encontrado."}
            errs: dict[str, str] = {}
            name = str(body.get("name") or "").strip()
            if not (1 <= len(name) <= 60):
                errs["name"] = "Informe um nome de 1 a 60 caracteres."
            if errs:
                return {"ok": False, "errors": errs}
            user["name"] = name
            self._save()
        self._syslog("info", f"usuário renomeado: {name}")
        return {"ok": True, "user": user}

    def delete_user(self, user_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            user = self._user(self._store, user_id)
            if user is None:
                return {"ok": False, "_error": "Usuário não encontrado."}
            acc_ids = {a["id"] for a in self._store["accounts"]
                       if a.get("user_id") == user_id}
            self._store["accounts"] = [a for a in self._store["accounts"]
                                       if a.get("user_id") != user_id]
            before = len(self._store["txs"])
            self._store["txs"] = [t for t in self._store["txs"]
                                  if t.get("account_id") not in acc_ids]
            # [v2.0.9] The user's fund movements follow its accounts out.
            self._store["funds"] = [f for f in self._store["funds"]
                                    if f.get("account_id") not in acc_ids]
            # [v2.0.11] Its 🔁 agendamentos follow (openai 1.12, same as
            # delete_account).
            self._store["recurrences"] = [
                r for r in (self._store.get("recurrences") or [])
                if r.get("account_id") not in acc_ids]
            self._store["users"] = [u for u in self._store["users"]
                                    if u.get("id") != user_id]
            self._save()
            removed_txs = before - len(self._store["txs"])
        self._syslog("info", f"usuário excluído: {user.get('name')} "
                             f"({len(acc_ids)} conta(s), {removed_txs} "
                             f"transação(ões))")
        return {"ok": True, "removed_accounts": len(acc_ids),
                "removed_txs": removed_txs}

    # ════════════════════════════════════════════════════════════════════════
    # CRUD — accounts
    # ════════════════════════════════════════════════════════════════════════

    def _validate_account(self, store: dict, body: dict) -> dict:
        """Shared field validation for create/update. {} = valid."""
        errs: dict[str, str] = {}
        user = self._user(store, str(body.get("user_id") or ""))
        if user is None:
            errs["user_id"] = "Selecione um usuário válido."
        name = str(body.get("name") or "").strip()
        if not (1 <= len(name) <= 60):
            errs["name"] = "Informe um nome de 1 a 60 caracteres."
        broker = str(body.get("broker") or "").strip()
        if len(broker) > 40:
            errs["broker"] = "Corretora: no máximo 40 caracteres."
        return errs

    def create_account(self, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            errs = self._validate_account(self._store, body)
            if errs:
                return {"ok": False, "errors": errs}
            account = {
                "id": _new_id(),
                "user_id": str(body.get("user_id")),
                "name": str(body.get("name")).strip(),
                "broker": str(body.get("broker") or "").strip(),
                "watch": bool(body.get("watch", False)),
                "created_at": _now_iso(),
            }
            self._store["accounts"].append(account)
            self._save()
        self._syslog("info", f"conta criada: {account['name']}")
        return {"ok": True, "account": account}

    def update_account(self, account_id: str, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            account = self._account(self._store, account_id)
            if account is None:
                return {"ok": False, "_error": "Conta não encontrada."}
            merged = dict(account)
            merged.update({k: v for k, v in body.items()
                           if k in ("user_id", "name", "broker")})
            errs = self._validate_account(self._store, merged)
            if errs:
                return {"ok": False, "errors": errs}
            account.update(merged)
            if "watch" in body:
                account["watch"] = bool(body.get("watch"))
            self._save()
        self._syslog("info", f"conta atualizada: {account.get('name')}"
                             + (" (observada no Painel)"
                                if account.get("watch") else ""))
        return {"ok": True, "account": account}

    def delete_account(self, account_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            account = self._account(self._store, account_id)
            if account is None:
                return {"ok": False, "_error": "Conta não encontrada."}
            before = len(self._store["txs"])
            self._store["txs"] = [t for t in self._store["txs"]
                                  if t.get("account_id") != account_id]
            # [v2.0.9] The account's fund movements follow its txs out.
            self._store["funds"] = [f for f in self._store["funds"]
                                    if f.get("account_id") != account_id]
            # [v2.0.11] Its 🔁 agendamentos follow too (openai 1.12): the
            # materializer already stops on the missing account, but the
            # rule stayed "active" in the Agenda forever, promising a
            # booking that never comes. The rules for this account go out
            # WITH the account (the landed rows stay, the future ones go).
            rules_before = len(self._store.get("recurrences") or [])
            self._store["recurrences"] = [
                r for r in (self._store.get("recurrences") or [])
                if r.get("account_id") != account_id]
            self._store["accounts"] = [a for a in self._store["accounts"]
                                       if a.get("id") != account_id]
            self._save()
            removed = before - len(self._store["txs"])
            removed_rules = rules_before - len(self._store["recurrences"])
        self._syslog("info", f"conta excluída: {account.get('name')} "
                             f"({removed} transação(ões))")
        if removed_rules:
            self._syslog("info", f"{removed_rules} agendamento(s) da conta "
                                 "excluído(s) junto")
        return {"ok": True, "removed_txs": removed}

    # ════════════════════════════════════════════════════════════════════════
    # CRUD — transactions
    # ════════════════════════════════════════════════════════════════════════

    def _validate_tx(self, store: dict, body: dict) -> tuple[dict, dict[str, str]]:
        """Field validation → (coerced tx fields, errors).

        [v1.22.3] A third tx type — CORP (evento corporativo: roadmap
        5): {action: split|group|bonus, factor}. No quantity/price/
        fees (nothing was traded): the replay re-bases qty ×= factor,
        PM /= factor (the custo total qty·PM is invariant — a split
        keeps the cost, a bonificação's new shares enter de graça, a
        grupamento concentrates them). The old workaround (a manual
        buy at R$ 0,00 for bonificação, or editing every earlier tx
        for a split) is dead.
        """
        errs: dict[str, str] = {}
        out: dict[str, Any] = {}

        account = self._account(store, str(body.get("account_id") or ""))
        if account is None:
            errs["account_id"] = "Selecione uma conta válida."
        else:
            out["account_id"] = account["id"]

        ticker = str(body.get("ticker") or "").strip().upper()
        if not _TICKER_RE.match(ticker):
            errs["ticker"] = ("Ticker inválido — use o padrão B3 "
                              "(ex: POMO4, PETR4, BOVA11).")
        out["ticker"] = ticker

        ttype = str(body.get("type") or "").strip().lower()
        if ttype not in ("buy", "sell", "corp"):
            errs["type"] = "Tipo deve ser compra, venda ou evento corporativo."
        out["type"] = ttype

        if ttype == "corp":
            action = str(body.get("action") or "").strip().lower()
            if not action:
                errs["action"] = ("Selecione o tipo de evento — "
                                  "desdobramento, grupamento ou bonificação.")
            elif action not in ("split", "group", "bonus", "inplit", "rights"):
                errs["action"] = ("Evento inválido — desdobramento, "
                                  "grupamento ou bonificação.")
            else:
                out["action"] = action
            if action == "rights":
                # [v1.28.5] DIREITOS DE SUBSCRIÇÃO — the rights ticker
                # IS the tx ticker and the qty is the absolute quantity
                # received (de graça, PM 0 — sell at market or let them
                # expire: a venda a R$ 0,00 on a PM-0 position is the
                # expiry, now allowed).
                q = _num(body.get("quantity"))
                if q is None or q <= 0 or q > 1e12:
                    errs["quantity"] = ("Informe a quantidade de direitos "
                                        "recebida (maior que zero).")
                else:
                    out["quantity"] = q
                out["price"] = 0.0
                out["fees"] = 0.0
            elif action == "inplit":
                # [v1.28.5] INPLIT — grupamento COM TROCA DE TICKER
                # (RAIZ4 → RAIZ55): the position migrates to the new
                # ticker with qty×=f and PM÷=f — the custo total and
                # the patrimônio stay intact (registering a fake venda
                # + compra would book phantom P&L and break both).
                # Fator 1 = pure ticker rename (no qty change).
                nt = str(body.get("new_ticker") or "").strip().upper()
                if not _TICKER_RE.match(nt):
                    errs["new_ticker"] = ("Informe o novo ticker (o código "
                                          "pós-evento, ex: RAIZ55).")
                elif nt == ticker:
                    errs["new_ticker"] = ("O novo ticker deve ser diferente "
                                          "do atual.")
                else:
                    out["new_ticker"] = nt
                factor = _num(body.get("factor"))
                if factor is None or not math.isfinite(factor):
                    errs["factor"] = ("Fator deve ser um número (ex: 0,01 = "
                                      "cada 100 ações viram 1; 1 = só troca "
                                      "o código).")
                elif factor < _FACTOR_MIN or factor > _FACTOR_MAX:
                    errs["factor"] = ("Fator deve estar entre 0,001 e 1.000.")
                else:
                    out["factor"] = factor
                out["quantity"] = 0.0
                out["price"] = 0.0
                out["fees"] = 0.0
            else:
                factor = _num(body.get("factor"))
                if factor is None or not math.isfinite(factor):
                    errs["factor"] = "Fator deve ser um número (ex: 2 para 1→2)."
                elif factor < _FACTOR_MIN or factor > _FACTOR_MAX:
                    errs["factor"] = ("Fator deve estar entre 0,001 e 1.000.")
                elif abs(factor - 1.0) < 1e-9:
                    errs["factor"] = "Fator 1 não altera nada — informe a proporção real."
                elif action == "split" and factor <= 1.0:
                    errs["factor"] = ("Desdobramento aumenta a quantidade — "
                                      "fator maior que 1 (ex: 2 = cada ação vira 2).")
                elif action == "group" and factor >= 1.0:
                    errs["factor"] = ("Grupamento reduz a quantidade — fator "
                                      "menor que 1 (ex: 0,5 = 2 ações viram 1).")
                elif action == "bonus" and factor <= 1.0:
                    errs["factor"] = ("Bonificação entrega ações novas — fator "
                                      "maior que 1 (10% → 1,1).")
                else:
                    out["factor"] = factor
                # [v1.22.4] Corp rows carry quantity/price/fees = 0 —
                # nothing was traded; the numbers make the row
                # self-describing (the form shows them locked at 0).
                out["quantity"] = 0.0
                out["price"] = 0.0
                out["fees"] = 0.0
            # date/note shared below — corp rows carry no money fields.
        else:
            q = _num(body.get("quantity"))
            if q is None or q <= 0 or q > 1e12:
                errs["quantity"] = "Quantidade deve ser um número maior que zero."
            else:
                out["quantity"] = q

            p = _num(body.get("price"))
            # [v1.21 fix 1] price 0 is a bonificação — valid for BUYS; only
            # negative (or absurd) prices are rejected.
            # [v1.22] …but a SELL at R$ 0,00 books the whole position cost
            # as a phantom realized loss (one blank price field away).
            # [v1.28.5] …EXCEPT the worthless-rights expiry: when the
            # position's PM at that point is R$ 0,00 (direitos de
            # subscrição recebidos de graça), a venda a R$ 0,00 books
            # exactly zero and removes the position — the honest way to
            # register "venceu sem valor". The replay probe below checks
            # the position state at the tx's own point in the timeline.
            if p is None or p < 0 or p > 1e9:
                errs["price"] = ("Preço não pode ser negativo — use 0 para "
                                 "bonificação (sem custo).")
            elif p == 0 and ttype == "sell":
                # The probe must slot into the timeline EXACTLY where
                # the real tx would land: update carries the original
                # created_at/seq (the merged body has them); create
                # takes the next seq + now (the same stamp create_tx
                # would write — without them the probe sorted before
                # the same-date txs and read a stale position).
                _seq = body.get("seq") if isinstance(body.get("seq"), int) \
                    else self._next_seq(store)
                probe = {
                    "id": str(body.get("id") or "__cand__"),
                    "type": "sell", "ticker": ticker, "price": 0.0,
                    "account_id": out.get("account_id")
                        or str(body.get("account_id") or ""),
                    "date": str(body.get("date") or ""),
                    "quantity": _num(body.get("quantity")) or 0.0,
                    "fees": _num(body.get("fees")) or 0.0,
                    "created_at": str(body.get("created_at") or "")
                        or (date.today().isoformat() + "T"
                            + time.strftime("%H:%M:%S")),
                    "seq": _seq,
                }
                why = self._zero_sell_error(store, probe)
                if why:
                    errs["price"] = why
                else:
                    out["price"] = 0.0
            else:
                out["price"] = p

            # [v1.22.1] A PRESENT-but-unparseable fees value errors like
            # quantity/price — it used to fall into the absent-fees default
            # and silently book R$ 0,00 (NaN string → None → 0.0; caught by
            # the regression suite). Absent/blank keeps meaning "no fees".
            raw_fees = body.get("fees")
            fees = _num(raw_fees)
            if raw_fees is None or (isinstance(raw_fees, str)
                                    and not raw_fees.strip()):
                fees = 0.0
            elif fees is None:
                errs["fees"] = "Taxas devem ser um número maior ou igual a zero."
            if "fees" not in errs:
                if fees < 0 or fees > 1e9:
                    errs["fees"] = "Taxas não podem ser negativas."
                else:
                    out["fees"] = fees

        d = str(body.get("date") or "").strip()
        if not _ISO_DATE_RE.match(d):
            errs["date"] = "Data inválida — use o formato AAAA-MM-DD."
        else:
            try:
                if date.fromisoformat(d) > date.today():
                    errs["date"] = "A data não pode ser no futuro."
                else:
                    out["date"] = d
            except ValueError:
                errs["date"] = "Data inválida — use o formato AAAA-MM-DD."

        out["note"] = str(body.get("note") or "").strip()[:200]
        return out, errs

    def _zero_sell_error(self, store: dict, cand: dict) -> str | None:
        """[v1.28.5] Replay-probe for a SELL at R$ 0,00.

        Valid ONLY as the worthless-rights expiry: the position at the
        candidate's own point in the timeline must cover the quantity
        (no short) with a R$ 0,00 PM (no cost basis → zero realized,
        the position just vanishes). Anything else is the v1.22 guard
        again: a zero sell on a costful position books the whole cost
        as a phantom loss. The probe rides _ticker_ladder (the engine's
        own per-tx walk — never a forked numeric): the candidate gets a
        sentinel id, slots into the account's timeline by the standard
        order key, and its row's post-state tells the verdict.
        """
        acc = str(cand.get("account_id") or "")
        tk = str(cand.get("ticker") or "")
        txs = [t for t in store.get("txs") or []
               if t.get("account_id") == acc and t.get("id") != cand.get("id")]
        txs.append(cand)
        try:
            for row in self._ticker_ladder(txs, tk):
                if row.get("id") == cand.get("id"):
                    if (row.get("run_qty") or 0.0) < -1e-9:
                        return ("Venda a R$ 0,00 não pode abrir posição "
                                "negativa — a quantidade excede a posição "
                                "do ticker na data.")
                    if (row.get("run_pm") or 0.0) > 1e-9:
                        return ("Venda a R$ 0,00 só é válida quando o "
                                "preço médio é R$ 0,00 (direitos de "
                                "subscrição vencidos sem valor) — nesta "
                                "data a posição tem custo, e a venda "
                                "zerada registraria todo ele como perda "
                                "fantasma. Use o preço real de venda.")
                    return None
        except Exception:  # noqa: BLE001 — probe must never 500 the save
            pass
        return ("Venda a R$ 0,00: não foi possível validar a posição do "
                "ticker nesta data — informe o preço real de venda.")

    def _push_undo(self, kind: str, label: str, restore: dict) -> str:
        """[v1.22.3] Register a restorable mutation (caller holds the
        lock, the mutation is already saved). Returns the undo token.

        The stack is session-scoped memory (cap _MAX_UNDO): the undo
        TOAST lives seconds — anything longer belongs to the persisted
        nota registry or the .bak file. Restore payloads are plain data
        the undo() method switches on.
        """
        token = uuid.uuid4().hex[:12]
        self._undo_stack[token] = {"kind": kind, "label": label,
                                   "restore": restore}
        self._undo_order.append(token)
        while len(self._undo_order) > _MAX_UNDO:
            old = self._undo_order.pop(0)
            self._undo_stack.pop(old, None)
        return token

    def undo_mutation(self, token: str) -> dict:
        """[v1.22.3] One-shot undo of the last mutation (undo toast).

        Supported: delete_tx (re-insert with the SAME id/seq — nota
        registry links stay valid), update_tx (restore the previous
        fields), create_tx (remove it). Undo is NOT itself undoable.
        """
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            entry = self._undo_stack.pop(token, None)
            if entry is None:
                return {"ok": False,
                        "_error": "Desfazer indisponível — a ação expirou "
                                  "(o servidor reiniciou ou outra ação "
                                  "a substituiu).", "status": 404}
            if token in self._undo_order:
                self._undo_order.remove(token)
            data = entry["restore"]
            try:
                if entry["kind"] == "delete_tx":
                    # Re-insert at the original seq position (insertion
                    # order = seq order — a stable sort restores it).
                    self._store["txs"].append(dict(data["tx"]))
                    self._store["txs"].sort(
                        key=lambda t: (t.get("seq") or 0))
                    self._ensure_ticker_meta(self._store,
                                             data["tx"]["ticker"])
                    self._save()
                elif entry["kind"] == "update_tx":
                    tx = next((t for t in self._store["txs"]
                               if t.get("id") == data["id"]), None)
                    if tx is None:
                        return {"ok": False, "_error":
                                "Transação não encontrada — nada a desfazer.",
                                "status": 404}
                    tx.update(data["before"])
                    self._save()
                elif entry["kind"] == "create_tx":
                    before = len(self._store["txs"])
                    self._store["txs"] = [t for t in self._store["txs"]
                                          if t.get("id") != data["id"]]
                    if len(self._store["txs"]) == before:
                        return {"ok": False, "_error":
                                "Transação não encontrada — nada a desfazer.",
                                "status": 404}
                    self._save()
                # [v2.0.9] The fund-movement trio rides the same undo
                # (aportes/retiradas get the same seconds-long toast).
                elif entry["kind"] in ("create_fund", "update_fund",
                                       "delete_fund"):
                    self.undo_mutation_fund(entry["kind"], data)
                else:
                    return {"ok": False, "_error": "Ação não desfazível.",
                            "status": 400}
            except PortfolioStoreError as e:
                return {"ok": False, "_error": str(e), "status": 503}
        self._syslog("info", f"desfeito: {entry['label']}")
        out: dict[str, Any] = {"ok": True, "label": entry["label"]}
        shorts = self._short_flags(self._store)
        warnings = self._short_warnings(shorts)
        if warnings:
            out["warnings"] = warnings
        return out

    def create_tx(self, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fields, errs = self._validate_tx(self._store, body)
            if errs:
                return {"ok": False, "errors": errs}
            tx = {"id": _new_id(), "seq": self._next_seq(self._store),
                  "created_at": date.today().isoformat() +
                   "T" + time.strftime("%H:%M:%S"), **fields}
            self._store["txs"].append(tx)
            self._ensure_ticker_meta(self._store, tx["ticker"])
            # [v1.28.5] An inplit also introduces the NEW ticker to
            # the metadata map (name/sector fetch) — the position lands
            # there the moment this tx exists.
            if tx.get("type") == "corp" and tx.get("action") == "inplit" \
                    and tx.get("new_ticker"):
                self._ensure_ticker_meta(self._store, tx["new_ticker"])
            self._save()
            # [v1.22.3] Undo toast — removing what was just created.
            label = self._tx_label(tx)
            token = self._push_undo("create_tx", label, {"id": tx["id"]})
        self._syslog("info", self._tx_log(tx, "registrada"))
        return {"ok": True, "tx": tx, "undo_token": token,
                "undo_label": label}

    @staticmethod
    def _tx_label(tx: dict) -> str:
        """[v1.22.3] Short PT-BR label for the undo toast."""
        if tx.get("type") == "corp":
            names = {"split": "desdobramento", "group": "grupamento",
                     "bonus": "bonificação",
                     # [v1.28.5] the two new corp actions
                     "inplit": "inplit", "rights": "direitos"}
            if tx.get("action") == "rights":
                return (f"direitos de subscrição: {_qty(tx['quantity'])} "
                        f"{tx['ticker']} ({_fmt_date(tx.get('date'))})")
            if tx.get("action") == "inplit":
                return (f"inplit {_factor_br(tx.get('factor') or 0.0)} "
                        f"{tx['ticker']} → {tx.get('new_ticker')} "
                        f"({_fmt_date(tx.get('date'))})")
            return (f"{names.get(tx.get('action'), 'evento')} "
                    f"{_factor_br(tx.get('factor') or 0.0)} {tx['ticker']} "
                    f"({_fmt_date(tx.get('date'))})")
        verb = "compra" if tx.get("type") == "buy" else "venda"
        return (f"{verb} de {_qty(tx['quantity'])} {tx['ticker']} "
                f"({_fmt_date(tx.get('date'))})")

    @staticmethod
    def _tx_log(tx: dict, verb: str) -> str:
        """[v1.22.3] syslog line for any tx type."""
        if tx.get("type") == "corp":
            if tx.get("action") == "rights":
                return (f"direitos de subscrição {verb}: "
                        f"{_qty(tx['quantity'])} {tx['ticker']} "
                        f"({_fmt_date(tx.get('date'))})")
            if tx.get("action") == "inplit":
                return (f"inplit {verb}: {tx['ticker']} → "
                        f"{tx.get('new_ticker')} "
                        f"{_factor_br(tx.get('factor') or 0.0)} "
                        f"({_fmt_date(tx.get('date'))})")
            return f"evento corporativo {verb}: {tx['ticker']} " \
                   f"{_factor_br(tx.get('factor') or 0.0)} " \
                   f"({_fmt_date(tx.get('date'))})"
        head = "compra" if tx.get("type") == "buy" else "venda"
        return (f"{head} {verb}: {_qty(tx['quantity'])} {tx['ticker']} "
                f"@ {_px(tx['price'])}"
                + (" (bonificação)" if not tx.get("price") else ""))

    def update_tx(self, tx_id: str, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            tx = next((t for t in self._store["txs"]
                       if t.get("id") == tx_id), None)
            if tx is None:
                return {"ok": False, "_error": "Transação não encontrada."}
            before = dict(tx)                 # [v1.22.3] undo snapshot
            merged = dict(tx)
            merged.update({k: v for k, v in body.items()
                           if k in ("account_id", "ticker", "type",
                                    "quantity", "price", "fees", "date",
                                    "note", "action", "factor",
                                    "new_ticker")})
            # [v1.22] A tx may move between accounts of the SAME user
            # only — a cross-user move silently changes every per-user
            # sum (the tx vanishes from one user's series and appears
            # in another's, with no trace).
            new_aid = str(merged.get("account_id") or "")
            old_aid = str(tx.get("account_id") or "")
            if new_aid != old_aid:
                old_acc = self._account(self._store, old_aid)
                new_acc = self._account(self._store, new_aid)
                if old_acc and new_acc and \
                        old_acc.get("user_id") != new_acc.get("user_id"):
                    return {"ok": False, "errors": {
                        "account_id": "A conta de destino pertence a outro "
                                      "usuário — mova a transação apenas "
                                      "entre contas do mesmo usuário."}}
            shorts_before = self._short_flags(self._store)
            fields, errs = self._validate_tx(self._store, merged)
            if errs:
                return {"ok": False, "errors": errs}
            merged.update(fields)
            # [v1.28.5] Corp-key sanitation: each action owns its own
            # key set (rights → quantity; inplit → factor + new_ticker;
            # the rest → factor). Editing one action into another must
            # DROP the stale keys from the STORED tx too — tx.update
            # only overwrites what merged still carries, so the pops
            # happen on BOTH dicts (a rights tx with a lingering
            # new_ticker would confuse the replay reconcile). A corp
            # edited into a buy/sell drops them all.
            stale = (("factor", "new_ticker")
                     if merged.get("type") == "corp"
                     else ("action", "factor", "new_ticker"))
            tx.update(merged)
            for _k in stale:
                # absent OR blank ("") — the form posts "" for the
                # fields the current action does not use
                if _k not in merged or merged[_k] in (None, ""):
                    tx.pop(_k, None)
                    merged.pop(_k, None)
            self._ensure_ticker_meta(self._store, tx["ticker"])
            if tx.get("type") == "corp" and tx.get("action") == "inplit" \
                    and tx.get("new_ticker"):
                self._ensure_ticker_meta(self._store, tx["new_ticker"])
            self._save()
            label = self._tx_label(tx)
            token = self._push_undo(
                "update_tx", label,
                {"id": tx_id, "before": before})
            warnings = self._short_warnings(shorts_before)
        self._syslog("info", f"transação atualizada: {tx['ticker']} "
                             f"{_fmt_date(tx['date'])}")
        out: dict[str, Any] = {"ok": True, "tx": tx,
                               "undo_token": token, "undo_label": label}
        if warnings:
            out["warnings"] = warnings
        return out

    # ══════════════════════════════════════════════════════════════════
    # [v2.2.0.2] THESIS NOTES PER POSITION (the roadmap item: "a note +
    # target price per ticker in the drawer, with 'distance to target
    # %'") — the user's own investment thesis lives next to the
    # position. Storage: the store's per-ticker meta (tickers[tk]):
    #   note   — free text, ≤ 500 chars
    #   target — the thesis's own price target (R$; 0/None = unset)
    # Scope-independent by design (the thesis is about the COMPANY).
    # ══════════════════════════════════════════════════════════════════
    def set_thesis(self, body: dict) -> dict:
        """Write one ticker's thesis note + target price (the drawer's
        own ✏️). Validation PT-BR, one atomic save under the lock."""
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            tk = str(body.get("ticker") or "").strip().upper()
            if not re.match(r"^[A-Z][A-Z0-9]{3,5}\d{1,2}[A-Z]?$", tk) \
                    and not re.match(r"^[A-Z0-9]{4,8}\d{2}[A-Z]?$", tk):
                return {"ok": False, "errors": {
                    "ticker": "Ticker inválido (use o código B3)."}}
            note = str(body.get("note") or "").strip()[:500]
            target = body.get("target")
            tnum: float | None = None
            if target not in (None, "", 0, "0", "0,0"):
                try:
                    tnum = float(str(target).replace(",", "."))
                except (TypeError, ValueError):
                    return {"ok": False, "errors": {
                        "target": "Informe um número (ex.: 38,50)."}}
                if not math.isfinite(tnum) or tnum <= 0 or tnum > 1e9:
                    return {"ok": False, "errors": {
                        "target": "Valor fora dos limites."}}
            tickers = self._store.setdefault("tickers", {})
            meta = dict(tickers.get(tk) or {})
            if note:
                meta["note"] = note
            else:
                meta.pop("note", None)
            if tnum is not None:
                meta["target"] = tnum
            else:
                meta.pop("target", None)
            tickers[tk] = meta
            self._save()
        self._syslog("info", f"tese de {tk} atualizada")
        return {"ok": True, "note": note, "target": tnum}

    def delete_tx(self, tx_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            tx = next((t for t in self._store["txs"]
                       if t.get("id") == tx_id), None)
            if tx is None:
                return {"ok": False, "_error": "Transação não encontrada."}
            shorts_before = self._short_flags(self._store)
            self._store["txs"] = [t for t in self._store["txs"]
                                  if t.get("id") != tx_id]
            self._save()
            label = self._tx_label(tx)
            token = self._push_undo(
                "delete_tx", label, {"tx": dict(tx)})
            warnings = self._short_warnings(shorts_before)
        self._syslog("info", f"transação excluída: {tx['ticker']} "
                             f"{_fmt_date(tx['date'])}")
        out: dict[str, Any] = {"ok": True, "undo_token": token,
                               "undo_label": label}
        if warnings:
            out["warnings"] = warnings
        return out

    # ════════════════════════════════════════════════════════════════════════
    # [v2.0.9] Fund movements — aportes/retiradas per account (the
    # total-return round's cash leg). The tx CRUD's own pattern:
    # validation under the lock, one atomic _save, undo toast + syslog.
    # A movement = {id, seq, created_at, account_id, date, kind:
    # deposit|withdraw, amount > 0, note?} — the cash ledger
    # (portfolio_perf.cash_ledger) joins them with buys/sells and the
    # payment-dated proventos into the Saldo de caixa + TWR/XIRR total.
    # ════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _fund_label(f: dict) -> str:
        """[v2.0.9] Short PT-BR label for the undo toast + syslog."""
        verb = "aporte" if f.get("kind") == "deposit" else "retirada"
        return f"{verb} de {_brl_auto(f.get('amount'))} ({_fmt_date(f.get('date'))})"

    def _validate_fund(self, store: dict, body: dict
                       ) -> tuple[dict, dict[str, str]]:
        """Fields + errors for one fund movement (the _validate_tx
        pattern: everything PT-BR, account must exist, amount > 0)."""
        errs: dict[str, str] = {}
        account_id = str(body.get("account_id") or "").strip()
        account = self._account(store, account_id)
        if account is None:
            errs["account_id"] = "Conta não encontrada."
        d = str(body.get("date") or "").strip()
        if not _ISO_DATE_RE.match(d):
            errs["date"] = "Data inválida (use AAAA-MM-DD)."
        elif d > _now_iso()[:10]:
            errs["date"] = "A data não pode ser futura."
        kind = body.get("kind")
        if kind not in ("deposit", "withdraw"):
            errs["kind"] = "Tipo inválido (aporte ou retirada)."
        amount = _num(body.get("amount"))
        if amount is None or not math.isfinite(amount) or amount <= 0:
            errs["amount"] = "Informe um valor maior que zero."
        elif amount > 1e12:
            errs["amount"] = "Valor fora dos limites."
        note = str(body.get("note") or "").strip()[:120]
        fields = {"account_id": account_id, "date": d,
                  "kind": kind, "amount": float(amount or 0.0),
                  "note": note}
        return fields, errs

    def create_fund(self, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fields, errs = self._validate_fund(self._store, body)
            if errs:
                return {"ok": False, "errors": errs}
            fund = {"id": _new_id(), "seq": self._next_seq(self._store),
                    "created_at": date.today().isoformat()
                    + "T" + time.strftime("%H:%M:%S"), **fields}
            self._store["funds"].append(fund)
            self._save()
            label = self._fund_label(fund)
            token = self._push_undo("create_fund", label, {"id": fund["id"]})
        self._syslog("info", f"movimentação registrada: {label}")
        return {"ok": True, "fund": fund, "undo_token": token,
                "undo_label": label}

    def update_fund(self, fund_id: str, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fund = next((f for f in self._store["funds"]
                         if f.get("id") == fund_id), None)
            if fund is None:
                return {"ok": False, "_error": "Movimentação não encontrada."}
            before = dict(fund)
            merged = dict(fund)
            merged.update({k: v for k, v in body.items()
                           if k in ("account_id", "date", "kind",
                                    "amount", "note")})
            fields, errs = self._validate_fund(self._store, merged)
            if errs:
                return {"ok": False, "errors": errs}
            fund.update(fields)
            self._save()
            label = self._fund_label(fund)
            token = self._push_undo("update_fund", label, {"fund": before})
        self._syslog("info", f"movimentação editada: {label}")
        return {"ok": True, "fund": fund, "undo_token": token,
                "undo_label": label}

    def delete_fund(self, fund_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fund = next((f for f in self._store["funds"]
                         if f.get("id") == fund_id), None)
            if fund is None:
                return {"ok": False, "_error": "Movimentação não encontrada."}
            self._store["funds"] = [f for f in self._store["funds"]
                                    if f.get("id") != fund_id]
            self._save()
            label = self._fund_label(fund)
            token = self._push_undo("delete_fund", label, {"fund": dict(fund)})
        self._syslog("info", f"movimentação excluída: {label}")
        return {"ok": True, "undo_token": token, "undo_label": label}

    def undo_mutation_fund(self, kind: str, restore: dict) -> None:
        """[v2.0.9] The undo RESTORE body for fund mutations — called
        BY undo_mutation with the lock already held (the same
        discipline the tx branches ride inline; never re-lock a plain
        Lock)."""
        if kind == "create_fund":
            self._store["funds"] = [f for f in self._store["funds"]
                                    if f.get("id") != restore.get("id")]
        elif kind == "delete_fund":
            self._store["funds"].append(dict(restore.get("fund") or {}))
        elif kind == "update_fund":
            for f in self._store["funds"]:
                if f.get("id") == (restore.get("fund") or {}).get("id"):
                    f.update(restore["fund"])
                    break
        self._save()

    # ════════════════════════════════════════════════════════════════════════
    # [v2.0.10] 🔁 Recurrences — monthly Movimentações / Transações that
    # materialize themselves on their day (the user's ask: "add option to
    # monthly add/withdraw funds automaticly with ➕ Movimentação at some
    # specific or repeat dates" + the same for ➕ Transação "at the current
    # price at the time").
    #
    # A recurrence is a RULE, not a tx: the store keeps it under
    # "recurrences" and the materializer (run_recurrences) writes the
    # actual tx/fund rows on each due occurrence — dated the OCCURRENCE
    # day, so opening the app days late still books every month at its
    # own date. The trigger points: every portfolio read (page load),
    # app boot, and the hourly daemon thread (portfolio_recurrence_loop
    # in app.py) — one run per due day, no matter who finds it first.
    # ════════════════════════════════════════════════════════════════════════

    def _validate_recurrence(self, store: dict, body: dict
                             ) -> tuple[dict, dict[str, str]]:
        """Fields + errors for one recurrence rule (the _validate_tx
        pattern). kind: 'fund' (Movimentação) or 'tx' (Transação)."""
        errs: dict[str, str] = {}
        out: dict[str, Any] = {}

        account = self._account(store, str(body.get("account_id") or ""))
        if account is None:
            errs["account_id"] = "Selecione uma conta válida."
        else:
            out["account_id"] = account["id"]

        kind = str(body.get("kind") or "").strip().lower()
        if kind not in ("fund", "tx"):
            errs["kind"] = "Tipo inválido (movimentação ou transação)."
        else:
            out["kind"] = kind

        if kind == "fund":
            fkind = str(body.get("fund_kind") or "").strip().lower()
            if fkind not in ("deposit", "withdraw"):
                errs["fund_kind"] = "Tipo inválido (aporte ou retirada)."
            else:
                out["fund_kind"] = fkind
            amount = _num(body.get("amount"))
            if amount is None or not math.isfinite(amount) or amount <= 0:
                errs["amount"] = "Informe um valor maior que zero."
            elif amount > 1e12:
                errs["amount"] = "Valor fora dos limites."
            else:
                out["amount"] = float(amount)
        elif kind == "tx":
            ticker = str(body.get("ticker") or "").strip().upper()
            if not _TICKER_RE.match(ticker):
                errs["ticker"] = ("Ticker inválido — use o padrão B3 "
                                  "(ex: POMO4, PETR4, BOVA11).")
            else:
                out["ticker"] = ticker
            ttype = str(body.get("tx_type") or "").strip().lower()
            if ttype not in ("buy", "sell"):
                errs["tx_type"] = "Tipo deve ser compra ou venda."
            else:
                out["tx_type"] = ttype
            q = _num(body.get("quantity"))
            if q is None or q <= 0 or q > _QTY_MAX:
                errs["quantity"] = "Quantidade deve ser um número maior que zero."
            else:
                out["quantity"] = q
            # [v2.0.10] price_mode: 'market' books the CURRENT price when
            # the occurrence fires (the user's "at the current price at
            # the time"); 'fixed' books the rule's own price.
            pmode = str(body.get("price_mode") or "market").strip().lower()
            if pmode not in ("market", "fixed"):
                errs["price_mode"] = "Preço deve ser 'mercado' ou 'fixo'."
            else:
                out["price_mode"] = pmode
                if pmode == "fixed":
                    p = _num(body.get("price"))
                    if p is None or p <= 0 or p > _PX_MAX:
                        errs["price"] = ("Informe o preço fixo (maior que "
                                         "zero).")
                    else:
                        out["price"] = float(p)
                else:
                    out["price"] = None
            fees = _num(body.get("fees"))
            if fees is None:
                fees = 0.0
            # [v2.0.11] the unreachable second ``fees is None`` is gone
            # (mistral O5a — the dead check misled every future reader).
            if fees < 0 or fees > _PX_MAX:
                errs["fees"] = "Taxas devem ser um número maior ou igual a zero."
            else:
                out["fees"] = float(fees)

        dom = body.get("day_of_month")
        if isinstance(dom, str) and dom.strip():
            dom = _num(dom)
        if dom is None or not isinstance(dom, (int, float)) \
                or isinstance(dom, bool) or int(dom) != dom \
                or int(dom) < 0 or int(dom) > 31:
            # [v2.0.11] the honest clamp semantics (mistral O4): only 0
            # (and 31) always lands on the LAST day — 29/30 fall back
            # only on the months that don't have them.
            errs["day_of_month"] = ("Dia do mês deve ser 1–28; 0 = sempre "
                                    "no último dia do mês; 29–31 caem no "
                                    "último dia dos meses mais curtos.")
        else:
            out["day_of_month"] = int(dom)

        start = str(body.get("start_date") or "").strip()
        if not _ISO_DATE_RE.match(start):
            errs["start_date"] = "Data inicial inválida (use AAAA-MM-DD)."
        else:
            out["start_date"] = start
        end = str(body.get("end_date") or "").strip()
        if end:
            if not _ISO_DATE_RE.match(end):
                errs["end_date"] = "Data final inválida (use AAAA-MM-DD)."
            elif end < start:
                errs["end_date"] = "A data final deve vir depois da inicial."
            else:
                out["end_date"] = end
        else:
            out["end_date"] = None

        # [v2.1.8] business_day — the dia-útil rule (the user's pick:
        # "an occurrence landing on a weekend/holiday books at the next
        # B3 session's close"): when on, the materializer shifts an
        # occurrence that lands on a non-session day to the NEXT pregão
        # and books it at that session's close (see run_recurrences).
        out["business_day"] = bool(body.get("business_day", False))
        out["enabled"] = bool(body.get("enabled", True))
        out["note"] = str(body.get("note") or "").strip()[:200]
        return out, errs

    @staticmethod
    def _recurrence_label(store: dict, r: dict) -> str:
        """Short PT-BR label for toasts/logs (the _tx_label pattern)."""
        account = next((a for a in store.get("accounts", [])
                         if a.get("id") == r.get("account_id")), None)
        where = (account or {}).get("name") or "conta"
        dom = r.get("day_of_month") or 0
        when = "todo dia " + (str(dom) if dom else "último") + " do mês"
        if r.get("business_day"):
            when += " (→ próximo pregão)"
        if r.get("kind") == "fund":
            what = ("aporte de " + _px(r.get("amount"))
                    if r.get("fund_kind") == "deposit"
                    else "retirada de " + _px(r.get("amount")))
        else:
            verb = "compra" if r.get("tx_type") == "buy" else "venda"
            what = (verb + " de " + _qty(r.get("quantity") or 0.0)
                    + " " + (r.get("ticker") or ""))
        return f"{what} · {where} · {when}"

    @staticmethod
    def _occurrence_date(year: int, month: int, day_of_month: int) -> date:
        """The rule's date in (year, month) — 0/29/30/31 clamp to the
        month's LAST day (todo dia 31 = every month, short or long)."""
        last = calendar.monthrange(year, month)[1]
        return date(year, month, min(day_of_month, last) if day_of_month
                    else last)

    def _next_occurrence(self, r: dict, after: date) -> date | None:
        """The first occurrence strictly AFTER ``after`` (None = done:
        past end_date). A cheap calendar walk — at most ~13 steps."""
        end = (date.fromisoformat(r["end_date"])
               if r.get("end_date") else None)
        y, m = after.year, after.month
        for _ in range(14):
            occ = self._occurrence_date(y, m, r["day_of_month"])
            if occ > after:
                if end is not None and occ > end:
                    return None
                return occ
            m += 1
            if m > 12:
                m, y = 1, y + 1
        return None

    def _recurrence_public(self, store: dict, r: dict) -> dict:
        """The API/Agenda row for one rule (id, next occurrence, label).

        [v2.0.11] ``today`` is derived here (the old parameter was
        never used — mistral O5b) and the row gains two fields: the
        BR-formatted ``last_done`` (mistral's #1 — the user confirms a
        booking actually landed instead of trusting "Próxima" alone)
        and ``stalled`` — an ENABLED rule whose next date is in the
        PAST means the materializer could not book it (a market-price
        occurrence with no close yet): the Agenda renders it as
        "⚠️ aguardando o preço" instead of a silent "▶️ Ativo" forever
        (mistral O3)."""
        _today = date.today()
        try:
            last_done = (date.fromisoformat(r["last_done"])
                         if r.get("last_done") else None)
        except ValueError:
            last_done = None
        try:
            start = date.fromisoformat(r["start_date"])
        except ValueError:
            start = _today
        nxt = self._next_occurrence(r, last_done or (start - timedelta(days=1)))
        account = next((a for a in store.get("accounts", [])
                        if a.get("id") == r.get("account_id")), None)
        return {
            "id": r.get("id"),
            "kind": r.get("kind"),
            "account_id": r.get("account_id"),
            "account": (account or {}).get("name") or "—",
            "fund_kind": r.get("fund_kind"),
            "amount": r.get("amount"),
            "ticker": r.get("ticker"),
            "tx_type": r.get("tx_type"),
            "quantity": r.get("quantity"),
            "price_mode": r.get("price_mode"),
            "price": r.get("price"),
            "fees": r.get("fees"),
            "day_of_month": r.get("day_of_month"),
            "start_date": r.get("start_date"),
            "end_date": r.get("end_date"),
            "business_day": bool(r.get("business_day")),
            "enabled": bool(r.get("enabled", True)),
            "note": r.get("note") or "",
            "last_done": r.get("last_done") or "",
            "last_done_br": (_fmt_date(r.get("last_done"))
                             if r.get("last_done") else None),
            "next_date": (nxt.isoformat() if nxt else ""),
            # BR-formatted cells for the UI (the agenda row pattern).
            # [v2.1.8] a dia-útil rule names the PREGÃO that will book it
            "next_br": (self._display_occ(r, nxt) if nxt else "—"),
            "amount_br": (_brl2(r.get("amount"))
                          if isinstance(r.get("amount"), (int, float)) else None),
            "price_br": (_px(r.get("price"))
                         if isinstance(r.get("price"), (int, float)) else None),
            "quantity_br": (_qty(r.get("quantity") or 0.0)
                            if r.get("kind") == "tx" else None),
            "end_br": (_fmt_date(r.get("end_date"))
                       if r.get("end_date") else None),
            "day_label": ("todo dia " + (str(r.get("day_of_month"))
                          if r.get("day_of_month") else "último")
                          + " do mês"
                          + (" · próximo pregão"
                             if r.get("business_day") else "")),
            "active": bool(r.get("enabled", True)) and nxt is not None,
            "stalled": bool(bool(r.get("enabled", True)) and nxt is not None
                             and nxt < _today),
        }

    def recurrences_public(self) -> list[dict]:
        """Every rule (public rows) — the Agenda's 🔁 block + manage."""
        store = self._snapshot()
        return [self._recurrence_public(store, r)
                for r in store.get("recurrences", [])]

    @staticmethod
    def _display_occ(rule: dict, occ: date) -> str:
        """[v2.1.8] The occurrence's DISPLAY date — a dia-útil rule names
        the PREGÃO that will book it: the next known session when the
        calendar can see it ("(pregão)" marks the shift); the raw date
        + "→ pregão" when the calendar can't see that far ahead (the
        booking itself still waits for the real session)."""
        if not rule.get("business_day"):
            return occ.strftime("%d/%m/%Y")
        try:
            from skills.b3.price.engines import next_session_on_or_after
            sess = next_session_on_or_after(occ.isoformat())
        except Exception:
            sess = None
        if sess:
            if sess == occ.isoformat():
                return occ.strftime("%d/%m/%Y")
            return date.fromisoformat(sess).strftime("%d/%m/%Y") + " (pregão)"
        return occ.strftime("%d/%m/%Y") + " → pregão"

    def create_recurrence(self, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fields, errs = self._validate_recurrence(self._store, body)
            if errs:
                return {"ok": False, "errors": errs}
            rule = {"id": _new_id(),
                    "created_at": _now_iso(),
                    "last_done": "", **fields}
            self._store["recurrences"].append(rule)
            self._save()
            label = self._recurrence_label(self._store, rule)
            # [v2.0.11] The dry-run twin (mistral's #3): the first two
            # occurrence dates ride the response — the toast can say
            # "próximas: 15/12, 15/01" so a wrong day is caught at
            # CREATION time, when fixing it is free.
            nxt_dates: list[str] = []
            _after = (date.fromisoformat(fields["start_date"])
                      - timedelta(days=1))
            for _ in range(2):
                _occ = self._next_occurrence(rule, _after)
                if _occ is None:
                    break
                nxt_dates.append(self._display_occ(rule, _occ))
                _after = _occ
        self._syslog("info", f"agendamento criado: {label}")
        return {"ok": True, "recurrence": label,
                "next_dates": nxt_dates}

    def update_recurrence(self, rule_id: str, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            rule = next((r for r in self._store["recurrences"]
                         if r.get("id") == rule_id), None)
            if rule is None:
                return {"ok": False, "_error": "Agendamento não encontrado."}
            merged = dict(rule)
            # last_done survives an edit EXCEPT when the schedule moved
            # back in time (the user edited the start/day to re-fire).
            for k, v in body.items():
                if k in ("account_id", "kind", "fund_kind", "amount",
                         "ticker", "tx_type", "quantity", "price_mode",
                         "price", "fees", "day_of_month", "start_date",
                         "end_date", "business_day", "enabled", "note"):
                    merged[k] = v
            fields, errs = self._validate_recurrence(self._store, merged)
            if errs:
                return {"ok": False, "errors": errs}
            if merged.get("start_date", "") > rule.get("last_done", ""):
                fields["last_done"] = ""
            else:
                fields["last_done"] = rule.get("last_done", "")
            rule.update(fields)
            self._save()
            label = self._recurrence_label(self._store, rule)
        self._syslog("info", f"agendamento editado: {label}")
        return {"ok": True, "recurrence": label}

    def delete_recurrence(self, rule_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            rule = next((r for r in self._store["recurrences"]
                         if r.get("id") == rule_id), None)
            if rule is None:
                return {"ok": False, "_error": "Agendamento não encontrado."}
            self._store["recurrences"] = [r for r in
                                          self._store["recurrences"]
                                          if r.get("id") != rule_id]
            self._save()
            label = self._recurrence_label(self._store, rule)
        self._syslog("info", f"agendamento excluído: {label}")
        return {"ok": True}

    def _price_at(self, ticker: str, day_iso: str) -> tuple[float, str] | None:
        """(price, source) for ``ticker`` at ``day_iso`` — the live quote
        map when the day is TODAY (the user's "current price at the
        time"), else the last cotahist close ≤ the day."""
        try:
            day = date.fromisoformat(day_iso)
        except ValueError:
            return None
        if day >= date.today():
            self._refresh_quotes({ticker})
            q = self._quote(ticker) or {}
            # [v2.0.10] the quote rows carry "close" (the quotes_for
            # contract — position_detail reads the same key).
            price = q.get("close") or q.get("price")
            if price and price > 0:
                return (float(price), "cotação")
        # cotahist: the last close ON or BEFORE the day (weekends/holidays
        # carry no bar — the previous close is the honest price).
        # [v2.0.11] ONE indexed DESC lookup, not a fixed 12-day window
        # (openai 1.11): a ticker suspended for more than 12 sessions
        # used to return None here, so a market-price recurrence for it
        # retried forever and never advanced last_done — the last
        # close ≤ the date is what "mercado na data" always meant.
        try:
            from skills.b3.price.engines import last_close_on_or_before
            hit = last_close_on_or_before(ticker, day_iso)
            if hit:
                return (float(hit["close"]), "cotahist")
        except Exception:
            pass
        return None

    def price_for_date(self, ticker: str, day_iso: str) -> dict:
        """The ➕ Transação form's price lookup (ticker + date → price)."""
        ticker = str(ticker or "").strip().upper()
        if not _TICKER_RE.match(ticker):
            return {"ok": False, "_error": "Ticker inválido."}
        hit = self._price_at(ticker, day_iso)
        if not hit:
            return {"ok": True, "ticker": ticker, "date": day_iso,
                    "price": None, "source": None}
        out = {"ok": True, "ticker": ticker, "date": day_iso,
               "price": hit[0], "source": hit[1]}
        # [v2.2.0] the company header's LIVE overlay (the roadmap
        # item: "a company's page reads the same 'now' the carteira
        # does"): a today-read through the quote machinery may still
        # be the synced close when the LIVE chain is stale/closed —
        # the quote row's own `live` flag says which, and the client
        # needs it to paint the 🟢 honestly.
        if hit[1] == "cotação":
            q = self._quote(ticker) or {}
            if q.get("live"):
                out["live"] = True
        return out

    # [v2.0.12] The within-day booking order — mirrors _MOV_ORDER in
    # portfolio_perf.cash_ledger (deposit → sell → buy → withdraw): the
    # day's APORTE lands before the trades it funds, a sell's proceeds
    # land before a same-day buy, the retirada lands after the day's
    # buys. The ledger walk already reorders the CASH math; this makes
    # the STORE's seq order agree with it (the user's ask: "before
    # doing this operation, adding scheduled funds should be first on
    # the order" — a same-day scheduled aporte books BEFORE the
    # same-day scheduled buy it funds, in both seq and cash).
    _REC_KORDER = {"deposit": 0, "sell": 1, "buy": 2, "withdraw": 3}

    def run_recurrences(self, today: date | None = None) -> int:
        """Materialize every due occurrence (idempotent — one per day).

        Called from the portfolio reads (page loads), app boot and the
        hourly daemon. For each enabled rule, every occurrence from
        (last_done, today] becomes a real tx/fund row dated its own
        day (the missed-days backfill: the webui need not run on the
        day itself — a late open walks every unbooked occurrence and
        books each at its OWN date); the rule's last_done advances so
        a second run in the same day is a no-op. A 'market' occurrence
        with no price available retries on the next run (last_done
        stays put for that day). Returns the number of rows
        materialized.

        [v2.0.12] THE GLOBAL SWEEP (the user's ask): the occurrences
        of ALL rules are collected first, then materialized in ONE
        chronological sweep — (date, kind order) — so a same-day
        aporte lands BEFORE the same-day buy it funds (the walk in
        _MOV_ORDER already reorders the cash math; the seq order now
        agrees with it, and the Transações/Movimentações tables read
        deposit → sell → buy → retirada within every day).
        """
        today = today or date.today()
        made = 0
        with self._lock:
            self._maybe_reload()
            if self._load_error:
                return 0
            rules = [r for r in self._store.get("recurrences", [])
                     if r.get("enabled", True)]
            # 1) COLLECT every due occurrence per rule. [v2.0.11]
            # PER-RULE isolation (openai 1.6): every date the
            # materializer parses rides the try — a hand-edited
            # end_date like "2026-02-31" costs only its own rule.
            sweep: list[tuple[date, int, int, dict]] = []
            for ri, rule in enumerate(rules):
                try:
                    after = (date.fromisoformat(rule["last_done"])
                             if rule.get("last_done") else
                             date.fromisoformat(rule["start_date"])
                             - timedelta(days=1))
                except ValueError:
                    continue               # hand-edited bad dates — skip
                try:
                    end = (date.fromisoformat(rule["end_date"])
                           if rule.get("end_date") else None)
                except ValueError:
                    continue               # bad end_date — this rule only
                for _ in range(400):       # bounded: ~33 years of months
                    occ = self._next_occurrence(rule, after)
                    if occ is None or occ > today:
                        break
                    # [v2.0.12] (occ, kind order, rule idx, rule): the
                    # sort below reads date + kind order; the rule idx
                    # keeps a stable per-rule order inside a day.
                    kind = ((rule.get("fund_kind") or "")
                            if rule.get("kind") == "fund"
                            else (rule.get("tx_type") or ""))
                    sweep.append((occ, self._REC_KORDER.get(kind, 9),
                                  ri, rule))
                    after = occ
            # 2) ONE chronological sweep — date, then the within-day
            # kind order (aporte → venda → compra → retirada).
            sweep.sort(key=lambda s: (s[0], s[1], s[2]))
            # 3) BOOK in sweep order. A rule that stalls (account
            # deleted / market price not out yet) stops for THIS run
            # and retries on the next one — its later sweep entries
            # are skipped, last_done stays at its last booked day.
            stalled: set[int] = set()
            for occ, _kind_order, ri, rule in sweep:
                if ri in stalled:
                    continue
                account = self._account(self._store,
                                        rule.get("account_id") or "")
                if account is None:
                    stalled.add(ri)        # account deleted — rule stops
                    continue
                # [v2.1.8] THE DIA-ÚTIL SHIFT — an occurrence of a
                # business_day rule that lands on a weekend/holiday
                # books at the NEXT B3 session, at that session's own
                # close. The session only exists once cotahist carries
                # it: a Saturday occurrence WAITS for Monday's data
                # (the same "aguardando" stall a market price owns —
                # last_done stays put, the next run retries). No
                # session calendar at all (an empty cotahist) degrades
                # to the RAW day (the pre-v2.1.8 behavior — the
                # form's hint says so).
                book_date = occ
                if rule.get("business_day"):
                    try:
                        from skills.b3.price.engines import (
                            next_session_on_or_after as _next_sess,
                            sessions_available as _sess_ok,
                        )
                        _sess = _next_sess(occ.isoformat())
                    except Exception:
                        _sess = None
                        _sess_ok = lambda: False  # noqa: E731
                    if _sess:
                        if _sess != occ.isoformat():
                            book_date = date.fromisoformat(_sess)
                        if book_date > today:
                            # the session hasn't closed yet — wait for it
                            stalled.add(ri)
                            continue
                    elif _sess_ok():
                        # the calendar exists but can't see a session ≥
                        # the occurrence (weekend/holiday, or the sync
                        # hasn't caught up): the occurrence waits
                        stalled.add(ri)
                        continue
                note = (rule.get("note") or "").strip()
                if rule.get("kind") == "fund":
                    fund = {"id": _new_id(),
                            "seq": self._next_seq(self._store),
                            "created_at": _now_iso(),
                            "account_id": rule["account_id"],
                            "date": book_date.isoformat(),
                            "kind": rule.get("fund_kind"),
                            "amount": float(rule.get("amount") or 0.0),
                            "note": note or "🔁 agendamento"}
                    self._store["funds"].append(fund)
                    _reconcile_fund(fund)
                    made += 1
                    self._syslog("info",
                                 "movimentação agendada registrada: "
                                 + self._fund_label(fund))
                else:
                    price = rule.get("price")
                    source = "preço fixo"
                    if rule.get("price_mode") != "fixed":
                        hit = self._price_at(rule["ticker"],
                                             book_date.isoformat())
                        if not hit:
                            # No price yet (market closed / not synced)
                            # — stop HERE; this day retries next run.
                            stalled.add(ri)
                            continue
                        price, source = hit[0], hit[1]
                    tx = {"id": _new_id(),
                          "seq": self._next_seq(self._store),
                          "created_at": _now_iso(),
                          "account_id": rule["account_id"],
                          "ticker": rule.get("ticker") or "",
                          "type": rule.get("tx_type") or "buy",
                          "date": book_date.isoformat(),
                          "quantity": float(rule.get("quantity") or 0.0),
                          "price": float(price),
                          "fees": float(rule.get("fees") or 0.0),
                          "note": (note or "🔁 agendamento")
                                  + (f" ({source})" if rule.get(
                                      "price_mode") != "fixed" else "")}
                    self._store["txs"].append(tx)
                    _reconcile_tx(tx)
                    self._ensure_ticker_meta(self._store, tx["ticker"])
                    made += 1
                    self._syslog("info",
                                 "transação agendada registrada: "
                                 + self._tx_log(tx, "automática"))
                rule["last_done"] = occ.isoformat()
                # end_date reached with nothing more due → fine, the
                # public row answers active=False.
            # [v2.0.18] openai 1 (the v2.0.17 review round) — the _save()
            # stays INSIDE the lock: the old placement exited the
            # critical section before persisting, so the hourly daemon
            # could serialize an OLDER snapshot over a concurrent user
            # write (atomic_write protects against a HALF-WRITTEN file,
            # not against a stale one winning the race). Every other
            # mutation method already saves under the lock — this was
            # the one that didn't.
            if made:
                self._save()
        return made

    # [v2.0.18] The 🔁 dry-run preview (openai #2 + deepseek F1, both
    # reviewers ranked it first; the user green-lit it this round): a
    # READ-ONLY look at the next N materializations — the SAME
    # occurrence-generation + ordering logic the materializer runs
    # (the global sweep: (date, kind order, rule idx)), nothing new
    # invented, nothing booked, last_done untouched. For each
    # occurrence: the date, what lands, the account, the estimated
    # cash impact, the projected account balance AFTER it, and a
    # ⚠️ warning when a same-day BUY would take the account below
    # zero (the cash walk's own implicit-deposit convention means a
    # legacy book with no cash records reads 0.00 and warns on every
    # buy — honest: the warning says the aporte is missing, exactly
    # what the ledger's implicit deposit would invent).
    _PREVIEW_HORIZON = timedelta(days=370)

    def recurrence_preview(self, n: int = 10, scope: str = "all",
                           today: "date | None" = None) -> dict:
        """[v2.0.18] The next ``n`` occurrences, read-only (nothing
        booked, no store mutation, no syslog noise).

        [v2.1.0] ``scope`` — the preview is SCOPED like the rest of the
        Agenda (the user's report: "🔍 Pré-visualizar isnt displaying
        correctly per account" — it used to read the WHOLE store on
        every account/user view). ``all`` keeps the store-wide read.
        [v2.1.15.4] mistral F2 — ``today`` is INJECTABLE (the
        run_recurrences precedent): the suite's preview test seeds
        its backlog relative to ONE anchor date and the service used
        to re-read the wall clock, so a run straddling the UTC/BRT
        midnight boundary (the sandbox's clock) flipped "backfill vs
        future" mid-test — an order-dependent flake the user read as
        a real failure. Same anchor for the seed and the read now.
        """
        if today is None:
            today = date.today()
        try:
            n = max(1, min(24, int(n)))
        except (TypeError, ValueError):
            n = 10
        with self._lock:
            self._maybe_reload()
            rules = [dict(r) for r in self._store.get("recurrences", [])
                     if r.get("enabled", True)]
            accounts = {a["id"]: dict(a) for a in self._store["accounts"]}
            user_by_id = {u["id"]: dict(u) for u in self._store["users"]}

        # [v2.1.0] The scope gate — the same read the /agenda route
        # makes for its own 🔁 table (account → that account's rules;
        # user → that user's accounts' rules; all → everything).
        scope = (scope or "all").strip()
        if scope.startswith("account:"):
            aid = scope.split(":", 1)[1]
            rules = [r for r in rules if r.get("account_id") == aid]
        elif scope.startswith("user:"):
            uid = scope.split(":", 1)[1]
            accs = {aid_ for aid_, a in accounts.items()
                    if a.get("user_id") == uid}
            rules = [r for r in rules if r.get("account_id") in accs]

        # 1) COLLECT — the same (occ, kind order, rule idx) sweep, one
        # occurrence after max(today, last_done) per rule, horizon-bound.
        sweep: list[tuple[date, int, int, dict]] = []
        for ri, rule in enumerate(rules):
            try:
                after = (date.fromisoformat(rule["last_done"])
                         if rule.get("last_done") else
                         date.fromisoformat(rule["start_date"])
                         - timedelta(days=1))
            except ValueError:
                continue               # hand-edited bad dates — skip
            try:
                end = (date.fromisoformat(rule["end_date"])
                       if rule.get("end_date") else None)
            except ValueError:
                continue
            # [v2.0.19] claude 5 — the BACKLOG rides the preview: the
            # old clamp (after = max(last_done, today-1)) skipped every
            # occurrence between last_done and today, but the
            # materializer books exactly those on the next run (the
            # missed-days backfill) — the preview now replays them,
            # each backfill row tagged (recuperação) so the reader
            # knows the real run books them first.
            horizon = today + self._PREVIEW_HORIZON
            for _ in range(400):
                occ = self._next_occurrence(rule, after)
                if occ is None or occ > horizon:
                    break
                if end is not None and occ > end:
                    break
                kind = ((rule.get("fund_kind") or "")
                        if rule.get("kind") == "fund"
                        else (rule.get("tx_type") or ""))
                sweep.append((occ, self._REC_KORDER.get(kind, 9), ri, rule))
                after = occ
        # 2) ONE chronological sweep — the materializer's own order.
        sweep.sort(key=lambda s: (s[0], s[1], s[2]))

        # 3) The per-account starting cash — the 💰 Caixa ledger's own
        #    balance (the same walk the Caixa view shows; account-isolated).
        #    [v2.0.20] openai 3 — the BACKLOG lane: a missed occurrence
        #    dated BEFORE today replays against the account's REAL cash
        #    as of the day BEFORE the occurrence (the ledger's own
        #    balance_at), not today's balance — a deposit that arrived
        #    AFTER the missed buy can no longer fund it (the materializer
        #    books the buy at its own date and the ledger walk would need
        #    an implicit aporte to cover it). The previewed backlog net
        #    rides the lane forward; a FUTURE occurrence picks the chain
        #    back up from today's balance + the backlog net.
        acc_cash: dict[str, float | None] = {}
        acc_backlog_net: dict[str, float | None] = {}
        acc_backlog: dict[str, bool] = {}
        acc_ledger: dict[str, Any] = {}
        from webui.services.portfolio_perf import cash_ledger as _cash_ledger
        for aid in {r.get("account_id") for r in rules
                    if r.get("account_id")}:
            try:
                led = _cash_ledger("account:" + str(aid))
                acc_cash[aid] = float(led.get("balance_today") or 0.0)
                acc_ledger[aid] = led
            except Exception:
                acc_cash[aid] = 0.0
            acc_backlog_net[aid] = 0.0
            acc_backlog[aid] = any(
                occ <= today and rule.get("account_id") == aid
                for occ, _ko, _ri, rule in sweep)

        def _backlog_cash_before(aid: str, occ: date) -> float | None:
            """The account's projected cash JUST BEFORE a backlog
            occurrence: the REAL ledger balance at the day before the
            occurrence + the previewed backlog net so far (None once
            the lane is poisoned — an unpriced earlier occurrence)."""
            net = acc_backlog_net.get(aid)
            if net is None:
                return None
            led = acc_ledger.get(aid) or {}
            bal_at = led.get("balance_at")
            real = 0.0
            try:
                if callable(bal_at):
                    real = float(bal_at(
                        (occ - timedelta(days=1)).isoformat()) or 0.0)
            except Exception:
                real = 0.0
            return real + net

        def _acc_label(aid: str) -> str:
            acc = accounts.get(aid) or {}
            user = user_by_id.get(acc.get("user_id") or "")
            return " · ".join(x for x in (user["name"] if user else None,
                                         acc.get("name")) if x) or "—"

        # [v2.0.19] openai 2 — the cash lanes are UNKNOWN-able (a
        # market-priced execution with NO quote is an unknown, not a
        # zero: the old ``gross = qty * float(price or 0.0)`` painted a
        # 100-share buy as R$ 0,00 of cash impact and the projected
        # balance sailed on as if the purchase were free). Once a lane
        # is unknown it STAYS unknown — the rows that follow read "—"
        # with the ⏳ warning until the quote exists.

        def _backfill_tag(occ: date) -> str:
            return (" (recuperação)" if occ <= today else "")

        rows: list[dict[str, Any]] = []
        # [v2.0.20] the one-time rebase set: the account's first FUTURE
        # row after a backlog chain picks the chain up from today's
        # real balance + the previewed backlog net (see step 3).
        rebased: set[str] = set()
        for occ, _ko, ri, rule in sweep:
            if len(rows) >= n:
                break
            aid = rule.get("account_id") or ""
            if aid not in accounts:
                rows.append({"date": occ.isoformat(),
                             "date_br": self._display_occ(rule, occ),
                             "warning": "⚠️ conta não existe mais — o "
                                        "agendamento para até ela voltar."})
                continue
            backlog_row = occ <= today and acc_backlog.get(aid)
            if backlog_row:
                cash = _backlog_cash_before(aid, occ)
            else:
                if acc_backlog.get(aid) and aid not in rebased:
                    # first future row after the backlog chain: today's
                    # real balance carries the previewed backlog net.
                    net = acc_backlog_net.get(aid)
                    acc_cash[aid] = ((acc_cash.get(aid) or 0.0) + net
                                     if net is not None else None)
                    rebased.add(aid)
                cash = acc_cash.get(aid, 0.0)
            backfill = _backfill_tag(occ)
            if rule.get("kind") == "fund":
                amt = float(rule.get("amount") or 0.0)
                if rule.get("fund_kind") == "withdraw":
                    amt = -amt
                if cash is not None:
                    cash += amt
                rows.append({
                    "date": occ.isoformat(), "date_br":
                    self._display_occ(rule, occ),
                    "kind": rule.get("fund_kind") or "deposit",
                    "what": ("➕ Aporte" if amt >= 0 else "➖ Retirada")
                           + f" de {_brl2(abs(amt))}" + backfill,
                    "account": _acc_label(aid),
                    "amount": round(amt, 2),
                    "amount_br": _signed_brl(amt),
                    "cash_after_br": _brl2(cash) if cash is not None
                    else None,
                    "warning": None,
                })
            else:
                qty = float(rule.get("quantity") or 0.0)
                fees = float(rule.get("fees") or 0.0)
                price = rule.get("price")
                price_note = "preço fixo"
                if rule.get("price_mode") != "fixed":
                    # FUTURE dates have no close yet — the last known
                    # price is the ESTIMATE (live quote today, else the
                    # last cotahist close; disclosed in the row's note).
                    hit = self._price_at(rule.get("ticker") or "",
                                         occ.isoformat())
                    if hit:
                        price, price_note = hit[0], "estimado (últ. cotação)"
                    else:
                        price = None
                        price_note = "sem cotação ainda"
                warning = None
                if price is None:
                    # openai 2 — unknown stays unknown: NO numeric
                    # amount, NO projected cash, the honest ⏳ warning
                    # (the materializer stalls exactly here and
                    # retries; the preview must not invent a zero).
                    rows.append({
                        "date": occ.isoformat(),
                        "date_br": self._display_occ(rule, occ),
                        "kind": rule.get("tx_type") or "buy",
                        "what": (("✅ Compra" if rule.get("tx_type") != "sell"
                                  else "❌ Venda")
                                 + f" de {_qty(qty)} "
                                 + (rule.get("ticker") or "")
                                 + f" — {price_note}" + backfill),
                        "account": _acc_label(aid),
                        "amount": None, "amount_br": None,
                        "cash_after_br": None,
                        "warning": ("⏳ aguardando cotação — impacto no caixa "
                                    "indeterminado (a execução real espera o "
                                    "preço do pregão; nada é lançado a R$ "
                                    "0,00). O caixa projetado desta conta "
                                    "fica indeterminado DAQUI em diante."),
                    })
                    # [v2.0.20] poison the RIGHT lane (the backlog net
                    # for a backlog row, the running chain otherwise).
                    if backlog_row:
                        acc_backlog_net[aid] = None
                    else:
                        acc_cash[aid] = None
                    continue
                gross = qty * float(price or 0.0)
                if rule.get("tx_type") == "sell":
                    amt = gross - fees
                else:
                    amt = -(gross + fees)
                if cash is not None \
                        and rule.get("tx_type") != "sell" \
                        and cash + amt < -1e-9:
                    warning = (f"⚠️ compra excede o caixa projetado "
                               f"({_brl2(cash)}) — faltam "
                               f"{_brl2(-(cash + amt))} (um aporte implícito "
                               f"cobriria, como o 💰 Caixa faz).")
                if cash is not None:
                    cash += amt
                rows.append({
                    "date": occ.isoformat(),
                    "date_br": self._display_occ(rule, occ),
                    "kind": rule.get("tx_type") or "buy",
                    "what": (("✅ Compra" if rule.get("tx_type") != "sell"
                              else "❌ Venda")
                             + f" de {_qty(qty)} "
                             + (rule.get("ticker") or "")
                             + (f" @ {_px(price)} ({price_note})"
                                if price is not None
                                else f" — {price_note}") + backfill),
                    "account": _acc_label(aid),
                    "amount": round(amt, 2),
                    "amount_br": _signed_brl(amt),
                    "cash_after_br": _brl2(cash) if cash is not None
                    else None,
                    "warning": warning,
                })
            # [v2.0.20] the backlog rows advance the BACKLOG NET lane
            # (their cash is recomputed from the ledger at each own
            # date); the future rows advance the normal chain.
            if backlog_row:
                net = acc_backlog_net.get(aid)
                acc_backlog_net[aid] = (
                    None if net is None or cash is None else net + amt)
            else:
                acc_cash[aid] = cash
        return {"ok": True, "count": len(rows), "rows": rows}

    def _recurrence_tick(self) -> None:
        """Fire-and-forget materialization on the read paths (page
        loads). Cheap when nothing is due (a per-rule date compare); a
        due occurrence writes the row + one _save."""
        try:
            self.run_recurrences()
        except Exception as e:      # never fail a read for the scheduler
            print(f"[webui] recurrence tick failed: {e}\n"
                  f"{traceback.format_exc()}", file=sys.stderr)

    # ════════════════════════════════════════════════════════════════════════
    # Notas de Corretagem — import (bulk, dedup, single save) / undo
    # [v1.22.2] webui/services/nota_import.py owns the PDF → trades
    # parsing; THIS method owns the write: all-or-nothing, one atomic
    # _save, a notas registry row keyed (cnpj|broker, nº nota, pregão)
    # for dedup + undo, and the per-trade validation reused verbatim
    # from _validate_tx (an import is just many txs born together).
    # ════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _nota_key(cnpj: Any, nota: Any, pregao: Any) -> tuple[str, str, str]:
        """Dedup identity: broker CNPJ (falls back to broker name) +
        nº nota + pregão. The same nota in two layouts (XP vs modelo
        B3) lands on the SAME key — importing both is the classic
        double-count and gets refused."""
        return ((str(cnpj or "").strip() or "SEM-CNPJ"),
                str(nota or "").strip(), str(pregao or "").strip())

    def nota_dedup_status(self, cnpj: str, nota: str,
                          pregao: str) -> dict[str, Any]:
        """Read-only pre-check for the preview UI (commit re-checks
        under the lock — the preview is advisory, the commit is law)."""
        key = self._nota_key(cnpj, nota, pregao)
        for n in self._snapshot()["notas"]:
            if self._nota_key(n.get("broker_cnpj"), n.get("nota"),
                              n.get("pregao")) == key:
                return {"imported": True, "existing": n}
        return {"imported": False}

    def import_nota(self, body: dict) -> dict:
        """Bulk tx insert from a parsed nota — all-or-nothing.

        Body: {account_id, broker, broker_cnpj, nota, pregao (ISO),
        client_name?, fees_total?, irrf?, trades: [{ticker, type,
        quantity, price, fees, date, note?, day?}]}. Errors come back
        per trade row ({"errors": {"trades": {row: {field: msg}}}}) —
        the same PT-BR messages the single-tx form produces.
        """
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            store = self._store

            account = self._account(store, str(body.get("account_id") or ""))
            if account is None:
                return {"ok": False, "_error": "Selecione uma conta "
                        "válida para importar a nota."}
            trades = body.get("trades")
            if not isinstance(trades, list) or not trades:
                return {"ok": False, "_error": "Nenhuma negociação para "
                        "importar."}

            key = self._nota_key(body.get("broker_cnpj"), body.get("nota"),
                                 body.get("pregao"))
            for n in store.get("notas") or []:
                if self._nota_key(n.get("broker_cnpj"), n.get("nota"),
                                  n.get("pregao")) == key:
                    return {"ok": False, "status": 409,
                            "_error": "Esta nota já foi importada "
                            f"({n.get('nota')} · {n.get('broker')} · "
                            f"{_fmt_date(n.get('pregao'))}) — use "
                            "\u21a9 Desfazer na lista de notas se quiser "
                            "refazer."}

            # Validate every trade BEFORE writing anything (all-or-nothing).
            rows: list[dict] = []
            errs: dict[str, dict[str, str]] = {}
            for i, t in enumerate(trades):
                if not isinstance(t, dict):
                    errs[str(i)] = {"ticker": "Negócio inválido."}
                    continue
                fields, e = self._validate_tx(store, {
                    "account_id": account["id"],
                    "ticker": t.get("ticker"),
                    "type": t.get("type") or t.get("side"),
                    "quantity": t.get("quantity"),
                    "price": t.get("price"),
                    "fees": t.get("fees"),
                    "date": t.get("date") or body.get("pregao"),
                    "note": t.get("note") or "",
                })
                if e:
                    errs[str(i)] = e
                else:
                    rows.append(fields)
            if errs:
                return {"ok": False, "errors": {"trades": errs}}

            # One atomic save: txs + the notas registry row.
            nota_id = _new_id()
            tx_ids: list[str] = []
            seq = self._next_seq(store)
            stamp = date.today().isoformat() + "T" + \
                time.strftime("%H:%M:%S")
            note_tag = (f"NC {body.get('nota')} · "
                        f"{str(body.get('broker') or '')[:24]} · "
                        f"{_fmt_date(body.get('pregao'))}")
            for fields in rows:
                tx = {"id": _new_id(), "seq": seq,
                      "created_at": stamp, **fields,
                      "note": (fields.get("note") or note_tag)[:200]}
                tx_ids.append(tx["id"])
                seq += 1
                store["txs"].append(tx)
                self._ensure_ticker_meta(store, tx["ticker"])
            store.setdefault("notas", []).append({
                "id": nota_id,
                "broker": str(body.get("broker") or "")[:60],
                "broker_cnpj": key[0],
                "nota": key[1], "pregao": key[2],
                "client_name": str(body.get("client_name") or "")[:60],
                "account_id": account["id"],
                "tx_ids": tx_ids, "trade_count": len(tx_ids),
                "fees_total": round(float(body.get("fees_total") or 0.0), 2),
                "irrf": body.get("irrf"),
                "imported_at": stamp,
            })
            self._save()
        self._syslog("info", f"nota {key[1]} importada: {len(tx_ids)} "
                             f"negócios ({key[0]}, "
                             f"{_fmt_date(key[2])})")
        return {"ok": True, "created": len(tx_ids), "nota_id": nota_id}

    def undo_import(self, nota_id: str) -> dict:
        """Remove a nota's txs + its registry row (the import undo)."""
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            store = self._store
            nota = next((n for n in store.get("notas") or []
                         if n.get("id") == nota_id), None)
            if nota is None:
                return {"ok": False, "_error": "Nota importada não "
                        "encontrada.", "status": 404}
            shorts_before = self._short_flags(store)
            ids = set(nota.get("tx_ids") or [])
            alive = [t for t in store["txs"] if t.get("id") in ids]
            store["txs"] = [t for t in store["txs"]
                            if t.get("id") not in ids]
            store["notas"] = [n for n in store.get("notas") or []
                              if n.get("id") != nota_id]
            self._save()
            warnings = self._short_warnings(shorts_before)
        self._syslog("info", f"importação da nota {nota.get('nota')} "
                             "desfeita")
        # [v1.22.2] The honest count: txs actually removed (a manually
        # deleted tx is not removed again — the registry row still goes).
        out: dict[str, Any] = {"ok": True, "removed": len(alive)}
        if warnings:
            out["warnings"] = warnings
        return out

    def notas_registry(self, account_id: str | None = None) -> dict:
        """The imported-notas list for the account view (undo UI)."""
        snap = self._snapshot()
        acc_by_id = {a["id"]: a for a in snap["accounts"]}
        rows = []
        for n in snap["notas"]:
            if account_id and n.get("account_id") != account_id:
                continue
            acc = acc_by_id.get(n.get("account_id") or "")
            alive = sum(1 for t in snap["txs"]
                        if t.get("id") in set(n.get("tx_ids") or []))
            rows.append({**n, "account_name": acc["name"] if acc else "—",
                         "alive": alive,
                         "imported_at_br": (n.get("imported_at") or "")[:10]
                         .replace("-", "/")})
        rows.sort(key=lambda n: (n.get("pregao") or "",
                                 n.get("nota") or ""), reverse=True)
        return {"ok": True, "notas": rows}

    def import_spreadsheet(self, body: dict) -> dict:
        """[v2.0.11 fix 1] Bulk tx insert from a parsed CSV/XLSX planilha
        (the user's ask: import the Transações.csv/xlsx buys BESIDES the
        nota PDF) — the import_nota pattern: every row validates BEFORE
        any write (all-or-nothing), one atomic save, one notas-registry
        row so ↩️ Desfazer removes the whole import and re-importing
        the SAME file is refused (dedup key: ("PLANILHA", filename,
        "")). Only rows the preview marked OK ride the payload — the
        commit re-validates each against the store anyway (the client
        is never trusted).

        Body: {account_id, file_name, rows: [{ticker, type?, quantity,
        price, fees?, date (ISO)}]}.
        """
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            store = self._store

            account = self._account(store, str(body.get("account_id") or ""))
            if account is None:
                return {"ok": False, "_error": "Selecione uma conta "
                        "válida para importar a planilha."}
            rows = body.get("rows")
            if not isinstance(rows, list) or not rows:
                return {"ok": False, "_error": "Nenhuma transação para "
                        "importar."}
            if len(rows) > 5000:
                return {"ok": False, "_error": "Planilha grande demais "
                        "(limite 5.000 linhas)."}

            fname = str(body.get("file_name") or "planilha").strip()[:80]
            # [v2.0.14] THE PER-ROW DEDUP REWORK (claude 1's reproduced
            # double-booking + openai 1's legacy hole, both real):
            #
            # - v2.0.13's hash gate compared the WHOLE posted payload:
            #   the client posts only the preview's OK rows, so a file
            #   with one bad row imported 3 of 4 rows; the corrected
            #   re-send carried a different hash → the gate waved it in
            #   → all 4 rows booked → the 3 good ones TWICE (PETR4 qty
            #   200 instead of 100 — claude reproduced it end to end).
            # - The same gate, on legacy notes (no content_hash —
            #   v2.0.11/12 never wrote one), returned the 409 for EVERY
            #   replacement (openai 1): ``None not in (None, hash)`` is
            #   False, so the legacy same-name row fell through to the
            #   refusal even for corrected content.
            #
            # The rework — the 409 survives ONLY for genuinely identical
            # content (same hash anywhere, or a re-send where every row
            # is already booked); otherwise the fix-and-resend /
            # growing-export path per-row DEDUPs against the rows the
            # same-name note already booked ((account, ticker, type,
            # qty, price, date) fingerprints): repeated rows skip as
            # "já importadas", only genuinely NEW rows book, and the
            # prior note gains them (one file = one nota row = one
            # ↩️ Desfazer).
            rows_hash = hashlib.sha1(
                json.dumps(rows, sort_keys=True,
                           ensure_ascii=False).encode("utf-8")
            ).hexdigest()[:10]
            key = self._nota_key("PLANILHA", fname, "")

            same_key_notes = [
                n for n in store.get("notas") or []
                if self._nota_key(n.get("broker_cnpj"), n.get("nota"),
                                  n.get("pregao")) == key
            ]
            # Identical content anywhere (same trades) → the 409, as
            # always. A different-ACCOUNT note with the same content is
            # the same trades too — importing the same file twice into
            # two accounts double-books by construction.
            for n in same_key_notes:
                if n.get("content_hash") == rows_hash:
                    return {"ok": False, "status": 409,
                            "_error": "Esta planilha já foi importada "
                            f"({n.get('nota')} · conta "
                            f"{(self._account(store, n.get('account_id')) or {}).get('name', '—')})"
                            " — use ↩️ Desfazer na lista de notas se "
                            "quiser refazer."}

            prior = next((n for n in same_key_notes
                          if n.get("account_id") == account["id"]), None)
            skipped_already = 0
            if prior is not None:
                # The fix-and-resend / growing-export path: fingerprints
                # of every row THIS note already booked.
                prior_ids = set(prior.get("tx_ids") or [])
                tx_by_id = {t.get("id"): t for t in store.get("txs") or []
                            if t.get("id") in prior_ids}

                def _fp(t: dict) -> tuple:
                    return (str(t.get("account_id") or ""),
                            str(t.get("ticker") or "").upper(),
                            str(t.get("type") or ""),
                            round(float(t.get("quantity") or 0.0), 6),
                            round(float(t.get("price") or 0.0), 6),
                            str(t.get("date") or ""))

                booked = {_fp(t) for t in tx_by_id.values()}
                kept_rows: list[dict] = []
                for t in rows:
                    if not isinstance(t, dict):
                        continue
                    incoming = (account["id"],
                                str(t.get("ticker") or "").upper(),
                                str(t.get("type") or "buy"),
                                round(float(t.get("quantity") or 0.0), 6),
                                round(float(t.get("price") or 0.0), 6),
                                str(t.get("date") or ""))
                    if incoming in booked:
                        skipped_already += 1
                    else:
                        kept_rows.append(t)
                if not kept_rows:
                    return {"ok": False, "status": 409,
                            "_error": "Nenhuma linha nova — todas as linhas "
                            "desta planilha já estão no livro "
                            f"({prior.get('nota')} · conta "
                            f"{(self._account(store, prior.get('account_id')) or {}).get('name', '—')})"
                            " — use ↩️ Desfazer na lista de notas se "
                            "quiser refazer."}
                # [v2.0.15] deepseek 1 — the CORRECTED-RE-IMPORT double-book:
                # the fingerprint keys qty+price, so a broker-fixed row
                # (same ticker/type/DATE, different qty or price) reads as
                # NEW and used to book BESIDE the stale one (buy 100 →
                # re-import with 150 → position 250, silent corruption).
                # Within the SAME note (same filename), a kept row that
                # collides on (ticker, type, date) with a row that note
                # already booked but DIFFERS on qty/price is a correction
                # of that row — refuse with the prior nota named; the two
                # honest paths are explicit: ↩️ Desfazer and re-import (a
                # correction), or another filename (a genuinely NEW
                # same-day buy — cross-file same-day buys stay free).
                axis: dict[tuple[str, str, str], set[tuple]] = {}
                for t in tx_by_id.values():
                    k = (str(t.get("ticker") or "").upper(),
                         str(t.get("type") or ""),
                         str(t.get("date") or ""))
                    axis.setdefault(k, set()).add(
                        (round(float(t.get("quantity") or 0.0), 6),
                         round(float(t.get("price") or 0.0), 6)))
                collisions: list[str] = []
                for t in kept_rows:
                    if not isinstance(t, dict):
                        continue
                    k = (str(t.get("ticker") or "").upper(),
                         str(t.get("type") or "buy"),
                         str(t.get("date") or ""))
                    if k in axis:
                        new_fp = (round(float(t.get("quantity") or 0.0), 6),
                                  round(float(t.get("price") or 0.0), 6))
                        if new_fp not in axis[k]:
                            # [v2.0.16] mistral G-O2 — a real nota can hold
                            # TWO same-day buys of the same ticker at
                            # different prices; naming only sorted(...)[0]
                            # under-reported what the book has. ALL the
                            # key's booked pairs ride the message.
                            olds = "; ".join(
                                f"{q:g} @ {p:g}" for q, p in sorted(axis[k]))
                            collisions.append(
                                f"{k[0]} {k[2]}: livro tem {olds} · "
                                f"planilha traz "
                                f"{new_fp[0]:g} @ {new_fp[1]:g}")
                if collisions:
                    # [v2.0.17] openai 4 — EVERY collision key rides the
                    # message: the old [:3] cap named three keys and
                    # lumped the rest into "(+N outra(s))" — a corrected
                    # file with 5 conflicting keys left 2 tickers
                    # unnamed, and this message IS the UX of the
                    # refusal (the user decides rename-vs-split from
                    # it; the per-key booked pairs already all ride it
                    # since v2.0.16).
                    # [v2.0.18] mistral I-S2 — a one-line COUNT rides
                    # the message (openai 4 of THIS round: it landed
                    # AFTER the list, where a wall of "; " makes the
                    # reader count; the count-first read is the
                    # scannable one).
                    shown = (f"({len(collisions)} chaves em conflito): "
                             + "; ".join(collisions))
                    return {"ok": False, "status": 409,
                            "_error": "Esta planilha já foi importada "
                            f"({prior.get('nota')} · conta "
                            f"{(self._account(store, prior.get('account_id')) or {}).get('name', '—')}) "
                            "e traz linha(s) com MESMO ticker, operação e "
                            "data, mas quantidade/valor DIFERENTES do que "
                            "está no livro — parece CORREÇÃO de linha já "
                            f"importada: {shown}. Se for correção, "
                            "use ↩️ Desfazer na nota anterior e importe a "
                            "planilha corrigida; se for uma nova compra do "
                            "mesmo dia, salve o arquivo com outro nome "
                            "(ex.: \"transacoes-tarde.csv\") e importe."}
                rows = kept_rows

            # Validate every row BEFORE writing anything (all-or-nothing).
            fields_rows: list[dict] = []
            errs: dict[str, dict[str, str]] = {}
            for i, t in enumerate(rows):
                if not isinstance(t, dict):
                    errs[str(i)] = {"ticker": "Linha inválida."}
                    continue
                fields, e = self._validate_tx(store, {
                    "account_id": account["id"],
                    "ticker": t.get("ticker"),
                    "type": t.get("type") or "buy",
                    "quantity": t.get("quantity"),
                    "price": t.get("price"),
                    "fees": t.get("fees") if t.get("fees") is not None
                            else 0.0,
                    "date": t.get("date"),
                    "note": "",
                })
                if e:
                    # [v2.0.15] The error CARRIES its sheet line (the
                    # openai review's P2): the keys index the FILTERED
                    # payload (after the per-row dedup above removed
                    # already-booked rows), but the client used to read
                    # them against the UNFILTERED preview rows — a
                    # commit error pointed at the wrong spreadsheet
                    # line whenever the dedup had skipped rows before
                    # the offender. "_sheet_line" (the preview row's
                    # own 1-based sheet line, passed through by the
                    # client) says the line directly; the client
                    # prefers it over any index math.
                    ee = dict(e)
                    line_no = t.get("line")
                    if isinstance(line_no, int):
                        ee["_sheet_line"] = line_no
                    errs[str(i)] = ee
                else:
                    fields_rows.append(fields)
            if errs:
                return {"ok": False, "errors": {"rows": errs}}

            tx_ids: list[str] = []
            seq = self._next_seq(store)
            stamp = date.today().isoformat() + "T" + \
                time.strftime("%H:%M:%S")
            note_tag = f"planilha {fname[:52]}"
            for fields in fields_rows:
                tx = {"id": _new_id(), "seq": seq,
                      "created_at": stamp, **fields,
                      "note": (fields.get("note") or note_tag)[:200]}
                tx_ids.append(tx["id"])
                seq += 1
                store["txs"].append(tx)
                self._ensure_ticker_meta(store, tx["ticker"])
            fees_sum = round(math.fsum(
                f.get("fees") or 0.0 for f in fields_rows), 2)
            if prior is not None:
                # [v2.0.14] One file = ONE nota row: the fix-and-resend
                # path GROWS the prior note (the new tx_ids join it, so
                # one ↩️ Desfazer removes the whole file's booking), the
                # content hash advances to the newest payload, and the
                # counters stay honest.
                prior["tx_ids"] = list(prior.get("tx_ids") or []) + tx_ids
                prior["content_hash"] = rows_hash
                prior["trade_count"] = len(prior["tx_ids"])
                prior["fees_total"] = round(
                    (prior.get("fees_total") or 0.0) + fees_sum, 2)
                prior["imported_at"] = stamp
                nota_id = prior["id"]
            else:
                nota_id = _new_id()
                store.setdefault("notas", []).append({
                    "id": nota_id,
                    "broker": "Planilha (CSV/XLSX)",
                    "broker_cnpj": key[0],
                    "nota": key[1], "pregao": key[2],
                    # [v2.0.13] the content hash (the dedup key's third
                    # leg — see the 409 gate above): "PLANILHA" + fname
                    # + hash.
                    "content_hash": rows_hash,
                    "client_name": "",
                    "account_id": account["id"],
                    "tx_ids": tx_ids, "trade_count": len(tx_ids),
                    # [v2.0.13] the REAL taxas sum (mistral D-O1): the
                    # old hardcoded 0.0 read "R$ 0,00" in the Notas list
                    # for every import that DID carry fees (the nota
                    # path sums its own fees — the house precedent).
                    "fees_total": fees_sum,
                    "irrf": None,
                    "imported_at": stamp,
                })
            self._save()
        self._syslog("info", f"planilha {fname} importada: "
                             f"{len(tx_ids)} transações"
                             + (f" ({skipped_already} já no livro)"
                                if skipped_already else ""))
        return {"ok": True, "created": len(tx_ids), "nota_id": nota_id,
                "skipped_already": skipped_already}


    # ════════════════════════════════════════════════════════════════════════
    # Ledger — the paginated/filtered tx endpoint (roadmap 7)
    # [v1.22.3] positions() ships only page-1 (50 rows) + the count;
    # the Transações view pages through THIS from the filter bar.
    # ════════════════════════════════════════════════════════════════════════

    _TX_TYPES = ("buy", "sell", "corp")

    def txs_page(self, scope: str, page: int, per_page: int,
                 ticker: str = "", ttype: str = "",
                 date_from: str = "", date_to: str = "",
                 query: str = "") -> dict:
        """One ledger page + the short flags for the visible rows."""
        if ttype and ttype not in self._TX_TYPES:
            return {"ok": False, "_error": "Tipo inválido — compra, venda "
                                           "ou evento.", "status": 400}
        snap = self._snapshot()
        accounts = self._scope_accounts(snap, scope)
        account_ids = {a["id"] for a in accounts}
        if not account_ids:
            return {"ok": True, "rows": [], "total": 0, "page": 1,
                    "pages": 0, "per_page": per_page}
        # Short flags once per request (the memo makes this cheap).
        shorts: set[str] = set()
        by_acc: dict[str, list[dict]] = {}
        for t in snap["txs"]:
            if t.get("account_id") in account_ids:
                by_acc.setdefault(t.get("account_id") or "", []).append(t)
        for aid, txs in by_acc.items():
            shorts |= set(
                self._replay_for(aid, txs, rev=snap["rev"])[1])
        rows, total = self._tx_rows(
            snap, account_ids, limit=per_page, short_ids=shorts,
            page=page, ticker=ticker, ttype=ttype,
            date_from=date_from, date_to=date_to, query=query)
        pages = max(1, math.ceil(total / per_page)) if total else 0
        return {"ok": True, "rows": rows, "total": total,
                "page": min(page, pages) if pages else 1,
                "pages": pages, "per_page": per_page}

    # ════════════════════════════════════════════════════════════════════════
    # Export / restore — the Gerenciar backup pair (roadmap 7)
    # ════════════════════════════════════════════════════════════════════════

    def export_store(self) -> dict[str, Any]:
        """The raw store (JSON download — the client saves the file)."""
        return self._snapshot()

    def restore_store(self, payload: Any) -> dict:
        """Replace the whole store with a user-supplied JSON.

        [v1.22.3] Same contract as every write: validate EVERYTHING
        first (_parse_store — the tx reconciliation included), refuse
        on any error with the store untouched, then swap + ONE atomic
        save (the .bak of the current file is automatic in _save).
        """
        if not isinstance(payload, dict):
            return {"ok": False, "_error": "Conteúdo inválido — esperado "
                                           "um objeto JSON da carteira."}
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            try:
                candidate = _parse_store(json.loads(json.dumps(payload)))
            except Exception as e:
                return {"ok": False,
                        "_error": "Arquivo rejeitado — não é uma carteira "
                                  f"válida ({e}). Nada foi alterado."}
            self._store = candidate
            self._save()
        self._syslog("info", "carteira restaurada de um arquivo "
                             f"({len(candidate['txs'])} transações)")
        return {"ok": True,
                "counts": {"users": len(candidate["users"]),
                           "accounts": len(candidate["accounts"]),
                           "txs": len(candidate["txs"])}}

    # ════════════════════════════════════════════════════════════════════════
    # Alerts — price thresholds over the quote map (roadmap 6)
    # ════════════════════════════════════════════════════════════════════════

    def _validate_alert(self, store: dict, body: dict) -> tuple[dict, dict]:
        errs: dict[str, str] = {}
        out: dict[str, Any] = {}
        ticker = str(body.get("ticker") or "").strip().upper()
        if not _TICKER_RE.match(ticker):
            errs["ticker"] = "Ticker inválido — use o padrão B3."
        else:
            out["ticker"] = ticker
        op = str(body.get("op") or "").strip().lower()
        if op not in ("above", "below"):
            errs["op"] = "Condição inválida — acima ou abaixo."
        else:
            out["op"] = op
        price = _num(body.get("price"))
        if price is None or price <= 0 or price > _PX_MAX:
            errs["price"] = "Preço deve ser um número maior que zero."
        else:
            out["price"] = price
        return out, errs

    def add_alert(self, body: dict) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            fields, errs = self._validate_alert(self._store, body)
            if errs:
                return {"ok": False, "errors": errs}
            # One alert per (ticker, op) — the new price replaces the old
            # (two "PETR4 above" thresholds is a self-argument, not a need).
            self._store.setdefault("alerts", [])
            self._store["alerts"] = [
                a for a in self._store["alerts"]
                if not (a.get("ticker") == fields["ticker"]
                        and a.get("op") == fields["op"])]
            alert = {"id": _new_id(),
                     "note": str(body.get("note") or "").strip()[:120],
                     "created_at": date.today().isoformat(), **fields}
            self._store["alerts"].append(alert)
            self._save()
        self._syslog("info", f"alerta criado: {alert['ticker']} "
                             f"{'acima' if alert['op'] == 'above' else 'abaixo'} "
                             f"de {_px(alert['price'])}")
        return {"ok": True, "alert": alert}

    def delete_alert(self, alert_id: str) -> dict:
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            alerts = self._store.get("alerts") or []
            if not any(a.get("id") == alert_id for a in alerts):
                return {"ok": False, "_error": "Alerta não encontrado.",
                        "status": 404}
            self._store["alerts"] = [a for a in alerts
                                     if a.get("id") != alert_id]
            self._save()
        self._syslog("info", "alerta removido")
        return {"ok": True}

    def alerts_status(self) -> dict:
        """Every alert + its live evaluation (the quote map is warm)."""
        snap = self._snapshot()
        tickers = {a.get("ticker") for a in snap["alerts"] if a.get("ticker")}
        if tickers:
            self._refresh_quotes(set(tickers))
        quotes_ok = bool(self._quotes_ok)
        rows = []
        for a in snap["alerts"]:
            q = self._quote(a.get("ticker") or "")
            price = q.get("close") if q else None
            triggered = None
            if price is not None:
                triggered = (price >= a["price"] if a.get("op") == "above"
                             else price <= a["price"])
            rows.append({
                **a,
                "price_br": _px(a.get("price")),
                "current": _px(price),
                "triggered": triggered,   # None = no quote (unknown)
                "quote_date": (q.get("refdate") or None) if q else None,
            })
        rows.sort(key=lambda r: (r.get("triggered") is not True,
                                 r.get("ticker") or ""))
        out = {"ok": True, "alerts": rows, "quotes_ok": quotes_ok}
        if not quotes_ok:
            out["quotes_note"] = _COTAHIST_ERR
        return out

    # ════════════════════════════════════════════════════════════════════════
    # CRUD — watchlist (tickers followed on the Painel)
    # ════════════════════════════════════════════════════════════════════════

    def add_watch(self, body: dict) -> dict:
        ticker = str(body.get("ticker") or "").strip().upper()
        if not _TICKER_RE.match(ticker):
            return {"ok": False,
                    "errors": {"ticker": "Ticker inválido — use o padrão B3 "
                                         "(ex: PETR4, BOVA11)."}}
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            if any(w.get("ticker") == ticker for w in self._store["watchlist"]):
                return {"ok": True, "watch": {"ticker": ticker},
                        "already": True}
            watch = {"ticker": ticker, "added_at": _now_iso()}
            self._store["watchlist"].append(watch)
            self._ensure_ticker_meta(self._store, ticker)
            self._save()
        self._syslog("info", f"{ticker} adicionado à lista de observados")
        return {"ok": True, "watch": watch}

    def remove_watch(self, ticker: str) -> dict:
        ticker = (ticker or "").strip().upper()
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            before = len(self._store["watchlist"])
            self._store["watchlist"] = [w for w in self._store["watchlist"]
                                        if w.get("ticker") != ticker]
            if len(self._store["watchlist"]) == before:
                return {"ok": False, "_error": "Ticker não está na lista."}
            self._save()
        self._syslog("info", f"{ticker} removido da lista de observados")
        return {"ok": True}

    def refresh_ticker_meta(self, ticker: str) -> dict:
        """Manual re-fetch of a ticker's CVM name/sector (the ↻ button)."""
        ticker = (ticker or "").strip().upper()
        if not _TICKER_RE.match(ticker):
            return {"ok": False, "_error": "Ticker inválido."}
        with self._lock:
            guard = self._write_guard()
            if guard:
                return guard
            self._maybe_reload()
            guard = self._write_guard()
            if guard:
                return guard
            self._store["tickers"].setdefault(
                ticker, {"name": "", "sector": "", "updated_at": _now_iso()})
            self._save()
        self._spawn_meta_refresh(ticker)
        return {"ok": True, "refreshing": ticker}

    # ════════════════════════════════════════════════════════════════════════
    # Reads — state (manage UI) + positions + overview
    # ════════════════════════════════════════════════════════════════════════

    # ── [v2.1.1] THE IR DARF PAYMENT REGISTRY ────────────────────────────────
    # The user's ask ("have on carteira a way to set that those old ones
    # were paid"): a per-user per-month "DARF liquidado" flag, written by
    # the IR month table's toggle, read by the /ir payload AND the
    # Painel's ⚠️ DARFs card (a paid month stops being 🚨 forever — the
    # app could only alarm about the past before). The registry lives in
    # the store's ir_darfs_paid list ({user, month} — the toggle is its
    # own undo: marking unpaid removes the entry).

    def ir_darfs_paid(self) -> dict[Any, set[str]]:
        """user_id → the set of YYYY-MM months marked as DARF-paid."""
        snap = self._snapshot()
        out: dict[Any, set[str]] = {}
        for p in snap.get("ir_darfs_paid") or []:
            out.setdefault(p.get("user"), set()).add(p.get("month") or "")
        return out

    def set_darf_paid(self, user_id: Any, month: str,
                      paid: bool) -> dict[str, Any]:
        """Toggle one user's month in the registry (one atomic save).

        ``user_id`` must name a real user and ``month`` a real month of
        that user's IR walk that HAS a DARF — the flag marks a payment
        of an actual obligation, never a free-form annotation. The
        undo is the toggle itself (paid=False removes the entry).

        The IR validation runs BEFORE the lock (ir_report's own read
        takes the same non-reentrant lock through _snapshot — the walk
        inside the with would deadlock).
        """
        if not isinstance(month, str) or not _ISO_YM_RE.match(month or ""):
            raise ValueError("Mês inválido — use AAAA-MM.")
        from webui.services.ir_helper import ir_report
        rep = ir_report("all")
        has_darf = any(
            u.get("user_id") == user_id and any(
                str(m.get("month") or "") == month and m.get("darfs")
                for m in u.get("months") or [])
            for u in rep.get("users") or [])
        if not has_darf:
            raise ValueError("Nenhum DARF neste mês — nada a marcar.")
        with self._lock:
            self._maybe_reload()
            if self._load_error:
                raise ValueError(self._load_error)
            users = {u.get("id") for u in self._store["users"]}
            if user_id not in users:
                raise ValueError("Usuário não encontrado.")
            reg = self._store.setdefault("ir_darfs_paid", [])
            if paid:
                if not any(p.get("user") == user_id
                           and p.get("month") == month for p in reg):
                    reg.append({"user": user_id, "month": month})
            else:
                self._store["ir_darfs_paid"] = [
                    p for p in reg
                    if not (p.get("user") == user_id
                            and p.get("month") == month)]
            self._save()
        return {"ok": True, "user": user_id, "month": month, "paid": paid}

    # ── [v2.1.4] THE DARF PAYMENTS REGISTRY (the full lifecycle) ─────────
    # One entry per payment event: {id, user, month, amount (null = the
    # estimate), date, reference, note, receipt {file, label}}. The ✓
    # marcar pago toggle of v2.11 stays (its own flag); the 💳 dialog
    # writes here. The STATUS is derived (ir_helper.darf_month_status).

    def ir_darf_payments(self) -> dict[tuple[Any, str], list[dict]]:
        """(user_id, month) → the payment records (store order)."""
        snap = self._snapshot()
        out: dict[tuple[Any, str], list[dict]] = {}
        for e in snap.get("ir_darf_payments") or []:
            out.setdefault((e.get("user"), str(e.get("month") or "")),
                           []).append(dict(e))
        return out

    @staticmethod
    def _receipts_dir() -> Path:
        from data_sources._base.catalog import data_file
        return data_file("webui_receipts")

    @staticmethod
    def _safe_receipt_name(name: str) -> str:
        """Receipt filename — the extension whitelist + the unsafe-char
        strip (the stored name is a SERVER name, never the upload's)."""
        import re as _re
        import unicodedata as _ud
        stem = _ud.normalize("NFKD", name.rsplit(".", 1)[0]) \
            .encode("ascii", "ignore").decode()[:40] or "comprovante"
        stem = _re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")
        ext = (name.rsplit(".", 1)[1].lower()
               if "." in name else "").lower()
        if ext not in ("pdf", "png", "jpg", "jpeg", "webp"):
            ext = "pdf"
        return f"{stem}.{ext}"

    def add_darf_payment(self, user_id: Any, month: str,
                         amount: float | None, pay_date: str,
                         reference: str = "", note: str = "",
                         receipt_b64: str = "",
                         receipt_filename: str = "") -> dict[str, Any]:
        """Record one DARF payment (the 💳 dialog's save).

        ``amount`` None = "assume the estimate" (the quick full mark);
        the receipt (base64) lands in memory_db/webui_receipts/ with a
        server-built name (the registry stores file + label).
        """
        if not isinstance(month, str) or not _ISO_YM_RE.match(month or ""):
            raise ValueError("Mês inválido — use AAAA-MM.")
        # [v2.1.5] openai 16 — the WRITE boundary rejects a negative
        # amount (the parse-side guard drops it on reload — an accepted
        # payment that vanishes after restart is worse than a no)
        if amount is not None:
            if (not isinstance(amount, (int, float))
                    or isinstance(amount, bool)
                    or not math.isfinite(float(amount))
                    or float(amount) < 0):
                raise ValueError("Valor pago inválido — informe um valor "
                                 "positivo (ou vazio para assumir a "
                                 "estimativa).")
            amount = round(float(amount), 2)
        from webui.services.ir_helper import ir_report
        rep = ir_report("all")
        has_darf = any(
            u.get("user_id") == user_id and any(
                str(m.get("month") or "") == month and m.get("darfs")
                for m in u.get("months") or [])
            for u in rep.get("users") or [])
        if not has_darf:
            raise ValueError("Nenhum DARF neste mês — nada a registrar.")
        receipt: dict | None = None
        if receipt_b64:
            import base64 as _b64
            import binascii as _bx
            try:
                raw = _b64.b64decode(receipt_b64, validate=True)
            except (_bx.Error, ValueError) as e:
                raise ValueError("Comprovante ilegível (base64).") from e
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError("Comprovante muito grande (máx 5 MB).")
            if not raw:
                raise ValueError("Comprovante vazio.")
            fname = self._safe_receipt_name(
                receipt_filename or "comprovante")
            import time as _t
            unique = (f"{str(user_id)[:8]}_{month}_"
                      f"{int(_t.time() * 1000)}_{fname}")
            rdir = self._receipts_dir()
            rdir.mkdir(parents=True, exist_ok=True)
            (rdir / unique).write_bytes(raw)
            receipt = {"file": unique,
                       "label": fname}
        with self._lock:
            self._maybe_reload()
            if self._load_error:
                raise ValueError(self._load_error)
            users = {u.get("id") for u in self._store["users"]}
            if user_id not in users:
                raise ValueError("Usuário não encontrado.")
            reg = self._store.setdefault("ir_darf_payments", [])
            entry = {"id": uuid.uuid4().hex[:12], "user": user_id,
                     "month": month, "amount": amount}
            if pay_date:
                entry["date"] = pay_date[:10]
            if reference:
                entry["reference"] = reference[:120]
            if note:
                entry["note"] = note[:120]
            if receipt:
                entry["receipt"] = receipt
            reg.append(entry)
            self._save()
        return {"ok": True, "payment": entry}

    def remove_darf_payment(self, user_id: Any, payment_id: str) -> dict[str, Any]:
        """Remove one payment record (its receipt file goes too)."""
        with self._lock:
            self._maybe_reload()
            if self._load_error:
                raise ValueError(self._load_error)
            reg = self._store.setdefault("ir_darf_payments", [])
            entry = next((e for e in reg
                          if e.get("id") == payment_id
                          and e.get("user") == user_id), None)
            if entry is None:
                raise ValueError("Pagamento não encontrado.")
            reg[:] = [e for e in reg if e.get("id") != payment_id]
            # [v2.1.5] openai 17 — PERSIST FIRST, UNLINK AFTER: the old
            # order unlinked the receipt before the atomic save — a
            # failed save (disk full, permission) left the registry
            # pointing at a file that was already gone. The registry is
            # the truth; the file follows it.
            self._save()
            if entry.get("receipt"):
                # [v2.1.6] openai 14 — the same containment the SERVING
                # path applies: a hand-planted "../x" receipt string
                # must never unlink outside the receipts directory. The
                # registry row is already gone (the truth); an unsafe
                # filename simply never touches the disk.
                _rf = str(entry["receipt"].get("file") or "")
                if ("/" not in _rf and "\\" not in _rf
                        and ".." not in _rf and _rf not in (".", "..")):
                    try:
                        (self._receipts_dir() / _rf).unlink()
                    except OSError:
                        pass
        return {"ok": True}

    def darf_receipt_file(self, user_id: Any, month: str,
                         filename: str) -> tuple[Path, str]:
        """Serve a receipt — the file must belong to the (user, month)
        pair's registry (no free-form path reads).

        [v2.1.5] openai 15 + mistral O2b — PATH CONTAINMENT: the
        registry's filename is a stored string a hand-edit can plant
        (``../x``, ``a/b``); the join now refuses separators and dot
        segments and verifies the resolved path stays INSIDE the
        receipts directory before serving.
        """
        fname = str(filename or "")
        if (not fname or "/" in fname or "\\" in fname
                or ".." in fname or fname in (".", "..")):
            raise FileNotFoundError("Comprovante não registrado.")
        snap = self._snapshot()
        for e in snap.get("ir_darf_payments") or []:
            if (e.get("user") == user_id and e.get("month") == month
                    and (e.get("receipt") or {}).get("file") == fname):
                rdir = self._receipts_dir().resolve()
                path = (self._receipts_dir() / fname).resolve()
                if rdir not in path.parents:
                    raise FileNotFoundError("Comprovante não registrado.")
                if not path.is_file():
                    raise FileNotFoundError("Arquivo não encontrado.")
                mime = {
                    "pdf": "application/pdf", "png": "image/png",
                    "jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "webp": "image/webp",
                }.get(fname.rsplit(".", 1)[-1].lower(),
                      "application/octet-stream")
                return path, mime
        raise FileNotFoundError("Comprovante não registrado.")

    # ── [v2.1.4] THE PROV RECEIPTS REGISTRY (the Agenda reconciliation) ────
    # Default semantics (the user's rule): everything the pay date
    # passed is PRESUMED received — no alarm. The registry only exists
    # where the user ACTS: "conferir" (the actual date + amount) or
    # "não recebi" (missing — stays pending).

    def prov_receipts(self) -> dict[str, dict]:
        """event key → the receipt record."""
        snap = self._snapshot()
        return {str(e.get("key") or ""): dict(e)
                for e in snap.get("prov_receipts") or []
                if e.get("key")}

    def set_prov_receipt(self, key: str, status: str,
                         date_: str = "", amount: float | None = None,
                         note: str = "") -> dict[str, Any]:
        """Set/remove one event's receipt record.

        status: "confirmed" (the actual date/amount ride) or "missing"
        (the user says it never landed). status "" REMOVES the record
        (back to the default: presumed received)."""
        key = (key or "").strip()
        if not key or len(key) > 200:
            raise ValueError("Evento inválido.")
        if status not in ("confirmed", "missing", ""):
            raise ValueError("Status inválido.")
        # [v2.1.5] openai 16 — a negative "confirmed" amount is not a
        # credit; reject it at the write boundary (the parse side
        # drops it too).
        if (amount is not None
                and (not isinstance(amount, (int, float))
                     or isinstance(amount, bool)
                     or not math.isfinite(float(amount))
                     or float(amount) < 0)):
            raise ValueError("Valor recebido inválido — informe um valor "
                             "positivo.")
        with self._lock:
            self._maybe_reload()
            if self._load_error:
                raise ValueError(self._load_error)
            reg = self._store.setdefault("prov_receipts", [])
            if status == "":
                reg[:] = [e for e in reg if e.get("key") != key]
            else:
                entry = {"key": key, "status": status}
                if date_:
                    entry["date"] = date_[:10]
                if amount is not None and isinstance(amount, (int, float)) \
                        and not isinstance(amount, bool) \
                        and math.isfinite(float(amount)):
                    entry["amount"] = round(float(amount), 2)
                if note:
                    entry["note"] = note[:160]
                reg[:] = [e for e in reg if e.get("key") != key]
                reg.append(entry)
            self._save()
        return {"ok": True}

    # [v2.1.15.1] THE 🎯 META FEATURE IS RETIRED (the user's call:
    # "i actually didnt like this meta feature at all, we can retry to
    # add in another way someother day, but lets remove it for now") —
    # the pane, the planner and the write path are gone; the STORE keeps
    # tolerating the dormant ``alloc_targets`` key so an old book loads
    # unchanged (nothing reads it until the feature returns).

    def state(self) -> dict:
        """Everything the manage UI + selectors need (no computation).

        Warms the quote map for the held/watched tickers first (ONE fast
        quotes_for) so the ticker table can fall back to cotahist's
        corp_name when the CVM metadata is still empty/partial.
        [v2.0.10] The 🔁 recurrence materializer rides every read path
        (state/directory/positions) — opening the Carteira books every
        due agendamento at its own date.
        """
        self._recurrence_tick()
        snap = self._snapshot()
        with self._lock:
            store_error = self._load_error
        needed = {t.get("ticker") for t in snap["txs"]}
        needed.update(w.get("ticker") for w in snap["watchlist"])
        needed = {t for t in needed if t}
        if needed:
            self._refresh_quotes(needed)
        tx_counts: dict[str, int] = {}
        for t in snap["txs"]:
            tx_counts[t.get("account_id") or ""] = \
                tx_counts.get(t.get("account_id") or "", 0) + 1
        users = sorted(snap["users"], key=lambda u: u.get("created_at") or "")
        accounts = []
        for a in sorted(snap["accounts"],
                        key=lambda a: (a.get("created_at") or "", a.get("name") or "")):
            user = next((u for u in snap["users"]
                         if u.get("id") == a.get("user_id")), None)
            accounts.append({**a, "user_name": user["name"] if user else "—",
                             "tx_count": tx_counts.get(a["id"], 0)})
        tickers = self._ticker_table(snap)
        return {"users": users, "accounts": accounts,
                "watchlist": sorted(snap["watchlist"],
                                    key=lambda w: w.get("ticker") or ""),
                "tickers": tickers,
                # [v1.22.3] Price alerts (the Gerenciar + banner UI).
                "alerts": snap.get("alerts") or [],
                # [v2.0.10] 🔁 recurrence rules (the Agenda's block).
                "recurrences": [self._recurrence_public(snap, r)
                                for r in snap.get("recurrences") or []],
                # [v1.22] Degraded-store banner (corrupt file on disk —
                # writes refused). Null when healthy.
                "store_error": store_error}

    def _ticker_table(self, snap: dict) -> list[dict]:
        """Held + watched tickers with their cached metadata (manage UI).

        Name falls back to the live quote's corp_name when the CVM
        metadata is empty (partial CAD / fetch still running).
        """
        seen: set[str] = set()
        rows: list[dict] = []
        for t in snap["txs"]:
            seen.add(t.get("ticker") or "")
        for w in snap["watchlist"]:
            seen.add(w.get("ticker") or "")
        for ticker in sorted(seen):
            meta = snap["tickers"].get(ticker) or {}
            q = self._quote(ticker)
            rows.append({"ticker": ticker,
                         "name": meta.get("name") or (q.get("name") if q else "") or "",
                         "sector": meta.get("sector") or "",
                         "updated_at": meta.get("updated_at") or ""})
        return rows

    # ── the PM engine ────────────────────────────────────────────────────────

    def _positions_raw(self, txs: list[dict],
                       short_ids: set[str] | None = None) -> dict[str, dict[str, float]]:
        """Chronological PM walk over ONE account's transactions.

        Returns {ticker: {qty, pm, realized}}. Buys blend fees into the
        PM (the Brazilian custo médio); sells realize (price − PM)·q −
        fees and keep the PM on the covered portion.

        [v1.21 fix 1] SHORTS (venda a descoberto) are first-class:
          - a sell beyond the position OPENS a short — the sell price
            becomes the short's PM (its "entry"), so cost = qty·pm is
            negative and lucro = valor − custo prices the open short
            correctly (price down → profit up);
          - a buy against a short COVERS it: realized += (PM − preço)·q;
            an excess buy flips the position long at the buy price;
          - sells adding to an existing short blend the entry prices.
        The transaction id that first pushed the position below zero
        lands on ``short_ids``.
        """
        out: dict[str, dict[str, float]] = {}
        for t in sorted(txs, key=self._tx_order_key):
            tk = t.get("ticker") or ""
            pos = out.setdefault(tk, {"qty": 0.0, "pm": 0.0, "realized": 0.0})
            # [v1.22.3] CORPORATE ACTION — desdobramento / grupamento /
            # bonificação: re-base the quantity and the PM, keep the
            # cost (qty·pm) invariant. No money moved, nothing realized;
            # the SHORT side re-bases identically (a negative qty ×
            # factor stays negative, its entry PM divides). A corp event
            # on a FLAT position is a no-op (nothing to re-base — the
            # tx stays in the ledger for the record).
            # Same-day semantics: _tx_order_key replays corp BEFORE the
            # day's trades (the session already quotes post-action).
            # [v1.28.5] Two new actions:
            #   INPLIT — grupamento COM TROCA DE TICKER (RAIZ4 → RAIZ55):
            #     the position MIGRATES to the new ticker, qty×=f and
            #     PM÷=f (custo total and patrimônio intact — the very
            #     case a fake venda+compra would break). The realized
            #     P&L STAYS on the origin ticker's row (it is history
            #     that happened under the old code; the ladder and the
            #     IR walk mirror this). Factor 1 = pure ticker rename.
            #   RIGHTS — direitos de subscrição recebidos de graça: the
            #     tx's OWN ticker is the rights ticker; qty lands at
            #     PM R$ 0,00 (buy-at-zero math — cost only dilutes).
            if t.get("type") == "corp":
                action = t.get("action")
                f = float(t.get("factor") or 1.0)
                if action == "inplit":
                    nt = (t.get("new_ticker") or "").strip().upper()
                    if (nt and nt != tk and abs(pos["qty"]) > 1e-9
                            and f > 0):
                        tgt = out.setdefault(
                            nt, {"qty": 0.0, "pm": 0.0, "realized": 0.0})
                        moved_qty = pos["qty"] * f
                        moved_cost = pos["qty"] * pos["pm"]  # invariant
                        total_cost = tgt["qty"] * tgt["pm"] + moved_cost
                        tgt["qty"] += moved_qty
                        tgt["pm"] = (total_cost / tgt["qty"]
                                     if abs(tgt["qty"]) > 1e-9 else 0.0)
                        pos["qty"] = 0.0
                        pos["pm"] = 0.0
                elif action == "rights":
                    q = float(t.get("quantity") or 0.0)
                    if q > 0:
                        if pos["qty"] >= -1e-9:
                            total_cost = pos["qty"] * pos["pm"]
                            pos["qty"] += q
                            pos["pm"] = (total_cost / pos["qty"]
                                         if pos["qty"] > 0 else 0.0)
                        else:
                            # free shares against a short: cover at 0
                            covered = min(q, -pos["qty"])
                            pos["realized"] += covered * pos["pm"]
                            pos["qty"] += q
                            if pos["qty"] > 1e-9:
                                pos["pm"] = 0.0   # excess arrived free
                elif abs(pos["qty"]) > 1e-9 and f > 0:
                    pos["qty"] *= f
                    pos["pm"] = pos["pm"] / f
                continue
            q = float(t.get("quantity") or 0.0)
            p = float(t.get("price") or 0.0)
            fees = float(t.get("fees") or 0.0)
            if t.get("type") == "buy":
                if pos["qty"] >= -1e-9:
                    # Long (or flat): the Brazilian custo médio blend.
                    total_cost = pos["qty"] * pos["pm"] + q * p + fees
                    pos["qty"] += q
                    pos["pm"] = total_cost / pos["qty"] if pos["qty"] > 0 else 0.0
                else:
                    # Covering a short (possibly flipping long).
                    covered = min(q, -pos["qty"])
                    excess = q - covered
                    # [v1.22] Fee split on the flip: the covered share
                    # goes to realized; the excess share enters the new
                    # long's PM — the "buy fees enter the PM" rule
                    # applied to the flip (it used to charge the WHOLE
                    # fee to realized and open the long feeless).
                    fee_cov = fees * (covered / q) if q > 0 else fees
                    fee_exc = fees - fee_cov
                    pos["realized"] += covered * (pos["pm"] - p) - fee_cov
                    pos["qty"] += q
                    if pos["qty"] > 1e-9:
                        # the excess opens a long at p + its fee share
                        pos["pm"] = ((p * excess + fee_exc) / excess
                                     if excess > 1e-9 else 0.0)
                    # still short → the average entry price stands
            else:
                if pos["qty"] >= -1e-9:
                    # Selling long (possibly opening a short). ALL sell
                    # fees stay in realized — including the share of a
                    # short-opening sell: that is the pure-short-open
                    # convention (the entry price is the SELL price; the
                    # fee is a cost of getting into the trade), so a
                    # flip decomposes exactly into covered-sell + open.
                    covered = min(q, pos["qty"])
                    pos["realized"] += covered * (p - pos["pm"]) - fees
                    pos["qty"] -= q
                    if pos["qty"] < -1e-9:
                        pos["pm"] = p        # the excess opens a short at p
                else:
                    # Adding to an existing short — blend the entries.
                    old = -pos["qty"]
                    pos["pm"] = (old * pos["pm"] + q * p) / (old + q)
                    pos["qty"] -= q
                    pos["realized"] -= fees
                if short_ids is not None and pos["qty"] < -1e-9:
                    short_ids.add(t.get("id") or "")
        return out

    def _ticker_ladder(self, txs: list[dict],
                       ticker: str) -> list[dict[str, Any]]:
        """[v1.22.3] Per-tx PM ladder for ONE ticker (the position-detail
        drawer, roadmap 7).

        Mirrors ``_positions_raw`` branch-for-branch (same file, same
        engine — never a forked numeric), emitting the running
        (qty, PM, realized delta) after EVERY step so the drawer shows
        how each trade moved the position. The final row's state MUST
        equal ``_positions_raw``'s output for the same txs — pinned by
        the regression suite (ladder final == engine final).
        """
        tk = (ticker or "").strip().upper()
        # [v1.28.5] INPLIT rows concern BOTH tickers: the origin (the
        # position leaves) and the TARGET (the position arrives — the
        # drawer of the new ticker must show where it came from; the
        # ladder's final state stays pinned to the engine's, which does
        # the same move). The ARRIVAL (qty, pm) only the origin's own
        # timeline knows — so it is replayed by the ENGINE ITSELF on
        # the txs strictly before the event (prefix walks; k events →
        # k replays, and no forked numeric ever exists).
        ordered = sorted(txs, key=self._tx_order_key)
        arrivals: dict[str, dict[str, float]] = {}
        for _i, _t in enumerate(ordered):
            if (_t.get("type") == "corp" and _t.get("action") == "inplit"
                    and (_t.get("new_ticker") or "").strip().upper() == tk
                    and (_t.get("ticker") or "").strip().upper() != tk):
                pre = self._positions_raw(ordered[:_i])
                og = pre.get((_t.get("ticker") or "").strip().upper()) or {}
                oq, op = float(og.get("qty") or 0.0), float(og.get("pm") or 0.0)
                f = float(_t.get("factor") or 1.0)
                if abs(oq) > 1e-9 and f > 0:
                    arrivals[_t.get("id") or ""] = {"qty": oq * f,
                                                    "pm": op / f}
        steps = [t for t in ordered
                 if (t.get("ticker") or "").upper() == tk
                 or (t.get("type") == "corp" and t.get("action") == "inplit"
                     and (t.get("new_ticker") or "").strip().upper() == tk)]
        pos = {"qty": 0.0, "pm": 0.0, "realized": 0.0}
        rows: list[dict[str, Any]] = []
        for t in steps:
            delta = 0.0
            row_note = t.get("note") or ""
            if t.get("type") == "corp":
                action = t.get("action") or ""
                f = float(t.get("factor") or 1.0)
                if action == "inplit":
                    nt = (t.get("new_ticker") or "").strip().upper()
                    if nt == tk:
                        # rendering the TARGET: the migrated position
                        # arrives (blended with anything already here)
                        arr = arrivals.get(t.get("id") or "")
                        if arr:
                            total_cost = (pos["qty"] * pos["pm"]
                                          + arr["qty"] * arr["pm"])
                            pos["qty"] += arr["qty"]
                            pos["pm"] = (total_cost / pos["qty"]
                                         if abs(pos["qty"]) > 1e-9 else 0.0)
                    elif abs(pos["qty"]) > 1e-9:
                        # rendering the ORIGIN: the position left
                        pos["qty"] = 0.0
                        pos["pm"] = 0.0
                elif action == "rights":
                    q = float(t.get("quantity") or 0.0)
                    if q > 0:
                        if pos["qty"] >= -1e-9:
                            total_cost = pos["qty"] * pos["pm"]
                            pos["qty"] += q
                            pos["pm"] = (total_cost / pos["qty"]
                                         if pos["qty"] > 0 else 0.0)
                        else:
                            covered = min(q, -pos["qty"])
                            delta = covered * pos["pm"]
                            pos["realized"] += delta
                            pos["qty"] += q
                            if pos["qty"] > 1e-9:
                                pos["pm"] = 0.0
                elif abs(pos["qty"]) > 1e-9 and f > 0:
                    pos["qty"] *= f
                    pos["pm"] = pos["pm"] / f
            else:
                q = float(t.get("quantity") or 0.0)
                p = float(t.get("price") or 0.0)
                fees = float(t.get("fees") or 0.0)
                if t.get("type") == "buy":
                    if pos["qty"] >= -1e-9:
                        total_cost = pos["qty"] * pos["pm"] + q * p + fees
                        pos["qty"] += q
                        pos["pm"] = total_cost / pos["qty"] \
                            if pos["qty"] > 0 else 0.0
                    else:
                        covered = min(q, -pos["qty"])
                        excess = q - covered
                        fee_cov = fees * (covered / q) if q > 0 else fees
                        fee_exc = fees - fee_cov
                        delta = covered * (pos["pm"] - p) - fee_cov
                        pos["realized"] += delta
                        pos["qty"] += q
                        if pos["qty"] > 1e-9:
                            pos["pm"] = ((p * excess + fee_exc) / excess
                                         if excess > 1e-9 else 0.0)
                else:
                    if pos["qty"] >= -1e-9:
                        covered = min(q, pos["qty"])
                        delta = covered * (p - pos["pm"]) - fees
                        pos["realized"] += delta
                        pos["qty"] -= q
                        if pos["qty"] < -1e-9:
                            pos["pm"] = p
                    else:
                        old = -pos["qty"]
                        pos["pm"] = (old * pos["pm"] + q * p) / (old + q)
                        pos["qty"] -= q
                        delta = -fees
                        pos["realized"] -= fees
            rows.append({
                "id": t.get("id") or "",
                "date": t.get("date") or "",
                "type": t.get("type") or "",
                "action": t.get("action") or "",
                "factor": t.get("factor"),
                # [v1.28.5] rights rows carry NO factor (the qty is the
                # story); inplit rows carry the destination ticker.
                "factor_br": _factor_br(t.get("factor") or 0.0)
                if t.get("type") == "corp"
                and t.get("action") != "rights" else None,
                "new_ticker": t.get("new_ticker")
                if t.get("type") == "corp" and t.get("action") == "inplit"
                else None,
                "qty": t.get("quantity"),
                "price": t.get("price"),
                "fees": t.get("fees") or 0.0,
                "delta_realized": round(delta, 2),
                "run_qty": pos["qty"],
                "run_pm": pos["pm"],
                "note": row_note,
            })
        return rows

    def _short_flags(self, store: dict) -> set[str]:
        """[v1.22] Tx ids that first pushed THEIR account's position
        below zero (per-account replay — a global replay would net
        longs against shorts across accounts and flag the wrong txs).

        [v1.22.3] Rides the replay memo (the flags depend only on the
        account's txs; the store revision invalidates with them).
        """
        flags: set[str] = set()
        by_acc: dict[str, list[dict]] = {}
        for t in store.get("txs") or []:
            by_acc.setdefault(t.get("account_id") or "", []).append(t)
        for aid, txs in by_acc.items():
            # [v2.2.0.10] rev= threading sweep — the store's own live
            # revision is pinned explicitly (this caller holds the lock
            # and reads self._store, so the default would resolve to
            # the same counter; the pin documents the contract and
            # joins the sweep's every-caller rule).
            _, shorts = self._replay_for(aid, txs, rev=self._rev)
            flags |= set(shorts)
        return flags

    def _replay_for(self, account_id: str,
                    txs: list[dict], rev: int | None = None
                    ) -> tuple[dict[str, dict[str, float]],
                              frozenset]:
        """[v1.22.3] Memoized per-account replay (roadmap 8).

        Key: (account_id, store revision) — every mutation/reload bumps
        the revision in _save()/_maybe_reload(), so a cached walk can
        never outlive the data it was computed from. Returns FRESH
        copies (the caller may not mutate the cache — the same rule as
        _snapshot). The pure _positions_raw stays the engine; this is
        only the serving layer.
        [v2.2.0.6] openai F8 — ``rev`` is the CALLER'S revision (the
        snapshot's own, for the lock-free walkers like
        _live_eligible). A walk over a rev-10 tx list never publishes
        under rev-11: the guard skips the cache write when the store
        moved, so a racing mutation can neither serve nor PUBLISH a
        stale walk. The under-lock callers keep the default (the live
        counter — consistent by construction inside the lock).
        """
        if rev is None:
            rev = self._rev
        hit = self._replay_cache.get(account_id)
        if hit is not None and hit[0] == rev:
            raw, shorts = hit[1], hit[2]
            return ({tk: dict(p) for tk, p in raw.items()}, shorts)
        shorts: set[str] = set()
        raw = self._positions_raw(txs, shorts)
        frozen = frozenset(shorts)
        if rev == self._rev:
            self._replay_cache[account_id] = (rev, raw, frozen)
        # Cache the ORIGINALS (never handed out again) — the return
        # above/below is always a copy.
        return ({tk: dict(p) for tk, p in raw.items()}, frozen)

    def _short_warnings(self, shorts_before: set[str]) -> list[str]:
        """[v1.22] PT-BR warnings when an edit/delete left new shorts
        open (caller holds the lock, the mutation already happened)."""
        new = self._short_flags(self._store) - shorts_before
        if not new:
            return []
        tickers = sorted({(t.get("ticker") or "") for t in self._store["txs"]
                          if t.get("id") in new})
        return ["Atenção: esta alteração deixou {} transação(ões) em venda "
                "a descoberto ({}) — posições negativas, linhas 🚨 na "
                "tabela de transações.".format(
                    len(new), ", ".join(tickers) or "?")]

    @staticmethod
    def _scope_accounts(snap: dict, scope: str) -> list[dict]:
        """Accounts selected by 'all' | 'user:<id>' | 'account:<id>'."""
        if scope.startswith("user:"):
            uid = scope[5:]
            return [a for a in snap["accounts"] if a.get("user_id") == uid]
        if scope.startswith("account:"):
            aid = scope[8:]
            return [a for a in snap["accounts"] if a.get("id") == aid]
        return list(snap["accounts"])

    def positions(self, scope: str) -> dict:
        self._recurrence_tick()
        """The Carteira page payload: KPIs + position rows + totals + txs."""
        snap = self._snapshot()
        accounts = self._scope_accounts(snap, scope)
        account_ids = {a["id"] for a in accounts}
        user_by_id = {u["id"]: u for u in snap["users"]}

        # Empty-state guidance (the client renders the setup steps).
        if not snap["users"]:
            return {"status": "ok", "empty": "no_users", "positions": [],
                    "txs": [], "kpis": []}
        if not accounts:
            return {"status": "ok", "empty": "no_accounts", "positions": [],
                    "txs": [], "kpis": []}

        txs = [t for t in snap["txs"] if t.get("account_id") in account_ids]
        if not txs:
            return {"status": "ok", "empty": "no_txs", "positions": [],
                    "txs": [], "kpis": []}

        # Per-account positions → merged by ticker (weighted PM).
        # [v1.21 fix 1] short_ids: txs that first pushed a position below
        # zero (the 🚨 flag on the transactions table).
        # [v1.22.3] _replay_for: the memoized per-account walk (store-
        # revision keyed); merged aggregates collect into lists and sum
        # with math.fsum (catastrophic-cancellation-free accumulation).
        merged: dict[str, dict[str, Any]] = {}
        by_account: dict[str, dict[str, dict[str, float]]] = {}
        short_ids: set[str] = set()
        for acc in accounts:
            acc_txs = [t for t in txs if t.get("account_id") == acc["id"]]
            if not acc_txs:
                continue
            raw, acc_shorts = self._replay_for(
                acc["id"], acc_txs, rev=snap["rev"])
            by_account[acc["id"]] = raw
            short_ids |= set(acc_shorts)
            for tk, pos in raw.items():
                m = merged.setdefault(tk, {"qty": 0.0, "cost": 0.0,
                                           "realized": 0.0,
                                           "long": 0.0, "short": 0.0})
                m["qty"] += pos["qty"]
                m["cost"] += pos["qty"] * pos["pm"]
                m["realized"] += pos["realized"]
                if pos["qty"] > 1e-9:
                    m["long"] += pos["qty"]
                elif pos["qty"] < -1e-9:
                    m["short"] += -pos["qty"]

        # Quotes for the union of held tickers (shorts included — a
        # negative position still needs its Valor Hoje).
        held = [tk for tk, m in merged.items() if abs(m["qty"]) > 1e-9]
        self._refresh_quotes(set(held))
        quotes_ok = bool(self._quotes_ok)
        missing = [tk for tk in held if self._quote(tk) is None]
        complete = quotes_ok and not missing

        # [v2.0.19] The per-ticker 12m proventos map (the YOC 12m
        # column's numerator) — portfolio_provents' own entitlement
        # walk, memoized per scope (function-level import: the module
        # imports THIS one at load).
        try:
            from webui.services.portfolio_provents import \
                received_12m_by_ticker as _recv12_map
            _recv12 = _recv12_map(scope)
        except Exception:
            _recv12 = {}
        # [v2.1.10] THE ADJUSTED-COST COLUMN (roadmap): the TOTAL received
        # per ticker (every PAID event — the same entitlement join, no
        # cutoff window) drives PM ajustado = PM − (recebido ÷ qtd) and
        # the yield-on-cost over the ADJUSTED basis.
        # [v2.1.12] THE HONEST BASIS (openai's v2.1.10 caveats, green-lit
        # this round): the book-total division credited the remaining
        # shares with the ENTIRE historical proventos (a 100-bought/
        # 90-sold book read its 10 survivors as if they had pocketed the
        # cash of all 100) and the JCP leg read GROSS while the ledger
        # books NET-of-IRFF. The PER-LOT walk (portfolio_provents.
        # adjusted_cost_by_ticker) attributes every PAID event to the
        # lots ALIVE at the ex-date (JCP at ×0.85), sells remove lots
        # FIFO — the survivors carry only their OWN received cash.
        try:
            from webui.services.portfolio_provents import \
                adjusted_cost_by_ticker as _adjcost_map
            _adjcost = _adjcost_map(scope)
        except Exception:
            _adjcost = {}
        rows: list[dict[str, Any]] = []
        for tk in sorted(held):
            m = merged[tk]
            meta = snap["tickers"].get(tk) or {}
            q = self._quote(tk)
            price = q.get("close") if q else None
            value = price * m["qty"] if price is not None else None
            profit = (value - m["cost"]) if value is not None else None
            # Account label: which accounts hold it (consolidated scopes).
            holders = []
            for acc in accounts:
                pos = by_account.get(acc["id"], {}).get(tk)
                if pos and abs(pos["qty"]) > 1e-9:
                    user = user_by_id.get(acc.get("user_id"))
                    holders.append(" · ".join(x for x in (
                        user["name"] if user else None,
                        acc.get("name")) if x))
            # [v1.22] A ticker held LONG in one account and SHORT in
            # another has no consolidated PM — Σ(qty·pm)/Σqty blends a
            # long base with a short entry into a number that exists in
            # no broker. Honest "—" for PM and Lucro % (qty/cost/value/
            # profit stay: value − cost is still the per-leg profit sum).
            mixed = m["long"] > 1e-9 and m["short"] > 1e-9
            # [v1.22.3] Per-symbol quote date (roadmap 7): an illiquid
            # paper's "Valor Hoje" is its LAST TRADED session, which may
            # lag the map's session_date — the cell carries its own date
            # so the UI can say "cotação de 21/11".
            qdate = (q.get("refdate") or "") if q else ""
            # [v2.0.19] YOC 12m (the roadmap's ask, green-lit this
            # round): the LAST 12 MONTHS of proventos ÷ the position's
            # CURRENT cost (qty × PM) — the yield ladder chip rides the
            # same divyield band the 🪙 Proventos DY 12m column wears.
            # None for mixed books (no consolidated cost basis) and for
            # tickers with nothing received in the window.
            _r12 = _recv12.get(tk)
            _cost = m["cost"] if not mixed else None
            _yoc12 = (float(_r12) / _cost
                      if _r12 and _cost and _cost > 1e-9 else None)
            # [v2.1.12] PM ajustado — PER-LOT (the honest basis): the
            # walk's surviving lots' own cost − their own received cash
            # (JCP líquido de IRRF 15%), ÷ their qty. "The real cost
            # after the dividends paid me back" now reads TRUE PER LOT.
            # Infeasible books (shorts, inplit arrivals — a lot history
            # that lives in another ticker's timeline) and walks that
            # drift from the engine's own position read "—".
            _adj = _adjcost.get(tk) if not mixed else None
            _adj_ok = bool(
                _adj and _adj.get("ok")
                and abs(float(_adj.get("qty") or 0.0) - m["qty"]) <= 1e-6)
            _rt = (float(_adj.get("recv_net") or 0.0)
                   if _adj_ok and _adj.get("recv_net") else None)
            _pm_adj = (float(_adj["pm_adj"])
                       if _adj_ok and _adj.get("pm_adj") is not None
                       else None)
            _yoc_adj = (float(_adj["yoc_adj"])
                        if _adj_ok and _adj.get("yoc_adj") is not None
                        else None)
            row = {
                "ticker": tk,
                "name": meta.get("name") or (q.get("name") if q else "") or tk,
                "sector": meta.get("sector") or "—",
                "pm": None if mixed else
                      (_px(m["cost"] / m["qty"]) if m["qty"] else None),
                "price": _px(price),
                # [v1.28.3] the Valor Hoje (the row's MAIN price)
                # ships the price-band pill — PM stays plain text (the
                # "just apply to main price" rule; PM is a cost basis,
                # not a market price).
                "price_pill": _pill(price),
                "quote_date": qdate or None,
                # [v2.1.15] a LIVE overlay read is never "stale" — the
                # overlay's refdate is the last TRADE's own date, which
                # during a session is TODAY while the synced session_date
                # still reads yesterday's cotahist (the old compare
                # flagged the freshest possible quote as stale).
                "stale_quote": bool(
                    qdate and self._session_date
                    and qdate != self._session_date
                    and not (q or {}).get("live")),
                # the ao-vivo marker rides the row (🟢 next to Valor
                # Hoje — the ⭐ live-quote vocabulary)
                "live_quote": bool((q or {}).get("live")),
                "live_as_of": (q or {}).get("as_of"),
                "received_12m": _r12,
                "received_12m_br": _brl_auto(float(_r12))
                if _r12 else None,
                "yoc_12m": _yoc12,
                # _signed_pct takes the FRACTION (×100 inside)
                "yoc_12m_br": _signed_pct(_yoc12),
                "yoc_12m_chip": _dy_chip(_yoc12),
                # [v2.1.10] the adjusted-cost column's own cells + sort keys.
                "recv_total": _rt,
                "recv_total_br": _brl_auto(float(_rt)) if _rt else None,
                "pm_adj": (_px(_pm_adj) if _pm_adj is not None else None),
                "pm_adj_raw": _pm_adj,
                "yoc_adj": _yoc_adj,
                "yoc_adj_br": _signed_pct(_yoc_adj),
                "yoc_adj_chip": _dy_chip(_yoc_adj),
                "qty": _qty(m["qty"]),
                "raw_qty": m["qty"],
                "short": m["qty"] < -1e-9,
                "mixed": mixed,
                "cost": _brl_auto(m["cost"]),
                "value": _brl_auto(value),
                "profit": _signed_brl(profit),
                "profit_pct": None if mixed else _signed_pct(
                    profit / abs(m["cost"]) if profit is not None
                    and abs(m["cost"]) > 1e-9 else None),
                "accounts": holders,
                # sort keys (raw floats; the formatted cells also parse)
                "_v": value,          # None = no quote → sorts last
            }
            rows.append(row)
        rows.sort(key=lambda r: -(r["_v"] if r["_v"] is not None
                                  else float("-inf")))

        # Totals + KPIs — "—" whenever ANY held ticker lacks a quote (a
        # partial patrimônio would read as a fake loss). Shorts enter
        # with negative qty/value/cost (|cost| anchors the %).
        # [v1.22] SIGNED sum: shorts have NEGATIVE market value and
        # must enter the Patrimônio — the old `if _v >= 0` filter was
        # built to skip the (now dead) -1.0 no-quote sentinel and
        # silently DROPPED every short while keeping its negative cost.
        # `complete` already gates the display when quotes are missing.
        # [v1.22.3] fsum aggregates + GROSS EXPOSURE KPIs (roadmap 7):
        # long = Σ positive market values, short = Σ |negative| — the
        # exposure story a short book needs (patrimônio nets them).
        total_cost = math.fsum(m["cost"] for m in merged.values())
        total_value = math.fsum(r["_v"] for r in rows
                                if r["_v"] is not None)
        total_realized = math.fsum(m["realized"] for m in merged.values())
        gross_long = math.fsum(r["_v"] for r in rows
                               if r["_v"] is not None and r["_v"] > 0)
        gross_short = math.fsum(-r["_v"] for r in rows
                                if r["_v"] is not None and r["_v"] < 0)
        has_short = any(m["qty"] < -1e-9 for m in merged.values())
        lucro = total_value - total_cost if complete else None
        lucro_pct = (lucro / abs(total_cost) * 100.0
                     if lucro is not None and abs(total_cost) > 1e-9 else None)

        kpis = [
            kpi("Patrimônio", _brl_auto(total_value) if complete else "—",
                "Soma das posições ao último pregão com cotação"
                + (f" ({_fmt_date(self._session_date)})"
                   if quotes_ok and self._session_date else "")
                + ". Posições vendidas a descoberto entram negativas."),
            kpi("Custo (PM)", _brl_auto(total_cost),
                "Total original — quantidade × preço médio de compra "
                "(taxas de compra incluídas no PM; eventos corporativos "
                "re-basam quantidade e PM sem alterar o custo total)."),
            # [v2.2.0.8] the user's ask — the Lucro cards wear the SIGN's
            # own color: green positive (NO plus sign — _brl_auto formats
            # positives unsigned), red negative; the tone rides cardHtml.
            kpi("Lucro não realizado",
                _brl_auto(lucro) if complete else "—",
                "Patrimônio − custo das posições abertas.",
                tone=("pos" if (lucro or 0) > 1e-9 else
                      "neg" if (lucro or 0) < -1e-9 else "zero")
                if complete and lucro is not None else None),
            kpi("Lucro %",
                _signed_pct(lucro_pct / 100.0 if lucro_pct is not None
                            else None) if complete else "—",
                "Lucro não realizado sobre o custo."),
            kpi("Lucro realizado", _brl_auto(total_realized),
                "Vendas já efetuadas: (preço de venda − PM) × quantidade "
                "− taxas, acumulado.",
                tone=("pos" if total_realized > 1e-9 else
                      "neg" if total_realized < -1e-9 else "zero")),
        ]
        # [v1.22.3] Exposure cards only when a short book exists — for
        # a long-only book they would just repeat Patrimônio twice.
        if has_short:
            kpis.append(kpi("Exposição long",
                            _brl_auto(gross_long) if complete else "—",
                            "Soma dos valores de mercado das posições "
                            "compradas (bruto, sem abater os shorts)."))
            kpis.append(kpi("Exposição short",
                            _brl_auto(gross_short) if complete else "—",
                            "Soma dos valores absolutos das posições "
                            "vendidas a descoberto (entram negativas no "
                            "patrimônio)."))

        tx_rows, tx_total = self._tx_rows(snap, account_ids, limit=50,
                                          short_ids=short_ids)
        payload: dict[str, Any] = {
            "status": "ok",
            "empty": None,
            "scope_label": self._scope_label(snap, scope, accounts),
            "session_date": _fmt_date(self._session_date) if quotes_ok and
                            self._session_date else None,
            "quotes_ok": quotes_ok,
            "kpis": kpis,
            "positions": rows,
            "totals": {
                "cost": _brl_auto(total_cost),
                "value": _brl_auto(total_value) if complete else "—",
                "profit": _signed_brl(lucro) if complete else "—",
                "profit_pct": _signed_pct(lucro_pct / 100.0
                                          if lucro_pct is not None else None)
                if complete else "—",
                "gross_long": _brl_auto(gross_long) if complete else "—",
                "gross_short": _brl_auto(gross_short) if complete else "—",
            },
            # [v1.22.3] The ledger page-1 (50) + the full count — the
            # Transações view paginates via GET /txs from here on.
            "txs": tx_rows,
            "tx_total": tx_total,
        }
        if not quotes_ok:
            payload["quotes_note"] = _COTAHIST_ERR
        elif missing:
            payload["quotes_note"] = (
                "Sem cotação no cotahist para " + ", ".join(missing)
                + " — o papel pode não ter negócios no histórico "
                "sincronizado (os totais exigem todas as cotações).")
        return payload

    def _scope_label(self, snap: dict, scope: str, accounts: list[dict]) -> str:
        if scope.startswith("account:"):
            acc = accounts[0] if accounts else {}
            user = next((u for u in snap["users"]
                         if u.get("id") == acc.get("user_id")), None)
            parts = [user["name"] if user else "", acc.get("name") or ""]
            if acc.get("broker"):
                parts.append(acc["broker"])
            return " · ".join(p for p in parts if p) or "Carteira"
        if scope.startswith("user:"):
            user = next((u for u in snap["users"]
                         if u.get("id") == scope[5:]), None)
            return (user["name"] if user else "Usuário") + " · todas as contas"
        return "Geral — todos os usuários e contas"

    def _tx_rows(self, snap: dict, account_ids: set[str],
                 limit: int = 200, short_ids: set[str] | None = None,
                 *, page: int = 1,
                 ticker: str = "", ttype: str = "",
                 date_from: str = "", date_to: str = "",
                 query: str = "") -> tuple[list[dict[str, Any]], int]:
        """Transactions for the scope — chronological ASC (oldest first).

        [v1.21 fix 1] The default order is date ASCENDING (the ledger
        reading order); the 200-row cap keeps the MOST RECENT 200 and
        then flips them for display. Flags: ``short`` (this sell first
        pushed the position below zero — 🚨) and ``zero`` (price
        R$ 0,00 — bonificação — ⚠️).

        [v1.22.3] FILTERS + PAGINATION (roadmap 7): ticker / type
        (buy|sell|corp) / date window / free-text (ticker or note,
        case-insensitive) narrow BEFORE paging; ``page`` is 1-based
        over the FILTERED list, newest-last, page size = limit. Returns
        (page rows, filtered total) so the UI can render "1 de 4 · 173
        transações". The old behavior (newest 200, oldest first) is
        page 1 with no filters and limit=200.
        """
        acc_by_id = {a["id"]: a for a in snap["accounts"]}
        user_by_id = {u["id"]: u for u in snap["users"]}
        rows = [t for t in snap["txs"] if t.get("account_id") in account_ids]
        # [v1.22.3] Filters (applied on the raw txs, before ordering).
        # [v1.22.4] The ticker filter is a PREFIX — "KL" lists KLBN4 and
        # KLBN11 while the user is still typing (the old exact match +
        # 4-8 char validation 400'd mid-keystroke and wiped the view).
        if ticker:
            up = ticker.upper()
            rows = [t for t in rows
                    if (t.get("ticker") or "").upper().startswith(up)]
        if ttype:
            rows = [t for t in rows if t.get("type") == ttype]
        if date_from:
            rows = [t for t in rows if (t.get("date") or "") >= date_from]
        if date_to:
            rows = [t for t in rows if (t.get("date") or "") <= date_to]
        if query:
            needle = query.strip().lower()
            if needle:
                rows = [t for t in rows
                        if needle in (t.get("ticker") or "").lower()
                        or needle in (t.get("note") or "").lower()]
        total = len(rows)
        # [v1.22] Ascending + stable, the SAME total order as the replay
        # (date, created_at, seq — the uuid tiebreak scrambled same-
        # second rows); paginate the NEWEST-last list from the END.
        rows.sort(key=self._tx_order_key)
        if page < 1:
            page = 1
        end = total - (page - 1) * limit      # slice end (exclusive)
        start = end - limit
        recent = rows[max(0, start):end] if end > 0 else []
        # [v2.0.19] NEWEST-FIRST within the page (the user's ask:
        # "newer to older should be default to that table") — the
        # paging semantics stay (page 1 = the newest block), the
        # display order flips so the newest transaction is the FIRST
        # row; the 🗓️ Data click-sort still works both ways.
        recent.reverse()
        short_ids = short_ids or set()
        out = []
        for t in recent:
            acc = acc_by_id.get(t.get("account_id") or "")
            user = user_by_id.get(acc.get("user_id") or "") if acc else None
            if t.get("type") == "corp":
                # [v1.22.3] Corporate action row: the factor IS the cell
                # (×2,00 · ×0,50 · ×1,10) — no money columns exist.
                # [v1.28.5] rights: the qty of rights received is the
                # cell; inplit: the cell reads OLD → NEW with the factor.
                _act = t.get("action") or ""
                if _act == "rights":
                    _qty_cell = _qty(t.get("quantity") or 0.0)
                    _factor_cell = _qty_cell
                elif _act == "inplit":
                    _factor_cell = (
                        f"{(t.get('ticker') or '')} → "
                        f"{(t.get('new_ticker') or '')} "
                        f"{_factor_br(t.get('factor') or 0.0)}")
                    _qty_cell = _factor_cell
                else:
                    _factor_cell = _factor_br(t.get("factor") or 0.0)
                    _qty_cell = _factor_cell
                out.append({
                    "id": t["id"],
                    "date": _fmt_date(t.get("date")),
                    "date_iso": t.get("date") or "",
                    "ticker": t.get("ticker"),
                    "account": " · ".join(x for x in (
                        user["name"] if user else None,
                        acc.get("name") if acc else None) if x) or "—",
                    "account_id": t.get("account_id") or "",
                    "type": "corp",
                    "action": _act,
                    "factor": t.get("factor") or 0.0,
                    "factor_br": _factor_cell,
                    "new_ticker": t.get("new_ticker") if _act == "inplit"
                        else None,
                    "qty": _qty_cell,
                    "quantity": float(t.get("quantity") or 0.0),
                    "price": None,
                    "raw_price": None,
                    # [v2.0.12] corp rows carry NO price to color (the
                    # factor IS the cell — the Preço column paints
                    # plain —; the pill key rides for contract parity).
                    "price_pill": None,
                    "zero": False,
                    "short": t.get("id") in short_ids,
                    "fees": "—",
                    "raw_fees": 0.0,
                    "total": "—",
                    "note": t.get("note") or "",
                })
                continue
            # [v1.22.3] row_total — the per-row money column (the
            # outer ``total`` is the FILTERED COUNT the pager returns;
            # the shadowing fed the count to the UI as 3000.0).
            row_total = (t["quantity"] * t["price"]
                         + (t["fees"] if t.get("type") == "buy"
                            else -t["fees"]))
            out.append({
                "id": t["id"],
                "date": _fmt_date(t.get("date")),
                "date_iso": t.get("date") or "",
                "ticker": t.get("ticker"),
                "account": " · ".join(x for x in (
                    user["name"] if user else None,
                    acc.get("name") if acc else None) if x) or "—",
                "account_id": t.get("account_id") or "",
                "type": t.get("type"),
                "qty": _qty(t["quantity"]),
                "quantity": t["quantity"],
                "price": _px(t["price"]),
                "raw_price": t["price"],
                # [v2.0.12] the user's ask: the Preço column applies the
                # Ações price-band palette (the same {pill, text, range}
                # every main price wears — contract.price_pill). A
                # R$ 0,00 bonificação carries NO pill (there is no band
                # for a zero — the ⚠️ zero flag on the date cell already
                # tells the story).
                "price_pill": _pill(t["price"]) if t.get("price")
                else None,
                "zero": not t.get("price"),
                "short": t.get("id") in short_ids,
                "fees": _brl2(t["fees"]) if t.get("fees") else "—",
                "raw_fees": t.get("fees") or 0.0,
                "total": _brl2(row_total),
                "note": t.get("note") or "",
            })
        return out, total

    # ── the Painel widget payload ────────────────────────────────────────────

    @staticmethod
    def _held_tickers(snap: dict) -> set[str]:
        """[v2.0.18] Every ticker the book's QUOTES need warmed: the tx
        tickers PLUS the inplit DESTINATION codes — the user's bug
        report ("i added funds and insplit from RAIZ4 into RAIZ55 to one
        of my ⭐ Exibir esta conta no Painel — eversince, data on painel
        for this account is blank"): the replayed positions live on the
        NEW code (RAIZ55), but the overview/directory warmers read only
        the tx ``ticker`` field (RAIZ4), so the new code's quote was
        never fetched, ``complete`` went False and the account's
        Patrimônio/Lucro cells rendered blank. The corp-replay
        positions are keyed by destination — the warmer follows."""
        held = {t.get("ticker") for t in snap["txs"] if t.get("ticker")}
        held |= {t.get("new_ticker") for t in snap["txs"]
                 if t.get("type") == "corp" and t.get("action") == "inplit"
                 and t.get("new_ticker")}
        return held

    def overview(self) -> dict:
        """[v1.21] Watched accounts + watchlist tickers for the Painel.

        Rendered by loadPortfolioWidget() (app.js) — the section hides
        itself entirely when nothing is watched (the landing page stays
        exactly as v1.19 left it for users without carteira data).

        [v1.21 fix 1] The watched accounts are GROUPED BY USER with a
        per-user subtotal (2+ accounts) — different users are never
        summed together. The Lucro % is the RATIO through _signed_pct
        (the old call pre-multiplied by 100 — a -29,11% read as
        -2.911,00%).
        """
        snap = self._snapshot()
        watched = [a for a in snap["accounts"] if a.get("watch")]
        watch_tickers = [w.get("ticker") for w in snap["watchlist"]]
        if not watched and not watch_tickers:
            return {"status": "ok", "has_data": False}

        user_by_id = {u["id"]: u for u in snap["users"]}
        # [v2.0.18] _held_tickers — the inplit DESTINATION joins the
        # warm set (the RAIZ4→RAIZ55 blank-account bug; see the helper).
        held_tickers = self._held_tickers(snap)
        needed = set(watch_tickers) | (held_tickers if watched else set())
        self._refresh_quotes(needed)
        quotes_ok = bool(self._quotes_ok)

        # ── watched accounts, grouped by user ──
        # Pre-compute each watched account's raw positions ONCE (the
        # [v1.22.3] replay memo — same store revision, same walk).
        raw_by_acc: dict[str, dict[str, dict[str, float]]] = {}
        txs_by_acc: dict[str, list[dict]] = {}
        for acc in watched:
            txs = [t for t in snap["txs"] if t.get("account_id") == acc["id"]]
            txs_by_acc[acc["id"]] = txs
            raw_by_acc[acc["id"]] = self._replay_for(
                acc["id"], txs, rev=snap["rev"])[0]

        def _acc_kpis(acc: dict, raw: dict) -> dict[str, Any]:
            cost = math.fsum(p["qty"] * p["pm"] for p in raw.values())
            value_parts: list[float] = []
            complete = quotes_ok
            for tk, p in raw.items():
                if abs(p["qty"]) <= 1e-9:
                    continue
                q = self._quote(tk)
                if q and q.get("close") is not None:
                    value_parts.append(q["close"] * p["qty"])
                else:
                    complete = False
            value = math.fsum(value_parts)
            realized = math.fsum(p["realized"] for p in raw.values())
            lucro = (value - cost) if complete else None
            return {
                "value": _brl_auto(value) if complete else None,
                "profit": _signed_brl(lucro) if complete else None,
                # _signed_pct takes the RATIO — no ×100 here (the fix);
                # |cost| anchors the % (short books carry negative cost).
                "profit_pct": _signed_pct(
                    lucro / abs(cost) if lucro is not None
                    and abs(cost) > 1e-9 else None),
                "realized": _signed_brl(realized),
            }

        # Group rows by user (creation order), then account name.
        groups: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for acc in sorted(watched,
                          key=lambda a: (a.get("created_at") or "",
                                         a.get("name") or "")):
            uid = acc.get("user_id") or "?"
            if uid not in groups:
                user = user_by_id.get(uid)
                groups[uid] = {"user": user["name"] if user else "—",
                               "accounts": []}
                order.append(uid)
            user = user_by_id.get(uid)
            label = " · ".join(x for x in (user["name"] if user else None,
                                           acc.get("name")) if x)
            groups[uid]["accounts"].append({
                "id": acc["id"],
                "label": label,
                **_acc_kpis(acc, raw_by_acc[acc["id"]]),
            })

        # Per-user subtotal (2+ watched accounts) — NEVER across users.
        for uid in order:
            g = groups[uid]
            if len(g["accounts"]) < 2:
                g["subtotal"] = None
                continue
            g_cost_parts: list[float] = []
            g_value_parts: list[float] = []
            g_realized_parts: list[float] = []
            complete = quotes_ok
            for acc in watched:
                if acc.get("user_id") != uid:
                    continue
                raw = raw_by_acc[acc["id"]]
                g_cost_parts.extend(p["qty"] * p["pm"] for p in raw.values())
                g_realized_parts.extend(p["realized"] for p in raw.values())
                for tk, p in raw.items():
                    if abs(p["qty"]) <= 1e-9:
                        continue
                    q = self._quote(tk)
                    if q and q.get("close") is not None:
                        g_value_parts.append(q["close"] * p["qty"])
                    else:
                        complete = False
            g_cost = math.fsum(g_cost_parts)
            g_value = math.fsum(g_value_parts)
            g_realized = math.fsum(g_realized_parts)
            g_lucro = (g_value - g_cost) if complete else None
            g["subtotal"] = {
                "id": None,
                "label": groups[uid]["user"] + " · subtotal",
                "value": _brl_auto(g_value) if complete else None,
                "profit": _signed_brl(g_lucro) if complete else None,
                "profit_pct": _signed_pct(
                    g_lucro / abs(g_cost) if g_lucro is not None
                    and abs(g_cost) > 1e-9 else None),
                "realized": _signed_brl(g_realized),
            }

        # ── watchlist tickers (live KPIs) ──
        # [v1.28.3] the 52-week range joins the row ("add more info like
        # max and min 52 weeks") — ONE range_52w() call for the whole
        # watchlist; a symbol absent from the window degrades per-ticker
        # ("—" cells), and a down cotahist leaves the columns empty
        # without touching the rest of the box.
        # The row completes its read: SETOR (the cadastro's cached CVM
        # sector) + the day's Mín/Máx (the quote's own session high/low)
        # + the 52-week pair closed by Var. (52) — the table reads
        # Ticker · Nome · Setor · Preço · Mín (dia) · Máx (dia) ·
        # Var. (dia) · Mín (52) · Máx (52) · Var. (52).
        r52: dict[str, dict[str, Any]] = {}
        s52: dict[str, list[float]] = {}
        # [v2.1.10] THE TARGETS (portfolio.watch_targets — the Alvo
        # column's own settings map, edited from the cell itself).
        from webui.services.settings import settings_service as _ssvc
        _targets: dict[str, float] = _ssvc().get(
            "portfolio.watch_targets") or {}
        if watch_tickers:
            res = _range_52w(sorted(set(watch_tickers)))
            if res.get("status") == "ok":
                r52 = {r["ticker"]: r for r in res.get("symbols", [])}
            # [v1.28.3] the 52-week CLOSE series — the SAME window the
            # range reads (first point kept = the ~52-weeks-ago close,
            # last = the quoted price), ONE call for the whole list; it
            # feeds Var. (52) and degrades per-ticker like the range.
            res = _series_52w(sorted(set(watch_tickers)))
            if res.get("status") == "ok":
                s52 = {s["ticker"]: s["points"]
                       for s in res.get("symbols", []) if s.get("points")}
        tk_rows: list[dict[str, Any]] = []
        for tk in sorted(set(watch_tickers)):
            meta = snap["tickers"].get(tk) or {}
            q = self._quote(tk)
            rng = r52.get(tk) or {}
            pts52 = s52.get(tk) or []
            # Var. (52) — the 52-week variation: the window's first
            # close vs the last (None when the series is too short).
            var_52 = (pts52[-1] / pts52[0] - 1.0
                      if len(pts52) >= 2 and pts52[0] else None)
            tk_rows.append({
                "ticker": tk,
                "name": meta.get("name") or (q.get("name") if q else "") or tk,
                # SETOR after the name — the CVM/FCA sector cached in
                # the cadastro ("" until the background meta refresh
                # lands → the client renders "—").
                "sector": (meta.get("sector") or "").strip() or None,
                # [v2.0.20] the currency rides the Preço (the user's ask:
                # "to Preço column add currency like R$, atm its just
                # value") — adaptive decimals kept (penny stocks carry 4).
                "price": (("R$ " + _px(q.get("close")))
                          if q and q.get("close") is not None else None),
                # [v2.0.18] Fech. Anterior + Abertura — the columns the
                # user asked after Preço ("add after the column Preço,
                # Fechamento Anterior (display Fech. Anterior) and
                # Abertura") — the quote's OWN previous close + the
                # session's first trade, plain like the other min/max
                # (the main-price-only pill rule stays).
                "prev_close": _brl2(q.get("prev_close"))
                    if q and q.get("prev_close") is not None else None,
                "open": _brl2(q.get("open"))
                    if q and q.get("open") is not None else None,
                # the MAIN price's band pill — Máx/Mín (dia/52) stay
                # plain (the user's main-price-only rule).
                "price_pill": (_pill(q.get("close"))
                               if q and q.get("close") is not None else None),
                "variation": _signed_pct(
                    q.get("variation_pct") / 100.0
                    if q and q.get("variation_pct") is not None else None),
                # the day's Mín/Máx (the quote's OWN session high/low)
                # BEFORE the 52-week pair, which reads Mín-first.
                "low_day": _brl2(q.get("day_low"))
                    if q and q.get("day_low") is not None else None,
                "high_day": _brl2(q.get("day_high"))
                    if q and q.get("day_high") is not None else None,
                "low_52": _brl2(rng["low_52"])
                    if rng.get("low_52") is not None else None,
                "high_52": _brl2(rng["high_52"])
                    if rng.get("high_52") is not None else None,
                "var_52": _signed_pct(var_52) if var_52 is not None else None,
                # [v2.0.20] The RAW values ride every row — the ⭐
                # table's click-sort needs numbers (the v2.0.19 columns
                # were PT-BR strings; string-sorting "9,90" above
                # "10,05" is exactly the transações bug the user just
                # had fixed). One raw per sortable column.
                "price_raw": q.get("close") if q else None,
                "prev_close_raw": (q.get("prev_close")
                                    if q else None),
                "open_raw": q.get("open") if q else None,
                "low_day_raw": q.get("day_low") if q else None,
                "high_day_raw": q.get("day_high") if q else None,
                "low_52_raw": rng.get("low_52"),
                "high_52_raw": rng.get("high_52"),
                "variation_raw": (q.get("variation_pct")
                                  if q else None),
                "var_52_raw": var_52 * 100.0 if var_52 is not None else None,
            })
            # [v2.1.10] THE TARGET CELLS (the Alvo column): the raw
            # value, the pre-formatted read (target + distance) and the
            # hit flag (the quote reached the user's number).
            # [v2.1.12] openai's ⭐ Alvo direction: the target owns a
            # SIDE — "acima" reads 🎯 when the close RISES to it (a
            # sell target), "abaixo" when the close FALLS to it (a buy
            # target). The old `close >= target` hit test lit a BUY
            # target below the current price on day one. A bare number
            # (the legacy shape) infers the side from the close each
            # render (target above = sell target, below = buy target).
            try:
                _tg = _targets.get(tk)
                _close = (q.get("close") if q else None)
                _dir: str | None = None
                if isinstance(_tg, dict):
                    _p = _tg.get("price")
                    _d = str(_tg.get("dir") or "").strip().lower()
                    if _d in ("acima", "abaixo"):
                        _dir = _d
                    _tg = _p if isinstance(
                        _p, (int, float)) and not isinstance(_p, bool) \
                        else None
                if isinstance(_tg, (int, float)) and _tg > 0:
                    tk_rows[-1]["target_raw"] = float(_tg)
                    tk_rows[-1]["target_br"] = _brl2(float(_tg))
                    if _close is not None:
                        if _dir is None:
                            _dir = ("acima" if float(_tg) >= _close
                                    else "abaixo")
                        tk_rows[-1]["target_dir"] = _dir
                        tk_rows[-1]["target_dist_pct"] = _signed_pct(
                            _close / float(_tg) - 1.0)
                        tk_rows[-1]["target_hit"] = bool(
                            _close >= float(_tg) - 1e-9
                            if _dir == "acima"
                            else _close <= float(_tg) + 1e-9)
            except Exception:
                pass
        tk_rows = [r for r in tk_rows if r["ticker"]]

        # [v2.0.18] The ⭐ COLUMN manager payload (the user's ask): the
        # resolved home.watch_columns order rides the payload (the
        # client renders THE TABLE from it), with the catalog for the
        # ⚙️ box's ⭐ section (add/remove/reorder — the same manage flow
        # as the three card sets).
        watch_columns = _watch_columns_setting()
        payload: dict[str, Any] = {
            "status": "ok",
            "has_data": True,
            "session_date": _fmt_date(self._session_date)
            if quotes_ok and self._session_date else None,
            "groups": [groups[uid] for uid in order],
            "tickers": tk_rows,
            "watch_columns": watch_columns,
            "watch_column_catalog": [
                {"key": k, "title": t} for k, t in _WATCH_COLUMNS],
        }
        if not quotes_ok:
            payload["quotes_note"] = _COTAHIST_ERR
        return payload

    # ── [v2.0.19] ⭐ fundamentos — the 14 fundamentals columns' lazy map ─────
    #    The valuation ratios' own keys (TTM), per watchlist ticker,
    #    FORMATTED server-side (the same _fmt specs the Fundamentalista
    #    page renders), memoized in-process 15 min: the ratios walk is
    #    heavier than the quote read and must not hold the Painel's
    #    first paint — the client fetches this AFTER the table renders.
    #    [v2.0.20] every cell also ships its RAW value (the ⭐ table's
    #    click-sort reads numbers — the Google-Sheets-ladder chips below
    #    read them too) and its COLOR chip: the user's own conditional-
    #    formatting ladders (skills/_colors/* — the same schemes the
    #    Comparação grid wears), applied per column family.

    # (ratios key, column key, format) — the format drives the cell:
    # "num" 2 decimals, "brl" R$ per-share, "pct" a percentage.
    _FUND_COLUMNS: tuple[tuple[str, str, str], ...] = (
        ("p_l", "pl", "num"),
        ("lpa", "lpa", "brl"),
        ("p_vpa", "p_vp", "num"),
        ("vpa", "vpa", "brl"),
        ("roe", "roe", "pct"),
        ("roa", "roa", "pct"),
        ("roic", "roic", "pct"),
        ("net_margin", "m_liq", "pct"),
        ("ebitda_margin", "m_ebitda", "pct"),
        ("dividend_yield", "dy", "pct"),
        ("dpa", "dpa", "brl"),
        ("current_ratio", "liq_corr", "num"),
        ("cash_ratio", "liq_imed", "num"),
        ("net_debt_ebitda", "dl_ebitda", "num"),
    )

    # [v2.0.20] the color ladder per ratios key — the user's own
    # Google-Sheets schemes (one import per ladder; never raises — a
    # broken import just leaves the cell chip-less plain).
    @staticmethod
    def _fund_chip(rkey: str, v: float | None) -> dict | None:
        try:
            if rkey in ("p_l",):
                from skills._colors.multiples import pl_psr_range_color
                return pl_psr_range_color(v)
            if rkey in ("p_vpa",):
                from skills._colors.multiples import pvp_range_color
                return pvp_range_color(v)
            if rkey in ("vpa",):
                from skills._colors.multiples import ebit_ebitda_range_color
                return ebit_ebitda_range_color(v)
            if rkey in ("net_debt_ebitda",):
                from skills._colors.multiples import dl_ebitda_range_color
                return dl_ebitda_range_color(v)
            if rkey == "lpa":
                from skills._colors.multiples import lpa_range_color
                return lpa_range_color(v)
            if rkey in ("roe", "roa", "roic"):
                from skills._colors.profitability import (
                    profitability_range_color)
                return profitability_range_color(v)
            if rkey in ("net_margin", "ebitda_margin"):
                from skills._colors.margins import margins_range_color
                return margins_range_color(v)
            if rkey == "dividend_yield":
                from skills._colors.divyield import divyield_range_color
                return divyield_range_color(v)
            if rkey == "dpa":
                from skills._colors.dpa import dpa_range_color
                return dpa_range_color(v)
            if rkey in ("current_ratio", "cash_ratio"):
                from skills._colors.liquidity import liquidity_range_color
                return liquidity_range_color(v)
        except Exception:
            return None
        return None

    def watch_fundamentals(self) -> dict:
        """The ⭐ fundamentals map — {ticker: {column: {text, raw, chip}}}.

        Per-key degradation: a ticker the ratios walk can't serve
        (no price, no statements, a fund) rides the map with an
        ``_error`` the client renders as "—" cells with the honest
        tooltip. Never raises. [v2.0.20] the map carries each cell's
        RAW value + the ladder chip beside the formatted text, and the
        payload rides a ``signature`` (the sorted watchlist) so the
        browser cache can invalidate when the list changes — an import
        failure is ``ok: False`` (the client retries on the next
        render), never a successful empty map.
        """
        snap = self._snapshot()
        watch = sorted({w.get("ticker") for w in snap.get("watchlist", [])
                        if w.get("ticker")})
        now = time.monotonic()
        # [v2.2.0.9] G17 — THE ROOT RIDES BOTH MEMO KEYS: captured ONCE
        # here (the G16 lesson — a root switch mid-walk must not split
        # the memo identity between its read and its write) and shared
        # with _fin_ttm_ratios below; a different data root is a miss,
        # never the previous root's map/TTM rows.
        root_key = _data_root_key()
        hit = _FUND_MEMO.get((root_key, tuple(watch)))
        if hit and now - hit[0] < _FUND_TTL:
            return hit[1]
        from webui.services._fmt import brl2 as _fbrl2, pct as _fpct
        out: dict[str, dict[str, Any]] = {}

        # [v2.1.3] THE FINANCEIRO TTM FALLBACK — the user's report
        # ("its not displaying info for ROE, ROA, Margem liq but it does
        # have those datas computed on …/financeiro"). [v2.2.0.1] THE
        # ROOT CAUSE IS FIXED at the source: the calculations registry
        # now CARRIES THE SIGN on roe/roa/margins (a negative ROE over
        # a positive PL is a real number — exactly the Financeiro tab's
        # own compute_ratios semantics), so a loss-making ticker's ⭐
        # cells fill from the SAME ratios walk as its company page —
        # the per-ticker "[financials] TTM: Fetching quarterly data…"
        # walk no longer fires for them (the RAPT4 case). The fallback
        # REMAINS for the other failure mode it also served: a ticker
        # with no PRICE at all (the ratios walk gates on the price
        # chain; the TTM computes from statements alone).
        _FIN_FALLBACK: dict[str, str] = {
            "roe": "roe", "roa": "roa",
            "net_margin": "marg_liquida",
            "ebitda_margin": "marg_ebitda",
        }

        def _fin_ttm_ratios(tk: str) -> dict[str, Any]:
            # [v2.1.13.1] the per-ticker memo (see _FIN_TTM_MEMO's
            # note) — the whole walk (quarterly fetch + TTM compute)
            # runs ONCE per ticker per day, not once per
            # watch_fundamentals miss. A SUCCESS caches for 24h; a
            # failure/blank caches for 10 min (a transient engine
            # hiccup self-heals on the next load — a broken ticker
            # still can't re-fire the walk every single page).
            # [v2.2.0.9] G17 — the key carries the root (captured by
            # the enclosing watch_fundamentals): another root's TTM
            # walk is its own memo entry.
            _now = time.monotonic()
            _hit = _FIN_TTM_MEMO.get((root_key, tk))
            if _hit:
                _ttl = _FIN_TTM_TTL if _hit[1] else 600.0
                if _now - _hit[0] < _ttl:
                    return _hit[1]
            out: dict[str, Any] = {}
            try:
                from skills.cvm.financials.modes.ttm import ttm as _ttm_mode
                from skills._base import engine_cache_scope as _ecs
                with _ecs():
                    data = _ttm_mode(company=tk, periods=1)
                if data.get("status") == "ok":
                    periods = data.get("periods") or []
                    out = ((periods[-1].get("ratios") or {})
                           if periods else {})
            except Exception:
                out = {}
            _FIN_TTM_MEMO[(root_key, tk)] = (_now, out)
            return out

        try:
            from webui.services.valuation import ValuationService
            from skills._base import engine_cache_scope
            vs = ValuationService()
            for tk in watch:
                try:
                    with engine_cache_scope():
                        r = vs._ratios(tk)
                    had_error = "_error" in r
                    err_txt = str(r.get("_error") or "sem dados")[:140]
                    if had_error:
                        # the price gate is not a wall: the Financeiro
                        # TTM computes from statements alone, so the
                        # mapped cells still get their shot before the
                        # row concedes to the honest error.
                        r = {}
                    row: dict[str, Any] = {}
                    fin_cache: dict[str, Any] = {}
                    fallback_hit = False
                    for rkey, ckey, fmt in self._FUND_COLUMNS:
                        v = r.get(rkey)
                        if v is None or isinstance(v, bool):
                            fk = _FIN_FALLBACK.get(rkey)
                            if fk:
                                if not fin_cache:
                                    fin_cache = _fin_ttm_ratios(tk)
                                fv = fin_cache.get(fk)
                                if fv is not None and not isinstance(fv, bool):
                                    v = float(fv)
                                    fallback_hit = True
                        if v is None or isinstance(v, bool):
                            row[ckey] = None
                            continue
                        f = float(v)
                        text = (_fbrl2(f) if fmt == "brl"
                                else _fpct(f * 100.0) if fmt == "pct"
                                else fmt_num(f, decimals=2))
                        # [v2.0.20] the RAW + the ladder chip ride the
                        # cell object (text + raw + chip — the client
                        # renders the chip, sorts by the raw).
                        row[ckey] = {"text": text, "raw": f,
                                     "chip": self._fund_chip(rkey, f)}
                    row["_price_date"] = str(r.get("price_date") or "")
                    if had_error and not fallback_hit:
                        # nothing the statements could serve either — the
                        # honest degraded row (the old behavior).
                        out[tk] = {"_error": err_txt or "sem dados"}
                        continue
                    out[tk] = row
                except Exception as e:
                    out[tk] = {"_error": type(e).__name__}
        except Exception as e:            # the import itself — never raise
            # [v2.0.20] openai 5 — an import failure is a FAILED load,
            # not a successful empty map: the client shows the honest
            # degraded state and retries on the next render (the old
            # ``ok: True`` froze the "…" placeholder forever).
            return {"ok": False, "tickers": {}, "error": str(e)[:120],
                    "signature": ",".join(watch)}
        payload = {"ok": True, "tickers": out,
                   "signature": ",".join(watch)}
        _FUND_MEMO[(root_key, tuple(watch))] = (time.monotonic(), payload)
        return payload

    # ── the Carteira landing/user pages payload ──────────────────────────────

    def directory(self) -> dict:
        self._recurrence_tick()
        """[v1.21 fix 1] Users → accounts tree with live KPIs.

        Powers the Carteira landing page (the USERS cards — totals of
        their accounts) and the user page (the ACCOUNTS cards). Sums are
        PER USER ONLY (accounts of the same user add up; users never do).
        """
        snap = self._snapshot()
        if not snap["users"]:
            return {"status": "ok", "empty": "no_users", "users": []}

        held = self._held_tickers(snap)
        if held:
            self._refresh_quotes(held)
        quotes_ok = bool(self._quotes_ok)

        tx_count: dict[str, int] = {}
        txs_by_acc: dict[str, list[dict]] = {}
        for t in snap["txs"]:
            aid = t.get("account_id") or ""
            txs_by_acc.setdefault(aid, []).append(t)
            tx_count[aid] = tx_count.get(aid, 0) + 1

        # [v2.2.1.17] F6/U2 — THE ONE-WALK BATCH: the .16 helper called
        # resumo_report(scope) PER ACCOUNT and PER USER — A+U full
        # walks (each re-copying the snapshot, re-scanning the market
        # calendar and re-reading both baseline closes), the ~5s
        # /webui/carteira load the user reported. The batch shares the
        # whole machinery ONE time; the per-scope slice stays
        # resumo_report's own (same items, same completeness notes).
        _resumo_by_scope: dict[str, list[dict[str, Any]]] = {}
        try:
            from webui.services.portfolio_perf import resumo_batch
            _scopes = ([f"account:{a['id']}" for a in snap["accounts"]]
                       + [f"user:{u['id']}" for u in snap["users"]])
            _batch = resumo_batch(_scopes)
            # the user's own order — dia · mês · ano · total, the
            # caixa cell closing the band (the ask's list, not the
            # resumo grid's own patrimônio-first order)
            _want = ("Resultado (dia)", "Resultado (mês)",
                     "Resultado (ano)", "Resultado (total)",
                     "Caixa disponível")
            for _sc, _rep in (_batch or {}).items():
                _by_code = {it.get("code"): it
                            for it in ((_rep or {}).get("items") or [])}
                _resumo_by_scope[_sc] = [_by_code[c] for c in _want
                                         if c in _by_code]
        except Exception:
            _resumo_by_scope = {}

        def _resumo_items(scope: str) -> list[dict[str, Any]]:
            """[v2.2.1.16] THE USER'S ASK — the five reads the usuario/
            carteira cards carry on /webui/carteira + /webui/carteira/
            usuario (📈 Resultado (dia) · 🗓️ (mês) · 📅 (ano) · 🎯
            (total) · 💰 Caixa disponível): the SAME scope-locked walk
            the 💼 resumo widget owns (resumo_report — its honest
            completeness notes ride each item), sliced to the five the
            ask named (Patrimônio already lives on the card). A failed
            scoped read answers the EMPTY list — the card's classic
            trio still renders, the missing cells simply don't (the
            failure's own surface is the resumo widget/route, never a
            half-dead directory). [v2.2.1.17] the reads come from the
            ONE batch walk above (F6)."""
            return _resumo_by_scope.get(scope) or []

        def _account_row(acc: dict) -> dict[str, Any]:
            txs = txs_by_acc.get(acc["id"], [])
            raw = self._replay_for(
                acc["id"], txs, rev=snap["rev"])[0]
            cost_parts: list[float] = []
            value_parts: list[float] = []
            realized_parts: list[float] = []
            assets = 0
            complete = quotes_ok
            for tk, p in raw.items():
                realized_parts.append(p["realized"])
                if abs(p["qty"]) <= 1e-9:
                    continue
                assets += 1
                cost_parts.append(p["qty"] * p["pm"])
                q = self._quote(tk)
                if q and q.get("close") is not None:
                    value_parts.append(q["close"] * p["qty"])
                else:
                    complete = False
            cost = math.fsum(cost_parts)
            value = math.fsum(value_parts)
            realized = math.fsum(realized_parts)
            lucro = (value - cost) if complete else None
            return {
                "id": acc["id"],
                "name": acc.get("name") or "",
                "broker": acc.get("broker") or "",
                "watch": bool(acc.get("watch")),
                "tx_count": tx_count.get(acc["id"], 0),
                "asset_count": assets,
                "cost": _brl_auto(cost),
                "value": _brl_auto(value) if complete else None,
                "profit": _signed_brl(lucro) if complete else None,
                "profit_pct": _signed_pct(
                    lucro / abs(cost) if lucro is not None
                    and abs(cost) > 1e-9 else None),
                "realized": _signed_brl(realized),
                # [v2.2.1.16] the five result/caixa reads (the user's
                # ask — the account cards on the user page carry them
                # too; each cell its own completeness note as tooltip).
                "resumo_items": _resumo_items(
                    f"account:{acc['id']}"),
            }

        users_out: list[dict[str, Any]] = []
        for user in sorted(snap["users"], key=lambda u: u.get("created_at") or ""):
            accs = sorted((a for a in snap["accounts"]
                           if a.get("user_id") == user["id"]),
                          key=lambda a: (a.get("created_at") or "",
                                         a.get("name") or ""))
            account_rows = [_account_row(a) for a in accs]

            # Per-USER consolidation (sum of THEIR accounts only).
            # [v1.22.3] The memo makes the second walk free (the
            # _account_row pass already replayed every account).
            u_cost_parts: list[float] = []
            u_value_parts: list[float] = []
            u_realized_parts: list[float] = []
            u_txs = 0
            u_assets: set[str] = set()
            complete = quotes_ok
            for acc in accs:
                raw = self._replay_for(
                    acc["id"], txs_by_acc.get(acc["id"], []),
                    rev=snap["rev"])[0]
                u_realized_parts.extend(p["realized"] for p in raw.values())
                u_txs += tx_count.get(acc["id"], 0)
                for tk, p in raw.items():
                    if abs(p["qty"]) <= 1e-9:
                        continue
                    u_assets.add(tk)
                    u_cost_parts.append(p["qty"] * p["pm"])
                    q = self._quote(tk)
                    if q and q.get("close") is not None:
                        u_value_parts.append(q["close"] * p["qty"])
                    else:
                        complete = False
            u_cost = math.fsum(u_cost_parts)
            u_value = math.fsum(u_value_parts)
            u_realized = math.fsum(u_realized_parts)
            lucro = (u_value - u_cost) if complete else None
            users_out.append({
                "id": user["id"],
                "name": user.get("name") or "",
                "account_count": len(accs),
                "tx_count": u_txs,
                "asset_count": len(u_assets),
                "cost": _brl_auto(u_cost),
                "value": _brl_auto(u_value) if complete else None,
                "profit": _signed_brl(lucro) if complete else None,
                "profit_pct": _signed_pct(
                    lucro / abs(u_cost) if lucro is not None
                    and abs(u_cost) > 1e-9 else None),
                "realized": _signed_brl(u_realized),
                # [v2.2.1.16] the five result/caixa reads (the user's
                # ask — the 👤 cards on the users wall + the user page's
                # KPI row carry them; each cell its own completeness
                # note as its tooltip).
                "resumo_items": _resumo_items(
                    f"user:{user['id']}"),
                "accounts": account_rows,
            })

        payload: dict[str, Any] = {
            "status": "ok",
            "empty": None,
            "users": users_out,
            "session_date": _fmt_date(self._session_date)
            if quotes_ok and self._session_date else None,
            "quotes_ok": quotes_ok,
        }
        if not quotes_ok:
            payload["quotes_note"] = _COTAHIST_ERR
        return payload


# ── module-level singleton (the settings.py/syslog.py pattern) ───────────────
_portfolio_service = PortfolioService()


def portfolio_service() -> PortfolioService:
    return _portfolio_service
