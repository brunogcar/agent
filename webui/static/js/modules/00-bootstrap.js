/* webui/static/js/app.js — client-side app logic.
 *
 * [v2.2.2.1] THE HONEST-PAINEL + VLMO-PERF + SPINOFF-ORGANIZE ROUND:
 *   - _hsScopeSelect — the ONE CONTA: select builder (the 🔥 heatmap
 *     joins the 💼 resumo's ⭐-only contract — the user's "behave like
 *     💼 Carteira (resumo)" ask; one home, both widgets, node-tested).
 *   - THE 45s ABORT BANNER spans the grid's full row now (the timeout
 *     warning squeezed into ONE 12-col cell and "broke the css of the
 *     grid" — the user's report; #home-grid > .error owns the span).
 *
 * [v2.2.1.14] THE REVIEW-FIX + ALERT-ROW-GRID + USER-LOGO ROUND
 * (openai's review on v2.2.1.13 + the user's two reports):
 *   - THE BOOT NORMALIZES BEFORE IT FETCHES (openai 1 — the boot path
 *     re-read a persisted scope BEFORE _hsNormScope checked it against
 *     the fresh payload's offered set, so a scope that lost its ⭐ (or
 *     a deleted account) fetched its own phantom numbers and only
 *     then normalized the SELECT to "Todas as contas" — account-only
 *     figures painted under the consolidated label. Both widgets now
 *     normalize the persisted scope against the boot payload FIRST;
 *     a phantom scope reads 'all' and paints the consolidated seed).
 *   - THE ALERT ROW GRIDS LOST THEIR DEAD FLAG COLUMN (the user's
 *     report: the ⚠️ Alertas de preço / 🌐 Alertas de mercado columns
 *     "messed, data displays in an odd way" after v2.2.1.13 dropped
 *     the per-entry icon span): the CSS grids kept the 22px flag
 *     column the removed span owned, so the ticker rode the dead
 *     gutter and the due span started at the wrong column — the
 *     grids now speak the flagless row's own columns (see app.css).
 *
 * [v2.2.1.13] THE SIGNED-BASIS + HONEST-WIDGETS ROUND:
 *   - _hsScopeOptions offers only the ⭐-starred accounts/users.
 *   - _hsScopeRead — the ONE scoped fetch both widgets' flights ride
 *     (the select's change AND the boot path's persisted-scope
 *     re-read; a failed JSON answer renders the honest error state).
 *   - _hsNormScope — a persisted scope normalizes against the offered
 *     set (a deleted account / a lost ⭐ reads 'all').
 *   - The ⚠️/🌐 alert rows lost their per-ENTRY icons.
 *   - The alert manager's 🗑️ rides the VALUE KEY (never a flat index
 *     the rendered list can go stale against).
 *   - The fin-ratio fallbacks require POSITIVE denominators + the
 *     Payout line keeps its null gaps (claude's standing review).
 *
 * [WebUI v1.5 — HARDENING] Handles:
 *   - Candlestick chart (OHLCV + MM20/50/100/200) with zoom/pan — ticker first in legend
 *     (wheel zoom requires Ctrl — plain scroll now pans the page, not the chart)
 *   - Preço tab: Cotação tables + Histograma + Início vs Fim (5 LAZY subtabs)
 *   - Indicadores subtab: RSI, MACD, Stochastic, OBV, ADX, CCI, Williams %R
 *   - Volatilidade subtab: Bollinger Bands + rolling vol
 *   - Financials: Visão Geral (TTM + Trajetória + WACC/DuPont/Altman + Red Flags)
 *     and Demonstrações (single fetch, merged Completo BPA+BPP, per-statement
 *     charts — Ativo and Passivo+PL composition charts are SEPARATE now:
 *     the old 5-series stack mixed both balance sides and halved every %)
 *   - Valuation: 5 lazy subtabs, generic section renderer (v1.4)
 *   - Sync page: native EventSource live log + "Sincronizar" buttons (the
 *     old hx-ext="sse" markup never worked — the HTMX SSE extension was
 *     never vendored)
 *
 * v1.5 fixes (multi-LLM review round):
 *   - pctVs sign inversion fixed (Preço "vs" columns showed the WRONG sign
 *     and contradicted the Variação row two rows apart)
 *   - zero renders YELLOW everywhere (% positive green / negative red / 0 yellow)
 *   - fmtBRL has thousands separators (Intl.NumberFormat pt-BR)
 *   - esc() on every innerHTML interpolation of server data (XSS)
 *   - Chart.js destroy on htmx:beforeCleanupElement + before re-renders (leak)
 *   - loadCandlestick errors render in a SIBLING node (the old path deleted
 *     the canvas — one error killed the chart until reload) + AbortController
 *   - Lazy subtabs: only the active one fetches (was 5 eager 10y fetches)
 *   - includeScriptTags hack REMOVED (company page bootstraps from data attrs)
 */

// Register Chart.js zoom plugin
if (typeof Chart !== 'undefined' && typeof ChartZoom !== 'undefined') {
  Chart.register(ChartZoom);
}

