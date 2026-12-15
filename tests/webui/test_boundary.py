"""tests/webui/test_boundary.py — the spin-off boundary (v1.28.11).

The WebUI will be extracted from the agent repo as a standalone project
(docs/webui/SPINOFF.md — the plan, the port lists, the phases). Three
invariants hold the extraction line while the two repos still share a
trunk:

  1. THE INVENTORY — every import of ``core.*`` / ``data_sources.*`` /
     ``skills.*`` / ``tools.*`` from inside ``webui/`` must belong to
     the frozen ``INVENTORY`` below, which mirrors the inventory tables
     in docs/webui/SPINOFF.md. New coupling = a conscious decision:
     document the module in the plan (what it is, who ports it) and
     add it here — or the suite fails with the exact instruction.
  2. THE SEAM — ``core.*`` and ``tools.*`` may only be imported by
     ``webui/ports.py`` (+ ``webui/app.py``'s gateway mount, the one
     documented spin-off cut line). At the cut, ports.py's import
     lines repoint to the ported copies and nothing else changes.
  3. THE ONE HOME — the shared PT-BR cell formatters live ONLY in
     ``webui/services/_fmt.py``; no service may re-fork them (the
     twins were 7x _fmt_date + 6x _br_month before v1.28.11). The
     documented variants with genuinely different None/input contracts
     are the exceptions, listed in ``VARIANT_FMT_DEFS``.

The inventories are HAND-MAINTAINED (since v1.28.13 the generator
script is retired — a one-shot helper that outlived its paste; the
paste is done, the frozen blocks below are the gate): after an
intentional boundary change, edit the blocks in this file AND mirror
the same change in docs/webui/SPINOFF.md — they are each other's
mirror. The tree walk that printed the paste-ready proposal is one
command away in history, if ever wanted again:

    git show 4bc430e:scripts/regen_boundary_inventory.py

The blocks stay FROZEN in this file on purpose: a self-regenerating
inventory approves its own growth and guards nothing (external
review, agreed) — even a regenerated proposal is only a PROPOSAL,
the paste is the human act.

"""
from __future__ import annotations

import ast
import os
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

