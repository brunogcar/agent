"""webui/services/shareholders.py — Acionistas tab data service.

[v1.9] The CVM shareholders view for the company page — a reorganized take
on the static ``PETR4_shareholders_dashboard.html`` reference (built by
skills/cvm/shareholders/modes/dashboard.py). Same data layer (FRE
posicao_acionaria + distribuicao_capital + capital_social + DFP BPP 2.03.*),
but organized around the questions an investor asks about ownership, not
around the static report's four flat tabs (its Overview duplicated the
identity card + price chart the WebUI already renders above the tabs):

  overview   → "who controls, who floats?"  (KPIs + the CURRENT snapshot —
               controle × free float + concentração top-N; [v1.26.1 fix1]
               the evolução charts moved out — they live in free_float)
  holders    → "who are the shareholders?"  (full posição acionária table
               with % ON / % PN / % Total — the static showed only the top-5
               % Total, which hides that FRE percentages are per class)
  free_float → "how is the capital distributed?"  (evolution + PF/PJ/Inst
               counts — the static shipped a single-row table)
  equity     → "what is the equity made of?"  (BPP 2.03.* + FRE capital
               social; the static showed one snapshot, here it evolves)

Every method returns the v1.7 FLAT contract payload
(``{"ticker", "status": "ok", "kpis"?, "sections"}``). All subtabs render
through the generic renderer (loadShSubtab → valKpisHtml + valSectionsHtml
+ mountValCharts in app.js) — no custom client code beyond the loader.

Data conventions (same as v1.8 fix1):
  - Every date the user READS (table cells, prose refs) is dd/mm/yyyy via
    ``_fmt_date``; non-ISO strings pass through so degraded "-" survives.
  - Chart labels ship ISO on purpose — renderValChart detects all-ISO x
    labels and formats ticks + tooltip titles client-side.

FRE percentages (pct_on/pct_pn/pct_total) are plain percent numbers stored
by CVM (45.23 = 45,23%) — formatted with fmt_pct(already_percent=True).
Equity values (BPP 2.03.*) are compact BRL (fmt_brl suffix=True →
"R$ 415,79 bi") in tables/KPIs and R$ billions in charts.

Graceful degradation mirrors the skill's contract: a missing fre.db drops
the FRE sections (KPIs become "-"); a missing dfp.db drops only the equity
KPIs/table; total failure (nothing resolves) returns the canonical
``_error`` payload telling the user which source to sync.
"""
from __future__ import annotations

import datetime as _dt
import re as _re
import sys
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
    two_column_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.cvm.fre.query_engine import (
    capital as _fre_capital,
    free_float as _fre_free_float,
    shareholders as _fre_shareholders,
    shareholders_filings as _fre_shareholders_filings,
)
from skills.cvm.shareholders.modes.equity_structure import (
    equity_structure as _dfp_equity_structure,
)
from webui.ports import fmt_brl, fmt_int, fmt_pct

# Palette (same accents as the static dashboard / the rest of the UI).
_COLOR_FF = "#0d9488"       # teal   — % Total circulação (free float)
_COLOR_ON = "#f59e0b"       # amber  — % ON circulação
_COLOR_PN = "#8b5cf6"       # violet — % PN circulação
_COLOR_PF = "#14b8a6"       # teal   — acionistas PF (stacked)
_COLOR_PJ = "#f59e0b"       # amber  — acionistas PJ (stacked)
_COLOR_INST = "#64748b"     # slate  — acionistas institucionais (stacked)
_COLOR_PL = "#0d9488"       # teal   — PL Total (line)
_COLOR_CAP = "#f59e0b"      # amber  — Capital Social (line)
_DOUGHNUT_COLORS = ["#0d9488", "#f59e0b", "#3b82f6", "#a855f7", "#ef4444",
                    "#94a3b8"]

# BPP 2.03.* code → (short label, tooltip label) — same codes the skill's
# equity_structure mode + the static dashboard use.
_EQUITY_CODES = [
    ("2.03",    "PL Total",            "Patrimônio Líquido Total (BPP 2.03)"),
    ("2.03.01", "Capital Social",      "Capital Social Realizado (BPP 2.03.01)"),
    ("2.03.02", "Reservas de Capital", "Reservas de Capital (BPP 2.03.02)"),
    ("2.03.04", "Reservas de Lucros",  "Reservas de Lucros (BPP 2.03.04)"),
    ("2.03.05", "Lucros Acumulados",   "Lucros/Prejuízos Acumulados (BPP 2.03.05)"),
    ("2.03.09", "Minoritários",        "Participação de Acionistas Não "
                                       "Controladores (BPP 2.03.09)"),
]

# Shareholder table cap — FRE filings carry dozens of named holders for
# complex structures; the WebUI caps the render and says the real count.
_HOLDERS_CAP = 60


# [v1.9] ISO date detector — same convention as options.py (v1.8 fix1).
# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import fmt_date as _fmt_date


def _log_err(where: str, e: BaseException) -> None:
    print(f"[webui-shareholders] {where}: {type(e).__name__}: {e}",
          file=sys.stderr)


def _safe(fn, **kwargs) -> dict:
    """Call a query-engine function defensively (missing DB → error dict,
    so one broken source degrades sections, never the whole tab)."""
    try:
        return fn(**kwargs)
    except Exception as e:  # noqa: BLE001 — degrade, don't crash the tab
        _log_err(kwargs.get("company", ""), e)
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}


def _pct(v: Any) -> str:
    """FRE plain percent (45.23 → "45,23%") — CVM stores percent numbers."""
    return fmt_pct(v, already_percent=True)


def _age_months(iso: str | None) -> int | None:
    """[v2.1.13] Whole months since an ISO date (None when unparsable) —
    the FRE/VLMO freshness stamps' own math (mistral F5: "último FRE tem
    X meses" — how stale is this? needs no mental arithmetic)."""
    try:
        from datetime import date as _d
        d = _d.fromisoformat(str(iso or "")[:10])
        t = _d.today()
        return (t.year - d.year) * 12 + (t.month - d.month) - (
            1 if t.day < d.day else 0)
    except ValueError:
        return None


def _trunc(s: str, n: int = 26) -> str:
    """Truncate long shareholder names for chart labels / KPI values."""
    s = (s or "").strip()
    return (s[: n - 1] + "…") if len(s) > n else s


def _fmt_cnpj_cpf(raw: Any) -> str:
    """Mask a raw digits string as CNPJ (00.000.000/0000-00) or CPF
    (000.000.000-00). Anything else passes through as-is."""
    if not isinstance(raw, str):
        return raw if raw else "—"
    d = _re.sub(r"\D", "", raw)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return raw