// ── Helpers ──
function cssVar(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
// [v1.22.1] fmtDate/fmtMonth: the NON-matching fallthrough used to
// return the raw string — every call site is a Chart.js canvas callback
// today (no HTML), but one future use in an innerHTML template would
// turn a crafted label into markup. The fallthrough now escapes.
function fmtDate(iso) { return iso && iso.match(/^\d{4}-\d{2}-\d{2}$/) ? iso.slice(8)+'/'+iso.slice(5,7)+'/'+iso.slice(0,4) : esc(iso); }
// [v1.15] ISO month "2026-07" → "jul/2026" (same short PT-BR month form
// the tables use — sortable by _valSortKey, readable on the x-axis).
var _MONTH_NAMES = ['jan','fev','mar','abr','mai','jun','jul','ago','set','out','nov','dez'];
function fmtMonth(iso) {
  var m = iso && iso.match(/^(\d{4})-(\d{2})$/);
  if (!m) return esc(iso);   // [v1.22.1] escaped fallthrough (fmtDate)
  var i = Number(m[2]) - 1;
  return (i >= 0 && i < 12 ? _MONTH_NAMES[i] : m[2]) + '/' + m[1];
}

// [v1.5] One pt-BR BRL formatter with thousands separators ("R$ 1.234,56").
var _brlFmt = null;
function fmtBRL(v) {
  if (v === null || v === undefined) return '—';
  if (!_brlFmt) _brlFmt = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return 'R$ ' + _brlFmt.format(Number(v));
}

// [v1.5] HTML-escape for EVERY server-provided string that lands in
// innerHTML (error messages, labels, tickers). Was valEsc (valuation-only).
function esc(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
var valEsc = esc;  // legacy alias (v1.4 renderer name)

// [v1.22.1] safeColor (the minimax latent-XSS one-liner): heatmap cell
// colors come from the server payload straight into a style attribute —
// only well-formed color VALUES pass (hex / rgb() / hsl() / a short bare
// CSS name); anything carrying a quote, semicolon, paren-with-letters
// (url(...), expression(...)) falls back, so a crafted payload can never
// break out of the attribute.
var _SAFE_COLOR_RE = /^(#[0-9a-fA-F]{3,8}|rgba?\(\s*[\d.,\s%]+\s*\)|hsla?\(\s*[\d.,\s%]+\s*\)|transparent|inherit|initial|currentcolor|[a-z]{1,20})$/;
function safeColor(v, fb) {
  v = String(v === null || v === undefined ? '' : v).trim().toLowerCase();
  return _SAFE_COLOR_RE.test(v) ? v : (fb || 'transparent');
}

function chartTheme() { return { grid: cssVar('--chart-grid') || 'rgba(128,128,128,0.1)', text: cssVar('--chart-text') || '#888' }; }

// ═════════════════════════════════════════════════════════════════════════
// [v1.28.6] VOCABULARY COLOR SCHEMES (client mirror) — the user's
// conditional-formatting rules for tickers + ISINs, in the same pill
// style as the Insiders cargo/tipo badges (border + text in the hue,
// background = the same hue at ~8% alpha, hex suffix '14').
//
// The Python side lives in skills/_colors/vocab.py (THE registry —
// cargo/tipo/ativo/ticker/ISIN); these two dicts mirror it for the
// client-rendered ticker surfaces (Painel cards + rankings, carteira,
// observados, screener). tests/webui/test_colors_registry.py asserts both
// sides stay identical (anti-drift). Keep the literals JSON-parseable
// (quoted keys) — the test reads them straight from this file.
//   ending 3  (ON)   -> yellow  #ca8a04    ISIN ACNOR
//   ending 4  (PN)   -> green   #16a34a    ISIN ACNPR
//   ending 5  (PNA)  -> violet  #7c3aed    ISIN ACNPA
//   ending 6  (PNB)  -> rose    #be185d    ISIN ACNPB
//   ending 11 (UNIT) -> sky     #0369a1    ISIN CDAM
//   endings 32-39 (BDR)        -> orange   #ea580c
// [v2.2.1.9] THE GLOBAL T/F MARKET-SUFFIX LETTERS (the user's rule:
//   "if it ends with T its termo, same for fractions if it ends with
//   F its ODD LOT") — root+digits+T is TERMO (PETR4T, amber-700),
//   root+digits+F is ODD LOT / fracionário (PETR4F, amber-500):
//   one hue per KIND, the 3/4/11 class under it never matters.
// ═════════════════════════════════════════════════════════════════════════
// [v2.2.1.10] deepseek 3 — the REST of the documented market
// letters join the set (the repo's issuer-root strip set "FMQDE"):
// D = rights, E = receipts, M/Q = block-trading lot. Each paints its
// FAMILY hue so a PETR4D on the Busca pane never reads as green PN.
var TK_SUFFIX_COLORS = {
  "3": "#ca8a04", "4": "#16a34a", "5": "#7c3aed",
  "6": "#be185d", "11": "#0369a1", "BDR": "#ea580c",
  "TERMO": "#b45309", "ODDLOT": "#f59e0b",
  "RIGHTS": "#9333ea", "RECEIPT": "#0891b2", "BLOCK": "#475569"
};
var TK_SUFFIX_LABELS = {
  "3": "ON — Ação Ordinária", "4": "PN — Ação Preferencial",
  "5": "PNA — Preferencial Classe A", "6": "PNB — Preferencial Classe B",
  "11": "UNIT — Units / FIIs / ETFs", "BDR": "BDR — Brazilian Depositary Receipts",
  "TERMO": "T — Termo (EQUITY FORWARD — o contrato a termo da classe)",
  "ODDLOT": "F — Fracionário (odd lot — o mercado fracionário da classe)",
  "RIGHTS": "D — Direito de subscrição (rights — a família dos direitos)",
  "RECEIPT": "E — Recibo (receipt — a família dos recibos)",
  "BLOCK": "M/Q — Block trading (lote negociado em bloco)"
};
var TK_FALLBACK_HUES = ["#0ea5e9", "#8b5cf6", "#f97316", "#14b8a6", "#e11d48",
                        "#65a30d", "#a16207", "#9333ea", "#475569", "#c026d3"];
// [v1.28.6 fix 1] The ISIN vocabulary grew: UNT (unit) + BDR + CTF (ETF)
// matched by contains (the user's examples: BRBPACUNT006, BRA1MDBDR002,
// BRBOVACTF003) and the new-format PA class marker (BRRAIZA01PA3 —
// RAIZ55) matched at the tail. Mirrors skills/_colors/vocab.py exactly.
var ISIN_TYPE_COLORS = {
  "ACNOR": "#ca8a04", "ACNPR": "#16a34a", "ACNPA": "#7c3aed",
  "ACNPB": "#be185d", "CDAM": "#0369a1", "UNT": "#0369a1",
  "BDR": "#ea580c", "CTF": "#0d9488", "PA": "#7c3aed"
};
var ISIN_TYPE_LABELS = {
  "ACNOR": "ACNOR — Ação Ordinária (ON)", "ACNPR": "ACNPR — Ação Preferencial (PN)",
  "ACNPA": "ACNPA — Ação Classe A (PNA)", "ACNPB": "ACNPB — Ação Classe B (PNB)",
  "CDAM": "CDAM — Certificado de Depósito de Ativos Monitorados (Unit)",
  "UNT": "UNT — Unit (Units de ações)",
  "BDR": "BDR — Brazilian Depositary Receipt",
  "CTF": "CTF — Fundo negociado em bolsa (ETF)",
  "PA": "PA — Preferencial Classe A (formato novo de ISIN)"
};

function _vocabFallback(value) {
  var s = String(value == null ? '' : value).trim().toLowerCase();
  var h = 0;
  for (var i = 0; i < s.length; i++) h += s.charCodeAt(i);
  return TK_FALLBACK_HUES[h % TK_FALLBACK_HUES.length];
}

// The ticker's scheme key: its numeric ending ("4"), "BDR" for the
// 31-39 endings, "" when there is none.
// [v2.2.1.9] THE T/F MARKET LETTERS JOIN FIRST: a symbol ending in T
// right after a digit is a TERMO contract (PETR4T) and one ending in
// F is the class's ODD-LOT listing (PETR4F) — the global rule.
// [v2.2.1.10] deepseek 3 — D (rights), E (receipts) and M/Q (block
// lot) join the set: the letter names the KIND; a PETR4D never
// paints the PN green under it.
function tkSuffix(ticker) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
  if (t.length >= 2) {
    var p = t.charAt(t.length - 2), last = t.charAt(t.length - 1);
    if (p >= '0' && p <= '9') {
      if (last === 'T') return 'TERMO';
      if (last === 'F') return 'ODDLOT';
      if (last === 'D') return 'RIGHTS';
      if (last === 'E') return 'RECEIPT';
      if (last === 'M' || last === 'Q') return 'BLOCK';
    }
  }
  var digits = '';
  for (var i = t.length - 1; i >= 0; i--) {
    var c = t.charAt(i);
    if (c >= '0' && c <= '9') digits = c + digits; else break;
  }
  if (!digits) return '';
  if (TK_SUFFIX_COLORS[digits]) return digits;
  var n = parseInt(digits, 10);
  // [v1.28.6 fix 1] BDR endings run 31-39 (XPBR31 opened the range).
  if (!isNaN(n) && n >= 31 && n <= 39) return 'BDR';
  return digits;
}

function tkSuffixColor(ticker) {
  var k = tkSuffix(ticker);
  return TK_SUFFIX_COLORS[k] || _vocabFallback(String(ticker || '').toUpperCase());
}

// [v2.2.1.9] THE CALM VARIANT — a color ONLY for a known ending (the
// T/F kinds included); unknown endings answer null so the caller
// renders neutral text instead of the whole-ticker hash rainbow.
function tkSuffixColorKnown(ticker) {
  return TK_SUFFIX_COLORS[tkSuffix(ticker)] || null;
}

// The ISIN's scheme key: the embedded security-type code ("ACNPR" in
// BRPETRACNPR4), matched by contains — the same strategy as the
// user's spreadsheet rules. Share-class codes win over form codes; the
// new-format "PA" marker (BRRAIZA01PA3) matches at the tail. "" when
// no known code is there.
function isinType(isin) {
  var s = String(isin == null ? '' : isin).trim().toUpperCase();
  if (!s) return '';
  var classes = ['ACNOR', 'ACNPR', 'ACNPA', 'ACNPB'];
  var forms = ['CDAM', 'UNT', 'BDR', 'CTF'];
  for (var i = 0; i < classes.length; i++) {
    if (s.indexOf(classes[i]) >= 0) return classes[i];
  }
  for (var j = 0; j < forms.length; j++) {
    if (s.indexOf(forms[j]) >= 0) return forms[j];
  }
  if (s.length >= 3 && s.slice(-3, -1) === 'PA' && /[0-9]/.test(s.slice(-1))) return 'PA';
  return '';
}

function isinTypeColor(isin) {
  return ISIN_TYPE_COLORS[isinType(isin)] || _vocabFallback(String(isin || '').toUpperCase());
}

// [v1.28.6] The TICKER PILL — the vocab-pill shape (.v-pill in app.css,
// the ins-pill twin) with the ending's hue. Same innerHTML contract as
// everywhere: escape, inline color via safeColor, 8%-alpha background.
function tkPillHtml(ticker, cls) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
  var color = tkSuffixColor(t);
  var label = TK_SUFFIX_LABELS[tkSuffix(t)];
  return '<span class="v-pill' + (cls ? ' ' + cls : '') + '"' +
    (label ? ' title="' + valEsc(t) + ' — ' + valEsc(label) + '"' : '') +
    ' style="border-color:' + safeColor(color) + ';color:' + safeColor(color) +
    ';background:' + safeColor(color) + '14">' + valEsc(t) + '</span>';
}

// [v2.2.1.10] openai 5 / deepseek 9 — THE FAMILY MIRROR: the SAME
// family hues the Extra per-sub tables paint server-side
// (family_ticker_color in skills/_colors/vocab.py) ride the CLIENT
// too, so the Busca pane (whose pills used the global suffix scheme
// alone) paints a receipt's F-suffixed symbol the family's F variant
// — the SAME color the Receipts subtab wears for it. One symbol, one
// color, every surface.
// receipts: cyan · rights: purple · warrants: pink · block: slate
var TK_FAMILY_COLORS = {
  receipts:      { base: '#0891b2', f: '#155e75' },
  rights:        { base: '#9333ea', f: '#6b21a8' },
  warrants:      { base: '#db2777', f: '#9d174d' },
  block_trading: { base: '#475569', f: '#334155' }
};
var FUT_MONTH_CODES = 'FGHJKMNQUVXZ';
var FUT_MONTH_SHADES = ['#9a3412', '#c2410c', '#ea580c', '#f97316'];
var _FUT_SHAPE_RE = /^[A-Z]{3,6}[A-Z][FGHJKMNQUVXZ]\d{2}$/;
// [v2.2.1.11] openai 8 — BRASÍLIA'S CLOCK (the market's own), the
// EXACT mirror of vocab.future_month_shade (which reads
// America/Sao_Paulo): the browser's local timezone used to own the
// "current month", so a user in another zone saw a different shade
// for the same instrument around a month boundary. The Intl read
// answers (year, month 1-12) in São Paulo's timezone; any engine
// without Intl.DateTimeFormat degrades to the local clock (the old
// behavior — never a crash over a color).
function _spNowMonth() {
  try {
    var parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/Sao_Paulo',
      year: 'numeric', month: 'numeric'
    }).formatToParts(new Date());
    var y = 0, m = 0;
    for (var i = 0; i < parts.length; i++) {
      if (parts[i].type === 'year') y = parseInt(parts[i].value, 10);
      if (parts[i].type === 'month') m = parseInt(parts[i].value, 10);
    }
    if (y > 0 && m > 0) return [y, m];
  } catch (e) { /* fall through to the local clock */ }
  var d = new Date();
  return [d.getFullYear(), d.getMonth() + 1];
}
// the month-shade ramp (the stock futures' own rule — d = the
// future's month vs the CURRENT month on Brasília's clock, d 0→3+
// dark→light; mirrors future_month_shade in vocab.py).
function futMonthShade(ticker) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
  if (!_FUT_SHAPE_RE.test(t)) return null;
  var mi = FUT_MONTH_CODES.indexOf(t.charAt(t.length - 3));
  if (mi < 0) return null;
  var yy = parseInt(t.slice(-2), 10);
  if (isNaN(yy)) return null;
  var now = _spNowMonth();
  var d = ((2000 + yy) * 12 + mi + 1) - (now[0] * 12 + now[1]);
  if (d < 0) d = 0;
  return FUT_MONTH_SHADES[Math.min(d, FUT_MONTH_SHADES.length - 1)];
}
// The family a catalog row's SctyCtgyNm names (the same substrings
// the buckets read — STOCK FUTURE · RECEIPT · RIGHT · WARRANT ·
// BLOCK); '' when the category paints nothing.
function tkFamilyOfCtgy(ctgy) {
  var c = String(ctgy == null ? '' : ctgy).trim().toUpperCase();
  if (!c) return '';
  if (c.indexOf('STOCK FUTURE') >= 0) return 'stock_futures';
  if (c.indexOf('RECEIPT') >= 0) return 'receipts';
  if (c.indexOf('RIGHT') >= 0) return 'rights';
  if (c.indexOf('WARRANT') >= 0) return 'warrants';
  if (c.indexOf('BLOCK') >= 0) return 'block_trading';
  return '';
}
// family_ticker_color's mirror: the month shade on the futures, the
// single family hue on the rest, the F VARIANT surpassing the
// odd-lot rule. null when the family paints nothing (the caller
// falls back to the global suffix scheme).
function tkFamilyColor(ticker, ctgy) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
  var fam = tkFamilyOfCtgy(ctgy);
  if (fam === 'stock_futures') return futMonthShade(t);
  var spec = TK_FAMILY_COLORS[fam];
  if (!spec) return null;
  if (t.length >= 2 && t.charAt(t.length - 1) === 'F' &&
      t.charAt(t.length - 2) >= '0' && t.charAt(t.length - 2) <= '9' &&
      spec.f) return spec.f;
  return spec.base;
}
// The FAMILY-AWARE pill: the family hue when the row names one
// (Busca renders catalog rows that carry their SctyCtgyNm), the
// global suffix scheme otherwise (the T/F/D/E/M/Q letters included).
function tkFamilyPillHtml(ticker, ctgy, cls) {
  var t = String(ticker == null ? '' : ticker).trim().toUpperCase();
  var fc = tkFamilyColor(t, ctgy);
  if (!fc) return tkPillHtml(t, cls);
  var fam = tkFamilyOfCtgy(ctgy);
  var tip = fam === 'stock_futures'
    ? 'A família do futuro — a rampa de meses pinta a cor (o mês atual a mais escuro)'
    : 'A família do instrumento pinta a cor (a regra própria da categoria' +
      (t.charAt(t.length - 1) === 'F' ? ' — a variante F' : '') + ')';
  return '<span class="v-pill' + (cls ? ' ' + cls : '') + '"' +
    ' title="' + valEsc(t) + ' — ' + valEsc(tip) + '"' +
    ' style="border-color:' + safeColor(fc) + ';color:' + safeColor(fc) +
    ';background:' + safeColor(fc) + '14">' + valEsc(t) + '</span>';
}

