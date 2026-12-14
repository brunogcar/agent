"""engines/_desc_match.py — accent-tolerant description-LIKE builder +
shared desc-fallback query helpers (snapshots + flows).

[v1.28.6 fix 1] THE ACCENT BUG. Every DRE engine's description-search
fallback built its LIKE clause from UNACCENTED stems ("Lucro Liquido",
"Receitas de Intermediacao Financeira") — but the real CVM DFP/ITR data
carries ACCENTED descriptions ("Lucro Líquido do Período", "Receitas de
Intermediação Financeira"), and SQLite's LIKE is accent-SENSITIVE. The
fallbacks were dead code in production: a financial-sector filer (banks,
insurers, B3's own B3SA3) whose DRE doesn't use the commercial template
codes (3.01/3.05/3.11) matched NOTHING, and its engines returned None —
the "Financials unavailable: no data from calculations engines" wall.

THE FIX. desc_like_clause() expands each stem into BOTH forms (accented
AND unaccented) and ORs them, so whichever way the filer spelled the
account — and whichever way a future stem author writes it — the
fallback matches:

    desc_like_clause(("Lucro Líquido",))
    # (c.descricao LIKE '%Lucro Líquido%' OR c.descricao LIKE '%Lucro Liquido%')

Stems may be plain strings (auto-expanded to both forms) or explicit
tuples of variants when a stem has more than one real-world spelling.

[v1.28.7] THE SHARED QUERY HELPERS. The v1.28.6 fix left every engine
hand-rolling its own fallback query. desc_snapshots() (BPA/BPP) and the
NEW desc_flows() (DRE/DFC — added for the financial-template round)
centralize them: code-prefix + accent-tolerant stems, optional grupo
filter and NOT-LIKE exclusions, deduped per period with the SHORTEST
codigo (the parent/total account) winning — the old DRE fallbacks took
the FIRST row per period with no parent/child preference.
"""

from __future__ import annotations

import unicodedata
from typing import Iterable

# Accent map for the Portuguese characters the CVM labels carry.
_ACCENTS = {
    "á": "a", "à": "a", "ã": "a", "â": "a", "ä": "a",
    "é": "e", "è": "e", "ê": "e", "ë": "e",
    "í": "i", "ì": "i", "î": "i", "ï": "i",
    "ó": "o", "ò": "o", "õ": "o", "ô": "o", "ö": "o",
    "ú": "u", "ù": "u", "û": "u", "ü": "u",
    "ç": "c", "ñ": "n",
}


def strip_accents(s: str) -> str:
    """'Lucro Líquido' -> 'Lucro Liquido' (NFD + Latin-1 fallback)."""
    out = []
    for ch in unicodedata.normalize("NFD", s):
        if unicodedata.category(ch) == "Mn":
            continue
        out.append(_ACCENTS.get(ch, ch))
    return "".join(out)


def desc_matches(descricao: str | None, *stems: str) -> bool:
    """[v2.1.3 · openai 3] Case/accent-tolerant CONTAINMENT check for a
    single row's descricao — the code-anchored engines' taxonomy guard
    (the newer CVM chart reuses codes 1.01/1.02/2.01/2.02 for OTHER
    accounts, so an engine reading a bare code must verify the row's
    own description before trusting it). Empty descricao → False (the
    caller decides what a judge-less row means)."""
    if not descricao:
        return False
    d = strip_accents(descricao).lower()
    return any(strip_accents(s).lower() in d for s in stems)


def stem_variants(stem: str) -> tuple[str, ...]:
    """The LIKE variants for one stem: accented + unaccented (deduped).

    A stem written WITHOUT accents also gets its accented form ONLY when
    the accent can be inferred — that is not possible in general, so the
    contract is: WRITE STEMS ACCENTED (the way the CVM data spells them)
    and the unaccented twin is generated for free (older/odd datasets).
    A stem that is already unaccented simply also matches itself.
    """
    s = stem.strip()
    if not s:
        return (s,)
    plain = strip_accents(s)
    if plain == s:
        return (s,)
    return (s, plain)


