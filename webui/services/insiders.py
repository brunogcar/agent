"""webui/services/insiders.py — Insiders tab data service.

[v1.10] The CVM insider-trading view for the company page — a reorganized
take on the static ``PETR4_insider_dashboard.html`` reference (built by
skills/cvm/insider/modes/dashboard.py). Same data layer (VLMO
vlmo_movements — "movimentação de valores mobiliários por administradores
e acionistas relevantes"), but organized around the questions an investor
asks about insider activity, not around the static report's four flat tabs
(its Overview duplicated the identity card + price chart the WebUI already
renders above the tabs):

  overview     → "what are insiders doing?"      (6 KPIs — sentimento,
                 volumes e net dos últimos 24 meses + chart de volume
                 líquido mensal + preview das últimas movimentações)
  transactions → "who moved what, when?"         (tabela completa das
                 últimas N movimentações, sortable + volume líquido
                 acumulado em linha; [v1.26.1] cargo/tipo em selos
                 coloridos — cada valor do vocabulário CVM com sua cor;
                 [v1.28.6] ativo em selo também)
  by_role      → "which roles buy vs sell?"      (agregado por cargo +
                 barras comparando volume comprado vs vendido; [v1.26.1]
                 cargo em selo com a mesma cor da tabela Movimentações)
  by_tipo      → "what kinds of movements?"      ([v1.26.1] agregado por
                 tipo de movimentação + barras coloridas por tipo — o
                 gêmeo do Por Cargo no eixo Tipo_Movimentacao)
  by_ativo     → "which asset classes?"          ([v1.28.6] agregado por
                 tipo de ativo (Ações, Debêntures, Opções…) + barras na
                 cor de cada classe — o gêmeo do Por Tipo no eixo
                 Tipo_Ativo, com selos na tabela Movimentações)
  monthly      → "what's the trend?"             (24 meses, tabela +
                 chart de net mensal)

Every method returns the v1.7 FLAT contract payload
(``{"ticker", "status": "ok", "kpis"?, "sections"}``). All subtabs render
through the generic renderer (loadInsSubtab → valKpisHtml + valSectionsHtml
+ mountValCharts in app.js) — no custom client code beyond the loader.

Data conventions (same as v1.8 fix1 / v1.9):
  - Every date the user READS (table cells, prose refs) is dd/mm/yyyy via
    ``_fmt_date``; non-ISO strings pass through so degraded "-" survives.
  - Chart labels ship ISO on purpose — renderValChart detects all-ISO x
    labels and formats ticks + tooltip titles client-side (the cumulative
    chart); the monthly chart labels are BR month labels ("jun/2026" via
    ``_br_month``) and render as-is — ``_valSortKey`` parses that form
    back into chronological order for the table sort.

Window semantics (the static dashboard mixed these silently — here every
table/KPI/note states its window):
  - monthly/overview aggregates: the engine's summary() — LAST 24 MONTHS
    of Data_Movimentacao.
  - transactions table: the engine's history() — the N most recent
    movements (any type: compras, vendas, posse, desligamento...).
  - by_role aggregates: the engine's by_role() — the FULL synced history
    (no date filter), so its counts dwarf the 24-month KPIs by design.

Volume basis: VLMO only fills ``Volume`` for transactions with a declared
unit price (compras/vendas à vista). Posse/desligamento/transferência rows
carry no volume — they still count in "Transações" but contribute R$ 0,00
to the volume aggregates. Tooltips/notes say so where it matters.

Graceful degradation mirrors the skill's contract: a missing vlmo.db (or a
ticker with no movements) returns the canonical ``_error`` payload telling
the user to sync the ``vlmo`` source on the Sincronização page.
"""
from __future__ import annotations

import sys
from typing import Any

from webui.adapters.contract import (
    chart_section,
    error_payload,
    kpi,
    table_section,
)

# ── the skill's data layer (single source of truth — same queries the
#    static dashboard runs; no SQL duplication in the WebUI) ─────────────────
from data_sources.cvm.vlmo.query_engine import query as _vlmo_query
# [v2.2.2.2] the windowed twins (the carteira tab's own reads) —
# top-level so the tests can seam them (the _vlmo_query convention).
from data_sources.cvm.vlmo.query_engine import (
    purchases_window, sales_window)
from webui.ports import fmt_brl, fmt_int

# [v1.28.6] The vocabulary color schemes moved to their ONE home —
# skills/_colors/vocab.py (the color-scheme registry: cargo, tipo,
# ativo, ticker endings, ISIN types). Re-exported here so the existing
# imports (tests included) keep working; the mapping is identical.
from skills._colors.vocab import (                      # noqa: F401
    CARGO_COLORS,
    TIPO_COLORS,
    ATIVO_COLORS,
    _fallback_color,
    cargo_color,
    tipo_color,
    ativo_color,
)

# Palette (same accents as the static dashboard / the rest of the UI).
_COLOR_BUY = "#0d9488"    # teal   — compras / meses de compra líquida
_COLOR_SELL = "#ef4444"   # red    — vendas / meses de venda líquida
_COLOR_CUM = "#3b82f6"    # blue   — linha de volume acumulado