// [v1.5] Shared range map (was duplicated ×4 with drift).
var RANGE_DAYS = { '1M': 21, '3M': 63, '6M': 126, '1A': 252, '5A': 1260, '10A': 2520, 'Tudo': 0 };

// [v1.5] Destroy every Chart.js instance under root (leak fix — Chart
// keeps resize observers + rAF loops alive after the canvas is detached).
function destroyChartsIn(root) {
  if (!root) return;
  var nodes = root.querySelectorAll ? Array.prototype.slice.call(root.querySelectorAll('canvas')) : [];
  if (root.tagName === 'CANVAS') nodes.push(root);
  nodes.forEach(function(cv) {
    if (cv._chart) { try { cv._chart.destroy(); } catch (e) { /* noop */ } cv._chart = null; }
  });
}

// [WebUI 2.0] Sync-page SSE cleanup — the no-reload tab navigation
// removes #content wholesale, so any EventSource living inside it (the
// Sincronização page's live log) must close with its element: every
// visit used to leak one more connection, writing into a detached node
// forever. Same walker contract as destroyChartsIn (the removed element
// itself + everything below it).
function closeSyncStreamsIn(root) {
  if (!root) return;
  var nodes = [];
  try {
    if (root.matches && root.matches('[data-sync-stream]')) nodes.push(root);
    if (root.querySelectorAll) {
      nodes = nodes.concat(Array.prototype.slice.call(
        root.querySelectorAll('[data-sync-stream]')));
    }
  } catch (e) { return; }
  nodes.forEach(function(el) {
    if (el._esObj) {
      try { el._esObj.close(); } catch (e) { /* noop */ }
      el._esObj = null;
    }
  });
}