# ── the frozen inventory (mirrors docs/webui/SPINOFF.md) ───────────────────
# module -> the webui files that import it (module dots, no .py).
INVENTORY: dict[str, set[str]] = {
    # core — the parts that travel through the seam / the cut line
    "core.atomic_write": {"webui.ports"},
    "core.config": {"webui.ports"},
    # [v2.1.15.5] brazil_now's tzdata-less fallback (the B3 session
    # clock — the LIVE pill's own dot state).
    "core.gateway_backend.routes": {"webui.app"},   # the cut line itself
    # tools — the report formatters, via the seam
    "tools.report_ops.formats": {"webui.ports"},
    # data_sources — ported wholesale at the cut
    # [WebUI 2.0.3] + webui.services.historical — the 4 subtab payloads
    # ride webui_payloads now (the every-visit rebuild fix; the same
    # _cached_payload pattern the valuation/financials tabs use).
    "data_sources": {"webui.services.comparison",
                     "webui.services.correlacao",
                     "webui.services.financials",
                     "webui.services.historical",
                     "webui.services.screener",
                     "webui.services.valuation"},
    # [v2.2.0.9] the root-isolation sweep (G15/G18): proventos' events
    # cache/self-heal keys and home's Painel payload memo signature
    # carry the resolved data root — the ONE chain lives here.
    # [v2.2.0.10] the sweep's continuation — every root-keyed cache
    # joins the chain: company's header memo/inflight, ir_helper's
    # asset-class memo and portfolio_perf's px/CDI/DARF caches.
    "data_sources._base.catalog": {"webui.services.portfolio",
                                    "webui.services.portfolio_provents",
                                    "webui.services.preflight",
                                    "webui.services.proventos",
                                    "webui.services.settings",
                                    "webui.services.home",
                                    # [v2.2.1.0] the Extra tab's own
                                    # root-scoped capabilities memo.
                                    "webui.services.extra",
                                    "webui.services.company",
                                    "webui.services.ir_helper",
                                    "webui.services.portfolio_perf",
                                    # [v2.2.1.2] pages.py's own
                                    # _CAPS_MEMO data-root signature
                                    # (openai — a WEBUI_DATA_ROOT switch
                                    # must re-probe immediately, not
                                    # after the 5-minute TTL).
                                    "webui.routes.pages",
                                    # [v2.2.0.9] the 🏷️ Ticker page's section
                                    # memo rides the same root key (the
                                    # root-isolation sweep's own contract).
                                    "webui.services.tickers"},
    # [v2.2.1.16] NEW — the 📡 Radar de resultados card's ticker→CNPJ
    # resolution (resolve_cnpj: the engine-cache layer's own FCA/bridge
    # resolution, in-process cached). SPINOFF.md's table row needs the
    # docs owner's twin update; the inventory here is the gate.
    "data_sources._cache": {"webui.services.home"},
    "data_sources.b3.api.query_engine": {"webui.services.options"},
    # [v2.2.0.9] the 🏷️ Ticker page's 🔍 Busca pane — the instruments
    # catalog's own connect() (mode=ro, FileNotFoundError when the DB
    # is missing — the same contract the options engine rides).
    # [v2.2.1.0] the Extra tab's own service joined (the non-common
    # instruments per company — the five buckets the tab's subtabs
    # read: stock futures / receipts / rights / warrants / block
    # trading).
    "data_sources.b3.api.catalog": {"webui.services.tickers",
                                    "webui.services.extra"},
    # [v2.1.9] home's b3.api.catalog import left with the demonstrações
    # cards it fed (the proventos pair now reads through
    # ProventosService's own ddm/b3 dividends catalogs — the offline +
    # shared rework of the restored pair).
    "data_sources.b3.cotahist.derivatives_query": {"webui.services.options"},
    "data_sources.b3.cotahist.query_engine": {"webui.services.home",
                                              "webui.services.correlacao",
                                              "webui.services.indexes",
                                              "webui.services.options",
                                              "webui.services.portfolio",
                                              # [v2.2.0.9] the 🏷️ Ticker
                                              # page's category rankings
                                              # + listings (market_snapshot,
                                              # EOD — no live overlay).
                                              "webui.services.tickers",
                                              # [v2.2.1.12] the 💼 Carteira
                                              # (resumo) widget's shared walk
                                              # (portfolio_perf.resumo_report)
                                              # reads daily_closes for the
                                              # mês/ano baselines.
                                              "webui.services.portfolio_perf"},
    # [v2.2.1.0] routes/pages joined — the company tab bar's own
    # capabilities probe (the honest-visibility rule: the Opções link
    # only renders when the cotahist derivatives chain answers for
    # the underlying root).
    # [v2.2.1.10] webui.services.extra joined the consumers — the
    # company Extra 🧮 Termo charts' Cotação series (cotahist.db's
    # à-vista closes per class, market_type 10).
    "data_sources.b3.cotahist.catalog": {"webui.services.correlacao",
                                         "webui.services.portfolio_views",
                                         "webui.routes.pages",
                                         "webui.services.extra"},
    # [v2.2.1.0] webui.services.extra (the Extra tab's RIGHTS subtab
    # reads the subscriptions history) + webui.routes.pages (the
    # Proventos link's own visibility probe) joined the dividends
    # catalog's consumers.
    "data_sources.b3.dividends.catalog": {
                                          "webui.services.dividendos",
                                          "webui.services.extra",
                                          "webui.services.home",
                                          "webui.services.proventos",
                                          "webui.services.screener",
                                          "webui.routes.pages"},
    # [v2.1.14] + webui.services.dividendos (the BDRs subtab's BDRX seed
    # disclosure — roadmap) + webui.routes.sync (the sync status page's
    # live seed line under the b3_dividends row). Both read the OFFLINE
    # seed list only (sync_engine._bdrx_tickers — no network, guarded);
    # the SPINOFF.md table row needs the doc owner's twin update.
    "data_sources.b3.dividends.sync_engine": {"webui.routes.sync",
                                               "webui.services.dividendos",
                                               "webui.services.proventos"},
    "data_sources.b3.index.catalog": {"webui.services.indexes"},
    "data_sources.b3.index.query_engine": {"webui.services.home",
                                            "webui.services.indexes",
                                            "webui.services.portfolio_views"},
    "data_sources.bcb.focus.query_engine": {"webui.services.focus",
                                            "webui.services.macro"},
    "data_sources.bcb.sgs.query_engine": {"webui.services.correlacao",
                                          "webui.services.macro",
                                          "webui.services.portfolio_perf"},
    # [v2.2.0.5] the 🩺 sys:sgs check — transport_status() + the
    # migration calendar constants (read-only; no network at render).
    "data_sources.bcb.sgs.catalog": {"webui.services.preflight"},
    "data_sources.bcb.sgs.fetcher": {"webui.services.preflight"},
    # [v2.1.3] the 📅 demonstrações alert card — the ticker → empresa
    # resolution + the last filed period per DB (the home render
    # reads the ITR/DFP DBs read-only; auto_sync OFF).
    # [v2.1.9] home's consumer left with the demonstrações cards (the
    # restored proventos pair reads through ProventosService only).
    "data_sources.cvm._bridge": {"webui.services.proventos"},
    # [v2.2.1.6] financials joined — the Trajetória Anual price fill
    # reads bridge.db's ticker_map through cvm_db_path (the sibling
    # ticker resolution — same cd_cvm/CNPJ, the rename's old symbol).
    "data_sources.cvm._db": {"webui.services.company",
                             "webui.services.comparison",
                             "webui.services.financials",
                             "webui.services.proventos",
                             "webui.services.screener"},
    "data_sources.cvm.cgvn": {"webui.services.governance"},
    "data_sources.cvm.fre.query_engine": {"webui.services.shareholders"},
    "data_sources.cvm.ipe": {"webui.services.ipe"},
    # [v2.1.13] home.py joined — the Painel's insider cluster-buy card
    # reads the VLMO movements directly (the same query the Insiders
    # tab reads; SPINOFF.md's table updated in step).
    "data_sources.cvm.vlmo.query_engine": {"webui.services.home",
                                           "webui.services.insiders"},
    "data_sources.ddm.acoes.catalog": {"webui.app"},
    "data_sources.ddm.acoes.query_engine": {"webui.services.acoes"},
    # [v2.2.1.0] webui.routes.pages joined (the Proventos visibility
    # probe's DDM-agenda fallback read — a B3-empty ticker with DDM
    # events keeps its tab). [v2.2.1.16] proventos LEFT with the
    # engine unification (the DDM agenda merge moved INTO
    # skills/cvm/calculations/engines/dividends.py — the canonical
    # builder proventos.py delegates to; this service no longer opens
    # the DDM catalog itself).
    "data_sources.ddm.dividends.catalog": {
                                          "webui.services.home",
                                          "webui.routes.pages"},
    "data_sources.ddm.dividends.query_engine": {"webui.services.dividendos"},
    "data_sources.ddm.fluxo.query_engine": {"webui.services.fluxo"},
    "data_sources.ddm.focus.query_engine": {"webui.services.focus"},
    "data_sources.ddm.inflation.query_engine": {"webui.services.home",
                                                "webui.services.inflation",
                                                "webui.services.poupanca"},
    "data_sources.ddm.juros.query_engine": {"webui.services.home",
                                            "webui.services.juros",
                                            "webui.services.portfolio_perf",
                                            "webui.services.poupanca"},
    "data_sources.ddm.poupanca.query_engine": {"webui.services.home",
                                                "webui.services.poupanca"},
    # [v2.0.18] the LIVE index/crypto chain (Yahoo → Stooq → brapi) —
    # the 📈 KPIs macro indices row reads it on every home payload.
    # [v2.1.15] the FX pair keys join home (the USD/BRL + EUR/BRL
    # live-first KPI cards) and the B3 overlay + intraday series join
    # the carteira (the live Valor Hoje + the 📅 Diário walk).
    "data_sources.quotes.live": {"webui.services.home",
                                 "webui.services.macro",
                                 "webui.services.portfolio",
                                 "webui.services.portfolio_perf"},
    # skills — ported wholesale at the cut
    "skills._base": {"webui.services.backtest", "webui.services.company",
                     "webui.services.comparison",
                     "webui.services.financials",
                     "webui.services.historical",
                     # [v2.0.19] portfolio joins (the ⭐ fundamentals map
                     # wraps vs._ratios in engine_cache_scope).
                     "webui.services.portfolio",
                     "webui.services.screener",
                     "webui.services.valuation"},
    # [v2.0.10] freshness.py joins (the UTC→local sync stamp reads
    # _parse_sync_ts from the house parser).
    # [v2.1.15.7] routes/sync.py joins (the Último Sync column formats
    # through the same parser — one clock for staleness and display).
    "skills._base.sync_guard": {"webui.services.freshness",
                                "webui.services.preflight",
                                "webui.services.sync",
                                "webui.routes.sync"},
    "skills._colors.divyield": {"webui.services.comparison",
                               "webui.services.historical",
                               # [v2.0.19] the YOC 12m / DY 12m chips
                               # (portfolio.py's helper + the provents
                               # table's DY column).
                               "webui.services.portfolio",
                               "webui.services.portfolio_provents"},
    "skills._colors.dpa": {"webui.services.comparison",
                           "webui.services.dividendos",
                           # [v2.0.20] the ⭐ fundamentals DPA column's
                           # ladder chip (portfolio._fund_chip).
                           "webui.services.portfolio",
                           # [v2.1.11] the proventos widgets' DPA chips
                           # (home._prov_dpa) + the 📅 Próximos
                           # pagamentos DPA column (portfolio_provents).
                           "webui.services.home",
                           "webui.services.portfolio_provents",
                           "webui.services.proventos",
                           "webui.services.valuation"},
    "skills._colors.eventos": {"webui.services.proventos"},
    # [WebUI 2.0.2] The margins ladder (the user's upload/Margem-bruta-
    # liquida-ebit-ebitda.png sheet): the comparison grid's Marg. rows +
    # the screener's my/med cells ride it via _RANGE_ROWS (comparison's
    # import), and the financials Margens (TTM) chips ride it directly.
    # [WebUI 2.0.4] + webui.services.historical — the Tendência tables'
    # Atual cells (margens + crescimento rows).
    "skills._colors.margins": {"webui.services.comparison",
                                "webui.services.financials",
                                "webui.services.historical",
                                # [v2.0.20] the ⭐ Marg. Líq./EBITDA chips.
                                "webui.services.portfolio"},
    # [WebUI 2.0.3] The multiples family ladders (the five uploaded
    # sheets: pl-psr · p_vp family · vpa+EBIT/EBITDA family ·
    # dl_ebit-dl_ebitda · lpa): the comparison grid's P/L · PSR · P/VPA ·
    # P/EBIT · EV/EBITDA · Dívida Líq./EBITDA rows ride them via
    # _RANGE_ROWS (comparison's import), and the valuation all-metrics
    # rows ride the key router directly.
    # [WebUI 2.0.4] + webui.services.historical — the Tendência tables'
    # Atual cells (P/L · P/VPA · EV/EBITDA · Dív. Líq./EBITDA ·
    # crescimento rows).
    "skills._colors.multiples": {"webui.services.comparison",
                                  "webui.services.historical",
                                  # [v2.0.20] the ⭐ P/L · P/VP · VPA ·
                                  # DL/EBITDA · LPA chips.
                                  "webui.services.portfolio",
                                  "webui.services.valuation"},
    # [WebUI 2.0.4] The liquidity ladder (upload/liquidez corrente-
    # liquide imediata.png — the 4-band sheet covering Corrente +
    # Seca + Imediata): the all-metrics Liquidez rows ride it directly.
    "skills._colors.liquidity": {"webui.services.portfolio",
                                  "webui.services.valuation"},
    # [WebUI 2.0.5] The leverage + market-risk family (Dívida/PL ·
    # FCO/Dívida · Multiplicador · Cobertura de Juros + COE · Beta —
    # the fundamentos Alavancagem round + the histórico Tendência/
    # all_metrics rows).
    "skills._colors.leverage": {"webui.services.historical",
                                "webui.services.valuation"},
    # [WebUI 2.0.5] The efficiency family (the Giros + CapEx/Receita —
    # the Índices de Eficiência round + the histórico Tendência/
    # all_metrics rows).
    "skills._colors.efficiency": {"webui.services.historical",
                                  "webui.services.valuation"},
    # [WebUI v2.0.7] The MACRO family ladders — the two uploaded
    # inflation sheets (mes + acumulado 12m; every 12m edge exactly 12x
    # the monthly one) on the Inflação family's every surface + the
    # poupança overview's IPCA cells + the Painel macro cards.
    "skills._colors.inflation": {"webui.services.home",
                                 "webui.services.inflation",
                                 # [v2.0.14] the macro page's own KPIs
                                 # (the user's ask: the schemes reached
                                 # the Macro page + its subtabs).
                                 "webui.services.macro",
                                 "webui.services.poupanca"},
    # [WebUI v2.0.7] The juros stance ladder (the accumulated sheet's
    # edges reading rate levels — blues the 2020-21 trough, greens the
    # neutral corridor, reds the double-digit cycles) on the Juros
    # family's every surface + the Painel macro cards.
    "skills._colors.juros": {"webui.services.home",
                              # [v2.0.14] the macro page's own KPIs.
                              "webui.services.juros",
                              "webui.services.macro"},
    # [WebUI v2.0.7] The poupança own monotonic-up scheme (yield is
    # income — higher is better, the opposite read of the inflation
    # scales) on the Poupança family's every surface + the Painel.
    "skills._colors.poupanca": {"webui.services.home",
                                "webui.services.poupanca"},
    # [WebUI v2.0.13] The TR own yield ladder (the user's ask: a color
    # scheme for the TR + 4 decimals — it is the poupança formula's own
    # base, so it wears the same monotonic-up reading) on the Painel's
    # TR card + the Macro page's Indicadores Atuais row + the Juros tab.
    "skills._colors.tr": {"webui.services.home",
                          "webui.services.macro"},
    # [v2.1.7] + portfolio_provents — the 🌱 Sustentabilidade Payout
    # column wears the payout ladder chip (the user's own sheets scheme).
    "skills._colors.payout": {"webui.services.comparison",
                               "webui.services.portfolio_provents"},
    "skills._colors.price": {"webui.adapters.contract",
                             "webui.services.acoes"},
    # [WebUI 2.0.1] + webui.services.financials — the Margens (TTM)
    # ROE/ROA/ROIC chips (the user's ask; the profitability ladder the
    # comparison grid + the valuation Retornos grid already wear).
    # [WebUI 2.0.4] + webui.services.historical — the Tendência tables'
    # Atual cells (ROE · ROIC · ROA rows).
    "skills._colors.profitability": {"webui.services.comparison",
                                     "webui.services.financials",
                                     "webui.services.historical",
                                     # [v2.0.20] the ⭐ ROE/ROA/ROIC chips.
                                     "webui.services.portfolio",
                                     "webui.services.valuation"},
    "skills._colors.proventos": {"webui.services.dividendos",
                                 "webui.services.portfolio_provents",
                                 "webui.services.proventos"},
    # [v2.2.0.10] tickers joined (the Busca vocab palette — the user's
    # ask: the MktNm/Categoria/Segmento colors ride the dropdowns and
    # the results table).
    # [v2.2.1.1] extra joined (the Extra tables' Segmento/Mercado/ISIN
    # vocabulary pills — the user's "apply color scheme" ask).
    "skills._colors.vocab": {"webui.services.acoes",
                             "webui.services.dividendos",
                             "webui.services.extra",
                             "webui.services.indexes",
                             "webui.services.insiders",
                             "webui.services.tickers"},
    # [v2.0.9] The freshness round: home + the three DDM families
    # read get_freshness() for the inline 🛰️ lines.
    # [v2.0.10] freshness.py itself joins (the per-subtab lines read
    # _parse_sync_ts through skills._base.sync_guard for the UTC→local
    # stamp conversion).
    # [v2.1.14] + the four Mercado families that got their own 🛰️ line
    # (deepseek/openai freshness round — fluxo, focus, ações, dividendos
    # join juros/inflação/poupança's overview payloads).
    "skills._freshness": {"webui.services.acoes",
                          "webui.services.dividendos",
                          "webui.services.fluxo",
                          "webui.services.focus",
                          "webui.services.historical", "webui.services.home",
                          # [v2.1.15] mistral F2 — the Índices freshness
                          # line (the 8th and last Mercado family)
                          "webui.services.indexes",
                          "webui.services.inflation",
                          "webui.services.juros",
                          # [v2.1.13.1] the macro freshness line (mistral
                          # F4 — every subtab payload now carries it)
                          "webui.services.macro",
                          "webui.services.poupanca",
                          "webui.services.preflight",
                          "webui.services.sync"},
    "skills.b3.index.helpers": {"webui.services.home",
                                "webui.services.indexes"},
    "skills.b3.options.helpers": {"webui.services.options"},
    "skills.b3.options.modes.dashboard": {"webui.services.options"},
    # [v2.0.10] portfolio.py joins (the ➕ Transação price lookup and
    # the 🔁 recurrence market price read ohlcv_series).
    "skills.b3.price.engines": {"webui.services.portfolio",
                                "webui.services.price"},
    "skills.cvm._shared_report.company_header": {"webui.services.company",
                                                 "webui.services.portfolio"},
    "skills.cvm._shared_report.tooltips": {"webui.services.historical",
                                           "webui.services.valuation"},
    "skills.cvm.backtest.helpers": {"webui.services.backtest"},
    # [v2.2.1.16] company LEFT with the ratios unification (the roadmap's
    # item 3): CompanyService.ratios routes through the valuation ratios
    # MODE now (the same snapshot basis the Valuation tab rides) — the
    # raw compute_all_ratios import is retired with the bypass it fed.
    "skills.cvm.calculations._registry": {"webui.services.financials",
                                          "webui.services.historical",
                                          "webui.services.valuation"},
    "skills.cvm.calculations.engines.dre.earnings":
        {"webui.services.proventos"},
    # [v2.2.1.16] THE PROVENTOS × DPA UNIFICATION (the roadmap's P1 —
    # a CONSCIOUS new coupling, the process this inventory exists to
    # record): proventos.py delegates its event pipeline to the
    # dividends engine's ONE canonical normalizer
    # (build_canonical_events — the model + TTM basis the engine's
    # docstring owns; the Proventos tab, the Valuation DPA/DY and the
    # Carteira's credit read the SAME events the SAME way).
    "skills.cvm.calculations.engines.dividends":
        {"webui.services.proventos"},
    "skills.cvm.calculations.engines.price":
        {"webui.services.backtest", "webui.services.company",
         "webui.services.comparison", "webui.services.financials",
         "webui.services.portfolio_perf", "webui.services.proventos",
         "webui.services.screener"},
    "skills.cvm.calculations.engines.shares": {"webui.services.proventos"},
    "skills.cvm.calculations.metrics.altman_z": {"webui.services.historical"},
    "skills.cvm.calculations.metrics.dupont": {"webui.services.historical"},
    # [v2.1.7] + financials — the WACC what-if card's pre-fill reads
    # the registry's own component history.
    "skills.cvm.calculations.metrics.wacc": {"webui.services.financials",
                                             "webui.services.historical"},
    "skills.cvm.comparison.fetchers": {"webui.services.comparison",
                                       "webui.services.screener"},
    "skills.cvm.comparison.helpers": {"webui.services.comparison"},
    "skills.cvm.dividends.modes.annual": {"webui.services.proventos"},
    "skills.cvm.dividends.modes.summary": {"webui.services.comparison"},
    # [v2.2.1.16] + webui.services.home — the 📡 Radar de resultados
    # card (the painel roadmap item): the two latest ANNUAL DFP periods
    # per held ticker (the ONE _build_annual_summary pass the radar's
    # own seam reads — SPINOFF.md's table row needs the docs owner's
    # twin update; the inventory here is the gate that failed without
    # it).
    "skills.cvm.financials.fetchers": {"webui.services.financials",
                                        "webui.services.home"},
    "skills.cvm.financials.modes._statement_sections":
        {"webui.services.financials"},
    "skills.cvm.financials.modes.annual": {"webui.services.financials",
                                           "webui.services.valuation"},
    # [v2.1.7] the DVA per-exercise payout table (the Financeiro
    # review pick) — the same statement-mode family the service
    # already reads.
    "skills.cvm.financials.modes.dva": {"webui.services.financials"},
    "skills.cvm.financials.modes.quarterly": {"webui.services.comparison",
                                             "webui.services.financials"},
    "skills.cvm.financials.modes.summary": {"webui.services.comparison"},
    "skills.cvm.financials.modes.ttm": {"webui.services.financials",
                                            "webui.services.portfolio"},
    "skills.cvm.financials.report.analysis": {"webui.services.financials"},
    "skills.cvm.historical.helpers": {"webui.services.historical"},
    "skills.cvm.historical.modes.summary": {"webui.services.historical"},
    "skills.cvm.historical.report": {"webui.services.historical"},
    "skills.cvm.shareholders.modes.equity_structure":
        {"webui.services.shareholders"},
    # [v2.2.1.16] + webui.services.company — the ratios UNIFICATION
    # (the roadmap's item 3): CompanyService.ratios routes through the
    # ratios MODE now (the same snapshot basis the Valuation tab rides;
    # the raw compute_all_ratios bypass is retired).
    "skills.cvm.valuation.modes.ratios": {"webui.services.comparison",
                                          "webui.services.valuation",
                                          "webui.services.company"},
    "skills.cvm.valuation.report": {"webui.services.valuation"},
    "skills.cvm.valuation.report._helpers": {"webui.services.valuation"},
    "skills.cvm.valuation.report.efficiency": {"webui.services.valuation"},
    "skills.cvm.valuation.report.history_charts":
        {"webui.services.valuation"},
    "skills.cvm.valuation.report.intrinsic": {"webui.services.valuation"},
    "skills.cvm.valuation.report.liquidity": {"webui.services.valuation"},
    "skills.cvm.valuation.report.multiples": {"webui.services.valuation"},
    "skills.cvm.valuation.report.overview": {"webui.services.valuation"},
    "skills.cvm.valuation.report.profitability":
        {"webui.services.valuation"},
    "skills.ddm.acoes.helpers": {"webui.services.acoes"},
    "skills.ddm.dividends.helpers": {"webui.services.dividendos",
                                     "webui.services.home",
                                     # [v2.2.0.9] the 🏷️ Ticker page's BDR
                                     # universe cut (the shared suffix
                                     # predicate — home.py's own rule).
                                     "webui.services.tickers"},
    "skills.ddm.fluxo.helpers": {"webui.services.fluxo"},
    "skills.ddm.focus.helpers": {"webui.services.focus"},
    "skills.ddm.inflation.helpers": {"webui.services.inflation",
                                     "webui.services.poupanca"},
    "skills.ddm.juros.helpers": {"webui.services.juros"},
    # [v2.0.10] skills.ddm.juros.history is GONE — it never existed (the
    # CDI fallback's import was a latent v2.0.9 bug this round fixed);
    # portfolio_perf reads data_sources.ddm.juros.query_engine now (its
    # inventory row below gains the consumer).
    "skills.ddm.poupanca.helpers": {"webui.services.poupanca"},
}

