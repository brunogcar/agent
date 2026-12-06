"""skills/cvm/financials/report/analysis.py -- Analytical sections.

Hosts the point-in-time analytical sections that augment the dashboard
(usually appended to the Overview tab or rendered as standalone cards).

Public builders:
  - ``build_red_flags_section(...)`` — accounting consistency checks (BPA/BPP/
    DRE/DVA identities + ROE-with-negative-PL + FCO 3Y decline).
  - ``build_dupont_section(ratios_payload)`` — DuPont 3-step ROE
    decomposition (Net Margin × Asset Turnover × Equity Multiplier).
  - ``build_altman_z_section(ratios_payload)`` — Altman Z-Score bankruptcy
    risk table with zone classification.
  - ``build_wacc_section(ratios_payload)`` — WACC vs ROE/ROIC value-creation
    table.
"""
from __future__ import annotations

from skills.cvm.financials.report._helpers import _fmt, _num_or_none


# ── [new commit] F14: Accounting red flags ───────────────────────────────────

def build_red_flags_section(
    bpa_result: dict,
    bpp_result: dict,
    dre_result: dict,
    dfc_result: dict,
    dva_result: dict,
    annual_periods: list[dict],
    full_detail: bool = False,
) -> dict:
    """[new commit] F14 — Accounting red flags (appended to Overview tab).

    Surfaces the cross-statement consistency checks already implemented in
    ``skills/cvm/financials/validation.py`` (BPA 1 ≈ 1.01+1.02; DRE
    3.03 ≈ 3.01-3.02; BPP 2 ≈ 2.01+2.02+2.03; DVA 7.08 ≈ Σ7.08.0x). Each
    statement's periods are checked; mismatches beyond the 5% tolerance
    surface as warnings.

    Also runs two extra checks (computed here, not in validation.py):
      - ROE with negative PL (silent None in metrics.py — flagged here).
      - FCO declining 3Y (earnings-quality red flag).

    Args:
        bpa_result, bpp_result, dre_result, dfc_result, dva_result:
            statement-mode results (each with ``periods`` list).
        annual_periods: list of annual period dicts (for FCO trend check).
        full_detail: [v2.0.14] the WebUI Red Flags subtab's ask ("explain
            eventual warnings") — the summary column keeps every warning
            UNTRUNCATED (the Overview's compact box keeps the 220-char
            clip for its one-line read; the dedicated subtab is where
            the full text lives).

    Returns:
        A ``type: "table"`` section with one row per check (pass/fail).
    """
    from skills.cvm.financials.validation import (
        validate_statement_consistency,
        statement_check_coverage,
        is_new_chart_bpa,
    )

    rows: list[list[str]] = []

    def _add_check(label: str, warnings: list[str],
                   status: str | None = None,
                   detail: str = "—") -> None:
        """[v2.1.3 · openai 2] THE TRI-STATE CHECK — "no divergence
        found" and "not enough data to test" are no longer the same
        ✓: ``status="na"`` paints ℹ Não aplicável (the check does not
        apply — e.g. the new CVM chart), ``status="nv"`` paints
        ℹ Não verificável (the required lines/periods are missing).
        Only a check that RAN and found nothing wears the ✓."""
        if status == "na":
            rows.append([label, "ℹ Não aplicável", detail])
            return
        if status == "nv":
            rows.append([label, "ℹ Não verificável", detail])
            return
        if not warnings:
            rows.append([label, "✓ OK", detail])
        else:
            # Truncate to first warning for compactness (full text in
            # collapsible below if needed).
            summary = "; ".join(warnings)
            if not full_detail and len(summary) > 220:
                summary = summary[:217] + "..."
            rows.append([label, "⚠ Divergência", summary])

    # Statement consistency checks (validation.py).
    # [v2.1.3 · the reviews] the BPP label names the PL SLOT (the check
    # prefers 2.08 when the filer's chart carries the equity there) and
    # the DFC identity joins the table (mistral F1 — the two cheapest
    # red flags in accounting, riding the data the dead parameter
    # already carried).
    for stmt_result, stmt_type, label in [
        (bpa_result, "bpa", "BPA: 1 = 1.01 + 1.02"),
        (bpp_result, "bpp", "BPP: 2 = 2.01 + 2.02 + PL (2.03|2.08)"),
        (dre_result, "dre", "DRE: 3.03 = 3.01 − 3.02"),
        (dfc_result, "dfc", "DFC: 6.05 = 6.01 + 6.02 + 6.03 (+ 6.04)"),
        (dva_result, "dva", "DVA: 7.08 = Σ(7.08.01-04)"),
    ]:
        if not isinstance(stmt_result, dict):
            continue
        if stmt_result.get("status") != "ok":
            continue
        periods = stmt_result.get("periods") or []
        warnings = validate_statement_consistency(periods, stmt_type)
        covered = statement_check_coverage(periods, stmt_type)
        if covered == 0:
            _add_check(label, [], status="nv",
                       detail="Sem as linhas/contas necessárias para rodar "
                              "a verificação neste exercício.")
            continue
        if stmt_type == "bpa" and any(
                is_new_chart_bpa(p.get("accounts") or {})
                for p in periods):
            # [v2.1.3 · deepseek 3 / openai 4] a KNOWN structural
            # mismatch is not an accounting warning — the new plan's
            # 1.01/1.02 are sub-lines, not totals.
            _add_check(label, [], status="na",
                       detail="Preenchimento no plano NOVO da CVM — 1.01/1.02 "
                              "são sublinhas (Caixa/Aplicações), não os "
                              "totais: a identidade não se aplica.")
            continue
        _add_check(label, warnings)

    # Extra check 1: ROE with negative PL.
    pl_warnings: list[str] = []
    pl_seen = 0
    if annual_periods:
        for p in annual_periods[:3]:  # latest 3 annual periods
            m = p.get("metrics") or {}
            pl = _num_or_none(m.get("patrimonio_liquido"))
            if pl is None:
                continue
            pl_seen += 1
            if pl < 0:
                pl_warnings.append(
                    f"{p.get('period', '?')}: PL negativo "
                    f"({pl:,.0f}) — ROE não é significativo."
                )
    if pl_seen == 0:
        _add_check("ROE: PL positivo (3 últimos anos)", [], status="nv",
                   detail="Sem PL informado nos últimos exercícios anuais.")
    else:
        _add_check("ROE: PL positivo (3 últimos anos)", pl_warnings)

    # Extra check 2: FCO declining 3Y (earnings-quality red flag).
    # [v2.1.3 · mistral F3 + deepseek F2] THE ACCRUAL SIGNAL joins the
    # monotonic decline: a year with PROFIT and NEGATIVE FCO (lucro sem
    # caixa — the classic accrual build-up) fires even when the trend
    # is not strictly falling.
    fco_warnings: list[str] = []
    fco_nodata = True
    sorted_periods = sorted(
        [p for p in annual_periods if p.get("period")],
        key=lambda p: str(p.get("period")),
    )
    if len(sorted_periods) >= 3:
        # Take last 3 periods (chronological), check FCO trend.
        last3 = sorted_periods[-3:]
        fco_vals = []
        for p in last3:
            m = p.get("metrics") or {}
            fco_vals.append(_num_or_none(m.get("fco")))
        if all(v is not None for v in fco_vals):
            fco_nodata = False
            # Flag if FCO strictly declined across all 3 periods.
            if fco_vals[0] > fco_vals[1] > fco_vals[2]:
                fco_warnings.append(
                    f"FCO caiu 3 anos consecutivos: "
                    f"{fco_vals[0]:,.0f} → {fco_vals[1]:,.0f} → "
                    f"{fco_vals[2]:,.0f}. Red flag de qualidade dos lucros."
                )
            # Lucro positivo com FCO negativo (o sinal de accruals).
            for p, fco in zip(last3, fco_vals):
                m = p.get("metrics") or {}
                lucro = _num_or_none(m.get("lucro_liquido"))
                if lucro is not None and lucro > 0 and fco < 0:
                    fco_warnings.append(
                        f"{p.get('period', '?')}: lucro positivo "
                        f"({_fmt(lucro, 'brl')}) com FCO negativo "
                        f"({_fmt(fco, 'brl')}) — lucro sem caixa "
                        f"(acumulação de accruals)."
                    )
    if fco_nodata:
        _add_check("FCO: tendência 3 anos (não-declínio)", [],
                   status="nv",
                   detail="FCO ausente em algum dos 3 últimos "
                          "exercícios anuais.")
    else:
        _add_check("FCO: tendência 3 anos (não-declínio)", fco_warnings)

    # [v2.1.7] THE EARNINGS-QUALITY TRIO (the v2.1.2 Financeiro review's
    # proposed NEW detections — the user's pick this round): receivables
    # growing faster than revenue (BPA 1.01.03 × DRE 3.01, YoY), inventory
    # build-up vs COGS (BPA 1.01.04 × DRE 3.02, YoY) and a sudden net
    # margin jump (|Δ| > 500bps YoY). All three read the SAME keyed
    # statements the identity checks validated (~85–90% reuse) — a YoY
    # pair only counts when BOTH years carry the account.

    def _acct_series(stmt_result: dict, code: str) -> dict[str, float]:
        """{data_fim: valor} for one account code, chronological pairs."""
        out: dict[str, float] = {}
        if not isinstance(stmt_result, dict):
            return out
        for p in stmt_result.get("periods") or []:
            accounts = p.get("accounts") or {}
            v = _num_or_none((accounts.get(code) or {}).get("valor_brl"))
            d = str(p.get("data_fim_exerc") or "")[:10]
            if v is not None and v != 0 and d:
                out[d] = v
        return out

    def _yoy_pairs(stock: dict[str, float],
                   flow: dict[str, float]) -> list[tuple[str, float, float]]:
        """[(target_year, stock_growth, flow_growth)] where both years of
        BOTH series exist — the receivables-vs-revenue / inventory-vs-COGS
        YoY read (a BPA year-end snapshot against a DRE same-year flow).
        Only CONSECUTIVE years pair (a 2-year gap is not a YoY growth)."""
        out: list[tuple[str, float, float]] = []
        dates = sorted(set(stock) & set(flow))
        for i in range(1, len(dates)):
            d_prev, d_cur = dates[i - 1], dates[i]
            try:
                if int(d_cur[:4]) != int(d_prev[:4]) + 1:
                    continue
            except ValueError:
                continue
            s0, s1 = stock[d_prev], stock[d_cur]
            f0, f1 = flow[d_prev], flow[d_cur]
            # [v2.1.8] claude 1 (reproduced with the real helper): CVM's
            # DRE 3.02 (custo) is normally a NEGATIVE figure — the old
            # `f0 <= 0` guard skipped every negative-cost pair, so the
            # estoques × custo check NEVER ran for the common convention
            # ("estoques +40% vs custo +5%" returned no pairs at all). A
            # flow now pairs on its OWN sign (the growth reads the same
            # both ways); a sign FLIP or a zero base still skips (the
            # growth would be meaningless). The stock side (BPA) stays
            # positive-only. claude's verify note rides too: ANNUAL pairs
            # only — the same-month guard keeps a Dec-31 BPA from pairing
            # with a Mar-31 (quarterly) DRE of the next year.
            if s0 <= 0 or s1 <= 0:
                continue
            if f0 == 0 or f1 == 0 or (f0 > 0) != (f1 > 0):
                continue
            if d_prev[5:7] != d_cur[5:7]:
                continue          # annual pairs read the same month-end
            out.append((d_cur, s1 / s0 - 1.0, f1 / f0 - 1.0))
        return out

    # Extra check 3: receivables growing faster than revenue.
    recv_warn: list[str] = []
    recv_pairs = _yoy_pairs(_acct_series(bpa_result, "1.01.03"),
                            _acct_series(dre_result, "3.01"))
    for d, rg, vg in recv_pairs:
        if rg > 0 and (rg - vg) >= 0.10:
            recv_warn.append(
                f"{d[:4]}: contas a receber +{rg * 100:.1f}% vs receita "
                f"{'+' if vg >= 0 else ''}{vg * 100:.1f}% — o a receber "
                f"cresceu {(rg - vg) * 100:.1f} p.p. mais rápido que a "
                f"receita (vendas reconhecidas sem caixa correspondente)."
            )
    if not recv_pairs:
        _add_check("BPA×DRE: contas a receber × receita (YoY)", [],
                   status="nv",
                   detail="Sem pares de exercícios com contas a receber "
                          "(1.01.03) E receita (3.01) preenchidos.")
    else:
        _add_check("BPA×DRE: contas a receber × receita (YoY)", recv_warn,
                   detail="; ".join(
                       f"{d[:4]}: a receber {rg * 100:+.1f}% · receita "
                       f"{vg * 100:+.1f}%"
                       for d, rg, vg in recv_pairs))

    # Extra check 4: inventory build-up vs COGS.
    inv_warn: list[str] = []
    inv_pairs = _yoy_pairs(_acct_series(bpa_result, "1.01.04"),
                          _acct_series(dre_result, "3.02"))
    for d, ig, cg in inv_pairs:
        if ig > 0 and (ig - cg) >= 0.10:
            inv_warn.append(
                f"{d[:4]}: estoques +{ig * 100:.1f}% vs custo dos vendidos "
                f"{'+' if cg >= 0 else ''}{cg * 100:.1f}% — estoque "
                f"acumulando {(ig - cg) * 100:.1f} p.p. acima do custo "
                f"(produção/venda sem sair pelo custo)."
            )
    if not inv_pairs:
        _add_check("BPA×DRE: estoques × custo dos vendidos (YoY)", [],
                   status="nv",
                   detail="Sem pares de exercícios com estoques (1.01.04) "
                          "E custo (3.02) preenchidos.")
    else:
        _add_check("BPA×DRE: estoques × custo dos vendidos (YoY)", inv_warn,
                   detail="; ".join(
                       f"{d[:4]}: estoques {ig * 100:+.1f}% · custo "
                       f"{cg * 100:+.1f}%"
                       for d, ig, cg in inv_pairs))

    # Extra check 5: sudden net-margin jump (|Δ| > 500bps YoY).
    margin_warn: list[str] = []
    margins: list[tuple[str, float]] = []
    for p in sorted(annual_periods or [],
                    key=lambda p: str(p.get("period") or "")):
        m = p.get("metrics") or {}
        rev = _num_or_none(m.get("receita_liquida"))
        lucro = _num_or_none(m.get("lucro_liquido"))
        if rev and rev > 0 and lucro is not None:
            margins.append((str(p.get("period") or "?")[:10],
                            lucro / rev))
    for i in range(1, len(margins)):
        d_prev, m_prev = margins[i - 1]
        d_cur, m_cur = margins[i]
        # [v2.1.8] deepseek 1 / mistral 5 — the CONSECUTIVE-YEAR guard the
        # two sibling checks above already wear: a missing DFP year used
        # to pair a 2022 margin with a 2024 one and fire a "YoY" warning
        # for what is ordinary two-year drift (the gap is visible in the
        # detail line, but the warning already fired).
        try:
            if int(d_cur[:4]) != int(d_prev[:4]) + 1:
                continue
        except ValueError:
            continue
        delta_bps = (m_cur - m_prev) * 10000.0
        if abs(delta_bps) > 500:
            margin_warn.append(
                f"{d_cur[:4]}: margem líquida "
                f"{m_prev * 100:.1f}% → {m_cur * 100:.1f}% "
                f"({delta_bps:+.0f}bps vs {d_prev[:4]}) — um salto acima "
                "de 5 p.p. num ano pede a explicação do que mudou "
                "(reestruturação, efeito único, reclassificação de "
                "receita/custo)."
            )
    if len(margins) < 2:
        _add_check("Margem líquida: salto > 5 p.p. (YoY)", [],
                   status="nv",
                   detail="Sem margem líquida computável em 2+ exercícios "
                          "anuais.")
    else:
        _add_check("Margem líquida: salto > 5 p.p. (YoY)", margin_warn,
                   detail="; ".join(
                       f"{d[:4]}: {m * 100:.1f}%"
                       for d, m in margins))

    # If no checks ran at all (all statements failed), show empty message.
    if not rows:
        return {
            "type": "collapsible",
            "title": "Red Flags Contábeis",
            "text": "Nenhum dado contábil disponível para validação.",
            "open": False,
        }

    has_warnings = any("⚠" in r[1] for r in rows)
    return {
        "type": "collapsible",
        "title": f"Red Flags Contábeis ({'atenção' if has_warnings else 'OK'})",
        "open": has_warnings,
        "sections": [{
            "title": "Verificações de Consistência Contábil",
            "description": (
                "Cada verificação compara identidades contábeis (e.g., "
                "Ativo = Circulante + Não Circulante) com tolerância de "
                "5%. Divergências podem indicar erro de extração, "
                "arredondamento ou troca de taxonomia (CVM 2012+)."
            ),
            "type": "table",
            "columns": ["Verificação", "Status", "Detalhe"],
            "rows": rows,
        }],
    }