// [WebUI 2.0] THE MAIN TAB BAR — the SD.Next shell (vladmandic/sdnext:
// the horizontal tab-nav is the primary navigation; their ui.ts ships
// switchToTab for programmatic switching, their settings page opens as
// a tab). The tabs themselves are HTMX links (base.html) — hx-select
// "#content" + hx-swap outerHTML + hx-push-url — so navigation never
// re-renders the shell. This is the client half the swap can't do:
// re-sync the ACTIVE tab + document.title from the live URL (the
// server-rendered active flag is only true on full loads), plus the
// keyboard bindings (their shortcuts: Alt+1..9 switch tabs, "/"
// focuses the search — plain digits would fight every input).
function syncMainTabs() {
  var path = location.pathname;
  var active = '';
  if (path === '/' || path === '/webui' || path === '/webui/') {
    active = 'dashboard';
  } else {
    var m = path.match(/^\/webui\/([a-z]+)/i);
    if (m) active = m[1].toLowerCase();
    // company pages keep no drawer entry (the pre-2.0 convention — the
    // search box is their path; "company" matches no tab id, so the
    // links simply all read inactive).
  }
  // [v2.2.1.7] THE DRAWER IS THE TAB BAR (the header's bar left this
  // round — the ☰ Menu's links are the primary navigation). The
  // active state + the document's <title> ride the drawer's own
  // links (each carries data-title, the same attribute the retired
  // .main-tab wore).
  var titleFor = '';
  var dlinks = document.querySelectorAll('.left-drawer-link');
  Array.prototype.forEach.call(dlinks, function(a) {
    var on = a.getAttribute('data-tab') === active;
    a.classList.toggle('active', on);
    if (on) {
      a.setAttribute('aria-current', 'page');
      titleFor = a.getAttribute('data-title') || '';
    } else {
      a.removeAttribute('aria-current');
    }
  });
  // The page's <title> rides the active page (the swapped fragment
  // carries no <title>; htmx doesn't touch it for non-boosted swaps).
  if (titleFor) document.title = titleFor;
}