# The ONE module allowed to import core.*/tools.* (+ app.py's gateway
# mount — the spin-off cut line itself, see webui/app.py).
SEAM_MODULE = "webui.ports"
CUT_LINE_MODULE = "webui.app"
CUT_LINE_IMPORT = "core.gateway_backend.routes"

# [v1.28.12] DYNAMIC import surface — module paths reached at runtime
# through importlib.import_module()/__import__ STRING CONSTANTS. The AST
# import walk can't see these (external reviews flagged the hole: a
# naive grep/AST-only guard passes while sync.py reaches whole engines
# through a dict of dotted paths). Same discipline as INVENTORY: a new
# dynamically-reached module is a conscious decision — document it in
# docs/webui/SPINOFF.md and add the row here.
DYNAMIC_INVENTORY: dict[str, set[str]] = {
    "data_sources.b3.dividends.sync_engine": {"webui.services.sync"},
    "data_sources.cvm.bridge.sync_engine": {"webui.services.sync"},
}

# [v1.28.12] Dynamic PREFIX loads — f-string imports (f"skills._colors.
# {module}"): ANY module under the root can load. The root must be a
# wholesale-moving subtree (SPINOFF.md §4.4) and the loader is pinned.
DYNAMIC_PREFIX_INVENTORY: dict[str, set[str]] = {
    "skills._colors": {"webui.services.proventos"},
}

