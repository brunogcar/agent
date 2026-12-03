"""webui/services/financials.py — financial data service.

[WebUI v1.3 fix 1] Financial data for the Financials tab. Direct imports from
skills/cvm — NOT through the MCP dispatcher.

[v1.3 fix 1] Fixes from user feedback:
  - overview(): "Resultado TTM" now comes from the REAL ttm mode
    (compute_ttm_with_engines — trailing twelve months ending at the latest
    quarter), NOT the latest annual statement. Latest + year-ago TTM are
    returned so the UI can show a Δ 1A column.
  - overview(): Trajetória Anual now fetches periods=10 (matches the static
    dashboard: 2016→2025) and includes year-end closing prices for the
    dashed price overlay (right axis).
  - overview(): Red Flags are now computed server-side via
    build_red_flags_section() (BPA/BPP/DRE/DVA consistency + PL/FCO checks)
    instead of a client-side loading placeholder that never resolved.
  - statements(): ONE SQL pass via _fetch_all_statements_annual/_quarterly
    (replaces 5 separate mode calls). Quarterly values are STANDALONE
    (curr_cum − prev_cum), matching the static dashboard. Response is a
    compact columnar shape {labels, dates, statements: {G: rows[]}} so the
    client can switch Completo/BPA/BPP/DRE/DFC/DVA without refetching.

Provides:
  - overview(ticker) → ttm + annual + quarterly + ratios + prices + red flags
  - statements(ticker, period, periods) → all 5 statements, columnar

[WebUI v1.5] HARDENING:
  - overview() reuses the module-level CompanyService singleton (was a
    fresh instance per call).
  - statements() runs inside engine_cache_scope() (shares the in-memory
    engine cache with the rest of the request).
  - _red_flags() returns a distinct {"error": …} state instead of None on
    failure — the UI can now tell "checked, no warnings" apart from
    "couldn't check" (the old bare except showed a false all-clear).
  - *_error strings are PT-BR (raw exceptions logged server-side).

[WebUI v1.26.1] PAYLOAD CACHE: overview() and statements() were rebuilt
from scratch on every visit — the TTM (5 windows × ~30 engines), annual
(10 years), quarterly (8), WACC/DuPont/Altman and red-flags builds — even
though the result only changes when new demonstrações (DFP/ITR) or
cotações sync. Both now ride data_sources._cache's webui_payloads table:
the payload is stored keyed by the company's COMPOSITE fingerprint
(DFP+ITR × COTAHIST — see _cache.webui_fingerprint), which embeds
MAX(data_fim_exerc): the trimester reference. New filing/new quote →
fingerprint changes → automatic rebuild. Cache hits return in ~1ms with
a cache_note provenance line (the ⚡ line the UI shows); a fingerprint
that can't be resolved (data sources missing) skips the cache entirely.
This is also the foundation for the future cross-company comparador —
per-(ticker, trimestre) metrics are now materialized in one place.
"""
from __future__ import annotations

import sys
import traceback
from typing import Any

from webui.services.company import CompanyService

# Module-level singleton (overview() used to build a fresh CompanyService
# on every call — every other service here is a module singleton too).
_company = CompanyService()


# Number of TTM periods to fetch (latest + 4-back gives the Δ 1A comparison).
_TTM_PERIODS = 5
# Annual periods for the Trajetória chart (static dashboard uses 10 → 2016+).
_ANNUAL_PERIODS = 10
# Quarters shown in the quarterly trend table.
_QUARTERLY_PERIODS = 8


