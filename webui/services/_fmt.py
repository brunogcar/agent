"""webui/services/_fmt.py — THE one home of the shared PT-BR cell formatters.

[v1.28.11] The spin-off prep round. These five formatters used to live
as copy-pasted private twins across the services family — ``_fmt_date``
was defined 7x (macro, options, insiders, indexes, focus, fluxo,
shareholders), ``_br_month`` 6x, the ``_brl2``/``_brl4``/``_pct`` trio
lived only in macro but was imported through its private names by the
whole portfolio family. The no-forked-numerics rule ("ONE definition of
every number the user reads") was honored BETWEEN services and skills
but never INSIDE the family itself. One home now:

    from webui.services._fmt import fmt_date as _fmt_date

Every consumer keeps its underscore alias, so no call site changes —
the twins' def blocks simply became import lines (behaviorally identical:
all seven ``_fmt_date`` twins and all six ``_br_month`` twins produced
the same output on every real input; the unified versions keep the
passthrough-on-degraded contract — None/“—”/already-formatted survive).

The variants that are deliberately NOT here (different input/output
CONTRACTS — unifying them is a decision, not a dedup):
  - proventos._fmt_date    — ISO → dd/mm/yyyy but None → "-" (a value
    placeholder, not a passthrough);
  - portfolio_perf._pct / portfolio_views._pct_br /
    portfolio_provents._pct_br — None-PRESERVING percents (the chip
    pipelines must distinguish "no value" from a real 0,00%);
  - governance._pct        — takes a FRACTION (0.8889 → "88,89%"), the
    KPI-contract percents;
  - shareholders._pct      — takes an already-percent number via
    fmt_pct(already_percent=True) (CVM stores percent as stored);
  - home._ym_label         — the month label but None/"" → "-" (the
    DDM family tables' own value placeholder).

[v1.28.12] The DOMAIN display helpers are deliberately NOT here either
(external review's "22 edges" finding, adjudicated in
docs/webui/SPINOFF.md §4.5): the per-domain conventions — the DDM
family's `skills.ddm.*.helpers` (ações's plain BRL, dividends's
6-decimal DPA, fluxo's "R$ mi" compact), `skills.b3.index.helpers`'s
3-decimal participation % — live WITH their domains (they move wholesale
at the spin-off, so a service's `from skills.ddm.juros.helpers import
format_pct` is an INTERNAL import at the cut). The rule that holds:
generic PT-BR cell formatting has ONE home (THIS file); per-domain
display conventions live with their domain; the two never mix — and
every domain edge stays pinned in test_boundary.py's INVENTORY (a new
one is a conscious, plan-visible decision).

Enforced by tests/webui/test_boundary.py (the one-home guard): no
service may re-fork these — new cell formatters either land here or
carry a genuinely different contract under a different name.

At the spin-off (docs/webui/SPINOFF.md) this file travels with the
package — webui.ports is its only import outside webui.
"""
from __future__ import annotations

import re

from typing import Any

from webui.ports import fmt_num

# [v1.9 lineage] ISO date detector — the one regex, the one definition.
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_BR_MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun",
              "jul", "ago", "set", "out", "nov", "dez")


def fmt_date(s: Any) -> Any:
    """ISO "2026-12-31" → "31/12/2026" (padrão brasileiro).

    Non-ISO values pass through untouched so degraded "-" survives.
    Chart labels are the deliberate exception — they ship ISO on
    purpose: renderValChart detects all-ISO labels and formats the axis
    ticks + tooltip titles client-side (v1.8 fix1 convention), which
    also keeps valChartRange's label slicing trivial.
    """
    if isinstance(s, str) and _ISO_DATE_RE.match(s):
        return f"{s[8:10]}/{s[5:7]}/{s[:4]}"
    return s


def br_month(s: Any) -> Any:
    """'2026-06' → 'jun/2026' (short PT-BR month, sortable by _valSortKey).

    Non-month values pass through untouched so degraded inputs keep
    their placeholders. The client's _valSortKey parses this form back
    into chronological order.
    """
    if isinstance(s, str) and len(s) >= 7 and s[4] == "-":
        try:
            m = int(s[5:7])
            if 1 <= m <= 12:
                return f"{_BR_MONTHS[m - 1]}/{s[:4]}"
        except ValueError:
            pass
    return s


def pct(v: Any, dec: int = 2) -> str:
    """12.7989... → '12,80%'. None → '-'."""
    if v is None:
        return "-"
    return fmt_num(v, decimals=dec).replace("-", "-") + "%"


def brl4(v: Any) -> str:
    """5.8889 → 'R$ 5,8889' (ptax 4-decimal convention). None → '-'."""
    if v is None:
        return "-"
    return "R$ " + fmt_num(v, decimals=4)


def brl2(v: Any) -> str:
    """1621.0 → 'R$ 1.621,00'. None → '-'."""
    if v is None:
        return "-"
    return "R$ " + fmt_num(v, decimals=2)

def brl_compact(v: Any) -> str:
    """[v2.1.4] 1_588_295_737.35 → 'R$ 1,59 bi' · 25_500_000 → 'R$ 25,5 mi' ·
    42_000 → 'R$ 42 mil' (the liquidity volumes' own scale — a 10-digit
    plain BRL reads nothing at a glance). None/negative → '—'.
    """
    if v is None or v < 0:
        return "—"
    if v >= 1e9:
        return "R$ " + fmt_num(v / 1e9, decimals=2) + " bi"
    if v >= 1e6:
        return "R$ " + fmt_num(v / 1e6, decimals=1) + " mi"
    if v >= 1e3:
        return "R$ " + fmt_num(v / 1e3, decimals=0) + " mil"
    return "R$ " + fmt_num(v, decimals=0)