# The shared cell formatters with ONE home: webui/services/_fmt.py.
FMT_HOME = "webui.services._fmt"
FMT_NAMES = {"fmt_date", "br_month", "pct", "brl2", "brl4"}

# Documented variants with genuinely different None/input contracts
# (see _fmt.py's docstring — unifying them is a decision, not a dedup):
# (module, def name) -> why it stays its own function.
VARIANT_FMT_DEFS: dict[tuple[str, str], str] = {
    ("webui.services.proventos", "_fmt_date"):
        "None → '-' (a value placeholder, not a passthrough)",
    ("webui.services.portfolio_perf", "_pct"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
    ("webui.services.governance", "_pct"):
        "takes a FRACTION (0.8889 → '88,89%')",
    ("webui.services.shareholders", "_pct"):
        "takes an already-percent number (fmt_pct already_percent=True)",
    ("webui.services.portfolio_views", "_pct_br"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
    ("webui.services.portfolio_provents", "_pct_br"):
        "None-PRESERVING percent (the chip pipeline's no-value contract)",
}


# ── the walk ────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _webui_py_files() -> tuple[tuple[str, str, ast.Module], ...]:
    """(module dots, path, tree) for every .py under webui/ — the code
    files only (no static/templates/locales/themes/vendor bytecode).
    Cached: the suite never mutates sources mid-run (93 walks of the
    package would otherwise re-parse the same ~60 files each time)."""
    out = []
    for dirpath, dirnames, filenames in os.walk("webui"):
        dirnames[:] = [d for d in dirnames
                       if d not in ("__pycache__", "static", "templates",
                                    "locales", "themes")]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            mod = path[:-3].replace(os.sep, ".")
            with open(path, encoding="utf-8-sig") as _fh:
                tree = ast.parse(_fh.read())
            out.append((mod, path, tree))
    return tuple(out)


@lru_cache(maxsize=1)
def _external_imports() -> dict[str, set[str]]:
    """module -> set of webui files importing it (the inventory walk)."""
    used: dict[str, set[str]] = {}
    for mod, _path, tree in _webui_py_files():
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif (isinstance(node, ast.ImportFrom) and node.level == 0
                  and node.module):
                mods = [node.module]
            for m in mods:
                if m.split(".")[0] in ("core", "data_sources", "skills",
                                       "tools"):
                    used.setdefault(m, set()).add(mod)
    return used


# ── 1. the inventory ────────────────────────────────────────────────────────
def test_external_imports_are_all_in_the_inventory():
    """Every core/data_sources/skills/tools import from webui/ is one of
    the frozen, documented modules — the moving surface at the spin-off
    cut is always known. New coupling is a CONSCIOUS decision: document
    the module in docs/webui/SPINOFF.md and add it to INVENTORY."""
    used = _external_imports()
    unknown: list[str] = []
    for module, importers in sorted(used.items()):
        if module not in INVENTORY:
            for f in sorted(importers):
                unknown.append(f"{f} imports {module}")
    assert not unknown, (
        "New external coupling outside the spin-off inventory:\n  "
        + "\n  ".join(unknown)
        + "\nDocument the module in docs/webui/SPINOFF.md (what it is, "
          "who ports it at the cut) and add it to INVENTORY in "
          "tests/webui/test_boundary.py — or import it through "
          "webui/ports.py when it is core.*/tools.*.")


@pytest.mark.parametrize("module", sorted(INVENTORY))
def test_inventory_module_is_still_imported(module):
    """The reverse side: every INVENTORY row is live — deleted modules
    leave the plan stale (the inventory mirrors reality both ways)."""
    used = _external_imports()
    assert module in used, (
        f"{module} is in the spin-off inventory but nothing imports it "
        f"anymore — update INVENTORY and docs/webui/SPINOFF.md.")


def test_inventory_consumers_match_reality():
    """The consumer sets mirror reality exactly (a service renamed or a
    new consumer of an existing module updates the plan, not just the
    code)."""
    used = _external_imports()
    for module in sorted(INVENTORY):
        expected = INVENTORY[module]
        actual = used.get(module, set())
        assert expected == actual, (
            f"{module}: inventory says {sorted(expected)}, "
            f"code says {sorted(actual)} — keep "
            f"docs/webui/SPINOFF.md and INVENTORY in sync.")


# ── 2. the seam ─────────────────────────────────────────────────────────────
def test_core_and_tools_only_through_the_seam():
    """core.*/tools.* imports live ONLY in webui/ports.py (+ app.py's
    gateway mount — the spin-off cut line). At the cut, ports.py's
    import lines repoint to the ported copies and nothing else
    changes."""
    used = _external_imports()
    for module in sorted(used):
        if module.split(".")[0] not in ("core", "tools"):
            continue
        for importer in sorted(used[module]):
            if importer == SEAM_MODULE:
                continue
            if importer == CUT_LINE_MODULE and module == CUT_LINE_IMPORT:
                continue
            pytest.fail(
                f"{importer} imports {module} directly — core.*/tools.* "
                f"must flow through webui/ports.py (the spin-off seam). "
                f"app.py's {CUT_LINE_IMPORT} is the one documented "
                f"exception (the cut line itself).")


def test_the_seam_exports_its_surface():
    """webui/ports.py re-exports exactly the documented surface — a new
    core/tools name needs a line here, where the cut will find it."""
    import webui.ports as ports
    for name in ("apply_fmt", "atomic_write", "cfg", "fmt_brl",
                 "fmt_int", "fmt_num", "fmt_pct"):
        assert hasattr(ports, name), f"ports.{name} missing"


# ── 3. the one home ────────────────────────────────────────────────────────
def test_the_shared_cell_formatters_have_one_home():
    """fmt_date/br_month/pct/brl2/brl4 are defined ONLY in
    webui/services/_fmt.py — no service may re-fork them (the twins
    were 7x _fmt_date + 6x _br_month before v1.28.11). The documented
    variants with different None/input contracts are the exceptions."""
    forks: list[str] = []
    for mod, _path, tree in _webui_py_files():
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            name = node.name.lstrip("_")
            if name not in FMT_NAMES or mod == FMT_HOME:
                continue
            if (mod, node.name) in VARIANT_FMT_DEFS:
                continue
            forks.append(f"{mod} defines {node.name}()")
    assert not forks, (
        "Re-forked cell formatters (ONE home: webui/services/_fmt.py):\n  "
        + "\n  ".join(forks)
        + "\nImport the alias from _fmt (from webui.services._fmt import "
          "fmt_date as _fmt_date) — or, if the contract genuinely "
          "differs, give it a distinct name and document it in _fmt.py's "
          "variant list + VARIANT_FMT_DEFS.")


def test_the_fmt_home_imports_only_the_seam():
    """_fmt.py's only import outside webui is the seam — at the cut it
    travels with the package and repoints in one place."""
    import webui.services._fmt as fmt
    assert fmt.fmt_date("2026-12-31") == "31/12/2026"
    assert fmt.fmt_date("-") == "-"
    assert fmt.br_month("2026-06") == "jun/2026"
    assert fmt.br_month("2026-13") == "2026-13"
    assert fmt.pct(12.7989) == "12,80%"
    assert fmt.pct(None) == "-"
    assert fmt.brl2(1621.0) == "R$ 1.621,00"
    assert fmt.brl4(5.8889) == "R$ 5,8889"


# ── 4. the dynamic surface (v1.28.12 — the reviews' proven hole) ────────────
_ROOT_RE = None  # compiled lazily (module import must stay side-effect free)


def _root_path_re():
    """^(core|tools|skills|data_sources) followed by dotted segments —
    a module path (or a prefix, when it ends with a trailing dot)."""
    global _ROOT_RE
    import re
    if _ROOT_RE is None:
        _ROOT_RE = re.compile(
            r"^(core|tools|skills|data_sources)(?:\.[A-Za-z_][A-Za-z0-9_]*)"
            r"(?:\.[A-Za-z_][A-Za-z0-9_]*)*\.?$")
    return _ROOT_RE


def _docstring_nodes(tree: ast.Module) -> set[int]:
    """The Constant nodes that are docstrings (module/class/function
    first-statements) — prose that MENTIONS module paths, not loads."""
    skip: set[int] = set()

    def _first_const(body):
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            skip.add(id(body[0].value))
    _first_const(tree.body)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            _first_const(node.body)
    return skip


def _module_path_strings(tree: ast.Module) -> set[str]:
    """Every string CONSTANT (joined f-string parts included) that looks
    like a module path into the four external roots — docstrings out."""
    skip = _docstring_nodes(tree)
    out: set[str] = set()
    for node in ast.walk(tree):
        parts: list[str] = []
        if isinstance(node, ast.JoinedStr):
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in skip:
                continue
            parts.append(node.value)
        for s in parts:
            if _root_path_re().match(s):
                out.add(s)
    return out


def test_dynamic_import_strings_are_in_the_inventory():
    """importlib.import_module('data_sources...') and f-string prefix
    loads are INVISIBLE to the import walk — this scan catches them:
    every root-prefixed module-path string must be a row of INVENTORY /
    DYNAMIC_INVENTORY (exact) or DYNAMIC_PREFIX_INVENTORY (a trailing
    dot). sync.py's _BULK_SYNC dict and proventos' _colors f-string are
    the live cases."""
    for mod, _path, tree in _webui_py_files():
        for s in _module_path_strings(tree):
            if s.endswith("."):
                root = s.rstrip(".")
                ok = (mod in DYNAMIC_PREFIX_INVENTORY.get(root, set()))
                assert ok, (
                    f"{mod} builds dynamic import prefix '{root}.*' — "
                    f"document it in docs/webui/SPINOFF.md and add the "
                    f"row to DYNAMIC_PREFIX_INVENTORY.")
            else:
                allowed = (INVENTORY.get(s, set())
                           | DYNAMIC_INVENTORY.get(s, set()))
                assert mod in allowed, (
                    f"{mod} reaches {s} dynamically (a string module "
                    f"path) — import it statically through the inventory,"
                    f" or document it and add the row to DYNAMIC_INVENTORY.")


def test_the_dynamic_rows_are_live():
    """The reverse side: every DYNAMIC row is really used (no stale
    rows — the same both-ways mirror INVENTORY has)."""
    found: dict[str, set[str]] = {}
    prefixes: dict[str, set[str]] = {}
    for mod, _path, tree in _webui_py_files():
        for s in _module_path_strings(tree):
            if s.endswith("."):
                prefixes.setdefault(s.rstrip("."), set()).add(mod)
            else:
                found.setdefault(s, set()).add(mod)
    for module, consumers in DYNAMIC_INVENTORY.items():
        actual = found.get(module, set()) & consumers
        assert actual == consumers, (
            f"DYNAMIC_INVENTORY row {module}: expected consumers "
            f"{sorted(consumers)}, strings found in {sorted(actual)} — "
            f"keep the plan and the guard in sync.")
    for root, consumers in DYNAMIC_PREFIX_INVENTORY.items():
        actual = prefixes.get(root, set()) & consumers
        assert actual == consumers, (
            f"DYNAMIC_PREFIX_INVENTORY row {root}: expected consumers "
            f"{sorted(consumers)}, prefix strings found in "
            f"{sorted(actual)} — keep the plan and the guard in sync.")


# ── 5. the inverse rule (v1.28.12 — SPINOFF principle 1, now enforced) ──────
def test_no_agent_tree_imports_webui():
    """SPINOFF.md principle 1: the dependency is ONE-WAY — nothing in
    core/, tools/, skills/, data_sources/ may import webui.* (static or
    dynamic), or the agent repo takes a hidden dependency on the tree
    that leaves at the cut (external review: 'the cut must not leave
    the agent depending on the UI')."""
    import re
    webui_path = re.compile(
        r"^webui(?:\.[A-Za-z_][A-Za-z0-9_]*)+\.?$")
    offenders: list[str] = []
    for pkg in ("core", "tools", "skills", "data_sources"):
        root = os.path.join(".", pkg)
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fn in sorted(filenames):
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dirpath, fn)
                rel = path[:-3].replace(os.sep, ".")
                with open(path, encoding="utf-8-sig") as _fh:
                    tree = ast.parse(_fh.read())
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    elif (isinstance(node, ast.ImportFrom)
                          and node.module):
                        names = [node.module]
                    else:
                        continue
                    for m in names:
                        if m == "webui" or m.startswith("webui."):
                            offenders.append(f"{rel} imports {m}")
                # dynamic strings too — importlib paths ride the same rule
                # (docstrings are prose, not loads: _docstring_nodes out)
                skip = _docstring_nodes(tree)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) \
                            and isinstance(node.value, str) \
                            and id(node) not in skip \
                            and webui_path.match(node.value):
                        offenders.append(
                            f"{rel} builds dynamic path {node.value}")
    assert not offenders, (
        "The agent trees depend on webui (one-way rule broken — "
        "SPINOFF.md principle 1):\n  " + "\n  ".join(offenders))