def _signed_vol_cell(v: Any) -> Any:
    """[v2.2.2.4-fix1] A signed volume cell for the insider tables —
    the {text, cls} contract the generic table renderer already owns
    (the class wraps the value in its own span): green when positive,
    red when negative, the plain string when zero/None (the plain
    cells already color negatives by their own leading sign — a
    zero-width value stays unadorned)."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return fmt_brl(v)
    if n > 0:
        return {"text": fmt_brl(n), "cls": "val-pos"}
    if n < 0:
        return {"text": fmt_brl(n), "cls": "val-neg"}
    return fmt_brl(n)


def _side_vol_cell(v: Any, side: str) -> Any:
    """[v2.2.2.5] A SIDE volume cell — the user's zero rule ("vol
    comprado and vol vendido when the value is 0 dont color font"):
    the comprado column wears green and the vendido column red ONLY
    when the value is > 0 — R$ 0,00 reads the plain font (a month
    with no buys/sells is not a green/red zero). The net columns keep
    _signed_vol_cell (their color rides the sign).
    [v2.2.2.6] THE NEGATIVE TWIN (the user's mensal ask: "vol comprado
    is value is negative, font red / vol vendido if value is negative
    font green — its the oposite of the regular rule for this case
    makes sense, keep current rules as well"): a NEGATIVE volume
    inverts the side colors — vol comprado negativo reads RED (an
    anomalous buy), vol vendido negativo reads GREEN (an anomalous
    sell), the positive rules above stay untouched, and 0 stays
    plain. One home: the rule travels with the zero rule to every
    surface the helper feeds (the Mensal table's vol columns, the
    por-cargo/movimentações reads, the carteira 🕵️ volume column)."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return fmt_brl(v)
    if n > 0:
        return {"text": fmt_brl(n),
                "cls": "val-pos" if side == "compra" else "val-neg"}
    if n < 0:
        return {"text": fmt_brl(n),
                "cls": "val-neg" if side == "compra" else "val-pos"}
    return fmt_brl(n)


# How many recent movements the transactions subtab renders + feeds the
# cumulative chart with (the static dashboard's cumulative line covered
# only its 10-row table — a window this narrow says nothing about trend).
_TX_CAP = 120

# Insider table preview on the overview subtab (the detail lives in
# Movimentações — same preview→detail pattern as v1.9's top-5).
_TX_PREVIEW = 20

# Movimentação type → PT-BR explanation (tooltips on the Tipo column of
# the transactions tables — mirrors skills/cvm/insider/report.py so the
# vocabulary stays in sync).
_MOVIMENTACAO_TOOLTIPS: dict[str, str] = {
    "compra":        "Compra = aquisição de ações por insider (sentimento positivo).",
    "venda":         "Venda = alienação de ações por insider (sentimento negativo).",
    "doacao":        "Doação = transferência sem contraprestação.",
    "transferencia": "Transferência = movimentação entre contas do mesmo titular.",
    "exercicio":     "Exercício = exercício de opção/bspread de ações.",
    "amortizacao":   "Amortização = amortização de valor de aportes.",
    "posse":         "Posse = início da posição declarada (não é negociação).",
    "desligamento":  "Desligamento/saída = fim do vínculo ou da posição declarada.",
}

_NET_VOLUME_TOOLTIP = (
    "Net Volume = Volume Comprado − Volume Vendido (R$). Positivo = "
    "insiders comprando (sentimento positivo); negativo = insiders vendendo."
)

# [v1.10] Cargo display cap — chart labels / KPI values (full name stays
# in the table).
_CARGO_CAP = 28


# [v1.28.11] the shared cell formatters moved to their ONE home
# (webui/services/_fmt.py — the spin-off prep round):
from webui.services._fmt import (
    br_month as _br_month,
    fmt_date as _fmt_date,
)

def _log_err(where: str, e: BaseException) -> None:
    print(f"[webui-insiders] {where}: {type(e).__name__}: {e}",
          file=sys.stderr)


def _safe(fn, **kwargs) -> dict:
    """Call the query engine defensively (missing DB → error dict, so one
    broken source degrades sections, never the whole tab)."""
    try:
        return fn(**kwargs)
    except Exception as e:  # noqa: BLE001 — degrade, don't crash the tab
        _log_err(kwargs.get("company", ""), e)
        return {"status": "error", "error": f"{type(e).__name__}: {e}"}


def _trunc(s: str, n: int = _CARGO_CAP) -> str:
    """Truncate long cargo names for chart labels / KPI values."""
    s = (s or "").strip()
    return (s[: n - 1] + "…") if len(s) > n else s


def _movimentacao_tooltip(tipo: Any) -> str:
    """Tooltip for a Tipo_Movimentacao value (fuzzy prefix match)."""
    if not tipo:
        return ""
    key = str(tipo).strip().lower()
    for k, v in _MOVIMENTACAO_TOOLTIPS.items():
        if k in key:
            return v
    return ""


def _is_buy(tipo: Any) -> bool:
    """True for every compra* variant ("Compra", "Compra à vista", ...)."""
    return str(tipo or "").strip().lower().startswith("compra")


def _is_sell(tipo: Any) -> bool:
    """True for every venda* variant ("Venda", "Venda à vista", ...)."""
    return str(tipo or "").strip().lower().startswith("venda")


def _sentiment(bought: float, sold: float) -> str:
    """PT-BR sentiment label over the aggregated volumes (24m window).
    [v2.1.13] claude G4 — the NEUTRAL BAND: "COMPRANDO" for any
    bought > sold read a R$ 1 net as a conviction call. A ≤ 2% net
    imbalance is noise — the label stays NEUTRO until the imbalance
    clears the band."""
    net = bought - sold
    base = bought + sold
    if base > 0 and abs(net) / base <= 0.02:
        return "NEUTRO"
    if bought > sold:
        return "COMPRANDO"
    if sold > bought:
        return "VENDENDO"
    return "NEUTRO"


class InsiderService:
    """Insiders data service — one method per lazy subtab.

    All queries are read-only SQLite over the synced VLMO DB; no caching
    (single-digit ms queries, lazy per ticker — same policy as
    OptionsService/ShareholdersService).
    """

    # ── shared helpers ────────────────────────────────────────────────────

    def _summary_totals(self, monthly: list[dict]) -> tuple[float, float]:
        """(volume comprado, volume vendido) over the monthly rows."""
        bought = sum(float(m.get("volume_bought") or 0) for m in monthly)
        sold = sum(float(m.get("volume_sold") or 0) for m in monthly)
        return bought, sold

    def _tx_rows(self, movements: list[dict]) -> list[list[Any]]:
        """Transactions table rows — Data | Cargo | Tipo | Ativo | Qtd |
        Preço | Volume. [v1.26.1] Cargo and Tipo render as COLORED PILLS
        (each vocabulary value its own hue — cargo_color/tipo_color; the
        mapping repeats across Movimentações / Por Cargo / Por Tipo).
        The date cell keeps the cargo + tipo context tooltip; the tipo
        pill carries the movement vocabulary.
        [v1.28.6] Ativo joins them in a pill too (ativo_color — Ações,
        Debêntures, Opção de Compra/Venda, Outros, …).
        [v2.1.12] THE DISCLOSURE-LAG PAIR (openai 1.4 + mistral +
        deepseek): "Declarado em" (the filing's Data_Entrega — the
        MIN per (CNPJ + Data_Referencia + Versao), the earliest
        delivery: a reapresentação is not the reaction day) + the lag
        in days (entrega − movimentação) — "moved on the 3rd, the
        market could only know on the 9th": the timing read the
        sort-by-movement-date hides. A NULL Data_Entrega (a vlmo.db
        synced without the documents table) reads the honest "—"."""
        rows: list[list[Any]] = []
        for m in movements:
            data = m.get("Data_Movimentacao") or "—"
            cargo = m.get("Tipo_Cargo") or "—"
            tipo = m.get("Tipo_Movimentacao") or "—"
            ativo = m.get("Tipo_Ativo") or "—"
            tip = _movimentacao_tooltip(tipo)
            entrega = m.get("Data_Entrega")
            lag: Any = "—"
            lag_tip = "Sem a data de entrega no vlmo.db sincronizado " \
                      "(tabela vlmo_documents ausente)."
            if entrega:
                lag_days = self._lag_days(data, entrega)
                if lag_days is not None:
                    lag = ("hoje" if lag_days == 0
                           else f"+{lag_days}d" if lag_days > 0
                           else f"{lag_days}d")
                    # [v2.1.13] mistral 5 — a NEGATIVE lag is a
                    # data-quality case (a delivery BEFORE the declared
                    # movement — a corrected date at the source), not a
                    # contradictory "−5 dia(s) DEPOIS".
                    lag_tip = ((
                        "Data de entrega ANTERIOR à movimentação "
                        "declarada (correção de data na fonte — conferir "
                        "antes de ler)."
                        if lag_days < 0 else
                        f"Declarado {lag_days} dia(s) DEPOIS da "
                        f"movimentação — o mercado só podia "
                        f"saber em {_fmt_date(entrega)}."))
                else:
                    lag_tip = "Data de entrega sem formato legível."
            vol = m.get("Volume")
            # [v2.2.2.4-fix1] the user's ask ("volume colum, if its
            # compra make font green if venda make font red"): the
            # Movimentações tables' Volume cell wears the side's own
            # color — the same val-pos/val-neg vocabulary the
            # Mensal/Por-Cargo tables and the charts carry
            # [v2.2.2.5] a ZERO volume stays unadorned (the user's
            # zero rule — _side_vol_cell decides by the VALUE)
            vol_cell: Any = fmt_brl(vol)
            if vol is not None and _is_buy(tipo):
                vol_cell = _side_vol_cell(vol, "compra")
            elif vol is not None and _is_sell(tipo):
                vol_cell = _side_vol_cell(vol, "venda")
            rows.append([
                {"text": _fmt_date(data),
                 "tooltip": f"{cargo} — {tipo}"
                 + (f". {tip}" if tip else "")},
                {"text": cargo, "pill": cargo_color(cargo)},
                {"text": tipo, "pill": tipo_color(tipo),
                 "tooltip": tip or None},
                {"text": ativo, "pill": ativo_color(ativo)},
                fmt_int(m.get("Quantidade")),
                fmt_brl(m.get("Preco_Unitario"), suffix=False),
                vol_cell,
                {"text": _fmt_date(entrega) if entrega else "—",
                 "tooltip": (f"Data de ENTREGA do formulário VLMO "
                              f"({_fmt_date(entrega)}) — a primeira "
                              "entrega daquele (CNPJ, data de referência, "
                              "versão); uma reapresentação não conta como "
                              "dia de reação." if entrega else
                              "vlmo_documents sem data para esta "
                              "movimentação.")},
                {"text": lag, "tooltip": lag_tip},
            ])
        return rows

    @staticmethod
    def _lag_days(moved: Any, delivered: Any) -> int | None:
        """entrega − movimentação, in whole days (None when either date
        doesn't parse — the caller discloses the honest "—")."""
        from datetime import date as _date
        try:
            return (_date.fromisoformat(str(delivered)[:10])
                    - _date.fromisoformat(str(moved)[:10])).days
        except (ValueError, TypeError):
            return None

    def _tx_table(self, movements: list[dict], title: str,
                  note: str) -> dict[str, Any]:
        sec = table_section(
            title,
            ["Data", "Cargo", "Tipo", "Ativo", "Qtd", "Preço", "Volume",
             "Declarado em", "Lag"],
            self._tx_rows(movements),
            description=(
                "Movimentações declaradas à CVM por administradores e "
                "acionistas relevantes (VLMO), mais recente primeiro. "
                "\"Posse\"/\"Desligamento\" são eventos de posição — sem "
                "preço nem volume. Volume = Qtd × Preço, quando declarados. "
                "[v2.1.12] \"Declarado em\" = a data de ENTREGA do "
                "formulário (a primeira daquele CNPJ + data de "
                "referência + versão) e \"Lag\" = quantos dias depois da "
                "movimentação o mercado pôde saber — o mercado reage à "
                "ENTREGA, não à data da movimentação."
            ),
            note=note,
        )
        sec["sortable"] = True
        return sec

    def _monthly_chart(self, monthly: list[dict]) -> dict[str, Any] | None:
        """[v2.1.11] THE GROSS BARS + NET LINE (openai 1.2 + mistral 8 +
        deepseek 2, all three right): the chart used to plot ONLY
        net_volume — a month with R$ 50 mi bought and R$ 49 mi sold
        read as a quiet R$ 1 mi (the exact netting class the old
        short-debit finding had).
        [v2.2.2.4-fix1] THE USER'S READ ("make vol vendido as negative
        so the bar will go down instead — instead of liquido i want
        cumulative values … change that line, legend and chart name"):
        the SOLD bars ride NEGATIVE (down, under the zero line) and the
        line is the CUMULATIVE running net (the values add up month
        over month), renamed throughout (title · line label · legend
        · description). None when there's nothing to draw."""
        chron = list(reversed(monthly))  # engine returns DESC
        labels: list[str] = []
        bought: list[float] = []
        sold: list[float] = []
        cumulative: list[float] = []
        running = 0.0
        for m in chron:
            nb = m.get("net_volume")
            if nb is None:
                continue
            labels.append(_br_month(m.get("month")))
            vb = round(float(m.get("volume_bought") or 0), 2)
            vs = round(float(m.get("volume_sold") or 0), 2)
            bought.append(vb)
            # the sold bars ride NEGATIVE — the bar goes DOWN, under the
            # zero line (the user's ask)
            sold.append(-vs)
            # the line = the CUMULATIVE running net (bought − sold,
            # adding up month over month)
            running += round(float(nb), 2)
            cumulative.append(round(running, 2))
        if len(labels) < 2:
            return None
        return chart_section(
            "Volume Mensal — comprado × vendido × acumulado (R$)",
            {
                "type": "bar",
                "data": {
                    "labels": labels,
                    "datasets": [
                        {"label": "Vol Comprado (R$)", "type": "bar",
                         "data": bought,
                         "backgroundColor": _COLOR_BUY, "borderWidth": 0,
                         "order": 2},
                        {"label": "Vol Vendido (R$)", "type": "bar",
                         "data": sold,
                         "backgroundColor": _COLOR_SELL, "borderWidth": 0,
                         "order": 1},
                        # [v2.2.2.4-fix1] the CUMULATIVE line (the
                        # user's ask: the values add up) — the label,
                        # the legend and the chart's own name say so
                        {"label": "Acumulado (R$)", "type": "line",
                         "data": cumulative,
                         "borderColor": _COLOR_CUM, "borderWidth": 2,
                         "pointRadius": 1.5, "tension": 0.15,
                         "spanGaps": True, "order": 0},
                    ],
                },
                "options": {"scales": {
                    "y": {"beginAtZero": True, "title": {
                        "display": True, "text": "R$"}},
                    "x": {"ticks": {"maxTicksLimit": 14}},
                }},
            },
            description=(
                "Volume COMPRADO (barras verdes, para cima) e VENDIDO "
                "(barras vermelhas, NEGATIVAS — para baixo) por mês nos "
                "últimos 24 meses, com a LINHA = o ACUMULADO (a soma "
                "líquida mês a mês — as barras do mês somadas às "
                "anteriores). Um mês com compras E vendas grandes não "
                "mais lê como silêncio — as barras brutas contam a "
                "atividade que o líquido esconde. Posse/desligamento "
                "(sem volume) ficam em R$ 0,00."
            ),
        )

    def _lag_histogram(self, movements: list[dict]) -> dict[str, Any] | None:
        """[v2.1.12] THE DISCLOSURE-LAG HISTOGRAM (openai 1.4 + mistral +
        deepseek): how many days pass between the MOVEMENT and the
        DELIVERY that tells the market — the buckets (no dia, 1–2 dias,
        3–5, 6–10, > 10) over the fetched movements with both dates.
        None when no movement carries a delivery date (a vlmo.db
        synced without the documents table — the honest skip)."""
        # [v2.1.13] deepseek 5 + mistral 5 — THE NEGATIVE-LAG BUCKET: a
        # delivery BEFORE the declared movement date (a corrected date in
        # the source) used to fold into "no dia" while the table's lag
        # cell showed "−Nd" — the two surfaces disagreed and the
        # data-quality case disappeared. It reads its own bucket now.
        buckets = ["antes da movimentação (conferir)", "no dia",
                   "1–2 dias", "3–5 dias", "6–10 dias", "> 10 dias"]
        counts = [0] * len(buckets)
        n = 0
        for m in movements:
            lag = self._lag_days(m.get("Data_Movimentacao"),
                                 m.get("Data_Entrega"))
            if lag is None:
                continue
            n += 1
            if lag < 0:
                counts[0] += 1
            elif lag == 0:
                counts[1] += 1
            elif lag <= 2:
                counts[2] += 1
            elif lag <= 5:
                counts[3] += 1
            elif lag <= 10:
                counts[4] += 1
            else:
                counts[5] += 1
        if not n:
            return None
        return chart_section(
            "Atraso de divulgação — entrega vs movimentação",
            {
                "type": "bar",
                "data": {
                    "labels": buckets,
                    "datasets": [{
                        "label": "Movimentações",
                        "data": counts,
                        "backgroundColor": [
                            "#7c3aed", "#0d9488", "#f59e0b", "#ea580c",
                            "#dc2626", "#7f1d1d"][:len(buckets)],
                        "borderWidth": 0,
                    }],
                },
                "options": {"scales": {
                    "y": {"beginAtZero": True,
                          "title": {"display": True,
                                    "text": "Movimentações"}},
                    "x": {"ticks": {"maxTicksLimit": 6}},
                }},
            },
            description=(
                "Quantos dias depois da MOVIMENTAÇÃO o formulário foi "
                "ENTREGUE (o que o mercado podia reagir): a data de "
                "entrega vem do vlmo_documents (a primeira entrega daquele "
                "CNPJ + data de referência + versão — uma reapresentação "
                "não conta como dia de reação). A primeira coluna são "
                "entregas ANTERIORES à data declarada (correção de data "
                "na fonte — conferir antes de ler). "
                "[v2.1.13] A janela é a das MOVIMENTAÇÕES exibidas "
                "(a subaba Movimentações), não a dos 24 meses do gráfico "
                "mensal ao lado."
                f" {n} movimentação(ões) com as duas datas na janela."
            ),
        )

    def _cumulative_chart(self, movements: list[dict]) -> dict[str, Any] | None:
        """Cumulative signed volume line over the fetched movements
        (chronological). Only compra*/venda* rows with a Volume count —
        posse/desligamento are not trades. The static dashboard drew this
        over its 10-row table; here it covers the whole fetched window."""
        dated = [m for m in movements if m.get("Data_Movimentacao")]
        dated.sort(key=lambda m: m["Data_Movimentacao"])
        labels: list[str] = []
        cumulative: list[float] = []
        running = 0.0
        for m in dated:
            vol = m.get("Volume")
            if vol is None:
                continue
            try:
                v = float(vol)
            except (TypeError, ValueError):
                continue
            if _is_sell(m.get("Tipo_Movimentacao")):
                running -= v
            elif _is_buy(m.get("Tipo_Movimentacao")):
                running += v
            else:
                continue  # posse/desligamento/doação… — not a trade
            labels.append(m["Data_Movimentacao"])
            cumulative.append(round(running, 2))
        if len(labels) < 2:
            return None
        return chart_section(
            "Volume Líquido Acumulado (R$)",
            {
                "type": "line",
                "data": {
                    "labels": labels,
                    "datasets": [{
                        "label": "Volume acumulado (R$)",
                        "data": cumulative,
                        "borderColor": _COLOR_CUM,
                        "backgroundColor": "rgba(59, 130, 246, 0.15)",
                        "fill": True,
                    }],
                },
                "options": {"scales": {
                    "y": {"title": {"display": True, "text": "R$"}},
                }},
            },
            description=(
                "Soma acumulada das movimentações com preço declarado na "
                "janela exibida (compras somam, vendas subtraem). É o "
                "equilíbrio líquido dos insiders ao longo do tempo — a "
                "inclinação da linha é o sentimento."
            ),
        )

    # ── 1/4: Visão Geral ──────────────────────────────────────────────────

    def overview(self, ticker: str) -> dict[str, Any]:
        """The insider activity state on one screen.

        6 KPI cards (Sentimento / Volume Comprado / Volume Vendido / Net
        Volume / Transações / Última Movimentação — the last-24-months
        aggregates) + the monthly net chart + the last-20 transactions
        preview (the detail lives in Movimentações).
        """
        tk = (ticker or "").upper()
        summ = _safe(_vlmo_query, company=tk, summary=True)
        hist = _safe(_vlmo_query, company=tk, limit=_TX_PREVIEW)

        monthly = summ.get("monthly") if summ.get("status") == "ok" else None
        movements = hist.get("movements") if hist.get("status") == "ok" else None

        if not monthly and not movements:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        kpis: list[dict[str, Any]] = []
        sections: list[dict[str, Any]] = []

        if monthly:
            bought, sold = self._summary_totals(monthly)
            net = bought - sold
            tx_count = sum(int(m.get("transaction_count") or 0)
                           for m in monthly)
            window = (f"{monthly[-1].get('month')} a "
                      f"{monthly[0].get('month')}") if len(monthly) > 1 \
                else str(monthly[0].get("month"))
            kpis = [
                kpi("Sentimento (24m)", _sentiment(bought, sold),
                    "Insiders comprando ou vendendo, pela comparação dos "
                    f"volumes declarados na janela de {window}. Contabiliza "
                    "apenas transações com preço declarado (compras/vendas); "
                    "posse e desligamento não têm volume."),
                kpi("Volume Comprado (24m)", fmt_brl(bought),
                    "Total comprado pelos insiders na janela de 24 meses "
                    "(transações com preço declarado)."),
                kpi("Volume Vendido (24m)", fmt_brl(sold),
                    "Total vendido pelos insiders na janela de 24 meses "
                    "(transações com preço declarado)."),
                kpi("Net Volume (24m)", fmt_brl(net),
                    _NET_VOLUME_TOOLTIP + " Janela de 24 meses."),
                kpi("Transações (24m)", fmt_int(tx_count),
                    "Movimentações declaradas na janela de 24 meses — "
                    "inclui posse, desligamento e transferências (sem "
                    "volume), por isso pode exceder o número de negociações "
                    "com preço."),
            ]
            chart = self._monthly_chart(monthly)
            if chart:
                sections.append(chart)
            # [v2.1.12] the disclosure-lag histogram rides the monthly
            # view (the user's ask: "a lag histogram on the monthly
            # view") — delivery vs movement over the fetched window.
            hist = self._lag_histogram(movements)
            if hist:
                sections.append(hist)
        else:
            kpis = [
                kpi("Sentimento (24m)", "—",
                    "Sem agregação mensal (datas de movimentação ausentes "
                    "na base VLMO sincronizada)."),
            ]

        # Última movimentação — from the newest history row (falls back to
        # the newest monthly label when history came back empty).
        last_mv = "—"
        last_tip = "Sem movimentações na base VLMO."
        if movements:
            m0 = movements[0]
            last_mv = _fmt_date(m0.get("Data_Movimentacao"))
            # [v2.1.13] mistral F5 — THE VLMO FRESHNESS STAMP: "última
            # movimentação declarada há Y dias" (how stale is this data?
            # needs no mental arithmetic).
            _age_d = None
            try:
                from datetime import date as _d
                _age_d = (_d.today()
                          - _d.fromisoformat(
                              str(m0.get("Data_Movimentacao") or "")[:10])).days
            except ValueError:
                _age_d = None
            last_tip = (f"{m0.get('Tipo_Movimentacao') or '—'} — "
                        f"{m0.get('Tipo_Cargo') or '—'} · "
                        f"{fmt_int(m0.get('Quantidade'))} "
                        f"{m0.get('Tipo_Ativo') or ''}"
                        + (f" · {fmt_brl(m0.get('Volume'))}"
                           if m0.get("Volume") is not None else "")
                        + (f" · última movimentação declarada há "
                           f"{_age_d} dia(s)" if _age_d is not None
                           else ""))
        elif monthly:
            last_mv = str(monthly[0].get("month") or "—")
            last_tip = "Mês mais recente com movimentações declaradas."
        kpis.append(kpi("Última Movimentação", last_mv, last_tip))

        if movements:
            sections.append(self._tx_table(
                movements[:_TX_PREVIEW],
                f"Últimas Movimentações ({min(len(movements), _TX_PREVIEW)})",
                "Preview — a lista completa e o volume acumulado estão na "
                "subaba Movimentações."))
        # [v2.1.13] THE CLUSTERS SECTION (deepseek Part-2 #5 — the tab-side
        # twin of the Painel's cluster card): the compra-records clustered
        # by WEEK over the last 90 days — "one sale is noise, five buyers
        # in a week is a signal". The label stays REGISTROS DE COMPRA (the
        # VLMO table carries no stable person identifier — the Painel
        # card's own honest rule).
        # [v2.1.13.1] openai P2 — the clusters read their OWN window now:
        # the preview's 20 rows understated any ticker with more
        # movements than that in the 90 days (the weekly counts were
        # silently capped); a dedicated 400-row read walks the whole
        # window the section claims to cover.
        # [v2.2.2.2] THE VENDAS TWIN (the user's SHUL4 ask: "besides
        # Clusters de compra (semanas) add same to Cluster de vendas,
        # both tables side by side if there is info, if not hide like
        # you already do"): one generalized builder serves both sides;
        # BOTH present → the pair rides ONE .val-pair-grid
        # (pair_with_next — the proventos head pair's own pattern); a
        # lone side renders alone; nothing clusters → neither section
        # renders (the hide rule the compra section already owned).
        try:
            # [v2.2.2.5] THE GENUINELY DATE-BOUNDED READ (the review's
            # P2: the 400-row capped history read applied the 90-day
            # cutoff only AFTER the rows arrived — a high-activity
            # ticker with >400 movements in the window silently
            # dropped in-window records and understated the clusters).
            # The windowed twins (purchases_window / sales_window —
            # the module-level names the tests can seam) bound the SQL
            # itself by the window — the same read the Painel card and
            # the carteira tab ride — and the honest status contract
            # stays: a failed read answers [] and the sections simply
            # hide (the F4 rule — never understated, never false).
            from datetime import date as _odate, timedelta as _otd
            try:
                from webui.ports import brazil_now as _brazil_now
                _bnow = _brazil_now()
            except Exception:
                _bnow = None
            _today = (_bnow.date() if _bnow is not None
                      else _odate.today())
            window_start = (_today - _otd(
                days=self._CLUSTER_WINDOW_DAYS)).isoformat()
            _mv_buy: list[dict] = []
            _mv_sell: list[dict] = []
            _rb = _safe(purchases_window, company=tk,
                        since_iso=window_start)
            if _rb.get("status") == "ok":
                _mv_buy = _rb.get("movements") or []
            _rs = _safe(sales_window, company=tk,
                        since_iso=window_start)
            if _rs.get("status") == "ok":
                _mv_sell = _rs.get("movements") or []
            buys = self._side_clusters(_mv_buy, "compra")
            sells = self._side_clusters(_mv_sell, "venda")
            if buys and sells:
                buys["pair_with_next"] = True
                sections.append(buys)
                sections.append(sells)
            elif buys:
                sections.append(buys)
            elif sells:
                sections.append(sells)
        except Exception:
            pass
        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # the clusters' own window + bar (aligned with the Painel card's
    # constants — one read, two surfaces)
    _CLUSTER_WINDOW_DAYS = 90
    _CLUSTER_MIN = 3

    def _side_clusters(self, movements: list[dict],
                       side: str) -> dict[str, Any] | None:
        """[v2.2.2.2] The week-bucketed RECORDS clusters — one builder,
        both sides ("compra" | "venda"): a table (Semana | Registros |
        Volume Total) over the last _CLUSTER_WINDOW_DAYS days, the weeks
        with ≥ _CLUSTER_MIN records of that side flagged. None when
        nothing clusters in the window (the section simply does not
        render — the hide rule). Was _buy_clusters (v2.1.13); the
        vendas twin rides the same shape, the same honest REGISTROS
        label.
        [v2.2.2.3] openai F5 — the window reads BRASÍLIA's calendar
        (the same webui.ports seam the portfolio twin and the Painel
        card already own), not the host's UTC date; the rows ride
        NEWEST-FIRST (the user's ask — the timeline reads today→past,
        matching the carteira and Painel surfaces)."""
        from datetime import date as _date, timedelta as _td
        # [v2.2.2.3] openai F5 — one clock for every cluster window
        try:
            from webui.ports import brazil_now as _brazil_now
            _bnow = _brazil_now()
        except Exception:
            _bnow = None
        today = (_bnow.date() if _bnow is not None
                 else _date.today())
        want = _is_buy if side == "compra" else _is_sell
        cutoff = (today
                  - _td(days=self._CLUSTER_WINDOW_DAYS)).isoformat()
        weeks: dict[str, dict[str, Any]] = {}
        for m in movements or []:
            if not want(m.get("Tipo_Movimentacao")):
                continue
            d = str(m.get("Data_Movimentacao") or "")[:10]
            if not d or d < cutoff:
                continue
            try:
                dd = _date.fromisoformat(d)
            except ValueError:
                continue
            wk = (dd - _td(days=dd.weekday())).isoformat()
            w = weeks.setdefault(wk, {"n": 0, "vol": 0.0})
            w["n"] += 1
            try:
                w["vol"] += float(m.get("Volume") or 0.0)
            except (TypeError, ValueError):
                pass
        if not weeks:
            return None
        # [v2.2.2.3] NEWEST-FIRST (the user's ask): week desc — the
        # most recent cluster week leads
        rows = sorted(weeks.items(), reverse=True)
        cols: list[Any] = [
            {"text": "Semana",
             "tooltip": f"Semana civil (segunda-feira) dos registros "
                        f"de {side}."},
            {"text": "Registros",
             "tooltip": f"Quantos REGISTROS de {side} foram declarados "
                        "na semana (registros, não pessoas — a VLMO "
                        "não identifica o declarante)."},
            {"text": "Volume Total",
             "tooltip": f"Soma dos volumes declarados dos registros "
                        f"de {side} da semana (R$)."},
        ]
        table_rows: list[list[Any]] = []
        for wk, w in rows:
            flag = w["n"] >= self._CLUSTER_MIN
            # [v2.1.13.1] mistral's 🟡 — the "**" markdown never renders
            # (the table cell path escapes text; the ⚠️ in the week cell
            # already carries the flag): a plain count, no stray "**".
            table_rows.append([
                f"{'⚠️ ' if flag else ''}semana de {_fmt_date(wk)}",
                str(w["n"]),
                fmt_brl(w["vol"]),
            ])
        side_uc = "compra" if side == "compra" else "venda"
        return table_section(
            f"Clusters de {side_uc} (semanas)",
            cols,
            table_rows,
            description=(
                f"Os registros de {side_uc} dos últimos "
                f"{self._CLUSTER_WINDOW_DAYS} dias agrupados por semana "
                f"civil — {self._CLUSTER_MIN} ou mais registros na mesma "
                "semana acendem ⚠️ (a leitura é de REGISTROS declarados à "
                "CVM, não de pessoas: a tabela VLMO não identifica o "
                "declarante). Um registro é ruído; vários na mesma "
                "semana é o sinal que vale abrir."),
        )

    # ── 2/4: Movimentações ────────────────────────────────────────────────

    def transactions(self, ticker: str) -> dict[str, Any]:
        """The full recent-transactions table + the cumulative net line.

        The static dashboard capped this at 10 rows and drew its
        cumulative line over those 10 points; here the window is the
        last 120 movements (sortable, and the note says the real count).
        """
        tk = (ticker or "").upper()
        res = _safe(_vlmo_query, company=tk, limit=_TX_CAP)
        movements = res.get("movements") if res.get("status") == "ok" else None
        if not movements:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        dated = [m.get("Data_Movimentacao") for m in movements
                 if m.get("Data_Movimentacao")]
        first = _fmt_date(min(dated)) if dated else "—"
        last = _fmt_date(max(dated)) if dated else "—"
        net = 0.0
        for m in movements:
            vol = m.get("Volume")
            if vol is None:
                continue
            try:
                v = float(vol)
            except (TypeError, ValueError):
                continue
            if _is_sell(m.get("Tipo_Movimentacao")):
                net -= v
            elif _is_buy(m.get("Tipo_Movimentacao")):
                net += v

        kpis = [
            kpi("Movimentações", fmt_int(len(movements)),
                f"As {_TX_CAP} movimentações mais recentes declaradas à "
                "CVM por administradores e acionistas relevantes da "
                "companhia."),
            kpi("Primeira", first,
                "Data da movimentação mais antiga na janela exibida."),
            kpi("Última", last,
                "Data da movimentação mais recente na janela exibida."),
            kpi("Net Volume (janela)", fmt_brl(net),
                _NET_VOLUME_TOOLTIP + " Calculado sobre as movimentações "
                "exibidas nesta tabela (não sobre todo o histórico)."),
        ]

        cumulative = self._cumulative_chart(movements)
        sections = []
        if cumulative:
            sections.append(cumulative)
        sections.append(self._tx_table(
            movements,
            f"Movimentações de Insiders ({len(movements)})",
            f"{len(movements)} movimentações (máx. {_TX_CAP}) — VLMO, "
            "ordenadas por data, mais recente primeiro."))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 3/4: Por Cargo ────────────────────────────────────────────────────

    def by_role(self, ticker: str) -> dict[str, Any]:
        """Insider activity aggregated by role (Tipo_Cargo) + the grouped
        buy-vs-sell bar chart.

        [fix] The engine now aggregates by Tipo_Movimentacao prefix, so
        \"Compra à vista\"/\"Venda à vista\" rows count — the static
        dashboard's table summed only plain \"Compra\"/\"Venda\" and its
        Net Volume column shipped raw floats (6631314.28…). Both fixed
        here: same engine, fmt_brl formatting.
        """
        tk = (ticker or "").upper()
        res = _safe(_vlmo_query, company=tk, by_role=True, limit=30)
        roles = res.get("by_role") if res.get("status") == "ok" else None
        if not roles:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        enriched: list[dict[str, Any]] = []
        for r in roles:
            vb = float(r.get("volume_bought") or 0)
            vs = float(r.get("volume_sold") or 0)
            enriched.append({
                "cargo": r.get("Tipo_Cargo") or "—",
                "count": int(r.get("transaction_count") or 0),
                "qtd_bought": r.get("total_bought"),
                "qtd_sold": r.get("total_sold"),
                "vol_bought": vb,
                "vol_sold": vs,
                "net": vb - vs,
                "first": r.get("earliest_date"),
                "last": r.get("latest_date"),
            })

        most_active = max(enriched, key=lambda r: r["count"])
        best_buyer = max(enriched, key=lambda r: r["net"])
        best_seller = min(enriched, key=lambda r: r["net"])

        kpis = [
            kpi("Cargos", fmt_int(len(enriched)),
                "Cargos distintos com movimentações declaradas "
                "(Tipo_Cargo) em todo o histórico sincronizado."),
            kpi("Cargo Mais Ativo", _trunc(most_active["cargo"]),
                f"{most_active['cargo']} — {fmt_int(most_active['count'])} "
                "movimentações declaradas (todo o histórico)."),
            kpi("Maior Comprador Líquido",
                _trunc(best_buyer["cargo"]) if best_buyer["net"] > 0 else "—",
                (f"{best_buyer['cargo']} — net {fmt_brl(best_buyer['net'])} "
                 "(volume comprado − vendido, todo o histórico).")
                if best_buyer["net"] > 0 else
                "Nenhum cargo com compras líquidas no histórico sincronizado."),
            kpi("Maior Vendedor Líquido",
                _trunc(best_seller["cargo"]) if best_seller["net"] < 0 else "—",
                (f"{best_seller['cargo']} — net {fmt_brl(best_seller['net'])} "
                 "(volume vendido − comprado, todo o histórico).")
                if best_seller["net"] < 0 else
                "Nenhum cargo com vendas líquidas no histórico sincronizado."),
        ]

        tbl = table_section(
            f"Movimentações por Cargo ({len(enriched)})",
            ["Cargo", "Transações", "Qtd Comprada", "Qtd Vendida",
             "Vol Comprado", "Vol Vendido", "Net Volume"],
            # [v1.26.1] cargo pill — same color mapping the Movimentações
            # table uses (the user's "apply the colors from previous page").
            # [v2.2.2.4-fix1] the SAME volume-column coloring the Mensal
            # table owns (the user's "same color for fonts … adapt the
            # other tabs and tables as well")
            [[{"text": r["cargo"], "pill": cargo_color(r["cargo"])},
              fmt_int(r["count"]),
              fmt_int(r["qtd_bought"]), fmt_int(r["qtd_sold"]),
              # [v2.2.2.5] the ZERO rule: a 0 volume wears no font
              # color (the user's ask on this family of tables)
              _side_vol_cell(r["vol_bought"], "compra"),
              _side_vol_cell(r["vol_sold"], "venda"),
              _signed_vol_cell(r["net"])] for r in enriched],
            description=(
                "Movimentações agrupadas por cargo (Tipo_Cargo) em TODO o "
                "histórico sincronizado — por isso as contagens superam as "
                "da visão de 24 meses. \"—\" = cargo não declarado no "
                "formulário. Net Volume positivo = cargo comprador líquido."
            ),
            note="VLMO, agregado por Tipo_Cargo (compra*/venda* por prefixo).",
        )
        tbl["sortable"] = True

        sections = [tbl]

        # Grouped bar chart — buy vs sell volume per cargo (chart labels
        # truncate; the table carries the full names).
        # [v2.2.2.4-fix1] the SOLD bars ride NEGATIVE (the Mensal
        # chart's own read — "make vol vendido as negative so the bar
        # will go down instead", adapted to the other tabs as well)
        labels = [_trunc(r["cargo"]) for r in enriched]
        bought = [round(r["vol_bought"], 2) for r in enriched]
        sold = [round(-r["vol_sold"], 2) for r in enriched]
        if any(v != 0 for v in bought) or any(v != 0 for v in sold):
            sections.append(chart_section(
                "Volume Comprado vs Vendido por Cargo (R$)",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [
                            {"label": "Vol Comprado",
                             "data": bought,
                             "backgroundColor": _COLOR_BUY},
                            {"label": "Vol Vendido",
                             "data": sold,
                             "backgroundColor": _COLOR_SELL},
                        ],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "R$"}},
                        "x": {"ticks": {"maxTicksLimit": 8}},
                    }},
                },
                description=(
                    "Volume comprado (verde, para cima) vs vendido "
                    "(vermelho, NEGATIVO — para baixo) por cargo, em TODO "
                    "o histórico sincronizado. Cargos com barras verdes "
                    "maiores são compradores líquidos; vermelhas maiores, "
                    "vendedores líquidos."
                ),
            ))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 4/5: Por Tipo [v1.26.1] ───────────────────────────────────────

    def by_tipo(self, ticker: str) -> dict[str, Any]:
        """Insider activity aggregated by movement type (Tipo_Movimentacao).

        The Por Cargo twin on the movement-type axis — the same shape
        (KPIs + sortable table + chart) so the two subtabs read alike.
        The tipo pills + chart bars share the Movimentações table's
        color mapping (TIPO_COLORS); volume only fills for movements
        that carry one (compras/vendas — posse/desligamento count but
        sum R$ 0,00, the note says so).
        """
        tk = (ticker or "").upper()
        res = _safe(_vlmo_query, company=tk, by_tipo=True, limit=30)
        tipos = res.get("by_tipo") if res.get("status") == "ok" else None
        if not tipos:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        enriched: list[dict[str, Any]] = []
        for r in tipos:
            try:
                vol = float(r.get("total_volume") or 0)
            except (TypeError, ValueError):
                vol = 0.0
            try:
                qty = float(r.get("total_qty") or 0)
            except (TypeError, ValueError):
                qty = 0.0
            enriched.append({
                "tipo": r.get("Tipo_Movimentacao") or "—",
                "count": int(r.get("transaction_count") or 0),
                "qty": qty,
                "vol": vol,
                "first": r.get("earliest_date"),
                "last": r.get("latest_date"),
            })

        most_freq = max(enriched, key=lambda r: r["count"])
        biggest_vol = max(enriched, key=lambda r: r["vol"])
        all_first = min((r["first"] for r in enriched if r["first"]),
                        default=None)
        all_last = max((r["last"] for r in enriched if r["last"]),
                       default=None)

        kpis = [
            kpi("Tipos", fmt_int(len(enriched)),
                "Tipos de movimentação distintos (Tipo_Movimentacao) em "
                "todo o histórico sincronizado — cada um com sua cor."),
            kpi("Mais Frequente", _trunc(most_freq["tipo"]),
                f"{most_freq['tipo']} — {fmt_int(most_freq['count'])} "
                "movimentações declaradas (todo o histórico)."),
            kpi("Maior Volume (R$)",
                _trunc(biggest_vol["tipo"]) if biggest_vol["vol"] > 0 else "—",
                (f"{biggest_vol['tipo']} — {fmt_brl(biggest_vol['vol'])} "
                 "em movimentações com preço declarado (todo o "
                 "histórico).") if biggest_vol["vol"] > 0 else
                "Nenhuma movimentação com volume declarado no histórico "
                "sincronizado."),
            kpi("Período",
                f"{_fmt_date(all_first)} – {_fmt_date(all_last)}"
                if all_first and all_last else "—",
                "Da primeira à última movimentação declarada (todo o "
                "histórico sincronizado)."),
        ]

        tbl = table_section(
            f"Movimentações por Tipo ({len(enriched)})",
            ["Tipo", "Transações", "Qtd Total", "Volume Total",
             "Primeira", "Última"],
            [[{"text": r["tipo"], "pill": tipo_color(r["tipo"]),
               "tooltip": _movimentacao_tooltip(r["tipo"]) or None},
              fmt_int(r["count"]),
              fmt_int(r["qty"]) if r["qty"] else "—",
              fmt_brl(r["vol"]) if r["vol"] else "—",
              _fmt_date(r["first"]) if r["first"] else "—",
              _fmt_date(r["last"]) if r["last"] else "—",
              ] for r in enriched],
            description=(
                "Movimentações agrupadas por tipo (Tipo_Movimentacao) em "
                "TODO o histórico sincronizado. Compras/vendas carregam "
                "quantidade e volume; eventos de posição (posse, "
                "desligamento, doação…) contam transações mas somam "
                "R$ 0,00 — por isso a coluna Volume mostra \"—\"."
            ),
            note="VLMO, agregado por Tipo_Movimentacao (mesma paleta de "
                 "cores da tabela Movimentações).",
        )
        tbl["sortable"] = True

        sections: list[dict[str, Any]] = [tbl]

        # Count chart — every tipo has a count (unlike volume), and the
        # per-bar colors ARE the tipo vocabulary (the legend is gone —
        # single series — but the pills above the chart carry the key).
        labels = [_trunc(r["tipo"]) for r in enriched]
        counts = [r["count"] for r in enriched]
        colors = [tipo_color(r["tipo"]) for r in enriched]
        if len(labels) >= 2:
            sections.append(chart_section(
                "Movimentações por Tipo",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [{
                            "label": "Transações",
                            "data": counts,
                            "backgroundColor": colors,
                            "borderColor": colors,
                            "borderWidth": 1,
                        }],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "Movimentações"}},
                        "x": {"ticks": {"maxTicksLimit": 10}},
                    }},
                },
                description=(
                    "Contagem de movimentações por tipo em TODO o "
                    "histórico sincronizado — cada barra na cor do tipo "
                    "(mesma paleta dos selos da tabela acima)."
                ),
            ))

        # Volume chart — only tipos with declared volume (compras/vendas
        # à vista etc.); the money view of the same aggregation.
        vol_rows = [r for r in enriched if r["vol"] > 0]
        if len(vol_rows) >= 2:
            sections.append(chart_section(
                "Volume Declarado por Tipo (R$)",
                {
                    "type": "bar",
                    "data": {
                        "labels": [_trunc(r["tipo"]) for r in vol_rows],
                        "datasets": [{
                            "label": "Volume (R$)",
                            "data": [round(r["vol"], 2) for r in vol_rows],
                            "backgroundColor": [tipo_color(r["tipo"])
                                                 for r in vol_rows],
                            "borderColor": [tipo_color(r["tipo"])
                                            for r in vol_rows],
                            "borderWidth": 1,
                        }],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "R$"}},
                        "x": {"ticks": {"maxTicksLimit": 10}},
                    }},
                },
                description=(
                    "Volume declarado (Qtd × Preço) por tipo — só "
                    "movimentações com preço (compras/vendas); eventos "
                    "de posição não têm volume e ficam de fora."
                ),
            ))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 4b/5: Por Ativo [v1.28.6] ────────────────────────────────────────

    def by_ativo(self, ticker: str) -> dict[str, Any]:
        """Insider activity aggregated by asset class (Tipo_Ativo).

        [v1.28.6] The Por Tipo twin on the asset-class axis — the same
        shape (KPIs + sortable table + charts) so the three aggregate
        subtabs read alike. The ativo pills + chart bars share the
        Movimentações table's color mapping (ATIVO_COLORS — Ações,
        Debêntures, Opção de Compra/Venda, Outros, …).
        """
        tk = (ticker or "").upper()
        res = _safe(_vlmo_query, company=tk, by_ativo=True, limit=30)
        ativos = res.get("by_ativo") if res.get("status") == "ok" else None
        if not ativos:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        enriched: list[dict[str, Any]] = []
        for r in ativos:
            try:
                vol = float(r.get("total_volume") or 0)
            except (TypeError, ValueError):
                vol = 0.0
            try:
                qty = float(r.get("total_qty") or 0)
            except (TypeError, ValueError):
                qty = 0.0
            enriched.append({
                "ativo": r.get("Tipo_Ativo") or "—",
                "count": int(r.get("transaction_count") or 0),
                "qty": qty,
                "vol": vol,
                "first": r.get("earliest_date"),
                "last": r.get("latest_date"),
            })

        most_freq = max(enriched, key=lambda r: r["count"])
        biggest_vol = max(enriched, key=lambda r: r["vol"])
        all_first = min((r["first"] for r in enriched if r["first"]),
                        default=None)
        all_last = max((r["last"] for r in enriched if r["last"]),
                       default=None)

        kpis = [
            kpi("Classes de Ativo", fmt_int(len(enriched)),
                "Tipos de ativo distintos (Tipo_Ativo) movimentados por "
                "insiders em todo o histórico sincronizado — cada um com "
                "sua cor."),
            kpi("Mais Frequente", _trunc(most_freq["ativo"]),
                f"{most_freq['ativo']} — {fmt_int(most_freq['count'])} "
                "movimentações declaradas (todo o histórico)."),
            kpi("Maior Volume (R$)",
                _trunc(biggest_vol["ativo"]) if biggest_vol["vol"] > 0 else "—",
                (f"{biggest_vol['ativo']} — {fmt_brl(biggest_vol['vol'])} "
                 "em movimentações com preço declarado (todo o "
                 "histórico).") if biggest_vol["vol"] > 0 else
                "Nenhuma movimentação com volume declarado no histórico "
                "sincronizado."),
            kpi("Período",
                f"{_fmt_date(all_first)} – {_fmt_date(all_last)}"
                if all_first and all_last else "—",
                "Da primeira à última movimentação declarada (todo o "
                "histórico sincronizado)."),
        ]

        tbl = table_section(
            f"Movimentações por Ativo ({len(enriched)})",
            ["Ativo", "Transações", "Qtd Total", "Volume Total",
             "Primeira", "Última"],
            [[{"text": r["ativo"], "pill": ativo_color(r["ativo"])},
              fmt_int(r["count"]),
              fmt_int(r["qty"]) if r["qty"] else "—",
              fmt_brl(r["vol"]) if r["vol"] else "—",
              _fmt_date(r["first"]) if r["first"] else "—",
              _fmt_date(r["last"]) if r["last"] else "—",
              ] for r in enriched],
            description=(
                "Movimentações agrupadas por tipo de ativo (Tipo_Ativo) "
                "em TODO o histórico sincronizado — ações, debêntures, "
                "opções de compra/venda, outros valores mobiliários. "
                "Classe por classe, na mesma paleta de selos da tabela "
                "Movimentações."
            ),
            note="VLMO, agregado por Tipo_Ativo (mesma paleta de cores "
                 "da tabela Movimentações).",
        )
        tbl["sortable"] = True

        sections: list[dict[str, Any]] = [tbl]

        # Count chart — every class has a count, and the per-bar colors
        # ARE the ativo vocabulary (the pills above the chart carry the
        # key, the same pattern as Por Tipo).
        labels = [_trunc(r["ativo"]) for r in enriched]
        counts = [r["count"] for r in enriched]
        colors = [ativo_color(r["ativo"]) for r in enriched]
        if len(labels) >= 2:
            sections.append(chart_section(
                "Movimentações por Ativo",
                {
                    "type": "bar",
                    "data": {
                        "labels": labels,
                        "datasets": [{
                            "label": "Transações",
                            "data": counts,
                            "backgroundColor": colors,
                            "borderColor": colors,
                            "borderWidth": 1,
                        }],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "Movimentações"}},
                        "x": {"ticks": {"maxTicksLimit": 10}},
                    }},
                },
                description=(
                    "Contagem de movimentações por classe de ativo em "
                    "TODO o histórico sincronizado — cada barra na cor "
                    "da classe (mesma paleta dos selos da tabela acima)."
                ),
            ))

        # Volume chart — only classes with declared volume; the money
        # view of the same aggregation.
        vol_rows = [r for r in enriched if r["vol"] > 0]
        if len(vol_rows) >= 2:
            sections.append(chart_section(
                "Volume Declarado por Ativo (R$)",
                {
                    "type": "bar",
                    "data": {
                        "labels": [_trunc(r["ativo"]) for r in vol_rows],
                        "datasets": [{
                            "label": "Volume (R$)",
                            "data": [round(r["vol"], 2) for r in vol_rows],
                            "backgroundColor": [ativo_color(r["ativo"])
                                                 for r in vol_rows],
                            "borderColor": [ativo_color(r["ativo"])
                                            for r in vol_rows],
                            "borderWidth": 1,
                        }],
                    },
                    "options": {"scales": {
                        "y": {"beginAtZero": True, "title": {
                            "display": True, "text": "R$"}},
                        "x": {"ticks": {"maxTicksLimit": 10}},
                    }},
                },
                description=(
                    "Volume declarado (Qtd × Preço) por classe de ativo "
                    "— só movimentações com preço; classes sem preço "
                    "declarado ficam de fora."
                ),
            ))

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── 5/5: Mensal ───────────────────────────────────────────────────────

    def monthly(self, ticker: str) -> dict[str, Any]:
        """Monthly net buy/sell table + chart (last 24 months)."""
        tk = (ticker or "").upper()
        summ = _safe(_vlmo_query, company=tk, summary=True)
        monthly = summ.get("monthly") if summ.get("status") == "ok" else None
        if not monthly:
            return error_payload(
                tk, "Sem movimentações de insiders — sincronize a fonte "
                    "vlmo (CVM — movimentação de valores mobiliários por "
                    "administradores) na página Sincronização.")

        buyers = [m for m in monthly if (m.get("net_volume") or 0) > 0]
        sellers = [m for m in monthly if (m.get("net_volume") or 0) < 0]
        best = max(monthly, key=lambda m: m.get("net_volume") or 0)
        worst = min(monthly, key=lambda m: m.get("net_volume") or 0)

        kpis = [
            kpi("Meses", fmt_int(len(monthly)),
                "Meses com movimentações declaradas (janela de 24 meses)."),
            kpi("Meses Compradores", fmt_int(len(buyers)),
                "Meses com net volume positivo (insiders comprando) na "
                "janela."),
            kpi("Meses Vendedores", fmt_int(len(sellers)),
                "Meses com net volume negativo (insiders vendendo) na "
                "janela."),
            kpi("Melhor Mês", _br_month(best.get("month")),
                f"{_br_month(best.get('month'))} — net "
                f"{fmt_brl(best.get('net_volume'))} "
                "(maior compra líquida mensal da janela)."),
            kpi("Pior Mês", _br_month(worst.get("month")),
                f"{_br_month(worst.get('month'))} — net "
                f"{fmt_brl(worst.get('net_volume'))} "
                "(maior venda líquida mensal da janela)."),
        ]

        tbl = table_section(
            f"Compra/Venda Líquida por Mês ({len(monthly)} meses)",
            ["Mês", "Transações", "Qtd Comprada", "Qtd Vendida",
             "Vol Comprado", "Vol Vendido", "Net Volume"],
            # [v2.2.2.4-fix1] the user's ask ("same color for fonts to
            # vol comprado, vol vendido and net volume"): the three
            # volume columns wear the same green/red vocabulary the
            # chart's own series carry — comprado green · vendido red ·
            # net by its sign
            [[_br_month(m.get("month")),
              fmt_int(m.get("transaction_count")),
              fmt_int(m.get("bought")), fmt_int(m.get("sold")),
              # [v2.2.2.5] the ZERO rule (the user's ask: "vol
              # comprado and vol vendido when the value is 0 dont
              # color font") — a 0 volume wears the plain font
              _side_vol_cell(m.get("volume_bought"), "compra"),
              _side_vol_cell(m.get("volume_sold"), "venda"),
              _signed_vol_cell(m.get("net_volume"))] for m in monthly],
            description=(
                "Resumo mensal das movimentações (janela de 24 meses). "
                "\"Transações\" conta todas as movimentações — inclusive "
                "posse/desligamento, que não têm quantidade nem volume; "
                "por isso meses com R$ 0,00 podem exibir transações."
            ),
            note="VLMO, agregado por mês de Data_Movimentacao.",
        )
        tbl["sortable"] = True

        chart = self._monthly_chart(monthly)
        sections = [chart, tbl] if chart else [tbl]

        return {"ticker": tk, "status": "ok", "kpis": kpis,
                "sections": sections}

    # ── [v2.2.2.2] the 💼 Carteira's 🕵️ Insiders tab (the user's ask:
    #    "add relative info about insiders actions related to the
    #    companies each carteira holds — besides clusters for now lets
    #    do just clusters eventually we can expand to add Últimas
    #    Movimentações as well") — the portfolio-scoped cluster read:
    #    for every HELD ticker, both sides' weekly clusters, one
    #    NEWEST-FIRST list (week desc → ticker → side — [v2.2.2.3] the
    #    user's ordering ask), the honest REGISTROS label throughout.
    #    ────────────────────────────────────────────────────────────────

    def portfolio_clusters(self, scope: str) -> dict[str, Any]:
        """The carteira tab's payload: cluster rows for the held
        tickers of the scope, NEWEST-FIRST. Shape (the tab's own
        renderer consumes it directly — NOT the generic section
        contract; the payload is one flat table feed):

        {"status": "ok", "scope": scope, "window_days": 90,
         "rows": [{ticker, side, week_br, count, vol_br, href}],
         "empty": str (when no cluster fires),
         "failed": [tickers the VLMO read raised for],
         "vlmo_not_synced": True (when the VLMO db is absent — the
         renderer owns the sync-hint card, never a false "Nenhum
         cluster")}
        """
        from datetime import date as _date, timedelta as _td
        try:
            from webui.ports import brazil_now as _brazil_now
            _bnow = _brazil_now()
        except Exception:
            _bnow = None
        today = (_bnow.date() if _bnow is not None else _date.today())
        cutoff = (today
                  - _td(days=self._CLUSTER_WINDOW_DAYS)).isoformat()

        # the scope's held tickers (long, > 0) — the positions read's
        # own scope walk (the same source every carteira view rides)
        held: list[str] = []
        try:
            from webui.services.portfolio import portfolio_service
            pos = portfolio_service().positions(scope)
            for p in (pos or {}).get("positions") or []:
                try:
                    qty = float(p.get("qty") or 0.0)
                except (TypeError, ValueError):
                    continue
                if qty > 1e-9 and p.get("ticker"):
                    held.append(str(p["ticker"]))
        except Exception as e:
            _log_err("portfolio_clusters held read", e)
            return {"status": "error",
                    "_error": "Não foi possível ler as posições do "
                              f"escopo ({scope})."}
        held = sorted(set(held))

        rows: list[dict[str, Any]] = []
        failed: list[str] = []
        # [v2.2.2.3] openai F4 — the status-error answers disclose
        # themselves instead of dying as a false "Nenhum cluster":
        # not_synced is db-level (the renderer's sync-hint card),
        # not_found is the engine's own honest no-data-for-this-ticker
        # (silent), and any other status counts as a failed read.
        not_synced = False
        readers = (("compra", purchases_window),
                   ("venda", sales_window))
        for tk in held:
            for side, reader in readers:
                try:
                    res = reader(tk, cutoff)
                except Exception:
                    failed.append(tk)
                    continue
                if not isinstance(res, dict):
                    failed.append(tk)
                    continue
                st = res.get("status")
                if st == "not_synced":
                    not_synced = True
                    continue
                if st == "not_found":
                    continue      # the engine's honest no-data answer
                if st != "ok":
                    failed.append(tk)
                    continue
                weeks: dict[str, dict[str, Any]] = {}
                for m in res.get("movements") or []:
                    d = str(m.get("Data_Movimentacao") or "")[:10]
                    if not d or d < cutoff:
                        continue
                    try:
                        dd = _date.fromisoformat(d)
                    except ValueError:
                        continue
                    wk = (dd - _td(days=dd.weekday())).isoformat()
                    w = weeks.setdefault(wk, {"n": 0, "vol": 0.0})
                    w["n"] += 1
                    try:
                        w["vol"] += float(m.get("Volume") or 0.0)
                    except (TypeError, ValueError):
                        pass
                for wk, w in sorted(weeks.items()):
                    if w["n"] < self._CLUSTER_MIN:
                        continue  # below the bar → not a cluster
                    rows.append({
                        "ticker": tk,
                        "side": side,
                        "week": wk,
                        # [v2.2.2.5] week_c: the compact dd/mm/aa the
                        # table cell reads (the user's "add year back"
                        # ask — week_br keeps the full date for the
                        # tooltip) + vol: the numeric volume (the
                        # zero-volume rule — R$ 0,00 wears no side color)
                        "week_br": _fmt_date(wk),
                        "week_c": (f"{wk[8:10]}/{wk[5:7]}/{wk[2:4]}"),
                        "count": w["n"],
                        "vol": round(w["vol"], 2),
                        "vol_br": fmt_brl(w["vol"]),
                        "href": f"/webui/company/{tk}/insiders",
                    })
        # [v2.2.2.3] NEWEST-FIRST (the user's ask): week desc → ticker
        # → side — the timeline reads today→past.
        # [v2.2.2.4] F5 — reverse=True flipped the WHOLE tuple (the
        # same-week tickers read Z→A). The two-pass STABLE sort owns the
        # contract: the tie-breakers first (ticker A→Z · side
        # compra→venda), the week desc riding ON TOP.
        rows.sort(key=lambda r: (r["ticker"], r["side"]))
        rows.sort(key=lambda r: r["week"], reverse=True)
        out: dict[str, Any] = {
            "status": "ok", "scope": scope,
            "window_days": self._CLUSTER_WINDOW_DAYS,
            "rows": rows,
            "held": held,
        }
        if failed:
            out["failed"] = sorted(set(failed))
        if not_synced:
            out["vlmo_not_synced"] = True
        if not rows:
            if not_synced:
                # [v2.2.2.3] openai F4 — a missing VLMO db never wears
                # the "Nenhum cluster" costume: the sync hint owns it
                out["empty"] = (
                    "A fonte vlmo (CVM — movimentação de valores "
                    "mobiliários por administradores) não está "
                    "sincronizada — sincronize-a na página "
                    "Sincronização para ler os clusters.")
            else:
                out["empty"] = (
                    "Nenhum cluster de insider (≥ "
                    f"{self._CLUSTER_MIN} registros na mesma semana) nos "
                    f"últimos {self._CLUSTER_WINDOW_DAYS} dias nos papéis "
                    "mantidos por este escopo.")
        return out
