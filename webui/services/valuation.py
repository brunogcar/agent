"""webui/services/valuation.py — valuation data service.

[WebUI v1.4] Valuation tab data. Direct imports from skills/cvm — NOT
through the MCP dispatcher. Mirrors webui/services/financials.py.

Architecture: the static dashboard's report builders
(skills/cvm/valuation/report/*) return ready-made "section" dicts
(type: table / two_column / ratio_grid / chart / heatmap). This service
serializes them straight to JSON — the client renders them with ONE
generic section renderer (renderValSection in app.js). Improving a
subtab later = adding sections server-side, zero client rework.

Subtabs (one lazy endpoint each — client fetches on first click):
  - overview()     → KPI cards + heatmap + radar + Mercado/Resultado/
                     Balanço/Per-share two-column blocks
  - multiples()    → grouped multiple tables (Preço/EBIT/EBITDA/EV/menos
                     comuns) + comparativo charts + 5Y history chart
                     (P/L, P/VP, EV/EBITDA — monthly downsampled)
  - intrinsic()    → DCF + TIR summary table + sensitivity table +
                     intrinsic-value-vs-terminal-g curve chart
  - fundamentals() → Rentabilidade (Retornos + Margens + 5Y trends) /
                     Liquidez e Alavancagem / Eficiência e Crescimento
  - all_metrics()  → every ratio grouped by category, PT-BR labels

Ratios come from the valuation ratios MODE (not raw compute_all_ratios):
the mode restores the true per-share values that compute_all_ratios
overwrites (lpa→P/E, vpa→P/VPA, dpa→DY, rps→P/S) and adds the manual
market ratios (P/L, P/VPA, EV, PSR, market_cap, dividend_yield,
divida_liquida_ebitda).
"""
from __future__ import annotations

from datetime import date
from typing import Any


# ── [v2.0.14] the red-flags subtab's formatters (module-level — the
# _build_red_flags walk reads them without a self) ──────────────────────────
def _rf_brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "@@").replace(".", ",") \
                          .replace("@@", ".")


def _rf_x(v: float) -> str:
    return f"{v:,.2f}\u00d7".replace(",", "@@").replace(".", ",") \
                          .replace("@@", ".")


def _rf_pct(v: float) -> str:
    return f"{v * 100:,.2f}%".replace(",", "@@").replace(".", ",") \
                             .replace("@@", ".")