function initMainTabs() {
  if (document.body._mainTabsBooted) return;
  document.body._mainTabsBooted = true;
  syncMainTabs();
  window.addEventListener('popstate', syncMainTabs);
  document.addEventListener('keydown', function(ev) {
    var tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (ev.altKey && !ev.ctrlKey && !ev.metaKey &&
        ev.key >= '1' && ev.key <= '9') {
      // [v2.2.1.7] Alt+1..9 ride the DRAWER's links now (the header's
      // tab bar left; the drawer links are anchors — .click() swaps
      // the content even while the drawer is closed).
      var dlinks = document.querySelectorAll('.left-drawer-link');
      var t = dlinks[parseInt(ev.key, 10) - 1];
      if (t) { ev.preventDefault(); t.click(); }
    } else if (ev.key === '/' && !ev.altKey && !ev.ctrlKey && !ev.metaKey) {
      var inp = document.querySelector('.search-box input');
      if (inp) { ev.preventDefault(); inp.focus(); }
    }
  });
}

// [v2.2.1.6] THE LEFT DRAWER (the ☰ Menu button — the user's ask):
// opens/closes the six-page sidebar. The links ride the SAME HTMX
// contract as the tab bar (the shell never re-renders), so a pick
// swaps #content and closes the drawer in one settle; the scrim, ✕
// and ESC close it. The active state rides syncMainTabs (the drawer
// is shell markup — it survives every swap).
function initLeftDrawer() {
  if (document.body._leftDrawerBooted) return;
  document.body._leftDrawerBooted = true;
  var drawer = document.getElementById('left-drawer');
  var scrim = document.getElementById('drawer-scrim');
  var btn = document.getElementById('drawer-toggle');
  if (!drawer || !scrim || !btn) return;
  // [v2.2.1.9] openai 1.6/1.7 #5 — EVERY close path restores focus to
  // the ☰ toggle when the focus lived inside the drawer (the scrim/✕/
  // link closes used to leave it on a hidden element — the keyboard
  // user lost their place). ONE close() owns it; the ESC path rides
  // the same function now (its own btn.focus() left with the
  // duplication).
  var close = function() {
    var hadFocus = drawer.contains(document.activeElement);
    drawer.hidden = true; scrim.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    if (hadFocus) {
      try { btn.focus(); } catch (err) { /* noop */ }
    }
  };
  btn.addEventListener('click', function() {
    var open = drawer.hidden;
    drawer.hidden = !open; scrim.hidden = !open;
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      var first = drawer.querySelector('.left-drawer-link');
      if (first) first.focus();
    }
  });
  scrim.addEventListener('click', close);
  var x = document.getElementById('left-drawer-close');
  if (x) x.addEventListener('click', close);
  document.addEventListener('keydown', function(ev) {
    if (ev.key !== 'Escape' || drawer.hidden) return;
    close();
  });
  // a pick (or the browser's back) closes the drawer — the htmx
  // settle fires on every content swap, opened or not.
  document.body.addEventListener('htmx:afterSettle', function() {
    if (!drawer.hidden) close();
  });
  drawer.addEventListener('click', function(ev) {
    var a = ev.target.closest ? ev.target.closest('a.left-drawer-link')
                              : null;
    if (a) close();
  });
}

