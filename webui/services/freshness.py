"""webui/services/freshness.py — the inline data-freshness line.

[v2.0.9] The roadmap's "Inline data freshness + gap indicators"
(openai's #3): BESIDE the actual KPIs — the source, the last
observation date, the last successful sync and the missing-month
warning. ONE builder every payload shares (the Painel's macro row +
the Mercado families' KPI rows); the client renders the line above
the KPIs.

The shape of one part: (label, last_obs, sync_key, monthly) —
``last_obs`` is the series' own last observation (YYYY-MM-DD or
YYYY-MM), ``sync_key`` is the sync_guard registry key whose
``synced_at`` answers "when did we last talked to the source",
``monthly`` turns the missing-month check on (a MONTHLY series whose
last observation is ≥ 2 calendar months behind today carries a
warning — the publication lag is ~half a month, one month behind is
normal mid-cycle).

The line is PRE-FORMATTED PT-BR (the house rule — the client only
renders): "🛰️ BCB SGS · obs 01/12/2026 · sync 02/12 16:30 · DDM
Juros · obs out/2026 · sync 29/11 17:50" + the per-source warnings.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

_BR_MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun",
              "jul", "ago", "set", "out", "nov", "dez")


def _obs_label(last_obs: str | None) -> str:
    """'2026-10' → 'out/2026'; '2026-12-01' → '01/12/2026'."""
    s = str(last_obs or "")
    if len(s) >= 10:
        return f"{s[8:10]}/{s[5:7]}/{s[:4]}"
    if len(s) == 7 and s[4] == "-":
        try:
            mi = int(s[5:]) - 1
            if 0 <= mi < 12:
                return f"{_BR_MONTHS[mi]}/{s[:4]}"
        except ValueError:
            pass
    return s or "?"


def _sync_label(sync_ts: str | None) -> str:
    """'2026-12-02T16:30:12' → '02/12 16:30' (the compact sync stamp)."""
    s = str(sync_ts or "")
    try:
        ts = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return ts.strftime("%d/%m %H:%M")
    except ValueError:
        return "?"


def _months_behind(last_obs: str | None, today: date | None = None) -> int:
    """The calendar months between the last observation and today
    (monthly series only; 1 = the normal publication lag)."""
    s = str(last_obs or "")[:7]
    try:
        y, m = int(s[:4]), int(s[5:7])
    except (ValueError, IndexError):
        return 0
    t = today or date.today()
    return (t.year * 12 + t.month) - (y * 12 + m)


def freshness_line(parts: list[dict[str, Any]],
                   syncs: dict[str, str] | None = None) -> str | None:
    """One compact freshness line from the per-source parts.

    parts: [{"label": "BCB SGS", "last_obs": "2026-12-01",
             "sync": "sgs", "monthly": False}, …]
    syncs: the raw get_freshness() map (sync key → synced_at) — the
    ONE read answers every part's stamp (no per-part DB hits).
    Returns None when no part carries an observation (nothing to
    be fresh about — the error notes own that case).
    """
    syncs = syncs or {}
    bits: list[str] = []
    warns: list[str] = []
    for p in parts:
        last_obs = p.get("last_obs") or None
        if not last_obs:
            continue
        stamp = _obs_label(last_obs)
        sync_ts = syncs.get(p.get("sync") or "")
        bit = f"{p.get('label', '?')} · obs {stamp}"
        if sync_ts:
            bit += f" · sync {_sync_label(sync_ts)}"
        bits.append(bit)
        # [v2.0.9] The missing-month warning: a MONTHLY series two or
        # more calendar months behind today has a GAP (the publication
        # lag is ~half a month — one month behind is mid-cycle normal).
        if p.get("monthly") and _months_behind(last_obs) >= 2:
            warns.append(f"{p.get('label', '?')}: mês faltando "
                         f"(última observação {stamp})")
    if not bits:
        return None
    out = "🛰️ " + " · ".join(bits)
    for w in warns:
        out += f" · ⚠️ {w}"
    return out