class ShareholdersService:
    """Acionistas data service — one method per lazy subtab.

    All queries are read-only SQLite over the synced FRE/DFP DBs; no
    caching (single-digit ms queries, lazy per ticker — same policy as
    OptionsService).
    """

    # ── shared helpers ────────────────────────────────────────────────────

    @staticmethod
    def _holder_key(s: dict) -> str:
        """[v2.1.12] The diff key between two filings — the NORMALIZED
        CPF/CNPJ (digits only; the FRE stores both masked and raw
        forms). A holder with no document falls back to the normalized
        name (upper, whitespace-stripped) — never the raw quantity.
        [v2.1.13] claude 3 — THE MASKED FORM: a masked document
        (***.456.789-**) digits down to "456789", which neither matches
        the same person's full form (12345678900) nor stays unique
        between two masked holders — the same person read as a false
        Saiu+Entrou pair. A document carrying * keys on the VISIBLE
        digits + the normalized name; a full document still keys on
        the digits alone."""
        raw = str(s.get("cpf_cnpj") or "")
        if "*" in raw:
            d = _re.sub(r"\D", "", raw)
            n = _re.sub(r"\s+", " ",
                        str(s.get("acionista") or "").strip().upper())
            return f"m:{d}|{n}"
        d = _re.sub(r"\D", "", raw)
        if d:
            return d
        return _re.sub(r"\s+", " ",
                       str(s.get("acionista") or "").strip().upper())

    @classmethod
    def _changes_block(cls, filings: list[dict]) -> dict[str, Any] | None:
        """[v2.1.12] THE "Mudanças vs o formulário anterior" BLOCK (the
        v2.1.12 Governança round — openai + mistral + deepseek, ~85%
        reuse): the 2 latest FRE filings diffed by normalized CPF/CNPJ,
        classified Entrou / Saiu / Aumentou / Reduziu with the Δ in
        PERCENTAGE POINTS of % Total.

        The honest rules (all three reviews' caveats):
          • NEVER the raw quantities across filings — an inplit between
            two FREs would fabricate a mass sell-off; the % series is
            scale-free;
          • "Saiu" reads "saiu da lista" — the FRE declares only holders
            above its own threshold, so a below-threshold exit is NOT
            "vendeu tudo";
          • only rows with a DECLARED % Total on both sides carry a Δ
            (a None on either side reads the Entrou/Saiu story, not a
            fabricated 0-to-X jump).
        None when there's no previous filing to diff (the first year).

        [v2.1.14] The TABLE still reads ONLY filings[0] vs filings[1],
        but the caller now passes a DEEPER window (holders() asks for
        4 filings): the extra filings never render a single row — they
        only carry EVIDENCE for the cross-filing key union below, so a
        masked holder whose full-doc identity lives OUTSIDE the pair
        still diffs as ONE continuous position (evolving names across
        >2 filings no longer fabricate a Saiu+Entrou pair).
        """
        if len(filings) < 2:
            return None
        latest, prev = filings[0], filings[1]

        # [v2.1.13] openai 1 + deepseek 1 + claude G1 — AGGREGATE BY KEY,
        # not first-row-wins: the same holder can ride multiple rows of
        # one filing (ON + PN rows, amended declarations — the schema's
        # UNIQUE(id_documento, cpf_cnpj_acionista) makes it rare but not
        # impossible across the join); the first-row pick compared the
        # smaller row and missed real changes. The % Total SUMS across
        # the key's rows (the table's own % Total reads the same sum),
        # the name reads the first row, and the ON/PN split reads the
        # key's own rows.
        def _agg(filing: dict) -> dict[str, dict]:
            out: dict[str, dict] = {}
            for s in filing.get("shareholders") or []:
                k = cls._holder_key(s)
                if not k:
                    continue
                if k not in out:
                    out[k] = {"name": s.get("acionista"),
                              "pct": 0.0, "any_pct": False,
                              "pct_on": 0.0, "pct_pn": 0.0}
                pt = s.get("pct_total")
                if isinstance(pt, (int, float)):
                    out[k]["pct"] += float(pt)
                    out[k]["any_pct"] = True
                po, pp = s.get("pct_on"), s.get("pct_pn")
                if isinstance(po, (int, float)):
                    out[k]["pct_on"] += float(po)
                if isinstance(pp, (int, float)):
                    out[k]["pct_pn"] += float(pp)
            return out

        # [v2.1.14] THE DEEPER WINDOW'S OWN MAPS: EVERY filing the
        # caller gave us gets aggregated — latest/prev render the
        # table, filings[2:] exist ONLY as identity evidence. WHY:
        # the masked↔full link needs the FULL doc, and the full doc can
        # sit OUTSIDE the pair (a holder masked in BOTH latest filings
        # under evolved names is only provable ONE person via a full
        # doc two filings back); a shallower window (the engine caps at
        # the N latest DISTINCT reference dates it actually has)
        # simply yields less evidence, never an error.
        agg_maps = [_agg(f) for f in filings]
        lmap, pmap = agg_maps[0], agg_maps[1]

        # [v2.1.13.1] mistral F8 — THE MASKED↔FULL RECONCILIATION: the
        # SAME holder can ride a full document in one filing and a
        # masked one in the other (both forms occur in FRE data), and
        # the key mismatch fabricated a false "Saiu" (old, full doc)
        # + "Entrou" (new, masked doc) pair — often with identical %.
        # A masked key links to a full key when the VISIBLE digits are
        # contained in the full document AND the normalized names
        # match; one linked pair, one honest row.
        def _norm_name(v: Any) -> str:
            return _re.sub(r"\s+", " ", str(v or "").strip().upper())

        # ── [v2.1.14] THE CROSS-FILING KEY UNION ────────────────────
        # A tiny union-find over HOLDER KEYS replaces the two fixed
        # _relink(lmap, pmap) calls. WHY a union-find: the identity
        # evidence is TRANSITIVE by nature — filing1 masked
        # "m:123|ACME INVEST" ↔ filing2 full "123456…|ACME
        # INVESTIMENTOS" and filing3 masked "m:123|ACME" are all ONE
        # holder, and only a transitive closure chains filing3 through
        # filing2's full doc; the fixed pair loop could never see past
        # the two filings it was handed.
        parent: dict[str, str] = {}

        def _find(k: str) -> str:
            parent.setdefault(k, k)   # lazy seed — unlinked keys own themselves
            r = k
            while parent[r] != r:
                r = parent[r]
            while parent[k] != r:     # path compression — the chains
                parent[k], k = r, parent[k]   # stay flat however deep
            return r

        def _union(x: str, y: str) -> None:
            rx, ry = _find(x), _find(y)
            if rx != ry:
                parent[ry] = rx

        # [v2.1.14] THE %FF-CONSISTENCY TOLERANCE (0.5 p.p.): when the
        # NAME check fails (evolving names — a renamed fund, a wedding,
        # a corporate restructuring) but the visible digits match, a
        # STABLE stake carries the link: a rename with the same % is
        # the same position, not an exit+entry. WHY 0.5: the diff
        # itself only renders moves ≥ 0.005 p.p. and the FRE declares
        # to two decimals, so half a point comfortably rides a year of
        # minor drift/dilution noise while staying an order below any
        # stake change a reader would call a real move. The failure
        # mode is deliberately conservative — when the name evolved AND
        # the stake moved > 0.5 p.p. we DON'T merge: a false
        # Saiu+Entrou pair is annoying but honest, a false merge is a
        # lie.
        pct_tol = 0.5

        # pass 1 — pairwise evidence across EVERY ordered pair of
        # filings (the [v2.1.13.1] _relink generalized: the masked key
        # and the full key may ride ANY two filings of the window, not
        # just the pair the table renders). Evidence is always
        # CROSS-filing — two rows of the SAME filing never prove
        # anything about each other on their own.
        # The masked (mk → vis, name, row) tuples, the FULL-key lists
        # and the normalized names are precomputed ONCE per map — WHY:
        # the pair loop runs masked×full per filing pair, and a
        # 200-holder filing must not pay regex calls or key-class
        # re-checks inside it.
        masked_per_map: list[list[tuple[str, str, str, dict]]] = []
        fulls_per_map: list[list[tuple[str, dict, str]]] = []
        for m in agg_maps:
            entries: list[tuple[str, str, str, dict]] = []
            fulls: list[tuple[str, dict, str]] = []
            for mk, mv in m.items():
                if not mk.startswith("m:"):
                    # a full key is DIGITS ALONE — WHY isdigit: the
                    # visible window must live inside a full DOCUMENT,
                    # never inside a name-only key that merely spells
                    # digits ("FUND 456" is a name, not a doc)
                    if mk.isdigit():
                        fulls.append((mk, mv, _norm_name(mv.get("name"))))
                    continue
                try:
                    vis, name = mk[2:].split("|", 1)
                except ValueError:
                    continue
                if vis and name:
                    entries.append((mk, vis, name, mv))
            masked_per_map.append(entries)
            fulls_per_map.append(fulls)

        for mi in range(len(agg_maps)):
            for pi in range(len(agg_maps)):
                if mi == pi:
                    continue
                for mk, vis, name, mv in masked_per_map[mi]:
                    for fk, fv, fname in fulls_per_map[pi]:
                        if vis not in fk:
                            continue
                        if fname == name:
                            _union(mk, fk)   # the v2.1.13.1 contract
                            continue
                        # [v2.1.14] the tolerance link: the name check
                        # FAILED (evolved name) — the digits window plus
                        # a stake stable within pct_tol carries it.
                        # Both sides must DECLARE a % (a None is not
                        # "consistent" with anything — unverifiable
                        # never links). pct rides the agg rows already
                        # (_agg sums pct_total; the ON/PN splits are
                        # class-level and legitimately differ while
                        # the holder's total holds, so only the TOTAL
                        # is the signal).
                        if (mv["any_pct"] and fv["any_pct"]
                                and abs(mv["pct"] - fv["pct"]) <= pct_tol):
                            _union(mk, fk)

        # pass 2 — THE TRANSITIVE RESOLUTION is the union itself: every
        # linked set collapses onto ONE canonical key, so a holder filed
        # masked-then-full-then-masked-again under three names reads as
        # ONE key in BOTH table maps. WHY a full-doc key wins the
        # canonical pick: the full document is the STRONGEST identity
        # (a masked window is only evidence ABOUT it); min() keeps the
        # pick deterministic whatever the dict order.
        _canon_cache: dict[str, str] = {}

        def _canon(k: str) -> str:
            r = _find(k)
            if r not in _canon_cache:
                # members scan — the sets are tiny (a handful of keys
                # each); bookkeeping structures would cost more than
                # they save here
                members = [x for x in parent if _find(x) == r]
                fulls = [x for x in members if x.isdigit()]
                _canon_cache[r] = min(fulls) if fulls else min(members)
            return _canon_cache[r]

        def _rekey(m: dict[str, dict]) -> dict[str, dict]:
            """Collapse one agg map onto its canonical keys — the
            _relink merge/rekey semantics, generalized to any chain
            depth. Rows already on their canonical key (the full-doc
            rows) land FIRST, so a full row keeps its NAME when the
            same filing also carries a masked row of the same holder;
            a rekeyed masked row landing on an OCCUPIED canonical key
            SUMS in — two rows of one holder in one filing are one
            position (the v2.1.13.1 merge branch)."""
            out: dict[str, dict] = {}
            for k, row in m.items():
                ck = _canon(k)
                if ck == k:
                    out[ck] = row
            for k, row in m.items():
                ck = _canon(k)
                if ck == k:
                    continue
                if ck in out:
                    t = out[ck]
                    t["pct"] += row["pct"]
                    t["any_pct"] = t["any_pct"] or row["any_pct"]
                    t["pct_on"] += row["pct_on"]
                    t["pct_pn"] += row["pct_pn"]
                else:                   # rekey: same person, one key
                    out[ck] = row
            return out

        lmap = _rekey(lmap)
        pmap = _rekey(pmap)

        # [v2.1.13] the rows build WITH their sort magnitude (claude 4 —
        # the old _mag parsed the rendered "—" of Entrou/Saiu rows as 0,
        # so a 12% NEWCOMER ranked below a +0,10 p.p. mover; the
        # entered/left rows now sort by their OWN % too).
        packed: list[tuple[float, list[Any]]] = []

        def _fmt_pp(v: float) -> str:
            return (f"{abs(v):,.2f}".replace(",", "X")
                    .replace(".", ",").replace("X", ".")) + " p.p."

        for k, s in lmap.items():
            p = pmap.get(k)
            name = _trunc(str(s.get("name") or "—"), 40)
            pct_now = s["pct"] if s["any_pct"] else None
            if p is None:
                # above the declaration threshold now — was below (or
                # absent) before: ENTERED the declared list
                packed.append((abs(float(pct_now or 0.0)), [
                    {"text": name,
                     "tooltip": str(s.get("name") or "")},
                    "🟢 Entrou",
                    _pct(pct_now),
                    "—",
                    "novo na lista declarada do FRE nesta data de "
                    "referência (antes abaixo do limite de declaração "
                    "ou ausente) — não significa que comprou tudo de "
                    "uma vez.",
                ]))
                continue
            pct_was = p["pct"] if p["any_pct"] else None
            if pct_now is None or pct_was is None:
                continue        # no honest % on both sides — skip
            d = float(pct_now) - float(pct_was)
            if abs(d) < 0.005:
                continue        # unchanged — no row
            # [v2.1.13] R14 — the CLASS-LEVEL Δ rides the Leitura
            # tooltip (a holder swapping ON↔PN at constant % Total
            # reads as "no change" by pct_total alone — the split's own
            # move is the story there).
            cls_tip = ""
            if s["pct_on"] or s["pct_pn"] or p["pct_on"] or p["pct_pn"]:
                if (s["pct_on"] or s["pct_pn"]) and (p["pct_on"] or p["pct_pn"]):
                    cls_tip = (f" · % ON: {_pct(p['pct_on'])} → "
                               f"{_pct(s['pct_on'])} · % PN: "
                               f"{_pct(p['pct_pn'])} → "
                               f"{_pct(s['pct_pn'])}")
            packed.append((abs(d), [
                {"text": name, "tooltip": str(s.get("name") or "")},
                ("🟢 Aumentou" if d > 0 else "🔴 Reduziu"),
                _pct(pct_now),
                ("+" if d > 0 else "−") + _fmt_pp(d),
                f"% Total: {_pct(pct_was)} → {_pct(pct_now)} "
                "(variação em pontos percentuais do total de ações "
                "ON+PN — nunca quantidades absolutas entre "
                "formulários" + cls_tip + ").",
            ]))
        for k, s in pmap.items():
            if k in lmap:
                continue
            # in the previous filing, absent now: LEFT the declared
            # list — below the threshold, not "sold everything"
            pct_was = s["pct"] if s["any_pct"] else None
            packed.append((abs(float(pct_was or 0.0)), [
                {"text": _trunc(str(s.get("name") or "—"), 40),
                 "tooltip": str(s.get("name") or "")},
                "🔴 Saiu",
                "—",
                (("−" + _fmt_pp(float(pct_was)))
                 if pct_was is not None else "—"),
                "saiu da LISTA DECLARADA — o FRE só lista quem está "
                "acima do próprio limite de declaração: pode ter "
                "reduzido abaixo do limite, não necessariamente "
                "vendido tudo.",
            ]))
        if not packed:
            return None
        # the movers first (biggest |Δ p.p.|), the entered/left by
        # their own % (never below a real mover)
        packed.sort(key=lambda t: t[0], reverse=True)
        rows = [r for _m, r in packed]
        sec = table_section(
            f"Mudanças vs o formulário anterior ({_fmt_date(latest.get('data_referencia'))})",
            ["Acionista", "Situação", "% Total agora", "Δ p.p.", "Leitura"],
            rows,
            description=(
                "O diff ENTRE os dois últimos formulários de referência "
                f"({_fmt_date(prev.get('data_referencia'))} → "
                f"{_fmt_date(latest.get('data_referencia'))}), por "
                "CPF/CNPJ normalizado: quem entrou, saiu, aumentou ou "
                "reduziu — a variação em PONTOS PERCENTUAIS do % Total "
                "(nunca quantidades absolutas: um inplit entre "
                "formulários fabricaria uma saída em massa). Saiu "
                "significa saiu da LISTA declarada (o FRE só lista "
                "quem passa do próprio limite de declaração) — não "
                "significa que vendeu tudo. Uma emissão ou recompra "
                "entre os formulários também move o % sem negociação "
                "alguma (diluição — o detentor nem precisou negociar "
                "para o % mudar)."
            ),
            note=f"{len(rows)} mudança(s) entre {_fmt_date(prev.get('data_referencia'))} "
                 f"e {_fmt_date(latest.get('data_referencia'))} — FRE, "
                 "posicao_acionaria (duas datas de referência).",
        )
        sec["sortable"] = True
        return sec

    @staticmethod
    def _held_qty(ticker: str) -> float | None:
        """[v2.1.12] The user's CURRENT long qty of one ticker (every
        user/account — the same replay HomeService._held_tickers walks),
        None when the book holds nothing."""
        try:
            from webui.services.portfolio import portfolio_service
            svc = portfolio_service()
            snap = svc._snapshot()
            qty = 0.0
            for acc in snap["accounts"]:
                acc_txs = [t for t in snap["txs"]
                           if t.get("account_id") == acc["id"]]
                if not acc_txs:
                    continue
                raw, _shorts = svc._replay_for(acc["id"], acc_txs,
                                                rev=snap["rev"])
                p = raw.get(ticker)
                if p and p.get("qty", 0.0) > 1e-9:
                    qty += p["qty"]
            return qty if qty > 1e-9 else None
        except Exception:
            return None

    def _ff_charts(self, periods: list[dict]) -> list[dict[str, Any]]:
        """The two evolution charts (free float % + acionistas counts),
        chronological order. Only drawn with 2+ DATED periods — a single
        filing has no evolution to show (the static dashboard shipped a
        one-row table; here the table carries that case).
        [v2.1.11] deepseek 1 — ONE filing with a null data_referencia
        used to kill BOTH charts for the whole history (the old
        ``not all(labels)`` gate); the undated periods are now simply
        omitted (the dated majority keeps its evolution).
        [v2.1.11] openai 1.3 — the PF/PJ/Inst chart is no longer a
        3-way STACK: CVM's FRE guidance has institutional investors
        INSIDE the PJ count (a third stacked population double-counted
        them). The chart reads PF + PJ stacked with the institucionais
        as a LINE on a second axis (% dos PJ) — the composition answer
        without the inflated total."""
        out: list[dict[str, Any]] = []
        chron = list(reversed(periods))  # query returns DESC
        # deepseek 1 — keep only the DATED periods (one null date must
        # not erase the whole evolution)
        chron = [p for p in chron if p.get("data_referencia")]
        if len(chron) < 2:
            return out
        labels = [p.get("data_referencia") or "" for p in chron]

        has_pct = any(p.get("pct_total_circulacao") is not None
                      or p.get("pct_on_circulacao") is not None
                      or p.get("pct_pn_circulacao") is not None
                      for p in chron)
        if has_pct:
            out.append(chart_section(
                "Evolução do Free Float (%)",
                {
                    "type": "line",
                    "data": {
                        "labels": labels,
                        "datasets": [
                            {"label": "% Total Circulação",
                             "data": [p.get("pct_total_circulacao")
                                      for p in chron],
                             "borderColor": _COLOR_FF,
                             "backgroundColor": _COLOR_FF},
                            {"label": "% ON Circulação",
                             "data": [p.get("pct_on_circulacao")
                                      for p in chron],
                             "borderColor": _COLOR_ON,
                             "backgroundColor": _COLOR_ON},
                            {"label": "% PN Circulação",
                             "data": [p.get("pct_pn_circulacao")
                                      for p in chron],
                             "borderColor": _COLOR_PN,
                             "backgroundColor": _COLOR_PN},
                        ],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "% em circulação"}},
                    }},
                },
                description=(
                    "Percentual de ações em circulação (free float) por "
                    "data de referência do FRE. ON/PN/Total conforme "
                    "declarado em cada formulário anual."
                ),
            ))

        has_counts = any(p.get("qtd_acionistas_pf") is not None
                         or p.get("qtd_acionistas_pj") is not None
                         or p.get("qtd_acionistas_inst") is not None
                         for p in chron)
        if has_counts:
            out.append(chart_section(
                "Evolução de Acionistas (PF/PJ + institucionais)",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [
                            {"label": "PF", "data": [p.get("qtd_acionistas_pf")
                                                     for p in chron],
                             "backgroundColor": _COLOR_PF,
                             "yAxisID": "y", "order": 2},
                            {"label": "PJ (inclui institucionais)",
                             "data": [p.get("qtd_acionistas_pj")
                                      for p in chron],
                             "backgroundColor": _COLOR_PJ,
                             "yAxisID": "y", "order": 1},
                            {"label": "Institucionais (% dos PJ)",
                             "type": "line",
                             "data": [
                                 (round(
                                     (p.get("qtd_acionistas_inst") or 0)
                                     / (p.get("qtd_acionistas_pj") or 0)
                                     * 100.0, 1)
                                 if p.get("qtd_acionistas_pj") else None)
                                 for p in chron],
                             "borderColor": _COLOR_INST, "borderWidth": 2,
                             "pointRadius": 1.5, "tension": 0.15,
                             "spanGaps": True, "yAxisID": "y1", "order": 0},
                        ],
                    },
                    "options": {"scales": {
                        "x": {"stacked": True},
                        "y": {"stacked": True, "beginAtZero": True,
                              "position": "left",
                              "title": {"display": True,
                                        "text": "Acionistas"}},
                        "y1": {"position": "right", "beginAtZero": True,
                               "grid": {"drawOnChartArea": False},
                               "title": {"display": True,
                                         "text": "% dos PJ"}},
                    }},
                },
                description=(
                    "Acionistas PF + PJ por data de referência (barras "
                    "empilhadas, eixo esquerdo) e os investidores "
                    "institucionais como LINHA no eixo direito — a "
                    "contagem institucional é um SUBCONJUNTO dos PJ "
                    "(orientação da CVM ao FRE), não uma terceira "
                    "população empilhada: somar PF + PJ + inst. "
                    "contaria os institucionais duas vezes."
                ),
            ))
        return out

    def _ff_kpis(self, latest: dict) -> list[dict[str, Any]]:
        """The free float KPI trio + total acionistas (latest period).
        [v2.1.11] openai 1.3 — the TOTAL is PF + PJ (the CVM FRE
        guidance counts institucionais INSIDE PJ; the old PF+PJ+Inst
        sum double-counted them). deepseek 4 — a missing component
        now DISCLOSES itself ("+ PF não declarado") instead of
        silently reading as zero."""
        pf = latest.get("qtd_acionistas_pf")
        pj = latest.get("qtd_acionistas_pj")
        inst = latest.get("qtd_acionistas_inst")
        missing = [lbl for lbl, v in (("PF", pf), ("PJ", pj))
                   if v is None]
        total = None
        if pf is not None or pj is not None:
            total = (pf or 0) + (pj or 0)
        ref = _fmt_date(latest.get("data_referencia"))
        total_tip = ("Acionistas PF + PJ na última declaração — os "
                     "institucionais JÁ estão dentro dos PJ (orientação "
                     "CVM ao FRE), somar os três contaria dois vezes"
                     + ("" if not missing else
                        "; " + " e ".join(missing) + " não declarado(s) "
                        "nesta data — o total lê só o que foi declarado")
                     + (f" (ref: {ref})." if ref and ref != "-" else "."))
        return [
            kpi("% Free Float", _pct(latest.get("pct_total_circulacao")),
                "% das ações em circulação (ON+PN) conforme o FRE"
                + (f" (ref: {ref})." if ref and ref != "-" else ".")),
            kpi("Total Acionistas",
                (fmt_int(total) if total is not None else "—")
                + (" ⁺" if missing else ""),
                total_tip),
            kpi("Acionistas PF", fmt_int(pf),
                "Pessoas físicas com posição declarada."),
            kpi("Acionistas PJ", fmt_int(pj),
                "Pessoas jurídicas com posição declarada (os "
                "institucionais estão aqui dentro)."),
            kpi("Acionistas Inst.", fmt_int(inst),
                "Investidores institucionais — um SUBCONJUNTO dos PJ, "
                "não uma população separada."),
        ]

    def _ff_table(self, periods: list[dict]) -> dict[str, Any]:
        """The full free float table (all periods, newest first).

        [v2.1.12] THE QTDE CIRC. COLUMN + THE INPLIT ANNOTATION (deepseek
        6 + F5, ~100% data already): consecutive qtd_total_circulacao
        values changing > 50% read a ⚠️ "provável inplit/desdobramento"
        (the % series is scale-free — immune — but the QUANTITY read
        jumps 10× with no explanation today). And the LATEST row's
        % Total Circ. cell carries openai's free-float DROP decoration
        ("▼ X p.p. vs ano anterior" — a cell read, NOT a Painel card:
        an annual alert would fire at most once a year with a 12-month
        lag).
        """
        chron = list(periods)          # newest first
        # [v2.1.13] deepseek 3 + mistral 3 + claude G2 — THE HONEST
        # JUMP DETECTOR: the bar drops to 1,5×/0,667× (a 3:2 inplit reads
        # 1,5× and the old ≥2× never flagged it) and the WORDING stops
        # committing to one cause — a follow-on/emissão doubles the
        # float at least as often as an inplit (economically the OPPOSITE
        # story). The split read stays split-only when |Δ% Total| < 3 p.p.
        # (a reclassification moves the %, a split does not); otherwise
        # the note names both causes.
        # the jumps, keyed by the LATER filing of each pair
        jumps: dict[str, bool] = {}
        for i in range(len(chron) - 1):
            now_q = chron[i].get("qtd_total_circulacao")
            was_q = chron[i + 1].get("qtd_total_circulacao")
            now_p = chron[i].get("pct_total_circulacao")
            was_p = chron[i + 1].get("pct_total_circulacao")
            if not (isinstance(now_q, (int, float)) and now_q
                    and isinstance(was_q, (int, float)) and was_q):
                continue
            ratio = now_q / was_q
            if ratio >= 1.5 or ratio <= 1.0 / 1.5:
                pct_moved = not (
                    isinstance(now_p, (int, float))
                    and isinstance(was_p, (int, float))
                    and abs(float(now_p) - float(was_p)) < 3.0)
                jumps[str(chron[i].get("data_referencia") or "")] = pct_moved
        # the latest DATED row's % Total Circ. move vs the previous one
        # [v2.1.13] mistral 2 + claude F2 — the real-signal thresholds:
        # 1 p.p. (the old 0,05 fired on rounding noise — "CAIU" on every
        # latest row), and the ▲ twin renders too (a float GROWING is as
        # worth a look as one shrinking).
        drop_tip = ""
        drop_txt = ""
        if len(chron) >= 2:
            now_p = chron[0].get("pct_total_circulacao")
            was_p = chron[1].get("pct_total_circulacao")
            if (isinstance(now_p, (int, float))
                    and isinstance(was_p, (int, float))):
                d = float(now_p) - float(was_p)
                if abs(d) >= 1.0:
                    sign = "▼" if d < 0 else "▲"
                    word = "CAIU" if d < 0 else "SUBIU"
                    drop_txt = (" " + sign + " " + f"{abs(d):,.2f}".replace(
                        ",", "X").replace(".", ",").replace("X", ".")
                        + " p.p.")
                    drop_tip = (f"O free float declarado {word} "
                                f"{abs(d):.2f} pontos percentuais vs o "
                                "formulário de "
                                + str(_fmt_date(chron[1].get(
                                    "data_referencia"))) + ".")
        rows: list[list[Any]] = []
        for p in periods:
            key = str(p.get("data_referencia") or "")
            qty_cell: Any = fmt_int(p.get("qtd_total_circulacao"))
            if key in jumps:
                moved = jumps.get(key)
                # [v2.1.13] the honest wording: % IMUNE → split-only;
                # % MOVED → the composition changed (emissão/mudança de
                # bloco) — never a single-cause claim.
                qty_cell = {
                    "text": fmt_int(p.get("qtd_total_circulacao")) + " ⚠️",
                    "tooltip": (
                        "Salto ≥ 1,5× na quantidade em circulação vs o "
                        "formulário anterior — provável "
                        + ("inplit/desdobramento (os % são imunes: sem "
                           "escala; a quantidade bruta não é)."
                           if not moved
                           else "EMISSÃO de ações ou mudança de composição "
                                "do bloco de controle (o % Total Circ. "
                                "também moveu — um inplit puro não move)."))}
            pct_cell: Any = _pct(p.get("pct_total_circulacao"))
            if drop_txt and p is periods[0]:
                pct_cell = {
                    "text": _pct(p.get("pct_total_circulacao")) + drop_txt,
                    "tooltip": drop_tip or "Variação vs ano anterior."}
            rows.append([
                _fmt_date(p.get("data_referencia")),
                _pct(p.get("pct_on_circulacao")),
                _pct(p.get("pct_pn_circulacao")),
                pct_cell,
                qty_cell,
                fmt_int(p.get("qtd_acionistas_pf")),
                fmt_int(p.get("qtd_acionistas_pj")),
                fmt_int(p.get("qtd_acionistas_inst")),
                _fmt_date(p.get("data_ultima_assembleia")),
            ])
        note = (f"{len(periods)} período(s) — FRE, tabela "
                "distribuicao_capital.")
        if jumps:
            note += (" ⚠️ Salto(s) ≥ 1,5× na Qtde Circ. — provável "
                     "inplit/desdobramento OU emissão de ações em "
                     + ", ".join(_fmt_date(k) for k in jumps if k) + ".")
        sec = table_section(
            "Free Float / Distribuição de Acionistas",
            ["Data Referência", "% ON Circ.", "% PN Circ.", "% Total Circ.",
             "Qtde Circ. (ON+PN)", "Acionistas PF", "Acionistas PJ",
             "Acionistas Inst.", "Últ. Assembleia"],
            rows,
            description=(
                "Todas as datas de referência do FRE (mais recente "
                "primeiro). % Circulação = fração das ações da classe em "
                "mercado (exclui o bloco de controle); Qtde Circ. = ações "
                "ON+PN em circulação — um salto ≥ 1,5× entre formulários "
                "consecutivos lê ⚠️ provável inplit/desdobramento ou "
                "emissão de ações (o percentual é imune à escala; a "
                "quantidade não é)."
                + (" A última linha carrega a variação do % Total Circ. vs "
                   "o formulário anterior (▼ = queda)." if drop_txt else "")
            ),
            note=note,
        )
        sec["sortable"] = True
        return sec

    @staticmethod
    def _sh_rows(shareholders: list[dict],
                 ff_pct: float | None = None) -> list[list[Any]]:
        """FRE posição acionária rows — name keeps a tooltip with the full
        name (names run long); CPF/CNPJ gets the punctuation mask.
        [v2.1.13] deepseek Part-2 #4 — THE % DO FREE FLOAT BRIDGE: the
        table's % Total reads the total EMITIDO while the free-float KPIs
        read the CIRCULAÇÃO — a 25% holder of the total read "40% do free
        float" with no reconciliation. The bridge column divides the
        declared % by the same filing's % Total Circ. (both 0–100, so
        pct/ff×100 is the % of the float), with the two 100%s bridged in
        the column's own tooltip."""
        rows: list[list[Any]] = []
        for s in shareholders:
            pct = s.get("pct_total")
            ff_cell: Any = "—"
            # [v2.1.13.1] openai P2 — the CONTROLADOR SAFEGUARD: a
            # controlling block is by definition OUTSIDE the free float
            # (the % Circ. denominator excludes it), so pct/ff reads a
            # nonsensical "150% do free float". The controlador row
            # keeps the honest "— com a nota" instead of a wrong number.
            if s.get("controlador"):
                ff_cell = {
                    "text": "—",
                    "tooltip": "Bloco de controle — fora do free float por "
                               "definição (a base de circulação o exclui); "
                               "o % do free float não se aplica."}
            elif (ff_pct and isinstance(pct, (int, float))
                    and ff_pct > 0):
                ff_cell = {
                    "text": _pct(float(pct) / ff_pct * 100.0),
                    "tooltip": f"{_pct(pct)} do total emitido dividido por "
                               f"{_pct(ff_pct)} em circulação = "
                               f"{_pct(float(pct) / ff_pct * 100.0)} do "
                               "free float (os dois 100% são bases "
                               "diferentes: emitido e circulação)."}
            rows.append([
                {"text": _trunc(s.get("acionista", ""), 40),
                 "tooltip": s.get("acionista", "")},
                _fmt_cnpj_cpf(s.get("cpf_cnpj")) or "—",
                s.get("tipo_pessoa") or "—",
                _pct(s.get("pct_on")),
                _pct(s.get("pct_pn")),
                _pct(s.get("pct_total")),
                ff_cell,
                fmt_int(s.get("qtd_total")),
                "Sim" if s.get("controlador") else "Não",
            ])
        return rows

    def _sh_table(self, shareholders: list[dict], ref: Any,
                  ff_pct: float | None = None) -> dict[str, Any]:
        shown = shareholders[:_HOLDERS_CAP]
        sec = table_section(
            "Posição Acionária (FRE)",
            ["Acionista", "CPF/CNPJ", "Tipo", "% ON", "% PN", "% Total",
             "% do Free Float", "Qtde Total", "Controlador"],
            self._sh_rows(shown, ff_pct),
            description=(
                "Posição acionária declarada no Formulário de Referência. "
                "% ON / % PN = fração de CADA CLASSE detida pelo acionista; "
                "% Total = fração do total de ações (ON+PN); "
                "[v2.1.13] % do Free Float = o % Total ÷ a fração em "
                "circulação do MESMO formulário — o mesmo acionista lido "
                "nas DUAS bases (os KPIs do topo leem a circulação, a "
                "coluna % Total lê o emitido). Um mesmo nome pode aparecer "
                "em mais de uma linha (declarações distintas por "
                "CPF/CNPJ)."
            ),
            note=(f"Data de referência: {_fmt_date(ref)}. "
                  + (f"Exibindo {len(shown)} de {len(shareholders)} "
                     "acionistas." if len(shown) < len(shareholders)
                     else f"{len(shown)} acionista(s).")),
        )
        sec["sortable"] = True
        return sec

    def _top5_doughnut(self, shareholders: list[dict]) -> dict[str, Any] | None:
        """Top-5 by % Total as a doughnut + a remainder slice when the
        declared percentages leave room (clamped at 0 — amended filings can
        double-count classes, the static dashboard's doughnut summed past
        100% with no explanation). Duplicate names get a CNPJ tail so the
        legend disambiguates them.
        [v2.1.11] deepseek 5 — holders with a NULL/zero declared % Total
        no longer enter the ring as phantom 0% slices with their name on
        the legend (the old ``or 0`` read a missing declaration as a
        declared zero); the ring shows only what was declared."""
        # keep the declared-% holders, in the FRE's own order (the list
        # is already ordered by size)
        top = [s for s in shareholders[:5]
               if s.get("pct_total") not in (None, 0)]
        if not top:
            return None
        names: list[str] = []
        seen: dict[str, int] = {}
        for s in top:
            nm = _trunc(s.get("acionista", "") or "—", 24)
            if nm in seen:
                d = _re.sub(r"\D", "", s.get("cpf_cnpj") or "")
                tail = d[-4:] if len(d) >= 4 else (s.get("cpf_cnpj") or "")
                nm = f"{nm} (…{tail})" if tail else f"{nm} (2)"
            seen[nm] = 1
            names.append(nm)
        values = [round(float(s.get("pct_total") or 0), 2) for s in top]
        # a name dropped for a missing declaration still counts as
        # undeclared remainder — the "Outros" slice absorbs it honestly
        dropped = len(shareholders[:5]) - len(top)
        declared = sum(values)
        remainder = round(100.0 - declared, 2)
        # [v2.1.13] deepseek 7 — the honest label: the remainder slice
        # absorbs BOTH the non-top-5 declared holders AND the true free
        # float (two very different things — "Outros / free float = 60%"
        # could not say which was which). The label names both parts and
        # the description carries the out-of-top-5 count.
        out_top5 = max(0, len(shareholders) - 5)
        if remainder > 0.005:
            names.append("Outros acionistas + free float")
            values.append(remainder)
        colors = _DOUGHNUT_COLORS[: len(values)]
        return chart_section(
            "Distribuição — Principais Acionistas",
            {
                "type": "doughnut",
                "data": {
                    "labels": names,
                    "datasets": [{
                        "data": values,
                        "backgroundColor": colors,
                        "borderColor": "#ffffff",
                        "borderWidth": 2,
                    }],
                },
                "options": {"cutout": "60%"},
            },
            description=(
                "Top 5 acionistas por % Total do capital (ON+PN). "
                + (f"{dropped} acionista(s) do top sem % declarado ficam "
                   "fora do anel (fatia de remanescente). " if dropped else "")
                + (f"{out_top5} acionista(s) declarado(s) fora do top 5 "
                   "somam-se ao free float na fatia de remanescente. "
                   if out_top5 else "")
                + ("A fatia Outros acionistas + free float é o restante "
                   "até 100%."
                   if remainder > 0.005 else
                   "Percentuais declarados somam 100% ou mais (declarações "
                   "por classe podem sobrepor) — sem fatia de remanescente.")
            ),
        )

    # ── 1/4: Visão Geral ──────────────────────────────────────────────────

    def overview(self, ticker: str) -> dict[str, Any]:
        """The ownership state on one screen.

        6 KPI cards (% Free Float / Total Acionistas / PL Total /
        Capital Social / Ações Totais / Maior Acionista) + the CURRENT
        ownership snapshot + a Mercado|Patrimônio two-column.

        [v1.26.1 fix1] This view used to repeat the other subtabs — the
        two evolution charts lived (still live) in Free Float and the
        top-5 preview table in Posição Acionária. The overview now shows
        what only it can, the CURRENT structure: a controle × free float
        doughnut + a top-N declared-holder concentration bar (measured in
        quantities ÷ total emitido — robust to the per-class % Total
        declarations that can sum past 100%).
        """
        tk = (ticker or "").upper()
        ff = _safe(_fre_free_float, company=tk)
        sh = _safe(_fre_shareholders, company=tk, limit=_HOLDERS_CAP)
        eq = _safe(_dfp_equity_structure, company=tk, periods=1)
        cap = _safe(_fre_capital, company=tk)

        ff_ok = ff.get("status") == "ok" and ff.get("periods")
        sh_ok = sh.get("status") == "ok" and sh.get("shareholders")
        eq_ok = eq.get("status") == "ok" and eq.get("periods")
        cap_ok = cap.get("status") == "ok" and cap.get("periods")

        if not (ff_ok or sh_ok or eq_ok or cap_ok):
            return error_payload(
                tk, "Sem dados de acionistas — sincronize a fonte fre "
                    "(FRE — Formulário de Referência) na página "
                    "Sincronização (e dfp para a estrutura patrimonial).")

        latest_ff = (ff["periods"][0] if ff_ok else {})
        pf, pj, inst = (latest_ff.get("qtd_acionistas_pf"),
                        latest_ff.get("qtd_acionistas_pj"),
                        latest_ff.get("qtd_acionistas_inst"))
        # [v2.1.11] openai 1.3 — PF + PJ (the institucionais live
        # INSIDE the PJ count; the old triple sum double-counted them)
        total_owners = None
        if pf is not None or pj is not None:
            total_owners = (pf or 0) + (pj or 0)
        ff_ref = _fmt_date(latest_ff.get("data_referencia"))

        accounts = ((eq["periods"][0].get("accounts") or {})
                    if eq_ok else {})
        eq_ref = _fmt_date(eq["periods"][0].get("data_fim_exerc")) if eq_ok else "-"
        pl_total = accounts.get("2.03", {}).get("valor_brl")

        latest_cap = (cap["periods"][0] if cap_ok else {})
        valor_cap = latest_cap.get("valor_capital")
        qtd_total_sh = latest_cap.get("qtd_acoes_total")
        cap_ref = _fmt_date(latest_cap.get("data_referencia"))

        # Maior acionista por quantidade declarada (qtd_total) — % Total
        # can double-count classes (amended filings); quantity is the
        # economic size. The "Outros" aggregate row (the free float the
        # FRE itself declares) is excluded — the % Free Float KPI already
        # tells that story. Tooltip carries the full detail.
        biggest = "-"
        biggest_tip = "Sem posição acionária declarada (FRE)."
        if sh_ok:
            by_qty = sorted(
                (s for s in sh["shareholders"]
                 if (s.get("acionista") or "").strip().lower() != "outros"),
                key=lambda s: (s.get("qtd_total") or 0), reverse=True)
            if by_qty and (by_qty[0].get("qtd_total") or 0) > 0:
                b = by_qty[0]
                biggest = _trunc(b.get("acionista", "") or "—", 26)
                biggest_tip = (
                    f"{b.get('acionista', '')} — {fmt_int(b.get('qtd_total'))} "
                    f"ações · {_pct(b.get('pct_total'))} do total (ON+PN). "
                    "Maior posição por quantidade declarada (qtd_total), "
                    "excluindo a linha agregada \"Outros\" (free float).")

        # [v2.1.13] mistral F5 — THE FRE FRESHNESS STAMP: the ref
        # date alone asks for mental arithmetic; the age in months
        # rides the same tooltip ("último FRE tem X meses" — annual
        # data stops presenting itself as current).
        _ff_age = _age_months(latest_ff.get("data_referencia"))
        kpis = [
            kpi("% Free Float", _pct(latest_ff.get("pct_total_circulacao")),
                "% das ações em circulação (ON+PN) conforme o FRE"
                + (f" (último FRE: {ff_ref}"
                   + (f" · há {_ff_age} mês(es)" if _ff_age else "")
                   + ")."
                   if ff_ref not in ("-", None, "") else ".")),
            kpi("Total Acionistas", fmt_int(total_owners),
                "Acionistas PF + PJ na última declaração (os "
                "institucionais já estão dentro dos PJ — orientação "
                "CVM ao FRE)"
                + (f" (ref: {ff_ref})." if ff_ref not in ("-", None, "")
                   else ".")),
            kpi("PL Total", fmt_brl(pl_total),
                "Patrimônio Líquido total (BPP 2.03, DFP)"
                + (f" (fim de exercício: {eq_ref})."
                   if eq_ref != "-" else ".")),
            kpi("Capital Social", fmt_brl(valor_cap),
                "Valor do capital social realizado (FRE, capital_social)"
                + (f" (ref: {cap_ref})." if cap_ref not in ("-", None, "")
                   else ".")),
            kpi("Ações Totais", fmt_int(qtd_total_sh),
                "Total de ações emitidas (ON+PN) conforme o FRE"
                + (f" (ref: {cap_ref})." if cap_ref not in ("-", None, "")
                   else ".")),
            kpi("Maior Acionista", biggest, biggest_tip),
        ]

        # [v2.1.12] THE FLOAT VALUE READ (mistral's F4, ~90% reuse —
        # "does my position fit the float?"): float market value =
        # % Total Circulação × total de ações emitidas × o último
        # fechamento, with the user's own position as a % of the float
        # — the exit-liquidity awareness a single daily user holding
        # mid/small caps needs (nothing else in the app says it).
        try:
            _ffp = latest_ff.get("pct_total_circulacao")
            if (ff_ok and cap_ok and isinstance(_ffp, (int, float))
                    and qtd_total_sh):
                float_qty = float(_ffp) / 100.0 * float(qtd_total_sh)
                if float_qty > 0:
                    from webui.services.portfolio import \
                        portfolio_service as _ps
                    _psvc = _ps()
                    # [v2.1.13] mistral special-ask 3b — the CACHED
                    # quote, never a refresh in the render path: the
                    # Governança tab was the only company surface whose
                    # first paint waited on the live-quote chain (every
                    # other tab reads svc._quote() from cache; a cold
                    # chain added seconds to an otherwise pure-SQLite
                    # tab — the next Painel/company visit warms it).
                    _q = _psvc._quote(tk)
                    _close = (_q.get("close") if _q else None)
                    if _close:
                        kpis.append(kpi(
                            "Valor do Free Float",
                            fmt_brl(float_qty * float(_close)),
                            f"{_pct(_ffp)} do capital × "
                            f"{fmt_int(qtd_total_sh)} ações emitidas × o "
                            f"último fechamento sincronizado "
                            f"({fmt_brl(_close)}) — o valor de mercado em "
                            "circulação (exclui o bloco de controle; "
                            "para papéis com mais de uma classe o valor "
                            "usa o fechamento DESTE papel como aproximação "
                            "para todas as classes)."))
                        _held = self._held_qty(tk)
                        if _held:
                            _posp = _held / float_qty * 100.0
                            kpis.append(kpi(
                                "Sua Posição no Float",
                                fmt_int(_held) + " ações · "
                                + f"{_posp:.2f}".replace(".", ",")
                                + "% do float",
                                "A sua posição atual (todas as contas) "
                                "como fração das ações em circulação — "
                                "a leitura de LIQUIDEZ de saída: quanto "
                                "maior o %, mais o seu próprio tamanho "
                                "pesa na saída (mid/small caps)."))
        except Exception:
            pass

        sections: list[dict[str, Any]] = []

        # [v1.26.1 fix1] The CURRENT ownership snapshot — the two
        # evolution charts ("Evolução do Free Float (%)" / "Evolução de
        # Acionistas (PF/PJ/Inst.)") and the top-5 preview table used to
        # render here too, duplicating the Free Float and Posição
        # Acionária subtabs one click away. An overview answers "who
        # controls, who floats?" TODAY:
        #   1. controle × free float doughnut (the declared % circulação
        #      vs the rest — control block + treasury + undeclared);
        #   2. top-N declared-holder concentration, in quantities ÷ total
        #      emitido (NOT % Total — amended per-class declarations can
        #      double-count; quantities can't), with the declared free
        #      float as the reference bar. "Outros" (the FRE's own
        #      free-float aggregate row) is excluded from the tops.
        ff_pct = latest_ff.get("pct_total_circulacao")

        if ff_ok and ff_pct is not None:
            ff_v = max(0.0, min(100.0, float(ff_pct)))
            sections.append(chart_section(
                "Estrutura de Propriedade — Atual",
                {
                    "type": "doughnut",
                    "data": {
                        "labels": ["Free Float", "Controle / Demais"],
                        "datasets": [{
                            "data": [round(ff_v, 2),
                                      round(100.0 - ff_v, 2)],
                            "backgroundColor": [_COLOR_FF, "#64748b"],
                            "borderColor": "#ffffff",
                            "borderWidth": 2,
                        }],
                    },
                    "options": {"cutout": "60%"},
                },
                description=(
                    "Retrato ATUAL da propriedade: free float declarado "
                    "no FRE"
                    + (f" (ref: {ff_ref})."
                       if ff_ref not in ("-", None, "") else ".")
                    + " O restante agrupa bloco de controle, tesouraria e "
                    "demais posições não declaradas. As evoluções "
                    "históricas ficam na subaba Free Float."
                ),
            ))

        if sh_ok and cap_ok and qtd_total_sh:
            declared = sorted(
                (s for s in sh["shareholders"]
                 if (s.get("acionista") or "").strip().lower() != "outros"
                 and (s.get("qtd_total") or 0) > 0),
                key=lambda s: s.get("qtd_total") or 0, reverse=True)
            if declared:
                total_sh = float(qtd_total_sh)
                conc_labels: list[str] = []
                conc_values: list[float] = []
                for n in (1, 5, 10):
                    if len(declared) >= n:
                        qsum = sum((s.get("qtd_total") or 0)
                                   for s in declared[:n])
                        conc_labels.append(f"Top {n}")
                        conc_values.append(
                            round(qsum / total_sh * 100.0, 2))
                if ff_pct is not None:
                    conc_labels.append("Free Float")
                    conc_values.append(
                        round(max(0.0, float(ff_pct)), 2))
                if conc_labels:
                    sections.append(chart_section(
                        "Concentração — Maiores Acionistas",
                        {
                            "type": "bar",
                            "data": {
                                "labels": conc_labels,
                                "datasets": [{
                                    "label": "% do total de ações (ON+PN)",
                                    "data": conc_values,
                                    "backgroundColor": [
                                        _COLOR_FF if lbl == "Free Float"
                                        else "#f59e0b"
                                        for lbl in conc_labels],
                                    "borderWidth": 0,
                                }],
                            },
                            "options": {"scales": {
                                "y": {"beginAtZero": True, "title": {
                                    "display": True,
                                    "text": "% do total (ON+PN)"}},
                                "x": {"ticks": {"maxTicksLimit": 6}},
                            }},
                        },
                        description=(
                            "Fatia do capital detida pelos N maiores "
                            "acionistas DECLARADOS no FRE, medida por "
                            "quantidade (qtd_total ÷ total emitido) — "
                            "robusta às declarações por classe que fazem "
                            "% Total somar mais de 100%. A linha agregada "
                            "\"Outros\" está excluída; a barra Free Float "
                            "é o percentual declarado em circulação, para "
                            "referência. Lista completa na subaba Posição "
                            "Acionária."
                        ),
                    ))

        # Mercado | Patrimônio blocks.
        if ff_ok or cap_ok or eq_ok:
            left_rows = [
                kpi("% Free Float", _pct(latest_ff.get("pct_total_circulacao")),
                    "Fração das ações em circulação (ON+PN)."),
                kpi("% ON Circulação", _pct(latest_ff.get("pct_on_circulacao")),
                    "Fração das ações ordinárias em mercado."),
                kpi("% PN Circulação", _pct(latest_ff.get("pct_pn_circulacao")),
                    "Fração das ações preferenciais em mercado."),
                kpi("Acionistas PF", fmt_int(pf),
                    "Pessoas físicas com posição declarada."),
                kpi("Acionistas PJ", fmt_int(pj),
                    "Pessoas jurídicas com posição declarada."),
                kpi("Acionistas Inst.", fmt_int(inst),
                    "Investidores institucionais com posição declarada."),
            ] if ff_ok else []
            right_rows = [
                kpi("PL Total", fmt_brl(pl_total),
                    "BPP 2.03 — Patrimônio Líquido (DFP)."),
                kpi("Capital Social", fmt_brl(valor_cap),
                    "Capital social realizado (FRE)."),
                kpi("Ações ON", fmt_int(latest_cap.get("qtd_acoes_on")),
                    "Ações ordinárias emitidas (FRE)."),
                kpi("Ações PN", fmt_int(latest_cap.get("qtd_acoes_pn")),
                    "Ações preferenciais emitidas (FRE)."),
                kpi("Ações Totais", fmt_int(qtd_total_sh),
                    "Ações emitidas ON+PN (FRE)."),
                kpi("Data de Referência", ff_ref if ff_ok else cap_ref,
                    "Data da última declaração do FRE."),
            ] if (cap_ok or ff_ok) else []
            if left_rows and right_rows:
                sections.append(two_column_section(
                    "Mercado (free float)", left_rows,
                    "Patrimônio & Capital", right_rows))
            elif right_rows:
                sections.append(two_column_section(
                    "Patrimônio & Capital", right_rows, "", []))
            elif left_rows:
                sections.append(two_column_section(
                    "Mercado (free float)", left_rows, "", []))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 2/4: Posição Acionária ────────────────────────────────────────────

    def holders(self, ticker: str) -> dict[str, Any]:
        """The full named-shareholder table + the top-5 doughnut.

        The static dashboard's table showed only % Total for the top 5 —
        which reads wrong when FRE declares per-class percentages (rows at
        "100%"). Here the three columns (% ON / % PN / % Total) sit side
        by side, quantities and controlling status included, sortable.
        [v2.1.12] The "Mudanças vs o formulário anterior" block rides
        ABOVE the table (the two latest filings' diff — who entered, left,
        increased, reduced).
        """
        tk = (ticker or "").upper()
        res = _safe(_fre_shareholders, company=tk, limit=500)
        if res.get("status") != "ok" or not res.get("shareholders"):
            return error_payload(
                tk, "Sem posição acionária — sincronize a fonte fre "
                    "(FRE — Formulário de Referência) na página "
                    "Sincronização.")
        sh = res["shareholders"]
        ref = _fmt_date(res.get("data_referencia"))
        controllers = sum(1 for s in sh if s.get("controlador"))
        top_pct = sh[0].get("pct_total") if sh else None

        kpis = [
            kpi("Acionistas Declarados", fmt_int(len(sh)),
                "Linhas de posição acionária no último formulário (um nome "
                "pode ter mais de uma linha por CPF/CNPJ distinto)."),
            kpi("Controladores", fmt_int(controllers),
                "Acionistas marcados como controladores no FRE."),
            kpi("% do Maior (declarado)", _pct(top_pct),
                "Maior % Total declarado — atenção: declarações por classe "
                "podem somar mais de 100% (ver colunas % ON / % PN)."),
            kpi("Data de Referência", ref,
                "Data de referência do Formulário de Referência."),
        ]

        sections: list[dict[str, Any]] = []
        # [v2.1.12] THE CHANGES BLOCK first (the story before the
        # snapshot): the diff of the two latest filings — Entrou / Saiu
        # / Aumentou / Reduziu in p.p. of % Total. Degrades silently on
        # the first filing year (nothing to diff).
        # [v2.1.14] filings=4 — THE DEEPER EVIDENCE WINDOW: the table
        # still diffs only the two latest (_changes_block reads
        # filings[0] vs filings[1]), but the masked-doc key union needs
        # the holder's full-doc identity wherever it lives. WHY not 2:
        # a holder masked in BOTH latest filings under evolved names can
        # only be proven ONE person by a full doc in filing N-2 — the
        # engine returns the N latest DISTINCT reference dates it has,
        # so a company with fewer filings simply yields a shallower
        # map (same behavior as before), never an error.
        fl = _safe(_fre_shareholders_filings, company=tk, filings=4)
        if fl.get("status") == "ok" and len(fl.get("filings") or []) >= 2:
            block = self._changes_block(fl["filings"])
            if block:
                sections.append(block)
        # [v2.1.13] the bridge basis: the same filling's own % Total Circ.
        # (the Free Float tab's basis — the two "100%"s reconcile)
        ff_res = _safe(_fre_free_float, company=tk)
        ff_pct = None
        if ff_res.get("status") == "ok" and ff_res.get("periods"):
            _ffp = ff_res["periods"][0].get("pct_total_circulacao")
            if isinstance(_ffp, (int, float)) and _ffp > 0:
                ff_pct = float(_ffp)
        sections.append(self._sh_table(sh, res.get("data_referencia"),
                                      ff_pct))
        doughnut = self._top5_doughnut(sh)
        if doughnut:
            sections.append(doughnut)

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 3/4: Free Float ───────────────────────────────────────────────────

    def free_float(self, ticker: str) -> dict[str, Any]:
        """Free float detail — evolution charts + the all-periods table
        (the static shipped a single-row snapshot; the FRE carries one
        row per annual filing)."""
        tk = (ticker or "").upper()
        res = _safe(_fre_free_float, company=tk)
        if res.get("status") != "ok" or not res.get("periods"):
            return error_payload(
                tk, "Sem dados de free float — sincronize a fonte fre "
                    "(FRE — Formulário de Referência) na página "
                    "Sincronização.")
        periods = res["periods"]
        latest = periods[0]

        # KPIs: the trio from the static + the ON/PN split.
        kpis = self._ff_kpis(latest)
        kpis.insert(2, kpi(
            "% ON Circ.", _pct(latest.get("pct_on_circulacao")),
            "Fração das ações ordinárias em mercado (exclui controle)."))
        kpis.insert(3, kpi(
            "% PN Circ.", _pct(latest.get("pct_pn_circulacao")),
            "Fração das ações preferenciais em mercado (exclui controle)."))

        sections = self._ff_charts(periods)
        sections.append(self._ff_table(periods))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 4/4: Estrutura Patrimonial ────────────────────────────────────────

    def equity(self, ticker: str) -> dict[str, Any]:
        """Equity composition — BPP 2.03.* components over the years +
        the FRE capital social (share counts / valor / aprovação).

        Charts carry values in R$ billions (raw BRL would put 4,2e+11 on
        the y-axis); tables/KPIs use compact BRL ("R$ 415,79 bi").
        """
        tk = (ticker or "").upper()
        eq = _safe(_dfp_equity_structure, company=tk, periods=10)
        cap = _safe(_fre_capital, company=tk)
        eq_ok = eq.get("status") == "ok" and eq.get("periods")
        cap_ok = cap.get("status") == "ok" and cap.get("periods")

        if not (eq_ok or cap_ok):
            return error_payload(
                tk, "Sem estrutura patrimonial — sincronize as fontes dfp "
                    "(BPP — demonstrações anuais) e fre (capital social) "
                    "na página Sincronização.")

        kpis: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []

        if eq_ok:
            periods = eq["periods"]           # newest first
            latest = periods[0]
            accounts = latest.get("accounts") or {}
            eq_ref = _fmt_date(latest.get("data_fim_exerc"))

            for code, label, tip in _EQUITY_CODES:
                v = (accounts.get(code) or {}).get("valor_brl")
                kpis.append(kpi(label, fmt_brl(v),
                                f"{tip} — valor de balanço"
                                + (f" (fim de exercício: {eq_ref})."
                                   if eq_ref != "-" else ".")))

            # Chart 1: composition of the latest exercise (static's chart).
            comp_labels = [label for _c, label, _t in _EQUITY_CODES]
            comp_values = [
                round(((accounts.get(c) or {}).get("valor_brl") or 0) / 1e9, 2)
                for c, _l, _t in _EQUITY_CODES]
            if any(v > 0 for v in comp_values):
                sections.append(chart_section(
                    f"Composição do PL ({eq_ref})",
                    {
                        "type": "bar",
                        "data": {
                            "labels": comp_labels,
                            "datasets": [{
                                "label": "R$ bi",
                                "data": comp_values,
                                "backgroundColor": _COLOR_PL,
                                "borderWidth": 0,
                            }],
                        },
                        "options": {"scales": {
                            "y": {"beginAtZero": True, "title": {
                                "display": True, "text": "R$ bi"}},
                            "x": {"ticks": {"maxTicksLimit": 8}},
                        }},
                    },
                    description=(
                        "Componentes do Patrimônio Líquido no último "
                        "exercício (BPP 2.03.*): Capital Social, Reservas, "
                        "Lucros Acumulados e Minority Interest, em R$ "
                        "bilhões. Os componentes não necessariamente somam "
                        "o PL Total (há contas de ajuste fora do recorte)."
                    ),
                ))

            # Chart 2: PL Total + Capital Social over the years.
            chron = list(reversed(periods))
            year_labels = [(p.get("data_fim_exerc") or "")[:4]
                           for p in chron]
            if len(chron) >= 2 and all(year_labels):
                def _bi(p: dict, code: str) -> float | None:
                    v = ((p.get("accounts") or {}).get(code) or {}) \
                        .get("valor_brl")
                    return None if v is None else round(v / 1e9, 2)
                sections.append(chart_section(
                    "Evolução do PL e do Capital Social",
                    {
                        "type": "line",
                        "data": {
                            "labels": year_labels,
                            "datasets": [
                                {"label": "PL Total",
                                 "data": [_bi(p, "2.03") for p in chron],
                                 "borderColor": _COLOR_PL,
                                 "backgroundColor": _COLOR_PL},
                                {"label": "Capital Social",
                                 "data": [_bi(p, "2.03.01") for p in chron],
                                 "borderColor": _COLOR_CAP,
                                 "backgroundColor": _COLOR_CAP},
                            ],
                        },
                        "options": {"scales": {
                            "y": {"beginAtZero": True, "title": {
                                "display": True, "text": "R$ bi"}},
                        }},
                    },
                    description=(
                        "Patrimônio Líquido total (BPP 2.03) e Capital "
                        "Social realizado (BPP 2.03.01) por exercício, em "
                        "R$ bilhões — o PL cresce por lucros retidos "
                        "(reservas), o capital social por emissões."
                    ),
                ))

            # The all-periods table (newest first, compact BRL).
            tbl = table_section(
                "Estrutura Patrimonial (BPP 2.03.*)",
                ["Fim de Exercício"] + [label for _c, label, _t
                                        in _EQUITY_CODES],
                [[_fmt_date(p.get("data_fim_exerc"))]
                 + [fmt_brl(((p.get("accounts") or {}).get(c) or {})
                            .get("valor_brl"))
                    for c, _l, _t in _EQUITY_CODES] for p in periods],
                description=(
                    "Valores de balanço (snapshot) em BRL por exercício — "
                    "Capital Social, Reservas, Lucros Acumulados e "
                    "Minority Interest (DFP anual, meses=12)."
                ),
                note=f"{len(periods)} exercício(s) — DFP, contas BPP 2.03.*.",
            )
            tbl["sortable"] = True
            sections.append(tbl)

        if cap_ok:
            cap_tbl = table_section(
                "Capital Social (FRE)",
                ["Data Referência", "Tipo", "Valor Capital",
                 "Ações ON", "Ações PN", "Ações Totais", "Aprovação"],
                [[_fmt_date(p.get("data_referencia")),
                  p.get("tipo_capital") or "—",
                  fmt_brl(p.get("valor_capital")),
                  fmt_int(p.get("qtd_acoes_on")),
                  fmt_int(p.get("qtd_acoes_pn")),
                  fmt_int(p.get("qtd_acoes_total")),
                  _fmt_date(p.get("data_aprovacao"))]
                 for p in cap["periods"]],
                description=(
                    "Capital social declarado no Formulário de Referência: "
                    "tipo (nominativo etc.), valor e quantidade de ações "
                    "emitidas por classe, com a data da última assembleia "
                    "que aprovou o capital."
                ),
                note=f"{len(cap['periods'])} período(s) — FRE, capital_social.",
            )
            cap_tbl["sortable"] = True
            sections.append(cap_tbl)

        if not kpis:  # only capital data — the KPI grid skips silently
            latest_cap = cap["periods"][0]
            kpis = [
                kpi("Capital Social", fmt_brl(latest_cap.get("valor_capital")),
                    "Capital social realizado (FRE)."),
                kpi("Ações Totais", fmt_int(latest_cap.get("qtd_acoes_total")),
                    "Ações emitidas ON+PN (FRE)."),
            ]

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}