def desc_like_clause(stems: Iterable[str | tuple[str, ...]],
                     column: str = "c.descricao") -> tuple[str, list[str]]:
    """Build the OR-ed accent-tolerant LIKE clause for a description search.

    Args:
        stems: the description stems. Plain strings are accent-expanded
            (both forms); tuples list explicit variants verbatim.
        column: the SQL column reference (default "c.descricao").

    Returns:
        (clause, params) — e.g.
        ("(c.descricao LIKE ? OR c.descricao LIKE ?)", ["%Lucro Líquido%", ...])
        ("(1=0)", []) when no stem survives — keeps the caller's SQL valid.
    """
    parts: list[str] = []
    params: list[str] = []
    for stem in stems:
        variants: tuple[str, ...]
        if isinstance(stem, tuple):
            variants = tuple(v.strip() for v in stem if v and v.strip())
        else:
            variants = stem_variants(str(stem))
        for v in variants:
            parts.append(f"{column} LIKE ?")
            params.append(f"%{v}%")
    if not parts:
        return ("(1=0)", [])
    return ("(" + " OR ".join(parts) + ")", params)


def desc_snapshots(conn, empresa_ids: list[int], code_prefix: str,
                   stems: Iterable[str], meses: tuple[int, ...] = (12,)):
    """[v1.28.6 fix 1] BPA/BPP snapshot fallback: code-prefix + desc stems.

    The balance-sheet engines (pl / cash / debt / total_assets) had NO
    description fallback — a filer whose BPA/BPP doesn't carry the exact
    standard codes (financial-template filers) returned nothing. This
    helper queries contas by codigo LIKE 'prefix%' AND the accent-tolerant
    description stems, deduped per data_fim_exerc (shortest codigo — the
    parent account — with a non-zero value wins; parent+child matches
    never double-count).

    Returns rows shaped like the engines' primary queries
    (codigo, valor, escala, moeda, descricao, data_fim_exerc, meses, ano),
    query-ordered (ano DESC, date DESC), one row per date.

    [v2.2.1.16] ITEM 5 — the MOEDA guard rides here too: a non-REAL row
    is skipped (the engine's loop then never sees it — the guard the
    engines' own sites apply), so the fallback never reads a foreign
    amount as BRL either.
    """
    from core.br_validator import parse_escala, moeda_is_brl

    if not empresa_ids:
        return []
    emp_ph = ",".join("?" * len(empresa_ids))
    mes_ph = ",".join("?" * len(meses))
    clause, params = desc_like_clause(stems)
    rows = conn.execute(
        f"""SELECT c.codigo, c.valor, c.escala, c.moeda, c.descricao,
                   c.data_fim_exerc, c.meses, e.ano
            FROM contas c JOIN empresas e ON c.id_empresa = e.id
            WHERE c.id_empresa IN ({emp_ph})
              AND c.consolidado = 1
              AND c.codigo LIKE ?
              AND {clause}
              AND c.meses IN ({mes_ph})
            ORDER BY e.ano DESC, c.data_fim_exerc DESC,
                     length(c.codigo) ASC""",
        empresa_ids + [code_prefix + "%"] + params + list(meses),
    ).fetchall()

    best: dict[str, tuple[str, object]] = {}
    for r in rows:
        if not moeda_is_brl(r["moeda"]):        # [v2.2.1.16] ITEM 5
            continue
        try:
            valor = float(r["valor"] or 0) * parse_escala(r["escala"])
        except (TypeError, ValueError):
            continue
        if valor == 0:
            continue
        d = r["data_fim_exerc"]
        if d not in best or len(r["codigo"]) < len(best[d][0]):
            best[d] = (r["codigo"], r)
    out = []
    for d, (_code, r) in best.items():
        out.append(r)
    return out


