"""skills/cvm/financials/validation.py -- Cross-statement consistency checks.

This module provides a single public function, ``validate_statement_consistency``,
that checks whether the numbers within a single statement period are
internally consistent (e.g., BPA 1 = 1.01 + 1.02; DRE 3.03 = 3.01 - 3.02;
etc.). It does NOT raise — instead, it returns a list of human-readable
warning strings describing each detected mismatch.

The check is INTENDED to surface data-entry or extraction bugs, not to
enforce strict accounting identity. A 5% tolerance is applied before
flagging — within tolerance, the period is considered consistent.

Usage:
    from skills.cvm.financials.validation import validate_statement_consistency

    r = bpp(company="PETR4", periods=5)
    warnings = validate_statement_consistency(r.get("periods", []), "bpp")
    for w in warnings:
        print(w)
"""
from __future__ import annotations


# Tolerance (5%) for cross-line consistency checks. Within tolerance, the
# period is considered consistent (no warning emitted). The tolerance is
# generous because filers sometimes round sub-totals differently across
# years, and small inconsistencies (< 5%) are usually rounding rather than
# data errors.
_TOLERANCE = 0.05


# [v2.0.17] mistral H-S1 — the warning strings ride the WebUI's Red
# Flags financeiro subtab VERBATIM (the Detalhe column), and the app's
# non-negotiable is PT-BR copy on every user-facing surface. These two
# helpers keep the numbers PT-BR too (dot thousands, comma decimals) —
# the old EN "497,549,000,000 ... 37.5% off" mixed formats in one
# sentence.
# [v2.0.18] mistral I-O1 (the v2.0.17 review round) — this block was
# pasted TWICE back-to-back (an identical second def silently won; a
# future edit to the first one would change nothing). One copy now.
def _fmt_int(n: float) -> str:
    """497549000000.0 → '497.549.000.000' (− U+2212 on negatives).

    [v2.0.18] deepseek 7 — sub-1 values keep ONE decimal (the old
    ``:,.0f`` rounded 0.5 → '0': a 0,5% divergence read "0% de
    divergência" — a real divergence that looked like none). The
    decimal reads PT-BR (comma), like every number here.
    """
    if abs(n) < 1.0:
        return (f"{n:.1f}".replace(".", ",")
                .replace("-", "\u2212"))
    return (f"{n:,.0f}".replace(",", ".")
            .replace("-", "\u2212"))


def _fmt_pct(x: float) -> str:
    """37.53 → '37,5' (one decimal, comma separator)."""
    return f"{x:.1f}".replace(".", ",")


def _get_valor(accounts: dict, codigo: str) -> float | None:
    """Extract the ``valor_brl`` for a given codigo from a period's accounts.

    Args:
        accounts: ``{codigo: {label, section, valor_brl}}`` dict.
        codigo: CVM account code to look up (e.g. "1", "3.03", "7.08.04").

    Returns:
        The ``valor_brl`` as a float, or None if the codigo is missing or
        its value cannot be coerced to float.
    """
    if not accounts or codigo not in accounts:
        return None
    entry = accounts[codigo]
    if not isinstance(entry, dict):
        return None
    valor = entry.get("valor_brl")
    if valor is None:
        return None
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _pct_diff(observed: float, expected: float) -> float:
    """Return |observed - expected| / max(|expected|, 1.0) as a fraction.

    The denominator is clamped to >= 1.0 to avoid huge percentages when
    ``expected`` is near zero (e.g., DVA distribution summing to 0 when a
    filer has no wealth to distribute). For very small expected values, we
    treat the absolute difference as the percentage (so a 1 BRL mismatch
    on a 0 expected sum is 100% — flagged).
    """
    denom = max(abs(expected), 1.0)
    return abs(observed - expected) / denom


def _check_dva(period: dict, date_key: str) -> list[str]:
    """DVA: 7.08 ≈ 7.08.01 + 7.08.02 + 7.08.03 + 7.08.04 (and 7.10/7.11.*)."""
    accounts = period.get("accounts", {})
    warnings: list[str] = []

    # Total to distribute: prefer old-chart 7.08, fall back to new-chart 7.10
    total = _get_valor(accounts, "7.08")
    total_label = "7.08"
    if total is None:
        total = _get_valor(accounts, "7.10")
        total_label = "7.10"
    if total is None:
        return warnings  # Nothing to compare against

    # Distribution-side lines: prefer old-chart 7.08.0x, fall back to new-chart 7.11.0x
    components = []
    for old_code, new_code, label in [
        ("7.08.01", "7.11.01", "Pessoal"),
        ("7.08.02", "7.11.02", "Impostos"),
        ("7.08.03", "7.11.03", "Capital de Terceiros"),
        ("7.08.04", "7.11.04", "Capital Próprio"),
    ]:
        v = _get_valor(accounts, old_code)
        if v is None:
            v = _get_valor(accounts, new_code)
        if v is not None:
            components.append(v)

    if not components:
        return warnings  # No distribution lines to sum against

    expected = sum(components)
    if _pct_diff(total, expected) > _TOLERANCE:
        warnings.append(
            f"DVA {date_key}: o total {total_label}={_fmt_int(total)} diverge "
            f"da soma das linhas de distribuição ({len(components)} "
            f"componentes)={_fmt_int(expected)} "
            f"({_fmt_pct(_pct_diff(total, expected) * 100)}% de divergência)"
        )
    return warnings