# ── [v2.0] DuPont + Altman Z sections ────────────────────────────────────────

def build_dupont_section(ratios_payload: dict) -> dict | None:
    """Build a DuPont 3-step ROE decomposition section.

    Shows the 3 components (Net Margin, Asset Turnover, Equity Multiplier)
    as a table + bar chart. ROE = Net Margin × Asset Turnover × Equity Multiplier.

    [v2.0] New section for the financials dashboard. Uses ratios_payload
    from compute_all_ratios (point-in-time, no history_fn call).
    """
    from skills.cvm.calculations._registry import METRICS

    # [v2.1.3 · mistral F2] the DEAD dupont_history("__PLACEHOLDER__", …)
    # call is gone — it ran a bogus company id on every DuPont render and
    # never used the result (the components below read ratios_payload).

    # Actually, dupont_history needs the company. Let's use ratios_payload.
    # The compute_all_ratios call returns dupont_roe (the headline float).
    # For the decomposition, we compute it inline from the engines.
    dupont_roe = ratios_payload.get("dupont_roe")
    if dupont_roe is None:
        return None

    # Get components from ratios_payload if available, else compute from engines
    net_margin = ratios_payload.get("net_margin")
    asset_turnover = ratios_payload.get("asset_turnover")
    # equity_multiplier = total_assets / pl — not in ratios_payload, compute
    # from the dupont_roe / (net_margin * asset_turnover) if both available
    equity_multiplier = None
    if net_margin and asset_turnover and net_margin != 0 and asset_turnover != 0:
        equity_multiplier = dupont_roe / (net_margin * asset_turnover)

    rows = [
        ["Margem Líquida", _fmt(net_margin, "pct")],
        ["Giro do Ativo", _fmt(asset_turnover, "num")],
        ["Multiplicador de Capital", _fmt(equity_multiplier, "num")],
        ["ROE (DuPont)", _fmt(dupont_roe, "pct")],
    ]

    return {
        "title": "DuPont — Decomposição do ROE",
        "description": "ROE = Margem Líquida × Giro do Ativo × Multiplicador de Capital.",
        "type": "table",
        "columns": ["Componente", "Valor"],
        "rows": rows,
        "note": "Mostra como o ROE é composto: eficiência operacional (margem), eficiência de ativos (giro) e alavancagem (multiplicador).",
    }