// [WebUI 2.0.1] THE COMPANY TAB BAR — the tab LINKS' active state. The
// links (company.html) hx-swap the #tab-content fragment only — the bar
// itself never re-renders, so the active state must re-sync from the URL
// on every settle (the syncMainTabs pattern one level down; the fragment
// endpoint carries hx-push-url, so location.pathname is always honest).
// A link is active when the current path IS its href or dives INTO it
// (…/financeiro/demonstracoes → the financeiro link); the Visão Geral
// link (the company root href) is active on the bare company path only.
function syncCompanyTabs() {
  var bar = document.querySelector('.page-company .company-tabs');
  if (!bar) return;
  var path = location.pathname;
  var links = bar.querySelectorAll('a.tab-btn');
  var anyActive = false;
  Array.prototype.forEach.call(links, function(a) {
    var href = a.getAttribute('href') || '';
    var on = href === path ||
             (href.indexOf('/webui/company/') === 0 &&
              path.lastIndexOf(href + '/', 0) === 0);
    // The root link (no slug segment) is active only on the bare path —
    // …/PETR4/preco must not light Visão Geral up too.
    if (href.lastIndexOf('/webui/company/', 0) === 0) {
      var rest = href.slice('/webui/company/'.length);
      if (rest.indexOf('/') === -1) on = (href === path);
    }
    a.classList.toggle('active', on);
    a.setAttribute('aria-selected', on ? 'true' : 'false');   // [v2.0.6] a11y
    if (on) { a.setAttribute('aria-current', 'page'); anyActive = true; }
    else a.removeAttribute('aria-current');
  });
  // The <title> follows the tab when the page fragment didn't render it
  // (the no-reload fragment swaps never touch document.title).
  if (anyActive) {
    var active = bar.querySelector('a.tab-btn.active');
    if (active) {
      var label = active.textContent.trim();
      var m = path.match(/^\/webui\/company\/([A-Z0-9]+)/i);
      if (label && m) document.title = m[1].toUpperCase() + ' — Agent';
    }
  }
}