class FinancialsService:
    """Financial data service — wraps financials modes directly."""

    # [v1.26.1] Payload-cache namespaces (data_sources._cache.webui_payloads).
    # [WebUI 2.0.1] _NS_OVERVIEW bumped to v2 — the payload grew the
    # margin_chips + roic keys (the Margens (TTM) ROE/ROA/ROIC rows), so
    # every pre-2.0.1 cached row is stale by shape (a hit would render
    # the new rows chip-less — the exact complaint that started 2.0.1's
    # fixes round).
    _NS_OVERVIEW = "financials_overview_v2"
    _NS_STATEMENTS = "financials_statements"
    # [v2.0.14] The Red Flags subtab's own namespace (the full-detail
    # payload — its own cache so the subtab never recomputes the
    # 1-SQL-pass after the first visit).
    _NS_RED_FLAGS = "financials_red_flags_v1"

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

    def overview(self, ticker: str) -> dict[str, Any]:
        """Overview data: TTM + annual + quarterly summaries + risk metrics.

        [v1.26.1] Payload-cached (see module docstring): a hit returns the
        stored JSON + the ⚡ cache_note; a miss builds (the v1.3 fix 1
        body, unchanged) and stores.

        Returns the data needed for:
          - Resultado TTM table (real trailing-twelve-months, latest quarter)
          - Balanço + Fluxo de Caixa tables (TTM metrics / 4Q averages)
          - Margens table (computed from TTM flows)
          - Trajetória Anual chart (Receita/EBITDA/Lucro bars + price line,
            periods=10 → from 2016 like the static dashboard)
          - Quarterly Trend table (QoQ deltas)
          - WACC + DuPont + Altman Z tables
          - Red Flags (server-side accounting consistency checks)
        """
        tk = ticker.upper()

        # ── [v1.26.1] payload cache ──
        fp = self._fingerprint(tk)
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(self._NS_OVERVIEW, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(cached.pop("_cached_at", None))
                if note:
                    cached["cache_note"] = note
                return cached

        result = self._build_overview(tk)

        if fp and "_error" not in result:
            try:
                from data_sources import _cache as _dc
                _dc.set_webui_payload(self._NS_OVERVIEW, tk, fp, result)
            except Exception:
                pass
        return result

    def _build_overview(self, tk: str) -> dict[str, Any]:
        result: dict[str, Any] = {"ticker": tk}

        # ── 1. Latest TTM (real trailing twelve months) ──
        # The ttm mode returns periods OLDEST-FIRST; the last entry is the
        # latest TTM window (ending at the most recent quarter). We keep the
        # last 2 to compute the Δ 1A in the UI (latest vs 4 quarters back).
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.financials.modes.ttm import ttm as ttm_mode
            with engine_cache_scope():
                ttm_data = ttm_mode(company=tk, periods=_TTM_PERIODS)
            if ttm_data.get("status") == "ok" and ttm_data.get("periods"):
                periods = ttm_data["periods"]
                latest = periods[-1]
                year_ago = periods[0] if len(periods) >= _TTM_PERIODS else None
                result["ttm"] = {
                    "period_range": latest.get("period_range", ""),
                    "ttm_date": latest.get("ttm_date", ""),
                    "quarter": latest.get("quarter", ""),
                    "metrics": latest.get("metrics", {}),
                    "ratios": latest.get("ratios", {}),
                    "year_ago_metrics": (year_ago or {}).get("metrics", {}),
                }
            else:
                result["ttm"] = None
        except Exception as e:
            result["ttm"] = None
            result["ttm_error"] = str(e)

        # ── 2. Annual summary (10 years — Trajetória from 2016) ──
        try:
            from skills.cvm.financials.modes.annual import annual
            annual_data = annual(company=tk, periods=_ANNUAL_PERIODS)
            result["annual"] = annual_data if annual_data.get("status") == "ok" else None
        except Exception as e:
            result["annual"] = None
            result["annual_error"] = str(e)

        # ── 3. Quarterly summary (8 quarters — trend table) ──
        try:
            from skills.cvm.financials.modes.quarterly import quarterly
            quarterly_data = quarterly(company=tk, periods=_QUARTERLY_PERIODS)
            result["quarterly"] = quarterly_data if quarterly_data.get("status") == "ok" else None
        except Exception as e:
            result["quarterly"] = None
            result["quarterly_error"] = str(e)

        # ── 4. Ratios (WACC / DuPont / Altman — point-in-time) ──
        try:
            ratios = _company.ratios(tk)
            result["ratios"] = ratios if "_error" not in ratios else None
        except Exception as e:
            result["ratios"] = None
            result["ratios_error"] = "falha ao calcular indicadores"
            print(f"[webui] financials.overview ratios({tk}) failed: {e}\n"
                  f"{traceback.format_exc()}", file=sys.stderr)

        # ── 4b. [WebUI 2.0.1] Margens (TTM): ROE/ROA/ROIC chips + ROIC ──
        # The user's ask: "Margens (TTM) table — ROE and ROA didnt get the
        # color scheme, also add ROIC here". ROE/ROA wear the profitability
        # ladder (skills/_colors/profitability.py — the SAME scheme the
        # Retornos grid + the Resultado TTM table wear) computed from the
        # TTM ratios the table itself renders; ROIC rides the ratios
        # walk's own registry value (TTM NOPAT / capital investido — the
        # same number the valuation heatmap + the Resultado TTM table
        # show). Chips are absent (None) when the value is — the client
        # renders the plain value then (the pre-2.0.1 look).
        #
        # [WebUI v2.0.2] The four MARGIN rows (Margem Bruta / EBITDA /
        # EBIT / Líquida) + the DuPont box's Margem Líquida join them —
        # the user's NEW margins sheet (upload/Margem-bruta-liquida-ebit-
        # ebitda.png → skills/_colors/margins.py: ≤0 salmão Prejuízo /
        # 0–10% creme Fina / 10–20% verde Saudável / >20% azul Forte).
        try:
            from skills._colors.profitability import \
                profitability_range_color as _prof_color
            from skills._colors.margins import margins_range_color as _marg_color

            def _pchip(v: Any) -> dict | None:
                if v is None:
                    return None
                try:
                    c = _prof_color(float(v))
                except (TypeError, ValueError):
                    return None
                return ({"bg": c["bg"], "color": c["color"],
                         "range": c["range"]} if c.get("bg") else None)

            def _mchip(v: Any) -> dict | None:
                if v is None:
                    return None
                try:
                    c = _marg_color(float(v))
                except (TypeError, ValueError):
                    return None
                return ({"bg": c["bg"], "color": c["color"],
                         "range": c["range"]} if c.get("bg") else None)

            ttm_ratios = ((result.get("ttm") or {}).get("ratios")) or {}
            fin_ratios = result.get("ratios") or {}
            roic_val = fin_ratios.get("roic")
            result["roic"] = roic_val
            result["margin_chips"] = {
                "roe": _pchip(ttm_ratios.get("roe")),
                "roa": _pchip(ttm_ratios.get("roa")),
                "roic": _pchip(roic_val),
                # [v2.0.2] the margins ladder (the user's new sheet)
                "marg_bruta": _mchip(ttm_ratios.get("marg_bruta")),
                "marg_ebitda": _mchip(ttm_ratios.get("marg_ebitda")),
                "marg_ebit": _mchip(ttm_ratios.get("marg_ebit")),
                "marg_liquida": _mchip(ttm_ratios.get("marg_liquida")),
                "dupont_marg_liquida": _mchip(
                    fin_ratios.get("net_margin")
                    if fin_ratios.get("net_margin") is not None
                    else fin_ratios.get("margem_liquida")),
            }
        except Exception as e:
            result["roic"] = None
            result["margin_chips"] = {"roe": None, "roa": None, "roic": None}
            print(f"[webui] financials.overview margin_chips({tk}) failed: {e}",
                  file=sys.stderr)

        # ── 5. Year-end prices for the Trajetória overlay ──
        # {year: close} — Dec-31 (or closest prior trading day) close.
        result["year_end_prices"] = self._year_end_prices(tk, result.get("annual"))

        # ── 6. Red Flags (server-side accounting consistency checks) ──
        result["red_flags"] = self._red_flags(tk, result.get("annual"))

        return result

    # ── helpers ─────────────────────────────────────────────────────────────

    @staticmethod
    def _year_end_prices(ticker: str, annual_result: dict | None) -> dict[str, float]:
        """Dec-31 (closest prior trading day) close per year label.

        Mirrors skills/cvm/financials/report/overview.py::_fetch_year_end_prices
        (single price_series fetch for the whole year range).
        """
        try:
            periods = (annual_result or {}).get("periods") or []
            years = [str(p.get("period")) for p in periods if p.get("period")]
            if not years:
                return {}
            from skills.cvm.calculations.engines.price import price_series
            series = price_series(
                ticker, f"{min(years)}-01-01", f"{max(years)}-12-31")
            by_year: dict[str, float] = {}
            for point in series or []:
                d = point.get("date") or ""
                if len(d) >= 4 and point.get("close") is not None:
                    by_year[d[:4]] = float(point["close"])
            return {y: by_year[y] for y in years if y in by_year}
        except Exception:
            return {}

    @staticmethod
    def _red_flags(ticker: str, annual_result: dict | None,
                    full_detail: bool = False) -> dict | None:
        """Accounting red flags via build_red_flags_section.

        [WebUI v1.5] Returns {"error": …} on failure (distinct from None =
        nothing to check) so the UI can render "verificação indisponível"
        instead of a false "no red flags" all-clear.

        [v2.0.14] ``full_detail`` — the Red Flags SUBTAB's read (the
        user's ask: "explain eventual warnings"): the summary column
        keeps every warning UNTRUNCATED instead of the 220-char clip
        the Visão Geral compact box rides.

        Fetches the 5 statements in ONE SQL pass (annual, 5 years), reshapes
        them to the dict-keyed accounts shape validate_statement_consistency
        expects, and extracts the check rows for the UI.
        """
        try:
            from skills.cvm.financials.fetchers import _fetch_all_statements_annual
            from skills.cvm.financials.report.analysis import build_red_flags_section

            all_data = _fetch_all_statements_annual(ticker, 1, 5)
            if not isinstance(all_data, dict) or "BPA" not in all_data:
                return None

            def _keyed(grupo: str) -> dict:
                """Reshape accounts list → {codigo: {label, valor_brl}}."""
                src = all_data.get(grupo) or {}
                out_periods = []
                for p in src.get("periods") or []:
                    accounts = {}
                    for a in p.get("accounts") or []:
                        accounts[a.get("codigo", "")] = {
                            "label": a.get("descricao") or a.get("codigo", ""),
                            "valor_brl": a.get("valor_brl"),
                        }
                    out_periods.append({
                        "data_fim_exerc": p.get("data_fim_exerc")
                            or f"{p.get('year')}-12-31",
                        "accounts": accounts,
                    })
                return {"status": src.get("status", "ok"), "periods": out_periods}

            section = build_red_flags_section(
                _keyed("BPA"), _keyed("BPP"), _keyed("DRE"),
                _keyed("DFC_MI"), _keyed("DVA"),
                (annual_result or {}).get("periods") or [],
                full_detail=full_detail,
            )
            rows: list[list[str]] = []
            for sub in section.get("sections") or []:
                rows.extend(sub.get("rows") or [])
            if not rows:
                return None
            return {
                "rows": rows,
                "has_warnings": any("⚠" in str(r[1]) for r in rows if len(r) > 1),
            }
        except Exception as e:
            print(f"[webui] red_flags({ticker}) failed: {e}\n"
                  f"{traceback.format_exc()}", file=sys.stderr)
            return {"error": "verificação indisponível"}

    # ── [v2.0.14] the Red Flags SUBTAB (the user's ask: split the Red
    # Flags Contábeis table out of the Visão Geral + "explain eventual
    # warnings") ────────────────────────────────────────────────────────────

    # Per-check explanations — the "explain eventual warnings" half of
    # the ask. One entry per check label build_red_flags_section emits;
    # the DETALHE column's text itself already carries the numbers —
    # this column carries what the check MEANS and why it can fire.
    _RF_EXPLAIN: tuple[tuple[str, str, str], ...] = (
        ("BPA: 1 = 1.01 + 1.02",
         "O Ativo Total (conta 1) precisa fechar com a soma do Ativo "
         "Circulante (1.01) + Ativo Não Circulante (1.02) — a identidade "
         "estrutural do balanço patrimonial.",
         "Divergência aqui costuma vir de arredondamento de escala "
         "(mil/milhões), reclassificação entre circulante e não "
         "circulante, ou conta sem código na taxonomia da CVM "
         "(2012+). Divergências grandes em geral indicam conta "
         "ausente no exercício — confira o período citado na aba "
         "Demonstrações."),
        ("BPP: 2 = 2.01 + 2.02 + 2.03",
         "O Passivo Total (conta 2) precisa fechar com a soma do "
         "Circulante (2.01) + Não Circulante (2.02) + Resultados de "
         "Exercícios Futuros (2.03).",
         "Mesmas causas do BPA: arredondamento, reclassificação ou "
         "conta sem código. Se o Passivo é maior que a soma, pode "
         "haver subconta nova que a extração ainda não mapeia."),
        ("DRE: 3.03 = 3.01 − 3.02",
         "O Resultado Bruto (3.03) precisa fechar com Receita de "
         "Venda de Bens e Serviços (3.01) menos o Custos (3.02).",
         "A causa mais comum é a RECEITA sinalizada: quando os "
         "abatimentos/deduções são reportados como valores NEGATIVOS "
         "na conta 3.01, a subtração do custo vira soma e a checagem "
         "aponta divergência alta (50%+) — o número da DRE publicada "
         "está correto; a convenção de sinal é que difere. Confira o "
         "sinal da receita no período citado."),
        ("DVA: 7.08 = Σ(7.08.01-04)",
         "A Remuneração de Capitais Próprios da DVA (conta 7.08) "
         "precisa fechar com a soma das subcontas: JCP (7.08.04.01), "
         "Dividendos (7.08.04.02), Lucros Retidos (7.08.04.03).",
         "Empresas que não distribuem provento em algum exercício "
         "deixam a conta total zerada ou com valor residual — a soma "
         "das subcontas não fecha. Divergência pequena = "
         "arredondamento; grande = exercício sem distribuição com "
         "reserva de lucros lançada apenas na conta total."),
        ("ROE: PL positivo (3 últimos anos)",
         "O ROE só tem sentido com Patrimônio Líquido positivo — "
         "PL negativo (passivo a maior) torna o retorno sobre o PL "
         "matematicamente sem interpretação.",
         "PL negativo é o próprio alerta: a empresa consumiu suas "
         "reservas e acumula prejuízos (ou fez recompras acima do "
         "PL). Verifique a trajetória do PL na aba Demonstrações → "
         "BPP e o histórico de lucros na Visão Geral."),
        ("FCO: tendência 3 anos (não-declínio)",
         "O Fluxo de Caixa Operacional (FCO) dos últimos 3 "
         "exercícios precisa não cair ano a ano — lucro contábil "
         "com caixa operacional encolhendo é o clássico alerta de "
         "qualidade dos lucros (receitas reconhecidas sem caixa "
         "correspondente).",
         "FCO caindo 3 anos seguidos pode ser ciclo (setor "
         "descapitalizado), crescimento de estoques/receivables, ou "
         "reconhecimento de receita sem entrada de caixa. Cruze com "
         "a variação do capital de giro na DFC completa antes de "
         "concluir."),
    )

    def red_flags_view(self, ticker: str) -> dict[str, Any]:
        """The Financeiro → Red Flags subtab (the user's ask: the table
        that lived crammed at the bottom of the Visão Geral becomes its
        own tab, with FULL (untruncated) detail + per-check
        explanations — "explain eventual warnings").

        FLAT contract payload (kpis + sections) rendered by the generic
        renderer — the same shape every other subtab rides.
        """
        tk = ticker.upper()

        # ── payload cache (the overview pattern — the checks ride the
        # same 1-SQL-pass + annual metrics) ──
        fp = self._fingerprint(tk)
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(self._NS_RED_FLAGS, tk, fp)
            except Exception:
                cached = None
            if cached is not None:
                note = self._cache_note(cached.pop("_cached_at", None))
                if note:
                    cached["cache_note"] = note
                return cached

        result = self._build_red_flags_view(tk)
        if fp and "_error" not in result:
            try:
                from data_sources import _cache as _dc
                _dc.set_webui_payload(self._NS_RED_FLAGS, tk, fp, result)
            except Exception:
                pass
        return result

    def _build_red_flags_view(self, tk: str) -> dict[str, Any]:
        # The annual metrics feed the ROE/FCO checks (the same fetch the
        # overview's checks ride — one SQL pass, no second source).
        try:
            from skills.cvm.financials.modes.annual import annual
            annual_data = annual(company=tk, periods=5)
            annual_ok = annual_data if annual_data.get("status") == "ok" else None
        except Exception:
            annual_ok = None

        rf = self._red_flags(tk, annual_ok, full_detail=True)

        if rf is None or rf.get("error"):
            return {"status": "ok", "kpis": [], "sections": [{
                "type": "table",
                "title": "Red Flags Contábeis",
                "description": "Verificação indisponível.",
                "columns": ["Verificação", "Status", "Detalhe"],
                "rows": [["—", "—",
                          "Nenhum dado contábil disponível para validação — "
                          "sincronize a fonte CVM (DFP/ITR) e volte."]],
                "formats": {},
            }]}

        rows: list[list[str]] = rf.get("rows") or []
        n_warn = sum(1 for r in rows if len(r) > 1 and "⚠" in str(r[1]))
        n_ok = len(rows) - n_warn

        kpis: list[dict[str, Any]] = [
            {"label": "Verificações", "value": str(len(rows)),
             "tooltip": "Identidades contábeis checadas contra as 5 "
                        "demonstrações dos últimos exercícios (DFP)."},
            {"label": "Com atenção", "value": str(n_warn),
             "tooltip": "Verificações que apontaram divergência acima da "
                        "tolerância de 5% — a tabela abaixo explica cada "
                        "uma."},
            {"label": "OK", "value": str(n_ok),
             "tooltip": "Verificações que fecharam dentro da tolerância "
                        "de 5%."},
        ]

        # The main table — FULL detail (the Visão Geral's compact box
        # clips at 220 chars; here every period's divergence reads in
        # full) + the per-check explanation column ("explain eventual
        # warnings").
        explain = {lbl: (what, why) for lbl, what, why in self._RF_EXPLAIN}
        tbl_rows: list[list[Any]] = []
        for r in rows:
            label, status, detail = (r + ["—"])[:3]
            what, why = explain.get(label, ("", ""))
            tbl_rows.append([
                {"text": label, "tooltip": what} if what else label,
                status,
                {"text": detail, "tooltip": why} if why else detail,
            ])
        sections: list[dict[str, Any]] = [{
            "type": "table",
            "title": "Verificações de Consistência Contábil",
            "description": (
                "Cada verificação compara identidades contábeis (e.g., "
                "Ativo = Circulante + Não Circulante) entre as contas das "
                "demonstrações (DFP, últimos 5 exercícios), com tolerância "
                "de 5%. Passe o mouse sobre a verificação e sobre o detalhe "
                "para ler o que a checagem significa e as causas mais "
                "comuns de uma divergência."
            ),
            "columns": ["Verificação", "Status", "Detalhe (completo)"],
            "rows": tbl_rows,
            "formats": {},
        }]

        # The explanations table — the ask's "explain" made explicit in
        # one place (tooltips carry the same text inline).
        sections.append({
            "type": "table",
            "title": "O que cada verificação significa",
            "description": (
                "O raciocínio por trás de cada checagem e as causas mais "
                "comuns de uma divergência — a maior parte dos alertas "
                "vem de convenção de sinal, reclassificação ou conta sem "
                "código na taxonomia, não de erro contábil."
            ),
            "columns": ["Verificação", "O que confere", "Por que pode divergir"],
            "rows": [[lbl, what, why] for lbl, what, why in self._RF_EXPLAIN],
            "formats": {},
            "collapsed": True,
        })

        return {"status": "ok", "kpis": kpis, "sections": sections}

    # ── statements ──────────────────────────────────────────────────────────

    def statements(self, ticker: str, period: str = "annual",
                   periods: int | None = None) -> dict[str, Any]:
        """All 5 statements (BPA/BPP/DRE/DFC/DVA) in ONE SQL pass.

        [v1.26.1] Payload-cached like overview() (same composite
        fingerprint; the columnar payload only changes with new
        DFP/ITR filings). No cache_note on hits — the Demonstrações
        subtab has no provenance line, the data just arrives fast.

        [v1.3 fix 1] Replaces the per-statement mode calls (bpa/bpp/dre/dfc/dva —
        5 SQL passes, cumulative quarterly values) with the single-fetch
        helpers used by the static dashboard's financials mode:
          - annual    → _fetch_all_statements_annual   (DFP, meses=12)
          - quarterly → _fetch_all_statements_quarterly (ITR+DFP, STANDALONE
                        flows = curr_cum − prev_cum; BPA/BPP snapshots with
                        carry-forward)

        Returns a compact columnar shape — the client switches
        Completo/BPA/BPP/DRE/DFC/DVA views without refetching:
          {
            "ticker", "status": "ok", "period_type",
            "labels": ["2016", ..., "2025"] | ["4T2024", ..., "3T2026"],  # oldest-first [v1.3 fix 4]
            "dates":  ["2016-12-31", ...],
            "statements": {
              "BPA": {"rows": [{"codigo", "label", "section", "values": [...]}]},
              "BPP": {...}, "DRE": {...}, "DFC": {...}, "DVA": {...}
            }
          }

        Args:
          ticker: B3 ticker.
          period: "annual" (default) or "quarterly".
          periods: Number of periods. Default 10 annual / 20 quarterly
                   (matches the static dashboard).
        """
        tk = ticker.upper()
        period = (period or "annual").strip().lower()
        if period not in ("annual", "quarterly"):
            return {"_error": f"período inválido: use 'annual' ou 'quarterly' (recebido: '{period}')"}

        n = periods if periods else (10 if period == "annual" else 20)
        n = max(1, min(int(n), 40))

        # ── [v1.26.1] payload cache ──
        fp = self._fingerprint(tk)
        cache_key = f"{tk}|{period}|{n}"
        if fp:
            try:
                from data_sources import _cache as _dc
                cached = _dc.get_webui_payload(self._NS_STATEMENTS, cache_key, fp)
            except Exception:
                cached = None
            if cached is not None:
                cached.pop("_cached_at", None)
                return cached

        result = self._build_statements(tk, period, n)

        if fp and isinstance(result, dict) and result.get("status") == "ok":
            try:
                from data_sources import _cache as _dc
                _dc.set_webui_payload(self._NS_STATEMENTS, cache_key, fp, result)
            except Exception:
                pass
        return result

    def _build_statements(self, tk: str, period: str,
                          n: int) -> dict[str, Any]:
        """The v1.3 fix 1 statements build (one SQL pass + columnar reshape)."""
        try:
            from skills._base import engine_cache_scope
            from skills.cvm.financials.fetchers import (
                _fetch_all_statements_annual,
                _fetch_all_statements_quarterly,
            )
            with engine_cache_scope():
                if period == "quarterly":
                    data = _fetch_all_statements_quarterly(tk, 1, n)
                else:
                    data = _fetch_all_statements_annual(tk, 1, n)
        except Exception as e:
            print(f"[webui] statements({tk}) failed: {e}\n{traceback.format_exc()}",
                  file=sys.stderr)
            return {"_error": "erro ao carregar demonstrações"}

        if not isinstance(data, dict) or "BPA" not in data:
            err = data.get("error") if isinstance(data, dict) else None
            return {"_error": err or "sem dados de demonstrações"}

        # ── Build the columnar shape from the per-grupo results ──
        from skills.cvm.financials.modes._statement_sections import (
            bpa_section_for, bpp_section_for, dre_section_for,
            dfc_section_for, dva_section_for,
        )

        # 1. Labels + dates from the first grupo with periods (all grupos
        #    share the same period list construction).
        #    NOTE: annual fetchers return NEWEST-FIRST; quarterly fetchers
        #    (_build_quarter_labels) return OLDEST-FIRST. [WebUI v1.3 fix 4]
        #    Normalize BOTH to OLDEST-FIRST — Comparativo Anual and
        #    Comparativo Trimestral tables (and their charts) flow left →
        #    right, oldest period first, matching the Visão Geral trend.
        labels: list[str] = []
        dates: list[str] = []
        for grupo in ("BPA", "BPP", "DRE", "DFC_MI", "DVA"):
            src = data.get(grupo) or {}
            if src.get("status") == "ok" and src.get("periods"):
                for p in src["periods"]:
                    if period == "quarterly":
                        labels.append(str(p.get("period") or ""))
                    else:
                        labels.append(str(p.get("year")
                                          or (p.get("data_fim_exerc") or "")[:4]))
                    dates.append(p.get("data_fim_exerc") or "")
                break

        if not labels:
            return {"_error": "sem períodos disponíveis"}

        # [WebUI v1.3 fix 4] Annual arrives newest-first → flip it. Quarterly
        # already arrives oldest-first → keep as-is. Both end up oldest-first.
        if period == "annual":
            labels.reverse()
            dates.reverse()

        n_cols = len(labels)
        label_to_idx = {lab: i for i, lab in enumerate(labels)}

        def _col_index(p: dict) -> int | None:
            """Column index for a grupo's period, matched BY LABEL (not by
            position — grupos can have diverging period lists, e.g. DVA
            starting later than BPA)."""
            if period == "quarterly":
                key = str(p.get("period") or "")
                return label_to_idx.get(key)
            key = str(p.get("year") or (p.get("data_fim_exerc") or "")[:4])
            return label_to_idx.get(key)

        def _code_sort_key(row: dict) -> tuple:
            """'1.01.02' → (1, 1, 2) — natural numeric account ordering."""
            parts: list[int] = []
            for chunk in str(row.get("codigo", "")).split("."):
                try:
                    parts.append(int(chunk))
                except ValueError:
                    parts.append(9999)
            return tuple(parts)

        # 2. Rows per grupo: {codigo, label, section, values[n_cols]}.
        #    Accounts missing in a given period → None (UI shows "—").
        def _rows(grupo: str, section_fn) -> list[dict]:
            src = data.get(grupo) or {}
            by_code: dict[str, dict] = {}
            for p in src.get("periods") or []:
                col = _col_index(p)
                if col is None:
                    continue
                for a in p.get("accounts") or []:
                    code = a.get("codigo") or ""
                    if not code:
                        continue
                    row = by_code.setdefault(code, {
                        "codigo": code,
                        "label": a.get("descricao") or code,
                        "section": section_fn(code),
                        "values": [None] * n_cols,
                    })
                    if a.get("descricao"):
                        row["label"] = a["descricao"]
                    row["values"][col] = a.get("valor_brl")
            return sorted(by_code.values(), key=_code_sort_key)

        statements = {
            "BPA": {"rows": _rows("BPA", bpa_section_for)},
            "BPP": {"rows": _rows("BPP", bpp_section_for)},
            "DRE": {"rows": _rows("DRE", dre_section_for)},
            "DFC": {"rows": _rows("DFC_MI", dfc_section_for)},
            "DVA": {"rows": _rows("DVA", dva_section_for)},
        }

        return {
            "ticker": tk,
            "status": "ok",
            "period_type": period,
            "labels": labels,
            "dates": dates,
            "statements": statements,
        }