def desc_flows(conn, empresa_ids: list[int], code_prefix: str,
               stems: Iterable[str | tuple[str, ...]], meses: tuple[int, ...],
               per: str = "year", exclude_stems: Iterable[str] = (),
               group_like: str | None = None) -> dict[str, dict]:
    """[v1.28.7] FLOW-statement (DRE/DFC) desc fallback: code-prefix + stems.

    The DRE engines' description fallbacks each hand-rolled this query and
deduped per period by taking the FIRST matching row — no preference
    between a parent/total account and its children when both match, and
    no way to exclude lookalike lines. desc_flows() centralizes the
    flow-statement shape:

      - query: contas c JOIN empresas e, id_empresa IN (...),
        consolidado=1, codigo LIKE 'prefix%', the accent-tolerant
        desc_like_clause(stems), optional ``c.grupo LIKE`` (group_like),
        meses IN (...), and each exclude_stem expanded via stem_variants()
        into AND-ed ``c.descricao NOT LIKE`` clauses.
      - dedup per period key: per="year" → key = str(e.ano) (the DFP
        shape: {"2024": {"value", "date"}}); per="date" → key =
        data_fim_exerc (the ITR shape: {"2024-06-30": {"value", "meses",
        "year"}}).
      - when several rows match one key, the SHORTEST codigo (the
        parent/total account) with a non-zero value wins; zero-value
        placeholder rows are skipped.

    exclude_stems matter: e.g. tax's "Imposto de Renda" stem substring-
    matches the EBT line "Resultado ANTES DO Imposto de Renda e
    Contribuição Social" — the ("antes do",) exclusion keeps the fallback
    from reading pre-tax income as tax expense. Same for financial
    result: "Resultado Financeiro" is a substring of the EBIT line
    "Resultado ANTES DO Resultado Financeiro e dos Tributos".

    Returns {} when nothing matches. parse_escala is applied (values in
    BRL). Shaped like the engines' existing fallback results, so an
    engine's _by_desc function becomes a thin wrapper.

    [v2.2.1.16] ITEM 5 — the MOEDA guard: non-REAL rows are skipped (a
    foreign amount never wins a period — same drop rule the engines'
    own sites apply).
    """
    from core.br_validator import parse_escala, moeda_is_brl

    if not empresa_ids:
        return {}
    emp_ph = ",".join("?" * len(empresa_ids))
    mes_ph = ",".join("?" * len(meses))
    clause, params = desc_like_clause(stems)

    sql = f"""SELECT c.codigo, c.valor, c.escala, c.moeda, c.descricao,
                     c.data_fim_exerc, c.meses, e.ano
              FROM contas c JOIN empresas e ON c.id_empresa = e.id
              WHERE c.id_empresa IN ({emp_ph})
                AND c.consolidado = 1
                AND c.codigo LIKE ?
                AND {clause}"""
    qparams: list = list(empresa_ids) + [code_prefix + "%"] + params
    if group_like:
        sql += " AND c.grupo LIKE ?"
        qparams.append(group_like)
    # Exclusion clause: every accent-variant of every exclude stem AND-ed
    # as NOT LIKE — one lookalike line family excluded per stem.
    for stem in exclude_stems:
        for v in stem_variants(str(stem)):
            sql += " AND c.descricao NOT LIKE ?"
            qparams.append(f"%{v}%")
    sql += f""" AND c.meses IN ({mes_ph})
            ORDER BY e.ano DESC, c.data_fim_exerc DESC,
                     length(c.codigo) ASC, c.codigo ASC"""
    qparams += list(meses)

    rows = conn.execute(sql, qparams).fetchall()

    result: dict[str, dict] = {}
    for r in rows:
        if not moeda_is_brl(r["moeda"]):        # [v2.2.1.16] ITEM 5
            continue
        try:
            valor = float(r["valor"] or 0) * parse_escala(r["escala"])
        except (TypeError, ValueError):
            continue
        if valor == 0:
            continue  # zero placeholder rows never win a period
        if per == "date":
            key = r["data_fim_exerc"]
            entry = {"value": valor, "meses": r["meses"], "year": r["ano"]}
        else:
            key = str(r["ano"])
            entry = {"value": valor, "date": r["data_fim_exerc"]}
        # Rows arrive length(codigo) ASC within a period, so the first
        # non-zero row IS the shortest codigo (parent/total account).
        if key not in result:
            result[key] = entry
    return result


__all__ = ["strip_accents", "stem_variants", "desc_like_clause",
           "desc_snapshots", "desc_flows"]