def _check_dre(period: dict, date_key: str) -> list[str]:
    """DRE: 3.01 - 3.02 ≈ 3.03 (revenue - costs ≈ gross profit).

    [v2.0.15] BOTH SIGN CONVENTIONS — the user's PETR4 report exposed a
    false-alarm class: CVM filers that report the cost line (3.02) as a
    NEGATIVE value (the signed-deduction convention). Under that
    convention the gross-profit identity is ``3.03 = 3.01 + 3.02`` (a
    negative cost ADDED), and the classic ``3.01 - 3.02`` expectation
    overshoots by exactly ``2 × |3.02|`` — the check then flagged a
    stable 50-70% "divergence" on every year of a perfectly consistent
    statement (PETR4: 3.01=497,549,000,000, 3.02=-260,551,000,000 →
    classic expectation 758,100,000,000 vs 3.03=236,998,000,000, while
    the signed identity closes at EXACTLY 236,998,000,000). The check
    now tries BOTH expectations and warns only when NEITHER closes
    within the tolerance.
    """
    accounts = period.get("accounts", {})
    warnings: list[str] = []

    revenue = _get_valor(accounts, "3.01")
    cogs = _get_valor(accounts, "3.02")
    gross_profit = _get_valor(accounts, "3.03")

    if revenue is None or cogs is None or gross_profit is None:
        return warnings  # Need all three to check

    # Classic convention: cost reported POSITIVE, 3.03 = 3.01 - 3.02.
    expected = revenue - cogs
    # Signed convention: cost reported NEGATIVE, 3.03 = 3.01 + 3.02.
    signed_expected = revenue + cogs

    diff_classic = _pct_diff(gross_profit, expected)
    diff_signed = _pct_diff(gross_profit, signed_expected)

    if diff_classic > _TOLERANCE and diff_signed > _TOLERANCE:
        # [v2.0.16] deepseek 5 — the warning names BOTH expectations
        # when the cost is signed (the reader of the summary table sees
        # that the check tested the two conventions, not just the
        # classic identity — the signed read already lives in the
        # Red Flags detail lines; the summary now says it too).
        # [v2.0.18] deepseek 6 — a NEGATIVE cogs no longer double-signs
        # the classic line: the classic identity reads |COGS| (an
        # expectation of "497,5 bi − −260,5 bi" printed a subtraction
        # followed by a negative) and the signed line parenthesizes
        # the negative addend.
        classic_cogs = abs(cogs) if cogs < 0 else cogs
        classic_expected = revenue - classic_cogs
        msg = (
            f"DRE {date_key}: Resultado Bruto 3.03={_fmt_int(gross_profit)} "
            f"diverge de Receita 3.01 \u2212 COGS 3.02 = "
            f"{_fmt_int(revenue)} \u2212 {_fmt_int(classic_cogs)} = "
            f"{_fmt_int(classic_expected)} "
            f"({_fmt_pct(diff_classic * 100)}% de divergência)"
        )
        if cogs < 0:
            msg += (f" (na convenção com sinal, 3.01 + 3.02 = "
                    f"{_fmt_int(revenue)} + ({_fmt_int(cogs)}) = "
                    f"{_fmt_int(signed_expected)}, "
                    f"{_fmt_pct(diff_signed * 100)}% de divergência)")
        warnings.append(msg)
    return warnings


def _norm_desc(s: str | None) -> str:
    """[v2.1.3] Lowercased, accent-stripped descricao — the tolerant compare."""
    import unicodedata
    return (unicodedata.normalize("NFKD", s or "")
            .encode("ascii", "ignore").decode().lower())


def _label_of(accounts: dict, codigo: str) -> str:
    """The account's label (descricao), normalized — '' when absent."""
    try:
        return _norm_desc((accounts.get(codigo) or {}).get("label"))
    except Exception:
        return ""


def is_new_chart_bpa(accounts: dict) -> bool:
    """[v2.1.3 · deepseek 3 / openai 4] The NEW-chart BPA signature — the
    newer CVM plan reuses 1.01 for "Caixa e Equivalentes" and 1.02 for
    "Aplicações Financeiras" (sub-lines, NOT the Circulante/Não
    Circulante totals), so the ``1 = 1.01 + 1.02`` identity does not
    hold BY DESIGN there. Detected from the rows' own labels — the
    check that cannot run must not paint a ⚠ divergence."""
    l101 = _label_of(accounts, "1.01")
    l102 = _label_of(accounts, "1.02")
    if "caixa" in l101:
        return True
    if "aplicac" in l102:
        return True
    return False