# ═══ [v2.2.2.3] THE PHASE-0.5 CLOSURE AUDIT — the RECURSIVE closure ════
# SPINOFF.md §14's freeze instrument: scripts/spinoff_closure_audit.py
# walks the moving trees + the launcher + the §4.7 compat chain AND,
# since openai F1+F2, every repo module they import (relative imports
# resolved, computed dynamic-import callsites classified — never
# trusted) and emits docs/webui/spinoff-closure-v2.2.2.3.json. The
# frozen numbers below are the Phase 0.5 snapshot — a change here
# means the moving surface moved: DECIDE it (update the manifest +
# SPINOFF.md §14 with the reasoning, or revert the edge).

import json as _json
import subprocess as _subprocess
import sys as _sys

_FROZEN_CLOSURE = {
    "modules": 864,          # the closed walk: 580 moving + 284 agent-root
    "moving_modules": 580,
    "agent_root_modules": 284,
    # the DIRECT moving→agent edges the compat-package decisions must
    # answer (§4.7's table — the v2.2.2.3 audit's better ImportFrom
    # handling surfaced the gateway routes' seven SUBMODULES and
    # tools.report_ops.html, which the v2.2.2.2 walk had collapsed
    # into their parents; the compat chain's own config_backend.* +
    # tracer_engine deps ride summary.compat_chain_agent now)
    "agent_only": {
        "core.atomic_write", "core.br_validator", "core.config",
        "core.db_wal", "core.gateway_backend.routes",
        "core.gateway_backend.routes.chat",
        "core.gateway_backend.routes.health",
        "core.gateway_backend.routes.metrics",
        "core.gateway_backend.routes.reports",
        "core.gateway_backend.routes.tasks",
        "core.gateway_backend.routes.traces",
        "core.gateway_backend.routes.websocket",
        "core.tracer", "registry",
        "tools.browser_ops.factory", "tools.browser_ops.loop",
        "tools.browser_ops.state", "tools.report_ops",
        "tools.report_ops.formats", "tools.report_ops.html",
    },
    # requirements-webui.txt's source of truth (top-level only): the
    # SPINOFF RUNTIME set — the moving trees' own imports ∪ the compat
    # chain's (dotenv + pydantic are core.config's, the v2.2.2.2 audit
    # counted them as moving-tree imports by walking the chain as a
    # target)
    "third_party": {
        "dotenv", "fastapi", "httpx", "markupsafe", "openpyxl",
        "pdfplumber", "pydantic", "pypdf", "requests", "starlette",
        "uvicorn",
    },
    # openai F2 — the computed dynamic-import call sites (the plugin
    # loaders): flagged, NEVER trusted as safe; a new one must be
    # eyeballed before the manifest re-freezes
    "computed_dynamic_imports": 21,
}