class ValuationService:
    """Valuation data service — wraps valuation modes + report builders."""

    # ── shared: ratios dict from the valuation ratios mode ──────────────────

    # [v2.2.1.16] the mode's price-less error rides the skills layer in
    # English ("Price unavailable for PETR4 (b3 trades + cotahist
    # failed)" — the skills contracts pin the prefix); the WEBUI's house
    # rule is PT-BR user-facing strings, so both ratios surfaces
    # (ValuationService._ratios + CompanyService.ratios) translate the
    # prefix HERE — never at the mode (the skills tests pin the English).
    @staticmethod
    def _pt_price_error(err: str | None) -> str | None:
        """Translate the mode's English price-chain error prefix to the
        PT-BR house form ("Preço indisponível — <rest>")."""
        if not (isinstance(err, str) and err.startswith("Price unavailable")):
            return err
        rest = err[len("Price unavailable"):].lstrip(":").strip()
        # "for PETR4 (…)" -> "PETR4 (…)" — the PT-BR form carries the
        # ticker straight after the dash.
        if rest.lower().startswith("for "):
            rest = rest[4:]
        return f"Preço indisponível — {rest}" if rest else "Preço indisponível"

    def _ratios(self, ticker: str) -> dict[str, Any]:
        """Full ratios dict via the valuation ratios mode (NO cache scope —
        callers wrap the whole method in engine_cache_scope so the engine
        cache also covers the section builders that follow)."""
        try:
            from skills.cvm.valuation.modes.ratios import ratios as _ratios_mode
            out = _ratios_mode(ticker)
        except Exception as e:
            return {"_error": str(e)}
        if not isinstance(out, dict) or out.get("status") != "ok":
            err = out.get("error") if isinstance(out, dict) else None
            return {"_error": err or "sem dados de valuation"}
        r = out.get("ratios")
        if not isinstance(r, dict) or "status" in r:
            # Error/partial path inside ratios (e.g. price unavailable).
            note = (r.get("note") or r.get("error")) if isinstance(r, dict) else None
            err = note or "preço ou fundamentos indisponíveis"
            # [v1.4 fix1] PT-BR for the price-chain error prefix (the
            # [v2.2.1.16] prefix match widened: the mode's snapshot-based
            # shape is "Price unavailable for <tk> (…)", no colon).
            err = self._pt_price_error(err)
            return {"_error": err}
        return r

    # ── [v1.28.9] payload cache (the financials v1.26.1 pattern) ──────────
    # ValuationService had NO payload cache — unlike FinancialsService
    # (_NS_OVERVIEW) or the comparison/screener webui_payloads caches —
    # so every visit re-ran the full 37-metric ratios walk (softened
    # only by the per-engine DB cache, which the ITR/DFP-fingerprint
    # mixup kept invalidating — see data_sources/_cache.py [v1.28.9]).
    # Now every subtab payload is stored whole under the composite
    # DFP+ITR × COTAHIST fingerprint: repeat visits are a single row
    # read, and new demonstrações or cotações rebuild automatically.

    @staticmethod
    def _fingerprint(tk: str) -> str | None:
        """Composite DFP+ITR × COTAHIST fingerprint (None → skip cache)."""
        try:
            from data_sources import _cache as _dc
            return _dc.webui_fingerprint(tk)
        except Exception:
            return None

    @staticmethod
    def _cache_note(cached_at: str | None) -> str | None:
        """PT-BR provenance line for a cache hit (None when not a hit)."""
        if not cached_at:
            return None
        ts = str(cached_at)
        try:
            from datetime import datetime as _dt
            ts = _dt.fromisoformat(ts).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
        return (f"Pré-calculado em {ts} — os indicadores só mudam com "
                "novas demonstrações (DFP/ITR) ou cotações; recalculam "
                "automaticamente após a sincronização.")

    def _cached_payload(self, namespace: str, ticker: str, build) -> dict[str, Any]:
        """webui_payloads read-through for one subtab payload.

        Hit → the stored JSON + the ⚡ cache_note; miss → build() and
        store (only when the build carries no _error — errors are never
        cached, so a transient failure always retries).
        """
        tk = (ticker or "").upper()
        fp = self._fingerprint(tk)
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(namespace, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(cached.pop("_cached_at", None))
                if note:
                    cached["cache_note"] = note
                return cached
        result = build()
        if fp and isinstance(result, dict) and "_error" not in result:
            try:
                from data_sources import _cache as _dc
                _dc.set_webui_payload(namespace, tk, fp, result)
            except Exception:
                pass
        return result

    # ── subtab 1: Visão Geral ───────────────────────────────────────────────

    # KPI label → tooltip (labels come from build_overview_kpis).
    _KPI_TOOLTIPS = {
        "P/L": "lpa", "P/VPA": "vpa", "EV/EBITDA": "ev_ebitda",
        "Dividend Yield": "dpa", "ROE": "roe",
    }

    def overview(self, ticker: str) -> dict[str, Any]:
        """KPI cards + heatmap + radar + two-column blocks.

        [v1.28.9] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload.
        """
        # [WebUI 2.0.1] Namespace bumped (valuation_overview → _v2): the
        # payload's shape changed (the Dividend Yield row's yield-ladder
        # chip + the heatmap's ROA row and metric-name formula tooltips),
        # and every pre-2.0.1 cached row is stale by shape — a hit would
        # serve the old chip-less/ROA-less payload (the DPA-chip-missing
        # report was exactly this class of staleness).
        # [WebUI 2.0.3] Namespace bumped again (_v2 → _v3): the KPI cards'
        # P/L · P/VPA · EV/EBITDA + the Mercado rows' P/L · P/VPA ·
        # EV/EBITDA · PSR + the Per-share LPA · VPA rows gained the
        # multiples-family chips — pre-2.0.3 cached payloads are chip-less
        # for those rows.
        # [WebUI 2.0.4] Bumped again (_v3 → _v4): the Dividend Yield KPI
        # card + the Per-share RPA row gained their chips (the yield
        # ladder + the new RPA ladder).
        # [v2.0.9] Bumped again (_v4 → _v5): value_num + spec on the
        # KPI cards (the .xlsx export's Visão Geral sheet writes NATIVE
        # numeric cells now, the review round's finding — the workbook
        # opened all-text).
        return self._cached_payload("valuation_overview_v5", ticker,
                                    lambda: self._build_overview(ticker))

    def _build_overview(self, ticker: str) -> dict[str, Any]:
        """KPI cards + heatmap + radar + two-column blocks (the build)."""
        tk = ticker.upper()
        try:
            from skills._base import engine_cache_scope
            from skills.cvm._shared_report.tooltips import get_tooltip as _gt
            from skills.cvm.valuation.report.overview import (
                build_overview_kpis,
                build_overview_sections,
                build_valuation_radar,
                build_valuation_heatmap,
            )
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
                kpis = build_overview_kpis(r)
                blocks = build_overview_sections(r) or []
                radar = build_valuation_radar(r)
                heatmap = build_valuation_heatmap(r)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        # [v2.0.9] The .xlsx export pair on the overview KPI cards —
        # the same value_num + spec the all-metrics rows ride (the
        # Visão Geral sheet of the workbook goes numeric).
        _OVERVIEW_NUM = {"P/L": ("p_l", "num"), "P/VPA": ("p_vpa", "num"),
                         "EV/EBITDA": ("ev_ebitda", "num"),
                         "Dividend Yield": ("dividend_yield", "pct"),
                         "Market Cap": ("market_cap", "brl"),
                         "ROE": ("roe", "pct")}
        for k in kpis:
            pair = _OVERVIEW_NUM.get(k.get("label", ""))
            if not pair:
                continue
            raw = r.get(pair[0])
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                k["value_num"] = raw
                k["spec"] = pair[1]

        # [WebUI v1.4 fix1] Tooltips on KPI cards (hover → formula).
        for k in kpis:
            if k.get("tooltip"):
                continue
            tip_key = self._KPI_TOOLTIPS.get(k.get("label", ""))
            if tip_key:
                k["tooltip"] = _gt(tip_key)
            elif k.get("label") == "Market Cap":
                k["tooltip"] = "Market Cap = Preço × Total de Ações. Valor de mercado da empresa."

        sections = [s for s in (heatmap, radar) if s] + blocks
        if not sections:
            return {"ticker": tk, "_error": "sem dados de valuation"}
        return {"ticker": tk, "status": "ok", "kpis": kpis, "sections": sections}

    # ── subtab 2: Múltiplos ─────────────────────────────────────────────────

    # [WebUI v1.4 fix2] Section title prefix → subtab group (mirrors the
    # static dashboard's multiples split). Unmatched sections land in a
    # trailing "Outros" group so future builder sections still render.
    # [v1.7.2] New prefixes: the per-group history chart titles
    # ("P/L, LPA, …", "Preço/Balanço", "Ativo/Preço …") and the per-share
    # sections, so leftover bucketing still routes them correctly.
    _MULTIPLES_GROUPS = ["Preço", "EBIT/EBITDA", "EV", "Menos Comuns"]

    @classmethod
    def _multiples_group_of(cls, title: str) -> str:
        t = (title or "").lower()
        if (t.startswith("múltiplos de preço") or t.startswith("histórico")
                or t.startswith("p/l, lpa") or t.startswith("valores por ação")
                or t.startswith("per-share")):
            return "Preço"
        if t.startswith("múltiplos ebit"):  # covers EBIT and EBITDA
            return "EBIT/EBITDA"
        if t.startswith("múltiplos ev"):
            return "EV"
        if (t.startswith("múltiplos menos comuns") or t.startswith("preço/balanço")
                or t.startswith("ativo/preço")):
            return "Menos Comuns"
        return "Outros"

    def multiples(self, ticker: str) -> dict[str, Any]:
        """Grouped multiple tables + comparativo charts + 5Y history charts.

        [v1.28.9] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload. The build details live on
        _build_multiples.
        [WebUI 2.0.3] Namespace bumped (valuation_multiples → _v2): the
        Preço/EBIT/EBITDA/EV tables' Valor cells + the Per-share LPA/
        VPA/DPA rows gained the multiples-family chips.
        [WebUI 2.0.4] Bumped again (_v2 → _v3): P/FCO + P/FCF gained
        their designed hills, the Per-share table's columns read
        straight (the rbpa/cgpa/dbpa/apa/ppa swap fix — Valor (R$) now
        the TRUE per-share, Preço/Valor the P/ multiple with its chip)
        + the DPA row's Preço/Valor became the Dividend Yield.
        [WebUI v2.0.5] Bumped again (_v3 → _v4): the EV table's EV/Sales
        + EV/FCF rows gained their designed hills + the Per-share
        table's Valor (R$) cells gained the per-share ladders (CGPA the
        p_capital_giro.png hill, the user's reference for the row).
        """
        return self._cached_payload("valuation_multiples_v4", ticker,
                                    lambda: self._build_multiples(ticker))

    def _build_multiples(self, ticker: str) -> dict[str, Any]:
        """The multiples build (see multiples() for the payload layout).

        [WebUI v1.4 fix2] Payload grouped for the client's nested subtabs
        — Preço (table + comparativo chart + 5Y history), EBIT/EBITDA
        (EBIT + EBITDA tables), EV (table + chart), Menos Comuns —
        matching the static dashboard's organization.
        [WebUI v1.7.2] Static-dashboard parity for the missing pieces:
        the per-group 5Y HISTORY charts (Preço: "P/L, LPA, P/VP, VPA" +
        "Múltiplos de Preço" dual-axis; EBIT/EBITDA: "Múltiplos EBIT" +
        "Múltiplos EBITDA"; Menos Comuns: "Preço/Balanço" +
        "Ativo/Preço e Alavancagem") AND the Per-share Values (R$) table
        + Valores por Ação — Comparativo chart (build_per_share_sections
        — was missing from the WebUI payload entirely). Layout pairing is
        explicit (see _assemble_multiples_groups); the old monthly-
        downsampled "Histórico 5 Anos" chart is GONE (superseded — every
        metric it showed now has a richer per-group history chart, and
        the reference dashboard has no such chart).
        """
        tk = ticker.upper()
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.valuation.report.multiples import (
                build_multiples_sections, build_per_share_sections)
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
                sections = build_multiples_sections(r) or []
                per_share = build_per_share_sections(r) or []
                hists = self._multiples_history_charts(tk)
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        groups = self._assemble_multiples_groups(sections, per_share, hists)
        if not groups:
            return {"ticker": tk, "_error": "sem dados de múltiplos"}
        return {"ticker": tk, "status": "ok", "groups": groups}

    # The 6 per-group history builders (skills/cvm/valuation/report/
    # history_charts.py). Each returns None when the company lacks history
    # for that metric family — dropped per chart, the rest still renders.
    _HISTORY_CHART_BUILDERS = (
        ("pl_lpa", "build_pl_lpa_pvp_vpa_history_chart"),
        ("price_multiples", "build_price_multiples_history_chart"),
        ("ebit", "build_ebit_multiples_history_chart"),
        ("ebitda", "build_ebitda_multiples_history_chart"),
        ("price_balance", "build_price_to_balance_history_chart"),
        ("asset_price", "build_asset_to_price_history_chart"),
    )

    def _multiples_history_charts(self, tk: str) -> dict[str, dict]:
        """5Y history chart sections per group (static dashboard parity).

        The builders also emit `price_full_labels` / `price_full_datasets`
        / `price_full_data` — full-array duplicates the static dashboard's
        filterPriceChart needs because it MUTATES chart_data. The WebUI
        client filters from chart_data itself (valChartRange keeps its own
        full copy at mount), so those keys are STRIPPED here — roughly
        halving the JSON payload for these charts.
        `price_range_selector` stays as the flag that renders the
        Tudo/10A/…/1M bar client-side.
        """
        out: dict[str, dict] = {}
        try:
            from skills.cvm.valuation.report import history_charts
        except ImportError:
            return out
        for key, fn_name in self._HISTORY_CHART_BUILDERS:
            fn = getattr(history_charts, fn_name, None)
            if fn is None:
                continue
            try:
                sec = fn(tk)
            except Exception:
                sec = None
            if not sec:
                continue
            for k in ("price_full_labels", "price_full_datasets", "price_full_data"):
                sec.pop(k, None)
            out[key] = sec
        return out

    @classmethod
    def _assemble_multiples_groups(
        cls,
        sections: list[dict],
        per_share: list[dict],
        hists: dict[str, dict],
    ) -> list[dict]:
        """Explicit per-group section order — the reference layout.

        Preço:        [P/L,LPA,P/VP,VPA chart | Múltiplos de Preço chart]
                      [Múltiplos de Preço table | Per-share Values table]
                      [Preço Comparativo chart | Valores por Ação chart]
        EBIT/EBITDA:  [Múltiplos EBIT chart | Múltiplos EBITDA chart]
                      [Múltiplos EBIT table | Múltiplos EBITDA table]
        EV:           [EV table] [EV Comparativo chart]
        Menos Comuns: [Preço/Balanço chart | Ativo/Preço chart] [table]

        Charts pair automatically client-side (consecutive chart sections
        flow into the 2-col fin-charts-grid); TABLE pairs carry
        `pair_with_next` on the first table so the client's val-pair-grid
        renders them side by side. Missing builders (None) degrade
        gracefully — pairs simply render unpaired. Any section the
        explicit takes didn't claim keeps the old prefix bucketing (the
        EV table + comparativo land there).
        """
        def take(secs: list[dict], title: str) -> dict | None:
            for i, s in enumerate(secs):
                if (s.get("title") or "") == title:
                    return secs.pop(i)
            return None

        preco: list[dict] = []
        for key in ("pl_lpa", "price_multiples"):
            if hists.get(key):
                preco.append(hists[key])
        tbl = take(sections, "Múltiplos de Preço")
        ps_tbl = take(per_share, "Per-share Values (R$)")
        if tbl and ps_tbl:
            tbl["pair_with_next"] = True
        if tbl:
            preco.append(tbl)
        if ps_tbl:
            preco.append(ps_tbl)
        comp = take(sections, "Múltiplos de Preço — Comparativo")
        vpa_comp = take(per_share, "Valores por Ação — Comparativo")
        if comp:
            preco.append(comp)
        if vpa_comp:
            preco.append(vpa_comp)

        ebit_group: list[dict] = []
        for key in ("ebit", "ebitda"):
            if hists.get(key):
                ebit_group.append(hists[key])
        ebit_tbl = take(sections, "Múltiplos EBIT")
        ebitda_tbl = take(sections, "Múltiplos EBITDA")
        if ebit_tbl and ebitda_tbl:
            ebit_tbl["pair_with_next"] = True
        if ebit_tbl:
            ebit_group.append(ebit_tbl)
        if ebitda_tbl:
            ebit_group.append(ebitda_tbl)

        menos: list[dict] = []
        for key in ("price_balance", "asset_price"):
            if hists.get(key):
                menos.append(hists[key])
        mc_tbl = take(sections, "Múltiplos Menos Comuns")
        if mc_tbl:
            menos.append(mc_tbl)

        # Leftovers → prefix bucketing (EV table + EV comparativo today;
        # future builder sections stay visible instead of vanishing).
        buckets: dict[str, list[dict]] = {g: [] for g in cls._MULTIPLES_GROUPS}
        buckets["Outros"] = []
        for s in sections + per_share:
            buckets.setdefault(cls._multiples_group_of(s.get("title", "")), []).append(s)
        preco.extend(buckets.pop("Preço"))
        ebit_group.extend(buckets.pop("EBIT/EBITDA"))
        ev_group = buckets.pop("EV", [])
        menos.extend(buckets.pop("Menos Comuns"))
        outros = buckets.pop("Outros", [])

        groups: list[dict] = []
        for name, secs in (("Preço", preco), ("EBIT/EBITDA", ebit_group),
                           ("EV", ev_group), ("Menos Comuns", menos),
                           ("Outros", outros)):
            if secs:
                groups.append({"name": name, "sections": secs})
        return groups

    # ── subtab 3: Valor Intrínseco ──────────────────────────────────────────

    def intrinsic(self, ticker: str) -> dict[str, Any]:
        """DCF + TIR summary + sensitivity table + curve chart.

        [v1.28.9] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload.
        [WebUI 2.0.3] Namespace bumped (valuation_intrinsic → _v2): the
        summary table's P/L · EV/EBITDA rows gained their chips.
        """
        return self._cached_payload("valuation_intrinsic_v2", ticker,
                                    lambda: self._build_intrinsic(ticker))

    def _build_intrinsic(self, ticker: str) -> dict[str, Any]:
        """The DCF + TIR build (see intrinsic() for the payload layout)."""
        tk = ticker.upper()
        today = date.today().isoformat()
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.valuation.report.intrinsic import (
                build_dcf_sensitivity_section,
            )
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
                sections: list[dict] = []
                summary = self._intrinsic_summary(r)
                if summary:
                    sections.append(summary)
                sections.extend(build_dcf_sensitivity_section(tk, today) or [])
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        if not sections:
            return {"ticker": tk,
                    "_error": "DCF indisponível (sem FCF/WACC/ações)"}
        return {"ticker": tk, "status": "ok", "sections": sections}

    def _intrinsic_summary(self, r: dict[str, Any]) -> dict | None:
        """DCF + TIR summary table from the registry's intrinsic metrics."""
        from skills.cvm._shared_report.tooltips import get_tooltip as _gt
        from skills.cvm.valuation.report._helpers import _fmt, _safe_get

        # (label, ratio key, fmt spec, tooltip key or literal text)
        rows_spec = [
            ("DCF Valor Intrínseco", "dcf_intrinsic_value", "brl_full", ("k", "dcf_intrinsic_value")),
            ("Preço Atual", "price", "brl_full", ("t", "Preço da ação — último fechamento disponível.")),
            ("Margem de Segurança", "dcf_margin_of_safety", "pct", ("k", "dcf_margin_of_safety")),
            ("WACC", "wacc", "pct", ("k", "wacc")),
            ("TIR (ao preço atual)", "irr", "pct", ("k", "irr")),
            ("Graham Number", "graham_number", "brl_full", ("k", "graham_number")),
            ("Earnings Yield", "earnings_yield", "pct", ("t", "Earnings Yield = LPA / Preço = 1/(P/L). Retorno anual teórico ao preço atual.")),
            ("P/L", "p_l", "num", ("k", "lpa")),
            ("EV/EBITDA", "ev_ebitda", "num", ("k", "ev_ebitda")),
        ]
        rows: list[list] = []
        any_val = False
        for label, key, spec, (tip_kind, tip_src) in rows_spec:
            v = _safe_get(r, key)
            if v is not None:
                any_val = True
            tip = _gt(tip_src) if tip_kind == "k" else tip_src
            # [WebUI 2.0.3] The P/L · EV/EBITDA rows wear their ladders
            # (the same chips every multiples view wears).
            cell: Any = _fmt(v, spec)
            if v is not None:
                chip = self._multiples_chip_for(key, v)
                if chip:
                    cell = {"text": _fmt(v, spec), "chip": chip}
            rows.append([{"text": label, "tooltip": tip}, cell])
        if not any_val:
            return None
        return {
            "title": "Valor Intrínseco — DCF + TIR",
            "description": (
                "DCF: fluxo de caixa descontado a 5 anos + valor terminal "
                "(crescimento = IPCA). TIR: taxa de retorno anualizada ao "
                "preço atual."
            ),
            "type": "table",
            "columns": ["Métrica", "Valor"],
            "rows": rows,
        }

    # ── subtab 4: Fundamentos ───────────────────────────────────────────────

    def fundamentals(self, ticker: str) -> dict[str, Any]:
        """Rentabilidade / Liquidez e Alavancagem / Eficiência e Crescimento.

        [v1.28.9] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload. The build details live on
        _build_fundamentals.
        [WebUI 2.0.3] Namespace bumped (valuation_fundamentals → _v2):
        the Crescimento 3M/1Y/5Y tables' values gained the margins-ladder
        chips (the user's "also can be applied to crescimento" round).
        [WebUI 2.0.4] Bumped again (_v2 → _v3): the Liquidez/Alavancagem/
        Eficiência labels went Portuguese + the Liquidez items gained
        the uploaded 4-band ladder (Quick Ratio included).
        [WebUI v2.0.5] Bumped again (_v3 → _v4): the Alavancagem grid's
        every row + the Alavancagem Detalhada + the Índices de
        Eficiência table gained their family ladders (the user's round)
        + the Detalhada's Interpretação column now reads the chip's own
        verdict (the old bands contradicted the ladders).
        """
        return self._cached_payload("valuation_fundamentals_v4", ticker,
                                    lambda: self._build_fundamentals(ticker))

    def _build_fundamentals(self, ticker: str) -> dict[str, Any]:
        """The fundamentos build (see fundamentals() for the layout).

        [WebUI v1.4 fix2] Groups render as the client's nested subtabs —
        one pill per group, one sub-pill per subsection:
          - Rentabilidade: Retornos | Margens (each grid+chart + 5Y trend)
          - Liquidez e Alavancagem: Liquidez | Endividamento
          - Eficiência e Crescimento: Eficiência | Crescimento (with the
            3M/1A/5A growth evolution charts)
        """
        tk = ticker.upper()
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.valuation.report.profitability import (
                build_profitability_section,
                build_margin_trend_chart,
            )
            from skills.cvm.valuation.report.history_charts import (
                build_roe_trend_chart,
                build_growth_evolution_charts,
            )
            from skills.cvm.valuation.report.liquidity import (
                build_liquidity_leverage_sections,
            )
            from skills.cvm.valuation.report.efficiency import (
                build_efficiency_growth_sections,
            )
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
                prof = build_profitability_section(r) or []
                roe_trend = build_roe_trend_chart(tk)
                margin_trend = build_margin_trend_chart(tk)
                liq_lev = build_liquidity_leverage_sections(r) or []
                # [WebUI v1.5] Annual periods for the growth FALLBACK — the
                # old build_efficiency_growth_sections(r, None) disabled it,
                # so growth rows whose ratios keys were None stayed "—"
                # instead of being computed from the financial statements
                # (the static dashboard always passes the periods).
                annual_periods: list[dict] = []
                try:
                    from skills.cvm.financials.modes.annual import annual as _annual
                    _ap = _annual(company=tk, periods=5)
                    if isinstance(_ap, dict) and _ap.get("status") == "ok":
                        annual_periods = _ap.get("periods") or []
                except Exception:
                    annual_periods = []
                eff_grow = build_efficiency_growth_sections(r, annual_periods) or []
                grow_charts = build_growth_evolution_charts(tk) or []
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        # Profitability builder order: [retornos grid, retornos chart,
        # margens grid, margens chart].
        ret_secs = list(prof[:2])
        if roe_trend:
            ret_secs.append(roe_trend)
        mar_secs = list(prof[2:])
        if margin_trend:
            mar_secs.append(margin_trend)

        def _split_at(sections: list[dict], keyword: str) -> tuple[list[dict], list[dict]]:
            head: list[dict] = []
            tail: list[dict] = []
            split = False
            for s in sections:
                if not split and keyword in (s.get("title") or "").lower():
                    split = True
                (tail if split else head).append(s)
            return head, tail

        liq_secs, lev_secs = _split_at(liq_lev, "alavancagem")
        eff_secs, grow_secs = _split_at(eff_grow, "crescimento")
        grow_secs.extend(grow_charts)

        groups: list[dict] = []
        if ret_secs or mar_secs:
            groups.append({"name": "Rentabilidade", "subsections": [
                {"name": "Retornos", "sections": ret_secs},
                {"name": "Margens", "sections": mar_secs},
            ]})
        if liq_secs or lev_secs:
            groups.append({"name": "Liquidez e Alavancagem", "subsections": [
                {"name": "Liquidez", "sections": liq_secs},
                {"name": "Endividamento", "sections": lev_secs},
            ]})
        if eff_secs or grow_secs:
            groups.append({"name": "Eficiência e Crescimento", "subsections": [
                {"name": "Eficiência", "sections": eff_secs},
                {"name": "Crescimento", "sections": grow_secs},
            ]})

        if not groups:
            return {"ticker": tk, "_error": "sem dados de fundamentos"}
        return {"ticker": tk, "status": "ok", "groups": groups}

    # ── subtab 5: Todas as métricas ─────────────────────────────────────────

    # PT-BR display labels for every ratio key (registry + manual).
    # [WebUI 2.0.3] The registry's per-share-shaped keys that the ratios
    # mode actually fills with the RATIO value (apa = P/Ativo, ppa =
    # P/Passivo, dbpa = P/Dívida Bruta, rbpa = P/RB, cgpa = P/CG — the
    # compute_all_ratios overwrite the manual per-share restores never
    # covered) finally say what they carry: the P/ labels. They display
    # as multiples ("num"), not R$ per-share — the old "Ativo por Ação"
    # labels showed "R$ 0,87" under a per-share name.
    _LABELS: dict[str, str] = {
        # manual — mercado
        "price": "Preço Atual", "market_cap": "Market Cap",
        "ev": "Enterprise Value", "total_shares": "Total de Ações",
        "eps": "LPA (EPS)",
        # manual — resultado TTM
        "receita_liquida": "Receita Líquida", "ebit": "EBIT",
        "ebitda": "EBITDA", "lucro_liquido": "Lucro Líquido",
        "fco": "FCO", "fci": "FCI", "fcf": "FCF",
        "annual_dividends": "Dividendos Totais (BRL)",
        # manual — balanço
        "ativo_total": "Ativo Total", "caixa": "Caixa",
        "divida_bruta": "Dívida Bruta",
        "patrimonio_liquido": "Patrimônio Líquido",
        # manual — valuation extras
        "p_l": "P/L", "p_vpa": "P/VPA", "psr": "PSR",
        "dividend_yield": "Dividend Yield",
        "divida_liquida_ebitda": "Dívida Líq. / EBITDA",
        # valuation (registry)
        "dcf_intrinsic_value": "DCF Valor Intrínseco",
        "dcf_margin_of_safety": "Margem de Segurança (DCF)",
        "earnings_yield": "Earnings Yield", "ev_ebit": "EV/EBIT",
        "ev_ebitda": "EV/EBITDA", "ev_fcf": "EV/FCF",
        "ev_sales": "EV/Receita", "graham_number": "Graham Number",
        "irr": "TIR", "magic_number": "Magic Number",
        "p_ebit": "P/EBIT", "p_ebitda": "P/EBITDA", "p_ev": "P/EV",
        "p_fcf": "P/FCF", "p_fco": "P/FCO",
        "price_to_tangible_book": "P/Book Tangível", "wacc": "WACC",
        # profitability
        "dupont": "ROE (DuPont)", "ebitda_margin": "Margem EBITDA",
        "fcf_margin": "Margem FCF", "gross_margin": "Margem Bruta",
        "net_margin": "Margem Líquida", "ocf_margin": "Margem FCO",
        "operating_margin": "Margem Operacional", "roa": "ROA",
        "roe": "ROE", "roi": "ROI", "roic": "ROIC",
        # growth
        "revenue_growth_3m": "Crescimento Receita 3M",
        "revenue_growth_1y": "Crescimento Receita 1A",
        "revenue_growth_5y": "Crescimento Receita 5A",
        "gross_profit_growth_3m": "Cresc. Lucro Bruto 3M",
        "gross_profit_growth_1y": "Cresc. Lucro Bruto 1A",
        "gross_profit_growth_5y": "Cresc. Lucro Bruto 5A",
        "net_income_growth_3m": "Cresc. Lucro Líquido 3M",
        "net_income_growth_1y": "Cresc. Lucro Líquido 1A",
        "net_income_growth_5y": "Cresc. Lucro Líquido 5A",
        "revenue_cagr_3m": "Receita CAGR 3M", "revenue_cagr_1y": "Receita CAGR 1A",
        "revenue_cagr_5y": "Receita CAGR 5A",
        "gross_profit_cagr_3m": "Lucro Bruto CAGR 3M",
        "gross_profit_cagr_1y": "Lucro Bruto CAGR 1A",
        "gross_profit_cagr_5y": "Lucro Bruto CAGR 5A",
        "earnings_cagr_3m": "Lucro Líquido CAGR 3M",
        "earnings_cagr_1y": "Lucro Líquido CAGR 1A",
        "earnings_cagr_5y": "Lucro Líquido CAGR 5A",
        "retention_ratio": "Taxa de Retenção",
        "sustainable_growth": "Crescimento Sustentável",
        # liquidity
        "cash_ratio": "Liquidez Imediata", "current_ratio": "Liquidez Corrente",
        "quick_ratio": "Liquidez Seca", "working_capital": "Capital de Giro",
        # leverage
        "altman_z": "Altman Z-Score", "cash_flow_to_debt": "FCO / Dívida Total",
        # [WebUI v2.0.5] BUG FIXED: this key always carried Dívida BRUTA /
        # PL (the debt engine sums 2.01.04 + 2.02.01 — same value as
        # gross_debt_equity), but the label claimed "Dívida Líquida / PL"
        # — the grid's own "Dívida/PL" name, matching the registry's
        # ratio_label, is the honest one.
        "debt_equity": "Dívida / PL", "dl_ebit": "Dívida Líq. / EBIT",
        "financial_leverage": "Multiplicador de Alavancagem (Ativo/PL)",
        "gross_debt_equity": "Dívida Bruta / PL",
        "interest_coverage": "Cobertura de Juros",
        "net_debt_ebitda": "Dívida Líq. / EBITDA",
        # efficiency
        "asset_turnover": "Giro do Ativo",
        "capex_revenue": "CapEx / Receita",
        "fixed_asset_turnover": "Giro do Ativo Fixo",
        "inventory_turnover": "Giro de Estoques",
        "receivables_turnover": "Giro de Contas a Receber",
        # market
        "beta": "Beta", "coe": "Custo do Capital Próprio (Ke)",
        # per-share
        "apa": "P/Ativos", "cgpa": "P/Capital de Giro",
        "dbpa": "P/Dívida Bruta", "dpa": "Dividendos por Ação",
        "lpa": "Lucro por Ação", "ppa": "P/Passivos",
        "rbpa": "P/Receita Bruta", "rps": "Receita por Ação",
        "vpa": "Valor Patrimonial por Ação",
        # cash flow
        "fcl": "Fluxo de Caixa Livre", "fct": "Fluxo de Caixa Total",
        # tax
        "effective_tax_rate": "Taxa de Tributação Efetiva",
    }

    # Format spec sets (tools.report_ops.formats.apply_fmt specs).
    _PCT_KEYS = {
        "roe", "roa", "roi", "roic", "dupont", "earnings_yield",
        "dividend_yield", "effective_tax_rate", "capex_revenue",
        "retention_ratio", "sustainable_growth", "wacc", "coe", "irr",
        "dcf_margin_of_safety",
    }
    _PS_KEYS = {  # per-share / per-stock BRL
        "lpa", "vpa", "dpa", "rps",
        "eps", "price", "dcf_intrinsic_value", "graham_number",
    }
    _BRL_KEYS = {
        "market_cap", "ev", "receita_liquida", "ebit", "ebitda",
        "lucro_liquido", "fco", "fci", "fcf", "fcl", "fct",
        "annual_dividends", "ativo_total", "caixa", "divida_bruta",
        "patrimonio_liquido", "working_capital",
    }

    # Registry category → display group (ordered below).
    _REGISTRY_GROUP = {
        "valuation": "Valuation", "profitability": "Rentabilidade",
        "growth": "Crescimento", "liquidity": "Liquidez",
        "leverage": "Alavancagem", "efficiency": "Eficiência",
        "per_share": "Valores por Ação", "cash_flow": "Fluxo de Caixa",
        "market": "Risco de Mercado", "tax": "Impostos",
    }
    # Manual (non-registry) keys → display group.
    _MANUAL_GROUP = {
        "price": "Mercado", "market_cap": "Mercado", "ev": "Mercado",
        "total_shares": "Mercado", "eps": "Mercado",
        "receita_liquida": "Resultado (TTM)", "ebit": "Resultado (TTM)",
        "ebitda": "Resultado (TTM)", "lucro_liquido": "Resultado (TTM)",
        "fco": "Resultado (TTM)", "fci": "Resultado (TTM)",
        "fcf": "Resultado (TTM)", "annual_dividends": "Resultado (TTM)",
        "ativo_total": "Balanço", "caixa": "Balanço",
        "divida_bruta": "Balanço", "patrimonio_liquido": "Balanço",
        "p_l": "Valuation", "p_vpa": "Valuation", "psr": "Valuation",
        "dividend_yield": "Valuation",
        "divida_liquida_ebitda": "Alavancagem",
    }

    # [WebUI v1.4 fix1] Tooltip lookup for manual keys (shared registry
    # covers registry keys via get_tooltip(key, spec)). Aliased keys point
    # at the shared registry entry that holds the matching formula.
    _MANUAL_TOOLTIPS = {
        "price": "Preço da ação — último fechamento disponível (trades B3 → COTAHIST).",
        "market_cap": "Market Cap = Preço × Total de Ações. Valor de mercado da empresa.",
        "ev": "Enterprise Value = Market Cap + Dívida Líquida. Valor total da empresa.",
        "total_shares": "Total de ações outstanding (FRE/CVM).",
        "eps": "Lucro por Ação (EPS) reportado pela companhia.",
        "receita_liquida": "Receita total após deduções e devoluções (DRE 3.01). TTM.",
        "ebit": "EBIT = Resultado antes de juros e impostos (DRE 3.05). TTM.",
        "ebitda": "EBITDA = EBIT + Depreciação e Amortização. Geração operacional. TTM.",
        "lucro_liquido": "Lucro/Prejuízo Consolidado do Período (DRE 3.11). TTM.",
        "fco": "Fluxo de Caixa Operacional — caixa gerado pelas operações. TTM.",
        "fci": "Fluxo de Caixa de Investimentos — CapEx e aplicações. TTM.",
        "fcf": "Fluxo de Caixa Livre = FCO − CapEx. Caixa disponível aos acionistas. TTM.",
        "annual_dividends": "Dividendos + JCP pagos nos últimos 12 meses (total em BRL).",
        "ativo_total": "Ativo Total — soma de todos os ativos (BPA 1).",
        "caixa": "Caixa e Equivalentes de Caixa (BPA 1.01.01).",
        "divida_bruta": "Empréstimos e Financiamentos, Circ + Não Circ (2.01.04 + 2.02.01).",
        "patrimonio_liquido": "Patrimônio Líquido — capital próprio dos acionistas (BPP 2.03).",
        "p_l": ("alias", "lpa"),
        "p_vpa": ("alias", "vpa"),
        "psr": ("alias", "rps"),
        "dividend_yield": ("alias", "dpa"),
        "divida_liquida_ebitda": ("alias", "net_debt_ebitda"),
    }

    # [v2.2.1.16] THE DPA/DY BASIS LABEL (the roadmap's gross-vs-net JCP
    # ask): the tooltip the dpa/dividend_yield rows wear — the ONE basis
    # the unified dividends engine documents (its module docstring is the
    # single source): a data-com-anchored 12-month window, income-only,
    # split-adjusted — with JCP counted at its GROSS per-share value (the
    # net discounts the 15% IRRF on the nota; the Proventos tab's 12M
    # card and the Carteira's credit read the SAME basis).
    _BASIS_TOOLTIPS = {
        "dpa": ("DPA TTM: janela de 12 meses ancorada na data-ex (data com), "
                "só renda (exclui Restituição de Capital), ajustado por "
                "desdobramentos/grupamentos. JCP pelo valor BRUTO por ação "
                "— o líquido desconta o IRRF de 15% na nota da corretora."),
    }
    _GROUP_ORDER = [
        "Mercado", "Resultado (TTM)", "Balanço", "Valuation",
        "Rentabilidade", "Crescimento", "Liquidez", "Alavancagem",
        "Eficiência", "Valores por Ação", "Fluxo de Caixa",
        "Risco de Mercado", "Impostos",
    ]
    # Meta/source keys and PT backward-compat aliases — never displayed.
    _SKIP_KEYS = {
        "price_date", "price_source", "market_cap_source", "unit_ticker",
        "ebitda_method", "roic_tax_rate", "p_l_source", "status",
        "margem_bruta", "margem_operacional", "margem_liquida",
        "divida_pl", "giro_ativos", "liquidez_corrente",
    }

    def _spec_for(self, key: str) -> str:
        if key in self._PCT_KEYS:
            return "pct"
        # [WebUI v1.5] Growth/CAGR keys end in _3m/_1y/_5y (revenue_growth_3m,
        # revenue_cagr_5y, …) — the old endswith("_growth")/("_cagr") checks
        # NEVER matched, so "Todas as métricas" rendered 0.05 instead of
        # 5,00% and sign coloring silently didn't apply.
        import re
        if re.search(r"_(growth|cagr)_(3m|1y|5y)$", key):
            return "pct"
        if key.endswith("_margin") or key.endswith("_growth") or key.endswith("_cagr"):
            return "pct"
        if key in self._PS_KEYS:
            return "brl_full"
        if key in self._BRL_KEYS:
            return "brl"
        if key == "total_shares":
            return "int"
        return "num"

    # [v1.28.9] The ROIC/ROE/ROA scheme chip for the all-metrics rows
    # (skills/_colors/profitability.py — the same scheme the Comparação
    # grid, the Retornos grid/chart and the overview rows wear).
    _PROF_KEYS = {"roe", "roa", "roic"}
    # [v1.28.9] The DPA range chip for the all-metrics dpa row
    # (skills/_colors/dpa.py — the same DPA.png ladder the overview's
    # DPA (TTM) row and the proventos tables wear).
    _DPA_KEYS = {"dpa"}
    # [WebUI v2.0.4] The liquidity ladder chip for the all-metrics
    # Liquidez rows (skills/_colors/liquidity.py — the same uploaded
    # 4-band ladder the Fundamentos Liquidez items wear).
    _LIQ_KEYS = {"current_ratio", "quick_ratio", "cash_ratio"}
    # [WebUI 2.0.3] The margins-ladder chip for the crescimento/CAGR
    # rows (upload/Margem-bruta-liquida-ebit-ebitda.png — "also can be
    # applied to crescimento and CAGR") and the multiples-family chips
    # for the five new sheets (skills/_colors/multiples.py — the key
    # router: P/L · PSR · P/VP · P/EV · P/DB · P/Ativos · P/Passivos ·
    # VPA · P/EBIT · P/EBITDA · EV/EBIT · EV/EBITDA · DL/EBIT ·
    # DL/EBITDA · LPA).
    # The five registry keys whose ratios-mode values are the P/
    # multiples (apa/ppa/dbpa/rbpa/cgpa — see _LABELS) move to the
    # Valuation group: they read as multiples there, not per-share BRL.
    _MULTIPLE_KEY_GROUP = {
        "apa": "Valuation", "ppa": "Valuation", "dbpa": "Valuation",
        "rbpa": "Valuation", "cgpa": "Valuation",
    }

    @classmethod
    def _prof_chip_for(cls, key: str, val: Any) -> dict | None:
        if key not in cls._PROF_KEYS or val is None:
            return None
        try:
            from skills._colors.profitability import profitability_range_color
            c = profitability_range_color(float(val))
        except Exception:
            return None
        return {"bg": c["bg"], "color": c["color"], "range": c["range"]} if c.get("bg") else None

    @classmethod
    def _dpa_chip_for(cls, key: str, val: Any) -> dict | None:
        if key not in cls._DPA_KEYS or val is None:
            return None
        try:
            from skills._colors.dpa import dpa_range_color
            c = dpa_range_color(float(val))
        except Exception:
            return None
        return {"bg": c["bg"], "color": c["color"], "range": c["range"]} if c.get("bg") else None

    # [WebUI v2.0.4] The liquidity ladder chip for the all-metrics
    # Liquidez rows (upload/liquidez corrente- liquide imediata.png —
    # the same 4-band ladder the Fundamentos Liquidez items wear).
    @classmethod
    def _liq_chip_for(cls, key: str, val: Any) -> dict | None:
        if key not in cls._LIQ_KEYS or val is None:
            return None
        try:
            from skills._colors.liquidity import liquidity_range_color
            c = liquidity_range_color(float(val))
        except Exception:
            return None
        return {"bg": c["bg"], "color": c["color"], "range": c["range"]} if c.get("bg") else None

    # [WebUI 2.0.3] The multiples-family + growth/CAGR chips (the five
    # uploaded sheets + the margins ladder's "also applies to" note) —
    # one router call per row; None when the key has no family.
    @staticmethod
    def _multiples_chip_for(key: str, val: Any) -> dict | None:
        if val is None:
            return None
        try:
            from skills._colors.multiples import (
                multiples_chip as _mc, growth_chip as _gc)
            return _mc(key, val) or _gc(key, val)
        except Exception:
            return None

    # [WebUI v2.0.5] The leverage + efficiency family chips (the user's
    # round: Dívida/PL · FCO/Dívida · Multiplicador · Cobertura de Juros
    # · COE · Beta · the Giros · CapEx/Receita) — rides the chain after
    # the multiples router (None when the key has no family).
    @staticmethod
    def _family_chip_for(key: str, val: Any) -> dict | None:
        if val is None:
            return None
        try:
            from skills._colors.leverage import leverage_chip as _lc
            from skills._colors.efficiency import efficiency_chip as _ec
            return _lc(key, val) or _ec(key, val)
        except Exception:
            return None

    def _tooltip_for(self, key: str, spec: Any = None) -> str:
        """Tooltip for a ratio key: basis overrides → shared registry →
        manual map → "".

        [v2.2.1.16] the BASIS overrides answer FIRST (the dpa/dividend_
        yield rows wear the unified DPA basis note — bruto JCP + the
        documented window — ahead of the generic shared formula). Registry
        keys resolve via get_tooltip(key, spec) (curated dict first, then
        the MetricSpec.tooltip set at registration). Manual keys use
        _MANUAL_TOOLTIPS; ("alias", k) tuples redirect to the shared entry
        that holds the matching formula (p_l → lpa's P/L tooltip).
        """
        basis = self._BASIS_TOOLTIPS.get(key)
        if basis:
            return basis
        from skills.cvm._shared_report.tooltips import get_tooltip as _gt
        tip = _gt(key, spec)
        if tip:
            return tip
        manual = self._MANUAL_TOOLTIPS.get(key)
        if isinstance(manual, tuple) and manual and manual[0] == "alias":
            # [v2.2.1.16] an alias into a basis-carrying key keeps the
            # basis note too (dividend_yield → the dpa basis).
            basis = self._BASIS_TOOLTIPS.get(manual[1])
            if basis:
                return basis
            return _gt(manual[1])
        return manual or ""

    def all_metrics(self, ticker: str) -> dict[str, Any]:
        """Every ratio in the ratios dict, grouped, PT-BR labels.

        [v1.28.9] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload.
        [WebUI 2.0.3] Namespace bumped (valuation_all → _v2): the rows
        gained the multiples-family/growth chips + the apa/ppa/dbpa/
        rbpa/cgpa labels/specs became the honest P/ multiples.
        [WebUI 2.0.4] Bumped again (_v2 → _v3): the P/FCO · P/FCF ·
        P/Capital de Giro · Receita por Ação rows gained their new
        ladders + the Liquidez rows gained the liquidity ladder.
        [WebUI v2.0.5] Bumped again (_v3 → _v4): the leverage +
        efficiency rows gained their family chips + the debt_equity
        label became the honest "Dívida / PL" (it always carried
        dívida bruta).
        [v2.0.8] Bumped again (_v4 → _v5): value_num + spec on every
        row (the .xlsx export's native numeric cells).
        [v2.0.9] Bumped again (_v5 → _v6): provenance on every row
        (the "Como foi calculado?" drilldown).
        [v2.1.0] Bumped again (_v6 → _v7): the provenance field is
        GONE (the user's call — the ⓘ tooltip already carries the
        formula; the drilldown was its duplicate).
        """
        return self._cached_payload("valuation_all_v7", ticker,
                                    lambda: self._build_all_metrics(ticker))

    def _build_all_metrics(self, ticker: str) -> dict[str, Any]:
        """The every-ratio build (see all_metrics() for the layout)."""
        tk = ticker.upper()
        try:
            from skills._base import engine_cache_scope
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
                from skills.cvm.calculations._registry import METRICS
                from skills.cvm.valuation.report._helpers import _fmt
                groups: dict[str, list[dict]] = {}
                for key, val in r.items():
                    if key in self._SKIP_KEYS or val is None:
                        continue
                    if not isinstance(val, (int, float)) or isinstance(val, bool):
                        continue
                    meta = METRICS.get(key)
                    if meta is not None:
                        grp = self._REGISTRY_GROUP.get(meta.category, "Outros")
                    else:
                        grp = self._MANUAL_GROUP.get(key)
                        if grp is None:
                            continue
                    # [WebUI 2.0.3] The P/-labeled registry keys sit with
                    # the multiples they are, not under per-share BRL.
                    grp = self._MULTIPLE_KEY_GROUP.get(key, grp)
                    groups.setdefault(grp, []).append({
                        "key": key,
                        "label": self._LABELS.get(key, key),
                        "value": _fmt(val, self._spec_for(key)),
                        # [v2.0.8] The .xlsx export pair — the RAW numeric
                        # value + its spec (the minimax review's finding:
                        # the export wrote every value as an Excel TEXT
                        # cell, so the column sorted "12,34" before
                        # "8,00" and could not be summed; the house
                        # report_ops (excel_format/is_numeric_spec) turns
                        # these into native numeric cells).
                        "value_num": val,
                        "spec": self._spec_for(key),
                        "tooltip": self._tooltip_for(key, meta),
                        # [v1.28.9] ROE/ROA/ROIC + DPA chips;
                        # [WebUI 2.0.3] the multiples-family + growth/CAGR
                        # chips (the five new sheets + the margins ladder's
                        # "also can be applied to" note);
                        # [WebUI 2.0.4] the Liquidez rows' ladder (the
                        # uploaded 4-band sheet);
                        # [WebUI v2.0.5] the leverage + efficiency families
                        # (Dívida/PL · FCO/Dívida · Multiplicador ·
                        # Cobertura · COE · Beta · Giros · CapEx/Receita).
                        "chip": self._prof_chip_for(key, val)
                                or self._dpa_chip_for(key, val)
                                or self._liq_chip_for(key, val)
                                or self._multiples_chip_for(key, val)
                                or self._family_chip_for(key, val),
                        # [v2.0.9→v2.1.0] the "provenance" drilldown came
                        # and went: the ⓘ tooltip carries the formula —
                        # the duplicate is gone (the user's call).
                    })
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        payload = [{"name": g, "metrics": groups[g]}
                   for g in self._GROUP_ORDER if groups.get(g)]
        if not payload:
            return {"ticker": tk, "_error": "sem métricas disponíveis"}
        return {"ticker": tk, "status": "ok", "groups": payload}

    # ── [v2.0.14] subtab 6: Red Flags ─────────────────────────────────────
    # The user's ask ("possibly create a valuation red flag subtab as well"):
    # the Financeiro tab's Red Flags read the ACCOUNTING identities; this
    # one reads the VALUATION + risk identities the ratios dict already
    # carries — losses, negative equity/EBITDA, leverage, liquidity,
    # payout sustainability, growth and the price-vs-DCF gap. Each row:
    # Verificação | Leitura (with the family ladder chip where one reads
    # the value) | Status (✓ OK / ⚠ atenção / — sem dado) | O que
    # significa.

    def red_flags(self, ticker: str) -> dict[str, Any]:
        """Valuation red flags — one row per check, chipped + explained.

        [v2.0.14] Payload-cached (webui_payloads, the financials
        pattern) — see _cached_payload.
        """
        # [v2.0.17] openai 3 — the namespace bumps with the payload's
        # SHAPE, never with its readers: the v2.0.16 round added the
        # fourth "Sem dado" KPI and the Altman Z score (no "×"), but a
        # daily user with an UNCHANGED CVM/quote fingerprint would
        # keep serving the old three-card payload forever (the
        # fingerprint tracks source data, not code). Same pattern as
        # the financials twin (financials_red_flags_v2).
        # [v2.1.3] v3 — the Red Flags round changed the rows' shape (the
        # tri-state ℹ Não aplicável/Não verificável statuses, the DFC row,
        # the BPP relabel): same pattern as the financials twin.
        # [v2.1.5] v4 — the dead-branch round changed the rows again (the
        # raw-input ⚠ warnings, the P/L sem-sentido guard, the new Cotação
        # row) + the payload gained price_date_br/price_source: bump or a
        # user with an unchanged fingerprint keeps the old dead-branch
        # payload forever.
        return self._cached_payload("valuation_red_flags_v4", ticker,
                                    lambda: self._build_red_flags(ticker))

    def _build_red_flags(self, ticker: str) -> dict[str, Any]:
        tk = ticker.upper()
        try:
            from skills._base import engine_cache_scope
            with engine_cache_scope():
                r = self._ratios(tk)
                if "_error" in r:
                    return {"ticker": tk, "_error": r["_error"]}
        except Exception as e:
            return {"ticker": tk, "_error": str(e)}

        def _num(k: str) -> float | None:
            v = r.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return None
            return float(v)

        def _chip(key: str, val: Any) -> dict | None:
            """The family ladder chip for a ratios key (the all-metrics
            router — multiples/leverage/liquidity/profitability)."""
            return (self._prof_chip_for(key, val)
                    or self._dpa_chip_for(key, val)
                    or self._liq_chip_for(key, val)
                    or self._multiples_chip_for(key, val)
                    or self._family_chip_for(key, val))

        OK, WARN, NODATA = "✓ OK", "⚠ Atenção", "— Sem dado"

        def _row(label: str, key: str, raw: Any, value: Any, status: str,
                 detail: str) -> list[Any]:
            """One check row — the chip paints ``raw`` (the ladder
            reads the number), the cell shows ``value`` (the formatted
            read)."""
            cell = value
            if raw is not None and value != "—":
                c = _chip(key, raw)
                if c:
                    cell = {"text": value, "chip": c}
            return [label, cell, status, detail]

        rows: list[list[Any]] = []

        # ── 0. Cotação (the price every read below hangs on) ──
        # [v2.1.5] minimax VF-2 + deepseek V5 — the ratios payload already
        # carried price_date + price_source (hidden in _SKIP_KEYS from the
        # all-metrics walk); Red Flags had no read on HOW STALE the price
        # under every multiple is. ≤ 7 dias = atualizada; older = defasada
        # (N dias); absent = sem cotação.
        _price_date = r.get("price_date")
        _price_source = r.get("price_source")
        _pd_br: str | None = None
        _age_days: int | None = None
        if isinstance(_price_date, str) and _price_date:
            try:
                from datetime import datetime as _dt
                _pd = _dt.fromisoformat(_price_date).date()
                _pd_br = _pd.strftime("%d/%m/%Y")
                _age_days = (date.today() - _pd).days
            except ValueError:
                _pd_br = _price_date
        _src_labels = {"b3_trades": "negócios B3", "cotahist": "COTAHIST"}
        _src_lbl = _src_labels.get(str(_price_source),
                                    str(_price_source or "?"))
        if _pd_br is None or _age_days is None:
            rows.append(_row(
                "Cotação", "price", None, "—", "— Sem cotação",
                "Sem data de cotação: os múltiplos desta aba não têm lastro "
                "de preço — sincronize cotações (B3/COTAHIST) antes de ler "
                "qualquer verificação."))
        else:
            rows.append(_row(
                "Cotação", "price", None, f"{_pd_br} · {_src_lbl}",
                "✓ atualizada" if _age_days <= 7
                else f"⚠ Preço defasado ({_age_days} dias)",
                "A cotação que sustenta todos os múltiplos desta aba. Mais "
                "de 7 dias e P/L, P/VPA e EV carregam um preço velho — "
                "sincronize cotações para renovar as leituras."
                if _age_days > 7 else
                "A data do último preço usado nos múltiplos desta aba "
                "(fonte: " + _src_lbl + ")."))

        # ── 1. Lucro por ação (the root read every multiple hangs on) ──
        lpa = _num("lpa")
        rows.append(_row(
            "Lucro por ação (LPA)", "lpa", lpa,
            None if lpa is None else _rf_brl(lpa),
            NODATA if lpa is None else
            (WARN if lpa <= 0 else OK),
            "A raiz de todo múltiplo: com LPA negativo (prejuízo), o P/L "
            "perde o sentido — preço ÷ prejuízo não diz nada, e o P/VPA e "
            "os demais passam a carregar a leitura sozinhos."
            if lpa is not None and lpa <= 0 else
            "Com LPA positivo, o P/L pode ser lido como preço ÷ lucro. "
            "O LPA negativo é o alerta de prejuízo em si."
            if lpa is not None else "Sem lucro por ação disponível."))

        # ── 2. P/L ──
        pl = _num("p_l")
        lucro = _num("lucro_liquido")
        if lpa is not None and lpa <= 0:
            rows.append(_row("P/L", "p_l", None, "—", "— Sem sentido",
                             "Com prejuízo, o P/L sai da leitura (números "
                             "negativos ou absurdos) — as casas de análise "
                             "o publicam como 'NM' (não significativo)."))
        elif (pl is not None and pl < 0
              or (pl is None and lucro is not None and lucro < 0)):
            # [v2.1.5] minimax VF-1c + mistral V3 — dead-branch fix: with
            # lpa absent (sem shares / UNIT ticker sem market cap), a
            # NEGATIVE p_l fell through to "✓ OK" — the loss read as
            # healthy. Negative P/L — or P/L missing with a known loss
            # underneath (the UNIT case) — is "sem sentido", never OK.
            rows.append(_row(
                "P/L", "p_l", None, "—", "— Sem sentido (prejuízo)",
                "P/L negativo ou sem base (prejuízo): preço ÷ prejuízo não "
                "diz nada — a leitura corrente é 'NM' (não significativo), "
                "como as casas de análise publicam."))
        else:
            rows.append(_row(
                "P/L", "p_l", pl,
                None if pl is None else _rf_x(pl),
                NODATA if pl is None else
                (WARN if pl > 50 else OK),
                "O P/L carrega o risco do crescimento: acima de 50, o preço "
                "paga meio século de lucro ATUAL — só se sustenta com "
                "crescimento forte e duradouro."
                if pl is not None and pl > 50 else
                "Preço em múltiplos do lucro atual."
                if pl is not None else "Sem P/L disponível."))

        # ── 3. P/VPA (equity) ──
        # [v2.1.5] minimax VF-1a + mistral V3 — dead-branch fix: ratios.py
        # None-guards p_vpa when PL <= 0, so "pvpa < 0" NEVER fired — the
        # negative-equity company read "— Sem dado" instead of the warning
        # this row was written to flag. Read the RAW patrimonio_liquido.
        pvpa = _num("p_vpa")
        pl_bpp = _num("patrimonio_liquido")
        if pl_bpp is not None and pl_bpp <= 0:
            rows.append(_row(
                "P/VPA", "p_vpa", None, _rf_brl(pl_bpp),
                "⚠ Patrimônio negativo",
                "P/VPA negativo = patrimônio líquido negativo (passivo maior "
                "que ativo — reservas consumidas, prejuízos acumulados ou "
                "recompras acima do PL). O ROE perde o sentido junto."))
        elif pvpa is None:
            rows.append(_row(
                "P/VPA", "p_vpa", None, "—", NODATA,
                "Sem P/VPA disponível."))
        else:
            rows.append(_row(
                "P/VPA", "p_vpa", pvpa, _rf_x(pvpa), OK,
                "Preço sobre o valor patrimonial por ação."))

        # ── 4. EV/EBITDA (operational) ──
        # [v2.1.5] minimax VF-1d + mistral V3 — dead-branch fix: the
        # registry None-guards ev_ebitda when EBITDA <= 0, so the
        # "⚠ EBITDA negativo" branch NEVER fired (the row read "— Sem
        # dado"). Read the RAW ebitda the ratios dict carries.
        ev_ebitda = _num("ev_ebitda")
        ebitda = _num("ebitda")
        if ebitda is not None and ebitda <= 0:
            rows.append(_row(
                "EV/EBITDA", "ev_ebitda", None, _rf_brl(ebitda),
                "⚠ EBITDA negativo",
                "EBITDA negativo = a operação em si queima caixa antes de "
                "juros, impostos e depreciação — o EV/EBITDA sai da leitura e "
                "a dívida passa a ser medida contra receita e caixa."))
        elif ev_ebitda is None:
            rows.append(_row(
                "EV/EBITDA", "ev_ebitda", None, "—", NODATA,
                "Sem EV/EBITDA disponível."))
        else:
            rows.append(_row(
                "EV/EBITDA", "ev_ebitda", ev_ebitda, _rf_x(ev_ebitda), OK,
                "O valor da firma em múltiplos do resultado operacional."))

        # ── 5. Dívida líquida / EBITDA ──
        # [v2.1.5] minimax VF-1e + mistral V3 — dead-branch fix: negative
        # EBITDA × positive net debt = a NEGATIVE ratio that only failed
        # the > 3.0 threshold → "✓ OK" — the most leveraged read of all.
        # The row now reads the registry's net_debt_ebitda (correctly None
        # when EBITDA <= 0) + the RAW ebitda/net-debt; the > 3.0 threshold
        # applies only when EBITDA > 0.
        dl = _num("net_debt_ebitda")
        if dl is None and ebitda is not None and ebitda > 0:
            dl = _num("divida_liquida_ebitda")
        _db, _cx = _num("divida_bruta"), _num("caixa")
        net_debt = (_db - _cx) if (_db is not None and _cx is not None) else None
        if ebitda is not None and ebitda <= 0:
            if net_debt is not None and net_debt > 0:
                rows.append(_row(
                    "Dívida líquida / EBITDA", "net_debt_ebitda", None,
                    _rf_brl(net_debt), "⚠ EBITDA ≤ 0 com dívida líquida",
                    "Dívida líquida com EBITDA não positivo: não há resultado "
                    "operacional para pagá-la — a régua muda para caixa, "
                    "receita e cobertura de juros."))
            else:
                rows.append(_row(
                    "Dívida líquida / EBITDA", "net_debt_ebitda", None,
                    _rf_brl(net_debt) if net_debt is not None else "—",
                    "— Sem sentido (EBITDA não positivo)",
                    "EBITDA não positivo: a razão dívida/EBITDA perde o "
                    "sentido (divisão por zero ou negativo)."))
        elif dl is None:
            rows.append(_row(
                "Dívida líquida / EBITDA", "net_debt_ebitda", dl, "—", NODATA,
                "Sem dívida líquida/EBITDA disponível."))
        else:
            rows.append(_row(
                "Dívida líquida / EBITDA", "net_debt_ebitda", dl, _rf_x(dl),
                WARN if dl > 3.0 else OK,
                "Acima de 3×, anos inteiros de resultado operacional pagam a "
                "dívida — o caixa vira refém dos credores antes dos "
                "acionistas (a régua usual do mercado: >3 pesada, >4 grave)."
                if dl > 3.0 else
                "Dívida líquida em anos de EBITDA."))

        # ── 6. Cobertura de juros ──
        # [v2.1.5] minimax VF-1f + mistral V3 — dead-branch fix: the
        # registry None-guards interest_coverage when EBIT <= 0, so the
        # "abaixo de 1×" copy was unreachable (the row read "— Sem
        # dado"). Read the RAW ebit.
        cov = _num("interest_coverage")
        ebit_v = _num("ebit")
        if ebit_v is not None and ebit_v <= 0:
            rows.append(_row(
                "Cobertura de juros", "interest_coverage", None,
                _rf_brl(ebit_v), "⚠ EBIT ≤ 0 (juros não cobertos)",
                "EBIT não positivo: o resultado operacional não paga nem "
                "os juros — a cobertura é negativa por definição, e cada "
                "juro vira prejuízo direto no resultado."))
        else:
            rows.append(_row(
                "Cobertura de juros", "interest_coverage", cov,
                None if cov is None else _rf_x(cov),
                NODATA if cov is None else
                (WARN if cov < 2.0 else OK),
                "EBIT/juros abaixo de 2×: o resultado operacional mal cobre "
                "os juros — qualquer queda na margem engole o lucro (abaixo "
                "de 1×, a operação não paga nem os juros)."
                if cov is not None and cov < 2.0 else
                "Quantas vezes o resultado operacional paga os juros."
                if cov is not None else "Sem cobertura de juros disponível."))

        # ── 7. Liquidez corrente ──
        # [v2.0.15] Explicit None fallback (the openai review's P2): the
        # `or` twin treated a LEGITIMATE 0.0 (zero current assets — the
        # worst possible liquidity) as missing and rendered "— Sem dado"
        # instead of flagging the < 1.0 warning.
        liq = _num("liquidez_corrente")
        if liq is None:
            liq = _num("current_ratio")
        rows.append(_row(
            "Liquidez corrente", "liquidez_corrente", liq,
            None if liq is None else _rf_x(liq),
            NODATA if liq is None else
            (WARN if liq < 1.0 else OK),
            "Ativo circulante < passivo circulante: obrigações de curto "
            "prazo sem lastro no curto prazo — depende de rolagem de "
            "dívida ou de capital de giro novo."
            if liq is not None and liq < 1.0 else
            "Lastro do curto prazo sobre o curto prazo."
            if liq is not None else "Sem liquidez corrente disponível."))

        # ── 8. Altman Z ──
        z = _num("altman_z")
        # [v2.0.16] mistral F-O3 (carried from Round F) — the Altman Z is
        # a SCORE, not a multiple: it never wore "×" (the _rf_x multiple
        # form reads "2,61×"; the score reads "2,61").
        rows.append(_row(
            "Altman Z-Score", "altman_z", z,
            None if z is None else
            f"{z:,.2f}".replace(",", "@@").replace(".", ",")
                           .replace("@@", "."),
            NODATA if z is None else
            ("⚠ Distress" if z < 1.81 else
             "⚠ Zona cinzenta" if z < 2.99 else OK),
            "Z < 1,81 é a zona de risco de crédito/distress clássica; "
            "1,81–2,99 é a zona cinzenta; ≥ 3 lê-se segura."
            if z is not None else "Sem Altman Z disponível."))

        # ── 9. ROE ──
        # [v2.1.5] minimax VF-1b + mistral V3 — dead-branch fix: the
        # registry None-guards roe when earnings <= 0, so "ROE negativo"
        # NEVER fired. Read the RAW lucro_liquido.
        roe = _num("roe")
        if lucro is not None and lucro < 0:
            rows.append(_row(
                "ROE", "roe", None, _rf_brl(lucro),
                "⚠ Prejuízo (ROE sem sentido)",
                "Prejuízo líquido: o retorno sobre o patrimônio não se lê "
                "(o PL encolhe — o sinal carrega a leitura, não a "
                "magnitude do ROE)."))
        else:
            rows.append(_row(
                "ROE", "roe", roe,
                None if roe is None else _rf_pct(roe),
                NODATA if roe is None else
                (WARN if roe < 0 else OK),
                "Retorno negativo sobre o patrimônio — o PL encolhe ano a ano "
                "na taxa do ROE."
                if roe is not None and roe < 0 else
                "O retorno que o patrimônio gera."
                if roe is not None else "Sem ROE disponível."))

        # ── 10. Margem líquida ──
        # [v2.0.15] Explicit None fallback (same class as the liquidez
        # fix): a genuine 0.0 net margin is a VALUE, not "no data".
        nm = _num("net_margin")
        if nm is None:
            nm = _num("margem_liquida")
        rows.append(_row(
            "Margem líquida", "net_margin", nm,
            None if nm is None else _rf_pct(nm),
            NODATA if nm is None else
            (WARN if nm < 0 else OK),
            "Margem negativa: cada real vendido destrói valor — a "
            "escala só piora o buraco."
            if nm is not None and nm < 0 else
            "Quanto de cada real vendido vira lucro."
            if nm is not None else "Sem margem líquida disponível."))

        # ── 11. Payout (DPA ÷ LPA) ──
        dpa, lpa_pos = _num("dpa"), (lpa if lpa is not None and lpa > 0
                                      else None)
        payout = (dpa / lpa_pos) if (dpa is not None and lpa_pos) else None
        rows.append(_row(
            "Payout (DPA/LPA)", "payout", payout,
            None if payout is None else _rf_pct(payout),
            NODATA if payout is None else
            (WARN if payout > 1.0 else OK),
            "Distribui mais do que lucra — o dividendo sustenta-se em "
            "caixa patrimonial ou endividamento, não no resultado; sem "
            "corte, o pagamento come a força de crescimento (ou a "
            "própria manutenção)."
            if payout is not None and payout > 1.0 else
            "A parte do lucro que vira provento."
            if payout is not None else
            "Sem payout legível (DPA ou LPA indisponível)."))

        # ── 12. Crescimento da receita ──
        g1 = _num("revenue_growth_1y")
        rows.append(_row(
            "Crescimento da receita (1 ano)", "revenue_growth_1y", g1,
            None if g1 is None else _rf_pct(g1),
            NODATA if g1 is None else
            (WARN if g1 < 0 else OK),
            "Receita caindo no último ano — múltiplos de crescimento "
            "perdem a base e o P/L alto vira fragilidade."
            if g1 is not None and g1 < 0 else
            "A variação da receita no último ano."
            if g1 is not None else "Sem crescimento de receita disponível."))

        # ── 13. FCF ──
        fcf = _num("fcf")
        rows.append(_row(
            "Fluxo de caixa livre", "fcf", fcf,
            None if fcf is None else _rf_brl(fcf),
            NODATA if fcf is None else
            (WARN if fcf < 0 else OK),
            "FCF negativo: após capex, sobra caixa negativo — dividendos "
            "e recompras passam a vir de dívida ou de saldo."
            if fcf is not None and fcf < 0 else
            "O caixa que sobra após o investimento."
            if fcf is not None else "Sem FCF disponível."))

        # ── 14. Preço vs valor intrínseco (DCF) ──
        # [v2.1.5] minimax VF-1g + mistral V3 — every mos >= 0 read "OK";
        # a margin ABOVE 100% prices the intrinsic value at MORE THAN
        # DOUBLE the price — an implausible model, worth its own flag.
        mos = _num("dcf_margin_of_safety")
        rows.append(_row(
            "Preço vs valor intrínseco (DCF)", "dcf_margin_of_safety",
            mos, None if mos is None else _rf_pct(mos),
            NODATA if mos is None else
            ("⚠ Modelo implausível (margem > 100%)" if mos > 1.0 else
             WARN if mos < 0 else OK),
            "Margem de segurança acima de 100%: o DCF estima o valor "
            "intrínseco MAIS QUE O DOBRO do preço — WACC terminal baixo "
            "demais ou fluxos otimistas; o modelo perde credibilidade antes "
            "de virar tese."
            if mos is not None and mos > 1.0 else
            "Margem de segurança negativa: o preço está ACIMA do valor "
            "intrínseco do DCF — o mercado já embute crescimento (ou o "
            "WACC caído) além do que o modelo calcula."
            if mos is not None and mos < 0 else
            "A margem de segurança do DCF (quanto o preço está abaixo "
            "do valor intrínseco)."
            if mos is not None else
            "Sem DCF disponível para este ticker."))

        n_warn = sum(1 for row in rows if str(row[2]).startswith("⚠"))
        # [v2.1.5] minimax VF-2 — "✓ atualizada" (the new Cotação row's
        # fresh status) is a ✓ verdict too: counting only the literal
        # "✓ OK" left it in the "Sem dado" remainder bucket.
        n_ok = sum(1 for row in rows if str(row[2]).startswith("✓"))

        # [v2.0.16] mistral F-O2 (carried from Round F) — the trio did
        # not sum: "— Sem dado"/"— Sem sentido" rows left Com atenção +
        # OK short of Verificações (14 / 3 / 8 with 3 missing read as a
        # bug). The fourth card names the missing reads; it only
        # renders when there are any.
        # [v2.0.17] deepseek 4/11 — the "Sem dado" bucket is the
        # REMAINDER by construction, so the trio can never undercount:
        # a future check that adds a status outside {OK, ⚠, —} falls
        # here automatically (exactly the normalize-unknown→"Sem dado"
        # contract the review asked for). No assertion needed — the
        # arithmetic is the invariant.
        n_nodata = len(rows) - n_warn - n_ok
        kpis = [
            {"label": "Verificações", "value": str(len(rows)),
             "tooltip": "Checagens de valuation e risco sobre os "
                        "indicadores calculados da companhia."},
            {"label": "Com atenção", "value": str(n_warn),
             "tooltip": "Verificações que apontaram alerta — a tabela "
                        "abaixo explica cada uma (passe o mouse na "
                        "leitura e no status)."},
            {"label": "OK", "value": str(n_ok),
             "tooltip": "Verificações sem alerta."},
        ]
        if n_nodata:
            kpis.append({
                "label": "Sem dado", "value": str(n_nodata),
                "tooltip": "Verificações que não puderam ser lidas — o "
                           "indicador não existe para esta companhia "
                           "(ou é '— Sem sentido', como o P/L com "
                           "prejuízo). Sincronize CVM (DFP/ITR) para "
                           "renovar os dados."})

        return {"ticker": tk, "status": "ok",
                # [v2.1.5] minimax VF-2 + deepseek V5 — price provenance,
                # first-class on the payload (price_date_br dd/mm/aaaa +
                # the raw source key) so the client can show where/when
                # the price under every multiple came from.
                "price_date_br": _pd_br,
                "price_source": _price_source if _price_source else None,
                "kpis": kpis, "sections": [{
            "type": "table",
            "title": "Red Flags de Valuation e Risco",
            "description": (
                "Leituras de valuation, alavancagem, liquidez e "
                "sustentabilidade sobre os mesmos indicadores das outras "
                "abas. ⚠ = atenção (o detalhe explica o porquê); "
                "— = sem dado para a leitura. Os chips pintam a faixa "
                "da mesma família que pinta o valor nas outras abas — "
                "o ⚠ diz quando a faixa em si é um problema."
            ),
            "columns": ["Verificação", "Leitura", "Status",
                        "O que significa"],
            "rows": rows,
            "formats": {},
            "note": "Leituras calculadas sobre o último exercício/fechamento "
                    "disponíveis — sincronize CVM (DFP/ITR) e cotações para "
                    "renovar.",
        }]}



    # ── [v2.1.5] THE SUSTENTABILIDADE DE PROVENTOS read ─────────────────────
    # The user's ask: "payout vs. lucro/FCO, DPA history vs. earnings
    # growth, a per-ticker coverage badge ... each payer wears a badge —
    # 'distribui dentro do que ganha' vs 'pagando mais do que lucra'".
    # One cached read per ticker shared by TWO surfaces: the company
    # Proventos tab and the Carteira's 🪙 Proventos Sustentabilidade
    # (the same numbers, one derivation — they can never disagree).
    def sustainability(self, ticker: str) -> dict[str, Any]:
        """Payout vs lucro vs FCO + the coverage badge (cached, the
        ratios walk's own numbers — payout = DPA/LPA, distribuição
        estimada = payout × lucro, cobertura de caixa = distribuição ÷
        FCO)."""
        tk = (ticker or "").upper()
        return self._cached_payload(
            "valuation_sust_v1", tk,
            lambda: self._build_sustainability(tk))

    def _build_sustainability(self, tk: str) -> dict[str, Any]:
        out: dict[str, Any] = {"ticker": tk}
        from skills._base import engine_cache_scope
        with engine_cache_scope():
            r = self._ratios(tk)
            if "_error" in r:
                return {"ticker": tk, "_error": r["_error"]}
            lucro = r.get("lucro_liquido")
            fco = r.get("fco")
            dpa = r.get("dpa")
            lpa = r.get("lpa")
            # [v2.1.6] mistral 1 — THE DEAD `payout` KEY. The ratios
            # dict NEVER carries a "payout" key (payout is only an
            # ALIAS of the dpa metric in the registry — compute_all_
            # ratios emits canonical names only), so the old
            # `r.get("payout")` was structurally always None and the
            # whole screen read "Sem dados" forever. Computed locally
            # now, exactly like the Red Flags Payout row (see :1424):
            # payout = DPA ÷ LPA (None when LPA is missing/≤ 0 —
            # payout is meaningless with no positive per-share
            # earnings).
            payout = ((dpa / lpa)
                      if (dpa is not None and lpa is not None and lpa > 0)
                      else None)
        out["payout"] = payout
        out["payout_br"] = _rf_pct(payout) if payout is not None else None
        out["lucro_liquido"] = lucro
        out["lucro_liquido_br"] = (_rf_brl(lucro)
                                   if lucro is not None else None)
        out["fco"] = fco
        out["fco_br"] = _rf_brl(fco) if fco is not None else None
        # a distribuição estimada (payout × lucro — o DVA total
        # aproximado pelo próprio payout que o DVA/LPA produz)
        dist = (payout * lucro
                if (payout is not None and lucro is not None) else None)
        out["distribuicao_est"] = dist
        out["distribuicao_est_br"] = (_rf_brl(dist)
                                      if dist is not None else None)
        cover = (dist / fco if (dist is not None and fco) else None)
        out["cobertura_fco"] = cover
        out["cobertura_fco_br"] = (_rf_pct(cover)
                                   if cover is not None else None)
        # the badge — the one-line answer a daily investor reads first
        if payout is None:
            badge = None
            note = "Sem dados de payout (DVA/LPA) — sincronize as fontes CVM."
        elif payout > 1.0:
            badge = "vermelho"
            if cover is not None and cover > 1.0:
                note = ("⚠️ Pagando MAIS do que lucra E mais do que o "
                        "caixa operacional gera — a distribuição vem de "
                        "caixa antigo ou dívida.")
            else:
                note = "⚠️ Pagando mais do que lucra — a distribuição excede o resultado."
        elif payout > 0.9:
            badge = "amarelo"
            note = ("No limite — distribui quase tudo o que lucra "
                    "(payout acima de 90%).")
        else:
            badge = "verde"
            note = "✓ Distribui dentro do que ganha."
        out["badge"] = badge
        out["note"] = note
        out["dpa"] = dpa
        out["lpa"] = lpa
        return out