def build_altman_z_section(
    ratios_payload: dict,
    company: str | None = None,
    today: str | None = None,
) -> dict | None:
    """Build an Altman Z-Score risk section.

    Shows the Z-score + zone classification + 5 X-components as a table.
    Z > 2.99 = safe, 1.81-2.99 = grey, < 1.81 = distress.

    [v2.0] New section for the financials dashboard. Uses ratios_payload
    from compute_all_ratios (point-in-time, no history_fn call).
    [v2.4] Added company+today params to fetch the 5 X-components (X1-X5)
    from altman_z_history. When not provided, falls back to the 2-row table
    (Z-Score + Zona only) for backward compat.
    """
    altman_z = ratios_payload.get("altman_z")
    if altman_z is None:
        return None

    # Zone classification
    if altman_z > 2.99:
        zone = "Seguro (Z > 2.99)"
        zone_color = "#22c55e"
    elif altman_z > 1.81:
        zone = "Cinzento (1.81 - 2.99)"
        zone_color = "#f59e0b"
    else:
        zone = "Risco (< 1.81)"
        zone_color = "#ef4444"

    def _label(text: str, tooltip: str) -> dict:
        return {"text": text, "tooltip": tooltip}

    rows = [
        [_label("Altman Z-Score",
                "Z = 1.2×X1 + 1.4×X2 + 3.3×X3 + 0.6×X4 + 1.0×X5"),
         f"{altman_z:.2f}"],
        [_label("Zona",
                "Z > 2.99 seguro, 1.81-2.99 cinzento, < 1.81 risco"),
         zone],
    ]

    # [v2.4] Fetch the 5 X-components from altman_z_history when company+today
    # are provided. This adds the decomposition rows the docstring promised
    # but the v2.0 builder never included.
    x_components = None
    if company and today:
        try:
            from skills.cvm.calculations.metrics.altman_z import altman_z_history
            from datetime import date as _date, timedelta
            date_from = (_date.fromisoformat(today) - timedelta(days=400)).isoformat()
            hist = altman_z_history(company, date_from, today)
            if hist:
                # Take the last entry with non-None z (most recent valid).
                for entry in reversed(hist):
                    if entry.get("altman_z") is not None:
                        x_components = entry
                        break
        except Exception:
            x_components = None

    if x_components:
        rows.append([_label("X1 — Capital de Giro/Ativo",
                            "(Ativo Circ - Passivo Circ) / Ativo Total"),
                     f"{x_components['x1']:.4f}" if x_components.get('x1') is not None else "—"])
        rows.append([_label("X2 — PL/Ativo",
                            "PL / Ativo Total (proxy para Lucros Retidos)"),
                     f"{x_components['x2']:.4f}" if x_components.get('x2') is not None else "—"])
        rows.append([_label("X3 — EBIT/Ativo",
                            "EBIT TTM / Ativo Total"),
                     f"{x_components['x3']:.4f}" if x_components.get('x3') is not None else "—"])
        rows.append([_label("X4 — MktCap/Passivo",
                            "(Preço × Ações) / (Ativo - PL)"),
                     f"{x_components['x4']:.4f}" if x_components.get('x4') is not None else "—"])
        rows.append([_label("X5 — Receita/Ativo",
                            "Receita TTM / Ativo Total"),
                     f"{x_components['x5']:.4f}" if x_components.get('x5') is not None else "—"])

    return {
        "title": "Altman Z-Score — Risco de Falência",
        "description": "Modelo de 1968 para manufatura. Z = 1.2×X1 + 1.4×X2 + 3.3×X3 + 0.6×X4 + 1.0×X5.",
        "type": "table",
        "columns": ["Métrica", "Valor"],
        "rows": rows,
        "negative_red": True,
        "positive_green": True,
        "note": "X2 usa PL como proxy para lucros retidos (engine BPP 2.03.03+2.03.04 não existe ainda). Interpretar com cautela para empresas não-manufatureiras (bancos, serviços).",
    }