// [WebUI 2.0.1] bootCompanyTabs — the company tab partials' subtab boot.
// The old afterSettle handler hardcoded every family's FIRST subtab
// (loadFinSubtab('visao_geral'), …) — the URL contract makes the ACTIVE
// subtab data-driven: each partial root carries data-subtab (the ?sub=
// context the fragment endpoint rendered), so the deep link
// …/valuation/fundamentos boots fundamentals, not the old default.
// Pane-guarded per family (the loader no-ops when its pane is absent).
var _COMPANY_SUB_BOOT = [
  ['.tab-preco', 'loadPrecoSubtab', 'cotacao'],
  ['.tab-financials', 'loadFinSubtab', 'visao_geral'],
  ['.tab-valuation', 'loadValSubtab', 'overview'],
  ['.tab-proventos', 'loadProvSubtab', 'overview'],
  ['.tab-options', 'loadOptSubtab', 'overview'],
  // [v2.2.1.0] Extra — the non-common instruments (stock futures /
  // receipts / rights / warrants / block trading).
  ['.tab-extra', 'loadExtraSubtab', 'stock_futures'],
  ['.tab-shareholders', 'loadShSubtab', 'overview'],
  ['.tab-insiders', 'loadInsSubtab', 'overview'],
  ['.tab-governance', 'loadGovSubtab', 'overview'],
  ['.tab-historical', 'loadHistSubtab', 'overview'],
];
function bootCompanyTabs() {
  var tc = document.getElementById('tab-content');
  if (!tc) return;
  _COMPANY_SUB_BOOT.forEach(function(row) {
    var root = tc.querySelector(row[0]);
    if (!root) return;
    var fn = window[row[1]];
    if (!fn) return;
    try { fn(root.getAttribute('data-subtab') || row[2]); }
    catch (err) { /* keep booting the others */ }
  });
}

// ═══ [v2.0.7] THE HONEST #tab-content ATTRS ═══════════════════════════
// The company tab fragment swaps replace only #tab-content's INNER
// HTML — its data-active-tab/data-subtab attrs kept their full-load
// values forever. deepNavApply's "cur" check then LIED (a subtab click
// on the landed tab read a stale tab id → took the slow fragment path:
// a needless full re-fetch + re-render of the whole tab, fresh
// placeholders on every pane — the "pages are slower, calculating
// everything" report), and initCompanyPage could re-boot the WRONG tab
// after a race. The landed partial's own ROOT is the source of truth —
// its class IS the tab id and its data-subtab IS the rendered subtab;
// this sync runs on every settle (idempotent) and inside
// applyCompanySub (the client-side switches), so both attrs always
// describe what is ACTUALLY mounted.
var _TAB_ROOT_TO_ID = {
  'tab-preco': 'preco', 'tab-financials': 'financials',
  'tab-valuation': 'valuation', 'tab-proventos': 'proventos',
  'tab-options': 'options', 'tab-extra': 'extra',
  'tab-shareholders': 'shareholders',
  'tab-insiders': 'insiders', 'tab-governance': 'governance',
  'tab-historical': 'historical', 'tab-visao-geral': 'visao_geral',
  'tab-ipe': 'ipe'
};
function syncTabContentAttrs() {
  var tc = document.getElementById('tab-content');
  if (!tc) return;
  var root = tc.querySelector('[data-subtab], .tab-visao-geral, .tab-ipe');
  if (!root) return;
  var tab = null;
  var cls = String(root.className || '').split(/\s+/);
  for (var i = 0; i < cls.length; i++) {
    if (_TAB_ROOT_TO_ID[cls[i]]) { tab = _TAB_ROOT_TO_ID[cls[i]]; break; }
  }
  if (!tab) return;
  if (tc.getAttribute('data-active-tab') !== tab) {
    tc.setAttribute('data-active-tab', tab);
  }
  var sub = root.getAttribute('data-subtab') || '';
  if (tc.getAttribute('data-subtab') !== sub) {
    tc.setAttribute('data-subtab', sub);
  }
}