def _check_bpa(period: dict, date_key: str) -> list[str]:
    """BPA: 1 ≈ 1.01 + 1.02 (total assets ≈ current + non-current).

    NOTE: Multiple labels per code (CVM chart drift). OLD chart: 1.01 =
    "Ativo Circulante", 1.02 = "Ativo Não Circulante". NEW chart: 1.01 =
    "Caixa e Equivalentes", 1.02 = "Aplicações Financeiras" (subsets of
    current assets, NOT the full current-asset total).
    [v2.1.3 · deepseek 3 / openai 4] The new-chart signature returns NO
    warning — a KNOWN structural mismatch is not an accounting red flag;
    the caller (build_red_flags_section) paints it "Não aplicável (plano
    novo)" via is_new_chart_bpa().
    """
    accounts = period.get("accounts", {})
    warnings: list[str] = []

    total = _get_valor(accounts, "1")
    current = _get_valor(accounts, "1.01")
    non_current = _get_valor(accounts, "1.02")

    if total is None or current is None or non_current is None:
        return warnings
    if is_new_chart_bpa(accounts):
        return warnings      # the identity does not apply — no false ⚠

    expected = current + non_current
    if _pct_diff(total, expected) > _TOLERANCE:
        warnings.append(
            f"BPA {date_key}: Ativo Total 1={_fmt_int(total)} diverge de "
            f"1.01 + 1.02 = {_fmt_int(current)} + {_fmt_int(non_current)} = "
            f"{_fmt_int(expected)} "
            f"({_fmt_pct(_pct_diff(total, expected) * 100)}% de divergência) "
            f"— pode indicar preenchimento no plano NOVO, onde 1.01/1.02 "
            f"são sublinhas, não totais"
        )
    return warnings


def _check_bpp(period: dict, date_key: str) -> list[str]:
    """BPP: 2 ≈ 2.01 + 2.02 + {2.03|2.08} (total ≈ current + non-current + PL).

    For NEW-chart filers 2.03 is amortized-cost debt (NOT equity) and
    the PL lives at 2.08 — the check PREFERS 2.08 when it exists and
    the warning names the code it actually used ([v2.0.18] openai 2:
    the identity string always said "2.03" even when the value came
    from 2.08, pointing an investigator at the wrong account).
    [v2.1.3 · the reviews' taxonomy round] The preference is
    DESCRIPTION-AWARE: an old-chart filer's 2.08 is "Lucros ou
    Prejuízos Acumulados" (a PL SUBSET, not the total) — preferring
    it over 2.03 reads the wrong equity. 2.08 wins when its label
    names the PL (the new chart) or when no label is judgeable
    (synthetic/legacy rows — the v2.0.18 behavior); 2.03 wins when
    2.08's label names a subset or nothing PL-like.
    """
    accounts = period.get("accounts", {})
    warnings: list[str] = []

    total = _get_valor(accounts, "2")
    current = _get_valor(accounts, "2.01")
    non_current = _get_valor(accounts, "2.02")
    # [v2.0.18] openai 2 — the selected CODE rides with the selected
    # VALUE (the warning names what it computed with).
    equity_code = "2.03"
    equity = _get_valor(accounts, equity_code)
    equity_new = _get_valor(accounts, "2.08")

    # For NEW-chart filers, prefer 2.08 over 2.03 (mirrors the pl engine) —
    # [v2.1.3] unless its own label says it is the old chart's retained-
    # earnings SUBSET ("lucros/prejuízos acumulados"), where 2.03 is the
    # total and 2.08 would understate the equity.
    if equity_new is not None:
        l208 = _label_of(accounts, "2.08")
        prefer_208 = ("patrimonio liquido" in l208) or (not l208)
        if prefer_208:
            equity = equity_new
            equity_code = "2.08"

    if total is None or current is None or non_current is None or equity is None:
        return warnings

    expected = current + non_current + equity
    if _pct_diff(total, expected) > _TOLERANCE:
        warnings.append(
            f"BPP {date_key}: Passivo Total 2={_fmt_int(total)} diverge de "
            f"2.01 + 2.02 + {equity_code} = {_fmt_int(current)} + "
            f"{_fmt_int(non_current)} + {_fmt_int(equity)} = "
            f"{_fmt_int(expected)} "
            f"({_fmt_pct(_pct_diff(total, expected) * 100)}% de divergência)"
        )
    return warnings