def build_wacc_section(
    ratios_payload: dict,
    company: str | None = None,
    today: str | None = None,
) -> dict | None:
    """Build a WACC (Cost of Capital) section.

    Shows WACC + ROE + ROIC so users can see if the company is creating
    value (ROE/ROIC > WACC = creating value).

    [v2.0] New section for the financials dashboard.
    [v2.4] Added company+today params to fetch the WACC components (COE,
    Kd, E/(D+E), D/(D+E), tax rate) from wacc_history. When not provided,
    falls back to the 4-row table (WACC + ROE + ROIC + Avaliação) for
    backward compat.
    """
    wacc = ratios_payload.get("wacc")
    if wacc is None:
        return None

    roe = ratios_payload.get("roe")
    roic = ratios_payload.get("roic")

    def _label(text: str, tooltip: str) -> dict:
        return {"text": text, "tooltip": tooltip}

    rows = [
        [_label("WACC", "WACC = COE × E/(D+E) + Kd×(1-tax) × D/(D+E)"),
         _fmt(wacc, "pct")],
    ]

    # [v2.4] Fetch WACC components (COE, Kd, weights, tax) from wacc_history
    # when company+today are provided. This implements F15 (WACC drivers
    # decomposition) from the ROADMAP.
    wacc_components = None
    if company and today:
        try:
            from skills.cvm.calculations.metrics.wacc import wacc_history
            from skills.cvm.calculations.metrics.effective_tax_rate import effective_tax_rate_at
            from datetime import date as _date, timedelta
            date_from = (_date.fromisoformat(today) - timedelta(days=400)).isoformat()
            hist = wacc_history(company, date_from, today)
            if hist:
                # Take the last entry with non-None wacc.
                for entry in reversed(hist):
                    if entry.get("wacc") is not None:
                        wacc_components = entry
                        break
            # Tax rate is not in wacc_history output — call directly.
            if wacc_components:
                wacc_components["tax_rate"] = effective_tax_rate_at(company, today)
        except Exception:
            wacc_components = None

    if wacc_components:
        coe = wacc_components.get("coe")
        kd = wacc_components.get("kd")
        weights = wacc_components.get("weights") or {}
        e_weight = weights.get("e_weight")
        d_weight = weights.get("d_weight")
        tax_rate = wacc_components.get("tax_rate")
        rows.append([_label("COE", "Cost of Equity (CAPM: Rf + β × ERP)"),
                     _fmt(coe, "pct") if coe is not None else "—"])
        rows.append([_label("Kd (after-tax)", "Cost of Debt × (1 - tax)"),
                     _fmt(kd, "pct") if kd is not None else "—"])
        rows.append([_label("E/(D+E)", "Peso do Capital Próprio = Market Cap / (D+E)"),
                     _fmt(e_weight, "pct") if e_weight is not None else "—"])
        rows.append([_label("D/(D+E)", "Peso do Capital de Terceiros = Debt / (D+E)"),
                     _fmt(d_weight, "pct") if d_weight is not None else "—"])
        rows.append([_label("Taxa de Imposto", "Taxa efetiva (EBT-based), default 25%"),
                     _fmt(tax_rate, "pct") if tax_rate is not None else "—"])

    rows.append([_label("ROE",  "ROE = Lucro Líquido / Patrimônio Líquido"),
                 _fmt(roe,  "pct")])
    rows.append([_label("ROIC", "ROIC = NOPAT / Capital Investido"),
                 _fmt(roic, "pct")])

    # Value creation assessment
    # [v2.1.3 · mistral F4] ROIC drives the verdict when ROE is absent
    # (exactly where ROE is meaningless — negative-PL companies whose
    # ROE red flag already fired — the section's own description
    # promises "Se ROE/ROIC > WACC").
    if roe is not None and wacc is not None:
        spread = roe - wacc
        if spread > 0:
            assessment = f"Criando valor (ROE - WACC = +{spread*100:.1f}%)"
        else:
            assessment = f"Destruindo valor (ROE - WACC = {spread*100:.1f}%)"
        rows.append([
            _label("Avaliação", "Se ROE > WACC, a empresa cria valor"),
            assessment,
        ])
    elif roic is not None and wacc is not None:
        spread = roic - wacc
        if spread > 0:
            assessment = f"Criando valor (ROIC - WACC = +{spread*100:.1f}%)"
        else:
            assessment = f"Destruindo valor (ROIC - WACC = {spread*100:.1f}%)"
        rows.append([
            _label("Avaliação", "ROE indisponível — leitura pelo ROIC: "
                                "se ROIC > WACC, a empresa cria valor"),
            assessment,
        ])

    return {
        "title": "WACC — Custo de Capital vs Retorno",
        "description": "WACC = COE × E/(D+E) + Kd×(1-tax) × D/(D+E). Se ROE/ROIC > WACC, a empresa cria valor.",
        "type": "table",
        "columns": ["Métrica", "Valor"],
        "rows": rows,
        "negative_red": True,
        "positive_green": True,
    }