// [WebUI 2.0.1] bootPageTabs — the macro/mercado pages' subtab boot.
// Same data-driven pattern as bootCompanyTabs: the page root carries
// data-subtab (macro) or data-family + data-subtab (mercado) from the
// route context, so /webui/mercado/indices/ibov boots ind:ibov (the old
// hardcoded loadFocusSubtab('overview') would have booted foc:overview).
function bootPageTabs() {
  var mac = document.querySelector('.page-macro');
  if (mac) {
    try { loadMacroSubtab(mac.getAttribute('data-subtab') || 'overview'); }
    catch (err) { /* noop */ }
  }
  var mer = document.querySelector('.page-mercado');
  if (mer) {
    var fam = mer.getAttribute('data-family') || 'focus';
    var sub = mer.getAttribute('data-subtab') || 'overview';
    var fns = {
      focus: loadFocusSubtab, fluxo: loadFluxoSubtab,
      indices: loadIndicesSubtab, inflacao: loadInflacaoSubtab,
      juros: loadJurosSubtab, poupanca: loadPoupancaSubtab,
      acoes: loadAcoesSubtab, dividendos: loadDividendosSubtab,
    };
    if (fns[fam]) {
      try { fns[fam](sub); } catch (err) { /* noop */ }
    }
  }
}

// [WebUI 2.0.1] toolsFamilyNav — the Ferramentas family switch's URL half.
// The pills (tools.html) are plain <a> links to /webui/tools[/{tool}], but
// the switch stays CLIENT-side: the deep-link query params (?t=/?s=/?b=)
// are picker state that must survive, so this intercepts the plain left
// click (preventDefault), lets the Alpine @click do the instant family
// switch, focuses the tool's picker and pushState's the tool path
// KEEPING the query string. Middle/ctrl/shift clicks fall through to the
// plain href (open in a new tab — the deep-link params ride along).
var _toolsNavSilent = false;
// [v2.1.8] THE TAB-HIGHLIGHT FIX — the user's report ("when i click on
// the other tabs — Screener, Backtest, Correlação — Comparação keeps
// highlighed as selected one"): the pill's active class is rendered
// SERVER-side by Jinja (the /webui/tools route boots Comparação), but
// the family switch is CLIENT-side — toolsFamilyNav used to swap the
// Alpine panel + pushState without ever touching the class, so the
// pill that was active at page load stayed highlighted forever. The
// same _syncSubActive helper the mercado/macro pages ride (v2.0.2's
// no-reload pass) now syncs the tools bar too — one choke point for
// the real click, the popstate restore (toolsPop re-clicks the pill)
// and the deep-link boots (?s=/?b=/?c=).
window.toolsFamilyNav = function(fam, after, ev) {
  if (ev && !(ev.ctrlKey || ev.metaKey || ev.shiftKey ||
             ev.button === 1)) ev.preventDefault();
  if (!_toolsNavSilent && location.pathname !== '/webui/tools' + (fam === 'comparacao' ? '' : '/' + fam)) {
    // [v2.0.8] {webuiNav:'self'} — this state belongs to THIS surface's
    // own popstate handler (toolsPop); the deep-nav catch-all used to
    // treat the null state as its own and re-fetch the whole page.
    history.pushState({ webuiNav: 'self' }, '', '/webui/tools' + (fam === 'comparacao' ? '' : '/' + fam) + location.search);
  }
  var _toolsRoot = document.getElementById('tools-root');
  if (_toolsRoot) _syncSubActive(_toolsRoot, 'data-family', fam);
  if (typeof after === 'function') after();
};

// [WebUI 2.0.1] toolsPop — back/forward between the tool URLs. Simulates
// the family pill's click (the Alpine @click switches the panel + the
// onclick focuses the picker) with the pushState suppressed — one code
// path for the real click and the history restore.
function toolsPop() {
  var root = document.getElementById('tools-root');
  if (!root) return;
  var m = location.pathname.match(/^\/webui\/tools(?:\/([a-z-]+))?\/?$/i);
  var fam = (m && m[1] ? m[1] : 'comparacao').toLowerCase();
  if (fam !== 'screener' && fam !== 'backtest' && fam !== 'correlacao') fam = 'comparacao';
  var pill = root.querySelector('a[data-family="' + fam + '"]');
  if (!pill) return;
  _toolsNavSilent = true;
  try { pill.click(); } catch (err) { /* noop */ }
  _toolsNavSilent = false;
}