class TestTheV2223ClosureAudit:
    """The audit script runs clean and the frozen manifest matches the
    moving surface as it stands (the numbers change → the surface
    moved → DECIDE, then re-freeze)."""

    def _run(self) -> dict:
        script = REPO / "scripts" / "spinoff_closure_audit.py"
        assert script.exists(), "the Phase 0.5 instrument must ship"
        r = _subprocess.run(
            [_sys.executable, str(script), "--json", _NULL],
            capture_output=True, text=True, timeout=300,
            cwd=str(REPO))
        assert r.returncode == 0, r.stderr[-600:]
        return _json.loads(Path(_NULL).read_text(encoding="utf-8"))

    def test_the_frozen_manifest_matches_the_surface(self, tmp_path):
        globals()["_NULL"] = str(tmp_path / "closure.json")
        try:
            blob = self._run()
        finally:
            globals().pop("_NULL", None)
        summ = blob["summary"]
        assert summ["modules"] == _FROZEN_CLOSURE["modules"]
        assert summ["moving_modules"] == _FROZEN_CLOSURE["moving_modules"]
        assert (len(summ["agent_root_modules"])
                == _FROZEN_CLOSURE["agent_root_modules"])
        # the distinct-edge set is pinned EXACTLY (the compat-package
        # decisions stand on it)
        assert set(summ["agent_only_modules"]) == \
            _FROZEN_CLOSURE["agent_only"]
        third = {m.split(".")[0] for m in summ["third_party"]}
        assert third == _FROZEN_CLOSURE["third_party"], (
            "the spin-off runtime third-party set moved — requirements-"
            "webui.txt AND SPINOFF.md §14 must move with it")
        # openai F2 — every computed dynamic-import call site is
        # classified and pinned (a new loader joins the list loudly,
        # never silently safe)
        assert len(summ["computed_dynamic_imports"]) == \
            _FROZEN_CLOSURE["computed_dynamic_imports"]
        assert summ["unresolved_imports"] == []
        # no parse errors, and the launcher IS walked (the first audit
        # run silently skipped it — webui.py vs the webui package)
        assert "webui.py" in blob["modules"]
        assert "uvicorn" in blob["modules"]["webui.py"]["third_party"]
        # the closed walk reaches the compat chain's own tree (the
        # v2.2.2.2 one-level walk stopped at the direct edges — it
        # never saw core.config's config_backend.* imports at all)
        assert "core.config_backend.models" in blob["modules"]
        assert "core.config" in blob["modules"]

    def test_the_committed_manifest_snapshot_is_current(self):
        """docs/webui/spinoff-closure-v2.2.2.3.json is the FROZEN
        snapshot the doc cites — it must exist and carry the same
        summary the live walk produces (regenerate + re-freeze after
        any deliberate surface change)."""
        snap = (REPO / "docs" / "webui"
                / "spinoff-closure-v2.2.2.3.json")
        assert snap.exists()
        blob = _json.loads(snap.read_text(encoding="utf-8"))
        assert blob["summary"]["modules"] == _FROZEN_CLOSURE["modules"]
        assert blob["version"] == "v2.2.2.3"