def _check_dfc(period: dict, date_key: str) -> list[str]:
    """[v2.1.3 · mistral F1] DFC: 6.05 ≈ 6.01 + 6.02 + 6.03 (+ 6.04) —
    the net cash change the statement itself declares closes with the
    three flows (the FX-adjustment line 6.04 rides along when the
    filer populates it; the two cheapest accounting identities the
    dead ``dfc_result`` parameter should always have owned)."""
    accounts = period.get("accounts", {})
    warnings: list[str] = []

    fco = _get_valor(accounts, "6.01")
    fci = _get_valor(accounts, "6.02")
    fcf = _get_valor(accounts, "6.03")
    total = _get_valor(accounts, "6.05")
    if total is None or fco is None or fci is None or fcf is None:
        return warnings

    fx = _get_valor(accounts, "6.04") or 0.0
    expected = fco + fci + fcf + fx
    if _pct_diff(total, expected) > _TOLERANCE:
        warnings.append(
            f"DFC {date_key}: o Aumento/Redução de Caixa 6.05="
            f"{_fmt_int(total)} diverge de FCO 6.01 + FCI 6.02 + FCF 6.03 "
            f"(+ 6.04) = {_fmt_int(fco)} + {_fmt_int(fci)} + "
            f"{_fmt_int(fcf)} + {_fmt_int(fx)} = {_fmt_int(expected)} "
            f"({_fmt_pct(_pct_diff(total, expected) * 100)}% de divergência)"
        )
    return warnings


# The codes each statement check NEEDS to run — the coverage reader the
# Red Flags tri-state rides ([v2.1.3 · openai 2]: "clean" and "could not
# run" must never read the same).
_CHECK_REQUIRED_CODES: dict[str, list[str]] = {
    "bpa": ["1", "1.01", "1.02"],
    "bpp": ["2", "2.01", "2.02"],
    "dre": ["3.01", "3.02", "3.03"],
    "dva": [],      # total (7.08|7.10) + any component — special-cased
    "dfc": ["6.01", "6.02", "6.03", "6.05"],
}


def statement_check_coverage(periods: list[dict],
                              statement_type: str) -> int:
    """[v2.1.3 · openai 2] How many periods carried EVERY code the check
    needs — 0 means "Não verificável" (missing data), never "OK": an
    empty warning list on an unchecked statement is not a clean result.
    DVA reads a total (7.08|7.10) + at least one distribution line."""
    statement_type = (statement_type or "").lower().strip()
    need = _CHECK_REQUIRED_CODES.get(statement_type)
    if need is None:
        return 0
    n = 0
    for p in periods or []:
        if not isinstance(p, dict):
            continue
        acc = p.get("accounts") or {}
        if statement_type == "dva":
            has_total = (_get_valor(acc, "7.08") is not None
                         or _get_valor(acc, "7.10") is not None)
            has_comp = any(
                _get_valor(acc, c) is not None
                for c in ("7.08.01", "7.08.02", "7.08.03", "7.08.04",
                          "7.11.01", "7.11.02", "7.11.03", "7.11.04"))
            if has_total and has_comp:
                n += 1
        else:
            if all(_get_valor(acc, c) is not None for c in need):
                n += 1
    return n


def validate_statement_consistency(
    periods: list[dict],
    statement_type: str,
) -> list[str]:
    """Check cross-line consistency for each period in a statement.

    For each period dict in ``periods``, checks the internal arithmetic
    identity of the statement (e.g., BPA 1 ≈ 1.01 + 1.02). Returns a list
    of human-readable warning strings describing each detected mismatch.
    Does NOT raise.

    Args:
        periods: List of period dicts (as returned by the dva/dre/bpa/bpp
            standalone modes). Each dict must have a ``data_fim_exerc`` key
            (used as the period identifier in warning strings) and an
            ``accounts`` key holding ``{codigo: {label, section, valor_brl}}``.
        statement_type: One of ``"dva"``, ``"dre"``, ``"bpa"``, ``"bpp"``.
            Determines which consistency check is applied.

    Returns:
        List of warning strings. Empty list if all periods are consistent
        (within 5% tolerance) or if no periods are provided. Periods that
        lack the necessary codes to perform a check are silently skipped
        (no warning emitted for missing data).
    """
    if not periods:
        return []

    statement_type = statement_type.lower().strip()
    checker = {
        "dva": _check_dva,
        "dre": _check_dre,
        "bpa": _check_bpa,
        "bpp": _check_bpp,
        "dfc": _check_dfc,
    }.get(statement_type)

    if checker is None:
        return [
            f"statement_type desconhecido '{statement_type}'. "
            f"Suportados: dva, dre, bpa, bpp, dfc."
        ]

    warnings: list[str] = []
    for period in periods:
        if not isinstance(period, dict):
            continue
        date_key = str(period.get("data_fim_exerc", "?"))
        warnings.extend(checker(period, date_key))
    return warnings
